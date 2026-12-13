"""Offline V10 integration tests. Real R workers are exercised when available."""

import io
import math
import shutil
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pypdf import PdfWriter
from metasearch.v9.web import create_app
from metasearch.v9.advanced_meta import run_pairwise_advanced, run_network_meta
from metasearch.v10 import store, jobs, evidence, figures
from metasearch.v10.statistics import engine
from metasearch.v10.statistics.analysis import analyze, normalize

BINARY = [
    dict(study_id=str(i), n_t=50, n_c=52, events_t=i + 2, events_c=i + 4)
    for i in range(1, 4)
]
ROWS = {
    "A": BINARY,
    "B": [
        dict(study_id=str(i), arm=a, events=ord(a) - 61 + i, n=100)
        for i, arms in enumerate(["AB", "AC", "BC", "ABC"])
        for a in arms
    ],
    "C": [
        dict(study_id=str(i), threshold="37", tp=x, fn=100 - x, fp=y, tn=100 - y)
        for i, (x, y) in enumerate(
            [
                (65, 12),
                (92, 1),
                (67, 30),
                (54, 22),
                (38, 30),
                (72, 20),
                (75, 45),
                (90, 25),
                (88, 6),
                (45, 10),
            ]
        )
    ],
    "D": [
        dict(study_id=str(i), n=100, events=x) for i, x in enumerate((0, 4, 21, 34, 55))
    ],
    "E": [
        dict(study_id=str(i), estimate=i, lo=i * 0.5, hi=i * 2, adjusted="age")
        for i in (1, 2, 3)
    ],
    "F": BINARY,
    "G": [dict(study_id=str(i), estimate=0.8, se=0.1) for i in range(3)],
}


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = Path(tmp.name)
        for target in (
            "metasearch.v10.store.ensure_workspace",
            "metasearch.v9.config.ensure_workspace",
        ):
            mock = patch(target, return_value=self.ws)
            mock.start()
            self.addCleanup(mock.stop)
        self.c = TestClient(create_app())

    def post(self, url, **kwargs):
        resp = self.c.post("/api/v10" + url, **kwargs)
        self.assertEqual(resp.status_code, 200, resp.text[:250])
        return resp.json()

    def make(self, route="A", entry="table"):
        p = self.post(
            "/projects",
            json=dict(title="Test", question="Example", route=route, entry=entry),
        )
        self.path = "/projects/" + p["id"]
        self.aid = p["tasks"][0]["id"]
        self.p = p

    def update(self, url, **kwargs):
        self.p = self.post(self.path + url, json=dict(rev=self.p["rev"], **kwargs))

    def calculate(self):
        self.p = self.post(
            "/analyses/" + self.aid + "/runs",
            json=dict(rev=self.p["rev"], pid=self.p["id"]),
        )
        return self.p["results"][self.aid]

    def example(self, route, entry):
        if route in "BCD" and not has_r():
            self.skipTest("Install the V10 R library")
        self.make(route, entry)
        rows = ROWS[route]
        if entry == "table":
            data = evidence.workbook(
                {"raw": [list(rows[0])] + [list(row.values()) for row in rows]}
            )
            preview = self.post(
                self.path + "/imports",
                data={"kind": "table", "aid": self.aid, "rev": 1},
                files={"file": ("records.xlsx", data)},
            )
            rows = preview["rows"]
        else:
            if entry == "question":
                self.update(
                    "/protocol/versions",
                    protocol={"inclusion": "clinical"},
                    queries={"pubmed": "sample"},
                )
                recs = [
                    dict(
                        title="Included trial report for project number " + str(i),
                        id=str(i),
                    )
                    for i in sorted(set(r["study_id"] for r in rows))
                ]
                with patch.dict(
                    jobs.SEARCH,
                    pubmed=lambda *a, **kw: {"hits": len(recs), "records": recs},
                ):
                    self.run_job({"until": 4, "search": True})
                self.update("/search/import", batches=[self.p["searches"][-1]["id"]])
            ids = {}
            for i, sid in enumerate(sorted(set(r["study_id"] for r in rows))):
                pdf = PdfWriter()
                pdf.add_blank_page(200 + i, 250)
                buf = io.BytesIO()
                pdf.write(buf)
                rid = "" if entry == "papers" else self.p["reports"][i]["id"]
                self.p = self.post(
                    self.path + "/imports",
                    data={"rev": self.p["rev"], "rid": rid},
                    files={"file": (f"{sid}.pdf", buf.getvalue())},
                )
                ids[sid] = self.p["reports"][i]["id"]
            self.assertEqual(self.p["counts"]["studies"], 0)
            self.update(
                "/screen",
                items=[
                    dict(id=rid, screen="include", full="include", studies=[sid])
                    for sid, rid in ids.items()
                ],
            )
            self.assertEqual(self.p["counts"]["studies"], len(ids))
            rows = [dict(r, report_id=ids[r["study_id"]]) for r in rows]
        self.update("/extractions", aid=self.aid, rows=rows)
        run = self.calculate()
        self.assertEqual(run["result"]["k"], len(set(r["study_id"] for r in rows)))
        self.update("/review/confirm", name="Tester", reason="Fixture")
        out = self.c.post(
            "/api/v10" + self.path + "/export",
            json={"rev": self.p["rev"], "formats": ["svg"]},
        )
        self.assertEqual(out.status_code, 200, out.content[:150])
        with zipfile.ZipFile(io.BytesIO(out.content)) as z:
            self.assertIsNone(z.testzip())
            self.assertIn("09_Reproducibility/replay.py", z.namelist())
            self.assertFalse(any(x.endswith(".pdf") for x in z.namelist()))
            self.assertTrue(any(x.endswith(".svg") for x in z.namelist()))
        self.update("/extractions", aid=self.aid, rows=rows[:-1])
        self.assertFalse(self.p["review"]["confirmed"])
        self.assertIsNone(self.p["results"][self.aid])
        self.assertEqual(
            self.c.post(
                "/api/v10" + self.path + "/export", json={"rev": self.p["rev"]}
            ).status_code,
            422,
        )

    def run_job(self, opts):
        job = self.post(
            self.path + "/autorun", json={"rev": self.p["rev"], "options": opts}
        )
        return self.await_job(job)

    def await_job(self, job):
        for i in range(600):
            status = jobs.get(job["id"])
            if status["status"] != "running":
                break
            time.sleep(0.03)
        self.assertIn(status["status"], ["review", "done"], status)
        self.p = self.c.get("/api/v10" + self.path).json()
        return status

    def test_wos_tagged_export_is_staged_before_import(self):
        self.make("A", "question")
        tagged = """FN Clarivate Web of Science
VR 1.0
PT J
AU Example, A
TI Primary trial report
   with a continued title
SO The Example Journal
PY 2024
DI 10.1234/example
UT WOS:123456
AB First sentence.
   Second sentence.
ER

EF
"""
        self.p = self.post(
            self.path + "/imports",
            data={"rev": self.p["rev"], "kind": "citation_export", "db": "wos"},
            files={"file": ("savedrecs.ciw", tagged.encode())},
        )
        self.assertFalse(self.p["reports"])
        batch = self.p["searches"][-1]
        self.assertEqual(batch["export_filename"], "savedrecs.ciw")
        self.assertEqual(batch["import_state"], "pending")
        self.assertIsNone(batch["hits"])
        self.update("/search/import", batches=[batch["id"]])
        report = self.p["reports"][0]
        self.assertEqual(report["title"], "Primary trial report with a continued title")
        self.assertEqual(report["abstract"], "First sentence. Second sentence.")
        self.assertEqual(report["records"][0]["db"], "wos")
        self.assertEqual(report["records"][0]["id"], "WOS:123456")

    def test_focus_and_strategy_cache(self):
        self.make("G", "question")
        q = '"cervical cancer" "systemic immune-inflammation index" SII'
        self.update("/protocol/versions", queries={"crossref": q})
        items = [
            {"title": [title]}
            for title in (
                "Cervical cancer study",
                "Cervical cancer with SII",
                "Cervical cancer with SIIB",
                "Systemic immune inflammation index in cervical cancer",
            )
        ]

        def search(focused):
            return self.await_job(
                self.post(
                    self.path + "/search",
                    json=dict(rev=self.p["rev"], sources=["crossref"], focused=focused),
                )
            )["search_steps"]["crossref"]

        with patch.object(
            jobs.connectors,
            "_req_json",
            return_value={"message": {"total-results": 4, "items": items}},
        ) as get:
            row = search(True)
            self.assertEqual(
                (row["hits"], row["scanned"], row["count"], row["status"]),
                (4, 4, 2, "complete"),
            )
            self.assertEqual(get.call_args.args[1]["query.bibliographic"], q)
            self.assertTrue(search(True)["reused"])
            self.assertEqual(search(False)["count"], 4)
            self.assertNotIn('"', get.call_args.args[1]["query.bibliographic"])
            self.assertEqual(get.call_count, 2)
            self.assertEqual(len(self.p["reports"]), 0)
            self.assertIsNone(jobs.connectors._crossref_focus("a OR b"))
            self.assertFalse(
                jobs.connectors._crossref_focus("cervical cancer SII")(
                    "cervical cancer"
                )
            )
            self.assertFalse(jobs.connectors._crossref_focus("a AND b AND c")("a b"))

    def test_independent_opinions(self):
        self.make("G", "papers")

        def run(step, **extra):
            return self.await_job(
                self.post(
                    self.path + "/workflow-jobs",
                    json=dict(
                        rev=self.p["rev"],
                        action="opinion",
                        instruction="check",
                        step=step,
                        aid=self.aid,
                        **extra,
                    ),
                )
            )["opinion"]

        self.update("/protocol/versions", queries={"scholar": "one two"})
        with (
            patch.object(jobs, "LLMClient") as client,
            patch.object(
                jobs,
                "ask",
                return_value={
                    "summary": "review",
                    "query": "new",
                    "page": 1,
                    "quote": "HR 0.8",
                },
            ) as ask,
        ):
            self.assertEqual(run(4, db="scholar")["findings"][0]["query"], "new")
            self.assertEqual(self.p["queries"]["scholar"], "one two")
            p = store.project(self.p["id"])
            evidence.register(
                p,
                [dict(title="First study report"), dict(title="Second study report")],
                "manual",
            )
            p["reports"][0].update(screen="include")
            p["tasks"][0]["rows"] = [
                dict(
                    study_id="study",
                    report_id="R00001",
                    estimate=0.8,
                    se=0.1,
                    quote="restricted",
                    source="restricted",
                )
            ]
            store.save(p, "fixture")
            self.p = store.detail(p)
            run(5, rid="R00001", other="R00002")
            self.assertEqual(len(ask.call_args.args[2]["reports"]), 2)
            run(6, rid="R00001")
            self.assertEqual(len(ask.call_args.args[2]["reports"]), 1)
            run(7, rid="R00001")
            self.assertFalse(ask.call_args.args[2]["pages"])
            run(8, row=0)
            self.assertNotIn("restricted", str(ask.call_args.args[2]))
            p["reports"][0].update(
                full="include",
                files=[evidence.save_file(p, b"<article>HR 0.8</article>", ".xml")],
            )
            store.save(p, "full")
            self.p = store.detail(p)
            for step in (7, 8):
                denied = self.c.post(
                    "/api/v10" + self.path + "/workflow-jobs",
                    json=dict(
                        action="opinion",
                        step=step,
                        rid="R00001",
                        aid=self.aid,
                        rev=p["rev"],
                    ),
                )
                self.assertEqual(denied.status_code, 422)
            self.assertEqual(ask.call_count, 5)
            client.return_value.base_url = jobs.config.load_config()["llm"][
                "base_url"
            ].rstrip("/")
            client.return_value.provider = jobs.identity()["provider"]
            client.return_value.model = jobs.identity()["model"]
            self.update("/authorization", allow=True, model=jobs.identity())
            rev = self.p["rev"]
            before = store.project(self.p["id"])
            with patch.object(
                evidence, "pages", return_value=["HR 0.8", "x" * 15000, ""]
            ):
                for step in (7, 8):
                    op = run(step, rid="R00001")
                    self.assertEqual(op["instruction"], "check")
                    self.assertTrue(op["findings"][0]["matched"])
                    self.assertFalse(op["findings"][-1]["matched"])
                    self.assertTrue(op["missing"])
                    self.assertTrue(ask.call_args.args[2]["pages"])
            self.assertEqual(ask.call_args.args[2]["saved"][0]["estimate"], 0.8)
            self.assertEqual(self.p["rev"], rev)
            self.assertEqual(before, store.project(self.p["id"]))

    def test_prepare_queries_then_search_preserves_edits_and_records_each_source(self):
        self.make("D", "question")
        generated = {db: {"query": "generated " + db} for db in jobs.SEARCH_SOURCES}

        def api_search(query, **kwargs):
            return {
                "hits": 1,
                "records": [{"title": "One shared article", "doi": "10.1000/xyz"}],
            }

        def browser_search(directory, db, query, **kwargs):
            if db == "cochrane":
                return {"status": "NEEDS_LOGIN_OR_CAPTCHA", "hits": None, "records": []}
            return {
                "status": "DONE",
                "hits": 0,
                "records": [],
                "used_query": "normalized",
            }

        search = self.path + "/search"
        with (
            patch.object(jobs, "LLMClient") as client,
            patch.dict(jobs.SEARCH, {db: api_search for db in jobs.SEARCH}),
            patch.object(
                jobs.browser_adapters,
                "run_browser_search_sync",
                side_effect=browser_search,
            ),
        ):
            generator = client.return_value.generate_10db_queries
            generator.return_value = {"queries": generated}
            self.await_job(
                self.post(
                    search,
                    json={
                        "rev": self.p["rev"],
                        "queries_only": True,
                        "queries": {"pubmed": "my query"},
                    },
                )
            )
            self.assertEqual(len(self.p["queries"]), len(jobs.SEARCH_SOURCES))
            self.assertEqual(self.p["queries"]["pubmed"], "my query")
            self.assertIn("没有干预", generator.call_args.kwargs["concept_guidance"])
            self.assertEqual(self.p["searches"], [])
            job = self.await_job(self.post(search, json={"rev": self.p["rev"]}))
            self.assertEqual(len(self.p["searches"]), len(jobs.SEARCH_SOURCES))
            self.assertEqual(len(job["search_steps"]), len(jobs.SEARCH_SOURCES))
            self.assertEqual(job["search_steps"]["cnki"]["hits"], 0)
            self.assertEqual(job["search_steps"]["cnki"]["status"], "complete")
            self.assertEqual(job["search_steps"]["cochrane"]["status"], "unavailable")
            self.assertTrue(
                any("正在检索 PubMed" in e["message"] for e in job["events"])
            )
            self.assertEqual(self.p["reports"], [])
            batches = {b["db"]: b for b in self.p["searches"]}
            self.assertEqual(
                batches["cochrane"]["source_status"], "NEEDS_LOGIN_OR_CAPTCHA"
            )
            self.assertEqual(batches["cnki"]["used_query"], "normalized")
            self.assertEqual(batches["pubmed"]["query"], "my query")
            self.update("/search/import", batches=[batches["pubmed"]["id"]])
            self.assertEqual(len(self.p["reports"]), 1)
            self.assertEqual(len(self.p["reports"][0]["records"]), 1)
            self.assertEqual(batches["openalex"]["import_state"], "pending")
            rev = self.p["rev"]
            self.update("/search/import", batches=[batches["pubmed"]["id"]])
            self.assertEqual(self.p["rev"], rev)
            self.await_job(self.post(search, json={"rev": self.p["rev"]}))
            self.assertEqual(len(self.p["searches"]), len(jobs.SEARCH_SOURCES) + 1)
            self.assertEqual(self.p["searches"][-1]["db"], "cochrane")
            generator.assert_called_once()

    def test_dedup_confirmation_and_repeatable_screen_rounds(self):
        self.make("A", "papers")
        p = store.project(self.p["id"])
        evidence.register(
            p,
            [
                dict(
                    title="Abdominal surgery outcomes in a clinical trial",
                    doi="10.1000/first",
                    year="2024",
                    authors="Feng",
                ),
                dict(
                    title="腹部手术临床试验的结局",
                    doi="10.1000/translation",
                    year="2024",
                    authors="Feng",
                ),
                dict(title="Other unrelated publication"),
            ],
            "manual",
        )
        store.save(p, "fixture")
        self.p = store.detail(p)

        def stage(action, **options):
            return self.await_job(
                self.post(
                    self.path + "/workflow-jobs",
                    json=dict(rev=self.p["rev"], action=action, **options),
                )
            )

        with patch.object(jobs, "LLMClient"), patch.object(jobs, "ask") as ask:
            ask.return_value = {
                "results": [
                    {
                        "id": 0,
                        "decision": "duplicate",
                        "confidence": "high",
                        "reason": "Translated title and matching author/year.",
                    }
                ]
            }
            stage("dedup")
            self.assertEqual(len(self.p["reports"]), 3)
            pair = next(iter(self.p["dedup_candidates"].values()))
            self.update(
                "/dedup/confirm", items=[dict(ids=pair["ids"], decision="duplicate")]
            )
            self.assertEqual(self.p["counts"]["duplicates"], 1)
            self.assertEqual(len(self.p["reports"]), 2)
            ask.return_value = {
                "results": [
                    {
                        "id": "R00001",
                        "decision": "include",
                        "reason": "Intervention matches.",
                    },
                    {"id": "R00003", "decision": "exclude", "reason": "Unrelated."},
                ]
            }
            first = stage("screen", scope="pending", instruction="Check intervention")[
                "id"
            ]
            self.assertEqual(self.p["counts"]["screened"], 0)
            self.update("/screen/adopt", round=first, mode="clear")
            self.assertEqual(self.p["counts"]["sought"], 1)
            ask.return_value = {
                "results": [
                    {"id": "R00001", "decision": "uncertain", "reason": "Age unclear."}
                ]
            }
            second = stage("screen", scope="included", instruction="Check age")["id"]
            self.assertEqual(ask.call_args.args[2]["instruction"], "Check age")
            self.assertEqual(self.p["screen_rounds"][second]["number"], 2)
            self.assertEqual(
                set(self.p["reports"][0]["screen_opinions"]), {first, second}
            )
            self.assertEqual(self.p["reports"][0]["screen"], "include")

    def test_search_and_scoped_retry_use_only_saved_queries(self):
        self.make("A", "question")
        search = self.path + "/search"
        attempts = []

        def fetch(query, **kw):
            attempts.append(query)
            if len(attempts) == 1:
                raise TimeoutError
            return {"hits": 0, "records": []}

        with (
            patch.object(jobs, "LLMClient") as llm,
            patch.dict(jobs.SEARCH, {"pubmed": fetch}),
        ):
            first = self.await_job(
                self.post(
                    search,
                    json={
                        "rev": self.p["rev"],
                        "queries": {"pubmed": "saved query"},
                        "generate": True,
                    },
                )
            )
            self.assertEqual(first["search_steps"]["pubmed"]["status"], "failed")
            self.assertEqual(first["search_steps"]["pubmed"]["detail"], "连接超时")
            self.assertIsNone(first["search_steps"]["pubmed"]["hits"])
            self.assertEqual(first["search_steps"]["openalex"]["status"], "no_query")
            retry = self.await_job(
                self.post(
                    search,
                    json={
                        "rev": self.p["rev"],
                        "sources": ["pubmed"],
                        "retry_incomplete": True,
                    },
                )
            )
            self.assertEqual(set(retry["search_steps"]), {"pubmed"})
            self.assertEqual(retry["search_steps"]["pubmed"]["status"], "complete")
            self.assertEqual(retry["search_steps"]["pubmed"]["hits"], 0)
            self.assertEqual(attempts, ["saved query", "saved query"])
            self.assertEqual(
                [j["id"] for j in self.p["jobs"][:2]], [retry["id"], first["id"]]
            )
            llm.assert_not_called()

    def test_browser_uses_project_cancel_signal_and_preserves_results(self):
        p = self.post("/projects", json=dict(title="Browser", route="A"))
        from threading import Event

        event = Event()
        with patch.object(jobs.browser_adapters, "run_browser_search_sync") as adapter:
            adapter.return_value = {
                "status": "DONE",
                "hits": 1,
                "records": [{"title": "Primary study"}],
                "used_query": "actual query",
            }
            result, _ = jobs.search_batch(
                p, "cochrane", "query", {"browser": True, "limit": 300}, event, {}
            )
            self.assertEqual(adapter.call_args.kwargs["max_records"], 200)
            self.assertIs(adapter.call_args.kwargs["cancel_event"], event)
            self.assertEqual(result["used_query"], "actual query")

    def test_multiple_outcomes(self):
        self.make()
        self.update("/extractions", aid=self.aid, rows=BINARY)
        self.calculate()
        self.update("/analyses", spec=dict(route="G", metric="HR", outcome="OS"))
        other = self.p["tasks"][1]["id"]
        self.update("/extractions", aid=other, rows=ROWS["G"])
        self.assertEqual(self.p["tasks"][0]["rows"], BINARY)
        self.assertIsNotNone(self.p["results"][self.aid])
        self.assertEqual(
            self.c.post(
                "/api/v10" + self.path + "/restore", json={"rev": 1, "version": 1}
            ).status_code,
            409,
        )
        self.update("/restore", version=2)
        self.assertEqual(len(self.p["tasks"]), 1)

    def test_fulltext_permissions_and_candidates(self):
        self.make("G", "papers")
        pdf = PdfWriter()
        pdf.add_blank_page(150, 200)
        buf = io.BytesIO()
        pdf.write(buf)
        self.p = self.post(
            self.path + "/imports",
            data={"rev": 1},
            files={"file": ("One.pdf", buf.getvalue())},
        )
        self.update(
            "/screen",
            items=[
                dict(id="R00001", screen="include", full="include", studies=["Trial"])
            ],
        )
        with (
            patch.object(
                jobs,
                "ask",
                return_value=dict(
                    rows=[
                        dict(
                            study_id="Trial",
                            estimate="0.80",
                            se=".1",
                            page=1,
                            quote="HR 0.80 SE 0.1",
                        )
                    ]
                ),
            ) as ask,
            patch.object(jobs, "LLMClient") as client,
            patch.object(evidence, "pages", return_value=["HR 0.80 SE 0.1", "second"]),
        ):
            client.return_value.base_url = jobs.config.load_config()["llm"][
                "base_url"
            ].rstrip("/")
            client.return_value.provider = jobs.identity()["provider"]
            client.return_value.model = jobs.identity()["model"]
            self.run_job(dict(ai=True, until=8))
            ask.assert_not_called()
            rejected = self.c.post(
                "/api/v10" + self.path + "/authorization",
                json={
                    "rev": self.p["rev"],
                    "allow": True,
                    "model": {"endpoint": "other"},
                },
            )
            self.assertEqual(rejected.status_code, 422)
            self.update("/authorization", allow=True, model=jobs.identity())
            self.await_job(
                self.post(
                    self.path + "/workflow-jobs",
                    json={
                        "rev": self.p["rev"],
                        "action": "extract",
                        "aid": self.aid,
                        "rid": "R00001",
                    },
                )
            )
            ask.assert_called_once()
            self.assertTrue(self.p["tasks"][0]["candidates"][0]["matched"])
            self.assertFalse(self.p["tasks"][0]["rows"])
            self.run_job(dict(ai=True, until=8))
            ask.assert_called_once()
            job = self.post(self.path + "/review/adopt", json={"rev": self.p["rev"]})
            for _ in range(100):
                if jobs.get(job["id"])["status"] != "running":
                    break
                time.sleep(0.03)
            self.assertEqual(jobs.get(job["id"])["status"], "review")
            saved = store.project(self.p["id"])
            self.assertEqual(saved["tasks"][0]["rows"][0]["estimate"], "0.80")
            self.assertEqual(saved["tasks"][0]["candidates"], [])

    def test_open_fulltext_single_report_reopens_unavailable_decision(self):
        self.make("A", "papers")
        p = store.project(self.p["id"])
        evidence.register(
            p,
            [
                {"title": "A clinical trial on abdominal surgery"},
                {"title": "A separate follow-up study"},
            ],
            "manual",
        )
        store.save(p, "fixture")
        self.p = store.detail(p)
        self.update(
            "/screen",
            items=[
                {
                    "id": "R00001",
                    "screen": "include",
                    "full": "unavailable",
                    "reason": "Missing",
                },
                {"id": "R00002", "screen": "include"},
            ],
        )

        def fetch(directory, rec):
            self.assertEqual(rec["record_key"], "R00001")
            self.assertEqual(rec["pmcid"], "PMC123456")
            pdf = PdfWriter()
            pdf.add_blank_page(120, 180)
            path = jobs.fulltext_v9.fulltext_dir(directory) / "fixture.pdf"
            with path.open("wb") as handle:
                pdf.write(handle)
            return {"status": "AVAILABLE", "file": path.name}

        with (
            patch.object(
                jobs.connectors,
                "search_europepmc",
                return_value={
                    "records": [
                        {
                            "title": "A clinical trial on abdominal surgery",
                            "pmcid": "PMC123456",
                        }
                    ],
                },
            ),
            patch.object(
                jobs.fulltext_v9, "fetch_oa_fulltext", side_effect=fetch
            ) as provider,
        ):
            job = self.await_job(
                self.post(
                    self.path + "/workflow-jobs",
                    json={
                        "rev": self.p["rev"],
                        "action": "oa",
                        "rid": "R00001",
                    },
                )
            )
            provider.assert_called_once()
            self.assertEqual(job["step"], 7)
            first, second = self.p["reports"]
            self.assertEqual(first["full"], "pending")
            self.assertEqual(len(first["files"]), 1)
            self.assertEqual(second["files"], [])

    def test_download_requires_review(self):
        self.make()
        self.update("/extractions", aid=self.aid, rows=BINARY)
        run = self.calculate()
        url = "/api/v10/runs/" + run["id"] + "/figures/forest?download=true"
        self.assertEqual(self.c.get(url).status_code, 422)
        self.update("/review/confirm", name="Fixture", reason="Checked")
        self.assertEqual(self.c.get(url).status_code, 200)
        self.calculate()
        self.assertEqual(self.c.get(url).status_code, 422)

    def test_sensitivity_registration_review_and_export(self):
        self.make()
        self.update("/extractions", aid=self.aid, rows=BINARY)
        endpoint = "/analyses/" + self.aid + "/sensitivity"
        plan = dict(
            name="Borderline eligibility",
            exclude=[" 1 "],
            reason="Prespecified criterion",
        )
        self.update(endpoint, scenarios=[dict(plan, registered="after_first_run")])
        r = self.calculate()["result"]
        self.assertEqual(r["k"], 3)
        self.assertEqual(r["scenarios"][0]["k"], 2)
        self.assertEqual(r["scenarios"][0]["registered"], "before_first_run")
        self.assertEqual(r["scenarios"][0]["excluded_studies"], ["1"])
        self.update("/review/confirm", name="Fixture", reason="Checked")
        response = self.c.post(
            "/api/v10" + self.path + "/export",
            json={"rev": self.p["rev"], "formats": ["svg"]},
        )
        self.assertEqual(response.status_code, 200, response.content[:200])
        with zipfile.ZipFile(io.BytesIO(response.content)) as z:
            sheet = load_workbook(io.BytesIO(z.read("08_Tables/Summary.xlsx")))
            values = list(sheet["Sensitivity"].values)
            row = dict(zip(*values))
            self.assertAlmostEqual(row["primary_estimate"], r["estimate"])
            self.assertEqual(row["scenario_k"], 2)
            self.assertEqual(row["registration"], "before_first_run")
            self.assertIn("07_Figures/svg/01_A_RR_scenarios.svg", z.namelist())
        self.update(
            endpoint,
            scenarios=[plan, dict(plan, name="Unmatched ID", exclude=["unknown"])],
        )
        self.assertIsNone(self.p["review"]["confirmed"])
        self.assertEqual(self.p["outcomes"][0]["status"], "pending")
        r = self.calculate()["result"]
        self.assertEqual(r["scenarios"][0]["registered"], "before_first_run")
        self.assertEqual(r["scenarios"][1]["registered"], "after_first_run")
        self.assertEqual(r["scenarios"][1]["status"], "unavailable")
        self.assertTrue(any("unknown" in note for note in self.p["review"]["notes"]))

    def test_migration_original_unchanged(self):
        path = self.ws / "old" / "v9"
        path.mkdir(parents=True)
        (path / "project.json").write_text('{"title":"legacy"}')
        (path / "extraction.json").write_text(
            '{"metric":"HR","studies":[{"study_id":"X","data":{"estimate":0.8}}]}'
        )
        files = {f: f.read_bytes() for f in path.iterdir()}
        self.assertEqual(evidence.legacy("old")["rows"], 1)
        p = evidence.legacy("old", True, "G")
        self.assertTrue(p["tasks"][0]["rows"][0]["legacy_scale"])
        self.assertEqual(files, {f: f.read_bytes() for f in path.iterdir()})

    def test_repeat_study_not_repeat_report(self):
        p = store.create(dict(title="trial", route="A"))
        evidence.register(
            p, [dict(doi="10.1/a"), dict(doi="10.1/a"), dict(doi="10.1/b")], "manual"
        )
        for r in p["reports"]:
            r.update(screen="include", full="include", files=["test"], studies=["A"])
        c = store.counts(p)
        self.assertEqual(
            (c["identified"], c["duplicates"], c["included_reports"], c["studies"]),
            (3, 1, 2, 1),
        )


