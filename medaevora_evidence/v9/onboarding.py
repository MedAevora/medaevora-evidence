"""Guided onboarding, environment diagnostics, and Unified Multi-Tab Persistent Browser Manager."""
from __future__ import annotations

from ..settings import env

import importlib.util
import os
import platform
import queue
import re
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any

from ..catalog import DB
from .config import (
    INSTITUTION_PRESETS,
    STUDIO_DIR,
    active_browser_profile,
    load_config,
    save_config,
)

_CMD_QUEUE: queue.Queue[dict[str, Any]] = queue.Queue()
_SESSION_LOCK = threading.Lock()
_ACTIVE_SESSION: dict[str, Any] = {
    "running": False,
    "url": None,
    "status": "IDLE",
    "message": "",
    "open_tabs": [],
}

# Domain keywords used to auto-detect database links inside WebVPN/Library portals
_DB_URL_SIGNATURES: dict[str, tuple[str, ...]] = {
    "pubmed": ("pubmed.ncbi.nlm.nih.gov", "pubmed"),
    "embase": ("embase.com", "embase"),
    "cochrane": ("cochranelibrary.com", "cochrane"),
    "wos": ("webofscience.com", "webofknowledge.com", "web of science"),
    "scopus": ("scopus.com", "scopus"),
    "cnki": ("cnki.net", "中国知网", "知网"),
    "wanfang": ("wanfangdata.com.cn", "万方"),
    "vip": ("cqvip.com", "维普"),
    "sinomed": ("sinomed.ac.cn", "sinomed", "中国生物医学文献"),
    "yiigle": ("yiigle.com", "中华医学期刊"),
}


def check_environment() -> dict[str, Any]:
    pkgs = (
        "requests",
        "playwright",
        "openpyxl",
        "keyring",
        "pypdf",
        "defusedxml",
        "fastapi",
        "uvicorn",
        "pyalex",
        "search_query",
        "bib_dedupe",
        "rispy",
        "Bio",
        "numpy",
        "scipy",
        "pybliometrics",
    )
    deps = {p: importlib.util.find_spec(p) is not None for p in pkgs}
    chromium_path = None
    chromium_ok = False
    if deps["playwright"]:
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                exe = Path(pw.chromium.executable_path)
                chromium_path = str(exe)
                chromium_ok = exe.is_file()
        except Exception:
            chromium_ok = False
    system_browsers = {}
    if platform.system() == "Darwin":
        system_browsers["chrome"] = Path("/Applications/Google Chrome.app").is_dir()
        system_browsers["edge"] = Path("/Applications/Microsoft Edge.app").is_dir()
    elif platform.system() == "Windows":
        for k, tail in (
            ("chrome", "Google/Chrome/Application/chrome.exe"),
            ("edge", "Microsoft/Edge/Application/msedge.exe"),
        ):
            system_browsers[k] = any(
                (Path(os.environ[v]) / tail).is_file()
                for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")
                if os.environ.get(v)
            )
    cfg = load_config()
    ws = Path(cfg["workspace"]).expanduser()
    profile_dir = active_browser_profile()
    cfg["onboarding"]["env_checked"] = True
    save_config(cfg)
    return {
        "os": platform.system(),
        "python": platform.python_version(),
        "python_executable": sys.executable,
        "dependencies": deps,
        "playwright_chromium_ok": chromium_ok,
        "playwright_chromium_path": chromium_path,
        "system_browsers": system_browsers,
        "workspace": str(ws),
        "workspace_exists": ws.exists(),
        "browser_profile": str(profile_dir),
        "browser_profile_has_data": any(profile_dir.iterdir()) if profile_dir.exists() else False,
    }


def _webvpn_host_base() -> str | None:
    """Detect domain-rewriting WebVPN base (e.g. 'webvpna.lzu.edu.cn') from config."""
    cfg = load_config()
    inst = cfg.get("institution", {})
    db_urls = inst.get("db_urls") or {}
    for u in list(db_urls.values()) + [inst.get("entry") or ""]:
        m = re.search(r"https://(?:[a-z0-9-]+-(?:443|80)\.)?(webvpna?\.[a-z0-9.-]+)", str(u).lower())
        if m:
            return m.group(1)
    if inst.get("preset") == "lzu_vpn":
        return "webvpna.lzu.edu.cn"
    return None


