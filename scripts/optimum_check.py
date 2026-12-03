#!/usr/bin/env python3
"""optimum_check.py：每日"最优两个数"核验器（10/12 正赛首日的教训固化成脚本）。

背景（docs/03 §25）：10/12 模型卡输出 104.14/平，而历史同档（a∈[−2%,−1)）结算归跌 50% > 归平 31.8%，
且 MAE 改进也更高 ⇒ 模型给的不是最优值，人工核验才有用。**人工每次现算不可复制、也不可审计**，
所以把这套现算写成一个脚本：每天 11:40 跑一次，它独立回答
「给定锚点 P 与电子盘 a，历史上最像今天的那些日子里，哪个预测价在**三分类命中**和 **MAE 改进**上最好」。

三个设计约束（都是前面几轮自己打脸之后加的）：
1. **k 近邻、不用人工分档**。分档（±1%、±2%）的边界是我事后挑的，挑边界=挑结论。
   这里按 |a| 的形状取最近的 K 天（默认 40），窗口宽度由数据自己决定。
2. **显著性对照无条件基率，不对照 33%**。 majority 类必须用置换检验 + Clopper-Pearson 下界才算数；
   不显著时**照抄模型卡**，脚本自己会打印"证据不足 ⇒ 不推翻卡片"。
3. **规则改动必须先过 leave-one-out 重放**。--replay 把现状规则（`frozen_dev`）、10/13 拍板过又当场
   退回影子的贴锚档（`anchor_dev`）、纯守锚，和 LOO 最优偏移放在同一天同一套公式里逐日对比
   （三分类 Acc / 比例口径 MAE 改进 / 官方口径美元 MAE），只有新版本在样本外**不输**才允许写进 `daily.py`。
   10/13 那次实际作用就是拦住自己：贴锚靠官方**首日 n=1** 的名次反算赢了，483 天一跑反而全面输
   （常规日 MAE 改进 +4.55% → 0.00%，三分类 46.0% → 44.4%）⇒ 见 docs/03 §35。

定位：**只读分析 + 打印建议**，本脚本绝不修改任何提交数值（数值仍由 daily.py 的冻结规则产出）。

用法:
  python3 scripts/optimum_check.py --anchor 104.72 --a -0.0138      # 手工喂今天的数
  python3 scripts/optimum_check.py --live                           # 自己去抓电子盘 UTC00-03 末价
  python3 scripts/optimum_check.py --replay                         # LOO 重放对比（决定要不要改参数）
  python3 scripts/optimum_check.py --kgrid                          # 常规日折价系数 ku/kd 分格扫描（§35④）
"""
import json
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import asian_live_backtest as alb  # noqa: E402

EPS = 0.01                      # 官方 ±1% 三分类边界
OFF_GRID = [round(x, 2) for x in
            [0.0, 0.2, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.4, 1.6]]
K_DEFAULT = 40


def cls(r, eps=EPS):
    return 1 if r > eps else (-1 if r < -eps else 0)


# 仓位幅度必须跟**在用的那一档**走，不许写死（10/16 审计 P2-8）。
# 读法与 shadow_track.current_profile() 完全同源：PROFILE 环境变量 → measured.json → 兜底。
_MEASURED = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "data", "measured.json")


def _cfg_extra():
    name = os.environ.get("PROFILE", "aggr")
    try:
        top = json.load(open(_MEASURED))["scorer"]["top"][name][0]
        return name, top.get("extra", {}) or {}, top.get("B", {}) or {}
    except Exception:
        return name, {}, {}


def _prof_name():
    return _cfg_extra()[0]


def _floor():
    return float(_cfg_extra()[2].get("minpos", 0.02))


def _jump():
    return float(_cfg_extra()[1].get("asian_jump_pos", 0.35))


def cname(c):
    return ["跌", "平", "涨"][c + 1]


def load_sigs():
    hourly, _ = alb.merge_hourly()
    daily, dorder = alb.load_daily()
    return alb.build_signals(hourly, daily, dorder)


