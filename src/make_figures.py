"""Render the three audit figures to docs/figures/ from the exported processed tables.

  billing_delay_cliff.png     churn % and customer count by billing-delay day (0-30)
  interaction_heatmap.png     churn % by delay band x support band x usage < 6
  threshold_pr_tradeoff.png   precision vs recall, and share of customers flagged, per rule

Run from the repo root (after build_tables.py):  python src/make_figures.py
Static light-mode images: white surface, text in ink colours only, one axis per panel.
"""

from __future__ import annotations

import logging

import matplotlib

matplotlib.use("Agg")
logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)  # fallback-font chatter
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, to_rgb  # noqa: E402
from matplotlib.patches import FancyBboxPatch, Rectangle  # noqa: E402

import config as cfg  # noqa: E402

# ---------------------------------------------------------------- palette (light mode)
SURFACE = "#ffffff"
INK = "#191919"
INK_2 = "#666666"
GRID = "#e7e7e7"
BASELINE = "#c2c2c2"
NEUTRAL_MARK = "#a8a8a8"
SERIES = ["#257de0", "#f47230", "#00b894"]  # categorical slots 1-3 (validated all-pairs)
BLUE_RAMP = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
DPI = 150
SOURCE = "Source: IIT Guwahati Strategy Storm 2025, Round 2 case dataset. n = 16,093."

plt.rcParams.update({
    "font.family": ["Segoe UI", "DejaVu Sans"],
    "font.size": 9.5,
    "axes.edgecolor": BASELINE,
    "axes.labelcolor": INK_2,
    "axes.titlecolor": INK,
    "xtick.color": INK_2,
    "ytick.color": INK_2,
    "figure.facecolor": SURFACE,
    "axes.facecolor": SURFACE,
    "savefig.facecolor": SURFACE,
})


def _style_axis(ax, grid_axis: str = "y") -> None:
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(BASELINE)
    ax.spines["bottom"].set_linewidth(1)
    ax.tick_params(length=0)
    ax.grid(axis=grid_axis, color=GRID, linewidth=0.8, linestyle="-")
    ax.set_axisbelow(True)


def _px_per_data(ax) -> tuple[float, float]:
    """Pixels per data unit along x and y (axes position and limits must be final)."""
    fig = ax.figure
    bbox = ax.get_position()
    w_px = bbox.width * fig.get_figwidth() * fig.dpi
    h_px = bbox.height * fig.get_figheight() * fig.dpi
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    return abs(w_px / (x1 - x0)), abs(h_px / (y1 - y0))  # abs: axes may be inverted


def rounded_bar(ax, pos: float, length: float, thickness: float, color: str,
                horizontal: bool = False, radius_px: float = 4.0) -> None:
    """Bar from a zero baseline with a 4px rounded data-end and a square baseline end."""
    if length <= 0:
        return
    xpp, ypp = _px_per_data(ax)
    # FancyBboxPatch rounds in x units and scales the y radius by mutation_aspect, so
    # rounding_size = r px in x units and aspect = xpp / ypp give circular r-px corners.
    r_x, r_y = radius_px / xpp, radius_px / ypp
    if horizontal:
        x, y, w, h, r_len = 0, pos - thickness / 2, length, thickness, r_x
    else:
        x, y, w, h, r_len = pos - thickness / 2, 0, thickness, length, r_y
    if length <= r_len * 1.5:
        ax.add_patch(Rectangle((x, y), w, h, facecolor=color, edgecolor="none", zorder=3))
        return
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r_x}",
                                mutation_aspect=xpp / ypp,
                                facecolor=color, edgecolor="none", zorder=3))
    if horizontal:  # square off the baseline (left) end
        ax.add_patch(Rectangle((x, y), w - r_len, h, facecolor=color, edgecolor="none", zorder=3))
    else:          # square off the baseline (bottom) end
        ax.add_patch(Rectangle((x, y), w, h - r_len, facecolor=color, edgecolor="none", zorder=3))


def _ref_line_v(ax, x: float, label: str, y_text: float) -> None:
    ax.axvline(x, color=INK_2, linewidth=1.1, linestyle=(0, (4, 3)), zorder=4)
    ax.text(x + 0.25, y_text, label, color=INK_2, fontsize=8.5, va="top", ha="left", zorder=5)


