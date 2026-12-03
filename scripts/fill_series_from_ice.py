#!/usr/bin/env python3
"""fill_series_from_ice.py —— 用 ICE 官方日报补研究主序列里缺失的交易日 bar。

为什么需要它（11/05 实盘）：Yahoo `BZ=F` 的 2026-11-04 那根**整根缺失**，而两条 host 都活着、
`query1` 正常返回 11-02 → 11-03 → **11-05**。既有的两道告警都只比"最后一天"
（`daily.refresh_local_series` 比 `last < 已结算日`）⇒ 洞落在末根时它喊"信号过期"，
而洞落在动量窗**中间**时卡面全绿、s/σ̂ 静悄悄偏。今天补上那根实测 s +0.118 → −0.219（差 0.337），
不是可以忽略的量级。

它只补 `data/raw/BZ_F_daily_max.csv`（读这个文件的是 pitlib / backtest_sweep / daily 的信号链），
不碰参数、不碰锚点台账、不碰记分真值。合约一律走 `parse_settlement.target_contract()`
（docs/02 §4.10 的唯一口径，换月日前 Dec26、之后 Jan27），**Close 取官方 settle 列而不是 close 列**
——11/03 那根就是 close 104.27 / settle 103.60，两列差 0.67，而整条序列的 Close 历来 ≡ 结算
（docs/03 §76：重叠 4 天 4/4 对上 settle、4/4 对不上 close）。

幂等性是这块的核心要求：`daily.py:701` 的 refresh 一旦触发就 `fetch_yahoo --range=max`
**整文件重写**，手抄的补根第二天必被抹掉。所以补洞必须是"每天都能从本地官方件重算出来"的一步，
而不是仓库里一行来历不明的数字。顺序要求：本脚本跑在 `daily.py` **之前**——补完正好
`last == 已结算日` ⇒ refresh 不再抓 ⇒ 补的根活着进卡面。

用法:
  python3 scripts/fill_series_from_ice.py              # 补洞 + 报疑似洞
  python3 scripts/fill_series_from_ice.py --check      # 只报不写（体检/回归用）
退出码: 0 = 能给出"序列是齐的"这个结论（含"刚补了根"）
        2 = 给不出这个结论：有疑似洞 / 证据源过期导致检测是瞎的 / 重复日放弃写入
        （两种都不阻塞流水线，但必须让人在日志里看见）
"""
import argparse
import csv
import datetime as dt
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
SERIES = os.path.join(RAW, "BZ_F_daily_max.csv")
SETTLE_LONG = os.path.join(RAW, "ice", "settle_long.csv")
WTI = [os.path.join(RAW, "CL_F_daily_max.csv"), os.path.join(RAW, "CL_F_daily_5d.csv")]
ICE_DIR = os.path.join(ROOT, "data", "数据")
SUSPECT_WINDOW_D = 45    # 只在这个天数窗内喊"疑似缺 bar"（mom(20)+σ 拖尾吃得下的那一截）

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def num(x):
    try:
        return float(str(x).strip())
    except (TypeError, ValueError):
        return None


def read_series(path):
    """(表头, 行列表, {日期: 行})。缺文件返回 ([], [], {}) ⇒ 由调用方决定是不是错误。"""
    if not os.path.exists(path):
        return [], [], {}
    with open(path, newline="") as f:
        rows = list(csv.reader(f))
    if not rows:
        return [], [], {}
    hdr, body = rows[0], rows[1:]
    return hdr, body, {r[0]: r for r in body if r}


def settled_dates(ice_settles, target_contract):
    """{日期: (合约, 官方整行)} —— 日报里每个有结算值的交易日，按 §4.10 挑目标合约。"""
    by_date = {}
    for r in ice_settles:
        d = (r.get("date") or "").strip()
        if not d or num(r.get("settle")) is None:
            continue
        by_date.setdefault(d, []).append(r)
    out = {}
    for d, rows in by_date.items():
        want = target_contract(d)
        hit = [r for r in rows if (r.get("contract") or "").strip() == want]
        if hit:
            out[d] = (want, hit[0])
    return out


