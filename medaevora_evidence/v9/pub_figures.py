"""Thread-safe Matplotlib Publication-Grade Figure Engine (SVG / PDF / 600-DPI PNG / LZW TIFF)."""
from __future__ import annotations

import io
import math
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib as mpl
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.patches import Circle, FancyBboxPatch, Polygon
import numpy as np

mpl.rcParams["font.sans-serif"] = [
    "PingFang SC",
    "Microsoft YaHei",
    "Noto Sans CJK SC",
    "SimHei",
    "Helvetica",
    "Arial",
    "DejaVu Sans",
    "Arial Unicode MS",
]
mpl.rcParams["axes.unicode_minus"] = False
mpl.rcParams["svg.fonttype"] = "none"
mpl.rcParams["pdf.fonttype"] = 42

THEMES: dict[str, dict[str, Any]] = {
    "lancet": {
        "label": "The Lancet (柳叶刀经典)",
        "primary": "#00468B",
        "accent": "#ED0000",
        "secondary": "#42B540",
        "neutral": "#334155",
        "light_bg": "#F8FAFC",
        "palette": ["#00468B", "#ED0000", "#42B540", "#0099B4", "#925E9F", "#FDAF91", "#AD002A", "#ADB6B6"],
    },
    "nejm": {
        "label": "NEJM (新英格兰风格)",
        "primary": "#0072B5",
        "accent": "#BC3C29",
        "secondary": "#20854E",
        "neutral": "#1E293B",
        "light_bg": "#F8FAFC",
        "palette": ["#BC3C29", "#0072B5", "#E18727", "#20854E", "#7876B1", "#6F99AD", "#FFDC91", "#EE4C97"],
    },
    "jama": {
        "label": "JAMA (权威循证)",
        "primary": "#374E55",
        "accent": "#DF8F44",
        "secondary": "#00A1D5",
        "neutral": "#1F2937",
        "light_bg": "#F9FAFB",
        "palette": ["#374E55", "#DF8F44", "#00A1D5", "#B24745", "#79AF97", "#6A6599", "#80796B"],
    },
    "classic": {
        "label": "Classic Print (纯黑白/灰度)",
        "primary": "#111827",
        "accent": "#4B5563",
        "secondary": "#6B7280",
        "neutral": "#111827",
        "light_bg": "#F9FAFB",
        "palette": ["#111827", "#374151", "#6B7280", "#9CA3AF", "#D1D5DB"],
    },
}


def _theme(name: str | None) -> dict[str, Any]:
    return THEMES.get((name or "lancet").lower(), THEMES["lancet"])


def _export_fig(fig: Figure, fmt: str = "svg", dpi: int = 600) -> bytes:
    fmt = (fmt or "svg").lower().strip()
    dpi = max(150, min(600, int(dpi or 600)))
    FigureCanvasAgg(fig)
    buf = io.BytesIO()
    if fmt == "tiff":
        from PIL import Image
        png_buf = io.BytesIO()
        fig.savefig(png_buf, format="png", dpi=dpi, facecolor="white", bbox_inches="tight", pad_inches=0.18)
        png_buf.seek(0)
        im = Image.open(png_buf).convert("RGB")
        im.save(buf, format="TIFF", compression="tiff_lzw", dpi=(dpi, dpi))
    elif fmt == "png":
        fig.savefig(buf, format="png", dpi=dpi, facecolor="white", bbox_inches="tight", pad_inches=0.18)
    elif fmt == "pdf":
        fig.savefig(buf, format="pdf", facecolor="white", bbox_inches="tight", pad_inches=0.18)
    else:
        fig.savefig(buf, format="svg", facecolor="white", bbox_inches="tight", pad_inches=0.18)
    return buf.getvalue()


def _short_label(text: str, n: int = 34) -> str:
    s = str(text or "").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def _nice_effect_ticks(lo: float, hi: float, ratio: bool, null_x: float = 0.0, n_bins: int = 5) -> tuple[list[float], list[str]]:
    """Compute collision-free effect x-axis ticks with exact null line preservation and readable formatting."""
    span = max(1e-9, hi - lo)
    raw = list(np.linspace(lo, hi, n_bins))
    filtered = [float(t) for t in raw if abs(t - null_x) >= 0.11 * span]
    if lo - 0.05 * span <= null_x <= hi + 0.05 * span:
        filtered.append(float(null_x))
    ticks = sorted(filtered)
    labels: list[str] = []
    for t in ticks:
        v = math.exp(t) if ratio else float(t)
        if not ratio and abs(v) < 1e-12:
            labels.append("0")
        elif 10.0 <= abs(v) < 10000.0:
            labels.append(f"{v:.0f}")
        else:
            labels.append(f"{v:.2g}")
    return ticks, labels


# ---------------- 1. PUBLICATION FOREST PLOT ----------------

