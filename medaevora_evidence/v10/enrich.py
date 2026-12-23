"""Enrich incomplete report abstracts from public biomedical APIs and re-screen with AI."""

from __future__ import annotations

import html
import re
from typing import Any
from urllib.parse import quote

import requests
from defusedxml import ElementTree as ET

from ..v9.llm import LLMClient
from . import evidence, prompts, store

HEADERS = {"User-Agent": "MedAevora-Evidence/1.0 (https://github.com/MedAevora/medaevora-evidence)"}
TAG_RE = re.compile(r"<[^>]+>")
TOKEN_RE = re.compile(r"[a-z0-9\u3400-\u9fff]{2,}")
PMID_RE = re.compile(r"^\d{1,12}$")


def _strip_markup(text: str) -> str:
    return " ".join(html.unescape(TAG_RE.sub(" ", text or "")).split())


def _norm_doi(raw: str) -> str:
    s = str(raw or "").strip()
    s = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", s, flags=re.I)
    return s.strip().lower()


def _title_tokens(title: str) -> set[str]:
    return set(TOKEN_RE.findall(evidence.norm(title or "")))


def _title_matches(expected: str, candidate: str) -> bool:
    if not expected or not candidate:
        return False
    if evidence.norm(expected) == evidence.norm(candidate):
        return True
    a, b = _title_tokens(expected), _title_tokens(candidate)
    if not a or not b:
        return False
    return (len(a & b) / len(a | b)) >= 0.82


def _reconstruct_openalex_abstract(inv: Any) -> str:
    if not isinstance(inv, dict) or not inv:
        return ""
    pairs: list[tuple[int, str]] = []
    for word, positions in inv.items():
        if isinstance(word, str) and isinstance(positions, list):
            for pos in positions:
                if isinstance(pos, int):
                    pairs.append((pos, word))
    if not pairs:
        return ""
    pairs.sort(key=lambda item: item[0])
    return " ".join(word for _, word in pairs)


def _record_match(
    report: dict[str, Any],
    *,
    pmid: str = "",
    doi: str = "",
    title: str = "",
) -> bool:
    rep_pmid = str(report.get("pmid") or "").strip()
    rep_doi = _norm_doi(report.get("doi") or "")
    cand_doi = _norm_doi(doi)
    if rep_pmid and pmid and rep_pmid == pmid:
        return True
    if rep_doi and cand_doi and rep_doi == cand_doi:
        return True
    return _title_matches(str(report.get("title") or ""), title)


def _fetch_pubmed_xml(pmid: str, timeout: int) -> dict[str, Any] | None:
    if not PMID_RE.fullmatch(pmid):
        return None
    resp = requests.get(
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi",
        params={"db": "pubmed", "retmode": "xml", "id": pmid},
        headers=HEADERS,
        timeout=timeout,
    )
    resp.raise_for_status()
    root = ET.fromstring(resp.content)
    article = root.find(".//PubmedArticle")
    if article is None:
        return None
    title_node = article.find(".//ArticleTitle")
    title = _strip_markup("".join(title_node.itertext())) if title_node is not None else ""
    parts = []
    for node in article.findall(".//Abstract/AbstractText"):
        label = (node.attrib.get("Label") or "").strip()
        txt = _strip_markup("".join(node.itertext()))
        if txt:
            parts.append(f"{label}: {txt}" if label else txt)
    abstract = " ".join(parts)
    doi = ""
    pmcid = ""
    for aid in article.findall(".//ArticleIdList/ArticleId"):
        kind = aid.attrib.get("IdType")
        val = (aid.text or "").strip()
        if kind == "doi" and not doi:
            doi = val
        elif kind == "pmc" and not pmcid:
            pmcid = val
    pub_types = [
        (pt.text or "").strip()
        for pt in article.findall(".//PublicationTypeList/PublicationType")
        if (pt.text or "").strip()
    ]
    return {
        "source": "PubMed",
        "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
        "title": title,
        "abstract": abstract,
        "doi": doi,
        "pmid": pmid,
        "pmcid": pmcid,
        "pub_types": pub_types[:8],
        "is_oa": bool(pmcid),
    }


