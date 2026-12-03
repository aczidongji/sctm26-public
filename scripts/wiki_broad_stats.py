#!/usr/bin/env python3
"""BROAD attention-index stats vs the 10-page baseline.

Loads data/raw/wiki_pageviews_broad.csv, builds three composites:
  BROAD   = sum of ALL articles per day
  EN      = sum of en__* columns
  NONEN   = sum of every non-en column
30-day rolling z-score uses the SAME convention as event_backtest.stage_wiki:
  ds=sorted days; for i>=30: mean/stdev over ds[i-30:i]; stdev or 1.0; z=(v-m)/s
Signal day D -> NEXT TRADING DAY (first BZ date > D) return from BZ_F Close.
A "trading day" = a date present in BZ_F; a "weekend" = a date NOT in BZ_F.

Reports for each composite: (a) P(|next|>=2%) spike(z>=1.5, z>=2) vs calm;
(b) mean|next| spike vs calm; (c) P(sign(next)==sign(today)) on jump-today&spike
vs jump-today&nospike; (d) weekend info-hole (Fri jump & weekend spike -> Mon
continuation, with n) vs Fri jump & no-spike baseline.
"""
import csv
import os
import statistics
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BROAD = os.path.join(ROOT, "data", "raw", "wiki_pageviews_broad.csv")
BZ = os.path.join(ROOT, "data", "raw", "BZ_F_daily_max.csv")
JUMP = 0.02
Z_TH = (1.5, 2.0)

def load_bz():
    rows = []
    with open(BZ) as f:
        for r in csv.DictReader(f):
            rows.append((r["Date"][:10], float(r["Close"])))
    rows.sort()
    days = [d for d, _ in rows]
    ret = {rows[i][0]: rows[i][1] / rows[i - 1][1] - 1.0 for i in range(1, len(rows))}
    return days, ret, set(days)

def load_series():
    """Return per-column day->value dicts and the three composite day->sum dicts."""
    series = defaultdict(dict)
    with open(BROAD) as f:
        rd = csv.DictReader(f)
        cols = [c for c in rd.fieldnames if c != "date"]
        for r in rd:
            for c in cols:
                if r.get(c):
                    series[c][r["date"]] = float(r[c])
    comp_all, comp_en, comp_non = {}, {}, {}
    for c in cols:
        for d, v in series[c].items():
            comp_all[d] = comp_all.get(d, 0.0) + v
            if c.startswith("en__"):
                comp_en[d] = comp_en.get(d, 0.0) + v
            else:
                comp_non[d] = comp_non.get(d, 0.0) + v
    return comp_all, comp_en, comp_non, cols

def zscores(vals):  # EXACT stage_wiki convention
    ds = sorted(vals)
    out = {}
    for i, d in enumerate(ds):
        if i < 30:
            continue
        win = [vals[x] for x in ds[i - 30:i]]
        m = statistics.mean(win)
        s = statistics.stdev(win) or 1.0
        out[d] = (vals[d] - m) / s
    return out

def pct(x):
    return "%.3f" % x if x is not None else "  -  "

