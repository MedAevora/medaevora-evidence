import argparse,json,uuid
from ..v3.store import Store
from ..core import read,dump,sha,now
from ..access import approve
from ..v7 import meta
from ..v7.review import uid
from . import acceptance as A

def analyze(p,sid,aid,spec,reviewer):
    from .statistics import mixed
    if not reviewer.strip() or set(spec)!= {'rationale','moderators'} or not isinstance(spec['rationale'],str) or not spec['rationale'].strip():raise ValueError('需人工审核者及预先指定的模型依据')
    base=meta.run(p,sid,aid); out=mixed(base['studies'],spec['moderators'])
    approve('本人确认预设协变量、独立研究、模型和探索性分析限制')
    if meta.run(p,sid,aid)['extraction_audit_sha256']!=base['extraction_audit_sha256']:raise ValueError('源提取变化')
    dest=p/'v7'/'screen'/uid(sid)/'analysis'/uid(aid)/'v842'/uuid.uuid4().hex;dest.mkdir(parents=True)
    dump(dest/'spec.json',spec);out.update(metric=base['metric'],id=dest.name,reviewer=reviewer,at=now(),spec_sha256=sha(dest/'spec.json'),extraction_audit_sha256=base['extraction_audit_sha256']);dump(dest/'result.json',out);return out

def main(args):
    p=argparse.ArgumentParser(prog='medaevora-evidence v842');p.add_argument('--workspace',required=True);p.add_argument('--state');s=p.add_subparsers(dest='cmd',required=True)
    a=s.add_parser('mixed');a.add_argument('project');a.add_argument('screen');a.add_argument('analysis');a.add_argument('spec');a.add_argument('--reviewer',required=True)
    a=s.add_parser('attest');a.add_argument('project');a.add_argument('database');a.add_argument('spec')
    a=s.add_parser('guide');a.add_argument('project');a.add_argument('database')
    a=s.add_parser('status');a.add_argument('project')
    a=s.add_parser('report');a.add_argument('project');a.add_argument('output')
    v=p.parse_args(args);st=Store(v.workspace,v.state)
    if v.cmd=='mixed':out=analyze(st.path(v.project),v.screen,v.analysis,read(v.spec),v.reviewer)
    elif v.cmd=='attest':out=A.attest(st,v.project,v.database,read(v.spec))
    elif v.cmd=='guide':out=A.wizard(st,v.project,v.database)
    elif v.cmd=='status':out=A.summary(st,v.project)
    else:out=A.report(st,v.project,v.output)
    print(json.dumps(out,ensure_ascii=False,indent=2,allow_nan=False));return 0
