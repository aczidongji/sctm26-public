#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""复赛赛后对手分析。

源数据：
  * docs/复赛总成绩.xlsx —— 160 队：初赛分数 / 报告总分 / 复赛总分（初赛50%+报告50%）/ 获奖等级 / 晋级标记
  * docs/每日结算与指标排名/【1106】… —— 初赛分的唯一口径来源（本脚本先断言 160 队初赛分逐位等于该表总分）
  * docs/每日结算与指标排名/ 全部官方表 —— 关键队伍的官方期名次轨迹
  * docs/对手分析/逐表逐队_名次与总分.csv —— 既有产物，用来交叉咬合（断言之一）

名次减法纪律：晋级 160 队恰好 = 【1106】官方排名 1–160（断言之一），
所以「初赛名次」与「复赛名次」在这 160 队上同分母（都是 160 队内的 1–160），
名次变动 = 初赛名次 − 复赛名次 是合法的同口径减法；与初赛文档禁止的
「重建(405) vs 官方(入榜数)」跨分母减法不是一回事。

导出 4 张 CSV 到 docs/对手分析/。脚本开头一组断言，任何一条不过就不写 CSV。

用法：
    python3 scripts/analyze_semifinal.py            # 核验 + 出 CSV
    python3 scripts/analyze_semifinal.py --no-csv   # 只核验，并校验盘上现有 4 张 CSV
