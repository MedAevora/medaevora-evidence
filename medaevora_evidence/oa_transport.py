"""Restricted OA PDF pilot. No ambient cookies/proxies, no arbitrary resolver plug-ins.
Only freshly discovered direct CC-labelled PDF candidates, explicit local approval.
HTTP is address-pinned and TLS checks the original hostname. Manual identity review remains mandatory.
"""
import hashlib, http.client, ipaddress, os, socket, ssl, tempfile, time
from urllib.parse import urlsplit, urljoin
from pathlib import Path
from . import fulltext as F, core, access


def target(url):
    access.origin(url)
    u=urlsplit(url)
    if u.query or u.fragment or len(url)>4096 or not url.isascii() or '%' in u.netloc or u.hostname.endswith('.'):
        raise ValueError('仅支持无令牌的 ASCII HTTPS 地址')
    host=u.hostname
    try:ipaddress.ip_address(host)
    except ValueError:pass
    else:raise ValueError('不接受 IP 字面地址')
    if '.' not in host or any(not part or not part.isascii() or not all(c.isalnum() or c=='-' for c in part) for part in host.split('.')):raise ValueError('主机名异常')
    return host,u.path or '/'


def public_addresses(host):
    infos=socket.getaddrinfo(host,443,type=socket.SOCK_STREAM,proto=socket.IPPROTO_TCP)
    addresses=[]
    for family,_,_,_,sockaddr in infos:
        ip=ipaddress.ip_address(sockaddr[0]); mapped=getattr(ip,'ipv4_mapped',None)
        if family not in (socket.AF_INET,socket.AF_INET6) or mapped is not None or getattr(ip,'sixtofour',None) is not None or getattr(ip,'teredo',None) is not None or (ip.version==6 and ip in ipaddress.ip_network('64:ff9b::/96')) or not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local or ip.is_unspecified or getattr(ip,'scope_id',None):
            raise ValueError('DNS 包含非公共地址；停止')
        addresses.append((family,sockaddr))
    if not addresses:raise ValueError('无可用公共地址')
    return list(dict.fromkeys(addresses))

class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self,host):
        super().__init__(host,443,timeout=20,context=ssl.create_default_context())
        self.addresses=public_addresses(host)
    def connect(self):
        family,addr=self.addresses[0]
        sock=socket.socket(family,socket.SOCK_STREAM);sock.settimeout(self.timeout)
        try:
            sock.connect(addr)
            self.sock=self._context.wrap_socket(sock,server_hostname=self.host)
        except BaseException:sock.close();raise


def fetch_pdf(url,path,connection=PinnedHTTPS):
    """At most three same-origin redirects. Bounded streaming to a new temp file."""
    first,_=target(url);seen=set();deadline=time.monotonic()+120
    for _ in range(4):
        host,request_path=target(url)
        if host!=first or url in seen:raise ValueError('跨域或循环跳转，需人工处理')
        seen.add(url); conn=connection(host)
        try:
            conn.request('GET',request_path,headers={'Accept':'application/pdf,application/octet-stream','User-Agent':'MetaSearchStudio/RC6 OA pilot','Accept-Encoding':'identity','Connection':'close'})
            with conn.getresponse() as response:
                if response.status in (401,403,429):raise PermissionError('访问或配额限制；停止')
                if response.status in (301,302,303,307,308):
                    loc=response.getheader('Location')
                    if not loc:raise ValueError('缺少重定向地址')
                    url=urljoin(url,loc);continue
                if response.status!=200:raise ValueError('PDF_HTTP_'+str(response.status))
                ctype=(response.getheader('Content-Type') or '').split(';')[0].strip().lower()
                if ctype not in ('application/pdf','application/octet-stream') or (response.getheader('Content-Encoding') or 'identity').lower()!='identity':raise ValueError('不是受支持 PDF 响应')
                size=response.getheader('Content-Length')
                if size is not None and (not size.isascii() or not size.isdigit() or not 5<=int(size)<=F.MAX):raise ValueError('PDF 大小异常')
                n=0;digest=hashlib.sha256()
                with Path(path).open('xb') as out:
                    while True:
                        if time.monotonic()>deadline:raise TimeoutError('PDF 下载总时限')
                        chunk=response.read(65536)
                        if not chunk:break
                        n+=len(chunk)
                        if n>F.MAX:raise ValueError('PDF 超过大小上限')
                        digest.update(chunk);out.write(chunk)
                    if n<5 or (size is not None and int(size)!=n):raise ValueError('PDF 长度不一致')
                with Path(path).open('rb') as f:
                    if f.read(5)!=b'%PDF-':raise ValueError('不是 PDF 文件')
                return {'url':url,'bytes':n,'sha256':digest.hexdigest(),'redirects':len(seen)-1}
        finally:conn.close()
    raise ValueError('PDF 重定向次数超限')


