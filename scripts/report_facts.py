#!/usr/bin/env python3
"""report_facts.py：报告的**事实源**（10/22 P1-1）。

为什么要它：报告的每个数字原本是手写进 `docs/报告/sections/*.md` 的，而事实每周都在变
（记分日 5→6→7、官方表一份份落地、代码行数天天涨）。10/18 那次"报告口径同步"手工改了
九处同步面、写了整整一节 `docs/03 §56`；到 10/22 已经又落后两天 —— 这是**结构性**问题，
不是又忘了改一次。本脚本把"能从证据现算的东西"全算出来、写进一个 JSON，并给出
每一条的**出处命令**，让 `build_report.py` 装配时替换 `{{KEY}}`，并校验报告里出现的历史
数字是不是已经过期。

三条纪律（与项目一贯口径一致）：
  ① **只算不改**：本脚本不写任何提交台账、不动 `daily.py`/`anchor.py`/`scorer.py`/`measured.json`。
  ② **每条事实带出处**：`sources` 里写清这条数从哪个文件/命令来，便于评委与时自己复核。
  ③ **算不出来就报 null 并给理由**，绝不填一个"看起来对"的数（`docs/03 §10` 的教训：
     "没核 ≠ 通过"）。

用法：
  python3 scripts/report_facts.py                # 现算 → 写 docs/报告/facts.json，并打印
  python3 scripts/report_facts.py --check        # 只比对新旧，不写文件；有变化则退出码 1
  python3 scripts/report_facts.py --json         # 只打印 JSON
"""
import csv
import json
import math
import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parse_settlement as ps  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "报告", "facts.json")

# 终局算术的两个前提常量（改动必须在 docs/03 有出处，不许就地改数）
TOTAL_SCORE_DAYS = 20          # 初赛记分日总数：docs/02「为期 20 个交易日」；日历 10/12–11/06 共 20 个工作日。
                               # 旧值 17 是「表内记分日」误当「总数」⇒ 18 天表下 score_days 反推失败、
                               # endgame 出 left=-1 / controllable_days=16 等假数。与 parse_settlement 同一常量。
PIT_BEST_DAILY_MAE = 1.1233    # 483 天 PIT 重放最好一档的日均误差（docs/03 §35）

# 官方 03 表里我们关心的列（键 = 官方表头，值 = 事实名）
OFFICIAL = {
    "总分": "score", "综合排名": "score_rank",
    "MAE": "mae", "MAE_排名": "mae_rank",
    "RMSE": "rmse", "RMSE_排名": "rmse_rank",
    "MAE较基准改进率": "mae_improve", "MAE较基准改进率_排名": "mae_improve_rank",
    "RMSE较基准改进率": "rmse_improve", "RMSE较基准改进率_排名": "rmse_improve_rank",
    "累计收益率": "cum_ret", "累计收益率_排名": "cum_ret_rank",
    "Accuracy": "accuracy", "Accuracy_排名": "accuracy_rank",
    "Macro-F1": "macro_f1", "Macro-F1_排名": "macro_f1_rank",
    "Micro-F1_排名": "micro_f1_rank",
    "Weighted-F1": "weighted_f1", "Weighted-F1_排名": "weighted_f1_rank",
    "Weighted-recall_排名": "w_recall_rank",
    "MCC": "mcc", "MCC_排名": "mcc_rank",
    "盈利交易日占比": "profit_day_ratio", "盈利交易日占比_排名": "profit_day_rank",
    "最大连续亏损天数": "max_losing_streak", "最大连续亏损天数_排名": "max_losing_streak_rank",
    "最大回撤": "max_drawdown", "最大回撤_排名": "max_drawdown_rank",
    "正常交易占比": "normal_trade_ratio", "正常交易占比_排名": "normal_trade_rank",
    "主动交易占比": "active_ratio", "主动交易占比_排名": "active_ratio_rank",
    "有效提交占比": "valid_submit_ratio", "有效提交占比_排名": "valid_submit_rank",
    "主动交易天数": "active_days", "有效提交天数": "valid_submit_days",
}

# 官方权重（docs/权重和记分规则/权重.xls + 记分规则.txt，10/27 公布）
SCORE_WEIGHTS = {
    "Accuracy": 0.05, "Macro-F1": 0.05, "Weighted-F1": 0.05, "MCC": 0.05,
    "MAE较基准改进率": 0.10, "RMSE较基准改进率": 0.10,
    "累计收益率": 0.10, "盈利交易日占比": 0.10,
    "最大连续亏损天数": 0.10, "最大回撤": 0.10,
    "正常交易占比": 0.10, "有效提交占比": 0.10,
}
SCORE_KEYS = {
    "Accuracy": "accuracy", "Macro-F1": "macro_f1", "Weighted-F1": "weighted_f1",
    "MCC": "mcc", "MAE较基准改进率": "mae_improve", "RMSE较基准改进率": "rmse_improve",
    "累计收益率": "cum_ret", "盈利交易日占比": "profit_day_ratio",
    "最大连续亏损天数": "max_losing_streak", "最大回撤": "max_drawdown",
    "正常交易占比": "normal_trade_ratio", "有效提交占比": "valid_submit_ratio",
}


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _i(v):
    x = _f(v)
    return None if x is None else int(round(x))


def code_stats():
    """自研代码规模（A6.1 那个"写死就会过期"的数）。"""
    d = os.path.join(ROOT, "scripts")
    py = sorted(f for f in os.listdir(d) if f.endswith(".py"))
    lines = 0
    for f in py:
        with open(os.path.join(d, f), encoding="utf-8") as fh:
            lines += sum(1 for _ in fh)
    sh = os.path.join(d, "daily_run.sh")
    sh_lines = 0
    if os.path.exists(sh):
        with open(sh, encoding="utf-8") as fh:
            sh_lines = sum(1 for _ in fh)
    per_file = {}
    for f in py:
        with open(os.path.join(d, f), encoding="utf-8") as fh:
            per_file[f] = sum(1 for _ in fh)
    return {"py_files": len(py), "py_lines": lines, "sh_lines": sh_lines,
            "total_lines": lines + sh_lines, "per_file": per_file}


def per_file_staleness(facts):
    """A6.3 那张表里登记的行数 vs 实际行数（前面几轮靠人肉对，现在自动对）。"""
    sec = os.path.join(ROOT, "docs", "报告", "sections", "A6-代码清单与复现.md")
    if not os.path.exists(sec):
        return None, []
    import re
    reg = {}
    with open(sec, encoding="utf-8") as fh:
        for line in fh:
            # 只认**写死的**行数。10/22 起 A6.3 那张表已经改成 `{{code.per_file.x}}` 占位符
            # （由本脚本现算），那种行不该再被当成"登记值"来比对，否则每次都报假过期。
            m = re.match(r"\| `([\w_]+\.py)` \| (\d+) \|", line)
            if m:
                reg[m.group(1)] = int(m.group(2))
    per = facts["code"]["per_file"]
    # 只对"有写死值"的脚本对账：`{{...}}` 占位符的行不在 reg 里（已绑定事实源，不会过期）。
    bad = [(k, reg[k], per.get(k)) for k in reg if per.get(k) != reg[k]]
    return len(reg), bad


