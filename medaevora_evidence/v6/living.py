"""Local recurring proposal scheduler. No unattended approval, network, or policy changes.
Cycles are atomic in the V3 SQLite state; a failed round never advances the baseline.
"""
import datetime as dt
import json
import uuid
from pathlib import Path
from ..catalog import DB
from ..core import read, dump, sha, now, authorized, text_hash, project
from ..v3.store import ident, resource, DONE, digest
from ..v3.research import verified_run


def utc(value):
    d=dt.datetime.fromisoformat(value)
    if d.tzinfo is None: raise ValueError('时间必须带时区，例如 +08:00')
    return d.astimezone(dt.timezone.utc)


def init(st):
    with st.tx() as c:
        c.execute('CREATE TABLE IF NOT EXISTS living_plans(id TEXT PRIMARY KEY, project TEXT NOT NULL, body TEXT NOT NULL, enabled INTEGER NOT NULL, due TEXT NOT NULL)')
        c.execute('CREATE TABLE IF NOT EXISTS living_cycles(id TEXT PRIMARY KEY, plan TEXT NOT NULL, body TEXT NOT NULL, state TEXT NOT NULL, created TEXT NOT NULL, result TEXT)')
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS living_one_open ON living_cycles(plan) WHERE state='OPEN'")


def ref(p,db):
    from ..r2.scopes import plan_enabled,PREFIX
    from ..r2.supplements import enabled
    if enabled(p) or plan_enabled(p) or Path(p).name.startswith(PREFIX):raise ValueError('多子库 Living Review 尚未实现')
    f,a,rows=verified_run(p,db)
    x={'run':f.parent.name,'audit_sha256':sha(f),'records_sha256':sha(f.parent/'records.json'),'ended_at':a['ended_at']}
    load_ref(p,db,x)
    return x


def load_ref(p,db,x):
    if db not in DB: raise ValueError('未知数据库')
    run=x['run']
    if not isinstance(run,str) or not run or run in ('.','..') or '/' in run or '\\' in run: raise ValueError('无效快照 ID')
    base=(Path(p)/'runs'/db).resolve(); f=base/run/'audit.json'
    if f.resolve().parent.parent!=base or sha(f)!=x['audit_sha256']: raise ValueError('历史快照损坏')
    from ..count_integrity import read_snapshot,verify_counts,verify_manifest,verify_native_evidence,COUNT_REVISION
    from ..core import RECORD_PARSER_REVISION,verify_publication
    if f.parent.is_symlink() or f.is_symlink():raise ValueError('历史快照路径异常')
    a=read_snapshot(f); rs=f.parent/'records.json'
    if a.get('record_parser_revision')!=RECORD_PARSER_REVISION or a.get('count_integrity_revision')!=COUNT_REVISION:raise ValueError('历史快照须按当前版本核验')
    verify_publication(f.parent,a);verify_manifest(f.parent,a.get('files',[]))
    if a['database']!=db or a['status'] not in DONE or sha(rs)!=x['records_sha256'] or a['ended_at']!=x['ended_at']: raise ValueError('历史快照无效')
    files=a.get('files',[])
    if not any(y['file']=='records.json' and y['sha256']==x['records_sha256'] for y in files): raise ValueError('题录未审计')
    for y in files:
        path=(f.parent/y['file']).resolve()
        if not path.is_relative_to(f.parent.resolve()) or sha(path)!=y['sha256']: raise ValueError('原始证据损坏')
    rows=read_snapshot(rs);verify_counts(a,rows,db);verify_native_evidence(f.parent,a,rows)
    if len(rows)!=a['hits'] or len(rows)!=a['received'] or any(r.get('database')!=db or not r.get('id') or not r.get('title') for r in rows) or len({r['id'] for r in rows})!=len(rows): raise ValueError('历史题录计数或身份异常')
    return a,rows


def lock(p,dbs):
    from ..r2.scopes import plan_enabled,PREFIX
    from ..r2.supplements import enabled
    if enabled(p) or plan_enabled(p) or Path(p).name.startswith(PREFIX):raise ValueError('多子库 Living Review 尚未实现；请逐来源重新检索及在主项目重建审核版本')
    return {'protocol':sha(p/'protocol.json'),'strategies':{d:sha(p/'strategies'/f'{d}.json') for d in dbs}}


