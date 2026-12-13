"""Independent extraction agreement and transparent inverse-variance synthesis.
Not a substitute for protocol, study-level adjudication, RoB or GRADE.
"""
import math,uuid
from pathlib import Path
from statistics import NormalDist
from ..core import read,dump,sha,now
from ..access import approve
from .review import included, evidence_for, uid
from ..count_integrity import read_snapshot

METRICS={'RR','OR','RD','MD','HR','SMD','SMD_HEDGES','GENERIC_LOG_RR','GENERIC_LOG_OR'}
def num(x):
    if isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x):raise ValueError('数值必须有限且非布尔')
    return float(x)
def integer(x):
    if type(x)!=int or x<0:raise ValueError('事件数/样本量须非负整数')
    return x

def effect(r,metric,zero):
    d=r['data'];note=None
    if metric in ('RR','OR'):
        a,n,c,m=[integer(d[k]) for k in ('events_t','n_t','events_c','n_c')]
        if not n or not m or a>n or c>m:raise ValueError('事件数超过样本量或空组')
        b=n-a; e=m-c
        if (a==0 and c==0) or (b==0 and e==0):return None,'DOUBLE_ZERO_OR_ALL_EVENT_NONESTIMABLE'
        if (a==0 or c==0 or (metric=='OR' and (b==0 or e==0))):
            if zero!='0.5_all_cells':raise ValueError('单零格须预先指定处理策略')
            a,b,c,e=[v+.5 for v in (a,b,c,e)];n=a+b;m=c+e;note='CONTINUITY_CORRECTION_0.5'
        if metric=='RR':y=math.log((a/n)/(c/m));v=1/a-1/n+1/c-1/m
        else:y=math.log(a*e/(b*c));v=1/a+1/b+1/c+1/e
    elif metric=='RD':
        a,n,c,m=[integer(d[k]) for k in ('events_t','n_t','events_c','n_c')]
        if not n or not m or a>n or c>m:raise ValueError('事件数或样本量无效')
        pt,pc=a/n,c/m;y=pt-pc;v=pt*(1-pt)/n+pc*(1-pc)/m
        if v==0:return None,'RD_WALD_ZERO_VARIANCE_NONESTIMABLE'
        note='RD_WALD_UNPOOLED_VARIANCE'
    elif metric in ('MD','SMD_HEDGES'):
        if metric=='MD' and any(d.get(k) is None for k in ('mean_t','sd_t','mean_c','sd_c')) and d.get('estimate') is not None and d.get('se') is not None:
            y=num(d['estimate']);se=num(d['se']);v=se*se;note='PRECOMPUTED_MD_SE'
            if se<=0:raise ValueError('SE 必须大于零')
        else:
            n,m=[integer(d[k]) for k in ('n_t','n_c')];a,b,c,e=[num(d[k]) for k in ('mean_t','sd_t','mean_c','sd_c')]
            if n<2 or m<2 or b<0 or e<0:raise ValueError('连续变量样本量/SD 无效')
            if metric=='MD':y=a-c;v=b*b/n+e*e/m
            else:
                df=n+m-2; pooled=math.sqrt(((n-1)*b*b+(m-1)*e*e)/df)
                if pooled<=0:raise ValueError('Hedges g 合并 SD 为零')
                J=math.exp(math.lgamma(df/2)-.5*math.log(df/2)-math.lgamma((df-1)/2))
                y=J*(a-c)/pooled;v=1/n+1/m+y*y/(2*(n+m))
                note='HEDGES_G_EXACT_J_LARGE_SAMPLE_VARIANCE'
    else:
        # Generic effect must already be on log scale for ratios; SMD is supplied Hedges g.
        y=num(d['estimate']);se=num(d['se']);v=se*se
        if se<=0:raise ValueError('SE 必须大于零')
    if not math.isfinite(y) or not math.isfinite(v) or v<=0:raise ValueError('效应或方差无效')
    return {'study_id':r['study_id'],'record_key':r['record_key'],'estimate':y,'variance':v,'note':note},None

