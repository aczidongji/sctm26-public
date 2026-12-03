#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""weekend_gap_backtest.py：休市间隙（跨周末/长假）之后第一个记分日，电子盘信息到底可不可信？

为什么做这个（docs/03 §48，用户 10/15 拍板"跑回测"）：§47 曾提出一条改进候选——"跨周末的记分日
价格退回报锚、不加电子盘折价"。它如果成立会改 `daily.py` 的输出，所以上生产前必须先有数。
本脚本按"距上一次结算隔了几个日历日"分组，在同一把尺（`BZ_F` 日线 Close 作锚）下对照两个价格口径：
  报锚      pred = P
  在用规则  a>+2% → 电子盘价 m；否则 P*(1 + (ku=1.0 若 a>0 否则 kd=0.4)*a)
`a` 的定义与 `asian_check.py` / `asian_live_backtest.py` 逐字一致（= 当日 UTC 00-03 末根小时收盘/P − 1）。

**结论先写在脸上（别把脚本当"支持退回报锚"的证据）**：假设是反的 —— gap>=3 那 94 天里
报锚 MAE 1.698 / 标签 Acc 31.9%，跟电子盘 1.524 / 52.1%。原因：休市后的日子真实"平"的比例只有 31.9%，
而报锚等于恒押平。所以这条候选**被否决、没有进生产**；反向的不对称折价只值终局 MAE 约 0.003，留在影子观察。

定位：只读分析，**只出报告，绝不碰 daily.py 的任何提交数值**（和 asian_live_backtest.py 同一条纪律）。

用法:
  python3 scripts/weekend_gap_backtest.py
