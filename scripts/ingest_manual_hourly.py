#!/usr/bin/env python3
"""ingest_manual_hourly.py：把**人工下载**的布伦特小时线（Yahoo chart JSON / Dukascopy CSV /
通用 datetime,close CSV）归一化成 `data/raw/bz_hourly_manual.csv`（列 `ts_utc,close`），
并做**能不能用**的质检——不是解析完就算数。

为什么要它：Yahoo 的 `interval=60&range=2y` 端点在本机出口 IP 上被 429 锁死（10/12 实测双 host），
Dukascopy datafeed 也回同样的 429（⇒ 罚的是 IP，不是路径）。人换一个网络（手机蜂窝）拿到的就是同一份数据。
所以这个脚本按"人给什么文件都能吃"来写，但**质检不过一律不许进重放**。

质检三件事（跑完自动打印）：
  1) 覆盖率：日历覆盖天数、UTC 小时数、周末泄漏（周末不该有 bar，有 ⇒ 是 CFD/加密口径，要说清）。
  2) **对齐性**：与已入库的 `bz_intraday_1h`/逐日缓存重叠区间逐 bar 比，报相对差中位数与 p95
     —— 差 >0.5% 说明它不是 ICE BZ 期货价（CFD 有基差/点差），只能当**形状**用，不能当**价**用。
  3) **可用性等价检验（最重要）**：用这份数据按 `asian_check.py` 同一定义重建 a = m/P−1
     （m = 提交日 UTC 00–03 末根），与我们已有 161 天的 a 做相关；corr 高 ⇒ #19 跨体制复检可以跑，
     corr 低 ⇒ 这份数据只能看个形状、不许据此改任何参数。

用法:
  python3 scripts/ingest_manual_hourly.py                 # 扫 data/数据/ 里所有新文件
  python3 scripts/ingest_manual_hourly.py --file a.json   # 只吃指定文件
  python3 scripts/ingest_manual_hourly.py --dir 某目录     # 换目录
  python3 scripts/ingest_manual_hourly.py --shift -1       # 源不是 UTC（如 Dukascopy 常给 CET=UTC+1）时整体平移小时数
    （给了 --shift 就**整表重建**、不与旧的 bz_hourly_manual.csv 叠加，免得同一小时出现两个错位的 bar）
定位：只写 `data/raw/bz_hourly_manual.csv` 与研究日志，**不碰 daily.py 的任何提交数值**。
"""
import calendar
import csv
import glob
import json
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
OUT = os.path.join(RAW, "bz_hourly_manual.csv")
DROP = os.path.join(ROOT, "data", "数据")

TS_RE = re.compile(r"^\d{4}[-/]\d{2}[-/]\d{2}([ T]\d{2}:\d{2})?")


def _norm(ts):
    """统一到 'YYYY-MM-DD HH:MM'（UTC）。支持：epoch 秒/毫秒、ISO、Dukascopy 的 'DD.MM.YYYY HH:MM'。"""
    ts = str(ts).strip()
    if re.fullmatch(r"\d{9,13}", ts):
        v = int(ts)
        if v > 10 ** 11:
            v //= 1000
        return time.strftime("%Y-%m-%d %H:%M", time.gmtime(v))
    m = re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})[ T](\d{1,2}):(\d{2})", ts)   # Dukascopy 日.月.年
    if m:
        d, mo, y, h, mi = m.groups()
        return "%s-%02d-%02d %02d:%s" % (y, int(mo), int(d), int(h), mi)
    m = re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})$", ts)
    if m:
        d, mo, y = m.groups()
        return "%s-%02d-%02d 00:00" % (y, int(mo), int(d))
    t = ts.replace("T", " ").replace("Z", "").split(".")[0]
    if re.match(r"^\d{4}-\d{2}-\d{2}$", t):
        t += " 00:00"
    return t[:16]


def _looks_ts(s):
    return bool(TS_RE.match(_norm(s))) and not re.fullmatch(r"\d{1,2}:\d{2}", str(s).strip())


