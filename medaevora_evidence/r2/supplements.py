"""B02 fixed, explicitly approved supplemental snapshots. Registry records are not reports.
Local cooperative integrity only; the plan does not attest search comprehensiveness.
"""
import re
from pathlib import Path
from .. import core, protocol as P
from ..access import approve
from ..count_integrity import read_snapshot as read, count
from ..v5 import sources as S
from ..catalog import DB
from . import scopes

DIR='.supplement-plan'
MARKER='.supplement-plan-approval.json'
REG={'clinicaltrials','ictrp','chictr','isrctn'}
REPORT={'epmc','grey'}

def enabled(p):
    d=Path(p)/DIR
    marker=Path(p)/MARKER
    return d.exists() or d.is_symlink() or marker.exists() or marker.is_symlink()

def directory(p):
    p=scopes.anchor_path(p);d=p/DIR
    if d.is_symlink() or (d.exists() and not d.is_dir()):raise ValueError('补充计划目录异常')
    return d

def normalize(spec):
    if not isinstance(spec,list) or not 1<=len(spec)<=100:raise ValueError('需明确补充快照列表（1至100）')
    out=[];seen=set()
    for x in spec:
        if not isinstance(x,dict) or set(x)!={'source','run'} or not isinstance(x['source'],str) or x['source'] not in REG|REPORT or not isinstance(x['run'],str) or not re.fullmatch(r'[a-f0-9]{32}',x['run']):raise ValueError('补充快照来源或版本无效')
        k=(x['source'],x['run'])
        if k in seen:raise ValueError('重复补充快照')
        seen.add(k);out.append(dict(x))
    return sorted(out,key=lambda x:(x['source'],x['run']))

def snapshot(p,x,ph):
    src=x['source'];f=Path(p)/'v5'/'supplemental'/src/x['run']
    if any(q.is_symlink() for q in (f,f.parent,f.parent.parent,f.parent.parent.parent)):raise ValueError('补充证据目录链接异常')
    if any(q.is_symlink() or not q.is_file() or q.stat().st_nlink!=1 or q.stat().st_size>128*1024**2 for q in f.iterdir()):raise ValueError('补充证据文件异常')
    h=core.sha(f/'audit.json');a,rs=S.checked_supplement(f,ph)
    if a.get('scope')!='supplemental_not_native_database':raise ValueError('补充来源证据类别不符')
    allowed=('COUNT_VERIFIED','ZERO_CONFIRMED') if src in ('epmc','clinicaltrials') else ('MANUAL_COUNT_MATCH_REVIEW',)
    if a['status'] not in allowed or count(a['hits'])!=len(rs):raise ValueError('补充来源未完成；不能按零命中处理')
    names={v['file'] for v in a['files']}
    if names!={q.name for q in f.iterdir() if q.name!='audit.json'}:raise ValueError('补充快照存在未登记证据')
    if any(q.is_symlink() or not q.is_file() or q.stat().st_nlink!=1 for q in f.iterdir()):raise ValueError('补充证据文件异常')
    if src=='epmc':
        query=a['query'];direction=query.get('direction') if isinstance(query,dict) else None
        if direction not in ('references','citations') or not isinstance(query.get('seed_pmid'),str) or not re.fullmatch(r'[1-9][0-9]{0,11}',query['seed_pmid']):raise ValueError('引文查询身份无效')
        key,item=('referenceList','reference') if direction=='references' else ('citationList','citation')
        pages=sorted(n for n in names if re.fullmatch(r'page-\d{5}\.json',n))
        if not pages or set(names)!=set(pages)|{'records.json'} or pages!=[f'page-{i:05}.json' for i in range(1,len(pages)+1)]:raise ValueError('引文分页证据缺失')
        joined=[];seen=set()
        for i,n in enumerate(pages):
            page=read(f/n)
            if count(page['hitCount'])!=len(rs) or not isinstance(page.get(key),dict) or not isinstance(page[key].get(item),list):raise ValueError('引文原始页无效')
            batch=page[key][item]
            if not batch and (rs or len(pages)!=1):raise ValueError('引文空页异常')
            for r in batch:
                if not isinstance(r,dict) or any(not isinstance(r.get(k),str) or not r[k].strip() or r[k]!=r[k].strip() for k in ('source','id')):raise ValueError('引文身份缺失')
                rid=(r['source'],r['id'])
                if rid in seen:raise ValueError('引文身份重复')
                seen.add(rid);joined.append(r)
            if i<len(pages)-1 and len(joined)>=len(rs):raise ValueError('引文分页结束后仍有页面')
        if joined!=rs or a['status']!=('COUNT_VERIFIED' if rs else 'ZERO_CONFIRMED'):raise ValueError('引文记录与原始页不一致')
    if core.sha(f/'audit.json')!=h:raise ValueError('补充快照读取期间变化')
    return a,rs,h

