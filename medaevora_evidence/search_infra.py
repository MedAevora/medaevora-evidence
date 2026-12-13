"""International search pilot: offline environment inventory and immutable abstract export.
No external requests, no approval, no modification of original evidence or v5 reviews.
"""
import argparse
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from . import core, protocol
from .catalog import DB, INTERNATIONAL, CHINESE
from .r2 import pilot, scopes
from .v3.research import verified_run

STATES = ('NATIVE_TEXT_PRESENT', 'CROSS_SOURCE_TEXT_PRESENT', 'CONFLICT_REVIEW', 'UNAVAILABLE')
# Nonempty text is not a proof of absence of vendor truncation. Never infer no abstract.

def environment():
    credentials = {k: bool(os.getenv(k)) for k in ('NCBI_EMAIL','NCBI_API_KEY','ELSEVIER_API_KEY','ELSEVIER_INST_TOKEN','WOS_API_KEY','WOS_EXPANDED_API_KEY','UNPAYWALL_EMAIL','OPENALEX_API_KEY')}
    dependencies = {k: importlib.util.find_spec(k) is not None for k in ('requests','playwright','keyring','pypdf','Bio','pybliometrics','search_query','metapub')}
    needs = {'pubmed':('NCBI_EMAIL',), 'embase':('ELSEVIER_API_KEY',), 'scopus':('ELSEVIER_API_KEY',), 'wos':('WOS_API_KEY',), 'cochrane':()}
    sources = []
    for db in INTERNATIONAL:
        channel=DB[db][2]
        missing=[k for k in needs[db] if not credentials[k]]
        if db=='wos' and credentials['WOS_EXPANDED_API_KEY']:missing=[]
        sources.append({'database':db,'preferred_channel':channel,'fallback':'native export/import',
                        'state':'BROWSER_LOGIN_AND_RECIPE_UNVERIFIED' if channel=='browser' else 'ENV_CREDENTIALS_NOT_OBSERVED' if missing else 'CONFIGURATION_PRESENT_NOT_PROBED',
                        'missing_environment_names':missing,'keychain':'NOT_READ','entitlement':'UNVERIFIED',
                        'abstract_capability':'STARTER_API_NO_ABSTRACT' if db=='wos' else 'REQUIRES_NATIVE_FIELD_VALIDATION'})
    wos=next(x for x in sources if x['database']=='wos')
    wos['api_products']={'wos-starter':{'environment_key_present':credentials['WOS_API_KEY'],'abstracts':'NOT_PROVIDED'},'wos-expanded':{'environment_key_present':credentials['WOS_EXPANDED_API_KEY'],'abstracts':'FR_TEXT_PRESENCE_NOT_FULLNESS','requires_explicit_strategy_approval':True,'max_records':5000}}
    wos['abstract_capability']='STARTER_NO_ABSTRACT_OR_EXPLICIT_EXPANDED_FR_NOT_PROBED'
    sources.extend({'database':db,'state':'DEFERRED_NOT_CONFIGURED','network':'NOT_REQUESTED','adapter_retained':True} for db in CHINESE)
    return {'profile':'international','python':sys.version.split()[0],'dependencies_present':dependencies,'environment_presence_only':credentials,
            'node_present':bool(shutil.which('node')),'sources':sources,'network':'NOT_PROBED','production_ready':False,
            'note':'环境变量缺失不表示钥匙串无凭据；不会读取密钥或探测网络。中文库暂缓；国际商业库仍需核验授权。'}

def source_snapshot(project):
    """Collect only current, independently replayed local evidence, international sources only."""
    p=scopes.anchor_path(project)
    protocol.require_approved(p)
    status=pilot.check(p)
    rows=[]; evidence=[]
    for e in status['sources']:
        db=e['database']
        if db not in INTERNATIONAL: continue
        info=dict(e)
        if e['count'] is not None:
            f,a,rs=verified_run(p,db,require_native=True)
            h=core.sha(f)
            if h!=e['audit_sha256'] or len(rs)!=e['count'] or core.latest_attempt(p,db)!=f.parent:
                raise ValueError('检索证据在摘要导出期间变化')
            info.update(run=f.parent.name,records_sha256=core.sha(f.parent/'records.json'),channel=a['channel'])
            for i,r in enumerate(rs):
                rows.append({**r,'record_key':f'{db}:{f.parent.name}:{i}','source_audit_sha256':h})
            info['abstract_present']=sum(bool(r.get('abstract','').strip()) for r in rs)
            info['abstract_missing']=len(rs)-info['abstract_present']
        else:
            info.update(abstract_present=None,abstract_missing=None)
        evidence.append(info)
    return p,rows,evidence,status

