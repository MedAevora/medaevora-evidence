"""Constrained learning: allowlisted task observations, draft-only locator repairs,
static inert HTML fixtures, optimistic version checks, explicit local approval.
No model-generated code execution or automatic dependency installation.
"""
import copy, hashlib, json, re, time
from html.parser import HTMLParser
from pathlib import Path
from ..core import read,dump,sha,now
from ..catalog import DB
from ..access import approve
from ..v3.store import digest,ident,DONE
from .guide import instruction

STATES=DONE|{'INCOMPLETE','BLOCKED','STALE','FAILED','INTERRUPTED','CANCELLED'}

def learn(st):
    with st.tx() as c:
        c.execute('CREATE TABLE IF NOT EXISTS v4_experience(job TEXT PRIMARY KEY, db TEXT NOT NULL, channel TEXT NOT NULL, state TEXT NOT NULL, observed TEXT NOT NULL)')
        for r in c.execute('SELECT id,db,channel,state,updated FROM jobs').fetchall():
            if r['db'] in DB and r['channel'] in ('api','browser','import') and r['state'] in STATES:
                c.execute('INSERT OR IGNORE INTO v4_experience VALUES(?,?,?,?,?)',(r['id'],r['db'],r['channel'],r['state'],r['updated']))
        rows=[dict(r) for r in c.execute('SELECT db,channel,state,COUNT(*) AS n,MAX(observed) AS last FROM v4_experience GROUP BY db,channel,state ORDER BY db,channel,state')]
    return {'observations':sum(r['n'] for r in rows),'statistics':rows,'recommendations':[{'database':r['db'],'channel':r['channel'],'count':r['n'],'guidance':instruction(r['state'])} for r in rows if r['state'] not in DONE|{'CANCELLED'}],'note':'仅保存任务 ID、数据库、通道、终态及时间；历史成功不等于现时授权。'}

