"""Supplemental discovery: fixed official endpoints, separate evidence snapshots.
No replacement of native database searches, no automatic access-control workarounds.
"""
import re, uuid, shutil
from pathlib import Path
import requests
from ..core import dump, read, sha, now, text_hash, flat
from ..v3.runtime import retry_after
from ..access import approve
from ..count_integrity import count as checked_count, read_snapshot, verify_manifest
from ..parsers import json_pairs, reject_constant

CT='https://clinicaltrials.gov/api/v2/studies'
EPMC='https://www.ebi.ac.uk/europepmc/webservices/rest'
NCBI='https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi'
MESH='https://id.nlm.nih.gov/mesh/lookup/descriptor'
SOURCES={'clinicaltrials':CT,'epmc':EPMC,'pubmed':NCBI,'mesh':MESH,'ictrp':'https://trialsearch.who.int/','chictr':'https://www.chictr.org.cn/','isrctn':'https://www.isrctn.com/','grey':'https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-04'}
MAX=30*1024*1024

def folder(p,source,query):
    from ..protocol import require_approved
    _,_,protocol_sha=require_approved(p)
    f=Path(p)/'v5'/'supplemental'/source/uuid.uuid4().hex; f.mkdir(parents=True)
    a={'source':source,'endpoint':SOURCES[source],'query':query,'started_at':now(),'protocol_sha256':protocol_sha,'status':'RUNNING','hits':None,'received':0,'scope':'supplemental_not_native_database'};dump(f/'audit.json',a);return f,a

def finish(f,a,rows,status,reason=None):
    if status in ('COUNT_VERIFIED','ZERO_CONFIRMED','REVIEW_REQUIRED','MANUAL_COUNT_MATCH_REVIEW'):
        from ..protocol import require_approved
        try:
            _,_,current=require_approved(Path(f).parents[3])
            if current!=a['protocol_sha256']: raise ValueError('stale')
        except (OSError,ValueError,KeyError): status,reason='STALE_PROTOCOL','PROTOCOL_CHANGED_OR_REVOKED'
    dump(f/'records.json',rows);a.update(status=status,received=len(rows),ended_at=now(),reason=reason,files=[{'file':x.name,'sha256':sha(x)} for x in sorted(f.iterdir()) if x.is_file() and x.name!='audit.json']);dump(f/'audit.json',a);return {**a,'run':f.name}

def authorized_protocol(p):
    from ..protocol import require_approved
    require_approved(p)

def get_json(st,source,url,params):
    # No external URLs, redirects, credentials or browser identities supplied by an Agent.
    if source not in ('clinicaltrials','epmc','pubmed','mesh') or not (url==SOURCES[source] or source=='epmc' and re.fullmatch(re.escape(EPMC)+r'/MED/[1-9][0-9]{0,11}/(?:references|citations)',url)):raise ValueError('未知接口')
    interval=1.0
    if source=='pubmed':
        # Share the managed PubMed bucket and respect configured slower intervals.
        with st.tx() as c: configured=c.execute('SELECT 1 FROM policies WHERE db=?',('pubmed',)).fetchone()
        if configured: interval=max(interval,st.policy('pubmed')['interval'])
    st.reserve(source,interval)
    with requests.get(url,params=params,timeout=(15,60),stream=True,allow_redirects=False,headers={'Accept':'application/json'}) as r:
        if r.status_code in (401,403,429):st.block(source,retry_after(r.headers.get('Retry-After')),'HTTP_'+str(r.status_code));raise PermissionError('HTTP_'+str(r.status_code))
        if r.status_code!=200:raise ValueError('HTTP_'+str(r.status_code))
        chunks=[];n=0
        for chunk in r.iter_content(65536):
            n+=len(chunk)
            if n>MAX:raise ValueError('响应过大')
            chunks.append(chunk)
        import json
        return json.loads(b''.join(chunks),object_pairs_hook=json_pairs,parse_constant=reject_constant)

def trial_record(s):
    p=s['protocolSection']; i=p['identificationModule']; status=p.get('statusModule',{}); design=p.get('designModule',{}); refs=p.get('referencesModule',{}).get('references',[])
    nid=i['nctId'];title=i['briefTitle']
    if not re.fullmatch(r'NCT\d{8}',nid) or not title.strip():raise ValueError('注册记录缺少有效身份')
    return {'id':nid,'title':title,'official_title':i.get('officialTitle'),'secondary_ids':i.get('secondaryIdInfos',[]),'status':status.get('overallStatus'),'start':status.get('startDateStruct',{}),'completion':status.get('completionDateStruct',{}),'last_update':status.get('lastUpdatePostDateStruct',{}),'study_type':design.get('studyType'),'enrollment':design.get('enrollmentInfo',{}),'conditions':p.get('conditionsModule',{}).get('conditions',[]),'has_results':s.get('hasResults'),'references':[{'pmid':x.get('pmid'),'type':x.get('type'),'citation':x.get('citation')} for x in refs],'url':'https://clinicaltrials.gov/study/'+nid}

