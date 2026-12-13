"""Screening-stage full-text queue. OA discovery is not a substitute for database retrieval."""
import os, re, csv, time, shutil, tempfile, hashlib
from pathlib import Path
from urllib.parse import quote, urlsplit
import requests
from defusedxml import ElementTree as ET
from .core import dump, read, norm, doi, now, sha, text_hash
from .access import origin, approve, get_provider, profile, manual_profile
from .count_integrity import read_snapshot
import unicodedata

MAX=100*1024*1024
EPMC='https://www.ebi.ac.uk/europepmc/webservices/rest/'
LICENSES={'cc-by','cc-by-sa','cc0','cc-by-nc','cc-by-nc-sa','cc-by-nd','cc-by-nc-nd'}

def safe_doi(s):
    s=doi(s)
    return s if re.fullmatch(r'10\.\d{4,9}/[^\s<>"\x00-\x1f]+',s) else ''

def root(p):
    d=Path(p)/'fulltext'
    if d.is_symlink():raise ValueError('全文目录不能是符号链接')
    d.mkdir(parents=True,exist_ok=True); return d

def report_row(r):
    k=r['record_key']
    if not isinstance(k,str) or not k.strip() or not isinstance(r.get('title'),str) or not r['title'].strip():raise ValueError('全文队列题录错误')
    return {'report_id':text_hash(k)[:24],'record_key':k,'title':r['title'],'doi':safe_doi(r.get('doi','')),'pmid':r.get('pmid',''),'year':r.get('year',''),'authors':r.get('authors',''),'journal':r.get('journal','')}

def export_source(p,export_id):
    if not isinstance(export_id,str) or not re.fullmatch(r'export-[a-f0-9]{32}',export_id):raise ValueError('无效检索交付编号')
    base=Path(p)/'search-infra';folder=base/export_id
    if base.is_symlink() or folder.is_symlink() or not folder.is_dir():raise ValueError('检索交付路径异常')
    manifest=folder/'manifest.json';src=folder/'unique_records.json'
    if manifest.is_symlink() or src.is_symlink():raise ValueError('检索交付文件异常')
    m=read_snapshot(manifest)
    if not isinstance(m,dict) or not isinstance(m.get('files'),dict) or m['files'].get('unique_records.json')!=sha(src):raise ValueError('检索交付题录哈希不符')
    return src,sha(manifest)

def source_rows(p,export_id=None):
    src=export_source(p,export_id)[0] if export_id is not None else Path(p)/'outputs'/'unique_records_provisional.json'
    if src.is_symlink():raise ValueError('全文来源不能是符号链接')
    rows=read_snapshot(src)
    if not isinstance(rows,list):raise ValueError('题录必须为数组')
    by={}
    for row in rows:
        r=report_row(row);k=r['record_key']
        if k in by:raise ValueError('全文来源存在重复记录')
        by[k]=r
    return src,by

def queue_checked(p):
    file=root(p)/'queue.json'
    if file.is_symlink():raise ValueError('全文队列不能是符号链接')
    q=read_snapshot(file)
    if not isinstance(q,dict):raise ValueError('全文队列格式异常')
    export_id=q.get('source_export');src,by=source_rows(p,export_id)
    if export_id is not None and q.get('export_manifest_sha256')!=export_source(p,export_id)[1]:raise ValueError('检索交付清单已变化')
    if q.get('records_sha256')!=sha(src) or not isinstance(q.get('reports'),list) or not q['reports']:raise ValueError('全文队列来源已变化或不完整，请重新建立队列')
    seen=set()
    for r in q['reports']:
        if not isinstance(r,dict) or not isinstance(r.get('record_key'),str) or by.get(r['record_key'])!=r or r['report_id'] in seen:raise ValueError('全文队列身份或重复记录异常')
        seen.add(r['report_id'])
    return q

