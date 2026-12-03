#!/usr/bin/env python3
"""按**官方评分函数**对 17 个记分日做反事实参数优化（只读；产物在 audit_out/）。

与仓库里那次 181440 组扫描的根本区别：那次用的是自建打分器（4 套假设权重 + BOUNDS 归一化），
本次用 10/28 公布的官方公式 Zij = 60+40*(maxY−Yij)/(maxY−minY)，名次在 405 队真实分布里重排。

流程：
  ① 读【1103】官方表 → 405 队 × 各指标值/名次、各列名次极值
  ② 读 parse_settlement.selfscore(show=False).days → 17 记分日逐日 (锚, 实交价, 真值, 实交仓)
  ③ 校验：用现状档重算 12 项，须与官方表我方行逐位吻合（不吻合就不许往下推）
  ④ 对候选档（9 个影子档 + 组合档）重算 12 项 → 竞争名次 → Z → 官方总分
  ⑤ 输出 Δ总分 与分项贡献变化

用法: python3 audit_out/optimize_scorer.py
"""
import csv
import math
import os
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import openpyxl                 # noqa: E402
import parse_settlement as ps   # noqa: E402
import shadow_track            # noqa: E402

OFFICIAL = os.environ.get("SCORER_TABLE", os.path.join(
    ROOT, "docs", "每日结算与指标排名", "【1103】每日结算结果与指标（综合排名）.xlsx"))
SHADOW = os.path.join(ROOT, "data", "shadow_variants.csv")
CUT = os.environ.get("SCORER_CUT", "2026-11-03")   # 【1103】=17 记分日；【1104】用 2026-11-04=18 记分日
TABLE = os.path.basename(OFFICIAL)
TEAM = "ID711504137"
EPS = 0.01

# 12 项计分指标：键 -> (官方表列名, 权重, 方向: 越大越好?)
# 方向由官方表 _排名 列与值的关系自动判定，这里只列名与权重
WEIGHTS = {
    "accuracy":       ("Accuracy", 0.05),
    "macro_f1":       ("Macro-F1", 0.05),
    "weighted_f1":    ("Weighted-F1", 0.05),
    "mcc":            ("MCC", 0.05),
    "mae_improve":    ("MAE较基准改进率", 0.10),
    "rmse_improve":   ("RMSE较基准改进率", 0.10),
    "cum_ret":        ("累计收益率", 0.10),
    "profit_day":     ("盈利交易日占比", 0.10),
    "losing_streak":  ("最大连续亏损天数", 0.10),
    "max_drawdown":   ("最大回撤", 0.10),
    "normal_trade":   ("正常交易占比", 0.10),
    "valid_submit":   ("有效提交占比", 0.10),
}

print("=" * 90)
print("① 读官方表 %s（截止 %s）" % (TABLE, CUT))
print("=" * 90)
wb = openpyxl.load_workbook(OFFICIAL, data_only=True)
ws = wb["综合排名"]
hdr = [c.value for c in ws[1]]
allrows = [r for r in ws.iter_rows(min_row=2, values_only=True) if r[0]]
idx = {h: i for i, h in enumerate(hdr)}
print("  405 队, %d 列, 我方行存在=%s" % (len(hdr), any(r[0] == TEAM for r in allrows)))

# 各列的 405 队取值 + 名次极值 + 方向（名次 1 的值 vs 最差名次的值）
colvals, rank_ext, better_high = {}, {}, {}
our_i = next(i for i, r in enumerate(allrows) if r[0] == TEAM)
for key, (col, w) in WEIGHTS.items():
    vi, ri = idx[col], idx[col + "_排名"]
    # 保留 405 行原序（非数值填 None）；反事实只替换我方那一行，并列队必须留着
    colvals[key] = [(r[vi] if isinstance(r[vi], (int, float)) else None) for r in allrows]
    vals = [(r[vi], r[ri]) for r in allrows if isinstance(r[vi], (int, float)) and isinstance(r[ri], (int, float))]
    rk = [r for _, r in vals]
    rank_ext[key] = (min(rk), max(rk))
    v_at_best = min(vals, key=lambda x: x[1])[0]
    v_at_worst = max(vals, key=lambda x: x[1])[0]
    better_high[key] = v_at_best > v_at_worst
    print("  %-16s 权重%3.0f%% 名次极值 %3d/%3d  %s  每名边际分 %.6f" % (
        key, w * 100, min(rk), max(rk),
        "越大越好" if better_high[key] else "越小越好",
        40.0 / (max(rk) - min(rk)) if max(rk) > min(rk) else 0))

our = next(r for r in allrows if r[0] == TEAM)
print("\n  我方官方行：总分 %.6f 综合名次 %s" % (our[idx["总分"]], our[idx["综合排名"]]))
our_val = {k: our[idx[c]] for k, (c, w) in WEIGHTS.items()}

