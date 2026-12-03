#!/usr/bin/env python3
"""锚点获取与仲裁 + 兜底提交预案（docs/02 §5.6 运维纪律的实现体）。

为什么需要它：docs/03 §15.2 实测，锚点滞后 1 天 = MAE 改进率 −32%、2 天 = −70%。
所以"今天到底用哪个数当锚、这个数是从哪来的、拿不到时怎么降级"必须代码化并留痕，
不能靠人肉记忆。台账 data/anchor_log.csv 同时是复赛的合规过程材料。

合规边界（与通知 §三(2) 一致）：
  - 只打公开查询端点，浏览器 UA，单次请求，源之间 >=3s 间隔；429/403 立即放弃该源并降级，绝不重试硬打。
  - 已知不可用的通道 **不接**：Stooq（JS 验证）、ir.eia.gov（403）、FRED（本机代理截断正文）—— 见 source_log.md。
  - 人工抄价 (--manual) 只登记"公开渠道读数"，来源写清，不改写别人的付费数据。

用法:
  python3 scripts/anchor.py --rebuild [N]        # 用本地已入库序列回放仲裁逻辑（默认 30 天，离线）
  python3 scripts/anchor.py --today              # 抓取 + 仲裁 + 写台账 + 打印今日决策
  python3 scripts/anchor.py --manual 2026-10-12 103.53 "ICE 19:00 London 结算价, 抄自 xxx"
"""
import csv
import datetime as dt
import os
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
LEDGER = os.path.join(ROOT, "data", "anchor_log.csv")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

# 仲裁阈值：由 --rebuild 在 19 年历史上校准，见下方 REBUILD 输出
ALT_TOL = 0.005       # 同标的相关源之间的容忍（>0.5% 视为源不一致，需人工复核）
CASH_GAP_TOL = 0.06   # 期货 1 日收益 与 官方现货 1 日收益 之差的红线（6pp；实测 p95≈4pp）
                      # ⚠ 11/05 队长拍板**废除**这条护栏（docs/03 §77）：常量与分支留着是给
                      # rebuild()/--replay 的历史口径用的，**不得再把 EIA 现货接回输入路径**
STALE_MAX_DAYS = 4    # 锚点日期距今天超过这个天数就降级（>4 天通常是断档或抓取失败）
CAP_HALT_ON_STALE = 0.5   # 降级时的仓位乘数
FALLBACK_EPS = 0.01       # 降级时"报平"的阈值（docs/03 §15.1：ε=1% 时平类占 46.6%，报平不退化）
SETTLE_FINAL_UTC_HOUR = 22   # 当日 bar 视为"已落定"的 UTC 时刻
# 依据是台账里的实物证据，不是猜的：BZ=F 的 2026-10-02 那根日 bar 在同一天里
# 99.40（12:5x UTC 入库）→ 102.42（16:58 UTC 抄进 anchor_log）→ 102.25（三日后复查），
# 而小时线里该会话最后一笔成交是 **20:59:52 UTC**（data/raw/bz_intraday_1h.csv，source_log #19）
# ⇒ Yahoo 的"日线收盘"= **UTC 会话日的最后成交价**，不是 ICE 19:00 London 结算价（口径问题仍未答）。
# 所以 22:00 UTC（留 1 小时尾巴）之后才认这根 bar；北京侧即 06:00。
# docs/02 §4.3.4 的"禁区"线和 daily.ANCHOR_SETTLED_AFTER 都由本常量派生，取数与告警不会各说各话
# （原 docs 写的 03:30 是按"官方何时公布"推的，10/04 晚改成按"我们的取数何时落定"，docs/03 §17.1 有台账证据）。


def latest_settled_date(now=None):
    """此刻**能确定已经是最终结算值**的最后一个交易日（UTC 日期字符串）。"""
    n = now or dt.datetime.now(dt.timezone.utc)
    return (n - dt.timedelta(hours=SETTLE_FINAL_UTC_HOUR)).date().isoformat()


BEIJING_TZ = dt.timezone(dt.timedelta(hours=8))