def neighbors(sigs, a, k, exclude_date=None, before=None):
    """按 a 值最近的 k 天。exclude_date=排除自己（否则等于拿答案找邻居）；
    before=只用这一天**之前**的日子（真正的 point-in-time / expanding window，不给未来数据）。"""
    pool = [s for s in sigs if s["date"] != exclude_date and (before is None or s["date"] < before)]
    return sorted(pool, key=lambda s: abs(s["a"] - a))[:k]


def eval_offset(sub, a_proxy, off, anchor=None):
    """给定偏移 off（pred=P*(1+off*a_proxy)）在这组历史日子上的三分类命中与 MAE 改进。"""
    lab = cls(off * a_proxy)
    hit = sum(1 for s in sub if cls(s["ret"]) == lab)
    mae = sum(abs(off * a_proxy - s["ret"]) for s in sub) / len(sub)
    base = sum(abs(s["ret"]) for s in sub) / len(sub)   # 守锚点(off=0)的 MAE
    return {"label": lab, "hit": hit, "n": len(sub),
            "acc": hit / len(sub), "mae": mae, "mae_gain": 1 - mae / base if base else 0.0}


def perm_p(sub, lab, pool, reps=20000, seed=20261012):
    """置换检验：**零分布 = 从全体交易日随机抽同样天数**（即无条件类别基率），不是从近邻子集抽——
    从子集自己抽等于拿答案当零假设，p 会恒等于 0.5（10/12 第一版就犯了这个错，已修）。"""
    n = len(sub)
    obs = sum(1 for s in sub if cls(s["ret"]) == lab)
    rng = random.Random(seed)
    beats = 0
    for _ in range(reps):
        picks = [pool[rng.randrange(len(pool))] for _ in range(n)]
        if sum(1 for c in picks if c == lab) >= obs:
            beats += 1
    return (beats + 1) / (reps + 1)


def best_offsets(sub, a):
    """返回 (标签最优, MAE 最优)。平局用 MAE 打破，再用小偏移保守化。"""
    scored = [(o, eval_offset(sub, a, o)) for o in OFF_GRID]
    top_acc = max(e["acc"] for _, e in scored)
    cand = [(o, e) for o, e in scored if abs(e["acc"] - top_acc) < 1e-12]
    lab_best = min(cand, key=lambda x: (-x[1]["mae_gain"], abs(x[0])))
    mae_best = max(scored, key=lambda x: x[1]["mae_gain"])
    return lab_best, mae_best


def norm_a(a_pct):
    """`--a` 收的是**百分数**（−1.20 ⇒ −1.2%）；这里换算并拦住单位打错。

    10/13 自己踩过：传 `--a -0.0120` 想表达 −1.2% ⇒ 被解释成 −0.012%，
    于是邻居全取自 a∈[−0.1%,+0.1%] 那一堆，输出的 p 值和"最优两个数"看着正常、其实整份作废。
    """
    warn = None
    if abs(a_pct) > 20:
        raise SystemExit("--a=%g 超出合理范围（百分数；布伦特单日 |a| 历史最大 <20%%）"
                         "⇒ 确认是不是把小数比例乘了 10000" % a_pct)
    if 0 < abs(a_pct) < 0.15:
        warn = ("‼ 单位确认：本行按 %+.3f%% 解释（电子盘几乎没动）。"
                "若你想表达的是 %+.2f%%，正确写法是 --a %.2f"
                % (a_pct, a_pct * 100, a_pct * 100))
    return a_pct / 100.0, warn


def check_anchor(anchor, daily):
    """锚点必须能在本地结算序列里找到（否则整套近邻配对都在错的基础上）。"""
    hits = [d for d, v in daily.items() if abs(v - anchor) < 0.005]
    if hits:
        return "锚点 %.2f = 本地结算 %s ✓" % (anchor, max(hits))
    last = max(daily) if daily else "—"
    return ("⚠ 锚点 %.2f 不在本地结算序列里（最新 %s=%s）⇒ 确认这是**上一个已结算交易日**的官方值"
            % (anchor, last, ("%.2f" % daily[last]) if daily else "—"))


