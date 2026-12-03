#!/usr/bin/env python3
"""shadow_track.py：**影子队列**的逐日留痕与打分（docs/02 §4.13 / docs/03 §26，任务 #22）。

为什么需要它：§26 里 `kd 0.4→0.5` 全样本配对 p=0.0156 却**在 2026 体制内只有 2 对 0（p=0.50）**——
482 天回测能给的都在那了，剩下的证据**只能从今天起逐日攒**。所以每天把"现状卡"与各候选
各自会提交什么（价/三分类/仓）一起记进 `data/shadow_variants.csv`，结算价一落地就能配对比较。
一次只允许动一个自由度 ⇒ 这里同时记 8 个候选，**每档相对 F 只改一件事**，谁先在真实窗口里过门槛谁上。

纪律：本脚本**只写自己那份 CSV，绝不改 `daily.py` 的任何提交数值**；拍板前所有影子档都只记录。

列语义：`card_pred / card_pos` = 今天**实际要提交**的价与仓（daily.py 终值，含 w_fix）。
各档 `*_pos` = 该档**当天会交出去的仓**：跳变日取档位自己的满档（`cur` ⇒ 解析为**在用档的 jp**，10/15 起 aggr=0.40；S1 仍写死旧半档 0.20）/−10%；
常规日（电子盘层不改仓）由档位的**地板档**决定 ⇒ `None`=沿用卡片仓（现状）、数字=该量级且符号跟卡片、
`("day",量)`=符号听当日信号（§27 那个吸收态的解药）。`*_lab` 是各档的 ±1% 三分类（1 涨 / 0 平 / −1 跌）。
**所以 S5–S8 与 F 在常规日只差仓位量级**（价与标签相同）——打分必须看收益维，光看标签对它们是瞎的。

**10/12 深夜扩档（用户"接"）= 新增 S4–S8**，全部来自 docs/03 §27/§28 的实测，出处写死在这：
S4=地板日符号听**迟滞之前**的信号（样本内复利 1.0234→1.0355、反号日 19.9%→0）。
    ⚠ docs/03 §39②′ 四变体复现：这句话原先写成"改 minpos 分支的取符号来源"，那是**零差异**——
    `hyst=1.0` 在地板之前就锁死了 prev 的符号，字面改 minpos 一个数都动不了（变体 B ≡ A）。
    1.0355 那份增益的真实来源是**跳过迟滞**（变体 C），等价于把 `hyst` 作废，而单独删 hyst 只值 0.0004；
    所以 S4 的增益来自"取消迟滞"、不是来自"地板换符号口径"，S4 档的实现按此定性（`("day",量)` 仍在，用于表达"跟当日"）。
S5=地板 1%
（官方 380 行反查：W 判据只含"非零+同号"、不含量级 ⇒ 2% 无依据）；S6/S7=平时 5%/20%
（S7 原为 10%，10/19 用户拍板抬到 20%：10/16 把在用档地板抬到 0.10 之后 S7 与 F **逐字节相同**、
 成了零差对照 ⇒ 见 `DEF_CHANGES`；10/19 以前的 S7 行是 10% 旧义，跨日比较必须分族。
 482 天实测复利 1.622→1.719→1.894 而回撤不变，**样本内 + 偏上涨体制**，§15.6 的 19 窗结论相反）；
S8=平时空仓 0%（用户提出；实测空仓日"主动交易"列 18/18 记 0、W 15/18 记 0 ⇒ 它是**用两维分换零敞口**，
且 482 天复利 1.560 < 现状 1.622，需要真实读数才能否掉直觉）。

用法:
  python3 scripts/shadow_track.py                 # 手工补记（一般不用：daily.py --asian-live 会自动记）
  python3 scripts/shadow_track.py --a -0.013751 --asian 103.28   # 补记时锁定卡片当时那份 a
  python3 scripts/shadow_track.py --force ...                    # 截止后**确实要**改写当日行（人工决定）
  python3 scripts/shadow_track.py --score         # 结算价入库后配对打分（含门槛判定）
"""
import csv
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
# 日键 anchor.beijing_day（不 import daily，避免循环）。**只导入函数名**：
# 本模块 `record()` 的参数就叫 `anchor`（锚点价，float），`import anchor` 会被它遮住 ⇒ AttributeError。
from anchor import beijing_day  # noqa: E402
OUT = os.path.join(ROOT, "data", "shadow_variants.csv")
EPS = 0.01
# 提交截止 = 北京 12:00（通知五-2）。中国 1991 年后无夏令时 ⇒ 固定 +08:00 即可，不依赖 tzdata。
BEIJING = dt.timezone(dt.timedelta(hours=8))
CUTOFF_BEIJING = (12, 0)


