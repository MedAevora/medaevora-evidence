"""Offline deployment checks. Manifest is integrity evidence, not a signature."""
import hashlib, json, importlib.util, importlib.metadata, shutil, sys, os, platform, re
from pathlib import Path
from datetime import datetime, timezone

VERSION='8.7.0-r2-pilot-rc10'
CORE=('requests','playwright','openpyxl','keyring','pypdf','defusedxml','fastapi','uvicorn')
OPTIONAL=('numpy','scipy','statsmodels','mcp')

def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for buf in iter(lambda:f.read(1024*1024),b''):h.update(buf)
    return h.hexdigest()

def integrity(root):
    root=Path(root).resolve();f=root/'RELEASE_MANIFEST.json'
    try:
        from ..v864.evolution import json_unique,verify_release
        if f.is_symlink() or not f.is_file() or f.stat().st_nlink!=1 or f.stat().st_size>4*1024**2:raise ValueError()
        data=json_unique(f.read_bytes())
        if data['version']!=VERSION or not isinstance(data['files'],dict) or not data['files']:raise ValueError()
        files=data['files'];required={'SKILL.md','README.md','metasearch/__main__.py','metasearch/v86/deployment.py','scripts/deploy.py','requirements.txt'}
        if not required<=set(files):raise ValueError()
        missing=changed=0
        for name,h in files.items():
            parts=name.split('/')
            if not isinstance(h,str) or not re.fullmatch('[0-9a-f]{64}',h) or '\\' in name or ':' in name or any(x in ('','.','..') for x in parts):raise ValueError()
            path=root.joinpath(*parts)
            if any(p.is_symlink() for p in [path,*[root.joinpath(*parts[:i]) for i in range(1,len(parts))]]) or not path.resolve().is_relative_to(root):raise ValueError()
            if not path.is_file():missing+=1
            elif sha(path)!=h:changed+=1
        if not (missing or changed):verify_release(root,runtime=True)
        return {'state':'MATCH' if not (missing or changed) else 'MISMATCH','files_checked':len(files),'missing':missing,'changed':changed,'signature_verified':False}
    except (OSError,ValueError,KeyError,TypeError):return {'state':'MANIFEST_INVALID_OR_MISSING','signature_verified':False}

def dep(name):
    try:
        if importlib.util.find_spec(name) is None:return None
        return importlib.metadata.version(name)
    except (ImportError,ValueError,importlib.metadata.PackageNotFoundError):return None

def report(root,workspace=None):
    root=Path(root).resolve(); result=integrity(root)
    deps={k:dep(k) for k in CORE+OPTIONAL}; browser='NOT_CHECKED'
    if result['state']=='MATCH' and deps['playwright']:
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:browser='BINARY_PRESENT' if Path(p.chromium.executable_path).is_file() else 'BINARY_MISSING'
        except Exception:browser='CHECK_FAILED'
    location=Path(workspace or Path.home()).expanduser(); probe=location
    while not probe.exists() and probe!=probe.parent:probe=probe.parent
    checks={'python_supported':sys.version_info>=(3,10),'core_dependencies_present':all(deps[k] for k in CORE),'workspace_parent_writable':probe.is_dir() and os.access(probe,os.W_OK),'disk_free_mb':shutil.disk_usage(probe).free//1024**2}
    blockers=[]
    if result['state']!='MATCH':blockers.append('PACKAGE_INTEGRITY')
    for k in ('python_supported','core_dependencies_present','workspace_parent_writable'):
        if not checks[k]:blockers.append(k)
    if checks['disk_free_mb']<1024:blockers.append('LOW_DISK_SPACE')
    return {'version':VERSION,'at':datetime.now(timezone.utc).isoformat(),'os':platform.system(),'python':platform.python_version(),'integrity':result,'dependencies':deps,'checks':checks,'default_browser':browser,'browser_setup':'REQUIRES_CONFIGURATION_OR_BOUND_BROWSER_CHECK' if browser!='BINARY_PRESENT' else 'DEFAULT_BINARY_PRESENT_NOT_LAUNCHED','advanced_statistics_available':all(deps[k] for k in ('numpy','scipy')),'Rscript_available':bool(shutil.which('Rscript')),'blocking_setup_items':blockers,'state':'LOCAL_SETUP_CHECKS_PASSED' if not blockers else 'SETUP_ACTION_REQUIRED','browser_login':'NOT_TESTED','network':'NOT_TESTED','production_verified':0,'note':'离线安装检查，不启动检索、不读取凭据、不证明依赖可运行或真实授权。清单非数字签名。浏览器绑定、实际启动和 R 另验。'}

def save_new(path,data):
    p=Path(path).expanduser();p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('x',encoding='utf-8') as f:json.dump(data,f,ensure_ascii=False,indent=2,allow_nan=False)
