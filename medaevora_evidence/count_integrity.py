"""R1-A04: counts are evidence, not values to coerce or guess."""
import re, json, math, stat, os
from pathlib import Path

COUNT_REVISION='r1-a07-a09'
MAX_COUNT=10**9

def count(value,*,wire=False):
    if wire and isinstance(value,str) and re.fullmatch(r'[0-9]{1,10}',value):
        value=int(value)
    if type(value) is not int or not 0<=value<=MAX_COUNT:
        raise ValueError('原生计数必须为非负整数，禁止布尔值、浮点及猜测转换')
    return value

def pubmed_has_errors(obj):
    return not isinstance(obj,dict) or any(k.casefold() in ('error','errors','errorlist') and obj[k] for k in obj)


def pubmed_blocking_warning(obj):
    """Fail closed on unknown/malformed warnings. Retain raw messages unchanged.

    Only empty known phrase-warning lists and the observed NCBI paging notice
    are informational. UID inventory, page identity, counts and query echo
    are checked independently; this is not a native search quality certificate.
    """
    if not isinstance(obj,dict):return True
    w=obj.get('warninglist',{})
    if not isinstance(w,dict):return True
    for key,values in w.items():
        if not isinstance(values,list) or any(not isinstance(v,str) for v in values):return True
        if key in ('phrasesignored','quotedphrasesnotfound'):
            if values:return True
        elif key=='outputmessages':
            if any(not re.fullmatch(r'Restrictions achieved\. start and count adjusted to 0, 9999',v) for v in values):return True
        else:return True
    return False


def read_snapshot(path):
    # Strict read for audit/records/coverage proof; duplicate keys cannot override evidence.
    from .parsers import json_pairs,reject_constant
    p=Path(path); limit=128*1024**2
    info=p.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_size>limit:raise ValueError('证据须为独立普通文件，且不超过128 MiB')
    fd=os.open(p,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0))
    with os.fdopen(fd,'rb') as f:
        actual=os.fstat(f.fileno())
        if not stat.S_ISREG(actual.st_mode) or actual.st_nlink!=1 or (actual.st_dev,actual.st_ino)!=(info.st_dev,info.st_ino):raise ValueError('证据文件路径变化')
        raw=f.read(limit+1)
    if len(raw)>limit:raise ValueError('证据文件超限')
    def finite_float(v):
        x=float(v)
        if not math.isfinite(x):raise ValueError('JSON 数值溢出')
        return x
    return json.loads(raw.decode('utf-8-sig'),object_pairs_hook=json_pairs,parse_constant=reject_constant,parse_float=finite_float)

def exact_query_echo(actual,expected):
    return isinstance(actual,str) and isinstance(expected,str) and bool(expected.strip()) and actual.strip()==expected.strip()

def visible_count(value):
    # Do not turn e.g. 1,2 or 1 2 into 12.
    if not isinstance(value,str): raise ValueError('页面命中数格式错误')
    value=value.strip().replace('，',',')
    if not re.fullmatch(r'(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)',value):
        raise ValueError('页面命中数分组错误')
    return count(value.replace(',',''),wire=True)

def classify(hits,rows,coverage=False,db=None):
    if hits is None: return 'UNVERIFIED'
    try: count(hits)
    except ValueError: return 'UNVERIFIED'
    if not isinstance(rows,list):return 'UNVERIFIED'
    if len(rows)!=hits: return 'PARTIAL'
    if coverage is not True:return 'UNVERIFIED'
    if not rows:return 'ZERO_CONFIRMED'
    ids=[]; databases=set()
    for r in rows:
        if not isinstance(r,dict):return 'UNVERIFIED'
        rid=r.get('id'); source=r.get('database')
        if not isinstance(rid,str) or not rid.strip() or rid!=rid.strip():return 'UNVERIFIED'
        if not isinstance(source,str) or not source.strip() or (db is not None and source!=db):return 'UNVERIFIED'
        databases.add(source); ids.append(rid)
    return 'COMPLETE' if len(set(ids))==len(ids) and len(databases)==1 else 'UNVERIFIED'

def verify_counts(a,rows,db):
    if a.get('database')!=db or count(a.get('received'))!=len(rows):raise ValueError('快照数据库或接收计数不符')
    if classify(a.get('hits'),rows,True,db)!=a.get('status'):raise ValueError('快照命中数、唯一ID或状态不符')