def now_beijing():
    return dt.datetime.now(dt.UTC).astimezone(BEIJING)


def past_cutoff():
    """北京 12:00 已过 ⇒ 今天的提交数值已经锁死，台账里那行是**审计证据**，不许被事后的重跑盖掉。

    撞上的真实场景（10/13 12:36）：截止后手跑一次 `daily.py --today`，钩子照旧"一天一行、后跑覆盖"，
    于是 11:36 那份真实提交的 a=−1.1627%/卡=106.1540 被 12:03 漂移后的 a=−1.1533%/卡=106.1580 顶替
    ⇒ 影子台账从此**与实交值不符**，而 `--score` 用的正是这张表。
    """
    n = now_beijing()
    return (n.hour, n.minute) >= CUTOFF_BEIJING

MEASURED = os.path.join(ROOT, "data", "measured.json")
JUMP_SENTINEL = "cur"          # 档位里写 "cur" ⇒ 跳涨仓取**在用档的 jp**（10/15 起 aggr 档 = 0.40）


def current_profile(cfg=None):
    """F 档必须真的等于"现状"：跳涨满档/地板量级读**在用的那一档**，不许写死旧数。

    `cfg` 由 `daily.py` 传进来（它已经按 `--profile`/`PROFILE` 解析过一次），这样影子台账与卡片
    用的是同一份档；手工调用时退化成读 `measured.json` + `PROFILE` 环境变量。
    """
    if cfg:
        return {"profile": cfg.get("profile"), "jp": cfg.get("asian_jump_pos", 0.35),
                "dp": cfg.get("asian_dn_pos", -0.10), "minpos": cfg.get("minpos", 0.02)}
    name = os.environ.get("PROFILE", "aggr")
    try:
        top = json.load(open(MEASURED))["scorer"]["top"][name][0]
        ex = top.get("extra", {})
        return {"profile": name, "jp": ex.get("asian_jump_pos", 0.35),
                "dp": ex.get("asian_dn_pos", -0.10), "minpos": top["B"]["minpos"]}
    except Exception:
        return {"profile": name, "jp": 0.35, "dp": -0.10, "minpos": 0.02}