def _build_forest(data: dict[str, Any], theme: dict[str, Any]) -> Figure:
    metric = data.get("metric", "OR")
    ratio = bool(data.get("ratio", metric not in ("MD", "SMD", "RD", "SMD_HEDGES")))
    studies = data.get("studies") or []
    subgroups = data.get("subgroups")
    reml = data.get("random_effect_REML") or {}
    common = data.get("common_effect") or {}

    rows: list[dict[str, Any]] = []
    if subgroups and len(subgroups.get("groups") or []) >= 2:
        for grp in subgroups["groups"]:
            rows.append({"kind": "header", "label": f"Subgroup: {grp['subgroup']} (k={grp['k']}, I²={grp['I2_percent']:.1f}%)"})
            for st in grp.get("studies") or []:
                rows.append({"kind": "study", **st})
            rows.append({
                "kind": "subpooled",
                "label": f"Subtotal ({grp['subgroup']})",
                "estimate": grp["estimate"],
                "lower": grp["ci95"][0],
                "upper": grp["ci95"][1],
                "weight": None,
            })
    else:
        for st in studies:
            rows.append({"kind": "study", **st})

    rows.append({"kind": "divider"})
    rows.append({
        "kind": "pooled",
        "label": f"Overall REML + HK (I²={data.get('I2_percent', 0):.1f}%, τ²={reml.get('tau2_REML', 0):.3f})",
        "estimate": reml.get("estimate"),
        "lower": (reml.get("ci95_HK") or [None, None])[0],
        "upper": (reml.get("ci95_HK") or [None, None])[1],
        "weight": 100.0,
    })
    if common.get("estimate") is not None:
        rows.append({
            "kind": "pooled_fe",
            "label": "Common Effect (Inverse Variance)",
            "estimate": common.get("estimate"),
            "lower": common["ci95"][0],
            "upper": common["ci95"][1],
            "weight": None,
        })
    pi = reml.get("prediction95")
    if pi and pi[0] is not None and pi[1] is not None:
        rows.append({
            "kind": "prediction",
            "label": "95% Prediction Interval",
            "estimate": reml.get("estimate"),
            "lower": pi[0],
            "upper": pi[1],
            "weight": None,
        })

    n_rows = len(rows)
    fig_h = max(4.2, 1.85 + 0.36 * n_rows)
    fig = Figure(figsize=(12.2, fig_h), facecolor="white")

    # Compute x bounds on log or linear scale
    tr_f = math.log if ratio else (lambda v: float(v))
    vals = []
    for r in rows:
        if r.get("lower") is not None and r.get("upper") is not None:
            l_v, u_v = float(r["lower"]), float(r["upper"])
            if not ratio or (l_v > 0 and u_v > 0):
                vals.extend([tr_f(l_v), tr_f(u_v)])
    null_x = 0.0
    vals.append(null_x)
    lo, hi = min(vals), max(vals)
    pad = max(0.15, (hi - lo) * 0.12)
    x_min, x_max = lo - pad, hi + pad

    # 3 axes across figure: Left table | Center plot | Right stats
    ax_l = fig.add_axes([0.02, 0.12, 0.34, 0.78], frameon=False)
    ax_c = fig.add_axes([0.37, 0.12, 0.35, 0.78])
    ax_r = fig.add_axes([0.73, 0.12, 0.25, 0.78], frameon=False)

    y_top = n_rows + 0.7
    for ax in (ax_l, ax_c, ax_r):
        ax.set_ylim(-0.6, y_top)
    ax_l.set_xlim(0, 1)
    ax_l.set_xticks([])
    ax_l.set_yticks([])
    ax_r.set_xlim(0, 1)
    ax_r.set_xticks([])
    ax_r.set_yticks([])

    ax_c.set_xlim(x_min, x_max)
    ax_c.set_yticks([])
    ax_c.spines["top"].set_visible(False)
    ax_c.spines["right"].set_visible(False)
    ax_c.spines["left"].set_visible(False)
    ax_c.axvline(null_x, color="#64748B", linestyle="--", linewidth=1.1, zorder=1)

    # Column Headers
    hdr_y = n_rows + 0.25
    ax_l.text(0.0, hdr_y, "Study / Subgroup", fontweight="bold", fontsize=10, color=theme["neutral"], va="center")
    if metric in ("OR", "RR", "RD"):
        ax_l.text(0.64, hdr_y, "Treat (e/n)", fontweight="bold", fontsize=9.5, color=theme["neutral"], va="center", ha="center")
        ax_l.text(0.88, hdr_y, "Ctrl (e/n)", fontweight="bold", fontsize=9.5, color=theme["neutral"], va="center", ha="center")
    elif metric in ("MD", "SMD_HEDGES"):
        ax_l.text(0.76, hdr_y, "n(T) / n(C)", fontweight="bold", fontsize=9.5, color=theme["neutral"], va="center", ha="center")
    ax_r.text(0.05, hdr_y, f"{metric} [95% CI]", fontweight="bold", fontsize=10, color=theme["neutral"], va="center")
    ax_r.text(0.98, hdr_y, "Weight", fontweight="bold", fontsize=10, color=theme["neutral"], va="center", ha="right")

    for ax in (ax_l, ax_c, ax_r):
        ax.axhline(n_rows - 0.15, color="#94A3B8", linewidth=1.0)

    for idx, r in enumerate(rows):
        y = n_rows - 1 - idx
        kind = r["kind"]
        if kind == "divider":
            for ax in (ax_l, ax_c, ax_r):
                ax.axhline(y + 0.3, color="#CBD5E1", linewidth=0.9)
            continue
        if kind == "header":
            ax_l.text(0.0, y, r["label"], fontweight="bold", fontsize=9.5, color=theme["primary"], va="center")
            continue

        # Study or pooled text
        is_bold = kind in ("pooled", "subpooled")
        row_label = r.get("label") or r.get("study_id") or ""
        ax_l.text(
            0.0 if kind != "study" else 0.01,
            y,
            _short_label(row_label, 36 if kind == "study" else 56),
            fontsize=9.2 if kind == "study" else 9.3,
            fontweight="bold" if is_bold else "normal",
            color=theme["accent"] if kind == "pooled" else theme["neutral"],
            va="center",
        )
        d = r.get("data") or {}
        if kind == "study":
            if metric in ("OR", "RR", "RD") and "events_t" in d:
                ax_l.text(0.64, y, f"{d['events_t']}/{d['n_t']}", fontsize=8.8, color="#334155", va="center", ha="center")
                ax_l.text(0.88, y, f"{d['events_c']}/{d['n_c']}", fontsize=8.8, color="#334155", va="center", ha="center")
            elif metric in ("MD", "SMD_HEDGES") and "n_t" in d:
                ax_l.text(0.76, y, f"{d['n_t']} / {d['n_c']}", fontsize=8.8, color="#334155", va="center", ha="center")

        if r.get("estimate") is not None and r.get("lower") is not None and r.get("upper") is not None:
            est_v, lo_v, hi_v = float(r["estimate"]), float(r["lower"]), float(r["upper"])
            ci_txt = f"{est_v:.2f} [{lo_v:.2f}, {hi_v:.2f}]"
            ax_r.text(0.05, y, ci_txt, fontsize=9.0, fontweight="bold" if is_bold else "normal", color=theme["neutral"], va="center")
            if r.get("weight") is not None:
                ax_r.text(0.98, y, f"{float(r['weight']):.1f}%", fontsize=9.0, fontweight="bold" if is_bold else "normal", color=theme["neutral"], va="center", ha="right")

            if not ratio or (lo_v > 0 and hi_v > 0 and est_v > 0):
                xm, xl, xu = tr_f(est_v), tr_f(lo_v), tr_f(hi_v)
                if kind == "study":
                    ax_c.plot([xl, xu], [y, y], color=theme["neutral"], linewidth=1.3, zorder=2)
                    ms = max(4.5, min(11.5, 3.8 + math.sqrt(float(r.get("weight") or 5.0)) * 0.95))
                    ax_c.plot(xm, y, marker="s", markersize=ms, color=theme["primary"], markeredgecolor=theme["primary"], zorder=3)
                elif kind in ("pooled", "subpooled", "pooled_fe"):
                    col = theme["accent"] if kind == "pooled" else theme["secondary"]
                    dh = 0.28 if kind == "pooled" else 0.22
                    poly = Polygon([(xl, y), (xm, y + dh), (xu, y), (xm, y - dh)], closed=True, facecolor=col, edgecolor=col, alpha=0.9, zorder=4)
                    ax_c.add_patch(poly)
                elif kind == "prediction":
                    ax_c.plot([xl, xu], [y, y], color=theme["accent"], linestyle="--", linewidth=1.6, zorder=3)
                    ax_c.plot([xl, xu], [y, y], "|", color=theme["accent"], markersize=8, zorder=3)

    # Nice collision-free ticks back-transformed to display scale
    ticks, tick_lbls = _nice_effect_ticks(x_min + pad * 0.3, x_max - pad * 0.3, ratio=ratio, null_x=null_x)
    ax_c.set_xticks(ticks)
    ax_c.set_xticklabels(tick_lbls, fontsize=9)
    if ratio:
        ax_c.set_xlabel(f"{metric} (log scale) · Favors Treatment  |  Favors Control", fontsize=9.5, labelpad=6, color=theme["neutral"])
    else:
        ax_c.set_xlabel(f"{metric} · Effect Estimate [95% CI]", fontsize=9.5, labelpad=6, color=theme["neutral"])

    title = f"Forest Plot — {data.get('outcome', 'Outcome')} ({metric}, REML + Hartung-Knapp)"
    fig.suptitle(title, fontsize=11.5, fontweight="bold", color=theme["neutral"], y=0.97)
    footer = f"Q = {data.get('Q', 0):.2f} (df = {data.get('df', 0)}), I² = {data.get('I2_percent', 0):.1f}%, τ² = {reml.get('tau2_REML', 0):.4f}"
    if subgroups:
        footer += f"  |  Subgroup interaction: Q_between = {subgroups['Q_between']:.2f}, p = {subgroups['p_interaction']:.4f}"
    fig.text(0.02, 0.02, footer, fontsize=8.8, color="#475569")
    return fig


