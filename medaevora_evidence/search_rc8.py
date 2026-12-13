"""Opt-in vendor abstract retrieval and NLM descriptor lookup.
Only supplements already verified native records. No changes to native search counts.
"""
import json, os, re, time, hashlib
from . import core, access, fulltext as F, search_rc6 as S
from .native_scope import scopus_identity, wos_uid
from .count_integrity import count
from .parsers import json_pairs, reject_constant

SCOPUS='https://api.elsevier.com/content/abstract/eid/'
WOS='https://api.clarivate.com/api/wos'
MESH='https://id.nlm.nih.gov/mesh/lookup/descriptor'
VENDORS={'Scopus Abstract Retrieval':'scopus','WoS Expanded FR':'wos'}
NO_TEXT='SOURCE_HAS_NO_TEXT_NOT_CONFIRMED_ABSENT'


def allowed_url(url):
    return url in (WOS,MESH) or bool(re.fullmatch(re.escape(SCOPUS)+r'2-s2\.0-[0-9]+',url)) or bool(re.fullmatch(re.escape(WOS)+r'/query/[0-9]{1,18}',url))


def clean_text(value):
    if value is None or value=='':return ''
    if not isinstance(value,str) or len(value)>1_000_000:raise ValueError('unexpected abstract field')
    # Preserve plain biomedical symbols; only normalize whitespace. Do not strip arbitrary angle brackets.
    if any(c=='\ufffd' or ord(c)<32 and c not in '\r\n\t' or 0xd800<=ord(c)<=0xdfff for c in value):raise ValueError('invalid text')
    return core.flat(value)


def obj(value):
    if not isinstance(value,dict) or any(value.get(k) for k in ('error','errors','error-response','service-error')):raise ValueError('vendor error or invalid object')
    return value


def items(value):
    if isinstance(value,dict):return [value]
    if isinstance(value,list) and all(isinstance(v,dict) for v in value):return value
    raise ValueError('unexpected list')


def unique_text(values):
    vals={clean_text(v) for v in values if v is not None and v!=''}
    if len(vals)>1:raise ValueError('conflicting identifiers')
    return next(iter(vals),'')


def scopus_record(payload):
    x=obj(obj(payload)['abstract-retrieval-response']);c=obj(x['coredata'])
    eid=scopus_identity(c,lambda v:v or '')
    return {'id':eid,'title':clean_text(c['dc:title']),'doi':F.safe_doi(clean_text(c.get('prism:doi'))),'pmid':clean_text(c.get('pubmed-id')),'abstract':clean_text(c.get('dc:description'))}


def wos_page(payload):
    p=obj(payload);q=obj(p['QueryResult']);n=count(q['RecordsFound'],wire=True)
    data=obj(p['Data']); rs=obj(data['Records'])['records']
    if rs in (None,'') and n==0:return n,[]
    records=obj(rs)['REC'] if isinstance(rs,dict) and 'REC' in rs else [] if rs=={} and n==0 else None
    if not isinstance(records,list) or len(records)!=min(n,1):raise ValueError('unexpected Expanded sample size')
    return n,records


def wos_record(rec):
    r=obj(rec);uid=wos_uid(r['UID']);s=obj(r['static_data']);summary=obj(s['summary'])
    title=unique_text(t.get('content') for t in items(obj(summary['titles'])['title']) if t.get('type')=='item')
    if not title:raise ValueError('missing item title')
    md=obj(s['fullrecord_metadata']);abstracts=md.get('abstracts');text=''
    if abstracts is not None and abstracts not in ({},{'count':0},{'count':'0'}):
        a=obj(abstracts);aa=items(a['abstract'])
        if 'count' in a and count(a['count'],wire=True)!=len(aa):raise ValueError('abstract count mismatch')
        # Multiple language/version abstracts need review rather than merging them.
        if len(aa)!=1:raise ValueError('multiple abstract variants')
        at=obj(aa[0]['abstract_text']);pp=at['p'];pp=[pp] if isinstance(pp,str) else pp
        if not isinstance(pp,list) or not all(isinstance(p,str) for p in pp):raise ValueError('invalid paragraphs')
        if 'count' in at and count(at['count'],wire=True)!=len(pp):raise ValueError('paragraph count mismatch')
        text=clean_text('\n'.join(pp))
    identifiers=obj(obj(obj(r.get('dynamic_data',{})).get('cluster_related',{})).get('identifiers',{})).get('identifier',[])
    ids=items(identifiers)
    doi=unique_text(F.safe_doi(clean_text(x.get('value'))) for x in ids if x.get('type') in ('doi','xref_doi'))
    pmid=unique_text(clean_text(x.get('value')).removeprefix('MEDLINE:') for x in ids if x.get('type')=='pmid')
    return {'id':uid,'title':title,'doi':doi,'pmid':pmid,'abstract':text}