def create(st,name,dbs,days,first_due,operator):
    init(st); p=st.path(name); due=utc(first_due)
    if type(days)!=int or not 1<=days<=365 or not operator.strip() or not dbs or len(set(dbs))!=len(dbs) or any(d not in DB for d in dbs): raise ValueError('需有效数据库、1–365天间隔和实际操作者')
    dbs=sorted(dbs); locked=lock(p,dbs); baseline={}
    for d in dbs:
        st.snapshot(name,d); baseline[d]=ref(p,d)
    if lock(p,dbs)!=locked: raise ValueError('策略已变更')
    body={'dbs':dbs,'days':days,'lock':locked,'baseline':baseline,'operator':operator,'created':now(),'mode':'FULL_RERUN_PROPOSALS_ONLY'}
    pid=uuid.uuid4().hex
    with st.tx() as c:
        # Avoid overlapping schedules for the same project/source, even if paused.
        for row in c.execute('SELECT body FROM living_plans WHERE project=? AND enabled<>-1',(name,)):
            if set(json.loads(row[0])['dbs']) & set(dbs): raise ValueError('已有重叠计划；使用原计划或先归档')
        c.execute('INSERT INTO living_plans VALUES(?,?,?,?,?)',(pid,name,json.dumps(body),1,due.isoformat()))
    return {'id':pid,'project':name,'due':due.isoformat(),**body}


def listing(st):
    init(st)
    with st.tx() as c:
        plans=[{**dict(r),'body':json.loads(r['body'])} for r in c.execute('SELECT * FROM living_plans ORDER BY due')]
        cycles=[{**dict(r),'body':json.loads(r['body']),'result':json.loads(r['result']) if r['result'] else None} for r in c.execute('SELECT * FROM living_cycles ORDER BY created DESC LIMIT 200')]
    return {'plans':plans,'cycles':cycles,'note':'仅本地计划与提案；不自动审批或启动数据库访问。'}


def pause(st,pid,enabled):
    if type(enabled) is not bool:raise ValueError('暂停/恢复必须为明确布尔值')
    init(st)
    with st.tx() as c:
        if c.execute('UPDATE living_plans SET enabled=? WHERE id=? AND enabled<>-1',(int(enabled),ident(pid))).rowcount!=1: raise ValueError('计划不存在')
    return {'id':pid,'enabled':enabled,'note':'暂停仅阻止新轮次；现有 V3 任务需单独取消。'}


def tick(st,at=None):
    init(st); t=utc(at or now()); out=[]
    for plan in listing(st)['plans']:
        pid=plan['id']; b=plan['body']; name=plan['project']
        if plan['enabled']!=1 or utc(plan['due'])>t: continue
        try:
            p=st.path(name)
            if lock(p,b['dbs'])!=b['lock']: raise ValueError('STRATEGY_CHANGED')
            for d in b['dbs']: load_ref(p,d,b['baseline'][d])
            snaps={d:st.snapshot(name,d) for d in b['dbs']}
            with st.tx() as c:
                current=c.execute('SELECT * FROM living_plans WHERE id=?',(pid,)).fetchone()
                if not current or current['enabled']!=1 or json.loads(current['body'])!=b or utc(current['due'])>t: continue
                if c.execute("SELECT 1 FROM living_cycles WHERE plan=? AND state='OPEN'",(pid,)).fetchone(): continue
                if c.execute("SELECT 1 FROM jobs WHERE project=? AND db IN ("+','.join('?' for _ in b['dbs'])+") AND state IN ('PROPOSED','APPROVED','RUNNING')",(name,*b['dbs'])).fetchone(): raise ValueError('EXISTING_ACTIVE_JOB')
                cid=uuid.uuid4().hex; jobs={}
                for d,s in snaps.items():
                    jid=uuid.uuid4().hex; jobs[d]=jid
                    c.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?,?,?)',(jid,name,d,s['channel'],resource(d,s['channel']),json.dumps(s),'PROPOSED',t.isoformat(),t.isoformat(),None,None));st.event(c,jid,'LIVING_PROPOSED',{'cycle':cid})
                body={'jobs':jobs,'baseline':b['baseline'],'lock':b['lock'],'project':name,'scheduled_due':current['due']}
                c.execute('INSERT INTO living_cycles VALUES(?,?,?,?,?,?)',(cid,pid,json.dumps(body),'OPEN',t.isoformat(),None))
            out.append({'plan':pid,'cycle':cid,'jobs':jobs,'status':'AWAITING_LOCAL_APPROVAL'})
        except (ValueError,OSError,KeyError,TypeError) as e:
            out.append({'plan':pid,'status':'NEEDS_REVIEW','reason':str(e) if str(e) in ('STRATEGY_CHANGED','EXISTING_ACTIVE_JOB') else type(e).__name__})
    return {'at':t.isoformat(),'proposals':out}