def report(a, anchor, sigs, k=K_DEFAULT, exclude_date=None):
    sub = neighbors(sigs, a, k, exclude_date)
    base = [cls(s["ret"]) for s in sigs]
    n_all = len(base)
    print("今天：a=%+.2f%%  锚点 P=%.2f  →  预测窗口 P→当日结算" % (a * 100, anchor))
    print("近邻样本：K=%d 天，a 覆盖 %+.2f%%..%+.2f%%（含 %s..%s）"
          % (len(sub), min(s["a"] for s in sub) * 100, max(s["a"] for s in sub) * 100,
             sub[0]["date"], sub[-1]["date"]))
    dist = {}
    for s in sub:
        dist[cls(s["ret"])] = dist.get(cls(s["ret"]), 0) + 1
    print("这些天结算类别：跌 %d (%.1f%%) / 平 %d (%.1f%%) / 涨 %d (%.1f%%)"
          % (dist.get(-1, 0), 100.0 * dist.get(-1, 0) / len(sub),
             dist.get(0, 0), 100.0 * dist.get(0, 0) / len(sub),
             dist.get(1, 0), 100.0 * dist.get(1, 0) / len(sub)))
    print("全样本基率：跌 %.1f%% / 平 %.1f%% / 涨 %.1f%%（n=%d）"
          % (100.0 * base.count(-1) / n_all, 100.0 * base.count(0) / n_all,
             100.0 * base.count(1) / n_all, n_all))

    lab_best, mae_best = best_offsets(sub, a)
    print("\n--- 偏移扫描（pred = P*(1+off*a)）---")
    for o, e in [(o, eval_offset(sub, a, o)) for o in OFF_GRID]:
        mark = ""
        if abs(o - lab_best[0]) < 1e-9:
            mark += " ←三分类最优"
        if abs(o - mae_best[0]) < 1e-9:
            mark += " ←MAE最优"
        print("  off=%.1f ⇒ pred %8.2f (%+.2f%%) 标签%s  命中 %5.1f%% (%2d/%d)  MAE改进 %+6.2f%%%s"
              % (o, anchor * (1 + o * a), o * a * 100, cname(e["label"]),
                 e["acc"] * 100, e["hit"], e["n"], e["mae_gain"] * 100, mark))

    off, e = lab_best
    pool = [cls(x["ret"]) for x in sigs]
    p = perm_p(sub, e["label"], pool)
    lo, hi = alb.boot_ci(e["hit"], e["n"])
    pred = anchor * (1 + off * a)
    print("\n--- 判定 ---")
    print("  三分类最优：off=%.1f  pred=%.2f  方向=%s  命中 %.1f%% CI[%.1f-%.1f]  置换 p=%.4f"
          % (off, pred, cname(e["label"]), e["acc"] * 100, lo * 100, hi * 100, p))
    print("  MAE 最优：off=%.1f  pred=%.2f（MAE改进 %.2f%%，三分类 %.1f%%）"
          % (mae_best[0], anchor * (1 + mae_best[0] * a), mae_best[1]["mae_gain"] * 100,
             mae_best[1]["acc"] * 100))
    ok = p < 0.05 and e["hit"] >= 8
    print("  门槛（预注册，§23.1 同一套）：p<0.05 且 命中数≥8 ⇒ %s"
          % ("**显著，可以作为建议**" if ok else "证据不足 ⇒ **照抄 daily.py 卡，不推翻**"))
    if ok:
        dev = pred / anchor - 1
        pos_sign = 1 if dev > 0 else (-1 if dev < 0 else 1)
        # 幅度**不能写死 2%**：那是 10/15 加注之前 price 档的地板。10/15 起在用档是 aggr、
        # 地板 0.08→0.10（10/16 第三次拍板）⇒ 印 ±2% 会让人照抄出一个与卡片不符的仓
        # （10/16 审计 P2-8）。跳涨日另按该档满档 jp，卡片上的实际值由 daily.py 决定。
        print("  >>> 最优两个数：预测价 %.2f | 方向 %s | 仓位符号 %s（W=1 要求价仓同号；"
              "幅度按在用档 %s 的地板 %.0f%%，跳涨日按满档 %.0f%%）"
              % (pred, cname(e["label"]), "%+.0f%%" % (100 * _floor() * pos_sign),
                 _prof_name(), 100 * _floor(), 100 * _jump()))
    return {"off": off, "pred": pred, "label": e["label"], "acc": e["acc"], "p": p, "ok": ok}


