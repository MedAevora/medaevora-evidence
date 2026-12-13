"""Conservative OA landing-page resolver. No scripts, browser sessions or cross-origin access."""
from html.parser import HTMLParser
from urllib.parse import urljoin
import time
from . import oa_transport as T, fulltext as F, core

MAX_HTML=2*1024*1024
class Metadata(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.values={};self.ignored=0
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style','template','noscript'):self.ignored+=1
        if self.ignored or tag not in ('meta','link'):return
        a=dict(attrs)
        if tag=='link':
            if 'alternate' in (a.get('rel') or '').lower().split() and (a.get('type') or '').lower().strip()=='application/pdf' and (a.get('href') or '').strip():self.values.setdefault('alternate_pdf_url',set()).add(a['href'].strip())
            return
        name=(a.get('name') or '').lower();value=a.get('content')
        if name in ('citation_title','citation_doi','citation_pdf_url') and isinstance(value,str) and value.strip():self.values.setdefault(name,set()).add(value.strip())
    def handle_endtag(self,tag):
        if tag in ('script','style','template','noscript'):self.ignored=max(0,self.ignored-1)

def extract_pdf(html,base,report):
    """Only explicit citation metadata, exact title and DOI, unique same-origin URL."""
    m=Metadata();m.feed(html);m.close();v=m.values
    if any(len(v.get(k,()))!=1 for k in ('citation_title','citation_doi')):raise ValueError('missing or conflicting citation metadata')
    title,doi=(next(iter(v[k])) for k in ('citation_title','citation_doi'))
    urls={urljoin(base,url) for k in ('citation_pdf_url','alternate_pdf_url') for url in v.get(k,())}
    if len(urls)!=1:raise ValueError('missing or conflicting PDF metadata')
    url=next(iter(urls))
    if not report.get('doi') or F.safe_doi(doi)!=report['doi'] or F.identity_title(title)!=F.identity_title(report['title']):raise ValueError('landing identity mismatch')
    target=urljoin(base,url)
    if T.target(target)[0]!=T.target(base)[0]:raise ValueError('cross-origin PDF requires manual review')
    return target

def eligible(c):
    return isinstance(c,dict) and c.get('kind')=='landing' and T.eligible({**c,'kind':'pdf'})

def fetch_html(url,connection=T.PinnedHTTPS):
    first,_=T.target(url);seen=set();deadline=time.monotonic()+60
    for _ in range(4):
        host,path=T.target(url)
        if host!=first or url in seen:raise ValueError('cross-origin or repeated landing redirect')
        seen.add(url);conn=connection(host)
        try:
            conn.request('GET',path,headers={'Accept':'text/html,application/xhtml+xml','User-Agent':'MetaSearchStudio/RC7 OA pilot','Accept-Encoding':'identity','Connection':'close'})
            with conn.getresponse() as r:
                if r.status in (401,403,429):raise PermissionError('landing access or quota blocked')
                if r.status in (301,302,303,307,308):
                    loc=r.getheader('Location')
                    if not loc:raise ValueError('missing redirect')
                    url=urljoin(url,loc);continue
                if r.status!=200 or (r.getheader('Content-Type') or '').split(';')[0].strip().lower() not in ('text/html','application/xhtml+xml') or (r.getheader('Content-Encoding') or 'identity').lower()!='identity':raise ValueError('unsupported landing response')
                data=bytearray()
                while True:
                    if time.monotonic()>deadline:raise TimeoutError('landing deadline')
                    chunk=r.read(65536)
                    if not chunk:break
                    data.extend(chunk)
                    if len(data)>MAX_HTML:raise ValueError('landing response too large')
                return bytes(data),url
        finally:conn.close()
    raise ValueError('landing redirect limit')

def resolve(c,r):
    if not eligible(c):raise ValueError('unlicensed or unknown landing candidate')
    raw,final=fetch_html(c['url'])
    url=extract_pdf(raw.decode('utf-8-sig'),final,r)
    return url,raw,final
