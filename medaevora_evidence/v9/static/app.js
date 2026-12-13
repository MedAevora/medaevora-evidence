'use strict';
const $ = id => document.getElementById(id);
const T = studioLocale.t;

// Capture authored text before setup or citation data is rendered.
const shellText = [];
const shellWalker = document.createTreeWalker(document.documentElement, NodeFilter.SHOW_TEXT);
for (let node; (node = shellWalker.nextNode());) {
  if (node.parentElement.closest("script, style, [data-l10n]")) continue;
  const key = node.data.trim();
  if (/[\u3400-\u9fff]/u.test(key)) shellText.push({ node, original: node.data, key, rendered: node.data });
}
const shellAttributes = [];
document.querySelectorAll("[placeholder], [title], [aria-label]").forEach((node) => {
  for (const name of ["placeholder", "title", "aria-label"]) {
    const key = node.getAttribute(name);
    if (key && /[\u3400-\u9fff]/u.test(key)) shellAttributes.push({ node, name, key, rendered: key });
  }
});
function localizeLegacyShell() {
  studioLocale.localizeShell();
  for (const item of shellText) {
    if (item.node.data === item.rendered) {
      item.node.data = item.rendered = item.original.replace(item.key, () => T(item.key));
    }
  }
  for (const item of shellAttributes) {
    if (item.node.getAttribute(item.name) === item.rendered) {
      item.node.setAttribute(item.name, item.rendered = T(item.key));
    }
  }
  const picker = $("legacy-locale");
  picker.replaceChildren(...Object.entries(studioLocale.registry()).map(([id, label]) => new Option(label, id)));
  picker.value = studioLocale.language();
}
$("legacy-locale").addEventListener("change", async (event) => {
  await studioLocale.select(event.target.value);
  localizeLegacyShell();
});

const DB_META = {
  pubmed: { name: 'PubMed', mode: 'API直连 (无限分页)', chOpts: ['api'], recovery: '免费官方接口，支持按年份分段突破1万条上限。' },
  embase: { name: 'Embase', mode: '机构浏览器 / API', chOpts: ['browser', 'api'], recovery: '需机构订阅：无权限可用 PubMed + Europe PMC + OpenAlex 替代。' },
  cochrane: { name: 'Cochrane CENTRAL', mode: '浏览器自动检索与提取', chOpts: ['browser'], recovery: '若未抓全，点「手动导出捕获」点击 Trials -> Export RIS。' },
  wos: { name: 'Web of Science', mode: '机构浏览器 / API', chOpts: ['browser', 'api'], recovery: '走兰大 WebVPN 代理；若验证受阻可点「手动导出捕获」或用 OpenAlex 补充。' },
  scopus: { name: 'Scopus', mode: '机构浏览器 / API', chOpts: ['browser', 'api'], recovery: '走兰大 WebVPN 代理；若跳验证可点「手动导出捕获」导出 CSV/RIS。' },
  cnki: { name: 'CNKI 中国知网', mode: '机构浏览器 (WebVPN/CARSI)', chOpts: ['browser'], recovery: '知网易出拼图滑块：点「手动导出捕获」轻滑验证后点「导出文献 -> RefWorks/RIS」。' },
  wanfang: { name: '万方数据', mode: '机构浏览器 (专业检索)', chOpts: ['browser'], recovery: '已校准专业检索提交按钮；也可点「手动导出捕获」导出 RefWorks/RIS。' },
  vip: { name: '维普中文期刊', mode: '机构浏览器 (检索式检索)', chOpts: ['browser'], recovery: '已校准检索式输入标签页；若需全量导出可点「手动导出捕获」。' },
  sinomed: { name: 'SinoMed 中国生物医学', mode: '机构浏览器 (WebVPN)', chOpts: ['browser'], recovery: '校外必须先登录兰大 WebVPN；否则可用 PubMed/知网/万方联合替代。' },
  yiigle: { name: '中华医学期刊', mode: '机构浏览器 (关键词检索)', chOpts: ['browser'], recovery: '已校准搜索按钮与精简关键词；其期刊也广泛收录于万方/知网/OpenAlex。' },
  openalex: { name: 'OpenAlex (开源学术库)', mode: '免费 API (2.5亿+文献)', chOpts: ['api'], recovery: '免费开放，无需登录，可替代覆盖多数商业英文库及部分中文期刊。' },
  europepmc: { name: 'Europe PMC (含OA/预印本)', mode: '免费 API (生物医学)', chOpts: ['api'], recovery: '免费开放，含 PubMed、PMC 全文及生物医学预印本。' },
  clinicaltrials: { name: 'ClinicalTrials.gov', mode: '免费 API (临床试验注册)', chOpts: ['api'], recovery: '全球最大临床试验注册库，Cochrane 系统评价必检。' },
  epistemonikos: { name: 'Epistemonikos', mode: '浏览器自动检索 (免费)', chOpts: ['browser'], recovery: '全球最大免费系统评价与循证证据库，无需学校账号即可检索。' },
  chictr: { name: 'ChiCTR 中国临床试验中心', mode: '浏览器自动检索 (免费)', chOpts: ['browser'], recovery: '中国临床试验注册中心（无需校内权限），中文 Meta 分析必检。' },
  crossref: { name: 'Crossref (DOI补充兜底)', mode: '免费 API (全球/中文DOI)', chOpts: ['api'], recovery: '已内置429退避重试；若公共池限流可填入个人邮箱提速。' },
  scholar: { name: 'Google Scholar (灰色文献)', mode: '浏览器慢速补充检索', chOpts: ['browser'], recovery: '如遇人机验证，请点「手动导出捕获」勾选一次即可继续。' }
};

let STATE = {
  setup: null,
  projects: [],
  activeProjectId: null,
  detail: null,
  liveStepByDb: {},
  selectedScreenKeys: new Set(),
  lastRenderedScreen: [],
  screenPage: 1,
  activeAbort: null,
  fgControllers: new Set(),
  cancelHandler: null,
  taskTimer: null,
  pollTimer: null,
  currentTab: 'setup'
};

function toast(msg, isErr = false) {
  const el = $('toast');
  el.textContent = T(msg);
  el.style.background = isErr ? '#991b1b' : '#0f172a';
  el.classList.remove('hidden');
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.add('hidden'), isErr ? 8000 : 4500);
}

function showGlobalTask(title, pct = null, onCancel = null) {
  const bar = $('global-task-bar');
  const titleEl = $('global-task-title');
  const fillEl = $('global-task-fill');
  if (!bar) return null;
  bar.classList.remove('hidden');
  const t0 = Date.now();
  let curTitle = title;
  STATE.cancelHandler = onCancel;
  if (pct == null) {
    fillEl.classList.add('indeterminate');
    fillEl.style.width = '35%';
  } else {
    fillEl.classList.remove('indeterminate');
    fillEl.style.width = `${Math.max(2, Math.min(100, pct))}%`;
  }
  const tick = () => {
    const sec = Math.floor((Date.now() - t0) / 1000);
    titleEl.textContent = `${curTitle}（已耗时 ${sec}s）`;
  };
  tick();
  clearInterval(STATE.taskTimer);
  STATE.taskTimer = setInterval(tick, 1000);
  return {
    update(newTitle, newPct = null) {
      curTitle = newTitle;
      if (newPct == null) {
        fillEl.classList.add('indeterminate');
      } else {
        fillEl.classList.remove('indeterminate');
        fillEl.style.width = `${Math.max(2, Math.min(100, newPct))}%`;
      }
      tick();
    }
  };
}

function hideGlobalTask() {
  clearInterval(STATE.taskTimer);
  STATE.taskTimer = null;
  STATE.cancelHandler = null;
  if ($('global-task-bar')) $('global-task-bar').classList.add('hidden');
}

$('btn-global-cancel').onclick = async () => {
  if (STATE.activeAbort) {
    try { STATE.activeAbort.abort(); } catch (_) {}
    STATE.activeAbort = null;
  }
  for (const c of Array.from(STATE.fgControllers || [])) {
    try { c.abort(); } catch (_) {}
  }
  if (STATE.fgControllers) STATE.fgControllers.clear();
  if (typeof STATE.cancelHandler === 'function') {
    try { await STATE.cancelHandler(); } catch (_) {}
  }
  try {
    const q = STATE.activeProjectId ? `?project_id=${encodeURIComponent(STATE.activeProjectId)}` : '';
    await api('/jobs/cancel-all' + q, { method: 'POST', background: true });
  } catch (_) {}
  hideGlobalTask();
  toast('已执行中断并释放相关后台/浏览器资源');
};

function activeModelName() {
  return STATE.setup?.config?.llm?.model || 'AI大模型';
}

function withBusyBtn(btn, busyLabel, fn) {
  return async (...args) => {
    if (btn.disabled) return;
    const orig = btn.textContent;
    const t0 = Date.now();
    btn.disabled = true;
    btn.textContent = `${busyLabel} (0s)`;
    const task = showGlobalTask(busyLabel, null, async () => {
      if (STATE.activeAbort) STATE.activeAbort.abort();
    });
    const timer = setInterval(() => {
      const sec = Math.floor((Date.now() - t0) / 1000);
      btn.textContent = `${busyLabel} (${sec}s)`;
    }, 1000);
    try {
      return await fn(...args);
    } finally {
      clearInterval(timer);
      btn.disabled = false;
      btn.textContent = orig;
      if (task) hideGlobalTask();
    }
  };
}

async function api(path, opts = {}) {
  const isBg = Boolean(opts.background);
  const ctrl = new AbortController();
  if (!isBg) {
    STATE.activeAbort = ctrl;
    STATE.fgControllers.add(ctrl);
  }
  try {
    const { background, ...fetchOpts } = opts;
    const res = await fetch('/api' + path, {
      credentials: 'same-origin',
      signal: fetchOpts.signal || ctrl.signal,
      headers: fetchOpts.body instanceof FormData ? {} : { 'Content-Type': 'application/json' },
      ...fetchOpts
    });
    const data = await res.json().catch(() => ({}));
    if (res.status === 401 && data.error === 'AUTH_REQUIRED') {
      showAuthModal();
    }
    if (!res.ok) throw new Error(data.detail || data.error || `HTTP ${res.status}`);
    return data;
  } catch (err) {
    if (err && err.name === 'AbortError') throw new Error('操作已被用户手动中断');
    throw err;
  } finally {
    if (!isBg) {
      STATE.fgControllers.delete(ctrl);
      if (STATE.activeAbort === ctrl) STATE.activeAbort = null;
    }
  }
}

function el(tag, props = {}, children = []) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === 'text') node.textContent = v;
    else if (k === 'class') node.className = v;
    else if (k.startsWith('on')) node[k] = v;
    else node.setAttribute(k, v);
  }
  for (const c of children) node.append(c);
  return node;
}

// Navigation Tabs
function switchTab(tabId) {
  STATE.currentTab = tabId || 'setup';
  document.querySelectorAll('.nav-item').forEach(b => b.classList.toggle('active', b.dataset.tab === tabId));
  document.querySelectorAll('.tab-panel').forEach(p => p.classList.toggle('active', p.id === 'tab-' + tabId));
  renderTopProcessLine();
}
document.querySelectorAll('.nav-item').forEach(btn => {
  btn.onclick = () => switchTab(btn.dataset.tab);
});

