#!/usr/bin/env python3
"""每日提交流水线驱动 —— docs/02 §5.1 的 DailyLoop，把 anchor → PIT 特征 → 预测/仓位 → 台账串起来。

为什么现在要它（docs/03 §12.6）：锚点仲裁(anchor.py)和 PIT 数据层(pitlib.py)都建好了，
但**没有任何一个脚本产出一天的提交物**（明日价 + 明日仓位 + 方向标签）。10/12 首个提交日
之前必须补上，否则又是手工。本脚本 = DataAgent+Feature+Forecast+Risk+Review 的最小可运行合流，
SubmitAgent 那一层是"打印一张可照抄的提交卡 + 落台账"（QQ 群物理通道待组委会答复，见 §4 P1）。

参数不自己拍：全部读 `data/measured.json["scorer"]["top"][profile]`（§15 全参数扫描的产物），
默认 profile=**aggr**（10/15 用户拍板加注，§44；可 `PROFILE=price` 回滚）。其余可选 --profile price|strategy|stability|flat。
注意：`--replay` 的历史基线卡读数（§35 那五张：+0.0200 等）是 **price 档**时代记的，对数时要显式加 `--profile price`，否则仓位会按 aggr 档放大 4 倍。

降级阶梯（§5.6，与 anchor.decide 一致，绝不空提交）：
  OK/REVIEW → 正常；STALE → 标签报平(ε=1%) + cap×0.5 + 价=上一收盘；BLOCK → 兜底中性提交并停手。

提交窗口（组委会答复 10/04，docs/02 §4.3）：每日 **00:00–12:00 北京时间**。本脚本对窗口做
两件事，**都只告警、不改任何数值**（时刻之外的口径仍未获答复，见 §4.2 第 2 条）：
  ① 窗口外运行 → 明告"现在交不进去"，卡片仅供准备；
  ② 窗口前半段（北京 00:00–06:00，= anchor.SETTLE_FINAL_UTC_HOUR 换算过来的时刻；
     在这之前 `yahoo_settled()` 只会给我们前一日的结算，当日 bar 还是未落定的中间态）
     → 明告锚点大概率过期，等价 docs/03 §15.2 的 lag=1（MAE 改进率 −32%）。
     建议排班：08:00 开工 / 11:00 出卡 / 11:45–11:55 终版。

用法:
  python3 scripts/daily.py --today                 # 线上：抓锚点+出提交卡+落 runs/ 与台账
  python3 scripts/daily.py --replay 2015-10-15     # 离线回放某天（不联网、**不写台账**，只验链路）
  python3 scripts/daily.py --replay-range A B      # 离线跑一段，统计（含降级触发次数）
  python3 scripts/daily.py --today --profile stability
"""
import argparse
import datetime as dt
import json
import math
import os
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import anchor            # noqa: E402  锚点仲裁 + 降级决策
import pitlib            # noqa: E402  PIT 数据层
import backtest_sweep as bs  # noqa: E402  build_primitives/make_signal/仓位公式（与扫描逐字一致）
import parse_settlement as ps  # noqa: E402  跨合约（换月）卡的卡侧锚点守卫：只报警、不改数值

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEASURED = os.path.join(ROOT, "data", "measured.json")
# 10/15 用户拍板加注 ⇒ 在用档就是 aggr；此前默认还是 price，队员直接敲本脚本会拿到 -2% 而非 -8%
# （10/15 11:19 实测撞到）。回滚不改代码：PROFILE=price python3 scripts/daily.py --today --asian-live
DEFAULT_PROFILE = os.environ.get("PROFILE", "aggr")
SUB_LOG = os.path.join(ROOT, "data", "submissions_log.csv")
# 电子盘层的当日建议文件（由 asian_check.py 写）。做成模块常量是为了**能被测试替换**——
# apply_asian_rule 直接读真文件的话，回归测试就会踩到 11:40 cron 正在用的实盘输入。
ASIAN_SHADOW = os.path.join(ROOT, "data", "asian_shadow.json")
RUNS = os.path.join(ROOT, "data", "runs")

SERIES_PREFIX = {"WTT": "WTTSTUS1", "WCR": "WCESTUS1", "WCS": "WCSSTUS1",
                 "WDI": "WDISTUS1", "WGF": "WGFSTUS1", "WKJ": "WKJSTUS1"}
SUB_HEADER = ["run_at", "anchor_date", "anchor", "anchor_src", "flag",
              "pred_price", "chg_pct", "label", "position", "cap_mult",
              "profile", "signal", "sigma", "review_pass", "note",
              # model_position = 电子盘层、w_fix **和 cap_mult** 三者之前的模型链输出。必须单列：
              # hyst=1.0 是拿"上一日的模型仓位"定标的（回测里 prev 永远 ≤cap=0.10），
              # 而电子盘跳变日会往同一本台账写 0.20/0.35 ⇒ 迟滞会把跳变仓整只继承到次日、
              # 甚至压过当日反向信号（10/12 复现：prev=+0.20, s=−0.6 ⇒ 输出 +0.20）。
              # 10/12 复查又补一刀：cap_mult（降级日 ×0.5）**也不能**进链——回测的 positions_path
              # 里没有这个乘子，把缩放后的 0.01 当 prev 会把次日的迟滞阈值悄悄减半。
              "model_position",
              # 实交三列（10/12 起）：模型卡 ≠ 用户真正交的东西。每天核验要能审计，
              # 就必须留下"模型说什么 / 我们交什么 / 谁决定的"三条痕，次日结算表回来才做得成 A/B。
              "sub_price", "sub_pos", "sub_src",
              # 10/22（P1-2）：sub_src 语义拆分。旧口径把"人工照抄卡面"和"人工改口"都记成
              # `manual`（因为 --src 的默认值就是 manual）⇒ 68 条有实交值的行里 59 条 manual、
              # 只有 10/14 那天 9 条 model，要分清哪条是改口只能去比 sub_price == pred_price
              # （A5 第 28–31 行被迫写了一段"靠数值反推语义"的读法）。现在：
              #   sub_src        ∈ manual | model | shadow   —— "谁按的键"，口径不变（历史值不改写）
              #   changed        ∈ 0 | 1                     —— "交的和卡面是否逐位相同"
              #   sub_src_legacy = 旧语义（照抄也记 manual）—— 仅作历史对照，新行留空
              # 判据与旧代码那句 `same` 完全同源（sub_matches_card），只是把结论落盘。
              "changed", "sub_src_legacy",
              # 10/16 审计补的两列（P0-1/P0-2，都只留痕、不改任何提交数值）：
              # beijing_day = 这张卡归属的**北京提交日**（run_at 是 UTC，北京 00:00–08:00 会落到前一天）
              # anchor_lag_td = 锚点日比"该提交日应取的锚点"滞后几个**交易日**（0 = 正常）
              "beijing_day", "anchor_lag_td"]

# 组委会答复（10/04）：提交窗口 = T+1 日 00:00–12:00（北京）。
CN = ZoneInfo("Asia/Shanghai")
WINDOW_CLOSE = dt.time(12, 0)
# 锚点定稿时刻 = anchor.SETTLE_FINAL_UTC_HOUR 换算成北京（22:00 UTC → 北京 06:00）。
# 它不是"公布时刻的猜测"，而是 `anchor.yahoo_settled()` 真正会接受 D-1 那根 bar 的最早时刻，
# 两边由同一个常量推导，不会漂移。早于它取到的是 D-2 结算 = 等价 lag=1（−32%），
# 所以这里**只打告警**（时刻仍待 M0/M4 实测确认），但取数已经先于告警把 provisional 挡掉了。
ANCHOR_SETTLED_AFTER = dt.time((anchor.SETTLE_FINAL_UTC_HOUR + 8) % 24, 0)
SCHEDULE_HINT = "建议排班：08:00 起流水线 / 11:00 出卡 / 11:45–11:55 终版（窗口只到 12:00，下午没有补救）"


def submit_window_status(now=None, anchor_date=None):
    """返回 (在窗口内且锚点已定稿?, 告警文案或 None)。

    "太早"这一条不是拍脑袋的时刻表：它等于 `anchor.SETTLE_FINAL_UTC_HOUR` 换算到北京，
    也就是 `yahoo_settled()` 开始接受新结算的时刻。两者由同一个常量推导，不会各说各话。
    周末/周一早上是合法的（那时最新结算本来就是上一交易日），所以这里**报出锚点日期**
    让人自己判断，而不断言"一定滞后一天"。
    """
    now = now or dt.datetime.now(CN)
    t = now.time()
    if t >= WINDOW_CLOSE:
        return False, ("当前北京 %s **已过 12:00 截止**，今天交不进去 → 本卡片仅供明日准备。%s"
                       % (now.strftime("%H:%M"), SCHEDULE_HINT))
    if t < ANCHOR_SETTLED_AFTER:
        return False, ("当前北京 %s 在窗口内**太早**：新结算要到 %s 才被取数逻辑认作定稿，"
                       "此刻锚点 = %s。若它不是上一交易日的结算，就是自愿吃 lag≥1"
                       "（MAE 改进率 −32%%/档，docs/03 §15.2）。%s"
                       % (now.strftime("%H:%M"), ANCHOR_SETTLED_AFTER.strftime("%H:%M"),
                          anchor_date or "未知", SCHEDULE_HINT))
    return True, None