def _footer(fig, text: str = SOURCE) -> None:
    fig.text(0.06, 0.015, text, color=INK_2, fontsize=7.5, ha="left", va="bottom")


# ------------------------------------------------------------------------ figure 1
def billing_delay_cliff() -> None:
    prof = pd.read_csv(cfg.AUDIT_DIR / "step_profile.csv")
    d = prof[prof["column"] == "BillingDelay"].sort_values("value")
    days, rate, n = d["value"].to_numpy(), d["churn_rate_pct"].to_numpy(), d["customers"].to_numpy()

    fig = plt.figure(figsize=(10, 6.6), dpi=DPI)
    top = fig.add_axes([0.07, 0.40, 0.90, 0.44])
    bot = fig.add_axes([0.07, 0.10, 0.90, 0.20], sharex=top)
    for ax in (top, bot):
        _style_axis(ax)
        ax.set_xlim(-0.7, 30.7)
    top.set_ylim(0, 100)
    bot.set_ylim(0, max(n) * 1.25)
    for x, v in zip(days, rate):
        rounded_bar(top, x, v, 0.5, SERIES[0])
    for x, v in zip(days, n):
        rounded_bar(bot, x, v, 0.5, NEUTRAL_MARK)

    top.set_ylabel("Churn rate (%)")
    bot.set_ylabel("Customers")
    bot.set_xlabel("Billing delay (days)")
    bot.set_xticks(range(0, 31, 1))
    bot.tick_params(axis="x", labelsize=8)
    plt.setp(top.get_xticklabels(), visible=False)
    top.set_yticks(range(0, 101, 20))

    _ref_line_v(top, cfg.INITIAL_DELAY_THRESHOLD + 0.5, "Initial rule: > 10 days", 97)
    _ref_line_v(top, cfg.DELAY_CLIFF + 0.5, "Step: 15 → 16 days", 97)
    _ref_line_v(bot, cfg.DELAY_CLIFF + 0.5, "", 0)
    i15, i16 = int(np.where(days == 15)[0][0]), int(np.where(days == 16)[0][0])
    for i in (i15, i16):
        top.text(days[i], rate[i] + 2, f"{rate[i]:.1f}%", ha="center", va="bottom",
                 color=INK, fontsize=8.5, fontweight="semibold", zorder=6,
                 bbox=dict(facecolor=SURFACE, edgecolor="none", pad=1.5))
        bot.text(days[i], n[i] + max(n) * 0.03, f"{n[i]:,}", ha="center", va="bottom",
                 color=INK, fontsize=8)
    low = 100 * d.loc[d["value"] <= 15, "churned"].sum() / d.loc[d["value"] <= 15, "customers"].sum()
    high = 100 * d.loc[d["value"] >= 16, "churned"].sum() / d.loc[d["value"] >= 16, "customers"].sum()

    fig.text(0.07, 0.955, "Churn jumps between day 15 and day 16 of billing delay, not at day 10",
             fontsize=13, fontweight="semibold", color=INK, ha="left", va="top")
    fig.text(0.07, 0.91,
             f"Days 0-15: {low:.1f}% churn. Days 16-30: {high:.1f}% churn.\nRow counts also step up "
             f"at day 16 ({n[i15]:,} → {n[i16]:,} customers).",
             fontsize=9.5, color=INK_2, ha="left", va="top")
    _footer(fig)
    fig.savefig(cfg.FIGURES_DIR / "billing_delay_cliff.png", dpi=DPI)
    plt.close(fig)


