"""Advanced Pairwise Meta-Analysis (Subgroup, Meta-Reg, Sensitivity, Trim-and-Fill, RoB2) & Frequentist Graph-Theoretical NMA."""
from __future__ import annotations

import math
from collections import defaultdict, deque
from typing import Any

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.stats import chi2, kendalltau, norm, t as student_t

from ..v7 import advanced as v7_adv
from ..v7 import meta as v7_meta
from ..v7.numeric_guard import finite_tree, ratio_exp
from ..v84 import statistics as v84_stats


def convert_median_iqr_to_mean_sd(
    n: int,
    median: float,
    q1: float | None = None,
    q3: float | None = None,
    min_val: float | None = None,
    max_val: float | None = None,
) -> dict[str, Any]:
    """Wan et al. (2014, BMC Med Res Methodol) validated conversion from Median/IQR/Range to Mean & SD."""
    if n < 2:
        raise ValueError("样本量 n 至少为 2")
    med = float(median)
    if min_val is not None and max_val is not None and q1 is not None and q3 is not None:
        # Scenario C3: (min, q1, median, q3, max)
        a, q_1, q_3, b = float(min_val), float(q1), float(q3), float(max_val)
        mean = (a + 2 * q_1 + 2 * med + 2 * q_3 + b) / 8.0 if n < 25 else (a + 2 * q_1 + 2 * med + 2 * q_3 + b) / 8.0
        # Exact Wan et al. 2014 Eq. (10) & (13) using 2*Phi^{-1}((n-0.375)/(n+0.25)) and 2*Phi^{-1}((0.75n-0.125)/(n+0.25))
        xi1 = 2.0 * float(norm.ppf((n - 0.375) / (n + 0.25)))
        xi2 = 2.0 * float(norm.ppf((0.75 * n - 0.125) / (n + 0.25)))
        sd = 0.5 * ((b - a) / xi1 + (q_3 - q_1) / xi2)
        method = "Wan 2014 C3 (Min + Q1 + Median + Q3 + Max)"
    elif q1 is not None and q3 is not None:
        # Scenario C2: (q1, median, q3)
        q_1, q_3 = float(q1), float(q3)
        if q_3 < q_1:
            raise ValueError("Q3 不能小于 Q1")
        mean = (q_1 + med + q_3) / 3.0
        xi2 = 2.0 * float(norm.ppf((0.75 * n - 0.125) / (n + 0.25)))
        sd = (q_3 - q_1) / xi2
        method = "Wan 2014 C2 (Q1 + Median + Q3)"
    elif min_val is not None and max_val is not None:
        # Scenario C1: (min, median, max)
        a, b = float(min_val), float(max_val)
        if b < a:
            raise ValueError("最大值不能小于最小值")
        mean = (a + 2 * med + b) / 4.0
        xi1 = 2.0 * float(norm.ppf((n - 0.375) / (n + 0.25)))
        sd = (b - a) / xi1
        method = "Wan 2014 C1 (Min + Median + Max)"
    else:
        raise ValueError("请至少提供 (Q1 与 Q3) 或 (最小值与最大值) 之一")
    return {"n": n, "mean": round(float(mean), 4), "sd": round(max(1e-9, float(sd)), 4), "method": method}


def _req_int(raw_d: dict[str, Any], key: str, idx: int, sid: str) -> int:
    val = raw_d.get(key)
    if val is None or (isinstance(val, str) and not val.strip()):
        raise ValueError(f"第 {idx} 行研究（{sid}）缺少「{key}」数值，请在第 8 步数据表补全或删除该行。")
    try:
        num = float(val)
    except (TypeError, ValueError):
        raise ValueError(f"第 {idx} 行研究（{sid}）「{key}」不是有效数字：{val}") from None
    if not math.isfinite(num):
        raise ValueError(f"第 {idx} 行研究（{sid}）「{key}」数值无效。")
    if not num.is_integer():
        raise ValueError(f"{sid} 的 {key} 必须是整数")
    return int(num)


def _req_float(raw_d: dict[str, Any], key: str, idx: int, sid: str) -> float:
    val = raw_d.get(key)
    if val is None or (isinstance(val, str) and not val.strip()):
        raise ValueError(f"第 {idx} 行研究（{sid}）缺少「{key}」数值，请在第 8 步数据表补全或删除该行。")
    try:
        num = float(val)
    except (TypeError, ValueError):
        raise ValueError(f"第 {idx} 行研究（{sid}）「{key}」不是有效数字：{val}") from None
    if not math.isfinite(num):
        raise ValueError(f"第 {idx} 行研究（{sid}）「{key}」数值无效。")
    return float(num)


