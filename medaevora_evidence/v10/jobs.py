"""Durable checkpoints. AI proposals never replace human decisions or imported rows."""

import json
import threading
import re
import time
from decimal import Decimal, InvalidOperation
from ..catalog import DB
from ..v9 import browser_adapters, connectors, fulltext_v9, config, onboarding
from ..v9.llm import LLMClient, LLMError
from ..v9.pipeline import ALL_SOURCES
from . import store, evidence, workflow, prompts, messages
from .routes import ROUTES, DOMAINS, LABELS
from .statistics.analysis import analyze, NUMBERS

SEARCH = {
    k: getattr(connectors, "search_" + k)
    for k in ("pubmed", "openalex", "europepmc", "clinicaltrials", "crossref")
}
SEARCH.update(
    embase=connectors.search_embase_api,
    wos=connectors.search_wos_api,
    scopus=connectors.search_scopus_api,
)
SEARCH_SOURCES = tuple(db for db in ALL_SOURCES if db != "manual")
CORE_CONCEPTS = {
    "A": "疾病或人群 × 干预。保留高查全率，通常省略结局和通用对照。",
    "B": "疾病或人群 × 所有候选干预（同一 OR 组）。保持对各比较节点的覆盖。",
    "C": "目标疾病或人群 × 待评价试验及其同义词。避免强制结局、准确性术语或参考标准。",
    "D": "目标状况 × 人群或情境（确实需要限定时）。没有干预和对照，不得添加试验筛选条件。",
    "E": "暴露因素 × 疾病或结局。覆盖暴露与目标疾病的同义词，避免强制加入研究设计。",
    "F": "干预或暴露 × 适用疾病或人群。若必须检索特定伤害，使用广泛伤害同义词，避免只检索某个对照或试验设计。",
    "G": "目标疾病或人群 × 预后因素或模型。避免强制限定某一终点缩写、风险比或研究设计。",
}
active = {}
lock = threading.RLock()


def identity():
    cfg = config.load_config()["llm"]
    provider = (cfg.get("provider") or "minimax_cn").strip()
    defaults = config.LLM_PROVIDERS.get(provider, {})
    model = (
        cfg.get("model") or (defaults.get("models") or ["MiniMax-M2.5"])[0]
    ).strip()
    url = (
        cfg.get("base_url") or defaults.get("base_url") or "https://api.minimaxi.com/v1"
    ).rstrip("/")
    return {"provider": provider, "model": model, "endpoint": store.digest(url)}


def supported_numbers(row, quote):
    """Require literal numeric support before a candidate can be adopted in bulk."""
    text = quote.replace("−", "-")
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    text = re.sub(r"(?<=\d)[–—-](?=\d)", " ", text)
    found = {
        Decimal(n)
        for n in re.findall(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][-+]?\d+)?", text)
    }
    try:
        return all(
            Decimal(str(row[k])) in found
            for k in NUMBERS.intersection(row)
            if row[k] not in (None, "")
        )
    except (InvalidOperation, ValueError):
        return False


def quote_in_text(quote, text):
    normalized = " ".join(quote.split())
    return bool(normalized and normalized in " ".join(text.split()))


def extraction_evidence(row, chunk):
    """Locate each excerpt in its declared source span before validating numbers."""
    page = str(row.get("page") or "")
    quote = str(row.get("quote") or "").strip()
    excerpts = row.get("evidence")
    if isinstance(excerpts, list) and 1 <= len(excerpts) <= 6:
        parts = []
        for excerpt in excerpts:
            if not isinstance(excerpt, dict):
                break
            n = str(excerpt.get("page") or "")
            text = excerpt.get("quote")
            if not re.fullmatch(r"[0-9]{1,6}", n) or not isinstance(text, str):
                break
            if len(text) > 2500 or not quote_in_text(text, chunk.get(int(n), "")):
                break
            parts.append((n, text.strip()))
        else:
            return (
                parts[0][0],
                "\n".join(f"[{n}] {text}" for n, text in parts),
                True,
                "\n".join(text for _, text in parts),
            )
    matched = bool(
        re.fullmatch(r"[0-9]{1,6}", page)
        and quote_in_text(quote, chunk.get(int(page), ""))
    )
    return page, quote, matched, quote


def extraction_row(row, fields):
    if not isinstance(row, dict):
        return None
    allowed = set(fields["cols"]) - {"report_id", "source", "quote"}
    data = {k: row[k] for k in allowed if row.get(k) not in (None, "")}
    if any(type(v) not in (str, int, float) for v in data.values()):
        return None
    optional = {"scale", "se", "lo", "hi", "standard", "test", "threshold"}
    required = {"study_id", *fields["core"]} - optional
    if not required.issubset(data) or any(not str(data[k]).strip() for k in required):
        return None
    if "estimate" in required and "se" not in data and not {"lo", "hi"}.issubset(data):
        return None
    return {k: str(v) for k, v in data.items()}


def ask(client, system, payload, *, language=None):
    result = client.chat_json(
        prompts.instructions(system, language),
        store.encode(payload),
        temperature=0,
    )
    if not isinstance(result, dict):
        raise ValueError("AI 返回结构错误，请重试")
    return result


def plan(p, include_queries=True, *, language=None):
    route = ROUTES[p["route"]]
    prompt = (
        "根据临床问题起草研究方案。"
        "输出 {protocol:{按所列字段填写字符串,纳入标准,排除标准,主要结局,次要结局,统计计划}}"
    )
    if include_queries:
        prompt += "同时增加 queries 字段，按所列库填写高召回的数据库原生检索式。"
    a = ask(
        LLMClient(),
        prompt,
        dict(
            question=p["question"] or p["title"],
            framework=route["framework"],
            fields=route["protocol"],
            analysis=[t["spec"] for t in p["tasks"]],
            sources=list(p["queries"]),
        ),
        language=prompts.resolve_language(language, p["question"] or p["title"]),
    )
    if not isinstance(a.get("protocol"), dict) or (
        include_queries and not isinstance(a.get("queries"), dict)
    ):
        raise ValueError("AI 方案不完整")
    p["protocol"] = {
        **{k: str(v) for k, v in a["protocol"].items() if v},
        **{k: v for k, v in p["protocol"].items() if v},
    }
    if include_queries:
        for k, q in a["queries"].items():
            if k in p["queries"] and not p["queries"][k] and isinstance(q, str):
                p["queries"][k] = q
    return p


