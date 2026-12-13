"""Explicit, replayable abstract continuation and native API query diagnostics.
No approvals are inferred; no changes to native search counts or snapshots.
"""
import json, re, time, hashlib
from pathlib import Path
from . import core, search_rc6 as S, fulltext as F
from .parsers import pubmed_xml, json_pairs, reject_constant
from . import search_rc8 as V

EFETCH='https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi'
TERMINAL={'EXTERNAL_TEXT_PRESENT','NO_EXACT_IDENTIFIER','SOURCE_HAS_NO_TEXT_NOT_CONFIRMED_ABSENT','IDENTITY_UNRESOLVED','AMBIGUOUS_OR_INCOMPLETE_RESPONSE','SOURCE_TEXT_UNUSABLE'}

def pubmed_parse(row,raw):
    records=pubmed_xml(raw)
    pmid=row.get('pmid',''); doi=F.safe_doi(row.get('doi',''))
    if not re.fullmatch(r'[1-9][0-9]*',pmid) or len(records)!=1 or records[0]['pmid']!=pmid or not F.match({**row,'doi':doi},records[0]):
        return {'state':'IDENTITY_UNRESOLVED'}
    text=records[0]['abstract']
    if not text.strip():return {'state':'SOURCE_HAS_NO_TEXT_NOT_CONFIRMED_ABSENT'}
    if len(text)>1_000_000:return {'state':'SOURCE_TEXT_UNUSABLE'}
    return {'state':'EXTERNAL_TEXT_PRESENT','abstract':text,'source':'PubMed EFetch','pmid':pmid,'doi':doi,'text_sha256':core.text_hash(text),'fullness_verified':False}

def pubmed_lookup(row):
    pmid=row.get('pmid','')
    if not re.fullmatch(r'[1-9][0-9]*',pmid):return {'state':'NO_EXACT_IDENTIFIER'},None
    with S.requests.Session() as session:
        session.trust_env=False
        with session.get(EFETCH,params={'db':'pubmed','id':pmid,'retmode':'xml','tool':'MetaSearchStudio'},headers={'Accept':'application/xml','User-Agent':'MetaSearchStudio/RC7'},timeout=(10,30),allow_redirects=False,stream=True) as response:
            if response.status_code in (401,403,429):raise PermissionError('ACCESS_OR_QUOTA_BLOCKED')
            if response.status_code!=200:raise ValueError('EFETCH_HTTP_'+str(response.status_code))
            data=bytearray();deadline=time.monotonic()+60
            for chunk in response.iter_content(65536):
                if time.monotonic()>deadline:raise TimeoutError('EFetch deadline')
                data.extend(chunk)
                if len(data)>5*1024*1024:raise ValueError('EFetch response too large')
    raw=bytes(data);return pubmed_parse(row,raw),raw

def replay(row,source,raw):
    if len(raw)>5*1024*1024:raise ValueError('abstract response too large')
    if source=='Europe PMC':return S.parse_abstract_response(row,json.loads(raw,object_pairs_hook=json_pairs,parse_constant=reject_constant))
    if source=='PubMed EFetch':return pubmed_parse(row,raw)
    raise ValueError('unknown abstract source')

def apply(row,ledger,result):
    if result['state']=='EXTERNAL_TEXT_PRESENT':
        row['abstract']=result['abstract'];row['abstract_state']=result['state']
        ledger.update(state=result['state'],reason='REPLAYED_EXACT_ID_TITLE_MATCH',selected_text_sha256=result['text_sha256'],external_evidence={k:v for k,v in result.items() if k!='abstract'})

