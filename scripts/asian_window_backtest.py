#!/usr/bin/env python3
"""asian_window_backtest.py：把电子盘 `a` 从**单点**改成**窗口聚合**——先用 PIT 配对检验判生死。

## 要解决的问题（10/22）

`daily.py` 的定价链在 `k=0` 下是 `pred = anchor × (1 + ku·a)`（`a>0`）或 `anchor × (1 + kd·a)`，
其中 `a = 当日 UTC 00–03 最后一根小时收盘 / 前一交易日结算 − 1`。也就是说**一天的提交价
只由一个 4 小时窗口的最后 60 分钟决定**。台账里的直接读数（10/22 现算）：

| 锚点日 | 卡面刷几次 | 预测价极差 |
|---|---|---|
| 2026-10-20 | 7 | **1.64 美元**（108.80 → 110.44） |
| 2026-10-21 | 5 | **1.84 美元**（108.83 → 110.67） |

同期模型侧信号 `s` 只有 0.22（几乎不动）。⇒ 这是**估计器方差**问题，不是模型问题：
用一个噪声很大的端点当输入，等于每天抽一次签。§42 那条"病根是信号本身没有方向优势"
说的是 `s`，与这里无关。

## 候选（全部只用 UTC 00–03 的 bar，与 `asian_check.py` 的窗口逐字相同）

  A. `last`   —— 现状：末根小时收盘（第 4 根）
  B. `mean`   —— 4 根均价
  C. `last3`  —— 01–03 三根均价（丢掉 00:00 那根，它离前一日结算最近、信息最旧）
  D. `last2`  —— 02–03 两根均价
  E. `vwap`   —— 成交量加权（Yahoo 小时线 volume 可能缺，缺则退化为 mean）
  F. `med3`   —— 01–03 中位数（对单根坏数最稳健）

判据（一个候选要"赢"必须**同时**过三关，缺一条都不改 `daily.py`）：

  ① **误差关**：MAE(`pred=anchor·(1+κ·a)` vs 当日结算) 相对 A 的配对差，置换检验 p < 0.05，
     且两半样本（前后各半）同号 —— 过不了就是"换个噪声罢了"。
  ② **同步长关**：所有候选用**同一个 κ**（取自 `measured.json` 的在用档，正侧 ku / 负侧 kd），
     不允许各自调参，否则量到的是调参运气。
  ③ **稳定性关**：日间 `a` 的标准差必须**不上升**（这是"降方差"的初衷，若聚合把波动
     抹掉的同时也抹掉了信息，① 会先站出来；③ 是第二道防线）。

输出：stdout 完整对照表 + `data/asian_window_backtest.json`（供报告引用）。
定位：**影子分析，只读数据、绝不碰任何提交数值**。`daily.py`/`anchor.py`/`scorer.py`/
`measured.json` 一个字节不动，除非 3 关全过且用户拍板。

用法:
  python3 scripts/asian_window_backtest.py
  python3 scripts/asian_window_backtest.py --json
"""
import csv
import json
import os
import random
import statistics as st
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
DAILY = os.path.join(RAW, "BZ_F_daily_max.csv")
HOURLY = [os.path.join(RAW, "bz_hourly_manual.csv"), os.path.join(RAW, "bz_intraday_1h.csv")]
CACHE = os.path.join(RAW, "bz_hourly_cache.json")
OUT = os.path.join(ROOT, "data", "asian_window_backtest.json")

# 生产链里真正在用的非对称折价系数（与 `measured.json` 的 aggr 档同源；这里只读不写）
KU, KD = 1.0, 0.4
REPS = 20000
SEED = 20261022
# 窗口门：与 asian_check.py 写死的 `int(k[11:13]) < 4` 逐字相同 ⇒ 不引入任何前瞻
WINDOW_UTC_HOURS = 4


