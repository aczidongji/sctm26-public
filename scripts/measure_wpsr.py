#!/usr/bin/env python3
"""2026 四川统计建模竞赛 · WPSR 周度基本面 + 官方现货核对（第三轮实测）。

两件待办一次做掉:
  A. docs/03 §13.5 把 F6 判成"镜像近端数据可能有问题"。现在拿到 EIA 官方
     RBRTE/RWTC 日现货全历史, 直接逐日比对镜像 -> 判定是数据错误还是真实口径。
  B. docs/02 §5.2 说基本面(WPSR 库存)"最有真实预测力的一族"、docs/03 §10 说它
     "⏳ 需 API key"。key 其实不需要(dnav 已入库), 这里第一次把它在
     真目标(期货收盘)上跑 IC + 事件研究。

口径纪律:
  - WPSR 覆盖"周五截止"的库存, 发布时间周三 10:30 ET(=数据日 +5 天)。
    PIT 对齐: 发布日 R 取"数据日+5 之后的第一个期货交易日"; 期望值只用 R 之前的年份。
  - 期货 = BZ=F/CL=F 未复权连续合约(Yahoo), 现货 = EIA 官方 RBRTE/RWTC。

用法: python3 scripts/measure_wpsr.py      # 输出可重定向到 data/measure_wpsr.log
"""
import csv
import datetime as dt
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


def load(path, cols=None):
    out = {}
    with open(path) as f:
        rd = csv.DictReader(f)
        keys = rd.fieldnames
        for row in rd:
            d = row[keys[0]]
            rec = {}
            for k in (cols if cols is not None else keys[1:]):
                v = (row.get(k) or "").strip()
                if v:
                    try:
                        rec[k] = float(v)
                    except ValueError:
                        pass
            if rec:
                out[d] = rec
    return out, keys


def pearson(xs, ys):
    n = len(xs)
    if n < 30:
        return None
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    cov = sum((a - mx) * (b - my) for a, b in zip(xs, ys)) / n
    sx, sy = statistics.pstdev(xs), statistics.pstdev(ys)
    if not sx or not sy:
        return None
    rho = cov / (sx * sy)
    t = rho * math.sqrt((n - 2) / max(1e-12, 1 - rho * rho))
    return rho, t, n


def next_td(day, tds):
    """day(YYYY-MM-DD) 当日或之后的第一个交易日; 若超出序列覆盖范围(如期货 2007 年才开始)
    或需要顺延 >10 天(说明是历史外的伪对齐), 返回 None —— 否则会把 1982 年的库存
    事件全部压到期货首日, 制造假的样本内均值。"""
    import bisect
    i = bisect.bisect_left(tds, day)
    if i >= len(tds):
        return None
    a = dt.date.fromisoformat(tds[i])
    b = dt.date.fromisoformat(day)
    if (a - b).days > 10:
        return None
    return i


def release_of(data_day):
    """WPSR 覆盖周五截止的数据, 周三 10:30 ET 发布 = 数据日 + 5 天。"""
    y, m, d = map(int, data_day.split("-"))
    return (dt.date(y, m, d) + dt.timedelta(days=5)).isoformat()


