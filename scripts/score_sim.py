#!/usr/bin/env python3
"""官方综合表的**名次↔分数复现** + **全场反解** + 下一日记分日的**情景**（三件事，可信度不同）。

【甲·可信】`--reproduce`
    官方表把 12 个指标的"名次列"直接发出来，而总分就是这些名次列的线性函数：
        z(每格) = 60 + 40·(maxRank − rank)/(maxRank − minRank)，总分 = Σ 权重·z
    本脚本用这条公式把全场总分与综合排名重算一遍，与表里的 `总分`/`综合排名` 逐位对比
    （11/6 实测【1104】：入榜 282 队全部不符 0 队、我方 95.5218749148 差 <1e-10、名次 7 相同）。
    作用：把"某一格跌一名值多少分"的兑换率钉死 —— 后面任何换算都建立在这道校验上，**不过就停**。

【乙·可信】`--backsolve`
    相邻两张表相减 ⇒ 反解出全场每队**最后一个记分日**的两件事：
        当日仓位 pos = ((1+cum_cur)/(1+cum_prev) − 1) ÷ 当日标的涨跌
        当日误差 |e| = n·MAE_cur − (n−1)·MAE_prev      （用 RMSE 增量做自洽核对，差 >0.05 判不可信）
    我方自检：11/04 反解 pos −0.1000、|e| 8.730 —— 与 `submissions_log` 逐位相同，尺子没歪。

【丙·只是情景，不是预测】`--scenario`
    跑在"**这一天已经结算、但官方表还没发**"的窗口里（今天就是这样：11/05 真值在手、表停在 11/04）。
    我方那一行用真值；**别人这一天的误差与仓位本地不可知**，只能给三种假设：
        carry  别人也只是守锚 ⇒ |e| = |锚−结算|（全场同一根，3.67 那种）
        scale  别人延续上一日的偏离幅度、按当日波幅缩放 ⇒ |e| = |m_next/m_cur|·e_cur
        avg    别人过了平常一天 ⇒ |e| = 该队自己的 n 日均值
    仓位同理：persist（延续上一日仓位）或 zero（空仓）。
    输出的是**区间**。**按 docs/03 §63①「比表新的一天只能以本地口径出现」、§74⑥/§76⑤「不写预测」
    ——【丙】的结果不许进报告正文、不许进与官方对账的那一行，只用来自己判断敞口有多大。**

用法:
  python3 scripts/score_sim.py                          # 【甲】最新表复现校验
  python3 scripts/score_sim.py --backsolve              # 【乙】再反解全场最后一日
  python3 scripts/score_sim.py --scenario 2026-11-05    # 【丙】已结算日的三情景（会先跑【甲】）
"""
import argparse
import csv
import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parse_settlement as ps          # noqa: E402
import report_facts as rf              # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TABLE_DIR = os.path.join(ROOT, "docs", "每日结算与指标排名")
TEAM = ps.TEAM
SETTLE = os.path.join(ROOT, "data", "raw", "ice", "settle_long.csv")
SUB_LOG = os.path.join(ROOT, "data", "submissions_log.csv")
LOWER_IS_BETTER = {"最大回撤", "最大连续亏损天数"}
PRICE_COLS = ("MAE较基准改进率", "RMSE较基准改进率", "累计收益率")
DIR_COLS = ("Accuracy", "Macro-F1", "MCC", "Weighted-F1")   # 官方分类口径本地没复现，见 §78④


def _f(v):
    try:
        return float(v)
    except Exception:
        return None


# ── 数据入口 ────────────────────────────────────────────────────────────────
def tables():
    """只认 `【MMDD】…（综合排名）.xlsx` 这种命名的表（旧命名如「截止10月28日…」列结构不同，交给 --table 显式传）。"""
    import re
    named = [(re.match(r"【(\d{4})】", n).group(1), n) for n in os.listdir(TABLE_DIR)
             if re.match(r"【\d{4}】.*综合排名.*\.xlsx$", n)]
    return [os.path.join(TABLE_DIR, n) for _, n in sorted(named)]


def table_date(path):
    b = os.path.basename(path)
    return "2026-%s-%s" % (b[1:3], b[3:5])   # 表名里的 MMDD = 该表最后一个记分日


def load(path):
    z = zipfile.ZipFile(path)
    rk = ps.rows(z, ps.rank_sheet(ps.sheet_paths(z)), ps.shared(z))
    hdr = {v: k for k, v in rk[0].items()}
    rows = rk[1:]
    return rows, hdr, ps.score_days_from_rank(rk)