def official_score_block(rk):
    """官方综合分**逐队复算**（10/27 起才有）。

    记分规则（`docs/权重和记分规则/记分规则.txt`）：
      对每个指标 j，令 Yij = 队伍 i 在该指标上的名次，则
        Zij = 60 + 40 × [max(Y·j) − Yij] / [max(Y·j) − min(Y·j)]
      总分 = Σ_j Wj × Zij
    `max/min` 取**该指标排名列在全体 405 队上的实际极值**（不同指标不一样：
    Accuracy 386/1、盈利日 356/1、有效提交 375/1…），不是全局 405/1；总排名只对
    `综合排名` 非空的队伍算（本表 312 队）。

    本函数同时做两项**自校验**：逐队总分对官方 `总分` 的误差、逐队名次对官方
    `综合排名` 的误差。任一不匹配就写进 `score_check`，正文不许在这种情况下引用本块。
    """
    if not rk or len(rk) < 2:
        return None
    hdr = {v: k for k, v in rk[0].items()}
    rows = rk[1:]
    if not hdr.get("总分") or not hdr.get("综合排名"):
        return None
    meta = {}
    for zh in SCORE_WEIGHTS:
        rc = hdr.get(zh + "_排名")
        if not rc:
            return None
        vs = [_f(r.get(rc)) for r in rows]
        vs = [x for x in vs if x is not None]
        if not vs:
            return None
        meta[zh] = {"col": rc, "min": min(vs), "max": max(vs), "n": len(vs)}

    def z(zh, r):
        m = meta[zh]
        v = _f(r.get(m["col"]))
        if v is None or m["max"] == m["min"]:
            return None
        return 60 + 40 * (m["max"] - v) / (m["max"] - m["min"])

    totals, calc_ranks = {}, {}
    qual = [r for r in rows if _f(r.get(hdr["综合排名"])) is not None]
    for r in rows:
        zs = {zh: z(zh, r) for zh in SCORE_WEIGHTS}
        if all(v is not None for v in zs.values()):
            totals[r.get("A")] = sum(SCORE_WEIGHTS[zh] * zs[zh] for zh in SCORE_WEIGHTS)
    for r in qual:
        t = totals.get(r.get("A"))
        if t is not None:
            calc_ranks[r.get("A")] = 1 + sum(1 for x in qual
                                             if totals.get(x.get("A")) is not None
                                             and totals[x.get("A")] > t + 1e-12)
    bad_score, bad_rank = [], []
    for r in qual:
        t, off = totals.get(r.get("A")), _f(r.get(hdr["总分"]))
        if off is None or t is None or abs(t - off) > 1e-9:
            bad_score.append({"team": r.get("A"), "calc": t, "official": off})
        rr, given = calc_ranks.get(r.get("A")), _f(r.get(hdr["综合排名"]))
        if rr is None or given is None or int(round(given)) != rr:
            bad_rank.append({"team": r.get("A"), "calc": rr, "official": given})
    me = next((r for r in rows if r.get("A") == ps.TEAM), None)
    if me is None:
        return None
    myz = {zh: z(zh, me) for zh in SCORE_WEIGHTS}
    mine = {
        "team": ps.TEAM,
        "score": totals.get(ps.TEAM),
        "rank": int(round(_f(me.get(hdr["综合排名"])))) if _f(me.get(hdr["综合排名"])) is not None else None,
        "rank_calc": calc_ranks.get(ps.TEAM),
        "score_official": _f(me.get(hdr["总分"])),
        "metrics": {},
    }
    for zh, w in SCORE_WEIGHTS.items():
        rk_v = _f(me.get(meta[zh]["col"]))
        mine["metrics"][SCORE_KEYS[zh]] = {
            "col": zh, "weight": w, "rank": int(round(rk_v)) if rk_v is not None else None,
            "z": myz[zh], "contrib": (w * myz[zh]) if myz[zh] is not None else None,
            "tie": sum(1 for r in rows if _f(r.get(meta[zh]["col"])) is not None
                       and rk_v is not None and round(_f(r.get(meta[zh]["col"])), 6) == round(rk_v, 6)),
            "marginal_per_rank": w * 40 / (meta[zh]["max"] - meta[zh]["min"]),
            "headroom_to_100": (w * (100 - myz[zh])) if myz[zh] is not None else None,
        }
    mine["contrib_total"] = sum(v["contrib"] for v in mine["metrics"].values()
                                if v["contrib"] is not None)
    top = sorted(qual, key=lambda r: _f(r.get(hdr["综合排名"])) or 1e9)[:3]
    top_out = [{"team": r.get("A"),
                "rank": int(round(_f(r.get(hdr["综合排名"])))),
                "score": _f(r.get(hdr["总分"])),
                "metrics": {SCORE_KEYS[zh]: _f(r.get(meta[zh]["col"])) for zh in SCORE_WEIGHTS}}
               for r in top]
    gaps = {}
    for pos in (0, 1):
        if pos >= len(top) or top[pos].get("A") == ps.TEAM:
            continue
        other = top[pos]
        comp = {}
        for zh, w in SCORE_WEIGHTS.items():
            oz = z(zh, other)
            if oz is not None and myz[zh] is not None:
                comp[SCORE_KEYS[zh]] = w * (oz - myz[zh])
        gaps["gap_to_%d" % (pos + 1)] = {
            "team": other.get("A"), "score": _f(other.get(hdr["总分"])),
            "gap": (_f(other.get(hdr["总分"])) - totals.get(ps.TEAM))
            if _f(other.get(hdr["总分"])) is not None else None,
            "components": comp,
        }
    days = ps.score_days_from_rank(rk)
    valid_ratio = _f(me.get(hdr["有效提交占比"])) if hdr.get("有效提交占比") else None
    # 观测到的入榜门槛：本表把 312 队排进总名次，最低有效提交占比 0.6667（8/12）；
    # 正式规则说**初赛总交易日 80%** 才进最终总排名（17 天 ⇒ 至少 14 天）⇒ 两者不是一回事，
    # 只登记、不把中间表的门槛当成最终规则。
    q_ratio = sorted({round(_f(r.get(hdr["有效提交占比"])), 6) for r in qual
                      if _f(r.get(hdr["有效提交占比"])) is not None})
    nq_ratio = sorted({round(_f(r.get(hdr["有效提交占比"])), 6) for r in rows
                       if _f(r.get(hdr["综合排名"])) is None
                       and _f(r.get(hdr["有效提交占比"])) is not None})
    out = {
        "available": True,
        "formula": "Zij = 60 + 40*(max(Y·j)-Yij)/(max(Y·j)-min(Y·j))；总分 = Σ Wj*Zij",
        "weights": dict(SCORE_WEIGHTS),
        "score_days": days,
        "teams": len(rows),
        "qualified": len(qual),
        "our": mine,
        "top": top_out,
        "gaps": gaps,
        "score_check": {"teams_checked": len(qual), "score_mismatch": len(bad_score),
                        "rank_mismatch": len(bad_rank), "ok": not bad_score and not bad_rank,
                        "sample_mismatch": (bad_score + bad_rank)[:3]},
        "qualification": {
            "rule": "有效提交占比低于初赛总交易日 80% 不进最终总排名",
            "total_days": TOTAL_SCORE_DAYS,
            "min_valid_days_final": int(math.ceil(TOTAL_SCORE_DAYS * 0.8)),
            "our_valid_days": int(round(valid_ratio * days)) if valid_ratio is not None and days else None,
            "our_valid_ratio": valid_ratio,
            "observed_qualified_min_ratio": q_ratio[0] if q_ratio else None,
            "observed_excluded_max_ratio": nq_ratio[-1] if nq_ratio else None,
            "excluded": len(rows) - len(qual),
        },
    }
    return out


