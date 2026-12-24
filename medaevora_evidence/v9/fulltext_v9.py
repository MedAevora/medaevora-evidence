"""Multi-tier Full-Text Acquisition (Tier 1: OA APIs; Tier 2: Persistent Browser Institutional Access; Tier 3: Manual PDF Upload + Text Extraction)."""
from __future__ import annotations

import hashlib
import re
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote, urljoin

import requests
from defusedxml import ElementTree as ET

from .config import get_secret
from .onboarding import run_in_browser_session

_HEADERS = {"User-Agent": "MedAevora-Evidence/1.0 (https://github.com/MedAevora/medaevora-evidence)"}
_FT_JOBS: dict[str, dict[str, Any]] = {}
_FT_LOCK = threading.Lock()


def safe_key(record_key: str) -> str:
    return hashlib.sha256(record_key.encode("utf-8")).hexdigest()[:20]


def fulltext_dir(project_dir: Path) -> Path:
    d = project_dir / "v9" / "fulltext"
    d.mkdir(parents=True, exist_ok=True)
    return d


def extract_text_from_file(path: Path) -> str:
    if not path.exists():
        return ""
    if path.suffix.lower() == ".pdf":
        info = extract_pdf_structured(path)
        return info["full_text"]
    if path.suffix.lower() == ".xml":
        root = ET.fromstring(path.read_bytes(), forbid_entities=True, forbid_external=True)
        return " ".join(t.strip() for t in root.itertext() if t and t.strip())
    return path.read_text(encoding="utf-8", errors="replace")


def extract_pdf_structured(path: Path, max_pages: int = 60, llm_budget: int = 34000) -> dict[str, Any]:
    """Extract per-page PDF text, metadata heuristics, scanned-PDF flag, and table-prioritized LLM digest."""
    if not path.exists():
        return {"page_count": 0, "chars": 0, "likely_scanned": False, "guess_title": "", "guess_doi": "", "guess_year": "", "full_text": "", "llm_digest": ""}
    from pypdf import PdfReader

    reader = PdfReader(str(path), strict=False)
    total_pages = len(reader.pages)
    pages_txt: list[tuple[int, str]] = []
    for i, page in enumerate(reader.pages[:max_pages], 1):
        try:
            t = (page.extract_text() or "").strip()
        except Exception:
            t = ""
        if t:
            pages_txt.append((i, t))
    full_text = "\n\n".join(f"[Page {i}]\n{t}" for i, t in pages_txt)
    total_chars = sum(len(t) for _, t in pages_txt)
    likely_scanned = total_pages > 0 and total_chars < max(120, total_pages * 35)

    p1 = pages_txt[0][1] if pages_txt else ""
    head_lines = [ln.strip() for ln in p1.splitlines() if len(ln.strip()) >= 8 and not re.match(r"^(?:http|doi:|www\.|copyright|©|page \d+)", ln.strip(), re.I)]
    guess_title = ""
    for ln in head_lines[:10]:
        if len(ln) >= 18:
            guess_title = ln[:220]
            break
    if not guess_title and head_lines:
        guess_title = head_lines[0][:220]
    m_doi = re.search(r"\b(10\.\d{4,9}/[^\s\"<>()\[\];,]+)", full_text[:8000], flags=re.I)
    guess_doi = m_doi.group(1).rstrip(".,;)") if m_doi else ""
    m_yr = re.search(r"\b(19\d{2}|20\d{2})\b", p1[:2000])
    guess_year = m_yr.group(1) if m_yr else ""

    # Prioritize Page 1-2 (Title/Abstract/Intro) + pages rich in Methods/Results/Tables/Stats for LLM extraction
    if len(full_text) <= llm_budget:
        llm_digest = full_text
    else:
        signal_re = re.compile(
            r"\b(?:table|results?|methods?|randomiz|blind|outcome|mortality|events?|mean|sd|median|iqr|ci|hazard|odds|risk ratio|p\s*[<=>])\b|表\s*\d|结果|方法|随机|盲法|对照|例",
            flags=re.I,
        )
        scored: list[tuple[int, int, str]] = []
        for idx_p, (pno, txt) in enumerate(pages_txt):
            bonus = 10000 if pno <= 2 else (5000 if pno == len(pages_txt) else 0)
            hits = len(signal_re.findall(txt)) * 120 + len(re.findall(r"\d+(?:\.\d+)?\s*(?:%|±|\(\d)", txt)) * 25
            scored.append((bonus + hits, pno, f"[Page {pno}]\n{txt}"))
        scored.sort(key=lambda x: x[0], reverse=True)
        picked: list[tuple[int, str]] = []
        used = 0
        for _, pno, blk in scored:
            if used + len(blk) <= llm_budget or not picked:
                picked.append((pno, blk[:llm_budget]))
                used += len(blk)
        picked.sort(key=lambda x: x[0])
        llm_digest = "\n\n".join(b for _, b in picked)[:llm_budget]

    return {
        "page_count": total_pages,
        "chars": len(full_text),
        "likely_scanned": likely_scanned,
        "guess_title": guess_title,
        "guess_doi": guess_doi,
        "guess_year": guess_year,
        "full_text": full_text,
        "llm_digest": llm_digest,
    }


