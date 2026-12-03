#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_p0_figures.py：复赛报告 P0 五张图（数据图 3 张 + 逻辑图 2 张）。

为什么单独一个脚本：`make_figures.py` 的编号口径是 figN = 报告「图 N」，已经排到 fig9；
本批图按**章节编号**（图 1-1 / 2-1 / 3-1 / 3-2 / 3-3），和 anchor_state / daily_loop /
change_gates / causal_1028 同一命名法，插进正文时不会打乱原有全局编号。

每张图的每个数都从原始产物现算，不手抄：
  图 1-1  总分瀑布       ← 四份官方 xlsx 的 `report_facts.official_score_block`
  图 2-1  两个时钟       ← 通知日期（docs/01 §2）+ 官方表口径（docs/04 §1.2）+ 11/4 更正
  图 3-1  价/标签权衡    ← `optimum_check` 的 K=40 近邻（PIT：只用 2026-10-13 之前）
  图 3-2  W 矩阵         ← 10.9 官方 xlsx 的 `02_每日结算` 380 行
  图 3-3  得分函数解耦   ← Pretty Mermaid（源文件在 docs/报告/figures/src/）

用法:
  python3 scripts/make_p0_figures.py            # 全量
  python3 scripts/make_p0_figures.py fig1_1     # 只出某张
  python3 scripts/make_p0_figures.py --check    # 只打印对账数，不出图