def official_block():
    try:
        tbl = ps.newest_table()
        z = zipfile.ZipFile(tbl)
        sst = ps.shared(z)
        sp = ps.sheet_paths(z)
        rk = ps.rows(z, ps.rank_sheet(sp), sst)
    except Exception as e:                                   # 没表/表坏 ⇒ 报 null，不猜
        return {"available": False, "error": str(e)}
    if not rk:
        return {"available": False, "error": "排名表为空"}
    hdr = rk[0]
    me = [r for r in rk if r.get("A") == ps.TEAM]
    if not me:
        return {"available": False, "error": "表里没有我方 %s" % ps.TEAM}
    me = me[0]
    vals = {}
    for zh, key in OFFICIAL.items():
        col = next((k for k, v in hdr.items() if v == zh), None)
        if col is None:
            continue
        raw = me.get(col)
        vals[key] = _i(raw) if key.endswith(("_rank", "_days")) or key in (
            "active_days", "valid_submit_days") else _f(raw)
    # 10/27 起官方只发**占比**（"主动交易/有效提交统一改为占统计期总交易日的比例"），
    # 而报告里一批引用是"天"口径（"有效提交 N 天"）⇒ 由 占比×记分日数 还原成整数天。
    # 占比本来就是 天/总天数，乘回去必为整数；差得远说明表的口径变了，宁可空着也不猜。
    _sd = ps.score_days_from_rank(rk)
    for _rkey, _dkey in (("valid_submit_ratio", "valid_submit_days"),
                         ("active_ratio", "active_days")):
        if vals.get(_dkey) is None and vals.get(_rkey) is not None and _sd:
            vals[_dkey] = int(round(vals[_rkey] * _sd))
    # 同值队数：报告纪律"写第 X 名必须同写同值队数"，以前每次换表都手算一遍 ⇒ 现算
    inv = {v: k for k, v in hdr.items()}
    tie, dist = {}, {}
    for zh, key in OFFICIAL.items():
        if key.endswith("_rank"):
            continue        # 名次列本身不参与"同值队数"；active/valid 两个天数列**要**算（12 章那条纪律要用）
        col = inv.get(zh)
        if not col or vals.get(key) is None:
            continue
        mine_r = round(vals[key], 6)
        tie[key] = sum(1 for r in rk[1:]
                       if _f(r.get(col)) is not None and round(_f(r.get(col)), 6) == mine_r)
    # 天数列没有对应列 ⇒ 用同一占比列的"同值队数"（天=占比×总天数，一一对应）
    for _zh, _rkey, _dkey in (("有效提交占比", "valid_submit_ratio", "valid_submit_days"),
                              ("主动交易占比", "active_ratio", "active_days")):
        _col = inv.get(_zh)
        if _col and vals.get(_rkey) is not None:
            _mr = round(vals[_rkey], 6)
            tie[_dkey] = sum(1 for r in rk[1:]
                             if _f(r.get(_col)) is not None and round(_f(r.get(_col)), 6) == _mr)
    mae_col = inv.get("MAE")
    series = sorted((_f(r.get(mae_col)) for r in rk[1:] if _f(r.get(mae_col)) is not None))
    if len(series) >= 10:
        import statistics as st
        q = st.quantiles(series, n=10, method="inclusive")
        # 十等分只有 10%…90% 九刀，**没有 25% 和 75% 那一刀**：旧版把 q[1]/q[6]（=P20/P70）标成 p25/p75，
        # 于是事实源与 fig9（真四等分）对不上。⇒ 四分位另取一刀，标签与图必须同源。
        q4 = st.quantiles(series, n=4, method="inclusive")
        dist = {"n": len(series),
                "best": series[0], "rank8": series[7], "worst": series[-1],
                "p10": q[0], "p25": q4[0], "median": q4[1], "p75": q4[2],
                "percentile_method": "statistics.quantiles(method='inclusive')；"
                                     "p10 = 十等分第 1 刀，p25/median/p75 = 四等分三刀"}
        base = facts_base_guess(vals)
        if base is not None:
            hit = [i + 1 for i, x in enumerate(series) if round(x, 4) == round(base, 4)]
            if hit:
                dist["base_cell_value"] = base
                dist["base_cell_teams"] = len(hit)
                dist["base_cell_rank_from"] = hit[0]
                dist["base_cell_rank_to"] = hit[-1]
    days = ps.score_days_from_rank(rk)
    out = {
        "available": True,
        "table": os.path.basename(tbl),
        # 补零成 ISO `YYYY-MM-DD`：ledger.last_submission_day 与各 `days` 都是补零串，
        # 不补零时 `"2026-11-03" > "2026-11-2"` 会判 False（'0'<'2'），把"表后已交的那天"
        # 误算成可控（submitted_ahead/controllable_days 错），11/3 结算入库后还会把 `x[0] <= cut`
        # 的表内/表后切分筛错。补零后字典序 == 时间序。
        "table_date": "%d-%02d-%02d" % ps.table_date(tbl),
        "teams": len(rk) - 1,
        "score_days": vals.get("valid_submit_days") or vals.get("active_days") or days,
        "values": vals,
        "tie": tie,
        "dist": dist,
    }
    sb = official_score_block(rk)
    if sb:
        out["score"] = sb
    return out


def facts_base_guess(vals):
    """官方基准 MAE = 我方 MAE / (1 − 改进率)；改进率缺失时返回 None（不猜）。"""
    if vals.get("mae") and vals.get("mae_improve") not in (None, 1):
        return vals["mae"] / (1 - vals["mae_improve"])
    return None


def base_check(tbl_path=None):
    """官方基准的**恒等性**现算：改进率 = 1 − 我方/基准 ⇒ 同一份表里 405 队应当反解出**同一个**基准。
    给出 MAE/RMSE 两列反解的最小值、最大值、极差与众数队数——极差不接近 0 就说明官方口径变了或公式读错了。
    10/22 那次把 `/(1+imp)` 当成定义式，正是靠这条检查才能当场抓住（docs/03 §63②）。"""
    try:
        tbl = tbl_path or ps.newest_table(quiet=True)
        z = zipfile.ZipFile(tbl)
        sst = ps.shared(z)
        rk = ps.rows(z, ps.rank_sheet(ps.sheet_paths(z)), sst)
    except Exception:
        return None
    if not rk or len(rk) < 2:
        return None
    inv = {v: k for k, v in rk[0].items()}
    out = {}
    for tag, (mc, ic) in {"mae": ("MAE", "MAE较基准改进率"),
                          "rmse": ("RMSE", "RMSE较基准改进率")}.items():
        cm, ci = inv.get(mc), inv.get(ic)
        if not cm or not ci:
            continue
        vals = []
        for r in rk[1:]:
            try:
                m, i = float(ps.f(r.get(cm))), float(ps.f(r.get(ci)))
            except (TypeError, ValueError):
                continue
            if i != 1:
                vals.append(round(m / (1 - i), 6))
        if not vals:
            continue
        cnt = {}
        for x in vals:
            cnt[x] = cnt.get(x, 0) + 1
        mode = max(cnt, key=cnt.get)
        out[tag] = {"n": len(vals), "min": min(vals), "max": max(vals),
                    "spread": round(max(vals) - min(vals), 6), "mode": mode,
                    "mode_teams": cnt[mode]}
    return out or None