def wti_dates(wti_paths):
    """WTI 序列里出现过的日期 —— 用来证明"那天两个交易所都开了市"，不需要自带假日表。"""
    ds = set()
    for p in wti_paths:
        _, body, _ = read_series(p)
        ds.update(r[0] for r in body if r and re.match(r"^\d{4}-\d\d-\d\d$", r[0]))
    return ds


def main(argv=None):
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--series", default=SERIES)
    ap.add_argument("--settle-long", default=SETTLE_LONG)
    ap.add_argument("--wti", nargs="*", default=WTI)
    ap.add_argument("--ice-dir", default=ICE_DIR, help="日报 PDF 目录（回归挂临时目录用）")
    ap.add_argument("--cut", default=None, help="已结算截止日（默认取 anchor.latest_settled_date()）")
    ap.add_argument("--check", action="store_true", help="只报不写")
    ap.add_argument("--machine", action="store_true",
                    help="只打一行机器可读摘要（FILLED/SUSPECTS/LEGACY/EVID_LAST），给 daily.py 接线用")
    a = ap.parse_args(argv)

    import anchor                                   # 复用落定时刻常量，不自造
    from parse_settlement import ice_settles, target_contract

    hdr, body, have = read_series(a.series)
    if not hdr:
        print("!! 研究主序列读不出来（%s）⇒ 本次不补" % a.series)
        return 0
    cut = a.cut or anchor.latest_settled_date()

    with open(a.settle_long, newline="") as f:
        ice_rows = list(csv.DictReader(f)) if os.path.exists(a.settle_long) else []
    official = settled_dates(ice_rows, target_contract)

    filled, suspects = [], []
    for d in sorted(k for k in official if k <= cut):
        if d in have:
            continue
        contract, r = official[d]
        settle, close_col = num(r.get("settle")), num(r.get("close"))
        # 收尾零裁掉 ⇒ 与 fetch_yahoo 落盘的写法一致（那文件里是 100.8 / 103.6，不是 100.80000）
        row = [d, r.get("open", "").strip(), r.get("high", "").strip(),
               r.get("low", "").strip(), ("%.4f" % settle).rstrip("0").rstrip(".")]
        note = ""
        if close_col is not None and abs(close_col - settle) > 0.005:
            note = "（官方 close %.2f ≠ settle，按口径取 **settle**）" % close_col
        missing_ohlc = [k for k in ("open", "high", "low") if num(r.get(k)) is None]
        if missing_ohlc:
            row[1:4] = ["", "", ""]
            note += " !! 官方 %s 列缺 ⇒ 三列留空（只有 Close/settle 被信号链用到）" % "/".join(missing_ohlc)
        filled.append((d, row, contract, r.get("source", ""), note))

    known = set(official) | set(have)
    # 疑似洞只喊**信号窗那一截**：序列早年本来就有缺口（BZ=F 起点 2007、Yahoo 早年稀疏），
    # 全历史一比就是 1783 个噪声 ⇒ 天天喊等于没人信（§76 那条"宁可吵也不静默"反过来同样成立：
    # 吵错地方等于把真报警埋了）。mom(20)+σ 拖尾吃的是最近几十天 ⇒ 只看窗内。
    since = (dt.date.fromisoformat(cut) - dt.timedelta(days=SUSPECT_WINDOW_D)).isoformat()
    wt = wti_dates(a.wti)
    evid_last = max(wt) if wt else ""
    # 证据源（WTI 日线）自己过期时，"疑似洞 0 个"是**瞎**不是"干净" ⇒ 必须分开喊（11/05 队长
    # "起码不能出错"点的那条：检测器不能静默失效）。判据：证据连窗口的起点都没覆盖到。
    blind = (not wt) or (evid_last < since)
    suspects, legacy = [], 0
    for d in sorted(x for x in wt if x <= cut):
        if d in have or d in known:
            continue
        if d >= since:
            suspects.append(d)
        else:
            legacy += 1

    pdfs = set()
    for p in glob.glob(os.path.join(a.ice_dir, "B_*.pdf")):
        m = re.search(r"B_(\d{4}_\d\d_\d\d)\.pdf$", os.path.basename(p))
        if m:
            pdfs.add(m.group(1).replace("_", "-"))
    uningested = sorted(d for d in pdfs if d not in known)

    def say(s):
        if not a.machine:
            print(s)

    say("── 补洞 vs ICE 官方日报（序列 %s，截止 %s）──" % (os.path.basename(a.series), cut))
    if not filled:
        say("  官方日报覆盖的日子序列里都有 ⇒ 补 0 根")
    for d, row, contract, src, note in filled:
        say("  %s 补 %s  O=%s H=%s L=%s C=%s  合约=%s  来源=%s%s"
            % ("[检查]" if a.check else "[写入]", d, row[1], row[2], row[3], row[4],
               contract, src, (" " + note) if note else ""))
    if uningested:
        say("  ℹ 目录里有 %d 份日报还没入库（%s）⇒ 那些天的洞补不了，"
            "先跑 `python3 scripts/parse_ice_report.py data/数据/B_%s.pdf`"
            % (len(uningested), ",".join(uningested[-3:]),
               uningested[-1].replace("-", "_")))
    if suspects:
        say("  !! 疑似缺 bar %d 个：%s ⇒ WTI 有那根、布伦特没有、ICE 日报也没覆盖到那一天 ⇒ "
            "**未补**（宁可空着喊人，不拿别的源凑）。这一条就是「洞落在窗口中间时卡面全绿」的兜底"
            % (len(suspects), ",".join(suspects[-8:])))
    if legacy:
        say("  ℹ 窗外历史缺口 %d 个（早于 %s）⇒ 与本次信号窗无关，只登记不喊" % (legacy, since))
    if blind:
        say("  !! 疑似洞检测**现在是瞎的**：证据源（WTI 日线）最新只到 %s，连窗口起点 %s 都没覆盖"
            "⇒ 本行报的「疑似洞 0 个」不等于序列没有洞" % (evid_last or "（读不到文件）", since))

    wrote = 0
    if not a.check and filled:
        merged = body + [row for _, row, _, _, _ in filled]
        merged.sort(key=lambda r: r[0])
        dates = [r[0] for r in merged]
        if len(set(dates)) != len(dates):
            dup = sorted(x for x in set(dates) if dates.count(x) > 1)
            say("!! 补完出现重复日 %s ⇒ 放弃写入" % ",".join(dup))
            blind = True                       # 没写成 ⇒ 状态未知，按瞎处理喊人
            filled = []
        else:
            tmp = a.series + ".tmp"
            with open(tmp, "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(hdr)
                w.writerows(merged)
            os.replace(tmp, a.series)
            wrote = 1
            say("  补 %d 根 | 疑似洞 %d 个 | 序列 %d → %d 行"
                % (len(filled), len(suspects), len(body), len(merged)))
    if not wrote:
        say("  补 %d 根 | 疑似洞 %d 个 | 文件未改动" % (len(filled), len(suspects)))

    if a.machine:
        print("FILLED=%d SUSPECTS=%d LEGACY=%d UNINGESTED=%d EVID_LAST=%s BLIND=%d WROTE=%d"
              % (len(filled), len(suspects), legacy, len(uningested), evid_last,
                 int(blind), wrote))
    # 退出码 2 = 这一轮没能给出"序列是齐的"这个结论（有疑似洞 / 检测是瞎的 / 重复日放弃写入）
    return 2 if (suspects or blind) else 0


if __name__ == "__main__":
    sys.exit(main())
