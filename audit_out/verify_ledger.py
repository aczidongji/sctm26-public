#!/usr/bin/env python3
"""11/05 审计：过往已有出数逻辑是否正确（只读，产物只在 audit_out/）。

对账逐条（都针对**有实交值**的行，即真正交出去的卡）：
  W1  W=1 条件：sign(实交价 − 锚) == sign(实交仓) 且 仓≠0
  W2  方向标签：label 与 chg_pct 在 ε=1% 下一致
  W3  仓位幅度：|仓| == minpos（历史 0.08→0.10 两档），符号随价
  W4  锚点合法性：有 ICE 日报覆盖的锚点日 ⇒ 锚 == 目标合约当日 settle
  W5  提交窗口/自检：review_pass 为真、窗口内、无 BLOCK/STALE 漏交
  W6  「提交仓位 = sign(电子盘 a) × minpos」对全部记分日是否成立（结构性事实复验）
  W7  11/05 台账行的列对齐（NaN/错位检查）
"""
import csv
import os
import sys
import math

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import parse_settlement as ps  # noqa: E402

SUB = os.path.join(ROOT, "data", "submissions_log.csv")
with open(SUB, newline="") as f:
    rd = csv.DictReader(f)
    hdr = rd.fieldnames
    rows = list(rd)

print("=" * 78)
print("台账 submissions_log.csv：%d 行，%d 列" % (len(rows), len(hdr)))
print("列：", hdr)
extra = [r for r in rows if None in r]
print("列数超出的行（DictReader 的 None 键）：", len(extra))
if extra:
    print("  例：", extra[-1].get("run_at"), {k: v for k, v in extra[-1].items() if k is None})

sub = [r for r in rows if (r.get("sub_price") or "").strip() and (r.get("sub_pos") or "").strip()]
print("有实交值的行：", len(sub), " 日期：", [r["anchor_date"] for r in sub])
print()

W1 = W2 = W3 = W4 = W5 = 0
bad1, bad2, bad3, bad4, bad5 = [], [], [], [], []
st = ps.ice_settles()
eps = 0.01
for r in sub:
    d = r["anchor_date"]
    a = float(r["anchor"])
    sp = float(r["sub_price"])
    spo = float(r["sub_pos"])
    chg = sp / a - 1.0
    label = int(float(r["label"]))
    # W1
    ok1 = spo != 0 and ((sp - a > 0) == (spo > 0))
    W1 += ok1
    if not ok1:
        bad1.append((d, a, sp, spo))
    # W2
    exp = 1 if chg > eps else (-1 if chg < -eps else 0)
    ok2 = label == exp
    W2 += ok2
    if not ok2:
        bad2.append((d, chg, label, exp))
    # W3（幅度：历史 minpos 0.08 / 0.10 两档，其余登记）
    W3 += 1
    if abs(abs(spo) - 0.1) > 1e-6:
        bad3.append((d, spo, r.get("profile"), r.get("beijing_day")))
    # W4：ICE 官方覆盖的锚点日
    want = ps.target_contract(d)
    got = st.get((d, want)) if want else None
    if got is not None:
        ok4 = abs(got - a) <= 0.005
        W4 += ok4
        if not ok4:
            bad4.append((d, a, want, got))
    # W5
    ok5 = (r.get("review_pass", "").strip() == "True"
           and r.get("flag", "").strip() not in ("BLOCK", "STALE"))
    W5 += ok5
    if not ok5:
        bad5.append((d, r.get("review_pass"), r.get("flag")))

print("W1 W=1 条件（实交价−锚 与 实交仓 同号、仓≠0）: %d/%d 通过" % (W1, len(sub)))
if bad1:
    print("   ✗", bad1)
print("W2 方向标签与 chg_pct 在 ε=1%% 下一致          : %d/%d 通过" % (W2, len(sub)))
if bad2:
    print("   ✗", bad2)
print("W3 仓位幅度分布                                 :", sorted({r["sub_pos"] for r in sub}))
if bad3:
    print("   非 ±0.10 的行（历史档位差异）：", bad3)
ice_covered = [r for r in sub if st.get((r["anchor_date"], ps.target_contract(r["anchor_date"]))) is not None]
print("W4 锚点 == ICE 官方目标合约当日 settle          : %d/%d 通过（%d 天有日报覆盖）"
      % (W4, len(ice_covered), len(ice_covered)))
if bad4:
    print("   ✗", bad4)
print("W5 review_pass 且非 BLOCK/STALE                 : %d/%d 通过" % (W5, len(sub)))
if bad5:
    print("   ✗", bad5)

print()
print("=" * 78)
print("W6 结构性事实复验：「提交仓 = sign(价−锚)×minpos」")
print("=" * 78)
allrows = [r for r in rows if (r.get("pred_price") or "").strip()]
hit = 0
for r in allrows:
    a = float(r["anchor"])
    p = float(r["pred_price"])
    w = float(r["position"])
    if w != 0 and ((p - a > 0) == (w > 0)) and abs(abs(w) - 0.1) < 1e-6:
        hit += 1
print("  全部 %d 张卡里符合 sign(价−锚)×0.10 的：%d（%.1f%%）"
      % (len(allrows), hit, 100.0 * hit / len(allrows)))
# 信号是否曾越过地板（|cap·tanh(0.5s)| >= minpos）⇒ 那时 s 才会真的影响仓位
cross = []
for r in allrows:
    s = r.get("signal") or ""
    if not s.strip():
        continue
    sv = float(s)
    if abs(0.4 * math.tanh(0.5 * sv)) >= 0.1:
        cross.append((r["anchor_date"], round(sv, 4)))
print("  |cap·tanh(0.5s)| ≥ minpos=0.10（s 真正能改仓位的日子）：%d 张" % len(cross))
print("   ", cross[:20], "..." if len(cross) > 20 else "")
print("  ⇒ 地板日里 s 不决定仓位幅度/符号；补洞改 s 对这些天的提交数字零影响")

print()
print("=" * 78)
print("W7 11/05 台账行（今天尚未登记实交）")
print("=" * 78)
todays = [r for r in rows if r.get("beijing_day") == "2026-11-05" or r.get("run_at", "").startswith("2026-11-05")]
print("  今天行数：", len(todays))
for r in todays:
    print("   %s 锚=%s 旗=%s pred=%s label=%s pos=%s s=%s 实交=(%s,%s) 列数=%s" % (
        r["run_at"], r["anchor"], r["flag"], r["pred_price"], r["label"], r["position"],
        r["signal"], r.get("sub_price"), r.get("sub_pos"), "OK" if None not in r else "多列!"))
print("=" * 78)