_FREE_NO_VPN_DBS = frozenset({"pubmed", "cochrane", "epistemonikos", "chictr", "scholar", "yiigle", "openalex", "europepmc", "clinicaltrials", "crossref"})
_FREE_NO_VPN_HOSTS = (
    "pubmed.ncbi.nlm.nih.gov",
    "cochranelibrary.com",
    "epistemonikos.org",
    "chictr.org.cn",
    "scholar.google.com",
    "yiigle.com",
    "openalex.org",
    "europepmc.org",
    "clinicaltrials.gov",
    "crossref.org",
)


def to_webvpn_url(url: str) -> str:
    """Rewrite a direct https://host/path URL into domain-rewritten WebVPN URL if active (skipping free/open DBs)."""
    base = _webvpn_host_base()
    if not base or not url.startswith("https://"):
        return url
    rest = url[len("https://"):]
    host, _, path = rest.partition("/")
    low_host = host.lower()
    if base in low_host or any(h in low_host for h in _FREE_NO_VPN_HOSTS):
        return url
    vpn_host = host.replace(".", "-") + "-443." + base
    return f"https://{vpn_host}/{path}"


EXT_DB_URLS = {
    "openalex": "https://openalex.org/",
    "europepmc": "https://europepmc.org/",
    "clinicaltrials": "https://clinicaltrials.gov/",
    "epistemonikos": "https://www.epistemonikos.org/",
    "chictr": "https://www.chictr.org.cn/searchproj.html",
    "crossref": "https://www.crossref.org/",
    "scholar": "https://scholar.google.com/",
}


def resolve_db_url(db: str) -> str:
    """Return institutional WebVPN proxy URL if active/recorded for gated `db`, otherwise official URL."""
    if db in EXT_DB_URLS:
        return EXT_DB_URLS[db]
    if db in _FREE_NO_VPN_DBS:
        return DB[db][1]
    cfg = load_config()
    saved = (cfg.get("institution", {}).get("db_urls") or {}).get(db)
    if saved and saved.startswith("https://"):
        return saved
    return to_webvpn_url(DB[db][1])


