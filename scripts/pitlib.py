#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PIT 数据层 —— DataAgent + FeatureAgent 的初赛形态（stdlib only）。

本轮实测学到的两条纪律，固化在这里而不是散落在各个 measure_*.py：

1) **数据完整性断言**（docs/03 §14 数据质量脚注）：无重复日期、无周末行、断档登记。
   BZ=F 已知唯一真洞：2009-04-14 → 2009-05-01（17 自然日 ≈ 12 交易日），其余 >4 日的间隔
   都是常规假日（5 天窗）。断言只"报告 + 拒绝未知的大洞"，不静默插值。

2) **PIT 守卫**（docs/03 §14.4）：特征只能看到 available_at <= 决策日 的信息。
   WPSR 周三 10:30 ET ≈ 14:30 London，与 ICE Brent 日结算几乎同刻 → 发布日的决策点
   实际上吃不到它。所以 available_at 记到 **发布日的下一个交易日**；用它做当日决策
   得到的正好是我们实测到的 h=1 那一档（可交易），而 h=0 那一档（吃不到）被自然排除。
   早先没这个守卫时，1982 年的库存事件被 bisect 压到期货首日，制造出 t=17 的假象。

用法：`from pitlib import load; D = load(); D.integrity()`
"""
import bisect
import csv
import datetime as dt
import math
import os
import statistics

RAW = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "raw")
RAW = os.path.abspath(RAW)

# WPSR 里我们实测有 IC 的序列（docs/03 §14.4）
WPSR_SERIES = {
    "WTTSTUS1": "石油总量",
    "WCESTUS1": "原油 ex-SPR",
    "WDISTUS1": "馏分油",
    "WGFSTUS1": "成品汽油",
    "WKJSTUS1": "航煤",
}


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    return rows[0], rows[1:]


def iso(d):
    return d.isoformat()


def to_date(s):
    return dt.date.fromisoformat(s.strip())


def next_weekday(d):
    """WPSR：数据周五截止 → 周三发布 = +5 天；落在周末再顺延到周一。"""
    x = d + dt.timedelta(days=5)
    while x.weekday() >= 5:
        x += dt.timedelta(days=1)
    return x


class Futures:
    def __init__(self, name="BZ_F_daily_max.csv"):
        hdr, rows = read_csv(os.path.join(RAW, name))
        self.name = name
        self.dates = [r[0] for r in rows]
        self.close = [float(r[4]) for r in rows]          # Yahoo 列序 O/H/L/C
        self.open = [float(r[1]) for r in rows]
        self.high = [float(r[2]) for r in rows]
        self.low = [float(r[3]) for r in rows]
        self.idx_of = {d: i for i, d in enumerate(self.dates)}
        self.n = len(self.dates)
        self.ret = [None] + [self.close[i] / self.close[i - 1] - 1.0 for i in range(1, self.n)]

    def integrity(self, max_gap_days=10):
        """返回 (问题列表, 断档列表)。>max_gap_days 的洞视为不可接受。"""
        probs, gaps = [], []
        seen = {}
        for i, d in enumerate(self.dates):
            if d in seen:
                probs.append("重复日期 %s (行 %d/%d)" % (d, seen[d], i))
            seen[d] = i
            wd = to_date(d).weekday()
            if wd >= 5:
                probs.append("周末行 %s" % d)
        for i in range(1, self.n):
            gap = (to_date(self.dates[i]) - to_date(self.dates[i - 1])).days
            if gap > 4:
                gaps.append((self.dates[i - 1], self.dates[i], gap))
        bad = [g for g in gaps if g[2] > max_gap_days]
        return probs, gaps, bad

    def sigma_ewma(self, halflife=20.0, min_obs=40):
        """EWMA 波动率，只用 t 日及以前的收益（PIT：决策在 t 收盘）。返回长度 n 的表。"""
        lam = 0.5 ** (1.0 / halflife)
        out = [None] * self.n
        v = None
        cnt = 0
        for i in range(1, self.n):
            r = self.ret[i]
            v = r * r if v is None else lam * v + (1 - lam) * r * r
            cnt += 1
            out[i] = math.sqrt(v) if cnt >= min_obs else None   # min_obs=40：EWMA 预热的保守值，
    # 注释里的 30 是旧值；2007 年首个 10 月窗口在第 63 个交易日才出现，40 也能进回测
        return out

    def rolling_rank_cuts(self, s, cls, window=750, block=20, min_obs=400):
        """类别分布校准（docs/02 §3.1 / §5.5 的"类别分布"杠杆）。

        给定逐日信号 s 与逐日**已实现**类别 cls（+1/0/-1，由 ε 决定），
        用 t 之前 window 日的经验分布求出 s 的两个分位切点，使**预测边际 = 历史边际**。
        每 block 个交易日才重算一次（用 block 起点的信息集，保持 PIT）。
        返回 (cut_lo, cut_hi)：s<cut_lo→跌，s>cut_hi→涨，中间→平。
        """
        n = len(s)
        cut_lo = [None] * n
        cut_hi = [None] * n
        cur_lo = cur_hi = None
        for i in range(n):
            if i % block == 0:
                a = max(0, i - window)
                pairs = [(sv, cv) for sv, cv in zip(s[a:i], cls[a:i])
                         if sv is not None and cv is not None]
                if len(pairs) >= min_obs:
                    ss = sorted(p[0] for p in pairs)
                    m = float(len(pairs))
                    dn = sum(1 for p in pairs if p[1] < 0) / m
                    fl = sum(1 for p in pairs if p[1] == 0) / m
                    cur_lo = _q(ss, dn)
                    cur_hi = _q(ss, dn + fl)
            cut_lo[i] = cur_lo
            cut_hi[i] = cur_hi
        return cut_lo, cut_hi


def _q(sorted_vals, p):
    if not sorted_vals:
        return None
    p = min(1.0, max(0.0, p))
    i = int(round(p * (len(sorted_vals) - 1)))
    return sorted_vals[i]


class Wpsr:
    """EIA WPSR 周度面板 → surprise z（期望 = 发布日之前 8 年同一 ISO 周 Δ 的中位数）。

    与 scripts/measure_wpsr.py 的定义逐字一致；差别是这里**输出 available_at**，
    并把"期货序列起点之前"的丢弃逻辑换成 PIT 索引守卫。
    """

    def __init__(self, fut, series="WTTSTUS1", years=8):
        self._avail_cache = {}
        hdr, rows = read_csv(os.path.join(RAW, "eia_wpsr_weekly_stocks.csv"))
        col = hdr.index(series)
        pts = []
        for r in rows:
            v = r[col].strip()
            if v:
                try:
                    pts.append((r[0], float(v)))
                except ValueError:
                    pass
        self.series = series
        self.label = WPSR_SERIES.get(series, series)
        # Δ 按数据日（周五）排列
        deltas = []
        for i in range(1, len(pts)):
            d0, x0 = pts[i - 1]
            d1, x1 = pts[i]
            if x0 > 0 and x1 > 0:
                deltas.append((d1, math.log(x1 / x0), to_date(d1).isocalendar()[1]))
        by_week = {}
        for d, dl, wk in deltas:
            by_week.setdefault(wk, []).append((d, dl))
        for wk in by_week:
            by_week[wk].sort()

        events = []          # (数据日, 发布日)
        for i, (d, dl, wk) in enumerate(deltas):
            hist = [hdl for hd, hdl in by_week[wk]
                    if _years_between(hd, d) > 0 and _years_between(hd, d) <= years]
            if len(hist) < 4:
                continue
            exp = statistics.median(hist)
            sd = statistics.pstdev(hist)
            if sd <= 1e-9:
                continue
            events.append((d, iso(next_weekday(to_date(d))), (dl - exp) / sd))
        self.events = events                      # (data_date, release_date, z)
        self.fut = fut

    def z_available_at(self, decision_index):
        """决策日 fut.dates[decision_index] 能看到的最近一次发布的 z（含其 available_at 守卫）。

        available_at = 发布日之后的第一个期货交易日（≈ 发布次日），
        返回 (决策日索引, z, 数据日, 发布日)。不可用 → (None, None, None, None)。

        【10/04 组委会答复后结案】截止时刻 = **T+1 日 12:00 北京**（docs/02 §4.3）。
        发布 10:30 ET = 北京 22:30/23:30，**落在次一交易日提交窗口之前、发布当天窗口之后**
        ⇒ 本函数"发布日次一交易日"的保守假设与实际时点**一致**，§15.8 的 10 月窗口 IC 不需重算。
        仍存的时区风险：美国 2026-11-01 结束夏令时后整体后移 1 小时，但结论不变
        （北京 23:30 < 次日 12:00）。
        """
        if decision_index < 0 or decision_index >= self.fut.n:
            return None, None, None, None
        day = self.fut.dates[decision_index]
        lo, hi = 0, len(self.events)
        while lo < hi:                          # 二分最后一个 avail_idx <= decision_index
            mid = (lo + hi) // 2
            if self.avail_idx(mid) <= decision_index:
                lo = mid + 1
            else:
                hi = mid
        k = lo - 1
        if k < 0:
            return None, None, None, None
        # 太旧不用（超过 14 自然日 = 已经不是"这周的库存"）
        gap = (to_date(day) - to_date(self.events[k][1])).days
        if gap > 14:
            return None, None, None, None
        return decision_index, self.events[k][2], self.events[k][0], self.events[k][1]

    def avail_idx(self, k):
        """第 k 个事件在期货时间轴上的 available_at 索引；期货起点之前 → -1（PIT 守卫）。"""
        d = self._avail_cache.get(k)
        if d is None:
            d = self._next_td(self.events[k][1])
            self._avail_cache[k] = d
        return d

    def _next_td(self, day):
        i = bisect.bisect_left(self.fut.dates, day)
        if i >= self.fut.n:
            return -1
        # 需要顺延 >10 天 = 期货序列还没开始 / 跨了长假 → 视为不可用，绝不"压到首日"
        if (to_date(self.fut.dates[i]) - to_date(day)).days > 10:
            return -1
        return i


def _years_between(d_from, d_to):
    return (to_date(d_to) - to_date(d_from)).days / 365.25


class Data:
    def __init__(self, futures="BZ_F_daily_max.csv", wpsr_series=("WTTSTUS1", "WCESTUS1")):
        self.fut = Futures(futures)
        self.wpsr = {}
        for s in wpsr_series:
            try:
                self.wpsr[s] = Wpsr(self.fut, s)
            except FileNotFoundError:
                pass
        self.sigma = self.fut.sigma_ewma()

    def mom(self, lag):
        c = self.fut.close
        out = [None] * self.fut.n
        for i in range(lag, self.fut.n):
            if c[i - lag] > 0:
                out[i] = c[i] / c[i - lag] - 1.0
        return out

    def norm_by_trailing(self, xs, window=500, min_obs=250):
        """用 t **之前**（不含 t）最多 window 个观测的 stdev 归一，保持 PIT。"""
        n = len(xs)
        out = [None] * n
        hist = []                              # 已看过的观测（None 已剔除）
        s = ss = 0.0
        from collections import deque
        q = deque()
        for i in range(n):
            if len(q) > window:
                old = q.popleft()
                s -= old
                ss -= old * old
            sd = None
            if len(q) >= min_obs:
                mu = s / len(q)
                var = max(0.0, ss / len(q) - mu * mu)
                sd = math.sqrt(var)
            if xs[i] is not None and sd is not None and sd > 1e-9:
                out[i] = xs[i] / sd
            if xs[i] is not None:              # t 自身在计算完之后才入窗
                v = xs[i]
                q.append(v)
                s += v
                ss += v * v
        return out

    def calendar_window(self, y0, y1, md0="10-11", md1="11-07"):
        """同构窗口：每年 [10-11, 11-07] 区间内的交易日索引列表（docs/03 §6）。"""
        out = []
        for y in range(y0, y1 + 1):
            a = "%d-%s" % (y, md0)
            b = "%d-%s" % (y, md1)
            idx = [i for i, d in enumerate(self.fut.dates) if a <= d <= b]
            if idx:
                out.append((y, idx))
        return out


def load(**kw):
    return Data(**kw)


if __name__ == "__main__":
    D = load()
    probs, gaps, bad = D.fut.integrity()
    print("期货序列 %s: n=%d  重复/周末问题=%d  断档(>4日)=%d  不可接受(>%d 日)=%d"
          % (D.fut.name, D.fut.n, len(probs), len(gaps), 10, len(bad)))
    for p in probs[:5]:
        print("  !!", p)
    for g in sorted(gaps, key=lambda x: -x[2])[:5]:
        print("  gap", g)
    for k, w in D.wpsr.items():
        ok = sum(1 for i in range(len(w.events)) if w.avail_idx(i) >= 0)
        print("WPSR %-9s %-8s 事件=%d  在期货轴上可用=%d" % (k, w.label, len(w.events), ok))
        last = D.fut.n - 2
        print("   最后一个决策日 %s 可见: %s" % (D.fut.dates[last], w.z_available_at(last)[1:]))
    wins = D.calendar_window(2007, 2025)
    print("同构 10 月窗口: %d 个, 每窗天数 %s" % (len(wins), sorted({len(i) for _, i in wins})))
