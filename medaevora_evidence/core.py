import csv, hashlib, json, re, unicodedata, os, shutil, datetime as dt, tempfile
from pathlib import Path
from collections import defaultdict
from .catalog import DB
from .count_integrity import COUNT_REVISION, classify, count, verify_counts, verify_manifest, read_snapshot, verify_native_evidence

RECORD_PARSER_REVISION = "r1-a03"

def now(): return dt.datetime.now(dt.timezone.utc).isoformat()
def dump(p, x):
    p=Path(p); p.parent.mkdir(parents=True,exist_ok=True)
    # Unique temporary name prevents simultaneous writers from clobbering each other's temp file.
    fd,tmp=tempfile.mkstemp(prefix='.'+p.name+'.',suffix='.tmp',dir=p.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:
            json.dump(x,f,ensure_ascii=False,indent=2,allow_nan=False);f.flush();os.fsync(f.fileno())
        os.replace(tmp,p)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def read(p): return read_snapshot(p)
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()
def text_hash(s): return hashlib.sha256(s.encode()).hexdigest()
def flat(s): return re.sub(r'\s+',' ',str(s or '')).strip()
def norm(s): return ''.join(c for c in unicodedata.normalize('NFKC',flat(s)).casefold() if c.isalnum())
def doi(s): return re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)','',flat(s).lower()).strip()
def record(db, **kw):
    # Never stringify containers, booleans or imprecise numeric identities.
    fields=['id','title','authors','year','journal','doi','pmid','abstract','volume','issue','pages','url','type']
    r={}
    for k in fields:
        v=kw.get(k)
        if v is None: v=''
        if type(v) is int and k in ('id','pmid','year','volume','issue','pages'):
            if v<0 or len(str(v))>15: raise ValueError('数字题录字段超出安全范围：'+k)
            v=str(v)
        if not isinstance(v,str): raise ValueError('题录字段类型错误：'+k)
        if len(v)>1_000_000 or any(c=='\ufffd' or (ord(c)<32 and c not in '\t\r\n') or 0xD800<=ord(c)<=0xDFFF for c in v):
            raise ValueError('题录字段包含非法字符或超过长度上限：'+k)
        r[k]=flat(v)
    r['doi']=doi(r['doi']); r['database']=db
    if not r['title']: raise ValueError('记录缺失题名')
    if r['pmid'] and not re.fullmatch(r'[1-9][0-9]*',r['pmid']): raise ValueError('PMID 格式错误')
    if db=='pubmed' and r['pmid']:
        if r['id'] and r['id']!=r['pmid']: raise ValueError('PubMed ID 与 PMID 不一致')
        r['id']=r['pmid']
    if db=='cochrane':
        from .native_scope import central_identity
        central_identity(r)
    return r

def project(p,create=True):
    p=Path(p).expanduser()
    if p.is_symlink(): raise ValueError('项目目录不能是符号链接')
    p=p.resolve()
    if any((a/'protocol.json').exists() for a in p.parents): raise ValueError('不允许在既有科研项目内部建立或操作另一个项目')
    if create: p.mkdir(parents=True,exist_ok=True)
    if not p.is_dir(): raise ValueError('项目不存在；请先执行 init')
    f=p/'protocol.json'
    if f.is_symlink() or (f.exists() and not f.is_file()): raise ValueError('研究协议路径异常')
    if not create and not f.is_file(): raise ValueError('项目未初始化；请先执行 init')
    for d in ['strategies','runs','outputs','recipes']:
        q=p/d
        if q.is_symlink() or (q.exists() and not q.is_dir()): raise ValueError('项目子目录异常：'+d)
        if create: q.mkdir(exist_ok=True)
        elif not q.is_dir(): raise ValueError('项目结构不完整；请先执行 init 修复缺失目录')
    return p

def protocol(p): return read(p/'protocol.json')
def strategy(p,db):
    from .search_strategy import load,validate
    s,_=load(p,db);errors=validate(s,db)
    if errors:raise ValueError('; '.join(errors))
    return s

def authorized(p,db,channel):
    from .search_strategy import require
    return require(p,db,channel)

def run_base(p,db):
    if not isinstance(db,str) or db not in DB:raise ValueError('未知数据库')
    root=Path(p)/'runs';base=root/db
    for d in (root,base):
        if d.is_symlink() or (d.exists() and not d.is_dir()):raise ValueError('原生检索目录异常')
    return base

def reserve_attempt(p,db,jid=None):
    folder=run_base(p,db)/dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'); folder.mkdir(parents=True)
    if jid is not None: dump(folder/'attempt.json',{'job':jid,'database':db,'at':now()})
    return folder

