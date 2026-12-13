"""Analysis units are independent studies, except for arms of the same NMA study."""

from collections import defaultdict
from itertools import combinations
import math
import numpy as np
from scipy.stats import binomtest, norm, chi2
from scipy.special import expit, logit

from ...v7 import advanced, meta
from ...v7.numeric_guard import finite_tree, ratio_exp
from ...v84 import statistics
from ..routes import ROUTES, specification
from . import engine

Z = float(norm.ppf(0.975))
RATIO = {"RR", "OR", "HR", "IRR", "IRR_RAW"}
NUMBERS = set(
    "tp fp fn tn events n mean sd events_t n_t events_c n_c mean_t mean_c sd_t sd_c time_t time_c person_time estimate se lo hi moderator".split()
)
INT = set("tp fp fn tn events n events_t n_t events_c n_c".split())


def normalize(raw, data):
    spec = specification(raw)
    route, m = spec["route"], spec["metric"]
    fields = ROUTES[route]["metrics"][m]
    rows = []
    seen = set()
    cohorts = {}
    notes = []
    independent = spec.get("independent_cohorts", False)
    if not data:
        raise ValueError("请先添加研究数据")
    for idx, item in enumerate(data, 1):
        prefix = f"第 {idx} 行"
        if item.get("legacy_scale"):
            raise ValueError(
                f"{prefix} 历史 HR 尺度待核实，请指定 raw 或 log 并保存数据"
            )
        r = {
            k: str(v).strip()
            for k, v in item.items()
            if k in fields["cols"] and v is not None and str(v).strip()
        }
        for k in ["study_id"] + [
            k
            for k in fields["core"]
            if k not in ("se", "hi", "lo", "scale", "test", "standard")
        ]:
            if not r.get(k):
                raise ValueError(f"{prefix}缺少 {k}，未报告不得填零")
        for k in NUMBERS.intersection(r):
            try:
                n = float(r[k])
            except ValueError:
                raise ValueError(f"{prefix} {k} 应为数值，比例请使用 0–1") from None
            if not math.isfinite(n) or (k in INT and (not n.is_integer() or n < 0)):
                raise ValueError(f"{prefix} {k} 数值无效")
            if k.startswith(("n", "sd", "time_", "person_time", "se")) and n <= 0:
                raise ValueError(f"{prefix} {k} 应大于零")
            r[k] = int(n) if k in INT else n
        sid = r["study_id"].casefold()
        if independent and not r.get("cohort"):
            raise ValueError(f"{prefix} 多队列合并须填写互不重叠的人群 ID")
        uid = (sid, r.get("cohort" if independent else "arm", "").casefold())
        if uid in seen:
            raise ValueError(
                f"{prefix} 重复研究或干预臂，同一研究不同阈值、时间点应拆分任务"
            )
        seen.add(uid)
        if r.get("cohort") and cohorts.setdefault(r["cohort"].casefold(), sid) != sid:
            raise ValueError(f"{prefix} 队列重复，请关联同一研究，避免重复计权")
        if independent and not r.get("source"):
            raise ValueError(f"{prefix} 多队列合并须注明人群独立性的证据来源")
        for suffix in ("", "_t", "_c"):
            n = r.get("n" + suffix)
            if n and r.get("events" + suffix, 0) > n:
                raise ValueError(f"{prefix} 事件人数超过分母")
            if n and n < 2 and "sd" + suffix in r:
                raise ValueError(f"{prefix} 无法用单个观测计算样本标准差")
        if m == "DTA" and (r["tp"] + r["fn"] == 0 or r["fp"] + r["tn"] == 0):
            raise ValueError(f"{prefix} 诊断分母为零")
        if m == "DTA" and (not r.get("test") or not r.get("standard")):
            notes.append("请复核检测方法和参考标准")
        if "estimate" in fields["core"]:
            transform(r, m, prefix)
        if not r.get("source"):
            notes.append("部分数据缺少原文定位，请复核数据来源")
        if route == "E" and not r.get("adjusted"):
            notes.append("部分研究缺少调整信息，须核实混杂因素")
        rows.append(r)
    for k in (
        "timepoint",
        "unit",
        "design",
        "threshold",
        "test",
        "standard",
        "origin",
        "endpoint",
        "severity",
        "level",
        "comparison",
        "model_name",
        "measurement",
    ):
        vals = {r[k].casefold() for r in rows if r.get(k)}
        if spec.get(k):
            vals.add(spec[k].casefold())
        if len(vals) > 1:
            raise ValueError(f"{k} 存在不同定义，请先统一或拆分分析任务")
        if vals and any(not r.get(k) for r in rows) and not spec.get(k):
            notes.append(f"部分研究未注明 {k}")
    if (
        m == "SURV"
        and not spec["timepoint"]
        and not all(r.get("timepoint") for r in rows)
    ):
        raise ValueError("生存率需指定固定时间点")
    if route in ("G", "E") and m in RATIO:
        adj = {r.get("adjusted", "").casefold() for r in rows}
        if len(adj) > 1:
            if adj.intersection({"", "none", "unadjusted", "未调整", "粗效应"}):
                raise ValueError("调整与未调整效应请分开分析")
            notes.append("调整变量不一致，请核对混杂因素与模型选择")
    if route == "B":
        spec["reference"], _ = network(rows, spec)
        notes.append("请核对干预归类、效应修饰因素及可传递性，P-score 不是最优概率")
    if independent:
        notes.append("分析将所登记的人群视为相互独立，逐一剔除按研究同时移除其全部人群")
    if len({r["study_id"] for r in rows}) < 10:
        notes.append("研究数少于 10，未进行常规漏斗图不对称检验与 Meta 回归")
    return spec, rows, list(dict.fromkeys(notes))


