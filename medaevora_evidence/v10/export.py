import io
import hashlib
import html
import importlib.metadata
import platform
import zipfile
from pathlib import Path

from ..localization import catalog
from . import figures, evidence, store


def tab(rows):
    keys = list(dict.fromkeys(k for r in rows for k in r))
    return [keys] + [[r.get(k, "") for k in keys] for r in rows]


REPORT_COLUMNS = {
    "task": ("Analysis", "分析任务"),
    "outcome": ("Outcome", "结局"),
    "route": ("Route", "路线"),
    "metric": ("Effect measure", "效应指标"),
    "population": ("Population", "人群"),
    "comparison": ("Comparison", "比较"),
    "timepoint": ("Time point", "时间点"),
    "unit": ("Unit", "单位"),
    "method": ("Method", "方法"),
    "studies": ("Studies", "研究数"),
    "effect_count": ("Effect estimates", "效应量数"),
    "estimate": ("Estimate", "估计值"),
    "lo": ("95% CI lower", "95% 置信区间下限"),
    "hi": ("95% CI upper", "95% 置信区间上限"),
    "prediction_lo": ("Prediction interval lower", "预测区间下限"),
    "prediction_hi": ("Prediction interval upper", "预测区间上限"),
    "run": ("Run ID", "运行编号"),
    "certainty_framework": ("Certainty framework", "证据确定性框架"),
    "certainty_grade": ("Certainty rating", "证据确定性等级"),
    "certainty_rationale": ("Certainty rationale", "证据确定性依据"),
    "status": ("Status", "状态"),
    "component": ("Outcome or contrast", "结局或对比"),
    "scenario": ("Scenario", "情景"),
    "registration": ("Registered", "登记时间"),
    "reason": ("Rationale", "依据"),
    "excluded": ("Excluded studies", "排除研究"),
    "detail": ("Details", "详情"),
    "warnings": ("Warnings", "提示"),
    "primary_k": ("Primary studies", "主分析研究数"),
    "primary_estimate": ("Primary estimate", "主分析估计值"),
    "primary_lo": ("Primary 95% CI lower", "主分析 95% 置信区间下限"),
    "primary_hi": ("Primary 95% CI upper", "主分析 95% 置信区间上限"),
    "scenario_k": ("Scenario studies", "情景研究数"),
    "scenario_estimate": ("Scenario estimate", "情景估计值"),
    "scenario_lo": ("Scenario 95% CI lower", "情景 95% 置信区间下限"),
    "scenario_hi": ("Scenario 95% CI upper", "情景 95% 置信区间上限"),
}
REPORT_STATUS = {
    "estimated": ("Estimated", "已估计"),
    "descriptive": ("Descriptive only", "仅描述"),
    "pending": ("Pending", "待计算"),
    "unavailable": ("Unavailable", "无法估计"),
}


def report_rows(records, locale):
    index = int(locale == "zh-CN")
    headers, *rows = tab(records)
    labels = catalog(locale)
    if "status" in headers:
        position = headers.index("status")
        for row in rows:
            value = row[position]
            row[position] = REPORT_STATUS.get(value, (value, value))[index]
    if "registration" in headers:
        position = headers.index("registration")
        registration = {
            "before_first_run": "首次计算前登记",
            "after_first_run": "首次计算后登记",
        }
        for row in rows:
            value = registration.get(row[position])
            if value:
                row[position] = labels.get(value, value)
    if "detail" in headers:
        position = headers.index("detail")
        for row in rows:
            row[position] = labels.get(row[position], row[position])
    return [[REPORT_COLUMNS.get(key, (key, key))[index] for key in headers], *rows]


def outcome_table(outcomes, locale="en-US"):
    headers, *rows = report_rows(outcomes, locale)

    def line(values, tag):
        return (
            "<tr>"
            + "".join(
                f"<{tag}>{html.escape('' if v is None else format(v, '.5g') if isinstance(v, float) else str(v))}</{tag}>"
                for v in values
            )
            + "</tr>"
        )

    return (
        "<table><thead>"
        + line(headers, "th")
        + "</thead><tbody>"
        + "".join(line(row, "td") for row in rows)
        + "</tbody></table>"
    )