def search_sources():
    names = dict(
        openalex="OpenAlex",
        europepmc="Europe PMC",
        clinicaltrials="ClinicalTrials.gov",
        crossref="Crossref",
    )
    return {
        db: {
            "name": browser_adapters.BROWSER_ADAPTERS.get(db, {}).get("name")
            or names.get(db)
            or DB[db][0],
            "api": db in SEARCH,
            "browser": db in browser_adapters.BROWSER_ADAPTERS,
            "url": (
                browser_adapters.BROWSER_ADAPTERS.get(db, {}).get("search_url")
                or (DB[db][1] if db in DB else onboarding.EXT_DB_URLS[db])
            ),
        }
        for db in SEARCH_SOURCES
    }


def generate_search_queries(p):
    missing = [db for db in SEARCH_SOURCES if not p["queries"].get(db, "").strip()]
    if not missing:
        return 0, []
    try:
        output = LLMClient().generate_10db_queries(
            p["protocol"],
            seed_hint=p["question"] or p["title"],
            concept_guidance=CORE_CONCEPTS[p["route"]],
            allow_partial=True,
        )
    except LLMError as exc:
        if not p["queries"] or not any(p["queries"].values()):
            raise ValueError(str(exc).split("。", 1)[0][:180]) from None
        return 0, ["AI 未能补齐检索式。可检查模型设置、手动填写或使用已保存的检索式。"]
    count = 0
    for db in missing:
        item = output.get("queries", {}).get(db)
        q = item.get("query") if isinstance(item, dict) else None
        if isinstance(q, str) and q.strip():
            p["queries"][db] = q.strip()
            count += 1
    errors = list(output.get("errors", []))
    absent = [db for db in missing if not p["queries"].get(db)]
    if absent:
        errors.append("未生成检索式，已跳过 " + "、".join(absent))
    return count, errors


def search_batch(
    p,
    db,
    q,
    opts,
    event,
    channels,
    webvpn_blocked=False,
    progress=None,
    assistance=None,
    choose=None,
):
    """Run an API or an existing site adapter and preserve the actual search channel."""
    browser = opts.get("browser") and db in browser_adapters.BROWSER_ADAPTERS
    api_failed = False
    if db in SEARCH and (not browser or channels.get(db) == "api"):
        try:
            args = {"max_records": opts["limit"]}
            if db in ("pubmed", "openalex", "europepmc", "clinicaltrials"):
                args.update(auto_relax=False, cancel_ev=event)
                if progress is not None:
                    args["on_progress"] = progress
            elif db == "crossref":
                args.update(
                    cancel_ev=event,
                    focused=opts.get("focused", True),
                    on_progress=progress,
                )
            res = SEARCH[db](q, **args)
            if db == "crossref" and "scanned" in res:
                res["status"] = (
                    "complete" if res["scanned"] == res["hits"] else "incomplete"
                )
            return {**res, "channel": "api"}, webvpn_blocked
        except Exception:
            if event.is_set():
                raise InterruptedError from None
            if not browser:
                raise
            api_failed = True
    if not browser:
        return dict(
            records=[], hits=None, status="manual", channel="manual"
        ), webvpn_blocked
    if webvpn_blocked and db in ("embase", "wos", "scopus"):
        return dict(
            records=[],
            hits=None,
            status="unavailable",
            channel="browser",
            source_status="NEEDS_WEBVPN_LOGIN",
            detail="机构浏览器尚未登录",
        ), True
    if event.is_set():
        raise InterruptedError
    res = browser_adapters.run_browser_search_sync(
        evidence.folder(p),
        db,
        q,
        max_records=min(opts["limit"], 200),
        wait_login_sec=15 if assistance else 0,
        cancel_event=event,
        **({"on_assistance": assistance} if assistance else {}),
        **({"choose_search_box": choose} if choose else {}),
    )
    status = res.get("status", "")
    result = dict(
        records=res.get("records", []),
        hits=res.get("hits"),
        channel="browser",
        used_query=res.get("used_query"),
        source_status=status,
    )
    detail = [res.get("detail"), "API 不可用，本次尝试机构浏览器" if api_failed else ""]
    if res.get("files"):
        detail.append(f"捕获了 {len(res['files'])} 个站点导出文件")
    if any(detail):
        result["detail"] = "。 ".join(d for d in detail if d)
    if status == "NEEDS_MANUAL_EXPORT" and result["hits"] == 0:
        result["status"] = "complete"
    elif status == "NEEDS_MANUAL_EXPORT":
        result["status"] = "manual"
    elif status not in ("DONE", "CANCELLED"):
        result["status"] = "unavailable"
    return result, webvpn_blocked or res.get("needs_webvpn_login", False)


def checkpoint(job, status, message):
    job.update(status=status, message=message, stamp=store.now())
    with store.db() as c:
        c.execute(
            "INSERT OR REPLACE INTO jobs VALUES(?,?,?,?,?)",
            (job["id"], job["pid"], status, job["stamp"], store.encode(job)),
        )


def log_job(job, status, message, step=None):
    if step is not None:
        job["step"] = step
    structured = messages.classify(message)
    entry = dict(stamp=store.now(), step=job.get("step"), status=status, message=message)
    if structured:
        entry.update(structured)
        job["message_code"] = structured["code"]
        job["message_params"] = structured["params"]
    else:
        job.pop("message_code", None)
        job.pop("message_params", None)
    events = job.setdefault("events", [])
    events.append(entry)
    del events[:-160]
    checkpoint(job, status, message)


