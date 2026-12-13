"""Explicit, public metadata discovery; never clone, install or execute a repository."""
import re, datetime as dt
import requests
from ..core import now
from ..access import approve
TOPICS={'systematic-review':'systematic review literature search','medical-skills':'medical literature search skill','chinese-databases':'CNKI Wanfang search','browser-tools':'browser automation scholarly search'}
def discover(topic):
    if topic not in TOPICS:raise ValueError('未知主题')
    approve('只向 GitHub 公共接口发送预设技术主题，不发送科研课题、凭据或文献数据。仅查找候选项目，不安装。')
    with requests.Session() as s:
        s.trust_env=False
        r=s.get('https://api.github.com/search/repositories',params={'q':TOPICS[topic]+' in:name,description,readme','sort':'updated','order':'desc','per_page':20},headers={'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28'},timeout=(5,15),allow_redirects=False)
        if r.status_code!=200:return {'status':'NOT_AVAILABLE','http':r.status_code,'items':[],'note':'不自动重试或绕过限制'}
        x=r.json()
    if not isinstance(x,dict) or not isinstance(x.get('items'),list):return {'status':'UNEXPECTED_PAYLOAD','items':[]}
    rows=[]
    for i in x['items'][:20]:
        if not isinstance(i,dict):continue
        name=i.get('full_name','')
        if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}',name) or any(n in ('.','..') for n in name.split('/')) or i.get('private') is not False:continue
        lic=i.get('license'); licence=lic.get('spdx_id') if isinstance(lic,dict) else None
        if not isinstance(licence,str) or not re.fullmatch(r'[A-Za-z0-9.+-]{1,80}',licence):licence='UNKNOWN'
        stars=i.get('stargazers_count');stars=stars if type(stars) is int and 0<=stars<=10**9 else None
        archived=i.get('archived');archived=archived if type(archived) is bool else None
        pushed=i.get('pushed_at')
        if not isinstance(pushed,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z',pushed):pushed=None
        else:
            try:dt.datetime.fromisoformat(pushed)
            except ValueError:pushed=None
        rows.append({'repository':name,'url':'https://github.com/'+name,'license_metadata':licence,'stars':stars,'archived':archived,'pushed_at':pushed,'status':'REVIEW_REQUIRED'})
    total=x.get('total_count');truncated=x.get('incomplete_results') is not False or type(total) is not int or total>20
    return {'status':'DISCOVERY_ONLY','topic':topic,'at':now(),'items':rows,'truncated':truncated,'note':'公开元数据不是安全/许可/生产可用性证据；需人工源码审查和独立测试。'}