// ---------------- SETUP & ONBOARDING ----------------
async function loadSetup() {
  const data = await api('/setup/status');
  STATE.setup = data;
  const env = data.environment;
  const cfg = data.config;
  const bs = data.browser_session;

  // Checklist
  const llmCfg = cfg.llm || cfg.minimax;
  const boundCount = Object.keys(bs.bound_db_urls || {}).length;
  const checks = [
    ['1. 运行环境', env.playwright_chromium_ok ? 'Chrome/Chromium 就绪' : '需安装浏览器', env.playwright_chromium_ok],
    ['2. 大模型 AI', llmCfg.api_key_configured ? `${llmCfg.provider} (${llmCfg.model})` : '未配置 API Key', llmCfg.api_key_configured],
    ['3. 持久化浏览器', bs.profile_exists ? T("已保存会话 · 已绑定 {count} 个机构入口", { count: studioLocale.number(boundCount) }) : '尚未登录机构', bs.profile_exists],
    ['4. 多数据库', T("{ready}/{total} 通道就绪", { ready: studioLocale.number(data.databases.filter(d => d.ready).length), total: studioLocale.number(data.databases.length) }), data.databases.filter(d => d.ready).length >= 5]
  ];
  $('onboarding-checklist').replaceChildren(...checks.map(([t, s, ok]) =>
    el('div', { class: 'check-tile ' + (ok ? 'done' : '') }, [
      el('div', { class: 't-title', text: T(t) }),
      el('div', { class: 't-sub', text: T(s) })
    ])
  ));
  renderTopProcessLine();

  // Presets
  $('cfg-preset').replaceChildren(...Object.entries(cfg.presets).map(([k, v]) => el('option', { value: k, text: v.label })));
  $('cfg-preset').value = cfg.institution.preset;
  $('cfg-entry').value = cfg.institution.entry || '';
  $('cfg-preset').onchange = () => {
    const p = cfg.presets[$('cfg-preset').value];
    if (p) $('cfg-entry').value = p.entry;
  };

  // Multi-LLM Provider Config
  const providers = cfg.llm_providers || {};
  if (!STATE.fetchedModels) STATE.fetchedModels = {};
  $('cfg-llm-provider').replaceChildren(...Object.entries(providers).map(([k, v]) => el('option', { value: k, text: v.label })));
  $('cfg-llm-provider').value = llmCfg.provider || 'minimax_cn';
  $('cfg-minimax-url').value = llmCfg.base_url || '';
  $('cfg-minimax-model').value = llmCfg.model || '';

  const syncModelSelectFromInput = () => {
    const sel = $('cfg-llm-model-select');
    if (!sel) return;
    const cur = ($('cfg-minimax-model').value || '').trim();
    const match = Array.from(sel.options).find(o => o.value !== '__custom__' && o.value === cur);
    sel.value = match ? cur : '__custom__';
  };

  const renderModelOptions = (pid, modelList = null, liveList = null) => {
    const pm = providers[pid] || {};
    const presets = pm.models || [];
    const cached = STATE.fetchedModels[pid];
    const list = modelList || (cached && cached.models) || presets;
    const liveSet = new Set(liveList || (cached && cached.live) || []);
    const merged = [];
    for (const m of [...list, ...presets]) {
      if (m && !merged.includes(m)) merged.push(m);
    }
    $('minimax-models').replaceChildren(...merged.map(m => el('option', { value: m })));
    const sel = $('cfg-llm-model-select');
    if (sel) {
      const opts = merged.map(m => el('option', {
        value: m,
        text: liveSet.has(m) ? `${m} · 在线可用` : `${m} (推荐预设)`
      }));
      opts.push(el('option', { value: '__custom__', text: '✏ 自定义填写模型名称...' }));
      sel.replaceChildren(...opts);
      syncModelSelectFromInput();
    }
  };

  const updateModelList = pid => {
    const pm = providers[pid];
    if (!pm) return;
    renderModelOptions(pid);
    const keyInfo = cfg.keys && cfg.keys[pm.key_name];
    $('cfg-minimax-key').placeholder = keyInfo && keyInfo.configured
      ? `已保存 ${pm.key_name} (${keyInfo.masked})，留空保留`
      : `粘贴 ${pm.label} 的 API Key`;
  };
  updateModelList($('cfg-llm-provider').value);

  if ($('cfg-llm-model-select')) {
    $('cfg-llm-model-select').onchange = () => {
      const v = $('cfg-llm-model-select').value;
      if (v === '__custom__') {
        $('cfg-minimax-model').focus();
        $('cfg-minimax-model').select?.();
      } else {
        $('cfg-minimax-model').value = v;
      }
    };
  }
  $('cfg-minimax-model').oninput = syncModelSelectFromInput;

  $('cfg-llm-provider').onchange = () => {
    const pid = $('cfg-llm-provider').value;
    const pm = providers[pid];
    if (pm) {
      $('cfg-minimax-url').value = pm.base_url;
      const cached = STATE.fetchedModels[pid];
      const firstModel = (cached && cached.models && cached.models[0]) || (pm.models && pm.models[0]) || '';
      $('cfg-minimax-model').value = firstModel;
      updateModelList(pid);
    }
  };

  if ($('btn-fetch-llm-models') && !$('btn-fetch-llm-models')._wired) {
    $('btn-fetch-llm-models')._wired = true;
    $('btn-fetch-llm-models').onclick = withBusyBtn($('btn-fetch-llm-models'), '⏳ 获取可用模型中...', async () => {
      try {
        const pid = $('cfg-llm-provider').value;
        const r = await api('/setup/llm-models', {
          method: 'POST',
          body: JSON.stringify({
            provider: pid,
            base_url: $('cfg-minimax-url').value.trim() || null,
            api_key: $('cfg-minimax-key').value.trim() || null
          })
        });
        STATE.fetchedModels[pid] = { models: r.models || [], live: r.live_models || [] };
        if (r.models && r.models.length && !$('cfg-minimax-model').value.trim()) {
          $('cfg-minimax-model').value = r.models[0];
        }
        renderModelOptions(pid, r.models || [], r.live_models || []);
        $('minimax-test-status').textContent = r.note || `已更新 ${r.models?.length || 0} 个可用模型选项`;
        toast(r.source === 'live' ? `已实时获取 ${r.live_models?.length || 0} 个在线模型！` : (r.note || '已加载预置推荐模型'));
      } catch (e) {
        $('minimax-test-status').textContent = '获取模型失败：' + e.message;
        toast(e.message, true);
      }
    });
  }
  if (cfg.onboarding.llm_verified || cfg.onboarding.minimax_verified) {
    $('minimax-test-status').textContent = `已验证连通：${llmCfg.provider} · ${llmCfg.model}`;
  }

  // Workspace & Keys
  const ALL_DB_KEYS = ['OPENALEX_API_KEY', 'NCBI_EMAIL', 'NCBI_API_KEY', 'UNPAYWALL_EMAIL', 'ELSEVIER_API_KEY', 'ELSEVIER_INST_TOKEN', 'WOS_EXPANDED_API_KEY', 'WOS_API_KEY'];
  $('cfg-workspace').value = cfg.workspace || '';
  for (const k of ALL_DB_KEYS) {
    const inp = $('key-' + k);
    const badge = $('badge-' + k);
    const info = cfg.keys[k];
    if (info && info.configured) {
      if (badge) {
        badge.textContent = `✅ 已配置 (${info.masked})`;
        badge.className = 'pill pill-ok';
      }
      if (inp) {
        if (k.endsWith('EMAIL')) inp.value = info.masked;
        else {
          inp.value = '';
          inp.placeholder = `✅ 已保存 (${info.masked})，留空保留或输入新值覆盖`;
        }
      }
    } else {
      if (badge) {
        badge.textContent = '未配置';
        badge.className = 'pill pill-muted';
      }
    }
  }

  $('browser-login-status').textContent = `${bs.status}：${bs.message || (bs.profile_exists ? '已有持久化会话记录，可直接检索或点击多标签打开' : '请点击上方按钮登录一次')}`;
  if ($('btn-open-novnc')) {
    $('btn-open-novnc').classList.toggle('hidden', !bs.novnc_available);
  }

  // 10-DB Matrix
  $('setup-db-matrix').replaceChildren(...data.databases.map(d =>
    el('tr', {}, [
      el('td', { text: d.name }),
      el('td', { text: d.channel === 'api' ? T('API 直连') : T('持久化浏览器') }),
      el('td', { text: d.api_key_configured ? T('✅ 已填 Key') : (d.free_no_key ? T('免密可用（可选 Key）') : T('未配置 Key')) }),
      el('td', { text: d.institution_bound ? T('已绑定机构代理 URL') : T('默认直连 URL') }),
      el('td', {}, [el('span', { class: 'pill ' + (d.ready ? 'pill-ok' : 'pill-warn'), text: d.ready ? T('就绪') : T('待登录/配Key') })]),
      el('td', {}, [el('button', { class: 'btn btn-sm btn-outline', text: T('在浏览器新标签打开'), onclick: () => launchLogin(d.db) })])
    ])
  ));

  $('status-pill').textContent = llmCfg.api_key_configured ? T('AI就绪 · {model}', { model: llmCfg.model }) : T('请先在设置填入大模型 Key');
  $('status-pill').className = 'pill ' + (llmCfg.api_key_configured ? 'pill-ok' : 'pill-warn');
}

async function launchLogin(db = null) {
  try {
    const r = await api('/setup/browser-login', { method: 'POST', body: JSON.stringify({ db }) });
    toast(r.message);
    if (r.status === 'LAUNCHING') pollBrowserLogin();
    else loadSetup();
  } catch (e) { toast(e.message, true); }
}

$('btn-sync-inst').onclick = async () => {
  try {
    const r = await api('/setup/sync-institution-links', { method: 'POST' });
    toast(r.message, !r.ok);
    loadSetup();
  } catch (e) { toast(e.message, true); }
};

function pollBrowserLogin() {
  clearInterval(STATE.pollTimer);
  STATE.pollTimer = setInterval(async () => {
    const s = await api('/setup/browser-status');
    $('browser-login-status').textContent = `${s.status}：${s.message}`;
    if (!s.running) {
      clearInterval(STATE.pollTimer);
      loadSetup();
    }
  }, 1500);
}

$('btn-refresh-setup').onclick = loadSetup;
$('btn-save-inst').onclick = async () => {
  try {
    await api('/setup/config', {
      method: 'POST',
      body: JSON.stringify({ institution_preset: $('cfg-preset').value, institution_entry: $('cfg-entry').value })
    });
    toast('机构设置已保存');
    loadSetup();
  } catch (e) { toast(e.message, true); }
};
$('btn-launch-login').onclick = () => launchLogin(null);

$('btn-save-minimax').onclick = async () => {
  try {
    const pid = $('cfg-llm-provider').value;
    const providers = STATE.setup?.config?.llm_providers || {};
    const keyName = (providers[pid] && providers[pid].key_name) || 'MINIMAX_API_KEY';
    const body = {
      llm_provider: pid,
      llm_base_url: $('cfg-minimax-url').value,
      llm_model: $('cfg-minimax-model').value
    };
    if ($('cfg-minimax-key').value.trim()) {
      body.secrets = { [keyName]: $('cfg-minimax-key').value.trim() };
    }
    await api('/setup/config', { method: 'POST', body: JSON.stringify(body) });
    $('cfg-minimax-key').value = '';
    toast('大模型配置已保存');
    loadSetup();
  } catch (e) { toast(e.message, true); }
};

$('btn-test-minimax').onclick = withBusyBtn($('btn-test-minimax'), '⏳ 正在连通测试大模型...', async () => {
  try {
    if ($('cfg-minimax-key').value.trim()) {
      await $('btn-save-minimax').onclick();
    }
    $('minimax-test-status').textContent = '正在测试大模型连通性...';
    const r = await api('/setup/test-llm', { method: 'POST' });
    $('minimax-test-status').textContent = `连通成功！平台 ${r.provider} · 模型 ${r.model} · 延迟 ${r.latency_ms}ms · 回复: ${r.reply}`;
    toast('大模型连通测试成功');
    loadSetup();
  } catch (e) {
    $('minimax-test-status').textContent = '测试失败：' + e.message;
    toast(e.message, true);
  }
});

$('btn-save-keys').onclick = async () => {
  try {
    const secrets = {};
    const keysList = ['OPENALEX_API_KEY', 'NCBI_EMAIL', 'NCBI_API_KEY', 'UNPAYWALL_EMAIL', 'ELSEVIER_API_KEY', 'ELSEVIER_INST_TOKEN', 'WOS_EXPANDED_API_KEY', 'WOS_API_KEY'];
    for (const k of keysList) {
      const val = $('key-' + k).value.trim();
      if (val) secrets[k] = val;
    }
    await api('/setup/config', { method: 'POST', body: JSON.stringify({ workspace: $('cfg-workspace').value, secrets }) });
    for (const k of keysList) {
      if (!k.endsWith('EMAIL')) $('key-' + k).value = '';
    }
    toast('设置与密钥已保存');
    loadSetup();
  } catch (e) { toast(e.message, true); }
};

$('btn-test-db-apis').onclick = withBusyBtn($('btn-test-db-apis'), '⏳ 正在逐一实测各数据库 API 连通性与密钥权限...', async () => {
  try {
    if (['OPENALEX_API_KEY', 'NCBI_API_KEY', 'UNPAYWALL_EMAIL', 'ELSEVIER_API_KEY', 'WOS_EXPANDED_API_KEY', 'WOS_API_KEY'].some(k => !$('key-' + k).value.includes('...') && $('key-' + k).value.trim())) {
      await $('btn-save-keys').onclick();
    }
    const r = await api('/setup/test-db-apis', { method: 'POST' });
    $('db-api-test-box').classList.remove('hidden');
    $('db-api-test-tbody').replaceChildren(...(r.results || []).map(it => {
      const pillCls = it.ok === true ? 'pill-ok' : (it.ok === false ? 'pill-err' : 'pill-muted');
      const pillTxt = it.ok === true ? '✅ 可用' : (it.ok === false ? '❌ 失败/无效' : '未填写');
      return el('tr', {}, [
        el('td', { text: `${it.label} (${it.key})` }),
        el('td', {}, [el('span', { class: 'pill ' + pillCls, text: pillTxt })]),
        el('td', { text: it.latency_ms != null ? `${it.latency_ms} ms` : '—' }),
        el('td', { text: it.detail || '' })
      ]);
    }));
    toast('数据库 API 密钥实测完成！');
  } catch (e) { toast(e.message, true); }
});

// ---------------- PROJECTS ----------------
async function loadProjects(selectId = null) {
  const data = await api('/projects');
  STATE.projects = data.projects;
  const sel = $('project-select');
  if (!STATE.projects.length) {
    sel.replaceChildren(el('option', { value: '', text: '-- 请先新建研究课题 --' }));
    STATE.activeProjectId = null;
    STATE.detail = null;
    $('query-cards').replaceChildren();
    $('search-db-cards').replaceChildren();
    $('dedup-metrics').replaceChildren();
    $('lib-tbody').replaceChildren();
    $('screen-list').replaceChildren();
    $('prisma-svg-wrap').innerHTML = '';
    $('ft-tbody').replaceChildren();
    $('ext-tbody').replaceChildren();
    return;
  }
  sel.replaceChildren(...STATE.projects.map(p => el('option', { value: p.id, text: `${p.title} (${p.id})` })));
  STATE.activeProjectId = selectId || (STATE.projects.find(p => p.id === STATE.activeProjectId)?.id) || STATE.projects[0].id;
  sel.value = STATE.activeProjectId;
  await loadProjectDetail();
}

$('project-select').onchange = async () => {
  STATE.activeProjectId = $('project-select').value;
  STATE.screenPage = 1;
  if (STATE.selectedScreenKeys) STATE.selectedScreenKeys.clear();
  STATE.liveStepByDb = {};
  try {
    if (typeof AUTO_SEARCH_TIMER !== 'undefined') clearInterval(AUTO_SEARCH_TIMER);
    if (typeof AI_SCREEN_TIMER !== 'undefined') clearInterval(AI_SCREEN_TIMER);
    if (typeof OA_BATCH_TIMER !== 'undefined') clearInterval(OA_BATCH_TIMER);
    if (typeof AI_EXT_BATCH_TIMER !== 'undefined') clearInterval(AI_EXT_BATCH_TIMER);
    hideGlobalTask();
  } catch (_) {}
  await loadProjectDetail();
};

$('btn-new-project').onclick = () => $('modal-new-project').classList.remove('hidden');
$('btn-cancel-modal').onclick = () => $('modal-new-project').classList.add('hidden');
$('btn-confirm-modal').onclick = async () => {
  try {
    const id = $('new-proj-id').value.trim();
    const title = $('new-proj-title').value.trim();
    const q = $('new-proj-q').value.trim();
    await api('/projects', { method: 'POST', body: JSON.stringify({ id, title: title || id, question: q }) });
    $('modal-new-project').classList.add('hidden');
    toast('课题创建成功');
    await loadProjects(id);
  } catch (e) { toast(e.message, true); }
};

function renderManageProjectsModal() {
  $('manage-projects-tbody').replaceChildren(...(STATE.projects || []).map(p =>
    el('tr', {}, [
      el('td', {}, [el('strong', { text: p.id }), el('div', { class: 'muted', style: 'margin:2px 0 0;', text: p.title || '' })]),
      el('td', { text: `原始 ${p.raw_count || 0} · 唯一 ${p.unique_count || 0} · 纳入 ${p.included_count || 0} · 提取 ${p.extracted_count || 0}` }),
      el('td', {}, [el('div', { class: 'btn-row' }, [
        el('button', {
          class: 'btn btn-sm btn-outline',
          text: p.id === STATE.activeProjectId ? '当前课题' : '切换',
          onclick: async () => {
            $('modal-manage-projects').classList.add('hidden');
            await loadProjects(p.id);
          }
        }),
        el('button', {
          class: 'btn btn-sm btn-outline',
          text: '重命名',
          onclick: async () => {
            const nt = prompt(`请输入课题 ${p.id} 的新标题：`, p.title || p.id);
            if (nt && nt.trim()) {
              await api(`/projects/${p.id}`, { method: 'PATCH', body: JSON.stringify({ title: nt.trim() }) });
              toast('课题名称已更新');
              await loadProjects(STATE.activeProjectId);
              renderManageProjectsModal();
            }
          }
        }),
        el('button', {
          class: 'btn btn-sm btn-danger',
          text: '删除',
          onclick: async () => {
            if (!confirm(`确定永久删除课题 "${p.id}" (${p.title}) 及其所有检索/筛选数据吗？此操作不可恢复。`)) return;
            try {
              await api(`/projects/${p.id}`, { method: 'DELETE' });
              toast(`已删除课题 ${p.id}`);
              if (STATE.activeProjectId === p.id) STATE.activeProjectId = null;
              await loadProjects();
              renderManageProjectsModal();
            } catch (e) { toast(e.message, true); }
          }
        })
      ])])
    ])
  ));
}

