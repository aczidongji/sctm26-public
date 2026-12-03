#!/usr/bin/env python3
"""verify_scoring_rules.py：把官方《每日结算与指标排名》的评分函数**逐列重算一遍**。

两种表型都要能验：
  ① 旧表（01/02/03 齐全）：十条逐日口径 + 03 聚合列由 02 逐日重算（10/15 起）；
  ② 新表（10/27 起只有「综合排名」一张）：12 项权重的 Z 分公式逐队复现、
     总分/名次零误差、权重由数据**反解**回来、80% 资格线（20×80% ⇒ ≥16 天）。
`docs/权重和记分规则/` 只给了规则文字与权重 xls（本机无 xlrd），所以权重不靠读 xls：
用 312 支入榜队的总分对 12 列 Z 做最小二乘，解出来的 W 必须与 `report_facts.SCORE_WEIGHTS` 一致。

跑法：python3 scripts/verify_scoring_rules.py [官方xlsx路径]
默认取**覆盖日期最新**的一份（与 parse_settlement.newest_table 同一口径）。
只读：不写台账、不改任何生产文件。
"""
import collections
import sys
import zipfile

import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parse_settlement as ps  # noqa: E402

OURS = "ID711504137"
EPS = 1e-9


def _default_path():
    return ps.newest_table(quiet=True)