# (编号, 名字, (阈值, 跳涨仓, 跳跌仓, ku, kd, 常规日价格模式), 常规日地板档)
# 常规日价格模式（第 6 元）：
#   "dev"    → 价=锚×(1+ku|kd·a)（**现状**，483 天配对复检后确认保留：常规日 MAE 1.123、改进 +4.6%）
#   "anchor" → 价=锚±0.01（10/13 拍板过又当场退回影子的 B 方案 ⇒ S4；它等于官方基线，改进率≈0）
# 第 4 元 = **常规日（未触发跳变）那笔仓**怎么给：
#   None        → 沿用卡片仓（= 现状，模型链的 minpos 地板）
#   数字        → 该量级，符号沿用卡片（只放量级，不动方向 ⇒ 单自由度）
#   ("day", 量) → 该量级，符号**听当日信号**（sign(采用价−锚)）；S4 重定义后暂无档位使用，机制保留
# 跳变日各档一律用档位自己的 jp/dp ⇒ 这些档彼此只在"常规日"或"阈值/kd"上 differ，可归因。
# ⚠ S4 旧定义（("day",None) + 折价）是**无效对照**：常规日卡片仓经 w_fix 后本就等于当日信号符号，
#   S4 与 F 逐日同值（A5.2b 查出）⇒ 10/13 起 S4 = 贴锚 B 档，与 F 只差常规日价格那一个自由度。
VARIANTS = [
    # 名字里的"满档/地板"是**动态**的（见 variant_names()），10/15 cap 0.10→0.40、jp 0.35→0.40
    # 之后若还写死"满档35%/地板2%"，台账说明就和真实卡片冲突了。
    ("F", "现状", (0.02, JUMP_SENTINEL, -0.10, 1.0, 0.4, "dev"), None),
    ("S1", "影子 旧半档20%（升档对照）", (0.02, 0.20, -0.10, 1.0, 0.4, "dev"), None),
    ("S2", "影子 kd=0.5", (0.02, JUMP_SENTINEL, -0.10, 1.0, 0.5, "dev"), None),
    ("S3", "影子 阈值1.5%", (0.015, JUMP_SENTINEL, -0.10, 1.0, 0.4, "dev"), None),
    ("S4", "影子 贴锚±0.01（B 方案，483 天复检退回）", (0.02, JUMP_SENTINEL, -0.10, 1.0, 0.4, "anchor"), None),
    ("S5", "影子 平时1%（W 只要非零+同号）", (0.02, JUMP_SENTINEL, -0.10, 1.0, 0.4, "dev"), 0.01),
    ("S6", "影子 平时5%", (0.02, JUMP_SENTINEL, -0.10, 1.0, 0.4, "dev"), 0.05),
    ("S7", "影子 平时20%", (0.02, JUMP_SENTINEL, -0.10, 1.0, 0.4, "dev"), 0.20),
    ("S8", "影子 平时空仓0%", (0.02, JUMP_SENTINEL, -0.10, 1.0, 0.4, "dev"), 0.0),
]
# 档位定义变更台账（列语义）：`--score` 每次都把它打出来，跨这个日期的同列比较必须分族。
# 为什么需要这张表：S7 原定义"平时 10%"与 10/16 抬过的在用档地板 **0.10 逐字节相同** ⇒ 零差对照、
# 白占格子（docs/03 §49⑤）。10/19 用户拍板改成 20%，于是台账里 10/19 以前的 S7 行是**旧定义**。
DEF_CHANGES = {                       # tag → (该行起为新定义, 说明)
    "S4": ("2026-10-14", "2026-10-13 由「地板符号听当日信号 + 折价」重定义为「贴锚 ±0.01（B 档）」"
                          "⇒ 10-12/10-13 行的 S4_pred 是旧义"),
    "S7": ("2026-10-19", "10/19 用户拍板 平时 10% → 20%（10% 自 10/16 抬地板后与在用档逐字节相同、"
                          "失去对照价值）⇒ 此前行的 S7_pos 是 10% 旧义"),
}
COLS = (["run_at", "sub_date", "anchor_date", "anchor", "a", "asian", "card_pred", "card_pos"] +
        sum([["%s_pred" % t, "%s_pos" % t, "%s_lab" % t] for t, _, _, _ in VARIANTS], []))


def ref_minpos():
    """常规日地板的量级基准 = 冻结参数表里的 minpos（不硬编码，防与 cfg 漂移）。"""
    try:
        return float(current_profile()["minpos"])   # 10/15 前这里写死读 price 档，会与在用档漂移
    except Exception:
        return 0.02


def submit(vp, P, a, m, cur=None):
    thr, jp, dp, ku, kd, mode = vp
    if jp == JUMP_SENTINEL:                       # "cur" ⇒ 跟所在档的满档（10/15 起 aggr=0.40）
        jp = (cur or current_profile())["jp"]
    if a > thr:
        return m, jp
    if a < -thr:
        return P * (1 + kd * a), dp
    if mode == "anchor":
        return P + (0.0 if a == 0 else 0.01 * (1 if a > 0 else -1)), 0.0
    return P * (1 + (ku if a > 0 else kd) * a), 0.0


def regular_pos(floor, pred, P, cq):
    """常规日（submit 给 pos=0）该档交多大仓。`cq` = 卡片终值仓位（可能为 None）。"""
    if floor is None:
        return cq if cq is not None else 0.0
    sgn = 1 if pred > P else (-1 if pred < P else 0)
    if isinstance(floor, tuple):                    # ("day", 量) —— 符号听当日信号
        mag = floor[1] if floor[1] is not None else ref_minpos()
        return mag * sgn
    if floor == 0.0:                                # 空仓档
        return 0.0
    if cq:                                          # 只放量级：符号仍跟卡片
        return floor * (1 if cq > 0 else -1)
    return floor * sgn


def lab(chg):
    return 1 if chg > EPS else (-1 if chg < -EPS else 0)