def _agg(days):
    """逐日元组 → 官方那五个读数。算法与 `parse_settlement.selfscore` 逐字相同（同一段公式的第二次实现）。

    为什么要自己聚合而不是直接用 selfscore 的返回值：**官方表只覆盖到 `table_date`，
    而本地台账里比它更晚的日子（结算已抓到、还没进表）也在 selfscore 的样本里**。
    10/23 实测：台账 n=9、表 n=8 ⇒ 直接把 selfscore 的均值当"我们的自评"就和官方的 1.4900 对不上，
    恒等式报警器会以为口径坏了。所以这里钉死"表内子集"做恒等式，晚于表的日子单独列、单独命名。
    """
    if not days:
        return None
    n = len(days)
    cum = 1.0
    for x in days:
        cum *= 1 + x[7]
    return {"n": n,
            "mae": sum(abs(x[4]) for x in days) / n,
            "base_mae": sum(abs(x[5]) for x in days) / n,
            "rmse": (sum(x[4] ** 2 for x in days) / n) ** .5,
            "base_rmse": (sum(x[5] ** 2 for x in days) / n) ** .5,
            "cum_ret": cum - 1.0}


def selfscore_raw(official=None):
    """自评 + 缺日反推（官方 03 表比台账多一天时）。返回 (ss, meta)。"""
    try:
        ss = ps.selfscore(show=False)
    except Exception as e:
        return None, {"ok": False, "reason": "selfscore 异常：%s" % e}
    if not ss:
        return None, {"ok": False, "reason": "selfscore 返回空"}
    return ps.infer_tail(ss, official)


def selfscore_block(official=None, raw=None):
    """本地台账自评分（`parse_settlement --selfscore` 的同一套算法，调同一个函数）。

    `raw` = `selfscore_raw()` 的结果，供 `build()` 与 `cf_block()` 共用同一次反推；
    单独调用时现场算。
    """
    got, inferred = raw if raw is not None else selfscore_raw(official)
    if not got:
        return {"available": False, "error": inferred.get("reason", "selfscore 返回空"),
                "inferred_tail": inferred}
    days = got.get("days") or []
    cut = (official or {}).get("table_date")
    inb = [x for x in days if not cut or x[0] <= cut]
    post = [x for x in days if cut and x[0] > cut]
    if not inb:
        inb, post = days, []
    a_in, a_all = _agg(inb), _agg(days)
    out = {}
    for k in ("n", "mae", "rmse", "base_mae", "base_rmse", "cum_ret"):
        if a_in:
            out[k] = a_in[k]
    if a_in:
        out["mae_improve"] = 1 - a_in["mae"] / a_in["base_mae"]
        out["rmse_improve"] = 1 - a_in["rmse"] / a_in["base_rmse"]
    if days:
        # 逐日误差序列也现算成字符串：报告里"3.37 / 0.46 / …"那一长串以前是手抄的，
        # 每落一份新表就过期一次（§62⑥ 的结构性毛病），从今往后走占位符。
        # 序列一律取**表内子集** `inb` ⇒ 条数恒等于 official.score_days，不会悄悄比表长。
        d0 = inb[0]
        out["n_days"] = len(inb)
        out["sum_err"] = sum(abs(x[4]) for x in inb)
        out["sum_anchor_err"] = sum(abs(x[5]) for x in inb)
        out["err_seq"] = " / ".join("%.2f" % abs(x[4]) for x in inb)
        out["anchor_seq"] = " / ".join("%.2f" % abs(x[5]) for x in inb)
        out["settle_seq"] = "、".join("%s=**%.2f**" % (x[0][5:].replace("-", "/"), x[3])
                                     for x in inb)
        out["pair_seq"] = "、".join("%s %.2f/%.2f" % (x[0][5:].replace("-", "/"),
                                                     abs(x[4]), abs(x[5])) for x in inb)
        out["days_worse"] = sum(1 for x in inb if abs(x[4]) > abs(x[5]))
        out["days_better"] = sum(1 for x in inb if abs(x[4]) <= abs(x[5]))
        out["worst_day"] = max(inb, key=lambda x: abs(x[4]))[0]
        out["worst_day_err"] = max(abs(x[4]) for x in inb)
        out["first_day"] = d0[0]
        out["first_day_err"] = abs(d0[4])
        out["first_day_anchor_err"] = abs(d0[5])
        out["last_day"] = inb[-1][0]
        out["last_day_err"] = abs(inb[-1][4])
        out["last_day_anchor_err"] = abs(inb[-1][5])
        out["last_day_settle"] = inb[-1][3]
        out["last_day_anchor"] = inb[-1][1]
        out["last_day_price"] = inb[-1][2]
        rest = inb[1:]
        if rest:
            out["mae_ex_first"] = sum(abs(x[4]) for x in rest) / len(rest)
            out["base_ex_first"] = sum(abs(x[5]) for x in rest) / len(rest)
            out["gap_ex_first_pct"] = out["mae_ex_first"] / out["base_ex_first"] - 1
    if post:
        # 结算已抓到、但官方表还没覆盖的日子 ⇒ 只能以"本地口径"出现，绝不混进恒等式
        p0 = post[-1]
        out["beyond_table"] = True
        out["n_all"] = len(days)
        out["post_days"] = "、".join(x[0] for x in post)
        out["post_pair_seq"] = "、".join("%s %.2f/%.2f" % (x[0][5:].replace("-", "/"),
                                                          abs(x[4]), abs(x[5])) for x in post)
        out["post_err_seq"] = " / ".join("%.2f" % abs(x[4]) for x in post)
        out["post_anchor_seq"] = " / ".join("%.2f" % abs(x[5]) for x in post)
        out["post_mae"] = a_all["mae"] if a_all else None
        out["post_base_mae"] = a_all["base_mae"] if a_all else None
        out["post_mae_improve"] = (1 - a_all["mae"] / a_all["base_mae"]) if a_all else None
        out["last_submit_day"] = p0[0]
        out["last_submit_err"] = abs(p0[4])
        out["last_submit_anchor_err"] = abs(p0[5])
        out["last_submit_gap"] = abs(p0[5]) - abs(p0[4])
        out["last_submit_jump_pct"] = (p0[3] - p0[1]) / p0[1] * 100
        out["last_submit_settle"] = p0[3]
        out["last_submit_price"] = p0[2]
        out["last_submit_anchor"] = p0[1]
    out["inferred_tail"] = inferred
    out["complete"] = bool(got.get("complete"))
    out["raw_n"] = (got["n"] - 1) if got.get("inferred_tail") else got["n"]
    out["pending_days"] = len(got.get("pending") or [])
    out["available"] = True
    return out


def _official_col(zh):
    """官方 03 表某一整列的全部读数（405 队）。表读不到/列不存在 ⇒ 空表，不猜。"""
    try:
        tbl = ps.newest_table(quiet=True)
        z = zipfile.ZipFile(tbl)
        rk = ps.rows(z, ps.rank_sheet(ps.sheet_paths(z)), ps.shared(z))
        col = next((k for k, v in rk[0].items() if v == zh), None)
        if not col:
            return []
        return [x for x in (ps.f(r.get(col)) for r in rk[1:]) if x is not None]
    except Exception:
        return []


