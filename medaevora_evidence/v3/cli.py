import argparse,json,os,sys,importlib.util
from pathlib import Path
from .store import Store,ident
from .runner import drain
from . import research as R
from ..access import approve,tty
from ..catalog import DB, INTERNATIONAL

def main(args):
    p=argparse.ArgumentParser(prog='medaevora-evidence v3'); p.add_argument('--workspace',required=True);p.add_argument('--state'); sub=p.add_subparsers(dest='cmd',required=True)
    for name in ('status','events','diagnose','mcp'): sub.add_parser(name)
    a=sub.add_parser('policy-set');a.add_argument('db',choices=DB);a.add_argument('--channel',choices=['api','browser'],required=True);a.add_argument('--provider');a.add_argument('--interval',type=float,required=True);a.add_argument('--expires',required=True);a.add_argument('--basis',required=True);a.add_argument('--operator',required=True)
    a=sub.add_parser('policy-revoke');a.add_argument('db',choices=DB)
    a=sub.add_parser('propose');a.add_argument('project');a.add_argument('db',choices=list(DB)+['all','international'],help='international 仅提出国际五库任务；all 仍为十库')
    for name in ('approve','cancel','retry','recover'):
        a=sub.add_parser(name);a.add_argument('id')
    a=sub.add_parser('reset');a.add_argument('resource',choices=['global','browser','elsevier','pubmed','wos'])
    a=sub.add_parser('worker',help='本人在本地交互终端启动；任务已批准后仍须再次输入 YES',description='仅执行已批准任务；本人在本地交互终端输入 YES 启动，--vault 另需一次确认。不支持无人值守代填。');a.add_argument('--workers',type=int,default=2);a.add_argument('--watch',action='store_true');a.add_argument('--headed',action='store_true');a.add_argument('--vault',action='store_true')
    a=sub.add_parser('serve');a.add_argument('--port',type=int,default=8765)
    a=sub.add_parser('compile',help='编译自由词草案，不生成日期/主题词；不构成原生检索验证');a.add_argument('project',help='工作区内纯项目 ID（允许连字符），不是绝对路径');a.add_argument('concepts');a.add_argument('--scope',choices=['all','international'],default='all')
    for name in ('golden','snapshot','incremental','recipe-version'):
        a=sub.add_parser(name);a.add_argument('project');a.add_argument('db',choices=DB)
        if name=='golden': a.add_argument('seeds')
        if name=='incremental': a.add_argument('--end',required=True);a.add_argument('--overlap',type=int,default=14)
    a=sub.add_parser('crossref');a.add_argument('project');a.add_argument('doi')
    a=sub.add_parser('zotero');a.add_argument('project');a.add_argument('--user-id',required=True);a.add_argument('--collection')
    a=sub.add_parser('probe');a.add_argument('db',choices=DB)
    a=sub.add_parser('observe');a.add_argument('provider');a.add_argument('--cdp-port',type=int)
    a=sub.add_parser('families');a.add_argument('project')
    a=sub.add_parser('cross-language');a.add_argument('project');a.add_argument('translations')
    a=sub.add_parser('supplements');a.add_argument('project');a.add_argument('report_id')
    a=sub.add_parser('backup');a.add_argument('project');a.add_argument('destination')
    a=sub.add_parser('restore');a.add_argument('archive');a.add_argument('project')
    v=p.parse_args(args);s=Store(v.workspace,v.state);c=v.cmd
    if c=='status': out=s.list()
    elif c=='events': out=s.events()
    elif c=='diagnose':
        out={'python':sys.version.split()[0],'workspace':str(s.workspace),'state_db':str(s.state),'dependencies':{k:bool(importlib.util.find_spec(k)) for k in ('requests','playwright','pypdf','keyring','fastapi','uvicorn','mcp')},'api_key_presence':{k:bool(os.getenv(k)) for k in ('NCBI_API_KEY','ELSEVIER_API_KEY','WOS_API_KEY','WOS_EXPANDED_API_KEY')},'network':'NOT_PROBED','institution_entitlement':'UNVERIFIED'}
    elif c=='policy-set':
        approve(f'确认 {v.db} {v.channel} 自动化许可、机构 {v.provider}、到期 {v.expires}、间隔 {v.interval}；依据：{v.basis}');out=s.set_policy(v.db,v.channel,v.provider,v.interval,v.expires,v.basis,v.operator)
    elif c=='policy-revoke': approve('撤销 '+v.db+' 授权策略');s.revoke(v.db);out={'revoked':v.db}
    elif c=='propose':
        out={}
        for db in DB if v.db=='all' else INTERNATIONAL if v.db=='international' else [v.db]:
            try:
                jid=s.propose(v.project,db);out[db]={'id':jid,'state':s.row(jid)['state']}
                if out[db]['state']=='PROPOSED':out[db]['next']='approve '+jid+' (本人本地终端)'
            except (ValueError,OSError,KeyError) as e: out[db]={'state':'NOT_PROPOSED','reason':type(e).__name__}
    elif c=='approve':
        r=s.row(v.id); from ..core import read
        strategy=read(s.path(r['project'])/'strategies'/f'{r["db"]}.json');q=strategy['query'];product=strategy.get('api_product','wos-starter' if r['db']=='wos' and r['channel']=='api' else r['channel']); approve(f'批准 {r["project"]}/{r["db"]} {r["channel"]}；产品/通道：{product}；查询：{q}；任务版本 {r["body"]}');s.approve(v.id);out={'id':v.id,'state':'APPROVED'}
    elif c=='cancel': approve('取消任务 '+v.id);s.cancel(v.id);out={'id':v.id,'state':'CANCELLED'}
    elif c=='retry':
        jid=s.retry(v.id);state=s.row(jid)['state'];out={'id':jid,'state':state,'note':'新提案须重新审批；若已存在活动任务，返回其实际状态，不拼接旧页'}
    elif c=='recover':
        from ..v861.recovery import recover
        approve('确认原 worker、子进程和浏览器均已停止，才允许标记中断 '+v.id);out=recover(s,v.id)
    elif c=='reset': approve('确认异常原因已处理并遵守服务端等待时间 '+v.resource);s.clear(v.resource);out={'reset':v.resource}
    elif c=='worker': tty();return drain_and_print(s,v)
    elif c=='serve':
        from .web import serve
        if not 1024<=v.port<=65535: raise ValueError('端口无效')
        serve(s,v.port);return 0
    elif c=='mcp':
        from .mcp_server import run
        run(s);return 0
    elif c=='compile': out=R.compile_drafts(s.path(v.project),v.concepts,v.scope)
    elif c=='golden': out=R.golden(s.path(v.project),v.db,v.seeds)
    elif c=='snapshot': out=R.snapshot(s.path(v.project),v.db)
    elif c=='incremental': out=R.incremental(s.path(v.project),v.db,v.end,v.overlap)
    elif c=='recipe-version': out=R.recipe_version(s.path(v.project),v.db)
    elif c=='crossref':
        from .integrations import crossref_updates
        out=crossref_updates(s.path(v.project),v.doi)
    elif c=='zotero':
        from .integrations import zotero
        out=zotero(s.path(v.project),v.user_id,v.collection)
    elif c=='families': out=R.family_candidates(s.path(v.project))
    elif c=='cross-language': out=R.cross_language(s.path(v.project),v.translations)
    elif c=='supplements': out=R.supplement_refs(s.path(v.project),v.report_id)
    elif c=='probe':
        from .operations import probe
        out=probe(v.db)
    elif c=='observe':
        from .operations import observe
        out=observe(v.provider,v.cdp_port)
    elif c=='backup':
        from .operations import backup
        out=backup(s.path(v.project),v.destination)
    elif c=='restore':
        from .operations import restore
        out=restore(s.workspace,v.archive,v.project)
    print(json.dumps(out,ensure_ascii=False,indent=2));return 0

def drain_and_print(s,v):
    approve('启动本地任务执行器，仅执行已批准任务；机构密钥若已由用户配置在本进程环境中则用于原生 API')
    from ..access import backend,SERVICE,SEARCH_KEYS
    from ..v87 import shared
    # Pilot intentionally serializes managed workers across workspaces.
    old={k:os.environ.get(k) for k in SEARCH_KEYS}
    try:
        if v.vault:
            approve('本地 worker 使用系统凭据库的原生 API 密钥，不读取账号密码')
            b=backend()
            for k in SEARCH_KEYS:
                value=b.get_password(SERVICE,k)
                if value: os.environ[k]=value
        with shared.worker():
            print('试部署：受管 worker 同一用户仅允许一个，内部串行执行。',file=sys.stderr)
            print(json.dumps(drain(s,1,v.watch,v.headed),ensure_ascii=False,indent=2));return 0
    finally:
        for k,v in old.items():
            if v is None: os.environ.pop(k,None)
            else: os.environ[k]=v
