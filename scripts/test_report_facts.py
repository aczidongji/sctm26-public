#!/usr/bin/env python3
"""test_report_facts.py：报告事实源通道的回归（10/22 P1-1）。

守四件事：
  ① `report_facts.build()` 能跑通，且**只读不写**（不碰任何台账/参数文件）。
  ② 官方表那几个数与本地自评分**互相印证**（同一套口径的两个独立实现，差得远了就是有 bug）。
  ③ `build_report.substitute_facts()` 的行为：正常替换 / 带格式符 / **未知键必须报出来**、
     绝不静默留白（静默留白是这类"模板替换"最典型的失败模式）。
  ④ 陈旧度门禁真的会报：`facts_drift()` 在有人把行数写回去、或 facts.json 落后时返回非空。
  ⑤ 基准恒等式（§63②）与 ⑥ 反事实价签（§11.8e④）——两处都是"以前手抄、抄错过"的数。
  ⑦ 台账**日口径必须闭合**（照抄+偏离+未标注 = 提交日数）：10/23 重跑行只搬 sub_* 不搬 changed，
     "照抄 8 天"会静悄悄变 7 天，而正文那句"其余 N 天逐位照抄"就是引用它。
  ⑧ 分布的 `p25`/`p75` 必须是**真四分位**（与 fig9 同源）：十等分里没有 25% 那一刀，
     旧版把 P20/P70 标成了 P25/P75 ⇒ 事实源与图对不上，而报告两边各写各的没人发现。
  ⑨ 官方 03 表比台账多一天时，`infer_tail()` 的四项恒等式反推必须成立且**不写台账**；
     名次必须按**未圆整原值**排（10/23：四舍五入把三队并成同一名，我方 141 → 140）。

跑法：python3 scripts/test_report_facts.py
"""
import csv
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_report  # noqa: E402
import report_facts   # noqa: E402

ROOT = os.path.dirname(HERE)
FAIL = []
WATCH = ["data/submissions_log.csv", "data/anchor_log.csv", "data/measured.json",
         "data/shadow_variants.csv"]


def check_same(name, got, want):
    print("  %s %s：got %r want %r" % ("✓" if got == want else "✗", name, got, want))
    if got != want:
        FAIL.append(name)


def check(name, cond, detail=""):
    print("  %s %s%s" % ("✓" if cond else "✗", name, ("：" + detail) if detail else ""))
    if not cond:
        FAIL.append(name)


def digests():
    out = {}
    for f in WATCH:
        p = os.path.join(ROOT, f)
        if os.path.exists(p):
            with open(p, "rb") as fh:
                out[f] = hashlib.md5(fh.read()).hexdigest()
    return out


print("① build() 能跑通，且只读不写")
before = digests()
facts = report_facts.build()
after = digests()
check_same("四个台账/参数文件的 md5 逐个未变（build 只读）", after, before)
check("含 code / official / selfscore / ledger 四块",
      all(k in facts for k in ("code", "official", "selfscore", "ledger")))
check("代码规模是正数且自洽", facts["code"]["total_lines"]
      == facts["code"]["py_lines"] + facts["code"]["sh_lines"],
      "%d = %d + %d" % (facts["code"]["total_lines"], facts["code"]["py_lines"],
                        facts["code"]["sh_lines"]))
check("per_file 覆盖全部 .py", len(facts["code"]["per_file"]) == facts["code"]["py_files"])

print("\n② 官方表与本地自评分互相印证")
o, s = facts["official"], facts["selfscore"]
if o.get("available") and s.get("available"):
    # 官方表可能比本地台账晚一天（今早才落定的结算还没进表），所以只在"天数相同"时硬比
    check("两条通道都读到了数", True, "官方 %s 天 / 自评 n=%s" % (o.get("score_days"), s.get("n")))
    if o.get("score_days") == s.get("n"):
        check("MAE 两条通道一致（差 < 5e-4）",
              abs(o["values"]["mae"] - s["mae"]) < 5e-4,
              "官方 %.4f vs 自评 %.4f" % (o["values"]["mae"], s["mae"]))
        check("RMSE 两条通道一致（差 < 5e-4）",
              abs(o["values"]["rmse"] - s["rmse"]) < 5e-4,
              "官方 %.4f vs 自评 %.4f" % (o["values"]["rmse"], s["rmse"]))
    else:
        check("天数不同 ⇒ 不做硬比（只登记）", True,
              "官方 %s 天 vs 自评 %s 天：官方表落后（合法状态，§59① 的时延）"
              % (o.get("score_days"), s.get("n")))
    # 基准 = MAE / (1 − 改进率)；符号写反（1 + 改进率）正是 10/22 那次的口径事故（§63②）
    base = o["values"]["mae"] / (1 - o["values"]["mae_improve"])
    check("由改进率反解的守锚基线在合理区间（0.5~5 美元/天）", 0.5 < base < 5,
          "%.4f" % base)
    check("反解基准 == 405 队逐队反解的众数（差 ≤5e-4）",
          abs(base - facts["derived"]["base_check"]["mae"]["mode"]) <= 5e-4,
          "反解 %.4f vs 众数 %.4f" % (base, facts["derived"]["base_check"]["mae"]["mode"]))
else:
    check("官方表或自评分不可用 ⇒ 跳过（不算失败）", True,
          "official=%s selfscore=%s" % (o.get("error"), s.get("error")))

print("\n③ 替换通道的行为")
flat = build_report.flatten_facts({"a": {"b": 1.23456, "s": "x"}, "n": 7})
check_same("嵌套展平成点号键", sorted(flat), ["a.b", "a.s", "n"])
out, unk = build_report.substitute_facts("值={{a.b}} 与 {{n}}", flat)
check_same("默认格式：浮点保留 4 位、整数原样", out, "值=1.2346 与 7")
check_same("没有未知键时报空", unk, [])
out, unk = build_report.substitute_facts("{{a.b|.2f}}", flat)
check_same("显式格式符生效", out, "1.23")
out, unk = build_report.substitute_facts("{{typo.key}} 留原样", flat)
check_same("未知键原样保留（不静默留白）", out, "{{typo.key}} 留原样")
check_same("未知键上报（打错键名必须能发现）", unk, ["typo.key"])
out, unk = build_report.substitute_facts("{{a.b}}", {"a.b": None})
check_same("值为 None ⇒ 显示「（无数据）」而不是 'None'", out, "（无数据）")

