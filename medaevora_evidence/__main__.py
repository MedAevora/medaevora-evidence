import argparse, json, os, sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from .catalog import DB
from .localization import terminal_message
from .core import project, dump, read, sha, text_hash, now, strategy, merge

def main():
    from .api import run_api
    from .browser import login,inspect,browser_run,import_run,profile_path,calibrate
    ap=argparse.ArgumentParser(prog='medaevora-evidence'); sub=ap.add_subparsers(dest='cmd',required=True)
    def add(name,proj=True,db=False):
        p=sub.add_parser(name)
        if proj: p.add_argument('project')
        if db: p.add_argument('database',choices=DB)
        return p
    add('doctor',False); x=add('init'); x.add_argument('--framework',choices=['PICOS','PECO','PIRD','SPIDER','other'],default='PICOS'); x.add_argument('--workspace',help=terminal_message('受管工作区目录；指定后 project 必须为纯项目 ID'))
    add('protocol-check'); x=add('approve-protocol'); x.add_argument('--reviewer',required=True)
    x=add('revoke-protocol'); x.add_argument('--reviewer',required=True); x.add_argument('--reason',required=True)
    x=add('approve-strategy',db=True); x.add_argument('--reviewer',required=True)
    add('strategy-check',db=True)
    x=add('revoke-strategy',db=True); x.add_argument('--reviewer',required=True); x.add_argument('--reason',required=True)
    x=add('login',False,True); x.add_argument('--url')
    x=add('inspect',False,True); x.add_argument('--headed',action='store_true'); x.add_argument('--url')
    x=add('calibrate',db=True); x.add_argument('--headed',action='store_true'); x.add_argument('--url')
    x=add('run',db=True); x.add_argument('--headed',action='store_true'); x.add_argument('--recipe'); x.add_argument('--manifest')
    x=add('run-all'); x.add_argument('--headed',action='store_true'); x.add_argument('--api-workers',type=int,default=2,choices=[1,2,3,4])
    add('merge'); add('status')
    a=ap.parse_args(); cmd=a.cmd
    if cmd=='doctor':
        import importlib.util
        print(json.dumps({'python':sys.version.split()[0],'dependencies':{x:bool(importlib.util.find_spec(x)) for x in ('requests','playwright','openpyxl')},'credential_presence':{k:bool(os.getenv(k)) for k in ('NCBI_EMAIL','NCBI_API_KEY','ELSEVIER_API_KEY','ELSEVIER_INST_TOKEN','WOS_API_KEY','WOS_EXPANDED_API_KEY')},'profile':str(profile_path()),'databases':DB},ensure_ascii=False,indent=2)); return
    if cmd=='login': return login(a.database,a.url)
    if cmd=='inspect': return inspect(a.database,a.headed,a.url)
    from . import protocol as P
    target=Path(a.project).expanduser()
    if cmd=='init':
        if a.workspace:
            from .v3.store import ident
            target=Path(a.workspace).expanduser()/ident(a.project)
        # Never place research data inside the immutable installed release.
        release=Path(__file__).resolve().parents[1]
        if target.resolve().is_relative_to(release):raise ValueError('禁止在 Skill 发行目录内初始化项目；请指定外部 --workspace 或外部项目绝对路径')
    p=project(target,create=cmd=='init')
    if cmd=='calibrate': return calibrate(p,a.database,a.headed,a.url)
    if cmd=='init':
        with P.edit_lock(p):
            f=p/'protocol.json'
            if not f.exists(): dump(f,P.template(a.framework))
            else: P.load(p) # Do not overwrite a damaged file or change its framework.
            for db,(name,url,channel) in DB.items():
                f=p/'strategies'/f'{db}.json'
                if f.is_symlink() or (f.exists() and not f.is_file()): raise ValueError('检索式模板路径异常')
                from .native_scope import CHINESE_DBS,SETTING_KEYS
                extra={'collection':'','search_settings':{k:'' for k in SETTING_KEYS}} if db in CHINESE_DBS else {}
                if not f.exists(): dump(f,{**extra,'database':db,'platform':name,'channel':channel,'query':'','question_translation_reviewed':False,'controlled_terms_verified':False,'free_text_synonyms_reviewed':False,'field_tags_reviewed':False,'boolean_reviewed':False,'limits_justified':False,'known_study_validation':[],'known_study_validation_note':'','press_review_note':'','status':'draft'})
        print(str(p)); return
    if cmd=='protocol-check':
        result=P.check(p); print(json.dumps(result,ensure_ascii=False,indent=2)); sys.exit(0 if result['state']=='APPROVED' else 2)
    if cmd=='approve-protocol':
        print(json.dumps(P.approve(p,a.reviewer),ensure_ascii=False,indent=2)); return
    if cmd=='revoke-protocol':
        print(json.dumps(P.revoke(p,a.reviewer,a.reason),ensure_ascii=False,indent=2)); return
    if cmd in ('approve-strategy','revoke-strategy','strategy-check'):
        from . import search_strategy as S
        if cmd=='approve-strategy': S.approve(p,a.database,a.reviewer);print('Strategy approved');return
        if cmd=='revoke-strategy': print(json.dumps(S.revoke(p,a.database,a.reviewer,a.reason),ensure_ascii=False));return
        result=S.check(p,a.database);result['verification_scope']='LOCAL_ATTESTATION_ONLY';result['note']=terminal_message('仅核对本地审批和静态规则；不是原生语法、召回率或 PRESS 独立认证。');print(json.dumps(result,ensure_ascii=False,indent=2));sys.exit(0 if result['state']=='APPROVED' else 2)
    def dispatch(db,headed=False,recipe=None,manifest=None):
        try:
            s=strategy(p,db); channel=s['channel']
            if channel=='api': return run_api(p,db)
            if channel=='browser': return browser_run(p,db,recipe or p/'recipes'/f'{db}.json',headed)
            if channel=='import': return import_run(p,db,manifest or p/'recipes'/f'{db}_import.json')
            raise ValueError('未知通道')
        except Exception as e:
            # No credentials or raw network exceptions in stdout.
            return {'database':db,'status':'NOT_EXECUTED','reason':str(e) if isinstance(e,(ValueError,FileNotFoundError)) else type(e).__name__}
    if cmd=='run':
        from .v3 import runtime
        if runtime.active():
            from .v861.recovery import execution
            st,r,_=runtime.load()
            if st.path(r['project'])!=p or r['db']!=a.database or a.recipe or a.manifest: raise ValueError('受管任务参数与审批不一致')
            from .v87 import shared
            from contextlib import nullcontext
            with execution(st,r['id'],'child'), (shared.slot('child') if shared.enabled() else nullcontext()):
                runtime.load()
                result=dispatch(a.database,a.headed,a.recipe,a.manifest)
        else: result=dispatch(a.database,a.headed,a.recipe,a.manifest)
        print(json.dumps(result,ensure_ascii=False,indent=2)); sys.exit(0 if result['status'] in ('COMPLETE','ZERO_CONFIRMED') else 2)
    if cmd=='run-all':
        from .r2.scopes import plan_enabled,PREFIX
        if plan_enabled(p) or p.name.startswith(PREFIX):raise ValueError('范围项目须逐来源独立运行，禁止旧版 run-all')
        jobs={}
        for db in DB:
            try: jobs[db]=strategy(p,db)['channel']
            except Exception: jobs[db]='unknown'
        # Elsevier shared key/quota: run Embase and Scopus in one serial worker.
        api_groups=[[d for d in ('embase','scopus') if jobs.get(d)=='api']]+[[d] for d in ('pubmed','wos') if jobs.get(d)=='api']; api_groups=[g for g in api_groups if g]
        results=[]
        with ThreadPoolExecutor(max_workers=a.api_workers) as ex:
            futures=[ex.submit(lambda g: [dispatch(d,a.headed) for d in g],g) for g in api_groups]
            # One persistent browser profile, one browser run at a time.
            for db,ch in jobs.items():
                if ch!='api' or db not in ('pubmed','embase','wos','scopus'): results.append(dispatch(db,a.headed))
            for f in futures: results.extend(f.result())
        dump(p/'outputs'/'last_execution.json',results); print(json.dumps(results,ensure_ascii=False,indent=2)); sys.exit(0 if all(r['status'] in ('COMPLETE','ZERO_CONFIRMED') for r in results) else 2)
    if cmd in ('merge','status'):
        result=merge(p); print(json.dumps(result,ensure_ascii=False,indent=2)); sys.exit(0 if result['all_ten_complete'] else 2)