def groups_for(rows):
    """Conservative grouping, never merge fuzzy matches or incompatible identifiers."""
    groups=[]; index=defaultdict(set); conflicts=[]
    for r in rows:
        keys=[]
        from .fulltext import safe_doi
        d=safe_doi(r.get('doi','')); pmid=r.get('pmid','')
        if d:keys.append(('doi',d))
        if re.fullmatch(r'[1-9][0-9]*',pmid):keys.append(('pmid',pmid))
        matches=set().union(*(index[k] for k in keys)) if keys else set()
        if len(matches)==1:
            j=next(iter(matches))
            if not all(core.safe_auto_pair(r,x) for x in groups[j]):
                conflicts.append({'left':groups[j][0]['record_key'],'right':r['record_key'],'reason':'IDENTIFIER_METADATA_CONFLICT'})
                j=len(groups);groups.append([])
        else:
            if matches:
                conflicts.extend({'left':groups[j][0]['record_key'],'right':r['record_key'],'reason':'AMBIGUOUS_IDENTITY'} for j in sorted(matches))
            j=len(groups);groups.append([])
        groups[j].append(r)
        for k in keys:index[k].add(j)
    return groups,conflicts

def abstract_bundle(rows):
    """Retain all raw abstracts; select a cross-source text only if unambiguous.
    The representative's native identity is retained. No new text is generated.
    """
    if len({r['record_key'] for r in rows})!=len(rows):raise ValueError('重复题录键')
    groups,conflicts=groups_for(rows)
    unique=[];ledger=[];mapping=[]
    for group in groups:
        rep=max(group,key=lambda r:(sum(bool(v) for v in r.values()),r['record_key'])).copy()
        rep['source_databases']=';'.join(sorted({r['database'] for r in group}))
        texts=defaultdict(list)
        for r in group:
            a=r.get('abstract','')
            if a.strip():texts[a].append(r)
        variants=[{'text':a,'sha256':core.text_hash(a),'sources':[{'record_key':r['record_key'],'database':r['database'],'id':r['id'],'source_audit_sha256':r.get('source_audit_sha256')} for r in rs]} for a,rs in sorted(texts.items())]
        if not texts:state='UNAVAILABLE';reason='NO_ABSTRACT_RETURNED_NOT_PROOF_OF_ABSENCE'
        elif len(texts)>1:
            state='CONFLICT_REVIEW';reason='DISTINCT_SOURCE_TEXTS_RETAINED'; # keep original representative text, never replace
        elif rep.get('abstract','').strip():state='NATIVE_TEXT_PRESENT';reason='ORIGINAL_REPRESENTATIVE_TEXT'
        else:
            state='CROSS_SOURCE_TEXT_PRESENT';reason='IDENTICAL_REPORT_SINGLE_AVAILABLE_TEXT'
            rep['abstract']=next(iter(texts))
        rep['abstract_state']=state
        unique.append(rep)
        ledger.append({'record_key':rep['record_key'],'state':state,'reason':reason,'fullness_verified':False,
                       'selected_text_sha256':core.text_hash(rep['abstract']) if rep.get('abstract') else None,'variants':variants})
        mapping.extend({'representative':rep['record_key'],'member':r['record_key']} for r in group)
    return unique,ledger,mapping,conflicts

