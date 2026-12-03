#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""审计第二组：台账的"锚点日→提交日"映射、锚点滞后告警阈值、runs/ 与台账的对账。只读。"""
import csv
import datetime as dt
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.chdir(ROOT)
import anchor  # noqa: E402

OUT = []


def say(s=""):
    print(s)
    OUT.append(str(s))


BJ = dt.timezone(dt.timedelta(hours=8))

rows = list(csv.DictReader(open("data/submissions_log.csv")))
fut, _ = anchor.local_series()
days = sorted(fut)                      # 全部交易日
idx = {d: i for i, d in enumerate(days)}

say("交易日序列 %s..%s  共 %d 天" % (days[0], days[-1], len(days)))
say()

# ---------- 1. 每张卡的"北京提交日"与"锚点日"是不是相邻交易日 ----------
say("=" * 78)
say("## M. 台账每行的 北京提交日 vs 锚点日（锚点应 = 提交日的**前一交易日**）")
say("=" * 78)
bad_rows = []
per_ad = {}
for r in rows:
    ra = r["run_at"]
    u = dt.datetime.strptime(ra, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.UTC)
    bj = u.astimezone(BJ).date().isoformat()
    ad = r["anchor_date"]
    per_ad.setdefault(ad, []).append((ra, bj, r))
    # 提交日 bj 的「应取锚点」= days 里 < bj 的最后一个交易日
    cand = [d for d in days if d < bj]
    want = cand[-1] if cand else None
    if ad != want:
        bad_rows.append((ra, bj, ad, want, r["profile"], r["anchor"], r["pred_price"]))

say("  总行数 %d ；锚点日 ≠ 该提交日的「前一交易日」的行 = %d (%.0f%%)"
    % (len(rows), len(bad_rows), 100 * len(bad_rows) / len(rows)))
say()
say("  逐行明细（这些行的锚点至少滞后一个交易日）：")
for ra, bj, ad, want, prof, av, pv in bad_rows:
    say("    run_at=%s 北京提交日=%s 台账锚点日=%s 应有锚点日=%s  滞后 %s 个交易日 | %s 锚=%.2f pred=%.2f"
        % (ra, bj, ad, want,
           (idx[want] - idx[ad]) if (want in idx and ad in idx) else "?",
           prof, float(av or 0), float(pv or 0)))

say()
say("  ⇒ 按 anchor_date 取「末行」的核对口径（`parse_settlement.py:250`）会拿到**次日清晨补写的过期卡**：")
for ad in sorted(per_ad):
    lst = per_ad[ad]
    span = sorted({x[1] for x in lst})
    if len(span) > 1:
        say("    anchor_date=%s 的 %d 行横跨北京日 %s；末行来自 %s （pred=%s）"
            % (ad, len(lst), "/".join(span), lst[-1][1], lst[-1][2]["pred_price"]))
        say("                              而该锚点日当天最后一次运行是 %s（pred=%s）"
            % ([x for x in lst if x[1] == span[0]][-1][0],
               [x for x in lst if x[1] == span[0]][-1][2]["pred_price"]))

# ---------- 2. STALE 阈值 ----------
say()
say("=" * 78)
say("## N. STALE 阈值：日历 4 天 vs 实测 1 个交易日")
say("=" * 78)
say("  anchor.STALE_MAX_DAYS = %d（**日历天**）；anchor.decide 只在 (今天−锚点日).days > %d 时降级"
    % (anchor.STALE_MAX_DAYS, anchor.STALE_MAX_DAYS))
say("  跨周末时 1 个交易日的滞后 = 3 个日历天，仍 < 4 ⇒ 判 OK")
for ad, today in (("2026-10-09", "2026-10-12"), ("2026-10-13", "2026-10-15"),
                  ("2026-10-14", "2026-10-16")):
    gap_cal = (dt.date.fromisoformat(today) - dt.date.fromisoformat(ad)).days
    gap_td = (idx[today] - idx[ad]) if today in idx else None
    act, mult, st = anchor.decide(ad, 100.0, "yahoo:query1", "OK", "", today)
    say("    锚点 %s → 提交日 %s：滞后 %d 个日历天 / %s 个交易日 → decide 判 %s (cap_mult=%.2f)"
        % (ad, today, gap_cal, gap_td, st, mult))