def convert(src,run,rs):
    out=[];sid=f'supplemental:{src}:{run}'
    for i,r in enumerate(rs):
        if not isinstance(r,dict) or not isinstance(r.get('id'),str) or not r['id'].strip() or not isinstance(r.get('title'),str) or not r['title'].strip():raise ValueError('补充记录需要原始题名及身份；先人工补齐来源证据')
        k=f'{sid}:{i}'
        if src in REG:
            out.append({**r,'record_key':k,'source_id':sid,'record_kind':'registry_record'});continue
        if src=='grey' and (r.get('record_kind')!='report' or re.fullmatch(r'(?:NCT\d{8}|ISRCTN\d{8}|CHICTR[A-Z0-9-]*\d+)',r['id'],re.I)):raise ValueError('灰色文献须明确为报告，不接受注册号冒充报告')
        if src=='epmc':
            rid=r['source']+':'+r['id'];pmid=r['id'] if r['source']=='MED' else r.get('pmid')
            row=core.record('supplemental:epmc',id=rid,title=r['title'],pmid=pmid,doi=r.get('doi'),authors=r.get('authorString'),year=r.get('pubYear'),journal=r.get('journalTitle') or r.get('journalAbbreviation'),abstract=r.get('abstractText'))
        else:
            row=core.record('supplemental:grey',**{n:r.get(n) for n in ('id','title','pmid','doi','authors','year','journal','abstract','volume','issue','pages','url','type')})
        out.append({**row,'record_key':k,'source_id':sid,'record_kind':'report'})
    if len({r['id'] for r in out})!=len(out):raise ValueError('补充来源内身份重复')
    return out

def inspect(p,spec,ph):
    reports=[];registry=[];entries=[]
    for x in spec:
        a,rs,h=snapshot(p,x,ph);src=x['source'];sid=f"supplemental:{src}:{x['run']}";kind='registry_record' if src in REG else 'supplemental_report'
        converted=convert(src,x['run'],rs);(registry if src in REG else reports).extend(converted)
        entries.append({'source_id':sid,'db':src,'kind':kind,'run':x['run'],'count':len(rs),'state':a['status'],'audit_sha256':h,'query':a['query']})
    return reports,registry,entries

def create(p,spec,reviewer):
    p=scopes.anchor_path(p);spec=normalize(spec);d=directory(p)
    if not P.text(reviewer):raise ValueError('需要人工审核人')
    with P.edit_lock(p):
        if enabled(p):raise ValueError('固定补充计划已存在或残留，不覆盖')
        ph=P.require_approved(p)[2];reports,registry,entries=inspect(p,spec,ph)
        approve('确认固定补充快照清单及覆盖边界；注册记录独立追踪，不进入报告效应量；未列来源不代表零结果')
        if enabled(p) or P.require_approved(p)[2]!=ph or inspect(p,spec,ph)!=(reports,registry,entries):raise ValueError('审批期间证据变化')
        d.mkdir();x={'schema':1,'project_sha256':P.project_digest(p),'protocol_sha256':ph,'spec':spec,'entries':entries,'reviewer':reviewer.strip(),'approved_at':core.now()};core.dump(d/'plan.json',x);core.dump(d/'approval.json',{'state':'APPROVED','plan_sha256':core.sha(d/'plan.json')});core.dump(p/MARKER,{'state':'APPROVED','plan_sha256':core.sha(d/'plan.json')})
    return status(p)

