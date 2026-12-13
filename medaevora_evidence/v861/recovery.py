"""Local recovery controls. No network, no automatic approval or process killing."""
from contextlib import contextmanager, ExitStack
from pathlib import Path
from ..session import lease, ProfileBusy
from ..v3.store import ident

@contextmanager
def job_lease(st, jid, role):
    if role not in ('worker','child'): raise ValueError('invalid job lock role')
    p=st.state.parent/(st.state.name+'.locks')/ident(jid)/role
    p.mkdir(parents=True,exist_ok=True,mode=0o700)
    with lease(p): yield

@contextmanager
def execution(st,jid,role):
    with job_lease(st,jid,role):
        if st.row(jid)['state']!='RUNNING': raise ValueError('任务不再处于运行状态，拒绝启动旧任务')
        yield

def recover(st,jid):
    # Caller must explicitly confirm orphan processes stopped, including pre-upgrade workers.
    # Acquire in fixed order; locks only describe this version's cooperative processes.
    with ExitStack() as stack:
        for role in ('worker','child'): stack.enter_context(job_lease(st,jid,role))
        r=st.row(jid)
        if r['state']!='RUNNING': raise ValueError('仅 RUNNING 任务可标记中断')
        # Preserve previous longer Retry-After; never clear a brake during recovery.
        st.block(r['resource'],60,'RECOVERY_VERIFY_ORPHAN')
        st.finish(jid,'INTERRUPTED',{'reason':'operator confirmed orphan stopped; whole new search required'})
    return {'id':jid,'state':'INTERRUPTED','requires_new_approval':True,'brake_retained':True}

GUIDE={
 'RUNNING':('运行中或异常退出','先停止原执行器并确认子进程及浏览器均已退出；不可删除锁文件。只有本人确认后才可标记中断。'),
 'APPROVED':('已批准、等待执行','检查任务资源是否被占用、是否熔断。不要重复提交。'),
 'PROPOSED':('等待审批','核对研究协议、检索式、机构许可，再由本人审批。'),
 'INTERRUPTED':('任务中断','保留旧文件，不拼接旧分页；检查孤立进程、网络和磁盘，处理熔断后重新提出并审批整库检索。'),
 'BLOCKED':('访问暂停','查明认证、订阅、验证或配额原因。仅在原专用可见浏览器由本人处理验证，遵守等待时间；重新核验后审批新任务。'),
 'STALE':('审批依据已改变','复核新协议、检索式、许可及网页配置，重新审批。'),
 'FAILED':('执行失败','先做离线自检，检查浏览器绑定、依赖、磁盘、API 配置与执行环境。'),
 'INCOMPLETE':('结果未完整验证','核对实际命中数、原生导出范围、重复ID及文件格式。保留证据，不当成零结果。'),
 'COMPLETE':('本次检索完成','仍须核验最新快照与方法学，不代表真实数据库永久可用。'),
 'ZERO_CONFIRMED':('本次确认零命中','核对查询回显与当前策略；不能将访问失败当零。'),
 'CANCELLED':('已取消','如仍需检索，重新提出并审批。')}

def diagnose(st,jid):
    r=st.row(jid); busy=[]
    for role in ('worker','child'):
        try:
            with job_lease(st,jid,role): pass
        except ProfileBusy: busy.append(role)
    title,action=GUIDE.get(r['state'],('未知状态','停止并人工核查'))
    brakes=[{'resource':b['name'],'active':bool(b['reason']),'wait_seconds':max(0,int(__import__('math').ceil(b['blocked']-__import__('time').time())))} for b in st.list()['brakes'] if b['name'] in ('global',r['resource']) and b['reason']]
    return {'id':jid,'database':r['db'],'state':r['state'],'summary':title,'next_step':action,'cooperative_locks_busy':busy,'brakes':brakes,'note':'锁状态只是当前观察，不证明旧版或非协作进程已退出；不读取凭据、不自动恢复或清除熔断。'}

def profile_guide(provider):
    """Offline only. No cookie reads, no paths, no screenshots or navigation."""
    from ..access import profile,get_provider
    from ..session import binding
    from ..v86.session_receipt import status
    cfg=get_provider(provider);p=profile(provider)
    try:
        with lease(p):
            b=binding(p);exists=bool(b and Path(b['executable_path']).is_file())
    except ProfileBusy:
        return {'provider':provider,'state':'PROFILE_BUSY','next_step':'请结束原检索或关闭专用登录窗口；不要删除锁文件或强行启动第二个窗口。','login':'UNVERIFIED'}
    except (OSError,ValueError):
        return {'provider':provider,'state':'BINDING_UNVERIFIABLE','next_step':'不要删除会话目录；请本地核验浏览器绑定和文件权限。','login':'UNVERIFIED'}
    if not b: state,action='NOT_BOUND','双击部署中心，选择专用浏览器登录；首次必须在本机可见窗口登录。'
    elif not exists: state,action='BOUND_BINARY_MISSING','原浏览器程序缺失，请恢复或由本人审核迁移；不要自动换浏览器。'
    elif not cfg.get('automation') or not cfg.get('origins'): state,action='AUTOMATION_NOT_AUTHORIZED','先核实自动化访问许可；不允许时采用人工检索及导入。'
    else:
        h=status(provider)
        if h.get('history')=='HISTORICAL_OBSERVATION' and h.get('last_observation')=='OPERATOR_MARKER_OBSERVED': state,action='HISTORICAL_MARKER_ONLY','历史试检曾见已登录标记；本次执行仍需核验实际权限。'
        else: state,action='LIVE_CHECK_REQUIRED','在同一专用浏览器完成或复核登录，进行本人批准的单次无头会话试检；验证页面由本人处理。'
    return {'provider':provider,'state':state,'next_step':action,'login':'UNVERIFIED','note':'离线诊断不能证明订阅、网络或会话有效。'}
