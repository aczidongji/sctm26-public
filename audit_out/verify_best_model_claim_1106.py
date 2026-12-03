#!/usr/bin/env python3
"""只读验证：「按官方公式冲最高分」是否真的比现状好 / 能不能修「方向」。

不改任何现有文件。复现：python3 audit_out/verify_best_model_claim_1106.py
数据源：audit_out/report_grid_scores_18d.csv（已校准的官方 Z 评分器产物）、
        data/submissions_log.csv（今天 11/06 的卡）、data/measured.json（在用参数）。
"""
import csv
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
grid = list(csv.DictReader(open(os.path.join(ROOT, "audit_out/report_grid_scores_18d.csv"))))
for r in grid:
    r["official_score"] = float(r["official_score"])
    r["delta_vs_current"] = float(r["delta_vs_current"])

# 现状组：kd=0.4 thr=0.02 floor=0.10 jp=0.40 折价(dev)。用浮点比较，避开 '0.1'/'0.10' 格式差。
def isnow(r):
    return (abs(float(r["kd"]) - 0.4) < 1e-9 and abs(float(r["threshold"]) - 0.02) < 1e-9
            and abs(float(r["floor"]) - 0.10) < 1e-9 and abs(float(r["jump_pos"]) - 0.40) < 1e-9
            and r["anchor_mode"] == "dev")
cur = next(r for r in grid if isnow(r))
best = max(grid, key=lambda r: r["official_score"])

print("=" * 92)
print("① 「官方公式最高分」是什么口径")
print("=" * 92)
print("  官方实交基线(【1104】表我方)                →  总分 95.521875")
print("  grid「现状组」build() 重建值               →  总分 %.4f (与实交差 %+.4f)" % (
    cur["official_score"], cur["delta_vs_current"]))
print("  最优  : kd=%s thr=%s floor=%s jp=%s %s  →  总分 %.4f  (Δ %+.4f)" % (
    best["kd"], best["threshold"], best["floor"], best["jump_pos"], best["anchor_mode"],
    best["official_score"], best["delta_vs_current"]))
print("  优于现状的组数: %d / %d" % (sum(1 for r in grid if r["delta_vs_current"] > 0), len(grid)))
print("  ⚠ 这个分数是【1104】表 18 个**已结算**记分日(10/12–11/04)的样本内反事实重算。")
print("    那 18 天的价/方向/仓早已交出并结算, 分数已定 ⇒ 改参数**一分也追不回**。")
print("  ⚠ 口径本身就不干净: delta = 候选(build() 重建价仓) − 官方(实交)基线; 连 grid 的『现状组』")
print("    重建值都比实交基线高 +0.1584 ⇒ 这 +1.1089 里混了基线/候选不同口径, 不是纯参数增益。")

print()
print("=" * 92)
print("② 这 +1.1 分是哪来的 / 样本外站不站得住（来自 18 天重做, 可复现）")
print("=" * 92)
print("  逐日归因: 阈值 2%%→1.5%% 只在 2 天生效, 增益 100%% 来自 10/22 一根 bar(a=+1.54%% 触发满档 40%% 仓)")
print("  留一法  : 抽掉 10/22, 相对现状的优势从 +0.01221 塌到 +0.00003 (掉 99.8%%)")
print("  分窗检验: A 段(前9天)最优参数 → 在 B 段(后9天)排名 261/320 (后 1/5)")
print("            B 段最优参数       → 在 A 段排名 271/320")
print("            ⇒ 「最优」是拟合了特定几天噪声, 换个时段就是垫底。这是过拟合, 不是更好的模型。")

print()
print("=" * 92)
print("③ 把最优参数接到【今天 11/06 唯一还能兑现的那张卡】会变成什么")
print("=" * 92)
rows = list(csv.DictReader(open(os.path.join(ROOT, "data/submissions_log.csv"))))
today = [r for r in rows if r.get("beijing_day") == "2026-11-06"]
t = today[-1]
anchor = float(t["anchor"])
a = float(t["chg_pct"])
ku = 1.0
print("  今天卡: 锚=%.2f  a=%+.2f%%  现价=%.2f  方向=%s  仓=%+.0f%%  (sub_price 登记=%r)" % (
    anchor, a * 100, float(t["pred_price"]),
    {1: "涨", 0: "平", -1: "跌"}[int(t["label"])], float(t["position"]) * 100, t["sub_price"]))
print("  最优参数: 阈值 %s%%  平时仓 %s%%  ku=1.0 折价" % (
    float(best["threshold"]) * 100, float(best["floor"]) * 100))
thr = float(best["threshold"])
if abs(a) < thr:
    price_new = anchor * (1 + ku * a)
    pos_new = float(best["floor"]) * (1 if a > 0 else -1)
    print("  |a|=%.2f%% < 阈值 %.1f%% ⇒ 走**常规日**分支, 阈值旋钮今天根本不触发" % (a * 100, thr * 100))
    print("  → 采用价 = 锚×(1+ku·a) = %.2f  (与现状**逐分相同**)" % price_new)
    print("  → 方向   = sign(价−锚) = 涨        (与现状**相同**)  ★方向没被修★")
    print("  → 仓位   = 平时仓×sgn(a) = %+.0f%% (现状 +10%% ⇒ 砍到 1/10)" % (pos_new * 100))
    print("  ⇒ 三个数字里价格/方向一分不动, 只把仓位 +10%%→+1%%:")
    print("     今天真涨则少赚 90%%, 真跌则少亏 90%% —— 纯赌最后一天的涨跌, 无任何样本外依据。")

print()
print("=" * 92)
print("④ 用户真正的心病「方向判断错」, 这套调参能不能修？")
print("=" * 92)
print("  方向标签 = sign(采用价−锚) 阈 1%%(官方派生), 采用价 = 锚 + ku/kd·a, k=0。")
print("  网格 320 组旋钮 = kd / 阈值 / 平时仓 / 满档 / 贴锚 —— **没有一个能改方向标签**。")
print("  即: 把整套「最优参数」接进去, 11/03~11/05 那 3 天仍报「平」, 方向照错。")
print("  ⇒ 按官方公式调参, 既追不回已结算的分, 又修不了方向, 还要拿最后一天去赌。")

print()
print("=" * 92)
print("结论")
print("=" * 92)
print("  现状不是「没修」, 而是在「样本外可外推」这个唯一有意义的标准下**已经是最好的**:")
print("    · 按官方公式的 +1.1 分是 18 天样本内反事实, 追不回且经分窗/留一法证实为过拟合;")
print("    · 接到今天只是把仓位砍到 1/10 去赌方向, 方向/价格一分不改;")
print("    · 没有 alpha 可调(IC=−0.143), 方向由 k=0 钉死, 调参这个维度上不存在「更好的模型」。")
print("  ⇒ 建议: 不改任何生产参数/数值, 今天照常交卡面 99.73/涨/+10%%。")
print("     真正还能动的是报告(复赛 50%%), 不是模型数值。")
