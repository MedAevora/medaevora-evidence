"""Explicit human study/report mapping; no inference of distinct cohorts."""
from pathlib import Path
import re,uuid,html
from ..core import dump,sha,now
from ..count_integrity import read_snapshot as read,count
from ..access import approve
from ..v7 import review as R
from ..v85 import prisma


def validate(p,sid,spec):
    s,a,c,inc=R.included(p,sid)
    if set(spec)!={'reviewer_a','reviewer_b','reports'}:raise ValueError('需要两位人工审核者及全部纳入报告映射')
    names=[spec['reviewer_a'],spec['reviewer_b']]
    if any(not isinstance(x,str) or not x.strip() for x in names) or names[0].strip().casefold()==names[1].strip().casefold():raise ValueError('需要独立人工审核')
    rows=spec['reports'];seen=set();studies=set()
    if not isinstance(rows,list):raise ValueError('映射应为列表')
    for r in rows:
        if set(r)!={'record_key','study_ids','basis'}:raise ValueError('映射字段不完整')
        key=r['record_key'];ids=r['study_ids']
        if key not in inc or key in seen or not isinstance(ids,list) or not ids or any(not isinstance(x,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',x) for x in ids) or len(ids)!=len(set(ids)) or not isinstance(r['basis'],str) or not r['basis'].strip():raise ValueError('每份纳入报告须唯一映射，并解释研究身份、重叠或多研究依据')
        seen.add(key);studies.update(ids)
    if seen!=set(inc):raise ValueError('映射遗漏纳入报告')
    snapshot={'screen_audit':sha(s/'audit.json'),'fulltext_consensus':sha(s/'fulltext'/'consensus.json'),'title_consensus':sha(s/'title'/'consensus.json'),'reports':{k:v['file_sha256'] for k,v in inc.items()}}
    return s,snapshot,len(studies)

def template(p,sid,dest):
    _,_,_,inc=R.included(p,sid)
    spec={'reviewer_a':'','reviewer_b':'','reports':[{'record_key':k,'study_ids':[],'basis':''} for k in sorted(inc)]}
    from .deployment import save_new
    save_new(dest,spec);return {'status':'DRAFT_MAPPING','included_reports':len(inc)}

def register(p,sid,path):
    before=sha(path);spec=read(path)
    if sha(path)!=before:raise ValueError('映射文件读取期间变化')
    s,snap,n=validate(p,sid,spec)
    approve('两名研究者已核对每份报告、研究身份和潜在重叠队列；映射仅为人工声明，不代表独立性经软件证明')
    if sha(path)!=before or validate(p,sid,spec)[1]!=snap:raise ValueError('证据已变化')
    d=s/'v86_families'/uuid.uuid4().hex;d.mkdir(parents=True,exist_ok=False)
    dump(d/'mapping.json',spec);dump(d/'audit.json',{'at':now(),'snapshot':snap,'mapping_sha256':sha(d/'mapping.json'),'studies':n});return {'id':d.name,'status':'HUMAN_MAPPING_RECORDED','studies':n}

def export(p,sid,fid,dest):
    s,_,_,_=R.included(p,sid);d=s/'v86_families'/R.uid(fid);a=read(d/'audit.json');spec=read(d/'mapping.json');_,snap,n=validate(p,sid,spec)
    if a['mapping_sha256']!=sha(d/'mapping.json') or a['snapshot']!=snap or count(a['studies'])!=n:raise ValueError('研究映射或原始证据已变化')
    z=prisma.flow(p,sid);z['included_studies']=n;z['hashes']['family_mapping']=sha(d/'mapping.json');z['limitations'][-1]='独立研究数来自双人确认的人工映射；重叠队列及研究身份仍由研究者负责；补充来源未计入。';z['status']='DRAFT_SELECTED_SOURCES_WITH_HUMAN_STUDY_MAPPING' if 'registry_review' in z else 'DRAFT_NATIVE_WITH_HUMAN_STUDY_MAPPING'
    if 'registry_review' in z:z['limitations'][-1]='独立研究数来自人工映射；注册记录不计入，关联与重叠队列仍须人工核验。'
    dest=Path(dest);dest.mkdir(parents=True,exist_ok=False);dump(dest/'flow.json',z);(dest/'flow.html').write_text(prisma.render(z).replace('独立研究数（待确认）','独立研究数（人工映射）'),encoding='utf-8');dump(dest/'manifest.json',{'files':{k:sha(dest/k) for k in ('flow.json','flow.html')}});return z
