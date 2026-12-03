#!/usr/bin/env python3
"""只读实验：今天(2026-11-05)改参数能改出什么数 —— 以及为什么无法判定哪个「更优」。

不动任何现有文件；只用 daily.py 的原函数在内存里跑各参数变体。
复现：python3 audit_out/param_sensitivity.py
"""
import datetime as dt
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import daily          # noqa: E402
import pitlib         # noqa: E402

ANCHOR = 94.62
ANCHOR_DATE = "2026-11-04"
PREV_POS = -0.1                 # 11/04 实交仓
cfg0 = dict(daily.load_profile("aggr"))
D = pitlib.load()               # 当前主序列（含补好的 11/04）

print("基线 cfg: k=%s eps=%s cap=%s hyst=%s minpos=%s voltgt=%s kd=%s" % (
    cfg0["k"], cfg0["eps"], cfg0["cap"], cfg0["hyst"], cfg0["minpos"],
    cfg0["voltgt"], cfg0.get("asian_kd", 0.4)))
print("电子盘 a = -0.00909 (asian_shadow.json, 03:26 UTC，未落定)")
print()


def card(over):
    cfg = dict(cfg0)
    cfg["asian_live"] = True
    cfg.update(over)
    pred, chg, label, pos, sv, sig, _ = daily.predict(
        D, cfg, ANCHOR, ANCHOR_DATE, prev_pos=PREV_POS)
    if cfg.get("asian_live"):           # 与 run_day 的开关一致；关掉后模型价才不被电子盘层覆盖
        p2, pos2, amsg = daily.apply_asian_rule(cfg, ANCHOR, pred, pos, ANCHOR_DATE)
    else:
        p2, pos2 = pred, pos
    p3, pos3, wmsg = daily.w_fix(p2, pos2, ANCHOR, cfg["cap"], cfg["minpos"])
    c = p3 / ANCHOR - 1
    lab = 1 if c > cfg["eps"] else (-1 if c < -cfg["eps"] else 0)
    return p3, lab, pos3


variants = [
    ("基线 aggr（现在交的）", {}),
    ("cap 0.4→0.9（想脱离地板）", {"cap": 0.9}),
    ("minpos 0.1→0.2", {"minpos": 0.2}),
    ("minpos 0.1→0.05", {"minpos": 0.05}),
    ("kd 0.4→0.5（影子队列#22）", {"asian_kd": 0.5}),
    ("ku/kd→1.0/1.0（全采信电子盘）", {"asian_ku": 1.0, "asian_kd": 1.0}),
    ("eps 1%→0.3%（想让方向翻跌）", {"eps": 0.003}),
    ("k 0→0.5（想让 s 进价格）", {"k": 0.5}),
    ("关电子盘层 + k=0.5", {"asian_live": False, "k": 0.5}),
    ("asian_anchor B方案（贴锚±0.01）", {"asian_anchor": True}),
]

print("%-34s %10s %6s %8s   %s" % ("参数变体", "价", "方向", "仓", "vs 基线"))
print("-" * 78)
base = card({})
for name, over in variants:
    p, lab, w = card(over)
    diff = "相同" if (abs(p - base[0]) < 1e-9 and lab == base[1] and abs(w - base[2]) < 1e-9) \
        else "价%+.3f / 仓%+.3f" % (p - base[0], w - base[2])
    print("%-34s %10.3f %6s %+8.3f   %s" % (
        name, p, {1: "涨", 0: "平", -1: "跌"}[lab], w, diff))

print()
print("判定优劣所需的东西：11/05 的官方结算（Jan27 settle），在 B_2026_11_05.pdf 里，")
print("按前几份日报的落盘时刻是明天 10:00–11:20 才到 ⇒ 今天此刻**不存在**任何可比真值。")
print("⇒ 上表每一行都是「另一个函数映射」，没有一行能被证明更接近真值。")
print()
print("地板的量化：|cap·tanh(0.5s)| = |0.4·tanh(0.5·(-0.2193))| = %.4f < minpos=0.1" %
      abs(0.4 * __import__("math").tanh(0.5 * -0.2192815541750137)))
print("要让 cap 把仓位推出地板：cap ≥ %.3f（0.4 的 %.1f 倍）" %
      (0.1 / abs(__import__("math").tanh(0.5 * -0.2192815541750137)),
       0.1 / abs(__import__("math").tanh(0.5 * -0.2192815541750137)) / 0.4))