def trials(st,p,query,max_pages=100):
    authorized_protocol(p)
    if not isinstance(query,str) or not query.strip() or type(max_pages) is not int or not 1<=max_pages<=1000:raise ValueError('需明确检索式及页数上限')
    approve('使用 ClinicalTrials.gov 公共 API 查询（补充证据，不计入十库原始题录）：'+query)
    f,a=folder(p,'clinicaltrials',query); rows=[];ids=set();tokens=set();token=None
    try:
        for page in range(max_pages):
            if sha(Path(p)/'protocol.json')!=a['protocol_sha256']:raise ValueError('方案已变更')
            params={'query.term':query,'format':'json','pageSize':100,'countTotal':'true'}
            # Use documented field-free response for reliability; remove contact/location module before persisting.
            if token:params['pageToken']=token
            data=get_json(st,'clinicaltrials',CT,params)
            if not isinstance(data.get('studies'),list):raise ValueError('缺少 studies')
            count=data.get('totalCount')
            if page==0:
                if type(count)!=int or count<0:raise ValueError('缺少命中数')
                a['hits']=count
            elif count is not None and checked_count(count)!=a['hits']:raise ValueError('分页计数变化')
            token=data.get('nextPageToken')
            if 'nextPageToken' in data and (not isinstance(token,str) or not token.strip() or len(token)>8192):raise ValueError('分页令牌异常')
            batch=[trial_record(x) for x in data['studies']]
            # Minimized page evidence (no investigator contact details). Preserve normalized query results.
            dump(f/f'page-{page+1:05}.json',{'count':count,'has_next':bool(data.get('nextPageToken')),'records':batch})
            for r in batch:
                if r['id'] in ids:raise ValueError('分页重复注册号')
                ids.add(r['id']);rows.append(r)
            token=data.get('nextPageToken')
            if not token:
                good=len(rows)==a['hits'];return finish(f,a,rows,('ZERO_CONFIRMED' if not rows else 'COUNT_VERIFIED') if good else 'PARTIAL',None if good else 'COUNT_MISMATCH')
            if not batch or not isinstance(token,str) or token in tokens:raise ValueError('分页令牌异常')
            tokens.add(token)
        return finish(f,a,rows,'PARTIAL','PAGE_BUDGET')
    except Exception as e:return finish(f,a,rows,'BLOCKED' if isinstance(e,PermissionError) else 'PARTIAL',type(e).__name__)

def citations(st,p,pmid,direction,max_pages=20):
    authorized_protocol(p)
    if not isinstance(pmid,str) or not re.fullmatch(r'[1-9][0-9]{0,11}',pmid) or direction not in ('references','citations') or type(max_pages) is not int or not 1<=max_pages<=100:raise ValueError('PMID/方向/页数不合法')
    approve(f'Europe PMC {direction} PMID {pmid}；仅补充引文候选')
    f,a=folder(p,'epmc',{'seed_pmid':pmid,'direction':direction});rows=[];seen=set()
    key='referenceList' if direction=='references' else 'citationList'; item='reference' if direction=='references' else 'citation'
    try:
        for page in range(1,max_pages+1):
            if sha(Path(p)/'protocol.json')!=a['protocol_sha256']:raise ValueError('方案已变更')
            x=get_json(st,'epmc',f'{EPMC}/MED/{pmid}/{direction}',{'format':'json','page':page,'pageSize':100})
            dump(f/f'page-{page:05}.json',x);count=x.get('hitCount')
            if type(count)!=int or count<0 or (a['hits'] is not None and a['hits']!=count):raise ValueError('引文计数缺失或变化')
            a['hits']=count
            if not isinstance(x.get(key),dict) or item not in x[key]:raise ValueError('缺少明确引文列表')
            batch=x[key][item]
            if not isinstance(batch,list):raise ValueError('引文格式错误')
            for r in batch:
                if not isinstance(r,dict):raise ValueError('引文条目格式异常')
                rid=(r.get('source'),r.get('id'))
                if all(isinstance(v,str) and v.strip() and v==v.strip() for v in rid):
                    if rid in seen:raise ValueError('引文分页重复')
                    seen.add(rid)
                rows.append(r)
            if len(rows)>=count:
                good=len(rows)==count and len(seen)==count
                return finish(f,a,rows,'ZERO_CONFIRMED' if good and count==0 else 'COUNT_VERIFIED' if good else 'REVIEW_REQUIRED','MISSING_IDS_OR_COUNT' if not good else None)
            if not batch:break
        return finish(f,a,rows,'PARTIAL','PAGE_BUDGET_OR_EMPTY_PAGE')
    except Exception as e:return finish(f,a,rows,'BLOCKED' if isinstance(e,PermissionError) else 'PARTIAL',type(e).__name__)

