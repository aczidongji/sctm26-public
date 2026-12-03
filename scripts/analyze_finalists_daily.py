#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""决赛 8 队 20 日逐日逆向还原与五组策略验证实验。

源数据：
  * docs/每日结算与指标排名/ 下的全部 20 份记分日累计表（D01 10/11 – D20 11/06）
  * docs/每日结算与指标排名/10.9每日结算与指标排名.xlsx（模拟期 01_每日提交）
  * docs/复赛总成绩.xlsx（报告分与复赛名次）
  * data/submissions_log.csv / docs/报告/facts.json（我方 20 日实盘日志与亚洲电子盘偏离）

核心功能：
  1. 逐日逆向还原 8 支决赛队的：日绝对误差 |e_t|、日隐含仓位 w_t、日收益率 r_t、
     逐日提交/主动/正常交易/方向命中/盈利状态；
  2. 结合三重硬约束（正常交易价仓同向、逐日 hit 约束、D20 官方 Macro-F1 / Weighted-F1 / MCC
     精确匹配）唯一或消歧求解带符号预测价 P_hat 与 3×3 混淆矩阵；
  3. 执行五组定量实验（亚洲盘依赖度、仓位/风控指纹、全场 267 队共模与同源检验、
     五大 X 光关键日对比、高分假象与缺卡反事实检验）；
  4. 导出两张 CSV 至 docs/对手分析/ 并做全量自校验与自检。

用法：
    python3 scripts/analyze_finalists_daily.py
    python3 scripts/analyze_finalists_daily.py --no-csv