def frozen_dev(a, ku=1.0, kd=0.4, thr=0.02):
    """复刻 daily.apply_asian_rule **默认**的预测价偏移（跳涨 a>+2% ⇒ 价=电子盘 ⇒ dev=a；跳跌 dev=kd·a；
    常规 dev=ku|kd·a）。10/13 曾拍板把它改成贴锚，当天被下面的 old_vs_anchor 配对表推翻 ⇒ 默认不变，
    贴锚作为 `--asian-anchor` 影子档留在 B 行。"""
    return a if a > thr else kd * a if a < -thr else (ku if a > 0 else kd) * a


def anchor_dev(a, thr=0.02, tick=0.01, anchor=104.0):
    """影子档 B：常规日价格=锚±tick（dev=±tick/anchor），跳变日与现状同。
    anchor 只用来把 ±0.01 换成比例，取典型量级即可（任何合理锚点上它都是 1e-4 量级 ⇒ 三分类必判平）。"""
    if -thr <= a <= thr:
        return 0.0 if a == 0 else tick / anchor * (1 if a > 0 else -1)
    return frozen_dev(a, thr=thr)


def mcnemar_p(b, c):
    """配对显著性（McNemar 精确二项）：b=我对你错的次数、c=你对我不对的次数。"""
    n = b + c
    if n == 0:
        return 1.0
    m = min(b, c)
    tail = sum(math.comb(n, i) for i in range(m + 1)) * (0.5 ** n)
    return min(1.0, 2 * tail)


