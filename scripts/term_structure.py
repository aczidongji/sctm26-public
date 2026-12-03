#!/usr/bin/env python3
"""term_structure.py：从 ICE 结算单长表算**远期曲线特征**，并把官方结算价与我们的 Yahoo 锚点对账。

这是 10/11 反省补上的一整层——此前我们只有 Yahoo 主力一个点，**完全没有期限结构**。
而曲线本身携带的信息比新闻"硬"：
  · **贴水/升水（backwardation/contango）** = 现货紧张度与库存的领先指标；
  · **月差斜率** = 换月时的"无风险滚动收益"，直接关系到 10/30 换月那天连续合约结算价的跳空
    （FAQ 已确认换月**不复权** ⇒ 曲线斜率会原样进次日结算，被误读成行情）；
  · **官方 SETTLE vs Yahoo close 对账** = 量化 §14.1 口径风险（Yahoo 会事后修订）。

定位同 parse_ice_report：**只读、只算、只报告，不碰 daily.py 的任何提交数值**。
曲线因子是否进仓位模型属"改数值"，需回测兑现 + 用户拍板 + 影子验证。

用法:
  python3 scripts/term_structure.py            # 算特征、写 curve_features.csv、打印最新快照
  python3 scripts/term_structure.py --check     # 只做官方结算 vs Yahoo 锚点对账
  python3 scripts/term_structure.py --backtest  # 曲线因子→次日收益配对回测（需攒够历史）
输出: data/raw/ice/curve_features.csv
"""
import csv
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
ICE_DIR = os.path.join(ROOT, "data", "raw", "ice")
LONG = os.path.join(ICE_DIR, "settle_long.csv")
FEAT = os.path.join(ICE_DIR, "curve_features.csv")
HEADER = ["date", "front_contract", "front_settle", "c2_contract", "c2_settle",
          "roll_gap_pct", "slope_annualized_pct", "regime", "months_spread_12m",
          "n_contracts", "liquidity_vol"]


def _expiry_months(e):
    y, m = e.split("-")
    return int(y) * 12 + int(m)


def _read(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def load_curve():
    """{date: [(expiry_months, contract, settle, vol), ...] 按到期升序}"""
    by = {}
    for r in _read(LONG):
        s = _f(r.get("settle"))
        if s is None or not r.get("expiry"):
            continue
        by.setdefault(r["date"], []).append(
            (_expiry_months(r["expiry"]), r["contract"], s, _f(r.get("total_volume")) or 0))
    for d in by:
        by[d].sort()
    return by


def features(date, pts):
    """pts = 该日按到期升序的合约点。返回一行特征。"""
    c1m, c1, s1, _ = pts[0]
    # 主力取"最早到期且流动性>0"的那根；若最早那根没量（已近平收），顺延
    for m, c, s, v in pts:
        if v > 0:
            c1m, c1, s1 = m, c, s
            break
    row = {"date": date, "front_contract": c1, "front_settle": s1,
           "n_contracts": len(pts), "liquidity_vol": int(sum(p[3] for p in pts))}
    # 第二根可流动性合约（换月目标）
    nxt = next(((m, c, s) for m, c, s, v in pts if m > c1m and v > 0), None)
    if nxt:
        row["c2_contract"], row["c2_settle"] = nxt[1], nxt[2]
        row["roll_gap_pct"] = round((nxt[2] - s1) / s1 * 100, 3)
    # 斜率：ln(settle) 对 到期月数 的最小二乘，年化（×12）
    xs = [m - c1m for m, c, s, v in pts if s > 0][:36]     # 近 3 年，避免尾部平铺合约拉偏
    ys = [__import__("math").log(s) for m, c, s, v in pts if s > 0][:36]
    n = len(xs)
    if n >= 3:
        mx, my = sum(xs) / n, sum(ys) / n
        den = sum((x - mx) ** 2 for x in xs)
        b = sum((xs[i] - mx) * (ys[i] - my) for i in range(n)) / den if den else 0.0
        row["slope_annualized_pct"] = round(b * 12 * 100, 3)
        row["regime"] = "backwardation(近高远低)" if b < 0 else "contango(近低远高)"
    else:
        row["slope_annualized_pct"] = ""
        row["regime"] = ""
    # 12 个月价差：主力 vs 到期≈主力+12m 的合约
    tgt = next(((m, c, s) for m, c, s, v in pts if m >= c1m + 12), None)
    row["months_spread_12m"] = round((tgt[2] - s1) / s1 * 100, 3) if tgt else ""
    return row


def compute():
    curve = load_curve()
    if not curve:
        print("（ice 库为空，先跑 parse_ice_report.py）")
        return []
    rows = [features(d, curve[d]) for d in sorted(curve)]
    cols = HEADER
    with open(FEAT, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in cols})
    return rows


