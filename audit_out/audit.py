#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""只读审计：验证 sctm26 数据链路里的逻辑问题。不写 data/、不改任何现有文件。"""
import csv
import datetime as dt
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.chdir(ROOT)

import backtest_sweep as bs          # noqa: E402
import pitlib                        # noqa: E402
import daily                         # noqa: E402
import anchor                        # noqa: E402
import shadow_track as st            # noqa: E402

OUT = []


def say(s=""):
    print(s)
    OUT.append(str(s))


def hr(t):
    say()
    say("=" * 78)
    say("## " + t)
    say("=" * 78)


D = pitlib.load()
fut = D.fut
n = fut.n
prim = bs.build_primitives(D, ["WTTSTUS1"])
sigma = prim["sigma"]
say("数据: %s n=%d  %s..%s" % (fut.name, n, fut.dates[0], fut.dates[-1]))


def sig_for(a_w, a_m, a_d, series="WTTSTUS1"):
    vp = {"a_w": a_w, "gate": 0.0, "a_m": a_m, "a_d": a_d, "series": series}
    s, cover = bs.make_signal(prim, vp, n)
    return s


S_MOM = sig_for(0.0, 0.5, 0.0)          # 生产信号：s = 0.5 × 归一化20日动量

# ---------------------------------------------------------------- A 死区
hr("A. 死区（|cap·tanh(0.5s)| < minpos ⇒ 仓位=地板，符号继承自上一日）")
for tag, cap, minpos in (("aggr  0.40/0.10", 0.40, 0.10), ("price 0.10/0.02", 0.10, 0.02),
                         ("10/16 中途 0.40/0.12", 0.40, 0.12)):
    thr = math.atanh(minpos / cap) / 0.5
    idx = [j for j in range(bs.J0, n - 1) if sigma[j] is not None]
    dead = [j for j in idx if abs(cap * math.tanh(bs.POS_SLOPE * S_MOM[j])) < minpos]
    say("  %-20s 死区阈值 |s|>=%.4f  死区占比 %.1f%%  (%d/%d)"
        % (tag, thr, 100 * len(dead) / len(idx), len(dead), len(idx)))
# 2026 子样本
i26 = [j for j in range(bs.J0, n - 1) if fut.dates[j] >= "2026-01-01" and sigma[j] is not None]
for tag, cap, minpos in (("aggr 0.40/0.10", 0.40, 0.10), ("price 0.10/0.02", 0.10, 0.02)):
    dead = [j for j in i26 if abs(cap * math.tanh(bs.POS_SLOPE * S_MOM[j])) < minpos]
    say("  2026 子样本 %-14s 死区占比 %.1f%%  (%d/%d)"
        % (tag, 100 * len(dead) / len(i26), len(dead), len(i26)))

# 幅度分布：aggr 档真正的 |pos| 有几种取值
vals = {}
for j in i26:
    v = round(abs(0.40 * math.tanh(bs.POS_SLOPE * S_MOM[j])), 3)
    vals[v] = vals.get(v, 0) + 1
say("  aggr 档 2026 各日 |cap·tanh(0.5s)| 分布（未过地板前）: %s" % dict(sorted(vals.items())))
big = [j for j in i26 if abs(0.40 * math.tanh(bs.POS_SLOPE * S_MOM[j])) >= 0.40 * 0.9]
say("  真正接近满档(>=90%% cap)的天数: %d" % len(big))

# ---- 台账逐日复盘：把每个锚点日的模型原始仓位重算一遍，与台账 model_position 比
say()
say("  —— 台账逐锚点日复盘（aggr 档 cap=0.40，minpos 取当日台账值）——")
_rows = list(csv.DictReader(open("data/submissions_log.csv")))
seen = {}
for r in _rows:
    seen[r["anchor_date"]] = r
