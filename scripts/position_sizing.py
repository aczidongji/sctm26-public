#!/usr/bin/env python3
"""position_sizing.py —— 回答"仓位到底该交多大"。结论先写在脸上：**Kelly 在这里不适用**。

来历（11/6 队长"那所以为什么不交 +100%"）：`aggr` 档 cap=0.40 是 §45 拍板的"满档跟着 cap 走"，
语义是"跳涨日打满"，**这个项目从来没人算过最优仓位**。我一开始按 `f* = μ/σ²` 算，结果各档互相
打脸（跳涨档 25 倍仓、跳跌档负仓）⇒ 不是"我们保守"，是这条公式在日频商品 + 百分位打分的目标
函数上没有定仓资格。本脚本换成三段能站得住的东西：

【一】分档实测：小时线（`bz_hourly_cache.json` 里 UTC 03 那根 = 我们北京 11:40 按键时刻的代理）
      `a = m/锚 − 1`、`残差 = 目标/m − 1`、`打分收益 = 目标/锚 − 1`（打分口径是全日、含已实现那段）。
【二】顺风/逆风净分表：把 `累计收益率` 与 `最大回撤` 两格的百分位贡献换成同一个单位（分）。
      顺风用跳涨档实测 μ；逆风用**邻档**实测——跳涨档自己 18 天没有一根不利样本，拿它的 100%
      延续率定仓就是把"没观测到"当"不会发生"。
【三】全场实证：两张官方表相减反解每队最后一日的仓位（`score_sim.backsolve`），直接对照综合排名
      ⇒ "大仓位买不买得到名次"不靠模型回答。

用法：
  python3 scripts/position_sizing.py                    # 三段全跑
  python3 scripts/position_sizing.py --cells            # 只跑【一】
  python3 scripts/position_sizing.py --prob-from "|a|<2%（常规日）"
"""
import argparse
import csv
import datetime as dt
import json
import os
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parse_settlement as ps          # noqa: E402
import score_sim as ss                 # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOURLY = os.path.join(ROOT, "data", "raw", "bz_hourly_cache.json")
DAILY = os.path.join(ROOT, "data", "raw", "BZ_F_daily_max.csv")
DECISION_UTC_HOUR = 3        # 北京 11:00 ≈ UTC 03，即我们实际按键的时刻
PS_GRID = (0.10, 0.20, 0.40, 0.60, 1.00)
BUCKETS = (("全部", lambda a: True),
           ("a≥+2%（跳涨）", lambda a: a >= 0.02),
           ("a≥+1%", lambda a: a >= 0.01),
           ("|a|<2%（常规日）", lambda a: abs(a) < 0.02),
           ("a≤−1%", lambda a: a <= -0.01),
           ("a≤−2%（跳跌）", lambda a: a <= -0.02))
WEIGHT = 0.10                 # 累计收益率 / 最大回撤 两格各自的权重


def hourly_by_day(path=HOURLY):
    """缓存里两种键混着用（'YYYY-MM-DD HH:MM' 与 unix 秒）⇒ 统一成 {date: {hour: price}}。"""
    out = {}
    for k, v in json.load(open(path)).items():
        if len(k) == 16:
            d, hh = k[:10], int(k[11:13])
        else:
            t = dt.datetime.fromtimestamp(int(k), dt.timezone.utc)
            d, hh = t.strftime("%Y-%m-%d"), t.hour
        if isinstance(v, dict):
            v = v.get("close") or v.get("price")
        if v is not None:
            out.setdefault(d, {})[hh] = float(v)
    return out


def daily_closes(path=DAILY):
    rows = list(csv.DictReader(open(path)))
    key = next(c for c in rows[0] if c.lower() in ("date", "datetime"))
    px = next(c for c in rows[0] if c.lower() in ("close", "adj close", "adjclose"))
    return {r[key][:10]: float(r[px]) for r in rows if r[px] not in ("", None)}


def official_settles():
    """{date: 目标合约结算} —— 只在下载过日报的日子有（本仓库目前只有个位数天）。"""
    out = {}
    for r in csv.DictReader(open(os.path.join(ROOT, "data", "raw", "ice", "settle_long.csv"))):
        if r["contract"] == ps.target_contract(r["date"]) and ss._f(r["settle"]) is not None:
            out[r["date"]] = float(r["settle"])
    return out


