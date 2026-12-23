"""HTTP application and legacy V9 endpoints."""
from __future__ import annotations

import asyncio
import concurrent.futures
import hashlib
import hmac
import html
import json
import mimetypes
import os
import random
import tempfile
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from ..catalog import DB
from ..settings import PRODUCT_NAME, env
from . import browser_adapters, connectors, fulltext_v9, onboarding, pipeline
from .config import (
    ALL_KEY_NAMES,
    INSTITUTION_PRESETS,
    LLM_PROVIDERS,
    load_config,
    public_config_view,
    save_config,
    set_secret,
)
from .llm import LLMClient, LLMError
from .parsers_ext import export_bibtex, parse_any_citation_file

STATIC_DIR = Path(__file__).parent / "static"
_AUTO_ALL_JOBS: dict[str, dict[str, Any]] = {}
_AUTO_ALL_CANCEL: dict[str, threading.Event] = {}
_AUTO_ALL_LOCK = threading.Lock()
_AI_SCREEN_JOBS: dict[str, dict[str, Any]] = {}
_AI_SCREEN_CANCEL: dict[str, threading.Event] = {}
_AI_SCREEN_LOCK = threading.Lock()
_OA_BATCH_JOBS: dict[str, dict[str, Any]] = {}
_OA_BATCH_CANCEL: dict[str, threading.Event] = {}
_OA_BATCH_LOCK = threading.Lock()
_AI_EXT_JOBS: dict[str, dict[str, Any]] = {}
_AI_EXT_CANCEL: dict[str, threading.Event] = {}
_AI_EXT_LOCK = threading.Lock()


class ConfigUpdate(BaseModel):
    workspace: str | None = None
    llm_provider: str | None = None
    llm_base_url: str | None = None
    llm_model: str | None = None
    minimax_base_url: str | None = None
    minimax_model: str | None = None
    institution_preset: str | None = None
    institution_entry: str | None = None
    db_channels: dict[str, str] | None = None
    secrets: dict[str, str] | None = None


class BrowserLoginReq(BaseModel):
    db: str | None = None
    url: str | None = None


class LlmModelsReq(BaseModel):
    provider: str | None = None
    base_url: str | None = None
    api_key: str | None = None


class ProjectCreateReq(BaseModel):
    id: str
    title: str = ""
    question: str = ""
    framework: str = "PICOS"
    protocol: dict[str, Any] | None = None


class ProjectRenameReq(BaseModel):
    title: str


class AiPicosReq(BaseModel):
    question: str
    framework: str = "PICOS"


class ProtocolSaveReq(BaseModel):
    title: str = ""
    question: str = ""
    protocol: dict[str, Any]
    approve_by: str | None = None


class AiQueriesReq(BaseModel):
    seed_hint: str = ""


class QueriesSaveReq(BaseModel):
    queries: dict[str, Any]
    press_notes: str = ""


class PreflightReq(BaseModel):
    query: str


class SearchRunReq(BaseModel):
    query: str
    channel: str | None = None
    max_records: int = 1000
    manual_assist: bool = False
    relax_only: bool = False


class ScreenDecisionReq(BaseModel):
    decisions: list[dict[str, Any]]


class AiScreenReq(BaseModel):
    record_keys: list[str] | None = None
    limit: int = 20


class FulltextBrowserReq(BaseModel):
    record_key: str


class AiExtractReq(BaseModel):
    record_key: str
    metric: str = "OR"
    outcome: str = ""


class ExtractionSaveReq(BaseModel):
    studies: list[dict[str, Any]]
    metric: str = "OR"
    zero_policy: str = "0.5_all_cells"
    outcome: str = ""


class AnalyzeReq(BaseModel):
    metric: str | None = None
    zero_policy: str | None = None
    outcome: str | None = None
    theme: str = "lancet"
    moderator_mode: str = "auto"


class NetworkAnalyzeReq(BaseModel):
    metric: str | None = None
    zero_policy: str | None = None
    reference_treatment: str | None = None
    lower_is_better: bool = True
    outcome: str | None = None
    theme: str = "lancet"


class MedianToMeanReq(BaseModel):
    n: int
    median: float
    q1: float | None = None
    q3: float | None = None
    min_val: float | None = None
    max_val: float | None = None


class AuthLoginReq(BaseModel):
    token: str = ""


def _is_safe_http_url(url: str, allow_local_http: bool = False) -> bool:
    u = (url or "").strip()
    p = urlsplit(u)
    if p.scheme == "https" and bool(p.hostname):
        return True
    if allow_local_http and p.scheme == "http" and (p.hostname or "").lower() in ("127.0.0.1", "localhost", "host.docker.internal"):
        return True
    return False


def _session_sig(token: str) -> str:
    return hmac.new(token.encode("utf-8"), b"metasearch-v9-session", hashlib.sha256).hexdigest()


def _is_authed(cookies: Any, headers: Any, token: str) -> bool:
    if not token:
        return True
    sig = _session_sig(token)
    c_val = str(cookies.get("metasearch_session") or "")
    if c_val and hmac.compare_digest(c_val, sig):
        return True
    auth_h = str(headers.get("authorization") or "")
    if auth_h.lower().startswith("bearer "):
        b_val = auth_h[7:].strip()
        if b_val and hmac.compare_digest(b_val, token):
            return True
    for name in ("x-medaevora-evidence-token", "x-metasearch-token"):
        header_token = str(headers.get(name) or "").strip()
        if header_token and hmac.compare_digest(header_token, token):
            return True
    return False


