#!/usr/bin/env python3
"""11/05 审计复现（只读现有文件；只在 audit_out/ 下新建产物，不改任何 data/ scripts/ 文件）。

验的是 qodercn 的「补洞」：
  A. 补进去的那根（2026-11-04 C=94.62）是否等于 ICE 官方 Jan27 settle；
  B. 补/不补 对 s、σ̂ 的影响，是否复现日志里的 +0.1182 → −0.2193；
  C. 补/不补 对**三个提交数字**（价/方向/仓）的影响 —— 逐位比对；
  D. 补洞脚本在真实数据上的实际行为（写一份 audit_out 下的副本，不碰 data/）。
"""
import csv
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
OUT = os.path.join(ROOT, "audit_out")

import anchor                      # noqa: E402
import pitlib                      # noqa: E402
import backtest_sweep as bs        # noqa: E402
import daily                       # noqa: E402
import parse_settlement as ps      # noqa: E402

SERIES = os.path.join(ROOT, "data", "raw", "BZ_F_daily_max.csv")
BAK = SERIES + ".bak-20261105-pre-ice"
ANCHOR_DATE = "2026-11-04"
ANCHOR_VAL = 94.62
PREV_POS = -0.1                    # 11/04 实交仓（submissions_log.csv 末行实交 -0.1）

print("=" * 78)
print("① 现值核对：补进去的那根 vs ICE 官方日报")
print("=" * 78)
with open(SERIES, newline="") as f:
    rows = list(csv.reader(f))
added = [r for r in rows[1:] if r[0] == ANCHOR_DATE]
print("  当前主序列 2026-11-04 行 :", added)
with open(BAK, newline="") as f:
    bak = list(csv.reader(f))
print("  .bak（补洞前）末行       :", bak[-1])
print("  .bak 是否有 11/04 行     :", any(r[0] == ANCHOR_DATE for r in bak[1:]))
print("  当前比 .bak 多几行       :", len(rows) - len(bak))
st = ps.ice_settles()
print("  ICE settle_long Jan27@11/04 结算 :", st.get((ANCHOR_DATE, "Jan27")))
print("  ICE settle_long Jan27@11/03 结算 :", st.get((ANCHOR_DATE, "Dec26")),
      "/ 11/03 Jan27:", ps.ice_settles().get(("2026-11-03", "Jan27")))
# 另外两个独立源
for p in ("data/raw/BZ_F_daily_5d.csv", "data/raw/brent_daily_cnbc.csv"):
    with open(os.path.join(ROOT, p), newline="") as f:
        rr = [r for r in csv.reader(f) if r and r[0] == ANCHOR_DATE]
    print("  %-34s 11/04 行 : %s" % (p, rr))


def make_variant(path, drop_last):
    """把主序列复制成 audit_out 下的变体；drop_last=True 则去掉 11/04 那根。"""
    with open(SERIES, newline="") as f:
        rr = list(csv.reader(f))
    if drop_last:
        rr = [r for r in rr if not (r and r[0] == ANCHOR_DATE)]
    with open(path, "w", newline="") as f:
        csv.writer(f).writerows(rr)


WITH = os.path.join(OUT, "series_with_1104.csv")
WITHOUT = os.path.join(OUT, "series_without_1104.csv")
make_variant(WITH, False)
make_variant(WITHOUT, True)

print()
print("=" * 78)
print("② 信号链（与 daily.predict 逐字同源）在补/不补两种序列上的读数")
print("=" * 78)
cfg = dict(daily.load_profile("aggr"))
cfg["asian_live"] = True
vp = cfg["vp"]
print("  cfg: k=%s eps=%s cap=%s hyst=%s minpos=%s voltgt=%s  vp=%s" % (
    cfg["k"], cfg["eps"], cfg["cap"], cfg["hyst"], cfg["minpos"], cfg["voltgt"], vp))

