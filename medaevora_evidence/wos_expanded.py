"""Opt-in approved WoS Expanded native API adapter with separate QueryID UID inventory.
Local response replay is not provider authentication or independent acceptance.
"""
import json
import os
import re
from . import core, search_rc8 as V, search_rc9 as N
from .native_scope import wos_uid

PRODUCT = 'wos-expanded'
BASIS = 'WOS Expanded QueryID recordids inventory + FR identity'
MAX_RECORDS = 5000
PAGE_SIZE = 10
ID_PAGE_SIZE = 100


def product(strategy):
    value = strategy.get('api_product', 'wos-starter')
    if value not in ('wos-starter', PRODUCT):
        raise ValueError('未知 WoS API 产品')
    return value


def full_page(payload, start, size, total=None, query_id=None):
    # Use the previously tested FR parser; payload was parsed from strict raw JSON by HTTP.
    n, parsed, qid = N.expanded_page(json.dumps(payload, ensure_ascii=False, allow_nan=False).encode(), start, size, total, query_id)
    data = payload['Data'] if start == 1 else payload
    if not parsed:
        return n, [], qid
    records = data['Records']['records']['REC']
    rows = []
    for r, x in zip(records, parsed):
        summary = V.obj(r['static_data']['summary'])
        pub = V.obj(summary.get('pub_info', {}))
        names = V.obj(summary.get('names', {})).get('name', [])
        authors = []
        for name in V.items(names):
            if name.get('role') == 'author':
                authors.append(V.clean_text(name.get('display_name') or name.get('full_name')))
        titles = V.items(V.obj(summary['titles'])['title'])
        journal = V.unique_text(t.get('content') for t in titles if t.get('type') == 'source')
        pages = V.obj(pub.get('page', {}))
        page = pages.get('content') or pages.get('begin') or ''
        if not pages.get('content') and pages.get('end') and page:
            page = str(page) + '-' + str(pages['end'])
        types = V.obj(summary.get('doctypes', {})).get('doctype', [])
        if isinstance(types, str): types = [types]
        if not isinstance(types, list) or not all(isinstance(t, str) for t in types):
            raise ValueError('异常文献类型')
        rows.append(core.record('wos', **x, authors='; '.join(a for a in authors if a), journal=journal,
                                year=pub.get('pubyear'), volume=pub.get('vol'), issue=pub.get('issue'), pages=page, type='; '.join(types)))
    return n, rows, qid


def inventory_page(payload, expected_size):
    if not isinstance(payload, list) or len(payload) != expected_size:
        raise ValueError('Expanded 独立 UID 分页长度不符')
    ids = [wos_uid(x) for x in payload]
    if len(set(ids)) != len(ids):
        raise ValueError('Expanded 独立 UID 页内重复')
    return ids


def collect(h, s, a, rows, *, _replay=False):
    from .api import AccessError, StopSearch
    query = s['query']
    if product(s) != PRODUCT or not isinstance(query, str) or not query.strip() or len(query) > 2000 or any(ord(c)<32 and c not in '\r\n\t' for c in query):
        raise StopSearch('Expanded 仅支持已审批的原生 GET 查询（最多 2000 字符）；不截断')
    key = os.getenv('WOS_EXPANDED_API_KEY') if not _replay else None
    if not _replay and not key:
        raise AccessError('缺少 WOS_EXPANDED_API_KEY；不会自动回退 Starter')
    headers = {} if _replay else {'X-ApiKey': key, 'Accept': 'application/json'}
    a.update(api_product=PRODUCT, collection='WOS', abstract_coverage='expanded_fr_text_presence_not_fullness', pages=[], inventory_pages=[])
    def fetch(url, params):
        return h.get(url, params, headers)
    p = fetch(V.WOS, {'databaseId':'WOS','usrQuery':query,'firstRecord':1,'count':PAGE_SIZE,'optionView':'FR'})
    total, batch, qid = full_page(p, 1, PAGE_SIZE)
    a.update(hits=total, query_id=qid)
    if total > MAX_RECORDS:
        raise StopSearch('Expanded 超过5000条受限上限；须重新审批分层检索，不截断')
    # Independent server UID response, never derived from FR rows. Zero is based on the search count and empty FR response.
    expected=[]; seen=set()
    for start in range(1,total+1,ID_PAGE_SIZE):
        size=min(ID_PAGE_SIZE,total-start+1)
        ids=inventory_page(fetch(V.WOS+'/recordids/'+qid, {'firstRecord':start,'count':size}),size)
        if seen.intersection(ids): raise StopSearch('Expanded 独立 UID 跨页重复')
        seen.update(ids);expected.extend(ids)
        a['inventory_pages'].append({'first_record':start,'count':size})
    if len(expected)!=total:raise StopSearch('Expanded UID 清单与命中数不符')
    inventory={'query_id':qid,'count':total,'ids':expected}
    if _replay:
        if core.read(h.folder/'wos_expanded_uid_inventory.json')!=inventory:raise ValueError('Expanded UID 派生清单不符')
    else:core.dump(h.folder/'wos_expanded_uid_inventory.json',inventory)
    received=set()
    def append(start,size,part):
        ids={r['id'] for r in part}
        if len(ids)!=len(part) or received.intersection(ids) or not ids<=seen:raise StopSearch('Expanded FR UID 不在独立清单内或重复')
        received.update(ids); rows.extend(part)
        a['pages'].append({'first_record':start,'count':len(part),'requested_count':size,'identity_verified':True})
        if not _replay:core.dump(h.folder/'checkpoint.json',rows)
    append(1,PAGE_SIZE,batch)
    for start in range(PAGE_SIZE+1,total+1,PAGE_SIZE):
        size=min(PAGE_SIZE,total-start+1)
        p=fetch(V.WOS+'/query/'+qid,{'firstRecord':start,'count':size,'optionView':'FR'})
        _,part,_=full_page(p,start,size,total,qid);append(start,size,part)
    if received!=seen or len(rows)!=total:raise StopSearch('Expanded FR 与独立 UID 清单集合不符')
    a['coverage_basis']=BASIS
    return True
