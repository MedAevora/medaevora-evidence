import os, time, json, re
import requests
from .core import dump, record, newrun, finish, status, authorized
from .parsers import pubmed_xml, json_pairs, reject_constant, MAX_BYTES
from .v3 import runtime
from .count_integrity import count, exact_query_echo, pubmed_has_errors, pubmed_blocking_warning
from .native_scope import wos_uid, scopus_identity
from urllib.parse import urlencode

class AccessError(Exception): pass
class StopSearch(Exception): pass
class HTTP:
    def __init__(self,folder,interval): self.folder=folder; self.n=0; self.interval=interval; self.session=requests.Session()
    def get(self,url,params,headers=None,ext='json'):
        for attempt in range(3):
            time.sleep(self.interval)
            runtime.pace()
            try:
                if len(urlencode(params))>1800 and url.startswith('https://eutils.ncbi.nlm.nih.gov/entrez/eutils/'):
                    r=self.session.post(url,data=params,headers=headers,timeout=60,allow_redirects=False)
                else:r=self.session.get(url,params=params,headers=headers,timeout=60,allow_redirects=False)
            except requests.RequestException:
                if attempt==2:
                    runtime.trip('NETWORK_FAILURE',60)
                    raise StopSearch('网络连接失败') from None
                time.sleep(2**attempt); continue
            if r.status_code in (401,403,429):
                runtime.response(r.status_code,r.headers if runtime.active() else {})
            if r.status_code in (401,403,429): raise AccessError(f'HTTP {r.status_code}：认证、授权或配额限制；停止请求')
            if r.status_code in (500,502,503,504) and attempt<2: time.sleep(2**attempt); continue
            if r.status_code in (500,502,503,504): runtime.trip('HTTP_5XX',60)
            if r.status_code!=200: raise StopSearch(f'HTTP {r.status_code}：请检查检索语法或接口')
            self.n+=1; (self.folder/f'raw_{self.n:05}.{ext}').write_bytes(r.content)
            if len(r.content)>MAX_BYTES: raise StopSearch('API 响应超出题录大小上限')
            return json.loads(r.content,object_pairs_hook=json_pairs,parse_constant=reject_constant) if ext=='json' else r.content
        raise StopSearch('请求失败')

def pubmed(h,s,a,rs):
    base='https://eutils.ncbi.nlm.nih.gov/entrez/eutils/'
    auth={'tool':'MetaSearchStudio'}
    if os.getenv('NCBI_EMAIL'): auth['email']=os.environ['NCBI_EMAIL']
    if os.getenv('NCBI_API_KEY'): auth['api_key']=os.environ['NCBI_API_KEY']
    # Freeze an explicit UID inventory in the same ESearch response as Count and History.
    raw=h.get(base+'esearch.fcgi',dict(auth,db='pubmed',term=s['query'],retmode='json',retmax=10000,retstart=0,usehistory='y'))
    if pubmed_has_errors(raw):raise StopSearch('NCBI 检索错误')
    data=raw.get('esearchresult')
    if pubmed_has_errors(data):raise StopSearch('NCBI 返回检索语法错误')
    a['hits']=count(data.get('count'),wire=True)
    if a['hits']>10000: raise StopSearch('PubMed ESearch 超过 10,000；采用 NCBI EDirect 或经审核的分层检索后导入，禁止截断')
    warnings=pubmed_blocking_warning(raw) or pubmed_blocking_warning(data)
    a['query_translation']=data.get('querytranslation')
    if not isinstance(a['query_translation'],str) or not a['query_translation'].strip():raise StopSearch('缺少 NCBI 检索转换回显')
    if warnings:a['warnings'].append('NCBI 存在检索警告；须人工核验原始响应，不确认完整或零命中')
    expected=data.get('idlist')
    if not isinstance(expected,list) or len(expected)!=a['hits'] or any(not isinstance(x,str) or not re.fullmatch(r'[1-9][0-9]*',x) for x in expected) or len(set(expected))!=len(expected):raise StopSearch('ESearch UID 清单与命中数不一致')
    if 'retstart' in data and count(data['retstart'],wire=True)!=0:raise StopSearch('ESearch 返回起始位置不符')
    dump(h.folder/'pubmed_uid_inventory.json',{'ids':expected,'count':a['hits']})
    a['coverage_basis']='ESearch UID inventory + EFetch per-batch identity'
    if a['hits']==0:return not bool(warnings)
    key,env=data.get('querykey'),data.get('webenv')
    if not isinstance(key,str) or not re.fullmatch(r'[1-9][0-9]*',key) or not isinstance(env,str) or not env.strip():raise StopSearch('NCBI History Server 令牌缺失')
    for start in range(0,a['hits'],200):
        block=pubmed_xml(h.get(base+'efetch.fcgi',dict(auth,db='pubmed',query_key=key,WebEnv=env,retstart=start,retmax=min(200,a['hits']-start),retmode='xml'),ext='xml'))
        wanted=expected[start:start+200]; actual=[r['id'] for r in block]
        if len(actual)!=len(wanted) or len(set(actual))!=len(actual) or set(actual)!=set(wanted):raise StopSearch('PubMed EFetch 分页 PMID 集合与 ESearch 不符')
        a.setdefault('pages',[]).append({'start':start,'count':len(block),'identity_verified':True})
        rs.extend(block); dump(h.folder/'checkpoint.json',rs)
    return not bool(warnings)

