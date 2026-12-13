import argparse,json,time
from ..v3.store import Store
from ..access import approve
from . import living as L

def main(args):
    p=argparse.ArgumentParser(prog='medaevora-evidence v6');p.add_argument('--workspace',required=True);p.add_argument('--state');s=p.add_subparsers(dest='cmd',required=True)
    a=s.add_parser('plan');a.add_argument('project');a.add_argument('--dbs',nargs='+',required=True);a.add_argument('--days',type=int,required=True);a.add_argument('--first-due',required=True);a.add_argument('--operator',required=True)
    s.add_parser('status');a=s.add_parser('tick');a.add_argument('--watch',action='store_true');a.add_argument('--seconds',type=int,default=60)
    for name in ('pause','resume','collect','abandon','archive'):
        a=s.add_parser(name);a.add_argument('id')
    a=s.add_parser('incremental-draft');a.add_argument('project');a.add_argument('child');a.add_argument('--end',required=True);a.add_argument('--overlap',type=int,default=14)
    a=s.add_parser('incremental-delta');a.add_argument('child')
    v=p.parse_args(args);st=Store(v.workspace,v.state);c=v.cmd
    if c=='plan':approve(f'创建 {v.project} 每 {v.days} 天的整库重检提案计划 {v.dbs}；每轮仍须本人审批');out=L.create(st,v.project,v.dbs,v.days,v.first_due,v.operator)
    elif c=='status':out=L.listing(st)
    elif c=='tick':
        if not 10<=v.seconds<=3600:raise ValueError('轮询间隔 10–3600 秒')
        while True:
            out=L.poll(st);print(json.dumps(out,ensure_ascii=False),flush=True)
            if not v.watch:return 0
            time.sleep(v.seconds)
    elif c in ('pause','resume'):approve(c+' '+v.id);out=L.pause(st,v.id,c=='resume')
    elif c=='collect':out=L.collect(st,v.id)
    elif c=='abandon':approve('放弃本轮并暂停计划，基线不变 '+v.id);out=L.abandon(st,v.id)
    elif c=='archive':approve('归档计划并保留历史 '+v.id);out=L.archive(st,v.id)
    elif c=='incremental-draft':out=L.incremental_draft(st,v.project,v.child,v.end,v.overlap)
    elif c=='incremental-delta':out=L.incremental_delta(st,v.child)
    print(json.dumps(out,ensure_ascii=False,indent=2));return 0
