#!/usr/bin/env python3
"""test_position_chain.py：仓位链接口回归——专门守 10/12 查出来的那个真 bug。

bug 本体：`prev_position()` 读台账**最终**仓位当迟滞输入，而最终仓位会被电子盘跳变层
改写成 ±0.20/0.35。hyst=1.0（定标时 prev 永远 ≤cap=0.10）于是把跳变仓整只继承到次日，
甚至压过当日反向信号：prev=+0.20, s=−0.6 本应给 −0.0291，实际输出 +0.2000。
修法 = 台账分列 `model_position`（改写之前的模型链输出），迟滞只认它。

10/12 第二轮复查又抓到同一条链的另外两处越界，本文件一并守：
⑧ 同一天重跑多次时迟滞输入必须仍按**锚点日**筛（`prev_position(before_date)`），不能读"台账末行"；
⑨ 降级日 `cap_mult=0.5` 缩放后的仓位**不能**进链——回测里没有这个乘子，漏进去会把次日迟滞阈值减半。

跑法：python3 scripts/test_position_chain.py
"""
import csv
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import daily  # noqa: E402

COLS = daily.SUB_HEADER
FAIL = []


def ledger(rows, header=COLS):
    fd, path = tempfile.mkstemp(suffix=".csv")
    os.close(fd)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=header, restval="")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    return path


def check_same(name, got, want):
    """非数值断言（字符串/布尔）；check() 只吃数字，别混用。"""
    print("  %s %s：got %r want %r" % ("✓" if got == want else "✗", name, got, want))
    if got != want:
        FAIL.append(name)


def check(name, got, want):
    ok = abs(got - want) < 1e-9
    print("  %s %s：got %+.4f want %+.4f" % ("✓" if ok else "✗", name, got, want))
    if not ok:
        FAIL.append(name)


def with_ledger(rows, header=COLS):
    path = ledger(rows, header)
    old = daily.SUB_LOG
    daily.SUB_LOG = path
    try:
        return daily.prev_position()
    finally:
        daily.SUB_LOG = old
        os.remove(path)


# 1) 跳变日的最终仓位不得漏进次日模型链
p = with_ledger([{"anchor_date": "2026-10-12", "position": "0.20", "model_position": "0.02"}])
check("跳变日 0.20 已隔离（读 model_position）", p, 0.02)

# 2) 旧台账没有新列 ⇒ 回退到 position，不得读成 0
p = with_ledger([{"anchor_date": "2026-10-09", "position": "0.02"}], header=COLS[:-1])
check("旧行回退 position", p, 0.02)

# 3) 空台账 ⇒ 0（首刷路径）
p = with_ledger([])
check("空台账", p, 0.0)

# 4) 迟到值不得被当成模型值（model_position 空串 ⇒ 回退）
p = with_ledger([{"anchor_date": "2026-10-12", "position": "-0.10", "model_position": ""}])
check("model_position 为空时回退", p, -0.10)

# 5) 迟滞语义本身不变：prev=0.02 + 反向强信号 ⇒ 正常输出 -0.0291（不被 0.20 那种量级顶住）
got = daily.make_position(-0.60, 0.10, 1.0, 0.02, False, None, 0.02)
check("模型 prev=0.02 时反向信号照常翻向", got, 0.10 * __import__("math").tanh(0.5 * -0.60))

# 6) 反证：若仍用最终仓位 0.20 当 prev，同样的信号会被顶成 +0.20（这就是当初的 bug）
bad = daily.make_position(-0.60, 0.10, 1.0, 0.02, False, None, 0.20)
check("用 0.20 当 prev 会继承（守住建模输入纪律）", bad, 0.20)


def check_flag(name, got, want):
    ok = got is want or bool(got) == want
    print("  %s %s：got %s want %s" % ("✓" if ok else "✗", name, got, want))
    if not ok:
        FAIL.append(name)


# 7) 地板告警：符号继承自上一日、与当日信号反号 ⇒ 必须说清楚（只报警、不改数值）
check_flag("地板日反号 ⇒ 告警", daily.floor_conflict(-0.10, 0.10, 0.02, 0.02), True)
check_flag("地板日同号 ⇒ 不误报", daily.floor_conflict(0.10, 0.10, 0.02, 0.02), False)
check_flag("非地板日（raw 已过 minpos）⇒ 不告警", daily.floor_conflict(-0.90, 0.10, 0.02, 0.02), False)
check_flag("预热不足 s=None ⇒ 不告警", daily.floor_conflict(None, 0.10, 0.02, 0.02), False)

