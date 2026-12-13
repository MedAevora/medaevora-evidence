"""MedAevora Evidence V9 End-to-End Project Pipeline (Projects, Queries, Sources, bib-dedupe, Screening, PRISMA, Extraction, Meta-Analysis)."""
from __future__ import annotations

import csv
import datetime as dt
import html
import hashlib
import json
import re
import shutil
import threading
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Any

from ..catalog import DB
from ..core import doi as clean_doi, dump, norm, now, read
from ..v7 import advanced, meta
from ..v84 import statistics as v84_stats
from ..v86 import forest
from .config import ensure_workspace

ALL_SOURCES = list(DB.keys()) + ["openalex", "europepmc", "clinicaltrials", "epistemonikos", "chictr", "crossref", "scholar", "manual"]
_PROJ_LOCKS: dict[str, threading.RLock] = {}
_PROJ_LOCKS_GUARD = threading.Lock()


def _proj_lock(project_id: str) -> threading.RLock:
    with _PROJ_LOCKS_GUARD:
        return _PROJ_LOCKS.setdefault(project_id, threading.RLock())


def _proj_dir(project_id: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", project_id):
        raise ValueError("项目 ID 仅允许 1-64 位英文数字、下划线或连字符")
    ws = ensure_workspace()
    p = ws / project_id
    if not p.is_dir():
        raise ValueError(f"项目 {project_id} 不存在")
    return p


def _v9(p: Path) -> Path:
    d = p / "v9"
    d.mkdir(parents=True, exist_ok=True)
    (d / "sources").mkdir(exist_ok=True)
    (d / "fulltext").mkdir(exist_ok=True)
    return d


def _read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def list_projects() -> list[dict[str, Any]]:
    ws = ensure_workspace()
    out = []
    for d in sorted(ws.iterdir()):
        if not d.is_dir() or d.name.startswith("."):
            continue
        meta_f = d / "v9" / "project.json"
        if meta_f.exists():
            info = _read_json(meta_f, {})
        elif (d / "protocol.json").exists():
            proto = _read_json(d / "protocol.json", {})
            info = {
                "id": d.name,
                "title": proto.get("title") or d.name,
                "framework": proto.get("framework") or "PICOS",
                "approved": proto.get("status") == "approved",
                "created_at": proto.get("created_at") or "",
            }
        else:
            continue
        src_dir = d / "v9" / "sources"
        raw_cnt = 0
        if src_dir.exists():
            for sf in src_dir.glob("*.json"):
                raw_cnt += len(_read_json(sf, {}).get("records", []))
        dedup = _read_json(d / "v9" / "dedup.json", {})
        scr = _read_json(d / "v9" / "screening.json", {})
        ext = _read_json(d / "v9" / "extraction.json", {})
        out.append({
            "id": d.name,
            "title": info.get("title") or d.name,
            "framework": info.get("framework") or "PICOS",
            "approved": bool(info.get("approved")),
            "raw_count": raw_cnt,
            "unique_count": dedup.get("unique_total", 0),
            "included_count": sum(1 for v in scr.get("decisions", {}).values() if v.get("decision") == "include"),
            "extracted_count": len(ext.get("studies", [])),
            "updated_at": info.get("updated_at") or info.get("created_at") or "",
        })
    return out


def create_project(project_id: str, title: str, question: str = "", framework: str = "PICOS", protocol: dict[str, Any] | None = None) -> dict[str, Any]:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", project_id):
        raise ValueError("项目 ID 仅允许 1-64 位英文数字、下划线或连字符")
    ws = ensure_workspace()
    p = ws / project_id
    if p.exists():
        raise ValueError(f"项目 {project_id} 已存在")
    p.mkdir(parents=True)
    for sub in ("strategies", "recipes", "runs", "outputs"):
        (p / sub).mkdir(exist_ok=True)
    d = _v9(p)
    proto = protocol or {
        "title": title or project_id,
        "framework": framework,
        "population": "",
        "intervention_or_exposure": "",
        "comparator": "",
        "primary_outcomes": [],
        "secondary_outcomes": [],
        "study_designs": ["Randomized Controlled Trial"],
        "inclusion_criteria": [],
        "exclusion_criteria": [],
        "date_range": {"start": "2000-01-01", "end": str(dt.date.today())},
        "languages": ["English", "Chinese"],
    }
    proj = {
        "id": project_id,
        "title": title or proto.get("title") or project_id,
        "question": question,
        "framework": framework,
        "protocol": proto,
        "approved": False,
        "approved_by": "",
        "approved_at": "",
        "created_at": now(),
        "updated_at": now(),
    }
    dump(d / "project.json", proj)
    # Also write compatible protocol.json & query stubs
    dump(p / "protocol.json", {**proto, "status": "draft"})
    dump(d / "queries.json", {"queries": {k: {"query": "", "notes": "", "preflight_hits": None} for k in ALL_SOURCES if k != "manual"}})
    dump(d / "screening.json", {"decisions": {}, "ai_predictions": {}, "fulltext_status": {}})
    dump(d / "extraction.json", {"studies": [], "metric": "OR", "zero_policy": "0.5_all_cells", "outcome": ""})
    return proj


def delete_project(project_id: str) -> dict[str, Any]:
    p = _proj_dir(project_id)
    ws = ensure_workspace().resolve()
    resolved = p.resolve()
    if resolved == ws or not resolved.is_relative_to(ws):
        raise ValueError("拒绝删除工作区外路径")
    shutil.rmtree(resolved)
    return {"ok": True, "deleted": project_id}


def rename_project(project_id: str, title: str) -> dict[str, Any]:
    p = _proj_dir(project_id)
    d = _v9(p)
    proj = _read_json(d / "project.json", {"id": project_id, "created_at": now()})
    proj["title"] = title.strip() or project_id
    proj["updated_at"] = now()
    dump(d / "project.json", proj)
    return proj


def input_digest(d):
    h = hashlib.sha256()
    for path in [d / name for name in ("project.json","queries.json","dedup.json","screening.json","extraction.json")] + sorted((d/"sources").glob("*.json")):
        if path.is_file():
            content = path.read_bytes()
            if path.name == "extraction.json":
                obj = json.loads(content)
                obj.pop("updated_at", None)
                content = json.dumps(obj, sort_keys=True).encode()
            h.update(hashlib.sha256(content).digest())
    return h.hexdigest()


def current_result(d, name):
    result = _read_json(d / name, None)
    return result if result and result.get("input_digest") == input_digest(d) else None


def get_project_detail(project_id: str) -> dict[str, Any]:
    p = _proj_dir(project_id)
    d = _v9(p)
    proj = _read_json(d / "project.json", {"id": project_id, "title": project_id, "protocol": _read_json(p / "protocol.json", {})})
    queries = _read_json(d / "queries.json", {"queries": {}})
    sources = {}
    for db in ALL_SOURCES:
        sf = d / "sources" / f"{db}.json"
        if sf.exists():
            sd = _read_json(sf, {})
            sources[db] = {
                "hits": sd.get("hits"),
                "count": len(sd.get("records", [])),
                "channel": sd.get("channel", ""),
                "updated_at": sd.get("updated_at", ""),
                "files": sd.get("files", []),
                "broadened": bool(sd.get("broadened")),
                "original_hits": sd.get("original_hits"),
                "relax_reason": sd.get("relax_reason", ""),
                "used_query": sd.get("used_query", ""),
            }
    dedup = _read_json(d / "dedup.json", {})
    screening = _read_json(d / "screening.json", {"decisions": {}, "ai_predictions": {}, "fulltext_status": {}})
    extraction = _read_json(d / "extraction.json", {"studies": [], "metric": "OR", "zero_policy": "0.5_all_cells", "outcome": ""})
    analysis_latest = current_result(d, "analysis_latest.json")
    nma_latest = current_result(d, "nma_latest.json")
    prisma = compute_prisma(p)
    return {
        "project": proj,
        "queries": queries.get("queries", {}),
        "press_notes": queries.get("press_notes", ""),
        "sources": sources,
        "dedup_summary": {k: dedup.get(k) for k in ("raw_total", "duplicates_removed", "unique_total", "per_db_counts", "updated_at") if k in dedup},
        "dedup_groups": dedup.get("duplicate_groups", [])[:200],
        "unique_records": dedup.get("unique_records", []),
        "screening": screening,
        "extraction": extraction,
        "analysis_latest": analysis_latest,
        "nma_latest": nma_latest,
        "prisma": prisma,
    }


def save_protocol(project_id: str, title: str, question: str, protocol: dict[str, Any], approve_by: str | None = None) -> dict[str, Any]:
    p = _proj_dir(project_id)
    d = _v9(p)
    proj = _read_json(d / "project.json", {"id": project_id, "created_at": now()})
    proj["title"] = title or proj.get("title") or project_id
    proj["question"] = question
    proj["protocol"] = protocol
    proj["updated_at"] = now()
    if approve_by:
        proj["approved"] = True
        proj["approved_by"] = approve_by
        proj["approved_at"] = now()
    dump(d / "project.json", proj)
    dump(p / "protocol.json", {**protocol, "status": "approved" if proj.get("approved") else "draft"})
    return proj


def save_queries(project_id: str, queries: dict[str, Any], press_notes: str = "") -> dict[str, Any]:
    from .llm import lint_queries

    with _proj_lock(project_id):
        p = _proj_dir(project_id)
        d = _v9(p)
        cur = _read_json(d / "queries.json", {"queries": {}})
        for db, val in queries.items():
            if isinstance(val, dict):
                cur["queries"].setdefault(db, {}).update(val)
            elif isinstance(val, str):
                cur["queries"].setdefault(db, {})["query"] = val
        lint_queries(cur["queries"])
        if press_notes:
            cur["press_notes"] = press_notes
        cur["updated_at"] = now()
        dump(d / "queries.json", cur)
        return cur


def save_source_records(
    project_id: str,
    db: str,
    records: list[dict[str, Any]],
    hits: int | None = None,
    channel: str = "api",
    filename: str | None = None,
    append: bool = False,
    extra_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    with _proj_lock(project_id):
        p = _proj_dir(project_id)
        d = _v9(p)
        sf = d / "sources" / f"{db}.json"
        existing = _read_json(sf, {"database": db, "records": [], "files": []}) if append else {"database": db, "records": [], "files": []}
        existing_recs = existing.get("records", [])
        seen_ids = {r.get("id") for r in existing_recs if r.get("id")}
        added = 0
        for r in records:
            rec = dict(r)
            rec["database"] = db
            if not append or rec.get("id") not in seen_ids:
                existing_recs.append(rec)
                if rec.get("id"):
                    seen_ids.add(rec["id"])
                added += 1
        files = list(existing.get("files", []))
        if filename and filename not in files:
            files.append(filename)
        eff_hits = hits if hits is not None else (existing.get("hits") if append and existing.get("hits") is not None else len(existing_recs))
        meta = extra_meta or {}
        payload = {
            "database": db,
            "channel": channel,
            "hits": eff_hits,
            "records": existing_recs,
            "files": files,
            "broadened": bool(meta.get("broadened")),
            "original_hits": meta.get("original_hits"),
            "relax_reason": meta.get("relax_reason", ""),
            "used_query": meta.get("used_query", ""),
            "updated_at": now(),
        }
        dump(sf, payload)
        return {
            "database": db,
            "count": len(existing_recs),
            "added": added,
            "hits": payload["hits"],
            "broadened": payload["broadened"],
            "original_hits": payload["original_hits"],
            "relax_reason": payload["relax_reason"],
            "used_query": payload["used_query"],
        }


def deduplicate_project(project_id: str) -> dict[str, Any]:
    """Deduplicate all retrieved records across 10+ databases using DOI/PMID/Title + bib-dedupe entity resolution."""
    p = _proj_dir(project_id)
    d = _v9(p)
    all_rows: list[dict[str, Any]] = []
    per_db: dict[str, int] = {}
    for sf in sorted((d / "sources").glob("*.json")):
        sd = _read_json(sf, {})
        db = sd.get("database") or sf.stem
        recs = sd.get("records", [])
        if not recs:
            continue
        per_db[db] = len(recs)
        for i, r in enumerate(recs):
            row = dict(r)
            row["record_key"] = f"{db}:{i}:{row.get('id') or i}"
            row["source_db"] = db
            all_rows.append(row)

    if not all_rows:
        raise ValueError("尚未检索或导入任何文献记录，请先在「多库检索与文献获取」获取文献。")

    # Build union-find clusters
    parent = list(range(len(all_rows)))
    reasons: dict[tuple[int, int], set[str]] = defaultdict(set)

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int, reason: str) -> None:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[rj] = ri
        reasons[(min(i, j), max(i, j))].add(reason)

    # Pass 1: Exact DOI, PMID, Normalized Title
    idx_doi: dict[str, int] = {}
    idx_pmid: dict[str, int] = {}
    idx_title: dict[str, int] = {}
    for i, r in enumerate(all_rows):
        dv = clean_doi(r.get("doi") or "")
        pv = str(r.get("pmid") or "").strip()
        tv = norm(r.get("title") or "")
        if dv:
            if dv in idx_doi:
                union(idx_doi[dv], i, "DOI一致")
            else:
                idx_doi[dv] = i
        if re.fullmatch(r"[1-9][0-9]*", pv):
            if pv in idx_pmid:
                union(idx_pmid[pv], i, "PMID一致")
            else:
                idx_pmid[pv] = i
        if len(tv) >= 12:
            if tv in idx_title:
                union(idx_title[tv], i, "标题标准化一致")
            else:
                idx_title[tv] = i

    # Pass 2: CoLRev bib-dedupe for near-duplicate titles/authors/years (if >=2 records)
    if len(all_rows) >= 2:
        try:
            import pandas as pd
            from bib_dedupe.bib_dedupe import prep, block, match

            df = pd.DataFrame([
                {
                    "ID": str(i),
                    "ENTRYTYPE": "article",
                    "title": r.get("title") or "",
                    "author": (r.get("authors") or "").replace("; ", " and "),
                    "year": r.get("year") or "",
                    "journal": r.get("journal") or "",
                    "doi": clean_doi(r.get("doi") or ""),
                    "volume": r.get("volume") or "",
                    "number": r.get("issue") or "",
                    "pages": r.get("pages") or "",
                    "abstract": r.get("abstract") or "",
                }
                for i, r in enumerate(all_rows)
            ])
            prepped = prep(df, verbosity_level=0, cpu=1)
            pairs = block(prepped, verbosity_level=0, cpu=1)
            if not pairs.empty:
                matched = match(pairs, verbosity_level=0, cpu=1)
                if not matched.empty and "duplicate_label" in matched.columns:
                    for _, mrow in matched.iterrows():
                        if mrow["duplicate_label"] == "duplicate":
                            i1 = int(mrow["ID_1"])
                            i2 = int(mrow["ID_2"])
                            union(i1, i2, "bib-dedupe智能匹配")
        except Exception:
            # Fallback fuzzy match via rapidfuzz for same year + similar title
            try:
                from rapidfuzz import fuzz
                by_yr: dict[str, list[int]] = defaultdict(list)
                for i, r in enumerate(all_rows):
                    by_yr[str(r.get("year") or "")].append(i)
                for yr, idxs in by_yr.items():
                    if len(idxs) > 400:
                        continue
                    for a_pos in range(len(idxs)):
                        for b_pos in range(a_pos + 1, len(idxs)):
                            i1, i2 = idxs[a_pos], idxs[b_pos]
                            if find(i1) == find(i2):
                                continue
                            t1, t2 = norm(all_rows[i1].get("title") or ""), norm(all_rows[i2].get("title") or "")
                            if len(t1) > 15 and len(t2) > 15 and fuzz.ratio(t1, t2) >= 94:
                                union(i1, i2, "标题高相似度")
            except Exception:
                pass

    clusters: dict[int, list[int]] = defaultdict(list)
    for i in range(len(all_rows)):
        clusters[find(i)].append(i)

    unique_records: list[dict[str, Any]] = []
    duplicate_groups: list[dict[str, Any]] = []
    for root_i, member_idxs in clusters.items():
        members = [all_rows[i] for i in member_idxs]
        # Pick the richest record (preferring one with abstract + DOI + PMID + PMCID)
        rep = dict(
            max(
                members,
                key=lambda r: (
                    bool((r.get("abstract") or "").strip()),
                    bool((r.get("doi") or "").strip()),
                    bool((r.get("pmid") or "").strip()),
                    bool((r.get("pmcid") or "").strip()),
                    sum(bool(str(v).strip()) for v in r.values()),
                ),
            )
        )
        # Enrich representative with abstract/doi/pmid/pmcid/oa_pdf_url/url from siblings if missing
        for m in members:
            if len((m.get("abstract") or "").strip()) > len((rep.get("abstract") or "").strip()):
                rep["abstract"] = m["abstract"]
            for fld in ("doi", "pmid", "pmcid", "oa_pdf_url", "url", "journal", "year"):
                if not rep.get(fld) and m.get(fld):
                    rep[fld] = m[fld]
        dbs = sorted({m["source_db"] for m in members})
        rep["source_databases"] = ", ".join(dbs)
        rep["duplicate_count"] = len(members) - 1
        unique_records.append(rep)
        if len(members) > 1:
            group_reasons = sorted({rs for i in member_idxs for j in member_idxs if i < j for rs in reasons.get((i, j), [])}) or ["自动去重归并"]
            duplicate_groups.append({
                "representative_key": rep["record_key"],
                "title": rep.get("title", ""),
                "databases": dbs,
                "count": len(members),
                "reasons": group_reasons,
            })

    # Carry forward any existing screening decisions, AI predictions, fulltext links, and extraction rows
    # when re-deduplication after adding new databases (e.g. PubMed) shifts a cluster's representative_key.
    old_dedup = _read_json(d / "dedup.json", {})
    old_rk_meta: dict[str, tuple[str, str, str]] = {}
    for ur in old_dedup.get("unique_records") or []:
        old_rk_meta[ur["record_key"]] = (
            clean_doi(ur.get("doi") or ""),
            str(ur.get("pmid") or "").strip(),
            norm(ur.get("title") or ""),
        )

    doi_to_rep: dict[str, str] = {}
    pmid_to_rep: dict[str, str] = {}
    title_to_rep: dict[str, str] = {}
    member_to_rep: dict[str, str] = {}
    for root_i, member_idxs in clusters.items():
        members = [all_rows[i] for i in member_idxs]
        # Match rep_key built in the loop above (clusters iteration order is identical, recompute deterministically)
        rep_cand = max(
            members,
            key=lambda r: (
                bool((r.get("abstract") or "").strip()),
                bool((r.get("doi") or "").strip()),
                bool((r.get("pmid") or "").strip()),
                bool((r.get("pmcid") or "").strip()),
                sum(bool(str(v).strip()) for v in r.values()),
            ),
        )
        new_rk = rep_cand["record_key"]
        for m in members:
            member_to_rep[m["record_key"]] = new_rk
            dv = clean_doi(m.get("doi") or "")
            pv = str(m.get("pmid") or "").strip()
            tv = norm(m.get("title") or "")
            if dv:
                doi_to_rep[dv] = new_rk
            if pv:
                pmid_to_rep[pv] = new_rk
            if len(tv) >= 12:
                title_to_rep[tv] = new_rk

    def _remap_rk(old_rk: str) -> str:
        if old_rk in member_to_rep:
            return member_to_rep[old_rk]
        dv, pv, tv = old_rk_meta.get(old_rk, ("", "", ""))
        if dv and dv in doi_to_rep:
            return doi_to_rep[dv]
        if pv and pv in pmid_to_rep:
            return pmid_to_rep[pv]
        if len(tv) >= 12 and tv in title_to_rep:
            return title_to_rep[tv]
        return old_rk

    scr_f = d / "screening.json"
    if scr_f.exists():
        scr = _read_json(scr_f, {"decisions": {}, "ai_predictions": {}, "fulltext_status": {}})
        changed_scr = False
        for sec in ("decisions", "ai_predictions", "fulltext_status"):
            old_map = scr.get(sec) or {}
            new_map: dict[str, Any] = {}
            for k, v in old_map.items():
                nk = _remap_rk(k)
                if nk != k:
                    changed_scr = True
                if nk not in new_map or k == nk:
                    new_map[nk] = v
            scr[sec] = new_map
        if changed_scr:
            dump(scr_f, scr)

    ext_f = d / "extraction.json"
    if ext_f.exists():
        ext = _read_json(ext_f, {})
        changed_ext = False
        for st in ext.get("studies") or []:
            ork = st.get("record_key") or ""
            if ork and not ork.startswith("manual:"):
                nrk = _remap_rk(ork)
                if nrk != ork:
                    st["record_key"] = nrk
                    changed_ext = True
        if changed_ext:
            dump(ext_f, ext)

    out = {
        "raw_total": len(all_rows),
        "unique_total": len(unique_records),
        "duplicates_removed": len(all_rows) - len(unique_records),
        "per_db_counts": per_db,
        "unique_records": unique_records,
        "duplicate_groups": duplicate_groups,
        "updated_at": now(),
    }
    dump(d / "dedup.json", out)
    return {k: v for k, v in out.items() if k != "unique_records"} | {"unique_count": len(unique_records)}


def save_screening_decision(project_id: str, decisions: list[dict[str, Any]], is_ai: bool = False) -> dict[str, Any]:
    p = _proj_dir(project_id)
    d = _v9(p)
    scr = _read_json(d / "screening.json", {"decisions": {}, "ai_predictions": {}, "fulltext_status": {}})
    target = scr["ai_predictions"] if is_ai else scr["decisions"]
    for item in decisions:
        rk = item["record_key"]
        target[rk] = {
            "decision": item["decision"],
            "reason": item.get("reason", ""),
            "locator": item.get("locator", "title"),
            "quote": item.get("quote", ""),
            "confidence": item.get("confidence"),
            "model": item.get("model", ""),
            "updated_at": now(),
        }
    dump(d / "screening.json", scr)
    return compute_prisma(p)


def save_fulltext_record(project_id: str, record_key: str, filename: str, source: str) -> None:
    p = _proj_dir(project_id)
    d = _v9(p)
    scr = _read_json(d / "screening.json", {"decisions": {}, "ai_predictions": {}, "fulltext_status": {}})
    scr.setdefault("fulltext_status", {})[record_key] = {"file": filename, "source": source, "at": now()}
    dump(d / "screening.json", scr)


def import_manual_pdf_records(project_id: str, uploaded_items: list[dict[str, Any]]) -> dict[str, Any]:
    """Batch-import selected local PDFs, matching existing studies first to avoid duplicate rows."""
    import difflib
    import hashlib
    from . import fulltext_v9

    if not uploaded_items:
        raise ValueError("未选择任何 PDF 文件")

    def _pdf_sha(fpath: Path) -> str:
        try:
            return hashlib.sha256(fpath.read_bytes()).hexdigest()
        except OSError:
            return ""

    def _fuzzy_sim(a: str, b: str) -> float:
        if not a or not b:
            return 0.0
        try:
            from rapidfuzz import fuzz
            return float(fuzz.ratio(a, b))
        except Exception:
            return difflib.SequenceMatcher(None, a, b).ratio() * 100.0

    with _proj_lock(project_id):
        p = _proj_dir(project_id)
        d = _v9(p)
        ft_dir = fulltext_v9.fulltext_dir(p)
        unique_recs = _read_json(d / "dedup.json", {}).get("unique_records") or []
        scr = _read_json(d / "screening.json", {"decisions": {}, "ai_predictions": {}, "fulltext_status": {}})
        decs = scr.setdefault("decisions", {})
        ft_map = scr.setdefault("fulltext_status", {})

        # Build prioritized lookup structures (included studies win ties)
        ordered_recs = sorted(
            enumerate(unique_recs),
            key=lambda item: (0 if (decs.get(item[1].get("record_key"), {}) or {}).get("decision") == "include" else 1, item[0]),
        )
        doi_idx: dict[str, dict[str, Any]] = {}
        pmid_idx: dict[str, dict[str, Any]] = {}
        title_list: list[tuple[str, dict[str, Any]]] = []
        sha_idx: dict[str, dict[str, Any]] = {}
        rec_by_rk: dict[str, dict[str, Any]] = {}

        for _, ur in ordered_recs:
            rk = ur.get("record_key") or ""
            rec_by_rk[rk] = ur
            dv = clean_doi(ur.get("doi") or "")
            pv = str(ur.get("pmid") or "").strip()
            tv = norm(ur.get("title") or "")
            if dv and dv not in doi_idx:
                doi_idx[dv] = ur
            if re.fullmatch(r"[1-9][0-9]*", pv) and pv not in pmid_idx:
                pmid_idx[pv] = ur
            if len(tv) >= 10:
                title_list.append((tv, ur))
            ft_entry = ft_map.get(rk)
            if ft_entry and ft_entry.get("file"):
                f_sha = ft_entry.get("sha256") or _pdf_sha(ft_dir / Path(ft_entry["file"]).name)
                if f_sha and f_sha not in sha_idx:
                    sha_idx[f_sha] = ur

        new_recs: list[dict[str, Any]] = []
        pdf_meta_by_id: dict[str, dict[str, Any]] = {}
        matched_existing: list[dict[str, Any]] = []
        skipped_duplicates: list[dict[str, Any]] = []
        new_added: list[dict[str, Any]] = []
        scanned_warnings: list[str] = []
        seen_batch_hashes: set[str] = set()

        for idx_item, item in enumerate(uploaded_items):
            fname = Path(str(item.get("filename") or "paper.pdf")).name
            content = item.get("content") or b""
            if content[:5] != b"%PDF-":
                raise ValueError(f"文件 {fname} 不是有效 PDF（文件头不是 %PDF-）。")
            sha_hex = hashlib.sha256(content).hexdigest()
            if sha_hex in seen_batch_hashes:
                skipped_duplicates.append({"filename": fname, "record_key": "", "title": fname, "reason": "本次批量选择的多个文件中存在完全相同的 PDF"})
                continue
            seen_batch_hashes.add(sha_hex)

            tmp_dest = ft_dir / f"_tmp_up_{sha_hex[:16]}_{idx_item}.pdf"
            tmp_dest.write_bytes(content)
            try:
                parsed = fulltext_v9.extract_pdf_structured(tmp_dest)
                if parsed.get("likely_scanned"):
                    scanned_warnings.append(fname)

                stem = Path(fname).stem
                guess_doi = clean_doi(parsed.get("guess_doi") or "")
                fn_doi_m = re.search(r"(10\.\d{4,9}[/_][^\s,;]+)", stem)
                fn_doi = clean_doi(fn_doi_m.group(1).replace("_", "/")) if fn_doi_m else ""
                ft_head = (parsed.get("full_text") or "")[:6000]
                pmid_cands = re.findall(r"\bPMID[:\s#]*([1-9]\d{4,9})\b", ft_head, flags=re.I)
                if re.fullmatch(r"[1-9]\d{5,9}", stem):
                    pmid_cands.append(stem)

                norm_guess_title = norm(parsed.get("guess_title") or "")
                norm_ft_head = norm(ft_head)
                norm_stem = norm(stem)

                matched_rec: dict[str, Any] | None = None
                match_reason = ""
                if sha_hex in sha_idx:
                    matched_rec = sha_idx[sha_hex]
                    match_reason = "文件内容 (SHA256) 完全一致"
                elif guess_doi and guess_doi in doi_idx:
                    matched_rec = doi_idx[guess_doi]
                    match_reason = f"DOI 匹配 ({guess_doi})"
                elif fn_doi and fn_doi in doi_idx:
                    matched_rec = doi_idx[fn_doi]
                    match_reason = f"文件名 DOI 匹配 ({fn_doi})"
                else:
                    for pm in pmid_cands:
                        if pm in pmid_idx:
                            matched_rec = pmid_idx[pm]
                            match_reason = f"PMID 匹配 ({pm})"
                            break

                if matched_rec is None:
                    best_score = 0.0
                    best_rec: dict[str, Any] | None = None
                    best_reason = ""
                    g_yr = str(parsed.get("guess_year") or "").strip()
                    for tv, ur in title_list:
                        u_yr = str(ur.get("year") or "").strip()
                        if norm_guess_title and tv == norm_guess_title:
                            matched_rec = ur
                            match_reason = "正文标题完全匹配"
                            break
                        if len(tv) >= 16 and norm_ft_head and tv in norm_ft_head:
                            matched_rec = ur
                            match_reason = "PDF 首页包含已有文献完整标题"
                            break
                        sim_title = _fuzzy_sim(tv, norm_guess_title) if len(norm_guess_title) >= 12 else 0.0
                        sim_stem = _fuzzy_sim(tv, norm_stem) if len(norm_stem) >= 12 else 0.0
                        sim = max(sim_title, sim_stem)
                        if sim >= 84.0 and (not g_yr or not u_yr or abs(int(g_yr) - int(u_yr)) <= 1 if (g_yr.isdigit() and u_yr.isdigit()) else True):
                            if sim > best_score:
                                best_score = sim
                                best_rec = ur
                                best_reason = f"标题高相似度匹配 ({sim:.0f}%)"
                    if matched_rec is None and best_rec is not None:
                        matched_rec = best_rec
                        match_reason = best_reason

                if matched_rec is not None:
                    rk = matched_rec["record_key"]
                    existing_ft = ft_map.get(rk)
                    existing_sha = ""
                    if existing_ft and existing_ft.get("file"):
                        existing_sha = existing_ft.get("sha256") or _pdf_sha(ft_dir / Path(existing_ft["file"]).name)

                    if rk not in decs:
                        decs[rk] = {
                            "decision": "uncertain",
                            "reason": f"PDF 匹配，待全文审查 ({fname} · {match_reason})",
                            "locator": "fulltext",
                            "quote": "",
                            "confidence": 1.0,
                            "model": "manual-pdf",
                            "updated_at": now(),
                        }

                    if existing_ft and existing_sha and existing_sha == sha_hex:
                        tmp_dest.unlink(missing_ok=True)
                        skipped_duplicates.append({
                            "filename": fname,
                            "record_key": rk,
                            "title": matched_rec.get("title") or "",
                            "match_by": match_reason,
                            "reason": "该文献已关联完全相同的 PDF，已跳过重复写入",
                        })
                    else:
                        key_id = fulltext_v9.safe_key(rk)
                        dest_name = f"{key_id}.pdf"
                        dest_path = ft_dir / dest_name
                        tmp_dest.replace(dest_path)
                        ft_map[rk] = {
                            "file": dest_name,
                            "source": "manual-pdf-matched",
                            "orig_filename": fname,
                            "sha256": sha_hex,
                            "likely_scanned": parsed.get("likely_scanned", False),
                            "chars": parsed.get("chars", 0),
                            "at": now(),
                        }
                        sha_idx[sha_hex] = matched_rec
                        matched_existing.append({
                            "filename": fname,
                            "record_key": rk,
                            "title": matched_rec.get("title") or "",
                            "match_by": match_reason,
                            "action": "replaced_existing" if existing_ft else "attached_to_existing",
                        })
                    continue

                # No match in existing library: register as a new manual study record
                rec_id = f"pdf-{sha_hex[:16]}"
                pdf_name = f"{rec_id}.pdf"
                dest = ft_dir / pdf_name
                tmp_dest.replace(dest)

                title = parsed.get("guess_title") or stem.replace("_", " ")
                rec = {
                    "database": "manual",
                    "id": rec_id,
                    "title": title,
                    "authors": "",
                    "year": parsed.get("guess_year") or "",
                    "journal": "Local PDF Upload",
                    "doi": guess_doi,
                    "pmid": pmid_cands[0] if pmid_cands else "",
                    "abstract": (parsed.get("full_text") or "")[:1200],
                    "volume": "",
                    "issue": "",
                    "pages": "",
                    "url": "",
                    "type": "Journal Article",
                }
                new_recs.append(rec)
                pdf_meta_by_id[rec_id] = {
                    "file": pdf_name,
                    "orig_name": fname,
                    "sha256": sha_hex,
                    "doi": guess_doi,
                    "norm_title": norm(title),
                    "chars": parsed.get("chars", 0),
                    "likely_scanned": parsed.get("likely_scanned", False),
                }
            finally:
                if tmp_dest.exists():
                    tmp_dest.unlink(missing_ok=True)

        # Persist matched updates first before any dedup for brand-new records
        dump(d / "screening.json", scr)

        dedup_res: dict[str, Any] = {}
        linked_keys: list[str] = [m["record_key"] for m in matched_existing]
        if new_recs:
            save_source_records(
                project_id,
                "manual",
                new_recs,
                channel="manual-pdf",
                filename=", ".join(m["orig_name"] for m in pdf_meta_by_id.values())[:180],
                append=True,
            )
            dedup_res = deduplicate_project(project_id)
            unique_after = _read_json(d / "dedup.json", {}).get("unique_records") or []
            scr = _read_json(d / "screening.json", {"decisions": {}, "ai_predictions": {}, "fulltext_status": {}})
            for meta_id, meta_i in pdf_meta_by_id.items():
                target_ur = next(
                    (
                        ur for ur in unique_after
                        if str(ur.get("id") or "") == meta_id
                        or (meta_i["doi"] and clean_doi(ur.get("doi") or "") == meta_i["doi"])
                        or (len(meta_i["norm_title"]) >= 12 and norm(ur.get("title") or "") == meta_i["norm_title"])
                    ),
                    None,
                )
                if not target_ur:
                    continue
                rk = target_ur["record_key"]
                scr.setdefault("decisions", {})[rk] = {
                    "decision": "uncertain",
                    "reason": f"本地 PDF 待全文审查 ({meta_i['orig_name']})",
                    "locator": "fulltext",
                    "quote": "",
                    "confidence": 1.0,
                    "model": "manual-pdf",
                    "updated_at": now(),
                }
                scr.setdefault("fulltext_status", {})[rk] = {
                    "file": meta_i["file"],
                    "source": "manual-pdf-batch",
                    "orig_filename": meta_i["orig_name"],
                    "sha256": meta_i["sha256"],
                    "likely_scanned": meta_i["likely_scanned"],
                    "chars": meta_i["chars"],
                    "at": now(),
                }
                if rk not in linked_keys:
                    linked_keys.append(rk)
                new_added.append({"filename": meta_i["orig_name"], "record_key": rk, "title": target_ur.get("title") or ""})
            dump(d / "screening.json", scr)

        return {
            "ok": True,
            "uploaded_count": len(new_added) + len(matched_existing),
            "new_count": len(new_added),
            "matched_count": len(matched_existing),
            "skipped_duplicate_count": len(skipped_duplicates),
            "new_added": new_added,
            "matched_existing": matched_existing,
            "skipped_duplicates": skipped_duplicates,
            "linked_keys": linked_keys,
            "scanned_warnings": scanned_warnings,
            "dedup": dedup_res,
            "prisma": compute_prisma(p),
        }


def compute_prisma(p: Path) -> dict[str, Any]:
    d = _v9(p)
    dedup = _read_json(d / "dedup.json", {})
    scr = _read_json(d / "screening.json", {"decisions": {}, "ai_predictions": {}, "fulltext_status": {}})
    ext = _read_json(d / "extraction.json", {"studies": []})
    per_db = dedup.get("per_db_counts") or {}
    if not per_db:
        for sf in (d / "sources").glob("*.json"):
            sd = _read_json(sf, {})
            if sd.get("records"):
                per_db[sd.get("database") or sf.stem] = len(sd["records"])
    raw_total = sum(per_db.values())
    dups = dedup.get("duplicates_removed", 0)
    screened = dedup.get("unique_total", raw_total)
    decs = scr.get("decisions", {})
    excluded_ta = sum(1 for v in decs.values() if v.get("decision") == "exclude")
    included_ta = sum(1 for v in decs.values() if v.get("decision") == "include")
    uncertain_ta = sum(1 for v in decs.values() if v.get("decision") == "uncertain")
    ft_map = scr.get("fulltext_status", {})
    ft_retrieved = sum(1 for rk, v in decs.items() if v.get("decision") == "include" and rk in ft_map)
    ft_missing = max(0, included_ta - ft_retrieved)
    included_final = "待全文复核"
    return {
        "per_db": per_db,
        "identified_total": raw_total,
        "duplicates_removed": dups,
        "records_screened": len(decs),
        "records_excluded": excluded_ta,
        "records_uncertain": uncertain_ta,
        "reports_sought": included_ta,
        "reports_retrieved": ft_retrieved,
        "reports_not_retrieved": ft_missing,
        "studies_included": included_final,
    }


def prisma_svg(prisma: dict[str, Any]) -> str:
    db_lines = ", ".join(f"{k}:{v}" for k, v in list(prisma.get("per_db", {}).items())[:6])
    boxes = [
        (40, 20, 320, 74, f"数据库检索识别 (n = {prisma['identified_total']})", db_lines or "多数据库联合检索"),
        (420, 20, 280, 74, f"去重移除重复文献 (n = {prisma['duplicates_removed']})", "DOI / PMID / bib-dedupe"),
        (40, 125, 320, 68, f"题名与摘要初筛 (n = {prisma['records_screened']})", f"待定/复核: {prisma['records_uncertain']}"),
        (420, 125, 280, 68, f"初筛排除 (n = {prisma['records_excluded']})", "不符合 PICOS 纳排标准"),
        (40, 225, 320, 68, f"待获取全文评估 (n = {prisma['reports_sought']})", f"已获取全文: {prisma['reports_retrieved']}"),
        (420, 225, 280, 68, f"未获取全文 (n = {prisma['reports_not_retrieved']})", "待通过机构/OA补充"),
        (40, 325, 320, 68, f"独立研究（转入 V10 确认） (n = {prisma['studies_included']})", "PRISMA 2020 流程汇总"),
    ]
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="740" height="420" viewBox="0 0 740 420" style="font-family:system-ui,sans-serif;background:#ffffff;border-radius:10px;">']
    parts.append('<defs><marker id="arr" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L0,6 L6,3 z" fill="#475569"/></marker></defs>')
    for x, y, w, h, title, sub in boxes:
        parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="#f8fafc" stroke="#0284c7" stroke-width="1.6"/>')
        parts.append(f'<text x="{x+14}" y="{y+28}" font-size="13.5" font-weight="700" fill="#0f172a">{html.escape(title)}</text>')
        parts.append(f'<text x="{x+14}" y="{y+50}" font-size="11.5" fill="#475569">{html.escape(sub)}</text>')
    arrows = [
        (360, 57, 420, 57),
        (200, 94, 200, 125),
        (360, 159, 420, 159),
        (200, 193, 200, 225),
        (360, 259, 420, 259),
        (200, 293, 200, 325),
    ]
    for x1, y1, x2, y2 in arrows:
        parts.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#475569" stroke-width="1.6" marker-end="url(#arr)"/>')
    parts.append("</svg>")
    return "".join(parts)


def save_extraction(project_id: str, studies: list[dict[str, Any]], metric: str = "OR", zero_policy: str = "0.5_all_cells", outcome: str = "") -> dict[str, Any]:
    with _proj_lock(project_id):
        p = _proj_dir(project_id)
        d = _v9(p)
        payload = {"studies": studies, "metric": metric, "zero_policy": zero_policy, "outcome": outcome, "updated_at": now()}
        dump(d / "extraction.json", payload)
        return payload


def upsert_extraction_study(project_id: str, study: dict[str, Any], metric: str = "OR", outcome: str = "") -> dict[str, Any]:
    """Insert or replace one study by record_key in extraction.json so UI & backend stay synced."""
    with _proj_lock(project_id):
        p = _proj_dir(project_id)
        d = _v9(p)
        cur = _read_json(d / "extraction.json", {"studies": [], "metric": metric, "zero_policy": "0.5_all_cells", "outcome": outcome})
        studies = list(cur.get("studies") or [])
        rk = study.get("record_key")
        idx = next((i for i, s in enumerate(studies) if rk and s.get("record_key") == rk), None)
        if idx is not None:
            studies[idx] = study
        else:
            studies.append(study)
        payload = {
            "studies": studies,
            "metric": metric or cur.get("metric") or "OR",
            "zero_policy": cur.get("zero_policy") or "0.5_all_cells",
            "outcome": outcome if outcome is not None else cur.get("outcome", ""),
            "updated_at": now(),
        }
        dump(d / "extraction.json", payload)
        return payload


def run_meta_analysis(
    project_id: str,
    metric: str | None = None,
    zero_policy: str | None = None,
    outcome: str | None = None,
    theme: str = "lancet",
    moderator_mode: str = "auto",
) -> dict[str, Any]:
    from . import advanced_meta, pub_figures

    p = _proj_dir(project_id)
    d = _v9(p)
    snapshot = input_digest(d)
    ext = _read_json(d / "extraction.json", {})
    studies = ext.get("studies") or []
    metric = metric or ext.get("metric") or "OR"
    zero_policy = zero_policy or ext.get("zero_policy") or "0.5_all_cells"
    eff_outcome = outcome or ext.get("outcome") or "Primary Outcome"

    adv_res = advanced_meta.run_pairwise_advanced(
        studies,
        metric=metric,
        zero_policy=zero_policy,
        outcome=eff_outcome,
        moderator_mode=moderator_mode,
    )
    fig_svgs: dict[str, str] = {}
    for fid in ("forest", "funnel", "rob2", "sensitivity_loo", "cumulative", "metareg", "galbraith"):
        if fid=="metareg" and not adv_res.get("meta_regression"):
            fig_svgs["metareg_svg"] = ""
            continue
        try:
            fig_svgs[f"{fid}_svg"] = pub_figures.render_figure_bytes(
                fid, pairwise_data=adv_res, fmt="svg", theme_name=theme
            ).decode("utf-8")
        except Exception:
            fig_svgs[f"{fid}_svg"] = ""

    result = {
        **adv_res,
        **fig_svgs,
        "theme": theme,
        "egger_test": (adv_res.get("publication_bias") or {}).get("egger"),
        "prisma_svg": prisma_svg(compute_prisma(p)),
        "computed_at": now(),
    }
    if snapshot != input_digest(d):
        raise ValueError("输入已变化，请重新运行")
    result["input_digest"] = snapshot
    result["figure_status"] = {k: "ok" if v else "failed" for k,v in fig_svgs.items()}
    if not adv_res.get("meta_regression"):
        result["figure_status"]["metareg_svg"] = "not_applicable"
    dump(d / "analysis_latest.json", result)
    return result


def run_project_network_meta(
    project_id: str,
    metric: str | None = None,
    zero_policy: str | None = None,
    reference_treatment: str | None = None,
    lower_is_better: bool = True,
    outcome: str | None = None,
    theme: str = "lancet",
) -> dict[str, Any]:
    from . import advanced_meta, pub_figures

    p = _proj_dir(project_id)
    d = _v9(p)
    snapshot = input_digest(d)
    ext = _read_json(d / "extraction.json", {})
    studies = ext.get("studies") or []
    metric = metric or ext.get("metric") or "OR"
    zero_policy = zero_policy or ext.get("zero_policy") or "0.5_all_cells"
    eff_outcome = outcome or ext.get("outcome") or "Network Outcome"

    nma_res = advanced_meta.run_network_meta(
        studies,
        metric=metric,
        zero_policy=zero_policy,
        reference_treatment=reference_treatment,
        lower_is_better=lower_is_better,
        outcome=eff_outcome,
    )
    fig_svgs: dict[str, str] = {}
    for fid in ("nma_network", "nma_forest", "nma_sucra", "nma_heatmap", "nma_nodesplit", "nma_funnel"):
        try:
            fig_svgs[f"{fid}_svg"] = pub_figures.render_figure_bytes(
                fid, nma_data=nma_res, fmt="svg", theme_name=theme
            ).decode("utf-8")
        except Exception:
            fig_svgs[f"{fid}_svg"] = ""

    result = {**nma_res, **fig_svgs, "theme": theme, "computed_at": now()}
    if snapshot != input_digest(d):
        raise ValueError("输入已变化，请重新运行")
    result["input_digest"] = snapshot
    result["figure_status"] = {k: "ok" if v else "failed" for k,v in fig_svgs.items()}
    dump(d / "nma_latest.json", result)
    return result