def get(jid):
    with lock, store.db() as c:
        row = c.execute("SELECT body FROM jobs WHERE id=?", (jid,)).fetchone()
        if not row:
            raise ValueError("任务不存在")
        j = json.loads(row[0])
        if j["status"] == "running" and jid not in active:
            msg = "服务重启，可从已保存阶段恢复"
            j.update(status="paused", message=msg)
            structured = messages.classify(msg)
            if structured:
                j["message_code"] = structured["code"]
                j["message_params"] = structured["params"]
        return j


def search_action(p, job, event):
    opts = job["options"]
    if "draft_queries" in opts:
        merged = {**p["queries"], **opts.pop("draft_queries")}
        if merged != p["queries"]:
            p["queries"] = merged
            store.save(p, "保存检索式")
            job["rev"] = p["rev"]
        log_job(job, "running", "已读取并保存当前检索式", 3)

    configured = any(p["queries"].get(db, "").strip() for db in SEARCH_SOURCES)
    generate = opts.get("generate_queries") or (
        not opts.get("interactive_search") and not configured and opts.get("ai")
    )
    if generate:
        if event.is_set():
            raise InterruptedError
        missing = [db for db in SEARCH_SOURCES if not p["queries"].get(db, "").strip()]
        log_job(job, "running", f"检索式还缺 {len(missing)} 个来源", 3)
        if missing:
            job["calls"] += 3
            count, errors = generate_search_queries(p)
            job["errors"].extend(errors)
            if count:
                store.save(p, f"AI 补齐 {count} 库检索式")
                job["rev"] = p["rev"]
            log_job(job, "running", f"本次补齐 {count} 个来源的检索式", 3)
    if not any(p["queries"].get(db, "").strip() for db in SEARCH_SOURCES):
        raise ValueError("请先到第 3 步生成或填写检索式，再开始检索")
    if opts.get("queries_only"):
        log_job(job, "done", "检索式已保存。准备好后点击「开始检索」", 3)
        return True

    channels = config.load_config().get("db_channels", {})
    webvpn_blocked = False
    order = tuple(db for db in SEARCH if db not in browser_adapters.BROWSER_ADAPTERS)
    order += tuple(db for db in SEARCH_SOURCES if db not in order)
    selected = set(opts.get("sources", SEARCH_SOURCES))
    targets = [db for db in order if db in selected]
    names = search_sources()
    job["search_steps"] = steps = {
        db: dict(
            db=db, status="queued" if p["queries"].get(db, "").strip() else "no_query"
        )
        for db in targets
    }
    log_job(job, "running", "开始执行已保存的检索式", 4)
    for db in targets:
        if event.is_set():
            raise InterruptedError
        row = steps[db]
        q = p["queries"].get(db, "").strip()
        if not q:
            continue
        name = names[db]["name"]
        strategy = {
            "crossref": "focus-v1" if opts.get("focused", True) else "bibliographic",
            "scholar": "full-query-v1",
            "vip": "native-query-v2",
            "cochrane": "central-only-v2",
            "epistemonikos": "advanced-editor-v2",
            "wos": "pagination-v2",
        }.get(db)
        latest = next(
            (
                b
                for b in reversed(p["searches"])
                if b["db"] == db
                and b.get("query") == q
                and b.get("strategy") == strategy
            ),
            None,
        )
        if (
            latest
            and not opts.get("adapt")
            and not opts.get("force")
            and (
                latest["status"] == "complete"
                or latest["status"] == "incomplete"
                and not opts.get("retry_incomplete")
                or latest["status"] == "manual"
                and not opts.get("browser")
            )
        ):
            row.update(
                {
                    k: latest[k]
                    for k in (
                        "hits",
                        "count",
                        "channel",
                        "source_status",
                        "detail",
                        "guidance",
                        "scanned",
                        "query_field",
                        "rule",
                        "strategy",
                    )
                    if k in latest
                }
            )
            row.update(status=latest["status"], reused=True, stamp=store.now())
            log_job(job, "running", f"{name} 沿用上一次结果")
            continue
        row.update(status="running", stamp=store.now())
        log_job(job, "running", "正在检索 " + name)
        last_update = 0.0

        def progress(count, hits, _row=row, _name=name):
            nonlocal last_update
            now = time.monotonic()
            if now - last_update >= 0.7:
                last_update = now
                _row.update(count=count, hits=hits, stamp=store.now())
                checkpoint(job, "running", f"{_name} 已取得 {count} 条")

        def assistance(message, seconds, _row=row, _name=name):
            if seconds:
                _row["assist_until"] = time.time() + seconds
                _row["assistance"] = message
                log_job(job, "running", f"{_name} · {message}")
            else:
                _row.pop("assist_until", None)
                _row.pop("assistance", None)
                checkpoint(job, "running", "继续检索 " + _name)

        def choose(choices, mode="input", _name=name):
            label = "公开检索框" if mode == "input" else "公开题录结果区"
            log_job(job, "running", f"{_name} · AI 识别{label}")
            try:
                job["calls"] += 1
                return ask(
                    LLMClient(),
                    "在给定候选中选择用于提交文献检索的输入框，或包含一组真实研究题录的结果区域。"
                    "仅返回 {id:整数或null}。不确定请返回 null。"
                    "不要选择登录、验证、站点导航、客服或其他输入。",
                    {"database": _name, "target": label, "candidates": choices},
                    language=opts.get("output_language"),
                ).get("id")
            except (ValueError, LLMError):
                job["errors"].append(_name + " AI 未能识别" + label + "，可尝试手动检索")
                return None

        try:
            res, webvpn_blocked = search_batch(
                p,
                db,
                q,
                opts,
                event,
                channels,
                webvpn_blocked,
                progress,
                assistance,
                choose if opts.get("adapt") else None,
            )
            if event.is_set() and not res["records"]:
                row.update(status="cancelled", stamp=store.now())
                raise InterruptedError
            fields = {
                k: res[k]
                for k in (
                    "status",
                    "channel",
                    "source_status",
                    "detail",
                    "scanned",
                    "query_field",
                    "rule",
                )
                if k in res
            }
            if event.is_set():
                fields["status"] = "incomplete"
        except InterruptedError:
            row.update(status="cancelled", stamp=store.now())
            raise
        except Exception as exc:
            if event.is_set():
                row.update(status="cancelled", stamp=store.now())
                raise InterruptedError from None
            detail = {
                "Timeout": "连接超时",
                "ReadTimeout": "连接超时",
                "ConnectTimeout": "连接超时",
                "TimeoutError": "连接超时",
                "ConnectionError": "无法连接数据库",
                "HTTPError": "数据库接口返回错误",
            }.get(type(exc).__name__, "数据库连接失败，请检查网络、凭据或检索式")
            if type(exc) is ValueError and str(exc).startswith(
                ("Google 学术检索式", "Crossref 缺少")
            ):
                detail = str(exc)
            status_code = getattr(getattr(exc, "response", None), "status_code", None)
            if isinstance(status_code, int):
                detail += f"（HTTP {status_code}）"
            res = {"records": [], "hits": None}
            fields = dict(status="failed", error=type(exc).__name__, detail=detail)
        if opts.get("adapt") and not event.is_set():
            try:
                job["calls"] += 1
                guidance = ask(
                    LLMClient(),
                    "根据已观测的检索结果，给用户一条简短、具体的下一步建议，输出 {advice:字符串}。"
                    "没有证据时说明未知。仅使用官方检索、登录后手工操作和题录导出，不提供绕过访问控制的方法。",
                    dict(
                        database=name,
                        channel=fields.get("channel"),
                        status=fields.get("source_status") or fields.get("status"),
                        count=len(res["records"]),
                        hits=res.get("hits"),
                    ),
                    language=opts.get("output_language"),
                ).get("advice")
                if isinstance(guidance, str):
                    fields["guidance"] = guidance[:600]
            except (ValueError, LLMError):
                job["errors"].append(name + " AI 建议暂不可用，已保留检索结果")
        if strategy:
            fields["strategy"] = strategy
        evidence.stage_search(
            p,
            res["records"],
            db,
            hits=res.get("hits"),
            query=q,
            used_query=res.get("used_query") or q,
            **fields,
        )
        job["rev"] = p["rev"]
        batch = p["searches"][-1]
        row.update(
            {
                k: batch[k]
                for k in (
                    "status",
                    "hits",
                    "count",
                    "channel",
                    "source_status",
                    "detail",
                    "guidance",
                    "scanned",
                    "query_field",
                    "rule",
                    "strategy",
                    "stamp",
                )
                if k in batch
            }
        )
        problem = batch["status"] in ("failed", "unavailable", "incomplete", "manual")
        if problem:
            problem_label = {
                "failed": "检索失败",
                "unavailable": "来源暂不可用",
                "incomplete": "部分获取",
                "manual": "需人工导入",
            }[batch["status"]]
            message = f"{name} {problem_label}，已取得 {batch['count']} 条"
            reason = {
                "NEEDS_LOGIN_OR_CAPTCHA": "网站要求登录或验证",
                "NEEDS_WEBVPN_LOGIN": "机构浏览器尚未登录",
                "WAF_BLOCKED": "站点限制自动访问",
                "UNSUPPORTED_BY_WEBVPN": "机构通道无法访问",
                "TIMEOUT": "连接超时",
                "NEEDS_MANUAL_EXPORT": "站点需手动导出题录",
            }.get(batch.get("source_status"))
            if reason or batch.get("detail"):
                message += "。 " + (reason or batch["detail"])
        else:
            message = f"{name} 检索成功，已取得 {batch['count']} 条"
        if "scanned" in batch:
            message = f"{name} 站点返回 {batch['hits']}，实际检查 {batch['scanned']}，候选 {batch['count']}"
        log_job(
            job,
            "running",
            message,
        )
    return False


