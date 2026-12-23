"""Flexible multi-format citation parser and exporter for all 10 medical databases."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from pathlib import Path
from typing import Any

from ..core import doi as clean_doi, flat, record
from ..parsers import decode as strict_decode, parse as strict_parse, pubmed_xml

SUPPORTED_IMPORT_EXTS = {".ciw", ".ris", ".nbib", ".bib", ".txt", ".enw", ".net", ".csv", ".tsv", ".xlsx", ".xml", ".json"}


def _fallback_id(db: str, title: str, year: str, idx: int) -> str:
    seed = f"{db}|{flat(title).casefold()}|{year}|{idx}"
    return "gen-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]


def _normalize_rec(db: str, raw: dict[str, Any], idx: int) -> dict[str, Any]:
    title = flat(str(raw.get("title") or ""))
    year = str(raw.get("year") or "").strip()
    m_yr = re.search(r"\b(19\d{2}|20\d{2})\b", year)
    if m_yr:
        year = m_yr.group(1)
    d = clean_doi(str(raw.get("doi") or ""))
    pmid = str(raw.get("pmid") or "").strip()
    rid = str(raw.get("id") or "").strip() or pmid or d or _fallback_id(db, title, year, idx)
    rec = {
        "database": db,
        "id": rid,
        "title": title or f"Untitled Record #{idx}",
        "authors": flat(str(raw.get("authors") or "")),
        "year": year,
        "journal": flat(str(raw.get("journal") or "")),
        "doi": d,
        "pmid": pmid,
        "abstract": flat(str(raw.get("abstract") or "")),
        "volume": flat(str(raw.get("volume") or "")),
        "issue": flat(str(raw.get("issue") or "")),
        "pages": flat(str(raw.get("pages") or "")),
        "url": str(raw.get("url") or "").strip(),
        "type": flat(str(raw.get("type") or "")),
    }
    return rec


def _decode_tolerant(path: Path) -> str:
    b = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "utf-16", "gb18030", "gbk", "latin-1"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            continue
    return b.decode("utf-8", errors="replace")


def _parse_ris_tolerant(text: str, db: str) -> list[dict[str, Any]]:
    # Try rispy first if available
    try:
        import rispy
        entries = rispy.loads(text)
        if entries:
            out = []
            for idx, e in enumerate(entries, 1):
                authors = e.get("authors") or e.get("first_authors") or e.get("secondary_authors") or []
                if isinstance(authors, list):
                    au_str = "; ".join(str(a).strip() for a in authors if a)
                else:
                    au_str = str(authors)
                sp = str(e.get("start_page") or "").strip()
                ep = str(e.get("end_page") or "").strip()
                pages = f"{sp}-{ep}" if sp and ep else (sp or ep)
                urls = e.get("urls") or []
                url = urls[0] if isinstance(urls, list) and urls else str(e.get("url") or "")
                out.append(
                    _normalize_rec(
                        db,
                        {
                            "id": e.get("accession_number") or e.get("id") or e.get("custom1") or "",
                            "title": e.get("title") or e.get("primary_title") or e.get("secondary_title") or "",
                            "authors": au_str,
                            "year": e.get("year") or e.get("publication_year") or "",
                            "journal": e.get("journal_name") or e.get("alternate_title1") or e.get("secondary_title") or "",
                            "doi": e.get("doi") or "",
                            "pmid": e.get("pmid") or "",
                            "abstract": e.get("abstract") or e.get("notes_abstract") or "",
                            "volume": e.get("volume") or "",
                            "issue": e.get("number") or e.get("issue") or "",
                            "pages": pages,
                            "url": url,
                            "type": e.get("type_of_reference") or "",
                        },
                        idx,
                    )
                )
            if out:
                return out
    except Exception:
        pass

    # Manual tolerant RIS fallback
    records: list[dict[str, Any]] = []
    cur: dict[str, list[str]] = {}
    last_tag: str | None = None
    for line in text.splitlines():
        m = re.match(r"^\s*([A-Z][A-Z0-9]{1,3})\s*-\s?(.*)$", line)
        if m:
            tag, val = m.group(1), m.group(2).strip()
            if tag == "TY" and cur:
                records.append(cur)
                cur = {}
            if tag == "ER":
                if cur:
                    records.append(cur)
                cur = {}
                last_tag = None
                continue
            cur.setdefault(tag, []).append(val)
            last_tag = tag
        elif line.strip() and last_tag and cur:
            cur[last_tag][-1] += " " + line.strip()
    if cur:
        records.append(cur)

    out = []
    for idx, d in enumerate(records, 1):
        def g(*ks, _rec=d):
            return next((_rec[k][0] for k in ks if _rec.get(k)), "")
        sp, ep = g("SP", "PG"), g("EP")
        out.append(
            _normalize_rec(
                db,
                {
                    "id": g("AN", "ID", "UT", "M1"),
                    "title": g("TI", "T1", "CT"),
                    "authors": "; ".join(d.get("AU") or d.get("A1") or d.get("FAU") or []),
                    "year": g("PY", "Y1", "DA", "DP"),
                    "journal": g("JO", "JF", "T2", "JA", "JT", "SO"),
                    "doi": g("DO", "DOI", "DI"),
                    "pmid": g("PM", "PMID"),
                    "abstract": g("AB", "N2"),
                    "volume": g("VL", "VI"),
                    "issue": g("IS", "IP"),
                    "pages": f"{sp}-{ep}" if sp and ep else sp,
                    "url": g("UR", "L1"),
                    "type": g("TY"),
                },
                idx,
            )
        )
    return out


def _parse_cnki_refworks(text: str, db: str) -> list[dict[str, Any]]:
    """Parse CNKI/Wanfang RefWorks & NoteExpress tagged text (RT/A1/T1/JF/YR/AB or %0/%A/%T/%J/%D/%X)."""
    blocks = re.split(r"\n\s*\n+", text.strip())
    out: list[dict[str, Any]] = []
    for idx, blk in enumerate(blocks, 1):
        lines = blk.splitlines()
        fields: dict[str, list[str]] = {}
        last = None
        is_endnote = any(l.lstrip().startswith("%") for l in lines[:5])
        for line in lines:
            if is_endnote:
                m = re.match(r"^\s*%([A-Za-z0-9])\s+(.*)$", line)
            else:
                m = re.match(r"^\s*([A-Z][A-Z0-9])\s+(.+)$", line)
            if m:
                k, v = m.group(1), m.group(2).strip()
                fields.setdefault(k, []).append(v)
                last = k
            elif line.strip() and last:
                fields[last][-1] += " " + line.strip()
        if not fields:
            continue
        def g(*ks, _rec=fields):
            return next((_rec[k][0] for k in ks if _rec.get(k)), "")
        if is_endnote:
            rec = {
                "title": g("T"),
                "authors": "; ".join(fields.get("A", [])),
                "journal": g("J", "B"),
                "year": g("D"),
                "volume": g("V"),
                "issue": g("N"),
                "pages": g("P"),
                "abstract": g("X"),
                "doi": g("R"),
                "url": g("U"),
                "type": g("0"),
            }
        else:
            rec = {
                "title": g("T1", "TI"),
                "authors": "; ".join(fields.get("A1") or fields.get("AU") or []),
                "journal": g("JF", "JO", "T2"),
                "year": g("YR", "PY"),
                "volume": g("VO", "VL"),
                "issue": g("IS"),
                "pages": g("OP", "SP"),
                "abstract": g("AB"),
                "doi": g("DO"),
                "url": g("LK", "UR"),
                "type": g("RT"),
            }
        if rec["title"] or rec["abstract"]:
            out.append(_normalize_rec(db, rec, idx))
    return out


def _parse_sinomed_text(text: str, db: str) -> list[dict[str, Any]]:
    """Parse SinoMed exports with native title, author, source, abstract and year labels."""
    blocks = re.split(r"(?m)(?=^(?:序号|记录号|篇名|题名|Title)\s*[:：])", text.strip())
    out: list[dict[str, Any]] = []
    for idx, blk in enumerate(blocks, 1):
        if not blk.strip():
            continue
        kv: dict[str, str] = {}
        cur_k = None
        for line in blk.splitlines():
            m = re.match(r"^\s*([^:：\n]{1,16})\s*[:：]\s*(.*)$", line)
            if m:
                cur_k = m.group(1).strip().casefold()
                kv[cur_k] = m.group(2).strip()
            elif line.strip() and cur_k:
                kv[cur_k] = (kv.get(cur_k, "") + " " + line.strip()).strip()
        title = kv.get("题名") or kv.get("篇名") or kv.get("标题") or kv.get("title") or ""
        if not title:
            continue
        out.append(
            _normalize_rec(
                db,
                {
                    "id": kv.get("记录号") or kv.get("id") or "",
                    "title": title,
                    "authors": kv.get("作者") or kv.get("author") or "",
                    "journal": kv.get("出处") or kv.get("刊名") or kv.get("来源") or kv.get("journal") or "",
                    "year": kv.get("年") or kv.get("出版年") or kv.get("year") or "",
                    "volume": kv.get("卷") or "",
                    "issue": kv.get("期") or "",
                    "pages": kv.get("页码") or kv.get("页") or "",
                    "abstract": kv.get("摘要") or kv.get("abstract") or "",
                    "doi": kv.get("doi") or "",
                    "pmid": kv.get("pmid") or "",
                },
                idx,
            )
        )
    return out


def _parse_bibtex(text: str, db: str) -> list[dict[str, Any]]:
    entries = re.split(r"(?=@[A-Za-z]+\s*\{)", text)
    out: list[dict[str, Any]] = []
    for idx, ent in enumerate(entries, 1):
        ent = ent.strip()
        if not ent.startswith("@"):
            continue
        m_head = re.match(r"^@([A-Za-z]+)\s*\{\s*([^,\n]*)\s*,", ent)
        if not m_head:
            continue
        entry_type, cite_key = m_head.group(1), m_head.group(2).strip()
        fields: dict[str, str] = {}
        for m in re.finditer(r"(\w+)\s*=\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|\"([^\"]*)\"|(\d+))", ent[m_head.end():], re.DOTALL):
            k = m.group(1).casefold()
            v = m.group(2) if m.group(2) is not None else (m.group(3) if m.group(3) is not None else m.group(4))
            fields[k] = re.sub(r"\s+", " ", (v or "").replace("{", "").replace("}", "")).strip()
        if not fields.get("title"):
            continue
        out.append(
            _normalize_rec(
                db,
                {
                    "id": cite_key or fields.get("pmid") or fields.get("doi") or "",
                    "title": fields.get("title", ""),
                    "authors": fields.get("author", "").replace(" and ", "; "),
                    "journal": fields.get("journal") or fields.get("booktitle") or "",
                    "year": fields.get("year", ""),
                    "volume": fields.get("volume", ""),
                    "issue": fields.get("number", ""),
                    "pages": fields.get("pages", "").replace("--", "-"),
                    "doi": fields.get("doi", ""),
                    "pmid": fields.get("pmid", ""),
                    "abstract": fields.get("abstract", ""),
                    "url": fields.get("url", ""),
                    "type": entry_type,
                },
                idx,
            )
        )
    return out


def _parse_tabular_rows(rows: list[dict[str, Any]], db: str) -> list[dict[str, Any]]:
    aliases = {
        "id": ("id", "ut", "ut (unique wos id)", "eid", "accession number", "embase accession number", "central id", "pmid", "文献编号", "入藏号", "唯一标识"),
        "title": ("title", "article title", "document title", "ti", "题名", "篇名", "标题", "文献题名"),
        "authors": ("authors", "author", "author full names", "au", "作者", "著者"),
        "year": ("year", "publication year", "pubyear", "py", "年份", "出版年", "年"),
        "journal": ("journal", "source title", "source", "journal/book", "so", "期刊", "刊名", "来源", "文献来源", "杂志"),
        "doi": ("doi", "di"),
        "pmid": ("pmid", "pubmed id"),
        "abstract": ("abstract", "ab", "摘要"),
        "volume": ("volume", "vl", "卷"),
        "issue": ("issue", "is", "期"),
        "pages": ("pages", "page", "pg", "页码"),
        "url": ("url", "link", "链接"),
        "type": ("type", "document type", "publication type", "文献类型"),
    }
    out = []
    for idx, r in enumerate(rows, 1):
        normed = {str(k).strip().casefold(): ("" if v is None else str(v).strip()) for k, v in r.items() if k is not None}
        mapped = {}
        for field, keys in aliases.items():
            mapped[field] = next((normed[k] for k in keys if normed.get(k)), "")
        if mapped["title"] or mapped["abstract"]:
            out.append(_normalize_rec(db, mapped, idx))
    return out


def _parse_wos_tagged(text: str, db: str) -> list[dict[str, Any]]:
    """Read Web of Science tagged records bounded by PT and ER."""
    out = []
    fields = None
    last = None
    for line in text.splitlines():
        if line.startswith("PT "):
            fields = {"PT": [line[3:].strip()]}
            last = "PT"
        elif line.strip() == "ER" and fields is not None:
            def first(tag, _rec=fields):
                return " ".join(_rec.get(tag, []))

            if first("TI"):
                out.append(_normalize_rec(db, {
                    "id": first("UT"), "title": first("TI"), "journal": first("SO"),
                    "authors": "; ".join(fields.get("AU", [])), "doi": first("DI"),
                    "pmid": first("PM"), "year": first("PY"), "abstract": first("AB"),
                    "volume": first("VL"), "issue": first("IS"),
                    "pages": "-".join(v for v in (first("BP"), first("EP")) if v),
                    "type": first("DT")
                }, len(out) + 1))
            fields = None
        elif fields is not None:
            if (tag := re.match(r"^([A-Z0-9]{2}) (.*)$", line)):
                last = tag[1]
                fields.setdefault(last, []).append(tag[2].strip())
            elif last and line.startswith("   "):
                fields[last].append(line.strip())
    return out


def parse_any_citation_file(path: str | Path, db: str = "manual") -> list[dict[str, Any]]:
    """Parse bibliographic exports across PubMed XML, NBIB, RIS, BibTeX, CNKI RefWorks, EndNote, SinoMed, CSV, TSV, XLSX, JSON."""
    p = Path(path)
    ext = p.suffix.lower()

    # Try strict parser first when format matches cleanly
    try:
        if ext in (".xml", ".nbib", ".ris", ".json"):
            res = strict_parse(p, db)
            if res:
                return res
    except Exception:
        pass

    if ext == ".xml":
        raw = p.read_bytes()
        if b"<PubmedArticleSet" in raw[:2048]:
            return pubmed_xml(raw)

    if ext == ".json":
        data = json.loads(_decode_tolerant(p))
        if isinstance(data, list):
            return _parse_tabular_rows([x for x in data if isinstance(x, dict)], db)

    if ext in (".csv", ".tsv"):
        txt = _decode_tolerant(p)
        delim = "\t" if ext == ".tsv" else ","
        reader = csv.DictReader(io.StringIO(txt), delimiter=delim)
        return _parse_tabular_rows(list(reader), db)

    if ext == ".xlsx":
        from openpyxl import load_workbook
        wb = load_workbook(p, read_only=True, data_only=True)
        try:
            ws = wb.active
            it = ws.iter_rows(values_only=True)
            hdr = [str(c or "").strip() for c in next(it, ())]
            dict_rows = [dict(zip(hdr, row)) for row in it if any(c is not None and str(c).strip() for c in row)]
            return _parse_tabular_rows(dict_rows, db)
        finally:
            wb.close()

    txt = _decode_tolerant(p)
    if not txt.strip():
        raise ValueError("导入文件为空")

    # Auto-detect text citation format
    head = txt.lstrip()[:2000]
    if ext == ".ciw" or re.search(r"(?m)^FN .*(Clarivate|Web of Science|Thomson Reuters)", head, re.I):
        res = _parse_wos_tagged(txt, db)
        if res:
            return res
    if ext == ".bib" or re.search(r"(?m)^@[A-Za-z]+\s*\{", head):
        res = _parse_bibtex(txt, db)
        if res:
            return res
    if re.search(r"(?m)^\s*PMID\s*-", head):
        from ..parsers import tagged
        return tagged(txt, "pubmed", "nbib")
    if re.search(r"(?m)^\s*TY\s*-", head) or ext == ".ris":
        res = _parse_ris_tolerant(txt, db)
        if res:
            return res
    if re.search(r"(?m)^\s*(RT\s+|%0\s+|%T\s+|T1\s+)", head) or ext == ".enw":
        res = _parse_cnki_refworks(txt, db)
        if res:
            return res
    if re.search(r"(?m)^(?:序号|记录号|篇名|题名)\s*[:：]", head):
        res = _parse_sinomed_text(txt, db)
        if res:
            return res
    # Last resort: try CSV/TSV sniffing in .txt
    if "\t" in head:
        res = _parse_tabular_rows(list(csv.DictReader(io.StringIO(txt), delimiter="\t")), db)
        if res:
            return res
    raise ValueError(f"未能识别文件 {p.name} 的题录格式。支持 RIS、NBIB、BibTeX(.bib)、CNKI/万方 RefWorks/EndNote(.txt/.enw)、SinoMed(.txt)、PubMed XML、CSV/TSV、XLSX、JSON。")


def export_bibtex(records: list[dict[str, Any]], path: str | Path) -> None:
    lines: list[str] = []
    for i, r in enumerate(records, 1):
        key = re.sub(r"[^A-Za-z0-9_]", "", str(r.get("id") or f"rec{i}")) or f"rec{i}"
        lines.append(f"@article{{{key},")
        for bib_k, rec_k in (
            ("title", "title"),
            ("author", "authors"),
            ("journal", "journal"),
            ("year", "year"),
            ("volume", "volume"),
            ("number", "issue"),
            ("pages", "pages"),
            ("doi", "doi"),
            ("pmid", "pmid"),
            ("abstract", "abstract"),
            ("url", "url"),
        ):
            val = str(r.get(rec_k) or "").replace("{", "(").replace("}", ")").strip()
            if val:
                lines.append(f"  {bib_k} = {{{val}}},")
        lines.append("}\n")
    Path(path).write_text("\n".join(lines), encoding="utf-8")