# ------------------------------------------------------------------------ figure 2
def interaction_heatmap() -> None:
    im = pd.read_csv(cfg.PROCESSED_DIR / "interaction_matrix.csv")
    delay_order = [b[2] for b in cfg.DELAY_BANDS]
    cols = [("0-4", 0), ("0-4", 1), ("5-10", 0), ("5-10", 1)]
    col_labels = ["Support 0-4\nUsage ≥ 6", "Support 0-4\nUsage < 6",
                  "Support 5-10\nUsage ≥ 6", "Support 5-10\nUsage < 6"]
    cmap = LinearSegmentedColormap.from_list("blue_seq", BLUE_RAMP)
    lookup = im.set_index(["delay_band", "support_band", "low_usage_flag"])

    fig = plt.figure(figsize=(9, 6.2), dpi=DPI)
    ax = fig.add_axes([0.14, 0.12, 0.70, 0.66])
    cax = fig.add_axes([0.87, 0.12, 0.022, 0.66])
    ax.set_xlim(0, len(cols))
    ax.set_ylim(len(delay_order), 0)
    gap = 0.03  # ~2px surface gap between cells
    for r, band in enumerate(delay_order):
        for c, key in enumerate(cols):
            row = lookup.loc[(band, key[0], key[1])]
            rate, n = float(row["churn_rate_pct"]), int(row["customers"])
            color = cmap(rate / 100)
            ax.add_patch(Rectangle((c + gap, r + gap), 1 - 2 * gap, 1 - 2 * gap,
                                   facecolor=color, edgecolor="none"))
            lum = np.dot(to_rgb(color), [0.2126, 0.7152, 0.0722])
            txt = SURFACE if lum < 0.5 else "#0b0b0b"
            ax.text(c + 0.5, r + 0.45, f"{rate:.1f}%", ha="center", va="center",
                    fontsize=12, fontweight="semibold", color=txt)
            ax.text(c + 0.5, r + 0.68, f"n = {n:,}", ha="center", va="center",
                    fontsize=8, color=txt)
    ax.set_xticks(np.arange(len(cols)) + 0.5, col_labels)
    ax.set_yticks(np.arange(len(delay_order)) + 0.5, [f"Delay {b}" for b in delay_order])
    ax.xaxis.tick_top()
    ax.tick_params(length=0)
    for s in ax.spines.values():
        s.set_visible(False)

    grad = np.linspace(0, 100, 256).reshape(-1, 1)
    cax.imshow(grad, aspect="auto", cmap=cmap, origin="lower", extent=[0, 1, 0, 100])
    cax.set_xticks([])
    cax.yaxis.tick_right()
    cax.set_yticks(range(0, 101, 25))
    cax.tick_params(length=0)
    for s in cax.spines.values():
        s.set_visible(False)
    cax.set_title("Churn\nrate (%)", fontsize=8.5, color=INK_2, loc="left", pad=6)

    fig.text(0.04, 0.965, "Below the 15-day cliff, every churner has usage < 6",
             fontsize=13, fontweight="semibold", color=INK, ha="left", va="top")
    fig.text(0.04, 0.925,
             "Churn rate by billing-delay band, support-call band and low usage (ServiceUsageRate < 6 of 30). "
             "Tenure ≥ 24 splits several cells\nfurther into exact 0% / 100% cells "
             "(see data/processed/audit/grid_cells.csv).",
             fontsize=9, color=INK_2, ha="left", va="top")
    _footer(fig)
    fig.savefig(cfg.FIGURES_DIR / "interaction_heatmap.png", dpi=DPI)
    plt.close(fig)


# ------------------------------------------------------------------------ figure 3
def _short(rule: str) -> str:
    return (rule.replace("BillingDelay BETWEEN 11 AND 15", "Delay 11-15")
            .replace("BillingDelay", "Delay").replace("ServiceUsageRate", "Usage")
            .replace("SupportCalls", "Support").replace("<=", "≤").replace(">=", "≥"))


FAMILY_ORDER = ["Initial rule", "Churn-jump rule", "False-positive zone"]
LABEL_OFFSETS = {  # (dx, dy) in points, hand-set so numbers clear neighbouring dots
    "d10_or_u_le6": (6, -11), "d10_or_u_lt6": (6, 1), "d_gt15_or_u_lt6": (6, -3),
    "d_gt10": (-10, 5), "d_gt15": (-10, 5), "t_gt20": (6, -8), "t_ge24": (-13, -7),
    "s_ge5": (-13, 2), "d10_and_u_le6": (6, -9), "d10_and_u_lt6": (6, 3),
}