def calculate(rows,metric,zero='reject'):
    if metric not in METRICS or zero not in ('reject','0.5_all_cells'):raise ValueError('效应指标或零格策略无效')
    if not isinstance(rows,list):raise ValueError('效应数据必须为数组')
    studies=[];excluded=[];ids=set();reports=set()
    for r in rows:
        if not isinstance(r,dict) or not isinstance(r.get('study_id'),str) or not isinstance(r.get('record_key'),str) or not r['record_key'].strip() or not r['study_id'].strip() or r['study_id'].strip().casefold() in ids or r['record_key'] in reports:raise ValueError('每个研究及报告仅允许一个独立效应；先解决重复/多臂/重叠队列')
        ids.add(r['study_id'].strip().casefold());reports.add(r['record_key']);x,reason=effect(r,metric,zero)
        if x:studies.append(x)
        else:excluded.append({'study_id':r['study_id'],'reason':reason})
    k=len(studies)
    if k<2:raise ValueError('至少两个可估计的独立研究才进行合并')
    y=[x['estimate'] for x in studies];v=[x['variance'] for x in studies];w=[1/x for x in v];sw=sum(w);mu=sum(a*b for a,b in zip(w,y))/sw;Q=sum(a*(b-mu)**2 for a,b in zip(w,y));df=k-1;C=sw-sum(a*a for a in w)/sw
    if not all(math.isfinite(x) for x in (sw,mu,Q,C)) or C<=0:raise ValueError('权重数值不稳定')
    tau=max(0,(Q-df)/C);I2=max(0,(Q-df)/Q)*100 if Q else 0
    ratio=metric not in ('MD','SMD','RD','SMD_HEDGES');z=NormalDist().inv_cdf(.975)
    def pool(t):
        ws=[1/(x+t) for x in v];total=sum(ws);m=sum(a*b for a,b in zip(ws,y))/total;se=math.sqrt(1/total);ci=[m-z*se,m+z*se]
        def transform(x):
            if not math.isfinite(x):raise ValueError('合并效应数值不稳定')
            try:v=math.exp(x) if ratio else x
            except OverflowError:raise ValueError('效应超出数值范围') from None
            if not math.isfinite(v) or (ratio and v<=0):raise ValueError('效应超出数值范围')
            return v
        return {'estimate':transform(m),'ci95':[transform(x) for x in ci],'analysis_scale_estimate':m,'se':se,'weights_percent':[100*x/total for x in ws]}
    return {'metric':metric,'k':k,'common_effect':pool(0),'random_effect_DL_normal_CI':pool(tau),'Q':Q,'df':df,'I2_percent':I2,'tau2_DL':tau,'studies':studies,'nonestimable':excluded,'warnings':['DL 正态区间在小样本/高异质性下可能不稳健；未实现 REML/HKSJ、Peto、GLMM、稀有事件专用模型','未自动判断临床异质性、重叠队列、调整/未调整效应或因果可比性；不得直接作临床结论']}

def extraction(p,sid,plan_path,a_path,b_path,reviewer_a,reviewer_b,operator):
    s,_,c,inc=included(p,sid);plan=read_snapshot(plan_path);bound={k:sha(v) for k,v in [('plan',plan_path),('A',a_path),('B',b_path),('consensus',s/'fulltext'/'consensus.json')]}
    if len({x.strip().casefold() for x in (reviewer_a,reviewer_b,operator)})!=3 or any(not x.strip() for x in (reviewer_a,reviewer_b,operator)):raise ValueError('需两位提取者及第三位确认人')
    for k in ('outcome','timepoint','population','comparison','direction','unit','effect_basis','independence_review'):
        if not isinstance(plan.get(k),str) or not plan[k].strip():raise ValueError('需预先确认结局、时间点、效应方向、单位、调整依据及独立性')
    if plan.get('metric') not in METRICS or plan.get('zero_policy') not in ('reject','0.5_all_cells'):raise ValueError('效应指标或零格策略未明确')
    def validate(path):
        data=read_snapshot(path);out={}
        if not isinstance(data,list):raise ValueError('提取数据须为数组')
        for r in data:
            k=r['record_key'];sid=r['study_id']
            if k not in inc or not isinstance(sid,str) or sid in out or not sid.strip() or not isinstance(r.get('locator'),str) or not r['locator'].strip() or r.get('file_sha256') not in {x['file_sha256'] for x in evidence_for(s,k)}:raise ValueError('提取必须关联已纳入且核验的全文及定位')
            effect(r,plan['metric'],plan['zero_policy']);out[sid]=r
        return out
    if 'quality_contract_id' in plan:
        from ..v863.quality import validate_rows
        contract_hash=validate_rows(p,sid,plan,read(a_path))
        if validate_rows(p,sid,plan,read(b_path))!=contract_hash:raise ValueError('分析约束发生变化')
    a=validate(a_path);b=validate(b_path)
    # Exact match required; mismatches are explicit, not averaged or silently discarded.
    conflicts=sorted(k for k in a.keys()|b.keys() if k not in a or k not in b or any(a[k].get(f)!=b[k].get(f) for f in ('record_key','data','file_sha256')))
    if conflicts:return {'status':'EXTRACTION_CONFLICT_REVIEW','study_ids':conflicts,'note':'由两人复核原文后提交一致版本；未生成分析数据'}
    # Explicitly account for every included report; not every report contains the chosen outcome.
    used={r['record_key'] for r in a.values()};omitted=plan.get('not_used_reports',{})
    if not isinstance(omitted,dict) or set(omitted)!=set(inc)-used or any(not isinstance(v,str) or not v.strip() for v in omitted.values()):raise ValueError('需逐篇说明未进入本结局分析的纳入报告')
    rows=[a[k] for k in sorted(a)];calculate(rows,plan['metric'],plan['zero_policy'])
    approve(f'{operator} 确认双人提取、研究独立性、结局及模型；不把程序校验当作偏倚风险或 GRADE')
    if bound!={k:sha(v) for k,v in [('plan',plan_path),('A',a_path),('B',b_path),('consensus',s/'fulltext'/'consensus.json')]} or included(p,sid)[3]!=inc or validate(a_path)!=a or validate(b_path)!=b:raise ValueError('审批期间提取数据或纳入全文变化')
    if 'quality_contract_id' in plan:
        if validate_rows(p,sid,plan,rows)!=contract_hash or validate_rows(p,sid,plan,list(b.values()))!=contract_hash:raise ValueError('审批期间约束变化')
    f=s/'analysis'/uuid.uuid4().hex;f.mkdir(parents=True);dump(f/'plan.json',plan);dump(f/'A.json',list(a.values()));dump(f/'B.json',list(b.values()));dump(f/'agreed.json',rows)
    z={'id':f.name,'screen':sid,'reviewers':[reviewer_a,reviewer_b,operator],'at':now(),'fulltext_consensus_sha256':sha(s/'fulltext'/'consensus.json'),'files':{k:sha(f/k) for k in ('plan.json','A.json','B.json','agreed.json')},'status':'AGREEMENT_RECORDED'};
    if 'quality_contract_id' in plan:z['quality_contract_audit_sha256']=contract_hash
    dump(f/'audit.json',z);return z