def report_chunks(p, r, missing):
    for fn in r["files"]:
        pages = evidence.pages(evidence.attachment(p, fn))
        chunk = {}
        size = 0
        for n, text in enumerate(pages, 1):
            if not text.strip():
                missing.append(f"{fn[:6]} p.{n}")
            for offset in range(0, len(text), 14000):
                piece = text[offset : offset + 14000]
                if chunk and (n in chunk or size + len(piece) >= 16000):
                    yield fn, chunk
                    chunk, size = {}, 0
                chunk[n] = piece
                size += len(piece)
        if chunk:
            yield fn, chunk


def oa_record(r, event):
    record = {**r, "record_key": r["id"]}
    if r.get("doi") or r.get("pmid") or r.get("pmcid") or not r["title"].strip():
        return record
    title = r["title"].replace('"', " ").replace("\\", " ")[:300]
    try:
        results = connectors.search_europepmc(
            f'TITLE:"{title}"',
            max_records=5,
            auto_relax=False,
            cancel_ev=event,
        )
    except Exception:
        return record
    matches = {
        tuple(str(candidate.get(k) or "") for k in ("doi", "pmid", "pmcid"))
        for candidate in results.get("records", [])
        if evidence.norm(candidate.get("title", "")) == evidence.norm(r["title"])
        and (not r.get("year") or str(candidate.get("year")) == r["year"])
    }
    matches.discard(("", "", ""))
    if len(matches) == 1:
        record.update(zip(("doi", "pmid", "pmcid"), matches.pop()))
    return record


