#!/usr/bin/env python3
"""事件层回测（docs/02 §4.11）：GDELT 日级新闻量/情绪 → 次日 Brent 结算跳变与方向。
两个阶段：
  join    —— 解析 data/raw/gdelt_chunks/*.json → data/raw/gdelt_oil_daily.csv
             （date, theme, vol_raw, tone；形态自适应，解析不出就跳过并计数，绝不猜）
  report  —— join 产物 × BZ_F_daily_max.csv：① 提升度表 ② 方向命中 ③ 仓位规则回放
用法: python3 scripts/event_backtest.py join ; python3 scripts/event_backtest.py report [--zmin 2.0]
"""
import csv
import glob
import json
import os
import re
import statistics
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHUNKS = os.path.join(ROOT, "data", "raw", "gdelt_chunks")
DAILY = os.path.join(ROOT, "data", "raw", "gdelt_oil_daily.csv")
BZ = os.path.join(ROOT, "data", "raw", "BZ_F_daily_max.csv")

DATE_RE = re.compile(r"^\d{8}")   # GDELT DOC 时间线实际写 "20260827T000000Z"，别拿 $ 卡死

def walk_timelines(obj, out):
    """GDELT timeline JSON 形态不一：递归找 [{'date'/'section', value/'tone'}...] 型列表。
    DOC 2.0 现在返回的是 [{"series":"Article Count","data":[{date,value,norm}…]}] 这种
    **两层嵌套**，列表元素里没有日期键 ⇒ 认不出时必须继续往里递归，否则整块被当垃圾丢掉
    （10/12 实测：join 出 0 行、"解析失败块 2"，就是这个分支没递归 + DATE_RE 卡了 $）。"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            walk_timelines(v, out)
    elif isinstance(obj, list) and obj and all(isinstance(x, dict) for x in obj):
        keys = set(obj[0])
        dkey = next((k for k in ("date", "section") if k in keys and
                     any(DATE_RE.match(str(x.get(k, ""))) for x in obj[:3])), None)
        if dkey:
            vkey = next((k for k in ("value", "tone", "vol", "count") if k in keys), None)
            if vkey:
                out.append([(str(x[dkey]), x[vkey]) for x in obj if x.get(vkey) is not None])
                return
        for x in obj:
            walk_timelines(x, out)

def ymd2iso(s):
    return "%s-%s-%s" % (s[:4], s[4:6], s[6:8])

def stage_join():
    rows = {}
    unparsed = 0
    for path in sorted(glob.glob(os.path.join(CHUNKS, "*.json"))):
        base = os.path.basename(path)[:-5].split("_")
        theme, mode = base[0], base[1]
        try:
            with open(path) as f:
                doc = json.load(f)
        except ValueError:
            unparsed += 1
            continue
        found = []
        walk_timelines(doc, found)
        if not found:
            unparsed += 1
            continue
        field = "vol_raw" if "volraw" in mode else "tone"
        for series in found:
            for d, v in series:
                key = (ymd2iso(d), theme)
                rows.setdefault(key, {"date": key[0], "theme": theme,
                                      "vol_raw": None, "tone": None})
                try:
                    rows[key][field] = float(v)
                except (TypeError, ValueError):
                    pass
    with open(DAILY, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["date", "theme", "vol_raw", "tone"])
        w.writeheader()
        for key in sorted(rows):
            w.writerow(rows[key])
    print("join: %d 行 (date×theme)，解析失败块 %d；%s" % (len(rows), unparsed, DAILY))
    if unparsed:
        print("!! 有块结构未识别——把一个文件顶层 keys 贴出来改 walk_timelines，别硬猜")

def load_daily():
    by = defaultdict(dict)
    with open(DAILY) as f:
        for r in csv.DictReader(f):
            for k in ("vol_raw", "tone"):
                if r[k]:
                    by[r["theme"]].setdefault(r["date"], {})[k] = float(r[k])
    return by

def load_bz():
    rows = []
    with open(BZ) as f:
        for r in csv.DictReader(f):
            rows.append((r["Date"][:10], float(r["Close"])))
    rows.sort()
    return rows

WIKI = os.path.join(ROOT, "data", "raw", "wiki_pageviews_daily.csv")

def stage_wiki(zmin=2.0):
    """C 方案：维基关注度 → 次日（下一交易日）跳变预测。含周末信号 → 周一收益（信息洞检验）。
    PIT 注记：Pageviews 发布延迟约 1 天，严格使用时段 = D-1 数据在 D 晨可得；此处先按 D 配对 D+1 交易日，
    若命中率显著再收紧为 D-1 重跑（见 docs/03 §21）。"""
    bz = load_bz()
    days = [d for d, _ in bz]
    ret = {bz[i][0]: bz[i][1] / bz[i - 1][1] - 1.0 for i in range(1, len(bz))}
    cal = set(days)
    pages = None
    series = defaultdict(dict)
    with open(WIKI) as f:
        rd = csv.DictReader(f)
        pages = [c for c in rd.fieldnames if c != "date"]
        for r in rd:
            for p in pages:
                if r.get(p):
                    series[p][r["date"]] = float(r[p])
    def zscores(vals_by_day):
        ds = sorted(vals_by_day)
        out = {}
        for i, d in enumerate(ds):
            if i < 30:
                continue
            win = [vals_by_day[x] for x in ds[i - 30:i]]
            m = statistics.mean(win)
            s = statistics.stdev(win) or 1.0
            out[d] = (vals_by_day[d] - m) / s
        return out
    comp = {}
    for p in pages:
        for d, v in series[p].items():
            comp[d] = comp.get(d, 0.0) + v
    geo = {}
    for p in ("Strait of Hormuz", "Iran", "Red Sea crisis"):
        for d, v in series.get(p, {}).items():
            geo[d] = geo.get(d, 0.0) + v
    results = {}
    for name, s in (("综合", comp), ("地缘(霍尔木兹+伊朗+红海)", geo)):
        zs = zscores(s)
        spike, calm = [], []
        spike_wknd = []
        for d, z in zs.items():
            nxt = [x for x in days if x > d]
            if not nxt:
                continue
            nd = nxt[0]
            r = ret.get(nd)
            if r is None:
                continue
            j = abs(r) >= 0.02
            (spike if z >= zmin else calm).append(j)
            if z >= zmin and d not in cal:
                spike_wknd.append(j)
        if not spike:
            results[name] = None
            continue
        bp = statistics.mean(spike + calm) if (spike or calm) else 0
        results[name] = (len(spike), statistics.mean(spike), bp,
                         statistics.mean(spike_wknd) if spike_wknd else None, len(spike_wknd))
    print("== 维基关注度 → 次日跳变（阈值 z>=%.1f）==" % zmin)
    print("%-26s 尖峰n  P(跳|尖峰)  基率    周末尖峰→周一跳变率  n" % "信号")
    for name, v in results.items():
        if v is None:
            print("%-26s 无尖峰样本" % name)
        else:
            n, p, b, pm, pn = v
            print("%-26s %4d  %.3f      %.3f  %s (n=%s)"
                  % (name, n, p, b, ("%.3f" % pm) if pm is not None else "-", pn or 0))

def main():
    if len(sys.argv) < 2:
        stage_join()
    elif sys.argv[1] == "join":
        stage_join()
    elif sys.argv[1] == "wiki":
        zmin = float(sys.argv[sys.argv.index("--zmin") + 1]) if "--zmin" in sys.argv else 2.0
        stage_wiki(zmin)
    elif sys.argv[1] == "report":
        zmin = float(sys.argv[sys.argv.index("--zmin") + 1]) if "--zmin" in sys.argv else 2.0
        stage_report(zmin)

def stage_report(zmin=2.0):
    bz = load_bz()
    ret = {}
    for i in range(1, len(bz)):
        ret[bz[i][0]] = bz[i][1] / bz[i - 1][1] - 1.0
    days = sorted(ret)
    by = load_daily()
    print("== 事件层回测（GDELT %s 主题）==" % ",".join(sorted(by)) if by else "!! 先跑 join")
    for theme in sorted(by):
        ser = by[theme]
        vd = sorted(d for d, v in ser.items() if v.get("vol_raw") is not None)
        vols = [ser[d]["vol_raw"] for d in vd]
        # 30 根滚动窗的 z（样本不足跳过）
        z = {}
        for i in range(30, len(vd)):
            win = vols[i - 30:i]
            m, s = statistics.mean(win), statistics.stdev(win) or 1.0
            z[vd[i]] = (vols[i] - m) / s
        base_j, base_u = [], []
        hit = defaultdict(list)
        for d, zz in z.items():
            # 次日 = 下一交易日（新闻日 UTC 全天在北京 D+1 08:00 可得不泄漏）
            nxt = [x for x in days if x > d]
            if not nxt:
                continue
            r = ret[nxt[0]]
            j = abs(r) >= 0.02
            base_j.append(j)
            if zz >= zmin:
                base_u.append(j)
                hit["spike"].append(j)
                t = ser[d].get("tone")
                if t is not None:
                    hit["tone_dir"].append(((t < -1) == (r < 0)) if abs(r) >= 0.005 else None)
            else:
                hit["calm"].append(j)
        if not hit["spike"]:
            print("%s: 样本 %d，无 z>=%.1f 尖峰（数据可能还没到）" % (theme, len(base_j), zmin))
            continue
        prec = statistics.mean(hit["spike"])
        calm = statistics.mean(hit["calm"]) if hit["calm"] else None
        print("%s: 基率 P(次日跳)=%.3f | 尖峰后=%.3f (n=%d, 提升=%.2fx) | 非尖峰=%.3f"
              % (theme, statistics.mean(base_j), prec, len(hit["spike"]),
                 prec / calm if calm else float("nan"), calm))
        td = [x for x in hit["tone_dir"] if x is not None]
        if td:
            print("    尖峰日 tone 方向→次日收益符号命中=%.3f (n=%d)" % (statistics.mean(td), len(td)))

if __name__ == "__main__":
    main()