def run(p,sid,aid):
    s,_,c,inc=included(p,sid);f=s/'analysis'/uid(aid);a=read_snapshot(f/'audit.json')
    if a['screen']!=sid or a['fulltext_consensus_sha256']!=sha(s/'fulltext'/'consensus.json'):raise ValueError('纳入共识已变化')
    if set(a['files'])!={'plan.json','A.json','B.json','agreed.json'}:raise ValueError('提取审计文件清单不完整')
    for name,h in a['files'].items():
        if Path(name).name!=name or sha(f/name)!=h:raise ValueError('提取数据已修改')
    plan=read_snapshot(f/'plan.json');rows=read_snapshot(f/'agreed.json')
    if a.get('id')!=aid or a.get('status')!='AGREEMENT_RECORDED' or not isinstance(a.get('reviewers'),list) or len(a['reviewers'])!=3 or any(not isinstance(v,str) or not v.strip() for v in a['reviewers']) or len({v.strip().casefold() for v in a['reviewers']})!=3:raise ValueError('提取审批身份无效')
    independent=[]
    for role in ('A','B'):
        source=read_snapshot(f/(role+'.json'));by={}
        if not isinstance(source,list):raise ValueError('独立提取格式异常')
        for r in source:
            k=r['study_id']
            if not isinstance(k,str) or not k.strip() or k in by or r['record_key'] not in inc or not isinstance(r.get('locator'),str) or not r['locator'].strip() or r['file_sha256'] not in {e['file_sha256'] for e in evidence_for(s,r['record_key'])}:raise ValueError('独立提取证据失效')
            by[k]=r
        independent.append(by)
    x,y=independent
    if set(x)!=set(y) or rows!=[x[k] for k in sorted(x)] or any(any(x[k].get(field)!=y[k].get(field) for field in ('record_key','data','file_sha256')) for k in x):raise ValueError('共识提取与双人独立记录不符')
    omitted=plan.get('not_used_reports',{})
    if not isinstance(omitted,dict) or set(omitted)!=set(inc)-{r['record_key'] for r in rows} or any(not isinstance(v,str) or not v.strip() for v in omitted.values()):raise ValueError('纳入报告处置不完整')
    if 'quality_contract_id' in plan or 'quality_contract_audit_sha256' in a:
        from ..v863.quality import validate_rows
        if 'quality_contract_id' not in plan or validate_rows(p,sid,plan,rows)!=a.get('quality_contract_audit_sha256'):raise ValueError('分析约束已失效')
        independent=[]
        for role in ('A','B'):
            source=read(f/(role+'.json'))
            if validate_rows(p,sid,plan,source)!=a['quality_contract_audit_sha256']:raise ValueError('独立提取记录已失效')
            for r in source:
                if r['record_key'] not in inc or r['file_sha256'] not in {e['file_sha256'] for e in evidence_for(s,r['record_key'])}:raise ValueError('独立提取全文证据失效')
            independent.append({r['study_id']:r for r in source})
        for r in rows:
            if r!=independent[0][r['study_id']] or any(r[k]!=independent[1][r['study_id']][k] for k in ('record_key','data','file_sha256','semantics')):raise ValueError('共识数据与独立提取不一致')
    for r in rows:
        if r['record_key'] not in inc or r['file_sha256'] not in {e['file_sha256'] for e in evidence_for(s,r['record_key'])}:raise ValueError('提取证据失效')
    out=calculate(rows,plan['metric'],plan['zero_policy']);out.update(plan=plan,analysis_id=aid,extraction_audit_sha256=sha(f/'audit.json'),status='EXPLORATORY_REVIEW_REQUIRED');dump(f/'result.json',out);return out