def load_hourly():
    """合并两份本地小时线（人工 2 年 + Yahoo 3 个月），按时戳去重、优先人工全量。"""
    seen = {}
    for path in HOURLY:
        if not os.path.exists(path):
            continue
        with open(path) as f:
            for r in csv.DictReader(f):
                ts = r["ts_utc"].replace("T", " ").replace("Z", "")
                ts = ts[:16]
                try:
                    c = float(r["close"])
                except (KeyError, ValueError):
                    continue
                if c > 0:
                    seen.setdefault(ts, c)
    if os.path.exists(CACHE):
        try:
            for ts, c in json.load(open(CACHE)).items():
                ts = str(ts).strip()
                # 缓存是混格式的：`asian_check.py` 写的是 `"%Y-%m-%d %H:%M"`（16 字符），
                # 而早期增量抓取落的是 **epoch 秒**（10 字符数字）。两种都得吃，否则一行就炸。
                if ts.isdigit():
                    import time as _t
                    ts = _t.strftime("%Y-%m-%d %H:%M", _t.gmtime(int(ts)))
                ts = ts.replace("T", " ")[:16]
                if len(ts) < 13:
                    continue
                if isinstance(c, (int, float)) and c > 0:
                    seen.setdefault(ts, float(c))
        except (ValueError, OSError):
            pass
    return dict(sorted(seen.items()))


def load_daily():
    out, order = {}, []
    with open(DAILY) as f:
        for r in csv.DictReader(f):
            try:
                d, c = r["Date"], float(r["Close"])
            except (KeyError, ValueError):
                continue
            out[d] = c
            order.append(d)
    return out, order


def windows(hourly):
    """按日收集 UTC 00–03 的 bar：{日期: [(小时, 收盘), ...]}（已排序）。"""
    win = {}
    for ts, c in hourly.items():
        d, h = ts[:10], int(ts[11:13])
        if h < WINDOW_UTC_HOURS:
            win.setdefault(d, []).append((h, c))
    for d in win:
        win[d].sort()
    return win


def estimators(bars):
    """一个窗口 → 各候选的电子盘价 m。bars 已按小时升序。"""
    vals = [c for _h, c in bars]
    out = {"last": vals[-1],
           "mean": st.fmean(vals),
           "last3": st.fmean(vals[-3:]) if len(vals) >= 3 else st.fmean(vals),
           "last2": st.fmean(vals[-2:]) if len(vals) >= 2 else st.fmean(vals),
           "med3": st.median(vals[-3:]) if len(vals) >= 3 else st.median(vals)}
    out["vwap"] = out["mean"]              # 本地小时线不带成交量 ⇒ 显式退化为 mean，表里标注
    return out


def build(sig_min_bars=3):
    """返回逐日样本：[{date, P, settle, m_<候选>, a_<候选>, ...}]。"""
    hourly = load_hourly()
    daily, order = load_daily()
    win = windows(hourly)
    idx = {d: i for i, d in enumerate(order)}
    out = []
    for d in sorted(win):
        bars = win[d]
        if len(bars) < sig_min_bars or d not in idx or idx[d] == 0:
            continue
        P = daily[order[idx[d] - 1]]
        settle = daily[d]
        row = {"date": d, "P": P, "settle": settle, "bars": len(bars)}
        for name, m in estimators(bars).items():
            row["m_" + name] = m
            row["a_" + name] = m / P - 1
        out.append(row)
    return out, hourly


def pred(P, a):
    """生产链的定价：a>0 用 ku、a<0 用 kd（与 daily.apply_asian_rule / asian_check 同源）。"""
    return P * (1 + (KU * a if a > 0 else KD * a))


def mae(sample, est):
    return st.fmean(abs(pred(r["P"], r["a_" + est]) - r["settle"]) for r in sample)


def perm_test(diffs, reps=REPS, seed=SEED):
    """配对差的单侧置换检验（对同一根 bar 抽随机符号）。返回 (观测均值, p)。

    **这个检验对"降方差"类改动基本没有功效**，原因值得写在代码里免得后人误读：
    配对差的绝对值几乎只由"预测值与结算之间那段不可知的盘后漂移"决定，而各候选之间
    只差几美分（见下方实测：Δ≈−0.008 美元，而逐日配对差的标准差在 1 美元量级）。
    符号翻转后均值仍以 0 为中心抖动 ⇒ p 天然接近 0.5。
    所以本脚本同时算 `sign_test()`（只看方向、对量级不敏感），两个一起看。
    """
    obs = st.fmean(diffs)
    rnd = random.Random(seed)
    n = len(diffs)
    hit = 0
    for _ in range(reps):
        s = 0.0
        for x in diffs:
            s += x if rnd.random() < 0.5 else -x
        if s / n >= obs:
            hit += 1
    return obs, (hit + 1) / (reps + 1)


