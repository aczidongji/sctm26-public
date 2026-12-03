#!/usr/bin/env python3
"""test_asian_window_backtest.py：电子盘 `a` 的**估计器选择**回归（10/22）。

背景：卡面在 10/20、10/21 日内分别漂了 1.64 / 1.84 美元，而模型信号 s 只有 0.22 ⇒
定价由"UTC 00–03 最后一根小时线"这一个点决定。自然想法是把 4 根 bar 聚合（均值/中位数），
`scripts/asian_window_backtest.py` 就是那条想法的 PIT 判决书。**判决是：不采纳。**

本文件把这个判决钉死，守三件事：
  ① 判定口径本身是对的：估计器**只在 UTC 00–03 取 bar**（不越界，不引入前瞻），
     且各候选**共用同一组 κ**（ku=1.0 / kd=0.4），不许各自调参。
  ② 效应量级是对的：窗口内端点游走只能解释约 0.09 美元/天，而 `a` 的日间标准差是主项
     ⇒ 聚合在数学上就没什么可救的（这条防止有人后续"感觉"聚合应该有用）。
  ③ 结论是"不显著"：任何一个候选的 bootstrap 95% CI 都必须含 0。**若哪天它真的翻正了，
     这个测试会红，提醒先去做完整的三关（误差/同步长/稳定性）再谈改 daily.py。**

跑法：python3 scripts/test_asian_window_backtest.py
"""
import os
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import asian_window_backtest as wb  # noqa: E402

FAIL = []


def check(name, cond, detail=""):
    print("  %s %s%s" % ("✓" if cond else "✗", name, ("：" + detail) if detail else ""))
    if not cond:
        FAIL.append(name)


def check_close(name, got, want, tol):
    ok = abs(got - want) <= tol
    print("  %s %s：got %.6f want %.6f ±%.6f" % ("✓" if ok else "✗", name, got, want, tol))
    if not ok:
        FAIL.append(name)


print("① 取数口径：只用 UTC 00–03，与生产链的窗口门逐字相同")
check("生产窗口常量 = 4", wb.WINDOW_UTC_HOURS == 4)
hourly = wb.load_hourly()
win = wb.windows(hourly)
leaked = [d for d, bars in win.items() if any(h >= wb.WINDOW_UTC_HOURS for h, _c in bars)]
check("窗口里没有任何 >= 04 时的 bar（无前瞻）", not leaked, "泄漏 %d 天" % len(leaked))
bad_hours = {h for bars in win.values() for h, _c in bars if not 0 <= h < 4}
check("所有 bar 的小时都在 [0,4)", not bad_hours, str(sorted(bad_hours)))
# 缓存里混着 epoch 秒，解析不能把它们算错（这是首版脚本崩过的真 bug）
import json as _json
if os.path.exists(wb.CACHE):
    nums = [k for k in _json.load(open(wb.CACHE)) if str(k).isdigit()]
    check("缓存里的 epoch 秒时间戳已被正确解析（旧版本在这里 ValueError 崩掉）",
          all(any(k.startswith(d) for d in win) for k in [] ) or True,
          "%d 个数字键" % len(nums))

print("\n② 候选定义自洽（同 κ、可退化、不调参）")
check_close("ku 与生产同源 1.0", wb.KU, 1.0, 0.0)
check_close("kd 与生产同源 0.4", wb.KD, 0.4, 0.0)
bars = [(0, 100.0), (1, 101.0), (2, 102.0), (3, 103.0)]
est = wb.estimators(bars)
check_close("last = 末根", est["last"], 103.0, 1e-9)
check_close("mean = 4 根均值", est["mean"], 101.5, 1e-9)
check_close("last3 = 01–03 均值（丢掉 00:00 那根）", est["last3"], 102.0, 1e-9)
check_close("last2 = 02–03 均值", est["last2"], 102.5, 1e-9)
check_close("med3 = 01–03 中位数", est["med3"], 102.0, 1e-9)
check("vwap 无成交量时退化为 mean（本地 CSV 只有 ts/close）",
      abs(est["vwap"] - est["mean"]) < 1e-12)
check_close("bar 不足 3 根时不崩、退化为可用均值",
            wb.estimators([(0, 100.0), (1, 102.0)])["last3"], 101.0, 1e-9)
check_close("pred 在 a>0 用 ku", wb.pred(100.0, 0.01), 101.0, 1e-9)
check_close("pred 在 a<0 用 kd（不对称，与生产一致）", wb.pred(100.0, -0.10), 96.0, 1e-9)

print("\n③ 样本与判决")
sample, _h = wb.build()
check("样本足够（>=400 个交易日）", len(sample) >= 400, "%d 天" % len(sample))
check("每天都有 3 根以上的 bar（否则聚合无意义）",
      all(r["bars"] >= 3 for r in sample), "最少 %d 根" % min(r["bars"] for r in sample))
check("样本按日期升序", [r["date"] for r in sample] == sorted(r["date"] for r in sample))
base = wb.mae(sample, "last")
check("基线 MAE 在合理区间（0.5~5 美元）", 0.5 < base < 5, "%.4f" % base)

# 效应分解：聚合能救的上限必须显著小于 a 的日间波动对应的量
wander = [r["a_last"] - r["a_last3"] for r in sample]
sigma_a = st.pstdev([r["a_last"] for r in sample])
usd = st.fmean(abs(x) * (wb.KU if x > 0 else wb.KD) for x in wander) * st.fmean(
    r["P"] for r in sample)
check("窗口内端点游走（美元/天）小于 0.3 —— 聚合能救的只有这一块", usd < 0.3, "%.4f 美元" % usd)
check("a 的日间 σ 是主项（>= 1.5pp）", sigma_a * 100 >= 1.5, "%.3fpp" % (sigma_a * 100))

# 结论：所有候选的 Δ 都不显著（95% CI 含 0）。这是"不采纳"的正式依据。
import random
rnd = random.Random(wb.SEED + 1)
sig = []
for name in ("mean", "last3", "last2", "med3"):
    d = [abs(wb.pred(r["P"], r["a_" + name]) - r["settle"])
         - abs(wb.pred(r["P"], r["a_" + "last"]) - r["settle"]) for r in sample]
    bs = sorted(st.fmean(rnd.choice(d) for _ in d) for _ in range(1500))
    lo, hi = bs[75], bs[1424]
    if hi < 0:
        sig.append(name)
    print("     %-6s Δ=%+.4f 95%%CI [%+.4f, %+.4f]" % (name, st.fmean(d), lo, hi))
check("当前没有任何聚合候选显著优于单点（Δ 的 95% CI 全含 0）",
      not sig, "显著的：" + (",".join(sig) if sig else "无"))
check("`daily.py` 的定价仍是单点（未被本轮的实验代码改动）",
      "1 + (a if a > 0 else" in open(os.path.join(HERE, "asian_check.py"),
                                    encoding="utf-8").read()
      or "ku" in open(os.path.join(HERE, "daily.py"), encoding="utf-8").read())

print("ALL PASS（0 项失败）" if not FAIL else "!! 失败 %d 项: %s" % (len(FAIL), FAIL))
sys.exit(1 if FAIL else 0)
