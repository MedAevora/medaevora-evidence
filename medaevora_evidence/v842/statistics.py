"""Prespecified multi-moderator REML/HK, independent study effects only."""
import math
import numpy as np
from scipy.optimize import minimize_scalar
from scipy.stats import t, f
from ..v84.statistics import vectors
from ..v7.meta import num
from ..v7.numeric_guard import finite_tree


def mixed(studies, moderators):
    y,v=vectors(studies,10); k=len(y); ids=[r['study_id'] for r in studies]
    if not isinstance(moderators,list) or not 1<=len(moderators)<=8: raise ValueError('需要1至8个预设协变量')
    X=[np.ones(k)]; names=['intercept']; transform=[1.]; centers={}; categories={}; seen=set(); groups={}
    for m in moderators:
        name=m['name']; kind=m['kind']; values=m['values']
        if not isinstance(name,str) or not name.strip() or name in seen or name=='intercept' or '[' in name or ']' in name: raise ValueError('协变量名称无效或重复')
        seen.add(name)
        if not isinstance(values,dict) or set(values)!=set(ids): raise ValueError('每项研究必须有完整协变量')
        start=len(X)
        if kind=='continuous':
            if set(m)!={'name','kind','values'}: raise ValueError('连续变量字段无效')
            x=np.array([num(values[i]) for i in ids]); center=float(x.mean()); sd=float(x.std())
            if not math.isfinite(sd) or sd<=0 or not math.isfinite(center): raise ValueError('连续变量无变异或尺度异常')
            X.append((x-center)/sd); names.append(name); transform.append(1/sd); centers[name]=center
        elif kind=='categorical':
            if set(m)!={'name','kind','values','reference'}: raise ValueError('分类变量必须预设参照组')
            x=[values[i] for i in ids]
            if not all(isinstance(z,str) and z.strip() for z in x): raise ValueError('分类标签缺失')
            levels=sorted(set(x)); ref=m['reference']
            if ref not in levels or len(levels)<2 or any(x.count(z)<3 for z in levels): raise ValueError('参照组无效或分类层级样本过少（至少3项独立研究）')
            categories[name]={'reference':ref,'counts':{z:x.count(z) for z in levels}}
            for z in levels:
                if z!=ref: X.append(np.array([float(a==z) for a in x]));names.append(f'{name}[{z}]');transform.append(1.)
        else: raise ValueError('未知协变量类型')
        groups[name]=list(range(start,len(X)))
    X=np.column_stack(X); p=X.shape[1]
    if k<10*(p-1) or k<=p: raise ValueError('保守门槛：每个非截距参数至少10项研究')
    if np.linalg.matrix_rank(X)!=p or np.linalg.cond(X)>1e8: raise ValueError('共线或病态设计矩阵')
    origin=float(y.mean()); scale=float(max(y.std(),np.sqrt(v.max())))
    if not math.isfinite(scale) or scale<=0: raise ValueError('效应尺度异常')
    z=(y-origin)/scale; u=(np.sqrt(v)/scale)**2
    if not np.all(np.isfinite(z)) or not np.all(np.isfinite(u)) or np.any(u<=0): raise ValueError('数值尺度异常')
    def prof(a,full=False):
        w=1/(u+a); A=X*np.sqrt(w[:,None]); b=z*np.sqrt(w)
        if np.linalg.cond(A)>1e10: raise ValueError('加权设计矩阵不稳定')
        q,r=np.linalg.qr(A,mode='reduced'); beta=np.linalg.solve(r,q.T@b); rss=float(np.sum((b-A@beta)**2))
        if full:
            ri=np.linalg.inv(r);return beta,ri@ri.T,rss
        return float(.5*(np.log(u+a).sum()+2*np.log(np.abs(np.diag(r))).sum()+rss))
    grid=np.r_[0.,np.geomspace(max(min(float(u.min())*1e-4,1e-6),1e-14),100.,300)]
    vals=np.array([prof(a) for a in grid]); candidates=[(vals[0],0.)]
    if not np.all(np.isfinite(vals)) or vals[-1]<=vals[-2]: raise ValueError('REML 搜索边界未确认')
    intervals=[(0.,grid[1])]+[(grid[i-1],grid[i+1]) for i in range(1,len(grid)-1) if vals[i]<=vals[i-1] and vals[i]<=vals[i+1]]
    for lo,hi in intervals:
        opt=minimize_scalar(prof,bounds=(lo,hi),method='bounded',options={'xatol':1e-14})
        if not opt.success: raise ValueError('REML 未收敛')
        candidates.append((opt.fun,opt.x))
    _,a=min(candidates,key=lambda x:x[0]); beta,cov,rss=prof(a,True)
    T=np.diag(np.array(transform)*scale); beta=T@beta;beta[0]+=origin;cov=T@cov@T.T
    df=k-p; hk=rss/df; mh=max(1.,hk);crit=float(t.ppf(.975,df));rows=[]
    for name,b,se in zip(names,beta,np.sqrt(np.diag(cov))):
        h=se*math.sqrt(hk); m=se*math.sqrt(mh)
        rows.append(dict(term=name,estimate=float(b),se_classic=float(se),se_HK=float(h),se_modified_HK=float(m),ci95_HK=[float(b-crit*h),float(b+crit*h)],ci95_modified_HK=[float(b-crit*m),float(b+crit*m)],p_modified_HK=float(2*t.sf(abs(b/m),df))))
    def test(idx):
        b=beta[idx];C=cov[np.ix_(idx,idx)]*mh; stat=float(b@np.linalg.solve(C,b)/len(idx));return {'F_modified_HK':stat,'df1':len(idx),'df2':df,'p':float(f.sf(stat,len(idx),df))}
    return finite_tree({'k':k,'p':p,'df':df,'tau2_REML':float(a*scale**2),'HK_scale':hk,'continuous_centers':centers,'categorical_levels':categories,'coefficients':rows,'covariance_classic':cov.tolist(),'omnibus':test(list(range(1,p))),'moderator_tests':{n:test(idx) for n,idx in groups.items()},'status':'EXPLORATORY_REVIEW_REQUIRED','warnings':['每非截距参数10项、每类别3项只是本软件保守门槛，不保证功效或可靠推断','研究层面关联不能解释为个体因果效应修饰；不自动选择协变量或显著模型','共享残余tau²；未实现相关效应、交互、缺失插补或多重检验校正；HK近似推断']})
