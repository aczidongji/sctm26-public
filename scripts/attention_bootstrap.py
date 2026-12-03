#!/usr/bin/env python3
"""attention_bootstrap.py：给 docs/03 §21 关注度层的两个"招牌结论"套**置信区间 + 置换检验**。

为什么要做（10/12 "做到最好" 清单 #15）：§21 报的是 62.5%(n=16)、59.1%(n=22) 这种**小样本点估计**，
没给区间——n=16 的 62.5% 95%CI 宽到能横跨 39%~82%，可能纯属噪声。本脚本用 bootstrap + 置换检验，
诚实回答"这俩到底显著不显著"。z 指数与配对口径**严格照 event_backtest.stage_wiki**（30 天回看窗、
下一交易日配对），不另起炉灶。

定位：影子统计，只读数据、只出报告，不碰 daily.py。

用法: python3 scripts/attention_bootstrap.py
"""
import csv
import os
import random
import statistics
from collections import defaultdict
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
WIKI = os.path.join(RAW, "wiki_pageviews_daily.csv")
DAILY = os.path.join(RAW, "BZ_F_daily_max.csv")
random.seed(20261012)


def load_bz():
    out = []
    with open(DAILY) as f:
        for row in csv.DictReader(f):
            try:
                out.append((row["Date"], float(row["Close"])))
            except (KeyError, ValueError):
                pass
    return out


def load_z():
    series = defaultdict(dict)
    with open(WIKI) as f:
        rd = csv.DictReader(f)
        pages = [c for c in rd.fieldnames if c != "date"]
        for r in rd:
            for p in pages:
                if r.get(p):
                    series[p][r["date"]] = float(r[p])
    comp = defaultdict(float)
    for p in pages:
        for d, v in series[p].items():
            comp[d] += v
    ds = sorted(comp)
    z = {}
    for i, d in enumerate(ds):
        if i < 30:
            continue
        win = [comp[x] for x in ds[i - 30:i]]
        s = statistics.stdev(win) or 1.0
        z[d] = (comp[d] - statistics.mean(win)) / s
    return z


def wd(d):
    return datetime.strptime(d, "%Y-%m-%d").weekday()   # 0=Mon..6=Sun


def boot_ci(hits, n, reps=20000):
    """对 n 次里命中 hits 次的比率做二项 bootstrap 95%CI。"""
    if n == 0:
        return (0, 0, 0)
    rates = []
    obs = hits / n
    for _ in range(reps):
        s = sum(1 for _ in range(n) if random.random() < obs)   # 二项重抽样
        rates.append(s / n)
    rates.sort()
    return obs, rates[int(0.025 * reps)], rates[int(0.975 * reps)]


def perm_p(h1, n1, h0, n0):
    """置换检验：尖峰组延续率是否显著高于无尖峰组（单尾）。返回 p 值。"""
    if n1 == 0 or n0 == 0:
        return None, (h1 / n1 if n1 else 0), (h0 / n0 if n0 else 0)
    pooled = [1] * h1 + [0] * (n1 - h1) + [1] * h0 + [0] * (n0 - h0)
    obs = h1 / n1 - h0 / n0
    ge = 0
    reps = 20000
    for _ in range(reps):
        random.shuffle(pooled)
        d = sum(pooled[:n1]) / n1 - sum(pooled[n1:]) / n0
        if d >= obs:
            ge += 1
    return (ge + 1) / (reps + 1), h1 / n1, h0 / n0


def main():
    bz = load_bz()
    days = [d for d, _ in bz]
    px = dict(bz)
    ret = {bz[i][0]: bz[i][1] / bz[i - 1][1] - 1.0 for i in range(1, len(bz))}
    z = load_z()
    idx = {d: i for i, d in enumerate(days)}

    # --- 结论3：跳变日 ∧ 尖峰 → 次日延续（分 2024+ 与全史）---
    def cond_direction(since=None, zmin=1.5):
        h1 = n1 = h0 = n0 = 0
        for i in range(1, len(bz) - 1):
            d = days[i]
            if since and d < since:
                continue
            r_today = ret[d]
            if abs(r_today) < 0.02:
                continue
            cont = (ret[days[i + 1]] > 0) == (r_today > 0)
            if z.get(d, -99) >= zmin:
                n1 += 1; h1 += int(cont)
            else:
                n0 += 1; h0 += int(cont)
        return h1, n1, h0, n0

    print("=== §21 关注度层·招牌结论的置信区间与显著性 ===\n")
    for label, since in (("全史 2020+", None), ("2024+", "2024-01-01")):
        for zmin in (1.5, 2.0):
            h1, n1, h0, n0 = cond_direction(since, zmin)
            obs, lo, hi = boot_ci(h1, n1)
            p, _, _ = perm_p(h1, n1, h0, n0)
            print("结论3 跳变∧尖峰→次日延续 [%s, z≥%.1f]: 尖峰组 %.1f%% (n=%d, 95%%CI %.0f–%.0f%%) "
                  "vs 无尖峰 %.1f%% (n=%d) | 置换单尾 p=%.3f"
                  % (label, zmin, obs * 100, n1, lo * 100, hi * 100,
                     (h0 / n0 * 100 if n0 else 0), n0, p if p else 1))
        print()

    # --- 结论4：周五跳变 ∧ 周末尖峰 → 周一延续 ---
    cal = set(days)
    for zmin in (1.5, 2.0):
        h1 = n1 = h0 = n0 = 0
        for i in range(1, len(bz) - 1):
            fri = days[i]
            if wd(fri) != 4 or abs(ret[fri]) < 0.02:
                continue
            mon = days[i + 1]
            # 周五与周一之间的日历日（周六/周日）
            gap = [d for d in z if fri < d < mon and wd(d) in (5, 6)]
            spike = any(z[d] >= zmin for d in gap)
            cont = (ret[mon] > 0) == (ret[fri] > 0)
            if spike:
                n1 += 1; h1 += int(cont)
            else:
                n0 += 1; h0 += int(cont)
        obs, lo, hi = boot_ci(h1, n1)
        p, _, _ = perm_p(h1, n1, h0, n0)
        print("结论4 周五跳变∧周末尖峰(z≥%.1f)→周一延续: 尖峰组 %.1f%% (n=%d, 95%%CI %.0f–%.0f%%) "
              "vs 无尖峰 %.1f%% (n=%d) | 置换单尾 p=%.3f"
              % (zmin, obs * 100, n1, lo * 100, hi * 100,
                 (h0 / n0 * 100 if n0 else 0), n0, p if p else 1))

    print("\n判读：p<0.05 且 CI 下界 > 无条件基率(≈50%) 才算'显著'；否则按噪声对待，只作确认输入不作改数依据。")


if __name__ == "__main__":
    main()
