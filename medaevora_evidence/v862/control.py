"""No remote execution, authentication bypass, or automatic restart."""
import json,uuid
from ..v3.store import ident,digest
from ..catalog import DB
from ..count_integrity import read_snapshot
from ..v861.recovery import diagnose,job_lease
from ..v86.deployment import save_new
from contextlib import ExitStack

FIELDS={'version','id','project','database','snapshot'}

def handoff_export(st,project,db,out):
    x={'version':1,'id':uuid.uuid4().hex,'project':project,'database':db,'snapshot':st.snapshot(project,db)}
    save_new(out,x)
    return {'state':'PROPOSAL_ONLY','id':x['id'],'sha256':digest(x),'note':'仅包含项目/数据库标识和审批哈希；不包含查询、凭据、网址或命令。分享前核实项目名称。'}

def handoff_import(st,path):
    x=read_snapshot(path)
    if not isinstance(x,dict) or set(x)!=FIELDS or type(x['version']) is not int or x['version']!=1 or x['database'] not in DB or not isinstance(x['snapshot'],dict):raise ValueError('交接文件不符合严格 schema')
    ident(x['id']);ident(x['project'])
    j=st.propose(x['project'],x['database'],expected=x['snapshot'],handoff=(x['id'],digest(x)))
    return {'state':'PROPOSED','job':j,'requires_local_approval':True}

def status(st,jid):
    x=diagnose(st,jid);x['stop_request']=st.stop_request(jid)
    if x['stop_request'] and x['state']=='RUNNING':x['next_step']='已请求合作式停止；等待原进程自然退出。不要删锁、重新提交或重复登录。'
    return x

def browser_handoff(st,jid):
    # Check both locks; keep them during manual login. No brake reset or retry.
    with ExitStack() as stack:
        for role in ('worker','child'):stack.enter_context(job_lease(st,jid,role))
        r=st.row(jid)
        if r['state'] not in ('BLOCKED','INTERRUPTED','FAILED','INCOMPLETE') or r['channel']!='browser':raise ValueError('仅已结束的浏览器异常任务可人工接管')
        from ..v85.sessions import login
        from ..access import approve
        p=st.policy(r['db']);before=json.loads(r['body'])
        if st.snapshot(r['project'],r['db'])!=before:raise ValueError('授权或策略已变化；请使用专用登录向导重新配置')
        approve('确认原浏览器及子进程均已退出；打开同一机构专用可见浏览器，由本人处理登录或验证。不会自动恢复任务。')
        login(p['provider'])
    return {'state':'MANUAL_LOGIN_ATTEMPTED','job':jid,'current_login':'UNVERIFIED','next_step':'本人核验会话、许可和熔断等待时间；重新审批整库任务。'}
