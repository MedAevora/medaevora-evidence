"""Independent-study mixed-effects and rare-event sensitivity analyses."""
import math
import numpy as np
from scipy.optimize import minimize_scalar
from scipy.stats import t, norm, f
from ..v7 import meta
from ..v7.numeric_guard import identities, finite_tree, ratio_exp


def vectors(studies, minimum=2):
    identities(studies)
    ids=[r['study_id'].strip().casefold() for r in studies]
    if len(ids)<minimum or not all(ids) or len(set(ids))!=len(ids):
        raise ValueError('独立研究数量不足或研究标识重复')
    y=np.array([meta.num(r['estimate']) for r in studies]); v=np.array([meta.num(r['variance']) for r in studies])
    if np.any(v<=0): raise ValueError('方差必须为正')
    return y,v


def mixed(studies, values):
    """Single continuous moderator, centered at its mean; REML + HK/modified HK."""
    y,v=vectors(studies,10); k=len(y); ids=[r['study_id'] for r in studies]
    if set(ids)!=set(values): raise ValueError('必须提供每项可估计研究的协变量')
    x=np.array([meta.num(values[i]) for i in ids]); xc=float(x.mean()); xs=float(x.std())
    if not math.isfinite(xs) or xs<=0: raise ValueError('协变量无变异')
    X=np.column_stack((np.ones(k),(x-xc)/xs)); origin=float(y.mean()); scale=float(max(y.std(),np.sqrt(v.max())))
    if not math.isfinite(scale) or scale<=0: raise ValueError('效应尺度异常')
    z=(y-origin)/scale; u=(np.sqrt(v)/scale)**2
    if not np.all(np.isfinite(z)) or not np.all(np.isfinite(u)) or np.any(u<=0): raise ValueError('数值尺度异常')
    def profile(a, full=False):
        w=1/(u+a); A=X*np.sqrt(w[:,None]); b=z*np.sqrt(w)
        if np.linalg.cond(A)>1e10: raise ValueError('加权设计矩阵不稳定')
        q,r=np.linalg.qr(A,mode='reduced'); beta=np.linalg.solve(r,q.T@b); rss=float(np.sum((b-A@beta)**2))
        obj=.5*(np.log(u+a).sum()+2*np.log(np.abs(np.diag(r))).sum()+rss)
        if full:
            ri=np.linalg.inv(r); return beta,ri@ri.T,rss
        return float(obj)
    grid=np.r_[0.,np.geomspace(max(min(float(u.min())*1e-4,1e-6),1e-14),100.,300)]
    vals=np.array([profile(a) for a in grid]); candidates=[(vals[0],0.)]
    if not np.all(np.isfinite(vals)) or vals[-1]<=vals[-2]: raise ValueError('REML 搜索边界未确认')
    for i in range(1,len(grid)-1):
        if vals[i]<=vals[i-1] and vals[i]<=vals[i+1]:
            r=minimize_scalar(profile,bounds=(grid[i-1],grid[i+1]),method='bounded',options={'xatol':1e-14})
            if not r.success: raise ValueError('REML 未收敛')
            candidates.append((r.fun,r.x))
    r=minimize_scalar(profile,bounds=(0.,grid[1]),method='bounded',options={'xatol':1e-15})
    if r.success: candidates.append((r.fun,r.x))
    _,a=min(candidates,key=lambda x:x[0]); beta,cov,rss=profile(a,True)
    T=np.diag([scale,scale/xs]); coef=T@beta+np.array([origin,0.]); cov=T@cov@T.T
    df=k-2; hk=rss/df; crit=float(t.ppf(.975,df)); rows=[]
    for name,b,se in zip(('intercept_at_mean','slope_per_unit'),coef,np.sqrt(np.diag(cov))):
        h=se*math.sqrt(hk); m=se*math.sqrt(max(1.,hk))
        rows.append(dict(term=name,estimate=float(b),se_classic=float(se),se_HK=float(h),se_modified_HK=float(m),ci95_HK=[float(b-crit*h),float(b+crit*h)],ci95_modified_HK=[float(b-crit*m),float(b+crit*m)],p_modified_HK=float(2*t.sf(abs(b/m),df))))
    return finite_tree(dict(k=k,moderator_center=xc,tau2_REML=float(a*scale**2),df=df,HK_scale=rss/df,coefficients=rows,status='EXPLORATORY_REVIEW_REQUIRED',warnings=['单一连续协变量；研究层面关联不等于个体效应修饰','REML 数值搜索非全局最优证明；HK 为近似推断；不按显著性选变量','未校正多重检验及协变量测量误差']))


