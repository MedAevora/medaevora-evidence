"""Local, offline release staging and recovery. Never execute candidate code here."""
import hashlib, json, os, re, shutil, sqlite3, stat, tempfile, unicodedata, zipfile
from pathlib import Path
from contextlib import closing
from ..core import dump, now
from ..v86.deployment import sha
from ..session import lease

MAX_RELEASE=256*1024**2
MAX_BACKUP=5*1024**3
REQUIRED={'SKILL.md','README.md','metasearch/__main__.py','metasearch/v86/deployment.py','scripts/deploy.py','requirements.txt'}
HEX=re.compile(r'[0-9a-f]{64}')
VERSION=re.compile(r'[0-9][A-Za-z0-9.-]{0,63}')
RESERVED={'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}

def rel(s):
    if not isinstance(s,str) or len(s)>512: raise ValueError('非法文件名')
    parts=s.split('/')
    if any(not p or p in ('.','..') or p.rstrip(' .')!=p or any(ord(c)<32 or c in '\\:<>"|?*' for c in p) or p.split('.')[0].upper() in RESERVED for p in parts): raise ValueError('非法或不可跨平台文件名')
    return s

def unique(names):
    seen=set(); prefixes={}
    for n in names:
        k=unicodedata.normalize('NFC',rel(n)).casefold()
        if k in seen: raise ValueError('重复/大小写冲突路径')
        seen.add(k)
        parts=n.split('/')
        for i in range(1,len(parts)):
            prefix='/'.join(parts[:i]);folded=unicodedata.normalize('NFC',prefix).casefold()
            if prefixes.setdefault(folded,prefix)!=prefix:raise ValueError('目录大小写或Unicode冲突')
    if any('/'.join(k.split('/')[:i]) in seen for k in seen for i in range(1,len(k.split('/')))):raise ValueError('目录与文件冲突')

def json_unique(raw):
    def pairs(items):
        d={}
        for k,v in items:
            if k in d:raise ValueError('重复 JSON 键')
            d[k]=v
        return d
    def invalid(_):raise ValueError('非有限 JSON 数值')
    x=json.loads(raw,object_pairs_hook=pairs,parse_constant=invalid)
    json.dumps(x,allow_nan=False,ensure_ascii=False).encode('utf-8')
    return x

def manifest(raw):
    m=json_unique(raw)
    if not isinstance(m,dict) or not isinstance(m.get('version'),str) or not VERSION.fullmatch(m['version']) or not isinstance(m.get('files'),dict):raise ValueError('非法发行清单')
    fs=m['files'];unique(fs)
    if not REQUIRED<=set(fs) or len(fs)>10000 or 'RELEASE_MANIFEST.json' in fs or any(not isinstance(h,str) or not HEX.fullmatch(h) for h in fs.values()):raise ValueError('发行清单不完整')
    return m

def inventory(root,skip_runtime=False,forbid=None):
    root=Path(root)
    if not root.is_dir() or root.is_symlink():raise ValueError('目录不合法')
    out={}
    for base,dirs,files in os.walk(root,followlinks=False):
        base=Path(base)
        for n in dirs+files:
            p=base/n
            if p.is_symlink():raise ValueError('拒绝符号链接')
            if forbid and forbid(p.relative_to(root).as_posix()):raise ValueError('工作区含运行环境或疑似凭据文件；先人工分离，不复制')
        if skip_runtime:dirs[:]=[n for n in dirs if n not in ('__pycache__','.pytest_cache') and not (base==root and n=='.venv')]
        for n in files:
            p=base/n
            if not p.is_file() or p.stat().st_nlink!=1:raise ValueError('拒绝非普通文件或硬链接')
            out[rel(p.relative_to(root).as_posix())]=sha(p)
    unique(out)
    return out

def verify_release(root, runtime=False):
    root=Path(root).expanduser(); f=root/'RELEASE_MANIFEST.json'
    if f.is_symlink() or not f.is_file() or f.stat().st_nlink!=1 or f.stat().st_size>4*1024**2:raise ValueError('非法清单')
    raw=f.read_bytes();m=manifest(raw); actual=inventory(root,skip_runtime=runtime)
    if actual!={**m['files'],'RELEASE_MANIFEST.json':hashlib.sha256(raw).hexdigest()}:raise ValueError('发行文件增删或哈希不一致')
    return {'version':m['version'],'files':len(actual),'manifest_sha256':sha(f),'signature_verified':False}

def stage(archive,expected,release_root):
    if not isinstance(expected,str) or not HEX.fullmatch(expected):raise ValueError('需要通过可信渠道取得的 SHA-256')
    archive=Path(archive).expanduser(); root=Path(release_root).expanduser().resolve()
    protected=(Path.home()/'.metasearch'/'v2').resolve()
    if root.is_relative_to(protected) or protected.is_relative_to(root):raise ValueError('不得将候选暂存于机构凭据或其上级目录')
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    if archive.stat().st_size>MAX_RELEASE or sha(archive)!=expected:raise ValueError('压缩包大小或 SHA-256 不符')
    with lease(root), tempfile.TemporaryDirectory(dir=root,prefix='.candidate-') as td:
        t=Path(td);src=t/'archive.zip';shutil.copyfile(archive,src)
        if sha(src)!=expected:raise ValueError('压缩包在复制期间改变')
        with zipfile.ZipFile(src) as z:
            infos=z.infolist();names=[i.filename for i in infos];unique(names)
            if not infos or len(infos)>10001 or sum(i.file_size for i in infos)>MAX_RELEASE:raise ValueError('发行包超限')
            for i in infos:
                mode=stat.S_IFMT(i.external_attr>>16)
                if i.is_dir() or mode not in (0,stat.S_IFREG) or i.flag_bits&1 or '/' not in i.filename:raise ValueError('拒绝目录条目、特殊文件或加密文件')
            prefixes={n.split('/')[0] for n in names}
            if len(prefixes)!=1:raise ValueError('须有唯一发行根目录')
            prefix=prefixes.pop()+'/'; mf=prefix+'RELEASE_MANIFEST.json'
            if mf not in names or z.getinfo(mf).file_size>4*1024**2:raise ValueError('缺少有效清单')
            m=manifest(z.read(mf));want={mf}|{prefix+n for n in m['files']}
            if set(names)!=want:raise ValueError('发行包文件清单不匹配')
            dest=root/(m['version']+'-'+expected[:12]);candidate=t/'release';candidate.mkdir()
            if dest.exists():raise FileExistsError('候选已存在，不覆盖')
            for i in infos:
                p=candidate/i.filename[len(prefix):];p.parent.mkdir(parents=True,exist_ok=True)
                with z.open(i) as inp,p.open('xb') as out:shutil.copyfileobj(inp,out)
                if i.external_attr>>16&0o111 and os.name!='nt':p.chmod(0o700)
            receipt=verify_release(candidate)
            candidate.rename(dest)
        return {**receipt,'archive_sha256':expected,'candidate':str(dest),'state':'STAGED_NOT_EXECUTED','note':'仅完整性；无签名认证、无自动安装/执行。'}

def active_counts(state,workspace):
    # Read-only: do not initialize/migrate the source DB.
    state=Path(state)
    if state.is_symlink() or not state.is_file() or state.stat().st_nlink!=1:raise ValueError('状态库须为独立普通文件')
    with closing(sqlite3.connect(state.resolve().as_uri()+'?mode=ro',uri=True,timeout=5)) as c:
        if c.execute('PRAGMA quick_check').fetchall()!=[('ok',)]:raise ValueError('状态库损坏')
        owner=c.execute("SELECT v FROM meta WHERE k='workspace'").fetchone()
        if not owner or Path(owner[0])!=Path(workspace).resolve():raise ValueError('状态库不属于工作区')
        return dict(c.execute('SELECT state,count(*) FROM jobs GROUP BY state'))

def db_digest(state):
    h=hashlib.sha256()
    with closing(sqlite3.connect(Path(state).resolve().as_uri()+'?mode=ro',uri=True,timeout=5)) as c:
        c.execute('BEGIN')
        for line in c.iterdump(): h.update(line.encode());h.update(b'\n')
    return h.hexdigest()

def quiescent(state,workspace):
    counts=active_counts(state,workspace)
    if counts.get('RUNNING',0) or counts.get('APPROVED',0):raise ValueError('存在运行中或待执行批准任务；先安全停止/取消，退出全部旧进程')
    return counts

def backup_inventory(root):
    # Refuse rather than silently omit unexpected sensitive runtime paths.
    forbidden={'profiles','browser-profile','.venv','.git','.env','storage_state.json','local_receipts','__pycache__'}
    def denied(n):return any(p.lower() in forbidden for p in n.split('/')) or Path(n).suffix.lower() in ('.cookie','.cookies','.token','.sqlite','.sqlite-wal','.sqlite-shm','.pyc')
    return inventory(root,forbid=denied)

def snapshot(workspace,state,destination):
    w0=Path(workspace).expanduser();s0=Path(state).expanduser();d0=Path(destination).expanduser()
    if any(x.is_symlink() for x in (w0,s0,d0)) or not s0.is_file() or s0.stat().st_nlink!=1:raise ValueError('备份路径及状态库须独立，不接受链接')
    w=w0.resolve();s=s0.resolve();d=d0.resolve()
    # No profile/credential directory, no in-place state modification.
    private=(Path.home()/'.metasearch').resolve()
    if d.exists() or d.is_relative_to(private) or private.is_relative_to(d) or d.is_relative_to(w) or w.is_relative_to(d) or w.is_relative_to(private) or private.is_relative_to(w) or s.is_relative_to(w):raise ValueError('备份须独立于工作区和凭据目录；状态库应在工作区之外')
    quiescent(s,w); state_before=db_digest(s); before=backup_inventory(w); total=sum((w/n).stat().st_size for n in before)+s.stat().st_size
    if total>MAX_BACKUP:raise ValueError('备份超出5 GiB，需外部授权离线备份')
    d.parent.mkdir(parents=True,exist_ok=True)
    if shutil.disk_usage(d.parent).free<total+64*1024**2:raise ValueError('备份磁盘空间不足')
    with lease(d.parent), tempfile.TemporaryDirectory(dir=d.parent,prefix='.snapshot-') as td:
        t=Path(td)/'backup';t.mkdir(mode=0o700);(t/'workspace').mkdir(mode=0o700)
        for n,h in before.items():
            p=t/'workspace'/n;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(w/n,p)
            if sha(p)!=h:raise ValueError('备份期间源文件变化')
        with closing(sqlite3.connect(s.as_uri()+'?mode=ro',uri=True,timeout=5)) as a,closing(sqlite3.connect(t/'state.sqlite')) as b:a.backup(b)
        quiescent(t/'state.sqlite',w);quiescent(s,w)
        if db_digest(t/'state.sqlite')!=state_before or db_digest(s)!=state_before:raise ValueError('备份期间状态库变化')
        if backup_inventory(w)!=before:raise ValueError('备份期间工作区变化')
        files=inventory(t);dump(t/'backup-manifest.json',{'schema':1,'at':now(),'files':files,'original_workspace':str(w),'state_sha256':files['state.sqlite']})
        if d.exists():raise FileExistsError('备份目标已存在')
        t.rename(d)
    return {'state':'BACKUP_CREATED','files':len(files),'manifest_sha256':sha(d/'backup-manifest.json'),'note':'本地敏感数据；不上传。不含外部Profile/凭据库；需退出所有旧进程，检查非协作写入。'}

def verify_backup(path):
    p=Path(path).expanduser();f=p/'backup-manifest.json'
    if p.is_symlink() or f.is_symlink() or not f.is_file() or f.stat().st_nlink!=1 or f.stat().st_size>4*1024**2:raise ValueError('备份清单文件异常')
    raw=f.read_bytes();m=json_unique(raw)
    if not isinstance(m,dict) or type(m.get('schema')) is not int or m.get('schema')!=1 or not isinstance(m.get('files'),dict) or not isinstance(m.get('original_workspace'),str):raise ValueError('备份清单无效')
    fs=m['files'];unique(fs)
    if 'state.sqlite' not in fs or any(n!='state.sqlite' and not n.startswith('workspace/') for n in fs) or any(not isinstance(h,str) or not HEX.fullmatch(h) for h in fs.values()):raise ValueError('备份文件清单无效')
    if inventory(p)!={**fs,'backup-manifest.json':hashlib.sha256(raw).hexdigest()} or m.get('state_sha256')!=fs['state.sqlite']:raise ValueError('备份文件变化')
    quiescent(p/'state.sqlite',m['original_workspace'])
    return {'state':'BACKUP_VERIFIED','files':len(fs),'manifest_sha256':sha(f),'restore':'INSPECTION_ONLY'}

def restore_copy(path,destination):
    p=Path(path).expanduser().resolve();d=Path(destination).expanduser().resolve()
    if d.exists() or d.is_relative_to(p) or p.is_relative_to(d):raise ValueError('恢复只能到新的独立目录')
    expected=verify_backup(p)
    original=Path(json_unique((p/'backup-manifest.json').read_bytes())['original_workspace']).resolve();protected=(Path.home()/'.metasearch').resolve()
    if d.is_relative_to(original) or original.is_relative_to(d) or d.is_relative_to(protected) or protected.is_relative_to(d):raise ValueError('恢复目录须与原工作区及凭据目录隔离')
    d.parent.mkdir(parents=True,exist_ok=True)
    with lease(d.parent),tempfile.TemporaryDirectory(dir=d.parent,prefix='.restore-') as td:
        t=Path(td)/'restore';shutil.copytree(p,t)
        if verify_backup(t)!=expected:raise ValueError('恢复复制期间备份变化')
        if d.exists():raise FileExistsError('不覆盖已有目录')
        t.rename(d)
    return {'state':'RESTORED_COPY_REVIEW_REQUIRED','files':expected['files'],'note':'仅隔离核查副本；状态库仍绑定原工作区，不能自动替换生产数据或恢复审批。'}

def host_check(host,location):
    import sys, platform, importlib.metadata
    if host not in ('workbuddy','openclaw','codex','claude-code','terminal') or location not in ('local','cloud','unknown'):raise ValueError('无效宿主或位置')
    deps={}
    for n in ('requests','playwright','numpy','scipy','statsmodels','mcp','keyring'):
        try:deps[n]=importlib.metadata.version(n)
        except importlib.metadata.PackageNotFoundError:deps[n]=None
    return {'host_operator_selected':host,'location_operator_selected':location,'python':platform.python_version(),'os':platform.system(),'dependencies':deps,'Rscript_available':bool(shutil.which('Rscript')),'terminal_interactive':sys.stdin.isatty() and sys.stdout.isatty(),'institution_execution':'LOCAL_REVIEW_REQUIRED' if location=='local' else 'FILE_HANDOFF_ONLY','host_integration':'NOT_VERIFIED','network':'NOT_TESTED','note':'仅本进程环境观察，不证明宿主权限、GUI、VPN、R 包或实际登录。'}
