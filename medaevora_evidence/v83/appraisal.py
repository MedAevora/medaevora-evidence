"""Human-recorded result-level domains; not official scoring algorithms or instruments."""
import uuid
from ..core import dump,sha,now
from ..quality_io import load_bound,unchanged
from ..access import approve
from ..v7 import meta,review as R
from .candidates import nonempty

ROB2=('randomization','deviations','missing_outcome','measurement','selection_reported_result')
GRADE=('risk_of_bias','inconsistency','indirectness','imprecision','publication_bias')
JUDGMENTS={'low','some_concerns','high'}

def validate(data,studies,plan):
    if set(data)!= {'outcome','timepoint','risk_of_bias','grade'} or data['outcome']!=plan['outcome'] or data['timepoint']!=plan['timepoint']:raise ValueError('评价须对应本分析结局及时间点')
    risk=data['risk_of_bias'];seen=set()
    if not isinstance(risk,list):raise ValueError('逐研究评价须为数组')
    for r in risk:
        k=r['study_id']
        if k not in studies or k in seen:raise ValueError('研究缺失或重复')
        seen.add(k)
        if not all(nonempty(r.get(z)) for z in ('tool','version','design','overall','overall_rationale','locator')):raise ValueError('缺工具、版本、设计、总体依据或定位')
        if r.get('tool')=='RoB2_parallel':
            if r['design']!='parallel_RCT' or r.get('estimand') not in ('assignment','adherence') or r['overall'] not in JUDGMENTS:raise ValueError('RoB2 平行RCT 设计/效应目标/判断不适用')
            domains=r.get('domains',{})
            if set(domains)!=set(ROB2):raise ValueError('须覆盖5域')
            for d in domains.values():
                if d.get('judgment') not in JUDGMENTS or not nonempty(d.get('rationale')) or not nonempty(d.get('locator')):raise ValueError('每域须提供判断、理由和原文位置')
            vals=[d['judgment'] for d in domains.values()];minimum='high' if 'high' in vals else 'some_concerns' if 'some_concerns' in vals else 'low'
            if r['overall']!=minimum and not nonempty(r.get('override_rationale')):raise ValueError('总体判断偏离常规域规则，须解释人工覆盖')
        elif r['tool']=='external_manual':
            if not nonempty(r.get('instrument')) or not isinstance(r.get('domains'),dict) or not r['domains'] or any(not isinstance(d,dict) or not all(nonempty(d.get(z)) for z in ('judgment','rationale','locator')) for d in r['domains'].values()):raise ValueError('外部工具须声明名称与逐域记录；不验证官方算法')
        else:raise ValueError('不支持此工具；用 external_manual 记录其他经确认工具')
    if seen!=set(studies):raise ValueError('需覆盖所有可估计研究')
    g=data['grade']
    if g.get('certainty') not in ('high','moderate','low','very_low') or not nonempty(g.get('overall_rationale')) or not nonempty(g.get('starting_basis')) or set(g.get('domains',{}))!=set(GRADE):raise ValueError('GRADE 需人工起始依据、五域及最终等级')
    for d in g['domains'].values():
        if d.get('judgment') not in ('not_serious','serious','very_serious','not_assessed') or not nonempty(d.get('rationale')):raise ValueError('GRADE 各域判断及依据缺失')
    if any(d['judgment']=='not_assessed' for d in g['domains'].values()):raise ValueError('尚未评估域，不能记录最终 GRADE')
    return data

def save(p,sid,aid,path,reviewer):
    if not nonempty(reviewer):raise ValueError('需真实人工评价人')
    b=meta.run(p,sid,aid);data,source_hash=load_bound(path);data=validate(data,{r['study_id'] for r in b['studies']},b['plan']);approve('本人确认逐域评价；不是官方量表的自动判定，需独立同行复核')
    unchanged(path,source_hash)
    if meta.run(p,sid,aid)!=b:raise ValueError('审核期间分析变化')
    f=p/'v7'/'screen'/R.uid(sid)/'analysis'/R.uid(aid);dst=f/'v83_appraisal'/uuid.uuid4().hex;dst.mkdir(parents=True)
    dump(dst/'judgments.json',data);out={'id':dst.name,'reviewer':reviewer,'at':now(),'judgments_sha256':sha(dst/'judgments.json'),'analysis_sha256':sha(f/'result.json'),'status':'HUMAN_DOMAIN_RECORD_NOT_OFFICIAL_ALGORITHM'};dump(dst/'audit.json',out);return out
