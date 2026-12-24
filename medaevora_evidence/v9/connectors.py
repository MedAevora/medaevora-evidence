"""Direct API & Open-Source Academic Database Connectors (PubMed unlimited, OpenAlex, Europe PMC, Scopus, WoS, Embase, ClinicalTrials)."""
from __future__ import annotations

import datetime as dt
import re
import time
from typing import Any

import requests

from ..core import record
from ..parsers import pubmed_xml
from .config import get_secret


class ConnectorError(RuntimeError):
    pass


def _clean_field_text(val: Any, max_len: int = 20000) -> str:
    """Strip control characters, replacement chars, and surrogates before strict core.record validation."""
    s = str(val or "")
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffd]", "", s)
    s = "".join(c for c in s if not (0xD800 <= ord(c) <= 0xDFFF))
    s = re.sub(r"\s+", " ", s).strip()
    return s[:max_len]


def _req_json(
    url: str,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    method: str = "GET",
    timeout: int = 25,
    max_attempts: int = 3,
    cancel_ev: Any = None,
) -> dict[str, Any]:
    for attempt in range(max_attempts):
        if cancel_ev is not None and cancel_ev.is_set():
            raise ConnectorError("操作已被用户中断")
        try:
            if method == "POST":
                r = requests.post(url, data=params, headers=headers, timeout=timeout)
            else:
                r = requests.get(url, params=params, headers=headers, timeout=timeout)
        except requests.RequestException as exc:
            if attempt >= max_attempts - 1:
                raise ConnectorError(f"网络请求失败：{type(exc).__name__}") from exc
            if cancel_ev is not None:
                if cancel_ev.wait(1.2 * (attempt + 1)):
                    raise ConnectorError("操作已被用户中断") from exc
            else:
                time.sleep(1.2 * (attempt + 1))
            continue
        if r.status_code == 429 and attempt < max_attempts - 1:
            retry_after = r.headers.get("Retry-After")
            delay = min(float(retry_after), 8.0) if retry_after and retry_after.isdigit() else 2.0 * (attempt + 1)
            if cancel_ev is not None:
                if cancel_ev.wait(delay):
                    raise ConnectorError("操作已被用户中断")
            else:
                time.sleep(delay)
            continue
        if r.status_code in (401, 403):
            raise ConnectorError(f"API 认证或权限不足 (HTTP {r.status_code})，请检查 API Key 或改用持久化浏览器通道。")
        if r.status_code >= 400:
            raise ConnectorError(f"接口返回错误 HTTP {r.status_code}：{r.text[:250]}")
        try:
            return r.json()
        except ValueError as exc:
            if attempt >= max_attempts - 1:
                raise ConnectorError("接口返回非 JSON 内容，请稍后重试或改用浏览器检索。") from exc
            delay = 1.2 * (attempt + 1)
            if cancel_ev is not None:
                if cancel_ev.wait(delay):
                    raise ConnectorError("操作已被用户中断") from exc
            else:
                time.sleep(delay)
    raise ConnectorError("请求重试后仍失败")


def pubmed_preflight(query: str, cancel_ev: Any = None) -> dict[str, Any]:
    base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
    params: dict[str, Any] = {"db": "pubmed", "term": query, "retmode": "json", "retmax": 0, "tool": "MedAevoraEvidence"}
    email = get_secret("NCBI_EMAIL")
    key = get_secret("NCBI_API_KEY")
    if email:
        params["email"] = email
    if key:
        params["api_key"] = key
    data = _req_json(base, params, method="POST" if len(query) > 1500 else "GET", cancel_ev=cancel_ev)
    res = data.get("esearchresult", {})
    if res.get("ERROR"):
        raise ConnectorError(f"PubMed 接口错误：{res.get('ERROR')}")
    err = res.get("errorlist") or {}
    warn = res.get("warninglist") or {}
    return {
        "database": "pubmed",
        "hits": int(res.get("count", 0)),
        "query_translation": res.get("querytranslation", ""),
        "errors": err,
        "warnings": warn,
    }


def _attach_pubmed_pmcids(xml_bytes: bytes, batch_recs: list[dict[str, Any]]) -> None:
    """Attach article-level PMCID from PubMed EFetch XML onto matching records for direct OA fulltext fetch."""
    if not batch_recs or not xml_bytes:
        return
    try:
        from defusedxml import ElementTree as DET
        root = DET.fromstring(xml_bytes, forbid_entities=True, forbid_external=True)
    except Exception:
        return
    pmc_by_pmid: dict[str, str] = {}
    for art in root.findall(".//PubmedArticle"):
        pmid = "".join(art.find("MedlineCitation/PMID").itertext()).strip() if art.find("MedlineCitation/PMID") is not None else ""
        if not pmid:
            continue
        for aid in art.findall("./PubmedData/ArticleIdList/ArticleId"):
            if aid.attrib.get("IdType") == "pmc" and (aid.text or "").strip().upper().startswith("PMC"):
                pmc_by_pmid[pmid] = (aid.text or "").strip().upper()
                break
    for rec in batch_recs:
        pm = str(rec.get("pmid") or "").strip()
        if pm and pm in pmc_by_pmid:
            rec["pmcid"] = pmc_by_pmid[pm]


def _split_top_and_groups(query: str) -> list[str]:
    """Split boolean query at top-level AND operators outside quotes and parentheses."""
    s = (query or "").strip()
    if not s:
        return []
    groups: list[str] = []
    depth = 0
    in_quote = False
    i = 0
    last = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch == '"' and (i == 0 or s[i - 1] != "\\"):
            in_quote = not in_quote
            i += 1
            continue
        if not in_quote:
            if ch == "(":
                depth += 1
            elif ch == ")" and depth > 0:
                depth -= 1
            elif depth == 0 and s[i : i + 3].upper() == "AND":
                prev_ok = i == 0 or s[i - 1].isspace() or s[i - 1] == ")"
                next_ok = i + 3 >= n or s[i + 3].isspace() or s[i + 3] == "("
                if prev_ok and next_ok:
                    part = s[last:i].strip()
                    if part:
                        groups.append(part)
                    i += 3
                    while i < n and s[i].isspace():
                        i += 1
                    last = i
                    continue
        i += 1
    tail = s[last:].strip()
    if tail:
        groups.append(tail)
    return groups


def _relax_query_candidates(query: str) -> list[tuple[str, str]]:
    """Generate progressively broader boolean queries (strip date/lang filters, then keep core P AND I)."""
    raw = (query or "").strip()
    if not raw:
        return []
    out: list[tuple[str, str]] = []
    seen = {raw}

    # L1: Strip trailing date/language restriction blocks
    no_meta = re.sub(r"\s+AND\s+\([^)]*(?:\[dp\]|\[la\]|PY\s*=)[^)]*\)", "", raw, flags=re.I).strip()
    if no_meta and no_meta not in seen:
        seen.add(no_meta)
        out.append((no_meta, "已剥离时间/语种附加限定"))

    base_for_split = no_meta or raw
    groups = _split_top_and_groups(base_for_split)
    # Unwrap single outer wrapper like ((A) AND (B) AND (C))
    if len(groups) == 1 and base_for_split.startswith("(") and base_for_split.endswith(")"):
        inner = base_for_split[1:-1].strip()
        inner_groups = _split_top_and_groups(inner)
        if len(inner_groups) >= 2:
            groups = inner_groups

    if len(groups) >= 3:
        # L2: Drop trailing study-design/comparator qualifier, keep first 2 core concept groups (P AND I)
        core_pi = f"{groups[0]} AND {groups[1]}"
        if core_pi not in seen:
            seen.add(core_pi)
            out.append((core_pi, "已放宽研究设计/多余 AND 条件，保留核心 P AND I"))
    elif len(groups) == 2 and any(k in groups[1].lower() for k in ("random", "cohort", "trial", "[pt]", "placebo", "control")):
        # Second group was itself a filter rather than I; fall back carefully only if >1 groups exist
        pass

    return out