def settle(day, contract):
    for r in csv.DictReader(open(SETTLE)):
        if r["date"] == day and r["contract"] == contract and _f(r["settle"]) is not None:
            return float(r["settle"])
    return None


def hist(contract):
    out = sorted([(r["date"], float(r["settle"])) for r in csv.DictReader(open(SETTLE))
                  if r["contract"] == contract and _f(r["settle"]) is not None])
    return out


def day_move(day):
    """记分日 `day` 的标的涨跌与守锚误差：目标合约当日结算 ÷ 该合约上一根有日报的结算 − 1。
    返回 (涨跌幅, 前一根日期, 前一根结算, 当日结算)。"""
    c = ps.target_contract(day)
    h = hist(c)
    for i, (d, v) in enumerate(h):
        if d == day:
            if i == 0:
                break
            p, pv = h[i - 1]
            return (v - pv) / pv, p, pv, v
    sys.exit(f"!! settle_long.csv 里没有 {c} 在 {day} 或其前一根 ⇒ 先把 ICE 日报入库再跑本脚本")


# ── 【甲】复现 ──────────────────────────────────────────────────────────────
def reproduce(path, quiet=False):
    rows, hdr, days = load(path)
    qual = [r for r in rows if _f(r.get(hdr["综合排名"])) is not None]
    ranks, span = {}, {}
    for zh in rf.SCORE_WEIGHTS:
        col = hdr.get(zh + "_排名")
        if not col:
            if not quiet:
                print(f"!! 表里缺列 {zh}_排名 ⇒ 无法复现")
            return False, {}, {}
        vs = [_f(r[col]) for r in rows if _f(r[col]) is not None]
        ranks[zh] = {r["A"]: _f(r[col]) for r in rows if _f(r[col]) is not None}
        span[zh] = (min(vs), max(vs))
    tot = {}
    for r in qual:
        vals = [ranks[zh].get(r["A"]) for zh in rf.SCORE_WEIGHTS]
        if any(v is None for v in vals):
            continue
        tot[r["A"]] = sum(w * (60 + 40 * (span[zh][1] - v) / (span[zh][1] - span[zh][0]))
                          for (zh, w), v in zip(rf.SCORE_WEIGHTS.items(), vals))
    bad = [a for a, s in tot.items()
           if abs(s - _f(next(r[hdr["总分"]] for r in qual if r["A"] == a))) > 1e-9]
    mine = _f(next((r[hdr["综合排名"]] for r in qual if r["A"] == TEAM), None))
    calc_rank = 1 + sum(1 for s in tot.values() if s > tot[TEAM] + 1e-12)
    ok = (not bad) and mine is not None and int(round(mine)) == calc_rank
    if not quiet:
        print(f"【甲·复现】入榜 {len(qual)} 队｜可算总分 {len(tot)} 队｜总分不符 {len(bad)} 队")
        print(f"          我方现算 {tot[TEAM]:.10f} vs 官方 {_f(next(r[hdr['总分']] for r in qual if r['A']==TEAM)):.10f}"
              f"｜名次现算 {calc_rank} vs 官方 {mine}")
        print(f"          ⇒ {'逐位复现通过，名次→分数的兑换率可信' if ok else '不符 ⇒ 【丙】整段不许引用'}")
        for zh, w in rf.SCORE_WEIGHTS.items():
            lo, hi = span[zh]
            print(f"          {zh:16s} 权重 {w:.2f} 名次跨度 {lo:.0f}..{hi:.0f} ⇒ 每名次 {w*40/(hi-lo):.5f} 分")
    return ok, tot, ranks


