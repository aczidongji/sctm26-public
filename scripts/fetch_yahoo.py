#!/usr/bin/env python3
"""2026 四川统计建模竞赛 · Yahoo chart API 期货日线入库。

合规说明:
  - Yahoo chart API 是公开查询端点; 本脚本只发少量单次请求(每个符号 1 次),
    带常规浏览器 User-Agent, 请求间隔 >=3s, 不绕过任何登录/验证/访问控制。
  - 实测(2026-10-02): 单次小请求可用; 批量/无 UA 高频会触发 429 限流(见 data/source_log.md)。
    一旦 429: 退出并保留旧数据, 绝不重试硬打。

用法: python3 scripts/fetch_yahoo.py [BZ=F CL=F ...]   # 默认 BZ=F CL=F
输出: data/raw/<sym>_daily_1y.csv (Date,Open,High,Low,Close; UTC 日期)
      并自动在 data/source_log.md 的"已获取"表追加登记行。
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
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")


def fetch_daily(sym, rng="1y"):
    # 注意: range=max 会退化成月线(实测 n=199 覆盖 19 年)。全历史日线须用 period1/period2。
    if rng == "max":
        url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
               f"?period1=0&period2={int(time.time())}&interval=1d")
    else:
        url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
               f"?range={rng}&interval=1d")
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.loads(r.read().decode())
    res = data["chart"]["result"][0]
    ts = res["timestamp"]
    q = res["indicators"]["quote"][0]
    # provisional 守卫（docs/03 §17.1）：当日 bar 在 UTC 22:00 前是未落定的中间态
    # （实测同一根 bar 一天内漂移 $3.0），绝不写入研究主序列。
    # 常量从 anchor.py 导入，保持与锚点取数/禁区告警单一事实源。
    import datetime as _dt
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from anchor import SETTLE_FINAL_UTC_HOUR
    settled_date = (_dt.datetime.now(_dt.timezone.utc)
                    - _dt.timedelta(hours=SETTLE_FINAL_UTC_HOUR)).date()
    rows = []
    dropped = None
    for i, t in enumerate(ts):
        if q["close"][i] is None:
            continue
        d = time.strftime("%Y-%m-%d", time.gmtime(t))
        if d > settled_date.isoformat():
            dropped = d
            continue
        rows.append([d] + [round(q[k][i], 4) if q[k][i] is not None else ""
                           for k in ("open", "high", "low", "close")])
    if dropped:
        print(f"  (丢弃未落定的 provisional bar {dropped}，最新结算日 = {settled_date})")
    return rows, res["meta"]


def append_source_log(sym, path, rows, meta, rng="1y"):
    with open(path, "rb") as f:
        h = hashlib.sha256(f.read()).hexdigest()[:16]
    # 11/07（docs/03 §85）：这里原来是 `txt.replace("\n## 外部价位的交叉核对", line + marker)`，
    # 与 fetch_cnbc／fetch_eia_bulk 三份复制粘贴同一颗**粘行** bug（marker 的前导换行被当成
    # 上一行的行尾吃掉 ⇒ 表末行与那节标题之间没空行时，新行焊在上一行屁股后面）。
    # 现在四支写入者一律走 srclib.append_row：按行插入 + 列数契约 + 写完自检。
    written = srclib.append_row(
        ["", f"{sym} 日线 (Yahoo chart API, {rng})",
         "Yahoo Finance `query1.finance.yahoo.com` chart 端点",
         f"`query1.finance.yahoo.com/v8/finance/chart/{sym}?range={rng}&interval=1d`",
         time.strftime("%Y-%m-%d %H:%M", time.gmtime()),
         "`Date,Open,High,Low,Close`",
         f"{rows[0][0]} → {rows[-1][0]}",
         len(rows),
         "期货口径研究主序列(赛题目标近似)",
         "公开端点, 低频礼貌请求; 交易所官方结算价以 ICE/CME 为准; sha256[:16]=" + h],
        dedup=[sym, rows[0][0]])          # 旧语义：同符号 + 同起始日期已登记过 ⇒ 跳过
    if written:
        print(f"  → source_log.md 已追加 {sym} 登记 (sha256[:16]={h})")


def main():
    argv = sys.argv[1:]
    rng = "1y"
    if argv and argv[0].startswith("--range="):
        rng = argv.pop(0).split("=", 1)[1]
    syms = argv or ["BZ=F", "CL=F"]
    ok = []
    for i, sym in enumerate(syms):
        if i:
            time.sleep(4)  # 低频礼貌间隔
        fname = sym.replace("=", "_").replace("^", "") + f"_daily_{rng}.csv"
        path = os.path.join(RAW, fname)
        try:
            rows, meta = fetch_daily(sym, rng)
        except Exception as e:
            print(f"[{sym}] 抓取失败: {e}  (保留旧数据, 不重试)", file=sys.stderr)
            continue
        with open(path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Date", "Open", "High", "Low", "Close"])
            w.writerows(rows)
        print(f"[{sym}] {rows[0][0]} → {rows[-1][0]}  n={len(rows)}  "
              f"最新收盘 {rows[-1][4]:.2f}  → data/raw/{fname}")
        append_source_log(sym, path, rows, meta, rng)
        ok.append(sym)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
