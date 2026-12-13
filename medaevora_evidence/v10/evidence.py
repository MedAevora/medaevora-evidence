import csv
import hashlib
import io
import json
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from openpyxl import load_workbook, Workbook
from pypdf import PdfReader
from ..v9 import config, parsers_ext, fulltext_v9
from ..core import doi
from . import store
from .routes import LABELS, ROUTES


def norm(v):
    return re.sub(r"[\W_]+", "", str(v).casefold())


ALIASES = {norm(k): k for k in LABELS}
ALIASES.update({norm(v): k for k, v in LABELS.items()})
ALIASES.update(
    {
        "study": "study_id",
        "studlab": "study_id",
        "研究": "study_id",
        "作者": "study_id",
        "病例数": "events",
        "总人数": "n",
        "样本量": "n",
        "事件数": "events",
        "total": "n",
        "event": "events",
        "置信下限": "lo",
        "置信上限": "hi",
        "lower": "lo",
        "upper": "hi",
        "治疗组事件数": "events_t",
        "治疗组人数": "n_t",
        "对照组事件数": "events_c",
        "对照组人数": "n_c",
        "标准误": "se",
        "效应量": "estimate",
        "treatment": "arm",
        "干预组": "arm",
        "人时": "person_time",
    }
)


def workbook(sheets):
    w = Workbook()
    w.remove(w.active)
    for title, rows in sheets.items():
        sheet = w.create_sheet(title[:31])
        for row in rows:
            sheet.append(
                [store.encode(x) if isinstance(x, (dict, list)) else x for x in row]
            )
            for c in sheet[sheet.max_row]:
                if c.data_type == "f":
                    c.data_type = "s"
        sheet.freeze_panes = "B2"
        sheet.auto_filter.ref = sheet.dimensions
        for col in sheet.columns:
            sheet.column_dimensions[col[0].column_letter].width = min(
                48, max([14] + [2 * len(str(c.value)) for c in col[:30]])
            )
    output = io.BytesIO()
    w.save(output)
    return output.getvalue()


def read_table(blob, filename, spec, sheet="", mapping=None):
    ext = Path(filename).suffix.lower()
    sheets = []
    if ext == ".xlsx":
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            if sum(x.file_size for x in archive.infolist()) > 100_000_000:
                raise ValueError("表格解压后过大")
        w = load_workbook(io.BytesIO(blob), read_only=True, data_only=True)
        sheets = w.sheetnames
        ws = w[sheet] if sheet else w.active
        sheet = ws.title
        lines = list(ws.iter_rows(values_only=True))
        w.close()
    else:
        try:
            text = blob.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = blob.decode("gb18030")
        lines = list(
            csv.reader(io.StringIO(text), delimiter="\t" if ext == ".tsv" else ",")
        )
    if not lines:
        raise ValueError("空表格")
    header = [str(x or "").strip() for x in lines[0]]
    if len(header) != len(set(header)):
        raise ValueError("表头名称重复，请区分组别")
    cols = ROUTES[spec["route"]]["metrics"][spec["metric"]]["cols"]
    mapping = mapping or {}
    choices = {
        k: mapping.get(
            k,
            ALIASES.get(norm(k), "estimate" if norm(k) == norm(spec["metric"]) else ""),
        )
        for k in header
    }
    if not mapping:
        for k, v in list(choices.items()):
            if v and list(choices.values()).count(v) > 1:
                for column in choices:
                    if choices[column] == v:
                        choices[column] = ""
    selected = [v for v in choices.values() if v in cols]
    if len(selected) != len(set(selected)):
        raise ValueError("两列映射到同一字段，请先区分")
    rows = []
    for i, line in enumerate(lines[1:], 2):
        if not any(x is not None and str(x).strip() for x in line):
            continue
        row = {
            choices[k]: str(v).strip()
            for k, v in zip(header, line)
            if choices[k] in cols and v is not None
        }
        row.setdefault(
            "source", f"{filename} / {sheet or (sheets[0] if sheets else 'CSV')} / {i}"
        )
        rows.append(row)
    return dict(headers=header, mapping=choices, sheets=sheets, sheet=sheet, rows=rows)


def folder(p):
    d = store.root() / p["id"]
    if d.is_symlink():
        raise ValueError("无效课题路径")
    d.mkdir(exist_ok=True, mode=0o700)
    return d


def save_file(p, blob, ext):
    suffix = ext.lower()
    if suffix not in (".pdf", ".xml"):
        raise ValueError("不支持此全文格式")
    name = hashlib.sha256(blob).hexdigest() + suffix
    dest = folder(p) / name
    if not dest.exists():
        dest.write_bytes(blob)
    return name


