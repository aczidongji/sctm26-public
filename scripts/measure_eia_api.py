#!/usr/bin/env python3
"""EIA v2 API 通道实测与本地 dnav 序列交叉校验（第五轮，2026-10-02 拿到 key）。

纪律：
  - key 只从环境变量 EIA_API_KEY 读取，绝不写进代码、文档或台账。
  - 单请求、请求间 >=2s、429/5xx 不硬重试，直接报告（与 source_log.md 通道表一致）。
  - JSON 单次 5000 行上限 -> 长区间必须按 start/end 分片。
  - API 日频系列在英美假日会**前值回填**（实测见 §16），入库时打标并剔除。

用法:
  python3 scripts/measure_eia_api.py probe        # 枚举路由/频率/facet，看 key 到底解锁了什么
  python3 scripts/measure_eia_api.py xcheck       # API vs 本地 dnav 逐位比对 → measured.json["eia_api"]
  python3 scripts/measure_eia_api.py daily [天数]  # 每日增量入库 → data/raw/eia_api_*.csv + data/api_fetch_log.jsonl
"""
import csv
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
MEASURED = os.path.join(ROOT, "data", "measured.json")
FETCH_LOG = os.path.join(ROOT, "data", "api_fetch_log.jsonl")
BASE = "https://api.eia.gov/v2/"
SLEEP = 2.0

_calls = [0]


def get_key():
    k = os.environ.get("EIA_API_KEY", "").strip()
    if not k:
        sys.exit("缺少环境变量 EIA_API_KEY（本机放在 .env.local，不入库）")
    return k


def api(path, pairs):
    """GET 一个 v2 端点。pairs = [(参数名, 值)]，允许同名多次出现（facet/data 数组）。

    返回 (status, 解析后的 dict 或错误文本)。

    urllib 在本机代理下读大响应会被截断（IncompleteRead），这与 source_log.md 里
    dnav `.xls` 的坑是同一个；因此正文异常时用 curl 同 URL 兜底一次，仍失败就报告不硬重试。
    """
    q = [("api_key", get_key())] + [(k, v) for k, v in pairs if v is not None]
    url = BASE + path.lstrip("/") + "?" + urllib.parse.urlencode(q)
    _calls[0] += 1
    if _calls[0] > 1:
        time.sleep(SLEEP)
    try:
        with urllib.request.urlopen(url, timeout=45) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:400]
    except Exception as e:
        first = "%s: %s" % (type(e).__name__, str(e)[:200])
    import subprocess
    try:
        raw = subprocess.run(["curl", "-sS", "--max-time", "60", url],
                             capture_output=True, text=True, timeout=75)
        return 200, json.loads(raw.stdout)
    except Exception as e:
        return None, "%s | curl 兜底也失败: %s: %s" % (
            first, type(e).__name__, str(e)[:200])


def rows_of(body):
    return body["response"].get("data", [])


# ---------------------------------------------------------------- probe
ROUTES = [
    ("pri/spt", "petroleum/pri/spt", "daily", "官方 Brent/WTI 日现货"),
    ("stoc/wstk", "petroleum/stoc/wstk", "weekly", "WPSR 周度库存"),
    ("pnp/wiupb", "petroleum/pnp/wiupb", "weekly", "WPSR 周度炼厂进料与开工率"),
    ("pnp/wprodrb", "petroleum/pnp/wprodrb", "weekly", "WPSR 周度炼厂+调和商净产量"),
    ("move/wimpc", "petroleum/move/wimpc", "weekly", "WPSR 周度原油进口"),
    ("cons/wpsup", "petroleum/cons/wpsup", "weekly", "WPSR 周度表观消费(product supplied)"),
    ("sum/sndw", "petroleum/sum/sndw", "weekly", "WPSR 周度供给- disposition 全景"),
    ("pri/fut", "petroleum/pri/fut", "daily", "NYMEX 期货价（2024-04-05 后停）"),
    ("sum/snd", "petroleum/sum/snd", "monthly", "月度供给-处置 PSM（1920→，月/年；facets duoarea/product/process/series）"),
    ("cons/psup", "petroleum/cons/psup", "monthly", "月度 Product Supplied 表观消费（1936→）"),
    ("steo", "steo/data", "monthly", "STEO 短期展望：data 端点 = steo/data/data，facet 是 seriesId（非 series），列名 seriesId/seriesDescription；Brent 预测=BREPUUS（前瞻月，非实际）"),
]


def probe():
    print("== 顶层路由 ==")
    for top in ("petroleum", "steo"):
        code, body = api(top + "/", [("response-format", "json")])
        print(" %-10s -> %s" % (top, code))
        if code == 200:
            for r in body["response"].get("routes", []):
                print("     %-14s %s" % (r["id"], r["name"]))
    print("\n== 关心的 route: 频率/facet/区间 ==")
    for label, rid, freq, note in ROUTES:
        code, body = api(rid + "/", [("response-format", "json")])
        if code != 200:
            print(" %-22s -> HTTP %s  %s" % (label, code, str(body)[:120]))
            continue
        r = body["response"]
        print(" %-22s %-28s freq=%-22s span=%s..%s" % (
            label, note,
            ",".join(f["id"] for f in r.get("frequency", [])),
            r.get("startPeriod"), r.get("endPeriod")))
        print("     facets=%s" % ",".join(f["id"] for f in r.get("facets", [])))