# ---------------- 2. CONTOUR-ENHANCED FUNNEL + TRIM-AND-FILL ----------------

def _build_funnel(data: dict[str, Any], theme: dict[str, Any]) -> Figure:
    fig = Figure(figsize=(7.4, 5.6), facecolor="white")
    ax = fig.add_axes([0.13, 0.14, 0.81, 0.74])
    studies = data.get("studies") or []
    reml = data.get("random_effect_REML") or {}
    ref = float(reml.get("analysis_scale_estimate") or 0.0)
    metric = data.get("metric", "OR")
    ratio = bool(data.get("ratio", True))
    bias = data.get("publication_bias") or {}
    tf = bias.get("trim_and_fill") or {}
    imp_pts = tf.get("imputed_points") or []

    pts_x = [float(s["log_estimate"]) for s in studies]
    pts_y = [float(s["se"]) for s in studies]
    all_x = pts_x + [float(p["effect"]) for p in imp_pts]
    all_y = pts_y + [float(p["se"]) for p in imp_pts]
    smax = max(all_y) * 1.18 if all_y else 1.0
    x_span = max([abs(x - ref) for x in all_x] + [2.58 * smax]) * 1.12
    x_lo, x_hi = ref - x_span, ref + x_span

    # Contour-enhanced significance bands centered around null (0)
    ys_grid = np.linspace(0.0, smax, 120)
    ax.axvspan(x_lo, x_hi, color="#E2E8F0", alpha=0.55, zorder=0, label="p < 0.01 region")
    ax.fill_betweenx(ys_grid, -2.576 * ys_grid, 2.576 * ys_grid, color="#CBD5E1", alpha=0.65, zorder=1, label="0.01 < p < 0.05")
    ax.fill_betweenx(ys_grid, -1.960 * ys_grid, 1.960 * ys_grid, color="#F1F5F9", alpha=0.85, zorder=2, label="0.05 < p < 0.10")
    ax.fill_betweenx(ys_grid, -1.645 * ys_grid, 1.645 * ys_grid, color="white", alpha=0.95, zorder=3, label="p > 0.10 (non-sig.)")

    # Pseudo-95% CI funnel centered at REML pooled estimate
    ax.plot([ref, ref], [0, smax], color=theme["primary"], linewidth=1.4, linestyle="-", zorder=4)
    ax.plot([ref, ref - 1.96 * smax], [0, smax], color=theme["primary"], linewidth=1.1, linestyle="--", zorder=4)
    ax.plot([ref, ref + 1.96 * smax], [0, smax], color=theme["primary"], linewidth=1.1, linestyle="--", zorder=4)

    ax.scatter(pts_x, pts_y, s=48, color=theme["primary"], edgecolors="white", linewidth=0.8, zorder=5, label=f"Observed (k={len(pts_x)})")
    if imp_pts:
        ax.scatter(
            [p["effect"] for p in imp_pts],
            [p["se"] for p in imp_pts],
            s=52,
            facecolors="white",
            edgecolors=theme["accent"],
            linewidth=1.5,
            zorder=6,
            label=f"Trim-and-Fill imputed (k₀={len(imp_pts)})",
        )

    ax.set_xlim(x_lo, x_hi)
    ax.set_ylim(smax, 0)  # Inverted SE axis (precision at top)
    ax.set_xlabel(f"log({metric})" if ratio else metric, fontsize=10, fontweight="bold")
    ax.set_ylabel("Standard Error (SE)", fontsize=10, fontweight="bold")
    ax.set_title(f"Contour-Enhanced Funnel Plot ({data.get('outcome', '')})", fontsize=11.5, fontweight="bold", pad=10)
    ax.legend(loc="lower right", fontsize=8, framealpha=0.92)

    notes = []
    eg = bias.get("egger")
    bg = bias.get("begg")
    if eg:
        notes.append(f"Egger's test: p = {eg['p']:.4f}")
    if bg:
        notes.append(f"Begg's test: p = {bg['p']:.4f}")
    if tf.get("k_imputed"):
        notes.append(f"Trim-and-Fill ({tf['side']}): k₀={tf['k_imputed']}, adj={tf['adjusted_estimate']:.3f}")
    if notes:
        fig.text(0.13, 0.03, "  |  ".join(notes), fontsize=8.8, color="#334155")
    return fig


