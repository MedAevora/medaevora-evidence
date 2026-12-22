"""All plots consume the immutable run, never the last open project's data."""

import io
import math
import threading
import warnings
import numpy as np
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib import font_manager, rc_context
from matplotlib.patches import FancyBboxPatch, Polygon
from matplotlib.ticker import FuncFormatter, LogLocator, MaxNLocator, NullFormatter
from scipy.special import expit
from scipy.stats import chi2
from ..v9.pub_figures import THEMES
from .statistics.analysis import RATIO, estimates

LOCK = threading.RLock()
AVAILABLE_FONTS = {font.name for font in font_manager.fontManager.ttflist}
FIGURE_FONTS = [
    name
    for name in (
        "DejaVu Sans",
        "Arial Unicode MS",
        "Microsoft YaHei",
        "Noto Sans CJK SC",
        "PingFang SC",
    )
    if name in AVAILABLE_FONTS
]
FORMATS = {
    "pdf": "application/pdf",
    "svg": "image/svg+xml",
    "png": "image/png",
    "tiff": "image/tiff",
}


def catalog(result):
    return (
        base_catalog(result)
        + [k for k in ("flow", "appraisal") if result.get(k)]
        + (["regression"] if result.get("covariates") else [])
        + (["scenarios"] if scenario_points(result) else [])
    )


def base_catalog(result):
    m = result["spec"]["metric"]
    if m == "DTA":
        return ["paired"] + (["sroc"] if "summary" in result else [])
    if result.get("edges"):
        return ["network", "forest", "league", "ranking"] + (
            ["split"] if result["splits"] else []
        )
    out = ["forest"]
    if result.get("loo"):
        out.append("sensitivity")
    if result.get("subgroups"):
        out.append("subgroups")
    if len(result["points"]) >= 10 and all("vi" in p for p in result["points"]):
        out.append("funnel")
    return out


def scenario_points(result):
    scenarios = [s for s in result.get("scenarios", []) if s["status"] == "estimated"]
    if not scenarios:
        return []
    primary = estimates(result)
    if len(primary) > 6:
        return []  # The complete comparison table handles larger networks.
    points = []
    for point in primary:
        component = point["component"]
        prefix = component + " · " if len(primary) > 1 else ""
        points.append(
            dict(point, label=prefix + f"Primary (k={result['k']})", primary=True)
        )
        for scenario in scenarios:
            contrast = next(
                (p for p in scenario["estimates"] if p["component"] == component), None
            )
            if contrast:
                label = prefix + f"{scenario['name']} (k={scenario['k']})"
                points.append(dict(contrast, label=label))
    return points if len(points) > len(primary) else []


ZH_FIGURE_TEXT = {
    "Study": "研究",
    "Weight": "权重",
    "Pooled": "合并效应",
    "95% prediction interval": "95% 预测区间",
    "Estimate  [95% CI]": "估计值 [95% 置信区间]",
    "Study selection": "研究筛选",
    "Sensitivity analyses": "敏感性分析",
    "Sensitivity": "敏感度",
    "Specificity": "特异度",
    "Standard error": "标准误",
    "Studies": "研究",
    "95% confidence": "95% 置信区域",
    "95% prediction": "95% 预测区域",
    "Conditional SROC": "条件 SROC",
    "1 − Specificity": "1 − 特异度",
    "Row vs column · ": "行相对列 · ",
    "Records identified": "识别的题录",
    "Duplicate records": "重复题录",
    "Records screened": "筛选的题录",
    "Records excluded": "排除的题录",
    "Reports sought": "尝试获取的报告",
    "Not retrieved": "未获取的报告",
    "Full texts retrieved": "获得全文的报告",
    "Reports excluded": "全文排除的报告",
    "Reports included": "纳入的报告",
    "Studies included": "纳入的研究",
    "Imported / incomplete search history": "导入资料或检索记录不完整",
    "Study selection · recorded sources": "研究筛选 · 已登记来源",
    "+ Low    ! Some concerns    − High    ? Other / missing": "+ 低风险    ! 有疑虑    − 高风险    ? 其他或缺失",
}


def text_label(text, locale):
    return ZH_FIGURE_TEXT.get(text, text) if locale == "zh-CN" else text


