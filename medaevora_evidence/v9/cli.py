"""Command-line entry point for the evidence workbench."""
from __future__ import annotations

import argparse
import json
import locale
import sys

from .. import __version__
from ..settings import env
from ..localization import terminal_message
from . import connectors, onboarding, pipeline, web
from .config import load_config, public_config_view


def main(args: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="medaevora-evidence studio")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serve", help="Start the MedAevora Evidence web application")
    s.add_argument("--host", default=env("HOST", "127.0.0.1"))
    s.add_argument("--port", type=int, default=int(env("PORT", "8765")))
    s.add_argument(
        "--no-browser",
        action="store_true",
        default=env("NO_BROWSER", "").strip().lower() in ("1", "true", "yes"),
    )

    wizard = sub.add_parser("init-wizard", help="Run the interactive setup wizard for model and institutional access")
    default_locale = "zh-CN" if (locale.getlocale()[0] or "").lower().startswith("zh") else "en-US"
    wizard.add_argument("--locale", choices=["en-US", "zh-CN"], default=default_locale)

    l = sub.add_parser("login", help="Open the persistent browser login center")
    l.add_argument("--db", help="Open a database by identifier")
    l.add_argument("--url", help="Open the specified HTTPS URL")

    sub.add_parser("doctor", help="Check dependencies, Chromium and database access")
    sub.add_parser("status", help="Show the current configuration and projects")

    ap.add_argument("--version", action="version", version=__version__)
    sub.add_parser("paths", help="Show configuration and workspace paths without creating them")

    a = ap.parse_args(args)
    if a.cmd == "paths":
        from pathlib import Path
        from .config import CONFIG_FILE

        workspace = Path(env("WORKSPACE") or load_config(create_state=False)["workspace"]).expanduser().resolve()
        print(json.dumps({"config": str(CONFIG_FILE), "workspace": str(workspace)}, ensure_ascii=False, indent=2))
        return 0
    if a.cmd == "serve":
        web.serve(port=a.port, open_browser=not a.no_browser, host=a.host)
        return 0
    if a.cmd == "init-wizard":
        return onboarding.cli_init_wizard(a.locale)
    if a.cmd == "login":
        from playwright.sync_api import sync_playwright
        from .config import active_browser_profile, save_config
        from ..catalog import DB

        prof = active_browser_profile()
        target = a.url or (DB[a.db][1] if a.db and a.db in DB else None)
        print(terminal_message("正在打开持久化浏览器，请完成登录后关闭浏览器窗口保存会话..."), flush=True)
        with sync_playwright() as pw:
            ctx = onboarding.launch_persistent_context(pw, prof, headless=False)
            try:
                pg = ctx.pages[0] if ctx.pages else ctx.new_page()
                if target:
                    pg.goto(target, wait_until="domcontentloaded", timeout=60000)
                else:
                    hub = onboarding._write_hub_file()
                    pg.goto(hub.as_uri(), wait_until="domcontentloaded")
                while len(ctx.pages) > 0:
                    try:
                        ctx.pages[0].wait_for_timeout(500)
                    except Exception:
                        break
            finally:
                try:
                    ctx.close()
                except Exception:
                    pass
        cfg = load_config()
        cfg["onboarding"]["browser_logged_in"] = True
        save_config(cfg)
        print(terminal_message("持久化登录会话已保存。"))
        return 0
    if a.cmd == "doctor":
        print(
            json.dumps(
                {
                    "environment": onboarding.check_environment(),
                    "config": public_config_view(),
                    "databases": connectors.probe_all_databases(),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if a.cmd == "status":
        print(json.dumps({"config": public_config_view(), "projects": pipeline.list_projects()}, ensure_ascii=False, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
