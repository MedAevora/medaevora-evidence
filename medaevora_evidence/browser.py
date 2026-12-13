import os, re, time, json, math, stat, datetime as dt
from pathlib import Path
from .catalog import DB
from .core import authorized,newrun,finish,status,read,dump,sha
from .parsers import parse, MAX_BYTES, json_pairs, reject_constant
from .count_integrity import count, visible_count, exact_query_echo
from .v3 import runtime
from .session import ProfileBusy
from .native_scope import native_collection,export_identity,CHINESE_DBS,SCOPE_DBS,SETTING_KEYS,chinese_contract,settings

# Profile is outside project/package. No password collection or automation-masking flags.
def profile_path():
    p=Path(os.environ.get('METASEARCH_PROFILE',Path.home()/'.metasearch'/'browser-profile')).expanduser().resolve()
    p.mkdir(parents=True,exist_ok=True)
    try: p.chmod(0o700)
    except OSError: pass
    return p

def context(pw,headless,bind=False,origins=None):
    from .session import lease,engine,LeasedContext
    p=profile_path();lock=lease(p);lock.__enter__(); c=None
    try:
        options={'headless':headless,'accept_downloads':True,'viewport':{'width':1440,'height':1000}}
        pinned=engine(pw,p,bind=bind)
        if runtime.active() and not pinned: raise ValueError("请先在本地通过 v85 login 绑定机构专用浏览器")
        if pinned: options['executable_path']=pinned['executable_path']
        elif os.getenv('METASEARCH_BROWSER_EXECUTABLE'): options['executable_path']=os.environ['METASEARCH_BROWSER_EXECUTABLE']
        elif os.getenv('METASEARCH_BROWSER_CHANNEL'): options['channel']=os.environ['METASEARCH_BROWSER_CHANNEL']
        else: options['channel']='chromium' # full browser in both modes
        c=pw.chromium.launch_persistent_context(str(p),**options)
        if origins is not None or os.getenv('METASEARCH_ALLOWED_ORIGINS'):
            def route_guard(route):
                if route.request.is_navigation_request():
                    try: allowed_url(route.request.url,origins)
                    except (ValueError,PermissionError): return route.abort()
                return route.continue_()
            c.route('**/*',route_guard)
        return LeasedContext(c,lock)
    except BaseException:
        try:
            if c is not None: c.close()
        finally:lock.__exit__(None,None,None)
        raise

def login(db,url=None):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        c=context(pw,False,bind=True)
        try:
            pg=c.pages[0] if c.pages else c.new_page(); pg.goto(url or DB[db][1],wait_until='domcontentloaded',timeout=60000)
            input('请在浏览器完成本人/机构授权登录，并进入数据库检索页，再按 Enter 保存浏览器会话：')
        finally: c.close()

def loc(page,step):
    if step.get('frame'): base=page.frame_locator(step['frame'])
    else: base=page
    if step.get('role'): l=base.get_by_role(step['role'],name=step.get('name'),exact=True)
    elif step.get('label'): l=base.get_by_label(step['label'],exact=True)
    elif step.get('text'): l=base.get_by_text(step['text'],exact=True)
    elif step.get('selector'): l=base.locator(step['selector'])
    else: raise ValueError('必须提供精确定位器')
    if 'nth' in step: l=l.nth(int(step['nth']))
    return l

def observed_text(locator,step):
    """Read current state, never the concatenated options of a select."""
    mode=step.get('observe','text')
    if mode=='text':return locator.inner_text()
    if mode=='input_value':return locator.input_value()
    if mode=='selected_label':
        selected=locator.locator('option:checked')
        if selected.count()!=1:raise ValueError('需要唯一实际选中项')
        return selected.inner_text()
    if mode=='checked':return 'checked' if locator.is_checked() else 'unchecked'
    raise ValueError('未知观察方式')

def any_visible(locator):
    n=locator.count()
    if n>100:raise ValueError('安全状态控件数量异常，需人工核查')
    return any(locator.nth(i).is_visible() for i in range(n))

