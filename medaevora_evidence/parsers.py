"""Strict, bounded native citation parsing. No inference of source from title."""
import csv, re, json, zipfile
from pathlib import Path
from io import StringIO
from defusedxml import ElementTree as ET
from .core import record, flat, doi
from .catalog import DB
from .native_scope import CHINESE_DBS,CHINESE_COLLECTIONS,chinese_collection

MAX_BYTES=128*1024**2
MAX_XLSX_EXPANDED=256*1024**2
MAX_ROWS=200_000
MAX_COLS=512


def source_check(value, db, strict=False, collection=None):
    if value is None or value=='': return
    if not isinstance(value,str): raise ValueError('来源字段必须为文本')
    key=value.strip().casefold()
    names={k.casefold():k for k in DB}
    names.update({v[0].casefold():k for k,v in DB.items()})
    names.update({'中国知网':'cnki','万方':'wanfang','维普':'vip','web of science':'wos','central':'cochrane','cochrane central register of controlled trials':'cochrane','cochrane central register of controlled trials (central)':'cochrane','medline':'pubmed','中华医学期刊':'yiigle'})
    for source,collections in CHINESE_COLLECTIONS.items():
        for canonical,labels in collections.items():
            names[canonical.casefold()]=source
            # Only unambiguous labels; generic ‘期刊’ cannot prove provenance.
            for label in labels:
                if label not in ('期刊','学术期刊','学位论文','会议论文','文献'):names[label.casefold()]=source
    names.update({'cbm':'sinomed','中国生物医学文献数据库':'sinomed','万方数据知识服务平台':'wanfang','维普期刊':'vip','中国知网':'cnki'})
    if key in ('西文生物医学文献数据库','wbm','中国生物医学引文数据库','cbmci','北京协和医学院博硕学位论文库'):raise ValueError('非目标 CBM 来源；不得标为中文 SinoMed 题录')
    if db=='cochrane' and key in ('cochrane reviews','cochrane database of systematic reviews','cochrane protocols','cochrane clinical answers','cdsr'):raise ValueError('非 CENTRAL 题录来源')
    if key in names and names[key]!=db: raise ValueError('题录声明的数据库与导入数据库不一致')
    if strict and key not in names: raise ValueError('无法识别显式 database 字段')
    if collection and db in CHINESE_DBS:
        try: actual=chinese_collection(db,value)
        except ValueError: actual=None
        if actual and actual!=collection:raise ValueError('题录声明的子库与批准范围冲突')


def bounded(path):
    with Path(path).open('rb') as f: b=f.read(MAX_BYTES+1)
    if not b or len(b)>MAX_BYTES: raise ValueError('题录文件为空或超过128 MiB；请分批导出')
    return b


def decode(path):
    b=bounded(path)
    if b.startswith((b'\xff\xfe\x00\x00',b'\x00\x00\xfe\xff')): encs=['utf-32']
    elif b.startswith((b'\xff\xfe',b'\xfe\xff')): encs=['utf-16']
    elif b.startswith(b'\xef\xbb\xbf'): encs=['utf-8-sig']
    else: encs=['utf-8','gb18030']
    for enc in encs:
        try: t=b.decode(enc)
        except UnicodeError: continue
        if '\x00' in t or '\ufffd' in t: raise ValueError('题录含NUL或替换字符；请重新导出 UTF-8 或带BOM的UTF-16')
        return t
    raise ValueError('无法判断题录编码')


def xmltext(e,path):
    x=e.find(path); return ''.join(x.itertext()) if x is not None else ''


def unique(values,label,normalize=flat):
    vals=[v for v in values if v is not None and flat(v)]
    if len({normalize(v) for v in vals})>1: raise ValueError('题录字段冲突：'+label)
    return vals[0] if vals else ''


