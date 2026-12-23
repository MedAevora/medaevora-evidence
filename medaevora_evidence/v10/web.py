"""V10 API installed on the existing authenticated Studio application."""

from pathlib import Path
import json
from fastapi import APIRouter, File, UploadFile, Form, HTTPException, Request
from fastapi.responses import Response, FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import store, evidence, jobs, figures, export, prompts, enrich, workflow as evidence_workflow
from .routes import ROUTES, LABELS, DOMAINS, recommend, specification
from .statistics import analysis, engine
from ..v9.pipeline import ALL_SOURCES

STATIC = Path(__file__).with_name("static")
api = APIRouter(prefix="/api/v10")


def current(pid, rev):
    p = store.project(pid)
    if p["rev"] != rev:
        raise HTTPException(409, "课题版本已变化，请刷新后重试")
    return p


def saved(p, reason):
    return store.detail(store.save(p, reason))


@api.get("/routes")
def routes():
    return dict(
        routes=ROUTES,
        labels=LABELS,
        domains=DOMAINS,
        model=jobs.identity(),
        sources=ALL_SOURCES,
        automatic=list(jobs.SEARCH),
        search_sources=jobs.search_sources(),
    )


@api.post("/routes/recommend")
def route_suggestion(body: dict):
    result = recommend(body["question"])
    if body.get("ai"):
        reply = jobs.ask(
            jobs.LLMClient(),
            "为医学问题选择一个最合适的路线，输出 {route:单个字母,reason:中文理由}",
            dict(
                question=body["question"],
                routes={k: v["title"] for k, v in ROUTES.items()},
            ),
            language=prompts.resolve_language(body.get("output_language"), body["question"]),
        )
        if reply.get("route") in ROUTES:
            result.update(route=reply["route"], reason=reply.get("reason"))
    return result


@api.get("/environment")
def environment():
    return engine.setup()


@api.post("/environment/install")
def install(body: dict):
    if body.get("install") is not True:
        raise ValueError("请选择安装")
    return engine.setup(True)


@api.get("/projects")
def listing(archived: bool = False):
    jobs.reconcile_orphaned()
    return store.listing(archived=archived, live_job_ids=jobs.live_ids())


@api.post("/projects")
def create(body: dict):
    return saved(store.create(body), "创建课题")


@api.post("/projects/{pid}/jobs/stop")
def stop_project_jobs(pid: str):
    store._assert_valid_pid(pid)
    return jobs.cancel_project_jobs(pid)


@api.post("/projects/{pid}/rename")
def rename_project(pid: str, body: dict):
    p = current(pid, body["rev"])
    clean = str(body.get("title") or "").strip()
    if not clean:
        raise ValueError("课题名称不能为空")
    if len(clean) > 200:
        raise ValueError("课题名称过长（最多 200 个字符）")
    p["title"] = clean
    return saved(p, "重命名课题")


@api.post("/projects/{pid}/archive")
def archive_project(pid: str, body: dict | None = None):
    jobs.reconcile_orphaned(pid)
    reason = str((body or {}).get("reason", ""))
    try:
        return store.archive(pid, reason)
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc


@api.post("/projects/{pid}/unarchive")
def unarchive_project(pid: str):
    store.unarchive(pid)
    return store.detail(store.project(pid))


@api.delete("/projects/{pid}")
def delete_project(pid: str):
    jobs.reconcile_orphaned(pid)
    try:
        return store.delete_permanently(pid)
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc


@api.get("/legacy/{pid}")
def preview(pid: str):
    return evidence.legacy(pid)


@api.post("/legacy/{pid}")
def migrate(pid: str, body: dict):
    return store.detail(evidence.legacy(pid, True, body["route"]))


@api.get("/projects/{pid}")
def project(pid: str):
    store._assert_valid_pid(pid)
    jobs.reconcile_orphaned(pid)
    return store.detail(store.project(pid))


@api.get("/projects/{pid}/workflow")
def workflow(pid: str):
    return project(pid)["workflow"]


@api.post("/projects/{pid}/restore")
def restore(pid: str, body: dict):
    p = current(pid, body["rev"])
    old = store.project(pid, body["version"])
    old.update(rev=p["rev"], authorization=None)
    return saved(old, "恢复历史版本 " + str(body["version"]))