# ---------------- 3. RoB 2 TRAFFIC-LIGHT & SUMMARY PLOT ----------------

def _build_rob2(data: dict[str, Any], theme: dict[str, Any]) -> Figure:
    rob = data.get("rob2_summary") or {}
    rows = rob.get("rows") or []
    domains = rob.get("domains") or ["D1_randomization", "D2_deviations", "D3_missing", "D4_measurement", "D5_selection", "overall"]
    labels = ["D1", "D2", "D3", "D4", "D5", "Overall"]
    col_map = {"Low": "#16A34A", "Some concerns": "#F59E0B", "High": "#DC2626", "Unclear": "#94A3B8"}
    sym_map = {"Low": "+", "Some concerns": "!", "High": "×", "Unclear": "?"}

    if not rows:
        fig = Figure(figsize=(7.0, 3.2), facecolor="white")
        ax = fig.add_axes([0.1, 0.1, 0.8, 0.8], frameon=False)
        ax.set_xticks([]); ax.set_yticks([])
        ax.text(0.5, 0.5, "暂无 RoB 2 偏倚风险评分数据（请先运行 AI 提取）", ha="center", va="center", fontsize=11, color="#475569")
        return fig

    n_s = len(rows)
    fig = Figure(figsize=(8.6, max(5.0, 3.0 + 0.38 * n_s)), facecolor="white")
    # Leave generous vertical spacing between title/legend, top summary bar chart, and traffic-light grid
    ax_bar = fig.add_axes([0.24, 0.71, 0.70, 0.14])
    ax_tl = fig.add_axes([0.24, 0.06, 0.70, 0.50])

    counts = rob.get("counts") or {}
    cats = ["Low", "Some concerns", "High", "Unclear"]
    y_pos = np.arange(len(domains))
    lefts = np.zeros(len(domains))
    for cat in cats:
        vals = np.array([counts.get(d, {}).get(cat, 0) for d in domains], dtype=float)
        pcts = (vals / max(1, n_s)) * 100.0
        ax_bar.barh(y_pos, pcts, left=lefts, color=col_map[cat], edgecolor="white", height=0.65, label=cat)
        lefts += pcts
    ax_bar.set_yticks(y_pos)
    ax_bar.set_yticklabels(labels, fontsize=8.5)
    ax_bar.invert_yaxis()
    ax_bar.set_xlim(0, 100)
    ax_bar.set_xlabel("Proportion of Studies (%)", fontsize=8.5, labelpad=2)
    ax_bar.tick_params(axis="x", labelsize=8)
    ax_bar.spines["top"].set_visible(False)
    ax_bar.spines["right"].set_visible(False)
    ax_bar.legend(loc="lower center", bbox_to_anchor=(0.5, 1.06), ncol=4, fontsize=8.2, frameon=False)

    # Bottom Traffic-Light Grid
    ax_tl.set_xlim(-0.5, len(domains) - 0.5)
    ax_tl.set_ylim(-0.5, n_s - 0.5)
    ax_tl.set_xticks(range(len(domains)))
    ax_tl.set_xticklabels(labels, fontsize=9.5, fontweight="bold")
    ax_tl.xaxis.tick_top()
    ax_tl.set_yticks(range(n_s))
    ax_tl.set_yticklabels([_short_label(r["study_id"], 28) for r in rows], fontsize=8.8)
    ax_tl.invert_yaxis()
    ax_tl.grid(color="#E2E8F0", linewidth=0.7)
    for r_i, r in enumerate(rows):
        for c_i, d in enumerate(domains):
            st = r.get(d, "Unclear")
            ax_tl.scatter(c_i, r_i, s=210, color=col_map[st], edgecolors="white", linewidth=1.0, zorder=3)
            ax_tl.text(c_i, r_i, sym_map[st], ha="center", va="center", color="white", fontweight="bold", fontsize=9.5, zorder=4)
    fig.suptitle("Risk of Bias (RoB 2) Summary & Traffic-Light Plot", fontsize=11.5, fontweight="bold", y=0.98)
    return fig


# ---------------- 4. LEAVE-ONE-OUT & CUMULATIVE PLOTS ----------------