def eligible(c):
    if not isinstance(c,dict) or c.get('source') not in ('Unpaywall','OpenAlex') or c.get('kind')!='pdf' or str(c.get('license','')).lower() not in F.LICENSES:return False
    try:target(c.get('url'))
    except (ValueError,TypeError,AttributeError):return False
    return True


def retrieve_one(p,rid):
    r,f=F.get(p,rid)
    if F.has_verified_primary(f,r):return {'report_id':rid,'state':'CACHED_VERIFIED'}
    for af in f.glob('*.audit.json'):
        try:
            a,_,valid=F.audit_file(f,r,af)
            if not valid and a.get('verification',{}).get('auto_candidate') is True:return {'report_id':rid,'state':'CACHED_REVIEW_REQUIRED','file':a['file']}
        except (ValueError,OSError,TypeError,KeyError):continue
    # Do not trust a user-edited discovery.json. Discover again under the current queue.
    d=F.discover(p,rid)
    if any(e.get('error')=='PermissionError' for e in d['errors']):raise PermissionError('解析器访问或配额受限')
    from . import oa_landing as L
    choices=sorted((c for c in d['candidates'] if eligible(c) or L.eligible(c)),key=lambda c:(c['kind']!='pdf', {'publishedVersion':0,'published':0,'acceptedVersion':1,'accepted':1,'submittedVersion':2,'preprint':2}.get(c.get('version'),3)))
    attempts=[]
    for c in choices[:3]:
        try:
            with tempfile.TemporaryDirectory(dir=f) as tmp:
                file=Path(tmp)/'candidate.pdf';time.sleep(1);landing=None;raw_html=None;pdf_url=c['url']
                if c['kind']=='landing':
                    pdf_url,raw_html,landing=L.resolve(c,r);time.sleep(1)
                wire=fetch_pdf(pdf_url,file);check=F.pdf_check(file,r)
                if not check['title_match'] or (r['doi'] and not check['doi_seen']):raise ValueError('首两页身份匹配不足')
                if F.get(p,rid)[0]!=r:raise ValueError('全文队列变化')
                h=core.sha(file)
                if h!=wire['sha256']:raise ValueError('下载字节变化')
                dest=f/('primary_'+h[:16]+'.pdf')
                if dest.is_symlink() or (dest.exists() and core.sha(dest)!=h):raise ValueError('目标全文冲突')
                if not dest.exists():os.replace(file,dest)
                check.update(auto_candidate=True,identity_verified=False,transport='PINNED_PUBLIC_HTTPS',candidate_source=c['source'],provider_license_claim=c['license'],discovery_sha256=core.sha(f/'discovery.json'))
                receipt=f/('primary_'+h[:16]+'.download.json')
                if receipt.is_symlink() or receipt.exists():raise ValueError('下载收据已存在')
                landing_evidence=None
                if raw_html is not None:
                    html_name='primary_'+h[:16]+'.landing.txt';html_path=f/html_name
                    if html_path.is_symlink() or html_path.exists():raise ValueError('landing receipt conflict')
                    # HTML is evidence only; never execute or render it.
                    html_path.write_bytes(raw_html);landing_evidence={'file':html_name,'sha256':core.sha(html_path),'landing_url':landing,'resolved_pdf_url':pdf_url}
                core.dump(receipt,{'landing_evidence':landing_evidence,'report_identity':r,'discovery_snapshot':d,'candidate':c,'transport':wire,'at':core.now(),'identity_verified':False})
                a=F.store(f,r,dest,c['source'],'primary','Provider-reported '+c['license']+'; manual license/version review required',check,wire['url'],c['version'])
                return {'report_id':rid,'state':'REVIEW_REQUIRED','file':a['file'],'sha256':h,'attempts':attempts,'transport':wire}
        except PermissionError:raise
        except (TimeoutError,OSError) as exc:raise RuntimeError('NETWORK_STOP_'+type(exc).__name__) from None
        except Exception as exc:attempts.append({'source':c['source'],'error_type':type(exc).__name__})
    return {'report_id':rid,'state':'MANUAL_ROUTE_REQUIRED','eligible_candidates':len(choices),'attempts':attempts}