print("\n④ 陈旧度门禁真的会报")
drift = build_report.facts_drift()
disk = build_report.load_facts()
if disk:
    check("facts.json 存在且可读", True, "%d 个顶层键" % len(disk))
    same = json.loads(json.dumps(disk))
    same.pop("generated_at", None)
    cur = json.loads(json.dumps(facts))
    cur.pop("generated_at", None)
    check("当前 drifting 项应为 0（仓库里的事实源是最新的）",
          len(drift) == 0 and same == cur,
          "drift=%d" % len(drift))
else:
    check("facts.json 不存在 ⇒ 门禁会报出来", any("facts.json" in d for _k, d in drift))
# 反证：把一个行数写死且写错，门禁必须抓到
sec = os.path.join(ROOT, "docs", "报告", "sections", "A6-代码清单与复现.md")
if os.path.exists(sec):
    with open(sec, encoding="utf-8") as fh:
        body = fh.read()
    check("A6.3 已全部改成事实源占位符（无写死行数可过期）",
          "{{code.per_file." in body, "占位符 %d 处" % body.count("{{code.per_file."))
    _n, stale = report_facts.per_file_staleness(facts)
    check_same("per_file_staleness 对已绑定的表报 0 处过期", len(stale), 0)

print("\n⑤ 基准恒等式（docs/03 §63②：405 队必须反解出同一个基准，且 = 台账守锚均值）")
bc = facts.get("derived", {}).get("base_check") or {}
if bc.get("mae") and bc.get("rmse"):
    d = facts["derived"]
    for tag in ("mae", "rmse"):
        check("%s 基准：逐队反解极差 = 0（基准是全场共用的一格）" % tag.upper(),
              bc[tag]["spread"] <= 1e-4,
              "n=%d spread=%g mode=%.4f(%d 队)" % (bc[tag]["n"], bc[tag]["spread"],
                                                  bc[tag]["mode"], bc[tag]["mode_teams"]))
    check("反解基准 == 台账 mean|锚−结算|（差 ≤0.005 ⇒ 不再有 n 口径差这种解释）",
          abs(d["base_mae_ident"] - d["base_mae_ledger"]) <= 0.005,
          "ident=%.6f ledger=%.6f" % (d["base_mae_ident"], d["base_mae_ledger"]))
    check("报警器未触发（base_mae_alarm 不该存在）", "base_mae_alarm" not in d)
    v = facts["official"]["values"]
    check("反证：10/22 那版 `/(1+改进率)` 会算出错值（符号写反当场可破）",
          abs(v["mae"] / (1 + v["mae_improve"]) - bc["mae"]["mode"]) > 0.05,
          "旧式=%.4f 正式=%.4f" % (v["mae"] / (1 + v["mae_improve"]), bc["mae"]["mode"]))
else:
    check("官方表不可用 ⇒ 本节跳过（不算通过）", False, "base_check 为空")

print("\n⑥ 反事实「不改口」的价签（§11.8e④ 那串数，10/23 前是手抄的、抄错过一次）")
cf = facts.get("derived", {}).get("cf_no_edit") or {}
if cf:
    ssc = facts["selfscore"]
    check("只算表内子集：n 与官方记分日数相等（晚于表的日子不许混进来）",
          cf["n_days"] == ssc["n"] == facts["official"]["score_days"],
          "cf n=%d / selfscore n=%d / 官方 %s" % (cf["n_days"], ssc["n"], facts["official"]["score_days"]))
    check("现值 MAE 就是官方那一格（≤0.0005）",
          abs(cf["mae_actual"] - facts["official"]["values"]["mae"]) <= 5e-4,
          "cf 现值=%.4f 官方=%.4f" % (cf["mae_actual"], facts["official"]["values"]["mae"]))
    check("现值名次现算 == 官方给的名次（排名口径对上了才敢报差值）",
          cf.get("rank_check_ok") is True,
          "现算=%s 官方=%s" % (cf.get("rank_actual_calc"), facts["official"]["values"]["mae_rank"]))
    # 手算一遍，走的是和 cf_block 不同的路（逐日替换后再取均值），两条路必须给同一个数
    if cf["dev_days"] == 1:
        manual = (ssc["sum_err"] - cf["err_sub"] + cf["err_card"]) / cf["n_days"]
        check("反事实 MAE = (Σ现 − 当日实交误差 + 当日卡面误差)/n（另一条路复算）",
              abs(manual - cf["mae"]) <= 5e-4, "另一条路=%.4f cf_block=%.4f" % (manual, cf["mae"]))
    check("反事实名次必然不差于现值，且差值 = 落在两档 MAE 之间的队数",
          cf["rank"] <= cf["rank_actual_calc"] and cf["names"] == cf["rank_actual_calc"] - cf["rank"],
          "%d → %d（差 %d）" % (cf["rank_actual_calc"], cf["rank"], cf["names"]))
    check("改口代价 = 实交误差 − 卡面误差（正文那句「多错 X 美元」的来源）",
          abs(cf["cost"] - (cf["err_sub"] - cf["err_card"])) <= 1e-9,
          "cost=%.2f err=%.2f-%.2f" % (cf["cost"], cf["err_sub"], cf["err_card"]))
    check("反证：10/23 之前正文抄的 1.3700 与现算不符 ⇒ 那个数必须已作废",
          abs(cf["mae"] - 1.3700) > 0.005, "现算=%.4f 旧抄=1.3700" % cf["mae"])
    check("实质改口天数与台账日口径一致（>0.01 美元那一层）",
          cf["dev_days"] == facts["ledger"]["days_changed_material"],
          "cf=%d 台账=%d" % (cf["dev_days"], facts["ledger"]["days_changed_material"]))
else:
    refs = [f for f in sorted(os.listdir(os.path.join(ROOT, "docs", "报告", "sections")))
            if "{{derived.cf_no_edit" in open(os.path.join(ROOT, "docs", "报告", "sections", f),
                                              encoding="utf-8").read()]
    check("cf_no_edit 为空时正文也不许引用它（否则渲染成「（无数据）」）",
          not refs, "引用了但没数据：%s" % "、".join(refs))