def load(p):
    p=scopes.anchor_path(p);d=directory(p);x=read(d/'plan.json');h=core.sha(d/'plan.json');marker=read(d/'approval.json');ph=P.require_approved(p)[2]
    if not isinstance(x,dict) or set(x)!={'schema','project_sha256','protocol_sha256','spec','entries','reviewer','approved_at'} or type(x['schema']) is not int or x['schema']!=1 or x['project_sha256']!=P.project_digest(p) or x['protocol_sha256']!=ph or normalize(x['spec'])!=x['spec'] or not P.text(x['reviewer']) or not P.text(x['approved_at']) or marker!={'state':'APPROVED','plan_sha256':h} or read(p/MARKER)!=marker:raise ValueError('补充计划审批无效')
    reports,registry,entries=inspect(p,x['spec'],ph)
    if entries!=x['entries'] or core.sha(d/'plan.json')!=h or read(d/'approval.json')!=marker or read(p/MARKER)!=marker:raise ValueError('已批准补充证据发生变化')
    return h,reports,registry,entries

def decision_set(data,keys):
    from ..v7.review import validate_decisions
    if not isinstance(data,list) or any(not isinstance(r,dict) or set(r)!={'record_key','decision','reason'} for r in data):raise ValueError('注册追踪审核字段错误')
    return validate_decisions(data,keys,'title',{})

def independent(p,h,registry,adjudicator):
    d=directory(p);keys={r['record_key'] for r in registry};files=[d/'registry-A.json',d/'registry-B.json'];a,b=[read(f) for f in files]
    reviewers=[a.get('reviewer'),b.get('reviewer'),adjudicator]
    if any(not P.text(v) for v in reviewers) or len({v.strip().casefold() for v in reviewers})!=3 or any(r.get('plan_sha256')!=h for r in (a,b)):raise ValueError('注册记录必须独立审核并绑定计划')
    x,y=[decision_set(r['decisions'],keys) for r in (a,b)];conflicts={k for k in keys if x[k]['decision']!=y[k]['decision'] or x[k]['decision']=='uncertain'}
    return x,y,conflicts,{f.name:core.sha(f) for f in files}

def submit(p,role,reviewer,path):
    if role not in ('A','B') or not P.text(reviewer):raise ValueError('需要独立审核人及A/B角色')
    d=directory(p);h,_,registry,_=load(p);keys={r['record_key'] for r in registry};raw=read(path);dec=decision_set(raw,keys);target=d/f'registry-{role}.json';other=d/f"registry-{'B' if role=='A' else 'A'}.json"
    if not keys:raise ValueError('没有注册记录可审核')
    approve('独立注册记录追踪审核：include表示保留追踪，不代表研究已纳入Meta')
    with P.edit_lock(Path(p)):
        if target.exists() or target.is_symlink() or load(p)[0]!=h or read(path)!=raw or (other.exists() and read(other)['reviewer'].strip().casefold()==reviewer.strip().casefold()):raise ValueError('审核已存在、身份重复或证据变化')
        core.dump(target,{'reviewer':reviewer.strip(),'plan_sha256':h,'decisions':list(dec.values())})
    return {'status':'REGISTRY_REVIEW_RECORDED','count':len(dec)}

def reconcile(p,reviewer,path):
    from ..v7.review import compose
    d=directory(p);h,_,registry,_=load(p);x,y,conflicts,hashes=independent(p,h,registry,reviewer);raw=read(path);dec=decision_set(raw,conflicts);out=compose(x,y,conflicts,dec,set(x));target=d/'registry-consensus.json'
    approve('确认注册追踪分歧裁决；不自动关联或计入独立研究')
    with P.edit_lock(Path(p)):
        if target.exists() or target.is_symlink() or load(p)[0]!=h or independent(p,h,registry,reviewer)[3]!=hashes or read(path)!=raw:raise ValueError('审核期间证据变化或共识已存在')
        core.dump(target,{'plan_sha256':h,'adjudicator':reviewer.strip(),'reviews':hashes,'adjudication':list(dec.values()),'decisions':out})
    return registry_review(p,h,registry)