def create_app() -> FastAPI:
    app = FastAPI(title=PRODUCT_NAME, docs_url=None, redoc_url=None)
    access_token = env("ACCESS_TOKEN", "").strip()
    allow_remote = env("ALLOW_REMOTE", "").strip().lower() in ("1", "true", "yes") or bool(access_token)
    novnc_root = Path("/usr/share/novnc")

    @app.middleware("http")
    async def security_guard(request: Request, call_next):
        host = (request.headers.get("host") or "").split(":")[0].lower()
        if not allow_remote and host and host not in ("127.0.0.1", "localhost", "testserver"):
            return JSONResponse({"error": "Local loopback access only"}, status_code=403)
        path = request.url.path
        is_public = (
            path in ("/", "/settings", "/studio", "/api/health", "/api/auth/status", "/api/auth/login", "/api/auth/logout")
            or path.startswith("/static/")
        )
        if access_token and not is_public and not _is_authed(request.cookies, request.headers, access_token):
            return JSONResponse({"error": "AUTH_REQUIRED", "detail": "请先输入远程访问口令后继续操作"}, status_code=401)
        resp = await call_next(request)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    from ..v10.web import install_routes
    install_routes(app)

    if STATIC_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/")
    def index():
        return RedirectResponse("/studio")

    @app.get("/settings", response_class=HTMLResponse)
    def settings():
        return (STATIC_DIR / "index.html").read_text(encoding="utf-8")

    @app.get("/api/health")
    def health():
        return {"ok": True, "auth_required": bool(access_token)}

    @app.get("/api/auth/status")
    def auth_status(request: Request):
        return {"auth_required": bool(access_token), "authenticated": _is_authed(request.cookies, request.headers, access_token)}

    @app.post("/api/auth/login")
    def auth_login(body: AuthLoginReq, request: Request):
        if not access_token:
            return {"ok": True, "authenticated": True}
        cand = (body.token or "").strip()
        if not cand or not hmac.compare_digest(cand, access_token):
            raise HTTPException(401, "访问口令不正确")
        resp = JSONResponse({"ok": True, "authenticated": True})
        is_https = request.headers.get("x-forwarded-proto", "").lower() == "https" or request.url.scheme == "https"
        resp.set_cookie(
            "metasearch_session",
            _session_sig(access_token),
            max_age=86400 * 7,
            httponly=True,
            samesite="lax",
            secure=is_https,
            path="/",
        )
        return resp

    @app.post("/api/auth/logout")
    def auth_logout():
        resp = JSONResponse({"ok": True})
        resp.delete_cookie("metasearch_session", path="/")
        return resp

    @app.websocket("/vnc/websockify")
    async def vnc_websockify(ws: WebSocket):
        if access_token and not _is_authed(ws.cookies, ws.headers, access_token):
            await ws.close(code=1008)
            return
        proto_hdr = ws.headers.get("sec-websocket-protocol", "")
        subproto = "binary" if "binary" in [p.strip().lower() for p in proto_hdr.split(",")] else None
        await ws.accept(subprotocol=subproto)
        vnc_port = int(env("VNC_PORT", "5900"))
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", vnc_port)
        except OSError:
            await ws.close(code=1011)
            return

        async def _ws_to_tcp():
            try:
                while True:
                    msg = await ws.receive()
                    if msg.get("type") == "websocket.disconnect":
                        break
                    data = msg.get("bytes")
                    if data is None and msg.get("text") is not None:
                        data = msg["text"].encode("utf-8")
                    if data:
                        writer.write(data)
                        await writer.drain()
            except (WebSocketDisconnect, Exception):
                pass

        async def _tcp_to_ws():
            try:
                while True:
                    chunk = await reader.read(65536)
                    if not chunk:
                        break
                    await ws.send_bytes(chunk)
            except Exception:
                pass

        t1 = asyncio.create_task(_ws_to_tcp())
        t2 = asyncio.create_task(_tcp_to_ws())
        try:
            _, pending = await asyncio.wait([t1, t2], return_when=asyncio.FIRST_COMPLETED)
            for p in pending:
                p.cancel()
        finally:
            writer.close()
            try:
                await ws.close()
            except Exception:
                pass

    @app.get("/vnc")
    @app.get("/vnc/{subpath:path}")
    def serve_novnc(subpath: str = "vnc.html"):
        if not novnc_root.is_dir():
            raise HTTPException(404, "当前环境未启用 noVNC 远程浏览器桌面")
        rel = subpath.strip("/") or "vnc.html"
        root_resolved = novnc_root.resolve()
        target = (root_resolved / rel).resolve()
        if not target.is_relative_to(root_resolved) or not target.is_file():
            raise HTTPException(404, "noVNC 资源不存在")
        ctype, _ = mimetypes.guess_type(str(target))
        return Response(target.read_bytes(), media_type=ctype or "application/octet-stream")

    # ---------------- Setup & Onboarding ----------------
    @app.get("/api/setup/status")
    def setup_status():
        return {
            "environment": onboarding.check_environment(),
            "config": public_config_view(),
            "browser_session": onboarding.browser_session_status(),
            "databases": connectors.probe_all_databases(),
        }

    @app.post("/api/setup/config")
    def setup_config(body: ConfigUpdate):
        cfg = load_config()
        if body.workspace is not None and body.workspace.strip():
            ws = Path(body.workspace).expanduser().resolve()
            ws.mkdir(parents=True, exist_ok=True)
            cfg["workspace"] = str(ws)
        if body.llm_provider and body.llm_provider in LLM_PROVIDERS:
            cfg["llm"]["provider"] = body.llm_provider
        if body.llm_base_url:
            if not _is_safe_http_url(body.llm_base_url, allow_local_http=True):
                raise HTTPException(400, "大模型 Base URL 必须使用 https://（或本机 localhost）")
            cfg["llm"]["base_url"] = body.llm_base_url.strip()
        elif body.minimax_base_url:
            if not _is_safe_http_url(body.minimax_base_url, allow_local_http=True):
                raise HTTPException(400, "大模型 Base URL 必须使用 https://（或本机 localhost）")
            cfg["llm"]["base_url"] = body.minimax_base_url.strip()
        if body.llm_model:
            cfg["llm"]["model"] = body.llm_model.strip()
        elif body.minimax_model:
            cfg["llm"]["model"] = body.minimax_model.strip()
        if body.institution_preset and body.institution_preset in INSTITUTION_PRESETS:
            p = body.institution_preset
            cfg["institution"]["preset"] = p
            cfg["institution"]["label"] = INSTITUTION_PRESETS[p]["label"]
            if body.institution_entry:
                if not _is_safe_http_url(body.institution_entry, allow_local_http=False):
                    raise HTTPException(400, "机构入口 URL 必须以 https:// 开头")
                cfg["institution"]["entry"] = body.institution_entry.strip()
            elif p != "custom":
                cfg["institution"]["entry"] = INSTITUTION_PRESETS[p]["entry"]
        elif body.institution_entry:
            if not _is_safe_http_url(body.institution_entry, allow_local_http=False):
                raise HTTPException(400, "机构入口 URL 必须以 https:// 开头")
            cfg["institution"]["entry"] = body.institution_entry.strip()
        if body.db_channels:
            for k, v in body.db_channels.items():
                if k in DB and v in ("api", "browser", "import"):
                    cfg["db_channels"][k] = v
        save_config(cfg)
        if body.secrets:
            for k, v in body.secrets.items():
                if k in ALL_KEY_NAMES and v is not None and v.strip() and "..." not in v:
                    set_secret(k, v)
        return {"ok": True, "config": public_config_view(), "databases": connectors.probe_all_databases()}

    @app.post("/api/setup/test-llm")
    @app.post("/api/setup/test-minimax")
    def test_minimax():
        try:
            return LLMClient().test_connection()
        except LLMError as exc:
            raise HTTPException(400, str(exc)) from None

    @app.post("/api/setup/llm-models")
    def fetch_llm_models(body: LlmModelsReq):
        if body.base_url and body.base_url.strip():
            if not _is_safe_http_url(body.base_url.strip(), allow_local_http=True):
                raise HTTPException(400, "大模型 Base URL 必须使用 https://（或本机 localhost）")
        return LLMClient.list_models(
            provider=body.provider,
            base_url=body.base_url,
            api_key=body.api_key,
        )

    @app.post("/api/setup/test-db-apis")
    def test_db_apis():
        return {"results": connectors.test_db_api_keys()}

    @app.post("/api/setup/browser-login")
    def browser_login(body: BrowserLoginReq):
        if body.url and not _is_safe_http_url(body.url, allow_local_http=False):
            raise HTTPException(400, "仅允许在持久化浏览器中打开 https:// 网址")
        return onboarding.launch_persistent_login(target_url=body.url, db=body.db)

    @app.post("/api/setup/sync-institution-links")
    def sync_inst_links():
        return onboarding.sync_institution_links()

    @app.get("/api/setup/browser-status")
    def browser_status():
        return onboarding.browser_session_status()

    # ---------------- Projects & Protocol ----------------
    @app.get("/api/projects")
    def list_projects():
        return {"projects": pipeline.list_projects()}

    @app.post("/api/projects")
    def create_project(body: ProjectCreateReq):
        try:
            return pipeline.create_project(body.id, body.title, body.question, body.framework, body.protocol)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None

    @app.get("/api/projects/{project_id}")
    def get_project(project_id: str):
        try:
            return pipeline.get_project_detail(project_id)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from None

    @app.patch("/api/projects/{project_id}")
    def rename_project(project_id: str, body: ProjectRenameReq):
        try:
            return pipeline.rename_project(project_id, body.title)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None

    @app.delete("/api/projects/{project_id}")
    def delete_project(project_id: str):
        try:
            if project_id in _AUTO_ALL_CANCEL:
                _AUTO_ALL_CANCEL[project_id].set()
            if project_id in _AI_SCREEN_CANCEL:
                _AI_SCREEN_CANCEL[project_id].set()
            if project_id in _OA_BATCH_CANCEL:
                _OA_BATCH_CANCEL[project_id].set()
            if project_id in _AI_EXT_CANCEL:
                _AI_EXT_CANCEL[project_id].set()
            browser_adapters.cancel_project_jobs(project_id)
            _AUTO_ALL_JOBS.pop(project_id, None)
            _AI_SCREEN_JOBS.pop(project_id, None)
            _OA_BATCH_JOBS.pop(project_id, None)
            _AI_EXT_JOBS.pop(project_id, None)
            return pipeline.delete_project(project_id)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None

    @app.post("/api/projects/{project_id}/ai-picos")
    def ai_picos(project_id: str, body: AiPicosReq):
        try:
            pipeline._proj_dir(project_id)
            return LLMClient().generate_picos(body.question, body.framework)
        except (ValueError, LLMError) as exc:
            raise HTTPException(400, str(exc)) from None

    @app.post("/api/projects/{project_id}/protocol")
    def save_protocol(project_id: str, body: ProtocolSaveReq):
        try:
            return pipeline.save_protocol(project_id, body.title, body.question, body.protocol, body.approve_by)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None

    # ---------------- 10-DB Query Studio ----------------
    @app.post("/api/projects/{project_id}/ai-queries")
    def ai_queries(project_id: str, body: AiQueriesReq):
        try:
            detail = pipeline.get_project_detail(project_id)
            proto = detail["project"].get("protocol") or {}
            res = LLMClient().generate_10db_queries(proto, body.seed_hint)
            queries = res.get("queries") or {}
            press = res.get("press_notes") or ""
            pipeline.save_queries(project_id, queries, press)
            return res
        except (ValueError, LLMError) as exc:
            raise HTTPException(400, str(exc)) from None

    @app.post("/api/projects/{project_id}/queries")
    def save_queries(project_id: str, body: QueriesSaveReq):
        try:
            return pipeline.save_queries(project_id, body.queries, body.press_notes)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None

    @app.post("/api/projects/{project_id}/preflight/pubmed")
    def pubmed_preflight(project_id: str, body: PreflightReq):
        try:
            pipeline._proj_dir(project_id)
            res = connectors.pubmed_preflight(body.query)
            pipeline.save_queries(project_id, {"pubmed": {"query": body.query, "preflight_hits": res["hits"], "query_translation": res["query_translation"]}})
            return res
        except Exception as exc:
            raise HTTPException(400, str(exc)) from None

    # ---------------- 10-DB Search & Citation Import ----------------
    @app.post("/api/projects/{project_id}/search/{db}")
    def run_search(project_id: str, db: str, body: SearchRunReq):
        try:
            p = pipeline._proj_dir(project_id)
            cfg = load_config()
            ch = body.channel or cfg.get("db_channels", {}).get(db) or ("api" if db in ("pubmed", "openalex", "europepmc", "clinicaltrials") else "browser")
            if body.query.strip():
                pipeline.save_queries(project_id, {db: {"query": body.query}})

            if ch == "api":
                eff_query = body.query.strip()
                used_manual_relax = False
                manual_relax_reason = ""
                if body.relax_only and eff_query:
                    cands = connectors._relax_query_candidates(eff_query)
                    if cands:
                        cand = cands[-1]
                        eff_query = cand[0] if isinstance(cand, (tuple, list)) else str(cand.get("query", eff_query))
                        manual_relax_reason = cand[1] if isinstance(cand, (tuple, list)) and len(cand) > 1 else ""
                        used_manual_relax = True
                if db == "pubmed":
                    res = connectors.search_pubmed(eff_query, max_records=body.max_records)
                elif db == "openalex":
                    res = connectors.search_openalex(eff_query, max_records=body.max_records)
                elif db == "europepmc":
                    res = connectors.search_europepmc(eff_query, max_records=body.max_records)
                elif db == "crossref":
                    res = connectors.search_crossref(eff_query, max_records=body.max_records)
                elif db == "scopus":
                    res = connectors.search_scopus_api(eff_query, max_records=body.max_records)
                elif db == "wos":
                    res = connectors.search_wos_api(eff_query, max_records=body.max_records)
                elif db == "embase":
                    res = connectors.search_embase_api(eff_query, max_records=body.max_records)
                elif db == "clinicaltrials":
                    res = connectors.search_clinicaltrials(eff_query, max_records=body.max_records)
                else:
                    raise HTTPException(400, f"{db} 没有公开直连 API，请切换到「持久化浏览器」或「导入导出文件」。")
                if used_manual_relax:
                    res["broadened"] = True
                    res["used_query"] = eff_query
                    res["relax_reason"] = res.get("relax_reason") or manual_relax_reason or "用户触发 P+I 放宽补检"
                saved = pipeline.save_source_records(project_id, db, res["records"], hits=res["hits"], channel="api", extra_meta=res)
                return {"mode": "api", **saved}

            if db not in browser_adapters.BROWSER_ADAPTERS:
                raise HTTPException(400, f"{db} 不支持浏览器检索")

            def _on_imported(target_db, recs, hits=None, fname=None):
                pipeline.save_source_records(
                    project_id,
                    target_db,
                    recs,
                    hits=hits,
                    channel="browser",
                    filename=fname,
                    append=bool(body.manual_assist),
                )

            job = browser_adapters.launch_browser_search(p, db, body.query, max_records=body.max_records, on_imported=_on_imported, manual_assist=body.manual_assist)
            return {"mode": "browser", **job}
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(400, str(exc)) from None

    @app.post("/api/projects/{project_id}/auto-search-all")
    def auto_search_all(project_id: str):
        p = pipeline._proj_dir(project_id)
        detail = pipeline.get_project_detail(project_id)
        qs = detail.get("queries") or {}
        with _AUTO_ALL_LOCK:
            cur = _AUTO_ALL_JOBS.get(project_id)
            if cur and cur.get("status") == "RUNNING":
                return cur
            cancel_ev = threading.Event()
            _AUTO_ALL_CANCEL[project_id] = cancel_ev
            _AUTO_ALL_JOBS[project_id] = {"status": "RUNNING", "steps": [], "done": 0, "total": 15, "current_db": "", "message": "正在启动全自动多库检索流水线..."}

        def _worker():
            try:
                cfg = load_config()
                channels = cfg.get("db_channels", {})
                steps: list[dict[str, Any]] = []
                fallback_needed = False

                def _log(db: str, st: str, detail_msg: str, recovery: str = ""):
                    steps.append({"db": db, "status": st, "detail": detail_msg, "recovery": recovery})
                    with _AUTO_ALL_LOCK:
                        _AUTO_ALL_JOBS[project_id]["steps"] = list(steps)
                        _AUTO_ALL_JOBS[project_id]["done"] = len(steps)
                        _AUTO_ALL_JOBS[project_id]["current_db"] = db
                        _AUTO_ALL_JOBS[project_id]["message"] = f"[{db}] {detail_msg}"

                # 1. Free Open APIs first (PubMed, OpenAlex, Europe PMC, ClinicalTrials.gov)
                pm_q = (qs.get("pubmed") or {}).get("query") or ""
                oa_q = (qs.get("openalex") or {}).get("query") or pm_q
                ep_q = (qs.get("europepmc") or {}).get("query") or oa_q or pm_q
                ct_q = (qs.get("clinicaltrials") or {}).get("query") or oa_q or pm_q
                for api_db, fn, q_str, lim in (
                    ("pubmed", connectors.search_pubmed, pm_q, 1500),
                    ("openalex", connectors.search_openalex, oa_q, 600),
                    ("europepmc", connectors.search_europepmc, ep_q, 600),
                    ("clinicaltrials", connectors.search_clinicaltrials, ct_q, 600),
                ):
                    if cancel_ev.is_set():
                        break
                    with _AUTO_ALL_LOCK:
                        _AUTO_ALL_JOBS[project_id]["current_db"] = api_db
                        _AUTO_ALL_JOBS[project_id]["message"] = f"正在检索开放接口：{api_db}..."
                    if not q_str.strip():
                        _log(api_db, "SKIPPED", "未填写检索式")
                        continue

                    def _on_api_prog(cur_cnt: int, tot_hits: int | None, _db: str = api_db) -> None:
                        with _AUTO_ALL_LOCK:
                            _AUTO_ALL_JOBS[project_id]["message"] = f"正在检索开放接口：{_db}（已拉取 {cur_cnt} 篇，总命中 {tot_hits if tot_hits is not None else '—'}）..."

                    try:
                        res = fn(q_str, max_records=lim, on_progress=_on_api_prog, cancel_ev=cancel_ev)
                        if cancel_ev.is_set():
                            if res.get("records"):
                                pipeline.save_source_records(project_id, api_db, res["records"], hits=res["hits"], channel="api", extra_meta=res)
                            _log(api_db, "CANCELLED", f"已中断（中断前已保留 {len(res.get('records') or [])} 篇）")
                            break
                        pipeline.save_source_records(project_id, api_db, res["records"], hits=res["hits"], channel="api", extra_meta=res)
                        relax_note = f"（原命中 {res.get('original_hits', 0)} → 已自动放宽为 P+I 召回）" if res.get("broadened") else ""
                        _log(api_db, "SUCCESS", f"API 获取 {len(res['records'])} 篇（总命中 {res['hits']}）{relax_note}")
                    except Exception as exc:
                        if cancel_ev.is_set():
                            _log(api_db, "CANCELLED", "已被用户中断")
                            break
                        fallback_needed = True
                        _log(api_db, "FAILED", str(exc), "请检查网络或简化检索式")

                # 2. Browser / Hybrid DBs with polite anti-bot pacing & WebVPN short-circuiting for campus-only DBs
                browser_order = ("cochrane", "epistemonikos", "chictr", "embase", "wos", "scopus", "cnki", "wanfang", "vip", "sinomed", "yiigle")
                webvpn_gated = {"embase", "wos", "scopus"}
                webvpn_login_blocked = False
                for db in browser_order:
                    if cancel_ev.is_set():
                        break
                    with _AUTO_ALL_LOCK:
                        _AUTO_ALL_JOBS[project_id]["current_db"] = db
                        _AUTO_ALL_JOBS[project_id]["message"] = f"正在通过浏览器检索：{db}..."
                    q_str = (qs.get(db) or {}).get("query") or ""
                    if not q_str.strip():
                        _log(db, "SKIPPED", "未填写检索式")
                        continue
                    ch = channels.get(db, "browser")
                    if ch == "api" and db in ("embase", "wos", "scopus"):
                        try:
                            fn = {"embase": connectors.search_embase_api, "wos": connectors.search_wos_api, "scopus": connectors.search_scopus_api}[db]
                            res = fn(q_str, max_records=1000)
                            pipeline.save_source_records(project_id, db, res["records"], hits=res["hits"], channel="api")
                            _log(db, "SUCCESS", f"API 获取 {len(res['records'])} 篇")
                            continue
                        except Exception as exc:
                            _log(db, "API_FALLBACK_BROWSER", f"API不可用({exc})，切换持久化浏览器")

                    tip = (browser_adapters.BROWSER_ADAPTERS.get(db) or {}).get("recovery", "")
                    if webvpn_login_blocked and db in webvpn_gated:
                        fallback_needed = True
                        _log(
                            db,
                            "NEEDS_WEBVPN_LOGIN",
                            "兰大 WebVPN 尚未登录（为避免重复打开 WebVPN 登录页，已跳过该校内代理库）。请先在步骤 1 登录 WebVPN 后重跑。",
                            tip,
                        )
                        continue

                    # Interruptible cooldown between browser websites
                    if cancel_ev.wait(timeout=random.uniform(1.8, 3.0)):
                        break
                    try:
                        res = browser_adapters.run_browser_search_sync(
                            p,
                            db,
                            q_str,
                            max_records=200,
                            wait_login_sec=10,
                            on_imported=lambda tdb, recs, hits=None, fname=None: pipeline.save_source_records(
                                project_id, tdb, recs, hits=hits, channel="browser", filename=fname, append=False
                            ),
                        )
                        if res.get("status") == "CANCELLED" or cancel_ev.is_set():
                            _log(db, "CANCELLED", res.get("message", "已被用户中断并关闭浏览器标签页"), tip)
                            break
                        if res.get("count", 0) > 0:
                            _log(db, "SUCCESS", res.get("message", f"自动采集 {res['count']} 篇"))
                        else:
                            fallback_needed = True
                            if res.get("needs_webvpn_login"):
                                webvpn_login_blocked = True
                            _log(db, res.get("status", "NEEDS_FALLBACK"), res.get("message", "未自动获取到记录"), tip)
                    except Exception as exc:
                        fallback_needed = True
                        _log(db, "FAILED", str(exc), tip)

                # 3. Crossref automated fallback supplement if any DB failed/blocked
                cr_q = (qs.get("crossref") or {}).get("query") or oa_q or pm_q
                if not cancel_ev.is_set() and fallback_needed and cr_q.strip():
                    try:
                        cr = connectors.search_crossref(cr_q, max_records=150, cancel_ev=cancel_ev)
                        pipeline.save_source_records(project_id, "crossref", cr["records"], hits=cr["hits"], channel="api-fallback")
                        _log("crossref", "FALLBACK_SUCCESS", f"已自动通过 Crossref 补充检索 {len(cr['records'])} 篇")
                    except Exception as exc:
                        _log("crossref", "FAILED", str(exc), "Crossref 公共限流，OpenAlex 与 Europe PMC 已提供替代覆盖")

                with _AUTO_ALL_LOCK:
                    if cancel_ev.is_set():
                        _AUTO_ALL_JOBS[project_id]["status"] = "CANCELLED"
                        _AUTO_ALL_JOBS[project_id]["message"] = "已人工中断检索并关闭相关浏览器标签页，中断前已完成库的结果已保留。"
                    else:
                        _AUTO_ALL_JOBS[project_id]["status"] = "DONE"
                        _AUTO_ALL_JOBS[project_id]["message"] = "全自动多库检索已完成！对未自动采集成功的站点，可查看下方「解决方案」或点击该库「手动接管捕获」。"
            except Exception as exc:
                with _AUTO_ALL_LOCK:
                    _AUTO_ALL_JOBS[project_id]["status"] = "ERROR"
                    _AUTO_ALL_JOBS[project_id]["message"] = f"全自动检索异常中止：{exc}"

        threading.Thread(target=_worker, daemon=True).start()
        return {"started": True, **_AUTO_ALL_JOBS[project_id]}

    @app.post("/api/projects/{project_id}/auto-search-cancel")
    def cancel_auto_search(project_id: str):
        if project_id in _AUTO_ALL_CANCEL:
            _AUTO_ALL_CANCEL[project_id].set()
        n = browser_adapters.cancel_project_jobs(project_id)
        with _AUTO_ALL_LOCK:
            if project_id in _AUTO_ALL_JOBS and _AUTO_ALL_JOBS[project_id].get("status") == "RUNNING":
                _AUTO_ALL_JOBS[project_id]["message"] = "正在中断检索并关闭活跃浏览器页面..."
        return {"cancelled": True, "browser_jobs_cancelled": n}

    @app.get("/api/projects/{project_id}/auto-search-status")
    def auto_search_status(project_id: str):
        with _AUTO_ALL_LOCK:
            return dict(_AUTO_ALL_JOBS.get(project_id, {"status": "IDLE", "steps": []}))

    @app.get("/api/projects/{project_id}/browser-job/{db}")
    def browser_job(project_id: str, db: str):
        p = pipeline._proj_dir(project_id)
        return browser_adapters.get_browser_job_status(f"{p.name}:{db}")

    @app.post("/api/projects/{project_id}/browser-job/{db}/cancel")
    def cancel_browser_job_api(project_id: str, db: str):
        p = pipeline._proj_dir(project_id)
        return browser_adapters.cancel_browser_job(f"{p.name}:{db}")

    @app.post("/api/jobs/cancel-all")
    def cancel_all_jobs(project_id: str | None = None):
        for ev in _AUTO_ALL_CANCEL.values():
            ev.set()
        for ev in _AI_SCREEN_CANCEL.values():
            ev.set()
        for ev in _OA_BATCH_CANCEL.values():
            ev.set()
        for ev in _AI_EXT_CANCEL.values():
            ev.set()
        if project_id:
            browser_adapters.cancel_project_jobs(project_id)
        else:
            for k in list(browser_adapters._ACTIVE_JOBS.keys()):
                browser_adapters.cancel_browser_job(k)
        return {"ok": True, "message": "已发出全部后台任务中断与资源释放指令。"}

    @app.post("/api/projects/{project_id}/import/{db}")
    async def import_citations(project_id: str, db: str, file: UploadFile = File(...), append: bool = Form(True)):
        if db not in pipeline.ALL_SOURCES:
            raise HTTPException(400, f"不支持的数据库标识：{db}")
        try:
            p = pipeline._proj_dir(project_id)
            imp_dir = p / "imports" / db
            imp_dir.mkdir(parents=True, exist_ok=True)
            fname = Path(file.filename or "upload.ris").name
            dest = imp_dir / fname
            content = await file.read()
            dest.write_bytes(content)
            recs = parse_any_citation_file(dest, db=db)
            saved = pipeline.save_source_records(project_id, db, recs, channel="import", filename=fname, append=append)
            return {"ok": True, "filename": fname, **saved}
        except Exception as exc:
            raise HTTPException(400, str(exc)) from None

    @app.get("/api/projects/{project_id}/export-citations")
    def export_citations(project_id: str, fmt: str = "ris"):
        p = pipeline._proj_dir(project_id)
        detail = pipeline.get_project_detail(project_id)
        recs = detail.get("unique_records") or []
        if not recs:
            raise HTTPException(400, "暂无可导出的去重后文献")
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp) / f"{project_id}.{fmt}"
            if fmt == "bib":
                export_bibtex(recs, tpath)
                media = "application/x-bibtex"
            elif fmt == "csv":
                from ..core import csv_write
                fields = ["record_key", "source_databases", "title", "authors", "year", "journal", "doi", "pmid", "abstract"]
                csv_write(tpath, recs, fields)
                media = "text/csv"
            else:
                from ..core import ris_write
                ris_write(tpath, recs)
                media = "application/x-research-info-systems"
            return Response(tpath.read_bytes(), media_type=media, headers={"Content-Disposition": f'attachment; filename="{project_id}.{fmt}"'})

    # ---------------- Deduplication ----------------
    @app.post("/api/projects/{project_id}/dedup")
    def run_dedup(project_id: str):
        try:
            return pipeline.deduplicate_project(project_id)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None

    # ---------------- AI + Human Screening & PRISMA ----------------
    @app.post("/api/projects/{project_id}/ai-screen/start")
    def ai_screen_start(project_id: str, body: AiScreenReq):
        try:
            detail = pipeline.get_project_detail(project_id)
            recs = detail.get("unique_records") or []
            if not recs:
                raise HTTPException(400, "请先执行「去重合并」生成唯一题录列表。")
            client = LLMClient()
            if body.record_keys:
                key_set = set(body.record_keys)
                targets = [r for r in recs if r["record_key"] in key_set]
            else:
                ai_done = set((detail.get("screening") or {}).get("ai_predictions", {}).keys())
                remaining = [r for r in recs if r["record_key"] not in ai_done]
                targets = remaining if body.limit <= 0 else remaining[: min(body.limit, 5000)]

            with _AI_SCREEN_LOCK:
                cur = _AI_SCREEN_JOBS.get(project_id)
                if cur and cur.get("status") == "RUNNING":
                    return cur
                if not targets:
                    return {"started": False, "status": "DONE", "done": 0, "total": 0, "message": "所有去重文献均已完成 AI 初筛！"}
                cancel_ev = threading.Event()
                _AI_SCREEN_CANCEL[project_id] = cancel_ev
                _AI_SCREEN_JOBS[project_id] = {
                    "started": True,
                    "status": "RUNNING",
                    "done": 0,
                    "total": len(targets),
                    "include": 0,
                    "exclude": 0,
                    "uncertain": 0,
                    "errors": 0,
                    "message": f"正在并发启动 AI 批量初筛（共 {len(targets)} 篇，每 15 篇一组实时入库）...",
                }

            proto = detail["project"].get("protocol") or {}
            chunks = [targets[i : i + 15] for i in range(0, len(targets), 15)]

            def _screen_worker():
                try:
                    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
                        it = iter(chunks)
                        in_flight: dict[concurrent.futures.Future, list[dict[str, Any]]] = {}

                        def _fill():
                            while len(in_flight) < 3 and not cancel_ev.is_set():
                                try:
                                    ch_recs = next(it)
                                except StopIteration:
                                    break
                                in_flight[pool.submit(client.screen_batch, proto, ch_recs)] = ch_recs

                        _fill()
                        while in_flight:
                            done_futs, _ = concurrent.futures.wait(list(in_flight.keys()), return_when=concurrent.futures.FIRST_COMPLETED)
                            for fut in done_futs:
                                ch_recs = in_flight.pop(fut)
                                try:
                                    preds = fut.result()
                                    if preds:
                                        pipeline.save_screening_decision(project_id, preds, is_ai=True)
                                    inc = sum(1 for x in preds if x["decision"] == "include")
                                    exc_c = sum(1 for x in preds if x["decision"] == "exclude")
                                    unc = sum(1 for x in preds if x["decision"] == "uncertain")
                                    with _AI_SCREEN_LOCK:
                                        st = _AI_SCREEN_JOBS[project_id]
                                        st["done"] += len(preds)
                                        st["include"] += inc
                                        st["exclude"] += exc_c
                                        st["uncertain"] += unc
                                        st["message"] = f"AI 初筛进度 {st['done']} / {st['total']} 篇（推荐纳入 {st['include']} · 待定 {st['uncertain']} · 建议排除 {st['exclude']}）..."
                                except Exception:
                                    with _AI_SCREEN_LOCK:
                                        _AI_SCREEN_JOBS[project_id]["errors"] += len(ch_recs)
                            if cancel_ev.is_set():
                                for f_rem in in_flight:
                                    f_rem.cancel()
                                break
                            _fill()
                    with _AI_SCREEN_LOCK:
                        st = _AI_SCREEN_JOBS[project_id]
                        st["status"] = "CANCELLED" if cancel_ev.is_set() else "DONE"
                        st["message"] = (
                            f"已中断 AI 初筛（已保存此前完成的 {st['done']} / {st['total']} 篇预测结果）。"
                            if cancel_ev.is_set()
                            else f"AI 初筛完成：共预测 {st['done']} 篇（推荐纳入 {st['include']} · 待定 {st['uncertain']} · 建议排除 {st['exclude']}）！"
                        )
                except Exception as exc:
                    with _AI_SCREEN_LOCK:
                        _AI_SCREEN_JOBS[project_id]["status"] = "ERROR"
                        _AI_SCREEN_JOBS[project_id]["message"] = f"AI 初筛中断或失败：{exc}"

            threading.Thread(target=_screen_worker, daemon=True).start()
            return dict(_AI_SCREEN_JOBS[project_id])
        except (ValueError, LLMError) as exc:
            raise HTTPException(400, str(exc)) from None

    @app.get("/api/projects/{project_id}/ai-screen/status")
    def ai_screen_status(project_id: str):
        with _AI_SCREEN_LOCK:
            return dict(_AI_SCREEN_JOBS.get(project_id, {"status": "IDLE", "done": 0, "total": 0}))

    @app.post("/api/projects/{project_id}/ai-screen/cancel")
    def ai_screen_cancel(project_id: str):
        if project_id in _AI_SCREEN_CANCEL:
            _AI_SCREEN_CANCEL[project_id].set()
        with _AI_SCREEN_LOCK:
            if project_id in _AI_SCREEN_JOBS and _AI_SCREEN_JOBS[project_id].get("status") == "RUNNING":
                _AI_SCREEN_JOBS[project_id]["message"] = "正在等待当前批次入库并中断 AI 初筛..."
        return {"cancelled": True}

    @app.post("/api/projects/{project_id}/ai-screen")
    def ai_screen(project_id: str, body: AiScreenReq):
        try:
            detail = pipeline.get_project_detail(project_id)
            recs = detail.get("unique_records") or []
            if not recs:
                raise HTTPException(400, "请先执行「去重合并」生成唯一题录列表。")
            if body.record_keys:
                key_set = set(body.record_keys)
                batch = [r for r in recs if r["record_key"] in key_set]
            else:
                ai_done = set((detail.get("screening") or {}).get("ai_predictions", {}).keys())
                batch = [r for r in recs if r["record_key"] not in ai_done][: max(1, min(body.limit, 30))]
            if not batch:
                return {"processed": 0, "message": "所有去重文献均已完成 AI 初筛。"}
            client = LLMClient()
            preds: list[dict[str, Any]] = []
            for i in range(0, len(batch), 10):
                preds.extend(client.screen_batch(detail["project"].get("protocol") or {}, batch[i : i + 10]))
            prisma = pipeline.save_screening_decision(project_id, preds, is_ai=True)
            return {"processed": len(preds), "predictions": preds, "prisma": prisma}
        except (ValueError, LLMError) as exc:
            raise HTTPException(400, str(exc)) from None

    @app.post("/api/projects/{project_id}/screen")
    def human_screen(project_id: str, body: ScreenDecisionReq):
        try:
            prisma = pipeline.save_screening_decision(project_id, body.decisions, is_ai=False)
            return {"ok": True, "prisma": prisma}
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None

    @app.get("/api/projects/{project_id}/prisma-svg")
    def get_prisma_svg(project_id: str):
        p = pipeline._proj_dir(project_id)
        return Response(pipeline.prisma_svg(pipeline.compute_prisma(p)), media_type="image/svg+xml")

    # ---------------- Full-Text Acquisition ----------------
    @app.post("/api/projects/{project_id}/fulltext/oa-batch/start")
    def fulltext_oa_batch_start(project_id: str):
        p = pipeline._proj_dir(project_id)
        detail = pipeline.get_project_detail(project_id)
        decs = (detail.get("screening") or {}).get("decisions", {})
        by_key = {r["record_key"]: r for r in detail.get("unique_records") or []}
        ft_done = set(((detail.get("screening") or {}).get("fulltext_status") or {}).keys())
        targets = [by_key[k] for k, v in decs.items() if v.get("decision") == "include" and k in by_key and k not in ft_done]
        if not targets:
            return {"started": False, "status": "DONE", "done": 0, "total": 0, "found": 0, "message": "暂无待获取的纳入文献（或均已下载）。"}

        with _OA_BATCH_LOCK:
            cur = _OA_BATCH_JOBS.get(project_id)
            if cur and cur.get("status") == "RUNNING":
                return cur
            cancel_ev = threading.Event()
            _OA_BATCH_CANCEL[project_id] = cancel_ev
            _OA_BATCH_JOBS[project_id] = {
                "started": True,
                "status": "RUNNING",
                "done": 0,
                "total": len(targets),
                "found": 0,
                "found_keys": [],
                "last_found_title": "",
                "message": f"开始获取 {len(targets)} 篇纳入研究开放全文...",
            }

        def _oa_worker():
            for rec in targets:
                if cancel_ev.is_set():
                    break
                try:
                    res = fulltext_v9.fetch_oa_fulltext(p, rec)
                    if res["status"] == "AVAILABLE":
                        pipeline.save_fulltext_record(project_id, rec["record_key"], res["file"], res.get("source", "OA"))
                        with _OA_BATCH_LOCK:
                            st_ok = _OA_BATCH_JOBS[project_id]
                            st_ok["found"] += 1
                            st_ok.setdefault("found_keys", []).append(rec["record_key"])
                            st_ok["last_found_title"] = (rec.get("title") or "")[:60]
                except Exception:
                    pass
                with _OA_BATCH_LOCK:
                    st = _OA_BATCH_JOBS[project_id]
                    st["done"] += 1
                    latest_hint = f" · 最新：{st['last_found_title']}" if st.get("last_found_title") else ""
                    st["message"] = f"OA 全文检索 {st['done']} / {st['total']}（已成功下载 {st['found']} 篇{latest_hint}）..."
            with _OA_BATCH_LOCK:
                st = _OA_BATCH_JOBS[project_id]
                st["status"] = "CANCELLED" if cancel_ev.is_set() else "DONE"
                st["message"] = f"{'已中断' if cancel_ev.is_set() else 'OA 全文批量获取完成'}：已处理 {st['done']} / {st['total']}，新下载 {st['found']} 篇。"

        threading.Thread(target=_oa_worker, daemon=True).start()
        return dict(_OA_BATCH_JOBS[project_id])

    @app.get("/api/projects/{project_id}/fulltext/oa-batch/status")
    def fulltext_oa_batch_status(project_id: str):
        with _OA_BATCH_LOCK:
            return dict(_OA_BATCH_JOBS.get(project_id, {"status": "IDLE", "done": 0, "total": 0}))

    @app.post("/api/projects/{project_id}/fulltext/oa-batch/cancel")
    def fulltext_oa_batch_cancel(project_id: str):
        if project_id in _OA_BATCH_CANCEL:
            _OA_BATCH_CANCEL[project_id].set()
        return {"cancelled": True}

    @app.post("/api/projects/{project_id}/fulltext/oa-batch")
    def fulltext_oa_batch(project_id: str):
        p = pipeline._proj_dir(project_id)
        detail = pipeline.get_project_detail(project_id)
        decs = (detail.get("screening") or {}).get("decisions", {})
        by_key = {r["record_key"]: r for r in detail.get("unique_records") or []}
        targets = [by_key[k] for k, v in decs.items() if v.get("decision") == "include" and k in by_key]
        if not targets:
            raise HTTPException(400, "暂无纳入全文待获取的文献（请先在筛选工作台标记「纳入」）。")
        results = []
        for rec in targets[:30]:
            res = fulltext_v9.fetch_oa_fulltext(p, rec)
            if res["status"] == "AVAILABLE":
                pipeline.save_fulltext_record(project_id, rec["record_key"], res["file"], res.get("source", "OA"))
            results.append(res)
        return {"processed": len(results), "results": results, "prisma": pipeline.compute_prisma(p)}

    @app.post("/api/projects/{project_id}/fulltext/browser")
    def fulltext_browser(project_id: str, body: FulltextBrowserReq):
        p = pipeline._proj_dir(project_id)
        detail = pipeline.get_project_detail(project_id)
        rec = next((r for r in detail.get("unique_records") or [] if r["record_key"] == body.record_key), None)
        if not rec:
            raise HTTPException(404, "未找到该文献记录")
        return fulltext_v9.launch_browser_fulltext(
            p,
            rec,
            on_saved=lambda rk, fname, src: pipeline.save_fulltext_record(project_id, rk, fname, src),
        )

    @app.get("/api/projects/{project_id}/fulltext/browser-status")
    def fulltext_browser_status(project_id: str, record_key: str):
        p = pipeline._proj_dir(project_id)
        return fulltext_v9.fulltext_job_status(p, record_key)

    @app.post("/api/projects/{project_id}/fulltext/upload")
    async def fulltext_upload(project_id: str, record_key: str = Form(...), file: UploadFile = File(...)):
        p = pipeline._proj_dir(project_id)
        ft_dir = fulltext_v9.fulltext_dir(p)
        key_id = fulltext_v9.safe_key(record_key)
        content = await file.read()
        if content[:5] != b"%PDF-":
            raise HTTPException(400, "上传的文件不是有效 PDF（文件头不是 %PDF-）。")
        dest = ft_dir / f"{key_id}.pdf"
        dest.write_bytes(content)
        pipeline.save_fulltext_record(project_id, record_key, dest.name, "manual-upload")
        return {"ok": True, "file": dest.name, "prisma": pipeline.compute_prisma(p)}

    @app.post("/api/projects/{project_id}/fulltext/batch-upload")
    async def fulltext_batch_upload(project_id: str, files: list[UploadFile] = File(...)):
        try:
            items = []
            for f in files:
                items.append({"filename": f.filename or "paper.pdf", "content": await f.read()})
            return pipeline.import_manual_pdf_records(project_id, items)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None

    @app.post("/api/projects/{project_id}/tools/median-to-mean")
    def convert_median_to_mean(project_id: str, body: MedianToMeanReq):
        from . import advanced_meta
        pipeline._proj_dir(project_id)
        try:
            return advanced_meta.convert_median_iqr_to_mean_sd(
                n=body.n,
                median=body.median,
                q1=body.q1,
                q3=body.q3,
                min_val=body.min_val,
                max_val=body.max_val,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None

    @app.get("/api/projects/{project_id}/fulltext/file/{filename}")
    def fulltext_file(project_id: str, filename: str):
        p = pipeline._proj_dir(project_id)
        safe_name = Path(filename).name
        target = fulltext_v9.fulltext_dir(p) / safe_name
        if not target.is_file():
            raise HTTPException(404, "全文文件不存在")
        return FileResponse(str(target))

    @app.get("/api/projects/{project_id}/fulltext/preview")
    def fulltext_preview(project_id: str, record_key: str):
        p = pipeline._proj_dir(project_id)
        detail = pipeline.get_project_detail(project_id)
        rec = next((r for r in detail.get("unique_records") or [] if r["record_key"] == record_key), None)
        if not rec:
            raise HTTPException(404, "未找到文献记录")
        ft_info = ((detail.get("screening") or {}).get("fulltext_status") or {}).get(record_key)
        text = ""
        if ft_info:
            text = fulltext_v9.extract_text_from_file(fulltext_v9.fulltext_dir(p) / ft_info["file"])
        return {
            "record_key": record_key,
            "title": rec.get("title") or "",
            "has_fulltext": bool(ft_info and text.strip()),
            "source": (ft_info or {}).get("source", ""),
            "file": (ft_info or {}).get("file", ""),
            "chars": len(text),
            "text_preview": (text[:12000] if text.strip() else f"Title: {rec.get('title','')}\nAbstract: {rec.get('abstract','') or '（暂无摘要，建议先通过 OA / 机构浏览器或本地上传补全 PDF 全文）'}"),
        }

    # ---------------- AI Data Extraction & Meta-Analysis ----------------
    def _extract_one_study(p: Path, detail: dict[str, Any], rec: dict[str, Any], metric: str, outcome: str, client: LLMClient) -> dict[str, Any]:
        rk = rec["record_key"]
        ft_info = ((detail.get("screening") or {}).get("fulltext_status") or {}).get(rk)
        ft_text = ""
        likely_scanned = False
        if ft_info:
            fpath = fulltext_v9.fulltext_dir(p) / ft_info["file"]
            if fpath.suffix.lower() == ".pdf":
                parsed = fulltext_v9.extract_pdf_structured(fpath)
                ft_text = parsed.get("llm_digest") or parsed.get("full_text") or ""
                likely_scanned = bool(parsed.get("likely_scanned"))
            else:
                ft_text = fulltext_v9.extract_text_from_file(fpath)
        meta_hdr = (
            f"Title: {rec.get('title','')}\n"
            f"Authors: {rec.get('authors','') or 'N/A'}\n"
            f"Year: {rec.get('year','') or 'N/A'}\n"
            f"Journal: {rec.get('journal','') or 'N/A'}\n"
        )
        if ft_text.strip():
            text = f"{meta_hdr}\n{ft_text}"
            ext_src = f"全文 ({ft_info.get('source', 'PDF')})"
        else:
            text = f"{meta_hdr}Abstract: {rec.get('abstract','')}"
            ext_src = "仅题名与摘要（扫描件/未获文字全文）" if likely_scanned else "仅题名与摘要（未获全文）"
        extracted = client.extract_study_data(detail["project"].get("protocol") or {}, rec.get("title") or "", text, metric, outcome)
        extracted["record_key"] = rk
        extracted["title"] = rec.get("title") or ""
        if not extracted.get("year") and rec.get("year"):
            extracted["year"] = rec.get("year")
        sid_cur = str(extracted.get("study_id") or "").strip()
        if not sid_cur or any(bad in sid_cur.lower() for bad in ("unknown", "none", "n/a", "n.d.")):
            first_au = str(rec.get("authors") or "").split(";")[0].split(",")[0].strip()
            if " " in first_au and len(first_au.split()) <= 4:
                # Prefer surname heuristic when format is "Given Last" vs "Last Initial"
                parts_au = first_au.split()
                first_au = parts_au[-1] if len(parts_au[-1]) > 2 else parts_au[0]
            yr_s = str(extracted.get("year") or rec.get("year") or "").strip()
            fallback_sid = f"{first_au or 'Study'} {yr_s}".strip()
            if fallback_sid and fallback_sid != "Study":
                extracted["study_id"] = fallback_sid
            else:
                extracted["study_id"] = (rec.get("title") or "Study")[:28].strip()
        extracted["extraction_source"] = ext_src
        extracted["fulltext_chars"] = len(ft_text)
        extracted["likely_scanned"] = likely_scanned
        return extracted

    @app.post("/api/projects/{project_id}/ai-extract")
    def ai_extract(project_id: str, body: AiExtractReq):
        try:
            p = pipeline._proj_dir(project_id)
            detail = pipeline.get_project_detail(project_id)
            rec = next((r for r in detail.get("unique_records") or [] if r["record_key"] == body.record_key), None)
            if not rec:
                raise HTTPException(404, "未找到文献记录")
            extracted = _extract_one_study(p, detail, rec, body.metric, body.outcome, LLMClient())
            pipeline.upsert_extraction_study(project_id, extracted, body.metric, body.outcome)
            return extracted
        except (ValueError, LLMError) as exc:
            raise HTTPException(400, str(exc)) from None

    @app.post("/api/projects/{project_id}/ai-extract-batch/start")
    def ai_extract_batch_start(project_id: str, body: AnalyzeReq):
        try:
            p = pipeline._proj_dir(project_id)
            detail = pipeline.get_project_detail(project_id)
            decs = (detail.get("screening") or {}).get("decisions", {})
            by_key = {r["record_key"]: r for r in detail.get("unique_records") or []}
            ext_existing = {s.get("record_key") for s in ((detail.get("extraction") or {}).get("studies") or []) if s.get("record_key")}
            targets = [by_key[k] for k, v in decs.items() if v.get("decision") == "include" and k in by_key and k not in ext_existing]
            if not targets:
                return {"started": False, "status": "DONE", "done": 0, "total": 0, "message": "所有已纳入研究均已完成数据提取（如需重提可点击单篇行「重新AI提取」）。"}
            client = LLMClient()
            metric = body.metric or (detail.get("extraction") or {}).get("metric") or "OR"
            outcome = body.outcome if body.outcome is not None else ((detail.get("extraction") or {}).get("outcome") or "")

            with _AI_EXT_LOCK:
                cur = _AI_EXT_JOBS.get(project_id)
                if cur and cur.get("status") == "RUNNING":
                    return cur
                cancel_ev = threading.Event()
                _AI_EXT_CANCEL[project_id] = cancel_ev
                _AI_EXT_JOBS[project_id] = {"started": True, "status": "RUNNING", "done": 0, "total": len(targets), "errors": 0, "message": f"正在启动 AI 批量提取 {len(targets)} 篇纳入研究..."}

            def _ext_worker():
                for rec in targets:
                    if cancel_ev.is_set():
                        break
                    try:
                        ex = _extract_one_study(p, detail, rec, metric, outcome, client)
                        pipeline.upsert_extraction_study(project_id, ex, metric, outcome)
                    except Exception:
                        with _AI_EXT_LOCK:
                            _AI_EXT_JOBS[project_id]["errors"] += 1
                    with _AI_EXT_LOCK:
                        st = _AI_EXT_JOBS[project_id]
                        st["done"] += 1
                        st["message"] = f"AI 提取进度 {st['done']} / {st['total']} 篇（失败 {st['errors']} 篇）..."
                with _AI_EXT_LOCK:
                    st = _AI_EXT_JOBS[project_id]
                    st["status"] = "CANCELLED" if cancel_ev.is_set() else "DONE"
                    st["message"] = f"{'已中断' if cancel_ev.is_set() else 'AI 批量提取完成'}：共处理 {st['done']} / {st['total']} 篇（失败 {st['errors']} 篇），结果已自动保存。"

            threading.Thread(target=_ext_worker, daemon=True).start()
            return dict(_AI_EXT_JOBS[project_id])
        except (ValueError, LLMError) as exc:
            raise HTTPException(400, str(exc)) from None

    @app.get("/api/projects/{project_id}/ai-extract-batch/status")
    def ai_extract_batch_status(project_id: str):
        with _AI_EXT_LOCK:
            return dict(_AI_EXT_JOBS.get(project_id, {"status": "IDLE", "done": 0, "total": 0}))

    @app.post("/api/projects/{project_id}/ai-extract-batch/cancel")
    def ai_extract_batch_cancel(project_id: str):
        if project_id in _AI_EXT_CANCEL:
            _AI_EXT_CANCEL[project_id].set()
        return {"cancelled": True}

    @app.post("/api/projects/{project_id}/extraction")
    def save_extraction(project_id: str, body: ExtractionSaveReq):
        try:
            return pipeline.save_extraction(project_id, body.studies, body.metric, body.zero_policy, body.outcome)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None

    @app.post("/api/projects/{project_id}/analyze")
    def analyze(project_id: str, body: AnalyzeReq):
        try:
            return pipeline.run_meta_analysis(
                project_id,
                metric=body.metric,
                zero_policy=body.zero_policy,
                outcome=body.outcome,
                theme=body.theme,
                moderator_mode=body.moderator_mode,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None

    @app.post("/api/projects/{project_id}/analyze-network")
    def analyze_network(project_id: str, body: NetworkAnalyzeReq):
        try:
            return pipeline.run_project_network_meta(
                project_id,
                metric=body.metric,
                zero_policy=body.zero_policy,
                reference_treatment=body.reference_treatment,
                lower_is_better=body.lower_is_better,
                outcome=body.outcome,
                theme=body.theme,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None

    @app.get("/api/projects/{project_id}/figures/{fig_id}")
    def export_figure(project_id: str, fig_id: str, fmt: str = "svg", theme: str = "lancet", dpi: int = 600, download: bool = True):
        from . import pub_figures
        p = pipeline._proj_dir(project_id)
        d = pipeline._v9(p)
        pairwise_data = pipeline.current_result(d, "analysis_latest.json")
        nma_data = pipeline.current_result(d, "nma_latest.json")
        fmt_clean = (fmt or "svg").lower().strip()
        media_map = {
            "svg": "image/svg+xml",
            "png": "image/png",
            "pdf": "application/pdf",
            "tiff": "image/tiff",
        }
        if fmt_clean not in media_map:
            raise HTTPException(400, "不支持的图片格式，仅支持 svg / png / pdf / tiff")
        try:
            raw = pub_figures.render_figure_bytes(
                fig_id,
                pairwise_data=pairwise_data,
                nma_data=nma_data,
                fmt=fmt_clean,
                theme_name=theme,
                dpi=dpi,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        headers = {}
        if download:
            headers["Content-Disposition"] = f'attachment; filename="{project_id}_{fig_id}_{theme}.{fmt_clean}"'
        return Response(raw, media_type=media_map[fmt_clean], headers=headers)

    @app.get("/api/projects/{project_id}/report")
    def export_report(project_id: str):
        p = pipeline._proj_dir(project_id)
        detail = pipeline.get_project_detail(project_id)
        analysis = detail["analysis_latest"]
        nma = detail["nma_latest"]
        if not analysis and not nma:
            raise HTTPException(400, "请先执行一次传统 Meta 或网状 Meta 统计计算。")
        title = html.escape(detail["project"].get("title") or project_id)
        extra_sections = ""
        if analysis:
            reml = analysis["random_effect_REML"]
            bias = analysis.get("publication_bias") or {}
            eg = bias.get("egger")
            bg = bias.get("begg")
            tf = bias.get("trim_and_fill") or {}
            sub = analysis.get("subgroups")
            mr = analysis.get("meta_regression")
            pb_parts = []
            if eg:
                pb_parts.append(f"Egger p = {eg['p']:.4f}")
            if bg:
                pb_parts.append(f"Begg p = {bg['p']:.4f}")
            if tf.get("k_imputed"):
                pb_parts.append(f"剪补法估计缺失 k₀={tf['k_imputed']} 篇，校正值 {tf['adjusted_estimate']:.4g}")
            pb_html = f"<p>发表偏倚检验：{' · '.join(pb_parts)}</p>" if pb_parts else ""
            extra_sections += f"""
<p>生成时间：{html.escape(analysis['computed_at'])} · 指标：{html.escape(analysis['metric'])} · 结局：{html.escape(analysis['outcome'])}</p>
<div class="card"><h2>核心双臂汇总结果</h2>
<p>纳入研究数 k = <strong>{analysis['k']}</strong> · 异质性 I² = <strong>{analysis['I2_percent']:.2f}%</strong> · τ²(REML) = <strong>{reml['tau2_REML']:.4g}</strong></p>
<p>随机效应 (REML + Hartung-Knapp)：<strong>{reml['estimate']:.4g}</strong> [95% CI: {reml['ci95_HK'][0]:.4g}, {reml['ci95_HK'][1]:.4g}]</p>
<p>固定效应 (Inverse Variance)：<strong>{analysis['common_effect']['estimate']:.4g}</strong> [95% CI: {analysis['common_effect']['ci95'][0]:.4g}, {analysis['common_effect']['ci95'][1]:.4g}]</p>
{pb_html}
{f"<p>亚组交互检验：Q_between = {sub['Q_between']:.2f} (df={sub['df_between']}), p_interaction = {sub['p_interaction']:.4f}</p>" if sub else ""}
{f"<p>Meta 回归 ({html.escape(mr['moderator'])}): slope = {mr['slope']:.4f}, HK p = {mr['p_HK']:.4f}, R² = {mr['R2_percent']:.1f}%</p>" if mr else ""}
</div>
<h2>PRISMA 2020 流程图</h2>{analysis.get('prisma_svg','')}
<h2>发表级森林图 (Forest Plot)</h2>{analysis.get('forest_svg','')}
<h2>轮廓增强漏斗图 (Contour Funnel + Trim-and-Fill)</h2>{analysis.get('funnel_svg','')}
<h2>RoB 2 偏倚风险评估图</h2>{analysis.get('rob2_svg','')}
<h2>逐一剔除敏感性分析图 (Leave-One-Out)</h2>{analysis.get('sensitivity_loo_svg','')}
<h2>累积 Meta 分析图 (Cumulative)</h2>{analysis.get('cumulative_svg','')}
{f"<h2>Meta 回归气泡图</h2>{analysis.get('metareg_svg','')}" if mr else ""}
<h2>Galbraith 异质性径向图</h2>{analysis.get('galbraith_svg','')}"""
        if nma:
            ps_str = " · ".join(f"{html.escape(k)}: {v:.1f}%" for k, v in sorted(nma.get("p_scores", {}).items(), key=lambda x: x[1], reverse=True))
            extra_sections += f"""
<div class="card"><h2>网状 Meta 分析 (Frequentist Graph NMA)</h2>
<p>纳入研究 {nma['n_studies']} 项 · 干预节点 {nma['n_treatments']} 种（基准对照：{html.escape(nma['reference_treatment'])}）· 网状 I² = {nma['I2_net_percent']:.1f}% · 全局不一致性 Q_between = {nma['Q_between']:.2f} (p = {format(nma['p_inconsistency'], '.4f') if nma['p_inconsistency'] is not None else 'N/A'})</p>
<p><strong>SUCRA / P-score 排序：</strong>{ps_str}</p></div>
<h2>证据网络关系图</h2>{nma.get('nma_network_svg','')}
<h2>网状森林图</h2>{nma.get('nma_forest_svg','')}
<h2>SUCRA / 累积排序概率曲线</h2>{nma.get('nma_sucra_svg','')}
<h2>两两比较热力矩阵 (League Table Heatmap)</h2>{nma.get('nma_heatmap_svg','')}
<h2>节点劈裂不一致性检验图</h2>{nma.get('nma_nodesplit_svg','')}
<h2>比较校正漏斗图</h2>{nma.get('nma_funnel_svg','')}"""
        report_html = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>{title} - Meta分析报告</title>
<style>body{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;max-width:1120px;margin:32px auto;padding:0 24px;color:#0f172a;line-height:1.6}}
h1,h2{{color:#0369a1}} .card{{border:1px solid #cbd5e1;border-radius:10px;padding:18px;margin:18px 0;background:#f8fafc}}
svg{{max-width:100%;height:auto;border:1px solid #e2e8f0;border-radius:8px;background:#fff;margin-bottom:14px;}} table{{width:100%;border-collapse:collapse}} th,td{{border:1px solid #cbd5e1;padding:8px;text-align:left}}</style></head>
<body><h1>{title}</h1>{extra_sections}
<footer style="margin-top:28px;padding-top:12px;border-top:1px solid #cbd5e1;color:#64748b;font-size:12px;text-align:center;">Copyright &copy; 2026 Bin Li (rockybill) &amp; MedAevora Evidence contributors · Dual-licensed under MIT OR Apache-2.0.</footer>
</body></html>"""
        return Response(report_html, media_type="text/html", headers={"Content-Disposition": f'attachment; filename="{project_id}_meta_report.html"'})

    return app


def serve(port: int = 8765, open_browser: bool = True, host: str = "127.0.0.1") -> None:
    import uvicorn

    bind_host = (host or "127.0.0.1").strip()
    url = f"http://{bind_host}:{port}/studio"
    print(f"MetaSearch Studio V10 研究工作台已启动：{url}", flush=True)
    if open_browser and bind_host in ("127.0.0.1", "localhost"):
        def _open_when_ready():
            try:
                webbrowser.open(url)
            except Exception:
                pass
        t = threading.Timer(1.2, _open_when_ready)
        t.daemon = True
        t.start()
    uvicorn.run(create_app(), host=bind_host, port=port, access_log=False)