def retrieve(p,limit=10,report_id=None,retry=False):
    if type(limit) is not int or not 1<=limit<=50:raise ValueError('每批 1–50 篇')
    q=F.queue_checked(p); reports=q['reports']
    if report_id is not None:
        reports=[r for r in reports if r['report_id']==report_id]
        if not reports:raise ValueError('未知报告 ID')
    # Only pending items consume the limit; cached verified/candidate reports remain in status.
    pending=[]; attempted=set()
    if not retry and report_id is None:
        for path in F.root(p).glob('oa-pdf-batch-*.json'):
            if path.is_symlink():raise ValueError('批次检查点路径异常')
            old=core.read(path)
            if not isinstance(old,dict) or old.get('queue_sha256')!=core.sha(F.root(p)/'queue.json'):continue
            attempted.update(row['report_id'] for row in old['results'] if row['state']=='MANUAL_ROUTE_REQUIRED')
    for r in reports:
        if r['report_id'] in attempted:continue
        _,f=F.get(p,r['report_id'])
        if F.has_verified_primary(f,r):continue
        if any(_cached(f,r,af) for af in f.glob('*.audit.json')):continue
        pending.append(r)
    if not pending:return {'state':'NO_PENDING_REPORTS','results':[],'status':F.status(p)['counts']}
    access.approve(f'确认串行查询并尝试下载最多 {min(limit,len(pending))} 篇已选择论文的公开 CC PDF（含同域静态落地页解析）；不得绕过付费墙；候选必须人工核验')
    queue_hash=core.sha(F.root(p)/'queue.json')
    if F.queue_checked(p)!=q:raise ValueError('确认期间全文队列变化')
    results=[]; batchfile=F.root(p)/('oa-pdf-batch-'+__import__('uuid').uuid4().hex+'.json')
    for r in pending[:limit]:
        if core.sha(F.root(p)/'queue.json')!=queue_hash or F.queue_checked(p)!=q:raise ValueError('批处理期间全文队列变化')
        try:results.append(retrieve_one(p,r['report_id']))
        except (PermissionError,RuntimeError) as exc:
            results.append({'report_id':r['report_id'],'state':'STOPPED','error_type':type(exc).__name__});core.dump(batchfile,{'queue_sha256':queue_hash,'results':results});break
        core.dump(batchfile,{'queue_sha256':queue_hash,'results':results})
    return {'state':'PILOT_CANDIDATES_ONLY','processed':len(results),'pending_before':len(pending),'results':results,'checkpoint':str(batchfile),'status':F.status(p)['counts'],'production_ready':False}


def _cached(f,r,af):
    try:
        a,_,valid=F.audit_file(f,r,af);return not valid and a.get('verification',{}).get('auto_candidate') is True
    except (ValueError,OSError,TypeError,KeyError):return False
