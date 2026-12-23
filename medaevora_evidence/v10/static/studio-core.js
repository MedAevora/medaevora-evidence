"use strict";
const T = studioLocale.t;
const modal = document.getElementById("modal");
const $ = (id) =>
  (modal.open && modal.querySelector("#" + CSS.escape(id))) ||
  document.getElementById(id);
const app = $("app");
const broadProjects = new Set();
const projectTitles = new Map();
const projectMeta = new Map();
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
async function request(url, body, blob = false, method = null) {
  if (body && !(body instanceof FormData)) {
    const language = $("aiOutputLanguage")?.value || "auto";
    if (url.endsWith("/autorun") && body.options) {
      body = { ...body, options: { ...body.options, output_language: language } };
    } else if (/\/(?:routes\/recommend|workflow-jobs|search|protocol\/versions)$/.test(url)) {
      body = { ...body, output_language: language };
    }
  }
  const httpMethod = method || (body === undefined ? "GET" : "POST");
  const opts =
    body === undefined
      ? httpMethod === "GET"
        ? {}
        : { method: httpMethod }
      : {
          method: httpMethod,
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
  const [projects, trashed] = await Promise.all([
    request("/projects"),
    request("/projects?archived=1"),
  ]);
  projectTitles.clear();
  projectMeta.clear();
  for (const q of projects) {
    projectTitles.set(q.id, q.title);
    projectMeta.set(q.id, q);
  }
  for (const q of trashed) {
    projectMeta.set(q.id, q);
  }
  renderWorkspace();
  app.innerHTML =
    T("<header class=\"page-head\"><div><h1>研究课题</h1><p>打开已有课题，或选择一条分析路线新建课题。</p></div>") +
    btn("migrate", "从 V9 复制课题") +
    T("</header><section class=\"panel project-list\"><h2>我的研究（") +
    projects.length +
    T("）</h2>") +
    (projects.length
      ? projects
          .map((q) => {
            const rJobs = q.running_job_details || [];
            const hasLive = rJobs.some((j) => j.alive);
            const badge = q.running_jobs
              ? '<span class="tag warn-tag">' +
                E(
                  T(hasLive ? "后台运行中（{count}）" : "中断任务（{count}）", {
                    count: studioLocale.number(q.running_jobs),
                  }),
                ) +
                "</span>"
              : "";
            return (
              '<div class="project-row">' +
              btn(
                "open",
                "<strong>" +
                  E(q.title) +
                  '</strong><span class="tag">' +
                  E(T(routes[q.route].title)) +
                  "</span>" +
                  badge +
                  "<small>" +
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
              ) +
              '<div class="project-actions">' +
              (q.running_jobs
                ? btn("stopProjectJobs", "停止任务", "flat warn-btn", q.id)
                : "") +
              btn("renameProject", "重命名", "flat", q.id) +
              btn("archiveProject", "移入回收站", "flat danger", q.id) +
              "</div></div>"
            );
          })
          .join("")
      : T("<p class=\"empty\">暂无课题。可从下方选择路线开始。</p>")) +
    (trashed.length
      ? '<details class="trash-section"><summary>' +
        E(T("回收站（{count}）", { count: studioLocale.number(trashed.length) })) +
        "</summary>" +
        trashed
          .map(
            (q) =>
              '<div class="project-row trashed">' +
              '<div class="listitem static"><strong>' +
              E(q.title) +
              '</strong><span class="tag">' +
              E(T(routes[q.route].title)) +
              "</span><small>" +
              E(
                T("归档于 {date}", {
                  date: (q.archived_at || q.updated).slice(0, 10),
                }),
              ) +
              "</small></div>" +
              '<div class="project-actions">' +
              btn("restoreProject", "恢复", "flat", q.id) +
              btn("deleteProject", "彻底删除", "flat danger", q.id) +
              "</div></div>",
          )
          .join("") +
        "</details>"
      : "") +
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
