"""Durable local job queue. SQLite serializes claims and resource reservations.
Only a trusted local operator may authorize policy, approve or recover jobs.
"""
import math, contextlib, datetime as dt, hashlib, json, os, re, sqlite3, time, uuid
from pathlib import Path
from ..catalog import DB
from ..core import authorized, read, sha, now
from ..access import get_provider

DONE={'COMPLETE','ZERO_CONFIRMED'}
DEFAULT_INTERVAL={'pubmed':0.4,'embase':1.0,'scopus':1.0,'wos':1.0}
RESOURCE_INTERVAL={'pubmed':.4,'elsevier':1.,'wos':1.,'browser':1.5,'clinicaltrials':1.,'epmc':1.,'mesh':1.}

def finite_number(x):return type(x) in (int,float) and math.isfinite(x)
def strict_json(raw):
    from ..parsers import json_pairs,reject_constant
    return json.loads(raw,object_pairs_hook=json_pairs,parse_constant=reject_constant)
def resource_name(name,global_ok=False):
    if not isinstance(name,str) or (name not in RESOURCE_INTERVAL and not (global_ok and name=='global')):raise ValueError('未知访问资源')
    return name

def ident(s):
    if not isinstance(s,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',s): raise ValueError('无效 ID：须为 1–64 个 ASCII 字母、数字、下划线或连字符；受管命令只传工作区内的纯 ID，不传路径')
    return s

def digest(x): return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def resource(db,channel):
    if channel=='browser': return 'browser' # conservative, one shared browser slot
    return 'elsevier' if db in ('embase','scopus') else db

class Store:
    def __init__(self,workspace,state=None):
        self.workspace=Path(workspace).expanduser().resolve()
        if not self.workspace.is_dir(): raise ValueError('工作区不存在')
        raw_state=Path(state or Path.home()/'.metasearch'/'v3'/('state-'+digest(str(self.workspace))[:16]+'.sqlite')).expanduser()
        if raw_state.is_symlink():raise ValueError('状态库不能为符号链接')
        self.state=raw_state.resolve()
        self.state.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        with self.tx() as c:
            schema='''CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS policies(db TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,project TEXT NOT NULL,db TEXT NOT NULL,channel TEXT NOT NULL,resource TEXT NOT NULL,body TEXT NOT NULL,state TEXT NOT NULL,created TEXT NOT NULL,updated TEXT NOT NULL,result TEXT,prior TEXT);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT,at TEXT NOT NULL,job TEXT,kind TEXT NOT NULL,detail TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS stop_requests(job TEXT PRIMARY KEY, action TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS handoff_receipts(id TEXT PRIMARY KEY, body_sha TEXT NOT NULL, job TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS buckets(name TEXT PRIMARY KEY,next REAL NOT NULL,blocked REAL NOT NULL DEFAULT 0,reason TEXT NOT NULL DEFAULT '');'''
            for statement in schema.split(';'):
                if statement.strip():c.execute(statement)
            old=c.execute('SELECT v FROM meta WHERE k=?',('workspace',)).fetchone()
            if old and old[0]!=str(self.workspace): raise ValueError('状态库属于另一工作区')
            c.execute('INSERT OR IGNORE INTO meta VALUES(?,?)',('workspace',str(self.workspace)))
        if os.name!='nt': self.state.chmod(0o600)
    @contextlib.contextmanager
    def tx(self):
        c=sqlite3.connect(self.state,timeout=20,isolation_level=None); c.row_factory=sqlite3.Row
        try:
            c.execute('BEGIN IMMEDIATE'); yield c; c.commit()
        except BaseException: c.rollback(); raise
        finally: c.close()
    def path(self,name):
        raw=self.workspace/ident(name)
        if raw.is_symlink(): raise ValueError('项目不能是指向另一项目的符号链接')
        p=raw.resolve()
        if p.parent!=self.workspace or not p.is_dir(): raise ValueError('项目不在工作区')
        return p
    def event(self,c,job,kind,detail=None):
        c.execute('INSERT INTO events(at,job,kind,detail) VALUES(?,?,?,?)',(now(),job,kind,json.dumps(detail or {},ensure_ascii=False)))
    def policy(self,db):
        with self.tx() as c: row=c.execute('SELECT body FROM policies WHERE db=?',(db,)).fetchone()
        if not row: raise ValueError('数据库尚未配置本地授权策略')
        x=strict_json(row[0]); self.check_policy(x)
        if x['db']!=db:raise ValueError('授权策略数据库错配')
        return x
    @staticmethod
    def check_policy(x):
        from ..protocol import text
        if not isinstance(x,dict) or x.get('permitted') is not True:raise ValueError('授权策略未启用')
        db=x.get('db');channel=x.get('channel');provider=x.get('provider');interval=x.get('interval')
        if not isinstance(db,str) or db not in DB or channel not in ('api','browser'):raise ValueError('无效数据库/通道')
        if not text(x.get('basis')) or not text(x.get('operator')):raise ValueError('记录实际许可依据与操作者')
        if not isinstance(x.get('expires'),str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',x['expires']) or dt.date.fromisoformat(x['expires'])<dt.date.today():raise ValueError('授权策略未启用或已过期')
        if not finite_number(interval) or not max(DEFAULT_INTERVAL.get(db,1.),1.5 if channel=='browser' else .1)<=interval<=3600:raise ValueError('间隔低于保守下限或超出范围')
        if channel=='api' and (DB[db][2]!='api' or provider is not None):raise ValueError('仅支持已实现原生 API；不混用机构浏览器')
        if channel=='browser':
            if not isinstance(provider,str) or not provider:raise ValueError('浏览器必须绑定本地机构授权')
            cfg=get_provider(provider)
            if cfg.get('automation') is not True or not cfg.get('origins'):raise ValueError('机构未明确允许自动化或无域名白名单')
    def set_policy(self,db,channel,provider,interval,expires,basis,operator):
        x=dict(db=db,channel=channel,provider=provider,interval=interval,expires=expires,basis=basis,operator=operator,permitted=True,at=now())
        self.check_policy(x)
        with self.tx() as c:
            c.execute('INSERT OR REPLACE INTO policies VALUES(?,?)',(db,json.dumps(x,ensure_ascii=False))); self.event(c,None,'POLICY_CHANGED',{'db':db})
        return x
    def revoke(self,db):
        if db not in DB: raise ValueError('未知数据库')
        with self.tx() as c:
            c.execute('DELETE FROM policies WHERE db=?',(db,)); self.event(c,None,'POLICY_REVOKED',{'db':db})
    def snapshot(self,name,db):
        if db not in DB: raise ValueError('未知数据库')
        from ..count_integrity import read_snapshot
        p=self.path(name); sf=p/'strategies'/f'{db}.json'; before=sha(sf); s=read_snapshot(sf); ch=s['channel']; s=authorized(p,db,ch)
        if sha(sf)!=before:raise ValueError('策略在快照生成期间改变')
        policy=self.policy(db)
        if ch!=policy['channel']: raise ValueError('策略通道与本地许可不同')
        x={'project':name,'db':db,'channel':ch,'policy_sha':digest(policy),'protocol_sha':s['protocol_sha256'],'strategy_sha':before}
        if ch=='browser':
            f=p/'recipes'/f'{db}.json'; r=read_snapshot(f); cfg=get_provider(policy['provider'])
            if not cfg.get('automation') or not cfg.get('origins') or r.get('verified') is not True or not isinstance(r.get('verified_by'),str) or not r['verified_by'].strip() or r.get('strategy_sha256')!=x['strategy_sha']: raise ValueError('机构许可或 recipe 校准无效')
            x.update(recipe_sha=sha(f),provider_sha=digest(cfg))
        return x
    def propose(self,name,db,prior=None,*,expected=None,handoff=None):
        body=self.snapshot(name,db)
        if expected is not None and body!=expected: raise ValueError("本地审批快照与交接文件不一致")
        jid=uuid.uuid4().hex; res=resource(db,body['channel']); t=now()
        with self.tx() as c:
            if handoff:
                hid,hsh=handoff
                if c.execute('SELECT 1 FROM handoff_receipts WHERE id=?',(ident(hid),)).fetchone(): raise ValueError('交接编号已使用；请查看原任务，不重复导入')
            old=c.execute("SELECT id,body FROM jobs WHERE project=? AND db=? AND state IN ('PROPOSED','APPROVED','RUNNING')",(name,db)).fetchone()
            if old:
                if strict_json(old['body'])!=body: raise ValueError('存在不同版本未结束任务；先取消旧任务')
                if handoff: raise ValueError('已有活动任务；请使用原任务，不重复导入')
                return old['id']
            c.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?,?,?)',(jid,name,db,body['channel'],res,json.dumps(body), 'PROPOSED',t,t,None,prior)); self.event(c,jid,'PROPOSED')
            if handoff: c.execute('INSERT INTO handoff_receipts VALUES(?,?,?)',(hid,hsh,jid)); self.event(c,jid,'HANDOFF_IMPORTED')
        return jid
    def row(self,jid):
        with self.tx() as c: r=c.execute('SELECT * FROM jobs WHERE id=?',(ident(jid),)).fetchone()
        if not r: raise ValueError('任务不存在')
        return dict(r)
    def approve(self,jid):
        r=self.row(jid); body=strict_json(r['body'])
        if self.snapshot(r['project'],r['db'])!=body: raise ValueError('方案、许可或 recipe 已变化')
        with self.tx() as c:
            if c.execute("UPDATE jobs SET state='APPROVED',updated=? WHERE id=? AND state='PROPOSED'",(now(),jid)).rowcount!=1: raise ValueError('任务不可审批')
            self.event(c,jid,'APPROVED')
    def cancel(self,jid):
        with self.tx() as c:
            if c.execute("UPDATE jobs SET state='CANCELLED',updated=? WHERE id=? AND state IN ('PROPOSED','APPROVED')",(now(),ident(jid))).rowcount!=1: raise ValueError('只能取消尚未运行的任务')
            self.event(c,jid,'CANCELLED')
    def claim(self):
        with self.tx() as c:
            r=c.execute("""SELECT j.* FROM jobs j WHERE j.state='APPROVED' AND NOT EXISTS(SELECT 1 FROM jobs a WHERE a.state='RUNNING' AND (a.resource=j.resource OR (a.project=j.project AND a.db=j.db))) AND NOT EXISTS(SELECT 1 FROM buckets b WHERE b.name IN (j.resource,'global') AND b.reason<>'') ORDER BY j.created LIMIT 1""",()).fetchone()
            if not r: return None
            c.execute("UPDATE jobs SET state='RUNNING',updated=? WHERE id=?",(now(),r['id'])); self.event(c,r['id'],'CLAIMED'); return dict(r)
    def request_stop(self,jid,action):
        if action not in ('pause','cancel'): raise ValueError('无效停止类型')
        with self.tx() as c:
            r=c.execute('SELECT state FROM jobs WHERE id=?',(ident(jid),)).fetchone()
            if not r or r['state']!='RUNNING': raise ValueError('仅运行中任务可请求停止；未启动任务用 cancel')
            old=c.execute('SELECT action FROM stop_requests WHERE job=?',(jid,)).fetchone()
            if old and old['action']!=action: raise ValueError('已有停止请求，不可覆盖')
            if not old:
                c.execute('INSERT INTO stop_requests VALUES(?,?,?)',(jid,action,now())); self.event(c,jid,'STOP_REQUESTED',{'action':action})
        return {'id':jid,'state':'STOP_REQUESTED','action':action,'note':'合作式停止；当前请求可能尚在执行，不代表进程已经退出。'}
    def stop_request(self,jid):
        with self.tx() as c: r=c.execute('SELECT action FROM stop_requests WHERE job=?',(ident(jid),)).fetchone()
        return r['action'] if r else None
    def finish(self,jid,state,result):
        if state not in ('COMPLETE','ZERO_CONFIRMED','INCOMPLETE','BLOCKED','STALE','FAILED','INTERRUPTED'): raise ValueError('无效终态')
        with self.tx() as c:
            stop=c.execute('SELECT action FROM stop_requests WHERE job=?',(ident(jid),)).fetchone()
            if stop and state!='BLOCKED':
                state='INTERRUPTED'; result={'reason':'operator_stop_requested','action':stop['action'],'publication':'UNPUBLISHED'}
            if state in DONE and c.execute("SELECT 1 FROM buckets b JOIN jobs j ON j.id=? WHERE b.name IN (j.resource,'global') AND b.reason<>''",(jid,)).fetchone():
                state='BLOCKED';result={'reason':'final_brake_active'}
            if c.execute("UPDATE jobs SET state=?,result=?,updated=? WHERE id=? AND state='RUNNING'",(state,json.dumps(result,ensure_ascii=False),now(),ident(jid))).rowcount!=1: raise ValueError('任务不在运行状态')
            self.event(c,jid,state,result)
        return state
    def retry(self,jid):
        r=self.row(jid)
        if r['state'] not in ('INCOMPLETE','BLOCKED','STALE','FAILED','INTERRUPTED','CANCELLED'): raise ValueError('仅失败/中断/取消任务可重新提出')
        return self.propose(r['project'],r['db'],jid)
    def list(self):
        with self.tx() as c:
            jobs=[dict(r) for r in c.execute('SELECT id,project,db,channel,state,created,updated,result,prior FROM jobs ORDER BY created DESC LIMIT 500')]
            policies=[{k:v for k,v in json.loads(r[0]).items() if k not in ('basis','operator')} for r in c.execute('SELECT body FROM policies')]
            brakes=[dict(r) for r in c.execute('SELECT name,blocked,reason FROM buckets WHERE blocked>0')]
        return {'jobs':jobs,'policies':policies,'brakes':brakes,'databases':list(DB)}
    def events(self):
        with self.tx() as c: return [dict(r) for r in c.execute('SELECT * FROM events ORDER BY id DESC LIMIT 500')]
    def reserve(self,name,interval):
        # single durable spacing reservation; global bucket and service bucket
        resource_name(name)
        if not finite_number(interval) or not RESOURCE_INTERVAL[name]<=interval<=3600:raise ValueError('无效访问间隔')
        with self.tx() as c:
            t=time.time(); rows={r['name']:r for r in c.execute('SELECT * FROM buckets WHERE name IN (?,?)',('global',name))}
            if any(r['reason'] for r in rows.values()): raise PermissionError('访问熔断，需本地处理')
            start=max([t]+[r['next'] for r in rows.values()]);
            if start-t>120: raise PermissionError('请求队列过长，暂停任务')
            for key,delta in [('global',0.4),(name,interval)]:
                c.execute('INSERT INTO buckets(name,next) VALUES(?,?) ON CONFLICT(name) DO UPDATE SET next=excluded.next',(key,start+delta))
        time.sleep(max(0,start-time.time()))
        with self.tx() as c:
            if c.execute('SELECT 1 FROM buckets WHERE name IN (?,?) AND reason<>? ',('global',name,'')).fetchone(): raise PermissionError('访问熔断，需本地处理')
    def block(self,name,seconds,reason):
        resource_name(name,True)
        if not finite_number(seconds) or seconds<0 or not isinstance(reason,str) or not reason.strip():raise ValueError('无效熔断参数')
        with self.tx() as c:
            c.execute('INSERT INTO buckets(name,next,blocked,reason) VALUES(?,?,?,?) ON CONFLICT(name) DO UPDATE SET blocked=max(blocked,excluded.blocked),reason=CASE WHEN buckets.blocked>excluded.blocked AND length(buckets.reason)>0 THEN buckets.reason ELSE excluded.reason END',(name,0,time.time()+seconds,reason)); self.event(c,None,'CIRCUIT_OPEN',{'resource':name,'reason':reason})
    def clear(self,name):
        # Respect Retry-After and minimum hold even on local request.
        resource_name(name,True)
        with self.tx() as c:
            if c.execute("SELECT 1 FROM jobs WHERE state='RUNNING' AND (?='global' OR resource=?)",(name,name)).fetchone():raise ValueError('运行中任务存在，禁止复位熔断')
            r=c.execute('SELECT blocked FROM buckets WHERE name=?',(name,)).fetchone()
            if r and r[0]>time.time(): raise ValueError('服务端等待时间尚未结束')
            c.execute('UPDATE buckets SET blocked=0,reason=? WHERE name=?',('',name)); self.event(c,None,'CIRCUIT_RESET',{'resource':name})
