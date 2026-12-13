"""Independent read-only evidence gate; PRISMA source categories kept separate."""
from pathlib import Path
from ..core import read,dump,sha,now
from ..v4.qa import review
from ..fulltext import status

def audit(st,project):
    p=st.path(project);native=review(st,project);supp=[];issues=[]
    from ..protocol import require_approved
    try: _,_,current=require_approved(p)
    except (OSError,ValueError):
        current=None;issues.append('PROTOCOL_APPROVAL_REQUIRED')
    for f in sorted((p/'v5'/'supplemental').glob('*/*/audit.json')):
        try:
            from .sources import checked_supplement
            a=read(f)
            try:
                if current is None:raise ValueError('协议未批准')
                a,_=checked_supplement(f.parent,current);state=a['status']
            except (OSError,ValueError,KeyError,TypeError):state='STALE_OR_UNVERIFIED'
            supp.append({'source':a['source'],'run':f.parent.name,'status':state,'hits':a.get('hits'),'received':a.get('received'),'counting_category':'register' if a['source'] in ('clinicaltrials','ictrp','chictr','isrctn') else 'other_methods' if a['source'] in ('epmc','grey') else 'diagnostic_not_prisma','audit_sha256':sha(f)})
        except (OSError,ValueError,KeyError,TypeError):issues.append('SUPPLEMENT_AUDIT_INVALID')
    if not native['all_ten_evidence_checked']:issues.append('NATIVE_EVIDENCE_INCOMPLETE_OR_REVIEW_REQUIRED')
    if any(x.get('seed_status')!='SEEDS_FOUND' for x in native['databases']):issues.append('GOLDEN_SET_REVIEW_OR_NOT_APPLICABLE')
    if any(x['status'] not in ('COUNT_VERIFIED','ZERO_CONFIRMED','REVIEW_REQUIRED','MANUAL_COUNT_MATCH_REVIEW') for x in supp):issues.append('SUPPLEMENTAL_EVIDENCE_GAPS')
    if not any(x['counting_category']=='register' for x in supp):issues.append('REGISTER_SCOPE_NOT_RECORDED')
    from ..r2 import supplements as B
    selected=None
    if B.enabled(p):
        try:
            z=B.status(p);selected={'plan_sha256':z['plan_sha256'],'sources':z['sources'],'registry_review':{k:v for k,v in z['registry_review'].items() if k!='decisions'}}
            if selected['registry_review']['state']=='REGISTRY_REVIEW_PENDING':issues.append('REGISTRY_REVIEW_PENDING')
        except (ValueError,OSError,KeyError,TypeError):issues.append('SUPPLEMENT_PLAN_STALE_OR_INVALID')
    fulltext=None
    if (p/'fulltext'/'queue.json').exists():
        try:
            q=read(p/'fulltext'/'queue.json');src=p/'outputs'/'unique_records_provisional.json'
            if sha(src)!=q['records_sha256']:raise ValueError('stale queue')
            # V2 status updates its own status cache, not the source snapshots.
            fulltext=status(p)['counts']
        except (OSError,ValueError,KeyError,TypeError):issues.append('FULLTEXT_QUEUE_STALE_OR_INVALID')
    x={'project':project,'at':now(),'native':native,'supplemental_runs':supp,**({'selected_supplement_plan':selected} if selected is not None else {}),'fulltext_counts_provisional':fulltext,'issues':sorted(set(issues)),'status':'RESEARCHER_REVIEW_REQUIRED','note':'不累加多次补检或试验与论文；诊断试检不计 PRISMA；正式筛选、来源选择、去重及 PRESS 由研究者核定。'};dump(p/'v5'/'quality_audit.json',x);return x
