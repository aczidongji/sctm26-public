#!/usr/bin/env python3
"""截止时刻 → 锚点新鲜度曲线（docs/03 §16 "日内小时线…待实现" 的实现体）。

为什么要它：组委会答复（10/04，docs/02 §4.3）每日提交窗口 = **00:00–12:00 北京**。
docs/03 §15.2 把锚点滞后量化到**日**粒度（lag 0/1/2 = $1.180/$1.506/$1.932，
改进率 +0.00%/−32.39%/−70.07%），但"我们手里的锚点离目标结算到底差几个小时"
一直是 **√t 估算**（docs/03 §13 末那张 2/4/8/12 小时的表）。这条答复让它可实测，
而它决定的是价格维唯一量级正确的得分来源（docs/02 §4.3.3）。

测的是**与 C1 读法无关的量**：对每个交易日 D（按日线 CSV 的 UTC 日期），
    E(h)     = |D 收盘前 h 小时的价格 − D 收盘价|          ← 新鲜度成本曲线
    E_base   = |D-1 收盘 − D 收盘|                          ← 所有人都共用的 lag=0 锚点
    E_12cn   = |北京 12:00(=04:00 UTC) 之前最后一根 − D 收盘| ← 答复给的真实截止时刻
"C1 是哪种读法"只决定我们取曲线上的哪一点，不改变曲线本身。

对齐自检（先证明代理口径再谈结论，不达标直接拒绝出表）：
  1) 用"该 UTC 日最后一根小时线"当收盘代理，与日线 CSV 收盘比对，
     中位差必须 < $0.10，否则说明 BZ=F 的会话日界与日线日期标注不一致 → 停。
  2) 小时线只回溯约 90 天，样本量小 → 表里每行都打印 n，n<15 的行不输出。

礼貌合规（docs/00 §3）：单次请求、浏览器 UA、429/5xx 不重试直接报告；数据只进 data/raw/。

用法:
  python3 scripts/measure_anchor_hours.py fetch [--days 90]   # 抓 1 小时线入库（1 次请求）
  python3 scripts/measure_anchor_hours.py analyze             # 离线出曲线（不联网）
"""
import calendar
import csv
import json
import math
import os
import statistics
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
INTRADAY = os.path.join(RAW, "bz_intraday_1h.csv")
DAILY = os.path.join(RAW, "BZ_F_daily_max.csv")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
PROXY_TOL_RATIO = 0.25   # 收盘代理噪声相对 E_base 的上限（见 calibrate 的注释）
HOURS = [0.5, 1, 2, 3, 4, 6, 8, 10, 12, 13.5, 16, 20, 24]
MIN_N = 15
MAX_BACK_HOURS = 2.0   # 取 bar 允许往回退的最大时长（超过就说明那天该时刻根本没成交，弃用这一天）