def analyze(name, z):
    # (a)(b) next-day jump/return split by spike vs calm (for each threshold)
    paired = []  # (d, z, next_ret)
    for d, zz in z.items():
        nxt = min((x for x in bz_days if x > d), default=None)
        if nxt is None:
            continue
        r = bz_ret.get(nxt)
        if r is None:
            continue
        paired.append((d, zz, r))
    print("\n== %s ==  (paired signal-days=%d)" % (name, len(paired)))
    allj = [abs(r) >= JUMP for _, _, r in paired]
    m_all = [abs(r) for _, _, r in paired]
    print("   base P(|next|>=2%%)=%.3f  mean|next|=%.4f  (n=%d)"
          % (statistics.mean(allj), statistics.mean(m_all), len(paired)))
    for t in Z_TH:
        sp = [abs(r) >= JUMP for _, zz, r in paired if zz >= t]
        cl = [abs(r) >= JUMP for _, zz, r in paired if zz < t]
        spm = [abs(r) for _, zz, r in paired if zz >= t]
        clm = [abs(r) for _, zz, r in paired if zz < t]
        lift = (statistics.mean(spm) / statistics.mean(clm) - 1) if clm and statistics.mean(clm) else None
        print("   z>=%.1f (a) P(jump): spike=%.3f (n=%d)  calm=%.3f (n=%d)"
              % (t, pct_v(statistics.mean(sp)) if sp else 0, len(sp),
                 pct_v(statistics.mean(cl)) if cl else 0, len(cl)))
        print("   z>=%.1f (b) mean|r|: spike=%.4f  calm=%.4f  lift=%s"
              % (t, statistics.mean(spm) if spm else 0, statistics.mean(clm) if clm else 0,
                 ("%+.1f%%" % (lift * 100)) if lift is not None else "-"))
    # (c) conditional direction: jump-today & spike vs jump-today & no-spike
    for t in Z_TH:
        agree_sp, agree_no = [], []
        for d, zz, r in paired:
            rt = bz_ret.get(d)          # return TODAY (only if d is a trading day)
            if rt is None or abs(rt) < JUMP:
                continue                # requires jump-today
            sgn = (rt > 0) == (r > 0)
            (agree_sp if zz >= t else agree_no).append(sgn)
        ps = statistics.mean(agree_sp) if agree_sp else None
        pn = statistics.mean(agree_no) if agree_no else None
        print("   z>=%.1f (c) dir P(sign(next)==sign(today)): spike=%.3f (n=%d)  nospike=%.3f (n=%d)"
              % (t, ps if ps else 0, len(agree_sp), pn if pn else 0, len(agree_no)))
    # (d) weekend info-hole: Fri(trading day) with a non-trading gap before next trading day
    cont_sp, cont_no = [], []
    for d, zz, r in paired:
        rt = bz_ret.get(d)
        if rt is None or abs(rt) < JUMP:
            continue
        nd = min((x for x in bz_days if x > d), default=None)
        if nd is None:
            continue
        gap = [x for x in zcal if d < x < nd]     # non-trading days between D and next trading day
        if not gap:
            continue                                # not Fri-like (consecutive trading days)
        spike = any(z.get(g, 0.0) >= 2.0 for g in gap)
        agree = (rt > 0) == (r > 0)                 # Monday continues Friday's move
        (cont_sp if spike else cont_no).append(agree)
    ps = statistics.mean(cont_sp) if cont_sp else None
    pn = statistics.mean(cont_no) if cont_no else None
    print("   (d) weekend-hole Fri-jump->Mon continuation: spike=%.3f (n=%d)  nospike=%.3f (n=%d)"
          % (ps if ps else 0, len(cont_sp), pn if pn else 0, len(cont_no)))

def pct_v(x):
    return x

def main():
    global bz_days, bz_ret, zcal
    if not os.path.exists(BROAD):
        print("!! missing %s — run scripts/wiki_pull_broad.py first" % BROAD)
        return
    bz_days, bz_ret, cal = load_bz()
    comp_all, comp_en, comp_non, cols = load_series()
    zcal = [d for d in comp_all if d not in cal]     # non-trading calendar days in the attention series
    nz = len([c for c in cols])
    en_n = len([c for c in cols if c.startswith("en__")])
    print("loaded %d article columns (%d en, %d non-en); attention days=%d; BZ trading days=%d"
          % (nz, en_n, nz - en_n, len(comp_all), len(bz_days)))
    print("BASELINE (10-page): spike mean|r| +24%; dir 59.1% (2024+,n=22); weekend-hole 62.5% vs 45.8%")
    for nm, comp in (("BROAD (all langs)", comp_all),
                     ("ENGLISH-only", comp_en),
                     ("NON-ENGLISH", comp_non)):
        analyze(nm, zscores(comp))

if __name__ == "__main__":
    main()