def rank_at(raw, value):
    """标准竞争排名（1 + 严格更小的个数）。**必须用未圆整的原值比**：官方名次是按原始误差排的，
    显示成 4 位只是排版。10/23 表实测：四舍五入后把 1.759999999999998 / 1.760000000000001 /
    1.7600000000000022 三队并成同一个 1.7600，我方名次会少算 1（140 对官方 141）；
    十二份表逐份回代官方整列，原值口径全部命中官方；圆整口径只在 10/23 翻车。
    （我方自算值与官方有 ~1e-7 浮点尾差，回代前要先用官方 MAE 对齐，见 `cf_block`。）
    原值完全相同的并列在官方表里拿顺序名次（如 1.6340000000000003 那 32 队占 52–83），
    本函数给并列簇的首位名次——只用于反事实估值，不用于复述官方名次。"""
    return 1 + sum(1 for x in raw if x < value)


def rank_pair(raw, actual_calc, actual_off, cf):
    """现值与反事实的名次。现值一律以**官方给的 MAE** 为准：我方逐日误差累加与官方整列
    有 ~1e-7 浮点尾差（10/23 实测 1.7599999237 对 1.760000000000001），而队间距可到 1e-15，
    直接回代会少算 1 名；反事实只应用 (cf − actual_calc) 这个稳的差值（0.86/10 = 0.086）。"""
    ra = rank_at(raw, actual_off if actual_off is not None else actual_calc)
    cf_val = cf if actual_off is None else actual_off + (cf - actual_calc)
    return ra, rank_at(raw, cf_val)


def rank_anchor(raw, ra, rk, given, off_mae):
    """把"原值严格口径算出的名次"锚到**官方给的那一格**，并判定这次锚定可不可信。

    返回 `(现值名次, 反事实名次, 检查位, 并列带队数, 说明/报警)`。

    为什么要有这一步：官方自己两份表口径不一致 ——【1103】把差 **1e-14** 的两队判并列（同给第
    65），10/23 却把差 **4e-15** 的三队给了顺序名次（140/141/142）。**不存在一条纯数值规则能
    同时命中两份表**，所以 `rank_at` 一字不动（那条 10/23 的证据钉在回归里），改成只锚"能解释
    的差"：差的那几支必须**全部**落在与官方存的我方值相差 1e-9 之内（= 同一个数的浮点尾巴），
    否则检查位照旧 False ⇒ 10/23 那种"我方自算值偏 1e-7"依旧会被抓，报警器不是被调钝了。
    """
    names = ra - rk                                    # 稳定的"值多少个名次"（同一 raw、同一口径）
    eps = 1e-9 * max(1.0, abs(off_mae or 0.0))
    ties = sum(1 for x in raw if off_mae is not None and 0 < off_mae - x <= eps)
    if given is None:
        return ra, rk, True, ties, ""
    if ra == given:
        return given, given - names, True, ties, ""
    if ties and ra - given == ties:
        return given, given - names, True, ties, (
            "ℹ 官方把 %d 支与我同值（差 ≤1e-9）的队判并列 ⇒ 名次取官方第 %d，"
            "反事实按稳定差值 %d 平移 = 第 %d" % (ties, given, names, given - names))
    return ra, rk, False, ties, (
        "现算名次 %d ≠ 官方给的 %d（差 %d 名、其中只有 %d 支落在 1e-9 并列带内）"
        "⇒ 排名口径理解和官方不是一回事，停信本块" % (ra, given, ra - given, ties))


def cf_block(official=None, ss_raw=None):
    """**一次"不改口"值多少个名次**：把表内那些"终版卡面 ≠ 实交值（差 > 0.01 美元）"的提交日
    全部换成卡面重算 MAE，再在官方 405 队整列里按同一口径取名次。

    `ss_raw`：传入已反推补日的自评（`selfscore_raw`），避免二次反推、也保证 n 与官方表一致。

    为什么必须进事实源：这是全篇最硬的一条可执行结论（流程层值多少钱），而它以前每次换表都手抄一遍。
    10/23 复查时抓到正文写的"八天 MAE = 1.3700"和重算值对不上 —— 卡面 104.14 ⇒ Σ|误差| 11.0600 ⇒
    **1.3825**（把 2.51 当成 2.5 之类的 rounding，手算第二次就错）。算法从此钉死在这里。

    两个口径写死，不接受"顺手改一下"：
      1. 卡面取 `round(pred_price, 2)`：人在网页上能照抄的是两位小数那个数，不是内部全精度值；
      2. 只算**表内子集**（`提交日 ≤ official.table_date`）—— 晚于表的日子官方还没记分，混进来名次就和表对不上。
    """
    try:
        got = ss_raw or ps.selfscore(show=False)
        log = os.path.join(ROOT, "data", "submissions_log.csv")
        official = official or official_block()
        days = (got or {}).get("days") or []
        cut = (official or {}).get("table_date")
        days = [x for x in days if not cut or x[0] <= cut]
        with open(log) as fh:
            mine = ps.pick_submitted_rows(list(csv.DictReader(fh)))
    except Exception:
        return None
    card = {}
    for r in mine.values():
        d = r.get("beijing_day") or r.get("anchor_date")
        try:
            card[d] = round(float(r["pred_price"]), 2)
        except (TypeError, ValueError, KeyError):
            pass
    dev = [x for x in days if card.get(x[0]) is not None and abs(x[2] - card[x[0]]) > 0.01]
    if not dev:
        return None
    n = len(days)
    actual = sum(abs(x[4]) for x in days) / n
    base = sum(abs(x[5]) for x in days) / n
    devo = {x[0]: card[x[0]] for x in dev}
    cf = sum(abs(devo[x[0]] - x[3]) if x[0] in devo else abs(x[4]) for x in days) / n
    dv = dev[0]
    out = {
        "dev_days": len(dev),
        "dev_seq": "、".join("%s（卡面 %.2f → 实交 %.2f，误差 %.2f → %.2f，多错 %.2f 美元）"
                            % (x[0][5:].replace("-", "/"), card[x[0]], x[2],
                               abs(card[x[0]] - x[3]), abs(x[4]),
                               abs(x[4]) - abs(card[x[0]] - x[3])) for x in dev),
        "day": dv[0], "settle": dv[3],
        "sub": dv[2], "card": card[dv[0]],
        "err_sub": abs(dv[4]), "err_card": abs(card[dv[0]] - dv[3]),
        "err_anchor": abs(dv[5]),
        "cost": abs(dv[4]) - abs(card[dv[0]] - dv[3]),
        "cost_vs_anchor": abs(dv[4]) - abs(dv[5]),
        "mae_actual": actual, "mae": cf,
        "base_mae": base,
        "improve": 1 - cf / base if base else None,
        "n_days": n,
    }
    out["teams"] = (official or {}).get("teams")
    col = _official_col("MAE")
    if len(col) >= 10:
        raw = sorted(col)
        off_mae = ((official or {}).get("values") or {}).get("mae")
        ra, rk = rank_pair(raw, actual, off_mae, cf)
        given = (official or {}).get("values", {}).get("mae_rank")
        now, cf_rank, ok, ties, note = rank_anchor(raw, ra, rk, given, off_mae)
        out["rank_actual_calc"] = now
        out["rank"] = cf_rank
        out["names"] = ra - rk
        out["rank_strict"] = ra
        out["rank_cf_strict"] = rk
        out["rank_tie_noise"] = ties
        out["rank_check_ok"] = ok
        if not ok:
            out["rank_alarm"] = note
        elif note:
            out["rank_note"] = note
    return out