print()
print("=" * 90)
print("② 逐日真值（parse_settlement.selfscore，与官方对账同源）")
print("=" * 90)
ss = ps.selfscore(show=False)
days = [x for x in ss["days"] if x[0] <= CUT]
print("  可结算记分日 %d 天（%s..%s）" % (len(days), days[0][0], days[-1][0]))
# x = (d, 锚, 实交价, 真值, 价误差, 守锚误差, 实交仓, 当日收益)
truth = {x[0]: {"anchor": x[1], "price": x[2], "true": x[3], "pos": x[6], "pnl": x[7]}
         for x in days}
print("  校验 selfscore: MAE %.6f  RMSE %.6f  改进率 %+.4f%%  累计收益 %+.6f%%" % (
    ss["mae"], ss["rmse"], 100 * ss["imp_mae"], 100 * ss["cum"]))
print("  官方表我方:    MAE %.6f  RMSE %.6f  改进率 %+.4f%%  累计收益 %+.6f%%" % (
    our[idx["MAE"]], our[idx["RMSE"]], 100 * our[idx["MAE较基准改进率"]],
    100 * our[idx["累计收益率"]]))

# 影子台账（逐日 9 档的卡面价/仓）
sh = {r["sub_date"]: r for r in csv.DictReader(open(SHADOW, newline="")) if r["sub_date"] <= CUT}
print("  影子台账对齐天数 %d" % len(sh))


def tclass(r):
    return 1 if r > EPS else (-1 if r < -EPS else 0)


def metrics(pred, pos, tag):
    """给定逐日 {day: (pred, pos)}，按官方定义重算 12 项聚合指标。"""
    ds = sorted(pred)          # 用传入的键（分窗/留一法要传子集）
    n = len(ds)
    yt, yp, pnl, W = [], [], [], []
    base_abs = base_sq = err_abs = err_sq = 0.0
    for d in ds:
        t = truth[d]
        a, tv = t["anchor"], t["true"]
        p, w = pred[d], pos[d]
        yt.append(tclass(tv / a - 1.0))
        yp.append(tclass(p / a - 1.0))
        pnl.append(w * (tv - a) / a)
        W.append(1 if (w != 0 and ((p - a > 0) == (w > 0))) else 0)
        err_abs += abs(p - tv); err_sq += (p - tv) ** 2
        base_abs += abs(a - tv); base_sq += (a - tv) ** 2
    mae, rmse = err_abs / n, math.sqrt(err_sq / n)
    base, rbase = base_abs / n, math.sqrt(base_sq / n)
    # 三分类混淆矩阵
    C = defaultdict(int)
    for t, p in zip(yt, yp):
        C[(t, p)] += 1
    labels = sorted(set(yt) | set(yp))
    tk = {k: sum(1 for t in yt if t == k) for k in labels}
    pk = {k: sum(1 for p in yp if p == k) for k in labels}
    c = sum(C[(k, k)] for k in labels)
    acc = c / n
    f1s = {k: (2 * C[(k, k)] / (tk[k] + pk[k]) if (tk[k] + pk[k]) else 0.0) for k in labels}
    macro = sum(f1s.values()) / len(labels)
    wf1 = sum(tk[k] / n * f1s[k] for k in labels)
    num = c * n - sum(pk[k] * tk[k] for k in labels)
    den = math.sqrt((n * n - sum(pk[k] ** 2 for k in labels)) *
                    (n * n - sum(tk[k] ** 2 for k in labels)))
    mcc = num / den if den else 0.0
    # 复利净值 / 回撤 / 连亏
    nav, peak, dd = 1.0, 1.0, 0.0
    streak = mx_streak = 0
    for r in pnl:
        nav *= 1 + r
        peak = max(peak, nav)
        dd = max(dd, (peak - nav) / peak)
        streak = streak + 1 if r < 0 else 0
        mx_streak = max(mx_streak, streak)
    cum = nav - 1
    return {
        "accuracy": acc, "macro_f1": macro, "weighted_f1": wf1, "mcc": mcc,
        "mae_improve": 1 - mae / base, "rmse_improve": 1 - rmse / rbase,
        "cum_ret": cum, "profit_day": sum(1 for r in pnl if r > 0) / n,
        "losing_streak": mx_streak, "max_drawdown": dd,
        "normal_trade": sum(W) / n, "valid_submit": 1.0,
    }


def comp_rank(key, val):
    """我方换成 val 后在 405 队里的竞争名次（并列取最小名次 = 1+严格更好队数）。"""
    vals = list(colvals[key])
    vals[our_i] = val                       # 只替换我方那一行，同值队保留
    hi = better_high[key]
    tol = 1e-6 * max(1.0, abs(val))          # 浮点噪声容差：同值队不许被判成严格更好
    strictly_better = sum(1 for i, v in enumerate(vals)
                          if i != our_i and v is not None and
                          (v > val + tol if hi else v < val - tol))
    return 1 + strictly_better


