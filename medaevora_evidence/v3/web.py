"""Loopback-only control plane. No credential, raw HTML, arbitrary path or shell endpoints."""
import secrets, hmac, os, stat, re
from pathlib import Path
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, Field, ConfigDict
from .store import Store

class Proposal(BaseModel):
    project:str=Field(min_length=1,max_length=64)
    database:str=Field(min_length=1,max_length=32)
    model_config=ConfigDict(extra="forbid",strict=True)

def token_file(st): return st.state.with_suffix('.token')
def token(st):
    p=token_file(st)
    if p.is_symlink():raise ValueError('本地 token 不能是符号链接')
    try:
        fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as f:f.write(secrets.token_urlsafe(32))
    except FileExistsError:pass
    fd=os.open(p,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0))
    with os.fdopen(fd,'rb') as f:
        info=os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or p.is_symlink() or (os.name!='nt' and (info.st_uid!=os.getuid() or info.st_mode&0o077)):raise ValueError('本地 token 文件或权限异常')
        t=f.read(128).decode('ascii').strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{43}',t):raise ValueError('本地 token 损坏')
    return t

def app(st,secret,port=8765):
    a=FastAPI(title='MedAevora Evidence 8.0 Preview',docs_url=None,redoc_url=None,openapi_url=None)
    @a.middleware('http')
    async def protection(req:Request,call_next):
        valid={f'127.0.0.1:{port}',f'localhost:{port}'}
        if req.headers.get('host') not in valid or (req.headers.get('origin') and req.headers['origin'] not in {'http://'+x for x in valid}): return JSONResponse({'error':'local origin required'},403)
        if req.url.path.startswith('/api/') and not hmac.compare_digest(req.headers.get('authorization',''),'Bearer '+secret): return JSONResponse({'error':'local token required'},401)
        r=await call_next(req); r.headers['Cache-Control']='no-store';r.headers['X-Content-Type-Options']='nosniff';r.headers['X-Frame-Options']='DENY';r.headers['Content-Security-Policy']="default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'";return r
    @a.get('/',response_class=HTMLResponse)
    def home(): return (Path(__file__).parent/'dashboard.html').read_text(encoding='utf-8')
    @a.get('/dashboard.js')
    def js(): return Response((Path(__file__).parent/'dashboard.js').read_text(encoding='utf-8'),media_type='application/javascript')
    @a.get('/dashboard.css')
    def css(): return Response((Path(__file__).parent/'dashboard.css').read_text(encoding='utf-8'),media_type='text/css')
    @a.get('/api/status')
    def status(): return st.list()
    @a.get('/api/events')
    def events(): return st.events()
    @a.get('/api/guidance')
    def guidance():
        from ..v4.guide import diagnose
        return diagnose(st)
    @a.get('/api/living')
    def living():
        from ..v6.living import listing
        x=listing(st)
        return {'plans':[{k:r[k] for k in ('id','project','enabled','due')} | {'dbs':r['body']['dbs'],'days':r['body']['days']} for r in x['plans']], 'cycles':[{k:r[k] for k in ('id','plan','state','created')} for r in x['cycles']]}
    @a.get('/api/portfolio')
    def portfolio():
        from ..v8.portfolio import portfolio
        return portfolio(st)
    @a.post('/api/propose')
    def propose(body:Proposal):
        try:
            jid=st.propose(body.project,body.database);return {'id':jid,'state':st.row(jid)['state']}
        except (ValueError,KeyError,OSError): raise HTTPException(400,'方案未审批、许可缺失、项目或任务版本无效') from None
    return a

def serve(st,port):
    import uvicorn
    print('控制台 http://127.0.0.1:'+str(port)+'；本地 token 文件：'+str(token_file(st)),flush=True)
    uvicorn.run(app(st,token(st),port),host='127.0.0.1',port=port,access_log=False)