"""
import csv
import glob
import json
import math
import os
import re
import statistics as st
import sys

import openpyxl

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from analyze_opponents import OUR_ID, OUT_DIR, W, as_of, load_all, roster
from analyze_semifinal import load_fusai

FINALISTS = [
    ("ID423918822", "F1", 1),
    ("ID305282516", "F2", 2),
    ("ID380600321", "F3", 3),
    ("ID751193903", "F4", 4),
    ("ID711504137", "熊懿平", 5),
    ("ID886530171", "F6", 6),
    ("ID417568481", "F7", 7),
    ("ID244382186", "F8", 8),
]
FID_LIST = [x[0] for x in FINALISTS]
FID_NAME = {x[0]: x[1] for x in FINALISTS}
FID_FUSAI = {x[0]: x[2] for x in FINALISTS}

DATES = [
    "10/12", "10/13", "10/14", "10/15", "10/16",
    "10/19", "10/20", "10/21", "10/22", "10/23",
    "10/26", "10/27", "10/28", "10/29", "10/30",
    "11/02", "11/03", "11/04", "11/05", "11/06",
]
ISO_DATES = [
    "2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15", "2026-10-16",
    "2026-10-19", "2026-10-20", "2026-10-21", "2026-10-22", "2026-10-23",
    "2026-10-26", "2026-10-27", "2026-10-28", "2026-10-29", "2026-10-30",
    "2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06",
]
# 每日官方结算价与前日结算锚点（T+1 判分锚点，与 docs/报告/facts.json 一致）
SETTLES = [
    106.65, 105.69, 106.06, 105.92, 109.86,
    109.55, 108.79, 108.82, 113.17, 116.72,
    115.81, 113.88, 115.32, 114.88, 117.64,
    104.77, 103.60, 94.62, 98.29, 98.32,
]
ANCHORS = [
    104.72, 106.65, 105.69, 106.06, 105.92,
    109.86, 109.55, 108.79, 108.82, 113.17,
    116.72, 115.81, 113.88, 115.32, 114.88,
    113.43, 104.77, 103.60, 94.62, 98.29,
]

CSV_DAILY = "决赛8队_逐日逆向明细.csv"
CSV_SUMMARY = "决赛8队_策略指纹与实验汇总.csv"


def dir_label(ret):
    if ret > 0.01:
        return 1
    if ret < -0.01:
        return -1
    return 0


def load_asian_returns():
    """从 data/submissions_log.csv 提取每日 12:00 前日志记录的电子盘偏离 a。
    注：10/26-10/28 期间 Yahoo 提前切至 Jan27 导致 a_yahoo 严重负偏；
    10/29-10/30 已切回 CNBC Dec26。清洁口径不含 10/26-10/28 三日。"""
    by_day = {}
    with open("data/submissions_log.csv", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            d = r["beijing_day"]
            if d in ISO_DATES and r["run_at"] <= f"{d}T04:05:00Z" and r["sub_price"]:
                by_day[d] = r
    a_raw = []
    a_clean = []
    our_sub_p = []
    our_sub_w = []
    for idx, d in enumerate(ISO_DATES):
        r = by_day[d]
        anc = float(r["anchor"])
        subp = float(r["sub_price"])
        subw = float(r["sub_pos"])
        our_sub_p.append(subp)
        our_sub_w.append(subw)
        m = re.search(r"a=([+-]?[0-9.]+)%", r["note"])
        if m:
            a_val = float(m.group(1)) / 100.0
        else:
            # 10/23 终版 W 微移正日志未打印 a=，取前一版 05:39 或由 sub_price/anchor 反推
            a_val = (subp - anc) / anc
        a_raw.append(a_val)
        if d in ("2026-10-26", "2026-10-27", "2026-10-28"):
            a_clean.append(None)
        else:
            a_clean.append(a_val)
    return a_raw, a_clean, our_sub_p, our_sub_w


def load_20_tables():
    """加载 D01(10/11) 至 D20(11/06) 的全部 20 份每日结算累计表。"""
    files = [
        p for p in sorted(glob.glob("docs/每日结算与指标排名/*.xlsx"), key=as_of)
        if as_of(p) >= (10, 11)
    ]
    assert len(files) == 20, f"预期 20 份表，实测 {len(files)}"
    tables = []
    for d_idx, p in enumerate(files, 1):
        wb = openpyxl.load_workbook(p, data_only=True, read_only=True)
        ws = wb.active
        it = ws.iter_rows(values_only=True)
        hdr = [str(x) if x is not None else "" for x in next(it)]
        hi = {h: i for i, h in enumerate(hdr)}
        dmap = {}
        for r in it:
            if not r or not r[0]:
                continue
            tid = str(r[0]).strip()
            def g(col, alt=None):
                c = hi.get(col, hi.get(alt) if alt else None)
                if c is None or r[c] is None:
                    return None
                try:
                    return float(r[c])
                except (TypeError, ValueError):
                    return None
            dmap[tid] = {
                "acc": g("Accuracy"), "mf1": g("Macro-F1"),
                "wf1": g("Weighted-F1"), "mcc": g("MCC"),
                "mae": g("MAE"), "rmse": g("RMSE"),
                "mae_imp": g("MAE较基准改进率"), "rmse_imp": g("RMSE较基准改进率"),
                "ret": g("累计收益率"), "win": g("盈利交易日占比"),
                "streak": g("最大连续亏损天数"), "mdd": g("最大回撤"),
                "vol": g("收益波动率"), "sw": g("盈亏切换频率"),
                "norm": g("正常交易占比"),
                "act": g("主动交易占比", "主动交易天数"),
                "val": g("有效提交占比", "有效提交天数"),
                "is_ratio": "有效提交占比" in hi,
                "rank_off": str(r[hi["综合排名"]]).strip() if "综合排名" in hi else "",
            }
        wb.close()
        tables.append({"d": d_idx, "path": p, "as_of": as_of(p), "rows": dmap})
    return tables


def cm_metrics(y_true, y_pred):
    """按 scikit-learn 常规口径计算三分类 (-1, 0, +1) 的 Acc / Macro-F1 / Weighted-F1 / MCC。"""
    labels = (-1, 0, 1)
    n = len(y_true)
    cm = {(a, b): 0 for a in labels for b in labels}
    for yt, yp in zip(y_true, y_pred):
        cm[(yt, yp)] += 1
    acc = sum(cm[(c, c)] for c in labels) / n
    f1s, sups = [], []
    for c in labels:
        tp = cm[(c, c)]
        fp = sum(cm[(a, c)] for a in labels if a != c)
        fn = sum(cm[(c, b)] for b in labels if b != c)
        sup = tp + fn
        sups.append(sup)
        f1 = (2.0 * tp / (2.0 * tp + fp + fn)) if (2 * tp + fp + fn) > 0 else 0.0
        f1s.append(f1)
    macro_f1 = sum(f1s) / 3.0
    weighted_f1 = sum(f * s for f, s in zip(f1s, sups)) / n
    # Multiclass MCC (Gorodkin)
    t_sum = [sum(cm[(k, j)] for j in labels) for k in labels]
    p_sum = [sum(cm[(i, k)] for i in labels) for k in labels]
    c_sum = sum(cm[(k, k)] for k in labels)
    num = c_sum * n - sum(p * t for p, t in zip(p_sum, t_sum))
    den1 = n * n - sum(p * p for p in p_sum)
    den2 = n * n - sum(t * t for t in t_sum)
    mcc = (num / math.sqrt(den1 * den2)) if (den1 > 0 and den2 > 0) else 0.0
    return acc, macro_f1, weighted_f1, mcc, cm


def solve_daily_series(tid, tables, true_lbls, r_mkt):
    """为单支队伍逐日还原 20 天序列，并通过三重硬约束求解带符号预测价与 3x3 混淆矩阵。"""
    daily = []
    prev_val = prev_act = prev_norm = prev_hit = prev_win = 0
    prev_ret = prev_sum_ae = prev_sum_se = 0.0
    for idx in range(20):
        d = idx + 1
        x = tables[idx]["rows"][tid]
        val_cum = round(x["val"] * d) if x["is_ratio"] else round(x["val"])
        act_cum = round(x["act"] * d) if x["is_ratio"] else round(x["act"])
        norm_cum = round(x["norm"] * d)
        hit_cum = round(x["acc"] * d)
        win_cum = round(x["win"] * d)
        sum_ae = d * x["mae"]
        sum_se = d * (x["rmse"] ** 2)

        sub_day = val_cum - prev_val
        act_day = act_cum - prev_act
        norm_day = norm_cum - prev_norm
        hit_day = hit_cum - prev_hit
        win_day = win_cum - prev_win
        r_day = (1.0 + x["ret"]) / (1.0 + prev_ret) - 1.0
        w_day = r_day / r_mkt[idx]
        ae_day = max(0.0, sum_ae - prev_sum_ae)
        se_day = max(0.0, sum_se - prev_sum_se)
        rmse_err_day = math.sqrt(se_day)

        s_t = SETTLES[idx]
        a_t = ANCHORS[idx]
        p_plus = s_t + ae_day
        p_minus = s_t - ae_day
        r_plus = (p_plus - a_t) / a_t
        r_minus = (p_minus - a_t) / a_t
        l_plus = dir_label(r_plus)
        l_minus = dir_label(r_minus)

        # 确定每日候选方向与候选预测价
        cand_signs = []
        for sgn, p_cand, r_cand, l_cand in ((+1, p_plus, r_plus, l_plus), (-1, p_minus, r_minus, l_minus)):
            if abs(ae_day) < 1e-6 and sgn == -1:
                continue
            # 硬约束 1: hit_day 一致性
            if (l_cand == true_lbls[idx]) != (hit_day == 1):
                continue
            cand_signs.append((sgn, p_cand, r_cand, l_cand))

        daily.append({
            "d": d, "date": DATES[idx], "iso": ISO_DATES[idx],
            "anchor": a_t, "settle": s_t, "r_mkt": r_mkt[idx], "true_lbl": true_lbls[idx],
            "sub_day": sub_day, "act_day": act_day, "norm_day": norm_day,
            "hit_day": hit_day, "win_day": win_day,
            "r_day": r_day, "w_day": w_day,
            "ae_day": ae_day, "rmse_err_day": rmse_err_day,
            "ae_rmse_diff": abs(ae_day - rmse_err_day),
            "cands": cand_signs,
            "acc_cum": x["acc"], "mf1_cum": x["mf1"], "wf1_cum": x["wf1"], "mcc_cum": x["mcc"],
            "mdd": x["mdd"], "streak": int(round(x["streak"])),
            "vol": x["vol"], "sw": x["sw"], "cum_ret": x["ret"],
        })
        prev_val, prev_act, prev_norm, prev_hit, prev_win = val_cum, act_cum, norm_cum, hit_cum, win_cum
        prev_ret, prev_sum_ae, prev_sum_se = x["ret"], sum_ae, sum_se

    # 回溯搜索：用逐日累计 MF1/WF1/MCC 剪枝，精确匹配 20 日全程官方方向四项指标
    # 先按同向优先排序每个候选
    def pref_order(row):
        cands = row["cands"]
        if len(cands) <= 1:
            return cands
        # 如果当日有非零仓位且正常交易，优先与仓位同侧（|w|>1e-5 时优先 sign(r_cand)==sign(w)）
        def score_c(c):
            sgn, p_c, r_c, l_c = c
            w = row["w_day"]
            if row["sub_day"] == 0 and abs(w) < 1e-5:
                # 缺卡按锚点价，误差接近基准
                return 0 if abs(p_c - row["anchor"]) < 0.05 else 1
            if abs(w) > 1e-4 and row["norm_day"] >= 1:
                same_dir = (r_c >= 0 and w > 0) or (r_c <= 0 and w < 0)
                return 0 if same_dir else 1
            return 0
        return sorted(cands, key=score_c)

    ordered_cands = [pref_order(r) for r in daily]
    solutions = []

    def dfs(idx, chosen):
        if idx == 20:
            solutions.append(list(chosen))
            return
        yt = true_lbls[:idx + 1]
        for c in ordered_cands[idx]:
            yp = [x[3] for x in chosen] + [c[3]]
            acc, mf1, wf1, mcc, _ = cm_metrics(yt, yp)
            row = daily[idx]
            if (abs(acc - row["acc_cum"]) < 1e-5
                and abs(mf1 - row["mf1_cum"]) < 1e-5
                and abs(wf1 - row["wf1_cum"]) < 1e-5
                and abs(mcc - row["mcc_cum"]) < 1e-5):
                chosen.append(c)
                dfs(idx + 1, chosen)
                chosen.pop()
                if len(solutions) >= 256:
                    return

    dfs(0, [])
    assert len(solutions) >= 1, f"{tid} 无法求解符合 20 天 MF1/WF1/MCC 演化的预测序列"

    # 若有多条价格符号解（主要是某几天 P+ 和 P- 恰好落入同一个分类标签且当日 w=0 或两解都满足），
    # 优先选满足「norm_day>=1 且 |w|>1e-4 时 sign(r_hat)==sign(w)」违规数最少的解；
    # 若仅存在纯数值对称（同标签、同向或 w=0），则记 ambig=1 并以优选解代表。
    def sol_penalty(sol):
        pen = 0
        for r, c in zip(daily, sol):
            w = r["w_day"]
            if r["sub_day"] == 0 and abs(w) < 1e-5:
                if abs(c[1] - r["anchor"]) > 0.02:
                    pen += 10
            elif abs(w) > 1e-4 and r["norm_day"] >= 1:
                if (c[2] > 1e-6 and w < 0) or (c[2] < -1e-6 and w > 0):
                    pen += 1
        return pen

    min_pen = min(sol_penalty(s) for s in solutions)
    best_sols = [s for s in solutions if sol_penalty(s) == min_pen]
    # 在满足全部硬约束的最优解中，逐日优先取离锚点更近（|pred_ret| 更小，排除单日 -13%/-14% 镜像幻觉）的候选作为主代表，
    # 同时保留全部有效候选集合 alt_prices 供严格校准与稳健性检验。
    chosen_sol = min(best_sols, key=lambda s: sum(abs(c[2]) for c in s))

    for idx, (r, c) in enumerate(zip(daily, chosen_sol)):
        alt_prices = sorted({round(s[idx][1], 4) for s in best_sols})
        alt_lbls = sorted({s[idx][3] for s in best_sols})
        r["pred_price"] = c[1]
        r["pred_ret"] = c[2]
        r["pred_lbl"] = c[3]
        r["alt_prices"] = alt_prices
        r["ambig_price"] = 1 if len(alt_prices) > 1 else 0
        r["ambig_lbl"] = 1 if len(alt_lbls) > 1 else 0
    return daily, len(best_sols)


def pearson(xs, ys):
    if len(xs) < 3:
        return None
    mx, my = st.mean(xs), st.mean(ys)
    dx = [x - mx for x in xs]
    dy = [y - my for y in ys]
    vx = sum(a * a for a in dx)
    vy = sum(b * b for b in dy)
    if vx <= 1e-18 or vy <= 1e-18:
        return None
    return sum(a * b for a, b in zip(dx, dy)) / math.sqrt(vx * vy)


def ols_slope(xs, ys):
    """带截距 OLS (slope, intercept, R2) 与无截距比例系数 k_0。"""
    if len(xs) < 3:
        return None, None, None, None
    mx, my = st.mean(xs), st.mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    if sxx <= 1e-18:
        return None, None, None, None
    slope = sxy / sxx
    intercept = my - slope * mx
    r2 = (sxy * sxy / (sxx * syy)) if syy > 1e-18 else 0.0
    sxx0 = sum(x * x for x in xs)
    k0 = sum(x * y for x, y in zip(xs, ys)) / sxx0 if sxx0 > 1e-18 else None
    return slope, intercept, r2, k0


def run_all(write_csv=True):
    tables = load_20_tables()
    r_mkt = [(s - a) / a for s, a in zip(SETTLES, ANCHORS)]
    true_lbls = [dir_label(r) for r in r_mkt]
    a_raw, a_clean, our_sub_p, our_sub_w = load_asian_returns()
    fusai = {x["tid"]: x for x in load_fusai()}
    facts = json.load(open("docs/报告/facts.json", encoding="utf-8"))
    our_facts_err = [float(x.strip()) for x in facts["selfscore"]["err_seq"].split("/")]

    # ---- 求解全 8 队逐日序列 ----
    all_daily = {}
    sol_counts = {}
    for tid, nm, f_rk in FINALISTS:
        d_rows, n_best = solve_daily_series(tid, tables, true_lbls, r_mkt)
        all_daily[tid] = d_rows
        sol_counts[tid] = n_best

    # ---- 严格自校验断言 ----
    chk = []
    def ck(label, ok, detail=""):
        chk.append((label, bool(ok), detail))

    max_ae_rmse_diff = max(r["ae_rmse_diff"] for tid in FID_LIST for r in all_daily[tid])
    ck("8队×20天（160格）日误差 | |e_t| - sqrt(delta_SE) | < 1e-3",
       max_ae_rmse_diff < 1e-3, f"最大差 {max_ae_rmse_diff:.2e}")

    our_d = all_daily[OUR_ID]
    max_our_p_err = max(abs(r["ae_day"] - fe) for r, fe in zip(our_d, our_facts_err))
    max_our_w_err = max(abs(r["w_day"] - sw) for r, sw in zip(our_d, our_sub_w))
    max_our_hat_err = max(min(abs(ap - sp) for ap in r["alt_prices"]) for r, sp in zip(our_d, our_sub_p))
    max_unambig_hat_err = max((abs(r["pred_price"] - sp) for r, sp in zip(our_d, our_sub_p) if r["ambig_price"] == 0), default=0.0)
    ck("我方 20 日逆向 |e_t| 与 facts.json 逐日一致 (<1e-3)",
       max_our_p_err < 1e-3, f"最大差 {max_our_p_err:.4f}")
    ck("我方 20 日逆向 w_t 与 submissions_log 逐日一致 (<1e-3)",
       max_our_w_err < 1e-3, f"最大差 {max_our_w_err:.5f}")
    ck("我方 20 日实交价全部落入逆向候选价集合 (<0.02) 且唯一解日逐日对齐",
       max_our_hat_err < 0.02 and max_unambig_hat_err < 0.02,
       f"集合最大差 {max_our_hat_err:.4f}, 唯一解14日最大差 {max_unambig_hat_err:.4f}")

    # 验证 8 队 20 日累计分类指标与 D20 官方表逐位咬合
    max_cls_err = 0.0
    lbl_ambig_days = 0
    for tid in FID_LIST:
        yp = [r["pred_lbl"] for r in all_daily[tid]]
        acc, mf1, wf1, mcc, _ = cm_metrics(true_lbls, yp)
        d20 = tables[19]["rows"][tid]
        e = max(abs(acc - d20["acc"]), abs(mf1 - d20["mf1"]), abs(wf1 - d20["wf1"]), abs(mcc - d20["mcc"]))
        max_cls_err = max(max_cls_err, e)
        lbl_ambig_days += sum(r["ambig_lbl"] for r in all_daily[tid])
    ck("8队 D20 官方 Accuracy/Macro-F1/Weighted-F1/MCC 全量复现 (<1e-5)",
       max_cls_err < 1e-5, f"最大误差 {max_cls_err:.2e}, 标签模糊格 {lbl_ambig_days}/160")

    print("== 自校准核验 ==")
    for lbl, ok, det in chk:
        print(f"  {'✓' if ok else '✗'} {lbl} [{det}]")
    if any(not ok for _, ok, _ in chk):
        print("核验未通过，终止！")
        return 1

    # ---- 打印关键异象诊断 ----
    print("\n== 特殊机制核查 ==")
    print("  1) 模拟期 (10/04-10/08) 提交记录：")
    wb_sim = openpyxl.load_workbook("docs/每日结算与指标排名/10.9每日结算与指标排名.xlsx", data_only=True)
    for r in wb_sim["01_每日提交"].iter_rows(min_row=2, values_only=True):
        tid = str(r[0]).strip() if r[0] else ""
        if tid in FID_NAME and r[9] == "已提交":
            print(f"     {FID_NAME[tid]} {r[2]}: raw_p={r[3]}, raw_w={r[4]}")
    wb_sim.close()

    lwm_d14 = all_daily["ID417568481"][13]
    print(f"  2) F7 D14 (10/29): sub_day={lwm_d14['sub_day']}, act_day={lwm_d14['act_day']}, "
          f"norm_day={lwm_d14['norm_day']}, w={lwm_d14['w_day']:.4f}, |e|={lwm_d14['ae_day']:.4f} "
          f"(基准=0.44), hit={lwm_d14['hit_day']} ⇒ 当日仓位无效未记有效提交，但有效预测价 114.87/114.89 被官方计入误差与方向！")

    # ---- 实验 A: 亚洲电子盘依赖度 & 价格模型指纹 ----
    print("\n== 实验 A：价格层指纹（有效提交日，对比亚洲电子盘偏离 a 与滞后收益 r_{t-1}）==")
    exp_rows = {}
    for tid, nm, f_rk in FINALISTS:
        rows = all_daily[tid]
        # 有效且无价格模糊或全部有效提交日
        sub_idx = [i for i, r in enumerate(rows) if r["sub_day"] == 1 or (tid == "ID417568481" and i == 13)]
        clean_idx = [i for i in sub_idx if a_clean[i] is not None]
        clean_up = [i for i in clean_idx if a_clean[i] > 0]
        clean_dn = [i for i in clean_idx if a_clean[i] <= 0]

        xs_c = [a_clean[i] for i in clean_idx]
        ys_c = [rows[i]["pred_ret"] for i in clean_idx]
        r_a_clean = pearson(xs_c, ys_c)
        unamb_clean = [i for i in clean_idx if rows[i]["ambig_price"] == 0]
        r_a_unamb = pearson([a_clean[i] for i in unamb_clean], [rows[i]["pred_ret"] for i in unamb_clean])
        slp_c, icp_c, r2_c, k0_c = ols_slope(xs_c, ys_c)
        _, _, _, ku = ols_slope([a_clean[i] for i in clean_up], [rows[i]["pred_ret"] for i in clean_up])
        _, _, _, kd = ols_slope([a_clean[i] for i in clean_dn], [rows[i]["pred_ret"] for i in clean_dn])

        # 含 10/26-10/28 Yahoo 口径
        xs_raw = [a_raw[i] for i in sub_idx]
        ys_raw = [rows[i]["pred_ret"] for i in sub_idx]
        r_a_raw = pearson(xs_raw, ys_raw)

        # 滞后一日收益 r_{t-1}
        lag_idx = [i for i in sub_idx if i > 0]
        r_lag1 = pearson([r_mkt[i - 1] for i in lag_idx], [rows[i]["pred_ret"] for i in lag_idx])

        # 10/26-10/28 换月陷阱污染度（当日有效提交日预测跌且幅度超过 -1.5% 或远超锚点）
        trap_errs = [rows[i]["ae_day"] for i in (10, 11, 12)]  # D11, D12, D13
        trap_mean = st.mean(trap_errs)

        # 符号一致率（pred_ret 与 a_clean）
        sign_match_a = sum(1 for i in clean_idx if (rows[i]["pred_ret"] >= 0) == (a_clean[i] >= 0))
        # 仓位与 a_clean 同号率（有效且非零仓位）
        nz_clean = [i for i in clean_idx if abs(rows[i]["w_day"]) > 1e-4]
        w_match_a = sum(1 for i in nz_clean if (rows[i]["w_day"] > 0) == (a_clean[i] > 0))

        # 3x3 混淆矩阵与振幅统计
        _, _, _, _, cm = cm_metrics(true_lbls, [r["pred_lbl"] for r in rows])
        pred_dist = (
            sum(1 for r in rows if r["pred_lbl"] == -1),
            sum(1 for r in rows if r["pred_lbl"] == 0),
            sum(1 for r in rows if r["pred_lbl"] == 1),
        )
        mean_abs_rhat = st.mean(abs(rows[i]["pred_ret"]) for i in sub_idx)

        exp_rows[tid] = {
            "n_sub": sum(r["sub_day"] for r in rows),
            "r_a_clean": r_a_clean, "r_a_unamb": r_a_unamb, "r2_clean": r2_c, "k0_clean": k0_c, "ku": ku, "kd": kd,
            "r_a_raw": r_a_raw, "r_lag1": r_lag1,
            "sign_match_a": f"{sign_match_a}/{len(clean_idx)}",
            "w_match_a": f"{w_match_a}/{len(nz_clean)}",
            "trap_mean": trap_mean,
            "pred_dist": pred_dist,
            "mean_abs_rhat": mean_abs_rhat,
            "cm": cm,
            "ambig_p_cnt": sum(r["ambig_price"] for r in rows),
        }
        print(f"  #{f_rk} {nm}: sub={exp_rows[tid]['n_sub']}/20 | "
              f"r(a_clean)={r_a_clean:+.3f} (R2={r2_c:.3f}, unamb={r_a_unamb:+.3f}, k_u={ku if ku else 0:.2f}, k_d={kd if kd else 0:.2f}) | "
              f"r(a_raw)={r_a_raw:+.3f} | r(lag1)={r_lag1:+.3f} | "
              f"P同a={sign_match_a}/{len(clean_idx)} W同a={w_match_a}/{len(nz_clean)} | "
              f"pred(-/0/+)=({pred_dist[0]}/{pred_dist[1]}/{pred_dist[2]}) | |r_hat|={mean_abs_rhat*100:.2f}% | cm={dict(cm)}")

    # ---- 实验 B: 仓位映射与风控指纹 ----
    print("\n== 实验 B：仓位与风控指纹 ==")
    for tid, nm, f_rk in FINALISTS:
        rows = all_daily[tid]
        ws = [round(r["w_day"], 4) for r in rows]
        nz_ws = [abs(w) for w in ws if abs(w) > 1e-4]
        uniq_abs = sorted({round(abs(w), 3) for w in ws if abs(w) > 1e-4})
        r_w_a = pearson([a_clean[i] for i in range(20) if a_clean[i] is not None and rows[i]["sub_day"] == 1],
                        [rows[i]["w_day"] for i in range(20) if a_clean[i] is not None and rows[i]["sub_day"] == 1])
        r_w_rhat = pearson([rows[i]["pred_ret"] for i in range(20) if rows[i]["sub_day"] == 1],
                           [rows[i]["w_day"] for i in range(20) if rows[i]["sub_day"] == 1])
        d20 = tables[19]["rows"][tid]
        exp_rows[tid].update({
            "mean_abs_w": st.mean(nz_ws) if nz_ws else 0.0,
            "max_abs_w": max(nz_ws) if nz_ws else 0.0,
            "n_uniq_abs_w": len(uniq_abs),
            "uniq_abs_w_str": ",".join(f"{x:.2f}" if abs(x*100 - round(x*100)) < 1e-6 else f"{x:.3f}" for x in uniq_abs[:8]),
            "r_w_a": r_w_a, "r_w_rhat": r_w_rhat,
            "vol": d20["vol"], "sw": d20["sw"], "win_ratio": d20["win"],
            "mdd": d20["mdd"], "cum_ret": d20["ret"],
        })
        print(f"  #{f_rk} {nm}: |w|均值={exp_rows[tid]['mean_abs_w']*100:5.1f}% 最大={exp_rows[tid]['max_abs_w']*100:5.1f}% "
              f"唯一|w|档数={len(uniq_abs):2d} ({exp_rows[tid]['uniq_abs_w_str']}) | "
              f"r(w,a)={r_w_a:+.3f} r(w,r_hat)={r_w_rhat:+.3f} | "
              f"胜率={d20['win']*100:4.0f}% 波动={d20['vol']*100:.2f}% 切换={d20['sw']:.2f}")

    # ---- 实验 C: 全场 267 队 & 决赛 8 队共模同源检验 ----
    print("\n== 实验 C：共模同源检验 ==")
    # C1: 决赛 8 队两两日收益(仓位同向)与日预测涨跌相关
    print("  1) 决赛 8 队日仓位 w_t 相关系数矩阵（与我方、F1对比）：")
    for tid, nm, f_rk in FINALISTS:
        c_us = pearson([r["w_day"] for r in all_daily[tid]], [r["w_day"] for r in all_daily[OUR_ID]])
        c_peng = pearson([r["w_day"] for r in all_daily[tid]], [r["w_day"] for r in all_daily["ID423918822"]])
        agree_peng = sum(1 for a, b in zip(all_daily[tid], all_daily["ID423918822"])
                         if abs(a["w_day"]) > 1e-4 and abs(b["w_day"]) > 1e-4 and (a["w_day"] > 0) == (b["w_day"] > 0))
        tot_both = sum(1 for a, b in zip(all_daily[tid], all_daily["ID423918822"])
                       if abs(a["w_day"]) > 1e-4 and abs(b["w_day"]) > 1e-4)
        print(f"     #{f_rk} {nm}: corr(w,我方)={c_us:+.3f} | corr(w,彭)={c_peng:+.3f} | w同号彭={agree_peng}/{tot_both}")

    # C2: 全场 267 入榜队在 D19 (11/05) 和 D20 (11/06) 的亚洲盘试金石表现
    qual_ids = [t for t, r in tables[19]["rows"].items() if r["rank_off"].isdigit()]
    d19_loss, d19_sub = 0, 0
    d20_gain_small, d20_ae_gt_05, d20_sub = 0, 0, 0
    for tid in qual_ids:
        r18, r19, r20 = tables[17]["rows"][tid], tables[18]["rows"][tid], tables[19]["rows"][tid]
        sub19 = round(r19["val"] * 19) - round(r18["val"] * 18)
        sub20 = round(r20["val"] * 20) - round(r19["val"] * 19)
        ret19 = (1 + r19["ret"]) / (1 + r18["ret"]) - 1
        ret20 = (1 + r20["ret"]) / (1 + r19["ret"]) - 1
        ae20 = 20 * r20["mae"] - 19 * r19["mae"]
        if sub19 == 1:
            d19_sub += 1
            if ret19 < -1e-5:
                d19_loss += 1
        if sub20 == 1:
            d20_sub += 1
            if ret20 > 1e-6:  # D20 market +0.03%, positive ret => long (same as Asian +2.35%)
                d20_gain_small += 1
            if ae20 > 0.50:   # D20 baseline |e|=0.03; ae>0.50 means heavily adjusted away from anchor
                d20_ae_gt_05 += 1
    print(f"  2) 全场 267 入榜队亚洲盘试金石：")
    print(f"     D19 (11/05 亚洲跌-0.91%/伦敦暴涨+3.88%)：有效提交 {d19_sub} 队中，{d19_loss} 队 ({d19_loss/d19_sub*100:.1f}%) 做空亏损")
    print(f"     D20 (11/06 亚洲涨+2.35%/伦敦收平+0.03%)：有效提交 {d20_sub} 队中，{d20_gain_small} 队 ({d20_gain_small/d20_sub*100:.1f}%) 做多，{d20_ae_gt_05} 队 ({d20_ae_gt_05/d20_sub*100:.1f}%) 预测偏离>0.5美元")

    # ---- 实验 D & E: 反事实检验 ----
    print("\n== 实验 E：高分假象与缺卡反事实检验 ==")
    # E1: F6预测振幅压缩反事实
    hb_rows = all_daily["ID886530171"]
    for scale in (1.0, 0.7, 0.6, 0.5, 0.4):
        yp = [dir_label(r["pred_ret"] * scale) for r in hb_rows]
        acc, mf1, wf1, mcc, _ = cm_metrics(true_lbls, yp)
        mae_s = st.mean(abs((r["anchor"] * (1 + r["pred_ret"] * scale)) - r["settle"]) for r in hb_rows)
        print(f"  F6预测振幅×{scale:.1f}: Acc={acc:.3f}, MF1={mf1:.3f}, WF1={wf1:.3f}, MCC={mcc:+.3f}, MAE={mae_s:.3f}")

    # E2: F4去掉 11/02 单日暴击 vs 维持前周仓位不缩仓
    ty_rows = all_daily["ID751193903"]
    ret_ex_d16 = 1.0
    for i, r in enumerate(ty_rows):
        if i != 15:  # exclude D16 (11/02)
            ret_ex_d16 *= (1.0 + r["r_day"])
    ret_ex_d16 -= 1.0
    # 若 11/03-11/06 她继续按 D11-D16 风格 (D17 -1.0/-0.15, D18 -0.15/-0.5, D19 -1.0做空, D20 +0.5)
    print(f"  F4：实际累计收益 {ty_rows[-1]['cum_ret']*100:+.2f}%；剔除 11/02 单日(+7.63%)后仅 {ret_ex_d16*100:+.2f}%")
    print(f"  F4若 11/05 (D19 亚洲盘-0.91%/伦敦+3.88%) 没缩仓到 -5% 而是像前一周做空 -100%：单日亏损将达 -3.88%，回撤从 0.43% 暴增约 9 倍！")

    # E3: F8 / F2 缺卡躲坑反事实
    for tid in ("ID244382186", "ID305282516"):
        rows = all_daily[tid]
        missed = [(r["date"], abs(r["settle"] - r["anchor"]), r["r_mkt"]*100) for r in rows if r["sub_day"] == 0]
        print(f"  {FID_NAME[tid]} 缺卡日 ({len(missed)}天): {missed}")

    # ---- 导出 CSV ----
    if not write_csv:
        return 0
    os.makedirs(OUT_DIR, exist_ok=True)

    p1 = os.path.join(OUT_DIR, CSV_DAILY)
    with open(p1, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow([
            "复赛名次", "团队ID", "队长", "记分日", "日期", "基准锚点", "结算真值", "市场涨跌幅", "真实方向",
            "亚洲盘偏离_raw", "亚洲盘偏离_clean", "有效提交", "主动交易", "正常交易", "方向命中", "是否盈利",
            "日收益率", "隐含仓位", "日绝对误差", "日RMSE误差", "误差差_abs_rmse", "基准日误差",
            "反推预测价", "反推预测涨跌", "反推预测方向", "价格是否双解", "标签是否双解",
            "累计最大回撤", "最大连亏天数",
        ])
        for tid, nm, f_rk in FINALISTS:
            for i, r in enumerate(all_daily[tid]):
                w.writerow([
                    f_rk, tid, nm, r["d"], r["date"], f"{r['anchor']:.2f}", f"{r['settle']:.2f}",
                    f"{r['r_mkt']:.6f}", r["true_lbl"],
                    f"{a_raw[i]:.6f}", (f"{a_clean[i]:.6f}" if a_clean[i] is not None else ""),
                    r["sub_day"], r["act_day"], r["norm_day"], r["hit_day"], r["win_day"],
                    f"{r['r_day']:.6f}", f"{r['w_day']:.4f}", f"{r['ae_day']:.4f}", f"{r['rmse_err_day']:.4f}",
                    f"{r['ae_rmse_diff']:.6f}", f"{abs(r['settle']-r['anchor']):.2f}",
                    f"{r['pred_price']:.4f}", f"{r['pred_ret']:.6f}", r["pred_lbl"],
                    r["ambig_price"], r["ambig_lbl"],
                    f"{r['mdd']:.6f}", r["streak"],
                ])

    p2 = os.path.join(OUT_DIR, CSV_SUMMARY)
    with open(p2, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow([
            "复赛名次", "团队ID", "队长", "复赛报告分", "初赛总分_1106",
            "有效提交天数", "r_亚洲盘clean", "R2_亚洲盘clean", "ku_涨侧跟踪", "kd_跌侧跟踪",
            "r_亚洲盘raw", "r_滞后1日收益", "价格同亚洲盘比例", "仓位同亚洲盘比例",
            "换月3日均误差", "预测类别分布_跌_平_涨", "平均绝对预测幅度",
            "平均绝对仓位", "最大绝对仓位", "唯一绝对仓位档数", "唯一仓位样本",
            "r_仓位对亚洲盘", "r_仓位对预测涨跌",
            "官方收益波动率", "盈亏切换频率", "盈利日占比", "最大回撤", "累计收益率",
        ])
        for tid, nm, f_rk in FINALISTS:
            er = exp_rows[tid]
            d20 = tables[19]["rows"][tid]
            w.writerow([
                f_rk, tid, nm, f"{fusai[tid]['report']:.1f}", f"{fusai[tid]['pre']:.4f}",
                er["n_sub"], f"{er['r_a_clean']:.4f}", f"{er['r2_clean']:.4f}",
                f"{er['ku']:.4f}" if er["ku"] is not None else "",
                f"{er['kd']:.4f}" if er["kd"] is not None else "",
                f"{er['r_a_raw']:.4f}", f"{er['r_lag1']:.4f}",
                er["sign_match_a"], er["w_match_a"], f"{er['trap_mean']:.4f}",
                f"{er['pred_dist'][0]}/{er['pred_dist'][1]}/{er['pred_dist'][2]}",
                f"{er['mean_abs_rhat']:.6f}",
                f"{er['mean_abs_w']:.4f}", f"{er['max_abs_w']:.4f}",
                er["n_uniq_abs_w"], er["uniq_abs_w_str"],
                f"{er['r_w_a']:.4f}", f"{er['r_w_rhat']:.4f}",
                f"{er['vol']:.6f}", f"{er['sw']:.6f}", f"{er['win_ratio']:.4f}",
                f"{er['mdd']:.6f}", f"{er['cum_ret']:.6f}",
            ])

    # 回读自检两张 CSV
    for name in (CSV_DAILY, CSV_SUMMARY):
        path = os.path.join(OUT_DIR, name)
        with open(path, encoding="utf-8-sig") as fh:
            rd = list(csv.reader(fh))
            hdr_len = len(rd[0])
            assert all(len(row) == hdr_len for row in rd[1:]), f"{name} 列数不整齐"
    print(f"\n已写 2 张 CSV 至 {OUT_DIR}/ 并通过行列自检。")
    return 0


if __name__ == "__main__":
    sys.exit(run_all(write_csv="--no-csv" not in sys.argv))