def registry_review(p,h,registry):
    from ..v7.review import compose
    if not registry:return {'state':'NO_REGISTRY_RECORDS_IN_SELECTED_RUNS','identified':0,'follow_up':0,'excluded':0,'decisions':[]}
    f=directory(p)/'registry-consensus.json'
    if not f.exists() and not f.is_symlink():return {'state':'REGISTRY_REVIEW_PENDING','identified':len(registry),'follow_up':None,'excluded':None,'decisions':[]}
    z=read(f);x,y,conflicts,hashes=independent(p,h,registry,z['adjudicator']);dec=decision_set(z['adjudication'],conflicts);out=compose(x,y,conflicts,dec,set(x))
    if z['plan_sha256']!=h or z['reviews']!=hashes or z['decisions']!=out:raise ValueError('注册追踪共识与独立决定不符')
    return {'state':'REGISTRY_FOLLOWUP_TRIAGED','identified':len(registry),'follow_up':sum(r['decision']=='include' for r in out),'excluded':sum(r['decision']=='exclude' for r in out),'decisions':out,'consensus_sha256':core.sha(f)}

def aggregate(p,native):
    rows,entries,gaps=native;h,reports,registry,supp=load(p);review=registry_review(p,h,registry)
    # Strict native provenance for new route; legacy count-only inputs not admissible.
    out=[]
    for e in entries:
        if 'source_id' in e:out.append(e);continue
        from ..v3.research import verified_run
        f,a,rs=verified_run(p,e['db'],require_native=True)
        if not P.text(a.get('coverage_basis')) or core.sha(f)!=e['audit_sha256']:raise ValueError('补充聚合要求原生覆盖证据')
        out.append({**e,'source_id':e['db'],'count':len(rs)})
    for e in supp:out.append({**e,'supplement_plan_sha256':h,**({'registry_review':{k:v for k,v in review.items() if k!='decisions'}} if e['kind']=='registry_record' else {})})
    if review['state']=='REGISTRY_REVIEW_PENDING':gaps=sorted(set(gaps)|{'registry_review_pending'})
    return rows+reports,out,gaps

def status(p):
    h,reports,registry,entries=load(p);return {'status':'SUPPLEMENT_PLAN_FIXED_NOT_PRODUCTION','plan_sha256':h,'sources':entries,'report_records':reports,'registry_records':registry,'registry_review':registry_review(p,h,registry),'production_ready':False}

def links(p):
    from ..v5.evidence import verified_records,trial_ids
    h,_,registry,_=load(p);rows,_,_=verified_records(p);out=[]
    if len(registry)*len(rows)>2_000_000:raise ValueError('注册关联组合超出当前受限路径预算；需独立人工追踪')
    for t in registry:
        ids=trial_ids(t['id'])|trial_ids(t.get('secondary_ids',[]));pmids={str(v['pmid']) for v in (t.get('references') or []) if isinstance(v,dict) and v.get('pmid') and v.get('type')=='RESULT'}
        for r in rows:
            hits=ids & trial_ids(r.get('title','')+' '+r.get('abstract',''));pm=bool(r.get('pmid') and r['pmid'] in pmids)
            if hits or pm:out.append({'registry_key':t['record_key'],'report_key':r['record_key'],'signals':sorted(hits)+(['REGISTRY_RESULT_PMID'] if pm else []),'status':'LINK_REVIEW_REQUIRED'})
            if len(out)>100000:raise ValueError('注册关联候选超限')
    return {'status':'CANDIDATE_LINKS_ONLY','plan_sha256':h,'matches':out,'note':'关联不证明报告归属；无匹配不证明未发表'}