def replay(sigs, k=K_DEFAULT, pit=False):
    """leave-one-out：每天只用**别的日子**找近邻选偏移，逐日与冻结规则对比。
    --pit 时进一步只用**这一天之前**的日子（expanding window，真正的前视安全版本）。

    三种策略必须并排看，否则结论会骗人：
      F 冻结规则（现状）
      N 纯近邻（门槛不过就退回守锚点）—— 10/12 第一版重放就是这个，它把跳变日的电子盘行为扔了，
        所以 Acc 从 47.2% 掉到 42.2% 是**对照写错**、不是 kNN 不行
      H 混合 = 默认走 F，**只有近邻证据 p<0.05 且命中≥8 才覆盖**（这才是能上线的东西）
    """
    thr = 0.02
    pool_all = [cls(s["ret"]) for s in sigs]
    rows = []
    for s in sigs:
        hist = [x for x in sigs if x["date"] < s["date"]] if pit else sigs
        sub = neighbors(sigs, s["a"], k, exclude_date=s["date"],
                        before=s["date"] if pit else None)
        null_pool = [cls(x["ret"]) for x in hist if x["date"] != s["date"]]
        if len(sub) < max(15, k // 2) or len(null_pool) < 40:
            # PIT 前期样本不够 ⇒ 不许覆盖，走冻结（宁可不聪明，也不能偷看未来）
            lab_best = (0.0, {"label": 0, "hit": 0, "acc": 0.0})
            sig_enough = False
            p = 1.0
        else:
            lab_best, _ = best_offsets(sub, s["a"])
            p = perm_p(sub, lab_best[1]["label"], null_pool, reps=4000)
            sig_enough = p < 0.05 and lab_best[1]["hit"] >= 8
        f_dev = frozen_dev(s["a"])
        rows.append({"date": s["date"], "a": s["a"], "ret": s["ret"], "P": s["P"],
                     "f_lab": cls(f_dev), "f_dev": f_dev, "b_dev": anchor_dev(s["a"]), "z_dev": 0.0,
                     "n_dev": lab_best[0] * s["a"] if sig_enough else 0.0,
                     "h_dev": lab_best[0] * s["a"] if sig_enough else f_dev,
                     "sig": sig_enough, "k_off": lab_best[0], "p": p,
                     "reg": abs(s["a"]) <= thr})
    n = len(rows)

    def stats(key, seg=None):
        """返回 (三分类 Acc, 比例口径 MAE 改进率, 美元口径 MAE, 美元口径 MAE 改进率)。
        比例口径与 §25/§27 历史打印一致（dev 与 ret 都取小数比例），保持可比；
        美元口径才是官方口径：MAE=mean|采用价−结算价|、改进率=1−MAE/mean|锚−结算|
        ——首日 −74.61% = 1 − 3.37/1.93 已逐字节对上（docs/03 §34③）。"""
        seg = rows if seg is None else seg
        m = len(seg)
        acc = sum(1 for r in seg if cls(r["ret"]) == cls(r[key])) / m
        mae_p = sum(abs(r[key] - r["ret"]) for r in seg) / m
        base_p = sum(abs(r["ret"]) for r in seg) / m
        mae_u = sum(abs((r[key] - r["ret"]) * r["P"]) for r in seg) / m
        base_u = sum(abs(r["ret"] * r["P"]) for r in seg) / m
        return acc, 1 - mae_p / base_p, mae_u, 1 - mae_u / base_u

    reg_seg = [r for r in rows if r["reg"]]
    print("\n  %-34s %-8s %-9s %-9s %s" % ("策略", "三分类Acc", "MAE改进(比例口径)", "MAE改进(官方口径)", "官方MAE 美元/天"))
    print("  ---- 全 %d 天 ----" % n)
    for tag, key in (("F 现状(常规折价 ku=1.0/kd=0.4)", "f_dev"),
                     ("B 贴锚影子档(常规日 锚±0.01)", "b_dev"),
                     ("Z 纯守锚(dev=0=官方基线定义)", "z_dev"),
                     ("N 纯近邻(不过门槛退回守锚点)", "n_dev"),
                     ("H 混合(默认冻结，近邻显著才覆盖)", "h_dev")):
        acc, g_p, mae_u, g_u = stats(key)
        print("  %-34s %6.1f%%  %+10.2f%%  %+10.2f%%  %8.4f"
              % (tag, acc * 100, g_p * 100, g_u * 100, mae_u))
    print("  ---- 仅常规日 %d 天（F 与 B 只在这个天区 differ）----" % len(reg_seg))
    for tag, key in (("F 现状(折价)", "f_dev"), ("B 贴锚", "b_dev"), ("Z 纯守锚", "z_dev")):
        acc, g_p, mae_u, g_u = stats(key, reg_seg)
        print("  %-34s %6.1f%%  %+10.2f%%  %+10.2f%%  %8.4f"
              % (tag, acc * 100, g_p * 100, g_u * 100, mae_u))
    rev = [r for r in reg_seg if r["a"] * r["ret"] < 0 and abs(r["a"]) >= 0.005]
    if rev:
        win = sum(1 for r in rev if abs((r["b_dev"] - r["ret"]) * r["P"])
                  < abs((r["f_dev"] - r["ret"]) * r["P"]))
        print("  唯一站贴锚那边的证据：a 与结算反号且 |a|≥0.5%% 的常规日 n=%d（占常规日 %.1f%%）"
              "——现状 MAE %.3f → 贴锚 %.3f，贴锚逐日赢 %d/%d"
              % (len(rev), 100.0 * len(rev) / len(reg_seg), stats("f_dev", rev)[2],
                 stats("b_dev", rev)[2], win, len(rev)))
    else:
        print("  本样本内没有出现『a 与结算反号且 |a|≥0.5%』的常规日")
    # 配对显著性同样按 §29 口径打印：贴锚与现状逐日比 MAE，谁赢多少天。
    # 没有这一行，"尾部 80/80"就没有对照 —— 那正是 10/13 B 方案被误判的直接原因。
    bw = sum(1 for r in reg_seg if abs((r["b_dev"] - r["ret"]) * r["P"])
             < abs((r["f_dev"] - r["ret"]) * r["P"]))
    fw = sum(1 for r in reg_seg if abs((r["f_dev"] - r["ret"]) * r["P"])
             < abs((r["b_dev"] - r["ret"]) * r["P"]))
    print("  B vs F 逐日配对（仅常规日 n=%d）：贴锚赢 %d / 现状赢 %d / 同误差 %d  McNemar p=%.4f"
          % (len(reg_seg), bw, fw, len(reg_seg) - bw - fw, mcnemar_p(bw, fw)))

    for tag in ("n_dev", "h_dev"):
        b = sum(1 for r in rows if cls(r["ret"]) == cls(r[tag]) and cls(r["ret"]) != cls(r["f_dev"]))
        c = sum(1 for r in rows if cls(r["ret"]) != cls(r[tag]) and cls(r["ret"]) == cls(r["f_dev"]))
        print("  %s vs 冻结：多对 %d 天 / 多错 %d 天  McNemar p=%.4f" % (tag[:1].upper(), b, c, mcnemar_p(b, c)))
    over = [r for r in rows if r["sig"]]
    print("\n  近邻门槛通过的日子：%d/%d（其中常规日 %d、跳变日 %d）"
          % (len(over), n, sum(1 for r in over if r["reg"]), sum(1 for r in over if not r["reg"])))
    for scope, seg in (("仅常规日覆盖", [r for r in rows if r["reg"]]),
                       ("仅跳变日覆盖", [r for r in rows if not r["reg"]])):
        f_acc = sum(1 for r in seg if cls(r["ret"]) == cls(r["f_dev"])) / len(seg)
        h_acc = sum(1 for r in seg if cls(r["ret"]) == cls(r["h_dev"])) / len(seg)
        print("  %s(n=%3d)：冻结 Acc %.1f%% → 混合 %.1f%%" % (scope, len(seg), f_acc * 100, h_acc * 100))
    half = n // 2
    for t, seg in (("前半段", rows[:half]), ("后半段", rows[half:])):
        print("  %s(n=%d)：冻结 %.1f%% / 混合 %.1f%%"
              % (t, len(seg),
                 100.0 * sum(1 for r in seg if cls(r["ret"]) == cls(r["f_dev"])) / len(seg),
                 100.0 * sum(1 for r in seg if cls(r["ret"]) == cls(r["h_dev"])) / len(seg)))
    print("\n  混合规则实际改口的日子（前 15 个）：")
    for r in [x for x in rows if cls(x["h_dev"]) != cls(x["f_dev"])][:15]:
        print("    %s a=%+.2f%% ret=%+.2f%% 冻结%s(off=%.2f) → 混合%s(off=%.1f, p=%.4f)"
              % (r["date"], r["a"] * 100, r["ret"] * 100, cname(cls(r["f_dev"])),
                 r["f_dev"] / r["a"] if r["a"] else 0, cname(cls(r["h_dev"])), r["k_off"], r["p"]))
    return rows


def st_mean(v):
    return sum(v) / len(v)


def kgrid(sigs, thr=0.02, ks=None):
    """常规日折价系数 ku/kd 的分格扫描（docs/03 §35④）：按（涨/跌）×|a| 三档各找美元 MAE 最优 k，
    回答"现状的 1.0/0.4 还有没有油水"。⚠ 逐格最优是**在同一批样本上挑出来的上界**，
    只能用来判断"值不值得动"，不能直接当样本外预期，更不能拿来改生产值。"""
    reg = [s for s in sigs if abs(s["a"]) < thr]
    bands = [(0.0, 0.005), (0.005, 0.01), (0.01, thr)]
    ks = ks or [i / 100.0 for i in range(0, 201)]
    cur = lambda s: 1.0 if s["a"] > 0 else 0.4
    mae_of = lambda seg, kf: st_mean([abs(s["P"] * (1 + kf(s) * s["a"]) - s["settle"]) for s in seg])
    print("常规日 n=%d，报锚基线 MAE=%.4f（改进率 0%% 的定义）" % (len(reg), mae_of(reg, lambda s: 0.0)))
    print("  %-14s %4s  %-9s %-9s %-9s %s" % ("格", "n", "最优k", "最优MAE", "现状MAE", "省"))
    cells = {}
    for side in (1, -1):
        for lo, hi in bands:
            sub = [s for s in reg if (s["a"] > 0) == (side > 0) and lo <= abs(s["a"]) < hi]
            if len(sub) < 15:
                print("  %s [%.1f%%,%.1f%%) n=%d 太少，跳过"
                      % ("涨" if side > 0 else "跌", lo * 100, hi * 100, len(sub)))
                continue
            best = min((mae_of(sub, lambda s, k=k: k), k) for k in ks)
            now = mae_of(sub, cur)
            cells[(side, lo, hi)] = best[1]
            print("  %s [%.1f%%,%.1f%%) %4d  %8.2f  %9.4f  %9.4f  %+.4f"
                  % ("涨" if side > 0 else "跌", lo * 100, hi * 100, len(sub), best[1], best[0],
                     now, now - best[0]))
    def kf(s):
        side = 1 if s["a"] > 0 else -1
        for lo, hi in bands:
            if lo <= abs(s["a"]) < hi:
                return cells.get((side, lo, hi), cur(s))
        return cur(s)
    all_best, all_now = mae_of(reg, kf), mae_of(reg, cur)
    acc_best = sum(1 for s in reg if cls(s["ret"]) == cls(kf(s) * s["a"])) / len(reg)
    acc_now = sum(1 for s in reg if cls(s["ret"]) == cls(cur(s) * s["a"])) / len(reg)
    print("  六格全用样本内最优 k 组装：MAE %.4f → %.4f（省 %.4f 美元/天）；"
          "三分类 Acc %.1f%% → %.1f%%" % (all_now, all_best, all_now - all_best, acc_now * 100, acc_best * 100))
    print("  ⚠ 上界，不是预期（同一批 417 天上挑出来的）⇒ 增益小于 1 美分/天就**不动参数**。")
    return all_best, all_now


def main(argv):
    anchor = None
    a = None
    k = K_DEFAULT
    if "--anchor" in argv:
        anchor = float(argv[argv.index("--anchor") + 1])
    if "--a" in argv:
        a, warn = norm_a(float(argv[argv.index("--a") + 1]))
        if warn:
            print(warn + "\n")
    if "--k" in argv:
        k = int(argv[argv.index("--k") + 1])
    sigs = load_sigs()
    print("历史信号日：%d 天（%s..%s）\n" % (len(sigs), sigs[0]["date"], sigs[-1]["date"]))
    if "--replay" in argv:
        pit = "--pit" in argv
        print("模式：%s\n" % ("PIT expanding window（只用过去）" if pit else "LOO（近邻里排除自己，但含未来）"))
        replay(sigs, k, pit)
        return
    if "--kgrid" in argv:
        kgrid(sigs)
        return
    if "--ksweep" in argv:
        for kk in (20, 30, 40, 60, 80):
            print("\n========== K=%d ==========" % kk)
            replay(sigs, kk, pit="--pit" in argv)
        return
    if a is None:
        print("需要 --a（电子盘 a，百分数）；或用 asian_check.py 拿今天的 a")
        return
    daily, _ = alb.load_daily()
    print(check_anchor(anchor, daily) if anchor else
          "未给 --anchor ⇒ 用最后一天的 P=%.2f（仅供研究，实盘必须显式给官方结算）" % sigs[-1]["P"])
    if not anchor:
        anchor = sigs[-1]["P"]
    report(a, anchor, sigs, k)


if __name__ == "__main__":
    main(sys.argv[1:])