def build(sub_log_path=None):
    # sub_log_path 只给 ledger 块用（回归测试要喂一份"重跑行 changed 留空"的合成台账）。
    # 其余块仍读仓库里的真文件 ⇒ 传这个参数不会让正式事实源有任何不同。
    import datetime as _dt
    off = official_block()
    ss_raw, ss_inf = selfscore_raw(off)
    facts = {
        "generated_by": "scripts/report_facts.py",
        "generated_at": _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "rule": "本文件由脚本现算；报告里写 {{键}} 即可引用。手改本文件无效 —— 下次现算会覆盖。",
        "code": code_stats(),
        "official": off,
        "selfscore": selfscore_block(off, raw=(ss_raw, ss_inf)),
    }
    # 台账口径的两个数：有实交值的行数、其中偏离卡面的行数（P1-2 之后有 changed 列）
    log = sub_log_path or os.path.join(ROOT, "data", "submissions_log.csv")
    if os.path.exists(log):
        with open(log) as fh:
            rows = list(csv.DictReader(fh))
        subbed = [r for r in rows if r.get("sub_price")]
        facts["ledger"] = {
            "rows": len(rows),
            "rows_with_submission": len(subbed),
            "rows_changed": sum(1 for r in subbed if r.get("changed") == "1"),
            "rows_same": sum(1 for r in subbed if r.get("changed") == "0"),
            "rows_unmarked": sum(1 for r in subbed if r.get("changed") in (None, "")),
        }
        # **日口径**：官方"以截止前最后一次为准" ⇒ 一个提交日只看它**最后一行**（终版卡面）。
        # 行口径的"偏离 N 行"里绝大多数是同一天里卡面被刷新的中间读数，不是 N 次改口 ——
        # 报告里如果不并列这两个数，"偏离 57 行"会被读成"改了 57 次口"（docs/03 §63⑤）。
        per_day = {}
        for r in subbed:
            d = r.get("beijing_day") or r.get("anchor_date")
            if d and (d not in per_day or r["run_at"] > per_day[d]["run_at"]):
                per_day[d] = r
        last = list(per_day.values())
        facts["ledger"]["days_with_submission"] = len(last)
        facts["ledger"]["days_same"] = sum(1 for r in last if r.get("changed") == "0")
        facts["ledger"]["days_changed"] = sum(1 for r in last if r.get("changed") == "1")
        # 10/23：日口径必须**闭合**（照抄 + 偏离 + 未标注 = 提交日数）。重跑行曾经只搬 sub_* 不搬
        # changed ⇒ 当日末行留空，"照抄 8 天"静悄悄变成 7 天，报告里那句"其余 N 天逐位照抄"少一天。
        # 留空不再让它消失，而是单独列出来、由 test_report_facts 钉住恒等式。
        facts["ledger"]["days_unmarked"] = sum(
            1 for r in last if (r.get("changed") or "") not in ("0", "1"))
        facts["ledger"]["days_changed_list"] = "、".join(
            (r.get("beijing_day") or r.get("anchor_date")) for r in last if r.get("changed") == "1")
        # `changed` 的判据是**逐位相等** ⇒ 用户把卡面 106.158 打成 106.15 也算"偏离"。
        # 所以"偏离 N 天"绝不能直接念成"改口 N 次"：这里按差的大小再分一层（>0.01 美元 = 实质改口）。
        def _gap(r):
            try:
                return abs(float(r["sub_price"]) - float(r["pred_price"]))
            except (TypeError, ValueError, KeyError):
                return None
        dev = [(r, _gap(r)) for r in last if r.get("changed") == "1" and _gap(r) is not None]
        mat = [(r, g) for r, g in dev if g > 0.01]
        rnd = [(r, g) for r, g in dev if g <= 0.01]
        facts["ledger"]["days_changed_material"] = len(mat)
        facts["ledger"]["days_changed_rounding"] = len(rnd)
        facts["ledger"]["days_changed_material_list"] = "、".join(
            "%s（差 %.2f 美元）" % (r.get("beijing_day") or r.get("anchor_date"), g) for r, g in mat)
        facts["ledger"]["days_changed_rounding_list"] = "、".join(
            "%s（差 %.3f 美元）" % (r.get("beijing_day") or r.get("anchor_date"), g) for r, g in rnd)
        facts["ledger"]["last_submission_day"] = max(per_day) if per_day else None
        # 11/6（docs/03 §83）：表后**已交、不可再改**的提交日数。旧版把它写成一个布尔
        # （`ahead = 1 if last > table_date`），可 `controllable_days = left − ahead` 是把它当数字用；
        # 表只落后一天时两者恰好相等 ⇒ 这个类型错被掩盖着，落后两天就会少数一天、把不可控算成可控。
        # 现在直接数日期，`ahead` 取的就是这个计数。
        _tbl0 = (off or {}).get("table_date")
        facts["ledger"]["days_after_table"] = (
            sum(1 for d in per_day if d > _tbl0) if _tbl0 else None)
    # 派生：官方「基准」MAE（= 照抄上一交易日结算那一格的误差）。
    #
    # 10/22 那版这里写错过一次，10/23 用第八份表当场证伪，留痕如下（docs/03 §63②）：
    #   10/22 代码写的是 `MAE / (1 + 改进率)` ⇒ 7 日算出 1.9171，与 405 队众数 1.2014 对不上，
    #   当时归因为"官方 n=7 / 我方台账 n=8 的分母差"，并把两个数并列输出。**那个归因是错的。**
    #   10/23 官方 n 与我方台账 n 都等于 8、分母差不存在，而 `1 + 改进率` 那版仍给出 2.5353。
    #   真因是**符号**：官方列的定义是 改进率 = 1 − 我方/基准 ⇒ **基准 = 我方 / (1 − 改进率)**。
    #   硬证据（下面 base_check 里现算，不靠推断）：对 405 队逐队反解，
    #   `MAE/(1−改进率)` **全体得到同一个值**（8 日 = 1.0550，7 日 = 1.2014），
    #   且该值 == 我方台账 `mean|锚 − 结算|`（`--selfscore` 的分母）⇒ 三条闭合，没有口径差。
    #   `base_mae_ident` 与 `base_mae_ledger` 从此**应当相等**，不等就是报警器（base_check.spread）。
    facts["derived"] = {}
    o = facts["official"]
    if o.get("available"):
        v = o["values"]
        if v.get("mae") and v.get("mae_improve") is not None and v["mae_improve"] != 1:
            facts["derived"]["base_mae_ident"] = v["mae"] / (1 - v["mae_improve"])
            facts["derived"]["formula"] = "基准 = 我方 MAE / (1 − 改进率)　（由 改进率 = 1 − 我方/基准 反解）"
        if v.get("rmse") and v.get("rmse_improve") not in (None, 1):
            facts["derived"]["base_rmse_ident"] = v["rmse"] / (1 - v["rmse_improve"])
        facts["derived"]["gap_vs_base"] = v["mae"] - facts["derived"].get("base_mae_ident", v["mae"])
        # 逐队反解的恒等性检查：基准是全场共用的一格 ⇒ 405 队必须反解出同一个值。
        bc = base_check()
        if bc:
            facts["derived"]["base_check"] = bc
    # 终局算术：初赛共 20 个记分日（docs/02「为期 20 个交易日」+ 日历 10/12–11/06），已记 n 天 ⇒ 后 20−n 天日均要 ≤ 多少
    _ss, _o = facts.get("selfscore", {}), facts.get("official", {})
    if _ss.get("available") and _o.get("available") and _o.get("dist", {}).get("rank8"):
        # 已记分天数取两者较大者：官方表可能比台账多（03 表已发、02 表没发 ⇒ 反推补日），
        # 台账也可能比表多（结算已抓、排名表还没发）。两边天数不同时硬用自评会把 budget 算错一天。
        o_days, s_days = _o.get("score_days") or 0, _ss.get("n") or 0
        if o_days >= s_days:
            n, mae, src = o_days, _o["values"]["mae"], "official"
        else:
            n, mae, src = s_days, _ss["mae"], "selfscore"
        line8 = _o["dist"]["rank8"]
        left = TOTAL_SCORE_DAYS - n
        _budget = line8 * TOTAL_SCORE_DAYS
        _spent = mae * n
        # 终局算术块**恒写**（第十八份表 17 记分日 ⇒ left = 0，这是收官常态不是异常）。
        # 旧写法是 `if left > 0:` 整块跳过 ⇒ 键消失、而 01/03/11/A3 的 derived.endgame.* 引用
        # 变成未知键；若照登记的第二收法改成 `left >= 0`，下面两个 ÷left 当场 ZeroDivisionError。
        # 正确收法 = 键永远在、只是"还剩几天要 ≤ 多少"在无日可剩时**没有定义 ⇒ 写 None**，
        # `build_report.substitute_facts` 把 None 渲染成"（无数据）"而非未知键，正文随收官改写。
        facts["derived"]["endgame"] = {
            "total_days": TOTAL_SCORE_DAYS, "scored": n, "left": left,
            "line8": line8, "source": src,
            "mae_days": n, "line8_table_days": o_days,
            "budget": _budget,
            "daily_max_to_line8": (_budget - _spent) / left if left else None,
            "ratio_to_pit": (_budget - _spent) / left / PIT_BEST_DAILY_MAE if left else None,
            "gap_to_line8": mae - line8,
            "gap_to_median": mae - _o["dist"]["median"],
            "pit_best_history": PIT_BEST_DAILY_MAE,
            "pit_best_source": "docs/03 §35（483 天 PIT 重放最好一档 F 折价 MAE 1.1233）",
        }
    # 综合分终局：官方 10/27 起有总分/名次 ⇒ 终局该守的是**名次**，不再是 MAE 八强线。
    # 表后已交的那一天（10/28）不可再改，可控日 = 20 − 表内天数 − 1；这个 1 必须现查台账，
    # 不能写死 —— 表可能当天早上就落、也可能拖到明天（§59① 的时延）。
    _sc = (facts.get("official") or {}).get("score") or {}
    if _sc.get("available") and _sc.get("gaps"):
        ee = facts["derived"].setdefault("endgame", {})
        _left0 = max(0, TOTAL_SCORE_DAYS - ((facts["official"].get("score_days") or 0)))
        _last = (facts.get("ledger") or {}).get("last_submission_day")
        _tbl = facts["official"].get("table_date")
        _cnt = (facts.get("ledger") or {}).get("days_after_table")
        ahead = _cnt if isinstance(_cnt, int) else (1 if (_last and _tbl and _last > _tbl) else 0)
        ee.update({
            "score": _sc["our"].get("score"),
            "score_rank": _sc["our"].get("rank"),
            "score_official": _sc["our"].get("score_official"),
            "score_check_ok": bool((_sc.get("score_check") or {}).get("ok")),
            "score_qualified_teams": _sc.get("qualified"),
            "score_gap_to_1": (_sc["gaps"].get("gap_to_1") or {}).get("gap"),
            "score_gap_to_2": (_sc["gaps"].get("gap_to_2") or {}).get("gap"),
            "score_team_1": (_sc["gaps"].get("gap_to_1") or {}).get("team"),
            "score_team_2": (_sc["gaps"].get("gap_to_2") or {}).get("team"),
            "controllable_days": max(0, _left0 - ahead),
            "submitted_ahead": ahead,
            "last_submission_day": _last,
            "min_valid_days_final": (_sc.get("qualification") or {}).get("min_valid_days_final"),
            "our_valid_days": (_sc.get("qualification") or {}).get("our_valid_days"),
            "valid_ok": ((_sc.get("qualification") or {}).get("our_valid_days") or 0)
                        >= ((_sc.get("qualification") or {}).get("min_valid_days_final") or 99),
        })
    if facts.get("selfscore", {}).get("available"):
        d = facts["derived"]
        d["base_mae_ledger"] = facts["selfscore"].get("base_mae")
        d["base_mae_note"] = (
            "base_mae_ledger = 我方台账里 mean|锚 − 结算|（`--selfscore` 的分母）；"
            "它应当与 base_mae_ident 相等——10/22 那句『n=7 vs n=8 的口径差』是符号错的副产物，已作废（docs/03 §63②）")
        # 两条通道应当给出同一个基准；对不上就是口径变了（静默过期最贵，必须吵）。
        # ⚠ 但两边天数不同时**不是**口径漂移：官方 03 表可能比台账多一天（02 表没发），
        # 10/23 夜就因此误报过 ident 1.6340 ≠ ledger 1.4211。天数不齐只登记范围，不报警。
        if d.get("base_mae_ident") is not None and d.get("base_mae_ledger") is not None:
            n_o, n_s = _o.get("score_days"), _ss.get("n")
            if n_o != n_s:
                d["base_mae_scope_note"] = (
                    "官方表 %s 天 / 自评 %s 天 ⇒ 基准两通道跨表日，不做硬比"
                    "（缺日反推成功后此条应消失）" % (n_o, n_s))
            elif abs(d["base_mae_ident"] - d["base_mae_ledger"]) > 0.005:
                d["base_mae_alarm"] = "ident %.4f ≠ ledger %.4f ⇒ 停信自评分，人工核对官方口径" % (
                    d["base_mae_ident"], d["base_mae_ledger"])
    # 反事实："10/12 那次改口值多少名次"以前是手抄的，正文抄成 1.3700、重算是 1.3825 ⇒ 钉进代码现算
    cf = cf_block(facts["official"], ss_raw)
    if cf:
        facts["derived"]["cf_no_edit"] = cf
    return facts


