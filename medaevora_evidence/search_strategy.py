"""R1-A02: one content-bound strategy gate. Local attestation, not native syntax/recall certification."""
import datetime as dt
import json
import uuid
from pathlib import Path
from .catalog import DB
from .core import dump, now, text_hash
from . import protocol as P

CHECKS=('controlled_terms_verified','free_text_synonyms_reviewed','field_tags_reviewed','boolean_reviewed','limits_justified','question_translation_reviewed')
APPROVAL_FIELDS={'reviewer','approved_at','protocol_sha256','approved_query_sha256','strategy_approval_id','strategy_approval_sha256','revoked_by','revoked_at','revocation_reason'}

def path(p,db):
    if db not in DB: raise ValueError('未知数据库')
    p=P.project(p,create=False); f=p/'strategies'/f'{db}.json'
    if f.is_symlink() or not f.is_file(): raise ValueError('检索策略缺失或路径异常')
    return f

def load(p,db):
    f=path(p,db); raw=f.read_bytes()
    try:
        x=json.loads(raw.decode('utf-8-sig'),object_pairs_hook=P._pairs,parse_constant=P._bad_constant)
        if not isinstance(x,dict): raise ValueError('object required')
        P.canonical(x).encode('utf-8')
    except (ValueError,TypeError,UnicodeError,RecursionError): raise ValueError('检索策略 JSON 无效：重复字段、编码或结构错误') from None
    return x,raw

def validate(x,db,review=False):
    errors=[]
    if x.get('database')!=db:errors.append('database: 与文件目标数据库不一致')
    platform=x.get('platform'); ch=x.get('channel')
    if not P.text(platform) or (platform!=DB[db][0] and (ch=='api' or platform in [v[0] for k,v in DB.items() if k!=db] or not P.text(x.get('platform_basis')))):errors.append('platform: 非默认平台须明确说明来源；禁止跨库标签/API平台错配')
    if ch not in ('api','browser','import') or (ch=='api' and DB[db][2]!='api'):errors.append('channel: 未支持的执行通道')
    if 'api_product' in x and (db!='wos' or ch!='api' or x['api_product'] not in ('wos-starter','wos-expanded')):errors.append('api_product: 仅 WoS API 可显式选择 wos-starter 或 wos-expanded')
    q=x.get('query')
    if not P.text(q) or (isinstance(q,str) and ('\x00' in q or len(q)>200000)):errors.append('query: 非空原生检索式（最多200000字符）')
    if db=='pubmed' and isinstance(q,str) and q.strip():
        from .v5.strategy import check as syntax_check
        hard={'UNBALANCED_DELIMITER','UNBALANCED_DELIMITER_OR_QUOTE','TRAILING_BOOLEAN','ADJACENT_BOOLEAN'}
        # The heuristic checker does not distinguish literal quoted Boolean words for every diagnostic.
        # Only apply bracket/quote balance and trailing operator outside literals; native syntax still requires review.
        issues=hard.intersection(syntax_check(q)['issues'])
        if issues.intersection({'UNBALANCED_DELIMITER','UNBALANCED_DELIMITER_OR_QUOTE','TRAILING_BOOLEAN'}):errors.append('query: PubMed 明显括号/引号不平衡或尾部布尔算符；请复核原生语法')
    if x.get('status') not in ('draft','approved'):errors.append('status: 非法状态')
    if review:
        from .native_scope import CHINESE_DBS,chinese_collection,settings
        if db in CHINESE_DBS:
            try:chinese_collection(db,x.get('collection'));settings(x.get('search_settings'))
            except ValueError as e:errors.append(str(e))
        for k in CHECKS:
            if x.get(k) is not True:errors.append(k+': 必须经人工确认')
        for k in ('press_review_note','known_study_validation_note'):
            if not P.text(x.get(k)):errors.append(k+': 须提供审核说明')
        if not isinstance(x.get('known_study_validation',[]),list):errors.append('known_study_validation: 必须是数组')
    return errors

def pointer(p,db):
    d=Path(p)/'.strategy-control';f=d/f'{db}.json'
    if d.is_symlink() or f.is_symlink():raise ValueError('检索审批凭据路径异常')
    return f

def receipt(x):return text_hash(P.canonical({k:v for k,v in x.items() if k!='strategy_approval_sha256'}))
def marker(p,db,x):return {'state':'APPROVED','database':db,'project_sha256':P.project_digest(p),'id':x['strategy_approval_id'],'receipt':x['strategy_approval_sha256']}

def check(p,db):
    try:x,_=load(p,db)
    except (ValueError,OSError):return {'state':'INVALID_FILE','errors':['策略文件无效或不存在']}
    return _state(p,db,x)

