"use strict";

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
const JOB_MESSAGE_CODES = {
  "review.missing_pdf_text": "{row} 没有可解析文字，请上传可搜索 PDF",
  "workflow.skipped_incomplete_rows": "{row} 跳过 {count} 行不完整或非标量的模型数据",
  "workflow.screening_pending": "{row} 初筛待决定",
  "workflow.fulltext_pending": "{row} 全文待决定",
  "workflow.missing_fulltext_evidence": "{row} 缺全文依据，无法标为已审查",
  "workflow.missing_study_id": "{row} 请关联研究 ID",
  "workflow.missing_exclusion_reason": "{row} 缺少排除或未获全文原因",
  "workflow.unparsed_pages": "{row} 存在未成功解析的页面",
  "workflow.needs_independent_fulltext_review": "{row} 需完成独立全文复核",
  "workflow.missing_current_run": "{row} 缺少当前版本的计算结果",
  "workflow.pending_ai_candidates": "{row} 有未处理的 AI 候选",
  "workflow.needs_independent_extraction_review": "{row} 需独立复核提取数据",
  "workflow.appraisal_incomplete": "{row} 未完成偏倚评价",
  "workflow.appraisal_missing_evidence": "{row} 部分研究缺评价、总体判断或依据",
  "workflow.appraisal_stale_study": "{row} 有已移除研究的偏倚评价，请重新保存评价",
  "workflow.certainty_incomplete": "{row} 未完成证据确定性评价",
  "search.login_required": "{row} · 网站要求登录或验证",
  "search.queries_missing": "检索式还缺 {count} 个来源",
  "search.queries_filled": "本次补齐 {count} 个来源的检索式",
  "search.reused_previous": "{row} 沿用上一次结果",
  "validation.missing_field": "{row}缺少 {field}，未报告不得填零",
  "validation.non_numeric_field": "{row} {field} 应为数值，比例请使用 0–1",
  "validation.invalid_numeric_field": "{row} {field} 数值无效",
  "validation.non_positive_field": "{row} {field} 应大于零",
  "validation.events_exceed_total": "{row} 事件人数超过分母",
  "validation.zero_diagnostic_denominator": "{row} 诊断分母为零",
  "validation.ci_estimate_mismatch": "{row} 95% CI 与估计值不一致",
  "validation.se_ci_mismatch": "{row} SE 与 95% CI 不一致，请检查尺度",
  "review.scanning_page": "{row} · 审查第 {page} 页",
  "fulltext.oa_failed": "{row} 获取开放全文失败，可手动查找并上传",
  "fulltext.unreadable_pdf": "{row} 没有可解析的全文，请上传可搜索 PDF",
  "fulltext.unauthorized_manual": "{row} 未授权全文，保留本地手工路径",
  "job.service_restarted": "服务重启，可从已保存阶段恢复",
  "search.queries_saved": "已读取并保存当前检索式",
};
function formatJobCode(code, params = {}) {
  if (code === "search.result") {
    if (studioLocale.language() === "zh-CN") return null;
    const base = T("{source} · {status} · {count} 条题录", {
      source: params.source,
      status: T(params.status),
      count: studioLocale.number(+params.count),
    });
    return params.reason ? base + " · " + T(params.reason) : base;
  }
  if (code === "search.running") {
    return T("正在检索 {source}", { source: T(params.source) });
  }
  if (code === "search.resumed") {
    return T("继续检索 {source}", { source: T(params.source) });
  }
  if (code === "screen.progress") {
    return T("题名摘要筛选 {current} / {total}", {
      current: studioLocale.number(+params.current),
      total: studioLocale.number(+params.total),
    });
  }
  const template = JOB_MESSAGE_CODES[code];
  return template ? T(template, params) : null;
}
function jobMessage(message) {
  if (message && typeof message === "object") {
    const code = message.code || message.message_code;
    const params = message.params || message.message_params || {};
    if (code) {
      const rendered = formatJobCode(code, params);
      if (rendered !== null) return rendered;
    }
    message = message.message;
  }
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
          E(jobMessage(event)) +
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
    jobMessage(j),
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