def guard(pg,response=None,origins=None):
    allowed=origins if origins is not None else os.getenv('METASEARCH_ALLOWED_ORIGINS','').split(',') if os.getenv('METASEARCH_ALLOWED_ORIGINS') else None
    if allowed:
        from .access import origin
        try: actual=origin(pg.url)
        except ValueError: raise PermissionError('非授权 HTTPS 页面') from None
        if actual not in allowed: raise PermissionError('页面不在机构授权域名列表；转人工')
    if any_visible(pg.locator('input[type="password"]')): raise PermissionError('检测到登录界面；转人工')
    if response is not None and response.status in (401,403,429):
        if runtime.active(): runtime.response(response.status,response.headers)
        raise PermissionError('浏览器访问被拒绝/限流')
    if response is not None and response.status>=400:raise ValueError('浏览器导航收到HTTP错误')
    # Only detect clear challenge text/visible input; no automated challenge solving.
    title=pg.title().casefold(); url=pg.url.casefold()
    if any(x in title for x in ('access denied','just a moment','verify you are human','captcha','访问受限','安全验证','人机验证','身份认证失败','登录已过期','访问频繁','请求过于频繁')) or any(x in url for x in ('/captcha','/challenge-platform')): raise PermissionError('检测到访问验证；转人工')
    for sel in ['input[name="captcha"]','iframe[title*="reCAPTCHA"]','iframe[title*="challenge"]','iframe[src*="captcha"]','[role="slider"][aria-label*="验证"]','[aria-label*="人机验证"]','[aria-label*="安全验证"]']:
        if any_visible(pg.locator(sel)): raise PermissionError('检测到验证码；转人工')
    for text in ('请完成安全验证','请拖动滑块完成验证','请滑动滑块进行验证','Verify you are human','登录已过期，请重新登录','请先登录后检索','访问过于频繁，请稍后再试'):
        if any_visible(pg.get_by_text(text,exact=True)): raise PermissionError('检测到安全验证；转人工')

def inspect(db,headed,url=None):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        c=context(pw,not headed)
        try:
            pg=c.pages[0] if c.pages else c.new_page(); r=pg.goto(url or DB[db][1],wait_until='domcontentloaded',timeout=60000); guard(pg,r)
            print(json.dumps({'url':pg.url,'title':pg.title(),'snapshot':pg.locator('body').aria_snapshot(timeout=15000)[:25000]},ensure_ascii=False))
        finally: c.close()

def allowed_url(url,origins=None):
    from .access import origin
    if not isinstance(url,str) or any(ord(c)<32 or c.isspace() for c in url):raise ValueError('非法导航地址')
    actual=origin(url) # HTTPS, no embedded credentials, no nonstandard port, even without configured origins
    allowed=origins if origins is not None else os.getenv('METASEARCH_ALLOWED_ORIGINS','').split(',') if os.getenv('METASEARCH_ALLOWED_ORIGINS') else None
    if allowed is not None and actual not in allowed:raise PermissionError('导航不在机构授权域名列表')
    return url

EXPORT_EXTS={'.ris','.nbib','.enw','.txt','.csv','.tsv','.xlsx','.xml','.json'}

def recipe_preflight(recipe,origins):
    # Bound the expanded action count before a browser or run directory is opened.
    interval=recipe.get('min_interval',1.0)
    if type(interval) not in (int,float) or not math.isfinite(interval) or not 1<=interval<=300:raise ValueError('操作间隔须为1–300秒有限数值')
    allowed_url(recipe['start_url'],origins)
    def walk(steps,depth=0):
        if depth>4 or not isinstance(steps,list) or not steps:raise ValueError('Recipe 步骤为空或嵌套过深')
        total=0
        for step in steps:
            if not isinstance(step,dict):raise ValueError('Recipe 步骤必须为对象')
            act=step.get('action');total+=1
            if act=='goto':allowed_url(step.get('url'),origins)
            elif act=='repeat':
                n=step.get('times')
                if type(n) is not int or not 1<=n<=10000:raise ValueError('重复次数必须为有界整数')
                total+=n*walk(step.get('steps'),depth+1)
            elif act=='snapshot':pass
            elif act in ('click','fill','press','select','check','assert_text','count','download'):
                selectors=[k for k in ('role','label','text','selector') if k in step]
                if len(selectors)!=1 or not isinstance(step[selectors[0]],str) or not step[selectors[0]].strip():raise ValueError('Recipe 需唯一明确定位器')
                if 'nth' in step and (type(step['nth']) is not int or not 0<=step['nth']<=100000):raise ValueError('定位器索引无效')
                if act=='count':
                    regex=step.get('regex')
                    if not isinstance(regex,str) or len(regex)>512 or re.compile(regex).groups!=1:raise ValueError('计数表达式须有唯一捕获组')
                if act in ('fill','press','select','assert_text'):
                    k={'fill':'value','press':'key','select':'label_value','assert_text':'expected'}[act]
                    if not isinstance(step.get(k),str) or not step[k].strip():raise ValueError('Recipe 操作参数无效')
            else:raise ValueError('未知浏览器操作')
            if total>20000:raise ValueError('Recipe 展开操作超出预算')
        return total
    return walk(recipe.get('steps'))