def newrun(p,db,s,channel):
    from .protocol import require_approved
    _,protocol_raw,protocol_sha=require_approved(p)
    if authorized(p,db,channel)!=s:raise ValueError('检索启动时审批策略发生变化')
    if s.get('protocol_sha256')!=protocol_sha: raise ValueError('研究协议在检索启动前发生变化')
    reserved=os.getenv('METASEARCH_V3_RUN') if os.getenv('METASEARCH_V3_JOB') else None
    if reserved:
        folder=Path(reserved).resolve(); base=run_base(p,db).resolve()
        if folder.parent!=base or not re.fullmatch(r'\d{8}T\d{12}Z',folder.name) or folder.is_symlink(): raise ValueError('任务检索目录不匹配')
        marker=read_snapshot(folder/'attempt.json')
        if marker.get('job')!=os.environ['METASEARCH_V3_JOB'] or marker.get('database')!=db or any((folder/x).exists() for x in ('strategy.json','audit.json','records.json')): raise ValueError('任务检索目录已使用或不匹配')
    else: folder=reserve_attempt(p,db)

    dump(folder/'strategy.json',s); (folder/'protocol.json').write_bytes(protocol_raw)
    return folder, {'managed_job':marker['job'] if reserved else None,'count_integrity_revision':COUNT_REVISION,'record_parser_revision':RECORD_PARSER_REVISION,'database':db,'platform':s.get('platform',DB[db][0]),'channel':channel,'query':s['query'],'query_sha256':text_hash(s['query']),'protocol_sha256':protocol_sha,'strategy_approval_sha256':s['strategy_approval_sha256'],'started_at':now(),'status':'RUNNING','hits':None,'received':0,'warnings':[]}

def finish(folder,a,records):
    if a.get('status') in ('COMPLETE','ZERO_CONFIRMED') and classify(a.get('hits'),records,True,a.get('database'))!=a['status']:
        a['status']='UNVERIFIED'; a.setdefault('warnings',[]).append('最终计数或来源核验失败，禁止完整发布。')
    if a.get('status') in ('COMPLETE','ZERO_CONFIRMED'):
        from .protocol import require_approved
        try:
            _,_,current=require_approved(Path(folder).parents[2])
            if current!=a['protocol_sha256']: raise ValueError('stale')
        except (OSError,ValueError,KeyError):
            a['status']='STALE_PROTOCOL';a.setdefault('warnings',[]).append('研究协议在执行中变更或撤销；原始证据保留，不作为当前完整结果。')
    if a.get('status') in ('COMPLETE','ZERO_CONFIRMED'):
        from .search_strategy import matches
        try:matches(Path(folder).parents[2],a['database'],a,folder)
        except (OSError,ValueError,KeyError,TypeError):
            a['status']='STALE_STRATEGY';a.setdefault('warnings',[]).append('检索策略在执行中变更或撤销；保留证据，不发布为当前结果。')
    a['ended_at']=now(); a['received']=len(records)
    dump(folder/'records.json',records)
    a['files']=[{'file':str(x.relative_to(folder)),'sha256':sha(x)} for x in sorted(folder.rglob('*')) if x.is_file() and x.name!='audit.json']
    if a.get('status') in ('COMPLETE','ZERO_CONFIRMED'):
        try:verify_counts(a,records,a['database']);verify_native_evidence(folder,a,records)
        except Exception:
            a['status']='INTEGRITY_FAILED';a.setdefault('warnings',[]).append('原生证据独立复算未通过，保留结果但拒绝发布。')
    dump(folder/'audit.json',a); return a

def status(hits,rs,coverage=False):
    return classify(hits,rs,coverage)

def ris_write(path,rs):
    with open(path,'w',encoding='utf-8',newline='') as f:
        for r in rs:
            f.write('TY  - GEN\n')
            for tag,k in [('TI','title'),('PY','year'),('JO','journal'),('DO','doi'),('AB','abstract'),('VL','volume'),('IS','issue'),('SP','pages'),('UR','url')]:
                if r.get(k): f.write(f'{tag}  - {flat(r[k])}\n')
            for a in r.get('authors','').split(';'):
                if a.strip(): f.write(f'AU  - {a.strip()}\n')
            f.write(f'DB  - {r["database"]}\n')
            if r.get('id'): f.write(f'AN  - {r["id"]}\n')
            f.write('ER  - \n\n')

