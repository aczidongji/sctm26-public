#!/usr/bin/env python3
"""asian_live_backtest.py：把 M6「电子盘跳变延续」规则放到**多年小时线**上做真正的样本外体检。

为什么做这个（10/12 "做到最好" 清单 #14）：docs/03 §20 的 17/17 全在 2026-02 之后的高地缘溢价
体制内、且是 in-sample。本脚本按 `asian_check.py` 里**一模一样的 `a` 定义**
（a = 当日 UTC 00–03 最后一根小时收盘 / 前一交易日结算 − 1）重建信号，测
"a>+阈值 ⇒ 当日结算延续上涨"在**跨体制、样本外**下还成不成立，并做阈值扫描 + walk-forward。

⚠ 诚实边界 1（样本宽度）：Yahoo 小时线上限 2 年；抓取被 429 卡住时本脚本**不空等**——
它把本地已有的三份小时线（2y 全量 / 3 个月全量 / asian_check 逐日累积的缓存）合并去重，
先把手上的样本榨干再等增量。合并优先级 = 一次性全量抓取 > 逐日拼装缓存（后者含未收口的 bar）。

⚠ 诚实边界 2（这条决定结论有没有意义）：**P(ret>0 | a>thr) 高 ≠ 有 edge**。
评分窗口是 P→当日结算，而 a 本身就已经走完 P→m 这一段，"延续"里有一部分是机械的
（早上涨 2%、当天要跌回 P 以下才算猜错）。真正要回答的是**这段跳变能留住多少**，
所以本报告强制同时输出三个量：
  · 决策量：P(ret>0 | a>thr) + bootstrap CI + 置换检验 p（对照无条件基率，不是对照 50%）
  · 留成率 retention = (settle−m)/(m−P)：1=全留，0=回到电子盘起点，<0=全回吐还倒挂
  · 盘后漂移 drift = settle/m−1：m 之后到结算还走不走
半档规则"价=m"隐含 drift≈0；若 drift 系统性≠0，那该调的是**预测价**而不是仓位。

定位：影子分析，**只读数据、只出报告，绝不碰 daily.py 的任何提交数值**。

用法:
  python3 scripts/asian_live_backtest.py            # 有 2y 就用，没有就合并本地缓存跑
  python3 scripts/asian_live_backtest.py --pull     # 强制再试一次 Yahoo 2 年抓取
  python3 scripts/asian_live_backtest.py --no-pull  # 明确不抓，只用本地
输出: stdout 报告（+ 抓到时写 data/raw/bz_hourly_2y.csv）
"""
import csv
import json
import os
import random
import re
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
HRLY = os.path.join(RAW, "bz_hourly_2y.csv")
HRLY_3M = os.path.join(RAW, "bz_intraday_1h.csv")
HRLY_CACHE = os.path.join(RAW, "bz_hourly_cache.json")
# 人工下载（`ingest_manual_hourly.py` 归一化）的 2 年小时线。优先级最低：重叠 bar 一律让位给
# 已验证的 Yahoo 三份，只有它们没覆盖的日子才补进来 —— 换源先换出水平差时，质检说了算。
HRLY_MANUAL = os.path.join(RAW, "bz_hourly_manual.csv")
DAILY = os.path.join(RAW, "BZ_F_daily_max.csv")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36"
REPS = 20000


def pull_hourly():
    """Yahoo 2 年小时线；429 就退避重试，抓不到返回 None（调用方走本地合并，不空等）。"""
    last_err = None
    for attempt in range(4):
        for host in ("query1", "query2"):
            url = "https://%s.finance.yahoo.com/v8/finance/chart/BZ=F?interval=1h&range=2y" % host
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    res = json.loads(r.read().decode())["chart"]["result"][0]
                rows = [(time.strftime("%Y-%m-%d %H:%M", time.gmtime(t)), c)
                        for t, c in zip(res["timestamp"], res["indicators"]["quote"][0]["close"])
                        if c is not None]
                with open(HRLY, "w", newline="") as f:
                    w = csv.writer(f)
                    w.writerow(["ts_utc", "close"])
                    w.writerows(rows)
                return rows
            except Exception as e:
                last_err = e
        wait = 30 * (attempt + 1)
        print("  小时线抓取失败(%s)，%ds 后重试…" % (str(last_err)[:40], wait))
        time.sleep(wait)
    print("  小时线抓取最终失败(%s) → 改用本地合并样本" % str(last_err)[:60])
    return None