def _pubmed_fetch_slice(
    query: str,
    max_records: int,
    email: str,
    key: str,
    on_progress: Any = None,
    cancel_ev: Any = None,
    base_collected: int = 0,
    total_hits_hint: int | None = None,
) -> tuple[int, list[dict[str, Any]], str]:
    base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
    auth: dict[str, Any] = {"tool": "MedAevoraEvidence"}
    if email:
        auth["email"] = email
    if key:
        auth["api_key"] = key
    interval = 0.15 if key else 0.38
    if cancel_ev is not None:
        if cancel_ev.wait(interval):
            return 0, [], ""
    else:
        time.sleep(interval)
    es = _req_json(
        base + "esearch.fcgi",
        {**auth, "db": "pubmed", "term": query, "retmode": "json", "retmax": min(9999, max_records), "usehistory": "y"},
        method="POST" if len(query) > 1500 else "GET",
        cancel_ev=cancel_ev,
    )
    res = es.get("esearchresult", {})
    if res.get("ERROR"):
        raise ConnectorError(f"PubMed ESearch 错误：{res.get('ERROR')}")
    hits = int(res.get("count", 0))
    trans = res.get("querytranslation", "")
    if hits == 0:
        return 0, [], trans
    webenv = res.get("webenv")
    qkey = res.get("querykey")
    target = min(hits, max_records)
    out: list[dict[str, Any]] = []
    for start in range(0, target, 200):
        if cancel_ev is not None:
            if cancel_ev.wait(interval):
                break
        else:
            time.sleep(interval)
        batch_n = min(200, target - start)
        batch_recs: list[dict[str, Any]] = []
        for attempt in range(3):
            if cancel_ev is not None and cancel_ev.is_set():
                break
            try:
                r = requests.post(
                    base + "efetch.fcgi",
                    data={**auth, "db": "pubmed", "query_key": qkey, "WebEnv": webenv, "retstart": start, "retmax": batch_n, "retmode": "xml"},
                    timeout=60,
                )
            except requests.RequestException as exc:
                if attempt >= 2:
                    raise ConnectorError(f"PubMed EFetch 网络失败：{type(exc).__name__}") from exc
                time.sleep(1.2 * (attempt + 1))
                continue
            if r.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(1.5 * (attempt + 1))
                continue
            if r.status_code >= 400:
                raise ConnectorError(f"PubMed EFetch HTTP {r.status_code}")
            try:
                batch_recs = pubmed_xml(r.content, tolerate_incomplete=True)
                _attach_pubmed_pmcids(r.content, batch_recs)
                break
            except Exception as exc:
                if attempt >= 2:
                    raise ConnectorError(f"PubMed EFetch XML 解析失败：{exc}") from exc
                time.sleep(1.5 * (attempt + 1))
        out.extend(batch_recs)
        if on_progress:
            on_progress(base_collected + len(out), total_hits_hint if total_hits_hint is not None else hits)
    return hits, out, trans


def search_pubmed(
    query: str,
    max_records: int = 10000,
    date_start: int = 1950,
    date_end: int | None = None,
    on_progress: Any = None,
    cancel_ev: Any = None,
    auto_relax: bool = True,
) -> dict[str, Any]:
    """Search PubMed with narrow-hit auto-relaxation (<6 hits -> P AND I) and year-range partitioning (>9999)."""
    email = get_secret("NCBI_EMAIL")
    key = get_secret("NCBI_API_KEY")
    pre = pubmed_preflight(query, cancel_ev=cancel_ev)
    total_hits = pre["hits"]
    eff_query = query
    broadened = False
    original_hits = total_hits
    relax_reason = ""

    if total_hits < 6 and auto_relax:
        for cand_q, cand_reason in _relax_query_candidates(query):
            if cancel_ev is not None and cancel_ev.is_set():
                break
            cand_pre = pubmed_preflight(cand_q, cancel_ev=cancel_ev)
            ch = cand_pre["hits"]
            if ch > total_hits and (total_hits == 0 or ch >= 5):
                eff_query = cand_q
                pre = cand_pre
                total_hits = ch
                broadened = True
                relax_reason = cand_reason
                if total_hits <= 25000:
                    break

    if total_hits == 0:
        return {
            "database": "pubmed",
            "hits": 0,
            "records": [],
            "query_translation": pre["query_translation"],
            "broadened": broadened,
            "original_hits": original_hits,
            "used_query": eff_query,
            "relax_reason": relax_reason,
        }

    if total_hits <= 9999 or max_records <= 9999:
        hits, recs, trans = _pubmed_fetch_slice(
            eff_query,
            max_records,
            email,
            key,
            on_progress=on_progress,
            cancel_ev=cancel_ev,
            total_hits_hint=total_hits,
        )
        return {
            "database": "pubmed",
            "hits": hits,
            "records": recs,
            "query_translation": trans,
            "sliced": False,
            "broadened": broadened,
            "original_hits": original_hits,
            "used_query": eff_query,
            "relax_reason": relax_reason,
        }

    # Automatic year-range recursive partitioning to bypass NCBI 9999 retmax limit!
    end_yr = date_end or dt.date.today().year + 1
    ranges: list[tuple[int, int]] = [(date_start, end_yr)]
    collected: dict[str, dict[str, Any]] = {}
    while ranges and len(collected) < max_records:
        if cancel_ev is not None and cancel_ev.is_set():
            break
        y1, y2 = ranges.pop(0)
        sliced_q = f"({eff_query}) AND ({y1}/01/01[dp] : {y2}/12/31[dp])"
        sub = pubmed_preflight(sliced_q, cancel_ev=cancel_ev)
        if sub["hits"] == 0:
            continue
        if sub["hits"] > 9999 and y1 < y2:
            mid = (y1 + y2) // 2
            ranges.insert(0, (mid + 1, y2))
            ranges.insert(0, (y1, mid))
            continue
        _, recs, _ = _pubmed_fetch_slice(
            sliced_q,
            min(9999, max_records - len(collected)),
            email,
            key,
            on_progress=on_progress,
            cancel_ev=cancel_ev,
            base_collected=len(collected),
            total_hits_hint=total_hits,
        )
        for rec in recs:
            collected[rec["id"]] = rec
    return {
        "database": "pubmed",
        "hits": total_hits,
        "records": list(collected.values())[:max_records],
        "query_translation": pre["query_translation"],
        "sliced": True,
        "broadened": broadened,
        "original_hits": original_hits,
        "used_query": eff_query,
        "relax_reason": relax_reason,
    }