def opinion_target(p, opts):
    """Resolve one target again on resume. Never let a request supply raw pages."""
    step = opts["until"]
    if step == 4:
        db = opts.get("db")
        if db not in SEARCH_SOURCES or not p["queries"].get(db, "").strip():
            raise ValueError("请先保存这个来源的检索式")
        return search_sources()[db]["name"], []
    if step not in (5, 6, 7, 8):
        raise ValueError("请选择第 4 到 8 步的复核对象")
    if step == 8:
        task = store.task(p, opts.get("aid"))
        if opts.get("row") is not None:
            row = opts["row"]
            if type(row) is not int or not 0 <= row < len(task["rows"]):
                raise ValueError("请先保存该数据行")
            return f"{task['spec']['outcome']} · 第 {row + 1} 行", []
    r = evidence.report(p, opts.get("rid"))
    if step == 5:
        other = evidence.report(p, opts.get("other"))
        if r == other:
            raise ValueError("请选择两篇不同报告")
        return r["id"] + " / " + other["id"], [r, other]
    if step >= 7 and r["screen"] != "include":
        raise ValueError("请先确认初筛纳入")
    if step == 8 and (r["full"] != "include" or not r["files"]):
        raise ValueError("请先确认全文纳入并关联文件")
    if step >= 7 and r["files"] and not p["authorization"]:
        raise ValueError("请先设置本项目全文授权")
    target = r["id"] + " · " + r["title"]
    if step == 8:
        target += " · " + task["spec"]["outcome"]
    return target, [r]


def independent_review(p, job, ai, check):
    opts = job["options"]
    step = opts["until"]
    target, reports = opinion_target(p, opts)
    data = dict(
        question=p["question"] or p["title"],
        protocol=p["protocol"],
        focus=opts.get("instruction", ""),
    )
    fields = (
        "id",
        "title",
        "authors",
        "year",
        "journal",
        "doi",
        "pmid",
        "pmcid",
        "abstract",
    )
    data["reports"] = [{k: r.get(k) for k in fields} for r in reports]
    full = bool(step >= 7 and reports and reports[0]["files"])
    if step == 4:
        db = opts["db"]
        q = p["queries"][db].strip()
        last = next(
            (
                b
                for b in reversed(p["searches"])
                if b["db"] == db and b.get("query") == q
            ),
            {},
        )
        data.update(
            database=target,
            query=q,
            last={
                k: last.get(k)
                for k in (
                    "status",
                    "used_query",
                    "hits",
                    "scanned",
                    "count",
                    "rule",
                    "source_status",
                )
            },
        )
        prompt = (
            "核查该库检索式、概念遗漏、过宽与语法风险。站点总数不是相关数。"
            "建议一条可复制的原生检索式放入 query，说明可能漏检的内容。不要声称已经检索。"
        )
        if db in ("crossref", "scholar"):
            prompt += "用双引号保留两个具体核心词组。Crossref 首组为人群或疾病，其后为目标及其缩写。"
    elif step == 5:
        prompt = "区分重复题录、译文、同一研究不同报告、独立研究和存疑。列出一致点及冲突，无充分依据不得建议合并。"
    elif step == 6:
        prompt = "仅按方案、题名和摘要独立判断纳入、排除或待核对，逐项说明理由。信息不足保留待核对。"
    elif step == 7:
        prompt = (
            "核对本段是否支持全文纳排，逐项对照标准，注意研究设计、人群与随访。"
            if full
            else "未取得全文。仅依现有题录核查标识冲突，给出合法的人工查找步骤和检索词。不得编造链接、标识或判断资格。"
        )
    else:
        task = store.task(p, opts["aid"])
        spec = task["spec"]
        cols = ROUTES[spec["route"]]["metrics"][spec["metric"]]["cols"]
        data.update(spec=spec, fields={k: LABELS[k] for k in cols})
        if full:
            rid = reports[0]["id"]
            data["saved"] = [r for r in task["rows"] if r.get("report_id") == rid]
            data["candidates"] = [
                c["row"] for c in task["candidates"] if c["row"].get("report_id") == rid
            ]
            prompt = "重新从本段查找目标结局。与已保存和候选行对照，标出遗漏、组别、时间点、单位、分母或效应尺度错误。"
        else:
            row = task["rows"][opts["row"]]
            data["row"] = {
                k: row[k] for k in cols if k in row and k not in ("quote", "source")
            }
            prompt = "仅检查结构化数据行的数值关系、单位和效应尺度。没有原文，不能声称核实了原始数值。"
    prompt += (
        "输出 {summary:判断及依据,suggestion:建议操作,query:建议检索式或null,page:页码或null,quote:逐字原文或null}。"
        "仅使用提供的材料。若有全文，请逐字摘录同页证据并标页码，片段未提及不等于整篇未报告。"
    )
    findings, missing = [], []
    job["opinion"] = dict(
        target=target,
        model=identity(),
        instruction=data["focus"],
        findings=findings,
        missing=missing,
    )
    chunks = report_chunks(p, reports[0], missing) if full else [(None, {})]
    for fn, chunk in chunks:
        if full and not any(v.strip() for v in chunk.values()):
            continue
        check(
            "独立复核 " + target[:80] + (f" · 第 {min(chunk)} 页起" if full else ""),
            step,
        )
        answer = ai(prompt, dict(data, pages=chunk), full)
        item = {
            k: answer[k].strip()[:3000]
            for k in ("summary", "suggestion", "query", "quote")
            if isinstance(answer.get(k), str) and answer[k].strip()
        }
        if not item.get("summary"):
            raise ValueError("模型没有返回可用的复核依据，请重试")
        if step != 4:
            item.pop("query", None)
        if full:
            page = str(answer.get("page"))
            matched = bool(
                re.fullmatch(r"[0-9]{1,6}", page)
                and item.get("quote")
                and quote_in_text(item["quote"], chunk.get(int(page), ""))
            )
            item.update(
                file=fn, page=int(page) if matched else min(chunk), matched=matched
            )
        findings.append(item)
    if not findings:
        raise ValueError("没有可解析文字，请上传带文字层的 PDF 后再试")
    check("已完成所选对象的独立检查", step)


