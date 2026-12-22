"use strict";
const T = studioLocale.t;
const modal = document.getElementById("modal");
const $ = (id) =>
  (modal.open && modal.querySelector("#" + CSS.escape(id))) ||
  document.getElementById(id);
const app = $("app");
const broadProjects = new Set();
const projectTitles = new Map();
modal.addEventListener("close", () => {
  if (!modal.open) {
    $("box").replaceChildren();
    $("box").rows = null;
  }
});
const E = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const value = (k) => $(k)?.value?.trim() ?? "",
  yes = (k) => $(k)?.checked ?? false;
const json = (o) => "<pre>" + E(JSON.stringify(o, null, 2)) + "</pre>";
const btn = (action, label, cls = "", data = "", disabled = false) =>
  '<button class="' +
  cls +
  '" data-do="' +
  action +
  '" data-val="' +
  E(data) +
  '"' +
  (disabled ? " disabled" : "") +
  ">" +
  T(label) +
  "</button>";
const input = (id, label, v = "", hint = "") =>
  "<label>" +
  E(T(label)) +
  '<input id="' +
  id +
  '" value="' +
  E(v) +
  '" placeholder="' +
  E(T(hint)) +
  '"></label>';
const area = (id, label, v = "", hint = "") =>
  "<label>" +
  E(T(label)) +
  '<textarea id="' +
  id +
  '" placeholder="' +
  E(T(hint)) +
  '">' +
  E(v) +
  "</textarea></label>";
const options = (obj, x) =>
  Object.entries(obj)
    .map(
      ([k, v]) =>
        '<option value="' +
        E(k) +
        '" ' +
        (k == x ? "selected" : "") +
        ">" +
        E(T(v)) +
        "</option>",
    )
    .join("");
const select = (id, label, obj, x) =>
  "<label>" +
  E(T(label)) +
  '<select id="' +
  id +
  '">' +
  options(obj, x) +
  "</select></label>";
const check = (id, label, v = false) =>
  '<label><input type="checkbox" id="' +
  id +
  '" ' +
  (v ? "checked" : "") +
  "> " +
  E(T(label)) +
  "</label>";
const table = (headers, lines) =>
  '<div class="scroll"><table><thead><tr>' +
  headers.map((h) => "<th>" + E(T(h)) + "</th>").join("") +
  "</tr></thead><tbody>" +
  lines
    .map(
      (line) =>
        "<tr>" +
        line
          .map(
            (v, i) =>
              '<td class="' +
              (headers[i] == "研究报告" ? "wide" : "") +
              '">' +
              v +
              "</td>",
          )
          .join("") +
        "</tr>",
    )
    .join("") +
  "</tbody></table></div>";
const grid = (...x) => '<div class="grid">' + x.join("") + "</div>";
const actions = (...x) => '<div class="actions">' + x.join("") + "</div>";
const note = (s, cls = "notice") =>
  '<div class="' + cls + '">' + E(T(s)) + "</div>";
const summary = (s, body) =>
  "<details><summary>" + E(T(s)) + "</summary>" + body + "</details>";
const entries = {
  question: "从研究问题开始",
  papers: "导入题录或 PDF",
  table: "已有 Excel / CSV",
};
const hint = [
  "明确研究目的，确认路线、主要结局和随访窗口。",
  "为研究登记方案，在查看结果前预设分析方法。",
  "按数据库分别制定检索式，留空的来源不执行。",
  "检索批次和导入文件独立记录，缺失来源可人工补充。",
  "同一研究的多篇报告填写相同研究 ID。一个报告可用逗号关联多项研究。",
  "AI 只生成建议，可在此复核初筛依据。",
  "区分全文未获取、全文排除与最终纳入，排除时填写依据。",
  "核对研究、时间与数据来源。不同结局使用单独的分析任务。",
  "逐研究记录评价依据，与原版评价工具配合使用。",
  "检查独立性、事件分母、时间点、单位与效应尺度。",
  "计算只使用已保存的数据。研究数量不足时仅展示研究级信息。",
  "复核稳健性与局限，按结局记录证据评价。",
  "逐项处理影响结果的问题，确认后锁定本次成果版本。",
  "调整图形和输出格式。未确认版本仅供预览。",
];
const figNames = {
  flow: "研究筛选流程",
  appraisal: "偏倚风险图",
  regression: "Meta 回归",
  forest: "森林图",
  network: "网络关系图",
  league: "比较矩阵",
  ranking: "P-score 排名",
  split: "直接与间接比较",
  paired: "敏感度与特异度",
  sroc: "SROC",
  funnel: "漏斗图",
  sensitivity: "逐一剔除",
  scenarios: "敏感性情景对照",
  subgroups: "亚组汇总",
};
let meta,
  routes,
  p = null,
  step = 1,
  aid,
  selected = "A",
  entry = "question",
  question = "",
  page = 0,
  screenFilter = "all",
  timer,
  jobTimer,
  watchSequence = 0,
  liveJob,
  validation,
  uploadFile,
  expert = false,
  dirty = false;
const task = () => p.tasks.find((t) => t.id === aid) || p.tasks[0],
  spec = () => task().spec;
const cols = () => routes[spec().route].metrics[spec().metric].cols;
const path = () => "/projects/" + p.id;
const routeNames = () =>
  Object.fromEntries(
    Object.entries(routes).map(([k, r]) => [k, k + " · " + T(r.title)]),
  );
const metricNames = (k) =>
  Object.fromEntries(
    Object.entries(routes[k].metrics).map(([k, v]) => [k, v.name]),
  );
const obj = (arr) => Object.fromEntries(arr.map((k) => [k, k]));
function notify(s) {
  if (modal.open) {
    $("message").innerHTML = note(s, "warn");
    return;
  }
  clearTimeout(timer);
  $("toast").hidden = false;
  $("toast").textContent = s;
  timer = setTimeout(() => ($("toast").hidden = true), 5200);
}
function dialog(title, body) {
  $("box").onchange = null;
  $("box").innerHTML =
    '<div class="spread"><h2>' +
    E(T(title)) +
    "</h2>" +
    btn("close", "关闭", "flat") +
    '</div><div id="message"></div>' +
    body;
  if (!modal.open) modal.showModal();
}
async function request(url, body, blob = false) {
  if (body && !(body instanceof FormData)) {
    const language = $("aiOutputLanguage")?.value || "auto";
    if (url.endsWith("/autorun") && body.options) {
      body = { ...body, options: { ...body.options, output_language: language } };
    } else if (/\/(?:routes\/recommend|workflow-jobs|search|protocol\/versions)$/.test(url)) {
      body = { ...body, output_language: language };
    }
  }
  const opts =
    body === undefined
      ? {}
      : {
          method: "POST",
          ...(body instanceof FormData
            ? { body }
            : {
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(body),
              }),
        };
  const res = await fetch(
    url.startsWith("/api/") ? url : "/api/v10" + url,
    opts,
  );
  if (!res.ok) {
    const e = await res.json().catch(() => ({}));
    throw Error(
      typeof (e.detail || e.error) === "string" ? jobMessage(e.detail || e.error) : T("请求失败 ") + res.status,
    );
  }
  return blob ? res.blob() : res.json();
}
function go(n) {
  step = +n;
  page = 0;
  dirty = false;
  render();
  scrollTo(0, 0);
}
async function update(url, body, n = step) {
  p = await request(path() + url, { ...body, rev: p.rev });
  modal.close();
  go(n);
}
async function load(id, n = 1, t) {
  p = await request("/projects/" + id);
  aid = t || p.tasks[0].id;
  go(n);
}
const edit = (body, n) => update("/extractions", { aid, ...body }, n);
async function home() {
  clearTimeout(jobTimer);
  p = null;
  dirty = false;
  question = "";
  const projects = await request("/projects");
  projectTitles.clear();
  for (const { id, title } of projects) projectTitles.set(id, title);
  renderWorkspace();
  app.innerHTML =
    T("<header class=\"page-head\"><div><h1>研究课题</h1><p>打开已有课题，或选择一条分析路线新建课题。</p></div>") +
    btn("migrate", "从 V9 复制课题") +
    T("</header><section class=\"panel project-list\"><h2>我的研究（") +
    projects.length +
    T("）</h2>") +
    (projects.length
      ? projects
          .map((q) =>
            btn(
              "open",
              "<strong>" +
                E(q.title) +
                '</strong><span class="tag">' +
                E(T(routes[q.route].title)) +
                "</span><small>" +
                E(
                  T("{reports} 篇报告 · {tasks} 个结局 · {date}", {
                    reports: studioLocale.number(q.reports),
                    tasks: studioLocale.number(q.tasks),
                    date: q.updated.slice(0, 10),
                  }),
                ) +
                "</small>",
              "listitem",
              q.id,
            ),
          )
          .join("")
      : T("<p class=\"empty\">暂无课题。可从下方选择路线开始。</p>")) +
    T("</section><section class=\"panel\"><h2>新建课题</h2><div class=\"smart\">") +
    T("<input id=\"question\" aria-label=\"研究问题\" placeholder=\"输入研究问题，例如 CA19-9 对胰腺癌的诊断准确性如何？\">") +
    btn("match", "推荐路线", "primary") +
    btn("ask", "AI 判断") +
    '</div><div class="route-list grid">' +
    Object.entries(routes)
      .map(([k, r]) =>
        btn(
          "create",
          "<strong>" +
            E(T(r.title)) +
            "</strong><small>" +
            E(r.example) +
            "</small>",
          "route-option",
          k,
        ),
      )
      .join("") +
    "</div></section>";
}
function create(k, info = "") {
  selected = k;
  question = value("question") || question;
  dialog(
    "新建研究课题",
    note(info || routes[k].example) +
      grid(
        select("route", "研究路线", routeNames(), k),
        select("entry", "从哪里开始", entries, entry),
        input("title", "课题名称", question.slice(0, 45), "为课题命名"),
        select("metric", "首个分析指标", metricNames(k)),
        input("outcome", "主要结局", "", "例如 术后出血"),
        input("timepoint", "时间点", "", "例如 30 天"),
      ) +
      area("q", "研究问题", question, routes[k].example) +
      actions(btn("saveNew", "创建课题 →", "primary")),
  );
}
function specForm(s) {
  const models = { REML: "REML 随机效应", common: "共同效应" };
  if (
    s.route !== "B" &&
    !["DTA", "PROP", "RATE", "IRR_RAW"].includes(s.metric)
  ) {
    models.DL = "DerSimonian–Laird 随机效应";
    models.REML_HK = "REML 与原始 Hartung–Knapp";
    models.REML_WALD = "REML 与 Wald 区间";
  }
  if (["DTA", "PROP", "RATE", "IRR_RAW"].includes(s.metric)) {
    delete models.REML;
    delete models.common;
    models.GLMM = "GLMM";
  }
  if (s.metric === "OR" && !["B", "E"].includes(s.route))
    Object.assign(models, {
      MH: "Mantel–Haenszel",
      Peto: "Peto",
      GLMM: "GLMM",
    });
  if (s.metric === "RR" && ["A", "F"].includes(s.route))
    models.MH_RR_DL = "Mantel–Haenszel RR 与 DL 随机效应";
  return (
    '<div class="grid three">' +
    input("outcome", "结局名称", s.outcome) +
    input("timepoint", "随访时间窗", s.timepoint) +
    input("unit", "单位", s.unit) +
    select("model", "主模型", models, s.model) +
    select("tool", "偏倚评价工具", obj(Object.keys(meta.domains)), s.tool) +
    select(
      "zero",
      "零格处理（适用时）",
      { reject: "提示核查", "0.5_all_cells": "仅零格研究各格 +0.5" },
      s.zero,
    ) +
    (s.route === "B"
      ? input("reference", "参考干预", s.reference) +
        select(
          "lower",
          "效应方向",
          { true: "越小越好", false: "越大越好" },
          s.lower,
        )
      : "") +
    input("population", "分析人群", s.population) +
    input("comparison", "比较或参考组", s.comparison) +
    input("basis", "效应依据", s.basis) +
    (s.route === "E"
      ? '<label><input type="checkbox" id="independentCohorts"' +
        (s.independent_cohorts ? " checked" : "") +
        T(">同一研究包含互不重叠的人群（逐行登记队列 ID 与依据）</label>")
      : "") +
    (expert
      ? input("moderator", "预设连续协变量", s.moderator) +
        input("note", "修订依据", s.note)
      : "") +
    "</div>" +
    actions(
      btn("saveSpec", "保存分析方案", "primary"),
      btn("removeTask", "移除此任务", "flat danger"),
    )
  );
}
const decisionLabels = {
  pending: "待定",
  include: "纳入",
  exclude: "排除",
  uncertain: "需人工判断",
  unavailable: "未获取",
};
const duplicateLabels = {
  "": "请选择",
  duplicate: "同一报告，合并",
  same_study: "同一研究，保留两篇报告",
  distinct: "保留为不同报告",
};
const roundScopes = {
  pending: "待决定的报告",
  included: "已初筛纳入、尚未审查全文的报告",
  all: "全部尚未审查全文的报告",
};
const reportTitle = (r) => E(r.id + " · " + r.title);
const reportsFor = (n) =>
  n === 7
    ? p.reports.filter((r) => r.screen === "include")
    : n === 6 && screenFilter !== "all"
      ? p.reports.filter((r) => r.screen === screenFilter)
      : p.reports;
const pageReports = (n) => reportsFor(n).slice(page * 30, page * 30 + 30);
const pager = (length) =>
  actions(
    btn("page", "上一页", "", -1, page <= 0),
    "<span>" +
      E(T("第 {page} / {total} 页", {
        page: studioLocale.number(page + 1),
        total: studioLocale.number(Math.max(1, Math.ceil(length / 30))),
      })) +
      "</span>",
    btn("page", "下一页", "", 1, (page + 1) * 30 >= length),
  );

function dedupPanel() {
  if (!p.counts) return note("请先从第 4 步选库入库，或导入题录文件。");
  const pairs = Object.values(p.dedup_candidates || {});
  const reports = new Map(p.reports.map((r) => [r.id, r]));
  const scan = p.dedup_scan;
  return (
    note(
      "入库时系统已经按 DOI、PMID 和一致题名合并明显重复。AI 可检查相似标题及可能的跨语言版本；不同报告引用同一研究时，保留两篇并关联研究 ID。",
    ) +
    T('<div class="metrics"><div><small>入库记录</small><strong class="value">') +
    p.counts.identified +
    T('</strong></div><div><small>已合并重复</small><strong class="value">') +
    p.counts.duplicates +
    T('</strong></div><div><small>当前报告</small><strong class="value">') +
    p.counts.unique +
    "</strong></div></div>" +
    actions(
      btn(
        "reviewDedup",
        "AI 检查相似和跨语言报告",
        "primary",
        "",
        searchBusy(),
      ),
      btn("manualDedup", "自选两篇报告 · AI 复核或手动登记"),
    ) +
    (scan
      ? note(
          T("本次检查 {count} 对候选。", { count: studioLocale.number(scan.pairs) }) +
            (scan.remaining
              ? " " +
                T("还有 {count} 对候选未送审，确认本批后可再检查。", {
                  count: studioLocale.number(scan.remaining),
                })
              : ""),
        )
      : "") +
    (pairs.length
      ? T("<h2>确认 AI 建议与存疑报告</h2>") +
        table(
          [T("两篇报告"), T("AI 建议及理由"), T("确认处理")],
          pairs.map((pair, i) => [
            pair.ids.map((id) => reportTitle(reports.get(id))).join("<br>"),
            E(duplicateLabels[pair.decision] || T("存疑")) +
              " · " +
              E(pair.reason) +
              btn(
                "secondOpinion",
                "AI 复核这两篇",
                "flat",
                pair.ids.join("/"),
                searchBusy(),
              ),
            select(
              "dedup" + i,
              "",
              duplicateLabels,
              pair.confidence === "high" && pair.decision !== "uncertain"
                ? pair.decision
                : "",
            ),
          ]),
        )
      : T("<p>当前没有待确认的重复候选。</p>")) +
    summary(
      "查看入库报告",
      pager(p.reports.length) +
        table(
          [T("报告"), "来源", "研究 ID"],
          pageReports(5).map((r) => [
            reportTitle(r),
            E([...new Set(r.records.map((row) => dbName(row.db)))].join("、")),
            E(r.studies.join("、") || T("待关联")),
          ]),
        ),
    ) +
    actions(
      btn("confirmDedup", "确认去重并进入筛选", "primary", "", searchBusy()),
      pairs.length && scan?.remaining
        ? btn("saveDedup", "保存本批处理", "", "", searchBusy())
        : "",
    )
  );
}

