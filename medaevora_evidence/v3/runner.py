"""Managed local worker. Execution is explicit and secrets stay in the local process.
No credentials are read from the keychain by the web/MCP interfaces.
"""
import concurrent.futures, json, os, subprocess, sys, time
from .store import DONE,strict_json
from ..access import get_provider, profile, KEYS
from ..core import read, sha, reserve_attempt, dump

def execute(st,r,headed=False,timeout=3600):
    from ..v861.recovery import execution
    with execution(st,r['id'],'worker'):
        return _execute(st,r,headed,timeout)

def _execute(st,r,headed=False,timeout=3600):
    from ..v87 import shared
    jid=r['id']; state='FAILED'; detail={}
    try:
        p=st.path(r['project']); attempt=reserve_attempt(p,r['db'],jid)
        if st.stop_request(jid):
            state='INTERRUPTED';detail={'reason':'stop_before_launch'}
        elif shared.enabled() and shared.blocked(r['resource']):
            state='BLOCKED';detail={'reason':'shared_circuit_open'}
        elif st.snapshot(r['project'],r['db'])!=strict_json(r['body']):
            state='STALE'; detail={'reason':'approval_snapshot_changed'}
        else:
            p=st.path(r['project']); pol=st.policy(r['db']); env=os.environ.copy()
            for k in ('METASEARCH_PROFILE','METASEARCH_ALLOWED_ORIGINS','METASEARCH_BROWSER_EXECUTABLE','METASEARCH_BROWSER_CHANNEL','METASEARCH_V3_JOB','METASEARCH_V3_WORKSPACE','METASEARCH_V3_STATE','METASEARCH_V3_RUN'):
                env.pop(k,None)
            env.update(METASEARCH_V3_JOB=jid,METASEARCH_V3_WORKSPACE=str(st.workspace),METASEARCH_V3_STATE=str(st.state),METASEARCH_V3_RUN=str(attempt))
            if r['channel']=='browser':
                cfg=get_provider(pol['provider']); env['METASEARCH_PROFILE']=str(profile(pol['provider'])); env['METASEARCH_ALLOWED_ORIGINS']=','.join(cfg['origins'])
            args=[sys.executable,'-m','medaevora_evidence','run',str(p),r['db']]+(['--headed'] if headed else [])
            cp=subprocess.run(args,env=env,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=timeout)
            # Only allow safe summary fields, never raw stdout, exceptions, credentials or URLs.
            try: a=json.loads(cp.stdout)
            except (ValueError,TypeError): a={}
            # Child output is untrusted: allow only known scalar summary values.
            if not isinstance(a,dict): a={}
            detail={k:a.get(k) for k in ('hits','received') if type(a.get(k)) is int and a[k]>=0}
            if a.get('status') in ('COMPLETE','ZERO_CONFIRMED','PARTIAL','ACCESS_REQUIRED','FAILED','UNVERIFIED','NOT_EXECUTED'): detail['status']=a['status']
            import datetime as dt
            for k in ('started_at','ended_at'):
                v=a.get(k)
                if isinstance(v,str) and len(v)<=40:
                    try: dt.datetime.fromisoformat(v); detail[k]=v
                    except ValueError: pass
            detail['exit_code']=cp.returncode
            state=a.get('status') if cp.returncode==0 and a.get('status') in DONE else 'INCOMPLETE'
            if state in DONE:
                from .research import verified_run
                try:
                    f,audit,rows=verified_run(p,r['db'],require_publication=False)
                    if f.parent!=attempt or any(audit.get(k)!=a.get(k) for k in ('started_at','status','hits','received')) or audit.get('managed_job')!=jid or st.snapshot(r['project'],r['db'])!=strict_json(r['body']): raise ValueError('run or approval mismatch')
                    detail['audit_sha256']=sha(f); detail['run']=f.parent.name
                except (ValueError,OSError,KeyError): state='INCOMPLETE';detail['reason']='final_snapshot_verification_failed'
            if (shared.enabled() and shared.blocked(r['resource'])) or any(x['name'] in (r['resource'],'global') and x['reason'] for x in st.list()['brakes']): state='BLOCKED'
            elif a.get('status')=='ACCESS_REQUIRED':
                st.block(r['resource'],60,'ACCESS_REQUIRED'); state='BLOCKED'
                if shared.enabled():shared.block(r['resource'],60,'ACCESS_REQUIRED')
            elif a.get('status')=='NOT_EXECUTED': state='FAILED'
    except subprocess.TimeoutExpired:
        state='INTERRUPTED'; st.block(r['resource'],60,'WORKER_TIMEOUT_VERIFY_ORPHAN'); detail={'reason':'timeout; verify no orphan browser process before retry'}
        if shared.enabled():shared.block(r['resource'],60,'WORKER_TIMEOUT_VERIFY_ORPHAN')
    except Exception as e:
        state='FAILED'; detail={'error_type':type(e).__name__}
    state=st.finish(jid,state,detail)
    if state in DONE:
        # Failure after the queue commit leaves the snapshot unpublished and unusable downstream.
        # A human must review/re-run; never fabricate this receipt.
        try:
            if sha(attempt/'audit.json')!=detail['audit_sha256']:raise ValueError('audit changed')
            dump(attempt/'publication.json',{'job':jid,'status':state,'audit_sha256':detail['audit_sha256']})
        except (OSError,ValueError,KeyError):
            with st.tx() as c:st.event(c,jid,'PUBLICATION_REQUIRED',{'reason':'final_receipt_not_written'})
    try:
        from ..v4.evolution import learn
        learn(st)
    except (OSError, ValueError, KeyError, __import__('sqlite3').Error):
        pass  # experience collection is noncritical; manual learn can recover observations
    return state

def drain(st,workers=2,watch=False,headed=False):
    if not 1<=workers<=4: raise ValueError('workers must be 1–4')
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        pending=set()
        while True:
            for f in list(pending):
                if f.done(): f.result(); pending.remove(f)
            while len(pending)<workers:
                r=st.claim()
                if not r: break
                pending.add(pool.submit(execute,st,r,headed))
            if not pending and not watch: return st.list()
            time.sleep(.3 if pending else 1)