def main():
    facts = build()
    text = json.dumps(facts, ensure_ascii=False, indent=1, sort_keys=True)
    if "--json" in sys.argv:
        print(text)
        return 0
    reg_n, bad = per_file_staleness(facts)
    o, s = facts["official"], facts["selfscore"]
    print("── 报告事实源 · %s ──" % facts["generated_by"])
    print("  代码：%d 只 .py / %d 行 + daily_run.sh %d 行 = %d 行"
          % (facts["code"]["py_files"], facts["code"]["py_lines"],
             facts["code"]["sh_lines"], facts["code"]["total_lines"]))
    if o.get("available"):
        v = o["values"]
        print("  官方：%s（%s 落地，%d 队，%s 个记分日）"
              % (o["table"], o["table_date"], o["teams"], o["score_days"]))
        print("        MAE %.4f 第 %s ｜ RMSE %.4f 第 %s ｜ 改进 %.2f%% 第 %s"
              % (v["mae"], v["mae_rank"], v["rmse"], v["rmse_rank"],
                 v["mae_improve"] * 100, v["mae_improve_rank"]))
        print("        累计收益 %.4f%% 第 %s ｜ Accuracy %.4f 第 %s ｜ 正常交易占比 第 %s"
              % (v["cum_ret"] * 100, v["cum_ret_rank"], v["accuracy"],
                 v["accuracy_rank"], v["normal_trade_rank"]))
        sc = o.get("score") or {}
        if sc.get("available"):
            u = sc["our"]
            ck = sc.get("score_check") or {}
            print("        综合分 %.4f 第 %s / %d 队｜复算校验：%s"
                  % (u["score"], u["rank"], sc.get("qualified") or 0,
                     ("%d 队总分/名次 0 误差" % ck.get("teams_checked"))
                     if ck.get("ok") else "!! %s" % ck))
            for k, tag in (("gap_to_1", "#1"), ("gap_to_2", "#2")):
                g = sc["gaps"].get(k)
                if g:
                    comp = sorted(g["components"].items(), key=lambda kv: -abs(kv[1]))[:3]
                    print("        距 %s %s：%+.4f 分｜差距最大的三项：%s"
                          % (tag, g["team"], g["gap"],
                             "、".join("%s %+.3f" % (n, x) for n, x in comp)))
            en = (facts.get("derived") or {}).get("endgame") or {}
            if en.get("controllable_days") is not None:
                print("        终局：可控 %d 天（表后已交 %d 天不可改）｜有效提交 %s 天 / 资格线 %s 天"
                      % (en["controllable_days"], en["submitted_ahead"],
                         en["our_valid_days"], en["min_valid_days_final"]))
    else:
        print("  ！官方表不可用：%s" % o.get("error"))
    if s.get("available"):
        print("  自评：n=%s MAE %.4f RMSE %.4f 改进 %.2f%% 累计 %.4f%%（守锚基线 MAE %.4f）"
              % (s.get("n"), s["mae"], s["rmse"], (s.get("mae_improve") or 0) * 100,
                 (s.get("cum_ret") or 0) * 100, s.get("base_mae") or 0))
        it = s.get("inferred_tail") or {}
        if it.get("ok"):
            print("  ↳ 缺日反推：%s 结算 %.2f（价误差 %.2f / 锚误差 %.2f；%s 天，"
                  "MAE/基准/RMSE/累计收益四项全中）"
                  % (it["day"], it["settle"], it["err"], it["anchor_err"],
                     it["official_days"]))
        elif it.get("reason") and s.get("pending_days"):
            print("  ↳ 缺日反推未采用（待结算 %s 天）：%s"
                  % (s["pending_days"], it["reason"]))
        if s.get("beyond_table"):
            print("  ↳ 台账里比表新的 %d 天（%s，结算已抓到、未进当前表）⇒ 本地口径 n=%s MAE %.4f 对 守锚 %.4f"
                  % (len(s["post_days"].split("、")), s["post_days"], s.get("n_all"),
                     s.get("post_mae") or 0, s.get("post_base_mae") or 0))
    else:
        print("  ！自评分不可用：%s" % s.get("error"))
    if "ledger" in facts:
        L = facts["ledger"]
        print("  台账：%d 行，其中 %d 行有实交值 ⇒ 与卡面一致 %d / 偏离 %d / 未标注 %d"
              % (L["rows"], L["rows_with_submission"], L["rows_same"],
                 L["rows_changed"], L["rows_unmarked"]))
        print("         日口径（当日**最后一行**=官方认的那次）：%d 天 ⇒ 照抄 %d / 偏离 %d%s"
              % (L["days_with_submission"], L["days_same"], L["days_changed"],
                 ("（%s）" % L["days_changed_list"]) if L["days_changed_list"] else ""))
        # 闭合式：照抄 + 偏离 + 未标注 必须 = 提交日数。少一类不是「数字小了一点」，是口径丢了
        # ——10/23 重跑行只搬 sub_* 没搬 changed ⇒「照抄 8 天」静悄悄变 7 天，靠这一行才看得见。
        _sum3 = L["days_same"] + L["days_changed"] + L["days_unmarked"]
        _gap = "" if _sum3 == L["days_with_submission"] else (
            " ⇒!! 不闭合：%d+%d+%d=%d ≠ 提交 %d 天"
            % (L["days_same"], L["days_changed"], L["days_unmarked"], _sum3,
               L["days_with_submission"]))
        print("         未标注 changed 的 %d 天%s" % (L["days_unmarked"], _gap))
        print("         偏离里：**实质改口 %d 天 %s｜取整级 %d 天 %s**"
              % (L["days_changed_material"], L["days_changed_material_list"] or "—",
                 L["days_changed_rounding"], L["days_changed_rounding_list"] or "—"))
    bc = facts.get("derived", {}).get("base_check")
    if bc:
        for tag, r in sorted(bc.items()):
            ok = "✓ 全场同一值" if r["spread"] <= 1e-4 else "!! 极差 %g ⇒ 口径或反解式变了" % r["spread"]
            print("  基准恒等（%s）：%d 队反解 min %.4f / max %.4f ⇒ %s；众数 %.4f（%d 队）"
                  % (tag.upper(), r["n"], r["min"], r["max"], ok, r["mode"], r["mode_teams"]))
    cf = facts.get("derived", {}).get("cf_no_edit")
    if cf:
        print("  反事实「不改口」（%s 天，%s）：%s"
              % (cf["n_days"], cf["dev_seq"],
                 ("MAE %.4f → %.4f ｜ 名次 %s → %s（值 %s 个名次）"
                  % (cf["mae_actual"], cf["mae"], cf.get("rank_actual_calc"),
                     cf.get("rank"), cf.get("names")))
                 + (("\n     !! " + cf.get("rank_alarm", "")) if not cf.get("rank_check_ok", True)
                    else ("\n     " + cf["rank_note"] if cf.get("rank_note") else ""))))
    if bad:
        print("  ！A6.3 代码清单里 %d 处行数过期：" % len(bad))
        for k, reg, cur in bad:
            print("     %-26s 登记 %s → 实际 %s" % (k, reg, cur))
    elif reg_n:
        print("  A6.3 代码清单：仍有 %d 只脚本写着硬编码行数，与源码逐只一致" % reg_n)
    else:
        print("  A6.3 代码清单：全部走 `{{code.per_file.x}}` 事实源（无写死行数需要对账）")
    if "--check" in sys.argv:
        old = None
        if os.path.exists(OUT):
            with open(OUT, encoding="utf-8") as fh:
                old = json.load(fh)
        new = json.loads(text)
        # `generated_at` 每次现算都变 ⇒ 对账前必须两边一起剔掉，否则 --check 永远报"已过期"
        if isinstance(old, dict):
            old.pop("generated_at", None)
        new.pop("generated_at", None)
        if old != new:
            print("\n  ⚠ facts.json 已过期（内容与现算不同）⇒ 跑 `python3 scripts/report_facts.py` 刷新")
            return 1
        print("\n  facts.json 与现算一致")
        return 0
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(text + "\n")
    print("\n  已写：%s（%d 字节）" % (OUT, os.path.getsize(OUT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