def manual_import(p,manifest,sourcefile):
    authorized_protocol(p);m=read_snapshot(manifest);source=m.get('source')
    if source not in ('ictrp','chictr','isrctn','grey'):raise ValueError('手工补充来源无效')
    if not all(isinstance(m.get(k),str) and m[k].strip() for k in ('query','platform','searched_at','operator','coverage_note','permission_basis')):raise ValueError('缺少人工检索审计字段')
    hits=m.get('hits')
    if hits is not None and (type(hits)!=int or hits<0):raise ValueError('命中数不合法')
    src=Path(sourcefile)
    if src.is_symlink() or not src.is_file() or src.suffix.lower() not in ('.csv','.json') or not 0<src.stat().st_size<=MAX:raise ValueError('支持 CSV/JSON，最大 30 MB')
    original=src.read_bytes();rows=parse_manual(original,src.suffix.lower())
    approve(f'确认 {source} 人工导入 {len(rows)} 条及来源/授权依据；原始导出请保存在本地')
    if src.read_bytes()!=original or read_snapshot(manifest)!=m:raise ValueError('审批期间导入文件或清单已变化')
    f,a=folder(p,source,m['query']);(f/('import'+src.suffix.lower())).write_bytes(original);dump(f/'manifest.json',m);a['hits']=hits
    ids=[flat(r['id']) for r in rows];good=hits==len(rows) and len(set(ids))==len(ids)
    return finish(f,a,rows,'MANUAL_COUNT_MATCH_REVIEW' if good else 'PARTIAL_OR_UNVERIFIED','人工导入不能自动证明覆盖；独立于十库')

def reset(st,source):
    if source not in ('clinicaltrials','epmc','mesh','pubmed'):raise ValueError('未知补充源')
    approve('已核实权限、异常及等待时间，复位 '+source);st.clear(source);return {'reset':source}


def parse_manual(raw,suffix):
    import csv,io,json
    if not 0<len(raw)<=MAX:raise ValueError('补充导入文件超限')
    if suffix=='.csv':
        reader=csv.reader(io.StringIO(raw.decode('utf-8-sig'),newline=''),strict=True)
        header=next(reader,[])
        if not header or any(not h.strip() or h!=h.strip() for h in header) or len(set(h.casefold() for h in header))!=len(header):raise ValueError('补充导入表头异常')
        rows=[]
        for r in reader:
            if len(r)!=len(header):raise ValueError('补充导入列数不一致')
            rows.append(dict(zip(header,r)))
    elif suffix=='.json':rows=json.loads(raw.decode('utf-8-sig'),object_pairs_hook=json_pairs,parse_constant=reject_constant)
    else:raise ValueError('未知补充导入格式')
    if not isinstance(rows,list) or any(not isinstance(r,dict) or any(not isinstance(r.get(k),str) or not r[k].strip() for k in ('id','title')) for r in rows):raise ValueError('需明确文本 id/title 字段')
    return rows


def checked_supplement(folder,protocol_hash):
    """Recheck saved minimized registry pages; no live authentication claim."""
    f=Path(folder);a=read_snapshot(f/'audit.json');src=a.get('source')
    if src!=f.parent.name or src not in SOURCES or a.get('endpoint')!=SOURCES[src] or a.get('protocol_sha256')!=protocol_hash:raise ValueError('补充来源或协议不符')
    verify_manifest(f,a.get('files'));rows=read_snapshot(f/'records.json')
    if not isinstance(rows,list) or checked_count(a.get('received'))!=len(rows):raise ValueError('补充记录计数无效')
    names={x['file'] for x in a['files']}
    if src=='clinicaltrials' and a.get('status') in ('COUNT_VERIFIED','ZERO_CONFIRMED'):
        pages=sorted(n for n in names if re.fullmatch(r'page-\d{5}\.json',n))
        if not pages or pages!=[f'page-{i:05}.json' for i in range(1,len(pages)+1)]:raise ValueError('注册库分页证据缺失')
        joined=[]
        for i,name in enumerate(pages):
            page=read_snapshot(f/name)
            if type(page.get('has_next')) is not bool or page['has_next']!=(i<len(pages)-1) or not isinstance(page.get('records'),list):raise ValueError('注册库分页边界异常')
            if i==0 or page.get('count') is not None:
                if checked_count(page.get('count'))!=checked_count(a.get('hits')):raise ValueError('注册库命中数不符')
            joined.extend(page['records'])
        if joined!=rows or len(rows)!=checked_count(a.get('hits')) or len({r['id'] for r in rows})!=len(rows) or any(not isinstance(r.get('id'),str) or not re.fullmatch(r'NCT[0-9]{8}',r['id']) for r in rows) or a['status']!=('COUNT_VERIFIED' if rows else 'ZERO_CONFIRMED'):raise ValueError('注册库派生记录与最小化分页证据不符')
    elif src in ('ictrp','chictr','isrctn','grey') and a.get('status')=='MANUAL_COUNT_MATCH_REVIEW':
        imports=names & {'import.csv','import.json'}
        if len(imports)!=1 or 'manifest.json' not in names:raise ValueError('补充导入证据缺失')
        name=next(iter(imports));m=read_snapshot(f/'manifest.json')
        if m.get('source')!=src or m.get('query')!=a.get('query') or checked_count(m.get('hits'))!=len(rows) or checked_count(a.get('hits'))!=len(rows) or parse_manual((f/name).read_bytes(),Path(name).suffix)!=rows or len({r['id'].strip() for r in rows})!=len(rows):raise ValueError('补充导入复算不符')
    return a,rows