function reportLinks(r) {
  const links = [];
  if (r.doi)
    links.push([
      T("DOI 原文"),
      "https://doi.org/" + encodeURIComponent(r.doi).replaceAll("%2F", "/"),
    ]);
  if (/^\d+$/.test(r.pmid || ""))
    links.push(["PubMed", "https://pubmed.ncbi.nlm.nih.gov/" + r.pmid + "/"]);
  if (/^PMC\d+$/i.test(r.pmcid || ""))
    links.push([
      T("PMC 全文"),
      "https://pmc.ncbi.nlm.nih.gov/articles/" + r.pmcid + "/",
    ]);
  links.push([
    T("按题名查找"),
    "https://pubmed.ncbi.nlm.nih.gov/?term=" +
      encodeURIComponent('"' + r.title + '"'),
  ]);
  return (
    '<div class="record-actions">' +
    links
      .map(
        ([label, url]) =>
          '<a class="btn flat" target="_blank" rel="noopener" href="' +
          E(url) +
          '">' +
          E(T(label)) +
          "</a>",
      )
      .join("") +
    btn("copyTitle", "复制题名", "flat", r.id) +
    (r.doi ? btn("copyDOI", "复制 DOI", "flat", r.id) : "") +
    "</div>"
  );
}

function screenTools() {
  const rounds = Object.values(p.screen_rounds || {}).sort(
    (a, b) => b.number - a.number,
  );
  const latest = rounds[0];
  const count =
    latest && p.reports.filter((r) => r.ai_screen?.round === latest.id);
  return (
    note(
      T("可以手工初筛或发起一轮 AI 筛选。对某篇存疑时，点「AI 独立复筛」补充指示。核对报告后可在表格下方采纳整轮建议。"),
    ) +
    actions(
      btn(
        "openRound",
        rounds.length ? T("发起下一轮 AI 筛选") : T("开始 AI 题名摘要筛选"),
        "primary",
        "",
        searchBusy(),
      ),
      select(
        "screenFilter",
        "显示报告",
        { all: "全部", pending: "待定", include: "已纳入", exclude: "已排除" },
        screenFilter,
      ),
    ) +
    (latest
      ? note(
          T("第 {round} 轮 · 纳入建议 {include} · 排除建议 {exclude} · 需复核 {review}", {
            round: studioLocale.number(latest.number),
            include: studioLocale.number(count.filter((r) => r.ai_screen.decision === "include").length),
            exclude: studioLocale.number(count.filter((r) => r.ai_screen.decision === "exclude").length),
            review: studioLocale.number(count.filter((r) => r.ai_screen.decision === "uncertain").length),
          }),
        )
      : "") +
    (rounds.length
      ? summary(
          "筛选轮次记录",
          table(
            ["时间", T("范围"), T("本轮指示"), T("进度")],
            rounds.map((r) => [
              E(stamp(r.stamp)),
              E(roundScopes[r.scope]),
              E(r.instruction || T("按研究方案")),
              E(r.status === "done" ? "已完成" : T("执行中或未完成")),
            ]),
          ),
        )
      : "")
  );
}

function screenAdoption() {
  const latest = Object.values(p.screen_rounds || {}).sort(
    (a, b) => b.number - a.number,
  )[0];
  return latest?.status === "done"
    ? note(
        T("以下操作作用于本轮全部符合条件的报告，包括其他页和筛选隐藏的报告。单项复核意见不会被批量采纳。"),
      ) +
        actions(
          btn(
            "adoptRoundInclude",
            "采纳本轮纳入建议",
            "",
            latest.id,
            searchBusy(),
          ),
          btn(
            "adoptRoundClear",
            "采纳本轮明确纳入与排除",
            "",
            latest.id,
            searchBusy(),
          ),
        )
    : "";
}

function fulltextTools() {
  return (
    note(
      T("下方仅列出初筛已纳入的报告。可批量获取开放全文，也可用题名、DOI 或链接手工查找并上传 PDF。获取后可请 AI 给出资格依据，核对后保存纳排。"),
    ) +
    actions(
      btn("stageWork", "自动获取开放全文", "primary", "oa", searchBusy()),
      btn("stageWork", "AI 审查已获取全文", "", "eligibility", searchBusy()),
      btn("auth", p.authorization ? T("撤销全文授权") : T("设置全文授权")),
    )
  );
}

function screenOpinion(r) {
  const ai = r.ai_screen;
  const history = Object.values(r.screen_opinions || {}).sort(
    (a, b) =>
      p.screen_rounds?.[b.round]?.number - p.screen_rounds?.[a.round]?.number,
  );
  return (
    (ai
      ? "<p><strong>AI 建议 · " +
        E(decisionLabels[ai.decision]) +
        "</strong> " +
        E(ai.reason) +
        "</p>"
      : "") +
    (history.length > 1
      ? summary(
          "查看各轮意见",
          "<ol>" +
            history
              .map(
                (v) =>
                  "<li>" +
                  E(stamp(p.screen_rounds?.[v.round]?.stamp)) +
                  " · " +
                  E(decisionLabels[v.decision]) +
                  " · " +
                  E(v.reason) +
                  "</li>",
              )
              .join("") +
            "</ol>",
        )
      : "")
  );
}

function records(n) {
  if (!p.counts) return note("请先在第 4 步导入题录或 PDF。");
  const list = pageReports(n);
  const fields = { pending: "待定", include: "纳入", exclude: "排除" };
  const c = p.counts;
  const full = n === 7;
  const count = reportsFor(n).length;
  return (
    (full ? fulltextTools() : screenTools()) +
    note(
      full
        ? T("初筛纳入 {sought} 篇，已获得全文 {retrieved} 篇。", {
            sought: studioLocale.number(c.sought),
            retrieved: studioLocale.number(c.retrieved),
          })
        : T("已保存初筛决定 {screened} / {unique} 篇。", {
            screened: studioLocale.number(c.screened),
            unique: studioLocale.number(c.unique),
          }),
    ) +
    (full && p.strict
      ? note("选择全文决定并保存后，可登记两位研究者的独立意见和仲裁依据。")
      : "") +
    (list.length
      ? pager(count) +
        table(
          full
            ? [T("研究报告与全文获取"), T("全文决定"), "研究 ID", "理由"]
            : [T("题名与摘要"), T("初筛决定"), "理由"],
          list.map((r) => {
            const title = "<strong>" + reportTitle(r) + "</strong>";
            const screen =
              select("s" + r.id, "", fields, r.screen) +
              (r.ai_screen
                ? btn("useScreen", "采纳本篇建议", "flat", r.id)
                : "");
            const reason = input(
              (full ? "fullWhy" : "screenWhy") + r.id,
              "",
              full
                ? (r.full_reason ??
                    (["exclude", "unavailable"].includes(r.full)
                      ? r.reason
                      : ""))
                : r.screen_reason || (!r.full_reason ? r.reason : ""),
            );
            if (!full)
              return [
                title +
                  screenOpinion(r) +
                  (r.abstract
                    ? summary("查看摘要", "<p>" + E(r.abstract) + "</p>")
                    : T("<p>无摘要，请谨慎判断。</p>")) +
                  btn(
                    "secondOpinion",
                    "AI 独立复筛",
                    "flat",
                    r.id,
                    searchBusy(),
                  ),
                screen,
                reason,
              ];
            const eligibility = r.ai_eligibility || [];
            return [
              title +
                reportLinks(r) +
                "<p>" +
                E(
                  r.files.length
                    ? T("已关联 {count} 份全文或附件", {
                        count: studioLocale.number(r.files.length),
                      })
                    : r.oa === "NOT_FOUND_OA"
                      ? T("未找到开放全文，可手动查找")
                      : r.oa === "ERROR"
                        ? T("自动获取失败，可重试或手动查找")
                        : T("等待全文"),
                ) +
                "</p>" +
                '<div class="record-actions">' +
                files(r) +
                btn("attach", "上传全文", "", r.id) +
                (!r.files.length && ["pending", "unavailable"].includes(r.full)
                  ? btn(
                      "stageWork",
                      "自动获取本篇",
                      "flat",
                      "oa/" + r.id,
                      searchBusy(),
                    )
                  : "") +
                (r.files.length && r.full === "pending"
                  ? btn(
                      "stageWork",
                      "AI 审查本篇",
                      "flat",
                      "eligibility/" + r.id,
                      searchBusy(),
                    )
                  : "") +
                btn(
                  "secondOpinion",
                  r.files.length ? T("AI 复核全文资格") : T("AI 帮我找全文线索"),
                  "flat",
                  r.id,
                  searchBusy(),
                ) +
                (p.strict && r.full !== "pending"
                  ? btn(
                      "proofFull",
                      r.verified ? T("已记录复核") : T("登记双人复核"),
                      "flat",
                      r.id,
                    )
                  : "") +
                "</div>" +
                (eligibility.length
                  ? summary(
                      "AI 全文资格依据",
                      "<ul>" +
                        eligibility
                          .map(
                            (answer) =>
                              "<li>" +
                              E(decisionLabels[answer.decision] || T("待复核")) +
                              " · " +
                              E(answer.reason) +
                              "</li>",
                          )
                          .join("") +
                        "</ul>",
                    )
                  : ""),
              select(
                "f" + r.id,
                "",
                { ...fields, unavailable: T("未取得全文") },
                r.full,
              ),
              input("id" + r.id, "", r.studies.join(",") || r.id),
              reason,
            ];
          }),
        ) +
        actions(
          btn(
            "screen",
            full ? T("保存本页全文决定") : T("保存本页初筛决定"),
            "primary",
          ),
        )
      : note(full ? T("当前没有初筛已纳入的报告。") : T("此筛选条件下没有报告。"))) +
    (full ? "" : screenAdoption())
  );
}
function files(r) {
  return r.files
    .map(
      (f, i) =>
        '<a target="_blank" class="btn" href="/api/v10' +
        path() +
        "/files/" +
        f +
        '">原文 ' +
        (i + 1) +
        "</a>",
    )
    .join(" ");
}
function candidateView(t) {
  return t.candidates
    .map(
      (c, i) =>
        "<details><summary>" +
        E(c.row.study_id || c.row.report_id) +
        " · " +
        E(c.row.source) +
        (" · " + E(T(c.matched ? "原文已定位" : "定位失败，请手工核对"))) +
        "</summary>" +
        note(
          T(c.file.endsWith(".xml") ? "第 {loc} 个 XML 证据段 · {quote}" : "第 {loc} 页 · {quote}", {
            loc: c.page || T("未知"),
            quote: c.row.quote || T("缺少原文引文"),
          }),
          c.matched ? "notice" : "warn",
        ) +
        json(c.row) +
        '<a class="btn" target="_blank" href="/api/v10' +
        path() +
        "/files/" +
        c.file +
        (c.file.endsWith(".pdf") ? "#page=" + Number(c.page) : "") +
        T('">原文</a> ') +
        (c.matched ? btn("accept", "采纳", "primary", i) : "") +
        btn("reject", "舍弃", "", i) +
        "</details>",
    )
    .join("");
}
function dataGrid(rows) {
  return table(
    ["操作", ...cols().map((c) => meta.labels[c])],
    rows.map((row, i) => [
      btn("secondOpinion", "AI 核对本行", "flat", "row/" + i, searchBusy()) +
        btn("deleteRow", "移除", "flat danger", i),
      ...cols().map(
        (c) =>
          '<input title="' +
          E(c) +
          '" data-row="' +
          i +
          '" data-col="' +
          c +
          '" value="' +
          E(row[c]) +
          '" placeholder="' +
          c +
          '">',
      ),
    ]),
  );
}
function extractionControls(t) {
  const eligible = p.reports.filter(
    (r) => r.screen === "include" && r.full === "include" && r.files.length,
  );
  if (!p.counts) return "";
  return (
    T("<h2>从全文提取当前结局</h2>") +
    (eligible.length
      ? note(
          T("AI 会逐篇读取可解析的全文与附件，保存带页码和原文引文的候选行。内容和设置未变时沿用上次提取。需要再次核对，请选「AI 重读并核对数据」。"),
        ) +
        actions(
          btn(
            "stageWork",
            "一键提取全部已纳入全文",
            "primary",
            "extract",
            searchBusy(),
          ),
          btn("auth", p.authorization ? "撤销全文授权" : "设置全文授权"),
        ) +
        table(
          [T("已纳入报告"), T("当前结局提取状态"), "操作"],
          eligible.map((r) => {
            const count = t.candidates.filter(
              (item) => item.row.report_id === r.id,
            ).length;
            const accepted = t.rows.filter(
              (item) => item.report_id === r.id,
            ).length;
            return [
              reportTitle(r),
              count
                ? E(T("候选 {count} 行，待核验", { count: studioLocale.number(count) }))
                : accepted
                  ? E(T("已采纳 {count} 行", { count: studioLocale.number(accepted) }))
                  : r.processed?.[t.id]
                    ? T("已阅读，暂无符合结局的候选")
                    : T("待提取"),
              btn(
                "stageWork",
                r.processed?.[t.id] ? T("检查更新并提取") : T("仅提取本篇"),
                "flat",
                "extract/" + r.id,
                searchBusy(),
              ) +
                btn(
                  "secondOpinion",
                  "AI 重读并核对数据",
                  "flat",
                  r.id,
                  searchBusy(),
                ),
            ];
          }),
        )
      : note(
          T("第 7 步确认纳入且已关联全文的报告会显示在这里。已有结构化数据可直接在下方导入。"),
        ))
  );
}

function extraction() {
  const t = task();
  return (
    extractionControls(t) +
    candidateView(t) +
    (t.candidates.some((item) => item.matched)
      ? actions(btn("acceptMatched", "批量采纳已定位候选行"))
      : "") +
    note(
      T("每行一个独立研究或一个网络干预臂。比值默认填原值，SE 用对数尺度。固定时点概率填 0–1，SE 用 logit 尺度。"),
    ) +
    actions(
      '<input id="file" type="file" accept=".xlsx,.csv,.tsv">',
      btn("preview", "预览导入"),
      '<a class="btn" href="/api/v10' +
        path() +
        "/template/" +
        aid +
        T('">下载 Excel 模板与数据</a>'),
    ) +
    '<div id="datagrid">' +
    dataGrid(t.rows) +
    "</div>" +
    actions(
      btn("addRow", "＋ 添加一行"),
      btn("saveRows", "保存数据", "primary"),
      btn("saveCheck", "保存并校验 →"),
    ) +
    summary(
      "从 Excel 粘贴（按当前列顺序，不含表头）",
      area("paste", "", "") + actions(btn("paste", "追加数据")),
    ) +
    (t.preview ? summary("未经采纳的候选预分析", json(t.preview)) : "")
  );
}
function readRows() {
  const rows = [];
  document.querySelectorAll("[data-row]").forEach((e) => {
    const i = +e.dataset.row;
    rows[i] ??= { ...task().rows[i] };
    rows[i][e.dataset.col] = e.value.trim();
  });
  return rows;
}
function redraw(rows) {
  task().rows = rows;
  $("datagrid").innerHTML = dataGrid(rows);
  dirty = true;
}
const estimateCell = (r) =>
  r?.estimate == null
    ? "—"
    : E(
        Number(r.estimate).toPrecision(5) +
          " [" +
          Number(r.lo).toPrecision(5) +
          ", " +
          Number(r.hi).toPrecision(5) +
          "]",
      );