def pubmed_xml(data,tolerate_incomplete=False):
    if not isinstance(data,(bytes,str)) or len(data)>MAX_BYTES: raise ValueError('XML 超限或类型错误')
    root=ET.fromstring(data,forbid_entities=True,forbid_external=True); out=[]
    if root.tag!='PubmedArticleSet': raise ValueError('非 PubmedArticleSet XML 响应')
    for x in root:
        if x.tag not in ('PubmedArticle','PubmedBookArticle'): raise ValueError('PubMed XML 含未知或错误记录节点')
        med=x.find('MedlineCitation') if x.tag=='PubmedArticle' else x.find('BookDocument')
        if med is None:
            if tolerate_incomplete: continue
            raise ValueError('Unexpected PubMed XML')
        art=med.find('Article') if x.tag=='PubmedArticle' else med
        if art is None:
            if tolerate_incomplete: continue
            raise ValueError('Missing Article')
        pid=unique([''.join(i.itertext()) for i in med.findall('PMID')],'PMID')
        if not re.fullmatch(r'[1-9][0-9]*',pid):
            if tolerate_incomplete: continue
            raise ValueError('PubMed XML 缺失或非法 PMID')
        # Only article-level identifier lists, not cited-reference identifiers.
        nodes=x.findall('PubmedData/ArticleIdList/ArticleId')+x.findall('PubmedBookData/ArticleIdList/ArticleId')+med.findall('ArticleIdList/ArticleId')
        pmid=unique([pid]+[i.text for i in nodes if i.get('IdType')=='pubmed'],'PMID')
        ds=unique([i.text for i in nodes if i.get('IdType')=='doi']+[i.text for i in art.findall('ELocationID') if i.get('EIdType')=='doi' and i.get('ValidYN','Y')=='Y'],'DOI',doi)
        authors=[]
        for au in art.findall('AuthorList/Author'):
            name=xmltext(au,'CollectiveName') or ' '.join(filter(None,[xmltext(au,'LastName'),xmltext(au,'ForeName') or xmltext(au,'Initials'),xmltext(au,'Suffix')]))
            if name: authors.append(name)
        year=xmltext(art,'Journal/JournalIssue/PubDate/Year') or xmltext(art,'ArticleDate/Year') or xmltext(art,'Journal/JournalIssue/PubDate/MedlineDate') or xmltext(art,'Book/PubDate/Year')
        abstract=' '.join((t.get('Label')+': ' if t.get('Label') else '')+''.join(t.itertext()) for t in art.findall('Abstract/AbstractText'))
        title=xmltext(art,'ArticleTitle') or xmltext(art,'VernacularTitle') or xmltext(art,'Book/BookTitle') or xmltext(art,'CollectionTitle')
        if tolerate_incomplete and not flat(title):
            continue
        out.append(record('pubmed',id=pid,pmid=pmid,title=title,authors='; '.join(authors),year=year,journal=xmltext(art,'Journal/Title') or xmltext(art,'Book/BookTitle'),doi=ds,abstract=abstract,volume=xmltext(art,'Journal/JournalIssue/Volume'),issue=xmltext(art,'Journal/JournalIssue/Issue'),pages=xmltext(art,'Pagination/MedlinePgn'),url=f'https://pubmed.ncbi.nlm.nih.gov/{pid}/',type='; '.join(t.text or '' for t in art.findall('PublicationTypeList/PublicationType'))))
        if len(out)>MAX_ROWS: raise ValueError('题录超过批次上限')
    return out