def diff(p,db,old,new):
    a,x=load_ref(p,db,old); b,y=load_ref(p,db,new)
    if any(a.get(k)!=b.get(k) for k in ('query','platform','channel','protocol_sha256','collection','search_settings','native_scope','strategy_approval_sha256')) or utc(b['ended_at'])<=utc(a['ended_at']): raise ValueError('不能比较不同策略或非后续快照')
    before={r['id']:r for r in x}; after={r['id']:r for r in y}; common=before.keys()&after.keys()
    fields=('title','authors','year','journal','doi','pmid','abstract','volume','issue','pages','type')
    changed=[{'id':k,'fields':[f for f in fields if before[k].get(f)!=after[k].get(f)],'before':before[k],'after':after[k]} for k in sorted(common) if any(before[k].get(f)!=after[k].get(f) for f in fields)]
    return {'db':db,'baseline':old,'current':new,'old_count':len(x),'new_count':len(y),'new_candidates':[after[k] for k in sorted(after.keys()-before.keys())],'not_seen_now':[before[k] for k in sorted(before.keys()-after.keys())],'metadata_changes':changed,'unchanged':len(common)-len(changed),'note':'同库原生 ID 比较；新出现不是新发表或纳入，未再检出不是撤稿或排除；跨库仍需去重。'}


def collect(st,cid):
    init(st); cid=ident(cid)
    with st.tx() as c:
        row=c.execute('SELECT * FROM living_cycles WHERE id=?',(cid,)).fetchone()
        if not row: raise ValueError('轮次不存在')
        if row['state']!='OPEN': return {'cycle':cid,'state':row['state'],'result':json.loads(row['result']) if row['result'] else None}
        b=json.loads(row['body']); plan=c.execute('SELECT * FROM living_plans WHERE id=?',(row['plan'],)).fetchone(); pb=json.loads(plan['body'])
    jobs={d:st.row(j) for d,j in b['jobs'].items()}; states={d:j['state'] for d,j in jobs.items()}
    if any(s not in DONE for s in states.values()): return {'cycle':cid,'state':'OPEN','jobs':states,'note':'未全部完整；不推进基线。失败任务须关闭本轮并重新安排。'}
    p=st.path(b['project'])
    if lock(p,pb['dbs'])!=b['lock']: raise ValueError('策略已变化，不能更新基线')
    new={}; changes={}
    for d,j in jobs.items():
        x=ref(p,d); result=json.loads(j['result'] or '{}')
        if result.get('audit_sha256')!=x['audit_sha256'] or result.get('run')!=x['run']: raise ValueError('最近快照不是本轮已核验任务')
        new[d]=x; changes[d]=diff(p,d,b['baseline'][d],x)
    if lock(p,pb['dbs'])!=b['lock']: raise ValueError('策略已变化')
    report={'cycle':cid,'project':b['project'],'at':now(),'changes':changes,'scope':'NATIVE_FULL_SNAPSHOT_DIFF_NOT_PRISMA','requires_screening':True}
    path=p/'v6'/'cycles'/cid/'delta.json'
    # Hold transaction during publication; idempotent replay after a crash before commit.
    with st.tx() as c:
        cur=c.execute('SELECT state FROM living_cycles WHERE id=?',(cid,)).fetchone()
        if cur[0]!='OPEN': raise ValueError('轮次已被其他操作者处理')
        if json.loads(c.execute('SELECT body FROM living_plans WHERE id=?',(row['plan'],)).fetchone()[0])!=pb: raise ValueError('计划已变化')
        dump(path,report); summary={'report':str(path.relative_to(p)),'sha256':sha(path),'counts':{d:{k:len(x[k]) for k in ('new_candidates','not_seen_now','metadata_changes')} for d,x in changes.items()}}
        pb['baseline']=new; due=utc(now())+dt.timedelta(days=pb['days'])
        c.execute('UPDATE living_plans SET body=?,due=? WHERE id=?',(json.dumps(pb),due.isoformat(),row['plan']))
        c.execute("UPDATE living_cycles SET state='COMPLETE',result=? WHERE id=?",(json.dumps(summary),cid))
    return {'cycle':cid,'state':'COMPLETE',**summary}


