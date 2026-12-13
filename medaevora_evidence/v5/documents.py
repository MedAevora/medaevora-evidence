"""Local document inspection with page/section evidence. No OCR/cloud upload by default."""
from pathlib import Path
import re
from defusedxml import ElementTree as ET
from ..core import sha,read,dump,now
from ..fulltext import get,MAX,audit_file

def inspect_document(p,rid,audit_name):
    r,f=get(p,rid)
    if not re.fullmatch(r'[A-Za-z0-9_-]+\.audit\.json',audit_name):raise ValueError('仅允许指定已归档文件审计名')
    af=f/audit_name;a,target,valid=audit_file(f,r,af)
    if not valid:raise ValueError('先核验全文身份、版本和授权')
    blocks=[];tables=[];supp=[];flags=[]
    if target.suffix.lower()=='.pdf':
        from pypdf import PdfReader
        pdf=PdfReader(str(target),strict=False)
        if pdf.is_encrypted or len(pdf.pages)>1000:raise ValueError('PDF 加密或超过页数预算')
        for i,page in enumerate(pdf.pages,1):
            # Bound extracted text; do not silently present a truncated document as complete.
            text=page.extract_text() or ''
            if len(text)>200000:raise ValueError('单页文本超出安全处理预算')
            blocks.append({'locator':f'page:{i}','text':text,'characters':len(text.strip())})
        if any(x['characters']<30 for x in blocks):flags.append('POSSIBLE_SCAN_OR_IMAGE_ONLY_PAGES')
        flags.append('PDF_LAYOUT_TABLE_AND_OCR_REVIEW_REQUIRED')
    elif target.suffix.lower()=='.xml':
        root=ET.parse(target).getroot()
        body=root.find('./body')
        if body is None:raise ValueError('XML 缺少正文')
        # Retain paragraph locators; tables separately, avoid duplicating nested sections.
        def walk(node,section='body'):
            for i,ch in enumerate(node,1):
                loc=f'{section}/{ch.tag}[{i}]'
                if ch.tag=='p':blocks.append({'locator':loc,'text':' '.join(ch.itertext())})
                elif ch.tag=='table-wrap':
                    grid=[]
                    for tr in ch.findall('.//tr'):
                        grid.append([{'text':' '.join(cell.itertext()),'rowspan':cell.get('rowspan','1'),'colspan':cell.get('colspan','1'),'tag':cell.tag} for cell in tr if cell.tag in ('td','th')])
                    tables.append({'locator':loc,'id':ch.get('id'),'label':ch.findtext('label'),'caption':' '.join(ch.find('caption').itertext()) if ch.find('caption') is not None else '', 'rows':grid,'status':'REVIEW_REQUIRED'})
                elif ch.tag=='supplementary-material':supp.append({'locator':loc,'id':ch.get('id'),'href':ch.get('{http://www.w3.org/1999/xlink}href'),'text':' '.join(ch.itertext())[:2000]})
                else:walk(ch,loc)
        walk(body);flags.append('JATS_STRUCTURE_REVIEW_REQUIRED')
    else:raise ValueError('当前仅 PDF/JATS XML；CAJ 或扫描文献人工处理')
    x={'report_id':rid,'role':a.get('role'),'version':a.get('version'),'source_sha256':sha(target),'audit_sha256':sha(af),'at':now(),'blocks':blocks,'tables':tables,'supplements':supp,'flags':flags,'note':'仅本地结构化草稿，不能自动当作临床效应值；表格脚注、跨栏与扫描页需人工核对。'}
    output=Path(p)/'v5'/'documents'/rid/(sha(target)+'.json');dump(output,x);return {'report_id':rid,'output':str(output.relative_to(p)),'blocks':len(blocks),'tables':len(tables),'flags':flags,'status':'REVIEW_REQUIRED'}
