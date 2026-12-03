#!/usr/bin/env python3
"""2026 四川统计建模竞赛 · 期货口径 19 年长历史复测（BZ=F 2007→ / CL=F 2000→）。

docs/03 §12/§13 的待办：§3/§6/§9 的量级都建在 39 年"现货镜像"上, 而赛题目标几乎
肯定是交易所期货收盘。§13.3 只拿到 1 年期货(n=252, 很多结论 t 值不足), 现在
BZ_F_daily_max.csv 有 4,774 个交易日 —— 这一轮把关键数字全部换到真目标上重算:
  [1] 收缩系数 k 的细网格(§3 的核心) —— MAE/RMSE 双口径
  [2] 方向命中率与动量/反转(§4)
  [3] 10 月同构窗口逐窗回放(§6)
  [4] 价差变动 IC 的换月稳健性(§13.3 遗留疑点)
  [5] 波动与仓位定标(§9/§13.4)
用法: python3 scripts/measure_futures_long.py    # 输出重定向到 data/measure_futures_long.log
"""
import csv
import json
import math
import os
import statistics
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
R = {}


def log(*a):
    print(*a, flush=True)


def load_close(name):
    out = {}
    with open(os.path.join(RAW, name)) as f:
        rd = csv.DictReader(f)
        for r in rd:
            try:
                out[r["Date"]] = float(r["Close"])
            except (ValueError, KeyError):
                pass
    return out


def mae(a, b):
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def rmse(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)) / len(a))


def pearson(xs, ys):
    n = len(xs)
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    cov = sum((a - mx) * (b - my) for a, b in zip(xs, ys)) / n
    sx, sy = statistics.pstdev(xs), statistics.pstdev(ys)
    if not sx or not sy:
        return None
    rho = cov / (sx * sy)
    return rho, rho * math.sqrt((n - 2) / max(1e-12, 1 - rho * rho)), n