def els_headers():
    key=os.getenv('ELSEVIER_API_KEY')
    if not key: raise AccessError('缺少 ELSEVIER_API_KEY')
    headers={'Accept':'application/json','X-ELS-APIKey':key}
    if os.getenv('ELSEVIER_INST_TOKEN'): headers['X-ELS-Insttoken']=os.environ['ELSEVIER_INST_TOKEN']
    return headers

def scalar(x, multi=False):
    if x is None: return ''
    if isinstance(x,dict):
        vals=[x[k] for k in ('$','value','name') if k in x and x[k] is not None and x[k]!='']
        if len(vals)!=1: raise ValueError('无法确定 API 字段的单一值')
        return scalar(vals[0],multi=multi)
    if isinstance(x,list):
        if not x: return ''
        if multi: return '; '.join(str(scalar(i)) for i in x)
        if len(x)!=1: raise ValueError('API 单值字段包含多个值')
        return scalar(x[0])
    if type(x) not in (str,int): raise ValueError('API 题录字段类型错误')
    return x
def embase_identity(x):
    # Do not turn a Scopus EID, PMID, DOI or generic id into an Embase accession.
    native=[]
    for field,namespace in (('lui','lui'),('embaseId','accession')):
        if field in x and x[field] not in (None,''):
            val=scalar(x[field])
            if type(val) is int and (val<=0 or len(str(val))>15):raise StopSearch('Embase 数字原生 ID 超出安全范围')
            value=str(val).strip()
            if not value or not re.fullmatch(r'[A-Za-z0-9_-]+',value) or value.casefold().startswith('2-s2.0'):raise StopSearch('Embase 原生 ID 格式异常')
            native.append((value,namespace))
    if x.get('dc:identifier'):
        value=str(scalar(x['dc:identifier'])).strip()
        m=re.fullmatch(r'(LUI|EMBASE|EMBASE_ID):([A-Za-z0-9_-]+)',value,re.I)
        if m:native.append((m[2],'lui' if m[1].upper()=='LUI' else 'accession'))
    grouped={namespace:{v for v,n in native if n==namespace} for namespace in ('lui','accession')}
    if any(len(v)>1 for v in grouped.values()):raise StopSearch('Embase 原生身份字段冲突')
    for namespace,vals in grouped.items():
        if vals:return next(iter(vals)),namespace
    raise StopSearch('缺少可确认的 Embase LUI / accession；请核验原生响应字段')

def els_record(db,e):
    x=e.get('coredata',e)
    if db=='embase':rid,_=embase_identity(x)
    else:rid=scopus_identity(x,scalar)
    return record(db,id=rid,title=scalar(x.get('dc:title') or x.get('title') or x.get('article-title')),authors=scalar(x.get('dc:creator') or x.get('authors') or x.get('author'),multi=True),year=str(scalar(x.get('prism:coverDate') or x.get('publicationyear') or x.get('publicationYear') or x.get('year')))[:4],journal=scalar(x.get('prism:publicationName') or x.get('journal') or x.get('sourceTitle')),doi=scalar(x.get('prism:doi') or x.get('doi')),pmid=scalar(x.get('pubmed-id') or x.get('pmid')),abstract=scalar(x.get('dc:description') or x.get('abstract')),volume=scalar(x.get('prism:volume')),issue=scalar(x.get('prism:issueIdentifier')),pages=scalar(x.get('prism:pageRange')),type=scalar(x.get('subtypeDescription')))