def abandon(st,cid):
    init(st)
    with st.tx() as c:
        row=c.execute('SELECT * FROM living_cycles WHERE id=? AND state=?',(ident(cid),'OPEN')).fetchone()
        if not row: raise ValueError('无开放轮次')
        for j in json.loads(row['body'])['jobs'].values():
            if c.execute('SELECT state FROM jobs WHERE id=?',(j,)).fetchone()[0] in ('PROPOSED','APPROVED','RUNNING'): raise ValueError('先取消未运行任务并等待运行任务结束')
        c.execute("UPDATE living_cycles SET state='ABANDONED',result=? WHERE id=?",(json.dumps({'reason':'operator abandoned; baseline unchanged'}),cid))
        c.execute('UPDATE living_plans SET enabled=0 WHERE id=?',(row['plan'],))
    return {'cycle':cid,'state':'ABANDONED','note':'基线不变，计划暂停；核实问题后恢复。'}


def incremental_draft(st,name,child,end,overlap=14):
    """Separate project, no inherited approval. EDAT is not all updates."""
    p=st.path(name); old=ref(p,'pubmed'); a,_=load_ref(p,'pubmed',old); stop=dt.date.fromisoformat(end); last=utc(a['ended_at']).date()
    if type(overlap)!=int or not 0<=overlap<=365 or stop<last or stop>dt.datetime.now(dt.timezone.utc).date(): raise ValueError('日期或重叠窗口不合法')
    dst=st.workspace/ident(child); dst.mkdir(exist_ok=False); project(dst)
    from ..protocol import reset_approval,load
    proto=reset_approval(load(p)[0])
    dump(dst/'protocol.json',proto)
    start=last-dt.timedelta(days=overlap); s=read(p/'strategies'/'pubmed.json')
    s['query']=f'({a["query"]}) AND ("{start:%Y/%m/%d}"[edat] : "{stop:%Y/%m/%d}"[edat])'; s['status']='draft'
    from ..search_strategy import reset
    s=reset(s);s['question_translation_reviewed']=False
    s.update(limits_justified=False,known_study_validation=[],known_study_validation_note='',press_review_note='')
    dump(dst/'strategies'/'pubmed.json',s)
    x={'parent':name,'child':child,'baseline':old,'start':str(start),'end':end,'query':s['query'],'status':'DRAFT_NOT_APPROVED','note':'EDAT 只覆盖入库日期；单独审批运行，不合并成全库快照，不替代周期整库重检。'};dump(dst/'v6'/'incremental_origin.json',x);return x


def archive(st,pid):
    init(st)
    with st.tx() as c:
        if c.execute("SELECT 1 FROM living_cycles WHERE plan=? AND state='OPEN'",(ident(pid),)).fetchone(): raise ValueError('先关闭开放轮次')
        if c.execute('UPDATE living_plans SET enabled=-1 WHERE id=? AND enabled<>-1',(pid,)).rowcount!=1: raise ValueError('计划不存在或已归档')
    return {'id':pid,'status':'ARCHIVED','note':'历史轮次保留；新策略须建立新基线和新计划。'}


def incremental_delta(st,child):
    p=st.path(child); origin=read(p/'v6'/'incremental_origin.json'); parent=st.path(origin['parent'])
    if origin['child']!=child: raise ValueError('增量项目身份不匹配')
    a,old=load_ref(parent,'pubmed',origin['baseline']); f,b,rows=verified_run(p,'pubmed')
    if b['query']!=origin['query'] or b['platform']!=a['platform'] or b['channel']!=a['channel']: raise ValueError('增量执行与草案来源不匹配')
    # Verify both snapshots independently, not a claim of full coverage.
    x=ref(p,'pubmed'); _,rows=load_ref(p,'pubmed',x)
    before={r['id']:r for r in old}; new=[r for r in rows if r['id'] not in before]; changed=[r for r in rows if r['id'] in before and r!=before[r['id']]]
    out={'parent':origin['parent'],'child':child,'baseline':origin['baseline'],'incremental':x,'new_candidates':new,'changed_candidates':changed,'matched_count':len(rows)-len(new),'scope':'EDAT_WINDOW_ONLY','note':'不报告消失记录、不推进整库基线、不自动合并；延迟标引或修订仍可能漏检。'}
    path=p/'v6'/'incremental_results'/f.parent.name/'delta.json';dump(path,out);return {'output':str(path.relative_to(p)),'sha256':sha(path),'new_candidates':len(new),'changed_candidates':len(changed),'scope':out['scope']}


def poll(st):
    """Collect completed rounds and generate due proposals. No database requests."""
    collected=[]
    for c in listing(st)['cycles']:
        if c['state']!='OPEN': continue
        try:
            result=collect(st,c['id'])
            if result['state']=='COMPLETE':collected.append(result)
        except (ValueError,OSError,KeyError,TypeError) as e:
            collected.append({'cycle':c['id'],'state':'NEEDS_REVIEW','reason':type(e).__name__})
    return {'collected':collected,**tick(st)}