def load_profile(profile):
    import re
    top = json.load(open(MEASURED))["scorer"]["top"][profile][0]
    sig = top["A"]["signal"]
    # 'w0.0/g0.0 m0.5 d0/WTT' → a_w, gate, a_m, a_d, series
    m = re.match(r"w([\d.]+)/g([\d.]+)\s+m([\d.]+)\s+d(\d+)/(\w+)", sig)
    if not m:
        raise ValueError("无法解析 signal：%r" % sig)
    a_w, gate, a_m, a_d, series = m.groups()
    vp = {"a_w": float(a_w), "gate": float(gate), "a_m": float(a_m),
          "a_d": float(a_d), "series": SERIES_PREFIX.get(series, series)}
    out = {"profile": profile, "vp": vp, "k": top["A"]["k"], "eps": top["A"]["eps"],
           "lag": top["A"]["lag"], "lm": top["A"]["lm"],
           "cap": top["B"]["cap"], "hyst": top["B"]["hyst"], "minpos": top["B"]["minpos"],
           "voltgt": top["B"]["voltgt"], "cost": top["B"]["cost"],
           "indicators": top.get("indicators", {})}
    # 档位可以带自己的电子盘层参数（aggr 档需要按 cap 重新定标跳变档，10/15 拍板）。
    # 老条目没有这个键 ⇒ 四档行为不变。
    out.update(top.get("extra", {}))
    return out


def prev_position(before_date=None):
    """台账里**上一个交易日**的模型链仓位（供迟滞用）；没有则 0。

    只认 `model_position`（电子盘层 / w_fix / cap_mult **之前**的模型链输出），
    旧行没有这列时回退到 `position`。绝不拿最终提交值当迟滞输入——那会把跳变日的
    ±20/35% 漏给次日（§24）。
    `before_date` = 本次卡的锚点日：同一天重跑 13 次（08:00/11:40/人工重试）时，
    迟滞输入必须仍是**上一个交易日**，否则模型链被压缩一天、与回测不同构。
    取法 = 候选行里 **anchor_date 最大**的那一日（该日内取最后写的一行），**不是文件里最后出现的一行**：
    台账确实出现过"晚跑的一天写了更早的锚点日"（10-08 那行排在 10-05 之后、10-10 那行排在 10-09 之后），
    按文件顺序取就会拿"好几天前"的仓位当迟滞输入 ⇒ 迟滞基准被悄悄换掉。当前全库 mp 恒为 0.02 所以
    没暴露（"没炸"≠"没这个洞"，§27 那条教训的第三次）。
    """
    if not os.path.exists(SUB_LOG):
        return 0.0
    last = 0.0
    last_ad = None
    with open(SUB_LOG) as f:
        for r in json_csv_rows(f):
            ad = r.get("anchor_date") or ""
            if before_date and ad >= before_date:
                continue
            for key in ("model_position", "position"):
                v = r.get(key)
                try:
                    if v not in (None, ""):
                        if before_date is None or last_ad is None or ad >= last_ad:
                            last = float(v)
                            last_ad = ad
                        break
                except ValueError:
                    continue
    return last


def json_csv_rows(f):
    import csv
    for row in csv.DictReader(f):
        yield row


def beijing_day_of(run_at=None, now=None):
    """一张卡归属的**北京提交日**（`run_at` 记的是 UTC）。唯一实现在 `anchor.beijing_day`。

    10/17 完成整体改造（审计 P2-6）：三处日键（registered_today / record_submission /
    shadow_track.sub_date）全都改成按北京日判定，不再用 `run_at[:10]`（UTC 日）。
    北京 00:00–08:00 ≡ UTC 前一日 16:00–24:00，那两个小时（而 `submit_window_status`
    从北京 06:00 起就判 OK）原本一定会被记到前一天。
    """
    return anchor.beijing_day(run_at, now)


def expected_anchor(D, beijing_day):
    """该北京提交日**本应**取的锚点日 = 序列里最后一个 < 提交日 的交易日；没有则 None。"""
    import bisect
    days = D.fut.dates
    if not days or not beijing_day:
        return None
    i = bisect.bisect_left(days, beijing_day) - 1
    return days[i] if i >= 0 else None


def anchor_lag_td(D, anchor_date, beijing_day):
    """锚点滞后几个**交易日**（0 = 正常，≥1 = 过期）。

    `anchor.decide` 的 STALE 判据用的是**日历天**（STALE_MAX_DAYS=4）：跨周末时滞后 1 个
    交易日只等于 3 个日历天 ⇒ 判 OK 放行。而 docs/03 §15.2 实测滞后一档 = MAE 改进率 −32%，
    本函数按交易日算，只写台账 + 打告警，**不改任何数值**（是否真降级需要用户拍板）。
    返回 (滞后天数或 None, 应有锚点日或 None)。
    """
    want = expected_anchor(D, beijing_day)
    if not want or not anchor_date or anchor_date not in D.fut.idx_of:
        return None, want
    return D.fut.idx_of[want] - D.fut.idx_of[anchor_date], want


def anchor_index(fut, anchor_date):
    """锚点日在期货轴上的位置；**不许**用"序列最后一根"兜底（前瞻）。

    旧写法 `fut.idx_of.get(anchor_date, fut.n - 1)`：锚点日只要不在序列里（已知的
    2009-04-14→2009-05-01 数据洞、或人工/CNBC 补了一个 Yahoo 没有的日子），j 就落到最后一根
    ⇒ 拿最后一天的信号与 σ̂ 去算一个更早的锚点日。正确兜底 = 取 ≤ 锚点日的最后一根；再没有
    就返回 None，由调用方降级。
    """
    if anchor_date in fut.idx_of:
        return fut.idx_of[anchor_date]
    import bisect
    i = bisect.bisect_right(fut.dates, anchor_date) - 1
    return i if i >= 0 else None


def make_position(s, cap, hyst, minpos, voltgt, sigma, prev_pos):
    """单日版 positions_path（backtest_sweep.positions_path 的末端一步），保持同一套公式。

    σ 缩放是**只减不增**的：`min(1.0, max(SIGMA_FLOOR, SIGMA_TARGET/σ))`，低波动时恒等于 1.0，
    高波动时才往下压（10/16 审计：全样本 4742 天里因子 >1 的天数 = 0，最小值 0.25）。
    旧注释写的"低波动放大 4 倍"是错的，已更正——那句话让人以为 voltgt 会在平静市里加仓。
    """
    raw = cap * math.tanh(bs.POS_SLOPE * s)
    if voltgt and sigma:
        raw *= min(1.0, max(bs.SIGMA_FLOOR, bs.SIGMA_TARGET / sigma))
    if hyst > 0 and prev_pos != 0.0 and raw * prev_pos < 0 and abs(raw) < hyst * abs(prev_pos):
        raw = prev_pos
    if minpos > 0 and abs(raw) < minpos:
        ref = prev_pos if prev_pos != 0.0 else 1.0
        raw = minpos * (1.0 if ref > 0 else -1.0)
    return raw


def floor_conflict(s, cap, minpos, model_pos):
    """地板日告警（**只报警、不改任何数值**）：|cap·tanh(0.5s)| < minpos 时，输出的符号不是
    当日信号给的，而是从上一日继承来的（`make_position` 的 minpos 分支）。此时仓位字段
    只是"保 W=1 的手续费"、不含方向信息；历史 63% 的日子落在地板上、其中 31% 与当日信号反号。
    """
    if s is None or not model_pos:
        return False
    return abs(cap * math.tanh(bs.POS_SLOPE * s)) < minpos and \
        cap * math.tanh(bs.POS_SLOPE * s) * model_pos < 0


