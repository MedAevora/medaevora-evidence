import argparse,json
from pathlib import Path
from . import quality as Q

def main(args):
    p=argparse.ArgumentParser(prog='medaevora-evidence v863');s=p.add_subparsers(dest='cmd',required=True)
    for cmd in ('contract-template','contract-register','extraction-template','assessment-template','assessment-register','report','verify'):
        a=s.add_parser(cmd);a.add_argument('project');a.add_argument('screen')
        if cmd=='contract-template':a.add_argument('family')
        if cmd=='extraction-template':a.add_argument('contract')
        if cmd.startswith('assessment') or cmd in ('report','verify'):a.add_argument('analysis')
        if cmd in ('report','verify'):a.add_argument('assessment')
        a.add_argument('path')
    a=p.parse_args(args);proj=Path(a.project).expanduser().resolve();path=Path(a.path).expanduser().resolve()
    if a.cmd=='contract-template':r=Q.template(proj,a.screen,a.family,path)
    elif a.cmd=='contract-register':r=Q.register(proj,a.screen,path)
    elif a.cmd=='extraction-template':r=Q.extraction_template(proj,a.screen,a.contract,path)
    elif a.cmd=='assessment-template':r=Q.assessment_template(proj,a.screen,a.analysis,path)
    elif a.cmd=='assessment-register':r=Q.save_assessment(proj,a.screen,a.analysis,path)
    elif a.cmd=='report':r=Q.export(proj,a.screen,a.analysis,a.assessment,path)
    else:r=Q.verify(proj,a.screen,a.analysis,a.assessment,path)
    print(json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False));return 0
