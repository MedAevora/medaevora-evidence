"""R1-A01: typed research protocol, local content-bound approval and explicit migration.
A receipt is a local integrity check, not a signature or an authorization from a database.
"""
import datetime as dt
import hashlib
import json
import os
import uuid
from contextlib import contextmanager
from pathlib import Path
from .core import dump, now, text_hash, project
from .session import lease, ProfileBusy

FRAMEWORKS = ('PICOS', 'PECO', 'PIRD', 'SPIDER', 'other')
APPROVAL_FIELDS = {'approved','approved_by','approved_at','approval_id',
                   'approval_project_sha256','approval_sha256','revoked_by','revoked_at','revocation_reason'}
PLACEHOLDERS = {'tbd','todo','n/a','na','none','null','待填写','待定','待补充','不详','未定'}
DEFAULT_LANGUAGE = 'no restriction'
DEFAULT_DATE = 'inception to search date'


def template(framework='PICOS'):
    if framework not in FRAMEWORKS:
        raise ValueError('请选择支持的研究框架')
    return {'question':'','framework':framework,'population':'','intervention_or_exposure':'',
            'comparator':'','comparison_mode':'comparative','comparison_reason':'',
            'index_test':'','reference_test':'','target_condition':'','sample':'',
            'phenomenon_of_interest':'','evaluation':'','research_type':[],
            'framework_name':'','framework_reason':'','outcomes':[],'study_designs':[],
            'inclusion_criteria':[],'exclusion_criteria':[],'exclusion_reason':'',
            'language_policy':DEFAULT_LANGUAGE,'language_reason':'','date_policy':DEFAULT_DATE,
            'date_reason':'','concepts':[],'known_studies':[],'approved':False}


def text(v):
    return isinstance(v,str) and bool(v.strip()) and v.strip().casefold() not in PLACEHOLDERS


def strings(v, required=True):
    return isinstance(v,list) and (not required or bool(v)) and all(text(x) for x in v)


def canonical(v):
    return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)


def _pairs(pairs):
    out={}
    for k,v in pairs:
        if k in out:
            raise ValueError('协议 JSON 含重复字段；请修复，不自动选择其中一个值')
        out[k]=v
    return out


def _bad_constant(_):
    raise ValueError('协议 JSON 含非有限数值')


def load(p):
    p=project(p,create=False)
    f=p/'protocol.json'
    if f.is_symlink() or not f.is_file():
        raise ValueError('研究协议不存在或不是本项目普通文件；请先正确初始化')
    raw=f.read_bytes()
    try:
        x=json.loads(raw.decode('utf-8-sig'),object_pairs_hook=_pairs,parse_constant=_bad_constant)
        if not isinstance(x,dict):
            raise ValueError('研究协议必须是 JSON 对象')
        # Reject overflowing JSON float tokens as well as explicit NaN/Infinity.
        canonical(x).encode('utf-8')
    except (UnicodeError,ValueError,TypeError,RecursionError):
        raise ValueError('研究协议 JSON 无效（编码、重复字段、对象结构或数值）；保留原文件并修复') from None
    return x,raw