def _coerce_study_row(idx: int, st: dict[str, Any], metric: str) -> dict[str, Any]:
    rk = (st.get("record_key") or f"manual:{idx}").strip()
    sid = (st.get("study_id") or f"Study {idx}").strip()
    raw_d = st.get("data") or st
    clean_d: dict[str, Any] = {}
    if metric in ("RR", "OR", "RD"):
        for k in ("events_t", "n_t", "events_c", "n_c"):
            clean_d[k] = _req_int(raw_d, k, idx, sid)
        if clean_d["n_t"] <= 0 or clean_d["n_c"] <= 0:
            raise ValueError(f"第 {idx} 行研究（{sid}）样本量 n_t / n_c 必须大于 0。")
        if not (0 <= clean_d["events_t"] <= clean_d["n_t"]) or not (0 <= clean_d["events_c"] <= clean_d["n_c"]):
            raise ValueError(f"第 {idx} 行研究（{sid}）事件数不能小于 0 或大于对应组总例数 n。")
    elif metric in ("MD", "SMD_HEDGES"):
        has_raw = all(raw_d.get(k) not in (None, "") for k in ("n_t", "n_c", "mean_t", "sd_t", "mean_c", "sd_c"))
        if metric == "MD" and not has_raw and raw_d.get("estimate") not in (None, "") and raw_d.get("se") not in (None, ""):
            clean_d["estimate"] = _req_float(raw_d, "estimate", idx, sid)
            clean_d["se"] = _req_float(raw_d, "se", idx, sid)
            if clean_d["se"] <= 0:
                raise ValueError(f"第 {idx} 行研究（{sid}）标准误 se 必须大于 0。")
            for opt_i in ("n_t", "n_c"):
                if raw_d.get(opt_i) not in (None, ""):
                    clean_d[opt_i] = _req_int(raw_d, opt_i, idx, sid)
            for opt_f in ("mean_t", "mean_c"):
                if raw_d.get(opt_f) not in (None, ""):
                    clean_d[opt_f] = _req_float(raw_d, opt_f, idx, sid)
        else:
            for k in ("n_t", "n_c"):
                clean_d[k] = _req_int(raw_d, k, idx, sid)
            for k in ("mean_t", "sd_t", "mean_c", "sd_c"):
                clean_d[k] = _req_float(raw_d, k, idx, sid)
            if clean_d["n_t"] < 2 or clean_d["n_c"] < 2:
                raise ValueError(f"第 {idx} 行研究（{sid}）连续变量每组样本量至少需 ≥ 2。")
            if clean_d["sd_t"] <= 0 or clean_d["sd_c"] <= 0:
                raise ValueError(f"第 {idx} 行研究（{sid}）标准差 sd_t / sd_c 必须大于 0。")
    else:
        clean_d["estimate"] = _req_float(raw_d, "estimate", idx, sid)
        clean_d["se"] = _req_float(raw_d, "se", idx, sid)
        if clean_d["se"] <= 0:
            raise ValueError(f"第 {idx} 行研究（{sid}）标准误 se 必须大于 0。")
        if metric == "HR":
            scale = raw_d.get("scale", "raw")
            if scale not in ("log", "raw"):
                raise ValueError("HR 尺度须为 raw 或 log，SE 必须为 ln(HR) 的标准误")
            if scale == "raw":
                if clean_d["estimate"] <= 0:
                    raise ValueError(f"{sid} 的 HR 必须大于 0")
                clean_d["estimate"] = math.log(clean_d["estimate"])
            clean_d["scale"] = "log"
    yr_raw = st.get("year")
    yr_val: int | None = None
    if yr_raw not in (None, ""):
        try:
            yr_val = int(str(yr_raw).strip()[:4])
        except Exception:
            yr_val = None
    cov_raw = st.get("covariate_value")
    cov_val: float | None = None
    if cov_raw not in (None, ""):
        try:
            cov_val = float(cov_raw)
        except Exception:
            cov_val = None
    return {
        "study_id": sid,
        "record_key": rk,
        "data": clean_d,
        "year": yr_val,
        "subgroup": str(st.get("subgroup") or "").strip(),
        "treatment_arm": str(st.get("treatment_arm") or "").strip(),
        "control_arm": str(st.get("control_arm") or "").strip(),
        "covariate_name": str(st.get("covariate_name") or "").strip(),
        "covariate_value": cov_val,
        "rob2": st.get("rob2") if isinstance(st.get("rob2"), dict) else {},
    }


def _display_transform(val: float, ratio: bool) -> float:
    return ratio_exp(val) if ratio else float(val)


