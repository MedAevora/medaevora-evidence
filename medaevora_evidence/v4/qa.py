"""Independent deterministic checklist, read-only on approved evidence."""
from ..catalog import DB
from ..v3.research import verified_run
from ..core import read,sha
from .guide import instruction

def review(st,project):
    p=st.path(project);out=[]
    from ..r2 import scopes
    if scopes.plan_enabled(p) and not p.name.startswith(scopes.PREFIX):
        _,units,gaps=scopes.verified_records(p,allow_empty=True)
        for db in DB:
            relevant=[u for u in units if u['db']==db]; complete=db not in gaps
            total=sum(u['count'] for u in relevant if u['count'] is not None) if complete else None
            out.append({'db':db,'status':'EVIDENCE_CHECKED' if complete else 'NOT_VERIFIED','hits':total,'records':total,'source_units':relevant,'seed_status':'SCOPED_SEED_REVIEW_REQUIRED'})
        return {'project':project,'databases':out,'source_units':units,'all_ten_evidence_checked':not gaps,'note':'按批准子库范围核验本地原始证据与计数；种子/PRESS真实方法学验收、补充来源和生产认证仍未完成。'}
    for db in DB:
        try:
            f,a,rows=verified_run(p,db);ids=[r.get('id') for r in rows]
            if any(not i for i in ids) or len(ids)!=len(set(ids)) or any(r.get('database')!=db or not r.get('title') for r in rows):raise ValueError('record identity')
            s=read(p/'strategies'/f'{db}.json'); missing=[k for k in ('controlled_terms_verified','free_text_synonyms_reviewed','field_tags_reviewed','boolean_reviewed','limits_justified','question_translation_reviewed') if s.get(k) is not True]
            if not s.get('press_review_note'):missing.append('press_review_note')
            if not s.get('known_study_validation_note'):missing.append('known_study_validation_note')
            golden=p/'v3'/f'golden-{db}.json'; seed='NOT_CHECKED'
            if golden.exists():
                g=read(golden)
                if g.get('audit_sha256')==sha(f):seed='SEEDS_FOUND' if g.get('denominator',0)>0 and g.get('confirmed')==g.get('denominator') else 'SEEDS_REVIEW_REQUIRED'
                else:seed='STALE'
            out.append({'db':db,'status':'EVIDENCE_CHECKED' if not missing else 'METHOD_REVIEW_REQUIRED','hits':a['hits'],'records':len(rows),'missing_checks':missing,'seed_status':seed,'audit_sha256':sha(f)})
        except (ValueError,OSError,KeyError,TypeError):out.append({'db':db,'status':'NOT_VERIFIED','hits':None,'records':None,'guidance':instruction('INCOMPLETE')})
    return {'project':project,'databases':out,'all_ten_evidence_checked':all(x['status']=='EVIDENCE_CHECKED' for x in out),'note':'独立程序检查而非独立人工 PRESS；不能证明检索真实召回率、订阅权限或研究纳入正确。'}
