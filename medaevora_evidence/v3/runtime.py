"""Child-process guard for managed API requests and browser actions.
No spoofed identity, proxy rotation, or automatic challenge solving.
"""
import os, email.utils, time
from .store import Store,strict_json

class StopRequested(PermissionError): pass

def active(): return bool(os.getenv('METASEARCH_V3_JOB'))
def load():
    st=Store(os.environ['METASEARCH_V3_WORKSPACE'],os.environ['METASEARCH_V3_STATE']); r=st.row(os.environ['METASEARCH_V3_JOB'])
    import json
    if r['state']!='RUNNING' or st.snapshot(r['project'],r['db'])!=strict_json(r['body']): raise PermissionError('任务审批、授权或检索式已失效')
    if st.stop_request(r['id']): raise StopRequested("本人已请求停止；不发起新请求")
    return st,r,st.policy(r['db'])
def pace():
    if active():
        st,r,p=load(); st.reserve(r['resource'],p['interval']); load()
        from ..v87 import shared
        if shared.enabled(): shared.reserve(r['resource'],p['interval'])
        load() # recheck after waiting
def retry_after(value):
    if not value: return 60
    try: return max(60,int(value))
    except (ValueError,TypeError):
        try: return max(60,int(email.utils.parsedate_to_datetime(value).timestamp()-time.time()))
        except Exception: return 60

def trip(reason,wait=60):
    if active():
        # Record a server brake even when a stop or revocation arrived during the request.
        st=Store(os.environ['METASEARCH_V3_WORKSPACE'],os.environ['METASEARCH_V3_STATE']);r=st.row(os.environ['METASEARCH_V3_JOB']);st.block(r['resource'],wait,reason)
        from ..v87 import shared
        if shared.enabled():shared.block(r['resource'],wait,reason)
        # Institution access errors stop all managed browser tasks, rather than switching profiles.

def response(status,headers):
    if status in (401,403,429):
        trip('HTTP_'+str(status),retry_after(headers.get('Retry-After') or headers.get('retry-after')))
    elif status in (500,502,503,504):
        # 5xx limited retries handled by API adapter; final error trips separately.
        pass