def _def_drift(rows):
    """列语义漂移告警（10/16 审计 P2-4）：同一列在台账中途被换过定义，`--score` 却在跨行混比。

    实测：`S4_pred` 在 10-12/10-13 是**旧定义**（折价价），10-14 起才是"贴锚 ±0.01"
    （docs/03 §35：10/13 把 S4 从"地板换符号口径"重定义成"贴锚 B 档"）⇒ 台账里没有一个
    字段记录"这行用的是哪一版"。这里不猜，直接用**现码**把每行各档重算一遍：对不上的行
    说明它写的是旧定义，报出来让人决定是废弃还是分族比较。
    """
    cur = current_profile()
    bad = {}
    for r in rows:
        try:
            P, a, m = float(r["anchor"]), float(r["a"]), float(r["asian"])
        except (KeyError, ValueError, TypeError):
            continue
        for tag, _, vp, floor in VARIANTS:
            try:
                want_pred, want_pos = submit(vp, P, a, m, cur)
                if want_pos == 0.0:
                    want_pos = regular_pos(floor, want_pred, P, float(r["card_pos"]))
                if abs(float(r["%s_pred" % tag]) - want_pred) > 5e-4:
                    bad.setdefault(tag, []).append(r["sub_date"])
                elif abs(float(r["%s_pos" % tag]) - want_pos) > 5e-5:
                    # 10/19 补：只比 pred 会漏掉**纯地板改动**（S7 由 10%→20% 时 pred 一字不变），
                    # 而这正是最需要被这台机器抓出来的那类漂移。
                    bad.setdefault(tag, []).append(r["sub_date"])
            except (KeyError, ValueError, TypeError):
                continue
    if not bad:
        return bad
    # 已登记的换定义（DEF_CHANGES）不算"漂移"：那是拍板改的、分族比较已经处理掉了。
    # 混在同一句 `!!` 里的后果 = 每天都能看见这 5 行已知旧值，真正没登记的新漂移被淹死 ⇒ 分开报。
    known = {}
    for tag in list(bad):
        eff = DEF_CHANGES.get(tag, (None, None))[0]
        if not eff:
            continue
        rest = [d for d in bad[tag] if d >= eff]
        moved = [d for d in bad[tag] if d < eff]
        if moved:
            known[tag] = moved
        if rest:
            bad[tag] = rest
        else:
            del bad[tag]
    if known:
        print("  ℹ 已登记的档位定义变更覆盖到的旧行（不参与比较，不算异常）：")
        for tag in sorted(known):
            print("       %-3s %d 行：%s" % (tag, len(known[tag]), ",".join(known[tag])))
    if bad:
        print("  !! **未登记**的列语义漂移：以下档位在台账里的旧值与现码重算不符，"
              "且不在 DEF_CHANGES 里（说明该列被无声换过定义，跨行比较不可信，必须查）：")
        for tag in sorted(bad):
            print("       %-3s %d 行：%s" % (tag, len(bad[tag]), ",".join(bad[tag])))
    return bad