def package(p, formats, style):
    report = store.review(p)
    if not report["confirmed"] or report["blockers"]:
        raise ValueError("数据未复核或已变化，请重新确认")
    if not formats or not set(formats) <= set(figures.FORMATS):
        raise ValueError("请选择导出格式")
    style = dict(style)
    locale = "zh-CN" if style.get("locale") == "zh-CN" else "en-US"
    review_heading, outcome_heading, sensitivity_heading = (
        ("研究复核", "结局汇总", "敏感性分析")
        if locale == "zh-CN"
        else ("Research review", "Outcome summary", "Sensitivity analyses")
    )
    selected = (style.pop("selectedTask", None), style.pop("selectedKind", None))
    custom = {k: style.pop(k) for k in ("title", "caption") if k in style}
    out = io.BytesIO()
    manifest = {}
    index = []
    tables = {}
    results = []
    outcomes = []
    scenarios = []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:

        def put(name, item):
            b = (
                item
                if isinstance(item, bytes)
                else (item if isinstance(item, str) else store.encode(item)).encode()
            )
            manifest[name] = hashlib.sha256(b).hexdigest()
            z.writestr(name, b)

        put(
            "01_Protocol/Protocol.json",
            dict(
                title=p["title"],
                question=p["question"],
                route=p["route"],
                fields=p["protocol"],
                entry=p["entry"],
            ),
        )
        put("01_Protocol/SAP.json", [t["spec"] for t in p["tasks"]])
        put("02_Search/History.json", dict(queries=p["queries"], runs=p["searches"]))
        refs = [
            {
                k: r.get(k)
                for k in (
                    "id",
                    "title",
                    "year",
                    "doi",
                    "pmid",
                    "records",
                    "studies",
                    "screen",
                    "full",
                    "reason",
                    "verified",
                )
            }
            for r in p["reports"]
        ]
        put("03_Screening/Decisions.json", refs)
        put("03_Screening/Counts.json", store.counts(p))
        put("05_Quality/Review.json", report)
        for i, t in enumerate(p["tasks"], 1):
            key = f"{i:02d}_{t['spec']['route']}_{t['spec']['metric']}"
            run = store.run(report["runs"][t["id"]])
            r = run["result"]
            findings = store.outcome_findings(t, run)
            outcomes.extend(dict(task=key, **row) for row in findings)
            baseline = {row["component"]: row for row in findings}
            for scenario in r.get("scenarios", []):
                fitted = {row["component"]: row for row in scenario["estimates"]}
                for component in dict.fromkeys([*baseline, *fitted]):
                    main = baseline.get(component, {})
                    alt = fitted.get(component, {})
                    scenarios.append(
                        dict(
                            task=key,
                            run=run["id"],
                            outcome=findings[0]["outcome"],
                            scenario=scenario["name"],
                            registration=scenario.get("registered"),
                            reason=scenario["reason"],
                            excluded="\n".join(scenario["excluded_studies"]),
                            component=component,
                            method=scenario.get("method"),
                            status="estimated" if alt else "unavailable",
                            detail=""
                            if alt
                            else scenario["detail"] or "该情景无法估计此比较",
                            warnings=scenario.get("warnings", []),
                            primary_k=main.get("studies"),
                            primary_estimate=main.get("estimate"),
                            primary_lo=main.get("lo"),
                            primary_hi=main.get("hi"),
                            scenario_k=scenario.get("k"),
                            scenario_estimate=alt.get("estimate"),
                            scenario_lo=alt.get("lo"),
                            scenario_hi=alt.get("hi"),
                        )
                    )
            tables[key] = tab(t["rows"])
            put(
                f"05_Quality/{key}.json",
                dict(
                    tool=t["spec"]["tool"],
                    appraisal=t["appraisal"],
                    certainty=t["certainty"],
                ),
            )
            put(f"06_Results/{key}.json", r)
            put(
                f"09_Reproducibility/{key}.json",
                dict(
                    rows=t["rows"],
                    spec=t["spec"],
                    fingerprint=run["fingerprint"],
                    run=run["id"],
                ),
            )
            results.append(
                dict(
                    task=key,
                    outcome=t["spec"]["outcome"],
                    timepoint=t["spec"]["timepoint"],
                    method=r["method"],
                    k=r["k"],
                    estimate=r.get("estimate"),
                    lower=r.get("lo"),
                    upper=r.get("hi"),
                    notes=r["warnings"],
                )
            )
            r = figures.supplemental(p, t, r)
            for kind in figures.catalog(r):
                if kind == "flow" and i > 1:
                    continue
                options = {**style, **custom} if selected == (t["id"], kind) else style
                for fmt in sorted(set(formats)):
                    name = f"07_Figures/{fmt}/{key}_{kind}.{fmt}"
                    put(name, figures.render(r, kind, fmt, **options))
                    index.append(
                        dict(file=name, run=run["id"], figure=kind, style=options)
                    )
        put("04_Data/Study_Data.xlsx", evidence.workbook(tables))
        put(
            "08_Tables/Summary.xlsx",
            evidence.workbook(
                {
                    "Summary": tab(results),
                    "Outcomes": tab(outcomes),
                    (
                        "结局汇总" if locale == "zh-CN" else "Outcome summary"
                    ): report_rows(outcomes, locale),
                    **(
                        {
                            "Sensitivity": tab(scenarios),
                            (
                                "敏感性分析"
                                if locale == "zh-CN"
                                else "Sensitivity summary"
                            ): report_rows(scenarios, locale),
                        }
                        if scenarios
                        else {}
                    ),
                    "Reports": tab(refs) if refs else [["No search information"]],
                }
            ),
        )
        put(
            "09_Reproducibility/Versions.json",
            dict(
                python=platform.python_version(),
                packages={
                    k: importlib.metadata.version(k)
                    for k in ("numpy", "scipy", "matplotlib", "openpyxl")
                },
            ),
        )
        for sub in (
            "statistics/analysis.py",
            "statistics/engine.py",
            "statistics/fit.R",
            "statistics/setup.R",
            "statistics/renv.lock",
            "routes.py",
            "figures.py",
        ):
            put(
                "09_Reproducibility/source/" + sub,
                (Path(__file__).parent / sub).read_bytes(),
            )
        put(
            "09_Reproducibility/README.txt",
            "Use the matching Studio installation on PYTHONPATH. Run replay.py here. The included renv.lock is a reference environment. For actual R versions see each R result.",
        )
        put(
            "09_Reproducibility/replay.py",
            """# Run from this folder with the matching MedAevora Evidence on PYTHONPATH
from medaevora_evidence.v10.statistics.analysis import analyze
from pathlib import Path

from ..localization import catalog
import json
for path in sorted(Path(".").glob("[0-9]*.json")):
    data=json.loads(path.read_text(encoding="utf-8"))
    print(path.name,json.dumps(analyze(data["spec"],data["rows"]),ensure_ascii=False))
""",
        )
        put(
            "10_Manuscript/Index.json",
            dict(
                status="framework_only",
                sections=[
                    "Title",
                    "Abstract",
                    "Introduction",
                    "Methods",
                    "Results",
                    "Discussion",
                    "Supplement",
                ],
                figures=index,
                results=results,
                references=[r["id"] for r in refs],
            ),
        )
        put(
            "Summary.html",
            f'<!doctype html><html lang="{locale}"><meta charset="utf-8"><title>MedAevora Evidence</title><h1>'
            + html.escape(p["title"])
            + f"</h1><p>{review_heading} · "
            + html.escape(report["confirmed"]["name"])
            + f"</p><h2>{outcome_heading}</h2>"
            + outcome_table(outcomes, locale)
            + (
                f"<h2>{sensitivity_heading}</h2>" + outcome_table(scenarios, locale)
                if scenarios
                else ""
            )
            + "".join(
                '<p><a href="' + f["file"] + '">' + f["file"] + "</a></p>"
                for f in index
            ),
        )
        put("SHA256.json", manifest)
    return out.getvalue()
