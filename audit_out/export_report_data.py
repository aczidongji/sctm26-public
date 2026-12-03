#!/usr/bin/env python3
"""导出 §10.7 报告配图所需的 CSV（只读；产物在 audit_out/）。

用法: python3 audit_out/export_report_data.py
生成：
  report_grid_scores.csv    320 组参数 × 官方总分
  report_stability_ab.csv   320 组 × A/B 段累计收益（过拟合证伪散点图）
  report_attribution_s3.csv S3 相对现状的逐日 Δpnl
  report_structure_ic.csv   11 个候选信号 × 各窗口 IC/t/方向命中
"""
import contextlib
import csv
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "audit_out")
sys.path.insert(0, OUT)
with contextlib.redirect_stdout(io.StringIO()):
    import optimize_scorer as O
    import optimize_stability as S
    import structure_probe as P


TAG = os.environ.get("SCORER_TAG", "")      # 18 天重做时设 "_18d"，不覆盖 17 天产物


def dump(name, header, rows):
    stem, ext = os.path.splitext(name)
    fname = stem + TAG + ext
    p = os.path.join(OUT, fname)
    with open(p, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    print("  写出 %-32s %d 行" % (fname, len(rows)))


# ① 网格总分
dump("report_grid_scores.csv",
     ["kd", "ku", "threshold", "floor", "jump_pos", "anchor_mode", "official_score", "delta_vs_current"],
     [[g[0], g[1], g[2], g[3], g[4], "anchor" if g[5] else "dev", "%.6f" % s, "%+.6f" % (s - S.base)]
      for s, g, m in S.res])

# ② 分窗稳定性
dump("report_stability_ab.csv",
     ["kd", "threshold", "floor", "jump_pos", "anchor_mode", "score_full", "cum_A", "cum_B",
      "maeI_A", "maeI_B", "acc_A", "acc_B"],
     [[g[0], g[2], g[3], g[4], "anchor" if g[5] else "dev",
       "%.6f" % s, "%.6f" % ca, "%.6f" % cb, "%.6f" % ia, "%.6f" % ib,
       "%.6f" % aa, "%.6f" % ab]
      for (g, s, ca, cb, ia, ib, aa, ab) in S.scored])

# ③ S3 逐日归因
dump("report_attribution_s3.csv",
     ["date", "a_pct", "pos_current", "pos_S3", "pnl_current", "pnl_S3", "delta_pnl",
      "pred_current", "pred_S3"],
     [[x[0], "%.6f" % x[1], "%.4f" % x[2], "%.4f" % x[3], "%.6f" % x[4], "%.6f" % x[5],
       "%.6f" % x[6], "%.4f" % x[7], "%.4f" % x[8]] for x in S.rows])

# ④ 结构检验 IC 表
import bisect
import statistics
import math
oct_idx = [j for j, d in enumerate(P.dates) if "10-11" <= d[5:] <= "11-07"]
rows = []
for name, fn in P.SIG.items():
    def fmt(v):
        return ("%+.6f" % v[1], "%+.2f" % v[2], v[3]) if v[1] is not None else ("", "", v[3])
    full = P.window("", fn, 0, P.n)
    y10 = P.window("", fn, P.W10, P.n)
    y2 = P.window("", fn, P.W2, P.n)
    d500 = P.window("", fn, P.W500, P.n)
    ps = []
    for j in oct_idx:
        if j < 21 or j >= P.n - 1:
            continue
        try:
            x = fn(j)
        except (IndexError, ZeroDivisionError):
            x = None
        if x is not None and math.isfinite(x) and P.r[j + 1] is not None:
            ps.append((x, P.r[j + 1]))
    oc = ("",) + P.ic_t(ps)      # ic_t 返回 (rho,t,n)，window 返回 (tag,rho,t,n) ⇒ 补齐
    trim = P.window("", fn, 0, P.n, trim=0.01)
    vals = [x for x, _ in P.pairs_for(fn, 0, P.n) if x is not None]
    if vals:
        band = 0.5 * (statistics.pstdev(vals) or 1e-9)
        hit = tot = 0
        for x, y in P.pairs_for(fn, 0, P.n):
            pred = 1 if x > band else (-1 if x < -band else 0)
            true = 1 if y > 0.01 else (-1 if y < -0.01 else 0)
            hit += (pred == true); tot += 1
        hitr = hit / tot if tot else 0
    else:
        hitr = 0
    rows.append([name] + list(fmt(full))[:2] + list(fmt(y10))[:2] +
                list(fmt(y2))[:2] + list(fmt(d500))[:2] +
                list(fmt(oc))[:2] + list(fmt(trim))[:2] + ["%.4f" % hitr])
dump("report_structure_ic.csv",
     ["signal", "ic_all", "t_all", "ic_10y", "t_10y", "ic_2y", "t_2y", "ic_500d", "t_500d",
      "ic_oct_window", "t_oct_window", "ic_trim1pct", "t_trim1pct", "direction_hit"], rows)
print("完成；四个 CSV 可直接给 make_figures.py 制图（本次未改该脚本）。")
