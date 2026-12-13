"""Local human attestation bound to current native search evidence; not independent certification."""
import datetime as dt, uuid, html, json, copy
from pathlib import Path
from ..catalog import DB
from ..core import read,dump,sha,now
from ..v3.research import verified_run
from ..v4.qa import review
from ..access import approve

STAGES=('network','identity','entitlement','native_query','export_scope','method_review')

def evidence(st,project,db):
    if db not in DB: raise ValueError('未知数据库')
    p=st.path(project); f,a,rows=verified_run(p,db,require_native=True)
    qa=next(x for x in review(st,project)['databases'] if x['db']==db)
    if qa['status']!='EVIDENCE_CHECKED':raise ValueError('需先完成当前检索快照和方法学检查')
    # Require raw evidence, not just a normalized records file.
    raw=[x['file'] for x in a['files'] if x['file'] not in ('records.json','strategy.json','protocol.json','import_manifest.json')]
    if not raw:raise ValueError('缺少原始检索/导出证据')
    channel=a['channel']; policy=None; configuration=None
    if channel in ('api','browser'):
        from ..v3.store import digest
        policy=digest(st.policy(db)); s=st.snapshot(project,db)
        if s['channel']!=channel:raise ValueError('当前策略通道不匹配')
        configuration=s
    elif channel!='import':raise ValueError('未知检索通道')
    if channel=='import' and not any(Path(x).name.startswith('evidence_') for x in raw):raise ValueError('人工导入缺少命中数/导出范围证据')
    return {'database':db,'channel':channel,'run':f.parent.name,'audit_sha256':sha(f),'strategy_sha256':sha(p/'strategies'/f'{db}.json'),'protocol_sha256':sha(p/'protocol.json'),'policy_sha256':policy,'configuration':configuration,'seed_state':qa['seed_status'],'hits':a['hits'],'records':len(rows)}

def validate_spec(spec):
    if not isinstance(spec,dict) or set(spec)!= {'operator','reviewer','expires','stages'}:raise ValueError('验收字段无效')
    names=[spec['operator'],spec['reviewer']]
    if any(not isinstance(x,str) or not x.strip() for x in names) or names[0].strip().casefold()==names[1].strip().casefold():raise ValueError('需操作人和独立复核人')
    expires=dt.date.fromisoformat(spec['expires']);today=dt.date.today()
    if expires<today or expires>today+dt.timedelta(days=365):raise ValueError('验收有效期应在一年内')
    stages=spec['stages']
    if not isinstance(stages,dict) or set(stages)!=set(STAGES):raise ValueError('六级验收必须完整')
    for k,v in stages.items():
        if not isinstance(v,dict) or set(v)!= {'confirmed','basis'} or v['confirmed'] is not True or not isinstance(v['basis'],str) or not v['basis'].strip():raise ValueError('每级须本人确认并记录依据；不要填密码、Cookie或敏感链接')
    return spec

def attest(st,project,db,spec):
    validate_spec(spec)
    frozen=copy.deepcopy(spec)
    e=evidence(st,project,db)
    approve('本人确认六级验收依据真实、独立复核已经完成、访问及导出得到许可；此为人工声明而非软件认证')
    if spec!=frozen or evidence(st,project,db)!=e:raise ValueError('审核期间证据或验收依据变化')
    validate_spec(frozen)
    spec=frozen
    folder=st.path(project)/'v842'/'acceptance'/db/uuid.uuid4().hex;folder.mkdir(parents=True,mode=0o700)
    dump(folder/'attestation.json',{'at':now(),'spec':spec,'evidence':e,'status':'HUMAN_ATTESTED_EVIDENCE_BOUND'})
    dump(folder/'seal.json',{'attestation_sha256':sha(folder/'attestation.json')})
    return {'database':db,'id':folder.name,'status':'HUMAN_ATTESTED_EVIDENCE_BOUND'}