const registrationLabel = (value) =>
  ({
    before_first_run: T("首次计算前登记"),
    after_first_run: T("首次计算后登记"),
  })[value] || T("未记录登记时间");

function scenarioForm(s) {
  const plans = s.sensitivity || [];
  const ids = [
    ...new Set(
      task()
        .rows.map((row) => row.study_id)
        .filter(Boolean),
    ),
  ];
  return (
    '<details id="sensitivityPlan"' +
    (plans.length ? " open" : "") +
    ">" +
    "<summary>" + T("登记敏感性分析（按研究 ID 排除）") + "</summary>" +
    note(
      T("每行填写一个研究 ID。排除网状试验时会同时移除其全部干预臂。保存后重新计算会同时生成主分析和情景结果。"),
    ) +
    summary(
      "查看当前研究 ID",
      "<p>" + E(ids.join("、") || T("请先保存提取数据")) + "</p>",
    ) +
    Array.from({ length: 3 }, (_, i) => {
      const plan = plans[i] || {};
      return (
        "<h3>情景 " +
        (i + 1) +
        (plans[i] ? " · " + registrationLabel(plan.registered) : "") +
        "</h3>" +
        grid(
          input(
            "scenarioName" + i,
            "名称",
            plan.name || "",
            "例如 排除高偏倚风险研究",
          ),
          area(
            "scenarioIDs" + i,
            "排除的研究 ID",
            (plan.exclude || []).join("\n"),
          ),
          area("scenarioReason" + i, "排除依据", plan.reason || ""),
        )
      );
    }).join("") +
    actions(btn("saveSensitivity", "保存敏感性分析方案", "primary")) +
    "</details>"
  );
}

function scenarioResults(r) {
  if (!r?.scenarios?.length) return "";
  const main = p.outcomes.filter((row) => row.task === aid);
  return (
    T("<h2>敏感性分析</h2>") +
    r.scenarios
      .map((s) => {
        const components = new Set(
          [...main, ...s.estimates].map((row) => row.component),
        );
        const rows = [...components].map((label) => [
          E(label || r.spec.metric),
          estimateCell(main.find((row) => row.component === label)),
          estimateCell(s.estimates.find((row) => row.component === label)),
        ]);
        return (
          "<h3>" +
          E(s.name) +
          "</h3>" +
          note(registrationLabel(s.registered) + " · " + s.reason) +
          "<p>" +
          E(
            T("排除 {excluded} · 主分析 k={main} · 情景 {scenario}", {
              excluded: s.excluded_studies.join("、") || "—",
              main: studioLocale.number(r.k),
              scenario:
                s.k == null
                  ? T("暂不可估计")
                  : "k=" + studioLocale.number(s.k) + " · " + s.method,
            }),
          ) +
          "</p>" +
          (s.detail ? note(s.detail, "warn") : "") +
          table(
            [T("指标或比较"), T("主分析 [95% CI]"), T("敏感性分析 [95% CI]")],
            rows,
          ) +
          (s.warnings?.length
            ? summary(
                "情景方法学提示",
                "<ul>" +
                  s.warnings.map((x) => "<li>" + E(x) + "</li>").join("") +
                  "</ul>",
              )
            : "")
        );
      })
      .join("")
  );
}

function results() {
  const run = p.results[aid],
    r = run?.result;
  if (!r)
    return note(
      T("当前数据尚未计算，或上游内容已变更。请在第 11 步重新计算。"),
      "warn",
    );
  const num = (x) => (x == null ? "—" : Number(x).toPrecision(4));
  return (
    '<div class="metrics">' +
    Object.entries({
      研究数: r.k,
      模型: r.method,
      ...(r.estimate != null
        ? { 合并值: num(r.estimate), "95% CI": num(r.lo) + " – " + num(r.hi) }
        : {}),
      ...(r.i2 != null ? { "I²": num(r.i2) + "%" } : {}),
      ...(r.prediction_HK
        ? { "95% 预测区间": r.prediction_HK.map(num).join(" – ") }
        : {}),
    })
      .map(
        ([k, v]) =>
          "<div><small>" +
          E(T(k)) +
          '</small><b class="value">' +
          E(v) +
          "</b></div>",
      )
      .join("") +
    "</div>" +
    (r.summary
      ? table(
          [T("诊断指标"), "估计值", "95% CI"],
          r.summary.map((v) => [
            v.label,
            num(v.estimate),
            num(v.lo) + " – " + num(v.hi),
          ]),
        )
      : "") +
    (r.ranks
      ? note(
          "参考干预 " +
            r.spec.reference +
            " · 不一致性检验 " +
            (r.p == null ? "不可估计" : "p = " + num(r.p)),
        )
      : "") +
    r.warnings.map((s) => note(s, "warn")).join("") +
    (r.prediction_HK && r.k < 5
      ? note("预测区间基于近似 t 分布，研究数较少时不稳定。", "warn")
      : "") +
    T('<div class="figure"><img alt="统计结果预览" src="/api/v10/runs/') +
    run.id +
    "/figures/" +
    (r.summary
      ? "sroc"
      : r.spec.metric === "DTA"
        ? "paired"
        : r.edges
          ? "network"
          : "forest") +
    '"></div>' +
    summary("计算结果、区间与模型诊断", json(r)) +
    scenarioResults(r)
  );
}
const queryDraft = () =>
  Object.fromEntries(
    [...app.querySelectorAll("[data-query]")].map((e) => [
      e.dataset.query,
      e.value.trim(),
    ]),
  );

const searchLabels = {
  queued: "等待检索",
  running: "检索中",
  complete: "检索成功",
  incomplete: "部分获取",
  failed: "检索失败",
  unavailable: "来源暂不可用",
  manual: "需人工导入",
  no_query: "缺检索式",
  cancelled: "已中止",
  legacy: "历史记录",
};
const sourceIssues = {
  NEEDS_LOGIN_OR_CAPTCHA: "网站要求登录或完成验证。",
  NEEDS_WEBVPN_LOGIN: "机构浏览器尚未登录。",
  WAF_BLOCKED: "站点限制自动访问。",
  UNSUPPORTED_BY_WEBVPN: "当前机构通道无法访问此来源。",
  TIMEOUT: "等待站点响应超时。",
  NEEDS_MANUAL_EXPORT: "此来源需要从站点导出题录。",
  BROKEN: "页面或检索结果未能读取。",
  ZERO_RESULTS: "站点返回零命中。",
};
const dbName = (db) => meta.search_sources?.[db]?.name || db;
const channels = { api: "API", browser: "浏览器", manual: "人工" };
const jobLabels = {
  running: "执行中",
  done: "已结束",
  paused: "已暂停",
  failed: "执行失败",
  cancelled: "已取消",
  review: "待集中复核",
};
const stamp = (s) =>
  s && !isNaN(Date.parse(s)) ? studioLocale.date(s, { hour12: false }) : "—";
const currentJob = () =>
  liveJob?.pid === p.id && liveJob.id === p.jobs[0]?.id ? liveJob : null;
const searchBusy = () =>
  (currentJob()?.status ?? p.jobs[0]?.status) === "running";
const latestSearch = (db, query) =>
  p.searches.findLast(
    (b) => b.db === db && b.query && (query == null || b.query === query),
  );

function searchPanel(editable) {
  if (p.entry === "table") {
    return note(
      T("可在此补充题录或 PDF，并记录资料来源。数字数据表请到第 8 步导入。"),
    );
  }
  const sources = Object.entries(meta.search_sources || {});
  const count = sources.filter(([db]) => p.queries[db]?.trim()).length;
  const recommended = new Set(routes[p.route].sources);
  const buttons = editable
    ? actions(
        btn(
          "prepareQueries",
          count === sources.length ? "检索式已齐备" : "生成检索式",
          count ? "" : "primary",
          "",
          searchBusy() || count === sources.length,
        ),
        btn("queries", "保存编辑", "", "", searchBusy()),
        btn(
          "runSearch",
          "开始检索",
          count ? "primary" : "",
          "",
          searchBusy() || !count,
        ),
      )
    : actions(
        btn(
          "go",
          count ? T("查看或修改检索式") : T("去第 3 步准备检索式"),
          count ? "" : "primary",
          3,
        ),
        count ? btn("runSearch", "开始检索", "", "", searchBusy()) : "",
        btn("importFrom", "手动导入题录"),
      );
  const advanced = summary(
    "检索选项",
    input("searchLimit", "每库 API 获取上限", 500) +
      check(
        "crossrefBroad",
        "Crossref 改用较宽的书目检索",
        broadProjects.has(p.id),
      ) +
      note(
        T("Crossref 默认在题名和摘要中核对核心词组。建议用英文双引号分别括起两个核心词组。聚焦筛选可能漏掉同义词或缺少摘要的研究，可用宽检索补查。Google 学术保留完整检索式。"),
      ) +
      check("searchApiOnly", "仅使用 API") +
      check("searchRetryIncomplete", "重试上次只获取到部分题录的数据库") +
      note(T("浏览器每次最多获取 200 条。一个来源失败时，其余来源继续。")),
  );
  const editors = sources.map(([db, info]) => {
    const q = p.queries[db] || "";
    const last = latestSearch(db, q);
    const channel = [info.api ? "API" : "", info.browser ? "浏览器" : ""]
      .filter(Boolean)
      .join(" / ");
    return (
      "<label>" +
      E(T(info.name) + (recommended.has(db) ? " · " + T("路线推荐") : "")) +
      "<small>" +
      E(
        [channel, last ? searchLabels[last.status] : T("尚未检索")]
          .filter(Boolean)
          .join(" · "),
      ) +
      "</small>" +
      '<textarea data-query="' +
      E(db) +
      '"' +
      (searchBusy() ? " readonly" : "") +
      ">" +
      E(q) +
      "</textarea></label>"
    );
  });
  return (
    '<div class="search-panel">' +
    note(
      editable
        ? T("先生成或手动填写检索式。核对后点「开始检索」，平台保存当前编辑并直接执行。再次点「生成检索式」只会补齐空白来源。")
        : T("平台使用已保存的检索式。同一检索式和策略可沿用上次结果。先看逐库进度，再勾选要入库的批次。"),
    ) +
    buttons +
    '<p id="queryCount">' +
    E(T(editable ? "当前已填写 {count} / {total} 个来源的检索式" : "已保存 {count} / {total} 个来源的检索式", {
      count: studioLocale.number(count), total: studioLocale.number(sources.length),
    })) +
    "</p>" +
    advanced +
    (!editable &&
    ["crossref", "scholar"].some((db) => {
      const last = latestSearch(db, p.queries[db]?.trim());
      return last && !last.strategy;
    })
      ? note(
          T("Crossref 或 Google 学术有旧版批次。可单库重查，再按时间和检索式勾选新批次。历史题录保持原样。"),
          "warn",
        )
      : "") +
    (editable
      ? '<div class="grid search-editors">' + editors.join("") + "</div>"
      : "") +
    "</div>"
  );
}

function sourceDetail(row) {
  if (row.scanned != null)
    return [
      row.strategy === "focus-v1" ? T("聚焦检索。") : T("宽检索。"),
      row.rule,
      T("实际检查 {scanned} 条，保留 {count} 条候选。", { scanned: studioLocale.number(row.scanned), count: studioLocale.number(row.count) }),
      row.scanned < row.hits ? T("仅检查了部分结果。") : "",
      row.count === 0 && row.hits > 0 ? T("当前没有候选，可用宽检索补查。") : "",
      row.reused ? T("沿用上次结果。") : "",
    ]
      .filter(Boolean)
      .join(" ");
  const known =
    row.status === "complete" ? "" : sourceIssues[row.source_status];
  const derived = {
    complete:
      row.count === 0
        ? T("数据库返回零命中。")
        : T("题录已取得，请在下方核对入库状态。"),
    incomplete:
      row.hits == null
        ? T("已保存取得的题录，数据库未提供可核对的总命中数。")
        : T("本次取得数量少于总命中，可能受获取上限或连接中断影响。"),
    manual: T("当前检索选项没有可用的自动通道。"),
    failed: T("请检查网络或数据库连接设置后重试。"),
    no_query: T("没有保存这个数据库的检索式。"),
    cancelled: T("本轮中止。此前已保存的批次保留。"),
  }[row.status];
  return [
    ...new Set(
      [
        T(known),
        jobMessage(row.detail),
        row.query && ["crossref", "scholar"].includes(row.db) && !row.strategy
          ? T("旧版检索记录，建议按新策略重查。")
          : "",
        derived,
        row.reused ? T("沿用上次结果。") : "",
      ].filter(Boolean),
    ),
  ].join(" ");
}

function stagedPanel() {
  const pending = p.searches.filter((b) => b.import_state === "pending");
  if (!pending.length) return "";
  return (
    T('<div class="staged-box"><h2>选择数据库和批次入库</h2>') +
    note(
      T("检索取得的题录先保存在待导入区。勾选需要的批次再确认，未勾选的批次可以稍后处理。"),
    ) +
    table(
      [T("选择"), T("数据库"), T("批次时间"), T("待导入题录")],
      [...pending]
        .reverse()
        .map((b) => [
          '<input type="checkbox" data-batch="' +
            E(b.id) +
            '" aria-label="' +
            E(T("选择 {source} 的批次", { source: dbName(b.db) })) +
            '">',
          E(dbName(b.db)) +
            (b.query
              ? summary(
                  b.rule
                    ? b.strategy === "focus-v1"
                      ? T("聚焦检索")
                      : T("宽检索")
                    : T("查看检索式"),
                  "<pre>" +
                    E(b.used_query || b.query) +
                    "</pre>" +
                    (b.rule ? note(b.rule) : ""),
                )
              : ""),
          E(stamp(b.stamp)),
          b.count +
            (b.export_filename
              ? "<br><small>" + E(b.export_filename) + "</small>"
              : ""),
        ]),
    ) +
    actions(
      btn("importBatches", "导入选中批次", "primary", "", searchBusy()),
      btn("selectBatches", "全选"),
      btn("selectBatches", "清空选择", "", "clear"),
    ) +
    "</div>"
  );
}

const exportHelp = {
  vip: "打开高级检索或检索式检索页，按字段设置两个概念组。选中记录，点「导出题录」，优先选 EndNote 或 RefWorks。",
  wos: "在 Web of Science Core Collection 检索，勾选记录或添加到标记结果列表，导出 RIS 或纯文本，优先选完整记录。数量较多时分批下载。",
  cochrane:
    "运行检索后打开 Trials，核对 CENTRAL 条数，再用 Export selected citations 下载 RIS。导出项需要相应订阅。",
  epistemonikos:
    "在高级检索运行布尔式。按用途查看 Systematic Reviews 或 Primary Studies，下载站点提供的 RIS；若站点没有显示导出选项，可保存已核对的题录为 CSV。",
  chictr:
    "在官方项目查询页手动检索，或使用 WHO ICTRP 查注册记录。若页面没有导出按钮，可将已核对的题名、公开链接和注册号整理为 CSV（title、url、id）。",
};
function manualSearch(db) {
  const source = meta.search_sources?.[db];
  if (!source) return "";
  const q = p.queries[db]?.trim();
  return (
    actions(
      '<a class="btn" target="_blank" rel="noopener" href="' +
        E(source.url) +
        '">'+
        E(T("打开 {source}", { source: T(source.name) })) +
        " ↗</a>",
    ) +
    (exportHelp[db] ? note(exportHelp[db]) : "") +
    (q
      ? T('<label>已保存检索式<textarea id="manualQuery" readonly>') +
        E(q) +
        "</textarea></label>" +
        actions(btn("copyQuery", "复制检索式"))
      : note(T("该库还没有保存检索式，可先回第 3 步填写。")))
  );
}

