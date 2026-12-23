"use strict";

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
  if (p && !p.archived) projectTitles.set(p.id, p.title);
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
  if (a === "renameProject") {
    const q = projectMeta.get(d);
    if (!q) return;
    dialog(
      T("重命名课题"),
      input("renameTitle", "课题名称", q.title, "输入新的课题名称") +
        actions(btn("saveRename", "保存名称", "primary", d)),
    );
    return;
  }
  if (a === "saveRename") {
    const q = projectMeta.get(d);
    const title = value("renameTitle");
    if (!title) throw Error(T("课题名称不能为空"));
    await request("/projects/" + d + "/rename", { title, rev: q.rev });
    modal.close();
    await home();
    notify(T("课题已重命名"));
    return;
  }
  if (a === "stopProjectJobs") {
    await request("/projects/" + d + "/jobs/stop", {});
    await home();
    notify(T("已发送停止信号，请稍候刷新状态"));
    return;
  }
  if (a === "archiveProject") {
    const q = projectMeta.get(d);
    if (!q) return;
    if (q.running_jobs) {
      dialog(
        T("移入回收站"),
        note(
          T("该课题当前有 {count} 个运行中或中断的任务。停止后即可移入回收站。", {
            count: studioLocale.number(q.running_jobs),
          }),
          "warn",
        ) +
          "<p><strong>" +
          E(q.title) +
          "</strong></p>" +
          actions(
            btn("stopAndArchiveProject", "停止任务并移入回收站", "primary", d),
          ),
      );
      return;
    }
    dialog(
      T("移入回收站"),
      note("课题将移入回收站，所有版本、分析结果与附件都会保留，可随时恢复。") +
        '<p><strong>' +
        E(q.title) +
        "</strong></p>" +
        actions(btn("confirmArchiveProject", "确认移入回收站", "primary", d)),
    );
    return;
  }
  if (a === "stopAndArchiveProject") {
    await request("/projects/" + d + "/jobs/stop", {});
    let archivedOk = false;
    for (let i = 0; i < 6; i++) {
      try {
        await request("/projects/" + d + "/archive", {});
        archivedOk = true;
        break;
      } catch (err) {
        if (i === 5) {
          await home();
          notify(T("已发送停止信号，后台任务仍在收尾，请几秒后重试"));
          return;
        }
        await new Promise((resolve) => setTimeout(resolve, 400));
      }
    }
    if (archivedOk) {
      modal.close();
      await home();
      notify(T("已停止任务并将课题移入回收站"));
    }
    return;
  }
  if (a === "confirmArchiveProject") {
    await request("/projects/" + d + "/archive", {});
    modal.close();
    await home();
    notify(T("课题已移入回收站"));
    return;
  }
  if (a === "restoreProject") {
    await request("/projects/" + d + "/unarchive", {});
    await home();
    notify(T("课题已从回收站恢复"));
    return;
  }
  if (a === "deleteProject") {
    const q = projectMeta.get(d);
    if (!q) return;
    dialog(
      T("彻底删除课题"),
      note("此操作不可恢复，将永久删除该课题的全部版本、分析快照、任务记录与本地附件。", "warn") +
        "<p><strong>" +
        E(q.title) +
        "</strong></p>" +
        check("confirmDeleteProject", "我确认彻底删除此课题及全部数据") +
        actions(btn("confirmDeleteProjectBtn", "确认彻底删除", "danger", d)),
    );
    return;
  }
  if (a === "confirmDeleteProjectBtn") {
    if (!yes("confirmDeleteProject"))
      throw Error(T("请先勾选确认选项后再彻底删除"));
    await request("/projects/" + d, undefined, false, "DELETE");
    modal.close();
    await home();
    notify(T("课题已彻底删除"));
    return;
  }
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
      index: i,
    }));
    const missing = items.filter((pair) => !pair.decision);
    for (const item of items) {
      const el = $("dedup" + item.index);
      if (!el) continue;
      el.classList.toggle("dedup-missing", !item.decision);
      el.closest("tr")?.classList.toggle("dedup-row-missing", !item.decision);
    }
    const fb = $("dedupFeedback");
    if (missing.length) {
      const msg = T(
        "尚有 {count} 对存疑报告未选择处理方式，已为你定位到第一项。",
        { count: studioLocale.number(missing.length) },
      );
      if (fb) fb.innerHTML = note(msg, "warn");
      const firstEl = $("dedup" + missing[0].index);
      firstEl?.scrollIntoView({ behavior: "smooth", block: "center" });
      firstEl?.focus({ preventScroll: true });
      throw Error(msg);
    }
    if (fb) fb.innerHTML = "";
    try {
      await update(
        "/dedup/confirm",
        {
          items: items.map(({ ids, decision }) => ({ ids, decision })),
          confirm: a === "confirmDedup",
        },
        a === "confirmDedup" ? 6 : 5,
      );
    } catch (err) {
      if (fb) fb.innerHTML = note(err.message, "warn");
      throw err;
    }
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
  if (a === "focusManualScreen") {
    screenFilter = screenFilter === "needs_review" ? "all" : "needs_review";
    page = 0;
    render();
    return;
  }
  if (a === "webEnrichScreen") {
    const targetBtn = document.querySelector(
      '[data-do="webEnrichScreen"][data-val="' + CSS.escape(d) + '"]',
    );
    if (targetBtn) {
      targetBtn.disabled = true;
      targetBtn.textContent = T("正在联网补全…");
    }
    try {
      const resp = await request(
        path() + "/reports/" + encodeURIComponent(d) + "/web-enrich-screen",
        { rev: p.rev },
      );
      p = resp.project;
      const enr = resp.enrichment;
      render();
      const fb = $("screenFeedback");
      const summaryMsg = enr.enriched
        ? T("已联网查询 {sources}，并更新 {rid} 的 AI 建议：{decision}。", {
            sources: enr.sources.map((s) => s.name).join(" / "),
            rid: d,
            decision: T(decisionLabels[enr.decision] || "需人工判断"),
          })
        : enr.reason;
      if (fb)
        fb.innerHTML = enr.enriched
          ? '<div class="notice ok-notice">' + E(summaryMsg) + "</div>"
          : note(summaryMsg, "warn");
      recordFeedback(summaryMsg, enr.enriched ? "success" : "warn");
    } catch (err) {
      if (targetBtn) {
        targetBtn.disabled = false;
        targetBtn.textContent = T("AI 联网补全并复筛");
      }
      const fb = $("screenFeedback");
      if (fb) fb.innerHTML = note(err.message, "warn");
      throw err;
    }
    return;
  }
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
    const fb = $("screenFeedback");
    const msg = T("已采纳本轮建议，已保存初筛决定 {screened} / {unique} 篇。", {
      screened: studioLocale.number(p.counts?.screened ?? 0),
      unique: studioLocale.number(p.counts?.unique ?? 0),
    });
    if (fb) fb.innerHTML = '<div class="notice ok-notice">' + E(msg) + "</div>";
    recordFeedback(msg, "success");
  }
  if (a === "stageWork") {
    const [action, rid] = d.split("/");
    await startStageWork(action, { rid, aid });
  }
  if (a === "viewJob") {
    const j = await request("/jobs/" + d);
    dialog(
      T("任务日志"),
      note(T(jobLabels[j.status] || j.status) + " · " + jobMessage(j)) +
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
    const stillPending =
      step === 6 && p.counts
        ? Math.max(0, p.counts.unique - p.counts.screened)
        : 0;
    const msg =
      step === 6 && p.counts
        ? stillPending
          ? T("已保存本页决定，仍有 {count} 篇待定。", {
              count: studioLocale.number(stillPending),
            })
          : T("已保存全部初筛决定（纳入 {included} / 共 {unique} 篇），可前往第 7 步。", {
              included: studioLocale.number(p.counts.sought),
              unique: studioLocale.number(p.counts.unique),
            })
        : T("已保存本页决定。");
    const fb = $("screenFeedback");
    if (fb)
      fb.innerHTML = stillPending
        ? note(msg, "warn")
        : '<div class="notice ok-notice">' + E(msg) + "</div>";
    recordFeedback(msg, "success");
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
  if (/^dedup\d+$/.test(e.target.id)) {
    e.target.classList.toggle("dedup-missing", !e.target.value);
    e.target.closest("tr")?.classList.toggle("dedup-row-missing", !e.target.value);
  }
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