def _bj_of_iso(run_at):
    """台账 `run_at` 是 UTC ISO（`daily.py` 写 `…T…Z`）⇒ 换成北京时间，用来判"在不在截止前"。"""
    try:
        d = dt.datetime.strptime(run_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None
    return d.astimezone(BEIJING)


def card_from_ledger(sub_date):
    """手工补记时从提交台账取今天的**终值卡片**（daily.py 钩子直接传 card，这里只是后备）。

    取的是**截止前最后一次运行**那一行，不是文件里最后出现的一行：下午/晚上的诊断重跑会在台账里
    追加 a 已漂移的行（10/13：03:36Z 交出去的是 106.1540，04:20Z 重跑变 106.1580），
    那种值**没被提交**，拿来打分等于伪造。全都在截止后时退回末行（= 那天确实只有晚跑）。
    """
    log = os.path.join(ROOT, "data", "submissions_log.csv")
    if not os.path.exists(log):
        return None
    rows = [r for r in csv.DictReader(open(log))
            if beijing_day(r.get("run_at")) == sub_date]
    if not rows:
        return None
    def before_cutoff(r):
        b = _bj_of_iso(r.get("run_at") or "")
        return b is not None and (b.hour, b.minute) < CUTOFF_BEIJING
    r = ([x for x in rows if before_cutoff(x)] or rows)[-1]
    try:
        return float(r["pred_price"]), float(r["position"])
    except (KeyError, ValueError):
        return None


def record(anchor, anchor_date, card=None, shadow_path=None, a=None, m=None, force=False, cfg=None):
    """从电子盘建议文件取当日 a 与电子盘价，把各档位各会提交什么写进台账。

    `cfg` = 卡片所在档的参数字典；给了它，F 档的满档/地板就与真实卡片同源（10/15 加注后必需）。

    `a`/`m` 可显式覆盖：**手工补记**要用的是卡片当时那份 a，而不是事后重跑 `asian_check.py`
    刷新过的小时线（10/12 就撞上了：11:40 卡片 a=−1.3751%，18:42 重跑已变 −1.3942%）。
    北京 12:00 截止之后**不覆盖当日已有行**（`force=True` 才能）——见 `past_cutoff()`。
    """
    try:
        sh = json.load(open(shadow_path or os.path.join(ROOT, "data", "asian_shadow.json")))
    except Exception:
        return None, "无 asian_shadow.json，跳过影子记录"
    # 日键 = **北京提交日**（10/17 起，与 daily.registered_today / record_submission 同一口径）。
    # 电子盘的新鲜度另按它自己的钟（UTC 日）判——asian_check 写的是 utc_day，它的窗口是 UTC 00–03。
    # 两个钟不能混：拿北京日去比 utc_day，在北京 00:00–08:00 会永远判"不新鲜"。
    sub_date = beijing_day()
    today_utc = dt.datetime.now(dt.UTC).strftime("%Y-%m-%d")
    if sh.get("utc_day") != today_utc or sh.get("anchor_date") != anchor_date:
        return None, ("影子记录跳过（建议不新鲜 utc_day=%s / 北京日 %s）"
                      % (sh.get("utc_day"), sub_date))
    a, m = (a if a is not None else sh["a"]), (m if m is not None else sh["asian"])
    cur = current_profile(cfg)          # F 档跟着**在用的档**走（daily.py 会把 cfg 传进来）
    cp, cq = card if card else (card_from_ledger(sub_date) or (None, None))
    row = {"run_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
           "sub_date": sub_date, "anchor_date": anchor_date, "anchor": "%.4f" % anchor,
           "a": "%.6f" % a, "asian": "%.4f" % m,
           "card_pred": "" if cp is None else "%.4f" % cp,
           "card_pos": "" if cq is None else "%.4f" % cq}
    for tag, _, vp, floor in VARIANTS:
        pred, pos = submit(vp, anchor, a, m, cur)
        if pos == 0.0:                               # 常规日：地板档才是这几档的唯一区别
            pos = regular_pos(floor, pred, anchor, cq)
        row["%s_pred" % tag] = "%.4f" % pred
        row["%s_pos" % tag] = "%.4f" % pos
        row["%s_lab" % tag] = lab(pred / anchor - 1)
    rows, replaced = [], False
    if os.path.exists(OUT):
        with open(OUT) as f:
            rows = [r for r in csv.DictReader(f)]
        hits = [i for i, r in enumerate(rows) if r.get("sub_date") == sub_date]
        if hits and past_cutoff() and not force:
            return None, ("截止保护｜北京 %s 已过 12:00，今日影子行（run_at=%s）**未覆盖**；"
                          "要改须显式 --force" % (
                              now_beijing().strftime("%H:%M"),
                              (rows[hits[0]].get("run_at") or "?").split()[-1]))
        for i in hits:                             # 一天一行，11:40 终版覆盖 08:00 初版（仅限截止前）
            rows[i] = row
            replaced = True
        if not replaced:
            rows.append(row)
    else:
        rows = [row]
    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS, restval="")
        w.writeheader()
        w.writerows(rows)
    detail = " ".join("%s 价%.2f 仓%+.0f%%" % (t, float(row["%s_pred" % t]),
                                               100 * float(row["%s_pos" % t]))
                      for t, _, _, _ in VARIANTS)
    return sub_date, "%s｜%s" % ("更新" if replaced else "新增", detail)