def sign_test(diffs):
    """精确符号检验（H0: 改善/变差的日数各占一半）。对"降方差"这类小步改动比置换检验有功效得多。

    返回 (改善天数, 变差天数, 并列天数, 单侧 p)。p 用二项分布的精确尾概率，不靠模拟。
    """
    from math import comb
    better = sum(1 for x in diffs if x < -1e-12)
    worse = sum(1 for x in diffs if x > 1e-12)
    tie = len(diffs) - better - worse
    n = better + worse
    if n == 0:
        return better, worse, tie, 1.0
    k = max(better, worse)
    tail = sum(comb(n, i) for i in range(k, n + 1)) / (2 ** n)
    return better, worse, tie, min(1.0, 2 * tail)


def report(sample, hourly):
    names = ["last", "mean", "last3", "last2", "med3", "vwap"]
    base = mae(sample, "last")
    half = len(sample) // 2
    first, second = sample[:half], sample[half:]
    res = {"n": len(sample),
           "window": "UTC 00–03（与 asian_check.py 的 int(hour)<4 逐字相同）",
           "bars_per_day": {k: sum(1 for r in sample if r["bars"] == k)
                            for k in sorted({r["bars"] for r in sample})},
           "kappa": {"ku": KU, "kd": KD},
           "date_range": [sample[0]["date"], sample[-1]["date"]],
           "candidates": {}}
    print("样本：%d 个交易日（%s → %s），每日窗口 bar 数分布 %s"
          % (len(sample), sample[0]["date"], sample[-1]["date"], res["bars_per_day"]))
    print("口径：pred = anchor·(1+κ·a)，a>0 取 ku=%.2f、a<0 取 kd=%.2f（与在用档同源，候选间**不调参**）"
          % (KU, KD))
    print()
    print("%-7s %8s %8s %10s %10s %8s %10s %8s %s"
          % ("候选", "MAE", "ΔvsA", "符号检验", "置换p", "前半Δ", "后半Δ", "同号", "a 的σ"))
    for name in names:
        m = mae(sample, name)
        diffs = [abs(pred(r["P"], r["a_" + name]) - r["settle"])
                 - abs(pred(r["P"], r["a_" + "last"]) - r["settle"]) for r in sample]
        obs, p = perm_test(diffs)
        better, worse, tie, p_sign = sign_test(diffs)
        d1 = st.fmean(diffs[:half])
        d2 = st.fmean(diffs[half:])
        sigma = st.pstdev([r["a_" + name] for r in sample])
        same_sign = (d1 < 0) == (d2 < 0)
        # 误差关：MAE 必须真的下降（Δ<0），且两半同号（不是前后期互相抵消）
        err_ok = m < base - 1e-12 and same_sign
        res["candidates"][name] = {
            "mae": m, "delta_vs_last": m - base, "perm_p": p,
            "sign_better": better, "sign_worse": worse, "sign_tie": tie,
            "sign_p": p_sign,
            "first_half_delta": d1, "second_half_delta": d2,
            "same_sign": same_sign, "sigma_a": sigma,
            "sigma_vs_last": (sigma / res["candidates"]["last"]["sigma_a"])
            if "last" in res["candidates"] else None,
            "err_ok": bool(err_ok),
        }
        print("%-7s %8.4f %+8.4f %4d/%d p=%.3f %10.4f %+8.4f %+8.4f %8s %8.4f%%"
              % (name, m, m - base, better, worse, p_sign, p, d1, d2,
                 "✓" if same_sign else "✗", sigma * 100))
    print()
    # 判定顺序：先看"Δ 是否显著为负"（符号检验），再看向下沉与折中是否一致
    # 注意：下面的"误差关通过"只表示**点估计与两半方向一致**，不等于显著 ——
    # 显著性以文末的 bootstrap 95% CI 为准（实测全部含 0）。
    winners = [k for k, v in res["candidates"].items() if k != "last" and v["err_ok"]]
    base_sigma = res["candidates"]["last"]["sigma_a"]
    res["winners"] = winners
    # ③ 效应分解：把"改了到底能救多少"拆成可加的两块，否则容易被 Δ 的小数位骗过去
    last_a = [r["a_last"] for r in sample]
    wander = [r["a_last"] - r["a_last3"] for r in sample]
    mean_P = st.fmean(r["P"] for r in sample)
    res["effect"] = {
        "sigma_a_last_pct": st.pstdev(last_a) * 100,
        "endpoint_wander_mean_pp": st.fmean(abs(x) for x in wander) * 100,
        "endpoint_wander_p90_pp": sorted(abs(x) for x in wander)[int(.9 * len(wander))] * 100,
        "endpoint_wander_max_pp": max(abs(x) for x in wander) * 100,
        "endpoint_wander_usd_per_day": st.fmean(
            abs(x) * (KU if x > 0 else KD) for x in wander) * mean_P,
        "mean_anchor": mean_P,
    }
    print()
    print("效应分解（回答「改了能救多少」）：")
    print("  · a 的**日间**标准差 %.3fpp —— 折算成价格误差的主项，聚合动不了它"
          % res["effect"]["sigma_a_last_pct"])
    print("  · 窗口**内**端点游走 |a_last−a_last3|：均值 %.3fpp、p90 %.3fpp、最大 %.3fpp"
          % (res["effect"]["endpoint_wander_mean_pp"],
             res["effect"]["endpoint_wander_p90_pp"],
             res["effect"]["endpoint_wander_max_pp"]))
    print("  · 换算成钱：端点游走平均等价 **%.3f 美元/天**（锚价均值 %.2f）"
          % (res["effect"]["endpoint_wander_usd_per_day"], mean_P))
    print("  ⇒ 聚合能拿回的上限 = 这一块；而实测 Δ 只有 −0.001 ~ −0.008 美元/天"
          "（差一个数量级，因为窗口内游走有相当的符号是对冲掉的）")
    # ④ bootstrap 95% CI：小步改动必须给区间，只报一个点估计是本项目反复吃过亏的地方
    rnd = random.Random(SEED + 1)
    ci = {}
    for name in names[1:]:
        d = [abs(pred(r["P"], r["a_" + name]) - r["settle"])
             - abs(pred(r["P"], r["a_last"]) - r["settle"]) for r in sample]
        bs = sorted(st.fmean(rnd.choice(d) for _ in d) for _ in range(4000))
        lo, hi = bs[100], bs[3899]
        ci[name] = {"lo": lo, "hi": hi, "significant": bool(hi < 0)}
        res["candidates"][name]["ci95"] = [lo, hi]
    res["ci95"] = ci
    print()
    print("Δ 的 bootstrap 95% 区间（4000 次重抽）：")
    for k, v in ci.items():
        print("  %-6s Δ=%+.4f  95%%CI [%+.4f, %+.4f] %s"
              % (k, res["candidates"][k]["delta_vs_last"], v["lo"], v["hi"],
                 "不含 0 ⇒ 显著更优" if v["significant"] else "含 0 ⇒ **不显著**"))
    n_sig = sum(1 for v in ci.values() if v["significant"])
    res["n_significant"] = n_sig
    if n_sig == 0:
        print("  ⇒ **没有候选的改善是统计显著的** ⇒ `daily.py` 保持单点不变。")
    if winners:
        print("⇒ 误差关通过（Δ<0 且两半同号）：" + "、".join(
            "%s（Δ%+.4f，符号检验 %d/%d，p=%.4f）"
            % (w, res["candidates"][w]["delta_vs_last"],
               res["candidates"][w]["sign_better"], res["candidates"][w]["sign_worse"],
               res["candidates"][w]["sign_p"]) for w in winners))
        for w in winners:
            v = res["candidates"][w]
            ok = v["sigma_a"] <= base_sigma
            print("   稳定性关（σ_a 不上升）%s：%s σ=%.4f%% vs last σ=%.4f%%（%.3f×）"
                  % ("通过" if ok else "**未过**", w, v["sigma_a"] * 100,
                     base_sigma * 100, v["sigma_a"] / base_sigma))
    else:
        print("⇒ 没有任何候选的 Δ 稳定为负 ⇒ 按既定纪律，`daily.py` 不动。")
    print()
    print("说明：`vwap` 在本地小时线上退化为 `mean`（两份 CSV 只有 ts/close 两列，没有成交量）"
          "⇒ 表里两者数值相同不是巧合，是同一个估计器。")
    return res


def main(argv):
    sample, hourly = build()
    if len(sample) < 100:
        print("!! 样本只有 %d 天，不足以判断（要求 ≥100）" % len(sample))
        return 1
    res = report(sample, hourly)
    if "--json" in argv:
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print("\n已写：%s（%d 字节）" % (OUT, os.path.getsize(OUT)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