async function copyToClipboard(text, status) {
  if (!text) throw Error(T("没有可复制的内容"));
  try {
    await navigator.clipboard.writeText(text);
    notify(status);
  } catch {
    dialog(
      T("复制文字"),
      T('<label>请选中并复制<textarea id="copyText" readonly>') +
        E(text) +
        "</textarea></label>",
    );
    $("copyText").select();
  }
}

function progressPanel(job) {
  const rows = job?.search_steps && Object.values(job.search_steps);
  const busy = searchBusy();
  const pending = ["queued", "running"];
  const canRetry = [
    "manual",
    "unavailable",
    "incomplete",
    "failed",
    "cancelled",
    "queued",
    "running",
  ];
  const seen = new Set(rows?.map((row) => row.db));
  const remaining = Object.keys(meta.search_sources || {})
    .filter((db) => !seen.has(db))
    .map(
      (db) =>
        latestSearch(db, p.queries[db]?.trim()) || {
          db,
          status: p.queries[db]?.trim() ? "waiting" : "no_query",
        },
    );
  const lines = [...(rows || []), ...remaining].map((row) => {
    const stopped = !busy && pending.includes(row.status);
    const retry =
      !busy && canRetry.includes(row.status) && p.queries[row.db]?.trim();
    const seconds = row.assist_until
      ? Math.max(0, Math.ceil(row.assist_until - Date.now() / 1000))
      : 0;
    const label = seconds
      ? T("待协助 {seconds} 秒", { seconds: studioLocale.number(seconds) })
      : stopped
        ? T("本轮未完成")
        : row.scanned != null && row.status === "incomplete"
          ? T("已查部分")
          : searchLabels[row.status] || T("未检索");
    return [
      E(dbName(row.db)),
      '<span class="state-chip" data-state="' +
        E(stopped ? "cancelled" : row.status) +
        '">' +
        E(T(label)) +
        "</span>",
      E(T(channels[row.channel] || "—")),
      ...[row.hits, row.scanned, row.count].map((count) => count == null ? "—" : studioLocale.number(count)),
      E(
        (rows && !seen.has(row.db) && row.query ? T("上次记录。 ") : "") +
          (seconds ? T(row.assistance) : sourceDetail(row) || "—"),
      ) +
        (row.guidance
          ? summary("AI 建议", "<p>" + E(row.guidance) + "</p>")
          : ""),
      '<div class="record-actions">' +
        (retry
          ? btn("retrySearch", "重试", "flat", row.db)
          : !busy &&
              p.queries[row.db]?.trim() &&
              ["crossref", "scholar"].includes(row.db)
            ? btn("retrySearch", "单库检索", "flat", row.db)
            : "") +
        btn("importFrom", "导入题录", "flat", row.db) +
        btn(
          "adaptSearch",
          "AI 辅助重查",
          "flat",
          row.db,
          busy || !p.queries[row.db]?.trim(),
        ) +
        btn(
          "secondOpinion",
          "AI 诊断检索式",
          "flat",
          row.db,
          busy || !p.queries[row.db]?.trim(),
        ) +
        (row.status === "no_query" ? btn("go", "填写检索式", "flat", 3) : "") +
        "</div>",
    ];
  });
  const planned = rows?.filter((row) => row.status !== "no_query") || [];
  const finished = planned.filter(
    (row) => !pending.includes(row.status) && row.status !== "cancelled",
  );
  const counts = [
    ["complete", T("成功")],
    ["incomplete", T("部分获取")],
    ["unavailable", T("不可用")],
    ["failed", T("失败")],
    ["manual", T("待人工导入")],
  ];
  const meter = rows
    ? '<div class="progress-box"><progress value="' +
      finished.length +
      '" max="' +
      Math.max(planned.length, 1) +
      T('" aria-label="数据库处理进度"></progress>') +
      '<p aria-live="polite">' +
      (busy ? T("本轮进度") : T("本轮结果")) +
      " · " + E(T("已处理 {finished} / {planned} 个来源", {
        finished: studioLocale.number(finished.length), planned: studioLocale.number(planned.length),
      })) + " · " +
      counts
        .map(
          ([key, label]) =>
            label + " " + finished.filter((b) => b.status === key).length,
        )
        .join(" · ") +
      " · " + E(T("缺检索式 {count}", { count: studioLocale.number(rows.length - planned.length) })) +
      "</p></div>"
    : note(
        p.searches.some((b) => b.query)
          ? T("显示各来源最近一次使用当前检索式的结果。")
          : T("启动后，这里显示每个来源的进度、命中数和处理方式。"),
      );
  return (
    meter +
    note(
      T("站点返回量包括宽泛匹配。实际检查量按来源记录，横线表示未提供。候选是本批取得的题录，勾选入库后才进入去重。"),
    ) +
    table(
      ["数据库", "状态", T("通道"), T("站点返回"), T("已检查"), T("候选"), "说明", T("处理")],
      lines,
    )
  );
}

function searchHistory() {
  if (!p.searches.length) return T("<p>暂无检索或导入批次。</p>");
  return summary(
    T("检索与导入历史（{count} 条）", { count: studioLocale.number(p.searches.length) }),
    table(
      ["来源", "时间", T("方式"), "站点返回", "候选", T("状态与详情")],
      [...p.searches]
        .reverse()
        .map((b) => [
          E(dbName(b.db)),
          E(stamp(b.stamp)),
          b.export_filename
            ? E(T("数据库导出文件 · {file}", { file: b.export_filename }))
            : b.filename
              ? T("文件导入")
              : E(channels[b.channel] || "—"),
          b.hits ?? "—",
          b.count,
          b.filename
            ? E(T("已导入 · {file}", { file: b.filename }))
            : E(searchLabels[b.status] || b.status) +
              (b.import_state
                ? " · " + (b.import_state === "pending" ? T("待选入库") : T("已入库"))
                : "") +
              (b.query
                ? summary(
                    "查看本次检索记录",
                    "<p>" +
                      E(sourceDetail(b)) +
                      "</p>" +
                      (b.guidance ? note(T("AI 建议 · {text}", { text: b.guidance })) : "") +
                      T("<strong>保存的检索式</strong><pre>") +
                      E(b.query) +
                      "</pre>" +
                      (b.used_query && b.used_query !== b.query
                        ? T("<strong>站点实际使用</strong><pre>") +
                          E(b.used_query) +
                          "</pre>"
                        : ""),
                  )
                : ""),
        ]),
    ),
  );
}

function content(n) {
  const t = task(),
    s = t.spec,
    r = routes[s.route];
  if (n === 1)
    return (
      note(r.framework + " · " + T(r.example)) +
      grid(
        input("title", "课题名称", p.title),
        select(
          "strict",
          "复核方式",
          { false: T("单人集中复核"), true: "双人独立复核记录" },
          p.strict,
        ),
      ) +
      area("q", "研究问题", p.question) +
      actions(
        btn("saveInfo", "保存研究问题", "primary"),
        btn("addTask", "添加结局或其他路线"),
      ) +
      "<h2>" +
      E(T(r.title)) +
      " · " +
      E(T(r.metrics[s.metric].name)) +
      "</h2>" +
      specForm(s)
    );
  if (n === 2)
    return (
      note(
        T("方案字段采用 {framework}。修改研究问题或方案会重置纳排决定，旧版本可从历史恢复。", {
          framework: r.framework,
        }),
        "warn",
      ) +
      actions(btn("plan", "AI 起草研究方案")) +
      '<div class="grid">' +
      [
        ...new Set([
          ...r.protocol,
          "纳入标准",
          "排除标准",
          "主要结局",
          "次要结局",
          "统计计划",
          ...Object.keys(p.protocol),
        ]),
      ]
        .map(
          (k) =>
            "<label>" +
            E(T(k)) +
            '<textarea data-proto="' +
            E(k) +
            '">' +
            E(p.protocol[k]) +
            "</textarea></label>",
        )
        .join("") +
      "</div>" +
      actions(btn("saveProtocol", T("保存方案并继续"), "primary"))
    );

  if (n === 3) return searchPanel(true);
  if (n === 4)
    return (
      searchPanel(false) +
      (p.entry === "table"
        ? ""
        : T('<h2>逐库检索进度</h2><div id="liveSearch">') +
          progressPanel(currentJob()) +
          "</div>") +
      stagedPanel() +
      T('<div id="manual-import"><h2>手动导入</h2>') +
      note(
        T("已有 RIS、NBIB、BibTeX、EndNote、Excel 题录或 PDF 时，选来源和文件，再点「导入文件」。多个数据库的文件建议按来源分批导入。"),
      ) +
      actions(
        select(
          "db",
          "题录或 PDF 来源",
          Object.fromEntries(
            meta.sources.map((db) => [
              db,
              db === "manual" ? T("手动取得（其他来源）") : dbName(db),
            ]),
          ),
          "manual",
        ),
      ) +
      '<div id="manualSearch"></div>' +
      actions(
        T('<label>选择题录或 PDF<input type="file" id="papers" multiple></label>'),
        btn("papers", "导入文件", "", "", searchBusy()),
        btn("citationExport", "添加导出题录到待入库", "flat", "", searchBusy()),
      ) +
      '<div id="importFeedback" aria-live="polite">' +
      workflowFeedback(p.id, 4, true) +
      "</div></div>" +
      searchHistory()
    );
  if (n === 5) return dedupPanel();
  if (n <= 7) return records(n);
  if (n === 8) return extraction();
  if (n === 9) {
    const ids = [...new Set(t.rows.map((x) => x.study_id).filter(Boolean))];
    const domains = meta.domains[s.tool].split("|");
    return (
      note(
        T("{tool} · 以下栏目用于保存原版工具的评价记录，系统不会代替研究者给出正式等级。", {tool: s.tool}),
      ) +
      (ids.length
        ? ids
            .map((id, i) =>
              summary(
                id,
                '<div class="grid">' +
                  [...domains, "总体判断", "依据与原文定位", "工具版本"]
                    .map(
                      (k, j) =>
                        "<label>" +
                        E(T(k)) +
                        '<input data-study="' +
                        E(id) +
                        '" data-domain="' +
                        k +
                        '" value="' +
                        E(t.appraisal[id]?.[k]) +
                        '"></label>',
                    )
                    .join("") +
                  "</div>",
              ),
            )
            .join("") + actions(btn("rob", "保存评价", "primary"))
        : note("请先在第 8 步保存研究数据。"))
    );
  }
  if (n === 10)
    return (
      note(
        "每个任务只合并相容的数据。不同时间点、设计、单位、阈值或调整程度请分开建任务。",
      ) +
      actions(
        btn("validate", T("开始校验"), "primary"),
        btn("go", T("返回提取表"), "", 8),
      ) +
      '<div id="checked"></div>'
    );
  if (n === 11)
    return (
      actions(
        btn("run", T("运行 ") + E(s.metric) + T(" 分析"), "primary"),
        btn("go", "调整统计方案", "", 1),
      ) +
      scenarioForm(s) +
      results()
    );
  if (n === 12)
    return (
      results() +
      T('<h2>证据确定性记录</h2><div class="grid">') +
      [
        "评价框架",
        "偏倚风险",
        "不一致性",
        "间接性",
        "不精确性",
        "发表偏倚",
        "其他理由",
        "最终等级",
      ]
        .map(
          (k) =>
            "<label>" +
            E(T(k)) +
            '<input data-grade="' +
            k +
            '" value="' +
            E(t.certainty[k]) +
            '"></label>',
        )
        .join("") +
      "</div>" +
      actions(btn("grade", "保存评价", "primary"))
    );
  if (n === 13) return reviewPanel();
  return T('<div id="figures">正在核对可用图形…</div>');
}
function reviewPanel() {
  const r = p.review;
  return (
    T('<div class="metrics"><div><small>必须处理</small><b class="value">') +
    r.blockers.length +
    T('</b></div><div><small>方法学提示</small><b class="value">') +
    r.notes.length +
    T('</b></div><div><small>已计算任务</small><b class="value">') +
    Object.keys(r.runs).length +
    " / " +
    p.tasks.length +
    "</b></div></div>" +
    T("<h2>结局汇总</h2>") +
    table(
      [
        "结局",
        "指标或比较",
        T("时间与单位"),
        "模型",
        "研究数",
        T("效应 [95% CI]"),
        T("任务级确定性"),
      ],
      p.outcomes.map((row) => [
        btn("outcomeResults", E(row.outcome), "flat", row.task),
        E(row.component || row.metric),
        E([row.timepoint, row.unit].filter(Boolean).join(" · ") || "—"),
        E(row.method || T("待计算")),
        E(row.studies ?? "—"),
        row.status === "descriptive" ? T("仅描述") : estimateCell(row),
        E(
          [row.certainty_framework, row.certainty_grade]
            .filter(Boolean)
            .join(" · ") || "—",
        ),
      ]),
    ) +
    (p.legacy ? note(p.legacy.warning, "warn") : "") +
    (p.reports.some((v) => v.ai_screen || v.ai_full)
      ? actions(
          btn("adopt", "集中采纳明确建议并重算", "primary"),
          btn("go", "逐项核对报告", "", 7),
        ) +
        summary(
          "筛选候选与全文意见",
          json(
            p.reports
              .filter((v) => v.ai_screen || v.ai_full)
              .map((v) => ({
                id: v.id,
                title: v.title,
                screen: v.ai_screen,
                full: v.ai_full,
              })),
          ),
        )
      : "") +
    r.blockers.map((x) => note(jobMessage(x), "bad")).join("") +
    r.notes.map((x) => note(jobMessage(x), "warn")).join("") +
    actions(
      btn("go", "筛选与全文", "flat", 7),
      btn("go", "提取与证据", "flat", 8),
      btn("go", "偏倚评价", "flat", 9),
      btn("go", "主分析", "flat", 11),
    ) +
    p.tasks
      .map(
        (t) =>
          "<h3>" +
          E(t.spec.outcome || t.spec.metric) +
          "</h3>" +
          btn("switch", "查看该任务", "flat", t.id) +
          (t.preview ? summary("候选预分析", json(t.preview)) : ""),
      )
      .join("") +
    (p.strict
      ? summary(
          "双人独立复核记录",
          area(
            "proof",
            "输入双人独立提取记录 JSON，含 a、b、first、second 和 resolution，first/second 为各自提取的完整数组。",
          ) + btn("proof", "核验当前任务"),
        )
      : "") +
    (r.confirmed
      ? note(T("复核人 {name} · 版本 {rev}", { name: r.confirmed.name, rev: studioLocale.number(p.rev) })) +
        actions(btn("go", "进入图形与成果 →", "primary", 14))
      : r.blockers.length
        ? ""
        : input("reviewer", "复核人") +
          area(
            "reason",
            "确认纳排、各结局输入数据、统计假设与上述提示的处理说明",
          ) +
          actions(btn("confirm", "确认当前全部分析", "primary")))
  );
}
function style() {
  return {
    theme: value("theme"),
    locale: value("figureLocale") || "en-US",
    width: +value("width"),
    decimals: +value("decimals"),
    size: +value("font"),
    dpi: +value("dpi"),
    title: value("ftitle"),
    caption: value("caption"),
  };
}
async function gallery() {
  const run = p.results[aid];
  if (!run) {
    $("figures").innerHTML = note("没有当前版本的统计结果。", "warn");
    return;
  }
  const list = await request("/runs/" + run.id + "/figures");
  if (!$("figures") || p.results[aid]?.id !== run.id) return;
  $("figures").innerHTML =
    '<div class="grid three">' +
    select(
      "kind",
      "当前图形",
      Object.fromEntries(list.map((k) => [k, figNames[k]])),
    ) +
    select("theme", "配色", {
      lancet: "Lancet",
      nejm: "NEJM",
      jama: "JAMA",
      classic: T("黑白"),
    }) +
    select("figureLocale", "成果语言", { "en-US": "English", "zh-CN": "简体中文" }, "en-US") +
    select("dpi", "位图 DPI", obj([300, 600, 1200]), 600) +
    input("width", "宽度 mm", 180) +
    input("decimals", "小数位数", 3) +
    input("font", "字号 pt", 8) +
    input("ftitle", "图题", "", spec().outcome) +
    input("caption", "图注") +
    "</div>" +
    actions(btn("redraw", "更新预览", "primary")) +
    T('<div class="figure"><img id="plot" alt="图形加载失败，请调整参数"></div><div id="downloads"></div><h2>课题成果包</h2>') +
    (p.review.confirmed
      ? actions(
          ...["svg", "pdf", "tiff", "png"].map((k) =>
            check("fmt" + k, k.toUpperCase(), k !== "png"),
          ),
          btn("export", "导出全部分析 ZIP", "primary"),
        )
      : note("尚未确认，仅供内部预览。请先在第 13 步完成集中复核。")) +
    note(
      T("成果包采用当前配色与尺寸，自定义图题和图注只用于当前选中的图。论文部分仅包含结构与引用索引。"),
    );
  draw();
}
function draw() {
  const url =
    "/api/v10/runs/" +
    p.results[aid].id +
    "/figures/" +
    value("kind") +
    "?" +
    new URLSearchParams(style());
  $("plot").src = url;
  $("downloads").innerHTML = p.review.confirmed
    ? actions(
        ...["svg", "pdf", "png", "tiff"].map(
          (k) =>
            '<a class="btn" href="' +
            E(url) +
            "&fmt=" +
            k +
            '&download=true">' +
            k.toUpperCase() +
            "</a>",
        ),
      )
    : "";
}
let rEnvironment;
async function checkComponents(target, s) {
  if (s.route !== "B" && !["GLMM", "MH_RR_DL"].includes(s.model)) return;
  const required = [
    "jsonlite",
    s.route === "B" ? "netmeta" : s.route === "C" ? "lme4" : "meta",
  ];
  try {
    rEnvironment ??= request("/environment");
    const versions = await rEnvironment;
    const missing = required.filter(
      (name) => !versions[name] || versions[name] === "missing",
    );
    if (missing.length)
      throw Error(T("当前路线缺少 R 组件 {packages}", { packages: missing.join(", ") }));
    target.textContent = T("{packages} 已就绪", {
      packages: required.map((name) => name + " " + versions[name]).join(" · "),
    });
  } catch (e) {
    target.innerHTML = note(e.message, "warn") + btn("env", "检查统计环境");
  }
}
function workflowFeedback(
  pid,
  n,
  imports = false,
  message = "",
  kind = "error",
) {
  const key = "studio-feedback/" + pid + "/" + n + (imports ? "/files" : "");
  let lines = [];
  try {
    lines = JSON.parse(sessionStorage.getItem(key) || "[]");
    if (message) {
      lines.unshift({ message, kind, stamp: new Date().toISOString() });
      sessionStorage.setItem(key, JSON.stringify(lines.slice(0, 12)));
    }
  } catch {
    if (message)
      lines.unshift({ message, kind, stamp: new Date().toISOString() });
  }
  return lines
    .slice(0, 12)
    .map(
      (line) =>
        '<div class="feedback ' +
        (line.kind === "error" ? "bad" : "notice") +
        '">' +
        "<small>" +
        E(stamp(line.stamp)) +
        "</small> " +
        E(T(line.message)) +
        "</div>",
    )
    .join("");
}