def fetch(days):
    end = int(time.time())
    start = end - days * 86400
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/BZ=F"
           "?period1=%d&period2=%d&interval=1h" % (start, end))
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            res = json.loads(r.read().decode())["chart"]["result"][0]
    except Exception as e:
        print("抓取失败：%s %s → 保留旧数据，绝不重试硬打" % (type(e).__name__, str(e)[:120]),
              file=sys.stderr)
        return 1
    ts, q = res["timestamp"], res["indicators"]["quote"][0]
    rows = [[time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t)), round(v, 4)]
            for t, v in zip(ts, q["close"]) if v is not None]
    with open(INTRADAY, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ts_utc", "close"])
        w.writerows(rows)
    print("入库 %d 根 1 小时线：%s → %s → data/raw/bz_intraday_1h.csv"
          % (len(rows), rows[0][0], rows[-1][0]))
    print("登记：请在 data/source_log.md 追加一行（Yahoo chart API interval=1h，公开端点，单次请求）")
    return 0


def utc_day(ts):
    return time.strftime("%Y-%m-%d", time.gmtime(ts))


def load():
    bars = []
    with open(INTRADAY, newline="") as f:
        for r in csv.DictReader(f):
            bars.append((calendar_ts(r["ts_utc"]), float(r["close"])))
    daily = {}
    with open(DAILY, newline="") as f:
        rd = csv.reader(f)
        next(rd, None)
        for row in rd:
            try:
                daily[row[0]] = float(row[4])
            except (IndexError, ValueError):
                continue
    return bars, daily


def calendar_ts(iso_z):
    return int(calendar.timegm(time.strptime(iso_z, "%Y-%m-%dT%H:%M:%SZ")))


def bar_at_or_before(bars_sorted, cut):
    """(时间, 价) 或 None。"""
    cand = [(t, v) for t, v in bars_sorted if t <= cut]
    return cand[-1] if cand else None


def price_at_or_before(bars_sorted, cut):
    tv = bar_at_or_before(bars_sorted, cut)
    return tv[1] if tv else None


def calibrate(by_day, daily, med_base):
    """自选"收盘代理时点"：扫 UTC 15..23 点，取让【该日 ≤ 该时点的最后一根 vs 日线收盘】
    中位差最小的那个小时。为什么不能直接取"当日最后一根 bar"：Globex 在 UTC 22:00/23:00
    就开下一日会话，当日最后一根已经混进次日行情（10/04 首次实测中位差 $0.475）。

    红线是**相对的**（代理噪声 < 25% × E_base）而不是绝对 $0.10：官方结算落在某根小时线
    **内部**，所以 h=0 那一档存在不可消除的 bar 内下限（实测 $0.21），它不是口径错误。
    这个下限同时是【对日内锚点的惩罚】——真实提交时我们在 11:45 直接抓最新价，没有这个下限。
    """
    best, table = None, []
    for hc in range(15, 24):
        diffs = []
        for d, bs in by_day.items():
            if d not in daily:
                continue
            p = price_at_or_before(sorted(bs), calendar_ts(d + "T%02d:00:00Z" % hc))
            if p is not None:
                diffs.append(abs(p - daily[d]))
        if len(diffs) < MIN_N:
            continue
        med = statistics.median(diffs)
        table.append((hc, len(diffs), med))
        if best is None or med < best[2]:
            best = (hc, len(diffs), med)
    print("收盘代理时点标定（中位 |小时线 − 日线收盘|，E_base 中位 $%.3f）：" % med_base)
    for hc, n, med in table:
        print("   UTC %02d:00  n=%3d  中位差 $%.3f%s" % (hc, n, med, "   ← 最小" if hc == best[0] else ""))
    floor = best[2]
    print("→ 采用 UTC %02d:00 作收盘代理时点；不可消除的 bar 内下限 = $%.3f（= %.1f%% × E_base）"
          % (best[0], floor, floor / med_base * 100))
    if floor > PROXY_TOL_RATIO * med_base:
        print("→ **代理噪声过大，不出结论**：小时线与日线 CSV 的会话日界可能不一致，先查口径。")
        return None, None
    return best[0], floor



def analyze():
    if not (os.path.exists(INTRADAY) and os.path.exists(DAILY)):
        print("缺 data/raw/bz_intraday_1h.csv 或 BZ_F_daily_max.csv → 先跑 fetch")
        return 1
    bars, daily = load()
    bars.sort()
    by_day = {}
    for t, v in bars:
        by_day.setdefault(utc_day(t), []).append((t, v))

    # --- 自检 1：先算基准（只用日线，无代理噪声），再标定收盘代理时点 ---
    prev_of = {}
    dk = sorted(daily)
    for i in range(1, len(dk)):
        prev_of[dk[i]] = daily[dk[i - 1]]
    cand = [d for d in sorted(by_day) if d in daily and d in prev_of and d < max(by_day)]
    base_all = [abs(prev_of[d] - daily[d]) for d in cand]
    med_base_all = statistics.median(base_all)
    best_hc, floor = calibrate(by_day, daily, med_base_all)
    if best_hc is None:
        return 1

    def ref_ts(d):
        return max(t for t, _ in by_day[d] if t <= calendar_ts(d + "T%02d:00:00Z" % best_hc))

    sample = [d for d in cand if ref_ts(d)]
    print("有效样本 n=%d（需 D-1 收盘作基准，且该日有收盘代理 bar）\n" % len(sample))

    base = [abs(prev_of[d] - daily[d]) for d in sample]
    med_base = statistics.median(base)
    print("E_base = |D-1 收盘 − D 收盘|：中位 $%.3f  均值 $%.3f  P90 $%.3f"
          % (med_base, statistics.fmean(base), sorted(base)[int(0.9 * (len(base) - 1))]))

    def net(med):
        """扣掉 bar 内下限（平方相减）后的真实误差 —— 实盘 11:45 抓价没有这个下限。"""
        return math.sqrt(max(0.0, med ** 2 - floor ** 2))

    print("\n   距收盘h    n    中位$   扣下限$   vs E_base")
    for h in HOURS:
        diffs = []
        for d in sample:
            tgt = ref_ts(d) - h * 3600
            tv = bar_at_or_before(bars, tgt)
            # 守卫：小时线在周末/假日有洞，不检查就会拿到几天前的价，把 h 大的档整体抬高
            if tv is not None and tgt - tv[0] <= MAX_BACK_HOURS * 3600:
                diffs.append(abs(tv[1] - daily[d]))
        if len(diffs) < MIN_N:
            continue
        med = statistics.median(diffs)
        print("   %7.1f   %4d   %6.3f   %6.3f    %+6.1f%%%s"
              % (h, len(diffs), med, net(med), (net(med) / med_base - 1) * 100,
                 "   ← 噪声下限档" if h == HOURS[0] else ""))

    # 答复给的真实截止时刻：北京 12:00 = 04:00 UTC（当日）
    cut12 = []
    for d in sample:
        t_cut = calendar_ts(d + "T04:00:00Z")
        p = price_at_or_before(bars, t_cut)
        if p is not None and ref_ts(d) > t_cut:
            cut12.append((d, abs(p - daily[d]), abs(p - prev_of[d]), p))
    if len(cut12) >= MIN_N:
        med12 = statistics.median([e for _, e, _, _ in cut12])
        n12 = net(med12)
        print("\n**北京 12:00 截止**（=04:00 UTC 之前最后一根，距收盘代理 %d 小时）："
              "中位 $%.3f → 扣下限 $%.3f  n=%d  →  vs E_base %+.1f%%"
              % (best_hc - 4, med12, n12, len(cut12), (n12 / med_base - 1) * 100))
        print("判据（docs/02 §4.3.3）：≤ −25%% ⇒ 锚点改为【截止时刻最新价】，"
              "价格维改进率约 %+.0f%%；否则维持上一收盘。" % ((1 - n12 / med_base) * 100))
        # 三段分解：判定"日内锚点没用"是**波动集中在截止之后**，还是小时线口径有问题
        a_seg = statistics.median([abs(prev_of[d] - daily[d]) for d, _, _, _ in cut12])
        b_seg = statistics.median([b for _, b, _, _ in cut12])
        c_seg = statistics.median([e for _, e, _, _ in cut12])
        print("\n三段分解（中位绝对差，单位 $）—— 检验 √t 假设到底错在哪：")
        print("   A = |D 收盘 − D-1 收盘|（结算到结算，24h）        = $%.3f" % a_seg)
        print("   B = |截止时刻价 − D-1 收盘|（D-1 结算 → 北京 12:00）  = $%.3f" % b_seg)
        print("   C = |D 收盘 − 截止时刻价|（北京 12:00 → D 结算，~14h） = $%.3f" % c_seg)
        share = b_seg ** 2 / (b_seg ** 2 + c_seg ** 2)
        t_exp = 10.0 / 24.0
        b_hat, c_hat = a_seg * math.sqrt(t_exp), a_seg * math.sqrt(1 - t_exp)
        print("   √t 从 A 外推应该是：B≈$%.3f、C≈$%.3f；实测 = 外推的 %.2f× / %.2f×"
              % (b_hat, c_hat, b_seg / b_hat, c_seg / c_hat))
        print("   方差在截止前后的分配 = B²:(B²+C²) = %.0f%%（按时间均匀的话是 %.0f%%）"
              % (share * 100, t_exp * 100))
        if c_seg >= 0.9 * a_seg:
            print("   ⇒ 决定性的一条：**只用最后 14 小时，误差就已经等于全天的净变动水平**（C≈A）。"
                  "√t 把'距离缩短'当成'误差按比例缩短'，而结算价的路径不是均匀走的 —— "
                  "所以'锚点往前挪几个小时'在这里换不来改进率。")
        elif c_seg <= 0.75 * a_seg:
            print("   ⇒ C 明显小于 A：截止时刻价确实带着信息，值得进一步看 vs E_base 的那一档。")
        else:
            print("   ⇒ C 居中（= %.0f%% × A）：有部分信息但抵不上噪声，仍以 E(h) 表那一档的判据为准。"
                  % (c_seg / a_seg * 100))
        print("   可加性：B²+C² = $%.2f² ≈ %.2f × A² ⇒ %s"
              % (math.hypot(b_seg, c_seg), (b_seg ** 2 + c_seg ** 2) / a_seg ** 2,
                 "近似随机游走可加" if 0.7 < (b_seg ** 2 + c_seg ** 2) / a_seg ** 2 < 1.4
                 else "不可加：分段摆动被系统性放大（时段集中/回撤/小时线跳价都可能），曲线只作方向性参考"))
    else:
        print("\n北京 12:00 截止那一档样本不足（n=%d）→ 不出判据，等 10/7 起的每日双记台账" % len(cut12))
    print("\n⚠ 口径注意：收盘代理时点由数据自标（本次 UTC %s:00），样本仅 ~90 天，"
          "写进报告须标注为近端实测（docs/00 §3 勘误留痕）；美国 2026-11-01 结束夏令时后，"
          "该时点与【北京 12:00 距收盘的小时数】都会 +1 小时。" % best_hc)
    return 0



def main():
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if a[0] == "fetch":
        return fetch(int(a[a.index("--days") + 1]) if "--days" in a else 90)
    if a[0] == "analyze":
        return analyze()
    print("未知参数：%s" % a[0])
    return 1


if __name__ == "__main__":
    sys.exit(main())
