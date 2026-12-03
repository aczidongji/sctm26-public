#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate NBER/AFA/AQR Academic Minimalism assets for ppt_v2_academic."""
import os
import re

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patheffects as pe
from matplotlib.font_manager import FontProperties
from matplotlib.patches import PathPatch
from matplotlib.path import Path
import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
REPORT_MD = os.path.join(ROOT, "docs", "报告", "正文源", "03-实验设计与结果分析.md")
OUT_DIR = os.path.join(os.path.dirname(__file__), "charts")
os.makedirs(OUT_DIR, exist_ok=True)

NAVY = "#1F4E79"
STEEL = "#5B84B1"
TINT = "#F4F7FA"
INK = "#1A1A1A"
MUTED = "#666666"
GRID = "#D9E1E8"
WHITE = "#FFFFFF"

FONT_STACK = ["Liberation Sans", "Noto Sans CJK SC", "STIXGeneral", "DejaVu Sans"]
plt.rcParams.update({
    "text.usetex": False,
    "font.family": FONT_STACK,
    "font.sans-serif": FONT_STACK,
    "mathtext.fontset": "stix",
    "axes.unicode_minus": False,
    "figure.facecolor": WHITE,
    "savefig.facecolor": WHITE,
    "savefig.edgecolor": WHITE,
})

F_CN = FontProperties(family=FONT_STACK, size=12.0, weight="normal")
F_CN_BOLD = FontProperties(family=FONT_STACK, size=12.0, weight="bold")


def load_table_3_9():
    with open(REPORT_MD, encoding="utf-8") as fh:
        txt = fh.read()
    m = re.search(r"TABLE 表 3-9.*?\n(\|.*?\n(?:\|.*?\n)+)", txt)
    if not m:
        raise RuntimeError("Could not find TABLE 表 3-9 in 03-实验设计与结果分析.md")
    lines = [ln for ln in m.group(1).strip().splitlines() if not ln.startswith("|---")][1:]
    rows = []
    for ln in lines:
        cols = [c.strip() for c in ln.strip("|").split("|")]
        dt, _, pred, actual, dir_ok, pos, ret = cols
        pred_f, actual_f = float(pred), float(actual)
        pnl_pct = float(ret.replace("−", "-").replace("%", ""))
        rows.append({
            "date": dt,
            "short": dt[5:].replace("-", "/"),
            "err": abs(pred_f - actual_f),
            "pnl_pct": pnl_pct,
            "dir_ok": (dir_ok == "是"),
            "pos": pos,
        })
    if len(rows) != 20:
        raise RuntimeError(f"Expected 20 rows in Table 3-9, got {len(rows)}")
    return rows


