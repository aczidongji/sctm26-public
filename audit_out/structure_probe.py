#!/usr/bin/env python3
"""「改结构」探索：候选信号在 PIT 口径下有没有可外推的 alpha（只读；产物在 audit_out/）。

与仓库已有工作的区别：measured.json 的 ic_all 是**现货口径**（EIA），bw_spread/bw_chg
的 t=−18/−24 已被 docs/03 F5/§13.3 证伪为「评估时点假象 + 少数跳空日驱动」。
本脚本全部改用**期货口径**（BZ=F / CL=F 日收盘，与实盘出卡同源），并对每个信号做：
  · 全历史 / 近10年 / 近2年 / 近500日 的 IC 与 t（分窗稳定性）
  · 19 个 10 月同构窗口（每年 10-11→11-07，= 初赛口径）的 IC 与 t
  · 剔除 |信号| 最大 1% 后的 IC 与 t（尾部依赖）
  · ε=1% 三分类方向命中率
⇒ 只有「全历史 + 分窗 + 同构窗口 + 去尾」四关都过的信号，才配进特征表。

用法: python3 audit_out/structure_probe.py
"""
import csv
import datetime as dt
import math
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")


def read_ohlc(path):
    out = {}
    with open(path, newline="") as f:
        for r in list(csv.reader(f))[1:]:
            if not r or not r[0].startswith("20"):
                continue
            try:
                out[r[0]] = tuple(float(x) for x in r[1:5])
            except ValueError:
                continue
    return out


bz = read_ohlc(os.path.join(RAW, "BZ_F_daily_max.csv"))
cl = read_ohlc(os.path.join(RAW, "CL_F_daily_max.csv"))
dates = sorted(d for d in bz if d in cl)
c = [bz[d][3] for d in dates]
w = [cl[d][3] for d in dates]
hi = [bz[d][1] for d in dates]
lo = [bz[d][2] for d in dates]
op = [bz[d][0] for d in dates]
n = len(dates)
print("期货口径对齐：%d 天  %s .. %s" % (n, dates[0], dates[-1]))

r = [None] + [c[i] / c[i - 1] - 1.0 for i in range(1, n)]

SIG = {
    "r1 反转(-r1)":       lambda j: -r[j] if r[j] is not None else None,
    "mom5":               lambda j: c[j] / c[j - 5] - 1.0,
    "mom20":              lambda j: c[j] / c[j - 20] - 1.0,
    "20日区间位置":         lambda j: (c[j] - min(c[j - 20:j])) /
                                    max(1e-9, max(c[j - 20:j]) - min(c[j - 20:j])) - 0.5,
    "20日波动(收益std)":    lambda j: statistics.pstdev(r[j - 19:j + 1]) if all(x is not None for x in r[j - 19:j + 1]) else None,
    "Brent−WTI价差水平":   lambda j: (c[j] - w[j]) / c[j],
    "Brent−WTI价差变动":   lambda j: ((c[j] - w[j]) - (c[j - 1] - w[j - 1])) / c[j],
    "WTI 1日收益":         lambda j: w[j] / w[j - 1] - 1.0,
    "隔夜跳空":            lambda j: op[j] / c[j - 1] - 1.0,
    "日内波幅":            lambda j: (hi[j] - lo[j]) / c[j],
    "收盘位置":            lambda j: (c[j] - lo[j]) / max(1e-9, hi[j] - lo[j]) - 0.5,
}


def ic_t(pairs):
    if len(pairs) < 30:
        return None, None, len(pairs)
    xs = [p[0] for p in pairs]; ys = [p[1] for p in pairs]
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    cov = sum((a - mx) * (b - my) for a, b in pairs) / len(pairs)
    den = statistics.pstdev(xs) * statistics.pstdev(ys)
    rho = cov / den if den else 0.0
    t = rho * math.sqrt((len(pairs) - 2) / max(1e-12, 1 - rho * rho))
    return rho, t, len(pairs)


def pairs_for(fn, j0, j1, trim=0.0):
    ps = []
    for j in range(max(21, j0), min(n - 1, j1)):
        try:
            x = fn(j)
        except (IndexError, ZeroDivisionError):
            x = None
        if x is None or not math.isfinite(x) or r[j + 1] is None:
            continue
        ps.append((x, r[j + 1]))
    if trim > 0 and ps:
        k = max(1, int(len(ps) * trim))
        ps = sorted(ps, key=lambda p: abs(p[0]))[:len(ps) - k]
    return ps


def window(tag, fn, j0, j1, trim=0.0):
    rho, t, nn = ic_t(pairs_for(fn, j0, j1, trim))
    return (tag, rho, t, nn)


# 窗口边界
def idx_of(iso):
    import bisect
    return bisect.bisect_left(dates, iso)


W10, W2, W500 = idx_of("2016-01-01"), idx_of("2024-01-01"), max(0, n - 500)
# 19 个 10 月同构窗口：每年 10-11..11-07
oct_idx = [j for j, d in enumerate(dates) if "10-11" <= d[5:] <= "11-07"]

print()
print("=" * 108)
print("%-20s %10s %10s %10s %10s %10s %10s %10s" % (
    "信号", "全历史IC/t", "近10年", "近2年", "近500日", "10月同构窗", "去尾1%", "方向命中"))
print("  （每格 = IC/t；10 月同构窗 n≈373；命中 = ε=1% 三分类，越接近 1/3 越没信息）")
print("=" * 108)
for name, fn in SIG.items():
    full = window("", fn, 0, n)
    y10 = window("", fn, W10, n)
    y2 = window("", fn, W2, n)
    d500 = window("", fn, W500, n)
    # 同构窗口：只取 10/11–11/07 的 j，目标仍为 j+1（可能落到 11/08，正常）
    ps = []
    for j in oct_idx:
        if j < 21 or j >= n - 1:
            continue
        try:
            x = fn(j)
        except (IndexError, ZeroDivisionError):
            x = None
        if x is not None and math.isfinite(x) and r[j + 1] is not None:
            ps.append((x, r[j + 1]))
    oc = ic_t(ps)
    trim = window("", fn, 0, n, trim=0.01)
    # 方向命中：按信号符号预测三分类（|signal| 用中位数切平带）
    vals = [x for x, _ in pairs_for(fn, 0, n) if x is not None]
    if vals:
        med = statistics.median(vals)
        sd = statistics.pstdev(vals) or 1e-9
        band = 0.5 * sd
        hit = tot = 0
        for x, y in pairs_for(fn, 0, n):
            pred = 1 if x > band else (-1 if x < -band else 0)
            true = 1 if y > 0.01 else (-1 if y < -0.01 else 0)
            hit += (pred == true); tot += 1
        hit_s = "%.3f" % (hit / tot if tot else 0)
    else:
        hit_s = "-"

    def fmt(v):
        return "%+.3f/%+.1f" % (v[1], v[2]) if v[1] is not None else "n/a"
    print("%-20s %10s %10s %10s %10s %10s %10s %10s" % (
        name, fmt(full), fmt(y10), fmt(y2), fmt(d500),
        ("%+.3f/%+.1f" % (oc[0], oc[1])) if oc[0] is not None else "n/a",
        fmt(trim), hit_s))

print("=" * 108)
print("判据：四关都过 = 全历史 |t|>2.6 且 近10年/近2年/近500日 同号显著 且 10月同构窗 |t|>2 且 去尾后 |t|>2。")
print("参考基线：ε=1% 时『永远报平』在 10 月同构窗的 Accuracy = 0.466（scorer_sweep.log），")
print("          三分类随机命中 ≈ 1/3；方向信号若打不过这两条线，就没有进特征表的价值。")