def validate(x):
    """Structural/methodological prompts; no automated clinical eligibility judgment."""
    if not isinstance(x,dict):
        return ['protocol: 必须为 JSON 对象'],[]
    errors=[]; warnings=[]
    def error(k,msg): errors.append(f'{k}: {msg}')
    def required(k):
        if not text(x.get(k)): error(k,'请填写明确的非空文本')
    def array(k,needed=True):
        if not strings(x.get(k,[]),needed): error(k,'请使用'+('非空' if needed else '')+'文本数组，每个条目不得空白')
    framework=x.get('framework')
    if framework not in FRAMEWORKS: error('framework','请选择 PICOS、PECO、PIRD、SPIDER 或 other')
    if 'approved' in x and type(x['approved']) is not bool: error('approved','必须为 JSON 布尔值')
    required('question');array('study_designs');array('inclusion_criteria')
    array('exclusion_criteria',False)
    if x.get('exclusion_criteria')==[] or 'exclusion_criteria' not in x: required('exclusion_reason')
    # Framework-specific fields are not interchangeable. Irrelevant optional fields need not be filled.
    if framework in ('PICOS','PECO'):
        required('population');required('intervention_or_exposure');array('outcomes')
        mode=x.get('comparison_mode','comparative')
        if mode=='comparative': required('comparator')
        elif framework=='PICOS' and mode=='single_arm':
            required('comparison_reason')
            if x.get('comparator') not in ('',None): error('comparator','单臂模式不得同时填写比较组；请明确设计')
        else: error('comparison_mode','比较研究须有比较组；PICOS 单臂研究须明确理由')
    elif framework=='PIRD':
        for k in ('population','index_test','reference_test','target_condition'): required(k)
    elif framework=='SPIDER':
        for k in ('sample','phenomenon_of_interest','evaluation'): required(k)
        array('research_type')
    elif framework=='other':
        for k in ('framework_name','framework_reason','population'): required(k)
    # Even optional fields cannot contain a wrong data type.
    for k in ('question','population','intervention_or_exposure','comparator','comparison_mode','comparison_reason',
              'index_test','reference_test','target_condition','sample','phenomenon_of_interest','evaluation',
              'framework_name','framework_reason','exclusion_reason','language_policy','language_reason','date_policy','date_reason'):
        if k in x and not isinstance(x[k],str): error(k,'字段类型必须为文本')
    for k in ('outcomes','research_type'):
        if k in x and not strings(x[k],False): error(k,'字段类型必须为文本数组')
    for k,default,reason in [('language_policy',DEFAULT_LANGUAGE,'language_reason'),('date_policy',DEFAULT_DATE,'date_reason')]:
        required(k)
        if text(x.get(k)) and x[k].strip().casefold()!=default: required(reason)
    inc=x.get('inclusion_criteria');exc=x.get('exclusion_criteria')
    if strings(inc) and strings(exc,False) and ({v.strip().casefold() for v in inc}&{v.strip().casefold() for v in exc}):
        error('inclusion_criteria/exclusion_criteria','相同条目同时出现在纳入及排除标准；请消除冲突')
    concepts=x.get('concepts'); names=[]
    if not isinstance(concepts,list) or not concepts: error('concepts','请填写非空检索概念数组；不是所有框架字段都要纳入 AND')
    else:
        for i,c in enumerate(concepts):
            key=f'concepts[{i}]'
            if text(c): names.append(c.strip().casefold())
            elif isinstance(c,dict) and text(c.get('name')):
                names.append(c['name'].strip().casefold())
                for lang in ('en','zh'):
                    if lang in c and not strings(c[lang]): error(key+'.'+lang,'同义词须为非空文本数组')
                if 'role' in c:
                    if not text(c['role']): error(key+'.role','概念角色须为文本')
                    elif c['role'].strip().casefold() in ('comparator','outcome','reference_test','study_design','比较组','结局','参考标准','研究设计'):
                        warnings.append(key+': 该概念可能降低召回率；是否进入检索式由 PRESS 审核决定')
            else: error(key,'须为明确概念名或含 name 的概念对象')
        if len(names)!=len(set(names)): error('concepts','概念组名称重复')
    seeds=x.get('known_studies',[])
    if not isinstance(seeds,list): error('known_studies','须为数组（可为空）')
    else:
        for i,s in enumerate(seeds):
            if not (text(s) or isinstance(s,dict) and any(text(s.get(k)) for k in ('title','doi','pmid','citation'))): error(f'known_studies[{i}]','须为文献线索文本或至少有一个标识的对象')
    if framework in ('PICOS','PECO','PIRD','SPIDER'):
        warnings.append('检索概念与纳排标准分离；比较组、结局、参考标准、设计过滤器不得仅因框架要求就自动 AND。')
    if not seeds: warnings.append('尚无种子文献；可在策略审计阶段补充，并记录不适用理由。')
    return list(dict.fromkeys(errors)),warnings


def project_digest(p):
    # Path-bound to prevent accidental reuse of approvals in copied projects.
    return text_hash(os.path.normcase(str(Path(p).resolve())))


def receipt(x):
    return text_hash(canonical({k:v for k,v in x.items() if k!='approval_sha256'}))


def pointer_path(p):
    d=Path(p)/'.protocol-control'; f=d/'approval.json'
    if d.is_symlink() or f.is_symlink(): raise ValueError('协议审批凭据路径异常')
    return f


def approval_pointer(p,x):
    return {'state':'APPROVED','id':x['approval_id'],'receipt_sha256':x['approval_sha256'],'project_sha256':project_digest(p)}


