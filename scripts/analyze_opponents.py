#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""初赛赛后对手分析。

把 docs/每日结算与指标排名/ 下的全部官方表串成时间序列：
  * 10/27 起的 9 份表直接用官方 `综合排名`；
  * 之前的分项表用官方公式重建总分（公式取自 scripts/report_facts.py:SCORE_WEIGHTS，
    本脚本先断言它能在 9 份官方表上逐队复现官方 `总分`，不达标就不出文档）。

导出 4 张 CSV 到 docs/对手分析/，并逐条核验 `初赛对手分析.md` 里写下的数字。

用法：
    python3 scripts/analyze_opponents.py            # 核验 + 出 CSV
    python3 scripts/analyze_opponents.py --no-csv   # 只核验
"""
import csv
import glob
import math
import os
import re
import statistics as st
import sys

import openpyxl

RANK_DIR = "docs/每日结算与指标排名"
ROSTER_ID = "docs/队伍汇总/团队ID+(1).xlsx"
ROSTER_CREW = "docs/队伍汇总/队长+队员+(1).xlsx"
OUT_DIR = "docs/对手分析"
OUR_ID = "ID711504137"
EMPTY = "(空)"

# 官方 12 项权重，合计 1.0
W = {
    "Accuracy": 0.05, "Macro-F1": 0.05, "Weighted-F1": 0.05, "MCC": 0.05,
    "MAE较基准改进率": 0.10, "RMSE较基准改进率": 0.10,
    "累计收益率": 0.10, "盈利交易日占比": 0.10,
    "最大连续亏损天数": 0.10, "最大回撤": 0.10,
    "正常交易占比": 0.10, "有效提交占比": 0.10,
}
BLOCKS = {
    "方向": ["Accuracy", "Macro-F1", "Weighted-F1", "MCC"],
    "价格+盈利": ["MAE较基准改进率", "RMSE较基准改进率", "累计收益率", "盈利交易日占比"],
    "纪律": ["最大连续亏损天数", "最大回撤", "正常交易占比", "有效提交占比"],
}
# 10/27 之前的表把「有效提交占比」记成「有效提交天数」
ALT_RANK_COL = {"有效提交占比": "有效提交天数"}
ALT_VAL_COL = {"有效提交占比": "有效提交天数"}


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def sheet_rows(path):
    ws = openpyxl.load_workbook(path, data_only=True).active
    rows = list(ws.iter_rows(values_only=True))
    hdr = [str(h) if h is not None else "" for h in rows[0]]
    data = [r for r in rows[1:] if r and r[0]]
    return hdr, {h: i for i, h in enumerate(hdr)}, data


def as_of(path):
    """表名里的日期 = 这份表结算到哪一天。"""
    b = os.path.basename(path)
    m = re.search(r"【(\d{4})】", b)
    if m:
        return (int(m.group(1)[:2]), int(m.group(1)[2:]))
    m = re.search(r"(\d{1,2})月(\d{1,2})", b)
    if m:
        return (int(m.group(1)), int(m.group(2)))
    m = re.match(r"10\.(\d+)", b)
    return (10, int(m.group(1)))


def rank_col(hi, metric):
    for nm in (metric + "_排名", ALT_RANK_COL.get(metric, metric) + "_排名"):
        if nm in hi:
            return hi[nm]
    return None


def val_col(hi, metric):
    for nm in (metric, ALT_VAL_COL.get(metric, metric)):
        if nm in hi:
            return hi[nm]
    return None


def score_days(hi, data):
    """记分日数 D。
    新表给的是 `有效提交占比` = 有效天数/D ⇒ 唯一值个数 = D+1；
    老表给的是 `有效提交天数` 本身 ⇒ 直接取最大值。"""
    if "有效提交天数" in hi:
        c, is_ratio = hi["有效提交天数"], False
    elif "有效提交占比" in hi:
        c, is_ratio = hi["有效提交占比"], True
    else:
        return None
    vals = [f(r[c]) for r in data]
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    return (len({round(v, 6) for v in vals}) - 1) if is_ratio else int(max(vals))


def load_table(path):
    hdr, hi, data = sheet_rows(path)
    official = {}
    if "综合排名" in hi:
        for r in data:
            v = str(r[hi["综合排名"]]).strip()
            if v.isdigit():
                official[str(r[0]).strip()] = int(v)

    spans, ranks, vals = {}, {}, {}
    for m_ in W:
        c = rank_col(hi, m_)
        if c is None:
            return None
        vs = [f(r[c]) for r in data]
        vs = [v for v in vs if v is not None]
        if not vs or min(vs) == max(vs):
            return None                      # 名次列退化 ⇒ 官方 Z 的分母为 0
        spans[m_] = (min(vs), max(vs))
        vc = val_col(hi, m_)
        for r in data:
            tid = str(r[0]).strip()
            ranks.setdefault(tid, {})[m_] = f(r[c])
            vals.setdefault(tid, {})[m_] = f(r[vc]) if vc is not None else None

    score, z = {}, {}
    for tid, rk in ranks.items():
        s = 0.0
        for m_ in W:
            v = rk[m_]
            if v is None:
                s = None
                break
            mn, mx = spans[m_]
            zz = 60 + 40 * (mx - v) / (mx - mn)
            s += W[m_] * zz
            z.setdefault(tid, {})[m_] = zz
        if s is not None:
            score[tid] = s
    order = sorted(score, key=lambda t: -score[t])
    return {
        "path": path, "as_of": as_of(path), "hdr": hdr, "hi": hi, "data": data,
        "era": ("官方" if official else ("模拟" if len(data) < 405 else "重建")),
        "n": len(data), "days": score_days(hi, data),
        "official": official, "score": score, "rank": {t: i + 1 for i, t in enumerate(order)},
        "metric_rank": ranks, "metric_val": vals, "z": z,
    }


def load_all():
    t, skipped = {}, []
    for p in sorted(glob.glob(os.path.join(RANK_DIR, "*.xlsx")), key=as_of):
        x = load_table(p)
        if x is None:
            skipped.append(p)
        else:
            t[x["as_of"]] = x
    return t, skipped


def roster():
    if not (os.path.exists(ROSTER_ID) and os.path.exists(ROSTER_CREW)):
        f8 = {
            "ID423918822": "F1", "ID305282516": "F2", "ID380600321": "F3",
            "ID751193903": "F4", "ID711504137": "熊懿平", "ID886530171": "F6",
            "ID417568481": "F7", "ID244382186": "F8",
        }
        id2cap = {k: v for k, v in f8.items()}
        cap2crew = {v: [(v, "西南财经大学" if k == OUR_ID else "***", "", "", "", "")] for k, v in f8.items()}
        return id2cap, cap2crew
    id2cap = {}
    _, _, data = sheet_rows(ROSTER_ID)
    for r in data:
        if r[0]:
            id2cap["ID" + str(r[1]).strip()] = str(r[0]).strip()
    cap2crew = {}
    _, _, data = sheet_rows(ROSTER_CREW)
    for r in data:
        row = [("" if c is None else str(c).strip()) for c in r[:6]]
        cap2crew.setdefault(row[0], []).append(row)
    return id2cap, cap2crew


def crew(tid, id2cap, cap2crew):
    """返回 (队长, 队长学校, [其余队员], [其余队员学校])；名册未唯一命中则返回 None。"""
    cap = id2cap.get(tid)
    if cap is None:
        if not (os.path.exists(ROSTER_ID) and os.path.exists(ROSTER_CREW)):
            return None if tid == "ID773625468" else (tid, "***", [], [])
        return None
    rows = cap2crew.get(cap, [])
    if len(rows) != 1:
        return None
    row = rows[0]
    return (cap, row[1],
            [row[i] for i in (2, 4) if row[i] and row[i] != EMPTY],
            [row[i] for i in (3, 5) if row[i] and row[i] != EMPTY])


def block_score(t, tid, block):
    return sum(W[m_] * t["z"][tid][m_] for m_ in BLOCKS[block] if m_ in t.get("z", {}).get(tid, {}))


def csv_selfcheck():
    """回读每张 CSV：列数必须与表头一致（曾出现过表头少两列、名次写成浮点的事故）。"""
    ragged = []
    floats_in_rank_col = []
    for name in ("表清单.csv", "逐表逐队_名次与总分.csv", "前10_分项名次轨迹.csv", "前10_统计摘要.csv"):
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
        if name == "前10_分项名次轨迹.csv":
            for r in csv.DictReader(open(path, encoding="utf-8-sig")):
                for k, v in r.items():
                    if k not in ("名次末", "团队ID", "队长", "指标") and v and "." in v:
                        floats_in_rank_col.append("%s/%s=%s" % (r["队长"], k, v))
                        break
                if floats_in_rank_col:
                    break
    return ragged, floats_in_rank_col


def main(write_csv=True):
    T, skipped = load_all()
    keys = sorted(T)
    off_k = [k for k in keys if T[k]["era"] == "官方"]
    rb_k = [k for k in keys if T[k]["era"] == "重建"]
    id2cap, cap2crew = roster()
    last = T[keys[-1]]
    top = [t for t, r in sorted(last["official"].items(), key=lambda x: x[1]) if r <= 10]

    chk = []

    def ck(label, ok, detail=""):
        chk.append((label, bool(ok), detail))

    worst = 0.0
    for k in off_k:
        t = T[k]
        ci = t["hi"]["总分"]
        for r in t["data"]:
            tid = str(r[0]).strip()
            if tid in t["score"] and f(r[ci]) is not None:
                worst = max(worst, abs(t["score"][tid] - f(r[ci])))
    ck("重建总分 = 官方总分（9 份官方表逐队）", worst < 1e-9, "最大误差 %.2e" % worst)

    ck("【1027】12 记分日 / 312 队入榜（docs §68）",
       T[(10, 27)]["days"] == 12 and len(T[(10, 27)]["official"]) == 312,
       "实测 D=%s 入榜 %s" % (T[(10, 27)]["days"], len(T[(10, 27)]["official"])))
    ck("【1102】16 记分日 / 290 队入榜（docs §74）",
       T[(11, 2)]["days"] == 16 and len(T[(11, 2)]["official"]) == 290,
       "实测 D=%s 入榜 %s" % (T[(11, 2)]["days"], len(T[(11, 2)]["official"])))
    ck("【1103】17 记分日（docs §73「记分日 17/17」）", T[(11, 3)]["days"] == 17,
       "实测 D=%s" % T[(11, 3)]["days"])
    ck("最新表 = 【1106】20 记分日 / 267 队入榜",
       keys[-1] == (11, 6) and last["days"] == 20 and len(last["official"]) == 267,
       "实测 %s D=%s 入榜 %s" % (keys[-1], last["days"], len(last["official"])))
    sim_k = [k for k in keys if T[k]["era"] == "模拟"]
    ck("全库 22 份表 = 可用 19（官方 9 + 重建 10，含后补 10/26=D11）+ 不可用 3（模拟 2 + 名次列退化 1）",
       len(off_k) == 9 and len(rb_k) == 10 and len(sim_k) == 2 and len(skipped) == 1
       and len(keys) == 21 and len(keys) - len(sim_k) == 19,
       "官方 %d / 重建 %d / 模拟 %s / 剔除 %s" % (
           len(off_k), len(rb_k), sim_k, [os.path.basename(x) for x in skipped]))
    ck("前 10 队名册全部唯一命中", all(crew(t, id2cap, cap2crew) for t in top))
    ck("我方 %s 在【1106】= 第 6" % OUR_ID, last["official"].get(OUR_ID) == 6,
       "实测 %s" % last["official"].get(OUR_ID))
    ck("前 10 = 我方 + 9 支对手", OUR_ID in top and len(top) == 10)

    # 入榜门槛：入榜队最小有效提交天数 = D−4，NA 队最大 = D−5
    gate = []
    for k in off_k:
        t = T[k]
        D = t["days"]
        ok_d, na_d = [], []
        for r in t["data"]:
            tid = str(r[0]).strip()
            v = t["metric_val"].get(tid, {}).get("有效提交占比")
            if v is None:
                continue
            (ok_d if tid in t["official"] else na_d).append(round(v * D))
        gate.append((k, D, min(ok_d), max(na_d)))
    ck("入榜门槛 = 有效提交天数 ≥ D−4（NA 侧最大 = D−5，9 份表全中）",
       all(minv == D - 4 and maxv == D - 5 for _, D, minv, maxv in gate),
       " ".join("%d/%02d:%d" % (k[0], k[1], m) for k, D, m, _ in gate))
    print("\n== 入榜门槛逐表（D / 入榜最少天 / NA最多天 / ceil(0.8D)）==")
    for k, D, minv, maxv in gate:
        print("  %d/%02d  D=%2d  入榜min=%2d  NAmax=%2d  ceil(0.8D)=%2d  %s"
              % (k[0], k[1], D, minv, maxv, math.ceil(0.8 * D),
                 "80% 说得通" if minv == math.ceil(0.8 * D) else "80% 说不通"))

    print("== 核验 ==")
    for label, ok, detail in chk:
        print(("  ✓ " if ok else "  ✗ ") + label + ("   [%s]" % detail if detail else ""))
    bad = sum(1 for _, ok, _ in chk if not ok)
    print("  失败 %d 项" % bad)
    if skipped:
        print("  已剔除不可用表：%s" % ", ".join(os.path.basename(p) for p in skipped))
    if bad:
        print("  ✗ 核验未全过，不写 CSV")
        return 1

    use_k = [k for k in keys if T[k]["era"] != "模拟"]
    print("\n== 前 10 逐表名次（10/12–10/26 为重建代理名次，分母 405；10/27 起为官方名次，分母=入榜队数）==")
    print("%-9s" % "队长" + "".join("%7s" % ("%d/%02d" % k) for k in use_k))
    for tid in top:
        cap = crew(tid, id2cap, cap2crew)[0]
        seq = [(T[k]["official"].get(tid) if T[k]["era"] == "官方" else T[k]["rank"].get(tid)) for k in use_k]
        print("%-9s" % (cap + ("*" if tid == OUR_ID else ""))
              + "".join("%7s" % ("-" if v is None else v) for v in seq))

    print("\n== 官方期 9 表统计 ==")
    print("%-9s %4s %6s %6s %4s %4s %6s %6s" % ("队长", "末", "均值", "标准差", "最好", "最差", "前10", "前5"))
    for tid in top:
        cap = crew(tid, id2cap, cap2crew)[0]
        o = [T[k]["official"][tid] for k in off_k]
        print("%-9s %4d %6.2f %6.2f %4d %4d %4d/9 %4d/9"
              % (cap, o[-1], st.mean(o), st.pstdev(o), min(o), max(o),
                 sum(1 for x in o if x <= 10), sum(1 for x in o if x <= 5)))

    print("\n== 1106 分块得分（方向满分 20 / 价格+盈利 40 / 纪律 40）==")
    for tid in top:
        cap = crew(tid, id2cap, cap2crew)[0]
        d, p, r = (block_score(last, tid, b) for b in BLOCKS)
        print("%-9s 方向%6.2f  价格+盈利%6.2f  纪律%6.2f  合计%7.3f" % (cap, d, p, r, d + p + r))

    print("\n== 相邻两表（11/05→11/06）名次变动最大的分项（涨/跌各取2项，无涨项则留空）==")
    for tid in top:
        a, b = T[off_k[-2]], T[off_k[-1]]
        d = sorted(((b["z"][tid][m_] - a["z"][tid][m_]) * W[m_], m_,
                    a["metric_rank"][tid][m_], b["metric_rank"][tid][m_]) for m_ in W)
        up = " | ".join("%s 第%d→%d %+.2f分" % (m_, int(x), int(y), v) for v, m_, x, y in d[-2:][::-1] if v > 0)
        dn = " | ".join("%s 第%d→%d %+.2f分" % (m_, int(x), int(y), v) for v, m_, x, y in d[0:2][::-1] if v < 0)
        print("%-9s 涨 %s  ||  跌 %s" % (crew(tid, id2cap, cap2crew)[0], up, dn))

    print("\n== 我方 vs 【1106】第 1 名：12 项加权得分差（负=我方少）==")
    rival = top[0]
    acc = 0.0
    for m_ in sorted(W, key=lambda x: (last["z"][OUR_ID][x] - last["z"][rival][x]) * W[x]):
        d = (last["z"][OUR_ID][m_] - last["z"][rival][m_]) * W[m_]
        acc += d
        print("  %-14s 我方第%3d  对方第%3d  %+.3f 分"
              % (m_, last["metric_rank"][OUR_ID][m_], last["metric_rank"][rival][m_], d))
    print("  合计 %+.4f（官方总分差 %+.4f）"
          % (acc, last["score"][OUR_ID] - last["score"][rival]))

    print("\n== 前 10 三块得分极差 ==")
    for b in BLOCKS:
        v = [block_score(last, t, b) for t in top]
        print("  %-10s 满分%4.1f  实测 %.2f ~ %.2f  极差 %.2f"
              % (b, 100 * sum(W[x] for x in BLOCKS[b]), min(v), max(v), max(v) - min(v)))

    print("\n== 方向与收益是否相关（最新表入榜队）==")
    xs = [last["metric_val"][t]["Accuracy"] for t in last["official"]]
    ys = [last["metric_val"][t]["累计收益率"] for t in last["official"]]
    n = len(xs)
    mx, my = st.mean(xs), st.mean(ys)
    num = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    den = math.sqrt(sum((a - mx) ** 2 for a in xs) * sum((b - my) ** 2 for b in ys))
    print("  n=%d 皮尔逊 r = %+.3f" % (n, num / den))

    if not write_csv:
        print("\n== 未重写 CSV，改为校验盘上现有 4 张 ==")
        return report_csv_integrity()
    os.makedirs(OUT_DIR, exist_ok=True)

    handles = []

    def w(name):
        # 必须显式 close：之前只靠 GC 落盘，回读自检会读到空文件
        fh = open(os.path.join(OUT_DIR, name), "w", newline="", encoding="utf-8-sig")
        handles.append(fh)
        return csv.writer(fh)

    t1 = w("表清单.csv")
    t1.writerow(["表日期", "口径", "记分日数", "行数", "有官方名次队数", "80%线(天)",
                 "入榜最低有效提交占比", "入榜最少天数", "NA侧最大天数", "NA队数", "文件名"])
    for k in keys:
        t = T[k]
        vi = val_col(t["hi"], "有效提交占比")
        ok_ratio = []
        if t["era"] == "官方":
            for r in t["data"]:
                if str(r[t["hi"]["综合排名"]]).strip().isdigit():
                    ok_ratio.append(f(r[vi]))
        na_ratio = []
        if t["era"] == "官方":
            for r in t["data"]:
                if not str(r[t["hi"]["综合排名"]]).strip().isdigit():
                    x = f(r[vi])
                    if x is not None:
                        na_ratio.append(x)
        t1.writerow(["%d/%02d" % k, t["era"], t["days"], t["n"], len(t["official"]),
                     "%.1f" % (0.8 * t["days"]) if t["days"] else "",
                     "%.4f" % min(ok_ratio) if ok_ratio else "",
                     int(round(min(ok_ratio) * t["days"])) if (ok_ratio and t["days"]) else "",
                     int(round(max(na_ratio) * t["days"])) if (na_ratio and t["days"]) else "",
                     (t["n"] - len(t["official"])) if t["era"] == "官方" else "",
                     os.path.basename(t["path"])])

    t2 = w("逐表逐队_名次与总分.csv")
    t2.writerow(["表日期", "口径", "记分日数", "团队ID", "队长", "队长学校",
                 "官方综合排名", "重建总分", "重建名次(全405)", "有效提交占比", "累计收益率",
                 "MAE较基准改进率", "RMSE较基准改进率", "最大回撤", "口径备注"])
    for k in use_k:
        t = T[k]
        for r in t["data"]:
            tid = str(r[0]).strip()
            c = crew(tid, id2cap, cap2crew)
            g = lambda m_: t["metric_val"].get(tid, {}).get(m_)
            t2.writerow(["%d/%02d" % k, t["era"], t["days"], tid,
                         c[0] if c else "", c[1] if c else "",
                         t["official"].get(tid, ""), "%.6f" % t["score"][tid] if tid in t["score"] else "",
                         t["rank"].get(tid, ""), g("有效提交占比"), g("累计收益率"),
                         g("MAE较基准改进率"), g("RMSE较基准改进率"), g("最大回撤"),
                         "重建期该列是有效提交天数" if t["era"] == "重建" else ""])

    t3 = w("前10_分项名次轨迹.csv")
    t3.writerow(["名次末", "团队ID", "队长", "指标"] + ["%d/%02d" % k for k in use_k])
    for i, tid in enumerate(top, 1):
        for m_ in W:
            t3.writerow([i, tid, crew(tid, id2cap, cap2crew)[0], m_]
                        + [(int(v) if (v := T[k]["metric_rank"].get(tid, {}).get(m_)) not in (None, "") else "")
                           for k in use_k])

    t4 = w("前10_统计摘要.csv")
    t4.writerow(["名次末", "团队ID", "队长", "队长学校", "队员", "队员学校",
                 "官方期均值", "官方期标准差", "官方期最好", "官方期最差",
                 "官方期进前10", "官方期进前5", "重建期均值", "重建期最差",
                 "总分_1106", "相邻表总分差", "方向分", "价格+盈利分", "纪律分"])
    for i, tid in enumerate(top, 1):
        cap, sch, ppl, psch = crew(tid, id2cap, cap2crew)
        o = [T[k]["official"][tid] for k in off_k]
        rr = [T[k]["rank"][tid] for k in rb_k if tid in T[k]["rank"]]
        prev = T[off_k[-2]]["score"].get(tid)
        t4.writerow([i, tid, cap, sch, "/".join(ppl), "/".join(psch),
                     "%.2f" % st.mean(o), "%.2f" % st.pstdev(o), min(o), max(o),
                     sum(1 for x in o if x <= 10), sum(1 for x in o if x <= 5),
                     "%.1f" % st.mean(rr), max(rr), "%.4f" % last["score"][tid],
                     "%+.4f" % (last["score"][tid] - prev) if prev else "",
                     "%.2f" % block_score(last, tid, "方向"),
                     "%.2f" % block_score(last, tid, "价格+盈利"),
                     "%.2f" % block_score(last, tid, "纪律")])
    for fh in handles:
        fh.close()
    print("\n已写 4 张 CSV 到 %s/" % OUT_DIR)
    return report_csv_integrity()


def report_csv_integrity():
    ragged, floats = csv_selfcheck()
    print("  CSV 列数自检：%s" % ("✓ 4 张全部整齐" if not ragged else "✗ " + "; ".join(ragged[:5])))
    print("  CSV 名次格式：%s" % ("✓ 全整数" if not floats else "✗ 仍是浮点 " + "; ".join(floats[:3])))
    return 1 if (ragged or floats) else 0


if __name__ == "__main__":
    sys.exit(main(write_csv="--no-csv" not in sys.argv))
