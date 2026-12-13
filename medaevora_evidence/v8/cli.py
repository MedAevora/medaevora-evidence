import argparse,json
from ..v3.store import Store
from . import portfolio as P

def main(args):
    p=argparse.ArgumentParser(prog='medaevora-evidence v8');p.add_argument('--workspace',required=True);p.add_argument('--state');s=p.add_subparsers(dest='cmd',required=True)
    s.add_parser('portfolio')
    for n in ('project','handoff'):
        a=s.add_parser(n);a.add_argument('project')
    a=s.add_parser('term-add');a.add_argument('file');a.add_argument('--reviewer',required=True)
    a=s.add_parser('terms');a.add_argument('--concept')
    a=s.add_parser('term-retire');a.add_argument('id')
    v=p.parse_args(args);st=Store(v.workspace,v.state);c=v.cmd
    if c=='portfolio':out=P.portfolio(st)
    elif c=='project':out=P.inspect(st,v.project)
    elif c=='handoff':out=P.handoff(st,v.project)
    elif c=='term-add':out=P.add_term(st,v.file,v.reviewer)
    elif c=='terms':out=P.terms(st,v.concept)
    elif c=='term-retire':out=P.retire(st,v.id)
    print(json.dumps(out,ensure_ascii=False,indent=2));return 0