def build_slide7_scatter():
    rows = load_table_3_9()
    err = np.array([r["err"] for r in rows])
    pnl = np.array([r["pnl_pct"] for r in rows])
    ok = np.array([r["dir_ok"] for r in rows])

    fig = plt.figure(figsize=(7.2, 5.1), dpi=300)
    ax = fig.add_axes([0.135, 0.145, 0.835, 0.815])
    ax.set_facecolor(WHITE)

    ax.axhspan(-0.56, 0.0, color=TINT, alpha=0.80, zorder=0)
    ax.axhline(0.0, color=MUTED, linewidth=0.95, linestyle=(0, (3, 3)), zorder=1)

    ax.grid(True, color=GRID, linewidth=0.65, alpha=0.85, zorder=1)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
        ax.spines[side].set_linewidth(0.95)

    ax.scatter(
        err[ok], pnl[ok],
        s=86, facecolor=NAVY, edgecolor=WHITE, linewidth=1.1,
        zorder=4, label="方向正确（10 日）"
    )
    ax.scatter(
        err[~ok], pnl[~ok],
        s=86, facecolor="#EBF1F6", edgecolor=STEEL, linewidth=1.7,
        zorder=4, label="方向错误（10 日）"
    )

    ax.set_xlim(-0.35, 9.85)
    ax.set_ylim(-0.56, 1.05)
    ax.set_xticks([0, 2, 4, 6, 8])
    ax.set_yticks([-0.4, -0.2, 0.0, 0.2, 0.4, 0.6, 0.8, 1.0])
    ax.tick_params(colors=MUTED, labelsize=12.0, length=3.5, width=0.8)
    for lbl in list(ax.get_xticklabels()) + list(ax.get_yticklabels()):
        lbl.set_color(INK)

    ax.set_xlabel("绝对价格误差（美元/桶）", fontproperties=F_CN_BOLD, fontsize=13.5, color=INK, labelpad=8)
    ax.set_ylabel("单日策略收益率（%）", fontproperties=F_CN_BOLD, fontsize=13.5, color=INK, labelpad=8)

    halo = [pe.withStroke(linewidth=3.5, foreground=WHITE)]
    by_short = {r["short"]: r for r in rows}

    specs = [
        ("11/02", (-18, -36), "center", "top", NAVY),
        ("11/04", (-10, -36), "center", "top", STEEL),
        ("10/20", (-12, -32), "center", "top", NAVY),
        ("11/06", (8, -36), "center", "top", STEEL),
        ("11/05", (-24, -2), "right", "center", STEEL),
        ("10/16", (24, 4), "left", "center", STEEL),
    ]
    for sdate, (dx, dy), ha, va, col in specs:
        r = by_short[sdate]
        px, py = r["err"], r["pnl_pct"]
        txt = f"{sdate}\n${px:.2f} · {py:+.2f}%"
        ax.annotate(
            txt,
            xy=(px, py),
            xytext=(dx, dy),
            textcoords="offset points",
            ha=ha, va=va,
            fontproperties=F_CN_BOLD,
            fontsize=11.8,
            color=col,
            linespacing=1.22,
            path_effects=halo,
            arrowprops=dict(arrowstyle="-", color=STEEL, lw=0.95, shrinkA=0, shrinkB=4),
            zorder=8,
        )

    ax.text(0.985, 0.97, "高误差 / 高收益", transform=ax.transAxes,
            fontproperties=F_CN_BOLD, fontsize=12.0, color=NAVY, ha="right", va="top")
    ax.text(0.985, 0.04, "高误差 / 地板亏损", transform=ax.transAxes,
            fontproperties=F_CN_BOLD, fontsize=12.0, color=STEEL, ha="right", va="bottom")

    leg = ax.legend(
        loc="upper left", bbox_to_anchor=(0.01, 0.99),
        frameon=True, facecolor=WHITE, edgecolor="none",
        ncol=2, handletextpad=0.4, columnspacing=1.2, borderpad=0.3
    )
    for txt in leg.get_texts():
        txt.set_fontproperties(F_CN)
        txt.set_fontsize(12.0)
        txt.set_color(INK)

    out_path = os.path.join(OUT_DIR, "fig_slide7_decoupling.png")
    fig.savefig(out_path, dpi=300, facecolor=WHITE)
    plt.close(fig)
    im = Image.open(out_path)
    print(f"Saved {out_path}: {im.size}")


def crop_white(path, pad=14):
    im = Image.open(path).convert("RGB")
    arr = np.asarray(im)
    mask = np.any(arr < 252, axis=2)
    ys, xs = np.where(mask)
    if len(xs) == 0 or len(ys) == 0:
        return im.size
    x0 = max(0, int(xs.min()) - pad)
    y0 = max(0, int(ys.min()) - pad)
    x1 = min(im.width, int(xs.max()) + pad + 1)
    y1 = min(im.height, int(ys.max()) + pad + 1)
    cropped = im.crop((x0, y0, x1, y1))
    cropped.save(path, optimize=True)
    return cropped.size


def draw_left_brace(ax, x_right, x_tip, y_bot, y_top, color=NAVY, lw=1.6):
    """Draw a smooth left curly brace '{' in axis coordinates."""
    y_mid = 0.5 * (y_bot + y_top)
    x_mid = 0.5 * (x_right + x_tip)
    h = y_top - y_bot
    verts = [
        (x_right, y_top),
        (x_mid, y_top),
        (x_mid, y_top - 0.14 * h),
        (x_mid, y_mid + 0.14 * h),
        (x_mid, y_mid + 0.04 * h),
        (x_tip, y_mid),
        (x_mid, y_mid - 0.04 * h),
        (x_mid, y_mid - 0.14 * h),
        (x_mid, y_bot + 0.14 * h),
        (x_mid, y_bot),
        (x_right, y_bot),
    ]
    codes = [
        Path.MOVETO,
        Path.CURVE3, Path.CURVE3,
        Path.LINETO,
        Path.CURVE3, Path.CURVE3,
        Path.CURVE3, Path.CURVE3,
        Path.LINETO,
        Path.CURVE3, Path.CURVE3,
    ]
    patch = PathPatch(Path(verts, codes), facecolor="none", edgecolor=color, lw=lw, capstyle="round")
    ax.add_patch(patch)


