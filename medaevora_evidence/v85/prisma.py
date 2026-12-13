"""Audited native-source PRISMA flow draft. Missing sources are not zero."""
import html,json
from pathlib import Path
from collections import Counter
from ..core import read,dump,sha,now
from ..v7 import review as R
from ..v5.evidence import load_dedup
from ..catalog import DB
from ..count_integrity import count,read_snapshot

def checked_stage(s,stage,expected):
    audit,rows=R.consensus(s,stage)
    keys=[x['record_key'] for x in rows]
    expected=list(expected)
    if len(expected)!=len(set(expected)) or len(keys)!=len(set(keys)) or set(keys)!=set(expected):raise ValueError('筛选记录范围不一致')
    counts=Counter(x['decision'] for x in rows)
    if set(counts)-{'include','exclude'} or count(audit['count'])!=len(rows) or count(audit['included'])!=counts['include'] or count(audit['excluded'])!=counts['exclude']:raise ValueError('筛选计数与共识不一致')
    if any(not isinstance(x.get('reason'),str) or not x['reason'].strip() for x in rows):raise ValueError('缺少筛选理由')
    return audit,rows,counts

def flow(p,sid):
    s,a,unique=R.load(p,sid);f,da,raw,_=load_dedup(p,a['dedup_run']);d=f/'reviews'/a['dedup_review'];dr=read_snapshot(d/'audit.json')
    raw_keys={x['record_key'] for x in raw}; mapping=read_snapshot(d/'mapping.json');members=[x['member'] for x in mapping]
    if len(raw_keys)!=len(raw) or set(members)!=raw_keys or len(members)!=len(raw_keys) or set(x['representative'] for x in mapping)!=set(unique) or any(x['representative'] not in raw_keys for x in mapping):raise ValueError('去重映射不完整')
    if count(dr['raw_count'])!=len(raw) or count(dr['retained'])!=len(unique) or count(dr['duplicates_removed'])!=len(raw)-len(unique):raise ValueError('去重计数不一致')
    by=Counter(x['database'] for x in raw); gaps=da['unverified_databases']
    z={'status':'DRAFT_NATIVE_ONLY_NOT_FINAL_PRISMA','scope':a['scope'],'screen_id':sid,'at':now(),'sources':{k:None if k in gaps else by[k] for k in DB},'unverified_databases':gaps,'supplemental_sources':'NOT_INCLUDED','identified_records':len(raw),'duplicates_removed':len(raw)-len(unique),'records_screenable':len(unique),'records_screened':None,'records_excluded':None,'reports_sought':None,'reports_not_retrieved':None,'reports_assessed':None,'reports_excluded':None,'fulltext_exclusion_reasons':None,'included_reports':None,'included_studies':None,'hashes':{'protocol':a['protocol_sha256'],'dedup_audit':a['dedup_audit_sha256'],'screen_audit':sha(s/'audit.json')},'limitations':['只统计已核验原生数据库；补充来源未纳入','未核验数据库不是零命中','未获取全文不计为排除','纳入报告数不能代替独立研究数；需研究家族独立核验']}
    native=[src for src in da['sources'] if 'supplement_plan_sha256' not in src]
    supplement=[src for src in da['sources'] if 'supplement_plan_sha256' in src]
    if any('source_id' in src for src in native):
        z['source_units']={src['source_id']:src['count'] for src in native}
        if native and 'plan_sha256' in native[0]:z['scope_plan_sha256']=native[0]['plan_sha256']
        z['limitations'].insert(0,'按批准范围计划分别计数；同库跨子库重复进入统一去重')
    if supplement:
        report=[e for e in supplement if e['kind']=='supplemental_report'];registry=[e for e in supplement if e['kind']=='registry_record']
        registry_review=registry[0]['registry_review'] if registry else {'state':'NO_REGISTRY_SOURCE_SELECTED','identified':0,'follow_up':0,'excluded':0,'decisions':[]}
        if any(e['registry_review']!=registry_review for e in registry) or sum(e['count'] for e in registry)!=registry_review['identified']:raise ValueError('注册追踪来源计数不一致')
        native_count=sum(by[k] for k in DB);report_count=sum(e['count'] for e in report)
        if native_count+report_count!=len(raw):raise ValueError('报告来源计数不一致')
        z.update(status='DRAFT_SELECTED_SOURCES_REGISTRY_FOLLOWUP_NOT_FINAL_PRISMA',supplemental_sources='SELECTED_REPORTS_INCLUDED_REGISTRY_SEPARATE',supplement_plan_sha256=supplement[0]['supplement_plan_sha256'],supplement_report_sources={e['source_id']:e['count'] for e in report},registry_sources={e['source_id']:e['count'] for e in registry},registry_review={k:v for k,v in registry_review.items() if k!='decisions'},native_identified_records=native_count,supplemental_report_records=report_count)
        z['limitations']=['仅已批准的原生及补充报告范围；未列来源不代表零命中','注册记录独立追踪，不计入报告筛选或独立研究数；待追踪注册记录需人工关联及处置','未获取全文不计为排除','纳入报告数不能代替独立研究数；需研究家族独立核验']
    if (s/'title'/'consensus.json').exists():
        _,title,tc=checked_stage(s,'title',unique);wanted={x['record_key'] for x in title if x['decision']=='include'}
        z.update(records_screened=len(title),records_excluded=tc['exclude'],reports_sought=tc['include']);z['hashes']['title_consensus']=sha(s/'title'/'consensus.json')
        if (s/'fulltext'/'consensus.json').exists():
            _,_,_,inc=R.included(p,sid);keys,found=R.scope(s,'fulltext',unique);ca,full,fc=checked_stage(s,'fulltext',keys)
            missing=wanted-keys
            if sorted(missing)!=ca['not_retrieved'] or len(wanted)!=len(full)+len(missing) or len(inc)!=fc['include']:raise ValueError('全文流程计数不一致')
            reasons=Counter(x['reason'] for x in full if x['decision']=='exclude')
            z.update(reports_not_retrieved=len(missing),reports_assessed=len(full),reports_excluded=fc['exclude'],fulltext_exclusion_reasons=dict(sorted(reasons.items())),included_reports=len(inc));z['hashes']['fulltext_consensus']=sha(s/'fulltext'/'consensus.json')
    elif (s/'fulltext'/'consensus.json').exists():raise ValueError('缺少题摘共识')
    return z