def dispatch():
    if sys.argv[1:] == ["--version"]:
        from . import __version__
        print(f"MedAevora Evidence {__version__}")
        return
    try:
        if len(sys.argv)>1 and sys.argv[1]=='studio':
            from .v9.cli import main as studio_main
            sys.exit(studio_main(sys.argv[2:]))
        if len(sys.argv)>1 and sys.argv[1]=='search-infra':
            from .search_infra import main as infra_main
            sys.exit(infra_main(sys.argv[2:]))
        if len(sys.argv)>1 and sys.argv[1]=='r2':
            from .r2.scopes import main as r2main
            sys.exit(r2main(sys.argv[2:]))
        if len(sys.argv)>1 and sys.argv[1]=='v87':
            from .v87.cli import main as v87main
            sys.exit(v87main(sys.argv[2:]))
        if len(sys.argv)>1 and sys.argv[1]=='v864':
            from .v864.cli import main as v864main
            sys.exit(v864main(sys.argv[2:]))
        if len(sys.argv)>1 and sys.argv[1]=='v863':
            from .v863.cli import main as v863main
            sys.exit(v863main(sys.argv[2:]))
        if len(sys.argv)>1 and sys.argv[1]=='v862':
            from .v862.cli import main as v862main
            sys.exit(v862main(sys.argv[2:]))
        if len(sys.argv)>1 and sys.argv[1]=='v861':
            from .v861.cli import main as v861main
            sys.exit(v861main(sys.argv[2:]))
        if len(sys.argv)>1 and sys.argv[1]=='v86':
            from .v86.cli import main as v86main
            sys.exit(v86main(sys.argv[2:]))
        if len(sys.argv)>1 and sys.argv[1]=='v85':
            from .v85.cli import main as v85main
            sys.exit(v85main(sys.argv[2:]))
        if len(sys.argv)>1 and sys.argv[1]=='v842':
            from .v842.cli import main as v842main
            sys.exit(v842main(sys.argv[2:]))
        if len(sys.argv)>1 and sys.argv[1]=='v84':
            from .v84.cli import main as v84main
            sys.exit(v84main(sys.argv[2:]))
        if len(sys.argv)>1 and sys.argv[1]=='v831':
            from .v831.cli import main as v831main
            sys.exit(v831main(sys.argv[2:]))
        if len(sys.argv)>1 and sys.argv[1]=='v83':
            from .v83.cli import main as v83main
            sys.exit(v83main(sys.argv[2:]))
        if len(sys.argv)>1 and sys.argv[1]=='v8':
            from .v8.cli import main as v8main
            sys.exit(v8main(sys.argv[2:]))
        if len(sys.argv)>1 and sys.argv[1]=='v7':
            from .v7.cli import main as v7main
            sys.exit(v7main(sys.argv[2:]))
        if len(sys.argv)>1 and sys.argv[1]=='v6':
            from .v6.cli import main as v6main
            sys.exit(v6main(sys.argv[2:]))
        if len(sys.argv)>1 and sys.argv[1]=='v5':
            from .v5.cli import main as v5main
            sys.exit(v5main(sys.argv[2:]))
        if len(sys.argv)>1 and sys.argv[1]=='v4':
            from .v4.cli import main as v4main
            sys.exit(v4main(sys.argv[2:]))
        if len(sys.argv)>1 and sys.argv[1]=='v3':
            from .v3.cli import main as v3main
            sys.exit(v3main(sys.argv[2:]))
        if len(sys.argv)>1 and sys.argv[1] in ('access','fulltext','local-job'):
            from .v2cli import main as v2main
            sys.exit(v2main(sys.argv[1:]))
        main()
    except FileExistsError as e:
        print(terminal_message('目录/文件已存在或宿主文件系统不兼容；请核对路径与宿主沙箱，勿绕过锁或自动删除文件。'),file=sys.stderr); sys.exit(2)
    except (ValueError,FileNotFoundError,PermissionError) as e: print(terminal_message(str(e)),file=sys.stderr); sys.exit(2)
    except Exception as e: print(type(e).__name__,file=sys.stderr); sys.exit(2)


if __name__ == '__main__':
    dispatch()
