"""Reversible report deduplication, trial links and cohort overlap review.
All inferred relationships are review candidates; no study is excluded automatically.
"""
import csv, itertools, re, uuid, datetime as dt
from collections import defaultdict
from pathlib import Path
from ..core import read,dump,sha,now,norm,doi,ris_write,csv_write
from ..access import approve
from ..v3.research import verified_run
from ..catalog import DB
from ..count_integrity import read_snapshot

DEDUP_REVISION="r1-a16"
from .sources import authorized_protocol

def native_records(p):
    from ..r2 import scopes
    if Path(p).name.startswith(scopes.PREFIX):raise ValueError('子项目仅执行独立检索，正式聚合须在主项目')
    if scopes.plan_enabled(p):return scopes.verified_records(p)
    rows=[];sources=[];gaps=[]
    for db in DB:
        try:
            f,a,rs=verified_run(p,db)
            if any(r.get('database')!=db or not r.get('id') or not r.get('title') for r in rs) or len({r['id'] for r in rs})!=len(rs):raise ValueError('题录身份错误')
            sources.append({'db':db,'audit_sha256':sha(f),'run':f.parent.name})
            rows.extend({**r,'record_key':f'{db}:{f.parent.name}:{i}'} for i,r in enumerate(rs))
        except (OSError,ValueError,KeyError,TypeError):gaps.append(db)
    if not sources:raise ValueError('没有已核验原生快照')
    return rows,sources,gaps

def verified_records(p):
    from ..r2 import supplements
    native=native_records(p)
    return supplements.aggregate(p,native) if supplements.enabled(p) else native

def screening_scope(sources):
    return ('NATIVE_AND_SELECTED_SUPPLEMENT_REPORTS_REGISTRY_TRACKED_SEPARATELY'
            if any('supplement_plan_sha256' in e for e in sources) else 'NATIVE_ONLY_SUPPLEMENTAL_NOT_INCLUDED')

def candidates_for(rows):
    index=defaultdict(list);pairs={};max_pairs=100000
    for r in rows:
        for key,value in [('doi',doi(r.get('doi'))),('pmid',r.get('pmid')),('title',norm(r['title']))]:
            if value:index[(key,value)].append(r['record_key'])
    # Deterministic candidates, no quadratic cross-product on unrelated records.
    for (kind,value),keys in index.items():
        for l,r in itertools.combinations(sorted(set(keys)),2):
            pair=(l,r)
            if pair not in pairs and len(pairs)>=max_pairs:raise ValueError('复核候选超过预算；先处理高频通用题名，不静默截断')
            pairs.setdefault(pair,[]).append(kind)
    return [{'left':l,'right':r,'signals':sorted(k),'decision':'unreviewed'} for (l,r),k in sorted(pairs.items())]

def plan_dedup(p):
    authorized_protocol(p);rows,sources,gaps=verified_records(p);out=candidates_for(rows)
    f=Path(p)/'v5'/'dedup'/uuid.uuid4().hex;f.mkdir(parents=True);dump(f/'records.json',rows);dump(f/'candidates.json',out)
    a={'revision':DEDUP_REVISION,'run':f.name,'created_at':now(),'protocol_sha256':sha(Path(p)/'protocol.json'),'sources':sources,'unverified_databases':gaps,'records':len(rows),'pairs':len(out),'records_sha256':sha(f/'records.json'),'candidates_sha256':sha(f/'candidates.json'),'note':'仅当前已核验数据库；未复核记录保留；无自动删除。'};dump(f/'audit.json',a);return a

def load_dedup(p,run):
    if not isinstance(run,str) or not re.fullmatch(r'[a-f0-9]{32}',run):raise ValueError('无效去重版本')
    f=Path(p)/'v5'/'dedup'/run;a=read_snapshot(f/'audit.json')
    if a.get('revision')!=DEDUP_REVISION or a.get('run')!=run:raise ValueError('旧版或错误去重快照；请重新生成审核版本')
    if sha(f/'records.json')!=a['records_sha256'] or sha(f/'candidates.json')!=a['candidates_sha256']:raise ValueError('去重快照损坏')
    authorized_protocol(p);current,sources,gaps=verified_records(p)
    if sources!=a['sources'] or gaps!=a['unverified_databases'] or sha(Path(p)/'protocol.json')!=a['protocol_sha256']:raise ValueError('原生快照已更新，须重建去重版本')
    rows=read_snapshot(f/'records.json');candidates=read_snapshot(f/'candidates.json')
    if rows!=current or candidates!=candidates_for(current) or type(a.get('records')) is not int or type(a.get('pairs')) is not int or a['records']!=len(rows) or a['pairs']!=len(candidates):raise ValueError('去重快照与原生题录或候选独立复算不一致')
    return f,a,rows,candidates