def bounded_copy(src,target):
    # Local user-supplied regular files only; check size before and during copying.
    src=Path(src);target=Path(target)
    if src.is_symlink():raise ValueError('拒绝符号链接导入')
    st=src.stat()
    if not stat.S_ISREG(st.st_mode) or not 0<st.st_size<=MAX_BYTES:raise ValueError('导入文件为空、非普通文件或超限')
    with src.open('rb') as f:
        opened=os.fstat(f.fileno())
        if (opened.st_dev,opened.st_ino,opened.st_size,opened.st_mtime_ns)!=(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns):raise ValueError('导入源文件已变化')
        with target.open('xb') as out:
            copied=0
            for buf in iter(lambda:f.read(1024*1024),b''):
                copied+=len(buf)
                if copied>MAX_BYTES:raise ValueError('导入文件超过上限')
                out.write(buf)
        end=os.fstat(f.fileno())
        if copied!=st.st_size or end.st_size!=st.st_size or end.st_mtime_ns!=st.st_mtime_ns:raise ValueError('复制时源文件发生变化')
    import hashlib
    def digest(path):
        h=hashlib.sha256();n=0
        with path.open('rb') as f:
            for buf in iter(lambda:f.read(1024*1024),b''):
                n+=len(buf)
                if n>MAX_BYTES:raise ValueError('复制核验时文件超限')
                h.update(buf)
        if n!=st.st_size:raise ValueError('复制核验时文件大小改变')
        return h.hexdigest()
    if digest(src)!=digest(target):raise ValueError('复制后源文件与副本不一致')

def save_download(download,target):
    source=Path(download.path())
    bounded_copy(source,target)

def require_single_page(context,page):
    if len(context.pages)!=1 or context.pages[0]!=page:raise ValueError('发现额外窗口或标签页；需人工校准单页面流程')