print("\n⑦ 台账日口径必须闭合（10/23：重跑行 changed 留空 ⇒「照抄 8 天」静悄悄变 7 天）")
L = facts["ledger"]
check_same("日口径：照抄 + 偏离 + 未标注 = 提交日数",
           L["days_same"] + L["days_changed"] + L["days_unmarked"], L["days_with_submission"])
check_same("行口径：同样三类相加 = 有实交值的行数",
           L["rows_same"] + L["rows_changed"] + L["rows_unmarked"], L["rows_with_submission"])
check_same("偏离那一层再拆两档必须分干净：实质改口 + 取整级 = 偏离日数",
           L["days_changed_material"] + L["days_changed_rounding"], L["days_changed"])
check_same("真台账的未标注必须为 0（有未标注 = 有登记链路没搬 changed）", L["days_unmarked"], 0)
# 反证：从真台账取两个**各自那天的末行**，把其中一天的 changed 抹空（正是 10/23 那个 bug 的形状），
# ledger 块必须把它单列成未标注、而不是让照抄天数凭空少一天。
_p = os.path.join(ROOT, ".trash", "fake_changed_blank.csv")
with open(os.path.join(ROOT, "data", "submissions_log.csv")) as fh:
    _rd = csv.DictReader(fh)
    _hdr = list(_rd.fieldnames)
    _real = list(_rd)
_per_day = {}
for _r in _real:
    if _r.get("sub_price"):
        _d = _r.get("beijing_day") or _r.get("anchor_date")
        if _d and (_d not in _per_day or _r["run_at"] > _per_day[_d]["run_at"]):
            _per_day[_d] = _r
# 反证要"照抄那天的 changed 被抹掉"才有意义 ⇒ 挑一个 changed=0 的日子当被抹的那个，再配一个正常日
_same = sorted(k for k, r in _per_day.items() if r.get("changed") == "0")
_other = sorted(k for k in _per_day if k not in _same)[:1]
check("台账里存在 changed=0 的照抄日可用作反证素材", bool(_same) and bool(_other),
      "照抄日 %d 个、其它 %d 个" % (len(_same), len(_other)))
