#!/usr/bin/env python3
"""亚洲电子盘跳变检查（M6，docs/03 §20）——影子层：只出建议，不改提交数值。

在北京 11:40（UTC 03:40）前后跑最合适：此刻 UTC 00:00–03:59 的电子盘小时线
已走完，而 12:00 截止未到 —— 这是全场参赛者都合法可见的增量信息。

规则（162 天离线回测，2026-02→10，docs/03 §20.1/.2）:
  a = (电子盘最后价 - 锚点)/锚点
  a > +2%  → 建议仓位 = **在用档的满档**（price 档 35%／aggr 档 40%，17/17 延续、均值 +5.07%）、建议价 = 电子盘价（ku=1.0）
  a < -2%  → 建议仓位 -10%（31 天均值 -1.34%，弱信号，只做小仓；绝不按电子盘全价做空 kd=0.4）
  其余     → 维持卡上数值；建议价按 kd=0.4/ku=1.0 非对称偏移（MAE 改进 +11.8% 的配置）
10/29 修（换月污染）：Yahoo 的 BZ=F **小时线**按成交量提前换月（10/23 起已切 Jan27），而**日线**要到
合约到期才换（10/28 仍是 Dec26）⇒ 用小时线对 Dec26 锚点算 a 会把 −3.19% 的换月缺口当成行情
（10/29 实算 −4.36%，合约级真值 −1.08%；10/26、10/28 的"跳跌"同型）。现在首选 CNBC 合约级报价
（明确返回合约名 + previous_day_closing）：只有它与锚点同一合约、且落在 UTC 00–04 窗口内才采用，
否则退回 Yahoo 小时线并在 stdout 说明原因。
第二道锁（同日加）：CNBC 不可用时，退回的 Yahoo 小时线必须先过**合约核对**（锚点日区间 + 末根
偏离，见 `_hourly_in_anchor_contract`）；核对不过就**本日不出建议**（宁缺毋错），而不是拿疑似
已换月的序列算 a。10/23–10/28 实测末根偏离 −3.7%…−4.7%，10/09–10/22 最大只有 1.12%。
输出: data/asian_shadow.json（daily.py 影子行读取）+ stdout 两行文本
"""
import csv
import datetime as dt
import json
import os
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
OUT = os.path.join(ROOT, "data", "asian_shadow.json")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
UP_TH, DN_TH, DN_POS, KD = 0.02, -0.02, -0.10, 0.4
ROLL_TOL, LAST_TOL = 0.015, 0.02
CNBC_LIVE_URL = ("https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol"
                 "?symbols=%40LCO.1&requestMethod=itv&noform=1&partnerId=2&fund=1&exthrs=1"
                 "&output=json&events=1")
# 跳涨满档不再写死 0.35：10/15 起 aggr 档是 0.40，旁证文案与卡片不同源就会自相矛盾
# （真正的提交数值由 daily.apply_asian_rule 按所在档的 cfg 决定，本脚本只出建议，§20）
import shadow_track as _st
UP_POS = _st.current_profile()["jp"]


def fetch_hourly():
    url = "https://query1.finance.yahoo.com/v8/finance/chart/BZ=F?interval=1h&range=1mo"
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=25) as r:
        res = json.loads(r.read().decode())["chart"]["result"][0]
    return {time.strftime("%Y-%m-%d %H:%M", time.gmtime(t)): c
            for t, c in zip(res["timestamp"], res["indicators"]["quote"][0]["close"])
            if c is not None}