# ---- 10/12 第二轮复查：迟滞输入的另外两条纪律 ----
import math

# 8) 同一天重跑 13 次（08:00/11:40/人工重试）⇒ 迟滞输入必须是**上一个交易日**，
#    不能被"台账最后一行"顶替，否则模型链被压缩一天、与回测不同构。
rows = [{"anchor_date": "2026-10-08", "model_position": "0.05", "position": "0.05"},
        {"anchor_date": "2026-10-09", "model_position": "-0.02", "position": "-0.02"},
        {"anchor_date": "2026-10-09", "model_position": "0.09", "position": "0.09"}]
fd, path = tempfile.mkstemp(suffix=".csv")
os.close(fd)
with open(path, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=COLS, restval="")
    w.writeheader()
    for r in rows:
        w.writerow(r)
old = daily.SUB_LOG
daily.SUB_LOG = path
try:
    check("按锚点日筛：取 10-08 而非当日末行", daily.prev_position("2026-10-09"), 0.05)
    check("不筛（老行为）会读到末行 ⇒ 反证", daily.prev_position(), 0.09)
finally:
    daily.SUB_LOG = old
    os.remove(path)

# 10) 迟滞输入取的是"**上一个交易日**"，不是"文件里最后出现的一行"。
#     真实台账出现过这个形态：2026-10-08 15:50 跑了一天前的锚点 10-02（排在 10-05 之后）、
#     2026-10-10 03:55 又跑了 10-08（排在 10-09 之后）⇒ 按文件顺序取会把迟滞基准换成好几天前。
def prev_at(rows, before):
    path = ledger(rows)
    old = daily.SUB_LOG
    daily.SUB_LOG = path
    try:
        return daily.prev_position(before)
    finally:
        daily.SUB_LOG = old
        os.remove(path)


_stale = [{"anchor_date": "2026-10-09", "model_position": "0.09", "position": "0.09"},
          {"anchor_date": "2026-10-08", "model_position": "-0.05", "position": "-0.05"}]
check("旧锚点晚跑也不得顶替迟滞基准（取 10-09 的 0.09）", prev_at(_stale, "2026-10-10"), 0.09)
check("反证：文件末行确实是 -0.05（不筛日期就会读错）", prev_at(_stale, None), -0.05)
check("同一锚点日重跑 ⇒ 取该日最后写的一行", prev_at(
    [{"anchor_date": "2026-10-08", "model_position": "0.09", "position": "0.09"},
     {"anchor_date": "2026-10-09", "model_position": "0.02", "position": "0.02"},
     {"anchor_date": "2026-10-09", "model_position": "0.03", "position": "0.03"}], "2026-10-10"), 0.03)
# 下游确有差异：s 使 raw=−0.04，prev 取对(0.09) ⇒ 迟滞继承 +0.09；取错(−0.05) ⇒ 放行 −0.04
_s_bad = -2.0 * math.atanh(0.40)
check("取对 prev ⇒ 迟滞继承 +0.09",
      daily.make_position(_s_bad, 0.10, 1.0, 0.02, False, None, prev_at(_stale, "2026-10-10")), 0.09)
check("取错 prev ⇒ 反向放行 −0.04（本条修复的真实代价）",
      daily.make_position(_s_bad, 0.10, 1.0, 0.02, False, None, prev_at(_stale, None)), -0.04)

# 11) 降级日 cap_mult=0.5 缩放后的仓位**不得**进链：回测 positions_path 里没有这个乘子。
p = with_ledger([{"anchor_date": "2026-10-08", "position": "0.03", "model_position": "0.06",
                  "cap_mult": "0.5"}])
check("降级日读未缩放的 model_position", p, 0.06)

# 阈值差一档，当日反向信号就会被顶掉或放行（拿 0.03 当 prev ⇒ 迟滞阈值悄悄减半）
s = -2.0 * math.atanh(0.40)          # ⇒ raw = 0.10·tanh(0.5s) = −0.04
check("prev=0.06（正确）⇒ 迟滞继承 +0.06",
      daily.make_position(s, 0.10, 1.0, 0.02, False, None, 0.06), 0.06)
