#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fig. 4-1: the daily submission feedback loop in Academic Blue."""
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import academic_blue_theme as AB  # noqa: E402

AB.install()


def main():
    fig = plt.figure(figsize=(AB.FIG_W, 5.9))
    ax = fig.add_axes([0.025, 0.012, 0.95, 0.982])
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.axis("off")

    lanes = [
        (17.0, "数据源", "数据源", "PIT 输入"),
        (34.5, "daily.py", "daily.py", "两圈决策"),
        (52.0, "EventAgent", "Event", "Agent · 登记"),
        (69.5, "人工提交", "人工提交", "截至 12:00"),
        (87.0, "官方表", "官方表", "结算与评分"),
    ]
    centers = {key: x for x, key, _, _ in lanes}

    # Narrow lane fields leave a clean gutter for labels and avoid text crossing
    # the participant separators.
    for i, (x, _, title, subtitle) in enumerate(lanes):
        face = AB.LIGHT if i % 2 == 0 else AB.WHITE
        ax.add_patch(FancyBboxPatch(
            (x - 7.85, 5.5), 15.7, 83.2,
            boxstyle="round,pad=0.02,rounding_size=0.85",
            facecolor=face, edgecolor=AB.GRID if i % 2 else "none",
            linewidth=0.65, zorder=0))

        ax.add_patch(Rectangle(
            (x - 8.05, 90.0), 16.1, 8.5,
            facecolor=AB.NAVY if i in (1, 4) else AB.BLUE,
            edgecolor="none", zorder=2))
        ax.text(x, 95.5, title, ha="center", va="center",
                color=AB.WHITE, fontsize=12.2, fontweight="bold", zorder=3)
        ax.text(x, 92.2, subtitle, ha="center", va="center",
                color=AB.PALE, fontsize=10.2, zorder=3)

    # Time gutter is deliberately separated from the five participant lanes.
    ax.plot([9.1, 9.1], [5.5, 88.7], color=AB.GRID, lw=0.8, zorder=1)
    ax.text(3.0, 84.0, "北京时间", ha="center", va="center",
            fontsize=9.5, color=AB.MUTED, zorder=3)

    def time_mark(y, label):
        ax.plot([8.75, 9.1], [y, y], color=AB.SOFT, lw=1.0, zorder=2)
        if label:
            ax.text(8.55, y, label, ha="right", va="center",
                    fontsize=10.3, color=AB.MUTED, zorder=3)

    def arrow(y, source, target, label, *, color=AB.MEDIUM, dashed=False,
              label_y=1.55):
        x0, x1 = centers[source], centers[target]
        if dashed:
            direction = 1 if x1 > x0 else -1
            tip_start = x1 - direction * 4.2
            ax.plot([x0, tip_start], [y, y], color=color, lw=1.65,
                    linestyle=(0, (4.0, 3.0)), dash_capstyle="butt", zorder=3)
            ax.add_patch(FancyArrowPatch(
                (tip_start, y), (x1, y), arrowstyle="-|>",
                mutation_scale=10.5, lw=1.65, color=color,
                linestyle="-", shrinkA=0, shrinkB=1.5, zorder=3))
        else:
            ax.add_patch(FancyArrowPatch(
                (x0, y), (x1, y), arrowstyle="-|>", mutation_scale=10.5,
                lw=1.65, color=color, linestyle="-",
                shrinkA=1.5, shrinkB=1.5, zorder=3))
        ax.text((x0 + x1) / 2, y + label_y, label,
                ha="center", va="bottom", fontsize=11.0, color=AB.INK,
                zorder=5,
                bbox=dict(boxstyle="round,pad=0.28", facecolor=AB.WHITE,
                          edgecolor="none", alpha=0.97))

    # Morning input and the event layer's read-only branch.
    time_mark(81, "08:00")
    arrow(81, "数据源", "daily.py", "PIT 日线 / 新闻")

    time_mark(74, "")
    arrow(74, "daily.py", "EventAgent", "新闻 → 事件卡",
          color=AB.SOFT, dashed=True)

    time_mark(67, "")
    arrow(67, "EventAgent", "daily.py", "只登记，不改数值",
          color=AB.SOFT, dashed=True)

    # Two decision loops. The hand-off caption lives in the inter-lane gutter,
    # while human action is a separate card instead of a crossed-out label.
    time_mark(57, "10:00")
    arrow(57, "daily.py", "人工提交", "圈 1 卡面")

    time_mark(50, "10:30")
    ax.add_patch(FancyBboxPatch(
        (centers["人工提交"] - 7.0, 47.2), 14.0, 5.6,
        boxstyle="round,pad=0.04,rounding_size=0.55",
        facecolor=AB.PALE, edgecolor=AB.SOFT, linewidth=0.8, zorder=4))
    ax.text(centers["人工提交"], 50.0, "主提交\n照抄 · 登记",
            ha="center", va="center", fontsize=10.4, color=AB.NAVY,
            linespacing=1.22, zorder=5)

    time_mark(41, "11:40")
    arrow(41, "daily.py", "人工提交", "圈 2 复核", color=AB.BLUE)

    time_mark(33, "12:00")
    arrow(33, "人工提交", "daily.py", "提交登记", color=AB.BLUE)

    # Post-settlement feedback closes the loop below the event branch.
    time_mark(25, "15:08")
    arrow(25, "官方表", "daily.py", "官方结算表落地", color=AB.NAVY)

    time_mark(17, "")
    arrow(17, "官方表", "daily.py", "影子评分回灌",
          color=AB.NAVY, dashed=True)

    time_mark(9, "次日")
    arrow(9, "官方表", "daily.py", "次日锚点回灌",
          color=AB.NAVY, dashed=True)

    ax.text(
        9.35, 2.4,
        "注：12:00 后只追加、不回写；漏交按“报锚 + 空仓”处理。",
        ha="left", va="center", fontsize=9.8, color=AB.MUTED, zorder=3)

    AB.save(fig, "daily_loop")


if __name__ == "__main__":
    main()