def _fetch_europepmc(report: dict[str, Any], timeout: int) -> dict[str, Any] | None:
    pmid = str(report.get("pmid") or "").strip()
    doi = _norm_doi(report.get("doi") or "")
    title = str(report.get("title") or "").strip()
    if pmid and PMID_RE.fullmatch(pmid):
        query = f"EXT_ID:{pmid}"
    elif doi:
        query = f'DOI:"{doi}"'
    elif title:
        query = f'TITLE:"{title[:160]}"'
    else:
        return None
    resp = requests.get(
        "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
        params={"query": query, "format": "json", "resultType": "core", "pageSize": 3},
        headers=HEADERS,
        timeout=timeout,
    )
    resp.raise_for_status()
    items = (resp.json().get("resultList") or {}).get("result") or []
    for item in items:
        cand_title = str(item.get("title") or "")
        cand_doi = str(item.get("doi") or "")
        cand_pmid = str(item.get("pmid") or "")
        if not _record_match(report, pmid=cand_pmid, doi=cand_doi, title=cand_title):
            continue
        pub_types = []
        pt_list = item.get("pubTypeList") or {}
        raw_pts = pt_list.get("pubType") or []
        if isinstance(raw_pts, list):
            pub_types = [str(v).strip() for v in raw_pts if str(v).strip()][:8]
        src_code = str(item.get("source") or "MED")
        epmc_id = str(item.get("id") or cand_pmid)
        return {
            "source": "Europe PMC",
            "url": f"https://europepmc.org/article/{quote(src_code)}/{quote(epmc_id)}",
            "title": _strip_markup(cand_title),
            "abstract": _strip_markup(str(item.get("abstractText") or "")),
            "doi": cand_doi,
            "pmid": cand_pmid,
            "pmcid": str(item.get("pmcid") or ""),
            "pub_types": pub_types,
            "is_oa": str(item.get("isOpenAccess") or "").upper() == "Y",
        }
    return None


def _fetch_openalex(report: dict[str, Any], timeout: int) -> dict[str, Any] | None:
    doi = _norm_doi(report.get("doi") or "")
    title = str(report.get("title") or "").strip()
    if doi:
        url = f"https://api.openalex.org/works/https://doi.org/{quote(doi, safe='/')}"
        resp = requests.get(url, headers=HEADERS, timeout=timeout)
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        candidates = [resp.json()]
    elif title:
        resp = requests.get(
            "https://api.openalex.org/works",
            params={"search": title[:160], "per-page": 3},
            headers=HEADERS,
            timeout=timeout,
        )
        resp.raise_for_status()
        candidates = resp.json().get("results") or []
    else:
        return None
    for item in candidates:
        if not isinstance(item, dict):
            continue
        ids = item.get("ids") or {}
        cand_doi = str(item.get("doi") or ids.get("doi") or "")
        cand_pmid_url = str(ids.get("pmid") or "")
        cand_pmid = cand_pmid_url.rstrip("/").split("/")[-1] if cand_pmid_url else ""
        cand_title = str(item.get("title") or item.get("display_name") or "")
        if not _record_match(report, pmid=cand_pmid, doi=cand_doi, title=cand_title):
            continue
        pmcid_url = str(ids.get("pmcid") or "")
        pmcid = pmcid_url.rstrip("/").split("/")[-1] if pmcid_url else ""
        oa_info = item.get("open_access") or {}
        return {
            "source": "OpenAlex",
            "url": str(item.get("id") or f"https://doi.org/{_norm_doi(cand_doi)}"),
            "title": _strip_markup(cand_title),
            "abstract": _reconstruct_openalex_abstract(item.get("abstract_inverted_index")),
            "doi": _norm_doi(cand_doi),
            "pmid": cand_pmid if PMID_RE.fullmatch(cand_pmid) else "",
            "pmcid": pmcid if pmcid.upper().startswith("PMC") else "",
            "pub_types": [str(item.get("type"))] if item.get("type") else [],
            "is_oa": bool(oa_info.get("is_oa")),
        }
    return None


