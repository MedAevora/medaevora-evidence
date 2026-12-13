import argparse,json
from pathlib import Path
from . import deployment

def main(args):
    p=argparse.ArgumentParser(prog='medaevora-evidence v86');sub=p.add_subparsers(dest='cmd',required=True)
    a=sub.add_parser('preflight');a.add_argument('--workspace');a.add_argument('--output')
    for name in ('session-history','verify-session'):
        a=sub.add_parser(name);a.add_argument('provider')
        if name=='verify-session':a.add_argument('url');a.add_argument('marker')
    for name in ('family-template','family-register','prisma-family'):
        a=sub.add_parser(name);a.add_argument('project');a.add_argument('screen');a.add_argument('path')
        if name=='prisma-family':a.add_argument('family_id')
    a=sub.add_parser('forest');a.add_argument('project');a.add_argument('screen');a.add_argument('analysis');a.add_argument('path')
    v=p.parse_args(args)
    if v.cmd=='preflight':
        r=deployment.report(Path(__file__).resolve().parents[2],v.workspace)
        if v.output:deployment.save_new(v.output,r)
    elif v.cmd in ('session-history','verify-session'):
        from . import session_receipt as S
        r=S.status(v.provider) if v.cmd=='session-history' else S.verify(v.provider,v.url,v.marker)
    elif v.cmd=='forest':
        from . import forest
        r=forest.export(Path(v.project).expanduser().resolve(),v.screen,v.analysis,Path(v.path).expanduser().resolve())
    else:
        from . import families as F
        proj=Path(v.project).expanduser().resolve();path=Path(v.path).expanduser().resolve()
        if v.cmd=='family-template':r=F.template(proj,v.screen,path)
        elif v.cmd=='family-register':r=F.register(proj,v.screen,path)
        else:r=F.export(proj,v.screen,v.family_id,path)
    print(json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False));return 2 if v.cmd=='preflight' and r['blocking_setup_items'] else 0