def resume(folder,previous,rows,ledger,native_rows,sources):
    """Reparse old wire bytes under current identities; no trust in old selected text."""
    base=Path(folder).parent
    if not re.fullmatch(r'(?:export|checkpoint)-[a-f0-9]{32}',previous):raise ValueError('invalid resume export ID')
    old=base/previous
    if old.is_symlink() or not old.is_dir():raise ValueError('invalid resume directory')
    checkpoint=previous.startswith('checkpoint-')
    manifest=old/('checkpoint.json' if checkpoint else 'manifest.json')
    if manifest.is_symlink() or not manifest.is_file():raise ValueError('invalid manifest')
    document=core.read(manifest);files=document['files']
    def verified(name):
        p=old/name
        if p.is_symlink() or not p.is_file() or (p.parent!=old and p.parent.is_symlink()) or core.sha(p)!=files.get(name):raise ValueError('resume evidence mismatch: '+name)
        return p
    if checkpoint:
        from .search_rc9 import snapshot_digest
        if document.get('state')!='CHECKPOINT_NOT_EXPORT' or document.get('native_digest')!=snapshot_digest(native_rows,sources):raise ValueError('checkpoint native scope/approval changed')
        previous_rows=document['entries']
    else:
        if core.read(verified('all_records.json'))!=native_rows or core.read(verified('summary.json'))['sources']!=sources:raise ValueError('resume native scope/approval changed')
        previous_rows=core.read(verified('abstract_enrichment.json'))
    by={r['record_key']:(r,l) for r,l in zip(rows,ledger)};out=[];done=set();seen=set()
    vendors=V.vendor_members(rows,native_rows) if any(e.get('lookup_source') in V.VENDORS or e.get('vendor_before_public_source') for e in previous_rows) else {}
    rawdir=Path(folder)/'abstract_raw';rawdir.mkdir(exist_ok=True)
    for entry in previous_rows:
        key=entry['record_key'];state=entry['state']
        if key not in by or key in seen:raise ValueError('invalid/duplicate resume key')
        seen.add(key);r,l=by[key]
        if l['state']!='UNAVAILABLE':raise ValueError('resume target changed')
        if state not in TERMINAL:continue
        name=entry.get('raw_file');source=entry.get('lookup_source','Europe PMC')
        if name:
            if not re.fullmatch(r'abstract_raw/[0-9]{5}\.(json|xml)',name):raise ValueError('invalid resume raw filename')
            raw=verified(name).read_bytes()
            if hashlib.sha256(raw).hexdigest()!=entry.get('raw_sha256'):raise ValueError('resume raw hash mismatch')
            if source in V.VENDORS:
                vs,member=vendors[key]
                if vs!=source or entry.get('native_member_key')!=member['record_key']:raise ValueError('vendor native scope mismatch')
                result=V.parse_vendor(r,member,source,raw);result['native_member_key']=member['record_key']
            else:result=replay(r,source,raw)
            if entry.get('vendor_before_public_source'):
                vs,member=vendors[key];first=entry.get('vendor_before_public_file','')
                if source in V.VENDORS or vs!=entry['vendor_before_public_source'] or member['record_key']!=entry.get('native_member_key') or not re.fullmatch(r'vendor-before-public-[0-9]{5}\.json',first):raise ValueError('vendor fallback scope mismatch')
                initial=verified(first).read_bytes()
                if hashlib.sha256(initial).hexdigest()!=entry.get('vendor_before_public_sha256') or V.parse_vendor(r,member,vs,initial)['state']!=V.NO_TEXT:raise ValueError('vendor fallback evidence mismatch')
                dest=Path(folder)/f'vendor-before-public-{len(out):05}.json';dest.write_bytes(initial)
                result.update(vendor_before_public_file=dest.name,vendor_before_public_sha256=core.sha(dest),vendor_before_public_source=vs,native_member_key=member['record_key'])
            if source=='PubMed EFetch':
                first=entry.get('fallback_from_raw_file','')
                if not re.fullmatch(r'epmc-before-fallback-[0-9]{5}\.json',first):raise ValueError('missing fallback evidence')
                initial=verified(first).read_bytes()
                if hashlib.sha256(initial).hexdigest()!=entry.get('fallback_from_raw_sha256') or replay(r,'Europe PMC',initial)['state']!='SOURCE_HAS_NO_TEXT_NOT_CONFIRMED_ABSENT':raise ValueError('fallback evidence mismatch')
                new_first=Path(folder)/f'epmc-before-fallback-{len(out):05}.json';new_first.write_bytes(initial)
                result.update(fallback_from_raw_file=new_first.name,fallback_from_raw_sha256=core.sha(new_first))
            if result['state']!=state:raise ValueError('resume response state changed')
            target=rawdir/f'{len(out):05}{Path(name).suffix}';target.write_bytes(raw)
            result.update(raw_file='abstract_raw/'+target.name,raw_sha256=core.sha(target),lookup_source=source)
        elif state=='NO_EXACT_IDENTIFIER' and S.abstract_query(r) is None and not entry.get('vendor_before_public_source') and source not in V.VENDORS:result={'state':state,'lookup_source':source}
        else:raise ValueError('missing replayable response')
        apply(r,l,result);out.append({'record_key':key,**result});done.add(key)
    return out,done