$('btn-manage-projects').onclick = async () => {
  await loadProjects(STATE.activeProjectId);
  renderManageProjectsModal();
  $('modal-manage-projects').classList.remove('hidden');
};
$('btn-close-manage').onclick = () => $('modal-manage-projects').classList.add('hidden');

async function loadProjectDetail() {
  if (!STATE.activeProjectId) return;
  const isNewProject = STATE.loadedProjectId !== STATE.activeProjectId;
  STATE.loadedProjectId = STATE.activeProjectId;
  if (isNewProject) {
    STATE.screenPage = 1;
    if (STATE.selectedScreenKeys) STATE.selectedScreenKeys.clear();
  }
  const d = await api('/projects/' + STATE.activeProjectId);
  STATE.detail = d;
  renderProtocol();
  renderQueries();
  renderSearchCards();
  renderDedupAndLibrary();
  renderScreening();
  renderFulltextAndStats();
  renderTopProcessLine();
}

function renderTopProcessLine() {
  const wrap = $('top-process-nodes');
  if (!wrap) return;
  const setup = STATE.setup;
  const env = setup?.environment || {};
  const llmCfg = setup?.config?.llm || setup?.config?.minimax || {};
  const bs = setup?.browser_session || {};

  const detail = STATE.detail || {};
  const proj = detail.project || {};
  const proto = proj.protocol || {};
  const queries = detail.queries || {};
  const qCnt = Object.values(queries).filter(x => (x && x.query ? String(x.query).trim() : '')).length;
  const srcObj = detail.sources || {};
  const srcCnt = Object.keys(srcObj).length;
  const rawTotal = detail.dedup_summary?.raw_total ?? Object.values(srcObj).reduce((acc, s) => acc + (s.count || 0), 0);
  const recs = detail.unique_records || [];
  const dedupDone = recs.length > 0 && Boolean(detail.dedup_summary?.updated_at);

  const scr = detail.screening || {};
  const decs = scr.decisions || {};
  const aiPreds = scr.ai_predictions || {};
  const ftMap = scr.fulltext_status || {};
  const humDone = Object.keys(decs).length;
  const included = recs.filter(r => decs[r.record_key]?.decision === 'include');
  const ftCnt = included.filter(r => ftMap[r.record_key]).length;

  const extRows = EXT_ROWS;
  const extKeySet = new Set(extRows.map(s => s.record_key).filter(Boolean));
  const extIncCnt = included.filter(r => extKeySet.has(r.record_key)).length;
  const trtSet = new Set();
  for (const row of extRows) {
    if (Array.isArray(row.arms) && row.arms.length >= 2) {
      row.arms.forEach(a => {
        const aname = String(a?.arm || a?.treatment || '').trim();
        if (aname) trtSet.add(aname);
      });
    } else {
      const t = (row.treatment_arm || row.intervention_detail || '').trim();
      const c = (row.control_arm || row.control_detail || '').trim();
      if (t) trtSet.add(t);
      if (c) trtSet.add(c);
    }
  }
  const hasMeta = Boolean(detail.analysis_latest);
  const hasNma = Boolean(detail.nma_latest);

  const s1 = (env.playwright_chromium_ok && llmCfg.api_key_configured) ? 'done'
    : (env.playwright_chromium_ok || llmCfg.api_key_configured || bs.profile_exists) ? 'partial' : 'pending';
  const s2 = (proto.population && proto.intervention_or_exposure && (proto.primary_outcomes || []).length) ? 'done'
    : (proj.question || proto.population || proto.intervention_or_exposure) ? 'partial' : 'pending';
  const s3 = qCnt >= 8 ? 'done' : qCnt > 0 ? 'partial' : 'pending';
  const s4 = srcCnt >= 2 || rawTotal > 0 ? (srcCnt >= 2 ? 'done' : 'partial') : 'pending';
  const s5 = dedupDone ? 'done' : (rawTotal > 0 ? 'partial' : 'pending');
  const s6 = (included.length > 0 && recs.length > 0 && humDone >= recs.length) ? 'done'
    : (included.length > 0 || humDone > 0 || Object.keys(aiPreds).length > 0) ? 'partial' : 'pending';
  const s7 = (included.length > 0 && ftCnt >= included.length) ? 'done' : ftCnt > 0 ? 'partial' : 'pending';
  const s8 = (extRows.length > 0 && (included.length === 0 || extIncCnt >= included.length)) ? 'done' : extRows.length > 0 ? 'partial' : 'pending';
  const s9 = hasMeta ? 'done' : extRows.length >= 2 ? 'partial' : 'pending';
  const s10 = hasNma ? 'done' : trtSet.size >= 3 ? 'partial' : 'pending';

  const cur = STATE.currentTab || document.querySelector('.nav-item.active')?.dataset.tab || 'setup';
  const nodes = [
    ['setup', '1', '初始化', s1, s1 === 'done' ? '已就绪' : (s1 === 'partial' ? '部分就绪' : '待配置')],
    ['protocol', '2', 'PICOS', s2, s2 === 'done' ? '方案完整' : (s2 === 'partial' ? '草稿中' : '待设计')],
    ['queries', '3', '多库检索式', s3, qCnt ? `${qCnt}库已设` : '待生成'],
    ['search', '4', '多库检索', s4, rawTotal ? `${srcCnt}库/${rawTotal}条` : '待检索'],
    ['dedup', '5', '智能去重', s5, dedupDone ? `${recs.length}唯一` : '待去重'],
    ['screen', '6', '初筛纳入', s6, included.length ? `纳入${included.length}篇` : (recs.length ? `待筛${recs.length}` : '待筛选')],
    ['fulltext', '7', '全文获取', s7, included.length ? `${ftCnt}/${included.length}全文` : '可传PDF'],
    ['extraction', '8', '数据提取', s8, extRows.length ? `已提${extRows.length}项` : '待提取'],
    ['meta', '9', '传统Meta', s9, hasMeta ? '已有结果' : (extRows.length >= 2 ? '可运行' : '待备数据')],
    ['nma', '10', '网状NMA', s10, hasNma ? '已有结果' : (trtSet.size >= 3 ? `${trtSet.size}方案` : '需≥3方案')]
  ];

  wrap.replaceChildren(...nodes.map(([id, num, lbl, st, sub]) =>
    el('button', {
      type: 'button',
      class: `pnode ${st}${cur === id ? ' current' : ''}`,
      title: `${num}. ${lbl}：${sub}（点击跳转）`,
      onclick: () => switchTab(id)
    }, [
      el('span', { class: 'pnode-dot', text: st === 'done' ? '✓' : num }),
      el('span', { class: 'pnode-lbl', text: lbl }),
      el('span', { class: 'pnode-sub', text: sub })
    ])
  ));
}

// ---------------- PROTOCOL & PICOS ----------------
function renderProtocol() {
  const proj = STATE.detail.project;
  const p = proj.protocol || {};
  $('proto-question').value = proj.question || '';
  $('proto-title').value = proj.title || '';
  $('proto-framework').value = proj.framework || p.framework || 'PICOS';
  $('proto-p').value = p.population || '';
  $('proto-i').value = p.intervention_or_exposure || '';
  $('proto-c').value = p.comparator || '';
  $('proto-o').value = (p.primary_outcomes || []).join('\n');
  $('proto-s').value = (p.study_designs || []).join('\n');
  $('proto-inc').value = (p.inclusion_criteria || []).join('\n');
  $('proto-exc').value = (p.exclusion_criteria || []).join('\n');
}

function collectProtocol() {
  const lines = id => $(id).value.split('\n').map(s => s.trim()).filter(Boolean);
  return {
    title: $('proto-title').value.trim(),
    framework: $('proto-framework').value,
    population: $('proto-p').value.trim(),
    intervention_or_exposure: $('proto-i').value.trim(),
    comparator: $('proto-c').value.trim(),
    primary_outcomes: lines('proto-o'),
    study_designs: lines('proto-s'),
    inclusion_criteria: lines('proto-inc'),
    exclusion_criteria: lines('proto-exc')
  };
}

$('btn-ai-picos').onclick = withBusyBtn($('btn-ai-picos'), '⏳ 生成 PICOS 中...', async () => {
  if (!STATE.activeProjectId) return toast('请先新建或选择一个研究课题', true);
  try {
    toast(`正在调用 ${activeModelName()} 分析研究问题并构建 PICOS...`);
    const res = await api(`/projects/${STATE.activeProjectId}/ai-picos`, {
      method: 'POST',
      body: JSON.stringify({ question: $('proto-question').value, framework: $('proto-framework').value })
    });
    if (res.title) $('proto-title').value = res.title;
    $('proto-p').value = res.population || '';
    $('proto-i').value = res.intervention_or_exposure || '';
    $('proto-c').value = res.comparator || '';
    $('proto-o').value = (res.primary_outcomes || []).concat(res.secondary_outcomes || []).join('\n');
    $('proto-s').value = (res.study_designs || []).join('\n');
    $('proto-inc').value = (res.inclusion_criteria || []).join('\n');
    $('proto-exc').value = (res.exclusion_criteria || []).join('\n');
    toast('PICOS 方案已生成，请核对后保存！');
  } catch (e) { toast(e.message, true); }
});

async function saveProto(approve = false) {
  if (!STATE.activeProjectId) return toast('请先选择课题', true);
  try {
    await api(`/projects/${STATE.activeProjectId}/protocol`, {
      method: 'POST',
      body: JSON.stringify({
        title: $('proto-title').value,
        question: $('proto-question').value,
        protocol: collectProtocol(),
        approve_by: approve ? 'Researcher' : null
      })
    });
    toast(approve ? '研究方案已确认批准' : '方案草案已保存');
    await loadProjects(STATE.activeProjectId);
  } catch (e) { toast(e.message, true); }
}
$('btn-save-protocol').onclick = () => saveProto(false);
$('btn-approve-protocol').onclick = () => saveProto(true);

// ---------------- 10-DB QUERIES ----------------
function renderQueries() {
  const qs = STATE.detail.queries || {};
  if (STATE.detail.press_notes) {
    $('press-notes-box').textContent = 'PRESS 专家建议：' + STATE.detail.press_notes;
    $('press-notes-box').classList.remove('hidden');
  } else {
    $('press-notes-box').classList.add('hidden');
  }

  $('query-cards').replaceChildren(...Object.entries(DB_META).map(([db, meta]) => {
    const qobj = qs[db] || {};
    const ta = el('textarea', { rows: '4', 'data-qdb': db });
    ta.value = qobj.query || '';
    const note = el('div', { class: 'muted', text: (qobj.notes || '') + (qobj.syntax_check ? ` · 语法检查: ${qobj.syntax_check}` : '') + (qobj.preflight_hits != null ? ` · PubMed 预检命中: ${qobj.preflight_hits} 篇` : '') });
    const btns = [el('button', { class: 'btn btn-sm btn-outline', text: '复制检索式', onclick: () => { navigator.clipboard.writeText(ta.value); toast('已复制 ' + meta.name + ' 检索式'); } })];
    if (db === 'pubmed') {
      btns.push(el('button', {
        class: 'btn btn-sm btn-primary',
        text: 'PubMed 实时预检命中数',
        onclick: async () => {
          try {
            const r = await api(`/projects/${STATE.activeProjectId}/preflight/pubmed`, { method: 'POST', body: JSON.stringify({ query: ta.value }) });
            toast(`PubMed 预检命中 ${r.hits} 篇`);
            await loadProjectDetail();
          } catch (e) { toast(e.message, true); }
        }
      }));
    }
    return el('div', { class: 'card' }, [
      el('div', { class: 'db-card-head' }, [el('span', { class: 'db-card-title', text: meta.name }), el('span', { class: 'pill pill-muted', text: meta.mode })]),
      ta,
      note,
      el('div', { class: 'btn-row', style: 'margin-top:8px;' }, btns)
    ]);
  }));
}

$('btn-ai-queries').onclick = withBusyBtn($('btn-ai-queries'), '⏳ 生成多库检索式中...', async () => {
  if (!STATE.activeProjectId) return toast('请先选择课题', true);
  try {
    toast(`正在调用 ${activeModelName()} 并行生成多库专属检索式...`);
    await api(`/projects/${STATE.activeProjectId}/ai-queries`, { method: 'POST', body: JSON.stringify({}) });
    toast('多库专属检索式已生成！');
    await loadProjectDetail();
  } catch (e) { toast(e.message, true); }
});

$('btn-save-queries').onclick = async () => {
  const queries = {};
  document.querySelectorAll('textarea[data-qdb]').forEach(ta => {
    queries[ta.dataset.qdb] = { query: ta.value };
  });
  try {
    await api(`/projects/${STATE.activeProjectId}/queries`, { method: 'POST', body: JSON.stringify({ queries }) });
    toast('检索式已保存');
    await loadProjectDetail();
  } catch (e) { toast(e.message, true); }
};

