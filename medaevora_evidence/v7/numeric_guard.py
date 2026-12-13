"""Shared defensive checks for exploratory independent-effect models."""
import math
from numbers import Real

def identities(studies, required=True):
    for key in ('study_id','record_key'):
        present=[key in r for r in studies]
        if not any(present) and (key!='study_id' or not required):continue
        if not all(present):raise ValueError('研究/报告标识部分缺失')
        ids=[r[key] for r in studies]
        if any(not isinstance(i,str) or not i.strip() for i in ids):raise ValueError('研究/报告标识无效')
        if len({i.strip().casefold() for i in ids})!=len(ids):raise ValueError('研究/报告重复；不支持相关效应')

def finite_tree(x):
    if isinstance(x,dict):
        for v in x.values():finite_tree(v)
    elif isinstance(x,(list,tuple)):
        for v in x:finite_tree(v)
    elif isinstance(x,Real) and not math.isfinite(x):raise ValueError('非有限统计结果，禁止发布')
    return x

def ratio_exp(x):
    try:y=math.exp(x)
    except OverflowError:raise ValueError('比值效应量超出数值范围') from None
    if not math.isfinite(y) or y<=0:raise ValueError('比值效应量超出数值范围')
    return y
