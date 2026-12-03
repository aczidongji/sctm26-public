#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate 13 high-resolution (300 DPI) McKinsey Deep Sea Blue x Apple charts.

Strict Color Rules:
- >=95% Pure McKinsey Blue System:
  - NAVY (#051C2C): highest-level ink, dark canvas, hero series
  - BLUE (#0052A3): primary bars, lines, active focus series
  - MID_BLUE (#3B7DDD): secondary tier & comparison series
  - STEEL (#5C7085): axes, subtle labels
  - LINE (#D8E4F0): gridlines & fine hairlines
  - ICE (#EDF3F9) / ICE_PALE (#F4F8FC): light fills & soft bands
  - MUTED_SERIES (#CBD5E1): non-core series dimmed uniformly
- <5% Unique Gold Accent:
  - GOLD (#C8821B) on white/light charts (1-2 key focal items max)
  - GOLD_DARK (#E5A93C) on #051C2C dark cover/charts

Zero decorative English; strict opponent anonymization (F1-F8); all data assertions intact.
"""
from __future__ import annotations

import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

import matplotlib as mpl
import matplotlib.font_manager as fm
import matplotlib.patches as mpatches
import matplotlib.path as mpath
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from analyze_opponents import load_all  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent / "charts"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# Locked McKinsey Deep Sea Blue + <5% Gold Palette
NAVY = "#051C2C"
BLUE = "#0052A3"
MID_BLUE = "#3B7DDD"
SOFT_BLUE = "#B9D3EE"
STEEL = "#5C7085"
LINE = "#D8E4F0"
ICE = "#EDF3F9"
ICE_PALE = "#F4F8FC"
MUTED_SERIES = "#CBD5E1"
WHITE = "#FFFFFF"
GOLD = "#C8821B"
GOLD_DARK = "#E5A93C"

# Dark cover subtle blues
DARK_MUTED = "#2B4C65"
DARK_GRID = "#193850"
DARK_LABEL = "#8BA3B8"

FORBIDDEN_NAMES = []  # 已在公开仓库脱敏

# Strict anonymous mapping for Final 8 (ordered by semifinal rank F1..F8)
FINAL8_META = [
    ("ID423918822", "F1", "均衡爬坡型", 3, 1, 90.0),
    ("ID305282516", "F2", "高报告驱动型", 38, 2, 92.5),
    ("ID380600321", "F3", "均衡报告型", 29, 3, 91.5),
    ("ID751193903", "F4", "锐刺押注型", 1, 4, 85.5),
    ("ID711504137", "我方 (F5)", "稳态纪律型", 6, 5, 87.5),
    ("ID886530171", "F6", "极高报告逆袭型", 68, 6, 93.0),
    ("ID417568481", "F7", "叙事突围型", 43, 7, 91.0),
    ("ID244382186", "F8", "模型强/纪律短板", 19, 8, 88.0),
]


def setup_mpl():
    families = {f.name for f in fm.fontManager.ttflist}
    preferred = [
        "PingFang SC", "SF Pro Display", "Hiragino Sans GB",
        "Noto Sans CJK SC", "Helvetica Neue", "DejaVu Sans",
    ]
    resolved = [f for f in preferred if f in families]
    if "Noto Sans CJK SC" in families and "Noto Sans CJK SC" not in resolved:
        resolved.append("Noto Sans CJK SC")
    if not resolved:
        resolved = ["Droid Sans Fallback", "DejaVu Sans"]
    elif "DejaVu Sans" not in resolved:
        resolved.append("DejaVu Sans")

    mpl.rcParams.update({
        "text.usetex": False,
        "font.family": resolved,
        "font.sans-serif": resolved,
        "axes.unicode_minus": False,
        "text.color": NAVY,
        "axes.labelcolor": NAVY,
        "axes.edgecolor": "#B8C9DA",
        "axes.linewidth": 1.3,
        "xtick.color": STEEL,
        "ytick.color": STEEL,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "figure.autolayout": False,
    })


def style_light_ax(ax, grid_axis=None, grid_alpha=0.30):
    ax.set_facecolor("none")
    if grid_axis:
        ax.grid(axis=grid_axis, color=LINE, linewidth=0.65, alpha=grid_alpha)
        ax.set_axisbelow(True)
    else:
        ax.grid(False)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#B8C9DA")
        ax.spines[s].set_linewidth(1.35)
    ax.tick_params(colors=STEEL, length=4.5, width=1.1)


def point_shrink_b(s, pad=1.8):
    """Return shrinkB (points) so annotation arrowhead cleanly touches point outer edge."""
    return math.sqrt(s / math.pi) + pad


def draw_rounded_vbar(ax, x_center, y0, h, width, color, r_frac=0.18, zorder=3, label=None):
    """Draw a vertical bar flat at y0 (axis end) and micro-rounded at y0 + h (free end)."""
    if h == 0:
        return None
    x0_lim, x1_lim = ax.get_xlim()
    y0_lim, y1_lim = ax.get_ylim()
    pos = ax.get_position()
    fw, fh = ax.figure.get_size_inches()
    ax_w = max(pos.width * fw, 1e-6)
    ax_h = max(pos.height * fh, 1e-6)

    rx = width * r_frac
    r_in = rx * ax_w / max(abs(x1_lim - x0_lim), 1e-9)
    ry = min(r_in * abs(y1_lim - y0_lim) / ax_h, abs(h) * 0.42)

    xl = x_center - width / 2.0
    xr = x_center + width / 2.0
    y1 = y0 + h
    sign = 1.0 if h >= 0 else -1.0
    yi = y1 - sign * ry

    verts = [
        (xl, y0),
        (xr, y0),
        (xr, yi),
        (xr, y1),
        (xr - rx, y1),
        (xl + rx, y1),
        (xl, y1),
        (xl, yi),
        (xl, y0),
    ]
    codes = [
        mpath.Path.MOVETO,
        mpath.Path.LINETO,
        mpath.Path.LINETO,
        mpath.Path.CURVE3,
        mpath.Path.CURVE3,
        mpath.Path.LINETO,
        mpath.Path.CURVE3,
        mpath.Path.CURVE3,
        mpath.Path.CLOSEPOLY,
    ]
    patch = mpatches.PathPatch(
        mpath.Path(verts, codes),
        facecolor=color,
        edgecolor="none",
        zorder=zorder,
        label=label,
    )
    ax.add_patch(patch)
    return patch


def draw_rounded_hbar(ax, y_center, x0, w, height, color, r_frac=0.18, zorder=3, round_right=True, label=None):
    """Draw a horizontal bar flat at x0 (axis end) and micro-rounded at x0 + w (free end)."""
    if w <= 0:
        return None
    yb = y_center - height / 2.0
    yt = y_center + height / 2.0
    x_end = x0 + w

    if not round_right:
        patch = mpatches.Rectangle((x0, yb), w, height, facecolor=color, edgecolor="none", zorder=zorder, label=label)
        ax.add_patch(patch)
        return patch

    x0_lim, x1_lim = ax.get_xlim()
    y0_lim, y1_lim = ax.get_ylim()
    pos = ax.get_position()
    fw, fh = ax.figure.get_size_inches()
    ax_w = max(pos.width * fw, 1e-6)
    ax_h = max(pos.height * fh, 1e-6)

    ry = height * r_frac
    r_in = ry * ax_h / max(abs(y1_lim - y0_lim), 1e-9)
    rx = min(r_in * abs(x1_lim - x0_lim) / ax_w, abs(w) * 0.42)

    verts = [
        (x0, yb),
        (x_end - rx, yb),
        (x_end, yb),
        (x_end, yb + ry),
        (x_end, yt - ry),
        (x_end, yt),
        (x_end - rx, yt),
        (x0, yt),
        (x0, yb),
    ]
    codes = [
        mpath.Path.MOVETO,
        mpath.Path.LINETO,
        mpath.Path.CURVE3,
        mpath.Path.CURVE3,
        mpath.Path.LINETO,
        mpath.Path.CURVE3,
        mpath.Path.CURVE3,
        mpath.Path.LINETO,
        mpath.Path.CLOSEPOLY,
    ]
    patch = mpatches.PathPatch(
        mpath.Path(verts, codes),
        facecolor=color,
        edgecolor="none",
        zorder=zorder,
        label=label,
    )
    ax.add_patch(patch)
    return patch


def save_chart(fig, name, transparent=True, dpi=300):
    for t in fig.findobj(mpl.text.Text):
        txt = t.get_text() or ""
        for fn in FORBIDDEN_NAMES:
            assert fn not in txt, f"Forbidden name {fn} leaked in {name}: {txt}"
    out = OUT_DIR / f"{name}.png"
    fig.savefig(out, dpi=dpi, transparent=transparent, bbox_inches="tight", pad_inches=0.06)
    plt.close(fig)
    print(f"  [OK] {out.name}")


def make_chart_01_cover_art(facts, traj_df):
    """Dark editorial cover art: pure blue lines + gilded gold highlight for our team & 11/04 shock."""
    settle_raw = facts["selfscore"]["settle_seq"]
    prices = [float(x) for x in re.findall(r"\*\*([0-9.]+)\*\*", settle_raw)]
    assert len(prices) == 20, f"Expected 20 prices, got {len(prices)}"

    fig = plt.figure(figsize=(5.82, 6.42))
    gs = fig.add_gridspec(2, 1, height_ratios=[1.10, 1.04], hspace=0.16)

    ax1 = fig.add_subplot(gs[0])
    ax1.set_facecolor("none")
    dates = traj_df["表日期"].drop_duplicates().tolist()
    assert len(dates) == 19
    x_idx = np.arange(len(dates))

    for tid, code, _, _, _, _ in FINAL8_META:
        sub = traj_df[traj_df["团队ID"] == tid].copy()
        ranks = []
        for d in dates:
            row = sub[sub["表日期"] == d]
            if len(row) == 0:
                ranks.append(np.nan)
            else:
                ov = row["官方综合排名"].values[0]
                rv = row["重建名次(全405)"].values[0]
                ranks.append(float(ov) if pd.notna(ov) else float(rv))
        y = np.sqrt(np.clip(ranks, 1, 200))
        if "我方" in code:
            ax1.plot(x_idx, y, color=GOLD_DARK, lw=3.8, zorder=5)
            ax1.scatter([x_idx[-1]], [y[-1]], color=GOLD_DARK, s=100, zorder=6)
        elif code in ("F4", "F1"):
            ax1.plot(x_idx, y, color=MID_BLUE, lw=2.2, alpha=0.90 if code == "F4" else 0.65, zorder=4)
        else:
            ax1.plot(x_idx, y, color=DARK_MUTED, lw=1.5, alpha=0.78, zorder=2)

    ax1.axvline(9.5, color=DARK_LABEL, ls="--", lw=1.3, alpha=0.70)
    ax1.set_ylim(np.sqrt(210), 0.7)
    ax1.set_xlim(-0.3, 18.8)
    ax1.set_xticks([])
    ax1.set_yticks([])
    for s in ax1.spines.values():
        s.set_visible(False)
    ax1.text(0.0, 0.88, "决赛 8 强排名演化 · 19 期榜单", color=DARK_LABEL, fontsize=11.8, fontweight="bold", va="bottom")
    ax1.text(9.80, np.sqrt(180), "官方发布期 →", color=DARK_LABEL, fontsize=11.5, fontweight="bold")
    ax1.annotate(
        "我方 261 队",
        xy=(18, y_our := np.sqrt(6)),
        xytext=(17.3, np.sqrt(36)),
        color=GOLD_DARK,
        fontsize=12.2,
        fontweight="bold",
        ha="right",
        va="center",
        bbox=dict(boxstyle="round,pad=0.32", facecolor=NAVY, edgecolor=GOLD_DARK, lw=1.4, alpha=0.98),
        arrowprops=dict(arrowstyle="-|>,head_length=0.45,head_width=0.28", color=GOLD_DARK, lw=2.0,
                        shrinkA=3, shrinkB=point_shrink_b(100, 1.5)),
        zorder=10,
    )

    ax2 = fig.add_subplot(gs[1])
    ax2.set_facecolor("none")
    xp = np.arange(len(prices))
    ax2.fill_between(xp, prices, min(prices) - 4, color=MID_BLUE, alpha=0.20)
    ax2.plot(xp, prices, color=MID_BLUE, lw=3.2, zorder=4)
    ax2.scatter([14, 17, 19], [prices[14], prices[17], prices[19]],
                color=[MID_BLUE, GOLD_DARK, WHITE], s=[64, 90, 72], zorder=5)
    ax2.text(14.3, prices[14] + 3.5, f"10/30  ${prices[14]:.2f}", color=DARK_LABEL, fontsize=11.8, fontweight="bold", ha="right", va="center")
    ax2.annotate(f"11/04 急跌 ${prices[17]:.2f}", xy=(17, prices[17]), xytext=(10.5, 91.5),
                 color=GOLD_DARK, fontsize=12.0, fontweight="bold", ha="center",
                 arrowprops=dict(arrowstyle="-|>,head_length=0.45,head_width=0.28", color=GOLD_DARK, lw=2.0,
                                 shrinkA=3, shrinkB=point_shrink_b(90, 1.5)),
                 zorder=10)
    ax2.text(19, prices[19] + 2.6, f"${prices[19]:.2f}", color=WHITE, fontsize=11.8, ha="right", fontweight="bold")
    ax2.set_ylim(87, 132)
    ax2.set_xlim(-0.4, 19.6)
    ax2.set_xticks([])
    ax2.set_yticks([])
    for s in ax2.spines.values():
        s.set_visible(False)
    ax2.text(0.0, 127.8, "布伦特原油结算价（美元/桶）· 10/12 – 11/06", color=DARK_LABEL, fontsize=11.8, fontweight="bold")

    save_chart(fig, "chart_01_cover_art", transparent=True)


def make_chart_02_d_minus_4(tbl_df):
    off = tbl_df[tbl_df["口径"] == "官方"].copy()
    assert len(off) == 9
    D = off["记分日数"].astype(int).values
    min_ok = off["入榜最少天数"].astype(int).values
    max_na = off["NA侧最大天数"].astype(int).values
    ceil80 = np.array([math.ceil(0.8 * d) for d in D])
    assert all(min_ok == D - 4) and all(max_na == D - 5)

    fig, ax = plt.subplots(figsize=(6.4, 4.45))
    style_light_ax(ax, grid_axis="y", grid_alpha=0.30)
    x = np.arange(len(D))
    ax.plot(x, ceil80, ls="--", lw=2.3, color=STEEL, marker="s", ms=6.2, label="字面 80% 线")
    ax.plot(x, min_ok, lw=3.6, color=BLUE, marker="o", ms=8.5, label="实测入榜门槛 (D−4)")
    ax.plot(x, max_na, ls=":", lw=2.2, color=MUTED_SERIES, marker="^", ms=6.5, label="实测未入榜 (D−5)")
    ax.fill_between(x, max_na, min_ok, color=ICE, alpha=0.85)

    for i in range(len(D)):
        if i in (0, 2, 4, 6):
            ax.text(
                x[i], min_ok[i], f"{min_ok[i]}",
                ha="center", va="center", fontsize=12.0, color=BLUE, fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.22", facecolor=WHITE, edgecolor=BLUE, lw=1.2),
                zorder=7,
            )
        elif i == 8:
            ax.text(x[i] + 0.30, min_ok[i], f"{min_ok[i]}", ha="left", va="center",
                    fontsize=13.5, color=GOLD, fontweight="bold", zorder=7)
        if i in (0, 3):
            ax.text(x[i], ceil80[i] + 0.66, f"{ceil80[i]}", ha="center", va="bottom", fontsize=11.8, fontweight="bold", color=STEEL)
        if i in (0, 8):
            ax.text(x[i], max_na[i] - 0.66, f"{max_na[i]}", ha="center", va="top", fontsize=11.8, fontweight="bold", color=STEEL)

    ax.scatter([8], [16], s=260, facecolors="none", edgecolors=GOLD, linewidths=2.8, zorder=6)
    ax.annotate("仅在 D=20 重合于 16 天", xy=(8, 16), xytext=(2.8, 18.2),
                fontsize=12.8, fontweight="bold", color=GOLD,
                arrowprops=dict(arrowstyle="-|>,head_length=0.45,head_width=0.28", color=GOLD, lw=2.0,
                                shrinkA=3, shrinkB=point_shrink_b(260, 2.0)),
                zorder=10)

    key_idx = [0, 2, 4, 6, 8]
    ax.set_xticks(key_idx)
    ax.set_xticklabels([f"{off['表日期'].iloc[i]}\n(D={D[i]})" for i in key_idx], fontsize=11.6, fontweight="bold")
    ax.tick_params(axis="y", labelsize=11.8)
    ax.set_ylabel("有效提交天数", fontsize=13.2, fontweight="bold")
    ax.set_xlim(-0.55, 8.85)
    ax.set_ylim(5.0, 20.8)
    ax.legend(loc="upper center", frameon=False, fontsize=11.5, ncol=3, bbox_to_anchor=(0.48, 1.14))
    save_chart(fig, "chart_02_d_minus_4")


def make_chart_03a_acc_vs_ret(df1106):
    q = df1106[df1106["综合排名"].notna()].copy()
    assert len(q) == 267
    x = q["Accuracy"].values * 100.0
    y = q["累计收益率"].values * 100.0
    r = np.corrcoef(x, y)[0, 1]
    assert abs(r - (-0.051189)) < 0.002

    fig, ax = plt.subplots(figsize=(7.3, 4.95))
    style_light_ax(ax, grid_axis="y", grid_alpha=0.28)
    ax.axhline(0, color=STEEL, lw=1.2, ls="-", alpha=0.60, zorder=1)

    special_ids = {"ID711504137", "ID751193903", "ID172410831", "ID543568211"}
    normal = q[~q["团队ID"].isin(special_ids)]
    ax.scatter(normal["Accuracy"] * 100, normal["累计收益率"] * 100,
               s=46, color=MUTED_SERIES, alpha=0.72, edgecolors="none", zorder=2, label="其余入榜队 (n=263)")

    slope, intercept = np.polyfit(x, y, 1)
    xs = np.linspace(12, 62, 100)
    ax.plot(xs, slope * xs + intercept, color=NAVY, ls="--", lw=2.5, zorder=3,
            label=f"线性趋势线 (r = {r:+.3f})")

    our = q[q["团队ID"] == "ID711504137"].iloc[0]
    f4 = q[q["团队ID"] == "ID751193903"].iloc[0]
    anti = q[q["团队ID"] == "ID172410831"].iloc[0]
    top_ret = q[q["团队ID"] == "ID543568211"].iloc[0]

    ax.scatter([f4["Accuracy"] * 100], [f4["累计收益率"] * 100], s=180, marker="D",
               color=BLUE, edgecolors=WHITE, linewidths=1.2, zorder=5)
    ax.annotate(f"F4 锐刺型 (初赛#1)\n准确率 {f4['Accuracy']*100:.0f}% · 收益 +{f4['累计收益率']*100:.2f}%",
                xy=(f4["Accuracy"] * 100, f4["累计收益率"] * 100), xytext=(51.2, 14.5),
                fontsize=11.8, fontweight="bold", color=BLUE,
                bbox=dict(boxstyle="round,pad=0.25", facecolor=ICE_PALE, edgecolor="none", alpha=0.95),
                arrowprops=dict(arrowstyle="-|>,head_length=0.45,head_width=0.28", color=BLUE, lw=1.9,
                                shrinkA=3, shrinkB=point_shrink_b(180, 1.5)),
                zorder=10)

    ax.scatter([anti["Accuracy"] * 100], [anti["累计收益率"] * 100], s=155, marker="o",
               facecolors="none", edgecolors=NAVY, linewidths=2.4, zorder=5)
    ax.annotate(f"反常识样本 (初赛#34)\n准确率 {anti['Accuracy']*100:.0f}% · 收益 +{anti['累计收益率']*100:.2f}%",
                xy=(anti["Accuracy"] * 100, anti["累计收益率"] * 100), xytext=(11.0, 14.8),
                fontsize=11.6, fontweight="bold", color=NAVY,
                bbox=dict(boxstyle="round,pad=0.25", facecolor=ICE_PALE, edgecolor="none", alpha=0.95),
                arrowprops=dict(arrowstyle="-|>,head_length=0.45,head_width=0.28", color=NAVY, lw=1.8,
                                shrinkA=3, shrinkB=point_shrink_b(155, 2.0)),
                zorder=10)

    ax.scatter([top_ret["Accuracy"] * 100], [top_ret["累计收益率"] * 100], s=120, marker="^",
               color=STEEL, edgecolors=WHITE, linewidths=1.0, zorder=5)
    ax.text(top_ret["Accuracy"] * 100 + 1.4, top_ret["累计收益率"] * 100,
            "最高收益样本 (+21.5%, 综合#159)", fontsize=11.5, fontweight="bold", color=STEEL, ha="left", va="center")

    ax.scatter([our["Accuracy"] * 100], [our["累计收益率"] * 100], s=380, marker="*",
               color=GOLD, edgecolors=WHITE, linewidths=1.1, zorder=6)
    ax.annotate(f"我方 261 队 (F5 · 初赛#6)\n准确率 {our['Accuracy']*100:.0f}% · 收益 +{our['累计收益率']*100:.2f}%",
                xy=(our["Accuracy"] * 100, our["累计收益率"] * 100), xytext=(51.2, 7.2),
                fontsize=12.2, fontweight="bold", color=GOLD,
                bbox=dict(boxstyle="round,pad=0.25", facecolor=WHITE, edgecolor=GOLD, lw=1.0, alpha=0.96),
                arrowprops=dict(arrowstyle="-|>,head_length=0.45,head_width=0.28", color=GOLD, lw=2.0,
                                shrinkA=3, shrinkB=point_shrink_b(380, 2.2)),
                zorder=10)

    ax.set_xlabel("方向准确率（%）", fontsize=13.2, fontweight="bold")
    ax.set_ylabel("累计收益率（%）", fontsize=13.2, fontweight="bold")
    ax.tick_params(labelsize=11.8)
    ax.set_xlim(9.5, 69.2)
    ax.set_ylim(-18, 25.4)
    ax.legend(loc="lower left", frameon=True, facecolor=WHITE, edgecolor=LINE, fontsize=11.5)
    save_chart(fig, "chart_03a_acc_vs_ret")


def make_chart_03b_block_spread(top10_df):
    assert len(top10_df) == 10
    d_min, d_max = top10_df["方向分"].min(), top10_df["方向分"].max()
    p_min, p_max = top10_df["价格+盈利分"].min(), top10_df["价格+盈利分"].max()
    r_min, r_max = top10_df["纪律分"].min(), top10_df["纪律分"].max()
    spreads = [round(d_max - d_min, 2), round(r_max - r_min, 2), round(p_max - p_min, 2)]
    assert spreads == [1.24, 3.91, 5.23], f"Unexpected spreads: {spreads}"

    labels = ["方向维 (20分)", "纪律维 (40分)", "价格+盈利 (40分)"]
    colors = [MUTED_SERIES, MID_BLUE, BLUE]
    ranges = [(d_min, d_max), (r_min, r_max), (p_min, p_max)]

    fig, ax = plt.subplots(figsize=(5.5, 2.85))
    style_light_ax(ax, grid_axis=None)
    ax.set_xlim(0, 10.2)
    ax.set_ylim(-0.6, 2.6)
    y = np.arange(3)
    for i, (sp, (mn, mx), col) in enumerate(zip(spreads, ranges, colors)):
        draw_rounded_hbar(ax, y[i], 0.0, sp, height=0.56, color=col, r_frac=0.16, zorder=3)
        ax.text(sp + 0.20, y[i], f"{sp:.2f} 分 ({mn:.1f}~{mx:.1f})",
                va="center", fontsize=13.4, fontweight="bold" if i >= 1 else "normal",
                color=NAVY if i == 0 else col)
    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=13.6, fontweight="bold", color=NAVY)
    ax.set_xticks([0, 2, 4, 6, 8])
    ax.tick_params(axis="x", labelsize=12.4)
    ax.set_xlabel("前 10 名分块极差（分）", fontsize=13.0, fontweight="bold")
    save_chart(fig, "chart_03b_block_spread")


def make_chart_04a_clusters(T):
    off_k = sorted(k for k in T if T[k]["era"] == "官方")
    tids = sorted(T[off_k[-1]]["metric_val"].keys())
    seqs = {tid: tuple(T[k]["metric_val"].get(tid, {}).get("Accuracy") for k in off_k) for tid in tids}
    cnt = Counter(seqs.values())
    top_counts = [c for _, c in cnt.most_common(5)]
    assert top_counts[:3] == [56, 19, 15], f"Unexpected clusters: {top_counts}"

    labels = ["第 1 大同轨簇", "第 2 大同轨簇", "第 3 大同轨簇", "第 4 大同轨簇", "第 5 大同轨簇"]
    vals = top_counts
    colors = [GOLD, BLUE, MID_BLUE, MUTED_SERIES, LINE]

    fig, ax = plt.subplots(figsize=(7.4, 4.85))
    style_light_ax(ax, grid_axis=None)
    ax.set_xlim(0, 84)
    ax.set_ylim(-0.6, 4.6)
    y = np.arange(len(vals))[::-1]
    for yi, v, col in zip(y, vals, colors):
        draw_rounded_hbar(ax, yi, 0.0, v, height=0.56, color=col, r_frac=0.18, zorder=3)
        ax.text(v + 1.6, yi, f"{v} 队完全同轨", va="center", fontsize=14.6 if v == 56 else 13.6,
                fontweight="bold" if v == 56 else "normal", color=GOLD if v == 56 else NAVY)
    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=13.5, fontweight="bold", color=NAVY)
    ax.tick_params(axis="x", labelsize=12.2)
    ax.set_xlabel("9 期官方表准确率轨迹完全相同的队伍数", fontsize=13.2, fontweight="bold")
    save_chart(fig, "chart_04a_clusters")


def make_chart_04b_streak_cost():
    labels = ["1 次两连亏\n单项扣分", "我方距第 7 名\n全部分差", "我方距第 5 名\n全部分差"]
    vals = [1.538, 0.260, 0.237]
    colors = [GOLD, BLUE, MID_BLUE]

    fig, ax = plt.subplots(figsize=(7.5, 4.95))
    style_light_ax(ax, grid_axis=None)
    ax.set_xlim(-0.55, 2.55)
    ax.set_ylim(0, 2.04)
    x = np.arange(3)
    for xi, v, c in zip(x, vals, colors):
        draw_rounded_vbar(ax, xi, 0.0, v, width=0.46, color=c, r_frac=0.075, zorder=3)
        ax.text(xi, v + 0.06, f"{v:.2f} 分", ha="center", va="bottom",
                fontsize=16.0, fontweight="bold", color=c)
    ax.annotate("约 6 倍量级差", xy=(0.24, 1.48), xytext=(1.38, 1.32),
                fontsize=14.8, fontweight="bold", color=NAVY,
                arrowprops=dict(arrowstyle="-|>,head_length=0.45,head_width=0.28", color=NAVY, lw=2.2,
                                shrinkA=3, shrinkB=4),
                zorder=10)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=13.5, fontweight="bold", color=NAVY)
    ax.tick_params(axis="y", labelsize=12.2)
    ax.set_ylabel("加权总分影响（分）", fontsize=13.2, fontweight="bold")
    save_chart(fig, "chart_04b_streak_cost")


def make_chart_05a_model_vs_report(fair_df):
    assert len(fair_df) == 160
    non_zero = fair_df[fair_df["是否报告0分"].isna()].copy()
    zeros = fair_df[fair_df["是否报告0分"].notna()].copy()
    assert len(non_zero) == 157 and len(zeros) == 3

    r_all = fair_df["初赛分数"].corr(fair_df["报告总分"])
    r_nz = non_zero["初赛分数"].corr(non_zero["报告总分"])

    fig = plt.figure(figsize=(6.4, 4.35))
    gs = fig.add_gridspec(2, 1, height_ratios=[5.2, 1.0], hspace=0.14)
    ax = fig.add_subplot(gs[0])
    ax0 = fig.add_subplot(gs[1], sharex=ax)

    style_light_ax(ax, grid_axis="y", grid_alpha=0.28)
    style_light_ax(ax0, grid_axis=None)

    f8 = non_zero[non_zero["晋级决赛"] == "晋级决赛"]
    first_rest = non_zero[(non_zero["获奖等级"] == "一等奖") & (non_zero["晋级决赛"] != "晋级决赛")]
    second = non_zero[non_zero["获奖等级"] == "二等奖"]
    other = non_zero[~non_zero["获奖等级"].isin(["一等奖", "二等奖"])]

    ax.scatter(other["初赛分数"], other["报告总分"], s=38, color=LINE, alpha=0.90, label="三等奖 / 无奖")
    ax.scatter(second["初赛分数"], second["报告总分"], s=48, color=MUTED_SERIES, alpha=0.88, label="二等奖")
    ax.scatter(first_rest["初赛分数"], first_rest["报告总分"], s=72, color=MID_BLUE, alpha=0.92, label="一等奖 (未晋级)")
    ax.scatter(f8["初赛分数"], f8["报告总分"], s=105, color=NAVY, edgecolors=WHITE, linewidths=1.1, zorder=4, label="决赛 8 强")

    sl, ic = np.polyfit(non_zero["初赛分数"], non_zero["报告总分"], 1)
    xs = np.linspace(81, 97.5, 100)
    ax.plot(xs, sl * xs + ic, color=NAVY, ls="--", lw=2.4, zorder=3)
    ax.text(81.2, 74.8, f"r = {r_nz:+.2f} (全队 {r_all:+.2f})", fontsize=12.2, fontweight="bold", color=NAVY)

    our = non_zero[non_zero["团队ID"] == "ID711504137"].iloc[0]
    f6 = non_zero[non_zero["团队ID"] == "ID886530171"].iloc[0]
    f4 = non_zero[non_zero["团队ID"] == "ID751193903"].iloc[0]
    su = non_zero[non_zero["团队ID"] == "ID903859413"].iloc[0]
    up102 = non_zero[non_zero["初赛名次(1106)"] == 156].iloc[0]

    ax.scatter([our["初赛分数"]], [our["报告总分"]], s=360, marker="*", color=GOLD, edgecolors=WHITE, lw=1.1, zorder=6)
    ax.annotate(f"我方 (F5)\n初赛#6 · 报告{our['报告总分']:.1f}",
                xy=(our["初赛分数"], our["报告总分"]), xytext=(91.2, 76.2),
                fontsize=11.5, fontweight="bold", color=GOLD,
                bbox=dict(boxstyle="round,pad=0.24", facecolor=WHITE, edgecolor=GOLD, lw=1.0, alpha=0.96),
                arrowprops=dict(arrowstyle="-|>,head_length=0.45,head_width=0.28", color=GOLD, lw=2.0,
                                shrinkA=3, shrinkB=point_shrink_b(360, 2.2)),
                zorder=10)

    ax.annotate(f"F6 · 报告{f6['报告总分']:.0f} (+62位)",
                xy=(f6["初赛分数"], f6["报告总分"]), xytext=(86.2, 96.4),
                fontsize=11.2, fontweight="bold", color=NAVY,
                arrowprops=dict(arrowstyle="-|>,head_length=0.45,head_width=0.28", color=NAVY, lw=1.8,
                                shrinkA=3, shrinkB=point_shrink_b(105, 1.5)),
                zorder=10)

    ax.annotate(f"初赛#2 → 报告{su['报告总分']:.0f} (−63位)",
                xy=(su["初赛分数"], su["报告总分"]), xytext=(89.4, 67.5),
                fontsize=11.2, fontweight="bold", color=STEEL,
                arrowprops=dict(arrowstyle="-|>,head_length=0.45,head_width=0.28", color=STEEL, lw=1.8,
                                shrinkA=3, shrinkB=point_shrink_b(48, 1.5)),
                zorder=10)

    ax.annotate(f"初赛#156 → 报告{up102['报告总分']:.0f} (+102位)",
                xy=(up102["初赛分数"], up102["报告总分"]), xytext=(80.7, 94.0),
                fontsize=11.0, color=BLUE, fontweight="bold",
                arrowprops=dict(arrowstyle="-|>,head_length=0.45,head_width=0.28", color=BLUE, lw=1.8,
                                shrinkA=3, shrinkB=point_shrink_b(72, 1.5)),
                zorder=10)

    ax.annotate(f"F4 (初#1 → {f4['报告总分']:.1f})",
                xy=(f4["初赛分数"], f4["报告总分"]), xytext=(91.5, 93.4),
                fontsize=11.0, fontweight="bold", color=NAVY,
                bbox=dict(boxstyle="round,pad=0.20", facecolor=ICE_PALE, edgecolor="none", alpha=0.92),
                arrowprops=dict(arrowstyle="-|>,head_length=0.45,head_width=0.28", color=NAVY, lw=1.8,
                                shrinkA=3, shrinkB=point_shrink_b(105, 1.5)),
                zorder=10)

    ax.set_ylim(64, 99.8)
    ax.set_xlim(80.3, 98.2)
    ax.set_ylabel("专家报告分（分）", fontsize=12.6, fontweight="bold")
    ax.tick_params(axis="y", labelsize=11.4)
    plt.setp(ax.get_xticklabels(), visible=False)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.15), frameon=False, fontsize=11.0, ncol=4)

    zeros_sorted = zeros.sort_values("初赛分数")
    y_jit = [-0.20, 0.20, 0.0] if len(zeros_sorted) == 3 else [0.0] * len(zeros_sorted)
    ax0.scatter(zeros_sorted["初赛分数"], y_jit, s=82, color=BLUE, edgecolors=WHITE, linewidths=1.0, alpha=0.92)
    ax0.text(85.0, 0.0, "← 报告 0 分（疑似未交）× 3 队", va="center", fontsize=11.4, color=BLUE, fontweight="bold")
    ax0.set_yticks([0])
    ax0.set_yticklabels(["0 分"], fontsize=11.4, color=BLUE, fontweight="bold")
    ax0.set_ylim(-0.7, 0.7)
    ax0.tick_params(axis="x", labelsize=11.4)
    ax0.set_xlabel("初赛总分（锁定【1106】官方口径）", fontsize=12.6, fontweight="bold")
    save_chart(fig, "chart_05a_model_vs_report")


def make_chart_05b_variance_decomp(fair_sum):
    def get_v(cat, ind):
        return float(fair_sum[(fair_sum["类别"] == cat) & (fair_sum["指标"] == ind)]["值"].values[0])

    r160, p160, c160 = get_v("方差分解", "全体160_报告独立贡献%"), get_v("方差分解", "全体160_初赛独立贡献%"), get_v("方差分解", "全体160_协方差贡献%")
    r157, p157, c157 = get_v("方差分解", "剔除0分157_报告独立贡献%"), get_v("方差分解", "剔除0分157_初赛独立贡献%"), get_v("方差分解", "剔除0分157_协方差贡献%")
    h_pre = get_v("头部极差", "前16队初赛极差×0.5")
    h_rep = get_v("头部极差", "前16队报告极差×0.5")
    h_pre_pct = 100 * h_pre / (h_pre + h_rep)
    h_rep_pct = 100 * h_rep / (h_pre + h_rep)

    rows = [
        "名义权重规则\n(赛制字面)",
        "有效方差贡献\n(非缺考 157 队)",
        "有效方差贡献\n(全体 160 队)",
        "头部前 16 强\n有效极差比",
    ]
    pre_v = np.array([50.0, p157, p160, h_pre_pct])
    cov_v = np.array([0.0, c157, c160, 0.0])
    rep_v = np.array([50.0, r157, r160, h_rep_pct])

    fig, ax = plt.subplots(figsize=(6.2, 4.70))
    style_light_ax(ax, grid_axis=None)
    ax.tick_params(axis="y", length=0, pad=10)
    ax.set_xlim(0, 100)
    ax.set_ylim(-0.55, 3.55)
    y = np.arange(len(rows))[::-1]
    h = 0.52

    ax.barh(y, pre_v, height=h, color=MID_BLUE, label="初赛独立贡献")
    ax.barh(y, cov_v, left=pre_v, height=h, color=ICE, label="协方差共同项")
    for yi, pv, cv, rv in zip(y, pre_v, cov_v, rep_v):
        draw_rounded_hbar(ax, yi, pv + cv, rv, height=h, color=NAVY, r_frac=0.18, zorder=3, round_right=True)

    for i, yi in enumerate(y):
        if pre_v[i] >= 12:
            lbl = f"{pre_v[i]:.1f}%" if i != 3 else f"4.93分 ({pre_v[i]:.0f}%)"
            ax.text(pre_v[i] / 2, yi, lbl, ha="center", va="center", color=WHITE, fontsize=12.6, fontweight="bold")
        else:
            ax.text(1.0, yi + h / 2 + 0.08, f"{pre_v[i]:.1f}%", ha="left", va="bottom", color=BLUE, fontsize=12.4, fontweight="bold")
        if cov_v[i] > 5:
            ax.text(pre_v[i] + cov_v[i] / 2, yi, f"{cov_v[i]:.1f}%", ha="center", va="center", color=NAVY, fontsize=12.0, fontweight="bold")
        lbl_r = f"{rep_v[i]:.1f}%" if i != 3 else f"4.75分 ({rep_v[i]:.0f}%)"
        ax.text(pre_v[i] + cov_v[i] + rep_v[i] / 2, yi, lbl_r, ha="center", va="center", color=WHITE, fontsize=12.6, fontweight="bold")

    ax.set_yticks(y)
    ax.set_yticklabels(rows, fontsize=13.0, fontweight="bold", color=NAVY, linespacing=1.28)
    ax.set_xticks([0, 25, 50, 75, 100])
    ax.set_xticklabels(["0%", "25%", "50%", "75%", "100%"], fontsize=12.2)
    ax.axvline(50, color=GOLD, ls=":", lw=1.8, alpha=0.88, zorder=4)
    handles, labels_leg = ax.get_legend_handles_labels()
    handles.append(mpatches.Patch(facecolor=NAVY, label="报告独立贡献"))
    labels_leg.append("报告独立贡献")
    ax.legend(handles, labels_leg, loc="upper center", frameon=False, ncol=3, fontsize=11.8, bbox_to_anchor=(0.48, 1.14))
    save_chart(fig, "chart_05b_variance_decomp")


def make_chart_06_final8_trajectories(traj_df):
    dates = traj_df["表日期"].drop_duplicates().tolist()
    assert len(dates) == 19
    x = np.arange(len(dates))

    fig, ax = plt.subplots(figsize=(7.4, 4.95))
    style_light_ax(ax, grid_axis="y", grid_alpha=0.30)

    ax.axvspan(9.5, 18.4, color=ICE_PALE, alpha=0.95, zorder=0)
    ax.axvline(9.5, color=STEEL, ls="--", lw=1.4, zorder=1)
    ax.text(9.15, 0.52, "重建代理期 (10期 · 全405队)", ha="right", va="bottom", fontsize=11.0, fontweight="bold", color=STEEL)
    ax.text(9.85, 0.52, "官方发布期 (9期 · 入榜队)", ha="left", va="bottom", fontsize=11.0, color=BLUE, fontweight="bold")

    style_map = {
        "我方 (F5)": (GOLD, 4.2, 6, "-"),
        "F1": (NAVY, 3.0, 5, "-"),
        "F4": (BLUE, 3.0, 5, "-"),
        "F8": (MUTED_SERIES, 2.0, 4, "-"),
        "F3": (MUTED_SERIES, 2.0, 3, "--"),
        "F2": (MUTED_SERIES, 1.8, 3, "-"),
        "F7": (MUTED_SERIES, 1.8, 3, ":"),
        "F6": (STEEL, 2.1, 3, "-."),
    }

    right_pts = []
    for tid, code, role, pre_r, post_r, _ in FINAL8_META:
        sub = traj_df[traj_df["团队ID"] == tid]
        ranks = []
        for d in dates:
            row = sub[sub["表日期"] == d]
            ov = row["官方综合排名"].values[0]
            rv = row["重建名次(全405)"].values[0]
            ranks.append(float(ov) if pd.notna(ov) else float(rv))
        ranks = np.array(ranks)
        y = np.sqrt(np.clip(ranks, 1, 210))
        col, lw, zo, ls = style_map[code]
        ax.plot(x, y, color=col, lw=lw, ls=ls, zorder=zo, marker="o", ms=5.8 if "我方" in code else 3.6)
        right_pts.append((y[-1], code, pre_r, post_r, col))

    right_pts.sort(key=lambda t: t[0])
    placed_y = []
    for y_val, code, pre_r, post_r, col in right_pts:
        yy = y_val
        while any(abs(yy - py) < 0.88 for py in placed_y):
            yy += 0.88
        placed_y.append(yy)
        txt = f"{code}  初#{pre_r}→复#{post_r}"
        txt_col = col if ("我方" in code or code in ("F1", "F4")) else STEEL
        ax.plot([18.08, 18.45], [y_val, yy], color=txt_col, lw=1.2, alpha=0.82)
        ax.text(18.54, yy, txt, va="center", fontsize=11.4,
                fontweight="bold" if ("我方" in code or code in ("F1", "F4")) else "normal",
                color=txt_col)

    yticks_r = [1, 3, 10, 30, 68, 120, 200]
    ax.set_yticks([np.sqrt(r) for r in yticks_r])
    ax.set_yticklabels([str(r) for r in yticks_r], fontsize=12.0, fontweight="bold", color=NAVY)
    ax.set_ylim(np.sqrt(218), 0.25)
    ax.set_xlim(-0.4, 24.8)
    tick_idx = list(range(0, len(dates), 2))
    tick_lbls = []
    prev_m = None
    for i in tick_idx:
        m, d = dates[i].split("/")
        if prev_m is None or m != prev_m:
            tick_lbls.append(f"{m}/{d}")
            prev_m = m
        else:
            tick_lbls.append(d)
    ax.set_xticks(tick_idx)
    ax.set_xticklabels(tick_lbls, fontsize=11.8, fontweight="bold")
    ax.set_ylabel("初赛综合排名（平方根刻度，越靠上越强）", fontsize=12.6, fontweight="bold")
    save_chart(fig, "chart_06_final8_trajectories")


def make_chart_07_final8_heatmap(f8_df):
    assert len(f8_df) == 8
    rows = []
    for tid, code, role, pre_r, post_r, rep in FINAL8_META:
        r = f8_df[f8_df["团队ID"] == tid].iloc[0]
        rows.append({
            "code": code,
            "role": role,
            "dir": float(r["方向分(1106)"]),
            "price": float(r["价格+盈利分(1106)"]),
            "disc": float(r["纪律分(1106)"]),
            "rep": float(r["报告总分"]),
            "pre_r": int(r["初赛名次(1106)"]),
            "post_r": int(r["复赛名次"]),
            "is_our": ("我方" in code),
        })
    df = pd.DataFrame(rows)
    cols = [("dir", "方向\n(/20)"), ("price", "价格+盈利\n(/40)"), ("disc", "纪律\n(/40)"), ("rep", "复赛报告\n(/100)")]
    mat = np.column_stack([df[c].values for c, _ in cols])

    norm = np.zeros_like(mat)
    for j in range(mat.shape[1]):
        mn, mx = mat[:, j].min(), mat[:, j].max()
        norm[:, j] = (mat[:, j] - mn) / (mx - mn + 1e-9)

    fig, ax = plt.subplots(figsize=(8.2, 5.15))
    ax.set_facecolor("none")
    ax.set_xlim(-2.95, 6.95)
    ax.set_ylim(-0.4, 9.15)
    ax.axis("off")

    col_step = 1.20
    for j, (_, label) in enumerate(cols):
        ax.text(j * col_step + 0.54, 8.52, label, ha="center", va="center", fontsize=12.8, fontweight="bold", color=NAVY, linespacing=1.18)
    ax.text(4.96, 8.52, "流派原型", ha="left", va="center", fontsize=12.8, fontweight="bold", color=NAVY)

    weak_cells = {
        (5, 0),  # F6 方向 14.10
        (1, 2),  # F2 纪律 33.73
        (7, 2),  # F8 纪律 33.30
        (6, 1),  # F7 价格 35.08
        (2, 1),  # F3 价格 36.81
        (3, 3),  # F4 报告 85.5
    }

    cmap = mpl.colors.LinearSegmentedColormap.from_list("mc_blue", [ICE, SOFT_BLUE, MID_BLUE, BLUE, NAVY])

    for i, row in df.iterrows():
        y = 7 - i
        row_col = GOLD if row["is_our"] else NAVY
        lbl_prefix = "◆ " if row["is_our"] else ""
        ax.text(-0.16, y + 0.43, f"{lbl_prefix}{row['code']} (初#{row['pre_r']}→复#{row['post_r']})",
                ha="right", va="center", fontsize=12.0,
                fontweight="bold" if row["is_our"] else "normal", color=row_col)

        for j in range(4):
            val = mat[i, j]
            nv = norm[i, j]
            if (i, j) in weak_cells:
                face = ICE_PALE
                edge = LINE
                ls_cell = "--"
                lw_cell = 1.2
                txt_col = STEEL
                fw = "normal"
            elif row["is_our"]:
                face = NAVY
                edge = NAVY
                ls_cell = "-"
                lw_cell = 1.0
                txt_col = GOLD_DARK if j == 0 else WHITE
                fw = "bold"
            else:
                face = cmap(0.12 + 0.78 * nv)
                edge = face
                ls_cell = "-"
                lw_cell = 0.5
                txt_col = WHITE if nv > 0.55 else NAVY
                fw = "bold" if nv > 0.80 else "normal"

            rect = mpatches.FancyBboxPatch(
                (j * col_step + 0.04, y + 0.08), 1.00, 0.70,
                boxstyle="round,pad=0.02,rounding_size=0.06",
                facecolor=face,
                edgecolor=edge,
                linestyle=ls_cell,
                linewidth=lw_cell,
            )
            ax.add_patch(rect)
            fmt = f"{val:.1f}" if j == 3 else f"{val:.2f}"
            ax.text(j * col_step + 0.54, y + 0.43, fmt, ha="center", va="center",
                    fontsize=12.8, fontweight=fw, color=txt_col)

        ax.text(4.96, y + 0.43, row["role"], ha="left", va="center", fontsize=12.0,
                fontweight="bold" if row["is_our"] else "normal",
                color=GOLD if row["is_our"] else STEEL)

    save_chart(fig, "chart_07_final8_heatmap")


def make_chart_08_asian_signal():
    labels = [
        "涨侧跳变 a > +2.0%\n(482日 n=20 · 均+5.27%)",
        "涨侧跳变 a > +1.0%\n(n=40 · 均+2.92%)",
        "涨侧跳变 a > +0.5%\n(n=56 · 均+2.28%)",
        "跌侧跳变 a < −2.0%\n(n=46 · 均−1.73%)",
    ]
    rates = [100.0, 85.0, 80.4, 65.2]
    lb = [86.1, 72.5, 69.6, 52.1]
    colors = [GOLD, BLUE, MID_BLUE, MUTED_SERIES]

    fig, ax = plt.subplots(figsize=(8.0, 5.15))
    style_light_ax(ax, grid_axis=None)
    ax.set_xlim(40, 119)
    ax.set_ylim(-0.58, 3.85)
    y = np.arange(len(labels))[::-1]
    ax.axvline(50.0, color=STEEL, ls="--", lw=1.6, zorder=1)
    ax.text(50.8, 3.58, "50% 随机基线", fontsize=13.2, color=STEEL, fontweight="bold")

    for yi, r, l, c in zip(y, rates, lb, colors):
        draw_rounded_hbar(ax, yi, 40.0, r - 40.0, height=0.54, color=c, r_frac=0.14, zorder=3)
        ax.plot([l, r], [yi, yi], color=NAVY, lw=2.8, zorder=4)
        ax.plot([l, l], [yi - 0.15, yi + 0.15], color=NAVY, lw=2.8, zorder=4)
        txt_col = GOLD if r == 100.0 else (BLUE if r >= 80 else STEEL)
        ax.text(r + 1.6, yi + 0.11, f"{r:.1f}%", va="center", fontsize=16.5, fontweight="bold", color=txt_col)
        ax.text(r + 1.6, yi - 0.21, f"95%下界 {l:.1f}%", va="center", fontsize=13.0, fontweight="bold", color=STEEL)

    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=14.0, color=NAVY, fontweight="bold", linespacing=1.22)
    ax.tick_params(axis="y", pad=8)
    ax.set_xticks([40, 50, 60, 70, 80, 90, 100])
    ax.set_xticklabels(["40%", "50%", "60%", "70%", "80%", "90%", "100%"], fontsize=13.0, fontweight="bold")
    ax.set_xlabel("T+1 方向延续率（轴起于 40% · 竖线为 95% 单侧置信下界）", fontsize=13.4, fontweight="bold")
    save_chart(fig, "chart_08_asian_signal")


def make_chart_qa1_two_ledgers(facts):
    errs = [float(x.strip()) for x in facts["selfscore"]["err_seq"].split("/")]
    rets = [-0.0369, 0.0180, 0.0070, 0.0106, -0.3720, 0.0282, -0.0694, 0.0028,
            0.3997, 0.3137, 0.0780, 0.1667, -0.1265, 0.0382, 0.2403, 0.7635,
            0.1117, 0.8668, -0.3879, 0.0122]
    dates = ["10/12", "10/13", "10/14", "10/15", "10/16", "10/19", "10/20", "10/21",
             "10/22", "10/23", "10/26", "10/27", "10/28", "10/29", "10/30", "11/02",
             "11/03", "11/04", "11/05", "11/06"]
    assert len(errs) == 20 and len(rets) == 20

    fig, ax1 = plt.subplots(figsize=(6.8, 4.25))
    style_light_ax(ax1, grid_axis="y", grid_alpha=0.28)
    ax1.set_xlim(-0.7, 19.7)
    ax1.set_ylim(0, 11.4)
    x = np.arange(20)
    bar_cols = [GOLD if i in (15, 17) else MUTED_SERIES for i in range(20)]
    for xi, ev, bc in zip(x, errs, bar_cols):
        draw_rounded_vbar(ax1, xi, 0.0, ev, width=0.58, color=bc, r_frac=0.22, zorder=3)
    ax1.set_ylabel("预测绝对误差（美元/桶）", fontsize=12.2, fontweight="bold", color=NAVY)
    ax1.tick_params(axis="y", labelsize=11.4)

    ax2 = ax1.twinx()
    ax2.spines["top"].set_visible(False)
    ax2.spines["left"].set_visible(False)
    ax2.spines["right"].set_color(BLUE)
    ax2.spines["right"].set_linewidth(1.4)
    l2_lines = ax2.plot(x, rets, color=BLUE, lw=3.2, marker="o", ms=7.2, zorder=5, label="当日策略收益率（%，右轴）")
    ax2.axhline(0, color=BLUE, lw=1.1, ls=":", alpha=0.65)
    ax2.set_ylabel("单日策略收益率（%）", fontsize=12.2, fontweight="bold", color=BLUE)
    ax2.set_ylim(-0.58, 1.38)
    ax2.tick_params(axis="y", colors=BLUE, labelsize=11.4)

    ax2.annotate("11/02\n误差$7.35 · 收益+0.76%", xy=(15, 0.7635), xytext=(6.2, 0.72),
                 fontsize=11.4, fontweight="bold", color=GOLD,
                 arrowprops=dict(arrowstyle="-|>,head_length=0.45,head_width=0.28", color=GOLD, lw=2.0,
                                 shrinkA=3, shrinkB=7.2 / 2.0 + 2.0),
                 zorder=10)
    ax2.annotate("11/04\n误差$8.73 · 收益+0.87%", xy=(17, 0.8668), xytext=(12.0, 1.15),
                 fontsize=11.4, fontweight="bold", color=GOLD,
                 arrowprops=dict(arrowstyle="-|>,head_length=0.45,head_width=0.28", color=GOLD, lw=2.0,
                                 shrinkA=3, shrinkB=7.2 / 2.0 + 2.0),
                 zorder=10)

    ax1.set_xticks(x[::2])
    ax1.set_xticklabels([dates[i] for i in range(0, 20, 2)], fontsize=11.0, fontweight="bold")
    bar_handle = mpatches.Patch(facecolor=MUTED_SERIES, label="价格绝对误差（美元，左轴）")
    ax1.legend([bar_handle, l2_lines[0]], ["价格绝对误差（美元，左轴）", "当日策略收益率（%，右轴）"],
               loc="upper left", frameon=False, fontsize=11.0)
    save_chart(fig, "chart_qa1_two_ledgers")


def make_chart_qa2_regime():
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.1, 4.55), gridspec_kw={"width_ratios": [1.0, 1.15], "wspace": 0.36})

    style_light_ax(ax1, grid_axis=None)
    ax1.axhline(0, color=STEEL, lw=1.3)
    ax1.plot([0, 0], [-15.5, 50.1], color=BLUE, lw=8.5, solid_capstyle="round")
    ax1.scatter([0, 0, 0], [-15.5, 2.08, 50.1], s=[130, 200, 125], color=[GOLD, NAVY, MID_BLUE], zorder=5)
    ax1.text(0.15, 50.1, "+50.1% 最优窗", va="center", fontsize=12.0, fontweight="bold", color=MID_BLUE)
    ax1.text(0.15, 2.08, "+2.08% 2026实盘", va="center", fontsize=12.0, fontweight="bold", color=NAVY)
    ax1.text(0.15, -15.5, "−15.5% 最差窗", va="center", fontsize=12.0, fontweight="bold", color=GOLD)
    ax1.text(0.15, 27, "19 窗跨度\nσ = 15.6 百分点", ha="left", va="center", fontsize=11.5, fontweight="bold", color=STEEL,
             bbox=dict(boxstyle="round,pad=0.28", facecolor=ICE_PALE, edgecolor=LINE))
    ax1.set_xlim(-0.35, 1.05)
    ax1.set_ylim(-23, 58)
    ax1.set_xticks([0])
    ax1.set_xticklabels(["19 个同构 10 月窗"], fontsize=11.8, fontweight="bold", color=NAVY)
    ax1.set_ylabel("窗口累计收益率（%）", fontsize=12.2, fontweight="bold")
    ax1.tick_params(axis="y", labelsize=11.4)

    style_light_ax(ax2, grid_axis=None)
    ax2.axhline(0, color=STEEL, lw=1.3)
    ax2.set_xlim(-0.78, 2.05)
    ax2.set_ylim(-3.5, 8.6)
    cats = ["累计收益率\n(373天重放)", "最坏单日亏损\n(尾部风险)"]
    v1x = [1.51, -0.51]
    v4x = [6.04, -2.05]
    x = np.array([0.0, 1.15])
    w = 0.24
    offset = 0.15
    draw_rounded_vbar(ax2, x[0] - offset, 0.0, v1x[0], width=w, color=MID_BLUE, r_frac=0.18, zorder=3)
    draw_rounded_vbar(ax2, x[1] - offset, 0.0, v1x[1], width=w, color=MID_BLUE, r_frac=0.18, zorder=3)
    draw_rounded_vbar(ax2, x[0] + offset, 0.0, v4x[0], width=w, color=BLUE, r_frac=0.18, zorder=3)
    draw_rounded_vbar(ax2, x[1] + offset, 0.0, v4x[1], width=w, color=GOLD, r_frac=0.18, zorder=3)
    for xi, a, b in zip(x, v1x, v4x):
        ax2.text(xi - offset - 0.02, a + (0.24 if a > 0 else -0.68), f"{a:+.2f}%", ha="right", fontsize=10.6, color=MID_BLUE, fontweight="bold")
        b_col = BLUE if b > 0 else GOLD
        ax2.text(xi + offset, b + (0.26 if b > 0 else -0.68), f"{b:+.2f}%", ha="center", fontsize=10.6, color=b_col, fontweight="bold")
    ax2.set_xticks(x)
    ax2.set_xticklabels(cats, fontsize=11.0, fontweight="bold", color=NAVY)
    ax2.tick_params(axis="y", labelsize=11.4)
    ax2.text(0.64, 7.75, "方向命中 56.3% (置换检验 p=0.32)", ha="center", fontsize=10.6, fontweight="bold", color=STEEL)
    leg_h = [
        mpatches.Patch(facecolor=MID_BLUE, label="1× 保守档 (10%)"),
        mpatches.Patch(facecolor=BLUE, label="4× 在用档 (40%)"),
    ]
    ax2.legend(handles=leg_h, loc="center right", bbox_to_anchor=(1.02, 0.52), frameon=False, fontsize=9.8)
    save_chart(fig, "chart_qa2_regime")


def main():
    setup_mpl()
    print("Loading repository datasets...")
    facts = json.loads((ROOT / "docs" / "报告" / "facts.json").read_text(encoding="utf-8"))
    opp = ROOT / "docs" / "对手分析"
    tbl_df = pd.read_csv(opp / "表清单.csv")
    traj_df = pd.read_csv(opp / "逐表逐队_名次与总分.csv")
    top10_df = pd.read_csv(opp / "前10_统计摘要.csv")
    fair_df = pd.read_csv(opp / "fairness_逐队成绩与残差.csv")
    fair_sum = pd.read_csv(opp / "fairness_统计摘要.csv")
    f8_df = pd.read_csv(opp / "复赛_决赛8队画像.csv")
    df1106 = pd.read_excel(ROOT / "docs" / "每日结算与指标排名" / "【1106】每日结算结果与指标（综合排名）.xlsx", sheet_name="综合排名")
    T, _ = load_all()

    print("Generating 13 high-resolution McKinsey-Blue editorial charts...")
    make_chart_01_cover_art(facts, traj_df)
    make_chart_02_d_minus_4(tbl_df)
    make_chart_03a_acc_vs_ret(df1106)
    make_chart_03b_block_spread(top10_df)
    make_chart_04a_clusters(T)
    make_chart_04b_streak_cost()
    make_chart_05a_model_vs_report(fair_df)
    make_chart_05b_variance_decomp(fair_sum)
    make_chart_06_final8_trajectories(traj_df)
    make_chart_07_final8_heatmap(f8_df)
    make_chart_08_asian_signal()
    make_chart_qa1_two_ledgers(facts)
    make_chart_qa2_regime()
    print("All 13 charts generated successfully in:", OUT_DIR)


if __name__ == "__main__":
    main()
