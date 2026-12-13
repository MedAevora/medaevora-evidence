"""Versioned independent screening, evidence-bound extraction. Trusted local operators only."""
import re,uuid,csv
from pathlib import Path
from ..core import read,dump,sha,now,text_hash
from ..v5.evidence import load_dedup,verify_review,screening_scope
from ..access import approve
from ..count_integrity import read_snapshot
from .. import fulltext

def uid(x):
    if not re.fullmatch(r'[a-f0-9]{32}',x):raise ValueError('版本 ID 无效')
    return x

def verified_files(folder,a):
    for name,h in a['files'].items():
        if Path(name).name!=name or sha(folder/name)!=h:raise ValueError('审核文件哈希异常')

def create(p,run,review):
    loaded=load_dedup(p,uid(run));f,a,rows,_=loaded;r,b,unique=verify_review(p,run,uid(review),loaded)
    if any('source_id' in src for src in a['sources']) and a['unverified_databases']:raise ValueError('范围计划仍有未核验来源；禁止建立正式筛选')
    if b['source_run']!=run or b['unresolved_pairs']!=0:raise ValueError('先解决已发现的去重冲突')
    by={x['record_key']:x for x in rows};keys=[x['record_key'] for x in unique]
    if len(keys)!=len(set(keys)) or len(keys)!=b['retained'] or any(by.get(x['record_key'])!=x for x in unique):raise ValueError('去重代表记录异常')
    approve('建立独立筛选版本；仅已批准范围，未覆盖来源仍需处理，不代表完整系统评价')
    if any('supplement_plan_sha256' in e for e in a['sources']):
        loaded_now=load_dedup(p,run);r_now,b_now,unique_now=verify_review(p,run,review,loaded_now)
        if loaded_now!=loaded or r_now!=r or b_now!=b or unique_now!=unique:raise ValueError('审批期间补充来源或去重证据变化')
    s=Path(p)/'v7'/'screen'/uuid.uuid4().hex;s.mkdir(parents=True);src=s/'outputs'/'unique_records_provisional.json';dump(src,unique)
    z={'id':s.name,'protocol_sha256':sha(Path(p)/'protocol.json'),'dedup_run':run,'dedup_review':review,'dedup_audit_sha256':sha(r/'audit.json'),'records_sha256':sha(src),'count':len(unique),'unverified_databases':a['unverified_databases'],'scope':screening_scope(a['sources']),'at':now()};dump(s/'audit.json',z);return z

def load(p,sid):
    s=Path(p)/'v7'/'screen'/uid(sid);a=read_snapshot(s/'audit.json');src=s/'outputs'/'unique_records_provisional.json'
    if a['protocol_sha256']!=sha(Path(p)/'protocol.json') or sha(src)!=a['records_sha256']:raise ValueError('协议或筛选快照已变更')
    loaded=load_dedup(p,a['dedup_run']);r,b,unique=verify_review(p,a['dedup_run'],a['dedup_review'],loaded)
    if any('source_id' in e for e in loaded[1]['sources']) and loaded[1]['unverified_databases']:raise ValueError('存在未核验来源或注册追踪审核未完成')
    if sha(r/'audit.json')!=a['dedup_audit_sha256']:raise ValueError('去重版本已变更')
    rows=read_snapshot(src)
    if a.get('id')!=sid or a.get('scope')!=screening_scope(loaded[1]['sources']) or a.get('unverified_databases')!=b['unverified_databases'] or b['unresolved_pairs']!=0 or type(a.get('count')) is not int or len(rows)!=a['count'] or rows!=unique:raise ValueError('筛选记录或范围与正式去重结果不符')
    return s,a,{r['record_key']:r for r in rows}

def stage_path(s,stage):
    if stage not in ('title','fulltext'):raise ValueError('未知筛选阶段')
    return s/stage

def evidence_for(s,k):
    rid=text_hash(k)[:24];r,f=fulltext.get(s,rid)
    if r['record_key']!=k:raise ValueError('全文队列身份不符')
    return _evidence_for_row(r,f)

def _evidence_for_row(r,f):
    out=[]
    for af in sorted(f.glob('*.audit.json')):
        try:a,path,valid=fulltext.audit_file(f,r,af)
        except (ValueError,OSError,TypeError,KeyError):continue
        if valid and a.get('role')=='primary':
            out.append({'audit':af.name,'audit_sha256':sha(af),'file_sha256':sha(path)})
    return out

def reviewer_text(value):
    if not isinstance(value,str) or not value.strip():raise ValueError('需要实际审核人')
    return value.strip().casefold()

