#!/usr/bin/env python3
"""自动核对官方《每日结算与指标排名》xlsx 与本地提交台账。

用法: python3 scripts/parse_settlement.py [xlsx路径]
      不给路径 = docs/每日结算与指标排名/ 下**覆盖日期最新**的那份
      python3 scripts/parse_settlement.py --selfscore   # 不等官方表，用本地台账自评 5 个读数
      （"最新"按文件名里的月日判，**不是字典序**——《截止10月16日》会排在《截至10月14日》前面，见 table_date）
输出: ① 我方(ID711504137)提交状态/结算明细/指标排名  ② 与 data/submissions_log.csv 的差距
      ③ 官方结算价 vs BZ=F 日线收盘逐日核对（口径报警器）
"""
import copy
import csv
import datetime as dt
import glob
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEAM = "ID711504137"
TOTAL_SCORE_DAYS = 20          # 初赛记分日总数：docs/02「为期 20 个交易日」；日历 10/12–11/06 共 20 个工作日（11/07 周六）。
                               # 旧值 17 是把「官方表当时记了 17 天」误当总数 ⇒ 【1104】18 天时
                               # score_days_from_rank 的搜索上界不够，反推出 None。与 report_facts 同一常量。
BEIJING = dt.timezone(dt.timedelta(hours=8))
M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
RNS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def table_date(fn):
    """从文件名里解析"这份表覆盖到哪天"，返回可排序的三元组。

    ⚠ 官方三种写法都出现过：《**截至**10月14日》《**截止**10月16日》，早期还有《10.8》《10.9》，
    10/27 起又改成 **《【1027】每日结算结果与指标（综合排名）》**（方括号里的 MMDD）。
    绝不能用文件名字典序判新旧——"止" U+6B62 < "至" U+81F3 ⇒ 叫《截止…》的**新表永远排在旧表前面**，
    `sorted(glob)[-1]` 会静默选中旧表，整条核对链拿着过期数据还全打印 ✓（10/18 实测踩到）。
    解析不出来就返回 (0,0,0) 排到最后，由 `table_files()` 打警告——**宁可吵也不静默**。
    """
    b = os.path.basename(fn)
    m = re.search(r"(\d{1,2})\s*[月.]\s*(\d{1,2})", b)
    if m:
        return (2026, int(m.group(1)), int(m.group(2)))
    m = re.search(r"[【\[]\s*(\d{2})(\d{2})\s*[】\]]", b)
    if m and 1 <= int(m.group(1)) <= 12 and 1 <= int(m.group(2)) <= 31:
        return (2026, int(m.group(1)), int(m.group(2)))
    return (0, 0, 0)


def table_files(d=None):
    """官方表全集，按覆盖日期**升序**（末位 = 最新）。同日期按 mtime 破平。"""
    d = d or os.path.join(ROOT, "docs", "每日结算与指标排名")
    fs = [f for f in glob.glob(os.path.join(d, "*.xlsx")) if not os.path.basename(f).startswith("~$")]
    return sorted(fs, key=lambda f: (table_date(f), os.path.getmtime(f)))


def newest_table(d=None, quiet=False):
    """取最新那份，并**把选中的与落选的都打出来**——选错文件是静默级缺陷，必须显式对账。"""
    fs = table_files(d)
    if not fs:
        raise SystemExit("docs/每日结算与指标排名/ 下一份 xlsx 都没有 ⇒ 核对没法跑")
    if not quiet:
        print("官方表共 %d 份：%s" % (
            len(fs), "、".join("%s(%s天表)" % (os.path.basename(f)[:12], "%g" % (table_date(f)[1] * 100 + table_date(f)[2]))
                               for f in fs)))
        print("  ⇒ 本次取**最新**的一份：%s" % os.path.basename(fs[-1]))
        bad = [os.path.basename(f) for f in fs if table_date(f) == (0, 0, 0)]
        if bad:
            print("  !! %d 份文件名里解析不出日期，已按最旧处理：%s ⇒ 改名或显式传路径" % (len(bad), "、".join(bad)))
        if len(fs) >= 2 and table_date(fs[-1]) == table_date(fs[-2]):
            print("  !! 最新两份覆盖同一天（%s / %s）⇒ 只有一份是真的，请人工确认" %
                  (os.path.basename(fs[-2]), os.path.basename(fs[-1])))
    return fs[-1]


def sheet_paths(z):
    """按 **sheet 名** 找 xml 路径。10/13 那份《截至10月11日》只给了 03 一个 sheet，
    早先按 sheet1/2/3.xml 位置硬编码直接 KeyError ⇒ 名字必须从 workbook.xml 解析。

    10/14 又补一处：`10.8/10.9` 那两份把 Target 写成 **`/xl/worksheets/sheet1.xml`（带前导斜杠）**，
    旧写法先 `lstrip('/')` 再判 `startswith('xl/')` ⇒ 拼出 `xl/xl/worksheets/...` ⇒ `rows()` 撞上
    KeyError 分支**静默返回 []** ⇒ "本次文件不含该表"这句话对那两份表**是假的**（它们明明 01/02/03 齐全），
    而官方结算 vs BZ=F 的**口径核对因此一直是 0 比对的空检查**。归一化：去前导斜杠、缺 `xl/` 前缀才补。"""
    rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    out = {}
    for s in ET.fromstring(z.read("xl/workbook.xml")).iter(M + "sheet"):
        tgt = (rels.get(s.get(RNS + "id")) or "").lstrip("/")
        if tgt and not tgt.startswith("xl/"):
            tgt = "xl/" + tgt
        out[s.get("name")] = tgt
    return out


def rank_sheet(sp):
    """排名表的 sheet 路径。10/27 起官方把 `03_每日累计指标排名` 改名成 `综合排名`
    （同一份文件里再没有 01/02）⇒ 固定名字查找会读出 0 行，且 `rows()` 对空路径**静默返回 []**。
    旧名优先、新名回退；两者都没有返回 None，由调用方显式报"本次没发排名表"。

    10/26 补发的那份又改叫 `Sheet1`（全簿只有一个 sheet），名字不在上面两种里。
    单 sheet 文件不可能同时有 01/02/03，因此只要文件只有一个 sheet 就取它；
    多 sheet 且无排名表名时仍返回 None，让调用方显式报缺表。"""
    for name in ("03_每日累计指标排名", "综合排名"):
        if name in sp:
            return sp[name]
    if len(sp) == 1:
        return next(iter(sp.values()))
    return None