check("prev=0.03（cap_mult 漏进链）⇒ 放行 −0.04（反证，行为确有差异）",
      daily.make_position(s, 0.10, 1.0, 0.02, False, None, 0.03), -0.04)


# ---- ⑩ 实交登记（record_submission）：10/13 复查抓到两处，本文件首次为它配回归 ----
# 这个函数此前**零回归覆盖**，所以 bug 活了一整天：卡片内部值 106.154003、卡面印 106.15，
# 人照抄 106.15 却被判"**≠ 模型卡 ⇒ 人工改口**" ⇒ 模型 vs 人工的 A/B 台账每天多一条假样本。
import datetime as _dt, io, contextlib


def sc(name, cond, detail=""):
    print("  %s %s%s" % ("\u2713" if cond else "\u2717", name, ("：" + detail) if detail and not cond else ""))
    if not cond:
        FAIL.append(name)


def _row(run_at, pred, pos):
    return {"run_at": run_at, "anchor_date": "2026-10-12", "anchor": "106.65",
            "anchor_src": "x", "flag": "OK", "pred_price": "%.6f" % pred,
            "chg_pct": "0", "label": "0", "position": "%.4f" % pos, "cap_mult": "1.0",
            "profile": "price", "signal": "0", "sigma": "0", "review_pass": "True",
            "note": "", "model_position": "%.4f" % pos}


def _captured(rows, price, pos):
    old, daily.SUB_LOG = daily.SUB_LOG, ledger(rows)
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            rc = daily.record_submission(price, pos, "manual")
    finally:
        out = buf.getvalue()
        kept = list(csv.DictReader(open(daily.SUB_LOG)))
        daily.SUB_LOG = old
        os.remove(_tmp) if False else None
    return rc, out, kept


# 10/17 起日键是**北京提交日**（daily.record_submission / registered_today 都改了）。
# 夹具必须跟着改成北京日：若仍按 UTC 日造数据，北京时间 00:00–08:00 跑本文件会全挂
# （那时 UTC 还是前一天，构造出的 run_at 会被判成"昨天"）。
_BJ = _dt.timezone(_dt.timedelta(hours=8))
_today = _dt.datetime.now(_BJ).strftime("%Y-%m-%d")
# 造出来的 run_at 用当天 UTC 的 00:05/03:36 ⇒ 换算到北京是 08:05/11:36，仍属同一北京日、且在 12:00 截止前。
card_full, card_disp = 106.1540029836, 106.15
rows = [_row(_today + "T00:05:00Z", 106.66, 0.02), _row(_today + "T03:36:00Z", card_full, -0.02)]
rc, out, kept = _captured(rows, card_disp, -0.02)
sc("照抄卡面（四舍五入后）⇒ 判「与模型卡一致」", "与模型卡一致" in out and "≠" not in out, out.strip())
_rc, _out, _kept = _captured([_row(_today + "T03:36:00Z", card_full, -0.02)], 105.90, -0.02)
sc("真改口 ⇒ 判「人工改口」并把卡面终值印出来对照",
   "人工改口" in _out and "模型卡（106.15/-2.00%）" in _out and _kept[-1]["sub_price"] == "105.9000", _out)
sc("今天所有卡片行都带实交值（11:40 追加行不会把登记甩在旧行）",
   [r.get("sub_price") for r in kept] == ["106.1500", "106.1500"], str([r.get("sub_price") for r in kept]))
sc("全精度卡面值仍算一致（向后兼容）", "与模型卡一致" in _captured(
    [_row(_today + "T03:36:00Z", card_full, -0.02)], card_full, -0.02)[1])
sc("台账没有今天的行 ⇒ 拒绝登记、不脏写", (lambda r: r[0] == 1 and "拒绝登记" in r[1]
    and r[2][0].get("sub_price", "") == "")(_captured(
    [_row("2020-01-01T03:36:00Z", card_full, -0.02)], card_disp, -0.02)))