def elsevier(h,s,a,rs,db,*,_replay=False):
    headers={} if _replay else els_headers(); emb=db=='embase'; url='https://api.elsevier.com/content/embase/article' if emb else 'https://api.elsevier.com/content/search/scopus'
    step=25; start=1 if emb else 0; cursor='*' if not emb else None; seen=set(); cursors={cursor}; total=None; namespace=None
    # GET only for this Embase adapter; long queries require an independently verified POST contract.
    if emb and len(s['query'])>2000:raise StopSearch('Embase 长查询需官方 POST 接口或经审核的原生浏览器导出；不截断查询')
    while True:
        params={'query':s['query'],'count':step}
        if cursor is not None:params['cursor']=cursor
        else:params['start']=start
        j=h.get(url,params,headers)
        if not isinstance(j,dict) or any(j.get(k) for k in ('service-error','error-response','error','errors')):raise StopSearch('Elsevier 返回错误响应')
        keys=[k for k in ('search-results','searchResults','embase-search-results') if k in j]
        if len(keys)!=1 or (not emb and keys[0]!='search-results'):raise StopSearch('未识别或混合 Elsevier 响应结构')
        x=j[keys[0]]
        if not isinstance(x,dict) or any(x.get(k) for k in ('error','errors','service-error','error-response')):raise StopSearch('Elsevier 结果结构错误')
        totals=[count(x[k],wire=True) for k in ('opensearch:totalResults','totalResults') if k in x]
        if not totals or len(set(totals))!=1:raise StopSearch('接口命中数缺失或冲突')
        t=totals[0]
        if total is not None and t!=total:raise StopSearch('结果集命中数变化')
        total=t; a['hits']=t
        if emb and t>=100000:raise StopSearch('Embase 达到保守 100,000 结果上限；须审核分层检索，不自动拆分')
        positions=[count(x[k],wire=True) for k in ('opensearch:startIndex','startIndex') if k in x]
        if positions and (len(set(positions))!=1 or (emb and positions[0]!=start)):raise StopSearch('返回分页起点与请求不符')
        if not emb:
            if t>200000:raise StopSearch('Scopus 超过工程题录上限；须审核分层检索')
            if 'entry' not in x:raise StopSearch('Scopus 缺少明确 entry 列表')
            if 'cursor' in x and not isinstance(x['cursor'],dict):raise StopSearch('Scopus 游标结构异常')
            current=(x.get('cursor') or {}).get('@current')
            if current is not None and (not isinstance(current,str) or not current.strip() or (cursor!='*' and current!=cursor)):raise StopSearch('Scopus 当前游标与请求不符')
            # Some cursor responses omit/retain startIndex; do not infer an offset from cursor mode.
            if 'opensearch:itemsPerPage' in x and count(x['opensearch:itemsPerPage'],wire=True) not in (step,min(step,t-len(rs))):raise StopSearch('Scopus 分页大小声明冲突')
        echo=x.get('opensearch:Query')
        if echo is not None:
            if not isinstance(echo,dict):raise StopSearch('Elsevier 查询回显结构需校准')
            terms=echo.get('@searchTerms',echo.get('searchTerms'))
            if terms is not None:
                if not isinstance(terms,str) or terms.strip()!=s['query'].strip():raise StopSearch('Elsevier 查询回显与审批检索式不符')
                a['query_echo_observed']=True
        # Require observed index for Embase even on the first page; never infer it from the request.
        if emb and not positions:raise StopSearch('Embase 缺少原生分页起点；转人工校准')
        if 'entry' in x and 'entries' in x:raise StopSearch('结果记录列表字段冲突')
        entries=x.get('entry',x.get('entries',[]))
        if not isinstance(entries,list):raise StopSearch('分页记录结构异常')
        if t==0:
            if entries:raise StopSearch('零命中响应却含记录；不可确认零结果')
            a['coverage_basis']='native count + empty result';return True
        if len(entries)!=min(step,t-len(rs)):raise StopSearch('分页长度与请求范围不符')
        batch=[];page_namespace=namespace
        for e in entries:
            if not isinstance(e,dict) or any(e.get(k) for k in ('error','errors','error-response','service-error')):raise StopSearch('无效题录对象或记录含错误')
            if emb:
                _,ns=embase_identity(e.get('coredata',e))
                if page_namespace is not None and ns!=page_namespace:raise StopSearch('Embase 分页混用 ID 命名空间；须校准')
                page_namespace=ns
            batch.append(els_record(db,e))
        ids=[r['id'] for r in batch]
        if not all(ids) or len(set(ids))!=len(ids) or seen.intersection(ids):raise StopSearch('记录唯一 ID 缺失或分页重复')
        namespace=page_namespace
        a.setdefault('pages',[]).append({'start':positions[0] if positions else None,'requested_start':start if emb else None,'count':len(batch)})
        if not emb:a['pages'][-1]['cursor_chain_index']=len(a['pages'])
        rs.extend(batch); seen.update(ids)
        if not _replay:dump(h.folder/'checkpoint.json',rs)
        if len(rs)==total:
            a['coverage_basis']='count + offset + unique native IDs' if emb else 'count + cursor + unique IDs'
            if emb:a['id_namespace']=namespace
            return True
        start+=len(batch)
        if cursor is not None:
            nxt=(x.get('cursor') or {}).get('@next')
            if not isinstance(nxt,str) or not nxt.strip() or len(nxt)>16384 or nxt in cursors:raise StopSearch('游标缺失或循环；不静默切换偏移模式')
            cursors.add(nxt);cursor=nxt

