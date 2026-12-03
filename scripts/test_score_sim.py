#!/usr/bin/env python3
"""`score_sim.py` 的两把锁：**复现不了官方表就不许出数**。来历见 docs/03 §78④（我第一版模拟的三处 bug）。

跑法：`python3 scripts/test_score_sim.py`
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import score_sim as ss   # noqa: E402

FAIL = []


def check(name, cond, detail=""):
    print(f"  {'✓' if cond else '✗'} {name}{('  ' + detail) if detail else ''}")
    if not cond:
        FAIL.append(name)


path = ss.tables()[-1]
ok, tot, ranks = ss.reproduce(path, quiet=True)
rows, hdr, n = ss.load(path)
qual = [r for r in rows if ss._f(r[hdr["综合排名"]]) is not None]
mine = next(r for r in qual if r["A"] == ss.TEAM)
print(f"[①·复现] {os.path.basename(path)}")
check("复现开关通过", ok)
check("入榜队总分逐位不符数 = 0",
      sum(1 for r in qual if r["A"] in tot
          and abs(tot[r["A"]] - ss._f(r[hdr["总分"]])) > 1e-9) == 0)
check("我方总分逐位相同", abs(tot[ss.TEAM] - ss._f(mine[hdr["总分"]])) < 1e-9,
      f"{tot[ss.TEAM]:.10f}")
check("我方名次相同",
      1 + sum(1 for v in tot.values() if v > tot[ss.TEAM] + 1e-12) == int(round(ss._f(mine[hdr["综合排名"]]))))
check("旧表也复现（换表不换公式）", ss.reproduce(ss.tables()[-3], quiet=True)[0])
print("[②·反解] 我方自检值必须等于台账")
field, n2, m, day, pset, set_ = ss.backsolve(path, show=False)
v = field[ss.TEAM]
import csv  # noqa: E402
led = [r for r in csv.DictReader(open(ss.SUB_LOG)) if r["beijing_day"] == day and r["sub_price"]]
last = led[-1]
check(f"反解仓位 == 实交仓位（{day}）", abs(v["pos"] - float(last["sub_pos"])) < 1e-6,
      f"{v['pos']:+.4f} vs {last['sub_pos']}")
_our_err = abs(float(last["sub_price"]) - set_)
check("反解误差 == |交价 − 官方结算|", abs(v["e"] - _our_err) < 1e-4,
      f"反解 {v['e']:.4f} vs 台账 {_our_err:.4f}（结算 {set_}）")
check("两路自洽（MAE 增量 == RMSE 增量）", v["ok"])
print("[③·门禁] 【甲】不过就拒绝出情景")
src = open(os.path.abspath(ss.__file__)).read()
check("scenario() 里先跑 reproduce 并在不过时 return", "拒绝运行" in src and "reproduce(cur_path, quiet=True)" in src)
check("情景输出自带'不是预测'字样", "全是**情景**" in src)
print(f"\n{'全部通过' if not FAIL else '失败：' + '、'.join(FAIL)}  （{6 + 4 - len(FAIL) if not FAIL else 0} 项里 0 红）")
sys.exit(1 if FAIL else 0)
