import argparse,json
from ..v3.store import Store
from . import review as R,meta as M,report as T

def main(args):
    p=argparse.ArgumentParser(prog='medaevora-evidence v7');p.add_argument('--workspace',required=True);p.add_argument('--state');s=p.add_subparsers(dest='cmd',required=True)
    def add(n,screen=True):
        a=s.add_parser(n);a.add_argument('project');
        if screen:a.add_argument('screen')
        return a
    a=add('screen-create',False);a.add_argument('run');a.add_argument('review')
    a=add('screen-submit');a.add_argument('stage',choices=['title','fulltext']);a.add_argument('role',choices=['A','B']);a.add_argument('reviewer');a.add_argument('file')
    a=add('screen-reconcile');a.add_argument('stage',choices=['title','fulltext']);a.add_argument('adjudicator');a.add_argument('file')
    add('fulltext-queue');add('summary')
    a=add('extract');a.add_argument('plan');a.add_argument('a');a.add_argument('b');a.add_argument('--reviewer-a',required=True);a.add_argument('--reviewer-b',required=True);a.add_argument('--operator',required=True)
    a=add('meta');a.add_argument('analysis')
    a=add('meta-advanced');a.add_argument('analysis')
    a=add('report');a.add_argument('analysis')
    a=add('appraise');a.add_argument('analysis');a.add_argument('file');a.add_argument('--reviewer',required=True)
    v=p.parse_args(args);st=Store(v.workspace,v.state);pr=st.path(v.project);c=v.cmd
    if c=='screen-create':out=R.create(pr,v.run,v.review)
    elif c=='screen-submit':out=R.submit(pr,v.screen,v.stage,v.role,v.reviewer,v.file)
    elif c=='screen-reconcile':out=R.reconcile(pr,v.screen,v.stage,v.adjudicator,v.file)
    elif c=='fulltext-queue':out=R.queue(pr,v.screen)
    elif c=='summary':out=R.summary(pr,v.screen)
    elif c=='extract':out=M.extraction(pr,v.screen,v.plan,v.a,v.b,v.reviewer_a,v.reviewer_b,v.operator)
    elif c=='meta':out=M.run(pr,v.screen,v.analysis)
    elif c=='meta-advanced':
        from .advanced import run
        out=run(pr,v.screen,v.analysis)
    elif c=='report':out=T.render(pr,v.screen,v.analysis)
    elif c=='appraise':out=T.appraisal(pr,v.screen,v.analysis,v.file,v.reviewer)
    print(json.dumps(out,ensure_ascii=False,indent=2));return 0
