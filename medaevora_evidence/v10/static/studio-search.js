"use strict";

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