function stageGuide() {
  const c = p.counts;
  const t = task();
  const hasResult = !!p.results[aid];
  const validated =
    validation?.pid === p.id &&
    validation.aid === aid &&
    validation.rev === p.rev;
  const tableOnly = p.entry === "table" && !c;
  switch (step) {
    case 1:
      return [
        "确认研究问题、路线和主要结局后，保存本页，再进入研究方案。",
        T("打开研究方案"),
        "go",
        2,
      ];
    case 2:
      return [
        p.workflow[1].status === "done"
          ? T("已有保存的方案。修改后请先保存。")
          : T("先填纳排标准、结局与统计计划，再保存方案。"),
        "保存方案并继续",
        "saveProtocol",
        tableOnly ? 8 : p.entry === "papers" ? 4 : 3,
      ];
    case 3:
      if (tableOnly)
        return [
          "本课题已有结构化数据，可直接导入数字表。",
          T("前往数据提取"),
          "go",
          8,
        ];
      return [
        "核对检索式后点「开始检索」。运行过程会显示在第 4 步。",
        T("查看检索与导入页"),
        "go",
        4,
      ];
    case 4:
      if (searchBusy())
        return ["后台任务正在执行，可查看逐库状态和人工协助倒计时。"];
      if (p.searches.some((b) => b.import_state === "pending"))
        return [
          "请在「选择数据库和批次入库」中勾选要使用的题录，再检查去重结果。",
          c?.unique ? T("检查已入库的报告") : "",
          c?.unique ? "go" : "",
          5,
        ];
      return c?.unique
        ? [
            T("课题已有 {count} 篇唯一报告，可以检查去重结果。", {
              count: studioLocale.number(c.unique),
            }),
            T("检查去重结果"),
            "go",
            5,
          ]
        : tableOnly
          ? ["已有数字表的课题可以直接进入提取。", "前往数据提取", "go", 8]
          : [
              "当前还没有题录。请核对逐库状态。零命中时可调整检索式，已有题录可在本页导入。",
              T("返回检索策略"),
              "go",
              3,
            ];
    case 5:
      if (!c?.unique)
        return [
          "请先选库入库或导入文件，再检查重复。",
          T("返回检索与导入"),
          "go",
          4,
        ];
      return p.dedup_confirmed
        ? ["去重已确认，可开始题名摘要筛选。", T("进入题名摘要筛选"), "go", 6]
        : ["系统已合并明显重复。可运行 AI 检查，再确认其余报告的处理决定。"];
    case 6:
      if (c?.unique && !p.dedup_confirmed && c.screened < c.unique)
        return [
          "开始新一轮 AI 筛选前，请先确认去重。",
          T("返回去重与研究识别"),
          "go",
          5,
        ];
      return c?.unique && c.screened === c.unique
        ? [
            T("初筛已保存。共有 {count} 篇进入全文阶段。", {
              count: studioLocale.number(c.sought),
            }),
            T("进入全文审查"),
            "go",
            7,
          ]
        : c?.unique
          ? [
              T("还有 {count} 篇待筛选。选择纳入或排除，并保存本页决定。", {
                count: studioLocale.number(c.unique - c.screened),
              }),
              T("保存本页初筛"),
              "screen",
            ]
          : ["请先导入题录。", "返回检索与导入", "go", 4];
    case 7:
      if (!c) return ["请先导入题录。", "返回检索与导入", "go", 4];
      if (c.screened < c.unique)
        return ["请先完成并保存题名摘要筛选。", T("返回初筛"), "go", 6];
      return p.workflow[6].status === "done"
        ? [
            T("全文决定已保存。已纳入 {count} 篇报告，可继续提取。", {
              count: studioLocale.number(c.included_reports),
            }),
            T("进入提取与核验"),
            "go",
            8,
          ]
        : [
            "关联全文 PDF 后选择全文决定。排除或未取得全文时填写原因。",
            "保存本页全文决定",
            "screen",
          ];
    case 8:
      return [
        t.rows.length
          ? T("当前任务已有 {count} 行数据。核对研究 ID、时间点和数据来源后保存。", {
              count: studioLocale.number(t.rows.length),
            })
          : T("导入 Excel / CSV，或手动添加数据行。保存后可开始校验。"),
        "保存并校验数据",
        "saveCheck",
      ];
    case 9:
      return t.rows.length
        ? [
            "按本路线的工具填写各研究的判断与原文依据。",
            T("保存评价并检查数据"),
            "rob",
          ]
        : [
            "需要先保存研究数据，平台才能列出待评价的研究。",
            "返回提取表",
            "go",
            8,
          ];
    case 10:
      if (!t.rows.length)
        return ["请先保存提取数据，再校验。", "返回提取表", "go", 8];
      return validated
        ? [
            "当前数据版本已通过结构校验。请核对校验提示后开始主分析。",
            "进入主分析",
            "go",
            11,
          ]
        : [
            "运行校验，检查统计输入是否满足当前路线要求。",
            "开始校验",
            "validate",
          ];
    case 11:
      if (!t.rows.length)
        return ["当前任务缺少已保存的研究数据。", "返回提取表", "go", 8];
      return hasResult
        ? [
            "当前任务已有计算结果。核对合并效应、研究数与模型提示。",
            T("查看补充分析"),
            "go",
            12,
          ]
        : [
            "运行当前任务的主分析，完成后这里会显示效应量和分析提示。",
            T("运行主分析"),
            "run",
          ];
    case 12:
      return hasResult
        ? [
            "核对可用的补充结果。如已做证据确定性评价，可在下方记录。",
            T("进入集中复核"),
            "go",
            13,
          ]
        : [
            "先运行主分析，平台才能展示可用的补充结果。",
            T("返回主分析"),
            "go",
            11,
          ];
    case 13:
      if (p.review.confirmed)
        return [
          "当前版本已复核，可预览并导出成果。",
          T("打开图形与成果"),
          "go",
          14,
        ];
      return [
        p.review.blockers.length
          ? T("还有 {count} 项阻塞。请处理下方列出的事项。", {
              count: studioLocale.number(p.review.blockers.length),
            })
          : "填写复核人和说明，确认当前版本后进入成果页。",
      ];
    default:
      return p.review.confirmed
        ? ["选择图形和格式，预览无误后导出成果包。", "导出图形与成果", "export"]
        : [
            "当前可以预览，完成集中复核后可导出正式成果。",
            "返回集中复核",
            "go",
            13,
          ];
  }
}

function operationHistory() {
  return p.history.length
    ? summary(
        "项目版本记录",
        table(
          ["版本", "时间", "操作"],
          p.history
            .slice(0, 12)
            .map((v) => [v.rev, E(stamp(v.stamp)), E(v.reason)]),
        ),
      )
    : "";
}

const workflowGroups = [
  ["研究设计", 2],
  ["证据获取", 7],
  ["证据整理", 10],
  ["统计分析", 12],
  ["研究成果", 14],
];
const shortSteps = [
  "问题",
  "方案",
  "检索式",
  "检索导入",
  "去重",
  "初筛",
  "全文",
  "提取",
  "偏倚",
  "校验",
  "主分析",
  "补充分析",
  "复核",
  "出图",
];
const stepStates = {
  done: "已完成",
  skip: "已跳过",
  ready: "可执行",
  pending: "待完成",
};

function workflowGroupsHTML(route, compact = false) {
  return workflowGroups
    .map(([group, last], i) => {
      const first = i ? workflowGroups[i - 1][1] : 0;
      const controls = p.workflow
        .slice(first, last)
        .map(({ step: n, status }) => {
          const active = n === step;
          const label = route.steps[n - 1];
          const badge = status === "done" ? "✓" : status === "skip" ? "—" : n;
          return (
            '<button type="button" class="workflow-step ' +
            E(status) +
            (active ? " active" : "") +
            '" data-do="go" data-val="' +
            n +
            '" title="' +
            E(T(label) + " · " + T(stepStates[status])) +
            '" aria-label="' +
            E(studioLocale.language() === "zh-CN"
              ? "第 " + n + " 步 " + label + "，" + stepStates[status]
              : "Step " + n + " " + T(label) + ", " + T(stepStates[status])) +
            '"' +
            (active ? ' aria-current="step"' : "") +
            '><span class="step-number" aria-hidden="true">' +
            badge +
            "</span><span>" +
            E(T(compact ? shortSteps[n - 1] : label)) +
            "</span></button>"
          );
        })
        .join("");
      return (
        '<div class="workflow-group' +
        (step > first && step <= last ? " is-current" : "") +
        '"><div class="group-label">' +
        E(T(group)) +
        '</div><div class="group-steps">' +
        controls +
        "</div></div>"
      );
    })
    .join("");
}

function keepCurrentInView(container, horizontal = false) {
  const current = container.querySelector('[aria-current="step"]');
  if (!current || !container.clientWidth) return;
  const bounds = container.getBoundingClientRect();
  const item = current.getBoundingClientRect();
  if (horizontal) {
    if (item.right > bounds.right)
      container.scrollLeft += item.right - bounds.right + 8;
    if (item.left < bounds.left)
      container.scrollLeft += item.left - bounds.left - 8;
  } else {
    if (item.bottom > bounds.bottom)
      container.scrollTop += item.bottom - bounds.bottom + 8;
    if (item.top < bounds.top) container.scrollTop += item.top - bounds.top - 8;
  }
}

function renderWorkspace(route) {
  const picker = $("projectPicker");
  if (p) projectTitles.set(p.id, p.title);
  picker.innerHTML = projectTitles.size
    ? select(
        "workspaceProject",
        "当前研究课题",
        { "": "选择课题", ...Object.fromEntries(projectTitles) },
        p?.id ?? "",
      )
    : "";
  const nav = $("workflowNav");
  const offset = nav.scrollTop;
  nav.innerHTML = route
    ? workflowGroupsHTML(route) +
      T("<p class=\"sidebar-reserve\">15. 论文工作台（预留）</p>")
    : "";
  nav.scrollTop = offset;
  keepCurrentInView(nav);
}

