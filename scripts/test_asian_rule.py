#!/usr/bin/env python3
"""test_asian_rule.py：电子盘跳变层回归 —— 守初赛那两次**拍板级**改动（一次生效、一次当场撤回）。

改动①（10/12，已生效）：`asian_jump_pos` 半档 0.20 → **满档 0.35**（docs/03 §26：482 天跨体制复检，
涨侧 a>+2% 20/20=100% 延续、置换 p<1e-4，walk-forward 测试半段 81.2% n=69 p<1e-4；
复利 V2 1.560 vs V1 1.335）。
改动②（10/13 拍板，**当天被 483 天复检撤回**）：常规日价格由 `锚×(1+ku|kd·a)` 改贴锚 ±0.01（B 方案）。
当初的理由来自官方首日 405 队表逆向（docs/03 §34④：折价使 MAE 名次落到 234、贴锚回到 60）——
但那是 **n=1**。同一天用 `optimum_check.py --replay` 在 483 天上配对复检：常规日 MAE 折价 1.1233 vs
贴锚 1.1753、MAE 改进率 +4.55% vs 0.00%（贴锚＝官方基线本身）、三分类 Acc 46.0% vs 44.4%
⇒ 贴锚只在"a 与结算反号"那 19% 的天数里逐日全赢（80/0），总体全面劣于现状 ⇒ 退回影子 S4 +
`--asian-anchor` 开关，**默认数值一字不改**（docs/03 §35）。
其余维持：kd=0.4 / ku=1.0 / 阈值 2% / 跌侧 −10%（阈值→1.5%、kd→0.5 还在影子队列 #22）。

用例特意覆盖"影子对照"必须在备注里可见 —— 升档后第一个月要能逐日 A/B 出 35% 与 20% 的差。
跑法：python3 scripts/test_asian_rule.py
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import daily  # noqa: E402

FAIL = []
TODAY = daily.dt.datetime.now(daily.dt.UTC).strftime("%Y-%m-%d")
ANCHOR, ADATE = 104.72, "2026-10-09"


def shadow(**kw):
    """把当日建议写进临时文件并让 apply_asian_rule 读它（**不碰实盘那个 asian_shadow.json**）。"""
    body = {"utc_day": TODAY, "anchor_date": ADATE, "a": 0.0, "asian": 107.20}
    body.update(kw)
    fd, path = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    json.dump(body, open(path, "w"))
    daily.ASIAN_SHADOW = path
    return path


def check(name, cond, detail=""):
    print("  %s %s%s" % ("✓" if cond else "✗", name, "" if cond else "  ← " + detail))
    if not cond:
        FAIL.append(name)


def near(a, b):
    return abs(a - b) < 1e-9


cfg = {}
p = shadow(a=0.025)
pred, pos, note = daily.apply_asian_rule(cfg, ANCHOR, 999.0, 0.01, ADATE)
check("跳涨用电子盘价", near(pred, 107.20), str(pred))
check("跳涨仓位=满档 35%", near(pos, 0.35), "%+.4f" % pos)
check("备注写明升档依据", "满档" in note and "§26" in note, note)
check("备注保留半档影子对照（可 A/B）", "半档 20%" in note, note)

p = shadow(a=-0.030)
pred, pos, note = daily.apply_asian_rule(cfg, ANCHOR, 999.0, 0.01, ADATE)
check("跳跌仍按 kd=0.4（未动）", near(pred, ANCHOR * (1 + 0.4 * -0.030)), "%.4f" % pred)
check("跳跌仓位维持 −10%", near(pos, -0.10), "%+.4f" % pos)

for a, off in ((0.015, 1.0), (-0.015, 0.4), (0.0005, 1.0), (-0.0199, 0.4)):
    p = shadow(a=a)
    pred, pos, note = daily.apply_asian_rule(cfg, ANCHOR, 999.0, 0.01, ADATE)
    check("默认仍=折价：常规日 a=%+.2f%% 偏移 ku/kd 不变" % (a * 100),
          near(pred, ANCHOR * (1 + off * a)) and near(pos, 0.01), "%.4f/%+.4f" % (pred, pos))
p = shadow(a=0.0)
pred, pos, note = daily.apply_asian_rule(cfg, ANCHOR, 999.0, 0.01, ADATE)
check("a=0（电子盘与锚逐分相同）⇒ 折价后仍是锚 ⇒ ±0.01 微移交给 w_fix 按仓符号给",
      near(pred, ANCHOR) and near(pos, 0.01), "%.4f" % pred)

cfgB = {"asian_anchor": True}
for a, side in ((0.015, 1), (-0.015, -1), (-0.0199, -1), (0.004, 1)):
    p = shadow(a=a)
    pred, pos, note = daily.apply_asian_rule(cfgB, ANCHOR, 999.0, 0.01, ADATE)
    check("--asian-anchor（B 档）a=%+.2f%% ⇒ 贴锚 %+.2f" % (a * 100, 0.01 * side),
          near(pred, ANCHOR + 0.01 * side) and near(pos, 0.01), "%.4f/%+.4f" % (pred, pos))
    check("  ……备注里必须认得出这是影子档不是默认", "影子档 B" in note, note)
p = shadow(a=0.025)
pred, pos, note = daily.apply_asian_rule(cfgB, ANCHOR, 999.0, 0.01, ADATE)
check("B 档不得动跳涨日（仍取电子盘价、仍满档 35%）",
      near(pred, 107.20) and near(pos, 0.35), "%.4f/%+.4f" % (pred, pos))
p = shadow(a=-0.030)
pred, pos, note = daily.apply_asian_rule(cfgB, ANCHOR, 999.0, 0.01, ADATE)
check("B 档不得动跳跌日（仍 kd=0.4 折价、仓 −10%）",
      near(pred, ANCHOR * (1 + 0.4 * -0.030)) and near(pos, -0.10), "%.4f/%+.4f" % (pred, pos))

p = shadow(a=0.025, anchor_date="2026-10-08")
pred, pos, note = daily.apply_asian_rule(cfg, ANCHOR, 999.0, 0.01, "2026-10-09")
check("锚日不新鲜 → 原样保留模型值", near(pred, 999.0) and near(pos, 0.01) and "不新鲜" in note, note)
os.remove(p)
daily.ASIAN_SHADOW = "/nonexistent/asian_shadow.json"
pred, pos, note = daily.apply_asian_rule(cfg, ANCHOR, 999.0, 0.01, ADATE)
check("无建议文件 → 原样保留模型值", near(pred, 999.0) and near(pos, 0.01) and "无建议文件" in note, note)

pred2, pos2, wnote = daily.w_fix(107.20, 0.35, ANCHOR)
check("满档不引入 W 风险（价>锚且仓同号 ⇒ 不动）",
      near(pred2, 107.20) and near(pos2, 0.35) and wnote is None, str(wnote))
fl_p, fl_q, fl_note = daily.w_fix(ANCHOR - 0.01, 0.02, ANCHOR)
check("贴锚那 0.01 分钱仍会触发 W 翻向 ⇒ B 档只动价格、方向照旧跟电子盘同号",
      near(fl_p, ANCHOR - 0.01) and near(fl_q, -0.02) and "W 翻向" in fl_note,
      "%.4f/%+.4f %s" % (fl_p, fl_q, fl_note))

# ---- ⑦ asian_check.py 的取数路径（10/13 用户"接"之后才有的兜底，此前该脚本**零回归覆盖**）----
# 老逻辑只筛"当次 HTTP 抓到的 bar" ⇒ 抓取成功但正文缺今天早上的小时线时，它打印"无小时线 → 无建议"
# 就下班（10/13 12:36 实测撞到，同一时刻本地缓存里已有 7 条）。后果在数值上：
# daily.py 的新鲜度门会把电子盘层**整体跳过** ⇒ 跳涨档 +35%/跳跌 −10% 那天不生效。
import contextlib, io, shutil  # noqa: E402
import asian_check as ac       # noqa: E402


def run_ac(fetch, cache_bars, anchor_bar=None):
    tmp = tempfile.mkdtemp()
    raw = os.path.join(tmp, "raw")
    os.makedirs(raw)
    with open(os.path.join(raw, "BZ_F_daily_max.csv"), "w") as f:
        f.write("Date,Close\n%s,%.4f\n" % (ADATE, ANCHOR))
    if cache_bars is not None:
        json.dump(cache_bars, open(os.path.join(raw, "bz_hourly_cache.json"), "w"))
    # 回落路径的合约核对（§69 第二道锁）要用**当次抓取**的锚点日小时线：默认给一根贴锚的。
    fresh = dict(fetch)
    fresh.setdefault("%s 23:00" % ADATE, ANCHOR if anchor_bar is None else anchor_bar)
    out = os.path.join(tmp, "shadow.json")
    old = (ac.RAW, ac.OUT, ac.fetch_hourly, ac.fetch_cnbc_live)
    ac.RAW, ac.OUT, ac.fetch_hourly = raw, out, (lambda: dict(fresh))
    # run_ac 测的是"CNBC 不可用 → 退回 Yahoo 小时线"路径：不 stub fetch_cnbc_live 会让
    # ac.main() 真的去拉 CNBC 行情（联网 + 断言依赖实时报价，见 run_ac_src 的同名注释）。
    ac.fetch_cnbc_live = lambda *a, **k: None
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            rc = ac.main()
        data = json.load(open(out)) if os.path.exists(out) else None
        return rc, data, buf.getvalue()
    finally:
        ac.RAW, ac.OUT, ac.fetch_hourly, ac.fetch_cnbc_live = old
        shutil.rmtree(tmp, ignore_errors=True)


rc, d, msg = run_ac({}, {"%s 03:00" % TODAY: 103.0})
check("抓取正文缺今晨小时线 + 缓存有 ⇒ 仍出建议（这就是那条兜底）",
      rc == 0 and near(d["a"], 103.0 / ANCHOR - 1), "%s %s" % (rc, d))
check("用缓存时**必须说出来**（不静悄悄换数据源）", "本地缓存" in msg, msg.strip()[:80])
rc2, d2, _ = run_ac({}, {})
check("抓取与缓存都没有 ⇒ 照旧无建议、不写建议文件", rc2 == 1 and d2 is None, "%s %s" % (rc2, d2))
rc3, d3, m3 = run_ac({"%s 03:00" % TODAY: 102.0}, {"%s 03:00" % TODAY: 103.0})
check("同一根 bar：当次抓取的新鲜值**优先于**缓存", rc3 == 0 and near(d3["a"], 102.0 / ANCHOR - 1),
      "%s %s" % (rc3, d3))
check("新鲜值在场时不得打缓存警告（防误报）", "本地缓存" not in m3, m3.strip()[:80])
rc4, d4, _ = run_ac({}, {"%s 03:00" % TODAY: 103.0, "%s 04:00" % TODAY: 200.0,
                         "%s 05:19" % TODAY: 300.0})
check("北京 12:00 之后的桶（UTC 04 起）一律不用 ⇒ 无前瞻",
      rc4 == 0 and near(d4["asian"], 103.0), "%s %s" % (rc4, d4))
_y = (daily.dt.datetime.now(daily.dt.UTC) - daily.dt.timedelta(days=1)).strftime("%Y-%m-%d")
rc5, d5, _ = run_ac({}, {"%s 03:00" % _y: 90.0})
check("昨天的缓存不得冒充今天的建议", rc5 == 1 and d5 is None, "%s %s" % (rc5, d5))

# §69 第二道锁：CNBC 不可用时退回 Yahoo，但退回前必须证明小时线与锚点同一张合约。
ra, da, ma = run_ac({}, {"%s 03:00" % TODAY: 103.0}, anchor_bar=100.0)
check("回落 Yahoo 前必须核对合约：锚点日小时线装不下锚点 ⇒ 宁可不出建议",
      ra == 1 and da is None and "疑似已换月" in ma, "%s %s" % (ra, ma.strip()[:100]))
ok, why = ac._hourly_in_anchor_contract({"1786345200": ANCHOR}, TODAY, ADATE, ANCHOR)
check("缓存里的 epoch 秒坏键不得冒充锚点日小时线（值恰好=锚点也必须拒绝）",
      not ok and "无法核对" in why, why)

# ---- ⑧ 锚点必须认"日期最大"的那一行（10/14 早晨的真故障：Yahoo 日线比 CNBC 晚一天发布）----
# 旧写法"Yahoo 文件在就用它的末行" ⇒ 今晨锚点停在 10-12、a 算成 +0.33%（真值 +1.24%），
# 且 daily.py 的新鲜度门因"建议锚点日 ≠ 卡片锚点日"把**整个电子盘层跳过** ⇒ 卡片悄悄退回模型链。
ADATE2 = "2026-10-13"          # CNBC 已落定的锚点日
ANCHOR2 = 105.69


def run_ac_src(yahoo_date, yahoo_px, cnbc_date, cnbc_px, five_date=None, five_px=0.0,
               live=None, cache_bar=True, argv=None, bar_date=None, anchor_bar=None):
    tmp = tempfile.mkdtemp()
    raw = os.path.join(tmp, "raw")
    os.makedirs(raw)
    if yahoo_date:
        with open(os.path.join(raw, "BZ_F_daily_max.csv"), "w") as f:
            f.write("Date,Close\n%s,%.4f\n" % (yahoo_date, yahoo_px))
    if five_date:
        with open(os.path.join(raw, "BZ_F_daily_5d.csv"), "w") as f:
            f.write("Date,Close\n%s,%.4f\n" % (five_date, five_px))
    if cnbc_date:
        with open(os.path.join(raw, "brent_daily_cnbc.csv"), "w") as f:
            f.write("Date,Close\n%s,%.4f\n" % (cnbc_date, cnbc_px))
    if cache_bar:
        json.dump({"%s 03:00" % TODAY: 107.0},
                  open(os.path.join(raw, "bz_hourly_cache.json"), "w"))
    # 回落路径的合约核对要用**当次抓取**的锚点日小时线：按 latest_anchor 的规则取有效锚点并贴一根。
    best = None
    for d, px in ((five_date, five_px), (yahoo_date, yahoo_px), (cnbc_date, cnbc_px)):
        if d and (best is None or d > best[0]):
            best = (d, px)
    bd = bar_date or (best[0] if best else None)
    bv = anchor_bar if anchor_bar is not None else (best[1] if best else None)
    fresh = {"%s 23:00" % bd: bv} if bd else {}
    out = os.path.join(tmp, "shadow.json")
    old = (ac.RAW, ac.OUT, ac.fetch_hourly, ac.fetch_cnbc_live)
    ac.RAW, ac.OUT, ac.fetch_hourly = raw, out, (lambda: dict(fresh))
    ac.fetch_cnbc_live = lambda *a, **k: live
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            rc = ac.main(argv)
        return rc, (json.load(open(out)) if os.path.exists(out) else None), buf.getvalue()
    finally:
        ac.RAW, ac.OUT, ac.fetch_hourly, ac.fetch_cnbc_live = old
        shutil.rmtree(tmp, ignore_errors=True)


r1, d1, m1 = run_ac_src(ADATE, ANCHOR, ADATE2, ANCHOR2)
check("Yahoo 落后一天 ⇒ 锚点必须取 CNBC 更新的日期（反证：删掉这条修复就退回 10-12）",
      r1 == 0 and d1 and d1["anchor_date"] == ADATE2 and near(d1["anchor"], ANCHOR2), "%s %s" % (r1, d1))
check("锚点日更新后 a 必须跟着变（今晨 107.00：+0.33% ⇒ +1.24%）",
      d1 and near(d1["a"], 107.0 / ANCHOR2 - 1) and d1["a"] > 0.01, str(d1))
check("换了应急锚点**必须说出来**（不许静悄悄换源）", "锚点取自" in m1, m1.strip()[:90])
r2, d2, m2 = run_ac_src(ADATE2, ANCHOR2, ADATE2, 999.0)
check("同一天两源都在 ⇒ Yahoo 优先（它的落定时刻实测过，CNBC 没有）",
      r2 == 0 and near(d2["anchor"], ANCHOR2) and "锚点取自" not in m2, "%s %s" % (r2, d2))
r3, d3, _ = run_ac_src(None, 0, ADATE2, ANCHOR2)
check("Yahoo 文件缺席（只有应急源）⇒ 仍能出建议，锚点 = 应急源",
      r3 == 0 and d3["anchor_date"] == ADATE2, "%s %s" % (r3, d3))

# 10/29 实测故障：流水线里 asian_check 跑在 daily.py 的 refresh 之前，`BZ_F_daily_max.csv`
# 还停在 10/27，而第一行 `fetch_yahoo --range=5d` 已把 10/28 写进 5d 文件 ⇒ 旧写法拿旧锚点
# 算 a、再被 daily.py 的新鲜度门判"锚点日≠卡片锚点日"⇒ 电子盘层整层跳过（10/29 实测；
# 那次的 a 本身还是换月污染，见 ⑪）。
r4, d4, m4 = run_ac_src(ADATE, ANCHOR, ADATE, 999.0, five_date=ADATE2, five_px=ANCHOR2)
check("max 停在旧日、5d 已有新日 ⇒ 锚点必须取 5d（反证：删掉这条修复就退回旧锚点）",
      r4 == 0 and d4 and d4["anchor_date"] == ADATE2 and near(d4["anchor"], ANCHOR2), "%s %s" % (r4, d4))
check("5d 仍是 Yahoo ⇒ 不许误报'锚点取自应急源'", "锚点取自" not in m4, m4.strip()[:90])

# ---- ⑪ 10/29 换月污染：Yahoo 小时线提前换到 Jan27，必须用**合约级**报价 ----
# 10/23 起 BZ=F 小时线已是 Jan27（10/28 区间 109.82–112.41 ≡ Jan27 官方 109.62–112.61），
# 日线仍停在 Dec26 ⇒ a=−4.36% 里混进 −3.19% 的换月缺口（真值 −1.08%）；10/26、10/28 的"跳跌"同型。
LIVE_OK = {"name": "ICE Brent Crude (Dec'26)", "last": 104.10, "prev": ANCHOR2,
           "expiry": "2026-10-30", "at": TODAY + "T03:30:00+0000"}
r5, d5, m5 = run_ac_src(ADATE2, ANCHOR2, ADATE2, 999.0, live=LIVE_OK)
check("CNBC 明示合约且前结算=锚点 ⇒ 采用它的价（Yahoo 换月也不受影响）",
      r5 == 0 and d5 and near(d5["a"], 104.10 / ANCHOR2 - 1) and "cnbc:" in str(d5.get("src")),
      "%s %s" % (r5, d5))
LIVE_OTHER = dict(LIVE_OK, prev=101.25, name="ICE Brent Crude (Jan'27)")
r6, d6, m6 = run_ac_src(ADATE2, ANCHOR2, ADATE2, 999.0, live=LIVE_OTHER)
check("CNBC 报的是另一个合约（前结算≠锚点）⇒ 必须退回 Yahoo 并说明",
      r6 == 0 and d6 and near(d6["a"], 107.0 / ANCHOR2 - 1) and "不同合约" in m6, "%s %s" % (r6, m6[:90]))
LIVE_LATE = dict(LIVE_OK, at=TODAY + "T04:30:00+0000")
r7, d7, m7 = run_ac_src(ADATE2, ANCHOR2, ADATE2, 999.0, live=LIVE_LATE)
check("报价晚于 04:00 UTC ⇒ 不许采用（防前瞻），退回 Yahoo",
      r7 == 0 and d7 and near(d7["a"], 107.0 / ANCHOR2 - 1) and "窗口" in m7, "%s %s" % (r7, m7[:90]))

# 跨合约卡（首次真实使用是 11/2）：目标已是 Jan27，锚点必须换成 Jan27 的 10/30 结算。
# 10/29 晚用 @LCO.2 实测过端点：Jan'27 last=110.23、previous_day_closing=111.64（= 10/28 官方 Jan27 结算）
# ⇒ 只要把合约指向次月、锚点用命令行覆盖成 Jan27 的结算，同一条对齐规则照旧成立。
LIVE_JAN = {"name": "ICE Brent Crude (Jan'27)", "last": 110.23, "prev": 111.64,
            "expiry": "2026-11-30", "at": TODAY + "T03:30:00+0000"}
r8, d8, m8 = run_ac_src(ADATE2, ANCHOR2, ADATE2, 999.0, live=LIVE_JAN,
                        argv=["--symbol", "@LCO.2", "--anchor-date", "2026-10-29",
                              "--anchor", "111.64"])
check("跨合约卡：--anchor 覆盖锚点 + --symbol @LCO.2 ⇒ 用 Jan'27 自己的前结算核对",
      r8 == 0 and d8 and d8["anchor_date"] == "2026-10-29" and near(d8["anchor"], 111.64)
      and near(d8["a"], 110.23 / 111.64 - 1) and "cnbc:" in str(d8.get("src")),
      "%s %s" % (r8, d8))
r9, d9, m9 = run_ac_src(ADATE2, ANCHOR2, ADATE2, 999.0, live=LIVE_JAN)
check("反证：不给 --anchor（仍拿 Dec26 锚点对 Jan'27 报价）⇒ 必须判不同合约、退回 Yahoo",
      r9 == 0 and d9 and near(d9["a"], 107.0 / ANCHOR2 - 1) and "不同合约" in m9, "%s %s" % (r9, m9[:90]))

# 跨合约 + CNBC 挂掉：Yahoo 回落路径的合约核对必须换成 Jan'27 的尺子（锚点覆盖到哪，尺子跟到哪）。
r10, d10, m10 = run_ac_src(ADATE2, ANCHOR2, ADATE2, 999.0, live=None,
                           argv=["--symbol", "@LCO.2", "--anchor-date", "2026-10-29",
                                 "--anchor", "111.64"],
                           bar_date="2026-10-29", anchor_bar=111.00)
check("跨合约 + CNBC 挂：Jan'27 小时线（末根 111.00）配 Jan'27 锚点 ⇒ 允许回落",
      r10 == 0 and d10 and d10["anchor_date"] == "2026-10-29"
      and near(d10["a"], 107.0 / 111.64 - 1), "%s %s" % (r10, d10))
r11, d11, m11 = run_ac_src(ADATE2, ANCHOR2, ADATE2, 999.0, live=None,
                           argv=["--symbol", "@LCO.2", "--anchor-date", "2026-10-29",
                                 "--anchor", "111.64"],
                           bar_date="2026-10-29", anchor_bar=105.00)
check("跨合约 + CNBC 挂：拿 Dec26 小时线（105.00）配 Jan'27 锚点 ⇒ 拒绝出建议",
      r11 == 1 and d11 is None and "疑似已换月" in m11, "%s %s" % (r11, m11.strip()[:100]))

# ---- ⑨ 新鲜度告警的参照系（docs/03 §39 顺手清掉的两处：假告警 + 本地无文件时直接崩）----
# 旧写法拿"**今天**"当参照：交易所凌晨本来就不会给出当天的结算 bar，于是连着几天打印
# "本地序列仍止于 <锚点日> → 信号过期，等价 lag>0"，而那天恰恰是 lag=0 ⇒ 天天喊狼，真 lag>0 时没人信。
# 参照系改成 anchor.latest_settled_date()（= 最后一根**确定已结算**的 bar）。**只改告警文字，不碰任何数值。**
import subprocess as _sp           # noqa: E402
import types as _tp                # noqa: E402
import datetime as _pydt           # noqa: E402
WED, SAT = _pydt.date(2026, 10, 14), _pydt.date(2026, 10, 17)


def run_refresh(local, lsd, today, fetch_rc=0):
    calls = []

    def fake_run(cmd, *a, **k):
        calls.append(cmd)
        return _tp.SimpleNamespace(returncode=fetch_rc, stdout="", stderr="网络挂了" if fetch_rc else "")

    def fake_local():
        return ({d: 100.0 for d in local}, {}) if local else ({}, {})

    old = (daily.anchor.local_series, daily.anchor.latest_settled_date, daily.dt, _sp.run,
           daily._ice_fill)
    daily.anchor.local_series = fake_local
    daily.anchor.latest_settled_date = lambda now=None: lsd
    daily.dt = _tp.SimpleNamespace(date=_tp.SimpleNamespace(today=lambda: today))
    _sp.run = fake_run
    # 11/05：refresh 现在第一步就跑官方补洞（`_ice_fill` → 子进程）。补洞的行为与接线形状由
    # `test_fill_series` 第 ①–⑬ 条钉；这一套只测"新鲜度判断 + 网络礼貌"，所以把补洞 stub 成
    # 无事发生——否则每次跑回归都会真的动 `data/raw/BZ_F_daily_max.csv`。
    daily._ice_fill = lambda: []
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            return daily.refresh_local_series(), calls
    finally:
        (daily.anchor.local_series, daily.anchor.latest_settled_date, daily.dt, _sp.run,
         daily._ice_fill) = old


def rtxt(msg):
    """11/05 起 refresh 返回**字符串列表**（补洞留痕与新鲜度告警分开，不再拼成一句）。"""
    return " | ".join(msg or [])


msg, got = run_refresh(["2026-10-13"], "2026-10-13", WED)
check("末根 bar == 最后一根已结算 bar（lag=0）⇒ 不许再报「信号过期」，也不许多抓一次",
      rtxt(msg) == "" and got == [], "%r %s" % (msg, got))
msg2, got2 = run_refresh(["2026-10-10"], "2026-10-13", WED)
check("真的落后三天 ⇒ 必须抓、且告警写清「落后于哪一天」（真 lag>0 仍要喊得出）",
      len(got2) == 1 and "落后于最后一根已结算 bar 2026-10-13" in rtxt(msg2)
      and "lag>0" in rtxt(msg2), rtxt(msg2))
msg3, _ = run_refresh([], "2026-10-13", WED)
check("本地日线文件整个缺失 ⇒ 不许 ValueError 把当天那次运行砸掉（旧写法 max({}) 直接崩）",
      rtxt(msg3) != "" and "本地无日线文件" in rtxt(msg3), rtxt(msg3))
msg4, got4 = run_refresh(["2026-10-10"], "2026-10-13", SAT)
check("周六 ⇒ 不抓也不告警（交易所闭市）", rtxt(msg4) == "" and got4 == [], "%r %s" % (msg4, got4))
msg5, _ = run_refresh(["2026-10-10"], "2026-10-13", WED, fetch_rc=1)
check("抓取失败 + 确实落后 ⇒ 告警必须带上失败原因（不许静悄悄交一张过期卡）",
      "增量抓取失败" in rtxt(msg5) and "网络挂了" in rtxt(msg5), rtxt(msg5))

# ---- ⑩ 10/15 第二次拍板：跳涨档跟着 cap 走（jp 0.35→0.40，只动 aggr 档）----
# §44⑥ 那个别扭（cap 抬到 0.40 后，跳涨日强制 35% 反而**小于**平静日的 40%）由用户拍板改成 0.40。
# 这条改动**只允许进 aggr 档的 extra**，price 档必须仍然是代码默认的 0.35 —— 下面第 3 项就是守这个。
cfg_ag = daily.load_profile("aggr")
p = shadow(a=0.025)
pred, pos, note = daily.apply_asian_rule(cfg_ag, ANCHOR, 999.0, 0.01, ADATE)
check("aggr 档跳涨 ⇒ 满档 40%（不再是 35%）", near(pos, 0.40), "%+.4f" % pos)
check("aggr 档 jp 必须等于该档 cap（结构上不可能再出现跳涨日小于平时）",
      near(cfg_ag.get("asian_jump_pos"), cfg_ag["cap"]), "%s vs %s" % (cfg_ag.get("asian_jump_pos"), cfg_ag["cap"]))
cfg_pr = daily.load_profile("price")
check("price 档未被牵连（仍走代码默认 0.35）", "asian_jump_pos" not in cfg_pr, str(sorted(cfg_pr)))
pred, pos, note = daily.apply_asian_rule(cfg_pr, ANCHOR, 999.0, 0.01, ADATE)
check("反证：空 cfg / price cfg 跳涨仍是 35%", near(pos, 0.35), "%+.4f" % pos)
p = shadow(a=-0.030)
pred, pos, note = daily.apply_asian_rule(cfg_ag, ANCHOR, 999.0, 0.01, ADATE)
check("跳跌档 −10% 不随 cap 放大（跌侧证据只支持小仓，§26）", near(pos, -0.10), "%+.4f" % pos)
for nm in ("stability", "strategy", "flat"):
    check("%s 档也不许带 jp extra" % nm, "asian_jump_pos" not in daily.load_profile(nm), nm)

print("\n%s（%d 项失败）" % ("ALL PASS" if not FAIL else "FAIL: " + " / ".join(FAIL), len(FAIL)))
sys.exit(1 if FAIL else 0)