def stage_decisions(s,stage,keys,found,adjudicator):
    f=stage_path(s,stage);A=read_snapshot(f/'A.json');B=read_snapshot(f/'B.json')
    if len({reviewer_text(v) for v in (A['reviewer'],B['reviewer'],adjudicator)})!=3:raise ValueError('须第三位独立裁决人')
    scope_hash=text_hash('\n'.join(sorted(keys)))
    if any(v.get('scope_sha256')!=scope_hash for v in (A,B)):raise ValueError('独立审核范围不一致')
    x=validate_decisions(A['decisions'],keys,stage,found);y=validate_decisions(B['decisions'],keys,stage,found)
    conflicts={k for k in keys if x[k]['decision']!=y[k]['decision'] or x[k]['decision']=='uncertain' or (stage=='fulltext' and (x[k]['file_sha256']!=y[k]['file_sha256'] or (x[k]['decision']==y[k]['decision']=='exclude' and x[k]['reason'].strip()!=y[k]['reason'].strip())))}
    return x,y,conflicts

def compose(x,y,conflicts,decisions,keys):
    if any(d['decision']=='uncertain' for d in decisions.values()):raise ValueError('未决冲突不得形成最终共识')
    return [{**(decisions[k] if k in conflicts else x[k]),'review_basis':'adjudicated' if k in conflicts else 'agreement','reviewer_A':x[k],'reviewer_B':y[k]} for k in sorted(keys)]

def consensus(s,stage):
    f=stage_path(s,stage);a=read_snapshot(f/'consensus.json');rows=read_snapshot(f/'decisions.json')
    if a.get('review_revision')!='r1-a33' or a.get('stage')!=stage:raise ValueError('历史筛选共识需建立新版筛选并重新审核')
    if sha(f/'decisions.json')!=a['decisions_sha256'] or sha(f/'adjudication.json')!=a.get('adjudication_sha256'):raise ValueError('筛选共识损坏')
    if set(a['reviews'])!={'A','B'}:raise ValueError('缺少双人独立审核')
    for role,h in a['reviews'].items():
        if sha(f/(role+'.json'))!=h:raise ValueError('独立审核记录损坏')
    src=read_snapshot(s/'outputs'/'unique_records_provisional.json');keys,found=scope(s,stage,{r['record_key']:r for r in src})
    x,y,conflicts=stage_decisions(s,stage,keys,found,a['adjudicator'])
    adj=read_snapshot(f/'adjudication.json')
    if adj.get('adjudicator')!=a['adjudicator']:raise ValueError('裁决人不符')
    ds=validate_decisions(adj['decisions'],conflicts,stage,found)
    expected=compose(x,y,conflicts,ds,keys)
    if rows!=expected:raise ValueError('筛选共识与独立审核及裁决不一致')
    for k,v in {'count':len(rows),'included':sum(d['decision']=='include' for d in rows),'excluded':sum(d['decision']=='exclude' for d in rows),'conflicts':len(conflicts)}.items():
        if type(a.get(k)) is not int or a[k]!=v:raise ValueError('筛选共识计数不符')
    if a.get('not_retrieved')!=sorted(k for k,v in found.items() if not v):raise ValueError('全文获取范围已变化')
    origin=read_snapshot(s/'audit.json')
    if any(a.get(k)!=origin.get(k) for k in ('scope','unverified_databases')):raise ValueError('筛选范围不一致')
    return a,rows

def scope(s,stage,rows):
    if stage=='title':return set(rows),{}
    _,title=consensus(s,'title');wanted={r['record_key'] for r in title if r['decision']=='include'}
    if not wanted:return set(),{}
    if not (s/'fulltext'/'queue.json').exists():raise ValueError('先建立全文队列')
    # One validated queue snapshot per scope scan, not O(n) full reloads.
    qpath=s/'fulltext'/'queue.json';src=s/'outputs'/'unique_records_provisional.json';before=sha(qpath)
    q=fulltext.queue_checked(s);by={r['record_key']:r for r in q['reports']}
    if not wanted<=set(by):raise ValueError('全文队列遗漏待获取报告')
    found={k:_evidence_for_row(by[k],fulltext.report_folder(s,by[k]['report_id'])) for k in sorted(wanted)}
    if sha(qpath)!=before or sha(src)!=q['records_sha256']:raise ValueError('全文范围核验期间队列或题录变化')
    return {k for k,v in found.items() if v},found

def validate_decisions(data,keys,stage,found):
    if not isinstance(data,list):raise ValueError('审核必须为数组')
    by={}
    for d in data:
        k=d['record_key'];decision=d['decision'];reason=d.get('reason','')
        if k not in keys or k in by or decision not in ('include','exclude','uncertain') or not isinstance(reason,str) or not reason.strip():raise ValueError('审核记录无效、重复或缺理由')
        x={'record_key':k,'decision':decision,'reason':reason}
        if stage=='fulltext':
            loc=d.get('locator','');h=d.get('file_sha256','')
            if not isinstance(loc,str) or not loc.strip() or h not in {e['file_sha256'] for e in found[k]}:raise ValueError('全文审核须指向已核验主全文及页码/章节')
            x.update(locator=loc,file_sha256=h)
        by[k]=x
    if set(by)!=keys:raise ValueError('必须覆盖本阶段所有记录，不可静默漏审')
    return by

