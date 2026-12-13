"""Read-only diagnostics and a resumable, local human onboarding wizard.
Network probes are explicit; reachability, login and entitlement are different.
"""
import importlib.util, os, platform, shutil, sys, json
from pathlib import Path
from ..catalog import DB
from ..access import PROVIDERS, tty, approve
from ..core import now

PROVIDERS_UI={'lzu_vpn':'兰州大学 VPN / WebVPN','lzu_carsi':'兰州大学网页统一认证 CARSI','zjlib':'浙江图书馆','hzlib':'杭州图书馆','other':'其他学校或医院（请通过官方网站进入）','none':'暂无机构账号'}
LOCATION={'local':'自己的电脑','cloud':'云端电脑','unknown':'暂不清楚'}
MODES={'beginner':'新手','professional':'专业','developer':'开发者'}
DEPS=('requests','playwright','openpyxl','keyring','pypdf','defusedxml','fastapi','uvicorn')

def environment(workspace):
    workspace=Path(workspace)
    deps={k:importlib.util.find_spec(k) is not None for k in DEPS}
    chromium='NOT_CHECKED'; browsers={k:bool(shutil.which(k)) for k in ('google-chrome','chromium','chromium-browser','msedge')}
    if platform.system()=='Darwin':
        browsers['chrome_app']=Path('/Applications/Google Chrome.app').is_dir();browsers['edge_app']=Path('/Applications/Microsoft Edge.app').is_dir()
    if platform.system()=='Windows':
        for k,tail in [('chrome_app','Google/Chrome/Application/chrome.exe'),('edge_app','Microsoft/Edge/Application/msedge.exe')]:
            browsers[k]=any((Path(os.environ[x])/tail).is_file() for x in ('PROGRAMFILES','PROGRAMFILES(X86)','LOCALAPPDATA') if os.environ.get(x))
    if deps['playwright']:
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p: chromium='BINARY_PRESENT' if Path(p.chromium.executable_path).is_file() else 'BINARY_MISSING'
        except Exception: chromium='CHECK_FAILED'
    return {'os':platform.system(),'python':platform.python_version(),'python_supported':sys.version_info >= (3,10),'dependencies':deps,'browser_binaries':browsers,'playwright_chromium':chromium,'free_mb':shutil.disk_usage(workspace).free//1024**2,'workspace_writable':os.access(workspace,os.W_OK),'execution_location':'USER_CONFIRM_REQUIRED','vpn':'NOT_VERIFIED','keyring':'BACKEND_NOT_TESTED','entitlement':'UNVERIFIED'}

ISSUES={
 'CLOUD_VPN':('云端程序无法直接使用您电脑上的 VPN。','在自己的电脑解压 Skill，双击对应系统启动文件；先在电脑上登录机构 VPN，再运行本地执行器。只交接允许共享的任务与结果。'),
 'DEPENDENCY':('软件环境尚未就绪。','使用包内安装启动脚本；如安装失败，把错误类型告诉助手，不要发送密码或完整环境变量。'),
 'HTTP_401':('登录可能已过期。','在机构官方入口重新登录，确认数据库主页显示机构身份；不要在聊天中输入密码。'),
 'HTTP_403':('数据库拒绝访问，原因尚未核实。','确认机构是否订阅该库，以及是否允许自动化。联系图书馆；在明确解决前不要继续自动请求。'),
 'HTTP_429':('已达到访问频率或配额限制。','停止请求，等待服务端要求的时长；核对配额后由本人复位，不能换账号或代理继续。'),
 'BROWSER_ACCESS_OR_CHALLENGE':('页面需要认证或触发访问限制。','停止自动操作。本人核对官网及机构许可；如允许人工访问，按正常流程登录或手动导出。'),
 'WORKER_TIMEOUT_VERIFY_ORPHAN':('任务超时，可能有残留进程。','检查原任务、浏览器及子进程是否都已停止，再由本人恢复。不得直接清除状态。'),
 'STALE':('研究方案、检索式、Recipe 或权限已改变。','请科研人员重新核对和批准，生成新任务；不要修改旧结果。'),
 'INCOMPLETE':('没有证据证明题录已完整获取。','核对原生命中数、导出范围、重复 ID 和文件内容；必要时请图书馆提供正式导出。'),
 'FAILED':('任务失败，具体原因需要检查。','查看本地审计及诊断；若网页控件变化，先校准，不要直接重试或认定零结果。'),
 'BLOCKED':('访问被暂停。','检查下方熔断原因；未明确解决前保持暂停。'),
 'INTERRUPTED':('检索中断。','保留旧快照，确认没有残留任务后重新审批。默认重新整库检索。'),
 'NO_HTTP_RESPONSE':('当前执行环境未得到 HTTP 响应。','检查网络和官方入口；可达性失败不等于没有订阅。'),
 'NOT_AUTHORIZED':('尚无有效自动化许可。','先完成本人登录及订阅核实；许可不明时采用人工原生导出。'),
 'RECIPE_MISSING':('网页操作尚未完成校准。','在已授权独立浏览器中进行真实试检，核对查询回显、命中数及导出范围，保存并审核 Recipe。'),
 'ZERO_UNCONFIRMED':('零结果尚未被确认。','检查是否处在结果页、是否有隐藏筛选、检索式是否被截断；不以空文件代替零结果。'),
 'EXPORT_LIMIT':('命中数超过已确认的导出范围。','按数据库许可选择官方批量导出或人工协助；分段须验证边界与覆盖，不绕过限制。'),
 'PDF_MISMATCH':('全文身份或内容尚未核验。','核对 DOI、题名、作者及版本；登录页、摘要页、错误 PDF 不作为已获取全文。'),
 'SEED_MISSING':('已知文献未被召回。','核查是否收录、日期/字段/过滤器是否正确；修改策略必须重新批准。'),
 'DISK_LOW':('磁盘空间不足。','在本地清理无关文件或选择充足空间的目录；不得自动删除科研原始数据。'),
}

def instruction(code):
    a,b=ISSUES.get(code,('原因尚未分类。','检查本地审计，请人工判断；不自动解除访问限制。'))
    return {'code':code if code in ISSUES else 'UNKNOWN','meaning':a,'next_step':b}

def profile(st):
    with st.tx() as c:
        r=c.execute("SELECT v FROM meta WHERE k='v4_onboarding'").fetchone()
    return json.loads(r[0]) if r else {'location':'unknown','provider':'none','mode':'beginner','stage':0,'login_self_report':False}

def save_profile(st,x):
    if set(x)!={'location','provider','mode','stage','login_self_report'} or x['location'] not in LOCATION or x['provider'] not in PROVIDERS_UI or x['mode'] not in MODES or type(x['stage']) is not int or not 0<=x['stage']<=4 or type(x['login_self_report']) is not bool: raise ValueError('无效向导进度')
    with st.tx() as c: c.execute("INSERT OR REPLACE INTO meta VALUES('v4_onboarding',?)",(json.dumps(x),))
    return x

def readiness(st):
    x=st.list(); policies={p['db']:p for p in x['policies']}; out=[]
    for db,(name,url,ch) in DB.items():
        try: pol=st.policy(db); state='POLICY_CONFIGURED_NOT_ENTITLEMENT'; channel=pol['channel']
        except (ValueError,KeyError): state='NOT_AUTHORIZED';channel=ch
        out.append({'db':db,'name':name,'channel':channel,'state':state,'manual_entry':url})
    return out

def diagnose(st):
    env=environment(st.workspace); p=profile(st); state=st.list(); issues=[]
    if p['location']=='cloud' and p['provider']!='none': issues.append(instruction('CLOUD_VPN'))
    if not env['python_supported'] or not all(env['dependencies'].values()) or env['playwright_chromium']!='BINARY_PRESENT': issues.append(instruction('DEPENDENCY'))
    if env['free_mb']<500: issues.append(instruction('DISK_LOW'))
    for b in state['brakes']: issues.append(dict(instruction(b['reason']),resource=b['name'],blocked_until_epoch=b['blocked']))
    for j in state['jobs'][:30]:
        if j['state'] in ('STALE','INCOMPLETE','FAILED','BLOCKED','INTERRUPTED'): issues.append(dict(instruction(j['state']),db=j['db'],job=j['id']))
    return {'environment':env,'onboarding':p,'issues':issues,'databases':readiness(st),'note':'仅诊断；不联网、不读取凭据、不代表实际订阅验证。'}

def choose(label,options,current):
    keys=list(options); print('\n'+label)
    for i,k in enumerate(keys,1): print(f'  {i}. {options[k]}'+('（当前）' if k==current else ''))
    while True:
        v=input('输入序号（回车保留当前，q 保存退出）：').strip()
        if v=='q': return None
        if not v:return current
        if v.isdigit() and 1<=int(v)<=len(keys): return keys[int(v)-1]
        print('请输入列表中的序号。')

def wizard(st):
    tty(); p=profile(st)
    print('\n欢迎使用 MedAevora Evidence 4.0。密码只在您自己的官方登录页面输入。\n')
    if p['stage']>=4:
        if input('此前已完成引导。输入 R 重新配置，回车查看结果：').strip().upper()!='R': return diagnose(st)
        p['stage']=0
    for i,(key,label,opts) in enumerate([('location','第 1/4 步：这个程序运行在哪里？',LOCATION),('provider','第 2/4 步：您有哪些机构资源？',PROVIDERS_UI),('mode','第 3/4 步：选择使用模式',MODES)]):
        if p['stage']>i: continue
        val=choose(label,opts,p[key])
        if val is None:return {'status':'PAUSED','progress':profile(st)}
        if key in ('location','provider') and val!=p[key]: p['login_self_report']=False
        p[key]=val;p['stage']=i+1;save_profile(st,p)
    print('\n第 4/4 步：登录及授权检查。')
    if p['location']!='local' and p['provider']!='none': print(instruction('CLOUD_VPN')['next_step'])
    elif p['provider'] in PROVIDERS:
        print('从机构官方入口进入数据库。输入 L 可启动专用登录浏览器（不读取密码）；回车暂时跳过。')
        print('① 打开的页面中核对官方域名。② 找到学校/图书馆的校外访问或统一认证入口（页面名称可能变化）。③ 亲自完成登录及二次验证。④ 从机构资源列表打开目标数据库，检查机构身份及实际访问权限。⑤ 返回终端按回车保存登录会话。')
        if p['provider']=='lzu_vpn': print('如果学校要求使用 VPN 客户端，请从学校官方说明安装并连接；本工具不会自动安装或修改 VPN。')
        if p['provider']=='lzu_carsi': print('在统一认证页面选择兰州大学，然后按官方页面指示操作。')
        if p['provider'] in ('zjlib','hzlib'): print('公共图书馆仅作为人工访问或文献传递渠道。')
        answer=input('L / 回车 / q：').strip().lower()
        if answer=='q':return {'status':'PAUSED','progress':profile(st)}
        if answer=='l':
            from ..access import login_provider
            login_provider(p['provider'],False)
            p['login_self_report']=input('您是否已亲自看到数据库机构身份？输入 Y 确认，否则回车：').strip().upper()=='Y'
        else: print('您可之后再登录。')
    else: print('可先做 PubMed 策略设计，并从官方数据库人工导出；其他机构请通过官网核实授权。')
    p['stage']=4;save_profile(st,p);return diagnose(st)


def display_summary(x):
    if x.get('status')=='PAUSED':
        print('已保存进度。下次双击启动文件即可继续。');return
    p=x['onboarding'];env=x['environment']
    print('\n—— 初步配置结果 ——')
    print('环境：'+env['os']+'；机构：'+PROVIDERS_UI[p['provider']])
    print('本人报告已登录：'+('是（尚未独立核验）' if p['login_self_report'] else '否/待验证'))
    for issue in x['issues']:print('• '+issue['meaning']+' '+issue['next_step'])
    print('\n数据库可用情况（策略不等于订阅）：')
    for d in x['databases']:print('  '+d['name']+'：'+('尚无有效自动化许可' if d['state']=='NOT_AUTHORIZED' else '已配置策略，订阅仍需验证'))
    print('\n下一步：告诉您的 AI 助手研究问题，并让它读取本包 SKILL.md。先完成研究方案和检索式审批；需要授权时让助手逐步引导，不要发送密码。')
