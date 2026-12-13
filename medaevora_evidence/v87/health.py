"""Offline local health checks and synthetic, disposable browser launch probe."""
import importlib, platform, shutil, sys, subprocess, os, tempfile
from pathlib import Path
from ..v86 import deployment as D
from ..v864.evolution import verify_release


def run_check(args,timeout=60,cwd=None):
    try:
        cp=subprocess.run(args,cwd=cwd,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=timeout)
        return 'PASS' if cp.returncode==0 else 'FAILED'
    except subprocess.TimeoutExpired:return 'TIMEOUT'
    except OSError:return 'START_FAILED'

def env_health(root,workspace=None):
    root=Path(root).resolve()
    try:verify_release(root,runtime=True)
    except (OSError,ValueError):
        return {'strict_integrity':'FAILED','state':'SETUP_ACTION_REQUIRED','blocking_setup_items':['PACKAGE_INTEGRITY'],'pip_check':'NOT_RUN','core_imports':{},'browser_login':'NOT_TESTED','network':'NOT_TESTED','production_verified':0,'next_steps':['重新取得干净可信发行包；不启动依赖检查。']}
    r=D.report(root,workspace);r['strict_integrity']='PASS'
    r['pip_check']=run_check([sys.executable,'-m','pip','check'],60,root)
    r['core_imports']={}
    for dep in D.CORE:
        r['core_imports'][dep]=run_check([sys.executable,'-c',f'import {dep}'],30,root)
    r['venv_active']=sys.prefix!=sys.base_prefix
    r['release_venv_active']=Path(sys.prefix).resolve()==(root/'.venv').resolve()
    r['platform_architecture']=platform.machine()
    r['local_display_hint']='PRESENT_OR_NATIVE' if sys.platform in ('win32','darwin') or os.getenv('DISPLAY') or os.getenv('WAYLAND_DISPLAY') else 'NOT_DETECTED'
    r['state']='SETUP_ACTION_REQUIRED' if r['blocking_setup_items'] or r['default_browser']!='BINARY_PRESENT' or r['strict_integrity']!='PASS' or r['pip_check']!='PASS' or any(x!='PASS' for x in r['core_imports'].values()) else 'OFFLINE_HEALTH_CHECKS_PASSED'
    r['next_steps']=[]
    if r['strict_integrity']!='PASS':r['next_steps'].append('重新取得干净可信发行包；不要运行其他操作。')
    if r['pip_check']!='PASS' or any(x!='PASS' for x in r['core_imports'].values()):r['next_steps'].append('先在部署中心运行首次安装/修复；不删除项目或浏览器目录。')
    if r['default_browser']!='BINARY_PRESENT':r['next_steps'].append('安装 Playwright 完整 Chromium，或由本人核实并配置现有完整程序；不静默更换已绑定浏览器。')
    if r['local_display_hint']=='NOT_DETECTED':r['next_steps'].append('当前可能没有可见桌面；请在本地桌面完成首次登录，云端使用文件交接。')
    return r

def browser_probe(executable=None,headed=False):
    # Explicit local caller may select an already trusted full Chromium executable.
    # Do not use real profiles, external URL, user cookies or browser login.
    try:from playwright.sync_api import sync_playwright
    except ImportError:return {"state":"BROWSER_LAUNCH_FAILED","error_type":"PlaywrightUnavailable","headed":headed,"login":"NOT_TESTED","network":"NOT_TESTED","real_profile_used":False}
    from ..session import lease, engine
    from unittest.mock import patch
    with tempfile.TemporaryDirectory(prefix='ms-pilot-browser-') as d:
        p=Path(d)/'profile';p.mkdir(); env={'METASEARCH_BROWSER_EXECUTABLE':str(Path(executable).expanduser().resolve())} if executable else {}
        try:
            with patch.dict(os.environ,env), sync_playwright() as pw, lease(p):
                if not executable:
                    os.environ.pop('METASEARCH_BROWSER_EXECUTABLE',None);os.environ.pop('METASEARCH_BROWSER_CHANNEL',None)
                else:os.environ.pop('METASEARCH_BROWSER_CHANNEL',None)
                b=engine(pw,p,bind=True)
                c=pw.chromium.launch_persistent_context(str(p),headless=not headed,executable_path=b['executable_path'],timeout=20000)
                try:
                    c.pages[0].set_content('<p id="pilot">MetaSearch synthetic fixture</p>',timeout=5000)
                    ok=c.pages[0].locator('#pilot').inner_text(timeout=5000)=='MetaSearch synthetic fixture'
                finally:c.close()
                return {'state':'SYNTHETIC_LAUNCH_PASSED' if ok else 'SYNTHETIC_DOM_FAILED','headed':headed,'login':'NOT_TESTED','network':'NOT_TESTED','real_profile_used':False}
        except Exception as e:return {'state':'BROWSER_LAUNCH_FAILED','error_type':type(e).__name__,'headed':headed,'login':'NOT_TESTED','network':'NOT_TESTED','real_profile_used':False}