def _build_sensitivity_or_cumulative(data: dict[str, Any], theme: dict[str, Any], mode: str = "loo") -> Figure:
    metric = data.get("metric", "OR")
    ratio = bool(data.get("ratio", True))
    tr_f = math.log if ratio else (lambda v: float(v))
    reml = data.get("random_effect_REML") or {}

    if mode == "loo":
        items = data.get("leave_one_out") or []
        title = f"Leave-One-Out Sensitivity Analysis ({metric}, REML + HK)"
        lbls = [f"Omitting {_short_label(x['omitted_study_id'], 30)}" for x in items]
        ests = [float(x["estimate"]) for x in items]
        los = [float(x["ci95_HK"][0]) for x in items]
        his = [float(x["ci95_HK"][1]) for x in items]
    else:
        items = data.get("cumulative") or []
        title = f"Cumulative Meta-Analysis Ordered by Year ({metric}, REML + HK)"
        lbls = [f"+ {_short_label(x['added_study'], 28)} ({x.get('year') or '—'})" for x in items]
        ests = [float(x["estimate"]) for x in items]
        los = [float(x["ci95"][0]) for x in items]
        his = [float(x["ci95"][1]) for x in items]

    if not items:
        fig = Figure(figsize=(7.0, 3.0), facecolor="white")
        ax = fig.add_axes([0.1, 0.1, 0.8, 0.8], frameon=False)
        ax.set_xticks([]); ax.set_yticks([])
        ax.text(0.5, 0.5, "需要至少 3 项研究以生成此敏感性图", ha="center", va="center", fontsize=11)
        return fig

    n = len(items)
    fig = Figure(figsize=(9.8, max(3.8, 1.5 + 0.36 * n)), facecolor="white")
    ax = fig.add_axes([0.32, 0.14, 0.42, 0.74])
    ax_r = fig.add_axes([0.75, 0.14, 0.23, 0.74], frameon=False)
    ax_r.set_xticks([]); ax_r.set_yticks([])
    ax.set_ylim(-0.6, n - 0.4)
    ax_r.set_ylim(-0.6, n - 0.4)

    xs = [tr_f(v) for v in los + his] + [0.0]
    pad = max(0.12, (max(xs) - min(xs)) * 0.12)
    ax.set_xlim(min(xs) - pad, max(xs) + pad)
    ax.axvline(0.0, color="#94A3B8", linestyle="--", linewidth=1.0)
    if reml.get("analysis_scale_estimate") is not None:
        ax.axvline(float(reml["analysis_scale_estimate"]), color=theme["accent"], linestyle=":", linewidth=1.3, label="Full pooled")

    ys = np.arange(n)[::-1]
    ax.set_yticks(ys)
    ax.set_yticklabels(lbls, fontsize=9.0)
    for y_i, e_v, l_v, h_v in zip(ys, ests, los, his):
        xm, xl, xh = tr_f(e_v), tr_f(l_v), tr_f(h_v)
        ax.plot([xl, xh], [y_i, y_i], color=theme["primary"], linewidth=1.5)
        ax.plot(xm, y_i, "o", color=theme["primary"], markersize=6)
        ax_r.text(0.02, y_i, f"{e_v:.3f} [{l_v:.3f}, {h_v:.3f}]", fontsize=9.0, va="center", color=theme["neutral"])

    ticks, tick_lbls = _nice_effect_ticks(min(xs) - pad * 0.4, max(xs) + pad * 0.4, ratio=ratio, null_x=0.0)
    ax.set_xticks(ticks)
    ax.set_xticklabels(tick_lbls, fontsize=8.8)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.set_xlabel(metric, fontsize=9.5, fontweight="bold")
    fig.suptitle(title, fontsize=11.5, fontweight="bold", y=0.97)
    return fig


# ---------------- 5. META-REGRESSION BUBBLE & GALBRAITH PLOTS ----------------

def _build_metareg(data: dict[str, Any], theme: dict[str, Any]) -> Figure:
    mr = data.get("meta_regression")
    if not mr:
        fig = Figure(figsize=(7.0, 3.0), facecolor="white")
        ax = fig.add_axes([0.1, 0.1, 0.8, 0.8], frameon=False)
        ax.set_xticks([]); ax.set_yticks([])
        ax.text(0.5, 0.5, "未预设协变量或数据不足，未进行 Meta 回归", ha="center", va="center", fontsize=10.5)
        return fig

    fig = Figure(figsize=(7.6, 5.4), facecolor="white")
    ax = fig.add_axes([0.13, 0.14, 0.81, 0.74])
    pts = mr["points"]
    curve = mr["curve"]
    xs = [p["x"] for p in pts]
    ys = [p["y"] for p in pts]
    ws = np.array([p["weight"] for p in pts], dtype=float)
    sizes = 45.0 + 360.0 * (ws / max(ws.max(), 1e-12))

    cx = [c["x"] for c in curve]
    ax.fill_between(cx, [c["lower"] for c in curve], [c["upper"] for c in curve], color=theme["primary"], alpha=0.14, label="95% CI ribbon")
    ax.plot(cx, [c["fit"] for c in curve], color=theme["accent"], linewidth=2.0, label="REML Meta-Regression")
    ax.scatter(xs, ys, s=sizes, facecolor=theme["primary"], alpha=0.72, edgecolor="white", linewidth=1.0, zorder=4)
    if xs:
        x_lo, x_hi = min(xs), max(xs)
        x_span = max(1e-6, x_hi - x_lo)
        ax.set_xlim(x_lo - 0.10 * x_span, x_hi + 0.16 * x_span)
    cfits = [c["fit"] for c in curve]
    for idx_p, p in enumerate(pts[:18]):
        fit_at_x = float(np.interp(p["x"], cx, cfits)) if cx else p["y"]
        above = p["y"] >= fit_at_x
        dy = 11 if above else -14
        va = "bottom" if above else "top"
        ax.annotate(
            _short_label(p["study_id"], 16),
            (p["x"], p["y"]),
            xytext=(0, dy),
            textcoords="offset points",
            ha="center",
            va=va,
            fontsize=7.6,
            color="#334155",
            bbox=dict(boxstyle="round,pad=0.16", facecolor="white", edgecolor="none", alpha=0.82),
            zorder=5,
        )

    metric = data.get("metric", "OR")
    ratio = bool(data.get("ratio", True))
    ax.axhline(0.0, color="#94A3B8", linestyle="--", linewidth=1.0)
    ax.set_xlabel(mr["moderator"], fontsize=10, fontweight="bold")
    ax.set_ylabel(f"log({metric})" if ratio else metric, fontsize=10, fontweight="bold")
    ax.set_title(f"Meta-Regression Bubble Plot ({mr['moderator']})", fontsize=11.5, fontweight="bold", pad=10)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="best", fontsize=8.5)
    fig.text(0.13, 0.03, f"Slope = {mr['slope']:.4f} (95% CI [{mr['ci95_slope_HK'][0]:.4f}, {mr['ci95_slope_HK'][1]:.4f}]), HK p = {mr['p_HK']:.4f}, R² = {mr['R2_percent']:.1f}%", fontsize=8.8, color="#334155")
    return fig