def beijing_day(run_at=None, now=None):
    """**提交日键 = 北京日**，不是时间戳里那个 UTC 日。

    为什么必须有个唯一的日键函数（10/17 审计 P2-6 的整体改造）：
    北京 = UTC+8 ⇒ 北京 00:00–08:00 这段时间，UTC 日期还是**前一天**。而三个地方
    （daily.registered_today / daily.record_submission / shadow_track 的 sub_date）
    历史上都直接拿 `run_at[:10]`（UTC 日）当"今天" ⇒ 那两个小时出的卡会被记到前一天：
    实交值继承错日、登记错日、影子台账错日。而 `submit_window_status` 判 OK 的窗口
    恰恰从北京 06:00 开始 ⇒ 有 2 小时是"代码说可以交、但一定记错"。

    放 anchor.py 是因为 daily 与 shadow_track 都要用它，而 anchor 谁也不依赖
    （daily import anchor；shadow_track 不能 import daily，会造成循环）。

    `run_at` 两种格式都吃：daily 台账的 `%Y-%m-%dT%H:%M:%SZ`（UTC，按时区换算），
    以及 shadow 台账的 `%Y-%m-%d %H:%M`（本来就是北京时间，直接取日期部分）。
    """
    if run_at:
        s = str(run_at).strip()
        try:
            u = dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
            return u.astimezone(BEIJING_TZ).date().isoformat()
        except ValueError:            # 已经是北京时间格式 / 不可解析 ⇒ 取日期部分，不猜
            return s[:10]
    return (now or dt.datetime.now(dt.timezone.utc)).astimezone(BEIJING_TZ).date().isoformat()


MANUAL_MAX_AGE_DAYS = 5
"""人工锚点作为**当前卡的锚点**的时效（日历天）。

人工抄价是"**那一天**"的官方结算读数，作为那一天的事实它不会过期（所以 `load_manuals`
仍然把全部记录返回，`--rebuild` 回放历史时照旧用它）。会过期的是另一件事：当行情源落后、
`live()` 要拿一条人工记录去**接管当前锚点日**时，那其实是一份 N 天前的抄录，不该再静默
压制自动源（10/17 审计 P2-11）。超过这个天数 ⇒ 不接管 + 告警，改由自动源决定锚点日。
"""


def manual_ages(now=None):
    """台账里每一条人工锚点 → {日期: (值, 距今天数)}。只用于告警与时效判定，**不改取值**。"""
    out = {}
    if not os.path.exists(LEDGER):
        return out
    ref = (now or dt.datetime.now(dt.timezone.utc)).date()
    with open(LEDGER, newline="") as f:
        for r in csv.DictReader(f):
            if r.get("used_source") == "manual" and r.get("used") and r.get("date"):
                try:
                    d, v = dt.date.fromisoformat(r["date"]), float(r["used"])
                except (ValueError, TypeError):
                    continue
                out[r["date"]] = (v, (ref - d).days)
    return out


def read_csv_dates(path, date_col=0, val_col=-1):
    if not os.path.exists(path):
        return {}
    out = {}
    with open(path, newline="") as f:
        rd = csv.reader(f)
        head = next(rd, None)
        if not head:
            return {}
        for row in rd:
            if len(row) <= max(date_col, abs(val_col) if val_col < 0 else val_col):
                continue
            try:
                out[row[date_col]] = float(row[val_col])
            except (ValueError, IndexError):
                continue
    return out


def yahoo_bars(sym, host, rng="1y"):
    """单个公开端点、单次请求 → 升序 [(日期, 收盘), ...]。失败返回 (None, 原因)。"""
    url = ("https://%s.finance.yahoo.com/v8/finance/chart/%s?range=%s&interval=1d"
           % (host, sym, rng))
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA,
                                                   "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            import json
            res = json.loads(r.read().decode())["chart"]["result"][0]
        ts, q = res["timestamp"], res["indicators"]["quote"][0]
        rows = [(time.strftime("%Y-%m-%d", time.gmtime(t)), float(c))
                for t, c in zip(ts, q["close"]) if c is not None]
        return rows, None
    except Exception as e:
        return None, "%s: %s" % (type(e).__name__, str(e)[:90])


