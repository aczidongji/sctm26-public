#!/usr/bin/env python3
"""2026 四川统计建模竞赛 · 核心数据实测（EIA 布伦特日线 + CBOE VIX）。

数据源（全部公开、免密钥、未绕过任何访问控制）:
  data/raw/eia_brent_daily.csv  EIA Spot Prices for Crude Oil (Europe Brent) 日度，1987-05-20→
                                经 datasets/oil-prices (ODC 镜像) 获取，原始出处 US EIA
  data/raw/eia_wti_daily.csv    同上 WTI Cushing 日度现货
  data/raw/cboe_vix_daily.csv   CBOE VIX 官方日度历史

注意口径：EIA 现货是每日 14:00 London 的评估价（assessment），
不等于组委会结算可能使用的交易所收盘价/结算价。基差风险见输出 [8]。

用法: python3 scripts/measure_eia.py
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


def load_csv(path, datecol=0, valcol=1, dmy=False):
    out = {}
    with open(path) as f:
        rd = csv.reader(f)
        head = next(rd)
        for row in rd:
            if len(row) <= max(datecol, valcol):
                continue
            d = row[datecol].strip()
            if dmy:  # MM/DD/YYYY
                m, dd, y = d.split("/")
                d = f"{y}-{int(m):02d}-{int(dd):02d}"
            try:
                v = float(row[valcol])
            except ValueError:
                continue
            out[d] = v
    return out


def mae_rmse(pred, tgt):
    n = len(pred)
    if not n:
        return None, None
    return (sum(abs(p - t) for p, t in zip(pred, tgt)) / n,
            math.sqrt(sum((p - t) ** 2 for p, t in zip(pred, tgt)) / n))


def autocorr(x, k):
    m = statistics.fmean(x)
    den = sum((v - m) ** 2 for v in x)
    if not den:
        return None
    return sum((x[i] - m) * (x[i - k] - m) for i in range(k, len(x))) / den


def main():
    log("=" * 80)
    log(f"Brent 核心实测  {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())}")
    log("=" * 80)

    brent = load_csv(os.path.join(RAW, "eia_brent_daily.csv"))
    wti = load_csv(os.path.join(RAW, "eia_wti_daily.csv"))
    vix = load_csv(os.path.join(RAW, "cboe_vix_daily.csv"), valcol=4, dmy=True)

    dates = sorted(brent)
    c = [brent[d] for d in dates]
    n = len(c)
    log(f"\n[0] Brent 现货日线 {dates[0]} → {dates[-1]}  n={n}  最新 ${c[-1]:.2f}")
    log(f"    WTI {len(wti)} 行, 末 {max(wti)} ${wti[max(wti)]:.2f}   VIX {len(vix)} 行, 末 {max(vix)} {vix[max(vix)]:.2f}")
    R["data"] = {"brent_first": dates[0], "brent_last": dates[-1], "brent_n": n,
                 "brent_last_px": c[-1], "wti_last_px": wti[max(wti)],
                 "vix_last": vix[max(vix)], "vix_n": len(vix), "wti_n": len(wti)}

    rets = [c[i] / c[i - 1] - 1 for i in range(1, n)]  # rets[j-1] = 第 j 天日收益

    # ------------------------------------------------------------ 1. 波动
    log("\n[1] 波动结构：当前处于什么状态")

    def av(r, k):
        return statistics.stdev(r[-k:]) * math.sqrt(252) * 100
    vol = {}
    for lbl, k in [("近20日", 20), ("近60日", 60), ("近120日", 120), ("近250日", 250),
                   ("近3年", 756), ("近10年", 2520), ("全样本", len(rets))]:
        vol[lbl] = av(rets, k) if len(rets) >= max(20, k // 2) else None
        log(f"    年化波动 {lbl:<7s} = {vol[lbl]:6.1f}%")
    R["vol_regime"] = vol
    hist_av = []
    for i in range(250, n, 250):
        hist_av.append(statistics.stdev(rets[i - 250:i]) * math.sqrt(252) * 100)
    cur250 = av(rets, 250)
    pct = sum(1 for x in hist_av if x < cur250) / len(hist_av) * 100
    log(f"    → 近250日年化 {cur250:.1f}%，位于历史滚动250日分布的第 {pct:.0f} 百分位"
        f"（历史中位数 {statistics.median(hist_av):.1f}%，最大 {max(hist_av):.1f}%）")
    R["vol_percentile"] = {"cur250": cur250, "pctile": pct,
                           "hist_median": statistics.median(hist_av), "hist_max": max(hist_av)}
    s20 = statistics.stdev(rets[-20:])  # 全文 σ 口径统一为样本 stdev(n-1)
    log(f"    近20日 1日σ = {s20*100:.2f}% ≈ ${s20*c[-1]:.2f}")
    big = sorted([(abs(r), dates[i + 1], r) for i, r in enumerate(rets) if i >= n - 60])[-12:]
    log("    近 60 交易日最大单日变动:")
    for _, d, r in sorted(big, key=lambda x: -abs(x[2]))[:12]:
        log(f"      {d}  {r*100:+7.2f}%")
    R["recent_shocks"] = [{"date": d, "ret_pct": r * 100}
                          for _, d, r in sorted(big, key=lambda x: -abs(x[2]))[:12]]

    # -------------------------------------------------------- 2. 自相关
    log("\n[2] 日收益自相关（符号决定'收缩系数'该正还是负）")
    ac = {}
    for lbl, seg in [("全样本", rets), ("近10年", rets[-2520:]), ("近2年", rets[-500:]),
                     ("近60日", rets[-60:])]:
        se = 1 / math.sqrt(len(seg))
        row = {}
        for k in (1, 2, 3, 5):
            a = autocorr(seg, k)
            row[k] = {"ac": a, "t": a / se}
        log(f"    {lbl:<7s} lag1 {row[1]['ac']:+.4f}(t={row[1]['t']:+.2f})  "
            f"lag2 {row[2]['ac']:+.4f}(t={row[2]['t']:+.2f})  "
            f"lag3 {row[3]['ac']:+.4f}(t={row[3]['t']:+.2f})  "
            f"lag5 {row[5]['ac']:+.4f}(t={row[5]['t']:+.2f})")
        ac[lbl] = row
    R["autocorr"] = ac

    # ------------------------------------------------- 3. 收缩扫参（核心）
    log("\n[3] p = c_T + k·Δ 的 MAE/RMSE（近 2500 日，基准 = c_T 即随机游走）")

    def sweep(name, fn, ks, window=2500):
        base, X, T = [], [], []
        for j in range(max(30, n - window), n - 1):
            d = fn(j)
            if d is None:
                continue
            base.append(c[j]); X.append(d); T.append(c[j + 1])
        bmae, brmse = mae_rmse(base, T)
        grid = []
        for k in ks:
            m, rr = mae_rmse([b + k * x for b, x in zip(base, X)], T)
            grid.append({"k": k, "mae": m, "rmse": rr,
                         "mae_imp": (bmae - m) / bmae * 100, "rmse_imp": (brmse - rr) / brmse * 100})
        log(f"    [{name}] 基准 MAE=${bmae:.3f} RMSE=${brmse:.3f}  n={len(T)}")
        for g in grid:
            mark = ""
            if g is max(grid, key=lambda x: x["rmse_imp"]):
                mark = "   ← RMSE 最优"
            log(f"       k={g['k']:+.2f}  MAE {g['mae']:.3f} ({g['mae_imp']:+.2f}%)"
                f"   RMSE {g['rmse']:.3f} ({g['rmse_imp']:+.2f}%){mark}")
        br = max(grid, key=lambda x: x["rmse_imp"])
        R.setdefault("sweep", {})[name] = {"base_mae": bmae, "base_rmse": brmse,
                                           "grid": grid, "best_rmse": br}
        return grid
    sweep("Δ=昨日变动", lambda j: c[j] - c[j - 1], [-1.0, -0.6, -0.3, 0.0, 0.3, 0.6, 1.0])
    sweep("Δ=5日净变动", lambda j: c[j] - c[j - 5], [-1.5, -0.8, -0.4, 0.0, 0.4, 0.8])
    sweep("Δ=20日净变动", lambda j: c[j] - c[j - 20], [-0.6, -0.3, 0.0, 0.3, 0.6])
    sweep("Δ=5日均步长(外推)", lambda j: (c[j] - c[j - 5]) / 4, [0.0, 0.5, 1.0, 2.0])

    log("\n[3b] 高波动期单独看（近 250 日 = 更接近初赛环境）")
    def sweep_short(name, fn, ks, window=250):
        base, X, T = [], [], []
        for j in range(max(30, n - window), n - 1):
            d = fn(j)
            if d is None:
                continue
            base.append(c[j]); X.append(d); T.append(c[j + 1])
        bmae, brmse = mae_rmse(base, T)
        out = {}
        for k in ks:
            m, rr = mae_rmse([b + k * x for b, x in zip(base, X)], T)
            out[k] = {"mae": m, "rmse": rr, "rmse_imp": (brmse - rr) / brmse * 100}
        log(f"    [{name}] 基准 MAE=${bmae:.3f} RMSE=${brmse:.3f} n={len(T)} → " +
            "  ".join(f"k={k:+.1f}:{v['rmse_imp']:+.2f}%" for k, v in out.items()))
        R.setdefault("sweep_short", {})[name] = {"base_mae": bmae, "base_rmse": brmse, "grid": out}
    sweep_short("Δ=昨日变动", lambda j: c[j] - c[j - 1], [-1.0, -0.6, -0.3, 0.0, 0.3, 0.6, 1.0])
    sweep_short("Δ=5日净变动", lambda j: c[j] - c[j - 5], [-1.5, -0.8, 0.0, 0.8, 1.5])

    # 细网格：IC=-0.065 意味着理论最优 k≈-0.06，粗网格（±0.3）必然采不到
    log("\n[3c] 细网格：真实可达到的改进率上限")

    def fine(name, fn, window):
        base, X, T = [], [], []
        for j in range(max(30, n - window), n - 1):
            d = fn(j)
            if d is None:
                continue
            base.append(c[j]); X.append(d); T.append(c[j + 1])
        bmae, brmse = mae_rmse(base, T)
        mx = statistics.fmean(X); my = statistics.fmean([t - b for b, t in zip(base, T)])
        cov = sum((x - mx) * ((t - b) - my) for x, (b, t) in zip(X, zip(base, T))) / len(X)
        beta = cov / statistics.pvariance(X)
        grid = []
        for k in [-0.30, -0.20, -0.12, -0.08, -0.06, -0.04, -0.02, 0.0,
                  0.02, 0.04, 0.06, 0.08, 0.12, 0.20, 0.30]:
            m, rr = mae_rmse([b + k * x for b, x in zip(base, X)], T)
            grid.append({"k": k, "mae": m, "rmse": rr,
                         "mae_imp": (bmae - m) / bmae * 100, "rmse_imp": (brmse - rr) / brmse * 100})
        best = max(grid, key=lambda g: g["rmse_imp"])
        log(f"    [{name} n={len(T)}] OLS β={beta:+.4f}  基准 MAE=${bmae:.3f} RMSE=${brmse:.3f}")
        log("      " + "  ".join(f"{g['k']:+.2f}:{g['rmse_imp']:+.2f}%" for g in grid))
        log(f"      → 网格内 RMSE 最优 k={best['k']:+.2f}，改进仅 {best['rmse_imp']:+.2f}%")
        R.setdefault("fine", {})[name] = {"beta": beta, "base_mae": bmae, "base_rmse": brmse,
                                          "grid": grid, "best": best}
    fine("Δ=昨日变动/近10年", lambda j: c[j] - c[j - 1], 2500)
    fine("Δ=昨日变动/近2年", lambda j: c[j] - c[j - 1], 500)
    fine("Δ=昨日变动/近250日", lambda j: c[j] - c[j - 1], 250)
    fine("Δ=2日累计/近10年", lambda j: c[j] - c[j - 2], 2500)
    log("    ⇒ 即使把显著的反转信号用满，RMSE 改进也只有千分之几的量级 ——")
    log("      '价格预测'维度实际是比谁不犯错，而不是比谁模型强。")

    # ---------------------------------------------------- 4. 方向命中率
    log("\n[4] 方向命中率")

    def dstat(name, fn, window=None):
        ok = tot = up = 0
        rng = range(n - window, n - 1) if window else range(30, n - 1)
        for j in rng:
            p = fn(j)
            a = c[j + 1] - c[j]
            if p is None or abs(a) < 1e-12:
                continue
            tot += 1; up += 1 if p > 0 else 0; ok += 1 if (p > 0) == (a > 0) else 0
        log(f"    {name:<26s} 命中 {ok/tot*100:5.2f}%   预测涨占比 {up/tot*100:5.1f}%  (n={tot})")
        return {"hit": ok / tot * 100, "share_up": up / tot * 100, "n": tot}
    R["direction_all"] = {
        "mom1": dstat("动量:涨=昨日涨", lambda j: c[j] - c[j - 1]),
        "rev1": dstat("反转:涨=昨日跌", lambda j: -(c[j] - c[j - 1])),
        "mom5": dstat("5日动量", lambda j: c[j] - c[j - 5]),
        "mom20": dstat("20日动量", lambda j: c[j] - c[j - 20]),
        "always_up": dstat("永远涨（退化基线）", lambda j: 1.0),
    }
    log("    —— 近 250 日（高波动期）——")
    R["direction_recent"] = {
        "mom1": dstat("动量:涨=昨日涨", lambda j: c[j] - c[j - 1], 250),
        "rev1": dstat("反转:涨=昨日跌", lambda j: -(c[j] - c[j - 1]), 250),
        "mom5": dstat("5日动量", lambda j: c[j] - c[j - 5], 250),
        "always_up": dstat("永远涨（退化基线）", lambda j: 1.0, 250)}

    # ------------------------------------------------------ 5. 平类占比
    log("\n[5] '平' 类占比（决定 Macro-F1/MCC 的策略形态）")
    fl = {}
    for lbl, seg in [("近5年", rets[-1250:]), ("近250日", rets[-250:])]:
        for eps in (0.0025, 0.005, 0.01, 0.02):
            u = sum(1 for r in seg if r > eps) / len(seg)
            d = sum(1 for r in seg if r < -eps) / len(seg)
            f = 1 - u - d
            fl[f"{lbl}|ε={eps*100:.2f}%"] = {"up": u, "flat": f, "down": d}
            log(f"    {lbl:<8s} ε={eps*100:>5.2f}%  → 涨 {u*100:4.1f}% 平 {f*100:4.1f}% 跌 {d*100:4.1f}%")
    R["flat_class"] = fl

    # -------------------------------------------- 6. 同构窗口回放
    log("\n[6] 历史同构窗口 10/11→11/07（与初赛周期对齐）")
    ws = []
    for y in range(2010, 2027):
        idx = [i for i, d in enumerate(dates) if f"{y}-10-11" <= d <= f"{y}-11-07"]
        if len(idx) < 8:
            continue
        px = [c[i] for i in idx]
        rr = [px[i] / px[i - 1] - 1 for i in range(1, len(px))]
        eq, peak, mdd = 1.0, 1.0, 0.0
        for x in rr:
            eq *= (1 + x); peak = max(peak, eq); mdd = min(mdd, eq / peak - 1)
        run = mx = 0
        for x in rr:
            run = run + 1 if x < 0 else 0; mx = max(mx, run)
        flips = sum(1 for i in range(1, len(rr)) if rr[i] * rr[i - 1] < 0) / (len(rr) - 1)
        m, rm = mae_rmse(px[:-1], px[1:])
        ws.append({"year": y, "days": len(px), "cum_pct": (px[-1] / px[0] - 1) * 100,
                   "win_days_pct": sum(1 for x in rr if x > 0) / len(rr) * 100,
                   "max_dd_pct": mdd * 100, "max_consec_loss": mx, "flip_pct": flips * 100,
                   "mae_usd": m, "rmse_usd": rm,
                   "annvol_pct": statistics.stdev(rr) * math.sqrt(252) * 100})
    R["oct_windows"] = ws
    log(f"    {'年':>5} {'日':>3} {'区间%':>8} {'阳线%':>6} {'回撤%':>7} {'连亏':>4} {'翻转%':>6} {'MAE$':>7} {'窗口σ%':>8}")
    for w in ws:
        log(f"    {w['year']:>5} {w['days']:>3} {w['cum_pct']:>8.2f} {w['win_days_pct']:>6.1f} "
            f"{w['max_dd_pct']:>7.2f} {w['max_consec_loss']:>4} {w['flip_pct']:>6.1f} "
            f"{w['mae_usd']:>7.2f} {w['annvol_pct']:>8.1f}")
    cr = [w["cum_pct"] for w in ws]; maes = [w["mae_usd"] for w in ws]
    av_ = [w["annvol_pct"] for w in ws]; fp = [w["flip_pct"] for w in ws]
    R["oct_summary"] = {"n": len(ws), "cum_std": statistics.stdev(cr),
                        "cum_absmean": sum(abs(x) for x in cr) / len(cr),
                        "mae_min": min(maes), "mae_max": max(maes), "mae_mean": statistics.fmean(maes),
                        "annvol_min": min(av_), "annvol_max": max(av_), "annvol_med": statistics.median(av_),
                        "flip_mean": statistics.fmean(fp),
                        "consec_worst": max(w["max_consec_loss"] for w in ws),
                        "win_min": min(w["win_days_pct"] for w in ws),
                        "win_max": max(w["win_days_pct"] for w in ws)}
    o = R["oct_summary"]
    log(f"    → 20 天区间涨跌：均值绝对 {o['cum_absmean']:.1f}%、标准差 {o['cum_std']:.1f}% "
        f"⇒ '累计收益率' 主要由行情决定")
    log(f"    → 该窗口年化波动 {o['annvol_min']:.0f}%–{o['annvol_max']:.0f}%（中位 {o['annvol_med']:.0f}%）"
        f"  naive MAE ${o['mae_min']:.2f}–${o['mae_max']:.2f}")
    log(f"    → 日盈亏翻转率均值 {o['flip_mean']:.0f}%（随机持仓天然接近 50%，'盈亏切换频率'要压得住必须靠迟滞）")
    log(f"    → 最惨连亏 {o['consec_worst']} 天；阳线占比 {o['win_min']:.0f}%–{o['win_max']:.0f}%")

    # ------------------------------------------------ 7. 跨市场 IC
    log("\n[7] 特征 → 次日收益 IC（day j 收盘可知，预测 j+1 收益）")
    wdates = sorted(wti)
    vdates = sorted(vix)

    def stepwise(series_map, keys):
        """把外部序列对齐到 brent 日期轴，取 <= 当日 的最后一个值（前向填充）。"""
        out, ptr, prev = [], 0, None
        for d in dates:
            while ptr < len(keys) and keys[ptr] <= d:
                prev = series_map[keys[ptr]]
                ptr += 1
            out.append(prev)
        return out
    W = stepwise(wti, wdates)
    V = stepwise(vix, vdates)

    def ic(name, fn, window=2500):
        xs, ys = [], []
        for j in range(max(30, n - window), n - 2):
            x = fn(j)
            if x is None or not math.isfinite(x):
                continue
            xs.append(x); ys.append(c[j + 1] / c[j] - 1)  # 目标 = day j+1 收益（与注释口径一致；初版曾误写为 c[j+2]/c[j+1]，2026-10-02 勘误）
        if len(xs) < 300:
            return None
        mx, my = statistics.fmean(xs), statistics.fmean(ys)
        cov = sum((a - mx) * (b - my) for a, b in zip(xs, ys)) / len(xs)
        den = statistics.pstdev(xs) * statistics.pstdev(ys)
        rho = cov / den if den else 0.0
        nn = len(xs)
        t = rho * math.sqrt((nn - 2) / max(1e-12, 1 - rho * rho))
        f = "***" if abs(t) > 2.6 else ("**" if abs(t) > 2 else "")
        log(f"    {name:<24s} IC={rho:+.4f} t={t:+.2f} n={nn} {f}")
        return {"ic": rho, "t": t, "n": nn}
    R["ic_all"] = {
        "bz_r1": ic("Brent 1日收益", lambda j: c[j] / c[j - 1] - 1),
        "bz_mom5": ic("Brent 5日动量", lambda j: c[j] / c[j - 5] - 1),
        "bz_mom20": ic("Brent 20日动量", lambda j: c[j] / c[j - 20] - 1),
        "bz_rngpos": ic("20日区间位置", lambda j: (c[j] - min(c[j - 20:j])) / max(1e-9, max(c[j - 20:j]) - min(c[j - 20:j])) - 0.5),
        "bz_vol20": ic("20日波动(水平)", lambda j: statistics.stdev(c[j - 20:j]) / c[j]),
        "bw_spread": ic("Brent−WTI 价差", lambda j: (c[j] - W[j]) / c[j] if W[j] else None),
        "bw_chg": ic("Brent−WTI 价差变动", lambda j: ((c[j] - W[j]) - (c[j - 1] - W[j - 1])) / c[j] if W[j] and W[j - 1] else None),
        "vix_chg1": ic("VIX 1日变化", lambda j: (V[j] / V[j - 1] - 1) if V[j] and V[j - 1] else None),
        "vix_lvl": ic("VIX 水平", lambda j: V[j]),
        "wti_r1": ic("WTI 1日收益", lambda j: (W[j] / W[j - 1] - 1) if W[j] and W[j - 1] else None),
    }
    log("    —— 近 500 日 ——")
    R["ic_recent"] = {
        "bz_r1": ic("Brent 1日收益", lambda j: c[j] / c[j - 1] - 1, 500),
        "bz_mom5": ic("Brent 5日动量", lambda j: c[j] / c[j - 5] - 1, 500),
        "bz_mom20": ic("Brent 20日动量", lambda j: c[j] / c[j - 20] - 1, 500),
        "bw_chg": ic("Brent−WTI 价差变动", lambda j: ((c[j] - W[j]) - (c[j - 1] - W[j - 1])) / c[j] if W[j] and W[j - 1] else None, 500),
        "vix_chg1": ic("VIX 1日变化", lambda j: (V[j] / V[j - 1] - 1) if V[j] and V[j - 1] else None, 500),
    }

    # ---------------------------------- 8. 口径/基差风险（本次最大发现）
    log("\n[8] '哪个 Brent' —— 结算口径的基差风险")
    sp = [(dates[i], c[i] - W[i]) for i in range(n) if W[i]]
    sp_last500 = [v for _, v in sp[-500:]]
    sp_all = [v for _, v in sp]
    log(f"    Brent−WTI 现货价差: 全样本 ${statistics.fmean(sp_all):.2f} | 近500日 "
        f"${statistics.fmean(sp_last500):.2f} (σ ${statistics.stdev(sp_last500):.2f})")
    log(f"    最新 3 个观测: {[ (d, round(v,2)) for d,v in sp[-3:] ]}")
    log(f"    近 20 日价差范围 ${min(v for _,v in sp[-20:]):.2f} ~ ${max(v for _,v in sp[-20:]):.2f}")
    R["basis"] = {"all_mean": statistics.fmean(sp_all), "last500_mean": statistics.fmean(sp_last500),
                  "last500_sd": statistics.stdev(sp_last500),
                  "last20_min": min(v for _, v in sp[-20:]), "last20_max": max(v for _, v in sp[-20:]),
                  "last3": [[d, v] for d, v in sp[-3:]],
                  "yahoo_bz_f_quote_seen_2026_10_02": 99.30,
                  "eia_spot_2026_09_29": c[-1],
                  "implied_confusion_usd": round(c[-1] - 99.30, 2)}
    log(f"    ⚠ 本 session 早先从 Yahoo 看到的 BZ=F 报价 = $99.30，而 EIA 现货 9/29 = ${c[-1]:.2f}"
        f"  → 相差 ${c[-1]-99.30:.2f}（{(c[-1]/99.3-1)*100:.1f}%）")
    log("      两者必有一者不是组委会的结算口径。猜错口径 = 每天固定几十美分到十几美元的系统性偏差，")
    log("      MAE/RMSE 维度直接报废。这条把 docs/02 §4 的 P0 问题优先级再提一档。")

    # ------------------------------------- 9. 仓位定标 + 锚点新鲜度
    log("\n[9] 仓位定标与锚点新鲜度")
    sig20 = statistics.stdev(rets[-20:])
    sig250 = statistics.stdev(rets[-250:])
    for lbl, s in [("近20日", sig20), ("近250日", sig250)]:
        log(f"    {lbl}: 1日99%VaR(正态近似, z=2.33) ≈ {s*2.33*100:.1f}%  "
            f"|pos|=0.3 时单笔 3σ 损失 ≈ {0.3*s*3*100:.1f}%   |pos|=0.1 时 ≈ {0.1*s*3*100:.1f}%")
    R["sizing"] = {"sig20": sig20 * 100, "sig250": sig250 * 100,
                   "loss_pos03_3sigma_pct": 0.3 * sig20 * 3 * 100,
                   "loss_pos01_3sigma_pct": 0.1 * sig20 * 3 * 100}
    # 锚点过期成本：用波动按时间平方根缩放（日内数据不可得，明确标注为估算）
    trading_hours = 22.0  # ICE Brent 近乎 24h 电子盘
    log(f"    锚点过期成本估算（σ ∝ √t，σ_1日={sig250*100:.2f}%，电子盘约 {trading_hours:.0f}h）:")
    st = {}
    for stale_h in (2, 4, 6, 8, 12):
        frac = math.sqrt(stale_h / trading_hours) * sig250
        st[stale_h] = {"pct": frac * 100, "usd": frac * c[-1]}
        log(f"      过期 {stale_h:>2}h → 锚点误差 σ ≈ {frac*100:.2f}% ≈ ${frac*c[-1]:.2f}")
    R["anchor_estimate"] = st
    log("    （日内小时线本次不可得：Yahoo 对本机 IP 限流 429、FRED 响应体被代理截断。")
    log("     待网络条件允许时用交易所日内数据实测替换该估算。）")

    with open(os.path.join(ROOT, "data", "measured.json"), "w") as f:
        json.dump(R, f, ensure_ascii=False, indent=1, default=lambda o: None)
    log("\n→ data/measured.json 已写出")
    return 0


if __name__ == "__main__":
    sys.exit(main())