def predict(D, cfg, anchor_val, anchor_date, prev_pos=None):
    """核心：给定锚点，产出 (pred_price, chg, label, position, s, sigma, note)。

    `prev_pos`：迟滞/地板取符号用的"上一交易日仓位"。**线上不传** ⇒ 读生产台账
    （上一日**真的**交出去的仓位才是真实迟滞基准）；**离线回放必须传**（见 `_offline_prev`），
    否则同一条 --replay 命令的读数会随台账增长而变，"回放 md5 相同"那条证据不成立（审计 P2-3）。
    """
    fut = D.fut
    # 决策索引：锚点日在期货轴上的位置；不在序列里 ⇒ 取 <= 锚点日的最后一根（绝不落到末根）
    j = anchor_index(fut, anchor_date)
    prim = bs.build_primitives(D, [cfg["vp"]["series"]])
    s, cover = bs.make_signal(prim, cfg["vp"], fut.n)
    s_eff = bs.shift(s, cfg["lag"])
    sigma = prim["sigma"][j] if j is not None else None
    sv = s_eff[j] if j is not None else None
    if sv is None or sigma is None:
        # 预热不足：无信号 → 守随机游走、报平、仓位取 minpos 保"主动交易天数"
        chg = 0.0
        label = 0
        pos = cfg["minpos"] if cfg["minpos"] > 0 else 0.0
        return anchor_val, chg, label, pos, sv, sigma, "信号预热不足（None）→ 中性兜底"
    chg = cfg["k"] * sv * sigma                 # k=0 → 随机游走（docs/03 F2）
    base = anchor_val if anchor_val is not None else fut.close[j]
    pred = base * (1.0 + chg)
    # 类别分布校准（lm=rank）需要历史切点；pred 模式直接用预测收益符号过 ε
    if cfg["lm"] == "rank":
        cls = [None] * fut.n
        for i in range(bs.J0, fut.n - 1):
            cls[i] = bs.true_class(fut.close[i + 1] / fut.close[i] - 1.0, cfg["eps"])
        cut_lo, cut_hi = fut.rolling_rank_cuts(s_eff, cls)
        lo, hi = cut_lo[j], cut_hi[j]
        if lo is None:
            label = 1 if chg > cfg["eps"] else (-1 if chg < -cfg["eps"] else 0)
        else:
            label = 1 if sv > hi else (-1 if sv < lo else 0)
    else:
        label = 1 if chg > cfg["eps"] else (-1 if chg < -cfg["eps"] else 0)
    prev = prev_pos if prev_pos is not None else prev_position(anchor_date)
    pos = make_position(sv, cfg["cap"], cfg["hyst"], cfg["minpos"],
                        cfg["voltgt"], sigma, prev)
    return pred, chg, label, pos, sv, sigma, ""


def offline_pos_path(D, cfg):
    """离线回放用的整条仓位链 → {日期: 仓位}（一次算完，供一段日期复用）。

    为什么不能沿用线上的 `prev_position()`（读 data/submissions_log.csv）：
    那意味着"离线回放"的读数依赖**生产台账**，台账每多一行，同一条 `--replay` 命令的结果就可能变
    ⇒ 10/16 清理轮那条"改前后 --replay 输出 md5 相同"的证据，其实只在"那两天之间台账没变"时成立。
    改成本地链后，`--replay D` 与 `backtest_sweep.positions_path` 在 D 这一天逐字同构、可复现。
    """
    fut = D.fut
    prim = bs.build_primitives(D, [cfg["vp"]["series"]])
    s, _ = bs.make_signal(prim, cfg["vp"], fut.n)
    pos, _ = bs.positions_path(bs.shift(s, cfg["lag"]), cfg["cap"], cfg["hyst"],
                               cfg["minpos"], cfg["voltgt"], cfg["cost"],
                               prim["sigma"], fut)
    return {d: pos[i] for i, d in enumerate(fut.dates)}


def _offline_prev(D, cfg, anchor_date, path=None):
    """锚点日前一天的仓位（迟滞/地板取符号用）。`path` 由 `offline_pos_path` 一次算好传入。"""
    fut = D.fut
    j = anchor_index(fut, anchor_date)
    if j is None or j <= bs.J0:
        return 0.0
    if path is None:
        path = offline_pos_path(D, cfg)
    return path.get(fut.dates[j - 1], 0.0)


def fallback(cfg, D, anchor_date, anchor_val=None):
    """STALE/BLOCK：标签报平(ε=1%)、价=上一收盘、仓位→报平所需的最小暴露。"""
    fut = D.fut
    j = anchor_index(fut, anchor_date)
    prev_close = fut.close[j] if j is not None else anchor_val
    pos = cfg["minpos"] if cfg["minpos"] > 0 else 0.0
    return prev_close, 0.0, 0, pos, "降级：报平 + 价=上一收盘 + cap×0.5"


def review_check(pred, anchor_val, label, pos, eps):
    """ReviewAgent 清单（docs/02 §5.6）：区间、方向↔价格一致、仓位范围、锚点有效。"""
    problems = []
    if anchor_val is None or anchor_val <= 0:
        problems.append("锚点缺失")
    else:
        dev = abs(pred / anchor_val - 1.0)
        if dev > 0.15:
            problems.append("预测价偏离锚点 %.1f%% >15%%" % (dev * 100))
        # 方向↔价格符号一致性（偏差越过 ε 才要求一致；报平不强求）
        if label != 0 and dev > eps:
            if (label > 0) != (pred > anchor_val):
                problems.append("标签与预测价方向不一致")
    if pos > 1.0 or pos < -1.0:
        problems.append("仓位越界 %.3f" % pos)
    return (len(problems) == 0), problems


def consistency_risk(pred, anchor_val, pos):
    """价仓一致性风险（docs/02 §4.3 C2 的保守处置：假设系统会校验）。

    答复"两个指标独立提交，并且校验一致性"自相矛盾，原话记不清 → **不改数值、只做显式告警**，
    由 10/7 的 M1 实测裁决（故意提交一次不自洽组看是否被拒）。误判代价不对称：被判无效提交丢的是
    纪律分和 80% 有效天数，放弃解耦只是少一个我们本来也没有的 alpha（docs/03 §15.3）。
    """
    if anchor_val is None or anchor_val <= 0 or pos == 0.0:
        return None
    drift = pred / anchor_val - 1.0
    if abs(drift) < 1e-9:
        return None                              # §4.8 官方定案：押平配非零仓 = 正常交易，不再告警
    if (pos > 0) != (drift > 0):
        return ("价仓反号：预测价 %+.2f%% 但仓位 %+.4f —— 违反 §4.8 正常交易口径，"
                "该日 W 记 0，请人工复核后再交" % (drift * 100, pos))
    return None


def shadow_block(anchor_date):
    """两条**只读**行：独立源核对（docs/03 §18）+ 事件卡片（§19）。

    纪律（用户 10/05 决定 + docs/03 §14.1 口径冻结）：这里出现的任何数字都**不进入**
    预测价、方向标签与仓位；`review_check` 也不看它。初赛 20 天只攒对照证据。
    """
    lines = []
    try:
        w_date, w_val, w_src = anchor.witness_last()
        if w_val is None:
            lines.append("  独立源: ⚠ 无本地数据 → 先跑 `python3 scripts/fetch_cnbc.py`（§18）")
        elif w_date == anchor_date:
            lines.append("  独立源: %s 同日 %.2f → 与 Yahoo **一致**"
                         "（仅传输路径冗余，非独立结算价，§18）" % (w_src, w_val))
        else:
            lines.append("  独立源: %s 最新 %s，与本锚点日 %s **不齐**"
                         "（未参与同日核对，§18.2）" % (w_src, w_date, anchor_date))
    except Exception as e:                       # 第二路径挂了不能影响出卡
        lines.append("  独立源: ⚠ 读取失败（%s）" % str(e)[:40])
    p = os.path.join(ROOT, "data", "events", dt.date.today().isoformat(), "events.json")
    try:
        with open(p) as f:
            ev = json.load(f)
        evs = ev.get("events") or []
        top = ("｜最要紧：" + max(evs, key=lambda e: abs(float(e.get("strength", 0) or 0)
                                                         * float(e.get("confidence", 0) or 0))
                                 ).get("event", "")[:46]) if evs else "｜无事件"
        lines.append("  事件卡: %d 个（影子分 %+.3f，**不改数值**）%s"
                     % (ev.get("n_events", 0), ev.get("event_score", 0.0), top))
    except FileNotFoundError:
        lines.append("  事件卡: ⚠ 今日未跑（`fetch_news.py` → `event_agent.py`）；缺失不影响提交")
    except Exception as e:
        lines.append("  事件卡: ⚠ 读取失败（%s）" % str(e)[:40])
    try:
        sh = json.load(open(os.path.join(ROOT, "data", "asian_shadow.json")))
        if sh.get("utc_day") == dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d"):
            lines.append("  电子盘: a=%+.2f%%（%s）→ 影子建议价 %.2f | 仓位 %s（§20，不改数值；"
                         "跑 `python3 scripts/asian_check.py` 刷新）"
                         % (sh["a"] * 100, sh["verdict"], sh["sug_pred"],
                            "维持卡上" if sh["sug_pos"] is None else "%+.0f%%" % (sh["sug_pos"] * 100)))
        else:
            lines.append("  电子盘: ⚠ 建议过期（%s），11:40 前应重跑 `asian_check.py`（§20）" % sh.get("utc_day"))
    except FileNotFoundError:
        lines.append("  电子盘: 今日未跑 `asian_check.py`（§20 影子建议，缺失不影响提交）")
    except Exception as e:
        lines.append("  电子盘: ⚠ 读取失败（%s）" % str(e)[:40])
    return lines


