import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from metasearch.v9 import config as v9_cfg
from metasearch.v9 import llm as v9_llm
from metasearch.v9 import onboarding as v9_onb
from metasearch.v9 import parsers_ext as v9_parsers
from metasearch.v9 import pipeline as v9_pipe
from metasearch.v9 import web as v9_web


class V9StudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.studio_dir = self.root / "dot_metasearch"
        self.ws = self.root / "workspace"
        self.ws.mkdir(parents=True)

        self._patches = [
            patch.object(v9_cfg, "STUDIO_DIR", self.studio_dir),
            patch.object(v9_cfg, "CONFIG_FILE", self.studio_dir / "studio_config.json"),
        ]
        for p in self._patches:
            p.start()
            self.addCleanup(p.stop)

        cfg = v9_cfg.load_config()
        cfg["workspace"] = str(self.ws)
        v9_cfg.save_config(cfg)

    def test_config_and_secret_masking(self):
        fixture_secret = "fixture-" + "secret-123456" * 2
        v9_cfg.set_secret("MINIMAX_API_KEY", fixture_secret)
        view = v9_cfg.public_config_view()
        self.assertTrue(view["minimax"]["api_key_configured"])
        self.assertNotIn("secret-123456", json.dumps(view))
        self.assertEqual(v9_cfg.get_secret("MINIMAX_API_KEY"), fixture_secret)

    def test_environment_diagnostic(self):
        env = v9_onb.check_environment()
        self.assertTrue(env["dependencies"]["requests"])
        self.assertTrue(env["dependencies"]["pyalex"])
        self.assertTrue(env["dependencies"]["bib_dedupe"])
        self.assertTrue(env["dependencies"]["search_query"])

        from metasearch.v9 import browser_adapters as v9_ba
        cfg = v9_cfg.load_config()
        cfg["institution"] = {
            "preset": "lzu_vpn",
            "entry": "https://vpn.lzu.edu.cn/",
            "db_urls": {"cochrane": "https://www-cochranelibrary-com-443.webvpna.lzu.edu.cn/"},
        }
        v9_cfg.save_config(cfg)
        self.assertEqual(v9_onb.to_webvpn_url("https://www.cochranelibrary.com/"), "https://www.cochranelibrary.com/")
        self.assertEqual(v9_onb.to_webvpn_url("https://www.epistemonikos.org/"), "https://www.epistemonikos.org/")
        self.assertIn("webvpna.lzu.edu.cn", v9_onb.to_webvpn_url("https://www.webofscience.com/"))
        self.assertEqual(v9_onb.resolve_db_url("cochrane"), "https://www.cochranelibrary.com/advanced-search/search-manager")
        self.assertEqual(v9_ba._simplify_for_single_bar("M=(胰十二指肠切除术) AND M=(机器人)"), "胰十二指肠切除术 机器人")
        self.assertEqual(
            v9_ba._normalize_cnki_query("TKA=(胰十二指肠切除术 OR Whipple手术) AND TKA=(机器人)"),
            "(TKA='胰十二指肠切除术' OR TKA='Whipple手术') AND (TKA='机器人')",
        )
        # Verify OpenAlex free basic pagination path (page=1..2) works without OPENALEX_API_KEY
        from metasearch.v9 import connectors as v9_conn
        with patch.object(v9_conn, "get_secret", return_value=""), patch("metasearch.v9.connectors._req_json") as mock_req:
            mock_req.side_effect = [
                {"meta": {"count": 2}, "results": [{"id": "https://openalex.org/W1", "title": "Paper 1", "publication_year": 2024}]},
            ]
            oa = v9_conn.search_openalex("robotic pancreaticoduodenectomy", max_records=50)
            self.assertEqual(oa["hits"], 2)
            self.assertEqual(len(oa["records"]), 1)
            self.assertIn("page", mock_req.call_args.kwargs["params"])
            self.assertIn("title_and_abstract.search:", mock_req.call_args.kwargs["params"]["filter"])
        with patch("metasearch.v9.connectors.test_db_api_keys", return_value=[{"key": "OPENALEX_API_KEY", "ok": True, "detail": "ok"}]):
            res_api = TestClient(v9_web.create_app()).post("/api/setup/test-db-apis")
            self.assertEqual(res_api.status_code, 200)
            self.assertTrue(res_api.json()["results"][0]["ok"])

    def test_parsers_all_formats(self):
        # 1. CNKI RefWorks .txt
        cnki_txt = self.root / "cnki.txt"
        cnki_txt.write_text(
            "RT Journal Article\nSR 1\nA1 张三\nA1 李四\nT1 达格列净治疗慢性肾脏病的临床研究\n"
            "JF 中华肾脏病杂志\nYR 2024\nVO 40\nIS 2\nOP 101-106\nAB 本研究纳入120例患者。\nDO 10.3760/cma.j.cn441217-20240101\n",
            encoding="utf-8",
        )
        r_cnki = v9_parsers.parse_any_citation_file(cnki_txt, db="cnki")
        self.assertEqual(len(r_cnki), 1)
        self.assertEqual(r_cnki[0]["year"], "2024")
        self.assertIn("张三", r_cnki[0]["authors"])

        # 2. BibTeX .bib
        bib = self.root / "refs.bib"
        bib.write_text(
            '@article{Heerspink2020,\n  title = {Dapagliflozin in Patients with Chronic Kidney Disease},\n'
            '  author = {Heerspink, Hiddo J L and Stefansson, Bergur V},\n  journal = {N Engl J Med},\n'
            '  year = {2020},\n  doi = {10.1056/NEJMoa2024816},\n  abstract = {Randomized controlled trial.}\n}\n',
            encoding="utf-8",
        )
        r_bib = v9_parsers.parse_any_citation_file(bib, db="wos")
        self.assertEqual(len(r_bib), 1)
        self.assertEqual(r_bib[0]["doi"], "10.1056/nejmoa2024816")

        # 3. SinoMed Chinese tagged .txt
        sino = self.root / "sinomed.txt"
        sino.write_text(
            "序号: 1\n题名: SGLT2抑制剂对非糖尿病肾病疗效的Meta分析\n作者: 王五; 赵六\n出处: 中国循证医学杂志\n年: 2025\n摘要: 纳入10项RCT。\n",
            encoding="gb18030",
        )
        r_sino = v9_parsers.parse_any_citation_file(sino, db="sinomed")
        self.assertEqual(len(r_sino), 1)
        self.assertEqual(r_sino[0]["year"], "2025")

        # 4. RIS
        ris = self.root / "cochrane.ris"
        ris.write_text(
            "TY  - JOUR\nTI  - Empagliflozin in Chronic Kidney Disease\nAU  - Herrington, W\nPY  - 2023\n"
            "JO  - NEJM\nDO  - 10.1056/NEJMoa2204233\nAB  - Trial abstract.\nER  - \n",
            encoding="utf-8",
        )
        r_ris = v9_parsers.parse_any_citation_file(ris, db="cochrane")
        self.assertEqual(len(r_ris), 1)
        self.assertEqual(r_ris[0]["year"], "2023")

    def test_minimax_llm_mocked(self):
        v9_cfg.set_secret("MINIMAX_API_KEY", "sk-mock")
        client = v9_llm.MiniMaxClient()
        fake_json = {
            "title": "SGLT2i in CKD",
            "framework": "PICOS",
            "population": "CKD patients",
            "intervention_or_exposure": "SGLT2 inhibitors",
            "comparator": "Placebo",
            "primary_outcomes": ["Renal progression"],
            "secondary_outcomes": [],
            "study_designs": ["RCT"],
            "inclusion_criteria": ["Adult CKD"],
            "exclusion_criteria": ["Animal studies"],
        }
        with patch("metasearch.v9.llm.requests.post") as mock_post:
            mock_post.return_value.status_code = 200
            mock_post.return_value.json.return_value = {
                "choices": [{"message": {"content": "<think>reasoning...</think>\n```json\n" + json.dumps(fake_json) + "\n```"}}]
            }
            picos = client.generate_picos("SGLT2i for CKD?")
            self.assertEqual(picos["title"], "SGLT2i in CKD")

    def test_resilient_json_and_multi_llm_providers(self):
        # Test unclosed <think> + trailing comma + truncated 10-DB output recovery
        truncated = (
            "<think>let me design queries...\n"
            '{"queries": {"pubmed": {"query": "CKD[tiab]", "notes": "ok",}, '
            '"cnki": {"query": "TKA=\'慢性肾病\'", "notes": "ok"}, '
            '"wanfang": {"query": "主题:(慢性肾病)", "notes": "ok"}, '
            '"wos": {"query": "TS=(CKD)", "notes": "cut off mid'
        )
        parsed = v9_llm._extract_json(truncated)
        self.assertIn("queries", parsed)
        self.assertEqual(parsed["queries"]["pubmed"]["query"], "CKD[tiab]")
        self.assertEqual(parsed["queries"]["cnki"]["query"], "TKA='慢性肾病'")

        # Test switching to DeepSeek provider
        v9_cfg.set_secret("DEEPSEEK_API_KEY", "sk-ds-test-9999")
        cfg = v9_cfg.load_config()
        cfg["llm"] = {"provider": "deepseek", "base_url": "https://api.deepseek.com/v1", "model": "deepseek-chat"}
        v9_cfg.save_config(cfg)
        ds_client = v9_llm.LLMClient()
        self.assertEqual(ds_client.provider, "deepseek")
        self.assertEqual(ds_client.api_key, "sk-ds-test-9999")
        self.assertEqual(ds_client.base_url, "https://api.deepseek.com/v1")

    def test_multitab_queue_and_institution_url_binding(self):
        cfg = v9_cfg.load_config()
        cfg["institution"]["db_urls"] = {"cnki": "https://webvpna.lzu.edu.cn/https/777264/kns.cnki.net/"}
        v9_cfg.save_config(cfg)
        self.assertEqual(v9_onb.resolve_db_url("cnki"), "https://webvpna.lzu.edu.cn/https/777264/kns.cnki.net/")
        self.assertEqual(v9_onb.resolve_db_url("cochrane"), "https://www.cochranelibrary.com/advanced-search/search-manager")
        self.assertIn("webvpna.lzu.edu.cn", v9_onb.resolve_db_url("wos"))
        # Direct preset keeps official non-proxied URL
        cfg["institution"]["preset"] = "direct"
        cfg["institution"]["db_urls"] = {}
        v9_cfg.save_config(cfg)
        self.assertEqual(v9_onb.resolve_db_url("cochrane"), "https://www.cochranelibrary.com/advanced-search/search-manager")
        cfg["institution"]["preset"] = "lzu_vpn"
        cfg["institution"]["db_urls"] = {"cnki": "https://webvpna.lzu.edu.cn/https/777264/kns.cnki.net/"}
        v9_cfg.save_config(cfg)

        # When browser session is already open, calling launch_persistent_login queues open_tab
        while not v9_onb._CMD_QUEUE.empty():
            v9_onb._CMD_QUEUE.get_nowait()
        with patch.dict(v9_onb._ACTIVE_SESSION, {"running": True}):
            res = v9_onb.launch_persistent_login(db="cnki")
            self.assertEqual(res["status"], "TAB_OPENED")
            cmd = v9_onb._CMD_QUEUE.get_nowait()
            self.assertEqual(cmd["action"], "open_tab")
            self.assertIn("webvpna.lzu.edu.cn", cmd["url"])

    def test_webvpn_rewriter_cookie_promotion_and_open_query_cleaner(self):
        from metasearch.v9 import connectors as v9_conn
        cfg = v9_cfg.load_config()
        cfg["institution"]["preset"] = "lzu_vpn"
        v9_cfg.save_config(cfg)
        self.assertEqual(
            v9_onb.to_webvpn_url("https://s.wanfangdata.com.cn/advanced-search/paper"),
            "https://s-wanfangdata-com-cn-443.webvpna.lzu.edu.cn/advanced-search/paper",
        )
        # PubMed should stay direct (never rewritten)
        self.assertEqual(
            v9_onb.to_webvpn_url("https://pubmed.ncbi.nlm.nih.gov/"),
            "https://pubmed.ncbi.nlm.nih.gov/",
        )

        # Verify session cookie promotion (-1 -> future expiry)
        class FakeCtx:
            def __init__(self):
                self.added = None
            def cookies(self):
                return [{"name": "wengine_vpn_ticket", "value": "abc", "domain": ".webvpna.lzu.edu.cn", "path": "/", "expires": -1}]
            def add_cookies(self, items):
                self.added = items
        prof = self.root / "prof_test"
        prof.mkdir()
        fc = FakeCtx()
        v9_onb._save_session_cookies(fc, prof)
        fc2 = FakeCtx()
        v9_onb._restore_session_cookies(fc2, prof)
        self.assertIsNotNone(fc2.added)
        self.assertGreater(fc2.added[0]["expires"], 1700000000)

        # Verify OpenAlex / Europe PMC query cleaning (including cross-DB tags, unbalanced parens/quotes & slash quoting)
        q_clean, f_d, t_d = v9_conn._clean_open_query(
            'TITLE-ABS-KEY((robot* OR "robot-assisted") AND (pancreaticoduodenectom* OR Whipple[tiab]) AND (from_publication_date:2000-01-01,to_publication_date:2026-12-31)'
        )
        self.assertNotIn("*", q_clean)
        self.assertNotIn("[tiab]", q_clean)
        self.assertNotIn("TITLE-ABS-KEY", q_clean)
        self.assertNotIn("from_publication_date", q_clean)
        self.assertEqual(q_clean.count("("), q_clean.count(")"))
        self.assertEqual(f_d, "2000-01-01")
        self.assertEqual(t_d, "2026-12-31")

        # Verify multi-word quoting & Europe PMC Title/Abstract strict scoping + slash quoting
        self.assertEqual(
            v9_conn._quote_multiword_phrases("(robotic surgery OR robot-assisted) AND (distal pancreatectomy)"),
            '("robotic surgery" OR "robot-assisted") AND ("distal pancreatectomy")',
        )
        epmc_q = v9_conn._to_europepmc_tiab('(BCG OR "Bacillus Calmette-Guerin") AND (tuberculosis OR IIb/IIIa)')
        self.assertIn("(TITLE:BCG OR ABSTRACT:BCG)", epmc_q)
        self.assertIn('(TITLE:"Bacillus Calmette-Guerin" OR ABSTRACT:"Bacillus Calmette-Guerin")', epmc_q)
        self.assertIn('(TITLE:"IIb/IIIa" OR ABSTRACT:"IIb/IIIa")', epmc_q)
        self.assertIn("(TITLE:tuberculosis OR ABSTRACT:tuberculosis)", epmc_q)
        # Already scoped queries are preserved verbatim
        self.assertEqual(v9_conn._to_europepmc_tiab("TITLE:BCG AND ABSTRACT:tuberculosis"), "TITLE:BCG AND ABSTRACT:tuberculosis")

        # Verify Wanfang/VIP outer-group unwrapping & lint_queries unbalanced-quote / CNKI auto-fix checks
        self.assertEqual(
            v9_llm._split_outer_and_groups("主题:", "主题:((卡介苗 OR BCG) AND (结核病 OR 结核))"),
            "主题:(卡介苗 OR BCG) AND 主题:(结核病 OR 结核)",
        )
        self.assertEqual(
            v9_llm._split_outer_and_groups("主题:", "主题:(卡介苗 OR BCG) AND 主题:(结核病 OR 结核)"),
            "主题:(卡介苗 OR BCG) AND 主题:(结核病 OR 结核)",
        )
        linted = v9_llm.lint_queries({
            "wos": {"query": 'TS=((BCG) AND (vaccin"))'},
            "wanfang": {"query": "主题:((卡介苗 OR BCG) AND (结核病 OR 结核))"},
            "vip": {"query": "M=((卡介苗 OR BCG) AND (结核病 OR 结核))"},
            "cnki": {"query": "TKA=(卡介苗 OR BCG) AND TKA=(结核病)"},
            "openalex": {"query": "BCG tuberculosis"},
        })
        self.assertIn("双引号未闭合", linted["wos"]["syntax_check"])
        self.assertEqual(linted["wanfang"]["query"], "主题:(卡介苗 OR BCG) AND 主题:(结核病 OR 结核)")
        self.assertEqual(linted["vip"]["query"], "M=(卡介苗 OR BCG) AND M=(结核病 OR 结核)")
        self.assertEqual(linted["cnki"]["query"], "(TKA='卡介苗' OR TKA='BCG') AND (TKA='结核病')")
        self.assertIn("缺少 AND 逻辑交集", linted["openalex"]["syntax_check"])

    def test_europe_pmc_preserves_native_scope_and_date_range(self):
        from medaevora_evidence.v9 import connectors

        query = 'TITLE:"cervical cancer" AND FIRST_PDATE:[1900-01-01 TO 2024-12-06]'
        with patch.object(connectors, "_req_json", return_value={"hitCount": 0}) as call:
            connectors.search_europepmc(query, auto_relax=False)
        self.assertEqual(call.call_args.args[1]["query"], query)

    def test_full_web_and_pipeline_workflow(self):
        app = v9_web.create_app()
        client = TestClient(app)

        # 1. Setup status (10 core + 7 extended EBM/open-source DBs = 17) & UI Steps 7-10 + LLM Model Selector
        r = client.get("/api/setup/status")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()["databases"]), 17)

        self.assertEqual(client.get("/", follow_redirects=False).headers["location"], "/studio")
        html_page = client.get("/settings")
        self.assertEqual(html_page.status_code, 200)
        for expected_id in (
            "tab-fulltext",
            "tab-extraction",
            "tab-meta",
            "tab-nma",
            "cfg-llm-model-select",
            "btn-fetch-llm-models",
            "top-process-line",
            "top-process-nodes",
            "batch-upload-report",
            "meta-read-aid",
            "nma-read-aid",
            "3. 多库检索式工坊",
            "4. 多库检索与文献获取",
        ):
            self.assertIn(expected_id, html_page.text)
        self.assertNotIn('id="tab-stats"', html_page.text)

        # Fallback preset models when no key is entered/saved
        m_no_key = client.post("/api/setup/llm-models", json={"provider": "deepseek"})
        self.assertEqual(m_no_key.status_code, 200)
        self.assertEqual(m_no_key.json()["source"], "preset_no_key")
        self.assertIn("deepseek-chat", m_no_key.json()["models"])
        self.assertEqual(client.post("/api/setup/llm-models", json={"provider": "openai", "base_url": "ftp://bad-scheme"}).status_code, 400)

        # Live OpenAI-compatible /models discovery merged with curated presets
        with patch("metasearch.v9.llm.requests.get") as mock_get:
            mock_get.return_value.status_code = 200
            mock_get.return_value.json.return_value = {"data": [{"id": "deepseek-chat"}, {"id": "deepseek-v3.2-preview"}]}
            m_live = client.post(
                "/api/setup/llm-models",
                json={"provider": "deepseek", "base_url": "https://api.deepseek.com/v1", "api_key": "sk-mock-live"},
            )
            self.assertEqual(m_live.status_code, 200)
            mdata = m_live.json()
            self.assertEqual(mdata["source"], "live")
            self.assertIn("deepseek-v3.2-preview", mdata["live_models"])
            self.assertIn("deepseek-reasoner", mdata["models"])

        # 2. Create project
        r = client.post("/api/projects", json={"id": "ckd_meta", "title": "SGLT2i CKD Meta"})
        self.assertEqual(r.status_code, 200)

        # 3. Import citations across multiple DBs (including duplicate across PubMed & CNKI/WoS)
        ris_pubmed = (
            "TY  - JOUR\nTI  - Dapagliflozin in CKD\nAU  - Heerspink H\nPY  - 2020\n"
            "DO  - 10.1056/NEJMoa2024816\nAB  - RCT of 4304 CKD patients.\nER  - \n"
            "TY  - JOUR\nTI  - Empagliflozin in CKD\nAU  - Herrington W\nPY  - 2023\n"
            "DO  - 10.1056/NEJMoa2204233\nAB  - RCT of 6609 CKD patients.\nER  - \n"
        ).encode("utf-8")
        ris_wos = (
            "TY  - JOUR\nTI  - Dapagliflozin in CKD\nAU  - Heerspink H\nPY  - 2020\n"
            "DO  - 10.1056/NEJMoa2024816\nER  - \n"
            "TY  - JOUR\nTI  - Canagliflozin and Renal Outcomes\nAU  - Perkovic V\nPY  - 2019\n"
            "DO  - 10.1056/NEJMoa1811744\nAB  - CREDENCE trial.\nER  - \n"
        ).encode("utf-8")

        self.assertEqual(client.post("/api/projects/ckd_meta/import/pubmed", files={"file": ("pm.ris", ris_pubmed)}).status_code, 200)
        self.assertEqual(client.post("/api/projects/ckd_meta/import/wos", files={"file": ("wos.ris", ris_wos)}).status_code, 200)

        # 4. Deduplicate (4 raw -> 3 unique)
        dr = client.post("/api/projects/ckd_meta/dedup")
        self.assertEqual(dr.status_code, 200)
        ddata = dr.json()
        self.assertEqual(ddata["raw_total"], 4)
        self.assertEqual(ddata["unique_count"], 3)
        self.assertEqual(ddata["duplicates_removed"], 1)

        # 5. Human screen & PRISMA SVG
        proj = client.get("/api/projects/ckd_meta").json()
        recs = proj["unique_records"]
        decs = [
            {"record_key": recs[0]["record_key"], "decision": "include", "reason": "RCT"},
            {"record_key": recs[1]["record_key"], "decision": "include", "reason": "RCT"},
            {"record_key": recs[2]["record_key"], "decision": "exclude", "reason": "Secondary"},
        ]
        sr = client.post("/api/projects/ckd_meta/screen", json={"decisions": decs})
        self.assertEqual(sr.status_code, 200)
        self.assertEqual(sr.json()["prisma"]["reports_sought"], 2)

        psvg = client.get("/api/projects/ckd_meta/prisma-svg")
        self.assertEqual(psvg.status_code, 200)
        self.assertIn("<svg", psvg.text)

        # 6. Extraction & Meta-analysis
        studies = [
            {"study_id": "DAPA-CKD 2020", "record_key": recs[0]["record_key"], "data": {"events_t": 197, "n_t": 2152, "events_c": 312, "n_c": 2152}},
            {"study_id": "EMPA-KIDNEY 2023", "record_key": recs[1]["record_key"], "data": {"events_t": 432, "n_t": 3304, "events_c": 558, "n_c": 3305}},
        ]
        er = client.post("/api/projects/ckd_meta/extraction", json={"studies": studies, "metric": "OR", "outcome": "Kidney failure"})
        self.assertEqual(er.status_code, 200)

        ar = client.post("/api/projects/ckd_meta/analyze", json={"metric": "OR"})
        self.assertEqual(ar.status_code, 200)
        adata = ar.json()
        self.assertEqual(adata["k"], 2)
        self.assertLess(adata["random_effect_REML"]["estimate"], 1.0)
        self.assertIn("<svg", adata["forest_svg"])
        self.assertIn("<svg", adata["funnel_svg"])

        # 7. Export report & RIS/BibTeX
        rep = client.get("/api/projects/ckd_meta/report")
        self.assertEqual(rep.status_code, 200)
        self.assertIn("DAPA-CKD", rep.text)
        bib_exp = client.get("/api/projects/ckd_meta/export-citations?fmt=bib")
        self.assertEqual(bib_exp.status_code, 200)
        self.assertIn("@article", bib_exp.text)

        # 8. Rename, delete, cancel, OpenAlex field sanitization, query lint & Colditz 1994 benchmark
        self.assertEqual(client.patch("/api/projects/ckd_meta", json={"title": "Renamed CKD Meta"}).status_code, 200)
        self.assertEqual(client.post("/api/projects", json={"id": "tmp_del", "title": "Temp"}).status_code, 200)
        self.assertEqual(client.delete("/api/projects/tmp_del").status_code, 200)
        self.assertEqual(client.get("/api/projects/tmp_del").status_code, 404)
        self.assertEqual(client.post("/api/jobs/cancel-all?project_id=ckd_meta").status_code, 200)
        self.assertNotIn("btn-run-benchmark", html_page.text)
        self.assertNotIn("benchmark-compare-box", html_page.text)
        self.assertEqual(client.post("/api/benchmark/colditz1994").status_code, 404)

        from metasearch.v9 import connectors as v9_conn
        self.assertEqual(v9_conn._clean_field_text("Alice\x00\x07\ufffd Bob\nCo."), "Alice Bob Co.")
        from metasearch.v9 import browser_adapters as v9_ba
        rec_a = v9_ba._make_rec("cnki", "Sepsis\x00\ufffd Trial", "Zhang\x07 San", "CMA", "2025", idx=1)
        rec_b = v9_ba._make_rec("cnki", "Sepsis Trial", "Zhang San", "CMA", "2025", idx=9)
        self.assertEqual(rec_a["title"], "Sepsis Trial")
        self.assertEqual(rec_a["id"], rec_b["id"])
        linted = v9_llm.lint_queries({
            "cnki": {"query": "TKA=(胰腺 OR 肝) AND TKA=(手术)"},
            "openalex": {"query": "robotic* AND [Mesh]"},
        })
        self.assertIn("TKA='胰腺'", linted["cnki"]["query"])
        self.assertIn("⚠", linted["openalex"]["syntax_check"])

        # 9. Remote access token auth & URL/DB validation hardening
        self.assertEqual(client.post("/api/setup/browser-login", json={"url": "file:///etc/passwd"}).status_code, 400)
        self.assertEqual(client.post("/api/projects/ckd_meta/import/evil_db", files={"file": ("x.ris", ris_wos)}).status_code, 400)

        # 10. PubMed incomplete XML resilience, single-bar P+I simplifier & fulltext-preview/extraction upsert
        from metasearch.parsers import pubmed_xml
        from metasearch.v9 import browser_adapters as v9_ba
        bad_pubmed_xml = (
            b'<PubmedArticleSet>'
            b'<PubmedArticle><MedlineCitation><PMID>111</PMID><Article><ArticleTitle></ArticleTitle></Article></MedlineCitation></PubmedArticle>'
            b'<PubmedArticle><MedlineCitation><PMID>222</PMID><Article><ArticleTitle>Valid Sepsis RCT</ArticleTitle><Journal><Title>JAMA</Title><JournalIssue><PubDate><Year>2025</Year></PubDate></JournalIssue></Journal></Article></MedlineCitation></PubmedArticle>'
            b'</PubmedArticleSet>'
        )
        self.assertRaises(ValueError, pubmed_xml, bad_pubmed_xml)
        good_only = pubmed_xml(bad_pubmed_xml, tolerate_incomplete=True)
        self.assertEqual(len(good_only), 1)
        self.assertEqual(good_only[0]["pmid"], "222")

        # Mocked connector resilience: non-JSON HTTP 200 retry + PubMed XML glitch retry + ClinicalTrials sanitization
        from metasearch.v9 import connectors as v9_conn_r
        call_seq = {"n": 0}
        class FakeResp:
            def __init__(self, status_code, json_data=None, json_err=False, content=b""):
                self.status_code = status_code
                self._json = json_data
                self._err = json_err
                self.content = content
                self.headers = {}
                self.text = ""
            def json(self):
                if self._err:
                    raise ValueError("bad json")
                return self._json

        with patch("metasearch.v9.connectors.requests.get") as mget, patch("metasearch.v9.connectors.requests.post") as mpost:
            def _efetch_side(*a, **kw):
                call_seq["n"] += 1
                if call_seq["n"] == 1:
                    return FakeResp(200, content=b"<html>Busy</html>")
                return FakeResp(200, content=bad_pubmed_xml)
            mget.side_effect = [
                FakeResp(200, json_err=True),
                FakeResp(200, json_data={"esearchresult": {"count": "1"}}),
                FakeResp(200, json_data={"esearchresult": {"count": "1", "webenv": "W1", "querykey": "1"}}),
                FakeResp(200, json_data={
                    "totalCount": 1,
                    "studies": [{"protocolSection": {"identificationModule": {"nctId": "NCT01", "briefTitle": "Sepsis\x00 Trial"}, "statusModule": {"startDateStruct": {"date": "2025-01"}}, "descriptionModule": {"briefSummary": "Control\ufffd summary"}}}]
                }),
            ]
            mpost.side_effect = _efetch_side
            pm_r = v9_conn_r.search_pubmed("sepsis[tiab]", max_records=5)
            self.assertEqual(len(pm_r["records"]), 1)
            ct_r = v9_conn_r.search_clinicaltrials("sepsis")
            self.assertEqual(ct_r["records"][0]["title"], "Sepsis Trial")
        self.assertEqual(
            v9_ba._simplify_for_single_bar("(脓毒症 OR 脓毒性休克) AND (血管低反应性 OR 血管扩张) AND (去甲肾上腺素 OR 血管加压素) AND (随机对照试验)"),
            "脓毒症 血管加压素",
        )
        self.assertEqual(
            v9_ba._simplify_for_single_bar("(脓毒症 OR 脓毒性休克) AND (血管低反应性 OR 血管扩张) AND (去甲肾上腺素 OR 血管加压素) AND (随机对照试验)", keep_design=True),
            "脓毒症 血管加压素 随机对照",
        )
        # Re-dedup migration: adding a DOI-bearing duplicate changes representative key (ty: -> doi:) without losing screening/extraction
        # Search retrieval strengthening: query relaxation + PMCID extraction + relax_only endpoint + dedup pmcid merge
        cands_rel = v9_conn._relax_query_candidates('("Acne"[Mesh] OR acne[tiab]) AND (probiotic*[tiab]) AND (random*[tiab] OR "Randomized Controlled Trial"[pt]) AND (2020:2025[dp])')
        self.assertGreaterEqual(len(cands_rel), 1)
        self.assertNotIn("Randomized Controlled Trial", cands_rel[-1][0])
        self.assertNotIn("2020:2025", cands_rel[-1][0])
        pmc_xml = (
            b'<PubmedArticleSet>'
            b'<PubmedArticle><MedlineCitation><PMID>33921829</PMID><Article><ArticleTitle>Acne Probiotic Trial</ArticleTitle>'
            b'<Journal><Title>Nutrients</Title><JournalIssue><PubDate><Year>2021</Year></PubDate></JournalIssue></Journal>'
            b'</Article></MedlineCitation><PubmedData><ArticleIdList><ArticleId IdType="pmc">PMC8073324</ArticleId></ArticleIdList></PubmedData></PubmedArticle>'
            b'</PubmedArticleSet>'
        )
        with patch("metasearch.v9.connectors.requests.get") as mget, patch("metasearch.v9.connectors.requests.post") as mpost:
            mget.side_effect = [
                FakeResp(200, json_data={"esearchresult": {"count": "0"}}),
                FakeResp(200, json_data={"esearchresult": {"count": "1"}}),
                FakeResp(200, json_data={"esearchresult": {"count": "1", "webenv": "W2", "querykey": "1"}}),
            ]
            mpost.side_effect = [FakeResp(200, content=pmc_xml)]
            rel_res = v9_conn.search_pubmed('(acne[tiab]) AND (probiotic*[tiab]) AND ("Randomized Controlled Trial"[pt])', max_records=5)
            self.assertTrue(rel_res["broadened"])
            self.assertEqual(rel_res["original_hits"], 0)
            self.assertEqual(rel_res["hits"], 1)
            self.assertEqual(rel_res["records"][0]["pmcid"], "PMC8073324")

        self.assertEqual(client.post("/api/projects", json={"id": "relax_test", "title": "Relax Test"}).status_code, 200)
        with patch("metasearch.v9.connectors.requests.get") as mget, patch("metasearch.v9.connectors.requests.post") as mpost:
            mget.side_effect = [
                FakeResp(200, json_data={"esearchresult": {"count": "10"}}),
                FakeResp(200, json_data={"esearchresult": {"count": "10", "webenv": "W3", "querykey": "1"}}),
            ]
            mpost.side_effect = [FakeResp(200, content=pmc_xml)]
            ro_r = client.post("/api/projects/relax_test/search/pubmed", json={"query": '(acne[tiab]) AND (probiotic*[tiab]) AND (random*[tiab])', "channel": "api", "max_records": 5, "relax_only": True})
            self.assertEqual(ro_r.status_code, 200)
            self.assertTrue(ro_r.json()["broadened"])
        self.assertEqual(client.delete("/api/projects/relax_test").status_code, 200)

        pilot_no_doi = (
            "TY  - JOUR\nTI  - Sepsis Vasopressor Pilot\nAU  - Smith J\nPY  - 2024\n"
            "AB  - Pilot randomized trial.\nER  - \n"
        ).encode("utf-8")
        pilot_with_doi = (
            "TY  - JOUR\nTI  - Sepsis Vasopressor Pilot\nAU  - Smith J\nPY  - 2024\n"
            "DO  - 10.1000/sepsis.pilot.2024\nAB  - Pilot randomized trial with DOI.\nER  - \n"
        ).encode("utf-8")
        self.assertEqual(client.post("/api/projects/ckd_meta/import/cochrane", files={"file": ("p1.ris", pilot_no_doi)}, data={"append": "true"}).status_code, 200)
        self.assertEqual(client.post("/api/projects/ckd_meta/dedup").status_code, 200)
        pilot_rec = next(x for x in client.get("/api/projects/ckd_meta").json()["unique_records"] if "Sepsis Vasopressor Pilot" in x["title"])
        old_key = pilot_rec["record_key"]
        self.assertTrue(old_key)
        self.assertEqual(client.post("/api/projects/ckd_meta/screen", json={"decisions": [{"record_key": old_key, "decision": "include", "reason": "Pilot RCT"}]}).status_code, 200)
        v9_pipe.upsert_extraction_study("ckd_meta", {"study_id": "Pilot 2024", "record_key": old_key, "data": {"events_t": 10, "n_t": 50, "events_c": 18, "n_c": 50}}, "OR", "Mortality")
        self.assertEqual(client.post("/api/projects/ckd_meta/import/pubmed", files={"file": ("p2.ris", pilot_with_doi)}, data={"append": "true"}).status_code, 200)
        self.assertEqual(client.post("/api/projects/ckd_meta/dedup").status_code, 200)
        migrated_proj = client.get("/api/projects/ckd_meta").json()
        new_key = next(x["record_key"] for x in migrated_proj["unique_records"] if "Sepsis Vasopressor Pilot" in x["title"])
        self.assertNotEqual(new_key, old_key)
        self.assertNotIn(old_key, migrated_proj["screening"]["decisions"])
        self.assertEqual(migrated_proj["screening"]["decisions"][new_key]["decision"], "include")
        self.assertTrue(any(s.get("record_key") == new_key for s in migrated_proj["extraction"]["studies"]))
        pv = client.get(f"/api/projects/ckd_meta/fulltext/preview?record_key={recs[0]['record_key']}")
        self.assertEqual(pv.status_code, 200)
        self.assertFalse(pv.json()["has_fulltext"])
        v9_pipe.upsert_extraction_study("ckd_meta", {"study_id": "DAPA-CKD 2020", "record_key": recs[0]["record_key"], "data": {"events_t": 197, "n_t": 2152, "events_c": 312, "n_c": 2152}}, "OR", "Kidney failure")
        v9_pipe.upsert_extraction_study("ckd_meta", {"study_id": "DAPA-CKD 2020 v2", "record_key": recs[0]["record_key"], "data": {"events_t": 198, "n_t": 2152, "events_c": 312, "n_c": 2152}}, "OR", "Kidney failure")
        ext_studies = client.get("/api/projects/ckd_meta").json()["extraction"]["studies"]
        self.assertEqual(sum(1 for s in ext_studies if s.get("record_key") == recs[0]["record_key"]), 1)
        self.assertEqual(next(s["study_id"] for s in ext_studies if s.get("record_key") == recs[0]["record_key"]), "DAPA-CKD 2020 v2")

        # 11. Phase 1+2+3: Batch PDF upload -> Wan 2014 converter -> Subgroup/Meta-Reg/Bias/RoB2 -> Frequentist NMA -> Matplotlib SVG/PDF/PNG/TIFF
        def _make_text_pdf(line_txt: str) -> bytes:
            esc = line_txt.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            stream = f"BT /F1 12 Tf 50 750 Td ({esc}) Tj ET\n".encode("latin-1", errors="replace")
            objs = [
                b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
                b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
                b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
                f"4 0 obj << /Length {len(stream)} >> stream\n".encode() + stream + b"endstream\nendobj\n",
                b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
            ]
            out = bytearray(b"%PDF-1.4\n")
            offs = [0]
            for ob in objs:
                offs.append(len(out))
                out.extend(ob)
            xref_pos = len(out)
            out.extend(f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode())
            for off in offs[1:]:
                out.extend(f"{off:010d} 00000 n \n".encode())
            out.extend(f"trailer << /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode())
            return bytes(out)

        self.assertEqual(client.post("/api/projects", json={"id": "nma_studio", "title": "Vasopressor NMA Study"}).status_code, 200)
        up_pdf = client.post(
            "/api/projects/nma_studio/fulltext/batch-upload",
            files=[
                ("files", ("trial1.pdf", _make_text_pdf("Vasopressin vs Norepinephrine in Septic Shock Trial 2023 doi:10.1000/vaso.2023 Results: n=120 events 20 vs 35."))),
                ("files", ("trial2.pdf", _make_text_pdf("Terlipressin vs Placebo in Vasoplegia 2024 doi:10.1000/terli.2024 Methods randomized double blind."))),
            ],
        )
        self.assertEqual(up_pdf.status_code, 200)
        self.assertEqual(up_pdf.json()["uploaded_count"], 2)
        self.assertEqual(up_pdf.json()["new_count"], 2)
        nma_proj = client.get("/api/projects/nma_studio").json()
        self.assertEqual(len(nma_proj["unique_records"]), 2)
        self.assertEqual(sum(1 for v in nma_proj["screening"]["decisions"].values() if v["decision"] == "uncertain"), 2)

        # Duplicate identical PDF upload skips cleanly without creating duplicate rows
        dup_up = client.post(
            "/api/projects/nma_studio/fulltext/batch-upload",
            files=[("files", ("trial1_copy.pdf", _make_text_pdf("Vasopressin vs Norepinephrine in Septic Shock Trial 2023 doi:10.1000/vaso.2023 Results: n=120 events 20 vs 35.")))],
        )
        self.assertEqual(dup_up.status_code, 200)
        self.assertEqual(dup_up.json()["skipped_duplicate_count"], 1)
        self.assertEqual(dup_up.json()["new_count"], 0)
        self.assertEqual(len(client.get("/api/projects/nma_studio").json()["unique_records"]), 2)

        # Uploading a PDF whose DOI matches an existing ckd_meta included paper binds directly instead of creating a new row
        before_ckd_count = len(client.get("/api/projects/ckd_meta").json()["unique_records"])
        match_up = client.post(
            "/api/projects/ckd_meta/fulltext/batch-upload",
            files=[("files", ("dapa_local.pdf", _make_text_pdf("Dapagliflozin in Patients with Chronic Kidney Disease DOI: 10.1056/NEJMoa2024816 Full text table 1.")))],
        )
        self.assertEqual(match_up.status_code, 200)
        mdata = match_up.json()
        self.assertEqual(mdata["matched_count"], 1)
        self.assertEqual(mdata["new_count"], 0)
        self.assertIn("DOI", mdata["matched_existing"][0]["match_by"])
        ckd_after = client.get("/api/projects/ckd_meta").json()
        self.assertEqual(len(ckd_after["unique_records"]), before_ckd_count)
        self.assertIn(recs[0]["record_key"], ckd_after["screening"]["fulltext_status"])

        wan_r = client.post("/api/projects/nma_studio/tools/median-to-mean", json={"n": 60, "median": 12.5, "q1": 9.0, "q3": 16.0})
        self.assertEqual(wan_r.status_code, 200)
        self.assertAlmostEqual(wan_r.json()["mean"], 12.5, places=2)
        self.assertGreater(wan_r.json()["sd"], 4.5)

        adv_studies = [
            {
                "study_id": "Alpha 2019", "year": 2019, "treatment_arm": "DrugA", "control_arm": "Placebo", "subgroup": "ICU", "covariate_value": 62.0,
                "data": {"events_t": 12, "n_t": 100, "events_c": 28, "n_c": 100},
                "rob2": {"D1_randomization": "Low", "D2_deviations": "Low", "D3_missing": "Low", "D4_measurement": "Low", "D5_selection": "Low", "overall": "Low"},
            },
            {
                "study_id": "Beta 2021", "year": 2021, "treatment_arm": "DrugB", "control_arm": "Placebo", "subgroup": "ICU", "covariate_value": 65.0,
                "data": {"events_t": 16, "n_t": 100, "events_c": 26, "n_c": 100},
                "rob2": {"D1_randomization": "Low", "D2_deviations": "Some concerns", "D3_missing": "Low", "D4_measurement": "Low", "D5_selection": "Low", "overall": "Some concerns"},
            },
            {
                "study_id": "Gamma 2022", "year": 2022, "treatment_arm": "DrugA", "control_arm": "DrugB", "subgroup": "Ward", "covariate_value": 58.0,
                "data": {"events_t": 11, "n_t": 100, "events_c": 17, "n_c": 100},
                "rob2": {"D1_randomization": "High", "D2_deviations": "Low", "D3_missing": "Some concerns", "D4_measurement": "Low", "D5_selection": "Low", "overall": "High"},
            },
            {
                "study_id": "Delta 2023 (3-arm)", "year": 2023, "treatment_arm": "DrugC", "control_arm": "Placebo", "subgroup": "Ward", "covariate_value": 69.0,
                "data": {"events_t": 19, "n_t": 100, "events_c": 27, "n_c": 100},
                "arms": [
                    {"arm": "Placebo", "events": 27, "n": 100},
                    {"arm": "DrugA", "events": 11, "n": 100},
                    {"arm": "DrugC", "events": 19, "n": 100},
                ],
                "rob2": {"D1_randomization": "Low", "D2_deviations": "Low", "D3_missing": "Low", "D4_measurement": "Low", "D5_selection": "Low", "overall": "Low"},
            },
            {
                "study_id": "Epsilon 2024", "year": 2024, "treatment_arm": "DrugC", "control_arm": "DrugB", "subgroup": "Ward", "covariate_value": 64.0,
                "data": {"events_t": 18, "n_t": 100, "events_c": 16, "n_c": 100},
                "rob2": {"D1_randomization": "Low", "D2_deviations": "Low", "D3_missing": "Low", "D4_measurement": "Low", "D5_selection": "Low", "overall": "Low"},
            },
        ]
        # Validation guard: missing cell or events > n returns friendly HTTP 400 instead of 500 KeyError
        self.assertEqual(client.post("/api/projects/nma_studio/extraction", json={"studies": [{"study_id": "BlankRow", "data": {}}, {"study_id": "R2", "data": {"events_t": 5, "n_t": 50, "events_c": 10, "n_c": 50}}], "metric": "OR"}).status_code, 200)
        bad_blank = client.post("/api/projects/nma_studio/analyze", json={"metric": "OR"})
        self.assertEqual(bad_blank.status_code, 400)
        self.assertIn("缺少", bad_blank.json()["detail"])

        self.assertEqual(client.post("/api/projects/nma_studio/extraction", json={"studies": adv_studies, "metric": "OR", "outcome": "Mortality"}).status_code, 200)
        adv_r = client.post("/api/projects/nma_studio/analyze", json={"metric": "OR", "theme": "lancet"})
        self.assertEqual(adv_r.status_code, 200)
        adv_d = adv_r.json()
        self.assertIsNotNone(adv_d["subgroups"])
        self.assertIsNone(adv_d["meta_regression"])
        self.assertIsNone(adv_d["publication_bias"]["egger"])
        self.assertEqual(len(adv_d["cumulative"]), 5)
        self.assertIn("<svg", adv_d["rob2_svg"])
        self.assertIn("<svg", adv_d["sensitivity_loo_svg"])
        self.assertEqual(adv_d["figure_status"]["metareg_svg"], "not_applicable")

        nma_r = client.post("/api/projects/nma_studio/analyze-network", json={"metric": "OR", "reference_treatment": "Placebo", "lower_is_better": True, "theme": "nejm"})
        self.assertEqual(nma_r.status_code, 200)
        nd = nma_r.json()
        self.assertEqual(nd["n_treatments"], 4)
        self.assertGreater(nd["p_scores"]["DrugA"], nd["p_scores"]["Placebo"])
        self.assertGreaterEqual(len(nd["node_splits"]), 1)
        self.assertIn("<svg", nd["nma_network_svg"])
        self.assertIn("<svg", nd["nma_heatmap_svg"])

        # Export high-res Matplotlib figures across SVG, PDF, 600DPI PNG, and LZW TIFF
        for fid, fmt, prefix in (
            ("forest", "png", b"\x89PNG"),
            ("funnel", "pdf", b"%PDF-"),
            ("nma_network", "tiff", b"II*"),
            ("nma_sucra", "svg", b"<svg"),
        ):
            fg = client.get(f"/api/projects/nma_studio/figures/{fid}?fmt={fmt}&theme=jama&dpi=300")
            self.assertEqual(fg.status_code, 200)
            if fmt == "svg":
                self.assertIn("<svg", fg.text)
            elif fmt == "tiff":
                self.assertTrue(fg.content.startswith(b"II*") or fg.content.startswith(b"MM\x00*"))
            else:
                self.assertTrue(fg.content.startswith(prefix))

        rep_nma = client.get("/api/projects/nma_studio/report")
        self.assertEqual(rep_nma.status_code, 200)
        self.assertIn("rockybill", rep_nma.text)
        self.assertIn("SUCRA / P-score", rep_nma.text)

        # MD precomputed (estimate, se) fallback + PubFigures collision-free tick helper + dedup pmcid enrichment
        self.assertEqual(client.post("/api/projects/nma_studio/extraction", json={
            "studies": [
                {"study_id": "TrialCI 2024", "year": 2024, "data": {"n_t": 40, "n_c": 34, "mean_t": -18.6, "mean_c": -10.54, "estimate": -8.06, "se": 3.73}},
                {"study_id": "TrialSD 2021", "year": 2021, "data": {"n_t": 14, "n_c": 14, "mean_t": -53.97, "sd_t": 37.56, "mean_c": -4.29, "sd_c": 47.08}},
            ],
            "metric": "MD",
            "outcome": "Lesion Reduction",
        }).status_code, 200)
        md_fallback_r = client.post("/api/projects/nma_studio/analyze", json={"metric": "MD", "theme": "lancet"})
        self.assertEqual(md_fallback_r.status_code, 200)
        self.assertEqual(md_fallback_r.json()["k"], 2)
        from metasearch.v9 import pub_figures as v9_figs
        t_pos, t_lbl = v9_figs._nice_effect_ticks(-332.0, 280.0, ratio=False, null_x=0.0)
        self.assertIn(0.0, t_pos)
        self.assertTrue(all(abs(x - 0.0) >= 60.0 or x == 0.0 for x in t_pos))

        with patch.dict(os.environ, {"METASEARCH_ACCESS_TOKEN": "test-secret-token-99", "METASEARCH_ALLOW_REMOTE": "1"}):
            auth_client = TestClient(v9_web.create_app())
            self.assertEqual(auth_client.get("/api/health").status_code, 200)
            self.assertEqual(auth_client.get("/api/projects").status_code, 401)
            self.assertEqual(auth_client.post("/api/auth/login", json={"token": "wrong"}).status_code, 401)
            lr = auth_client.post("/api/auth/login", json={"token": "test-secret-token-99"})
            self.assertEqual(lr.status_code, 200)
            self.assertEqual(auth_client.get("/api/projects").status_code, 200)
            self.assertEqual(
                auth_client.get("/api/projects", headers={"Host": "demo.trycloudflare.com", "Authorization": "Bearer test-secret-token-99"}).status_code,
                200,
            )


if __name__ == "__main__":
    unittest.main()
