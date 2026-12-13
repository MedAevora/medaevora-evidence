"""Local reproducible analysis report; manual RoB/GRADE records, not automated judgments."""
import html,math,uuid
from . import meta
from .review import included,uid
from ..core import read,dump,sha,now
from ..access import approve

def appraisal(p,sid,aid,path,reviewer):
    s,_,_,_=included(p,sid);f=s/'analysis'/uid(aid);result=meta.run(p,sid,aid);data=read(path);risk=data['risk_of_bias'];grade=data['grade'];expected={x['study_id'] for x in result['studies']};seen=set()
    if not reviewer.strip() or not isinstance(risk,list):raise ValueError('需人工评价人及逐研究记录')
    for r in risk:
        k=r['study_id']
        if k not in expected or k in seen or any(not isinstance(r.get(x),str) or not r[x].strip() for x in ('tool','version','judgment','rationale','locator')):raise ValueError('偏倚风险记录须逐研究提供工具版本、判断、依据和定位')
        seen.add(k)
    if seen!=expected:raise ValueError('缺少研究的偏倚风险记录')
    if grade.get('certainty') not in ('high','moderate','low','very_low'):raise ValueError('GRADE 等级须由研究者明确')
    for k in ('risk_of_bias','inconsistency','indirectness','imprecision','publication_bias','overall_rationale'):
        if not isinstance(grade.get(k),str) or not grade[k].strip():raise ValueError('GRADE 各域须人工记录依据')
    approve('确认由研究者完成偏倚风险和 GRADE；程序只记录，不验证工具全部信号问题或自动评定等级')
    dst=f/'appraisals'/uuid.uuid4().hex;dst.mkdir(parents=True);dump(dst/'judgments.json',data);z={'id':dst.name,'reviewer':reviewer,'at':now(),'analysis_result_sha256':sha(f/'result.json'),'judgments_sha256':sha(dst/'judgments.json'),'status':'MANUAL_RECORD_NOT_AUTOMATED_VALIDATION'};dump(dst/'audit.json',z);return z

def render(p,sid,aid):
    s,_,_,_=included(p,sid);f=s/'analysis'/uid(aid);r=meta.run(p,sid,aid);plan=r['plan'];ratio=r['metric'] not in ('MD','SMD','RD','SMD_HEDGES');z=1.959963984540054
    esc=lambda x:html.escape(str(x),quote=True)
    transform=math.exp if ratio else lambda x:x
    data=[(x['study_id'],x['estimate'],x['estimate']-z*math.sqrt(x['variance']),x['estimate']+z*math.sqrt(x['variance']),False) for x in r['studies']]
    for name,key in [('Common effect','common_effect'),('Random effects (DL)','random_effect_DL_normal_CI')]:
        x=r[key];m=x['analysis_scale_estimate'];data.append((name,m,m-z*x['se'],m+z*x['se'],True))
    lo=min(0,min(x[2] for x in data));hi=max(0,max(x[3] for x in data));pad=max((hi-lo)*.08,.01);lo-=pad;hi+=pad
    X=lambda x:280+(x-lo)/(hi-lo)*400
    h=70+32*len(data);parts=[f'<svg viewBox="0 0 900 {h}" role="img" aria-label="Forest plot, 95% confidence intervals" xmlns="http://www.w3.org/2000/svg">',f'<line x1="{X(0):.2f}" x2="{X(0):.2f}" y1="18" y2="{h-30}" stroke="#777" stroke-dasharray="4 4"/>']
    for i,(name,m,l,u,pool) in enumerate(data):
        y=30+i*32;parts.append(f'<text x="8" y="{y+4}" font-size="12">{esc(name[:36])}</text><line x1="{X(l):.2f}" x2="{X(u):.2f}" y1="{y}" y2="{y}" stroke="#24475c" stroke-width="2"/>')
        if pool:parts.append(f'<polygon points="{X(l):.2f},{y} {X(m):.2f},{y-7} {X(u):.2f},{y} {X(m):.2f},{y+7}" fill="#24475c"/>')
        else:parts.append(f'<rect x="{X(m)-4:.2f}" y="{y-4}" width="8" height="8" fill="#24475c"/>')
        parts.append(f'<text x="690" y="{y+4}" font-size="12">{transform(m):.4g} [{transform(l):.4g}, {transform(u):.4g}]</text>')
    parts.append(f'<text x="{X(0):.2f}" y="{h-8}" text-anchor="middle" font-size="12">{1 if ratio else 0}</text></svg>')
    rows=''.join(f'<tr><td>{esc(name)}</td><td>{transform(m):.6g}</td><td>{transform(l):.6g}</td><td>{transform(u):.6g}</td></tr>' for name,m,l,u,_ in data)
    warnings=''.join('<li>'+esc(w)+'</li>' for w in r['warnings']);excluded=''.join('<li>'+esc(x['study_id'])+'：'+esc(x['reason'])+'</li>' for x in r['nonestimable']) or '<li>无</li>'
    out=f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Meta 分析复核报告</title><style>body{{font:16px system-ui,sans-serif;max-width:1000px;margin:32px auto;padding:0 20px;color:#183341}}table{{border-collapse:collapse;width:100%}}td,th{{padding:8px;border-bottom:1px solid #ccd5db;text-align:left}}svg{{width:100%;height:auto}}small{{color:#555}}@media print{{body{{margin:0}}}}</style><h1>Meta 分析复核报告</h1><p><strong>{esc(plan['outcome'])}</strong> · {esc(plan['timepoint'])} · {esc(r['metric'])}</p><p>方向：{esc(plan['direction'])}；单位：{esc(plan['unit'])}；研究数：{r['k']}；I²={r['I2_percent']:.2f}%；τ²(DL)={r['tau2_DL']:.6g}；Q={r['Q']:.6g}（df={r['df']}）。</p><h2>森林图（比值指标使用对数横轴）</h2>{''.join(parts)}<table><thead><tr><th>研究/模型</th><th>效应</th><th>95% CI 下限</th><th>95% CI 上限</th></tr></thead><tbody>{rows}</tbody></table><h2>不可估计研究</h2><ul>{excluded}</ul><h2>方法及限制</h2><p>逆方差共同效应模型与 DerSimonian–Laird 随机效应模型；正态近似95%区间。偏倚风险、GRADE、临床异质性及适用性需独立人工核验。</p><ul>{warnings}</ul><small>分析版本：{esc(aid)}；提取审计 SHA-256：{esc(r['extraction_audit_sha256'])}。非发表级最终结论。</small></html>'''
    path=f/'report.html';path.write_text(out,encoding='utf-8');return {'report':str(path.relative_to(p)),'sha256':sha(path),'status':'REVIEW_REQUIRED'}
