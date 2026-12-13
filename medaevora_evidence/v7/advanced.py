"""Exploratory independent-study pairwise random effects. No automatic model selection."""
import math
import numpy as np
from scipy.optimize import minimize_scalar
from scipy.stats import t, norm
from . import meta
from .numeric_guard import identities, finite_tree, ratio_exp
from ..core import dump, sha
from .review import uid


def fit(studies, ratio=False):
    if type(ratio) is not bool:raise ValueError('ratio 必须为布尔值')
    identities(studies,required=False)  # anonymous numeric fixtures only; production meta.run binds IDs
    y=np.asarray([meta.num(r['estimate']) for r in studies],dtype=float)
    v=np.asarray([meta.num(r['variance']) for r in studies],dtype=float)
    k=len(y)
    if k<2 or not np.all(np.isfinite(y)) or not np.all(np.isfinite(v)) or np.any(v<=0):
        raise ValueError('至少两个有限独立效应，方差必须为正')
    # Standardize effect scale for numerical conditioning; optimize restricted likelihood
    # over nonnegative tau^2, explicitly comparing boundary and interior candidates.
    origin=float(np.mean(y)); scale=float(max(np.std(y),np.sqrt(np.max(v))))
    if not math.isfinite(scale) or scale<=0:raise ValueError('数值尺度异常')
    z=(y-origin)/scale; u=(np.sqrt(v)/scale)**2
    if not np.all(np.isfinite(z)) or np.any(u<=0):raise ValueError('数值尺度异常')
    def profile(a):
        w=1/(u+a); sw=w.sum(); mu=np.dot(w,z)/sw
        return float(.5*(np.log(u+a).sum()+np.log(sw)+np.dot(w,(z-mu)**2)))
    # Dense log-grid plus bounded optimization of candidate local minima; not a global proof.
    grid=np.r_[0.,np.geomspace(max(float(u.min())*1e-4,1e-14),100.,257)]
    vals=[profile(a) for a in grid]
    if not np.all(np.isfinite(vals)):raise ValueError('REML 数值异常')
    if vals[-1]<=vals[-2]:raise ValueError('REML 上界未确认，停止计算')
    candidates=[(vals[0],0.)]
    for i in range(1,len(grid)-1):
        if vals[i]<=vals[i-1] and vals[i]<=vals[i+1]:
            r=minimize_scalar(profile,bounds=(grid[i-1],grid[i+1]),method='bounded',options={'xatol':1e-13})
            if not r.success:raise ValueError('REML 未收敛')
            candidates.append((float(r.fun),float(r.x)))
    # Refine first interval to cover small interior roots.
    r=minimize_scalar(profile,bounds=(0.,grid[1]),method='bounded',options={'xatol':1e-15})
    if r.success:candidates.append((float(r.fun),float(r.x)))
    _,a=min(candidates,key=lambda q:q[0]); tau=float(a*scale*scale)
    w=1/(u+a); sw=float(w.sum()); mz=float(np.dot(w,z)/sw)
    mu=origin+scale*mz; se0=scale/math.sqrt(sw)
    q=float(np.dot(w,(z-mz)**2)/(k-1)); sehk=se0*math.sqrt(q); semod=se0*math.sqrt(max(1.,q))
    tr=ratio_exp if ratio else lambda a:a
    crit=float(t.ppf(.975,k-1)); zcrit=float(norm.ppf(.975))
    def ci(se,c):return [tr(mu-c*se),tr(mu+c*se)]
    # Same t_(k-1) convention as the metafor predict() documented example.
    # Suppress PI for fewer than 3 studies; it is approximate, not a CI.
    pi=ci(math.sqrt(tau+sehk**2),crit) if k>=3 else None
    out={'k':k,'tau2_REML':tau,'analysis_scale_estimate':mu,'estimate':tr(mu), 'se_classic':se0,'se_HK':sehk,'HK_scale':q,'se_modified_HK':semod,'ci95_normal':ci(se0,zcrit),'ci95_HK':ci(sehk,crit),'ci95_modified_HK':ci(semod,crit),'prediction95_HK_t_k_minus_1':pi,'weights_percent':[float(a/sw*100) for a in w],'warnings':['探索性结果；模型及零格处理应在分析前预先指定','预测区间基于正态随机效应和近似 t 分布，小样本或 tau² 不确定时不稳定','HK 方差缩减时同时报告 modified HK；不按显著性挑选模型']}
    if k<5:out['warnings'].append('研究数少，异质性与区间估计不稳定')
    if q<1:out['warnings'].append('HK 缩放因子小于 1，原始 HK 可能过窄')
    return finite_tree(out)


def compare(base):
    studies=base['studies']; ratio=base['metric'] not in ('MD','SMD','RD','SMD_HEDGES')
    out=fit(studies,ratio);out['metric']=base['metric'];out['nonestimable']=base['nonestimable'];out['DL']=base['random_effect_DL_normal_CI'];out['common_effect']=base['common_effect'];out['Q']=base['Q'];out['I2_Q_percent']=base['I2_percent'];out['leave_one_out']=[]
    if len(studies)>=3:
        for i,r in enumerate(studies):
            x=fit(studies[:i]+studies[i+1:],ratio)
            out['leave_one_out'].append({'omitted_study_id':r['study_id'],'estimate':x['estimate'],'ci95_HK':x['ci95_HK'],'tau2_REML':x['tau2_REML']})
    return finite_tree(out)


def run(p,sid,aid):
    # Reuse existing fulltext/extraction hash gates, never consume arbitrary result.json.
    b=meta.run(p,sid,aid);out=compare(b);out.update(status='EXPLORATORY_REVIEW_REQUIRED',analysis_id=aid,extraction_audit_sha256=b['extraction_audit_sha256'],plan=b['plan'])
    f=p/'v7'/'screen'/uid(sid)/'analysis'/uid(aid)
    dump(f/'advanced_result.json',out);return out