def _build_galbraith(data: dict[str, Any], theme: dict[str, Any]) -> Figure:
    studies = data.get("studies") or []
    fig = Figure(figsize=(7.2, 5.2), facecolor="white")
    ax = fig.add_axes([0.13, 0.14, 0.81, 0.74])
    x = np.array([1.0 / float(s["se"]) for s in studies])
    y = np.array([float(s["log_estimate"]) / float(s["se"]) for s in studies])
    reml = data.get("random_effect_REML") or {}
    mu = float(reml.get("analysis_scale_estimate") or 0.0)
    xmax = float(x.max()) * 1.12 if len(x) else 10.0
    gx = np.linspace(0, xmax, 50)
    ax.fill_between(gx, mu * gx - 1.96, mu * gx + 1.96, color=theme["primary"], alpha=0.10, label="±1.96 z band")
    ax.plot(gx, mu * gx, color=theme["accent"], linewidth=1.8, label=f"Pooled slope ({mu:.3f})")
    ax.plot(gx, mu * gx - 1.96, color="#64748B", linestyle="--", linewidth=1.0)
    ax.plot(gx, mu * gx + 1.96, color="#64748B", linestyle="--", linewidth=1.0)
    ax.scatter(x, y, s=50, color=theme["primary"], edgecolor="white", zorder=4)
    for xi, yi, s in zip(x, y, studies):
        if abs(yi - mu * xi) > 1.96:
            ax.annotate(_short_label(s["study_id"], 18), (xi, yi), xytext=(4, 4), textcoords="offset points", fontsize=8, color=theme["accent"])
    ax.set_xlabel("Precision (1 / SE)", fontsize=10, fontweight="bold")
    ax.set_ylabel("Standardized Effect (y / SE)", fontsize=10, fontweight="bold")
    ax.set_title("Galbraith Radial Heterogeneity Plot", fontsize=11.5, fontweight="bold")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="best", fontsize=8.5)
    return fig


# ---------------- 6. NETWORK META-ANALYSIS (NMA) PLOTS ----------------

def _build_nma_network(nma: dict[str, Any], theme: dict[str, Any]) -> Figure:
    nodes = nma.get("nodes") or []
    edges = nma.get("edges") or []
    n = len(nodes)
    fig = Figure(figsize=(7.2, 6.4), facecolor="white")
    ax = fig.add_axes([0.08, 0.08, 0.84, 0.80], frameon=False)
    ax.set_xlim(-1.60, 1.60)
    ax.set_ylim(-1.54, 1.54)
    ax.set_xticks([]); ax.set_yticks([])

    pos: dict[str, tuple[float, float]] = {}
    for i, nd in enumerate(nodes):
        ang = math.pi / 2.0 - 2.0 * math.pi * i / max(1, n)
        pos[nd["treatment"]] = (math.cos(ang), math.sin(ang))

    max_k = max([e["k"] for e in edges] + [1])
    for e in edges:
        x1, y1 = pos[e["from"]]
        x2, y2 = pos[e["to"]]
        lw = 1.4 + 4.8 * (e["k"] / max_k)
        ax.plot([x1, x2], [y1, y2], color="#64748B", linewidth=lw, alpha=0.72, zorder=1)
        mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
        ax.text(mx, my, str(e["k"]), fontsize=8.5, fontweight="bold", color=theme["neutral"],
                ha="center", va="center", bbox=dict(boxstyle="round,pad=0.18", facecolor="white", edgecolor="#CBD5E1", linewidth=0.7), zorder=2)

    max_n = max([(nd["total_n"] or 0) for nd in nodes] + [1.0])
    for nd in nodes:
        t = nd["treatment"]
        x, y = pos[t]
        sz = 380 + 1300 * ((nd["total_n"] or 0) / max_n)
        col = theme["accent"] if nd["is_ref"] else theme["primary"]
        ax.scatter(x, y, s=sz, color=col, edgecolor="white", linewidth=2.2, zorder=3)
        lx, ly = x * 1.30, y * 1.28
        ha = "left" if x > 0.18 else ("right" if x < -0.18 else "center")
        ax.text(lx, ly, f"{t}\n(N={nd['total_n'] or 'NA'}, P={nd['p_score']:.1f}%)", fontsize=9.0, fontweight="bold", ha=ha, va="center", color=theme["neutral"], zorder=4)

    fig.suptitle(f"Network Evidence Geometry ({nma.get('outcome', '')})", fontsize=11.5, fontweight="bold", y=0.96)
    fig.text(0.08, 0.02, f"Studies = {nma['n_studies']}  |  Treatments = {nma['n_treatments']}  |  I² = {nma['I2_net_percent']:.1f}%  |  Inconsistency p = {format(nma['p_inconsistency'], '.4f') if nma['p_inconsistency'] is not None else 'N/A'}", fontsize=8.8, color="#334155")
    return fig


def _build_nma_forest(nma: dict[str, Any], theme: dict[str, Any]) -> Figure:
    rows = nma.get("forest_vs_ref") or []
    metric = nma.get("metric", "OR")
    ratio = bool(nma.get("ratio", True))
    tr_f = math.log if ratio else (lambda v: float(v))
    ref = nma.get("reference_treatment", "Control")
    n = len(rows)

    fig = Figure(figsize=(9.8, max(3.8, 1.6 + 0.42 * n)), facecolor="white")
    ax = fig.add_axes([0.26, 0.14, 0.45, 0.72])
    ax_r = fig.add_axes([0.72, 0.14, 0.26, 0.72], frameon=False)
    ax_r.set_xticks([]); ax_r.set_yticks([])
    ax.set_ylim(-0.6, n - 0.4)
    ax_r.set_ylim(-0.6, n - 0.4)

    xs = [tr_f(r["lower"]) for r in rows] + [tr_f(r["upper"]) for r in rows] + [0.0]
    pad = max(0.12, (max(xs) - min(xs)) * 0.12)
    ax.set_xlim(min(xs) - pad, max(xs) + pad)
    ax.axvline(0.0, color="#64748B", linestyle="--", linewidth=1.1)

    ys = np.arange(n)[::-1]
    ax.set_yticks(ys)
    ax.set_yticklabels([f"{r['treatment']} vs {ref}" for r in rows], fontsize=9.5, fontweight="bold")
    for y_i, r in zip(ys, rows):
        xm, xl, xu = tr_f(r["estimate"]), tr_f(r["lower"]), tr_f(r["upper"])
        ax.plot([xl, xu], [y_i, y_i], color=theme["primary"], linewidth=1.8)
        ax.plot(xm, y_i, "s", color=theme["accent"], markersize=7.5)
        ax_r.text(0.02, y_i, f"{r['estimate']:.2f} [{r['lower']:.2f}, {r['upper']:.2f}]  |  P={r['p_score']:.1f}%", fontsize=9.0, va="center", color=theme["neutral"])

    ticks, tick_lbls = _nice_effect_ticks(min(xs) - pad * 0.4, max(xs) + pad * 0.4, ratio=ratio, null_x=0.0)
    ax.set_xticks(ticks)
    ax.set_xticklabels(tick_lbls, fontsize=8.8)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.set_xlabel(f"{metric} vs {ref} (Random-Effects NMA)", fontsize=9.8, fontweight="bold")
    fig.suptitle(f"Network Meta-Analysis Forest Plot vs {ref}", fontsize=11.5, fontweight="bold", y=0.97)
    return fig


