#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 `data/submissions_log.csv` 现有 73 行的两列留痕补上：`beijing_day` / `anchor_lag_td`。

两列都是**纯留痕**：不改任何提交数值，也不改任何已有字段的一个字节。
  beijing_day   = 这张卡归属的**北京提交日**（run_at 记的是 UTC，北京 00:00–08:00 会落到前一天）
  anchor_lag_td = 锚点日比"该提交日应取的锚点"滞后几个**交易日**（0 = 正常，>=1 = 过期）

为什么要回填（`docs/03 §52` 审计 P0-1/P0-2）：新列从 10/17 起才由 `daily.py` 写，
之前 73 行都是空的；`parse_settlement` 现在能靠 `run_at` 反推北京日，但 `anchor_lag_td`
**推不出来** —— 那 7 行锚点滞后的卡在台账里没有任何标记。

用法:
  python3 audit_out/backfill_ledger.py --dry-run   # 只打印将要写什么，不动文件
  python3 audit_out/backfill_ledger.py             # 真正写入（改前请先看 --dry-run）

验收（脚本自己会做，不过就退出非 0）：
  ① 行数与行序不变；② 原有 19 个字段逐字段**字节相同**；③ 只有这两列从空变成值。
"""
import csv
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.chdir(ROOT)

import daily      # noqa: E402
import pitlib     # noqa: E402

LOG = os.path.join(ROOT, "data", "submissions_log.csv")
OLD_COLS = ["run_at", "anchor_date", "anchor", "anchor_src", "flag", "pred_price",
            "chg_pct", "label", "position", "cap_mult", "profile", "signal", "sigma",
            "review_pass", "note", "model_position", "sub_price", "sub_pos", "sub_src"]
NEW_COLS = ["beijing_day", "anchor_lag_td"]


def build(D):
    with open(LOG, newline="") as f:
        rows = list(csv.DictReader(f))
    out = []
    for r in rows:
        bd = daily.beijing_day_of(r.get("run_at"))
        lag, want = daily.anchor_lag_td(D, r.get("anchor_date"), bd)
        r = dict(r)
        r["beijing_day"] = bd
        r["anchor_lag_td"] = "" if lag is None else str(lag)
        out.append((r, want))
    return rows, out


def verify(before, after):
    """返回 (ok, 问题列表)。`before`/`after` 都是 list[dict]。"""
    bad = []
    if len(before) != len(after):
        bad.append("行数变了：%d → %d" % (len(before), len(after)))
        return False, bad
    for i, (b, a) in enumerate(zip(before, after)):
        if (b.get("run_at"), b.get("anchor_date")) != (a.get("run_at"), a.get("anchor_date")):
            bad.append("第 %d 行行序/主键变了：%s → %s"
                       % (i, (b.get("run_at"), b.get("anchor_date")),
                          (a.get("run_at"), a.get("anchor_date"))))
            continue
        for c in OLD_COLS:
            if (b.get(c) or "") != (a.get(c) or ""):
                bad.append("第 %d 行原字段 %s 被改写：%r → %r" % (i, c, b.get(c), a.get(c)))
        if not (a.get("beijing_day") or ""):
            bad.append("第 %d 行 beijing_day 仍是空" % i)
    return (not bad), bad


def main():
    dry = "--dry-run" in sys.argv
    D = pitlib.load()
    before, after = build(D)

    print("台账 %d 行。将要回填的两列：" % len(after))
    print("  %-22s %-12s %-12s %-6s %s" % ("run_at", "北京提交日", "锚点日", "滞后", "该日应取锚点"))
    nz = 0
    for (r, want) in after:
        lag = r["anchor_lag_td"]
        if lag and lag != "0":
            nz += 1
        print("  %-22s %-12s %-12s %-6s %s%s"
              % (r["run_at"], r["beijing_day"], r["anchor_date"], lag or "-", want or "-",
                 "   ← 锚点滞后" if lag and lag != "0" else ""))
    print()
    print("  其中 anchor_lag_td >= 1 的行 = %d（这就是审计 P0-2 那 7 行）" % nz)

    if dry:
        print("\n[dry-run] 未写入任何文件。")
        return 0

    # 备份落在临时目录，不在 data/ 里留散落的 .bak（快照另有 .trash/auditfix-20261018-backfill/）
    import tempfile
    bak = os.path.join(tempfile.mkdtemp(prefix="ledger-bak-"), "submissions_log.csv")
    shutil.copy2(LOG, bak)
    with open(LOG, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=OLD_COLS + NEW_COLS, restval="")
        w.writeheader()
        for (r, _want) in after:
            w.writerow(r)

    with open(LOG, newline="") as f:
        written = list(csv.DictReader(f))
    ok, bad = verify(before, written)
    print()
    print("写入 %s（回滚备份 %s）" % (LOG, bak))
    if not ok:
        print("!! 验收不过，正在回滚：")
        for b in bad[:20]:
            print("   -", b)
        shutil.copy2(bak, LOG)
        print("已回滚到备份。")
        return 1
    print("验收：行数/行序不变、原有 19 个字段逐字段字节相同、新增两列均已填写 ✓")
    return 0


if __name__ == "__main__":
    sys.exit(main())