def verify_manifest(folder,files):
    from .core import sha
    folder=Path(folder).resolve()
    if not isinstance(files,list):raise ValueError('快照文件清单无效')
    seen=set()
    for item in files:
        if not isinstance(item,dict) or not isinstance(item.get('file'),str):raise ValueError('快照文件清单无效')
        name=item['file']; rel=Path(name)
        if rel.is_absolute() or '..' in rel.parts or rel.as_posix()!=name.replace('\\','/') or name in seen:raise ValueError('快照路径异常或重复')
        seen.add(name); target=folder/rel
        if not target.resolve().is_relative_to(folder) or any(x.is_symlink() for x in (target,*target.parents) if x!=folder and x.is_relative_to(folder)) or not target.is_file() or target.stat().st_nlink!=1 or sha(target)!=item.get('sha256'):raise ValueError('快照文件完整性失败')
    if 'records.json' not in seen:raise ValueError('快照缺少题录校验')

def verify_native_evidence(folder,a,rows):
    """Independent reparse of current PubMed and explicit export evidence.

    Local integrity, not a signature or proof of source authenticity. Legacy synthetic
    internal fixtures without a coverage basis only exercise the count/approval gate.
    """
    from .native_scope import CHINESE_DBS,SCOPE_DBS,chinese_contract
    folder=Path(folder);basis=a.get('coverage_basis',''); names={x['file'] for x in a['files']}
    if a.get('channel')=='api' and a.get('database')=='pubmed' and (basis or 'raw_00001.json' in names):
        from .parsers import pubmed_xml,MAX_BYTES
        if basis!='ESearch UID inventory + EFetch per-batch identity':raise ValueError('PubMed 原生证据类型不符')
        required={'pubmed_uid_inventory.json','raw_00001.json'}
        if not required<=names:raise ValueError('PubMed 缺少原生 UID 清单或 ESearch 响应')
        raw=read_snapshot(folder/'raw_00001.json');data=raw.get('esearchresult') if isinstance(raw,dict) else None
        inventory=read_snapshot(folder/'pubmed_uid_inventory.json')
        if not isinstance(data,dict) or not isinstance(inventory,dict):raise ValueError('PubMed 原始清单无效')
        expected=inventory.get('ids')
        if not isinstance(expected,list) or expected!=data.get('idlist') or count(inventory.get('count'))!=a['hits'] or count(data.get('count'),wire=True)!=a['hits'] or len(expected)!=a['hits'] or data.get('querytranslation')!=a.get('query_translation') or not isinstance(data.get('querytranslation'),str) or not data['querytranslation'].strip():raise ValueError('PubMed 原始 UID、计数或查询回显不一致')
        if any(pubmed_has_errors(obj) or pubmed_blocking_warning(obj) for obj in (raw,data)):raise ValueError('PubMed 原始响应含错误或警告')
        if any(not isinstance(i,str) or not re.fullmatch(r'[1-9][0-9]*',i) for i in expected) or len(set(expected))!=len(expected):raise ValueError('PubMed UID 清单有异常')
        reconstructed=[]; page_names=set()
        for n,start in enumerate(range(0,len(expected),200),2):
            name=f'raw_{n:05}.xml';page_names.add(name)
            if name not in names or (folder/name).stat().st_size>MAX_BYTES:raise ValueError('PubMed 原生分页缺失或过大')
            batch=pubmed_xml((folder/name).read_bytes());ids=[r['id'] for r in batch];want=expected[start:start+200]
            if len(ids)!=len(want) or set(ids)!=set(want) or len(set(ids))!=len(ids):raise ValueError('PubMed 原始分页身份不符')
            reconstructed.extend(batch)
        if {n for n in names if re.fullmatch(r'raw_\d+\.xml',n)}!=page_names or reconstructed!=rows:raise ValueError('PubMed 题录与原生响应独立复算不符')
    elif a.get('channel')=='api' and a.get('database')=='embase' and (basis or 'raw_00001.json' in names):
        from .api import els_record,embase_identity,StopSearch
        if basis not in ('count + offset + unique native IDs','native count + empty result'):raise ValueError('Embase 原生证据类型不符')
        reconstructed=[]; namespace=None; page_names=set();total=a['hits'];n_pages=max(1,(total+24)//25)
        for i in range(n_pages):
            name=f'raw_{i+1:05}.json';page_names.add(name)
            if name not in names:raise ValueError('Embase 缺少原生分页响应')
            j=read_snapshot(folder/name)
            if not isinstance(j,dict) or any(j.get(k) for k in ('service-error','error-response','error','errors')):raise ValueError('Embase 原生响应含错误')
            keys=[k for k in ('search-results','searchResults','embase-search-results') if k in j]
            if len(keys)!=1 or not isinstance(j[keys[0]],dict):raise ValueError('Embase 原生响应结构不明')
            x=j[keys[0]]
            if any(x.get(k) for k in ('service-error','error-response','error','errors')):raise ValueError('Embase 原生响应含错误')
            totals=[count(x[k],wire=True) for k in ('opensearch:totalResults','totalResults') if k in x];positions=[count(x[k],wire=True) for k in ('opensearch:startIndex','startIndex') if k in x]
            if not totals or set(totals)!={total} or not positions or set(positions)!={1+i*25}:raise ValueError('Embase 原生计数或起点不一致')
            if 'entry' in x and 'entries' in x:raise ValueError('Embase 记录字段冲突')
            entries=x.get('entry',x.get('entries',[]))
            if not isinstance(entries,list) or len(entries)!=min(25,total-i*25):raise ValueError('Embase 分页记录数不一致')
            for e in entries:
                try:
                    _,ns=embase_identity(e.get('coredata',e));r=els_record('embase',e)
                except (StopSearch,TypeError,ValueError,AttributeError) as exc:raise ValueError('Embase 原生身份无法独立核验') from exc
                if namespace is not None and ns!=namespace:raise ValueError('Embase ID 命名空间不一致')
                namespace=ns;reconstructed.append(r)
            echo=x.get('opensearch:Query')
            if echo is not None:
                if not isinstance(echo,dict):raise ValueError('Embase 查询回显结构不明')
                terms=echo.get('@searchTerms',echo.get('searchTerms'))
                if terms is not None and not exact_query_echo(terms,a.get('query')):raise ValueError('Embase 查询回显不一致')
        if {n for n in names if re.fullmatch(r'raw_\d+\.json',n)}!=page_names or reconstructed!=rows or (total and namespace!=a.get('id_namespace')):raise ValueError('Embase 题录与原生响应独立复算不符')
    elif a.get('channel')=='api' and a.get('database') in ('wos','scopus'):
        from .api import wos,elsevier,StopSearch
        # Replay the same contract with only saved local files; no network, no credentials, no writes.
        class Replay:
            def __init__(self):self.n=0;self.names=set();self.folder=folder
            def get(self,url,params,headers=None,ext='json'):
                self.n+=1;name=f'raw_{self.n:05}.json';self.names.add(name)
                if name not in names:raise ValueError('原生分页缺失')
                from .parsers import MAX_BYTES
                if (folder/name).stat().st_size>MAX_BYTES:raise ValueError('原生分页超限')
                return read_snapshot(folder/name)
        h=Replay();reconstructed=[];audit={};strategy={'query':a['query']}
        keys=('hits','coverage_basis','pages','api_product','collection','abstract_coverage','query_echo_observed')
        try:
            if a['database']=='wos' and a.get('api_product')=='wos-expanded':
                from . import wos_expanded as X
                if not {'strategy.json','wos_expanded_uid_inventory.json'}<=names:raise ValueError('Expanded 缺少审批策略或独立 UID 清单')
                strategy=read_snapshot(folder/'strategy.json')
                if strategy.get('query')!=a['query'] or strategy.get('database')!='wos' or strategy.get('channel')!='api' or X.product(strategy)!=X.PRODUCT:raise ValueError('Expanded 审批策略不符')
                ok=X.collect(h,strategy,audit,reconstructed,_replay=True)
                keys+=('query_id','inventory_pages')
            else:
                ok=wos(h,strategy,audit,reconstructed,_replay=True) if a['database']=='wos' else elsevier(h,strategy,audit,reconstructed,'scopus',_replay=True)
        except (StopSearch,ValueError,KeyError,TypeError,AttributeError) as exc:raise ValueError('WoS/Scopus 原始响应重放失败') from exc
        if not ok or reconstructed!=rows or any(a.get(k)!=audit.get(k) for k in keys) or h.names!={n for n in names if re.fullmatch(r'raw_\d+\.json',n)}:
            raise ValueError('WoS/Scopus 原始分页重放与正式题录不符')
    elif a.get('channel') in ('import','browser'):
        from .parsers import parse
        from .core import sha
        if a['channel']=='browser':
            if a.get('browser_integrity_revision')!='r1-a15' or basis!='human calibrated scope + exact query echo + observed count + unique IDs' or not {'recipe.json','browser_evidence.json'}<=names:raise ValueError('浏览器证据需按当前版本重新检索')
            recipe=read_snapshot(folder/'recipe.json');events=read_snapshot(folder/'browser_evidence.json')
            if not isinstance(recipe,dict) or recipe.get('database')!=a['database'] or recipe.get('platform')!=a['platform'] or recipe.get('verified') is not True or recipe.get('all_export_scope_verified') is not True or not isinstance(recipe.get('verified_by'),str) or not recipe['verified_by'].strip() or not isinstance(events,list):raise ValueError('浏览器校准凭据错误')
            rechecks=[x for x in events if isinstance(x,dict) and x.get('search_recheck') is True]
            if len(rechecks)!=len(a.get('parsed_exports',[]))+1 or any(not exact_query_echo(x.get('query_echo'),a['query']) or count(x.get('hits'))!=a['hits'] for x in rechecks):raise ValueError('浏览器查询及计数复核证据不全')
            observations=[x for x in events if isinstance(x,dict) and 'count_text' in x]
            if not observations or any(count(x.get('hits'))!=a['hits'] for x in observations):raise ValueError('浏览器初始计数证据不全')
            if a.get('export_files')!=[e.get('file') for e in a.get('parsed_exports',[])]:raise ValueError('浏览器导出文件账本不一致')
        else:
            if a.get('import_integrity_revision')!='r1-a15' or basis!='human-attested export scope + parsed count + unique native IDs' or 'import_manifest.json' not in names:raise ValueError('人工导入证据需按当前版本重新导入')
            m=read_snapshot(folder/'import_manifest.json')
            if not isinstance(m,dict) or any(m.get(k)!=a.get(k) for k in ('database','platform','query','hits','searched_at','operator')) or type(m.get('hits')) is not int or m.get('all_export_scope_verified') is not True or not isinstance(m.get('evidence_reviewed_by'),str) or not m['evidence_reviewed_by'].strip():raise ValueError('人工导入声明不一致')
            for field,prefix in [('files','export_'),('evidence','evidence_')]:
                values=m.get(field,[])
                if not isinstance(values,list) or any(not isinstance(v,str) or not v.strip() for v in values):raise ValueError('人工导入清单类型错误')
                expected={f'{prefix}{i:05}{Path(v).suffix.lower()}' for i,v in enumerate(values,1)}
                if expected!={n for n in names if n.startswith(prefix)}:raise ValueError('人工导入原始文件清单不一致')
            export_hashes={sha(folder/n) for n in names if n.startswith('export_')}
            if any(sha(folder/n) in export_hashes for n in names if n.startswith('evidence_')):raise ValueError('题录副本不能作为独立范围证据')
        if a['database'] in SCOPE_DBS:
            from .native_scope import native_collection,export_identity
            db=a['database'];prefix='central_scope' if db=='cochrane' else 'native_scope'
            for row in rows:export_identity(db,row)
            if a['channel']=='import':
                if 'import_manifest.json' not in names:raise ValueError('缺少原生库导入清单')
                m=read_snapshot(folder/'import_manifest.json')
                if native_collection(db,m.get('collection'))!=a.get('collection'):raise ValueError('导入文献库范围不符')
                if db in CHINESE_DBS:
                    s=read_snapshot(folder/'strategy.json')
                    if chinese_contract(db,s,m.get('collection'),m.get('search_settings'))!=a.get('collection') or m.get('search_settings')!=a.get('search_settings'):raise ValueError('中文库检索设置凭据不符')
                    if any(m.get(k)!=a.get(k) for k in ('database','platform','query','hits','searched_at','operator')) or m.get('all_export_scope_verified') is not True or not isinstance(m.get('evidence_reviewed_by'),str) or not m['evidence_reviewed_by'].strip():raise ValueError('中文库人工导入声明不一致')
            else:
                if not {'recipe.json','browser_evidence.json'}<=names:raise ValueError('缺少页面范围证据')
                recipe=read_snapshot(folder/'recipe.json');events=read_snapshot(folder/'browser_evidence.json')
                label=recipe.get(prefix+'_label')
                if native_collection(db,label)!=a.get('collection') or not isinstance(events,list):raise ValueError('页面文献库范围不符')
                checks=[x for x in events if isinstance(x,dict) and 'native_scope' in x]
                if any(not exact_query_echo(x['native_scope'],label) for x in checks) or not {'count','final'}<={x.get('phase') for x in checks} or sum(x.get('phase')=='download' for x in checks)!=len(a.get('parsed_exports',[])):
                    raise ValueError('页面范围证据不完整')
                if db in CHINESE_DBS:
                    s=read_snapshot(folder/'strategy.json')
                    rechecks=[x for x in events if isinstance(x,dict) and x.get('search_recheck') is True]
                    if len(rechecks)!=len(a.get('parsed_exports',[]))+1 or any(not exact_query_echo(x.get('query_echo'),a['query']) or count(x.get('hits'))!=a['hits'] for x in rechecks):raise ValueError('中文库查询及计数复核证据不全')
                    for x in checks:
                        if chinese_contract(db,s,x['native_scope'],x.get('search_settings'))!=a.get('collection') or x.get('search_settings')!=a.get('search_settings'):raise ValueError('中文库页面设置证据不符')
        ledger=a.get('parsed_exports',[])
        if not isinstance(ledger,list):raise ValueError('导出批次清单错误')
        offset=0;used=set();file_hashes={x['file']:x['sha256'] for x in a['files']}
        for entry in ledger:
            if not isinstance(entry,dict):raise ValueError('导出批次清单错误')
            name=entry.get('file');n=count(entry.get('record_count'))
            if not isinstance(name,str) or not name.startswith('export_') or name not in names or name in used or entry.get('sha256')!=file_hashes[name] or count(entry.get('record_offset'))!=offset or not n:raise ValueError('导出批次范围或哈希不符')
            batch=parse(folder/name,a['database'],a.get('collection'))
            from .native_scope import export_identity
            for row in batch:export_identity(a['database'],row)
            if len(batch)!=n or batch!=rows[offset:offset+n]:raise ValueError('导出批次与结构化题录独立复算不符')
            used.add(name);offset+=n
        if offset!=len(rows) or used!={n for n in names if n.startswith('export_')}:raise ValueError('导出批次未完全覆盖题录')
        if a['channel']=='import' and not any(n.startswith('evidence_') and (folder/n).stat().st_size>0 for n in names):raise ValueError('人工导入缺少非空证据文件')


def require_native_basis(a):
    """Strict channel/basis matrix, called only after independent native reparse.
    Count-only historical fixtures remain readable for exploratory work, never
    eligible for native source pilot verification or database attestation.
    """
    channel=a.get('channel');db=a.get('database');basis=a.get('coverage_basis')
    from .catalog import DB
    allowed={
        'pubmed':{'ESearch UID inventory + EFetch per-batch identity'},
        'embase':{'count + offset + unique native IDs','native count + empty result'},
        'scopus':{'count + cursor + unique IDs','native count + empty result'},
        'wos':{'WOS Starter count + page echo + unique WOS UIDs','WOS Expanded QueryID recordids inventory + FR identity'},
    }
    if not isinstance(db,str) or db not in DB or not isinstance(basis,str):raise ValueError('缺少已支持原生覆盖依据')
    if channel=='api' and basis in allowed.get(db,set()):
        if db in ('embase','scopus') and (basis=='native count + empty result')!=(a.get('hits')==0):raise ValueError('原生零结果依据不匹配')
        if db=='wos' and (basis=='WOS Expanded QueryID recordids inventory + FR identity')!=(a.get('api_product')=='wos-expanded'):raise ValueError('WoS 原生依据与产品不符')
        return 'API_RESPONSE_REPARSED_LOCAL_ONLY'
    if channel=='import' and basis=='human-attested export scope + parsed count + unique native IDs':return 'HUMAN_EXPORT_ATTESTATION_LOCAL_ONLY'
    if channel=='browser' and basis=='human calibrated scope + exact query echo + observed count + unique IDs':return 'CALIBRATED_BROWSER_EVIDENCE_LOCAL_ONLY'
    raise ValueError('原生通道或覆盖依据未受支持；旧计数快照仅用于探索，须重新检索或导入')