// ---------------- 10-DB SEARCH & IMPORT ----------------
function renderSearchCards() {
  const impSel = $('import-db-select');
  impSel.replaceChildren(...Object.entries(DB_META).map(([k, v]) => el('option', { value: k, text: v.name })));

  const srcs = STATE.detail.sources || {};
  const qs = STATE.detail.queries || {};
  const channels = (STATE.setup?.config?.db_channels) || {};
  const boundUrls = (STATE.setup?.browser_session?.bound_db_urls) || {};

  $('search-db-cards').replaceChildren(...Object.entries(DB_META).map(([db, meta]) => {
    const s = srcs[db] || {};
    const qText = (qs[db] && qs[db].query) || '';
    const chSel = el('select', { style: 'width:auto;' }, meta.chOpts.map(c => el('option', { value: c, text: c === 'api' ? 'API 直连' : '持久化浏览器自动检索' })));
    chSel.value = channels[db] || meta.chOpts[0];

    const instNote = chSel.value === 'api'
      ? (db === 'pubmed' || db === 'openalex' || db === 'europepmc' || db === 'crossref' ? '免费开放接口' : '使用机构API密钥')
      : (boundUrls[db] ? '已绑定机构 WebVPN 入口' : '使用持久化浏览器会话');
    const stepInfo = (STATE.liveStepByDb || {})[db];
    const relaxTag = s.broadened ? ` · 🔄 自动放宽(${s.original_hits ?? 0}→${s.hits ?? '—'})` : '';
    const cardText = s.count != null
      ? `✅ 已入库 ${s.count} 篇（原始命中 ${s.hits ?? '—'} · ${s.channel}${relaxTag}）`
      : (stepInfo ? `[${stepInfo.status}] ${stepInfo.detail}` : `尚未检索（${instNote}）`);
    const statusLine = el('div', { class: 'status-box', text: cardText, title: s.used_query ? `实际检索式: ${s.used_query}` : '' });

    const stopBtn = el('button', {
      class: 'btn btn-danger btn-sm hidden',
      text: '中断',
      onclick: async () => {
        await api(`/projects/${STATE.activeProjectId}/browser-job/${db}/cancel`, { method: 'POST' });
        toast(`已中断 ${meta.name} 并关闭浏览器标签页`);
      }
    });

    const runBtn = el('button', {
      class: 'btn btn-primary btn-sm',
      text: chSel.value === 'api' ? '一键 API 检索' : '拟人慢速自动检索',
      onclick: async () => {
        try {
          if (!qText.trim()) return toast('请先在「第 3 步：检索式工坊」填写检索式（或点右侧「手动接管」）', true);
          const gTask = showGlobalTask(`正在检索 ${meta.name} (${chSel.value})`, null, async () => {
            if (chSel.value === 'browser') await api(`/projects/${STATE.activeProjectId}/browser-job/${db}/cancel`, { method: 'POST', background: true });
          });
          toast(`正在启动 ${meta.name} (${chSel.value})...`);
          const res = await api(`/projects/${STATE.activeProjectId}/search/${db}`, {
            method: 'POST',
            body: JSON.stringify({ query: qText, channel: chSel.value, max_records: 2000, manual_assist: false })
          });
          if (res.mode === 'api') {
            hideGlobalTask();
            if (res.broadened) {
              toast(`${meta.name} 原检索式仅命中 ${res.original_hits ?? 0} 篇，已自动放宽 P+I 召回 ${res.count} 篇（总命中 ${res.hits}）`);
            } else {
              toast(`${meta.name} API 检索完成：获取 ${res.count} 篇（命中 ${res.hits}）`);
            }
            await loadProjectDetail();
          } else {
            statusLine.textContent = res.message;
            stopBtn.classList.remove('hidden');
            const timer = setInterval(async () => {
              const j = await api(`/projects/${STATE.activeProjectId}/browser-job/${db}`, { background: true });
              statusLine.textContent = j.message || j.status;
              if (gTask) gTask.update(j.message || `${meta.name} 运行中...`);
              if (j.status !== 'RUNNING') {
                clearInterval(timer);
                stopBtn.classList.add('hidden');
                hideGlobalTask();
                toast(j.message || `${meta.name} 结束 (${j.status})`, j.status !== 'DONE');
                await loadProjectDetail();
              }
            }, 1500);
          }
        } catch (e) { hideGlobalTask(); toast(e.message, true); }
      }
    });
    const relaxBtn = ['pubmed', 'openalex', 'europepmc', 'clinicaltrials'].includes(db) ? el('button', {
      class: 'btn btn-outline btn-sm' + (chSel.value === 'api' ? '' : ' hidden'),
      text: '⚡ P+I 放宽重检',
      title: '去掉研究类型、对照/结局或年代限制，仅保留核心 P+I 提高召回率',
      onclick: async () => {
        try {
          if (!qText.trim()) return toast('请先在「第 3 步：检索式工坊」填写检索式', true);
          const gTask = showGlobalTask(`正在对 ${meta.name} 执行 P+I 放宽重检...`);
          toast(`正在对 ${meta.name} 执行 P+I 放宽重检...`);
          const res = await api(`/projects/${STATE.activeProjectId}/search/${db}`, {
            method: 'POST',
            body: JSON.stringify({ query: qText, channel: 'api', max_records: 2000, manual_assist: false, relax_only: true })
          });
          hideGlobalTask();
          toast(`${meta.name} P+I 放宽重检完成：获取 ${res.count} 篇（总命中 ${res.hits}）`);
          await loadProjectDetail();
        } catch (e) { hideGlobalTask(); toast(e.message, true); }
      }
    }) : null;
    chSel.onchange = () => {
      runBtn.textContent = chSel.value === 'api' ? '一键 API 检索' : '拟人慢速自动检索';
      if (relaxBtn) relaxBtn.classList.toggle('hidden', chSel.value !== 'api');
    };

    const btnRow = [runBtn];
    if (relaxBtn) btnRow.push(relaxBtn);
    if (meta.chOpts.includes('browser')) {
      btnRow.push(el('button', {
        class: 'btn btn-outline btn-sm',
        text: '手动接管并自动捕获导出',
        onclick: async () => {
          try {
            const gTask = showGlobalTask(`人工接管 ${meta.name}（等待浏览器导出）`, null, async () => {
              await api(`/projects/${STATE.activeProjectId}/browser-job/${db}/cancel`, { method: 'POST' });
            });
            const res = await api(`/projects/${STATE.activeProjectId}/search/${db}`, {
              method: 'POST',
              body: JSON.stringify({ query: qText, channel: 'browser', manual_assist: true })
            });
            statusLine.textContent = res.message;
            stopBtn.classList.remove('hidden');
            const timer = setInterval(async () => {
              const j = await api(`/projects/${STATE.activeProjectId}/browser-job/${db}`);
              statusLine.textContent = j.message || j.status;
              if (gTask) gTask.update(j.message || `等待 ${meta.name} 手动导出...`);
              if (j.status !== 'RUNNING') {
                clearInterval(timer);
                stopBtn.classList.add('hidden');
                hideGlobalTask();
                await loadProjectDetail();
              }
            }, 2000);
          } catch (e) { hideGlobalTask(); toast(e.message, true); }
        }
      }));
      btnRow.push(stopBtn);
    }

    return el('div', { class: 'card' }, [
      el('div', { class: 'db-card-head' }, [
        el('span', { class: 'db-card-title', text: meta.name }),
        chSel
      ]),
      el('div', { class: 'muted', text: qText ? ('检索式: ' + qText.slice(0, 110) + (qText.length > 110 ? '...' : '')) : '未填写检索式（浏览器模式下可打开网页手动输入）' }),
      el('div', { class: 'muted', style: 'font-size:12px;', text: '兜底方案: ' + (meta.recovery || '') }),
      statusLine,
      el('div', { class: 'btn-row', style: 'margin-top:10px;' }, btnRow)
    ]);
  }));
}

$('btn-upload-import').onclick = async () => {
  if (!STATE.activeProjectId) return toast('请先选择课题', true);
  const files = $('import-file-input').files;
  if (!files || !files.length) return toast('请先选择要导入的题录文件', true);
  const db = $('import-db-select').value;
  try {
    let totalAdded = 0;
    for (const f of files) {
      const fd = new FormData();
      fd.append('file', f);
      fd.append('append', 'true');
      const r = await api(`/projects/${STATE.activeProjectId}/import/${db}`, { method: 'POST', body: fd });
      totalAdded += r.added;
    }
    toast(`导入完成，共解析入库 ${totalAdded} 篇题录！`);
    $('import-file-input').value = '';
    await loadProjectDetail();
  } catch (e) { toast(e.message, true); }
};

let AUTO_SEARCH_TIMER = null;

$('btn-auto-search-cancel').onclick = async () => {
  if (!STATE.activeProjectId) return;
  try {
    await api(`/projects/${STATE.activeProjectId}/auto-search-cancel`, { method: 'POST' });
    $('auto-all-msg').textContent = '已触发中断信号，正在关闭活跃浏览器标签页并保存已完成结果...';
    toast('已发送中断检索指令');
  } catch (e) { toast(e.message, true); }
};

$('btn-auto-search-all').onclick = async () => {
  if (!STATE.activeProjectId) return toast('请先新建或选择一个研究课题', true);
  try {
    STATE.liveStepByDb = {};
    const r = await api(`/projects/${STATE.activeProjectId}/auto-search-all`, { method: 'POST' });
    $('auto-all-status-box').classList.remove('hidden');
    $('btn-auto-search-cancel').classList.remove('hidden');
    $('auto-all-progress').style.width = '4%';
    $('auto-all-msg').textContent = r.message || '正在运行...';
    const gTask = showGlobalTask('多库全自动检索运行中...', 4, () => $('btn-auto-search-cancel').onclick());
    toast('已启动全自动多库检索流水线（每完成 1 个站点将实时刷新下方卡片）');
    let prevStepCount = 0;
    clearInterval(AUTO_SEARCH_TIMER);
    AUTO_SEARCH_TIMER = setInterval(async () => {
      const s = await api(`/projects/${STATE.activeProjectId}/auto-search-status`, { background: true });
      const totalDbs = Math.max(s.total || 15, (s.steps || []).length);
      const rawPct = Math.round(((s.done || (s.steps || []).length) / totalDbs) * 100);
      const pct = s.status === 'RUNNING' ? Math.min(95, Math.max(4, rawPct)) : 100;
      $('auto-all-progress').style.width = `${Math.max(4, pct)}%`;
      $('auto-all-msg').textContent = s.message || s.status;
      if (gTask) gTask.update(`全自动检索 ${s.done || (s.steps || []).length}/${totalDbs}：${s.message || s.status}`, pct);
      if (s.steps && s.steps.length) {
        for (const st of s.steps) STATE.liveStepByDb[st.db] = st;
        const tbl = el('table', {}, [
          el('thead', {}, [el('tr', {}, [el('th', { text: '数据库' }), el('th', { text: '状态' }), el('th', { text: '结果说明' }), el('th', { text: '解决方案/替代建议' })])]),
          el('tbody', {}, s.steps.map(st => el('tr', {}, [
            el('td', { text: st.db }),
            el('td', { text: st.status }),
            el('td', { text: st.detail }),
            el('td', { text: st.recovery || '—' })
          ])))
        ]);
        $('auto-all-steps').replaceChildren(tbl);
        if (s.steps.length > prevStepCount && s.status === 'RUNNING') {
          prevStepCount = s.steps.length;
          try {
            STATE.detail = await api('/projects/' + STATE.activeProjectId);
            renderSearchCards();
            renderDedupAndLibrary();
          } catch (_) {}
        }
      }
      if (s.status !== 'RUNNING') {
        clearInterval(AUTO_SEARCH_TIMER);
        $('btn-auto-search-cancel').classList.add('hidden');
        hideGlobalTask();
        await loadProjectDetail();
      }
    }, 1500);
  } catch (e) { hideGlobalTask(); toast(e.message, true); }
};

// ---------------- DEDUP & LIBRARY ----------------
function renderDedupAndLibrary() {
  const ds = STATE.detail.dedup_summary || {};
  const recs = STATE.detail.unique_records || [];
  const pid = STATE.activeProjectId;
  $('link-export-ris').href = `/api/projects/${pid}/export-citations?fmt=ris`;
  $('link-export-bib').href = `/api/projects/${pid}/export-citations?fmt=bib`;
  $('link-export-csv').href = `/api/projects/${pid}/export-citations?fmt=csv`;

  const metrics = [
    ['原始检索总计', ds.raw_total ?? 0],
    ['去重移除重复', ds.duplicates_removed ?? 0],
    ['去重后唯一文献', ds.unique_total ?? 0],
    ['已覆盖数据库数', Object.keys(ds.per_db_counts || STATE.detail.sources || {}).length]
  ];
  $('dedup-metrics').replaceChildren(...metrics.map(([l, v]) =>
    el('div', { class: 'metric-card' }, [el('div', { class: 'm-lbl', text: l }), el('div', { class: 'm-val', text: String(v) })])
  ));

  const q = ($('lib-search').value || '').toLowerCase();
  const filtered = recs.filter(r => !q || (r.title + ' ' + r.authors + ' ' + r.doi + ' ' + r.source_databases).toLowerCase().includes(q));
  $('lib-tbody').replaceChildren(...filtered.slice(0, 150).map(r =>
    el('tr', {}, [
      el('td', { text: r.year || '—' }),
      el('td', {}, [el('strong', { text: r.title }), el('div', { class: 'muted', text: r.journal || '' })]),
      el('td', { text: (r.authors || '').slice(0, 50) }),
      el('td', { text: r.source_databases || r.database || '' }),
      el('td', { text: [r.doi, r.pmid].filter(Boolean).join(' / ') || '—' }),
      el('td', { text: (r.abstract || '').trim() ? '有摘要' : '缺摘要' })
    ])
  ));
}

$('lib-search').oninput = () => STATE.detail && renderDedupAndLibrary();
$('btn-run-dedup').onclick = withBusyBtn($('btn-run-dedup'), '⏳ 正在跨库去重合并...', async () => {
  try {
    const r = await api(`/projects/${STATE.activeProjectId}/dedup`, { method: 'POST' });
    toast(`去重完成：原始 ${r.raw_total} 篇 -> 唯一 ${r.unique_count} 篇（移除重复 ${r.duplicates_removed} 篇）`);
    await loadProjectDetail();
  } catch (e) { toast(e.message, true); }
});

// ---------------- SCREENING & PRISMA (PAGINATED 1000+ SCALE + CLEAR HUMAN/AI UX) ----------------
function updateSelectionCountUI() {
  const c = $('screen-selected-count');
  if (c) c.textContent = `已选 ${STATE.selectedScreenKeys.size} 篇`;
}

function renderPagerBar(containerId, page, totalPages, totalItems, startIdx, endIdx, onPageChange) {
  const box = $(containerId);
  if (!box) return;
  if (!totalItems) {
    box.replaceChildren(el('span', { class: 'muted', style: 'margin:0;', text: '当前筛选条件下暂无符合条件的文献' }));
    return;
  }
  const pageInp = el('input', { type: 'number', min: '1', max: String(totalPages), value: String(page), style: 'width:62px;padding:4px 6px;text-align:center;' });
  const goPage = () => {
    const v = Math.max(1, Math.min(totalPages, parseInt(pageInp.value || '1', 10) || 1));
    onPageChange(v);
  };
  pageInp.onkeydown = e => { if (e.key === 'Enter') goPage(); };

  const mkNav = (txt, target, disabled) => {
    const b = el('button', { class: 'btn btn-sm btn-outline', text: txt, onclick: () => onPageChange(target) });
    if (disabled) b.disabled = true;
    return b;
  };
  box.replaceChildren(
    el('span', { text: `共 ${totalItems} 篇 · 当前显示第 ${startIdx + 1}–${endIdx} 条（第 ${page} / ${totalPages} 页）` }),
    el('div', { class: 'btn-row' }, [
      mkNav('« 首页', 1, page <= 1),
      mkNav('‹ 上一页', page - 1, page <= 1),
      pageInp,
      el('button', { class: 'btn btn-sm btn-outline', text: '跳转', onclick: goPage }),
      mkNav('下一页 ›', page + 1, page >= totalPages),
      mkNav('末页 »', totalPages, page >= totalPages)
    ])
  );
}

