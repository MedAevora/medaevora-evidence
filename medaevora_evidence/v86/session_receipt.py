"""Historical session observations, not a permission or current login assertion."""
import datetime as dt, os, json, uuid
from pathlib import Path
from ..access import get_provider,profile
from ..session import binding,lease
from ..v85 import sessions
from ..core import now,sha,dump
from ..count_integrity import read_snapshot as read
import re
from ..v3.store import digest

def fingerprint(name):
    p=profile(name); b=binding(p)
    if not b:return None
    exe=Path(b['executable_path']); st=exe.stat()
    return digest({'binding':b,'size':st.st_size,'mtime_ns':st.st_mtime_ns,'provider':get_provider(name)})

def verify(name,url,selector):
    before=fingerprint(name)
    if not before:raise ValueError('请先使用专用浏览器登录')
    r=sessions.verify(name,url,selector)
    # Reacquire profile lock after the browser closes; changed configuration is not accepted.
    p=profile(name)
    with lease(p):
        after=fingerprint(name)
        if before!=after:raise ValueError('会话核验期间配置发生变化，请重新核验')
        d=p/'.metasearch-observations'
        if d.is_symlink():raise ValueError('会话观察目录异常')
        d.mkdir(mode=0o700,exist_ok=True)
        path=d/(uuid.uuid4().hex+'.json')
        with path.open('x',encoding='utf-8') as f:json.dump({'at':now(),'fingerprint':after,'state':r['session_reuse']},f,ensure_ascii=False)
        if os.name!='nt':path.chmod(0o600)
    return {**r,'observation_recorded':True,'current_login':'UNVERIFIED'}

def status(name):
    s=sessions.status(name);p=profile(name);items=[]
    try:
        d=p/'.metasearch-observations'
        if d.is_symlink() or (d.exists() and not d.is_dir()):raise ValueError()
        for f in d.glob('*.json'):
            if f.is_symlink() or not f.is_file() or f.stat().st_nlink!=1 or f.stat().st_size>16384:raise ValueError()
            x=read(f)
            if set(x)!={'at','fingerprint','state'} or x['state'] not in ('OPERATOR_MARKER_OBSERVED','MARKER_NOT_CONFIRMED','PROFILE_BUSY','MANUAL_HANDOFF_REQUIRED','CHECK_FAILED'):raise ValueError()
            if not isinstance(x['fingerprint'],str) or not re.fullmatch('[0-9a-f]{64}',x['fingerprint']):raise ValueError()
            date=dt.datetime.fromisoformat(x['at'])
            if date.tzinfo is None or date.utcoffset() is None:raise ValueError()
            items.append((date,x))
        if not items:return {**s,'history':'NO_OBSERVATION','current_login':'UNVERIFIED'}
        date,x=max(items,key=lambda a:a[0]);age=(dt.datetime.now(dt.timezone.utc)-date).total_seconds()
        state='HISTORICAL_OBSERVATION' if 0<=age<=86400 and x['fingerprint']==fingerprint(name) else 'STALE_OBSERVATION'
        return {**s,'history':state,'last_observation':x['state'],'observed_at':x['at'],'current_login':'UNVERIFIED','note':'历史试检不证明当前登录；配置或浏览器文件信息变化、超过24小时需重新核验；不自动恢复任务。'}
    except (ValueError,KeyError,OSError,TypeError):return {**s,'history':'UNVERIFIABLE','current_login':'UNVERIFIED'}
