"""Local-only session handoff and single authorized reuse check."""
import os
from contextlib import contextmanager
from urllib.parse import urlsplit
from ..access import get_provider,profile,origin,approve,login_provider,tty
from ..session import binding,ProfileBusy
from ..browser import context,guard

@contextmanager
def scoped(name,restricted=True):
    cfg=get_provider(name)
    old={k:os.environ.get(k) for k in ('METASEARCH_PROFILE','METASEARCH_ALLOWED_ORIGINS')}
    os.environ['METASEARCH_PROFILE']=str(profile(name))
    if restricted:os.environ['METASEARCH_ALLOWED_ORIGINS']=','.join(cfg.get('origins',[]))
    else:os.environ.pop('METASEARCH_ALLOWED_ORIGINS',None)
    try:yield cfg
    finally:
        for k,v in old.items():
            if v is None:os.environ.pop(k,None)
            else:os.environ[k]=v

def status(name):
    p=profile(name);b=binding(p)
    return {'provider':name,'bound':b is not None,'browser_available':bool(b and __import__('pathlib').Path(b['executable_path']).is_file()),'session_reuse':'UNVERIFIED','entitlement':'UNVERIFIED','note':'绑定不等于会话有效；不读取或返回 Cookie、路径或账号信息。'}

def login(name):
    tty()
    with scoped(name,False):
        return login_provider(name,False)

def verify(name,url,selector):
    """One local approved navigation; selector is operator-confirmed non-sensitive visible marker.
    No DOM/cookie export. No retries or automatic challenge interaction.
    """
    tty();cfg=get_provider(name);u=urlsplit(url)
    if not cfg.get('automation') or origin(url) not in cfg.get('origins',[]):raise ValueError('须先核实自动化许可与官方域名；否则人工检索导出')
    if u.query or u.fragment:raise ValueError('仅允许无查询参数/临时令牌的官方入口')
    if not isinstance(selector,str) or not selector.strip() or len(selector)>250:raise ValueError('需本人确认一个非敏感且唯一的已登录页面标记 CSS 定位器')
    if not binding(profile(name)):raise ValueError('请先由 Skill 打开专用浏览器完成登录')
    approve('仅在已允许的机构域名进行一次无头会话试检；本人确认页面标记确实只在已登录时可见，不涉及密码或验证控件')
    from playwright.sync_api import sync_playwright
    with scoped(name),sync_playwright() as pw:
        c=None
        try:
            c=context(pw,True);pg=c.pages[0] if c.pages else c.new_page()
            r=pg.goto(url,wait_until='domcontentloaded',timeout=30000)
            guard(pg,r)
            l=pg.locator(selector)
            if l.count()!=1 or not l.is_visible():state='MARKER_NOT_CONFIRMED'
            elif l.evaluate('(e)=>!!e.closest("input,textarea,select,iframe,form,[contenteditable=true]")'):state='MARKER_NOT_CONFIRMED'
            else:state='OPERATOR_MARKER_OBSERVED'
        except ProfileBusy:state='PROFILE_BUSY'
        except PermissionError:state='MANUAL_HANDOFF_REQUIRED'
        except Exception:state='CHECK_FAILED'
        finally:
            if c is not None:c.close()
    return {'provider':name,'session_reuse':state,'entitlement':'UNVERIFIED','note':'只验证本人指定页面标记；不证明订阅权限、检索许可或完整性。不自动重试。遇到验证请关闭任务后使用 v85 login 本人处理。'}


def wizard():
    from ..access import config
    tty();providers=config();names=list(providers)
    print('专用浏览器登录向导：请先结束正在运行的检索。密码、短信和图形验证仅在专用浏览器中由您操作。')
    for i,n in enumerate(names,1):print(f'{i}. {providers[n].get("label",n)}')
    print('0. 退出')
    value=input('请选择机构编号：').strip()
    if value=='0':return {'status':'CANCELLED'}
    if not value.isdecimal() or not 1<=int(value)<=len(names):raise ValueError('请选择列表中的编号')
    return login(names[int(value)-1])