def transform(r, m, prefix):
    ratio = m in RATIO
    natural = "log" if ratio else "raw" if m == "PROP_IV" else "logit"
    scale = r.get("scale", "raw").lower()
    if scale not in ("raw", natural):
        raise ValueError(f"{prefix} 尺度须为 raw 或 {natural}")

    def convert(v):
        if m == "PROP_IV":
            return v
        if scale == natural:
            return v
        if (ratio and v <= 0) or (not ratio and not 0 < v < 1):
            raise ValueError(f"{prefix} 原始效应值越界")
        return math.log(v) if ratio else float(logit(v))

    if m == "PROP_IV" and not 0 <= r["estimate"] <= 1:
        raise ValueError(f"{prefix} 原始比例应在 0–1 之间")
    r["yi"] = convert(r["estimate"])
    if "lo" in r or "hi" in r:
        if not ("lo" in r and "hi" in r and r["lo"] < r["estimate"] < r["hi"]):
            raise ValueError(f"{prefix} 95% CI 与估计值不一致")
        a, b = convert(r["lo"]), convert(r["hi"])
        se = (b - a) / (2 * Z)
        if "se" in r and abs(se - r["se"]) > 0.05 * se:
            raise ValueError(f"{prefix} SE 与 95% CI 不一致，请检查尺度")
        if "se" not in r and abs((a + b) / 2 - r["yi"]) > 0.08 * (b - a):
            raise ValueError(f"{prefix} 区间不对称，需提供分析尺度标准误")
        r.setdefault("se", se)
    if "se" not in r:
        raise ValueError(f"{prefix} 需要 {natural} 尺度 SE 或 95% CI")
    r["scale"] = scale
    r["vi"] = r["se"] ** 2


def network(rows, spec):
    groups = defaultdict(list)
    graph = defaultdict(set)
    edges = defaultdict(list)
    canonical = {}
    for r in rows:
        for col in ("arm", "study_id"):
            value = r[col]
            if canonical.setdefault((col, value.casefold()), value) != value:
                raise ValueError("同一干预或研究的大小写不一致，请统一名称")
        groups[r["study_id"]].append(r["arm"])
        if spec["zero"] == "reject" and r.get("events") in (0, r["n"]):
            raise ValueError("网络存在零格，请复核并明确选择连续性校正")
    for sid, arms in groups.items():
        if len(arms) < 2:
            raise ValueError(f"{sid} 缺少干预臂")
        for x, y in combinations(sorted(arms), 2):
            graph[x].add(y)
            graph[y].add(x)
            edges[x, y].append(sid)
    left = set(graph)
    parts = []
    while left:
        queue = [left.pop()]
        part = []
        while queue:
            v = queue.pop()
            part.append(v)
            todo = graph[v] & left
            left -= todo
            queue.extend(todo)
        parts.append(sorted(part))
    if len(parts) != 1:
        raise ValueError(f"网络不连通，请分别分析 {parts}")
    if len(graph) < 3:
        raise ValueError("网络少于三个干预节点，请使用两两比较")
    ref = spec["reference"] or min(graph)
    if ref not in graph:
        raise ValueError("参考干预不在网络中")
    return ref, [dict(a=a, b=b, studies=ids) for (a, b), ids in edges.items()]