def score_days_from_rank(rk):
    """从排名表反推记分日数 n。新表只给 `有效提交占比`/`主动交易占比`（= k/n），
    不再给天数列 ⇒ 在 1..TOTAL 范围内找最大的 n，使所有占比 × n 都落在整数上。
    10/27 表实测 13 个取值（0、1/12、…、1）⇒ n=12 唯一命中；找不到返回 None，不猜。"""
    if len(rk) < 2:
        return None
    hdr = {v: k for k, v in rk[0].items()}
    vals = []
    for name in ("有效提交占比", "主动交易占比"):
        c = hdr.get(name)
        if not c:
            continue
        vals += [x for x in (f(r.get(c)) for r in rk[1:]) if x is not None]
    for name in ("有效提交天数", "主动交易天数"):
        c = hdr.get(name)
        if not c:
            continue
        vals += [x for x in (f(r.get(c)) for r in rk[1:]) if x is not None]
        if vals:
            return int(max(vals))
    if not vals:
        return None
    for n in range(TOTAL_SCORE_DAYS, 0, -1):
        if all(abs(v * n - round(v * n)) <= 1e-6 for v in vals):
            return n
    return None


def shared(z):
    try:
        root = ET.fromstring(z.read("xl/sharedStrings.xml"))
    except KeyError:
        return []
    return ["".join(t.text or "" for t in si.iter(M + "t")) for si in root.iter(M + "si")]


def rows(z, sheet, sst):
    """读一张表；表不存在返回 []（单 sheet 的文件不得崩）。"""
    if not sheet:
        return []
    try:
        root = ET.fromstring(z.read(sheet))
    except KeyError:
        return []
    out = []
    for r in root.iter(M + "row"):
        d = {}
        for c in r.iter(M + "c"):
            m = re.match(r"[A-Z]+", c.get("r"))
            if not m:
                continue
            col, t = m.group(0), c.get("t")
            if t == "inlineStr":
                e = c.find(M + "is")
                d[col] = "".join(x.text or "" for x in e.iter(M + "t")) if e is not None else None
            else:
                e = c.find(M + "v")
                if e is None or e.text is None:
                    continue
                d[col] = sst[int(e.text)] if t == "s" else e.text
        out.append(d)
    return out


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


ICE_LONG = os.path.join(ROOT, "data/raw/ice/settle_long.csv")


def ice_settles(path=None):
    """官方 ICE 日报解析出的**逐合约**结算 `{(date, contract): settle}`（`parse_ice_report.py` 产物）。
    文件不存在或没有可用行就返回空 dict ⇒ 调用方回落 `anchor_log`，不报错。"""
    out = {}
    p = path or ICE_LONG
    if not os.path.exists(p):
        return out
    for r in csv.DictReader(open(p)):
        d, c, v = (r.get("date") or "").strip(), (r.get("contract") or "").strip(), f(r.get("settle"))
        if d and c and v is not None:
            out[(d, c)] = v
    return out


def contract_settle(day, anchor_date, anchor_val, st=None, tol=0.005):
    """记分日 `day` 的**合约解析**结算真值：拿当日卡的锚点值反查目标合约，再取该合约在 `day` 的结算。

    为什么不能再拿 `anchor_log.used` 当记分真值：那一列是**卡片锚点账**（次日那张卡要用哪根结算），
    而换月日两个语义会分家——10/30 的记分真值是 **Dec26 的 117.64**（官方就按 Dec26 给这天记分，
    累计收益 +0.2403% 可反证），而 11/2 那张卡的锚点是 **Jan27 的 113.43**（官方细则：11/2 才切新合约）。
    两值差 −3.6%，一列装不下；更糟的是 `daily.py:live()` 在 11/2 会**再追加一行 date=2026-10-30**
    （值是仲裁出来的 Jan27），把先前写对的 Dec26 静默盖掉。⇒ 记分真值必须走合约解析的官方表。

    锚点值本身就是合约指纹：10/30 卡的锚 114.88 在 10/29 只有 Dec26 一根对得上（Jan27=110.80）。
    `anchor_date` 由台账直接给（**不用猜**"最近那个更早的日期"——日报有缺口时那样猜会撞错合约）；
    **唯一命中才采用**，命中 0 个或多个都返回 `(None, None)` 让调用方回落，绝不猜。
    `settle_long.csv` 只覆盖下载过日报的那几天 ⇒ 回落是常态，不是异常。
    """
    st = ice_settles() if st is None else st
    if not st or anchor_val is None or not day or not anchor_date:
        return None, None
    hits = sorted({c for (d, c), v in st.items() if d == anchor_date and abs(v - anchor_val) <= tol})
    if len(hits) != 1:
        return None, None
    return st.get((day, hits[0])), hits[0]


def anchor_log_view(path=None):
    """`anchor_log.csv` 里每个日期仲裁出来的那个值 `{date: used}`。

    ⚠ 这一列的语义是**卡片锚点账**（从那天起那张卡要用哪根结算），不是记分真值——换月日两者分家，
    见 `contract_settle` 的说明 ⇒ 它只当官方 ICE 日报没覆盖这天时的回落，不当第一选择。
    """
    out = {}
    for r in csv.DictReader(open(path or os.path.join(ROOT, "data", "anchor_log.csv"))):
        v = f(r.get("used"))
        if v is not None:
            out[r["date"]] = v
    return out


def settle_of(day, anchor_date, anchor_val, st=None, anch=None):
    """记分日 `day` 的结算真值 + 它是谁：合约解析的官方 ICE 日报优先，回落 `anchor_log`。

    自评分和 `make_figures.daily_ledger` 必须走这**同一个函数**：两处各写一遍解析顺序，改一条漏一条，
    换月日就会出现"图对分错"或"分对图错"，而 fig5_check 那两道总量锁只会把它伪装成口径崩了。
    返回 `(值, 来源, 合约)`；两个源都没有 ⇒ `(None, None, None)`，由调用方 fail-closed。
    """
    st = ice_settles() if st is None else st
    v, c = contract_settle(day, anchor_date, anchor_val, st)
    if v is not None:
        return v, "ice", c
    led = (anchor_log_view() if anch is None else anch).get(day)
    return (led, "anchor_log", None) if led is not None else (None, None, None)