def browser_run(p,db,recipefile,headed=False):
    from playwright.sync_api import sync_playwright
    s=authorized(p,db,'browser'); recipe=json.loads(Path(recipefile).read_text(encoding='utf-8-sig'),object_pairs_hook=json_pairs,parse_constant=reject_constant)
    if not isinstance(recipe,dict):raise ValueError('recipe 必须为对象')
    if recipe.get('database')!=db or recipe.get('verified') is not True or not isinstance(recipe.get('verified_by'),str) or not recipe['verified_by'].strip() or recipe.get('platform')!=s.get('platform') or recipe.get('strategy_sha256')!=sha(p/'strategies'/f'{db}.json'): raise ValueError('recipe 未经过真实页面校准，或检索式已改变')
    if not isinstance(recipe.get('start_url'),str) or not recipe['start_url'].startswith('https://'): raise ValueError('仅使用授权 HTTPS 数据库入口')
    scope_db=db in SCOPE_DBS;scope_prefix='central_scope' if db=='cochrane' else 'native_scope'
    if scope_db and (not isinstance(recipe.get(scope_prefix+'_locator'),dict) or not isinstance(recipe.get(scope_prefix+'_label'),str)):
        raise ValueError(('CENTRAL' if db=='cochrane' else db)+' recipe 缺少已校准的活动结果范围定位器及标签')
    if scope_db:native_collection(db,recipe[scope_prefix+'_label'])
    if db in CHINESE_DBS:
        checks=recipe.get('native_settings_locators')
        if not isinstance(checks,dict) or set(checks)!=set(SETTING_KEYS) or any(not isinstance(v,dict) for v in checks.values()):raise ValueError('中文库缺少检索设置的真实定位器；请校准或人工导入')
        chinese_contract(db,s,recipe[scope_prefix+'_label'],s.get('search_settings'))
    from .access import origin
    configured=os.getenv('METASEARCH_ALLOWED_ORIGINS')
    origins=configured.split(',') if configured else [origin(DB[db][1])]
    recipe_preflight(recipe,origins)
    folder,a=newrun(p,db,s,'browser'); dump(folder/'recipe.json',recipe); rs=[]; files=[]; checkpoints=[]; state={'query_used':False,'asserted':False}
    def check_scope(pg,phase):
        if not scope_db:return
        locator=loc(pg,recipe[scope_prefix+'_locator']);locator.wait_for(state='visible',timeout=15000)
        actual=observed_text(locator,recipe[scope_prefix+'_locator'])
        if not exact_query_echo(actual,recipe[scope_prefix+'_label']):raise ValueError('活动文献库范围回显不匹配')
        a['collection']=native_collection(db,actual);event={'native_scope':actual,'phase':phase}
        if db in CHINESE_DBS:
            observed={}
            for key,selector in checks.items():
                item=loc(pg,selector);item.wait_for(state='visible',timeout=15000)
                observed[key]=observed_text(item,selector).strip()
            chinese_contract(db,s,actual,observed);a['search_settings']=observed;event['search_settings']=observed
        checkpoints.append(event)
    def recheck_search(pg):
        if not state.get('asserted') or not state.get('echo_step') or not state.get('count_step'):raise ValueError('缺少当前查询及计数证据')
        echo=loc(pg,state['echo_step']);echo.wait_for(state='visible',timeout=15000)
        current=observed_text(echo,state['echo_step'])
        cstep=state['count_step'];cl=loc(pg,cstep);cl.wait_for(state='visible',timeout=15000)
        text=cl.inner_text();matches=list(re.finditer(cstep['regex'],text))
        if not exact_query_echo(current,s['query']) or len(matches)!=1 or visible_count(matches[0].group(1))!=a['hits']:raise ValueError('导出时查询或计数回显发生变化')
        checkpoints.append({'search_recheck':True,'query_echo':current,'hits':a['hits']})
    def execute(pg,steps):
        for step in steps:
            if blocked: raise PermissionError('检测到数据库访问限制；停止')
            runtime.pace(); time.sleep(max(1.0,float(recipe.get('min_interval',1.0)))); require_single_page(c,pg);guard(pg,origins=origins)
            if runtime.active(): runtime.load()
            if blocked: raise PermissionError('检测到数据库访问限制；停止')
            act=step['action']
            if act=='goto':
                if state['asserted'] or a['hits'] is not None:raise ValueError('查询确认后禁止显式重新导航，防止混合结果集')
                guard(pg,pg.goto(allowed_url(step['url'],origins),wait_until='domcontentloaded',timeout=60000),origins); continue
            if act=='snapshot':
                (folder/f'snapshot_{len(checkpoints):04}.txt').write_text(pg.locator('body').aria_snapshot()[:50000],encoding='utf-8'); checkpoints.append(act); continue
            if act=='repeat':
                count=int(step['times'])
                if not 1<=count<=10000: raise ValueError('重复批次数超出范围')
                for _ in range(count): execute(pg,step['steps'])
                continue
            l=loc(pg,step); l.wait_for(state='visible',timeout=30000)
            if act=='click': l.click(timeout=30000)
            elif act=='fill':
                value=step['value']; value=s['query'] if value=='${QUERY}' else value
                if step['value']=='${QUERY}':
                    if a['hits'] is not None or rs:raise ValueError('同次检索已观察命中数或导出结果；禁止重新提交查询后混合批次')
                    state['query_used']=True; state['asserted']=False
                l.fill(value)
            elif act=='press': l.press(step['key'])
            elif act=='select': l.select_option(label=step['label_value'])
            elif act=='check': l.check()
            elif act=='assert_text':
                text=observed_text(l,step); expected=step['expected']; expected=s['query'] if expected=='${QUERY}' else expected
                if step['expected']=='${QUERY}':
                    if not state['query_used'] or not exact_query_echo(text,expected):raise ValueError('原生查询完整回显不匹配')
                    state['asserted']=True;state['echo_step']=step
                elif expected not in text: raise ValueError('页面验证不匹配')
                checkpoints.append({'assert_text':text[:500]})
            elif act=='count':
                if not state['query_used'] or not state['asserted']: raise ValueError('尚未核对当前完整原生检索式')
                check_scope(pg,'count')
                text=l.inner_text(); matches=list(re.finditer(step['regex'],text));m=matches[0] if len(matches)==1 else None
                if not m: raise ValueError('命中数提取失败')
                n=visible_count(m.group(1))
                if a['hits'] is not None and n!=a['hits']: raise ValueError('页面命中数改变')
                a['hits']=n;state['count_step']=step; checkpoints.append({'count_text':text,'hits':n})
            elif act=='download':
                if not state['asserted'] or a['hits'] is None:raise ValueError('导出前必须核对查询及命中数')
                check_scope(pg,'download');recheck_search(pg)
                with pg.expect_download(timeout=90000) as info: l.click()
                d=info.value; ext=Path(d.suggested_filename).suffix.lower()
                if ext not in EXPORT_EXTS: raise ValueError('非受支持题录导出格式')
                target=folder/f'export_{len(files)+1:05}{ext}'; save_download(d,target); files.append(target.name)
                append_export(folder,target,db,rs,a); dump(folder/'checkpoint.json',rs)
                if blocked:raise PermissionError('下载期间检测到访问限制')
            else: raise ValueError('未知浏览器操作 '+act)
            require_single_page(c,pg);guard(pg,origins=origins)
    try:
        with sync_playwright() as pw:
            c=context(pw,not headed,origins=origins)
            try:
                pg=c.pages[0] if c.pages else c.new_page()
                blocked=[]
                def observe_response(resp):
                    if resp.status not in (401,403,429): return
                    try:
                        allowed_url(resp.url,origins)
                        if resp.request.resource_type in ('document','xhr','fetch'):
                            blocked.append(resp.status); runtime.response(resp.status,resp.headers)
                    except Exception: pass
                c.on('response',observe_response)
                require_single_page(c,pg);runtime.pace(); guard(pg,pg.goto(allowed_url(recipe['start_url'],origins),wait_until='domcontentloaded',timeout=60000),origins); execute(pg,recipe['steps'])
                if blocked: raise PermissionError('检测到数据库访问限制；停止')
                check_scope(pg,'final');recheck_search(pg);require_single_page(c,pg);guard(pg,origins=origins)
                if blocked:raise PermissionError('最终核验期间检测到访问限制')
                if runtime.active():runtime.load()
                a['browser_integrity_revision']='r1-a15'
                # Only explicit confirmation of correct query and export scope qualifies as verified.
                a['coverage_basis']='human calibrated scope + exact query echo + observed count + unique IDs'
                a['status']=status(a['hits'],rs,state['query_used'] and state['asserted'] and recipe.get('all_export_scope_verified') is True)
                if a['status']=='UNVERIFIED': a['warnings'].append('题录数量/唯一 ID/页面检索式与全量导出范围尚未全部核验')
            finally: c.close()
            if blocked:raise PermissionError('浏览器关闭前检测到访问限制')
    except runtime.StopRequested:
        a['status']='PARTIAL' if rs else 'FAILED'; a['warnings'].append('本人请求合作式停止；保留证据，不自动恢复。')
    except ProfileBusy:
        a['status']='PARTIAL' if rs else 'FAILED'; a['warnings'].append('PROFILE_BUSY：请等待专用浏览器关闭后重新审批任务')
    except PermissionError as e:
        if runtime.active():
            try: runtime.trip('BROWSER_ACCESS_OR_CHALLENGE',60)
            except Exception: pass
        a['status']='PARTIAL' if rs else 'ACCESS_REQUIRED'; a['warnings'].append(str(e))
    except Exception as e: a['status']='PARTIAL' if rs else 'FAILED'; a['warnings'].append('浏览器执行中断：'+type(e).__name__+'；校准定位器、登录态或导出格式')
    a['export_files']=files; dump(folder/'browser_evidence.json',checkpoints); return finish(folder,a,rs)

