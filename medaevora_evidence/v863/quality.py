"""Strict result-level analysis contract and evidence-bound draft reports.
Trusted local researchers; consistency checks are not semantic or causal proof.
"""
import html, uuid, math
from pathlib import Path
from ..core import dump, sha, now
from ..quality_io import read, load_bound, unchanged
from ..access import approve
from ..v7 import review as R, meta
from ..v86 import families
from ..v83 import appraisal

FIELDS=('outcome','timepoint','population','comparison','direction','unit','effect_basis','independence_review','metric','zero_policy')
SEMANTIC=('outcome','timepoint','population','comparison','direction','unit','effect_basis','metric','treatment','control','population_version','effect_scale')
DATA={**{k:{'events_t','n_t','events_c','n_c'} for k in ('RR','OR','RD')},**{k:{'mean_t','sd_t','n_t','mean_c','sd_c','n_c'} for k in ('MD','SMD_HEDGES')},**{k:{'estimate','se'} for k in ('HR','SMD','GENERIC_LOG_RR','GENERIC_LOG_OR')}}
MODELS=('common_effect','REML_HK','REML_modified_HK')

def nonblank(x):return isinstance(x,str) and bool(x.strip())
def names(a,b):
    if not nonblank(a) or not nonblank(b) or a.strip().casefold()==b.strip().casefold():raise ValueError('需要两名独立人工审核者')

def family(p,sid,fid):
    s,_,_,_=R.included(p,sid);d=s/'v86_families'/R.uid(fid);a=read(d/'audit.json');spec=read(d/'mapping.json');_,snap,n=families.validate(p,sid,spec)
    if a['snapshot']!=snap or a['mapping_sha256']!=sha(d/'mapping.json') or type(a['studies']) is not int or a['studies']!=n:raise ValueError('研究家族映射或源证据已失效')
    mapping={r['record_key']:set(r['study_ids']) for r in spec['reports']}
    ids=set().union(*mapping.values()) if mapping else set()
    if len({x.casefold() for x in ids})!=len(ids):raise ValueError('研究ID大小写冲突')
    return s,mapping,{'family_audit':sha(d/'audit.json'),'family_mapping':sha(d/'mapping.json'),'protocol':sha(p/'protocol.json'),'screen':sha(s/'audit.json'),'fulltext_consensus':sha(s/'fulltext'/'consensus.json')}

def scale(metric):return 'log_ratio' if metric in ('HR','GENERIC_LOG_RR','GENERIC_LOG_OR') else 'standardized_mean_difference' if metric=='SMD' else 'raw_groups'

def validate_contract(p,sid,spec):
    if set(spec)!={'family_id','reviewer_a','reviewer_b','plan','treatment','control','population_version','primary_model','study_disposition'}:raise ValueError('分析约束字段不完整或存在未定义字段')
    names(spec['reviewer_a'],spec['reviewer_b']);s,mapping,snap=family(p,sid,spec['family_id']);plan=spec['plan']
    if not isinstance(plan,dict) or set(plan)!=set(FIELDS)|{'not_used_reports'} or any(not nonblank(plan[k]) for k in FIELDS) or plan['metric'] not in DATA or plan['zero_policy'] not in ('reject','0.5_all_cells'):raise ValueError('需要完整预设分析方案')
    if any(not nonblank(spec[k]) for k in ('treatment','control','population_version')) or spec['treatment'].strip().casefold()==spec['control'].strip().casefold() or spec['primary_model'] not in MODELS:raise ValueError('组别、人群版本或主模型无效')
    # Conservative: one common estimand, population version, outcome and timepoint per contract.
    disp=spec['study_disposition'];ids=set().union(*mapping.values()) if mapping else set()
    if not isinstance(disp,dict) or set(disp)!=ids:raise ValueError('必须逐一说明全部已映射研究是否进入本结局')
    selected={}
    for study,r in disp.items():
        if not isinstance(r,dict) or set(r)!={'record_key','reason'} or not nonblank(r['reason']):raise ValueError('每项研究须有选择报告或未进入分析理由')
        k=r['record_key']
        if k is not None:
            if k not in mapping or study not in mapping[k] or k in selected.values():raise ValueError('研究与原报告不匹配或同一报告重复计权')
            selected[study]=k
    if len(selected)<2:raise ValueError('至少选择两项独立研究')
    omitted=plan['not_used_reports']
    if not isinstance(omitted,dict) or set(omitted)!=set(mapping)-set(selected.values()) or any(not nonblank(v) for v in omitted.values()):raise ValueError('必须逐篇说明未参与本结局的报告')
    return s,snap,selected

