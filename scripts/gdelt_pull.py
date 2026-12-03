#!/usr/bin/env python3
"""GDELT DOC 2.0 历史新闻回填：按主题 × (文章量 timelinevolraw, 平均情绪 toneline/timelinetone)。
覆盖 2020-01→今，**从最近块往回放**（正赛体制最先到位）；--extend 再往前追到 2015。
原始 JSON 先落盘 data/raw/gdelt_chunks/（结构以首个真实响应为准再写解析器）。
限流纪律：请求间隔 75s；被限睡 300s、单块最多 20 次重试；断点续传=文件存在即跳过。
用法: python3 scripts/gdelt_pull.py            # 主回填（后台挂）
      python3 scripts/gdelt_pull.py --once     # 只跑下一个缺失请求（调试）
"""
import hashlib
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR = os.path.join(ROOT, "data", "raw", "gdelt_chunks")
CHUNK_DAYS = 90
GAP = 75
THEMES = {
    # GDELT 强制：含 OR 的查询整体必须再用 () 包住（10/12 发现：之前 11 个 chunk 全是
    # "Queries containing OR'd terms must be surrounded by ()." 的报错文本，被误当成 429 封锁）。
    "market": '("crude oil" OR "brent crude" OR "brent" OR "oil price" OR "oil prices")',
    "geopol": '("strait of hormuz" OR hormuz OR ("iran" AND "oil") OR ("russia" AND "oil") '
              'OR ("ukraine" AND "oil") OR ("yemen" AND "oil") OR ("israel" AND "oil") '
              'OR ("gaza" AND "oil") OR ("saudi" AND "oil") OR ("sanctions" AND "oil"))',
    "supply": '(opec OR "oil inventories" OR "oil production" OR "oil supply" OR "oil export" '
              'OR "oil exports" OR "oil demand" OR shale OR "oil rig" OR "oilfield")',
}

def fname(theme, mode, s, e):
    key = hashlib.md5((theme + mode + s + e).encode()).hexdigest()[:12]
    return os.path.join(DIR, "%s_%s_%s_%s_%s.json" % (theme, mode, s[:8], e[:8], key))

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (sctm26 research backtest)"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return r.read().decode("utf-8", "ignore")

def pull(theme, mode, s, e, tries=20):
    path = fname(theme, mode, s, e)
    if os.path.exists(path) and os.path.getsize(path) > 200:
        return path, "cached"
    url = ("https://api.gdeltproject.org/api/v2/doc/doc?query=%s&mode=%s"
           "&startdatetime=%s&enddatetime=%s&format=json"
           % (urllib.parse.quote(THEMES[theme]), mode, s, e))
    for i in range(tries):
        try:
            body = fetch(url)
        except Exception as ex:
            print("  %s %s retry%d %s" % (theme, mode, i, str(ex)[:70]), flush=True)
            time.sleep(300)
            continue
        if body.startswith("Please limit requests"):
            time.sleep(300)
            continue
        if "Invalid mode" in body[:300]:
            return None, "invalid_mode"
        with open(path, "w") as f:
            f.write(body)
        return path, "ok"
    return None, "gave_up"

def chunk_list(extend):
    now = datetime.now(timezone.utc)
    lo = datetime(2015, 2, 12, tzinfo=timezone.utc) if extend else datetime(2020, 1, 1, tzinfo=timezone.utc)
    chunks = []
    s = lo
    while s < now:
        e = min(s + timedelta(days=CHUNK_DAYS), now)
        chunks.append((s.strftime("%Y%m%d000000"), e.strftime("%Y%m%d000000")))
        s = e
    return list(reversed(chunks))          # 最近块优先

def main():
    os.makedirs(DIR, exist_ok=True)
    once = "--once" in sys.argv
    extend = "--extend" in sys.argv
    tone_mode = None
    n = 0
    for s, e in chunk_list(extend):
        for theme in THEMES:
            jobs = [(theme, "timelinevolraw")]
            tm = tone_mode or "toneline"
            jobs.append((theme, tm))
            for th, mode in jobs:
                path, st = pull(th, mode, s, e)
                if mode == "toneline" and st == "invalid_mode":
                    path, st = pull(th, "timelinetone", s, e)
                    if st in ("ok", "cached"):
                        tone_mode = "timelinetone"
                print("%s/%s [%s→%s] %s" % (th, mode if mode != tm or tone_mode is None else tone_mode,
                                            s[:8], e[:8], st), flush=True)
                n += 1
                if once:
                    return
                time.sleep(GAP)
    print("requests made:", n)

if __name__ == "__main__":
    main()