def execute(job, event):
    p = store.project(job["pid"])
    opts = job["options"]
    stop = int(opts.get("until", 12))
    operation = opts.get("operation")

    def check(message, step=None):
        if event.is_set():
            raise InterruptedError
        log_job(job, "running", message, step)

    def commit(reason):
        store.save(p, reason)
        job["rev"] = p["rev"]

    def ai(system, data, full=False):
        if job["calls"] >= opts["budget"]:
            raise ValueError("已到本轮 AI 调用上限，确认后可续跑")
        if full and (
            not p["authorization"]
            or p["authorization"]["model"] != identity()
            or store.project(p["id"])["authorization"] != p["authorization"]
        ):
            raise ValueError("未获本项目当前模型的全文授权，已暂停")
        client = LLMClient()
        if full and (
            store.digest(client.base_url.rstrip("/"))
            != p["authorization"]["model"]["endpoint"]
            or client.model != p["authorization"]["model"]["model"]
            or client.provider != p["authorization"]["model"]["provider"]
        ):
            raise ValueError("模型发生变化，请重新授权")
        for attempt in range(2):
            job["calls"] += 1
            try:
                language = opts.get("output_language")
                if language:
                    return ask(client, system, data, language=language)
                return ask(client, system, data)
            except ValueError as exc:
                if (
                    str(exc) != "AI 返回结构错误，请重试"
                    or attempt
                    or job["calls"] >= opts["budget"]
                ):
                    raise
                check("模型返回了非对象 JSON，正在重试当前片段")
                system += " 外层必须是单个 JSON 对象，不能是数组。"

    try:
        if p["rev"] != job["rev"]:
            raise ValueError("项目已更新。请刷新后恢复任务以使用当前版本")
        if operation == "opinion":
            independent_review(p, job, ai, check)
            log_job(
                job, "done", "独立复核已完成，请核对建议。原有数据与决定均已保留", stop
            )
            return
        if operation == "dedup":
            workflow.duplicate_review(p, ai, check, commit)
            log_job(job, "done", "已检查相似报告，请确认处理决定", 5)
            return
        if operation == "screen":
            workflow.screen_round(p, job, opts, ai, check, commit)
            log_job(job, "done", "本轮建议已保存，请核对后采纳", 6)
            return
        if p["entry"] != "table":
            if opts.get("search") and (
                p["entry"] == "question" or opts.get("interactive_search")
            ):
                if search_action(p, job, event):
                    return
                if any(b.get("import_state") == "pending" for b in p["searches"]):
                    log_job(
                        job, "done", "检索已结束。请在第 4 步选择数据库并导入题录", 4
                    )
                    return
            if (
                stop >= 6
                and opts.get("ai")
                and not operation
                and any(
                    r["screen"] == "pending" and not r.get("ai_screen")
                    for r in p["reports"]
                )
            ):
                if not p.get("dedup_confirmed"):
                    log_job(job, "done", "请先在第 5 步确认去重，再开始题名摘要筛选", 5)
                    return
                workflow.screen_round(
                    p, job, {"scope": "pending", "instruction": ""}, ai, check, commit
                )
            if (
                stop >= 7
                and not operation
                and any(r["screen"] == "pending" for r in p["reports"])
            ):
                log_job(job, "done", "请在第 6 步确认初筛纳排后获取全文", 6)
                return
            if stop >= 7:
                targets = p["reports"]
                if operation:
                    ids = set(opts["reports"])
                    targets = [
                        r
                        for r in targets
                        if r["id"] in ids and r["screen"] == "include"
                    ]
                for i, r in enumerate(targets):
                    if (
                        r["screen"] == "exclude"
                        or r["full"] == "exclude"
                        or (r["full"] == "unavailable" and operation != "oa")
                    ):
                        continue
                    check(
                        f"{r['id']} · {i + 1} / {len(targets)}",
                        8 if operation == "extract" else 7,
                    )
                    if not r["files"] and opts.get("oa"):
                        try:
                            res = fulltext_v9.fetch_oa_fulltext(
                                evidence.folder(p), oa_record(r, event)
                            )
                            r["oa"] = res["status"]
                            if res.get("file"):
                                src = (
                                    fulltext_v9.fulltext_dir(evidence.folder(p))
                                    / res["file"]
                                )
                                r["files"].append(
                                    evidence.save_file(p, src.read_bytes(), src.suffix)
                                )
                                if r["full"] == "unavailable":
                                    r["full"] = "pending"
                                    r["reason"] = r.get("screen_reason", "")
                                    r.pop("full_reason", None)
                                    r.pop("verified", None)
                            commit("OA 全文")
                        except Exception:
                            r["oa"] = "ERROR"
                            commit("记录开放全文获取失败 " + r["id"])
                            job["errors"].append(
                                r["id"] + " 获取开放全文失败，可手动查找并上传"
                            )
                    if operation == "eligibility":
                        answers, missing = [], []
                        for _, chunk in report_chunks(p, r, missing):
                            check(f"{r['id']} · 审查第 {min(chunk)} 页", 7)
                            answer = ai(
                                prompts.FULL_TEXT_ELIGIBILITY,
                                dict(
                                    question=p["question"],
                                    protocol=p["protocol"],
                                    pages=chunk,
                                ),
                                True,
                            )
                            answers.append(
                                {k: answer.get(k) for k in ("decision", "reason")}
                            )
                        r["ai_eligibility"] = answers
                        r["missing_pages"] = missing
                        if not answers:
                            job["errors"].append(
                                r["id"] + " 没有可解析的全文，请上传可搜索 PDF"
                            )
                        commit("AI 全文资格审查 " + r["id"])
                        continue
                    if not r["files"] or not opts.get("ai") or stop < 8:
                        continue
                    if r["full"] != "include":
                        continue
                    for task in p["tasks"]:
                        if operation == "extract" and opts["aid"] != task["id"]:
                            continue
                        spec = task["spec"]
                        fields = ROUTES[spec["route"]]["metrics"][spec["metric"]]
                        cols = fields["cols"]
                        signature = store.digest(
                            [
                                "scalar-extraction-v5",
                                spec,
                                p["protocol"],
                                r["files"],
                                identity(),
                                *([prompts.OUTPUT_LANGUAGE_VERSION, opts["output_language"]]
                                  if opts.get("output_language") else []),
                            ]
                        )
                        if r.get("processed", {}).get(task["id"]) == signature:
                            if operation == "extract":
                                check(
                                    f"{r['id']} · 全文和设置未变，沿用已处理结果。需要重新判断可点「AI 重读并核对数据」",
                                    8,
                                )
                            continue
                        if not p["authorization"]:
                            job["errors"].append(
                                r["id"] + " 未授权全文，保留本地手工路径"
                            )
                            continue
                        answers = []
                        missing = []
                        coverage = []
                        invalid_rows = 0
                        task["candidates"] = [
                            item
                            for item in task["candidates"]
                            if item["row"].get("report_id") != r["id"]
                        ]
                        for fn, chunk in report_chunks(p, r, missing):
                            check(
                                f"{r['id']} · {spec['metric']} · 第 {min(chunk)} 页",
                                8,
                            )
                            a = ai(
                                prompts.SCALAR_EXTRACTION,
                                dict(
                                    spec=spec,
                                    protocol=p["protocol"],
                                    question=p["question"],
                                    fields={k: LABELS[k] for k in cols},
                                    study_id_hint=r["id"],
                                    example_row={
                                        "study_id": r["id"],
                                        **{field: None for field in fields["core"]},
                                        "evidence": [
                                            {"page": min(chunk), "quote": "<逐字引文>"}
                                        ],
                                    },
                                    metric_notes={
                                        "DTA": "指定物种、参考标准和采样方式。TP、FP、FN、TN 是四个不同人数，勿把敏感度和特异度当人数。原文没有数值阈值时 threshold 可留空，禁止为补齐字段推测阈值。",
                                        "PROP": "events 是达到指定阈值的总人数，n 是同一人群分母；同一分组的各严重度不分别替代总体。",
                                        "PROP_IV": "estimate 填比例（0–1），应给原文所报区间或原始 SE。仅报告百分比而无法定位分析所需区间时，留人工核对。",
                                        "RR": "先辨别当前任务是两组事件数还是调整效应。原研究 HR 不得写成 RR；报告关节数、患者数按不同定义。",
                                        "HR": "只引用指定结局和队列的效应。保留原研究调整程度及区间，区分完整、匹配和验证队列。",
                                    }.get(spec["metric"], ""),
                                    domains=DOMAINS[spec["tool"]],
                                    pages=chunk,
                                ),
                                True,
                            )
                            coverage.append([fn, min(chunk), max(chunk)])
                            answers.append(
                                {k: a.get(k) for k in ("decision", "reason", "domains")}
                            )
                            rows = a.get("rows")
                            if rows is not None and not isinstance(rows, list):
                                invalid_rows += 1
                                continue
                            for row in rows or []:
                                candidate = extraction_row(row, fields)
                                if candidate is None:
                                    invalid_rows += 1
                                    continue
                                page, quote, matched, numbers_text = (
                                    extraction_evidence(row, chunk)
                                )
                                locator = "XML 段" if fn.endswith(".xml") else "PDF 页"
                                candidate.update(
                                    report_id=r["id"],
                                    source=f"{fn[:8]} · {locator} {page}",
                                    quote=quote,
                                )
                                item = dict(
                                    row=candidate,
                                    matched=matched
                                    and supported_numbers(candidate, numbers_text),
                                    file=fn,
                                    page=page,
                                    model=identity(),
                                )
                                if item not in task["candidates"]:
                                    task["candidates"].append(item)
                        r.setdefault("ai_full", {})[task["id"]] = answers
                        r["missing_pages"] = missing
                        r["coverage"] = coverage
                        if not coverage:
                            job["errors"].append(
                                r["id"] + " 没有可解析文字，请上传可搜索 PDF"
                            )
                        if invalid_rows:
                            job["errors"].append(
                                f"{r['id']} 跳过 {invalid_rows} 行不完整或非标量的模型数据"
                            )
                        if coverage:
                            r.setdefault("processed", {})[task["id"]] = signature
                        commit("AI 全文候选 " + r["id"])
        if (
            not operation
            and stop >= 8
            and any(
                r["screen"] == "include" and r["full"] == "pending"
                for r in p["reports"]
            )
        ):
            log_job(job, "done", "请在第 7 步确认全文资格，再提取或分析", 7)
            return
        if stop >= 11:
            for t in p["tasks"]:
                check("预分析 " + t["spec"]["metric"], 11)
                if t["candidates"]:
                    if any(not x["matched"] for x in t["candidates"]):
                        job["errors"].append("原文页码、摘录或数字无法核实，请人工校对")
                        continue
                    proposed = t["rows"] + [x["row"] for x in t["candidates"]]
                    try:
                        t["preview"] = analyze(t["spec"], proposed)
                        commit("候选数据预分析")
                    except ValueError as e:
                        job["errors"].append(str(e))
                elif t["rows"] and not store.latest(p, t):
                    try:
                        store.record_run(p, t, analyze(t["spec"], t["rows"]))
                    except ValueError as e:
                        job["errors"].append(str(e))
        log_job(
            job,
            "review" if stop >= 11 else "done",
            "请核对候选、异常及结果"
            if stop >= 11
            else "本轮检索已结束，请查看逐库结果"
            if job.get("search_steps")
            else {
                "oa": "已查找选定报告的开放全文，请查看每篇状态",
                "eligibility": "已保存全文审查建议，请确认纳排",
                "extract": "本轮提取已结束，请核对原文定位和候选行",
            }.get(operation, "已完成指定阶段"),
        )
    except InterruptedError:
        log_job(job, job.get("request", "paused"), "已停止，完成的批次已保存")
    except Exception as exc:
        msg = (
            str(exc)[:350]
            if type(exc) is ValueError
            else type(exc).__name__ + "，请核对网络或模型配置"
        )
        log_job(job, "failed", msg)
    finally:
        with lock:
            active.pop(job["id"], None)


