"""R2-B01: opt-in multi-collection native evidence, local cooperative trust only.
Independent flat child projects reuse existing Store, approval and run contracts.
The anchor never silently falls back to one collection after a scope plan is enabled.
"""
import argparse
import datetime as dt
import json
import re
from pathlib import Path
from .. import protocol as P
from .. import core
from ..catalog import DB
from ..native_scope import CHINESE_COLLECTIONS
from ..access import approve
from ..count_integrity import read_snapshot

PREFIX='mscope-'
PLAN='scope-plan.json'
POINTER='.scope-plan-approval.json'
PARENT='.scope-parent.json'
MULTI=('cnki','wanfang')

def anchor_path(p):
    p=Path(p)
    if p.is_symlink() or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',p.name) or p.name.startswith(PREFIX):
        raise ValueError('范围主项目必须为工作区内普通、非保留名称项目')
    return core.project(p,create=False)

def source_id(db,collection):return db+':'+collection

def child_name(p,db,collection):
    return PREFIX+P.project_digest(p)[:16]+'-'+collection.lower().replace('_','-')

def children(p):
    return list(p.parent.glob(PREFIX+P.project_digest(p)[:16]+'-*'))

def normalize(spec):
    if not isinstance(spec,dict) or not spec or set(spec)-set(MULTI):raise ValueError('仅支持 CNKI/万方多子库范围计划')
    out={}
    for db,cs in spec.items():
        if not isinstance(cs,list) or len(cs)<2 or any(not isinstance(c,str) or c not in CHINESE_COLLECTIONS[db] for c in cs) or len(cs)!=len(set(cs)):
            raise ValueError('每个拆分数据库须明确列出至少两个不同的受支持规范子库')
        out[db]=sorted(cs)
    return out

def plan_enabled(p):
    p=Path(p)
    return any((p/x).exists() or (p/x).is_symlink() for x in (PLAN,POINTER)) or bool(children(p))

def load_plan(p):
    p=anchor_path(p);x=read_snapshot(p/PLAN);h=core.sha(p/PLAN);marker=read_snapshot(p/POINTER)
    fields={'schema','project_sha256','protocol_sha256','collections','reviewer','approved_at'}
    if not isinstance(x,dict) or set(x)!=fields or type(x['schema']) is not int or x['schema']!=1 or x['project_sha256']!=P.project_digest(p) or not P.text(x['reviewer']) or not P.text(x['approved_at']) or normalize(x['collections'])!=x['collections']:
        raise ValueError('范围计划结构无效')
    if dt.datetime.fromisoformat(x['approved_at']).utcoffset() is None:raise ValueError('范围计划审批时间缺少时区')
    if marker!={'state':'APPROVED','plan_sha256':h,'project_sha256':P.project_digest(p)} or read_snapshot(p/PLAN)!=x or core.sha(p/PLAN)!=h or x['protocol_sha256']!=P.require_approved(p)[2]:raise ValueError('范围计划审批已失效；保留证据并创建新主项目')
    return x,marker['plan_sha256']

def expected_sources(p,x):
    return [(source_id(db,c),db,c,p.parent/child_name(p,db,c)) if c else (db,db,None,p) for db in DB for c in x['collections'].get(db,[None])]

def binding(p,db,c):return {'schema':1,'anchor':p.name,'anchor_sha256':P.project_digest(p),'database':db,'collection':c}

def create(p,spec,reviewer):
    p=anchor_path(p);spec=normalize(spec)
    if not P.text(reviewer):raise ValueError('需要人工审核人')
    with P.edit_lock(p):
        if plan_enabled(p):raise ValueError('已存在范围计划或残留；不能覆盖')
        _,_,ph=P.require_approved(p)
        approve('确认不可原地修改的多子库范围计划：'+P.canonical(spec)+'；每个子库单独审批；补充来源尚未合并')
        if P.require_approved(p)[2]!=ph or plan_enabled(p):raise ValueError('审批期间范围或协议变化')
        x={'schema':1,'project_sha256':P.project_digest(p),'protocol_sha256':ph,'collections':spec,'reviewer':reviewer.strip(),'approved_at':core.now()}
        core.dump(p/PLAN,x);core.dump(p/POINTER,{'state':'APPROVED','plan_sha256':core.sha(p/PLAN),'project_sha256':P.project_digest(p)})
    return prepare(p)

def prepare(p):
    """Idempotent initialization; never overwrites child files or copies approval."""
    p=anchor_path(p)
    with P.edit_lock(p):
        x,h=load_plan(p);proto=P.reset_approval(P.require_approved(p)[0]);out=[]
        for sid,db,c,q in expected_sources(p,x):
            if c is None:continue
            if q.is_symlink():raise ValueError('子项目不能为链接')
            b=binding(p,db,c)
            if not q.exists():
                q.mkdir();core.dump(q/PARENT,b)
            observed=read_snapshot(q/PARENT)
            if not isinstance(observed,dict) or type(observed.get('schema')) is not int or observed!=b:raise ValueError('子项目绑定不符；禁止接管其他目录')
            q=core.project(q)
            if not (q/'protocol.json').exists():core.dump(q/'protocol.json',proto)
            elif P.reset_approval(P.load(q)[0])!=proto:raise ValueError('子项目协议内容与主项目不同')
            f=q/'strategies'/f'{db}.json'
            if f.is_symlink():raise ValueError('子库策略链接异常')
            if not f.exists():
                core.dump(f,{'database':db,'platform':DB[db][0],'channel':'import','query':'','status':'draft','collection':c,'search_settings':{k:'' for k in ('field','match','expansion','filters')}})
            out.append({'source_id':sid,'project':q.name,'database':db,'collection':c})
        if load_plan(p)[1]!=h:raise ValueError('初始化期间范围变化')
    return {'status':'SCOPED_DRAFTS_PREPARED','plan_sha256':h,'children':out,'production_ready':False}