def score(m):
    """官方 Z + 加权总分；返回 (总分, {key:(名次,Z,贡献)})"""
    tot, detail = 0.0, {}
    for key, (col, w) in WEIGHTS.items():
        r = comp_rank(key, m[key])
        lo, hi = rank_ext[key]
        z = 60 + 40 * (hi - r) / (hi - lo) if hi > lo else 100.0
        contrib = w * z
        tot += contrib
        detail[key] = (r, z, contrib)
    return tot, detail


print()
print("=" * 90)
print("③ 校验：现状档重算 12 项 vs 官方表我方行（这一步不过，后面全部作废）")
print("=" * 90)
cur_pred = {d: truth[d]["price"] for d in truth}
cur_pos = {d: truth[d]["pos"] for d in truth}
m0 = metrics(cur_pred, cur_pos, "现状")
print("  %-16s %14s %14s %12s" % ("指标", "重算", "官方", "差"))
ok = True
for k, (col, w) in WEIGHTS.items():
    diff = m0[k] - our_val[k]
    flag = "OK" if abs(diff) < 2e-4 * max(1.0, abs(our_val[k])) else "✗"
    if flag == "✗":
        ok = False
    print("  %-16s %14.8f %14.8f %12.2e %s" % (k, m0[k], our_val[k], diff, flag))
s0, d0 = score(m0)
print("  重算总分 %.6f | 官方总分 %.6f | 差 %+.6f" % (s0, our[idx["总分"]], s0 - our[idx["总分"]]))
print("  逐列名次对照：")
for k, (col, w) in WEIGHTS.items():
    off = our[idx[col + "_排名"]]
    print("    %-16s 重算 %3d / 官方 %3d %s" % (k, d0[k][0], off, "" if d0[k][0] == off else "✗"))
print("  ⇒ 校验%s" % ("通过（可用作反事实基线）" if ok else "**未通过**：下面结果只能作方向性参考"))

print()
print("=" * 90)
print("④ 候选档反事实（逐日价/仓 → 12 项 → 名次 → 官方总分）")
print("=" * 90)

variants = {}
# 现状 + 8 个影子档：候选 = 实交 + (S_pred − F_pred)，仓 = 实交仓 + (S_pos − F_pos)
for tag in ("S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8"):
    dp, dz = {}, {}
    for d in truth:
        r = sh.get(d)
        if not r:
            dp[d], dz[d] = cur_pred[d], cur_pos[d]
            continue
        dp[d] = cur_pred[d] + (float(r[tag + "_pred"]) - float(r["F_pred"]))
        dz[d] = cur_pos[d] + (float(r[tag + "_pos"]) - float(r["F_pos"]))
    variants[tag] = (dp, dz)
# 自定义组合档：贴锚(±0.01 保 W) × 平时仓位
for amp, name in ((0.10, "A0"), (0.05, "A5"), (0.20, "A20"), (0.01, "A1")):
    dp, dz = {}, {}
    for d in truth:
        t = truth[d]
        sgn = 1 if t["pos"] > 0 else -1
        dp[d] = t["anchor"] + 0.01 * sgn       # w_fix 的押平微移，保 W=1
        dz[d] = amp * sgn
    variants[name + " 贴锚×平时%g%%" % (amp * 100)] = (dp, dz)
# 全采信电子盘（kd→1.0）× 贴锚对照
for name, fn in (("贴锚 only(仓不变)", None),):
    pass

allres = {"现状 (F)": (m0, s0, d0)}
for name, (dp, dz) in variants.items():
    m = metrics(dp, dz, name)
    s, det = score(m)
    allres[name] = (m, s, det)

base_score = s0
print("  %-26s %10s %10s %10s  %s" % ("档位", "总分", "Δ总分", "Δ名次(近似)", "主要变化"))
print("  " + "-" * 86)
order = sorted(allres.items(), key=lambda kv: -kv[1][1])
for name, (m, s, det) in order:
    chg = []
    for k in ("mae_improve", "cum_ret", "max_drawdown", "accuracy", "profit_day", "normal_trade"):
        dv = det[k][2] - d0[k][2]
        if abs(dv) > 0.02:
            chg.append("%s%+.2f" % (k, dv))
    print("  %-26s %10.4f %+10.4f %10s  %s" % (
        name, s, s - base_score, "-", ", ".join(chg[:4])))

print()
print("  【最优候选的分项明细（对比现状）】")
best = order[0]
print("  最优 = %s，总分 %.4f（现状 %.4f，Δ %+.4f）" % (best[0], best[1][1], base_score, best[1][1] - base_score))
print("  %-16s %10s %10s %8s %8s %10s" % ("指标", "现状值", "最优值", "现名次", "新名次", "Δ贡献"))
for k, (col, w) in WEIGHTS.items():
    print("  %-16s %10.6f %10.6f %8d %8d %+10.4f" % (
        k, m0[k], best[1][0][k], d0[k][0], best[1][2][k][0],
        best[1][2][k][2] - d0[k][2]))
print("=" * 90)
