"""Portable job envelope. No listener, remote shell, arbitrary paths or credential export.
Run as the local operator under a separate OS account when isolation is necessary.
"""
import re, os, json, sys
from pathlib import Path
from .core import read, dump, sha, now, authorized
from .access import approve, launch, get_provider, backend, SERVICE, OA_KEYS
from .catalog import DB
from . import fulltext
from .count_integrity import read_snapshot

def execute(job_path,workspace,use_vault=False):
    job=read_snapshot(job_path)
    allowed={'version','job_id','action','project','database','provider','report_id','strategy_sha256','protocol_sha256','queue_sha256','recipe_sha256'}
    if not isinstance(job,dict) or set(job)-allowed or type(job.get('version')) is not int or job.get('version')!=1: raise ValueError('任务信封格式错误；禁止任意命令/URL/路径')
    jid=job.get('job_id',''); name=job.get('project','')
    if not isinstance(jid,str) or not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',jid) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',name): raise ValueError('任务或项目 ID 非法')
    base=Path(workspace).expanduser().resolve(); p=(base/name).resolve()
    if (base/name).is_symlink() or not p.is_dir() or p.parent!=base: raise ValueError('项目不在本地指定工作区')
    action=job.get('action'); db=job.get('database'); provider=job.get('provider'); rid=job.get('report_id')
    if action=='search':
        if db not in DB: raise ValueError('未知数据库')
        s=read(p/'strategies'/f'{db}.json'); authorized(p,db,s['channel'])
        if sha(p/'strategies'/f'{db}.json')!=job.get('strategy_sha256') or sha(p/'protocol.json')!=job.get('protocol_sha256'): raise ValueError('任务版本不符；必须重新确认')
        if s['channel']=='import': raise ValueError('本地任务信封不允许任意文件导入')
        if s['channel']=='browser':
            if not provider or not get_provider(provider).get('automation'): raise ValueError('浏览器需本地确认机构自动化许可')
            recipe=p/'recipes'/f'{db}.json'
            if sha(recipe)!=job.get('recipe_sha256') or not read(recipe).get('verified'): raise ValueError('浏览器 recipe 未验证或任务版本不符')
        elif provider: raise ValueError('API 任务不接受浏览器机构参数')
        message=f'本地检索 {name}/{db}；检索式：{s["query"]}；机构：{provider or "API"}；如使用浏览器，请先人工审查本地 recipe 全部步骤'
    elif action in ('discover','oa-xml'):
        if db or provider or sha(p/'fulltext'/'queue.json')!=job.get('queue_sha256'): raise ValueError('全文任务范围/版本不符')
        r,_=fulltext.get(p,rid); message=f'{action}：{r["title"]}'
    else: raise ValueError('不支持的任务动作')
    # User reviews and runs one job; not a cloud-facing service. Prevent replay by exclusive receipt creation.
    provider_before=get_provider(provider) if provider else None
    approve(message)
    if action=='search':
        if authorized(p,db,s['channel'])!=s or sha(p/'strategies'/f'{db}.json')!=job['strategy_sha256'] or sha(p/'protocol.json')!=job['protocol_sha256']:raise ValueError('审批期间策略变化')
        if provider and (get_provider(provider)!=provider_before or sha(recipe)!=job['recipe_sha256']):raise ValueError('审批期间机构或 Recipe 变化')
    elif sha(p/'fulltext'/'queue.json')!=job['queue_sha256'] or fulltext.get(p,rid)[0]!=r:raise ValueError('审批期间全文队列变化')
    receipts=p/'local_receipts'
    if receipts.is_symlink():raise ValueError('任务凭据目录不能是符号链接')
    receipts.mkdir(exist_ok=True); receipt=receipts/(jid+'.json')
    try:
        fd=os.open(receipt,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        with os.fdopen(fd,'w') as f: json.dump({'job_id':jid,'state':'STARTED','at':now()},f)
    except FileExistsError: raise ValueError('任务 ID 已存在，禁止重复执行') from None
    out={'job_id':jid,'action':action,'state':'FAILED','at':now()}
    old={k:os.environ.get(k) for k in OA_KEYS}
    try:
        if action=='search': out['exit_code']=launch(p,db,provider,use_vault); out['state']='EXECUTED' if out['exit_code']==0 else 'INCOMPLETE'
        elif action=='discover':
            if use_vault:
                b=backend()
                for k in OA_KEYS:
                    v=b.get_password(SERVICE,k)
                    if v: os.environ[k]=v
            x=fulltext.discover(p,rid); out.update(state='DISCOVERED',candidate_count=len(x['candidates']),error_count=len(x['errors']))
        else:
            fulltext.acquire_xml(p,rid); out['state']='RETRIEVED_XML'
    except Exception as e: out['error_type']=type(e).__name__
    finally:
        for k,v in old.items():
            if v is None: os.environ.pop(k,None)
            else: os.environ[k]=v
        dump(receipt,out)
    return out