function renderScreening() {
  const recs = STATE.detail.unique_records || [];
  const scr = STATE.detail.screening || {};
  const decs = scr.decisions || {};
  const ais = scr.ai_predictions || {};
  const ftMap = scr.fulltext_status || {};
  const flt = $('screen-filter').value || 'all';
  const sortMode = $('screen-sort')?.value || 'default';
  const qText = ($('screen-search')?.value || '').trim().toLowerCase();
  const pageSize = Math.max(10, parseInt($('screen-show-limit')?.value || '50', 10));

  let aiInc = 0, aiUnc = 0, aiExc = 0, humInc = 0, humUnc = 0, humExc = 0, pendingHum = 0;
  let unconfirmedAiExcHi = 0, unconfirmedAiIncHi = 0;
  for (const r of recs) {
    const rk = r.record_key;
    const ai = ais[rk];
    const hd = decs[rk]?.decision;
    if (ai) {
      if (ai.decision === 'include') aiInc++;
      else if (ai.decision === 'exclude') aiExc++;
      else aiUnc++;
    }
    if (hd === 'include') humInc++;
    else if (hd === 'exclude') humExc++;
    else if (hd === 'uncertain') humUnc++;
    else {
      pendingHum++;
      if (ai && ai.decision === 'exclude' && (ai.confidence ?? 0.5) >= 0.85) unconfirmedAiExcHi++;
      if (ai && ai.decision === 'include' && (ai.confidence ?? 0.5) >= 0.8) unconfirmedAiIncHi++;
    }
  }
  const humDone = humInc + humUnc + humExc;
  const aiTotal = aiInc + aiUnc + aiExc;
  const aiUnpred = Math.max(0, recs.length - aiTotal);

  if ($('screen-summary-bar')) {
    $('screen-summary-bar').replaceChildren(
      ...[
        ['去重总文献', recs.length],
        [`AI 已预测 (${recs.length ? Math.round(aiTotal / recs.length * 100) : 0}%)`, `${aiTotal} (纳 ${aiInc} · 疑 ${aiUnc} · 排 ${aiExc})`],
        ['待人工最终确认', `${pendingHum} 篇（已确认 ${humDone}）`],
        ['最终纳入全文队列', `${humInc} 篇（已获全文 ${Object.keys(ftMap).length}）`]
      ].map(([l, v]) => el('div', { class: 'metric-card' }, [el('div', { class: 'm-lbl', text: l }), el('div', { class: 'm-val', style: 'font-size:15.5px;', text: String(v) })]))
    );
  }

  // Banner linking directly to Step 7 once any studies are included
  const banner = $('screen-included-banner');
  if (banner) {
    if (humInc > 0) {
      const ftRetrieved = recs.filter(r => decs[r.record_key]?.decision === 'include' && ftMap[r.record_key]).length;
      banner.classList.remove('hidden');
      banner.replaceChildren(
        el('span', { text: `✅ 已确认纳入 ${humInc} 篇研究进入下一步评估（已获取全文 ${ftRetrieved} 篇，待获取 ${humInc - ftRetrieved} 篇）` }),
        el('button', { class: 'btn btn-sm btn-success', text: '前往第 7 步：全文获取与 PDF 上传 →', onclick: () => switchTab('fulltext') })
      );
    } else {
      banner.classList.add('hidden');
    }
  }

  // Quick status filter chips with live counts
  const chipSpecs = [
    ['all', `全部 (${recs.length})`],
    ['pending_human', `⏳ 待人工确认 (${pendingHum})`],
    ['ai_include', `🤖 AI推荐纳入 (${aiInc})`],
    ['ai_uncertain', `🤖 AI待定 (${aiUnc})`],
    ['ai_exclude', `🤖 AI建议排除 (${aiExc})`],
    ['ai_unpredicted', `未AI预测 (${aiUnpred})`],
    ['include', `✅ 已纳入 (${humInc})`],
    ['uncertain', `❓ 已待定 (${humUnc})`],
    ['exclude', `❌ 已排除 (${humExc})`]
  ];
  if ($('screen-chip-bar')) {
    $('screen-chip-bar').replaceChildren(...chipSpecs.map(([val, label]) =>
      el('button', {
        class: 'chip-btn ' + (flt === val ? 'active' : ''),
        text: label,
        onclick: () => {
          $('screen-filter').value = val;
          STATE.screenPage = 1;
          renderScreening();
        }
      })
    ));
  }

  let shown = recs.filter(r => {
    const d = decs[r.record_key]?.decision;
    const aiObj = ais[r.record_key];
    const ai = aiObj?.decision;
    if (flt === 'pending_human' || flt === 'unreviewed') { if (d) return false; }
    else if (flt === 'ai_include') { if (ai !== 'include') return false; }
    else if (flt === 'ai_uncertain') { if (ai !== 'uncertain') return false; }
    else if (flt === 'ai_exclude') { if (ai !== 'exclude') return false; }
    else if (flt === 'ai_unpredicted') { if (ai) return false; }
    else if (flt !== 'all') { if (d !== flt) return false; }

    if (qText) {
      const hay = `${r.title || ''} ${r.authors || ''} ${r.journal || ''} ${r.abstract || ''} ${r.doi || ''} ${aiObj?.reason || ''}`.toLowerCase();
      if (!hay.includes(qText)) return false;
    }
    return true;
  });

  if (sortMode === 'ai_include_first') {
    const rank = d => d === 'include' ? 0 : (d === 'uncertain' ? 1 : (d === 'exclude' ? 3 : 2));
    shown = [...shown].sort((a, b) => (rank(ais[a.record_key]?.decision) - rank(ais[b.record_key]?.decision)) || ((ais[b.record_key]?.confidence ?? 0) - (ais[a.record_key]?.confidence ?? 0)));
  } else if (sortMode === 'ai_conf_desc') {
    shown = [...shown].sort((a, b) => (ais[b.record_key]?.confidence ?? -1) - (ais[a.record_key]?.confidence ?? -1));
  } else if (sortMode === 'year_desc') {
    shown = [...shown].sort((a, b) => (parseInt(b.year || '0', 10) || 0) - (parseInt(a.year || '0', 10) || 0));
  } else if (sortMode === 'abstract_first') {
    shown = [...shown].sort((a, b) => ((b.abstract || '').trim() ? 1 : 0) - ((a.abstract || '').trim() ? 1 : 0));
  }

  const totalPages = Math.max(1, Math.ceil(shown.length / pageSize));
  STATE.screenPage = Math.max(1, Math.min(totalPages, STATE.screenPage || 1));
  const startIdx = (STATE.screenPage - 1) * pageSize;
  const endIdx = Math.min(shown.length, startIdx + pageSize);
  const sliced = shown.slice(startIdx, endIdx);
  STATE.lastRenderedScreen = sliced;
  updateSelectionCountUI();

  const pageUnconfirmedAi = sliced.filter(r => !decs[r.record_key]?.decision && ais[r.record_key]).length;
  if ($('btn-adopt-ai-exclude-hi')) $('btn-adopt-ai-exclude-hi').textContent = `⚡ 采纳未确认高把握 AI「排除」(≥0.85) [${unconfirmedAiExcHi}]`;
  if ($('btn-adopt-ai-include')) $('btn-adopt-ai-include').textContent = `⚡ 采纳未确认高把握 AI「纳入」(≥0.80) [${unconfirmedAiIncHi}]`;
  if ($('btn-adopt-ai-shown')) $('btn-adopt-ai-shown').textContent = `⚡ 采纳本页未确认 AI 建议 [${pageUnconfirmedAi}]`;

  const onPageChange = newPage => {
    STATE.screenPage = newPage;
    renderScreening();
    $('screen-pager-top')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };
  renderPagerBar('screen-pager-top', STATE.screenPage, totalPages, shown.length, startIdx, endIdx, onPageChange);
  renderPagerBar('screen-pager-bottom', STATE.screenPage, totalPages, shown.length, startIdx, endIdx, onPageChange);

  $('screen-list').replaceChildren(...sliced.map((r, i) => {
    const seqNo = startIdx + i + 1;
    const ai = ais[r.record_key];
    const hum = decs[r.record_key];
    const cb = el('input', { type: 'checkbox' });
    cb.checked = STATE.selectedScreenKeys.has(r.record_key);
    cb.onchange = () => {
      if (cb.checked) STATE.selectedScreenKeys.add(r.record_key);
      else STATE.selectedScreenKeys.delete(r.record_key);
      updateSelectionCountUI();
    };
    const humPill = hum?.decision === 'include'
      ? el('span', { class: 'pill pill-ok', text: '人工决策：✅ 已纳入' })
      : hum?.decision === 'exclude'
        ? el('span', { class: 'pill pill-err', text: '人工决策：❌ 已排除' })
        : hum?.decision === 'uncertain'
          ? el('span', { class: 'pill pill-warn', text: '人工决策：❓ 待定复核' })
          : el('span', { class: 'pill pill-muted', text: '人工决策：⏳ 待确认' });

    const titleEl = el('h3', { style: 'flex:1;', text: `#${seqNo} ${r.year ? '[' + r.year + '] ' : ''}${r.title}` });
    const headRow = el('div', { class: 'screen-item-head' }, [cb, titleEl, humPill]);

    const children = [
      headRow,
      el('div', { class: 'muted', text: `${r.authors || '未知作者'} · ${r.journal || ''} · 来源: ${r.source_databases || r.database}${r.doi ? ' · DOI: ' + r.doi : ''}` }),
      el('div', { style: 'font-size:13px;line-height:1.55;margin:8px 0;color:#334155;', text: r.abstract || '（该题录暂无摘要，建议标为待定或调取原文确认）' })
    ];
    if (ai) {
      const decCn = ai.decision === 'include' ? '✅ AI建议纳入' : (ai.decision === 'exclude' ? '❌ AI建议排除' : '❓ AI建议待定');
      children.push(el('div', { class: 'ai-badge', text: `${decCn} (${ai.model || activeModelName()} · 把握度 ${ai.confidence ?? '—'})：${ai.reason}${ai.quote ? ' | 原文引句: "' + ai.quote + '"' : ''}` }));
    } else {
      children.push(el('div', { class: 'status-box', style: 'margin:6px 0;', text: '⏳ 尚未执行 AI 预测（点击右上角「启动 AI 批量预测」自动补充）' }));
    }
    const mkBtn = (label, val, cls) => el('button', {
      class: 'btn btn-sm ' + (hum?.decision === val ? cls : 'btn-outline'),
      text: label + (hum?.decision === val ? ' ✓' : ''),
      onclick: async () => {
        try {
          await api(`/projects/${STATE.activeProjectId}/screen`, {
            method: 'POST',
            body: JSON.stringify({ decisions: [{ record_key: r.record_key, decision: val, reason: ai?.reason || '人工确认' }] })
          });
          toast(val === 'include' ? '已纳入，可在第 7 步获取全文与提取数据' : (val === 'exclude' ? '已标记排除' : '已标记待定'));
          await loadProjectDetail();
        } catch (e) { toast(e.message, true); }
      }
    });
    children.push(el('div', { class: 'btn-row' }, [
      mkBtn('✅ 纳入（入全文队列）', 'include', 'btn-success'),
      mkBtn('❓ 待定（需核查）', 'uncertain', 'btn-primary'),
      mkBtn('❌ 排除', 'exclude', 'btn-danger')
    ]));
    const cardCls = ['screen-item'];
    if (hum?.decision) cardCls.push('dec-' + hum.decision);
    else if (ai?.decision === 'include') cardCls.push('ai-include');
    return el('div', { class: cardCls.join(' ') }, children);
  }));

  // Render PRISMA SVG
  fetch(`/api/projects/${STATE.activeProjectId}/prisma-svg`).then(r => r.text()).then(svg => {
    $('prisma-svg-wrap').innerHTML = svg;
  });
}

$('screen-filter').onchange = () => { STATE.screenPage = 1; if (STATE.detail) renderScreening(); };
if ($('screen-sort')) $('screen-sort').onchange = () => { STATE.screenPage = 1; if (STATE.detail) renderScreening(); };
if ($('screen-search')) $('screen-search').oninput = () => { STATE.screenPage = 1; if (STATE.detail) renderScreening(); };
if ($('screen-show-limit')) $('screen-show-limit').onchange = () => { STATE.screenPage = 1; if (STATE.detail) renderScreening(); };

$('btn-sel-all-screen').onclick = () => {
  for (const r of STATE.lastRenderedScreen || []) STATE.selectedScreenKeys.add(r.record_key);
  renderScreening();
};
$('btn-sel-none-screen').onclick = () => {
  STATE.selectedScreenKeys.clear();
  renderScreening();
};

async function applyBulkScreen(decision, targetKeys = null) {
  const keys = targetKeys || Array.from(STATE.selectedScreenKeys);
  if (!keys.length) return toast('请先勾选至少一篇文献', true);
  const ais = (STATE.detail?.screening?.ai_predictions) || {};
  const decisions = keys.map(rk => ({
    record_key: rk,
    decision,
    reason: ais[rk]?.reason || '人工批量确认'
  }));
  try {
    await api(`/projects/${STATE.activeProjectId}/screen`, { method: 'POST', body: JSON.stringify({ decisions }) });
    STATE.selectedScreenKeys.clear();
    toast(`已批量更新 ${decisions.length} 篇决策为 [${decision}]`);
    await loadProjectDetail();
  } catch (e) { toast(e.message, true); }
}

$('btn-bulk-inc').onclick = () => applyBulkScreen('include');
$('btn-bulk-exc').onclick = () => applyBulkScreen('exclude');
$('btn-bulk-unc').onclick = () => applyBulkScreen('uncertain');

$('btn-adopt-ai-exclude-hi').onclick = async () => {
  const ais = (STATE.detail?.screening?.ai_predictions) || {};
  const decs = (STATE.detail?.screening?.decisions) || {};
  const keys = Object.entries(ais)
    .filter(([rk, v]) => !decs[rk]?.decision && v.decision === 'exclude' && (v.confidence ?? 0.5) >= 0.85)
    .map(([rk]) => rk);
  if (!keys.length) return toast('当前没有尚未人工确认的高把握度(≥0.85) AI「建议排除」文献');
  if (!confirm(`确定仅针对尚未人工确认的 ${keys.length} 篇高把握度 AI「排除」建议批量排除吗？（不会改动您已人工判断的篇目）`)) return;
  await applyBulkScreen('exclude', keys);
};