def template(p,sid,fid,path):
    _,mapping,_=family(p,sid,fid)
    from ..v86.deployment import save_new
    spec={'family_id':fid,'reviewer_a':'','reviewer_b':'','plan':{**dict.fromkeys(FIELDS,''),'not_used_reports':{}},'treatment':'','control':'','population_version':'','primary_model':'REML_modified_HK','study_disposition':{i:{'record_key':None,'reason':''} for i in sorted(set().union(*mapping.values()))}}
    save_new(path,spec);return {'status':'DRAFT_CONTRACT','studies':len(spec['study_disposition'])}

def register(p,sid,path):
    spec,source_hash=load_bound(path);s,snap,_=validate_contract(p,sid,spec);approve('两名人工研究者确认研究家族、结局/时间点/组别、人群、效应依据和主模型；该声明不能证明研究独立或原文语义正确')
    unchanged(path,source_hash)
    if validate_contract(p,sid,spec)[1]!=snap:raise ValueError('审批期间证据变化')
    d=s/'v863_contracts'/uuid.uuid4().hex;d.mkdir(parents=True,exist_ok=False);dump(d/'contract.json',spec);dump(d/'audit.json',{'id':d.name,'snapshot':snap,'contract_sha256':sha(d/'contract.json'),'at':now()});return {'id':d.name,'status':'HUMAN_CONTRACT_RECORDED','plan':{**spec['plan'],'quality_contract_id':d.name}}

def load(p,sid,cid):
    s,_,_,_=R.included(p,sid);d=s/'v863_contracts'/R.uid(cid);spec=read(d/'contract.json');a=read(d/'audit.json');_,snap,selected=validate_contract(p,sid,spec)
    if a['id']!=cid or a['snapshot']!=snap or a['contract_sha256']!=sha(d/'contract.json'):raise ValueError('分析约束或上游证据已失效')
    return spec,selected,sha(d/'audit.json')

def extraction_template(p,sid,cid,path):
    spec,selected,_=load(p,sid,cid);s,_,_,inc=R.included(p,sid);plan=spec['plan'];expected={k:plan[k] for k in SEMANTIC if k in plan};expected.update(treatment=spec['treatment'],control=spec['control'],population_version=spec['population_version'],effect_scale=scale(plan['metric']))
    from ..v86.deployment import save_new
    rows=[{'study_id':i,'record_key':k,'locator':'','file_sha256':inc[k]['file_sha256'],'data':dict.fromkeys(sorted(DATA[plan['metric']])),'semantics':expected,'field_locators':dict.fromkeys(sorted(DATA[plan['metric']]),'')} for i,k in sorted(selected.items())]
    save_new(path,rows);return {'status':'DRAFT_EXTRACTION_NOT_DATA','rows':len(rows)}

def validate_rows(p,sid,plan,rows):
    spec,selected,h=load(p,sid,plan['quality_contract_id'])
    if {k:v for k,v in plan.items() if k!='quality_contract_id'}!=spec['plan']:raise ValueError('分析计划偏离已审批约束')
    if not isinstance(rows,list) or len(rows)!=len(selected):raise ValueError('研究未完整覆盖或重复')
    expected={k:plan[k] for k in SEMANTIC if k in plan};expected.update(treatment=spec['treatment'],control=spec['control'],population_version=spec['population_version'],effect_scale=scale(plan['metric']))
    seen=set()
    for r in rows:
        if not isinstance(r,dict) or set(r)!={'study_id','record_key','locator','file_sha256','data','semantics','field_locators'}:raise ValueError('严格提取记录字段无效')
        i=r['study_id'];k=r['record_key']
        if i in seen or i not in selected or selected[i]!=k:raise ValueError('研究ID重复、报告错配或研究未预设')
        seen.add(i)
        if r['semantics']!=expected:raise ValueError('结局、时间点、组别、效应方向、人群版本、单位或效应依据不一致')
        keys=DATA[plan['metric']]
        if not isinstance(r['data'],dict) or set(r['data'])!=keys or not isinstance(r['field_locators'],dict) or set(r['field_locators'])!=keys or any(not nonblank(v) for v in r['field_locators'].values()):raise ValueError('数据类型或逐字段来源定位缺失；禁止隐式转换')
        meta.effect(r,plan['metric'],plan['zero_policy'])
    return h

