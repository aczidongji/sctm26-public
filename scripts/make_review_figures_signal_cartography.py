#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A–F 六张报告图的 Academic Blue 版本。

设计哲学见 docs/报告/记录/视觉设计哲学_学术蓝_20261112.md。
所有坐标点均从台账、官方表与分窗素材复算；视觉层只改变构图和编码。
"""
import csv
import json
import os
import sys

import numpy as np
from matplotlib.collections import LineCollection
from matplotlib.colors import LinearSegmentedColormap, to_rgb
from matplotlib.font_manager import FontProperties
from matplotlib.lines import Line2D
from matplotlib.patches import Circle, PathPatch, Rectangle
from matplotlib.path import Path
from matplotlib.transforms import ScaledTranslation
import matplotlib.patheffects as pe

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import make_figures as mf
import academic_blue_theme as AB

plt = mf.plt

# One typographic system across Chinese, Latin letters, and numerals.
F_CN = FontProperties(family=AB.FONT_STACK, size=10, weight="normal")
F_CN_BOLD = FontProperties(family=AB.FONT_STACK, size=11, weight="bold")
F_DISPLAY = FontProperties(family=AB.FONT_STACK, weight="bold")
F_SANS = FontProperties(family=AB.FONT_STACK, weight="normal")
F_MONO = FontProperties(family=AB.FONT_STACK, weight="normal")
F_MONO_BOLD = FontProperties(family=AB.FONT_STACK, weight="bold")
F_SERIF = FontProperties(family=AB.FONT_STACK, weight="normal")
F_SERIF_BOLD = FontProperties(family=AB.FONT_STACK, weight="bold")

PAPER = AB.WHITE
WHITE = AB.WHITE
INK = AB.NAVY
DEEP = AB.NAVY
PETROL = AB.BLUE
SIGNAL = AB.BLUE
SIGNAL_DARK = AB.NAVY
GOLD = AB.MEDIUM
AQUA = AB.MEDIUM
CORRECT_COMPARE = AB.BLUE
WRONG = AB.MEDIUM
SEA = AB.SOFT
MIST = AB.LIGHT
GRID = AB.GRID
MUTED = AB.GRAY

# 报告正文版心宽约 14.0cm。直接在 14cm 画布上排版，再以同宽嵌入，
# 图中字号不会经历 16→14cm 的二次缩小。
REPORT_W = 14.0 / 2.54
REPORT_SCALE = REPORT_W / mf.FIG_W
KICKER_SIZE = 9.5
TICK_SIZE = 9.8
AXIS_SIZE = 10.4
NOTE_SIZE = 9.6
KEY_CALLOUT_SIZE = 11.0


def report_figsize(height):
    return (REPORT_W, height * REPORT_SCALE)


DAILY_PATH = os.path.join(
    ROOT, "docs", "报告", "素材", "independent_review_20261109", "strategy_checks.json")
AB_PATH = os.path.join(ROOT, "docs", "报告", "素材", "report_stability_ab.csv")


def load_daily():
    with open(DAILY_PATH, encoding="utf-8") as fh:
        data = json.load(fh)
    rows = data["daily"]
    if len(rows) != 20:
        raise RuntimeError("逐日记录应为 20 天，实际 %d 天" % len(rows))
    return data, rows


def short_date(iso):
    return iso[5:].replace("-", "/")


def add_font(fig, x, y, text, prop, size, color=INK, ha="left", va="baseline",
             alpha=1.0, zorder=20, **kwargs):
    return fig.text(x, y, text, fontproperties=prop, fontsize=size,
                    color=color, ha=ha, va=va, alpha=alpha, zorder=zorder, **kwargs)


def add_ax_text(ax, x, y, text, prop=F_MONO, size=8, color=INK, ha="left",
                va="center", alpha=1.0, zorder=20, **kwargs):
    return ax.text(x, y, text, fontproperties=prop, fontsize=size,
                   color=color, ha=ha, va=va, alpha=alpha, zorder=zorder, **kwargs)


def offset_text(ax, fig, x, y, text, dx_pt=0.0, dy_pt=0.0, **kwargs):
    """Place text at a data point with an explicit point offset.

    Point offsets preserve the hand-checked spacing in the terminal figures
    and are independent of the data range and figure DPI.
    """
    transform = (
        ax.transData
        + ScaledTranslation(dx_pt / 72.0, dy_pt / 72.0, fig.dpi_scale_trans)
    )
    return ax.text(x, y, text, transform=transform, **kwargs)


def frame(fig, kicker, title, hero=None, hero_sub=None):
    """Keep the figure surface clean; all titling lives in the report caption."""
    fig.patch.set_facecolor(PAPER)


def style_ax(ax, grid_axis="y", face=PAPER):
    ax.set_facecolor(face)
    ax.grid(axis=grid_axis, color=GRID, linewidth=0.55, alpha=0.72, zorder=0)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
        ax.spines[side].set_linewidth(0.7)
    ax.tick_params(length=0, pad=4, colors=MUTED)
    for lab in list(ax.get_xticklabels()) + list(ax.get_yticklabels()):
        lab.set_fontproperties(F_MONO)
        lab.set_fontsize(TICK_SIZE)


def glow_line(ax, x, y, color, lw=2.0, **kwargs):
    ax.plot(x, y, color=color, linewidth=lw, solid_capstyle="round", zorder=3, **kwargs)


def leader(ax, fig, text, x, y, radius_pt, color,
           text_gap=3.0, mark_gap=3.0, lw=0.6):
    """从文字包围盒外缘画一条牵引线到标记外缘（显示坐标逐像素定位）。

    annotate 的 arrowprops 只能从文字锚点出发，多行标签时线头会插进字里；
    这里先让画布完成一次 100 dpi 排版，量出文字盒子和标记圆心的实际像素
    坐标，再沿二者连线退让固定间隙（文字 3 pt、标记 3 pt），因此线的长短
    是排版后的剩余距离，不靠手填 offset 猜。端点换算回数据坐标后再落笔，
    300 dpi 导出时位置不变。
    """
    box = text.get_window_extent(fig.canvas.get_renderer())
    scale = fig.dpi / 72.0
    cx, cy = (box.x0 + box.x1) / 2.0, (box.y0 + box.y1) / 2.0
    mx, my = ax.transData.transform((x, y))
    vx, vy = mx - cx, my - cy
    dist = np.hypot(vx, vy)
    if dist <= (radius_pt + mark_gap) * scale:
        return  # 标签已经压在标记上，画线只会倒退，宁可不画
    ux, uy = vx / dist, vy / dist
    # 射线从文字盒中心出发，先撞到哪条边就从哪条边出
    edge = min(
        (box.x1 - cx) / ux if ux > 1e-9 else np.inf,
        (box.x0 - cx) / ux if ux < -1e-9 else np.inf,
        (box.y1 - cy) / uy if uy > 1e-9 else np.inf,
        (box.y0 - cy) / uy if uy < -1e-9 else np.inf,
    )
    start = (cx + ux * (edge + text_gap * scale),
             cy + uy * (edge + text_gap * scale))
    stop = (mx - ux * (radius_pt + mark_gap) * scale,
            my - uy * (radius_pt + mark_gap) * scale)
    (x0, y0), (x1, y1) = ax.transData.inverted().transform([start, stop])
    ax.add_line(Line2D([x0, x1], [y0, y1], color=color, linewidth=lw,
                       alpha=0.75, solid_capstyle="round",
                       clip_on=False, zorder=7))


def straight_leader(ax, fig, text, x, y, color, target="center",
                    marker_size_pt=3.0, edge_gap_pt=0.5, text_gap_pt=2.0,
                    lw=0.55):
    """Draw a straight leader from a text box to an exact marker point.

    ``center`` ends on the marker centre. ``top-center`` ends just above the
    marker's top edge centre, using a butt cap so the line cannot intrude into
    the square.
    """
    box = text.get_window_extent(fig.canvas.get_renderer())
    scale = fig.dpi / 72.0
    mx, my = ax.transData.transform((x, y))
    if target == "top-center":
        stop = (mx, my + (marker_size_pt / 2.0 + edge_gap_pt) * scale)
    else:
        stop = (mx, my)

    cx, cy = (box.x0 + box.x1) / 2.0, (box.y0 + box.y1) / 2.0
    vx, vy = stop[0] - cx, stop[1] - cy
    dist = np.hypot(vx, vy)
    if dist <= text_gap_pt * scale:
        return
    ux, uy = vx / dist, vy / dist
    edge = min(
        (box.x1 - cx) / ux if ux > 1e-9 else np.inf,
        (box.x0 - cx) / ux if ux < -1e-9 else np.inf,
        (box.y1 - cy) / uy if uy > 1e-9 else np.inf,
        (box.y0 - cy) / uy if uy < -1e-9 else np.inf,
    )
    start = (cx + ux * (edge + text_gap_pt * scale),
             cy + uy * (edge + text_gap_pt * scale))
    (x0, y0), (x1, y1) = ax.transData.inverted().transform([start, stop])
    ax.add_line(Line2D([x0, x1], [y0, y1], color=color, linewidth=lw,
                       alpha=0.75, solid_capstyle="butt",
                       clip_on=False, zorder=2.5))


def fixed_length_leader(ax, fig, x, y, text, direction, color,
                        length_pt=10.0, marker_radius_pt=5.0,
                        marker_gap_pt=1.0, text_gap_pt=2.2,
                        fontsize=9.0, prop=F_MONO_BOLD, text_color=MUTED,
                        lw=0.55, text_nudge=(0.0, 0.0)):
    """在标记外缘接一条固定长度引线，并把文字放在引线末端。

    仅接受上下左右四个正交方向，使文字盒的锚边与引线端点严格对应。
    引线长度按 point 计量，因此所有关键日期的可见线段完全等长。
    """
    diagonal = 1.0 / np.sqrt(2.0)
    vectors = {
        "up": (0.0, 1.0),
        "down": (0.0, -1.0),
        "left": (-1.0, 0.0),
        "right": (1.0, 0.0),
        "up-right": (diagonal, diagonal),
    }
    anchors = {
        "up": ("center", "bottom"),
        "down": ("center", "top"),
        "left": ("right", "center"),
        "right": ("left", "center"),
        "up-right": ("left", "bottom"),
    }
    ux, uy = vectors[direction]
    ha, va = anchors[direction]
    scale = fig.dpi / 72.0
    mx, my = ax.transData.transform((x, y))
    start_pt = marker_radius_pt + marker_gap_pt
    stop_pt = start_pt + length_pt
    text_pt = stop_pt + text_gap_pt
    start, stop = ax.transData.inverted().transform([
        (mx + ux * start_pt * scale, my + uy * start_pt * scale),
        (mx + ux * stop_pt * scale, my + uy * stop_pt * scale),
    ])
    ax.add_line(Line2D(
        [start[0], stop[0]], [start[1], stop[1]], color=color,
        linewidth=lw, alpha=0.75, solid_capstyle="butt",
        clip_on=False, zorder=3.5))
    nudge_x, nudge_y = text_nudge
    ax.annotate(
        text, xy=(x, y),
        xytext=(ux * text_pt + nudge_x, uy * text_pt + nudge_y),
        xycoords="data",
        textcoords="offset points", fontproperties=prop,
        fontsize=fontsize, color=text_color, ha=ha, va=va, zorder=9)


def fig_e_confusion(data):
    conf = np.asarray(data["aggregate"]["confusion"], dtype=int)
    labels = ["跌", "平", "涨"]
    true_counts = conf.sum(axis=1)
    pred_counts = conf.sum(axis=0)

    # 紧凑的“证据主体 + 结论栏”构图。矩阵放大、合计条贴边，右侧改用统一的
    # 指标标签、大数字和解释句层级，替代散落在右下角的几段短文本。
    fig = plt.figure(figsize=report_figsize(4.20))
    frame(fig, "E / DIRECTION ATLAS / 20 SCORING DAYS",
          "方向判断：多数类机械分，少数信号命中", "0.500", "ACCURACY / 10 OF 20")

    # 九宫格居中偏左；预测列合计在上方，真实行合计在右侧。
    ax = fig.add_axes([0.165, 0.240, 0.510, 0.622])
    ax.set_xlim(0, 3)
    ax.set_ylim(3, 0)
    ax.set_aspect("equal")
    ax.set_facecolor(PAPER)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.set_xticks([])
    ax.set_yticks([])

    for i in range(3):
        for j in range(3):
            n = int(conf[i, j])
            diag = i == j
            if n == 0:
                face = WHITE
                edge = GRID
                ink = "#8EAFCA"
            elif diag:
                face = DEEP
                edge = DEEP
                ink = WHITE
            else:
                face = "#8EAFCA" if n >= 3 else "#EAF2F8"
                edge = "#8EAFCA"
                ink = SIGNAL_DARK
            ax.add_patch(Rectangle(
                (j + 0.025, i + 0.025), 0.95, 0.95,
                facecolor=face, edgecolor=edge, linewidth=0.7))
            ax.text(j + 0.5, i + 0.5, str(n),
                    fontproperties=F_DISPLAY, fontsize=25 if diag else 21,
                    color=ink, ha="center", va="center")

    # `aspect="equal"` 会在给定矩形内二次收缩绘图区，不能再用初始 add_axes
    # 坐标推算柱条位置；直接读取矩阵完成布局后的真实边界，保证柱条严格贴边。
    fig.canvas.draw()
    to_figure = fig.transFigure.inverted()
    x_centers = []
    for j in range(3):
        x_centers.append(to_figure.transform(
            ax.transData.transform((j + 0.5, 0.0)))[0])
    row_y = []
    for i in range(3):
        row_y.append(to_figure.transform(
            ax.transData.transform((0.0, i + 0.5)))[1])
    matrix_left = to_figure.transform(ax.transData.transform((0.0, 0.0)))[0]
    matrix_right = to_figure.transform(ax.transData.transform((3.0, 0.0)))[0]
    matrix_top = to_figure.transform(ax.transData.transform((0.0, 0.0)))[1]
    matrix_bottom = to_figure.transform(ax.transData.transform((0.0, 3.0)))[1]

    for i, lab in enumerate(labels):
        add_font(fig, matrix_left - 0.018, row_y[i], lab, F_CN_BOLD, 13.0, INK,
                 ha="right", va="center")
        add_font(fig, x_centers[i], matrix_bottom - 0.032,
                 lab, F_CN_BOLD, 13.0, INK, ha="center", va="top")
    axis_title_gap = 0.105
    axis_title_gap_y = axis_title_gap * fig.get_figwidth() / fig.get_figheight()
    add_font(fig, matrix_left - axis_title_gap, (matrix_top + matrix_bottom) / 2,
             "真实类别", F_CN_BOLD, 10.0, MUTED,
             ha="center", va="center", rotation=90)
    add_font(fig, (matrix_left + matrix_right) / 2,
             matrix_bottom - axis_title_gap_y,
             "预测类别", F_CN_BOLD, 10.0, MUTED,
             ha="center", va="center")

    # 两组合计条使用同一物理尺度：7px/天，不因上下或左右方向而改变单位长度。
    unit_px = 7.0
    unit_x = unit_px / (fig.get_figwidth() * mf.FIG_DPI)
    unit_y = unit_px / (fig.get_figheight() * mf.FIG_DPI)
    cell_w = (matrix_right - matrix_left) / 3.0
    # ax 的纵轴是 3→0 的反向坐标；格高必须取正，否则圆角路径会整体翻转。
    cell_h = (matrix_top - matrix_bottom) / 3.0

    # 六根合计条采用同一物理厚度：单个矩阵格边长的 67%。轻圆角按像素换算，
    # 避免 fig 坐标系横纵比例不同而把圆角拉成椭圆。
    bar_scale = 0.67
    bar_w = bar_scale * cell_w
    bar_h = bar_scale * cell_h
    radius_y = 0.045 * bar_h
    radius_x = radius_y * cell_w / cell_h

    def rounded_bar(x, y, width, height, color, zorder=8):
        """Fig 坐标中的圆角条，x/y 半径分别换算以保持像素圆角为正圆。"""
        k = 0.5522847498
        rx = min(radius_x, width / 2.0)
        ry = min(radius_y, height / 2.0)
        verts = [
            (x + rx, y), (x + width - rx, y),
            (x + width - rx + k * rx, y),
            (x + width, y + ry - k * ry),
            (x + width, y + ry),
            (x + width, y + height - ry),
            (x + width, y + height - ry + k * ry),
            (x + width - rx + k * rx, y + height),
            (x + width - rx, y + height),
            (x + rx, y + height),
            (x + rx - k * rx, y + height),
            (x, y + height - ry + k * ry),
            (x, y + height - ry),
            (x, y + ry),
            (x, y + ry - k * ry),
            (x + rx - k * rx, y),
            (x + rx, y),
            (x + rx, y),
        ]
        codes = [
            Path.MOVETO, Path.LINETO,
            Path.CURVE4, Path.CURVE4, Path.CURVE4,
            Path.LINETO,
            Path.CURVE4, Path.CURVE4, Path.CURVE4,
            Path.LINETO,
            Path.CURVE4, Path.CURVE4, Path.CURVE4,
            Path.LINETO,
            Path.CURVE4, Path.CURVE4, Path.CURVE4,
            Path.CLOSEPOLY,
        ]
        return PathPatch(
            Path(verts, codes), transform=fig.transFigure,
            facecolor=color, edgecolor="none", alpha=0.95, zorder=zorder)

    # 预测列合计：从矩阵上边缘向上生长，贴边但不压住类别标签。
    top_base = matrix_top + 0.001
    for i, v in enumerate(pred_counts):
        cx = x_centers[i]
        h = v * unit_y
        fig.add_artist(rounded_bar(
            cx - bar_w / 2, top_base, bar_w, h, SEA))
        add_font(fig, cx, top_base + h + 0.007, str(v), F_MONO_BOLD, 10.2,
                 PETROL, ha="center", va="bottom")

    # 真实行合计：从矩阵右边缘向右生长，与三行严格对齐。
    right_base = matrix_right + 0.001
    for v, yy in zip(true_counts, row_y):
        length = v * unit_x
        fig.add_artist(rounded_bar(
            right_base, yy - bar_h / 2, length, bar_h, SEA))
        add_font(fig, right_base + length + 0.006, yy, str(v),
                 F_MONO_BOLD, 10.2, "#173B5E", ha="left", va="center")

    # 用一条“主对角线”把读者引向真正有命中含义的三格。
    ax.plot([0.34, 2.66], [0.34, 2.66], color=WHITE, linewidth=1.0,
            alpha=0.34, linestyle=(0, (2, 4)), zorder=10)

    # 右侧结论区：统一左基线，标签小、数字大、解释句退后。
    # 一条竖向细线把矩阵与结论栏分开，避免数字看起来悬空。
    fig.add_artist(Line2D(
        [0.738, 0.738], [0.225, 0.835], transform=fig.transFigure,
        color=GRID, linewidth=0.65))
    text_x = 0.756
    add_font(fig, text_x, 0.790, "ACCURACY", F_CN_BOLD, 9.8, MUTED)
    add_font(fig, text_x - 0.006, 0.670, "10", F_MONO_BOLD, 45, INK)
    add_font(fig, text_x + 0.108, 0.620, "/ 20", F_MONO_BOLD, 14.5, MUTED)
    add_font(fig, text_x, 0.568, "方向命中", F_CN_BOLD, 10.5, INK)
    add_font(fig, text_x, 0.523, "命中 10 / 未中 10", F_CN, 9.6, MUTED)

    fig.add_artist(Line2D(
        [text_x, 0.955], [0.476, 0.476], transform=fig.transFigure,
        color=GRID, linewidth=0.65))
    add_font(fig, text_x, 0.430, "主对角", F_CN_BOLD, 9.8, PETROL)
    add_font(fig, text_x, 0.385, "命中 10 天", F_CN_BOLD, 10.5, INK)
    # 作为一整行排版，让关系符与两侧文字共享字体度量，避免分隔绘制时互相覆盖。
    add_font(fig, text_x, 0.305, "多数类贡献 > 方向能力",
             F_CN_BOLD, 9.0, PETROL)

    # 画布相对内容向右、向上移动：固定输出画布时，等价于内容向左、向下平移。
    # 这样上下留白相等，同时形成左小右大的水平留白。
    canvas_shift_right_px = 50.0
    canvas_shift_up_px = 31.0
    dx = -canvas_shift_right_px / (fig.get_figwidth() * mf.FIG_DPI)
    dy = -canvas_shift_up_px / (fig.get_figheight() * mf.FIG_DPI)
    for axis in fig.axes:
        box = axis.get_position()
        axis.set_position([box.x0 + dx, box.y0 + dy, box.width, box.height])
    for text in fig.texts:
        x, y = text.get_position()
        text.set_position((x + dx, y + dy))
    for artist in fig.artists:
        if isinstance(artist, Line2D):
            artist.set_xdata(np.asarray(artist.get_xdata()) + dx)
            artist.set_ydata(np.asarray(artist.get_ydata()) + dy)
        elif isinstance(artist, PathPatch):
            path = artist.get_path()
            artist.set_path(Path(path.vertices + np.array([dx, dy]), path.codes))

    mf.save(fig, "fig3-04-方向混淆矩阵.png")


def fig_a_returns(rows):
    dates = [r["date"] for r in rows]
    pnl = np.array([r["pnl"] for r in rows], dtype=float)
    nav = np.array([r["nav"] for r in rows], dtype=float)
    cum = (nav - 1.0) * 100.0
    # 用独立复核文件中已和官方口径闭合的逐日回撤；这里不能再从面板内
    # 首个净值重算峰值，否则会漏掉初始本金 1.0，10/20 会被标成 0.4130%。
    dd = np.array([r["drawdown"] for r in rows], dtype=float) * 100.0
    x = np.arange(len(rows))
    loss_idx = np.flatnonzero(pnl < 0)
    mdd_idx = int(np.argmax(dd))

    fig = plt.figure(figsize=report_figsize(5.65))
    frame(fig, "A / PERFORMANCE BEARING / OFFICIAL SCORING",
          "二十日记分曲线：先回撤，后由尾部日反攻", "+2.08%", "CUM / MAX DD 0.4143%")

    ax1 = fig.add_axes([0.12, 0.46, 0.83, 0.310])
    ax1.set_facecolor(PAPER)

    ax1.fill_between(x, 0, cum, where=cum >= 0, interpolate=True,
                     color=AQUA, alpha=0.12, zorder=1)
    ax1.fill_between(x, 0, cum, where=cum < 0, interpolate=True,
                     color=SIGNAL, alpha=0.10, zorder=1)
    glow_line(ax1, x, cum, DEEP, lw=2.15,
              marker="o", markersize=3.4, markerfacecolor=PAPER,
              markeredgewidth=1.0, markeredgecolor=DEEP)
    ax1.scatter(x[loss_idx], cum[loss_idx], s=48, color=SIGNAL,
                edgecolor=PAPER, linewidth=1.0, zorder=6)
    ax1.axhline(0, color=MUTED, linewidth=0.75, linestyle=(0, (1, 4)), zorder=1)
    # 终值放在终点正上方的净空区，用短引导线连接，避免文字横穿 11/04→11/06
    # 的下降段；精确值仍保留，页眉只承担快速总览。
    ax1.plot([x[-1], x[-1]], [cum[-1] - 0.07, 1.80],
             color=GRID, linewidth=0.6, zorder=4)
    ax1.text(x[-1] - 0.02, 1.72, "+2.0758%", fontproperties=F_MONO_BOLD,
             fontsize=9.2, color=DEEP, ha="right", va="center", zorder=12)
    ax1.annotate("11/04 单日 +0.8668%", xy=(17, cum[17]),
                 xytext=(-10.5, 0), textcoords="offset points",
                 fontproperties=F_CN, fontsize=KEY_CALLOUT_SIZE, color=SIGNAL_DARK,
                 ha="right", va="center", zorder=15,
                 arrowprops=dict(arrowstyle="-|>", mutation_scale=7.8,
                                 lw=0.8, color=SIGNAL_DARK,
                                 shrinkA=2.0, shrinkB=0.0,
                                 zorder=15))
    ax1.set_ylabel("累计收益 %", fontproperties=F_CN, fontsize=AXIS_SIZE, color=MUTED)
    ax1.set_ylim(min(cum.min() - 0.24, -0.62), 3.00)
    ax1.set_xlim(-0.55, len(rows) - 0.55)
    ax1.set_xticks([])
    style_ax(ax1, "y")

    # 仓位制度单独成轨，不再用背景色块。轨与上图的日期严格对齐，
    # 读者先看到“仓位阶段”，再在下方读收益和回撤。
    ax_pos = fig.add_axes([0.12, 0.815, 0.83, 0.085], sharex=ax1)
    ax_pos.set_facecolor(PAPER)
    ax_pos.set_ylim(0, 1)
    ax_pos.axis("off")
    for start, end, label, span, face, ink in [
            (0, 2, "±2", "D1–D3", "#D9E0E6", DEEP),
            (3, 3, "±8", "D4", "#D9E0E6", DEEP),
            (4, 18, "±10", "D5–D19", "#C7DCEB", DEEP),
            (19, 19, "+40", "D20", "#5486AD", WHITE)]:
        ax_pos.add_patch(Rectangle(
            (start - 0.48, 0.06), end - start + 0.96, 0.88,
            facecolor=face, edgecolor=PAPER, linewidth=1.2, zorder=1))
        if start == end == 19:
            # 单日色块容不下整行标签：仓位写在色块上沿，日期写在下沿。
            ax_pos.annotate("+40", xy=(19, 0.94), xytext=(0, 2),
                            textcoords="offset points",
                            fontproperties=F_MONO_BOLD, fontsize=KEY_CALLOUT_SIZE,
                            color=INK, ha="center", va="bottom",
                            clip_on=False, zorder=3)
            ax_pos.annotate("D20", xy=(19, 0.06), xytext=(0, -2),
                            textcoords="offset points",
                            fontproperties=F_MONO, fontsize=9.0,
                            color=MUTED, ha="center", va="top",
                            clip_on=False, zorder=3)
        else:
            ax_pos.text((start + end) / 2.0, 0.67, label,
                        fontproperties=F_MONO_BOLD, fontsize=KEY_CALLOUT_SIZE,
                        color=ink, ha="center", va="center", zorder=2)
            ax_pos.text((start + end) / 2.0, 0.27, span,
                        fontproperties=F_MONO, fontsize=7.5,
                        color=MUTED, ha="center", va="center", zorder=2)
    add_font(fig, 0.12, 0.903,
             "目标仓位安排（%）  /  多空方向随信号",
             F_CN_BOLD, 8.2, MUTED, va="bottom")

    ax2 = fig.add_axes([0.12, 0.095, 0.83, 0.285], sharex=ax1)
    ax2.set_facecolor(PAPER)
    ax2.fill_between(x, 0, dd, color=SIGNAL, alpha=0.16, linewidth=0, zorder=1)
    glow_line(ax2, x, dd, SIGNAL, lw=1.65,
              marker="o", markersize=3.0, markerfacecolor=PAPER,
              markeredgewidth=0.9, markeredgecolor=SIGNAL)
    ax2.annotate("10/20 · %.4f%%" % dd[mdd_idx], xy=(mdd_idx, dd[mdd_idx]),
                 xytext=(mdd_idx, 0.55), textcoords="data",
                 fontproperties=F_MONO_BOLD, fontsize=KEY_CALLOUT_SIZE, color=SIGNAL_DARK,
                 ha="center", va="center",
                 arrowprops=dict(arrowstyle="-", lw=0.55, color=GRID,
                                 shrinkA=2.0, shrinkB=2.0))
    ax2.set_ylabel("回撤 %", fontproperties=F_CN, fontsize=AXIS_SIZE, color=MUTED)
    ax2.set_ylim(0, max(dd) * 1.42)
    tick_idx = [0, 4, 8, 12, 19]
    ax2.set_xticks(tick_idx)
    ax2.set_xticklabels([short_date(dates[i]) for i in tick_idx])
    style_ax(ax2, "y")
    # 共享横轴后，上方日期标签是在 style_ax(ax1) 之后才生成的；这里显式
    # 统一样式，保证上下两组日期的字族、字号、颜色与字重完全一致。
    for axis in (ax1, ax2):
        axis.tick_params(axis="x", length=0, pad=4, colors=MUTED)
        for lab in axis.get_xticklabels():
            lab.set_fontproperties(F_MONO)
            lab.set_fontsize(TICK_SIZE)
            lab.set_color(MUTED)
            lab.set_fontweight("normal")
    # 保留 style_ax 的原始细灰轴线，仅提升层级；回撤为零时曲线与
    # 圆点仍不会盖过轴线，但不再额外叠一条深色基线。
    ax2.spines["bottom"].set_zorder(50)

    mf.save(fig, "fig3-05-累计收益与回撤.png")


def official_score_trajectory():
    rows = []
    for rec in mf.official_tables():
        by = rec["by"]
        if "总分" not in by or "综合排名" not in by:
            continue
        score = rec["me"].get(by["总分"])
        rank = rec["me"].get(by["综合排名"])
        if score is None or rank is None:
            continue
        rows.append({
            "days": int(rec["days"]),
            "score": float(score),
            "rank": int(round(float(rank))),
        })
    if len(rows) != 9:
        raise RuntimeError("总分/名次应覆盖 D12–D20 九轮，实际 %d 轮" % len(rows))
    return rows


def fig_b_score_rank(rows):
    d = [r["days"] for r in rows]
    score = [r["score"] for r in rows]
    rank = [r["rank"] for r in rows]

    fig = plt.figure(figsize=report_figsize(5.50))
    frame(fig, "B / RANK FIELD / OFFICIAL TABLES D12–D20",
          "总分与名次：分数变化不等于相对位置变化", "94.8585 / #6",
          "FINAL / 267 QUALIFIED")

    ax1 = fig.add_axes([0.12, 0.535, 0.83, 0.385])
    ax1.set_facecolor(PAPER)
    ax1.fill_between(d, min(score) - 0.8, score, color=MIST, alpha=0.52, zorder=1)
    glow_line(ax1, d, score, PETROL, lw=2.0,
              marker="o", markersize=3.8, markerfacecolor=PAPER,
              markeredgewidth=1.0, markeredgecolor=PETROL)
    ax1.scatter([13], [score[1]], s=88, color=SIGNAL, edgecolor=PAPER,
                linewidth=1.4, zorder=7)
    ax1.plot([d[0], 13], [score[0], score[0]], color=GRID, linewidth=0.65,
             linestyle=(0, (2, 3)), zorder=2)
    ax1.annotate("", xy=(13, score[1]), xytext=(13, score[0]),
                 arrowprops=dict(arrowstyle="-|>", lw=1.0, color=PETROL,
                                 shrinkA=0, shrinkB=4))
    ax1.text(13.1618, score[0] - 0.260, "单轮变化",
             fontproperties=F_CN_BOLD, fontsize=10.5, color=SIGNAL_DARK,
             ha="left", va="center")
    ax1.text(13.0948, score[0] - 0.624, "−2.0838 分",
             fontproperties=F_CN_BOLD, fontsize=10.5, color=SIGNAL_DARK,
             ha="left", va="center")
    offset_text(
        ax1, fig, 19, score[-2], "95.6791", 21.769, 10.000,
        fontproperties=F_MONO_BOLD, fontsize=10.5, color=MUTED,
        ha="center", va="baseline")
    offset_text(
        ax1, fig, 20, score[-1], "94.8585", -19.743, -15.000,
        fontproperties=F_MONO_BOLD, fontsize=10.5, color=PETROL,
        ha="center", va="baseline")
    ax1.set_ylabel("总分", fontproperties=F_CN, fontsize=AXIS_SIZE, color=MUTED)
    ax1.set_ylim(min(score) - 0.35, max(score) + 0.35)
    ax1.set_xticks([])
    style_ax(ax1, "y")

    ax2 = fig.add_axes([0.12, 0.095, 0.83, 0.345], sharex=ax1)
    ax2.set_facecolor(PAPER)
    glow_line(ax2, d, rank, SIGNAL, lw=1.8,
              marker="s", markersize=3.5, markerfacecolor=PAPER,
              markeredgewidth=1.0, markeredgecolor=SIGNAL)
    ax2.invert_yaxis()
    rank_offsets = {
        12: (0.194, -9.0),
        13: (11.452, 10.0),
        14: (0.387, -9.0),
        15: (0.000, -9.0),
        16: (0.000, -9.0),
        17: (0.000, -9.0),
        18: (0.155, -9.0),
        19: (0.000, -9.0),
        20: (-0.310, 10.0),
    }
    for day, rk in zip(d, rank):
        dx, dy = rank_offsets[day]
        offset_text(
            ax2, fig, day, rk, str(rk), dx, dy,
            fontproperties=F_MONO_BOLD, fontsize=10.5,
            color=SIGNAL_DARK if day in (13, 20) else MUTED,
            ha="center", va="baseline")
    ax2.axvline(18, color=GRID, linewidth=0.6, linestyle=(0, (2, 3)))
    ax2.text(16.69998, 3.260, "11/04 分数",
             fontproperties=F_CN_BOLD, fontsize=10.5, color=MUTED,
             ha="left", va="baseline")
    ax2.text(18.25000, 3.260, "名次不动",
             fontproperties=F_CN_BOLD, fontsize=10.5, color=MUTED,
             ha="left", va="baseline")
    ax2.annotate(
        "", xy=(18.109, 2.235), xytext=(18.109, 2.891),
        arrowprops=dict(arrowstyle="-|>", lw=0.75, color=MUTED,
                        mutation_scale=6, shrinkA=0, shrinkB=0),
        zorder=10)
    ax2.set_ylabel("综合名次", fontproperties=F_CN, fontsize=AXIS_SIZE, color=MUTED)
    ax2.set_ylim(max(rank) + 1.0, min(rank) - 1.0)
    ax2.set_yticks([4, 6, 8, 10, 12, 14])
    ax2.set_xticks(d)
    ax2.set_xticklabels(["D%d" % v for v in d])
    style_ax(ax2, "y")

    mf.save(fig, "fig3-06-总分与名次轨迹.png")


def load_ab_rows():
    with open(AB_PATH, encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        r["_a"] = float(r["cum_A"]) * 100.0
        r["_b"] = float(r["cum_B"]) * 100.0
        r["_score"] = float(r["score_full"])
    return rows


def key_of(r):
    return (r["kd"], r["threshold"], r["floor"], r["jump_pos"], r["anchor_mode"])


def fig_f_stability(rows):
    cur = next(r for r in rows if key_of(r) == ("0.4", "0.02", "0.1", "0.4", "dev"))
    s3 = next(r for r in rows if key_of(r) == ("0.4", "0.015", "0.1", "0.4", "dev"))
    s5 = next(r for r in rows if key_of(r) == ("0.4", "0.02", "0.01", "0.4", "dev"))
    s7 = next(r for r in rows if key_of(r) == ("0.4", "0.02", "0.2", "0.4", "dev"))
    best = max(rows, key=lambda r: r["_score"])

    fig = plt.figure(figsize=report_figsize(4.95))
    frame(fig, "F / PARAMETER FIELD / 320 CONFIGURATIONS",
          "两个分窗互为镜子，却不支持同一组参数", "320 × 2",
          "CONFIG / ADJACENT TABLES")
    ax = fig.add_axes([0.12, 0.145, 0.83, 0.80])
    ax.set_facecolor(PAPER)

    ax.axvspan(cur["_a"], max(r["_a"] for r in rows) + 0.06,
               color=MIST, alpha=0.18, zorder=0)
    ax.axhline(cur["_b"], color=GRID, linewidth=0.9, linestyle=(0, (2, 3)), zorder=1)
    ax.axvline(cur["_a"], color=GRID, linewidth=0.9, linestyle=(0, (2, 3)), zorder=1)

    xs = np.array([r["_a"] for r in rows])
    ys = np.array([r["_b"] for r in rows])
    ax.scatter(xs, ys, s=44, color=SEA, alpha=0.10, edgecolors="none", zorder=2)
    ax.scatter(xs, ys, s=13, color=PETROL, alpha=0.62, edgecolors="none", zorder=3)

    # 标签排布：S7 收到方块下方、S5 收到菱形左下（原来横穿 (-0.23, 1.12)
    # 那个点）、网格最优放到五角星正上方，其余两张顺带改用同一条像素级牵线。
    marks = [
        # 行, 标签, 名次, 颜色, marker, 标签偏移(pt), ha, va, 标记半径(pt)
        (cur, "现状", "181 / 191", DEEP, "o", (-37, 20), "center", "center", 5.6),
        (s3, "S3", "181 / 071", SIGNAL, "^", (-29, 23), "center", "center", 5.6),
        (s5, "S5", "021 / 281", AQUA, "D", (-16, -18), "right", "center", 5.6),
        (s7, "S7", "261 / 081", "#285F8F", "s", (0, -20), "center", "top", 5.6),
        (best, "网格最优", "061 / 061", GOLD, "*", (0, 22), "center", "bottom", 7.3),
    ]
    labels = []
    for r, label, ranks, color, marker, off, ha, va, radius in marks:
        ax.scatter([r["_a"]], [r["_b"]], s=170 if marker == "*" else 92,
                   marker=marker, color=color, edgecolor=PAPER, linewidth=1.5,
                   zorder=8)
        text = ax.annotate("%s\n%s" % (label, ranks), xy=(r["_a"], r["_b"]),
                           xytext=off, textcoords="offset points",
                           fontproperties=F_CN_BOLD,
                           fontsize=10.6,
                           color=color, ha=ha, va=va, multialignment="center",
                           zorder=9)
        labels.append((text, r["_a"], r["_b"], radius, color))

    ax.set_xlabel("A 段累计收益（%）", fontproperties=F_CN, fontsize=AXIS_SIZE, color=MUTED)
    ax.set_ylabel("B 段累计收益（%）", fontproperties=F_CN, fontsize=AXIS_SIZE, color=MUTED)
    style_ax(ax, "both")

    fig.canvas.draw()  # 先排版，再按实际文字盒子量牵引线
    for text, x, y, radius, color in labels:
        leader(ax, fig, text, x, y, radius, color,
               text_gap=1.0, mark_gap=1.0)

    mf.save(fig, "fig3-09-320组分窗稳定性.png")


def fig_c_decoupling(rows):
    err = np.array([abs(r["pred"] - r["settle"]) for r in rows], dtype=float)
    pnl = np.array([r["pnl"] for r in rows], dtype=float) * 100.0
    correct = np.array([r["predicted_class"] == r["true_class"] for r in rows])
    key_days = {"2026-10-16", "2026-10-20", "2026-11-02",
                "2026-11-04", "2026-11-05", "2026-11-06"}

    fig = plt.figure(figsize=report_figsize(4.95))
    frame(fig, "C / TWO LEDGERS / ERROR × RETURN",
          "价格误差与策略收益：同一天，两本账", "+2.08%",
          "CUM RETURN / 15 WINNING DAYS")
    ax = fig.add_axes([0.12, 0.145, 0.83, 0.80])
    ax.set_facecolor(PAPER)
    ax.axhspan(0, 1.2, color=MIST, alpha=0.18, zorder=0)
    ax.axhspan(-0.7, 0, color="#C7DCEB", alpha=0.20, zorder=0)
    ax.axhline(0, color=MUTED, linewidth=0.9, linestyle=(0, (2, 3)), zorder=1)

    series = [
        (correct, CORRECT_COMPARE, "方向正确", "o"),
        (~correct, WRONG, "方向错误", "o"),
    ]
    for sel, color, label, marker in series:
        ax.scatter(err[sel], pnl[sel], s=92, color=color, alpha=0.10,
                   edgecolors="none", zorder=2)
        ax.scatter(err[sel], pnl[sel], s=44, color=color, alpha=0.88,
                   edgecolors=PAPER, linewidth=0.8, zorder=4, label=label)

    # 固定长度引线先换算成数据坐标；因此必须先锁定坐标范围，避免随后
    # 自动缩放把等长 point 线段重新拉伸。
    ax.set_xlim(-0.25, max(err) + 0.65)
    ax.set_ylim(min(pnl) - 0.16, max(pnl) + 0.16)
    callouts = {
        "2026-10-16": "right", "2026-10-20": "down",
        "2026-11-02": "down", "2026-11-04": "down",
        "2026-11-05": "left", "2026-11-06": "up-right",
    }
    callout_nudges = {
        "2026-10-16": (1.100, 0.776),
        "2026-10-20": (0.000, 0.684),
        "2026-11-02": (0.000, 0.684),
        "2026-11-04": (0.000, 0.684),
        "2026-11-05": (-1.000, 0.776),
        "2026-11-06": (1.100, -0.031),
    }
    for r in rows:
        if r["date"] not in key_days:
            continue
        i = rows.index(r)
        fixed_length_leader(
            ax, fig, err[i], pnl[i], short_date(r["date"]),
            callouts[r["date"]], GRID, fontsize=12.0,
            text_nudge=callout_nudges[r["date"]])

    upper_transform = (
        ax.transAxes
        + ScaledTranslation(-10.630 / 72.0, -5.035 / 72.0,
                            fig.dpi_scale_trans)
    )
    lower_transform = (
        ax.transAxes
        + ScaledTranslation(-1.678 / 72.0, -4.476 / 72.0,
                            fig.dpi_scale_trans)
    )
    ax.text(0.985, 0.985, "高误差 / 高收益", transform=upper_transform,
            fontproperties=F_CN, fontsize=9.2, color=PETROL,
            ha="right", va="top")
    ax.text(0.985, 0.06, "高误差 / 地板亏损", transform=lower_transform,
            fontproperties=F_CN, fontsize=9.2, color=SIGNAL_DARK,
            ha="right", va="bottom")
    ax.set_xlabel("绝对价格误差（美元/桶）", fontproperties=F_CN, fontsize=AXIS_SIZE, color=MUTED)
    ax.set_ylabel("单日策略收益率（%）", fontproperties=F_CN, fontsize=AXIS_SIZE, color=MUTED)
    leg = ax.legend(loc="upper left", bbox_to_anchor=(0, 0.982),
                    frameon=False, ncol=2, handletextpad=0.35,
                    columnspacing=1.0, borderaxespad=0)
    for txt, (_, color, _, _) in zip(leg.get_texts(), series):
        txt.set_fontproperties(F_CN)
        txt.set_fontsize(9.0)
        txt.set_color(color)
    style_ax(ax, "both")
    mf.save(fig, "fig3-10-预测误差与策略收益.png")


def fig_d_prices(rows):
    dates = [r["date"] for r in rows]
    x = np.arange(len(rows))
    settle = np.array([r["settle"] for r in rows], dtype=float)
    pred = np.array([r["pred"] for r in rows], dtype=float)
    anchor = np.array([r["anchor"] for r in rows], dtype=float)

    # 保持绘图区原有物理高度，只削掉画布上下的大块空白。
    # 原版 4.95 in 画布在绘图区外上下各留约 0.27/0.56 in；
    # 改为 4.20 in，并把坐标轴拉伸到 94.3% 画高，版心宽度和字号不变。
    fig = plt.figure(figsize=report_figsize(4.20))
    frame(fig, "D / PRICE LEVEL / ANCHOR → SUBMIT → SETTLE",
          "价格水平：预测贴锚，结算决定误差", "94.62—117.64",
          "SETTLEMENT RANGE / 20 DAYS")
    ax = fig.add_axes([0.12, 0.0476, 0.83, 0.9429])
    ax.set_facecolor(PAPER)
    ax.fill_between(x, pred, settle, color=SIGNAL, alpha=0.10, zorder=1)

    ax.plot(x, anchor, color=MUTED, linewidth=1.1, linestyle=(0, (3, 3)),
            zorder=2, marker="^", markersize=3.0, markerfacecolor=PAPER,
            markeredgewidth=0.8)
    glow_line(ax, x, settle, DEEP, lw=1.9,
              marker="o", markersize=3.2, markerfacecolor=PAPER,
              markeredgewidth=0.9, markeredgecolor=DEEP)
    glow_line(ax, x, pred, SIGNAL, lw=1.55,
              marker="s", markersize=3.0, markerfacecolor=PAPER,
              markeredgewidth=0.8, markeredgecolor=SIGNAL)

    callouts = []
    for idx, text, off, color, ha, target, line_spacing in [
            (15, "11/02\n新合约锚", (-28, -27.2), MUTED, "center", "center", 1.04),
            (19, "11/06\n100.60", (-7, 33.6), SIGNAL_DARK, "center", "top-center", 1.06)]:
        y = settle[idx] if idx != 19 else pred[idx]
        label = ax.annotate(text, xy=(idx, y), xytext=off, textcoords="offset points",
                            fontproperties=F_CN_BOLD, fontsize=12.0, color=color,
                            ha=ha, va="center", linespacing=line_spacing)
        callouts.append((label, idx, y, color, target))

    ax.set_ylabel("价格（美元/桶）", fontproperties=F_CN, fontsize=AXIS_SIZE, color=MUTED)
    tick_idx = [0, 4, 8, 12, 15, 19]
    ax.set_xticks(tick_idx)
    ax.set_xticklabels([short_date(dates[i]) for i in tick_idx])
    ax.set_xlim(-0.35, len(rows) - 0.4)
    y_lo = min(settle.min(), pred.min(), anchor.min()) - 1.4
    y_hi = max(settle.max(), pred.max(), anchor.max()) + 1.4
    ax.set_ylim(y_lo, y_hi)
    style_ax(ax, "y")

    handles = [
        Line2D([], [], color=MUTED, linewidth=1.1, linestyle=(0, (3, 3)),
               marker="^", markersize=3.0, markerfacecolor=PAPER,
               markeredgewidth=0.8, label="ANCHOR"),
        Line2D([], [], color=DEEP, linewidth=1.9,
               marker="o", markersize=3.2, markerfacecolor=PAPER,
               markeredgewidth=0.9, markeredgecolor=DEEP, label="SUBMIT"),
        Line2D([], [], color=SIGNAL, linewidth=1.55,
               marker="s", markersize=3.0, markerfacecolor=PAPER,
               markeredgewidth=0.8, markeredgecolor=SIGNAL, label="SETTLE"),
    ]
    # 95–100 的中点为 97.5；整组图例以该高度为垂直中心，横向略向右移。
    legend_y = (97.5 - y_lo) / (y_hi - y_lo)
    leg = ax.legend(handles=handles, loc="center left",
                    bbox_to_anchor=(0.03, legend_y), frameon=False,
                    ncol=3, handlelength=1.55, handletextpad=0.45,
                    columnspacing=1.25, borderaxespad=0)
    for txt, color in zip(leg.get_texts(), (MUTED, SIGNAL_DARK, PETROL)):
        txt.set_fontproperties(F_MONO_BOLD)
        txt.set_fontsize(9.0)
        txt.set_color(color)

    fig.canvas.draw()
    for label, idx, y, color, target in callouts:
        straight_leader(ax, fig, label, idx, y, color, target=target,
                        marker_size_pt=3.0 if idx == 19 else 3.2)
    mf.save(fig, "fig3-11-预测价格与锚点.png")


def main():
    data, rows = load_daily()
    fig_e_confusion(data)
    fig_a_returns(rows)
    fig_b_score_rank(official_score_trajectory())
    fig_f_stability(load_ab_rows())
    fig_c_decoupling(rows)
    fig_d_prices(rows)
    print("Academic Blue：A–F 六张主图已完成。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
