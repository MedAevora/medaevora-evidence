"""Local-only identity configuration. Never serialize secrets or browser cookies."""
import os, re, sys, getpass, subprocess, importlib
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit
from .core import dump, read, now
from .catalog import DB

PROVIDERS={
 'lzu_vpn': {'label':'兰州大学 VPN / WebVPN','entry':'https://vpn.lzu.edu.cn/','mode':'manual','automation':False},
 'lzu_carsi': {'label':'兰州大学 CARSI','entry':'https://ds.carsi.edu.cn/','mode':'manual','automation':False},
 'zjlib': {'label':'浙江图书馆','entry':'https://www.zjlib.cn/','mode':'manual','automation':False},
 'hzlib': {'label':'杭州图书馆','entry':'https://www.zjhzlib.cn/','mode':'manual','automation':False},
 'nstl': {'label':'NSTL 文献传递','entry':'https://www.nstl.gov.cn/','mode':'manual','automation':False},
 'calis': {'label':'CALIS 馆际互借','entry':'https://www.calis.edu.cn/','mode':'manual','automation':False},
}
SEARCH_KEYS=('NCBI_EMAIL','NCBI_API_KEY','ELSEVIER_API_KEY','ELSEVIER_INST_TOKEN','WOS_API_KEY','WOS_EXPANDED_API_KEY')
OA_KEYS=('UNPAYWALL_EMAIL','OPENALEX_API_KEY')
KEYS=SEARCH_KEYS+OA_KEYS
SERVICE='MetaSearchStudio-v2'
def home():
    p=Path.home()/'.metasearch'/'v2'; p.mkdir(parents=True,exist_ok=True,mode=0o700)
    if os.name!='nt': p.chmod(0o700)
    return p

def slug(s):
    if not isinstance(s,str) or not re.fullmatch(r'[a-z][a-z0-9_-]{0,47}',s): raise ValueError('无效的机构标识')
    return s

def origin(u):
    if not isinstance(u,str) or not u or any(c.isspace() or ord(c)<32 or c=="\\" for c in u): raise ValueError("无效 HTTPS URL")
    x=urlsplit(u)
    if x.scheme!='https' or not x.hostname or x.username or x.password or x.port not in (None,443): raise ValueError('仅接受无凭据的 HTTPS 官方入口')
    return 'https://'+x.hostname.lower()

def config():
    f=home()/'providers.json'
    from .count_integrity import read_snapshot
    if f.is_symlink(): raise ValueError('机构配置不能是符号链接')
    c=read_snapshot(f) if f.exists() else {k:dict(v) for k,v in PROVIDERS.items()}
    if not isinstance(c,dict): raise ValueError('机构配置无效')
    return {slug(k):validate_provider(k,v) for k,v in c.items()}

def tty():
    if not sys.stdin.isatty() or not sys.stdout.isatty(): raise ValueError('必须由用户在本地交互终端操作，不可由云端任务调用')

def approve(text):
    tty()
    if input(text+'；输入 YES 确认：')!='YES': raise ValueError('未确认')

def configure(name,entry,allowed,automation=False):
    name=slug(name); origin(entry)
    if type(automation) is not bool or not isinstance(allowed,list): raise ValueError("机构配置类型错误")
    if urlsplit(entry).query or urlsplit(entry).fragment: raise ValueError('入口不能包含临时 token 或查询参数')
    origins=sorted(set(origin(x) for x in allowed+[entry]))
    if name in ('zjlib','hzlib','nstl','calis') and automation: raise ValueError('公共图书馆和文献传递默认仅人工处理')
    approve(f'确认机构 {name} 的官方入口和授权域名 {origins}，自动化授权={automation}；仅在机构及资源许可范围内启用')
    c=config(); c[name]={'label':name,'entry':entry,'origins':origins,'mode':'browser','automation':automation,'configured_at':now()}; dump(home()/'providers.json',c)
    return {'provider':name,'configured':True,'automation':automation}

def validate_provider(name,c):
    if not isinstance(c,dict) or type(c.get('automation')) is not bool: raise ValueError('机构授权必须为布尔值')
    entry=c.get('entry'); base=origin(entry)
    if urlsplit(entry).query or urlsplit(entry).fragment: raise ValueError('机构入口不能包含临时参数')
    origins=c.get('origins',[])
    if not isinstance(origins,list) or any(origin(x)!=x for x in origins) or len(set(origins))!=len(origins): raise ValueError('机构域名白名单异常')
    if c['automation'] and (name in ('zjlib','hzlib','nstl','calis') or base not in origins): raise ValueError('机构未满足自动化授权条件')
    return c

def get_provider(name):
    name=slug(name); c=config()
    if name not in c: raise ValueError('机构尚未配置')
    return validate_provider(name,c[name])

def profile(name):
    get_provider(name); p=home()/'profiles'/slug(name)
    if p.is_symlink() or p.parent.is_symlink(): raise ValueError('机构浏览器目录不能是符号链接')
    p.mkdir(parents=True,exist_ok=True,mode=0o700)
    if os.name!='nt': p.chmod(0o700)
    return p

def backend():
    try: import keyring
    except ImportError: raise ValueError('请在本地安装 keyring；禁止降级为明文存储') from None
    # Explicit platform backends, not a configurable plaintext/fallback plugin.
    mod,cls={'darwin':('keyring.backends.macOS','Keyring'),'win32':('keyring.backends.Windows','WinVaultKeyring'),'linux':('keyring.backends.SecretService','Keyring')}.get(sys.platform,('', ''))
    if not mod: raise ValueError('当前系统没有支持的安全凭据后端')
    try:
        b=getattr(importlib.import_module(mod),cls)()
        if b.priority<=0: raise RuntimeError()
        return b
    except Exception: raise ValueError('系统钥匙串不可用；请使用人工登录，禁止明文回退') from None

