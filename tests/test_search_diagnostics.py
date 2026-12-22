"""Offline search capability diagnostics and synthetic fixture tests."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from medaevora_evidence import search_infra

SYNTHETIC_NBIB = """PMID- 12345678
OWN - NLM
STAT- PubMed-not-MEDLINE
TI  - Synthetic intervention trial for diagnostic workflow validation.
AB  - Background: synthetic record only. Results: no real patient data.
SO  - Example Journal. 2025;1(1):1-2.

PMID- 87654321
OWN - NLM
STAT- MEDLINE
TI  - Second synthetic cohort study with wrapped title
      across two lines.
AB  - Abstract line one
      and abstract line two.
SO  - Example Journal. 2025;1(2):3-4.
"""


class SearchDiagnosticsTests(unittest.TestCase):
    def test_environment_reports_presence_without_exposing_values(self):
        fake_env = {
            "NCBI_EMAIL": "researcher@example.test",
            "WOS_EXPANDED_API_KEY": "synthetic-placeholder-value",
        }
        with patch.dict(os.environ, fake_env, clear=True):
            report = search_infra.environment()
        serialized = json.dumps(report, ensure_ascii=False)
        self.assertNotIn("researcher@example.test", serialized)
        self.assertNotIn("synthetic-placeholder-value", serialized)
        self.assertEqual(report["profile"], "international")
        self.assertEqual(report["network"], "NOT_PROBED")
        self.assertFalse(report["production_ready"])
        self.assertTrue(report["environment_presence_only"]["NCBI_EMAIL"])
        self.assertFalse(report["environment_presence_only"]["ELSEVIER_API_KEY"])

        by_db = {entry["database"]: entry for entry in report["sources"]}
        self.assertEqual(by_db["pubmed"]["state"], "CONFIGURATION_PRESENT_NOT_PROBED")
        self.assertEqual(by_db["pubmed"]["keychain"], "NOT_READ")
        self.assertEqual(by_db["pubmed"]["entitlement"], "UNVERIFIED")
        self.assertEqual(by_db["embase"]["state"], "ENV_CREDENTIALS_NOT_OBSERVED")
        self.assertEqual(
            by_db["embase"]["missing_environment_names"], ["ELSEVIER_API_KEY"]
        )
        self.assertEqual(by_db["wos"]["state"], "CONFIGURATION_PRESENT_NOT_PROBED")
        self.assertTrue(
            by_db["wos"]["api_products"]["wos-expanded"]["environment_key_present"]
        )
        self.assertEqual(
            by_db["wos"]["api_products"]["wos-starter"]["abstracts"], "NOT_PROVIDED"
        )
        self.assertEqual(by_db["cnki"]["state"], "DEFERRED_NOT_CONFIGURED")
        self.assertEqual(by_db["cnki"]["network"], "NOT_REQUESTED")
        self.assertTrue(by_db["cnki"]["adapter_retained"])

    def test_groups_for_flags_metadata_conflicts_and_ambiguous_identity(self):
        rows = [
            {
                "record_key": "pubmed:r1:0",
                "database": "pubmed",
                "id": "1",
                "title": "Synthetic Trial Alpha",
                "year": "2024",
                "doi": "10.1000/alpha",
                "pmid": "1001",
                "abstract": "Text A",
            },
            {
                "record_key": "embase:r1:0",
                "database": "embase",
                "id": "2",
                "title": "Completely Different Title Beta",
                "year": "2020",
                "doi": "10.1000/alpha",
                "pmid": "",
                "abstract": "Text B",
            },
            {
                "record_key": "scopus:r1:0",
                "database": "scopus",
                "id": "3",
                "title": "Synthetic Trial Gamma",
                "year": "2025",
                "doi": "10.1000/gamma",
                "pmid": "2002",
                "abstract": "Text C",
            },
            {
                "record_key": "wos:r1:0",
                "database": "wos",
                "id": "4",
                "title": "Synthetic Trial Alpha",
                "year": "2024",
                "doi": "10.1000/alpha",
                "pmid": "2002",
                "abstract": "Text D",
            },
        ]
        groups, conflicts = search_infra.groups_for(rows)
        self.assertEqual(len(groups), 4)
        reasons = {item["reason"] for item in conflicts}
        self.assertIn("IDENTIFIER_METADATA_CONFLICT", reasons)
        self.assertIn("AMBIGUOUS_IDENTITY", reasons)

    def test_abstract_bundle_states_and_conflict_retention(self):
        rows = [
            {
                "record_key": "pubmed:r1:0",
                "database": "pubmed",
                "id": "p1",
                "title": "Synthetic Shared Study",
                "year": "2025",
                "doi": "10.1000/shared",
                "pmid": "3001",
                "journal": "Example J",
                "abstract": "",
                "source_audit_sha256": "a" * 64,
            },
            {
                "record_key": "embase:r1:0",
                "database": "embase",
                "id": "e1",
                "title": "Synthetic Shared Study",
                "year": "2025",
                "doi": "10.1000/shared",
                "pmid": "3001",
                "abstract": "Single available synthetic abstract.",
                "source_audit_sha256": "b" * 64,
            },
            {
                "record_key": "pubmed:r1:1",
                "database": "pubmed",
                "id": "p2",
                "title": "Synthetic Conflict Study",
                "year": "2025",
                "doi": "10.1000/conflict",
                "pmid": "3002",
                "abstract": "First synthetic abstract.",
                "source_audit_sha256": "c" * 64,
            },
            {
                "record_key": "embase:r1:1",
                "database": "embase",
                "id": "e2",
                "title": "Synthetic Conflict Study",
                "year": "2025",
                "doi": "10.1000/conflict",
                "pmid": "3002",
                "abstract": "Second distinct synthetic abstract.",
                "source_audit_sha256": "d" * 64,
            },
            {
                "record_key": "pubmed:r1:2",
                "database": "pubmed",
                "id": "p3",
                "title": "Synthetic Missing Abstract Study",
                "year": "2025",
                "doi": "10.1000/missing",
                "pmid": "3003",
                "abstract": "",
                "source_audit_sha256": "e" * 64,
            },
        ]
        unique, ledger, mapping, conflicts = search_infra.abstract_bundle(rows)
        self.assertEqual(conflicts, [])
        self.assertEqual(len(unique), 3)
        self.assertEqual(len(mapping), 5)
        states = {entry["record_key"]: entry for entry in ledger}
        self.assertEqual(states["pubmed:r1:0"]["state"], "CROSS_SOURCE_TEXT_PRESENT")
        self.assertFalse(states["pubmed:r1:0"]["fullness_verified"])
        self.assertEqual(states["pubmed:r1:1"]["state"], "CONFLICT_REVIEW")
        self.assertEqual(len(states["pubmed:r1:1"]["variants"]), 2)
        self.assertEqual(states["pubmed:r1:2"]["state"], "UNAVAILABLE")
        self.assertEqual(
            states["pubmed:r1:2"]["reason"], "NO_ABSTRACT_RETURNED_NOT_PROOF_OF_ABSENCE"
        )
        with self.assertRaises(ValueError):
            search_infra.abstract_bundle([rows[0], rows[0]])

    def test_nbib_compare_matches_synthetic_records_and_rejects_bad_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nbib = root / "synthetic.nbib"
            nbib.write_text(SYNTHETIC_NBIB, encoding="utf-8")
            result = search_infra.nbib_compare(nbib)
            self.assertEqual(result["state"], "MATCH_LOCAL_PARSER_COMPARISON")
            self.assertEqual(result["native_records"], 2)
            self.assertEqual(result["biopython_records"], 2)
            self.assertEqual(result["differences"], [])
            self.assertFalse(result["production_ready"])

            txt = root / "synthetic.txt"
            txt.write_text(SYNTHETIC_NBIB, encoding="utf-8")
            with self.assertRaises(ValueError):
                search_infra.nbib_compare(txt)

            link = root / "link.nbib"
            link.symlink_to(nbib)
            with self.assertRaises(ValueError):
                search_infra.nbib_compare(link)

    def test_seed_window_flags_dates_without_modifying_seeds(self):
        seeds = [
            {
                "pmid": "1001",
                "publication_date": "2024-06-01",
                "publication_date_source": "synthetic-epub",
            },
            {
                "pmid": "1002",
                "publication_date": "2026-02-01",
                "publication_date_source": "synthetic-epub",
            },
            {"pmid": "1003", "publication_date": "2024-06-01"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "seeds.json"
            path.write_text(json.dumps(seeds), encoding="utf-8")
            result = search_infra.seed_window(path, "2024-01-01", "2025-12-31")
            self.assertEqual(result["state"], "ADVISORY_ONLY")
            self.assertEqual(
                [item["state"] for item in result["seeds"]],
                [
                    "WITHIN_DECLARED_WINDOW",
                    "OUTSIDE_WINDOW_REVIEW_REQUIRED",
                    "DATE_REVIEW_REQUIRED",
                ],
            )
            with self.assertRaises(ValueError):
                search_infra.seed_window(path, "2025-12-31", "2024-01-01")