class Fixture(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.elements=[]
    def handle_starttag(self,tag,attrs):self.elements.append((tag,dict(attrs)))

# Allow just simple literal ID or test-id selectors; no arbitrary CSS, URLs or scripts.
ID=re.compile(r'#[A-Za-z][A-Za-z0-9_-]{0,80}\Z')
TESTID=re.compile(r'\[data-testid="([A-Za-z][A-Za-z0-9_-]{0,80})"\]\Z')

def matches(fixture,sel):
    if ID.fullmatch(sel):key,val='id',sel[1:]
    elif m:=TESTID.fullmatch(sel):key,val='data-testid',m.group(1)
    else:raise ValueError('候选仅允许简单 #id 或 data-testid 定位器')
    return [(tag,a) for tag,a in fixture.elements if a.get(key)==val]

def version_dir(st,p,db):
    if db not in DB:raise ValueError('未知数据库')
    x=p/'v4'/'evolution'/db;x.mkdir(parents=True,exist_ok=True);return x

def propose(st,project,db,index,selector,fixture_path):
    p=st.path(project); f=p/'recipes'/f'{db}.json'; base=read(f)
    if base.get('database')!=db or not isinstance(base.get('steps'),list) or type(index) is not int or not 0<=index<len(base['steps']):raise ValueError('无效 Recipe/步骤')
    old=base['steps'][index]; action=old.get('action')
    if action not in ('click','fill','press','select','check','assert_text','count','download') or old.get('frame') or 'nth' in old:raise ValueError('仅支持顶层无 frame/nth 的定位步骤')
    path=Path(fixture_path)
    if not path.is_file() or path.is_symlink() or path.stat().st_size>1024*1024:raise ValueError('离线夹具异常或过大')
    with path.open('rb') as fp:raw=fp.read(1024*1024+1)
    if len(raw)>1024*1024:raise ValueError('离线夹具过大')
    parser=Fixture();parser.feed(raw.decode('utf-8'));hits=matches(parser,selector)
    if len(hits)!=1:raise ValueError('夹具须唯一匹配候选定位器')
    tag,attrs=hits[0]
    if attrs.get('type','').lower() in ('password','hidden','file') or 'disabled' in attrs or 'hidden' in attrs:raise ValueError('不允许认证、隐藏或文件控件')
    if action=='fill' and (tag not in ('input','textarea') or old.get('value')!='${QUERY}'):raise ValueError('仅允许检索式输入框修复')
    if action=='select' and tag!='select':raise ValueError('select 控件类型不匹配')
    if action=='check' and (tag!='input' or attrs.get('type') not in ('checkbox','radio')):raise ValueError('check 控件类型不匹配')
    # Never store HTML or arbitrary page contents. Preserve everything except locator + verification flags.
    candidate=copy.deepcopy(base); step=candidate['steps'][index]
    for key in ('selector','role','name','label','text'):step.pop(key,None)
    step['selector']=selector
    candidate.update(verified=False,verified_by='',all_export_scope_verified=False)
    envelope={'db':db,'base_sha256':sha(f),'step_index':index,'fixture_sha256':hashlib.sha256(raw).hexdigest(),'fixture_check':'UNIQUE_STATIC_MATCH','candidate':candidate,'state':'DRAFT_REQUIRES_LIVE_VALIDATION'}
    cid=digest(envelope);dest=version_dir(st,p,db)/f'{cid}.json'
    if not dest.exists():dump(dest,envelope)
    return {'candidate_id':cid,'state':envelope['state'],'note':'静态唯一匹配并不证明页面功能正确；未执行网页或原生检索。'}

def load_candidate(st,project,db,cid):
    if not re.fullmatch('[0-9a-f]{64}',cid):raise ValueError('候选 ID 无效')
    p=st.path(project); d=version_dir(st,p,db); obj=read(d/f'{cid}.json')
    if digest(obj)!=cid or obj.get('db')!=db or obj.get('state')!='DRAFT_REQUIRES_LIVE_VALIDATION':raise ValueError('候选被修改')
    return p,d,obj

def publish_draft(st,project,db,cid):
    p,d,obj=load_candidate(st,project,db,cid);f=p/'recipes'/f'{db}.json'
    approve('仅发布未验证 Recipe 草案，原任务将失效；正式使用前须人工真实校准。确认已停止所有 worker、浏览器和待执行任务')
    with st.tx() as c:
        if c.execute("SELECT 1 FROM jobs WHERE project=? AND db=? AND state IN ('RUNNING','APPROVED')",(project,db)).fetchone():raise ValueError('先取消待执行任务并停止运行中的任务')
        if sha(f)!=obj['base_sha256']:raise ValueError('原 Recipe 已改变，重新提出候选')
        old=read(f); new=copy.deepcopy(obj['candidate']); i=obj['step_index']; expected=copy.deepcopy(old)
        for k in ('selector','role','name','label','text'):expected['steps'][i].pop(k,None)
        expected['steps'][i]['selector']=new['steps'][i]['selector'];expected.update(verified=False,verified_by='',all_export_scope_verified=False)
        if new!=expected or not (ID.fullmatch(new['steps'][i]['selector']) or TESTID.fullmatch(new['steps'][i]['selector'])):raise ValueError('候选包含非定位器变更')
        backup=d/('backup-'+digest(old)+'.json');dump(backup,old);dump(f,new)
        st.event(c,None,'V4_DRAFT_PUBLISHED',{'db':db,'candidate_id':cid,'backup_id':digest(old)})
    return {'status':'DRAFT_PUBLISHED_REVALIDATION_REQUIRED','backup_id':digest(old)}

def rollback(st,project,db,backup_id):
    if not re.fullmatch('[0-9a-f]{64}',backup_id):raise ValueError('备份 ID 无效')
    p=st.path(project);d=version_dir(st,p,db);obj=read(d/('backup-'+backup_id+'.json'))
    if digest(obj)!=backup_id or obj.get('database')!=db:raise ValueError('备份不匹配')
    approve('回滚为未验证草案；先停止所有相关任务及浏览器，回滚后重新校准')
    with st.tx() as c:
        if c.execute("SELECT 1 FROM jobs WHERE project=? AND db=? AND state IN ('RUNNING','APPROVED')",(project,db)).fetchone():raise ValueError('存在运行中或已批准任务')
        f=p/'recipes'/f'{db}.json';old=read(f);dump(d/('backup-'+digest(old)+'.json'),old)
        obj.update(verified=False,verified_by='',all_export_scope_verified=False);dump(f,obj);st.event(c,None,'V4_DRAFT_ROLLED_BACK',{'db':db,'backup_id':backup_id})
    return {'status':'DRAFT_ROLLED_BACK_REVALIDATION_REQUIRED'}