def _fetch_crossref(report: dict[str, Any], timeout: int) -> dict[str, Any] | None:
    doi = _norm_doi(report.get("doi") or "")
    if not doi:
        return None
    resp = requests.get(
        f"https://api.crossref.org/works/{quote(doi, safe='/')}",
        headers=HEADERS,
        timeout=timeout,
    )
    if resp.status_code == 404:
        return None
    resp.raise_for_status()
    msg = resp.json().get("message") or {}
    titles = msg.get("title") or []
    cand_title = str(titles[0] if titles else "")
    cand_doi = str(msg.get("DOI") or doi)
    if not _record_match(report, doi=cand_doi, title=cand_title):
        return None
    return {
        "source": "Crossref",
        "url": f"https://doi.org/{quote(cand_doi, safe='/')}",
        "title": _strip_markup(cand_title),
        "abstract": _strip_markup(str(msg.get("abstract") or "")),
        "doi": _norm_doi(cand_doi),
        "pmid": "",
        "pmcid": "",
        "pub_types": [str(msg.get("type"))] if msg.get("type") else [],
        "is_oa": False,
    }


def fetch_online_evidence(
    report: dict[str, Any], *, timeout: int = 12
) -> dict[str, Any]:
    """Query free public biomedical APIs with strict identity matching."""
    hits: list[dict[str, Any]] = []
    errors: list[str] = []
    pmid = str(report.get("pmid") or "").strip()

    fetchers = [
        ("Europe PMC", lambda: _fetch_europepmc(report, timeout)),
        ("OpenAlex", lambda: _fetch_openalex(report, timeout)),
        ("Crossref", lambda: _fetch_crossref(report, timeout)),
    ]
    if pmid and PMID_RE.fullmatch(pmid):
        fetchers.insert(0, ("PubMed", lambda: _fetch_pubmed_xml(pmid, timeout)))

    for label, fn in fetchers:
        try:
            result = fn()
            if result:
                hits.append(result)
        except Exception as exc:
            errors.append(f"{label}: {type(exc).__name__}")

    # If a newly discovered PMID has no abstract yet, try PubMed XML once more.
    if not pmid:
        found_pmid = next((h["pmid"] for h in hits if h.get("pmid")), "")
        if found_pmid and PMID_RE.fullmatch(found_pmid):
            try:
                pm_hit = _fetch_pubmed_xml(found_pmid, timeout)
                if pm_hit:
                    hits.append(pm_hit)
            except Exception as exc:
                errors.append(f"PubMed: {type(exc).__name__}")

    best_abstract = max((h["abstract"] for h in hits), key=len, default="")
    merged_types = list(dict.fromkeys(pt for h in hits for pt in h.get("pub_types", [])))
    sources = [{"name": h["source"], "url": h["url"]} for h in hits]
    return {
        "hits": hits,
        "sources": sources,
        "best_abstract": best_abstract,
        "doi": next((h["doi"] for h in hits if h.get("doi")), ""),
        "pmid": next((h["pmid"] for h in hits if h.get("pmid")), ""),
        "pmcid": next((h["pmcid"] for h in hits if h.get("pmcid")), ""),
        "pub_types": merged_types,
        "is_oa": any(h.get("is_oa") for h in hits),
        "errors": errors,
    }