def forest(
    ax,
    points,
    pooled,
    title,
    ratio,
    primary,
    accent,
    dec,
    relative=True,
    prediction=None,
    locale="en-US",
    full_bleed=True,
):
    def number(v):
        if v and round(v, dec) == 0:
            return f"{v:.2g}"
        return f"{v:.{dec}f}"

    values = list(points)
    has_weights = any(item.get("weight") is not None for item in values)
    pos = ax.get_position()
    if full_bleed:
        band_left = (0.025 - pos.x0) / pos.width
        band_right = (0.975 - pos.x0) / pos.width
        est_x = 1.0 + 0.022 / pos.width
        weight_x = (0.962 - pos.x0) / pos.width
    else:
        band_left = -0.34
        band_right = 1.66
        est_x = 1.05
        weight_x = 1.62

    if pooled:
        values.append(dict(pooled, label=text_label("Pooled", locale)))

    # Validate bounds before computing shared plot extents.
    validated = []
    for i, item in enumerate(values):
        x, l, h = [item[k] for k in ("estimate", "lo", "hi")]
        if (
            not all(math.isfinite(v) for v in (x, l, h))
            or not l <= x <= h
            or (ratio and l <= 0)
        ):
            raise ValueError("区间校验失败")
        validated.append((i, item, x, l, h))

    total_rows = len(values) + (1 if prediction else 0)
    ax.set_yticks(range(total_rows))
    for i, item in enumerate(values):
        is_pooled = bool(pooled and i == len(points))
        if is_pooled:
            ax.plot(
                [band_left, band_right],
                [i - 0.52, i - 0.52],
                color="#94a3b8",
                lw=0.85,
                transform=ax.get_yaxis_transform(),
                clip_on=False,
                zorder=1,
            )
            ax.axhspan(
                i - 0.48,
                i + (0.48 if not prediction else 1.48),
                xmin=band_left,
                xmax=band_right,
                color="#f1f5f9",
                zorder=0,
                clip_on=False,
            )
        elif i % 2 == 1:
            ax.axhspan(
                i - 0.48,
                i + 0.48,
                xmin=band_left,
                xmax=band_right,
                color="#f8fafc",
                zorder=0,
                clip_on=False,
            )

    if pooled and math.isfinite(pooled["estimate"]):
        ax.axvline(
            pooled["estimate"],
            ls=":",
            color=accent,
            lw=1.0,
            alpha=0.55,
            zorder=1,
        )
    if relative:
        ax.axvline(1 if ratio else 0, ls="--", color="#64748b", lw=1.0, zorder=1)

    for i, item, x, l, h in validated:
        is_pooled = bool(pooled and i == len(points))
        is_primary = bool(item.get("primary") or is_pooled)
        if is_primary:
            ax.add_patch(
                Polygon(
                    [(l, i), (x, i - 0.32), (h, i), (x, i + 0.32)],
                    facecolor=accent,
                    edgecolor=accent,
                    lw=0.9,
                    zorder=4,
                )
            )
        else:
            ax.plot(
                [l, h],
                [i, i],
                lw=1.45,
                color=primary,
                solid_capstyle="round",
                zorder=3,
            )
            size = 28 + min(item.get("weight", 4) * 5.0, 155)
            ax.scatter(
                [x],
                [i],
                s=size,
                marker="s",
                facecolor=primary,
                edgecolor="#ffffff",
                linewidths=0.8,
                zorder=4,
            )
        ax.text(
            est_x,
            i,
            f"{number(x)}  [{number(l)}, {number(h)}]",
            ha="left",
            va="center",
            transform=ax.get_yaxis_transform(),
            weight="bold" if is_primary else "normal",
            color="#0f172a" if is_primary else "#1e293b",
        )
        if has_weights:
            w_val = 100.0 if is_pooled else item.get("weight")
            if w_val is not None and math.isfinite(w_val):
                ax.text(
                    weight_x,
                    i,
                    f"{w_val:.1f}%",
                    ha="right",
                    va="center",
                    transform=ax.get_yaxis_transform(),
                    weight="bold" if is_primary else "normal",
                    color="#0f172a" if is_primary else "#475569",
                )

    labels = [v["label"] for v in values]
    if prediction:
        l, h = prediction
        if not all(math.isfinite(v) for v in prediction) or l > h or (ratio and l <= 0):
            raise ValueError("预测区间校验失败")
        i = len(labels)
        ax.plot(
            [l, h],
            [i, i],
            lw=1.5,
            color=accent,
            linestyle=(0, (3.2, 2.0)),
            marker="|",
            markersize=7,
            zorder=3,
        )
        ax.text(
            est_x,
            i,
            f"[{number(l)}, {number(h)}]",
            ha="left",
            va="center",
            transform=ax.get_yaxis_transform(),
            color="#334155",
        )
        labels.append(text_label("95% prediction interval", locale))

    if ratio:
        ax.set_xscale("log")
    ax.set_yticks(range(len(labels)), labels)
    for idx, tick in enumerate(ax.get_yticklabels()):
        is_pooled_tick = bool(pooled and idx == len(points))
        tick.set_fontweight("bold" if is_pooled_tick else "normal")
        tick.set_color("#0f172a" if is_pooled_tick else "#334155")
    ax.set_ylim(total_rows - 0.35, -0.78)
    ax.tick_params(axis="y", length=0, pad=10)
    ax.tick_params(axis="x", colors="#475569", length=3.5, width=0.8)
    axis_label = (
        f"{title}  (log scale)"
        if ratio and locale != "zh-CN"
        else (f"{title}（对数尺度）" if ratio else title)
    )
    ax.set_xlabel(axis_label, labelpad=7, color="#334155", weight="bold")
    ax.margins(x=0.10)
    if ratio:
        lower, upper = ax.get_xlim()
        span = math.log10(upper) - math.log10(lower)
        locator = LogLocator(subs=(1, 2, 5) if span <= 2 else (1,), numticks=7)
        if (
            sum(lower <= tick <= upper for tick in locator.tick_values(lower, upper))
            < 2
        ):
            locator = MaxNLocator(nbins=4)
        ax.xaxis.set_major_locator(locator)
        ax.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:.3g}"))
        ax.xaxis.set_minor_formatter(NullFormatter())
    ax.spines[["left", "right", "top"]].set_visible(False)
    ax.spines["bottom"].set_color("#94a3b8")
    ax.spines["bottom"].set_linewidth(0.85)

    # Column header rule and aligned labels.
    header_y = 1.035
    ax.plot(
        [band_left, band_right],
        [1.005, 1.005],
        color="#334155",
        lw=0.95,
        transform=ax.transAxes,
        clip_on=False,
    )
    ax.text(
        band_left + 0.015 if full_bleed else -0.02,
        header_y,
        text_label("Study", locale),
        ha="left" if full_bleed else "right",
        va="bottom",
        transform=ax.transAxes,
        weight="bold",
        color="#0f172a",
    )
    ax.text(
        est_x,
        header_y,
        text_label("Estimate  [95% CI]", locale),
        ha="left",
        va="bottom",
        transform=ax.transAxes,
        weight="bold",
        color="#0f172a",
    )
    if has_weights:
        ax.text(
            weight_x,
            header_y,
            text_label("Weight", locale),
            ha="right",
            va="bottom",
            transform=ax.transAxes,
            weight="bold",
            color="#0f172a",
        )
    ax.grid(axis="x", color="#e2e8f0", lw=0.6, zorder=0)


