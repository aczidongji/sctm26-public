#!/usr/bin/env python3
"""test_shadow_hook.py：守 `daily.py --asian-live` 里的影子记录钩子（任务 #22）。

三条不变式，逐条对应 10/12 自查查出的三个缺陷：
① 钩子**只留痕**：影子 CSV 写到哪都改不了提交卡（价/三分类/仓逐字节等于不开钩子时的值）；
② 钩子在 `w_fix` **之后** ⇒ 台账里的 `card_pred/card_pos` 必须是**终值**（缺陷②：早期版本记的是改写前的值）；
③ 路径可注入 ⇒ 测试跑在临时目录，绝不碰 `data/shadow_variants.csv` 与 `data/submissions_log.csv`
  （缺陷①：早期 `record()` 硬写真实路径，"隔离测试"其实是假的）。
⑥ 10/12 深夜扩档 S4–S8（地板量级/符号/空仓）后新增：各档**只该差它那一件事** ——
  地板档不得污染跳变日、不得改价格，`("day",量)` 的符号必须听当日信号而非听卡片。
  （这一条当场抓出一次 `too many values to unpack`：`record()` 里漏改一处解包 ⇒ 钩子被 try/except 静掉，
   正是"必须有一条守它真被调到的断言"存在的理由。）
⑦ 10/13 新增：档位元组多了"常规日价格模式"一位（"dev"=现状折价 / "anchor"=贴锚 B 档）。
  S4 的旧定义是**无效对照**（("day",None) 地板听信号：常规日卡片仓经 w_fix 后本就等于该信号符号
  ⇒ S4 与 F 逐日同值，A5.2b 查出），10/13 起 S4 = 贴锚 B 档 ⇒ 与 F 只差常规日价格那一个自由度。
  B 当天拍板又当天被 483 天复检退回，所以生产默认仍是折价（docs/03 §35）。

跑法：python3 scripts/test_shadow_hook.py
"""
import csv
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from anchor import beijing_day  # noqa: E402  日键（本文件 run_once 里有同名 anchor 参数，只导入函数名）
import daily          # noqa: E402
import shadow_track   # noqa: E402

REAL_LOG = os.path.join(daily.ROOT, "data", "submissions_log.csv")
ANCHOR, ANCHOR_DATE = 104.72, "2026-10-09"
FAIL = []


def check(name, got, want, tol=1e-6):
    ok = (abs(got - want) < tol) if isinstance(want, float) else (got == want)
    print("  %s %s：got %s want %s" % ("✓" if ok else "✗", name, got, want))
    if not ok:
        FAIL.append(name)


def today_utc():
    """电子盘建议文件自己的钟（asian_check 写的是 UTC 日，窗口 = UTC 00–03）。"""
    return daily.dt.datetime.now(daily.dt.UTC).strftime("%Y-%m-%d")


def sub_date():
    """影子台账的日键 = **北京提交日**（10/17 起与 daily 三处日键同一口径）。

    夹具必须跟着改：若仍按 UTC 日造数据，北京时间 00:00–08:00（UTC 前一日 16:00–24:00）
    跑本文件会挂 —— 那时两边的"今天"不是同一天。
    """
    return beijing_day()


def make_shadow(tmp, a, m, utc_day=None):
    path = os.path.join(tmp, "asian_shadow.json")
    with open(path, "w") as f:
        json.dump({"utc_day": utc_day or today_utc(), "anchor_date": ANCHOR_DATE,
                   "anchor": ANCHOR, "a": a, "asian": m}, f)
    return path


def run_once(a, m, utc_day=None, cfg_extra=None):
    """在临时目录里跑一遍 run_day(write=True)，返回 (row, 影子台账行)。"""
    tmp = tempfile.mkdtemp()
    log = os.path.join(tmp, "submissions_log.csv")
    shutil.copy(REAL_LOG, log)
    out = os.path.join(tmp, "shadow_variants.csv")
    daily.SUB_LOG, daily.RUNS = log, os.path.join(tmp, "runs")
    daily.ASIAN_SHADOW = make_shadow(tmp, a, m, utc_day)
    shadow_track.OUT = out
    cfg = dict(daily.load_profile("price"))
    cfg["asian_live"] = True
    cfg.update(cfg_extra or {})
    row = daily.run_day(cfg, ANCHOR, "test", "OK", 1.0, "测试", daily.pitlib.load(),
                        ANCHOR_DATE, write=True)
    lines = [r for r in csv.DictReader(open(out))] if os.path.exists(out) else []
    shutil.rmtree(tmp, ignore_errors=True)
    return row, (lines[0] if lines else {})