def summary(st,project):
    p=st.path(project);out=[]
    for db in DB:
        root=p/'v842'/'acceptance'/db; candidates=[];invalid=0
        for d in root.glob('*/attestation.json'):
            try:
                if sha(d)!=read(d.parent/'seal.json')['attestation_sha256']:raise ValueError('changed')
                a=read(d)
                if set(a)!={'at','spec','evidence','status'} or a['status']!='HUMAN_ATTESTED_EVIDENCE_BOUND':raise ValueError('invalid attestation')
                stamp=dt.datetime.fromisoformat(a['at'])
                if stamp.tzinfo is None:raise ValueError('missing timestamp timezone')
                candidates.append((stamp,a))
            except (ValueError,OSError,KeyError,TypeError):invalid+=1
        state='NOT_ATTESTED'; channel=None
        if invalid:state='INTEGRITY_REVIEW_REQUIRED'
        elif candidates:
            try:
                a=max(candidates,key=lambda x:x[0])[1];channel=a['evidence']['channel']
                if dt.date.fromisoformat(a['spec']['expires'])<dt.date.today():state='EXPIRED'
                else:
                    validate_spec(a['spec'])
                    state='HUMAN_ATTESTED_EVIDENCE_BOUND' if a['evidence']==evidence(st,project,db) else 'STALE'
            except (ValueError,OSError,KeyError,TypeError):state='STALE_OR_UNVERIFIABLE'
        out.append({'database':db,'name':DB[db][0],'channel':channel,'state':state})
    return {'at':now(),'databases':out,'human_attested_current_count':sum(x['state']=='HUMAN_ATTESTED_EVIDENCE_BOUND' for x in out),'independently_verified_count':0,'note':'仅本地人工验收声明与文件完整性核验，不证明账号权限、实际检索召回或真实独立人员身份；未输出检索式、账号、人员姓名、原始记录和命中数。'}

def report(st,project,folder):
    # Local, intentionally non-sensitive summary; does not emit fabricated PRISMA counts.
    s=summary(st,project); dest=Path(folder).expanduser();dest.mkdir(parents=True,exist_ok=False)
    dump(dest/'acceptance.json',s)
    rows=''.join('<tr>'+''.join('<td>'+html.escape(str(r[k] or '—'))+'</td>' for k in ('name','channel','state'))+'</tr>' for r in s['databases'])
    (dest/'acceptance.html').write_text('<!doctype html><html lang="zh"><meta charset="utf-8"><title>数据库验收报告</title><style>body{font:16px system-ui;margin:3em;max-width:900px}table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccc;padding:10px;text-align:left}th{background:#e8eff4}</style><h1>数据库验收报告</h1><p>'+html.escape(s['at'])+'</p><p>当前人工声明且证据绑定：'+str(s['human_attested_current_count'])+'/10；独立生产认证：0/10。</p><table><tr><th>数据库</th><th>通道</th><th>状态</th></tr>'+rows+'</table><p>'+html.escape(s['note'])+'</p></html>',encoding='utf-8')
    dump(dest/'manifest.json',{n:sha(dest/n) for n in ('acceptance.json','acceptance.html')});return s

PROMPTS={
'network':'在本地打开官方数据库入口，确认页面真实可达，不能用搜索引擎替代。',
'identity':'亲自确认机构登录身份；公开库注明无需登录。',
'entitlement':'核对机构实际订阅范围和检索、导出许可；人工导入也须合法获取。',
'native_query':'核对数据库、平台、原生检索式、查询回显、筛选器与检索时间。',
'export_scope':'核对真实命中数、原生导出范围及重复ID；有缺口先处理。',
'method_review':'请独立研究者复核PRESS、种子文献及检索完整性。'}

def wizard(st,project,db):
    from ..access import tty
    tty(); e=evidence(st,project,db)
    print('本地六级验收向导。未完成任何一级请直接退出，不要输入密码、Cookie、Token、患者信息或敏感链接。')
    print(f'当前快照：{e["records"]} 条题录 / {e["hits"]} 命中；通道 {e["channel"]}。')
    operator=input('操作人姓名：').strip();reviewer=input('独立复核人姓名：').strip();stages={}
    for i,k in enumerate(STAGES,1):
        print(f'第 {i}/6 步：'+PROMPTS[k]);basis=input('已完成才填写简短核验依据；回车退出：').strip()
        if not basis: return {'database':db,'status':'NOT_SUBMITTED','stage':k}
        stages[k]={'confirmed':True,'basis':basis}
    return attest(st,project,db,{'operator':operator,'reviewer':reviewer,'expires':str(dt.date.today()+dt.timedelta(days=30)),'stages':stages})