def make(r, kind, opt):
    locale = opt.get("locale", "en-US")

    def tr(text):
        return text_label(text, locale)

    s = r["spec"]
    m = s["metric"]
    points = r["points"]
    theme = THEMES[opt.get("theme", "lancet")]
    primary, accent = theme["primary"], theme["accent"]
    dec = int(opt.get("decimals", 3))
    if not 1 <= dec <= 6:
        raise ValueError("小数位数须为 1–6")
    width = float(opt.get("width", 180)) / 25.4
    if not 3.1 <= width <= 13:
        raise ValueError("宽度须为 80–330 mm")
    title = opt.get("title") or s.get("outcome") or m
    h = (
        max(3.8, 2.05 + 0.34 * (len(points) + 1))
        if kind in ("forest", "paired", "sensitivity", "subgroups", "split")
        else max(4, width * 0.75)
    )
    is_single_forest = kind in ("forest", "sensitivity", "subgroups", "scenarios", "split")
    if is_single_forest:
        width = max(width, 9.2)
    if kind == "paired":
        width = max(width, 11.5)
    if kind == "flow":
        width = max(width, 6)
        h = 7.3
        title = opt.get("title") or tr("Study selection")
    if kind == "appraisal":
        width = max(width, 8)
        h = max(4, 2 + len(r["appraisal"]) * 0.31)
        title = opt.get("title") or s["tool"]
    if kind == "split":
        h = max(4, 2.1 + len(r["splits"]) * 0.62)
    if kind == "forest" and r.get("prediction_HK"):
        h += 0.34
    if kind == "scenarios":
        comparison_points = scenario_points(r)
        h = max(3.8, 2.15 + 0.38 * len(comparison_points))
        title = opt.get("title") or f"{title} · {tr('Sensitivity analyses')}"
    fig = Figure(
        figsize=(width, h),
        layout=None if (is_single_forest or kind == "paired") else "constrained",
        facecolor="white",
    )
    if not is_single_forest and kind != "paired":
        fig.get_layout_engine().set(rect=(0, 0.02, 1, 0.91))
    fig.suptitle(title, weight="bold", fontsize=12.5, color="#0f172a", y=0.965)
    if kind in ("flow", "appraisal") and opt.get("caption"):
        fig.supxlabel(opt["caption"], fontsize=8, color="#475569")
    if kind == "flow":
        flow_figure(fig, r, locale)
        return fig
    if kind == "appraisal":
        appraisal_figure(fig, r, locale)
        return fig
    heterogeneity = ""
    if kind == "forest" and r.get("i2") is not None:
        heterogeneity = f"I² = {r['i2']:.1f}%"
        if r.get("tau2") is not None:
            heterogeneity += f"  ·  τ² = {r['tau2']:.3f}"
    fig.supxlabel(
        "  ·  ".join(
            x
            for x in [
                s["timepoint"],
                s["unit"],
                r["method"],
                f"k = {r['k']}",
                heterogeneity,
                opt.get("caption"),
            ]
            if x
        ),
        fontsize=8,
        color="#475569",
    )
    ratio = m in RATIO
    if kind == "paired":
        for i, (x0, col, label) in enumerate(
            [(0.095, "sens", "Sensitivity"), (0.575, "spec", "Specificity")]
        ):
            ax = fig.add_axes([x0, 0.12, 0.235, 0.72])
            forest(
                ax,
                [dict(p[col], label=p["label"]) for p in points],
                r["summary"][i] if r.get("summary") else None,
                tr(label),
                False,
                primary,
                accent,
                dec,
                False,
                locale=locale,
                full_bleed=False,
            )
            ax.set_xlim(0, 1.01)
        return fig
    if is_single_forest:
        show_weights = kind in ("forest",) and any(
            item.get("weight") is not None for item in points
        )
        max_label = max((len(str(p.get("label", ""))) for p in points), default=12)
        left_margin = min(0.32, max(0.18, 0.08 + max_label * 0.0085))
        right_margin = 0.675 if show_weights else 0.74
        ax = fig.add_axes([left_margin, 0.16, right_margin - left_margin, 0.68])
    else:
        ax = fig.subplots()
    if kind == "scenarios":
        forest(
            ax,
            comparison_points,
            None,
            m,
            ratio,
            primary,
            accent,
            dec,
            m not in ("MEAN", "PROP", "PROP_IV", "RATE", "SURV", "CINDEX", "DTA"),
            locale=locale,
        )
        if m in ("SURV", "CINDEX", "DTA", "PROP"):
            ax.set_xlim(0, 1.01)
    elif kind in ("forest", "sensitivity", "subgroups"):
        pooled = r if "estimate" in r else None
        if kind == "sensitivity":
            points = [dict(p, label="− " + p["study"]) for p in r["loo"]]
        elif kind == "subgroups":
            points = [
                dict(p, label=p["group"] + " (k=" + str(p["k"]) + ")")
                for p in r["subgroups"]
            ]
        label = m + (" vs " + s["reference"] if s["route"] == "B" else "")
        forest(
            ax,
            points,
            pooled,
            label,
            ratio,
            primary,
            accent,
            dec,
            m not in ("MEAN", "PROP", "PROP_IV", "RATE", "SURV", "CINDEX"),
            prediction=r.get("prediction_HK") if kind == "forest" else None,
            locale=locale,
        )
    elif kind == "regression":
        reg = r["regression"]
        x = np.array([r["covariates"][p["label"]] for p in points])
        y = np.array([p["yi"] for p in points])
        ax.scatter(
            x,
            y,
            s=[24 + min(p.get("weight", 2) * 5.0, 180) for p in points],
            facecolor=primary,
            edgecolor="#ffffff",
            linewidths=0.85,
            alpha=0.82,
            zorder=3,
        )
        b0, b1 = [v["estimate"] for v in reg["coefficients"]]
        grid = np.linspace(min(x), max(x), 120)
        ax.plot(
            grid,
            b0 + b1 * (grid - reg["moderator_center"]),
            color=accent,
            lw=2.0,
            zorder=4,
        )
        ax.spines[["top", "right"]].set_visible(False)
        ax.spines[["left", "bottom"]].set_color("#94a3b8")
        ax.spines[["left", "bottom"]].set_linewidth(0.85)
        ax.tick_params(colors="#475569", length=3.5, width=0.8)
        ax.grid(color="#e2e8f0", lw=0.6, zorder=0)
        ax.set_xlabel(s["moderator"], labelpad=6, color="#334155", weight="bold")
        ax.set_ylabel(("ln " if ratio else "") + m, labelpad=6, color="#334155", weight="bold")
    elif kind == "funnel":
        x = np.array([p["yi"] for p in points])
        se = np.sqrt([p["vi"] for p in points])
        mu = float(np.average(x, weights=1 / se**2))
        se_max = float(se.max()) * 1.08
        ax.add_patch(
            Polygon(
                [
                    (mu, 0),
                    (mu - 1.96 * se_max, se_max),
                    (mu + 1.96 * se_max, se_max),
                ],
                facecolor="#f1f5f9",
                edgecolor="none",
                alpha=0.9,
                zorder=0,
            )
        )
        ax.axvline(mu, color="#475569", ls=":", lw=1.0, zorder=1)
        for sign in (-1, 1):
            ax.plot(
                [mu, mu + sign * 1.96 * se_max],
                [0, se_max],
                color=accent,
                ls="--",
                lw=1.15,
                alpha=0.85,
                zorder=2,
            )
        ax.scatter(
            x,
            se,
            s=46,
            facecolor=primary,
            edgecolor="#ffffff",
            linewidths=0.85,
            alpha=0.9,
            zorder=4,
        )
        ax.spines[["top", "right"]].set_visible(False)
        ax.spines[["left", "bottom"]].set_color("#94a3b8")
        ax.spines[["left", "bottom"]].set_linewidth(0.85)
        ax.tick_params(colors="#475569", length=3.5, width=0.8)
        ax.grid(axis="y", color="#e2e8f0", lw=0.6, zorder=0)
        ax.set_ylim(se_max, 0)
        ax.set_xlabel(("ln " if ratio else "") + m, labelpad=6, color="#334155", weight="bold")
        ax.set_ylabel(tr("Standard error"), labelpad=6, color="#334155", weight="bold")
    elif kind == "sroc":
        ax.plot([0, 1], [0, 1], color="#cbd5e1", ls=":", lw=0.95, zorder=0)
        ax.scatter(
            [1 - p["spec"]["estimate"] for p in points],
            [p["sens"]["estimate"] for p in points],
            s=44,
            facecolor=primary,
            edgecolor="#ffffff",
            linewidths=0.85,
            alpha=0.88,
            zorder=3,
            label=tr("Studies"),
        )
        b = np.array(r["mean"])
        cv = np.array(r["cov"])
        re = np.array(r["between"])
        angle = np.linspace(0, 2 * np.pi, 240)
        for v, style, label, fill_alpha in [
            (cv, "-", "95% confidence", 0.10),
            (cv + re, "--", "95% prediction", 0.0),
        ]:
            coords = expit(
                b[:, None]
                + np.linalg.cholesky(v)
                @ np.array([np.cos(angle), np.sin(angle)])
                * math.sqrt(chi2.ppf(0.95, 2))
            )
            if fill_alpha:
                ax.fill(
                    1 - coords[1],
                    coords[0],
                    color=accent,
                    alpha=fill_alpha,
                    zorder=1,
                )
            ax.plot(
                1 - coords[1],
                coords[0],
                color=accent,
                ls=style,
                lw=1.45 if style == "-" else 1.25,
                zorder=2,
                label=tr(label),
            )
        grid = np.linspace(-6, 6, 220)
        ax.plot(
            expit(grid),
            expit(b[0] - re[0, 1] / re[1, 1] * (grid + b[1])),
            color=primary,
            lw=2.0,
            zorder=2,
            label=tr("Conditional SROC"),
        )
        ax.scatter(
            1 - expit(b[1]),
            expit(b[0]),
            marker="D",
            s=82,
            facecolor=accent,
            edgecolor="#ffffff",
            linewidths=0.9,
            zorder=5,
        )
        ax.spines[["top", "right"]].set_visible(False)
        ax.spines[["left", "bottom"]].set_color("#94a3b8")
        ax.spines[["left", "bottom"]].set_linewidth(0.85)
        ax.tick_params(colors="#475569", length=3.5, width=0.8)
        ax.grid(color="#e2e8f0", lw=0.6, zorder=0)
        ax.set(
            xlim=(0, 1.01),
            ylim=(0, 1.01),
            aspect="equal",
        )
        ax.set_xlabel(tr("1 − Specificity"), labelpad=6, color="#334155", weight="bold")
        ax.set_ylabel(tr("Sensitivity"), labelpad=6, color="#334155", weight="bold")
        ax.legend(
            fontsize=7.5,
            frameon=True,
            facecolor="white",
            edgecolor="#e2e8f0",
            framealpha=0.95,
            loc="lower right",
        )
    elif kind == "network":
        labels = [p["label"] for p in r["ranks"]]
        positions = {
            name: np.array([math.cos(a), math.sin(a)])
            for name, a in zip(
                labels, np.linspace(0, 2 * math.pi, len(labels), endpoint=False)
            )
        }
        node_totals = {name: 0 for name in labels}
        for edge in r["edges"]:
            count = len(edge["studies"])
            node_totals[edge["a"]] = node_totals.get(edge["a"], 0) + count
            node_totals[edge["b"]] = node_totals.get(edge["b"], 0) + count
            u, v = positions[edge["a"]], positions[edge["b"]]
            ax.plot(
                *zip(u, v),
                lw=1.3 + math.sqrt(count) * 1.45,
                c="#94a3b8",
                alpha=0.72,
                solid_capstyle="round",
                zorder=1,
            )
            ax.text(
                *((u + v) / 2),
                str(count),
                ha="center",
                va="center",
                fontsize=7.5,
                weight="bold",
                color="#334155",
                zorder=2,
                bbox=dict(
                    boxstyle="round,pad=0.24",
                    facecolor="white",
                    edgecolor="#cbd5e1",
                    lw=0.7,
                ),
            )
        for name, xy in positions.items():
            is_ref = name == s["reference"]
            ax.scatter(
                *xy,
                facecolor=accent if is_ref else primary,
                edgecolor="#ffffff",
                linewidths=1.8,
                s=360 + min(node_totals.get(name, 0) * 28, 360),
                zorder=3,
            )
            ha = "left" if xy[0] > 0.2 else ("right" if xy[0] < -0.2 else "center")
            va = "bottom" if xy[1] > 0.55 else ("top" if xy[1] < -0.55 else "center")
            ax.text(
                *(1.22 * xy),
                name,
                ha=ha,
                va=va,
                weight="bold" if is_ref else "normal",
                color="#0f172a",
                fontsize=9,
            )
        ax.set(aspect="equal", xlim=(-1.65, 1.65), ylim=(-1.55, 1.55))
        ax.axis("off")
    elif kind == "ranking":
        items = sorted(r["ranks"], key=lambda p: p["score"])
        ys = np.arange(len(items))
        scores = [p["score"] for p in items]
        ax.barh(ys, [1.0] * len(items), height=0.58, color="#f1f5f9", zorder=0)
        ax.barh(
            ys,
            scores,
            height=0.58,
            color=primary,
            alpha=0.92,
            edgecolor="none",
            zorder=2,
        )
        for y_pos, score in zip(ys, scores):
            ax.text(
                1.025,
                y_pos,
                f"{score:.3f}",
                va="center",
                ha="left",
                fontsize=8.2,
                weight="bold",
                color="#0f172a",
            )
        ax.set_yticks(ys, [p["label"] for p in items])
        ax.tick_params(axis="y", length=0, pad=8, colors="#1e293b")
        ax.tick_params(axis="x", colors="#475569", length=3.5, width=0.8)
        ax.set_xlim(0, 1.13)
        ax.set_xticks([0, 0.2, 0.4, 0.6, 0.8, 1.0])
        ax.set_xlabel("P-score", labelpad=6, color="#334155", weight="bold")
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.spines["bottom"].set_color("#94a3b8")
        ax.spines["bottom"].set_linewidth(0.85)
        ax.grid(axis="x", color="#e2e8f0", lw=0.6, zorder=1)
    elif kind == "league":
        names = [p["label"] for p in r["ranks"]]
        n = len(names)
        mat = np.zeros((n, n))
        labels_grid = [[""] * n for _ in range(n)]
        for v in r["league"]:
            i, j = names.index(v["row"]), names.index(v["col"])
            mat[i, j] = math.log(v["estimate"]) if ratio else v["estimate"]
            labels_grid[i][j] = "—" if i == j else f"{v['estimate']:.{dec}f}"
        bound = float(np.max(np.abs(mat))) or 1.0
        ax.imshow(mat, cmap="RdBu_r", alpha=0.45, vmin=-bound, vmax=bound, zorder=1)
        for i in range(n):
            ax.add_patch(
                Polygon(
                    [(i - 0.5, i - 0.5), (i + 0.5, i - 0.5), (i + 0.5, i + 0.5), (i - 0.5, i + 0.5)],
                    facecolor="#f1f5f9",
                    edgecolor="none",
                    zorder=2,
                )
            )
            for j in range(n):
                ax.text(
                    j,
                    i,
                    names[i] if i == j else labels_grid[i][j],
                    ha="center",
                    va="center",
                    weight="bold" if i == j else "normal",
                    color="#0f172a",
                    fontsize=8,
                    zorder=3,
                )
        ax.set_xticks(np.arange(-0.5, n, 1), minor=True)
        ax.set_yticks(np.arange(-0.5, n, 1), minor=True)
        ax.grid(which="minor", color="white", lw=2.0, zorder=4)
        ax.tick_params(which="minor", bottom=False, left=False)
        ax.set_xticks(range(n), names, rotation=28, ha="right")
        ax.set_yticks(range(n), names)
        ax.tick_params(length=0, pad=6, colors="#334155")
        ax.spines[:].set_visible(False)
        ax.set_xlabel(tr("Row vs column · ") + m, labelpad=8, color="#334155", weight="bold")
    elif kind == "split":
        items = []
        for v in r["splits"]:
            for key in ("direct", "indirect"):
                items.append(
                    dict(
                        label=v["label"] + " " + key,
                        estimate=v[key],
                        lo=v[key[0] + "lo"],
                        hi=v[key[0] + "hi"],
                    )
                )
        forest(ax, items, None, m, ratio, primary, accent, dec)
    return fig


