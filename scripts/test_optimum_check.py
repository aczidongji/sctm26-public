#!/usr/bin/env python3
"""test_optimum_check.py：守 10/12 中午栽过的那一类错——**检验器的零分布**。

第一版 `perm_p` 从"被检子集自己"抽样 ⇒ 零假设就是观测结果本身，p 恒 ≈0.5，
足以把显著的格子判成不显著（也可能反过来）。这几条用例就是为了让它不可能再悄悄回来。

跑法：python3 scripts/test_optimum_check.py
"""
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import optimum_check as oc  # noqa: E402

FAIL = []


def check(name, cond, detail=""):
    print("  %s %s%s" % ("✓" if cond else "✗", name, ("：%s" % detail) if detail and not cond else ""))
    if not cond:
        FAIL.append(name)


# 1) 随机子集不该被判显著（零分布若取自子集自己，这条会以 p≈0.5 通过，但第 2 条会挂）
rng = random.Random(7)
pool = [rng.choice([-1, -1, 0, 1]) for _ in range(200)]          # 基率 跌0.5/平0.25/涨0.25
sub = [{"ret": rng.choice([-1, -1, 0, 1]) * 0.02} for _ in range(40)]
p_rand = oc.perm_p(sub, -1, pool, reps=2000)
check("随机子集 ⇒ p 不显著", p_rand > 0.01, "p=%.4f" % p_rand)

# 2) 同分布但**明显偏离基率**的子集必须被判显著（旧实现这里会给 p≈0.5，就是这条抓住了它）
rigged = [{"ret": -0.02} for _ in range(34)] + [{"ret": 0.0} for _ in range(6)]
p_rig = oc.perm_p(rigged, -1, pool, reps=2000)
check("34/40 归跌 vs 基率50% ⇒ p 显著", p_rig < 0.001, "p=%.4f" % p_rig)

# 3) 零分布取自子集自己时必须会被识破：直接调旧口径（pool=sub）应当**不**显著
p_self = oc.perm_p(rigged, -1, [oc.cls(x["ret"]) for x in rigged], reps=2000)
check("拿子集自己当零分布 ⇒ 检验失效(被本用例识破)", p_self > 0.4, "p=%.4f" % p_self)

# 4) neighbors(before=) 绝不含未来日子（PIT 的地基）
sigs = [{"date": "2026-01-%02d" % (i + 1), "a": 0.001 * i, "ret": 0.0} for i in range(30)]
nb = oc.neighbors(sigs, 0.02, 10, before="2026-01-11")
check("PIT 近邻只用过去", all(x["date"] < "2026-01-11" for x in nb) and len(nb) == 10,
      "n=%d max=%s" % (len(nb), max(x["date"] for x in nb)))
check("exclude_date 排除自己", all(x["date"] != "2026-01-05"
                                   for x in oc.neighbors(sigs, 0.004, 5, exclude_date="2026-01-05")))

# 5) frozen_dev 必须与 daily.apply_asian_rule 的三分支一致（否则重放对比的是别的规则）
check("跳涨 dev=a", abs(oc.frozen_dev(0.03) - 0.03) < 1e-12)
check("跳跌 dev=0.4a", abs(oc.frozen_dev(-0.03) + 0.012) < 1e-12)
check("常规跌 dev=0.4a", abs(oc.frozen_dev(-0.0138) + 0.00552) < 1e-9)
check("常规涨 dev=1.0a", abs(oc.frozen_dev(0.0117) - 0.0117) < 1e-12)
# 5b) anchor_dev = 贴锚 B 档（10/13 拍板又退回影子），必须与 daily 的 --asian-anchor 分支一致
check("B 常规跌 ⇒ −0.01/anchor", abs(oc.anchor_dev(-0.0138) + 0.01 / 104.0) < 1e-12)
check("B 常规涨 ⇒ +0.01/anchor", abs(oc.anchor_dev(0.0117) - 0.01 / 104.0) < 1e-12)
check("B 的 a=0 ⇒ 0（守锚，±0.01 交给 w_fix）", oc.anchor_dev(0.0) == 0.0)
check("B 不改跳变日：与 frozen_dev 逐点相同",
      all(abs(oc.anchor_dev(x) - oc.frozen_dev(x)) < 1e-12
          for x in (0.025, 0.08, -0.021, -0.15)))
