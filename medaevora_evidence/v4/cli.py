import argparse,json
from ..v3.store import Store
from ..catalog import DB
from ..access import approve,tty
from . import guide,evolution,qa

def main(args):
    p=argparse.ArgumentParser(prog='medaevora-evidence v4');p.add_argument('--workspace',required=True);p.add_argument('--state');sub=p.add_subparsers(dest='cmd',required=True)
    for x in ('wizard','diagnose','learn','readiness'):sub.add_parser(x)
    from .scout import TOPICS
    a=sub.add_parser('scout');a.add_argument('topic',choices=TOPICS)
    a=sub.add_parser('help-issue');a.add_argument('code',choices=sorted(guide.ISSUES))
    a=sub.add_parser('qa');a.add_argument('project')
    a=sub.add_parser('probe');a.add_argument('db',choices=DB)
    a=sub.add_parser('repair-propose');a.add_argument('project');a.add_argument('db',choices=DB);a.add_argument('index',type=int);a.add_argument('selector');a.add_argument('fixture')
    for cmd in ('repair-publish-draft','repair-rollback'):
        a=sub.add_parser(cmd);a.add_argument('project');a.add_argument('db',choices=DB);a.add_argument('id')
    a=sub.add_parser('serve');a.add_argument('--port',type=int,default=8765)
    v=p.parse_args(args);s=Store(v.workspace,v.state);c=v.cmd
    if c=='wizard':
        guide.display_summary(guide.wizard(s));return 0
    elif c=='diagnose':out=guide.diagnose(s)
    elif c=='readiness':out=guide.readiness(s)
    elif c=='learn':out=evolution.learn(s)
    elif c=='scout':
        from .scout import discover
        out=discover(v.topic)
    elif c=='help-issue':out=guide.instruction(v.code)
    elif c=='qa':out=qa.review(s,v.project)
    elif c=='probe':
        approve('向数据库官方入口发起一次无凭据 HEAD 请求；只能确认可达性，不证明订阅')
        from ..v3.operations import probe
        out=probe(v.db)
    elif c=='repair-propose':
        tty();out=evolution.propose(s,v.project,v.db,v.index,v.selector,v.fixture)
    elif c=='repair-publish-draft':out=evolution.publish_draft(s,v.project,v.db,v.id)
    elif c=='repair-rollback':out=evolution.rollback(s,v.project,v.db,v.id)
    elif c=='serve':
        from ..v3.web import serve
        if not 1024<=v.port<=65535:raise ValueError('端口无效')
        serve(s,v.port);return 0
    print(json.dumps(out,ensure_ascii=False,indent=2));return 0