def fetch_cnbc_live(symbol="@LCO.1"):
    """近月**合约级**报价（CNBC quote 端点，明确返回合约名与到期日）。

    10/29 实测故障：Yahoo 的 BZ=F 小时线按成交量提前换月——10/23 起已是 Jan27，而日线仍停在
    Dec26。两者相差整个换月缺口（10/28：−3.19%）⇒ a 被算成 −4.36%（真值 −1.08%）而误触跳跌。
    本函数只取一条近月报价；调用方必须用 previous_day_closing 与锚点对齐（= 同一张合约）才可采用。
    `symbol` 可指到次月（`@LCO.2` = Jan'27），用于 11/2 那种"目标已是新合约"的跨合约卡
    （10/30 仍是旧合约 Dec26，按官方换月细则不跨）。
    """
    url = CNBC_LIVE_URL.replace("%40LCO.1", urllib.parse.quote(symbol, safe=""))
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        q = json.loads(r.read().decode())["FormattedQuoteResult"]["FormattedQuote"][0]
    return {"name": (q.get("name") or "").strip(), "last": float(q["last"]),
            "prev": float(q.get("previous_day_closing") or 0),
            "expiry": q.get("expiration_date") or "", "at": q.get("last_time") or ""}


def _live_in_window(live, day):
    """报价时刻必须落在 UTC 00:00–04:00（北京 08:00–11:59），否则就是前瞻。"""
    try:
        at = dt.datetime.fromisoformat(live["at"]).astimezone(dt.timezone.utc)
    except (KeyError, TypeError, ValueError):
        return False, None
    start = dt.datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc)
    return (start <= at < start + dt.timedelta(hours=4)), at


def _hourly_in_anchor_contract(hourly, day, anchor_date, anchor):
    """第二道锁：退回 Yahoo 小时线之前，核对它与锚点**是同一张合约**。

    10/29 事故里，只要 CNBC 挂掉就会走这条回落路径，而回落到的序列可能正是已换月的那条。
    核对对象是**实际要用的合并序列**（当次抓取 + 本地缓存），取锚点日（没有就取今天之前
    最近一天），要求：
      ① 锚点落在当日 [lo, hi] 的 ±1.5% 内——结算价本来就是当日成交过的价格；
      ② 当日**末根** bar 与锚点相对差 ≤2%（收盘后到 23:00 的正常漂移）。
    实测分离度：10/09–10/22 末根偏离最大 1.12%、区间全装得下；10/23 起小时线已切 Jan27，
    末根偏离 −3.67%…−4.70%、区间也装不下 Dec26 锚点 ⇒ 全部拦下。
    `len(k) == 16` 过滤缓存里历史混入的 epoch 秒坏键（3,781 条），否则它们会在"取最近一天"
    的兜底里被当成一根 bar。
    """
    keys = [k for k in hourly if len(k) == 16 and k[:10] == anchor_date]
    if not keys:
        keys = [k for k in hourly if len(k) == 16 and k[:10] < day]
        if not keys:
            return False, "本次抓取与本地缓存里没有 %s 及更早的小时线，无法核对合约" % anchor_date
        last_day = max(k[:10] for k in keys)
        keys = [k for k in keys if k[:10] == last_day]
    vals = [hourly[k] for k in keys]
    lo, hi = min(vals), max(vals)
    last = hourly[max(keys)]
    last_dev = abs(last / anchor - 1)
    if not (lo * (1 - ROLL_TOL) <= anchor <= hi * (1 + ROLL_TOL)):
        return False, ("小时线 %s 区间 %.2f–%.2f 装不下锚点 %.2f ⇒ 疑似已换月/不同合约"
                       % (keys[0][:10], lo, hi, anchor))
    if last_dev > LAST_TOL:
        return False, ("小时线 %s 末根 %.2f 与锚点 %.2f 相差 %.2f%% ⇒ 疑似已换月/不同合约"
                       % (keys[0][:10], last, anchor, last_dev * 100))
    return True, ("小时线 %s 与锚点同合约（区间 %.2f–%.2f，末根偏离 %.2f%%）"
                  % (keys[0][:10], lo, hi, last_dev * 100))