def raw_series():
    """逐日 (date, a, 残差, 打分收益, 目标来源)。锚 = 前一交易日目标合约结算（缺则 Yahoo 收盘）。"""
    H, C, S = hourly_by_day(), daily_closes(), official_settles()
    ds = sorted(C)
    out = []
    for i, d in enumerate(ds):
        if i == 0 or d not in H or DECISION_UTC_HOUR not in H[d]:
            continue
        prev = ds[i - 1]
        anchor, target = S.get(prev, C[prev]), S.get(d, C[d])
        src = "官方结算" if (prev in S and d in S) else "Yahoo收盘(代理)"
        m = H[d][DECISION_UTC_HOUR]
        out.append(dict(d=d, a=m / anchor - 1, resid=target / m - 1,
                        scored=target / anchor - 1, src=src))
    return out


def cells(raw, show=True):
    if show:
        n_off = sum(1 for x in raw if x["src"] == "官方结算")
        print(f"【一】分档实测：可用 {len(raw)} 天（UTC03 那根 × 前一交易日为锚）；其中目标=官方结算只有 "
              f"{n_off} 天 ⇒ 绝大多数是 Yahoo 收盘代理（已明写，别当官方口径引）")
        print(f"{'档':22s}{'n':>4s}{'a均值':>8s}{'残差均值':>9s}{'残差σ':>8s}{'打分收益μ':>10s}"
              f"{'最不利一根':>13s}{'不利频率':>9s}{'μ/σ²':>8s}")
    res = {}
    for name, pred in BUCKETS:
        g = [x for x in raw if pred(x["a"])]
        if not g:
            continue
        r = [x["resid"] for x in g]
        sc = [x["scored"] for x in g]
        sd = (st.pvariance(r) * len(r) / (len(r) - 1)) ** .5 if len(r) > 1 else float("nan")
        bad = [v for v in sc if v < 0]
        res[name] = dict(n=len(g), a=st.mean([x["a"] for x in g]), resid=st.mean(r), sd=sd,
                         mu=st.mean(sc), worst=min(sc), freq_bad=len(bad) / len(g),
                         mean_bad=(st.mean(bad) if bad else None),
                         kelly=(st.mean(sc) / (sd * sd)) if sd else float("nan"))
        if show:
            v = res[name]
            tail = "   无不利样本" if not bad else f"{v['worst']*100:+12.2f}%"
            print(f"{name:22s}{v['n']:4d}{v['a']*100:+7.2f}%{v['resid']*100:+8.3f}%{v['sd']*100:7.3f}%"
                  f"{v['mu']*100:+9.2f}%{tail:>15}{v['freq_bad']*100:+8.1f}%{v['kelly']:7.1f}x")
    if show:
        print("  ⇒ `μ/σ²` 那一列每档要么远大于 1、要么符号相反（跳涨喊加 25 倍仓、跳跌喊反着做空）"
              "⇒ **这条公式在本资产/本目标函数上没有定仓资格**，留着只作为'它失效了'的证据。")
    return res


def rank_in(col, value, lower_better):
    return 1 + sum(1 for x in col if (x < value if lower_better else x > value))


def cell_score(col, value, lower_better):
    """官方表那一格的 z 贡献 = 权重 × 40 × (maxRank − rank)/(maxRank − minRank)。"""
    n = len(col)
    return WEIGHT * 40 * (n - rank_in(col, value, lower_better)) / (n - 1)


