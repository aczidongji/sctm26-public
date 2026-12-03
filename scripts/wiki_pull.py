#!/usr/bin/env python3
"""C 方案替代新闻源：英文维基按日浏览量 = 全球公众关注度序列（无 GDELT 限流问题）。
用途：新闻"量/注意力"通道的替身（跳变预测）；方向另由 LLM 判。输出 data/raw/wiki_pageviews_daily.csv
"""
import csv
import json
import os
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "raw", "wiki_pageviews_daily.csv")
PAGES = ["Crude oil", "OPEC", "Brent crude", "Strait of Hormuz", "Petroleum",
         "Global energy crisis", "Economy of Saudi Arabia", "Iran",
         "Russo-Ukrainian war", "Red Sea crisis"]
START, END = "2020010100", "2026101200"
UA = {"User-Agent": "sctm26-research/1.0 (data-science competition backtest; single-user)"}

def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())

def main():
    rows = {}
    for p in PAGES:
        t = p.replace("_", " ").replace(" ", "_")
        url = ("https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/"
               "en.wikipedia/all-access/user/%s/daily/%s/%s" % (t, START, END))
        try:
            d = get(url)
        except Exception as ex:
            print("!! %s: %s" % (p, str(ex)[:80]))
            continue
        items = d.get("items") or []
        if not items:
            print("（无此条目或零数据: %s）" % p)
            continue
        for it in items:
            dts = it["timestamp"][:8]
            day = "%s-%s-%s" % (dts[:4], dts[4:6], dts[6:8])
            rec = rows.setdefault(day, {"date": day})
            rec[p] = it["views"]
        print("%-24s %d 天" % (p, len(items)))
        time.sleep(1.5)
    if not rows:
        print("!! 全失败"); return
    cols = ["date"] + [p for p in PAGES if any(p in r for r in rows.values())]
    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for day in sorted(rows):
            w.writerow(rows[day])
    print("== 写入 %d 天 × %d 条目 → %s" % (len(rows), len(cols) - 1, OUT))

if __name__ == "__main__":
    main()
