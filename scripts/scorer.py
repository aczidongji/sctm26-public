#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自建打分器（docs/02 §5.5）—— 把通知 §二(3) 表里的 4 维 18 项指标全部实现。

指标清单与口径假设（都写死在这里，复赛报告直接引用；组委会公布权重后只改 WEIGHT_PROFILES）：

  方向判断  accuracy, macro_f1, micro_f1, weighted_f1, weighted_recall, mcc(3 类)
  价格预测  mae, rmse, mae_improve, rmse_improve   （基准 = 上一交易日收盘，即随机游走）
  策略表现  cum_return, win_rate, max_losing_streak, max_drawdown
  风险稳定  ret_vol, switch_freq, normal_share, active_days

两条实现期就发现的事实（对逆向评分函数有用）：
  * **Micro-F1 与 Accuracy 在单标签多分类里恒等**，所以"18 项"实际只有 17 个自由度 ——
    通知写 17 个指标是准确的，其中两项重复计分。
  * normal_share 在回测里恒为 1（我们永远会提交），**打分器无法对它做任何优化**；
    它是纯纪律分，只能靠 5.6 的运维拿满。

用法：
    from scorer import score_records, composite, WEIGHT_PROFILES
    sc = score_records(records)          # 一个窗口
    composite(sc, WEIGHT_PROFILES["price"])
