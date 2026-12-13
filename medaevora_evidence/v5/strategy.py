"""Draft validation and controlled PubMed sensitivity probes, not automatic approval."""
import re, uuid
from pathlib import Path
from ..core import read,dump,sha,now
from ..access import approve
from ..count_integrity import count as checked_count, read_snapshot, pubmed_has_errors, pubmed_blocking_warning
from .sources import get_json,NCBI,MESH,authorized_protocol,folder,finish

def check(query):
    if not isinstance(query,str) or not query.strip():raise ValueError('缺少查询')
    stack=[];quoted=False;issues=[]
    for c in query:
        if c=='"':quoted=not quoted
        if quoted:continue
        if c in '([':stack.append(c)
        elif c in ')]':
            if not stack or stack.pop()!=({')':'(',']':'['}[c]):issues.append('UNBALANCED_DELIMITER');break
    if stack or quoted:issues.append('UNBALANCED_DELIMITER_OR_QUOTE')
    if re.search(r'\bNOT\b',query):issues.append('NOT_REQUIRES_JUSTIFICATION')
    if re.search(r'\b(?:AND|OR|NOT)\s*$',query):issues.append('TRAILING_BOOLEAN')
    if re.search(r'\b(?:AND|OR)\s+(?:AND|OR)\b',query):issues.append('ADJACENT_BOOLEAN')
    if re.search(r'\b(?:and|or|not)\b',query):issues.append('CHECK_LOWERCASE_BOOLEAN_OR_LITERAL')
    return {'issues':sorted(set(issues)),'status':'MANUAL_REVIEW_REQUIRED','note':'仅静态启发式，不是十库原生语法解析或 PRESS 通过。'}

def mesh(st,p,terms):
    authorized_protocol(p)
    if not isinstance(terms,list) or not 1<=len(terms)<=30 or any(not isinstance(x,str) or not x.strip() or len(x)>200 for x in terms):raise ValueError('提供 1–30 个候选主题词')
    approve('向 NLM MeSH 公共 lookup 查询候选词：'+', '.join(terms));f,a=folder(p,'mesh',terms);rows=[]
    try:
        for i,term in enumerate(terms):
            x=get_json(st,'mesh',MESH,{'label':term,'match':'exact','limit':10});dump(f/f'term-{i:03}.json',x)
            if not isinstance(x,list):raise ValueError('MeSH 响应格式异常')
            hits=[r for r in x if isinstance(r,dict) and str(r.get('label','')).casefold()==term.casefold() and re.fullmatch(r'https?://id\.nlm\.nih\.gov/mesh/D\d+',str(r.get('resource','')))]
            rows.append({'term':term,'matches':hits,'status':'EXACT_DESCRIPTOR_CANDIDATE' if hits else 'NOT_EXACT_MATCH'})
        return finish(f,a,rows,'REVIEW_REQUIRED','还需核实词义、树号、词表年份及爆炸检索；未批准检索式')
    except Exception as e:return finish(f,a,rows,'BLOCKED' if isinstance(e,PermissionError) else 'PARTIAL',type(e).__name__)

def sensitivity(st,p,plan):
    authorized_protocol(p);x=read_snapshot(plan);queries=x['variants'];seeds=x.get('seed_pmids',[])
    if not isinstance(queries,list) or not 1<=len(queries)<=10 or any(not isinstance(v,dict) or not isinstance(v.get('label'),str) or not v['label'].strip() or not isinstance(v.get('query'),str) or not v['query'].strip() for v in queries):raise ValueError('最多 10 个明确查询变体')
    if not isinstance(seeds,list) or len(seeds)>20 or any(not isinstance(s,str) or not re.fullmatch(r'[1-9][0-9]{0,11}',s) for s in seeds):raise ValueError('种子 PMID 无效')
    if len(set(v['label'] for v in queries))!=len(queries):raise ValueError('变体名称重复')
    if len(set(map(str,seeds)))!=len(seeds):raise ValueError('种子重复')
    approve('PubMed 试检，发送以下变体及已知 PMID，最多 '+str(len(queries)*2)+' 次请求；非正式检索：'+str(queries))
    f,a=folder(p,'pubmed',x);rows=[]
    try:
        for i,v in enumerate(queries):
            if sha(Path(p)/'protocol.json')!=a['protocol_sha256']:raise ValueError('方案变更')
            q=v['query'];params={'db':'pubmed','term':q,'retmode':'json','retmax':0,'tool':'metasearch_studio'}
            data=get_json(st,'pubmed',NCBI,params);dump(f/f'variant-{i:02}.json',data);r=data['esearchresult'];count=checked_count(r['count'],wire=True)
            if any(pubmed_has_errors(o) or pubmed_blocking_warning(o) for o in (data,r)):raise ValueError('查询错误或阻断警告')
            found=[];seed_status='NOT_REQUESTED'
            if seeds:
                q2=f'({q}) AND ('+' OR '.join(str(s)+'[uid]' for s in seeds)+')'
                d=get_json(st,'pubmed',NCBI,{**params,'term':q2,'retmax':len(seeds)});dump(f/f'seeds-{i:02}.json',d);sr=d['esearchresult'];found=sr['idlist'];
                if any(pubmed_has_errors(o) or pubmed_blocking_warning(o) for o in (d,sr)) or not isinstance(found,list) or any(not isinstance(i,str) for i in found) or checked_count(sr['count'],wire=True)!=len(found) or len(found)>count or len(set(found))!=len(found) or not set(found)<=set(seeds):raise ValueError('种子核验异常')
                seed_status='MATCHED_SEED_QUERY'
            rows.append({'label':v['label'],'query':q,'count':count,'query_translation':r.get('querytranslation'),'warnings':r.get('warninglist'),'seed_found':found,'seed_missing':sorted(set(map(str,seeds))-set(found)),'seed_status':seed_status,'static_check':check(q)})
        return finish(f,a,rows,'REVIEW_REQUIRED','不同变体命中数/种子覆盖不是总体召回率；人工核实未收录种子及语义，不自动改写正式策略')
    except Exception as e:return finish(f,a,rows,'BLOCKED' if isinstance(e,PermissionError) else 'PARTIAL',type(e).__name__)
