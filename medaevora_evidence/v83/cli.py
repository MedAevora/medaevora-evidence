import argparse,json
from ..v3.store import Store
from ..core import read
from . import candidates as C,appraisal as A

def main(args):
    p=argparse.ArgumentParser(prog='medaevora-evidence v83');p.add_argument('--workspace',required=True);p.add_argument('--state');s=p.add_subparsers(dest='cmd',required=True)
    def add(name):
        a=s.add_parser(name);a.add_argument('project');a.add_argument('screen');return a
    a=add('packet');a.add_argument('kind',choices=['title','extract']);a.add_argument('--record');a.add_argument('--metric',choices=sorted(C.FIELDS));a.add_argument('--task',help='提取结局任务 JSON')
    a=add('candidate');a.add_argument('packet');a.add_argument('role',choices=['A','B']);a.add_argument('model');a.add_argument('file')
    a=add('compare');a.add_argument('packet')
    a=add('benchmark');a.add_argument('packet')
    for name in ('moderator','appraise-domains'):
        a=add(name);a.add_argument('analysis');a.add_argument('file');a.add_argument('--reviewer',required=True)
    v=p.parse_args(args);pr=Store(v.workspace,v.state).path(v.project)
    if v.cmd=='packet':out=C.make_packet(pr,v.screen,v.kind,v.record,v.metric,read(v.task) if v.task else None)
    elif v.cmd=='candidate':out=C.submit(pr,v.screen,v.packet,v.role,v.model,v.file)
    elif v.cmd=='compare':out=C.compare(pr,v.screen,v.packet)
    elif v.cmd=='benchmark':out=C.benchmark(pr,v.screen,v.packet)
    elif v.cmd=='appraise-domains':out=A.save(pr,v.screen,v.analysis,v.file,v.reviewer)
    else:
        from .statistics import run
        out=run(pr,v.screen,v.analysis,v.file,v.reviewer)
    print(json.dumps(out,ensure_ascii=False,indent=2,allow_nan=False));return 0
