"""Draft-only strategy compilation, golden set checking and immutable search evidence.
No draft is promoted to approved; no incremental batch is merged as a full snapshot.
"""
import datetime as dt, re, shutil, json, os
from pathlib import Path
from ..core import read, dump, sha, norm, doi, now, strategy, authorized, status
from ..catalog import DB, INTERNATIONAL
from .store import ident

# Explicitly limited grammar: literal phrase lists, no auto-inferred controlled vocabulary.
def phrase(x):
    if not isinstance(x,str) or not x.strip() or any(c in x for c in '\"\r\n[]{}():/\\*?'): raise ValueError('概念词须为无语法的文字；复杂截词/主题词由专家审核后补入')
    return '"'+x.strip()+'"'
def compile_drafts(p,concept_file,scope="all"):
    if scope not in ("all","international"):raise ValueError("未知检索范围")
    targets=INTERNATIONAL if scope=="international" else tuple(DB)
    from ..protocol import canonical, _pairs, _bad_constant
    obj=json.loads(Path(concept_file).read_text(encoding='utf-8-sig'),object_pairs_hook=_pairs,parse_constant=_bad_constant); canonical(obj).encode('utf-8')
    if not isinstance(obj,dict):raise ValueError('概念文件必须为对象')
    groups=obj.get('groups'); result={}
    if not isinstance(groups,list) or not 1<=len(groups)<=12: raise ValueError('概念组数量不合法')
    warnings=[]
    for i,g in enumerate(groups,1):
        if not isinstance(g,dict):raise ValueError('概念组必须是对象')
        role=g.get('role')
        if role is not None and (not isinstance(role,str) or not role.strip()):raise ValueError('role 必须为明确文本')
        if role in ('comparator','outcome','study_design','reference_test','evaluation'):
            from ..protocol import text
            if not text(g.get('include_reason')):warnings.append(f'概念组 {i} ({role}) 可能造成过度限定；请说明 AND 纳入理由或在草案中移除该组，不能直接批准。')
        for lang in (('en',) if scope=='international' else ('en','zh')):
            terms=g.get(lang)
            if not isinstance(terms,list) or not 1<=len(terms)<=200:raise ValueError('每组中英文自由词必须为非空数组（最多200项）')
            for t in terms:phrase(t)
    for db in targets:
        parts=[]
        for g in groups:
            terms=g.get('zh' if db in ('cnki','wanfang','vip','sinomed','yiigle') else 'en') or []
            if not terms: raise ValueError('每组须提供中英文自由词')
            terms=[phrase(x) for x in dict.fromkeys(t.strip() for t in terms)]
            if db=='pubmed': x=' OR '.join(t+'[tiab]' for t in terms)
            elif db=='embase': x=' OR '.join(t+':ti,ab,kw' for t in terms)
            elif db=='cochrane': x='('+' OR '.join(terms)+'):ti,ab,kw'
            elif db=='wos': x='TS=('+' OR '.join(terms)+')'
            elif db=='scopus': x='TITLE-ABS-KEY('+' OR '.join(terms)+')'
            else: x=' OR '.join(terms)
            parts.append('('+x+')')
        result[db]={'query_draft':' AND '.join(parts),'status':'DRAFT_NOT_APPROVED','warnings':warnings,'field_mode':'manual native field mapping required' if db in ('cnki','wanfang','vip','sinomed','yiigle') else 'free text only; verify actual platform grammar','required':['核验受控主题词及爆炸检索','核验截词/邻近算符/字段','PRESS 与种子召回','人工批准原生平台']}
    out=Path(p)/'v3'/('drafts-international.json' if scope=='international' else 'drafts.json'); dump(out,result); return result

def latest(p,db):
    from ..core import latest_attempt
    d=latest_attempt(p,db)
    if not d or not (d/'audit.json').is_file(): raise ValueError('最近检索未完成或尚无检索快照；不得回退旧结果')
    return d/'audit.json'