$('btn-adopt-ai-include').onclick = async () => {
  const ais = (STATE.detail?.screening?.ai_predictions) || {};
  const decs = (STATE.detail?.screening?.decisions) || {};
  const keys = Object.entries(ais)
    .filter(([rk, v]) => !decs[rk]?.decision && v.decision === 'include' && (v.confidence ?? 0.5) >= 0.8)
    .map(([rk]) => rk);
  if (!keys.length) return toast('当前没有尚未人工确认的高把握度(≥0.80) AI「推荐纳入」文献');
  if (!confirm(`确定将尚未人工确认的 ${keys.length} 篇高把握度 AI「推荐纳入」文献加入全文评估队列吗？`)) return;
  await applyBulkScreen('include', keys);
};

$('btn-adopt-ai-shown').onclick = async () => {
  const ais = (STATE.detail?.screening?.ai_predictions) || {};
  const decs = (STATE.detail?.screening?.decisions) || {};
  const decisions = [];
  for (const r of STATE.lastRenderedScreen || []) {
    if (decs[r.record_key]?.decision) continue;
    const ai = ais[r.record_key];
    if (ai) decisions.push({ record_key: r.record_key, decision: ai.decision, reason: ai.reason || '采纳AI建议' });
  }
  if (!decisions.length) return toast('本页没有需要确认的 AI 预测结果（已人工确认的篇目不会被覆盖）', true);
  try {
    await api(`/projects/${STATE.activeProjectId}/screen`, { method: 'POST', body: JSON.stringify({ decisions }) });
    toast(`已按 AI 建议确认本页 ${decisions.length} 篇未决文献`);
    await loadProjectDetail();
  } catch (e) { toast(e.message, true); }
};

let AI_SCREEN_TIMER = null;
$('btn-ai-screen-cancel').onclick = async () => {
  try {
    await api(`/projects/${STATE.activeProjectId}/ai-screen/cancel`, { method: 'POST' });
    $('ai-screen-progress-msg').textContent = '正在等待当前小组落盘并中断 AI 初筛...';
    toast('已发送中断 AI 初筛信号');
  } catch (e) { toast(e.message, true); }
};

$('btn-ai-screen').onclick = async () => {
  if (!STATE.activeProjectId) return toast('请先选择研究课题', true);
  try {
    const lim = parseInt($('ai-screen-limit')?.value || '0', 10);
    const r = await api(`/projects/${STATE.activeProjectId}/ai-screen/start`, {
      method: 'POST',
      body: JSON.stringify({ limit: lim })
    });
    if (!r.started) {
      toast(r.message || '所有去重文献均已完成 AI 初筛');
      return;
    }
    $('ai-screen-progress-box').classList.remove('hidden');
    $('btn-ai-screen-cancel').classList.remove('hidden');
    $('ai-screen-progress-msg').textContent = r.message;
    $('ai-screen-progress-fill').style.width = '3%';
    $('ai-screen-progress-pct').textContent = '0%';
    const gTask = showGlobalTask(`AI 并发初筛中（0 / ${r.total}）...`, 3, () => $('btn-ai-screen-cancel').onclick());
    let prevDone = 0;
    clearInterval(AI_SCREEN_TIMER);
    AI_SCREEN_TIMER = setInterval(async () => {
      const s = await api(`/projects/${STATE.activeProjectId}/ai-screen/status`);
      const pct = s.total ? Math.round((s.done / s.total) * 100) : 0;
      $('ai-screen-progress-msg').textContent = s.message || s.status;
      $('ai-screen-progress-fill').style.width = `${Math.max(3, pct)}%`;
      $('ai-screen-progress-pct').textContent = `${pct}%`;
      if (gTask) gTask.update(s.message || `AI 初筛 ${s.done}/${s.total}`, pct);
      if (s.done > prevDone) {
        prevDone = s.done;
        try {
          STATE.detail = await api('/projects/' + STATE.activeProjectId);
          renderScreening();
        } catch (_) {}
      }
      if (s.status !== 'RUNNING') {
        clearInterval(AI_SCREEN_TIMER);
        $('btn-ai-screen-cancel').classList.add('hidden');
        hideGlobalTask();
        toast(s.message || 'AI 初筛结束');
        await loadProjectDetail();
      }
    }, 1500);
  } catch (e) { hideGlobalTask(); toast(e.message, true); }
};

// ---------------- FULLTEXT, EXTRACTION & META STATS ----------------
let EXT_ROWS = [];

async function openFulltextPreview(recordKey, extRow = null) {
  try {
    const pv = await api(`/projects/${STATE.activeProjectId}/fulltext/preview?record_key=${encodeURIComponent(recordKey)}`);
    $('ft-preview-title').textContent = pv.title || '全文 / 原文引用核对';
    $('ft-preview-meta').textContent = pv.has_fulltext
      ? `✅ 已关联全文文件 (${pv.source} · ${pv.file} · 共 ${pv.chars} 字符)`
      : '⚠ 尚未获取到 PDF/XML 全文（以下为当前可用于 AI 提取的题名与摘要）';
    const qBox = $('ft-preview-quotes');
    const quotes = extRow?.quotes || {};
    if (quotes.outcome_quote || quotes.design_quote) {
      qBox.classList.remove('hidden');
      qBox.textContent = `📌 AI 提取原文证据：\n• 结局数据引句：${quotes.outcome_quote || '—'}\n• 研究设计引句：${quotes.design_quote || '—'}`;
    } else {
      qBox.classList.add('hidden');
    }
    $('ft-preview-text').textContent = pv.text_preview || '';
    $('modal-fulltext-preview')?.classList.remove('hidden');
  } catch (e) { toast(e.message, true); }
}
if ($('btn-close-ft-preview')) $('btn-close-ft-preview').onclick = () => $('modal-fulltext-preview')?.classList.add('hidden');
if ($('btn-goto-screen-from-stats')) $('btn-goto-screen-from-stats').onclick = () => switchTab('screen');

function renderFulltextQueueOnly(freshKeys = []) {
  if (!STATE.detail) return;
  const recs = STATE.detail.unique_records || [];
  const scr = STATE.detail.screening || {};
  const decs = scr.decisions || {};
  const ftMap = scr.fulltext_status || {};
  const curExt = EXT_ROWS;
  const extByKey = {};
  for (const st of curExt) {
    if (st.record_key) extByKey[st.record_key] = st;
  }
  const freshSet = new Set(freshKeys || []);

  const included = recs.filter(r => decs[r.record_key]?.decision === 'include');
  const ftCnt = included.filter(r => ftMap[r.record_key]).length;
  const extCnt = included.filter(r => extByKey[r.record_key]).length;
  if ($('ft-summary-line')) {
    $('ft-summary-line').textContent = included.length
      ? `第 6 步共纳入 ${included.length} 篇研究 · 已获取全文 ${ftCnt} 篇（下载成功实时更新） · 已完成数据提取 ${extCnt} 篇`
      : '第 6 步尚未标记「纳入」的研究（可先在第 6 步纳入文献，或直接在下方批量上传本地 PDF）。';
  }
  if ($('ext-summary-line')) {
    $('ext-summary-line').textContent = `当前数据表共 ${curExt.length} 行（含第 6 步纳入研究已提取 ${extCnt}/${included.length} 篇）· 支持双臂 / 多臂 / 亚组 / 协变量与 RoB 2 实时修改`;
  }

  $('ft-tbody').replaceChildren(...included.map(r => {
    const ft = ftMap[r.record_key];
    const ex = extByKey[r.record_key];
    const uploadInp = el('input', { type: 'file', accept: '.pdf', style: 'display:none' });
    uploadInp.onchange = async () => {
      if (!uploadInp.files.length) return;
      const fd = new FormData();
      fd.append('record_key', r.record_key);
      fd.append('file', uploadInp.files[0]);
      try {
        await api(`/projects/${STATE.activeProjectId}/fulltext/upload`, { method: 'POST', body: fd });
        toast('PDF 全文上传成功并已关联该文献');
        await loadProjectDetail();
      } catch (e) { toast(e.message, true); }
    };

    const actions = [
      el('button', { class: 'btn btn-sm btn-outline', text: '预览', onclick: () => openFulltextPreview(r.record_key, ex) }),
      el('button', {
        class: 'btn btn-sm btn-outline',
        text: '浏览器抓PDF',
        onclick: async () => {
          try {
            await api(`/projects/${STATE.activeProjectId}/fulltext/browser`, { method: 'POST', body: JSON.stringify({ record_key: r.record_key }) });
            toast('已打开持久化浏览器前往全文页面，下载 PDF 将自动捕获并关联');
            const t = setInterval(async () => {
              const s = await api(`/projects/${STATE.activeProjectId}/fulltext/browser-status?record_key=${encodeURIComponent(r.record_key)}`, { background: true });
              if (s.status === 'DONE') {
                clearInterval(t);
                toast('全文 PDF 已自动捕获并关联！');
                await loadProjectDetail();
                const tr = document.querySelector(`tr[data-ft-rk="${CSS.escape(r.record_key)}"]`);
                if (tr) { tr.classList.add('row-fresh-ok'); setTimeout(() => tr.classList.remove('row-fresh-ok'), 3000); }
              }
              else if (s.status === 'CANCELLED' || s.status === 'ERROR') clearInterval(t);
            }, 2000);
          } catch (e) { toast(e.message, true); }
        }
      }),
      el('button', { class: 'btn btn-sm btn-outline', text: '传PDF', onclick: () => uploadInp.click() }),
      uploadInp,
      el('button', {
        class: 'btn btn-sm ' + (ex ? 'btn-outline' : 'btn-primary'),
        text: ex ? '🔄 重提取' : '🤖 AI提取',
        onclick: async () => {
          try {
            toast(`正在调用 ${activeModelName()} 读取${ft ? '全文' : '摘要'}并提取数据（将自动保存）...`);
            const res = await api(`/projects/${STATE.activeProjectId}/ai-extract`, {
              method: 'POST',
              body: JSON.stringify({ record_key: r.record_key, metric: $('stat-metric').value, outcome: $('stat-outcome').value })
            });
            toast(`已提取并保存 ${res.study_id || r.title}（依据：${res.extraction_source || '原文'}）`);
            await loadProjectDetail();
          } catch (e) { toast(e.message, true); }
        }
      })
    ];
    if (ft) {
      actions.unshift(el('a', { class: 'btn btn-sm btn-success', href: `/api/projects/${STATE.activeProjectId}/fulltext/file/${ft.file}`, target: '_blank', text: '下载PDF/XML' }));
    }

    const extBadge = ex
      ? el('div', {}, [
          el('span', { class: 'pill pill-ok', text: `✅ 已提取: ${ex.study_id || '已入表'}` }),
          el('div', { class: 'muted', style: 'margin:4px 0 0;font-size:11.5px;', text: `依据: ${ex.extraction_source || '已保存'} · RoB2: ${ex.rob2?.overall || '—'}` })
        ])
      : el('span', { class: 'pill pill-muted', text: '⏳ 待提取（未入第8步表）' });

    const tr = el('tr', { 'data-ft-rk': r.record_key, class: freshSet.has(r.record_key) ? 'row-fresh-ok' : '' }, [
      el('td', {}, [
        el('strong', { text: `${r.year ? '[' + r.year + '] ' : ''}${r.title}` }),
        el('div', { class: 'muted', style: 'margin:3px 0 0;font-size:12px;', text: [r.doi ? 'DOI: ' + r.doi : '', r.pmid ? 'PMID: ' + r.pmid : ''].filter(Boolean).join(' · ') || '无 DOI/PMID' })
      ]),
      el('td', {}, [el('span', { class: 'pill ' + (ft ? 'pill-ok' : 'pill-warn'), text: ft ? `✅ 已获取 (${ft.source})` : '⚠ 待获取全文（暂仅摘要）' })]),
      el('td', {}, [extBadge]),
      el('td', {}, [el('div', { class: 'btn-row' }, actions)])
    ]);
    if (freshSet.has(r.record_key)) {
      setTimeout(() => tr.classList.remove('row-fresh-ok'), 3500);
    }
    return tr;
  }));
}

function renderFulltextAndStats() {
  if (STATE.lastUploadPid !== STATE.activeProjectId) {
    $('batch-upload-report')?.classList.add('hidden');
    STATE.lastUploadPid = STATE.activeProjectId;
  }
  const ext = STATE.detail.extraction || {};
  $('stat-metric').value = ext.metric || 'OR';
  $('stat-outcome').value = ext.outcome || '';
  EXT_ROWS = JSON.parse(JSON.stringify(ext.studies || []));
  if (STATE.detail.extraction) STATE.detail.extraction.studies = EXT_ROWS;

  renderFulltextQueueOnly();
  renderExtractionTable();
  if (STATE.detail.analysis_latest) renderMetaResults(STATE.detail.analysis_latest);
  else $('meta-results-panel')?.classList.add('hidden');
  if (STATE.detail.nma_latest) renderNmaResults(STATE.detail.nma_latest);
  else $('nma-results-panel')?.classList.add('hidden');
  const reportUrl = `/api/projects/${STATE.activeProjectId}/report`;
  if ($('link-download-report')) $('link-download-report').href = reportUrl;
  if ($('link-download-report-nma')) $('link-download-report-nma').href = reportUrl;
}

function metricCols(m) {
  if (m === 'OR' || m === 'RR' || m === 'RD') return ['events_t', 'n_t', 'events_c', 'n_c'];
  if (m === 'MD' || m === 'SMD_HEDGES') return ['mean_t', 'sd_t', 'n_t', 'mean_c', 'sd_c', 'n_c'];
  return ['estimate', 'se']; // HR on original scale with SE(log HR)
}