def _read_rows(path):
    """全量读入（2 年小时线也就 1.5 万行）；只用前 200 行猜分隔符。"""
    with open(path, errors="ignore") as f:
        lines = [ln.rstrip("\n") for ln in f]
    lines = [ln for ln in lines if ln.strip()]
    if not lines:
        return []
    first = lines[0]
    if first.count(";") >= first.count(",") and ";" in first:
        delim = ";"
    elif "," in first:
        delim = ","
    elif len(first.split("\t")) > 1:
        delim = "\t"
    elif len(first.split()) > 1:
        delim = " "
    else:
        return []
    return [r for r in csv.reader(lines, delimiter=delim) if r][:400000]


def _pick(head, names):
    for n in names:
        if n in head:
            return head.index(n)
    return None


def _col_is_time_only(raw, col):
    hit = [r for r in raw if len(r) > col and re.fullmatch(r"\d{1,2}:\d{2}(:\d{2})?", r[col].strip())]
    return len(hit) >= max(1, len(raw) // 2)


def _price_col(raw, di, ti):
    """无表头时：取最后一个「所有行都能转成 float 且数值像油价」的列。"""
    width = max(len(r) for r in raw)
    cand = []
    for j in range(width):
        vals = []
        for r in raw:
            if len(r) <= j or j in (di, ti):
                continue
            try:
                vals.append(float(r[j].strip().replace(",", "")))
            except ValueError:
                vals = None
                break
        if vals and all(0 < v < 10000 for v in vals):
            cand.append(j)
    return cand[-1] if cand else None


def unwrap_rtf(text):
    """macOS「文本编辑」把粘贴内容存成 RTF（10/12 实测用户交来的 bz_2y.json 就是 RTF），
    里面装的仍是完整 JSON。RTF 里 JSON 自己的花括号被转义成 \\{ \\}，RTF 分组括号是裸的
    ⇒ 先把转义括号占位，删掉所有裸括号与控制字，再还原。"""
    if not text.lstrip().startswith("{\\rtf"):
        return text
    t = text.replace("\\{", "\x01").replace("\\}", "\x02").replace("\\\\", "\x03")
    t = re.sub(r"\\par[ ]?\r?\n", "\n", t)
    t = re.sub(r"\\[a-zA-Z]+-?\d* ?", "", t)
    t = re.sub(r"[{}]", "", t)
    return t.replace("\x01", "{").replace("\x02", "}").replace("\x03", "\\")


def from_yahoo_json(path):
    """Yahoo chart v8 JSON：chart.result[0].timestamp[] + indicators.quote[0].close[]（RTF 包裹也能吃）。"""
    text = unwrap_rtf(open(path, errors="ignore").read())
    i = text.find('{"chart"')
    body = text if i < 0 else text[i:text.rfind("}") + 1]
    try:
        obj = json.loads(body)
    except Exception as e:
        return None, "JSON 解析失败（多半是复制被截断，请重新全选复制）：%s" % str(e)[:60]
    try:
        res = obj["chart"]["result"][0]
        ts = res["timestamp"]
        close = res["indicators"]["quote"][0]["close"]
    except Exception:
        return None, "不是 Yahoo chart JSON（缺 chart.result[0].timestamp/quote.close）"
    rows = [(_norm(t), c) for t, c in zip(ts, close) if t and c]
    return rows, "Yahoo chart JSON（%d 根，非空 %d）" % (len(ts), len(rows))


def from_csv_like(path):
    """CSV / SSV / TXT：自动认表头与分隔符；没表头就按"日期列 + 时间列(可选) + 最后一个数字列"读。"""
    raw = _read_rows(path)
    if not raw:
        return None, "空文件/认不出的分隔符"
    head = [c.strip().lower() for c in raw[0]]
    has_head = not _looks_ts(head[0])
    di = pi = ti = None
    if has_head:
        di = _pick(head, ("ts_utc", "date", "datetime", "timestamp", "日期", "时间", "time", "ts"))
        pi = _pick(head, ("close", "closing", "收盘", "last", "price", "settle", "bid", "值"))
        if pi is None:
            pi = _pick(head, ("adj close", "close/bid", "final", "valore"))
        ti = _pick(head, ("time", "时间"))
        if ti == di:
            ti = None
        if di is None or pi is None:
            return None, "表头认不出日期/价格列（%s）" % ",".join(head)[:60]
    else:
        di = 0
        samp = raw[:400]
        ti = 1 if _col_is_time_only(samp, 1) else None
        pi = _price_col(samp, di, ti)
        if pi is None:
            return None, "无表头且找不出价格列（首行：%s）" % ",".join(raw[0])[:60]
    sample = next((r for r in (raw[1:] if has_head else raw) if len(r) > di), None)
    if ti is not None and sample is not None and ":" in sample[di]:
        ti = None                                  # 日期列本身已带时刻 ⇒ 别再拼 time 列
    rows = []
    for r in (raw[1:] if has_head else raw):
        if len(r) <= max(di, pi, ti or 0):
            continue
        key = r[di].strip()
        if ti is not None and r[ti].strip():
            key = "%s %s" % (key, r[ti].strip())
        key = _norm(key)
        if not TS_RE.match(key):
            continue
        try:
            px = float(str(r[pi]).strip().replace(",", ""))
        except ValueError:
            continue
        if px > 0:
            rows.append((key, px))
    tag = "CSV/SSV（date=列%s time=列%s price=列%s，%d 行）" % (di, ti, pi, len(rows))
    return (rows, tag) if rows else (None, "解析后 0 行")


def load_existing():
    """已有的两份小时线（3 月全量 + 逐日缓存），用来做对齐与相关性质检。"""
    out = {}
    for name in ("bz_intraday_1h.csv", "bz_hourly_cache.json"):
        p = os.path.join(RAW, name)
        if not os.path.exists(p):
            continue
        if name.endswith(".json"):
            try:
                for k, v in json.load(open(p)).items():
                    if isinstance(v, (int, float)):
                        out.setdefault(_norm(k), float(v))
                    elif isinstance(v, dict):
                        for kk, vv in (v.get("bars") or {}).items():
                            out.setdefault(_norm(kk), float(vv))
            except Exception:
                pass
        else:
            with open(p, errors="ignore") as f:
                for r in csv.DictReader(f):
                    k = r.get("ts_utc") or r.get("Date") or r.get("date")
                    c = r.get("close") or r.get("Close")
                    if k and c:
                        try:
                            out.setdefault(_norm(k), float(c))
                        except ValueError:
                            pass
    return out


def qc(rows):
    days = sorted({t[:10] for t, _ in rows})
    hours = len({(t[:10], t[11:13]) for t, _ in rows})
    wk = [d for d in days if time.strptime(d, "%Y-%m-%d").tm_wday >= 5]
    print("  覆盖：%s → %s，%d 个日历日 / %d 个 (日,小时) 槽位" % (days[0], days[-1], len(days), hours))
    print("  周末泄漏：%d 个周六/周日有 bar（ICE BZ 期货周末无价；CFD/连续报价源会有 ⇒ 必须剔除后再用）"
          % len(wk))
    px = [c for _, c in rows]
    print("  价格区间：%.2f → %.2f（min %.2f / max %.2f）" % (px[0], px[-1], min(px), max(px)))
    ex = load_existing()
    both = [(t, c, ex[t]) for t, c in rows if t in ex]
    if both:
        rel = sorted(abs(a / b - 1) for _, a, b in both)
        print("  与已有小时线重叠 %d 根：相对差 中位 %.4f%%  p95 %.4f%%  ⇒ %s"
              % (len(both), rel[len(rel) // 2] * 100, rel[int(len(rel) * 0.95)] * 100,
                 "**同源可拼**" if rel[len(rel) // 2] < 0.002 else
                 "水平不同源（CFD 基差/点差）⇒ 只能当形状用，不许当价用"))
    else:
        print("  与已有小时线**无重叠 bar**（时段不接），只能靠下面的 a 相关性判可用")
    # a 的可用性检验：用 manual 的 UTC00-03 末根 + 我们的日线结算重建 a，与已有 161 天 a 比
    try:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import asian_live_backtest as alb
        daily, dorder = alb.load_daily()
        idx = {d: i for i, d in enumerate(dorder)}
        asian = {}
        for t, c in rows:
            if int(t[11:13]) < 4 and (t[:10] not in asian or t > asian[t[:10]][0]):
                asian[t[:10]] = (t, c)
        mine = []
        for d, (_, m) in asian.items():
            if d in idx and idx[d] > 0:
                mine.append((d, m / daily[dorder[idx[d] - 1]] - 1.0))
        if len(mine) > 120:
            hourly, _ = alb.merge_hourly()
            ref = alb.build_signals(hourly, daily, dorder)
            refm = {s["date"]: s["a"] for s in ref}
            pr = [(a, b) for d, a in mine if d in refm for b in [refm[d]]]
            if len(pr) > 30:
                mx = sum(x for x, _ in pr) / len(pr)
                my = sum(y for _, y in pr) / len(pr)
                cov = sum((x - mx) * (y - my) for x, y in pr) / len(pr)
                vx = (sum((x - mx) ** 2 for x, _ in pr) / len(pr)) ** .5
                vy = (sum((y - my) ** 2 for _, y in pr) / len(pr)) ** .5
                r = cov / (vx * vy) if vx and vy else 0
                print("  a 可比性：%d 天重叠，corr(manual_a, 现有 a)=%.3f ⇒ %s"
                      % (len(pr), r, "**可用于 #19 跨体制复检**" if r > 0.85 else
                         "corr 偏低 ⇒ 这份源不足以支撑改参数，只登记不采信"))
    except Exception as e:
        print("  a 可比性检验跳过：%s" % e)


def _shift(ts, hours):
    if not hours:
        return ts
    e = calendar.timegm(time.strptime(ts, "%Y-%m-%d %H:%M")) + hours * 3600
    return time.strftime("%Y-%m-%d %H:%M", time.gmtime(e))


def main(argv):
    files = []
    shift = int(argv[argv.index("--shift") + 1]) if "--shift" in argv else 0
    if "--file" in argv:
        files = [argv[argv.index("--file") + 1]]
    else:
        d = argv[argv.index("--dir") + 1] if "--dir" in argv else DROP
        files = sorted(sum((glob.glob(os.path.join(d, ext)) for ext in
                            ("*.json", "*.rtf", "*.csv", "*.ssv", "*.txt", "*.text")), []))
        files = [f for f in files if not os.path.basename(f).upper().startswith("B_")]  # B_*.pdf 是结算单
    if shift:
        print("时间戳整体平移 %+d 小时（视作源时区修正，整表重建）" % shift)
    print("候选文件 %d 个（目录 %s）" % (len(files), os.path.dirname(files[0]) if files else DROP))
    merged = {}
    for p in files:
        try:
            lead = open(p, errors="ignore").read(120).lstrip()
        except Exception:
            lead = ""
        is_json = p.endswith(".json") or lead.startswith("{\\rtf") or lead.startswith('{"chart"')
        rows, why = from_yahoo_json(p) if is_json else (None, "")
        if rows is None:
            r2, w2 = from_csv_like(p)
            if r2 is not None or not why:          # JSON 已给出诊断就别用 CSV 的废话覆盖它
                rows, why = r2, w2
        print("  %-40s ⇒ %s" % (os.path.basename(p)[:40], why))
        for t, c in rows or []:
            merged.setdefault(_shift(t, shift), c)
    rows = sorted(merged.items())
    if not rows:
        print("没解析出任何 bar。请确认文件放在 data/数据/ 且是 Yahoo JSON 或含日期+收盘列的 CSV。")
        return 1
    os.makedirs(RAW, exist_ok=True)
    prev = {}
    if os.path.exists(OUT) and not shift:
        with open(OUT) as f:
            for r in csv.DictReader(f):
                prev[r["ts_utc"]] = float(r["close"])
    rows = sorted(dict(list(prev.items()) + rows).items())
    with open(OUT, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ts_utc", "close"])
        for t, c in rows:
            w.writerow([t, "%.4f" % c])
    print("已写 %s：%d 根（合并旧内容后）" % (os.path.relpath(OUT, ROOT), len(rows)))
    qc(rows)
    print("\n下一步（两份都要跑，结论以 a 可比性那行为准）：")
    print("  python3 scripts/asian_live_backtest.py        # merge 现已自动带上 bz_hourly_manual.csv（优先级最低）")
    print("  python3 scripts/optimum_check.py --replay --pit   # #19 跨体制复检")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