for ad in sorted(seen):
    r = seen[ad]
    if ad not in fut.idx_of:
        say("    %s 不在本地序列" % ad)
        continue
    j = fut.idx_of[ad]
    sv = S_MOM[j]
    sg = sigma[j]
    if r["profile"] == "aggr":
        cap, minpos = 0.40, float(r["model_position"]) if abs(float(r["model_position"])) in (0.08, 0.10, 0.12) else 0.10
    else:
        cap, minpos = 0.10, 0.02
    raw = cap * math.tanh(bs.POS_SLOPE * sv)
    led = float(r["model_position"])
    say("    %s j=%d s=%+.4f σ=%s raw=%+.4f 台账mp=%+.4f %s"
        % (ad, j, sv, ("%.4f" % sg) if sg else "None", raw, led,
           "地板内(与台账一致)" if abs(abs(raw) - minpos) < 1e-6 or abs(raw) < minpos
           else "【raw 明显越过地板，台账却仍是地板值 → 需查】"))

# ---------------------------------------------------------------- B 符号吸收态
hr("B. 仓位符号的继承链（地板日符号来自 prev，不是当日信号）")
for tag, cap, minpos in (("aggr 0.40/0.10", 0.40, 0.10), ("price 0.10/0.02", 0.10, 0.02)):
    pos, _ = bs.positions_path(S_MOM, cap, 0.0, minpos, False, 0.0, sigma, fut)
    sg = [0 if pos[j] == 0 else (1 if pos[j] > 0 else -1) for j in range(bs.J0, n - 1)]
    runs, cur, ln = [], sg[0], 1
    for x in sg[1:]:
        if x == cur:
            ln += 1
        else:
            runs.append((cur, ln))
            cur, ln = x, 1
    runs.append((cur, ln))
    idx = [j for j in range(bs.J0, n - 1) if sigma[j] is not None]
    # 地板日里"与当日信号反号"的占比
    opp = same = 0
    for j in idx:
        raw = cap * math.tanh(bs.POS_SLOPE * S_MOM[j])
        if abs(raw) < minpos and abs(S_MOM[j]) > 1e-9:
            if raw * pos[j] < 0:
                opp += 1
            else:
                same += 1
    bi = max(range(len(runs)), key=lambda i: runs[i][1])
    start = bs.J0 + sum(l for _, l in runs[:bi])
    say("  %-16s 最长同号连续 %d 天（%s 起，符号 %+d）| 同号段 %d 段 | 地板日与当日信号反号 %d / 同号 %d"
        % (tag, runs[bi][1], fut.dates[start], runs[bi][0], len(runs), opp, same))

# ---------------------------------------------------------------- C 台账实测
hr("C. 提交台账实测：position 是否永远等于地板")
rows = list(csv.DictReader(open("data/submissions_log.csv")))
say("  台账 %d 行，锚点日 %s..%s" % (len(rows), rows[0]["anchor_date"], rows[-1]["anchor_date"]))
buckets = {}
for r in rows:
    k = (r["profile"], r["position"], r["model_position"], r["cap_mult"])
    buckets[k] = buckets.get(k, 0) + 1
for k, v in sorted(buckets.items()):
    say("  profile=%-6s position=%-8s model_position=%-8s cap_mult=%-5s : %d 行" % (k + (v,)))
eq = sum(1 for r in rows if r["position"] and r["model_position"]
         and abs(float(r["position"]) - float(r["model_position"]) * float(r["cap_mult"])) < 1e-9)
say("  position == model_position × cap_mult 的行: %d/%d" % (eq, len(rows)))
empty_mp = [r for r in rows if not (r.get("model_position") or "").strip()]
say("  model_position 为空（会退回落 `position`）的行: %d" % len(empty_mp))
nonint = [r for r in rows if r["sub_price"] and not r["sub_pos"]]
say("  有 sub_price 但无 sub_pos 的行: %d" % len(nonint))
# 实交与卡面
dif = [r for r in rows if r["sub_price"] and r["pred_price"]
       and abs(float(r["sub_price"]) - float(r["pred_price"])) >= 0.005]
say("  实交价 ≠ 卡面价（>=0.005）的行: %d  ⇒ 人工改口样本 %d 天"
    % (len(dif), len({r["anchor_date"] for r in dif})))