def reconcile():
    """官方 front_settle vs 我们的 Yahoo 锚点 local_series，逐日对账（§14.1 口径风险量化）。"""
    front = {r["date"]: _f(r["front_settle"]) for r in _read(FEAT)} \
        or {r["date"]: _f(r["front_settle"]) for r in compute()}
    try:
        from anchor import local_series
        y = local_series()[0]
    except Exception as e:
        print("!! Yahoo 锚点不可用：%s" % str(e)[:80])
        return
    common = sorted(set(front) & set(y))
    if not common:
        print("官方结算已入库 %d 天，但与锚点日期无交集（锚点日：%s..%s）"
              % (len(front), min(y) if y else "-", max(y) if y else "-"))
        return
    print("=== 官方 ICE 结算 vs Yahoo 锚点对账（重叠 %d 天）===" % len(common))
    worst = 0.0
    for d in common:
        diff = front[d] - y[d]
        pct = diff / y[d] * 100 if y[d] else 0
        worst = max(worst, abs(pct))
        flag = "  " if abs(diff) < 0.005 else "⚠ "
        print("  %s%s  官方 %8.2f  Yahoo %8.2f  差 %+.2f (%+.3f%%)"
              % (flag, d, front[d], y[d], diff, pct))
    print("最大偏差 %.3f%% —— %s"
          % (worst, "Yahoo 代理忠实，§14.1 可放心沿用" if worst < 0.05
             else "偏差偏大，考虑改用官方 SETTLE 做锚（需拍板）"))


def snapshot(rows):
    r = rows[-1]
    print("=== 远期曲线快照 %s（主力 %s）===" % (r["date"], r["front_contract"]))
    print("  主力结算 %.2f | 次月 %s %.2f | 换月缺口 %s%%"
          % (r["front_settle"], r.get("c2_contract", "-"), r.get("c2_settle", 0) or 0,
             r.get("roll_gap_pct", "-")))
    print("  曲线斜率(年化) %s%%  ⇒ %s" % (r.get("slope_annualized_pct", "-"), r.get("regime", "-")))
    print("  12个月价差 %s%% | 在场合约 %d 根 | 全曲线总量 %d"
          % (r.get("months_spread_12m", "-"), r["n_contracts"], r["liquidity_vol"]))
    if str(r.get("roll_gap_pct", "")).replace("-", "").replace(".", "").isdigit():
        gap = float(r["roll_gap_pct"])
        if abs(gap) > 1.0:
            print("  ‼ 换月缺口 %.2f%% 已超 ±1%% 判定带：10/30 换月当天，连续合约结算价会因"
                  "曲线（不复权）自然跳 %.2f%%，这不是行情信号，模型与人工读数都要剔除。" % (gap, gap))


def backtest(min_days=15):
    """曲线因子 → 次日主力结算收益 的配对回测。需要 curve_features.csv 攒够历史才有意义。
    因子：换月缺口 roll_gap（贴水深度）、斜率日变化、12m 价差。目标：次日 (S_{t+1}/S_t-1)。
    注意：换月当天主力合约切换，收益里混入曲线跳空，回测须标记/剔除。"""
    rows = _read(FEAT)
    if len(rows) < min_days:
        print("回测需 ≥%d 天曲线历史，现仅 %d 天——每天入库 ICE 报告后自动可跑。"
              % (min_days, len(rows)))
        return
    import math
    pairs = []
    for i in range(len(rows) - 1):
        s0, s1 = _f(rows[i]["front_settle"]), _f(rows[i + 1]["front_settle"])
        if not s0 or not s1:
            continue
        roll = _f(rows[i].get("roll_gap_pct"))
        slope = _f(rows[i].get("slope_annualized_pct"))
        nxt = _f(rows[i + 1].get("slope_annualized_pct"))
        ret = (s1 / s0 - 1) * 100
        # 换月检测：主力合约变了
        rolled = rows[i]["front_contract"] != rows[i + 1]["front_contract"]
        pairs.append((ret, roll, slope, (nxt - slope) if (slope is not None and nxt is not None) else None,
                      rolled))
    def corr(a, b):
        n = len(a)
        if n < 3:
            return None
        ma, mb = sum(a) / n, sum(b) / n
        va = sum((x - ma) ** 2 for x in a)
        vb = sum((x - mb) ** 2 for x in b)
        return sum((a[i] - ma) * (b[i] - mb) for i in range(n)) / math.sqrt(va * vb) if va * vb > 0 else None
    ret = [p[0] for p in pairs]
    print("=== 曲线因子 → 次日主力收益 配对回测（n=%d，其中换月日 %d）==="
          % (len(pairs), sum(p[4] for p in pairs)))
    for name, idx in [("换月缺口 roll_gap", 1), ("斜率 slope", 2), ("斜率日变化 Δslope", 3)]:
        xs = [(p[0], p[idx]) for p in pairs if p[idx] is not None and not p[4]]
        if len(xs) >= 3:
            c = corr([a for a, _ in xs], [b for _, b in xs])
            print("  corr(%-18s, 次日收益) = %+.3f  (n=%d)" % (name, c if c is not None else float("nan"), len(xs)))
    print("  判读：|corr|<0.1 视为噪声；曲线因子大概率是**仓位确认/换月剔除**用途，而非方向预测。")


def main(argv):
    if "--check" in argv:
        reconcile()
        return
    if "--backtest" in argv:
        backtest()
        return
    rows = compute()
    if rows:
        snapshot(rows)
        print()
        reconcile()
        print("\n已写 %s（%d 天）" % (os.path.relpath(FEAT, ROOT), len(rows)))


if __name__ == "__main__":
    main(sys.argv[1:])
