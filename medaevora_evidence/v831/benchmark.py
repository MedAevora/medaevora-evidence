"""Offline benchmark with separate public packets and private references.
Local hash locks detect accidental changes, not a malicious user with vault access.
"""
import csv, hashlib, json, math, os, re, secrets, uuid
from itertools import combinations
from pathlib import Path
from collections import Counter
from functools import wraps
from ..session import lease, ProfileBusy

VERSION=1
MAX_BATCH=100
MAX_BYTES=1_000_000
DECISIONS={'include','exclude','uncertain'}

def fail(msg): raise ValueError(msg)
def nonempty(x): return isinstance(x,str) and bool(x.strip())
def fields(x, keys):
    if not isinstance(x,dict) or set(x)!=set(keys): fail('字段不符合冻结的任务格式')
def read(p):
    def pairs(items):
        d={}
        for k,v in items:
            if k in d: fail('JSON 重复键')
            d[k]=v
        return d
    return json.loads(Path(p).read_text(encoding='utf-8'),object_pairs_hook=pairs,parse_constant=lambda x:fail('非有限 JSON 数值'))
def canonical(x): return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')
def digest(x): return hashlib.sha256(canonical(x)).hexdigest()
def filehash(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write(p,x):
    p=Path(p)
    with os.fdopen(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w',encoding='utf-8') as f:
        json.dump(x,f,ensure_ascii=False,indent=2,allow_nan=False)
def number(x): return type(x) in (int,float) and math.isfinite(x)
def token(x):
    if not isinstance(x,str) or not re.fullmatch(r'[a-f0-9]{32}',x): fail('非法 ID')
    return x

def metadata(m):
    fields(m,('dataset','version','source','license','reference_stage','data_class','review_id','criteria','split'))
    if not all(nonempty(v) for v in m.values()): fail('须填写来源、许可、评价阶段、数据类别、综述及纳排标准')
    if m['data_class'] not in ('synthetic','public_human_labels','public_structured_counts','local_human_labels'): fail('未知数据类别')
    if m['split'] not in ('development','holdout'): fail('须标明开发集或保留集')
    return m

def import_screen(path, *, id_col='id', title_col='title', abstract_col='abstract', label_col='label'):
    """Explicit column mapping; 0/1 only. No inferred negatives or silent row dropping."""
    cols=[id_col,title_col,abstract_col,label_col]
    if len(set(cols))!=4: fail('列映射重复')
    with open(path,encoding='utf-8-sig',newline='') as f:
        r=csv.DictReader(f)
        if not r.fieldnames or len(set(r.fieldnames))!=len(r.fieldnames) or not set(cols)<=set(r.fieldnames): fail('CSV 列缺失或重复')
        rows=[]
        for row in r:
            if None in row or any(row[c] is None for c in cols): fail('CSV 行结构异常')
            label=row[label_col].strip()
            if label not in ('0','1'): fail('标签必须明确为 0 或 1；未标注不能视为排除')
            rows.append({'source_id':row[id_col].strip(),'title':row[title_col],'abstract':row[abstract_col],'label':int(label)})
    return rows

def normalize_rows(kind, rows):
    if kind not in ('screen','extract'):fail('未知任务')
    if not isinstance(rows,list) or not rows: fail('数据集为空')
    source_ids=set(); identities=set(); result=[]
    for r in rows:
        fields(r, ('source_id','title','abstract','label') if kind=='screen' else ('source_id','task','blocks','gold'))
        sid=r['source_id']
        if not nonempty(sid) or sid.strip() in source_ids: fail('来源记录 ID 缺失或重复')
        source_ids.add(sid.strip())
        if kind=='screen':
            if not nonempty(r['title']) or not isinstance(r['abstract'],str) or type(r['label']) is not int or r['label'] not in (0,1): fail('无效筛选参考记录')
            x={'title':r['title'],'abstract':r['abstract']}; g={'label':r['label']}
        else:
            if not isinstance(r['task'],dict) or set(r['task'])!={'outcome','timepoint','population','comparison','direction','unit','effect_basis'} or not all(nonempty(v) for v in r['task'].values()): fail('提取任务须明确定义七个维度')
            b=r['blocks']; g=r['gold']
            if not isinstance(b,dict) or not b or not all(nonempty(k) and nonempty(v) for k,v in b.items()): fail('来源块缺失')
            if not isinstance(g,dict) or not g: fail('缺参考字段')
            for k,v in g.items():
                fields(v,('value','abs_tol','locators'))
                if not nonempty(k) or not number(v['abs_tol']) or v['abs_tol']<0 or not isinstance(v['locators'],list) or len(set(v['locators']))!=len(v['locators']) or not set(v['locators'])<=set(b): fail('参考字段容差或定位无效')
                if v['value'] is not None and (not number(v['value']) or not v['locators']): fail('参考值须为有限数并有定位')
                if v['value'] is None and v['locators']: fail('缺失参考值不设证据位置')
            x={'task':r['task'],'blocks':b,'fields':sorted(g)}
        h=digest(x)
        if h in identities: fail('重复题目；先核实记录身份，避免重复计权')
        identities.add(h); result.append((sid,x,g))
    return result

def prepare(kind, rows, meta, vault, export, batch_size=40):
    if kind not in ('screen','extract'): fail('未知任务')
    metadata(meta)
    if kind=='screen' and meta['reference_stage'] not in ('final_inclusion','title_abstract'): fail('须标明筛选标签阶段')
    if kind=='extract' and meta['reference_stage'] not in ('structured_counts','fulltext_extraction'): fail('须标明提取标签阶段')
    if type(batch_size) is not int or not 1<=batch_size<=MAX_BATCH: fail('批大小须为 1–100')
    v,e=Path(vault).resolve(),Path(export).resolve()
    if v==e or v in e.parents or e in v.parents: fail('私有参考与公开题包须在不同非嵌套目录')
    if v.exists() or e.exists(): fail('须指定全新目录，禁止覆盖历史盲测')
    normalized=normalize_rows(kind,rows)
    secrets.SystemRandom().shuffle(normalized)
    run=uuid.uuid4().hex; batches=[]; gold={}; current=[]
    for sid,x,g in normalized:
        rid=uuid.uuid4().hex; item={'id':rid,**x}
        if len(canonical(item))>MAX_BYTES-4096: fail('单条任务过大，不允许静默截断')
        if current and (len(current)>=batch_size or len(canonical(current+[item]))>MAX_BYTES-4096):
            batches.append(current); current=[]
        current.append(item);gold[rid]={'source_id':sid,'reference':g}
    if current: batches.append(current)
    packets=[]
    for batch in batches:
        packet={'schema':VERSION,'run_id':run,'batch_id':uuid.uuid4().hex,'kind':kind,'criteria':meta['criteria'],'items':batch}
        if len(canonical(packet))>MAX_BYTES: fail('题包超限；缩小批大小或准则长度')
        packets.append(packet)
    v.mkdir(parents=True,mode=0o700);e.mkdir(parents=True,mode=0o700)
    (v/'submissions').mkdir(mode=0o700);(v/'packets').mkdir(mode=0o700)
    for p in packets:
        name=p['batch_id']+'.json';write(v/'packets'/name,p);write(e/name,p)
    ref={'schema':VERSION,'run_id':run,'kind':kind,'metadata':meta,'gold':gold,'batches':{p['batch_id']:digest(p) for p in packets},'source_sha256':digest(rows)}
    write(v/'reference.json',ref);write(v/'lock.json',{'reference_sha256':digest(ref)})
    return {'run_id':run,'kind':kind,'records':len(gold),'batches':len(packets),'status':'BLIND_PACKETS_CREATED','warning':'只交付单个题包，不共享私有目录；同一账号并非安全隔离。'}

def load(vault):
    v=Path(vault);r=read(v/'reference.json');lock=read(v/'lock.json')
    if digest(r)!=lock['reference_sha256']: fail('参考数据锁失效')
    packets={}; ids=[]
    for bid,h in r['batches'].items():
        token(bid);p=read(v/'packets'/(bid+'.json'))
        if digest(p)!=h or p['run_id']!=r['run_id'] or p['batch_id']!=bid: fail('冻结题包已变化')
        for item in p['items']: ids.append(item['id'])
        packets[bid]=p
    if len(ids)!=len(set(ids)) or set(ids)!=set(r['gold']): fail('题包覆盖异常')
    return v,r,packets

def serialized(fn):
    @wraps(fn)
    def wrapped(vault,*args,**kwargs):
        v=Path(vault)
        if not v.is_dir():fail('盲测目录不存在')
        try:
            with lease(v):return fn(vault,*args,**kwargs)
        except ProfileBusy:fail('盲测正在执行其他操作，稍后重试')
    return wrapped

@serialized
def register(vault, model, prompt_sha256, config):
    v,r,_=load(vault)
    if not nonempty(model) or not isinstance(prompt_sha256,str) or not re.fullmatch('[a-f0-9]{64}',prompt_sha256) or not isinstance(config,dict) or not config: fail('须预登记模型、提示词哈希及配置')
    if (v/'scoring_started.json').exists(): fail('评分开始后不再登记模型；另建实验')
    mid=uuid.uuid4().hex;d=v/'submissions'/mid;d.mkdir(mode=0o700)
    m={'model_id':mid,'model':model,'prompt_sha256':prompt_sha256,'config':config,'reference_sha256':digest(r)}
    write(d/'registration.json',m);write(d/'registration.lock.json',{'sha256':digest(m)})
    return {'model_id':mid}

def registration(v,r,mid):
    d=v/'submissions'/token(mid);m=read(d/'registration.json')
    if digest(m)!=read(d/'registration.lock.json')['sha256'] or m['reference_sha256']!=digest(r) or m['model_id']!=mid: fail('模型登记锁失效')
    return d,m

def validate_predictions(packet, data):
    fields(data,('run_id','batch_id','predictions'))
    if data['run_id']!=packet['run_id'] or data['batch_id']!=packet['batch_id']: fail('任务批次不匹配')
    if not isinstance(data['predictions'],list): fail('结果须为数组')
    items={x['id']:x for x in packet['items']};out={}
    for row in data['predictions']:
        fields(row,('id','decision') if packet['kind']=='screen' else ('id','values'))
        k=row['id']
        if k not in items or k in out: fail('未知或重复题目 ID')
        if packet['kind']=='screen':
            if row['decision'] not in DECISIONS: fail('判断须 include/exclude/uncertain')
            if not items[k]['abstract'].strip() and row['decision']=='exclude': fail('无摘要题目不得自动排除')
        else:
            fields(row['values'],items[k]['fields'])
            for z in row['values'].values():
                fields(z,('value','locator','quote'))
                if z['value'] is None:
                    if z['locator'] is not None or z['quote'] is not None: fail('缺失值必须用 null 定位及引句')
                elif not number(z['value']) or not nonempty(z['locator']) or not nonempty(z['quote']) or len(z['quote'])>1200: fail('数值/证据格式错误')
                # Incorrect evidence is scored, not silently corrected or dropped.
        out[k]=row
    if set(out)!=set(items): fail('结果不完整，明确不确定或 null，不得跳过题目')
    return out

@serialized
def submit(vault, mid, data):
    v,r,packets=load(vault);d,m=registration(v,r,mid)
    if (v/'scoring_started.json').exists(): fail('评分已开始，禁止追加或修改提交')
    bid=token(data.get('batch_id'));p=packets.get(bid)
    if p is None: fail('未知批次')
    validate_predictions(p,data)
    target=d/(bid+'.json');write(target,{'data':data,'sha256':digest(data),'registration_sha256':digest(m)})
    return {'status':'LOCKED','batch_id':bid,'count':len(data['predictions'])}

def interval(k,n):
    if not n:return None
    z=1.959963984540054;p=k/n;den=1+z*z/n;center=(p+z*z/(2*n))/den;half=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/den
    return [max(0,center-half),min(1,center+half)]
def ratio(k,n):return {'numerator':k,'denominator':n,'estimate':k/n if n else None,'wilson95':interval(k,n)}

def screening(p,gold):
    c=Counter(); errors=[]
    for k,row in p.items():
        y=gold[k]['reference']['label'];d=row['decision'];retain=d!='exclude'
        c['tp' if y and retain else 'fn' if y else 'fp' if retain else 'tn']+=1
        c['uncertain']+=d=='uncertain'
        if y and not retain: errors.append(k)
    tp,fn,fp,tn=[c[x] for x in ('tp','fn','fp','tn')];n=len(p)
    return {'counts':{x:c[x] for x in ('tp','fn','fp','tn','uncertain')},'sensitivity':ratio(tp,tp+fn),'specificity':ratio(tn,tn+fp),'precision':ratio(tp,tp+fp),'npv':ratio(tn,tn+fn),'retained':ratio(tp+fp,n),'false_negative_ids':errors}

def extraction(p,gold,items):
    c=Counter(); by_field={};errors=[]
    for k,row in p.items():
        for f,z in row['values'].items():
            b=by_field.setdefault(f,Counter());g=gold[k]['reference'][f];v=z['value'];ref=g['value'];c['fields']+=1;b['fields']+=1
            if ref is None: c['reference_missing']+=1;b['reference_missing']+=1
            else:c['reference_present']+=1;b['reference_present']+=1
            if v is None:
                ok=ref is None;ev=False;loc=False;literal=False
                c['abstain']+=1;b['abstain']+=1
            else:
                ok=ref is not None and abs(v-ref)<=g['abs_tol'];block=items[k]['blocks'].get(z['locator'],'');ev=bool(block and z['quote'] in block);loc=z['locator'] in g['locators'];literal=False
                if ev:
                    from decimal import Decimal
                    from ..v83.candidates import grounded_numbers
                    literal=Decimal(str(v)) in grounded_numbers(block,z['quote'])
                for key,flag in [('quote_valid',ev),('location_correct',loc),('literal_numeric',literal),('reported',True)]:
                    c[key]+=flag;b[key]+=flag
                if ref is None:c['false_fill']+=1;b['false_fill']+=1
            grounded=ok and (v is None or ev and loc and literal)
            for key,flag in [('value_correct',ok),('joint_correct',grounded),('present_correct',ok and ref is not None)]:c[key]+=flag;b[key]+=flag
            if not grounded:errors.append({'id':k,'field':f,'value_correct':ok,'quote_valid':ev,'location_correct':loc,'literal_numeric':literal})
    def summarize(x):
        return {'counts':dict(x),'value_accuracy':ratio(x['value_correct'],x['fields']),'present_value_accuracy':ratio(x['present_correct'],x['reference_present']),'joint_accuracy':ratio(x['joint_correct'],x['fields']),'quote_validity':ratio(x['quote_valid'],x['reported']),'location_accuracy':ratio(x['location_correct'],x['reported']),'literal_numeric_accuracy':ratio(x['literal_numeric'],x['reported']),'false_fill_rate':ratio(x['false_fill'],x['reference_missing'])}
    return {**summarize(c),'by_field':{k:summarize(v) for k,v in by_field.items()},'errors':errors}

@serialized
def score(vault):
    v,r,packets=load(vault);models=[];items={x['id']:x for p in packets.values() for x in p['items']}
    dirs=sorted(d for d in (v/'submissions').iterdir() if d.is_dir())
    if not dirs: fail('无模型登记')
    for d in dirs:
        _,m=registration(v,r,d.name);pred={};hashes={}
        for bid,p in packets.items():
            path=d/(bid+'.json')
            if not path.exists():fail('所有已登记模型须完成全部批次，评分前不可泄漏参考答案')
            z=read(path)
            if z['sha256']!=digest(z['data']) or z['registration_sha256']!=digest(m):fail('提交已修改')
            pred.update(validate_predictions(p,z['data']));hashes[bid]=z['sha256']
        metrics=screening(pred,r['gold']) if r['kind']=='screen' else extraction(pred,r['gold'],items)
        models.append({'registration':m,'submission_sha256':hashes,'metrics':metrics})
    frozen={'reference_sha256':digest(r),'models':[m['registration']['model_id'] for m in models],'submissions':{m['registration']['model_id']:{'registration_sha256':digest(m['registration']),'batches':m['submission_sha256']} for m in models}}
    if not (v/'scoring_started.json').exists():write(v/'scoring_started.json',frozen)
    elif read(v/'scoring_started.json')!=frozen:fail('评分后冻结清单变化或历史评分缺少提交绑定；另建实验')
    comparisons=[]
    for a,b in combinations(models,2):
        ma,mb=a['metrics'],b['metrics'];pair={'model_a':a['registration']['model_id'],'model_b':b['registration']['model_id']}
        if r['kind']=='screen':
            fa,fb=set(ma['false_negative_ids']),set(mb['false_negative_ids']);pair.update(a_only_false_negatives=len(fa-fb),b_only_false_negatives=len(fb-fa),shared_false_negatives=len(fa&fb))
        else:
            fa,fb={(x['id'],x['field']) for x in ma['errors']},{(x['id'],x['field']) for x in mb['errors']};pair.update(a_only_joint_errors=len(fa-fb),b_only_joint_errors=len(fb-fa),shared_joint_errors=len(fa&fb))
        comparisons.append(pair)
    return {'status':'EVALUATION_ONLY_NOT_CLINICAL_VALIDATION','paired_descriptive_comparisons':comparisons,'kind':r['kind'],'metadata':r['metadata'],'reference_sha256':digest(r),'records':len(items),'models':models,'limitations':['参考标签与模型实际独立性需人工确认；公开集可能已被模型见过','最终纳入标签并非题摘人工排除金标准','Wilson区间假设记录独立；同综述/研究聚类可能低估不确定性','数字和定位匹配不等于语义正确；结构化计数不等于全文提取','哈希是本地完整性检查，不是防恶意修改的签名']}