# ---------------------------------------------------------------- 数据层
def local_csv_series(fname):
    """读本地宽表 CSV → {series: {date: float}}"""
    out = {}
    with open(os.path.join(RAW, fname)) as f:
        rd = csv.DictReader(f)
        for row in rd:
            d = row["Date"]
            for col in rd.fieldnames:
                if col == "Date":
                    continue
                v = row[col].strip()
                if v:
                    out.setdefault(col, {})[d] = float(v)
    return out


def fetch(rid, freq, series, start, end, chunk_days=120):
    """拉一组系列，返回 ({series: {period: value}}, 覆盖天数, 错误)。

    两层约束都要绕开：JSON 单次 5000 行上限，以及本机代理对大响应正文会截断，
    所以按 120 天分片（日线 2 系列/片 ≈ 240 行）。
    """
    got, warns = {}, []
    s, e = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    cur = s
    while cur <= e:
        nxt = min(cur + dt.timedelta(days=chunk_days), e)
        pairs = [("frequency", freq), ("data[]", "value"),
                 ("start", cur.isoformat()), ("end", nxt.isoformat()),
                 ("length", 4500)]
        pairs += [("facets[series][]", x) for x in series]
        code, body = api(rid + "/data", pairs)
        if code != 200:
            return got, warns, "HTTP %s %s" % (code, str(body)[:200])
        for r in rows_of(body):
            if r.get("value") in (None, ""):
                continue
            got.setdefault(r.get("series", "value"), {})[r["period"]] = float(r["value"])
        if int(body["response"].get("total", 0)) > 4500:
            warns.append("片 %s..%s 可能被截断" % (cur, nxt))
        cur = nxt + dt.timedelta(days=1)
    return got, warns, None


def compare(label, api_map, local_map, tol=0.005):
    common = sorted(set(api_map) & set(local_map))
    diffs = [(d, api_map[d], local_map[d]) for d in common
             if abs(api_map[d] - local_map[d]) > tol]
    res = {"api_rows": len(api_map), "local_rows": len(local_map),
           "overlap": len(common), "exact": len(common) - len(diffs),
           "mismatch": len(diffs),
           "only_api": sorted(set(api_map) - set(local_map))[-6:],
           "only_local": sorted(set(local_map) - set(api_map))[-6:],
           "worst": sorted(diffs, key=lambda x: -abs(x[1] - x[2]))[:5]}
    print("\n[%s] API=%d local=%d 交集=%d 逐位一致=%d 不一致=%d" % (
        label, res["api_rows"], res["local_rows"], res["overlap"],
        res["exact"], res["mismatch"]))
    if diffs:
        print("   最大差异(日期,API,本地):", res["worst"])
    if res["only_api"]:
        print("   仅 API 有:", res["only_api"])
    if res["only_local"]:
        print("   仅本地有:", res["only_local"])
    return res


def xcheck():
    res = {}
    spot = local_csv_series("eia_official_spot_daily.csv")
    m, warns, err = fetch("petroleum/pri/spt", "daily", ["RBRTE", "RWTC"],
                          "2020-01-01", "2026-09-29")
    if err:
        res["spot"] = {"error": err}
        print("现货 FAIL", err)
    else:
        res["spot"] = {s: compare("日现货 " + s, m.get(s, {}), spot.get(s, {}))
                       for s in ("RBRTE", "RWTC")}
        if warns:
            print("警告:", warns)

    st = local_csv_series("eia_wpsr_weekly_stocks.csv")
    want = [s for s in ("WCESTUS1", "WTTSTUS1", "WDISTUS1", "WGFSTUS1") if s in st]
    m, warns, err = fetch("petroleum/stoc/wstk", "weekly", want, "2024-01-05", "2026-09-25")
    if err:
        res["wpsr"] = {"error": err}
        print("WPSR FAIL", err)
    else:
        res["wpsr"] = {s: compare("WPSR " + s, m.get(s, {}), st.get(s, {})) for s in want}
        if warns:
            print("警告:", warns)

    res["local_latest"] = {
        "spot_RBRTE_last_date": max(spot.get("RBRTE", {"-": 0})),
        "stocks_last_date": max(next(iter(st.values()), {"-": 0})),
    }
    res["checked_at_utc"] = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    res["n_calls"] = _calls[0]

    mj = {}
    if os.path.exists(MEASURED):
        with open(MEASURED) as f:
            mj = json.load(f)
    mj["eia_api"] = res
    with open(MEASURED, "w") as f:
        json.dump(mj, f, ensure_ascii=False, indent=1)
    print("\n→ data/measured.json['eia_api'] 已写入，共 %d 次请求" % _calls[0])