def _clean_open_query(query: str) -> tuple[str, str | None, str | None]:
    """Strip OpenAlex date filters / PubMed/WoS/Scopus field tags / wildcards & balance quotes for OpenAlex & Europe PMC."""
    from_d = None
    to_d = None
    m_from = re.search(r"from_publication_date\s*:\s*(\d{4}-\d{2}-\d{2})", query)
    m_to = re.search(r"to_publication_date\s*:\s*(\d{4}-\d{2}-\d{2})", query)
    if m_from:
        from_d = m_from.group(1)
    if m_to:
        to_d = m_to.group(1)
    q = re.sub(r"\s*(?:AND|OR)?\s*\([^)]*from_publication_date:[^)]*\)", "", query, flags=re.I)
    q = re.sub(r"from_publication_date\s*:\s*\S+", "", q, flags=re.I)
    q = re.sub(r"to_publication_date\s*:\s*\S+", "", q, flags=re.I)
    q = re.sub(r"\[[^\]]+\]", "", q)
    # Strip cross-DB wrapper prefixes if an external query fell back here
    q = re.sub(r"\bTITLE-ABS-KEY\s*\(", "(", q, flags=re.I)
    q = re.sub(r"\b(?:TITLE-ABS-KEY|TITLE|ABSTRACT|TS|TI|AB|SU|M|主题)\s*[:=]\s*", " ", q, flags=re.I)
    # Remove wildcards (* or ?) so OpenAlex/Europe PMC parsers stay clean
    q = re.sub(r"(\w)[*?]+", r"\1", q)
    if q.count('"') % 2 != 0:
        q = q.replace('"', " ")
    if q.count("(") != q.count(")"):
        q = q.replace("(", " ").replace(")", " ")
    q = re.sub(r"\s+", " ", q).strip()
    return q, from_d, to_d


def _quote_multiword_phrases(q: str) -> str:
    """Wrap unquoted multi-word synonyms (e.g. robotic surgery) in double quotes for precise boolean parsing."""
    parts = re.split(r'("[^"]*"|\(|\)|\b(?:AND|OR|NOT)\b)', q)
    out: list[str] = []
    for part in parts:
        if not part:
            continue
        if (part.startswith('"') and part.endswith('"')) or part in ("(", ")") or part in ("AND", "OR", "NOT"):
            out.append(part)
        else:
            stripped = part.strip()
            if not stripped:
                out.append(" ")
            elif " " in stripped or "-" in stripped:
                out.append(f' "{stripped}" ')
            else:
                out.append(f" {stripped} ")
    text = re.sub(r"\s+", " ", "".join(out)).strip()
    text = re.sub(r"\(\s+", "(", text)
    return re.sub(r"\s+\)", ")", text)


_EUROPE_PMC_NATIVE = re.compile(
    r"\b(?:TITLE|ABSTRACT|TITLE_ABS|TI|AB|FIRST_PDATE|E_PDATE|P_PDATE|PUB_YEAR|"
    r"PMCID|EXT_ID|DOI|SRC|OPEN_ACCESS|HAS_FT)\s*:", re.I
)


def _to_europepmc_tiab(query: str) -> str:
    """Scope bare Europe PMC queries strictly to TITLE or ABSTRACT so PMC full-text noise doesn't inflate hits 100x."""
    if _EUROPE_PMC_NATIVE.search(query):
        return query
    q_phrased = _quote_multiword_phrases(query)
    toks = re.findall(r'"[^"]+"|[()]|\b(?:AND|OR|NOT)\b|[^\s()]+', q_phrased)
    out: list[str] = []
    for t in toks:
        up = t.upper()
        if t in ("(", ")") or up in ("AND", "OR", "NOT"):
            out.append(t)
        else:
            if not (t.startswith('"') and t.endswith('"')) and any(ch in t for ch in ("/", ":", "+")):
                t = f'"{t}"'
            out.append(f"(TITLE:{t} OR ABSTRACT:{t})")
    return " ".join(out)


def search_openalex(
    query: str,
    max_records: int = 1000,
    on_progress: Any = None,
    cancel_ev: Any = None,
    auto_relax: bool = True,
) -> dict[str, Any]:
    """Search OpenAlex strictly within Title & Abstract (`title_and_abstract.search:`), with narrow-hit auto-relaxation."""
    from pyalex import invert_abstract

    email = get_secret("UNPAYWALL_EMAIL") or get_secret("NCBI_EMAIL")
    api_key = get_secret("OPENALEX_API_KEY")

    def _run_one_oa(raw_q: str) -> tuple[int | None, list[dict[str, Any]]]:
        q_clean, from_d, to_d = _clean_open_query(raw_q)
        q_tiab = _quote_multiword_phrases(q_clean.replace(",", " ").strip())
        items: list[dict[str, Any]] = []
        total_hits: int | None = None
        per_page = min(200, max_records)
        use_tiab_filter = bool(q_tiab)
        cursor = "*"
        page_num = 1
        while len(items) < max_records:
            if cancel_ev is not None and cancel_ev.is_set():
                break
            flt_parts = []
            if use_tiab_filter:
                flt_parts.append(f"title_and_abstract.search:{q_tiab}")
            if from_d:
                flt_parts.append(f"from_publication_date:{from_d}")
            if to_d:
                flt_parts.append(f"to_publication_date:{to_d}")

            params: dict[str, Any] = {"per-page": per_page}
            if flt_parts:
                params["filter"] = ",".join(flt_parts)
            if not use_tiab_filter:
                params["search"] = q_clean
            if email:
                params["mailto"] = email
            if api_key:
                params["api_key"] = api_key
                params["cursor"] = cursor
            else:
                if page_num * per_page > 10000:
                    break
                params["page"] = page_num

            try:
                data = _req_json("https://api.openalex.org/works", params=params, timeout=25, cancel_ev=cancel_ev)
            except ConnectorError as exc:
                if use_tiab_filter and "HTTP 400" in str(exc) and page_num == 1 and cursor == "*":
                    use_tiab_filter = False
                    continue
                raise

            if total_hits is None:
                total_hits = (data.get("meta") or {}).get("count")
            batch = data.get("results") or []
            if not batch:
                break
            items.extend(batch)
            if on_progress:
                on_progress(min(len(items), max_records), total_hits)
            if len(batch) < per_page or len(items) >= max_records:
                break
            if api_key:
                nxt_cursor = (data.get("meta") or {}).get("next_cursor")
                if not nxt_cursor or nxt_cursor == cursor:
                    break
                cursor = nxt_cursor
            else:
                page_num += 1
            if cancel_ev is not None:
                if cancel_ev.wait(0.2):
                    break
            else:
                time.sleep(0.2)
        return total_hits, items

    total_hits, items = _run_one_oa(query)
    eff_query = query
    broadened = False
    original_hits = total_hits if total_hits is not None else len(items)
    relax_reason = ""

    if len(items) < 6 and auto_relax:
        for cand_q, cand_reason in _relax_query_candidates(query):
            if cancel_ev is not None and cancel_ev.is_set():
                break
            try:
                c_hits, c_items = _run_one_oa(cand_q)
            except Exception:
                continue
            if len(c_items) > len(items) and (len(items) == 0 or len(c_items) >= 5):
                total_hits, items = c_hits, c_items
                eff_query = cand_q
                broadened = True
                relax_reason = cand_reason
                if (total_hits or 0) <= 15000:
                    break

    out: list[dict[str, Any]] = []
    for item in items[:max_records]:
        try:
            oa_id = (item.get("id") or "").rsplit("/", 1)[-1]
            ids = item.get("ids") or {}
            doi_url = item.get("doi") or ids.get("doi") or ""
            pmid_url = ids.get("pmid") or ""
            pmid = pmid_url.rsplit("/", 1)[-1] if pmid_url else ""
            if pmid and not re.fullmatch(r"[1-9][0-9]*", pmid):
                pmid = ""
            ab = ""
            inv = item.get("abstract_inverted_index")
            if isinstance(inv, dict) and inv:
                try:
                    ab = invert_abstract(inv)
                except Exception:
                    ab = ""
            authors = "; ".join(
                _clean_field_text((a.get("author") or {}).get("display_name", ""), 200)
                for a in (item.get("authorships") or [])[:25]
                if (a.get("author") or {}).get("display_name")
            )
            loc = item.get("primary_location") or {}
            src = loc.get("source") or {}
            best_oa = item.get("best_oa_location") or {}
            pdf_url = best_oa.get("pdf_url") or loc.get("pdf_url") or ""
            title = _clean_field_text(item.get("title") or item.get("display_name") or "", 1000)
            if not title:
                continue
            rec = record(
                "openalex",
                id=_clean_field_text(oa_id or pmid or doi_url, 256),
                title=title,
                authors=_clean_field_text(authors, 4000),
                year=str(item.get("publication_year") or ""),
                journal=_clean_field_text(src.get("display_name") or "", 500),
                doi=doi_url.replace("https://doi.org/", ""),
                pmid=pmid,
                abstract=_clean_field_text(ab, 15000),
                volume=_clean_field_text((item.get("biblio") or {}).get("volume") or "", 64),
                issue=_clean_field_text((item.get("biblio") or {}).get("issue") or "", 64),
                pages="-".join(
                    p for p in (
                        _clean_field_text((item.get("biblio") or {}).get("first_page") or "", 32),
                        _clean_field_text((item.get("biblio") or {}).get("last_page") or "", 32),
                    ) if p
                ),
                url=_clean_field_text(pdf_url or loc.get("landing_page_url") or item.get("id") or "", 1000),
                type=_clean_field_text(item.get("type") or "", 64),
            )
            rec["oa_pdf_url"] = _clean_field_text(pdf_url, 1000)
            out.append(rec)
        except Exception:
            continue
    return {
        "database": "openalex",
        "hits": total_hits if total_hits is not None else len(out),
        "records": out,
        "broadened": broadened,
        "original_hits": original_hits,
        "used_query": eff_query,
        "relax_reason": relax_reason,
    }