@api.post("/projects/{pid}/protocol/versions")
def protocol(pid: str, body: dict):
    p = current(pid, body["rev"])
    for key in ("title", "question", "protocol", "queries", "strict"):
        if key in body:
            p[key] = body[key]
    if (
        not isinstance(p["protocol"], dict)
        or not isinstance(p["queries"], dict)
        or set(p["queries"]) - set(ALL_SOURCES)
    ):
        raise ValueError("研究方案或数据库不正确")
    if body.get("generate"):
        jobs.plan(
            p, include_queries=body.get("include_queries", True) is True,
            language=body.get("output_language"),
        )
    if any(p[k] != store.project(pid)[k] for k in ("question", "protocol")):
        for r in p["reports"]:
            r.update(screen="pending", full="pending")
            for key in (
                "ai_screen",
                "verified",
                "processed",
                "ai_full",
                "ai_eligibility",
            ):
                r.pop(key, None)
        for t in p["tasks"]:
            t["candidates"] = []
            t.pop("preview", None)
    return saved(p, "修订方案与检索策略")


@api.post("/projects/{pid}/authorization")
def authorize(pid: str, body: dict):
    p = current(pid, body["rev"])
    model = jobs.identity()
    if body.get("allow") is True and body.get("model") != model:
        raise ValueError("模型配置已变化，请重新确认授权")
    p["authorization"] = (
        dict(model=model, stamp=store.now()) if body.get("allow") is True else None
    )
    return saved(p, "更新全文授权")


@api.post("/projects/{pid}/imports")
def upload(
    pid: str,
    rev: int = Form(...),
    file: UploadFile = File(...),
    kind: str = Form("papers"),
    aid: str = Form(""),
    db: str = Form("manual"),
    rid: str = Form(""),
    sheet: str = Form(""),
    mapping: str = Form("{}"),
):
    p = current(pid, rev)
    blob = file.file.read(100_000_001)
    if len(blob) > 100_000_000:
        raise ValueError("单文件须小于 100 MB")
    name = Path(file.filename or "import").name
    if kind == "table":
        return evidence.read_table(
            blob, name, store.task(p, aid)["spec"], sheet, json.loads(mapping)
        )
    if db not in ALL_SOURCES:
        raise ValueError("未知数据库")
    if kind == "citation_export":
        recs = evidence.read_citation_export(blob, name, db)
        evidence.stage_search(
            p,
            recs,
            db,
            hits=None,
            status="complete",
            channel="manual",
            export_filename=name,
        )
        return store.detail(p)
    evidence.add_paper(p, blob, name, db, rid)
    return saved(p, "导入 " + name)


@api.get("/projects/{pid}/files/{name}")
def file(pid: str, name: str):
    p = store.project(pid)
    if not any(name in r["files"] for r in p["reports"]):
        raise ValueError("未绑定此全文")
    return FileResponse(
        evidence.attachment(p, name),
        media_type="application/pdf" if name.endswith(".pdf") else "text/plain",
        headers={"X-Content-Type-Options": "nosniff"},
    )


@api.post("/projects/{pid}/screen")
def screen(pid: str, body: dict):
    p = current(pid, body["rev"])
    for rec in body["items"]:
        r = evidence.report(p, rec["id"])
        for name in (
            "screen",
            "full",
            "reason",
            "studies",
            "screen_reason",
            "full_reason",
        ):
            if name in rec and r.get(name) != rec[name]:
                r[name] = rec[name]
                r.pop("verified", None)
        if r["screen"] not in ("pending", "include", "exclude") or r["full"] not in (
            "pending",
            "include",
            "exclude",
            "unavailable",
        ):
            raise ValueError("无效纳排状态")
        if not isinstance(r["studies"], list):
            raise ValueError("研究须为列表")
        if r["screen"] != "include":
            r["full"] = "pending"
            r.pop("full_reason", None)
        if "screen_reason" in rec or "full_reason" in rec:
            r["reason"] = (
                r.get("full_reason", "")
                if r["full"] in ("exclude", "unavailable")
                else r.get("screen_reason", "")
            )
        if rec.get("verified"):
            r["verified"] = verify(rec["verified"], r["full"])
    return saved(p, "文献筛选与研究映射")


def verify(proof, expected):
    a, b = proof["a"].strip(), proof["b"].strip()
    if not a or not b or a.casefold() == b.casefold():
        raise ValueError("需两名不同研究者")
    if not proof.get("first") or not proof.get("second"):
        raise ValueError("请提供两份独立记录")
    if proof["first"] != expected or proof["second"] != expected:
        if not proof.get("resolution", "").strip():
            raise ValueError("意见不一致，请填写仲裁依据")
    return proof