def main():
    print("① 常规日（a=−1.3751%，今天真实电子盘）⇒ 卡片不受钩子影响")
    row, sh = run_once(-0.013751, 103.29)
    check("卡价 = 今日卡面 104.14（默认折价，B 已退回影子）", round(float(row["pred_price"]), 2), 104.14)
    check("卡标签 = 平", int(row["label"]), 0)
    check("卡仓 = −2%", round(float(row["position"]), 4), -0.0200)
    check("影子一天一行", int(sh.get("sub_date") == sub_date()), 1)
    check("card_pred 已写（缺陷①）", sh.get("card_pred"), "%.4f" % row["pred_price"])
    check("card_pos 已写（缺陷①）", sh.get("card_pos"), "%.4f" % row["position"])
    for tag in ["F", "S1", "S2", "S3", "S4"]:
        check("%s 常规日仓位沿用 card_pos（缺陷③）" % tag,
              sh.get("%s_pos" % tag), "%.4f" % row["position"])
    check("S5 常规日地板 1%（符号跟卡片）", sh.get("S5_pos"), "-0.0100")
    check("S6 常规日平时 5%", sh.get("S6_pos"), "-0.0500")
    check("S7 常规日平时 20%（10/19 重定义，原 10% 与在用档地板同值失效）", sh.get("S7_pos"), "-0.2000")
    check("S7 与 F 不得再是零差对照（这条断言在 10% 旧定义下必红）",
          sh.get("S7_pos") != sh.get("F_pos"), True)
    check("S8 常规日空仓 0%", sh.get("S8_pos"), "0.0000")
    check("地板档不改价格：S5–S8 与 F 同价",
          [sh.get("%s_pred" % t) for t in ("S5", "S6", "S7", "S8")],
          [sh.get("F_pred")] * 4)
    check("F/S1/S3 同价（kd0.4，阈值差异不落在常规日）", sh.get("S1_pred"), sh.get("F_pred"))
    check("S2=kd0.5 更低（折价档唯一动常规日价格的就是它）",
          float(sh.get("S2_pred")) < float(sh.get("F_pred")), True)
    check("S4=贴锚 B 档 ⇒ 跌日高于 F（与 F 只差常规日价格一个自由度）",
          float(sh.get("S4_pred")) > float(sh.get("F_pred")), True)
    check("S4 的贴锚价 = 锚 − 0.01", sh.get("S4_pred"), "104.7100")
    check("S4 与 F 同仓 ⇒ 配对差可归因（旧 S4 是无效对照，10/13 重定义）",
          sh.get("S4_pos"), sh.get("F_pos"))
    check("备注含影子留痕", ("影子台账已记" in row["note"]), True)

    print("\n② 今天 w_fix 真的动过仓位 ⇒ 影子必须记**改后**的终值（缺陷②）")
    check("本例 W 翻向已触发", ("W 翻向" in row["note"]), True)
    check("改写前的模型链仓确实是 +2%（保证本例非空转）",
          round(float(row["model_position"]), 4), 0.0200)
    check("card_pos = 终值 −2%（不是翻向前的 +2%）", sh.get("card_pos"), "-0.0200")

    print("\n③ 跳涨日（a=+3%）⇒ 各档用自己的仓位，卡片=满档 35%")
    row2, sh2 = run_once(0.03, 107.86)
    check("卡价 = 电子盘价", round(float(row2["pred_price"]), 2), 107.86)
    check("卡仓 = +35%", round(float(row2["position"]), 4), 0.3500)
    check("F 满档", sh2.get("F_pos"), "0.3500")
    check("S1 半档对照", sh2.get("S1_pos"), "0.2000")
    check("S2 满档", sh2.get("S2_pos"), "0.3500")
    check("S3 阈值1.5% 也触发跳涨", sh2.get("S3_pos"), "0.3500")
    check("S3 跳涨日价格与 F 相同（都取电子盘）", sh2.get("S3_pred"), sh2.get("F_pred"))
    check("地板档不得污染跳涨日（S5–S8 仍用满档 35%）",
          [sh2.get("%s_pos" % t) for t in ("S5", "S6", "S7", "S8")], ["0.3500"] * 4)
    check("card_pred 与卡片一致", sh2.get("card_pred"), "%.4f" % row2["pred_price"])

    print("\n⑥ regular_pos 单元级：('day',量) 分支必须**听当日信号**而不是听卡片（非空转断言）")
    rp = shadow_track.regular_pos
    check("None ⇒ 沿用卡片", rp(None, 103.0, 104.0, 0.02), 0.02)
    check("None 且无卡片 ⇒ 0", rp(None, 103.0, 104.0, None), 0.0)
    check("0.01 ⇒ 量级换、符号跟卡片", rp(0.01, 105.0, 104.0, -0.02), -0.01)
    check("0.0 ⇒ 空仓", rp(0.0, 105.0, 104.0, 0.02), 0.0)
    check("('day',None) ⇒ 符号听当日（卡片 +2% 也翻成 −2%）",
          rp(("day", None), 103.0, 104.0, 0.02), -shadow_track.ref_minpos())
    check("('day',None) ⇒ 与卡片同号时不改变符号",
          rp(("day", None), 105.0, 104.0, 0.02), shadow_track.ref_minpos())
    # 10/15 起 ref_minpos() 跟着**在用档**走（10/16 加注后 aggr 地板 0.10），不再是写死的 price 0.02：
    # 台账说明与真实卡片必须同源，否则升档后 F 行解释会和卡片冲突（§44/§45 同一个病灶）。
    check("ref_minpos 读的是**在用档**冻结参数（防硬编码漂移）",
          abs(shadow_track.ref_minpos()
              - daily.load_profile(daily.DEFAULT_PROFILE)["minpos"]) < 1e-12, True)
    check("在用档 = aggr ⇒ 地板 0.10（10/16 加注，不是 price 的 0.02）",
          shadow_track.ref_minpos(), 0.10)
    check("current_profile() 的 jp 也跟着在用档 = 0.40 = 该档 cap",
          (shadow_track.current_profile()["jp"],
           daily.load_profile(daily.DEFAULT_PROFILE)["cap"]), (0.40, 0.40))
    check("传 cfg 时仍以 cfg 为准（price cfg ⇒ 0.35/0.02，不得被在用档覆盖）",
          (shadow_track.current_profile(daily.load_profile("price"))["jp"],
           shadow_track.current_profile(daily.load_profile("price"))["minpos"]),
          (0.35, 0.02))

    print("\n④ 钩子异常 ⇒ 提交数值照旧")
    tmp = tempfile.mkdtemp()
    daily.SUB_LOG = os.path.join(tmp, "submissions_log.csv")
    shutil.copy(REAL_LOG, daily.SUB_LOG)
    daily.RUNS = os.path.join(tmp, "runs")
    daily.ASIAN_SHADOW = make_shadow(tmp, -0.013751, 103.29)
    real_out, rec = shadow_track.OUT, shadow_track.record
    shadow_track.OUT = os.path.join(tmp, "nope.csv")          # 指向不可写目录
    shadow_track.record = _boom
    cfg = dict(daily.load_profile("price"))
    cfg["asian_live"] = True
    row3 = daily.run_day(cfg, ANCHOR, "test", "OK", 1.0, "测试", daily.pitlib.load(),
                         ANCHOR_DATE, write=True)
    shadow_track.record, shadow_track.OUT = rec, real_out
    check("record 抛异常仍出卡", round(float(row3["pred_price"]), 2), 104.14)
    check("异常不写进备注（只走 stderr）", ("影子台账已记" in row3["note"]), False)
    shutil.rmtree(tmp, ignore_errors=True)

    print("\n⑤ 建议不新鲜（utc_day 过期）⇒ 电子盘层与影子层都不动、都不记")
    row4, sh4 = run_once(-0.013751, 103.29, utc_day="2020-01-01")
    check("电子盘层保留模型值", ("保留模型值" in row4["note"]), True)
    check("影子台账零行", bool(sh4), False)
    check("备注里没有被电子盘层改写采用价", ("电子盘常规" in row4["note"]), False)

    print("\n⑦ 截止保护：北京 12:00 后的重跑**不得覆盖**当日影子行（10/13 12:36 实测撞到）")
    tmp = tempfile.mkdtemp()
    out = os.path.join(tmp, "shadow_variants.csv")
    sp = make_shadow(tmp, -0.013751, 103.28)
    real_out, real_pc = shadow_track.OUT, shadow_track.past_cutoff
    shadow_track.OUT = out
    shadow_track.past_cutoff = lambda: False
    shadow_track.record(ANCHOR, ANCHOR_DATE, card=(104.1440, -0.02), shadow_path=sp)
    check("首记成功（当日还没有行 ⇒ 直接写）", os.path.exists(out), True)
    shadow_track.past_cutoff = lambda: True
    d2, m2 = shadow_track.record(ANCHOR, ANCHOR_DATE, card=(999.0, 0.35), shadow_path=sp,
                                 a=-0.011533, m=105.42)
    still = [r for r in csv.DictReader(open(out))]
    check("截止后重跑 ⇒ 拒绝写入（返回 None）", d2, None)
    check("拒绝理由出现在返回消息里（不会静悄悄）", ("截止保护" in m2), True)
    check("当日行的 card_pred 仍是截止前那份 104.1440", still[-1]["card_pred"], "104.1440")
    check("当日行的 a 仍是截止前那份", still[-1]["a"], "-0.013751")
    shadow_track.record(ANCHOR, ANCHOR_DATE, card=(999.0, 0.35), shadow_path=sp, force=True)
    forced = [r for r in csv.DictReader(open(out))]
    check("反证：force=True 仍能改（恢复通道是真的，不是空转）",
          forced[-1]["card_pred"], "999.0000")
    shadow_track.past_cutoff = lambda: False
    shadow_track.record(ANCHOR, ANCHOR_DATE, card=(104.2000, -0.02), shadow_path=sp)
    pre = [r for r in csv.DictReader(open(out))]
    check("截止前 11:40 终版仍覆盖 08:00 初版（不得误伤正常流程）",
          [len(pre), pre[-1]["card_pred"]], [1, "104.2000"])
    shadow_track.OUT, shadow_track.past_cutoff = real_out, real_pc
    shutil.rmtree(tmp, ignore_errors=True)

    print("\n⑧ card_from_ledger：补记要取**截止前最后一次运行**，不是台账末行")
    tmp = tempfile.mkdtemp()
    real_root = shadow_track.ROOT
    shadow_track.ROOT = tmp
    os.makedirs(os.path.join(tmp, "data"))
    lg = os.path.join(tmp, "data", "submissions_log.csv")
    with open(lg, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["run_at", "pred_price", "position"], restval="")
        w.writeheader()
        d = sub_date()
        w.writerow({"run_at": d + "T03:36:03Z", "pred_price": "106.1540", "position": "-0.02"})
        w.writerow({"run_at": d + "T04:36:57Z", "pred_price": "106.1580", "position": "-0.02"})
    check("北京 12:36 的重跑行不得顶替 11:36 那份真实提交",
          shadow_track.card_from_ledger(d), (106.154, -0.02))
    with open(lg, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["run_at", "pred_price", "position"], restval="")
        w.writeheader()
        w.writerow({"run_at": sub_date() + "T05:00:00Z", "pred_price": "107.0", "position": "0.02"})
    check("反证：全天只有截止后的运行 ⇒ 退回末行（晚跑那天不至于拿不到卡片）",
          shadow_track.card_from_ledger(sub_date()), (107.0, 0.02))
    check("run_at 解析不了的行不参与筛选（坏数据不得让补记崩）",
          shadow_track._bj_of_iso("2026-10-13 11:36"), None)
    shadow_track.ROOT = real_root
    shutil.rmtree(tmp, ignore_errors=True)

    print("\n⑨ --asian-anchor 打开 ⇒ 卡片必须逐字节等于台账 S4 列（开关与影子档同源，不是两套公式）")
    row5, sh5 = run_once(-0.013751, 103.29, cfg_extra={"asian_anchor": True})
    check("卡片价 = S4 价（贴锚 104.71）", round(float(row5["pred_price"]), 4), float(sh5["S4_pred"]))
    check("卡片仓 = S4 仓（贴锚只动价格）", round(float(row5["position"]), 4), float(sh5["S4_pos"]))
    check("反证：此时 F 列（默认折价）不再等于卡片 ⇒ 台账能立刻看出今天开了影子档",
          sh5["F_pred"] == sh5["S4_pred"], False)
    check("备注认得出这是影子档", ("影子档 B" in row5["note"]), True)

    print("\n⑩ --score 的「按定义生效日分族」必须真的在排除旧行（配对反证，防空转断言）")
    check("S7 的生效日在 DEF_CHANGES 里登记了", ("S7" in shadow_track.DEF_CHANGES), True)
    eff7 = shadow_track.DEF_CHANGES["S7"][0]
    src = [r for r in csv.DictReader(
        open(os.path.join(daily.ROOT, "data", "shadow_variants.csv")))]
    old = [r for r in src if r["sub_date"] < eff7]     # 只取**过去的**旧定义行 ⇒ 断言不随明天新增行漂移
    tmp = tempfile.mkdtemp()
    out = os.path.join(tmp, "shadow_variants.csv")
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=shadow_track.COLS, restval="")
        w.writeheader()
        w.writerows(old)
    check("夹具非空（否则本节是空转）", len(old) > 0, True)
    check("夹具里的 S7 行全是 10% 旧义 ⇒ 与现码 20% 不符（夹具本身选对了）",
          all(r["S7_pos"] in ("-0.1000", "0.1000") for r in old), True)

    def run_score():
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            shadow_track.score()
        txt = buf.getvalue()
        return txt, [ln for ln in txt.splitlines() if "平时20%" in ln][0]

    real_out, real_def = shadow_track.OUT, shadow_track.DEF_CHANGES
    shadow_track.OUT = out
    try:
        txt_on, s7_on = run_score()
        shadow_track.DEF_CHANGES = {}                  # 反证：拆掉登记表 ⇒ 同一份夹具必须变成跨义混比
        txt_off, s7_off = run_score()
    finally:
        shadow_track.DEF_CHANGES, shadow_track.OUT = real_def, real_out
        shutil.rmtree(tmp, ignore_errors=True)
    bare = "('%s'" % eff7                       # 直接打印 tuple 时会留下的引号+括号残留
    check("登记表解包打印（不是裸 tuple 糊在报告里）",
          ("新定义自 %s 起" % eff7) in txt_on and bare not in txt_on, True)
    check("过滤生效：S7 新定义无记分日 ⇒ 明说'无可比数据'", ("尚无记分日" in s7_on), True)
    check("且不打出假的 0.000 配对数", ("同价" in s7_on), False)
    check("已登记的旧行不再报成异常（只打 ℹ）",
          ("未登记" not in txt_on) and ("已登记的档位定义变更" in txt_on), True)
    check("反证：同夹具拆掉登记表 ⇒ S7 真的被混比 %d/%d 天" % (len(old), len(old)),
          ("同价 %d/%d 天" % (len(old), len(old))) in s7_off, True)
    check("反证：拆掉登记表 ⇒ 必须报 !! 未登记漂移（这句是真报警）",
          ("未登记" in txt_off) and ("尚无记分日" not in s7_off), True)

    print("\n" + ("ALL PASS（0 项失败）" if not FAIL else "FAIL：%s" % FAIL))
    return 1 if FAIL else 0


def _boom(*a, **k):
    raise RuntimeError("测试用：影子写入失败")


if __name__ == "__main__":
    sys.exit(main())