def csv_write(path,rows,fields):
    with open(path,'w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore'); w.writeheader()
        # CSV is a presentation export, JSON/RIS preserve original strings.
        def safe(v):
            if isinstance(v,str) and (v.startswith(('\t','\r','\n')) or unicodedata.normalize('NFKC',v).lstrip().startswith(('=','+','-','@'))):return "'"+v
            return v
        w.writerows({k:safe(v) for k,v in row.items()} for row in rows)

def latest_attempt(p,db):
    base=run_base(p,db)
    # Only generated run directories or historical fixture/import folders containing evidence.
    dirs=sorted(d for d in base.iterdir() if d.is_dir() and not d.is_symlink() and (re.fullmatch(r'\d{8}T\d{12}Z',d.name) or (d/'audit.json').exists() or (d/'strategy.json').exists())) if base.is_dir() else []
    return dirs[-1] if dirs else None

def verify_publication(folder,a):
    """Managed attempts require a separate worker finalization receipt.
    Historical unmanaged snapshots retain their previous verification rules.
    """
    marker=Path(folder)/'attempt.json'
    declared=a.get('managed_job'); listed=any(isinstance(x,dict) and x.get('file')=='attempt.json' for x in a.get('files',[]))
    receipt=Path(folder)/'publication.json'
    if not marker.exists():
        if declared is not None or listed or receipt.exists() or marker.is_symlink():raise ValueError('缺少受管任务启动凭据')
        return
    if marker.is_symlink() or receipt.is_symlink():raise ValueError('受管任务凭据路径异常')
    m=read_snapshot(marker);r=read_snapshot(receipt)
    if not isinstance(m,dict) or not isinstance(m.get('job'),str) or not m['job'].strip() or (declared is not None and declared!=m['job']):raise ValueError('受管任务标识不符')
    if not isinstance(r,dict) or r.get('job')!=m.get('job') or r.get('status')!=a.get('status') or r.get('audit_sha256')!=sha(Path(folder)/'audit.json') or a.get('status') not in ('COMPLETE','ZERO_CONFIRMED'):
        raise ValueError('受管检索尚未完成最终发布核验')

def safe_auto_pair(left,right):
    # Legacy provisional grouping only. Do not strip meaningful signs/punctuation.
    def text(v):return unicodedata.normalize('NFC',flat(v)).casefold()
    if text(left['title'])!=text(right['title']):return False
    for k in ('doi','pmid','authors','year','journal','volume','issue','pages','type'):
        if left.get(k) and right.get(k) and text(left[k])!=text(right[k]):return False
    return True