# ── 【乙】反解 ──────────────────────────────────────────────────────────────
def backsolve(cur_path, show=True):
    rows, hdr, n = load(cur_path)
    prev_path = tables()[-2] if tables()[-1] == cur_path else None
    if not prev_path or prev_path == cur_path:
        sys.exit("!! 只有一份【MMDD】表 ⇒ 无法相减反解")
    prow, phdr, npv = load(prev_path)
    if npv != n - 1:
        sys.exit(f"!! 两张表的天数不连续（{os.path.basename(prev_path)}={npv} 天 vs 当前 {n} 天）⇒ 增量会算到别的日子")
    prev = {r["A"]: r for r in prow}
    day = table_date(cur_path)
    m, pd_, pset, set_ = day_move(day)
    out = {}
    for r in rows:
        g = prev.get(r["A"])
        if not g:
            continue
        c, c2 = _f(r[hdr["累计收益率"]]), _f(g[phdr["累计收益率"]])
        M, M2 = _f(r[hdr["MAE"]]), _f(g[phdr["MAE"]])
        R, R2 = _f(r[hdr["RMSE"]]), _f(g[phdr["RMSE"]])
        if None in (c, c2, M, M2, R, R2) or (1 + c2) == 0:
            continue
        e_mae = n * M - (n - 1) * M2
        e_rmse = (n * R * R - (n - 1) * R2 * R2) ** .5
        out[r["A"]] = dict(pos=((1 + c) / (1 + c2) - 1) / m, e=e_mae, sse=n * R * R,
                           mae=M, rmse=R, cum=c, ok=(e_mae >= 0 and abs(e_mae - e_rmse) < 0.05))
    if show:
        good = [v for v in out.values() if v["ok"]]
        ps_ = sorted(v["pos"] for v in out.values())
        es = sorted(v["e"] for v in out.values() if v["ok"])
        print(f"【乙·反解】{day}（标的 {m:+.4%}｜守锚误差 {abs(set_-pset):.2f}）："
              f"可反解 {len(out)} 队、MAE/RMSE 两路自洽 {len(good)} 队")
        print(f"          当日仓位：中位 {ps_[len(ps_)//2]:+.4f} 均值 {sum(ps_)/len(ps_):+.4f} "
              f"做空比例 {sum(1 for p in ps_ if p < 0)/len(ps_):.1%} P10 {ps_[len(ps_)//10]:+.3f} P90 {ps_[len(ps_)*9//10]:+.3f}")
        print(f"          当日误差：中位 {es[len(es)//2]:.3f} P10 {es[len(es)//10]:.3f} P90 {es[len(es)*9//10]:.3f}")
        if TEAM in out:
            v = out[TEAM]
            print(f"          我方自检：pos {v['pos']:+.4f} 误差 {v['e']:.4f} "
                  f"⇒ 与 submissions_log 对上才说明这把尺子没歪")
    return out, n, m, day, pset, set_


# ── 【丙】情景 ──────────────────────────────────────────────────────────────
def our_row(next_day):
    """已结算但没进表的那一天，我方的真值（误差、仓位、当日策略收益）——这一段不含任何假设。"""
    me = [r for r in csv.DictReader(open(SUB_LOG)) if r["beijing_day"] == next_day and r["sub_price"]]
    if not me:
        return None
    r = me[-1]
    anc = float(r["anchor"])
    truth, src, c = ps.settle_of(next_day, r["anchor_date"], anc)
    if truth is None:
        return None
    err = float(r["sub_price"]) - truth
    ret = (truth - anc) / anc
    pos = float(r["sub_pos"])
    lab = int(r["label"])
    true_lab = 1 if ret > 0.01 else (-1 if ret < -0.01 else 0)
    return dict(e=abs(err), sq=err * err, pos=pos, pret=pos * ret, mkt=ret,
                hit=(lab == true_lab), src=src, truth=truth)


