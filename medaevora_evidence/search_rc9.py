"""RC9 bounded strategy, abstract quality and Expanded retrieval pilots.
No automatic approval, no native run promotion, no vendor authentication claim.
"""
import hashlib
import json
import re
import time
import uuid
from pathlib import Path
from defusedxml.ElementTree import iterparse
from . import core, access, search_rc6 as S, search_rc8 as V
from .count_integrity import count
from .parsers import json_pairs, reject_constant


def mesh_local(path, terms, year):
    """Stream a locally obtained official annual descriptor XML, exact matches only."""
    p=Path(path)
    if p.is_symlink() or not p.is_file() or p.suffix.lower()!='.xml' or not 0<p.stat().st_size<=1024**3:raise ValueError('ordinary annual descriptor XML required')
    if type(year) is not int or not 1900<=year<=2100:raise ValueError('declared vocabulary year required')
    if not isinstance(terms,list) or not 1<=len(terms)<=20 or any(not isinstance(t,str) or not t.strip() or len(t)>200 for t in terms):raise ValueError('1–20 search labels or descriptor UIs')
    before=core.sha(p); wanted={t.strip().casefold() for t in terms};matches=[];seen=set();root=None;total=0;tree_index={}
    for event,e in iterparse(p,events=('start','end'),forbid_entities=True,forbid_external=True):
        if root is None:
            root=e
            if e.tag!='DescriptorRecordSet':raise ValueError('not descriptor XML')
        if event!='end' or e.tag!='DescriptorRecord':continue
        ui=e.findtext('DescriptorUI',''); label=e.findtext('DescriptorName/String','')
        if not re.fullmatch(r'D(?:[0-9]{6}|[0-9]{9})',ui) or not label.strip() or ui in seen:raise ValueError('invalid/duplicate descriptor')
        seen.add(ui);total+=1
        tree=sorted({x.text or '' for x in e.findall('TreeNumberList/TreeNumber')})
        if any(not re.fullmatch(r'[A-Z][0-9]{2}(?:\.[0-9]{3})*',t) for t in tree):raise ValueError('invalid tree number')
        for t in tree:
            if t in tree_index and tree_index[t][0]!=ui:raise ValueError('ambiguous tree number')
            tree_index[t]=(ui,label)
        aliases=[]
        for concept in e.findall('ConceptList/Concept'):
            for t in concept.findall('TermList/Term'):
                text=t.findtext('String','')
                if text.strip():aliases.append({'label':text,'concept_ui':concept.findtext('ConceptUI',''),'preferred_concept':concept.get('PreferredConceptYN')=='Y','term_ui':t.findtext('TermUI','')})
        hit=wanted & {ui.casefold(),label.casefold(),*(a['label'].casefold() for a in aliases)}
        if hit:matches.append({'descriptor_ui':ui,'preferred_label':label,'matched_inputs':sorted(hit),'tree_numbers':tree,'entry_terms':aliases,'scope_notes':[x.text for x in e.findall('ConceptList/Concept/ScopeNote') if x.text]})
        root.clear()
    if not total or before!=core.sha(p):raise ValueError('empty or changed vocabulary')
    for m in matches:
        roots=m['tree_numbers'];desc={u:l for t,(u,l) in tree_index.items() if any(t.startswith(r+'.') for r in roots) and u!=m['descriptor_ui']}
        m['descendant_count']=len(desc);m['descendant_candidates']=[{'descriptor_ui':u,'preferred_label':l} for u,l in sorted(desc.items())[:100]];m['descendants_capped']=len(desc)>100
        m['parent_candidates']=[{'tree_number':t,'descriptor_ui':tree_index[t][0],'preferred_label':tree_index[t][1]} for t in sorted({r.rsplit('.',1)[0] for r in roots if '.' in r}) if t in tree_index]
    return {'state':'LOCAL_VOCABULARY_CANDIDATES_REVIEW','declared_year':year,'input_sha256':before,'descriptor_count':total,'results':matches,'unmatched':sorted(wanted-{t for m in matches for t in m['matched_inputs']}),'production_ready':False,'note':'Local XML provenance/year must be verified by researcher; entry terms and tree numbers are not automatically approved synonyms or descendants.'}


