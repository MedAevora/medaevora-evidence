"""All plots consume the immutable run, never the last open project's data."""

import io
import math
import threading
import warnings
import numpy as np
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib import font_manager, rc_context
from matplotlib.patches import Polygon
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
        band_left = -0.36
        band_right = 1.48 if has_weights else 1.38
        est_x = 1.04
        weight_x = 1.44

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
        width = max(width, 10)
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
        layout=None if is_single_forest else "constrained",
        facecolor="white",
    )
    fig.suptitle(title, weight="bold", fontsize=12.5, color="#0f172a", y=0.965 if is_single_forest else 0.98)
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
        for i, (ax, col, label) in enumerate(
            zip(fig.subplots(1, 2), ["sens", "spec"], ["Sensitivity", "Specificity"])
        ):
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
        ax.scatter(
            x,
            [p["yi"] for p in points],
            s=[6 + 3 * p.get("weight", 1) for p in points],
            color=primary,
            alpha=0.7,
        )
        b0, b1 = [v["estimate"] for v in reg["coefficients"]]
        grid = np.linspace(min(x), max(x))
        ax.plot(grid, b0 + b1 * (grid - reg["moderator_center"]), color=accent)
        ax.set(xlabel=s["moderator"], ylabel=("ln " if ratio else "") + m)
    elif kind == "funnel":
        x = np.array([p["yi"] for p in points])
        se = np.sqrt([p["vi"] for p in points])
        mu = np.average(x, weights=1 / se**2)
        ax.scatter(x, se, c=primary)
        for sign in (-1, 1):
            ax.plot(
                [mu, mu + sign * 1.96 * se.max()], [0, se.max()], color=accent, ls="--"
            )
        ax.set(xlabel=("ln " if ratio else "") + m, ylabel=tr("Standard error"))
        ax.invert_yaxis()
    elif kind == "sroc":
        ax.scatter(
            [1 - p["spec"]["estimate"] for p in points],
            [p["sens"]["estimate"] for p in points],
            c=primary,
            label=tr("Studies"),
        )
        b = np.array(r["mean"])
        cv = np.array(r["cov"])
        re = np.array(r["between"])
        angle = np.linspace(0, 2 * np.pi, 220)
        for v, style, label in [
            (cv, "-", "95% confidence"),
            (cv + re, "--", "95% prediction"),
        ]:
            coords = expit(
                b[:, None]
                + np.linalg.cholesky(v)
                @ np.array([np.cos(angle), np.sin(angle)])
                * math.sqrt(chi2.ppf(0.95, 2))
            )
            ax.plot(1 - coords[1], coords[0], color=accent, ls=style, label=tr(label))
        grid = np.linspace(-6, 6, 200)
        ax.plot(
            expit(grid),
            expit(b[0] - re[0, 1] / re[1, 1] * (grid + b[1])),
            color=primary,
            label=tr("Conditional SROC"),
        )
        ax.scatter(1 - expit(b[1]), expit(b[0]), marker="D", s=70, c=accent)
        ax.set(
            xlabel=tr("1 − Specificity"),
            ylabel=tr("Sensitivity"),
            xlim=(0, 1),
            ylim=(0, 1),
            aspect="equal",
        )
        ax.legend(fontsize=7)
    elif kind == "network":
        labels = [p["label"] for p in r["ranks"]]
        positions = {
            name: np.array([math.cos(a), math.sin(a)])
            for name, a in zip(
                labels, np.linspace(0, 2 * math.pi, len(labels), endpoint=False)
            )
        }
        for edge in r["edges"]:
            u, v = positions[edge["a"]], positions[edge["b"]]
            ax.plot(
                *zip(u, v),
                lw=1 + math.sqrt(len(edge["studies"])),
                c="#b1c2cc",
                zorder=0,
            )
            ax.text(
                *((u + v) / 2),
                str(len(edge["studies"])),
                ha="center",
                va="center",
                backgroundcolor="white",
            )
        for name, xy in positions.items():
            ax.scatter(*xy, color=accent if name == s["reference"] else primary, s=275)
            ax.text(*(1.24 * xy), name, ha="center", va="center")
        ax.set(aspect="equal", xlim=(-1.55, 1.55), ylim=(-1.55, 1.55))
        ax.axis("off")
    elif kind == "ranking":
        items = sorted(r["ranks"], key=lambda p: p["score"])
        ax.barh([p["label"] for p in items], [p["score"] for p in items], color=primary)
        ax.set(xlim=(0, 1), xlabel="P-score")
    elif kind == "league":
        names = [p["label"] for p in r["ranks"]]
        mat = np.zeros((len(names), len(names)))
        for v in r["league"]:
            i, j = names.index(v["row"]), names.index(v["col"])
            mat[i, j] = math.log(v["estimate"]) if ratio else v["estimate"]
            ax.text(
                j,
                i,
                ("—" if i == j else f"{v['estimate']:.{dec}f}"),
                ha="center",
                va="center",
            )
        ax.imshow(mat, cmap="RdBu_r", alpha=0.42)
        ax.set_xticks(range(len(names)), names, rotation=35, ha="right")
        ax.set_yticks(range(len(names)), names)
        ax.set_xlabel(tr("Row vs column · ") + m)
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
        top = 0.91 - i * 0.193
        if i:
            ax.annotate(
                "",
                (0.27, top + 0.063),
                (0.27, top + 0.13),
                arrowprops=dict(arrowstyle="->", color="#839493"),
            )
        ax.annotate(
            "",
            (0.6, top),
            (0.48, top),
            arrowprops=dict(arrowstyle="->", color="#839493"),
        )
        for pos, text, num in [(0.27, l, x), (0.77, r, y)]:
            ax.add_patch(
                Polygon(
                    [
                        (pos - 0.2, top - 0.056),
                        (pos + 0.2, top - 0.056),
                        (pos + 0.2, top + 0.056),
                        (pos - 0.2, top + 0.056),
                    ],
                    facecolor="#eaf5ef" if i == 4 else "#f1f5f7",
                    edgecolor="#6d9489",
                )
            )
            ax.text(
                pos,
                top,
                f"{text_label(text, locale)}\n(n = {num})",
                ha="center",
                va="center",
            )
    ax.text(
        0.5,
        0.012,
        text_label(
            "Imported / incomplete search history"
            if data["flow_partial"]
            else "Study selection · recorded sources",
            locale,
        ),
        ha="center",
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
    ax.set_xticks(range(len(columns)), columns, rotation=30, ha="right")
    ax.set_yticks(range(len(items)), list(items))
    ax.set(xlim=(-0.6, len(columns) - 0.4), ylim=(len(items) - 0.4, -0.6))
    for i, row in enumerate(items.values()):
        for j, d in enumerate(columns):
            text = str(row.get(d, "")).strip().lower()
            color, sign = (
                ("#95a5ac", "?")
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
                    ("#09715e", "+")
                    if text in ("low", "低", "低风险")
                    else ("#b74739", "−")
                    if text in ("high", "高", "高风险")
                    else ("#bd8000", "!")
                )
            )
            ax.scatter(j, i, color=color, s=190)
            ax.text(j, i, sign, ha="center", va="center", weight="bold", color="white")
    ax.set_xlabel(
        text_label("+ Low    ! Some concerns    − High    ? Other / missing", locale)
    )