# ---------------------------------------------------------------- 每日增量入库
# (输出文件, route, 频率, 系列)
DAILY_SUITES = [
    ("eia_api_spot_daily.csv", "petroleum/pri/spt", "daily",
     ["RBRTE", "RWTC"], 40, 240, "eia_official_spot_daily.csv"),
    ("eia_api_wpsr_stocks.csv", "petroleum/stoc/wstk", "weekly",
     ["WCESTUS1", "WTTSTUS1", "WDISTUS1", "WGFSTUS1"], 42, 900,
     "eia_wpsr_weekly_stocks.csv"),
    ("eia_api_wpsr_supply.csv", "petroleum/cons/wpsup", "weekly",
     ["WRPUPUS2", "WDIUPUS2", "WGFUPUS2", "WKJUPUS2"], 42, 900, None),
    ("eia_api_wpsr_sndw.csv", "petroleum/sum/sndw", "weekly",
     None, 14, 900, None),
]
FETCH_LOG = os.path.join(ROOT, "data", "api_fetch_log.jsonl")


def upsert_long(fname, series_map, meta, ref_csv=None):
    """长表 CSV（date,series,description,units,value,flag），按 (date,series) 幂等覆盖。

    ref_csv 给出时，用它做**假日前值回填**检测：API 有、dnav 无、且等于该系列
    上一交易日的值 ⇒ 不是真实观测（实测见 docs/03 §16），打 BACKFILL 标。
    """
    path = os.path.join(RAW, fname)
    rows = {}
    if os.path.exists(path):
        with open(path) as f:
            for r in csv.DictReader(f):
                rows[(r["date"], r["series"])] = r
    for series, dated in series_map.items():
        d = meta.get(series, {})
        for date, value in dated.items():
            rows[(date, series)] = {
                "date": date, "series": series, "value": value,
                "description": d.get("series-description", ""),
                "units": d.get("units", ""),
                "flag": "",
            }
    if ref_csv and os.path.exists(os.path.join(RAW, ref_csv)):
        ref = local_csv_series(ref_csv)
        for (date, series), r in rows.items():
            known = ref.get(series)
            if not known or date in known:
                continue
            prior_dates = sorted(d for d in known if d < date)
            if prior_dates and abs(r["value"] - known[prior_dates[-1]]) < 1e-9:
                r["flag"] = "BACKFILL"
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["date", "series", "value",
                                          "description", "units", "flag"])
        w.writeheader()
        for key in sorted(rows):
            w.writerow(rows[key])
    return len(rows)


def daily(days_back=40):
    end = dt.date.today()
    start = end - dt.timedelta(days=max(days_back, 14))
    report = {"fetched_at_utc": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
              "window": [start.isoformat(), end.isoformat()], "suites": [], "calls": 0}
    for fname, rid, freq, series, back, chunk, ref in DAILY_SUITES:
        # CLI 的 days_back 只放大"日频"套件的窗口（周度套件窗口固定，放大 sndw 会撞
        # 5000 行上限：559 序列 × 周数）；初次回填历史时用 `daily 760` 这类大参数。
        s = end - dt.timedelta(days=max(days_back, back) if freq == "daily" else back)
        pairs = [("frequency", freq), ("data[]", "value"),
                 ("start", s.isoformat()), ("end", end.isoformat()), ("length", 4500)]
        if series:
            pairs += [("facets[series][]", x) for x in series]
        code, body = api(rid + "/data", pairs)
        if code != 200:
            print("!! %-28s HTTP %s %s" % (rid, code, str(body)[:160]))
            report["suites"].append({"route": rid, "error": str(code)})
            continue
        rs = rows_of(body)
        got, meta = {}, {}
        for r in rs:
            if r.get("value") in (None, ""):
                continue
            sid = r.get("series", "value")
            got.setdefault(sid, {})[r["period"]] = float(r["value"])
            meta.setdefault(sid, {"series-description": r.get("series-description"),
                                  "units": r.get("units")})
        n = upsert_long(fname, got, meta, ref)
        print("  %-26s -> %-24s 取回 %4d 行 / 表内累计 %d 行 / 系列 %d" % (
            rid, fname, len(rs), n, len(got)))
        report["suites"].append({"route": rid, "file": fname, "rows": len(rs),
                                 "series": sorted(got), "total_rows": n})
    report["calls"] = _calls[0]
    with open(FETCH_LOG, "a") as f:
        f.write(json.dumps(report, ensure_ascii=False) + "\n")
    print("\n%d 次请求，已登记 %s" % (_calls[0], os.path.relpath(FETCH_LOG, ROOT)))


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "probe"
    if what == "daily":
        daily(int(sys.argv[2]) if len(sys.argv) > 2 else 40)
    else:
        {"probe": probe, "xcheck": xcheck}[what]()