def render(z):
    esc=lambda x:html.escape(str(x),quote=True)
    labels=[('identified_records','已核验来源识别记录'),('duplicates_removed','去重移除'),('records_screenable','待筛选记录'),('records_screened','已筛选记录'),('records_excluded','题摘排除'),('reports_sought','寻求全文报告'),('reports_not_retrieved','全文未获取'),('reports_assessed','全文评估'),('reports_excluded','全文排除'),('included_reports','纳入报告'),('included_studies','独立研究数（待确认）')]
    def fmt(v):return '待核验' if v is None else esc(v)
    cards=''.join('<div class="step">'+esc(l)+'<strong>'+fmt(z[k])+'</strong></div>' for k,l in labels)
    rows=''.join('<tr><td>'+esc(k)+'</td><td>'+fmt(v)+'</td></tr>' for k,v in {**z.get('source_units',z['sources']),**z.get('supplement_report_sources',{})}.items());
    if 'registry_review' in z:
        rr=z['registry_review'];rows+='</table><h2>注册记录（独立追踪，不属于报告）</h2><table>'+''.join('<tr><td>'+esc(k)+'</td><td>'+fmt(v)+'</td></tr>' for k,v in z['registry_sources'].items())+''.join('<tr><td>'+esc(k)+'</td><td>'+fmt(rr[k])+'</td></tr>' for k in ('identified','follow_up','excluded'))
    reasons=''.join('<li>'+esc(k)+'：'+fmt(v)+'</li>' for k,v in (z['fulltext_exclusion_reasons'] or {}).items())
    limits=''.join('<li>'+esc(x)+'</li>' for x in z['limitations'])
    return '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>PRISMA 流程草案</title><style>body{font:16px system-ui,sans-serif;max-width:850px;margin:32px auto;padding:0 20px;color:#193747}.step{border:1px solid #90a4ae;border-radius:8px;padding:12px;margin:8px auto;max-width:520px;display:flex;justify-content:space-between;break-inside:avoid}.step strong{font-size:20px}table{border-collapse:collapse;width:100%}td{border-bottom:1px solid #ccc;padding:8px}@media print{body{margin:0}}</style><h1>PRISMA 2020 数量流程草案</h1><p><strong>'+('已选原生与补充报告；注册记录独立追踪，非最终 PRISMA' if 'registry_review' in z else '仅已核验原生数据库，不是最终 PRISMA 报告')+'</strong></p>'+cards+'<h2>来源计数</h2><table>'+rows+'</table><h2>全文排除原因</h2><ul>'+reasons+'</ul><h2>限制</h2><ul>'+limits+'</ul></html>'

def export(p,sid,dest):
    p=Path(p);dest=Path(dest);z=flow(p,sid);dest.mkdir(parents=True,exist_ok=False)
    dump(dest/'flow.json',z);(dest/'flow.html').write_text(render(z),encoding='utf-8');dump(dest/'manifest.json',{'files':{k:sha(dest/k) for k in ('flow.json','flow.html')}})
    return {'status':z['status'],'files':['flow.json','flow.html','manifest.json']}