def main():
    log("=" * 80)
    log(f"WPSR 基本面 + 官方现货核对  {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())}")
    log("=" * 80)

    bz, _ = load(os.path.join(RAW, "BZ_F_daily_max.csv"), cols=["Close"])
    cl, _ = load(os.path.join(RAW, "CL_F_daily_max.csv"), cols=["Close"])
    spot, _ = load(os.path.join(RAW, "eia_official_spot_daily.csv"))
    mirror_b, _ = load(os.path.join(RAW, "eia_brent_daily.csv"), cols=["Price"])
    mirror_w, _ = load(os.path.join(RAW, "eia_wti_daily.csv"), cols=["Price"])
    stk, _ = load(os.path.join(RAW, "eia_wpsr_weekly_stocks.csv"))

    fd = sorted(spot)
    fut_dates = sorted(bz)
    fc = [bz[d]["Close"] for d in fut_dates]

    # ---------------------------------------------------------------- A. 镜像核对
    log("\n[A] 镜像(GitHub ODC) vs EIA 官方 RBRTE/RWTC —— F6 的裁决")
    R["mirror_check"] = {}
    for lbl, mir, key in (("Brent", mirror_b, "RBRTE"), ("WTI", mirror_w, "RWTC")):
        pairs = [(d, mir[d]["Price"], spot[d][key]) for d in fd
                 if d in mir and key in spot[d]]
        if not pairs:
            log(f"    {lbl}: 无可比行")
            continue
        dif = [m - o for _, m, o in pairs]
        exact = sum(1 for x in dif if abs(x) < 0.005)
        big = [(d, round(m, 2), round(o, 2)) for (d, m, o), x in zip(pairs, dif)
               if abs(x) >= 0.005][:12]
        log(f"    {lbl}: 可比 {len(pairs)} 行({pairs[0][0]}→{pairs[-1][0]})  "
            f"逐位一致 {exact} ({exact/len(pairs)*100:.1f}%)  max|diff| {max(abs(x) for x in dif):.4f}")
        if big:
            log(f"      不一致样本(镜像, 官方): {big[:6]}")
        recent = [(d, m, o) for (d, m, o) in pairs if d >= "2026-01-01"]
        if recent:
            rd = [m - o for _, m, o in recent]
            log(f"      2026 年以来 {len(recent)} 行: 一致 {sum(1 for x in rd if abs(x)<0.005)}, "
                f"max|diff| {max(abs(x) for x in rd):.4f}")
        R["mirror_check"][lbl.lower()] = {
            "n": len(pairs), "exact_pct": exact / len(pairs) * 100,
            "max_abs_diff": max(abs(x) for x in dif), "mismatch_examples": big[:8],
            "last_common_date": pairs[-1][0], "official_last": spot[fd[-1]].get(key)}

    # 官方现货口径下的 WTI 单日跳变（§13.5 说的"历史上不存在 >5pp 背离"到底是真是假）
    log("\n    官方日现货 vs 期货的单日变动背离（同一日, 两个口径）")
    sus = []
    for i in range(1, len(fd)):
        d, p = fd[i], fd[i - 1]
        if "RWTC" in spot[d] and "RWTC" in spot[p] and d in cl and p in cl:
            ds = spot[d]["RWTC"] / spot[p]["RWTC"] - 1
            dfu = cl[d]["Close"] / cl[p]["Close"] - 1
            if abs(ds - dfu) > 0.05:
                sus.append((d, ds * 100, dfu * 100))
    log(f"      WTI 官方现货 vs CL=F 单日背离>5pp 的天数: {len(sus)} / "
        f"{len([1 for i in range(1,len(fd)) if 'RWTC' in spot[fd[i]] and 'RWTC' in spot[fd[i-1]] and fd[i] in cl and fd[i-1] in cl])}"
        f"  （占 {len(sus)/max(1,len(fd)):.1%} 的全部交易日）")
    for d, a, b in sus[-6:]:
        log(f"        {d}  官方现货 {a:+.1f}%  vs CL=F {b:+.1f}%")
    R["spot_vs_fut_divergence"] = {"n_days_gt5pp": len(sus), "examples": [[d, round(a,1), round(b,1)] for d, a, b in sus]}

    # ---------------------------------------------------------------- 0. 长历史波动
    log("\n[B] 期货口径长历史波动（替换 §13.4 用镜像分布估的百分位）")
    rets = [fc[i] / fc[i - 1] - 1 for i in range(1, len(fc))]
    ann = [statistics.stdev(rets[i - 250:i]) * math.sqrt(252) * 100 for i in range(250, len(rets))]
    cur = ann[-1]
    pct = sum(1 for x in ann if x < cur) / len(ann) * 100
    log(f"    BZ=F {fut_dates[0]}→{fut_dates[-1]}  n={len(fc)}  "
        f"当前近250日年化波动 {cur:.1f}% → 在本序列 {len(ann)} 个滚动窗口中排第 {pct:.0f} 百分位")
    log(f"    分布: 中位 {statistics.median(ann):.1f}%  p90 {sorted(ann)[int(.9*len(ann))]:.1f}%  max {max(ann):.1f}%")
    v20 = statistics.stdev(rets[-20:]) * math.sqrt(252) * 100
    log(f"    近20日年化 {v20:.1f}%  近250日 {cur:.1f}%")
    R["futures_long_vol"] = {"first": fut_dates[0], "last": fut_dates[-1], "n": len(fc),
                             "ann250_cur": cur, "percentile": pct,
                             "median": statistics.median(ann), "p90": sorted(ann)[int(.9*len(ann))],
                             "max": max(ann), "ann20": v20}

    # ---------------------------------------------------------------- C. WPSR surprise
    log("\n[C] WPSR 周度库存 surprise 在期货真目标上的 IC")
    log("    定义: Δ=log(x_t/x_{t-1}); 期望=发布日前 8 年同周(ISO week)Δ 的中位数; z=(Δ-期望)/σ_前8年")
    SK = {"WCESTUS1": "原油库存(排除SPR)", "WGFSTUS1": "成品汽油", "WDISTUS1": "馏分油",
          "WKJSTUS1": "航煤", "WTTSTUS1": "石油总量"}

    def iso(dstr):
        y, m, dd = map(int, dstr.split("-"))
        return dt.date(y, m, dd).isocalendar()[1]

    def build(key, src=None):
        src = src or stk
        pts = [(d, src[d][key]) for d in sorted(src) if key in src[d]]
        out = {}
        for i in range(1, len(pts)):
            d, x = pts[i]
            dp, xp = pts[i - 1][0], pts[i - 1][1]
            if x <= 0 or xp <= 0:
                continue
            delta = math.log(x / xp)
            hist = [rec["delta"] for (dd, rec) in out.items()
                    if iso(dd) == iso(d) and int(dd[:4]) < int(d[:4])][-8:]
            if len(hist) >= 4:
                exp = statistics.median(hist)
                sd_ = statistics.pstdev(hist) if len(hist) > 1 else 0.0
                z = (delta - exp) / sd_ if sd_ and sd_ > 1e-9 else None
            else:
                exp, z = 0.0, None
            out[d] = {"delta": delta, "exp": exp, "z": z}
        return out

    def ic_at(events, tgt, horizons=(0, 1, 5)):
        res = {}
        for h in horizons:
            xs, ys = [], []
            for d, e in events.items():
                z = e.get("z")
                if z is None:
                    continue
                rel = next_td(d, fut_dates)          # 发布日 = 数据日+5 后的首个交易日
                if rel is None or rel + h >= len(fc):
                    continue
                if rel == 0:
                    continue
                base = fc[rel - 1] if h == 0 else fc[rel]
                y = fc[rel + h] / base - 1
                xs.append(z); ys.append(y)
            r = pearson(xs, ys)
            if r:
                res[h] = r
                star = "" if abs(r[1]) < 2 else ("**" if abs(r[1]) < 3 else "***")
                log(f"      h={h:<2d} IC={r[0]:+.4f} t={r[1]:+.2f} n={r[2]}{star}")
            else:
                log(f"      h={h:<2d} 样本不足")
        return res

    R["wpsr_ic"] = {}
    ev_all = {}
    for key, lbl in SK.items():
        ev_raw = build(key)
        # 事件日期 = 发布日(数据日 +5 天) 对应的期货交易日字符串
        ev = {}
        for d, e in ev_raw.items():
            rel = next_td(release_of(d), fut_dates)
            if rel is not None:
                ev[fut_dates[rel]] = e
        ev_all[key] = ev
        log(f"\n    [{lbl} {key}] 事件数(有 z) {sum(1 for e in ev.values() if e['z'] is not None)}"
            f" / {len(ev)}")
        R["wpsr_ic"][key] = {"label": lbl, "n_events": len(ev),
                             "horizons": {str(h): v for h, v in ic_at(ev, fc).items()}}

    # 子样本稳定性 + 分档（只做原油库存, 它是 headline）
    log("\n    子样本稳定性（BZ=F 前半 2007–2016 / 后半 2016–2026, 目标 = 发布日次日收益 h=1）")
    ev = ev_all["WCESTUS1"]
    for lbl, lo, hi in (("2007–2016", "2007", "2016"), ("2016–2026", "2016", "2027")):
        sub = {d: e for d, e in ev.items() if lo <= d[:4] < hi}
        r = ic_at(sub, fc, horizons=(1,))
        R.setdefault("wpsr_ic_stability", {})[lbl] = {str(h): v for h, v in r.items()}
    log("    按 surprise 分档的 T+1 收益（发布日收盘→次日收盘, 单位 %）")
    buck = {"z<-1.0": [], "-1.0~0": [], "0~1.0": [], "z>1.0": []}
    for d, e in ev.items():
        if e["z"] is None:
            continue
        j = fut_dates.index(d)
        if j + 1 >= len(fc):
            continue
        y = fc[j + 1] / fc[j] - 1
        z = e["z"]
        k = "z<-1.0" if z < -1 else ("-1.0~0" if z < 0 else ("0~1.0" if z < 1 else "z>1.0"))
        buck[k].append(y)
    allt = [fc[j + 1] / fc[j] - 1 for j in range(1, len(fc) - 1)]
    mu_all = statistics.fmean(allt)
    for k, v in buck.items():
        if len(v) < 15:
            continue
        se = statistics.stdev(v) / math.sqrt(len(v))
        log(f"      {k:<7s} n={len(v):4d}  均值 {statistics.fmean(v)*100:+.2f}%  "
            f"减全样本基准 {mu_all*100:+.2f}% → {(statistics.fmean(v)-mu_all)*100:+.2f}%"
            f"  (se {se*100:.2f}%, t={(statistics.fmean(v)-mu_all)/se:+.2f})")
    R["wpsr_bucket"] = {k: {"n": len(v), "mean_pct": statistics.fmean(v) * 100,
                            "excess_pct": (statistics.fmean(v) - mu_all) * 100,
                            "t": (statistics.fmean(v) - mu_all) / (statistics.stdev(v)/math.sqrt(len(v)))}
                        for k, v in buck.items() if len(v) >= 15}

    # ---------------------------------------------------------------- D. 事件研究
    log("\n[D] 发布日事件研究（周三 WPSR vs 其它交易日, 期货口径）")
    rel_set = set()
    for key in SK:
        for d in build(key):
            rel = next_td(release_of(d), fut_dates)
            if rel is not None:
                rel_set.add(rel)
    day_ret = {i: fc[i] / fc[i - 1] - 1 for i in range(1, len(fc))}
    ev_r = [day_ret[i] for i in rel_set if i in day_ret]
    ot_r = [v for i, v in day_ret.items() if i not in rel_set]
    if ev_r and ot_r:
        s_ev = statistics.stdev(ev_r); s_ot = statistics.stdev(ot_r)
        log(f"    发布日 n={len(ev_r)}  |r| 均值 {statistics.fmean(abs(x) for x in ev_r)*100:.2f}%"
            f"  σ {s_ev*100:.2f}%   非发布日 n={len(ot_r)} |r| {statistics.fmean(abs(x) for x in ot_r)*100:.2f}%  σ {s_ot*100:.2f}%")
        log(f"    → 发布日波动倍数 {s_ev/s_ot:.2f}x（仓位在发布日应主动降, 不是升）")
        # 方向: 库存增加 => 利空? 用 z 的符号分组看次日期望收益(减去全样本漂移基准)
        mu = statistics.fmean([fc[i + 1] / fc[i] - 1 for i in range(len(fc) - 1)])
        grp = {"draw(去库存)": [], "build(累库)": []}
        for key in ("WCESTUS1",):
            for d, e in build(key).items():
                if e["z"] is None:
                    continue
                rel = next_td(release_of(d), fut_dates)
                if rel is None or rel + 1 >= len(fc):
                    continue
                grp["build(累库)" if e["z"] > 0 else "draw(去库存)"].append(
                    fc[rel + 1] / fc[rel] - 1)
        for k, v in grp.items():
            if len(v) > 10:
                d_ = [x - mu for x in v]
                se = statistics.stdev(d_) / math.sqrt(len(d_))
                log(f"    原油库存 {k:<14s} n={len(v):3d}  T+1 收益均值 {statistics.fmean(v)*100:+.2f}%"
                    f"  减基准 {statistics.fmean(d_)*100:+.2f}%  (t={statistics.fmean(d_)/se:+.2f})")
        R["event_study"] = {"release_days": len(ev_r), "sigma_release": s_ev * 100,
                            "sigma_other": s_ot * 100, "ratio": s_ev / s_ot,
                            "baseline_mean_pct": mu * 100,
                            "groups": {k: {"n": len(v), "mean_pct": statistics.fmean(v) * 100,
                                           "excess_pct": (statistics.fmean(v) - mu) * 100,
                                           "t": (statistics.fmean(v) - mu) /
                                                (statistics.stdev([x - mu for x in v]) / math.sqrt(len(v)))}
                                       for k, v in grp.items() if len(v) > 10}}

    # ---------------------------------------------------------------- E. 期现基差(官方口径)
    log("\n[E] 官方现货 vs 期货: 基差水平与新鲜度")
    pairs = [(d, spot[d]["RBRTE"], bz[d]["Close"]) for d in fd if d in bz and "RBRTE" in spot[d]]
    if pairs:
        b = [o - f for _, o, f in pairs]
        log(f"    RBRTE − BZ=F: 全历史({pairs[0][0]}→{pairs[-1][0]}) 均值 {statistics.fmean(b):+.2f}"
            f"  近250日 {statistics.fmean(b[-250:]):+.2f}  近20日 {statistics.fmean(b[-20:]):+.2f}")
        log(f"    极值: max {max(b):+.2f} / min {min(b):+.2f}"
            f"   → 用现货镜像当锚点的过期成本不可忽略(见 docs/02 §3.5)")
        R["basis_official"] = {"mean_all": statistics.fmean(b), "mean_250": statistics.fmean(b[-250:]),
                               "mean_20": statistics.fmean(b[-20:]), "max": max(b), "min": min(b),
                               "n": len(pairs), "last": list(pairs[-1])}

    with open(os.path.join(ROOT, "data", "measured.json")) as f:
        M = json.load(f)
    M["wpsr"] = R
    with open(os.path.join(ROOT, "data", "measured.json"), "w") as f:
        json.dump(M, f, ensure_ascii=False, indent=1, default=lambda o: None)
    log("\n→ data/measured.json 的 wpsr 键已更新")
    return 0


if __name__ == "__main__":
    sys.exit(main())