def export(project, enrich_limit=None, resume_from=None, pubmed_fallback=False, vendor_abstracts=False, vault=False, checkpoint=False):
    if vault and not vendor_abstracts:raise ValueError('--vault requires --vendor-abstracts')
    if (resume_from or pubmed_fallback or vendor_abstracts or checkpoint) and enrich_limit is None:raise ValueError("续跑或 PubMed 补全需指定 --enrich-limit")
    p,rows,sources,status=source_snapshot(project)
    if not any(e['count'] is not None for e in sources):raise ValueError('国际五库尚无当前可复算本地证据')
    unique,ledger,mapping,conflicts=abstract_bundle(rows)
    base=p/'search-infra'
    if base.is_symlink() or (base.exists() and not base.is_dir()):raise ValueError('摘要输出目录异常')
    base.mkdir(exist_ok=True)
    work=Path(tempfile.mkdtemp(prefix='.export-',dir=base))
    try:
        enrichment=[]; reused=0; new_attempts=0; journal=None
        if enrich_limit is not None:
            from .search_rc7 import enrich
            if checkpoint:
                from .search_rc9 import AbstractCheckpoint
                journal=AbstractCheckpoint(base,work,rows,sources)
            enrichment,reused,new_attempts=enrich(unique,ledger,work,enrich_limit,rows,sources,resume_from,pubmed_fallback,vendor_abstracts,vault,journal)
            core.dump(work/'abstract_enrichment.json',enrichment)
        from .search_rc9 import abstract_quality
        quality=abstract_quality(ledger,unique);core.dump(work/'abstract_quality.json',quality)
        counts=Counter(e['state'] for e in ledger)
        summary={'profile':'international','sources':sources,'sources_verified':sum(e['count'] is not None for e in sources),'sources_total':5,
                 'all_five_local_evidence':all(e['count'] is not None for e in sources),'historical_all_sources_verified':status['sources_verified'],'historical_all_sources_total':status['sources_total'],
                 'chinese_deferred':list(CHINESE),'records_retrieved':len(rows),'provisional_unique':len(unique),'identity_conflicts':len(conflicts),
                 'abstract_states':{k:counts[k] for k in (*STATES,'EXTERNAL_TEXT_PRESENT')},'fullness_verified_count':0,'abstract_quality_review_count':sum(x['state']=='QUALITY_REVIEW_REQUIRED' for x in quality),'production_ready':False,
                 'checkpoint_directory':journal.path.name if journal else None,'enrichment_attempts':len(enrichment),'enrichment_reused':reused,'enrichment_new_attempts':new_attempts,'note':'独立检索交付草案，不替代 V5 人工去重；非空摘要不等于未截断，缺失不等于无摘要；外部补全不计入原生检索计数。'}
        for name,data in [('all_records',rows),('unique_records',unique),('abstract_ledger',ledger),('mapping',mapping),('identity_conflicts',conflicts),('summary',summary)]:core.dump(work/(name+'.json'),data)
        fields=['record_key','database','source_databases','id','title','authors','year','journal','doi','pmid','abstract','abstract_state','source_audit_sha256']
        core.ris_write(work/'unique_records.ris',unique);core.csv_write(work/'unique_records.csv',unique,fields)
        core.csv_write(work/'abstract_status.csv',ledger,['record_key','state','reason','fullness_verified','selected_text_sha256'])
        # Revalidate source and approval identities before publishing. Never fall back to old attempts.
        _,again,again_sources,again_status=source_snapshot(p)
        if again!=rows or again_sources!=sources or again_status!=status:raise ValueError('摘要导出期间证据或范围变化')
        core.dump(work/'manifest.json',{'files':{f.relative_to(work).as_posix():core.sha(f) for f in sorted(work.rglob('*')) if f.is_file()},'production_ready':False})
        import uuid
        dest=base/('export-'+uuid.uuid4().hex);work.rename(dest)
        return {**summary,'export_directory':str(dest)}
    finally:
        if work.exists():shutil.rmtree(work)

def nbib_compare(path):
    """Optional independent Biopython comparator. Pure local text parsing, no Entrez network.
    Does not authorize an import or change the native parser.
    """
    from io import StringIO
    from importlib.metadata import version
    from .parsers import decode, tagged
    try:from Bio import Medline
    except ImportError:raise ValueError('可选 Biopython 未安装；按锁定依赖说明安装') from None
    p=Path(path)
    if p.suffix.lower()!='.nbib' or p.is_symlink():raise ValueError('仅接受普通 NBIB 文件')
    before=core.sha(p);text=decode(p);native=tagged(text,'pubmed','nbib')
    other=list(Medline.parse(StringIO(text)))
    a={r['pmid']:r for r in native};b={r.get('PMID'):r for r in other}
    differences=[]
    for k in sorted(set(a)|set(b),key=str):
        if k not in a or k not in b:differences.append({'pmid':k,'field':'PMID_PRESENCE'});continue
        for field,tag in [('title','TI'),('abstract','AB')]:
            if a[k][field]!=core.flat(b[k].get(tag,'')):differences.append({'pmid':k,'field':field})
    if len(a)!=len(native) or len(b)!=len(other):differences.append({'field':'DUPLICATE_PMID'})
    if before!=core.sha(p):raise ValueError('比较期间输入变化')
    return {'state':'MATCH_LOCAL_PARSER_COMPARISON' if not differences else 'PARSER_DIFFERENCES_REVIEW_REQUIRED',
            'biopython_version':version('biopython'),'input_sha256':before,'native_records':len(native),'biopython_records':len(other),'differences':differences,
            'production_ready':False,'note':'独立解析对照，仅比较 PMID/题名/摘要；不是来源认证或全文完整性证明。'}