def tagged(text,db,mode,collection=None):
    if mode not in ('ris','nbib'): raise ValueError('未知标记格式')
    if mode=='nbib' and db!='pubmed': raise ValueError('NBIB 仅支持 PubMed 原生导入；其他来源需另行核验')
    out=[]; d={}; last=None
    def flush():
        def get(*keys): return next((d[k][0] for k in keys if d.get(k)), '')
        for k in ('TY','PMID','AN','ID','UT','TI','T1','CT','DO','DOI'):
            unique(d.get(k,[]),k,doi if k in ('DO','DOI') else flat)
        for v in d.get('DB',[]): source_check(v,db,collection=collection)
        ds=unique(d.get('DO',[])+d.get('DOI',[])+[v.rsplit(' [doi]',1)[0] for v in d.get('AID',[])+d.get('LID',[]) if v.endswith(' [doi]')],'DOI',doi)
        pid=get('PMID'); identifier=get('AN','ID','UT','PMID') if db=='cochrane' else get('AN','PMID','ID','UT')
        if db=='cochrane' or db in CHINESE_DBS:
            identifier=unique(d.get('AN',[])+d.get('ID',[])+d.get('UT',[]),'原生 ID')
        if mode=='nbib' and not re.fullmatch(r'[1-9][0-9]*',pid): raise ValueError('NBIB 缺失或非法 PMID')
        out.append(record(db,id=identifier,pmid=pid,title=get('TI','T1','CT'),authors='; '.join(d.get('AU') or d.get('FAU') or d.get('A1') or []),year=get('PY','Y1','DP'),journal=get('JO','JF','T2','JA','JT','SO'),doi=ds,abstract=get('AB','N2'),volume=get('VL','VI'),issue=get('IS','IP'),pages=get('SP','PG')+('-'+get('EP') if get('EP') else ''),url=get('UR'),type=get('TY') or '; '.join(d.get('PT',[]))))
        if len(out)>MAX_ROWS: raise ValueError('题录超过批次上限')
    for n,line in enumerate(text.splitlines(),1):
        m=re.match(r'^([A-Z][A-Z0-9]{1,3})[ \t]*-[ \t]?(.*)$',line)
        if m:
            k,v=m.groups()
            if mode=='ris':
                if k=='TY':
                    if d or not v.strip(): raise ValueError(f'RIS 第{n}行：TY 前缺 ER 或类型为空')
                elif not d: raise ValueError(f'RIS 第{n}行：记录必须以 TY 开始')
                if k=='ER':
                    if v.strip(): raise ValueError(f'RIS 第{n}行：ER 含非空内容')
                    flush();d={};last=None;continue
            else:
                if k in ('TY','ER'): raise ValueError('NBIB 混入 RIS 标记')
                if k=='PMID' and d: flush();d={}
                if not d and k!='PMID': raise ValueError('NBIB 记录必须以 PMID 开始')
            d.setdefault(k,[]).append(v);last=k
        elif line.strip():
            if not last or not line[0].isspace(): raise ValueError(f'第{n}行：非标记内容或无缩进续行')
            d[last][-1]+=' '+line.strip()
    if d:
        if mode=='ris': raise ValueError('RIS 末条缺少 ER 结束标记')
        flush()
    if not out: raise ValueError('无可识别标记题录')
    return out

ALIASES={'id':['id','accession number','ut','ut (unique wos id)','eid','embase accession number','central id','数据库编号','入藏号','唯一标识','文献编号'],'title':['title','题名','标题','篇名','文献题名','article title'],'authors':['authors','author','作者','著者'],'year':['year','publication year','年份','出版年','年'],'journal':['journal','source title','source','期刊','来源','刊名','文献来源'],'doi':['doi'],'pmid':['pmid','pubmed id'],'abstract':['abstract','摘要'],'volume':['volume','卷'],'issue':['issue','期'],'pages':['pages','页码'],'url':['url','链接'],'type':['type','document type','文献类型']}


def headers(raw):
    if not raw or len(raw)>MAX_COLS or any(not isinstance(k,str) or not k.strip() for k in raw): raise ValueError('表头为空、非文本或列数超限')
    keys=[k.strip().casefold() for k in raw]
    if len(keys)!=len(set(keys)): raise ValueError('表头重复（忽略大小写及空格）')
    if not set(keys)&set(ALIASES['title']): raise ValueError('缺少可识别的题名列')
    return keys