def review_result(rows,candidates,decisions,reviewer):
    by={r['record_key']:r for r in rows};parent={k:k for k in by};negative=[];seen=set()
    if not isinstance(reviewer,str) or not reviewer.strip() or not isinstance(decisions,list):raise ValueError('需人工审核人和决策数组')
    if len(by)!=len(rows) or len(decisions)>100000:raise ValueError('记录键重复或决策超限')
    def root(k):
        while parent[k]!=k:
            parent[k]=parent[parent[k]];k=parent[k]
        return k
    for d in decisions:
        if not isinstance(d,dict) or set(d)!={'left','right','decision','reason'} or any(not isinstance(d[k],str) or not d[k].strip() for k in d):raise ValueError('复核字段类型错误或缺少依据')
        l,r=d['left'],d['right'];kind=d['decision'];pair=tuple(sorted((l,r)))
        if l==r or l not in by or r not in by or pair in seen or kind not in ('same_report','different_report','uncertain'):raise ValueError('复核决策无效或重复')
        seen.add(pair)
        if kind=='same_report':parent[root(r)]=root(l)
        else:negative.append((l,r))
    if any(root(l)==root(r) for l,r in negative):raise ValueError('传递合并与不同/不确定报告决策冲突')
    groups=defaultdict(list)
    for k in by:groups[root(k)].append(by[k])
    for group in groups.values():
        # O(n) conflict check for the entire transitive group, including bridging records.
        if any(len({(doi(r[k]) if k=='doi' else r[k]) for r in group if r.get(k)})>1 for k in ('doi','pmid')):raise ValueError('DOI/PMID 冲突：保留为独立报告或先核实原始元数据')
    unique=[];mapping=[]
    for group in groups.values():
        rep=max(group,key=lambda r:(sum(bool(v) for v in r.values()),r['record_key']));unique.append(rep)
        mapping.extend({'representative':rep['record_key'],'member':r['record_key']} for r in group)
    unresolved=[c for c in candidates if tuple(sorted((c['left'],c['right']))) not in seen]
    unresolved += [d for d in decisions if d['decision']=='uncertain']
    return unique,mapping,unresolved

def resolve_dedup(p,run,decision_file,reviewer):
    f,a,rows,candidates=load_dedup(p,run);decisions=read_snapshot(decision_file)
    unique,mapping,unresolved=review_result(rows,candidates,decisions,reviewer)
    approve(f'由 {reviewer} 复核 {len(decisions)} 对文献；同一研究的不同报告不得去重；生成独立版本')
    output=f/'reviews'/uuid.uuid4().hex;output.mkdir(parents=True)
    dump(output/'decisions.json',decisions);dump(output/'unique_records.json',unique);dump(output/'mapping.json',mapping);dump(output/'unresolved.json',unresolved);ris_write(output/'unique_records.ris',unique)
    z={'revision':DEDUP_REVISION,'review':output.name,'source_run':run,'reviewer':reviewer,'at':now(),'raw_count':len(rows),'duplicates_removed':len(rows)-len(unique),'retained':len(unique),'unresolved_pairs':len(unresolved),'unverified_databases':a['unverified_databases'],'status':'REVIEW_REQUIRED' if unresolved or a['unverified_databases'] else 'REVIEW_RECORDED','files':{x.name:sha(x) for x in output.iterdir() if x.is_file()},'note':'旧版及原始记录保留；未覆盖未检出的重复；V2 全文队列不会自动切换版本。'};dump(output/'audit.json',z);return z

def verify_review(p,run,review,loaded=None):
    if not isinstance(review,str) or not re.fullmatch(r'[a-f0-9]{32}',review):raise ValueError('无效去重审核版本')
    f,a,rows,candidates=loaded or load_dedup(p,run);r=f/'reviews'/review;b=read_snapshot(r/'audit.json')
    names={'decisions.json','unique_records.json','mapping.json','unresolved.json','unique_records.ris'}
    if b.get('revision')!=DEDUP_REVISION or b.get('review')!=review or b.get('source_run')!=run or set(b.get('files',{}))!=names:raise ValueError('去重审核凭据不完整')
    if any(sha(r/name)!=b['files'][name] for name in names):raise ValueError('去重审核文件哈希异常')
    unique,mapping,unresolved=review_result(rows,candidates,read_snapshot(r/'decisions.json'),b.get('reviewer'))
    for name,expected in [('unique_records.json',unique),('mapping.json',mapping),('unresolved.json',unresolved)]:
        if read_snapshot(r/name)!=expected:raise ValueError('去重审核与人工决定复算不一致')
    for k,v in [('raw_count',len(rows)),('duplicates_removed',len(rows)-len(unique)),('retained',len(unique)),('unresolved_pairs',len(unresolved))]:
        if type(b.get(k)) is not int or b[k]!=v:raise ValueError('去重审核计数不一致')
    if b.get('unverified_databases')!=a['unverified_databases'] or b.get('status')!=('REVIEW_REQUIRED' if unresolved or a['unverified_databases'] else 'REVIEW_RECORDED'):raise ValueError('去重审核范围状态不一致')
    return r,b,unique

