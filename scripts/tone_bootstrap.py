#!/usr/bin/env python3
"""tone_bootstrap.py：GDELT **平均情绪(tone)** 通道能否预测次日方向——用 §21.1/§23 同一把尺子量。

为什么要单独一个脚本（"做到最好"清单 #17）：事件层两轮（§21.1 bootstrap、§21.2 扩广度）都把
维基关注度层否证了，唯一还没被量过的独立方向源是 GDELT tone（新闻情绪，与关注度不同机制）。
本脚本**预注册**判据，数据到位就跑，不显著就给事件层整体盖棺——不再找第三个代理。

判据（写死，不许事后改）：
  · 信号 = 主题日 tone 的 30 日滚动 z（口径逐字抄 `event_backtest.stage_wiki`：
    z = (v − mean(ds[i-30:i])) / (stdev(ds[i-30:i]) or 1.0)，前 30 个观测丢弃）
  · 配对 = 信号日 D → **下一个交易日**的结算收益 ret（PIT：GDELT 日级 timeline 在 D 收盘后才完整）
  · 检验 = 命中率相对**无条件基率**（不是 50%）的置换 p（20000 次，随机抽同样天数）
            + Clopper-Pearson 95% 区间（k=0/k=n 时 bootstrap 会假精确）
  · 门槛 = p<0.05 **且** n≥30 **且** 分主题/分半段方向一致，三者齐备才谈"进数值"；
    差一条就记为"证据不足"，阈值调高凑出来的显著格子一律不算（§21.1 的教训）。

定位：影子分析，只读数据、只出报告，**绝不碰 daily.py 的任何提交数值**。

用法:
  python3 scripts/tone_bootstrap.py            # 有块就跑（块少会明确标注 smoke test）
  python3 scripts/tone_bootstrap.py --zmin 1.5 --join
输出: stdout；--join 时顺带刷新 data/raw/gdelt_oil_daily.csv
"""
import csv
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import event_backtest as eb              # noqa: E402  复用 join/口径
from asian_live_backtest import boot_ci, perm_p   # noqa: E402  复用 §21.1/§23 同一把尺子

DAILY = eb.DAILY
BZ = eb.BZ
MIN_N = 30


def zseries(by_day_dates, vals):
    """30 日滚动 z，口径与 event_backtest.stage_wiki 一致（前 30 个丢弃、stdev 兜 1.0）。"""
    out = []
    for i in range(30, len(vals)):
        win = vals[i - 30:i]
        if not win:
            continue
        sd = statistics.stdev(win) if len(win) > 1 else 0.0
        out.append((by_day_dates[i], (vals[i] - statistics.mean(win)) / (sd or 1.0)))
    return out


def load_bz():
    px, order = {}, []
    with open(BZ) as f:
        for r in csv.DictReader(f):
            try:
                px[r["Date"][:10]] = float(r["Close"])
                order.append(r["Date"][:10])
            except (KeyError, ValueError):
                continue
    return px, order


def pairs(theme, zpts, px, order):
    """信号日 D → 下一交易日 ret。返回 [(D, z, ret)]，日历外/无次日的一律丢。"""
    idx = {d: i for i, d in enumerate(order)}
    out = []
    for d, z in zpts:
        if d not in idx:
            continue
        i = idx[d]
        if i + 1 >= len(order):
            continue
        nd = order[i + 1]
        out.append((d, z, px[nd] / px[d] - 1))
    return out


def verdict(name, pts, want, zmin):
    g = [r for (d, z, r) in pts if (z >= zmin if want > 0 else z <= -zmin)]
    n = len(g)
    if n == 0:
        print("  %-28s n=0（该阈值无触发日）" % name)
        return None
    hits = sum(1 for r in g if (r > 0 if want > 0 else r < 0))
    lo, hi = boot_ci(hits, n)
    p = perm_p([r for (_, _, r) in pts], hits, n, want)
    base = sum(1 for (_, _, r) in pts if (r > 0 if want > 0 else r < 0)) / len(pts)
    ok = p < 0.05 and n >= MIN_N
    print("  %-28s 命中%5.1f%% CI[%4.1f-%4.1f] p=%.4f n=%3d | 基率%4.1f%% 均ret%+5.2f%% ⇒ %s"
          % (name, hits / n * 100, lo * 100, hi * 100, p, n, base * 100,
             sum(g) / n * 100, "显著" if ok else "不足"))
    return {"n": n, "p": p, "rate": hits / n, "ok": ok}


def main(argv):
    zmin = 2.0
    if "--join" in argv:
        eb.stage_join()
    for i, a in enumerate(argv):
        if a == "--zmin":
            zmin = float(argv[i + 1])
    if not os.path.exists(DAILY):
        print("没有 %s，先跑 event_backtest.py join（或本脚本 --join）" % DAILY)
        return
    by = eb.load_daily()
    px, order = load_bz()
    nobs = sum(len(v) for v in by.values())
    print("=== GDELT tone 通道预注册检验（z 阈值=%.1f，信号日→次交易日，BZ 交易日 %d 天）==="
          % (zmin, len(order)))
    if nobs < 200:
        print("⚠ 样本仅 %d 个 (date×theme) 观测 = **冒烟测试**，只证明代码路径，**不构成裁决**；"
              "回填器还在跑（data/raw/gdelt_chunks/_backfill.log）" % nobs)
    allpts = []
    for theme in sorted(by):
        days = sorted(d for d, v in by[theme].items() if v.get("tone") is not None)
        vals = [by[theme][d]["tone"] for d in days]
        if len(days) <= 40:
            print("  %s: tone 观测 %d 天，不足 30 日窗口，跳过" % (theme, len(days)))
            continue
        pts = pairs(theme, zseries(days, vals), px, order)
        print("theme=%s（tone %d 天 → 可配对 %d 天）" % (theme, len(days), len(pts)))
        verdict("%s z≥+%.1f 押次日涨" % (theme, zmin), pts, +1, zmin)
        verdict("%s z≤−%.1f 押次日跌" % (theme, zmin), pts, -1, zmin)
        allpts += pts
    if len(allpts) > 40:
        print("合并三主题（可配对 %d 天）" % len(allpts))
        up = verdict("ALL z≥+%.1f 押次日涨" % zmin, allpts, +1, zmin)
        dn = verdict("ALL z≤−%.1f 押次日跌" % zmin, allpts, -1, zmin)
        half = len(allpts) // 2
        print("分半段（防单一体制）:")
        verdict("前半 z≥+%.1f" % zmin, allpts[:half], +1, zmin)
        verdict("后半 z≥+%.1f" % zmin, allpts[half:], +1, zmin)
        ok_any = [c for c in (up, dn) if c and c["ok"]]
        print("\n判定：%s" % ("**存在通过预注册门槛的格子**——再查分主题/分半段是否一致才谈进数值"
                              if ok_any else
                              "无格子同时满足 p<0.05 且 n≥%d ⇒ 事件层盖棺：不进任何数值" % MIN_N))


if __name__ == "__main__":
    main(sys.argv[1:])