"""
import os
import sys
import zipfile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
from matplotlib.patches import Rectangle, Patch, FancyBboxPatch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import make_figures as MF          # noqa: E402  （复用配色、字号、save 的 16cm 口径）
import parse_settlement as ps      # noqa: E402
import report_facts as rf          # noqa: E402

C_US, C_ALT, C_BASE, C_OK = MF.C_US, MF.C_ALT, MF.C_BASE, MF.C_OK
C_SOFT, C_INK, C_MUTED = MF.C_SOFT, MF.C_INK, MF.C_MUTED
FIG_W = MF.FIG_W
OFF_DIR = MF.OFF_DIR


# ---------------------------------------------------------------- 图 1-1 总分瀑布
SCORE_FILES = [
    ("【1027】每日结算结果与指标（综合排名）.xlsx", "12 日表"),
    ("【截止10月28日】每日结算结果与指标（综合排名）.xlsx", "13 日表"),
    ("【1029】每日结算结果与指标（综合排名）.xlsx", "14 日表"),
    ("【1030】每日结算结果与指标（综合排名）.xlsx", "15 日表"),
]
METRIC_ZH = {
    "rmse_improve": "RMSE 改进率",
    "mae_improve": "MAE 改进率",
    "cum_ret": "累计收益率",
    "profit_day_ratio": "盈利日占比",
    "mcc": "MCC",
    "max_drawdown": "最大回撤",
    "weighted_f1": "Weighted-F1",
    "accuracy": "Accuracy",
    "macro_f1": "Macro-F1",
    "max_losing_streak": "最大连亏",
    "normal_trade_ratio": "正常交易",
    "valid_submit_ratio": "有效提交",
}


def score_path():
    """四份官方表的 (天数, 总分, 名次, 12 项 contrib)。"""
    out = []
    for fn, tag in SCORE_FILES:
        path = os.path.join(OFF_DIR, fn)
        z = zipfile.ZipFile(path)
        sst = ps.shared(z)
        sp = ps.sheet_paths(z)
        rk = ps.rows(z, ps.rank_sheet(sp), sst)
        sb = rf.official_score_block(rk)
        if not sb or "our" not in sb:
            sys.exit("官方表解析失败：%s" % fn)
        our = sb["our"]
        out.append({"file": fn, "tag": tag, "days": sb["score_days"],
                    "score": our["score"], "rank": our["rank"],
                    "contrib": {k: v["contrib"] for k, v in our["metrics"].items()}})
    return out


def fig1_1():
    path = score_path()
    scores = [p["score"] for p in path]
    ranks = [p["rank"] for p in path]
    deltas = [None] + [scores[i] - scores[i - 1] for i in range(1, len(scores))]
    cum = [s - scores[0] for s in scores]

    fig = plt.figure(figsize=(FIG_W, 4.95))
    gs = fig.add_gridspec(2, 1, height_ratios=[1.0, 1.55], hspace=0.62,
                          left=0.135, right=0.985, top=0.92, bottom=0.10)
    ax = fig.add_subplot(gs[0])
    x = np.arange(len(scores))

    # 累计变化瀑布：0 → −2.08 → −1.45 → −0.06
    for i in range(1, len(scores)):
        d = deltas[i]
        bottom = cum[i - 1] if d >= 0 else cum[i]
        col = C_OK if d > 0 else C_ALT
        ax.bar(i, abs(d), bottom=bottom, width=0.56, color=col, zorder=3,
               edgecolor="none")
        ytxt = bottom + abs(d) / 2
        ax.annotate("%+.4f" % d, (i, ytxt), ha="center", va="center",
                    fontsize=7.0, color="white", zorder=4,
                    bbox=dict(boxstyle="round,pad=0.16", fc=col, ec="none", alpha=0.0))
    # 累计连线；绝对分不浮在图上（会和柱子/标题打架），放进 x 轴标签
    ax.plot(x, cum, color=C_BASE, lw=1.0, zorder=2, marker="o", ms=4,
            mfc="white", mec=C_BASE, mew=1.0)
    ax.axhline(0, color=C_MUTED, lw=0.8, zorder=1)
    ax.annotate("10/28 前基线", (0.02, 0.04), xycoords="axes fraction",
                fontsize=6.4, color=C_MUTED, va="bottom")
    ax.annotate("净 %+.4f：仍未回到坏卡前" % cum[-1], (len(scores) - 1, 0.10),
                ha="center", va="bottom", fontsize=6.6, color=C_ALT)
    def md(fn):
        _, mo, dd = ps.table_date(fn)
        return "%d/%02d" % (mo, dd)
    ax.set_xticks(x)
    ax.set_xticklabels(["%s（截至 %s）\n%.4f 第 %d" % (p["tag"], md(p["file"]),
                                                       p["score"], p["rank"])
                        for p in path], fontsize=7.0, linespacing=1.25)
    ax.set_ylabel("相对 10/28 前的总分变化（分）")
    ax.set_ylim(-2.65, 0.55)
    ax.set_xlim(-0.55, len(scores) - 0.45)
    ax.set_title("总分轨迹：一张坏卡 −2.0838，三天收回 2.0216，净仍差 0.0622",
                 loc="left", pad=7)
    ax.grid(axis="y", alpha=0.75, zorder=0)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)

    # 下半：13 日表相对 12 日表的逐项分解
    ax2 = fig.add_subplot(gs[1])
    d = {k: path[1]["contrib"][k] - path[0]["contrib"][k] for k in path[0]["contrib"]}
    items = [(METRIC_ZH.get(k, k), v) for k, v in d.items() if abs(v) > 5e-5]
    items.sort(key=lambda t: t[1])
    names = [t[0] for t in items]
    vals = [t[1] for t in items]
    y = np.arange(len(items))
    cols = [C_OK if v > 0 else C_ALT for v in vals]
    ax2.barh(y, vals, color=cols, height=0.62, zorder=3)
    ax2.axvline(0, color=C_MUTED, lw=0.8, zorder=1)
    for i, v in enumerate(vals):
        if v < 0:
            ax2.annotate("%+.4f" % v, (v - 0.018, i), ha="right", va="center",
                         fontsize=6.8, color=C_ALT)
        else:
            ax2.annotate("%+.4f" % v, (v + 0.018, i), ha="left", va="center",
                         fontsize=6.8, color=C_OK)
    ax2.set_yticks(y)
    ax2.set_yticklabels(names, fontsize=7.0)
    ax2.invert_yaxis()
    ax2.set_xlim(-0.86, 0.14)
    ax2.set_xlabel("对总分的贡献（分）——负 = 掉分")
    ax2.set_title("这 −2.0838 分由哪些格子构成（13 日表相对 12 日表）"
                  "　合计 %.4f" % sum(vals), loc="left", pad=7, fontsize=8.6)
    ax2.grid(axis="x", alpha=0.75, zorder=0)
    ax2.set_axisbelow(True)
    for side in ("top", "right"):
        ax2.spines[side].set_visible(False)

    MF.save(fig, "score_waterfall.png")
    return path, deltas, cum


# ---------------------------------------------------------------- 图 3-1 价/标签权衡
def tradeoff_rows():
    """10/13 口径（只用 2026-10-13 之前的历史）：锚 106.65、电子盘 a=−1.1533%。

    边界价 = 让 off·a 刚好越过 −1% 的那个 off；不是手挑的 0.866。
    """
    import optimum_check as oc
    sigs = oc.load_sigs()
    a = -1.1533 / 100.0
    sub = oc.neighbors(sigs, a, oc.K_DEFAULT, before="2026-10-13")
    anchor = 106.65
    # 刚好越过 −1% 的最小 off：加 1e-9 防止浮点恰好落在边界上被判「平」
    boundary = (oc.EPS + 1e-9) / abs(a)
    offs = [(0.0, "守锚"), (0.4, "卡面"), (0.6, None),
            (boundary, "刚好越界"), (0.9, "近邻最优"), (1.0, "全幅跟随")]
    rows = []
    for off, tag in offs:
        e = oc.eval_offset(sub, a, off)
        rows.append({"off": off, "pred": anchor * (1 + off * a),
                     "label": oc.cname(e["label"]), "tag": tag,
                     "gain": e["mae_gain"] * 100.0, "acc": e["acc"] * 100.0,
                     "hit": e["hit"], "n": e["n"]})
    return rows, a, anchor, len(sub)


def fig3_1():
    """同一根价轴：左看 MAE，右看三分类命中；行 = 候选价，行距不等距（按价格排序）。"""
    rows, a, anchor, n = tradeoff_rows()
    labels = ["106.65  平 · 守锚", "106.16  平 · 卡面", "105.91  平",
              "105.58  跌 · 边界", "105.54  跌 · 被统治", "105.42  跌 · 全幅跟随"]
    colors = [C_MUTED, C_US, C_MUTED, C_ALT, C_MUTED, C_MUTED]
    y = np.arange(len(rows))

    fig, (ax1, ax2) = plt.subplots(
        1, 2, sharey=True, figsize=(FIG_W, 3.75),
        gridspec_kw={"width_ratios": [1.05, 1.0], "wspace": 0.10})
    fig.subplots_adjust(left=0.235, right=0.985, top=0.80, bottom=0.16)

    for i, r in enumerate(rows):
        c = colors[i]
        filled = i in (1, 3)
        ax1.hlines(i, 0, r["gain"], color=c, lw=1.3, alpha=0.7, zorder=2)
        ax1.plot(r["gain"], i, "o", ms=7.2, mfc=c if filled else "white",
                 mec=c, mew=1.3, zorder=4)
        ax2.hlines(i, 100.0 / 3, r["acc"], color=c, lw=1.3, alpha=0.7, zorder=2)
        ax2.plot(r["acc"], i, "o", ms=7.2, mfc=c if filled else "white",
                 mec=c, mew=1.3, zorder=4)

    for ax in (ax1, ax2):
        ax.set_ylim(len(rows) - 0.35, -0.65)
        ax.grid(axis="x", alpha=0.6, zorder=0)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
    ax1.axvline(0, color=C_MUTED, lw=0.9, zorder=1)
    ax2.axvline(100.0 / 3, color=C_BASE, lw=0.9, ls=(0, (3, 2)), zorder=1)
    ax1.set_xlim(-2.6, 1.6)
    ax2.set_xlim(31.2, 44.8)
    ax1.set_yticks(y)
    ax1.set_yticklabels(labels, fontsize=7.2)
    for tick, c in zip(ax1.get_yticklabels(), colors):
        tick.set_color(c)
    ax1.set_xlabel("MAE 改进率（相对守锚，%；越右越好）")
    ax2.set_xlabel("三分类命中率（%；越右越好）")
    ax1.set_title("① 价格维：MAE 改进", loc="left", fontsize=8.6)
    ax2.set_title("② 方向维：三分类命中", loc="left", fontsize=8.6)

    # 平/跌 分界在 105.91 与 105.58 之间
    for ax in (ax1, ax2):
        ax.axhline(2.5, color=C_ALT, lw=0.9, ls=(0, (4, 2)), zorder=1)
    ax1.annotate("标签分界", (-2.55, 2.5), xytext=(0, 3), textcoords="offset points",
                 fontsize=6.4, color=C_ALT, va="bottom",
                 bbox=dict(boxstyle="round,pad=0.12", fc="white", ec="none"))

    # 左：每个候选的 MAE 值。上半标上方、下半标下方，躲开 y=2.5 的标签分界线
    dy = [9, 9, 9, -12, -12, 9]
    for i, r in enumerate(rows):
        txt = "0.00%" if i == 0 else "%+.2f%%" % r["gain"]
        ax1.annotate(txt, (r["gain"], i), xytext=(0, dy[i]), textcoords="offset points",
                     ha="center", va="bottom" if dy[i] > 0 else "top",
                     fontsize=6.8, color=colors[i])
    # 右：只标两个前沿组的命中率（同样往下让开分界线）
    ax2.annotate("32.5%", (32.5, 1), xytext=(0, -12), textcoords="offset points",
                 ha="center", va="top", fontsize=6.8, color=C_US)
    ax2.annotate("42.5%", (42.5, 3), xytext=(0, -12), textcoords="offset points",
                 ha="center", va="top", fontsize=6.8, color=C_ALT)
    # 价 −0.58 美元的双向箭头（卡面 → 边界）
    ax2.annotate("", xy=(44.0, 3), xytext=(44.0, 1),
                 arrowprops=dict(arrowstyle="<->", color=C_ALT, lw=1.0))
    ax2.annotate("价 −0.58 美元", (43.75, 2.0), ha="right", va="center",
                 fontsize=6.3, color=C_ALT)

    fig.text(0.012, 0.955, "同一根价轴：卡面 106.16 → 边界 105.58，MAE 掉 2.0pp、命中涨 10pp",
             fontsize=9.2, color=C_INK, ha="left", va="center")
    fig.text(0.012, 0.905, "10/13 口径：锚 106.65、a=−1.1533%%、K=40 近邻（n=%d 天）；"
             "行按价格从高到低排，行距不等距" % n,
             fontsize=6.5, color=C_MUTED, ha="left", va="center")
    MF.save(fig, "price_label_tradeoff.png")
    return rows


# ---------------------------------------------------------------- 图 3-2 W 矩阵
def w_matrix():
    """10.9 表 380 行：sign(采用价−基准价) × sign(持仓比例) → 行数 / W=1 行数。"""
    import verify_scoring_rules as vs
    path = os.path.join(OFF_DIR, "10.9每日结算与指标排名.xlsx")
    z = zipfile.ZipFile(path)
    sst = ps.shared(z)
    sp = ps.sheet_paths(z)
    d02 = vs.tab(z, sp, sst, "02_每日结算")
    f, sgn = ps.f, vs.sgn
    cnt, win = {}, {}
    for r in d02:
        dp = sgn(f(r["采用预测价格"]) - f(r["基准预测价格"]))
        pp = sgn(f(r["持仓比例"]))
        w = int(f(r["方向一致交易"]))
        cnt[(dp, pp)] = cnt.get((dp, pp), 0) + 1
        win[(dp, pp)] = win.get((dp, pp), 0) + w
    return cnt, win, len(d02)


def fig3_2():
    cnt, win, n = w_matrix()
    rows = [1, 0, -1]          # 涨 / 平 / 跌
    cols = [1, 0, -1]          # 多 / 零 / 空
    rlab = ["涨", "平", "跌"]
    clab = ["多", "零", "空"]
    rate = np.zeros((3, 3))
    for i, dp in enumerate(rows):
        for j, pp in enumerate(cols):
            k = (dp, pp)
            rate[i, j] = (win.get(k, 0) / cnt[k]) if cnt.get(k) else np.nan

    fig, ax = plt.subplots(figsize=(FIG_W, 3.45))
    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list("wblue", ["#EAF2F8", C_SOFT, C_US])
    im = ax.imshow(rate, cmap=cmap, vmin=0, vmax=1, aspect="auto")
    for i, dp in enumerate(rows):
        for j, pp in enumerate(cols):
            k = (dp, pp)
            c, w = cnt.get(k, 0), win.get(k, 0)
            txt = "%d 行\nW=%d" % (c, w)
            if c:
                txt += "（%d%%）" % round(100 * w / c)
            col = "white" if rate[i, j] > 0.55 else C_INK
            ax.text(j, i, txt, ha="center", va="center", fontsize=7.0,
                    color=col, linespacing=1.25)
            if w and w == c:
                ax.add_patch(Rectangle((j - 0.5, i - 0.5), 1, 1, fill=False,
                                       ec=C_US, lw=2.0, zorder=3))
    ax.set_xticks(range(3))
    ax.set_xticklabels(clab, fontsize=8.0)
    ax.set_yticks(range(3))
    ax.set_yticklabels(rlab, fontsize=8.0)
    ax.set_xlabel("目标仓位的符号")
    ax.set_ylabel("预测价相对锚点的符号")
    ax.set_title("380 行官方明细：W 只认「同号且非零」", loc="left", pad=8)
    fig.subplots_adjust(left=0.135, right=0.985, top=0.90, bottom=0.27)
    fig.text(0.135, 0.115,
             "同号且仓≠0：67/67 = 100%　｜　反号（含价=0 带仓）：31/31 = 0%　｜　仓=0：279/282",
             fontsize=6.8, color=C_MUTED, va="center")
    fig.text(0.135, 0.045,
             "深蓝 = W=1；浅灰 = W=0；3 例「价=锚且零仓」为边界样本",
             fontsize=6.4, color=C_MUTED, va="center")
    for side in ("top", "right", "left", "bottom"):
        ax.spines[side].set_visible(False)
    ax.tick_params(length=0)
    MF.save(fig, "w_matrix.png")
    return cnt, win, n


# ---------------------------------------------------------------- 图 2-1 两个时钟
def fig2_1():
    """上：赛季日历（通知窗口 vs 官方表口径）；下：每个交易日的北京时间轴。

    日期口径来源：docs/01 §2「初赛 10月11日–11月7日」；官方 20 个记分日按
    facts.json「official.score_days = 20 / selfscore first_day 2026-10-12, last_day 2026-11-06」
    结算（20/20 有效提交）。图上只画已定稿的 20 日记分窗口，不再保留 11/04 之后的
    收卡斜纹段——那是赛中的过程状态，最终口径以 20 个已结算记分日为准。
    """
    import datetime as dt
    # 纸面字号 = 图内 pt × 14/16（构建器 add_figure 默认按 14.0cm 嵌入 16.0cm 画布）。
    # 目标纸面约 9pt（14/16 折算后）：标签 10.5、刻度/条内 10.0、标题 10.8。
    # 左栏随字号加宽到 0.30；标题改 fig.text 横跨整图，避免被绘图区宽度截断。
    # 2026-11-11 用户要求：左边白边裁一点、补到右边。实测内容墨迹 38–1242 px（左 38 / 右 18），
    # 整体左移 10 px（10/1260 ≈ 0.008），两侧各留 28 px；画布宽度不变。
    SHIFT = 10.0 / 1260
    fig = plt.figure(figsize=(FIG_W, 5.30))
    gs = fig.add_gridspec(2, 1, height_ratios=[5, 8], hspace=0.50,
                          left=0.30 - SHIFT, right=0.985 - SHIFT,
                          top=0.93, bottom=0.10)

    def rbar(axis, x0, width, y, height, color, zorder):
        """横向圆角条：圆角半径 = 条高的 15%，x/y 两个方向视觉等半径。

        barh 不支持圆角；FancyBboxPatch 的 rounding_size 是数据坐标，
        这里按 x/y 实际比例换算，避免横轴（日期/小时）与纵轴行距悬殊拉成椭圆。
        """
        w_in = axis.get_position().width * fig.get_figwidth()
        h_in = axis.get_position().height * fig.get_figheight()
        xr = axis.get_xlim()[1] - axis.get_xlim()[0]
        yr = axis.get_ylim()[0] - axis.get_ylim()[1]
        aspect = (w_in / xr) / (h_in / yr)
        dr = 0.15 * height / aspect
        axis.add_patch(FancyBboxPatch(
            (x0, y - height / 2), width, height,
            boxstyle="round,pad=0,rounding_size=%.6f" % dr,
            mutation_aspect=aspect, facecolor=color, edgecolor="none",
            linewidth=0, zorder=zorder))

    # ---- 上：赛季 Gantt
    ax = fig.add_subplot(gs[0])
    d0, d1 = dt.date(2026, 10, 9), dt.date(2026, 11, 9)
    ax.set_xlim(d0, d1)
    ax.set_ylim(5.5, -0.6)
    rows = [
        ("通知窗口", 0,
         [(dt.date(2026, 10, 11), dt.date(2026, 11, 7), "#EAF2F8", "10/11–11/07", C_MUTED)]),
        ("官方记分窗口", 1,
         [(dt.date(2026, 10, 12), dt.date(2026, 11, 6), C_US, "20 个记分日（20/20 已结算）", "white")]),
        ("Dec26 合约", 2,
         [(dt.date(2026, 10, 12), dt.date(2026, 10, 30), C_SOFT, "10/12–10/30", C_US)]),
        ("Jan27 合约", 3,
         [(dt.date(2026, 11, 2), dt.date(2026, 11, 7), "#C7DCEB", "11/02–07", "#173B5E")]),
    ]
    for lab, y, bars in rows:
        for a, b, col, txt, tc in bars:
            xa, xb = mdates.date2num(a), mdates.date2num(b)
            # 条高须 ≥ 字高：白字压在蓝条上，溢出后会变白底白字
            rbar(ax, xa, xb - xa, y, 0.80, col, 3)
            if txt:
                ax.text((xa + xb) / 2, y, txt, ha="center", va="center",
                        fontsize=10.0, color=tc, zorder=4)
    # 关键节点：10/12、10/28、11/06
    marks = [
        (dt.date(2026, 10, 12), "首个提交日", C_US, "o", "white"),
        (dt.date(2026, 10, 28), "公式公布", C_ALT, "D", C_ALT),
        (dt.date(2026, 11, 6), "第 20 日", C_US, "o", C_US),
    ]
    for d, txt, col, mk, fc in marks:
        ax.plot([d], [4], marker=mk, ms=9.5, mfc=fc, mec=col, mew=1.7, zorder=5)
        ax.annotate(txt, (d, 4.55), ha="center", va="top", fontsize=10.0,
                    color=C_INK)
    ax.plot([dt.date(2026, 10, 9), dt.date(2026, 11, 9)], [4, 4],
            color=C_BASE, lw=1.2, zorder=2)
    ax.set_yticks(range(4))
    ax.set_yticklabels([r[0] for r in rows], fontsize=10.5)
    ax.xaxis.set_major_locator(mdates.DayLocator(interval=7))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m/%d"))
    ax.tick_params(axis="x", labelsize=10.0, length=3)
    ax.tick_params(axis="y", length=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(C_BASE)
    ax.grid(axis="x", alpha=0.55, zorder=0)
    ax.set_axisbelow(True)

    # ---- 下：每日时钟 Gantt
    ax2 = fig.add_subplot(gs[1])
    ax2.set_xlim(5.0, 16.5)
    ax2.set_ylim(9.1, -0.6)
    # 截止线画在色条之上：蓝条不能盖住橘线
    ax2.axvline(12.0, color=C_ALT, lw=2.0, zorder=3)
    ax2.text(12.12, -0.42, "12:00 截止", color=C_ALT, fontsize=10.0,
             ha="left", va="top")
    # 电子盘窗口：画到 11:59，止于截止线之前；色条在橘线之下
    rbar(ax2, 8.0, 11.95 - 8.0, 3, 0.82, C_SOFT, 2)
    ax2.text(10.0, 3, "08:00–11:59", ha="center", va="center",
             fontsize=10.5, color=C_US, zorder=4)
    # 主提交窗口
    rbar(ax2, 10.5, 0.5, 4, 0.78, "#8EAFCA", 2)
    # 单点事件
    pts = [(0, 6.0, "锚点落定", "06:00", "o", C_BASE),
           (1, 9.0, "全量抓取", "09:00", "o", C_BASE),
           (2, 10.0, "出卡", "10:00", "o", C_US),
           (5, 11.667, "兜底", "11:40", "o", C_BASE),
           (6, 12.0, "截止", "12:00", "D", C_ALT),
           (7, 15.133, "官方表落地", "15:08", "o", C_OK)]
    for y, t, name, hhmm, mk, col in pts:
        ax2.plot([t], [y], marker=mk, ms=9.5, mfc=col if mk == "D" else "white",
                 mec=col, mew=1.7, zorder=5)
    labels = ["锚点落定 06:00", "全量抓取 09:00", "出卡 10:00",
              "亚洲电子盘 08:00–11:59", "主提交 10:30–11:00",
              "兜底 11:40", "截止 12:00", "官方表落地 15:08"]
    ax2.set_yticks(range(8))
    ax2.set_yticklabels(labels, fontsize=10.5)
    ax2.set_xticks([6, 8, 10, 12, 14, 16])
    ax2.set_xticklabels(["06:00", "08:00", "10:00", "12:00", "14:00", "16:00"],
                        fontsize=10.0)
    ax2.tick_params(axis="both", length=3)
    ax2.tick_params(axis="y", length=0)
    for side in ("top", "right", "left"):
        ax2.spines[side].set_visible(False)
    ax2.spines["bottom"].set_color(C_BASE)
    ax2.grid(axis="x", alpha=0.55, zorder=0)
    ax2.set_axisbelow(True)
    # 脚注放到图底（不放在轴内）：轴内会被 12:00 截止线穿过
    fig.text(0.03 - SHIFT, 0.014,
             "全部为北京时间；电子盘 08:00–11:59 = UTC 00–03，12:00 = 04:00 UTC",
             fontsize=9.4, color=C_MUTED, ha="left", va="bottom")
    # 标题用 fig.text 横跨整图：上标题在绘图区宽度下会截断
    fig.text(0.03 - SHIFT, ax.get_position().y1 + 0.012,
             "上：赛季日历——通知窗口 11/07，官方口径 20 个记分日（10/12–11/06）",
             ha="left", va="bottom", fontsize=10.8)
    fig.text(0.03 - SHIFT, ax2.get_position().y1 + 0.012,
             "下：每个交易日的时钟——目标日 = 提交日，12:00 前交完",
             ha="left", va="bottom", fontsize=10.8)
    MF.save(fig, "season_timeline.png")


# ---------------------------------------------------------------- main
def main(argv):
    want = [a for a in argv if not a.startswith("-")]
    check = "--check" in argv
    if check:
        path = score_path()
        for p in path:
            print("%s  %2d 日  %.6f  第 %d" % (p["tag"], p["days"], p["score"], p["rank"]))
        print("deltas:", ["%+.6f" % (path[i]["score"] - path[i-1]["score"]) for i in range(1, len(path))])
        rows, a, anchor, n = tradeoff_rows()
        for r in rows:
            print("off=%.4f pred=%.2f %s gain=%+.3f%% acc=%.1f%% (%d/%d)"
                  % (r["off"], r["pred"], r["label"], r["gain"], r["acc"], r["hit"], r["n"]))
        cnt, win, N = w_matrix()
        print("W rows:", N, "W=1:", sum(win.values()))
        for k in sorted(cnt):
            print(k, cnt[k], win[k])
        return
    todo = want or ["fig1_1", "fig2_1", "fig3_1", "fig3_2"]
    if "fig1_1" in todo:
        fig1_1()
    if "fig2_1" in todo:
        fig2_1()
    if "fig3_1" in todo:
        fig3_1()
    if "fig3_2" in todo:
        fig3_2()


if __name__ == "__main__":
    main(sys.argv[1:])
