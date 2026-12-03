#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""决赛圈剩余 5 队分项补挖：F8 / F2 / F7 / F3 / F1。

承接 深挖_F6与F4典型对手.md，把决赛 8 队里其余 5 支对手补到分项级，回答三组问题：
  * F8 / F2：纪律块决赛圈最低两位，洞在哪格？（连亏？回撤？提交？正常交易？）
  * F7 / F3：价格块决赛圈最低两位，洞在哪格？（MAE/RMSE/收益/盈利日？）
  * F1：当前第一的势头是杠杆集中押注（像F4）还是模型逐步改进？可持续吗？

用法：
    python3 scripts/analyze_rest_finalists.py            # 核验 + 出 3 张 CSV
    python3 scripts/analyze_rest_finalists.py --no-csv   # 只核验 + 校验盘上 CSV
"""
import csv
import os
import sys

from analyze_opponents import (BLOCKS, OUR_ID, OUT_DIR, W, block_score, crew,
                               load_all, roster)
from analyze_semifinal import load_fusai

TARGETS = {
    "ID244382186": "F8",
    "ID305282516": "F2",
    "ID417568481": "F7",
    "ID380600321": "F3",
    "ID423918822": "F1",
}
DISC = BLOCKS["纪律"]
PRICE = BLOCKS["价格+盈利"]
CSV_NAMES = ("补挖_分项轨迹.csv", "补挖_对我方分差.csv", "补挖_摘要.csv")


def same_count(t, m, v):
    return sum(1 for x in t["metric_val"].values() if x.get(m) == v)


def main(write_csv=True):
    T, skipped = load_all()
    keys = sorted(T)
    off = [k for k in keys if T[k]["era"] == "官方"]
    last, prev = T[off[-1]], T[off[-2]]
    id2cap, cap2crew = roster()
    F = {x["tid"]: x for x in load_fusai()}
    chk = []

    def ck(label, ok, detail=""):
        chk.append((label, bool(ok), detail))

    traj = {}
    for tid in last["official"]:
        seq = tuple(T[k]["metric_rank"].get(tid, {}).get("Accuracy") for k in off)
        traj.setdefault(seq, []).append(tid)

    def cluster(tid):
        seq = tuple(T[k]["metric_rank"].get(tid, {}).get("Accuracy") for k in off)
        return len(traj.get(seq, []))

    ck("官方 9 表；5 目标队 + 我方都在最新官方表",
       len(off) == 9 and all(t in last["official"] for t in (*TARGETS, OUR_ID)))
    ck("F8 / F2 有效提交占比 = 0.8（=16/20，缺卡满 D−4 预算）且正常交易 = 0.8、连亏 = 1",
       all(last["metric_val"][t]["有效提交占比"] == 0.8 and last["metric_val"][t]["正常交易占比"] == 0.8
           and last["metric_val"][t]["最大连续亏损天数"] == 1 for t in ("ID244382186", "ID305282516"))
       and last["days"] == 20)
    ck("F7 MAE 与 RMSE 改进率均为负；F3 MAE 为负",
       last["metric_val"]["ID417568481"]["MAE较基准改进率"] < 0
       and last["metric_val"]["ID417568481"]["RMSE较基准改进率"] < 0
       and last["metric_val"]["ID380600321"]["MAE较基准改进率"] < 0)
    peng = "ID423918822"
    r = [T[k]["metric_val"][peng]["累计收益率"] for k in off]
    jump = max((r[i + 1] - r[i], off[i], off[i + 1]) for i in range(len(off) - 1))
    mae = [T[k]["metric_val"][peng]["MAE较基准改进率"] for k in off]
    ck("F1收益最大单步跳增 < 3pp（逐步累积，非F4式 8.3pp 集中押注）", jump[0] < 0.03,
       "%+.2fpp %s→%s" % (100 * jump[0], jump[1], jump[2]))
    ck("F1 MAE 峰值后回落（1106 < 峰值，势头在价格维衰减）", mae[-1] < max(mae),
       "峰值%.3f 现%.3f" % (max(mae), mae[-1]))
    ck("F1回撤 9 表恒定、从未两连亏",
       max(T[k]["metric_val"][peng]["最大回撤"] for k in off) - min(T[k]["metric_val"][peng]["最大回撤"] for k in off) < 1e-9
       and all(T[k]["metric_val"][peng]["最大连续亏损天数"] == 1 for k in off))
    blk = {t: {b: block_score(last, t, b) for b in BLOCKS} for t in TARGETS}
    ck("三块得分与复赛文档咬合",
       abs(blk["ID244382186"]["纪律"] - 33.30) < 0.005 and abs(blk["ID305282516"]["纪律"] - 33.73) < 0.005
       and abs(blk["ID417568481"]["价格+盈利"] - 35.08) < 0.005 and abs(blk["ID380600321"]["价格+盈利"] - 36.81) < 0.005
       and abs(blk[peng]["方向"] - 18.99) < 0.005)
    gap = {t: sum((last["z"][t][m] - last["z"][OUR_ID][m]) * W[m] for m in W) for t in TARGETS}
    ck("对我方分差：滕−2.3953 F2−4.4449 F7−4.7693 王−3.5270 彭+0.7457",
       abs(gap["ID244382186"] + 2.3953) < 1e-3 and abs(gap["ID305282516"] + 4.4449) < 1e-3
       and abs(gap["ID417568481"] + 4.7693) < 1e-3 and abs(gap["ID380600321"] + 3.5270) < 1e-3
       and abs(gap[peng] - 0.7457) < 1e-3)
    ck("5 队里只有F1交易分高于我方", sum(1 for v in gap.values() if v > 0) == 1 and gap[peng] > 0)

    print("== 核验 ==")
    for label, ok, detail in chk:
        print(("  ✓ " if ok else "  ✗ ") + label + ("   [%s]" % detail if detail else ""))
    bad = sum(1 for _, ok, _ in chk if not ok)
    print("  失败 %d 项" % bad)
    if bad:
        print("  ✗ 核验未全过，不写 CSV")
        return 1

    delta, ret_jump, mae_peak = {}, {}, {}
    for t in TARGETS:
        delta[t] = sorted(((last["z"][t][m] - prev["z"][t][m]) * W[m], m,
                           prev["metric_rank"][t][m], last["metric_rank"][t][m]) for m in W)
        rr = [T[k]["metric_val"][t]["累计收益率"] for k in off]
        ret_jump[t] = max((rr[i + 1] - rr[i], off[i], off[i + 1]) for i in range(len(off) - 1))
        mm = [T[k]["metric_val"][t]["MAE较基准改进率"] for k in off]
        mae_peak[t] = (max(mm), mm[-1])

    print("\n== 纪律洞定位（1106 加权分，满分各10）==")
    for t in ("ID244382186", "ID305282516"):
        print("  %s: " % TARGETS[t] + "  ".join("%s %.2f(名%d)" % (m, W[m] * last["z"][t][m], last["metric_rank"][t][m]) for m in DISC))
    print("\n== 价格洞定位（1106 加权分）==")
    for t in ("ID417568481", "ID380600321"):
        print("  %s: " % TARGETS[t] + "  ".join("%s %.2f(名%d)" % (m, W[m] * last["z"][t][m], last["metric_rank"][t][m]) for m in PRICE))
    print("\n== F1势头 ==  收益最大跳增 %+.2fpp；MAE 峰值%.3f→现%.3f" % (100 * ret_jump[peng][0], *mae_peak[peng]))
    print("\n== 对我方分差 ==")
    for t in TARGETS:
        print("  %s %+.4f" % (TARGETS[t], gap[t]))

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
        for k in off:
            tt = T[k]
            for m in W:
                v = tt["metric_val"][t][m]
                c1.writerow([TARGETS[t], t, "%d/%02d" % k, tt["era"], m,
                             int(tt["metric_rank"][t][m]), "%.6f" % v,
                             same_count(tt, m, v), "%.4f" % (W[m] * tt["z"][t][m])])

    c2 = w(CSV_NAMES[1])
    c2.writerow(["队长", "指标", "对方名次", "我方名次", "对方值", "我方值", "加权分差(对方-我方)"])
    for t in TARGETS:
        for m in sorted(W, key=lambda x: (last["z"][t][x] - last["z"][OUR_ID][x]) * W[x]):
            c2.writerow([TARGETS[t], m, int(last["metric_rank"][t][m]), int(last["metric_rank"][OUR_ID][m]),
                         "%.6f" % last["metric_val"][t][m], "%.6f" % last["metric_val"][OUR_ID][m],
                         "%+.4f" % ((last["z"][t][m] - last["z"][OUR_ID][m]) * W[m])])

    c3 = w(CSV_NAMES[2])
    c3.writerow(["队长", "类别", "指标", "值", "说明"])
    for t in TARGETS:
        for b in BLOCKS:
            c3.writerow([TARGETS[t], "块得分", b, "%.2f" % blk[t][b], ""])
        for m in DISC + PRICE:
            c3.writerow([TARGETS[t], "子项(1106)", m, "%.2f" % (W[m] * last["z"][t][m]),
                         "名%d 值%.4f" % (last["metric_rank"][t][m], last["metric_val"][t][m])])
        c3.writerow([TARGETS[t], "敞口", "收益最大单步跳增pp", "%.2f" % (100 * ret_jump[t][0]),
                     "%d/%02d→%d/%02d" % (ret_jump[t][1][0], ret_jump[t][1][1], ret_jump[t][2][0], ret_jump[t][2][1])])
        c3.writerow([TARGETS[t], "敞口", "MAE峰值→现值", "%.3f→%.3f" % mae_peak[t], ""])
        c3.writerow([TARGETS[t], "纪律", "有效提交占比", "%.2f" % last["metric_val"][t]["有效提交占比"],
                     "缺卡%d天" % round((1 - last["metric_val"][t]["有效提交占比"]) * last["days"])])
        c3.writerow([TARGETS[t], "同质性", "方向轨迹簇大小", cluster(t), "=1独享"])
        v, m, x, y = delta[t][0]
        c3.writerow([TARGETS[t], "收官", "最大跌项", m, "名%d→%d %+.3f" % (x, y, v)])
        c3.writerow([TARGETS[t], "对比", "对我方加权分差合计", "%+.4f" % gap[t], "负=对方比我方少"])
        c3.writerow([TARGETS[t], "复赛", "报告分", "%.1f" % F[t]["report"], ""])
        c3.writerow([TARGETS[t], "复赛", "复赛名次", F[t]["seq"], ""])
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
        rankcols = {"补挖_分项轨迹.csv": ("名次",), "补挖_对我方分差.csv": ("对方名次", "我方名次")}.get(name, ())
        if rankcols:
            for r in csv.DictReader(open(path, encoding="utf-8-sig")):
                if any(r[k] and "." in r[k] for k in rankcols):
                    floats.append(name)
                    break
    return ragged, floats


def report_csv_integrity():
    ragged, floats = csv_selfcheck()
    print("  CSV 列数自检：%s" % ("✓ 3 张全部整齐" if not ragged else "✗ " + "; ".join(ragged[:5])))
    print("  CSV 名次格式：%s" % ("✓ 全整数" if not floats else "✗ 仍是浮点 " + "; ".join(floats[:3])))
    return 1 if (ragged or floats) else 0


if __name__ == "__main__":
    sys.exit(main(write_csv="--no-csv" not in sys.argv))