# 登记**之后**又跑卡片（下午诊断、重试）⇒ 新行必须自带已登记的实交值。
# 10/13 实测：11:36 登记完，12:20/12:36 两条重跑行的 sub_* 是空的，而次日 A/B 取的是当日末行。
def _append(rows, run_at, pred=106.158):
    path = ledger(rows)
    old, daily.SUB_LOG = daily.SUB_LOG, path
    try:
        daily.write_ledger(_row(run_at, pred, -0.02))
        return list(csv.DictReader(open(path)))
    finally:
        daily.SUB_LOG = old
        os.remove(path)


_r1, _o1, _k1 = _captured([_row(_today + "T03:36:00Z", card_full, -0.02)], card_disp, -0.02)
_after = _append(_k1, _today + "T04:36:00Z")
sc("登记后追加的同日行 ⇒ 继承实交值（次日 A/B 取末行不会读空）",
   _after[-1].get("sub_price") == "106.1500", str(_after[-1].get("sub_price")))
_other = _append(_k1, "%sT03:40:00Z" % (_dt.date.fromisoformat(_today) + _dt.timedelta(days=1)))
sc("反证：换日的新行不得继承（那是明天的卡 ⇒ 本条修复非空转）",
   _other[-1].get("sub_price", "") == "", str(_other[-1].get("sub_price")))
sc("继承不改任何数值列", _after[-1]["pred_price"], "%.6f" % 106.158)

# 10/23 端到端重跑抓到的洞（用户点名"重跑整条，全部没问题才是关键"才暴露出来的）：
# carry 只搬 sub_price/sub_pos/sub_src，**没搬 changed** ⇒ 当日末行的 changed 是空的，
# 日口径当场从"照抄 8 天"变成"照抄 7 天 + 1 天未标注"，报告正文那句"其余 N 天逐位照抄"少一天。
sc("继承把 changed 一起搬过来（当日末行不留空 ⇒ 日口径不少这一天）",
   _after[-1].get("changed") == "0", str(_after[-1].get("changed")))
sc("反证：换日的新行 changed 同样留空（明天还没交，不许替明天判定）",
   _other[-1].get("changed", "") == "", str(_other[-1].get("changed")))
# 搬的是**登记那一次的判定**，不是拿新卡面重算：改口日下午再跑一次，卡面可能正好漂到等于实交值，
# 重算会把"真改口"洗成"照抄"。这条把语义钉死。
_r2, _o2, _k2 = _captured([_row(_today + "T03:36:00Z", card_full, -0.02)], 105.90, -0.02)
_after2 = _append(_k2, _today + "T04:36:00Z", pred=105.90)
sc("carry 搬登记时的判定、不拿移动后的卡面重算（改口日重跑仍记 1）",
   _after2[-1].get("changed") == "1", str(_after2[-1].get("changed")))
sc("反证：若按新卡面重算会得到 0（⇒ 上面那条断言拦的是真实存在的错）",
   daily.sub_matches_card(105.90, -0.02, _after2[-1]), False)


# 11/6 加的护栏（docs/03 §83）：**登记过一次就不许再登记第二次**。
#  hazard 是"交完又刷了一次卡"：当日末行变成 11:48 那张新卡面，而网页里交的仍是 11:36 那个数 ⇒
# 旧代码拿新卡面比旧实交值，把「照抄」当场记成「人工改口」，日口径凭空多一次改口。
# 队长 11/5 把这条写成操作铁律（"交完绝不能再刷卡"），这里把它从纪律变成代码。
_dup_same = _captured(_after, card_disp, -0.02)
sc("重复登记同一组实交值 ⇒ 拒绝重写、台账一字不动",
   _dup_same[0] == 0 and "台账一字不动" in _dup_same[1]
   and [r.get("sub_price") for r in _dup_same[2]] == ["106.1500", "106.1500"], _dup_same[1].strip())
sc("反证：刷卡后重登记不得把 changed 从 0 翻成 1（那颗雷的兑现形态）",
   [r.get("changed") for r in _dup_same[2]] == ["0", "0"], str([r.get("changed") for r in _dup_same[2]]))
_dup_diff = _captured(_after, 105.90, -0.02)
sc("二次登记给的是**另一个数** ⇒ 拒绝并保留首次值（一个提交日只许一个实交值）",
   _dup_diff[0] == 1 and "拒绝登记" in _dup_diff[1]
   and [r.get("sub_price") for r in _dup_diff[2]] == ["106.1500", "106.1500"], _dup_diff[1].strip())
