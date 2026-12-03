#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""审计第三组：把「模型 → 电子盘层 → w_fix」整链在**多年小时线样本**上重跑，
看最终提交出去的仓位到底取到哪些值（检验 cap/tanh/迟滞/σ目标 在生产里有没有真的起作用）。只读。"""
import collections
import csv
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.chdir(ROOT)

import backtest_sweep as bs          # noqa: E402
import pitlib                        # noqa: E402
import asian_live_backtest as alb    # noqa: E402

OUT = []


def say(s=""):
    print(s)
    OUT.append(str(s))


hourly, q = alb.merge_hourly()
daily, dorder = alb.load_daily()
sigs = alb.build_signals(hourly, daily, dorder)
say("电子盘样本：合并 %d 根小时线（%s）⇒ 可用决策日 %d 天，覆盖 %s..%s"
    % (len(hourly), {k: v for k, v in q.items() if k != "_conflict"},
       len(sigs), sigs[0]["date"], sigs[-1]["date"]))
say("冲突 bar：%s" % q["_conflict"])
say()

D = pitlib.load()
fut = D.fut
n = fut.n
prim = bs.build_primitives(D, ["WTTSTUS1"])
sigma = prim["sigma"]
vp = {"a_w": 0.0, "gate": 0.0, "a_m": 0.5, "a_d": 0.0, "series": "WTTSTUS1"}
S, cover = bs.make_signal(prim, vp, n)

CAP, MINPOS, HYST, VOLTGT = 0.40, 0.10, 0.0, False     # aggr 档
JP, DP, KU, KD, THR = 0.40, -0.10, 1.0, 0.4, 0.02      # 电子盘层（aggr extra）

# 先按 backtest 的 positions_path 造一条"模型链"仓位（生产与它同公式）
pos_bt, _ = bs.positions_path(S, CAP, HYST, MINPOS, VOLTGT, 0.0, sigma, fut)
idx_of = fut.idx_of


def w_fix(pred, pos, anchor, cap=CAP, minpos=MINPOS):
    if pos == 0.0 or anchor is None or anchor <= 0:
        return pred, pos, None
    d = pred - anchor
    if abs(d) < 1e-9:
        return anchor + 0.01 * (1 if pos > 0 else -1), pos, "nudge"
    if (d > 0) != (pos > 0):
        return pred, (1 if d > 0 else -1) * min(cap, max(minpos, abs(pos))), "flip"
    return pred, pos, None


def asian_rule(anchor, a, asian, pos):
    """复刻 daily.apply_asian_rule（aggr 档参数）。"""
    if a > THR:
        return asian, JP, "jump_up"
    if a < -THR:
        return anchor * (1 + KD * a), DP, "jump_dn"
    return anchor * (1 + (KU if a > 0 else KD) * a), pos, "normal"


say("=" * 78)
say("## Q. 整链重跑：最终提交仓位取到哪些值（cap=0.40 / minpos=0.10 / jp=0.40 / dp=-0.10）")
say("=" * 78)
cnt = collections.Counter()
nudge = flip = 0
sign_eq_a = sign_ne_a = 0
tot = 0
for s in sigs:
    d = s["date"]
    if d not in idx_of:
        continue
    j = idx_of[d]
    if sigma[j] is None:
        continue
    model_pos = pos_bt[j]
    anchor = s["P"]
    pred, pos, how = asian_rule(anchor, s["a"], s["m"], model_pos)
    pred, pos, w = w_fix(pred, pos, anchor)
    tot += 1
    cnt[round(pos, 4)] += 1
    nudge += (w == "nudge")
    flip += (w == "flip")
    if s["a"] > 1e-9:
        sign_eq_a += (pos > 0)
        sign_ne_a += (pos <= 0)
    elif s["a"] < -1e-9:
        sign_eq_a += (pos < 0)
        sign_ne_a += (pos >= 0)
say("  样本 %d 天。最终仓位取值的频次：" % tot)
for v, c in sorted(cnt.items(), key=lambda t: -t[1]):
    say("    %+0.4f : %4d 天 (%.1f%%)  %s" % (v, c, 100 * c / tot,
                                              "← 地板 minpos" if abs(abs(v) - MINPOS) < 1e-9 else
                                              ("← 跳涨满档 jp" if abs(abs(v) - JP) < 1e-9 else
                                               ("← 跳跌档 dp" if abs(abs(v) - DP) < 1e-9 else "← 来自 tanh"))))
tanh_days = sum(c for v, c in cnt.items()
                if not any(abs(abs(v) - x) < 1e-9 for x in (MINPOS, JP, abs(DP))))
say("  ⇒ 由 tanh(cap·s) 真正决定量级的天数 = %d / %d = %.1f%%"
    % (tanh_days, tot, 100 * tanh_days / tot))
say("  ⇒ 仓位符号 == sign(电子盘 a) 的天数 = %d / %d = %.1f%%（w_fix 把模型符号强制拧成价的符号）"
    % (sign_eq_a, sign_eq_a + sign_ne_a, 100 * sign_eq_a / max(1, sign_eq_a + sign_ne_a)))
say("  ⇒ w_fix 触发：押平微移 %d 天 / 强制翻向 %d 天" % (nudge, flip))

say()
say("=" * 78)
say("## R. 对照：如果关掉电子盘层（pred=锚，k=0），仓位还是不是同样这些值")
say("=" * 78)
cnt2 = collections.Counter()
for s in sigs:
    d = s["date"]
    if d not in idx_of:
        continue
    j = idx_of[d]
    if sigma[j] is None:
        continue
    pred, pos, w = w_fix(s["P"], pos_bt[j], s["P"])
    cnt2[round(pos, 4)] += 1
say("  取值频次：%s" % dict(sorted(cnt2.items(), key=lambda t: -t[1])))

say()
say("=" * 78)
say("## S. 加注（cap 0.10→0.40）在样本里到底改动了几天")
say("=" * 78)
for tag, cap, jp, minpos in (("price 0.10/0.02/jp0.35", 0.10, 0.35, 0.02),
                             ("aggr  0.40/0.10/jp0.40", 0.40, 0.40, 0.10)):
    pos_p, _ = bs.positions_path(S, cap, HYST, minpos, VOLTGT, 0.0, sigma, fut)
    vals = collections.Counter()
    for s in sigs:
        d = s["date"]
        if d not in idx_of or sigma[idx_of[d]] is None:
            continue
        j = idx_of[d]
        pred, pos, how = s["P"], pos_p[j], "normal"
        # 电子盘层
        a, m, anchor = s["a"], s["m"], s["P"]
        thr = 0.02
        if a > thr:
            pred, pos, how = m, jp, "jump_up"
        elif a < -thr:
            pred, pos, how = anchor * (1 + 0.4 * a), -0.10, "jump_dn"
        else:
            pred, pos, how = anchor * (1 + (1.0 if a > 0 else 0.4) * a), pos, "normal"
        pred, pos, w = w_fix(pred, pos, anchor, cap, minpos)
        vals[round(pos, 4)] += 1
    say("  %-22s 仓位取值 %s" % (tag, dict(sorted(vals.items(), key=lambda t: -t[1]))))

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "audit_report3.txt"), "w") as f:
    f.write("\n".join(OUT) + "\n")
print("\n[已写 audit_out/audit_report3.txt]")