def approval_state(p,x):
    errors,warnings=validate(x)
    if errors: return 'INVALID',errors,warnings
    if x.get('approved') is not True: return 'DRAFT',[],warnings
    if not all(k in x for k in ('approval_id','approval_project_sha256','approval_sha256')):
        return 'LEGACY_REVIEW_REQUIRED',[],warnings
    try:
        timestamp=dt.datetime.fromisoformat(x['approved_at'])
        valid=timestamp.tzinfo is not None and timestamp.utcoffset() is not None and text(x.get('approved_by')) and uuid.UUID(x['approval_id']).hex==x['approval_id']
        valid=valid and x['approval_project_sha256']==project_digest(p) and x['approval_sha256']==receipt(x)
        if valid:
            f=pointer_path(p)
            valid=f.is_file() and json.loads(f.read_text(encoding='utf-8'),object_pairs_hook=_pairs)==approval_pointer(p,x)
    except (OSError,ValueError,KeyError,TypeError,AttributeError,OverflowError): valid=False
    return ('APPROVED' if valid else 'STALE_APPROVAL'),[],warnings


def check(p):
    try: x,_=load(p)
    except (OSError,ValueError):
        return {'state':'INVALID_FILE','framework':None,'errors':['研究协议文件不可读取、项目路径异常或 JSON 不合法'], 'warnings':[], 'next_step':'保留原文件；核对项目路径、JSON 编码/重复字段，修复后重新检查'}
    state,errors,warnings=approval_state(p,x)
    return {'state':state,'framework':x.get('framework') if x.get('framework') in FRAMEWORKS else None,
            'errors':errors,'warnings':warnings,'next_step': '可继续独立检索策略审批' if state=='APPROVED' else '修复所列字段并由本人重新确认研究协议；保留历史科研结果'}


def require_approved(p):
    x,raw=load(p);state,errors,_=approval_state(p,x)
    if state!='APPROVED':
        raise ValueError('研究协议未通过当前审批（'+state+'）；先运行 protocol-check，再由本人确认。'+(' '+ '; '.join(errors) if errors else ''))
    return x,raw,hashlib.sha256(raw).hexdigest()


@contextmanager
def edit_lock(p):
    # Cooperating CLI operations only; external editors are not locked.
    d=Path(p)/'.protocol-control'
    if d.is_symlink(): raise ValueError('协议控制目录异常')
    d.mkdir(exist_ok=True,mode=0o700)
    if (d/'.metasearch-session.lock').is_symlink(): raise ValueError('协议锁文件异常')
    try:
        with lease(d): yield
    except ProfileBusy:
        raise ValueError('另一个协议初始化/审批操作正在执行，请结束后重试') from None


def approve(p,reviewer):
    if not text(reviewer): raise ValueError('请填写实际人工审核人姓名')
    p=project(p,create=False)
    with edit_lock(p):
        x,raw=load(p);errors,_=validate(x)
        if errors: raise ValueError('研究协议未完成：'+'; '.join(errors))
        # Repeating a valid approval is a no-op; changing approver requires explicit revocation.
        if approval_state(p,x)[0]=='APPROVED':
            if x['approved_by']==reviewer.strip(): return check(p)
            raise ValueError('协议已有有效审批；更换审核人须先明确撤销原审批')
        x={k:v for k,v in x.items() if k not in APPROVAL_FIELDS}
        x.update(approved=True,approved_by=reviewer.strip(),approved_at=now(),approval_id=uuid.uuid4().hex,approval_project_sha256=project_digest(p))
        x['approval_sha256']=receipt(x)
        if (Path(p)/'protocol.json').read_bytes()!=raw: raise ValueError('审批期间研究协议发生变化；请重新核对')
        # Change the pointer first: interruption cannot revive an obsolete approval.
        dump(pointer_path(p),approval_pointer(p,x))
        dump(Path(p)/'protocol.json',x)
        result=check(p)
        if result['state']!='APPROVED': raise ValueError('审批尚未成功核验；请检查协议及本地凭据')
        return result


def revoke(p,reviewer,reason):
    if not text(reviewer) or not text(reason): raise ValueError('请填写实际操作者与撤销理由')
    p=project(p,create=False)
    with edit_lock(p):
        x,raw=load(p);x={k:v for k,v in x.items() if k not in APPROVAL_FIELDS}
        x.update(approved=False,revoked_by=reviewer.strip(),revoked_at=now(),revocation_reason=reason.strip())
        if (Path(p)/'protocol.json').read_bytes()!=raw: raise ValueError('撤销期间研究协议发生变化，请重新核对')
        dump(pointer_path(p),{'state':'REVOKED','project_sha256':project_digest(p),'at':x['revoked_at']})
        dump(Path(p)/'protocol.json',x)
        return check(p)


def reset_approval(x):
    return {**{k:v for k,v in x.items() if k not in APPROVAL_FIELDS},'approved':False}
