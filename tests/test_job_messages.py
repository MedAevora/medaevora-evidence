"""Tests for structured V10 job message codes and backward compatibility."""

import unittest
from unittest.mock import patch

from medaevora_evidence.v10 import jobs, messages


class JobMessageCodesTests(unittest.TestCase):
    def test_classifies_search_and_screening_messages_with_typed_params(self):
        self.assertEqual(
            messages.classify("正在检索 PubMed"),
            {"code": "search.running", "params": {"source": "PubMed"}},
        )
        self.assertEqual(
            messages.classify("继续检索 Crossref"),
            {"code": "search.resumed", "params": {"source": "Crossref"}},
        )
        self.assertEqual(
            messages.classify("PubMed 检索成功，已取得 42 条"),
            {
                "code": "search.result",
                "params": {"source": "PubMed", "status": "检索成功", "count": 42},
            },
        )
        self.assertEqual(
            messages.classify("Embase 检索失败，已取得 0 条。 缺少凭据"),
            {
                "code": "search.result",
                "params": {
                    "source": "Embase",
                    "status": "检索失败",
                    "count": 0,
                    "reason": "缺少凭据",
                },
            },
        )
        self.assertEqual(
            messages.classify("题名摘要筛选 12 / 80"),
            {"code": "screen.progress", "params": {"current": 12, "total": 80}},
        )

    def test_classifies_workflow_validation_and_fulltext_messages(self):
        cases = [
            (
                "第 2 行 跳过 3 行不完整或非标量的模型数据",
                "workflow.skipped_incomplete_rows",
                {"row": "第 2 行", "count": 3},
            ),
            (
                "第 1 行缺少 events_t，未报告不得填零",
                "validation.missing_field",
                {"row": "第 1 行", "field": "events_t"},
            ),
            (
                "R1 · 审查第 4 页",
                "review.scanning_page",
                {"row": "R1", "page": 4},
            ),
            (
                "R2 未授权全文，保留本地手工路径",
                "fulltext.unauthorized_manual",
                {"row": "R2"},
            ),
            ("服务重启，可从已保存阶段恢复", "job.service_restarted", {}),
            ("已读取并保存当前检索式", "search.queries_saved", {}),
        ]
        for text, code, params in cases:
            with self.subTest(text=text):
                self.assertEqual(
                    messages.classify(text), {"code": code, "params": params}
                )

    def test_unknown_message_returns_none(self):
        self.assertIsNone(messages.classify("Custom operator note"))
        self.assertIsNone(messages.classify(""))
        self.assertIsNone(messages.classify(None))

    def test_log_job_preserves_legacy_message_and_attaches_structured_fields(self):
        job = {"id": "j1", "pid": "p1", "events": []}
        with patch.object(jobs, "checkpoint") as cp:
            jobs.log_job(job, "running", "题名摘要筛选 5 / 20", step=6)
        event = job["events"][-1]
        self.assertEqual(event["message"], "题名摘要筛选 5 / 20")
        self.assertEqual(event["code"], "screen.progress")
        self.assertEqual(event["params"], {"current": 5, "total": 20})
        self.assertEqual(job["message_code"], "screen.progress")
        self.assertEqual(job["message_params"], {"current": 5, "total": 20})
        cp.assert_called_once_with(job, "running", "题名摘要筛选 5 / 20")

        with patch.object(jobs, "checkpoint"):
            jobs.log_job(job, "running", "Unrecognized dynamic message", step=6)
        self.assertNotIn("code", job["events"][-1])
        self.assertNotIn("message_code", job)