function render() {
  clearTimeout(jobTimer);
  const s = task().spec;
  const route = routes[s.route];
  const skip = p.entry === "table" && !p.counts;
  const [guide, nextLabel, nextAction, nextTarget] = stageGuide();
  const offset = $("workflowTrack")?.scrollLeft ?? 0;
  const completed = p.workflow.filter((item) => item.status === "done").length;
  const status = p.workflow[step - 1].status;
  renderWorkspace(route);
  app.innerHTML =
    '<header class="page-head"><div class="project-title"><h1>' +
    E(p.title) +
    "</h1><p>" +
    E(T(route.title)) +
    " · " +
    E(T(entries[p.entry])) +
    T(" · 版本 ") +
    p.rev +
    '</p></div><div class="row">' +
    btn("expert", expert ? "专家模式" : "新手模式") +
    btn("history", "版本历史") +
    btn("auto", "自动运行", "primary") +
    '</div></header><nav class="workflow-progress" aria-label="' + E(T("全流程进度")) + '">' +
    '<div class="spread"><strong>' +
    T("全流程进度") +
    "</strong><small>" +
    E(
      T("已完成 {done} / {total} 步 · 当前第 {step} 步", {
        done: studioLocale.number(completed),
        total: studioLocale.number(p.workflow.filter((item) => item.status !== "skip").length),
        step: studioLocale.number(step),
      }),
    ) +
    '</small></div><div id="workflowTrack">' +
    workflowGroupsHTML(route, true) +
    "</div></nav>" +
    '<div class="spread task-toolbar"><div class="row">' +
    select(
      "task",
      "当前分析",
      Object.fromEntries(
        p.tasks.map((a, i) => [
          a.id,
          i +
            1 +
            " · " +
            (a.spec.outcome || T("未命名结局")) +
            " / " +
            a.spec.metric +
            " " +
            a.spec.timepoint,
        ]),
      ),
      aid,
    ) +
    btn("addTask", "＋ 新增分析") +
    '</div><div class="row"><small id="rStatus"></small>' +
    btn("refresh", "刷新") +
    "</div></div>" +
    '<div id="job">' +
    '<div id="jobState"' +
    (p.jobs.length ? "" : " hidden") +
    '><div class="job-bar"><div class="job-message" role="status"></div>' +
    '<div class="job-controls"></div></div>' +
    T('<details><summary>查看本次任务日志</summary><div class="job-log"></div></details>') +
    "</div>" +
    '</div><section aria-labelledby="stepHeading"><header class="step-head"><div class="spread">' +
    '<h2 id="stepHeading">' +
    step +
    ". " +
    E(T(route.steps[step - 1])) +
    '</h2><span class="state-chip" data-state="' +
    E(status) +
    '">' +
    E(T(stepStates[status])) +
    "</span></div><p>" +
    E(T(hint[step - 1])) +
    "</p></header>" +
    '<div id="guide" class="stage-guide"><strong>' + T("接下来怎么做") + "</strong><p>" +
    E(T(guide)) +
    '</p></div><div id="stepFeedback" aria-live="polite">' +
    workflowFeedback(p.id, step) +
    '</div><div class="panel">' +
    content(step) +
    '<div id="jobHistory">' +
    jobHistory() +
    "</div>" +
    operationHistory() +
    '</div><div class="stepfoot">' +
    (step > 1
      ? btn("go", "← 上一步", "", skip && step === 8 ? 2 : step - 1)
      : "<span></span>") +
    (nextAction ? btn(nextAction, E(nextLabel), "primary", nextTarget) : "") +
    "</div></section>";
  const progress = $("workflowTrack");
  progress.scrollLeft = offset;
  keepCurrentInView(progress, true);
  checkComponents($("rStatus"), s);
  if (step === 14) gallery().catch((e) => notify(e.message));
  if (currentJob()) paintJob(currentJob());
  if (p.jobs.length) watch(p.jobs[0].id, false);
}
function reviewDialog(d) {
  if (searchBusy()) throw Error(T("请等当前任务完成"));
  if (step === 8 && dirty)
    throw Error(T("请先保存数据表，以便核对最新的行号和数值"));
  const [key, other] = d.split("/");
  const row = key === "row";
  const reports =
    step === 4 || row
      ? []
      : d.split("/").map((id) => p.reports.find((r) => r.id === id));
  if (reports.some((r) => !r) || (step === 5 && (!other || key === other)))
    throw Error(T("请填写两篇不同的有效报告 ID"));
  const full = step >= 7 && reports[0]?.files.length;
  const scope = {
    4: "比较保存的检索式与上次执行记录，分析过宽、漏词或语法问题。不会发起检索。",
    5: "仅比对这两篇的题录与摘要，区分译文、重复和同研究的不同报告。",
    6: "按照已保存方案重新阅读本篇题名和摘要，不沿用上一轮意见。",
    7: full
      ? "分段重读本篇已关联的全文和附件，核实纳排依据。"
      : "仅根据现有题录提供查找线索，不访问网站或判断全文资格。",
    8: row
      ? "检查已保存的数据行及结局设置，不发送来源和引文。"
      : "分段重读本篇全文和附件，对照当前结局已保存的数据与候选行。",
  }[step];
  const target =
    step === 4
      ? "<strong>" +
        E(dbName(key)) +
        "</strong><pre>" +
        E(p.queries[key]) +
        "</pre>"
      : row
        ? note(
            T("第 {row} 行 · {study}", {
              row: studioLocale.number(Number(other) + 1),
              study: task().rows[other]?.study_id || "",
            }),
          )
        : reports.map((r) => "<p>" + reportTitle(r) + "</p>").join("");
  dialog(
    T("第 {step} 步 · 请 AI 独立复核", { step: studioLocale.number(step) }),
    target +
      note(scope) +
      note(
        T("向当前模型发送研究问题、方案和上述资料。只生成建议，保存在近期任务记录中。") +
          (dirty ? " " + T("仅使用已保存内容，保留页面编辑。") : ""),
      ) +
      (full && !p.authorization
        ? note("请先在当前项目设置全文授权。", "warn")
        : area(
            "reviewInstruction",
            "本次希望重点核对什么（可选）",
            "",
            "可指定疑点。不确定时列出仍需人工核对的内容。",
          ) + actions(btn("askOpinion", "开始单项复核", "primary", d))),
  );
}
function opinionView(j) {
  const o = j.opinion;
  if (!o) return "";
  return (
    "<h3>" +
    E(T("AI 独立复核 · {target}", { target: o.target })) +
    "</h3>" +
    note(
      T("项目版本 {rev} · {model} · {instruction}。建议仅供核对，未自动修改项目。", {
        rev: studioLocale.number(j.rev),
        model: o.model.model,
        instruction: o.instruction || T("按已保存方案核对"),
      }),
    ) +
    (j.status !== "done"
      ? note("任务未完成，下方可能只包含部分材料。", "warn")
      : "") +
    (o.missing.length
      ? note(T("未读到文字的页面：{pages}", { pages: o.missing.join(", ") }), "warn")
      : "") +
    o.findings
      .map(
        (item, i) =>
          "<h4>" +
          (i + 1) +
          ". " +
          E(item.summary) +
          "</h4>" +
          (item.file
            ? '<a class="btn" target="_blank" href="/api/v10' +
              path() +
              "/files/" +
              encodeURIComponent(item.file) +
              "#page=" +
              item.page +
              '">' +
              (item.matched
                ? E(T("查看引文 · 第 {page} 页", { page: studioLocale.number(item.page) }))
                : E(T("引文未定位，请核对原文片段"))) +
              "</a>"
            : "") +
          (item.quote ? "<blockquote>" + E(item.quote) + "</blockquote>" : "") +
          (item.suggestion ? "<p>" + E(item.suggestion) + "</p>" : "") +
          (item.query
            ? "<pre>" +
              E(item.query) +
              "</pre>" +
              btn("copyOpinion", "复制建议检索式", "flat", item.query)
            : ""),
      )
      .join("")
  );
}
const jobMessagePatterns = [
  [/^(?<row>.+) 没有可解析文字，请上传可搜索 PDF$/, "{row} 没有可解析文字，请上传可搜索 PDF"],
  [/^(?<row>.+) 跳过 (?<count>\d+) 行不完整或非标量的模型数据$/, "{row} 跳过 {count} 行不完整或非标量的模型数据"],
  [/^(?<row>.+) 初筛待决定$/, "{row} 初筛待决定"],
  [/^(?<row>.+) 全文待决定$/, "{row} 全文待决定"],
  [/^(?<row>.+) 缺全文依据，无法标为已审查$/, "{row} 缺全文依据，无法标为已审查"],
  [/^(?<row>.+) 请关联研究 ID$/, "{row} 请关联研究 ID"],
  [/^(?<row>.+) 缺少排除或未获全文原因$/, "{row} 缺少排除或未获全文原因"],
  [/^(?<row>.+) 存在未成功解析的页面$/, "{row} 存在未成功解析的页面"],
  [/^(?<row>.+) 需完成独立全文复核$/, "{row} 需完成独立全文复核"],
  [/^(?<row>.+) 缺少当前版本的计算结果$/, "{row} 缺少当前版本的计算结果"],
  [/^(?<row>.+) 有未处理的 AI 候选$/, "{row} 有未处理的 AI 候选"],
  [/^(?<row>.+) 需独立复核提取数据$/, "{row} 需独立复核提取数据"],
  [/^(?<row>.+) 未完成偏倚评价$/, "{row} 未完成偏倚评价"],
  [/^(?<row>.+) 部分研究缺评价、总体判断或依据$/, "{row} 部分研究缺评价、总体判断或依据"],
  [/^(?<row>.+) 有已移除研究的偏倚评价，请重新保存评价$/, "{row} 有已移除研究的偏倚评价，请重新保存评价"],
  [/^(?<row>.+) 未完成证据确定性评价$/, "{row} 未完成证据确定性评价"],
  [/^(?<row>.+) · 网站要求登录或验证$/, "{row} · 网站要求登录或验证"],
  [/^检索式还缺 (?<count>\d+) 个来源$/, "检索式还缺 {count} 个来源"],
  [/^本次补齐 (?<count>\d+) 个来源的检索式$/, "本次补齐 {count} 个来源的检索式"],
  [/^(?<row>.+) 沿用上一次结果$/, "{row} 沿用上一次结果"],
  [/^(?<row>.+?)缺少 (?<field>[^ ]+)，未报告不得填零$/, "{row}缺少 {field}，未报告不得填零"],
  [/^(?<row>.+?) (?<field>[^ ]+) 应为数值，比例请使用 0–1$/, "{row} {field} 应为数值，比例请使用 0–1"],
  [/^(?<row>.+?) (?<field>[^ ]+) 数值无效$/, "{row} {field} 数值无效"],
  [/^(?<row>.+?) (?<field>[^ ]+) 应大于零$/, "{row} {field} 应大于零"],
  [/^(?<row>.+?) 事件人数超过分母$/, "{row} 事件人数超过分母"],
  [/^(?<row>.+?) 诊断分母为零$/, "{row} 诊断分母为零"],
  [/^(?<row>.+?) 95% CI 与估计值不一致$/, "{row} 95% CI 与估计值不一致"],
  [/^(?<row>.+?) SE 与 95% CI 不一致，请检查尺度$/, "{row} SE 与 95% CI 不一致，请检查尺度"],
  [/^(?<row>.+?) · 审查第 (?<page>\d+) 页$/, "{row} · 审查第 {page} 页"],
  [/^(?<row>.+?) 获取开放全文失败，可手动查找并上传$/, "{row} 获取开放全文失败，可手动查找并上传"],
  [/^(?<row>.+?) 没有可解析的全文，请上传可搜索 PDF$/, "{row} 没有可解析的全文，请上传可搜索 PDF"],
  [/^(?<row>.+?) 未授权全文，保留本地手工路径$/, "{row} 未授权全文，保留本地手工路径"],
];
function jobMessage(message) {
  const text = String(message ?? "");
  for (const [pattern, key] of jobMessagePatterns) {
    const match = pattern.exec(text);
    if (match) return T(key, match.groups);
  }
  const retrieval = /^(.+?) (检索失败|来源暂不可用|部分获取|需人工导入|检索成功)，已取得 (\d+) 条(?:。 (.+))?$/.exec(text);
  if (retrieval && studioLocale.language() !== "zh-CN") {
    const [, source, status, count, reason] = retrieval;
    return T("{source} · {status} · {count} 条题录", {
      source, status: T(status), count: studioLocale.number(+count),
    }) + (reason ? " · " + T(reason) : "");
  }
  const searched = /^正在检索 (.+)$/.exec(text);
  if (searched) return T("正在检索 {source}", { source: T(searched[1]) });
  const resumed = /^继续检索 (.+)$/.exec(text);
  if (resumed) return T("继续检索 {source}", { source: T(resumed[1]) });
  const screened = /^题名摘要筛选 (\d+) \/ (\d+)$/.exec(text);
  if (screened) return T("题名摘要筛选 {current} / {total}", {
    current: studioLocale.number(+screened[1]), total: studioLocale.number(+screened[2]),
  });
  return T(text);
}
function eventList(j) {
  if (!j.events?.length) return note(j.message || T("没有历史事件记录。"));
  return (
    opinionView(j) +
    '<ol class="job-events">' +
    j.events
      .map(
        (event) =>
          "<li><small>" +
          E(stamp(event.stamp)) +
          "</small> " +
          (event.step ? "<strong>" + E(T("第 {step} 步", { step: studioLocale.number(event.step) })) + "</strong> " : "") +
          E(jobMessage(event.message)) +
          "</li>",
      )
      .join("") +
    "</ol>"
  );
}
function jobHistory() {
  return p.jobs.length
    ? summary(
        "近期任务记录",
        table(
          ["步骤", "状态", "时间", T("复核对象"), T("日志")],
          p.jobs.map((j) => [
            E(
              j.step
                ? T("第 {step} 步", { step: studioLocale.number(j.step) }) + " · " +
                    T(p.workflow[j.step - 1]?.label || "")
                : "—",
            ),
            E(T(jobLabels[j.status] || j.status)),
            E(stamp(j.stamp)),
            E(j.target || "—"),
            btn("viewJob", "查看日志", "flat", j.id),
          ]),
        ),
      )
    : "";
}
function paintJob(j) {
  const target = $("jobState");
  if (!target) return;
  target.hidden = false;
  const running = j.status === "running";
  const notice = target.querySelector(".job-message");
  const message = [
    T(jobLabels[j.status] || j.status),
    j.step ? T(p.workflow[j.step - 1]?.label || "") : "",
    jobMessage(j.message),
  ]
    .filter(Boolean)
    .join(" · ");
  if (notice.textContent !== message) notice.textContent = message;
  notice.className =
    "job-message " + (j.status === "failed" ? "bad" : "notice");
  const log = target.querySelector(".job-log");
  const html =
    eventList(j) +
    (j.errors?.length
      ? "<ul>" +
        j.errors.map((message) => "<li>" + E(jobMessage(message)) + "</li>").join("") +
        "</ul>"
      : "");
  if (log.innerHTML !== html) log.innerHTML = html;
  const controls = target.querySelector(".job-controls");
  const buttons = running
    ? actions(
        btn("pause", "暂停任务", "", j.id),
        btn("cancel", "取消任务", "", j.id),
      )
    : ["failed", "paused"].includes(j.status)
      ? actions(btn("resume", "恢复任务", "", j.id))
      : j.opinion
        ? actions(btn("viewJob", "查看 AI 复核意见", "primary", j.id))
        : "";
  if (controls.innerHTML !== buttons) controls.innerHTML = buttons;
  if ($("liveSearch")) {
    const progress = progressPanel(j);
    if ($("liveSearch").dataset.state !== progress) {
      $("liveSearch").innerHTML = progress;
      $("liveSearch").dataset.state = progress;
    }
  }
}
function watch(id, refresh = true) {
  const pid = p.id;
  const sequence = ++watchSequence;
  const pending = p.jobs[0]?.id === id && p.jobs[0]?.status === "running";
  clearTimeout(jobTimer);
  const poll = async () => {
    if (
      sequence !== watchSequence ||
      p?.id !== pid ||
      !$("jobState") ||
      p.jobs[0]?.id !== id
    )
      return;
    try {
      const j = await request("/jobs/" + id);
      if (
        sequence !== watchSequence ||
        p?.id !== pid ||
        !$("jobState") ||
        p.jobs[0]?.id !== id
      )
        return;
      const wasRunning = liveJob?.id === id && liveJob?.status === "running";
      liveJob = j;
      p.jobs[0].status = j.status;
      p.jobs[0].step = j.step || p.jobs[0].step;
      paintJob(j);
      if (j.status === "running") jobTimer = setTimeout(poll, 1100);
      else if (
        j.options?.operation === "opinion" &&
        (refresh || wasRunning || pending)
      ) {
        Object.assign(p.jobs[0], { target: j.opinion?.target, stamp: j.stamp });
        $("jobHistory").innerHTML = jobHistory();
        if (!modal.open && step === j.step) await command("viewJob", id);
      } else if (refresh || wasRunning || pending) {
        if (!dirty) {
          const updated = await request("/projects/" + pid);
          if (sequence !== watchSequence || p?.id !== pid || dirty) return;
          p = updated;
          go(j.status === "review" ? 13 : step);
        } else if ($("guide"))
          $("guide").innerHTML =
            T("<strong>后台任务已结束</strong><p>当前有未保存的编辑。请先保存修改，再刷新查看最新结果。</p>");
      }
    } catch (error) {
      if (
        sequence !== watchSequence ||
        p?.id !== pid ||
        p.jobs[0]?.id !== id ||
        !$("jobState")
      )
        return;
      $("jobState").querySelector(".job-message").textContent =
        T("暂时无法读取任务进度，正在重试。 {error}", { error: error.message });
      jobTimer = setTimeout(poll, 2500);
    }
  };
  return poll();
}
function trackJob(job) {
  p.jobs = [
    { id: job.id, status: job.status, stamp: job.stamp, step: job.step },
    ...p.jobs.filter((j) => j.id !== job.id),
  ];
  liveJob = job;
}
function autorun() {
  const isTable = p.entry === "table",
    canSearch = p.entry === "question";
  dialog(
    "自动运行",
    note(
      "已完成的批次会保留。AI 可处理研究问题、题录摘要，全文仅在本项目授权后发送。受限来源请在机构平台取得资料并导入。",
    ) +
      (isTable
        ? ""
        : actions(
            canSearch ? check("search", "检索已配置的数据库", true) : "",
            check("oa", "获取开放全文", true),
            check("ai", "AI 筛选与提取", true),
          ) +
          grid(
            input("budget", "本轮 AI 调用上限", 100),
            input("limit", "每库获取上限", 500),
          ) +
          actions(
            btn("auth", p.authorization ? "撤销全文授权" : "设置全文授权"),
          )) +
      select(
        "until",
        "执行到",
        isTable
          ? { 12: "全部分析与集中复核" }
          : {
              4: "检索",
              6: "初筛",
              7: T("获取全文"),
              8: T("提取候选"),
              12: "全部分析与集中复核",
            },
        12,
      ) +
      actions(btn("start", "开始执行", "primary")),
  );
}
function applyScreen(r) {
  const a = r.ai_screen;
  if (a && ["include", "exclude"].includes(a.decision)) {
    $("s" + r.id).value = a.decision;
    $("screenWhy" + r.id).value = a.reason || "";
    dirty = true;
  }
}
async function preview() {
  if (!uploadFile) throw Error(T("请选择数字表格"));
  const f = new FormData();
  for (const [k, v] of Object.entries({
    rev: p.rev,
    file: uploadFile,
    kind: "table",
    sheet: value("sheet"),
    aid,
  }))
    f.append(k, v);
  if ($("mapping") && !$("box").newSheet)
    f.append(
      "mapping",
      JSON.stringify(
        Object.fromEntries(
          [...document.querySelectorAll("[data-map]")].map((e) => [
            e.dataset.map,
            e.value,
          ]),
        ),
      ),
    );
  const data = await request(path() + "/imports", f);
  const sheet = data.sheet || value("sheet");
  dialog(
    T("预览列映射 · {count} 行", { count: studioLocale.number(data.rows.length) }),
    (data.sheets.length
      ? select("sheet", "工作表", obj(data.sheets), sheet)
      : "") +
      '<div id="mapping" class="grid">' +
      data.headers
        .map(
          (k) =>
            "<label>" +
            E(k) +
            '<select data-map="' +
            E(k) +
            '">' +
            options(
              {
                "": T("忽略此列"),
                ...Object.fromEntries(cols().map((c) => [c, meta.labels[c]])),
              },
              data.mapping[k],
            ) +
            "</select></label>",
        )
        .join("") +
      "</div>" +
      actions(
        btn("repreview", "刷新预览"),
        btn("append", "追加至当前任务", "primary"),
      ) +
      json(data.rows.slice(0, 2)),
  );
  $("box").newSheet = false;
  $("box").onchange = (e) => {
    if (e.target.id === "sheet") $("box").newSheet = true;
    if (document.querySelector("[data-do=append]"))
      document.querySelector("[data-do=append]").disabled = true;
  };
  $("box").rows = data.rows;
}
async function startStageWork(action, extra = {}) {
  if (dirty && !confirm(T("当前有未保存的编辑。放弃编辑并启动后台任务？"))) return;
  const job = await request(path() + "/workflow-jobs", {
    rev: p.rev,
    action,
    ...extra,
  });
  dirty = false;
  modal.close();
  trackJob(job);
  render();
}