def validated_analysis(p,sid,aid):
    base=meta.run(p,sid,aid);plan=base['plan']
    if 'quality_contract_id' not in plan:raise ValueError('旧版探索性分析；正式质量报告须先注册严格分析约束并重新提取')
    s,_,_,_=R.included(p,sid);f=s/'analysis'/R.uid(aid);rows=read(f/'agreed.json');spec,_,h=load(p,sid,plan['quality_contract_id'])
    return base,rows,spec,{'analysis_audit':sha(f/'audit.json'),'contract_audit':h,'analysis_result':sha(f/'result.json')}

def validate_assessment(data,base,rows):
    if not isinstance(data,dict) or set(data)!={'reviewer_a','reviewer_b','appraisal','characteristics','baseline_risk'}:raise ValueError('质量评价字段不完整')
    names(data['reviewer_a'],data['reviewer_b']);studies={r['study_id'] for r in rows}; estimable={r['study_id'] for r in base['studies']}
    appraisal.validate(data['appraisal'],studies,base['plan']) # include nonestimable in RoB, too
    chars=data['characteristics']
    if not isinstance(chars,list) or len(chars)!=len(studies):raise ValueError('研究特征须覆盖全部提取研究')
    by={r['study_id']:r for r in rows};seen=set()
    for c in chars:
        if set(c)!={'study_id','design','setting','recruitment','sample_description','locator','file_sha256'} or c['study_id'] not in by or c['study_id'] in seen:raise ValueError('研究特征记录错误')
        i=c['study_id'];seen.add(i)
        if any(not nonblank(c[k]) for k in ('design','setting','recruitment','sample_description','locator')) or c['file_sha256']!=by[i]['file_sha256']:raise ValueError('研究特征缺少来源或全文错配；未知请明确记录')
        risk=next(r for r in data['appraisal']['risk_of_bias'] if r['study_id']==i)
        if c['design']!=risk['design']:raise ValueError('研究设计与偏倚评价不一致')
    risk=data['baseline_risk']
    if risk is not None:
        if base['metric'] not in ('RR','OR') or not isinstance(risk,dict) or set(risk)!={'risk','source','rationale'} or not nonblank(risk['source']) or not nonblank(risk['rationale']):raise ValueError('绝对效应仅支持有明确基线风险依据的RR/OR')
        v=meta.num(risk['risk'])
        if not 0<v<1:raise ValueError('基线风险须介于0与1之间')
    return estimable

def save_assessment(p,sid,aid,path):
    base,rows,spec,snap=validated_analysis(p,sid,aid);data,source_hash=load_bound(path);validate_assessment(data,base,rows);approve('本人确认两名研究者已复核研究特征、结果层级RoB、GRADE及基线风险；不是官方评分算法')
    unchanged(path,source_hash)
    if validated_analysis(p,sid,aid)[3]!=snap:raise ValueError('分析证据变化')
    d=p/'v7'/'screen'/R.uid(sid)/'analysis'/R.uid(aid)/'v863_assessments'/uuid.uuid4().hex;d.mkdir(parents=True,exist_ok=False);dump(d/'assessment.json',data);dump(d/'audit.json',{'id':d.name,'snapshot':snap,'assessment_sha256':sha(d/'assessment.json'),'at':now()});return {'id':d.name,'status':'HUMAN_ASSESSMENT_RECORDED'}