def sizing(cs, prob_from="a≥+1%", table=None):
    c = cs["a≥+2%（跳涨）"]
    pc = cs[prob_from]
    if pc["mean_bad"] is None:
        print("【二】跳过：所选档没有不利样本，逆风无从取数")
        return
    rows, hdr, _ = ss.load(table or ss.tables()[-1])
    me = next(r for r in rows if r["A"] == ss.TEAM)
    dd_col = [ss._f(x[hdr["最大回撤"]]) for x in rows if ss._f(x[hdr["最大回撤"]]) is not None]
    cum_col = [ss._f(x[hdr["累计收益率"]]) for x in rows if ss._f(x[hdr["累计收益率"]]) is not None]
    cur_dd, cur_cum = ss._f(me[hdr["最大回撤"]]), ss._f(me[hdr["累计收益率"]])
    base = cell_score(cum_col, cur_cum, False) + cell_score(dd_col, cur_dd, True)

    def deltas(pp, day_ret, adverse):
        cum_new = (1 + cur_cum) * (1 + pp * day_ret) - 1
        d_cum = cell_score(cum_col, cum_new, False) - cell_score(cum_col, cur_cum, False)
        new_dd = max(cur_dd, -pp * day_ret) if (adverse and day_ret < 0) else cur_dd
        d_dd = cell_score(dd_col, new_dd, True) - cell_score(dd_col, cur_dd, True)
        return d_cum, d_dd

    q, e_bad, e_worst = pc["freq_bad"], pc["mean_bad"], pc["worst"]
    print(f"\n【二】顺风/逆风净分表（单位：分，相对现值）")
    print(f"  我方现值：最大回撤 {cur_dd*100:.4f}% ⇒ 名次 {rank_in(dd_col, cur_dd, True)}/{len(dd_col)}"
          f"｜累计收益率 {cur_cum*100:.4f}% ⇒ 名次 {rank_in(cum_col, cur_cum, False)}/{len(cum_col)}"
          f"｜两格合计贡献 {base:.2f} 分")
    print(f"  顺风：跳涨档实测 μ={c['mu']*100:+.2f}%/天（n={c['n']}，**无一根不利**）")
    print(f"  逆风：{prob_from} 档实测 ⇒ 不利频率 {q:.1%}、不利日均值 {e_bad*100:+.2f}%、最惨 {e_worst*100:+.2f}%")
    print(f"        （不用跳涨档自己的 0% 不利频率——18 天没有尾部样本，那是**没观测到**不是**不会发生**）")
    print(f"  {'仓位p':>6s}{'顺风Δcum':>9s}{'顺风Δ回撤':>10s}{'逆风Δcum':>9s}{'逆风Δ回撤':>10s}"
          f"{'加权净':>9s}{'加权净·最惨尾':>14s}")
    best = None
    for pp in PS_GRID:
        uc, ud = deltas(pp, c["mu"], False)
        bc, bd = deltas(pp, e_bad, True)
        wc, wd = deltas(pp, e_worst, True)
        mix = (1 - q) * (uc + ud) + q * (bc + bd)
        mixw = (1 - q) * (uc + ud) + q * (wc + wd)
        if best is None or mix > best[1]:
            best = (pp, mix)
        print(f"  {pp*100:5.0f}%{uc:+9.2f}{ud:+10.2f}{bc:+9.2f}{bd:+10.2f}{mix:+9.2f}{mixw:+14.2f}")
    print(f"  ⇒ 加权净分最高在 {best[0]*100:.0f}%（{best[1]:+.2f} 分）。**这是区间不是最优**："
          "逆风换一档（--prob-from）、或把'一天'展开成剩余多个交易日，结论都会动。")


def field_evidence():
    print("\n【三】全场实证：最新那张表里，敢交大仓位的队现在排第几（仓位 = 两张表相减反解）")
    field, n, m, day, pset, set_ = ss.backsolve(ss.tables()[-1], show=False)
    rows, hdr, _ = ss.load(ss.tables()[-1])
    rk = {x["A"]: ss._f(x[hdr["综合排名"]]) for x in rows}
    sc = {x["A"]: ss._f(x[hdr["总分"]]) for x in rows}
    qual = [(v["pos"], rk[a], sc[a]) for a, v in field.items() if rk.get(a) is not None]
    print(f"  记分日 {day}｜入榜 {len(qual)} 队｜总分中位 {st.median([x[2] for x in qual]):.3f}")
    for lo, hi, tag in ((0.999, 1e9, "|pos|≥100%"), (0.5, 0.999, "50~100%"), (0.2, 0.5, "20~50%"),
                        (0.05, 0.2, "5~20%"), (0.0, 0.05, "≤5%")):
        g = [x for x in qual if lo <= abs(x[0]) < hi]
        if g:
            print(f"  {tag:11s} n={len(g):3d}  名次中位 {int(st.median([x[1] for x in g])):3d}"
                  f"｜最好 {int(min(x[1] for x in g)):3d}｜总分中位 {st.median([x[2] for x in g]):.3f}")
    top = sorted(qual, key=lambda x: x[1])[:20]
    ps_ = sorted(x[0] for x in top)
    print(f"  头部 20 名当天仓位：min {ps_[0]:+.2f} 中位 {st.median(ps_):+.2f} max {ps_[-1]:+.2f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cells", action="store_true", help="只跑【一】")
    ap.add_argument("--prob-from", default="a≥+1%", help="逆风取哪一档的实测")
    ap.add_argument("--table", default=None)
    a = ap.parse_args()
    raw = raw_series()
    cs = cells(raw)
    if not a.cells:
        sizing(cs, a.prob_from, a.table)
        field_evidence()


if __name__ == "__main__":
    main()