check("B 的贴锚档三分类必判平（|dev|≪1%）", oc.cls(oc.anchor_dev(0.019)) == 0)

# 5c) kgrid（§35④ 的"系数还有没有油水"扫描器）必须在合成样本上找回已知答案
import contextlib, io  # noqa: E402


def _syn(fn, hi=False):
    """合成样本。hi=True 时把 |a| 抬过 2% 门槛——replay() 要按"常规日/跳变日"分天区，
    全常规会让跳变日那段除零（那是测试脚手架的要求，不是被测代码的缺陷）。"""
    out = []
    n = 0
    for _rep in range(4):
        for i in range(1, 20):
            for sgn in (1, -1):
                a = sgn * i / (100.0 if hi else 1000.0)
                n += 1
                out.append({"date": "2026-01-%02d" % (n % 28 + 1), "a": a, "ret": fn(a),
                            "P": 100.0, "settle": 100.0 * (1 + fn(a))})
    return out


buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    best_per, now_per = oc.kgrid(_syn(lambda a: a))          # 完全延续 ⇒ 最优 k=1
check("kgrid：完全延续的合成样本 ⇒ 六格最优 k 全是 1.00", best_per == 0.0, "%.6f" % best_per)
check("  ……且现状(kd=0.4)在跌侧确有误差可省", now_per > best_per + 1e-9, "%.4f" % now_per)
check("  ……且样本里每格都够 15 天（不得走『太少跳过』分支）", "太少，跳过" not in buf.getvalue(),
      buf.getvalue().count("太少"))
with contextlib.redirect_stdout(io.StringIO()):
    best_flat, now_flat = oc.kgrid(_syn(lambda a: 0.0))      # 完全回归锚点 ⇒ 最优 k=0
check("kgrid：完全回归锚点 ⇒ 最优 k=0（MAE 归零），折价现状反而白错",
      best_flat == 0.0 and now_flat > 0, "%.4f/%.4f" % (best_flat, now_flat))

# 6b) `--replay --pit` 必须打印 **B vs F 的整体逐日配对**（10/13 那次误判的直接原因：
#     输出里只有"尾部 80/80"，没有整体计数 ⇒ 只看得到有利于被告的那半张表）
import re  # noqa: E402


def _pairline(sigs):
    b = io.StringIO()
    with contextlib.redirect_stdout(b):
        oc.replay(sigs)
    m = re.search(r"B vs F 逐日配对（仅常规日 n=(\d+)）：贴锚赢 (\d+) / 现状赢 (\d+)", b.getvalue())
    return (m.groups() if m else None), b.getvalue()


g_rev, txt_rev = _pairline(_syn(lambda a: -0.5 * a, hi=True))   # 结算恒与电子盘反号 ⇒ 贴锚该全赢
check("配对行存在（缺了就等于复检器对 B 又是瞎的）", g_rev is not None, txt_rev[-200:])
check("反号样本 ⇒ 贴锚赢满常规日", g_rev and int(g_rev[2]) == 0 and int(g_rev[1]) == int(g_rev[0]),
      str(g_rev))
g_cont, _ = _pairline(_syn(lambda a: a, hi=True))               # 完全延续 ⇒ 折价 F 该全赢
check("延续样本 ⇒ 现状赢满（配对方向不是硬编码成'B 输'）",
      g_cont and int(g_cont[1]) == 0 and int(g_cont[2]) == int(g_cont[0]), str(g_cont))
check("尾部证据行也照打（80/80 那句不许被整体计数顶掉）", "反号且" in txt_rev, txt_rev[-200:])

# 7) 入参护栏：单位打错 / 锚点不存在，都必须当场看得见（10/13 我把 −1.2% 打成 −0.012 跑了一轮）
a_, w_ = oc.norm_a(-1.20)
check("norm_a 百分数→小数", abs(a_ + 0.012) < 1e-12)
check("正常量级不给警告", w_ is None, str(w_))
a2, w2 = oc.norm_a(-0.0120)
check("看着像小数比例 ⇒ 必给警告", bool(w2) and "-1.20" in w2, str(w2))
check("警告不改数值（仍按字面解释）", abs(a2 + 0.00012) < 1e-12)
check("a=0（真平盘）不误报", oc.norm_a(0.0)[1] is None)
try:
    oc.norm_a(1200.0)
    check("|a|>20 直接拒绝", False, "没抛 SystemExit")