def score():
    """把影子台账与官方口径结算价（BZ_F 日线 Close = §14.1 已坐实同官方 SETTLE）配对打分。"""
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import asian_live_backtest as alb
    if not os.path.exists(OUT):
        print("还没有影子记录（--record 或跑 daily.py --asian-live 后再来）")
        return 1
    daily, _ = alb.load_daily()
    allrows = [r for r in csv.DictReader(open(OUT))]
    rows = [r for r in allrows if daily.get(r["sub_date"])]
    # 10/16 审计 P2-5：旧实现用 `if daily.get(...)` 一行过滤，**丢掉多少行完全不说**。
    # 当天还没有结算价（最常见）、或周末/非交易日出的行都会静默消失 ⇒ "已记分 4 天"
    # 看着正常，其实今天那行根本没参与。按 parse_settlement 那条"0 比对不许算通过"的纪律，
    # 跳过了就必须报出来。
    print("影子队列：台账 %d 行，已记分 %d 天（有结算价的），窗口 %s" % (
        len(allrows), len(rows), ",".join(r["sub_date"] for r in rows[-8:]) if rows else "—"))
    dropped = [r for r in allrows if not daily.get(r["sub_date"])]
    if dropped:
        print("  !! 跳过 %d 行（当日结算价尚未入库）：%s —— 这些天**未参与**本次比较"
              % (len(dropped), ",".join(r["sub_date"] for r in dropped)))
    if not rows:
        return 0
    _def_drift(rows)
    print("  档位定义变更台账（跨该日的同列比较必须分族，见 docs/03）：")
    for _t in sorted(DEF_CHANGES):
        _eff, _note = DEF_CHANGES[_t]
        print("       %-3s 新定义自 %s 起：%s" % (_t, _eff, _note))
    cur = current_profile()
    print("  F 档读数＝在用档 %s：满档 %.0f%% / 常规日地板 %.0f%%（跳跌 −10%%）" % (
        cur["profile"], 100 * cur["jp"], 100 * cur["minpos"]))
    base = VARIANTS[0][0]
    for tag, name, _, _ in VARIANTS[1:]:
        wins = loses = both = n = 0
        pnl_w = pnl_l = 0                        # 收益维逐日配对（地板档各候选的区别只落在这里）
        cum = {base: 0.0, tag: 0.0}
        dmae = 0.0
        # 定义变更过的档：**只比新定义覆盖的那些行**，旧行标出来不参与（跨义混比会造出自洽的错数）。
        eff, _note = DEF_CHANGES.get(tag, (None, None))
        vrows = [r for r in rows if eff is None or r["sub_date"] >= eff]
        stale = len(rows) - len(vrows)
        if not vrows:
            # 新定义一行都还没记分 ⇒ 不能打出一串 0.000 假装"比过了、和现状持平"（那是假信号）。
            print("  %-30s 新定义自 %s 起，**尚无记分日** ⇒ 无可比数据（%d 行旧定义已排除：%s）" % (
                name, eff, stale, ",".join(r["sub_date"] for r in rows)))
            continue
        for r in vrows:
            if r.get("%s_lab" % tag) in (None, "") or r.get("%s_pos" % tag) in (None, ""):
                continue                         # 扩档之前记的行，缺列就跳过（不猜）
            settle, P = daily[r["sub_date"]], float(r["anchor"])
            ret = settle / P - 1
            truth = lab(ret)
            lf, lt = int(r["%s_lab" % base]), int(r["%s_lab" % tag])
            n += 1
            both += lf == lt
            wins += lt == truth and lf != truth
            loses += lf == truth and lt != truth
            dmae += abs(float(r["%s_pred" % tag]) - settle) - abs(float(r["%s_pred" % base]) - settle)
            pf, pt = float(r["%s_pos" % base]) * ret, float(r["%s_pos" % tag]) * ret
            cum[base] += pf
            cum[tag] += pt
            pnl_w += pt > pf + 1e-12
            pnl_l += pf > pt + 1e-12
        print("  %-30s 同价 %d/%d 天 | 标签 它赢 %d/输 %d | MAE 差 %+.3f/天 | "
              "累计收益 该档 %+.3f%% vs 现状 %+.3f%%（逐日 它赢 %d/输 %d）⇒ %s%s" % (
                  name, both, n, wins, loses, dmae / n if n else 0.0,
                  100 * cum[tag], 100 * cum[base], pnl_w, pnl_l,
                  "样本还太少（配对差 ≥8 且一侧为 0 才谈得上门槛）" if wins + loses < 8 else
                  "配对差已够 8 例，跑 mcnemar 再判",
                  ("" if not stale else
                   "\n%s     ⚠ 另有 %d 行属该档**旧定义**（新定义自 %s 起），未参与上面这组数：%s" % (
                       " " * 2, stale, eff, ",".join(r["sub_date"] for r in rows if r["sub_date"] < eff)))
              ))
    return 0


def main(argv):
    if "--score" in argv:
        return score()

    def opt(name):
        return argv[argv.index(name) + 1] if name in argv else None
    ap = float(opt("--anchor")) if opt("--anchor") else None
    ad = opt("--anchor-date")
    a = float(opt("--a")) if opt("--a") else None
    m = float(opt("--asian")) if opt("--asian") else None
    if ap is None or ad is None:
        sh = json.load(open(os.path.join(ROOT, "data", "asian_shadow.json")))
        ap, ad = sh.get("anchor"), sh.get("anchor_date")
    d, msg = record(ap, ad, a=a, m=m, force="--force" in argv)
    print("影子记录：%s ⇒ %s" % (d or "跳过", msg))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
