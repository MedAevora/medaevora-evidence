import argparse, json, os, sys
from . import access as A, fulltext as F, local_runner as L

def main(args):
    p=argparse.ArgumentParser(prog='medaevora-evidence'); top=p.add_subparsers(dest='group',required=True)
    access=top.add_parser('access').add_subparsers(dest='cmd',required=True)
    access.add_parser('list'); a=access.add_parser('configure'); a.add_argument('provider'); a.add_argument('--entry',required=True); a.add_argument('--allow-origin',action='append',default=[]); a.add_argument('--automation-permitted',action='store_true')
    a=access.add_parser('login'); a.add_argument('provider'); a.add_argument('--fill-vault',action='store_true')
    for c in ('account-set','account-delete'):
        a=access.add_parser(c); a.add_argument('provider')
    for c in ('key-set','key-delete'):
        a=access.add_parser(c); a.add_argument('key',choices=A.KEYS)
    access.add_parser('key-status'); a=access.add_parser('run'); a.add_argument('project'); a.add_argument('database'); a.add_argument('--provider'); a.add_argument('--vault',action='store_true'); a.add_argument('--headed',action='store_true')
    f=top.add_parser('fulltext').add_subparsers(dest='cmd',required=True)
    a=f.add_parser('prepare'); a.add_argument('project'); a.add_argument('selection'); a.add_argument('--search-export',help='从本项目 search-infra/export-ID 独立交付选择全文'); a=f.add_parser('status'); a.add_argument('project')
    a=f.add_parser('oa-pdf-safe'); a.add_argument('project'); a.add_argument('--report-id'); a.add_argument('--limit',type=int,default=10); a.add_argument('--retry',action='store_true'); a.add_argument('--vault',action='store_true')
    a=f.add_parser('batch'); a.add_argument('project'); a.add_argument('--xml',action='store_true'); a.add_argument('--retry',action='store_true'); a.add_argument('--vault',action='store_true')
    for c in ('discover','oa-xml','oa-pdf','open-institution','import-pdf','route-plan'):
        a=f.add_parser(c); a.add_argument('project'); a.add_argument('report_id')
        if c=='discover': a.add_argument('--vault',action='store_true')
        if c=='oa-pdf': a.add_argument('index',type=int)
        if c=='open-institution': a.add_argument('provider')
        if c=='import-pdf':
            a.add_argument('file'); a.add_argument('--source',required=True); a.add_argument('--basis',required=True); a.add_argument('--version',choices=['published','accepted','preprint','unknown'],default='unknown'); a.add_argument('--role',choices=['primary','supplement','protocol','correction'],default='primary'); a.add_argument('--reviewer',default='')
    a=top.add_parser('local-job'); a.add_argument('job'); a.add_argument('--workspace',required=True); a.add_argument('--vault',action='store_true')
    v=p.parse_args(args)
    if v.group=='access':
        c=v.cmd
        if c=='list': result=A.config()
        elif c=='configure': result=A.configure(v.provider,v.entry,v.allow_origin,v.automation_permitted)
        elif c=='login': result=A.login_provider(v.provider,v.fill_vault)
        elif c=='account-set': result=A.account_set(v.provider)
        elif c=='account-delete': result=A.account_delete(v.provider)
        elif c=='key-set': result=A.secret_set(v.key)
        elif c=='key-delete': result=A.secret_delete(v.key)
        elif c=='key-status': A.tty(); result=A.secret_status()
        elif c=='run': return A.launch(v.project,v.database,v.provider,v.vault,v.headed)
    elif v.group=='local-job': result=L.execute(v.job,v.workspace,v.vault)
    else:
        c=v.cmd; pr=v.project
        if c=='prepare': result=F.prepare(pr,v.selection,v.search_export)
        elif c=='status': result=F.status(pr)
        elif c in ('discover','batch'):
            if v.vault:
                A.approve('读取本地 OA 查询 API 凭据'); b=A.backend()
                for k in A.OA_KEYS:
                    key=b.get_password(A.SERVICE,k)
                    if key: os.environ[k]=key
            result=F.discover(pr,v.report_id) if c=='discover' else F.batch(pr,v.xml,v.retry)
        elif c=='oa-pdf-safe':
            from .oa_transport import retrieve
            if v.vault:
                A.approve('读取本地 Unpaywall / OpenAlex 凭据，仅用于公开全文定位'); b=A.backend()
                for k in ('UNPAYWALL_EMAIL','OPENALEX_API_KEY'):
                    key=b.get_password(A.SERVICE,k)
                    if key:os.environ[k]=key
            result=retrieve(pr,v.limit,v.report_id,v.retry)
        elif c=='route-plan': result=F.route_plan(pr,v.report_id)
        elif c=='oa-xml': result=F.acquire_xml(pr,v.report_id)
        elif c=='oa-pdf': result=F.acquire_pdf(pr,v.report_id,v.index)
        elif c=='open-institution': result=F.open_institution(pr,v.report_id,v.provider)
        elif c=='import-pdf': result=F.import_pdf(pr,v.report_id,v.file,v.source,v.basis,v.version,v.role,v.reviewer)
    print(json.dumps(result,ensure_ascii=False,indent=2)); return 0
