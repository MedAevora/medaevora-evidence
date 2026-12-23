"""Append-only project revisions, immutable calculation snapshots, and local job journal."""

import hashlib
import json
import re
import shutil
import sqlite3
import zlib
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from ..v9.config import ensure_workspace
from .routes import ROUTES, specification
from .statistics.analysis import estimates


def uid():
    return uuid.uuid4().hex


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def encode(obj):
    return json.dumps(
        obj, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")
    )


def digest(obj):
    return hashlib.sha256(encode(obj).encode()).hexdigest()


def root():
    path = ensure_workspace() / ".studio-v10"
    if path.is_symlink():
        raise ValueError("工作目录不可为链接")
    path.mkdir(mode=0o700, exist_ok=True)
    return path


@contextmanager
def db():
    path = root() / "studio.sqlite"
    if path.is_symlink():
        raise ValueError("无效存储路径")
    con = sqlite3.connect(path, timeout=30)
    con.row_factory = sqlite3.Row
    try:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS revisions(pid TEXT, rev INTEGER, stamp TEXT, reason TEXT, body TEXT, PRIMARY KEY(pid,rev));
        CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,pid TEXT, aid TEXT, fingerprint TEXT, stamp TEXT, body TEXT);
        CREATE INDEX IF NOT EXISTS run_lookup ON runs(pid,aid,fingerprint);
        CREATE TABLE IF NOT EXISTS checks(pid TEXT, rev INTEGER, stamp TEXT, body TEXT, PRIMARY KEY(pid,rev));
        CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,pid TEXT, status TEXT, stamp TEXT, body TEXT);
        CREATE TABLE IF NOT EXISTS search_payloads(pid TEXT, batch TEXT, body BLOB, PRIMARY KEY(pid,batch));
        CREATE TABLE IF NOT EXISTS archived_projects(pid TEXT PRIMARY KEY, archived_at TEXT, reason TEXT);
        """)
        with con:
            yield con
    finally:
        con.close()


def unpack(value):
    # Previous development snapshots used plain JSON.
    return json.loads(zlib.decompress(value) if isinstance(value, bytes) else value)


def project(pid, rev=None):
    with db() as con:
        record = con.execute(
            "SELECT body FROM revisions WHERE pid=? AND (? IS NULL OR rev=?) ORDER BY rev DESC LIMIT 1",
            (pid, rev, rev),
        ).fetchone()
        if not record:
            raise ValueError("课题或版本不存在")
        return unpack(record[0])


def save(p, reason, *, staged=None):
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        rev = (
            con.execute(
                "SELECT max(rev) FROM revisions WHERE pid=?", (p["id"],)
            ).fetchone()[0]
            or 0
        )
        if rev != p["rev"]:
            raise ValueError("课题已被其他任务修改，请刷新后重试")
        if staged:
            batch, rows = staged
            con.execute(
                "INSERT INTO search_payloads VALUES(?,?,?)",
                (p["id"], batch, zlib.compress(encode(rows).encode(), 1)),
            )
        p["rev"] = rev + 1
        p["updated"] = now()
        con.execute(
            "INSERT INTO revisions VALUES(?,?,?,?,?)",
            (
                p["id"],
                p["rev"],
                p["updated"],
                reason,
                zlib.compress(encode(p).encode(), 1),
            ),
        )
    return p


def search_payload(pid, batch):
    with db() as con:
        row = con.execute(
            "SELECT body FROM search_payloads WHERE pid=? AND batch=?", (pid, batch)
        ).fetchone()
        if not row:
            raise ValueError("未能读取暂存题录")
        return unpack(row[0])


PROJECT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


def _assert_valid_pid(pid):
    if not isinstance(pid, str) or not PROJECT_ID_RE.fullmatch(pid):
        raise ValueError("无效课题 ID")


def _has_active_job(con, pid):
    return (
        con.execute(
            "SELECT 1 FROM jobs WHERE pid=? AND status='running' LIMIT 1", (pid,)
        ).fetchone()
        is not None
    )


def listing(archived=False, live_job_ids=None):
    with db() as con:
        archived_map = {
            r["pid"]: r["archived_at"]
            for r in con.execute("SELECT pid, archived_at FROM archived_projects")
        }
        running_map = {}
        for r in con.execute(
            "SELECT id, pid, stamp, body FROM jobs WHERE status='running'"
        ):
            body = unpack(r["body"])
            running_map.setdefault(r["pid"], []).append(
                dict(
                    id=r["id"],
                    stamp=r["stamp"],
                    step=body.get("step") or body.get("options", {}).get("until"),
                    alive=(
                        bool(live_job_ids and r["id"] in live_job_ids)
                        if live_job_ids is not None
                        else False
                    ),
                )
            )
        items = con.execute(
            "SELECT body FROM revisions "
            "JOIN (SELECT pid, max(rev) rev FROM revisions GROUP BY pid) USING(pid,rev) "
            "ORDER BY revisions.stamp DESC, revisions.rowid DESC"
        )
        rows = []
        for x in items:
            p = unpack(x[0])
            is_archived = p["id"] in archived_map
            if bool(archived) != is_archived:
                continue
            r_jobs = running_map.get(p["id"], [])
            item = dict(
                id=p["id"],
                title=p["title"],
                route=p["route"],
                entry=p["entry"],
                rev=p["rev"],
                updated=p["updated"],
                reports=len(p["reports"]),
                tasks=len(p["tasks"]),
                archived=is_archived,
                running_jobs=len(r_jobs),
                running_job_details=r_jobs,
            )
            if is_archived:
                item["archived_at"] = archived_map[p["id"]]
            rows.append(item)
        if archived:
            rows.sort(key=lambda r: r["archived_at"] or "", reverse=True)
        return rows


def rename(pid, title, rev):
    _assert_valid_pid(pid)
    clean = str(title or "").strip()
    if not clean:
        raise ValueError("课题名称不能为空")
    if len(clean) > 200:
        raise ValueError("课题名称过长（最多 200 个字符）")
    p = project(pid)
    if p["rev"] != rev:
        raise ValueError("课题版本已变化，请刷新后重试")
    p["title"] = clean
    return save(p, "重命名课题")


def archive(pid, reason=""):
    _assert_valid_pid(pid)
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        exists = con.execute(
            "SELECT 1 FROM revisions WHERE pid=? LIMIT 1", (pid,)
        ).fetchone()
        if not exists:
            raise ValueError("课题不存在")
        if _has_active_job(con, pid):
            raise RuntimeError("课题有正在运行的任务，请先停止后再移入回收站")
        stamp = now()
        con.execute(
            "INSERT OR REPLACE INTO archived_projects VALUES(?,?,?)",
            (pid, stamp, str(reason or "").strip()[:500]),
        )
    return dict(id=pid, archived=True, archived_at=stamp)


def unarchive(pid):
    _assert_valid_pid(pid)
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        exists = con.execute(
            "SELECT 1 FROM revisions WHERE pid=? LIMIT 1", (pid,)
        ).fetchone()
        if not exists:
            raise ValueError("课题不存在")
        con.execute("DELETE FROM archived_projects WHERE pid=?", (pid,))
    return dict(id=pid, archived=False)


def delete_permanently(pid):
    _assert_valid_pid(pid)
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        exists = con.execute(
            "SELECT 1 FROM revisions WHERE pid=? LIMIT 1", (pid,)
        ).fetchone()
        if not exists:
            raise ValueError("课题不存在")
        is_archived = con.execute(
            "SELECT 1 FROM archived_projects WHERE pid=?", (pid,)
        ).fetchone()
        if not is_archived:
            raise RuntimeError("请先将课题移入回收站后再彻底删除")
        if _has_active_job(con, pid):
            raise RuntimeError("课题有正在运行的任务，请先停止后再删除")
        for table_name in (
            "revisions",
            "runs",
            "checks",
            "jobs",
            "search_payloads",
            "archived_projects",
        ):
            con.execute(f"DELETE FROM {table_name} WHERE pid=?", (pid,))
    base = root().resolve()
    target = root() / pid
    if (
        target.exists()
        and not target.is_symlink()
        and target.resolve().parent == base
        and target.is_dir()
    ):
        shutil.rmtree(target)
    return dict(id=pid, deleted=True)


def analysis(raw):
    return dict(
        id=uid(),
        spec=specification({**raw, "sensitivity": []}),
        rows=[],
        candidates=[],
        appraisal={},
        certainty={},
    )


def create(raw):
    route = raw["route"]
    name = str(raw["title"]).strip()
    entry = raw.get("entry", "question")
    if not name or entry not in ("question", "papers", "table"):
        raise ValueError("请填写课题及起点")
    return dict(
        id=uid(),
        rev=0,
        title=name,
        question=raw.get("question", ""),
        route=route,
        entry=entry,
        protocol={},
        queries={src: "" for src in ROUTES[route]["sources"]},
        searches=[],
        reports=[],
        tasks=[analysis(raw)],
        authorization=None,
        strict=False,
    )


def task(p, aid):
    for t in p["tasks"]:
        if t["id"] == aid:
            return t
    raise ValueError("分析任务不存在")


def fingerprint(p, t):
    # Review notes and styling do not alter an effect estimate.
    return digest(
        [
            "v10.0.0-preview.1",
            p["protocol"],
            p["question"],
            p["queries"],
            p["searches"],
            [
                {
                    k: r.get(k)
                    for k in (
                        "id",
                        "title",
                        "doi",
                        "files",
                        "screen",
                        "full",
                        "studies",
                    )
                }
                for r in p["reports"]
            ],
            t["spec"],
            t["rows"],
        ]
    )


def record_run(p, t, result):
    rid = uid()
    fp = fingerprint(p, t)
    with db() as con:
        con.execute(
            "INSERT INTO runs VALUES(?,?,?,?,?,?)",
            (
                rid,
                p["id"],
                t["id"],
                fp,
                now(),
                encode(
                    dict(result=result, rev=p["rev"], rows=t["rows"], spec=t["spec"])
                ),
            ),
        )
    return rid


def latest(p, t):
    with db() as con:
        rec = con.execute(
            "SELECT * FROM runs WHERE pid=? AND aid=? AND fingerprint=? ORDER BY rowid DESC LIMIT 1",
            (p["id"], t["id"], fingerprint(p, t)),
        ).fetchone()
        return (
            dict(
                id=rec["id"],
                stamp=rec["stamp"],
                result=json.loads(rec["body"])["result"],
            )
            if rec
            else None
        )


def has_run(p, t):
    with db() as con:
        return (
            con.execute(
                "SELECT 1 FROM runs WHERE pid=? AND aid=? LIMIT 1", (p["id"], t["id"])
            ).fetchone()
            is not None
        )


def run(rid):
    with db() as con:
        row = con.execute("SELECT * FROM runs WHERE id=?", (rid,)).fetchone()
        if not row:
            raise ValueError("分析版本不存在")
        return {**dict(row), **json.loads(row["body"])}


def outcome_findings(t, run):
    spec = t["spec"]
    result = run["result"] if run else {}
    certainty = t["certainty"]
    context = dict(
        outcome=spec["outcome"] or spec["metric"],
        route=spec["route"],
        metric=spec["metric"],
        population=spec["population"],
        comparison=spec["comparison"],
        timepoint=spec["timepoint"],
        unit=spec["unit"],
        method=result.get("method"),
        studies=result.get("k"),
        effect_count=result.get("effect_count"),
        prediction_lo=(result.get("prediction_HK") or [None, None])[0],
        prediction_hi=(result.get("prediction_HK") or [None, None])[1],
        run=run["id"] if run else None,
        certainty_framework=certainty.get("评价框架") if run else None,
        certainty_grade=certainty.get("最终等级") if run else None,
        certainty_rationale=certainty.get("其他理由") if run else None,
    )
    rows = estimates(result) if run else []
    if rows:
        return [dict(context, status="estimated", **row) for row in rows]
    return [
        dict(
            context,
            status="descriptive" if run else "pending",
            component=None,
            estimate=None,
            lo=None,
            hi=None,
        )
    ]


def counts(p):
    reports = p["reports"]
    if not reports:
        return None
    n = sum(len(r["records"]) for r in reports)
    sought = [r for r in reports if r["screen"] == "include"]
    retrieved = [r for r in sought if r["files"]]
    included = [r for r in retrieved if r["full"] == "include"]
    return dict(
        identified=n,
        duplicates=n - len(reports),
        unique=len(reports),
        screened=sum(r["screen"] in ("include", "exclude") for r in reports),
        excluded=sum(r["screen"] == "exclude" for r in reports),
        sought=len(sought),
        retrieved=len(retrieved),
        missing=len(sought) - len(retrieved),
        excluded_full=sum(r["full"] == "exclude" for r in retrieved),
        included_reports=len(included),
        studies=len({s.casefold() for r in included for s in r["studies"]}),
    )


def review(p):
    blockers = []
    notes = []
    runs = {}
    if p["entry"] != "table" and not p["reports"]:
        blockers.append("尚未导入研究报告")
    if p["entry"] == "table":
        notes.append("已有数据分析，检索与筛选不作完整性声明")
    if not p["protocol"]:
        notes.append("尚未登记研究方案")
    for b in p["searches"]:
        if b["status"] != "complete":
            notes.append(b["db"] + " 检索状态 " + b["status"])
    included = set()
    for r in p["reports"]:
        rid = r["id"]
        if r["screen"] not in ("exclude", "include"):
            blockers.append(rid + " 初筛待决定")
        elif r["screen"] == "include":
            if r["full"] not in ("include", "exclude", "unavailable"):
                blockers.append(rid + " 全文待决定")
            if r["full"] in ("include", "exclude") and not r["files"]:
                blockers.append(rid + " 缺全文依据，无法标为已审查")
            if r["full"] == "include":
                if not r["studies"]:
                    blockers.append(rid + " 请关联研究 ID")
                included.update((rid, s.casefold()) for s in r["studies"])
        if (
            r["screen"] == "exclude" or r["full"] in ("exclude", "unavailable")
        ) and not r["reason"]:
            blockers.append(rid + " 缺少排除或未获全文原因")
        if r.get("missing_pages"):
            notes.append(rid + " 存在未成功解析的页面")
        if (
            p["strict"]
            and r["screen"] == "include"
            and r["full"] != "unavailable"
            and not r.get("verified")
        ):
            blockers.append(rid + " 需完成独立全文复核")
    for t in p["tasks"]:
        name = t["spec"]["outcome"] or t["spec"]["metric"]
        run_item = latest(p, t)
        if not run_item:
            blockers.append(name + " 缺少当前版本的计算结果")
        else:
            runs[t["id"]] = run_item["id"]
            result = run_item["result"]
            notes.extend(name + " · " + w for w in result["warnings"])
            for scenario in result.get("scenarios", []):
                label = name + " · " + scenario["name"]
                if scenario["status"] == "unavailable":
                    notes.append(label + " · " + scenario["detail"])
                if scenario.get("registered") == "after_first_run":
                    notes.append(label + " · 首次计算后补录的敏感性分析")
                if scenario.get("missing_components"):
                    notes.append(
                        label
                        + " · 缺少合并结果 "
                        + "、".join(scenario["missing_components"])
                    )
        if t["candidates"]:
            blockers.append(name + " 有未处理的 AI 候选")
        if p["strict"] and t.get("verified") != digest(t["rows"]):
            blockers.append(name + " 需独立复核提取数据")
        if not t["appraisal"]:
            notes.append(name + " 未完成偏倚评价")
        study_ids = {str(row.get("study_id", "")) for row in t["rows"]}
        if t["appraisal"] and (
            set(t["appraisal"]) != study_ids
            or any(
                not row.get("依据与原文定位") or not row.get("总体判断")
                for row in t["appraisal"].values()
            )
        ):
            notes.append(name + " 部分研究缺评价、总体判断或依据")
        if set(t["appraisal"]) - study_ids:
            blockers.append(name + " 有已移除研究的偏倚评价，请重新保存评价")
        if not t["certainty"]:
            notes.append(name + " 未完成证据确定性评价")
        for row in t["rows"]:
            if (row.get("report_id") or p["entry"] != "table") and (
                row.get("report_id"),
                str(row.get("study_id", "")).casefold(),
            ) not in included:
                blockers.append(
                    name
                    + " 请核对报告与已纳入研究的对应关系 "
                    + str(row.get("study_id", ""))
                )
            if row.get("legacy_scale"):
                blockers.append(name + " 历史 HR 尺度待核实")
    with db() as con:
        c = con.execute(
            "SELECT body FROM checks WHERE pid=? AND rev=?", (p["id"], p["rev"])
        ).fetchone()
    checked = json.loads(c[0]) if c else None
    if checked and checked["runs"] != runs:
        checked = None
    return dict(
        blockers=list(dict.fromkeys(blockers)),
        notes=list(dict.fromkeys(notes)),
        runs=runs,
        confirmed=checked,
    )


def confirm(p, name, reason):
    report = review(p)
    if report["blockers"]:
        raise ValueError("仍有未处理事项")
    if not name.strip() or not reason.strip():
        raise ValueError("请填写复核人及处理说明")
    check = dict(
        name=name,
        reason=reason,
        runs=report["runs"],
        stamp=now(),
        rev=p["rev"],
        strict=p["strict"],
    )
    with db() as con:
        con.execute(
            "INSERT OR REPLACE INTO checks VALUES(?,?,?,?)",
            (p["id"], p["rev"], now(), encode(check)),
        )
    return check


def detail(p):
    c = counts(p)
    v = review(p)
    results = {t["id"]: latest(p, t) for t in p["tasks"]}
    with db() as con:
        history = [
            dict(r)
            for r in con.execute(
                "SELECT rev,reason,stamp FROM revisions WHERE pid=? ORDER BY rev DESC LIMIT 50",
                (p["id"],),
            )
        ]
        jobs = []
        for r in con.execute(
            "SELECT id,status,stamp,body FROM jobs WHERE pid=? ORDER BY rowid DESC LIMIT 20",
            (p["id"],),
        ):
            body = unpack(r["body"])
            jobs.append(
                dict(
                    id=r["id"],
                    status=r["status"],
                    stamp=r["stamp"],
                    target=body.get("opinion", {}).get("target"),
                    step=body.get("step") or body.get("options", {}).get("until"),
                )
            )
        archived_row = con.execute(
            "SELECT archived_at FROM archived_projects WHERE pid=?", (p["id"],)
        ).fetchone()
    complete = [
        True,
        bool(p["protocol"]),
        any(p["queries"].values()),
        bool(c),
        bool(c and p.get("dedup_confirmed")),
        bool(c and c["screened"] == c["unique"]),
        bool(
            c
            and all(
                r["screen"] == "exclude"
                or r["screen"] == "include"
                and r["full"] != "pending"
                for r in p["reports"]
            )
        ),
        all(t["rows"] for t in p["tasks"]),
        all(t["appraisal"] for t in p["tasks"]),
        all(results.values()),
        all(results.values()),
        all(t["certainty"] for t in p["tasks"]),
        bool(v["confirmed"]),
        False,
    ]
    return dict(
        **p,
        counts=c,
        review=v,
        results=results,
        outcomes=[
            dict(task=t["id"], **row)
            for t in p["tasks"]
            for row in outcome_findings(t, results[t["id"]])
        ],
        history=history,
        jobs=jobs,
        archived=bool(archived_row),
        archived_at=archived_row["archived_at"] if archived_row else None,
        workflow=[
            dict(
                step=i,
                label=label,
                status="skip"
                if p["entry"] == "table" and 3 <= i <= 7 and not c
                else "done"
                if complete[i - 1]
                else "ready"
                if i == 14 and v["confirmed"]
                else "pending",
            )
            for i, label in enumerate(ROUTES[p["route"]]["steps"], 1)
        ],
    )