def yahoo_settled(sym, host, rng="1y", now=None):
    """锚点 = 最后一根**已落定结算**的 bar，不是当日进行中的那根。

    为什么必须挑（10/04 实测把这条变成代码）：提交窗口 = 北京 00:00–12:00 = UTC 00:00–04:00，
    而 Yahoo 日线在这个时刻的**最后一根是 D 日自己那场还没结算的会话**
    （`data/source_log.md` #8 附注：10-02 同一根 bar 相隔 2 分钟 99.78 → 100.00）。
    直接拿它当锚点会同时踩两个坑：
      ① §15 整套参数是在"上一结算 → 次日结算"口径上定标的，喂半天 bar = 换了决策时点（信号/σ̂ 都变）；
      ② docs/03 §17 实测：**截止时刻价预测当日结算比上一结算差 +2.8%** —— 新鲜并不值钱。
    返回 (已结算 (日期,价) 或 None, provisional (日期,价) 或 None, 错误)。
    provisional 仍然回传，是为了按 §17 的要求每天双记、用初赛 20 天复检这个否证。
    """
    rows, err = yahoo_bars(sym, host, rng)
    if err or not rows:
        return None, None, err or "empty series"
    cut = latest_settled_date(now)
    done = [r for r in rows if r[0] <= cut]
    prov = rows[-1] if rows[-1][0] > cut else None
    if not done:
        return None, prov, "序列 %s 全部晚于结算截止 %s" % (rows[-1][0], cut)
    return done[-1], prov, None


def local_series():
    fut = read_csv_dates(os.path.join(RAW, "BZ_F_daily_max.csv"), 0, 4)
    # eia_official_spot_daily.csv 列 = Date, RWTC(WTI), RBRTE(Brent 现货)
    cash = read_csv_dates(os.path.join(RAW, "eia_official_spot_daily.csv"), 0, 2)
    return fut, cash


# 备用传输路径：(台账里用的源标签, 本地日线文件名)。列序统一：日期=第 0 列、收盘=第 4 列
# （与 fetch_yahoo / fetch_cnbc 的落盘格式一致）。
# 【拿 key 后要改的**唯一一处**】：注册到独立源（FRED / TwelveData / Nasdaq Data Link，
# 注册地址与落盘格式见 docs/02 §6.1）后，在这里加一个二元组即可，其余代码不用动。
WITNESS = [("cnbc:@LCO.1", "brent_daily_cnbc.csv")]


def witness_last(now=None):
    """备用路径里**日期最新**的那根已落定 bar → (日期, 价, 源标签)；没有则 (None, None, None)。

    离线读本地 CSV，不打网络。实测（docs/03 §18）CNBC 与 Yahoo 在 499 个重叠日上逐位一致
    ⇒ 它**不是独立结算价源**，价值有两点：① Yahoo 两条 host 同时挂掉时的应急锚（强制 REVIEW）；
    ② 坏数报警器 + 日历报警器（CNBC 多 13 个美国假日 bar、Yahoo 多 2 天，docs/03 §18.2）。
    """
    cut = latest_settled_date(now)
    best = (None, None, None)
    for label, fname in WITNESS:
        s = read_csv_dates(os.path.join(RAW, fname), 0, 4)
        done = [k for k in s if k <= cut]
        if done and (best[0] is None or max(done) > best[0]):
            d = max(done)
            best = (d, s[d], label)
    return best


def manual_age_days(date, now=None):
    """人工锚点（作为**当前卡锚点**）的年龄，日历天；算不出返回 None。"""
    try:
        ref = (now or dt.datetime.now(dt.timezone.utc)).date()
        return (ref - dt.date.fromisoformat(date)).days
    except (ValueError, TypeError):
        return None