res = {}
for tag, path in (("补洞后(有 11/04)", WITH), ("补洞前(无 11/04)", WITHOUT)):
    D = pitlib.load(futures=path)     # 绝对路径：os.path.join(RAW, abs) 会直接采用绝对
    j = daily.anchor_index(D.fut, ANCHOR_DATE)
    prim = bs.build_primitives(D, [vp["series"]])
    s, cover = bs.make_signal(prim, vp, D.fut.n)
    sv = bs.shift(s, cfg["lag"])[j]
    sigma = prim["sigma"][j]
    print("  %-20s : last=%s  j=%s(%s)  s=%s  σ̂=%s  cover=%s" % (
        tag, D.fut.dates[-1], j, D.fut.dates[j], sv, sigma, cover))
    res[tag] = (D, sv, sigma)

print("  日志实测：09:59 卡 s=+0.11821696444077495 σ̂=0.03133422038296398")
print("           10:41 起 s=-0.21928155417501370 σ̂=0.03470332161907906")
print("  s 差 =", abs(res["补洞后(有 11/04)"][1] - res["补洞前(无 11/04)"][1]))

print()
print("=" * 78)
print("③ 三个提交数字（价/方向/仓）在补/不补两种序列上是否逐位相同")
print("=" * 78)
for tag, (D, sv, sigma) in res.items():
    pred, chg, label, pos, sv2, sig2, _ = daily.predict(
        D, cfg, ANCHOR_VAL, ANCHOR_DATE, prev_pos=PREV_POS)
    p2, pos2, amsg = daily.apply_asian_rule(cfg, ANCHOR_VAL, pred, pos, ANCHOR_DATE)
    p3, pos3, wmsg = daily.w_fix(p2, pos2, ANCHOR_VAL, cfg["cap"], cfg["minpos"])
    chg3 = p3 / ANCHOR_VAL - 1
    label3 = 1 if chg3 > cfg["eps"] else (-1 if chg3 < -cfg["eps"] else 0)
    print("  %-20s : 模型 pred=%.6f pos=%+.4f | 电子盘后 pred=%.6f pos=%+.4f | 终版 价=%.6f 方向=%s 仓=%+.4f"
          % (tag, pred, pos, p2, pos2, p3, {1: "涨", 0: "平", -1: "跌"}[label3], pos3))
    print("      amsg: %s" % amsg)
    print("      wmsg: %s" % wmsg)
    res[tag] = res[tag] + ((round(p3, 6), label3, round(pos3, 6)),)

a = res["补洞后(有 11/04)"][3]
b = res["补洞前(无 11/04)"][3]
print("  ⇒ 三个提交数字逐位相同 :", a == b, a, b)
print("  ⇒ 与 11/05 11:27 终版卡（94.41 / 平 / −10%%）一致 :",
      abs(a[0] - 94.41) < 0.005 and a[1] == 0 and abs(a[2] + 0.1) < 1e-9)

print()
print("=" * 78)
print("④ 辅助口径")
print("=" * 78)
print("  latest_settled_date() 此刻 =", anchor.latest_settled_date())
for d in ("2026-10-29", "2026-10-30", "2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05"):
    print("  target_contract(%s) = %s" % (d, ps.target_contract(d)))

print()
print("=" * 78)
print("⑤ 补洞脚本在真实数据上的行为（--check 只读；写操作只针对 audit_out 副本）")
print("=" * 78)
r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "fill_series_from_ice.py"),
                    "--check"], cwd=ROOT, capture_output=True, text=True)
print("  --check (真实主序列) rc=%s" % r.returncode)
for ln in r.stdout.strip().splitlines():
    print("   |", ln)
# 在去掉 11/04 的副本上真跑一次写入，看它补出什么
CP = os.path.join(OUT, "fill_replay_input.csv")
make_variant(CP, True)
r2 = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "fill_series_from_ice.py"),
                     "--series", CP], cwd=ROOT, capture_output=True, text=True)
print("  真跑（--series 指向 audit_out 副本，去掉 11/04 后）rc=%s" % r2.returncode)
for ln in r2.stdout.strip().splitlines():
    print("   |", ln)
with open(CP, newline="") as f:
    rr = [r for r in csv.reader(f) if r and r[0] == ANCHOR_DATE]
print("  副本补出的 11/04 行 :", rr)
print("  与当前生产序列那根相同 :", rr == added)
print("=" * 78)
