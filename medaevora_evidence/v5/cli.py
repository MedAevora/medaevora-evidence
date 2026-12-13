import argparse,json
from pathlib import Path
from ..v3.store import Store
from ..core import read
from . import sources,strategy,evidence,documents,qa

def main(args):
    p=argparse.ArgumentParser(prog='medaevora-evidence v5');p.add_argument('--workspace',required=True);p.add_argument('--state');s=p.add_subparsers(dest='cmd',required=True)
    def add(name,project=True):
        a=s.add_parser(name)
        if project:a.add_argument('project')
        return a
    a=add('trials');a.add_argument('query');a.add_argument('--max-pages',type=int,default=100)
    a=add('citations');a.add_argument('pmid');a.add_argument('direction',choices=['references','citations']);a.add_argument('--max-pages',type=int,default=20)
    a=add('import-supplement');a.add_argument('manifest');a.add_argument('file')
    a=add('mesh');a.add_argument('terms',help='JSON string array file')
    a=add('sensitivity');a.add_argument('plan')
    a=add('check-query',False);a.add_argument('query')
    add('dedup-plan');a=add('dedup-review');a.add_argument('run');a.add_argument('decisions');a.add_argument('--reviewer',required=True)
    add('trial-links');a=add('cohort-overlap');a.add_argument('extracted');a=add('document');a.add_argument('report_id');a.add_argument('audit_name');add('qa')
    a=add('reset',False);a.add_argument('source',choices=['clinicaltrials','epmc','mesh','pubmed'])
    v=p.parse_args(args);st=Store(v.workspace,v.state);c=v.cmd;pr=st.path(v.project) if hasattr(v,'project') else None
    if c=='trials':out=sources.trials(st,pr,v.query,v.max_pages)
    elif c=='citations':out=sources.citations(st,pr,v.pmid,v.direction,v.max_pages)
    elif c=='import-supplement':out=sources.manual_import(pr,v.manifest,v.file)
    elif c=='mesh':out=strategy.mesh(st,pr,read(v.terms))
    elif c=='sensitivity':out=strategy.sensitivity(st,pr,v.plan)
    elif c=='check-query':out=strategy.check(v.query)
    elif c=='dedup-plan':out=evidence.plan_dedup(pr)
    elif c=='dedup-review':out=evidence.resolve_dedup(pr,v.run,v.decisions,v.reviewer)
    elif c=='trial-links':out=evidence.trial_links(pr)
    elif c=='cohort-overlap':out=evidence.cohort_overlap(pr,v.extracted)
    elif c=='document':out=documents.inspect_document(pr,v.report_id,v.audit_name)
    elif c=='qa':out=qa.audit(st,v.project)
    elif c=='reset':out=sources.reset(st,v.source)
    print(json.dumps(out,ensure_ascii=False,indent=2));return 2 if out.get('status') in ('BLOCKED','PARTIAL','PARTIAL_OR_UNVERIFIED') else 0