def main():
    bz, cl = load_close("BZ_F_daily_max.csv"), load_close("CL_F_daily_max.csv")
    d = sorted(bz)
    c = [bz[x] for x in d]
    w = [cl.get(x) for x in d]
    n = len(c)
    log("=" * 84)
    log(f"期货长历史复测  {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())}  "
        f"BZ=F {d[0]}→{d[-1]} n={n}")
    log("=" * 84)
    R["meta"] = {"first": d[0], "last": d[-1], "n": n, "last_close": c[-1]}

    # ------------------------------------------------------------ 1. k 细网格
    log("\n[1] 收缩系数 k：pred[j+1] = c[j] + k*(c[j]−c[j−1])，对 T+1 收盘")
    ks = [-0.4, -0.2, -0.1, -0.05, 0.0, 0.05, 0.1, 0.2, 0.4, 0.8, 1.0]
    # 用 T 日(J)收盘与 T-1 收盘预测 T+1 收盘: pred[j] = c[j] + k*(c[j]-c[j-1]) vs c[j+1]
    tgt = c[2:]
    rows = []
    for k in ks:
        p = [c[j] + k * (c[j] - c[j - 1]) for j in range(1, n - 1)]
        rows.append((k, mae(p, tgt), rmse(p, tgt)))
    m0 = [r for r in rows if r[0] == 0.0][0]
    log(f"    k=0(随机游走) MAE ${m0[1]:.3f}  RMSE ${m0[2]:.3f}   目标 MAE 改进需 >0 才有名次")
    for k, a, r_ in rows:
        log(f"      k={k:+.2f}  MAE {a:.3f} ({(m0[1]-a)/m0[1]*100:+.3f}%)   "
            f"RMSE {r_:.3f} ({(m0[2]-r_)/m0[2]*100:+.3f}%)")
    best_a = min(rows, key=lambda x: x[1])
    best_r = min(rows, key=lambda x: x[2])
    log(f"    → 全历史最优: MAE k={best_a[0]:+.2f}, RMSE k={best_r[0]:+.2f}"
        f"  (改进仅 {(m0[1]-best_a[1])/m0[1]*100:+.3f}% / {(m0[2]-best_r[2])/m0[2]*100:+.3f}%)")
    # 近端 250 日子样本
    tn = 250
    sub = [(k, mae([c[j] + k * (c[j] - c[j - 1]) for j in range(n - tn, n)], c[n - tn + 1:]))
           for k in ks]
    s0 = [x for x in sub if x[0] == 0.0][0][1]
    bs = min(sub, key=lambda x: x[1])
    log(f"    近 {tn} 交易日子样本: k=0 MAE ${s0:.3f}, 最优 k={bs[0]:+.2f}"
        f"（改进 {(s0-bs[1])/s0*100:+.3f}%）")
    R["k_sweep"] = {"k0_mae": m0[1], "k0_rmse": m0[2],
                    "grid": [{"k": k, "mae": a, "rmse": r_} for k, a, r_ in rows],
                    "best_mae_k": best_a[0], "best_rmse_k": best_r[0],
                    "recent250_k0_mae": s0, "recent250_best_k": bs[0],
                    "recent250_improve_pct": (s0 - bs[1]) / s0 * 100}

    # ------------------------------------------------------------ 2. 方向
    log("\n[2] 方向命中率（决策日 j 用 j 及以前的信息, 预测 sign(c[j+1]−c[j])）")
    # sgn[j] = 目标方向; 规则只看 j 及之前
    sgn = {j: (1 if c[j + 1] > c[j] else (-1 if c[j + 1] < c[j] else 0)) for j in range(n - 1)}
    J = range(25, n - 1)
    up = sum(1 for j in J if sgn[j] > 0) / len(list(J)) * 100
    N = n - 26
    se = math.sqrt(up * (100 - up) / N)
    log(f"    永远做多: {up:.2f}% ± {1.96*se:.2f}(95%CI)   n={N}")
    R["dir"] = {"always_up_pct": up, "ci95": 1.96 * se, "n": N}

    def hit(f):
        p = [(1 if f(j) > 0 else -1) for j in J]
        y = [1 if sgn[j] > 0 else -1 for j in J]
        return sum(1 for a, b_ in zip(p, y) if a == b_) / len(p) * 100

    rules = {
        "跟随前 1 日": lambda j: c[j] - c[j - 1],
        "反转前 1 日": lambda j: -(c[j] - c[j - 1]),
        "跟随前 5 日净方向": lambda j: c[j] - c[j - 5],
        "跟随前 20 日净方向": lambda j: c[j] - c[j - 20],
        "反转前 20 日净方向": lambda j: -(c[j] - c[j - 20]),
        "WTI 前 1 日方向": lambda j: (w[j] - w[j - 1]) if (w[j] and w[j - 1]) else 0,
    }
    R["dir_rules"] = {}
    half = 1.96 * math.sqrt(.25 / N) * 100
    for name, f in rules.items():
        a = hit(f)
        flag = "  ← 超出 50%±CI" if abs(a - 50) > half else ""
        log(f"    {name:<20s} {a:.2f}%{flag}")
        R["dir_rules"][name] = a
    log(f"    判据: n={N} 下 50% 的 95%CI 半宽 ≈ {half:.2f}pp —— 只有超过该带宽才不是噪声")

    # ------------------------------------------------------------ 3. 10 月窗口回放
    log("\n[3] 10 月同构窗口回放（初赛 10/12–11/7 的历史对应窗, 期货口径）")
    log("    策略: pred = 前收盘(k=0), 方向 = 20 日动量, |pos| = cap")
    windows = []
    for y in range(2007, 2026):
        a, b = f"{y}-10-01", f"{y}-11-08"
        idx = [i for i, x in enumerate(d) if a <= x <= b]
        if len(idx) >= 15:
            windows.append((y, idx))
    stats_w = []
    for y, idx in windows:
        s = idx[0]
        if s < 25:
            continue
        # 逐日: 前一日 20 日动量定 ±1 仓; 简单累加(未复利), 与赛题"累计收益"口径一致
        dr = [(1.0 if c[j - 1] > c[j - 21] else -1.0) * (c[j] / c[j - 1] - 1) for j in idx]
        pnl = sum(dr)
        cum = peak = mdd = 0.0
        run = worst = 0
        for e in dr:
            cum += e
            peak = max(peak, cum)
            mdd = max(mdd, peak - cum)
            run = run + 1 if e < 0 else 0
            worst = max(worst, run)
        annv = statistics.stdev(dr) * math.sqrt(252) * 100 if len(dr) > 3 else 0.0
        hitr = sum(1 for x in dr if x > 0) / len(dr) * 100
        stats_w.append((y, pnl * 100, annv, worst, hitr, mdd * 100))
    log(f"    {'年份':<6}{'累计%':>9}{'年化σ%':>9}{'最大连亏':>9}{'胜率%':>8}{'回撤%':>8}")
    for y, p, v, st, h, mdd in stats_w:
        log(f"    {y:<6}{p:>9.1f}{v:>9.1f}{st:>9d}{h:>8.1f}{mdd:>8.1f}")
    ps = [x[1] for x in stats_w]
    log(f"    → 同一机械策略 {len(stats_w)} 个窗: 累计收益 中位 {statistics.median(ps):+.1f}% "
        f"最好 {max(ps):+.1f}% 最差 {min(ps):+.1f}%  跨度 {max(ps)-min(ps):.1f}pp")
    log(f"      跨窗 σ = {statistics.stdev(ps):.1f}pp —— 窗口结果由运气主导（§6 结论在期货口径成立）")
    R["oct_windows"] = {"n": len(stats_w), "median": statistics.median(ps),
                        "best": max(ps), "worst": min(ps), "sd": statistics.stdev(ps),
                        "rows": [[y, round(p, 2), round(v, 1), st, round(h, 1), round(m, 1)]
                                 for y, p, v, st, h, m in stats_w]}

    # ------------------------------------------------------------ 4. 价差变动稳健性
    log("\n[4] '价差变动' IC −0.184 的换月稳健性（§13.3 遗留疑点）")
    j0, j1 = max(30, n - 250), n - 2
    pair = [(j, ((c[j] - w[j]) - (c[j - 1] - w[j - 1])) / c[j], c[j + 1] / c[j] - 1)
            for j in range(j0, j1) if w[j] and w[j - 1]]
    sp = sorted(range(len(pair)), key=lambda i: -abs(pair[i][1]))
    log(f"    近250日 价差变动(Δspread/Brent) vs T+1 Brent 收益:")
    trim_res = {}
    for keep in (1.0, 0.99, 0.98, 0.95):
        drop = set(sp[:len(pair) - int(len(pair) * keep)])
        xs = [p[1] for i, p in enumerate(pair) if i not in drop]
        ys = [p[2] for i, p in enumerate(pair) if i not in drop]
        r = pearson(xs, ys)
        trim_res[f"250d_keep{int(keep*100)}"] = [round(r[0], 4), round(r[1], 2), r[2]]
        log(f"      保留 {keep*100:.0f}% 样本(剔除 |Δspread| 最大天)  IC={r[0]:+.4f} t={r[1]:+.2f} n={r[2]}")
    # 全历史同检验（样本大得多）
    full = [(((c[j] - w[j]) - (c[j - 1] - w[j - 1])) / c[j], c[j + 1] / c[j] - 1)
            for j in range(30, n - 1) if w[j] and w[j - 1]]
    r = pearson([x[0] for x in full], [x[1] for x in full])
    log(f"      全历史({len(full)}天)  IC={r[0]:+.4f} t={r[1]:+.2f}")
    trim_res["full"] = [round(r[0], 4), round(r[1], 2), r[2]]
    for keep in (0.99, 0.98, 0.95):
        order = sorted(range(len(full)), key=lambda i: -abs(full[i][0]))
        drop = set(order[:len(full) - int(len(full) * keep)])
        a = [full[i][0] for i in range(len(full)) if i not in drop]
        b = [full[i][1] for i in range(len(full)) if i not in drop]
        r2 = pearson(a, b)
        trim_res[f"full_keep{int(keep*100)}"] = [round(r2[0], 4), round(r2[1], 2), r2[2]]
        log(f"      全历史保留 {keep*100:.0f}%  IC={r2[0]:+.4f} t={r2[1]:+.2f} n={r2[2]}")
    log("    判定口径: 剔除极端价差日后仍 |t|>2 → 信号不是换月跳空单点制造; 但仍需后复权序列定论。")
    R["spread_robust"] = trim_res

    # ------------------------------------------------------------ 5. 波动/仓位
    log("\n[5] 波动与仓位定标（真目标 19 年）")
    rets = [c[i] / c[i - 1] - 1 for i in range(1, n)]
    ann = [statistics.stdev(rets[i - 250:i]) * math.sqrt(252) * 100 for i in range(250, len(rets))]
    cur = statistics.stdev(rets[-250:]) * math.sqrt(252) * 100
    s20 = statistics.stdev(rets[-20:])
    log(f"    近20日 1日σ {s20*100:.2f}% (${s20*c[-1]:.2f})   近250日年化 {cur:.1f}%"
        f"   19年中位 {statistics.median(ann):.1f}%  p90 {sorted(ann)[int(.9*len(ann))]:.1f}%")
    for cap in (0.10, 0.15, 0.20, 0.30):
        log(f"      |pos|={cap:.2f}  3σ 反向 {cap*s20*3*100:.2f}%   7连亏×3σ {cap*s20*3*7*100:.1f}%(未复利)")
    log(f"    历史 1 日 σ 的 p99 = {sorted(rets)[int(.99*len(rets))]*100:.2f}% / 最差 {min(rets)*100:.2f}%"
        f" → 3σ 上界在尾部事件年会失效, cap 需按 σ 目标动态化")
    R["vol_sizing"] = {"sig20": s20 * 100, "ann250": cur, "median": statistics.median(ann),
                       "p90": sorted(ann)[int(.9*len(ann))],
                       "worst_day_pct": min(rets) * 100,
                       "tail_ret_2018_2026": [round(x*100, 2) for x in sorted(rets)[-5:]]}

    with open(os.path.join(ROOT, "data", "measured.json")) as f:
        M = json.load(f)
    M["futures_long"] = R
    with open(os.path.join(ROOT, "data", "measured.json"), "w") as f:
        json.dump(M, f, ensure_ascii=False, indent=1, default=lambda o: None)
    log("\n→ data/measured.json 的 futures_long 键已更新")
    return 0


if __name__ == "__main__":
    sys.exit(main())