def append_export(folder,target,db,rs,a):
    # Do not release any record from a failed parse; retain the downloaded source.
    before=sha(target) if target.stat().st_size<=MAX_BYTES else None
    batch=parse(target,db,a.get('collection'))
    if not batch:raise ValueError('空题录批次不可视为原生导出；零命中须独立证据')
    for row in batch:export_identity(db,row)
    if before is None or sha(target)!=before: raise ValueError('原始导出文件在解析时发生变化')
    a.setdefault('parsed_exports',[]).append({'file':target.name,'sha256':before,'record_offset':len(rs),'record_count':len(batch)})
    rs.extend(batch)

def import_run(p,db,manifest):
    s=authorized(p,db,'import')
    m=json.loads(Path(manifest).read_text(encoding='utf-8-sig'),object_pairs_hook=json_pairs,parse_constant=reject_constant)
    if not isinstance(m,dict) or m.get('database')!=db or m.get('platform')!=s.get('platform') or m.get('query')!=s['query']:raise ValueError('导入来源/平台/检索式与已审核内容不一致')
    if any(not isinstance(m.get(k),str) or not m[k].strip() for k in ('searched_at','operator')):raise ValueError('需提供真实检索日期和操作者')
    try:dt.datetime.fromisoformat(m['searched_at'])
    except ValueError:raise ValueError('检索日期应为 ISO 日期或时间') from None
    hits=count(m.get('hits'))
    if db in SCOPE_DBS:collection=native_collection(db,m.get('collection'))
    if db in CHINESE_DBS:chinese_contract(db,s,m.get('collection'),m.get('search_settings'))
    root=Path(manifest).resolve().parent
    files={}; seen=set(); inodes=set()
    for field in ('files','evidence'):
        values=m.get(field,[])
        if not isinstance(values,list) or any(not isinstance(x,str) or not x.strip() for x in values):raise ValueError('导入文件清单须为路径数组')
        paths=[]
        for value in values:
            source=root/value
            if source.is_symlink():raise ValueError('拒绝符号链接导入')
            path=source.resolve();paths.append(path)
            if path in seen:raise ValueError('重复导入或题录文件被复用为证据')
            seen.add(path)
            if path.exists():
                st=path.stat();key=(st.st_dev,st.st_ino)
                if key in inodes:raise ValueError('拒绝硬链接重复导入')
                inodes.add(key)
        files[field]=paths
    folder,a=newrun(p,db,s,'import');a['hits']=hits;a['searched_at']=m['searched_at'];a['operator']=m['operator'];rs=[]
    if db in SCOPE_DBS:a['collection']=collection
    if db in CHINESE_DBS:a['search_settings']=m['search_settings']
    dump(folder/'import_manifest.json',m)
    try:
        for i,src in enumerate(files['files'],1):
            target=folder/f'export_{i:05}{src.suffix.lower()}';bounded_copy(src,target);append_export(folder,target,db,rs,a)
        evidence=[];export_hashes={entry['sha256'] for entry in a.get('parsed_exports',[])}
        for i,src in enumerate(files['evidence'],1):
            if not src.is_file() or not 0<src.stat().st_size<=MAX_BYTES:raise ValueError('证据文件为空或超限')
            target=folder/f'evidence_{i:05}{src.suffix.lower()}';bounded_copy(src,target)
            if sha(target) in export_hashes:raise ValueError('题录副本不能作为独立范围证据')
            evidence.append(target.name)
        a['import_integrity_revision']='r1-a15'
        reviewed=m.get('evidence_reviewed_by')
        a['coverage_basis']='human-attested export scope + parsed count + unique native IDs'
        a['status']=status(hits,rs,bool(evidence) and m.get('all_export_scope_verified') is True and isinstance(reviewed,str) and bool(reviewed.strip()))
        if not evidence:a['warnings'].append('缺少真实命中数及导出范围的证据')
        if a['status']=='UNVERIFIED':a['warnings'].append('需要核验唯一 ID 或导出批次范围；不可宣称完整')
    except Exception as e:a['status']='PARTIAL' if rs else 'FAILED';a['warnings'].append('导入或解析失败：'+type(e).__name__)
    return finish(folder,a,rs)