def merge(p):
    from .r2.scopes import plan_enabled, PREFIX
    from .r2.supplements import enabled
    if enabled(p) or plan_enabled(p) or Path(p).name.startswith(PREFIX):raise ValueError('范围项目禁止旧版十库合并；请在主项目使用 v5 dedup-plan 和 r2 scope-status')
    out=p/'outputs'; allrs=[]; audit=[]; candidates=[]; groups=[]; index=defaultdict(set)
    current_protocol=sha(p/'protocol.json')
    from .protocol import require_approved
    try: _,_,current_protocol=require_approved(p); protocol_ok=True
    except (ValueError,OSError): protocol_ok=False
    for db in DB:
        attempt=latest_attempt(p,db)
        if not attempt: audit.append({'database':db,'status':'NOT_RUN'}); continue
        f=attempt/'audit.json'
        if not f.is_file(): audit.append({'database':db,'status':'INTERRUPTED_OR_RUNNING','hits':None,'received':0}); continue
        try:
            a=read_snapshot(f)
            if not isinstance(a,dict) or a.get('database')!=db or not isinstance(a.get('status'),str):raise ValueError('invalid audit')
        except (OSError,ValueError): audit.append({'database':db,'status':'INTEGRITY_FAILED','hits':None,'received':0}); continue
        try:
            from .search_strategy import matches
            matches(p,db,a,f.parent);same=protocol_ok
        except (OSError,ValueError,KeyError,TypeError): same=False
        if not same: a['status']='STALE_STRATEGY'
        elif a.get('record_parser_revision')!=RECORD_PARSER_REVISION:
            audit.append({**a,'status':'REPARSE_REQUIRED'});continue
        elif a.get('count_integrity_revision')!=COUNT_REVISION:
            audit.append({**a,'status':'RECOUNT_REQUIRED'});continue
        if a['status'] in ('COMPLETE','ZERO_CONFIRMED'):
            try:verify_publication(f.parent,a)
            except (OSError,ValueError,KeyError,TypeError):
                audit.append({**a,'status':'FINALIZATION_REQUIRED'});continue
        try:
            verify_manifest(f.parent,a['files'])
            rows=read_snapshot(f.parent/'records.json')
            if not isinstance(rows,list) or len(rows)!=count(a['received']) or any(not isinstance(r,dict) or r.get('database')!=db for r in rows):raise ValueError('invalid records')
            if a['status'] in ('COMPLETE','ZERO_CONFIRMED'):
                verify_counts(a,rows,db);verify_native_evidence(f.parent,a,rows)
        except (OSError,ValueError,KeyError,TypeError): a['status']='INTEGRITY_FAILED';rows=[]
        audit.append(a)
        if a['status'] in ('STALE_STRATEGY','INTEGRITY_FAILED','STALE_PROTOCOL'): continue
        for i,r in enumerate(rows):
            r['source_run']=str(f.parent.relative_to(p)); r['record_key']=f'{db}:{f.parent.name}:{i}'; allrs.append(r)
    for r in allrs:
        keys=[]
        if r['doi']: keys.append('doi:'+r['doi'])
        if r['pmid']: keys.append('pmid:'+r['pmid'])
        if r['id']: keys.append('id:'+r['database']+':'+r['id'])
        matches=set().union(*(index[k] for k in keys)) if keys else set()
        # Conflicting identifier or incompatible titles go to manual review, not auto-delete.
        valid=[]
        for j in matches:
            g=groups[j]
            if all(safe_auto_pair(r,x) for x in g): valid.append(j)
            else: candidates.append({'left':g[0]['record_key'],'right':r['record_key'],'reason':'identifier_match_metadata_conflict_or_translation'})
        if len(valid)==1 and len(matches)==1: j=valid[0]; groups[j].append(r)
        else:
            j=len(groups); groups.append([r])
            if len(valid)>1: candidates.append({'left':groups[valid[0]][0]['record_key'],'right':r['record_key'],'reason':'multiple_identifier_groups'})
        for k in keys: index[k].add(j)
    titles=defaultdict(list)
    for j,g in enumerate(groups):
        for r in g:
            t=norm(r['title'])
            if t: titles[t].append(j)
    for js in titles.values():
        unique=sorted(set(js))
        for j in unique[1:]: candidates.append({'left':groups[unique[0]][0]['record_key'],'right':groups[j][0]['record_key'],'reason':'same_normalized_title_manual_review'})
    unique=[]; mapping=[]
    for g in groups:
        representative=max(g,key=lambda r:sum(bool(v) for v in r.values())).copy()
        representative['source_databases']=';'.join(sorted({r['database'] for r in g})); unique.append(representative)
        for r in g: mapping.append({'representative':representative['record_key'],'member':r['record_key']})
    fields=['record_key','database','source_databases','id','title','authors','year','journal','doi','pmid','abstract','volume','issue','pages','url','type','source_run']
    for name,rs in [('all_records',allrs),('unique_records_provisional',unique)]:
        dump(out/(name+'.json'),rs); csv_write(out/(name+'.csv'),rs,fields); ris_write(out/(name+'.ris'),rs)
    csv_write(out/'dedup_mapping.csv',mapping,['representative','member']); csv_write(out/'manual_review.csv',candidates,['left','right','reason'])
    csv_write(out/'search_audit.csv',audit,['database','platform','channel','status','hits','received','started_at','ended_at','query'])
    done=all(a['status'] in ('COMPLETE','ZERO_CONFIRMED') for a in audit)
    summary={'dedup_status':'PROVISIONAL_ONLY_REQUIRES_V5_REVIEW','all_ten_complete':done,'records_retrieved':len(allrs),'automatic_duplicates_removed':len(allrs)-len(unique),'records_after_automatic_dedup':len(unique),'manual_review_pairs':len(candidates),'screening_counts':None,'databases':audit}
    dump(out/'prisma_search_counts.json',summary)
    lines=['# 检索审计与 PRISMA-S 工作报告（筛选前）','',f'十库计数及来源审计通过：{done}；原始题录 {len(allrs)}；自动去重 {len(allrs)-len(unique)}；待复核候选 {len(candidates)}。','', '计数一致不等于检索策略无漏检；PRISMA 后续筛选节点未填报。','']
    for a in audit: lines += [f'## {DB[a["database"]][0]}',f'状态：{a["status"]}；平台：{a.get("platform", "未执行")}；通道：{a.get("channel", "—")}；命中：{a.get("hits")}；获取：{a.get("received",0)}；时间：{a.get("started_at", "—")}', '```text', a.get('query','未执行'),'```', '; '.join(a.get('warnings',[])), '']
    (out/'PRISMA-S_working_report.md').write_text('\n'.join(lines),encoding='utf-8'); return summary