def guard_strategy(p,db,s):
    """Apply to both approval and execution; child cannot switch its scope."""
    p=Path(p)
    if p.name.startswith(PREFIX) or (p/PARENT).exists() or (p/PARENT).is_symlink():
        b=read_snapshot(p/PARENT)
        if not isinstance(b,dict) or type(b.get('schema')) is not int or b['schema']!=1 or not isinstance(b.get('anchor'),str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',b['anchor']):raise ValueError('子项目绑定无效')
        a=anchor_path(p.parent/b['anchor']);x,_=load_plan(a)
        if db not in x['collections'] or b.get('collection') not in x['collections'][db] or b!=binding(a,db,b['collection']) or p.resolve()!=a.parent/child_name(a,db,b['collection']):raise ValueError('子项目数据库或绑定范围不符')
        from ..native_scope import chinese_collection
        if chinese_collection(db,s.get('collection'))!=b['collection'] or P.reset_approval(P.require_approved(p)[0])!=P.reset_approval(P.require_approved(a)[0]):raise ValueError('子项目检索范围或研究协议不符')
    elif plan_enabled(p):
        x,_=load_plan(p)
        if db in x['collections']:raise ValueError('主项目该数据库已拆分；必须在独立子项目执行')

def verified_records(p,allow_empty=False):
    from ..v3.research import verified_run
    p=anchor_path(p);x,h=load_plan(p);rows=[];sources=[];gaps=set();valid=0
    for sid,db,c,q in expected_sources(p,x):
        entry={'source_id':sid,'db':db,'collection':c,'project':q.name,'plan_sha256':h,'state':'UNVERIFIED','count':None}
        try:
            f,a,rs=verified_run(q,db,require_native=True)
            # No legacy count-only fixtures are admissible on the opt-in scoped route.
            if not isinstance(a.get('coverage_basis'),str) or not a['coverage_basis'].strip():raise ValueError('缺少原生覆盖证据')
            if c is not None and (read_snapshot(q/PARENT)!=binding(p,db,c) or a.get('collection')!=c):raise ValueError('子库范围证据不符')
            if any(r.get('database')!=db or not r.get('id') or not r.get('title') for r in rs) or len({r['id'] for r in rs})!=len(rs):raise ValueError('题录身份错误')
            ah=core.sha(f)
            if core.latest_attempt(q,db)!=f.parent or core.sha(f)!=ah:raise ValueError('读取期间快照变化')
            entry.update(state=a['status'],count=len(rs),audit_sha256=ah,run=f.parent.name,strategy_approval_sha256=a['strategy_approval_sha256'])
            rows.extend({**r,'source_id':sid,'record_key':f'{sid}:{f.parent.name}:{i}'} for i,r in enumerate(rs));valid+=1
        except (OSError,ValueError,KeyError,TypeError):gaps.add(db)
        sources.append(entry)
    if load_plan(p)[1]!=h:raise ValueError('聚合期间范围计划变化')
    if not valid and not allow_empty:raise ValueError('没有已核验范围快照')
    if len({r['record_key'] for r in rows})!=len(rows):raise ValueError('来源键冲突')
    return rows,sources,sorted(gaps)

def main(args=None):
    ap=argparse.ArgumentParser(prog='medaevora-evidence r2');sub=ap.add_subparsers(dest='cmd',required=True)
    c=sub.add_parser('scope-create');c.add_argument('project');c.add_argument('spec');c.add_argument('--reviewer',required=True)
    for name in ('scope-prepare','scope-status'):
        c=sub.add_parser(name);c.add_argument('project')
    from . import supplements as B
    c=sub.add_parser('pilot-check');c.add_argument('project')
    c=sub.add_parser('supplement-create');c.add_argument('project');c.add_argument('spec');c.add_argument('--reviewer',required=True)
    for name in ('supplement-status','supplement-links'):
        c=sub.add_parser(name);c.add_argument('project')
    c=sub.add_parser('registry-submit');c.add_argument('project');c.add_argument('role',choices=['A','B']);c.add_argument('decisions');c.add_argument('--reviewer',required=True)
    c=sub.add_parser('registry-reconcile');c.add_argument('project');c.add_argument('decisions');c.add_argument('--reviewer',required=True)
    a=ap.parse_args(args);p=Path(a.project)
    if a.cmd=='scope-create':out=create(p,read_snapshot(a.spec),a.reviewer)
    elif a.cmd=='scope-prepare':out=prepare(p)
    elif a.cmd=='pilot-check':
        from .pilot import check
        out=check(p);print(json.dumps(out,ensure_ascii=False,indent=2));return 0 if out['local_evidence_complete'] else 2
    elif a.cmd=='supplement-create':out=B.create(p,read_snapshot(a.spec),a.reviewer)
    elif a.cmd=='supplement-status':out=B.status(p)
    elif a.cmd=='supplement-links':out=B.links(p)
    elif a.cmd=='registry-submit':out=B.submit(p,a.role,a.reviewer,a.decisions)
    elif a.cmd=='registry-reconcile':out=B.reconcile(p,a.reviewer,a.decisions)
    else:
        rows,sources,gaps=verified_records(p,allow_empty=True);out={'status':'SCOPED_PARTIAL' if gaps else 'SCOPED_NATIVE_COUNTS_VERIFIED','sources':sources,'unverified_databases':gaps,'identified_records':len(rows),'production_ready':False}
    print(json.dumps(out,ensure_ascii=False,indent=2));return 2 if out['status']=='SCOPED_PARTIAL' else 0