async function command(a, d) {
  if (
    [
      "open",
      "go",
      "closeProject",
      "refresh",
      "switch",
      "new",
      "auto",
      "history",
      "expert",
      "page",
    ].includes(a) &&
    dirty &&
    !confirm(T("有未保存的修改，确认放弃？"))
  )
    return;
  if (a === "close") modal.close();
  if (a === "closeProject") return home();
  if (a === "new") {
    question = "";
    entry = "question";
    return create("A");
  }
  if (a === "env") {
    dialog(T("R 统计环境"), note("正在检查组件…"));
    try {
      dialog(
        "R 统计环境",
        json(await (rEnvironment = request("/environment"))) +
          actions(btn("install", "安装缺少的组件", "primary")) +
          note("组件将安装在本机 MedAevora Evidence 专用库中。"),
      );
    } catch (e) {
      dialog(
        "R 统计环境",
        note(e.message, "warn") +
          '<a href="https://cran.r-project.org/" target="_blank">下载 R ↗</a>',
      );
    }
  }
  if (a === "install") {
    notify(T("正在安装，请稍候…"));
    dialog(
      T("统计组件"),
      json(
        await (rEnvironment = request("/environment/install", {
          install: true,
        })),
      ),
    );
  }
  if (["env", "install"].includes(a) && p && $("rStatus"))
    checkComponents($("rStatus"), spec());
  if (a === "match" || a === "ask") {
    if (!value("question")) throw Error(T("请先输入研究问题"));
    const rec = await request("/routes/recommend", {
      question: value("question"),
      ai: a === "ask",
    });
    create(
      rec.route,
      rec.reason ||
        (rec.matched
          ? T("推荐 {route}。可在下方切换路线。", { route: T(routes[rec.route].title) })
          : T("未识别明确类型，请选择适合的路线。")),
    );
  }
  if (a === "create") create(d);
  if (a === "saveNew") {
    entry = value("entry");
    p = await request("/projects", {
      title: value("title") || value("q"),
      route: value("route"),
      question: value("q"),
      entry,
      metric: value("metric"),
      outcome: value("outcome"),
      timepoint: value("timepoint"),
    });
    aid = p.tasks[0].id;
    modal.close();
    go(entry === "papers" ? 4 : entry === "table" ? 8 : 1);
  }
  if (a === "open") return load(d);
  if (a === "migrate") {
    const legacy = (await request("/api/projects")).projects;
    dialog(
      T("复制 V9 课题"),
      note("原课题不变，历史统计结果仍在 V9 查看。") +
        legacy
          .map((v) =>
            btn(
              "previewLegacy",
              "<strong>" +
                E(v.title) +
                "</strong>" +
                E(T("{count} 行", { count: studioLocale.number(v.extracted_count) })),
              "listitem",
              v.id,
            ),
          )
          .join(""),
    );
  }
  if (a === "previewLegacy") {
    const r = await request("/legacy/" + d);
    dialog(
      T("迁移预览"),
      json(r) +
        select("legacyRoute", "数据路线", {
          A: "两两比较",
          B: "网状比较",
          F: "安全性",
          G: "预后",
        }) +
        actions(btn("copy", "建立独立副本", "primary", d)),
    );
  }
  if (a === "copy") {
    p = await request("/legacy/" + d, { route: value("legacyRoute") });
    aid = p.tasks[0].id;
    modal.close();
    go(1);
  }
  if (a === "go") go(d);
  if (a === "importFrom") {
    if (d) $("db").value = d;
    $("manualSearch").innerHTML = manualSearch(value("db"));
    $("manual-import").scrollIntoView({ block: "center", behavior: "smooth" });
    $("papers").focus({ preventScroll: true });
  }
  if (a === "copyQuery")
    await copyToClipboard(value("manualQuery"), T("检索式已复制"));
  if (a === "copyTitle" || a === "copyDOI") {
    const r = p.reports.find((item) => item.id === d);
    await copyToClipboard(
      a === "copyTitle" ? r.title : r.doi,
      a === "copyTitle" ? T("题名已复制") : T("DOI 已复制"),
    );
  }
  if (a === "selectBatches")
    app.querySelectorAll("[data-batch]").forEach((field) => {
      field.checked = d !== "clear";
    });
  if (a === "importBatches") {
    const batches = [...app.querySelectorAll("[data-batch]:checked")].map(
      (field) => field.dataset.batch,
    );
    if (!batches.length) throw Error(T("请先勾选要入库的数据库批次"));
    await update("/search/import", { batches });
    recordFeedback(T("选中的题录已入库，可检查去重结果。"), "success");
  }
  if (
    dirty &&
    [
      "adoptRoundInclude",
      "adoptRoundClear",
      "accept",
      "reject",
      "acceptMatched",
      "saveManualDedup",
    ].includes(a)
  )
    throw Error(T("本页有未保存修改，请先保存或撤销后再处理。"));
  if (a === "secondOpinion") {
    if (d === "pair")
      d = [value("leftReport"), value("rightReport")]
        .map((x) => x.toUpperCase())
        .join("/");
    reviewDialog(d);
  }
  if (a === "askOpinion") {
    if (step === 8 && dirty) throw Error(T("请先保存当前数据表"));
    const [key, other] = d.split("/");
    const job = await request(path() + "/workflow-jobs", {
      rev: p.rev,
      action: "opinion",
      step,
      instruction: value("reviewInstruction"),
      aid,
      ...(step === 4
        ? { db: key }
        : key === "row"
          ? { row: Number(other) }
          : { rid: key, other }),
    });
    if (job.pid !== p?.id) return;
    modal.close();
    trackJob(job);
    paintJob(job);
    $("jobHistory").innerHTML = jobHistory();
    watch(job.id);
    notify(T("已开始单项复核，完成后会显示意见。"));
  }
  if (a === "copyOpinion")
    await copyToClipboard(d, T("建议检索式已复制，可在第 3 步修改并保存"));
  if (a === "reviewDedup") await startStageWork("dedup");
  if (a === "confirmDedup" || a === "saveDedup") {
    const items = Object.values(p.dedup_candidates || {}).map((pair, i) => ({
      ids: pair.ids,
      decision: value("dedup" + i),
    }));
    if (items.some((pair) => !pair.decision))
      throw Error(T("请先选择存疑报告的处理方式"));
    await update(
      "/dedup/confirm",
      { items, confirm: a === "confirmDedup" },
      a === "confirmDedup" ? 6 : 5,
    );
  }
  if (a === "manualDedup")
    dialog(
      "登记两篇报告的关系",
      note("可在去重页「查看入库报告」中查到报告 ID。") +
        grid(
          input("leftReport", "第一篇报告 ID"),
          input("rightReport", "第二篇报告 ID"),
        ) +
        actions(
          btn(
            "secondOpinion",
            "请 AI 比对这两篇",
            "flat",
            "pair",
            searchBusy(),
          ),
        ) +
        select("dedupChoice", "关系", duplicateLabels, "") +
        area("dedupReason", "判断依据") +
        actions(btn("saveManualDedup", "保存决定", "primary")),
    );
  if (a === "saveManualDedup")
    await update("/dedup/confirm", {
      confirm: false,
      items: [
        {
          ids: [
            value("leftReport").toUpperCase(),
            value("rightReport").toUpperCase(),
          ],
          decision: value("dedupChoice"),
          reason: value("dedupReason"),
        },
      ],
    });
  if (a === "openRound")
    dialog(
      T("本轮 AI 题名摘要筛选"),
      select("roundScope", "筛选范围", roundScopes, "pending") +
        area(
          "roundInstruction",
          "本轮补充指示",
          "",
          "例如：本轮重点检查人群年龄和研究设计；摘要未说明时保留待核对。",
        ) +
        actions(btn("startRound", "运行本轮筛选", "primary")),
    );
  if (a === "startRound")
    await startStageWork("screen", {
      scope: value("roundScope"),
      instruction: value("roundInstruction"),
    });
  if (a === "adoptRoundInclude" || a === "adoptRoundClear") {
    const clear = a === "adoptRoundClear";
    if (
      clear &&
      !confirm(
        T("应用本轮明确纳排？不确定意见保留待复核。若本轮复筛已纳入报告，明确排除会更新其初筛决定。"),
      )
    )
      return;
    await update("/screen/adopt", {
      round: d,
      mode: clear ? "clear" : "include",
    });
    recordFeedback(T("已采纳本轮所选范围的建议。"), "success");
  }
  if (a === "stageWork") {
    const [action, rid] = d.split("/");
    await startStageWork(action, { rid, aid });
  }
  if (a === "viewJob") {
    const j = await request("/jobs/" + d);
    dialog(
      T("任务日志"),
      note(T(jobLabels[j.status] || j.status) + " · " + jobMessage(j.message)) +
        eventList(j) +
        (j.errors?.length
          ? "<ul>" +
            j.errors.map((message) => "<li>" + E(jobMessage(message)) + "</li>").join("") +
            "</ul>"
          : ""),
    );
  }
  if (a === "switch") {
    aid = d;
    go(8);
  }
  if (a === "expert") {
    expert = !expert;
    render();
  }
  if (a === "refresh") await load(p.id, step, aid);
  if (a === "history")
    dialog(
      T("课题版本"),
      p.history
        .map((h) =>
          btn(
            "restore",
            "<strong>v" +
              h.rev +
              " · " +
              E(h.reason) +
              "</strong><small>" +
              E(h.stamp) +
              "</small> 恢复",
            "listitem",
            h.rev,
          ),
        )
        .join(""),
    );
  if (
    a === "restore" &&
    confirm(T("恢复所选版本并创建新版本？全文授权需要重新设置。"))
  ) {
    aid = null;
    await update("/restore", { version: +d }, 1);
    aid = p.tasks[0].id;
    render();
  }
  if (a === "saveInfo")
    await update(
      "/protocol/versions",
      {
        title: value("title"),
        question: value("q"),
        strict: value("strict") === "true",
      },
      2,
    );
  if (a === "saveSpec") {
    const s = { ...spec() };
    for (const k of Object.keys(s))
      if ($(k) && !["route", "metric"].includes(k))
        s[k] = k === "lower" ? value(k) === "true" : value(k);
    if (s.route === "E")
      s.independent_cohorts = $("independentCohorts").checked;
    await edit({ spec: s }, 2);
  }
  if (a === "removeTask" && confirm(T("移除此分析任务？历史版本可恢复。"))) {
    await edit({ remove: true }, 1);
    aid = p.tasks[0].id;
    render();
  }
  if (a === "addTask")
    dialog(
      T("添加分析任务"),
      grid(
        select("route", "路线", routeNames(), spec().route),
        select("metric", "效应指标", metricNames(spec().route)),
        input("outcome", "结局"),
        input("timepoint", "时间点"),
      ) + actions(btn("newTask", "创建", "primary")),
    );
  if (a === "newTask") {
    await update(
      "/analyses",
      {
        spec: {
          route: value("route"),
          metric: value("metric"),
          outcome: value("outcome"),
          timepoint: value("timepoint"),
        },
      },
      1,
    );
    aid = p.tasks.at(-1).id;
    render();
  }
  if (a === "saveProtocol" || a === "queries" || a === "plan") {
    const body = { generate: a === "plan", include_queries: false };
    if (step === 2)
      body.protocol = Object.fromEntries(
        [...document.querySelectorAll("[data-proto]")]
          .map((e) => [e.dataset.proto, e.value.trim()])
          .filter((x) => x[1]),
      );
    if (step === 3) body.queries = queryDraft();
    await update(
      "/protocol/versions",
      body,
      a === "plan" || a === "queries"
        ? step
        : Number(d) ||
            (p.entry === "table" && !p.counts
              ? 8
              : p.entry === "papers"
                ? 4
                : 3),
    );
  }
  if (
    ["runSearch", "prepareQueries", "retrySearch", "adaptSearch"].includes(a)
  ) {
    const pid = p.id;
    const job = await request(path() + "/search", {
      rev: p.rev,
      ...(step === 3 ? { queries: queryDraft() } : {}),
      ...(["retrySearch", "adaptSearch"].includes(a) ? { sources: [d] } : {}),
      adapt: a === "adaptSearch",
      focused: !yes("crossrefBroad"),
      force: a === "retrySearch",
      queries_only: a === "prepareQueries",
      browser: a === "adaptSearch" || !yes("searchApiOnly"),
      limit: Number(value("searchLimit")) || 500,
      retry_incomplete: a === "retrySearch" || yes("searchRetryIncomplete"),
    });
    if (p?.id !== pid) return;
    trackJob(job);
    if (a === "runSearch" && step === 3) go(4);
    else {
      dirty = false;
      render();
    }
  }
  if (["papers", "attachment", "citationExport"].includes(a)) {
    if (searchBusy()) throw Error(T("请等后台任务结束或暂停后再导入"));
    const fs = [...$(a === "attachment" ? "attachment" : "papers").files];
    if (!fs.length) throw Error(T("请选择文件"));
    const pid = p.id;
    const n = step;
    const db = value("db") || "manual";
    const isPapers = a !== "attachment";
    for (const file of fs) {
      if (p?.id !== pid) return;
      const f = new FormData();
      f.append("rev", p.rev);
      f.append("file", file);
      f.append("db", db);
      f.append("rid", d);
      if (a === "citationExport") f.append("kind", "citation_export");
      const before = p.reports.length;
      let message;
      let kind;
      try {
        const updated = await request(path() + "/imports", f);
        if (p?.id !== pid) return;
        p = updated;
        const delta = p.reports.length - before;
        const key = a === "citationExport"
          ? "{file} 已添加到待入库。请在上方勾选该批次。"
          : isPapers ? "{file} 导入成功，新增 {count} 篇唯一报告" : "{file} 导入成功";
        message = T(key, { file: file.name, count: studioLocale.number(delta) });
        kind = "success";
      } catch (error) {
        message = T("{file} 导入失败。 {error}", { file: file.name, error: error.message });
        kind = "error";
      }
      const html = workflowFeedback(pid, n, isPapers, message, kind);
      const target = $(isPapers ? "importFeedback" : "stepFeedback");
      if (p?.id === pid && step === n && target) target.innerHTML = html;
    }
    if (p?.id === pid && step === n) {
      modal.close();
      render();
    }
  }
  if (a === "proofFull") {
    const r = p.reports.find((r) => r.id === d);
    dialog(
      T("登记已独立完成的全文复核 · {id}", { id: d }),
      note(
        T("最终决定 {decision}。出现不同意见须记录仲裁依据。", {
          decision: T(r.full),
        }),
      ) +
        grid(
          input("person1", "研究者一"),
          input("person2", "研究者二"),
          select("first", "独立决定一", { include: "纳入", exclude: "排除" }),
          select("second", "独立决定二", { include: "纳入", exclude: "排除" }),
        ) +
        area("resolution", "仲裁依据") +
        actions(btn("saveFullProof", "保存", "primary", d)),
    );
  }
  if (a === "saveFullProof")
    await update("/screen", {
      items: [
        {
          id: d,
          verified: {
            a: value("person1"),
            b: value("person2"),
            first: value("first"),
            second: value("second"),
            resolution: value("resolution"),
          },
        },
      ],
    });
  if (a === "attach")
    dialog(
      T("关联全文或附录 · {id}", { id: d }),
      '<input type="file" id="attachment" accept=".pdf,.xml" multiple>' +
        actions(btn("attachment", "上传", "primary", d)),
    );
  if (a === "page") {
    page = Math.max(
      0,
      Math.min(page + +d, Math.ceil(reportsFor(step).length / 30) - 1),
    );
    render();
  }
  if (a === "useScreen") applyScreen(p.reports.find((r) => r.id === d));
  if (a === "screen") {
    const pg = page;
    const items = pageReports(step).map((r) =>
      step === 6
        ? {
            id: r.id,
            screen: value("s" + r.id),
            screen_reason: value("screenWhy" + r.id),
          }
        : {
            id: r.id,
            full: value("f" + r.id),
            full_reason: value("fullWhy" + r.id),
            studies: value("id" + r.id)
              .split(/[,，]/)
              .map((x) => x.trim())
              .filter(Boolean),
          },
    );
    await update("/screen", { items });
    page = Math.max(
      0,
      Math.min(pg, Math.ceil(reportsFor(step).length / 30) - 1),
    );
    render();
    recordFeedback(T("已保存本页决定。"), "success");
  }
  if (a === "preview") {
    uploadFile = $("file").files[0];
    await preview();
  }
  if (a === "repreview") await preview();
  if (a === "append") {
    if (!$("box").rows.length || $("box").rows.every((row) => !row.study_id))
      throw Error(T("请先映射研究 ID，刷新预览后再导入"));
    await edit({ rows: [...readRows(), ...$("box").rows] });
  }
  if (a === "addRow") redraw([...readRows(), {}]);
  if (a === "deleteRow") redraw(readRows().filter((x, i) => i !== +d));
  if (a === "paste")
    redraw([
      ...readRows(),
      ...value("paste")
        .split(/\r?\n/)
        .filter(Boolean)
        .map((line) =>
          Object.fromEntries(line.split("\t").map((s, i) => [cols()[i], s])),
        ),
    ]);
  if (a === "saveRows" || a === "saveCheck") {
    await edit({ rows: readRows() }, a === "saveCheck" ? 10 : 8);
    if (a === "saveCheck") await command("validate");
  }
  if (a === "accept" || a === "reject") await edit({ decision: a, index: +d });
  if (
    a === "acceptMatched" &&
    confirm(T("将全文已纳入且原文定位通过的候选行加入当前结局的数据表？"))
  )
    await edit({ decision: "accept_matched" });
  if (a === "proof") await edit({ verified: JSON.parse(value("proof")) });
  if (a === "rob") {
    const appraisal = Object.create(null);
    for (const e of document.querySelectorAll("[data-study]"))
      if (e.value.trim())
        (appraisal[e.dataset.study] ??= {})[e.dataset.domain] = e.value.trim();
    await edit({ appraisal }, 10);
  }
  if (a === "grade")
    await edit(
      {
        certainty: Object.fromEntries(
          [...document.querySelectorAll("[data-grade]")]
            .filter((e) => e.value)
            .map((e) => [e.dataset.grade, e.value]),
        ),
      },
      13,
    );
  if (a === "validate") {
    const v = await request("/analyses/" + aid + "/validate", {
      pid: p.id,
      rev: p.rev,
    });
    validation = { pid: p.id, aid, rev: p.rev };
    render();
    recordFeedback(
      T("结构校验通过，共 {count} 行数据。", { count: studioLocale.number(v.rows.length) }),
      "success",
    );
    $("checked").innerHTML =
      note(T("通过结构校验 · {count} 行", { count: studioLocale.number(v.rows.length) })) +
      v.notes.map((s) => note(s, "warn")).join("") +
      summary("查看标准化数据", json(v.rows)) +
      actions(btn("go", "进入主分析", "primary", 11));
  }
  if (a === "outcomeResults") {
    if (dirty && !confirm(T("有未保存的修改，确认放弃？"))) return;
    aid = d;
    go(12);
  }
  if (a === "saveSensitivity") {
    const scenarios = Array.from({ length: 3 }, (_, i) => ({
      name: value("scenarioName" + i),
      reason: value("scenarioReason" + i),
      exclude: value("scenarioIDs" + i)
        .split(/\r?\n/)
        .map((s) => s.trim())
        .filter(Boolean),
    })).filter((s) => s.name || s.reason || s.exclude.length);
    await update("/analyses/" + aid + "/sensitivity", { scenarios });
    notify(T("敏感性分析方案已保存"));
  }
  if (a === "run") {
    if (dirty) throw Error(T("请先保存敏感性分析方案"));
    p = await request("/analyses/" + aid + "/runs", { pid: p.id, rev: p.rev });
    render();
    recordFeedback("主分析已完成。结果和模型提示显示在本页。", "success");
  }
  if (
    a === "adopt" &&
    confirm(
      T("采纳明确的初筛纳排、各段一致建议纳入的全文和有原文依据且通过结构检查的数据？排除及冲突仍需复核。"),
    )
  ) {
    const j = await request(path() + "/review/adopt", { rev: p.rev });
    trackJob(j);
    render();
  }
  if (a === "confirm")
    await update(
      "/review/confirm",
      { name: value("reviewer"), reason: value("reason") },
      14,
    );
  if (a === "redraw") draw();
  if (a === "export") {
    const formats = ["svg", "pdf", "tiff", "png"].filter((k) => yes("fmt" + k));
    const params = style();
    params.selectedTask = aid;
    params.selectedKind = value("kind");
    const file = await request(
      path() + "/export",
      { rev: p.rev, formats, style: params },
      true,
    );
    const link = document.createElement("a");
    link.href = URL.createObjectURL(file);
    link.download = "medaevora-evidence-v" + p.rev + ".zip";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    recordFeedback(T("成果 ZIP 已生成，浏览器已开始下载。"), "success");
  }
  if (a === "auto") autorun();
  if (a === "auth") {
    if (dirty) throw Error(T("请先保存页面编辑再变更授权"));
    if (
      p.authorization &&
      !confirm(T("撤销本项目的全文发送授权？后续 AI 全文任务将暂停。"))
    )
      return;
    meta.model = (await request("/routes")).model;
    if (
      !p.authorization &&
      !confirm(
        T("允许本项目向 {provider} 分段发送已获许可的全文与附录？", {
          provider: meta.model.provider + " / " + meta.model.model,
        }),
      )
    )
      return;
    const opened = modal.open;
    await update("/authorization", {
      allow: !p.authorization,
      model: meta.model,
    });
    if (opened) autorun();
  }
  if (a === "start") {
    dirty = false;
    const job = await request(path() + "/autorun", {
      rev: p.rev,
      options: {
        until: +value("until"),
        limit: +value("limit") || 500,
        budget: +value("budget") || 100,
        ai: yes("ai"),
        search: yes("search"),
        oa: yes("oa"),
      },
    });
    modal.close();
    trackJob(job);
    render();
  }
  if (["resume", "pause", "cancel"].includes(a)) {
    const job = await request("/jobs/" + d + "/" + a, {});
    if (a === "resume") trackJob(job);
    else
      recordFeedback(
        a === "pause"
          ? T("已请求暂停，等待保存当前批次。")
          : T("已请求取消，已保存的批次会保留。"),
        "success",
      );
    await watch(d);
  }
  if (a === "login") {
    await request("/api/auth/login", { token: value("token") });
    modal.close();
    await boot();
  }
}
function recordFeedback(message, kind, pid = p?.id, n = step) {
  if (!pid) return;
  const html = workflowFeedback(pid, n, false, message, kind);
  if (p?.id === pid && step === n && $("stepFeedback"))
    $("stepFeedback").innerHTML = html;
}