def scenario(cur_path, next_day):
    ok, tot, ranks = reproduce(cur_path, quiet=True)
    if not ok:
        print("【丙】拒绝运行：【甲】未通过 ⇒ 名次→分数兑换率不可信")
        return
    ours = our_row(next_day)
    if ours is None:
        print(f"【丙】拒绝运行：{next_day} 还没有可算的实交值或官方结算 ⇒ 这一天还没过去")
        return
    field, n, m_cur, day, _, set_cur = backsolve(cur_path, show=False)
    m_next, pd2, pset2, set_next = day_move(next_day)
    rows, hdr, _ = load(cur_path)
    qual = [r["A"] for r in rows if _f(r[hdr["综合排名"]]) is not None]
    carry = abs(set_next - set_cur)                       # 全场同一根的守锚误差
    b_mae, b_rmse = _base_next(cur_path, next_day, carry)
    print(f"\n【丙·情景】{next_day} 标的 {m_next:+.4%}｜我方真值：误差 {ours['e']:.3f} "
          f"仓位 {ours['pos']:+.2f} 日收益 {ours['pret']*100:+.3f}% 方向{'判中' if ours['hit'] else '判错'}"
          f"（真值 {ours['mkt']*100:+.2f}%）")
    print(f"          别人这一天的误差/仓位本地不可知 ⇒ 下面全是**情景**；按 §63①/§74⑥ 不进正文、不进对账行")
    span = {zh: (min(ranks[zh].values()), max(ranks[zh].values())) for zh in PRICE_COLS}
    print(f"          宇宙：每格按官方名次列覆盖的队数排（{len(ranks['MAE较基准改进率'])} 队），"
          f"入榜参与总分的 {len(qual)} 队；方向四格官方口径本地没复现 ⇒ 本函数不动")
    for em in ("carry", "scale", "avg"):
        for pm in ("persist", "zero"):
            new = {}
            for a in set(r["A"] for r in rows):
                i = field.get(a)
                if a == TEAM:
                    M19, R19, c19 = _our_next(cur_path, next_day, ours)
                elif i and i["ok"]:
                    e19 = {"carry": carry, "scale": abs(m_next / m_cur) * i["e"], "avg": i["mae"]}[em]
                    p19 = i["pos"] if pm == "persist" else 0.0
                    M19 = (n * i["mae"] + e19) / (n + 1)
                    R19 = ((i["sse"] + e19 * e19) / (n + 1)) ** .5
                    c19 = (1 + i["cum"]) * (1 + p19 * m_next) - 1
                else:      # 反解不出/不自洽的队：这三格冻在 18 日值（近似，输出里已登记口径）
                    r = next(x for x in rows if x["A"] == a)
                    M19, R19, c19 = _f(r[hdr["MAE"]]), _f(r[hdr["RMSE"]]), _f(r[hdr["累计收益率"]])
                if None in (M19, R19, c19):
                    continue
                new[a] = {"MAE较基准改进率": 1 - M19 / b_mae,
                          "RMSE较基准改进率": 1 - R19 / b_rmse,
                          "累计收益率": c19}
            line = []
            delta = 0.0
            for zh in PRICE_COLS:
                # 宇宙 = 该指标官方名次列覆盖的那些队（不是入榜的 282 队），否则新旧名次不可比
                uni = set(ranks[zh])
                rk_new = rank_of({a: new[a][zh] for a in uni if new[a].get(zh) is not None}, False, uni)
                rk_old = ranks[zh]
                lo, hi = span[zh]
                gain = rf.SCORE_WEIGHTS[zh] * 40 * (rk_old.get(TEAM, rk_new[TEAM]) - rk_new[TEAM]) / (hi - lo)
                delta += gain
                line.append(f"{zh.split('较')[0]} {rk_old[TEAM]:.0f}→{rk_new[TEAM]:.0f}({gain:+.3f})")
            print(f"          误差[{em:5s}] 仓位[{pm:7s}] 三格净变化 {delta:+.3f} 分 ｜ " + "  ".join(line))


def _base_next(path, next_day, carry):
    """下一日的守锚基线 = (n·当前基线 + |锚−结算|)/(n+1)；基线全场同一根，从表里那两格反推。"""
    rows, hdr, n = load(path)
    b_mae, b_rmse = _read_base(path)
    return ((n * b_mae + carry) / (n + 1)), ((n * b_rmse ** 2 + carry * carry) / (n + 1)) ** .5


def _read_base(path):
    """基线 MAE/RMSE：官方表里全场同值，直接取我方那两格反推（improve = 1 − MAE/base）。"""
    rows, hdr, n = load(path)
    r = next(x for x in rows if x["A"] == TEAM)
    return (_f(r[hdr["MAE"]]) / (1 - _f(r[hdr["MAE较基准改进率"]])),
            _f(r[hdr["RMSE"]]) / (1 - _f(r[hdr["RMSE较基准改进率"]])))


def _our_next(path, next_day, ours):
    rows, hdr, n = load(path)
    r = next(x for x in rows if x["A"] == TEAM)
    mae = _f(r[hdr["MAE"]]); rmse = _f(r[hdr["RMSE"]]); cum = _f(r[hdr["累计收益率"]])
    return ((n * mae + ours["e"]) / (n + 1),
            ((n * rmse ** 2 + ours["sq"]) / (n + 1)) ** .5,
            (1 + cum) * (1 + ours["pret"]) - 1)


def rank_of(vals, lower_better, universe):
    arr = [(vals[i], i) for i in universe if vals.get(i) is not None]
    return {i: 1 + sum(1 for w, _ in arr if (w < v if lower_better else w > v)) for v, i in arr}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--table", default=None)
    ap.add_argument("--backsolve", action="store_true")
    ap.add_argument("--scenario", metavar="YYYY-MM-DD")
    a = ap.parse_args()
    path = a.table or tables()[-1]
    print(f"表：{os.path.basename(path)}（{table_date(path)}，{load(path)[2]} 个记分日）")
    reproduce(path)
    if a.backsolve:
        backsolve(path)
    if a.scenario:
        scenario(path, a.scenario)


if __name__ == "__main__":
    main()