"""
import csv
import math
import os
import statistics as st
import sys

import openpyxl

from analyze_opponents import (W, BLOCKS, OUR_ID, OUT_DIR, crew, f, load_all,
                               load_table, roster, sheet_rows)

FUSAI_XLSX = "docs/复赛总成绩.xlsx"
T1106_PATH = "docs/每日结算与指标排名/【1106】每日结算结果与指标（综合排名）.xlsx"
PREV_CSV = os.path.join(OUT_DIR, "逐表逐队_名次与总分.csv")
CSV_NAMES = ("复赛_逐队成绩.csv", "复赛_决赛8队画像.csv",
             "复赛_关键12队轨迹.csv", "复赛_奖项线.csv")
# 三支「初赛高分、报告崩盘」警示队（ID 取自初赛对手分析.md §4）
WARN_IDS = ("ID837703422", "ID800512571", "ID903859413")  # ID837703422 / ID800512571 / ID903859413


def load_fusai():
    """复赛总成绩.xlsx：第 1 行标题、第 2 行表头；第 7 列无表头 = 晋级标记。"""
    ws = openpyxl.load_workbook(FUSAI_XLSX, data_only=True).active
    rows = list(ws.iter_rows(values_only=True))
    hdr = rows[1]
    assert hdr[:6] == ("序号", "团队ID", "初赛分数", "报告总分",
                       "复赛总分（初赛50%+报告50%）", "获奖等级"), "复赛表表头变了: %s" % (hdr,)
    out = []
    for r in rows[2:]:
        if r[1] is None:
            continue
        out.append({
            "seq": int(r[0]), "tid": str(r[1]).strip(),
            "pre": float(r[2]), "report": float(r[3]), "total": float(r[4]),
            "award": r[5], "advance": (str(r[6]).strip() if r[6] else ""),
        })
    return out


def spearman_no_ties(n, diffs):
    """两侧名次都是 1..n 无并列时的 Spearman ρ = 1 − 6Σd²/(n(n²−1))。"""
    return 1 - 6 * sum(d * d for d in diffs) / (n * (n * n - 1))


def csv_selfcheck():
    ragged, floats_in_rank_col = [], []
    rank_cols = {"复赛_逐队成绩.csv": ("复赛名次", "初赛名次(1106)", "报告名次(160内)", "名次变动"),
                 "复赛_决赛8队画像.csv": ("复赛名次", "初赛名次(1106)", "报告名次(160内)", "名次变动"),
                 "复赛_关键12队轨迹.csv": None,  # 轨迹列全是名次，除 报告总分/复赛总分 外全查
                 "复赛_奖项线.csv": ("队数",)}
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
        cols = rank_cols[name]
        for r in csv.DictReader(open(path, encoding="utf-8-sig")):
            for k, v in r.items():
                is_rank = (cols is None and k not in ("队长", "团队ID", "报告总分", "复赛总分", "奖项",
                                                      "方向分(1106)", "价格+盈利分(1106)", "纪律分(1106)")) \
                    or (cols is not None and k in cols)
                if is_rank and v and "." in v:
                    floats_in_rank_col.append("%s/%s=%s" % (name, k, v))
            if floats_in_rank_col:
                break
    return ragged, floats_in_rank_col


def report_csv_integrity():
    ragged, floats = csv_selfcheck()
    print("  CSV 列数自检：%s" % ("✓ 4 张全部整齐" if not ragged else "✗ " + "; ".join(ragged[:5])))
    print("  CSV 名次格式：%s" % ("✓ 全整数" if not floats else "✗ 仍是浮点 " + "; ".join(floats[:3])))
    return 1 if (ragged or floats) else 0


def main(write_csv=True):
    F = load_fusai()
    T, _ = load_all()
    off_k = [k for k in sorted(T) if T[k]["era"] == "官方"]
    last = load_table(T1106_PATH)
    id2cap, cap2crew = roster()
    by_tid = {r["tid"]: r for r in F}
    top8 = [r["tid"] for r in F[:8]]
    key12 = top8 + [F[8]["tid"]] + list(WARN_IDS)

    chk = []

    def ck(label, ok, detail=""):
        chk.append((label, bool(ok), detail))

    # ---- 源数据完整性 ----
    ck("复赛表 160 队 / ID 唯一 / 序号 1..160",
       len(F) == 160 and len(by_tid) == 160 and [r["seq"] for r in F] == list(range(1, 161)))
    ck("报告分全为 0.5 的倍数",
       all(abs(r["report"] * 2 - round(r["report"] * 2)) < 1e-9 for r in F),
       "范围 %.1f ~ %.1f" % (min(r["report"] for r in F), max(r["report"] for r in F)))

    # ---- 口径咬合 ----
    err_pre = max(abs(r["pre"] - last["score"][r["tid"]]) for r in F)
    ck("160 队初赛分 = 【1106】官方总分（逐位）", err_pre < 1e-9, "最大误差 %.2e" % err_pre)
    err_mix = max(abs(r["total"] - (r["pre"] * 0.5 + r["report"] * 0.5)) for r in F)
    ck("复赛总分 = 初赛×0.5 + 报告×0.5（逐队）", err_mix < 1e-9, "最大误差 %.2e" % err_mix)
    pre_ranks = sorted(last["official"][r["tid"]] for r in F)
    ck("晋级 160 队 = 【1106】官方排名 1..160（60% 分母 = 267 入榜队）",
       pre_ranks == list(range(1, 161)), "入榜 %d 队" % len(last["official"]))
    ck("名次变动合法：初赛/复赛名次在 160 队上同分母", pre_ranks == list(range(1, 161)))

    # ---- 奖项结构 ----
    n_award = {lv: sum(1 for r in F if r["award"] == lv) for lv in ("一等奖", "二等奖", "三等奖", None)}
    ck("奖项 = 一等16 / 二等32 / 三等48 / 无奖64（160 队的 10/20/30/40%）",
       n_award == {"一等奖": 16, "二等奖": 32, "三等奖": 48, None: 64}, str(n_award))
    ck("晋级决赛 = 前 8 名且全为一等奖",
       all(r["advance"] == "晋级决赛" and r["award"] == "一等奖" for r in F[:8])
       and all(r["advance"] == "" for r in F[8:]))
    lv_ord = {"一等奖": 3, "二等奖": 2, "三等奖": 1, None: 0}
    ck("奖项随复赛总分严格单调（无跨档交错）",
       all(lv_ord[F[i]["award"]] >= lv_ord[F[i + 1]["award"]] for i in range(159)))

    # ---- 我方与关键队 ----
    me = by_tid[OUR_ID]
    ck("我方 = 复赛第 5 / 一等奖 / 晋级决赛 / 报告 87.5 / 初赛第 6",
       me["seq"] == 5 and me["award"] == "一等奖" and me["advance"] == "晋级决赛"
       and me["report"] == 87.5 and last["official"][OUR_ID] == 6,
       "总分 %.4f" % me["total"])
    ck("关键 12 队名册全部唯一命中", all(crew(t, id2cap, cap2crew) for t in key12))
    warn_expect = {"ID837703422": ("ID837703422", 11), "ID800512571": ("ID800512571", 17),
                   "ID903859413": ("ID903859413", 65)}
    ck("警示队 = ID837703422第11 / ID800512571第17 / ID903859413第65",
       all(crew(t, id2cap, cap2crew)[0] == nm and by_tid[t]["seq"] == rk
           for t, (nm, rk) in warn_expect.items()))

    # ---- 与既有 CSV 互相咬合 ----
    prev = {}
    with open(PREV_CSV, encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            if r["口径"] == "官方" and r["官方综合排名"]:
                prev.setdefault(r["团队ID"], {})[r["表日期"]] = int(r["官方综合排名"])
    bite = all(prev.get(t, {}).get("%d/%02d" % k) == T[k]["official"].get(t)
               for t in key12 for k in off_k)
    ck("关键 12 队官方期轨迹与既有 逐表逐队_名次与总分.csv 逐格相同", bite)

    print("== 核验 ==")
    for label, ok, detail in chk:
        print(("  ✓ " if ok else "  ✗ ") + label + ("   [%s]" % detail if detail else ""))
    bad = sum(1 for _, ok, _ in chk if not ok)
    print("  失败 %d 项" % bad)
    if bad:
        print("  ✗ 核验未全过，不写 CSV")
        return 1

    # ---- 派生量 ----
    for r in F:
        r["pre_rank"] = last["official"][r["tid"]]
        r["shift"] = r["pre_rank"] - r["seq"]          # 正 = 报告把名次抬上去了
        r["gap_prev"] = r["total"] - F[r["seq"] - 2]["total"] if r["seq"] > 1 else 0.0
    rep_sorted = sorted(F, key=lambda r: -r["report"])
    rep_rank = {}
    for i, r in enumerate(rep_sorted, 1):
        rep_rank.setdefault(r["report"], i)            # 同分取最好名次（并列口径与官方一致）
    for r in F:
        r["rep_rank"] = rep_rank[r["report"]]

    diffs = [r["shift"] for r in F]
    rho = spearman_no_ties(160, diffs)
    xs = [r["report"] for r in F]
    ys = [r["shift"] for r in F]
    mx, my = st.mean(xs), st.mean(ys)
    pear = sum((a - mx) * (b - my) for a, b in zip(xs, ys)) / math.sqrt(
        sum((a - mx) ** 2 for a in xs) * sum((b - my) ** 2 for b in ys))

    print("\n== 全局结构 ==")
    print("  初赛名次 vs 复赛名次 Spearman ρ = %.3f（160 队，无并列）" % rho)
    print("  报告分 vs 名次变动 皮尔逊 r = %+.3f" % pear)
    print("  报告分：均值 %.2f / 中位 %.1f / 范围 %.1f~%.1f / 0 分 %d 队"
          % (st.mean(xs), st.median(xs), min(xs), max(xs), sum(1 for v in xs if v == 0)))
    up = max(F, key=lambda r: r["shift"])
    dn = min(F, key=lambda r: r["shift"])
    print("  最大逆袭：%s 初赛第%d → 复赛第%d（%+d，报告 %.1f）"
          % (crew(up["tid"], id2cap, cap2crew)[0], up["pre_rank"], up["seq"], up["shift"], up["report"]))
    print("  最大暴跌：%s 初赛第%d → 复赛第%d（%+d，报告 %.1f）"
          % (crew(dn["tid"], id2cap, cap2crew)[0], dn["pre_rank"], dn["seq"], dn["shift"], dn["report"]))

    print("\n== 奖项分数线 ==")
    bounds = [("决赛线(第8/9名)", 8), ("一等线(第16/17名)", 16),
              ("二等线(第48/49名)", 48), ("三等线(第96/97名)", 96)]
    for label, i in bounds:
        print("  %-16s 第%d名 %.4f / 第%d名 %.4f  差 %.4f"
              % (label, i, F[i - 1]["total"], i + 1, F[i]["total"],
                 F[i - 1]["total"] - F[i]["total"]))

    print("\n== 决赛 8 队画像 ==")
    for r in F[:8]:
        tid = r["tid"]
        cap, sch, ppl, psch = crew(tid, id2cap, cap2crew)
        o = [T[k]["official"][tid] for k in off_k]
        blocks = [sum(W[m] * last["z"][tid][m] for m in BLOCKS[b]) for b in BLOCKS]
        print("  #%d %s%s（%s）初赛第%d 报告%.1f(第%d) 总分%.4f 变动%+d | 方向%.2f 价格%.2f 纪律%.2f | 官方期均值%.2f σ%.2f"
              % (r["seq"], cap, "*" if tid == OUR_ID else "", sch, r["pre_rank"],
                 r["report"], r["rep_rank"], r["total"], r["shift"],
                 blocks[0], blocks[1], blocks[2], st.mean(o), st.pstdev(o)))

    print("\n== 我方假设推演（仅改变报告分，初赛分不变；其余队报告分不变）==")
    for hyp in (88.0, 90.0, 93.0):
        t = me["pre"] * 0.5 + hyp * 0.5
        rk = 1 + sum(1 for r in F if r["tid"] != OUR_ID and r["total"] > t)
        print("  报告 %.1f → 总分 %.4f → 第 %d 名" % (hyp, t, rk))

    print("\n== 其他队假设推演（同口径）==")
    zhang = next(x["tid"] for x in F if x["seq"] == 54)  # ID919722643：报告拉满到全场最高
    for tid, hyp in ((F[8]["tid"], 90.0), ("ID837703422", 88.0), ("ID800512571", 83.0),
                     ("ID903859413", 89.875), (zhang, max(x["report"] for x in F))):
        r = by_tid[tid]
        t = r["pre"] * 0.5 + hyp * 0.5
        rk = 1 + sum(1 for x in F if x["tid"] != tid and x["total"] > t)
        print("  %s 报告 %.3f → 总分 %.4f → 第 %d 名"
              % (crew(tid, id2cap, cap2crew)[0], hyp, t, rk))

    print("\n== 决赛 8 队三块均值 ==")
    for b in BLOCKS:
        v = [sum(W[m] * last["z"][t][m] for m in BLOCKS[b]) for t in top8]
        print("  %-10s %.2f" % (b, st.mean(v)))

    if not write_csv:
        print("\n== 未重写 CSV，改为校验盘上现有 4 张 ==")
        return report_csv_integrity()
    os.makedirs(OUT_DIR, exist_ok=True)
    handles = []

    def w(name):
        fh = open(os.path.join(OUT_DIR, name), "w", newline="", encoding="utf-8-sig")
        handles.append(fh)
        return csv.writer(fh)

    t1 = w("复赛_逐队成绩.csv")
    t1.writerow(["复赛名次", "团队ID", "队长", "队长学校", "初赛分数", "初赛名次(1106)",
                 "报告总分", "报告名次(160内)", "复赛总分", "名次变动", "距上一名分差",
                 "获奖等级", "晋级决赛"])
    for r in F:
        c = crew(r["tid"], id2cap, cap2crew)
        t1.writerow([r["seq"], r["tid"], c[0] if c else "", c[1] if c else "",
                     "%.10f" % r["pre"], r["pre_rank"], "%.1f" % r["report"], r["rep_rank"],
                     "%.10f" % r["total"], r["shift"], "%.4f" % r["gap_prev"],
                     r["award"] or "无奖", r["advance"]])

    t2 = w("复赛_决赛8队画像.csv")
    t2.writerow(["复赛名次", "团队ID", "队长", "队长学校", "队员", "队员学校",
                 "初赛分数", "初赛名次(1106)", "报告总分", "报告名次(160内)", "复赛总分", "名次变动",
                 "方向分(1106)", "价格+盈利分(1106)", "纪律分(1106)",
                 "官方期均值", "官方期标准差", "官方期最好", "官方期最差"])
    for r in F[:8]:
        tid = r["tid"]
        cap, sch, ppl, psch = crew(tid, id2cap, cap2crew)
        o = [T[k]["official"][tid] for k in off_k]
        blocks = [sum(W[m] * last["z"][tid][m] for m in BLOCKS[b]) for b in BLOCKS]
        t2.writerow([r["seq"], tid, cap, sch, "/".join(ppl), "/".join(psch),
                     "%.10f" % r["pre"], r["pre_rank"], "%.1f" % r["report"], r["rep_rank"],
                     "%.10f" % r["total"], r["shift"],
                     "%.2f" % blocks[0], "%.2f" % blocks[1], "%.2f" % blocks[2],
                     "%.2f" % st.mean(o), "%.2f" % st.pstdev(o), min(o), max(o)])

    t3 = w("复赛_关键12队轨迹.csv")
    t3.writerow(["团队ID", "队长", "选取理由"] + ["%d/%02d" % k for k in off_k]
                + ["初赛名次(1106)", "报告总分", "复赛名次", "复赛总分", "名次变动", "获奖等级",
                   "方向分(1106)", "价格+盈利分(1106)", "纪律分(1106)"])
    reasons = {t: "决赛对手" for t in top8}
    reasons[F[8]["tid"]] = "距决赛线最近的一等奖"
    reasons.update({t: "初赛高分报告崩盘警示" for t in WARN_IDS})
    for tid in key12:
        r = by_tid[tid]
        blocks = [sum(W[m] * last["z"][tid][m] for m in BLOCKS[b]) for b in BLOCKS]
        t3.writerow([tid, crew(tid, id2cap, cap2crew)[0], reasons[tid]]
                    + [T[k]["official"][tid] for k in off_k]
                    + [r["pre_rank"], "%.1f" % r["report"], r["seq"],
                       "%.10f" % r["total"], r["shift"], r["award"] or "无奖"]
                    + ["%.2f" % b for b in blocks])

    t4 = w("复赛_奖项线.csv")
    t4.writerow(["档位", "队数", "复赛总分最低", "复赛总分最高", "报告分最低", "报告分最高",
                 "与下一档分差", "备注"])
    groups = [("一等奖(晋级决赛)", F[:8]), ("一等奖(未晋级)", F[8:16]),
              ("二等奖", F[16:48]), ("三等奖", F[48:96]), ("无奖", F[96:])]
    for i, (label, g) in enumerate(groups):
        nxt = groups[i + 1][1] if i + 1 < len(groups) else None
        gap = min(r["total"] for r in g) - max(r["total"] for r in nxt) if nxt else ""
        note = ""
        if label == "无奖":
            zero = [crew(r["tid"], id2cap, cap2crew)[0] for r in g if r["report"] == 0]
            note = "报告0分(疑似未交报告)：%s" % "、".join(zero) if zero else ""
        t4.writerow([label, len(g), "%.4f" % min(r["total"] for r in g),
                     "%.4f" % max(r["total"] for r in g),
                     "%.1f" % min(r["report"] for r in g), "%.1f" % max(r["report"] for r in g),
                     "%.4f" % gap if gap != "" else "", note])
    for fh in handles:
        fh.close()
    print("\n已写 4 张 CSV 到 %s/" % OUT_DIR)
    return report_csv_integrity()


if __name__ == "__main__":
    sys.exit(main(write_csv="--no-csv" not in sys.argv))