def latest_anchor():
    """取**日期最大**的那一行，而不是"先读到的那个文件的末行"。

    10/14 早上撞出来的真缺陷：Yahoo 的日线 bar 比 CNBC 晚发布（今晨 Yahoo 只到 10-12、CNBC 已到 10-13），
    旧写法"Yahoo 文件在就用它的末行" ⇒ 电子盘层拿着**过期一天的锚点**算 a（今晨算出 +0.33%，真值 +1.24%），
    更糟的是 `daily.py` 的新鲜度门发现"建议的锚点日 ≠ 卡片锚点日" ⇒ **整个电子盘层被跳过**、
    卡片悄悄退回模型链 —— 正是 §33④ 那条"电子盘层失灵"的同型故障，只是这次失灵的原因在锚点选择上。
    三条路径的日期都参与比较，**同日则保持 Yahoo 优先**（它的落定时刻是实测过的，CNBC 没有，X1）。

    10/29 修：`BZ_F_daily_5d.csv` 是流水线第一行 `fetch_yahoo --range=5d` 刚写的，而
    `BZ_F_daily_max.csv` 要等后面的 `daily.py` refresh 才补上昨天那根 ⇒ 本脚本跑在它前面时
    会拿**前一天的锚点**，把电子盘层误判成"不新鲜"整层跳过（10/29 实测：10/28=115.32 已经在
    5d 文件里，却用 10/27=113.88 算 a=-2.95%，真值 -4.16%）。5d 放最前，同日仍 Yahoo 优先。
    """
    best = None
    for name in ("BZ_F_daily_5d.csv", "BZ_F_daily_max.csv", "brent_daily_cnbc.csv"):
        p = os.path.join(RAW, name)
        if not os.path.exists(p):
            continue
        last = None
        with open(p) as f:
            for row in csv.DictReader(f):
                try:
                    last = (row["Date"], float(row["Close"]))
                except (KeyError, ValueError):
                    continue
        if last and (best is None or last[0] > best[0]):
            best = (last[0], last[1], name)
    if best is None:
        raise SystemExit("电子盘检查: 两条日线序列都不存在 → 无锚点，不出建议")
    return best


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    symbol, a_date, a_val = "@LCO.1", None, None
    for i, a in enumerate(argv):
        if a == "--symbol" and i + 1 < len(argv):
            symbol = argv[i + 1]
        elif a == "--anchor-date" and i + 1 < len(argv):
            a_date = argv[i + 1]
        elif a == "--anchor" and i + 1 < len(argv):
            a_val = float(argv[i + 1])
    day = time.strftime("%Y-%m-%d", time.gmtime())
    if a_val is not None and a_date:
        ad, P, asrc = a_date, a_val, "manual:cli"
        print("电子盘检查: 锚点用命令行覆盖 %s=%.4f（换月/跨合约卡专用）" % (ad, P))
    else:
        ad, P, asrc = latest_anchor()
    if asrc == "brent_daily_cnbc.csv":
        print("电子盘检查: ⚠ 锚点取自 **%s**（%s=%.2f）——Yahoo 日线序列还没到这一天，"
              "a 会按这条应急锚点算；提交前请按 §9.1 人工复核该源不是盘中值" % (asrc, ad, P))

    # 首选合约级报价：CNBC 明确给出合约名，且 previous_day_closing 必须与锚点对齐
    m = msrc = mwhen = None
    live = None
    try:
        live = fetch_cnbc_live(symbol)
    except Exception as e:
        print("电子盘检查: ⚠ CNBC 合约级报价失败（%s，%s）→ 退回 Yahoo 小时线"
              % (symbol, str(e)[:60]))
    if live:
        in_win, at = _live_in_window(live, day)
        if abs(live["prev"] / P - 1) > 0.005:
            print("电子盘检查: ⚠ CNBC 近月 %s 前结算 %.2f ≠ 锚点 %.2f（不同合约或不可比）"
                  "→ 退回 Yahoo 小时线" % (live["name"], live["prev"], P))
        elif not in_win:
            print("电子盘检查: ⚠ CNBC 报价时刻 %s 不在 UTC 00–04 窗口内 → 退回 Yahoo 小时线（防前瞻）"
                  % live["at"])
        else:
            m, msrc, mwhen = live["last"], "cnbc:%s" % live["name"], at.strftime("%H:%M")
            print("电子盘检查: 采用合约级近月 %s（%s UTC，前结算 %.2f = 锚点）"
                  % (live["name"], mwhen, live["prev"]))

    if m is None:
        try:
            hourly = fetch_hourly()
        except Exception as e:
            print("电子盘检查: ⚠ 两条通道都失败（%s）→ 本日无建议" % str(e)[:60])
            return 1
        cache_p = os.path.join(RAW, "bz_hourly_cache.json")
        cache = {}
        if os.path.exists(cache_p):
            cache = json.load(open(cache_p))
        cache.update(hourly)
        json.dump(cache, open(cache_p, "w"))

        # 筛**合并后**的 cache（上一行已 `cache.update(hourly)` ⇒ 当次抓取的新鲜值优先，本地缓存只兜底）。
        # 10/13 12:36 实测：抓取 HTTP 成功、但正文里没有今天 00–03 的 bar，于是这里判"无小时线 → 无建议"，
        # 而同一时刻本地缓存里已经躺着今天 00:00–03:52 七条。后果不是少一行备注：`daily.py` 的新鲜度门
        # 会因此把电子盘层整体跳过 ⇒ **跳涨档 +35%/跳跌 −10% 那一天不生效**，卡片悄悄退回模型链的 2%
        # （docs/03 §33④，10/13 用户"接"）。窗口筛的仍是 UTC 00–04 = 北京 08:00–11:59 ⇒ 不引入前瞻。
        keys = [k for k in sorted(cache) if k.startswith(day) and int(k[11:13]) < 4]
        if not keys:
            print("电子盘检查: 今日(UTC %s) 00–04 无小时线（当次抓取与本地缓存都没有）→ 无建议" % day)
            return 1
        # 第二道锁：CNBC 不可用时，退回的 Yahoo 小时线必须先证明与锚点同一张合约。
        # 核对不过就**不出建议**——错一张反向卡的代价（10/28：−2.08 分、掉 11 名）远大于少一次建议。
        ok, why = _hourly_in_anchor_contract(cache, day, ad, P)
        if not ok:
            print("电子盘检查: ⚠ %s → 本日不出电子盘建议（宁缺毋错，§69）" % why)
            return 1
        print("电子盘检查: Yahoo 小时线合约核对通过（%s）" % why)
        m = cache[keys[-1]]
        msrc, mwhen = "yahoo:BZ=F 小时线", keys[-1][11:]
        if keys[-1] not in hourly:
            print("电子盘检查: ⚠ 所用末条 %s 取自**本地缓存**（当次抓取没返回它）——数值仍来自 12:00 前的窗口"
                  % keys[-1])
    a = m / P - 1

    if a > UP_TH:
        verdict, pos_sug = "跳涨触发（482 天 20/20 延续、置换 p<1e-4，§26；满档跟所在档）", UP_POS
        pred_sug = m
    elif a < DN_TH:
        verdict, pos_sug = "跳跌（482 天延续 65.2% n=46 p=0.005、留成约 −51% ⇒ 仍只给 −10% 小仓，§26）", DN_POS
        pred_sug = P * (1 + KD * a)
    else:
        verdict, pos_sug = "常规日（|a|≤2%，不触发）", None
        pred_sug = P * (1 + (a if a > 0 else KD * a))

    lines = [
        "电子盘: UTC %s %s 价 %.2f（%s）vs 锚点 %s=%.2f → a=%+.2f%% ⇒ %s"
        % (day, mwhen, m, msrc, ad, P, a * 100, verdict),
        "  影子建议（不改提交值，§20）: 建议价 %.2f（偏移 %+0.2f%%）| 建议仓位 %s"
        % (pred_sug, 100 * (pred_sug / P - 1),
           "维持卡上" if pos_sug is None else "%+.0f%%" % (pos_sug * 100)),
    ]
    json.dump({"utc_day": day, "anchor_date": ad, "anchor": P, "asian": m, "a": a,
               "sug_pos": pos_sug, "sug_pred": pred_sug, "verdict": verdict,
               "src": msrc, "quote_at": mwhen},
              open(OUT, "w"), ensure_ascii=False)
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