def interval(label, y, v, back):
    delta = Z * math.sqrt(v)
    return dict(label=label, estimate=back(y), lo=back(y - delta), hi=back(y + delta))


def prop(label, x, n):
    ci = binomtest(x, n).proportion_ci()
    return dict(label=label, estimate=x / n, lo=ci.low, hi=ci.high)


def summary(effects, spec, back):
    model = spec["model"]
    if model in ("common", "DL"):
        variances = np.array([e["variance"] for e in effects])
        values = np.array([e["estimate"] for e in effects])
        w = 1 / variances
        tau2 = 0
        if model == "DL":
            df = len(effects) - 1
            q = float(w @ (values - np.average(values, weights=w)) ** 2)
            c = w.sum() - (w @ w) / w.sum()
            if c <= 0:
                raise ValueError("DL 异质性估计不可用，请核对标准误")
            tau2 = max(0, (q - df) / c)
            w = 1 / (variances + tau2)
        res = interval(
            "Pooled",
            float(np.average(values, weights=w)),
            1 / w.sum(),
            back,
        )
        result = dict(
            **res,
            weights=list(w / w.sum() * 100),
            method="DL · Wald" if model == "DL" else "Common IV",
        )
        if model == "DL":
            result["tau2"] = tau2
        return result
    result = advanced.fit(effects)
    ci, label = {
        "REML_HK": ("ci95_HK", "REML · HK"),
        "REML_WALD": ("ci95_normal", "REML · Wald"),
        "REML": ("ci95_modified_HK", "REML · modified HK"),
    }[model]
    lo, hi = result[ci]
    return dict(
        estimate=back(result["estimate"]),
        lo=back(lo),
        hi=back(hi),
        method=label,
        tau2=result["tau2_REML"],
        weights=result["weights_percent"],
    )