def search_europepmc(
    query: str,
    max_records: int = 1000,
    on_progress: Any = None,
    cancel_ev: Any = None,
    auto_relax: bool = True,
) -> dict[str, Any]:
    """Search Europe PMC REST API strictly in Title/Abstract when unscoped, with timeout downgrade & narrow-hit relax."""
    url = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"

    def _run_epmc(raw_q: str) -> tuple[int, list[dict[str, Any]]]:
        # Native field scopes and date ranges are already provider syntax.
        # The generic fallback cleaner strips square-bracket date ranges.
        q_clean = raw_q if _EUROPE_PMC_NATIVE.search(raw_q) else _clean_open_query(raw_q)[0]
        q_epmc = _to_europepmc_tiab(q_clean)
        cursor = "*"
        out: list[dict[str, Any]] = []
        total = 0
        result_type = "core"
        page_cap = 100
        while len(out) < max_records:
            if cancel_ev is not None and cancel_ev.is_set():
                break
            try:
                data = _req_json(
                    url,
                    {
                        "query": q_epmc,
                        "format": "json",
                        "resultType": result_type,
                        "pageSize": min(page_cap, max_records - len(out)),
                        "cursorMark": cursor,
                    },
                    timeout=35,
                    max_attempts=2,
                    cancel_ev=cancel_ev,
                )
            except ConnectorError as exc:
                if q_epmc != q_clean and "HTTP 400" in str(exc) and cursor == "*":
                    q_epmc = q_clean
                    continue
                msg_err = str(exc)
                if any(k in msg_err for k in ("Timeout", "timed out", "SSLError", "ConnectionError", "网络请求失败")):
                    if result_type == "core" and not out:
                        result_type = "lite"
                        page_cap = 50
                        continue
                    if page_cap > 25:
                        page_cap = 25
                        continue
                    if out:
                        break
                raise
            total = int(data.get("hitCount", 0))
            results = (data.get("resultList") or {}).get("result") or []
            if not results:
                break
            for x in results:
                try:
                    pmid = str(x.get("pmid") or "")
                    if pmid and not re.fullmatch(r"[1-9][0-9]*", pmid):
                        pmid = ""
                    pmcid = str(x.get("pmcid") or "")
                    rid = _clean_field_text(pmcid or pmid or str(x.get("id") or ""), 256)
                    title = _clean_field_text(x.get("title") or "", 1000)
                    if not title:
                        continue
                    rec_item = record(
                        "europepmc",
                        id=rid,
                        title=title,
                        authors=_clean_field_text(x.get("authorString") or "", 4000),
                        year=str(x.get("pubYear") or ""),
                        journal=_clean_field_text(x.get("journalTitle") or "", 500),
                        doi=_clean_field_text(x.get("doi") or "", 256),
                        pmid=pmid,
                        abstract=_clean_field_text(x.get("abstractText") or "", 15000),
                        volume=_clean_field_text(x.get("journalVolume") or "", 64),
                        issue=_clean_field_text(x.get("issue") or "", 64),
                        pages=_clean_field_text(x.get("pageInfo") or "", 64),
                        url=f"https://europepmc.org/article/{x.get('source', 'MED')}/{x.get('id', '')}",
                        type=_clean_field_text(x.get("pubType") or "", 64),
                    )
                    if pmcid.upper().startswith("PMC"):
                        rec_item["pmcid"] = pmcid.upper()
                    out.append(rec_item)
                except Exception:
                    continue
                if len(out) >= max_records:
                    break
            if on_progress:
                on_progress(len(out), total)
            nxt = data.get("nextCursorMark")
            if not nxt or nxt == cursor:
                break
            cursor = nxt
            if cancel_ev is not None:
                if cancel_ev.wait(0.2):
                    break
            else:
                time.sleep(0.2)
        return total, out

    eff_query = query
    broadened = False
    relax_reason = ""
    try:
        total, out = _run_epmc(query)
        original_hits = total
    except ConnectorError as primary_exc:
        # On timeout of an overly complex query, automatically try relaxed core P AND I candidate
        cands = _relax_query_candidates(query) if auto_relax else []
        if not cands:
            raise
        total, out = 0, []
        original_hits = 0
        last_exc: Exception = primary_exc
        for cand_q, cand_reason in reversed(cands):
            try:
                total, out = _run_epmc(cand_q)
                eff_query = cand_q
                broadened = True
                relax_reason = f"原检索式超时已自动降级放宽（{cand_reason}）"
                break
            except Exception as exc2:
                last_exc = exc2
        if not broadened:
            raise last_exc from None

    if len(out) < 6 and auto_relax:
        for cand_q, cand_reason in _relax_query_candidates(query):
            if cancel_ev is not None and cancel_ev.is_set():
                break
            try:
                c_tot, c_out = _run_epmc(cand_q)
            except Exception:
                continue
            if len(c_out) > len(out) and (len(out) == 0 or len(c_out) >= 5):
                total, out = c_tot, c_out
                eff_query = cand_q
                broadened = True
                relax_reason = cand_reason
                if total <= 15000:
                    break

    return {
        "database": "europepmc",
        "hits": total,
        "records": out,
        "broadened": broadened,
        "original_hits": original_hits,
        "used_query": eff_query,
        "relax_reason": relax_reason,
    }


