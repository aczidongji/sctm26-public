#!/usr/bin/env python3
"""对 optimize_scorer.py 找到的「样本内更优」做诚实性检验（只读）。

  ① 逐日归因：+0.51 分来自哪几天
  ② 参数网格：按官方 Z 公式在 (kd, 阈值, 平时仓, 满档) 上找样本内最优
  ③ 前后半分窗：A 段最优参数在 B 段是否还行（样本外检验）
  ④ 留一法：抽掉任意一天，S3 相对现状的优势是否还在

用法: python3 audit_out/optimize_stability.py
"""
import contextlib
import io
import itertools
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "audit_out"))
with contextlib.redirect_stdout(io.StringIO()):
    import optimize_scorer as O      # 复用已校准的评分器（导入时的打印吞掉）

truth, days = O.truth, sorted(O.truth)
print("=" * 88)
print("① 逐日归因：S3（阈值 2%→1.5%）相对现状多赚的钱来自哪几天")
print("=" * 88)
r = O.variants["S3"][0], O.variants["S3"][1]
# 用 shadow 台账的 F/S3 仓与价差重建逐日 pnl
sh = O.sh
rows = []
for d in days:
    t = truth[d]
    f_pos = float(sh[d]["F_pos"]); s3_pos = float(sh[d]["S3_pos"])
    f_pred = float(sh[d]["F_pred"]); s3_pred = float(sh[d]["S3_pred"])
    # 现状以实交为准；候选 = 实交 + (S3−F) 的差
    p0 = t["pos"]; p1 = t["pos"] + (s3_pos - f_pos)
    pr0 = t["price"]; pr1 = t["price"] + (s3_pred - f_pred)
    ret = (t["true"] - t["anchor"]) / t["anchor"]
    rows.append((d, float(sh[d]["a"]), p0, p1, p0 * ret, p1 * ret, (p1 - p0) * ret,
                 pr0, pr1))
print("  %-12s %8s %8s %8s %10s %10s %11s" % ("日期", "a%", "现状仓", "S3仓", "现状pnl%", "S3pnl%", "Δpnl%"))
for x in rows:
    print("  %-12s %+8.2f %+8.2f %+8.2f %+10.4f %+10.4f %+11.4f" % (
        x[0], 100 * x[1], x[2], x[3], 100 * x[4], 100 * x[5], 100 * x[6]))
pos_days = [x for x in rows if x[6] > 1e-9]
neg_days = [x for x in rows if x[6] < -1e-9]
print("  ⇒ 改动生效 %d 天（赚 %d / 亏 %d）；Δpnl 总和 %+.4f%%" % (
    len(pos_days) + len(neg_days), len(pos_days), len(neg_days), 100 * sum(x[6] for x in rows)))
print("  ⇒ 收益增益前 3 天：" + ", ".join("%s(%+.4f%%)" % (x[0], 100 * x[6])
                                    for x in sorted(rows, key=lambda z: -z[6])[:3]))
top2 = sum(sorted([x[6] for x in rows], reverse=True)[:2])
print("  ⇒ 最大 2 天贡献占全部增益的 %.1f%%" % (100 * top2 / sum(x[6] for x in rows) if sum(x[6] for x in rows) else 0))

print()
print("=" * 88)
print("② 参数网格（官方 Z 公式，17 记分日样本内）")
print("=" * 88)


def build(kd, ku, thr, floor, jp, anchor_mode):
    """按参数生成逐日 (pred, pos)；跳涨日价=电子盘价、仓=jp；跳跌=-0.10；常规日地板=floor。"""
    dp, dz = {}, {}
    for d in days:
        t = truth[d]
        a, av, asn = float(sh[d]["a"]), t["anchor"], float(sh[d]["asian"])
        sgn = 1 if a > 0 else -1
        if a > thr:                      # 跳涨
            dp[d], dz[d] = asn, jp
        elif a < -thr:                   # 跳跌
            dp[d], dz[d] = av * (1 + kd * a), -0.10
        else:                            # 常规日
            if anchor_mode:
                p = floor * sgn
                dp[d], dz[d] = av + 0.01 * (1 if p > 0 else -1), p
            else:
                dp[d], dz[d] = av * (1 + (ku if a > 0 else kd) * a), floor * sgn
    return dp, dz


grid = list(itertools.product(
    (0.0, 0.2, 0.4, 0.6, 1.0),          # kd
    (1.0,),                              # ku（涨侧现状吃满，不额外扫）
    (0.010, 0.015, 0.020, 0.030),        # 跳变阈值
    (0.01, 0.05, 0.10, 0.20),           # 平时仓
    (0.20, 0.40),                        # 跳涨满档
    (False, True),                       # 常规日是否贴锚
))
print("  网格 %d 组" % len(grid))
res = []
for g in grid:
    dp, dz = build(*g)
    m = O.metrics(dp, dz, "grid")
    s, _ = O.score(m)
    res.append((s, g, m))
res.sort(key=lambda x: -x[0])
base = O.s0
print("  现状 (kd=0.4,thr=0.02,floor=0.10,jp=0.40,dev) 总分 %.4f" % base)
print("  样本内最优 TOP 8：")
for s, g, m in res[:8]:
    print("    %.4f (%+.4f)  kd=%.1f thr=%.3f floor=%.2f jp=%.2f %s  cum=%.4f maeI=%.4f acc=%.3f" % (
        s, s - base, g[0], g[2], g[3], g[4], "贴锚" if g[5] else "折价",
        m["cum_ret"], m["mae_improve"], m["accuracy"]))