def secret_set(key):
    if key not in KEYS: raise ValueError('未知 API 凭据')
    tty(); b=backend(); v=getpass.getpass(f'{key}（不回显）: ')
    if not v.strip(): raise ValueError('空凭据')
    b.set_password(SERVICE,key,v); return {'key':key,'stored':True}

def secret_delete(key):
    if key not in KEYS: raise ValueError('未知 API 凭据')
    approve(f'删除 {key}'); backend().delete_password(SERVICE,key); return {'key':key,'deleted':True}

def secret_status():
    b=backend(); return {k:bool(b.get_password(SERVICE,k)) for k in KEYS}

def account_set(name):
    get_provider(name); tty(); b=backend(); u=getpass.getpass('账号（不回显）：'); p=getpass.getpass('密码（不回显）：')
    if not u or not p: raise ValueError('空账号或密码')
    b.set_password(SERVICE,name+':username',u); b.set_password(SERVICE,name+':password',p); return {'provider':name,'stored':True}

def account_delete(name):
    get_provider(name); approve('删除机构凭据 '+name); b=backend()
    for suffix in (':username',':password'):
        if b.get_password(SERVICE,name+suffix) is not None: b.delete_password(SERVICE,name+suffix)
    return {'provider':name,'deleted':True}

@contextmanager
def manual_profile(name):
    keys=('METASEARCH_PROFILE','METASEARCH_ALLOWED_ORIGINS')
    old={k:os.environ.get(k) for k in keys}
    os.environ[keys[0]]=str(profile(name));os.environ.pop(keys[1],None)
    try: yield
    finally:
        for k,v in old.items():
            if v is None:os.environ.pop(k,None)
            else:os.environ[k]=v

def login_provider(name,fill=False):
    from playwright.sync_api import sync_playwright
    from .browser import context
    p=get_provider(name); tty()
    with manual_profile(name),sync_playwright() as pw:
        c=context(pw,False,bind=True)
        try:
            pg=c.pages[0] if c.pages else c.new_page(); pg.goto(p['entry'],wait_until='domcontentloaded',timeout=60000)
            if fill:
                # No agent-controlled selectors, no snapshots. User navigates and identifies controls locally.
                input('请亲自进入官方登录页，核实地址与证书，完成必要的选择后按回车。')
                pg=c.pages[-1]; o=origin(pg.url)
                if o not in p.get('origins',[]): raise ValueError('登录页面域名未在本地确认的白名单内')
                approve('在 '+o+' 填充本地保存的账号密码，不自动提交')
                us=input('账号输入框 CSS 选择器（本地确认）：'); ps=input('密码输入框 CSS 选择器（本地确认）：')
                ul=pg.locator(us); pl=pg.locator(ps)
                if ul.count()!=1 or pl.count()!=1 or not ul.is_visible() or not pl.is_visible() or pl.get_attribute('type')!='password' or ul.get_attribute('type') not in (None,'text','email','tel'): raise ValueError('登录控件类型或唯一性不符')
                if origin(pg.url)!=o: raise ValueError('页面已变化')
                b=backend(); u=b.get_password(SERVICE,name+':username'); v=b.get_password(SERVICE,name+':password')
                if not u or not v: raise ValueError('尚未配置本地凭据')
                ul.fill(u)
                if origin(pg.url)!=o: raise ValueError('页面已变化')
                pl.fill(v)
                del u,v
            input('请亲自完成登录、MFA、验证码以及授权确认，进入数据库后按回车保存会话。')
        finally: c.close()
    return {'provider':name,'session_saved':True,'session_reuse':'UNVERIFIED','entitlement':'UNVERIFIED'}

def launch(project,db=None,provider=None,vault=False,headed=False):
    """Local explicit execution; only predefined CLI, never arbitrary commands."""
    from .core import strategy
    if db is not None and db not in DB: raise ValueError('未知数据库')
    p=Path(project).expanduser().resolve()
    env=os.environ.copy()
    browser_needed=strategy(p,db)['channel']=='browser' if db else True
    # Do not inherit another project's institution binding.
    for k in ('METASEARCH_PROFILE','METASEARCH_ALLOWED_ORIGINS'):env.pop(k,None)
    if browser_needed and not provider:raise ValueError('浏览器任务必须明确选择机构及授权；公共检索使用受管入口或人工导出')
    if provider and not browser_needed:raise ValueError('API 任务不能使用浏览器机构配置')
    if provider:
        approve('确认本地机构会话使用范围 '+provider)
        cfg=get_provider(provider)
        if browser_needed and not cfg.get('automation'): raise ValueError('该机构尚未明确允许自动化；使用人工导出')
        env['METASEARCH_PROFILE']=str(profile(provider))
        if browser_needed: env['METASEARCH_ALLOWED_ORIGINS']=','.join(cfg.get('origins',[]))
    if vault:
        approve('本次授权调用本地 API 凭据；密码不传给 Agent')
        b=backend()
        for k in SEARCH_KEYS:
            v=b.get_password(SERVICE,k)
            if v: env[k]=v
    args=[sys.executable,'-m','medaevora_evidence','run' if db else 'run-all',str(p)]
    if db: args.append(db)
    if headed: args.append('--headed')
    return subprocess.run(args,env=env,check=False).returncode
