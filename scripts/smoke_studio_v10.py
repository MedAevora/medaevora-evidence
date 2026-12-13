"""Offline browser smoke test with an isolated, disposable Studio workspace."""

import argparse
import hashlib
import json
import socket
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from unittest.mock import patch

import uvicorn
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from medaevora_evidence.v9 import web, config
from medaevora_evidence.v10 import jobs


def verify_scholar(browser, tmp):
    """Observe what reaches the page with no live Scholar requests."""
    adapter = jobs.browser_adapters
    ctx = browser.new_context()
    received = []
    q = '"cervical cancer" "systemic immune-inflammation index"'
    ctx.expose_function("observe", lambda value: received.append(value))
    ctx.route(
        "**/*",
        lambda route: route.fulfill(
            content_type="text/html",
            body="""<input name="q">
    <script>document.querySelector("input").onkeydown=(e)=>{
      if(e.key==="Enter"){observe(e.target.value);
        document.body.innerHTML='<div class="gs_r gs_or gs_scl"><h3 class="gs_rt"><a href="/x">A sample clinical report on cervical cancer</a></h3></div>';}
    };</script>""",
        ),
    )
    url = "https://scholar.google.com/"
    with (
        patch.object(
            adapter.onboarding,
            "run_in_browser_session",
            side_effect=lambda fn, **kw: fn(ctx),
        ),
        patch.object(adapter.onboarding, "resolve_db_url", return_value=url),
        patch.object(adapter.onboarding, "to_webvpn_url", side_effect=lambda u: u),
    ):
        res = adapter.run_browser_search_sync(
            Path(tmp), "scholar", q, max_records=1, wait_login_sec=1
        )
    ctx.close()
    assert received == [q] and res["used_query"] == q and len(res["records"]) == 1, (
        received,
        res,
    )
    print("Scholar full query verified on an intercepted local page", flush=True)