def threshold_pr_tradeoff() -> None:
    ts = pd.read_csv(cfg.PROCESSED_DIR / "threshold_summary.csv")
    ts = ts.sort_values("flagged_pct", ascending=False).reset_index(drop=True)
    ts["num"] = np.arange(1, len(ts) + 1)
    color = {fam: SERIES[i] for i, fam in enumerate(FAMILY_ORDER)}
    first = ts.iloc[0]
    base_rate = 100 * (first["tp"] + first["fn"]) / (first["tp"] + first["fp"] + first["fn"] + first["tn"])
    by_id = ts.set_index("rule_id")
    n10, n15 = int(by_id.loc["d10_or_u_lt6", "num"]), int(by_id.loc["d_gt15_or_u_lt6", "num"])
    extra = int(by_id.loc["d10_or_u_lt6", "flagged"] - by_id.loc["d_gt15_or_u_lt6", "flagged"])
    extra_churn = int(by_id.loc["d10_or_u_lt6", "tp"] - by_id.loc["d_gt15_or_u_lt6", "tp"])

    fig = plt.figure(figsize=(12, 6.4), dpi=DPI)
    sc = fig.add_axes([0.06, 0.12, 0.36, 0.70])
    br = fig.add_axes([0.66, 0.12, 0.30, 0.70])

    _style_axis(sc, grid_axis="both")
    sc.set_xlim(0, 108)
    sc.set_ylim(0, 100)
    sc.axhline(base_rate, color=INK_2, linewidth=1.1, linestyle=(0, (4, 3)), zorder=2)
    sc.text(2, base_rate + 1.5, f"Base churn rate {base_rate:.2f}% (flag everyone)",
            color=INK_2, fontsize=8, va="bottom")
    for _, r in ts.iterrows():
        sc.scatter(100 * r["recall"], 100 * r["precision"], s=55, color=color[r["family"]],
                   edgecolor=SURFACE, linewidth=1.2, zorder=4)
        dx, dy = LABEL_OFFSETS.get(r["rule_id"], (6, 2))
        sc.annotate(str(r["num"]), (100 * r["recall"], 100 * r["precision"]),
                    xytext=(dx, dy), textcoords="offset points", fontsize=8.5, color=INK, zorder=5)
    sc.set_xlabel("Recall: share of churners flagged (%)")
    sc.set_ylabel("Precision: churn rate among flagged (%)")
    sc.set_xticks(range(0, 101, 20))

    _style_axis(br, grid_axis="x")
    n_rules = len(ts)
    br.set_xlim(0, 100)
    br.set_ylim(n_rules - 0.5, -0.5)
    for i, r in ts.iterrows():
        rounded_bar(br, i, r["flagged_pct"], 0.46, color[r["family"]], horizontal=True)
        br.text(r["flagged_pct"] + 1.2, i, f"{r['flagged_pct']:.1f}%", va="center",
                fontsize=8, color=INK)
    br.set_yticks(range(n_rules), [f"{r.num}  {_short(r.rule)}" for r in ts.itertuples()],
                  fontsize=8.2)
    br.tick_params(axis="y", colors=INK)
    br.set_xlabel("Customers flagged (% of 16,093)")

    handles = [plt.Line2D([], [], marker="o", linestyle="", markersize=7, color=color[f],
                          markeredgecolor=SURFACE) for f in FAMILY_ORDER]
    fig.legend(handles, FAMILY_ORDER, loc="upper left", bbox_to_anchor=(0.06, 0.875), ncol=3,
               frameon=False, fontsize=8.5, labelcolor=INK, handletextpad=0.3, columnspacing=1.2)
    fig.text(0.06, 0.97, "Paired with usage < 6, a 15-day cut keeps 100% recall and flags "
             f"{extra:,} fewer customers than a 10-day cut",
             fontsize=13, fontweight="semibold", color=INK, ha="left", va="top")
    fig.text(0.06, 0.925,
             f"Each numbered dot is one flagging rule (key on the right). Rule {n10} "
             f"(Delay > 10 OR Usage < 6) and rule {n15} (Delay > 15 OR Usage < 6) both catch every "
             f"churner;\nthe {extra:,} customers that only rule {n10} flags (delay 11-15 days, "
             f"usage ≥ 6) include {extra_churn} churners.",
             fontsize=9, color=INK_2, ha="left", va="top")
    _footer(fig)
    fig.savefig(cfg.FIGURES_DIR / "threshold_pr_tradeoff.png", dpi=DPI)
    plt.close(fig)


def main() -> None:
    cfg.FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    billing_delay_cliff()
    interaction_heatmap()
    threshold_pr_tradeoff()
    for name in ("billing_delay_cliff", "interaction_heatmap", "threshold_pr_tradeoff"):
        print(f"wrote {(cfg.FIGURES_DIR / f'{name}.png').relative_to(cfg.ROOT)}")


if __name__ == "__main__":
    main()