def verified_run(p,db,require_current=True,require_publication=True,*,require_native=False):
    from ..count_integrity import COUNT_REVISION,verify_counts,verify_manifest,read_snapshot,verify_native_evidence
    f=latest(p,db); a=read_snapshot(f)
    if not isinstance(a,dict) or a.get('status') not in ('COMPLETE','ZERO_CONFIRMED'): raise ValueError('最近检索未通过完整性验证')
    from ..core import RECORD_PARSER_REVISION
    if a.get('record_parser_revision')!=RECORD_PARSER_REVISION: raise ValueError('历史题录未经当前解析器复核；需重新导入或重新检索')
    if a.get('count_integrity_revision')!=COUNT_REVISION: raise ValueError('历史快照未经当前计数核验；需重新检索或导入')
    if require_publication:
        from ..core import verify_publication
        try:verify_publication(f.parent,a)
        except (OSError,ValueError,KeyError,TypeError):raise ValueError('受管检索尚未完成最终发布核验') from None
    if require_current:
        from ..search_strategy import matches
        matches(Path(p),db,a,f.parent)
    verify_manifest(f.parent,a.get('files',[]))
    rs=read_snapshot(f.parent/'records.json')
    if not isinstance(rs,list):raise ValueError('快照题录格式错误')
    verify_counts(a,rs,db);verify_native_evidence(f.parent,a,rs)
    if require_native:
        from ..count_integrity import require_native_basis
        require_native_basis(a)
    return f,a,rs

def golden(p,db,seed_file):
    from ..count_integrity import read_snapshot
    from ..fulltext import identity_title
    f,a,rs=verified_run(p,db); seeds=read_snapshot(seed_file); results=[]
    if not isinstance(seeds,list) or not 1<=len(seeds)<=10000:raise ValueError('种子必须为非空有界数组')
    for seed in seeds:
        if not isinstance(seed,dict) or any(not isinstance(seed[k],str) or not seed[k].strip() for k in ('doi','pmid','title') if k in seed):raise ValueError('种子字段类型错误')
        if seed.get('pmid') and not re.fullmatch(r'[1-9][0-9]*',seed['pmid']):raise ValueError('种子 PMID 无效')
        if seed.get('doi') and not re.fullmatch(r'10\.\d{4,9}/[^\s]+',doi(seed['doi'])):raise ValueError('种子 DOI 无效')
        if not any(seed.get(k) for k in ('doi','pmid','title')): raise ValueError('种子须提供可匹配标识')
        found=[]; possible=[]
        for r in rs:
            ids=[k for k in ('doi','pmid') if seed.get(k) and r.get(k)]
            match=any((doi(seed[k])==doi(r[k]) if k=='doi' else str(seed[k])==str(r[k])) for k in ids)
            conflict=any((doi(seed[k])!=doi(r[k]) if k=='doi' else str(seed[k])!=str(r[k])) for k in ids)
            title=bool(seed.get('title')) and identity_title(seed['title'])==identity_title(r.get('title'))
            if seed.get('title') and r.get('title') and not title:conflict=True
            if match and not conflict: found.append(r['id'])
            elif title or match: possible.append(r['id'])
        results.append({'seed':seed,'status':'FOUND_IDENTIFIER' if found else 'TITLE_REVIEW' if possible else 'NOT_FOUND','matches':found or possible})
    x={'db':db,'run':f.parent.name,'audit_sha256':sha(f),'seeds':results,'confirmed':sum(r['status']=='FOUND_IDENTIFIER' for r in results),'denominator':len(results),'note':'仅已知种子检查，非真实召回率估计；未收录种子需人工调查'}
    dump(Path(p)/'v3'/f'golden-{db}.json',x);return x

def snapshot(p,db):
    f,a,rs=verified_run(p,db); x={'db':db,'run':f.parent.name,'audit_sha256':sha(f),'records_sha256':sha(f.parent/'records.json'),'query':a['query'],'hits':a['hits'],'created':now()}
    target=Path(p)/'v3'/'snapshots'/f'{db}-{f.parent.name}.json'
    if target.exists(): return read(target)
    dump(target,x);return x