def parse_vendor(row,member,source,raw):
    if len(raw)>5*1024*1024:raise ValueError('oversize response')
    p=json.loads(raw,object_pairs_hook=json_pairs,parse_constant=reject_constant)
    if source=='Scopus Abstract Retrieval':
        if member['database']!='scopus':raise ValueError('wrong native source')
        x=scopus_record(p)
    elif source=='WoS Expanded FR':
        if member['database']!='wos':raise ValueError('wrong native source')
        n,rs=wos_page(p)
        if n!=1:return {'state':'IDENTITY_UNRESOLVED'}
        x=wos_record(rs[0])
    else:raise ValueError('unknown vendor')
    if x['id']!=member['id'] or not x['title'] or F.identity_title(x['title'])!=F.identity_title(row['title']):return {'state':'IDENTITY_UNRESOLVED'}
    for target in (member,row):
        for key in ('doi','pmid'):
            a=F.safe_doi(target.get(key,'')) if key=='doi' else target.get(key,'')
            if a and x[key] and a!=x[key]:return {'state':'IDENTITY_UNRESOLVED'}
    if x['pmid'] and not re.fullmatch(r'[1-9][0-9]*',x['pmid']):return {'state':'IDENTITY_UNRESOLVED'}
    if not x['abstract']:return {'state':NO_TEXT}
    return {'state':'EXTERNAL_TEXT_PRESENT','abstract':x['abstract'],'source':source,'source_id':x['id'],'doi':x['doi'],'pmid':x['pmid'],'text_sha256':core.text_hash(x['abstract']),'fullness_verified':False}


def vendor_members(rows,native_rows):
    # Same conservative grouping as the export. Never use a foreign group or guessed ID.
    from .search_infra import groups_for
    by={};targets={r['record_key']:r for r in rows}
    for group in groups_for(native_rows)[0]:
        keys={r['record_key'] for r in group}
        for key in keys & targets.keys():
            r=targets[key]
            for db,source in (('scopus','Scopus Abstract Retrieval'),('wos','WoS Expanded FR')):
                candidates=[m for m in group if m['database']==db]
                if len({m['id'] for m in candidates})!=1:continue
                m=sorted(candidates,key=lambda x:x['record_key'])[0]
                if db=='scopus':scopus_identity({'eid':m['id']},lambda x:x or '')
                else:wos_uid(m['id'])
                by[r['record_key']]=(source,m);break
    return by


def headers(source,vault):
    names=('ELSEVIER_API_KEY','ELSEVIER_INST_TOKEN') if source=='Scopus Abstract Retrieval' else ('WOS_EXPANDED_API_KEY',)
    b=access.backend() if vault else None
    c={k:(b.get_password(access.SERVICE,k) if b else os.getenv(k)) for k in names}
    if not c[names[0]]:raise PermissionError('CREDENTIALS_NOT_PRESENT_OR_UNAVAILABLE')
    if source=='Scopus Abstract Retrieval':
        h={'X-ELS-APIKey':c[names[0]]}
        if c[names[1]]:h['X-ELS-Insttoken']=c[names[1]]
        return h
    return {'X-ApiKey':c[names[0]]}


