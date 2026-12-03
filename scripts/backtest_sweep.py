#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""同构窗口回测 + 参数扫描（docs/02 §5.5 的执行体）。

两个结构性简化（省掉几万倍算力，且可验证）：
  1) **可分解**：价格/方向指标只依赖 (信号权重, ε, 标签模式, k, 锚点滞后)；
     策略/风险指标只依赖 (信号权重, cap, 迟滞, 最小仓, σ目标, 成本)。
     公共变量只有信号 → 扫两张表，综合分 = A 部分 + B 部分（维度权重天然可加）。
  2) 联合排名在扁平数组上做（每维只存一个 [0,1] 均值），不对每个组合重算指标。

锚点滞后 lag 是第一个自变量，也是实测里量级最大的杠杆：
  lag=0 = 截止前最后一刻拿到 T 日结算（§3.2 的"刷新锚点"，需组委会确认截止时刻）；
  lag>0 = 提交早于结算 → 锚点过期，且**信号同步过期**（用 s[j−lag]，否则就是泄漏）。

输出：data/scorer_sweep.log（人读）+ data/measured.json["scorer"]（报告引用）。
"""
import argparse
import datetime as dt
import json
import math
import os
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pitlib import load, to_date                                    # noqa: E402
from scorer import (WEIGHT_PROFILES, dim_mean, direction_metrics, mean_or,     # noqa: E402
                    normalized_scores, risk_metrics, score_records, strategy_metrics)

DATA = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data"))
OUT_JSON = os.path.join(DATA, "measured.json")
LOG = os.path.join(DATA, "scorer_sweep.log")

POS_SLOPE = 0.5           # pos = cap·tanh(0.5·s)，cap 是唯一的规模旋钮
SIGMA_TARGET = 0.02       # 目标日波动（近 20 日 σ 的量级，docs/03 §14.2）
SIGMA_FLOOR = 0.25        # 只给"高波动缩小"兜底：缩放因子 min(1, max(FLOOR, TARGET/σ)) 恒 ≤1，
                          # 低波动时恒等于 1 ⇒ 不存在"放大 4 倍"（10/16 审计更正了旧注释）
J0 = 25                   # 前 25 个交易日留给动量/EWMA 预热

FULL_GRID = {
    "a_w": [0.0, 0.5, 1.0], "gate": [0.0, 1.0, 1.5], "a_m": [0.0, 0.5, 1.0],
    "a_d": [0.0, 1.0], "eps": [0.0025, 0.005, 0.01], "lm": ["pred", "rank"],
    "k": [0.0, 0.3], "lag": [0, 1, 2],
    "cap": [0.05, 0.10, 0.15, 0.25, 0.40], "hyst": [0.0, 0.5, 1.0],
    "minpos": [0.0, 0.02], "voltgt": [True, False], "cost_bps": [0.0, 2.0],
}
QUICK_GRID = {
    "a_w": [0.0, 1.0], "gate": [0.0, 1.0], "a_m": [0.0, 1.0], "a_d": [0.0, 1.0],
    "eps": [0.005], "lm": ["pred", "rank"], "k": [0.0, 0.3], "lag": [0, 1],
    "cap": [0.10, 0.25], "hyst": [0.0, 0.5], "minpos": [0.0, 0.02],
    "voltgt": [True, False], "cost_bps": [0.0],
}
PROFILES = list(WEIGHT_PROFILES)
A_KEYS = ("accuracy", "macro_f1", "micro_f1", "weighted_f1", "weighted_recall", "mcc",
          "mae", "rmse", "mae_improve", "rmse_improve", "base_mae", "base_rmse")
B_KEYS = ("cum_return", "win_rate", "max_losing_streak", "max_drawdown", "ret_vol",
          "switch_freq", "normal_share", "active_days")


class L:
    def __init__(self, path):
        self.lines = []
        self.path = path

    def __call__(self, s=""):
        print(s)
        self.lines.append(str(s))

    def flush(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("\n".join(self.lines) + "\n")


def sig_name(vp):
    return "w%.1f/g%.1f m%.1f d%.0f/%s" % (vp["a_w"], vp["gate"], vp["a_m"], vp["a_d"],
                                           vp["series"][:3])


# ------------------------------------------------------------------ PIT 原料
def build_primitives(D, series_list):
    """逐决策日可用的 z（含 14 天过期守卫）、归一化 20 日动量、EWMA σ。"""
    fut = D.fut
    n = fut.n
    ztab = {}
    for key in series_list:
        w = D.wpsr.get(key)
        arr = [None] * n
        if w is None:
            continue
        rel = sorted((w.avail_idx(k), w.events[k][2], w.events[k][1])
                     for k in range(len(w.events)) if w.avail_idx(k) >= 0)
        p = 0
        cur = None
        for j in range(n):
            while p < len(rel) and rel[p][0] <= j:
                cur = rel[p]
                p += 1
            if cur is None:
                continue
            if (to_date(fut.dates[j]) - to_date(fut.dates[cur[0]])).days > 14:
                continue                     # 过期：已经不是"这周的库存"
            arr[j] = cur[1]
        ztab[key] = arr
    return {"z": ztab, "mom": D.norm_by_trailing(D.mom(20)), "sigma": D.sigma}


def make_signal(prim, vp, n):
    """s = a_w·g(z) + a_m·动量̂ + a_d·漂移；g(z)=max(0,z−gate)（右尾门槛，§14.4）。"""
    z = prim["z"].get(vp["series"], [None] * n) if vp["a_w"] else [None] * n
    mom = prim["mom"]
    s = [0.0] * n
    cover = 0
    for j in range(n):
        v = 0.0
        if vp["a_w"]:
            zz = z[j]
            if zz is not None:
                v += vp["a_w"] * (max(0.0, zz - vp["gate"]) if vp["gate"] > 0 else zz)
                cover += 1
        if vp["a_m"] and mom[j] is not None:
            v += vp["a_m"] * mom[j]
        if vp["a_d"]:
            v += vp["a_d"]
        s[j] = v
    return s, cover / n


def shift(s, lag):
    """锚点滞后 → 信号同步退回 lag 天（保持 PIT）。"""
    if lag == 0:
        return s
    return [None] * lag + list(s[:len(s) - lag])


def true_class(r, eps):
    return 1 if r > eps else (-1 if r < -eps else 0)


# ------------------------------------------------------------------ 仓位路径
def positions_path(s, cap, hyst, minpos, voltgt, cost_bps, sigma, fut):
    n = len(s)
    pos = [0.0] * n
    prev = 0.0
    for j in range(J0, n):
        raw = cap * math.tanh(POS_SLOPE * s[j])
        if voltgt and sigma[j]:
            raw *= min(1.0, max(SIGMA_FLOOR, SIGMA_TARGET / sigma[j]))
        if hyst > 0 and prev != 0.0 and raw * prev < 0 and abs(raw) < hyst * abs(prev):
            raw = prev                       # 反向但幅度不足 → 不动（压切换频率）
        if minpos > 0 and abs(raw) < minpos:
            ref = prev if prev != 0.0 else 1.0
            raw = minpos * (1.0 if ref > 0 else -1.0)
        pos[j] = raw
        prev = raw
    pnl = [0.0] * n
    for j in range(J0, n - 1):
        r = fut.close[j + 1] / fut.close[j] - 1.0
        pnl[j] = pos[j] * r - cost_bps * 1e-4 * abs(pos[j] - pos[j - 1])
    return pos, pnl


def agg_B(ws):
    """逐窗指标 -> 跨窗均值 + 累计收益分布（运气诊断）。"""
    agg = {kk: mean_or(ws, kk) for kk in B_KEYS}
    cr = [w["cum_return"] for w in ws]
    agg["cum_return_median"] = statistics.median(cr)
    agg["cum_return_min"] = min(cr)
    agg["cum_return_max"] = max(cr)
    agg["cum_return_stdev"] = (statistics.stdev(cr) if len(cr) > 1 else 0.0)
    agg["n_windows"] = len(ws)
    return agg


def score_B_window(days, pos, pnl):
    pr = [pnl[j] for j in days]
    if len(pr) < 10:
        return None
    m = strategy_metrics(pr)
    m.update(risk_metrics(pr, [pos[j] for j in days], [True] * len(pr)))
    return m


def dim_part(agg, dims):
    """把某组维度的归一化均值合成"该维度块对综合分的贡献"（按权重方案分别算）。"""
    ns = normalized_scores(agg)
    return {p: sum(w[d] * dim_mean(ns, d) for d in dims if d in w)
            for p, w in WEIGHT_PROFILES.items()}


def enumerate_variants(grid, series):
    out, seen = [], set()
    for a_w in grid["a_w"]:
        for gate in (grid["gate"] if a_w else [0.0]):
            for a_m in grid["a_m"]:
                for a_d in grid["a_d"]:
                    key = (a_w, gate if a_w else None, a_m, a_d)
                    if key in seen:
                        continue
                    seen.add(key)
                    out.append({"a_w": a_w, "gate": gate, "series": series,
                                "a_m": a_m, "a_d": a_d})
    return out


# ------------------------------------------------------------------ A 表
def sweep_A(fut, prim, variants, grid, windows, n):
    A = []
    need_rank = "rank" in grid["lm"]
    for vp in variants:
        s, cover = make_signal(prim, vp, n)
        for lag in grid["lag"]:
            s_eff = shift(s, lag)
            for eps in grid["eps"]:
                cls = [None] * n
                for j in range(J0, n - 1):
                    cls[j] = true_class(fut.close[j + 1] / fut.close[j] - 1.0, eps)
                cuts = fut.rolling_rank_cuts(s_eff, cls) if need_rank else (None, None)
                for lm in grid["lm"]:
                    for k in grid["k"]:
                        price = [None] * n
                        pcls = [None] * n
                        for j in range(J0, n - 1):
                            if s_eff[j] is None or prim["sigma"][j] is None:
                                continue
                            chg = k * s_eff[j] * prim["sigma"][j]
                            price[j] = fut.close[j - lag] * (1.0 + chg)
                            if lm == "pred" or cuts[0][j] is None:
                                pcls[j] = 1 if chg > eps else (-1 if chg < -eps else 0)
                            else:
                                lo, hi = cuts[0][j], cuts[1][j]
                                pcls[j] = 1 if s_eff[j] > hi else (-1 if s_eff[j] < lo else 0)
                        ws = []
                        for tag, days in windows:
                            recs = [{"true_cls": cls[j], "pred_cls": pcls[j],
                                     "pred_price": price[j], "settle": fut.close[j + 1],
                                     "prev_close": fut.close[j], "position": 0.0,
                                     "pos_ret": 0.0, "valid": True}
                                    for j in days
                                    if price[j] is not None and pcls[j] is not None
                                    and cls[j] is not None]
                            if len(recs) >= 10:
                                ws.append(score_records(recs))
                        if not ws:
                            continue
                        agg = {kk: mean_or(ws, kk) for kk in A_KEYS}
                        agg["n_windows"] = len(ws)
                        A.append({"vp": vp, "lag": lag, "eps": eps, "lm": lm, "k": k,
                                  "cover": cover, "agg": agg})
    return A


# ------------------------------------------------------------------ B 表
def sweep_B(fut, prim, variants, grid, windows, n, dayset):
    B = []
    for vp in variants:
        s, cover = make_signal(prim, vp, n)
        for cap in grid["cap"]:
            for hyst in grid["hyst"]:
                for minpos in grid["minpos"]:
                    for vt in grid["voltgt"]:
                        for cost in grid["cost_bps"]:
                            pos, pnl = positions_path(s, cap, hyst, minpos, vt, cost,
                                                      prim["sigma"], fut)
                            ws = [m for m in (score_B_window([d for d in days if d in dayset],
                                                             pos, pnl)
                                              for tag, days in windows) if m]
                            if not ws:
                                continue
                            agg = agg_B(ws)
                            agg["avg_abs_pos"] = statistics.fmean(
                                [abs(pos[j]) for j in range(J0, n - 1)])
                            B.append({"vp": vp, "cap": cap, "hyst": hyst, "minpos": minpos,
                                      "voltgt": vt, "cost": cost, "agg": agg})
    return B


# ------------------------------------------------------------------ 主流程
def eps_profile(fut, windows, dayset, eps_list):
    """每个 ε 下的已实现类别分布 + "只报多数类"的正确率（= 退化预测的天花板）。

    这是 §3.1 的关键输入：平类占比决定了 Macro-F1 的上限，也决定了
    "永远涨/永远平"这类退化提交在 Accuracy 上能白拿多少分。
    """
    oct_days = [d for _, ds in windows for d in ds if d + 1 < fut.n]
    all_days = [d for d in sorted(dayset) if d + 1 < fut.n]
    rows = []
    for eps in eps_list:
        for tag, arr in (("10月窗口", oct_days), ("全历史", all_days)):
            cls = [true_class(fut.close[j + 1] / fut.close[j] - 1.0, eps) for j in arr]
            m = float(len(cls))
            up = sum(1 for c in cls if c > 0) / m
            fl = sum(1 for c in cls if c == 0) / m
            dn = sum(1 for c in cls if c < 0) / m
            rows.append({"eps": eps, "sample": tag, "n": int(m), "up": up, "flat": fl,
                         "down": dn, "majority_acc": max(up, fl, dn)})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--y0", type=int, default=2007)
    ap.add_argument("--y1", type=int, default=2025)
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--series", default="WTTSTUS1")
    args = ap.parse_args()
    grid = dict(FULL_GRID)
    if args.quick:
        grid.update(QUICK_GRID)
    log = L(LOG)
    t0 = time.time()

    D = load(wpsr_series=("WTTSTUS1", "WCESTUS1", "WDISTUS1", "WGFSTUS1", "WKJSTUS1"))
    fut = D.fut
    probs, gaps, bad = fut.integrity()
    log("== 自建打分器 + 同构窗口回测（%s / 主库存序列 %s）=="
        % ("QUICK" if args.quick else "FULL", args.series))
    log("数据 %s n=%d (%s→%s) | 完整性: 重复或周末=%d 断档>4d=%d 其中未登记大洞=%s"
        % (fut.name, fut.n, fut.dates[0], fut.dates[-1], len(probs), len(gaps),
           [g for g in bad if g[2] > 17]))
    for p in probs[:5]:
        log("   !! " + p)
    if any(g[2] > 17 for g in bad):
        log("!! 出现未登记的 >17 日断档 → 先修数据再回测")
        log.flush()
        return 2

    windows = D.calendar_window(args.y0, args.y1)
    log("主回测 = %d 个同构窗口（每年 10-11→11-07 的交易日，窗长 %s，共 %d 个提交日）"
        % (len(windows), sorted({len(i) for _, i in windows}),
           sum(len(i) for _, i in windows)))

    prim = build_primitives(D, list(D.wpsr.keys()))
    n = fut.n
    dayset = {j for j in range(J0, n - 1) if prim["sigma"][j] is not None}
    windows = [(t, [d for d in days if d in dayset]) for t, days in windows]

    eprof = eps_profile(fut, windows, dayset, grid["eps"])
    log("\n### 已实现类别分布（决定方向维度的天花板）")
    for r in eprof:
        miss = sum(1 for sh in (r["up"], r["flat"], r["down"]) if sh < 0.01)
        log("   ε=%-7s %-8s n=%-5d 涨 %4.1f%% 平 %4.1f%% 跌 %4.1f%% → 只报多数类的 Accuracy"
            " = %.3f；若某类几乎不出现则 Macro-F1 上限 = %.3f"
            % (r["eps"], r["sample"], r["n"], r["up"] * 100, r["flat"] * 100,
               r["down"] * 100, r["majority_acc"], (3 - miss) / 3.0))

    variants = enumerate_variants(grid, args.series)
    na = (len(grid["lag"]) * len(grid["eps"]) * len(grid["lm"]) * len(grid["k"]))
    nb = (len(grid["cap"]) * len(grid["hyst"]) * len(grid["minpos"]) * len(grid["voltgt"])
          * len(grid["cost_bps"]))
    log("信号变体 %d | A %d 行 | B %d 行 | 联合配置 %d"
        % (len(variants), len(variants) * na, len(variants) * nb, len(variants) * na * nb))

    A = sweep_A(fut, prim, variants, grid, windows, n)
    log("A 表 %d 行（%.0fs）" % (len(A), time.time() - t0))
    B = sweep_B(fut, prim, variants, grid, windows, n, dayset)
    log("B 表 %d 行（%.0fs）" % (len(B), time.time() - t0))

    for r in A:
        r["cA"] = dim_part(r["agg"], ("direction", "price"))
    for r in B:
        r["cB"] = dim_part(r["agg"], ("strategy", "risk"))
    vk = lambda vp: (vp["a_w"], vp["gate"], vp["a_m"], vp["a_d"], vp["series"])  # noqa: E731
    a_by, b_by = {}, {}
    for i, r in enumerate(A):
        a_by.setdefault(vk(r["vp"]), []).append(i)
    for i, r in enumerate(B):
        b_by.setdefault(vk(r["vp"]), []).append(i)

    flat = {p: [] for p in PROFILES}
    for v, ai in a_by.items():
        bi = b_by.get(v)
        if not bi:
            continue
        for i in ai:
            ca = A[i]["cA"]
            for j in bi:
                cb = B[j]["cB"]
                for p in PROFILES:
                    flat[p].append((ca[p] + cb[p], i, j))
    total = len(flat[PROFILES[0]])
    log("联合配置 = %d（%.0fs）" % (total, time.time() - t0))

    ranks, tops = {}, {}
    for p in PROFILES:
        lst = sorted(flat[p], key=lambda t: -t[0])
        for rk, (sc, i, j) in enumerate(lst):
            ranks.setdefault(p, {})[(i, j)] = (rk + 1) / total
        tops[p] = lst[:args.top]

    # 参考基线
    zero = lambda vp: not (vp["a_w"] or vp["a_m"] or vp["a_d"])       # noqa: E731
    ref = {}
    for nm, cond in [("k=0·标签=pred（退化：永远报平）",
                      lambda vp, r: zero(vp) and r["k"] == 0 and r["lag"] == 0
                      and r["lm"] == "pred"),
                     ("k=0·标签=rank（分布校准）",
                      lambda vp, r: zero(vp) and r["k"] == 0 and r["lag"] == 0
                      and r["lm"] == "rank"),
                     ("k=0.3·纯漂移信号·rank",
                      lambda vp, r: vp["a_d"] and not vp["a_w"] and not vp["a_m"]
                      and r["k"] == 0.3 and r["lag"] == 0 and r["lm"] == "rank")]:
        rr = [x for x in A if cond(x["vp"], x)]
        if rr:
            a = rr[0]["agg"]
            ref[nm] = a
            log("\n参考 %-28s MAE $%.3f（基准 $%.3f）改进 %+.2f%% | acc %.3f macroF1 %.3f "
                "wF1 %.3f MCC %+.3f" % (nm, a["mae"], a["base_mae"], a["mae_improve"] * 100,
                                        a["accuracy"], a["macro_f1"], a["weighted_f1"],
                                        a["mcc"]))

    log("\n### 各权重方案的榜首")
    for p in PROFILES:
        log("── [%s] %s" % (p, WEIGHT_PROFILES[p]))
        for sc, i, j in tops[p]:
            x, y = A[i], B[j]
            log("   %.3f | %s lm=%s k%.1f lag%d ε%.4g | cap%.2f hyst%.1f mp%.2f vt%d c%.0f"
                % (sc, sig_name(x["vp"]), x["lm"], x["k"], x["lag"], x["eps"], y["cap"],
                   y["hyst"], y["minpos"], y["voltgt"], y["cost"]))
            log("        MAE$%.3f 改进%+.2f%% RMSE改进%+.2f%% acc %.3f mF1 %.3f MCC %+.3f "
                "‖ 累计%+.2f%% 跨窗σ%.2f%% 最差窗%+.2f%% 胜率%.2f 连亏%.1f 回撤%.2f%% "
                "σ%.4f 切换%.2f 主动天%.2f 均仓%.3f"
                % (x["agg"]["mae"], x["agg"]["mae_improve"] * 100,
                   x["agg"]["rmse_improve"] * 100, x["agg"]["accuracy"],
                   x["agg"]["macro_f1"], x["agg"]["mcc"], y["agg"]["cum_return"] * 100,
                   y["agg"]["cum_return_stdev"] * 100, y["agg"]["cum_return_min"] * 100,
                   y["agg"]["win_rate"], y["agg"]["max_losing_streak"],
                   y["agg"]["max_drawdown"] * 100, y["agg"]["ret_vol"],
                   y["agg"]["switch_freq"], y["agg"]["active_days"],
                   y["agg"]["avg_abs_pos"]))

    log("\n### 四种权重下都靠前（按最差百分位排序，越小越稳）")
    stable = sorted({(i, j) for p in PROFILES for (i, j) in ranks[p]},
                    key=lambda row: max(ranks[p][row] for p in PROFILES))[:15]
    for row in stable:
        x, y = A[row[0]], B[row[1]]
        log("   最差 %5.2f%%  %s lm=%s k%.1f lag%d ε%.4g ‖ cap%.2f hyst%.1f mp%.2f vt%d c%.0f"
            % (max(ranks[p][row] for p in PROFILES) * 100, sig_name(x["vp"]), x["lm"],
               x["k"], x["lag"], x["eps"], y["cap"], y["hyst"], y["minpos"], y["voltgt"],
               y["cost"]))

    sens = sensitivity(A, B, grid)
    log("\n### 杠杆敏感性（其余参数固定在网格中心）")
    for name, lines in sens.items():
        log("  [%s]" % name)
        for ln in lines:
            log("     " + ln)

    diag = extra_diagnostics(D, fut, prim, windows, grid, A)
    log("\n### 附加诊断")
    for ln in diag:
        log("  " + ln)

    probe = series_probe(D, prim, fut, windows, grid)
    log("\n### WPSR 五条序列横向比较（仅 WPSR a_w=1/gate=0，cap=0.15 hyst=0.5 mp=0.02 σ目标）")
    for ln in probe:
        log("     " + ln)

    payload = {"meta": {"generated": dt.date.today().isoformat(), "quick": args.quick,
                        "grid": grid, "n_A": len(A), "n_B": len(B), "n_joint": total,
                        "windows": len(windows), "primary_series": args.series,
                        "pos_slope": POS_SLOPE, "sigma_target": SIGMA_TARGET,
                        "runtime_s": round(time.time() - t0, 1)},
               "reference": ref,
               "top": {p: [{"score": sc, "A": desc_a(A[i]), "B": desc_b(B[j]),
                            "indicators": ind_all(A[i], B[j])}
                           for sc, i, j in tops[p]] for p in PROFILES},
               "stable": [{"A": desc_a(A[i]), "B": desc_b(B[j]),
                           "worst_pct": max(ranks[p][(i, j)] for p in PROFILES),
                           "pct": {p: ranks[p][(i, j)] for p in PROFILES}}
                          for (i, j) in stable],
               "sensitivity": sens, "series_probe": probe, "diagnostics": diag,
               "class_profile": eprof}
    merge_json(payload)
    log("\n写入 %s / %s | 总耗时 %.0fs" % (OUT_JSON, LOG, time.time() - t0))
    log.flush()
    return 0


def desc_a(r):
    return {"signal": sig_name(r["vp"]), "k": r["k"], "lag": r["lag"], "eps": r["eps"],
            "lm": r["lm"], "cover": r["cover"]}


def desc_b(r):
    return {"signal": sig_name(r["vp"]), "cap": r["cap"], "hyst": r["hyst"],
            "minpos": r["minpos"], "voltgt": r["voltgt"], "cost": r["cost"]}


def ind_all(ar, br):
    d = {k: ar["agg"][k] for k in ("accuracy", "macro_f1", "weighted_f1", "mcc", "mae",
                                   "mae_improve", "rmse_improve")}
    d.update({k: br["agg"][k] for k in ("cum_return", "cum_return_stdev", "cum_return_min",
                                        "win_rate", "max_losing_streak", "max_drawdown",
                                        "ret_vol", "switch_freq", "active_days",
                                        "avg_abs_pos")})
    return d


def extra_diagnostics(D, fut, prim, windows, grid, A):
    """三张决策表：符号切换率是不是可控的 / 10 月窗口里 WPSR 还剩多少样本 /
       标签策略的选择（退化 vs 校准 vs 恒定类）。"""
    log = []
    days = [d for _, ds in windows for d in ds if d + 1 < fut.n]
    r = [fut.close[d + 1] / fut.close[d] - 1.0 for d in days]
    sgn = [1 if x > 0 else (-1 if x < 0 else 0) for x in r]
    nz = [x for x in sgn if x]
    flip = sum(1 for i in range(1, len(nz)) if nz[i] != nz[i - 1]) / float(len(nz) - 1)
    log.append("市场自身日收益符号切换率（10月窗口 n=%d）= %.3f —— 任何恒定方向仓位的"
               "盈亏切换频率都被它钉在这个量级，迟滞压不动它"
               % (len(nz), flip))

    for series in ("WTTSTUS1", "WCESTUS1"):
        w = D.wpsr[series]
        avail = {w.avail_idx(k) for k in range(len(w.events)) if w.avail_idx(k) >= 0}
        pts = []
        for d in days:
            if d in avail:
                zz = prim["z"][series][d]
                if zz is not None:
                    pts.append((zz, fut.close[d + 1] / fut.close[d] - 1.0))
        if len(pts) >= 5:
            xs = [a for a, _ in pts]
            ys = [b for _, b in pts]
            ic = _corr(xs, ys)
            t = ic * math.sqrt((len(pts) - 2) / max(1e-9, 1 - ic * ic))
            log.append("%s：10 月窗口内“刚成为可用”的发布日 n=%d（19 窗合计），"
                       "z→T+1 IC = %+0.3f (t %+0.2f) —— 对照全历史 n=999 IC +0.080 t +2.54"
                       % (series, len(pts), ic, t))
        else:
            log.append("%s：10 月窗口内发布日 n=%d → 样本太少，无法估计" % (series, len(pts)))

    log.append("标签策略决策表（10 月窗口，k=0·lag=0）：")
    for eps in grid["eps"]:
        ytrue = [true_class(x, eps) for x in r]
        for nm, lab in (("全报平", 0), ("全报涨", 1), ("全报跌", -1)):
            m = direction_metrics(ytrue, [lab] * len(ytrue))
            log.append("   ε=%-7s %-5s acc %.3f macroF1 %.3f wF1 %.3f wRec %.3f MCC %+.3f"
                       % (eps, nm, m["accuracy"], m["macro_f1"], m["weighted_f1"],
                          m["weighted_recall"], m["mcc"]))
        best = [x for x in A if x["eps"] == eps and x["lm"] == "rank" and x["k"] == 0.0
                and x["lag"] == 0 and x["vp"]["a_w"] and x["vp"]["a_m"]]
        if best:
            best = max(best, key=lambda x: x["agg"]["macro_f1"])
            a = best["agg"]
            log.append("   ε=%-7s %-5s acc %.3f macroF1 %.3f wF1 %.3f wRec %.3f MCC %+.3f"
                       "   [rank 校准, 信号 %s]"
                       % (eps, "校准", a["accuracy"], a["macro_f1"], a["weighted_f1"],
                          a["weighted_recall"], a["mcc"], sig_name(best["vp"])))
    return log


def _corr(xs, ys):
    n = float(len(xs))
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    vx = sum((x - mx) ** 2 for x in xs)
    vy = sum((y - my) ** 2 for y in ys)
    if vx <= 0 or vy <= 0:
        return float("nan")
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / math.sqrt(vx * vy)


def mid(xs):
    return xs[len(xs) // 2]


def M(rows, key):
    """扫描表里的行把指标嵌在 row["agg"]。"""
    return mean_or([r["agg"] for r in rows], key)


def sensitivity(A, B, grid):
    """one-factor-at-a-time：其余因子锁在网格中心。中心值随网格自适应。"""
    out = {}
    CEN_A = {"lag": mid(grid["lag"]), "eps": mid(grid["eps"]), "lm": mid(grid["lm"]),
             "k": mid(grid["k"])}
    CEN_B = {"cap": mid(grid["cap"]), "hyst": mid(grid["hyst"]), "minpos": mid(grid["minpos"]),
             "voltgt": mid(grid["voltgt"]), "cost": mid(grid["cost_bps"])}
    MAP_B = {"cap": "cap", "hyst": "hyst", "minpos": "minpos", "voltgt": "voltgt",
             "cost": "cost_bps"}

    def marg(rows, key, cond, f, vals):
        res = []
        for v in vals:
            rr = [r for r in rows if cond(r) and r[key] == v]
            if rr:
                res.append(f(v, rr))
        return res

    def mA(key, cond, f):
        return marg(A, key, cond, f, grid[key])

    def mB(key, f):
        cond = lambda r: all(r[o] == CEN_B[o] for o in CEN_B if o != key)   # noqa: E731
        return marg(B, key, cond, f, grid[MAP_B[key]])

    zero_sig = lambda vp: not (vp["a_w"] or vp["a_m"] or vp["a_d"])          # noqa: E731
    out["锚点滞后 lag（价格误差的主战场）"] = mA(
        "lag", lambda r: zero_sig(r["vp"]) and r["k"] == 0.0 and r["lm"] == "rank"
        and r["eps"] == CEN_A["eps"],
        lambda v, rr: "lag=%d MAE$%.3f 改进%+.2f%% RMSE改进%+.2f%% acc %.3f mF1 %.3f (n=%d)"
        % (v, M(rr, "mae"), M(rr, "mae_improve") * 100,
           M(rr, "rmse_improve") * 100, M(rr, "accuracy"),
           M(rr, "macro_f1"), len(rr)))
    out["收缩系数 k（零信号·纯锚点）"] = mA(
        "k", lambda r: all(r[o] == CEN_A[o] for o in CEN_A if o != "k")
        and zero_sig(r["vp"]),
        lambda v, rr: "k=%.1f MAE$%.3f 改进%+.2f%% RMSE改进%+.2f%% mF1 %.3f MCC %+.3f (n=%d)"
        % (v, M(rr, "mae"), M(rr, "mae_improve") * 100,
           M(rr, "rmse_improve") * 100, M(rr, "macro_f1"),
           M(rr, "mcc"), len(rr)))
    out["收缩系数 k（全部信号，lag=0）"] = mA(
        "k", lambda r: r["lag"] == 0 and r["lm"] == "rank" and r["eps"] == CEN_A["eps"],
        lambda v, rr: "k=%.1f MAE$%.3f 改进%+.2f%% RMSE改进%+.2f%% mF1 %.3f MCC %+.3f (n=%d)"
        % (v, M(rr, "mae"), M(rr, "mae_improve") * 100,
           M(rr, "rmse_improve") * 100, M(rr, "macro_f1"), M(rr, "mcc"), len(rr)))
    out["平类阈值 ε"] = mA(
        "eps", lambda r: r["lag"] == 0 and r["k"] == 0.0 and r["lm"] == "rank"
        and not zero_sig(r["vp"]),
        lambda v, rr: "ε=%.4g acc %.3f mF1 %.3f wF1 %.3f MCC %+.3f (n=%d)"
        % (v, M(rr, "accuracy"), M(rr, "macro_f1"),
           M(rr, "weighted_f1"), M(rr, "mcc"), len(rr)))
    out["标签模式（退化 vs 分布校准，全部信号取均值）"] = mA(
        "lm", lambda r: r["lag"] == 0 and r["k"] == 0.0,
        lambda v, rr: "lm=%-5s acc %.3f mF1 %.3f wF1 %.3f MCC %+.3f (n=%d)"
        % (v, M(rr, "accuracy"), M(rr, "macro_f1"),
           M(rr, "weighted_f1"), M(rr, "mcc"), len(rr)))
    out["仓位上限 cap（收益 vs 回撤/连亏的正面冲突）"] = mB(
        "cap",
        lambda v, rr: "cap=%.2f 累计%+6.2f%% 跨窗σ%5.2f%% 最差窗%+6.2f%% 胜率%.2f 连亏%.1f "
                      "回撤%.2f%% σ%.4f 切换%.2f 主动天%.2f 均仓%.3f"
        % (v, M(rr, "cum_return") * 100, M(rr, "cum_return_stdev") * 100,
           M(rr, "cum_return_min") * 100, M(rr, "win_rate"),
           M(rr, "max_losing_streak"), M(rr, "max_drawdown") * 100,
           M(rr, "ret_vol"), M(rr, "switch_freq"),
           M(rr, "active_days"), M(rr, "avg_abs_pos")))
    out["迟滞带宽 hyst（压盈亏切换频率）"] = mB(
        "hyst",
        lambda v, rr: "hyst=%.1f 累计%+6.2f%% 胜率%.2f 连亏%.1f 回撤%.2f%% 切换%.3f "
                      "主动天%.2f 均仓%.3f"
        % (v, M(rr, "cum_return") * 100, M(rr, "win_rate"),
           M(rr, "max_losing_streak"), M(rr, "max_drawdown") * 100,
           M(rr, "switch_freq"), M(rr, "active_days"),
           M(rr, "avg_abs_pos")))
    out["最小仓 minpos（主动交易天数）"] = mB(
        "minpos",
        lambda v, rr: "minpos=%.2f 累计%+6.2f%% 胜率%.2f 回撤%.2f%% 切换%.3f 主动天%.2f"
        % (v, M(rr, "cum_return") * 100, M(rr, "win_rate"),
           M(rr, "max_drawdown") * 100, M(rr, "switch_freq"),
           M(rr, "active_days")))
    out["σ 目标制 voltgt（§14.2：固定 cap 在尾部年失效）"] = mB(
        "voltgt",
        lambda v, rr: "voltgt=%-5s 累计%+6.2f%% 跨窗σ%5.2f%% 最差窗%+6.2f%% 连亏%.1f "
                      "回撤%.2f%% σ%.4f"
        % (v, M(rr, "cum_return") * 100, M(rr, "cum_return_stdev") * 100,
           M(rr, "cum_return_min") * 100, M(rr, "max_losing_streak"),
           M(rr, "max_drawdown") * 100, M(rr, "ret_vol")))
    out["换手成本 bps"] = mB(
        "cost",
        lambda v, rr: "cost=%.0f 累计%+6.2f%% 回撤%.2f%% 切换%.3f"
        % (v, M(rr, "cum_return") * 100, M(rr, "max_drawdown") * 100,
           M(rr, "switch_freq")))
    lab = {}
    for r in B:
        v = r["vp"]
        if not (v["a_w"] or v["a_m"] or v["a_d"]):
            tag = "无信号 s=0"
        elif v["a_w"] and not v["a_m"] and not v["a_d"]:
            tag = "仅WPSR g%.1f" % v["gate"]
        elif v["a_m"] and not v["a_w"] and not v["a_d"]:
            tag = "仅20日动量"
        elif v["a_d"] and not v["a_w"] and not v["a_m"]:
            tag = "仅漂移"
        else:
            tag = "w%.1f/g%.1f m%.1f d%.0f" % (v["a_w"], v["gate"], v["a_m"], v["a_d"])
        lab.setdefault(tag, []).append(r)
    cenB = lambda r: all(r[o] == CEN_B[o] for o in CEN_B)              # noqa: E731
    scored = []
    for tag, rr0 in lab.items():
        rr = [x for x in rr0 if cenB(x)]
        if not rr:
            continue
        scored.append((M(rr, "cum_return"), "%-16s 累计%+6.2f%% 跨窗σ%5.2f%% "
                       "最好窗%+6.2f%% 最差窗%+6.2f%% 胜率%.2f 连亏%.1f 回撤%.2f%% 切换%.2f"
                       % (tag, M(rr, "cum_return") * 100,
                          M(rr, "cum_return_stdev") * 100,
                          M(rr, "cum_return_max") * 100,
                          M(rr, "cum_return_min") * 100, M(rr, "win_rate"),
                          M(rr, "max_losing_streak"),
                          M(rr, "max_drawdown") * 100,
                          M(rr, "switch_freq"))))
    out["信号构成（WPSR 门槛/动量/漂移）@中心参数"] = [x[1] for x in sorted(
        scored, key=lambda t: -(t[0] if t[0] == t[0] else -9)) ]
    return out


def series_probe(D, prim, fut, windows, grid):
    lines = []
    for key in D.wpsr:
        vp = {"a_w": 1.0, "gate": 0.0, "series": key, "a_m": 0.0, "a_d": 0.0}
        s, cover = make_signal(prim, vp, fut.n)
        pos, pnl = positions_path(s, 0.15, 0.5, 0.02, True, 0.0, prim["sigma"], fut)
        ws = [m for m in (score_B_window(days, pos, pnl) for tag, days in windows) if m]
        if not ws:
            continue
        a = agg_B(ws)
        lines.append("%-9s %-8s 覆盖%3.0f%% 累计%+6.2f%% 跨窗σ%5.2f%% 最好窗%+6.2f%% "
                     "最差窗%+6.2f%% 胜率%.2f 连亏%.1f 回撤%.2f%% σ%.4f 切换%.2f"
                     % (key, D.wpsr[key].label, cover * 100, a["cum_return"] * 100,
                        a["cum_return_stdev"] * 100, a["cum_return_max"] * 100,
                        a["cum_return_min"] * 100, a["win_rate"],
                        a["max_losing_streak"], a["max_drawdown"] * 100,
                        a["ret_vol"], a["switch_freq"]))
    return lines


def merge_json(new):
    """写回 measured.json。**top 只覆盖本轮真的算过的档**，手工加的档必须留着。

    10/16 审计抓到的地雷：PROFILES 只有 price/strategy/stability/flat 四档，而 `aggr`
    是 10/15 用户拍板后手工写进 `top` 的。旧实现 `old["scorer"] = new` 是**整块替换**
    ⇒ 谁重跑一次本脚本，aggr 档当场消失，`daily.load_profile("aggr")`（也是默认档）
    立刻 KeyError ⇒ 第二天出不了卡。改成按档 merge。
    """
    old = {}
    if os.path.exists(OUT_JSON):
        try:
            with open(OUT_JSON, encoding="utf-8") as f:
                old = json.load(f)
        except Exception:
            old = {}
    new = dict(new)
    top = dict((old.get("scorer") or {}).get("top") or {})
    top.update(new.get("top") or {})
    new["top"] = top
    old["scorer"] = new
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(old, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    sys.exit(main())
