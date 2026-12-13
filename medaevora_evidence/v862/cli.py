import argparse,json
from ..v3.store import Store
from ..access import approve
from ..catalog import DB
from . import control as C,batches as B

def main(args):
    p=argparse.ArgumentParser(prog='medaevora-evidence v862');p.add_argument('--workspace',required=True);p.add_argument('--state');s=p.add_subparsers(dest='cmd',required=True)
    for n in ('stop','status','browser-handoff'):
        a=s.add_parser(n);a.add_argument('job')
        if n=='stop':a.add_argument('--action',choices=['pause','cancel'],default='pause')
    a=s.add_parser('handoff-export');a.add_argument('project');a.add_argument('db',choices=DB);a.add_argument('output')
    a=s.add_parser('handoff-import');a.add_argument('file')
    for n in ('batch-init','batch-submit','batch-status','batch-finalize'):
        a=s.add_parser(n);a.add_argument('project');a.add_argument('screen');a.add_argument('packet');a.add_argument('role',choices=['A','B'])
        if n=='batch-init':a.add_argument('model');a.add_argument('--size',type=int,default=25)
        if n=='batch-submit':a.add_argument('batch');a.add_argument('file')
    v=p.parse_args(args);st=Store(v.workspace,v.state);n=v.cmd
    if n=='stop':approve('请求合作式停止；不会强杀或自动重启 '+v.job);out=st.request_stop(v.job,v.action)
    elif n=='status':out=C.status(st,v.job)
    elif n=='browser-handoff':out=C.browser_handoff(st,v.job)
    elif n=='handoff-export':out=C.handoff_export(st,v.project,v.db,v.output)
    elif n=='handoff-import':approve('仅导入为待审批任务；不会执行网络请求');out=C.handoff_import(st,v.file)
    else:
        a=(st.path(v.project),v.screen,v.packet,v.role)
        if n=='batch-init':approve('本地题摘分批，含文献内容；不自动上传');out=B.init(*a,v.model,v.size)
        elif n=='batch-submit':out=B.submit(*a,v.batch,v.file)
        elif n=='batch-status':out=B.status(*a)
        else:out=B.finalize(*a)
    print(json.dumps(out,ensure_ascii=False,indent=2,allow_nan=False));return 0