def prepare(p,selection,export_id=None):
    """CSV with record_key and decision=retrieve; no implicit full-corpus download."""
    d=root(p); source,by=source_rows(p,export_id); selected=[]; seen=set()
    with open(selection,encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        if not reader.fieldnames or len(set(reader.fieldnames))!=len(reader.fieldnames) or not {'record_key','decision'}<=set(reader.fieldnames):raise ValueError('选择表表头异常')
        for row in reader:
            if None in row or any(v is None for v in row.values()):raise ValueError('选择表行宽异常')
            if row.get('decision','').strip().lower()!='retrieve': continue
            k=row['record_key']
            if k not in by or k in seen: raise ValueError('筛选记录未知或重复')
            seen.add(k); selected.append(by[k])
    if not selected: raise ValueError('没有明确标为 retrieve 的题录')
    q={'created_at':now(),'records_sha256':sha(source),'selection_sha256':sha(selection),'reports':selected}
    if export_id is not None:q.update(source_export=export_id,export_manifest_sha256=export_source(p,export_id)[1])
    f=d/'queue.json'
    if f.is_symlink():raise ValueError('全文队列路径异常')
    if f.exists():
        previous=queue_checked(p)
        if previous['reports']!=selected or previous['records_sha256']!=q['records_sha256'] or previous.get('source_export')!=export_id: raise ValueError('已有全文队列；请另建版本或保留旧队列后人工迁移')
        return {'reports':len(selected),'reused':True}
    dump(f,q); return {'reports':len(selected),'queue':str(f)}

def get(p,rid):
    if not re.fullmatch('[a-f0-9]{24}',rid): raise ValueError('非法 report_id')
    q=queue_checked(p); r=next((x for x in q['reports'] if x['report_id']==rid),None)
    if r is None: raise ValueError('未知 report_id')
    return r,report_folder(p,rid)

def report_folder(p,rid):
    folder=root(p)/'reports'/rid
    if folder.is_symlink() or folder.parent.is_symlink():raise ValueError('全文报告目录不能是符号链接')
    folder.mkdir(parents=True,exist_ok=True); return folder

def fetch(url,params=None,limit=MAX):
    """Fixed HTTPS API callers only; no redirects, auth cookies, or exception URL logging."""
    if origin(url) not in ('https://www.ebi.ac.uk','https://api.unpaywall.org','https://api.openalex.org'): raise ValueError('非白名单 API')
    time.sleep(1)
    with requests.Session() as session:
        session.trust_env=False
        with session.get(url,params=params,timeout=(15,60),stream=True,allow_redirects=False,headers={'User-Agent':'MetaSearchStudio/3.0 research retrieval'}) as r:
            if r.status_code in (401,403,429): raise PermissionError('授权/限额异常；停止该渠道')
            if r.status_code==404: return None
            if r.status_code!=200: raise ValueError('API 响应异常')
            chunks=[]; n=0
            for chunk in r.iter_content(65536):
                n+=len(chunk)
                if n>limit: raise ValueError('响应超过大小限制')
                chunks.append(chunk)
            return b''.join(chunks)

def js(url,params):
    import json
    b=fetch(url,params,10*1024*1024);
    from .parsers import json_pairs,reject_constant
    return json.loads(b,object_pairs_hook=json_pairs,parse_constant=reject_constant) if b is not None else None

def identity_title(s):
    if not isinstance(s,str):return ''
    # Retain biomedical polarity and other symbols, normalize whitespace only.
    return ' '.join(unicodedata.normalize('NFKC',s).casefold().replace('−','-').split())

def match(r,x):
    if r['doi'] and safe_doi(x.get('doi',''))!=r['doi']: return False
    if r['pmid'] and x.get('pmid') and str(x['pmid'])!=r['pmid']: return False
    return bool((r['doi'] or (r['pmid'] and str(x.get('pmid',''))==r['pmid'])) and identity_title(x.get('title',''))==identity_title(r['title']))

def candidate(source,url,version='',license='',kind='landing',pmcid=''):
    if not url: return None
    try: origin(url)
    except ValueError: return None
    if urlsplit(url).query or urlsplit(url).fragment: return None # do not persist temporary signed links or tokens
    return {'source':source,'url':url,'version':version or 'unknown','license':license or 'unknown','kind':kind,'pmcid':pmcid,'discovered_at':now()}

def discover(p,rid):
    r,f=get(p,rid); out=[]; errors=[]; skipped=[]
    def add(*a,**kw):
        c=candidate(*a,**kw)
        if c and not any(x['url']==c['url'] for x in out): out.append(c)
    if r['doi'] or re.fullmatch(r'\d+',r['pmid'] or ''):
        try:
            query='DOI:"'+r['doi']+'"' if r['doi'] and '"' not in r['doi'] else 'EXT_ID:'+r['pmid']+' AND SRC:MED'
            j=js(EPMC+'search',{'query':query,'format':'json','resultType':'core','pageSize':25}) or {}
            for x in j.get('resultList',{}).get('result',[]):
                if not match(r,x): continue
                pmc=x.get('pmcid','')
                if re.fullmatch(r'PMC\d+',pmc) and x.get('isOpenAccess')=='Y': add('Europe PMC',EPMC+pmc+'/fullTextXML',license=x.get('license',''),kind='xml',pmcid=pmc)
                for u in x.get('fullTextUrlList',{}).get('fullTextUrl',[]):
                    if u.get('availabilityCode')=='OA': add('Europe PMC',u.get('url'),kind='landing')
        except Exception as e: errors.append({'source':'Europe PMC','error':type(e).__name__})
    if r['doi']:
        email=os.getenv('UNPAYWALL_EMAIL')
        if email:
            try:
                j=js('https://api.unpaywall.org/v2/'+quote(r['doi'],safe='/'),{'email':email}) or {}
                if match(r,j):
                    for x in j.get('oa_locations',[]):
                        add('Unpaywall',x.get('url_for_pdf'),x.get('version'),x.get('license'),kind='pdf'); add('Unpaywall',x.get('url_for_landing_page'),x.get('version'),x.get('license'))
            except Exception as e: errors.append({'source':'Unpaywall','error':type(e).__name__})
        else: skipped.append('Unpaywall: 未配置联系邮箱')
        key=os.getenv('OPENALEX_API_KEY')
        if key:
            try:
                j=js('https://api.openalex.org/works/https://doi.org/'+quote(r['doi'],safe='/'),{'api_key':key}) or {}
                if match(r,j):
                    for x in j.get('locations',[]):
                        if x.get('is_oa'): add('OpenAlex',x.get('pdf_url'),x.get('version'),x.get('license'),'pdf'); add('OpenAlex',x.get('landing_page_url'),x.get('version'),x.get('license'))
            except Exception as e: errors.append({'source':'OpenAlex','error':type(e).__name__})
        else: skipped.append('OpenAlex: 未配置 API key')
        add('DOI resolver','https://doi.org/'+quote(r['doi'],safe='/'),kind='landing')
    if r['pmid'] and re.fullmatch(r'\d+',r['pmid']): add('PubMed','https://pubmed.ncbi.nlm.nih.gov/'+r['pmid']+'/')
    data={'report_id':rid,'candidates':out,'errors':errors,'skipped':skipped,'note':'候选链接并非已获取全文；许可、版本与实际下载权限必须核验。'}; dump(f/'discovery.json',data); return data

def xml_check(data,r):
    x=ET.fromstring(data); title=x.find('./front/article-meta/title-group/article-title'); body=x.find('./body')
    if x.tag!='article':raise ValueError('XML 不是独立 JATS article')
    ids={}
    for a in x.findall('./front/article-meta/article-id'):
        kind=a.get('pub-id-type');value=''.join(a.itertext()).strip()
        if kind in ids and ids[kind]!=value:raise ValueError('XML 文章标识冲突')
        ids[kind]=value
    if title is None or body is None or not ''.join(body.itertext()).strip(): raise ValueError('XML 缺少正文或标题')
    if not match(r,{'title':''.join(title.itertext()),'doi':ids.get('doi',''),'pmid':ids.get('pmid','')}): raise ValueError('XML 身份不符')
    license_nodes=x.findall('./front/article-meta/permissions/license'); license_text=' '.join(' '.join(a.itertext())+' '+str(a.attrib) for a in license_nodes)
    if not license_text.strip() or re.search(r'all rights reserved|no reuse|不得转载',license_text,re.I) or not re.search(r'https?://creativecommons\.org/(?:licenses/(?:by|by-sa|by-nc|by-nc-sa|by-nd|by-nc-nd)/|publicdomain/zero/)|\bcc[ -](?:by(?:-nc)?(?:-sa|-nd)?|0)\b',license_text,re.I): raise ValueError('XML 未提供可识别开放许可，需人工核验')
    return {'title_match':True,'identifiers':ids,'license_evidence':license_text[:2000],'identity_verified':True}

def acquire_xml(p,rid):
    r,f=get(p,rid); candidates=read_snapshot(f/'discovery.json')['candidates']; c=next((x for x in candidates if x['kind']=='xml' and x['source']=='Europe PMC' and re.fullmatch(r'PMC\d+',x['pmcid'])),None)
    if not c: raise ValueError('未发现已匹配 OA XML')
    data=fetch(EPMC+c['pmcid']+'/fullTextXML')
    if data is None: raise ValueError('全文 XML 不可用')
    check=xml_check(data,r)
    ids=check['identifiers']; pmc=ids.get('pmc') or ids.get('pmcid')
    if pmc and pmc.removeprefix('PMC')!=c['pmcid'].removeprefix('PMC'):raise ValueError('XML PMCID 与候选不符')
    if get(p,rid)[0]!=r:raise ValueError('全文队列变化')
    target=f/('oa_'+hashlib.sha256(data).hexdigest()[:16]+'.xml')
    if target.is_symlink() or (target.exists() and sha(target)!=hashlib.sha256(data).hexdigest()):raise ValueError('全文目标冲突')
    if not target.exists():
        with target.open('xb') as out:out.write(data)
    return store(f,r,target,'Europe PMC','primary','OA XML',check,EPMC+c['pmcid']+'/fullTextXML',c['version'])

def pdf_check(path,r):
    from pypdf import PdfReader
    p=Path(path)
    if not p.is_file() or p.stat().st_size>MAX: raise ValueError('PDF 缺失或超出大小限制')
    with p.open('rb') as stream:
        if stream.read(5)!=b'%PDF-': raise ValueError('不是 PDF（可能是登录/错误网页）')
    pdf=PdfReader(str(p),strict=False)
    if pdf.is_encrypted or len(pdf.pages)==0: raise ValueError('PDF 加密或无页面')
    first=' '.join((x.extract_text() or '') for x in pdf.pages[:2]); title=norm(r['title']); found=len(title)>=12 and title in norm(first)
    doi_found=bool(r['doi'] and r['doi'].casefold() in first.casefold())
    return {'pages':len(pdf.pages),'title_match':found,'doi_seen':doi_found,'identity_verified':False,'note':'PDF 文本匹配仅为候选证据；正式身份/版本由人工核验，避免参考文献误命中。'}

def store(f,r,target,source,role,license,check,url='',version='unknown',reviewer=''):
    a={'revision':'r1-a19','report_identity':r,'report_id':r['report_id'],'file':target.name,'sha256':sha(target),'source':source,'role':role,'license_or_access_basis':license,'version':version,'url':url,'verification':check,'reviewer':reviewer,'at':now()}; name=target.stem+'.audit.json'
    if (f/name).is_symlink():raise ValueError('审计路径异常')
    if (f/name).exists():
        old=read_snapshot(f/name)
        if old.get('verification',{}).get('identity_verified') is True and check.get('identity_verified') is not True:raise ValueError('禁止未审核候选覆盖已核验全文')
    dump(f/name,a); return a

def import_pdf(p,rid,path,source,basis,version,role='primary',reviewer=''):
    r,f=get(p,rid)
    if not isinstance(source,str) or not isinstance(basis,str) or not source.strip() or not basis.strip(): raise ValueError('必须记录来源和许可/授权依据')
    if version not in ('published','accepted','preprint','unknown') or not isinstance(reviewer,str) or (reviewer and not reviewer.strip()):raise ValueError('全文版本或审核人错误')
    if role not in ('primary','supplement','protocol','correction'): raise ValueError('未知文件角色')
    if role!='primary' and not reviewer: raise ValueError('附属材料必须由人工核实与主研究关联')
    if role!='primary' and not has_verified_primary(f,r): raise ValueError('先核实主全文')
    # Work from a local byte snapshot before review; prevent source changes after approval.
    with tempfile.TemporaryDirectory(dir=f) as tmp:
        snap=Path(tmp)/'candidate.pdf'
        if not Path(path).is_file() or Path(path).stat().st_size>MAX:raise ValueError('PDF 文件异常')
        shutil.copyfile(path,snap)
        h=sha(snap); check=pdf_check(snap,r)
        if reviewer:
            approve(f'人工核实 {r["title"]} 的全文身份、文件角色、版本及使用授权；审核人 {reviewer}；文件 SHA-256 {h}')
            if sha(path)!=h:raise ValueError('人工核验期间原文件变化')
            check['identity_verified']=True; check['manual_verified']=True
        if get(p,rid)[0]!=r:raise ValueError('全文队列变化')
        target=f/(role+'_'+h[:16]+'.pdf')
        if target.is_symlink() or (target.exists() and sha(target)!=h):raise ValueError('目标全文冲突')
        if not target.exists():os.replace(snap,target)
        return store(f,r,target,source,role,basis,check,version=version,reviewer=reviewer)

def audit_file(f,r,af):
    af=Path(af)
    if af.is_symlink() or not af.is_file():raise ValueError('全文审计路径异常')
    x=read_snapshot(af);name=x.get('file','')
    if not isinstance(name,str) or not name or Path(name).name!=name or '\\' in name or x.get('report_id')!=r['report_id']:raise ValueError('全文审计身份异常')
    file=f/name
    if file.is_symlink() or not file.is_file() or file.resolve().parent!=f.resolve() or file.stat().st_size>MAX or sha(file)!=x.get('sha256'):raise ValueError('全文文件身份或哈希异常')
    if x.get('revision')!='r1-a19' or x.get('report_identity')!=r:return x,file,False
    if not isinstance(x.get('license_or_access_basis'),str) or not x['license_or_access_basis'].strip() or x.get('role') not in ('primary','supplement','protocol','correction'):raise ValueError('全文授权或角色异常')
    v=x.get('verification',{})
    if not isinstance(v,dict) or v.get('identity_verified') is not True:return x,file,False
    if file.suffix.lower()=='.xml':
        if x.get('source')!='Europe PMC' or x.get('role')!='primary' or xml_check(file.read_bytes(),r)!=v:raise ValueError('XML 证据复算不符')
    elif file.suffix.lower()=='.pdf':
        if v.get('manual_verified') is not True or not isinstance(x.get('reviewer'),str) or not x['reviewer'].strip():raise ValueError('PDF 需要真实人工身份及版本审核')
        check=pdf_check(file,r)
        if any(v.get(k)!=check[k] for k in ('pages','title_match','doi_seen')):raise ValueError('PDF 文件核验结果不一致')
    else:raise ValueError('未知全文格式')
    return x,file,True

def has_verified_primary(f,r):
    for a in f.glob('*.audit.json'):
        try:x,_,valid=audit_file(f,r,a)
        except (ValueError,OSError,TypeError,KeyError):continue
        if valid and x.get('role')=='primary':return True
    return False

def status(p):
    d=root(p); q=queue_checked(p); rows=[]
    for r in q['reports']:
        f=report_folder(p,r['report_id']); verified=[]; candidates=[]
        for a in f.glob('*.audit.json'):
            try:x,file,valid=audit_file(f,r,a)
            except (ValueError,OSError,TypeError,KeyError):continue
            if x.get('role')=='primary': (verified if valid else candidates).append(file.name)
        rows.append({'report_id':r['report_id'],'record_key':r['record_key'],'title':r['title'],'status':'RETRIEVED_VERIFIED' if verified else 'REVIEW_REQUIRED' if candidates else 'NOT_RETRIEVED','verified':verified,'candidates':candidates})
    counts={s:sum(r['status']==s for r in rows) for s in ('RETRIEVED_VERIFIED','REVIEW_REQUIRED','NOT_RETRIEVED')}; data={'reports_sought':len(rows),'counts':counts,'reports_not_retrieved_provisional':counts['NOT_RETRIEVED']+counts['REVIEW_REQUIRED'],'reports':rows,'note':'PRISMA 正式计数须由研究者确认；未获取不等于排除。'}; dump(d/'status.json',data); return data

def open_institution(p,rid,provider):
    from playwright.sync_api import sync_playwright
    from .browser import context
    from .access import tty,home
    r,_=get(p,rid); cfg=get_provider(provider); tty()
    staging=home()/'downloads'/rid; staging.mkdir(parents=True,exist_ok=True,mode=0o700)
    if os.name!='nt': staging.chmod(0o700)
    saved=[]; pending=[]
    with manual_profile(provider),sync_playwright() as pw:
        c=context(pw,False,bind=True)
        try:
            def watch(pg): pg.on('download',lambda d: pending.append(d))
            c.on('page',watch)
            for pg in c.pages: watch(pg)
            pg=c.pages[0] if c.pages else c.new_page(); pg.goto(cfg['entry'],wait_until='domcontentloaded',timeout=60000)
            print('目标题名:',r['title'],' DOI:',r['doi'],' PMID:',r['pmid']); input('请人工查找并点击授权下载，下载完毕后按回车；仅保存本次人工触发的 PDF。')
            if c.pages: c.pages[-1].wait_for_timeout(300)
            for d in pending:
                if Path(d.suggested_filename).suffix.lower()!='.pdf': continue
                import uuid
                target=staging/(uuid.uuid4().hex+'.pdf')
                d.save_as(target)
                if target.stat().st_size>MAX: target.unlink(); continue
                saved.append(str(target))
        finally: c.close()
    return {'report_id':rid,'provider':provider,'status':'MANUAL_ROUTE_OPENED','staged_pdfs':saved,'next':'用 fulltext import-pdf 核验并归档；如浏览器直接展示 PDF 而非触发下载，可自行保存到本地后导入。'}

def acquire_pdf(p,rid,index):
    """Arbitrary publisher hosts need an address-pinned transport before automation."""
    r,f=get(p,rid);cs=read_snapshot(f/'discovery.json')['candidates']
    if type(index) is not int or not 0<=index<len(cs):raise ValueError('候选编号越界')
    raise ValueError('直接 OA PDF 下载暂转人工：请通过合法链接下载，再 fulltext import-pdf；不自动访问未固定地址的第三方主机')

def batch(p,xml=False,retry=False):
    """Sequential OA discovery/optional official XML retrieval for selected reports only."""
    q=queue_checked(p); results=[]
    for r in q['reports']:
        rid=r['report_id']; _,f=get(p,rid); item={'report_id':rid}
        try:
            if not retry and (f/'discovery.json').exists(): d=read(f/'discovery.json'); item['discovery']='CACHED'
            else: d=discover(p,rid); item['discovery']='DONE'
            item['candidates']=len(d['candidates']); item['errors']=len(d['errors'])
            if xml:
                valid=has_verified_primary(f,r)
                if valid: item['retrieval']='CACHED_VERIFIED'
                elif any(x['kind']=='xml' for x in d['candidates']): acquire_xml(p,rid); item['retrieval']='XML_RETRIEVED'
                else: item['retrieval']='MANUAL_ROUTE_REQUIRED'
            results.append(item); dump(root(p)/'batch_checkpoint.json',results)
            if any(x['error']=='PermissionError' for x in d['errors']): break  # never repeat on blocked provider
        except Exception as e:
            item['error']=type(e).__name__; results.append(item); dump(root(p)/'batch_checkpoint.json',results)
            if isinstance(e,PermissionError): break
    return {'processed':len(results),'selected':len(q['reports']),'results':results,'status':status(p)['counts']}

def route_plan(p,rid):
    from .access import config
    r,f=get(p,rid); d=read(f/'discovery.json') if (f/'discovery.json').exists() else {'candidates':[]}
    manual=[{'provider':k,'entry':v['entry'],'authorization':'UNVERIFIED','mode':'human'} for k,v in config().items()]
    plan={'report_id':rid,'title':r['title'],'doi':r['doi'],'oa_candidates':d['candidates'],'institutional_routes':manual,'next':'优先核验已发现 OA；无全文则由本人选择已授权机构、文献传递或联系作者。','author_request':f'Dear Corresponding Author,\nI am conducting a systematic review and would be grateful if you could share a copy of your article, “{r["title"]}”'+(f' (DOI: {r["doi"]})' if r['doi'] else '')+'. It would be used for academic research, subject to any applicable restrictions. Thank you for your time.'}; dump(f/'route_plan.json',plan); return plan