@api.post("/projects/{pid}/review/adopt")
def adopt(pid: str, body: dict):
    """Explicit, version-bound batch acceptance. Uncertain and conflicting evidence stays pending."""
    p = current(pid, body["rev"])
    for r in p["reports"]:
        suggest = r.get("ai_screen", {})
        if r["screen"] == "pending" and suggest.get("decision") in (
            "include",
            "exclude",
        ):
            r.update(screen=suggest["decision"], reason=suggest.get("reason") or "")
        opinions = [x for items in r.get("ai_full", {}).values() for x in items]
        decisions = {x.get("decision") for x in opinions}
        if (
            r["files"]
            and not r.get("missing_pages")
            and r["screen"] == "include"
            and r["full"] == "pending"
            and decisions == {"include"}
        ):
            r["full"] = "include"
    for t in p["tasks"]:
        accepted = []
        for item in t["candidates"]:
            row = item["row"]
            r = evidence.report(p, row["report_id"])
            if not item["matched"] or r["full"] != "include" or not row.get("study_id"):
                continue
            try:
                analysis.normalize(
                    t["spec"],
                    [row]
                    if t["spec"]["route"] != "B"
                    else [v["row"] for v in t["candidates"]],
                )
            except ValueError:
                continue
            accepted.append(item)
        if accepted:
            rows = t["rows"] + [i["row"] for i in accepted]
            try:
                analysis.normalize(t["spec"], rows)
            except ValueError:
                continue
            for item in accepted:
                r = evidence.report(p, item["row"]["report_id"])
                sid = item["row"]["study_id"]
                if sid not in r["studies"]:
                    r["studies"].append(sid)
                t["candidates"].remove(item)
            t["rows"] = rows
            t["certainty"] = {}
            t.pop("preview", None)
    store.save(p, "集中采纳明确筛选与已定位的提取候选")
    return jobs.start(p, {"until": 12})


@api.post("/projects/{pid}/analyses")
def create_task(pid: str, body: dict):
    p = current(pid, body["rev"])
    p["tasks"].append(store.analysis(body["spec"]))
    return saved(p, "新增结局")


@api.post("/projects/{pid}/analyses/{aid}/sensitivity")
def save_sensitivity(pid: str, aid: str, body: dict):
    p = current(pid, body["rev"])
    t = store.task(p, aid)
    plan = specification({**t["spec"], "sensitivity": body["scenarios"]}).get(
        "sensitivity", []
    )
    previous = t["spec"].get("sensitivity", [])
    registration = "after_first_run" if store.has_run(p, t) else "before_first_run"
    for item in plan:
        item.pop("registered", None)
        matching = next(
            (
                old
                for old in previous
                if all(old.get(key) == value for key, value in item.items())
            ),
            {},
        )
        item["registered"] = matching.get("registered", registration)
    if plan == previous:
        return store.detail(p)
    if plan:
        t["spec"]["sensitivity"] = plan
    else:
        t["spec"].pop("sensitivity", None)
    t.pop("preview", None)
    t["certainty"] = {}
    return saved(p, "更新敏感性分析方案")