def generic(s, rows, out, supplementary):
    m = s["metric"]
    effects = []
    groups = defaultdict(list)
    back = (
        ratio_exp
        if m in RATIO
        else (lambda x: float(expit(x)))
        if m in ("SURV", "CINDEX")
        else float
    )
    count = s["route"] != "E" and m == "OR"
    sparse = s["model"] in ("MH", "Peto", "GLMM") or (
        s["model"] == "MH_RR_DL" and s["zero"] == "0.5_all_cells"
    )
    for r in rows:
        study = r["study_id"]
        sid = f"{study} ({r['cohort']})" if s.get("independent_cohorts") else study
        if "yi" in r:
            y, v = r["yi"], r["vi"]
        elif m == "MEAN":
            y, v = r["mean"], r["sd"] ** 2 / r["n"]
        else:
            effect, reason = meta.effect(
                dict(study_id=sid, record_key=sid, data=r),
                m,
                "0.5_all_cells" if sparse else s["zero"],
            )
            if not effect:
                out["warnings"].append(f"{sid} 无法估计单项效应 · {reason}")
                out["omitted"].append(dict(label=sid, reason=reason))
                continue
            y, v = effect["estimate"], effect["variance"]
            if effect["note"] == "CONTINUITY_CORRECTION_0.5":
                out["warnings"].append(f"{sid} 单项展示使用零格 +0.5")
        e = dict(study_id=sid, record_key=sid, estimate=y, variance=v, parent=study)
        effects.append(e)
        if r.get("subgroup"):
            groups[r["subgroup"]].append(e)
        out["points"].append(dict(**interval(sid, y, v, back), yi=y, vi=v))
    studies = list(dict.fromkeys(e["parent"] for e in effects))
    out["k"] = len(studies)
    if s.get("independent_cohorts"):
        out["effect_count"] = len(effects)
    if len(studies) < 2:
        out["warnings"].append("可估计的独立研究不足两项，仅描述")
        return
    if s["model"] == "MH_RR_DL":
        run_r(s, rows, out)
        return
    if count:
        rare = statistics.rare(
            [
                dict(study_id=r["study_id"], record_key=r["study_id"], data=r)
                for r in rows
            ]
        )
        out["rare"] = rare
        if s["model"] in ("Peto", "MH"):
            a = rare[s["model"]]
            if not a:
                raise ValueError("MH OR 无法估计，请检查所有研究事件分布")
            if s["model"] == "Peto" and (
                rare["imbalanced_studies"] or rare["max_arm_event_fraction"] > 0.05
            ):
                raise ValueError("当前事件率或组别不平衡，不自动使用 Peto")
            out.update(
                method=s["model"] + " common OR",
                estimate=a["OR"],
                lo=a["ci95"][0],
                hi=a["ci95"][1],
            )
            out["warnings"].extend(rare["warnings"])
            return
        if s["model"] == "GLMM":
            run_r(s, rows, out)
            return
    out.update(summary(effects, s, back))
    if m == "PROP_IV" and (out["lo"] < 0 or out["hi"] > 1):
        out["warnings"].append("原尺度 Wald 区间超出 0–1，已保留原方法结果供对照")
    for point, weight in zip(out["points"], out.pop("weights")):
        point["weight"] = weight
    w = np.array([1 / e["variance"] for e in effects])
    y = np.array([e["estimate"] for e in effects])
    q = float(w @ ((y - np.average(y, weights=w)) ** 2))
    out.update(Q=q, i2=100 * max(0, 1 - (len(effects) - 1) / q) if q else 0)
    if len(studies) > 2 and supplementary:
        out["loo"] = [
            dict(
                **summary([e for e in effects if e["parent"] != study], s, back),
                study=study,
            )
            for study in studies
        ]
        if s["model"] in ("REML", "REML_HK"):
            pi = advanced.fit(effects)["prediction95_HK_t_k_minus_1"]
            out["prediction_HK"] = list(map(back, pi))
    if len(groups) > 1 and supplementary:
        out["subgroups"] = [
            dict(**summary(es, s, back), group=g, k=len({e["parent"] for e in es}))
            for g, es in groups.items()
            if len(es) > 1
        ]
        out["warnings"].append("亚组分别估计，组间差异需要交互检验")
    if len(studies) >= 10 and supplementary and not s.get("independent_cohorts"):
        if m == "MD":
            try:
                out["egger"] = statistics.egger(effects, m)
            except ValueError as exc:
                out["warnings"].append(str(exc))
        if s["moderator"]:
            values = {r["study_id"]: r.get("moderator") for r in rows}
            if None in values.values():
                raise ValueError("预设协变量缺失")
            out["regression"] = statistics.mixed(
                effects, {e["study_id"]: values[e["study_id"]] for e in effects}
            )


def run_r(s, rows, out):
    keys = ROUTES[s["route"]]["metrics"][s["metric"]]["core"] + ["study_id"]
    fitted = engine.fit(s, [{k: r[k] for k in keys if k in r} for r in rows])
    out["warnings"].extend(fitted.pop("warnings", []))
    out.update(fitted)
    if out.get("used") and out["used"] != out["k"]:
        raise ValueError("R 模型使用研究数不一致，请核查零事件")
    if s["route"] == "B":
        out["edges"] = network(rows, s)[1]
        out["points"] = [
            dict(label=r["row"], **r)
            for r in out["league"]
            if r["col"] == s["reference"] and r["row"] != r["col"]
        ]
        if not out.get("df"):
            out["warnings"].append("网络不一致性不可检验")
        if out["method"].endswith("common effect") and s["model"] != "common":
            raise ValueError(
                "网络无残余自由度，无法估计异质性。请预设共同效应模型或补充研究。"
            )