def search_scopus_api(query: str, max_records: int = 2000) -> dict[str, Any]:
    key = get_secret("ELSEVIER_API_KEY")
    if not key:
        raise ConnectorError("缺少 ELSEVIER_API_KEY，请改用持久化浏览器访问 Scopus 或在设置中填入 API Key。")
    headers = {"Accept": "application/json", "X-ELS-APIKey": key}
    inst = get_secret("ELSEVIER_INST_TOKEN")
    if inst:
        headers["X-ELS-Insttoken"] = inst
    url = "https://api.elsevier.com/content/search/scopus"
    cursor = "*"
    out: list[dict[str, Any]] = []
    total = 0
    while len(out) < max_records:
        params: dict[str, Any] = {"query": query, "count": min(25, max_records - len(out)), "cursor": cursor}
        if inst:
            params["view"] = "COMPLETE"
        data = _req_json(url, params, headers=headers)
        sr = data.get("search-results") or {}
        total = int(sr.get("opensearch:totalResults", 0))
        entries = sr.get("entry") or []
        if not entries or (len(entries) == 1 and entries[0].get("error")):
            break
        for e in entries:
            try:
                eid = _clean_field_text(e.get("eid") or e.get("dc:identifier") or "", 256)
                title = _clean_field_text(e.get("dc:title") or "", 1000)
                if not title:
                    continue
                pm = str(e.get("pubmed-id") or "").strip()
                out.append(
                    record(
                        "scopus",
                        id=eid or title[:32],
                        title=title,
                        authors=_clean_field_text(e.get("dc:creator") or "", 4000),
                        year=str(e.get("prism:coverDate") or "")[:4],
                        journal=_clean_field_text(e.get("prism:publicationName") or "", 500),
                        doi=_clean_field_text(e.get("prism:doi") or "", 256),
                        pmid=pm if re.fullmatch(r"[1-9][0-9]*", pm) else "",
                        abstract=_clean_field_text(e.get("dc:description") or "", 15000),
                        volume=_clean_field_text(e.get("prism:volume") or "", 64),
                        issue=_clean_field_text(e.get("prism:issueIdentifier") or "", 64),
                        pages=_clean_field_text(e.get("prism:pageRange") or "", 64),
                        type=_clean_field_text(e.get("subtypeDescription") or "", 64),
                    )
                )
            except Exception:
                continue
        nxt = (sr.get("cursor") or {}).get("@next")
        if not nxt or nxt == cursor:
            break
        cursor = nxt
        time.sleep(0.5)
    return {"database": "scopus", "hits": total, "records": out}


def search_wos_api(query: str, max_records: int = 2000) -> dict[str, Any]:
    exp_key = get_secret("WOS_EXPANDED_API_KEY")
    starter_key = get_secret("WOS_API_KEY")
    if exp_key:
        url = "https://wos-api.clarivate.com/api/wos"
        headers = {"X-ApiKey": exp_key, "Accept": "application/json"}
        first = _req_json(url, {"databaseId": "WOS", "usrQuery": query, "count": min(50, max_records), "firstRecord": 1}, headers=headers)
        qr = first.get("QueryResult") or {}
        total = int(qr.get("RecordsFound", 0))
        qid = qr.get("QueryID")
        recs_raw = ((first.get("Data") or {}).get("Records") or {}).get("REC") or []
        # Simplified extraction for V9 connector
        out = _extract_wos_expanded_recs(recs_raw)
        while qid and len(out) < min(total, max_records):
            nxt = _req_json(f"https://wos-api.clarivate.com/api/wos/query/{qid}", {"count": min(50, max_records - len(out)), "firstRecord": len(out) + 1}, headers=headers)
            batch = ((nxt.get("Data") or {}).get("Records") or {}).get("REC") or []
            if not batch:
                break
            out.extend(_extract_wos_expanded_recs(batch))
            time.sleep(0.5)
        return {"database": "wos", "hits": total, "records": out[:max_records], "product": "wos-expanded"}

    if starter_key:
        url = "https://api.clarivate.com/apis/wos-starter/v1/documents"
        headers = {"X-ApiKey": starter_key, "Accept": "application/json"}
        out = []
        page = 1
        total = 0
        while len(out) < max_records:
            data = _req_json(url, {"q": query, "db": "WOS", "page": page, "limit": 50}, headers=headers)
            total = int((data.get("metadata") or {}).get("total", 0))
            hits = data.get("hits") or []
            if not hits:
                break
            for h in hits:
                try:
                    ids = h.get("identifiers") or {}
                    src = h.get("source") or {}
                    aus = (h.get("names") or {}).get("authors") or []
                    title = _clean_field_text(h.get("title") or "", 1000)
                    if not title:
                        continue
                    pm = str(ids.get("pmid") or "").strip()
                    out.append(
                        record(
                            "wos",
                            id=_clean_field_text(h.get("uid") or title[:32], 256),
                            title=title,
                            authors=_clean_field_text("; ".join(a.get("displayName") or "" for a in aus if isinstance(a, dict)), 4000),
                            year=str(src.get("publishYear") or ""),
                            journal=_clean_field_text(src.get("sourceTitle") or "", 500),
                            doi=_clean_field_text(ids.get("doi") or "", 256),
                            pmid=pm if re.fullmatch(r"[1-9][0-9]*", pm) else "",
                            volume=_clean_field_text(src.get("volume") or "", 64),
                            issue=_clean_field_text(src.get("issue") or "", 64),
                        )
                    )
                except Exception:
                    continue
            if len(out) >= total:
                break
            page += 1
            time.sleep(0.5)
        return {"database": "wos", "hits": total, "records": out[:max_records], "product": "wos-starter"}

    raise ConnectorError("缺少 WOS_API_KEY / WOS_EXPANDED_API_KEY，请改用持久化浏览器访问 Web of Science。")