def enrich(rows,ledger,folder,limit,native_rows,sources,previous=None,pubmed_fallback=False,vendor_abstracts=False,vault=False,checkpoint=None):
    if type(limit) is not int or not 1<=limit<=200:raise ValueError('每批 1–200 条')
    if len(rows)!=len(ledger) or any(r['record_key']!=l['record_key'] for r,l in zip(rows,ledger)):raise ValueError('账本不对齐')
    out,done=resume(folder,previous,rows,ledger,native_rows,sources) if previous else ([],set())
    if checkpoint and out:checkpoint(out)
    targets=[(r,l) for r,l in zip(rows,ledger) if l['state']=='UNAVAILABLE' and r['record_key'] not in done]
    if not targets:return out,len(out),0
    vendors=V.vendor_members(rows,native_rows) if vendor_abstracts else {}
    S.access.approve(f'确认补全最多 {min(limit,len(targets))} 条缺失摘要；Europe PMC'+('，允许 PMID 精确 PubMed EFetch 补充' if pubmed_fallback else '')+('；优先 Scopus META_ABS / WoS Expanded FR（可能消耗机构配额，须有存储权限）'+('，读取钥匙串' if vault else '') if vendor_abstracts else '')+'；不修改原生计数')
    reused=len(out);rawdir=Path(folder)/'abstract_raw';rawdir.mkdir(exist_ok=True)
    for r,l in targets[:limit]:
        source='Europe PMC';fallback_evidence={}
        try:
            if r['record_key'] in vendors:
                source,member=vendors[r['record_key']]
                time.sleep(1);result,raw=V.vendor_lookup(r,member,source,vault)
                fallback_evidence={'native_member_key':member['record_key']}
                # Only a matched empty vendor record can proceed to public lookup. Keep its evidence.
                if result['state']==V.NO_TEXT and S.abstract_query(r) is not None:
                    if raw is None:raise ValueError('missing vendor response')
                    first=Path(folder)/f'vendor-before-public-{len(out):05}.json';first.write_bytes(raw)
                    fallback_evidence.update(vendor_before_public_file=first.name,vendor_before_public_sha256=core.sha(first),vendor_before_public_source=source)
                    source='Europe PMC';time.sleep(1);result,raw=S.abstract_lookup(r)
            else:time.sleep(1);result,raw=S.abstract_lookup(r)
            # Do not replace contradictory identity evidence or proceed after access/network errors.
            if source=='Europe PMC' and pubmed_fallback and result['state']=='SOURCE_HAS_NO_TEXT_NOT_CONFIRMED_ABSENT' and re.fullmatch(r'[1-9][0-9]*',r.get('pmid','')):
                # retain first wire response separately; resume uses the selected final response
                if raw is None:raise ValueError('missing Europe PMC fallback evidence')
                first=Path(folder)/f'epmc-before-fallback-{len(out):05}.json';first.write_bytes(raw)
                fallback_evidence.update(fallback_from_raw_file=first.name,fallback_from_raw_sha256=core.sha(first))
                time.sleep(1);source='PubMed EFetch';result,raw=pubmed_lookup(r)
            result['lookup_source']=source;result.update(fallback_evidence)
            if raw is not None:
                f=rawdir/(f'{len(out):05}'+('.xml' if source=='PubMed EFetch' else '.json'))
                f.write_bytes(raw);result.update(raw_file='abstract_raw/'+f.name,raw_sha256=core.sha(f))
            apply(r,l,result);out.append({'record_key':r['record_key'],**result})
        except Exception as exc:
            out.append({'record_key':r['record_key'],'state':'ACCESS_OR_QUOTA_BLOCKED' if isinstance(exc,PermissionError) else 'LOOKUP_FAILED','error_type':type(exc).__name__});break
        if checkpoint:checkpoint(out)
        if result['state']=='SOURCE_ERROR':break
    return out,reused,len(out)-reused