def arbitrate(date, fut_p, fut_a, manual=None, prev=None, witness=None, local=None,
              manual_max_age=None):
    """返回 (used, used_source, flag, note)。manual 优先于自动源（它是交易所口径）。

    `local` = 本地日线里**同一锚点日**的已落定 bar（今晨 fetch 落盘，值≡Yahoo 结算）。
    优先级 manual > q1 > q2 > local > witness 应急 > prev 沿用；抓取失败但本地有新 bar 时
    不再误判 STALE（10/10 实盘教训：日期选择+候选都要看见本地序列）。

    `manual_max_age`（10/17 审计 P2-11）：人工锚点作为**当前卡锚点**的时效（日历天）。
    超过 ⇒ 不再压在阶梯顶部，降为兜底候选 + 写进 note。
      为什么装在这里而不是只在 `m_date > date` 的接管分支：那条分支只在手抄值**比自动源新**
      时才触发，那时它本来就是新的，时效永远用不上。真正会用旧手抄值的是**这条路**——
      自动源落后时 `date` 是旧日，旧日的手抄值照旧压满优先级。
      **默认 None = 不判时效**：`--rebuild` 回放历史时手抄值是"那一天"的事实，回放那一天就该认它。
    """
    cands = []
    if fut_p is not None:
        cands.append((fut_p, "yahoo:query1"))
    if fut_a is not None:
        cands.append((fut_a, "yahoo:query2"))
    if local is not None:
        cands.append((local, "yahoo:local"))
    stale_manual, m_age = False, None
    if manual is not None:
        m_age = manual_age_days(date) if manual_max_age is not None else None
        if m_age is not None and m_age > manual_max_age:
            stale_manual = True
            cands.append((manual, "manual"))       # 过期：只作兜底，不压制自动源
        else:
            cands.insert(0, (manual, "manual"))    # 新鲜：阶梯顶部（交易所口径）
    w_date, w_val, w_src = witness or (None, None, None)
    if not cands:
        if w_val is not None and w_date == date:
            return w_val, w_src, "REVIEW", (
                "Yahoo 两条 host 均失败 → 应急采用备用路径 %s（同锚点日 %s）。"
                "该源的落定时刻未实测（X1），提交前请人工确认它不是盘中值" % (w_src, w_date))
        if prev is None:
            return None, "none", "BLOCK", "无任何锚点，禁止提交方向性仓位"
        return prev, "last_known", "STALE", "全部行情源失败 → 沿用上一交易日收盘"
    used, src = cands[0]
    others = [v for v, s in cands if s != src]
    flag, note = "OK", ""
    if stale_manual:
        note = ("人工锚点 %s 已 %d 天（> MANUAL_MAX_AGE_DAYS=%d）⇒ **不再压制自动源**，仅作兜底"
                % (date, m_age, manual_max_age))
    extra = ""
    if w_val is not None:
        if w_date == date:
            others.append(w_val)      # manual 也要核对：人工抄价写错一位是最常见的坏数
        else:
            extra = "备用路径 %s 日历不齐(%s vs %s)，未参与同日核对" % (w_src, w_date, date)
    if others:
        gap = max(abs(v - used) / used for v in others)
        if gap > ALT_TOL:
            disagree = [v for v in others if abs(v - used) / used > ALT_TOL]
            flag, note = "REVIEW", "源分歧 %.2f%% (%s) > %.2f%%" % (
                gap * 100, ",".join("%.2f" % v for v in disagree), ALT_TOL * 100)
    if extra:
        note = (note + " | " + extra).strip(" |")
    return used, src, flag, note


def cash_gap_check(date, fut, cash):
    """期货锚点 vs 官方现货：只比 1 日收益，绝不比水平（docs/03 §14.1：水平差 $12 是口径差不是错误）。"""
    days = sorted(d for d in fut if d in cash and d <= date)
    if len(days) < 3:
        return None, []
    ds = days[-3:]
    gaps = []
    for i in range(1, len(ds)):
        rf = fut[ds[i]] / fut[ds[i - 1]] - 1.0
        rc = cash[ds[i]] / cash[ds[i - 1]] - 1.0
        gaps.append((ds[i], rf - rc))
    last = gaps[-1][1]
    return last, gaps[:-1]


