"""Optional, explicit public metadata and Zotero operations, never subscription PDFs."""
import hashlib, re, time, getpass
from urllib.parse import quote
import requests
from ..core import read, dump, doi, norm, now
from ..access import approve, tty
from pathlib import Path

def crossref_updates(p,d):
    d=doi(d)
    if not re.fullmatch(r'10\.\d{4,9}/[^\s]+',d) or len(d)>500: raise ValueError('无效 DOI')
    r=requests.get('https://api.crossref.org/works/'+quote(d,safe=''),timeout=30,allow_redirects=False)
    if r.status_code!=200: return {'doi':d,'status':'UNVERIFIED','http':r.status_code}
    msg=r.json()['message']
    if doi(msg.get('DOI'))!=d: raise ValueError('Crossref DOI 不匹配')
    # Crossref relation metadata may be absent even for corrected/retracted papers.
    x={'doi':d,'status':'SIGNALS_REVIEW' if msg.get('update-to') or msg.get('updated-by') or msg.get('relation') else 'NO_SIGNAL_IN_RESPONSE','update_to':msg.get('update-to',[]),'updated_by':msg.get('updated-by',[]),'relation':msg.get('relation',{}),'source':'Crossref REST API','at':now(),'note':'不是撤稿排除证明；需核对 PubMed、出版社及正式勘误。'}
    dump(Path(p)/'v3'/'updates'/(hashlib.sha256(d.encode()).hexdigest()+'.json'),x);return x

def zotero(p,user_id,collection=None):
    """Add metadata-only items to an explicit user library. Reconcile by stable per-record tag.
    No blind POST retry; user checks uncertain write before re-running.
    """
    if not re.fullmatch(r'\d{1,20}',user_id): raise ValueError('Zotero user ID 无效')
    if collection and not re.fullmatch(r'[A-Z0-9]{8}',collection): raise ValueError('collection key 无效')
    p=Path(p); src=p/'outputs'/'unique_records_provisional.json'; rows=read(src)
    approve(f'仅向 Zotero user {user_id} 发送 {len(rows)} 条暂定去重后的书目元数据（无摘要、PDF、凭据）；确认有权共享')
    key=getpass.getpass('Zotero write API key（不回显）：');
    if not key: raise ValueError('缺少 key')
    base=f'https://api.zotero.org/users/{user_id}/items'; h={'Zotero-API-Key':key,'Zotero-API-Version':'3','Content-Type':'application/json'}
    from ..fulltext import identity_title
    result=[]; path=p/'v3'/'zotero_receipts.json'
    # Stable by DOI/PMID or full normalized metadata; distinct reports remain distinct.
    for r in rows:
        ident=r.get('doi') or r.get('pmid') or '|'.join([norm(r.get('title')),norm(r.get('authors')),str(r.get('year')),norm(r.get('journal'))])
        tag='metasearch-'+hashlib.sha256(ident.encode()).hexdigest()[:32]
        if not r.get('title'): continue
        try:
            x=requests.get(base,params={'tag':tag,'limit':2},headers=h,timeout=30,allow_redirects=False)
            if x.status_code!=200: raise RuntimeError('query_failed')
            found=x.json()
            if found:
                result.append({'tag':tag,'status':'EXISTING_REVIEW' if len(found)>1 or identity_title(found[0].get('data',{}).get('title'))!=identity_title(r['title']) or (collection and collection not in found[0].get('data',{}).get('collections',[])) else 'EXISTING'}); dump(path,result); continue
            item={'itemType':'journalArticle','title':r['title'],'date':r.get('year',''),'publicationTitle':r.get('journal',''),'DOI':r.get('doi',''),'volume':r.get('volume',''),'issue':r.get('issue',''),'pages':r.get('pages',''),'creators':[{'creatorType':'author','name':a.strip()} for a in r.get('authors','').split(';') if a.strip()],'tags':[{'tag':tag}]}
            if collection: item['collections']=[collection]
            w=requests.post(base,headers=h,json=[item],timeout=30,allow_redirects=False)
            if w.status_code!=200:raise RuntimeError('write_unconfirmed')
            receipt=w.json();ok=receipt.get('successful')
            if not isinstance(ok,dict) or set(ok)!={'0'} or receipt.get('failed') or receipt.get('unchanged') or not isinstance(ok['0'],dict) or not isinstance(ok['0'].get('key'),str) or not re.fullmatch(r'[A-Z0-9]{8}',ok['0']['key']):raise RuntimeError('write_unconfirmed')
            result.append({'tag':tag,'status':'ADDED'}); dump(path,result); time.sleep(1)
        except Exception as e:
            result.append({'tag':tag,'status':'STOPPED_UNCONFIRMED','error_type':type(e).__name__}); dump(path,result); break
    return result