def assessment_template(p,sid,aid,path):
    base,rows,_,_=validated_analysis(p,sid,aid)
    from ..v86.deployment import save_new
    # No prefilled clinical judgment or domain scores.
    spec={'reviewer_a':'','reviewer_b':'','appraisal':{'outcome':base['plan']['outcome'],'timepoint':base['plan']['timepoint'],'risk_of_bias':[{'study_id':r['study_id'],'tool':'','version':'','design':'','overall':'','overall_rationale':'','locator':'','domains':{}} for r in rows],'grade':{'certainty':'','starting_basis':'','overall_rationale':'','domains':{k:{'judgment':'','rationale':''} for k in appraisal.GRADE}}},'characteristics':[{'study_id':r['study_id'],'design':'','setting':'','recruitment':'','sample_description':'','locator':'','file_sha256':r['file_sha256']} for r in rows],'baseline_risk':None};save_new(path,spec);return {'status':'DRAFT_ASSESSMENT'}

def report_data(p,sid,aid,qid):
    base,rows,spec,snap=validated_analysis(p,sid,aid);d=p/'v7'/'screen'/R.uid(sid)/'analysis'/R.uid(aid)/'v863_assessments'/R.uid(qid);a=read(d/'audit.json');data=read(d/'assessment.json')
    if a['id']!=qid or a['snapshot']!=snap or a['assessment_sha256']!=sha(d/'assessment.json'):raise ValueError('评价或上游分析已失效')
    estimable=validate_assessment(data,base,rows);model=spec['primary_model']
    if model=='common_effect':m=base['common_effect'];estimate,ci=m['estimate'],m['ci95']
    else:
        from ..v7.advanced import compare
        m=compare(base);estimate,ci=m['estimate'],m['ci95_HK' if model=='REML_HK' else 'ci95_modified_HK']
    risk=data['baseline_risk'];absolute=None;note='未指定适用基线风险，不估算绝对效应。'
    if risk is not None:
        r=risk['risk'];convert=(lambda x:r*x) if base['metric']=='RR' else (lambda x:r*x/(1-r+r*x));vals=[convert(x) for x in [estimate,*ci]]
        if all(math.isfinite(v) and 0<=v<=1 for v in vals):absolute={'control_per_1000':1000*r,'intervention_per_1000':1000*vals[0],'intervention_ci95_per_1000':[1000*x for x in vals[1:]],'difference_per_1000':1000*(vals[0]-r),'difference_ci95_per_1000':[1000*(x-r) for x in vals[1:]],'source':risk['source'],'rationale':risk['rationale']};note='条件于指定基线风险；区间未传播基线风险不确定性。'
        else:note='指定基线风险与RR区间产生超出概率范围的结果，不截断、不报告绝对效应；需人工复核。'
    # Counts only from raw independent arms and only estimable studies. No fabricated generic effect sample sizes.
    raw=[r['data'] for r in rows if r['study_id'] in estimable];participants=sum(r['n_t']+r['n_c'] for r in raw) if all('n_t' in r and 'n_c' in r for r in raw) else None
    grade=data['appraisal']['grade'];snap.update(assessment_audit=sha(d/'audit.json'))
    sof={'outcome':base['plan']['outcome'],'timepoint':base['plan']['timepoint'],'population':base['plan']['population'],'comparison':base['plan']['comparison'],'direction':base['plan']['direction'],'unit':base['plan']['unit'],'effect_basis':base['plan']['effect_basis'],'metric':base['metric'],'model':model,'estimate':estimate,'ci95':ci,'studies':len(estimable),'participants':participants,'nonestimable':base['nonestimable'],'certainty':grade['certainty'],'grade':grade,'absolute':absolute,'absolute_note':note}
    # Controlled draft claims only, no generative inference or bibliography fabrication.
    claims=[{'id':'C001','text':f"{sof['outcome']}（{sof['timepoint']}）：{sof['studies']} 项可估计研究；{sof['metric']}={estimate:.6g}（95% CI {ci[0]:.6g}–{ci[1]:.6g}），预设主模型 {model}。",'source':'sof.json','fields':['outcome','timepoint','studies','metric','estimate','ci95','model']},{'id':'C002','text':f"人工 GRADE 记录：{grade['certainty']}；需独立研究者最终审核。",'source':'sof.json','fields':['certainty']}]
    return {'status':'DRAFT_HUMAN_REVIEW_REQUIRED','snapshot':snap,'sof':sof,'claims':claims,'characteristics':data['characteristics'],'risk_of_bias':data['appraisal']['risk_of_bias'],'study_disposition':spec['study_disposition'],'limitations':['仅当前结局和预设人群；上游研究家族和数据语义为人工声明，不证明患者独立性。','RoB及GRADE是人工判断的结构化记录，不是官方量表自动算法。','未核验数据库及补充来源不代表零结果；不宣称系统评价完整。','离线候选版：原生证据局部复算不证明供应商来源真实性；旧计数快照仅供探索，正式使用前必须完成真机验收。']}


