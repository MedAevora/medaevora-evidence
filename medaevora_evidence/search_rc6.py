"""Bounded international retrieval helpers. Draft/probe/enrichment never approve searches.
Network actions are opt-in, serial, and must run in an authorized local terminal.
"""
import datetime as dt
import json, os, re, time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode
import requests
from . import core, access, fulltext as F
from .catalog import INTERNATIONAL
from .count_integrity import count, pubmed_has_errors, pubmed_blocking_warning, read_snapshot
from .parsers import json_pairs, reject_constant


def term(value, truncate=False):
    if not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 -]{0,199}\*?",value):
        raise ValueError('词项仅支持英文文字、空格、连字符和受控末尾截词；复杂语法须专家直接写入原生策略')
    if '*' in value and (not truncate or not re.fullmatch(r'[A-Za-z]{4,}\*',value)):
        raise ValueError('截词仅允许至少四个英文字母的单词末尾星号')
    return value.strip()


def query_plan(spec):
    if not isinstance(spec,dict) or set(spec)-{'groups','publication_date'}:raise ValueError('未知检索计划字段')
    gs=spec.get('groups')
    if not isinstance(gs,list) or not 1<=len(gs)<=12:raise ValueError('概念组数量错误')
    parts={db:[] for db in INTERNATIONAL}; issues=[]
    for g in gs:
        if not isinstance(g,dict) or set(g)-{'free','mesh','emtree','role','include_reason'}:raise ValueError('概念字段错误')
        free=g.get('free'); mesh=g.get('mesh',[]); emtree=g.get('emtree',[])
        if not isinstance(free,list) or not 1<=len(free)<=200 or any(not isinstance(v,list) or len(v)>100 for v in (mesh,emtree)):raise ValueError('词项数组错误')
        free=list(dict.fromkeys(term(t,True) for t in free)); controlled=[]
        for vocab in (mesh,emtree):
            arr=[]
            for m in vocab:
                if not isinstance(m,dict) or set(m)!={'term','explode'} or type(m['explode']) is not bool:raise ValueError('受控主题词必须显式指定 explode')
                arr.append((term(m['term']),m['explode']))
            controlled.append(arr)
        mt,et=controlled
        if g.get('role') in ('comparator','outcome','study_design') and not g.get('include_reason'):issues.append('可能过度限定的 AND 概念组：'+g['role'])
        if not mt:issues.append('MeSH 尚未提供；需核对')
        if not et:issues.append('Emtree 尚未提供；需核对')
        q=lambda t: t if t.endswith('*') else '"'+t+'"'
        e=lambda t: t if t.endswith('*') else "'"+t+"'"
        parts['pubmed'].append('('+' OR '.join([q(t)+'[tiab]' for t in free]+['"'+t+'"[MeSH Terms'+('' if ex else ':noexp')+']' for t,ex in mt])+')')
        parts['embase'].append('('+' OR '.join([e(t)+':ti,ab,kw' for t in free]+["'"+t+"'"+('/exp' if ex else '/de') for t,ex in et])+')')
        parts['cochrane'].append('('+' OR '.join(['('+ ' OR '.join(q(t) for t in free)+'):ti,ab,kw']+['[mh '+('' if ex else '^')+'"'+t+'"]' for t,ex in mt])+')')
        parts['wos'].append('TS=('+' OR '.join(q(t) for t in free)+')')
        parts['scopus'].append('TITLE-ABS-KEY('+' OR '.join(q(t) for t in free)+')')
    dates=spec.get('publication_date'); window=None
    if dates is not None:
        if not isinstance(dates,dict) or set(dates)!={'start','end'}:raise ValueError('日期必须明确 start/end')
        try: lo,hi=(dt.date.fromisoformat(dates[k]) for k in ('start','end'))
        except (TypeError,ValueError):raise ValueError('日期须为 YYYY-MM-DD') from None
        if lo>hi or any(dates[k]!=v.isoformat() for k,v in [('start',lo),('end',hi)]):raise ValueError('日期格式或顺序错误')
        window=dates
        parts['pubmed'].append('("'+lo.strftime('%Y/%m/%d')+'"[dp] : "'+hi.strftime('%Y/%m/%d')+'"[dp])')
    return {'state':'DRAFT_NOT_APPROVED','issues':issues,'publication_date':window,'sources':{db:{'query':' AND '.join(parts[db]),'date_state':'DRAFT_DATE_INCLUDED' if window and db=='pubmed' else 'NATIVE_DATE_FILTER_REQUIRED' if window else 'NO_DATE_DECLARED','platform':'embase.com web draft; API dialect unverified' if db=='embase' else 'native draft; verify platform and scope','required':['核验主题词及截词','原生平台语法和命中验证','独立 PRESS 审查与人工审批']} for db in INTERNATIONAL},'note':'仅生成草案；不改变原审批。非 PubMed 的日期不得用年份近似代替精确日期。CENTRAL 需选择 Trials 集合。'}


