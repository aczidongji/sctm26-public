#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared Academic Blue visual system for every report figure.

The figures are designed at their final 14.0 cm report width.  PNG is the
preview format (300 dpi); SVG is the editable delivery format.  Keeping the
design width equal to the embedded width prevents labels from shrinking after
the figure has been checked.
"""
from pathlib import Path

import matplotlib as mpl
import matplotlib.font_manager as fm
import matplotlib.pyplot as plt
from lxml import etree
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
FIG_DIR = ROOT / "docs" / "报告" / "figures"
SRC_DIR = FIG_DIR / "src"

REPORT_WIDTH_CM = 14.0
FIG_W = REPORT_WIDTH_CM / 2.54
FIG_DPI = 300

# Strict single-hue palette.  Series are distinguished by luminance and line
# style; the semantic ordering is shared by every generator.
NAVY = "#173B5E"
BLUE = "#285F8F"
MEDIUM = "#5486AD"
SOFT = "#8EAFCA"
PALE = "#C7DCEB"
LIGHT = "#EAF2F8"
GRAY = "#65717D"
GRID = "#D9E0E6"
WHITE = "#FFFFFF"
INK = NAVY
MUTED = GRAY

# Explicit, reproducible vertical white-margin crops. Values are pixels on the
# 300 dpi canvas. They are applied identically to PNG and SVG, never by scaling
# or horizontal cropping.
VERTICAL_CROPS = {
    "fig3-06-总分与名次轨迹": {"top": 102, "bottom": 89},
    "leverage_quarterly": {"top": 79, "bottom": 0},
    "fig3-10-预测误差与策略收益": {"top": 60, "bottom": 83},
}

PNG_CROP_SAVE = {"compress_level": 6, "optimize": True}

FONT_CJK = "Noto Sans CJK SC"       # Source Han Sans / 思源黑体 compatible
FONT_LATIN = "Liberation Sans"       # Arial-compatible metric fallback
FONT_MATH = "STIXGeneral"            # STIX math-compatible fallback
FONT_STACK = [FONT_LATIN, FONT_CJK, FONT_MATH, "DejaVu Sans"]

MIN_PT = 9.0


def install():
    """Install the shared rcParams and deterministic export settings."""
    families = {f.name for f in fm.fontManager.ttflist}
    missing = [f for f in (FONT_CJK, FONT_LATIN, FONT_MATH) if f not in families]
    if missing:
        raise RuntimeError("Academic Blue 字体缺失：%s" % ", ".join(missing))

    mpl.rcParams.update({
        "text.usetex": False,
        "font.family": FONT_STACK,
        "font.sans-serif": FONT_STACK,
        "mathtext.fontset": "stix",
        "axes.unicode_minus": False,
        "font.size": 10.5,
        "text.color": NAVY,
        "axes.titlesize": 12.5,
        "axes.titleweight": "bold",
        "axes.titlecolor": NAVY,
        "axes.labelsize": 10.5,
        "axes.labelweight": "normal",
        "xtick.labelsize": 10.0,
        "ytick.labelsize": 10.0,
        "legend.fontsize": 10.0,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.spines.left": True,
        "axes.spines.bottom": True,
        "axes.edgecolor": GRID,
        "axes.linewidth": 0.8,
        "axes.labelcolor": INK,
        "xtick.color": GRAY,
        "ytick.color": GRAY,
        "xtick.major.width": 0.8,
        "ytick.major.width": 0.8,
        "xtick.major.size": 3.5,
        "ytick.major.size": 3.5,
        "grid.color": GRID,
        "grid.linewidth": 0.65,
        "grid.alpha": 0.72,
        "grid.linestyle": "-",
        "lines.linewidth": 1.8,
        "lines.markersize": 5.0,
        "patch.linewidth": 0.8,
        "figure.facecolor": WHITE,
        "axes.facecolor": WHITE,
        "savefig.facecolor": WHITE,
        "savefig.edgecolor": WHITE,
        "savefig.transparent": False,
        "svg.fonttype": "none",
        "svg.hashsalt": "academic-blue-20261112",
        "figure.autolayout": False,
    })


def style_axes(ax, grid_axis="y"):
    """Apply the common academic plotting surface without imposing a template."""
    ax.set_facecolor(WHITE)
    ax.grid(axis=grid_axis, color=GRID, linewidth=0.65, alpha=0.72)
    ax.set_axisbelow(True)
    ax.tick_params(length=3.5, width=0.8, colors=GRAY, pad=5)
    for label in list(ax.get_xticklabels()) + list(ax.get_yticklabels()):
        label.set_color(INK)
        label.set_fontsize(max(MIN_PT, label.get_fontsize()))
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_visible(True)
        ax.spines[side].set_color(GRID)
        ax.spines[side].set_linewidth(0.8)


def enforce_min_text(fig, min_pt=MIN_PT):
    """Prevent accidentally unreadable micro-labels in the final embedded size."""
    for text in fig.findobj(mpl.text.Text):
        if text.get_text() and text.get_visible():
            text.set_fontsize(max(min_pt, float(text.get_fontsize())))
            if text.get_color() in ("black", "#000000", "#000"):
                text.set_color(NAVY)


def apply_vertical_crop(png, svg, stem):
    """Crop only stored top/bottom white margins from an existing PNG/SVG pair.

    PNG pixels are copied without resampling.  The PNG encoder uses level 6
    plus optimize, which is lossless; it only avoids the 9–12 MB files produced
    by ``compress_level=0`` after a pixel-identical crop.
    """
    crop = VERTICAL_CROPS.get(stem)
    if not crop:
        return False

    png = Path(png)
    svg = Path(svg)
    top = crop["top"]
    bottom = crop["bottom"]
    with Image.open(png) as opened:
        image = opened.copy()
    width, height = image.size
    if top + bottom >= height:
        raise ValueError(f"invalid vertical crop for {stem}")
    icc = image.info.get("icc_profile")
    save_kwargs = dict(PNG_CROP_SAVE)
    if icc:
        save_kwargs["icc_profile"] = icc
    image.crop((0, top, width, height - bottom)).save(png, **save_kwargs)

    tree = etree.parse(str(svg))
    root = tree.getroot()
    view_box = [float(v) for v in root.get("viewBox").split()]
    scale_y = view_box[3] / height
    new_box = (
        view_box[0],
        view_box[1] + top * scale_y,
        view_box[2],
        view_box[3] - (top + bottom) * scale_y,
    )
    root.set(
        "viewBox",
        " ".join(f"{value:.9f}".rstrip("0").rstrip(".") for value in new_box),
    )
    root.set("height", f"{new_box[3]:.9f}pt")
    tree.write(str(svg), encoding="utf-8", xml_declaration=True)
    return True


def save(fig, stem, out_dir=FIG_DIR, min_pt=MIN_PT):
    """Save one identical SVG/PNG pair at the final report width."""
    out_dir = Path(out_dir)
    src_dir = out_dir / "src"
    out_dir.mkdir(parents=True, exist_ok=True)
    src_dir.mkdir(parents=True, exist_ok=True)
    # Materialize lazily-created tick labels before applying the shared floor.
    fig.canvas.draw()
    enforce_min_text(fig, min_pt)
    fig.canvas.draw()
    fig.patch.set_facecolor(WHITE)
    fig.set_facecolor(WHITE)
    png = out_dir / f"{stem}.png"
    svg = src_dir / f"{stem}.svg"
    fig.savefig(png, dpi=FIG_DPI, facecolor=WHITE, edgecolor=WHITE,
                transparent=False, bbox_inches=None)
    fig.savefig(svg, format="svg", facecolor=WHITE, edgecolor=WHITE,
                transparent=False, bbox_inches=None)
    crop = apply_vertical_crop(png, svg, stem)
    plt.close(fig)
    crop_note = ""
    if crop:
        crop_spec = VERTICAL_CROPS[stem]
        crop_note = " | crop y=%d+%dpx" % (
            crop_spec["top"], crop_spec["bottom"])
    print("  %-40s %d dpi | %s%s" % (png.name, FIG_DPI, svg.name, crop_note))
    return png, svg