def calibrate(p,db,headed=False,url=None):
    """Interactive JSONL trial, for an agent with a persistent terminal. Saves a draft only."""
    from playwright.sync_api import sync_playwright
    import sys
    s=authorized(p,db,'browser'); start=url or DB[db][1]; steps=[]
    if not start.startswith('https://'): raise ValueError('仅支持 HTTPS 授权入口')
    output=p/'recipes'/f'{db}.json'; trial=p/'recipes'/f'{db}_trial'; trial.mkdir(exist_ok=True)
    def emit(x): print(json.dumps(x,ensure_ascii=False),flush=True)
    with sync_playwright() as pw:
        c=context(pw,not headed)
        try:
            pg=c.pages[0] if c.pages else c.new_page(); guard(pg,pg.goto(start,wait_until='domcontentloaded',timeout=60000))
            emit({'ready':True,'url':pg.url,'snapshot':pg.locator('body').aria_snapshot()[:25000]})
            for line in sys.stdin:
                try:
                    step=json.loads(line); act=step['action']
                    if act=='quit': break
                    if act=='save':
                        dump(output,{'database':db,'platform':s['platform'],'start_url':start,'verified':False,'verified_by':'','strategy_sha256':sha(p/'strategies'/f'{db}.json'),'all_export_scope_verified':False,'min_interval':1.5,'steps':steps}); emit({'draft_saved':str(output),'warning':'审核试检、范围、定位器后人工确认 verified；此操作不是正式检索'}); continue
                    if act=='observe': emit({'url':pg.url,'title':pg.title(),'snapshot':pg.locator('body').aria_snapshot()[:25000]}); continue
                    guard(pg); time.sleep(1.5)
                    if act=='goto': guard(pg,pg.goto(allowed_url(step['url']),wait_until='domcontentloaded',timeout=60000)); steps.append(step); emit({'ok':True}); continue
                    if act=='snapshot': steps.append(step); emit({'snapshot':pg.locator('body').aria_snapshot()[:25000]}); continue
                    l=loc(pg,step); l.wait_for(state='visible',timeout=15000)
                    if act=='fill': l.fill(s['query'] if step['value']=='${QUERY}' else step['value'])
                    elif act=='click': l.click()
                    elif act=='press': l.press(step['key'])
                    elif act=='select': l.select_option(label=step['label_value'])
                    elif act=='check': l.check()
                    elif act=='assert_text':
                        actual=observed_text(l,step); expected=s['query'] if step['expected']=='${QUERY}' else step['expected']
                        if (not exact_query_echo(actual,expected) if step['expected']=='${QUERY}' else expected not in actual):raise ValueError('查询回显不匹配')
                    elif act=='count':
                        actual=l.inner_text(); m=re.search(step['regex'],actual)
                        if not m: raise ValueError('命中数无法解析')
                        emit({'hit_text':actual,'hits':visible_count(m.group(1))})
                    elif act=='download':
                        with pg.expect_download(timeout=90000) as info: l.click()
                        ext=Path(info.value.suggested_filename).suffix.lower()
                        if ext not in EXPORT_EXTS:raise ValueError('非受支持题录导出格式')
                        target=trial/f'trial_{len(steps)}{ext}'; save_download(info.value,target); emit({'trial_download':str(target),'records':len(parse(target,db))})
                    else: raise ValueError('不支持的校准动作')
                    guard(pg); steps.append(step); emit({'ok':True,'url':pg.url})
                except PermissionError: emit({'blocked':'访问验证或授权限制，停止校准'}); break
                except Exception as e: emit({'error':type(e).__name__,'note':'校准失败；observe 检查页面，禁止猜测或继续重复提交'})
        finally: c.close()
