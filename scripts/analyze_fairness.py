#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""评分公平性分析：建模能力与报告能力是否成正比，赛制结果对评分噪声有多敏感。

回答三个问题（全部基于 docs/复赛总成绩.xlsx 的专家报告分 + 【1106】官方初赛分）：
  1. 建模好是否报告好？——测初赛分/各分块与报告分的相关。
  2. 名义 50/50 权重下，谁真正决定了排名？——方差分解 + 头部极差对比。
  3. 奖项/决赛资格对报告分的微小扰动有多敏感？——边界间距 + 蒙特卡洛。

公平性边界（写进文档，别越界）：
  * 结果数据只能证明"赛制对噪声敏感"，不能证明评委公平或不公平。
  * "能力成正比 ⇒ 评委公平"是无效推理；相关可能来自共同原因。
  * 要审计公平性需要 rubric 分项分 / 评委间一致性，本仓库没有。

用法：
    python3 scripts/analyze_fairness.py             # 核验 + 出 3 张 CSV + 画图
    python3 scripts/analyze_fairness.py --no-csv    # 只核验 + 校验盘上 CSV
    python3 scripts/analyze_fairness.py --no-fig    # 不画图
"""
import csv
import math
import os
import random
import statistics as st
import sys
from collections import Counter

from analyze_opponents import (BLOCKS, OUR_ID, OUT_DIR, block_score, crew, f,
                               load_table, roster)
from analyze_semifinal import T1106_PATH, load_fusai

CSV_NAMES = ("fairness_逐队成绩与残差.csv", "fairness_统计摘要.csv", "fairness_边界敏感性.csv")
FIG_STEM = "图_建模vs报告"
MC_SEED = 42
MC_DRAWS = 1000
MISSING_ROSTER = (92, "ID773625468")   # 唯一名册未命中的队（快照事实）


def pearson(xs, ys):
    mx, my = st.mean(xs), st.mean(ys)
    num = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    den = math.sqrt(sum((a - mx) ** 2 for a in xs) * sum((b - my) ** 2 for b in ys))
    return num / den if den else float("nan")


def spearman(xs, ys):
    def rank(v):
        s = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(s):
            j = i
            while j + 1 < len(s) and v[s[j + 1]] == v[s[i]]:
                j += 1
            avg = (i + j) / 2 + 1
            for k in range(i, j + 1):
                r[s[k]] = avg
            i = j + 1
        return r
    return pearson(rank(xs), rank(ys))


def rank_desc(values):
    """降序名次，同值取最好名次（与复赛文档口径一致）。"""
    order = sorted(range(len(values)), key=lambda i: -values[i])
    out = [0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            out[order[k]] = i + 1
        i = j + 1
    return out


def build_records():
    F = load_fusai()
    t = load_table(T1106_PATH)
    id2cap, cap2crew = roster()
    recs = []
    for x in F:
        tid = x["tid"]
        c = crew(tid, id2cap, cap2crew)
        blk = {b: block_score(t, tid, b) for b in BLOCKS}
        recs.append({
            "seq": x["seq"], "tid": tid,
            "cap": c[0] if c else "", "sch": c[1] if c else "",
            "size": (1 + len(c[2])) if c else None,
            "pre": x["pre"], "report": x["report"], "total": x["total"],
            "award": x["award"], "advance": x["advance"],
            "pre_rank": t["official"].get(tid),
            "方向": blk["方向"], "价格": blk["价格+盈利"], "纪律": blk["纪律"],
        })
    recs.sort(key=lambda r: r["seq"])
    rep_ranks = rank_desc([r["report"] for r in recs])
    for r, rr in zip(recs, rep_ranks):
        r["rep_rank"] = rr
    # 报告残差：用 157 支非 0 分队拟合 报告 ~ 初赛 直线，再套到全部 160 队
    nz = [r for r in recs if r["report"] > 0]
    pre = [r["pre"] for r in nz]
    rep = [r["report"] for r in nz]
    mx, my = st.mean(pre), st.mean(rep)
    b = sum((a - mx) * (c - my) for a, c in zip(pre, rep)) / sum((a - mx) ** 2 for a in pre)
    a0 = my - b * mx
    for r in recs:
        r["resid"] = r["report"] - (a0 + b * r["pre"])
    return recs, t, (a0, b)


def tiers(totals):
    """totals: list of (tid, total)。返回 (获奖 dict, 晋级 dict)。"""
    order = sorted(range(len(totals)), key=lambda i: -totals[i][1])
    award, adv = {}, {}
    for rank, i in enumerate(order, 1):
        tid = totals[i][0]
        adv[tid] = rank <= 8
        award[tid] = "一等" if rank <= 16 else "二等" if rank <= 48 else "三等" if rank <= 96 else "无"
    return award, adv


def monte_carlo(recs, sigma):
    random.seed(MC_SEED)
    base_award, base_adv = tiers([(r["tid"], r["total"]) for r in recs])
    aw_ch, ad_ch, our_aw, our_ad = [], [], [], []
    for _ in range(MC_DRAWS):
        pert = [(r["tid"], 0.5 * r["pre"] + 0.5 * (r["report"] + random.gauss(0, sigma))) for r in recs]
        aw, ad = tiers(pert)
        aw_ch.append(sum(1 for t in base_award if aw[t] != base_award[t]))
        ad_ch.append(sum(1 for t in base_adv if ad[t] != base_adv[t]))
        our_aw.append(aw[OUR_ID])
        our_ad.append(ad[OUR_ID])
    return {
        "sigma": sigma,
        "award_change_mean": st.mean(aw_ch),
        "advance_change_mean": st.mean(ad_ch),
        "our_first_prob": sum(1 for a in our_aw if a == "一等") / MC_DRAWS,
        "our_advance_prob": sum(our_ad) / MC_DRAWS,
    }


def variance_decomp(sub):
    pre = [r["pre"] for r in sub]
    rep = [r["report"] for r in sub]
    vp, vr = st.pvariance(pre), st.pvariance(rep)
    cov = sum((a - st.mean(pre)) * (b - st.mean(rep)) for a, b in zip(pre, rep)) / len(pre)
    vt = 0.25 * vp + 0.25 * vr + 0.5 * cov
    r = cov / math.sqrt(vp * vr)
    return {"n": len(sub), "var_pre": vp, "var_rep": vr, "ratio": vr / vp,
            "pre_pct": 100 * 0.25 * vp / vt, "rep_pct": 100 * 0.25 * vr / vt,
            "cov_pct": 100 * 0.5 * cov / vt, "r": r, "r2": r * r,
            "pre_range": max(pre) - min(pre), "rep_range": max(rep) - min(rep)}


def main(write_csv=True, make_fig=True):
    recs, t, (a0, b) = build_records()
    nz = [r for r in recs if r["report"] > 0]
    chk = []

    def ck(label, ok, detail=""):
        chk.append((label, bool(ok), detail))

    # —— 数据完整性断言（不过就不写 CSV）——
    ck("160 队 / 名次 1..160 连续 / ID 唯一",
       len(recs) == 160 and [r["seq"] for r in recs] == list(range(1, 161))
       and len({r["tid"] for r in recs}) == 160)
    err = max(abs(r["total"] - (0.5 * r["pre"] + 0.5 * r["report"])) for r in recs)
    ck("复赛总分 = 初赛×0.5 + 报告×0.5（逐队）", err < 1e-9, "最大误差 %.2e" % err)
    err2 = max(abs(r["pre"] - t["score"][r["tid"]]) for r in recs if r["tid"] in t["score"])
    ck("初赛分 = 【1106】官方总分（逐位）", err2 < 1e-9, "最大误差 %.2e" % err2)
    ck("报告分全是 0.5 的整数倍 / 恰好 3 个 0 分 / 范围 0~93",
       all(abs(r["report"] * 2 - round(r["report"] * 2)) < 1e-9 for r in recs)
       and sum(1 for r in recs if r["report"] == 0) == 3
       and min(r["report"] for r in recs) == 0 and max(r["report"] for r in recs) == 93)
    ac = Counter(r["award"] for r in recs)
    ck("奖项 16/32/48/64（无奖在源表里是空单元格）",
       ac["一等奖"] == 16 and ac["二等奖"] == 32 and ac["三等奖"] == 48 and ac[None] == 64,
       str(dict(ac)))
    srt = sorted(recs, key=lambda r: -r["total"])
    mono = all(srt[i]["total"] >= srt[i + 1]["total"] for i in range(len(srt) - 1))
    ck("奖项随总分严格单调 / 晋级 = 前 8 全一等",
       mono and all(r["advance"] for r in srt[:8]) and all(r["award"] == "一等奖" for r in srt[:8]))
    ck("160 队全部有 【1106】 三块得分", all(r["tid"] in t.get("z", {}) for r in recs))
    miss = [(r["seq"], r["tid"]) for r in recs if not r["sch"]]
    ck("名册命中 159/160，唯一缺失 = 第92名 ID773625468", miss == [MISSING_ROSTER], str(miss))
    our = next(r for r in recs if r["tid"] == OUR_ID)
    ck("我方 = 复赛第5 / 一等 / 晋级 / 报告87.5 / 初赛第6",
       our["seq"] == 5 and our["award"] == "一等奖" and our["advance"]
       and our["report"] == 87.5 and our["pre_rank"] == 6,
       "seq%d 报告%.1f 初赛名次%s" % (our["seq"], our["report"], our["pre_rank"]))

    print("== 核验 ==")
    for label, ok, detail in chk:
        print(("  ✓ " if ok else "  ✗ ") + label + ("   [%s]" % detail if detail else ""))
    bad = sum(1 for _, ok, _ in chk if not ok)
    print("  失败 %d 项" % bad)
    if bad:
        print("  ✗ 核验未全过，不写 CSV")
        return 1

    # —— 分析量 ——
    corr = {}
    for label, sub in [("全体160", recs), ("剔除0分157", nz)]:
        pre = [r["pre"] for r in sub]
        rep = [r["report"] for r in sub]
        corr[label] = {"总分": (pearson(pre, rep), spearman(pre, rep))}
        for blk, key in [("方向", "方向"), ("价格", "价格"), ("纪律", "纪律")]:
            bs = [r[key] for r in sub]
            corr[label][blk] = (pearson(bs, rep), spearman(bs, rep))
    vd_all = variance_decomp(recs)
    vd_nz = variance_decomp(nz)
    top16 = srt[:16]
    head = {"pre_range": max(r["pre"] for r in top16) - min(r["pre"] for r in top16),
            "rep_range": max(r["report"] for r in top16) - min(r["report"] for r in top16)}
    reps = [r["report"] for r in recs]
    cnt = Counter(reps)
    dist = {"unique": len(cnt), "min": min(reps), "max": max(reps),
            "int_teams": sum(v for k, v in cnt.items() if k == int(k)),
            "half_teams": sum(v for k, v in cnt.items() if k != int(k)),
            "mode": cnt.most_common(1)[0]}
    size_stats = {}
    for sz in (1, 2, 3):
        sub = [r for r in nz if r["size"] == sz]
        size_stats[sz] = (len(sub), st.mean(r["report"] for r in sub), st.mean(r["pre"] for r in sub)) if sub else (0, 0.0, 0.0)

    boundaries = []
    for cut, label in [(8, "决赛线(8/9)"), (16, "一等线(16/17)"), (48, "二等线(48/49)"), (96, "三等线(96/97)")]:
        gap = srt[cut - 1]["total"] - srt[cut]["total"]
        boundaries.append((label, cut, srt[cut - 1]["total"], srt[cut]["total"], gap, gap / 0.5))
    base_award, base_adv = tiers([(r["tid"], r["total"]) for r in recs])
    uniform = []
    for delta in (0.5, 1.0, 2.0):
        for sign in (+1, -1):
            pert = [(r["tid"], 0.5 * r["pre"] + 0.5 * (r["report"] + sign * delta)) for r in recs]
            aw, ad = tiers(pert)
            uniform.append((sign * delta,
                            sum(1 for x in base_award if aw[x] != base_award[x]),
                            sum(1 for x in base_adv if ad[x] != base_adv[x])))
    mc = [monte_carlo(recs, s) for s in (0.5, 1.0)]

    # —— 白话打印 ——
    print("\n== 问题1：建模好是否报告好？（相关系数，越接近0越说明两种能力独立）==")
    for label in corr:
        c = corr[label]
        print("  [%s] 初赛总分vs报告 r=%+.3f(ρ%+.3f) | 方向块 r=%+.3f | 价格块 r=%+.3f | 纪律块 r=%+.3f"
              % (label, c["总分"][0], c["总分"][1], c["方向"][0], c["价格"][0], c["纪律"][0]))
    print("  → 共享方差 r²=%.1f%%；纯方向建模与报告几乎零相关。建模好≠报告好。" % (100 * vd_nz["r2"]))

    print("\n== 问题2：名义50/50，谁真正决定排名？（方差贡献）==")
    for label, vd in [("全体160", vd_all), ("剔除0分157", vd_nz)]:
        print("  [%s] 报告方差/初赛方差=%.1f倍 → 复赛排名区分度：报告%.1f%% 初赛%.1f%% 共同%.1f%%"
              % (label, vd["ratio"], vd["rep_pct"], vd["pre_pct"], vd["cov_pct"]))
    print("  头部前16队：初赛极差%.2f×0.5=%.2f vs 报告极差%.1f×0.5=%.2f → 头部两者相当"
          % (head["pre_range"], 0.5 * head["pre_range"], head["rep_range"], 0.5 * head["rep_range"]))

    print("\n== 问题3：奖项/决赛对报告分噪声有多敏感？==")
    for label, cut, hi, lo, gap, items in boundaries:
        print("  %-14s 间距%.4f = %.2f 个0.5评分项" % (label, gap, items))
    print("  统一加减分（系统性宽严）：排名零变动 → 整体偏松/偏紧不是公平性问题")
    for d, ca, cd in uniform:
        assert ca == 0 and cd == 0
    for m in mc:
        print("  独立噪声 σ=%.1f（%d次,seed%d）：平均%.1f队换奖项 / %.2f队换决赛；我方一等%.0f%% 晋级%.1f%%"
              % (m["sigma"], MC_DRAWS, MC_SEED, m["award_change_mean"], m["advance_change_mean"],
                 100 * m["our_first_prob"], 100 * m["our_advance_prob"]))

    print("\n== 描述性排查（不构成公平性指控）==")
    for sz, (n, rm, pm) in size_stats.items():
        print("  %d人队 n=%2d 报告均值%.2f 初赛均值%.2f" % (sz, n, rm, pm))
    print("  报告分分布：唯一值%d 范围%.0f~%.0f 整数%d队/半整数%d队 众数%.1f(%d队)"
          % (dist["unique"], dist["min"], dist["max"], dist["int_teams"], dist["half_teams"], dist["mode"][0], dist["mode"][1]))
    lo_res = sorted(nz, key=lambda r: r["resid"])[:3]
    hi_res = sorted(nz, key=lambda r: -r["resid"])[:3]
    print("  报告残差最低3队：" + ", ".join("%s(初赛%.1f报告%.0f)" % (r["sch"], r["pre"], r["report"]) for r in lo_res))
    print("  报告残差最高3队：" + ", ".join("%s(初赛%.1f报告%.0f)" % (r["sch"], r["pre"], r["report"]) for r in hi_res))

    if not write_csv:
        print("\n== 未重写 CSV，改为校验盘上现有 3 张 ==")
        return report_csv_integrity()

    os.makedirs(OUT_DIR, exist_ok=True)
    handles = []

    def w(name):
        fh = open(os.path.join(OUT_DIR, name), "w", newline="", encoding="utf-8-sig")
        handles.append(fh)
        return csv.writer(fh)

    c1 = w(CSV_NAMES[0])
    c1.writerow(["复赛名次", "团队ID", "队长", "队长学校", "队规模", "初赛分数", "初赛名次(1106)",
                 "报告总分", "报告名次(160内)", "复赛总分", "获奖等级", "晋级决赛",
                 "方向分(1106)", "价格+盈利分(1106)", "纪律分(1106)", "报告残差", "是否报告0分"])
    for r in recs:
        c1.writerow([r["seq"], r["tid"], r["cap"], r["sch"], r["size"] if r["size"] else "",
                     "%.6f" % r["pre"], r["pre_rank"], "%.1f" % r["report"], r["rep_rank"],
                     "%.6f" % r["total"], r["award"], r["advance"],
                     "%.2f" % r["方向"], "%.2f" % r["价格"], "%.2f" % r["纪律"],
                     "%+.2f" % r["resid"], "是" if r["report"] == 0 else ""])

    c2 = w(CSV_NAMES[1])
    c2.writerow(["类别", "指标", "值", "口径/说明"])
    for label in corr:
        for blk in ("总分", "方向", "价格", "纪律"):
            p, s = corr[label][blk]
            c2.writerow(["相关", "%s_%s_Pearson" % (label, blk), "%+.4f" % p, "初赛分/块分 vs 报告分"])
            c2.writerow(["相关", "%s_%s_Spearman" % (label, blk), "%+.4f" % s, "秩相关"])
    c2.writerow(["相关", "共享方差r²(剔除0分)", "%.4f" % vd_nz["r2"], "建模与报告共享的方差比例"])
    for label, vd in [("全体160", vd_all), ("剔除0分157", vd_nz)]:
        c2.writerow(["方差分解", label + "_报告方差/初赛方差", "%.2f" % vd["ratio"], "倍"])
        c2.writerow(["方差分解", label + "_报告独立贡献%", "%.1f" % vd["rep_pct"], "占复赛总分方差"])
        c2.writerow(["方差分解", label + "_初赛独立贡献%", "%.1f" % vd["pre_pct"], "占复赛总分方差"])
        c2.writerow(["方差分解", label + "_协方差贡献%", "%.1f" % vd["cov_pct"], "占复赛总分方差"])
    c2.writerow(["头部极差", "前16队初赛极差×0.5", "%.3f" % (0.5 * head["pre_range"]), "头部初赛区分度"])
    c2.writerow(["头部极差", "前16队报告极差×0.5", "%.3f" % (0.5 * head["rep_range"]), "头部报告区分度"])
    c2.writerow(["报告分布", "唯一值个数", dist["unique"], "160队"])
    c2.writerow(["报告分布", "范围", "%.0f~%.0f" % (dist["min"], dist["max"]), ""])
    c2.writerow(["报告分布", "整数值队数", dist["int_teams"], ""])
    c2.writerow(["报告分布", "半整数队数", dist["half_teams"], ""])
    c2.writerow(["报告分布", "众数", "%.1f(%d队)" % (dist["mode"][0], dist["mode"][1]), ""])
    for sz, (n, rm, pm) in size_stats.items():
        c2.writerow(["队规模", "%d人队_n" % sz, n, "剔除0分"])
        c2.writerow(["队规模", "%d人队_报告均值" % sz, "%.2f" % rm, "剔除0分"])
        c2.writerow(["队规模", "%d人队_初赛均值" % sz, "%.2f" % pm, "剔除0分"])
    c2.writerow(["拟合", "报告~初赛斜率", "%.4f" % b, "157支非0分队线性拟合"])
    c2.writerow(["拟合", "报告~初赛截距", "%.4f" % a0, "残差=报告-(截距+斜率×初赛)"])

    c3 = w(CSV_NAMES[2])
    c3.writerow(["类别", "项目", "值1", "值2", "值3", "说明"])
    for label, cut, hi, lo, gap, items in boundaries:
        c3.writerow(["边界间距", label, "%.4f" % hi, "%.4f" % lo, "%.4f" % gap,
                     "间距=%.2f个0.5评分项" % items])
    for d, ca, cd in uniform:
        c3.writerow(["统一加减分", "报告%+.1f" % d, ca, cd, "", "获奖变动/决赛变动队数（恒0）"])
    for m in mc:
        c3.writerow(["蒙特卡洛", "σ=%.1f" % m["sigma"], "%.2f" % m["award_change_mean"],
                     "%.2f" % m["advance_change_mean"], "",
                     "平均换奖项/换决赛队数；%d次seed%d" % (MC_DRAWS, MC_SEED)])
        c3.writerow(["蒙特卡洛", "σ=%.1f_我方" % m["sigma"], "%.3f" % m["our_first_prob"],
                     "%.3f" % m["our_advance_prob"], "", "我方一等概率/晋级概率"])
    for fh in handles:
        fh.close()
    print("\n已写 3 张 CSV 到 %s/" % OUT_DIR)

    if make_fig:
        make_scatter(recs, nz, corr, a0, b)
    return report_csv_integrity()


def make_scatter(recs, nz, corr, a0, b):
    import academic_blue_theme as AB
    AB.install()
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(AB.FIG_W, AB.FIG_W * 0.82))
    AB.style_axes(ax, grid_axis="both")
    tier_color = {"一等奖": AB.NAVY, "二等奖": AB.BLUE, "三等奖": AB.MEDIUM}
    for r in recs:
        if r["tid"] == OUR_ID:
            continue
        col = tier_color.get(r["award"], AB.SOFT)
        ax.scatter(r["pre"], r["report"], s=26, c=col, alpha=0.75,
                   edgecolors="white", linewidths=0.4, zorder=3)
    our = next(r for r in recs if r["tid"] == OUR_ID)
    ax.scatter(our["pre"], our["report"], s=130, c=AB.NAVY, marker="*",
               edgecolors="white", linewidths=0.6, zorder=6)
    xs = [r["pre"] for r in nz]
    ax.plot([min(xs), max(xs)], [a0 + b * min(xs), a0 + b * max(xs)],
            ls="--", lw=1.4, c=AB.GRAY, zorder=2)
    labels = {
        "ID886530171": ("F6", (6, 4)), "ID919722643": ("ID919722643", (5, 5)),
        "ID305282516": ("F2", (6, 4)), "ID903859413": ("ID903859413", (6, -4)),
    }
    for r in recs:
        if r["tid"] in labels:
            nm, (dx, dy) = labels[r["tid"]]
            ax.annotate(nm, (r["pre"], r["report"]), xytext=(dx, dy),
                        textcoords="offset points", fontsize=9, color=AB.NAVY, zorder=7)
    ax.annotate("我方", (our["pre"], our["report"]), xytext=(8, -3),
                textcoords="offset points", fontsize=9.5, color=AB.NAVY, fontweight="bold", zorder=7)
    zeros = [r for r in recs if r["report"] == 0]
    ax.annotate("报告缺考(0分)×3", (st.mean(r["pre"] for r in zeros), 0), xytext=(10, 6),
                textcoords="offset points", fontsize=9, color=AB.GRAY, zorder=7)
    ax.set_xlabel("初赛总分（建模+策略+纪律，锁定【1106】）")
    ax.set_ylabel("报告总分（专家评分）")
    ax.set_title("建模成绩 vs 报告成绩：几乎不相关", loc="left", pad=10)
    r_all = corr["全体160"]["总分"][0]
    ax.text(0.02, 0.60, "r = %+.2f（共享方差仅 %.0f%%）\n纯方向建模与报告 r≈0 → 建模好≠报告好"
            % (r_all, 100 * corr["剔除0分157"]["总分"][0] ** 2),
            transform=ax.transAxes, va="top", ha="left", fontsize=9.5, color=AB.NAVY,
            bbox=dict(boxstyle="round,pad=0.4", fc=AB.LIGHT, ec=AB.PALE, lw=0.8))
    from matplotlib.lines import Line2D
    handles = [Line2D([], [], marker="o", ls="", c=AB.NAVY, label="一等/决赛圈"),
               Line2D([], [], marker="o", ls="", c=AB.BLUE, label="二等"),
               Line2D([], [], marker="o", ls="", c=AB.MEDIUM, label="三等"),
               Line2D([], [], marker="o", ls="", c=AB.SOFT, label="无奖"),
               Line2D([], [], marker="*", ls="", c=AB.NAVY, markersize=11, label="我方")]
    ax.legend(handles=handles, loc="lower right", frameon=False, fontsize=9, ncol=1)
    ax.set_xlim(80, 98.5)
    ax.set_ylim(-4, 97)
    fig.tight_layout()
    AB.save(fig, FIG_STEM, out_dir=OUT_DIR)
    plt.close(fig)
    print("已画图：%s/%s.png（+ src/%s.svg）" % (OUT_DIR, FIG_STEM, FIG_STEM))


def csv_selfcheck():
    ragged, floats = [], []
    rank_cols = {"fairness_逐队成绩与残差.csv": {"复赛名次", "初赛名次(1106)", "报告名次(160内)"}}
    for name in CSV_NAMES:
        path = os.path.join(OUT_DIR, name)
        if not os.path.exists(path):
            ragged.append("%s 不存在" % name)
            continue
        with open(path, encoding="utf-8-sig") as fh:
            rd = csv.reader(fh)
            hdr = next(rd, None)
            if hdr is None:
                ragged.append("%s 是空文件" % name)
                continue
            for ln, row in enumerate(rd, 2):
                if len(row) != len(hdr):
                    ragged.append("%s:第%d行 %d列≠表头%d列" % (name, ln, len(row), len(hdr)))
                    break
        if name in rank_cols:
            for r in csv.DictReader(open(path, encoding="utf-8-sig")):
                for k in rank_cols[name]:
                    v = r.get(k, "")
                    if v and "." in v:
                        floats.append("%s/%s=%s" % (name, k, v))
                        break
                if floats:
                    break
    return ragged, floats


def report_csv_integrity():
    ragged, floats = csv_selfcheck()
    print("  CSV 列数自检：%s" % ("✓ 3 张全部整齐" if not ragged else "✗ " + "; ".join(ragged[:5])))
    print("  CSV 名次格式：%s" % ("✓ 全整数" if not floats else "✗ 仍是浮点 " + "; ".join(floats[:3])))
    return 1 if (ragged or floats) else 0


if __name__ == "__main__":
    sys.exit(main(write_csv="--no-csv" not in sys.argv, make_fig="--no-fig" not in sys.argv))