def score_checks(d03, days=None):
    """新表：综合分公式逐队复现 + 权重反解 + 资格线。返回失败项数。"""
    import numpy as np
    import report_facts as rf
    W = rf.SCORE_WEIGHTS
    f = ps.f
    bad = 0
    print("  新表含 总分/综合排名 ⇒ 复现官方综合评分公式（%d 队）" % len(d03))
    ranked = [r for r in d03 if f(r.get("综合排名")) is not None]
    print("  入榜（综合排名非空）%d / %d 队；总分非空 %d 队"
          % (len(ranked), len(d03), sum(1 for r in d03 if f(r.get("总分")) is not None)))
    if abs(sum(W.values()) - 1) > 1e-12:
        print("  ✗ 权重合计 %.6f ≠ 1" % sum(W.values()))
        bad += 1
    ids, zmat, y = [], [], []
    for zh, w in W.items():
        col = zh + "_排名"
        if col not in d03[0]:
            print("  ✗ 缺列 %s ⇒ 无法复现" % col)
            return bad + 1
        vs = [f(r.get(col)) for r in d03 if f(r.get(col)) is not None]
        mx, mn = max(vs), min(vs)
        print("     %-14s 名次极值 max %-4g min %-4g（差 %g）" % (zh, mx, mn, mx - mn))
    for r in d03:
        zs = []
        ok = True
        for zh in W:
            v = f(r.get(zh + "_排名"))
            vs = [f(x.get(zh + "_排名")) for x in d03 if f(x.get(zh + "_排名")) is not None]
            mx, mn = max(vs), min(vs)
            if v is None:
                ok = False
                break
            zs.append(60 + 40 * (mx - v) / (mx - mn))
        if ok and f(r.get("总分")) is not None:
            ids.append(r.get("团队ID"))
            zmat.append(zs)
            y.append(f(r.get("总分")))
    Z = np.array(zmat)
    Y = np.array(y)
    total = Z @ np.array([W[zh] for zh in W])
    err = np.abs(total - Y)
    print("  %s 总分逐队复现：%d 队，最大误差 %g" % ("✓" if err.max() <= 1e-9 else "✗", len(Y), err.max()))
    if err.max() > 1e-9:
        bad += 1
    # 权重反解：W = lstsq(Z, Y)；公式若对，解必须与公布的权重一致
    w_hat, *_ = np.linalg.lstsq(Z, Y, rcond=None)
    w_doc = np.array([W[zh] for zh in W])
    werr = np.abs(w_hat - w_doc).max()
    print("  %s 权重由 %d 队总分反解：与公布值最大偏差 %g（%s）"
          % ("✓" if werr <= 1e-8 else "✗", len(Y), werr,
             "、".join("%s %.3f" % (zh, w) for zh, w in zip(W, w_hat))))
    if werr > 1e-8:
        bad += 1
    # 名次：1 + 严格更高分队伍数（只在入榜队里数）
    rank_bad = 0
    for r in ranked:
        t = f(r.get("总分"))
        if t is None:
            rank_bad += 1
            continue
        calc = 1 + sum(1 for x in ranked if (f(x.get("总分")) or -1e9) > t + 1e-12)
        if int(round(f(r.get("综合排名")))) != calc:
            rank_bad += 1
    print("  %s 综合名次逐队复现：%d 队入榜，不符 %d" % ("✓" if rank_bad == 0 else "✗", len(ranked), rank_bad))
    if rank_bad:
        bad += 1
    # 资格线：有效提交占比 < 初赛总交易日 80% 不进总排名
    min_days = int(__import__("math").ceil(0.8 * ps.TOTAL_SCORE_DAYS))
    left = ps.TOTAL_SCORE_DAYS - (days or ps.TOTAL_SCORE_DAYS)
    below_now = [r for r in d03 if f(r.get("有效提交占比")) is not None
                 and f(r.get("有效提交占比")) * ps.TOTAL_SCORE_DAYS < min_days - 1e-9]
    cannot = [r for r in d03 if f(r.get("有效提交占比")) is not None
              and f(r.get("有效提交占比")) * (days or 0) + left < min_days - 1e-9]
    must_all = [r for r in d03 if f(r.get("有效提交占比")) is not None
                and abs(f(r.get("有效提交占比")) * (days or 0) + left - min_days) < 1e-9]
    print("  资格线：初赛 %d 天 × 80%% ⇒ ≥%d 天；表内 %s 天、余 %d 天"
          % (ps.TOTAL_SCORE_DAYS, min_days, days, left))
    if left > 0:
        print("     按**当前占比**折算 %d 天低于线的 %d 队（还会再交，不能当最终数）；"
              "**即使余下 %d 天全交也到不了 %d 天**的 %d 队（这批人已出局）"
              % (ps.TOTAL_SCORE_DAYS, len(below_now), left, min_days, len(cannot)))
        print("     余下必须**一天不缺**才能达线的 %d 队（含我方时尤其要盯）" % len(must_all))
    else:
        # 收官态（余 0 天）：不再有"还会再交"，低于线即最终出局；must_all 是恰好压线的那批。
        print("     收官态（余 0 天）：低于线的 %d 队 = 最终出局数；有效天数恰为 %d 天的 %d 队压线入榜"
              % (len(below_now), min_days, len(must_all)))
    # 11/6 纠偏（docs/03 §80④）：这里旧版打印"入榜门槛 = 2/3"，是把**余天算术**当成了政策。
    # `综合排名 = NA` 的真实判据是「有效提交天数 + 剩余记分日数 < min_days」，
    # 八份表 × 405 队逐队检验违例 0 ⇒ 细则的 80% 没有例外。下面两个占比只作观测。
    print("     观测：入榜最低占比 %s / 未入榜最高占比 %s"
          % (min((f(r.get("有效提交占比")) for r in ranked), default=None),
             max((f(r.get("有效提交占比")) for r in d03 if r not in ranked
                  and f(r.get("有效提交占比")) is not None), default=None)))
    na_min = max((f(r.get("有效提交占比")) * (days or 0) for r in d03
                  if f(r.get("有效提交占比")) is not None
                  and f(r.get("综合排名")) is None), default=None)
    rk_min = min((f(r.get("有效提交占比")) * (days or 0) for r in ranked), default=None)
    print("     NA 判据核对：NA 队里最大有效天数 %s ｜ 入榜队里最小有效天数 %s ｜ 线 = %d 天（表内 %s + 余 %d）"
          % (None if na_min is None else round(na_min, 6),
             None if rk_min is None else round(rk_min, 6), min_days, days, left))
    return bad



def tab(z, sp, sst, name):
    raw = ps.rows(z, sp.get(name), sst)
    if not raw:
        return []
    hdr = {v: c for c, v in raw[0].items()}
    return [{k: r.get(c) for k, c in hdr.items()} for r in raw[1:]]


def sgn(x):
    return 0 if abs(x) < 1e-12 else (1 if x > 0 else -1)


def three_class(price, base):
    x = price / base - 1.0
    return 1 if x > 0.01 else (-1 if x < -0.01 else 0)