def _norm(ts):
    """任意来源的时间戳 → 'YYYY-MM-DD HH:MM'（UTC）。epoch 秒 / ISO Z / 空格格式都吃。"""
    ts = str(ts).strip()
    if re.fullmatch(r"\d{9,11}", ts):
        return time.strftime("%Y-%m-%d %H:%M", time.gmtime(int(ts)))
    t = ts.replace("T", " ").replace("Z", "")
    return t[:16]


def _read_csv(path):
    out = []
    if not os.path.exists(path):
        return out
    with open(path) as f:
        rd = csv.reader(f)
        next(rd, None)
        for r in rd:
            if len(r) < 2:
                continue
            try:
                out.append((r[0], float(r[-1])))
            except ValueError:
                continue
    return out


def merge_hourly():
    """小时线 → 升序 [(ts, close)]，同一 bar 冲突时信高优先级来源，并回报数据质量。"""
    srcs = [("2y全量", _read_csv(HRLY)),
            ("3月全量", _read_csv(HRLY_3M)),
            ("逐日缓存", [(_norm(k), v) for k, v in
                          (json.load(open(HRLY_CACHE)) if os.path.exists(HRLY_CACHE) else {}).items()]),
            ("人工下载", _read_csv(HRLY_MANUAL))]
    q = {}
    for name, rows in srcs:
        n_days = len({t[:10] for t, _ in rows})
        q[name] = {"bars": len(rows), "days": n_days}
    # 逐条按优先级写入：靠前的 src 先到先得，后来者只在空缺时补
    taken = {}
    conflicts = 0
    maxdiff = 0.0
    for name, rows in srcs:
        for ts0, c in rows:
            ts = _norm(ts0)
            if ts in taken:
                conflicts += 1
                prev = taken[ts][1]
                if prev:
                    maxdiff = max(maxdiff, abs(c / prev - 1))
            else:
                taken[ts] = (name, c)
    rows = sorted((ts, c) for ts, (_, c) in taken.items())
    q["_conflict"] = {"n": conflicts, "max_rel_diff_pct": round(maxdiff * 100, 3)}
    return rows, q


def load_daily():
    out = {}
    order = []
    with open(DAILY) as f:
        for row in csv.DictReader(f):
            try:
                out[row["Date"]] = float(row["Close"])
                order.append(row["Date"])
            except (KeyError, ValueError):
                continue
    return out, order


def build_signals(hourly, daily, dorder):
    """每个交易日 D：P=前一交易日结算，m=当日 UTC 00–03 末根小时收盘，a=m/P-1，ret=当日结算/P-1。"""
    asian = {}
    for ts, c in hourly:
        d, hm = ts[:10], int(ts[11:13])
        if hm < 4:
            if d not in asian or ts > asian[d][0]:
                asian[d] = (ts, c)
    idx = {d: i for i, d in enumerate(dorder)}
    sigs = []
    for d, (m_ts, m) in asian.items():
        if d not in idx:
            continue
        i = idx[d]
        if i == 0:
            continue
        P = daily[dorder[i - 1]]
        settle = daily[d]
        a = m / P - 1
        ret = settle / P - 1
        gap = m - P
        sigs.append({"date": d, "a": a, "ret": ret, "P": P, "settle": settle, "m": m,
                     "drift": settle / m - 1,
                     "retention": (settle - m) / gap if abs(gap) > 0.02 else None})
    sigs.sort(key=lambda s: s["date"])
    return sigs


def boot_ci(k, n, reps=REPS, seed=20261012):
    """二项 bootstrap 95% CI；k=0 或 k=n 时它退化成 [0,0]/[1,1] 是假的精确，
    改用单侧 Clopper-Pearson 界（18/18 的真实下界是 0.05^(1/18)=84.7%，不是 100%）。"""
    if n == 0:
        return (0.0, 0.0)
    if k == n:
        return (0.05 ** (1.0 / n), 1.0)
    if k == 0:
        return (0.0, 1.0 - 0.05 ** (1.0 / n))
    rng = random.Random(seed)
    obs = k / n
    rates = sorted(sum(1 for _ in range(n) if rng.random() < obs) / n for _ in range(reps))
    return (rates[int(0.025 * reps)], rates[int(0.975 * reps)])