@api.post("/projects/{pid}/extractions")
def edit(pid: str, body: dict):
    p = current(pid, body["rev"])
    t = store.task(p, body["aid"])
    if body.get("remove"):
        if len(p["tasks"]) == 1:
            raise ValueError("至少保留一个分析任务")
        p["tasks"].remove(t)
        return saved(p, "删除分析任务（可恢复）")
    if "spec" in body:
        spec = specification(body["spec"])
        # Scenario registration is managed separately from the primary model form.
        spec.pop("sensitivity", None)
        if t["spec"].get("sensitivity"):
            spec["sensitivity"] = t["spec"]["sensitivity"]
        if t["spec"] != spec:
            if (t["spec"]["route"], t["spec"]["metric"]) != (
                spec["route"],
                spec["metric"],
            ) and (t["rows"] or t["candidates"]):
                raise ValueError("已有研究数据，请新建另一指标的任务")
            for report in p["reports"]:
                for key in ("ai_full", "processed"):
                    report.get(key, {}).pop(t["id"], None)
            t.update(spec=spec, candidates=[], appraisal={}, certainty={})
            t.pop("preview", None)
            if t == p["tasks"][0]:
                p["route"] = spec["route"]
    if "rows" in body and body["rows"] != t["rows"]:
        if not isinstance(body["rows"], list) or not all(
            isinstance(r, dict) for r in body["rows"]
        ):
            raise ValueError("提取表格式无效")
        t["rows"] = body["rows"]
        for row in t["rows"]:
            if row.get("legacy_scale") and row.get("scale") in ("raw", "log"):
                row.pop("legacy_scale")
        t.pop("preview", None)
        t["certainty"] = {}
    if "decision" in body:
        decision = body["decision"]
        candidates = t["candidates"]
        if decision == "accept_matched":
            allowed = {r["id"] for r in p["reports"] if r["full"] == "include"}
            selected = [
                c
                for c in candidates
                if c["matched"] and c["row"].get("report_id") in allowed
            ]
            if not selected:
                raise ValueError("没有可采纳的已定位候选")
            analysis.normalize(t["spec"], t["rows"] + [c["row"] for c in selected])
        elif decision in ("accept", "reject"):
            index = int(body["index"])
            if not 0 <= index < len(candidates):
                raise ValueError("候选行已更新，请刷新")
            selected = [candidates[index]]
        else:
            raise ValueError("未知操作")
        if decision != "reject":
            t["certainty"] = {}
            for candidate in selected:
                if not candidate["matched"]:
                    raise ValueError("原文未定位，请核对后手动录入")
                t["rows"].append(candidate["row"])
                r = evidence.report(p, candidate["row"]["report_id"])
                sid = candidate["row"].get("study_id")
                if sid and sid not in r["studies"]:
                    r["studies"].append(sid)
        for candidate in selected:
            candidates.remove(candidate)
        t.pop("preview", None)
    if "verified" in body:
        t["verification"] = verify(body["verified"], t["rows"])
        t["verified"] = store.digest(t["rows"])
    for k in ("appraisal", "certainty"):
        if k in body:
            if not isinstance(body[k], dict) or (
                k == "appraisal"
                and any(not isinstance(v, dict) for v in body[k].values())
            ):
                raise ValueError("评价应为结构化记录")
            t[k] = body[k]
    return saved(p, "更新分析与提取记录")


@api.get("/projects/{pid}/template/{aid}")
def template(pid: str, aid: str):
    t = store.task(store.project(pid), aid)
    s = t["spec"]
    cols = ROUTES[s["route"]]["metrics"][s["metric"]]["cols"]
    return Response(
        evidence.workbook(
            {
                "Data": [cols] + [[row.get(k, "") for k in cols] for row in t["rows"]],
                "Dictionary": [["Field", "说明"]] + [[k, LABELS[k]] for k in cols],
            }
        ),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=Study_Data.xlsx"},
    )


@api.post("/analyses/{aid}/validate")
def validate(aid: str, body: dict):
    p = current(body["pid"], body["rev"])
    t = store.task(p, aid)
    spec, rows, notes = analysis.normalize(t["spec"], t["rows"])
    return dict(rows=rows, spec=spec, notes=notes)


@api.post("/analyses/{aid}/runs")
def run_analysis(aid: str, body: dict):
    p = current(body["pid"], body["rev"])
    t = store.task(p, aid)
    result = analysis.analyze(t["spec"], t["rows"])
    current(p["id"], p["rev"])
    store.record_run(p, t, result)
    return store.detail(p)


@api.post("/projects/{pid}/autorun")
def autorun(pid: str, body: dict):
    return jobs.start(current(pid, body["rev"]), body.get("options", {}))


@api.post("/projects/{pid}/search")
def search_project(pid: str, body: dict):
    p = current(pid, body["rev"])
    if p["entry"] == "table":
        raise ValueError("该课题从已有数据表开始。可另建检索课题或导入题录。")
    draft = body.get("queries", {})
    if not isinstance(draft, dict) or any(
        db not in jobs.SEARCH_SOURCES or not isinstance(q, str) or len(q) > 16000
        for db, q in draft.items()
    ):
        raise ValueError("检索式格式不正确")
    only = body.get("queries_only") is True
    sources = body.get("sources", list(jobs.SEARCH_SOURCES))
    if (
        not isinstance(sources, list)
        or not sources
        or any(
            not isinstance(db, str) or db not in jobs.SEARCH_SOURCES for db in sources
        )
    ):
        raise ValueError("请选择要检索的数据库")
    saved = {**p["queries"], **draft}
    if not only and not any(saved.get(db, "").strip() for db in sources):
        raise ValueError("请先到第 3 步生成或填写检索式")
    adapt = body.get("adapt") is True
    if adapt and (only or len(sources) != 1):
        raise ValueError("AI 辅助每次只检索一个数据库")
    return jobs.start(
        p,
        {
            "until": 4,
            "search": True,
            "interactive_search": True,
            "generate_queries": only,
            "queries_only": only,
            "sources": sources,
            "browser": body.get("browser", True) is True,
            "adapt": adapt,
            "force": len(sources) == 1 and body.get("force") is True,
            "focused": body.get("focused", True) is not False,
            "retry_incomplete": body.get("retry_incomplete") is True,
            "draft_queries": {db: q.strip() for db, q in draft.items()},
            "limit": body.get("limit", 500),
            "output_language": body.get("output_language"),
        },
    )