def render_card(row, cfg):
    label_txt = {1: "涨", 0: "平", -1: "跌"}[row["label"]]
    ind = cfg.get("indicators", {})
    lines = [
        "─── 提交卡 · 锚点日 %s ───" % row["anchor_date"],
        "  锚点  : %.2f  (源 %s / 旗标 %s)" % (row["anchor"] or 0.0, row["anchor_src"], row["flag"]),
        "  预测价: %.2f  (%+.2f%%)" % (row["pred_price"], row["chg_pct"] * 100),
        "  方向  : %s   (profile=%s, ε=%.2f%%)" % (label_txt, cfg["profile"], cfg["eps"] * 100),
        "  仓位  : %+.4f  (cap=%s×cap_mult=%s, 迟滞=%s, minpos=%s, σ目标=%s)" % (
            row["position"], cfg["cap"], row["cap_mult"], cfg["hyst"],
            cfg["minpos"], cfg["voltgt"]),
        "  信号  : s=%s  σ̂=%s" % (
            "%.3f" % row["signal"] if row["signal"] is not None else "None",
            "%.4f" % row["sigma"] if row["sigma"] is not None else "None"),
        "  自检  : %s" % ("PASS" if row["review_pass"] else "FAIL"),
        "  窗口  : 北京 %s（提交窗口 00:00–12:00）%s" % (
            row.get("beijing_at", "--:--"),
            "OK" if row.get("window_ok") else "!! 不在可提交/锚点已定稿的时段"),
    ]
    if row.get("consistency"):
        lines.append("  一致性: ⚠ %s" % row["consistency"])
    if row["note"]:
        lines.append("  备注  : %s" % row["note"])
    if ind:
        sc = json.load(open(MEASURED))["scorer"]["top"][cfg["profile"]][0].get("score")
        lines.append("  (该配置历史窗表现：MAE改进 %.3f%% / 命中率 %.3f / 综合分 %s — 见 docs/03 §15)" % (
            ind.get("mae_improve", 0) * 100, ind.get("accuracy", 0),
            "未重算" if sc is None else "%.3f" % sc))
    pct = int(round(row["position"] * 100))
    pos_txt = "0%" if pct == 0 else "%+d%%" % pct
    lines.append("  >>> 照抄：T+1 收盘价 %.2f | 方向 %s | 目标仓位 %s（卡内值 %+.4f）" % (
        row["pred_price"], label_txt, pos_txt, row["position"]))
    for s in row.get("shadow") or []:
        if s == row["shadow"][0]:
            lines.append("  ── 影子层（只登记、不改任何数值，§18/§19）──")
        lines.append(s)
    return "\n".join(lines)


def daily_eps_of(profile=None):
    """该档的 ε（三分类平类阈值），供"人工改口"提示那句用；读不到就 0.01。

    旧代码在 `record_submission` 里把 ε 写死成 0.01（审计 P2-12）。五档 ε 恰好都是 0.01
    所以一直等价，但换档就会漂 ⇒ 改成读档位参数。
    """
    try:
        return load_profile(profile or DEFAULT_PROFILE)["eps"]
    except Exception:
        return 0.01


def registered_today(day, anchor_date=None):
    """今天已经登记过的实交值 (sub_price, sub_pos, sub_src)；没有则 None。

    `day` 是**北京提交日**（10/17 起；旧参数是 UTC 日，见 `anchor.beijing_day` 的说明）。

    `record_submission()` 只写它运行时**已存在**的那几行 ⇒ 登记之后再手跑一次（下午诊断、
    重试）就会追加一条 sub_* 全空的行。次日的"模型 vs 人工"A/B 取的是**当日末行**，
    读到空值就等于今天的样本丢了（10/13 实测：03:36 登记完，04:20/04:36 两条重跑行是空的）。

    `anchor_date`（10/16 审计补）：同一天里可能混着**锚点滞后的补写行**（北京 10-15 08:46
    那次跑出来的 anchor_date=10-13）。实交值只能贴到**同一张卡**上——贴到滞后行，等于把
    明天的实交值记成昨天的（`parse_settlement` 因此会把 10-13 读成"交了 105.37"，P0-1b）。

    返回四元组 `(sub_price, sub_pos, sub_src, changed)`（10/23 加最后一项）：登记过的那个
    "是否逐位等于卡面"的判定也是**那一次登记的事实**，重跑行只许照搬、不许拿可能已经移动的
    卡面重算——否则当日末行的 `changed` 留空，日口径会凭空少一天（10/23 端到端重跑实测：
    13:39 那条重跑行 sub_price 搬到了、`changed` 没搬 ⇒ "照抄 8 天"变成"照抄 7 天"）。
    """
    if not os.path.exists(SUB_LOG):
        return None
    got = None
    with open(SUB_LOG) as f:
        for r in json_csv_rows(f):
            if beijing_day_of(r.get("run_at")) != day or not r.get("sub_price"):
                continue
            if anchor_date is not None and r.get("anchor_date") != anchor_date:
                continue
            got = (r["sub_price"], r.get("sub_pos", ""), r.get("sub_src", ""),
                   r.get("changed", ""))
    return got


def write_ledger(row):
    import csv
    ensure = not os.path.exists(SUB_LOG)
    os.makedirs(os.path.dirname(SUB_LOG), exist_ok=True)
    carried = registered_today(beijing_day_of(row.get("run_at")), row.get("anchor_date"))
    if carried:
        row = dict(row)
        for k, v in zip(("sub_price", "sub_pos", "sub_src", "changed"), carried):
            if not (row.get(k) or "").strip():
                row[k] = v
    with open(SUB_LOG, "a", newline="") as f:
        w = csv.writer(f)
        if ensure:
            w.writerow(SUB_HEADER)
        w.writerow([row.get(k, "") for k in SUB_HEADER])


def write_run(row, cfg, raw):
    """写 `runs/<anchor_date>/`：submission.json = **最后一次**运行的卡片（保持原行为），
    history.jsonl = 当天每一次运行的追加留痕。

    为什么要多一份：10/16 同一天刷了 19 次卡（105.67→105.72→…→105.70），而 submission.json
    被后一次覆盖 ⇒ 中间那几版只在台账里有、runs/ 里查不到。审计要能回答"11:36 那次到底给了什么"
    （P2-10）。只追加、不删除、不改动 submission.json 的语义。
    """
    d = os.path.join(RUNS, row["anchor_date"])
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "submission.json"), "w") as f:
        json.dump({"row": row, "cfg": {k: v for k, v in cfg.items() if k != "indicators"},
                   "primitives": raw}, f, ensure_ascii=False, indent=1, default=str)
    try:
        with open(os.path.join(d, "history.jsonl"), "a") as f:
            f.write(json.dumps({"run_at": row.get("run_at"),
                                "beijing_day": row.get("beijing_day"),
                                "anchor_lag_td": row.get("anchor_lag_td"),
                                "pred_price": row.get("pred_price"),
                                "label": row.get("label"),
                                "position": row.get("position"),
                                "model_position": row.get("model_position"),
                                "profile": row.get("profile"),
                                "flag": row.get("flag")},
                               ensure_ascii=False, default=str) + "\n")
    except Exception as e:                     # 留痕失败不影响提交
        sys.stderr.write("runs/history 写入失败（不影响提交）：%s\n" % e)


def apply_asian_rule(cfg, anchor_val, pred, pos, anchor_date):
    """电子盘非对称规则（docs/03 §20/§26，--asian-live 开关才生效）。

    a>+2% ⇒ 价=电子盘价、仓=**满档 `jp`**（默认 0.35，10/12 拍板由 20% 升档、依据 §26 的 482 天跨体制复检；
    **10/15 起 `aggr` 档在 measured.json 的 extra 里把它抬到 0.40 = 该档 cap**，§45。跳跌 `dp` 仍 −0.10 不放大）；
    a<-2% ⇒ 价=锚×(1+0.4a)、仓=-10%；常规日 ⇒ 价=锚×(1+(1.0|0.4)·a)、仓不变。
    建议不新鲜/缺失 ⇒ 原样保留模型值。一次只动一个自由度：kd 0.4→0.5 与阈值 2%→1.5% **仍在影子队列**（#22）。
    `--asian-anchor`（cfg["asian_anchor"]）把常规日改成**贴锚 ±0.01**＝10/13 曾拍板的 B 方案，
    当日 483 天配对复检把它推翻（数字见 docs/03 §35），故退回影子 S4、默认关。
    a=0（电子盘与锚逐分相同）⇒ 折价后仍等于锚，±0.01 的微移交给 w_fix 按仓位符号给。
    """
    try:
        sh = json.load(open(ASIAN_SHADOW))
    except Exception:
        return pred, pos, "电子盘: 今日无建议文件 → 保留模型值（先跑 asian_check.py）"
    today_utc = dt.datetime.now(dt.UTC).strftime("%Y-%m-%d")
    if sh.get("utc_day") != today_utc or sh.get("anchor_date") != anchor_date:
        return pred, pos, "电子盘: 建议不新鲜(utc_day=%s/锚=%s) → 保留模型值" % (
            sh.get("utc_day"), sh.get("anchor_date"))
    a = sh["a"]
    ku, kd = cfg.get("asian_ku", 1.0), cfg.get("asian_kd", 0.4)
    jp, dp = cfg.get("asian_jump_pos", 0.35), cfg.get("asian_dn_pos", -0.10)
    if a > 0.02:
        return sh["asian"], jp, ("电子盘跳涨 a=%+.2f%% ⇒ 采用价=%.2f(电子盘) 仓=%+.0f%%"
                                 "（满档，§26 拍板；影子对照=半档 20%%）" % (
                                     a * 100, sh["asian"], jp * 100))
    if a < -0.02:
        newp = anchor_val * (1 + kd * a)
        return newp, dp, "电子盘跳跌 a=%+.2f%% ⇒ 采用价=%.2f 仓=%+.0f%%（弱信号小仓）" % (
            a * 100, newp, dp * 100)
    if cfg.get("asian_anchor"):
        sgn = 0 if a == 0 else (1 if a > 0 else -1)
        newp = anchor_val + 0.01 * sgn
        return newp, pos, "电子盘常规 a=%+.2f%% ⇒ 采用价=%.2f（贴锚%+.2f，影子档 B；默认折价 ku=%.1f/kd=%.1f）" % (
            a * 100, newp, 0.01 * sgn, ku, kd)
    newp = anchor_val * (1 + (ku if a > 0 else kd) * a)
    return newp, pos, "电子盘常规 a=%+.2f%% ⇒ 采用价=%.2f（偏移 ku=%.1f/kd=%.1f）" % (
        a * 100, newp, ku, kd)