# ── 跨合约（换月）卡的**卡侧**锚点守卫：只报警、不改任何数值、不拦提交 ────────────────
# 官方细则（docs/02 §4.10 FAQ 手册）：近月连续、**日历月底换月**、不复权 ⇒ 10/30（含）之前
# 记分合约 = Dec26，11/2 起 = Jan27（11/1 是周日、无交易）。
# 边界写成 `> 2026-10-30` 而不是 `>= 2026-11-02`：11/1 是周日、无交易，那天出的卡（若有）
# 已经属于新合约口径；而 `daily.live()` 传进来的是**北京日**（提交窗口是北京 00:00–12:00，
# UTC 日键在北京凌晨那 8 小时会早一天）⇒ 用 `>= 11-02` 会在最早那段窗口里把守卫翻回 Dec26，
# 正好是该拦的时候不拦。
ROLL_AFTER = "2026-10-30"
CONTRACT_OLD = "Dec26"
CONTRACT_NEW = "Jan27"


def target_contract(day):
    """记分日 `day` 官方判分用的那个合约（docs/02 §4.10）。`day` 为空 ⇒ None（不猜）。"""
    return None if not day else (CONTRACT_NEW if day > ROLL_AFTER else CONTRACT_OLD)


def roll_guard(card_day, anchor_date, anchor_val, st=None, tol=0.005):
    """出卡前核对：喂进链路的锚点是不是**本卡目标合约**在锚点日的结算。返回 `(ok, msg)`。

    为什么必须拦在卡侧：11/1 用两个锚各模拟出一张卡（Jan27 113.43 / Dec26 117.64），
    两张卡的方向、仓位、`s`/`σ̂`、自检 PASS **逐位相同**，只有价格差 4.21 美元 ⇒
    污染态在卡面上没有任何机器可查的征兆，而 `contract_settle` 那套只活在**记分侧**。
    ICE 日报没覆盖锚点日 ⇒ 不猜、`ok=True` 并在 msg 里写明"未比对"（fail-open：
    拦住不让交比多错 4 美元更贵，但必须让人知道这一卡没被核对过）。
    """
    want = target_contract(card_day)
    if want is None or anchor_val is None or not anchor_date:
        return True, ""
    st = ice_settles() if st is None else st
    got = st.get((anchor_date, want))
    if got is None:
        return True, ("换月守卫**未比对**：ICE 日报没有 %s 在 %s 的结算（记分日 %s 官方按 %s 判分）"
                      "⇒ 提交前人工确认锚点是该合约的上一交易日结算" % (want, anchor_date, card_day, want))
    if abs(got - anchor_val) <= tol:
        return True, ("换月守卫 ✓：锚点 %.2f = %s 在 %s 的结算（记分日 %s 官方按 %s 判分）"
                      % (anchor_val, want, anchor_date, card_day, want))
    hits = sorted({c for (d, c), v in st.items() if d == anchor_date and abs(v - anchor_val) <= tol})
    who = ("命中 %s" % "/".join(hits)) if len(hits) == 1 else (
        ("同时命中 %s" % "/".join(hits)) if hits else "哪个合约都对不上")
    return False, ("!! 换月守卫：记分日 %s 官方按 **%s** 判分 ⇒ 本卡锚点应是 %s 在 %s 的结算 "
                   "**%.2f**，实际喂进来 **%.2f**（%s），差 **%.2f 美元** ⇒ 跨合约污染"
                   "（docs/03 §72②，与 10/29 事故同型）。不改数值、不拦提交，"
                   "但**提交前必须人工确认锚点合约**"
                   % (card_day, want, want, anchor_date, got, anchor_val, who, abs(got - anchor_val)))


# 越小越好；其余默认"越大越好"。排名列本身已给方向，这里只用于打印参考值时的排序。
LOWER_BETTER = {"MAE", "RMSE", "最大连续亏损天数", "最大回撤", "收益波动率", "盈亏切换频率", "综合排名"}