# ---------------------------------------------------------------- D voltgt
hr("D. voltgt 只减不增（docstring 声称低波动最多放大 1/0.25 = 4 倍）")
fac = [min(1.0, max(bs.SIGMA_FLOOR, bs.SIGMA_TARGET / sigma[j]))
       for j in range(bs.J0, n) if sigma[j]]
say("  缩放因子 min(1, max(0.25, 0.02/σ)) :  >1 的天数 = %d ； ==1 的 %d ； <1 的 %d ；最小值 %.4f"
    % (sum(1 for x in fac if x > 1), sum(1 for x in fac if x == 1),
       sum(1 for x in fac if x < 1), min(fac)))
say("  ⇒ SIGMA_FLOOR=0.25 只在 σ>8%% 时才起作用（给缩放兜底 0.25），'低波放大 4 倍' 从未发生")

# ---------------------------------------------------------------- E replay 密封性
hr("E. 离线回放是否读生产台账（PIT/可复现性）")
calls = []
orig = daily.prev_position


def spy(before_date=None):
    v = orig(before_date)
    calls.append((before_date, v))
    return v


daily.prev_position = spy
import io
import contextlib
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    daily.replay(D, daily.load_profile("aggr"), "2015-10-15")
    daily.replay(D, daily.load_profile("aggr"), "2026-09-30")
daily.prev_position = orig
say("  daily.py --replay 调用了 prev_position() %d 次：%s" % (len(calls), calls))
say("  ⇒ 离线回放的迟滞输入来自 data/submissions_log.csv（生产台账），"
    "台账变则同一条 --replay 命令的读数会变；2015 那次返回 0.0 只是因为台账全是 2026 行被 before_date 过滤掉")

# ---------------------------------------------------------------- F CASH_GAP
hr("F. CASH_GAP 旗标是否真的降敞口")
for flag in ("OK", "REVIEW", "CASH_GAP", "STALE"):
    act, mult, state = anchor.decide("2026-10-15", 105.92, "yahoo:query1", flag, "n", "2026-10-16")
    say("  flag=%-9s → cap_mult=%.2f  state=%s" % (flag, mult, state))
say("  live() 里 decide() 在 CASH_GAP 降级**之前**调用（daily.py:597-599）⇒ CASH_GAP 日 cap_mult 仍是 1.0")
say("  anchor.decide 没有 CASH_GAP 分支 ⇒ 该旗标只进台账文本，不触发任何降级动作")

# ---------------------------------------------------------------- G 日界
hr("G. UTC 日 vs 北京提交日：窗口与三处日键")
BEIJING = dt.timezone(dt.timedelta(hours=8))
say("  daily.submit_window_status 判 OK 的区间 = 北京 %s–12:00"
    % daily.ANCHOR_SETTLED_AFTER.strftime("%H:%M"))
say("  而 registered_today / record_submission / shadow_track.sub_date 用的日键 = UTC 日")
say("  北京 00:00–08:00 ≡ UTC(前一日)16:00–24:00 ⇒ 这段时间出的卡会被记到**前一天**")
for hm in ((6, 30), (7, 0), (8, 0), (9, 0)):
    bj = dt.datetime(2026, 10, 16, hm[0], hm[1], tzinfo=BEIJING)
    say("    北京 %s → UTC 日 %s %s" % (bj.strftime("%m-%d %H:%M"),
                                       bj.astimezone(dt.UTC).strftime("%m-%d"),
                                       "【错日】" if bj.astimezone(dt.UTC).day != bj.day else ""))
say("  ⇒ 代码自认合法的 06:00–08:00 这两小时，日键一定错位")

# ---------------------------------------------------------------- H 影子台账
hr("H. 影子台账 sub_date / 列语义")
sv = list(csv.DictReader(open("data/shadow_variants.csv")))
_daily_cache = {}
for p in ("data/raw/BZ_F_daily_max.csv", "data/raw/brent_daily_cnbc.csv"):
    for r in csv.DictReader(open(p)):
        try:
            _daily_cache.setdefault(r["Date"], float(r["Close"]))
        except (KeyError, ValueError):
            pass