def incremental(p,db,end,overlap=14):
    if not 0<=overlap<=365: raise ValueError('overlap 0–365')
    f,a,_=verified_run(p,db); last=dt.datetime.fromisoformat(a['ended_at']).date(); end=dt.date.fromisoformat(end)
    if end<last or end>dt.date.today(): raise ValueError('结束日期必须在上次检索和今天之间')
    start=last-dt.timedelta(days=overlap)
    # EDAT indexes Entrez entry date, not all metadata revisions; full rerun required periodically.
    q=f'({a["query"]}) AND ("{start:%Y/%m/%d}"[edat] : "{end:%Y/%m/%d}"[edat])' if db=='pubmed' else None
    x={'database':db,'previous_run':f.parent.name,'previous_audit_sha256':sha(f),'start':str(start),'end':str(end),'overlap_days':overlap,'query_draft':q,'status':'DRAFT_NOT_APPROVED','note':'PubMed EDAT 不能覆盖全部元数据更新；其他库需核验实际入库/更新字段；增量单独运行和审计，定期整库重检；不得与旧快照直接相加。'}
    dump(Path(p)/'v3'/f'incremental-{db}.json',x);return x

def recipe_version(p,db):
    if db not in DB: raise ValueError('未知数据库')
    p=Path(p); f=p/'recipes'/f'{db}.json'; data=read(f)
    if data.get('database')!=db: raise ValueError('recipe 数据库不匹配')
    d=sha(f); dst=p/'v3'/'recipe_versions'/db/(d+'.json'); dst.parent.mkdir(parents=True,exist_ok=True)
    if not dst.exists(): shutil.copy2(f,dst)
    return {'db':db,'sha256':d,'verified':data.get('verified') is True}

def family_candidates(p):
    """Group trial registration IDs as review leads only; never merge reports."""
    from collections import defaultdict
    p=Path(p); rs=read(p/'outputs'/'unique_records_provisional.json'); groups=defaultdict(set)
    for r in rs:
        for match in re.findall(r'\b(?:NCT\d{8}|ISRCTN\d{8}|ChiCTR[0-9A-Za-z-]{6,30})\b',r.get('title','')+' '+r.get('abstract',''),flags=re.I):
            groups[match.upper()].add(r['record_key'])
    out=[{'registry_id':k,'reports':sorted(v),'status':'REVIEW_SHARED_REGISTRY_ID_NOT_PROOF'} for k,v in sorted(groups.items()) if len(v)>1]
    dump(p/'v3'/'study_family_candidates.json',out);return out

def cross_language(p,translations):
    """User/local-model supplied translated titles; exact translated-title match + metadata review."""
    from collections import defaultdict
    p=Path(p); rs=read(p/'outputs'/'unique_records_provisional.json'); by={r['record_key']:r for r in rs}; tr=read(translations); idx=defaultdict(set)
    for key,title in tr.items():
        if key not in by or not isinstance(title,str) or not title.strip(): raise ValueError('翻译标题与原题录不匹配')
    for k,r in by.items():
        for t in [r['title'],tr.get(k,'')]:
            if norm(t): idx[norm(t)].add(k)
    out=[]; seen=set()
    for keys in idx.values():
        keys=sorted(keys)
        for i,k in enumerate(keys):
            for l in keys[i+1:]:
                if (k,l) in seen or (k not in tr and l not in tr): continue
                seen.add((k,l)); a,b=by[k],by[l]
                out.append({'left':k,'right':l,'year_match':bool(a.get('year') and a['year']==b.get('year')),'doi_conflict':bool(a.get('doi') and b.get('doi') and a['doi']!=b['doi']),'status':'MANUAL_REVIEW_ONLY'})
    dump(p/'v3'/'cross_language_candidates.json',out);return out

def supplement_refs(p,rid):
    from .. import fulltext
    from defusedxml import ElementTree as ET
    r,folder=fulltext.get(p,rid); out=[]
    # Scan only local XML previously acquired from the OA API. Relative hrefs are leads, not URLs to download.
    for f in folder.glob('*.xml'):
        x=ET.parse(f).getroot()
        for el in x.iter():
            if el.tag.split('}')[-1] not in ('supplementary-material','media','ext-link'): continue
            if el.tag.split('}')[-1]=='ext-link' and el.get('ext-link-type') not in ('supplementary-material','supplement'): continue
            href=el.get('{http://www.w3.org/1999/xlink}href','')
            if href and ('?' in href or '#' in href or '://' in href): href='external or signed link; inspect XML locally'
            out.append({'xml_file':f.name,'element':el.tag.split('}')[-1],'id':el.get('id',''),'reference':href,'status':'REVIEW_REQUIRED'})
    dump(folder/'supplement_refs.json',out);return out