function renderExtractionTable() {
  const m = $('stat-metric').value;
  const cols = metricCols(m);
  $('ext-thead').replaceChildren(
    ...['研究 ID', '年份', '干预组(NMA)', '对照组(NMA)', '亚组', '协变量值', '数据源', ...cols.map(c=>m==='HR'?(c==='se'?'SE[ln(HR)]':'HR 原值'):c), 'RoB 2', '操作'].map(h => el('th', { text: h }))
  );
  $('ext-tbody').replaceChildren(...EXT_ROWS.map((row, idx) => {
    const d = row.data || row;
    const inp = (val, onChange, w = '68px') => {
      const i = el('input', { style: `min-width:${w};` });
      i.value = val ?? '';
      i.oninput = () => onChange(i.value);
      return i;
    };
    const srcText = row.extraction_source || (row.record_key?.startsWith('manual:') ? '手动新增' : '已关联文献');
    const isFull = srcText.includes('全文');
    const armBadge = Array.isArray(row.arms) && row.arms.length >= 3 ? ` (${row.arms.length}臂)` : '';
    const rowBtns = [
      el('button', {
        class: 'btn btn-sm btn-outline',
        text: '查原文/引号',
        onclick: () => {
          if (row.record_key && !row.record_key.startsWith('manual:')) openFulltextPreview(row.record_key, row);
          else toast(row.quotes?.outcome_quote || '手动行无关联全文');
        }
      }),
      el('button', {
        class: 'btn btn-sm btn-outline',
        text: '定位上表',
        onclick: () => {
          const tr = document.querySelector(`tr[data-ft-rk="${CSS.escape(row.record_key || '')}"]`);
          if (tr) {
            switchTab('fulltext');
            tr.scrollIntoView({ behavior: 'smooth', block: 'center' });
            tr.classList.add('row-highlight');
            setTimeout(() => tr.classList.remove('row-highlight'), 2000);
          } else toast('未在第 7 步全文队列找到对应文献（可能为手动添加）');
        }
      }),
      el('button', {
        class: 'btn btn-sm btn-outline',
        text: '删除',
        onclick: async () => {
          EXT_ROWS.splice(idx, 1);
          if (STATE.detail?.extraction) STATE.detail.extraction.studies = EXT_ROWS;
          renderExtractionTable();
          try { await saveExt(); toast('已删除该行并同步保存'); } catch (e) { toast(e.message, true); }
        }
      })
    ];
    const numOrNull = v => {
      if (v === '' || v == null) return null;
      const n = Number(v);
      return Number.isFinite(n) ? n : null;
    };
    const robSel = el('select', {
      style: 'min-width:110px;padding:4px 6px;',
      onchange: () => {
        if (!row.rob2 || typeof row.rob2 !== 'object') row.rob2 = {};
        row.rob2.overall = robSel.value;
      }
    }, [
      ['Unclear', '待评 / Unclear'],
      ['Low', 'Low (低风险)'],
      ['Some concerns', 'Some concerns'],
      ['High', 'High (高风险)']
    ].map(([val, lbl]) => el('option', { value: val, text: lbl })));
    const curRob = String(row.rob2?.overall || 'Unclear').trim();
    robSel.value = ['Low', 'Some concerns', 'High', 'Unclear'].includes(curRob) ? curRob : 'Unclear';

    const cells = [
      el('td', {}, [inp(row.study_id || '', v => { row.study_id = v; }, '110px')]),
      el('td', {}, [inp(row.year ?? '', v => { row.year = numOrNull(v); }, '58px')]),
      el('td', {}, [inp(row.treatment_arm || row.intervention_detail || '', v => { row.treatment_arm = v; renderTopProcessLine(); }, '95px')]),
      el('td', {}, [inp(row.control_arm || row.control_detail || '', v => { row.control_arm = v; renderTopProcessLine(); }, '95px')]),
      el('td', {}, [inp(row.subgroup || '', v => { row.subgroup = v; }, '75px')]),
      el('td', {}, [inp(row.covariate_value ?? '', v => { row.covariate_value = numOrNull(v); }, '62px')]),
      el('td', {}, [el('span', { class: 'pill ' + (isFull ? 'pill-ok' : 'pill-warn'), text: srcText + armBadge })]),
      ...cols.map(c => el('td', {}, [inp(d[c] ?? '', v => { if (!row.data) row.data = {}; row.data[c] = numOrNull(v); }, '64px')])),
      el('td', {}, [robSel]),
      el('td', {}, [el('div', { class: 'btn-row' }, rowBtns)])
    ];
    return el('tr', {}, cells);
  }));
  renderTopProcessLine();
}

let AI_EXT_BATCH_TIMER = null;
if ($('btn-ai-extract-batch-cancel')) {
  $('btn-ai-extract-batch-cancel').onclick = async () => {
    try {
      await api(`/projects/${STATE.activeProjectId}/ai-extract-batch/cancel`, { method: 'POST' });
      toast('已发送中断 AI 批量提取指令');
    } catch (e) { toast(e.message, true); }
  };
}
if ($('btn-ai-extract-batch')) {
  $('btn-ai-extract-batch').onclick = async () => {
    if (!STATE.activeProjectId) return toast('请先选择研究课题', true);
    try {
      const r = await api(`/projects/${STATE.activeProjectId}/ai-extract-batch/start`, {
        method: 'POST',
        body: JSON.stringify({ metric: $('stat-metric').value, outcome: $('stat-outcome').value })
      });
      if (!r.started) return toast(r.message || '暂无待提取的纳入文献');
      $('extract-batch-progress-box').classList.remove('hidden');
      $('btn-ai-extract-batch-cancel').classList.remove('hidden');
      $('extract-batch-progress-msg').textContent = r.message;
      $('extract-batch-progress-fill').style.width = '5%';
      const gTask = showGlobalTask(`AI 批量提取数据中 (0/${r.total})...`, 5, () => $('btn-ai-extract-batch-cancel').onclick());
      clearInterval(AI_EXT_BATCH_TIMER);
      AI_EXT_BATCH_TIMER = setInterval(async () => {
        const s = await api(`/projects/${STATE.activeProjectId}/ai-extract-batch/status`);
        const pct = s.total ? Math.round((s.done / s.total) * 100) : 100;
        $('extract-batch-progress-msg').textContent = s.message || s.status;
        $('extract-batch-progress-fill').style.width = `${Math.max(5, pct)}%`;
        if (gTask) gTask.update(s.message || `AI 提取 ${s.done}/${s.total}`, pct);
        if (s.status !== 'RUNNING') {
          clearInterval(AI_EXT_BATCH_TIMER);
          $('btn-ai-extract-batch-cancel').classList.add('hidden');
          hideGlobalTask();
          toast(s.message);
          await loadProjectDetail();
        }
      }, 1500);
    } catch (e) { hideGlobalTask(); toast(e.message, true); }
  };
}

$('stat-metric').onchange = renderExtractionTable;
$('btn-add-study-row').onclick = () => {
  EXT_ROWS.push({ study_id: `Study ${EXT_ROWS.length + 1}`, record_key: `manual:${Date.now()}`, data: {}, rob2: { overall: 'Unclear' } });
  if (STATE.detail?.extraction) STATE.detail.extraction.studies = EXT_ROWS;
  renderExtractionTable();
};

$('btn-oa-batch-cancel').onclick = async () => {
  try {
    await api(`/projects/${STATE.activeProjectId}/fulltext/oa-batch/cancel`, { method: 'POST' });
    toast('已发送中断 OA 全文下载指令');
  } catch (e) { toast(e.message, true); }
};

let OA_BATCH_TIMER = null;
$('btn-oa-batch').onclick = async () => {
  try {
    const r = await api(`/projects/${STATE.activeProjectId}/fulltext/oa-batch/start`, { method: 'POST' });
    if (!r.started) {
      toast(r.message || '暂无待下载的纳入文献');
      return;
    }
    $('oa-progress-box').classList.remove('hidden');
    $('btn-oa-batch-cancel').classList.remove('hidden');
    $('oa-progress-msg').textContent = r.message;
    $('oa-progress-fill').style.width = '5%';
    const gTask = showGlobalTask(`OA 全文下载中 (0/${r.total})...`, 5, () => $('btn-oa-batch-cancel').onclick());
    let lastFound = r.found || 0;
    const seenFound = new Set(r.found_keys || []);
    clearInterval(OA_BATCH_TIMER);
    OA_BATCH_TIMER = setInterval(async () => {
      try {
        const s = await api(`/projects/${STATE.activeProjectId}/fulltext/oa-batch/status`, { background: true });
        const pct = s.total ? Math.round((s.done / s.total) * 100) : 100;
        $('oa-progress-msg').textContent = s.message || s.status;
        $('oa-progress-fill').style.width = `${Math.max(5, pct)}%`;
        if (gTask) gTask.update(s.message || `OA 下载 ${s.done}/${s.total}`, pct);

        if ((s.found || 0) > lastFound && s.status === 'RUNNING') {
          lastFound = s.found;
          const allFound = s.found_keys || [];
          const freshKeys = allFound.filter(k => !seenFound.has(k));
          allFound.forEach(k => seenFound.add(k));
          try {
            STATE.detail = await api('/projects/' + STATE.activeProjectId, { background: true });
            renderFulltextQueueOnly(freshKeys);
            renderTopProcessLine();
            if ($('prisma-svg-wrap')) {
              const svgText = await fetch(`/api/projects/${STATE.activeProjectId}/prisma-svg`).then(x => x.text());
              $('prisma-svg-wrap').innerHTML = svgText;
            }
          } catch (_) {}
        }

        if (s.status !== 'RUNNING') {
          clearInterval(OA_BATCH_TIMER);
          $('btn-oa-batch-cancel').classList.add('hidden');
          hideGlobalTask();
          toast(s.message);
          await loadProjectDetail();
        }
      } catch (_) {}
    }, 1000);
  } catch (e) { hideGlobalTask(); toast(e.message, true); }
};

async function saveExt() {
  await api(`/projects/${STATE.activeProjectId}/extraction`, {
    method: 'POST',
    body: JSON.stringify({ studies: EXT_ROWS, metric: $('stat-metric').value, zero_policy: '0.5_all_cells', outcome: $('stat-outcome').value })
  });
}

$('btn-save-extraction').onclick = async () => {
  try { await saveExt(); toast('提取数据已保存'); } catch (e) { toast(e.message, true); }
};

function renderPubFigCard(cardId, figId, title, svgStr, themeName) {
  const card = $(cardId);
  if (!card) return;
  const pid = STATE.activeProjectId;
  const th = encodeURIComponent(themeName || $('stat-theme')?.value || 'lancet');
  const dlBtns = [
    ['SVG矢量', 'svg'],
    ['PDF矢量', 'pdf'],
    ['PNG (600DPI)', 'png'],
    ['TIFF (600DPI)', 'tiff']
  ].map(([label, fmt]) => el('a', {
    class: 'btn btn-sm btn-outline',
    href: `/api/projects/${pid}/figures/${figId}?fmt=${fmt}&theme=${th}&dpi=600&download=true`,
    target: '_blank',
    text: label
  }));
  const box = el('div', { class: 'svg-box' });
  box.innerHTML = svgStr || '<p class="muted">暂无可展示图表数据</p>';
  card.replaceChildren(
    el('div', { class: 'head-inline' }, [
      el('h2', { style: 'margin:0;', text: title }),
      el('div', { class: 'btn-row' }, dlBtns)
    ]),
    box
  );
}

function renderMetaResults(res) {
  const reml = res.random_effect_REML || {};
  $('meta-results-panel').classList.remove('hidden');
  $('meta-summary-metrics').replaceChildren(
    ...[
      ['纳入研究数 k', res.k],
      ['随机效应 REML+HK', `${reml.estimate.toFixed(3)} [${reml.ci95_HK[0].toFixed(3)}, ${reml.ci95_HK[1].toFixed(3)}]`],
      ['固定效应 IV', `${res.common_effect.estimate.toFixed(3)} [${res.common_effect.ci95[0].toFixed(3)}, ${res.common_effect.ci95[1].toFixed(3)}]`],
      ['异质性 I² / τ²', `${res.I2_percent.toFixed(1)}% (τ²=${reml.tau2_REML.toFixed(4)})`]
    ].map(([l, v]) => el('div', { class: 'metric-card' }, [el('div', { class: 'm-lbl', text: l }), el('div', { class: 'm-val', style: 'font-size:16.5px;', text: String(v) })]))
  );
  const pb = res.publication_bias || {};
  const tf = pb.trim_and_fill || {};
  const lines = [];
  if (pb.egger) lines.push(`Egger 检验 p = ${pb.egger.p.toFixed(4)}${pb.egger.low_power_warning ? ' (k<10检验力有限)' : ''}`);
  if (pb.begg) lines.push(`Begg 检验 p = ${pb.begg.p.toFixed(4)}`);
  if (tf.k_imputed) lines.push(`剪补法估计缺失 k₀=${tf.k_imputed} 篇，校正值 ${tf.adjusted_estimate.toFixed(3)} [${tf.adjusted_ci95[0].toFixed(3)}, ${tf.adjusted_ci95[1].toFixed(3)}]`);
  if (res.subgroups) lines.push(`亚组交互检验 Q_between = ${res.subgroups.Q_between.toFixed(2)}, p = ${res.subgroups.p_interaction.toFixed(4)}`);
  if (res.meta_regression) lines.push(`Meta回归 (${res.meta_regression.moderator})：slope=${res.meta_regression.slope.toFixed(4)}, HK p=${res.meta_regression.p_HK.toFixed(4)}, R²=${res.meta_regression.R2_percent.toFixed(1)}%`);
  if (res.rare_sensitivity?.Peto) lines.push(`Peto OR = ${res.rare_sensitivity.Peto.OR.toFixed(3)}`);
  $('meta-adv-badges').textContent = lines.length ? '📌 高级统计摘要：' + lines.join('  ·  ') : '已完成 REML+HK 合并、敏感性与偏倚分析。';

  if ($('meta-read-aid')) {
    const isRatio = ['OR', 'RR', 'HR'].includes(String(res.metric || $('stat-metric')?.value || 'OR').toUpperCase());
    const nullVal = isRatio ? 1.0 : 0.0;
    const ci = reml.ci95_HK || [0, 0];
    const sig = (ci[0] > nullVal || ci[1] < nullVal);
    const i2 = Number(res.I2_percent || 0);
    const hetDesc = i2 < 25 ? '低异质性（结果一致性较好）' : i2 < 50 ? '轻度异质性' : i2 < 75 ? '中度异质性（建议关注下方随机效应及亚组/敏感性图）' : '高度异质性（务必检查下方逐一剔除图、亚组与 Meta 回归查找差异来源）';
    $('meta-read-aid').classList.remove('hidden');
    $('meta-read-aid').textContent = `💡 小白结果速读：当前指标 ${res.metric || 'OR'} 的无效线为 ${nullVal}。随机效应合并结果 = ${reml.estimate.toFixed(3)}，95% 置信区间 [${ci[0].toFixed(3)}, ${ci[1].toFixed(3)}] — ${sig ? '✅ 未跨越无效线，干预组与对照组存在显著统计学差异' : '⚠ 跨越了无效线，目前尚无足够证据表明两组存在显著统计学差异'}。异质性 I² = ${i2.toFixed(1)}%（${hetDesc}）。`;
  }

  if (res.theme) {
    if ($('stat-theme')) $('stat-theme').value = res.theme;
    if ($('nma-theme')) $('nma-theme').value = res.theme;
  }
  const th = res.theme || $('stat-theme')?.value || 'lancet';
  renderPubFigCard('fig-card-forest', 'forest', '发表级森林图 (Forest Plot · REML + HK)', res.forest_svg, th);
  renderPubFigCard('fig-card-funnel', 'funnel', '轮廓增强漏斗图 + 剪补法 (Contour Funnel)', res.funnel_svg, th);
  renderPubFigCard('fig-card-rob2', 'rob2', 'RoB 2 偏倚风险交通灯与汇总图', res.rob2_svg, th);
  renderPubFigCard('fig-card-sensitivity_loo', 'sensitivity_loo', '逐一剔除敏感性分析图 (Leave-One-Out)', res.sensitivity_loo_svg, th);
  renderPubFigCard('fig-card-cumulative', 'cumulative', '按年份累积 Meta 分析图 (Cumulative)', res.cumulative_svg, th);
  renderPubFigCard('fig-card-metareg', 'metareg', 'Meta 回归气泡图 (Bubble Plot)', res.metareg_svg, th);
  renderPubFigCard('fig-card-galbraith', 'galbraith', 'Galbraith 异质性径向图', res.galbraith_svg, th);
}