def bounded_json(url,params,headers=None):
    """Fixed vendor URLs only; no redirect, no proxy/netrc, response capped."""
    from .search_rc8 import allowed_url
    if url not in {v[0] for v in PROBES.values()}|{F.EPMC+'search'} and not allowed_url(url):raise ValueError('非固定诊断/补全接口')
    with requests.Session() as s:
        s.trust_env=False
        options=dict(headers={'Accept':'application/json','User-Agent':'MetaSearchStudio/RC6',**(headers or {})},timeout=(10,30),allow_redirects=False,stream=True)
        response=s.post(url,data=params,**options) if url==PROBES['pubmed'][0] and len(urlencode(params))>1800 else s.get(url,params=params,**options)
        deadline=time.monotonic()+60
        with response as r:
            if r.status_code in (401,403,429):raise PermissionError('ACCESS_OR_QUOTA_BLOCKED')
            if r.status_code!=200:raise ValueError('HTTP_'+str(r.status_code))
            data=bytearray()
            for chunk in r.iter_content(65536):
                if time.monotonic()>deadline:raise TimeoutError('响应总时限')
                data.extend(chunk)
                if len(data)>5*1024*1024:raise ValueError('响应过大')
    raw=bytes(data);return json.loads(raw,object_pairs_hook=json_pairs,parse_constant=reject_constant),raw

PROBES={
 'pubmed':('https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi',{'db':'pubmed','term':'BCG vaccine','retmax':0,'retmode':'json'}),
 'embase':('https://api.elsevier.com/content/embase/article',{'query':"'asthma':ti",'count':1,'start':1}),
 'scopus':('https://api.elsevier.com/content/search/scopus',{'query':'TITLE(asthma)','count':1,'view':'COMPLETE'}),
 'wos':('https://api.clarivate.com/apis/wos-starter/v1/documents',{'q':'TS=(asthma)','db':'WOS','page':1,'limit':1})}