def attachment(p, name):
    if not re.fullmatch(r"[a-f0-9]{64}\.(pdf|xml)", name):
        raise ValueError("无效附件")
    path = folder(p) / name
    if (
        path.is_symlink()
        or not path.is_file()
        or hashlib.sha256(path.read_bytes()).hexdigest() != name[:64]
    ):
        raise ValueError("原文缺失或内容已变更")
    return path


def register(p, recs, db, **meta):
    batch = meta.pop("batch_id", None) or store.uid()
    lookup = {}

    def index(r):
        for version in (r, *r.get("aliases", [])):
            for k in ("doi", "pmid", "title"):
                val = version.get(k)
                if val and (k != "title" or len(norm(val)) >= 12):
                    lookup[(k, norm(val) if k == "title" else val)] = r

    for r in p["reports"]:
        index(r)
    next_report = p.get(
        "next_report_num",
        max(
            (int(r["id"][1:]) for r in p["reports"] if re.fullmatch(r"R\d+", r["id"])),
            default=0,
        )
        + 1,
    )
    ids = []
    for raw in recs:
        title = str(raw.get("title") or raw.get("id") or "Untitled")
        di = doi(str(raw.get("doi") or "")) or ""
        pm = str(raw.get("pmid") or "")
        strong = lookup.get(("doi", di)) or lookup.get(("pmid", pm))
        r = strong or lookup.get(("title", norm(title)))
        if r and (
            (
                di
                and r["doi"]
                and not any(v.get("doi") == di for v in (r, *r.get("aliases", [])))
            )
            or (
                pm
                and r["pmid"]
                and not any(v.get("pmid") == pm for v in (r, *r.get("aliases", [])))
            )
            or (
                not strong
                and raw.get("year")
                and r["year"]
                and str(raw["year"]) != r["year"]
            )
        ):
            r = None
        if not r:
            r = dict(
                id="R%05d" % next_report,
                title=title,
                doi=di,
                pmid=pm,
                records=[],
                abstract=str(raw.get("abstract") or ""),
                year=str(raw.get("year") or ""),
                pmcid=str(raw.get("pmcid") or ""),
                authors=raw.get("authors")
                or raw.get("author")
                or raw.get("first_author")
                or "",
                files=[],
                screen="pending",
                full="pending",
                reason="",
                studies=[],
            )
            next_report += 1
            p["reports"].append(r)
        r["doi"] = r["doi"] or di
        r["pmid"] = r["pmid"] or pm
        if len(str(raw.get("abstract") or "")) > len(r["abstract"]):
            r["abstract"] = str(raw["abstract"])
        r["records"].append(dict(batch=batch, db=db, id=str(raw.get("id") or "")))
        ids.append(r["id"])
        index(r)
    hits = meta.pop("hits", len(recs))
    status = meta.pop("status", "complete" if hits == len(recs) else "incomplete")
    if recs:
        p["next_report_num"] = next_report
        p.pop("dedup_confirmed", None)
    if meta.pop("record_only", False):
        return ids
    p["searches"].append(
        dict(
            id=batch,
            db=db,
            stamp=store.now(),
            hits=hits,
            count=len(recs),
            status=status,
            **meta,
        )
    )
    return ids


def stage_search(p, recs, db, **metadata):
    batch = store.uid()
    hits = metadata.pop("hits", None)
    status = metadata.pop("status", "complete" if hits == len(recs) else "incomplete")
    p["searches"].append(
        dict(
            id=batch,
            db=db,
            stamp=store.now(),
            hits=hits,
            count=len(recs),
            status=status,
            **({"import_state": "pending"} if recs else {}),
            **metadata,
        )
    )
    store.save(p, "检索 " + db, staged=(batch, recs) if recs else None)


def import_search(p, ids):
    batches = {b["id"]: b for b in p["searches"]}
    if not ids or any(
        id not in batches or "import_state" not in batches[id] for id in ids
    ):
        raise ValueError("请选择待导入的检索批次")
    count = 0
    for id in dict.fromkeys(ids):
        b = batches[id]
        if b["import_state"] != "pending":
            continue
        rows = store.search_payload(p["id"], id)
        register(p, rows, b["db"], batch_id=id, record_only=True)
        b.update(import_state="imported", imported_at=store.now())
        count += len(rows)
    return count