def exercise(base, tmp, locale, evidence_only=False):
    english = locale == "en-US"
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        verify_scholar(browser, tmp)
        page = browser.new_page(viewport={"width": 1350, "height": 950}, locale=locale)
        page.set_default_timeout(18000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "response",
            lambda r: errors.append((r.url, r.status)) if r.status >= 400 else None,
        )
        page.on("dialog", lambda d: d.accept())

        def click(a):
            page.locator(f'[data-do="{a}"]').first.click()

        def step(n):
            page.locator(f'aside [data-val="{n}"]').click()

        try:
            for key in "" if evidence_only else "ABCDEFG":
                page.goto(base + "/studio")
                page.locator(f'[data-do=create][data-val="{key}"]').click()
                page.select_option("#entry", "table")
                page.fill("#title", key + " · 复算")
                page.fill("#outcome", "研究结局 " + key)
                click("saveNew")
                page.set_input_files(
                    "#file", next((ROOT / "examples/v10").glob(key + "_*.csv"))
                )
                click("preview")
                click("append")
                page.wait_for_selector("[data-row]")
                click("saveCheck")
                page.wait_for_selector("#checked .notice")
                if key == "A":
                    step(8)
                    with (
                        patch.object(jobs, "LLMClient"),
                        patch.object(jobs, "ask", return_value={"summary": "核对数据"}),
                    ):
                        page.locator(
                            '[data-do=secondOpinion][data-val="row/0"]'
                        ).click()
                        click("askOpinion")
                        page.locator("#modal").get_by_text(
                            "1. 核对数据", exact=True
                        ).wait_for()
                        page.locator("#modal [data-do=close]").click()
                step(11)
                if key == "A":
                    page.locator("#sensitivityPlan summary").first.click()
                    page.fill("#scenarioName0", "排除一项研究")
                    page.fill("#scenarioIDs0", "1")
                    page.fill("#scenarioReason0", "用于浏览器复算验证")
                    click("saveSensitivity")
                    page.locator("#scenarioName0").wait_for()
                click("run")
                page.wait_for_selector(".figure img")
                if key == "A":
                    page.get_by_role("heading", name="排除一项研究").wait_for()
                    page.get_by_role("heading", name="排除一项研究").wait_for()
                step(13)
                page.get_by_role(
                    "heading", name="Outcome summary" if english else "结局汇总"
                ).wait_for()
                page.fill("#reviewer", "local fixture")
                page.fill("#reason", "Browser test only")
                click("confirm")
                page.wait_for_selector("#plot")
                if key == "A":
                    page.select_option("#kind", "scenarios")
                page.select_option("#figureLocale", locale)
                page.fill("#ftitle", "复核后出图 " + key)
                click("redraw")
                page.wait_for_function(
                    "document.querySelector('#plot')?.naturalWidth > 0"
                )
                if key != "A":
                    page.uncheck("#fmttiff")
                    page.uncheck("#fmtpdf")
                with page.expect_download(timeout=60000) as dl:
                    click("export")
                target = tmp / (key + ".zip")
                dl.value.save_as(target)
                with zipfile.ZipFile(target) as z:
                    assert f'lang="{locale}"'.encode() in z.read("Summary.html")
                    hashes = json.loads(z.read("SHA256.json"))
                    assert set(z.namelist()) == set(hashes) | {"SHA256.json"}
                    assert all(
                        hashlib.sha256(z.read(n)).hexdigest() == sha
                        for n, sha in hashes.items()
                    )
                    assert any(
                        ("复核后出图 " + key).encode() in z.read(n)
                        for n in hashes
                        if n.endswith(".svg")
                    )
                    assert not errors, errors
                    if key == "A":
                        assert "07_Figures/pdf/01_A_RR_scenarios.pdf" in hashes
                    print(key, len(hashes), "files verified", flush=True)
                if key == "A":
                    step(1)
                    click("addTask")
                    page.fill("#modal #outcome", "新的结局")
                    click("newTask")
                    page.wait_for_function(
                        "document.querySelector('#app #outcome')?.value === '新的结局'"
                    )
            page.goto(base + "/studio")
            page.locator('[data-do=create][data-val="A"]').click()
            page.select_option("#entry", "question")
            page.fill("#title", "多库检索验收")
            page.fill("#outcome", "Fixture outcome")
            click("saveNew")
            groups = (
                [
                    "Study design",
                    "Evidence collection",
                    "Evidence management",
                    "Statistical analysis",
                    "Research outputs",
                ]
                if english
                else ["研究设计", "证据获取", "证据整理", "统计分析", "研究成果"]
            )
            page.locator("#workflowNav .group-label").last.wait_for()
            assert (
                page.locator("#workflowNav .group-label").all_text_contents() == groups
            )
            assert (
                page.locator("#workflowTrack .group-label").all_text_contents()
                == groups
            )
            page.locator('#workflowTrack [data-val="3"]').click()
            assert (
                page.locator('#workflowNav [aria-current="step"]').get_attribute(
                    "data-val"
                )
                == "3"
            )
            step(3)
            page.locator('[data-query="pubmed"]').fill("fixture one")
            with (
                patch.object(jobs, "LLMClient") as llm,
                patch.dict(
                    jobs.SEARCH, {db: slow_fixture_search for db in jobs.SEARCH}
                ),
                patch.object(
                    jobs.browser_adapters,
                    "run_browser_search_sync",
                    side_effect=fixture_browser_search,
                ),
            ):
                llm.return_value.generate_10db_queries.return_value = {
                    "queries": {
                        db: {"query": "generated " + db} for db in jobs.SEARCH_SOURCES
                    },
                }
                click("prepareQueries")
                page.get_by_text(
                    (
                        "Queries entered for 17 / 17 sources"
                        if english
                        else "17 / 17 个来源的检索式"
                    ),
                    exact=False,
                ).wait_for()
                assert not page.locator("#liveSearch").count()
                click("runSearch")
                page.get_by_role(
                    "cell", name=("Searching" if english else "检索中"), exact=True
                ).first.wait_for()
                page.get_by_role(
                    "cell",
                    name=("Manual input needed" if english else "待协助"),
                    exact=False,
                ).first.wait_for()
                page.get_by_text(
                    ("Run results" if english else "本轮结果"), exact=False
                ).wait_for()
                page.get_by_text(
                    (
                        "The site requires sign-in or verification."
                        if english
                        else "网站要求登录或完成验证。"
                    ),
                    exact=False,
                ).first.wait_for()
                page.get_by_text(
                    ("View this job log" if english else "查看本次任务日志"), exact=True
                ).click()
                page.get_by_text(
                    ("Searching PubMed" if english else "正在检索 PubMed"), exact=False
                ).first.wait_for()
                assert not page.get_by_role(
                    "button",
                    name=("Review deduplication" if english else "检查去重结果"),
                ).count()
                assert page.evaluate("""() => {
                    const nodes = ["#liveSearch", ".staged-box", "#db", "#manualSearch", "#papers", "#jobHistory"]
                       .map(sel => document.querySelector(sel));
                    return nodes.every((n,i) => !i || (nodes[i-1].compareDocumentPosition(n) & 4));
                }""")
                page.locator("#app [data-batch]").first.check()
                with patch.object(
                    jobs,
                    "ask",
                    return_value={"summary": "核对两个概念", "query": "one two"},
                ):
                    page.locator(
                        '[data-do="secondOpinion"][data-val="crossref"]'
                    ).click()
                    page.fill("#reviewInstruction", "测试单库")
                    click("askOpinion")
                    page.locator("#modal [data-do=copyOpinion]").wait_for()
                    page.locator("#modal [data-do=close]").click()
                assert page.locator("#app [data-batch]").first.is_checked()
                click("importBatches")
                page.get_by_role(
                    "button",
                    name=("Review imported reports" if english else "检查已入库的报告"),
                ).wait_for()
                page.get_by_role(
                    "button",
                    name=("Import citations manually" if english else "手动导入题录"),
                    exact=True,
                ).click()
                assert page.locator("#papers").evaluate(
                    "(input) => input === document.activeElement"
                )
                page.locator('[data-do="importFrom"][data-val="cochrane"]').click()
                assert page.locator("#db").input_value() == "cochrane"
                assert (
                    page.locator("#manualQuery").input_value() == "generated cochrane"
                )
                page.get_by_role(
                    "link",
                    name=(
                        "Open Cochrane CENTRAL" if english else "打开 Cochrane CENTRAL"
                    ),
                ).wait_for()
                page.set_input_files(
                    "#papers",
                    {
                        "name": "fixture.ris",
                        "mimeType": "application/x-research-info-systems",
                        "buffer": b"TY  - JOUR\nTI  - Imported fixture article\nER  -\n",
                    },
                )
                click("papers")
                page.get_by_text(
                    (
                        "Imported fixture.ris: 1 new unique reports"
                        if english
                        else "fixture.ris 导入成功，新增 1 篇唯一报告"
                    ),
                    exact=False,
                ).wait_for()
                page.locator('[data-do="retrySearch"][data-val="cochrane"]').click()
                page.get_by_text(
                    ("1 / 1 sources processed" if english else "已处理 1 / 1 个来源"),
                    exact=False,
                ).wait_for()
                assert page.locator("#liveSearch tbody tr").count() == 17
                page.get_by_role(
                    "button",
                    name=("Review imported reports" if english else "检查已入库的报告"),
                ).click()
                with patch.object(jobs, "ask", return_value={"summary": "不同报告"}):
                    click("manualDedup")
                    page.fill("#leftReport", "R00001")
                    page.fill("#rightReport", "R00002")
                    click("secondOpinion")
                    click("askOpinion")
                    page.locator("#modal").get_by_text(
                        "1. 不同报告", exact=True
                    ).wait_for()
                    page.locator("#modal [data-do=close]").click()
                click("confirmDedup")
                page.get_by_role(
                    "button",
                    name=(
                        "Start AI title and abstract screening"
                        if english
                        else "开始 AI 题名摘要筛选"
                    ),
                ).wait_for()
                with patch.object(
                    jobs,
                    "ask",
                    return_value={
                        "results": [
                            {
                                "id": "R00001",
                                "decision": "include",
                                "reason": "Eligible fixture",
                            },
                            {
                                "id": "R00002",
                                "decision": "exclude",
                                "reason": "Out of scope",
                            },
                        ]
                    },
                ):
                    with patch.object(
                        jobs, "ask", return_value={"summary": "独立判断"}
                    ):
                        page.fill("#screenWhyR00001", "尚未保存的编辑")
                        click("secondOpinion")
                        click("askOpinion")
                        page.locator("#modal").get_by_text(
                            "1. 独立判断", exact=True
                        ).wait_for()
                        page.locator("#modal [data-do=close]").click()
                        assert page.input_value("#screenWhyR00001") == "尚未保存的编辑"
                    click("openRound")
                    page.fill("#roundInstruction", "核对研究人群")
                    click("startRound")
                    click("adoptRoundClear")
                    page.get_by_role(
                        "button",
                        name=("Go to full-text review" if english else "进入全文审查"),
                    ).click()
                    page.get_by_role(
                        "button", name=("Copy title" if english else "复制题名")
                    ).wait_for()
                    page.get_by_role(
                        "button",
                        name=("Retrieve this report" if english else "自动获取本篇"),
                    ).wait_for()
                    with patch.object(
                        jobs, "ask", return_value={"summary": "查找题名"}
                    ):
                        click("secondOpinion")
                        click("askOpinion")
                        page.locator("#modal").get_by_text(
                            "1. 查找题名", exact=True
                        ).wait_for()
                        page.locator("#modal [data-do=close]").click()
                page.reload()
                page.get_by_role("button", name="多库检索验收", exact=False).click()
                step(4)
                page.get_by_text(
                    (
                        "The site requires sign-in or verification."
                        if english
                        else "网站要求登录或完成验证。"
                    ),
                    exact=False,
                ).first.wait_for()
                page.get_by_text(
                    ("Recent jobs" if english else "近期任务记录"), exact=True
                ).click()
                page.get_by_role(
                    "row",
                    name=(
                        "Step 4 · Search and import"
                        if english
                        else "第 4 步 · 检索与导入"
                    ),
                    exact=False,
                ).first.get_by_role(
                    "button", name=("View log" if english else "查看日志"), exact=True
                ).click()
                page.locator("#modal").get_by_text(
                    ("site requires" if english else "网站要求登录或验证"), exact=False
                ).wait_for()
                page.locator("#modal").get_by_role(
                    "button", name=("Close" if english else "关闭")
                ).click()
                llm.return_value.generate_10db_queries.assert_called_once()
                step(3)
                assert (
                    page.locator('[data-query="pubmed"]').input_value() == "fixture one"
                )
            assert not errors, errors
            print("17-source search workflow verified", flush=True)
        except Exception:
            print(errors, page.locator("body").inner_text()[-500:])
            raise
        finally:
            browser.close()


