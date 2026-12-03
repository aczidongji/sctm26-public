#!/usr/bin/env python3
"""第二价源：CNBC 公开行情端点的 ICE Brent 日线（@LCO.1）入库 + 与 Yahoo 逐日交叉核对。

为什么需要它（docs/03 §18）：锚点只有一条自动通道（Yahoo `BZ=F`），而 query1/query2 是**同一家**
的不同 CDN，`ALT_TOL` 的"源分歧"检查实际上是空转 —— Yahoo 整体挂掉时我们只能退回人工抄价。
CNBC 是另一条独立传输路径，且明确标注 `exchange=Intercontinental Exchange Europe / source=Exchange`。

诚实边界：**同值不等于同源**。首跑实测 CNBC 与 Yahoo 的日期标注和收盘价逐位相同
（见 `--xcheck` 输出与 docs/03 §18），所以它是**路径冗余 + 坏数报警器**，
不是"第二个独立结算价来源"。真正的独立源（ICE/CME 官方、FRED 分发）仍挂账。

合规：公开 JSON 端点、浏览器 UA、**每次运行最多 2 个请求**、无重试；429/403 直接放弃并保留旧文件。

用法:
  python3 scripts/fetch_cnbc.py            # 抓取入库 + 自动交叉核对
  python3 scripts/fetch_cnbc.py --xcheck   # 离线：只比对已入库的两条序列
输出: data/raw/brent_daily_cnbc.csv（Date,Open,High,Low,Close,Volume；日期标注同 Yahoo 为 UTC 会话日）
"""
import csv
import hashlib
import json
import os
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
import srclib  # noqa: E402  # 11/07（§85）：留痕表**唯一的写入口与读者**；本文件原来自己 replace ⇒ 四份复制粘贴里三份带同一颗粘行 bug
CNBC_CSV = os.path.join(RAW, "brent_daily_cnbc.csv")
YAHOO_CSV = os.path.join(RAW, "BZ_F_daily_max.csv")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
# 1Y 是日线；实测 5Y/MAX 返回的是**周线**聚合（523 根/5 年），不要拿来当日线用
CHART_URL = "https://ts-api.cnbc.com/harmony/app/charts/1Y.json?symbol=%40LCO.1"
TOL = 0.005   # 与 anchor.ALT_TOL 同义：>0.5% 视为源分歧，需人工复核