function renderNmaResults(nma) {
  $('nma-results-panel').classList.remove('hidden');
  const topTrt = Object.entries(nma.p_scores || {}).sort((a, b) => b[1] - a[1])[0];
  $('nma-summary-metrics').replaceChildren(
    ...[
      ['网状研究 / 干预数', `${nma.n_studies} 项 / ${nma.n_treatments} 种`],
      ['基准对照干预', nma.reference_treatment],
      ['最优排序 (P-score)', topTrt ? `${topTrt[0]} (${topTrt[1].toFixed(1)}%)` : '—'],
      ['网状异质性 / 一致性', `I²=${nma.I2_net_percent.toFixed(1)}% · p_inc=${nma.p_inconsistency?.toFixed(3) ?? '不可检验'}`]
    ].map(([l, v]) => el('div', { class: 'metric-card' }, [el('div', { class: 'm-lbl', text: l }), el('div', { class: 'm-val', style: 'font-size:16.5px;', text: String(v) })]))
  );
  $('nma-inconsistency-note').textContent = `全局设计间不一致性检验 Q_total=${nma.Q_total.toFixed(2)} (Q_within=${nma.Q_within.toFixed(2)}, Q_between=${nma.Q_between.toFixed(2)}, df=${nma.df_between}, p=${nma.p_inconsistency?.toFixed(4) ?? '不可检验'})` +
    (nma.disconnected_components?.length ? ` · ⚠ 检测到非连通子网，当前分析最大连通网络` : '');

  if ($('nma-read-aid')) {
    const incOk = Number(nma.p_inconsistency || 1) >= 0.05;
    $('nma-read-aid').classList.remove('hidden');
    $('nma-read-aid').textContent = `💡 小白结果速读：本次网状分析共对比 ${nma.n_treatments} 种方案。排名第一的候选方案是「${topTrt ? topTrt[0] : '—'}」（P-score = ${topTrt ? topTrt[1].toFixed(1) + '%' : '—'}，数值越接近 100% 越优）。一致性检验 p = ${nma.p_inconsistency?.toFixed(4) ?? '不可检验'}（${nma.p_inconsistency == null ? '缺少独立检验信息' : incOk ? '未检出显著不一致，仍需评估可传递性' : '⚠ p<0.05，存在一定不一致性，建议重点查看下方节点劈裂法图确认分歧来源'}）。`;
  }

  const trts = nma.treatments || [];
  const order = [...Array(trts.length).keys()].sort((a, b) => (nma.p_scores[trts[b]] || 0) - (nma.p_scores[trts[a]] || 0));
  const tbl = $('nma-league-table');
  const rows = [
    el('tr', {}, [el('th', { text: 'Row vs Col' }), ...order.map(j => el('th', { text: trts[j] }))]),
    ...order.map(i => el('tr', {}, [
      el('th', { text: trts[i] }),
      ...order.map(j => {
        const c = nma.league_table[i][j];
        if (i === j) return el('td', { style: 'background:#f1f5f9;font-weight:700;', text: `${trts[i]}\n(P=${(nma.p_scores[trts[i]] || 0).toFixed(1)}%)` });
        return el('td', { text: `${c.estimate.toFixed(2)} (${c.lower.toFixed(2)}, ${c.upper.toFixed(2)})` });
      })
    ]))
  ];
  tbl.replaceChildren(...rows);

  if (nma.theme) {
    if ($('nma-theme')) $('nma-theme').value = nma.theme;
    if ($('stat-theme')) $('stat-theme').value = nma.theme;
  }
  const th = nma.theme || $('nma-theme')?.value || $('stat-theme')?.value || 'lancet';
  renderPubFigCard('fig-card-nma_network', 'nma_network', '证据网络几何关系图 (Network Plot)', nma.nma_network_svg, th);
  renderPubFigCard('fig-card-nma_forest', 'nma_forest', `网状森林图 vs ${nma.reference_treatment}`, nma.nma_forest_svg, th);
  renderPubFigCard('fig-card-nma_sucra', 'nma_sucra', 'SUCRA / 累积排序概率曲线', nma.nma_sucra_svg, th);
  renderPubFigCard('fig-card-nma_heatmap', 'nma_heatmap', '两两比较热力交叉矩阵图', nma.nma_heatmap_svg, th);
  renderPubFigCard('fig-card-nma_nodesplit', 'nma_nodesplit', '节点劈裂法不一致性检验图', nma.nma_nodesplit_svg, th);
  renderPubFigCard('fig-card-nma_funnel', 'nma_funnel', '比较校正漏斗图 (Comparison-Adjusted Funnel)', nma.nma_funnel_svg, th);
}

$('btn-batch-pdf-upload').onclick = withBusyBtn($('btn-batch-pdf-upload'), '⏳ 正在检测匹配并解析 PDF...', async () => {
  if (!STATE.activeProjectId) return toast('请先选择研究课题', true);
  const files = $('batch-pdf-input')?.files;
  if (!files || !files.length) return toast('请先选择 1 个或多个 PDF 文件', true);
  try {
    const fd = new FormData();
    for (const f of files) fd.append('files', f);
    const r = await api(`/projects/${STATE.activeProjectId}/fulltext/batch-upload`, { method: 'POST', body: fd });
    $('batch-pdf-input').value = '';
    const box = $('batch-upload-report');
    if (box) {
      const items = [];
      (r.matched_existing || []).forEach(m => {
        items.push(el('div', { text: `🔗 已匹配列表已有论文 [${m.match_by}]：${m.filename} → 直接绑定全文到「${(m.title || '').slice(0, 60)}」（未重复建行）` }));
      });
      (r.new_added || []).forEach(n => {
        items.push(el('div', { text: `🆕 新建纳入文献：${n.filename} → 「${(n.title || '').slice(0, 60)}」` }));
      });
      (r.skipped_duplicates || []).forEach(s => {
        items.push(el('div', { style: 'color:#92400e;', text: `⏭ 已跳过重复文件：${s.filename}（${s.reason}）` }));
      });
      if (r.scanned_warnings?.length) {
        items.push(el('div', { style: 'color:#b91c1c;', text: `⚠ 扫描件提醒：${r.scanned_warnings.join(', ')} 可选文本极少，建议核对后手动补充提取数据` }));
      }
      box.classList.remove('hidden');
      box.replaceChildren(el('strong', { text: `本次 PDF 批量导入检测报告（新增 ${r.new_count || 0} 篇 · 匹配已有 ${r.matched_count || 0} 篇 · 跳过完全重复 ${r.skipped_duplicate_count || 0} 篇）：` }), ...items);
    }
    const summaryParts = [];
    if (r.matched_count) summaryParts.push(`匹配绑定已有论文 ${r.matched_count} 篇`);
    if (r.new_count) summaryParts.push(`新增纳入 ${r.new_count} 篇`);
    if (r.skipped_duplicate_count) summaryParts.push(`跳过重复 ${r.skipped_duplicate_count} 篇`);
    const warn = r.scanned_warnings?.length ? `（${r.scanned_warnings.length} 个疑似扫描件）` : '';
    toast(`PDF 处理完成：${summaryParts.join('，') || '无新增变更'}${warn}！`);
    await loadProjectDetail();
  } catch (e) { toast(e.message, true); }
});

$('btn-open-median-conv')?.addEventListener('click', () => $('modal-median-conv')?.classList.remove('hidden'));
$('btn-close-median-conv')?.addEventListener('click', () => $('modal-median-conv')?.classList.add('hidden'));
$('btn-calc-median-conv')?.addEventListener('click', async () => {
  try {
    const numOrNull = id => $(id).value === '' ? null : Number($(id).value);
    const r = await api(`/projects/${STATE.activeProjectId}/tools/median-to-mean`, {
      method: 'POST',
      body: JSON.stringify({
        n: Number($('mc-n').value),
        median: Number($('mc-med').value),
        q1: numOrNull('mc-q1'),
        q3: numOrNull('mc-q3'),
        min_val: numOrNull('mc-min'),
        max_val: numOrNull('mc-max')
      })
    });
    const box = $('mc-result');
    box.classList.remove('hidden');
    box.textContent = `✅ 换算结果：Mean = ${r.mean} ，SD = ${r.sd} （公式：${r.method}）`;
  } catch (e) { toast(e.message, true); }
});

$('btn-run-meta').onclick = withBusyBtn($('btn-run-meta'), '⏳ 正在计算高级 Meta 与生成全套 Matplotlib 发表图...', async () => {
  if (EXT_ROWS.length < 2) {
    toast('传统 Meta 至少需要 2 项研究数据：请先到「第 8 步 数据提取表」点批量 AI 提取或手动填入至少 2 行后再试。', true);
    return;
  }
  try {
    await saveExt();
    const res = await api(`/projects/${STATE.activeProjectId}/analyze`, {
      method: 'POST',
      body: JSON.stringify({
        metric: $('stat-metric').value,
        zero_policy: '0.5_all_cells',
        outcome: $('stat-outcome').value,
        theme: $('stat-theme')?.value || 'lancet',
        moderator_mode: $('stat-mod-mode')?.value || 'auto'
      })
    });
    renderMetaResults(res);
    renderTopProcessLine();
    toast('已生成图形 '+Object.values(res.figure_status).filter(x=>x==='ok').length+' / 7');
  } catch (e) { toast(e.message, true); }
});

function syncFigureDownloadTheme(newTheme) {
  const th = encodeURIComponent(newTheme || 'lancet');
  document.querySelectorAll('.pub-fig-card a[href*="/figures/"]').forEach(a => {
    try {
      const u = new URL(a.href, window.location.origin);
      u.searchParams.set('theme', newTheme || 'lancet');
      a.href = u.pathname + u.search;
    } catch (_) {
      a.href = a.href.replace(/theme=[^&]+/, `theme=${th}`);
    }
  });
}
$('stat-theme')?.addEventListener('change', () => {
  if ($('nma-theme')) $('nma-theme').value = $('stat-theme').value;
  syncFigureDownloadTheme($('stat-theme').value);
});
$('nma-theme')?.addEventListener('change', () => {
  if ($('stat-theme')) $('stat-theme').value = $('nma-theme').value;
  syncFigureDownloadTheme($('nma-theme').value);
});
if ($('btn-goto-step8')) $('btn-goto-step8').onclick = () => switchTab('extraction');
if ($('btn-goto-step9')) $('btn-goto-step9').onclick = () => switchTab('meta');
if ($('btn-goto-step10')) $('btn-goto-step10').onclick = () => switchTab('nma');
if ($('btn-ext-to-meta')) {
  $('btn-ext-to-meta').onclick = async () => {
    try { await saveExt(); toast('数据表已保存，已进入第 9 步传统 Meta 分析'); } catch (e) { toast(e.message, true); }
    switchTab('meta');
  };
}
if ($('btn-ext-to-nma')) {
  $('btn-ext-to-nma').onclick = async () => {
    try { await saveExt(); toast('数据表已保存，已进入第 10 步网状 Meta 分析'); } catch (e) { toast(e.message, true); }
    switchTab('nma');
  };
}

$('btn-run-nma').onclick = withBusyBtn($('btn-run-nma'), '⏳ 正在运行网状 Meta (NMA) 与生成发表图...', async () => {
  const trts = new Set();
  EXT_ROWS.forEach(row => {
    if (Array.isArray(row.arms) && row.arms.length >= 2) {
      row.arms.forEach(a => {
        const aname = String(a?.arm || a?.treatment || '').trim();
        if (aname) trts.add(aname);
      });
    } else {
      if ((row.treatment_arm || row.intervention_detail || '').trim()) trts.add((row.treatment_arm || row.intervention_detail).trim());
      if ((row.control_arm || row.control_detail || '').trim()) trts.add((row.control_arm || row.control_detail).trim());
    }
  });
  if (trts.size < 3) {
    toast(`网状 Meta 至少需要 3 种干预方案（当前仅识别到 ${trts.size} 种）：请回「第 8 步」确认每行的「干预组(NMA)」与「对照组(NMA)」已填写（如 DrugA vs Placebo、DrugB vs Placebo）。`, true);
    return;
  }
  try {
    await saveExt();
    const res = await api(`/projects/${STATE.activeProjectId}/analyze-network`, {
      method: 'POST',
      body: JSON.stringify({
        metric: $('stat-metric').value,
        zero_policy: '0.5_all_cells',
        reference_treatment: ($('nma-ref-input')?.value || '').trim() || null,
        lower_is_better: ($('nma-dir-select')?.value || 'lower') === 'lower',
        outcome: $('stat-outcome').value,
        theme: $('nma-theme')?.value || $('stat-theme')?.value || 'lancet'
      })
    });
    renderNmaResults(res);
    renderTopProcessLine();
    toast('已生成图形 '+Object.values(res.figure_status).filter(x=>x==='ok').length+' / 6');
  } catch (e) { toast(e.message, true); }
});

function showAuthModal() {
  const m = $('modal-auth');
  if (m) {
    m.classList.remove('hidden');
    setTimeout(() => $('auth-token-input')?.focus(), 50);
  }
}

async function submitAuthLogin() {
  const inp = $('auth-token-input');
  const errEl = $('auth-login-err');
  const token = (inp?.value || '').trim();
  if (!token) {
    if (errEl) errEl.textContent = T('请输入访问口令');
    return;
  }
  try {
    const res = await fetch('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ token })
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      if (errEl) errEl.textContent = T(data.detail || '口令验证失败');
      return;
    }
    if (errEl) errEl.textContent = '';
    if (inp) inp.value = '';
    $('modal-auth')?.classList.add('hidden');
    await loadSetup();
    await loadProjects();
    toast('身份验证成功，欢迎使用 MedAevora Evidence');
  } catch (e) {
    if (errEl) errEl.textContent = T(e.message || '网络请求失败');
  }
}

$('btn-auth-login').onclick = submitAuthLogin;
$('auth-token-input').onkeydown = e => {
  if (e.key === 'Enter') submitAuthLogin();
};

// Boot
(async function init() {
  await studioLocale.initialize();
  localizeLegacyShell();
  try {
    const res = await fetch('/api/auth/status');
    const st = await res.json().catch(() => ({}));
    if (st.auth_required && !st.authenticated) {
      showAuthModal();
      return;
    }
  } catch (_) {}
  await loadSetup();
  await loadProjects();
})();