def _trim_and_fill(y: np.ndarray, v: np.ndarray, ratio: bool) -> dict[str, Any]:
    """Duval & Tweedie (2000) nonparametric L0 Trim-and-Fill publication bias adjustment."""
    k = len(y)
    if k < 3:
        return {"k_imputed": 0, "side": "none", "adjusted_estimate": None, "adjusted_ci95": None, "imputed_points": []}

    def _fe_mu(yy: np.ndarray, vv: np.ndarray) -> float:
        w = 1.0 / vv
        return float(np.dot(w, yy) / np.sum(w))

    def _run_side(sign: int) -> tuple[int, np.ndarray, np.ndarray]:
        # sign = +1 checks right-side missing (excess negative studies); sign = -1 checks left-side missing
        yy = y * sign
        vv = v.copy()
        k0 = 0
        for _ in range(15):
            n_trim = k - k0
            if n_trim < 2:
                break
            idx_trim = np.argsort(yy)[:n_trim] if k0 > 0 else np.arange(k)
            theta = _fe_mu(yy[idx_trim], vv[idx_trim])
            diff = yy - theta
            ranks = np.argsort(np.argsort(np.abs(diff))) + 1
            t_pos = float(np.sum(ranks[diff > 0]))
            est_k0 = int(max(0, round((4.0 * t_pos - k * (k + 1)) / max(1, 2 * k - 1))))
            est_k0 = min(est_k0, k // 2)
            if est_k0 == k0:
                break
            k0 = est_k0
        if k0 == 0:
            return 0, np.array([]), np.array([])
        theta_f = _fe_mu(yy, vv)
        # Mirror k0 largest negative-side deviations around theta_f
        order_most_neg = np.argsort(yy - theta_f)[:k0]
        imp_y = (2.0 * theta_f - yy[order_most_neg]) * sign
        imp_v = vv[order_most_neg]
        return k0, imp_y, imp_v

    k_left, iy_l, iv_l = _run_side(-1)
    k_right, iy_r, iv_r = _run_side(+1)
    if k_right >= k_left and k_right > 0:
        side, k0, imp_y, imp_v = "right", k_right, iy_r, iv_r
    elif k_left > 0:
        side, k0, imp_y, imp_v = "left", k_left, iy_l, iv_l
    else:
        return {"k_imputed": 0, "side": "none", "adjusted_estimate": None, "adjusted_ci95": None, "imputed_points": []}

    all_rows = [{"study_id": f"obs_{i}", "estimate": float(yy), "variance": float(vv)} for i, (yy, vv) in enumerate(zip(y, v))]
    for j, (yy, vv) in enumerate(zip(imp_y, imp_v), 1):
        all_rows.append({"study_id": f"trimfill_{j}", "estimate": float(yy), "variance": float(vv)})
    adj = v7_adv.fit(all_rows, ratio=ratio)
    return {
        "k_imputed": int(k0),
        "side": side,
        "adjusted_estimate": adj["estimate"],
        "adjusted_ci95": adj["ci95_HK"],
        "imputed_points": [{"effect": float(yy), "se": float(math.sqrt(vv))} for yy, vv in zip(imp_y, imp_v)],
    }


def _generalized_bias_tests(studies: list[dict[str, Any]], ratio: bool) -> dict[str, Any]:
    y = np.asarray([s["estimate"] for s in studies], dtype=float)
    v = np.asarray([s["variance"] for s in studies], dtype=float)
    se = np.sqrt(v)
    k = len(y)
    # Egger weighted linear regression of standardized effect (y/se) on precision (1/se)
    egger = None
    if k >= 10 and np.ptp(1.0 / se) > 1e-10 * max(abs(1.0 / se)):
        x = 1.0 / se
        b = y / se
        A = np.column_stack([np.ones(k), x])
        if np.linalg.cond(A) < 1e10:
            coef = np.linalg.lstsq(A, b, rcond=None)[0]
            rss = float(np.sum((b - A @ coef) ** 2))
            df = k - 2
            s_err = float(math.sqrt(max(1e-18, np.linalg.inv(A.T @ A)[0, 0] * rss / df)))
            crit = float(student_t.ppf(0.975, df))
            intercept = float(coef[0])
            egger = {
                "k": k,
                "intercept": intercept,
                "se": s_err,
                "ci95": [intercept - crit * s_err, intercept + crit * s_err],
                "p": float(2.0 * student_t.sf(abs(intercept / s_err), df)),
                "low_power_warning": k < 10,
            }
    # Begg & Mazumdar rank correlation
    begg = None
    if k >= 10:
        w = 1.0 / v
        sw = float(np.sum(w))
        mu_fe = float(np.dot(w, y) / sw)
        v_star = np.maximum(1e-15, v - 1.0 / sw)
        t_std = (y - mu_fe) / np.sqrt(v_star)
        tau_b, p_b = kendalltau(t_std, v)
        if math.isfinite(tau_b) and math.isfinite(p_b):
            begg = {"k": k, "tau_b": float(tau_b), "p": float(p_b), "low_power_warning": k < 10}
    tf = _trim_and_fill(y, v, ratio=ratio) if k >= 10 else {}
    return {"egger": egger, "begg": begg, "trim_and_fill": tf}


def _reml_meta_regression(studies_with_cov: list[tuple[dict[str, Any], float]], ratio: bool, mod_name: str) -> dict[str, Any] | None:
    k = len(studies_with_cov)
    if k < 3:
        return None
    x = np.asarray([c for _, c in studies_with_cov], dtype=float)
    y = np.asarray([s["estimate"] for s, _ in studies_with_cov], dtype=float)
    v = np.asarray([s["variance"] for s, _ in studies_with_cov], dtype=float)
    xs = float(x.std())
    if not math.isfinite(xs) or xs <= 0:
        return None
    xc = float(x.mean())
    X = np.column_stack((np.ones(k), (x - xc) / xs))
    origin = float(y.mean())
    scale = float(max(y.std(), np.sqrt(v.max())))
    if not math.isfinite(scale) or scale <= 0:
        return None
    z = (y - origin) / scale
    u = v / (scale * scale)

    def profile(a: float, full: bool = False):
        w = 1.0 / (u + a)
        A = X * np.sqrt(w[:, None])
        b = z * np.sqrt(w)
        if np.linalg.cond(A) > 1e10:
            raise ValueError("Meta回归设计矩阵病态")
        q, r = np.linalg.qr(A, mode="reduced")
        beta = np.linalg.solve(r, q.T @ b)
        rss = float(np.sum((b - A @ beta) ** 2))
        obj = 0.5 * (np.log(u + a).sum() + 2.0 * np.log(np.abs(np.diag(r))).sum() + rss)
        if full:
            ri = np.linalg.inv(r)
            return beta, ri @ ri.T, rss
        return float(obj)

    grid = np.r_[0.0, np.geomspace(max(float(u.min()) * 1e-4, 1e-14), 100.0, 200)]
    vals = np.array([profile(a) for a in grid])
    cands = [(float(vals[0]), 0.0)]
    for i in range(1, len(grid) - 1):
        if vals[i] <= vals[i - 1] and vals[i] <= vals[i + 1]:
            opt = minimize_scalar(profile, bounds=(float(grid[i - 1]), float(grid[i + 1])), method="bounded", options={"xatol": 1e-12})
            if opt.success:
                cands.append((float(opt.fun), float(opt.x)))
    _, a_best = min(cands, key=lambda q: q[0])
    beta, cov, rss = profile(a_best, full=True)
    T = np.diag([scale, scale / xs])
    coef = T @ beta + np.array([origin, 0.0])
    cov_orig = T @ cov @ T.T
    # Shift intercept back to x=0 cleanly
    J_shift = np.array([[1.0, -xc], [0.0, 1.0]])
    coef_0 = J_shift @ np.array([coef[0], coef[1]])
    cov_0 = J_shift @ cov_orig @ J_shift.T

    df = k - 2
    hk = rss / max(1, df)
    crit = float(student_t.ppf(0.975, df))
    tau2_mixed = float(a_best * scale * scale)
    null_reml = v7_adv.fit([{"study_id": s["study_id"], "estimate": s["estimate"], "variance": s["variance"]} for s, _ in studies_with_cov], ratio=ratio)
    tau2_null = float(null_reml["tau2_REML"])
    r2_pct = max(0.0, (1.0 - tau2_mixed / tau2_null) * 100.0) if tau2_null > 1e-12 else 0.0

    se_slope = float(math.sqrt(max(1e-18, cov_0[1, 1])) * math.sqrt(max(1e-12, hk)))
    slope = float(coef_0[1])
    p_slope = float(2.0 * student_t.sf(abs(slope / se_slope), df))

    xs_grid = np.linspace(float(x.min()), float(x.max()), 40)
    curve = []
    for xv in xs_grid:
        vec = np.array([1.0, xv])
        yhat = float(vec @ coef_0)
        se_y = float(math.sqrt(max(1e-18, (vec @ cov_0 @ vec) * max(1e-12, hk))))
        curve.append({"x": float(xv), "fit": yhat, "lower": yhat - crit * se_y, "upper": yhat + crit * se_y})

    return {
        "k": k,
        "moderator": mod_name,
        "intercept": float(coef_0[0]),
        "slope": slope,
        "se_slope_HK": se_slope,
        "ci95_slope_HK": [slope - crit * se_slope, slope + crit * se_slope],
        "p_HK": p_slope,
        "tau2_REML": tau2_mixed,
        "R2_percent": round(r2_pct, 2),
        "points": [
            {"study_id": s["study_id"], "x": float(xv), "y": float(s["estimate"]), "se": float(math.sqrt(s["variance"])), "weight": float(1.0 / (s["variance"] + tau2_mixed))}
            for s, xv in studies_with_cov
        ],
        "curve": curve,
        "low_power_warning": k < 10,
    }


def compute_rob2_summary(studies: list[dict[str, Any]]) -> dict[str, Any]:
    domains = ["D1_randomization", "D2_deviations", "D3_missing", "D4_measurement", "D5_selection", "overall"]
    labels = {
        "D1_randomization": "D1: Randomization",
        "D2_deviations": "D2: Deviations",
        "D3_missing": "D3: Missing Data",
        "D4_measurement": "D4: Measurement",
        "D5_selection": "D5: Selection",
        "overall": "Overall Bias",
    }
    rows = []
    domain_counts = {d: {"Low": 0, "Some concerns": 0, "High": 0, "Unclear": 0} for d in domains}
    for st in studies:
        r2 = st.get("rob2") or {}
        if not r2:
            continue
        item = {"study_id": st.get("study_id") or "Study"}
        for d in domains:
            v = str(r2.get(d) or "Unclear").strip()
            norm_v = "Low" if v.lower().startswith("low") else ("High" if v.lower().startswith("high") else ("Some concerns" if "some" in v.lower() or "concern" in v.lower() else "Unclear"))
            item[d] = norm_v
            domain_counts[d][norm_v] += 1
        rows.append(item)
    return {"domains": domains, "domain_labels": labels, "rows": rows, "counts": domain_counts}


def run_pairwise_advanced(
    studies: list[dict[str, Any]],
    metric: str = "OR",
    zero_policy: str = "0.5_all_cells",
    outcome: str = "",
    moderator_mode: str = "auto",
) -> dict[str, Any]:
    """Full publication-grade pairwise meta-analysis suite."""
    coerced = [_coerce_study_row(idx, st, metric) for idx, st in enumerate(studies, 1)]
    if len(coerced) < 2:
        raise ValueError("至少需要 2 项有效提取的研究才能执行 Meta 分析。")

    base = v7_meta.calculate([{"study_id": c["study_id"], "record_key": c["record_key"], "data": c["data"]} for c in coerced], metric, zero_policy)
    reml_cmp = v7_adv.compare(base)
    ratio = metric not in ("MD", "SMD", "RD", "SMD_HEDGES")
    by_key = {c["record_key"]: c for c in coerced}

    # Build display study rows with raw counts / sample sizes
    study_rows = []
    for st_est, wt in zip(base["studies"], reml_cmp["weights_percent"]):
        src = by_key[st_est["record_key"]]
        se = math.sqrt(st_est["variance"])
        est_lin = st_est["estimate"]
        lo_lin, hi_lin = est_lin - 1.95996398454 * se, est_lin + 1.95996398454 * se
        study_rows.append({
            "study_id": src["study_id"],
            "record_key": src["record_key"],
            "year": src["year"],
            "subgroup": src["subgroup"],
            "treatment_arm": src["treatment_arm"],
            "control_arm": src["control_arm"],
            "covariate_name": src["covariate_name"],
            "covariate_value": src["covariate_value"],
            "data": src["data"],
            "log_estimate": est_lin,
            "se": se,
            "variance": st_est["variance"],
            "estimate": _display_transform(est_lin, ratio),
            "lower": _display_transform(lo_lin, ratio),
            "upper": _display_transform(hi_lin, ratio),
            "weight": float(wt),
        })

    # Subgroup analysis
    subgroups = None
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for idx_s, s_raw in enumerate(base["studies"]):
        grp = by_key[s_raw["record_key"]]["subgroup"] or "未分组"
        grouped[grp].append({**s_raw, "_display": study_rows[idx_s]})
    real_groups = [g for g in grouped if g != "未分组"]
    if len(real_groups) >= 2:
        grp_results = []
        q_within = 0.0
        df_within = 0
        for gname, items in grouped.items():
            if len(items) >= 2:
                gb = v7_meta.calculate([{"study_id": by_key[x["record_key"]]["study_id"], "record_key": x["record_key"], "data": by_key[x["record_key"]]["data"]} for x in items], metric, zero_policy)
                gr = v7_adv.fit(gb["studies"], ratio=ratio)
                q_within += float(gb["Q"])
                df_within += int(gb["df"])
                grp_results.append({
                    "subgroup": gname,
                    "k": len(items),
                    "estimate": gr["estimate"],
                    "ci95": gr["ci95_HK"],
                    "I2_percent": gb["I2_percent"],
                    "tau2_REML": gr["tau2_REML"],
                    "studies": [x["_display"] for x in items],
                })
            else:
                one = items[0]["_display"]
                grp_results.append({
                    "subgroup": gname,
                    "k": 1,
                    "estimate": one["estimate"],
                    "ci95": [one["lower"], one["upper"]],
                    "I2_percent": 0.0,
                    "tau2_REML": 0.0,
                    "studies": [one],
                })
        q_between = max(0.0, float(base["Q"]) - q_within)
        df_between = max(1, len(grp_results) - 1)
        subgroups = {
            "groups": grp_results,
            "Q_within": q_within,
            "Q_between": q_between,
            "df_between": df_between,
            "p_interaction": float(chi2.sf(q_between, df_between)),
        }

    # Meta-regression (continuous covariate if >=3 have it, else year)
    cov_pairs = [(s_est, by_key[s_est["record_key"]]["covariate_value"]) for s_est in base["studies"] if by_key[s_est["record_key"]]["covariate_value"] is not None]
    cov_label = next((by_key[s_est["record_key"]]["covariate_name"] for s_est in base["studies"] if by_key[s_est["record_key"]]["covariate_name"]), "Covariate")
    if moderator_mode == "year" or len(cov_pairs) < 3:
        yr_pairs = [(s_est, float(by_key[s_est["record_key"]]["year"])) for s_est in base["studies"] if by_key[s_est["record_key"]]["year"] is not None]
        metareg = _reml_meta_regression(yr_pairs, ratio=ratio, mod_name="Publication Year") if len(yr_pairs) >= 3 else None
    else:
        metareg = _reml_meta_regression([(s, float(c)) for s, c in cov_pairs], ratio=ratio, mod_name=cov_label)

    if len(cov_pairs if moderator_mode != "year" else yr_pairs) < 10 or moderator_mode == "auto":
        metareg = None

    # Cumulative meta-analysis ordered by year (or input order when years unavailable)
    cum_list = []
    ordered_for_cum = sorted(range(len(base["studies"])), key=lambda i: (by_key[base["studies"][i]["record_key"]]["year"] or 9999, base["studies"][i]["study_id"]))
    for m_idx in range(1, len(ordered_for_cum) + 1):
        sub_idxs = ordered_for_cum[:m_idx]
        sub_base_rows = [base["studies"][i] for i in sub_idxs]
        last_disp = study_rows[ordered_for_cum[m_idx - 1]]
        if m_idx == 1:
            cum_list.append({"step": 1, "added_study": last_disp["study_id"], "year": last_disp["year"], "estimate": last_disp["estimate"], "ci95": [last_disp["lower"], last_disp["upper"]], "I2_percent": 0.0})
        else:
            cr = v7_adv.fit(sub_base_rows, ratio=ratio)
            # Quick Q/I2 on sub_base_rows
            yy = np.array([r["estimate"] for r in sub_base_rows])
            ww = np.array([1.0 / r["variance"] for r in sub_base_rows])
            mu_c = float(np.dot(ww, yy) / ww.sum())
            q_c = float(np.dot(ww, (yy - mu_c) ** 2))
            i2_c = max(0.0, (q_c - (m_idx - 1)) / q_c) * 100.0 if q_c > 0 else 0.0
            cum_list.append({"step": m_idx, "added_study": last_disp["study_id"], "year": last_disp["year"], "estimate": cr["estimate"], "ci95": cr["ci95_HK"], "I2_percent": i2_c})

    # Rare events MH/Peto sensitivity when OR
    rare_sens = None
    if metric == "OR":
        try:
            rare_sens = v84_stats.rare([{"study_id": c["study_id"], "record_key": c["record_key"], "data": c["data"]} for c in coerced])
        except Exception:
            rare_sens = None

    bias_tests = _generalized_bias_tests(base["studies"], ratio=ratio)
    if metric != "MD":
        bias_tests["egger"] = None
    rob2_sum = compute_rob2_summary(coerced)

    return finite_tree({
        "metric": metric,
        "ratio": ratio,
        "outcome": outcome or "Primary Outcome",
        "k": base["k"],
        "common_effect": base["common_effect"],
        "random_effect_DL": base["random_effect_DL_normal_CI"],
        "random_effect_REML": {
            "estimate": reml_cmp["estimate"],
            "ci95_HK": reml_cmp["ci95_HK"],
            "ci95_modified_HK": reml_cmp["ci95_modified_HK"],
            "prediction95": reml_cmp["prediction95_HK_t_k_minus_1"],
            "tau2_REML": reml_cmp["tau2_REML"],
            "I2_percent": reml_cmp["I2_Q_percent"],
            "analysis_scale_estimate": reml_cmp["analysis_scale_estimate"],
        },
        "Q": base["Q"],
        "df": base["df"],
        "I2_percent": base["I2_percent"],
        "tau2_DL": base["tau2_DL"],
        "studies": study_rows,
        "leave_one_out": reml_cmp.get("leave_one_out") or [],
        "cumulative": cum_list,
        "subgroups": subgroups,
        "meta_regression": metareg,
        "publication_bias": bias_tests,
        "rare_sensitivity": rare_sens,
        "rob2_summary": rob2_sum,
        "nonestimable": base.get("nonestimable") or [],
    })


# ---------------- Frequentist Graph-Theoretical NMA (Rucker 2012) ----------------

def _contrast_from_two_arms(a_t: dict[str, Any], a_c: dict[str, Any], metric: str, zero_policy: str) -> tuple[float, float] | None:
    if metric in ("OR", "RR", "RD"):
        e1, n1 = int(float(a_t["events"])), int(float(a_t["n"]))
        e0, n0 = int(float(a_c["events"])), int(float(a_c["n"]))
        res, _ = v7_meta.effect({"study_id": "x", "record_key": "k", "data": {"events_t": e1, "n_t": n1, "events_c": e0, "n_c": n0}}, metric, zero_policy)
        return (res["estimate"], res["variance"]) if res else None
    n1, n0 = int(float(a_t["n"])), int(float(a_c["n"]))
    m1, sd1 = float(a_t["mean"]), float(a_t["sd"])
    m0, sd0 = float(a_c["mean"]), float(a_c["sd"])
    res, _ = v7_meta.effect({"study_id": "x", "record_key": "k", "data": {"mean_t": m1, "sd_t": sd1, "n_t": n1, "mean_c": m0, "sd_c": sd0, "n_c": n0}}, metric, zero_policy)
    return (res["estimate"], res["variance"]) if res else None


def _arm_var(arm: dict[str, Any], metric: str, zero_adj: bool = False) -> float:
    n = float(arm["n"])
    if metric in ("OR", "RR"):
        e = float(arm["events"])
        if zero_adj or e <= 0 or e >= n:
            e += 0.5
            n += 1.0
        return (1.0 / e + 1.0 / (n - e)) if metric == "OR" else (1.0 / e - 1.0 / n)
    if metric == "RD":
        p = float(arm["events"]) / n
        return max(1e-9, p * (1.0 - p) / n)
    sd = float(arm["sd"])
    return max(1e-12, (sd * sd) / n)


def _solve_laplacian_nma(
    study_blocks: list[dict[str, Any]],
    n_trt: int,
    tau2: float = 0.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Assemble Rucker (2012) study block precision Laplacians B^T V(tau2)^-1 B and solve for theta."""
    L = np.zeros((n_trt, n_trt), dtype=float)
    rhs = np.zeros(n_trt, dtype=float)
    for blk in study_blocks:
        B_s = blk["B"]  # (m_s, n_trt)
        m_s = B_s.shape[0]
        V_s = blk["V"] + 0.5 * tau2 * (np.eye(m_s) + np.ones((m_s, m_s)))
        V_inv = np.linalg.inv(V_s)
        L += B_s.T @ V_inv @ B_s
        rhs += B_s.T @ (V_inv @ blk["y"])
    L_pinv = np.linalg.pinv(L, rcond=1e-10)
    theta = L_pinv @ rhs
    return theta, L_pinv, L


def run_network_meta(
    studies: list[dict[str, Any]],
    metric: str = "OR",
    zero_policy: str = "0.5_all_cells",
    reference_treatment: str | None = None,
    lower_is_better: bool = True,
    outcome: str = "",
) -> dict[str, Any]:
    """Frequentist Graph-Theoretical Random-Effects Network Meta-Analysis (Rucker 2012 / netmeta)."""
    ratio = metric not in ("MD", "SMD", "RD", "SMD_HEDGES")

    # 1. Extract pairwise/multi-arm graph edges and arm totals
    raw_blocks: list[dict[str, Any]] = []
    direct_edges: list[dict[str, Any]] = []
    unknown_n = set()
    arm_samples: dict[str, float] = defaultdict(float)
    arm_study_sets: dict[str, set[str]] = defaultdict(set)

    for idx, st in enumerate(studies, 1):
        sid = str(st.get("study_id") or f"Study {idx}").strip()
        arms = st.get("arms") if isinstance(st.get("arms"), list) else None
        # Keep only valid populated arms (deduplicating repeated arm names within one trial)
        valid_arms = []
        seen_arm_names: set[str] = set()
        if arms:
            for a in arms:
                if not isinstance(a, dict) or not str(a.get("arm") or "").strip():
                    continue
                aname = str(a["arm"]).strip()
                if aname in seen_arm_names:
                    continue
                if metric in ("OR", "RR", "RD") and a.get("events") is not None and a.get("n") is not None:
                    ev_i, n_i = _req_int(a,"events",idx,sid), _req_int(a,"n",idx,sid)
                    if n_i > 0 and 0 <= ev_i <= n_i:
                        seen_arm_names.add(aname)
                        valid_arms.append({"arm": aname, "events": ev_i, "n": n_i})
                elif metric in ("MD", "SMD_HEDGES") and a.get("mean") is not None and a.get("sd") is not None and a.get("n") is not None:
                    sd_f, n_i = float(a["sd"]), _req_int(a,"n",idx,sid)
                    if n_i >= 2 and sd_f > 0:
                        seen_arm_names.add(aname)
                        valid_arms.append({"arm": aname, "mean": float(a["mean"]), "sd": sd_f, "n": n_i})

        if arms and (len(valid_arms) != len(arms) or len(valid_arms) < 2):
            raise ValueError(f"{sid} 的分臂数据不完整或有重复节点")
        if len(valid_arms) >= 2:
            # Multi-arm or pairwise via arms[] (baseline arm = valid_arms[0])
            base_arm = valid_arms[0]
            y_vec = []
            var_diag = []
            ok_arms = [base_arm]
            for a_k in valid_arms[1:]:
                c_res = _contrast_from_two_arms(a_k, base_arm, metric, zero_policy)
                if c_res is None:
                    continue
                y_vec.append(c_res[0])
                var_diag.append(c_res[1])
                ok_arms.append(a_k)
            if not y_vec:
                continue
            m_s = len(y_vec)
            if m_s == 1:
                V_s = np.array([[var_diag[0]]], dtype=float)
            else:
                # Covariance of baseline contrasts: shared baseline variance v_0 on off-diagonal
                zero_adj = any(metric in ("OR", "RR") and (a["events"] == 0 or a["events"] == a["n"]) for a in ok_arms)
                v_base = _arm_var(base_arm, metric, zero_adj=zero_adj)
                V_s = np.full((m_s, m_s), v_base, dtype=float)
                for j_m in range(m_s):
                    V_s[j_m, j_m] = var_diag[j_m]
            for a in ok_arms:
                arm_samples[a["arm"]] += float(a["n"])
                arm_study_sets[a["arm"]].add(sid)
            raw_blocks.append({"study_id": sid, "arms": ok_arms, "y": np.array(y_vec, dtype=float), "V": V_s})
            # Geometry uses all observed pairs. Fit uses only m-1 correlated contrasts.
            for j, a_k in enumerate(ok_arms):
                for other in ok_arms[:j]:
                    pair = _contrast_from_two_arms(a_k, other, metric, zero_policy)
                    if pair is not None:
                        direct_edges.append(dict(study_id=sid,treat=a_k["arm"],control=other["arm"],y=pair[0],v=pair[1]))
        else:
            # Standard 2-arm row with treatment_arm & control_arm
            t_name = str(st.get("treatment_arm") or st.get("intervention_detail") or "").strip()
            c_name = str(st.get("control_arm") or st.get("control_detail") or "").strip()
            if not t_name or not c_name or t_name == c_name:
                continue
            row = _coerce_study_row(idx, st, metric)
            res, _ = v7_meta.effect({"study_id": sid, "record_key": row["record_key"], "data": row["data"]}, metric, zero_policy)
            if res is None:
                continue
            d = row["data"]
            if not d.get("n_t"): unknown_n.add(t_name)
            if not d.get("n_c"): unknown_n.add(c_name)
            n_t = float(d.get("n_t") or 0)
            n_c = float(d.get("n_c") or 0)
            arm_samples[t_name] += n_t
            arm_samples[c_name] += n_c
            arm_study_sets[t_name].add(sid)
            arm_study_sets[c_name].add(sid)
            raw_blocks.append({
                "study_id": sid,
                "arms": [{"arm": c_name}, {"arm": t_name}],
                "y": np.array([res["estimate"]], dtype=float),
                "V": np.array([[res["variance"]]], dtype=float),
            })
            direct_edges.append({"study_id": sid, "treat": t_name, "control": c_name, "y": float(res["estimate"]), "v": float(res["variance"])})

    if not raw_blocks:
        raise ValueError("尚无足够带「干预组 / 对照组」名称的对比数据；请先在提取表填写各研究的干预组与对照组名称。")

    # 2. Check network connectivity and keep largest connected component
    adj: dict[str, set[str]] = defaultdict(set)
    for e in direct_edges:
        adj[e["treat"]].add(e["control"])
        adj[e["control"]].add(e["treat"])
    seen_nodes: set[str] = set()
    components: list[set[str]] = []
    for node in adj:
        if node in seen_nodes:
            continue
        comp: set[str] = set()
        q = deque([node])
        while q:
            u = q.popleft()
            if u in comp:
                continue
            comp.add(u)
            seen_nodes.add(u)
            for nb in adj[u]:
                if nb not in comp:
                    q.append(nb)
        components.append(comp)
    components.sort(key=len, reverse=True)
    if len(components) > 1:
        raise ValueError(f"网络不连通，请按分量拆分分析：{[sorted(c) for c in components]}")
    main_comp = components[0]
    if len(main_comp) < 3:
        raise ValueError(f"当前连通网络仅含 {len(main_comp)} 种干预措施（{', '.join(sorted(main_comp))}），至少需要 3 种相互连接的干预才能进行网状 Meta 分析。")

    treatments = sorted(main_comp)
    trt_idx = {name: i for i, name in enumerate(treatments)}
    n_trt = len(treatments)

    study_blocks = []
    for blk in raw_blocks:
        names = [a["arm"] for a in blk["arms"]]
        if not all(nm in trt_idx for nm in names):
            continue
        m_s = len(blk["y"])
        B_s = np.zeros((m_s, n_trt), dtype=float)
        c_idx = trt_idx[names[0]]
        for j_m in range(m_s):
            t_i = trt_idx[names[j_m + 1]]
            B_s[j_m, t_i] = 1.0
            B_s[j_m, c_idx] = -1.0
        study_blocks.append({**blk, "B": B_s, "design": tuple(sorted(names))})

    # 3. Fixed-effect fit, Q_total, DerSimonian-Laird tau2_net, Random-effect fit
    theta_fe, L_fe_pinv, _ = _solve_laplacian_nma(study_blocks, n_trt, tau2=0.0)
    Q_total = 0.0
    C_denom = 0.0
    df_sum = 0
    for blk in study_blocks:
        B_s = blk["B"]
        m_s = B_s.shape[0]
        V_inv = np.linalg.inv(blk["V"])
        resid = blk["y"] - B_s @ theta_fe
        Q_total += float(resid.T @ V_inv @ resid)
        df_sum += m_s
        T_struct = 0.5 * (np.eye(m_s) + np.ones((m_s, m_s)))
        H_proj = V_inv - V_inv @ B_s @ L_fe_pinv @ B_s.T @ V_inv
        C_denom += float(np.trace(H_proj @ T_struct))

    df_total = max(0, df_sum - (n_trt - 1))
    tau2_net = max(0.0, (Q_total - df_total) / C_denom) if C_denom > 1e-12 else 0.0
    i2_net = max(0.0, (Q_total - df_total) / Q_total) * 100.0 if Q_total > 0 and df_total else 0.0

    theta_re, L_re_pinv, _ = _solve_laplacian_nma(study_blocks, n_trt, tau2=tau2_net)

    # Global design-by-treatment Q_within & Q_between decomposition
    by_design: dict[tuple[str, ...], list[dict[str, Any]]] = defaultdict(list)
    for blk in study_blocks:
        by_design[blk["design"]].append(blk)
    Q_within = 0.0
    df_within = 0
    for des, dblks in by_design.items():
        if len(dblks) <= 1:
            continue
        th_d, _, _ = _solve_laplacian_nma(dblks, n_trt, tau2=0.0)
        for blk in dblks:
            res_d = blk["y"] - blk["B"] @ th_d
            Q_within += float(res_d.T @ np.linalg.inv(blk["V"]) @ res_d)
            df_within += blk["B"].shape[0]
        df_within -= (len(des) - 1)
    Q_between = max(0.0, Q_total - Q_within)
    df_between = max(0, df_total - df_within)
    p_inconsistency = float(chi2.sf(Q_between, df_between)) if df_between > 0 else None

    # 4. Reference treatment & League Table + P-scores (Rucker & Schwarzer 2015) + Monte Carlo Rankogram
    if not reference_treatment or reference_treatment not in trt_idx:
        # Prefer Placebo/Control/Standard Care if present, else highest degree node
        ref_cand = next((t for t in treatments if any(k in t.lower() for k in ("placebo", "control", "usual", "standard", "安慰", "常规", "对照"))), None)
        reference_treatment = ref_cand or max(treatments, key=lambda t: len(arm_study_sets[t]))
    ref_i = trt_idx[reference_treatment]

    league: list[list[dict[str, Any]]] = []
    se_mat = np.zeros((n_trt, n_trt), dtype=float)
    diff_mat = np.zeros((n_trt, n_trt), dtype=float)
    zcrit = float(norm.ppf(0.975))
    for i in range(n_trt):
        row_cells = []
        for j in range(n_trt):
            if i == j:
                row_cells.append({"row": treatments[i], "col": treatments[j], "estimate": 1.0 if ratio else 0.0, "lower": None, "upper": None, "log_diff": 0.0, "se": 0.0})
                continue
            c_vec = np.zeros(n_trt)
            c_vec[i] = 1.0
            c_vec[j] = -1.0
            d_ij = float(theta_re[i] - theta_re[j])
            var_ij = max(1e-18, float(c_vec @ L_re_pinv @ c_vec))
            se_ij = math.sqrt(var_ij)
            diff_mat[i, j] = d_ij
            se_mat[i, j] = se_ij
            row_cells.append({
                "row": treatments[i],
                "col": treatments[j],
                "estimate": _display_transform(d_ij, ratio),
                "lower": _display_transform(d_ij - zcrit * se_ij, ratio),
                "upper": _display_transform(d_ij + zcrit * se_ij, ratio),
                "log_diff": d_ij,
                "se": se_ij,
            })
        league.append(row_cells)

    # P-score (exact analytical equivalent of SUCRA)
    pscores: dict[str, float] = {}
    for i in range(n_trt):
        probs = []
        for j in range(n_trt):
            if i == j:
                continue
            z_ij = (-diff_mat[i, j] / se_mat[i, j]) if lower_is_better else (diff_mat[i, j] / se_mat[i, j])
            probs.append(float(norm.cdf(z_ij)))
        pscores[treatments[i]] = round(float(np.mean(probs)) * 100.0, 2)

    # Deterministic Monte Carlo Rankogram & cumulative ranking curves
    rng = np.random.default_rng(2026)
    cov_rel = L_re_pinv + 1e-12 * np.eye(n_trt)
    draws = rng.multivariate_normal(theta_re, cov_rel, size=4000)
    orders = np.argsort(draws if lower_is_better else -draws, axis=1)
    rank_probs = np.zeros((n_trt, n_trt), dtype=float)  # [treatment, rank 0..N-1]
    for r_pos in range(n_trt):
        counts = np.bincount(orders[:, r_pos], minlength=n_trt)
        rank_probs[:, r_pos] = counts / 4000.0
    cum_rank_probs = np.cumsum(rank_probs, axis=1)

    forest_vs_ref = []
    for i, tname in enumerate(treatments):
        if i == ref_i:
            continue
        cell = league[i][ref_i]
        forest_vs_ref.append({
            "treatment": tname,
            "reference": reference_treatment,
            "estimate": cell["estimate"],
            "lower": cell["lower"],
            "upper": cell["upper"],
            "p_score": pscores[tname],
            "k_direct": sum(1 for e in direct_edges if {e["treat"], e["control"]} == {tname, reference_treatment}),
        })
    forest_vs_ref.sort(key=lambda x: x["p_score"], reverse=True)

    # 5. Local Node-Splitting Inconsistency
    pair_direct: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for e in direct_edges:
        if e["treat"] in main_comp and e["control"] in main_comp:
            a, b = sorted((e["treat"], e["control"]))
            y_dir = e["y"] if e["treat"] == a else -e["y"]
            pair_direct[(a, b)].append({"study_id": e["study_id"], "y": y_dir, "v": e["v"]})

    node_splits = []
    for (a, b), dlist in sorted(pair_direct.items()):
        # Check if removing all blocks containing BOTH a and b still leaves a & b connected
        rem_blocks = [blk for blk in study_blocks if not ({a, b} <= {ar["arm"] for ar in blk["arms"]})]
        if not rem_blocks:
            continue
        rem_adj: dict[str, set[str]] = defaultdict(set)
        for blk in rem_blocks:
            arms_b = [ar["arm"] for ar in blk["arms"]]
            for u in arms_b:
                for w_a in arms_b:
                    if u != w_a:
                        rem_adj[u].add(w_a)
        vis: set[str] = set()
        qq = deque([a])
        while qq:
            cur = qq.popleft()
            if cur in vis:
                continue
            vis.add(cur)
            for nb in rem_adj[cur]:
                if nb not in vis:
                    qq.append(nb)
        if b not in vis:
            continue
        # Direct estimate (a vs b) using tau2_net
        wd = [1.0 / (it["v"] + tau2_net) for it in dlist]
        dir_est = sum(w * it["y"] for w, it in zip(wd, dlist)) / sum(wd)
        dir_var = 1.0 / sum(wd)
        # Indirect estimate from rem_blocks
        th_ind, L_ind_pinv, _ = _solve_laplacian_nma(rem_blocks, n_trt, tau2=tau2_net)
        ia, ib = trt_idx[a], trt_idx[b]
        c_ab = np.zeros(n_trt)
        c_ab[ia], c_ab[ib] = 1.0, -1.0
        ind_est = float(th_ind[ia] - th_ind[ib])
        ind_var = max(1e-18, float(c_ab @ L_ind_pinv @ c_ab))
        diff = dir_est - ind_est
        se_diff = max(1e-12, math.sqrt(dir_var + ind_var))
        p_split = float(2.0 * norm.sf(abs(diff / se_diff)))
        node_splits.append({
            "comparison": f"{a} vs {b}",
            "k_direct": len(dlist),
            "direct": _display_transform(dir_est, ratio),
            "direct_ci95": [_display_transform(dir_est - zcrit * math.sqrt(dir_var), ratio), _display_transform(dir_est + zcrit * math.sqrt(dir_var), ratio)],
            "indirect": _display_transform(ind_est, ratio),
            "indirect_ci95": [_display_transform(ind_est - zcrit * math.sqrt(ind_var), ratio), _display_transform(ind_est + zcrit * math.sqrt(ind_var), ratio)],
            "diff_log": float(diff),
            "p_inconsistency": p_split,
        })

    # 6. Network Geometry & Comparison-Adjusted Funnel points
    edge_summary = []
    for (a, b), dlist in sorted(pair_direct.items()):
        edge_summary.append({"from": a, "to": b, "k": len(dlist), "studies": [x["study_id"] for x in dlist]})
    nodes_summary = [
        {"treatment": t, "total_n": None if t in unknown_n else float(arm_samples[t]), "k_studies": len(arm_study_sets[t]), "p_score": pscores[t], "is_ref": t == reference_treatment}
        for t in treatments
    ]
    funnel_points = []
    for e in direct_edges:
        if e["treat"] in trt_idx and e["control"] in trt_idx:
            i, j = trt_idx[e["treat"]], trt_idx[e["control"]]
            mu_ij = float(theta_re[i] - theta_re[j])
            funnel_points.append({"study_id": e["study_id"], "comparison": f"{e['treat']} vs {e['control']}", "centered_effect": float(e["y"] - mu_ij), "se": float(math.sqrt(e["v"]))})

    return finite_tree({
        "metric": metric,
        "ratio": ratio,
        "outcome": outcome or "Network Outcome",
        "reference_treatment": reference_treatment,
        "lower_is_better": lower_is_better,
        "n_studies": len(study_blocks),
        "n_treatments": n_trt,
        "n_direct_edges": len(direct_edges),
        "disconnected_components": [sorted(c) for c in components] if len(components) > 1 else [],
        "tau2_net": float(tau2_net),
        "I2_net_percent": float(i2_net),
        "Q_total": float(Q_total),
        "df_total": int(df_total),
        "Q_within": float(Q_within),
        "Q_between": float(Q_between),
        "df_between": int(df_between),
        "p_inconsistency": p_inconsistency,
        "treatments": treatments,
        "nodes": nodes_summary,
        "edges": edge_summary,
        "p_scores": pscores,
        "rank_probs": [[round(float(x), 4) for x in row] for row in rank_probs],
        "cum_rank_probs": [[round(float(x), 4) for x in row] for row in cum_rank_probs],
        "forest_vs_ref": forest_vs_ref,
        "league_table": league,
        "node_splits": node_splits,
        "funnel_points": funnel_points,
    })
