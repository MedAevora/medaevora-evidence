"""Browser language, switching, persistence, fallback, and catalog smoke test."""

import argparse
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
from unittest.mock import patch

import uvicorn
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from medaevora_evidence.v9 import config, web  # noqa: E402


def verify(base, screenshot=None):
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        en = browser.new_page(locale="en-GB")
        en.goto(base + "/studio")
        en.get_by_role("heading", name="Research projects").wait_for()
        en.get_by_role("button", name="New project", exact=False).first.wait_for()
        en.locator('[data-do="create"][data-val="C"]').click()
        en.get_by_role("heading", name="New research project").wait_for()
        en.locator("#modal [data-do=close]").click()
        en.locator("#locale").select_option("zh-CN")
        en.get_by_role("heading", name="研究课题").wait_for()
        en.reload()
        en.get_by_role("heading", name="研究课题").wait_for()
        assert en.locator("html").get_attribute("lang") == "zh-CN"

        zh = browser.new_page(locale="zh-TW")
        zh.goto(base + "/studio")
        zh.get_by_role("heading", name="研究课题").wait_for()
        fallback = browser.new_page(locale="en-US")
        fallback.route("**/en-US.json", lambda route: route.abort())
        fallback.goto(base + "/studio")
        fallback.get_by_role("heading", name="研究课题").wait_for()
        other = browser.new_page(
            locale="fr-FR", viewport={"width": 1440, "height": 1000}
        )
        errors = []
        other.on("pageerror", lambda error: errors.append(str(error)))
        other.goto(base + "/studio")
        other.get_by_role("heading", name="Research projects").wait_for()
        assert other.locator("html").get_attribute("lang") == "en-US"
        assert other.title() == "MedAevora Evidence · Research workbench"
        other.locator('[data-do="create"][data-val="A"]').click()
        other.select_option("#entry", "table")
        other.fill("#title", "Synthetic pairwise example")
        other.fill("#outcome", "Example outcome")
        other.locator('[data-do="saveNew"]').first.click()
        other.set_input_files(
            "#file",
            Path(__file__).resolve().parents[1] / "examples/v10/A_synthetic.csv",
        )
        for action in ("preview", "append", "saveCheck"):
            other.locator(f'[data-do="{action}"]').first.click()
        other.wait_for_selector("#checked .notice")
        other.locator('aside [data-val="11"]').click()
        other.locator('[data-do="run"]').first.click()
        other.wait_for_function(
            "document.querySelector('.figure img')?.naturalWidth > 0"
        )
        if screenshot:
            other.screenshot(path=screenshot)
        assert not errors, errors

        other.goto(base + "/settings")
        other.get_by_role(
            "heading", name="Setup wizard and persistent browser sign-in"
        ).wait_for()
        other.locator("#legacy-locale").select_option("zh-CN")
        other.get_by_role("heading", name="初始化向导与持久化登录").wait_for()
        other.goto(base + "/studio")
        other.get_by_role("heading", name="研究课题").wait_for()
        browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshot", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        workspace = Path(tmp) / "projects"
        workspace.mkdir()
        with (
            patch.object(config, "STUDIO_DIR", Path(tmp) / "state"),
            patch.object(
                config, "CONFIG_FILE", Path(tmp) / "state" / "studio_config.json"
            ),
            patch.dict(
                "os.environ",
                {"METASEARCH_WORKSPACE": str(workspace), "METASEARCH_ACCESS_TOKEN": ""},
            ),
            socket.socket() as listener,
        ):
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            server = uvicorn.Server(
                uvicorn.Config(web.create_app(), log_level="warning")
            )
            worker = threading.Thread(
                target=server.run, kwargs={"sockets": [listener]}, daemon=True
            )
            worker.start()
            try:
                for _ in range(150):
                    if server.started:
                        break
                    time.sleep(0.05)
                else:
                    raise RuntimeError("Local smoke server did not start")
                verify(f"http://127.0.0.1:{listener.getsockname()[1]}", args.screenshot)
            finally:
                server.should_exit = True
                worker.join(timeout=10)
    print(
        "English and Chinese browser flow, cross-page preference, failed-catalog fallback, and English pairwise analysis verified."
    )


if __name__ == "__main__":
    main()
