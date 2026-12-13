"""Resumable title/abstract candidate exchange. Immutable per-batch receipts; no model calls."""
import json
from pathlib import Path
from ..core import sha,now,dump
from ..count_integrity import read_snapshot

def read(path):
    path=Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size>16*1024*1024:raise ValueError('候选文件路径或大小异常')
    return read_snapshot(path)
from ..v83 import candidates as C
from ..session import lease
from ..v3.store import ident
from ..v86.deployment import save_new

def _root(p,sid,pid,role):
    if role not in ('A','B'):raise ValueError('无效候选角色')
    f,x=C.load_packet(p,sid,pid)
    if x['kind']!='title':raise ValueError('仅支持题摘候选分批')
    d=f/('batches_'+role)
    if d.is_symlink():raise ValueError('候选分批目录异常')
    d.mkdir(exist_ok=True,mode=0o700)
    return f,x,d

def _pieces(x,size):
    rows=x['records'];return {f'b{i//size+1:05d}':{**x,'records':rows[i:i+size]} for i in range(0,len(rows),size)}

def init(p,sid,pid,role,model,size=25):
    if not C.nonempty(model) or len(model)>150 or type(size) is not int or not 1<=size<=100:raise ValueError('模型名称或批次大小无效')
    f,x,d=_root(p,sid,pid,role)
    with lease(d):
        if (d/'plan.json').exists() or (f/('AI_'+role+'.json')).exists():raise ValueError('已有任务，不可覆盖')
        pieces=_pieces(x,size)
        if not pieces:raise ValueError('空题包')
        # Plan is written last; failed setup is not a valid plan. Identical orphan packets may be reused.
        for k,v in pieces.items():
            path=d/(k+'.packet.json')
            if path.exists():
                if read(path)!=v:raise ValueError('残留题包与当前计划不一致；请人工复核')
            else:save_new(path,v)
        save_new(d/'plan.json',{'packet_sha256':sha(f/'packet.json'),'role':role,'model':model,'size':size,'pieces':{k:sha(d/(k+'.packet.json')) for k in pieces}})
    return status(p,sid,pid,role)

def _plan(f,x,d,role):
    a=read(d/'plan.json')
    if set(a)!={'packet_sha256','role','model','size','pieces'} or a['packet_sha256']!=sha(f/'packet.json') or a['role']!=role or type(a['size']) is not int or not 1<=a['size']<=100 or not C.nonempty(a['model']) or len(a['model'])>150:raise ValueError('分批计划无效')
    pieces=_pieces(x,a['size'])
    if not isinstance(a['pieces'],dict) or set(pieces)!=set(a['pieces']):raise ValueError('批次覆盖异常')
    for k,v in pieces.items():
        q=d/(k+'.packet.json')
        if sha(q)!=a['pieces'][k] or read(q)!=v:raise ValueError('题包被修改')
    return a,pieces

def _results(d,a,pieces):
    out={}
    if {q.name for q in d.glob('*.result.json')}-{k+'.result.json' for k in pieces}:raise ValueError('存在未知批次回执')
    for k,v in pieces.items():
        q=d/(k+'.result.json')
        if q.exists():
            z=read(q)
            if set(z)!={'batch','plan_sha256','candidates','candidate_sha256'} or z['batch']!=k or z['plan_sha256']!=sha(d/'plan.json'):raise ValueError('批次结果版本错误')
            from ..v3.store import digest
            if digest(z['candidates'])!=z['candidate_sha256']:raise ValueError('批次结果被修改')
            out[k]=C.validate_title(v,z['candidates'])
    return out

def submit(p,sid,pid,role,batch,file):
    ident(batch);f,x,d=_root(p,sid,pid,role)
    with lease(d):
        a,pieces=_plan(f,x,d,role);_results(d,a,pieces)
        if batch not in pieces:raise ValueError('未知批次')
        if (f/('AI_'+role+'.json')).exists():raise ValueError('角色已锁定')
        rows=read(file);C.validate_title(pieces[batch],rows)
        from ..v3.store import digest
        q=d/(batch+'.result.json')
        if q.exists():raise ValueError('批次已提交；不得覆盖')
        # Cooperative lock + atomic write; invalid partial outputs never become accepted receipts.
        dump(q,{'batch':batch,'plan_sha256':sha(d/'plan.json'),'candidates':rows,'candidate_sha256':digest(rows)})
    return status(p,sid,pid,role)

def status(p,sid,pid,role):
    f,x,d=_root(p,sid,pid,role)
    with lease(d):
        a,pieces=_plan(f,x,d,role);r=_results(d,a,pieces)
        return {'state':'AI_CANDIDATE_BATCHES_ONLY','role':role,'total_batches':len(pieces),'completed':list(r),'pending':[k for k in pieces if k not in r],'packet_directory':str(d.relative_to(p)),'note':'仅本地候选；失败批次可重新生成，已提交批次不可覆盖。'}

def finalize(p,sid,pid,role):
    f,x,d=_root(p,sid,pid,role)
    with lease(d):
        a,pieces=_plan(f,x,d,role);r=_results(d,a,pieces)
        if set(r)!=set(pieces):raise ValueError('仍有未完成批次')
        rows=[v for k in pieces for v in r[k].values()];C.validate_title(x,rows)
        q=d/'combined.json'
        if q.exists() and read(q)!=rows:raise ValueError('合并候选不一致')
        if not q.exists():dump(q,rows)
        return C.submit(p,sid,pid,role,a['model'],q)
