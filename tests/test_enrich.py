"""Offline unit tests for public biomedical API enrichment and AI re-screening."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from medaevora_evidence.v10 import enrich


class WebEnrichTests(unittest.TestCase):
    def test_reconstruct_openalex_abstract(self) -> None:
        inv = {"Patients": [0], "with": [1], "cancer": [2], "improved": [3]}
        self.assertEqual(
            enrich._reconstruct_openalex_abstract(inv),
            "Patients with cancer improved",
        )

    def test_title_match_rejects_unrelated_paper(self) -> None:
        self.assertTrue(
            enrich._title_matches(
                "Effect of Drug A on Survival in Pancreatic Cancer",
                "Effect of Drug A on Survival in Pancreatic Cancer.",
            )
        )
        self.assertFalse(
            enrich._title_matches(
                "Effect of Drug A on Survival in Pancreatic Cancer",
                "Solar panel efficiency in arid climates",
            )
        )

    def test_enrich_and_rescreen_updates_abstract_and_preserves_human_screen(
        self,
    ) -> None:
        p = {
            "id": "p1",
            "title": "Synthetic review",
            "question": "Does biomarker X diagnose disease Y?",
            "protocol": {"纳入标准": "Diagnostic accuracy study"},
            "reports": [
                {
                    "id": "R00001",
                    "title": "Diagnostic accuracy of biomarker X",
                    "doi": "10.1000/test",
                    "pmid": "12345678",
                    "abstract": "",
                    "screen": "pending",
                    "full": "pending",
                    "ai_screen": {
                        "round": "r1",
                        "decision": "uncertain",
                        "reason": "Missing abstract",
                    },
                }
            ],
        }
        fake_fetched = {
            "hits": [],
            "sources": [
                {"name": "PubMed", "url": "https://pubmed.ncbi.nlm.nih.gov/12345678/"}
            ],
            "best_abstract": "Methods: Prospective diagnostic cohort enrolling 200 patients. Results: Sensitivity 0.88, specificity 0.91.",
            "doi": "10.1000/test",
            "pmid": "12345678",
            "pmcid": "PMC9999999",
            "pub_types": ["Journal Article"],
            "is_oa": True,
            "errors": [],
        }
        fake_llm = MagicMock()
        fake_llm.chat_json.return_value = {
            "decision": "include",
            "reason": "Prospective diagnostic accuracy cohort matching protocol.",
            "missing_info": "",
        }
        with patch.object(enrich, "fetch_online_evidence", return_value=fake_fetched):
            res = enrich.enrich_and_rescreen(
                p, "R00001", language="zh-CN", client=fake_llm
            )

        rep = p["reports"][0]
        self.assertTrue(res["gained_abstract"])
        self.assertEqual(res["decision"], "include")
        self.assertIn("PubMed", res["reason"])
        self.assertEqual(rep["screen"], "pending")  # Human keeps final decision
        self.assertEqual(rep["pmcid"], "PMC9999999")
        self.assertIn("r1", rep["screen_opinions"])  # Previous AI opinion preserved
        self.assertEqual(rep["ai_screen"]["source"], "web_enrich")
        self.assertTrue(rep["web_enrichment"]["is_oa"])

    def test_no_online_sources_returns_honest_fallback(self) -> None:
        p = {
            "id": "p1",
            "title": "Synthetic review",
            "question": "Q",
            "protocol": {},
            "reports": [
                {
                    "id": "R00001",
                    "title": "Unindexed report",
                    "doi": "",
                    "pmid": "",
                    "abstract": "",
                    "screen": "pending",
                    "full": "pending",
                }
            ],
        }
        empty = {
            "hits": [],
            "sources": [],
            "best_abstract": "",
            "doi": "",
            "pmid": "",
            "pmcid": "",
            "pub_types": [],
            "is_oa": False,
            "errors": [],
        }
        fake_llm = MagicMock()
        with patch.object(enrich, "fetch_online_evidence", return_value=empty):
            res = enrich.enrich_and_rescreen(p, "R00001", client=fake_llm)
        self.assertFalse(res["enriched"])
        self.assertIsNone(res["decision"])
        fake_llm.chat_json.assert_not_called()

    def test_invalid_llm_decision_falls_back_to_uncertain(self) -> None:
        p = {
            "id": "p1",
            "title": "Synthetic review",
            "question": "Q",
            "protocol": {},
            "reports": [
                {
                    "id": "R00001",
                    "title": "Partial report",
                    "doi": "10.1000/test",
                    "pmid": "",
                    "abstract": "Short note.",
                    "screen": "pending",
                    "full": "pending",
                }
            ],
        }
        fake_fetched = {
            "hits": [],
            "sources": [{"name": "OpenAlex", "url": "https://openalex.org/W1"}],
            "best_abstract": "Short note.",
            "doi": "10.1000/test",
            "pmid": "",
            "pmcid": "",
            "pub_types": [],
            "is_oa": False,
            "errors": [],
        }
        fake_llm = MagicMock()
        fake_llm.chat_json.return_value = {"decision": "maybe", "reason": "Unclear"}
        with patch.object(enrich, "fetch_online_evidence", return_value=fake_fetched):
            res = enrich.enrich_and_rescreen(p, "R00001", client=fake_llm)
        self.assertEqual(res["decision"], "uncertain")


if __name__ == "__main__":
    unittest.main()