def trial_ids(s):return set(re.findall(r'\b(?:NCT\d{8}|ISRCTN\d{8}|CHICTR[A-Z0-9-]*\d{5,})\b',str(s).upper()))

def trial_links(p):
    from ..r2 import supplements as B
    if B.enabled(p):return B.links(p)
    rows,sources,gaps=verified_records(p);matches=[];registry=[]
    for f in sorted((Path(p)/'v5'/'supplemental'/'clinicaltrials').glob('*/audit.json')):
        from .sources import checked_supplement
        try:a,trial_rows=checked_supplement(f.parent,sha(Path(p)/'protocol.json'))
        except (ValueError,OSError,TypeError,KeyError):continue
        if a.get('status') not in ('COUNT_VERIFIED','ZERO_CONFIRMED'):continue
        registry.append({'run':f.parent.name,'status':a['status'],'audit_sha256':sha(f)})
        for t in trial_rows:
            ids=trial_ids(t['id'])|trial_ids(t.get('secondary_ids',[]));pmids={str(x['pmid']) for x in t.get('references',[]) if x.get('pmid') and x.get('type')=='RESULT'}
            for r in rows:
                signal=ids & trial_ids(r.get('abstract','')+' '+r['title']);pmid_match=bool(r.get('pmid') and str(r['pmid']) in pmids)
                if signal or pmid_match:matches.append({'registry_id':t['id'],'record_key':r['record_key'],'signals':sorted(signal)+(['REGISTRY_RESULT_PMID'] if pmid_match else []),'status':'LINK_REVIEW_REQUIRED'})
    x={'matches':matches,'registry_runs':registry,'native_sources':sources,'unverified_databases':gaps,'note':'注册号在摘要中出现不证明报告属于该试验；无匹配不证明未发表。'};dump(Path(p)/'v5'/'trial_links.json',x);return x

def cohort_overlap(p,extracted):
    rows,sources,gaps=verified_records(p);by={r['record_key']:r for r in rows};data=read_snapshot(extracted);known=set();prepared=[]
    if not isinstance(data,list) or len(data)>5000:raise ValueError('队列提取数组最大 5000 条')
    for x in data:
        k=x['record_key'];required=('site','start','end','population','evidence_locator','reviewer')
        if k not in by or k in known or any(not isinstance(x.get(n),str) or not x[n].strip() for n in required):raise ValueError('必须提供已核验题录及人工提取来源、机构、病例时间及人群')
        a,b=dt.date.fromisoformat(x['start']),dt.date.fromisoformat(x['end'])
        if a>b:raise ValueError('病例日期倒置')
        known.add(k);prepared.append((x,a,b))
    sites=defaultdict(list)
    for x,a,b in prepared:sites[norm(x['site'])].append((x,a,b))
    out=[]
    for group in sites.values():
        for (x,a,b),(y,c,d) in itertools.combinations(group,2):
            lo,hi=max(a,c),min(b,d)
            if lo<=hi:
                if len(out)>=100000:raise ValueError('队列候选过多，需拆分审核')
                out.append({'left':x['record_key'],'right':y['record_key'],'overlap_start':str(lo),'overlap_end':str(hi),'overlap_days':(hi-lo).days+1,'same_population_label':norm(x['population'])==norm(y['population']),'evidence':[x['evidence_locator'],y['evidence_locator']],'status':'POTENTIAL_OVERLAP_REVIEW'})
    z={'candidates':out,'reviewed_input_count':len(data),'input_sha256':sha(extracted),'sources':sources,'unverified_databases':gaps,'note':'同机构+时间交集仅提示风险；不推算患者重叠率；未提供机构别名/日期者不能排除重叠。'};dump(Path(p)/'v5'/'cohort_overlap.json',z);return z