def submit(p,sid,stage,role,reviewer,path):
    s,a,rows=load(p,sid);f=stage_path(s,stage);keys,found=scope(s,stage,rows)
    if role not in ('A','B') or not isinstance(reviewer,str) or not reviewer.strip():raise ValueError('需要 A/B 独立人工审核人')
    other=f/('B.json' if role=='A' else 'A.json')
    if other.exists() and read(other)['reviewer'].strip().casefold()==reviewer.strip().casefold():raise ValueError('两位审核人必须不同')
    submitted=read_snapshot(path);by=validate_decisions(submitted,keys,stage,found);f.mkdir(exist_ok=True);target=f/(role+'.json')
    if target.exists():raise ValueError('审核已锁定；修订须建立新筛选版本')
    approve(f'{reviewer} 独立完成 {stage} 阶段 {len(by)} 条审核；不查看另一审核人的决定')
    _,_,current_rows=load(p,sid);current_keys,current_found=scope(s,stage,current_rows)
    if current_keys!=keys or current_found!=found or read_snapshot(path)!=submitted:raise ValueError('审批期间筛选范围或决定已变化')
    # exclusive create; no replacement
    import json
    with target.open('x',encoding='utf-8') as stream:json.dump({'reviewer':reviewer,'at':now(),'decisions':list(by.values()),'scope_sha256':text_hash('\n'.join(sorted(keys)))},stream,ensure_ascii=False,indent=2)
    return {'role':role,'count':len(by),'sha256':sha(target)}

def reconcile(p,sid,stage,adjudicator,path):
    s,a,rows=load(p,sid);f=stage_path(s,stage);keys,found=scope(s,stage,rows)
    if (f/'consensus.json').exists():raise ValueError('共识已锁定')
    hashes={r:sha(f/(r+'.json')) for r in ('A','B')}
    x,y,conflicts=stage_decisions(s,stage,keys,found,adjudicator)
    submitted=read_snapshot(path);decisions=validate_decisions(submitted,conflicts,stage,found)
    out=compose(x,y,conflicts,decisions,keys)
    approve(f'{adjudicator} 确认 {len(conflicts)} 个冲突/不确定及共识；未获取全文不计排除')
    from ..session import lease
    with lease(f):
        _,current_a,current_rows=load(p,sid);current_keys,current_found=scope(s,stage,current_rows)
        if (f/'consensus.json').exists() or current_a!=a or keys!=current_keys or found!=current_found or hashes!={r:sha(f/(r+'.json')) for r in ('A','B')} or read_snapshot(path)!=submitted:raise ValueError('审批期间筛选证据变化')
        dump(f/'adjudication.json',{'adjudicator':adjudicator,'decisions':list(decisions.values())})
        dump(f/'decisions.json',out);z={'review_revision':'r1-a33','stage':stage,'adjudicator':adjudicator,'at':now(),'reviews':hashes,'adjudication_sha256':sha(f/'adjudication.json'),'decisions_sha256':sha(f/'decisions.json'),'count':len(out),'included':sum(d['decision']=='include' for d in out),'excluded':sum(d['decision']=='exclude' for d in out),'conflicts':len(conflicts),'not_retrieved':sorted(k for k,v in found.items() if not v),'scope':a['scope'],'unverified_databases':a['unverified_databases']};dump(f/'consensus.json',z)
    return z

def queue(p,sid):
    s,a,rows=load(p,sid);_,title=consensus(s,'title');wanted=[r['record_key'] for r in title if r['decision']=='include']
    if not wanted:return {'reports':0,'note':'无待获取报告'}
    approve('依据题名摘要共识建立独立 V7 全文队列；不自动下载')
    sel=s/'selection.csv'
    with sel.open('w',encoding='utf-8',newline='') as f:
        w=csv.writer(f);w.writerow(['record_key','decision']);w.writerows((k,'retrieve') for k in wanted)
    return {**fulltext.prepare(s,sel),'project_path':str(s),'note':'对这个独立路径使用原 fulltext 命令；不覆盖父项目全文队列。'}

def included(p,sid):
    s,a,rows=load(p,sid);c,d=consensus(s,'fulltext');keys,found=scope(s,'fulltext',rows)
    if {r['record_key'] for r in d}!=keys or sorted(k for k,v in found.items() if not v)!=c['not_retrieved']:raise ValueError('全文获取范围已变化，需新筛选版本')
    for r in d:
        if r['file_sha256'] not in {e['file_sha256'] for e in found[r['record_key']]}:raise ValueError('全文筛选证据失效')
    out={r['record_key']:r for r in d if r['decision']=='include'}
    for k,r in out.items():
        if r['file_sha256'] not in {e['file_sha256'] for e in evidence_for(s,k)}:raise ValueError('纳入全文证据失效')
    return s,a,c,out

def summary(p,sid):
    s,a,rows=load(p,sid);out={'scope':a['scope'],'unverified_databases':a['unverified_databases'],'records_screenable':len(rows),'title':None,'fulltext':None,'status':'PROVISIONAL_NOT_PRISMA_FINAL'}
    for stage in ('title','fulltext'):
        if (s/stage/'consensus.json').exists():out[stage]=consensus(s,stage)[0]
    return out
