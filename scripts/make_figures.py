#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_figures.py：为复赛报告生成全部配图（PNG，落在 `docs/报告/figures/`）。

为什么要有这个脚本（任务 #35，用户 10/16「开始全面配图」）：报告占总分 50%，而 10/16 之前的版本
**零配图**（docs/03 §50⑦）。图不能手画、数字不能手抄——手抄一次就是 10/12 那种事故，所以每张图的
每个坐标点都从**原始产物**现算：官方 xlsx 用 `parse_settlement` 的解析器读，逐日误差用本地台账 +
日线收盘算，回测图直接复用 `weekend_gap_backtest` / `pitlib` / `backtest_sweep` 的原语。
图上每个数都留了对账入口（`--check` 把它与 docs/03 §49⑫/§50 记录过的读数并排打印）。

纪律：只读分析，**绝不碰 `daily.py` 的任何提交数值**；不改任何参数；重跑结果与机器时间无关
（统计检验的随机种子写死 20261016）。

编号口径：`figN` **等于报告里的「图 N」**，按正文出现顺序排（§1.3 → §7 → §10 → §11 → 附录 A3），
不是生成顺序。改图的插入位置要连带改编号，别只改文件名。

用法:
  python3 scripts/make_figures.py            # 全量
  python3 scripts/make_figures.py fig4 fig3  # 只出指定的图
  python3 scripts/make_figures.py --check    # 出图 + 与 docs/03 记录值对账
