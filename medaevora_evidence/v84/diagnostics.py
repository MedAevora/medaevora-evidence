"""Local, allowlisted, opt-in public API smoke tests; no subscription probes."""
import importlib.util, platform, shutil, sys, json, os
from pathlib import Path
import requests
from ..core import now
from ..catalog import DB
from ..v4 import guide, qa
from ..v3.store import resource

# Fixed non-sensitive queries. No keys, cookies, arbitrary URL, redirect or request retry.
PUBLIC={
 'pubmed':('https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi',{'db':'pubmed','term':'BCG vaccine','retmax':0,'retmode':'json'},'pubmed'),
 'europe_pmc':('https://www.ebi.ac.uk/europepmc/webservices/rest/search',{'query':'BCG vaccine','format':'json','pageSize':1},'epmc'),
 'clinicaltrials':('https://clinicaltrials.gov/api/v2/studies',{'query.term':'BCG vaccine','pageSize':1,'countTotal':'true'},'clinicaltrials')}


def validate_payload(source, data):
    if source=='pubmed':
        from ..count_integrity import pubmed_has_errors, pubmed_blocking_warning
        if any(pubmed_has_errors(o) or pubmed_blocking_warning(o) for o in (data,data['esearchresult'])): raise ValueError('error or blocking warning')
        n=data['esearchresult']['count']; n=int(n) if isinstance(n,str) and n.isdigit() else n
    elif source=='europe_pmc': n=data['hitCount']
    else:
        n=data['totalCount']
        if not isinstance(data['studies'],list): raise ValueError('invalid studies')
    if type(n)!=int or n<=0: raise ValueError('known nonempty smoke query not verified')
    return n


def probe(source, session_factory=requests.Session):
    url,params,_=PUBLIC[source]
    try:
        with session_factory() as s:
            s.trust_env=False # do not import proxy credentials, netrc or ambient auth
            with s.get(url,params=params,headers={'Accept':'application/json','User-Agent':'MetaSearchStudio/8.4 public diagnostic'},timeout=(5,8),allow_redirects=False,stream=True) as r:
                code=r.status_code
                if code!=200:
                    # Do not publish headers, URLs or raw responses. Honor bounded Retry-After if seconds.
                    retry=r.headers.get('Retry-After',''); delay=int(retry) if retry.isdigit() and len(retry)<10 else None
                    return {'state':('ACCESS_RESTRICTED' if code in (401,403,429) else 'HTTP_NOT_OK'),'http_status':code,'retry_after_seconds':delay}
                buf=bytearray()
                for chunk in r.iter_content(16384):
                    buf.extend(chunk)
                    if len(buf)>256*1024: return {'state':'RESPONSE_TOO_LARGE'}
                try: n=validate_payload(source,json.loads(buf))
                except (ValueError,KeyError,TypeError,AssertionError,AttributeError):return {'state':'UNEXPECTED_PAYLOAD','http_status':200}
                return {'state':'PUBLIC_QUERY_COUNT_VERIFIED','http_status':200,'hit_count':n}
    except requests.exceptions.SSLError:return {'state':'TLS_ERROR'}
    except requests.exceptions.Timeout:return {'state':'TIMEOUT'}
    except requests.exceptions.ConnectionError:return {'state':'CONNECTION_FAILED'}
    except requests.exceptions.RequestException:return {'state':'REQUEST_FAILED'}


def public_checks(st, enabled=False):
    out={}; stopped=False
    for source,(_,_,res) in PUBLIC.items():
        if not enabled: out[source]={'state':'NOT_REQUESTED'};continue
        if stopped: out[source]={'state':'SKIPPED_AFTER_RESTRICTION'};continue
        # Do not compete with active tasks; honor persisted brakes and intervals.
        if any(j['state']=='RUNNING' for j in st.list()['jobs']):
            out[source]={'state':'SKIPPED_ACTIVE_TASK'}; continue
        try:
            interval=max(1.,float(st.policy('pubmed')['interval'])) if source=='pubmed' else 1.
        except (ValueError,KeyError):interval=1.
        try: st.reserve(res,interval)
        except PermissionError: out[source]={'state':'SKIPPED_CIRCUIT_OPEN'};stopped=True;continue
        result=probe(source);out[source]=result
        if result.get('http_status') in (401,403,429):
            st.block(res,max(60,result.get('retry_after_seconds') or 0),'HTTP_'+str(result['http_status']));stopped=True
    return out


def report(st, project=None, network=False):
    # A positive local policy is not a positive subscription check. Exclude private project, username,
    # paths, provider names, cookies, query, titles, counts from institutional runs, and raw errors.
    env=guide.environment(st.workspace); profile=guide.profile(st); ready=guide.readiness(st)
    audit={x['db']:x for x in qa.review(st,project)['databases']} if project else {}
    out=[]
    for d in ready:
        a=audit.get(d['db'],{}); state=a.get('status','NOT_CHECKED')
        out.append({'database':d['db'],'name':d['name'],'channel':d['channel'],'policy_state':d['state'],'snapshot_state':state,'seed_state':a.get('seed_status','NOT_CHECKED'),'official_entry':DB[d['db']][1],'entitlement':'NOT_INDEPENDENTLY_VERIFIED','next_steps':['在自己的电脑打开官方机构入口，亲自完成认证','从机构资源列表进入本库，核对订阅及自动化许可','在许可范围内校准原生检索式、查询回显与导出；否则人工导出','对正式检索执行 V4 QA，核验命中数与原始题录；保留证据并独立人工验收']})
    safe_env={k:env[k] for k in ('os','python','python_supported','dependencies','browser_binaries','playwright_chromium','free_mb','workspace_writable')}
    safe_env['Rscript_available']=bool(shutil.which('Rscript'));safe_env['advanced_statistics_available']=all(importlib.util.find_spec(k) is not None for k in ('numpy','scipy'))
    return {'version':'8.4rc1','at':now(),'environment':safe_env,'location_self_report':profile['location'],'vpn':'NOT_VERIFIED','public_smoke_tests':public_checks(st,network),'databases':out,'production_verified_count':0,'note':'仅诊断与本地快照审计，不能证明真实订阅、完整召回或实际生产联调。报告不含查询、账号、路径、机构凭据或原始响应；分享前仍请人工核查。'}