except SystemExit:
    check("|a|>20 直接拒绝", True)
DL = {"2026-10-09": 104.72, "2026-10-12": 106.65}
check("锚点命中 ⇒ 打日期", "2026-10-12" in oc.check_anchor(106.65, DL), oc.check_anchor(106.65, DL))
check("锚点不存在 ⇒ 当场告警", "⚠" in oc.check_anchor(99.99, DL), oc.check_anchor(99.99, DL))

# 6) 三分类边界：±1% 归平（官方口径）
check("eps 边界 −1% 归平", oc.cls(-0.01) == 0 and oc.cls(-0.0101) == -1)
check("mcnemar 对称 ⇒ p=1", abs(oc.mcnemar_p(4, 4) - 1.0) < 1e-9)
check("mcnemar 一边倒 ⇒ p 小", oc.mcnemar_p(1, 20) < 0.001)

# 8) 官方表的 sheet 路径归一化 + 「空检查不许报绿灯」（10/14 实测的第二个自家缺陷，docs/03 §40④）
#    10.8/10.9 两份的 Target 写成带前导斜杠的 `/xl/worksheets/sheet1.xml`，旧实现拼出 `xl/xl/...`
#    ⇒ rows() 静默返回 [] ⇒ 打印「本次文件不含该表」（假消息）⇒ 官方结算 vs BZ=F 的口径核对一直是 0 比对。
import io  # noqa: E402
import zipfile  # noqa: E402
import parse_settlement as ps  # noqa: E402

_buf = io.BytesIO()
with zipfile.ZipFile(_buf, "w") as _z:
    _z.writestr("xl/workbook.xml",
                 '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                 '<sheets><sheet name="01_每日提交" sheetId="1" r:id="rId1"/>'
                 '<sheet name="02_每日结算" sheetId="2" r:id="rId2"/></sheets></workbook>')
    _z.writestr("xl/_rels/workbook.xml.rels",
                 '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" Target="/xl/worksheets/sheet1.xml"/>'
                 '<Relationship Id="rId2" Target="worksheets/sheet2.xml"/></Relationships>')
    for _n in ("sheet1", "sheet2"):
        _z.writestr("xl/worksheets/%s.xml" % _n,
                     '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                     '<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>团队ID</t></is></c></row>'
                     '<row r="2"><c r="A2" t="inlineStr"><is><t>ID711504137</t></is></c></row></sheetData></worksheet>')
_zz = zipfile.ZipFile(io.BytesIO(_buf.getvalue()))
_sp = ps.sheet_paths(_zz)
check("Target 带前导斜杠 ⇒ 路径归一化到 zip 内真实存在的条目",
      len(_sp) == 2 and all(p in _zz.namelist() for p in _sp.values()), str(_sp))
check("Target 是相对路径 ⇒ 同样补上 xl/ 前缀", _sp.get("02_每日结算") == "xl/worksheets/sheet2.xml", str(_sp))
check("两张表都能读出行（旧实现在这里给 0 行）",
      len(ps.rows(_zz, _sp.get("01_每日提交"), [])) == 2 and len(ps.rows(_zz, _sp.get("02_每日结算"), [])) == 2)
check("表存在但 0 行 ⇒ 报「解析器缺陷」而不是「官方没发」",
      "!!" in ps._missing_msg(_zz, _sp, "02_每日结算", []) and "0 行" in ps._missing_msg(_zz, _sp, "02_每日结算", []),
      ps._missing_msg(_zz, _sp, "02_每日结算", []))
check("表真的没发 ⇒ 才允许说「不含这张表」",
      "不含" in ps._missing_msg(_zz, _sp, "99_不存在的表", []))
check("可比对天数=0 ⇒ 口径核对不许报「全部一致」",
      "全部一致" not in ps.settle_check_msg(0, 0) and "未核对" in ps.settle_check_msg(0, 0),
      ps.settle_check_msg(0, 0))
check("比对过且全对 ⇒ 才报全部一致", "全部一致 (6/6)" in ps.settle_check_msg(6, 0))
check("有不一致 ⇒ 必须带告警", "!!" in ps.settle_check_msg(3, 2))

print("\n%s" % ("ALL PASS（0 项失败）" if not FAIL else "失败 %d 项：%s" % (len(FAIL), FAIL)))
sys.exit(1 if FAIL else 0)
