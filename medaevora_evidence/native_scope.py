"""R1 A07–A09: conservative identity and collection guards (not source authentication)."""
import re

CENTRAL_LABELS=frozenset({'central','trials','central trials','central trials only','cochrane central register of controlled trials','cochrane central register of controlled trials (central)'})

def central_scope(value):
    if not isinstance(value,str) or ' '.join(value.split()).casefold() not in CENTRAL_LABELS:
        raise ValueError('须核验 CENTRAL/Trials 独立结果范围，不接受整个 Cochrane Library 或 Reviews')
    return 'CENTRAL'

def central_identity(row):
    rid=row.get('id')
    if not isinstance(rid,str) or not re.fullmatch(r'CN-[0-9]+',rid):
        raise ValueError('CENTRAL 缺少原生 CN 编号；CD、PMID、注册号不能代替')
    d=row.get('doi','')
    if d.startswith('10.1002/central/'):
        if d!='10.1002/central/'+rid.lower():raise ValueError('CENTRAL 记录 DOI 与 CN 编号冲突')
        row['doi']='' # CENTRAL locator is not the original publication DOI; raw evidence remains.
    return row

def validate_central(rows):
    for row in rows:
        if central_identity(dict(row))!=row:raise ValueError('CENTRAL 定位 DOI 不得当作原文 DOI')

def wos_uid(value):
    if not isinstance(value,str) or not re.fullmatch(r'WOS:[A-Za-z0-9]+',value):raise ValueError('非 Core Collection WOS UID')
    return value

def scopus_identity(x,scalar):
    eid=scalar(x.get('eid'))
    identifier=scalar(x.get('dc:identifier'))
    if not isinstance(eid,str) or not re.fullmatch(r'2-s2\.0-[0-9]+',eid):raise ValueError('缺少原生 Scopus document EID')
    if identifier and (not isinstance(identifier,str) or identifier!='SCOPUS_ID:'+eid.removeprefix('2-s2.0-')):
        raise ValueError('Scopus EID 与 dc:identifier 冲突或命名空间错误')
    return eid


def export_identity(db,row):
    """Apply same identity requirements on native export channels, not generic fixture rows."""
    if db=='cochrane':validate_central([row])
    elif db=='wos':wos_uid(row.get('id'))
    elif db=='scopus':scopus_identity({'eid':row.get('id')},lambda x:x or '')
    elif db in CHINESE_DBS:chinese_identity(db,row)


def native_collection(db,value):
    if db=='cochrane':return central_scope(value)
    if db in CHINESE_DBS:return chinese_collection(db,value)
    label=' '.join(value.split()).casefold() if isinstance(value,str) else ''
    allowed={'wos':({'wos','web of science core collection','core collection'},'WOS'),
             'scopus':({'scopus','scopus documents','documents'},'SCOPUS_DOCUMENTS')}
    labels,result=allowed[db]
    if label not in labels:raise ValueError('须核验原生文献库范围，不接受综合库或作者检索')
    return result

# Conservative, explicitly approved resource boundaries. These are local canonical
# labels, not claims about the vendor's current UI or exhaustive product coverage.
CHINESE_COLLECTIONS={
 'cnki':{'CNKI_JOURNALS':('学术期刊','中国学术期刊','中国学术期刊（网络版）','期刊'), 'CNKI_THESES':('学位论文','博硕士学位论文'), 'CNKI_CONFERENCES':('会议论文',)},
 'wanfang':{'WANFANG_JOURNALS':('学术期刊','期刊'), 'WANFANG_THESES':('学位论文',), 'WANFANG_CONFERENCES':('会议论文',)},
 'vip':{'VIP_JOURNALS':('中文期刊','中文期刊服务平台','期刊')},
 'sinomed':{'SINOMED_CBM':('中国生物医学文献数据库','CBM')},
 'yiigle':{'YIIGLE_ARTICLES':('文献','中华医学期刊全文数据库')},
}
CHINESE_DBS=frozenset(CHINESE_COLLECTIONS)
SCOPE_DBS=CHINESE_DBS|{'cochrane','wos','scopus'}
SETTING_KEYS=('field','match','expansion','filters')

def chinese_collection(db,value):
    label=' '.join(value.split()).casefold() if isinstance(value,str) else ''
    for canonical,aliases in CHINESE_COLLECTIONS[db].items():
        if label in {canonical.casefold(),*(s.casefold() for s in aliases)}:return canonical
    raise ValueError('中文库范围未明确或尚未支持；禁止综合搜索、其他产品或未经审查的子库')

def settings(value):
    if not isinstance(value,dict) or set(value)!=set(SETTING_KEYS):raise ValueError('须明确检索字段、匹配模式、扩展选项和全部限制条件')
    if any(not isinstance(v,str) or not v.strip() or v!=v.strip() or len(v)>4000 or v.casefold() in ('unknown','tbd','n/a','待填写','未知','待确认') or any(ord(c)<32 for c in v) for v in value.values()):raise ValueError('检索设置必须为明确文本；禁止未知或待确认')
    return value

def chinese_contract(db,strategy,collection,observed):
    intended=chinese_collection(db,strategy.get('collection'))
    if chinese_collection(db,collection)!=intended or settings(observed)!=settings(strategy.get('search_settings')):raise ValueError('中文库实际范围或检索设置与批准方案不一致')
    return intended

def chinese_identity(db,row):
    rid=row.get('id');pmid=row.get('pmid');doi=row.get('doi')
    if not isinstance(rid,str) or not rid.strip() or any(c.isspace() for c in rid) or rid.casefold() in ('unknown','none','null','nan','n/a','未提供','未知','待填写'):
        raise ValueError('缺少明确的原生文献 ID；不得用行号或哈希补造')
    if rid==pmid or (doi and rid.casefold()==doi.casefold()) or re.match(r'(?i)^(?:https?://|doi:|10\.[0-9]+/|pmid[:\-]|WOS:|MEDLINE:|SCOPUS_ID:|EMBASE:|2-s2\.0-|CN-[0-9]|CD[0-9]|NCT[0-9])',rid):
        raise ValueError('关联标识或外库 ID 不可作为中文库原生 ID')
    # Vendor-specific ID formats have not yet been calibrated. No fabricated regex.
    return rid