def hist_gap_stats(fut, cash, n=250):
    days = sorted(d for d in fut if d in cash)
    gaps = sorted(abs(fut[days[i]] / fut[days[i - 1]] - 1.0
                      - (cash[days[i]] / cash[days[i - 1]] - 1.0))
                  for i in range(max(1, len(days) - n), len(days)))
    if not gaps:
        return None
    return {"n": len(gaps), "median": gaps[len(gaps) // 2],
            "p95": gaps[int(0.95 * (len(gaps) - 1))]}


HEADER = ["date", "used", "used_source", "fut_yahoo_q1", "fut_yahoo_q2",
          "cash_eia", "flag", "cash_ret_gap", "cap_mult", "note", "logged_at"]
REPLAY = os.path.join(ROOT, "data", "anchor_replay.csv")


def ensure_ledger():
    if os.path.exists(LEDGER):
        return
    os.makedirs(os.path.dirname(LEDGER), exist_ok=True)
    with open(LEDGER, "w", newline="") as f:
        csv.writer(f).writerow(HEADER)


def write_row(row):
    """台账只追加：同一天的多次抓取/人工覆盖都是运维证据，不互相抹掉。"""
    ensure_ledger()
    with open(LEDGER, "a", newline="") as f:
        csv.writer(f).writerow(row)


def load_manuals():
    """台账里已登记的人工抄价（source=manual）视为权威值。"""
    out = {}
    if not os.path.exists(LEDGER):
        return out
    with open(LEDGER, newline="") as f:
        for r in csv.DictReader(f):
            if r.get("used_source") == "manual" and r.get("used"):
                out[r["date"]] = float(r["used"])
    return out


def decide(date, used, src, flag, note, today=None):
    """把仲裁结果翻译成提交动作。"""
    stale = False
    if today and used is not None:
        d = dt.date.fromisoformat(date)
        stale = (dt.date.fromisoformat(today) - d).days > STALE_MAX_DAYS
    if flag == "BLOCK" or used is None:
        return ("不提交方向性仓位；仅提交兜底：pred=上一收盘, 标签=平, pos=0", 1.0, "BLOCK")
    if flag == "STALE" or stale:
        return ("兜底：锚点=%s(%s) 已过期 → 标签一律报平(ε=%.2f%%), cap×%.2f，"
                "价格改进率预计 −32%%" % (date, src, FALLBACK_EPS * 100,
                                        CAP_HALT_ON_STALE),
                CAP_HALT_ON_STALE, "STALE")
    if flag == "CASH_GAP":
        # 10/16 审计 P0-3 + 用户 10/17 拍板：这个旗标此前是**假的降级**——decide 没有它的分支、
        # daily.live() 又在降级之前调用 decide ⇒ cap_mult 恒 1.0，越 6pp 红线那天照常满档出卡。
        # 拍板结论：真降级，敞口减半。价格链不动（锚点本身没问题，只是期货 vs 官方现货的
        # 1 日收益差越线 ⇒ 怀疑数据口径，不是锚点过期，所以不像 STALE 那样把价格也退回上一收盘）。
        # 【11/05 队长「登记成废除」——本分支保留、逻辑一字未动，但**不许再供电**】：
        #   判据已失效——11/02 起锚点与记分真值同取自 ICE 官方日报 settle 列，两边同源之后
        #   "期现收益差越线"最可能说明战时现货自己乱，而不是锚点有毒（抓坏锚点已由 roll_guard 接管）。
        #   实测初赛 134 行台账里这个旗标响过 **0 次**；且它与 W 翻向互相打架（翻向那一步会把
        #   砍半的 5% 重新抬回 10% 地板）⇒ 连"稳定减半"都做不到。现数与理由见 docs/03 §77。
        #   ⚠ 别把 EIA 现货接回 `eia_official_spot_daily.csv` 这条输入路径——那等于静默重新供电；
        #   报告侧要官方现货只能另建只读输入（配方 measure_eia_api.py:226）。删分支反而更糟：
        #   rebuild()/--replay 的历史读数依赖同一判据，动它=重算 measured.json 那一族。
        return ("现货收益差越红线：锚点=%s(%s) → cap×%.2f（敞口减半；价格链不动）"
                % (used, src, CAP_HALT_ON_STALE), CAP_HALT_ON_STALE, "CASH_GAP")
    if flag == "REVIEW":
        return ("复核后再提交：锚点=%s 来自 %s，%s" % (used, src, note), 1.0, "REVIEW")
    return ("正常提交：锚点=%.2f (%s)" % (used, src), 1.0, "OK")


def rebuild(n):
    fut, cash = local_series()
    if not fut:
        print("本地没有 BZ_F_daily_max.csv，先跑 scripts/fetch_yahoo.py")
        return 1
    gs = hist_gap_stats(fut, cash)
    days = sorted(fut)[-n:]
    print("== 锚点仲裁逻辑回放（离线，用已入库序列）==")
    print("期货/官方现货 1 日收益差的分位数：",
          "n=%s median=%.4f p95=%.4f  → 红线 CASH_GAP_TOL=%.3f" %
          (gs["n"], gs["median"], gs["p95"], CASH_GAP_TOL) if gs else "无现货重叠样本")
    manual = load_manuals()
    rows = []
    flagged = 0
    for i, d in enumerate(days):
        prev = fut[days[i - 1]] if i else None
        used, src, flag, note = arbitrate(d, fut[d], None, manual.get(d), prev)
        # 官方现货比期货晚 1–3 天：只有当重叠序列的最后一天正好是 d 时才做收益差核对
        gap, _ = cash_gap_check(d, fut, cash)
        ov = sorted(x for x in fut if x in cash and x <= d)
        if ov and ov[-1] != d:
            gap, note = None, (note + " 现货未发布(%s)" % ov[-1]).strip()
        if flag != "OK" or (gap is not None and abs(gap) > CASH_GAP_TOL):
            flagged += 1
            flag = flag if flag != "OK" else "CASH_GAP"
        rows.append([d, "%.2f" % used, src, "%.2f" % fut[d], "",
                     "%.2f" % cash[d] if d in cash else "", flag,
                     "%.4f" % gap if gap is not None else "", "1.00", note, ""])
    with open(REPLAY, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        w.writerows(rows)
    print("回放 %d 天：需复核(源分歧/收益差越线) %d 天 → data/anchor_replay.csv"
          "（台账 data/anchor_log.csv 只由 --today/--manual 追加）"
          % (len(rows), flagged))
    for r in rows[-6:]:
        print("   %s used=%-8s src=%-6s fut=%-8s cash=%-8s flag=%-8s gap=%s"
              % (r[0], r[1], r[2], r[3], r[5], r[6], r[7]))
    return 0


def today():
    fut, cash = local_series()
    print("== 每日锚点抓取与仲裁 ==")
    p1, pv1, e1 = yahoo_settled("BZ=F", "query1")
    time.sleep(4)
    p2, pv2, e2 = yahoo_settled("BZ=F", "query2")
    print("  yahoo:query1 已结算 %s %s" % (p1, "" if p1 else "FAIL " + str(e1)))
    print("  yahoo:query2 已结算 %s %s" % (p2, "" if p2 else "FAIL " + str(e2)))
    if pv1:
        print("  （当日 provisional，只登记不使用，docs/03 §17）%s = %.2f" % (pv1[0], pv1[1]))
    w_date, w_val, w_src = witness_last()
    d1 = (p1 or p2 or (None, None))[0]
    if w_val is not None:
        if d1 == w_date and p1:
            print("  备用路径 %s %s = %.2f（同日差 %.3f%%，ALT_TOL=%.1f%%）"
                  % (w_src, w_date, w_val, abs(p1[1] - w_val) / p1[1] * 100, ALT_TOL * 100))
        else:
            print("  备用路径 %s 最新已落定 %s = %.2f（与锚点日 %s 不齐，仅备用）"
                  % (w_src, w_date, w_val, d1))
    else:
        print("  备用路径 %s 无本地数据（先跑对应的 fetch_*.py）"
              % ",".join(l for l, _ in WITNESS))
    manual = load_manuals()
    lsd = latest_settled_date()
    cands_d = [d for d in [(p1 or p2 or (None, None))[0], w_date] +
               [d for d in fut if d <= lsd] if d]
    d1 = max(cands_d, default=None) or ""
    used, src, flag, note = arbitrate(d1 or "", (p1 or (None, None))[1],
                                      (p2 or (None, None))[1],
                                      manual.get(d1 or ""), witness=(w_date, w_val, w_src),
                                      local=fut.get(d1 or ""))
    if pv1:
        note = ("%s | provisional %s=%.2f 未使用" % (note, pv1[0], pv1[1])).strip(" |")
    gap, _ = cash_gap_check(d1 or "", fut, cash)
    today_s = dt.date.today().isoformat()
    act, mult, _ = decide(d1 or "", used, src,
                           flag if flag != "OK" else ("CASH_GAP"
                           if gap is not None and abs(gap) > CASH_GAP_TOL else "OK"),
                           note or ("现货收益差 %.3f" % gap if gap is not None else ""),
                           today_s)
    if d1:
        write_row([d1, "%.2f" % used if used else "", src,
                   "%.2f" % (p1[1] if p1 else 0), "%.2f" % (p2[1] if p2 else 0),
                   "%.2f" % cash[d1] if d1 in cash else "",
                   flag, "%.4f" % gap if gap is not None else "", "%.2f" % mult,
                   note, time.strftime("%Y-%m-%d %H:%M", time.localtime())])
    print("  锚点日 %s 值 %s 源 %s 旗标 %s" % (d1, used, src, flag))
    # 10/17 人工锚点时效（P2-11）：台账里每条手抄值报一次年龄，过期的明确说"不再接管锚点日"。
    ages = manual_ages()
    if src == "manual":
        print("  ⚠ 本卡锚点来自人工抄价（%s，抄录于 %d 天前）⇒ 提交前确认抄的是"
              "**上一个已结算交易日**的官方值" % (d1, ages.get(d1, (None, -1))[1]))
    expired = sorted(d for d, (_v, a) in ages.items() if a > MANUAL_MAX_AGE_DAYS)
    if expired:
        print("  人工锚点已过期（> %d 天，不再用于接管锚点日）：%s"
              % (MANUAL_MAX_AGE_DAYS,
                 "、".join("%s(%d天)" % (d, ages[d][1]) for d in expired)))
    print("  ⇒ 提交决策：%s" % act)
    print("  台账：data/anchor_log.csv")
    if flag != "OK":
        print("  ⚠ 兜底预案：人工抄价后 `python3 scripts/anchor.py --manual %s <价> <来源>`"
              % (d1 or today_s))
    return 0 if flag == "OK" else 2


def manual(date, price, src_note):
    ensure_ledger()
    write_row([date, "%.4f" % price, "manual", "", "", "", "MANUAL", "", "1.00",
               src_note, time.strftime("%Y-%m-%d %H:%M", time.localtime())])
    print("已登记人工锚点 %s = %.4f  来源：%s → data/anchor_log.csv" % (date, price, src_note))
    print("提醒：台账要求写清渠道与采集时刻（通知 §三(2)），报告引用时同批披露。")
    return 0


def main():
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if a[0] == "--rebuild":
        return rebuild(int(a[1]) if len(a) > 1 else 30)
    if a[0] == "--today":
        return today()
    if a[0] == "--manual":
        if len(a) < 4:
            print("用法: --manual YYYY-MM-DD <价格> <来源说明>")
            return 1
        return manual(a[1], float(a[2]), " ".join(a[3:]))
    print("未知参数：%s" % a[0])
    return 1


if __name__ == "__main__":
    sys.exit(main())