def _build_nma_sucra(nma: dict[str, Any], theme: dict[str, Any]) -> Figure:
    treatments = nma.get("treatments") or []
    cum = nma.get("cum_rank_probs") or []
    pscores = nma.get("p_scores") or {}
    order = sorted(range(len(treatments)), key=lambda i: pscores.get(treatments[i], 0), reverse=True)
    ranks = np.arange(1, len(treatments) + 1)
    pal = theme["palette"]

    fig = Figure(figsize=(8.0, 5.4), facecolor="white")
    ax = fig.add_axes([0.11, 0.14, 0.60, 0.74])
    for idx_c, i in enumerate(order):
        t = treatments[i]
        col = pal[idx_c % len(pal)]
        ax.plot(ranks, np.array(cum[i]) * 100.0, marker="o", linewidth=2.0, markersize=4.5, color=col, label=f"{t} (P={pscores.get(t, 0):.1f}%)")
    ax.set_xticks(ranks)
    ax.set_ylim(-2, 104)
    ax.set_xlabel("Rank (1 = Best, N = Worst)", fontsize=10, fontweight="bold")
    ax.set_ylabel("Cumulative Probability (%)", fontsize=10, fontweight="bold")
    ax.set_title("Cumulative Ranking Probability Curves (SUCRA / P-score)", fontsize=11.5, fontweight="bold", pad=10)
    ax.grid(color="#E2E8F0", linestyle=":", linewidth=0.8)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="center left", bbox_to_anchor=(1.02, 0.5), fontsize=8.5, frameon=False)
    return fig


def _build_nma_heatmap(nma: dict[str, Any], theme: dict[str, Any]) -> Figure:
    treatments = nma.get("treatments") or []
    league = nma.get("league_table") or []
    pscores = nma.get("p_scores") or {}
    order = sorted(range(len(treatments)), key=lambda i: pscores.get(treatments[i], 0), reverse=True)
    n = len(treatments)
    metric = nma.get("metric", "OR")

    mat = np.zeros((n, n), dtype=float)
    texts = [["" for _ in range(n)] for _ in range(n)]
    for ri, i in enumerate(order):
        for ci, j in enumerate(order):
            cell = league[i][j]
            if ri == ci:
                mat[ri, ci] = 0.0
                texts[ri][ci] = f"{treatments[i]}\n(P={pscores.get(treatments[i], 0):.1f}%)"
            else:
                mat[ri, ci] = float(cell["log_diff"])
                texts[ri][ci] = f"{cell['estimate']:.2f}\n({cell['lower']:.2f}, {cell['upper']:.2f})"

    vmax = max(0.3, float(np.max(np.abs(mat))))
    fig = Figure(figsize=(max(7.2, 1.35 * n), max(5.6, 0.95 * n)), facecolor="white")
    ax = fig.add_axes([0.14, 0.14, 0.76, 0.74])
    cmap = mpl.colors.LinearSegmentedColormap.from_list("nma_div", [theme["primary"], "#F8FAFC", theme["accent"]])
    ax.imshow(mat, cmap=cmap, vmin=-vmax, vmax=vmax, aspect="auto")

    for ri in range(n):
        for ci in range(n):
            val = mat[ri, ci]
            fg = "white" if abs(val) > 0.62 * vmax else "#0F172A"
            ax.text(ci, ri, texts[ri][ci], ha="center", va="center", fontsize=8.0, fontweight="bold" if ri == ci else "normal", color=fg)

    ordered_names = [treatments[i] for i in order]
    ax.set_xticks(range(n))
    ax.set_xticklabels(ordered_names, fontsize=9, rotation=22, ha="right")
    ax.set_yticks(range(n))
    ax.set_yticklabels(ordered_names, fontsize=9)
    fig.suptitle(f"Network League Table Heatmap ({metric} · Row vs Column)", fontsize=11.5, fontweight="bold", y=0.96)
    return fig