def wos(h,s,a,rs,*,_replay=False):
    key=os.getenv('WOS_API_KEY') if not _replay else None
    if not _replay and not key: raise AccessError('缺少 WOS_API_KEY')
    url='https://api.clarivate.com/apis/wos-starter/v1/documents'; page=1; total=None; seen=set()
    a['api_product']='wos-starter';a['collection']='WOS';a['abstract_coverage']='not_provided_by_starter'
    while True:
        x=h.get(url,{'q':s['query'],'db':'WOS','page':page,'limit':50},{} if _replay else {'X-ApiKey':key,'Accept':'application/json'})
        if not isinstance(x,dict) or any(x.get(k) for k in ('error','errors','error-response','service-error')):raise StopSearch('WoS 返回错误响应')
        m=x.get('metadata')
        if not isinstance(m,dict):raise StopSearch('WoS 缺少 metadata')
        t=count(m.get('total'),wire=True)
        if total is not None and total!=t: raise StopSearch('WoS 命中数改变')
        total=t; a['hits']=t
        if t>200000:raise StopSearch('WoS 超过工程题录上限；须审核分层检索')
        if count(m.get('page'),wire=True)!=page or count(m.get('limit'),wire=True)!=50:raise StopSearch('WoS 分页回显与请求不符')
        if 'db' in m and m['db']!='WOS':raise StopSearch('WoS 数据库范围不符')
        if 'q' in m and not exact_query_echo(m['q'],s['query']):raise StopSearch('WoS 查询回显不符')
        entries=x.get('hits')
        if not isinstance(entries,list) or len(entries)!=min(50,t-len(rs)):raise StopSearch('WoS 分页长度不一致或缺少 hits')
        batch=[]
        for e in entries:
            if not isinstance(e,dict) or any(e.get(k) for k in ('error','errors','error-response','service-error')):raise StopSearch('WoS 记录结构异常或含错误')
            ids=e.get('identifiers') or {}; src=e.get('source') or {}; names=e.get('names') or {}; authors=names.get('authors') or []; pages=src.get('pages') or {}
            if not isinstance(authors,list) or any(not isinstance(v,dict) for v in authors):raise StopSearch('WoS 作者结构异常')
            batch.append(record('wos',id=wos_uid(e.get('uid')),title=e.get('title'),authors='; '.join(v.get('displayName') or v.get('wosStandard') or '' for v in authors),year=src.get('publishYear'),journal=src.get('sourceTitle'),doi=scalar(ids.get('doi')),pmid=scalar(ids.get('pmid')),volume=src.get('volume'),issue=src.get('issue'),pages=pages.get('range') if isinstance(pages,dict) else pages,type=scalar(e.get('types'),multi=True)))
        if any(r['id'] in seen for r in batch) or len({r['id'] for r in batch})!=len(batch): raise StopSearch('WoS 记录 ID 重复')
        a.setdefault('pages',[]).append({'page':page,'limit':50,'count':len(batch)})
        rs.extend(batch); seen.update(r['id'] for r in batch)
        if not _replay:dump(h.folder/'checkpoint.json',rs)
        if len(rs)==total:
            a['coverage_basis']='WOS Starter count + page echo + unique WOS UIDs';return True
        page+=1

def run_api(p,db):
    s=authorized(p,db,'api'); folder,a=newrun(p,db,s,'api'); rs=[]
    h=HTTP(folder,0.4 if db=='pubmed' else 1.0)
    try:
        if db=='pubmed': complete=pubmed(h,s,a,rs)
        elif db in ('embase','scopus'): complete=elsevier(h,s,a,rs,db)
        elif db=='wos':
            from . import wos_expanded as X
            if X.product(s)==X.PRODUCT:
                complete=X.collect(h,s,a,rs)
            else:
                a['warnings'].append('Starter API 不含完整摘要，需单独补充；不是 Expanded API')
                complete=wos(h,s,a,rs)
        else: raise StopSearch('无原生 API 实现；请选择浏览器')
        a['status']=status(a['hits'],rs,complete)
    except runtime.StopRequested: a['status']='PARTIAL' if rs else 'FAILED'; a['warnings'].append('本人请求合作式停止；保留证据，不自动恢复。')
    except AccessError as e: a['status']='PARTIAL' if rs else 'ACCESS_REQUIRED'; a['warnings'].append(str(e))
    except StopSearch as e: a['status']='PARTIAL' if rs else 'FAILED'; a['warnings'].append(str(e))
    except Exception as e: a['status']='PARTIAL' if rs else 'FAILED'; a['warnings'].append('解析或执行错误：'+type(e).__name__+'；检查原始响应（不得输出密钥）')
    finally: h.session.close()
    return finish(folder,a,rs)