def connection_probe(db,vault=False,query=None):
    if db=='cochrane':return {'database':db,'state':'BROWSER_NATIVE_EXPORT_REQUIRED','production_ready':False}
    if db not in PROBES:raise ValueError('仅国际库')
    if query is not None and (not isinstance(query,str) or not query.strip() or len(query)>2000 or any(ord(c)<32 and c not in '\n\t\r' for c in query)):raise ValueError('检索式预检仅支持非空、至多2000字符的原生查询；长式在原生平台核验')
    access.approve('确认允许对 '+db+' 执行一次小规模授权诊断（非正式检索）'+('，检索式 SHA256 '+core.text_hash(query) if query is not None else '，固定公开主题')+('，读取对应本地钥匙串凭据' if vault else ''))
    try:
        names={'embase':('ELSEVIER_API_KEY','ELSEVIER_INST_TOKEN'),'scopus':('ELSEVIER_API_KEY','ELSEVIER_INST_TOKEN'),'wos':('WOS_API_KEY',),'pubmed':()}[db]
        backend=access.backend() if vault and names else None
        creds={k:(backend.get_password(access.SERVICE,k) if backend else os.getenv(k)) for k in names}
        if names and not creds[names[0]]:raise ValueError('missing')
        headers={'X-ELS-APIKey':creds['ELSEVIER_API_KEY']} if db in ('embase','scopus') else {'X-ApiKey':creds['WOS_API_KEY']} if db=='wos' else {}
        if creds.get('ELSEVIER_INST_TOKEN'):headers['X-ELS-Insttoken']=creds['ELSEVIER_INST_TOKEN']
    except Exception:
        return {'database':db,'state':'CREDENTIALS_NOT_PRESENT_OR_UNAVAILABLE','production_ready':False}
    try:
        url,params=PROBES[db];params=dict(params)
        if query is not None:params[{'pubmed':'term','wos':'q','embase':'query','scopus':'query'}[db]]=query
        payload,raw=bounded_json(url,params,headers)
        if not isinstance(payload,dict) or any(payload.get(k) for k in ('error','errors','service-error','error-response')):raise ValueError('供应商错误响应')
        if db=='pubmed':
            x=payload['esearchresult']
            if any(pubmed_has_errors(v) or pubmed_blocking_warning(v) for v in (payload,x)):raise ValueError('查询警告')
            n=count(x['count'],wire=True);abstract=None
        elif db=='wos':
            from .native_scope import wos_uid
            m=payload['metadata'];n=count(m['total'],wire=True);hits=payload['hits']
            if count(m['page'],wire=True)!=1 or count(m['limit'],wire=True)!=1 or not isinstance(hits,list) or len(hits)!=min(n,1):raise ValueError('样本分页结构错误')
            if hits:wos_uid(hits[0]['uid'])
            abstract=None
        else:
            from .api import els_record
            keys=[k for k in ('search-results','searchResults','embase-search-results') if k in payload]
            if len(keys)!=1:raise ValueError('响应结构')
            x=payload[keys[0]]
            if any(x.get(k) for k in ('error','errors','service-error','error-response')):raise ValueError('结果错误')
            totals=[count(x[k],wire=True) for k in ('opensearch:totalResults','totalResults') if k in x]
            if not totals or len(set(totals))!=1:raise ValueError('计数冲突')
            n=totals[0]; entries=x['entry']
            if not isinstance(entries,list) or len(entries)!=min(n,1):raise ValueError('样本缺失')
            abstract=bool(els_record(db,entries[0])['abstract']) if entries else None
        if n<=0 and query is None:raise ValueError('固定主题无命中')
        if query is not None:return {'database':db,'state':'NATIVE_QUERY_SAMPLE_ONLY','sample_hits':n,'sample_abstract_present':abstract,'query_sha256':core.text_hash(query),'raw_response_sha256':__import__('hashlib').sha256(raw).hexdigest(),'production_ready':False,'note':'小样本解析不代表查询回显、完整分页、日期限制、召回率或原生审批。'}
        return {'database':db,'state':'SAMPLE_QUERY_RESPONSE_PARSED','sample_hits':n,'sample_abstract_present':abstract,'production_ready':False,'note':'不是订阅范围、全量分页或完整摘要认证'}
    except PermissionError:return {'database':db,'state':'ACCESS_OR_QUOTA_BLOCKED','production_ready':False}
    except Exception as exc:return {'database':db,'state':'PROBE_FAILED','error_type':type(exc).__name__,'production_ready':False}

def pubmed_preflight(query_file):
    path=Path(query_file)
    if path.is_symlink() or not path.is_file() or path.stat().st_size>65536:raise ValueError('检索式文件异常')
    query=path.read_text(encoding='utf-8-sig').strip()
    if not query or any(ord(c)<32 and c not in '\n\t\r' for c in query):raise ValueError('空检索式或非法字符')
    qhash=core.text_hash(query)
    access.approve('确认向 NCBI 发送该检索草案进行原生计数/语法提示检查，SHA256 '+qhash+'；不保存为正式检索')
    try:
        j,raw=bounded_json(PROBES['pubmed'][0],{**PROBES['pubmed'][1],'term':query})
        x=j['esearchresult'];n=count(x['count'],wire=True);translated=x.get('querytranslation')
        blocked=any(pubmed_has_errors(v) or pubmed_blocking_warning(v) for v in (j,x))
        return {'state':'NATIVE_WARNING_REVIEW_REQUIRED' if blocked or not isinstance(translated,str) or not translated.strip() else 'NATIVE_COUNT_PREFLIGHT_ONLY','query_sha256':qhash,'hits':n,'query_translation':translated,'raw_response_sha256':__import__('hashlib').sha256(raw).hexdigest(),'raw_response':j,'production_ready':False,'note':'仅预检，不导入题录，不自动审批或证明召回率'}
    except Exception as exc:return {'state':'NATIVE_PREFLIGHT_FAILED','query_sha256':qhash,'error_type':type(exc).__name__,'production_ready':False}

