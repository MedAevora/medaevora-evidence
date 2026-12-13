"""Read-only portfolio of trusted local projects, with explicit handoff and curated terms.
No remote execution, automatic approval, or credential export.
"""
import json,re,uuid
from pathlib import Path
from ..catalog import DB
from ..core import read,dump,sha,now
from ..v3.store import ident
from ..v4.qa import review
from ..v6.living import listing
from ..v7 import review as screen
from ..access import approve


def projects(st):
    out=[]
    from ..r2.scopes import PREFIX
    for p in sorted(st.workspace.iterdir()):
        if p.name.startswith(PREFIX):continue # scoped units are not independent scientific projects
        if p.is_symlink() or not p.is_dir() or not (p/'protocol.json').is_file():continue
        try:ident(p.name)
        except ValueError:continue
        out.append(p.name)
    return out


def inspect(st,name):
    from ..protocol import load,approval_state
    p=st.path(name);proto,_=load(p);approved=approval_state(p,proto)[0]=='APPROVED';native=review(st,name)
    verified=[d['db'] for d in native['databases'] if d['status']=='EVIDENCE_CHECKED'];gaps=[d for d in DB if d not in verified]
    names=sorted({name,*[u['project'] for u in native.get('source_units',[])]})
    with st.tx() as c:
        jobs={r['state']:r['n'] for r in c.execute('SELECT state,count(*) AS n FROM jobs WHERE project IN ('+','.join('?' for _ in names)+') GROUP BY state',names)}
    plans=[x for x in listing(st)['plans'] if x['project']==name];screens=[]
    for f in sorted((p/'v7'/'screen').glob('*/audit.json')):
        try:
            s=screen.summary(p,f.parent.name)
            if s['fulltext']:screen.included(p,f.parent.name)
            screens.append({'id':f.parent.name,'status':'CURRENT_SCREEN_VERSION','title':bool(s['title']),'fulltext':bool(s['fulltext']),'scope':s['scope']})
        except (OSError,ValueError,KeyError,TypeError):screens.append({'id':f.parent.name,'status':'STALE_OR_INVALID'})
    from ..r2 import supplements as B
    supplement=None
    if B.enabled(p):
        try:
            x=B.status(p);supplement={'state':x['registry_review']['state'],'selected_sources':len(x['sources']),'report_records':len(x['report_records']),'registry_records':len(x['registry_records'])}
        except (OSError,ValueError,KeyError,TypeError):supplement={'state':'STALE_OR_INVALID'}
    if not approved:next_step='CONFIRM_PROTOCOL'
    elif gaps:next_step='VERIFY_NATIVE_DATABASE_GAPS'
    elif supplement and supplement['state'] in ('STALE_OR_INVALID','REGISTRY_REVIEW_PENDING'):next_step='VERIFY_SUPPLEMENT_PLAN_AND_REGISTRY_REVIEW'
    elif not any(x.get('title') for x in screens):next_step='REVIEW_DEDUP_AND_SCREEN'
    elif not any(x.get('fulltext') for x in screens):next_step='RETRIEVE_AND_REVIEW_FULLTEXT'
    else:next_step='VERIFY_SUPPLEMENTAL_SOURCES_AND_ANALYSIS'
    return {'project':name,'protocol_approved':bool(approved),'native_verified':verified,'native_gaps':gaps,'jobs_by_state':jobs,'living_plans':[{'id':x['id'],'enabled':x['enabled'],'due':x['due']} for x in plans],'screen_versions':screens,'next_step':next_step,**({'supplement_plan':supplement} if supplement is not None else {}),'note':'仅本地证据状态；不等同完整系统评价或已完成科研课题。'}


def portfolio(st):
    out=[]
    for name in projects(st):
        try:out.append(inspect(st,name))
        except (OSError,ValueError,KeyError,TypeError):out.append({'project':name,'next_step':'REPAIR_PROJECT_EVIDENCE','status':'UNVERIFIED'})
    return {'projects':out,'count':len(out),'scope':'LOCAL_PORTFOLIO_NO_NETWORK'}


def handoff(st,name):
    x=inspect(st,name);p=st.path(name)
    # Only project identifier, statuses and counts; no query, title, DOI, file paths or secrets.
    safe={'project':name,'protocol_approved':x['protocol_approved'],'native_verified_count':len(x['native_verified']),'native_gaps':x['native_gaps'],'jobs_by_state':x['jobs_by_state'],'living_plan_count':len(x['living_plans']),'screen_version_count':len(x['screen_versions']),'next_step':x['next_step'],'at':now(),'scope':'MINIMIZED_STATUS_ONLY_NOT_EXECUTION_AUTHORIZATION'}
    approve('生成本地最小状态交接文件；项目 ID 仍可能敏感，发送前由本人核对，不自动上传')
    path=p/'v8'/'handoff'/(uuid.uuid4().hex+'.json');dump(path,safe);return {'path':str(path.relative_to(p)),'sha256':sha(path),'status':'LOCAL_ONLY'}


def init_knowledge(st):
    with st.tx() as c:c.execute('CREATE TABLE IF NOT EXISTS research_terms(id TEXT PRIMARY KEY, body TEXT NOT NULL, state TEXT NOT NULL)')


def add_term(st,path,reviewer):
    init_knowledge(st);x=read(path);keys={'concept','language','term','kind','source','scope','note'}
    if not isinstance(x,dict) or set(x)!=keys or any(not isinstance(v,str) or not v.strip() or len(v)>1000 for v in x.values()) or x['language'] not in ('zh','en') or x['kind'] not in ('free_text','mesh_candidate','emtree_candidate','chinese_subject_candidate') or not reviewer.strip():raise ValueError('需限定字段、来源、适用范围及真实审核人')
    # No URL query/credentials; sources are public identifiers or a citation label.
    if any(re.search(r'(?i)(?:password|api[_ -]?key|bearer\s|cookie|token=|密码|口令)',v) for v in x.values()):raise ValueError('术语知识库不得保存凭据')
    approve('仅保存经本人复核的非敏感术语候选；不自动写入正式检索式')
    body={**x,'reviewer':reviewer,'at':now(),'status':'CURATED_CANDIDATE_REVERIFY_PER_PROJECT'};i=uuid.uuid4().hex
    with st.tx() as c:c.execute('INSERT INTO research_terms VALUES(?,?,?)',(i,json.dumps(body,ensure_ascii=False),'ACTIVE'))
    return {'id':i,**body}


def terms(st,concept=None):
    init_knowledge(st)
    with st.tx() as c:rows=[{**json.loads(r['body']),'id':r['id'],'state':r['state']} for r in c.execute('SELECT * FROM research_terms ORDER BY rowid DESC')]
    return {'terms':[x for x in rows if x['state']=='ACTIVE' and (concept is None or concept.casefold() in x['concept'].casefold())],'note':'术语候选必须针对新项目重新核验，不能自动审批。'}


def retire(st,i):
    init_knowledge(st);approve('停用术语候选，保留历史')
    with st.tx() as c:
        if c.execute("UPDATE research_terms SET state='RETIRED' WHERE id=? AND state='ACTIVE'",(ident(i),)).rowcount!=1:raise ValueError('候选不存在或已停用')
    return {'id':i,'status':'RETIRED'}
