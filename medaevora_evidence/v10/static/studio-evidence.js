"use strict";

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
const needsManualReview = (r) =>
  r.screen === "pending" && (!r.ai_screen || r.ai_screen.decision === "uncertain");
const reportsFor = (n) => {
  if (n === 7) return p.reports.filter((r) => r.screen === "include");
  if (n === 6) {
    if (screenFilter === "needs_review")
      return p.reports.filter(needsManualReview);
    if (screenFilter !== "all")
      return p.reports.filter((r) => r.screen === screenFilter);
    return [...p.reports].sort(
      (a, b) => Number(needsManualReview(b)) - Number(needsManualReview(a)),
    );
  }
  return p.reports;
};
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
  const merged = p.reports.filter(
    (r) => (r.records || []).length > 1 || (r.aliases || []).length > 0,
  );
  const chosenCount = pairs.filter(
    (pair) => pair.confidence === "high" && pair.decision !== "uncertain",
  ).length;
  const sourceSummary = (r) => {
    const counts = new Map();
    for (const row of r.records || []) {
      const label = dbName(row.db);
      counts.set(label, (counts.get(label) || 0) + 1);
    }
    return [...counts.entries()].map(([k, n]) => k + " × " + n).join("、");
  };
  return (
    note(
      "入库时系统已经按 DOI、PMID 和一致题名合并明显重复。AI 可检查相似标题及可能的跨语言版本；不同报告引用同一研究时，保留两篇并关联研究 ID。",
    ) +
    (p.dedup_confirmed
      ? '<div class="notice ok-notice">' +
        E(
          T("去重已确认，可随时进入第 6 步筛选。"),
        ) +
        "</div>"
      : "") +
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
    (merged.length
      ? '<details class="merged-summary" open><summary>' +
        E(
          T("自动去重明细（已合并 {count} 组重复报告）", {
            count: studioLocale.number(merged.length),
          }),
        ) +
        "</summary>" +
        table(
          [T("保留报告"), T("合并条数"), T("来源分布")],
          merged.slice(0, 50).map((r) => [
            reportTitle(r) +
              ((r.aliases || []).length
                ? "<br><small>" +
                  E(
                    T("含合并标题：{titles}", {
                      titles: r.aliases
                        .map((a) => a.title || a.id)
                        .slice(0, 3)
                        .join("；"),
                    }),
                  ) +
                  "</small>"
                : ""),
            E(
              T("合并 {count} 条", {
                count: studioLocale.number((r.records || []).length),
              }),
            ),
            E(sourceSummary(r)),
          ]),
        ) +
        (merged.length > 50
          ? note(
              T("仅展示前 50 组，共 {count} 组。", {
                count: studioLocale.number(merged.length),
              }),
            )
          : "") +
        "</details>"
      : note("未发现明显重复（DOI / PMID / 完全一致题名），全部入库报告已保留。")) +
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
      ? (() => {
          const indexed = pairs.map((pair, i) => ({ pair, i }));
          const isManual = (pair) =>
            pair.confidence !== "high" || pair.decision === "uncertain";
          const manualItems = indexed.filter(({ pair }) => isManual(pair));
          const preItems = indexed.filter(({ pair }) => !isManual(pair));
          const renderPairRows = (list) =>
            table(
              [T("两篇报告"), T("AI 建议及理由"), T("确认处理")],
              list.map(({ pair, i }) => [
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
                  isManual(pair) ? "" : pair.decision,
                ),
              ]),
            );
          return (
            T("<h2>确认 AI 建议与存疑报告</h2>") +
            '<p class="muted-note" id="dedupProgress">' +
            E(
              T("待手动判断 {manual} 对 · AI 已预选 {chosen} / 共 {total} 对。", {
                manual: studioLocale.number(manualItems.length),
                chosen: studioLocale.number(chosenCount),
                total: studioLocale.number(pairs.length),
              }),
            ) +
            "</p>" +
            (manualItems.length
              ? '<div class="manual-focus"><h3>' +
                E(
                  T("待我手动判断（{count} 对）", {
                    count: studioLocale.number(manualItems.length),
                  }),
                ) +
                "</h3>" +
                renderPairRows(manualItems) +
                "</div>"
              : "") +
            (preItems.length
              ? '<details class="preselected-group"' +
                (manualItems.length ? "" : " open") +
                "><summary>" +
                E(
                  T("AI 已预选高置信度（{count} 对，可展开复核）", {
                    count: studioLocale.number(preItems.length),
                  }),
                ) +
                "</summary>" +
                renderPairRows(preItems) +
                "</details>"
              : "")
          );
        })()
      : T("<p>当前没有待确认的重复候选。</p>")) +
    summary(
      "查看入库报告",
      pager(p.reports.length) +
        table(
          [T("报告"), "来源", "研究 ID"],
          pageReports(5).map((r) => [
            reportTitle(r),
            E(sourceSummary(r)),
            E(r.studies.join("、") || T("待关联")),
          ]),
        ),
    ) +
    '<div id="dedupFeedback" aria-live="polite"></div>' +
    actions(
      btn("confirmDedup", "确认去重并进入筛选", "primary", "", searchBusy()),
      p.dedup_confirmed && !pairs.length
        ? btn("go", "前往第 6 步：题名摘要筛选 →", "", 6)
        : "",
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
  const pendingAdopt = latest?.status === "done"
    ? p.reports.filter((r) => {
        const ai = r.ai_screen || {};
        if (ai.round !== latest.id || r.full !== "pending") return false;
        if (r.screen !== "pending" && !(latest.scope === "included" && r.screen === "include"))
          return false;
        return ai.decision === "include" || ai.decision === "exclude";
      }).length
    : 0;
  const manualReviewCount = p.reports.filter(needsManualReview).length;
  return (
    note(
      T("可以手工初筛或发起一轮 AI 筛选。对摘要不全或存疑的报告，可点击「AI 联网补全并复筛」查询公开文献库（PubMed / Europe PMC / OpenAlex / Crossref）。"),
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
    screenAdoption(latest, pendingAdopt) +
    actions(
      btn(
        "openRound",
        rounds.length ? T("发起下一轮 AI 筛选") : T("开始 AI 题名摘要筛选"),
        pendingAdopt ? "" : "primary",
        "",
        searchBusy(),
      ),
      manualReviewCount || screenFilter === "needs_review"
        ? btn(
            "focusManualScreen",
            screenFilter === "needs_review"
              ? T("显示全部报告")
              : T("集中查看待手动判断（{count} 篇）", {
                  count: studioLocale.number(manualReviewCount),
                }),
            screenFilter === "needs_review" ? "" : "warn-action",
          )
        : "",
      select(
        "screenFilter",
        "显示报告",
        {
          all: "全部（待判断置顶）",
          needs_review: "待我手动判断",
          pending: "待定",
          include: "已纳入",
          exclude: "已排除",
        },
        screenFilter,
      ),
    ) +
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

function screenAdoption(latest, pendingAdopt) {
  if (!latest || latest.status !== "done") return "";
  if (!pendingAdopt) {
    return (
      '<div class="notice ok-notice">' +
      E(T("本轮明确的 AI 纳排建议已处理完毕。")) +
      "</div>"
    );
  }
  return (
    '<div class="adopt-banner">' +
    note(
      T("有 {count} 篇待采纳的明确 AI 建议（不确定意见保留待复核，单项复核意见不会被批量采纳）。", {
        count: studioLocale.number(pendingAdopt),
      }),
    ) +
    actions(
      btn(
        "adoptRoundClear",
        "采纳本轮明确纳入与排除",
        "primary",
        latest.id,
        searchBusy(),
      ),
      btn(
        "adoptRoundInclude",
        "仅采纳本轮纳入建议",
        "",
        latest.id,
        searchBusy(),
      ),
    ) +
    "</div>"
  );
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
  const tagCls =
    ai?.decision === "include"
      ? "ok-tag"
      : ai?.decision === "exclude"
        ? "bad-tag"
        : "warn-tag";
  const history = Object.values(r.screen_opinions || {}).sort(
    (a, b) =>
      p.screen_rounds?.[b.round]?.number - p.screen_rounds?.[a.round]?.number,
  );
  return (
    (ai
      ? '<p><span class="tag ' +
        tagCls +
        '">' +
        E(T("AI 建议 · {decision}", { decision: T(decisionLabels[ai.decision]) })) +
        "</span> " +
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
  const missingReasons = p.reports.filter((r) =>
    full
      ? r.screen === "include" &&
        ["exclude", "unavailable"].includes(r.full) &&
        !(r.full_reason || r.reason || "").trim()
      : r.screen === "exclude" && !(r.screen_reason || r.reason || "").trim(),
  ).length;
  const stepDone = full
    ? p.workflow[6].status === "done"
    : c.unique > 0 && c.screened === c.unique;
  return (
    (full ? fulltextTools() : screenTools()) +
    (stepDone
      ? '<div class="notice ok-notice">' +
        E(
          full
            ? T("全文决定已全部保存（纳入 {count} 篇），可进入第 8 步提取数据。", {
                count: studioLocale.number(c.included_reports),
              })
            : T("初筛已全部完成（纳入 {included} / 共 {unique} 篇），可进入第 7 步全文审查。", {
                included: studioLocale.number(c.sought),
                unique: studioLocale.number(c.unique),
              }),
        ) +
        "</div>"
      : note(
          full
            ? T("初筛纳入 {sought} 篇，已获得全文 {retrieved} 篇。", {
                sought: studioLocale.number(c.sought),
                retrieved: studioLocale.number(c.retrieved),
              })
            : T("已保存初筛决定 {screened} / {unique} 篇。", {
                screened: studioLocale.number(c.screened),
                unique: studioLocale.number(c.unique),
              }),
        )) +
    (missingReasons
      ? note(
          T("提示：有 {count} 篇排除/未获全文的报告尚未填写理由，第 13 步复核前需补全。", {
            count: studioLocale.number(missingReasons),
          }),
          "warn",
        )
      : "") +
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
            if (!full) {
              const needsEnrich =
                !r.abstract ||
                r.abstract.length < 180 ||
                r.ai_screen?.decision === "uncertain";
              const webSources = (r.web_enrichment?.sources || [])
                .map(
                  (s) =>
                    '<a class="source-link" target="_blank" rel="noopener" href="' +
                    E(s.url) +
                    '">' +
                    E(s.name) +
                    "</a>",
                )
                .join(" ");
              return [
                title +
                  screenOpinion(r) +
                  (webSources
                    ? '<p class="source-links">' +
                      E(T("联网核验来源：")) +
                      webSources +
                      "</p>"
                    : "") +
                  (r.abstract
                    ? summary("查看摘要", "<p>" + E(r.abstract) + "</p>")
                    : T("<p>无摘要，请谨慎判断。</p>")) +
                  '<div class="record-actions">' +
                  btn(
                    "webEnrichScreen",
                    "AI 联网补全并复筛",
                    needsEnrich ? "flat enrich-btn" : "flat",
                    r.id,
                    searchBusy(),
                  ) +
                  btn(
                    "secondOpinion",
                    "AI 独立复筛",
                    "flat",
                    r.id,
                    searchBusy(),
                  ) +
                  "</div>",
                screen,
                reason,
              ];
            }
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
            stepDone ? "" : "primary",
          ),
          stepDone
            ? btn(
                "go",
                full
                  ? "前往第 8 步：数据提取与核验 →"
                  : "前往第 7 步：全文资格审查 →",
                "primary",
                full ? 8 : 7,
              )
            : "",
        )
      : note(full ? T("当前没有初筛已纳入的报告。") : T("此筛选条件下没有报告。"))) +
    '<div id="screenFeedback" aria-live="polite"></div>'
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
