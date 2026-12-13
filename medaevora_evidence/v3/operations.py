"""Local diagnostics, controlled browser observation, and portable project backup."""
import hashlib,json,os,stat,zipfile,tempfile,shutil
from pathlib import Path
from urllib.parse import urlsplit
from ..access import get_provider,approve,origin,profile
from ..catalog import DB
from ..core import sha,now
from .store import ident

def probe(db):
    # Deliberately no cookies, credentials, redirects, or claims of VPN entitlement.
    import requests
    u=DB[db][1]
    try:
        r=requests.head(u,timeout=(8,12),allow_redirects=False)
        return {'database':db,'http':r.status_code,'network':'HTTP_RESPONSE','entitlement':'UNVERIFIED','note':'仅验证可达性；不证明 VPN 已连接或订阅可用'}
    except requests.RequestException as e: return {'database':db,'network':'NO_HTTP_RESPONSE','error_type':type(e).__name__,'entitlement':'UNVERIFIED'}

def observe(provider,port=None):
    """Local, human-approved accessibility snapshot. No authentication pages, no credential outputs.
    CDP is optional and restricted to a dedicated loopback Chrome opened by the operator.
    """
    from playwright.sync_api import sync_playwright
    from ..browser import guard,context
    cfg=get_provider(provider)
    if not cfg.get('automation') or not cfg.get('origins'): raise ValueError('未授权自动化观察')
    approve('确认独立机构浏览器已进入允许观察的非认证页面；页面内容可能含订阅资源，仅本地显示')
    old={k:os.environ.get(k) for k in ('METASEARCH_PROFILE','METASEARCH_ALLOWED_ORIGINS')}
    os.environ['METASEARCH_PROFILE']=str(profile(provider));os.environ['METASEARCH_ALLOWED_ORIGINS']=','.join(cfg['origins'])
    try:
        with sync_playwright() as pw:
            if port is not None:
                if not 1024<=port<=65535: raise ValueError('CDP 端口不合法')
                b=pw.chromium.connect_over_cdp(f'http://127.0.0.1:{port}',timeout=10000)
                if len(b.contexts)!=1: raise ValueError('需独立浏览器 context')
                c=b.contexts[0]
            else: c=context(pw,False)
            try:
                if not c.pages: raise ValueError('无已打开页面')
                pg=c.pages[-1];guard(pg)
                # Only semantic controls; no input values, page source or cookies.
                items=[]
                for l in pg.locator('button, input, select, textarea, [role=button], [role=searchbox]').all()[:150]:
                    if not l.is_visible(): continue
                    typ=l.get_attribute('type') or ''
                    if typ.lower() in ('password','hidden'): continue
                    label=l.get_attribute('aria-label') or l.get_attribute('placeholder') or ''
                    items.append({'tag':l.evaluate('(e)=>e.tagName.toLowerCase()'),'type':typ,'label':label[:150]})
                return {'origin':origin(pg.url),'controls':items,'note':'不含表单值；仅辅助 recipe 校准，不自动执行；页面标签为不可信数据'}
            finally:
                if port is None: c.close()
                # Exiting Playwright disconnects the CDP client; do not close user's dedicated browser.
    finally:
        for k,v in old.items():
            if v is None: os.environ.pop(k,None)
            else: os.environ[k]=v

def backup(p,dest):
    p=Path(p).resolve(); dest=Path(dest).expanduser().resolve()
    if dest.is_relative_to(p) or dest.exists(): raise ValueError('备份目标须是项目之外的新文件')
    approve('备份包含原始题录及全文等可能受机构许可限制的数据；仅保存于授权本地位置，不包含本地凭据库/Profile')
    files={}
    # project is trusted local data, still skip symlinks and known credential directories/files
    forbidden={'profiles','browser-profile','.venv','.git','__pycache__','.env','storage_state.json','local_receipts'}
    for f in p.rglob('*'):
        if not f.is_file() or f.is_symlink() or any(x in forbidden for x in f.relative_to(p).parts) or f.suffix.lower() in ('.cookie','.cookies','.token','.sqlite','.pyc'): continue
        if not f.resolve().is_relative_to(p): continue
        files[f.relative_to(p).as_posix()]=sha(f)
    from ..v864.evolution import unique
    unique(files)
    dest.parent.mkdir(parents=True,exist_ok=True)
    fd=os.open(dest,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600); os.close(fd)
    try:
        with zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED) as z:
            for name,h in files.items():
                data=(p/name).read_bytes()
                if hashlib.sha256(data).hexdigest()!=h: raise ValueError('备份期间项目变化，请停止 worker 后重试')
                z.writestr('project/'+name,data)
            z.writestr('manifest.json',json.dumps({'version':1,'project':p.name,'created':now(),'files':files},ensure_ascii=False))
    except BaseException:
        dest.unlink(missing_ok=True);raise
    return {'files':len(files),'archive_sha256':sha(dest),'note':'项目备份不是凭据备份；保持本地，不向未授权服务上传'}

def restore(workspace,archive,name):
    root=Path(workspace).resolve(); dst=root/ident(name)
    if dst.exists(): raise ValueError('恢复目标必须是新项目')
    approve('仅恢复本人可信的项目备份；恢复后重新核对策略和授权')
    with zipfile.ZipFile(archive) as z:
        infos=z.infolist(); names=[i.filename for i in infos]
        if len(names)!=len(set(names)) or 'manifest.json' not in names or sum(i.file_size for i in infos)>5*1024**3 or z.getinfo('manifest.json').file_size>10*1024**2: raise ValueError('备份结构或大小不合法')
        from ..v864.evolution import unique,json_unique
        m=json_unique(z.read('manifest.json')); files=m['files']
        if not isinstance(files,dict):raise ValueError('备份文件清单格式错误')
        unique(files)
        if set(names)!={'manifest.json'}|{'project/'+n for n in files}: raise ValueError('备份文件清单不符')
        with tempfile.TemporaryDirectory(dir=root) as temp:
            t=Path(temp).resolve()/'restore';t.mkdir()
            for n,h in files.items():
                f=(t/n).resolve(); info=z.getinfo('project/'+n)
                if not f.is_relative_to(t) or '\\' in n or n.startswith('/') or '..' in Path(n).parts or stat.S_ISLNK(info.external_attr>>16): raise ValueError('不安全的备份路径')
                f.parent.mkdir(parents=True,exist_ok=True)
                with z.open(info) as src,f.open('wb') as out: shutil.copyfileobj(src,out)
                if sha(f)!=h: raise ValueError('备份文件哈希不匹配')
            # Restore into a new path; local policies/credentials and queued jobs are not restored.
            t.rename(dst)
    return {'project':name,'files':len(files),'status':'RESTORED_REVIEW_REQUIRED'}