def start(p, opts, previous=None):
    with lock:
        if any(v[0]["pid"] == p["id"] for v in active.values()):
            raise ValueError("课题已有进行中的任务")
        opts = dict(opts)
        if opts.get("until", 12) not in (4, 5, 6, 7, 8, 12):
            raise ValueError("不支持的停止步骤")
        opts["limit"] = max(1, min(int(opts.get("limit", 500)), 10000))
        opts["budget"] = max(1, min(int(opts.get("budget", 100)), 2000))
        language = prompts.resolve_language(opts.get("output_language"), p["question"] or p["title"])
        if language:
            opts["output_language"] = language
        job = dict(
            id=previous["id"] if previous else store.uid(),
            pid=p["id"],
            rev=p["rev"],
            errors=[],
            options=opts,
            calls=0,
            prompt_version=prompts.OUTPUT_LANGUAGE_VERSION if language else prompts.LEGACY_VERSION,
            events=list(previous.get("events", [])) if previous else [],
        )
        event = threading.Event()
        active[job["id"]] = (job, event)
        log_job(
            job,
            "running",
            "准备工作",
            3 if opts.get("queries_only") else opts.get("until", 12),
        )
        snapshot = json.loads(store.encode(job))
        threading.Thread(target=execute, args=(job, event), daemon=True).start()
        return snapshot