def proximity(spec):
    """Two-word unordered clauses only; explicit per-platform distances, never assume equivalence."""
    if not isinstance(spec,dict) or set(spec)!={'left','right','distances'}:raise ValueError('left/right/distances required')
    a,b=spec['left'],spec['right']; ds=spec['distances']
    if any(not isinstance(x,str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9]{0,79}',x) or x.upper() in ('AND','OR','NOT','NEAR','NEXT','PRE','W') for x in (a,b)):raise ValueError('only simple single words; complex expressions require native review')
    if not isinstance(ds,dict) or set(ds)!={'pubmed','embase','scopus','wos','cochrane'} or any(type(x) is not int or not 1<=x<=20 for x in ds.values()):raise ValueError('explicit distance 1–20 for each platform')
    q={'pubmed':f'"{a} {b}"[tiab:~{ds["pubmed"]}]','embase':f'({a} NEAR/{ds["embase"]} {b}):ti,ab','scopus':f'TITLE-ABS-KEY({a} W/{ds["scopus"]} {b})','wos':f'TS=({a} NEAR/{ds["wos"]} {b})','cochrane':f'({a} NEAR/{ds["cochrane"]} {b}):ti,ab,kw'}
    return {'state':'DRAFT_NOT_APPROVED','sources':{k:{'query':v,'distance':ds[k],'native_validation_required':True} for k,v in q.items()},'production_ready':False,'note':'Unordered single-word clauses only. Field coverage and distance semantics differ (Embase NEAR/1 means adjacent). Verify each native platform; no equivalent recall claim.'}


def abstract_quality(ledger, rows):
    """Advisory only: preserve every variant and flag likely truncation without overwriting."""
    by={r['record_key']:r for r in rows};out=[]
    for l in ledger:
        texts={v['sha256']:v['text'] for v in l['variants']}
        selected=by[l['record_key']].get('abstract','')
        if selected:texts[core.text_hash(selected)]=selected
        variants=[];prefix=[]
        for h,t in texts.items():
            flags=[];s=t.strip()
            if len(s)<100:flags.append('SHORT_TEXT_REVIEW')
            if re.search(r'(?:\.\.\.|…|\[truncated\]|\[abstract truncated\])\s*$',s,re.I):flags.append('TRUNCATION_MARKER_REVIEW')
            variants.append({'sha256':h,'characters':len(t),'flags':flags})
            base=re.sub(r'(?:\.\.\.|…|\[truncated\]|\[abstract truncated\])\s*$','',s,flags=re.I).strip()
            for h2,t2 in texts.items():
                if h!=h2 and len(base)>=40 and len(t2)>len(base)+20 and t2.startswith(base) and (not t2[len(base):len(base)+1].isalnum() or not base[-1:].isalnum()):prefix.append({'shorter':h,'longer':h2,'state':'PREFIX_DIFFERENCE_REVIEW'})
        out.append({'record_key':l['record_key'],'state':'QUALITY_REVIEW_REQUIRED' if prefix or any(v['flags'] for v in variants) else 'NO_HEURISTIC_FLAG_NOT_VERIFIED' if variants else 'NO_TEXT','variants':variants,'prefix_pairs':prefix,'fullness_verified':False})
    return out


def expanded_page(raw, start, size, total=None, query_id=None):
    """Strict FR count and UID validation; independent of Starter wire format."""
    if len(raw)>5*1024*1024:raise ValueError('oversize response')
    p=V.obj(json.loads(raw,object_pairs_hook=json_pairs,parse_constant=reject_constant))
    if start==1:
        q=V.obj(p['QueryResult']);n=count(q['RecordsFound'],wire=True);qid=str(q['QueryID'])
        if not re.fullmatch(r'[0-9]{1,18}',qid):raise ValueError('invalid query ID')
        data=V.obj(p['Data'])
    else:
        if total is None or not re.fullmatch(r'[0-9]{1,18}',query_id or '') or 'QueryResult' in p:raise ValueError('unexpected retrieve response')
        n=total;qid=query_id;data=p
    rs=V.obj(data['Records'])['records']
    if n==0 and rs in (None,'',{}):records=[]
    else:records=V.obj(rs)['REC']
    if not isinstance(records,list) or len(records)!=max(0,min(size,n-start+1)):raise ValueError('page count mismatch')
    rows=[V.wos_record(r) for r in records]
    ids=[r['id'] for r in rows]
    if len(ids)!=len(set(ids)):raise ValueError('duplicate page UID')
    return n,rows,qid


def expanded_collect(query, destination, max_records=500, page_size=10, vault=False):
    """First native search, then use the returned server query identifier. Bounded staging only."""
    if not isinstance(query,str) or not query.strip() or len(query)>2000 or any(ord(c)<32 and c not in '\r\n\t' for c in query):raise ValueError('invalid query')
    if type(max_records) is not int or not 1<=max_records<=5000 or type(page_size) is not int or not 1<=page_size<=25:raise ValueError('invalid bounded retrieval limits')
    d=Path(destination)
    if d.exists() or d.is_symlink() or not d.parent.is_dir() or d.parent.is_symlink():raise ValueError('new output directory under ordinary existing parent required')
    access.approve(f'确认 WoS Expanded FR 全量有界试检（最多 {max_records} 条；若超限不声称全量）；有授权及本地存储权；query SHA256 '+core.text_hash(query))
    d.mkdir();pages=[];rows=[];ids=set();total=None;qid=None;state='INCOMPLETE';error=None
    core.dump(d/'request.json',{'query':query,'query_sha256':core.text_hash(query),'max_records':max_records,'page_size':page_size,'endpoint':V.WOS,'collection':'WOS','view':'FR'})
    try:
        headers=V.headers('WoS Expanded FR',vault)
        start=1
        while total is None or start<=total:
            size=min(page_size,max_records-start+1)
            if size<1:raise ValueError('record cap exceeded')
            url=V.WOS if start==1 else V.WOS+'/query/'+qid
            params={'count':size,'firstRecord':start,'optionView':'FR'}
            if start==1:params.update(databaseId='WOS',usrQuery=query)
            time.sleep(1);_,raw=S.bounded_json(url,params,headers)
            name=f'page-{start:06}.json';(d/name).write_bytes(raw)
            n,rr,qid=expanded_page(raw,start,size,total,qid)
            pages.append({'first_record':start,'count':size,'file':name,'sha256':core.sha(d/name),'endpoint':url,'query_id':qid})
            total=n
            if total>max_records:state='HIT_LIMIT_EXCEEDED';break
            if ids.intersection(r['id'] for r in rr):raise ValueError('duplicate cross-page UID')
            ids.update(r['id'] for r in rr);rows.extend(rr);start+=size
            core.dump(d/'progress.json',{'state':'INCOMPLETE','pages':pages,'hits':total,'received':len(rows)})
        if total==len(rows) and state!='HIT_LIMIT_EXCEEDED':state='COUNT_AND_UID_MATCH_LOCAL_STAGING'
    except Exception as exc:error='ACCESS_OR_QUOTA_BLOCKED' if isinstance(exc,PermissionError) else type(exc).__name__
    result={'state':state,'hits':total,'received':len(rows),'pages':pages,'error_type':error,'production_ready':False,'native_run':False,'note':'QueryID-bound pagination, not independent UID inventory or vendor authentication. Never enter strict native acceptance directly.'}
    core.dump(d/'records.json',rows);core.dump(d/'result.json',result);return result


def expanded_replay(directory):
    d=Path(directory)
    if d.is_symlink() or not d.is_dir():raise ValueError('invalid staging directory')
    def local(n):
        f=d/n
        if f.is_symlink() or not f.is_file():raise ValueError('invalid staging file')
        return f
    request=core.read(local('request.json'));result=core.read(local('result.json'));rows=core.read(local('records.json'))
    if type(request.get('max_records')) is not int or not 1<=request['max_records']<=5000 or type(request.get('page_size')) is not int or not 1<=request['page_size']<=25 or request.get('endpoint')!=V.WOS or request.get('collection')!='WOS' or request.get('view')!='FR':raise ValueError('invalid staging request')
    if result['state']!='COUNT_AND_UID_MATCH_LOCAL_STAGING' or core.text_hash(request['query'])!=request['query_sha256']:raise ValueError('incomplete staging or query drift')
    expected=1;ids=set();replayed=[];total=None;qid=None
    for page in result['pages']:
        if total is not None and expected>total:raise ValueError('unexpected extra page')
        name=f'page-{expected:06}.json'
        size=min(request['page_size'],request['max_records']-expected+1)
        if page['first_record']!=expected or page['count']!=size or page['file']!=name:raise ValueError('page sequence mismatch')
        f=local(name);raw=f.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=page['sha256']:raise ValueError('page hash mismatch')
        url=V.WOS if expected==1 else V.WOS+'/query/'+qid
        total,rr,qid=expanded_page(raw,expected,size,total,qid)
        if page['endpoint']!=url or page['query_id']!=qid:raise ValueError('query ID/endpoint mismatch')
        if ids.intersection(r['id'] for r in rr):raise ValueError('duplicate UID')
        ids.update(r['id'] for r in rr);replayed.extend(rr);expected+=size
    if total is None or total>request['max_records'] or total!=len(replayed) or replayed!=rows or result['hits']!=total or result['received']!=total:raise ValueError('staging replay mismatch')
    return {'state':'LOCAL_STAGING_REPLAY_MATCH','hits':total,'received':len(replayed),'abstract_present':sum(bool(r['abstract']) for r in replayed),'production_ready':False,'native_run':False}


def snapshot_digest(rows,sources):
    return core.text_hash(json.dumps({'rows':rows,'sources':sources},ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False))


class AbstractCheckpoint:
    """Atomic per-record journal; raw bytes immutable once referenced. Not an export."""
    def __init__(self,base,work,rows,sources):
        self.path=Path(base)/('checkpoint-'+uuid.uuid4().hex);self.path.mkdir();self.work=Path(work)
        self.digest=snapshot_digest(rows,sources);self.files={};self([])

    def __call__(self,entries):
        from .search_rc7 import TERMINAL
        import os
        terminal=[e for e in entries if e['state'] in TERMINAL]
        for e in terminal:
            for field in ('raw_file','fallback_from_raw_file','vendor_before_public_file'):
                if field not in e:continue
                name=e[field];src=self.work/name;dest=self.path/name
                if not re.fullmatch(r'(?:abstract_raw/[0-9]{5}\.(?:json|xml)|(?:epmc-before-fallback|vendor-before-public)-[0-9]{5}\.json)',name) or src.is_symlink() or not src.is_file():raise ValueError('invalid checkpoint evidence path')
                sha=core.sha(src)
                if name in self.files:
                    if sha!=self.files[name] or dest.is_symlink() or core.sha(dest)!=sha:raise ValueError('checkpoint evidence changed')
                    continue
                dest.parent.mkdir(exist_ok=True)
                with dest.open('xb') as f:
                    f.write(src.read_bytes());f.flush();os.fsync(f.fileno())
                if core.sha(dest)!=sha:raise ValueError('checkpoint copy mismatch')
                self.files[name]=sha
        core.dump(self.path/'checkpoint.json',{'state':'CHECKPOINT_NOT_EXPORT','native_digest':self.digest,'entries':terminal,'files':self.files,'production_ready':False})