def render(result, kind, fmt="svg", dpi=600, **options):
    if fmt not in FORMATS or dpi not in (300, 600, 1200) or kind not in catalog(result):
        raise ValueError("该图形或导出参数不适用")
    if not 5 <= float(options.get("size", 8)) <= 24:
        raise ValueError("字号应在 5–24 pt 之间")
    with (
        LOCK,
        rc_context(
            {
                "font.size": float(options.get("size", 8)),
                "font.family": FIGURE_FONTS,
                "text.parse_math": False,
                "svg.fonttype": "none",
                "pdf.fonttype": 42,
            }
        ),
        warnings.catch_warnings(),
    ):
        warnings.filterwarnings("error", message="Glyph .* missing.*")
        warnings.filterwarnings("error", message="constrained_layout not applied.*")
        fig = make(result, kind, options)
        FigureCanvasAgg(fig)
        if (
            fmt in ("png", "tiff")
            and math.prod(fig.get_size_inches()) * dpi**2 > 95_000_000
        ):
            raise ValueError("位图像素过多，请降低 DPI 或导出矢量图")
        out = io.BytesIO()
        try:
            fig.savefig(
                out,
                format=fmt,
                dpi=dpi,
                **(
                    {"pil_kwargs": {"compression": "tiff_lzw"}} if fmt == "tiff" else {}
                ),
            )
        except Warning as exc:
            raise ValueError("图形检查失败，请调整尺寸或字体。" + str(exc)) from None
        finally:
            fig.clear()
        return out.getvalue()


