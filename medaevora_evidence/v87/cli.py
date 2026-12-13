import argparse,json
from pathlib import Path
from . import health,shared
from ..access import approve
from ..v86.deployment import save_new

def main(args):
    p=argparse.ArgumentParser(prog='medaevora-evidence v87');s=p.add_subparsers(dest='cmd',required=True)
    a=s.add_parser('health');a.add_argument('--workspace');a.add_argument('--output')
    a=s.add_parser('browser-probe');a.add_argument('--executable');a.add_argument('--headed',action='store_true');a.add_argument('--output')
    s.add_parser('shared-status');a=s.add_parser('shared-reset');a.add_argument('resource',choices=sorted(shared.RESOURCES))
    a=p.parse_args(args)
    if a.cmd=='health':r=health.env_health(Path(__file__).resolve().parents[2],a.workspace)
    elif a.cmd=='browser-probe':
        approve('只启动本人信任的完整 Chromium，在临时目录运行合成测试；不使用机构 Profile 或导航网站')
        r=health.browser_probe(a.executable,a.headed)
    elif a.cmd=='shared-status':r=shared.status()
    else:approve('确认所有受管任务和残留进程停止，访问限制原因已处理，并遵守服务端等待时间');shared.clear(a.resource);r=shared.status()
    if getattr(a,'output',None):save_new(a.output,r)
    print(json.dumps(r,ensure_ascii=False,indent=2));return 2 if r.get('state') in ('SETUP_ACTION_REQUIRED','BROWSER_LAUNCH_FAILED','SYNTHETIC_DOM_FAILED') else 0