def _extract_wos_expanded_recs(recs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for r in recs:
        uid = r.get("UID") or ""
        static = r.get("static_data") or {}
        summary = static.get("summary") or {}
        titles = (summary.get("titles") or {}).get("title") or []
        title = next((t.get("content") for t in titles if isinstance(t, dict) and t.get("type") == "item"), "")
        journal = next((t.get("content") for t in titles if isinstance(t, dict) and t.get("type") == "source"), "")
        pub_info = summary.get("pub_info") or {}
        names = (summary.get("names") or {}).get("name") or []
        if isinstance(names, dict):
            names = [names]
        authors = "; ".join(n.get("full_name") or n.get("display_name") or "" for n in names if isinstance(n, dict) and n.get("role") == "author")
        ab_paras = (((static.get("fullrecord_metadata") or {}).get("abstracts") or {}).get("abstract") or {})
        if isinstance(ab_paras, list):
            ab_paras = ab_paras[0] if ab_paras else {}
        ab_text = (ab_paras.get("abstract_text") or {}).get("p") or ""
        if isinstance(ab_text, list):
            ab_text = " ".join(str(x) for x in ab_text)
        ids_list = ((r.get("dynamic_data") or {}).get("cluster_related") or {}).get("identifiers") or {}
        id_items = ids_list.get("identifier") or []
        if isinstance(id_items, dict):
            id_items = [id_items]
        doi_val = next((i.get("value") for i in id_items if isinstance(i, dict) and i.get("type") in ("doi", "xref_doi")), "")
        pmid_val = str(next((i.get("value") for i in id_items if isinstance(i, dict) and i.get("type") == "pmid"), "") or "").strip()
        title_clean = _clean_field_text(title, 1000)
        if not title_clean:
            continue
        try:
            out.append(
                record(
                    "wos",
                    id=_clean_field_text(uid or title_clean[:32], 256),
                    title=title_clean,
                    authors=_clean_field_text(authors, 4000),
                    year=str(pub_info.get("pubyear") or ""),
                    journal=_clean_field_text(journal, 500),
                    doi=_clean_field_text(doi_val or "", 256),
                    pmid=pmid_val if re.fullmatch(r"[1-9][0-9]*", pmid_val) else "",
                    abstract=_clean_field_text(ab_text, 15000),
                    volume=_clean_field_text(pub_info.get("vol") or "", 64),
                    issue=_clean_field_text(pub_info.get("issue") or "", 64),
                )
            )
        except Exception:
            continue
    return out


def search_embase_api(query: str, max_records: int = 2000) -> dict[str, Any]:
    key = get_secret("ELSEVIER_API_KEY")
    if not key:
        raise ConnectorError("缺少 ELSEVIER_API_KEY，请改用持久化浏览器访问 Embase。")
    headers = {"Accept": "application/json", "X-ELS-APIKey": key}
    inst = get_secret("ELSEVIER_INST_TOKEN")
    if inst:
        headers["X-ELS-Insttoken"] = inst
    url = "https://api.elsevier.com/content/embase/article"
    out: list[dict[str, Any]] = []
    start = 1
    total = 0
    while len(out) < max_records:
        data = _req_json(url, {"query": query, "count": min(25, max_records - len(out)), "start": start}, headers=headers)
        sr = data.get("search-results") or data.get("embase-search-results") or data.get("searchResults") or {}
        total = int(sr.get("opensearch:totalResults", sr.get("totalResults", 0)))
        entries = sr.get("entry") or sr.get("entries") or []
        if not entries:
            break
        for e in entries:
            try:
                c = e.get("coredata", e)
                title = _clean_field_text(c.get("dc:title") or c.get("title") or "", 1000)
                if not title:
                    continue
                pm = str(c.get("pubmed-id") or "").strip()
                out.append(
                    record(
                        "embase",
                        id=_clean_field_text(c.get("lui") or c.get("embaseId") or c.get("dc:identifier") or title[:32], 256),
                        title=title,
                        authors=_clean_field_text(c.get("dc:creator") or "", 4000),
                        year=str(c.get("prism:coverDate") or c.get("publicationYear") or "")[:4],
                        journal=_clean_field_text(c.get("prism:publicationName") or "", 500),
                        doi=_clean_field_text(c.get("prism:doi") or "", 256),
                        pmid=pm if re.fullmatch(r"[1-9][0-9]*", pm) else "",
                        abstract=_clean_field_text(c.get("dc:description") or c.get("abstract") or "", 15000),
                    )
                )
            except Exception:
                continue
        start += len(entries)
        if len(out) >= total:
            break
        time.sleep(0.5)
    return {"database": "embase", "hits": total, "records": out[:max_records]}


def search_clinicaltrials(
    query: str,
    max_records: int = 500,
    on_progress: Any = None,
    cancel_ev: Any = None,
    auto_relax: bool = True,
) -> dict[str, Any]:
    """Search ClinicalTrials.gov v2 API with core-concept condensation, condition/intervention enrichment, & relax fallback."""
    url = "https://clinicaltrials.gov/api/v2/studies"

    def _run_ct(raw_q: str) -> tuple[int, list[dict[str, Any]]]:
        q_clean, _, _ = _clean_open_query(raw_q)
        out: list[dict[str, Any]] = []
        token = None
        total = 0
        while len(out) < max_records:
            if cancel_ev is not None and cancel_ev.is_set():
                break
            params: dict[str, Any] = {"query.term": q_clean or raw_q, "pageSize": min(100, max_records - len(out)), "countTotal": "true"}
            if token:
                params["pageToken"] = token
            data = _req_json(url, params, cancel_ev=cancel_ev)
            total = int(data.get("totalCount", total or 0))
            studies = data.get("studies") or []
            if not studies:
                break
            for st in studies:
                try:
                    ps = st.get("protocolSection") or {}
                    ident = ps.get("identificationModule") or {}
                    stat = ps.get("statusModule") or {}
                    desc = ps.get("descriptionModule") or {}
                    conds = (ps.get("conditionsModule") or {}).get("conditions") or []
                    ivs = [
                        (iv.get("name") or "")
                        for iv in ((ps.get("armsInterventionsModule") or {}).get("interventions") or [])
                        if isinstance(iv, dict) and iv.get("name")
                    ]
                    nct = _clean_field_text(ident.get("nctId") or "", 64)
                    yr = str((stat.get("startDateStruct") or {}).get("date") or "")[:4]
                    title = _clean_field_text(ident.get("officialTitle") or ident.get("briefTitle") or nct, 1000)
                    if not title:
                        continue
                    meta_bits = []
                    if conds:
                        meta_bits.append("Conditions: " + ", ".join(str(c) for c in conds[:8]))
                    if ivs:
                        meta_bits.append("Interventions: " + ", ".join(str(x) for x in ivs[:8]))
                    ab_raw = str(desc.get("briefSummary") or "")
                    ab_full = ("; ".join(meta_bits) + "\n" + ab_raw).strip() if meta_bits else ab_raw
                    out.append(
                        record(
                            "clinicaltrials",
                            id=nct or title[:32],
                            title=title,
                            authors=_clean_field_text(((ps.get("sponsorCollaboratorsModule") or {}).get("leadSponsor") or {}).get("name") or "", 500),
                            year=yr,
                            journal="ClinicalTrials.gov",
                            abstract=_clean_field_text(ab_full, 15000),
                            url=f"https://clinicaltrials.gov/study/{nct}" if nct else "",
                            type="Clinical Trial Registry",
                        )
                    )
                except Exception:
                    continue
            if on_progress:
                on_progress(len(out), total)
            token = data.get("nextPageToken")
            if not token:
                break
        return total, out[:max_records]

    total, out = _run_ct(query)
    eff_query = query
    broadened = False
    original_hits = total
    relax_reason = ""
    if total < 3 and auto_relax:
        for cand_q, cand_reason in _relax_query_candidates(query):
            if cancel_ev is not None and cancel_ev.is_set():
                break
            try:
                c_tot, c_out = _run_ct(cand_q)
            except Exception:
                continue
            if len(c_out) > len(out):
                total, out = c_tot, c_out
                eff_query = cand_q
                broadened = True
                relax_reason = cand_reason
                if total <= 5000:
                    break
    return {
        "database": "clinicaltrials",
        "hits": total,
        "records": out,
        "broadened": broadened,
        "original_hits": original_hits,
        "used_query": eff_query,
        "relax_reason": relax_reason,
    }


def _crossref_focus(query):
    """For simple supplement queries, require topic and at least one companion term."""
    operators = re.sub(r'"[^"]+"', " ", query)
    if re.search(r"\b(?:OR|NOT)\b|[()]", operators, re.I):
        return None
    phrases = re.findall(r'"[^"]+"|[^\s"]+', query)
    terms = []
    for phrase in phrases:
        words = re.findall(r"[^\W_]+", phrase.casefold())
        if not words or words == ["and"]:
            continue
        term = " ".join(words)
        if term not in terms:
            terms.append(term)
    if len(terms) < 2:
        return None
    patterns = []
    for term in terms:
        escaped = re.escape(term)
        if term.isascii():
            escaped = r"\b" + escaped + r"\b"
        patterns.append(re.compile(escaped))

    require_all = bool(re.search(r"\bAND\b", operators, re.I))
    first = 2 if '"' not in query and len(terms) >= 3 else 1

    def matches(text):
        haystack = " ".join(re.findall(r"[^\W_]+", text.casefold()))
        present = [bool(p.search(haystack)) for p in patterns]
        return all(present) if require_all else all(present[:first]) and any(present[first:])

    matches.rule = ("要求所有 AND 词项同时出现于题名或摘要" if require_all else
                    ("前两个词" if first == 2 else "首词组") + "与至少一个后续词组同时出现于题名或摘要")
    return matches


def search_crossref(query: str, max_records: int = 200, cancel_ev: Any = None,
                    focused: bool = False, on_progress: Any = None) -> dict[str, Any]:
    """Keep the server total separate from the number of locally selected candidates."""
    q_clean, _, _ = _clean_open_query(query)
    match_focus = _crossref_focus(q_clean) if focused else None
    if not q_clean:
        raise ValueError("Crossref 缺少有效检索词")
    if not focused:
        q_clean = re.sub(r"\b(?:AND|OR|NOT)\b", " ", q_clean, flags=re.I)
        q_clean = re.sub(r"[()\"']", " ", q_clean)
        q_clean = re.sub(r"\s+", " ", q_clean).strip()
        if len(q_clean) > 220:
            q_clean = q_clean[:220].rsplit(" ", 1)[0] or q_clean[:220]
    field = "query.bibliographic"
    scanned = 0

    stop_toks = {"randomized", "randomised", "controlled", "trial", "trials", "study", "studies", "meta", "analysis", "systematic", "review", "control", "usual", "care", "intervention", "effects", "effect", "patients", "older", "adults", "elderly", "group", "groups", "clinical"}
    key_toks = [t.lower() for t in re.findall(r"[A-Za-z\u4e00-\u9fff]{3,}", q_clean) if t.lower() not in stop_toks]
    req_toks = list(dict.fromkeys(key_toks))[:8]

    url = "https://api.crossref.org/works"
    email = get_secret("UNPAYWALL_EMAIL") or get_secret("NCBI_EMAIL")
    headers = {"User-Agent": f"MedAevora-Evidence/1.0 ({f'mailto:{email}' if email else 'https://github.com/MedAevora/medaevora-evidence'})"}
    out: list[dict[str, Any]] = []
    total = 0
    offset = 0
    scan_cap = min(10000, max(max_records * 2, 300))
    while len(out) < max_records and offset < scan_cap:
        if cancel_ev is not None and cancel_ev.is_set():
            break
        rows = min(500 if focused else 100, scan_cap - offset)
        params: dict[str, Any] = {field: q_clean, "rows": rows, "offset": offset}
        if email:
            params["mailto"] = email
        data = _req_json(url, params, headers=headers, cancel_ev=cancel_ev)
        msg = data.get("message") or {}
        total = int(msg.get("total-results", total or 0))
        items = msg.get("items") or []
        if not items:
            break
        for item in items:
            scanned += 1
            doi = _clean_field_text(item.get("DOI") or "", 256)
            titles = item.get("title") or []
            title = _clean_field_text(titles[0] if titles else "", 1000)
            if not title:
                continue
            ab = _clean_field_text(re.sub(r"<[^>]+>", " ", item.get("abstract") or ""), 15000)
            # Guard against huge Crossref OR-ranking noise by requiring >=2 distinct topic tokens in title/abstract
            if match_focus and not match_focus(f"{title} {ab}"):
                continue
            if not focused and total > 1000 and len(req_toks) >= 2:
                hay = f"{title} {ab}".lower()
                if sum(1 for tk in req_toks if tk in hay) < 2:
                    continue
            aus = _clean_field_text(
                "; ".join(
                    " ".join(x for x in (a.get("family"), a.get("given")) if x)
                    for a in (item.get("author") or [])[:20]
                ),
                4000,
            )
            jr_list = item.get("container-title") or []
            journal = _clean_field_text(jr_list[0] if jr_list else "", 500)
            dp = ((item.get("published-print") or item.get("published-online") or item.get("created") or {}).get("date-parts") or [[]])[0]
            yr = str(dp[0]) if dp else ""
            try:
                out.append(
                    record(
                        "crossref",
                        id=doi or title[:32],
                        title=title,
                        authors=aus,
                        year=yr,
                        journal=journal,
                        doi=doi,
                        abstract=ab,
                        volume=_clean_field_text(item.get("volume") or "", 64),
                        issue=_clean_field_text(item.get("issue") or "", 64),
                        pages=_clean_field_text(item.get("page") or "", 64),
                        url=_clean_field_text(item.get("URL") or (f"https://doi.org/{doi}" if doi else ""), 1000),
                        type=_clean_field_text(item.get("type") or "", 64),
                    )
                )
            except Exception:
                continue
            if len(out) >= max_records:
                break
        if on_progress:
            on_progress(len(out), total)
        offset += len(items)
        if len(items) < rows or offset >= total:
            break
    rule = (match_focus.rule if match_focus else
            "复杂表达式或单词组仅用站点排序，建议检查检索式" if focused else "宽检索，沿用书目关键词筛选")
    return {"database": "crossref", "hits": total, "records": out[:max_records],
            "scanned": scanned, "used_query": q_clean, "query_field": field, "rule": rule}


def probe_all_databases() -> list[dict[str, Any]]:
    """Quick connectivity & readiness matrix for all 10 DBs + OpenAlex + Europe PMC."""
    from ..catalog import DB
    from .config import load_config
    from .onboarding import browser_session_status, resolve_db_url

    cfg = load_config()
    channels = cfg.get("db_channels", {})
    bs = browser_session_status()
    bound_urls = bs.get("bound_db_urls") or {}
    rows = []
    for db, (name, url, default_ch) in DB.items():
        ch = channels.get(db, default_ch)
        has_key = False
        free_no_key = db == "pubmed"
        if db == "pubmed":
            has_key = bool(get_secret("NCBI_API_KEY"))
        elif db in ("embase", "scopus"):
            has_key = bool(get_secret("ELSEVIER_API_KEY"))
        elif db == "wos":
            has_key = bool(get_secret("WOS_API_KEY") or get_secret("WOS_EXPANDED_API_KEY"))
        ready = (ch == "api" and (has_key or free_no_key)) or (ch == "browser" and bs["profile_exists"]) or free_no_key
        rows.append({
            "db": db,
            "name": name,
            "url": resolve_db_url(db),
            "institution_bound": db in bound_urls or ("webvpn" in resolve_db_url(db).lower()),
            "channel": ch,
            "api_key_configured": has_key,
            "free_no_key": free_no_key,
            "browser_profile_ready": bs["profile_exists"],
            "ready": ready,
        })
    # Extended EBM & Open-Source Databases (no institutional login required)
    for db, name, url, ch in (
        ("openalex", "OpenAlex (2.5亿+开放学术库)", "https://openalex.org/", "api"),
        ("europepmc", "Europe PMC (含OA全文/预印本)", "https://europepmc.org/", "api"),
        ("clinicaltrials", "ClinicalTrials.gov (临床试验注册)", "https://clinicaltrials.gov/", "api"),
        ("epistemonikos", "Epistemonikos (循证系统评价库)", "https://www.epistemonikos.org/", "browser"),
        ("chictr", "ChiCTR 中国临床试验注册中心", "https://www.chictr.org.cn/searchproj.html", "browser"),
        ("crossref", "Crossref (全球/中文DOI补充)", "https://www.crossref.org/", "api"),
        ("scholar", "Google Scholar (灰色文献补充)", "https://scholar.google.com/", "browser"),
    ):
        has_key = bool(get_secret("OPENALEX_API_KEY")) if db == "openalex" else False
        rows.append({
            "db": db,
            "name": name,
            "url": url,
            "institution_bound": False,
            "channel": ch,
            "api_key_configured": has_key,
            "free_no_key": ch == "api",
            "browser_profile_ready": bs["profile_exists"],
            "ready": True if ch == "api" else bs["profile_exists"],
        })
    return rows


def test_db_api_keys() -> list[dict[str, Any]]:
    """Verify configured academic database API keys and emails live."""
    results: list[dict[str, Any]] = []

    def _probe(key: str, label: str, val: str, req_fn) -> dict[str, Any]:
        if not val and key not in ("OPENALEX_API_KEY", "NCBI_API_KEY"):
            return {"key": key, "label": label, "configured": False, "ok": None, "latency_ms": None, "detail": "未填写（可选）"}
        t0 = time.monotonic()
        try:
            detail = req_fn(val)
            return {
                "key": key,
                "label": label,
                "configured": bool(val),
                "ok": True,
                "latency_ms": int((time.monotonic() - t0) * 1000),
                "detail": detail,
            }
        except Exception as exc:
            return {
                "key": key,
                "label": label,
                "configured": bool(val),
                "ok": False,
                "latency_ms": int((time.monotonic() - t0) * 1000),
                "detail": str(exc),
            }

    def _chk_openalex(val: str) -> str:
        params: dict[str, Any] = {"filter": "title_and_abstract.search:aspirin", "per-page": 1}
        if val:
            params["api_key"] = val
        r = requests.get("https://api.openalex.org/works", params=params, timeout=12)
        if r.status_code != 200:
            raise ConnectorError(f"HTTP {r.status_code}: {r.text[:120]}")
        cnt = (r.json().get("meta") or {}).get("count", 0)
        return f"密钥可用（支持游标分页，测试命中 {cnt}）" if val else f"免密接口连通正常（测试命中 {cnt}，建议填 Key 提速）"

    def _chk_ncbi(val: str) -> str:
        params: dict[str, Any] = {"db": "pubmed", "term": "aspirin", "retmode": "json", "retmax": 1}
        if val:
            params["api_key"] = val
        r = requests.get("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi", params=params, timeout=12)
        if r.status_code != 200:
            raise ConnectorError(f"HTTP {r.status_code}: {r.text[:120]}")
        return "NCBI API Key 校验通过（10次/秒）" if val else "PubMed 免密接口正常（3次/秒）"

    def _chk_unpaywall(val: str) -> str:
        r = requests.get("https://api.unpaywall.org/v2/10.1056/NEJMoa2024816", params={"email": val}, timeout=12)
        if r.status_code != 200:
            raise ConnectorError(f"HTTP {r.status_code}: {r.text[:120]}")
        return f"邮箱 {val} 校验通过（OA 全文查询可用）"

    def _chk_elsevier(val: str) -> str:
        headers = {"Accept": "application/json", "X-ELS-APIKey": val}
        inst = get_secret("ELSEVIER_INST_TOKEN")
        if inst:
            headers["X-ELS-Insttoken"] = inst
        r = requests.get("https://api.elsevier.com/content/search/scopus", params={"query": "TITLE(aspirin)", "count": 1}, headers=headers, timeout=12)
        if r.status_code != 200:
            raise ConnectorError(f"HTTP {r.status_code}: {r.text[:120]}")
        return "Elsevier Scopus/Embase API Key 有效"

    def _chk_wos_exp(val: str) -> str:
        r = requests.get("https://wos-api.clarivate.com/api/wos", params={"databaseId": "WOS", "usrQuery": "TI=(aspirin)", "count": 1, "firstRecord": 1}, headers={"X-ApiKey": val}, timeout=12)
        if r.status_code != 200:
            raise ConnectorError(f"HTTP {r.status_code}: {r.text[:120]}")
        return "WoS Expanded API Key 有效"

    def _chk_wos_starter(val: str) -> str:
        r = requests.get("https://api.clarivate.com/apis/wos-starter/v1/documents", params={"q": "TI=(aspirin)", "limit": 1}, headers={"X-ApiKey": val}, timeout=12)
        if r.status_code != 200:
            raise ConnectorError(f"HTTP {r.status_code}: {r.text[:120]}")
        return "WoS Starter API Key 有效"

    results.append(_probe("OPENALEX_API_KEY", "OpenAlex API", get_secret("OPENALEX_API_KEY"), _chk_openalex))
    results.append(_probe("NCBI_API_KEY", "PubMed / NCBI API", get_secret("NCBI_API_KEY"), _chk_ncbi))
    results.append(_probe("UNPAYWALL_EMAIL", "Unpaywall OA 邮箱", get_secret("UNPAYWALL_EMAIL"), _chk_unpaywall))
    results.append(_probe("ELSEVIER_API_KEY", "Elsevier (Scopus/Embase)", get_secret("ELSEVIER_API_KEY"), _chk_elsevier))
    results.append(_probe("WOS_EXPANDED_API_KEY", "WoS Expanded API", get_secret("WOS_EXPANDED_API_KEY"), _chk_wos_exp))
    results.append(_probe("WOS_API_KEY", "WoS Starter API", get_secret("WOS_API_KEY"), _chk_wos_starter))
    return results