class AbstractHTML(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.parts=[];self.skip=0
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style'):self.skip+=1
        elif tag in ('p','br','div','h1','h2','h3','h4','li','sec'):self.parts.append(' ')
    def handle_endtag(self,tag):
        if tag in ('script','style'):self.skip=max(0,self.skip-1)
        elif tag in ('p','div','h1','h2','h3','h4','li','sec'):self.parts.append(' ')
    def handle_data(self,data):
        if not self.skip:self.parts.append(data)

def abstract_query(row):
    doi=F.safe_doi(row.get('doi',''));pmid=row.get('pmid','')
    if re.fullmatch(r'[1-9][0-9]*',pmid):query='EXT_ID:'+pmid+' AND SRC:MED'
    elif doi and not any(c in doi for c in '\\"'):query='DOI:"'+doi+'"'
    else:return None
    return query

def abstract_lookup(row):
    query=abstract_query(row)
    if query is None:return {'state':'NO_EXACT_IDENTIFIER'},None
    payload,raw=bounded_json(F.EPMC+'search',{'query':query,'format':'json','resultType':'core','pageSize':25})
    return parse_abstract_response(row,payload),raw

def parse_abstract_response(row,payload):
    query=abstract_query(row)
    if query is None:return {'state':'NO_EXACT_IDENTIFIER'}
    doi=F.safe_doi(row.get('doi',''));pmid=row.get('pmid','')
    if any(payload.get(k) for k in ('error','errors','errorlist')):return {'state':'SOURCE_ERROR'}
    xs=payload['resultList']['result']; n=count(payload['hitCount'],wire=True)
    if not isinstance(xs,list) or n!=len(xs) or n>25:return {'state':'AMBIGUOUS_OR_INCOMPLETE_RESPONSE'}
    target={**row,'doi':doi,'pmid':pmid}
    matches=[x for x in xs if isinstance(x,dict) and F.match(target,x) and (not pmid or str(x.get('pmid',''))==pmid)]
    if len(matches)!=1:return {'state':'IDENTITY_UNRESOLVED'}
    x=matches[0];text=x.get('abstractText')
    if not isinstance(text,str) or not text.strip():return {'state':'SOURCE_HAS_NO_TEXT_NOT_CONFIRMED_ABSENT'}
    parser=AbstractHTML();parser.feed(text);parser.close();clean=core.flat(''.join(parser.parts))
    if not clean or len(clean)>1_000_000:return {'state':'SOURCE_TEXT_UNUSABLE'}
    return {'state':'EXTERNAL_TEXT_PRESENT','abstract':clean,'source':'Europe PMC','doi':doi,'pmid':str(x.get('pmid','')),'source_id':str(x.get('id','')),'raw_abstract_sha256':core.text_hash(text),'text_sha256':core.text_hash(clean),'query':query,'fullness_verified':False}


def enrich_missing(rows,ledger,folder,limit):
    if type(limit) is not int or not 1<=limit<=200:raise ValueError('每次补全 1–200 条')
    target=[(r,l) for r,l in zip(rows,ledger) if l['state']=='UNAVAILABLE']
    if len(rows)!=len(ledger) or any(r['record_key']!=l['record_key'] for r,l in zip(rows,ledger)):raise ValueError('摘要账本不对齐')
    if not target:return []
    access.approve(f'确认串行访问 Europe PMC 补充至多 {min(limit,len(target))} 条缺失摘要，不改变原生检索记录')
    rawdir=Path(folder)/'abstract_raw';rawdir.mkdir();out=[]
    for i,(r,l) in enumerate(target[:limit]):
        try:
            time.sleep(1);result,raw=abstract_lookup(r)
            if raw is not None:
                file=rawdir/f'{i:05}.json';file.write_bytes(raw);result.update(raw_file='abstract_raw/'+file.name,raw_sha256=core.sha(file))
            if result['state']=='EXTERNAL_TEXT_PRESENT':
                r['abstract']=result['abstract'];r['abstract_state']='EXTERNAL_TEXT_PRESENT';l.update(state='EXTERNAL_TEXT_PRESENT',reason='EXACT_ID_TITLE_MATCH_EPMC',selected_text_sha256=result['text_sha256']);l['external_evidence']={k:v for k,v in result.items() if k!='abstract'}
            out.append({'record_key':r['record_key'],**result})
        except PermissionError:
            out.append({'record_key':r['record_key'],'state':'ACCESS_OR_QUOTA_BLOCKED'});break
        except Exception as exc:
            out.append({'record_key':r['record_key'],'state':'LOOKUP_FAILED','error_type':type(exc).__name__});break
    return out