@api.post("/projects/{pid}/search/import")
def import_search(pid: str, body: dict):
    p = current(pid, body["rev"])
    ids = body.get("batches")
    if not isinstance(ids, list) or any(not isinstance(item, str) for item in ids):
        raise ValueError("请选择待导入的数据库")
    count = evidence.import_search(p, ids)
    return saved(p, f"从选定数据库导入 {count} 条题录") if count else store.detail(p)


@api.post("/projects/{pid}/dedup/confirm")
def confirm_dedup(pid: str, body: dict):
    p = current(pid, body["rev"])
    items = body.get("items", [])
    if (
        not p["reports"]
        or not isinstance(items, list)
        or not all(isinstance(item, dict) for item in items)
    ):
        raise ValueError("请先导入并检查题录")
    confirm = body.get("confirm", True) is True
    evidence_workflow.confirm_duplicates(p, items, confirm=confirm)
    return saved(p, "确认去重与研究识别" if confirm else "保存人工重复判断")


@api.post("/projects/{pid}/reports/{rid}/web-enrich-screen")
def web_enrich_screen(pid: str, rid: str, body: dict):
    p = current(pid, body["rev"])
    result = enrich.enrich_and_rescreen(
        p, rid, language=body.get("output_language")
    )
    updated = (
        saved(p, f"联网补全并复筛 {rid}")
        if result["enriched"] or result["decision"]
        else store.detail(p)
    )
    return {"project": updated, "enrichment": result}


@api.post("/projects/{pid}/screen/adopt")
def adopt_round(pid: str, body: dict):
    p = current(pid, body["rev"])
    id = body.get("round")
    mode = body.get("mode", "include")
    run = p.get("screen_rounds", {}).get(id) if isinstance(id, str) else None
    if not run or run["status"] != "done" or mode not in ("include", "clear"):
        raise ValueError("请选择已完成的筛选轮次")
    changed = 0
    for r in p["reports"]:
        item = r.get("ai_screen", {})
        if item.get("round") != id or r["full"] != "pending":
            continue
        if r["screen"] != "pending" and not (
            run["scope"] == "included" and r["screen"] == "include"
        ):
            continue
        decision = item.get("decision")
        if decision != "include" and not (decision == "exclude" and mode == "clear"):
            continue
        r.update(screen=decision, reason=item["reason"])
        r["screen_reason"] = item["reason"]
        r.pop("verified", None)
        changed += 1
    if not changed:
        raise ValueError("本轮没有符合此操作的待采纳建议")
    return saved(p, f"采纳本轮 AI 建议 {changed} 篇")


@api.post("/projects/{pid}/workflow-jobs")
def workflow_job(pid: str, body: dict):
    p = current(pid, body["rev"])
    action = body.get("action")
    language = body.get("output_language")
    if action == "opinion":
        step = body.get("step")
        instruction = body.get("instruction", "")
        if (
            type(step) is not int
            or not isinstance(instruction, str)
            or len(instruction) > 4000
        ):
            raise ValueError("请选择复核步骤，补充指示限 4000 字")
        opts = dict(
            operation=action,
            until=step,
            instruction=instruction.strip(),
            budget=body.get("budget", 100),
            output_language=language,
            **{k: body.get(k) for k in ("db", "rid", "other", "aid", "row")},
        )
        jobs.opinion_target(p, opts)
        return jobs.start(p, opts)
    stages = {"dedup": 5, "screen": 6, "oa": 7, "eligibility": 7, "extract": 8}
    if not isinstance(action, str) or action not in stages or not p["reports"]:
        raise ValueError("请先导入题录并选择操作")
    opts = dict(
        operation=action,
        until=stages[action],
        ai=action != "oa",
        oa=action == "oa",
        budget=body.get("budget", 100),
        output_language=language,
    )
    if action == "screen":
        if not p.get("dedup_confirmed"):
            raise ValueError("请先在第 5 步确认去重")
        scope = body.get("scope", "pending")
        instruction = body.get("instruction", "")
        if (
            scope not in ("pending", "included", "all")
            or not isinstance(instruction, str)
            or len(instruction) > 4000
        ):
            raise ValueError("筛选范围或本轮指示不正确")
        opts.update(scope=scope, instruction=instruction.strip())
    if action in ("oa", "eligibility", "extract"):
        if action != "oa" and not p["authorization"]:
            raise ValueError("请先设置本项目全文授权")
        rid = body.get("rid")
        if action == "extract":
            opts["aid"] = store.task(p, body.get("aid"))["id"]
        opts["reports"] = [
            r["id"]
            for r in p["reports"]
            if (not rid or r["id"] == rid)
            and r["screen"] == "include"
            and (
                action == "oa"
                and not r["files"]
                and r["full"] in ("pending", "unavailable")
                or action == "eligibility"
                and r["files"]
                and r["full"] == "pending"
                or action == "extract"
                and r["files"]
                and r["full"] == "include"
            )
        ]
        if not opts["reports"]:
            raise ValueError("当前没有符合条件的文献，请检查初筛决定、全文和资格")
    return jobs.start(p, opts)