def perm_p(all_rets, hits, n_sel, want, reps=REPS, seed=20261012):
    """置换检验：H0 = 电子盘跳变对当天结算方向无增量信息 ⇒ 从全体交易日里随机抽 n_sel 天，
    其"方向对"的比例 ≥ 观测值 的概率。用经验基率做零分布（**不是**假设 50%）。"""
    if n_sel == 0:
        return 1.0
    obs = hits / n_sel
    pool = [r for r in all_rets]
    rng = random.Random(seed)
    ge = 0
    for _ in range(reps):
        samp = rng.sample(pool, n_sel)
        r = sum(1 for x in samp if (x > 0 if want > 0 else x < 0)) / n_sel
        if r >= obs:
            ge += 1
    return ge / reps


def cell(sigs, thr, side):
    want = 1 if side > 0 else -1
    g = [s for s in sigs if (s["a"] > thr if side > 0 else s["a"] < -thr)]
    n = len(g)
    if n == 0:
        return None
    hits = sum(1 for s in g if (s["ret"] > 0 if want > 0 else s["ret"] < 0))
    all_rets = [s["ret"] for s in sigs]
    lo, hi = boot_ci(hits, n)
    p = perm_p(all_rets, hits, n, want)
    rets = [s["ret"] for s in g]
    rt = [s["retention"] for s in g if s["retention"] is not None]
    dr = [s["drift"] for s in g]
    return {"n": n, "rate": hits / n * 100, "lo": lo * 100, "hi": hi * 100, "p": p,
            "mean_ret": sum(rets) / n * 100,
            "median_ret": sorted(rets)[n // 2] * 100,
            "mean_retention": (sum(rt) / len(rt) * 100) if rt else None,
            "median_retention": (sorted(rt)[len(rt) // 2] * 100) if rt else None,
            "mean_drift": sum(dr) / n * 100}


def line(c):
    if c is None:
        return "%s" % ("—".rjust(40))
    ret = ("留成 %5.0f%%/中%5.0f%%" % (c["mean_retention"], c["median_retention"])
           if c["mean_retention"] is not None else "留成   n/a")
    return ("延续%5.1f%% CI[%4.1f-%4.1f] p=%.4f n=%3d | 均ret%+5.2f%% 中%+5.2f%% | %s | 漂移%+5.2f%%"
            % (c["rate"], c["lo"], c["hi"], c["p"], c["n"], c["mean_ret"], c["median_ret"],
               ret, c["mean_drift"]))


def report(sigs):
    print("=== M6 电子盘跳变延续·样本外体检（n=%d 交易日，%s..%s）==="
          % (len(sigs), sigs[0]["date"], sigs[-1]["date"]))
    base_up = sum(1 for s in sigs if s["ret"] > 0) / len(sigs) * 100
    bl, bh = boot_ci(int(round(base_up / 100 * len(sigs))), len(sigs))
    print("无条件基率：当日结算上涨 %.1f%% CI[%4.1f-%4.1f]（置换检验的零分布就是它，不是 50%%）\n"
          % (base_up, bl * 100, bh * 100))

    print("--- 阈值扫描（显著性=置换检验：随机抽同样天数能否达到这个延续率）---")
    for thr in (0.005, 0.01, 0.015, 0.02, 0.025, 0.03):
        print("  a>+%.1f%% ⇒ %s" % (thr * 100, line(cell(sigs, thr, +1))))
    print()
    for thr in (0.005, 0.01, 0.015, 0.02, 0.025, 0.03):
        print("  a<-%.1f%% ⇒ %s" % (thr * 100, line(cell(sigs, thr, -1))))

    print("\n--- 分年（2% 阈值）看体制稳健性 ---")
    for y in sorted({s["date"][:4] for s in sigs}):
        ys = [s for s in sigs if s["date"][:4] == y]
        print("  %s (n=%3d) 涨侧 %s" % (y, len(ys), line(cell(ys, 0.02, +1))))
        print("           跌侧 %s" % line(cell(ys, 0.02, -1)))

    half = len(sigs) // 2
    train, test = sigs[:half], sigs[half:]
    best_thr, best = 0.02, -1
    for thr in (0.005, 0.01, 0.015, 0.02, 0.025, 0.03):
        c = cell(train, thr, +1)
        if c and c["n"] >= 5 and c["p"] < 0.05:
            score = c["rate"] * min(c["n"], 30)
            if score > best:
                best, best_thr = score, thr
    ct = cell(test, best_thr, +1)
    print("\n--- walk-forward（训练半段只在 p<0.05 且 n≥5 里挑阈值）---")
    print("  训练半段(%s..%s)选阈值 = %.1f%%；测试半段(%s..%s) ⇒ %s"
          % (train[0]["date"], train[-1]["date"], best_thr * 100,
             test[0]["date"], test[-1]["date"], line(ct) if ct else "测试段无触发日"))

    for cap in (0.35, 0.20):
        eq, eq2 = 1.0, 1.0
        nu = nd = 0
        for s in sigs:
            if s["a"] > 0.02:
                eq *= (1 + cap * s["ret"])
                nu += 1
            if s["a"] < -0.02:
                eq2 *= (1 + (-0.10) * s["ret"])
                nd += 1
        print("\n  复利(全样本, 涨侧%d天满仓%d%% / 跌侧%d天 -10%%): 涨侧链 %.3f, 跌侧链 %.3f"
              % (nu, int(cap * 100), nd, eq, eq2))


EPS = 0.01  # ±1% 三分类判定带（官方口径，与参数表一致）


def truth(ret):
    return 1 if ret > EPS else (-1 if ret < -EPS else 0)


def w_fix_replay(pred, pos, P):
    """照抄 daily.py 的 W 守卫：仓位必须与 (采用价−锚) 严格同号，否则翻向/微移。"""
    if pos == 0.0:
        return pred, pos
    d = pred - P
    if abs(d) < 1e-9:
        return P + 0.01 * (1 if pos > 0 else -1), pos
    if (d > 0) != (pos > 0):
        return pred, (1 if d > 0 else -1) * min(0.10, max(0.02, abs(pos)))
    return pred, pos


def submit(variant, s):
    """给定变体 + 当日 (P, m, a) → 实际提交的 (采用价, 仓位)。非触发日 pos=0：
    模型基线仓位不在此重放内（那是 #18 的另一半），这里只隔离电子盘层的贡献。"""
    P, m, a = s["P"], s["m"], s["a"]
    if variant == "V0":
        return P, 0.0
    thr, jp, dp, ku, kd = variant
    if a > thr:
        return m, jp
    if a < -thr:
        return P * (1 + kd * a), dp
    return P * (1 + (ku if a > 0 else kd) * a), 0.0


VARIANTS = [
    ("V0", "纯报平（不看电子盘）", None),
    ("V1", "旧半档 2%/+20%（10/12 前现状）", (0.02, 0.20, -0.10, 1.0, 0.4)),
    ("V2", "满档 2%/+35%（10/12 拍板；10/15 起在用档 aggr 满档 0.40，此行是历史基线）", (0.02, 0.35, -0.10, 1.0, 0.4)),
    ("V3", "降阈值 1%/+20%", (0.01, 0.20, -0.10, 1.0, 0.4)),
    ("V4", "跌侧按实测留成 kd=0.2", (0.02, 0.20, -0.10, 1.0, 0.2)),
    ("V5", "1%阈值 + kd0.2", (0.01, 0.20, -0.10, 1.0, 0.2)),
    ("V6", "影子候选 kd0.5（满档）", (0.02, 0.35, -0.10, 1.0, 0.5)),
    ("V7", "影子候选 阈值1.5%（满档）", (0.015, 0.35, -0.10, 1.0, 0.4)),
    ("V8", "影子候选 阈值1.5%+kd0.5", (0.015, 0.35, -0.10, 1.0, 0.5)),
]


def replay(sigs):
    print("\n=== 实盘规则原样重放（三分类准确率 + 复利；非触发日仓位记 0，隔离电子盘层）===")
    print("%-4s %-24s %7s | %6s %6s %6s | %8s %8s %6s"
          % ("编号", "变体", "总Acc%", "押UP中", "押DN中", "押平中", "复利", "最大回撤", "均|仓|"))
    for tag, name, vp in VARIANTS:
        hit = tot = 0
        cls = {1: [0, 0], -1: [0, 0], 0: [0, 0]}   # 真实类 → [押对, 该真实类天数]
        eq, peak, dd = 1.0, 1.0, 0.0
        eqU, eqD = 1.0, 1.0
        n_up = n_dn = 0
        absum = 0.0
        for s in sigs:
            pred, pos = submit(vp, s) if vp else (s["P"], 0.0)
            pred, pos = w_fix_replay(pred, pos, s["P"])
            lab = truth(pred / s["P"] - 1)
            t = truth(s["ret"])
            tot += 1
            cls[t][1] += 1
            if lab == t:
                hit += 1
                cls[t][0] += 1
            eq *= (1 + s["ret"] * pos)
            if pos > 0:
                eqU *= (1 + s["ret"] * pos)
                n_up += 1
            elif pos < 0:
                eqD *= (1 + s["ret"] * pos)
                n_dn += 1
            peak = max(peak, eq)
            dd = max(dd, peak / eq - 1)
            absum += abs(pos)
        print("%-4s %-24s %7.1f | %5.0f%% %5.0f%% %5.0f%% | %8.3f %7.1f%% %6.3f"
              % (tag, name, hit / tot * 100,
                 cls[1][0] / cls[1][1] * 100 if cls[1][1] else 0,
                 cls[-1][0] / cls[-1][1] * 100 if cls[-1][1] else 0,
                 cls[0][0] / cls[0][1] * 100 if cls[0][1] else 0,
                 eq, dd * 100, absum / tot))
        if vp:
            print("     └ 分侧复利：做多链 %.3f（%d 天）/ 做空链 %.3f（%d 天）"
                  % (eqU, n_up, eqD, n_dn))
    print("  （真实类分布：涨 %d / 跌 %d / 平 %d 天；'押X中'=真实为该类的日子里我们押对的比例）"
          % tuple(len([s for s in sigs if truth(s["ret"]) == k]) for k in (1, -1, 0)))


def offset_sweep(sigs, thr=0.02):
    """把"涨侧 ku / 跌侧 kd 该取多少"用两个不同的目标各扫一遍——它们**不一致**，
    这正是 §20.2 定标时该写下来的东西：MAE 最优点 ≠ 三分类最优点，而分数吃的是后者。"""
    for side, nm in ((+1, "涨侧 ku"), (-1, "跌侧 kd")):
        g = [s for s in sigs if (s["a"] > thr if side > 0 else s["a"] < -thr)]
        if not g:
            continue
        print("\n--- %s 偏移扫描（a 越过 %.1f%%，n=%d 天；真实ret 均%+.2f%% 中%+.2f%%）---"
              % (nm, thr * 100, len(g),
                 sum(s["ret"] for s in g) / len(g) * 100,
                 sorted(s["ret"] for s in g)[len(g) // 2] * 100))
        print("%6s %9s %10s" % ("偏移", "MAE%", "标签Acc%"))
        meanP = sum(s["P"] for s in g) / len(g)
        best_mae = min(range(0, 105, 5),
                       key=lambda i: sum(abs(s["P"] * (1 + i / 100 * s["a"]) - s["settle"])
                                         for s in g))
        for i in range(0, 105, 10):
            k = i / 100
            ae = sum(abs(s["P"] * (1 + k * s["a"]) - s["settle"]) for s in g) / len(g)
            hit = sum(1 for s in g if truth(k * s["a"]) == truth(s["ret"])) / len(g) * 100
            print("%6.2f %9.3f %9.1f%%%s"
                  % (k, ae / meanP * 100, hit, " ←MAE最优" if i == best_mae else ""))
        print("     两个目标不一致是常态：分数吃标签Acc（±1% 带），MAE 只是参考。")


def main(argv):
    if "--pull" in argv or ("--no-pull" not in argv and not os.path.exists(HRLY)
                            and not os.path.exists(HRLY_3M) and not os.path.exists(HRLY_CACHE)):
        pull_hourly()
    hourly, q = merge_hourly()
    print("小时线合并：%d 根去重 bar" % len(hourly))
    for k, v in q.items():
        if k == "_conflict":
            print("  跨源同 bar 冲突 %d 处，最大相对差 %.3f%%（冲突时信全量抓取）"
                  % (v["n"], v["max_rel_diff_pct"]))
        else:
            print("  %-8s %5d bars / %4d 天" % (k, v["bars"], v["days"]))
    daily, dorder = load_daily()
    sigs = build_signals(hourly, daily, dorder)
    if len(sigs) < 50:
        print("信号日太少（%d），可能小时线未覆盖日线区间" % len(sigs))
        return
    report(sigs)
    replay(sigs)
    offset_sweep(sigs)


if __name__ == "__main__":
    main(sys.argv[1:])