def live_ids(pid=None):
    with lock:
        return {
            jid
            for jid, (job, _event) in active.items()
            if pid is None or job.get("pid") == pid
        }


def reconcile_orphaned(pid=None):
    """Mark SQLite jobs stuck in 'running' with no live worker thread as 'paused'."""
    cleared = 0
    with lock, store.db() as con:
        con.execute("BEGIN IMMEDIATE")
        query = "SELECT id, body FROM jobs WHERE status='running'"
        params = ()
        if pid is not None:
            query += " AND pid=?"
            params = (pid,)
        rows = con.execute(query, params).fetchall()
        for row in rows:
            jid = row["id"]
            if jid in active:
                continue
            j = json.loads(row["body"])
            msg = "服务重启，可从已保存阶段恢复"
            j.update(status="paused", message=msg)
            structured = messages.classify(msg)
            if structured:
                j["message_code"] = structured["code"]
                j["message_params"] = structured["params"]
            con.execute(
                "UPDATE jobs SET status='paused', stamp=?, body=? WHERE id=?",
                (store.now(), store.encode(j), jid),
            )
            cleared += 1
    return cleared


def cancel_project_jobs(pid):
    """Signal live worker threads for a project to cancel and clear stale running rows."""
    live_signaled = 0
    orphaned_cleared = 0
    with lock, store.db() as con:
        for jid, (job, event) in list(active.items()):
            if job.get("pid") == pid:
                job["request"] = "cancelled"
                event.set()
                live_signaled += 1
        con.execute("BEGIN IMMEDIATE")
        rows = con.execute(
            "SELECT id, body FROM jobs WHERE pid=? AND status='running'", (pid,)
        ).fetchall()
        for row in rows:
            jid = row["id"]
            if jid in active:
                continue
            j = json.loads(row["body"])
            msg = "已取消"
            j.update(status="cancelled", message=msg)
            structured = messages.classify(msg)
            if structured:
                j["message_code"] = structured["code"]
                j["message_params"] = structured["params"]
            con.execute(
                "UPDATE jobs SET status='cancelled', stamp=?, body=? WHERE id=?",
                (store.now(), store.encode(j), jid),
            )
            orphaned_cleared += 1
    return dict(
        id=pid,
        stopped=live_signaled + orphaned_cleared,
        live_signaled=live_signaled,
        orphaned_cleared=orphaned_cleared,
    )


def control(jid, action):
    with lock:
        old = get(jid)
        if (
            action == "resume"
            and old["options"].get("operation") == "opinion"
            and store.project(old["pid"])["rev"] != old["rev"]
        ):
            raise ValueError("项目已变更，请重新选择复核对象")
        if action == "resume" and old["status"] in (
            "failed",
            "paused",
            "review",
            "done",
        ):
            return start(store.project(old["pid"]), old["options"], old)
        if action in ("pause", "cancel") and jid in active:
            job, event = active[jid]
            job["request"] = "paused" if action == "pause" else "cancelled"
            event.set()
            return old
        if action == "cancel" and jid not in active:
            with store.db() as con:
                row = con.execute(
                    "SELECT status, body FROM jobs WHERE id=?", (jid,)
                ).fetchone()
                if row and row["status"] == "running":
                    j = json.loads(row["body"])
                    msg = "已取消"
                    j.update(status="cancelled", message=msg)
                    structured = messages.classify(msg)
                    if structured:
                        j["message_code"] = structured["code"]
                        j["message_params"] = structured["params"]
                    con.execute(
                        "UPDATE jobs SET status='cancelled', stamp=?, body=? WHERE id=?",
                        (store.now(), store.encode(j), jid),
                    )
                    return j
        raise ValueError("当前任务状态不支持此操作")
