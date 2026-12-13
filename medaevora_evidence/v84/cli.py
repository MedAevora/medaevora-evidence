import argparse,json,uuid,html,sys
from pathlib import Path
from ..core import read,dump,sha,now
from ..access import approve
from ..v3.store import Store
from ..v7 import meta
from ..v7.review import uid
from . import diagnostics as D


def render_funnel(result,path):
    # Self-contained SVG; SE increases downward. No external data/scripts.
    pts=result['points']; ref=result['funnel_reference']; smax=max(p['se'] for p in pts)*1.1
    lo=min([p['effect'] for p in pts]+[ref-1.96*smax]); hi=max([p['effect'] for p in pts]+[ref+1.96*smax]);pad=(hi-lo)*.06;lo-=pad;hi+=pad
    X=lambda x:65+(x-lo)/(hi-lo)*510;Y=lambda s:45+s/smax*310
    dots=''.join(f'<circle cx="{X(p["effect"]):.2f}" cy="{Y(p["se"]):.2f}" r="4" fill="#226780"><title>{html.escape(p["study_id"])}</title></circle>' for p in pts)
    ticks=''.join(f'<text x="{X(lo+(hi-lo)*i/5):.2f}" y="375" text-anchor="middle" font-size="11">{lo+(hi-lo)*i/5:.3g}</text>' for i in range(6))
    st=''.join(f'<text x="58" y="{Y(smax*i/4)+4:.2f}" text-anchor="end" font-size="11">{smax*i/4:.3g}</text>' for i in range(5))
    path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="640" height="420" viewBox="0 0 640 420"><rect width="640" height="420" fill="white"/><g font-family="sans-serif" fill="#243444"><text x="320" y="23" text-anchor="middle" font-size="16">Funnel plot (MD; exploratory)</text><path d="M65 45 V355 H575" fill="none" stroke="#555"/><path d="M{X(ref)} 45 V355 M{X(ref)} 45 L{X(ref-1.96*smax)} 355 M{X(ref)} 45 L{X(ref+1.96*smax)} 355" stroke="#8593a0" stroke-dasharray="5 4" fill="none"/>{dots}{ticks}{st}<text x="320" y="400" text-anchor="middle" font-size="12">Mean difference</text><text x="16" y="200" transform="rotate(-90 16 200)" text-anchor="middle" font-size="12">Standard error</text></g></svg>',encoding='utf-8')


def analyze(p,sid,aid,method,file,reviewer):
    from . import statistics as S
    if not reviewer.strip():raise ValueError('需要人工审核者')
    spec=read(file);expected={'rationale','values'} if method=='mixed' else {'rationale'}
    if set(spec)!=expected or not isinstance(spec['rationale'],str) or not spec['rationale'].strip():raise ValueError('需预先指定统计方法依据；mixed 还须逐研究协变量')
    base=meta.run(p,sid,aid);folder=p/'v7'/'screen'/uid(sid)/'analysis'/uid(aid)
    if method=='mixed': out=S.mixed(base['studies'],spec['values'])
    elif method=='egger':out=S.egger(base['studies'],base['metric'])
    elif method=='rare':
        if base['metric'] not in ('RR','OR','RD'):raise ValueError('稀有事件需原始双人核验二分类计数')
        rows=read(folder/'agreed.json');out=S.rare(rows)
    else:raise ValueError('未知方法')
    approve('确认统计方法依据及研究独立性；结果仅作待复核敏感性分析')
    # Recheck original evidence after interactive approval.
    if meta.run(p,sid,aid)['extraction_audit_sha256']!=base['extraction_audit_sha256']:raise ValueError('源提取已变更')
    dest=folder/'v84'/uuid.uuid4().hex;dest.mkdir(parents=True);dump(dest/'spec.json',spec)
    out.update(method=method,metric='OR' if method=='rare' else base['metric'],source_metric=base['metric'],id=dest.name,reviewer=reviewer,at=now(),spec_sha256=sha(dest/'spec.json'),extraction_audit_sha256=base['extraction_audit_sha256'])
    if method=='egger':render_funnel(out,dest/'funnel.svg');out['funnel_sha256']=sha(dest/'funnel.svg')
    dump(dest/'result.json',out);return out


def main(args):
    a=argparse.ArgumentParser(prog='medaevora-evidence v84');a.add_argument('--workspace',required=True);a.add_argument('--state');s=a.add_subparsers(dest='cmd',required=True)
    d=s.add_parser('doctor');d.add_argument('--project');d.add_argument('--network',action='store_true');d.add_argument('--output');d.add_argument('--human',action='store_true')
    t=s.add_parser('analyze');t.add_argument('project');t.add_argument('screen');t.add_argument('analysis');t.add_argument('method',choices=['mixed','rare','egger']);t.add_argument('file');t.add_argument('--reviewer',required=True)
    v=a.parse_args(args);st=Store(v.workspace,v.state)
    if v.cmd=='doctor':
        if v.network:approve('运行三项固定非敏感公共 API 试检（不发送凭据，不测试商业库）')
        out=D.report(st,v.project,v.network)
        if v.output:
            f=Path(v.output).expanduser();f.parent.mkdir(parents=True,exist_ok=True)
            with f.open('x',encoding='utf-8') as fp:json.dump(out,fp,ensure_ascii=False,indent=2,allow_nan=False)
    else:out=analyze(st.path(v.project),v.screen,v.analysis,v.method,v.file,v.reviewer)
    if v.cmd=='doctor' and v.human:
        print('—— 本地联调检查 ——')
        print('本机环境：'+out['environment']['os']+'；Python '+out['environment']['python'])
        labels={'NOT_REQUESTED':'未联网测试','CONNECTION_FAILED':'网络连接失败','PUBLIC_QUERY_COUNT_VERIFIED':'公开接口计数验证通过','TIMEOUT':'请求超时','TLS_ERROR':'证书或TLS异常','ACCESS_RESTRICTED':'访问受限，已暂停','UNEXPECTED_PAYLOAD':'返回内容异常','SKIPPED_AFTER_RESTRICTION':'已停止后续试检','SKIPPED_CIRCUIT_OPEN':'访问熔断，待本人处理','SKIPPED_ACTIVE_TASK':'存在运行任务，先停止再诊断'}
        for k,r in out['public_smoke_tests'].items():print(k+'：'+labels.get(r['state'],r['state']))
        print('商业数据库均需本人核实授权，政策配置不代表已订阅。')
        for r in out['databases']:print(r['name']+'：'+('尚无有效自动化许可' if r['policy_state']=='NOT_AUTHORIZED' else '已配置策略；实际访问待核验'))
        print('下一步：先在本地连接机构VPN或完成CARSI登录，再按手册逐库核验。不要发送账号密码、Cookie或原始日志。')
        if v.output:print('诊断报告已保存：'+str(Path(v.output).expanduser()))
    else:print(json.dumps(out,ensure_ascii=False,indent=2,allow_nan=False))
    return 0
