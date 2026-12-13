"""Reproducible REML/HK forest report, recomputed from audited source; not a final clinical conclusion."""
import math, html, csv
from pathlib import Path
from statistics import NormalDist
from ..v7 import meta, advanced
from ..v7.numeric_guard import ratio_exp,finite_tree
from ..core import dump,sha


def build(base):
    ratio=base['metric'] not in ('MD','SMD','RD','SMD_HEDGES'); result=advanced.compare(base);z=NormalDist().inv_cdf(.975);tr=ratio_exp if ratio else lambda x:x
    rows=[]
    for x,w in zip(base['studies'],result['weights_percent']):
        m=x['estimate'];h=z*math.sqrt(x['variance']);rows.append({'label':x['study_id'],'estimate':tr(m),'lower':tr(m-h),'upper':tr(m+h),'weight':w,'kind':'study'})
    for key,label in [('ci95_HK','REML + HK 95% CI'),('ci95_modified_HK','REML + modified HK 95% CI'),('prediction95_HK_t_k_minus_1','Approx. 95% prediction interval')]:
        ci=result[key]
        if ci is not None:rows.append({'label':label,'estimate':result['estimate'],'lower':ci[0],'upper':ci[1],'weight':None,'kind':'prediction' if key.startswith('prediction') else 'pooled'})
    finite_tree(rows)
    return result,rows,ratio

def svg(rows,ratio,metric):
    if not rows:raise ValueError('森林图没有可显示的数据')
    finite_tree(rows)
    for r in rows:
        l,m,u=(r[k] for k in ('lower','estimate','upper'))
        if any(type(v) not in (int,float) for v in (l,m,u)) or not l<=m<=u or (ratio and l<=0):raise ValueError('森林图区间非法')
        if r['kind']=='study' and (type(r['weight']) not in (int,float) or not 0<=r['weight']<=100+1e-8):raise ValueError('森林图权重非法')
    esc=lambda s:html.escape(str(s),quote=True);f=math.log if ratio else lambda x:x
    low=min([0]+[f(r['lower']) for r in rows]);high=max([0]+[f(r['upper']) for r in rows]);pad=max((high-low)*.08,.01);low-=pad;high+=pad
    if ratio:
        import sys
        low=max(low,math.log(math.ulp(0.0)));high=min(high,math.log(sys.float_info.max))
    if not math.isfinite(high-low) or high<=low:raise ValueError('森林图坐标范围非法')
    x=lambda v:300+450*(f(v)-low)/(high-low);tr=ratio_exp if ratio else lambda x:x
    h=110+35*len(rows);out=[f'<svg xmlns="http://www.w3.org/2000/svg" width="1100" height="{h}" viewBox="0 0 1100 {h}" role="img" aria-label="REML forest plot"><rect width="1100" height="{h}" fill="white"/><g font-family="Arial,sans-serif" fill="#1c3443"><text x="20" y="24" font-size="15" font-weight="bold">Study / model</text><text x="775" y="24" font-size="15" font-weight="bold">Effect [95% interval]</text><text x="1040" y="24" font-size="15" font-weight="bold">Weight</text><line x1="{x(tr(0))}" x2="{x(tr(0))}" y1="36" y2="{h-55}" stroke="#888" stroke-dasharray="4 4"/>']
    for i,r in enumerate(rows):
        y=50+35*i;m,l,u=[x(r[k]) for k in ('estimate','lower','upper')];kind=r['kind'];out.append(f'<text x="20" y="{y+4}" font-size="12"><title>{esc(r["label"])}</title>{esc(str(r["label"])[:38])}</text><line x1="{l}" x2="{u}" y1="{y}" y2="{y}" stroke="#285a73" stroke-width="2"'+(' stroke-dasharray="5 4"' if kind=='prediction' else '')+'/>')
        if kind=='pooled':out.append(f'<polygon points="{l},{y} {m},{y-7} {u},{y} {m},{y+7}" fill="#285a73"/>')
        elif kind=='study':
            a=max(2,math.sqrt(r['weight'])*.9);out.append(f'<rect x="{m-a}" y="{y-a}" width="{2*a}" height="{2*a}" fill="#285a73"/><text x="1040" y="{y+4}" font-size="12">{r["weight"]:.1f}%</text>')
        else:out.append(f'<circle cx="{m}" cy="{y}" r="3" fill="#285a73"/>')
        out.append(f'<text x="775" y="{y+4}" font-size="12">{r["estimate"]:.4g} [{r["lower"]:.4g}, {r["upper"]:.4g}]</text>')
    for i in range(5):
        value=tr(low+(high-low)*i/4);xx=x(value);out.append(f'<text x="{xx}" y="{h-30}" text-anchor="middle" font-size="12">{value:.3g}</text>')
    out.append(f'<text x="525" y="{h-10}" text-anchor="middle" font-size="12">{esc(metric)}'+(' (log scale)' if ratio else '')+'</text></g></svg>');return ''.join(out)

def export(p,sid,aid,dest):
    base=meta.run(p,sid,aid);r,rows,ratio=build(base);image=svg(rows,ratio,base['metric']);dest=Path(dest);dest.mkdir(parents=True,exist_ok=False)
    r.update(status='EXPLORATORY_REVIEW_REQUIRED',plan=base['plan'],extraction_audit_sha256=base['extraction_audit_sha256'],analysis_id=aid)
    dump(dest/'result.json',r);(dest/'forest.svg').write_text(image,encoding='utf-8')
    # Avoid spreadsheet formula injection from arbitrary study identifiers.
    with (dest/'intervals.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['label','estimate','lower','upper','weight','kind']);w.writeheader()
        for row in rows:
            row=dict(row)
            if str(row['label']).lstrip().startswith(('=','+','-','@')) or str(row['label']).startswith(('\t','\r','\n')):row['label']="'"+str(row['label'])
            w.writerow(row)
    esc=lambda s:html.escape(str(s),quote=True);warnings=''.join('<li>'+esc(x)+'</li>' for x in r['warnings']);omitted=''.join('<li>'+esc(x['study_id'])+'：'+esc(x['reason'])+'</li>' for x in r['nonestimable']) or '<li>无</li>'
    (dest/'report.html').write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>REML 复核报告</title><style>body{font:16px system-ui;max-width:1100px;margin:30px auto;padding:0 20px}svg{width:100%;height:auto}h1{color:#285a73}</style><h1>REML / Hartung–Knapp 复核报告</h1><p>待人工复核；非最终临床结论。</p><p>'+esc(base['plan']['outcome'])+' · '+esc(base['plan']['timepoint'])+' · '+esc(base['plan']['direction'])+' · '+esc(base['plan']['unit'])+'</p><p>k='+str(r['k'])+'；τ²(REML)='+format(r['tau2_REML'],'.6g')+'；I²(Q)='+format(r['I2_Q_percent'],'.3g')+'%</p>'+image+'<h2>不可估计研究</h2><ul>'+omitted+'</ul><h2>方法及限制</h2><ul>'+warnings+'</ul><p>提取审计 SHA-256：'+esc(r['extraction_audit_sha256'])+'</p></html>',encoding='utf-8')
    dump(dest/'manifest.json',{'files':{k:sha(dest/k) for k in ('result.json','forest.svg','intervals.csv','report.html')}});return {'status':r['status'],'files':['result.json','forest.svg','intervals.csv','report.html','manifest.json']}