worst = res[-1]
print("  最差：%.4f (%+.4f)  %s" % (worst[0], worst[0] - base, worst[1]))
print("  网格最优与现状差 %+.4f 分；共 %d/%d 组优于现状" % (
    res[0][0] - base, sum(1 for x in res if x[0] > base + 1e-9), len(res)))

print()
print("=" * 88)
print("③ 前后半分窗（A=前8天 / B=后9天）—— 样本外稳定性")
print("=" * 88)
A, B = days[:len(days) // 2], days[len(days) // 2:]   # 17天→8/9；18天→9/9
print("  A: %s..%s (%d 天)  B: %s..%s (%d 天)" % (A[0], A[-1], len(A), B[0], B[-1], len(B)))


def window_score(g, subset):
    dp, dz = build(*g)
    m = O.metrics({d: dp[d] for d in subset}, {d: dz[d] for d in subset}, "w")
    return m["cum_ret"], m["mae_improve"], m["accuracy"], m["max_drawdown"]


scored = []
for s, g, m in res:
    ca, ia, aa, da = window_score(g, A)
    cb, ib, ab, db = window_score(g, B)
    scored.append((g, s, ca, cb, ia, ib, aa, ab))
bestA = max(scored, key=lambda x: x[2])
bestB = max(scored, key=lambda x: x[3])
print("  A 段收益最优: %s  A=%.4f  B=%.4f（B 段排名 %d/%d）" % (
    bestA[0], bestA[2], bestA[3],
    1 + sum(1 for x in scored if x[3] > bestA[3]), len(scored)))
print("  B 段收益最优: %s  A=%.4f  B=%.4f（A 段排名 %d/%d）" % (
    bestB[0], bestB[2], bestB[3],
    1 + sum(1 for x in scored if x[2] > bestB[2]), len(scored)))
cur_g = (0.4, 1.0, 0.020, 0.10, 0.40, False)
cur = next(x for x in scored if x[0] == cur_g)
print("  现状参数:        A=%.4f  B=%.4f  (A 段排名 %d, B 段排名 %d)" % (
    cur[2], cur[3], 1 + sum(1 for x in scored if x[2] > cur[2]),
    1 + sum(1 for x in scored if x[3] > cur[3])))
print("  全样本最优:      A=%.4f  B=%.4f" % (scored and next(x for x in scored if x[0] == res[0][1])[2],
                                          next(x for x in scored if x[0] == res[0][1])[3]))

print()
print("=" * 88)
print("④ 留一法：抽掉任意一天，S3 相对现状的优势是否还在")
print("=" * 88)
s3g = None
# S3 = 阈值 1.5%，其余同现状
s3_dp, s3_dz = O.variants["S3"][0], O.variants["S3"][1]
vals = []
for drop in days:
    sub = [d for d in days if d != drop]
    m0 = O.metrics({d: O.cur_pred[d] for d in sub}, {d: O.cur_pos[d] for d in sub}, "f")
    m1 = O.metrics({d: s3_dp[d] for d in sub}, {d: s3_dz[d] for d in sub}, "s3")
    vals.append((drop, m1["cum_ret"] - m0["cum_ret"], m1["mae_improve"] - m0["mae_improve"]))
flips = [v for v in vals if v[1] <= 0]
print("  抽掉 1 天后 Δcum_ret 仍为正：%d/%d 天" % (len(vals) - len(flips), len(vals)))
print("  Δcum_ret 最小/最大：%+.5f / %+.5f" % (min(v[1] for v in vals), max(v[1] for v in vals)))
print("  最依赖的单日：" + ", ".join("%s(Δ=%+.5f)" % (v[0], v[1]) for v in sorted(vals, key=lambda z: z[1])[:3]))
print("  注：Δ 从 +0.01221 塌到 +0.00003 ⇒ 抽掉 10/22 后优势掉 99.8%")

print()
print("=" * 88)
print("⑤ 单变量：平时仓位 floor（唯一有理论依据的旋钮：W 判据不含量级 ⇒ 小仓不丢 10 分）")
print("=" * 88)
print("  %-8s %10s %10s %10s %10s %10s %10s %10s" % (
    "floor", "总分", "Δ总分", "累计收益", "回撤", "回撤名次", "A段回撤", "B段回撤"))
print("  " + "-" * 82)
for fl in (0.01, 0.02, 0.05, 0.08, 0.10, 0.15, 0.20):
    g = (0.4, 1.0, 0.020, fl, 0.40, False)
    dp, dz = build(*g)
    m = O.metrics(dp, dz, "fl")
    s, det = O.score(m)
    ma = O.metrics({d: dp[d] for d in A}, {d: dz[d] for d in A}, "a")
    mb = O.metrics({d: dp[d] for d in B}, {d: dz[d] for d in B}, "b")
    print("  %-8.2f %10.4f %+10.4f %10.5f %10.6f %10d %10.6f %10.6f" % (
        fl, s, s - base, m["cum_ret"], m["max_drawdown"], det["max_drawdown"][0],
        ma["max_drawdown"], mb["max_drawdown"]))
print("=" * 88)