fake = [dict(_per_day[_same[0]]), dict(_per_day[_other[0]])]
fake[0]["changed"] = ""
with open(_p, "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=_hdr, restval="", extrasaction="ignore")
    w.writeheader()
    for _r in fake:
        w.writerow(_r)
try:
    Lf = report_facts.build(sub_log_path=_p)["ledger"]
    check_same("合成台账：被抹空的那天进了「未标注」", Lf["days_unmarked"], 1)
    check_same("合成台账：闭合式仍成立（少的一天看得见，不是凭空消失）",
               Lf["days_same"] + Lf["days_changed"] + Lf["days_unmarked"],
               Lf["days_with_submission"])
    check("被抹掉的那个照抄日**没有消失**：days_same 掉到 0、未标注升到 1（正是 bug 的形状）",
          Lf["days_same"] == 0 and Lf["days_unmarked"] == 1 and Lf["days_changed"] == 1,
          "days=%d same=%d changed=%d unmarked=%d"
          % (Lf["days_with_submission"], Lf["days_same"], Lf["days_changed"], Lf["days_unmarked"]))
finally:
    os.remove(_p)

print("\n⑧ 分布分位的标签必须与图同源（10/23 夜：`p25`/`p75` 实为十等分第 2/7 刀 = P20/P70）")
import statistics as _stat                                    # noqa: E402
import parse_settlement as ps                                 # noqa: E402
_f = report_facts._f
o8 = facts.get("official") or {}
d8 = o8.get("dist") or {}
if not d8:
    check("官方表不可用 ⇒ 本节跳过（不算通过）", False, "dist 为空")
else:
    import zipfile as _zf
    _z = _zf.ZipFile(ps.newest_table())
    _sst = ps.shared(_z)
    _rk = ps.rows(_z, ps.rank_sheet(ps.sheet_paths(_z)), _sst)
    _inv = {v: k for k, v in _rk[0].items()}
    _ser = sorted(_f(r[_inv["MAE"]]) for r in _rk[1:] if _f(r.get(_inv["MAE"])) is not None)

    def _pct_lin(data, p):                     # 第三条独立路径：线性插值，不用 statistics
        h = (len(data) - 1) * p / 100.0
        lo = int(h)
        return data[lo] + (h - lo) * (data[min(lo + 1, len(data) - 1)] - data[lo])

    check("p25/p75 = 真四分位（与线性插值复算差 ≤1e-9）",
          abs(d8["p25"] - _pct_lin(_ser, 25)) < 1e-9 and abs(d8["p75"] - _pct_lin(_ser, 75)) < 1e-9,
          "p25 %.5f vs %.5f ｜ p75 %.5f vs %.5f"
          % (d8["p25"], _pct_lin(_ser, 25), d8["p75"], _pct_lin(_ser, 75)))
    check("median 与四等分/十等分两条路都吻合",
          abs(d8["median"] - _pct_lin(_ser, 50)) < 1e-9, "median %.5f" % d8["median"])
    # 历史反证改用无并列合成序列。旧断言拿当前官方表反证"P20≠P25 且 P70≠P75"，
    # 但 405 队 MAE 大量并列时 P20 与 P25 会恰好相等（【1105】二者同为 2.43684211），
    # 于是随数据分布漂移而假红。口径修正的理由是分位数定义本身不同，与样本无关。
    _demo = [float(i) for i in range(1, 101)]
    _dq10 = _stat.quantiles(_demo, n=10, method="inclusive")
    _dq4 = _stat.quantiles(_demo, n=4, method="inclusive")
    check("反证：旧标签（十等分第 2/7 刀）不是四等分 P25/P75 ⇒ 口径修正的理由成立",
          abs(_dq4[0] - _dq10[1]) > 1e-9 and abs(_dq4[2] - _dq10[6]) > 1e-9,
          "P25=%.4f vs P20=%.4f ｜ P75=%.4f vs P70=%.4f"
          % (_dq4[0], _dq10[1], _dq4[2], _dq10[6]))
    check("顺序自洽：p10 < p25 < median < p75 < worst",
          d8["p10"] < d8["p25"] < d8["median"] < d8["p75"] < d8["worst"],
          "%.4f < %.4f < %.4f < %.4f" % (d8["p10"], d8["p25"], d8["median"], d8["p75"]))
    check("方法声明里写清了「四等分三刀」（引用分位数的人看得见口径）",
          "四等分" in d8["percentile_method"], d8["percentile_method"])

print("\n⑨ 缺日反推 + 名次原值口径（10/23：自评 9 天对官方 10 天；三队显示同为 1.7600）")
ss9 = facts["selfscore"]
inf = ss9.get("inferred_tail") or {}
if inf.get("ok"):
    check("反推只在官方恰好多一天时发生",
          ss9["n"] == facts["official"]["score_days"] == ss9["raw_n"] + 1,
          "自评补后 %d 天 = 反推前 %d + 1；官方 %s 天"
          % (ss9["n"], ss9["raw_n"], facts["official"]["score_days"]))
    check_same("四项恒等式（MAE/基准/RMSE/累计收益）全中才采用", inf["checks"],
               {"base": True, "cum": True, "mae": True, "rmse": True})
    raw9 = ps.selfscore(show=False)
    check("反推不写台账：直接跑 selfscore 仍是反推前的天数（anchor_log 一个字节没补）",
          raw9["n"] == ss9["raw_n"], "selfscore n=%d / raw_n=%d" % (raw9["n"], ss9["raw_n"]))
    mae_back = (sum(abs(x[4]) for x in raw9["days"]) + inf["err"]) / ss9["n"]
    check("反推日误差回代 ⇒ MAE 与官方一致（另一条路复算）",
          abs(mae_back - facts["official"]["values"]["mae"]) < 5e-4,
          "回代 %.6f vs 官方 %.6f" % (mae_back, facts["official"]["values"]["mae"]))
    _z9 = __import__("zipfile").ZipFile(ps.newest_table(quiet=True))
    _rk9 = ps.rows(_z9, ps.rank_sheet(ps.sheet_paths(_z9)), ps.shared(_z9))
    _o9 = ps._official_from_rank(_rk9)
    check("命令行报警器抽出的 03 总量与 official_block 同值（同一套反推前提）",
          _o9 is not None and _o9["score_days"] == facts["official"]["score_days"]
          and abs(_o9["values"]["mae"] - facts["official"]["values"]["mae"]) < 1e-12,
          "days=%s mae=%s" % (_o9 and _o9["score_days"], _o9 and _o9["values"]["mae"]))
else:
    check("官方表没有比台账多一天 ⇒ 本节不做反推（合法状态：等 02 表或表未落）",
          True, inf.get("reason", "无待结算日"))

print("\n⑨b 换月日记分真值必须**合约解析**（10/31：10/30 记分真值 Dec26 117.64，11/2 卡锚点 Jan27 113.43）")
import anchor as _anch9b                                     # noqa: E402
_st9b = ps.ice_settles()
if not _st9b:
    check("settle_long.csv 不可用 ⇒ 本节跳过（不算通过）", False, "data/raw/ice/settle_long.csv 空或缺")
else:
    check_same("锚点 114.88@10-29 反查 ⇒ 10/30 记分真值 = Dec26 117.64（官方就是按 Dec26 给这天记分）",
               ps.contract_settle("2026-10-30", "2026-10-29", 114.88, _st9b), (117.64, "Dec26"))
    check_same("锚点 110.80@10-29 反查 ⇒ 同一天取到 Jan27 113.43（证明真按合约取，不是恒取 Dec26）",
               ps.contract_settle("2026-10-30", "2026-10-29", 110.80, _st9b), (113.43, "Jan27"))
    check_same("锚点对不上任何合约 ⇒ 不猜，回落",
               ps.contract_settle("2026-10-30", "2026-10-29", 999.0, _st9b), (None, None))
    check_same("锚点为空 ⇒ 不猜，回落", ps.contract_settle("2026-10-30", "2026-10-29", None, _st9b), (None, None))
    check_same("锚点日为空 ⇒ 不猜，回落", ps.contract_settle("2026-10-30", "", 114.88, _st9b), (None, None))
    check_same("日报未覆盖的日子 ⇒ 回落（10/20 没有 ICE 日报）",
               ps.contract_settle("2026-10-20", "2026-10-19", 109.55, _st9b), (None, None))
    check_same("锚点日虽在日报里、但该日没有合约等于这个锚 ⇒ 不猜（不许拿错日的巧合当指纹）",
               ps.contract_settle("2026-10-30", "2026-10-09", 114.88, _st9b), (None, None))
    # 旧断言写于 11/2 结算尚未发布时，硬编码期望 (None, "Jan27")；settle_long.csv
    # 补进 11/02 的 Jan27=104.77 后自然失效。改成条件式：结算已发布就取日报真值、
    # 没发布才回落 None；两种状态都要求合约解析仍认出 Jan27（认错合约就会取到别的值）。
    _j27 = _st9b.get(("2026-11-02", "Jan27"))
    _got9b = ps.contract_settle("2026-11-02", "2026-10-30", 113.43, _st9b)
    check("11/2 合约解析仍认出 Jan27；结算已发布则取日报真值，未发布则回落 None（不猜）",
          _got9b == ((_j27, "Jan27") if _j27 is not None else (None, "Jan27")),
          "settle_long[Jan27]=%r  contract_settle=%r" % (_j27, _got9b))
    # §72⑥ 解法 A 收窄（队长 11/2 指令把"赛后"提前）：原断言"不许有 10/30 manual 行"无条件，
    # 而 §72⑧ 守卫实战后生产合法地写了这行 ⇒ 改成条件式——若有，值必须 == 113.43（Jan27），
    # 绝不许 117.64（Dec26，10/29 事故重演）；并锁记分真值仍 = 117.64，manual 行不许把它带跑。
    _man9b = _anch9b.load_manuals().get("2026-10-30")
    _tru9b = ps.settle_of("2026-10-30", "2026-10-29", 114.88, _st9b)
    check("anchor_log 的 2026-10-30 人工抄价（解法 A，条件式）：若无行 = 合法；若有，值必须 == 113.43"
          "（Jan27）、绝不许 117.64（Dec26 ⇒ 10/29 事故重演）；且 10/30 记分真值必须仍 = 117.64"
          "（settle_of 走合约解析，manual 行不得把它带跑）",
          (_man9b is None or abs(_man9b - 113.43) <= 0.005)
          and _tru9b[0] is not None and abs(_tru9b[0] - 117.64) <= 0.005,
          "manual=%r settle_of=%r" % (_man9b, _tru9b))
    print("  ── ⑨b-2 **卡侧**换月守卫（11/1 新增，docs/03 §72⑥）：污染态卡面与正确态逐位相同，只能靠它拦 ──")
    check_same("target_contract：10/30（含）之前 = Dec26", ps.target_contract("2026-10-30"), "Dec26")
    check_same("target_contract：11/2 起 = Jan27", ps.target_contract("2026-11-02"), "Jan27")
    check_same("target_contract：11/1（周日；也是北京 11/2 凌晨那个 UTC 日）同样判 Jan27 "
               "⇒ 日键的 8 小时歧义不会把守卫翻回旧合约", ps.target_contract("2026-11-01"), "Jan27")
    check_same("target_contract：day 为空 ⇒ None（不猜）", ps.target_contract(""), None)
    _ok9b, _msg9b = ps.roll_guard("2026-11-02", "2026-10-30", 113.43, _st9b)
    check("11/2 的卡喂 Jan27 113.43 ⇒ 通过，且 msg 带 ✓ 与合约名",
          _ok9b and "✓" in _msg9b and "Jan27" in _msg9b, _msg9b)
    _ok9b, _msg9b = ps.roll_guard("2026-11-02", "2026-10-30", 117.64, _st9b)
    check("11/2 的卡喂 Dec26 117.64 ⇒ 报警：ok=False、msg 以 !! 开头、给出应有值 113.43、点名 Dec26、差 4.21",
          (not _ok9b) and _msg9b.startswith("!!") and "113.43" in _msg9b
          and "Dec26" in _msg9b and "4.21" in _msg9b, _msg9b)
    _ok9b, _msg9b = ps.roll_guard("2026-10-30", "2026-10-29", 114.88, _st9b)
    check("10/30 的卡喂 Dec26 114.88（旧合约当道那几天）⇒ 通过：守卫不许把正确卡报成污染",
          _ok9b, _msg9b)
    _ok9b, _msg9b = ps.roll_guard("2026-10-30", "2026-10-29", 110.80, _st9b)
    check("10/30 的卡喂 Jan27 110.80 ⇒ 反向也拦（ok=False）", not _ok9b, _msg9b)
    _ok9b, _msg9b = ps.roll_guard("2026-11-02", "2026-10-20", 109.55, _st9b)
    check("ICE 日报没覆盖锚点日 ⇒ fail-open 但必须留痕（msg 含 未比对）",
          _ok9b and "未比对" in _msg9b, _msg9b)
    check_same("锚点值为空 ⇒ 不猜、不报警、不留痕",
               ps.roll_guard("2026-11-02", "2026-10-30", None, _st9b), (True, ""))
    _src9b = open(os.path.join(HERE, "daily.py"), encoding="utf-8").read()
    check("daily.live() 里确实接了这道守卫、且记分日按**北京日**给（防止将来重构把它悄悄摘掉）",
          'ps.roll_guard(dt.datetime.now(CN).strftime("%Y-%m-%d"), date, used)' in _src9b,
          "scripts/daily.py")
    _ss9b = ps.selfscore(show=False)
    # 11/05 修：台账涨到 19 个提交日、官方表只覆盖 17 记分日 ⇒ `report_facts` 的 `official.score_days`
    # /`values` **正确地**返回 None（拒绝编数，§76⑤ 那句"该族键不许进正文"就是它）。可这两条断言
    # 用 `%d` 和 `abs(None - x)` 直接**崩在模块级**——崩了等于把本节后面的断言全部带走，比报红糟糕得多。
    # 下面这个 None 守卫与同文件下面那个循环（`if not _k9b: continue`）同一个先例：状态缺 ⇒ 报红，不崩。
    _off9b = facts["official"]
    _sd9b, _vl9b = _off9b.get("score_days"), _off9b.get("values")

    def _near9b(a, b):
        return a is not None and b is not None and abs(a - b) <= 5e-4

    check("自评天数 = 官方最新表记分日数（不再靠 infer_tail 反推补日）",
          _ss9b["n"] == _sd9b,
          "自评 %s / 官方 %s%s" % (_ss9b["n"], _sd9b,
                                   "" if _sd9b is not None else "（表还没追上 ⇒ 官方侧无现数）"))
    check("自评五项与官方最新表逐位相同",
          _vl9b is not None and all(_near9b(_ss9b[k], _vl9b[c])
                                    for c, k in (("mae", "mae"), ("rmse", "rmse"),
                                                 ("mae_improve", "imp_mae"),
                                                 ("rmse_improve", "imp_rmse"),
                                                 ("cum_ret", "cum"))),
          "MAE %.4f / RMSE %.4f / 改进 %+.4f / 累计 %+.4f%% ｜官方侧 %s"
          % (_ss9b["mae"], _ss9b["rmse"], _ss9b["imp_mae"], _ss9b["cum"] * 100,
             "缺（表未覆盖到台账末日）" if _vl9b is None else "在"))
    # 同一本台账要能同时复现**三份**官方快照（13/14/15 日）——这是"基线对齐"那条改动的端到端证明
    for _p in ps.table_files()[-3:]:
        _z9b = __import__("zipfile").ZipFile(_p)
        _rk9b = ps.rows(_z9b, ps.rank_sheet(ps.sheet_paths(_z9b)), ps.shared(_z9b))
        _o9b = ps._official_from_rank(_rk9b)
        _k9b = _o9b and _o9b["score_days"]
        if not _k9b or _k9b > len(_ss9b["days"]):
            continue
        _rc9b = ps._recompute(sorted(_ss9b["days"])[:_k9b])
        check("《%s》%d 日口径：截断后自评 MAE/RMSE/累计收益逐位复现官方"
              % (__import__("os").path.basename(_p)[:12], _k9b),
              abs(_rc9b["mae"] - _o9b["values"]["mae"]) <= 5e-4
              and abs(_rc9b["rmse"] - _o9b["values"]["rmse"]) <= 5e-4
              and abs(_rc9b["cum"] - _o9b["values"]["cum_ret"]) <= 5e-4,
              "自评 %.4f/%.4f/%+.4f%% vs 官方 %.4f/%.4f/%+.4f%%"
              % (_rc9b["mae"], _rc9b["rmse"], _rc9b["cum"] * 100,
                 _o9b["values"]["mae"], _o9b["values"]["rmse"], _o9b["values"]["cum_ret"] * 100))

print("\n⑨c 逐日图与自评分必须**同一把尺**（10/31：fig5 旧实现拿 Yahoo 连续主力收盘当第三份事实源）")
import inspect as _insp9c                                          # noqa: E402
import make_figures as mf9c                                        # noqa: E402
_offv = facts["official"].get("values") or {}      # 11/05：【1104】三个占比全 1.0000 ⇒ 五项可能整块缺失
_offn = facts["official"].get("score_days")        # ⇒ 这些断言必须**报红**，不许 TypeError 把整节带走
_rec9c = mf9c.official_tables()[-1]
try:
    _led9c = mf9c.daily_ledger(_rec9c)
    _led_err9c = None
except (TypeError, ValueError) as _e9c:
    # 11/05 实测：第十八份表【1104】里我队三个占比全是 1.0000 ⇒ `days`（记分日数，靠占比反推）
    # 反推不唯一 ⇒ 官方侧给 None，而 `daily_ledger` 写的是 `int(rec["days"])` ⇒ TypeError。
    # 这里**不掩盖**：原样报红并点名是生产代码没兜住 None，但把后面那十几条断言救回来
    # （一次模块级崩溃会把整节 coverage 带走，那才是真的"出错看不见"）。
    _led9c, _led_err9c = [], "%s: %s" % (type(_e9c).__name__, _e9c)
check("daily_ledger 在最新官方表下必须能跑（`rec['days']` 读不出时要**报红/明确退出**，不许 int(None) 崩）",
      _led_err9c is None and _led9c is not None,
      _led_err9c or "出 %d 根逐日账" % len(_led9c))
check("daily_ledger 不再读 Yahoo 连续主力日线：那份是**第三份事实源**，"
      "「Yahoo 那天挂哪个合约」与「官方按哪个合约记分」在换月日会分家",
      "BZ_F_daily_max" not in _insp9c.getsource(mf9c.daily_ledger)
      .replace(mf9c.daily_ledger.__doc__ or "", ""),
      "函数体（去掉说明文字后）里仍出现 BZ_F_daily_max")
check("逐日图根数 = 官方最新表记分日数（从台账+结算源根出，不再从日线根）",
      _led_err9c is None and len(_led9c) == _offn,
      _led_err9c or ("图 %d 根 / 官方 %s 日" % (len(_led9c), _offn)))
_truth9c = {x[0]: (x[3], x[1]) for x in ps.selfscore(show=False)["days"]}
check("图上每一天的结算与照抄锚，与自评分逐位相同（同一个 settle_of，不会图对分错）",
      _led_err9c is None and len(_led9c) > 0 \
      and all(r["day"] in _truth9c and abs(r["settle"] - _truth9c[r["day"]][0]) < 1e-9
          and abs(r["anchor"] - _truth9c[r["day"]][1]) < 1e-9 for r in _led9c)
      and len(_led9c) == len(_truth9c),
      "图/评不一致：图 %d 根 / 评 %d 日；图上缺日 %s；同日值不符 %s" % (
          len(_led9c), len(_truth9c),
          [r["day"] for r in _led9c if r["day"] not in _truth9c],
          [r["day"] for r in _led9c if r["day"] in _truth9c
           and (abs(r["settle"] - _truth9c[r["day"]][0]) >= 1e-9
                or abs(r["anchor"] - _truth9c[r["day"]][1]) >= 1e-9)]))
check("fig5 的两道总量锁仍成立：Σ|实交−结算| = 官方 MAE×n，Σ|锚−结算| = 改进率反解基准×n",
      _led_err9c is None and mf9c.fig5_check(_rec9c, _led9c), "见上一行打印")
# 旧断言是 11/2 之前的临时哨兵，要求"换月日集合为空"；数据推进到 11 月后
# Dec26→Jan27 切换已经出现，正确判据是"切换点被标出，且每根非空合约都符合换月规则"。
_sw9c = [(i, _led9c[i]["day"], _led9c[i - 1]["contract"], _led9c[i]["contract"])
         for i in range(1, len(_led9c))
         if _led9c[i]["contract"] and _led9c[i - 1]["contract"]
         and _led9c[i]["contract"] != _led9c[i - 1]["contract"]]
check("换月日已在图上标出：相邻合约切换符合 target_contract 规则，非空合约日逐根对得上",
      _led_err9c is None and bool(_sw9c)
      and all(_led9c[i]["contract"] == ps.target_contract(_led9c[i]["day"])
              and _led9c[i - 1]["contract"] == ps.target_contract(_led9c[i - 1]["day"])
              for i in range(1, len(_led9c))
              if _led9c[i]["contract"] and _led9c[i - 1]["contract"]),
      "切换点：%r" % (_sw9c,))
_d30 = [r for r in _led9c if r["day"] == "2026-10-30"]
check("10/30 这根在图上是 Dec26 官方结算 117.64（不是 anchor_log 次日会被盖成的 Jan27 113.43）",
      len(_d30) == 1 and abs(_d30[0]["settle"] - 117.64) < 1e-9 and _d30[0]["contract"] == "Dec26",
      repr(_d30))

_trio = [1.759999999999998, 1.760000000000001, 1.7600000000000022]
check_same("原值口径：显示同为 1.7600 的三队仍是第 1/2/3 名",
           [report_facts.rank_at(_trio, x) for x in _trio], [1, 2, 3])
check_same("反证：旧的圆整口径会先把三队都并成 1.7600，再算成同一名（我方 141 被算成 140 的原因）",
           [1 + sum(1 for y in [round(z, 4) for z in _trio] if y < round(x, 4)) for x in _trio],
           [1, 1, 1])
_ra, _ = report_facts.rank_pair(_trio, 1.7599999237, 1.760000000000001, 1.673999)
check_same("浮点尾差：自算 MAE 直接回代会少算 1 名，用官方值对齐后回到第 2",
           (report_facts.rank_at(_trio, 1.7599999237), _ra), (1, 2))
if cf:
    check_same("真表：发布的名次 = 官方那一格（锚官方，不再拿并列簇首位当\"现算\"）",
               cf.get("rank_actual_calc"), facts["official"]["values"]["mae_rank"])
    check("真表：名次检查位为 True（严格口径与官方的差必须全被 1e-9 并列带解释）",
          cf.get("rank_check_ok") is True,
          "严格=%s 官方=%s 并列带=%s" % (cf.get("rank_strict"),
                                        facts["official"]["values"]["mae_rank"], cf.get("rank_tie_noise")))
    check_same("真表：反事实名次 = 现值名次 − 稳定差值（两端同锚，不许 66→45 与官方 65 并存）",
               cf.get("rank"), cf.get("rank_actual_calc") - cf.get("names"))

# 【1103】撞出的形状：官方把差 1e-14 的两队判并列，而 10/23 把差 4e-15 的三队给了顺序名次
# ⇒ 没有一条纯数值规则能同时命中两份表，所以只锚"能解释的差"，解释不了照旧报警。
_raw11 = [1.0, 1.92411764705882, 1.92411764705883, 1.95, 2.0]
_off11 = 1.92411764705883
_ra11 = report_facts.rank_at(_raw11, _off11)          # 严格口径 ⇒ 把 …82 那支算在我们前面
_rk11 = report_facts.rank_at(_raw11, 1.87)            # 反事实那一档
now11, cfr11, ok11, ties11, note11 = report_facts.rank_anchor(_raw11, _ra11, _rk11, _ra11 - 1, _off11)
check_same("正例（【1103】形状）：差的名次全落在 1e-9 并列带 ⇒ 锚官方、检查位 True、\"值多少名次\"不变",
           (now11, cfr11, ok11, ties11, _ra11 - _rk11),
           (_ra11 - 1, _ra11 - 1 - (_ra11 - _rk11), True, 1, 1))
now11b, cfr11b, ok11b, ties11b, note11b = report_facts.rank_anchor(_raw11, _ra11, _rk11, 1, _off11)
check("反证（解释不了的差，10/23 那类）：差 2 名而并列带只有 1 支 ⇒ 仍报警、不锚、名次原样退回",
      ok11b is False and (now11b, cfr11b) == (_ra11, _rk11) and "停信本块" in note11b,
      "ok=%s 名次=(%s,%s) 并列带=%s 说明=%s" % (ok11b, now11b, cfr11b, ties11b, note11b[:46]))

print("\n⑩ 综合分：官方公式逐队复现 + 分项贡献（10/27 新表起）")
import math as _math                                          # noqa: E402
sc = (facts.get("official") or {}).get("score") or {}
if not sc.get("available"):
    check("官方表无总分列 ⇒ 本节跳过（不算通过）", False, "score 块为空")
else:
    import zipfile as _zf10
    _z10 = _zf10.ZipFile(ps.newest_table(quiet=True))
    _rk10 = ps.rows(_z10, ps.rank_sheet(ps.sheet_paths(_z10)), ps.shared(_z10))
    _hdr10 = {v: k for k, v in _rk10[0].items()}
    _rows10 = _rk10[1:]
    check_same("12 项权重合计 = 1", round(sum(sc["weights"].values()), 12), 1.0)
    _ranked = [r for r in _rows10 if ps.f(r.get(_hdr10.get("综合排名") or "")) is not None]
    check("复现范围 = 官方给出综合排名的队数（当前 312 / 405）",
          sc["score_check"]["teams_checked"] == sc["qualified"] == len(_ranked),
          "%s 队入榜 / %s 队" % (len(_ranked), len(_rows10)))
    check("逐队总分 0 误差、逐队名次 0 误差（口径理解正确才敢引用）",
          sc["score_check"]["ok"] and sc["score_check"]["score_mismatch"] == 0
          and sc["score_check"]["rank_mismatch"] == 0, str(sc["score_check"]))
    _me10 = next((r for r in _rows10 if r.get("A") == ps.TEAM), None)
    z10 = {}
    for zh in sc["weights"]:
        _col = _hdr10[zh + "_排名"]
        _vs = [ps.f(r.get(_col)) for r in _rows10 if ps.f(r.get(_col)) is not None]
        z10[zh] = 60 + 40 * (max(_vs) - ps.f(_me10.get(_col))) / (max(_vs) - min(_vs))
    _total10 = sum(sc["weights"][zh] * z10[zh] for zh in sc["weights"])
    check("独立复算我方总分 == 官方总分（≤1e-9）",
          abs(_total10 - facts["official"]["values"]["score"]) <= 1e-9,
          "复算 %.6f 官方 %.6f" % (_total10, facts["official"]["values"]["score"]))
    check("名次一致（我方）", sc["our"]["rank"] == facts["official"]["values"]["score_rank"],
          "%s vs %s" % (sc["our"]["rank"], facts["official"]["values"]["score_rank"]))
    _badc = [k for k, mv in sc["our"]["metrics"].items()
             if abs(mv["contrib"] - mv["weight"] * mv["z"]) > 1e-9]
    check("每条 contrib == weight × z（12 条全查）", not _badc, "、".join(_badc) or "0 条不符")
    check("分项贡献相加 == 总分（差 ≤1e-9）",
          abs(sc["our"]["contrib_total"] - _total10) <= 1e-9, "%.6f" % sc["our"]["contrib_total"])
    g1 = sc["gaps"].get("gap_to_1")
    if g1:
        check("与 #1 的分差 = #1总分 − 我方总分，且 12 条分项差可加",
              abs(g1["gap"] - (g1["score"] - _total10)) <= 1e-9
              and abs(sum(g1["components"].values()) - g1["gap"]) <= 1e-9,
              "gap=%.6f 分项和=%.6f" % (g1["gap"], sum(g1["components"].values())))
    g2 = sc["gaps"].get("gap_to_2")
    if g2:
        check("与 #2 的分差与分项和一致", abs(sum(g2["components"].values()) - g2["gap"]) <= 1e-9,
              "gap=%.6f" % g2["gap"])
    _mm = sc["our"]["metrics"]["mae_improve"]
    _vs = [ps.f(r.get(_hdr10["MAE较基准改进率_排名"])) for r in _rows10
           if ps.f(r.get(_hdr10["MAE较基准改进率_排名"])) is not None]
    check("边际每名 = w×40/(max−min)（10% 指标约 0.0099 分/名）",
          abs(_mm["marginal_per_rank"] - 0.10 * 40 / (max(_vs) - min(_vs))) < 1e-12,
          "%.6f" % _mm["marginal_per_rank"])
    q10 = sc["qualification"]
    check_same("最终资格线 = ceil(TOTAL_SCORE_DAYS × 80%) 天",
               q10["min_valid_days_final"],
               int(_math.ceil(0.8 * report_facts.TOTAL_SCORE_DAYS)))
    check("我方有效天数 == 表内记分日数（当前 12/12，一天没缺）",
          q10["our_valid_days"] == facts["official"]["score_days"],
          "our_valid=%s / score_days=%s" % (q10["our_valid_days"], facts["official"]["score_days"]))
    en10 = facts["derived"]["endgame"]
    check_same("可控日 = TOTAL_SCORE_DAYS − 表内天数 − 表后已锁的那一天（不许 int−None 崩）",
               _offn is not None and en10["controllable_days"] ==
               max(0, report_facts.TOTAL_SCORE_DAYS - _offn - en10["submitted_ahead"]),
               True)
    check("表后已交的天数被识别为不可控（10/28 提交后 left 从 5 减到 4）",
          (en10["submitted_ahead"] == 0 or
           (en10["last_submission_day"] or "") > facts["official"]["table_date"]),
          "last=%s table=%s ahead=%s" % (en10["last_submission_day"],
                                         facts["official"]["table_date"], en10["submitted_ahead"]))
    # 11/6（docs/03 §83）：`submitted_ahead` 旧版是布尔、却被 `controllable_days = left − ahead`
    # 当数字用。表只落后一天时恰好相等 ⇒ 类型错被掩盖；这里改成**独立数一遍日期**来钉语义。
    _after_tbl = sum(1 for d in _per_day
                     if d > (facts["official"].get("table_date") or "9999"))
    check_same("submitted_ahead == 台账里晚于表日的提交日**个数**（不是 0/1 布尔）",
               en10["submitted_ahead"], _after_tbl)
    check_same("ledger.days_after_table 与 endgame.submitted_ahead 同源同值",
               L["days_after_table"], en10["submitted_ahead"])
    check("终局名次/总分与 official.score 同源", en10["score_rank"] == sc["our"]["rank"]
          and abs(en10["score"] - _total10) <= 1e-9,
          "rank=%s score=%.6f" % (en10["score_rank"], en10["score"]))

# ── ⑪ P0 回归：第十八份表（17 记分日 ⇒ left = TOTAL_SCORE_DAYS − n = 0）那一天的形状 ──
# 旧 bug：`if left > 0` 在 left=0 时整块跳过 ⇒ derived.endgame.* 全部键消失、01/03/11/A3 的
# 14 处引用变未知键；而登记的第二收法 `left >= 0` 会让两个 ÷left 当场 ZeroDivisionError。
# 这里把 TOTAL_SCORE_DAYS 临时挪到"表内记分日数"复现 left=0（不碰真实表，finally 必还原）。
print("\n⑪ left=0 收官态回归（P0：endgame 块恒写 + 两个 ÷left 键 None）")
_tsd = report_facts.TOTAL_SCORE_DAYS
check("最新官方表应给得出记分日数（11/05【1104】读不出 ⇒ 本节退用**自评天数**复现 left=0 的形状，"
      "但官方侧现数确实是缺的）", _offn is not None, "score_days=%r" % _offn)
# 11/05：`_offn` 为 None 时不能再赋给 TOTAL_SCORE_DAYS——`TOTAL_SCORE_DAYS * 0.8` 会 TypeError
# （那节测的是 **left=0 的形状**，用一个拿不到数的 n 反而测不到东西）。
report_facts.TOTAL_SCORE_DAYS = _offn if _offn is not None else _ss9b["n"]
    # 退路用**自评天数**（今天 = 18，本地台账+官方结算都齐）而不是硬编 17：这一节测的是
    # `left = TOTAL_SCORE_DAYS − n = 0` 那个形状，喂错 n 会连测三个假红（我第一版就踩了）
try:
    _f0 = report_facts.build()
    _en0 = (_f0.get("derived") or {}).get("endgame")
    check("left=0 时 build() 不抛 ZeroDivisionError", True)
    check("left=0 时 endgame 块仍写出（不再整块消失）", _en0 is not None)
    if _en0 is not None:
        check("left=0 ⇒ left 键 = 0", _en0.get("left") == 0, "left=%r" % _en0.get("left"))
        check("left=0 ⇒ daily_max_to_line8 = None（无定义，非报错非旧值）",
              _en0.get("daily_max_to_line8") is None, "got=%r" % _en0.get("daily_max_to_line8"))
        check("left=0 ⇒ ratio_to_pit = None", _en0.get("ratio_to_pit") is None,
              "got=%r" % _en0.get("ratio_to_pit"))
        check("left=0 ⇒ budget/line8/score_* 键仍在（可渲染、不被整块带走）",
              "budget" in _en0 and "line8" in _en0 and "score_rank" in _en0)
except ZeroDivisionError as _e:
    check("left=0 时 build() 不抛 ZeroDivisionError", False, repr(_e))
finally:
    report_facts.TOTAL_SCORE_DAYS = _tsd

print("ALL PASS（0 项失败）" if not FAIL else "!! 失败 %d 项: %s" % (len(FAIL), FAIL))
sys.exit(1 if FAIL else 0)
