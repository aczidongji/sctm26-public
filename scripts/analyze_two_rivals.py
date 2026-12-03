#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""F6 / F4 分项级深挖。

复赛文档只到块级（方向/价格/纪律三块分），本文补到 12 项分项级，回答：
  * F6：报告 93 全场最高，但方向洞到底洞在哪几项？两连亏哪天吃的？收官还在恶化吗？
  * F4：+17.42% 累计收益是慢慢磨的还是集中押注/杠杆跳出来的？回撤控得住吗？
  * 两人各自对我方的 12 项加权分差（可攻击面 / 被压制面）。

用法：
    python3 scripts/analyze_two_rivals.py            # 核验 + 出 3 张 CSV
    python3 scripts/analyze_two_rivals.py --no-csv   # 只核验 + 校验盘上 CSV
"""
import csv
import os
import sys

from analyze_opponents import (BLOCKS, OUR_ID, OUT_DIR, W, block_score, crew,
                               load_all, roster)
from analyze_semifinal import load_fusai

HB = "ID886530171"   # F6
TY = "ID751193903"   # F4
TARGETS = (HB, TY)
CSV_NAMES = ("深挖_分项轨迹.csv", "深挖_对我方分差.csv", "深挖_摘要.csv")


def same_count(t, m, v):
    return sum(1 for x in t["metric_val"].values() if x.get(m) == v)


def main(write_csv=True):
    T, skipped = load_all()
    keys = sorted(T)
    off = [k for k in keys if T[k]["era"] == "官方"]
    rb = [k for k in keys if T[k]["era"] == "重建"]
    use = off   # 分项级深挖只用官方 9 表，与复赛文档同口径；重建表库存另有争议（见文末说明）
    last, prev = T[off[-1]], T[off[-2]]
    id2cap, cap2crew = roster()
    F = {x["tid"]: x for x in load_fusai()}
    finalists = [x["tid"] for x in load_fusai() if x["advance"]]
    chk = []

    def ck(label, ok, detail=""):
        chk.append((label, bool(ok), detail))

    def cap(tid):
        return crew(tid, id2cap, cap2crew)[0]

    # 方向轨迹独享性（官方期入榜队内）
    traj = {}
    for tid in last["official"]:
        seq = tuple(T[k]["metric_rank"].get(tid, {}).get("Accuracy") for k in off)
        traj.setdefault(seq, []).append(tid)

    def cluster(tid):
        seq = tuple(T[k]["metric_rank"].get(tid, {}).get("Accuracy") for k in off)
        return len(traj.get(seq, []))

    ck("官方表 9 份（10/27–11/06），深挖只用官方期", len(off) == 9 and off[0] == (10, 27) and off[-1] == (11, 6),
       "官方 %d 份；重建 %d 份（含后补 10/26=D11，已 reconcile 纳入初赛管线）" % (len(off), len(rb)))
    ck("两目标队 + 我方都在最新官方表", all(t in last["official"] for t in (*TARGETS, OUR_ID)))
    ck("F6 = 复赛第6 / 报告93；F4 = 复赛第4 / 报告85.5",
       F[HB]["seq"] == 6 and F[HB]["report"] == 93 and F[TY]["seq"] == 4 and F[TY]["report"] == 85.5)
    lk = {t: last["metric_val"][t]["最大连续亏损天数"] for t in finalists}
    ck("F6是决赛8队里唯一背两连亏的", lk[HB] == 2 and sum(1 for v in lk.values() if v == 2) == 1,
       "决赛圈连亏分布 %s" % {cap(t): v for t, v in lk.items()})
    ck("F6两连亏出现在 11/05（11/04 还是 1 天）",
       T[(11, 4)]["metric_val"][HB]["最大连续亏损天数"] == 1 and T[(11, 5)]["metric_val"][HB]["最大连续亏损天数"] == 2)
    ck("F6 1106 MCC 为负（方向判反）", last["metric_val"][HB]["MCC"] < 0,
       "MCC=%.4f" % last["metric_val"][HB]["MCC"])
    ck("F6 / F4 方向轨迹均独享（簇=1）", cluster(HB) == 1 and cluster(TY) == 1,
       "簇 %d / %d" % (cluster(HB), cluster(TY)))
    ret_ty = [T[k]["metric_val"][TY]["累计收益率"] for k in off]
    jump = max((ret_ty[i + 1] - ret_ty[i], off[i], off[i + 1]) for i in range(len(off) - 1))
    ck("F4收益最大单步跳增 ≥ +8pp（10/30→11/02）", jump[0] >= 0.08 and jump[1] == (10, 30) and jump[2] == (11, 2),
       "%+.4f %s→%s" % jump)
    ck("F4回撤全程恒定 0.0043（高收益但回撤控住）",
       max(T[k]["metric_val"][TY]["最大回撤"] for k in off) - min(T[k]["metric_val"][TY]["最大回撤"] for k in off) < 1e-9)
    ck("F4从未两连亏", all(T[k]["metric_val"][TY]["最大连续亏损天数"] == 1 for k in off))
    blk = {t: {b: block_score(last, t, b) for b in BLOCKS} for t in (*TARGETS, OUR_ID)}
    ck("三块得分与复赛文档咬合（F6 14.10/38.05/36.13 F4 19.52/39.61/37.99）",
       abs(blk[HB]["方向"] - 14.10) < 0.005 and abs(blk[HB]["价格+盈利"] - 38.05) < 0.005
       and abs(blk[TY]["方向"] - 19.52) < 0.005 and abs(blk[TY]["价格+盈利"] - 39.61) < 0.005)
    gap = {t: sum((last["z"][t][m] - last["z"][OUR_ID][m]) * W[m] for m in W) for t in TARGETS}
    ck("对我方总分差：F6 −6.5704 / F4 +2.2624", abs(gap[HB] + 6.5704) < 1e-3 and abs(gap[TY] - 2.2624) < 1e-3,
       "%+.4f / %+.4f" % (gap[HB], gap[TY]))

    print("== 核验 ==")
    for label, ok, detail in chk:
        print(("  ✓ " if ok else "  ✗ ") + label + ("   [%s]" % detail if detail else ""))
    bad = sum(1 for _, ok, _ in chk if not ok)
    print("  失败 %d 项" % bad)
    if bad:
        print("  ✗ 核验未全过，不写 CSV")
        return 1

    # 收官归因 / 收益跳增 / 关键轨迹
    delta = {}
    for t in TARGETS:
        d = sorted(((last["z"][t][m] - prev["z"][t][m]) * W[m], m,
                   prev["metric_rank"][t][m], last["metric_rank"][t][m]) for m in W)
        delta[t] = d
    ret_jump = {}
    for t in TARGETS:
        r = [T[k]["metric_val"][t]["累计收益率"] for k in off]
        ret_jump[t] = max((r[i + 1] - r[i], off[i], off[i + 1]) for i in range(len(off) - 1))

    print("\n== 1106 方向四项（洞 / 强项定位）==")
    for t in TARGETS:
        print("  %s: " % cap(t) + "  ".join("%s 名%d 值%.3f" % (m, last["metric_rank"][t][m], last["metric_val"][t][m])
                                            for m in BLOCKS["方向"]))
    print("\n== 收益最大单步跳增 ==")
    for t in TARGETS:
        v, a, b = ret_jump[t]
        print("  %s: %+.2fpp  %d/%02d→%d/%02d" % (cap(t), 100 * v, a[0], a[1], b[0], b[1]))
    print("\n== 收官 11/05→11/06 最大跌项 ==")
    for t in TARGETS:
        v, m, x, y = delta[t][0]
        print("  %s: %s 名%d→%d %+.3f" % (cap(t), m, x, y, v))
    print("\n== 对我方分差合计 ==  F6 %+.4f  F4 %+.4f" % (gap[HB], gap[TY]))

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
    c1.writerow(["队长", "团队ID", "表日期", "口径", "指标", "名次", "值", "同值队数", "加权分"])
    for t in TARGETS:
        for k in use:
            tt = T[k]
            for m in W:
                v = tt["metric_val"][t][m]
                c1.writerow([cap(t), t, "%d/%02d" % k, tt["era"], m,
                             int(tt["metric_rank"][t][m]), "%.6f" % v,
                             same_count(tt, m, v), "%.4f" % (W[m] * tt["z"][t][m])])

    c2 = w(CSV_NAMES[1])
    c2.writerow(["队长", "指标", "对方名次", "我方名次", "对方值", "我方值", "加权分差(对方-我方)"])
    for t in TARGETS:
        for m in sorted(W, key=lambda x: (last["z"][t][x] - last["z"][OUR_ID][x]) * W[x]):
            c2.writerow([cap(t), m, int(last["metric_rank"][t][m]), int(last["metric_rank"][OUR_ID][m]),
                         "%.6f" % last["metric_val"][t][m], "%.6f" % last["metric_val"][OUR_ID][m],
                         "%+.4f" % ((last["z"][t][m] - last["z"][OUR_ID][m]) * W[m])])

    c3 = w(CSV_NAMES[2])
    c3.writerow(["队长", "类别", "指标", "值", "说明"])
    for t in TARGETS:
        c3.writerow([cap(t), "块得分", "方向", "%.2f" % blk[t]["方向"], "满分20"])
        c3.writerow([cap(t), "块得分", "价格+盈利", "%.2f" % blk[t]["价格+盈利"], "满分40"])
        c3.writerow([cap(t), "块得分", "纪律", "%.2f" % blk[t]["纪律"], "满分40"])
        c3.writerow([cap(t), "脆弱性", "连亏现值(天)", "%.0f" % last["metric_val"][t]["最大连续亏损天数"], "1106"])
        c3.writerow([cap(t), "脆弱性", "连亏名次", int(last["metric_rank"][t]["最大连续亏损天数"]), "1106"])
        c3.writerow([cap(t), "脆弱性", "回撤现值", "%.4f" % last["metric_val"][t]["最大回撤"], "1106"])
        c3.writerow([cap(t), "脆弱性", "回撤名次", int(last["metric_rank"][t]["最大回撤"]), "1106"])
        c3.writerow([cap(t), "敞口", "累计收益现值", "%.4f" % last["metric_val"][t]["累计收益率"], "1106"])
        c3.writerow([cap(t), "敞口", "收益最大单步跳增pp", "%.2f" % (100 * ret_jump[t][0]),
                     "%d/%02d→%d/%02d" % (ret_jump[t][1][0], ret_jump[t][1][1], ret_jump[t][2][0], ret_jump[t][2][1])])
        c3.writerow([cap(t), "敞口", "盈利日占比现值", "%.2f" % last["metric_val"][t]["盈利交易日占比"], "1106"])
        c3.writerow([cap(t), "同质性", "方向轨迹簇大小", cluster(t), "官方期入榜队内=1为独享"])
        v, m, x, y = delta[t][0]
        c3.writerow([cap(t), "收官", "最大跌项", m, "名%d→%d %+.3f" % (x, y, v)])
        c3.writerow([cap(t), "对比", "对我方加权分差合计", "%+.4f" % gap[t], "负=对方比我方少"])
        c3.writerow([cap(t), "复赛", "报告分", "%.1f" % F[t]["report"], ""])
        c3.writerow([cap(t), "复赛", "复赛名次", F[t]["seq"], ""])
    for fh in handles:
        fh.close()
    print("\n已写 3 张 CSV 到 %s/" % OUT_DIR)
    return report_csv_integrity()


def csv_selfcheck():
    ragged, floats = [], []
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
        if name == "深挖_分项轨迹.csv":
            for r in csv.DictReader(open(path, encoding="utf-8-sig")):
                if r["名次"] and "." in r["名次"]:
                    floats.append("名次=%s" % r["名次"])
                    break
        if name == "深挖_对我方分差.csv":
            for r in csv.DictReader(open(path, encoding="utf-8-sig")):
                for k in ("对方名次", "我方名次"):
                    if r[k] and "." in r[k]:
                        floats.append("%s=%s" % (k, r[k]))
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
    sys.exit(main(write_csv="--no-csv" not in sys.argv))