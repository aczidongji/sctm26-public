#!/usr/bin/env python3
"""11/06 复盘：为什么「方向也判断错了」+ 累积盈利掉了多少。

只读，复现每日：提交价/方向标签/仓位/当日收益，并与官方 18 日表口径对账。
用法: python3 audit_out/audit_direction_1106.py
"""
import csv
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import parse_settlement as ps  # noqa: E402  复用项目自己的取行/结算逻辑

EPS = 0.01
DIR = {1: "涨", 0: "平", -1: "跌"}


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def tclass(r):
    """官方三分类：采用价/真值相对 T 日收盘 ±1% 派生（ε=1%）。"""
    return 1 if r > EPS else (-1 if r < -EPS else 0)


def main():
    rows = list(csv.DictReader(open(os.path.join(ROOT, "data", "submissions_log.csv"))))
    mine = ps.pick_submitted_rows(rows)          # 取每个提交日真正交出去的那一行
    st = ps.ice_settles()
    anch = ps.anchor_log_view()

    rec = []
    for ad, r in sorted(mine.items()):
        d = ps._bj_day(r)
        a = f(r.get("anchor"))
        price = f(r.get("sub_price"))
        if price is None or not a:                # 只统计登记过实交值的日子
            continue
        pos = f(r.get("sub_pos"))
        if pos is None:
            pos = f(r.get("position")) or 0.0
        truth, tsrc, icec = ps.settle_of(d, ad, a, st, anch)
        if truth is None:
            continue
        r_pred = price / a - 1.0                  # 采用价相对锚（T 日收盘）
        r_true = truth / a - 1.0                 # 真值相对锚
        rec.append(dict(
            day=d, anchor=a, price=price, r_pred=r_pred, dir_pred=tclass(r_pred),
            label_card=r.get("label"), chg_card=f(r.get("chg_pct")),
            truth=truth, r_true=r_true, dir_true=tclass(r_true),
            pos=pos, pnl=pos * r_true, tsrc=tsrc, icec=icec,
            note=r.get("note") or "",
        ))
    rec.sort(key=lambda x: x["day"])

    print("=" * 118)
    print("逐日复盘：方向标签 / 价格 / 仓位 / 收益   （方向=采用价相对锚 ±1% 派生；真值=官方结算相对锚 ±1%）")
    print("=" * 118)
    print(f"{'提交日':<11}{'锚':>8}{'交价':>9}{'价偏差':>9}{'报方向':>7}{'卡标签':>7}"
          f"{'真值':>9}{'真涨跌':>9}{'真方向':>7}{'仓':>7}{'当日收益':>10}  命中")
    cum = 1.0
    hit = 0
    n_big = 0
    n_big_wrong = 0
    n_flat_pred = 0
    for x in rec:
        cum *= (1.0 + x["pnl"])
        ok = x["dir_pred"] == x["dir_true"]
        hit += ok
        if x["dir_true"] != 0:                    # 真实发生 >±1% 的大波动日
            n_big += 1
            n_big_wrong += (not ok)
        n_flat_pred += (x["dir_pred"] == 0)
        print(f"{x['day']:<11}{x['anchor']:>8.2f}{x['price']:>9.2f}{x['r_pred']*100:>8.2f}%"
              f"{DIR[x['dir_pred']]:>7}{str(x['label_card']):>7}{x['truth']:>9.2f}"
              f"{x['r_true']*100:>8.2f}%{DIR[x['dir_true']]:>7}{x['pos']*100:>6.0f}%"
              f"{x['pnl']*100:>9.3f}%  {'✓' if ok else '✗'}")

    print("-" * 118)
    n = len(rec)
    print(f"共 {n} 个已结算提交日 | 方向命中 {hit}/{n} = {hit/n:.4f}"
          f"（18 日官方表 Accuracy 0.5556 = 10/18，仅差 11/05 这根）")
    print(f"模型报「平」的天数 = {n_flat_pred}/{n}  |  市场真有 >±1% 大波动 = {n_big} 天，"
          f"其中模型报错 = {n_big_wrong} 天  ⇒ 大波动日方向命中 {n_big-n_big_wrong}/{n_big}")
    print(f"累计收益率(复利) = {(cum-1)*100:+.4f}%  （selfscore n={n}: +2.0634%）")

    # 11/04 与 11/05 的累积盈利贡献
    print("\n" + "=" * 118)
    print("最近两根：11/04 崩盘 / 11/05 反弹，对「累积盈利」的影响")
    print("=" * 118)
    c = 1.0
    for x in rec:
        before = c
        c *= (1.0 + x["pnl"])
        if x["day"] in ("2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05"):
            print(f"  {x['day']}  仓={x['pos']*100:+.0f}%  真涨跌={x['r_true']*100:+.2f}%  "
                  f"当日收益={x['pnl']*100:+.3f}%  累计 {before*100-100:+.4f}% → {c*100-100:+.4f}%")

    c18 = 1.0
    for x in rec:
        if x["day"] <= "2026-11-04":
            c18 *= (1.0 + x["pnl"])
    print(f"\n  【1104】18 日官方表 累计收益率 = {(c18-1)*100:+.4f}%  (官方 2.460794%)")
    print(f"  加 11/05 后 19 日        累计收益率 = {(cum-1)*100:+.4f}%  ⇒ 回吐 {(c18-cum)*100:.4f} pp")

    # 11/05 那张卡自己写的「无方向信息」告警
    x5 = next((x for x in rec if x["day"] == "2026-11-05"), None)
    if x5:
        print("\n" + "=" * 118)
        print("11/05 卡面自带的方向告警（节选）")
        print("=" * 118)
        for seg in x5["note"].split("|"):
            if "地板" in seg or "电子盘" in seg or "W 翻向" in seg:
                print("  " + seg.strip())


if __name__ == "__main__":
    main()