def vendor_lookup(row,member,source,vault=False):
    if source=='Scopus Abstract Retrieval':
        eid=scopus_identity({'eid':member['id']},lambda x:x or '')
        url,params=SCOPUS+eid,{'view':'META_ABS'}
    elif source=='WoS Expanded FR':
        uid=wos_uid(member['id']);url,params=WOS,{'databaseId':'WOS','usrQuery':'UT=('+uid+')','count':1,'firstRecord':1,'optionView':'FR'}
    else:raise ValueError('unknown vendor')
    _,raw=S.bounded_json(url,params,headers(source,vault))
    return parse_vendor(row,member,source,raw),raw


def expanded_probe(query,vault=False):
    if not isinstance(query,str) or not query.strip() or len(query)>2000 or any(ord(c)<32 and c not in '\r\n\t' for c in query):raise ValueError('invalid query')
    access.approve('确认使用 WoS Expanded FR 配额检索 1 条原生样本；query SHA256 '+core.text_hash(query)+'；非正式检索')
    try:
        p,raw=S.bounded_json(WOS,{'databaseId':'WOS','usrQuery':query,'count':1,'firstRecord':1,'optionView':'FR'},headers('WoS Expanded FR',vault))
        n,rs=wos_page(p);r=wos_record(rs[0]) if rs else None
        return {'state':'EXPANDED_SAMPLE_ONLY','sample_hits':n,'sample_abstract_present':bool(r['abstract']) if r else None,'query_sha256':core.text_hash(query),'raw_response_sha256':hashlib.sha256(raw).hexdigest(),'production_ready':False}
    except PermissionError:return {'state':'ACCESS_OR_QUOTA_BLOCKED','production_ready':False}
    except Exception as exc:return {'state':'PROBE_FAILED','error_type':type(exc).__name__,'production_ready':False}


def mesh_candidates(term,payload,mode):
    if not isinstance(payload,list) or len(payload)>20:raise ValueError('invalid NLM response')
    out=[];seen=set()
    for x in payload:
        x=obj(x);label=clean_text(x['label']);resource=x['resource']
        if not isinstance(resource,str) or not re.fullmatch(r'https?://id\.nlm\.nih\.gov/mesh/D(?:[0-9]{6}|[0-9]{9})',resource) or not label or (resource,label) in seen:raise ValueError('invalid descriptor')
        if mode=='exact' and label.casefold()!=term.casefold():raise ValueError('non-exact descriptor in exact response')
        seen.add((resource,label));out.append({'label':label,'descriptor_ui':resource.rsplit('/',1)[1],'resource':resource})
    return out


def mesh_lookup(terms,mode='exact'):
    if mode not in ('exact','contains') or not isinstance(terms,list) or not 1<=len(terms)<=20:raise ValueError('1–20 terms, exact or contains')
    if any(not isinstance(t,str) or not t.strip() or len(t)>200 or any(ord(c)<32 for c in t) for t in terms):raise ValueError('invalid heading')
    terms=list(dict.fromkeys(t.strip() for t in terms))
    access.approve('确认向 NLM 查询最多 '+str(len(terms))+' 个 MeSH 候选词；不修改检索式或审批')
    out=[]
    for t in terms:
        try:
            time.sleep(1);p,raw=S.bounded_json(MESH,{'label':t,'match':mode,'limit':20});c=mesh_candidates(t,p,mode)
            out.append({'term':t,'state':'EXACT_LABEL_MATCH' if mode=='exact' and len(c)==1 else 'CANDIDATES_REVIEW' if c else 'NO_LABEL_MATCH','candidates':c,'raw_response':p,'raw_response_sha256':hashlib.sha256(raw).hexdigest()})
        except Exception as exc:
            out.append({'term':t,'state':'LOOKUP_STOPPED','error_type':type(exc).__name__});break
    return {'state':'DESCRIPTOR_LOOKUP_NOT_APPROVED','mode':mode,'results':out,'production_ready':False,'note':'当前词表标签查询；不证明历史版本、同义词完整性、主题相关性或 Emtree 映射。'}