for r in sv:
    ok = r["sub_date"] in _daily_cache
    say("  sub_date=%s anchor_date=%s  结算价可得=%s  %s"
        % (r["sub_date"], r["anchor_date"], ok,
           "" if ok else "【--score 会静默丢弃这一行】"))
say("  S4 列语义（anchor 模式 = 锚±0.01）：")
for r in sv:
    P, a = float(r["anchor"]), float(r["a"])
    want = P + (0.0 if a == 0 else 0.01 * (1 if a > 0 else -1))
    got = float(r["S4_pred"])
    say("    %s 台账 %9.4f  现码重算 %9.4f  %s"
        % (r["sub_date"], got, want, "一致" if abs(got - want) < 5e-4 else "【不一致：该行写的是旧定义】"))
say("  ⇒ 同一列 S4_pred 在 10-12/10-13 是旧定义、10-14 起是新定义；--score 跨行混比两种定义")
say("  S7(平时10%%) 与 F 现状并列: %s"
    % all(abs(float(r["S7_pos"]) - float(r["F_pos"])) < 1e-9 for r in sv))

# ---------------------------------------------------------------- I 分位
hr("I. parse_settlement 的『分位』列")
for my, nn in ((3, 405), (211, 405), (236, 405)):
    say("  排名 %d / %d 队 → 打印『%d%%』（真值 %.2f%%）" % (my, nn, 100 * my / nn, 100 * my / nn))
say("  ⇒ '%d' %% (100*my/n) 既截断到整数、又把『分位』印成了『领先百分比』")

# ---------------------------------------------------------------- J measured
hr("J. measured.json 的 aggr 档")
m = json.load(open("data/measured.json"))
for p, v in m["scorer"]["top"].items():
    t = v[0]
    say("  %-10s score=%-20s A=%s" % (p, str(t.get("score")), t["A"]))
say("  aggr.indicators = %s" % json.dumps(m["scorer"]["top"]["aggr"][0].get("indicators"),
                                          ensure_ascii=False))
say("  ⇒ aggr 的 score=None、indicators 是手写的（含 n_days/windows），"
    "不是 backtest_sweep 重算的；render_card 靠 'sc is None' 兜住")

# ---------------------------------------------------------------- K 人工锚点
hr("K. 人工锚点的时效")
man = anchor.load_manuals()
lsd = anchor.latest_settled_date()
say("  load_manuals() 读到 %d 条，最新结算日 %s" % (len(man), lsd))
for d in sorted(man):
    age = (dt.date.fromisoformat(lsd) - dt.date.fromisoformat(d)).days
    say("    %s = %.2f  （距最新结算日 %d 天）%s" % (d, man[d], age, "【永久权威】" if age > 5 else ""))
say("  ⇒ arbitrate() 里 manual 永远优先级最高，一条历史人工锚点不会因为过期而退出；"
    "live() 只按 m_date<=lsd 且 m_date>date 才接管")

# ---------------------------------------------------------------- L idx 兜底
hr("L. anchor_date 不在期货序列里时的索引兜底")
say("  daily.predict/fallback: j = fut.idx_of.get(anchor_date, fut.n-1)")
say("  fut.n-1 = %s" % fut.dates[-1])
say("  ⇒ 若锚点日缺 bar（如已知的 2009-04-14→2009-05-01 空洞），j 会落到**序列最后一根**，"
    "信号/σ̂ 取的是那一天的 ⇒ 用未来的信息预测过去的锚点日")
hole = [d for d in ("2009-04-20", "2009-04-27") if d not in fut.idx_of]
say("  实测空洞内的示例日期: %s" % hole)

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "audit_report.txt"), "w") as f:
    f.write("\n".join(OUT) + "\n")
print("\n[已写 audit_out/audit_report.txt]")
