import argparse,json
from .recovery import diagnose,profile_guide
from ..v3.store import Store
from ..v86.deployment import save_new

def main(args):
    p=argparse.ArgumentParser(prog='medaevora-evidence v861');p.add_argument('--workspace');p.add_argument('--state');s=p.add_subparsers(dest='cmd',required=True)
    a=s.add_parser('job-guide');a.add_argument('id');a.add_argument('--output');a=s.add_parser('profile-guide');a.add_argument('provider');a.add_argument('--output');v=p.parse_args(args)
    if v.cmd=='job-guide':
        if not v.workspace:p.error('job-guide requires --workspace')
        r=diagnose(Store(v.workspace,v.state),v.id)
    else:r=profile_guide(v.provider)
    if v.output:save_new(v.output,r)
    print(json.dumps(r,ensure_ascii=False,indent=2));return 0