say("  ⇒ 台账里那 %d 行滞后卡**全部**以 flag=OK 落账，没有触发任何降级或拦截" % len(bad_rows))

# ---------- 3. runs/ 与台账 ----------
say()
say("=" * 78)
say("## O. data/runs/<anchor_date>/submission.json 与台账末行是否同源")
say("=" * 78)
last_by_ad = {r["anchor_date"]: r for r in rows}
for p in sorted(glob.glob("data/runs/*/submission.json")):
    ad = os.path.basename(os.path.dirname(p))
    d = json.load(open(p))
    rr = d["row"]
    lr = last_by_ad.get(ad)
    if lr is None:
        say("  %s : runs 有、台账无" % ad)
        continue
    same = abs(float(rr["pred_price"]) - float(lr["pred_price"])) < 1e-6
    say("  %s : runs.pred=%-20s 台账末行.pred=%-20s %s | runs.run_at=%s 台账末行.run_at=%s"
        % (ad, rr["pred_price"], lr["pred_price"], "一致" if same else "【不一致】",
           rr.get("run_at"), lr["run_at"]))
say("  ⇒ write_run 对同一 anchor_date 反复覆盖同一个文件 ⇒ 当天中间那几版卡只留在台账、runs/ 里没有")

# ---------- 4. 官方四日反算（独立复算 §50） ----------
say()
say("=" * 78)
say("## P. 独立复算官方 4 个记分日的三层拆解（对 docs/03 §50 的数字做交叉验证）")
say("=" * 78)
tbl = [  # 提交日, 锚点日, 锚值, 卡面价, 实交价, 结算日
    ("2026-10-12", "2026-10-09", 104.72, 104.1440, 103.2800, "2026-10-12"),
    ("2026-10-13", "2026-10-12", 106.65, 106.1540, 106.1500, "2026-10-13"),
    ("2026-10-14", "2026-10-13", 105.69, 106.3200, 106.3200, "2026-10-14"),
    ("2026-10-15", "2026-10-14", 106.06, 105.3720, 105.3700, "2026-10-15"),
]
sb = sc = ss = 0.0
say("  %-12s %-12s %8s %8s %8s | %9s %9s %9s" % ("提交日", "锚点日", "锚", "卡面", "实交",
                                                 "照抄误差", "卡面误差", "实交误差"))
for sub, ad, P, card, subm, sd in tbl:
    st = fut[sd]
    eb, ec, es = abs(P - st), abs(card - st), abs(subm - st)
    sb += eb
    sc += ec
    ss += es
    say("  %-12s %-12s %8.2f %8.4f %8.4f | %9.4f %9.4f %9.4f" % (sub, ad, P, card, subm, eb, ec, es))
say("  MAE：照抄 %.4f ｜ 纯卡面 %.4f ｜ 实交 %.4f   （docs/03 §50 记的是 0.8500 / 0.945 / 1.1600）"
    % (sb / 4, sc / 4, ss / 4))
say("  实交 − 照抄 = %+.4f/天；卡面 − 照抄 = %+.4f/天；实交 − 卡面 = %+.4f/天"
    % ((ss - sb) / 4, (sc - sb) / 4, (ss - sc) / 4))
say("  四天的真实类别（|ret|<=1%% 记平）：")
for sub, ad, P, card, subm, sd in tbl:
    st = fut[sd]
    ret = st / P - 1
    say("    %s 锚%.2f→结算%.2f  ret=%+.2f%%  真类=%s  我们标签=平  %s"
        % (sub, P, st, ret * 100, "平" if abs(ret) <= 0.01 else ("涨" if ret > 0 else "跌"),
           "✓" if abs(ret) <= 0.01 else "✗"))
say("  ⇒ 方向维 Accuracy 0.75 = 4 天里 3 天真为平，而我们的标签恒为平 ⇒ 这一格是**机械的**，不含模型信息")

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "audit_report2.txt"), "w") as f:
    f.write("\n".join(OUT) + "\n")
print("\n[已写 audit_out/audit_report2.txt]")