@api.get("/jobs/{jid}")
def status(jid: str):
    return jobs.get(jid)


@api.post("/jobs/{jid}/{action}")
def control(jid: str, action: str):
    return jobs.control(jid, action)


@api.get("/projects/{pid}/review")
def review(pid: str):
    return store.review(store.project(pid))


@api.post("/projects/{pid}/review/confirm")
def confirm(pid: str, body: dict):
    p = current(pid, body["rev"])
    store.confirm(p, body["name"], body["reason"])
    return store.detail(p)


@api.get("/runs/{rid}/figures")
def catalog(rid: str):
    rec = store.run(rid)
    p = store.project(rec["pid"])
    return figures.catalog(
        figures.supplemental(p, store.task(p, rec["aid"]), rec["result"])
    )


@api.get("/runs/{rid}/figures/{kind}")
def figure(
    rid: str,
    kind: str,
    fmt: str = "svg",
    theme: str = "lancet",
    dpi: int = 600,
    decimals: int = 3,
    width: int = 180,
    title: str = "",
    caption: str = "",
    size: int = 8,
    download: bool = False,
    locale: str = "en-US",
):
    rec = store.run(rid)
    p = store.project(rec["pid"])
    if store.fingerprint(p, store.task(p, rec["aid"])) != rec["fingerprint"]:
        raise ValueError("运行版本已过期")
    if download:
        review = store.review(p)
        if (
            review["blockers"]
            or not review["confirmed"]
            or review["runs"].get(rec["aid"]) != rid
        ):
            raise ValueError("请先集中复核当前分析")
    raw = figures.render(
        figures.supplemental(p, store.task(p, rec["aid"]), rec["result"]),
        kind,
        fmt,
        dpi,
        theme=theme,
        width=width,
        decimals=decimals,
        title=title,
        caption=caption,
        size=size,
        locale=locale,
    )
    return Response(
        raw,
        media_type=figures.FORMATS[fmt],
        headers={
            "Content-Disposition": ("attachment" if download else "inline")
            + f"; filename={kind}.{fmt}"
        },
    )


@api.post("/projects/{pid}/export")
def package(pid: str, body: dict):
    p = current(pid, body["rev"])
    data = export.package(
        p, body.get("formats", ["svg", "pdf", "tiff"]), body.get("style", {})
    )
    current(pid, p["rev"])
    return Response(
        data,
        media_type="application/zip",
        headers={"Content-Disposition": "attachment; filename=medaevora-evidence.zip"},
    )


def install_routes(app):
    @app.middleware("http")
    async def errors(request: Request, call_next):
        if not request.url.path.startswith("/api/v10/"):
            return await call_next(request)
        if (
            request.method in ("POST", "PUT", "PATCH", "DELETE")
            and request.headers.get("sec-fetch-site") == "cross-site"
        ):
            return JSONResponse({"detail": "请在平台内提交"}, 403)
        try:
            return await call_next(request)
        except (ValueError, KeyError, TypeError, IndexError, ArithmeticError) as exc:
            return JSONResponse({"detail": str(exc)[:700]}, 422)

    app.include_router(api)
    app.mount(
        "/static/studio", StaticFiles(directory=str(STATIC)), name="studio-assets"
    )

    @app.get("/studio")
    def studio():
        return FileResponse(STATIC / "index.html")
