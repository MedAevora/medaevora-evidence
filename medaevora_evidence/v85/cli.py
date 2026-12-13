import argparse,json
from pathlib import Path
from . import sessions,prisma

def main(args):
    p=argparse.ArgumentParser(prog='medaevora-evidence v85');sub=p.add_subparsers(dest='cmd',required=True)
    for n in ('login','session-status','verify-session'):
        a=sub.add_parser(n);a.add_argument('provider')
        if n=='verify-session':a.add_argument('url');a.add_argument('marker')
    sub.add_parser('login-wizard')
    a=sub.add_parser('prisma');a.add_argument('project');a.add_argument('screen');a.add_argument('output')
    v=p.parse_args(args)
    if v.cmd=='login-wizard':r=sessions.wizard()
    elif v.cmd=='login':r=sessions.login(v.provider)
    elif v.cmd=='session-status':r=sessions.status(v.provider)
    elif v.cmd=='verify-session':r=sessions.verify(v.provider,v.url,v.marker)
    else:r=prisma.export(Path(v.project).expanduser().resolve(),v.screen,Path(v.output).expanduser().resolve())
    print(json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False));return 0
