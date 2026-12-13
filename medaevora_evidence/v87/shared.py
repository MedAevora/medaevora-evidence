"""Conservative per-OS-user guard for pilot-managed workers across workspaces.
Not a distributed quota manager. No credentials, URLs, or queries stored.
"""
import os, sqlite3, time, math, stat
from pathlib import Path
from contextlib import contextmanager, closing
from ..session import lease, ProfileBusy

RESOURCES={'global','pubmed','elsevier','wos','browser'}
FLAG='METASEARCH_V87_MANAGED'

def enabled(): return os.getenv(FLAG)=='1'
def root():
    base=Path.home()/'.metasearch';p=base/'v87-shared'
    for d in (base,p):
        if d.is_symlink():raise ValueError('共享调度目录异常')
        d.mkdir(parents=True,exist_ok=True,mode=0o700)
        if not d.is_dir() or d.is_symlink():raise ValueError('共享调度目录异常')
    return p

@contextmanager
def slot(role):
    if role not in ('worker','child'):raise ValueError('invalid slot')
    p=root()/role;p.mkdir(mode=0o700,exist_ok=True)
    if p.is_symlink():raise ValueError('共享锁目录异常')
    with lease(p):yield

@contextmanager
def worker():
    with slot('worker'):
        # A child can outlive a killed parent. Refuse to start until it exits.
        with slot('child'):pass
        old=os.environ.get(FLAG);os.environ[FLAG]='1'
        try:yield
        finally:
            if old is None:os.environ.pop(FLAG,None)
            else:os.environ[FLAG]=old

@contextmanager
def tx():
    f=root()/'quota.sqlite'
    for p in (f,*(f.with_name(f.name+x) for x in ('-wal','-shm','-journal'))):
        if p.is_symlink():raise ValueError('共享状态库异常')
        if p.exists():
            st=p.stat()
            if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or (os.name!='nt' and st.st_uid!=os.getuid()):raise ValueError('共享状态库异常')
    with closing(sqlite3.connect(f,timeout=10,isolation_level=None)) as c:
        if os.name!='nt':f.chmod(0o600)
        c.execute('BEGIN IMMEDIATE')
        try:
            c.execute('CREATE TABLE IF NOT EXISTS buckets(name TEXT PRIMARY KEY, next REAL NOT NULL, blocked REAL NOT NULL, reason TEXT NOT NULL)')
            yield c;c.commit()
        except BaseException:c.rollback();raise

def key(name):
    if name not in RESOURCES:raise ValueError('未知共享资源')
    return name

def blocked(name):
    with tx() as c:return bool(c.execute("SELECT 1 FROM buckets WHERE name IN (?, 'global') AND reason<>''",(key(name),)).fetchone())

def reserve(name,interval):
    key(name)
    if name=='global' or type(interval) not in (int,float) or not math.isfinite(interval) or not {'pubmed':.4,'elsevier':1.,'wos':1.,'browser':1.5}[name]<=interval<=3600:raise ValueError('无效共享间隔')
    with tx() as c:
        rows=c.execute("SELECT next,reason FROM buckets WHERE name IN (?, 'global')",(name,)).fetchall();t=time.time()
        if any(r[1] for r in rows):raise PermissionError('跨工作区访问熔断；请本人核实原因')
        start=max([t]+[r[0] for r in rows]);delay=start-t
        if delay>120:raise PermissionError('共享配额等待过长；保留任务，稍后重新审批')
        for n,d in [('global',1.0),(name,interval)]:
            c.execute("INSERT INTO buckets VALUES(?,?,0,'') ON CONFLICT(name) DO UPDATE SET next=excluded.next",(n,start+d))
    time.sleep(max(0,delay))
    if blocked(name):raise PermissionError('跨工作区访问熔断')

def block(name,seconds,reason):
    key(name)
    if type(seconds) not in (int,float) or not math.isfinite(seconds) or seconds<0 or not isinstance(reason,str) or not reason.strip():raise ValueError('invalid hold')
    if reason not in ('HTTP_401','HTTP_403','HTTP_429','ACCESS_REQUIRED','WORKER_TIMEOUT_VERIFY_ORPHAN','MANAGED_ACCESS_FAILURE'):reason='MANAGED_ACCESS_FAILURE'
    with tx() as c:c.execute("INSERT INTO buckets VALUES(?,0,?,?) ON CONFLICT(name) DO UPDATE SET blocked=max(blocked,excluded.blocked),reason=CASE WHEN blocked>excluded.blocked AND reason<>'' THEN reason ELSE excluded.reason END",(name,time.time()+seconds,reason))

def status():
    if not (Path.home()/'.metasearch'/'v87-shared'/'quota.sqlite').exists():return {'brakes':[],'state':'NOT_INITIALIZED'}
    with tx() as c:rows=c.execute("SELECT name,blocked,reason FROM buckets WHERE reason<>'' ORDER BY name").fetchall()
    return {'brakes':[{'resource':n,'wait_seconds':max(0,math.ceil(b-time.time())),'reason':r} for n,b,r in rows],'state':'OBSERVED','scope':'same OS user, managed V3 pilot worker only'}

def clear(name):
    # No reset while a managed worker or child is active.
    with slot('worker'),slot('child'),tx() as c:
        r=c.execute('SELECT blocked FROM buckets WHERE name=?',(key(name),)).fetchone()
        if r and r[0]>time.time():raise ValueError('服务端等待时间未结束')
        c.execute("UPDATE buckets SET blocked=0,reason='' WHERE name=?",(name,))