sc("反证：首次登记（台账里当天还没有实交值）必须照常成功 ⇒ 上面三条拦的不是空转",
   _captured([_row(_today + "T03:36:00Z", card_full, -0.02)], card_disp, -0.02)[0] == 0)
# 交旧卡（10/15 那次 105.37）与改价在台账里都是 changed=1，但审计动作不同 ⇒ 多打一句提示。
_oldcard = _captured([_row(_today + "T00:05:00Z", 106.66, 0.02),
                      _row(_today + "T03:36:00Z", 105.90, -0.02)], 106.66, 0.02)
sc("交的数等于当日**早间那张卡**而不等于末行 ⇒ 提示「交旧卡」、changed 仍记 1",
   "交旧卡" in _oldcard[1] and _oldcard[2][-1]["changed"] == "1", _oldcard[1].strip())


# ---- ⑪ 10/15 拍板的加注档 aggr（cap 0.40 / 迟滞关 / 地板 10/16 起 10%）----
# 纪律：加注只允许动 B 块。A 块（价格链的 k/eps/lag/lm/信号）若被顺手动了，MAE 那一路就
# 在"没人拍板"的情况下变了数 —— 这条回归就是守这个的。
ag = daily.load_profile("aggr")
pr = daily.load_profile("price")
check("aggr cap=0.40", ag["cap"], 0.40)
check("aggr 迟滞=0（关掉）", ag["hyst"], 0.0)
check("aggr 地板=0.10（10/16 第三次拍板加注，docs/03 §49）", ag["minpos"], 0.10)
check("aggr 与 price 的 k 相同（价格链未被顺手动）", ag["k"], pr["k"])
check("aggr 与 price 的 ε 相同", ag["eps"], pr["eps"])
check("aggr 与 price 的 lag 相同", ag["lag"], pr["lag"])
check("aggr 与 price 的信号权重 a_m 相同", ag["vp"]["a_m"], pr["vp"]["a_m"])

# w_fix 的翻向幅度必须跟着档位走：cap=0.40 时 30% 的反号仓不能被旧的字面上限 10% 裁掉
check("aggr 参数下 30% 反号仓完整翻向",
      daily.w_fix(105.0, 0.30, 106.0, ag["cap"], ag["minpos"])[1], -0.30)
check("反证：默认参数仍裁到 10%（price 档数值逐字节不变）",
      daily.w_fix(105.0, 0.30, 106.0)[1], -0.10)
check("aggr 下翻向下限=该档地板（10/16 加注后 10%）",
      daily.w_fix(105.0, 0.02, 106.0, ag["cap"], ag["minpos"])[1], -ag["minpos"])
# 迟滞关掉后，死区里的符号**仍然是继承来的**（地板分支用 prev 取号）。这是 §42 的已知事实，
# 写成回归是防止以后有人把 aggr 当成"方向已由数据决定"。
check("死区（s=-0.111）+ 迟滞关 ⇒ 符号仍继承上一日",
      daily.make_position(-0.111, ag["cap"], 0.0, ag["minpos"], False, 0.0275, +0.02), ag["minpos"])
check("反证：上一日为空 ⇒ 地板仍取默认多头（幅度=该档地板）",
      daily.make_position(-0.111, ag["cap"], 0.0, ag["minpos"], False, 0.0275, 0.0), ag["minpos"])
check("信号够大（s=1.2，越过死区阈值 atanh(minpos/cap)/0.5）时 aggr 才真的放大到 21.5%",
      round(daily.make_position(1.2, 0.40, 0.0, 0.08, False, 0.0275, +0.02), 4), 0.2148)
check("同信号下 price 档仍只给 5.4%（对照）",
      round(daily.make_position(1.2, 0.10, 1.0, 0.02, False, 0.0275, +0.02), 4), 0.0537)


# 10/15 追加：**默认档必须就是在用档 aggr**。此前默认停在 price，队员直接敲
# `python3 scripts/daily.py --today --asian-live` 拿到的是 -2% 而不是拍板后的 -8%（11:19 实测撞到）。
check_same("默认档 DEFAULT_PROFILE = aggr（不设环境变量时）",
           daily.DEFAULT_PROFILE, "aggr")
check("默认档读出来的 cap 就是 0.40（不是 price 的 0.10）",
      daily.load_profile(daily.DEFAULT_PROFILE)["cap"], 0.40)
