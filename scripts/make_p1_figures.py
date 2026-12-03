#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_p1_figures.py：复赛报告 P1 图（不依赖 11/3 新表的稳定图）。

当前：
  图 10-1  19 个同构 10 月窗口的累计收益 / 最大回撤（上下双轨分布）
           ← data/measured.json 的 futures_long.oct_windows.rows
  图 8-2   七个 Agent × 三层架构（Pretty Mermaid，源文件在 figures/src/）

用法:
  python3 scripts/make_p1_figures.py            # 全量
  python3 scripts/make_p1_figures.py fig10_1    # 只出某张
  python3 scripts/make_p1_figures.py --check    # 只打印对账数
"""
import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.patheffects as pe   # noqa: E402
import matplotlib.pyplot as plt
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import make_figures as MF          # noqa: E402

C_US, C_ALT, C_BASE, C_OK = MF.C_US, MF.C_ALT, MF.C_BASE, MF.C_OK
C_SOFT, C_INK, C_MUTED = MF.C_SOFT, MF.C_INK, MF.C_MUTED
FIG_W = MF.FIG_W


def oct_windows():
    """19 个同构窗口：year, 累计收益%, 年化σ%, 最大连亏, 胜率%, 最大回撤%。"""
    m = json.load(open(os.path.join(ROOT, "data", "measured.json")))
    o = m["futures_long"]["oct_windows"]
    rows = [{"year": int(r[0]), "cum": float(r[1]), "annvol": float(r[2]),
             "consec": int(r[3]), "win": float(r[4]), "dd": float(r[5])}
            for r in o["rows"]]
    return rows, o


def fig10_1():
    rows, o = oct_windows()
    cum = np.array([r["cum"] for r in rows])
    dd = np.array([abs(r["dd"]) for r in rows])
    years = np.array([r["year"] for r in rows])

    def stagger(vals, gap, step=0.16):
        """Deterministically lift close points instead of hiding them behind each other."""
        off = np.zeros(len(vals))
        placed = []
        levels = (0.0, -step, step, -2 * step, 2 * step,
                  -3 * step, 3 * step, -4 * step, 4 * step)
        for i in np.argsort(vals):
            for lev in levels:
                if all(abs(vals[i] - vals[j]) >= gap or abs(lev - oj) >= step / 2
                       for j, oj in placed):
                    off[i] = lev
                    placed.append((i, lev))
                    break
        return off

    cum_off = stagger(cum, 1.45)
    dd_off = stagger(dd, 0.72)
    halo = [pe.withStroke(linewidth=2.5, foreground="white")]
    callout_size = 12.0

    with plt.rc_context({
        "font.size": 10.4,
        "axes.labelsize": 10.5,
        "xtick.labelsize": 10.2,
        "axes.linewidth": 0.9,
        "grid.linewidth": 0.55,
        "xtick.major.width": 0.8,
        "xtick.major.size": 3.2,
    }):
        fig, (ax1, ax2) = plt.subplots(
            2, 1, figsize=(FIG_W, 3.55), sharex=False,
            gridspec_kw={"hspace": 0.90, "left": 0.035, "right": 0.965,
                         "top": 0.93, "bottom": 0.20})

        # ① 累计收益：保留全部 19 个点，只给极值写年份。
        ax1.scatter(cum, cum_off, s=54, color=C_US, edgecolor="white",
                    linewidth=0.8, zorder=4)
        ax1.axvline(0, color=C_MUTED, lw=0.9, zorder=1)
        ax1.axvline(o["median"], color=C_BASE, lw=1.0, ls=(0, (3, 2)), zorder=1)
        ax1.set_xlim(-19.5, 54.0)
        ax1.set_ylim(-0.62, 0.62)
        ax1.set_xticks([-20, -10, 0, 10, 20, 30, 40, 50])
        ax1.set_yticks([])
        ax1.set_xlabel("窗口累计收益（%）")

        best_i = int(np.argmax(cum))
        ax1.scatter([cum[best_i]], [cum_off[best_i]], s=68, color=C_US,
                    edgecolor=C_INK, linewidth=0.7, zorder=5)
        ax1.annotate("%d\n%+.1f%%" % (years[best_i], cum[best_i]),
                     (cum[best_i], cum_off[best_i]), xytext=(-9, 0),
                     textcoords="offset points", ha="right", va="center",
                     fontsize=callout_size, color=C_US, weight="bold",
                     path_effects=halo)

        low = [i for i, v in enumerate(cum) if abs(v - o["worst"]) < 0.1]
        for i in low:
            ax1.scatter([cum[i]], [cum_off[i]], s=64, color=C_US,
                        edgecolor=C_INK, linewidth=0.65, zorder=5)
        # 单行标注固定到点簇左上方，用中点分隔，远离 X=0。
        low_x = float(min(cum[i] for i in low) - 4.0)
        low_y = float(max(cum_off[i] for i in low))
        ax1.annotate("%s\n%+.1f%%" % (
                         "/".join(str(years[i]) for i in sorted(low)),
                         o["worst"]),
                     (low_x, low_y), xytext=(0, 18),
                     textcoords="offset points", ha="left", va="bottom",
                     fontsize=callout_size, color=C_US,
                     weight="bold", path_effects=halo, linespacing=0.95)

        # ② 最大回撤幅度：正值向右，避免与“负收益”混读。
        ax2.scatter(dd, dd_off, s=58, color=C_ALT, edgecolor="white",
                    linewidth=0.8, zorder=4)
        ax2.axvline(0, color=C_MUTED, lw=0.9, zorder=1)
        ax2.set_xlim(0, 24.5)
        ax2.set_ylim(-0.62, 0.62)
        ax2.set_xticks([0, 5, 10, 15, 20, 25])
        ax2.set_yticks([])
        ax2.set_xlabel("最大回撤幅度（%；越靠右越深）")

        worst_dd_i = int(np.argmax(dd))
        ax2.scatter([dd[worst_dd_i]], [dd_off[worst_dd_i]], s=70,
                    color=C_ALT, edgecolor=C_INK, linewidth=0.7, zorder=5)
        ax2.annotate("%d 年 · %.1f%%" % (years[worst_dd_i], dd[worst_dd_i]),
                     (dd[worst_dd_i], dd_off[worst_dd_i]), xytext=(-8, 10),
                     textcoords="offset points", ha="right", va="bottom",
                     fontsize=callout_size, color=C_ALT, weight="bold",
                     path_effects=halo)

        for ax in (ax1, ax2):
            ax.grid(axis="x", alpha=0.58, zorder=0)
            ax.set_axisbelow(True)
            for side in ("top", "right", "left"):
                ax.spines[side].set_visible(False)
            ax.tick_params(axis="y", left=False, labelleft=False)

    MF.save(fig, "oct_window_dumbbell.png")
    return rows, o


def main(argv):
    if "--check" in argv:
        rows, o = oct_windows()
        print("n=%d median=%+.3f best=%+.3f worst=%+.3f sd=%.3f"
              % (o["n"], o["median"], o["best"], o["worst"], o["sd"]))
        for r in sorted(rows, key=lambda x: -x["cum"]):
            print("%d cum=%+6.2f dd=%+6.2f consec=%d" %
                  (r["year"], r["cum"], -abs(r["dd"]), r["consec"]))
        return
    want = [a for a in argv if not a.startswith("-")]
    todo = want or ["fig10_1", "fig10_2", "fig11_2"]
    if "fig10_1" in todo:
        fig10_1()
    if "fig10_2" in todo:
        fig10_2()
    if "fig11_2" in todo:
        fig11_2()




# ---------------------------------------------------------------- 图 10-2 杠杆
def fig10_2():
    """① 483 天复利 + ② 最大回撤 + ③ 每 1% 仓的日均收益按季度拆。

    排版按 14cm 纸面反推：①②共享仓量 x 轴、上下堆叠，② 的回撤本来就只是
    「前四档 1.49–1.50 平、20%/35% 才跳」；③ 单独一行全宽。
    图内大标题与报告图注重复，删掉，口径压成底部一行 —— 省下的高度全换字号：
    画布 10.8/12.4/10.4 pt × 14/16 ⇒ 纸面 9.45/10.85/9.1 pt（旧版 5.2–7.9 pt）。
    """
    M = [0, 2, 5, 10, 20, 35]
    COMP = [1.5600, 1.6231, 1.7223, 1.9006, 2.3117, 3.0908]
    DD = [1.50, 1.50, 1.49, 1.49, 2.45, 4.33]
    Q = [("24Q4", 0.633, 64.7), ("25Q1", 0.262, 56.9), ("25Q2", 0.141, 48.1),
         ("25Q3", 0.443, 59.7), ("25Q4", 0.489, 62.7), ("26Q1", -0.025, 54.3),
         ("26Q2", 1.739, 71.7), ("26Q3", 0.178, 60.4), ("26Q4", -0.073, 50.0)]
    x = np.arange(len(M))

    lead = 12   # pt：与图 3-1 同一套引线规范（固定长度、只走正方向）
    halo = [pe.withStroke(linewidth=2.6, foreground="white")]

    def callout(ax, px, py, text, dx, dy, ha, va, color, fs=10.4):
        ax.annotate("", xy=(px, py), xytext=(dx, dy), textcoords="offset points",
                    arrowprops=dict(arrowstyle="-", lw=0.9, color=color,
                                    shrinkA=0, shrinkB=4))
        ax.annotate(text, (px, py), textcoords="offset points",
                    xytext=(dx, dy), ha=ha, va=va, fontsize=fs, color=color,
                    weight="bold", path_effects=halo)

    def clean(ax):
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        ax.grid(axis="y", alpha=0.6, zorder=0)
        ax.set_axisbelow(True)

    with plt.rc_context({
        "font.size": 10.8,
        "axes.labelsize": 10.8,
        "xtick.labelsize": 10.4,
        "ytick.labelsize": 10.4,
        "axes.linewidth": 1.0,
        "grid.linewidth": 0.5,
        "xtick.major.width": 0.9,
        "ytick.major.width": 0.9,
        "xtick.major.size": 3.4,
        "ytick.major.size": 3.4,
    }):
        fig = plt.figure(figsize=(FIG_W, 6.15))
        outer = fig.add_gridspec(2, 1, height_ratios=[3.15, 2.15], hspace=0.30,
                                 left=0.105, right=0.985, top=0.945,
                                 bottom=0.155)
        inner = outer[0].subgridspec(2, 1, height_ratios=[1.80, 1.15],
                                     hspace=0.45)
        ax1 = fig.add_subplot(inner[0])
        ax2 = fig.add_subplot(inner[1], sharex=ax1)
        ax3 = fig.add_subplot(outer[1])

        # ---------------- ① 复利 ----------------
        ax1.plot(x, COMP, color=C_US, lw=2.2, marker="o", ms=5.6, zorder=3)
        ax1.set_xlim(-0.5, 5.5)
        ax1.set_ylim(1.30, 3.36)
        ax1.set_yticks([1.5, 2.0, 2.5, 3.0])
        ax1.set_ylabel("483 天复利（倍）")
        ax1.tick_params(axis="x", labelbottom=False)
        clean(ax1)
        callout(ax1, x[0], COMP[0], "%.4f" % COMP[0],
                0, lead, "center", "bottom", C_US)
        callout(ax1, x[1], COMP[1], "现状 %.4f" % COMP[1],
                0, lead, "center", "bottom", C_US)
        callout(ax1, x[-1], COMP[-1], "35%% → %.4f" % COMP[-1],
                -lead, 0, "right", "center", C_US)

        # ---------------- ② 最大回撤（细条） ----------------
        cols = [C_BASE] * 4 + [C_ALT] * 2
        ax2.bar(x, DD, color=cols, width=0.54, zorder=3)
        ax2.set_ylim(0, 5.15)
        ax2.set_yticks([0, 2, 4])
        ax2.set_ylabel("最大回撤（%）", labelpad=2)
        ax2.set_xticks(x)
        ax2.set_xticklabels(["%d%%" % m for m in M])
        clean(ax2)
        # 前四档用一个括号 + 一行文字交代「几乎不动」，不必逐柱标数
        ax2.plot([-0.34, -0.34, 3.34, 3.34], [1.60, 1.74, 1.74, 1.60],
                 color=C_MUTED, lw=0.9, clip_on=False, zorder=4)
        ax2.annotate("1.49–1.50，几乎不动", (1.5, 1.82), ha="center",
                     va="bottom", fontsize=10.2, color=C_MUTED,
                     path_effects=halo)
        for i in (4, 5):
            ax2.annotate("%.2f%%" % DD[i], (x[i], DD[i]), xytext=(0, 3),
                         textcoords="offset points", ha="center",
                         va="bottom", fontsize=10.2, color=C_ALT,
                         weight="bold", path_effects=halo)

        # ---------------- ③ 逐季 ----------------
        vals = [q[1] for q in Q]
        qcols = [C_US if v >= 0 else C_ALT for v in vals]
        ax3.bar(np.arange(len(Q)), vals, color=qcols, width=0.56, zorder=3)
        ax3.axhline(0, color=C_MUTED, lw=0.9, zorder=1)
        ax3.axhline(0.4757, color=C_BASE, lw=1.0, ls=(0, (3, 2)), zorder=2)
        ax3.annotate("全期均值 +0.476%/天", (8.58, 0.4757), xytext=(0, 5),
                     textcoords="offset points", ha="right", va="bottom",
                     fontsize=10.2, color=C_MUTED, path_effects=halo)
        for i, v in enumerate(vals):
            if i == 6:
                continue        # 26Q2 走引线标注，避免和数值挤在一起
            ax3.annotate("%+.3f" % v, (i, v),
                         xytext=(0, 4) if v >= 0 else (0, -1),
                         textcoords="offset points", ha="center",
                         va="bottom" if v >= 0 else "top", fontsize=10.2,
                         color=C_US if v >= 0 else C_ALT, path_effects=halo)
        callout(ax3, 6, vals[6], "+%.3f" % vals[6],
                0, lead - 2, "center", "bottom", C_US, fs=10.2)
        ax3.annotate("", xy=(5.62, 1.58), xytext=(-lead, 0),
                     textcoords="offset points",
                     arrowprops=dict(arrowstyle="-", lw=0.9, color=C_US,
                                     shrinkA=0, shrinkB=0))
        ax3.annotate("2026 的显著性\n几乎全由这一季", (5.62, 1.58),
                     xytext=(-lead, 0), textcoords="offset points",
                     ha="right", va="center", fontsize=10.2, color=C_US,
                     linespacing=1.25, path_effects=halo, weight="bold")

        ax3.set_xlim(-0.6, 8.62)
        ax3.set_ylim(-0.30, 1.98)
        ax3.set_xticks(np.arange(len(Q)))
        ax3.set_xticklabels(["%s\n%.1f%%" % (q[0], q[2]) for q in Q],
                            fontsize=10.2, linespacing=1.3)
        ax3.set_ylabel("每 1% 仓的日均收益（%）")
        clean(ax3)

        fig.text(0.012, 0.022,
                 "常规日仓量 m = 0–35%；复利与回撤 = 483 天重放；"
                 "③ 的下行为当季胜率（§3.3.4）",
                 fontsize=10.3, color=C_MUTED, ha="left", va="center")
        MF.save(fig, "leverage_quarterly.png")


# ---------------------------------------------------------------- 图 11-2 候选 2×2
def fig11_2():
    """按「值多少 × 能证明多少」排候选：定性 2×2，不做假坐标。"""
    from matplotlib.patches import FancyBboxPatch, Rectangle
    INK, MUTED = C_INK, C_MUTED
    BLUE, BLUE_FILL = "#285F8F", "#C7DCEB"
    GOLD, GOLD_FILL = "#5486AD", "#EAF2F8"
    GRAY, GRAY_FILL = "#65717D", "#EAF2F8"

    fig, ax = plt.subplots(figsize=(FIG_W, 4.35))
    ax.set_xlim(0, 100); ax.set_ylim(0, 100)
    ax.axis("off")
    # 四象限底色
    ax.add_patch(Rectangle((50, 50), 50, 50, fc="#EAF2F8", ec="none", zorder=0))
    ax.add_patch(Rectangle((0, 50), 50, 50, fc="#FFFFFF", ec="none", zorder=0))
    ax.add_patch(Rectangle((50, 0), 50, 50, fc="#EAF2F8", ec="none", zorder=0))
    ax.add_patch(Rectangle((0, 0), 50, 50, fc="#FFFFFF", ec="none", zorder=0))
    ax.axvline(50, color=C_BASE, lw=0.9, zorder=1)
    ax.axhline(50, color=C_BASE, lw=0.9, zorder=1)

    # 象限标题
    ax.text(97, 97, "做\n值高 · 可证", ha="right", va="top", fontsize=7.2,
            color=BLUE, fontweight="bold", linespacing=1.15)
    ax.text(3, 97, "先攒证据\n值高 · 不可证", ha="left", va="top", fontsize=7.2,
            color=GOLD, fontweight="bold", linespacing=1.15)
    ax.text(97, 3, "已证死\n值低 · 可证", ha="right", va="bottom", fontsize=7.2,
            color=MUTED, fontweight="bold", linespacing=1.15)
    ax.text(3, 3, "噪声\n值低 · 不可证", ha="left", va="bottom", fontsize=7.2,
            color=MUTED, fontweight="bold", linespacing=1.15)

    def chip(cx, cy, w, h, title, body, fc, ec):
        ax.add_patch(FancyBboxPatch((cx - w / 2, cy - h / 2), w, h,
                                    boxstyle="round,pad=0.25,rounding_size=0.9",
                                    fc=fc, ec=ec, lw=1.0, zorder=2))
        ax.text(cx, cy + h * 0.18, title, ha="center", va="center",
                fontsize=6.6, color=INK, fontweight="bold", zorder=3)
        ax.text(cx, cy - h * 0.20, body, ha="center", va="center",
                fontsize=5.9, color=MUTED, zorder=3, linespacing=1.18)

    # 右上：现在做
    chip(74, 80, 42, 15, "① 卡面纪律",
         "52–144 名 · 零成本 · 已见效", BLUE_FILL, BLUE)
    chip(74, 62, 42, 12, "② 最新官方表",
         "5 分钟 · 让账可测", BLUE_FILL, BLUE)
    # 左上：先攒证据
    chip(25, 75, 42, 17, "④ 仓位规模",
         "样本内 1.62→1.90\n逐季 2/9 为负", GOLD_FILL, GOLD)
    # 右下：已证死
    chip(74, 37, 42, 11, "③ 价格折价",
         "最好 +4.6% vs 需 +32%", GRAY_FILL, GRAY)
    chip(74, 25, 42, 9, "⑥ 参数层", "0 / t=+0.82", GRAY_FILL, GRAY)
    chip(74, 15, 42, 9, "⑦ 跨周末报锚", "0.003 分 · p=0.0003", GRAY_FILL, GRAY)
    # 左下：噪声
    chip(25, 27, 42, 10, "⑤ 三分类类别",
         "+1.9pp < 2SE 3.9pp", GRAY_FILL, GRAY)

    ax.annotate("可证性（配对样本 / 显著性 / 确定性）→", (50, -7),
                xycoords=("data", "data"), ha="center", va="top",
                fontsize=6.6, color=MUTED)
    ax.annotate("实测值多少（名次 / 分 / 收益）→", (-7, 50), xycoords=("data", "data"),
                ha="center", va="center", rotation=90, fontsize=6.6, color=MUTED)
    fig.text(0.012, 0.955,
             "还剩什么可改：按「值多少 × 能证明多少」排一次",
             fontsize=9.0, color=INK, ha="left", va="center")
    fig.text(0.012, 0.905,
             "10/14 口径（§11.6）；纵轴是量级判断、横轴是证据强度，不是同一单位，只做排序",
             fontsize=6.2, color=MUTED, ha="left", va="center")
    fig.text(0.012, 0.025,
             "蓝 = 现在做；金 = 先攒证据；灰 = 已证死 / 忽略",
             fontsize=6.2, color=MUTED, ha="left", va="center")
    fig.subplots_adjust(left=0.095, right=0.985, top=0.86, bottom=0.11)
    MF.save(fig, "candidate_2x2.png")



if __name__ == "__main__":
    main(sys.argv[1:])