def supplemental(p, t, result):
    """Project-level figures require explicit review evidence, independent of the chosen model."""
    from .store import counts

    data = {**result}
    if p["reports"]:
        data["flow"] = counts(p)
        data["flow_partial"] = (
            p["entry"] != "question"
            or not p["searches"]
            or any(x["status"] != "complete" for x in p["searches"])
        )
    if any(
        k not in ("依据与原文定位", "工具版本") and v
        for item in t["appraisal"].values()
        for k, v in item.items()
    ):
        data["appraisal"] = t["appraisal"]
    if result.get("regression"):
        data["covariates"] = {
            r["study_id"]: float(r["moderator"])
            for r in t["rows"]
            if r.get("moderator") not in (None, "")
        }
    return data


def flow_figure(fig, data, locale="en-US"):
    c = data["flow"]
    ax = fig.subplots()
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    items = [
        ("Records identified", c["identified"], "Duplicate records", c["duplicates"]),
        ("Records screened", c["screened"], "Records excluded", c["excluded"]),
        ("Reports sought", c["sought"], "Not retrieved", c["missing"]),
        (
            "Full texts retrieved",
            c["retrieved"],
            "Reports excluded",
            c["excluded_full"],
        ),
        ("Reports included", c["included_reports"], "Studies included", c["studies"]),
    ]
    for i, (l, x, r, y) in enumerate(items):
        top = 0.89 - i * 0.19
        is_final = i == 4
        if i:
            ax.annotate(
                "",
                (0.27, top + 0.068),
                (0.27, top + 0.122),
                arrowprops=dict(arrowstyle="-|>", color="#64748b", lw=1.35, mutation_scale=12),
            )
        ax.annotate(
            "",
            (0.555, top),
            (0.478, top),
            arrowprops=dict(arrowstyle="-|>", color="#94a3b8", lw=1.25, mutation_scale=11),
        )
        for col_idx, (pos, text, num) in enumerate([(0.27, l, x), (0.76, r, y)]):
            if is_final:
                face, edge = "#ecfdf5", "#059669"
            elif col_idx == 0:
                face, edge = "#f0f7fc", "#0369a1"
            else:
                face, edge = "#f8fafc", "#94a3b8"
            ax.add_patch(
                FancyBboxPatch(
                    (pos - 0.192, top - 0.052),
                    0.384,
                    0.104,
                    boxstyle="round,pad=0.006,rounding_size=0.016",
                    facecolor=face,
                    edgecolor=edge,
                    lw=1.25,
                )
            )
            ax.text(
                pos,
                top + 0.017,
                text_label(text, locale),
                ha="center",
                va="center",
                weight="bold",
                color="#0f172a",
                fontsize=8.8,
            )
            ax.text(
                pos,
                top - 0.021,
                f"n = {num}",
                ha="center",
                va="center",
                color="#065f46" if is_final else ("#075985" if col_idx == 0 else "#475569"),
                fontsize=8.5,
                weight="bold" if is_final else "normal",
            )
    ax.plot([0.08, 0.92], [0.052, 0.052], color="#e2e8f0", lw=0.8)
    ax.text(
        0.5,
        0.02,
        text_label(
            "Imported / incomplete search history"
            if data["flow_partial"]
            else "Study selection · recorded sources",
            locale,
        ),
        ha="center",
        color="#64748b",
        fontsize=8,
    )


