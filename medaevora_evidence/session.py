"""Dedicated local persistent Chromium profile. No challenge solving or credential export."""
import json, os, stat
from pathlib import Path
from contextlib import contextmanager

class ProfileBusy(RuntimeError):
    pass

@contextmanager
def lease(profile):
    # Kernel releases lock on process termination; never delete Chromium SingletonLock.
    lock=Path(profile)/'.metasearch-session.lock'
    if lock.parent.is_symlink() or lock.is_symlink():raise ValueError('锁目录或锁文件不得使用符号链接')
    fd=os.open(lock,os.O_RDWR|os.O_CREAT|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0),0o600)
    try:
        st=os.fstat(fd);actual=lock.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or stat.S_ISLNK(actual.st_mode) or (st.st_dev,st.st_ino)!=(actual.st_dev,actual.st_ino):raise ValueError('锁文件不是独立普通文件')
        if os.name!='nt' and st.st_uid!=os.getuid():raise ValueError('锁文件归属不符')
    except BaseException:
        os.close(fd);raise
    f=os.fdopen(fd,'r+b'); acquired=False
    try:
        if os.name=='nt':
            import msvcrt
            if os.fstat(f.fileno()).st_size==0: f.write(b'0');f.flush()
            f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        acquired=True
    except OSError:
        f.close();raise ProfileBusy('专用浏览器正在使用；请等待原任务结束或关闭本人登录窗口。不要删除锁文件。') from None
    try: yield
    finally:
        if acquired:
            try:
                if os.name=='nt': f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
                else: fcntl.flock(f.fileno(),fcntl.LOCK_UN)
            finally:f.close()

def requested_engine(pw):
    exe=os.getenv('METASEARCH_BROWSER_EXECUTABLE');channel=os.getenv('METASEARCH_BROWSER_CHANNEL')
    if exe and channel: raise ValueError('只能选择一个浏览器执行方式')
    if channel and channel!='chromium': raise ValueError('专用会话须使用完整 Chromium 可执行文件；如使用 Chrome/Edge 请指定实际可执行路径')
    path=Path(exe or pw.chromium.executable_path).expanduser().resolve()
    if not path.is_file(): raise ValueError('专用 Chromium 缺失，请运行 python -m playwright install chromium 或请本地助手配置完整浏览器路径')
    if 'headless_shell' in path.name.lower() or 'headless-shell' in path.name.lower(): raise ValueError('不能使用仅无头的浏览器二进制；请选择完整 Chromium')
    return {'schema':1,'engine':'chromium','executable_path':str(path)}

def binding(profile):
    f=Path(profile)/'.metasearch-engine.json'
    if f.is_symlink() or f.parent.is_symlink():raise ValueError('浏览器绑定路径不合法')
    if not f.exists(): return None
    from .count_integrity import read_snapshot
    try:
        if not f.is_file() or f.stat().st_nlink!=1 or f.stat().st_size>16384:raise ValueError('绑定文件异常')
        b=read_snapshot(f)
    except (ValueError,OSError): raise ValueError('浏览器绑定记录损坏，请本地核验，不自动替换') from None
    if not isinstance(b,dict) or set(b)!={'schema','engine','executable_path'} or type(b['schema']) is not int or b['schema']!=1 or b['engine']!='chromium' or not isinstance(b['executable_path'],str) or not Path(b['executable_path']).is_absolute() or any(ord(c)<32 for c in b['executable_path']) or any(x in Path(b['executable_path']).name.lower() for x in ('headless_shell','headless-shell')): raise ValueError('浏览器绑定记录不合法')
    return b

def engine(pw,profile,bind=False):
    old=binding(profile)
    if old:
        # Explicit conflicting configuration must not silently create a different session.
        if os.getenv('METASEARCH_BROWSER_EXECUTABLE') or os.getenv('METASEARCH_BROWSER_CHANNEL'):
            if requested_engine(pw)!=old: raise ValueError('浏览器与既有绑定不一致；请使用原专用浏览器，或人工审核迁移')
        if not Path(old['executable_path']).is_file(): raise ValueError('已绑定浏览器缺失；不得静默切换，请本地恢复或人工迁移')
        return old
    if not bind: return None
    new=requested_engine(pw)
    # lease is held by caller during binding/launch.
    f=Path(profile)/'.metasearch-engine.json'
    with f.open('x',encoding='utf-8') as out:json.dump(new,out,indent=2)
    if os.name!='nt':f.chmod(0o600)
    return new

class LeasedContext:
    def __init__(self,ctx,lock):self._ctx=ctx;self._lock=lock;self._closed=False
    def __getattr__(self,n):return getattr(self._ctx,n)
    def close(self):
        if self._closed:return
        try:self._ctx.close()
        finally:
            self._closed=True;self._lock.__exit__(None,None,None)
