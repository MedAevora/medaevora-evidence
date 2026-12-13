"""Prespecified common-effect moderator sensitivity; independent studies only."""
import math, uuid
import numpy as np
from scipy.stats import chi2, norm
from ..core import read, dump, sha, now
from ..access import approve
from ..v7 import meta
from ..v7.numeric_guard import identities, finite_tree
from ..v7.review import uid, included


def moderators(studies, values, kind):
    identities(studies)
    ids=[s['study_id'] for s in studies]
    if len(set(ids))!=len(ids) or set(values)!=set(ids):raise ValueError('moderator 必须逐研究提供，不可静默删除')
    k=len(ids)
    if k<10:raise ValueError('至少10项独立可估计研究才执行此探索性检验')
    y=np.array([meta.num(s['estimate']) for s in studies]);v=np.array([meta.num(s['variance']) for s in studies])
    if np.any(v<=0):raise ValueError('方差必须为正')
    group=None
    if kind=='continuous':
        x=np.array([meta.num(values[i]) for i in ids]);center=float(x.mean());scale=float(x.std())
        if not math.isfinite(scale) or scale<=0:raise ValueError('协变量无变异')
        X=np.column_stack([np.ones(k),(x-center)/scale]);names=['intercept_at_mean','slope_per_unit'];transform=np.diag([1.,1./scale])
    elif kind=='categorical':
        if any(not isinstance(values[i],str) or not values[i].strip() for i in ids):raise ValueError('分组须为非空字符串')
        group=sorted(set(values.values()));counts={g:sum(values[i]==g for i in ids) for g in group}
        if len(group)<2 or min(counts.values())<2 or k<10*(len(group)-1):raise ValueError('分组不足或每个参数研究数不足')
        X=np.column_stack([np.ones(k)]+[[float(values[i]==g) for i in ids] for g in group[1:]]);names=['reference:'+group[0]]+['difference:'+g for g in group[1:]];transform=np.eye(len(group))
    else:raise ValueError('未知 moderator 类型')
    A=X/np.sqrt(v[:,None]);b=y/np.sqrt(v)
    if np.linalg.matrix_rank(A)!=X.shape[1] or np.linalg.cond(A)>1e10:raise ValueError('设计矩阵不稳定')
    coef=np.linalg.lstsq(A,b,rcond=None)[0];cov=np.linalg.inv(A.T@A)
    q_res=float(np.sum((b-A@coef)**2));mu=float(np.dot(1/v,y)/sum(1/v));q_total=float(np.sum((y-mu)**2/v));q_mod=max(0.,q_total-q_res)
    df=X.shape[1]-1;co=transform@coef;cv=transform@cov@transform.T
    rows=[]
    for n,z,se in zip(names,co,np.sqrt(np.diag(cv))):rows.append({'term':n,'estimate_analysis_scale':float(z),'se':float(se),'ci95':[float(z-1.95996398454*se),float(z+1.95996398454*se)]})
    out={'k':k,'kind':kind,'coefficients':rows,'Q_total':q_total,'Q_residual':q_res,'Q_moderator':q_mod,'df_moderator':df,'p_moderator':float(chi2.sf(q_mod,df)),'df_residual':k-X.shape[1],'p_residual':float(chi2.sf(q_res,k-X.shape[1])),'status':'COMMON_EFFECT_SENSITIVITY_ONLY','warnings':['固定逆方差权重；并未估计残余 tau²，异质性明显时不应作为主要推断','研究层面相关性不是患者层面效应修饰或因果关系；不按显著性筛选协变量']}
    if group:out['groups']={g:{'k':counts[g],'estimate_analysis_scale':float(np.dot(1/v[[values[i]==g for i in ids]],y[[values[i]==g for i in ids]])/sum(1/v[[values[i]==g for i in ids]]))} for g in group}
    else:out['moderator_center']=center
    return finite_tree(out)


def run(p,sid,aid,path,reviewer):
    if not reviewer.strip():raise ValueError('需要人工确认者')
    cfg=read(path)
    if set(cfg)!= {'kind','name','rationale','values'} or any(not isinstance(cfg[k],str) or not cfg[k].strip() for k in ('name','rationale')):raise ValueError('须提供变量、事先规定依据及逐研究取值')
    b=meta.run(p,sid,aid);out=moderators(b['studies'],cfg['values'],cfg['kind']);approve('确认 moderator 为已预设或明确标为探索性；数值已人工核对')
    f=p/'v7'/'screen'/uid(sid)/'analysis'/uid(aid)/'v83_moderators'/uuid.uuid4().hex;f.mkdir(parents=True)
    dump(f/'spec.json',cfg);out.update(id=f.name,metric=b['metric'],reviewer=reviewer,at=now(),spec_sha256=sha(f/'spec.json'),extraction_audit_sha256=b['extraction_audit_sha256']);dump(f/'result.json',out);return out