from functools import lru_cache


@lru_cache
def has_r():
    return shutil.which("Rscript") and "missing" not in engine.setup().values()


for key in ROWS:
    for start in ("question", "papers", "table"):
        setattr(
            Workflow,
            f"test_{key}_{start}",
            lambda self, k=key, e=start: self.example(k, e),
        )


class ScientificGuard(unittest.TestCase):
    def test_floating_jats_table_supports_multiple_diagnostic_quotes(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "report.xml"
            source.write_text(
                "<article><body><p>Result reported in Table 2</p></body>"
                "<floats-group><table-wrap><label>Table 2</label><table><tr>"
                "<th>TP</th><th>FP</th><th>FN</th><th>TN</th></tr>"
                "<tr><td>37</td><td>3</td><td>16</td><td>142</td></tr>"
                "</table></table-wrap></floats-group></article>"
            )
            spans = dict(enumerate(evidence.pages(source), 1))
        table = next(i for i, span in spans.items() if "37 | 3 | 16 | 142" in span)
        row = {
            "study_id": "report", "tp": 37, "fp": 3, "fn": 16, "tn": 142,
            "evidence": [
                {"page": table, "quote": "TP | FP | FN | TN"},
                {"page": table, "quote": "37 | 3 | 16 | 142"},
            ],
        }
        fields = {"core": ["threshold", "tp", "fn", "fp", "tn"],
                  "cols": ["study_id", "threshold", "tp", "fn", "fp", "tn"]}
        self.assertIsNotNone(jobs.extraction_row(row, fields))
        _, _, matched, source_text = jobs.extraction_evidence(row, spans)
        self.assertTrue(matched)
        self.assertTrue(jobs.supported_numbers(jobs.extraction_row(row, fields), source_text))
        row["evidence"][1]["quote"] = "37 | 9 | 16 | 142"
        self.assertFalse(jobs.extraction_evidence(row, spans)[2])

    def test_quote_location_ignores_whitespace_only(self):
        self.assertTrue(
            jobs.quote_in_text(
                "TNK 21/40\nControl 20/40", "Table 2 TNK 21/40  Control\t20/40"
            )
        )
        self.assertFalse(jobs.quote_in_text("TNK 20/40", "TNK 21/40"))
        self.assertFalse(
            jobs.quote_in_text("TNK ... Control", "TNK 21/40; Control 20/40")
        )

    def test_extraction_rejects_nested_cells_and_missing_study(self):
        fields = {"core": ["events", "n"], "cols": ["study_id", "events", "n"]}
        self.assertIsNone(
            jobs.extraction_row(
                {"study_id": "study", "events": {"winter": 21}, "n": 100}, fields
            )
        )
        self.assertIsNone(jobs.extraction_row({"events": 21, "n": 100}, fields))
        self.assertEqual(
            jobs.extraction_row({"study_id": "study", "events": 0, "n": 100}, fields),
            {"study_id": "study", "events": "0", "n": "100"},
        )

    def test_published_proportion_stays_on_identity_scale(self):
        rows = [
            {"study_id": "a", "estimate": 0.2, "se": 0.1},
            {"study_id": "b", "estimate": 0.6, "se": 0.2},
        ]
        out = analyze({"route": "D", "metric": "PROP_IV", "model": "common"}, rows)
        self.assertAlmostEqual(out["estimate"], 0.28)
        self.assertAlmostEqual(out["lo"], 0.28 - 1.95996398454 / (125**0.5))

    def test_independent_cohorts_leave_out_whole_study(self):
        rows = [
            dict(
                study_id=study,
                cohort=cohort,
                estimate=1.4,
                se=0.1,
                source="Independent sample",
            )
            for study, cohort in [("A", "A1"), ("A", "A2"), ("B", "B"), ("C", "C")]
        ]
        with self.assertRaisesRegex(ValueError, "重复"):
            analyze(dict(route="E", metric="RR"), rows)
        out = analyze(
            dict(route="E", metric="RR", model="DL", independent_cohorts=True), rows
        )
        self.assertEqual((out["k"], out["effect_count"]), (3, 4))
        self.assertEqual([item["study"] for item in out["loo"]], ["A", "B", "C"])
        self.assertAlmostEqual(
            out["loo"][0]["lo"], 1.4 * math.exp(-1.95996398454 * 0.1 / 2**0.5)
        )

    def test_random_mh_risk_ratio_matches_published_dose_panel(self):
        if not has_r():
            self.skipTest("Install the V10 R library")
        rows = [
            dict(study_id=str(i), events_t=a, n_t=b, events_c=c, n_c=d)
            for i, (a, b, c, d) in enumerate(
                [
                    (2, 85, 1, 82),
                    (89, 974, 32, 1257),
                    (102, 1052, 4, 352),
                    (34, 609, 5, 309),
                ]
            )
        ]
        out = analyze(dict(route="F", metric="RR", model="MH_RR_DL"), rows)
        self.assertEqual(out["k"], 4)
        self.assertAlmostEqual(out["estimate"], 3.9568308214, places=5)
        self.assertEqual(
            tuple(round(out[key], 2) for key in ("lo", "hi")), (2.71, 5.77)
        )

    def test_sensitivity_keeps_primary_and_uses_whole_studies(self):
        if not has_r():
            self.skipTest("Install the V10 R library")
        for route, rows in ROWS.items():
            with self.subTest(route=route):
                excluded = rows[0]["study_id"]
                spec = {"route": route}
                primary = analyze(spec, rows)
                result = analyze(
                    dict(
                        spec,
                        sensitivity=[
                            dict(
                                name="Eligibility",
                                reason="Data coverage",
                                exclude=[excluded],
                            ),
                        ],
                    ),
                    rows,
                )
                scenario = result.pop("scenarios")[0]
                result["spec"].pop("sensitivity")
                self.assertEqual(primary, result)
                self.assertEqual(
                    scenario["remaining"], len({r["study_id"] for r in rows}) - 1
                )
                subset = [r for r in rows if r["study_id"] != excluded]
                expected = analyze(primary["spec"], subset)
                from metasearch.v10.statistics.analysis import estimates

                self.assertTrue(estimates(expected), scenario)
                self.assertEqual(scenario["estimates"], estimates(expected))

    def test_sensitivity_reports_reference_loss(self):
        if not has_r():
            self.skipTest("Install the V10 R library")
        spec = dict(
            route="B",
            reference="A",
            sensitivity=[
                dict(
                    name="Exclude A trials",
                    reason="Different setting",
                    exclude=["0", "1", "3"],
                ),
            ],
        )
        rows = ROWS["B"] + [dict(study_id="4", arm=a, n=100, events=10) for a in "BCD"]
        result = analyze(spec, rows)
        self.assertEqual(result["spec"]["reference"], "A")
        self.assertEqual(result["scenarios"][0]["status"], "unavailable")
        self.assertEqual(result["scenarios"][0]["estimates"], [])
        self.assertIn("参考干预", result["scenarios"][0]["detail"])

    def test_prediction_interval_is_labelled_separately(self):
        result = analyze({"route": "A"}, BINARY)
        forest = figures.render(result, "forest")
        self.assertIn(b"95% prediction interval", forest)
        self.assertNotIn(b"\\mathdefault", forest)
        self.assertNotIn(
            b"95% prediction interval", figures.render(result, "sensitivity")
        )

    def test_evidence_numbers(self):
        self.assertFalse(
            jobs.supported_numbers({"estimate": 0.8, "se": 0.1}, "HR 0.80")
        )
        self.assertTrue(
            jobs.supported_numbers(
                {"estimate": 0.8, "lo": 0.6, "hi": 0.99}, "HR 0.80 (0.60-0.99)"
            )
        )

    def test_legacy_scale_block(self):
        with self.assertRaisesRegex(ValueError, "历史 HR"):
            normalize({"route": "G"}, [dict(ROWS["G"][0], legacy_scale=True)])

    def test_low_rate_plot(self):
        raw = figures.render(
            analyze({"route": "D"}, [dict(study_id="s", events=1, n=5000)]), "forest"
        )
        self.assertIn(b"0.0002", raw)

    def test_network_labels(self):
        with self.assertRaisesRegex(ValueError, "大小写"):
            normalize(
                {"route": "B"},
                ROWS["B"]
                + [dict(study_id="s", arm=a, n=100, events=1) for a in ["a", "C"]],
            )

    def test_singular_dta(self):
        with patch.object(
            engine,
            "fit",
            side_effect=ValueError("Singular or non-convergent bivariate model"),
        ):
            r = analyze({"route": "C"}, ROWS["C"])
        self.assertEqual(figures.catalog(r), ["paired"])
        self.assertNotIn("summary", r)

    def test_hr(self):
        for scale, estimate in [("raw", 0.8), ("log", math.log(0.8))]:
            rows = [dict(r, scale=scale, estimate=estimate) for r in ROWS["G"]]
            self.assertAlmostEqual(analyze(dict(route="G"), rows)["estimate"], 0.8)
            v9 = run_pairwise_advanced(rows, metric="HR")
            self.assertAlmostEqual(v9["random_effect_REML"]["estimate"], 0.8)

    def test_no_false_consistency(self):
        result = run_network_meta([dict(study_id="s", arms=ROWS["B"][-3:])])
        self.assertEqual(len(result["edges"]), 3)
        self.assertIsNone(result["p_inconsistency"])

    def test_disconnected(self):
        with self.assertRaisesRegex(ValueError, "不连通"):
            normalize(
                dict(route="B"),
                ROWS["B"] + [dict(study_id="x", arm=t, n=10, events=2) for t in "DE"],
            )

    def test_fail_closed(self):
        for key, change in [
            ("A", dict(n_t=1)),
            ("C", dict(threshold="40")),
            ("E", dict(adjusted="none")),
            ("G", dict(lo=1, hi=2)),
            ("A", dict(events_t=0.1)),
            ("F", dict(events_t=None)),
            ("D", dict(n=0)),
        ]:
            with self.subTest(route=key), self.assertRaises(ValueError):
                normalize(
                    dict(route=key), [dict(ROWS[key][0], **change)] + ROWS[key][1:]
                )
        for rows in [
            [dict(r, cohort="X") for r in BINARY],
            [dict(r, timepoint=i) for i, r in enumerate(BINARY)],
        ]:
            with self.assertRaises(ValueError):
                normalize(dict(route="A"), rows)

    def test_no_fake_pool(self):
        self.assertNotIn("estimate", analyze({"route": "A"}, BINARY[:1]))
        self.assertEqual(
            figures.catalog(
                analyze({"route": "D"}, [dict(r, events=0) for r in ROWS["D"]])
            ),
            ["forest"],
        )

    def test_nonestimable(self):
        out = analyze(
            dict(route="F"), [dict(BINARY[0], events_t=0, events_c=0)] + BINARY[1:]
        )
        self.assertEqual(out["k"], 2)
        self.assertEqual(len(out["omitted"]), 1)
