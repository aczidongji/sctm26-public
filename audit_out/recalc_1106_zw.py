# -*- coding: utf-8 -*-
"""§11.8p 的量化支点：独立复算【1105】→【1106】两表我方 12 项的 Z×w 贡献差。

口径与 §11.8o② 标题那组"精确复算"完全一致：
  Z_zh = 60 + 40*(hi - rank)/(hi - lo)      hi/lo = 该表该指标名次列的 min/max
  contrib_zh = w_zh * Z_zh
  Δcontrib_zh = contrib_zh(【1106】) - contrib_zh(【1105】)
  ΣΔ 必须等于两表官方总分之差（残差 0）

只复用 score_sim.reproduce() 读表与算名次跨度，不引用 facts.json 的任何贡献值 ⇒ 独立。
"""
import os, sys, json
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import score_sim as ss
import report_facts as rf

TABLE_DIR = os.path.join(ROOT, 'docs/每日结算与指标排名')
P1105 = os.path.join(TABLE_DIR, '【1105】每日结算结果与指标（综合排名）.xlsx')
P1106 = os.path.join(TABLE_DIR, '【1106】每日结算结果与指标（综合排名）.xlsx')

def one(path):
    ok, tot, ranks = ss.reproduce(path, quiet=True)
    rows, hdr, days = ss.load(path)
    mine = next(r for r in rows if r.get('A') == ss.TEAM)
    score = float(mine[hdr['总分']])
    rank = float(mine[hdr['综合排名']])
    span = {}
    for zh in rf.SCORE_WEIGHTS:
        col = hdr.get(zh + '_排名')
        vs = [float(r[col]) for r in rows if r.get(col) not in (None, '') and _num(r[col])]
        span[zh] = (min(vs), max(vs))
    return ok, tot, ranks, span, score, rank, hdr, rows, mine

def _num(v):
    try:
        float(v); return True
    except Exception:
        return False

A = one(P1105)
B = one(P1106)
print('【甲】复现状态：【1105】%s /【1106】%s' % (A[0], B[0]))
print('官方总分：【1105】%.10f →【1106】%.10f  ⇒ 差 %+.10f' % (A[4], B[4], B[4] - A[4]))
print('官方名次：【1105】%d →【1106】%d' % (A[5], B[5]))
print('入榜队数：【1105】%d →【1106】%d' % (
    sum(1 for r in A[7] if r.get(A[6]['综合排名']) not in (None, '') and _num(r[A[6]['综合排名']])),
    sum(1 for r in B[7] if r.get(B[6]['综合排名']) not in (None, '') and _num(r[B[6]['综合排名']]))))

print('\n=== 逐格 Z×w 贡献差（【1106】−【1105】）===')
print('%-22s %6s %10s %10s %12s %12s %12s' % ('指标', '权重', '名次05', '名次06', 'Z05', 'Z06', 'Δ分'))
tot_delta = 0.0
detail = []
for zh, w in rf.SCORE_WEIGHTS.items():
    r5 = A[2][zh].get(ss.TEAM); r6 = B[2][zh].get(ss.TEAM)
    lo5, hi5 = A[3][zh]; lo6, hi6 = B[3][zh]
    z5 = 60 + 40 * (hi5 - r5) / (hi5 - lo5)
    z6 = 60 + 40 * (hi6 - r6) / (hi6 - lo6)
    c5, c6 = w * z5, w * z6
    d = c6 - c5
    tot_delta += d
    detail.append((zh, w, r5, r6, z5, z6, c5, c6, d, (lo5, hi5), (lo6, hi6)))
    print('%-22s %6.2f %10.0f %10.0f %12.6f %12.6f %+12.7f' % (zh, w, r5, r6, z5, z6, d))

print('\nΣΔcontrib = %+.10f' % tot_delta)
print('官方总分差 = %+.10f' % (B[4] - A[4]))
print('残差       = %+.3e' % (tot_delta - (B[4] - A[4])))

pos = sum(d for *_, d, _, _ in [(x[0], x[1], x[2], x[3], x[4], x[5], x[6], x[7], x[8], x[9], x[10]) for x in detail] if d > 0)
# 上面生成器写法易错，改用显式
pos = sum(x[8] for x in detail if x[8] > 0)
neg = sum(x[8] for x in detail if x[8] < 0)
print('\n正向合计 %+.7f / 负向合计 %+.7f / 净 %+.7f' % (pos, neg, pos + neg))

# 跨表可比分母：名次跨度变化
print('\n=== 名次跨度变化（解释"分母也在动"）===')
for x in detail:
    if x[9] != x[10]:
        print('  %-22s %s → %s' % (x[0], x[9], x[10]))

# 输出机器可读结果供 §11.8p 撰写时核对
out = {
    'score_1105': A[4], 'score_1106': B[4], 'score_delta': B[4] - A[4],
    'rank_1105': A[5], 'rank_1106': B[5],
    'sum_delta': tot_delta, 'residual': tot_delta - (B[4] - A[4]),
    'pos': pos, 'neg': neg,
    'rows': [{'name': x[0], 'w': x[1], 'rank05': x[2], 'rank06': x[3],
              'z05': x[4], 'z06': x[5], 'c05': x[6], 'c06': x[7], 'delta': x[8],
              'span05': list(x[9]), 'span06': list(x[10])} for x in detail],
}
with open('/tmp/zw1106.json', 'w', encoding='utf-8') as f:
    json.dump(out, f, ensure_ascii=False, indent=1)
print('\n机器可读结果 → /tmp/zw1106.json')