def slow_fixture_search(query, **kwargs):
    time.sleep(0.45)
    return {"hits": 1, "records": [{"title": "Fixture article"}]}


def fixture_browser_search(directory, db, query, **kwargs):
    if db == "cochrane":
        assert kwargs["wait_login_sec"] == 15
        kwargs["on_assistance"]("请在数据库标签页完成登录或人机验证", 15)
        time.sleep(1.4)
        kwargs["on_assistance"]("", 0)
    return {"status": "NEEDS_LOGIN_OR_CAPTCHA", "records": [], "hits": None}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--locale", choices=("en-US", "zh-CN"), default="zh-CN")
    parser.add_argument("--evidence-only", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder, socket.socket() as sock:
        tmp = Path(folder)
        config.STUDIO_DIR = tmp / "settings"
        config.CONFIG_FILE = config.STUDIO_DIR / "studio_config.json"
        config.save_config(
            {**config._default_config(), "workspace": str(tmp / "projects")}
        )
        sock.bind(("127.0.0.1", 0))
        with patch.dict(
            "os.environ",
            {"METASEARCH_ACCESS_TOKEN": "", "METASEARCH_ALLOW_REMOTE": "0"},
        ):
            server = uvicorn.Server(uvicorn.Config(web.create_app(), log_level="error"))
            thread = threading.Thread(
                target=server.run, kwargs={"sockets": [sock]}, daemon=True
            )
            thread.start()
            try:
                for _ in range(100):
                    if server.started:
                        break
                    time.sleep(0.05)
                assert server.started
                exercise(
                    "http://127.0.0.1:" + str(sock.getsockname()[1]),
                    tmp,
                    args.locale,
                    args.evidence_only,
                )
            finally:
                server.should_exit = True
                thread.join(10)


if __name__ == "__main__":
    main()