"""
import math
import statistics

CLASSES = (-1, 0, 1)                  # -1 跌 / 0 平 / +1 涨
DIMENSIONS = {
    "direction": ["accuracy", "macro_f1", "micro_f1", "weighted_f1", "weighted_recall", "mcc"],
    # 绝对 MAE/RMSE 跨窗不可比（2007 年 $75 vs 2022 年 $100），只作为诊断值保留在 JSON 里；
    # 综合分用"较基准改进率"——这也正是通知里给的那两项。
    "price": ["mae_improve", "rmse_improve"],
    "strategy": ["cum_return", "win_rate", "losing_streak_score", "drawdown_score"],
    "risk": ["vol_score", "switch_score", "normal_share", "active_days"],
}
# 组委会权重未知 → 三种极端假设（docs/02 §5.5）
WEIGHT_PROFILES = {
    "price":    {"direction": 0.30, "price": 0.50, "strategy": 0.15, "risk": 0.05},
    "strategy": {"direction": 0.25, "price": 0.20, "strategy": 0.45, "risk": 0.10},
    "stability": {"direction": 0.25, "price": 0.20, "strategy": 0.10, "risk": 0.45},
    "flat":     {"direction": 0.25, "price": 0.25, "strategy": 0.25, "risk": 0.25},
}

# 归一化：把每个指标压到 [0,1]（越大越好）。bounds 是"参考队伍"量级，不是最优值。
# 一律按 (下界=数值小, 上界=数值大) 升序存；'low' 表示"数值越小越好"，取 1−z。
BOUNDS = {
    "accuracy":   ("high", 1 / 3, 0.75),
    "macro_f1":   ("high", 0.20, 0.70),
    "micro_f1":   ("high", 1 / 3, 0.75),
    "weighted_f1": ("high", 0.20, 0.75),
    "weighted_recall": ("high", 0.20, 0.75),
    "mcc":        ("high", -0.10, 0.35),
    "mae_improve": ("high", -0.15, 0.15),
    "rmse_improve": ("high", -0.15, 0.15),
    "mae_score":  ("low", 1.50, 3.00),        # 绝对 MAE（美元），仅作诊断，不进综合分
    "rmse_score": ("low", 2.00, 4.50),
    "cum_return": ("high", -0.10, 0.10),      # 20 交易日窗口
    "win_rate":   ("high", 0.30, 0.70),
    "losing_streak_score": ("low", 1, 8),
    "drawdown_score": ("low", 0.00, 0.15),
    "vol_score":  ("low", 0.000, 0.010),      # 日策略收益 stdev
    "switch_score": ("low", 0.15, 0.70),
    "normal_share": ("high", 0.80, 1.00),
    "active_days": ("high", 0.00, 1.00),
}


def clamp01(x):
    return 0.0 if x < 0 else (1.0 if x > 1 else x)


def normalize(name, value):
    if not isinstance(value, (int, float)) or isinstance(value, bool) or value != value:
        return float("nan")
    kind, lo, hi = BOUNDS[name]
    if hi == lo:
        return 0.5
    z = (value - lo) / (hi - lo)
    return clamp01(z) if kind == "high" else clamp01(1.0 - z)


def confusion(ytrue, ypred):
    m = {a: {b: 0 for b in CLASSES} for a in CLASSES}
    for t, p in zip(ytrue, ypred):
        m[t][p] += 1
    return m


def direction_metrics(ytrue, ypred):
    n = len(ytrue)
    if n == 0:
        return {k: float("nan") for k in DIMENSIONS["direction"]}
    C = confusion(ytrue, ypred)
    correct = sum(C[c][c] for c in CLASSES)
    acc = correct / n
    per = {}
    for c in CLASSES:
        tp = C[c][c]
        fp = sum(C[o][c] for o in CLASSES) - tp
        fn = sum(C[c][o] for o in CLASSES) - tp
        support = sum(C[c][o] for o in CLASSES)
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        per[c] = (f1, rec, support)
    macro = sum(per[c][0] for c in CLASSES) / 3.0
    wsum = sum(per[c][2] for c in CLASSES) or 1
    wf1 = sum(per[c][0] * per[c][2] for c in CLASSES) / wsum
    wrec = sum(per[c][1] * per[c][2] for c in CLASSES) / wsum
    # 3 类 MCC（sklearn 采用的广义式）
    s = float(n)
    t = [float(sum(C[c][o] for o in CLASSES)) for c in CLASSES]
    p = [float(sum(C[o][c] for o in CLASSES)) for c in CLASSES]
    num = correct * s - sum(a * b for a, b in zip(t, p))
    den = math.sqrt((s * s - sum(a * a for a in t)) * (s * s - sum(b * b for b in p)))
    mcc = num / den if den > 1e-12 else 0.0
    return {"accuracy": acc, "macro_f1": macro, "micro_f1": acc, "weighted_f1": wf1,
            "weighted_recall": wrec, "mcc": mcc}


def strategy_metrics(pos_ret):
    """pos_ret: 逐日策略收益（= pos × 标的收益）。"""
    n = len(pos_ret)
    if n == 0:
        return {k: float("nan") for k in ("cum_return", "win_rate", "max_losing_streak",
                                          "max_drawdown")}
    eq = 1.0
    peak = 1.0
    mdd = 0.0
    for r in pos_ret:
        eq *= (1.0 + r)
        peak = max(peak, eq)
        mdd = max(mdd, (peak - eq) / peak)
    wins = sum(1 for r in pos_ret if r > 0)
    streak = cur = 0
    for r in pos_ret:
        cur = cur + 1 if r < 0 else 0
        streak = max(streak, cur)
    return {"cum_return": eq - 1.0, "win_rate": wins / n,
            "max_losing_streak": streak, "max_drawdown": mdd}


def risk_metrics(pos_ret, positions, valid_flags):
    n = len(pos_ret)
    if n == 0:
        return {k: float("nan") for k in DIMENSIONS["risk"]}
    vol = statistics.stdev(pos_ret) if n > 1 else 0.0
    signs = [1 if r > 0 else (-1 if r < 0 else 0) for r in pos_ret]
    nz = [s for s in signs if s != 0]
    flips = sum(1 for i in range(1, len(nz)) if nz[i] != nz[i - 1])
    switch = flips / (len(nz) - 1) if len(nz) > 1 else 0.0
    normal = sum(1 for v in valid_flags if v) / n
    active = sum(1 for x in positions if abs(x) > 1e-12) / n
    return {"ret_vol": vol, "switch_freq": switch, "normal_share": normal,
            "active_days": active}


def score_records(recs):
    """一条窗口 = 一串逐日记录。
    必需字段: true_cls, pred_cls, pred_price, settle, prev_close, actual_ret,
              position, pos_ret, valid
    """
    ytrue = [r["true_cls"] for r in recs]
    ypred = [r["pred_cls"] for r in recs]
    out = dict(direction_metrics(ytrue, ypred))
    pred = [r["pred_price"] for r in recs]
    act = [r["settle"] for r in recs]
    n = len(recs)
    e = [pred[i] - act[i] for i in range(n)]
    base = [r["prev_close"] - r["settle"] for r in recs]
    mae = statistics.fmean([abs(x) for x in e]) if n else float("nan")
    rmse = math.sqrt(statistics.fmean([x * x for x in e])) if n else float("nan")
    bmae = statistics.fmean([abs(x) for x in base]) if n else float("nan")
    brmse = math.sqrt(statistics.fmean([x * x for x in base])) if n else float("nan")
    out["mae"] = mae
    out["rmse"] = rmse
    out["base_mae"] = bmae
    out["base_rmse"] = brmse
    out["mae_improve"] = (bmae - mae) / bmae if bmae else float("nan")
    out["rmse_improve"] = (brmse - rmse) / brmse if brmse else float("nan")

    pos_ret = [r["pos_ret"] for r in recs]
    out.update(strategy_metrics(pos_ret))
    out.update(risk_metrics(pos_ret, [r["position"] for r in recs],
                             [r.get("valid", True) for r in recs]))
    return out


def mean_or(rows, key):
    """跨窗聚合：对 list[dict] 的某个键取均值，非数（None/NaN/bool）跳过，全空 → NaN。"""
    vs = [r[key] for r in rows
          if isinstance(r.get(key), (int, float)) and not isinstance(r.get(key), bool)
          and r[key] == r[key]]
    return statistics.fmean(vs) if vs else float("nan")


# 归一化名 → score_records 输出键
KEYMAP = {"mae_score": "mae", "rmse_score": "rmse",
          "losing_streak_score": "max_losing_streak", "drawdown_score": "max_drawdown",
          "vol_score": "ret_vol", "switch_score": "switch_freq"}


def normalized_scores(sc):
    """18 项 → {维度: [0,1] 列表}。绝对 mae/rmse 不进综合分，只做诊断。"""
    out = {}
    for dim, names in DIMENSIONS.items():
        vals = []
        for nm in names:
            v = sc.get(KEYMAP.get(nm, nm))
            vals.append(normalize(nm, v))
        out[dim] = vals
    return out


def dim_mean(ns, dim):
    vs = [x for x in ns[dim] if x == x]
    return sum(vs) / len(vs) if vs else 0.5


def composite(sc, weights):
    ns = normalized_scores(sc)
    return sum(weights[d] * dim_mean(ns, d) for d in weights if d in ns)


if __name__ == "__main__":
    # 自测：构造两个已知答案的窗口，验证 18 项指标算得对
    # 1) 全对三分类 + 完美预测 + 恒定多头
    recs = []
    px = [70.0, 71.0, 70.5, 71.2, 72.0]
    for i in range(1, len(px)):
        chg = px[i] / px[i - 1] - 1
        cls = 1 if chg > 0.0025 else (-1 if chg < -0.0025 else 0)
        recs.append({"true_cls": cls, "pred_cls": cls, "pred_price": px[i],
                     "settle": px[i], "prev_close": px[i - 1],
                     "position": 0.1, "pos_ret": 0.1 * chg, "valid": True})
    a = score_records(recs)
    assert abs(a["accuracy"] - 1.0) < 1e-9 and abs(a["mcc"] - 1.0) < 1e-9, a
    assert abs(a["mae_improve"] - 1.0) < 1e-12 and abs(a["rmse_improve"] - 1.0) < 1e-12, a
    # 日策略收益符号 = [+,-,+,+] → 2 次翻转 / 3 个间隔
    assert abs(a["switch_freq"] - 2 / 3) < 1e-9, a
    print("自测 A（完美预测）: acc=%.3f mcc=%.3f mae=%.4f cum=%.4f switch=%.3f"
          % (a["accuracy"], a["mcc"], a["mae"], a["cum_return"], a["switch_freq"]))

    # 2) 全预测"涨"（退化预测）→ Macro-F1 / MCC 必须被重锤
    recs2 = [dict(r, pred_cls=1) for r in recs]
    b = score_records(recs2)
    print("自测 B（全预测涨）: acc=%.3f macro_f1=%.3f mcc=%.3f"
          % (b["accuracy"], b["macro_f1"], b["mcc"]))
    assert b["macro_f1"] < a["macro_f1"] and abs(b["mcc"]) < 1e-9

    # 3) 随机游走预测（pred=prev_close）→ 改进率必须为 0
    recs3 = [dict(r, pred_price=r["prev_close"], pred_cls=r["true_cls"]) for r in recs]
    c = score_records(recs3)
    assert abs(c["mae_improve"]) < 1e-12, c
    print("自测 C（k=0 基准）: mae=%.4f 改进=%.4f%%  rmse=%.4f 改进=%.4f%%"
          % (c["mae"], c["mae_improve"] * 100, c["rmse"], c["rmse_improve"] * 100))
    print("综合分（三种权重）:",
          {p: round(composite(a, w), 4) for p, w in WEIGHT_PROFILES.items()})
    # 4) 归一化方向必须锁死：'low' 类指标数值越小 → 得分越高
    assert normalize("losing_streak_score", 1) == 1.0
    assert normalize("losing_streak_score", 8) == 0.0
    assert normalize("drawdown_score", 0.0) == 1.0
    assert normalize("switch_score", 0.7) == 0.0
    assert normalize("vol_score", 0.0) == 1.0
    assert normalize("mcc", -0.1) == 0.0 and normalize("mae_improve", 0.15) == 1.0
    print("自测 D（归一化方向）: ok")