def _hub_html() -> str:
    cfg = load_config()
    inst = cfg.get("institution", {})
    entry = inst.get("entry") or "https://vpn.lzu.edu.cn/"
    db_urls = inst.get("db_urls") or {}
    cards = ""
    for db, (name, direct_url, _) in DB.items():
        u = db_urls.get(db) or direct_url
        badge = "（已绑定机构代理入口）" if db in db_urls else "（直连入口）"
        cards += (
            f'<a class="card" href="{u}" target="_blank" rel="noopener">'
            f'<strong>{name}</strong><span>{badge} · {u}</span></a>'
        )
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>MedAevora Evidence · 机构持久化登录中心</title>
<style>
body{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;background:#0f172a;color:#e2e8f0;margin:0;padding:32px;}}
.wrap{{max-width:980px;margin:0 auto;}}
h1{{margin:0 0 8px;font-size:24px;color:#38bdf8;}}
p{{color:#94a3b8;line-height:1.6;}}
.banner{{background:#1e293b;border:1px solid #334155;border-radius:12px;padding:18px 22px;margin:18px 0;}}
.btn{{display:inline-block;background:#0284c7;color:#fff;padding:10px 16px;border-radius:8px;text-decoration:none;font-weight:600;margin:6px 8px 0 0;font-size:14px;}}
.btn-alt{{background:#334155;}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(270px,1fr));gap:14px;margin-top:20px;}}
.card{{background:#1e293b;border:1px solid #334155;border-radius:10px;padding:14px 16px;text-decoration:none;color:#f8fafc;display:flex;flex-direction:column;gap:6px;transition:border-color .15s;}}
.card:hover{{border-color:#38bdf8;}}
.card span{{font-size:12px;color:#64748b;word-break:break-all;}}
</style></head><body><div class="wrap">
<h1>MedAevora Evidence · 持久化浏览器登录向导</h1>
<p>本窗口使用独立持久化 Chrome Profile。<strong>如何使用 WebVPN 让 10 大数据库共享机构登录？</strong></p>
<div class="banner">
  <div><strong>当前机构入口：</strong>{inst.get("label", "")}</div>
  <div>
    <a class="btn" href="{entry}" target="_blank" rel="noopener">1. 打开机构统一认证 / WebVPN</a>
    <a class="btn btn-alt" href="https://vpn.lzu.edu.cn/" target="_blank" rel="noopener">兰州大学 WebVPN (vpn.lzu.edu.cn)</a>
    <a class="btn btn-alt" href="https://lib.lzu.edu.cn/" target="_blank" rel="noopener">兰州大学图书馆</a>
    <a class="btn btn-alt" href="https://www.lzu.edu.cn/" target="_blank" rel="noopener">兰州大学主页</a>
    <a class="btn btn-alt" href="https://ds.carsi.edu.cn/" target="_blank" rel="noopener">CARSI 认证</a>
  </div>
  <p style="font-size:13px;margin:12px 0 0;">
    <strong>关键提示：</strong>如果您通过学校 WebVPN 登录，请在 WebVPN 首页中点击各数据库入口（网址会变为 <code>webvpna.lzu.edu.cn/https/...</code> 代理地址），然后回到控制台点击<strong>「自动同步机构多库入口」</strong>，系统会自动记住代理地址，之后多数据库自动化检索均可直接免重复登录运行！
  </p>
</div>
<h2>多数据库直达入口</h2>
<div class="grid">{cards}</div>
</div></body></html>"""


def _has_system_chrome() -> bool:
    if platform.system() == "Darwin":
        return Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome").is_file()
    if platform.system() == "Windows":
        return any(
            (Path(os.environ[v]) / "Google/Chrome/Application/chrome.exe").is_file()
            for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")
            if os.environ.get(v)
        )
    return bool(shutil.which("google-chrome") or shutil.which("google-chrome-stable"))


def _has_system_edge() -> bool:
    if platform.system() == "Darwin":
        return Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge").is_file()
    if platform.system() == "Windows":
        return any(
            (Path(os.environ[v]) / "Microsoft/Edge/Application/msedge.exe").is_file()
            for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")
            if os.environ.get(v)
        )
    return bool(shutil.which("microsoft-edge"))


def _launch_options(pw: Any, headless: bool) -> dict[str, Any]:
    args = [
        "--disable-blink-features=AutomationControlled",
        "--no-first-run",
        "--no-default-browser-check",
    ]
    if platform.system() == "Linux" or env("DOCKER") == "1" or Path("/.dockerenv").exists():
        args.extend(["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu-sandbox"])
    opts: dict[str, Any] = {
        "headless": headless,
        "accept_downloads": True,
        "no_viewport": True,
        "ignore_default_args": ["--enable-automation"],
        "args": args,
    }
    if env("BROWSER_EXECUTABLE"):
        opts["executable_path"] = os.environ["METASEARCH_BROWSER_EXECUTABLE"]
    elif _has_system_chrome():
        opts["channel"] = "chrome"
    elif _has_system_edge():
        opts["channel"] = "msedge"
    else:
        exe = Path(pw.chromium.executable_path)
        if exe.is_file():
            opts["executable_path"] = str(exe)
    return opts


def _cookie_snapshot_file(profile_dir: Path) -> Path:
    return profile_dir / "v9_session_cookies.json"


def _shared_inst_cookie_file() -> Path:
    STUDIO_DIR.mkdir(parents=True, exist_ok=True)
    return STUDIO_DIR / "v9_shared_institution_cookies.json"


def _save_session_cookies(ctx: Any, profile_dir: Path) -> None:
    """Persist session-only cookies & sync shared institutional WebVPN/CARSI/SSO cookies across login modes."""
    try:
        cookies = ctx.cookies()
        if not cookies:
            return
        future = int(time.time()) + 86400 * 7
        saved = []
        inst_saved = []
        for c in cookies:
            item = dict(c)
            if not item.get("expires") or float(item.get("expires", -1)) <= 0:
                item["expires"] = future
            saved.append(item)
            dom = str(item.get("domain") or "").lower()
            if any(k in dom for k in ("webvpn", "lzu.edu.cn", "carsi", "cnki", "wanfang", "cqvip", "sinomed", "clarivate", "webof", "elsevier", "scopus")):
                inst_saved.append(item)
        snap = _cookie_snapshot_file(profile_dir)
        snap.write_text(__import__("json").dumps(saved, ensure_ascii=False), encoding="utf-8")
        if os.name != "nt":
            try:
                snap.chmod(0o600)
            except OSError:
                pass
        if inst_saved:
            sh = _shared_inst_cookie_file()
            sh.write_text(__import__("json").dumps(inst_saved, ensure_ascii=False), encoding="utf-8")
            if os.name != "nt":
                try:
                    sh.chmod(0o600)
                except OSError:
                    pass
    except Exception:
        pass


def _restore_session_cookies(ctx: Any, profile_dir: Path) -> None:
    now_ts = time.time()
    seen: set[tuple[str, str, str]] = set()
    merged: list[dict[str, Any]] = []
    # Profile-specific cookies take priority, followed by shared institutional WebVPN/CARSI cookies
    for fpath in (_cookie_snapshot_file(profile_dir), _shared_inst_cookie_file()):
        if not fpath.exists():
            continue
        try:
            cookies = __import__("json").loads(fpath.read_text(encoding="utf-8"))
            for c in cookies:
                if not isinstance(c, dict):
                    continue
                if c.get("expires") and float(c["expires"]) <= now_ts:
                    continue
                k = (str(c.get("domain") or ""), str(c.get("name") or ""), str(c.get("path") or "/"))
                if k not in seen:
                    seen.add(k)
                    merged.append(c)
        except Exception:
            continue
    if merged:
        try:
            ctx.add_cookies(merged)
        except Exception:
            pass


def launch_persistent_context(pw: Any, profile_dir: Path, headless: bool = False):
    """Launch persistent browser context cleanly without triggering Ruishu/institutional WAF bot checks."""
    ctx = pw.chromium.launch_persistent_context(str(profile_dir), **_launch_options(pw, headless=headless))
    _restore_session_cookies(ctx, profile_dir)
    return ctx


def _write_hub_file() -> Path:
    STUDIO_DIR.mkdir(parents=True, exist_ok=True)
    hub_file = STUDIO_DIR / "browser_hub.html"
    hub_file.write_text(_hub_html(), encoding="utf-8")
    return hub_file


def _match_db_for_link(href: str, text: str) -> str | None:
    low = (href + " " + text).casefold()
    # Ignore pure login hub / auth links
    if "sso.lzu.edu.cn" in low or "carsi.edu.cn" in low:
        return None
    for db, sigs in _DB_URL_SIGNATURES.items():
        for sig in sigs:
            if sig in low:
                return db
    return None


def _scan_tabs_for_institution_urls(ctx: Any) -> dict[str, str]:
    """Inspect open tabs & anchor tags in WebVPN/Library pages to capture institutional proxy URLs for all 10 DBs."""
    found: dict[str, str] = {}
    webvpn_domain: str | None = None
    for pg in list(ctx.pages):
        try:
            cur_url = pg.url or ""
            low_u = cur_url.lower()
            m_vpn = re.search(r"https://(?:[a-z0-9-]+-(?:443|80)\.)?(webvpna?\.[a-z0-9.-]+)", low_u)
            if m_vpn:
                webvpn_domain = m_vpn.group(1)
            is_proxy = any(k in low_u for k in ("webvpn", "vpn.", "ezproxy"))
            if is_proxy and ("/https/" in low_u or "/http/" in low_u or "-443." in low_u or "-80." in low_u):
                title = pg.title() or ""
                db = _match_db_for_link(cur_url, title)
                if db:
                    found[db] = cur_url
            if any(h in low_u for h in ("webvpn", "lib.lzu", "lib-443", "vpn.lzu", "ezproxy")):
                links = pg.evaluate(
                    """() => Array.from(document.querySelectorAll('a[href]')).slice(0, 400).map(a => ({
                        href: a.href || '',
                        text: (a.innerText || a.title || a.getAttribute('aria-label') || '').trim()
                    }))"""
                )
                for item in links or []:
                    href = item.get("href") or ""
                    if not href.startswith("https://"):
                        continue
                    if any(k in href.lower() for k in ("webvpn", "ezproxy")):
                        db = _match_db_for_link(href, item.get("text") or "")
                        if db and db not in found:
                            found[db] = href
        except Exception:
            continue
    # If user logged into domain-rewriting WebVPN (e.g. webvpna.lzu.edu.cn), auto-bind only paywalled DB proxy URLs!
    if webvpn_domain:
        for db, (_, direct_url, ch) in DB.items():
            if db not in _FREE_NO_VPN_DBS and db not in found:
                rest = direct_url[len("https://"):]
                host, _, path = rest.partition("/")
                found[db] = f"https://{host.replace('.', '-')}-443.{webvpn_domain}/{path}"
    if found:
        cfg = load_config()
        db_urls = cfg["institution"].setdefault("db_urls", {})
        for free_db in _FREE_NO_VPN_DBS:
            db_urls.pop(free_db, None)
        db_urls.update({k: v for k, v in found.items() if k not in _FREE_NO_VPN_DBS})
        save_config(cfg)
    return found


def sync_institution_links() -> dict[str, Any]:
    """Trigger immediate scan of open persistent browser tabs to bind institutional WebVPN/Proxy DB links."""
    if not _ACTIVE_SESSION["running"]:
        return {"ok": False, "found": {}, "message": "浏览器尚未打开，请先打开持久化浏览器并登录学校 WebVPN / 图书馆门户。"}
    ev = threading.Event()
    res_box: dict[str, Any] = {}
    _CMD_QUEUE.put({"action": "sync_links", "event": ev, "result": res_box})
    ev.wait(timeout=10)
    found = res_box.get("found", {})
    return {
        "ok": True,
        "found": found,
        "total_bound": len((load_config().get("institution", {}).get("db_urls") or {})),
        "message": f"本次识别并绑定 {len(found)} 个机构代理入口。" if found else "暂未在当前标签页发现 WebVPN 数据库代理链接（请先登录 WebVPN 或在 WebVPN 内打开数据库页面后再点同步）。",
    }


def run_in_browser_session(fn: Any, timeout: float = 300.0) -> Any:
    """Execute an automation callback inside the shared persistent browser context (launches browser if needed)."""
    if not _ACTIVE_SESSION["running"]:
        launch_persistent_login(open_hub=False)
        deadline = time.monotonic() + 20
        while not _ACTIVE_SESSION["running"] and time.monotonic() < deadline:
            time.sleep(0.2)
    if not _ACTIVE_SESSION["running"]:
        raise RuntimeError("无法启动持久化 Chrome 浏览器。")
    ev = threading.Event()
    box: dict[str, Any] = {}
    _CMD_QUEUE.put({"action": "run_task", "fn": fn, "event": ev, "result": box})
    if not ev.wait(timeout=timeout):
        raise TimeoutError("浏览器自动化任务超时")
    if "error" in box:
        raise box["error"]
    return box.get("value")


def launch_persistent_login(target_url: str | None = None, db: str | None = None, open_hub: bool = True) -> dict[str, Any]:
    """Launch persistent browser OR open a new tab in the already-running persistent browser."""
    url = target_url or (resolve_db_url(db) if db and (db in DB or db in EXT_DB_URLS) else None)
    if not url and open_hub:
        url = _write_hub_file().as_uri()

    if _ACTIVE_SESSION["running"]:
        if url:
            _CMD_QUEUE.put({"action": "open_tab", "url": url})
        return {
            "started": True,
            "status": "TAB_OPENED",
            "url": url,
            "profile": str(active_browser_profile()),
            "message": f"已在已打开的持久化浏览器中新建标签页打开：{url}",
        }

    profile_dir = active_browser_profile()
    # Drain any stale queue items
    while not _CMD_QUEUE.empty():
        try:
            _CMD_QUEUE.get_nowait()
        except queue.Empty:
            break

    def _runner():
        from playwright.sync_api import sync_playwright
        with _SESSION_LOCK:
            _ACTIVE_SESSION.update(
                running=True,
                url=url or "hub",
                status="OPEN",
                message="持久化浏览器已打开，可在同一窗口内连续打开多个网站，登录后可点击「同步机构多库入口」。",
            )
            try:
                with sync_playwright() as pw:
                    ctx = launch_persistent_context(pw, profile_dir, headless=False)
                    try:
                        pg = ctx.pages[0] if ctx.pages else ctx.new_page()
                        if url:
                            pg.goto(url, wait_until="domcontentloaded", timeout=60000)
                        last_scan = 0.0
                        while len(ctx.pages) > 0:
                            # Process queued UI commands (open_tab, sync_links, automated search tasks)
                            try:
                                while True:
                                    cmd = _CMD_QUEUE.get_nowait()
                                    act = cmd.get("action")
                                    if act == "open_tab":
                                        np = ctx.new_page()
                                        try:
                                            np.goto(cmd["url"], wait_until="domcontentloaded", timeout=60000)
                                            np.bring_to_front()
                                        except Exception:
                                            pass
                                    elif act == "sync_links":
                                        cmd["result"]["found"] = _scan_tabs_for_institution_urls(ctx)
                                        cmd["event"].set()
                                    elif act == "run_task":
                                        try:
                                            cmd["result"]["value"] = cmd["fn"](ctx)
                                        except Exception as exc:
                                            cmd["result"]["error"] = exc
                                        finally:
                                            cmd["event"].set()
                            except queue.Empty:
                                pass

                            now_t = time.monotonic()
                            if now_t - last_scan > 4.0:
                                _scan_tabs_for_institution_urls(ctx)
                                _save_session_cookies(ctx, profile_dir)
                                _ACTIVE_SESSION["open_tabs"] = [p.url for p in ctx.pages if p.url]
                                last_scan = now_t
                            try:
                                ctx.pages[0].wait_for_timeout(250)
                            except Exception:
                                break
                    finally:
                        _save_session_cookies(ctx, profile_dir)
                        try:
                            ctx.close()
                        except Exception:
                            pass
                cfg = load_config()
                cfg["onboarding"]["browser_logged_in"] = True
                save_config(cfg)
                _ACTIVE_SESSION.update(running=False, open_tabs=[], status="SAVED", message="持久化登录会话已保存。")
            except Exception as exc:
                _ACTIVE_SESSION.update(running=False, open_tabs=[], status="ERROR", message=f"启动浏览器失败：{exc}")

    threading.Thread(target=_runner, daemon=True).start()
    return {
        "started": True,
        "status": "LAUNCHING",
        "profile": str(profile_dir),
        "message": "正在打开专用持久化浏览器窗口（后续点击其他库会直接在该窗口新建标签页）。",
    }


def browser_session_status() -> dict[str, Any]:
    profile_dir = active_browser_profile()
    cfg = load_config()
    return {
        **_ACTIVE_SESSION,
        "profile": str(profile_dir),
        "profile_exists": profile_dir.exists() and any(profile_dir.iterdir()),
        "bound_db_urls": cfg.get("institution", {}).get("db_urls") or {},
        "novnc_available": Path("/usr/share/novnc").is_dir() and bool(os.getenv("DISPLAY")),
    }


def cli_init_wizard(language: str = "zh-CN") -> int:
    """Interactive terminal onboarding wizard for first-time setup."""
    from .config import LLM_PROVIDERS, set_secret
    from .llm import LLMClient

    def label(english: str, simplified_chinese: str) -> str:
        return simplified_chinese if language == "zh-CN" else english

    print(label("\n=== MedAevora Evidence · Setup wizard ===", "\n=== MedAevora Evidence V9 · 首次使用初始化向导 ==="))
    environment = check_environment()
    print(label(f"[1/4] Environment: {environment['os']} | Python {environment['python']} | Chromium ready: {environment['playwright_chromium_ok']}", f"[1/4] 系统环境: {environment['os']} | Python {environment['python']} | Chromium 就绪: {environment['playwright_chromium_ok']}"))
    print(label(f"      Workspace: {environment['workspace']}", f"      工作区目录: {environment['workspace']}"))

    cfg = load_config()
    print(label("\n[2/4] Configure an AI model provider", "\n[2/4] 配置大模型 (支持 MiniMax / DeepSeek / 通义千问 / 智谱GLM / Kimi / 豆包 / 千帆 / OpenAI)"))
    pkeys = list(LLM_PROVIDERS.keys())
    for i, pk in enumerate(pkeys, 1):
        print(f"      {i}. {LLM_PROVIDERS[pk]['label']}")
    pchoice = input(label(f"      Select model provider [1-{len(pkeys)}] (Enter keeps {cfg['llm']['provider']}): ", f"      请选择大模型平台 [1-{len(pkeys)}] (回车保留 {cfg['llm']['provider']}): ")).strip()
    if pchoice.isdigit() and 1 <= int(pchoice) <= len(pkeys):
        pid = pkeys[int(pchoice) - 1]
        cfg["llm"]["provider"] = pid
        cfg["llm"]["base_url"] = LLM_PROVIDERS[pid]["base_url"]
        cfg["llm"]["model"] = LLM_PROVIDERS[pid]["models"][0]
        save_config(cfg)
    key = input(label("      Enter API key (Enter keeps the current setting): ", "      请输入对应 API Key (回车跳过/保留现有): ")).strip()
    if key:
        kname = LLM_PROVIDERS[cfg["llm"]["provider"]]["key_name"]
        set_secret(kname, key)
        try:
            res = LLMClient().test_connection()
            print(label(f"      Connection succeeded ({res['latency_ms']} ms, model {res['model']})", f"      连通成功 ({res['latency_ms']} ms, 模型 {res['model']})"))
        except Exception as exc:
            print(label(f"      Connection test: {exc}", f"      测试提示: {exc}"))

    print(label("\n[3/4] Configure institutional access and persistent browser sign-in", "\n[3/4] 选择机构访问方式 (用于持久化浏览器登录 WebVPN / CARSI / 多数据库)"))
    preset_keys = list(INSTITUTION_PRESETS.keys())
    for i, pk in enumerate(preset_keys, 1):
        print(f"      {i}. {INSTITUTION_PRESETS[pk]['label']}")
    choice = input(label(f"      Choose an institution preset [1-{len(preset_keys)}] (Enter keeps {cfg['institution']['preset']}): ", f"      请选择编号 [1-{len(preset_keys)}] (回车保留 {cfg['institution']['preset']}): ")).strip()
    if choice.isdigit() and 1 <= int(choice) <= len(preset_keys):
        pk = preset_keys[int(choice) - 1]
        cfg = load_config()
        cfg["institution"]["preset"] = pk
        cfg["institution"]["label"] = INSTITUTION_PRESETS[pk]["label"]
        if pk == "custom":
            custom_url = input(label("      Enter your institution library, CARSI or WebVPN HTTPS entry URL: ", "      请输入贵校图书馆/CARSI/WebVPN 入口 HTTPS URL: ")).strip()
            if custom_url.startswith("https://"):
                cfg["institution"]["entry"] = custom_url
        else:
            cfg["institution"]["entry"] = INSTITUTION_PRESETS[pk]["entry"]
        save_config(cfg)

    print(label("\n[4/4] Sign in through the persistent browser", "\n[4/4] 持久化浏览器首次登录"))
    ans = input(label("      Open the persistent browser now? [Y/n]: ", "      是否立即打开持久化浏览器登录机构和多数据库？[Y/n]: ")).strip().lower()
    if ans in ("", "y", "yes"):
        from playwright.sync_api import sync_playwright
        profile_dir = active_browser_profile()
        print(label("      Sign in to your institution and databases in the browser. Close the browser when finished to save the session.", "      浏览器即将打开，请在浏览器中完成 WebVPN/CARSI 及常用数据库登录，完成后关闭浏览器窗口即可保存..."))
        with sync_playwright() as pw:
            ctx = launch_persistent_context(pw, profile_dir, headless=False)
            try:
                pg = ctx.pages[0] if ctx.pages else ctx.new_page()
                pg.goto(_write_hub_file().as_uri(), wait_until="domcontentloaded")
                while len(ctx.pages) > 0:
                    _scan_tabs_for_institution_urls(ctx)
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
        cfg["onboarding"]["completed"] = True
        save_config(cfg)
        print(label("      Browser session saved.", "      持久化登录状态已保存！"))

    print(label("\nSetup complete. Run medaevora-evidence studio serve to open the workbench.\n", "\n初始化完成！运行 `.venv/bin/python -m medaevora_evidence studio serve` 打开可视化管理平台。\n"))
    return 0
