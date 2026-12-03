#!/usr/bin/env python3
"""`anchor.arbitrate()` / `anchor.witness_last()` 的回归自检（纯离线、不打网络、不写台账）。

为什么要有：仲裁是**唯一决定"今天用哪个价"的函数**，而它的分支（manual 优先 / 源分歧 /
备用路径应急 / 日历不齐 / STALE / BLOCK）每天只走一次、错了没人看得见。
docs/03 §18 的三条结论全靠这几条分支兑现，改 `arbitrate` 必须先跑这个。

用法: python3 scripts/test_arbitrate.py     # 全过打印 ALL PASS，否则非零退出
"""
import os
import sys
import datetime as dt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import anchor  # noqa: E402

D = "2026-10-02"
W = "cnbc:@LCO.1"
fails = []


def check(name, got, want):
    for i, (g, w) in enumerate(zip(got, want)):
        if isinstance(w, str) and w.startswith("*"):
            ok = w[1:] in (g or "")
        else:
            ok = g == w
        if not ok:
            fails.append("%s 第%d项：%r != %r（完整返回 %r）" % (name, i, g, w, got))
            print("  ✗ %s → %r" % (name, got))
            return
    print("  ✓ %s" % name)


# ---- 选值顺序与旗标 ----
check("Yahoo 正常 + 备用路径同日同值 → OK",
      anchor.arbitrate(D, 102.25, 102.25, witness=(D, 102.25, W)),
      (102.25, "yahoo:query1", "OK", ""))
check("Yahoo 正常 + 备用路径差 1% → REVIEW 源分歧",
      anchor.arbitrate(D, 102.25, None, witness=(D, 103.30, W)),
      (102.25, "yahoo:query1", "REVIEW", "*源分歧 1.03%"))
check("Yahoo 全挂 + 备用路径同日 → 应急采用，强制 REVIEW",
      anchor.arbitrate(D, None, None, prev=99.0, witness=(D, 102.25, W)),
      (102.25, W, "REVIEW", "*落定时刻未实测（X1）"))
check("Yahoo 全挂 + 备用路径日期不齐 → 不采用，沿用上一收盘 STALE",
      anchor.arbitrate(D, None, None, prev=99.0, witness=("2026-10-01", 102.31, W)),
      (99.0, "last_known", "STALE", "*沿用上一交易日收盘"))
check("全挂且无备用 → BLOCK",
      anchor.arbitrate(D, None, None, witness=(None, None, None)),
      (None, "none", "BLOCK", "*禁止提交方向性仓位"))
check("manual 优先于 Yahoo 与备用路径",
      anchor.arbitrate(D, 102.25, None, manual=102.40, witness=(D, 102.25, W)),
      (102.40, "manual", "OK", ""))

# ---- 两条 note 必须共存（日历不齐不能被源分歧覆盖，反之亦然）----
check("日历不齐 + Yahoo 一致 → 只留日历不齐",
      anchor.arbitrate(D, 102.25, 102.25, witness=("2026-09-07", 97.0, W)),
      (102.25, "yahoo:query1", "OK", "*日历不齐"))
got = anchor.arbitrate(D, 102.25, None, manual=103.50, witness=("2026-09-07", 97.0, W))
check("日历不齐 + 源分歧 → 两条 note 都要在",
      (got[2], "源分歧" in got[3], "日历不齐" in got[3]),
      ("REVIEW", True, True))
check("人工抄价也要被备用路径核对（手抖一位是最常见的坏数）",
      anchor.arbitrate(D, None, None, manual=102.40, witness=(D, 99.40, W)),
      (102.40, "manual", "REVIEW", "*源分歧"))

# ---- 备用路径读盘的 provisional 守卫（与主锚点同一个 UTC 22:00 线）----
n1 = dt.datetime(2026, 10, 4, 18, 0, tzinfo=dt.timezone.utc)     # 截止 10-04：库里只到 10-02
check("witness_last 只认已落定 bar",
      anchor.witness_last(n1)[:2], (D, 102.25))
# 数据无关写法：截止时间指到 2030（库里必然缺"当日"bar）⇒ 必须回真实末根、不得虚报
_last_bar = max(anchor.read_csv_dates(os.path.join(anchor.RAW, anchor.WITNESS[0][1]), 0, 4))
n2 = dt.datetime(2030, 1, 6, 23, 0, tzinfo=dt.timezone.utc)
check("序列缺截止日 bar 时不虚报新鲜度（回真实末根）",
      (anchor.witness_last(n2)[0],), (_last_bar,))

# ---- 10/10 实盘教训：live 双挂时本地已结算 bar 必须一等参与（yahoo:local），
#      且旧 manual 不得把更新的本地锚顶掉（date 选择在 daily.live 里，此处测候选层）----
check("live 挂 + 本地有同日 bar ⇒ yahoo:local 正常 OK（不再误 STALE）",
      anchor.arbitrate("2026-10-09", None, None, manual=None,
                       witness=("2026-10-08", 104.28, W), local=104.43)[:3],
      (104.43, "yahoo:local", "OK"))
check("local 与 live 同日分歧 ⇒ 照常被抓（REVIEW）",
      anchor.arbitrate("2026-10-09", 104.43, None, manual=None,
                       witness=("2026-10-09", 97.0, W), local=101.0)[:2 + 1],
      (104.43, "yahoo:query1", "REVIEW"))

print("\n%s（%d 项失败）" % ("ALL PASS" if not fails else "FAIL", len(fails)))
for f in fails:
    print("  " + f)
sys.exit(1 if fails else 0)