依赖: data/raw/{BZ_F_daily_max.csv, bz_hourly_manual.csv, bz_intraday_1h.csv, bz_hourly_cache.json}
"""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import asian_live_backtest as alb

EPS = alb.EPS
JP, DP, KU, KD, THR = 0.40, -0.10, 1.0, 0.4, 0.02


def prod_price(s):
    a, P, m = s["a"], s["P"], s["m"]
    if a > THR:
        return m
    if a < -THR:
        return P * (1 + KD * a)
    return P * (1 + (KU if a > 0 else KD) * a)


def gap_days(dorder, i):
    d0 = dt.date.fromisoformat(dorder[i - 1][:10])
    d1 = dt.date.fromisoformat(dorder[i][:10])
    return (d1 - d0).days


def cls(x):
    return 1 if x > EPS else (-1 if x < -EPS else 0)


def stat(rows, key):
    if not rows:
        return None
    ae = [key(r) for r in rows]
    return {"n": len(ae), "mae": sum(ae) / len(ae),
            "med": sorted(ae)[len(ae) // 2],
            "big": sum(1 for x in ae if x > 1.0) / len(ae) * 100}


def show(tag, rows):
    a = stat(rows, lambda r: abs(r["P"] - r["settle"]))
    b = stat(rows, lambda r: abs(r["pr"] - r["settle"]))
    # 报锚 ⇒ 采用价=P ⇒ 提交标签恒为「平」；在用规则的标签由折价后的价决定
    ca = sum(1 for r in rows if cls(0.0) == cls(r["ret"]))
    cb = sum(1 for r in rows if cls(r["pr"] / r["P"] - 1) == cls(r["ret"]))
    # 偏移扫描：在 P*(1+k*a) 里找 MAE 最优 k（对称地正负各用同一个 k）
    ks = [i / 100 for i in range(0, 105, 5)]
    bk = min(ks, key=lambda k: sum(abs(r["P"] * (1 + k * r["a"]) - r["settle"]) for r in rows))
    bk_abs = abs(bk)
    print("%-14s n=%4d | 报锚 MAE %6.3f 中位%6.3f >1美元%5.1f%% | 在用 MAE %6.3f 中位%6.3f >1美元%5.1f%% | Δ%+6.3f | Acc 锚%5.1f%% 用%5.1f%% | MAE最优k=%4.2f"
          % (tag, len(rows), a["mae"], a["med"], a["big"], b["mae"], b["med"], b["big"],
             b["mae"] - a["mae"], ca / len(rows) * 100, cb / len(rows) * 100, bk_abs))


def main():
    hourly, q = alb.merge_hourly()
    print("小时线合并：%d 根去重 bar" % len(hourly))
    for k, v in q.items():
        if k != "_conflict":
            print("  %-8s %5d bars / %4d 天" % (k, v["bars"], v["days"]))
    daily, dorder = alb.load_daily()
    idx = {d: i for i, d in enumerate(dorder)}
    asian = {}
    for ts, c in hourly:
        d, hm = ts[:10], int(ts[11:13])
        if hm < 4 and (d not in asian or ts > asian[d][0]):
            asian[d] = (ts, c)
    rows = []
    for d, (m_ts, m) in asian.items():
        if d not in idx:
            continue
        i = idx[d]
        if i == 0:
            continue
        P = daily[dorder[i - 1]]
        st = daily[d]
        if not (P and st):
            continue
        a = m / P - 1
        r = {"date": d, "P": P, "m": m, "a": a, "settle": st, "ret": st / P - 1,
             "gap": gap_days(dorder, i)}
        r["pr"] = prod_price(r)
        rows.append(r)
    rows.sort(key=lambda r: r["date"])
    print("\n可重放决策日 = %d（%s..%s）" % (len(rows), rows[0]["date"], rows[-1]["date"]))

    print("\n=== 按「距上次结算的日历天数」分组：报锚 vs 在用电子盘规则 ===")
    print("（Δ = 在用MAE − 报锚MAE；Δ>0 说明电子盘那一步在这一组里让我们**更差**）")
    for g in sorted({r["gap"] for r in rows}):
        show("gap=%d天" % g, [r for r in rows if r["gap"] == g])
    print()
    show("gap<=1(常规)", [r for r in rows if r["gap"] <= 1])
    show("gap=2", [r for r in rows if r["gap"] == 2])
    show("gap=3(跨周末)", [r for r in rows if r["gap"] == 3])
    show("gap>=4(长假)", [r for r in rows if r["gap"] >= 4])
    show("gap>=3 合计", [r for r in rows if r["gap"] >= 3])
    show("全样本", rows)

    print("\n=== 机制：跳变能留住多少（留成率=(settle-m)/(m-P)，1=全留）===")
    for tag, sub in (("常规 gap<=1", [r for r in rows if r["gap"] <= 1]),
                     ("跨周末/长假 gap>=3", [r for r in rows if r["gap"] >= 3])):
        for side, nm in ((1, "a>+2%"), (-1, "a<-2%"), (0, "|a|<=2%")):
            if side == 1:
                g = [r for r in sub if r["a"] > THR]
            elif side == -1:
                g = [r for r in sub if r["a"] < -THR]
            else:
                g = [r for r in sub if abs(r["a"]) <= THR]
            if not g:
                print("  %-18s %-10s n=0" % (tag, nm))
                continue
            gapv = [r["m"] - r["P"] for r in g]
            keep = [(r["settle"] - r["m"]) / (r["m"] - r["P"])
                    for r in g if abs(r["m"] - r["P"]) > 0.02]
            hit_cont = sum(1 for r in g if (r["ret"] > 0) == (side > 0)) / len(g) * 100 if side else float("nan")
            print("  %-18s %-10s n=%3d | a均%+5.2f%% 真实ret均%+5.2f%% 中%+5.2f%% | 留成 均%5.0f%% 中%5.0f%% | 方向延续%5.1f%%%s"
                  % (tag, nm, len(g),
                     sum(r["a"] for r in g) / len(g) * 100,
                     sum(r["ret"] for r in g) / len(g) * 100,
                     sorted(r["ret"] for r in g)[len(g) // 2] * 100,
                     sum(keep) / len(keep) * 100 if keep else float("nan"),
                     sorted(keep)[len(keep) // 2] * 100 if keep else float("nan"),
                     hit_cont, "" if side else ""))

    print("\n=== 小a 日子（常规带 |a|<=2%）：折价系数 k 该取多少 ===")
    for tag, sub in (("常规 gap<=1", [r for r in rows if r["gap"] <= 1 and abs(r["a"]) <= THR]),
                    ("跨周末/长假 gap>=3", [r for r in rows if r["gap"] >= 3 and abs(r["a"]) <= THR])):
        if not sub:
            continue
        meanP = sum(r["P"] for r in sub) / len(sub)
        print("  %s (n=%d, a均%+.2f%%)" % (tag, len(sub),
              sum(r["a"] for r in sub) / len(sub) * 100))
        best = min(range(0, 150, 10),
                   key=lambda i: sum(abs(r["P"] * (1 + i / 100 * r["a"]) - r["settle"]) for r in sub))
        for i in range(0, 150, 10):
            k = i / 100
            ae = sum(abs(r["P"] * (1 + k * r["a"]) - r["settle"]) for r in sub) / len(sub)
            hit = sum(1 for r in sub if cls(k * r["a"]) == cls(r["ret"])) / len(sub) * 100
            print("     k=%4.2f  MAE %6.3f（%.3f%%P） Acc%5.1f%%%s"
                  % (k, ae, ae / meanP * 100, hit, " ←MAE最优" if i == best else ""))

    print("\n=== 只用 2026 年（和赛期同体制）再看一遍 ===")
    sub26 = [r for r in rows if r["date"][:4] == "2026"]
    if sub26:
        show("26年 常规", [r for r in sub26 if r["gap"] <= 1])
        show("26年 gap>=3", [r for r in sub26 if r["gap"] >= 3])
        show("26年 全部", sub26)
    print("\n（注：gap>=3 的组里 m 用的是节后 UTC00-03 的小时线，"
          "它已经吃进了周末的信息；组间差异一部分来自这里的 a 更大，一部分来自真实留成率不同。）")
    print("\n=== 这条改进在赛期还值多少天 ===")
    for tag, s0, s1 in (("记分窗 10/12..11/03", dt.date(2026, 10, 12), dt.date(2026, 11, 3)),
                        ("10/16 起剩余", dt.date(2026, 10, 16), dt.date(2026, 11, 3))):
        d, n, mon = s0, 0, []
        while d <= s1:
            if d.weekday() < 5:
                n += 1
                if d.weekday() == 0:
                    mon.append(str(d))
            d += dt.timedelta(days=1)
        print("  %s：%d 个工作日，其中周一(gap=3) %d 天：%s" % (tag, n, len(mon), ",".join(mon)))


if __name__ == "__main__":
    main()