def fit_primary(s, rows, notes, supplementary=True):
    m = s["metric"]
    k = len({r["study_id"] for r in rows})
    out = dict(
        spec=s, k=k, method="Descriptive only", warnings=notes, points=[], omitted=[]
    )
    if s["route"] == "B":
        if k < 2:
            raise ValueError("网状汇总至少需两项独立研究")
        run_r(s, rows, out)
    elif m == "DTA":
        for r in rows:
            out["points"].append(
                dict(
                    label=r["study_id"],
                    sens=prop("Sensitivity", r["tp"], r["tp"] + r["fn"]),
                    spec=prop("Specificity", r["tn"], r["tn"] + r["fp"]),
                )
            )
        if k >= 4:
            try:
                run_r(s, rows, out)
            except ValueError as exc:
                if "Singular or non-convergent bivariate model" not in str(exc):
                    raise
                notes.append("双变量模型奇异或未收敛，仅展示逐研究配对森林图，未合并")
        else:
            notes.append("平台保守规则：少于四项独立研究，仅显示配对森林图")
    elif m in ("PROP", "RATE", "IRR_RAW"):
        for r in rows:
            sid = r["study_id"]
            if m == "PROP":
                out["points"].append(prop(sid, r["events"], r["n"]))
            elif m == "RATE":
                x, t = r["events"], r["person_time"]
                out["points"].append(
                    dict(
                        label=sid,
                        estimate=x / t,
                        lo=chi2.ppf(0.025, 2 * x) / (2 * t) if x else 0,
                        hi=chi2.ppf(0.975, 2 * x + 2) / (2 * t),
                    )
                )
            else:
                x, y = r["events_t"], r["events_c"]
                if x * y:
                    out["points"].append(
                        interval(
                            sid,
                            math.log((x / r["time_t"]) / (y / r["time_c"])),
                            1 / x + 1 / y,
                            ratio_exp,
                        )
                    )
                else:
                    notes.append(sid + " 单项 IRR 的 Wald 区间不可估计")
        if (
            k < 2
            or (m in ("PROP", "RATE") and not sum(r["events"] for r in rows))
            or (m == "PROP" and all(r["events"] == r["n"] for r in rows))
        ):
            notes.append("研究数或事件变异不足，仅展示研究级区间")
        else:
            run_r(s, rows, out)
    else:
        generic(s, rows, out, supplementary)
    if not out["points"]:
        raise ValueError("没有可估计的单项结果，请检查数据")
    return finite_tree(out)


def estimates(result):
    """Return comparable estimates for the outcome and its sensitivity runs."""
    if result.get("edges"):
        reference = result["spec"]["reference"]
        points = [(p, f"{p['label']} vs {reference}") for p in result["points"]]
    elif result.get("summary"):
        points = [(p, p["label"]) for p in result["summary"]]
    elif "estimate" in result:
        points = [(result, result["spec"]["metric"])]
    else:
        points = []
    return [
        {**{key: p[key] for key in ("estimate", "lo", "hi")}, "component": label}
        for p, label in points
    ]


def analyze(raw, data):
    spec, rows, notes = normalize(raw, data)
    primary = fit_primary(spec, rows, notes)
    if spec.get("sensitivity"):
        primary["scenarios"] = [
            sensitivity(spec, rows, primary, scenario)
            for scenario in spec["sensitivity"]
        ]
    return primary


def sensitivity(spec, rows, primary, scenario):
    by_id = {r["study_id"].casefold(): r["study_id"] for r in rows}
    requested = set(scenario["exclude"])
    unknown = sorted(requested - by_id.keys())
    excluded = [by_id[key] for key in scenario["exclude"] if key in by_id]
    item = {**scenario, "excluded_studies": excluded, "estimates": []}
    if unknown:
        return dict(
            item, status="unavailable", detail="找不到研究 ID " + "、".join(unknown)
        )
    subset = [r for r in rows if r["study_id"].casefold() not in requested]
    item["remaining"] = len(by_id) - len(excluded)
    if item["remaining"] < 2:
        return dict(item, status="unavailable", detail="排除后少于两项独立研究")
    # Keep the primary model and, for NMA, the same treatment reference.
    try:
        sub_spec, sub_rows, notes = normalize(spec, subset)
        result = fit_primary(sub_spec, sub_rows, notes, supplementary=False)
    except ValueError as exc:
        return dict(item, status="unavailable", detail=str(exc)[:700])
    fitted = estimates(result)
    return dict(
        item,
        status="estimated" if fitted else "unavailable",
        detail="" if fitted else "当前情景仅可作研究级描述",
        estimates=fitted,
        k=result["k"],
        method=result["method"],
        warnings=result["warnings"],
        missing_components=[
            p["component"]
            for p in estimates(primary)
            if p["component"] not in {v["component"] for v in fitted}
        ],
    )