def build_equations():
    # 1. Slide 4 base equation
    fig = plt.figure(figsize=(6.8, 1.05), dpi=600)
    fig.patch.set_facecolor(WHITE)
    fig.text(
        0.02, 0.50,
        r"$\hat{P}_{\mathrm{base}} = A_T \cdot (1 + k \cdot s \cdot \sigma),"
        r"\quad k = 0 \;\Longrightarrow\;"
        r"\hat{P}_{\mathrm{base}} = A_T$",
        fontsize=17.5, color=NAVY, ha="left", va="center"
    )
    p1 = os.path.join(OUT_DIR, "eq_slide4_base.png")
    fig.savefig(p1, dpi=600, facecolor=WHITE)
    plt.close(fig)
    s1 = crop_white(p1, pad=14)
    print(f"Saved {p1}: {s1}")

    # 2. Slide 4 Asian window piecewise equation with crisp curly brace
    fig = plt.figure(figsize=(7.0, 2.35), dpi=600)
    fig.patch.set_facecolor(WHITE)
    ax = fig.add_axes([0.0, 0.0, 1.0, 1.0])
    ax.set_xlim(0.0, 1.0)
    ax.set_ylim(0.0, 1.0)
    ax.axis("off")

    f_cjk_note = FontProperties(family=["Noto Sans CJK SC", "Liberation Sans"], size=12.5)
    ax.text(0.02, 0.80, r"$a = \dfrac{P_{\mathrm{asia}} - A_T}{A_T}$",
            fontsize=17.5, color=NAVY, ha="left", va="center")
    ax.text(0.35, 0.80, "（北京时间 08:00–11:59 偏离）",
            fontproperties=f_cjk_note, color=MUTED, ha="left", va="center")

    # Piecewise expression centered at y = 0.29 with compact brace hugging the 2 branches
    ax.text(0.02, 0.29, r"$\hat{P}_{T+1} =$", fontsize=18.0, color=NAVY, ha="left", va="center")
    draw_left_brace(ax, x_right=0.205, x_tip=0.175, y_bot=0.11, y_top=0.47, color=NAVY, lw=1.7)

    ax.text(0.222, 0.415, r"$P_{\mathrm{asia}},$", fontsize=17.5, color=NAVY, ha="left", va="center")
    ax.text(0.555, 0.415, r"$a > 0 \quad (k_u = 1.0)$", fontsize=15.5, color=INK, ha="left", va="center")

    ax.text(0.222, 0.165, r"$A_T \cdot (1 + 0.4\,a),$", fontsize=17.5, color=NAVY, ha="left", va="center")
    ax.text(0.555, 0.165, r"$a \leq 0 \quad (k_d = 0.4)$", fontsize=15.5, color=INK, ha="left", va="center")

    p2 = os.path.join(OUT_DIR, "eq_slide4_asian.png")
    fig.savefig(p2, dpi=600, facecolor=WHITE)
    plt.close(fig)
    s2 = crop_white(p2, pad=14)
    print(f"Saved {p2}: {s2}")

    # 3. Slide 7 return formula
    fig = plt.figure(figsize=(4.2, 1.15), dpi=600)
    fig.patch.set_facecolor(WHITE)
    fig.text(
        0.50, 0.50,
        r"$r_t = w_t \left(\dfrac{S_t}{A_t} - 1\right)$",
        fontsize=19.5, color=NAVY, ha="center", va="center"
    )
    p3 = os.path.join(OUT_DIR, "eq_slide7_ret.png")
    fig.savefig(p3, dpi=600, facecolor=WHITE)
    plt.close(fig)
    s3 = crop_white(p3, pad=14)
    print(f"Saved {p3}: {s3}")


if __name__ == "__main__":
    build_slide7_scatter()
    build_equations()