def seed_window(path,start,end):
    """Advisory date review, never edit or remove golden seeds or their denominator."""
    from datetime import date
    from .count_integrity import read_snapshot
    try:lo=date.fromisoformat(start) if start else None;hi=date.fromisoformat(end)
    except ValueError:raise ValueError('日期必须是明确 ISO YYYY-MM-DD') from None
    if lo and lo>hi:raise ValueError('日期窗口逆序')
    seeds=read_snapshot(path)
    if not isinstance(seeds,list) or not 1<=len(seeds)<=10000:raise ValueError('种子必须为非空数组')
    rows=[]
    for i,r in enumerate(seeds):
        if not isinstance(r,dict) or not any(r.get(k) for k in ('pmid','doi','title')):raise ValueError('种子身份无效')
        d=r.get('publication_date');basis=r.get('publication_date_source')
        state='DATE_REVIEW_REQUIRED'
        if isinstance(d,str) and isinstance(basis,str) and basis.strip():
            try:
                x=date.fromisoformat(d)
                if x.isoformat()!=d:raise ValueError()
                state='OUTSIDE_WINDOW_REVIEW_REQUIRED' if (lo and x<lo) or x>hi else 'WITHIN_DECLARED_WINDOW'
            except ValueError:pass
        rows.append({'index':i,'seed':r,'state':state})
    return {'state':'ADVISORY_ONLY','start':start,'end':end,'seeds':rows,'note':'日期字段和来源由研究者按原生检索日期定义核对；不自动排除、不调整 golden 分母或验收。'}

