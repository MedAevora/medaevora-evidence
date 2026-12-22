"""Structured diagnostic codes for V10 job events while preserving legacy message strings."""

from __future__ import annotations

import re
from typing import Any

# Regexes match persisted Chinese protocol messages as data contracts.
# Every tuple maps (code, compiled_pattern, numeric_group_names).
_PATTERNS: tuple[tuple[str, re.Pattern[str], frozenset[str]], ...] = (
    (
        "search.result",
        re.compile(
            r"^(?P<source>.+?) (?P<status>检索失败|来源暂不可用|部分获取|需人工导入|检索成功)，已取得 (?P<count>\d+) 条(?:。 (?P<reason>.+))?$"
        ),
        frozenset({"count"}),
    ),
    ("search.running", re.compile(r"^正在检索 (?P<source>.+)$"), frozenset()),
    ("search.resumed", re.compile(r"^继续检索 (?P<source>.+)$"), frozenset()),
    (
        "screen.progress",
        re.compile(r"^题名摘要筛选 (?P<current>\d+) / (?P<total>\d+)$"),
        frozenset({"current", "total"}),
    ),
    (
        "review.missing_pdf_text",
        re.compile(r"^(?P<row>.+) 没有可解析文字，请上传可搜索 PDF$"),
        frozenset(),
    ),
    (
        "workflow.skipped_incomplete_rows",
        re.compile(r"^(?P<row>.+) 跳过 (?P<count>\d+) 行不完整或非标量的模型数据$"),
        frozenset({"count"}),
    ),
    (
        "workflow.screening_pending",
        re.compile(r"^(?P<row>.+) 初筛待决定$"),
        frozenset(),
    ),
    ("workflow.fulltext_pending", re.compile(r"^(?P<row>.+) 全文待决定$"), frozenset()),
    (
        "workflow.missing_fulltext_evidence",
        re.compile(r"^(?P<row>.+) 缺全文依据，无法标为已审查$"),
        frozenset(),
    ),
    (
        "workflow.missing_study_id",
        re.compile(r"^(?P<row>.+) 请关联研究 ID$"),
        frozenset(),
    ),
    (
        "workflow.missing_exclusion_reason",
        re.compile(r"^(?P<row>.+) 缺少排除或未获全文原因$"),
        frozenset(),
    ),
    (
        "workflow.unparsed_pages",
        re.compile(r"^(?P<row>.+) 存在未成功解析的页面$"),
        frozenset(),
    ),
    (
        "workflow.needs_independent_fulltext_review",
        re.compile(r"^(?P<row>.+) 需完成独立全文复核$"),
        frozenset(),
    ),
    (
        "workflow.missing_current_run",
        re.compile(r"^(?P<row>.+) 缺少当前版本的计算结果$"),
        frozenset(),
    ),
    (
        "workflow.pending_ai_candidates",
        re.compile(r"^(?P<row>.+) 有未处理的 AI 候选$"),
        frozenset(),
    ),
    (
        "workflow.needs_independent_extraction_review",
        re.compile(r"^(?P<row>.+) 需独立复核提取数据$"),
        frozenset(),
    ),
    (
        "workflow.appraisal_incomplete",
        re.compile(r"^(?P<row>.+) 未完成偏倚评价$"),
        frozenset(),
    ),
    (
        "workflow.appraisal_missing_evidence",
        re.compile(r"^(?P<row>.+) 部分研究缺评价、总体判断或依据$"),
        frozenset(),
    ),
    (
        "workflow.appraisal_stale_study",
        re.compile(r"^(?P<row>.+) 有已移除研究的偏倚评价，请重新保存评价$"),
        frozenset(),
    ),
    (
        "workflow.certainty_incomplete",
        re.compile(r"^(?P<row>.+) 未完成证据确定性评价$"),
        frozenset(),
    ),
    (
        "search.login_required",
        re.compile(r"^(?P<row>.+) · 网站要求登录或验证$"),
        frozenset(),
    ),
    (
        "search.queries_missing",
        re.compile(r"^检索式还缺 (?P<count>\d+) 个来源$"),
        frozenset({"count"}),
    ),
    (
        "search.queries_filled",
        re.compile(r"^本次补齐 (?P<count>\d+) 个来源的检索式$"),
        frozenset({"count"}),
    ),
    (
        "search.reused_previous",
        re.compile(r"^(?P<row>.+) 沿用上一次结果$"),
        frozenset(),
    ),
    (
        "validation.missing_field",
        re.compile(r"^(?P<row>.+?)缺少 (?P<field>[^ ]+)，未报告不得填零$"),
        frozenset(),
    ),
    (
        "validation.non_numeric_field",
        re.compile(r"^(?P<row>.+?) (?P<field>[^ ]+) 应为数值，比例请使用 0–1$"),
        frozenset(),
    ),
    (
        "validation.invalid_numeric_field",
        re.compile(r"^(?P<row>.+?) (?P<field>[^ ]+) 数值无效$"),
        frozenset(),
    ),
    (
        "validation.non_positive_field",
        re.compile(r"^(?P<row>.+?) (?P<field>[^ ]+) 应大于零$"),
        frozenset(),
    ),
    (
        "validation.events_exceed_total",
        re.compile(r"^(?P<row>.+?) 事件人数超过分母$"),
        frozenset(),
    ),
    (
        "validation.zero_diagnostic_denominator",
        re.compile(r"^(?P<row>.+?) 诊断分母为零$"),
        frozenset(),
    ),
    (
        "validation.ci_estimate_mismatch",
        re.compile(r"^(?P<row>.+?) 95% CI 与估计值不一致$"),
        frozenset(),
    ),
    (
        "validation.se_ci_mismatch",
        re.compile(r"^(?P<row>.+?) SE 与 95% CI 不一致，请检查尺度$"),
        frozenset(),
    ),
    (
        "review.scanning_page",
        re.compile(r"^(?P<row>.+?) · 审查第 (?P<page>\d+) 页$"),
        frozenset({"page"}),
    ),
    (
        "fulltext.oa_failed",
        re.compile(r"^(?P<row>.+?) 获取开放全文失败，可手动查找并上传$"),
        frozenset(),
    ),
    (
        "fulltext.unreadable_pdf",
        re.compile(r"^(?P<row>.+?) 没有可解析的全文，请上传可搜索 PDF$"),
        frozenset(),
    ),
    (
        "fulltext.unauthorized_manual",
        re.compile(r"^(?P<row>.+?) 未授权全文，保留本地手工路径$"),
        frozenset(),
    ),
    (
        "job.service_restarted",
        re.compile(r"^服务重启，可从已保存阶段恢复$"),
        frozenset(),
    ),
    (
        "search.queries_saved",
        re.compile(r"^已读取并保存当前检索式$"),
        frozenset(),
    ),
)


def classify(message: object) -> dict[str, Any] | None:
    """Return a structured {code, params} payload for known job messages, else None."""
    text = str(message or "")
    for code, pattern, numeric in _PATTERNS:
        match = pattern.fullmatch(text)
        if not match:
            continue
        params: dict[str, Any] = {}
        for key, value in match.groupdict().items():
            if value is None:
                continue
            params[key] = int(value) if key in numeric else value
        return {"code": code, "params": params}
    return None