# argparse 的 default 必须**接在这个常量上**，不许再写死字符串 —— 否则今天这种"默认 ≠ 在用"会复发
_src = open(__file__.replace("test_position_chain.py", "daily.py"), encoding="utf-8").read()
check_same("--profile 的 default 绑定 DEFAULT_PROFILE（不写死）",
           'ap.add_argument("--profile", default=DEFAULT_PROFILE,' in _src, True)
check_same("回滚通道存在（PROFILE=price 覆盖默认档）",
           'os.environ.get("PROFILE", "aggr")' in _src, True)


# ---------------------------------------------------------------------------
# 10/22 追加（P1-2）：实交登记的三件套 —— 入参解析 / 卡面对照 / sub_src 拆值。
#
# 背景：旧口径把"人工照抄卡面"和"人工改口"都记成 manual（--src 默认就是 manual），
# 68 条有实交值的行里 59 条 manual、只有 10/14 那天 9 条 model ⇒ A5 第 28–31 行被迫
# 写了一段"靠 sub_price == pred_price 反推语义"的读法。现在结论直接落盘，且**不改写历史行**。
# 另守一处半完成状态：旧代码 float(price) 在台账写完**之后**才抛 ValueError（§53 同类）。
CARD = {"pred_price": "106.154001", "position": "-0.020000"}

check("卡面对照：抄到卡面那个两位小数 ⇒ 一致",
      float(daily.sub_matches_card(106.15, -0.02, CARD)), 1.0)
check("卡面对照：抄全精度 106.154 ⇒ 仍算一致（卡面打不出第三位小数）",
      float(daily.sub_matches_card(106.154, -0.02, CARD)), 1.0)
check("卡面对照：改口到 103.28 ⇒ 不一致",
      float(daily.sub_matches_card(103.28, -0.02, CARD)), 0.0)
check("卡面对照：只改仓位也算改口",
      float(daily.sub_matches_card(106.15, -0.10, CARD)), 0.0)
check_same("卡面对照：空值不抛异常、判否",
           daily.sub_matches_card("", "", {}), False)

check_same("sub_src 拆值：manual + 等于卡面 ⇒ manual_same",
           daily.resolve_sub_src("manual", 106.15, -0.02, CARD), "manual_same")
check_same("sub_src 拆值：manual + 偏离卡面 ⇒ manual_changed",
           daily.resolve_sub_src("manual", 103.28, -0.02, CARD), "manual_changed")
check_same("sub_src 拆值：model 原样保留（不参与人工语义）",
           daily.resolve_sub_src("model", 103.28, -0.02, CARD), "model")
check_same("sub_src 拆值：shadow 原样保留",
           daily.resolve_sub_src("shadow", 103.28, -0.02, CARD), "shadow")

check("入参解析：'-2' 归一化成 −2%（历史写法照样能登记）",
      daily.parse_submitted("106.15", "-2")[1], -0.02)
check("入参解析：'+10%' 认百分号",
      daily.parse_submitted("110.4", "+10%")[1], 0.10)
for bad in (("abc", "0.1"), ("106.15", "abc"), ("-1", "0.1"), ("0", "0.1"),
            ("106.15", "300")):
    try:
        daily.parse_submitted(*bad)
        check_same("入参解析：%r 必须被拒" % (bad,), "没拒绝", "ValueError")
    except ValueError:
        check_same("入参解析：%r 被拒（台账不落）" % (bad,), "ValueError", "ValueError")

# 结构守卫：解析必须在写盘之前。旧代码把 float() 写在 `rows[j].update(sub)` 之后
# ⇒ 参数一错就是"值已落、命令崩"。这里不跑真台账，只看源码里的相对次序。
check_same("record_submission 里 parse_submitted 出现在写盘之前",
           _src.index("price_v, p = parse_submitted(price, pos)")
           < _src.index('with open(SUB_LOG, "w", newline="") as f:'), True)
check_same("changed / sub_src_legacy 已进表头（否则旧台账回填会丢列）",
           "changed" in COLS and "sub_src_legacy" in COLS, True)

print("ALL PASS（0 项失败）" if not FAIL else "!! 失败 %d 项: %s" % (len(FAIL), FAIL))
sys.exit(1 if FAIL else 0)
