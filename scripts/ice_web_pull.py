#!/usr/bin/env python3
"""ice_web_pull.py：**免费**抓 ICE 布伦特**主力结算价**（无订阅、无人转发），并对账。

诚实边界（10/12 实测环境后定的，别自欺）：
  · 能免费且稳的只有**主力那一根**——Yahoo `BZ=F` 收盘，docs/03 §22 已实证 == ICE 官方 Dec26 SETTLE（差 0.000%）。
  · **整条远期曲线抓不到**：Yahoo 只有主力；Barchart/Investing 对本环境返 403；Stooq 返 JS 挑战页；
    ICE Report Center 下载要登录。**没有免费可靠的多月曲线源**，所以本脚本**不假装能抓曲线**——
    硬写一个天天会静默断的爬虫，对一个"错一个数就废一次提交"的比赛是负资产。
  ⇒ 曲线仍走"人给 PDF / 手动 ICE Report Center 下载 → parse_ice_report.py 入库"这条**免费但手动**的路；
    本脚本负责的是**锚点自动化 + Yahoo 漂移哨兵**这两件能免费做好的事。

它到底给什么：
  1) `data/raw/ice/front_web.csv`：从 Yahoo 回填的主力结算序列（近 1 年，可 --range 拉长）。
  2) **哨兵对账**：Yahoo 主力 vs 已入库的官方 PDF 主力，逐日比；一旦哪天 Yahoo 事后修订/漂移超阈值就报警
     ——这等于把 docs/03 §14.1 的口径校验变成**每天自动跑、不依赖有人发 PDF**。
  3) 顺带打印最新曲线快照（读 curve_features.csv，标注"来自 PDF 入库"）。

用法:
  python3 scripts/ice_web_pull.py                # 抓+写+对账
  python3 scripts/ice_web_pull.py --range 2y     # 拉长回填窗口
  python3 scripts/ice_web_pull.py --check        # 只对上（不重新抓）
定位：只读网络 + 只写 data/raw/ice/，**绝不碰 daily.py 的任何提交数值**。
"""
import csv
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
ICE_DIR = os.path.join(ROOT, "data", "raw", "ice")
WEB = os.path.join(ICE_DIR, "front_web.csv")
OFFICIAL = os.path.join(ICE_DIR, "front.csv")          # parse_ice_report 产出的官方主力
THRESH = 0.05   # % —— 超过即视为 Yahoo 与官方口径有实质分歧（Yahoo 修订/口径漂移）


def _read(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def pull_front(rng="1y"):
    """复用 anchor 里已验证的 Yahoo 通道（query1 失败退 query2）。返回 [(date, settle), ...]。"""
    from anchor import yahoo_bars
    rows, err = yahoo_bars("BZ=F", "query1", rng)
    if err:
        rows, err = yahoo_bars("BZ=F", "query2", rng)
    if err or not rows:
        return None, err or "empty"
    return rows, None


def write_web(rows):
    os.makedirs(ICE_DIR, exist_ok=True)
    old = {r["date"]: r for r in _read(WEB)}
    for d, v in rows:
        old[d] = {"date": d, "front_settle": v, "source": "Yahoo BZ=F close"}
    out = sorted(old.values(), key=lambda r: r["date"])
    with open(WEB, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["date", "front_settle", "source"])
        w.writeheader()
        w.writerows(out)
    return out


def reconcile():
    """Yahoo 主力 vs 官方 PDF 主力，逐日对账 + 报警。"""
    web = {r["date"]: float(r["front_settle"]) for r in _read(WEB)}
    off = {r["date"]: float(r["front_settle"]) for r in _read(OFFICIAL)}
    if not web:
        print("（front_web.csv 为空，先跑不带 --check）")
        return
    if not off:
        print("官方 PDF 尚未入库任何一天 ⇒ 无法做 Yahoo↔官方对账；"
              "等你把某天结算单丢进 data/数据/ 跑 parse_ice_report.py 后，这里就会自动比对。")
        print("Yahoo 主力序列现有 %d 天，最新 %s = %.2f"
              % (len(web), max(web), web[max(web)]))
        return
    common = sorted(set(web) & set(off))
    print("=== Yahoo 主力 vs 官方 PDF 结算 对账（重叠 %d 天）===" % len(common))
    bad = 0
    for d in common:
        pct = (web[d] - off[d]) / off[d] * 100 if off[d] else 0
        flag = "  " if abs(pct) < THRESH else "⚠ "
        if abs(pct) >= THRESH:
            bad += 1
        print("  %s%s  Yahoo %8.2f  官方 %8.2f  差 %+.3f%%" % (flag, d, web[d], off[d], pct))
    if bad:
        print("‼ %d 天 Yahoo 与官方分歧超 %.2f%% —— 说明 Yahoo 事后修订或口径漂移，"
              "该以官方 SETTLE 为准，检查锚点来源！" % (bad, THRESH))
    else:
        print("✔ 全部重叠日 |差|<%.2f%% —— Yahoo 代理忠实，锚点可继续用 Yahoo（§14.1 稳）。" % THRESH)


def curve_note():
    """读 PDF 入库算出的曲线特征，明确标注来源，提醒曲线不是本抓取器的能力。"""
    feats = _read(os.path.join(ICE_DIR, "curve_features.csv"))
    if not feats:
        return
    r = feats[-1]
    print("\n（曲线快照·**来自 PDF 入库，非本脚本抓取**）%s 主力 %s %.2f | 次月 %s %.2f | "
          "换月缺口 %s%% | %s"
          % (r["date"], r["front_contract"], float(r["front_settle"]),
             r.get("c2_contract", "-"), float(r.get("c2_settle") or 0),
             r.get("roll_gap_pct", "-"), r.get("regime", "-")))
    print("  ⇒ 想要曲线每天自动更新：仍需有人发 PDF 或手动 ICE Report Center 下载 → parse_ice_report.py。")


def main(argv):
    rng = argv[argv.index("--range") + 1] if "--range" in argv else "1y"
    if "--check" not in argv:
        print("从 Yahoo 抓 BZ=F 主力结算（range=%s）…" % rng)
        rows, err = pull_front(rng)
        if err:
            print("!! Yahoo 不可达：%s（不猜数、不编造，docs/00 §3）" % err)
            return
        out = write_web(rows)
        print("✔ 写 %s：新增/更新至 %d 天（%s..%s）"
              % (os.path.relpath(WEB, ROOT), len(out), out[0]["date"], out[-1]["date"]))
    reconcile()
    curve_note()


if __name__ == "__main__":
    main(sys.argv[1:])