def appraisal_figure(fig, data, locale="en-US"):
    ax = fig.subplots()
    items = data["appraisal"]
    columns = sorted(
        set(
            k
            for domains in items.values()
            for k in domains
            if k not in ("依据与原文定位", "工具版本")
        )
    )
    nrows = len(items)
    ncols = len(columns)
    for i in range(nrows):
        if i % 2 == 1:
            ax.axhspan(i - 0.5, i + 0.5, color="#f8fafc", zorder=0)
    ax.set_xticks(range(ncols), columns, rotation=28, ha="right")
    ax.set_yticks(range(nrows), list(items))
    ax.set(xlim=(-0.6, ncols - 0.4), ylim=(nrows - 0.4, -0.6))
    ax.tick_params(length=0, pad=7, colors="#334155")
    ax.grid(color="#e2e8f0", lw=0.6, zorder=1)
    ax.spines[:].set_visible(False)
    for i, row in enumerate(items.values()):
        for j, d in enumerate(columns):
            text = str(row.get(d, "")).strip().lower()
            color, sign = (
                ("#94a3b8", "?")
                if text
                not in {
                    "低",
                    "低风险",
                    "low",
                    "高",
                    "高风险",
                    "high",
                    "some concerns",
                    "有疑虑",
                }
                else (
                    ("#059669", "+")
                    if text in ("low", "低", "低风险")
                    else ("#dc2626", "−")
                    if text in ("high", "高", "高风险")
                    else ("#d97706", "!")
                )
            )
            ax.scatter(
                j,
                i,
                facecolor=color,
                edgecolor="#ffffff",
                linewidths=1.0,
                s=255,
                zorder=3,
            )
            ax.text(
                j,
                i,
                sign,
                ha="center",
                va="center",
                weight="bold",
                color="white",
                fontsize=9,
                zorder=4,
            )
    ax.set_xlabel(
        text_label("+ Low    ! Some concerns    − High    ? Other / missing", locale),
        labelpad=9,
        color="#475569",
        fontsize=8,
    )