def _try_download_pdf(url: str, dest: Path) -> bool:
    if not url or not url.startswith("http"):
        return False
    try:
        r = requests.get(url, headers={**_HEADERS, "Accept": "application/pdf,*/*"}, timeout=30, allow_redirects=True, stream=True)
        if r.status_code != 200:
            return False
        data = b""
        for chunk in r.iter_content(65536):
            data += chunk
            if len(data) > 80 * 1024 * 1024:
                return False
        if data[:5] != b"%PDF-":
            return False
        dest.write_bytes(data)
        return True
    except Exception:
        return False


def discover_oa_candidates(rec: dict[str, Any]) -> list[dict[str, str]]:
    candidates: list[dict[str, str]] = []
    doi = (rec.get("doi") or "").strip()
    pmid = (rec.get("pmid") or "").strip()
    pmcid = str(rec.get("pmcid") or "").strip().upper()
    if rec.get("oa_pdf_url"):
        candidates.append({"source": "Record OA", "kind": "pdf", "url": rec["oa_pdf_url"]})
    if re.fullmatch(r"PMC\d+", pmcid):
        candidates.append({"source": "Europe PMC XML", "kind": "xml", "url": f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML", "pmcid": pmcid})
        candidates.append({"source": "PMC PDF", "kind": "pdf", "url": f"https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/pdf/"})

    # 1. Europe PMC
    if doi or re.fullmatch(r"\d+", pmid):
        try:
            q = f'DOI:"{doi}"' if doi else f"EXT_ID:{pmid} AND SRC:MED"
            r = requests.get("https://www.ebi.ac.uk/europepmc/webservices/rest/search", params={"query": q, "format": "json", "resultType": "core", "pageSize": 5}, timeout=20)
            if r.status_code == 200:
                for x in (r.json().get("resultList") or {}).get("result") or []:
                    pmc = x.get("pmcid") or ""
                    if re.fullmatch(r"PMC\d+", pmc) and x.get("isOpenAccess") == "Y":
                        candidates.append({"source": "Europe PMC XML", "kind": "xml", "url": f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmc}/fullTextXML", "pmcid": pmc})
                        candidates.append({"source": "PMC PDF", "kind": "pdf", "url": f"https://pmc.ncbi.nlm.nih.gov/articles/{pmc}/pdf/"})
                    for u in (x.get("fullTextUrlList") or {}).get("fullTextUrl") or []:
                        if u.get("availabilityCode") == "OA" and u.get("url"):
                            kind = "pdf" if (u.get("documentStyle") or "").lower() == "pdf" else "landing"
                            candidates.append({"source": "Europe PMC", "kind": kind, "url": u["url"]})
        except Exception:
            pass

    # 2. OpenAlex (pyalex)
    if doi:
        try:
            import pyalex
            email = get_secret("UNPAYWALL_EMAIL") or get_secret("NCBI_EMAIL")
            if email:
                pyalex.config.email = email
            w = pyalex.Works()[f"https://doi.org/{doi}"]
            for loc in ([w.get("best_oa_location")] + (w.get("oa_locations") or [])):
                if isinstance(loc, dict) and loc.get("pdf_url"):
                    candidates.append({"source": "OpenAlex", "kind": "pdf", "url": loc["pdf_url"]})
        except Exception:
            pass

    # 3. Unpaywall
    unpaywall_email = get_secret("UNPAYWALL_EMAIL") or get_secret("NCBI_EMAIL")
    if doi and unpaywall_email:
        try:
            r = requests.get(f"https://api.unpaywall.org/v2/{quote(doi, safe='/')}", params={"email": unpaywall_email}, timeout=20)
            if r.status_code == 200:
                for loc in r.json().get("oa_locations") or []:
                    if loc.get("url_for_pdf"):
                        candidates.append({"source": "Unpaywall", "kind": "pdf", "url": loc["url_for_pdf"]})
        except Exception:
            pass

    # Deduplicate URLs preserving order
    seen = set()
    uniq = []
    for c in candidates:
        if c["url"] not in seen:
            seen.add(c["url"])
            uniq.append(c)
    return uniq


def fetch_oa_fulltext(project_dir: Path, rec: dict[str, Any]) -> dict[str, Any]:
    """Attempt free OA PDF or JATS XML retrieval for one record."""
    ft_dir = fulltext_dir(project_dir)
    key_id = safe_key(rec["record_key"])
    pdf_dest = ft_dir / f"{key_id}.pdf"
    xml_dest = ft_dir / f"{key_id}.xml"

    if pdf_dest.exists():
        return {"record_key": rec["record_key"], "status": "AVAILABLE", "file": pdf_dest.name, "format": "pdf", "source": "cached"}
    if xml_dest.exists():
        return {"record_key": rec["record_key"], "status": "AVAILABLE", "file": xml_dest.name, "format": "xml", "source": "cached"}

    candidates = discover_oa_candidates(rec)
    for c in candidates:
        if c["kind"] == "pdf" and _try_download_pdf(c["url"], pdf_dest):
            return {"record_key": rec["record_key"], "status": "AVAILABLE", "file": pdf_dest.name, "format": "pdf", "source": c["source"], "url": c["url"]}
    for c in candidates:
        if c["kind"] == "xml":
            try:
                r = requests.get(c["url"], headers=_HEADERS, timeout=30)
                if r.status_code == 200 and b"<article" in r.content[:2048]:
                    xml_dest.write_bytes(r.content)
                    return {"record_key": rec["record_key"], "status": "AVAILABLE", "file": xml_dest.name, "format": "xml", "source": c["source"], "url": c["url"]}
            except Exception:
                pass
    return {"record_key": rec["record_key"], "status": "NOT_FOUND_OA", "candidates": candidates}


def launch_browser_fulltext(project_dir: Path, rec: dict[str, Any], on_saved: Any = None) -> dict[str, Any]:
    """Open logged-in persistent Chromium on DOI / publisher / CNKI page and auto-capture PDF download."""
    ft_dir = fulltext_dir(project_dir)
    key_id = safe_key(rec["record_key"])
    pdf_dest = ft_dir / f"{key_id}.pdf"

    target_url = ""
    if rec.get("doi"):
        target_url = f"https://doi.org/{rec['doi'].strip()}"
    elif rec.get("url") and str(rec["url"]).startswith("http"):
        target_url = str(rec["url"]).strip()
    elif rec.get("pmid"):
        target_url = f"https://pubmed.ncbi.nlm.nih.gov/{rec['pmid']}/"
    else:
        q = quote(str(rec.get("title") or ""))
        target_url = f"https://scholar.google.com/scholar?q={q}"

    job_key = f"{project_dir.name}:{key_id}"
    with _FT_LOCK:
        _FT_JOBS[job_key] = {"status": "RUNNING", "message": f"正在使用持久化浏览器打开 {target_url} ..."}

    def _run():
        try:
            def _task(ctx):
                saved = False
                pg = ctx.new_page()
                try:
                    def on_dl(dl):
                        nonlocal saved
                        tmp_path = ft_dir / f"_tmp_{key_id}_{int(time.time())}.pdf"
                        dl.save_as(str(tmp_path))
                        if tmp_path.read_bytes()[:5] == b"%PDF-":
                            tmp_path.replace(pdf_dest)
                            saved = True
                            if on_saved:
                                on_saved(rec["record_key"], pdf_dest.name, "browser")
                            with _FT_LOCK:
                                _FT_JOBS[job_key] = {"status": "DONE", "file": pdf_dest.name, "message": "已成功捕获全文 PDF！"}
                        else:
                            tmp_path.unlink(missing_ok=True)

                    def on_resp(resp):
                        nonlocal saved
                        if saved:
                            return
                        ct = (resp.headers.get("content-type") or "").lower()
                        if "application/pdf" in ct and resp.status == 200:
                            try:
                                body = resp.body()
                                if body[:5] == b"%PDF-":
                                    pdf_dest.write_bytes(body)
                                    saved = True
                                    if on_saved:
                                        on_saved(rec["record_key"], pdf_dest.name, "browser-intercept")
                                    with _FT_LOCK:
                                        _FT_JOBS[job_key] = {"status": "DONE", "file": pdf_dest.name, "message": "已自动截获 PDF 全文响应！"}
                            except Exception:
                                pass

                    pg.on("download", on_dl)
                    pg.on("response", on_resp)
                    pg.goto(target_url, wait_until="domcontentloaded", timeout=45000)
                    pg.bring_to_front()

                    if not saved:
                        try:
                            meta_pdf = pg.locator("meta[name='citation_pdf_url']").first.get_attribute("content", timeout=2000)
                            if meta_pdf:
                                abs_pdf = urljoin(pg.url, meta_pdf)
                                cookies = {c["name"]: c["value"] for c in ctx.cookies(abs_pdf)}
                                r = requests.get(abs_pdf, cookies=cookies, headers=_HEADERS, timeout=25)
                                if r.status_code == 200 and r.content[:5] == b"%PDF-":
                                    pdf_dest.write_bytes(r.content)
                                    saved = True
                                    if on_saved:
                                        on_saved(rec["record_key"], pdf_dest.name, "browser-cookie-pdf")
                                    with _FT_LOCK:
                                        _FT_JOBS[job_key] = {"status": "DONE", "file": pdf_dest.name, "message": "已通过机构会话自动下载 PDF！"}
                        except Exception:
                            pass

                    if not saved:
                        with _FT_LOCK:
                            _FT_JOBS[job_key] = {"status": "WAITING_USER", "message": "请在打开的浏览器标签页中点击 PDF 下载按钮，下载后自动保存。"}
                        deadline = time.monotonic() + 90
                        while not pg.is_closed() and not saved and time.monotonic() < deadline:
                            pg.wait_for_timeout(500)
                finally:
                    if saved and not pg.is_closed():
                        try:
                            pg.close()
                        except Exception:
                            pass
                return saved

            saved_ok = run_in_browser_session(_task, timeout=120.0)
            with _FT_LOCK:
                if not saved_ok:
                    _FT_JOBS[job_key] = {"status": "CANCELLED", "message": "暂未捕获到 PDF（可点击手动上传 PDF）。"}
        except Exception as exc:
            with _FT_LOCK:
                _FT_JOBS[job_key] = {"status": "ERROR", "message": f"浏览器获取全文失败：{exc}"}

    threading.Thread(target=_run, daemon=True).start()
    return {"started": True, "job_key": job_key}


def fulltext_job_status(project_dir: Path, record_key: str) -> dict[str, Any]:
    job_key = f"{project_dir.name}:{safe_key(record_key)}"
    with _FT_LOCK:
        return dict(_FT_JOBS.get(job_key, {"status": "IDLE"}))