def table(rows,db,collection=None):
    out=[]
    for n,row in enumerate(rows,1):
        if n>MAX_ROWS: raise ValueError('题录超过批次上限')
        if not isinstance(row,dict): raise ValueError('题录必须是对象')
        keys=headers(list(row));x=dict(zip(keys,row.values()))
        if not any(v is not None and str(v).strip() for v in x.values()): continue
        if 'database' in x: source_check(x['database'],db,strict=True,collection=collection)
        for k in ('db','数据库'): source_check(x.get(k),db,collection=collection)
        if collection and db in CHINESE_DBS:
            for k in ('collection','子库','资源类型'):
                if k in x and x[k] not in ('',None) and chinese_collection(db,x[k])!=collection:raise ValueError('显式子库字段与批准范围冲突')
        z={k:next((x[a] for a in aa if a in x and x[a] is not None and str(x[a]).strip()),'') for k,aa in ALIASES.items()}
        for k in ('id','pmid','title'):
            unique([x[a] for a in ALIASES[k] if a in x],k)
        out.append(record(db,**z))
    return out


def rows_from(it):
    h=headers(next(it,[]))
    for r in it:
        if not r or all(v is None or v=='' for v in r): continue
        if len(r)!=len(h): raise ValueError('题录列数与表头不一致')
        yield dict(zip(h,r))


def json_pairs(pairs):
    d={}
    for k,v in pairs:
        if k in d: raise ValueError('JSON 含重复键')
        d[k]=v
    return d


def reject_constant(v): raise ValueError('JSON 含非有限数值')


def parse(path,db,collection=None):
    path=Path(path); ext=path.suffix.lower()
    if ext=='.xml' and db=='pubmed': return pubmed_xml(bounded(path))
    if ext in ('.ris','.nbib','.enw','.txt'):
        t=decode(path)
        if ext=='.ris': return tagged(t,db,'ris',collection)
        if ext=='.nbib': return tagged(t,db,'nbib',collection)
        if re.match(r'^\s*TY\s*-',t): return tagged(t,db,'ris',collection)
        if re.match(r'^\s*PMID\s*-',t): return tagged(t,db,'nbib',collection)
        raise ValueError('未识别题录格式；请导出 RIS、NBIB 或带表头 CSV')
    if ext in ('.csv','.tsv'):
        return table(rows_from(iter(csv.reader(StringIO(decode(path),newline=''),delimiter='\t' if ext=='.tsv' else ',',strict=True))),db,collection)
    if ext=='.xlsx':
        from openpyxl import load_workbook
        if not 0<path.stat().st_size<=MAX_BYTES: raise ValueError('XLSX 文件超限或为空')
        with zipfile.ZipFile(path) as z:
            members=z.infolist()
            if len(members)>4096 or sum(i.file_size for i in members)>MAX_XLSX_EXPANDED: raise ValueError('XLSX 解压大小超限')
        w=load_workbook(path,read_only=True,data_only=False,keep_links=False)
        try:
            if len(w.worksheets)!=1: raise ValueError('XLSX 必须单工作表；请明确选表并另存导出')
            ws=w.active
            if (ws.max_column or 0)>MAX_COLS or (ws.max_row or 0)>MAX_ROWS+1: raise ValueError('XLSX 行列数超限')
            ws.reset_dimensions()  # Do not trust producer-declared used range.
            def values():
                width=None
                for index,row in enumerate(ws.iter_rows(),1):
                    if index>MAX_ROWS+1 or len(row)>MAX_COLS: raise ValueError('XLSX 实际行列数超限')
                    if any(c.data_type in ('f','e') for c in row): raise ValueError('XLSX 含公式或错误单元格；请导出静态文本题录')
                    r=[c.value for c in row]
                    if width is None: width=len(r)
                    if len(r)>width and any(v is not None for v in r[width:]): raise ValueError('XLSX 含表头之外的数据')
                    yield (r+[None]*width)[:width]
            return table(rows_from(iter(values())),db,collection)
        finally: w.close()
    if ext=='.json':
        x=json.loads(decode(path),object_pairs_hook=json_pairs,parse_constant=reject_constant)
        if not isinstance(x,list): raise ValueError('JSON 必须是题录对象数组')
        return table(x,db,collection)
    raise ValueError('不支持格式 '+ext)
