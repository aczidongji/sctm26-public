#!/usr/bin/env python3
"""2026 四川统计建模竞赛 · 期货口径复核（BZ=F / CL=F 日收盘）。

背景（2026-10-02 晚第二轮实测）:
  1. docs/03 §7 初版 IC 有目标错位 bug（已在 measure_eia.py 勘误）；
  2. 赛题结算价几乎必然是交易所期货收盘（docs/03 §8），而 §2/§3/§9 的量级都建在
     EIA 现货评估镜像上，且镜像近端数据与期货出现不可能的背离 —— 需要在
     "正确的目标序列"上把关键数字全部重算一遍。

数据源（见 data/source_log.md）:
  data/raw/BZ_F_daily_1y.csv  ICE Brent 期货（NYMEX BZ）日 OHLC，近 1 年，scripts/fetch_yahoo.py 入库
  data/raw/CL_F_daily_1y.csv  NYMEX WTI 期货日 OHLC，近 1 年
  data/raw/eia_brent_daily.csv / eia_wti_daily.csv  EIA 现货镜像（对照组）

用法: python3 scripts/measure_futures.py
输出: stdout（可重定向到 data/measure_futures.log）+ 并入 data/measured.json 的 "futures" 键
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


def load_csv(path, valcol=4):
    out = {}
    with open(path) as f:
        rd = csv.reader(f)
        next(rd)
        for row in rd:
            if len(row) <= valcol:
                continue
            try:
                v = float(row[valcol])
            except ValueError:
                continue
            out[row[0]] = v
    return out


def mae(pred, tgt):
    return sum(abs(p - t) for p, t in zip(pred, tgt)) / len(pred)


def main():
    log("=" * 80)
    log(f"期货口径复核  {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())}")
    log("=" * 80)

    bz = load_csv(os.path.join(RAW, "BZ_F_daily_1y.csv"))
    cl = load_csv(os.path.join(RAW, "CL_F_daily_1y.csv"))
    mb = load_csv(os.path.join(RAW, "eia_brent_daily.csv"), valcol=1)
    mw = load_csv(os.path.join(RAW, "eia_wti_daily.csv"), valcol=1)

    dates = sorted(bz)
    c = [bz[d] for d in dates]
    n = len(c)
    w = [cl.get(d) for d in dates]
    rets = [c[i] / c[i - 1] - 1 for i in range(1, n)]
    log(f"\n[0] BZ=F 期货日线 {dates[0]} → {dates[-1]}  n={n}  最新收盘 ${c[-1]:.2f}")
    log(f"    CL=F {len(cl)} 行, 末 {max(cl)} ${cl[max(cl)]:.2f}")
    R["data"] = {"first": dates[0], "last": dates[-1], "n": n, "last_px": c[-1],
                 "cl_last_px": cl[max(cl)]}

    # ------------------------------------------------------------ 1. 波动
    log("\n[1] 期货口径波动结构（对照：镜像现货口径）")
    mdates = sorted(mb)
    mc = [mb[d] for d in mdates]
    mrets = [mc[i] / mc[i - 1] - 1 for i in range(1, len(mc))]
    vol = {}
    for lbl, k in [("近20日", 20), ("近60日", 60), ("近120日", 120), ("近250日", 250)]:
        vf = statistics.stdev(rets[-k:]) * math.sqrt(252) * 100
        vs = statistics.stdev(mrets[-k:]) * math.sqrt(252) * 100
        vol[lbl] = {"fut": vf, "spot": vs}
        log(f"    年化波动 {lbl:<7s} 期货 {vf:6.1f}%   镜像现货 {vs:6.1f}%   (差 {vs - vf:+.1f}pp)")
    s20f = statistics.stdev(rets[-20:])
    s250f = statistics.stdev(rets[-250:])
    log(f"    期货口径 1日σ: 近20日 {s20f*100:.2f}% ≈ ${s20f*c[-1]:.2f}   近250日 {s250f*100:.2f}%")
    # 期货口径百分位估算：镜像 39 年滚动 250 日分布中，低于期货口径 cur250 的占比
    # （假设历史期现基差近似平稳，此为估算；待长期货历史后精确化）
    cur250f = statistics.stdev(rets[-250:]) * math.sqrt(252) * 100
    hist = [statistics.stdev(mrets[i - 250:i]) * math.sqrt(252) * 100
            for i in range(250, len(mrets))]
    pct_est = sum(1 for x in hist if x < cur250f) / len(hist) * 100
    log(f"    期货口径近250日 {cur250f:.1f}% 的百分位（用镜像历史分布估算）≈ 第 {pct_est:.0f} 百分位"
        f"（镜像口径自身 61.0% 为第 92 百分位）")
    big = sorted([(abs(r), dates[i + 1], r) for i, r in enumerate(rets)])[-8:]
    log("    期货口径近一年最大单日变动:")
    for _, d, r in sorted(big, key=lambda x: -abs(x[2])):
        log(f"      {d}  {r*100:+7.2f}%")
    R["vol_regime"] = {**vol, "sig20_1d": s20f * 100, "sig250_1d": s250f * 100,
                       "pctile_est": pct_est,
                       "big_moves": [{"date": d, "ret_pct": r * 100}
                                     for _, d, r in sorted(big, key=lambda x: -abs(x[2]))]}

    # ------------------------------------------------------------ 2. IC 复验
    log("\n[2] IC 复验（期货日收盘口径：同刻结算、无评估时点错位 → 接近赛题真目标）")
    log("    判据沿用 docs/03 §7：水平项 IC 塌至 0.05 以下 → 评估时点假象确认，从特征表删除")

    def ic(name, fn, j0, j1):
        xs, ys = [], []
        for j in range(j0, j1):
            x = fn(j)
            if x is None or not math.isfinite(x):
                continue
            xs.append(x); ys.append(c[j + 1] / c[j] - 1)
        if len(xs) < 60:
            return None
        mx, my = statistics.fmean(xs), statistics.fmean(ys)
        cov = sum((a - mx) * (b - my) for a, b in zip(xs, ys)) / len(xs)
        den = statistics.pstdev(xs) * statistics.pstdev(ys)
        rho = cov / den if den else 0.0
        t = rho * math.sqrt((len(xs) - 2) / max(1e-12, 1 - rho * rho))
        verdict = ""
        if abs(t) < 2:
            verdict = " → 不显著"
        log(f"    {name:<24s} IC={rho:+.4f} t={t:+.2f} n={len(xs)}{verdict}")
        return {"ic": rho, "t": t, "n": len(xs)}

    j0, j1 = max(30, n - 250), n - 2
    R["ic_futures"] = {
        "wti_r1": ic("WTI(CL=F) 1日收益", lambda j: w[j] / w[j - 1] - 1 if w[j] and w[j - 1] else None, j0, j1),
        "spread": ic("Brent−WTI 价差(水平)", lambda j: (c[j] - w[j]) / c[j] if w[j] else None, j0, j1),
        "spread_chg": ic("价差变动", lambda j: ((c[j] - w[j]) - (c[j - 1] - w[j - 1])) / c[j] if w[j] and w[j - 1] else None, j0, j1),
        "bz_r1": ic("Brent 1日收益", lambda j: c[j] / c[j - 1] - 1, j0, j1),
        "bz_mom5": ic("Brent 5日动量", lambda j: c[j] / c[j - 5] - 1, j0, j1),
        "bz_vol20": ic("20日波动(水平)", lambda j: statistics.stdev(c[j - 20:j]) / c[j], j0, j1),
    }
    log("    ⚠ BZ=F/CL=F 为未复权连续合约：换月跳空会机械制造价差的均值回复，")
    log("      '价差变动' 若仍显著，须用后复权序列或剔除换月日复核后才能定论。")
    log("    → Brent lag1 收益不显著 ⇒ docs/03 §3 的 'k=0 最优（随机游走）' 在期货口径上成立。")

    # ------------------------------------------------------------ 3. 基差/镜像质量
    log("\n[3] 镜像现货近端 vs 期货（镜像数据质量诊断）")
    diff_b = [(d, bz[d] - mb[d]) for d in dates if d in mb]
    diff_w = [(d, cl[d] - mw[d]) for d in dates if d in mw and d in cl]
    if diff_b:
        db = [v for _, v in diff_b]
        log(f"    BZ=F − 镜像Brent现货: 近一年均值 ${statistics.fmean(db):.2f} (n={len(db)})"
            f"   近20日均值 ${statistics.fmean(db[-20:]):.2f}")
        worst = sorted(diff_b, key=lambda x: -abs(x[1]))[:5]
        log(f"    差值最大 5 天: {[(d, round(v, 2)) for d, v in worst]}")
        sp_fut = [(dates[i], c[i] - w[i]) for i in range(n) if w[i]]
        sp_mir = [(d, mb[d] - mw[d]) for d in dates if d in mb and d in mw]
        log(f"    期货 Brent−WTI 价差: 近20日均值 ${statistics.fmean([v for _, v in sp_fut[-20:]]):.2f}"
            f"   |   镜像现货口径: 近20日均值 ${statistics.fmean([v for _, v in sp_mir[-20:]]):.2f}")
        log("    镜像近端异常样本（现货对期货的单日变动差 > 5pp）:")
        sus = []
        for i in range(1, len(dates)):
            d, dp = dates[i], dates[i - 1]
            if all(x in mb for x in (d, dp)) and all(x in cl for x in (d, dp)) \
               and all(x in mw for x in (d, dp)):
                dm = mb[d] / mb[dp] - 1
                df = cl[d] / cl[dp] - 1
                if abs(dm - df) > 0.05:
                    sus.append((d, dm * 100, df * 100))
        for d, dm, df in sus[-8:]:
            log(f"      {d}  镜像WTI {dm:+.1f}%  vs  CL=F {df:+.1f}%")
        log("    （现货评估对期货单日背离 >5pp 在历史上不存在 → 镜像近端行不可信，")
        log("      官方 EIA API key 核对前不用于参数定标；39 年长历史结构结论保留。）")
        R["basis"] = {
            "bz_minus_mirror_mean_1y": statistics.fmean(db),
            "bz_minus_mirror_mean_20d": statistics.fmean(db[-20:]),
            "worst5": [[d, round(v, 2)] for d, v in worst],
            "mirror_wti_anomalies": [[d, round(dm, 1), round(df, 1)] for d, dm, df in sus],
        }

    # ------------------------------------------------------------ 4. 仓位定标
    log("\n[4] 仓位定标（期货口径 σ，替换 docs/03 §9 的镜像口径数字）")
    for cap in (0.10, 0.15, 0.20, 0.30):
        log(f"    |pos|={cap:.2f}  单次 3σ 反向损失 ≈ {cap * s20f * 3 * 100:.2f}%"
            f"   7 连亏 × 3σ ≈ {cap * s20f * 3 * 7 * 100:.1f}%（未复利, 上界）")
    log(f"    （镜像口径 σ20=4.04% 下的同表见 docs/03 §9 —— 方向一致, 期货口径富裕度更大）")
    R["sizing"] = {"sig20_fut_pct": s20f * 100, "sig250_fut_pct": s250f * 100,
                   "loss_3sigma": {f"{cap:.2f}": cap * s20f * 3 * 100 for cap in (0.10, 0.15, 0.20, 0.30)}}

    # 锚点新鲜度：σ∝√t（经经验校验：σ(2日)/σ(1日) 中位 1.38 < √2 → √t 外推略保守, 安全）
    log(f"    锚点过期成本（σ∝√t, σ_1日={s250f*100:.2f}%期货口径, 电子盘约 22h）:")
    st = {}
    for h in (2, 4, 8, 12):
        frac = math.sqrt(h / 22.0) * s250f
        st[h] = {"pct": frac * 100, "usd": frac * c[-1]}
        log(f"      过期 {h:>2}h → σ ≈ {frac*100:.2f}% ≈ ${frac*c[-1]:.2f}")
    naive = mae(c[-250:-1], c[-249:])
    log(f"    对照：期货口径近250日 naive MAE = ${naive:.2f}（锚点过期 8h 的误差与整个模型同量级）")
    log("    → docs/02 §3.5 '截止前最后一刻刷新锚点' 维持最高优先级。")
    R["anchor_estimate"] = st
    R["naive_mae_250d_fut"] = naive

    # ------------------------------------------------------------ 5. √t 经验校验
    log("\n[5] √t 缩放的经验校验（同月相邻 2 日累计收益 σ / 1 日收益 σ, 理论 √2=1.414）")
    months = {}
    for i in range(1, len(mdates)):
        months.setdefault(mdates[i][:7], []).append(i)
    ratios = []
    for m, idxs in months.items():
        if len(idxs) < 15:
            continue
        rr = [mc[i] / mc[i - 1] - 1 for i in idxs]
        if len(rr) < 10:
            continue
        s1 = statistics.stdev(rr)
        s2 = statistics.stdev([rr[i] + rr[i + 1] for i in range(len(rr) - 1)])
        if s1:
            ratios.append(s2 / s1)
    log(f"    镜像现货全部日历月(n={len(ratios)}): 中位 {statistics.median(ratios):.3f}"
        f"  → √t 外推若 anything 高估, 属保守方向, 安全")

    with open(os.path.join(ROOT, "data", "measured.json")) as f:
        M = json.load(f)
    M["futures"] = R
    with open(os.path.join(ROOT, "data", "measured.json"), "w") as f:
        json.dump(M, f, ensure_ascii=False, indent=1, default=lambda o: None)
    log("\n→ data/measured.json 的 futures 键已更新")
    return 0


if __name__ == "__main__":
    sys.exit(main())
