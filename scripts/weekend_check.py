#!/usr/bin/env python3
"""周末关注度检查（docs/03 §21 回测产物，影子/建议用，不进 daily.py 数值）。
回测依据：周五跳变 ∧ 周末维基尖峰(z≥1.5) ⇒ 周一延续率 62.5% vs 45.8%（n=16 弱显著）。
用法: python3 scripts/weekend_check.py        # 周一/节假日后晨跑（在 08:00 流水线 fetch 之后）
输出: 上一交易日方向 + 周末尖峰 z ⇒ 建议（仅当与电子盘/锚点同向才支持打满满档）。
PIT 注意：Pageviews 滞后 ~1 天 ⇒ 周六数据周一晨可得、周日多半不可得；缺失时降级为"仅周六"。
"""
import csv
import datetime as dt
import json
import os
import statistics
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV = os.path.join(ROOT, "data", "raw", "wiki_pageviews_daily.csv")
BZ = os.path.join(ROOT, "data", "raw", "BZ_F_daily_max.csv")
PAGES = ["Crude oil", "OPEC", "Brent crude", "Strait of Hormuz", "Petroleum",
         "Global energy crisis", "Economy of Saudi Arabia", "Iran",
         "Russo-Ukrainian war", "Red Sea crisis"]
UA = {"User-Agent": "sctm26-research/1.0 (competition backtest)"}

def fetch_recent():
    end = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d00")
    start = (dt.date.today() - dt.timedelta(days=9)).strftime("%Y%m%d00")
    out = {}
    for p in PAGES:
        url = ("https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/"
               "en.wikipedia/all-access/user/%s/daily/%s/%s" % (p.replace(" ", "_"), start, end))
        try:
            req = urllib.request.Request(url, headers=UA)
            d = json.loads(urllib.request.urlopen(req, timeout=45).read())
            for it in d.get("items") or []:
                ts = it["timestamp"][:8]
                day = "%s-%s-%s" % (ts[:4], ts[4:6], ts[6:8])
                out.setdefault(day, {})[p] = it["views"]
        except Exception as e:
            print("!! %s: %s" % (p, str(e)[:60]), file=sys.stderr)
        finally:
            import time
            time.sleep(1.2)
    return out

def main():
    hist = {}
    cols = None
    with open(CSV) as f:
        rd = csv.DictReader(f)
        cols = rd.fieldnames
        for r in rd:
            hist[r["date"]] = sum(float(r[k]) for k in cols[1:] if r.get(k))
    recent = fetch_recent()
    merged = dict(hist)
    for day, per in recent.items():
        merged[day] = sum(per.values())
    days = sorted(merged)
    def zscore(day):
        i = days.index(day)
        if i < 30:
            return None
        win = [merged[x] for x in days[i - 30:i]]
        m, s = statistics.mean(win), statistics.stdev(win) or 1.0
        return (merged[day] - m) / s
    bz = []
    with open(BZ) as f:
        for r in csv.DictReader(f):
            bz.append((r["Date"][:10], float(r["Close"])))
    bz.sort()
    if len(bz) < 3:
        print("!! BZ 序列不足"); return
    last_d, last_c = bz[-1]
    prev_c = bz[-2][1]
    fri_chg = last_c / prev_c - 1.0
    today = dt.date.today()
    gaps = []
    d = dt.date.fromisoformat(last_d) + dt.timedelta(days=1)
    while d < today:
        gaps.append(d)
        d += dt.timedelta(days=1)
    zs = []
    for g in gaps:
        g = g.isoformat()
        if g in merged:
            zz = zscore(g)
            if zz is not None:
                zs.append((g, zz))
    missing = [ (dt.date.fromisoformat(last_d)+dt.timedelta(days=k)).isoformat()
                for k in range(1, (today - dt.date.fromisoformat(last_d)).days) ]
    missing = [m for m in missing if m not in merged]
    spike = any(zz >= 1.5 for _, zz in zs)
    print("== 周末/休市内关注度检查（影子建议，不动数值）==")
    print("上一交易日 %s 收盘 %+.2f%%  (%.2f→%.2f)" % (last_d, fri_chg * 100, prev_c, last_c))
    for g, zz in zs:
        print("  %s 关注度 z=%+.2f%s" % (g, zz, "  ←尖峰" if zz >= 1.5 else ""))
    if missing:
        print("  （Pageviews 未发布: %s ⇒ 降级仅用已得日）" % ",".join(missing))
    if abs(fri_chg) < 0.02:
        import shadow_track as _st
        _cur = _st.current_profile()
        print("判定：上一交易日未跳变 ⇒ §21 规则不适用，仓位按电子盘层现状（在用档 %s：跳涨满档 %.0f%% / 跳跌 −10%%）走。" % (
            _cur["profile"], 100 * _cur["jp"]))
    elif spike:
        side = "多" if fri_chg > 0 else "空"
        print("判定：跳变∧周末尖峰 ⇒ §21 支持**押延续（%s）**；电子盘同向时档位由 §26 拍板的**所在档满档**决定，本层**不加码**（只作信息洞旁证）。" % side)
    else:
        print("判定：跳变∧无尖峰 ⇒ 历史延续率仅 45.8%，电子盘那档仓即可，不加码。")

if __name__ == "__main__":
    main()