def w_fix(pred, pos, anchor_val, cap=0.10, minpos=0.02):
    """10.9 表 H4 实证（377/380）：W=1 ⇒ 必须 主动仓位≠0 且 (采用价−锚) 与仓位**严格同号**；
    押平配仓、零仓躺平都记 0（官方文字答复"押平随意"与实现不符，以实现为准）。
    平手 ⇒ 价挪 ±0.01 分（MAE 代价≈0、ε 分类仍是平）换 W=1；反号 ⇒ 仓位翻到与价同侧。
    翻向后的幅度区间**跟着档位走**（`minpos`…`cap`）：10/15 起 aggr 档 cap=0.40、minpos 随拍板走
    （0.08 → 10/16 起 0.10），原先写死的 2%…10% 会把 30% 的反号仓整裁到 10%，与拍板的规模自相矛盾。
    默认参数仍是旧的字面值 ⇒ price/strategy/stability/flat 四档数值逐字节不变。

    ⚠ 顺带一条 10/16 审计更正：下面 `make_position` 注释里曾写"σ 目标在低波动时最多把仓位放大
    1/0.25 = 4 倍"——**不成立**。缩放因子是 `min(1.0, max(SIGMA_FLOOR, SIGMA_TARGET/σ))`，
    外面的 `min(1.0, …)` 把任何放大都挡掉了：全样本 4742 天里因子 >1 的天数 = 0。
    SIGMA_FLOOR 实际只在 σ>8% 时给"缩小"兜底。要不要真的做双向 voltgt 属于改数值，待拍板。"""
    if pos == 0.0 or anchor_val is None or anchor_val <= 0:
        return pred, pos, None
    d = pred - anchor_val
    if abs(d) < 1e-9:
        return (anchor_val + 0.01 * (1 if pos > 0 else -1), pos,
                "W 微移正：押平+仓 %+.4f ⇒ 价=锚%s0.01（同号，§4.8.1）" % (pos, "+" if pos > 0 else "-"))
    if (d > 0) != (pos > 0):
        newpos = (1 if d > 0 else -1) * min(cap, max(minpos, abs(pos)))
        return pred, newpos, "W 翻向：价%s锚但仓反号 ⇒ 仓位 %+0.4f→%+0.4f（同号，§4.8.1）" % (
            "高" if d > 0 else "低", pos, newpos)
    return pred, pos, None


