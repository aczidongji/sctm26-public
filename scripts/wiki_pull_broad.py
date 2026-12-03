#!/usr/bin/env python3
"""BROAD attention index: pull per-article daily pageviews from MANY Wikipedia language
editions (en/zh/ru/ar/fr/es) into data/raw/wiki_pageviews_broad.csv.

Same per-article daily fetch mechanism as scripts/wiki_pull.py (Wikimedia REST Pageviews
API, accessibility=all-access, agent=user), same 1.2-1.5s sleep between calls, but over a
much larger MULTILINGUAL article set. Columns are keyed "lang__Title_With_Underscores" so
the same article in different languages does not collide. Union-of-dates CSV; missing cells
blank. A 404 / nonexistent / zero-data title is skipped and logged, never guessed.

Usage:
  python3 scripts/wiki_pull_broad.py --smoke   # 3 articles x 1 month -> prints only, writes nothing
  python3 scripts/wiki_pull_broad.py           # full pull -> writes data/raw/wiki_pageviews_broad.csv
"""
import csv
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "raw", "wiki_pageviews_broad.csv")
SMOKE_OUT = os.path.join(ROOT, "data", "raw", "_wiki_broad_smoke.csv")
UA = {"User-Agent": "sctm26-research/1.0 (data-science competition backtest; single-user)"}

# (lang, project-domain, real article title)
# English edition: broad energy / geopolitics / macro set. Missing titles 404 -> skipped+logged.
EN = [
    "Crude oil", "Petroleum", "Brent crude", "OPEC",
    "List of countries by oil production", "Oil refinery", "Peak oil",
    "2022 global energy crisis", "Global energy crisis (2021-2023)",
    "Strait of Hormuz", "Persian Gulf", "Russia", "Russo-Ukrainian war",
    "Red Sea crisis", "Houthi insurgency", "Saudi Arabia", "Iran", "Israel",
    "Gaza Strip", "Supply and demand", "Recession", "Inflation",
    "United States", "China", "Shale oil extraction", "Oil platform",
    "Suez Canal", "Yemen", "2019 Abqaiq-Khurais attack",
    "List of crude oil producing countries", "Organization of the Petroleum Export Countries",
]
ZH = ["原油", "石油", "布伦特原油", "欧佩克", "霍尔木兹海峡", "伊朗",
      "俄罗斯", "乌克兰", "沙特阿拉伯", "也门", "加沙地带", "以色列", "2022年能源危机"]
RU = ["Нефть", "ОПЕК", "Иран", "Россия", "Украинский кризис", "Брент (нефть)"]
AR = ["نفط", "أوبك", "مضيق هرمز", "إيران"]
FR = ["Pétrole", "OPEP", "Détroit d'Ormuz", "Iran"]
ES = ["Petróleo", "OPEP", "Estrecho de Ormuz", "Irán"]

DOMAIN = {"en": "en.wikipedia", "zh": "zh.wikipedia", "ru": "ru.wikipedia",
          "ar": "ar.wikipedia", "fr": "fr.wikipedia", "es": "es.wikipedia"}

def build_set():
    plan = []  # (col_key, domain, title)
    for lang, titles in (("en", EN), ("zh", ZH), ("ru", RU),
                         ("ar", AR), ("fr", FR), ("es", ES)):
        for t in titles:
            key = "%s__%s" % (lang, t.replace(" ", "_"))
            plan.append((key, DOMAIN[lang], t))
    # de-dup keys preserving order
    seen, uniq = set(), []
    for key, dom, t in plan:
        if key in seen:
            continue
        seen.add(key)
        uniq.append((key, dom, t))
    return uniq

def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())

def fetch(key, domain, title, start, end, rows):
    t = urllib.parse.quote(title.replace(" ", "_"))
    url = ("https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/"
           "%s/all-access/user/%s/daily/%s/%s" % (domain, t, start, end))
    try:
        d = get(url)
    except urllib.error.HTTPError as ex:
        print("!! SKIP  %-30s HTTP %s" % (key, ex.code))
        return 0
    except Exception as ex:
        print("!! FAIL  %-30s %s" % (key, str(ex)[:70]))
        return 0
    items = d.get("items") or []
    if not items:
        print("!! EMPTY %-30s (no article or zero data)" % key)
        return 0
    n = 0
    for it in items:
        dts = it["timestamp"][:8]
        day = "%s-%s-%s" % (dts[:4], dts[4:6], dts[6:8])
        rows.setdefault(day, {"date": day})[key] = it["views"]
        n += 1
    print("ok     %-30s %d 天" % (key, n))
    return n

def write_csv(path, rows, all_keys):
    cols = ["date"] + [k for k in all_keys if any(k in r for r in rows.values())]
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for day in sorted(rows):
            w.writerow(rows[day])
    return len(cols) - 1

def main():
    smoke = "--smoke" in sys.argv
    plan = build_set()
    if smoke:
        # 3 articles across 3 languages, 1-month window; print only, do NOT touch the real CSV.
        plan = [p for p in plan if p[0] in ("en__Crude_oil", "zh__原油", "ar__نفط")]
        start, end = "2024010100", "2024013100"
        out = SMOKE_OUT
    else:
        start, end = "2020010100", "2026101200"
        out = OUT
    rows = {}
    ok = 0
    for i, (key, dom, title) in enumerate(plan):
        if fetch(key, dom, title, start, end, rows):
            ok += 1
        if i < len(plan) - 1:
            time.sleep(1.2 if smoke else 1.35)
    if not rows:
        print("!! all failed"); return
    ncols = write_csv(out, rows, [p[0] for p in plan])
    print("== %s: wrote %d days x %d articles -> %s (%d/%d articles ok) %s"
          % ("SMOKE" if smoke else "FULL", len(rows), ncols, out, ok, len(plan),
             "(smoke file, safe to delete)" if smoke else ""))

if __name__ == "__main__":
    main()
