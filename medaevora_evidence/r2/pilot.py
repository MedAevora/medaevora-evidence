"""Read-only pilot source inventory. No auto-authorization or network requests."""
from pathlib import Path
from .. import core, protocol
from ..catalog import DB, INTERNATIONAL
from ..count_integrity import require_native_basis
from ..v3.research import verified_run
from . import scopes, supplements


def check(p):
    p=scopes.anchor_path(p)
    protocol.require_approved(p)
    plan=scopes.load_plan(p) if scopes.plan_enabled(p) else None
    entries=scopes.expected_sources(p,plan[0]) if plan else [(db,db,None,p) for db in DB]
    sources=[]
    for sid,db,collection,q in entries:
        e={'source_id':sid,'database':db,'collection':collection,'project':q.name,'state':'NOT_VERIFIED','count':None,'audit_sha256':None,'reason':'NOT_RUN'}
        try:
            attempt=core.latest_attempt(q,db)
            if attempt is not None:e['reason']='LATEST_ATTEMPT_UNVERIFIED'
            f,a,rows=verified_run(q,db,require_native=True)
            if collection is not None and (a.get('collection')!=collection or scopes.read_snapshot(q/scopes.PARENT)!=scopes.binding(p,db,collection)):raise ValueError('scope mismatch')
            h=core.sha(f)
            if core.latest_attempt(q,db)!=f.parent or core.sha(f)!=h:raise ValueError('snapshot changed')
            e.update(state=require_native_basis(a),count=len(rows),audit_sha256=h,reason=None)
        except (ValueError,OSError,KeyError,TypeError,AttributeError):
            # Identify legacy count-only snapshots without reporting their counts as evidence.
            try:
                _,a,_=verified_run(q,db)
                try:require_native_basis(a)
                except ValueError:e.update(state='LEGACY_OR_UNSUPPORTED_BASIS_REIMPORT_REQUIRED',reason='NATIVE_BASIS_REQUIRED')
            except (ValueError,OSError,KeyError,TypeError,AttributeError):pass
            if e['reason']=='LATEST_ATTEMPT_UNVERIFIED':
                try:
                    from ..search_strategy import matches
                    f=core.latest_attempt(q,db)/'audit.json'
                    a=core.read(f)
                    if a.get('status') not in ('COMPLETE','ZERO_CONFIRMED'):e['reason']='LATEST_ATTEMPT_NOT_COMPLETE'
                    else:
                        try:matches(q,db,a,f.parent)
                        except (ValueError,OSError,KeyError,TypeError):e['reason']='CURRENT_APPROVAL_OR_STRATEGY_MISMATCH'
                        else:e['reason']='EVIDENCE_OR_PUBLICATION_CHECK_FAILED'
                except (ValueError,OSError,KeyError,TypeError,AttributeError):e['reason']='AUDIT_MISSING_OR_INVALID'
        sources.append(e)
    sup={'state':'NO_SUPPLEMENT_PLAN','review_complete':None}
    if supplements.enabled(p):
        try:
            h,_,registry,_=supplements.load(p);review=supplements.registry_review(p,h,registry)
            sup={'state':review['state'],'review_complete':review['state']!='REGISTRY_REVIEW_PENDING','plan_sha256':h}
        except (ValueError,OSError,KeyError,TypeError,AttributeError):sup={'state':'UNVERIFIED','review_complete':False}
    if plan and scopes.load_plan(p)[1]!=plan[1]:raise ValueError('范围计划变化')
    complete=all(e['count'] is not None for e in sources) and sup['review_complete'] is not False
    verified=sum(e['count'] is not None for e in sources)
    international=[e for e in sources if e['database'] in INTERNATIONAL]
    return {'sources_verified':verified,'sources_total':len(sources),'international_sources_verified':sum(e['count'] is not None for e in international),'international_sources_total':len(international),'status':'LOCAL_EVIDENCE_COMPLETE_NOT_PRODUCTION' if complete else 'LOCAL_EVIDENCE_INCOMPLETE','local_evidence_complete':complete,'sources':sources,'supplements':sup,'production_ready':False,'independently_verified_count':0,'note':'只核验本地证据结构及当前审批；不认证实际供应商来源、检索召回率或机构订阅。所有输出仍须人工及A52验收。'}