def enrich_and_rescreen(
    p: dict[str, Any],
    rid: str,
    *,
    language: str | None = None,
    timeout: int = 12,
    client: Any = None,
) -> dict[str, Any]:
    """Fetch public online metadata/abstract for a report and request an AI screening opinion."""
    rep = evidence.report(p, rid)
    before_len = len(str(rep.get("abstract") or "").strip())
    fetched = fetch_online_evidence(rep, timeout=timeout)

    if fetched["doi"] and not rep.get("doi"):
        rep["doi"] = fetched["doi"]
    if fetched["pmid"] and not rep.get("pmid"):
        rep["pmid"] = fetched["pmid"]
    if fetched["pmcid"] and not rep.get("pmcid"):
        rep["pmcid"] = fetched["pmcid"]

    gained_abstract = len(fetched["best_abstract"]) > before_len
    if gained_abstract:
        rep["abstract"] = fetched["best_abstract"]

    after_len = len(str(rep.get("abstract") or "").strip())
    source_names = [s["name"] for s in fetched["sources"]]
    rep["web_enrichment"] = {
        "fetched_at": store.now(),
        "sources": fetched["sources"],
        "abstract_before_len": before_len,
        "abstract_after_len": after_len,
        "gained_abstract": gained_abstract,
        "pub_types": fetched["pub_types"],
        "is_oa": fetched["is_oa"],
        "errors": fetched["errors"],
    }

    if not fetched["sources"] and not after_len:
        return {
            "id": rid,
            "enriched": False,
            "gained_abstract": False,
            "sources": [],
            "errors": fetched["errors"],
            "decision": None,
            "reason": "未从公开数据库（PubMed / Europe PMC / OpenAlex / Crossref）检索到补充摘要，建议点击「AI 帮我找全文线索」或到第 7 步手动上传 PDF。",
        }

    llm = client or LLMClient()
    payload = {
        "question": p.get("question") or p.get("title"),
        "protocol": p.get("protocol") or {},
        "report": {
            "id": rep["id"],
            "title": rep.get("title", ""),
            "year": rep.get("year", ""),
            "authors": rep.get("authors", ""),
            "doi": rep.get("doi", ""),
            "pmid": rep.get("pmid", ""),
            "pmcid": rep.get("pmcid", ""),
            "publication_types": fetched["pub_types"],
            "is_open_access": fetched["is_oa"],
            "abstract": str(rep.get("abstract") or "")[:4000],
        },
        "online_sources": source_names,
    }
    system = (
        "Based strictly on the provided study protocol and the verified metadata/abstract "
        "retrieved from public biomedical databases, decide eligibility for title/abstract screening. "
        "Only choose 'exclude' when clearly ineligible; if evidence is still insufficient, choose 'uncertain'. "
        "Do not fabricate facts outside the provided fields. "
        "Return JSON: {decision: 'include'|'exclude'|'uncertain', reason: string, missing_info: string}."
    )
    resolved_lang = prompts.resolve_language(language, str(p.get("question") or p.get("title") or ""))
    reply = llm.chat_json(
        prompts.instructions(system, resolved_lang),
        store.encode(payload),
        temperature=0,
    )
    if not isinstance(reply, dict):
        raise ValueError("AI 返回结构错误，请重试")
    decision = str(reply.get("decision") or "uncertain").strip().lower()
    if decision not in ("include", "exclude", "uncertain"):
        decision = "uncertain"
    base_reason = str(reply.get("reason") or "依据仍不足，需人工复核").strip()[:500]
    missing_info = str(reply.get("missing_info") or "").strip()[:200]
    source_label = " / ".join(dict.fromkeys(source_names))
    full_reason = base_reason
    if missing_info and decision == "uncertain":
        full_reason += f"（缺：{missing_info}）"
    if source_label:
        full_reason += f" [来源：{source_label}]"

    # Preserve any prior round screening suggestion in screen_opinions.
    prev = rep.get("ai_screen")
    round_id = f"web-{store.uid()[:8]}"
    if isinstance(prev, dict) and prev.get("decision"):
        opinions = rep.setdefault("screen_opinions", {})
        prev_key = str(prev.get("round") or f"prev-{store.uid()[:6]}")
        opinions.setdefault(prev_key, prev)
    entry = {
        "round": round_id,
        "decision": decision,
        "reason": full_reason,
        "source": "web_enrich",
        "sources": fetched["sources"],
        "stamp": store.now(),
    }
    rep["ai_screen"] = entry
    rep.setdefault("screen_opinions", {})[round_id] = entry

    return {
        "id": rid,
        "enriched": bool(fetched["sources"]),
        "gained_abstract": gained_abstract,
        "abstract_before_len": before_len,
        "abstract_after_len": after_len,
        "sources": fetched["sources"],
        "errors": fetched["errors"],
        "decision": decision,
        "reason": full_reason,
    }