"""
import csv
import datetime as dt
import json
import os
import sys
import zipfile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager as fm
import academic_blue_theme as AB

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
FIG_DIR = os.path.join(ROOT, "docs", "报告", "figures")
OFF_DIR = os.path.join(ROOT, "docs", "每日结算与指标排名")
TEAM = "ID711504137"
SEED = 20261016
GAP_REC_CUTOFF = "2026-10-15"   # docs/03 §49⑫ 那次读数（486 天）所依据的日线截止日

# 图表统一在最终 14.0 cm 版心宽度上排版，并以 300 dpi PNG + SVG 双格式导出。
AB.install()
FIG_W = AB.FIG_W
FIG_DPI = AB.FIG_DPI
CJK = AB.FONT_CJK

# Academic Blue: 深蓝 = 主证据/“更差”，中蓝 = 我方/“更好”，浅蓝 = 支撑区域，
# 灰 = 基准或参考。不同语义仅靠明度、线型和直接标注区分。
C_US = AB.BLUE
C_ALT = AB.NAVY
C_BASE = AB.SOFT
C_OK = AB.MEDIUM
C_SOFT = AB.PALE
C_INK = AB.NAVY
C_MUTED = AB.GRAY
# --check 模式下把重算读数存这里，方便与 docs/03 §49⑫/§50 记录过的数字并排看
DOC = {}


def save(fig, name):
    stem = os.path.splitext(name)[0]
    AB.save(fig, stem, out_dir=FIG_DIR)


# ---------------------------------------------------------------- 官方表读数
def official_tables():
    """官方 xlsx 全集 → 列表（含我方 MAE/名次/分母/Accuracy/改进率/收益率），按覆盖日期升序。

    ⚠ 这里原来把六份文件名**写死**在代码里 ⇒ 官方每发一份新表就要手改一次脚本，忘了就静默少一个点
    （图 4 的轨迹会停在旧日，读者以为"就这些天"）。现在改成扫目录 + 按文件名日期排序，
    排序口径与 `parse_settlement.table_date` 同一个（不能用字典序：《截止》< 《截至》）。
    """
    import parse_settlement as P
    order = [os.path.basename(f) for f in P.table_files(OFF_DIR)]
    out = []
    for fn in order:
        path = os.path.join(OFF_DIR, fn)
        if not os.path.exists(path):
            continue
        z = zipfile.ZipFile(path)
        sst = P.shared(z)
        sp = P.sheet_paths(z)
        rk = P.rows(z, P.rank_sheet(sp), sst)
        if not rk:
            continue
        hdr = rk[0]
        by = {v: k for k, v in hdr.items()}
        me = next((r for r in rk[1:] if r.get("A") == TEAM), None)
        if me is None:
            continue
        n = len(rk) - 1
        days = P.score_days_from_rank(rk)
        if days is None and "有效提交天数" in by:
            days = P.f(me.get(by["有效提交天数"]))
        rec = {"file": fn, "n_teams": n, "me": me,
               "mae": P.f(me.get(by["MAE"])), "rank": P.f(me.get(by["MAE_排名"])),
               "acc": P.f(me.get(by["Accuracy"])), "acc_rank": P.f(me.get(by["Accuracy_排名"])),
               "imp": P.f(me.get(by["MAE较基准改进率"])),
               "ret": P.f(me.get(by["累计收益率"])),
               "days": days,
               "vals": [P.f(r.get(by["MAE"])) for r in rk[1:] if P.f(r.get(by["MAE"])) is not None],
               "rows": rk, "by": by, "hdr": hdr}
        out.append(rec)
    return out


def fig4(recs):
    """官方表落地轨迹：MAE 绝对量 + 名次分位（分母不同的名次不可直接连线）。

    横轴用**记分日序号**（Dn）而不是表名日期：官方表名「截至 X 日」比它实际记分到的那天晚
    一个交易日，直接拿表名当横轴会让读者误以为 10/11 也被记分了。10/26 补发第 11 个记分日
    的表之后 D1–D20 连续，不再有跳号。

    2026-11-11 放大重做：16 cm 画布嵌 14 cm，原字号 8.0/9.2/7.2 pt 到纸面只剩
    7.0/8.1/6.3 pt。两个面板改为上下两排后，画布字号提到 11.2/13.0/10.8 pt
    （纸面 9.8/11.4/9.5 pt）；同时去掉挤成「W1W2」的两个刻度、把 D1 放出来、
    所有点标注统一 12 pt 引线锚到圆点，末端读数直接挂在最后一点上。
    """
    import matplotlib.patheffects as pe

    x = np.arange(len(recs))
    mae = [r["mae"] for r in recs]
    pct = [r["rank"] / r["n_teams"] * 100 for r in recs]
    warm = 2
    labels = []
    for r in recs:
        if int(r["days"]) <= 5 and r["n_teams"] < 405:
            labels.append("W%d" % (len([a for a in labels if a.startswith("W")]) + 1))
        else:
            labels.append("D%d" % int(r["days"]))

    halo = [pe.withStroke(linewidth=2.6, foreground="white")]
    LEAD = 12  # pt：所有引线统一长度，缩短量也统一（shrinkB=4）

    def callout(ax, px, py, text, dx, dy, ha, va, color, bold=False):
        """固定长度引线 + 端点文字。引线只走上/下/右三个正方向，
        offset 都是一样的 LEAD，视觉上不会出现一根长一根短。"""
        ax.annotate("", xy=(px, py), xytext=(dx, dy), textcoords="offset points",
                    arrowprops=dict(arrowstyle="-", lw=0.8, color=color,
                                    shrinkA=0, shrinkB=4))
        ax.annotate(text, (px, py), textcoords="offset points", xytext=(dx, dy),
                    ha=ha, va=va, fontsize=10.8, color=color,
                    weight="bold" if bold else "normal", path_effects=halo)

    with plt.rc_context({
        "font.size": 11.2,
        "axes.titlesize": 13.0,
        "axes.labelsize": 11.2,
        "xtick.labelsize": 10.8,
        "ytick.labelsize": 10.8,
        "axes.linewidth": 1.0,
        "grid.linewidth": 0.5,
        "xtick.major.width": 0.8,
        "ytick.major.width": 0.8,
        "xtick.major.size": 3.2,
        "ytick.major.size": 3.2,
    }):
        fig, ax = plt.subplots(2, 1, figsize=(FIG_W, 5.55), sharex=True,
                               gridspec_kw={"height_ratios": [1, 1]})
        for a in ax:
            a.axvspan(-0.5, warm - 0.5, color="#f4f3ef", zorder=0)
            a.set_xlim(-0.5, len(recs) + 1.3)
            a.set_xticks(x)
            # 刻度隔位标注：D1、奇数日、末点；W1/W2 不再各占一个刻度（两个
            # 相邻刻度的小字会挤成「W1W2」），改用阴影带上的「W1–W2」题注。
            last_d = int(recs[-1]["days"])
            shown = []
            for lab, r in zip(labels, recs):
                d = int(r["days"])
                if lab.startswith("W"):
                    shown.append("")
                else:
                    keep = (d == last_d) or (d % 2 == 1 and d != last_d - 1)
                    shown.append(str(d) if keep else "")
            a.set_xticklabels(shown)
            a.grid(axis="y", alpha=0.85, zorder=0)
            a.set_axisbelow(True)
            for side in ("top", "right"):
                a.spines[side].set_visible(False)
            a.tick_params(axis="x", pad=3)
            a.tick_params(axis="y", pad=3)
            a.text(0.035, 0.965, "W1–W2 热身（不计分）" if a is ax[0] else "W1–W2",
                   transform=a.transAxes, va="top", ha="left",
                   fontsize=10.4, color=C_BASE)
        ax[0].tick_params(axis="x", labelbottom=False)

        # ① MAE
        ax[0].plot(x[:warm], mae[:warm], "o--", color=C_BASE, ms=5.0, lw=1.4)
        ax[0].plot(x[warm - 1:], mae[warm - 1:], "o-", color=C_US, ms=5.5, lw=2.2)
        bidx = [i for i, r in enumerate(recs)
                if r["imp"] not in (None, 0.0) and r["mae"] is not None]
        bx = [x[i] for i in bidx]
        by = [recs[i]["mae"] / (1 - recs[i]["imp"]) for i in bidx]
        ax[0].plot(bx, by, "s--", color=C_ALT, ms=4.6, lw=1.5)
        # 首日放点右侧、上表放点上方；末端蓝在上、橙在下。全部固定 12 pt 引线、加粗
        callout(ax[0], x[2], mae[2], "%.3f" % mae[2],
                LEAD, 0, "left", "center", C_US, True)
        callout(ax[0], x[11], mae[11], "%.3f" % mae[11],
                0, LEAD, "center", "bottom", C_US, True)
        callout(ax[0], x[-1], mae[-1], "我方 %.3f" % mae[-1],
                0, LEAD, "center", "bottom", C_US, True)
        callout(ax[0], x[-1], by[-1], "基准 %.2f" % by[-1],
                0, -LEAD, "center", "top", C_ALT, True)
        ax[0].set_ylim(0, max(mae) * 1.35)
        ax[0].set_ylabel("MAE（美元）")
        ax[0].set_title("① 累计 MAE：我方 vs 官方基准", loc="left", pad=9)

        # ② 名次分位
        ax[1].plot(x, pct, "o-", color=C_US, ms=5.0, lw=1.9)
        ax[1].axhline(50, color=C_BASE, ls=(0, (2, 3)), lw=1.0, zorder=1)
        # 中位线标签挂在右端、线下方：右侧数据都在 50% 以上，不会压线。
        # 用户要求整行继续下移 2 px：按物理尺寸偏 −4/FIG_DPI 英寸（累计渲染 4 px）。
        from matplotlib.transforms import ScaledTranslation
        t_mid = ax[1].get_yaxis_transform() + ScaledTranslation(
            0, -4.0 / FIG_DPI, fig.dpi_scale_trans)
        ax[1].text(0.985, 50, "全场中位 50%", transform=t_mid,
                   color=C_MUTED, fontsize=10.2, ha="right", va="top")
        # 三个名次点：固定 12 pt 引线，286 在右、56 在上、124 在左
        r = recs[2]
        callout(ax[1], x[2], pct[2], "第%d/%d" % (int(r["rank"]), r["n_teams"]),
                LEAD, 0, "left", "center", C_US, True)
        r = recs[len(recs) - 2]
        callout(ax[1], x[len(recs) - 2], pct[len(recs) - 2],
                "第%d/%d（最好）" % (int(r["rank"]), r["n_teams"]),
                0, LEAD, "center", "bottom", C_US, True)
        r = recs[-1]
        callout(ax[1], x[-1], pct[-1], "第%d/%d" % (int(r["rank"]), r["n_teams"]),
                -LEAD, 0, "right", "center", C_US, True)
        ax[1].set_ylim(78, 2)
        ax[1].set_yticks(np.arange(10, 71, 10))
        ax[1].set_ylabel("名次分位（%）")
        ax[1].set_xlabel("记分日序号（Dn）", labelpad=3)
        ax[1].set_title("② 名次分位（越小越好）", loc="left", pad=9)

        fig.tight_layout(pad=0.7, h_pad=1.6)
        save(fig, "fig4-官方表轨迹.png")


def fig9(rec):
    """405 队 MAE 分布 + 我方/基准/前八线。三条线全部现算，不写死（换一份表它们全都会动）。

    2026-11-11 方案 A 重画（用户拍板）：原图 x 轴 0–6，0–2 全空、405 队全挤在 2.0–3.5；
    现收到 [1.95, 3.60]（353 队留在窗内），柱宽 0.25→0.05。四分位原来画三条灰竖线，
    与基准/我方线只差 0.02–0.05，糊成一团；改为 P25–P75 浅灰带 + 中位虚线。
    字号按纸面 ~9 pt 反推（图内 ×0.875）：标题 10.8、轴标题 10.5、图例/刻度 10.0、脚注 9.8。
    画布 1260×810 px，纸面高约 9.0 cm；柱子只圆顶上两角（3 px）。
    """
    v = np.array(rec["vals"])
    qs = {p: float(np.percentile(v, p)) for p in (10, 25, 50, 75, 90)}
    sv = np.sort(v)
    top8 = float(sv[7])
    base = rec["mae"] / (1 - rec["imp"])
    b_rank = cf_rank(rec, base)
    b_tie = sum(1 for x in v if abs(x - base) < 1e-9)

    x0, x1 = 1.95, 3.60
    fig, ax = plt.subplots(figsize=(FIG_W, 4.05))
    fig.subplots_adjust(left=0.085, right=0.962, top=0.900, bottom=0.250)

    bins = np.arange(x0, x1 + 0.001, 0.05)
    inside = v[(v >= x0) & (v <= x1)]
    h, _ = np.histogram(inside, bins=bins)
    ymax = np.ceil(h.max() * 1.34 / 10.0) * 10
    # 柱只圆顶上两角（底角保持直角）：用户 2026-11-11 要求「非常小的圆角」。
    # 半径 3 px，按 x/y 两个方向的实际像素比换算，避免画成椭圆角。
    from matplotlib.patches import PathPatch
    from matplotlib.path import Path as MPath
    ax_w_px = (0.962 - 0.085) * FIG_W * FIG_DPI
    ax_h_px = (0.900 - 0.250) * 4.05 * FIG_DPI
    rx = 3.0 / ax_w_px * (x1 - x0)
    ry = 3.0 / ax_h_px * ymax
    codes = [MPath.MOVETO, MPath.LINETO, MPath.CURVE3, MPath.CURVE3,
             MPath.LINETO, MPath.CURVE3, MPath.CURVE3, MPath.LINETO,
             MPath.CLOSEPOLY]
    for left, cnt in zip(bins[:-1], h):
        if cnt <= 0:
            continue
        right = left + (x1 - x0) / len(h)
        verts = [(left, 0), (left, cnt - ry),
                 (left, cnt), (left + rx, cnt),
                 (right - rx, cnt), (right, cnt),
                 (right, cnt - ry), (right, 0), (left, 0)]
        ax.add_patch(PathPatch(MPath(verts, codes), facecolor=C_SOFT,
                               edgecolor="white", lw=0.5, zorder=2))

    # 四分位不再画竖线：P25–P75 浅灰带（左缘即 P25），中位一条灰虚线
    ax.axvspan(qs[25], qs[75], color="#EAF2F8", zorder=0.4)
    ax.axvline(qs[50], color="#65717D", lw=1.1, ls=(0, (5, 3)), zorder=1)

    lines = [(top8, C_BASE, "前八线 %.4f（第 8 名）" % top8),
             (base, C_ALT, "照抄基准 %.4f（并列第 %d–%d 位）"
              % (base, b_rank, b_rank + b_tie - 1)),
             (rec["mae"], C_US, "我方 %.4f（第 %d / %d）"
              % (rec["mae"], int(rec["rank"]), rec["n_teams"]))]
    for val, col, txt in lines:
        ax.axvline(val, color=col, lw=2.0, zorder=3, label=txt)

    ax.set_xlim(x0, x1)
    ax.set_ylim(0, ymax)
    ax.set_xticks(np.arange(2.0, 3.61, 0.2))
    ax.tick_params(axis="both", labelsize=10.0, length=3.5, width=1.0)
    ax.set_xlabel("%d 个记分日累计 MAE（美元，%d 队）"
                  % (int(rec["days"]), rec["n_teams"]), fontsize=10.5, labelpad=3)
    ax.set_ylabel("队数", fontsize=10.5, labelpad=4)
    ax.set_title("%d 队累计 MAE 分布：本队第 %d / %d"
                 % (rec["n_teams"], int(rec["rank"]), rec["n_teams"]),
                 loc="left", pad=9, fontsize=10.8)
    ax.grid(axis="y", alpha=0.8, zorder=0.5)
    ax.set_axisbelow(True)
    # 图例：2026-11-11 用户要求每行文字居中于灰线之间的「一格」（网格 10 美元一格，
    # 三行依次取 75/65/55 的格心）。ax.legend 的行距与格距对不齐，这里按轴坐标精确摆放。
    for i, (val, col, txt) in enumerate(lines):
        fy = (ymax - (i + 0.5) * 10.0) / ymax
        ax.plot([0.498, 0.542], [fy, fy], transform=ax.transAxes, color=col,
                lw=2.0, solid_capstyle="butt", zorder=6, clip_on=False)
        ax.text(0.566, fy, txt, transform=ax.transAxes, va="center", ha="left",
                fontsize=10.0, color=C_INK, zorder=6)

    over = int((v > x1).sum())
    fig.text(0.085, 0.072,
             "浅灰带 = P25–P75（%.3f–%.3f），灰色虚线 = 中位 %.3f"
             % (qs[25], qs[75], qs[50]),
             ha="left", va="bottom", fontsize=9.8, color=C_MUTED)
    fig.text(0.085, 0.010,
             "x>%.2f 的 %d 队未画出：其中 %d 队 MAE>6，最高 %.1f"
             % (x1, over, int((v > 6).sum()), v.max()),
             ha="left", va="bottom", fontsize=9.8, color=C_MUTED)
    save(fig, "fig9-MAE分布.png")
    return qs, over


def fig9_multi():
    """六期 MAE 分布合并图（8/9/10/12/13/15 日表）+ 我方/中位轨迹。

    替代 A3 里六张几乎一样的单期直方图：2×3 小多图共用 0–4 美元横轴与纵轴，
    下方一条窄图把"整条分布右移、我们的相对位置"画出来。D11/D14 有表但本图只选六期，不补。
    """
    import numpy as np
    from matplotlib.lines import Line2D
    allrecs = official_tables()
    want = [8, 9, 10, 12, 13, 15]
    recs = []
    for d in want:
        cand = [r for r in allrecs if int(r["days"] or 0) == d]
        if not cand:
            sys.exit("找不到 %d 日表 ⇒ 六期合并图不出" % d)
        recs.append(cand[-1])

    cut = 4.0
    bins = np.arange(0, cut + 0.001, 0.25)
    ymax = 0
    for r in recs:
        v = np.asarray(r["vals"], float)
        h, _ = np.histogram(v[v <= cut], bins=bins)
        ymax = max(ymax, int(h.max()))

    fig = plt.figure(figsize=(FIG_W, 5.35))
    gs = fig.add_gridspec(3, 3, height_ratios=[1, 1, 0.82],
                          left=0.075, right=0.985, top=0.84, bottom=0.09,
                          hspace=0.62, wspace=0.30)
    handles = None
    for i, r in enumerate(recs):
        ax = fig.add_subplot(gs[i // 3, i % 3])
        v = np.asarray(r["vals"], float)
        over = int((v > cut).sum())
        ax.hist(v[v <= cut], bins=bins, color=C_SOFT, edgecolor="white",
                lw=0.5, zorder=2)
        top8 = float(np.sort(v)[7])
        base = r["mae"] / (1 - r["imp"])
        h1 = ax.axvline(top8, color=C_OK, lw=1.1, zorder=3)
        h2 = ax.axvline(base, color=C_ALT, lw=1.1, zorder=3)
        h3 = ax.axvline(r["mae"], color=C_US, lw=1.5, zorder=3)
        if handles is None:
            handles = [h1, h2, h3]
        ax.set_xlim(0, cut)
        ax.set_ylim(0, ymax * 1.12)
        ax.set_title("D%d · %d 日表\n我方 %.4f（第 %d）"
                     % (int(r["days"]), int(r["days"]), r["mae"], int(r["rank"])),
                     loc="left", pad=3, fontsize=6.5, linespacing=1.15)
        if over:
            ax.annotate("另有 %d 队 >%.0f" % (over, cut), (0.985, 0.93),
                        xycoords="axes fraction", ha="right", va="top",
                        fontsize=5.2, color=C_MUTED)
        ax.grid(axis="y", alpha=0.7, zorder=0)
        ax.set_axisbelow(True)
        for s_ in ("top", "right"):
            ax.spines[s_].set_visible(False)
        ax.tick_params(labelsize=5.8, length=2)
        if i // 3 == 1:
            ax.set_xlabel("累计 MAE（美元）", fontsize=6.0, labelpad=1)
        else:
            ax.tick_params(labelbottom=False)
        if i % 3 == 0:
            ax.set_ylabel("队数", fontsize=6.2)
        else:
            ax.tick_params(labelleft=False)

    # 轨迹图
    ax3 = fig.add_subplot(gs[2, :])
    days = [int(r["days"]) for r in recs]
    ours = [r["mae"] for r in recs]
    med = [float(np.percentile(r["vals"], 50)) for r in recs]
    p25 = [float(np.percentile(r["vals"], 25)) for r in recs]
    p75 = [float(np.percentile(r["vals"], 75)) for r in recs]
    base = [r["mae"] / (1 - r["imp"]) for r in recs]
    ax3.fill_between(days, p25, p75, color="#EAF2F8", alpha=0.85, zorder=1)
    ax3.plot(days, med, color=C_BASE, ls=(0, (3, 2)), lw=1.0, zorder=2)
    ax3.plot(days, base, color=C_ALT, ls=(0, (3, 2)), lw=1.0, zorder=2)
    ax3.plot(days, ours, color=C_US, lw=1.8, marker="o", ms=4.5, zorder=3)
    for d, y, txt in ((days[0], ours[0], "%.4f" % ours[0]),
                      (days[-1], ours[-1], "%.4f\n第 %d" % (ours[-1], int(recs[-1]["rank"])))):
        ax3.annotate(txt, (d, y), xytext=(0, 8), textcoords="offset points",
                     ha="center", va="bottom", fontsize=6.2, color=C_US,
                     linespacing=1.1)
    ax3.set_xticks(days)
    ax3.set_xticklabels(["D%d" % d for d in days], fontsize=6.4)
    ax3.set_xlabel("记分日 Dn（选六期；D11=10/26、D14=10/29 有表未选入）", fontsize=6.2, labelpad=1)
    ax3.set_ylabel("累计 MAE（美元）", fontsize=6.2)
    ax3.set_ylim(min(p25) - 0.10, max(p75) + 0.10)
    ax3.grid(axis="y", alpha=0.7, zorder=0)
    ax3.set_axisbelow(True)
    for s_ in ("top", "right"):
        ax3.spines[s_].set_visible(False)
    ax3.tick_params(labelsize=6.0, length=2)
    ax3.set_title("六期的位置：分布带整体上移，我方 MAE 从 %.4f 走到 %.4f"
                  % (ours[0], ours[-1]), loc="left", pad=5, fontsize=7.6)
    ax3.legend(handles=[Line2D([0], [0], color=C_OK, lw=1.1, label="前八线"),
                        Line2D([0], [0], color=C_BASE, lw=1.0, ls=(0, (3, 2)),
                               label="中位"),
                        Line2D([0], [0], color=C_ALT, lw=1.0, ls=(0, (3, 2)),
                               label="照抄基准"),
                        Line2D([0], [0], color=C_US, lw=1.8, marker="o",
                               ms=4, label="我方")],
               loc="upper left", frameon=False, fontsize=5.7, ncol=4,
               handlelength=1.1, borderaxespad=0.2, columnspacing=1.1)
    fig.text(0.012, 0.965,
             "六期 MAE 分布：整条线在右移，我们的相对位置才是信息",
             fontsize=8.8, color=C_INK, ha="left", va="center")
    fig.text(0.012, 0.925,
             "405 队；灰带 = P25–P75；每格三条竖线 = 前八线 / 照抄基准 / 我方。"
             "截尾 4 美元，窗外队数标在格内。",
             fontsize=5.9, color=C_MUTED, ha="left", va="center")
    save(fig, "fig9-MAE分布-六期合并.png")
    return recs


def fig10_3():
    """10/12 手改的五个名次价签 vs 恒定的 0.86 美元误差。"""
    n = [1, 2, 3, 4, 5]
    loss = [52, 89, 144, 77, 66]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(FIG_W, 3.05), sharex=True,
                                   gridspec_kw={"width_ratios": [1.25, 1]})
    fig.subplots_adjust(left=0.09, right=0.985, top=0.80, bottom=0.24, wspace=0.24)
    ax1.bar(n, loss, width=0.55, color=C_ALT, zorder=3)
    for i, v in enumerate(loss):
        ax1.annotate("%d 名" % v, (n[i], v), xytext=(0, 4),
                     textcoords="offset points", ha="center", va="bottom",
                     fontsize=6.6, color=C_ALT)
    ax1.set_ylim(0, 168)
    ax1.set_ylabel("名次损失（名）")
    ax1.set_title("① 名次代价：52→89→144→77→66，不单调", loc="left", pad=7,
                  fontsize=8.2)
    ax2.plot(n, [0.86] * 5, color=C_US, lw=1.8, marker="o", ms=5, zorder=3)
    ax2.annotate("0.86 美元（同一笔，不随表变）", (3, 0.86), xytext=(0, 10),
                 textcoords="offset points", ha="center", va="bottom",
                 fontsize=6.4, color=C_US)
    ax2.set_ylim(0, 1.12)
    ax2.set_xlim(0.6, 5.4)
    ax2.set_ylabel("多错的美元（美元）")
    ax2.set_title("② 美元代价：恒为 0.86", loc="left", pad=7, fontsize=8.2)
    ax1.set_xticks(n)
    ax1.set_xticklabels(["n=1\n首日", "n=2", "n=3\n10/15", "n=4\n10/16",
                         "n=5\n10/18"], fontsize=6.4, linespacing=1.15)
    ax1.set_xlabel("按第 n 份官方表量", fontsize=6.6, labelpad=1)
    ax2.tick_params(labelbottom=False)
    for a in (ax1, ax2):
        a.grid(axis="y", alpha=0.7, zorder=0)
        a.set_axisbelow(True)
        for s_ in ("top", "right"):
            a.spines[s_].set_visible(False)
    fig.text(0.012, 0.955,
             "同一个 0.86 美元，五个名次价签：名次是相对量，美元才是稳定量",
             fontsize=8.8, color=C_INK, ha="left", va="center")
    fig.text(0.012, 0.905,
             "10/12 手改 104.14→103.28；名次随分母/并列簇/别人表现变，美元误差不会。",
             fontsize=6.2, color=C_MUTED, ha="left", va="center")
    fig.text(0.012, 0.035,
             "⇒ 写名次必须同时写美元侧；n=4/5 的名次回落是并列簇变大，不是改口变小。",
             fontsize=6.2, color=C_MUTED, ha="left", va="center")
    save(fig, "fig10-3-名次vs美元.png")


def fig9_2():
    """防御纵深：卡片外面的四层（记录 / 代码 / 决策 / 人）。"""
    from matplotlib.patches import FancyBboxPatch, Circle
    fig = plt.figure(figsize=(FIG_W, 4.65))
    ax = fig.add_axes([0.01, 0.05, 0.58, 0.86])
    ax.set_xlim(0, 100); ax.set_ylim(0, 100)
    ax.set_aspect("equal"); ax.axis("off")
    cx, cy = 50, 50
    rings = [
        (44, "#EAF2F8", C_BASE, "人｜12:00 截止前照抄卡面"),
        (35, "#fbf7ef", "#5486AD", "决策层｜9 档影子 + 预注册门槛"),
        (26, "#C7DCEB", C_OK, "代码层｜7 套回归 · 377 项"),
        (17, C_SOFT, C_US, "记录层｜6 张只追加台账"),
    ]
    for r, fc, ec, label in rings:
        ax.add_patch(Circle((cx, cy), r, fc=fc, ec=ec, lw=0.9, zorder=2))
        ax.text(cx, cy + r - 1.6, label, ha="center", va="center", fontsize=6.0,
                color=ec, zorder=5,
                bbox=dict(boxstyle="round,pad=0.16", fc=fc, ec="none"))
    ax.add_patch(FancyBboxPatch((cx - 8, cy - 4.6), 16, 9.2,
                                boxstyle="round,pad=0.3,rounding_size=1.0",
                                fc="#ffffff", ec=C_US, lw=1.4, zorder=6))
    ax.text(cx, cy, "每日卡片\n价 / 标签 / 仓", ha="center", va="center",
            fontsize=6.8, color=C_INK, fontweight="bold", zorder=7,
            linespacing=1.2)

    axL = fig.add_axes([0.60, 0.05, 0.39, 0.86]); axL.axis("off")
    blocks = [
        (0.97, "记录层（6 张只追加台账）",
         "提交 · 锚点 · 影子\n事件 · 数据源 · 回放"),
        (0.735, "代码层（7 套 / 377 项）",
         "仓位链 68 · optimum 41\nasian 61 · shadow 73\narbitrate 13 · window 23\nfacts 98"),
        (0.445, "决策层（9 档 + 预注册门槛）",
         "F · S1–S8\n≥8 对 0 输、p<0.05"),
        (0.235, "最外层：人",
         "12:00 截止前照抄卡面\n--submitted 登记；漏交=按躺平计"),
    ]
    for y, title, body in blocks:
        axL.text(0.0, y, title, transform=axL.transAxes, ha="left", va="top",
                 fontsize=7.0, color=C_INK, fontweight="bold")
        axL.text(0.0, y - 0.035, body, transform=axL.transAxes, ha="left", va="top",
                 fontsize=5.9, color=C_MUTED, linespacing=1.35)
    fig.text(0.012, 0.965,
             "防御纵深：卡片外面有四层，最后一层是人",
             fontsize=8.8, color=C_INK, ha="left", va="center")
    fig.text(0.012, 0.925,
             "内 → 外：记录 → 代码 → 决策 → 人；任何一层报警都回到“只登记、不改数值”。",
             fontsize=6.0, color=C_MUTED, ha="left", va="center")
    save(fig, "fig9-2-防御纵深.png")


def fig7(rec):
    """哪些排名有信息量：我方取值上的同值队数（并列带）。"""
    import parse_settlement as P
    hdr, by = rec["hdr"], rec["by"]
    inds = [v for v in hdr.values() if v and v != "团队ID" and not v.endswith("_排名")]
    rows = []
    for name in inds:
        vc, rc = by.get(name), by.get(name + "_排名")
        if not vc or not rc:
            continue
        vals = [P.f(r.get(vc)) for r in rec["rows"][1:] if P.f(r.get(vc)) is not None]
        v = P.f(rec["me"].get(vc))
        rk = P.f(rec["me"].get(rc))
        if v is None or rk is None or not vals:
            continue
        tie = sum(1 for x in vals if abs(x - v) < 1e-12)
        rows.append((name, v, rk, tie))
    rows.sort(key=lambda r: -r[3])
    short = {"Accuracy": "Accuracy", "Macro-F1": "Macro-F1",
             "Weighted-F1": "Weighted-F1", "MCC": "MCC",
             "MAE较基准改进率": "MAE 改进率", "RMSE较基准改进率": "RMSE 改进率",
             "累计收益率": "累计收益", "盈利交易日占比": "盈利日占比",
             "最大连续亏损天数": "最大连亏", "最大回撤": "最大回撤",
             "正常交易占比": "正常交易", "有效提交占比": "有效提交"}
    fig, ax = plt.subplots(figsize=(FIG_W, 3.25))
    y = np.arange(len(rows))
    cols = [C_ALT if r[3] >= 50 else C_US for r in rows]
    ax.barh(y, [r[3] for r in rows], color=cols, height=0.62, zorder=3)
    ax.set_xscale("log")
    from matplotlib.ticker import FixedLocator, FuncFormatter, NullFormatter
    sup = str.maketrans("0123456789-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻")
    ax.xaxis.set_major_locator(FixedLocator([1, 10, 100, 1000]))
    ax.xaxis.set_major_formatter(FuncFormatter(
        lambda x, pos: ("10" + str(int(round(np.log10(x)))).translate(sup))
        if x > 0 else ""))
    ax.xaxis.set_minor_formatter(NullFormatter())
    ax.set_xlim(1, max(r[3] for r in rows) * 12.0)
    ax.axvline(rec["n_teams"], color=C_BASE, ls="-", lw=0.9, zorder=1)
    ax.annotate("参赛队数 %d" % rec["n_teams"], (rec["n_teams"], len(rows) - 0.35),
                fontsize=6.3, color=C_MUTED, ha="right", va="bottom")
    for i, (name, v, rk, tie) in enumerate(rows):
        ax.annotate("同值 %d 队｜我方第 %d" % (tie, int(rk)), (tie * 1.10, i),
                    fontsize=6.6, va="center", color=cols[i])
    ax.set_yticks(y)
    ax.set_yticklabels(["%s（%.4g）" % (short.get(n, n), v)
                        for n, v, r, t in rows], fontsize=7.2)
    ax.tick_params(axis="both", which="both", labelsize=10.0)
    ax.set_xlabel("取我方同值的队数（对数轴）——越多说明这个「名次」越没信息")
    ax.set_title("各指标名次的并列带：同值队数越多，名次越没有信息",
                 loc="left", pad=8)
    ax.invert_yaxis()
    ax.grid(axis="x", alpha=0.8, zorder=0)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    fig.tight_layout(pad=1.0)
    save(fig, "fig7-并列带.png")
    return rows


# ---------------------------------------------------------------- 逐日实交（本地台账 + 日线收盘）
FIRST_SCORE_DAY = "2026-10-12"   # 官方记分窗口第一天（docs/02 §1）


def cf_rank(rec, mae):
    """反事实名次：假如我方 MAE = mae，在这份表的全体队伍里排第几（越小越好，同值算在别人后面）。

    用它是因为官方只给**我们**的名次，不给"假如躺平会第几"。10/16 那批数用它复算过：
    0.8500→第63、0.9445→第134、1.1600→第211，与官方给的 211 一致 ⇒ 口径对得上才敢用。
    """
    vals = rec["vals"]
    return 1 + sum(1 for v in vals if v < mae - 1e-9)


def tbl_span(rec):
    """这份表覆盖到哪天（从文件名解析）——图标题用它，别把《截至X月X日》写死在代码里。"""
    import parse_settlement as P
    y, mo, dd = P.table_date(rec["file"])
    return "%d月%d日" % (mo, dd)


def daily_ledger(rec):
    """每个记分日：结算、锚、卡面、实交、我方误差、照抄误差、纯卡面误差。

    官方《截至X日》那份表**只有 03 一张 sheet**（01/02 缺失）⇒ 逐日误差拿不到官方原值，只能本地重算。
    重算可信度靠两个官方总量锁死：Σ|实交−结算| 必须 = 官方 MAE×天数，Σ|锚−结算| 必须 = 反解基准×天数。
    对不上就报错，不许出图（docs/03 §50① 同一把尺）。

    ⚠ 记分日**不写死**：取台账里「10/12 → 这份表的覆盖日」之间**登记过实交值**的提交日，根出来的天数
    必须等于表里的「有效提交天数」，否则直接退出。原来写死 4 天 ⇒ 官方发第 5 份表时图按 4 天画、
    对账拿 5 天的官方值，一撞就露馅（10/18 实测：本地 1.1600 / 官方 1.7600 ⇒ 自检拒绝出图）。

    ⚠ 结算与照抄锚都走 `parse_settlement.settle_of()` + `pick_submitted_rows()`，和自评分**同一个函数**。
    旧写法从 `BZ_F_daily_max.csv` 取 `closes[d]` 当结算、`closes[prev]` 当锚 ⇒ 那是**第三份事实源**：
    非换月日它与官方逐位相同（§59① 那条恒等式就是这么实证的），但换月日「Yahoo 连续主力那天挂哪个
    合约」和「官方按哪个合约记分」是两件事——10/30 官方仍按 Dec26=117.64 记分、11/2 才切 Jan27。
    两把尺一旦分家，fig5_check 那两道总量锁会在换月周整排假警，图上的数也与报告里的自评分对不上。
    """
    import parse_settlement as P
    y, mo, dd = P.table_date(rec["file"])
    last = "%04d-%02d-%02d" % (y, mo, dd)
    rows = list(csv.DictReader(open(os.path.join(ROOT, "data/submissions_log.csv"))))

    def bj(r):
        t = dt.datetime.strptime(r["run_at"], "%Y-%m-%dT%H:%M:%SZ") + dt.timedelta(hours=8)
        return t

    # 「交出去的那一行」按自评分同一挑法（挡住次日清晨补写行、截止后诊断重跑、周末空跑），
    # 再把 anchor_date 键换成北京提交日——图上是按记分日画柱子，一天只能有一根。
    mine = {}
    for ad, r in P.pick_submitted_rows(rows).items():
        d = P._bj_day(r)
        if not (FIRST_SCORE_DAY <= d <= last):
            continue
        if d in mine:
            sys.exit("提交日 %s 同时挂着 anchor_date=%s 与 %s 两张都登记了实交值的卡 ⇒ 一天两根柱，"
                     "图不能这么画，先查台账" % (d, mine[d][0], ad))
        mine[d] = (ad, r)
    ice_tbl, anch = P.ice_settles(), P.anchor_log_view()
    out = []
    for d in sorted(mine):
        ad, r = mine[d]
        a, s = P.f(r.get("anchor")), P.f(r.get("sub_price"))
        if a is None or s is None:
            sys.exit("台账里 %s 缺锚点或实交值（锚=%s 交=%s）" % (d, r.get("anchor"), r.get("sub_price")))
        settle, src, ice_c = P.settle_of(d, ad, a, ice_tbl, anch)
        if settle is None:
            sys.exit("找不到 %s 的结算真值（官方 ICE 日报没这根、anchor_log 也没有）⇒ 先补数据再出图" % d)
        runs = [x for x in rows if x["anchor_date"] <= d and bj(x).date().isoformat() == d]
        pre = [x for x in runs if bj(x).hour < 12]
        if not pre:
            sys.exit("台账里 %s 没有截止前的卡面行 ⇒ 「纯卡面」那一层画不出来" % d)
        c = float(max(pre, key=lambda x: x["run_at"])["pred_price"])
        out.append({"day": d, "settle": settle, "settle_src": src, "contract": ice_c,
                    "anchor": a, "card": c, "sub": s,
                    "err_sub": abs(s - settle), "err_base": abs(a - settle),
                    "err_card": abs(c - settle),
                    "card_src": max(pre, key=lambda x: x["run_at"])["profile"]})
    if len(out) != int(rec["days"]):
        sys.exit("记分日根数对不上：台账 %d 天（%s→%s）vs 官方「有效提交天数」%g（%s）\n"
                 "  ⇒ 多半是 %s 之后的结算还没入库（官方 ICE 日报和 anchor_log 都拿不到那根）"
                 % (len(out), FIRST_SCORE_DAY, last, rec["days"], rec["file"],
                    out[-1]["day"] if out else FIRST_SCORE_DAY))
    return out


def fig5(rec, led, out="fig5-逐日误差与三层分解.png"):
    """逐日误差与三层分解：主图讲方向，底栏讲总账。

    2026-11-11 方案 B（用户否掉「20 天全标 + 超矮瀑布」后重做）：
    ① 保留 20 天的哑铃，但只标注四个真正有叙事作用的日子；其余日期由颜色、
       连线和横轴直接表达，避免 40 行数值把主图变成标签墙。
    ② 瀑布约占全图三成高度，标题直接给「模型层 +44 名、流程层 +19 名」；
       四根柱只承担从 2.3165 到 2.3865 的分解，不再与主图抢空间。
    画布 1260×1050 px，纸面约 16.0×13.3 cm；正文仍提供完整数值，图内不重复。
    """
    import matplotlib.patheffects as pe

    x = np.arange(len(led))
    e1 = np.array([r["err_sub"] for r in led])
    e0 = np.array([r["err_base"] for r in led])
    dlt = e1 - e0
    top = np.maximum(e1, e0)
    n_worse = int((dlt > 0.005).sum())
    n_better = int((dlt < -0.005).sum())
    halo = [pe.withStroke(linewidth=2.8, foreground="white")]
    rc = {"font.size": 10.4, "axes.titlesize": 12.2, "axes.labelsize": 10.6,
          "xtick.labelsize": 9.8, "ytick.labelsize": 9.8,
          "legend.fontsize": 9.7, "axes.linewidth": 1.0, "grid.linewidth": 0.5,
          "xtick.major.width": 0.8, "ytick.major.width": 0.8,
          "xtick.major.size": 3.2, "ytick.major.size": 3.2}

    def callout(ax, i, text, color, dx=0, dy=13, ha="center", va="bottom"):
        ax.annotate("", xy=(i, top[i]), xytext=(dx, dy),
                    textcoords="offset points",
                    arrowprops=dict(arrowstyle="-", lw=0.8, color=color,
                                    shrinkA=0, shrinkB=4, alpha=0.8),
                    clip_on=True, zorder=5)
        ax.annotate(text, (i, top[i]), textcoords="offset points",
                    xytext=(dx, dy), ha=ha, va=va,
                    fontsize=9.7, color=color, weight="bold",
                    linespacing=1.05, path_effects=halo,
                    clip_on=True, zorder=6)

    with plt.rc_context(rc):
        fig = plt.figure(figsize=(FIG_W, 5.25))
        gs = fig.add_gridspec(2, 1, height_ratios=[2.45, 1.0], hspace=0.30,
                              left=0.105, right=0.965, top=0.925, bottom=0.100)
        a0 = fig.add_subplot(gs[0])
        a1 = fig.add_subplot(gs[1])

        # ① 逐日哑铃：保留每一天，删掉非关键日的全部数值标签。
        for i in range(len(led)):
            col = C_ALT if dlt[i] > 0.005 else (C_OK if dlt[i] < -0.005 else C_BASE)
            a0.plot([i, i], [e0[i], e1[i]], color=col, lw=1.8, zorder=2,
                    solid_capstyle="round")
        # 先画灰色锚点外圈，再画蓝色实交中心：两点重合时不会互相盖没，
        # 而是显示成「灰圈蓝心」；分开时仍是两个独立端点。
        a0.scatter(x, e0, s=54, zorder=4, lw=1.5,
                   facecolor="white", edgecolor=C_BASE)
        a0.scatter(x, e1, color=C_US, s=34, zorder=5, lw=0)
        a0.set_xlim(-0.7, len(led) - 0.3)
        a0.set_ylim(0, top.max() * 1.30)
        a0.set_xticks(x)
        inline_dates = {"2026-10-12", "2026-11-06"}
        bold_dates = inline_dates | {"2026-10-30", "2026-11-02"}
        _lab = [
            ("%d/%d" % (int(r["day"][5:7]), int(r["day"][8:10])))
            if r["day"] in inline_dates else r["day"][8:10]
            for r in led
        ]
        a0.set_xticklabels(_lab, fontsize=8.4)
        bold_dates = {"2026-10-12", "2026-10-22", "2026-11-02", "2026-11-06"}
        tick_colors = {"2026-10-12": C_ALT, "2026-11-06": C_ALT,
                       "2026-10-22": C_OK, "2026-11-02": C_OK}
        for i, r in enumerate(led):
            if r["day"] in bold_dates:
                a0.get_xticklabels()[i].set_fontweight("bold")
            if r["day"] in tick_colors:
                a0.get_xticklabels()[i].set_color(tick_colors[r["day"]])
        a0.set_ylabel("单日价格误差（美元）")
        a0.set_title("① %d 日逐日对照（%s–%s）：%d 天更差、%d 天更好"
                     % (len(led), led[0]["day"][5:].replace("-", "/"),
                        led[-1]["day"][5:].replace("-", "/"),
                        n_worse, n_better), loc="left", pad=7)
        # 注记只能活在绘图区内；底轴与刻度区始终压在上面，越界内容先被裁剪。
        a0.spines["bottom"].set_zorder(20)
        a0.xaxis.set_zorder(20)
        a0.grid(axis="y", alpha=0.85, zorder=0)
        a0.set_axisbelow(True)

        # 只保留四个叙事点：一次人工改价、最大改善、大行情改善、最大恶化。
        callout(a0, 0, "人工改价\nΔ+%.2f" % dlt[0], C_ALT,
                dx=18, ha="left")
        i_best = int(np.argmin(dlt))
        callout(a0, i_best, "最大单日改善\nΔ%.2f" % dlt[i_best], C_OK)
        i_1102 = next(i for i, r in enumerate(led) if r["day"] == "2026-11-02")
        callout(a0, i_1102, "大行情改善\nΔ%.2f" % dlt[i_1102], C_OK,
                dx=-18, dy=0, ha="right", va="center")
        callout(a0, len(led) - 1, "最大单日恶化\nΔ+%.2f" % dlt[-1], C_ALT,
                dx=-18, dy=0, ha="right", va="center")

        h1, = a0.plot([], [], "o", color=C_US, ms=5.8, label="我方实交")
        h2, = a0.plot([], [], "o", markerfacecolor="white",
                      markeredgecolor=C_BASE, markeredgewidth=1.3,
                      ms=5.8, label="照抄锚点")
        h3, = a0.plot([], [], "-", color=C_ALT, lw=1.8, label="我们更差")
        h4, = a0.plot([], [], "-", color=C_OK, lw=1.8, label="我们更好")
        a0.legend(handles=[h1, h2, h3, h4], loc="upper left", frameon=False,
                  ncol=4, handlelength=1.1, columnspacing=1.1,
                  borderaxespad=0.1)

        # ② 三层分解瀑布：必须看得清，不再给主图当脚注。
        m_base = float(np.mean([r["err_base"] for r in led]))
        m_card = float(np.mean([r["err_card"] for r in led]))
        m_sub = float(np.mean([r["err_sub"] for r in led]))
        r_base, r_card = cf_rank(rec, m_base), cf_rank(rec, m_card)
        r_sub = int(rec["rank"])
        d1, d2 = m_card - m_base, m_sub - m_card
        dr1, dr2 = r_card - r_base, r_sub - r_card
        lo = min(m_base, m_card, m_sub) - 0.010
        hi = max(m_base, m_card, m_sub) + 0.044
        a1.bar(0, m_base - lo, 0.54, bottom=lo, color=C_BASE, zorder=3)
        a1.bar(1, d1, 0.54, bottom=m_base, color="#8EAFCA", zorder=3)
        a1.bar(2, d2, 0.54, bottom=m_card, color=C_ALT, zorder=3)
        a1.bar(3, m_sub - lo, 0.54, bottom=lo, color=C_US, zorder=3)
        for x0, y0, x1 in ((0, m_base, 1), (1, m_card, 2), (2, m_sub, 3)):
            a1.plot([x0 + 0.28, x1 - 0.28], [y0, y0], color=C_BASE, lw=0.9,
                    ls=(0, (2, 2)), zorder=2)
        for px, py, txt, col in (
                (0, m_base, "%.4f\n第 %d 名" % (m_base, r_base), C_MUTED),
                (1, m_card, "%+.4f\n%+d 名" % (d1, dr1), "#5486AD"),
                (2, m_sub, "%+.4f\n%+d 名" % (d2, dr2), C_ALT),
                (3, m_sub, "%.4f\n第 %d 名" % (m_sub, r_sub), C_US)):
            a1.annotate(txt, (px, py), xytext=(0, 5), textcoords="offset points",
                        ha="center", va="bottom", fontsize=9.8, color=col,
                        weight="bold", linespacing=1.08, clip_on=True)
        a1.set_xticks([0, 1, 2, 3])
        a1.set_xticklabels(["照抄锚点", "纯卡面", "流程层", "台账实交"],
                           fontsize=10.0)
        a1.set_ylim(lo, hi)
        a1.set_xlim(-0.55, 3.55)
        a1.set_ylabel("累计 MAE（美元）")
        a1.set_title("② 三层分解：模型层 %+d 名，流程层 %+d 名"
                     % (dr1, dr2), loc="left", pad=7)
        a1.spines["bottom"].set_zorder(20)
        a1.xaxis.set_zorder(20)
        a1.grid(axis="y", alpha=0.85, zorder=0)
        a1.set_axisbelow(True)
        save(fig, out)
    return led


def fig5_check(rec, led):
    """台账重算 vs 官方总量：两个都必须对上，否则图不能进报告。"""
    n = len(led)
    s_sub = sum(r["err_sub"] for r in led) / n
    s_base = sum(r["err_base"] for r in led) / n
    ok = []
    ok.append(("我方 MAE", s_sub, rec["mae"], abs(s_sub - rec["mae"]) < 5e-4))
    base_official = rec["mae"] / (1.0 - rec["imp"])
    ok.append(("官方基准 MAE（由改进率反解）", s_base, base_official, abs(s_base - base_official) < 5e-4))
    for name, mine, off, good in ok:
        print("   %-34s 本地 %.4f / 官方 %.4f  %s" % (name, mine, off, "✓" if good else "!! 不一致"))
    return all(g for *_, g in ok)


# ---------------------------------------------------------------- 间隙回测（可重放决策日，随日线延长）
def gap_rows():
    """重建 `weekend_gap_backtest.main()` 的决策日样本（逐字同定义：a = UTC00-03 末根小时收盘/锚 − 1）。

    组数**在 §49⑫ 记录的那个数据截止日（2026-10-15）上**必须与文档一致
    （486 = gap1 391 / gap2 1 / gap3 89 / gap≥4 5），否则说明样本定义漂了 ⇒ 中止。
    判据钉在"截止日子集"而不是全量上：全量会随日线往后延长而长，那不是漂移
    （10/17 补 10/16 那根 ⇒ 487，第一版把这条写死成 486，结果日线一更新全部间隙图就拒绝出）。
    """
    import asian_live_backtest as alb
    import weekend_gap_backtest as wg
    hourly, _q = alb.merge_hourly()
    daily, dorder = alb.load_daily()
    idx = {d: i for i, d in enumerate(dorder)}
    asian = {}
    for ts, c in hourly:
        d, hm = ts[:10], int(ts[11:13])
        if hm < 4 and (d not in asian or ts > asian[d][0]):
            asian[d] = (ts, c)
    rows = []
    for d, (m_ts, m) in asian.items():
        if d not in idx or idx[d] == 0:
            continue
        i = idx[d]
        P, st = daily[dorder[i - 1]], daily[d]
        if not (P and st):
            continue
        r = {"date": d, "P": P, "m": m, "a": m / P - 1, "settle": st, "ret": st / P - 1,
             "gap": wg.gap_days(dorder, i)}
        r["pr"] = wg.prod_price(r)
        rows.append(r)
    rows.sort(key=lambda r: r["date"])

    def tally(rs):
        c = {g: sum(1 for r in rs if r["gap"] == g) for g in sorted({r["gap"] for r in rs})}
        return {"n": len(rs), 1: c.get(1, 0), 2: c.get(2, 0), 3: c.get(3, 0),
                4: sum(v for k, v in c.items() if k >= 4)}

    exp = {"n": 486, 1: 391, 2: 1, 3: 89, 4: 5}
    base = tally([r for r in rows if r["date"] <= GAP_REC_CUTOFF])
    if base != exp:
        sys.exit("间隙样本在 ≤%s 上与 §49⑫ 记录不一致 %s ≠ %s ⇒ 样本定义漂了，图先不出"
                 % (GAP_REC_CUTOFF, base, exp))
    if len(rows) != exp["n"]:
        new = [r["date"] for r in rows if r["date"] > GAP_REC_CUTOFF]
        print("  间隙样本自检：≤%s 的 486 天逐组复现 §49⑫ ✓；日线已延到 %s ⇒ 全量 %d 天（新增 %s）"
              % (GAP_REC_CUTOFF, rows[-1]["date"], len(rows), ",".join(new)))
    return rows


def grp(rows, lo, hi=None):
    return [r for r in rows if r["gap"] >= lo and (hi is None or r["gap"] <= hi)]


def mae(rows, key):
    return sum(abs(key(r) - r["settle"]) for r in rows) / len(rows)


def hit(rows, key):
    """三分类方向命中率（±1% 阈值，与官方口径同一把尺）。"""
    import weekend_gap_backtest as wg
    return sum(1 for r in rows if wg.cls(key(r) / r["P"] - 1) == wg.cls(r["ret"])) / len(rows)


def perm_p(a, b, seed=SEED, draws=20000):
    """配对双侧符号翻转置换检验：H0 = 两规则的日误差无系统差异。返回 (Δ均值, t, p)。"""
    d = np.asarray(a, float) - np.asarray(b, float)
    rng = np.random.default_rng(seed)
    signs = rng.choice(np.array([-1.0, 1.0]), size=(draws, d.size))
    stat = (signs * d).mean(axis=1)
    obs = d.mean()
    p = float((np.abs(stat) >= abs(obs) - 1e-12).mean())
    t = obs / (d.std(ddof=1) / np.sqrt(d.size)) if d.std(ddof=1) > 0 else float("nan")
    return float(obs), float(t), p


def boot_ci(d, seed=SEED, draws=20000):
    """配对差的 95% bootstrap CI（重采样日，种子写死 ⇒ 重跑同值）。"""
    d = np.asarray(d, float)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(d), size=(draws, len(d)))
    means = d[idx].mean(axis=1)
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def mcnemar_p(a_hits, b_hits, n):
    """精确二项 McNemar：只看不一致的两格 b、c。"""
    from math import comb
    b = sum(1 for i in range(n) if a_hits[i] and not b_hits[i])
    c = sum(1 for i in range(n) if b_hits[i] and not a_hits[i])
    k = min(b, c)
    p = sum(comb(b + c, i) for i in range(k + 1)) / 2.0 ** (b + c - 1) if b + c else 1.0
    return b, c, min(1.0, p)


def fig8(rows):
    """休市间隙分组：报锚 vs 在用电子盘规则（§48/§49⑫ 那条"退回报锚"候选的否决证据）。

    升级版：不再画两组均值柱，而是画**配对差**（在用 − 报锚）的点 + 95% bootstrap CI。
    价格维看 ΔMAE（负 = 在用更好），方向维看 Δ命中率（正 = 在用更好）；CI 跨不跨 0 一眼可见。
    gap=2 只有 1 天，不画。
    """
    import weekend_gap_backtest as wg
    groups = [("常规\ngap≤1", grp(rows, 0, 1)), ("gap=2", grp(rows, 2, 2)),
              ("跨周末\ngap=3", grp(rows, 3, 3)), ("长假\ngap≥4", grp(rows, 4))]
    groups.append(("gap≥3\n合计", grp(rows, 3)))
    anchor = [mae(g, lambda r: r["P"]) for _, g in groups]
    prod = [mae(g, lambda r: r["pr"]) for _, g in groups]
    accA = [hit(g, lambda r: r["P"]) * 100 for _, g in groups]
    accB = [hit(g, lambda r: r["pr"]) * 100 for _, g in groups]
    g3 = grp(rows, 3)
    ah = [wg.cls(r["pr"] / r["P"] - 1) == wg.cls(r["ret"]) for r in g3]
    bh = [wg.cls(0.0) == wg.cls(r["ret"]) for r in g3]
    dm, t, p = perm_p([abs(r["P"] - r["settle"]) for r in g3],
                      [abs(r["pr"] - r["settle"]) for r in g3])
    b, c, mp = mcnemar_p(ah, bh, len(g3))

    # 只画有样本的组；gap=2 (n=1) 不画
    pg = [(lab, g) for lab, g in groups if lab != "gap=2"]
    y = np.arange(len(pg))
    dm_mean, dm_err, da_mean, da_err = [], [], [], []
    for i, (lab, g) in enumerate(pg):
        dmae = [abs(r["pr"] - r["settle"]) - abs(r["P"] - r["settle"]) for r in g]
        dacc = [(int(wg.cls(r["pr"] / r["P"] - 1) == wg.cls(r["ret"]))
                 - int(wg.cls(0.0) == wg.cls(r["ret"]))) * 100 for r in g]
        m1, (l1, h1) = float(np.mean(dmae)), boot_ci(dmae, seed=SEED + i)
        m2, (l2, h2) = float(np.mean(dacc)), boot_ci(dacc, seed=SEED + 100 + i)
        dm_mean.append(m1); dm_err.append([m1 - l1, h1 - m1])
        da_mean.append(m2); da_err.append([m2 - l2, h2 - m2])

    fig, ax = plt.subplots(1, 2, figsize=(FIG_W, 3.65), sharey=True)
    fig.subplots_adjust(left=0.225, right=0.985, top=0.84, bottom=0.31, wspace=0.12)
    ax[0].errorbar(dm_mean, y, xerr=np.array(dm_err).T, fmt="o", color=C_US,
                   ms=5.2, elinewidth=1.2, capsize=3, zorder=3)
    ax[1].errorbar(da_mean, y, xerr=np.array(da_err).T, fmt="o", color=C_US,
                   ms=5.2, elinewidth=1.2, capsize=3, zorder=3)
    for a in ax:
        a.axvline(0, color=C_MUTED, lw=0.9, zorder=1)
        a.set_ylim(len(pg) - 0.5, -0.5)
        a.grid(axis="x", alpha=0.7, zorder=0)
        a.set_axisbelow(True)
        for s_ in ("top", "right"):
            a.spines[s_].set_visible(False)
    ax[0].set_yticks(y)
    ax[0].set_yticklabels([lab.replace("\n", " ") + "（n=%d）" % len(g)
                           for lab, g in pg], fontsize=6.8)
    ax[0].set_xlim(-0.66, 0.30)
    ax[1].set_xlim(-2.0, 36.0)
    ax[0].set_xlabel("Δ MAE（在用 − 报锚，美元/天；负 = 在用更好）", fontsize=6.9)
    ax[1].set_xlabel("Δ 命中率（在用 − 报锚，pp；正 = 在用更好）", fontsize=6.9)
    ax[0].set_title("① 价格维：ΔMAE 的 95% CI", loc="left", pad=7, fontsize=8.6)
    ax[1].set_title("② 方向维：Δ命中率的 95% CI", loc="left", pad=7, fontsize=8.6)
    # 注记里的数全部现算，不写死（日线一延，p 值就变）
    dm3, dm_lo, dm_hi = dm_mean[-1], dm_mean[-1] - dm_err[-1][0], dm_mean[-1] + dm_err[-1][1]
    da3, da_lo, da_hi = da_mean[-1], da_mean[-1] - da_err[-1][0], da_mean[-1] + da_err[-1][1]
    fig.text(0.225, 0.135,
             "gap≥3：ΔMAE %+.3f [%+.3f, %+.3f]，p=%.3f ⇒ 跨 0，价格维不能说报锚更差"
             % (dm3, dm_lo, dm_hi, p),
             fontsize=6.2, color=C_MUTED, ha="left", va="center")
    fig.text(0.225, 0.055,
             "gap≥3：Δ命中率 %+.1fpp [%.1f, %.1f]，McNemar p=%.5f ⇒ 不跨 0，方向维才是否决依据；"
             "gap=2 仅 1 天，未画"
             % (da3, da_lo, da_hi, mp),
             fontsize=6.2, color=C_MUTED, ha="left", va="center")
    save(fig, "fig8-间隙分组.png")
    return {"ΔMAE(报锚−在用)": dm, "t": t, "perm_p": p, "mcnemar_b/c": (b, c), "mcnemar_p": mp,
            "n_gap3": len(g3), "mae_anchor": mae(g3, lambda r: r["P"]), "mae_prod": mae(g3, lambda r: r["pr"]),
            "acc_anchor": hit(g3, lambda r: r["P"]), "acc_prod": hit(g3, lambda r: r["pr"])}


# ---------------------------------------------------------------- 折价强度候选（常规日，随日线延长）
def fig6(rows):
    """把"折价是不是推过头了"拿去配对检验：8 个候选全部更差 ⇒ 参数不动。

    版式：两栏共享同一批候选（左 = 全样本 n=426，右 = |a|>1% 子集 n=111），
    每栏点 + 95% bootstrap CI，数字紧贴各自误差线右端 —— 不再有"数字离图很远"的问题。
    """
    reg = [r for r in rows if abs(r["a"]) <= 0.02]
    big = [r for r in reg if abs(r["a"]) > 0.01]

    def rule(ku, kd):
        return lambda r: r["P"] * (1 + (ku if r["a"] > 0 else kd) * r["a"])
    cands = [("跌侧 kd 0.4→0.2", rule(1.0, 0.2)), ("涨侧 ku 1.0→0.6", rule(0.6, 0.4)),
             ("跌侧 kd 0.4→0.6", rule(1.0, 0.6)), ("跌侧 kd 0.4→0.7", rule(1.0, 0.7)),
             ("涨侧 ku 1.0→0.5", rule(0.5, 0.4)), ("只把跌侧报锚 kd→0", rule(1.0, 0.0)),
             ("只把涨侧报锚 ku→0", rule(0.0, 0.4)), ("全部报锚 k=0", rule(0.0, 0.0))]
    base = rule(1.0, 0.4)
    out, cis_all, cis_big = [], [], []
    for i, (name, f) in enumerate(cands):
        d_all, _t, p_all = perm_p([abs(f(r) - r["settle"]) for r in reg],
                                  [abs(base(r) - r["settle"]) for r in reg])
        d_big, _t2, p_big = perm_p([abs(f(r) - r["settle"]) for r in big],
                                   [abs(base(r) - r["settle"]) for r in big])
        out.append((name, d_all, p_all, d_big, p_big))
        cis_all.append(boot_ci([abs(f(r) - r["settle"]) - abs(base(r) - r["settle"]) for r in reg],
                               seed=SEED + 200 + i))
        cis_big.append(boot_ci([abs(f(r) - r["settle"]) - abs(base(r) - r["settle"]) for r in big],
                               seed=SEED + 300 + i))

    fig, ax = plt.subplots(1, 2, figsize=(FIG_W, 3.7), sharey=True,
                           gridspec_kw={"width_ratios": [1.0, 1.0]})
    fig.subplots_adjust(left=0.245, right=0.985, top=0.84, bottom=0.20, wspace=0.06)
    y = np.arange(len(out))
    for k, (vals, cis) in enumerate(((None, cis_all), (None, cis_big))):
        pass
    # 左边界按所有 CI 的最左端再留 0.012，避免负向误差线被坐标轴截断
    x_left = min([lo for lo, hi in cis_all] + [lo for lo, hi in cis_big]) - 0.012
    panels = [(ax[0], cis_all, 1, 2, "① 全样本常规日（n=%d）" % len(reg), "p=%.3f"),
              (ax[1], cis_big, 3, 4, "② |a|>1%% 子集（n=%d）" % len(big), "p=%.3f")]
    for a, cis, i_d, i_p, title, _pf in panels:
        xmax = 0.0
        for i, o in enumerate(out):
            d, pv = o[i_d], o[i_p]
            col = C_ALT if pv < 0.05 else C_US
            lo, hi = cis[i]
            a.errorbar(d, i, xerr=[[d - lo], [hi - d]], fmt="o", color=col,
                       ms=5.0, elinewidth=1.2, capsize=3, zorder=3)
            a.annotate("%+.4f  p=%.3f%s" % (d, pv, " ★" if pv < 0.05 else ""),
                       (hi, i), xytext=(5, 0), textcoords="offset points",
                       va="center", ha="left", fontsize=5.9, color=col)
            xmax = max(xmax, hi)
        a.set_xlim(-0.02 if a is ax[0] else x_left, xmax + (0.12 if a is ax[1] else 0.09))
        a.axvline(0, color=C_MUTED, lw=0.9, zorder=1)
        a.set_ylim(len(out) - 0.45, -0.55)
        a.set_title(title, loc="left", pad=7, fontsize=8.4)
        a.grid(axis="x", alpha=0.65, zorder=0)
        a.set_axisbelow(True)
        for s_ in ("top", "right"):
            a.spines[s_].set_visible(False)
        a.set_xlabel("Δ MAE（美元/天；正 = 更差）", fontsize=7.0)
    ax[0].set_yticks(y)
    ax[0].set_yticklabels([o[0] for o in out], fontsize=6.9)
    ax[1].tick_params(axis="y", left=False, labelleft=False)
    fig.text(0.012, 0.945,
             "8 个折价候选：点估计全部更差，只有 2 个 CI 不跨 0（全样本）",
             fontsize=8.6, color=C_INK, ha="left", va="center")
    fig.text(0.012, 0.045,
             "点 = 日均 MAE 变化，误差线 = 95% bootstrap CI，橙 = 双侧置换 p<0.05；"
             "子集 111 天一条都不显著 ⇒ 只能说“方向没反”",
             fontsize=5.9, color=C_MUTED, ha="left", va="center")
    save(fig, "fig6-折价候选配对检验.png")
    return out, len(reg), len(big)


# ---------------------------------------------------------------- 死区（同构决策日，随 pitlib 库延长）
def season_signal():
    """在用信号 s = 0.5·归一化20日动量（A 块 `w0.0/g0.0 m0.5 d0/WTT`）在 19 个同构窗口上的取值。"""
    import json
    import pitlib
    import backtest_sweep as bs
    prof = json.load(open(os.path.join(ROOT, "data/measured.json")))["scorer"]["top"]["aggr"][0]
    sig = prof["A"]["signal"]
    vp = {"a_w": float(sig.split("w")[1].split("/")[0]), "gate": float(sig.split("g")[1].split(" ")[0]),
          "a_m": float(sig.split("m")[1].split(" ")[0]), "a_d": 0.0, "series": sig.split("/")[-1]}
    D = pitlib.load()
    prim = bs.build_primitives(D, list(D.wpsr.keys()))
    s, _cover = bs.make_signal(prim, vp, D.fut.n)
    windows = D.calendar_window(2007, 2025)
    dayset = {j for j in range(bs.J0, D.fut.n - 1) if prim["sigma"][j] is not None}
    days = [j for _t, idx in windows for j in idx if j in dayset]
    return np.array([s[j] for j in days]), vp, len(windows), sum(len(i) for _t, i in windows)


def in_use_B():
    """在用档的仓位参数，走 `daily.load_profile` —— 与生产**同一个事实源**。
    （写死 cap/地板的话，用户一旦拍板改地板（§49⑧b 挂着"退回 8%"），图还在画旧参数。）"""
    import daily
    cfg = daily.load_profile(daily.DEFAULT_PROFILE)
    return (daily.DEFAULT_PROFILE, float(cfg["cap"]), float(cfg["minpos"]),
            float(cfg["hyst"]), bool(cfg["voltgt"]))


def fig2():
    """仓位函数曲线：raw = cap·tanh(0.5·s) 与地板造成的死区（说明"为什么大多数日子都是满格地板"）。

    2026-11-11 放大重画：纸面字号 = 图内 pt × 14/16（构建器按 14.0 cm 嵌入 16.0 cm 画布）。
    目标纸面约 9 pt：轴标题/注记 10.5、刻度/图例 10.0、标题 10.8；曲线 3.0 pt。
    画布 6.30×3.70 in（1260×740 px），纸面高约 8.2 cm。
    """
    import math
    import backtest_sweep as bs
    prof, cap, minpos, hyst, voltgt = in_use_B()
    ss = np.linspace(-2.5, 2.5, 1201)
    raw = cap * np.tanh(bs.POS_SLOPE * ss)
    # 生产规则（daily.py 仓位链第 5 步）：|raw| 低于地板时取 ±minpos，符号继承前一日；
    # 其余保持 raw。s=0 处方向无定义，断开曲线并在 x=0 画虚线表示跳变。
    shown = np.where(np.abs(raw) < minpos, np.sign(ss) * minpos, raw).astype(float)
    shown[np.isclose(ss, 0.0)] = np.nan
    thr = math.atanh(minpos / cap) / bs.POS_SLOPE

    fig, ax = plt.subplots(figsize=(FIG_W, 3.70))
    # 左边界 0.205：放大后的 "−40%（cap）" 刻度标签约 0.8 in 宽，需给足位置。
    fig.subplots_adjust(left=0.205, right=0.985, top=0.855, bottom=0.200)

    ax.axvspan(-thr, thr, color="#EAF2F8", alpha=1.0, zorder=0)
    for x in (-thr, thr):
        ax.axvline(x, color="#5486AD", lw=1.0, ls=(0, (4, 3)), zorder=1.5)
    for y in (cap, minpos, -minpos, -cap):
        ax.axhline(y, color="#D9E0E6", lw=0.9, zorder=0.5)
    ax.axhline(0, color="#65717D", lw=1.1, zorder=0.6)

    ax.plot(ss, raw, color="#8EAFCA", lw=2.0, label="tanh 原值")
    ax.plot(ss, shown, color=C_US, lw=3.0, label="地板后输出 ±%.0f%%" % (minpos * 100))
    ax.plot([0, 0], [-minpos, minpos], color=C_US, lw=1.6, ls=":", zorder=2)
    # 地板与曲线的交点
    ax.plot([-thr, thr], [-minpos, minpos], "o", ms=6.0, mfc="white",
            mec=C_US, mew=1.5, zorder=5)
    # s=2 处曲线仍在上升：直接标出数值，避免读者以为"大信号也恒定 ±10%"
    v2 = cap * math.tanh(bs.POS_SLOPE * 2.0)
    ax.plot([2], [v2], "o", ms=7.0, mfc=C_US, mec="white", mew=1.2, zorder=5)
    # 标签放回右上、贴近 +40% 灰线上方但不压线；短引线从标签下缘指向 s=2 点，允许穿过灰线。
    ax.annotate(r"s=2 $\rightarrow$ +%.1f%%" % (v2 * 100), xy=(2, v2),
                xytext=(1.95, cap * 1.11), ha="center", va="center",
                fontsize=10.5, color=C_US, zorder=6,
                arrowprops=dict(arrowstyle="-", color=C_US, lw=1.2,
                                shrinkA=3, shrinkB=6))

    # 死区标注：放到色带左侧空白区，浅红圆角牌 + 细引线，不再把红字压在色带/虚线上。
    # 牌底与色带同色（#EAF2F8），边框沿用色带虚线的 #5486AD，形成同一套标注语言。
    y_tag = cap * 0.66
    ax.annotate("死区 |s| < %.3f\n78.6%% 的决策日" % thr,
                xy=(-thr, y_tag), xytext=(-1.866, y_tag),
                ha="left", va="center", fontsize=10.5, color="#173B5E",
                linespacing=1.35, zorder=7,
                bbox=dict(boxstyle="round,pad=0.55,rounding_size=0.28",
                          facecolor="#EAF2F8", edgecolor="#5486AD", linewidth=0.8),
                arrowprops=dict(arrowstyle="-|>", color="#5486AD", lw=1.0,
                                mutation_scale=12, shrinkA=0, shrinkB=0))

    ax.set_yticks([-cap, -minpos, 0, minpos, cap])
    ax.set_yticklabels(["−%.0f%%（cap）" % (cap * 100), "−%.0f%%（地板）" % (minpos * 100), "0",
                        "+%.0f%%（地板）" % (minpos * 100), "+%.0f%%（cap）" % (cap * 100)],
                       fontsize=10.0)
    ax.tick_params(axis="both", labelsize=10.0, length=3.5, width=1.0)
    ax.set_xlabel("标准化信号 s", fontsize=10.5, labelpad=2)
    ax.set_ylabel("仓位（占本金比例）", fontsize=10.5, labelpad=6)
    ax.set_ylim(-cap * 1.3, cap * 1.30)
    ax.set_xlim(-2.5, 2.5)
    ax.set_xticks([-2, -1, 0, 1, 2])
    ax.legend(loc="lower right", frameon=False, fontsize=10.0,
              handlelength=2.0, labelspacing=0.5, borderaxespad=0.2)
    ax.grid(axis="y", alpha=0.6)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)

    fig.text(0.02, 0.935, "±%.0f%% 地板把 |s|<%.3f 的弱信号压成恒定仓位"
             % (minpos * 100, thr), ha="left", va="bottom", fontsize=10.8)
    fig.text(0.02, 0.018,
             "仅画第 2 步原始仓位与第 5 步地板；波动缩放、迟滞、跳变层、w_fix 见正文",
             ha="left", va="bottom", fontsize=10.0, color=C_MUTED)
    save(fig, "fig2-仓位函数.png")


def fig3():
    """同构决策日的 |s| 分布 ⇒ 地板死区有多大（§49④ 那条副作用的图证）。"""
    import math
    import backtest_sweep as bs
    s, vp, nwin, nall = season_signal()
    a = np.abs(s)
    _prof, cap, minpos, _hyst, _vt = in_use_B()
    fig, ax = plt.subplots(figsize=(FIG_W, 2.9))
    bins = np.arange(0, min(a.max(), 3.0) + 0.1, 0.1)
    ax.hist(a[a <= 3.0], bins=bins, color=C_SOFT, edgecolor="white", lw=0.6,
            zorder=2)
    rows = []
    for mp in sorted({0.02, 0.08, 0.10, 0.12, round(minpos, 4)}):
        thr = math.atanh(mp / cap) / bs.POS_SLOPE if mp < cap else float("nan")
        share = float((a < thr).mean() * 100)
        rows.append((mp, thr, share, int((a < thr).sum())))
    for i, (mp, thr, share, k) in enumerate(rows):
        cur = abs(mp - minpos) < 1e-9
        col = C_US if cur else C_BASE
        ax.axvline(thr, color=col, lw=1.6 if cur else 1.0, ls="-" if cur else "--")
        ax.annotate("地板 %.0f%%：|s|<%.3f ⇒ %.1f%% 的决策日%s"
                    % (mp * 100, thr, share, "（现用）" if cur else ""),
                    (0.99, 0.96 - 0.075 * i), xycoords="axes fraction", ha="right",
                    fontsize=6.4, color=col)
    ax.set_xlabel("标准化信号绝对值 |s|（19 个同构窗口 · %d 个决策日）" % len(a))
    ax.set_ylabel("决策日数")
    cur_share = float((a < math.atanh(minpos / cap) / bs.POS_SLOPE).mean() * 100)
    ax.set_title("信号强度分布：%.1f%% 的决策日落在 ±%.0f%% 地板内"
                 % (cur_share, minpos * 100), loc="left", pad=8)
    ax.grid(axis="y", alpha=0.8)
    ax.set_axisbelow(True)
    for s2 in ("top", "right"):
        ax.spines[s2].set_visible(False)
    fig.tight_layout()
    save(fig, "fig3-信号死区.png")
    return len(a), nwin, rows


# ---------------------------------------------------------------- 每日流水线示意
def latest_card():
    """台账里**当天真正交出去**的那张卡（原值，不重算），给 fig1 的"当日实例"格用。

    10/17 修两处（与审计 P0-1 同一族，都是在图上把"没交出去的数"印成交出去的）：
      · 旧写法 = "最后一条有 sub_price 的行"。北京 12:00 之后的诊断重跑会通过
        `write_ledger` 的 carry-over 继承到实交值 ⇒ 图会把下午漂移过的卡当成当天交的；
        更糟的是次日清晨的**滞后锚点补写行**也会带上实交值（10-15 早上写过 anchor=10-13 的行）。
        改用 `parse_settlement.pick_submitted_rows`（最早有实交的北京日 + 截止前最后一次）。
      · `a` 直接读 `asian_shadow.json` 而**不校验它是不是同一张卡**的电子盘读数 ⇒
        那天没跑 asian_check 时，图会把昨天的 a 印在今天的价格旁边。
        现在对不上就返回 None，图里印"—（当日无读数）"而不是硬凑一个数。
    """
    import parse_settlement as P
    rows = list(csv.DictReader(open(os.path.join(ROOT, "data/submissions_log.csv"))))
    mine = P.pick_submitted_rows(rows)
    r = mine[max(mine)]
    try:
        sh = json.load(open(os.path.join(ROOT, "data/asian_shadow.json")))
    except Exception:
        sh = {}
    a = sh.get("a") if sh.get("anchor_date") == r.get("anchor_date") else None
    t = dt.datetime.strptime(r["run_at"], "%Y-%m-%dT%H:%M:%SZ") + dt.timedelta(hours=8)
    lab = {"1": "涨", "0": "平", "-1": "跌"}[str(int(float(r["label"])))]
    sub = (r["sub_price"] or "").strip()
    # 未登记实交（每天早晨出卡到 `--submitted` 之间那段窗口）⇒ sub 是空串，
    # 直接 float() 会让整张图崩在最后一格；这里给 None，由 fig1 打"尚未登记"。
    match = None if not sub else (
        abs(float(sub) - float(r["pred_price"])) < 0.005
        and abs(float(r["sub_pos"]) - float(r["position"])) < 5e-4)
    return {"day": t.date().isoformat(), "hhmm": t.strftime("%H:%M"),
            "anchor": float(r["anchor"]), "a": a, "card": float(r["pred_price"]),
            "label": lab, "pos": float(r["position"]), "sub": sub or "（尚未登记）",
            "match": match}


def fig1():
    """一天怎么走（示意图，不含测量值）：数据 → 卡面 → 人工抄交 → 结算回灌。

    最贵的两次损失都不在模型里，而在"卡面 → 网页"那一步，所以 ④⑤ 单独用暖色框出。
    """
    fig, ax = plt.subplots(figsize=(FIG_W, 5.6))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 15.5)
    ax.axis("off")

    def box(cx, cy, lines, fc, ec, fs=8.0, bold_first=True):
        txt = "\n".join(lines)
        ax.text(cx, cy, txt, ha="center", va="center", fontsize=fs, zorder=3,
                linespacing=1.45,
                bbox=dict(boxstyle="round,pad=0.45", fc=fc, ec=ec, lw=1.0))

    def arrow(x0, y0, x1, y1, col="#65717D"):
        ax.annotate("", xy=(x1, y1), xytext=(x0, y0),
                    arrowprops=dict(arrowstyle="-|>", color=col, lw=1.0,
                                    shrinkA=2, shrinkB=2), zorder=1)

    L, R = 2.55, 7.55
    box(L, 13.0, ["① 数据层（PIT）", "Yahoo BZ=F 日线 → 锚 P",
                   "电子盘 UTC00–03 → a", "影子层：EIA / 新闻 / ICE"],
        "#EAF2F8", C_US)
    box(L, 9.95, ["② daily.py 出卡", "价 = 锚 × (1 + ku/kd·a)",
                  "仓 = cap · tanh(0.5s) → 地板", "w_fix：价与仓强制同号"],
        "#EAF2F8", C_US)
    box(L, 7.35, ["③ 卡面三个数", "预测价 ｜ ±1% 标签 ｜ 仓位"],
        "#EAF2F8", "#5486AD")
    ex = latest_card()
    a_txt = ("a = %+.2f%%" % (ex["a"] * 100)) if ex["a"] is not None else "a = —"
    box(L, 4.65,
        ["当日实例（%s %s 北京）" % (ex["day"][5:], ex["hhmm"]),
         "锚 P = %.2f ｜ %s" % (ex["anchor"], a_txt),
         "预测价 = %.2f" % ex["card"],
         "标签 %s ｜ 仓 %+.0f%%" % (ex["label"], ex["pos"] * 100),
         "实交 %s ｜ %s" % ("%.2f" % float(ex["sub"]) if str(ex["sub"]).replace(".", "", 1).isdigit()
                             else ex["sub"],
                             "与卡面一致 ✓" if ex["match"] else "不一致 !!")],
        "#FFFFFF", "#D9E0E6", fs=7.5)

    box(R, 7.35, ["④ 人工抄进网页", "只许抄，不许改"], "#EAF2F8", "#173B5E")
    box(R, 5.70, ["⑤ 12:00 北京截止", "漏交 = 按躺平计"], "#EAF2F8", "#173B5E")
    box(R, 4.05, ["⑥ 15:08 官方结算表", "parse_settlement 逐日核对"],
        "#EAF2F8", C_OK)
    box(R, 2.40, ["⑦ 影子台账", "8 个候选档同日记账"], "#EAF2F8", C_BASE)

    arrow(L, 11.85, L, 11.20)
    arrow(L, 8.80, L, 8.20)
    arrow(L, 6.50, L, 5.85, "#173B5E")
    arrow(4.45, 7.35, 6.55, 7.35, "#173B5E")
    arrow(R, 6.72, R, 6.22, "#173B5E")
    arrow(R, 5.07, R, 4.57, C_OK)
    arrow(R, 3.42, R, 2.92, C_BASE)

    ax.text(0.1, 0.55,
            "红色两处 = 初赛至今唯一真正失控的环节：10/12 手改 103.28、10/15 交旧卡 105.37；"
            "10/16 起实交 = 卡面。",
            fontsize=7.2, color="#173B5E", va="center")
    save(fig, "fig1-每日流水线.png")


# ---------------------------------------------------------------- 入口
def main(argv):
    want = [a for a in argv if not a.startswith("--")]
    if not os.path.isdir(FIG_DIR):
        os.makedirs(FIG_DIR)
    recs = official_tables()
    if not recs:
        print("读不到官方表"); return 1
    print("官方表 %d 份：%s" % (len(recs), "、".join(r["file"][:12] for r in recs)))
    todo = want or ["fig4", "fig9", "fig5", "fig7", "fig8", "fig6", "fig3", "fig2", "fig1"]
    if "fig4" in todo:
        fig4(recs)
    if "fig9" in todo:
        fig9(recs[-1])
    if "fig9multi" in todo:
        fig9_multi()
    if "fig10_3" in todo:
        fig10_3()
    if "fig9_2" in todo:
        fig9_2()
    if "fig7" in todo:
        for n, v, rk, tie in fig7(recs[-1]):
            print("   %-22s 我方 %-10.4g 第%-4d 同值 %d 队" % (n, v, int(rk), tie))
    if "fig5" in todo:
        led = daily_ledger(recs[-1])
        if "--check" in argv:
            print("  台账重算 vs 官方总量对账：")
            if not fig5_check(recs[-1], led):
                sys.exit("  !! 对不上 ⇒ fig5 不出")
        fig5(recs[-1], led)
    if "fig8" in todo or "fig6" in todo:
        rows = gap_rows()
        print("  间隙样本自检通过：n=%d" % len(rows))
        if "fig8" in todo:
            st = fig8(rows)
            print("   gap≥3：报锚 MAE %.4f / 在用 %.4f  Δ%+.4f t=%.2f 置换p=%.3f | "
                  "Acc %.1f%% vs %.1f%%  McNemar b/c=%s p=%.5f"
                  % (st["mae_anchor"], st["mae_prod"], -st["ΔMAE(报锚−在用)"], st["t"], st["perm_p"],
                     st["acc_prod"] * 100, st["acc_anchor"] * 100, st["mcnemar_b/c"], st["mcnemar_p"]))
            DOC["fig8"] = st
        if "fig6" in todo:
            out, nreg, nbig = fig6(rows)
            print("  常规日 n=%d（|a|>1%% 子集 n=%d）" % (nreg, nbig))
            for name, d, p, db, pb in out:
                print("   %-22s Δ%+.4f p=%.3f 子集Δ%+.4f p=%.3f" % (name, d, p, db, pb))
            DOC["fig6"] = (nreg, nbig, out)
    if "fig3" in todo:
        n, nwin, rows = fig3()
        print("  同构窗口 %d 个 / 决策日 %d 个" % (nwin, n))
        for mp, thr, share, k in rows:
            print("   地板 %.2f ⇒ 阈值 %.4f ⇒ %d/%d = %.1f%% 天平" % (mp, thr, k, n, share))
        DOC["fig3"] = (n, nwin, rows)
    if "fig2" in todo:
        fig2()
    if "fig1" in todo:
        fig1()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