def _state(p,db,x):
    errors=validate(x,db)
    if errors:return {'state':'INVALID','errors':errors}
    if x.get('status')!='approved':return {'state':'DRAFT','errors':validate(x,db,True)}
    if not all(k in x for k in ('strategy_approval_id','strategy_approval_sha256')):return {'state':'LEGACY_REVIEW_REQUIRED','errors':validate(x,db,True)}
    errors=validate(x,db,True)
    if errors:return {'state':'INVALID','errors':errors}
    try:
        _,_,ph=P.require_approved(p)
        t=dt.datetime.fromisoformat(x['approved_at'])
        ok=(t.utcoffset() is not None and P.text(x.get('reviewer')) and uuid.UUID(x['strategy_approval_id']).hex==x['strategy_approval_id'] and x['protocol_sha256']==ph and x['approved_query_sha256']==text_hash(x['query']) and receipt(x)==x['strategy_approval_sha256'] and json.loads(pointer(p,db).read_text(encoding='utf-8'),object_pairs_hook=P._pairs)==marker(p,db,x))
    except (ValueError,OSError,KeyError,TypeError,AttributeError,OverflowError):ok=False
    if ok:
        from .r2.scopes import guard_strategy
        try:guard_strategy(p,db,x)
        except (OSError,ValueError,KeyError,TypeError):ok=False
    return {'state':'APPROVED' if ok else 'STALE_APPROVAL','errors':[]}

def require(p,db,ch):
    x,raw=load(p,db); c=_state(p,db,x)
    # Re-read bytes to detect ordinary concurrent edits between the checks.
    if c['state']!='APPROVED' or path(p,db).read_bytes()!=raw:raise ValueError('检索策略未通过当前审批（'+c['state']+'）；'+ '; '.join(c['errors']))
    if x['channel']!=ch:raise ValueError('执行通道与已审定检索式不匹配')
    from .r2.scopes import guard_strategy
    guard_strategy(p,db,x)
    return x

def approve(p,db,reviewer):
    if not P.text(reviewer):raise ValueError('请填写实际审核人')
    p=P.project(p,create=False)
    with P.edit_lock(p):
        x,raw=load(p,db);_,_,ph=P.require_approved(p); errors=validate(x,db,True)
        if errors:raise ValueError('; '.join(errors))
        from .r2.scopes import guard_strategy
        guard_strategy(p,db,x)
        if check(p,db)['state']=='APPROVED':
            if x['reviewer']==reviewer.strip():return x
            raise ValueError('更换审核人须先撤销审批')
        x={k:v for k,v in x.items() if k not in APPROVAL_FIELDS};x.update(status='approved',reviewer=reviewer.strip(),approved_at=now(),protocol_sha256=ph,approved_query_sha256=text_hash(x['query']),strategy_approval_id=uuid.uuid4().hex)
        x['strategy_approval_sha256']=receipt(x)
        if path(p,db).read_bytes()!=raw or P.require_approved(p)[2]!=ph:raise ValueError('审批期间策略或协议发生变化')
        dump(pointer(p,db),marker(p,db,x));dump(path(p,db),x)
        return require(p,db,x['channel'])

def revoke(p,db,reviewer,reason):
    if not P.text(reviewer) or not P.text(reason):raise ValueError('须填写实际审核人及撤销理由')
    p=P.project(p,create=False)
    with P.edit_lock(p):
        x,raw=load(p,db); x=reset(x);x.update(revoked_by=reviewer.strip(),revoked_at=now(),revocation_reason=reason.strip())
        if path(p,db).read_bytes()!=raw:raise ValueError('撤销时策略发生变化')
        dump(pointer(p,db),{'state':'REVOKED','database':db,'project_sha256':P.project_digest(p),'at':x['revoked_at']});dump(path(p,db),x)
        return check(p,db)

def reset(x):return {**{k:v for k,v in x.items() if k not in APPROVAL_FIELDS},'status':'draft'}

def matches(p,db,a,folder):
    s=require(p,db,a['channel'])
    if a.get('database')!=db or a.get('query')!=s['query'] or a.get('query_sha256')!=text_hash(s['query']) or a.get('platform')!=s['platform'] or a.get('protocol_sha256')!=s['protocol_sha256'] or a.get('strategy_approval_sha256')!=s['strategy_approval_sha256']:
        raise ValueError('检索快照与当前审批版本不一致')
    if db=='wos' and a.get('channel')=='api' and (s.get('api_product') is not None or a.get('api_product')=='wos-expanded') and a.get('api_product')!=s.get('api_product','wos-starter'):
        raise ValueError('WoS API 产品与审批策略不一致')
    f=Path(folder)/'strategy.json'
    if f.is_symlink() or json.loads(f.read_text(encoding='utf-8'),object_pairs_hook=P._pairs)!=s:raise ValueError('检索策略快照不一致')
    return s