document.addEventListener("click", async (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  const a =
    b.dataset.do || { home: "closeProject", new: "new", env: "env" }[b.id];
  if (!a || b.disabled) return;
  const pid = p?.id;
  const n = step;
  b.disabled = true;
  try {
    await command(a, b.dataset.val ?? "");
  } catch (error) {
    if (pid) recordFeedback(error.message, "error", pid, n);
    if (!pid || modal.open) notify(error.message);
    else if (p?.id === pid && step === n)
      $("stepFeedback")?.scrollIntoView({ block: "nearest" });
  } finally {
    b.disabled = false;
  }
});
document.addEventListener("change", async (e) => {
  if (e.target.id === "crossrefBroad") {
    if (e.target.checked) broadProjects.add(p.id);
    else broadProjects.delete(p.id);
  }
  if (e.target.id === "workspaceProject") {
    const picker = e.target;
    const target = picker.value;
    const previous = p?.id ?? "";
    if (!target || (dirty && !confirm(T("放弃未保存的修改并切换课题？")))) {
      picker.value = previous;
      return;
    }
    picker.disabled = true;
    try {
      await load(target);
    } catch (error) {
      picker.value = previous;
      notify(error.message);
    } finally {
      picker.disabled = false;
    }
    return;
  }
  if (e.target.id === "db")
    $("manualSearch").innerHTML = manualSearch(e.target.value);
  if (e.target.id === "screenFilter") {
    if (dirty && !confirm(T("放弃未保存的筛选编辑？"))) {
      e.target.value = screenFilter;
      return;
    }
    screenFilter = e.target.value;
    go(6);
  }
  if (e.target.id === "route")
    $("metric").innerHTML = options(metricNames(value("route")));
  if (e.target.id === "task") {
    if (dirty && !confirm(T("放弃未保存的数据？"))) {
      $("task").value = aid;
      return;
    }
    aid = value("task");
    go(step);
  }
});
app.addEventListener("input", (e) => {
  if (!p) return;
  if (e.target.dataset.query) {
    const count = Object.values(queryDraft()).filter(Boolean).length;
    const total = Object.keys(meta.search_sources).length;
    $("queryCount").textContent =
      T("当前已填写 {count} / {total} 个来源的检索式", { count: studioLocale.number(count), total: studioLocale.number(total) });
    document.querySelector('[data-do="runSearch"]').disabled =
      !count || searchBusy();
    const generate = document.querySelector('[data-do="prepareQueries"]');
    generate.disabled = count === total || searchBusy();
    generate.textContent = count === total ? T("检索式已齐备") : T("生成检索式");
  }
  if (
    (!["task", "db", "screenFilter", "manualQuery"].includes(e.target.id) &&
      !e.target.dataset.batch &&
      step !== 14 &&
      e.target.type !== "file" &&
      !e.target.closest(".search-panel")) ||
    e.target.dataset.query
  )
    dirty = true;
});
window.addEventListener("beforeunload", (e) => {
  if (dirty) {
    e.preventDefault();
    e.returnValue = "";
  }
});
function localizeShell() {
  studioLocale.localizeShell();
  document.title = T("MedAevora Evidence · 研究工作台");
  $("locale").innerHTML = options(studioLocale.registry(), studioLocale.language());
}

const aiLanguageKey = "medaevora.evidence.aiOutputLanguage";
try {
  const saved = localStorage.getItem(aiLanguageKey);
  if (["auto", "en-US", "zh-CN"].includes(saved)) $("aiOutputLanguage").value = saved;
} catch { /* Storage can be disabled. */ }
$("aiOutputLanguage").addEventListener("change", (event) => {
  try { localStorage.setItem(aiLanguageKey, event.target.value); } catch { /* Storage can be disabled. */ }
});

$("locale").addEventListener("change", async (event) => {
  if (dirty) {
    event.target.value = studioLocale.language();
    notify(T("保存当前修改后再切换语言。"));
    return;
  }
  await studioLocale.select(event.target.value);
  localizeShell();
  if (p) render();
  else await boot();
});

async function boot() {
  const auth = await request("/api/auth/status");
  if (auth.auth_required && !auth.authenticated) {
    dialog(
      "登录 MedAevora Evidence",
      T("<input type=\"password\" id=\"token\" placeholder=\"平台访问口令\">") +
        btn("login", "登录"),
    );
    return;
  }
  meta = await request("/routes");
  routes = meta.routes;
  await home();
}
studioLocale.initialize().then(localizeShell).then(boot).catch((e) => notify(e.message));