def main(path):
    z = zipfile.ZipFile(path)
    sp = ps.sheet_paths(z)
    sst = ps.shared(z)
    by_path = {p: n for n, p in sp.items()}
    rk_name = by_path.get(ps.rank_sheet(sp))
    d01 = tab(z, sp, sst, "01_每日提交")
    d02 = tab(z, sp, sst, "02_每日结算")
    d03 = tab(z, sp, sst, rk_name) if rk_name else []
    print("== %s ==" % os.path.basename(path))
    print("   含 sheet：%s" % ("、".join(sorted(sp)) or "(无)"))
    bad = 0
    if d03 and "总分" in d03[0] and "综合排名" in d03[0]:
        bad += score_checks(d03, ps.score_days_from_rank(ps.rows(z, sp[rk_name], sst)))
    if not d02:
        print("   这份文件没有 02_每日结算 表（10/14 起官方只发 03）⇒ 十条逐日口径无法就地复现；")
        print("   上式综合分复现%s。" % ("已通过" if bad == 0 else "**失败 %d 项**" % bad))
        return 0 if bad == 0 else 1
    print("   02 %d 行 / 03 %d 队 / 01 %d 行" % (len(d02), len(d03), len(d01)))
    f = ps.f
    n = len(d02)
    checks = [
        ("基准预测价格 ≡ T日收盘价（官方基准 = 报锚）",
         sum(1 for r in d02 if abs(f(r["基准预测价格"]) - f(r["T日收盘价"])) > EPS)),
        ("预测误差 = 采用预测价格 − T+1收盘价",
         sum(1 for r in d02 if abs(f(r["预测误差"]) - (f(r["采用预测价格"]) - f(r["T+1收盘价"]))) > EPS)),
        ("市场收益率 = T+1收盘/T收盘 − 1",
         sum(1 for r in d02 if abs(f(r["市场收益率"]) - (f(r["T+1收盘价"]) / f(r["T日收盘价"]) - 1)) > 1e-12)),
        ("策略收益率 = 持仓比例 × 市场收益率",
         sum(1 for r in d02 if abs(f(r["策略收益率"]) - f(r["持仓比例"]) * f(r["市场收益率"])) > 1e-12)),
        ("当日盈亏 = 期初可用本金 × 策略收益率",
         sum(1 for r in d02 if abs(f(r["当日盈亏"]) - f(r["期初可用本金"]) * f(r["策略收益率"])) > 1e-8)),
        ("预测方向 = (采用价/基准价 − 1) 按 ±1% 三档",
         sum(1 for r in d02 if int(f(r["预测方向"])) != three_class(f(r["采用预测价格"]), f(r["基准预测价格"])))),
        ("实际方向 = (T+1/T − 1) 按 ±1% 三档",
         sum(1 for r in d02 if int(f(r["实际方向"])) != three_class(f(r["T+1收盘价"]), f(r["T日收盘价"])))),
    ]
    for name, bad in checks:
        print("  %s %-46s 反例 %d/%d" % ("✓" if bad == 0 else "✗", name, bad, n))

    # W（方向一致交易）：只在"价与仓都来自当日提交"的行上判，填充行单列
    real = [r for r in d02 if r["仓位来源"] == "当日提交" and r["预测来源"] == "当日提交"]
    badw = [r for r in real
            if int(f(r["方向一致交易"])) != (1 if sgn(f(r["采用预测价格"]) - f(r["基准预测价格"]))
                                             == sgn(f(r["持仓比例"])) else 0)]
    print("  %s W=1 ⟺ sign(采用价−基准价) == sign(持仓比例)     反例 %d/%d" % ("✓" if not badw else "✗", len(badw), len(real)))
    flat = [r for r in real if abs(f(r["采用预测价格"]) - f(r["基准预测价格"])) < 1e-12 and f(r["持仓比例"]) != 0]
    print("     ├─ 报价恰好=基准价 且带仓：%d 行，其中 W=1 的 %d 行 ⇒ 该格一律非正常交易"
          % (len(flat), sum(1 for r in flat if int(f(r["方向一致交易"])) == 1)))
    filled = [r for r in d02 if not (r["仓位来源"] == "当日提交" and r["预测来源"] == "当日提交")]
    print("     └─ 被填充的行（漏交/填错）：%d 行，其中 W=1 的 %d 行" % (
        len(filled), sum(1 for r in filled if int(f(r["方向一致交易"])) == 1)))

    # 03 聚合列从 02 逐日重算
    by = collections.defaultdict(list)
    for r in d02:
        by[r["团队ID"]].append(r)
    off = {r["团队ID"]: r for r in d03}
    err = collections.Counter()
    swA_bad = swB_bad = 0
    for t, rs in by.items():
        if t not in off:
            continue
        o, k = off[t], len(rs)
        L = sorted(rs, key=lambda r: r["结算日"])
        cash = peak = f(L[0]["期初可用本金"])
        mdd = win = cur = 0
        for r in L:
            cash += f(r["当日盈亏"])
            peak = max(peak, cash)
            mdd = max(mdd, (peak - cash) / peak)
            s = sgn(f(r["当日盈亏"]))
            cur = cur + 1 if s < 0 else 0
            win = max(win, cur)
        sags = [sgn(f(r["策略收益率"])) for r in L]
        # ⚠ 盈亏切换频率：这一列在**相邻两份官方表里口径不同**（10.8 表是 B、10.9 表是 A，见下方并列打印）。
        #    所以这里两种都算，只报当前这份文件吻合哪一种，不把它当"已锁死的官方定义"用（docs/03 §41）。
        nz = [a for a in sags if a != 0]
        swA = (sum(1 for a, b in zip(nz, nz[1:]) if a * b < 0) / (len(nz) - 1)
               if len(nz) >= 2 else 0.0)                                   # A：丢掉零收益日再算，分母 = 非零日数−1
        swB = (sum(1 for a, b in zip(sags, sags[1:]) if a * b < 0) / (len(L) - 1)
               if len(L) >= 2 else 0.0)                                    # B：保留零收益日（相邻有一日为 0 就不算切换），分母 = 总日数−1
        sw = (swA, swB)
        want = {
            "MAE": sum(abs(f(r["预测误差"])) for r in rs) / k,
            "RMSE": (sum(f(r["预测误差"]) ** 2 for r in rs) / k) ** 0.5,
            "Accuracy": sum(1 for r in rs if r["预测方向"] == r["实际方向"]) / k,
            "盈利交易日占比": sum(1 for r in rs if f(r["当日盈亏"]) > 0) / k,
            "累计收益率": f(L[-1]["累计收益率"]),
            "正常交易占比": sum(1 for r in rs if int(f(r["方向一致交易"])) == 1) / k,
            "最大连续亏损天数": win,
            "最大回撤": mdd,
            # 这两列数的是**原始提交是否有效**，不是采用值（按采用值算会有 14/19 队对不上）
            "主动交易天数": sum(1 for r in rs if int(f(r["原始有效仓位"])) == 1),
            "有效提交天数": sum(1 for r in rs if int(f(r["原始有效预测"])) == 1 and int(f(r["原始有效仓位"])) == 1),
        }
        for kk, vv in want.items():
            a = f(o.get(kk))
            if a is None:
                err[kk + "(缺列)"] += 1
            elif abs(a - vv) > 1e-6:
                err[kk] += 1
        ow = f(o.get("盈亏切换频率"))
        if ow is not None:
            if abs(ow - sw[0]) > 1e-6:
                swA_bad += 1
            if abs(ow - sw[1]) > 1e-6:
                swB_bad += 1
    print("  03 表聚合列由 02 逐日重算（%d 队）：" % len(by))
    for kk in ["MAE", "RMSE", "Accuracy", "盈利交易日占比", "累计收益率", "正常交易占比",
               "最大连续亏损天数", "最大回撤", "主动交易天数", "有效提交天数"]:
        print("     %s %-14s 不符 %d 队" % ("✓" if err[kk] == 0 else "✗", kk, err[kk]))
    print("     ⚠ 盈亏切换频率：口径**在这两份相邻表之间变过**，两种候选并列打印，不写死（§41）")
    print("        A 丢零收益日、分母=非零日数−1 ⇒ 不符 %d 队 | B 保留零日、分母=总日数−1 ⇒ 不符 %d 队"
          % (swA_bad, swB_bad))

    # 01 表格式实证
    if d01:
        src = collections.Counter(r["仓位来源"] for r in d01)
        print("  01 仓位来源分布：", dict(src))
        bad_fmt = [r for r in d01 if r["仓位来源"] == "填错按空仓"]
        print("  `仓位无效` 样本的原始写法（%d 行）：%s" % (
            len(bad_fmt), sorted({str(r["原始目标仓位"]) for r in bad_fmt})[:14]))
        print("  正常行的原始写法样例：%s" % sorted({str(r["原始目标仓位"]) for r in d01 if r["仓位来源"] == "当日提交"})[:8])

    mine = [r for r in d02 if r["团队ID"] == OURS]
    if mine:
        print("  我方 %d 行：" % len(mine))
        for r in mine:
            print("    %s 基准 %s 采用 %s 结算 %s 误差 %+.2f 仓 %+.4f 盈亏 %.1f 元 预方 %s 实方 %s W %s 来源 %s/%s" % (
                r["提交日"], r["基准预测价格"], r["采用预测价格"], r["T+1收盘价"], f(r["预测误差"]),
                f(r["持仓比例"]), f(r["当日盈亏"]), r["预测方向"], r["实际方向"], r["方向一致交易"],
                r["仓位来源"], r["预测来源"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else _default_path()))