def render(data):
    e=lambda x:html.escape(str(x),quote=True);s=data['sof'];risk=data['risk_of_bias'];chars=data['characteristics']
    def table(headers,rows):return '<table><thead><tr>'+''.join('<th>'+e(x)+'</th>' for x in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+e(x)+'</td>' for x in r)+'</tr>' for r in rows)+'</tbody></table>'
    out=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>科研质量复核草案</title><style>body{font:15px system-ui;max-width:1100px;margin:30px auto;padding:0 18px;color:#183447}table{border-collapse:collapse;width:100%;margin-bottom:20px}td,th{padding:8px;border:1px solid #bbb;text-align:left;overflow-wrap:anywhere}th{background:#e7eef2}h1,h2{color:#24566b}svg{max-width:100%;height:auto}@media print{tr{break-inside:avoid}}</style><h1>科研质量复核草案</h1><p>待人工审核，非正式论文或临床结论。</p><h2>证据概要（SoF）</h2>',table(['结局/时间点','指标/模型','效应（95% CI）','研究数','人数（可估计研究）','人工证据确定性'],[[s['outcome']+' / '+s['timepoint'],s['metric']+' / '+s['model'],f"{s['estimate']:.6g} [{s['ci95'][0]:.6g}, {s['ci95'][1]:.6g}]",s['studies'],s['participants'] if s['participants'] is not None else '未核验',s['certainty']]]),'<p>'+e(s['population']+' | '+s['comparison']+' | '+s['direction']+' | '+s['unit']+' | '+s['effect_basis'])+'</p>','<p>'+e(s['absolute_note'])+'</p>']
    if s['absolute'] is not None:
        a=s['absolute'];out.append(table(['对照每千人','干预每千人（95% CI）','差值每千人（95% CI）','基线来源'],[[f"{a['control_per_1000']:.1f}",f"{a['intervention_per_1000']:.1f} {a['intervention_ci95_per_1000']}",f"{a['difference_per_1000']:.1f} {a['difference_ci95_per_1000']}",a['source']]]))
    out+=['<h2>研究处置及不可估计研究</h2>',table(['Study ID','选用报告','理由'],[[k,v['record_key'] or '未进入本结局分析',v['reason']] for k,v in data['study_disposition'].items()]),table(['不可估计研究','原因'],[[x['study_id'],x['reason']] for x in s['nonestimable']]),'<h2>GRADE 五域及依据</h2>',table(['域','判断','依据'],[[k,v['judgment'],v['rationale']] for k,v in s['grade']['domains'].items()]),'<p>'+e(s['grade']['overall_rationale'])+'</p><h2>研究特征</h2>',table(['Study ID','设计','机构/场景','纳入时间','样本描述','定位'],[[r[k] for k in ('study_id','design','setting','recruitment','sample_description','locator')] for r in chars]),'<h2>偏倚风险总体判断</h2>',table(['研究','工具','总体','依据'],[[r['study_id'],r['tool'],r['overall'],r['overall_rationale']] for r in risk]),'<h2>偏倚风险逐域记录</h2>',table(['研究','工具','域','判断','依据','定位'],[[r['study_id'],r['tool'],k,v['judgment'],v['rationale'],v['locator']] for r in risk for k,v in r['domains'].items()]),'<h2>可追溯结果陈述</h2>',''.join('<p>'+e(c['id']+' '+c['text'])+'</p>' for c in data['claims']),'<h2>限制</h2>',''.join('<p>'+e(x)+'</p>' for x in data['limitations']),'</html>'];return ''.join(out)

def rob_svg(data):
    # Do not conflate tools; visualize only parallel RoB2 rows with known categories.
    rows=[r for r in data['risk_of_bias'] if r['tool']=='RoB2_parallel'];e=lambda x:html.escape(str(x),quote=True);keys=list(appraisal.ROB2)+['overall'];h=95+34*len(rows);out=[f'<svg xmlns="http://www.w3.org/2000/svg" width="760" height="{h}" viewBox="0 0 760 {h}"><rect width="760" height="{h}" fill="white"/><g font-family="Arial,sans-serif" font-size="13" fill="#193747"><text x="12" y="21">RoB 2 parallel RCT — human recorded judgments</text>']
    for j,k in enumerate(keys):out.append(f'<text x="{310+j*75}" y="47" text-anchor="middle">{("D"+str(j+1)) if j<5 else "Overall"}</text>')
    for i,r in enumerate(rows):
        y=68+i*34;out.append(f'<text x="12" y="{y+4}">{e(r["study_id"])}</text>')
        for j,k in enumerate(keys):
            v=r['overall'] if k=='overall' else r['domains'][k]['judgment'];color,symbol={'low':('#287c55','+'),'some_concerns':('#f3c45c','?'),'high':('#bf4040','−')}[v];x=310+j*75;out.append(f'<circle cx="{x}" cy="{y}" r="11" fill="{color}"><title>{e(k+": "+v)}</title></circle><text x="{x}" y="{y+5}" text-anchor="middle" fill="{("#202020" if v=="some_concerns" else "white")}">{symbol}</text>')
    out.append(f'<text x="12" y="{h-10}">+ Low | ? Some concerns | − High | Other tools shown in table only</text></g></svg>');return ''.join(out)

def export(p,sid,aid,qid,dest):
    data=report_data(p,sid,aid,qid);dest=Path(dest);dest.mkdir(parents=True,exist_ok=False);dump(dest/'sof.json',data['sof']);dump(dest/'quality.json',data);dump(dest/'claims.json',{'source_sha256':sha(dest/'sof.json'),'claims':data['claims']});(dest/'report.html').write_text(render(data),encoding='utf-8');(dest/'rob2.svg').write_text(rob_svg(data),encoding='utf-8');files=('sof.json','quality.json','claims.json','report.html','rob2.svg');dump(dest/'manifest.json',{'snapshot':data['snapshot'],'files':{k:sha(dest/k) for k in files}});return {'status':data['status'],'files':list(files)+['manifest.json']}

def verify(p,sid,aid,qid,dest):
    data=report_data(p,sid,aid,qid);dest=Path(dest);m=read(dest/'manifest.json');files={'sof.json','quality.json','claims.json','report.html','rob2.svg'}
    if dest.is_symlink() or {p.name for p in dest.iterdir()}!=files|{'manifest.json'} or any(p.is_symlink() or not p.is_file() or p.stat().st_nlink!=1 for p in dest.iterdir()) or set(m['files'])!=files or m['snapshot']!=data['snapshot'] or any(sha(dest/k)!=m['files'][k] for k in files):raise ValueError('质量报告文件或上游证据已变化')
    if read(dest/'quality.json')!=data or read(dest/'sof.json')!=data['sof'] or read(dest/'claims.json')!={'source_sha256':sha(dest/'sof.json'),'claims':data['claims']} or (dest/'report.html').read_text(encoding='utf-8')!=render(data) or (dest/'rob2.svg').read_text(encoding='utf-8')!=rob_svg(data):raise ValueError('报告内容与重新计算结果不符')
    return {'status':'DRAFT_CONTENT_MATCH','clinical_verification':False}