def _rank_table(rk):
    """按 **表头名** 取列（不再硬编码 B/C/N/O——官方哪天加一列就会错位），
    并标出"全场取值完全相同"的退化指标：记分日只有 1 天时 MCC/收益波动率恒为 0，
    这种"排名第 1"是机械的，不能当成绩（docs/03 §30⑥、§34）。"""
    if len(rk) < 2:
        print("  本次文件不含排名表 ⇒ 跳过")
        return
    hdr = rk[0]
    by_name = {v: k for k, v in hdr.items()}
    inds = [v for v in hdr.values() if v and v != "团队ID" and not v.endswith("_排名")]
    me = next((r for r in rk[1:] if r.get("A") == TEAM), None)
    if me is None:
        print("  !! 排名表里找不到 %s ⇒ 官方口径可能改了队号列，人工核对" % TEAM)
        return
    n = len(rk) - 1
    # 10/16 审计：这一列原先印 `"%d" % (100*my/n)` —— ① 整数截断（第 3/405 队印成 "0%"，
    # 看着像最好），② 名字叫"分位"但印的是 my/n="你在前百分之多少"（分位应是 (n-my)/n）。
    # 改成一位小数 + 名字改成"领先%"。
    print("  %-22s %12s %7s %8s %10s %10s %s" % ("指标", "我方", "排名", "领先%", "全场最优", "全场中位", "备注"))
    for name in inds:
        vc, rc = by_name.get(name), by_name.get(name + "_排名")
        if not vc:
            continue
        vals = [f(r.get(vc)) for r in rk[1:] if f(r.get(vc)) is not None]
        if not vals:
            print("  %-22s %12s %7s" % (name, "空", "-"))
            continue
        v = f(me.get(vc))
        allsame = len(set(vals)) == 1
        ordered = sorted(vals, reverse=name not in LOWER_BETTER)
        best, med = ordered[0], ordered[len(ordered) // 2]
        my = f(me.get(rc)) if rc else None
        note = "退化·无信息(全场同值)" if allsame else ""
        print("  %-22s %12s %7s %7.1f%% %10.5g %10.5g %s"
              % (name, ("%.4f" % v) if v is not None else "None",
                 ("%d" % my) if my is not None else "-",
                 (100 * my / n) if my is not None else float("nan"),
                 best, med, note))


def _whatif(rk, argv):
    """反事实位次：把"那天本该交哪两个数"逐个塞回官方口径，看名次会落到哪。

    用法 parse_settlement.py <xlsx> --whatif 锚,真值[,名称:价:仓 ...]
    名次 = 1 + 严格更好的一方队数（与官方排名列在唯一值处一致，并列时会差 1，只作量级参考）。
    """
    i = argv.index("--whatif")
    spec = [s for s in argv[i + 1:] if not s.startswith("-")]
    if not spec:
        print("  --whatif 需要 锚,真值[,名称:价:仓 ...]")
        return
    parts = spec[0].split(",")
    anchor, truth = float(parts[0]), float(parts[1])
    by_name = {v: k for k, v in rk[0].items()}
    maes = [f(r.get(by_name["MAE"])) for r in rk[1:] if f(r.get(by_name["MAE"])) is not None]
    rets = [f(r.get(by_name["累计收益率"])) for r in rk[1:] if f(r.get(by_name["累计收益率"])) is not None]
    r_mkt = (truth - anchor) / anchor
    base_err = abs(anchor - truth)
    print("\n-- 反事实位次（市场收益 %+.4f%%，基线误差 %.4f）--" % (r_mkt * 100, base_err))
    print("   名次 = 1+严格更好队数；与官方排名列在唯一值处一致，并列时可能差 1，只作量级参考")
    print("  %-26s %8s %7s %9s %7s %9s" % ("两个数", "误差$", "MAE名次", "策略收益", "收益名次", "改进率"))
    cases = []
    for extra in parts[2:]:
        nm, pr, po = extra.split(":")
        cases.append((nm, float(pr), float(po)))
    if not cases:
        print("  （没给 名称:价:仓 清单）")
    for nm, price, pos in cases:
        err = abs(price - truth)
        ret = pos * r_mkt
        rm = 1 + sum(1 for v in maes if v < err)
        rr = 1 + sum(1 for v in rets if v > ret)
        print("  %-26s %8.4f %7d %+8.5f%% %7d %8.1f%%"
              % (nm, err, rm, ret * 100, rr, (base_err - err) / base_err * 100))


def _bj_day(r):
    """台账行的**北京提交日**。优先读 daily.py 10/16 起写的 beijing_day 列；
    老行没有这一列 ⇒ 从 run_at（UTC ISO）换算（与 daily.beijing_day_of 同一口径）。"""
    b = (r.get("beijing_day") or "").strip()
    if b:
        return b
    try:
        u = dt.datetime.strptime((r.get("run_at") or "").strip(),
                                 "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
        return u.astimezone(BEIJING).date().isoformat()
    except (ValueError, TypeError):
        return ""


def _bj_dt(r):
    """台账行的北京时刻（datetime）；换算不出来返回 None。"""
    try:
        u = dt.datetime.strptime((r.get("run_at") or "").strip(),
                                 "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    except (ValueError, TypeError):
        return None
    return u.astimezone(BEIJING)


def pick_submitted_rows(rows):
    """挑出每个"提交日"（= 我方 anchor_date）**真正交出去**的那一行。要同时挡住两个坑：

    ① **次日清晨的补写行**：锚点滞后时流水线照常出卡（10/16 审计：73 行里 7 行滞后、
       5 个 anchor_date 横跨两个北京日）。旧写法 `mine[r["anchor_date"]] = r`（取文件末行）
       会拿到那张过期卡 ⇒ 实测 5 个提交日里 3 个刷假警（10-09 差 0.864、10-13 差 0.790）。
    ② **截止后的诊断重跑**：北京 12:00 之后再跑一次，卡片值已经漂移（10-08：11:55 那次是
       104.28 并被提交，16:37 的重跑是 103.736，后者从来没交出去）。
       `shadow_track.card_from_ledger` 早就有这条规矩，这里按同一口径。
    ③ **周末/非交易日的空跑**：anchor 10-09 在周六 10-10 也跑过卡（锚点没更新），但真正的提交
       发生在周一 10-12 ⇒ "最早那个北京日"不等于"交出去的那天"。

    取法：**优先认 `sub_price`**——登记过实交值的行才是真交过的日子；在这些行里取最早那个
    北京日、该日截止前的最后一次运行。没有登记过（漏交/早期）就退回最早北京日的截止前行。
    """
    def _last_before_cutoff(cand):
        before = [(i, r) for i, r in cand
                  if (lambda b: b is not None and (b.hour, b.minute) < (12, 0))(_bj_dt(r))]
        return (before or cand)[-1][1]

    by = {}
    for i, r in enumerate(rows):
        ad = (r.get("anchor_date") or "").strip()
        if ad:
            by.setdefault(ad, []).append((i, r))
    out = {}
    for ad, lst in by.items():
        sent = [(i, r) for i, r in lst if (r.get("sub_price") or "").strip()]
        days = sorted({_bj_day(r) for _, r in (sent or lst)} - {""})
        if not days:
            out[ad] = lst[-1][1]
            continue
        cand = [(i, r) for i, r in (sent or lst) if _bj_day(r) == days[0]]
        out[ad] = _last_before_cutoff(cand)
    return out


def settle_check_msg(n_ok, n_bad):
    """口径核对的收尾消息。**0 比对必须说不计通过**——旧实现只有 if/else 两支，
    于是 10.8/10.9 那两份（表在、因路径 bug 读出 0 行）每次都打「全部一致 (0/0)」报绿灯（docs/03 §40④）。"""
    if n_bad:
        return "  !! 有 %d 天官方结算 ≠ 我们的日线收盘 ⇒ 可能换月/口径漂移，立即复核（docs/02 §4.5）" % n_bad
    if n_ok:
        return "  全部一致 (%d/%d) ⇒ BZ=F 日线收盘 ≡ 官方结算，锚点口径实证无错配" % (n_ok, n_ok)
    return "  !! **未核对**：可比对的天数 = 0（没有 02_每日结算表，或表读不出行）⇒ 这句不许当成通过"


def _missing_msg(z, sp, name, rws):
    """区分"**这张表官方没发**"与"**表在、但我们解析出 0 行**"——后者是自家解析器的缺陷，
    绝不能印成"本次文件不含该表"蒙过去（§40④：10.8/10.9 那两份一直走的是这条假消息）。"""
    if name not in sp:
        return "  本次文件不含「%s」这张表（官方只发了排名表）⇒ 跳过" % name
    if not rws:
        return ("  !!「%s」**表存在但解析出 0 行**（路径 %s，zip 内有=%s）⇒ 这是解析器缺陷，"
                "**不得当成「官方没发」，本项核对未执行**" % (name, sp[name], sp[name] in z.namelist()))
    return ""


def main(path):
    z = zipfile.ZipFile(path)
    sst = shared(z)
    sp = sheet_paths(z)
    sub = rows(z, sp.get("01_每日提交"), sst)
    sed = rows(z, sp.get("02_每日结算"), sst)
    rk = rows(z, rank_sheet(sp), sst)
    print("== %s ==" % os.path.basename(path))
    print("   含 sheet: %s" % ("、".join(sorted(sp)) or "(无)"))

    print("\n-- 我方提交状态（01_每日提交）--")
    m = _missing_msg(z, sp, "01_每日提交", sub)
    if m:
        print(m)
    for d in sub[1:]:
        if d.get("B") == TEAM:
            print("  提交日 %s: %s | 交价 %s 仓 %s | 采用 价=%s 仓=%s | 同日提交数 %s | 异常:%s"
                  % (d.get("C"), d.get("J"), d.get("D") or "-", d.get("E") or "-",
                     d.get("H"), d.get("I"), d.get("R"), d.get("Q") or "无"))

    print("\n-- 我方结算明细（02_每日结算）--")
    off = {}
    m = _missing_msg(z, sp, "02_每日结算", sed)
    if m:
        print(m + "（官方结算价 vs BZ=F 的口径核对跳过）")
    for d in sed[1:]:
        if d.get("A") == TEAM:
            j, k = f(d.get("J")), f(d.get("K"))
            if j:
                off[d.get("D")] = j  # 持仓日(伦敦日) 官方结算真值
            if k:
                off[d.get("E")] = k
            print("  提交日 %s 持仓→%s 结算→%s | 锚 %s→结算 %s | 预测 %s 误差 %s | 仓 %s 盈亏 %.0f 元 | 预方 %s 实方 %s"
                  % (d.get("C"), d.get("D"), d.get("E"), d.get("J"), d.get("K"), d.get("Q"), d.get("T"),
                     d.get("H"), f(d.get("N")) or 0, d.get("R"), d.get("S")))

    print("\n-- 我方指标排名（03，共 %d 队）--" % max(len(rk) - 1, 0))
    _rank_table(rk)
    if rk and len(rk) > 1:
        selfscore_guard(rk)

    # 口径报警器：官方结算价 vs BZ=F 日线收盘
    bz = {}
    for p in (os.path.join(ROOT, "data/raw/BZ_F_daily_max.csv"),
              os.path.join(ROOT, "data/raw/brent_daily_cnbc.csv")):
        if not os.path.exists(p):
            continue
        for row in csv.DictReader(open(p)):
            try:
                bz.setdefault(row["Date"][:10], []).append(float(row["Close"]))
            except (KeyError, ValueError):
                pass
    print("\n-- 口径核对: 官方结算价 vs 我们的日线源 --")
    n_ok = n_bad = 0
    for d, v in sorted(off.items()):
        srcs = bz.get(d) or []
        hit = any(abs(s - v) < 0.005 for s in srcs)
        if srcs:
            n_ok += hit
            n_bad += (not hit)
            print("  %s 官方 %.2f vs 源 %s %s" % (d, v, srcs, "✓" if hit else "!! 不一致"))
    print(settle_check_msg(n_ok, n_bad))

    if "--whatif" in sys.argv:
        _whatif(rk, sys.argv)

    # 与本地台账对照
    slog = os.path.join(ROOT, "data", "submissions_log.csv")
    if os.path.exists(slog):
        mine = pick_submitted_rows(list(csv.DictReader(open(slog))))
        print("\n-- 本地实交 vs 官方采用（提交日 = 我方锚点日；取当天那张卡，不是次日补写的过期卡）--")
        subd = {d.get("C"): d for d in sub[1:] if d.get("B") == TEAM}
        if not subd:
            print("  !! **未核对**：本次文件不含 01_每日提交表（或读不出行）"
                  "⇒ 这一项核对没执行，不许当成通过")
        n_ok = n_bad = 0
        for ad, r in sorted(mine.items()):
            o = subd.get(ad)
            if not o:
                continue
            st = o.get("J")
            off = f(o.get("H"))                       # 官方采用价
            card, subm = f(r.get("pred_price")), f(r.get("sub_price"))
            # 官方看到的是**我们交出去的数**（sub_price），不是模型卡（pred_price）。
            # 旧实现只比 pred_price ⇒ "模型 vs 人工"这条 A/B 线从来没真的跑起来过（10/16 审计）。
            got = subm if subm is not None else card
            tag = "实交" if subm is not None else "卡面(未登记实交)"
            ok = off is not None and got is not None and abs(off - got) < 0.005
            n_ok += bool(ok)
            n_bad += (not ok)
            manual = (subm is not None and card is not None and abs(subm - card) >= 0.005)
            print("  提交日 %s: 官方=%s 采用价 %s | 我方%s %s %s%s" % (
                ad, st, o.get("H"), tag, ("%.4f" % got) if got is not None else "?",
                "✓" if ok else ("(漏交/填充,预期不一致)" if st != "已提交" else "!! 我方自认为交了但官方没有"),
                " 〔当日人工改口：卡面 %.4f〕" % card if manual else ""))
        if subd:
            print("  小计：对上 %d / 不一致 %d" % (n_ok, n_bad))


def selfscore(show=True):
    """**不依赖官方表**，用本地台账把 5 个官方读数自己算出来（每天早晨出卡前跑一次）。

    凭什么是我们自己算而不是继续等表：10/20 用 10/12–10/19 六个记分日做了实证——
    本地重算的 MAE 1.5550 / RMSE 2.2183 / MAE改进率 −0.2196 / RMSE改进率 −0.2024 /
    累计收益率 −0.3452% 与官方 03 表**逐位相同**，且基准 MAE 恰等于
    `mean|锚(D−1) − 锚(D)|` = 1.2750 ⇒ 官方"T 日收盘价"就是我们 06:00 抓的那根 ICE 结算，
    §14.1 的 `+$12.36` 口径之争至此关闭（实证过程见 docs/03 §59①）。

    价值在时延：官方排名表隔 3–4 天才发，等表回来时规则早过了能改的日子。
    改进率的分母按定义就是"守锚"⇒ 改进率为负就是 §35 那场 F/B/Z 之争里**折价在实盘输给了守锚**
    （历史 417 天：折价 +4.55% vs 贴锚 +0.12%）。
    只统计**登记过实交值**（`sub_price` 非空）的日子——官方计的是我们交出去的数，不是模型卡；
    模拟期（10/12 之前）那几天没有实交登记，会被单独列出来而不是混进均值。

    返回 None 或指标 dict（供 `selfscore_guard` 复用）；`show=False` 只算不印。
    """
    slog = os.path.join(ROOT, "data", "submissions_log.csv")
    alog = os.path.join(ROOT, "data", "anchor_log.csv")
    if not (os.path.exists(slog) and os.path.exists(alog)):
        if show:
            print("!! 缺 submissions_log.csv 或 anchor_log.csv ⇒ 自评分跑不了")
        return None
    anch = anchor_log_view(alog)
    today = dt.datetime.now(BEIJING).date().isoformat()
    mine = pick_submitted_rows(list(csv.DictReader(open(slog))))
    st = ice_settles()
    done, wait, noreg, pending, unsettled = [], [], [], [], []
    ice_used, ice_conflict, ice_roll = [], [], []
    for ad, r in sorted(mine.items()):
        d = _bj_day(r)                              # 真值挂在**提交日**上，不是 anchor_date
        a, price = f(r.get("anchor")), f(r.get("sub_price"))
        # 记分真值走 settle_of（合约解析的官方 ICE 表优先、anchor_log 回落）——
        # 逐日图 make_figures.daily_ledger 用的是同一个函数，两边不会各拿一把尺。
        truth, t_src, ice_c = settle_of(d, ad, a, st, anch)
        if t_src == "ice":
            ice_used.append((d, ice_c, truth))
            led = anch.get(d)
            if led is not None and abs(led - truth) > 0.005:
                # 两列分家有两种：**换月**（anchor_log 记的是另一个合约的同日结算，各对各的，
                # 11/2 之后 10/30 那行必然是这样）vs **真不一致**（哪个合约都对不上 ⇒ 口径漂移）。
                # 前者只作说明，后者才报警——否则换月周天天刷假警，真警就被淹了。
                same_day = [(c, v) for (dd, c), v in st.items() if dd == d]
                other = next((c for c, v in same_day if abs(v - led) <= 0.005), None)
                if other:
                    ice_roll.append((d, ice_c, truth, other, led))
                else:
                    ice_conflict.append((d, ice_c, truth, led))
        if price is None:
            noreg.append(d or ad)
            continue
        pos = f(r.get("sub_pos"))
        if pos is None:
            pos = f(r.get("position")) or 0.0
        if truth is None:
            # 缺结算分两种：今天刚交完（正常等结算）vs 记分日已过但两个源都没这根
            # （10/23 就是后者：官方 03 表已覆盖，02 表没发）——后者不该和"没登记实交"混在一起报。
            if d == today:
                wait.append(d or ad)
            elif a:
                unsettled.append(d or ad)
            else:
                noreg.append("%s(锚点为空)" % (d or ad))
            # 待结算日留给 `infer_tail()`：官方 03 表可能已经覆盖这一天，而 02 表没发。
            if d and a:
                pending.append((d, a, price, pos))
            continue
        if not a:
            noreg.append("%s(锚点为空)" % (d or ad))
            continue
        done.append((d, a, price, truth, price - truth, a - truth, pos, pos * (truth - a) / a))
    done.sort()
    if show:
        if ice_conflict:
            print("  !! ICE 日报的合约解析结算与 anchor_log 不一致 %d 天（已采用 ICE 值，且 anchor_log"
                  " 那个值对不上当日**任何**合约）：" % len(ice_conflict))
            for d, c, iv, led in ice_conflict:
                print("     %s %s 结算 %.2f vs anchor_log %.2f（差 %+.2f）⇒ 口径漂移，人工复核"
                      % (d, c, iv, led, iv - led))
        for d, c, iv, oc, led in ice_roll:
            print("  ↳ %s 记分真值取 %s %.2f；anchor_log 记的是 %s %.2f（换月日两列各对各的合约，"
                  "不是口径漂移）" % (d, c, iv, oc, led))
        if ice_used:
            print("  ↳ 记分真值取自官方 ICE 日报（合约解析）%d 天：%s"
                  % (len(ice_used), "、".join("%s=%s %.2f" % (d, c, v) for d, c, v in ice_used)))
        print("-- 官方读数自评（不用等表）--")
        print("  提交日        锚(D-1)     交价   官方结算     价误差$    守锚误差$      仓     当日收益")
        for x in done:
            print("  %s %9.2f %10.2f %9.2f %+10.3f %+11.3f %+8.2f %+9.3f%%"
                  % (x[0], x[1], x[2], x[3], x[4], x[5], x[6], x[7] * 100))
        if wait:
            print("  （今晨抓价后才落定，暂不计入：%s）" % "、".join(wait))
        if unsettled:
            print("  !! 以下 %d 天已登记实交、但 ICE 日报与 anchor_log 都没有官方结算：%s"
                  " ⇒ 可拿官方 03 表做四恒等式反推（report_facts 已支持），或等下一晨抓价/02 表"
                  % (len(unsettled), "、".join(unsettled)))
        if noreg:
            print("  !! 以下 %d 天进不了自评分：%s ⇒ 没登记实交值、或锚点为空"
                  % (len(noreg), "、".join(noreg)))
    if not done:
        if show:
            print("  !! 一个可结算的记分日都没有 ⇒ 下面无法计算，**不许当成通过**")
        return None
    n = len(done)
    mae = sum(abs(x[4]) for x in done) / n
    base = sum(abs(x[5]) for x in done) / n
    rmse = (sum(x[4] ** 2 for x in done) / n) ** .5
    rbase = (sum(x[5] ** 2 for x in done) / n) ** .5
    cum = 1.0
    for x in done:
        cum *= 1 + x[7]
    imp = (1 - mae / base) * 100
    if show:
        print("  n=%d | MAE %.4f | RMSE %.4f | 累计收益率(复利) %+.4f%%" % (n, mae, rmse, (cum - 1) * 100))
        print("  MAE改进率 %+.2f%% | RMSE改进率 %+.2f%%（分母 = 守锚基线 MAE %.4f / RMSE %.4f）"
              % (imp, (1 - rmse / rbase) * 100, base, rbase))
        print("  ⇒ 电子盘折价 vs 守锚（实盘读数）：**%s**，与 §35 的 417 天历史（折价赢 4.55%%）%s"
              % ("折价赢" if imp > 0 else "折价输", "一致" if imp > 0 else "相反"))
    return {"n": n, "mae": mae, "rmse": rmse, "base": base, "rbase": rbase,
            "imp_mae": 1 - mae / base, "imp_rmse": 1 - rmse / rbase, "cum": cum - 1,
            "days": done, "pending": pending,
            "ice_days": ice_used, "ice_conflicts": ice_conflict, "ice_rollover": ice_roll}


def _recompute(done):
    """把逐日元组重新聚合成 selfscore 的五个读数（反推补日后复用同一套算法）。"""
    n = len(done)
    mae = sum(abs(x[4]) for x in done) / n
    base = sum(abs(x[5]) for x in done) / n
    rmse = (sum(x[4] ** 2 for x in done) / n) ** .5
    rbase = (sum(x[5] ** 2 for x in done) / n) ** .5
    cum = 1.0
    for x in done:
        cum *= 1 + x[7]
    return {"n": n, "mae": mae, "rmse": rmse, "base": base, "rbase": rbase,
            "imp_mae": 1 - mae / base, "imp_rmse": 1 - rmse / rbase, "cum": cum - 1,
            "days": done}


def infer_tail(ss, official=None, tol=5e-4):
    """官方 03 表比本地自评多**正好一天**时，用四条官方恒等式反推那天的结算价。

    为什么需要它：官方从 10/13 起只发 `03_每日累计指标排名`，`02_每日结算` 一直缺（§59④）。
    本地 `anchor_log` 因此拿不到 10/23 的结算 ⇒ `--selfscore` 只能算 9 天，而 03 表已经是 10 天。
    若直接拿 9 天的 MAE/RMSE 去和 10 天的名次列比，会得到"现算 47 ≠ 官方 141"这种假警报
    （10/23 夜实测）。官方表给的四个总量恰好够解出那一天：

      ① MAE×n       ⇒ Σ|实交−结算|  ⇒ 该日 |价−结算|
      ② 基准×n      ⇒ Σ|锚−结算|    ⇒ 该日 |锚−结算|
      ③ 两个根取交集 ⇒ 结算价唯一解
      ④ 再用 RMSE 与累计收益两项复核——四项全中才采用，否则宁可不补、继续报"不完整"。

    这是**报表侧的反推，不写任何台账**：`anchor_log.csv` 一个字节不碰，模型/参数更不碰；
    02 表到手后以官方值替换。返回 `(ss, meta)`；不满足条件时原样返回 `ss`。
    """
    if not ss or not official or not official.get("available"):
        return ss, {"ok": False, "reason": "自评或官方表不可用"}
    v = official.get("values") or {}
    n_off = official.get("score_days")
    pending = ss.get("pending") or []
    if n_off != ss["n"] + 1 or len(pending) != 1:
        return ss, {"ok": False,
                    "reason": "官方 %s 天 / 自评 %s 天 / 待结算 %d 天 ⇒ 不是唯一缺日"
                              % (n_off, ss["n"], len(pending))}
    if any(v.get(k) is None for k in ("mae", "rmse", "mae_improve", "cum_ret")):
        return ss, {"ok": False, "reason": "官方四项读数不全"}
    d, anchor, price, pos = pending[0]
    if not anchor or anchor <= 0:
        return ss, {"ok": False, "reason": "缺日锚点不可用"}
    try:
        base_off = v["mae"] / (1 - v["mae_improve"])
        tail_err = v["mae"] * n_off - sum(abs(x[4]) for x in ss["days"])
        tail_anchor_err = base_off * n_off - sum(abs(x[5]) for x in ss["days"])
    except ZeroDivisionError:
        return ss, {"ok": False, "reason": "改进率恰为 1，基准无定义"}
    if tail_err < -tol or tail_anchor_err < -tol:
        return ss, {"ok": False,
                    "reason": "反推的两项误差为负（%.5f / %.5f）⇒ 官方总量与台账不自洽"
                              % (tail_err, tail_anchor_err)}
    cands = []
    for root in (price + tail_err, price - tail_err):
        for root2 in (anchor + tail_anchor_err, anchor - tail_anchor_err):
            if abs(root - root2) <= tol:
                cands.append((root + root2) / 2.0)
    # 两组根可能有 0 个或 2 个交集（2 个说明数据自相矛盾，不能猜）
    if len(cands) == 1:
        truth = cands[0]
    elif len(cands) == 2 and abs(cands[0] - cands[1]) <= tol:
        truth = (cands[0] + cands[1]) / 2.0
    else:
        return ss, {"ok": False,
                    "reason": "价/锚两组根无唯一交集（候选 %d 个）⇒ 官方总量与台账不自洽"
                              % len(cands)}
    day = (d, anchor, price, truth, price - truth, anchor - truth, pos,
           pos * (truth - anchor) / anchor)
    done = sorted(list(ss["days"]) + [day])
    out = _recompute(done)
    out["pending"] = []
    for k in ("ice_days", "ice_conflicts", "ice_rollover"):
        out[k] = ss.get(k, [])
    checks = {
        "mae": abs(out["mae"] - v["mae"]) <= tol,
        "base": abs(out["base"] - base_off) <= tol,
        "rmse": abs(out["rmse"] - v["rmse"]) <= tol,
        "cum": abs(out["cum"] - v["cum_ret"]) <= tol,
    }
    meta = {
        "ok": all(checks.values()),
        "day": d, "anchor": anchor, "price": price, "settle": truth,
        "err": abs(price - truth), "anchor_err": abs(anchor - truth),
        "checks": checks,
        "method": "03 表 MAE/基准/RMSE/累计收益四项恒等式反推；02 表到手后以官方值替换",
        "official_days": n_off,
    }
    if not meta["ok"]:
        meta["reason"] = "四项复核未全中：%s" % checks
        return ss, meta
    out["inferred_tail"] = meta
    out["complete"] = True
    return out, meta


# 与官方 03 表对账的五项：(官方列名, selfscore 键)
_OFFICIAL_PAIRS = (("MAE", "mae"), ("RMSE", "rmse"),
                   ("MAE较基准改进率", "imp_mae"), ("RMSE较基准改进率", "imp_rmse"),
                   ("累计收益率", "cum"))


def _official_from_rank(rk):
    """把 03 表里对账要用的总量抽成 `infer_tail()` 认的 official dict（不依赖 report_facts）。"""
    me = next((r for r in rk[1:] if r.get("A") == TEAM), None)
    if me is None:
        return None
    hdr = {v: k for k, v in rk[0].items()}

    def g(name):
        c = hdr.get(name)
        return f(me.get(c)) if c else None

    days = score_days_from_rank(rk)
    return {"available": True,
            "values": {"mae": g("MAE"), "rmse": g("RMSE"),
                       "mae_improve": g("MAE较基准改进率"),
                       "rmse_improve": g("RMSE较基准改进率"),
                       "cum_ret": g("累计收益率")},
            "score_days": int(days) if days is not None else None,
            "score": g("总分"), "score_rank": g("综合排名")}


def selfscore_guard(rk):
    """口径漂移报警器：官方表到手时，把「本地自评」与「官方读数」逐项对一次。

    自评分的前提是那条恒等式（官方结算 ≡ 我方锚点，10/20 实证）。它一旦失效——官方换价格源、
    换月、或某根锚点不是官方那根——自评分会**继续自信地打印错数**，而这恰好是它取代"等表"之后
    没人会发现的静默故障。⇒ 官方表每到位一次就复核一次，五项全对才继续信自评分。

    10/23 起 03 表比台账多一天（02 表断供）⇒ 先用同一套四恒等式反推缺日再比，
    否则五项会整排报"不一致"，把"缺一天"误报成"口径崩了"。
    反方向同理（10/31 补）：拿**旧表**跑时官方天数比台账少，整排"不一致"是基线错位而不是口径漂移，
    ⇒ 把自评截到官方那个天数再比，旧表也能当一次真核对，而不是只能报假警。
    """
    ss = selfscore(show=False)
    print("\n-- 自评分 vs 官方表（口径报警器）--")
    if not ss:
        print("  !! 本地一个可结算记分日都算不出 ⇒ 本项核对未执行，不许当成通过")
        return
    # show=False 时 selfscore 自己不打印 ⇒ 真口径冲突必须在这里补喊出来，不能因为调用方静音就吞掉
    for d, c, iv, led in ss.get("ice_conflicts") or []:
        print("  !! %s 记分真值 %s 结算 %.2f 与 anchor_log %.2f 不一致，且后者对不上当日**任何**合约"
              " ⇒ 口径漂移，人工复核（本次已采用 ICE 值）" % (d, c, iv, led))
    off_meta = _official_from_rank(rk)
    n_raw = ss["n"]
    ss, inf = infer_tail(ss, off_meta)
    if inf.get("ok"):
        print("  ↳ 03 表比台账多一天，已反推 %s 结算 %.2f（价误差 %.2f / 锚误差 %.2f）；"
              "只用于本次核对，不写台账"
              % (inf["day"], inf["settle"], inf["err"], inf["anchor_err"]))
    n_off = (off_meta or {}).get("score_days")
    if n_off and n_off < n_raw:
        ss = _recompute(sorted(ss["days"])[:n_off])
        print("  ↳ 官方表只覆盖 %d 个记分日、本地台账已有 %d 天 ⇒ 自评截到前 %d 天（%s…%s）再比；"
              "**基线对齐，不是口径漂移**" % (n_off, n_raw, n_off, ss["days"][0][0], ss["days"][-1][0]))
    elif n_off and n_off > ss["n"]:
        if n_off == n_raw + 1:
            print("  !! 官方表恰好多一天但四恒等式反推未成立：%s ⇒ 官方总量与台账不自洽，人工复核"
                  % inf.get("reason", "（无原因）"))
        else:
            print("  !! 官方表覆盖 %d 天、本地只算得出 %d 天（不是「恰好多一天」⇒ 无法反推）"
                  " ⇒ 本项核对未执行，不许当成通过" % (n_off, n_raw))
        return
    me = next((r for r in rk[1:] if r.get("A") == TEAM), None)
    if me is None:
        print("  !! 排名表里找不到 %s ⇒ 本项核对未执行" % TEAM)
        return
    hdr = {v: k for k, v in rk[0].items()}
    bad = 0
    for name, key in _OFFICIAL_PAIRS:
        col = hdr.get(name)
        off = f(me.get(col)) if col else None
        if off is None:
            print("  %-18s !! 官方列缺失 ⇒ 不计通过" % name)
            bad += 1
            continue
        # 官方四舍五入到 4 位发布；我们的复利口径若与官方不同，这一项会先跳出来
        d = abs(ss[key] - off)
        bad += (d > 0.0005)
        print("  %-18s 自评 %+.4f / 官方 %+.4f  差 %.4f %s"
              % (name, ss[key], off, d, "✓" if d <= 0.0005 else "!! 不一致"))
    print("  ⇒ 五项一致，「官方结算 ≡ 我方锚点」本期仍成立，自评分可继续当前置读数"
          if not bad else
          "  !! 有 %d 项对不上 ⇒ 停信自评分，回到等 02_每日结算表并人工复核口径" % bad)


if __name__ == "__main__":
    if "--selfscore" in sys.argv:
        sys.exit(0 if selfscore() else 1)
    pos_args = [a for a in sys.argv[1:] if not a.startswith("-")]
    p = pos_args[0] if pos_args else newest_table()
    main(p)