def fetch_bars():
    """一次请求 → 升序 [(日期, 开, 高, 低, 收, 量)]。"""
    req = urllib.request.Request(CHART_URL, headers={"User-Agent": UA,
                                                     "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=25) as r:
        data = json.loads(r.read().decode())
    bars = data.get("barData", {}).get("priceBars", [])
    rows = []
    for b in bars:
        t = str(b.get("tradeTime", ""))
        if len(t) < 8 or b.get("close") in (None, ""):
            continue
        rows.append(["%s-%s-%s" % (t[0:4], t[4:6], t[6:8]),
                     *[float(b.get(k) or 0.0) for k in ("open", "high", "low", "close")],
                     int(float(b.get("volume") or 0))])
    rows.sort(key=lambda r: r[0])
    # provisional 守卫（docs/03 §17.1）：与 fetch_yahoo 用同一个常量，避免两条序列的"最新日"含义不同
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from anchor import SETTLE_FINAL_UTC_HOUR
    import datetime as _dt
    settled = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(hours=SETTLE_FINAL_UTC_HOUR)).date()
    dropped = [r[0] for r in rows if r[0] > settled.isoformat()]
    rows = [r for r in rows if r[0] <= settled.isoformat()]
    if dropped:
        print("  (丢弃未落定的 provisional bar %s)" % ",".join(dropped))
    return rows


def read_csv_dates(path):
    out = {}
    if not os.path.exists(path):
        return out
    with open(path) as f:
        for row in csv.reader(f):
            if len(row) < 5 or row[0] in ("Date", "date", ""):
                continue
            try:
                out[row[0]] = float(row[4])
            except ValueError:
                continue
    return out


def xcheck():
    """逐日对齐比对 CNBC 与 Yahoo 的收盘。返回 (重叠天数, 不一致天数, 最大相对差)。"""
    cn, yh = read_csv_dates(CNBC_CSV), read_csv_dates(YAHOO_CSV)
    if not cn or not yh:
        print("  缺少序列（CNBC %d 行 / Yahoo %d 行），先跑一次不带 --xcheck 的抓取"
              % (len(cn), len(yh)))
        return None
    common = sorted(set(cn) & set(yh))
    bad = [(d, cn[d], yh[d]) for d in common if abs(cn[d] - yh[d]) / max(yh[d], 1e-9) > TOL]
    gaps = [abs(cn[d] - yh[d]) / yh[d] for d in common]
    print("  重叠 %d 天 | 收盘差 >%.1f%% 的 %d 天 | 最大相对差 %.4f%% | 中位差 %.4f%%"
          % (len(common), TOL * 100, len(bad), 100 * max(gaps), 100 * sorted(gaps)[len(gaps) // 2]))
    only_cn = sorted(set(cn) - set(yh))[-8:]
    only_yh = sorted(set(yh) - set(cn))[-8:]
    print("  仅 CNBC 有(近 8)：%s" % (",".join(only_cn) or "无"))
    print("  仅 Yahoo 有(近 8)：%s" % (",".join(only_yh) or "无"))
    if bad:
        for d, a, b in bad[-10:]:
            print("   ⚠ %s CNBC %.4f vs Yahoo %.4f (差 %.3f%%)" % (d, a, b, 100 * (a - b) / b))
        print("   ⇒ 触发 anchor 的源分歧复核口径：查是哪条路径给了坏数，不要盲信任何一方")
    else:
        print("   ⇒ 全部逐位一致：**这是同一发布宇宙的两条传输路径**，冗余只覆盖"
              "\"Yahoo 整体挂掉\"，不覆盖\"这条序列本身错了\"（docs/03 §18）")
    print("  CNBC 最新日 %s=%.2f / Yahoo 最新日 %s=%.2f"
          % (max(cn), cn[max(cn)], max(yh), yh[max(yh)]))
    return len(common), len(bad), max(gaps)


def append_source_log(rows):
    with open(CNBC_CSV, "rb") as f:
        h = hashlib.sha256(f.read()).hexdigest()[:16]
    # 11/07（docs/03 §85）：原来这一支也是 `txt.replace("\n## 外部价位的交叉核对", line + marker)`，
    # 与 fetch_yahoo／fetch_eia_bulk 同一颗**粘行** bug；顺带补上它一直少的那一列
    # （旧行把"原始出处"和"获取网址"合并成一格 ⇒ 表里 #22 那行历来只有 9 格）。
    written = srclib.append_row(
        ["", "**CNBC 行情端点 @LCO.1（ICE Brent 日线）**",
         "CNBC（`ts-api.cnbc.com`）",
         "`harmony/app/charts/1Y.json?symbol=@LCO.1`（免 key 公开 JSON）",
         time.strftime("%Y-%m-%d %H:%M", time.gmtime()),
         "`Date,Open,High,Low,Close,Volume`",
         "%s → %s" % (rows[0][0], rows[-1][0]),
         len(rows),
         "锚点的**第二传输路径**与坏数报警器；实测与 Yahoo 收盘价逐位一致，故**不算独立结算价源**（docs/03 §18）",
         "浏览器 UA、单次请求、无重试；sha256[:16]=" + h],
        dedup="@LCO.1")
    if written:
        print("  → source_log.md 已追加 @LCO.1 登记 (sha256[:16]=%s)" % h)


def main():
    argv = sys.argv[1:]
    if "--xcheck" in argv:
        return 0 if xcheck() else 1
    try:
        rows = fetch_bars()
    except Exception as e:
        print("CNBC 抓取失败: %s  （保留旧数据，不重试；anchor 会退回 Yahoo/人工）"
              % e, file=sys.stderr)
        return 1
    if len(rows) < 200:
        print("CNBC 返回异常稀少（n=%d），不入库" % len(rows), file=sys.stderr)
        return 1
    with open(CNBC_CSV, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Date", "Open", "High", "Low", "Close", "Volume"])
        w.writerows(rows)
    print("@LCO.1 %s → %s  n=%d  最新收盘 %.2f  → data/raw/brent_daily_cnbc.csv"
          % (rows[0][0], rows[-1][0], len(rows), rows[-1][4]))
    append_source_log(rows)
    xcheck()
    return 0


if __name__ == "__main__":
    sys.exit(main())
