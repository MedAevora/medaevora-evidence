"""Compatibility, bilingual AI output policy, and one unchanged provenance contract."""

import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from medaevora_evidence.v9 import web
from medaevora_evidence.v10 import jobs, prompts, store


class GlobalReadinessTests(unittest.TestCase):
    def test_legacy_imports_share_the_same_module_state(self):
        for path in (
            "v9.config",
            "v10",
            "v10.store",
            "v10.statistics.engine",
            "parsers",
        ):
            with self.subTest(path=path):
                fresh = importlib.import_module("medaevora_evidence." + path)
                self.assertIs(importlib.import_module("metasearch." + path), fresh)
        self.assertIs(importlib.import_module("metasearch.v10.store").db, store.db)

    def test_native_paths_uses_new_setting_without_creating_state(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            workspace = root / "Evidence workspace"
            state = root / "State folder"
            env = os.environ | {
                "MEDAEVORA_EVIDENCE_STATE_DIR": str(state),
                "MEDAEVORA_EVIDENCE_WORKSPACE": str(workspace),
                "METASEARCH_STATE_DIR": str(root / "old-state"),
                "METASEARCH_WORKSPACE": str(root / "old-workspace"),
            }
            for module in ("medaevora_evidence", "metasearch"):
                data = json.loads(
                    subprocess.check_output(
                        [sys.executable, "-m", module, "studio", "paths"], env=env
                    )
                )
                self.assertEqual(Path(data["config"]), state / "studio_config.json")
                self.assertEqual(Path(data["workspace"]), workspace.resolve())
            self.assertEqual(list(root.iterdir()), [])

    def test_authentication_accepts_both_token_headers(self):
        with patch.dict(
            os.environ, {"MEDAEVORA_EVIDENCE_ACCESS_TOKEN": "dummy-test-token"}
        ):
            with TestClient(web.create_app()) as client:
                self.assertEqual(client.get("/api/v10/routes").status_code, 401)
                for name in ("X-MedAevora-Evidence-Token", "X-MetaSearch-Token"):
                    response = client.get(
                        "/api/v10/routes", headers={name: "dummy-test-token"}
                    )
                    self.assertEqual(response.status_code, 200)

    def test_prompt_locale_preserves_the_structured_output_and_source_quote(self):
        source = "原始数据：45 人中 7 人发生事件。"
        client = Mock()
        row = {"quote": source, "study_id": "Study A", "page": 2, "decision": "include"}
        client.chat_json.return_value = row
        stage = "Return {quote, study_id, page, decision} using the eligibility rules."
        self.assertEqual(prompts.resolve_language("auto", "肺癌诊断"), "zh-CN")
        self.assertEqual(
            prompts.resolve_language("auto", "Lung cancer diagnosis"), "en-US"
        )
        self.assertEqual(prompts.resolve_language("zh-CN", "English question"), "zh-CN")
        with self.assertRaises(ValueError):
            prompts.resolve_language("en", "Example")
        for language, label in (
            ("en-US", "English (United States)"),
            ("zh-CN", "Simplified Chinese"),
        ):
            answer = jobs.ask(client, stage, {"pages": {2: source}}, language=language)
            system, payload = client.chat_json.call_args.args
            self.assertIn(label, system)
            self.assertIn(stage, system)
            self.assertIn("Preserve all requested JSON keys", system)
            self.assertIn("verbatim quotations", system)
            self.assertEqual(json.loads(payload)["pages"]["2"], source)
            self.assertEqual(answer, row)
        self.assertEqual(jobs.ask(client, stage, {"pages": {2: source}}), row)
        self.assertTrue(
            client.chat_json.call_args.args[0].startswith("仅输出合法 JSON 对象")
        )