def main(args=None):
    parser=argparse.ArgumentParser(prog='medaevora-evidence search-infra');sub=parser.add_subparsers(dest='cmd',required=True)
    sub.add_parser('environment',help='离线配置盘点，不读取钥匙串或访问网络')
    x=sub.add_parser('export',help='从已复算国际五库证据生成独立摘要交付');x.add_argument('project');x.add_argument('--enrich-limit',type=int,help='经本人确认，串行 Europe PMC 缺失摘要补全，1–200 条');x.add_argument('--resume-from',help='先前 export-UUID，严格重放原始证据');x.add_argument('--pubmed-fallback',action='store_true',help='Europe PMC 已确认匹配但未返回摘要时按 PMID 尝试 PubMed EFetch');x.add_argument('--vendor-abstracts',action='store_true',help='优先通过已核验原生 EID/UT 获取授权摘要');x.add_argument('--vault',action='store_true',help='读取商业摘要接口独立凭据');x.add_argument('--checkpoint',action='store_true',help='保留逐条完成的原始证据检查点，可从 checkpoint-UUID 续跑')
    x=sub.add_parser('query-plan',help='五库专业检索草案，不写入审批');x.add_argument('file')
    x=sub.add_parser('connection-probe',help='本人确认后单库固定主题小规模 API 诊断');x.add_argument('database',choices=INTERNATIONAL);x.add_argument('--vault',action='store_true',help='本人确认后从钥匙串读取对应凭据');x.add_argument('--query-file',help='已准备的原生检索式，小样本 API 预检；非完整检索')
    x=sub.add_parser('pubmed-preflight',help='本人确认后检查 PubMed 原生检索式计数与警告');x.add_argument('file')
    x=sub.add_parser('mesh-lookup',help='NLM 官方 MeSH 候选标签查询，人工审核');x.add_argument('file',help='JSON 字符串数组');x.add_argument('--match',choices=('exact','contains'),default='exact')
    x=sub.add_parser('expanded-probe',help='WoS Expanded FR 单条样本；消耗订阅配额');x.add_argument('file',help='原生检索式文本');x.add_argument('--vault',action='store_true')
    x=sub.add_parser('nbib-compare',help='Biopython 独立本地解析对照');x.add_argument('file')
    x=sub.add_parser('seed-window',help='种子日期窗口预检查，不改 golden');x.add_argument('file');x.add_argument('--start');x.add_argument('--end',required=True)
    x=sub.add_parser('mesh-local',help='本地年度 MeSH XML 精确候选、同义标签和树号');x.add_argument('xml');x.add_argument('terms');x.add_argument('--year',type=int,required=True)
    x=sub.add_parser('proximity-draft',help='五库双词无序邻近草案，不保证语义等价');x.add_argument('file')
    x=sub.add_parser('expanded-collect',help='WoS Expanded FR 有界全量试检，独立 staging');x.add_argument('file');x.add_argument('output');x.add_argument('--max-records',type=int,default=500);x.add_argument('--page-size',type=int,default=10);x.add_argument('--vault',action='store_true')
    x=sub.add_parser('expanded-replay',help='独立复算 Expanded staging');x.add_argument('directory')
    a=parser.parse_args(args)
    if a.cmd=='environment':result=environment();ok=True
    elif a.cmd=='query-plan':
        from .search_rc6 import query_plan
        result=query_plan(core.read(a.file));ok=True
    elif a.cmd=='connection-probe':
        from .search_rc6 import connection_probe
        query=None
        if a.query_file:
            path=Path(a.query_file)
            if path.is_symlink() or not path.is_file() or path.stat().st_size>8192:raise ValueError('原生检索式文件异常')
            query=path.read_text(encoding='utf-8-sig').strip()
        result=connection_probe(a.database,a.vault,query);ok=result['state'] in ('SAMPLE_QUERY_RESPONSE_PARSED','NATIVE_QUERY_SAMPLE_ONLY')
    elif a.cmd=='pubmed-preflight':
        from .search_rc6 import pubmed_preflight
        result=pubmed_preflight(a.file);ok=result['state']=='NATIVE_COUNT_PREFLIGHT_ONLY'
    elif a.cmd=='mesh-lookup':
        from .search_rc8 import mesh_lookup
        result=mesh_lookup(core.read(a.file),a.match);ok=all(r['state']!='LOOKUP_STOPPED' for r in result['results'])
    elif a.cmd=='expanded-probe':
        from .search_rc8 import expanded_probe
        f=Path(a.file)
        if f.is_symlink() or not f.is_file() or f.stat().st_size>8192:raise ValueError('检索式文件异常')
        result=expanded_probe(f.read_text(encoding='utf-8-sig').strip(),a.vault);ok=result['state']=='EXPANDED_SAMPLE_ONLY'
    elif a.cmd in ('mesh-local','proximity-draft','expanded-collect','expanded-replay'):
        from . import search_rc9 as R
        if a.cmd=='mesh-local':result=R.mesh_local(a.xml,core.read(a.terms),a.year);ok=True
        elif a.cmd=='proximity-draft':result=R.proximity(core.read(a.file));ok=True
        elif a.cmd=='expanded-replay':result=R.expanded_replay(a.directory);ok=True
        else:
            f=Path(a.file)
            if f.is_symlink() or not f.is_file() or f.stat().st_size>8192:raise ValueError('invalid query file')
            result=R.expanded_collect(f.read_text(encoding='utf-8-sig').strip(),a.output,a.max_records,a.page_size,a.vault);ok=result['state']=='COUNT_AND_UID_MATCH_LOCAL_STAGING'
    elif a.cmd=='nbib-compare':result=nbib_compare(a.file);ok=not result['differences']
    elif a.cmd=='seed-window':result=seed_window(a.file,a.start,a.end);ok=all(r['state']=='WITHIN_DECLARED_WINDOW' for r in result['seeds'])
    else:result=export(a.project,a.enrich_limit,a.resume_from,a.pubmed_fallback,a.vendor_abstracts,a.vault,a.checkpoint);ok=result['all_five_local_evidence']
    print(json.dumps(result,ensure_ascii=False,indent=2));return 0 if ok else 2