def report(p, rid):
    for r in p["reports"]:
        if r["id"] == rid:
            return r
    raise ValueError("未找到报告")


def read_citation_export(blob, name, db):
    ext = Path(name).suffix.lower()
    if ext not in parsers_ext.SUPPORTED_IMPORT_EXTS:
        raise ValueError("不支持的题录格式")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / ("records" + ext)
        path.write_bytes(blob)
        recs = parsers_ext.parse_any_citation_file(path, db)
    if not recs:
        raise ValueError("未识别题录，请检查文件类型")
    return recs


def add_paper(p, blob, name, db="manual", rid=""):
    ext = Path(name).suffix.lower()
    if ext == ".pdf" or (rid and ext == ".xml"):
        if ext == ".pdf" and not blob.startswith(b"%PDF-"):
            raise ValueError("无效 PDF")
        if ext == ".xml":
            from defusedxml.ElementTree import fromstring

            if fromstring(blob).tag != "article":
                raise ValueError("仅支持 JATS 全文 XML")
        key = save_file(p, blob, ext)
        for other in p["reports"]:
            if key in other["files"]:
                if rid and other["id"] != rid:
                    raise ValueError(
                        f"该 PDF 已关联报告 {other['id']}，请核对两篇的关系"
                    )
                return [other["id"]]
        if not rid:
            pdf = fulltext_v9.extract_pdf_structured(attachment(p, key), max_pages=2)
            guess = doi(str(pdf["guess_doi"] or ""))
            match = next(
                (r for r in p["reports"] if guess and guess == r.get("doi")), None
            )
            if match:
                rid = match["id"]
            else:
                rid = register(
                    p,
                    [
                        dict(
                            title=pdf["guess_title"] or name,
                            doi=guess,
                            year=pdf["guess_year"],
                        )
                    ],
                    db,
                    filename=name,
                )[0]
        r = report(p, rid)
        r["files"].append(key)
        r["full"] = "pending"
        for k in ("verified", "ai_full", "ai_eligibility", "processed"):
            r.pop(k, None)
        for t in p["tasks"]:
            t["candidates"] = [
                c for c in t["candidates"] if c["row"]["report_id"] != rid
            ]
            t.pop("preview", None)
        return [rid]
    recs = read_citation_export(blob, name, db)
    return register(p, recs, db, filename=name, sha256=hashlib.sha256(blob).hexdigest())


def jats_sections(path):
    """Preserve JATS paragraph and table boundaries for citation verification."""
    from defusedxml.ElementTree import fromstring

    root = fromstring(path.read_bytes())

    def plain(node):
        return " ".join("".join(node.itertext()).split())

    def table(node):
        caption = " ".join(
            plain(n) for n in list(node) if n.tag in {"label", "caption"}
        )
        lines = []
        for row in node.iter("tr"):
            cells = [plain(cell) for cell in row if cell.tag in {"td", "th"}]
            if cells:
                lines.append(" | ".join(cells))
        notes = [plain(n) for n in node.findall("table-wrap-foot")]
        return "\n".join(value for value in [caption, *lines, *notes] if value)

    def blocks(node):
        if node.tag == "table-wrap":
            return [table(node)]
        if node.tag in {"title", "p", "list", "fig"}:
            return [plain(node)]
        if node.tag in {"ref-list", "ack", "permissions", "supplementary-material"}:
            return []
        return [value for child in node for value in blocks(child)]

    source = root.find("./front/article-meta")
    abstract = (
        [plain(node) for node in source.findall("abstract")]
        if source is not None
        else []
    )
    body = root.find("body")
    if body is None:
        return ["\n".join(abstract)]
    spans, packet = [], []
    size = 0
    # Publishers may keep tables outside the body and reference them by ID.
    floating_tables = [
        table(node)
        for group in root.findall("./floats-group")
        for node in group.iter("table-wrap")
    ]
    for block in [*abstract, *blocks(body), *floating_tables]:
        if not block:
            continue
        if packet and (size + len(block) > 9500 or " | " in block):
            spans.append("\n".join(packet))
            packet, size = [], 0
        packet.append(block)
        size += len(block) + 1
        if " | " in block:
            spans.append("\n".join(packet))
            packet, size = [], 0
    if packet:
        spans.append("\n".join(packet))
    return spans


