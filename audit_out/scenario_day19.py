#!/usr/bin/env python3
"""第 19 天（2026-11-05）真值未出 ⇒ 官方 Z 映射不可用（对手分布仍是 18 天）。

本脚本只做**方向性情景**：给定 11/05 官方结算 X，重算我方 19 天的原始聚合指标，
比较「现状 −10% 仓」与「平时仓 2% / 20% 候选」谁更好。
⚠ 不含官方总分、不含名次、不预测 X —— 这是敏感性，不是结论。

用法: python3 audit_out/scenario_day19.py
"""
import contextlib
import io
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ["SCORER_TABLE"] = os.path.join(
    ROOT, "docs", "每日结算与指标排名", "【1104】每日结算结果与指标（综合排名）.xlsx")
os.environ["SCORER_CUT"] = "2026-11-04"
sys.path.insert(0, os.path.join(ROOT, "audit_out"))
with contextlib.redirect_stdout(io.StringIO()):
    import optimize_scorer as O

days = sorted(O.truth)
# 18 天已结算的逐日 pnl（现状实交仓）
pnl18 = [(d, O.truth[d]["pos"] * (O.truth[d]["true"] - O.truth[d]["anchor"]) /
          O.truth[d]["anchor"]) for d in days]
SUBMIT_PRICE_19 = 94.28        # 用户确认 11/05 实交价
ANCHOR_19 = 94.62              # 11/04 官方 Jan27 结算
POS_19 = -0.10                 # 11/05 实交仓（用户确认）

print("=" * 96)
print("第 19 天（11/05）情景敏感性；18 天已结算 + 1 天假设真值 X")
print("已知：实交价 94.28 / 锚 94.62 / 实交仓 −0.10；X 未出，下列全是假设")
print("=" * 96)
print("%-10s %8s %9s %10s %10s %10s %10s %9s" % (
    "X(假设)", "市场%", "现状pnl%", "19天累计%", "回撤%", "盈利日", "方向(真)", "标签(我)"))
print("-" * 96)
for X in (88.0, 90.0, 92.0, 93.76, 94.62, 96.0, 98.0, 101.0):
    ret = X / ANCHOR_19 - 1.0
    p19 = POS_19 * ret
    # 复利净值 / 回撤
    nav, peak, dd = 1.0, 1.0, 0.0
    for _, r in pnl18 + [("11-05", p19)]:
        nav *= 1 + r
        peak = max(peak, nav)
        dd = max(dd, (peak - nav) / peak)
    win = sum(1 for _, r in pnl18 if r > 0) + (1 if p19 > 0 else 0)
    true_cls = 1 if ret > 0.01 else (-1 if ret < -0.01 else 0)
    my_cls = 1 if (SUBMIT_PRICE_19 / ANCHOR_19 - 1) > 0.01 else (
        -1 if (SUBMIT_PRICE_19 / ANCHOR_19 - 1) < -0.01 else 0)
    print("%-10.2f %+8.2f %+9.4f %+10.4f %10.6f %8d/%d %9s %9s" % (
        X, 100 * ret, 100 * p19, 100 * (nav - 1), 100 * dd, win, 19,
        {1: "涨", 0: "平", -1: "跌"}[true_cls], {1: "涨", 0: "平", -1: "跌"}[my_cls]))

print()
print("=" * 96)
print("第 19 天单日：不同平时仓 floor 下，谁更好（只看原始收益/回撤，不映射官方分）")
print("=" * 96)
print("%-10s %12s %12s %12s %12s %12s" % (
    "X(假设)", "市场%", "pnl(仓−2%)", "pnl(−10%现状)", "pnl(−20%)", "谁最好"))
print("-" * 96)
for X in (88.0, 90.0, 92.0, 93.76, 94.62, 96.0, 98.0, 101.0):
    ret = X / ANCHOR_19 - 1.0
    ps = {"−2%": -0.02 * ret, "−10%": -0.10 * ret, "−20%": -0.20 * ret}
    best = max(ps, key=lambda k: ps[k])
    print("%-10.2f %+12.2f %+12.4f %+12.4f %+12.4f %12s" % (
        X, 100 * ret, 100 * ps["−2%"], 100 * ps["−10%"], 100 * ps["−20%"], best))
print()
print("⇒ 结论：11/05 若继续下跌（X<94.62），空仓越大越赚 ⇒ 小仓候选进一步受损；")
print("        若反弹（X>94.62），空仓越小亏越少 ⇒ 小仓候选受益。")
print("        即：第 19 天的方向就能单独翻转「平时仓」的优劣 —— 这本身就是")
print("        「仓位参数不可由 17/18 天样本定标」的最直接证据。")
print("        ⚠ 官方 Z 需要 405 队的 19 天分布，【1104】表只有 18 天 ⇒ 本节不算总分。")
print("=" * 96)