def rare(rows):
    """Peto common OR and Mantel-Haenszel common OR, no continuity correction."""
    if len(rows)<2: raise ValueError('至少两项研究')
    identities(rows)
    ids=set(); records=set(); p=[]; omitted=[]; mh=[]; imbalanced=0; total_events=0; total_n=0; max_risk=0
    for r in rows:
        ident=r['study_id'].strip().casefold(); rec=r['record_key']
        if not ident or ident in ids or rec in records: raise ValueError('研究/报告重复')
        ids.add(ident); records.add(rec)
        a,n,c,m=[meta.integer(r['data'][key]) for key in ('events_t','n_t','events_c','n_c')]
        if not n or not m or a>n or c>m: raise ValueError('事件或样本量无效')
        N=n+m; b=n-a; d=m-c; e=a+c
        total_events+=e; total_n+=N; max_risk=max(max_risk,a/n,c/m)
        if max(n,m)/min(n,m)>2: imbalanced+=1
        if e in (0,N): omitted.append({'study_id':r['study_id'],'reason':'DOUBLE_ZERO_OR_ALL_EVENT_NO_OR_INFORMATION'});continue
        V=n*m*e*(N-e)/(N*N*(N-1));p.append((a-n*e/N,V))
        mh.append((a,b,c,d,N))
    if len(p)<2: raise ValueError('至少两项有 OR 信息的研究')
    def result(b,se):
        if not math.isfinite(b) or not math.isfinite(se) or se<=0: raise ValueError('统计量不稳定')
        return {'log_OR':b,'OR':ratio_exp(b),'se_log_OR':se,'ci95':[ratio_exp(b-1.95996398454*se),ratio_exp(b+1.95996398454*se)]}
    O=sum(o for o,v in p); V=sum(v for o,v in p); peto=result(O/V,1/math.sqrt(V))
    R=sum(a*d/N for a,b,c,d,N in mh); S=sum(b*c/N for a,b,c,d,N in mh)
    mh_out=None
    if R>0 and S>0:
        # Robins–Breslow–Greenland variance for log MH OR.
        P=sum((a+d)*a*d/N**2 for a,b,c,d,N in mh)
        Q=sum(((a+d)*b*c+(b+c)*a*d)/N**2 for a,b,c,d,N in mh)
        T=sum((b+c)*b*c/N**2 for a,b,c,d,N in mh)
        mh_out=result(math.log(R/S),math.sqrt(.5*(P/R**2+Q/(R*S)+T/S**2)))
    return finite_tree(dict(k_total=len(rows),k_informative=len(p),noninformative=omitted,Peto=peto,MH=mh_out,overall_event_fraction=total_events/total_n,max_arm_event_fraction=max_risk,imbalanced_studies=imbalanced,status='EXPLORATORY_REVIEW_REQUIRED',warnings=['共同 OR 敏感性分析，不是随机效应模型；双零/全事件研究对 OR 无信息，不代表被排除出系统评价','Peto 仅在极低事件风险、组间样本量接近、效应较小时考虑；不得根据显著性自动选模型','MH 极端单向事件可能不可估计；不自动加 0.5','观察性研究未经调整的计数不能替代调整后效应']))


def egger(studies, metric):
    """Classic Egger regression for MD only, not a publication-bias verdict."""
    if metric!='MD': raise ValueError('本版仅允许 MD 的经典 Egger；OR/RR/SMD 等需适配检验')
    y,v=vectors(studies,10); se=np.sqrt(v); x=1/se
    if np.ptp(x)<=1e-10*max(abs(x)): raise ValueError('研究精度近乎相同，不适用')
    A=np.column_stack([np.ones(len(x)),x]); b=y/se
    if np.linalg.cond(A)>1e10: raise ValueError('Egger 设计矩阵不稳定')
    coef=np.linalg.lstsq(A,b,rcond=None)[0]; rss=float(np.sum((b-A@coef)**2)); df=len(y)-2
    s=float(np.sqrt(np.linalg.inv(A.T@A)[0,0]*rss/df))
    if s<=0 or not math.isfinite(s): raise ValueError('Egger 残差方差不足')
    crit=float(t.ppf(.975,df)); intercept=float(coef[0]); center=float(np.dot(y,1/v)/sum(1/v))
    return finite_tree(dict(k=len(y),intercept=intercept,se=s,ci95=[intercept-crit*s,intercept+crit*s],p=float(2*t.sf(abs(intercept/s),df)),funnel_reference=center,points=[{'study_id':r['study_id'],'effect':float(e),'se':float(s)} for r,e,s in zip(studies,y,se)],warnings=['漏斗图不对称不是发表偏倚的证明；异质性、小样本效应等也可能导致不对称','不显著也不能排除偏倚；至少10项只是经验下限'],status='EXPLORATORY_REVIEW_REQUIRED'))