def pages(path):
    if path.suffix == ".xml":
        return jats_sections(path)
    reader = PdfReader(str(path))
    out = []
    for no, page in enumerate(reader.pages, 1):
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        if (
            len(text.strip()) < 25
            and shutil.which("pdftoppm")
            and shutil.which("tesseract")
        ):
            try:
                image = subprocess.run(
                    [
                        "pdftoppm",
                        "-f",
                        str(no),
                        "-l",
                        str(no),
                        "-singlefile",
                        "-scale-to",
                        "2200",
                        "-png",
                        str(path),
                    ],
                    capture_output=True,
                    timeout=30,
                    check=True,
                )
                langs = subprocess.check_output(
                    ["tesseract", "--list-langs"], text=True
                )
                ocr = subprocess.run(
                    [
                        "tesseract",
                        "stdin",
                        "stdout",
                        "-l",
                        "eng+chi_sim" if "chi_sim" in langs else "eng",
                    ],
                    input=image.stdout,
                    capture_output=True,
                    timeout=60,
                    check=True,
                )
                text = ocr.stdout.decode()
            except (OSError, subprocess.SubprocessError):
                pass
        out.append(text)
    return out


def legacy(pid, copy=False, route="A"):
    base = config.ensure_workspace().resolve()
    if not re.fullmatch(r"[\w-]{1,64}", pid):
        raise ValueError("无效旧课题 ID")
    path = base / pid / "v9"
    if not path.resolve().is_relative_to(base) or not (path / "project.json").is_file():
        raise ValueError("缺少 V9 项目")

    def read(name):
        f = path / (name + ".json")
        if f.is_symlink():
            raise ValueError("无效旧项目链接")
        return json.loads(f.read_text()) if f.exists() else {}

    info = read("project")
    ext = read("extraction")
    scr = read("screening")
    reports = read("dedup").get("unique_records", [])
    metric = ext.get("metric", "OR")
    if not copy:
        return dict(
            title=info["title"],
            metric=metric,
            reports=len(reports),
            rows=len(ext.get("studies", [])),
            historical=[
                n
                for n in ("analysis_latest", "nma_latest")
                if (path / (n + ".json")).is_file()
            ],
        )
    if metric not in ROUTES[route]["metrics"]:
        raise ValueError("所选路线与历史指标不匹配")
    p = store.create(
        dict(
            route=route,
            title=info["title"] + " · V9 副本",
            question=info.get("question", ""),
            entry="papers" if reports else "table",
            metric=metric,
            outcome=ext.get("outcome", ""),
        )
    )
    p["protocol"] = {"V9 历史方案": store.encode(info.get("protocol", {}))}
    p["legacy"] = dict(
        project=pid,
        warning="原始文献去重前计数和历史结果保留在 V9。全文资格及效应尺度需复核。",
    )
    p["queries"] = {
        k: v.get("query", "") for k, v in read("queries").get("queries", {}).items()
    }
    ids = register(p, reports, "v9", status="legacy")
    by_key = {}
    for rid, raw in zip(ids, reports):
        rk = raw["record_key"]
        by_key[rk] = rid
        r = report(p, rid)
        choice = scr.get("decisions", {}).get(rk, {})
        r["screen"] = choice.get("decision", "pending")
        r["reason"] = choice.get("reason", "")
        fn = scr.get("fulltext_status", {}).get(rk, {}).get("file")
        if fn:
            src = path / "fulltext" / Path(fn).name
            if (
                src.is_file()
                and src.resolve().is_relative_to(path.resolve())
                and src.suffix.lower() in (".pdf", ".xml")
            ):
                r["files"].append(save_file(p, src.read_bytes(), src.suffix))
    for item in ext.get("studies", []):
        rid = by_key.get(item.get("record_key"), "")
        row = dict(
            study_id=item.get("study_id", ""),
            report_id=rid,
            source="V9 " + pid,
            subgroup=item.get("subgroup", ""),
            year=item.get("year", ""),
        )
        if rid and row["study_id"]:
            report(p, rid)["studies"] = [row["study_id"]]
        d = item.get("data", {})
        if route == "B":
            arms = item.get("arms") or [
                dict(
                    arm=item.get(side + "_arm", ""),
                    **{
                        k: d.get(k + "_" + suffix)
                        for k in ("events", "n", "mean", "sd")
                    },
                )
                for side, suffix in (("treatment", "t"), ("control", "c"))
            ]
            p["tasks"][0]["rows"].extend({**row, **arm} for arm in arms)
        else:
            p["tasks"][0]["rows"].append(
                {
                    **row,
                    **d,
                    **(
                        {"legacy_scale": True}
                        if metric == "HR" and not d.get("scale")
                        else {}
                    ),
                }
            )
    return store.save(p, "复制 V9 项目")