def run_day(cfg, anchor_val, anchor_src, flag, cap_mult, note, D, anchor_date, write=True,
            prev_pos=None):
    if flag in ("STALE", "BLOCK") or anchor_val is None:
        pred, chg, label, pos, extra = fallback(cfg, D, anchor_date, anchor_val)
        model_pos = pos
        pos = pos * cap_mult
        sv = sigma = None
        row = {"anchor": anchor_val, "pred_price": pred, "chg_pct": chg, "label": label,
               "position": pos, "model_position": model_pos, "flag": flag, "signal": sv,
               "sigma": sigma, "note": "%s | %s" % (note, extra)}
    else:
        pred, chg, label, pos, sv, sigma, note2 = predict(D, cfg, anchor_val, anchor_date,
                                                          prev_pos=prev_pos)
        model_pos = pos
        pos = pos * cap_mult
        row = {"anchor": anchor_val, "pred_price": pred, "chg_pct": chg, "label": label,
               "position": pos, "model_position": model_pos, "flag": flag, "signal": sv,
               "sigma": sigma, "note": ("%s | %s" % (note, note2)).strip(" |")}
    if write and cfg.get("asian_live") and flag not in ("STALE", "BLOCK") and anchor_val is not None:
        pred, pos, amsg = apply_asian_rule(cfg, anchor_val, pred, pos, anchor_date)
        chg = pred / anchor_val - 1
        label = 1 if chg > cfg["eps"] else (-1 if chg < -cfg["eps"] else 0)
        row.update({"pred_price": pred, "chg_pct": chg, "label": label, "position": pos,
                    "note": (row["note"] + " | " + amsg).strip(" |")})
    pred, pos, wmsg = w_fix(pred, pos, anchor_val, cfg["cap"], cfg["minpos"])
    # 天天成立：押平+minpos 的 W=0 由这里修掉
    if wmsg:
        chg = pred / anchor_val - 1
        label = 1 if chg > cfg["eps"] else (-1 if chg < -cfg["eps"] else 0)
        row.update({"pred_price": pred, "chg_pct": chg, "label": label, "position": pos,
                    "note": (row["note"] + " | " + wmsg).strip(" |")})
    if write and cfg.get("asian_live") and flag not in ("STALE", "BLOCK") and anchor_val is not None:
        try:                               # 影子队列只留痕，任何失败都不碰提交数值（#22）
            import shadow_track
            sd, sm = shadow_track.record(anchor_val, anchor_date, card=(pred, pos),
                                         shadow_path=ASIAN_SHADOW, cfg=cfg)
            if sd:
                row["note"] = (row["note"] + " | 影子台账已记 " + sm).strip(" |")
        except Exception as e:
            sys.stderr.write("影子记录失败（不影响提交）：%s\n" % e)
    ok, problems = review_check(pred, anchor_val, label, pos, cfg["eps"])
    if write:                                  # 线上才有时钟意义；离线回放不拿今天的时刻吓自己
        now_cn = dt.datetime.now(CN)
        window_ok, window_warn = submit_window_status(now_cn, anchor_date)
        beijing_at, cons = now_cn.strftime("%Y-%m-%d %H:%M"), consistency_risk(pred, anchor_val, pos)
    else:
        window_ok, window_warn, beijing_at, cons = True, None, "离线回放", None
    row.update({"review_pass": ok, "anchor_date": anchor_date,
                "anchor_src": anchor_src, "cap_mult": cap_mult, "profile": cfg["profile"],
                "beijing_at": beijing_at,
                "window_ok": window_ok, "consistency": cons or "",
                "shadow": shadow_block(anchor_date) if write else [],
                "run_at": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")})
    # 10/16 审计补的两条留痕（都不改数值）：北京提交日、锚点滞后几个交易日
    bj_day = beijing_day_of(row["run_at"]) if write else ""
    lag, want = anchor_lag_td(D, anchor_date, bj_day) if (write and bj_day) else (None, None)
    row.update({"beijing_day": bj_day,
                "anchor_lag_td": "" if lag is None else str(lag)})
    if write and lag:
        row["note"] = (row["note"] + " | ⚠ 锚点滞后 %d 个交易日（本提交日应取 %s，实际 %s）"
                       "⇒ 价格链等价 lag>0，MAE 改进率 −32%%/档（docs/03 §15.2）；"
                       "anchor.decide 按**日历天**判 STALE（>4 天）不会拦这一档 ⇒ "
                       "提交前人工确认锚点是否已更新" % (lag, want, anchor_date)).strip(" |")
    if write and bj_day and bj_day != row["run_at"][:10]:
        row["note"] = (row["note"] + " | ⚠ 日键提示：本卡的北京提交日 %s ≠ run_at 的 UTC 日 %s"
                       "（北京 00:00–08:00 会落在前一个 UTC 日）⇒ 实交登记/影子台账的日键按 UTC 日走，"
                       "这段时间登记的值可能挂到前一天" % (bj_day, row["run_at"][:10])).strip(" |")
    if problems:
        row["review_pass"] = False
        row["note"] = (row["note"] + " | 自检告警: " + ",".join(problems)).strip(" |")
    if floor_conflict(sv, cfg["cap"], cfg["minpos"], row.get("model_position", 0.0)):
        row["note"] = (row["note"] + " | 地板告警：|cap·tanh| < minpos ⇒ 仓位符号继承自上一日、"
                       "与当日信号反号（该仓位只保 W=1、无方向信息，docs/03 §24）").strip(" |")
    for extra_warn in (window_warn, cons):
        if extra_warn:
            row["note"] = (row["note"] + " | " + extra_warn).strip(" |")
    print(render_card(row, cfg))
    if write:
        write_ledger(row)
        write_run(row, cfg, {"anchor": anchor_val, "flag": flag})
    return row


def _ice_fill():
    """跑官方补洞（幂等、离线读 `settle_long.csv`），返回要写进卡面 note 的行；没事可报 ⇒ 空表。

    为什么 `daily.py` 内部也要跑：`daily_run.sh` 的事前+事后核对只保护**流水线**，而手工直跑
    `daily.py --today` 一条保护都没有——偏偏这支脚本自己就会在下面**整文件重写**主序列
    （`refresh_local_series` → `fetch_yahoo --range=max` 是 `open(path,"w")`）。"重写之后、算信号
    之前"这个位置只有本函数够得着（11/05 队长"把站得住的修了"）。
    补洞脚本挂了不许阻塞出卡，但必须变成 note 里一句人话——静默失效比不补更坏。
    """
    import subprocess
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fill_series_from_ice.py")
    try:
        r = subprocess.run([sys.executable, script, "--machine"], capture_output=True,
                           text=True, timeout=120)
        kv = dict(p.split("=", 1) for p in (r.stdout or "").strip().split() if "=" in p)
        if r.returncode not in (0, 2) or "FILLED" not in kv:
            return ["!! 官方补洞没跑成（退出码 %s，%s）⇒ 主序列的缺 bar 这一轮没被核对"
                    % (r.returncode, (r.stderr or "").strip()[:70])]
        filled, susp, blind = int(kv["FILLED"]), int(kv["SUSPECTS"]), int(kv.get("BLIND", "1"))
        out = []
        if filled:
            out.append("官方补洞：主序列缺 %d 根已按 ICE 官方日报补上 ⇒ 本卡信号含该日" % filled)
        if susp:
            out.append("!! 疑似缺 bar %d 个补不了（日报没覆盖那一天）⇒ 信号窗可能缺 bar" % susp)
        if blind:
            out.append("!! 缺 bar 检测本轮是**瞎的**（证据源过期或写入失败）⇒ 不许把「0 个」读成干净")
        return out
    except Exception as e:
        return ["!! 官方补洞脚本异常（%s）⇒ 主序列的缺 bar 这一轮没被核对" % str(e)[:70]]


def refresh_local_series():
    """--today 的前置步骤：本地期货序列落后于今天时，礼貌地增量抓取一次。

    为什么必须：pitlib/backtest_sweep 的信号全部读本地 BZ_F_daily_max.csv；
    序列停在 D 日而今天是 T（跨周末/假日/漏跑），momentum 信号整体过期，
    等价于 docs/03 §15.2 里 lag>0 的情形（MAE 改进率 −28%~−32%），但表面看不出来。
    抓取失败不阻塞提交（锚点仍是新鲜的），返回告警由 live() 写进提交卡。

    返回值 11/05 起是**字符串列表**（原先是单个字符串或 None）：官方补洞与新鲜度告警是两件
    不同的事，拼成一句会让"补了根"看起来像告警。空列表 = 一切正常。
    """
    ice = _ice_fill()                         # 先补再读：顺序决定信号吃不吃得到那根 bar
    fut_local, _ = anchor.local_series()
    today = dt.date.today()
    if today.weekday() >= 5:
        return ice                            # 周末不抓（交易所闭市，抓了也没有新 bar）
    # 参照系是**最后一根已结算 bar**（`latest_settled_date`），不是"今天"：
    # 交易所本来就不会在凌晨给出当天的结算，把"没抓到今天的 bar"当成"信号过期"是假告警。
    # 10/14 台账实证：连着几天都在打印"本地序列仍止于 <锚点日> → 信号过期，等价 lag>0"，
    # 而那一天恰恰是 lag=0（末根 bar == 锚点日）⇒ 天天喊狼，真 lag>0 时没人信。
    lsd = anchor.latest_settled_date()
    last = max(fut_local) if fut_local else ""
    if last >= lsd:
        return ice
    import subprocess
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fetch_yahoo.py")
    fetched = True
    try:
        r = subprocess.run([sys.executable, script, "--range=max", "BZ=F"],
                           capture_output=True, text=True, timeout=120)
        if r.returncode != 0:
            fetched = False
            warn = "!! 信号新鲜度告警：本地序列止于 %s（最后一根已结算 bar 是 %s），增量抓取失败: %s" % (
                last, lsd, r.stderr.strip()[:80])
    except Exception as e:
        fetched = False
        warn = "!! 信号新鲜度告警：本地序列止于 %s（最后一根已结算 bar 是 %s），增量抓取异常: %s" % (
            last, lsd, str(e)[:80])
    # 抓取那一步是 `open(path,"w")` 整文件重写 ⇒ 刚补的洞可能正好被抹掉 ⇒ 重写后必须再补一次
    ice = _ice_fill()
    fut2, _ = anchor.local_series()
    last2 = max(fut2) if fut2 else ""
    if not fetched:
        return ice + [warn]
    if last2 == last and last < lsd:
        return ice + ["!! 信号新鲜度告警：本地序列仍止于 %s，落后于最后一根已结算 bar %s"
                      " ⇒ 信号过期，等价 lag>0" % (last or "（本地无日线文件）", lsd)]
    return ice


def merge_notes(note, refresh_notes):
    """把 refresh 带回来的补洞留痕/新鲜度告警并入卡面 note，并逐条打印。

    单独抽出来是因为这一段只在"序列有洞"那天才跑到——埋在网络路径里就等于**没人测过**，
    而它的失败模式是最坏的一种：补洞真的发生了、卡面却不留痕。空列表 ⇒ 原样返回。
    """
    for _n in refresh_notes or []:
        print(_n)                          # 每条自带级别（"!! " 是告警，无前缀是补洞留痕）
    if not refresh_notes:
        return note
    return ("%s | %s" % (note, " | ".join(refresh_notes))).strip(" |")


def live(D, cfg, refresh_notes=None):
    """线上取锚点（复用 anchor 的抓取与仲裁），返回仲裁结果并驱动 run_day。

    锚点只认**已落定结算**的那根 bar（`anchor.yahoo_settled`）。当日进行中的 provisional 价
    **只登记、不使用**：docs/03 §17 实测它预测当日结算比上一结算还差 +2.8%（§17.1 记的就是这条取数口径的来龙去脉），
    而 §15 的整套参数是在"上一结算 → 次日结算"口径上定标的，喂半天 bar 等于偷换决策时点。
    """
    p1, pv1, e1 = anchor.yahoo_settled("BZ=F", "query1")
    import time as _t
    _t.sleep(4)
    p2, pv2, e2 = anchor.yahoo_settled("BZ=F", "query2")
    fut_local, cash_local = anchor.local_series()
    manuals = anchor.load_manuals()
    w_date, w_val, w_src = anchor.witness_last()      # 备用传输路径（离线读，不联网）
    lsd = anchor.latest_settled_date()
    # 锚点日 = 所有**已落定**来源里最新的一天（live / 备用路径 / 本地日线≤lsd）；
    # 10/10 教训：live 挂掉时若不看了本地序列，旧 manual 会把正确锚点日顶掉
    dates = [d for d in [(p1 or p2 or (None, None))[0], w_date] +
             [d for d in fut_local if d <= lsd] if d]
    date = max(dates, default=None)
    m_date = max([d for d in manuals if d <= lsd], default=None)
    # 10/17 人工锚点**时效**（审计 P2-11）：人工抄价是"那一天"的官方结算，作为那一天的事实
    # 它不过期（所以 load_manuals 照旧全返回、--rebuild 回放历史照旧用它）。会过期的是另一件事：
    # 拿一条 N 天前的抄录去**接管当前锚点日**——那不是"更新的官方值"，只是一份旧抄件。
    # 超过 MANUAL_MAX_AGE_DAYS ⇒ 不接管，改由自动源定锚点日，并把这件事写进 note。
    if m_date and (date is None or m_date > date):
        age = (dt.date.fromisoformat(lsd) - dt.date.fromisoformat(m_date)).days
        if age > anchor.MANUAL_MAX_AGE_DAYS:
            print("⚠ 人工锚点 %s 已 %d 天（> MANUAL_MAX_AGE_DAYS=%d）⇒ **不接管锚点日**，"
                  "改由自动源决定（锚点日=%s）" % (m_date, age, anchor.MANUAL_MAX_AGE_DAYS, date))
        else:
            # 人工抄价比所有自动源更新（Yahoo 缺 bar/坏数）⇒ 阶梯顶部（manual）接管锚点日
            date = m_date
    used, src, flag, note = anchor.arbitrate(
        date, p1[1] if p1 and p1[0] == date else None,
        p2[1] if p2 and p2[0] == date else None,
        manuals.get(date), fut_local.get(date), witness=(w_date, w_val, w_src),
        local=fut_local.get(date), manual_max_age=anchor.MANUAL_MAX_AGE_DAYS)
    gap, _ = anchor.cash_gap_check(date, fut_local, cash_local)
    # 现货新鲜度守卫：EIA 官方现货比期货晚 1–3 天发布（实测此刻落后 11 个交易日），
    # 于是 cash_gap_check 比出来的"1 日收益差"常常是**两周前**那两天的差，却被当成今天的。
    # 拍板真降级（cap×0.5）之后这条尤其要紧：否则一个过期的差就能把今天的敞口砍半。
    # 守卫口径与 anchor.rebuild() 已有的那一段完全一致（ov[-1] != d ⇒ 判"现货未发布"）。
    ov = sorted(x for x in fut_local if x in cash_local and x <= date)
    if ov and ov[-1] != date:
        gap = None
        note = ("%s | 现货未发布(重叠末日 %s ≠ 锚点日 %s) ⇒ 收益差核对跳过"
                % (note, ov[-1], date)).strip(" |")
    # 顺序很关键（10/16 审计 P0-3 + 10/17 拍板）：必须**先**把 OK 降级成 CASH_GAP、**再**调 decide，
    # 否则 cap_mult 是按降级前的 flag 算出来的 1.0 ⇒ 旗标只在 note 里出现、敞口一点没减。
    if flag == "OK" and gap is not None and abs(gap) > anchor.CASH_GAP_TOL:
        flag, note = "CASH_GAP", "%s 现货收益差 %.3f 越红线" % (note, gap)
    # 锚点真的来自人工抄价时，把"这份抄件几天的"写进 note 并当面提醒——
    # 手工抄错一位是最常见的坏数，而它在 arbitrate 里优先级最高、旧实现没有任何提示。
    if src == "manual" and date:
        age = (dt.date.fromisoformat(lsd) - dt.date.fromisoformat(date)).days
        note = ("%s | 人工锚点（%d 天前抄录，MANUAL_MAX_AGE_DAYS=%d）"
                % (note, age, anchor.MANUAL_MAX_AGE_DAYS)).strip(" |")
        print("⚠ 本卡锚点来自人工抄价 %s（%d 天前）⇒ 提交前确认抄的是**上一个已结算交易日**的官方值"
              % (date, age))
    today_iso = dt.date.today().isoformat()
    act, cap_mult, state = anchor.decide(date, used, src, flag, note, today_iso)
    # 跨合约（换月）卡的锚点守卫：**只报警、不改数值、不拦提交**（拦住不交比多错 4 美元更贵）。
    # 11/1 模拟实测：Jan27 113.43 与 Dec26 117.64 两张卡的方向/仓位/自检逐位相同，只差 4.21 美元
    # ⇒ 卡面上没有机器可查的征兆，只能在喂进 run_day 之前把"这是哪个合约的结算"印出来。
    # 记分日按**北京日**给（提交窗口是北京 00:00–12:00）：UTC 日键在北京凌晨那 8 小时会早一天。
    _, roll_msg = ps.roll_guard(dt.datetime.now(CN).strftime("%Y-%m-%d"), date, used)
    if roll_msg:
        note = ("%s | %s" % (note, roll_msg)).strip(" |")
        print(roll_msg)
    if pv1:                       # §17 的每日双记：留证据，不改数值
        note = ("%s | 复检§17：provisional %s=%.2f 未使用" % (note, pv1[0], pv1[1])).strip(" |")
        print("  （已登记、不参与计算）当日 provisional %s = %.2f" % (pv1[0], pv1[1]))
    elif p1 is None and not used:
        note = ("%s | 无已结算 bar（结算截止 %s）" % (note, anchor.latest_settled_date())).strip(" |")
    if refresh_notes:
        note = merge_notes(note, refresh_notes)
    anchor.write_row([date, used, src, (p1 or (None, None))[1], (p2 or (None, None))[1],
                      None, flag, gap, cap_mult, note,
                      dt.datetime.now().strftime("%Y-%m-%d %H:%M")])
    print("锚点：%.2f (%s) 旗标=%s  cap_mult=%s  → %s" % (used or 0, src, flag, cap_mult, act))
    if flag == "BLOCK":
        print("!! 仲裁 BLOCK（无可用锚点）→ 不提交，人工介入")
        return
    run_day(cfg, used, src, flag, cap_mult, note, D, date)


def replay(D, cfg, day):
    """离线回放：用本地期货序列当锚点（不调网络），验证预测/仓位/降级整链路。

    10/16 审计（P2-3）：迟滞/地板的输入改成 `_offline_prev()`（本地仓位链），**不再读生产台账**
    ⇒ 同一条命令的输出与台账内容无关、可复现，且与 backtest_sweep.positions_path 同构。
    """
    fut, cash = anchor.local_series()
    if day not in fut:
        print("!! %s 不在本地期货序列里（BZ_F_daily_max.csv 覆盖 %s..%s）" % (
            day, min(fut), max(fut)))
        return
    print("  离线回放：迟滞/地板输入取自本地仓位链（不读生产台账）⇒ 可复现")
    used, src, flag, note = anchor.arbitrate(day, fut[day], None, None, None)
    run_day(cfg, used, src, flag, 1.0, note, D, day, write=False,
            prev_pos=_offline_prev(D, cfg, day, offline_pos_path(D, cfg)))


def replay_range(D, cfg, a, b):
    fut, _ = anchor.local_series()
    days = sorted(d for d in fut if a <= d <= b)
    print("  离线回放：迟滞/地板输入取自本地仓位链（不读生产台账）⇒ 可复现")
    path = offline_pos_path(D, cfg)          # 一次算完整条链，别在循环里重算（O(n²)）
    prev_rows = []
    for d in days:
        used, src, flag, note = anchor.arbitrate(d, fut[d], None, None, None)
        pred, chg, label, pos, sv, sigma, note2 = predict(D, cfg, used, d,
                                                          prev_pos=_offline_prev(D, cfg, d, path))
        prev_rows.append((d, pred, label, round(pos, 4)))
    print("回放 %s..%s：%d 个交易日，样本外只看方向分布与仓位跳变" % (a, b, len(days)))
    ups = sum(1 for _, _, l, _ in prev_rows if l > 0)
    dns = sum(1 for _, _, l, _ in prev_rows if l < 0)
    fls = sum(1 for _, _, l, _ in prev_rows if l == 0)
    print("  标签分布：涨 %d / 平 %d / 跌 %d   (profile=%s k=%s ε=%.2f%%)" % (
        ups, fls, dns, cfg["profile"], cfg["k"], cfg["eps"] * 100))
    for d, pred, l, pos in prev_rows[-6:]:
        print("   %s  pred=%.2f  label=%+d  pos=%+.4f" % (d, pred, l, pos))


def parse_submitted(price, pos):
    """把命令行给的 (价, 仓) 解析成 (float, float)。解析失败抛 ValueError（调用方据此拒绝落盘）。

    POS 接受 `0.1` / `-0.02` / `+10%` / `-2` 四种写法：仓位在台账里是 [-1,1] 的小数，
    有人写 "-2" 想表达 −2% ⇒ 归一化。价必须是有限正数（交割价可以是 0 的情况不存在）。
    """
    try:
        price_v = float(str(price).strip())
    except (TypeError, ValueError):
        raise ValueError("价格 %r 不是数字" % (price,))
    if not math.isfinite(price_v) or price_v <= 0:
        raise ValueError("价格 %r 不是有限正数" % (price,))
    s = str(pos).strip()
    try:
        p = float(s.rstrip("%")) if s.endswith("%") else float(s)
    except ValueError:
        raise ValueError("仓位 %r 不是数字（接受 0.1 / -0.02 / +10%% / -2）" % (pos,))
    if not math.isfinite(p):
        raise ValueError("仓位 %r 不是有限数" % (pos,))
    if abs(p) > 1:
        p = p / 100.0
    if abs(p) > 1:
        raise ValueError("仓位 %r 超出 [-1,1]（-100%%~+100%%）" % (pos,))
    return price_v, p


def sub_matches_card(price, pos, row):
    """实交值是否**逐位等于卡面**。

    卡面按 %.2f 展示（内部值 106.1540 → 印 106.15）⇒ 拿全精度比会把"照抄"判成人工改口，
    这条审计线就会天天多一条假样本。判"一致"的正确口径 = 人在卡面打得出的那个数。
    """
    try:
        return (abs(float(price) - float(row["pred_price"])) < 0.005
                and abs(float(pos) - float(row["position"])) < 1e-6)
    except (KeyError, TypeError, ValueError):
        return False


def resolve_sub_src(src, price, pos, row):
    """落盘的 sub_src 值（P1-2）。

    `src` 仍然回答"谁按的键"，`changed` 列回答"有没有偏离卡面"。这里**不改写历史语义**，
    只把 case 2/3 的旧组合消掉：
      ① src=model / shadow ⇒ 原样（这两档本身就是程序提交，changed 另列）
      ② src=manual 且逐位等于卡面 ⇒ `manual_same`（= 带人工确认的照抄）
      ③ src=manual 且偏离卡面   ⇒ `manual_changed`（= 真正的改口，A/B 只应看这一档）
    同时保留旧值到 `sub_src_legacy`，方便与 10/22 之前的行对照。
    """
    s = (src or "").strip().lower()
    if s == "manual":
        return "manual_same" if sub_matches_card(price, pos, row) else "manual_changed"
    return s


def record_submission(price, pos, src):
    """把**真正提交**的两个数写回台账最后一行（模型卡与实交可以不同，必须分列留下）。

    正赛纪律（§4.10）：每次提交都以卡为准；一旦人工改口，这里就是唯一的审计入口——
    次日结算表回来后 `parse_settlement.py` 才做得成"模型 vs 人工"的 A/B。
    """
    if not os.path.exists(SUB_LOG):
        print("台账不存在，无法登记实交值（先跑 daily.py --today）")
        return 1
    import csv
    with open(SUB_LOG) as f:
        rows = list(json_csv_rows(f))
    if not rows:
        return 1
    today = beijing_day_of()                 # 北京提交日（10/17 起，不再是 UTC 日）
    cand = [i for i, r in enumerate(rows) if beijing_day_of(r.get("run_at")) == today]
    if not cand:
        print("‼ 拒绝登记：台账里没有**今天（北京 %s）**的卡片行 ⇒ 不知这两个数属于哪天，"
              "先跑 daily.py --today" % today)
        return 1
    i = cand[-1]
    if i != len(rows) - 1:
        print("⚠ 今天最后一行不是台账末行（其后还有 %d 行）⇒ 写进 %s 那行"
              % (len(rows) - 1 - i, rows[i]["run_at"]))
    # 10/16 审计（P0-1b）：一天里可能混着**锚点滞后的补写行**——北京 10-15 08:46 那次跑出来的是
    # anchor_date=10-13 的行，它和当天真正要交的那张卡（10-14）不是同一张。旧代码把实交值贴到
    # "今天所有行"，于是 10-13 那行也被贴上 105.37（那是 10-15 交的）⇒ 台账里一个提交日挂着
    # 两个实交值，次日的模型 vs 人工 A/B 直接读错。实交值只贴到**同一张卡**。
    ad = rows[i].get("anchor_date")
    cand = [j for j in cand if rows[j].get("anchor_date") == ad]
    print("  实交值只登记到锚点日 %s 的那张卡（同日 %d 行）" % (ad, len(cand)))
    # 10/22（P1-2）：入参解析必须先于任何落盘。旧代码在这一行直接 float()，
    # `--submitted abc 0.1` 会在**台账已经写完之后**抛 ValueError ⇒ 又是 §53 那种
    # "值已落、命令崩"的半完成状态。先解析、失败就干净返回，台账一个字节都不动。
    try:
        price_v, p = parse_submitted(price, pos)
    except ValueError as e:
        print("‼ 拒绝登记：%s（台账未动）" % e)
        return 2
    # 11/6 加护栏（docs/03 §83）：登记过一次就不许再登记第二次。旧行为是"再跑一遍就再写一遍"，
    # 而比对基准取的是**当日末行**——交完之后若又刷了一次卡（11:48 那条新卡面），再跑
    # `--submitted` 就会拿新卡面去比旧实交值 ⇒ 把「照抄」记成「人工改口」，日口径凭空多一次改口。
    # 队长 11/5 已把"交完绝不能再刷卡"写成操作铁律，这里把它从纪律变成代码。
    prev = registered_today(today, ad)
    if prev and (prev[0] or "").strip():
        try:
            same = (abs(float(prev[0]) - price_v) < 5e-5
                    and abs(float(prev[1] or 0) - p) < 5e-5)
        except (TypeError, ValueError):
            same = False
        if same:
            print("  这张卡今天已登记过同一组实交值（%s / %s，来源 %s）⇒ 台账一字不动"
                  % (prev[0], prev[1], prev[2]))
            return 0
        print("‼ 拒绝登记：锚点日 %s 的卡已登记实交 %s / %s，这次要给的是 %.4f / %.4f。"
              % (ad, prev[0], prev[1], price_v, p))
        print("   一个提交日只许有一个实交值——10/16 那次「一天挂两个实交值」直接把次日 A/B 读错了（P0-1b）。")
        print("   真在平台上二次提交过 ⇒ 先核对网页里的实际值，再手改台账并留注释；")
        print("   只是把卡又刷了一遍 ⇒ 什么都不用做，`--submitted` 已经登记过了。")
        return 1
    sub = {"sub_price": "%.4f" % price_v, "sub_pos": "%.4f" % p,
           "sub_src": resolve_sub_src(src, price_v, p, rows[i]),
           "changed": "0" if sub_matches_card(price_v, p, rows[i]) else "1",
           "sub_src_legacy": (src or "").strip().lower()}
    # 偏离卡面有两种成因，台账里都是 changed=1，但审计动作不同：改价 vs 交旧卡。
    # 旧卡行还在同一张卡里 ⇒ 这里只多打一句提示，不改判据（10/15 那次交旧卡 105.37 就属这一类）。
    if sub["changed"] == "1":
        hit = [rows[j].get("run_at") for j in cand if sub_matches_card(price_v, p, rows[j])]
        if hit:
            print("  ⚠ 这两个数**等于 %s 那次读的卡**、但不等于当日末行 ⇒ 这是交旧卡（不是改价）。"
                  % hit[-1])
    # 一天只交一次 ⇒ 今天所有卡片行都带上同一份实交值：否则 11:40 cron 在我登记之后再追加一行时，
    # 实交值会留在 11:36 那行、而次日 A/B 取的是**当日末行**（11:40 的新卡）⇒ 配错对。
    for j in cand:
        rows[j].update(sub)
    with open(SUB_LOG, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=SUB_HEADER, restval="", extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    # 10/17：锚点为空（BLOCK/缺锚那天写的行）时旧代码在这一行抛 ValueError，
    # 而**台账已经在上面写过了** ⇒ 命令崩了、值也落了，是最难查的那种半完成状态。
    # 这里只影响打印的那一句方向提示，没有锚就不猜方向。另：ε 本该读档位参数（审计 P2-12），
    # 五档 ε 都是 0.01 所以等价，先把"读档位"这件事写下免得以后换档忘了改。
    try:
        eps = float(daily_eps_of(rows[i].get("profile")))
    except Exception:
        eps = 0.01
    try:
        dev = price_v / float(rows[i]["anchor"]) - 1
    except (ValueError, TypeError, ZeroDivisionError):
        dev = None
    lab = 0 if dev is None else (1 if dev > eps else (-1 if dev < -eps else 0))
    same = sub_matches_card(price_v, p, rows[i])
    print("已登记实交：价 %.2f | 方向 %s | 仓 %+.2f%%（来源 %s）%s"
          % (price_v, ["跌", "平", "涨"][lab + 1], float(p) * 100, src,
             "= 与模型卡一致" if same else "**≠ 模型卡（%.2f/%+.2f%%）⇒ 人工改口，已入台账待 A/B**"
             % (round(float(rows[i]["pred_price"]), 2), float(rows[i]["position"]) * 100)))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--today", action="store_true")
    ap.add_argument("--replay", metavar="YYYY-MM-DD")
    ap.add_argument("--replay-range", nargs=2, metavar=("A", "B"))
    ap.add_argument("--profile", default=DEFAULT_PROFILE,
                    choices=["price", "strategy", "stability", "flat", "aggr"],
                    help="在用档=aggr（10/15 拍板加注：cap 0.40 / 迟滞关 / 地板 8%%，A 块与 price 相同）；回滚用 PROFILE=price 或显式 --profile price")
    ap.add_argument("--asian-live", action="store_true",
                    help="电子盘规则正式生效（§20，需先跑 asian_check.py 生成当日建议）")
    ap.add_argument("--asian-anchor", action="store_true",
                    help="影子档 B：常规日价格改为贴锚 ±0.01（默认关 ⇒ 折价 ku=1.0/kd=0.4，见 docs/03 §35）")
    ap.add_argument("--submitted", nargs=2, metavar=("PRICE", "POS"),
                    help="登记真正提交的价与仓（POS 用小数，-0.02 = −2%%），默认来源 manual")
    ap.add_argument("--src", default="manual", choices=["manual", "model", "shadow"],
                    help="谁按的键（口径不变）。manual 会按是否逐位等于卡面再拆成 "
                         "manual_same / manual_changed 落盘，并同时写 changed 列（P1-2）")
    args = ap.parse_args()
    if args.submitted:
        sys.exit(record_submission(args.submitted[0], args.submitted[1], args.src))
    if args.today:
        notes = refresh_local_series()    # 官方补洞 + 把本地序列补到今天，信号才与回测同构
        D = pitlib.load()
        cfg = dict(load_profile(args.profile))
        if args.asian_live:
            cfg["asian_live"] = True
        if args.asian_anchor:
            if not args.asian_live:
                sys.exit("--asian-anchor 必须与 --asian-live 同用（否则电子盘层整体不跑，这个开关不会生效）")
            cfg["asian_anchor"] = True
        live(D, cfg, refresh_notes=notes)
    else:
        D = pitlib.load()
        cfg = dict(load_profile(args.profile))
        if args.replay_range:
            replay_range(D, cfg, args.replay_range[0], args.replay_range[1])
        elif args.replay:
            replay(D, cfg, args.replay)
        else:
            ap.print_help()
            sys.exit("需要 --today / --replay <日期> / --replay-range A B")


if __name__ == "__main__":
    main()