def _build_nma_nodesplit(nma: dict[str, Any], theme: dict[str, Any]) -> Figure:
    splits = nma.get("node_splits") or []
    metric = nma.get("metric", "OR")
    ratio = bool(nma.get("ratio", True))
    tr_f = math.log if ratio else (lambda v: float(v))
    if not splits:
        fig = Figure(figsize=(7.0, 3.0), facecolor="white")
        ax = fig.add_axes([0.1, 0.1, 0.8, 0.8], frameon=False)
        ax.set_xticks([]); ax.set_yticks([])
        ax.text(0.5, 0.5, "当前网状结构不存在兼具直接与间接证据的闭合环路，无需节点劈裂", ha="center", va="center", fontsize=10.5)
        return fig

    n = len(splits)
    fig = Figure(figsize=(9.6, max(3.8, 1.7 + 0.56 * n)), facecolor="white")
    ax = fig.add_axes([0.28, 0.14, 0.44, 0.72])
    ax_r = fig.add_axes([0.73, 0.14, 0.25, 0.72], frameon=False)
    ax_r.set_xticks([]); ax_r.set_yticks([])

    vals = [0.0]
    for sp in splits:
        for pair in (sp["direct_ci95"], sp["indirect_ci95"]):
            vals.extend([tr_f(pair[0]), tr_f(pair[1])])
    pad = max(0.15, (max(vals) - min(vals)) * 0.12)
    ax.set_xlim(min(vals) - pad, max(vals) + pad)
    ax.set_ylim(-0.6, n - 0.4)
    ax_r.set_ylim(-0.6, n - 0.4)
    ax.axvline(0.0, color="#94A3B8", linestyle="--", linewidth=1.0)

    ys = np.arange(n)[::-1]
    ax.set_yticks(ys)
    ax.set_yticklabels([sp["comparison"] for sp in splits], fontsize=9.2, fontweight="bold")
    for y_i, sp in zip(ys, splits):
        dm, dl, du = tr_f(sp["direct"]), tr_f(sp["direct_ci95"][0]), tr_f(sp["direct_ci95"][1])
        im, il, iu = tr_f(sp["indirect"]), tr_f(sp["indirect_ci95"][0]), tr_f(sp["indirect_ci95"][1])
        ax.plot([dl, du], [y_i + 0.14, y_i + 0.14], color=theme["primary"], linewidth=1.8, label="Direct" if y_i == ys[0] else "")
        ax.plot(dm, y_i + 0.14, "s", color=theme["primary"], markersize=6)
        ax.plot([il, iu], [y_i - 0.14, y_i - 0.14], color=theme["accent"], linewidth=1.8, linestyle="--", label="Indirect" if y_i == ys[0] else "")
        ax.plot(im, y_i - 0.14, "^", color=theme["accent"], markersize=6)
        ax_r.text(0.02, y_i, f"Dir:{sp['direct']:.2f} | Ind:{sp['indirect']:.2f} | p={sp['p_inconsistency']:.3f}", fontsize=8.5, va="center", color=theme["neutral"])

    ticks = np.linspace(min(vals) - pad * 0.4, max(vals) + pad * 0.4, 5)
    ax.set_xticks(ticks)
    if ratio:
        ax.set_xticklabels([f"{math.exp(t):.2g}" for t in ticks], fontsize=8.8)
    else:
        ax.set_xticklabels([f"{t:.2g}" for t in ticks], fontsize=8.8)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="upper right", fontsize=8.5)
    ax.set_xlabel(f"{metric} (Direct vs Indirect Evidence)", fontsize=9.8, fontweight="bold")
    fig.suptitle("Node-Splitting Local Inconsistency Diagnostics", fontsize=11.5, fontweight="bold", y=0.97)
    return fig


def _build_nma_funnel(nma: dict[str, Any], theme: dict[str, Any]) -> Figure:
    pts = nma.get("funnel_points") or []
    fig = Figure(figsize=(7.4, 5.4), facecolor="white")
    ax = fig.add_axes([0.13, 0.14, 0.81, 0.74])
    xs = [p["centered_effect"] for p in pts]
    ys = [p["se"] for p in pts]
    smax = max(ys) * 1.18 if ys else 1.0
    span = max([abs(x) for x in xs] + [1.96 * smax]) * 1.12
    ax.axvline(0.0, color=theme["primary"], linewidth=1.4)
    ax.plot([0, -1.96 * smax], [0, smax], color="#64748B", linestyle="--", linewidth=1.1)
    ax.plot([0, 1.96 * smax], [0, smax], color="#64748B", linestyle="--", linewidth=1.1)
    comps = sorted({p["comparison"] for p in pts})
    pal = theme["palette"]
    for idx_c, cmp_name in enumerate(comps):
        sub = [p for p in pts if p["comparison"] == cmp_name]
        ax.scatter([p["centered_effect"] for p in sub], [p["se"] for p in sub], s=48, color=pal[idx_c % len(pal)], edgecolor="white", label=cmp_name if idx_c < 8 else None, zorder=4)
    ax.set_xlim(-span, span)
    ax.set_ylim(smax, 0)
    ax.set_xlabel("Effect centered at comparison-specific pooled estimate", fontsize=9.8, fontweight="bold")
    ax.set_ylabel("Standard Error (SE)", fontsize=9.8, fontweight="bold")
    ax.set_title("Comparison-Adjusted Funnel Plot (NMA)", fontsize=11.5, fontweight="bold")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    if comps:
        ax.legend(loc="lower right", fontsize=7.8, framealpha=0.9)
    return fig


def render_figure_bytes(
    fig_id: str,
    pairwise_data: dict[str, Any] | None = None,
    nma_data: dict[str, Any] | None = None,
    fmt: str = "svg",
    theme_name: str = "lancet",
    dpi: int = 600,
) -> bytes:
    """Render any publication-grade figure in SVG, PDF, PNG (600 DPI), or TIFF (LZW 600 DPI)."""
    theme = _theme(theme_name)
    builders = {
        "forest": lambda: _build_forest(pairwise_data or {}, theme),
        "funnel": lambda: _build_funnel(pairwise_data or {}, theme),
        "rob2": lambda: _build_rob2(pairwise_data or {}, theme),
        "sensitivity_loo": lambda: _build_sensitivity_or_cumulative(pairwise_data or {}, theme, "loo"),
        "cumulative": lambda: _build_sensitivity_or_cumulative(pairwise_data or {}, theme, "cum"),
        "metareg": lambda: _build_metareg(pairwise_data or {}, theme),
        "galbraith": lambda: _build_galbraith(pairwise_data or {}, theme),
        "nma_network": lambda: _build_nma_network(nma_data or {}, theme),
        "nma_forest": lambda: _build_nma_forest(nma_data or {}, theme),
        "nma_sucra": lambda: _build_nma_sucra(nma_data or {}, theme),
        "nma_heatmap": lambda: _build_nma_heatmap(nma_data or {}, theme),
        "nma_nodesplit": lambda: _build_nma_nodesplit(nma_data or {}, theme),
        "nma_funnel": lambda: _build_nma_funnel(nma_data or {}, theme),
    }
    if fig_id not in builders:
        raise ValueError(f"未知图表标识：{fig_id}")
    if fig_id.startswith("nma_") and not nma_data:
        raise ValueError("尚未运行网状 Meta 分析 (NMA)")
    if not fig_id.startswith("nma_") and not pairwise_data:
        raise ValueError("尚未运行双臂 Meta 统计分析")
    fig = builders[fig_id]()
    return _export_fig(fig, fmt=fmt, dpi=dpi)
