# -*- coding: utf-8 -*-
"""【1106】最终重建前的只读验收：渲染全文 → 残留旧值 / 现行值 / 恒等式 / 表格 / 事实源。"""
import os, re, json, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEC = os.path.join(ROOT, 'docs/报告/sections')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_report as br

facts = json.load(open(os.path.join(ROOT, 'docs/报告/facts.json'), encoding='utf-8'))
flat = br.flatten_facts(facts)
files = sorted(f for f in os.listdir(SEC) if f.endswith('.md') and not f.startswith('00-'))
parts, unknown = [], []
for f in files:
    src = open(os.path.join(SEC, f), encoding='utf-8').read()
    out, unk = br.substitute_facts(src, flat, origin=f)
    unknown += unk
    parts.append(out.rstrip() + '\n')
t = '\n'.join(parts)
open('/tmp/render_final.md', 'w', encoding='utf-8').write(t)

ok = True
def check(label, cond, detail=''):
    global ok
    print('  %s %-42s %s' % ('PASS' if cond else 'FAIL', label, detail))
    if not cond: ok = False

print('=== ① 装配 ===')
check('未知事实键 = 0', not unknown, str(unknown[:5]))
left = re.findall(r'\{\{[^{}]+\}\}', t)
literal = re.findall(r'\{\{[^{}]*\}\}', t)
check('未展开活键 = 0', not left, str(left[:5]))
check('字面 {{}} 示例 = 3（A6/A11 说明文字）', len(literal) == 3, str(len(literal)))

print('\n=== ② 过期口径清零（应为 0 或仅历史冻结节） ===')
stale = {
    '18 天口径': 0, '6.46%': 0, '1.9794': 0, '最近一次提交为 11/04': 0,
    '11/07 前每个交易日': 0, '最后一份在 11/07': 0, '守第 7、争上游': 0,
    '41.44': 0, '超出约 **0.40**': 0, '最后一份表【1106】落地后需按新表重填': 0,
    '少 6 队入榜': 0, '余下 18 天里漏 3 天': 0, '14 天线已官方确认达标并锁死': 0,
    '1..396': 2,  # §11.8o②【1105】冻结节举例 + §11.8p② 收官轮跨度对比（1..396→1..401），两处均合法
    '0.00506': 0, '按纪律不进正文': 0, '一路记到 19 天': 0,
    '记到 19 个记分日': 0, '−0.91%': 1,  # A5.2n 已换成 11/06；A3.3p③ 冻结读数仍可留 1
    '需按新表重填': 0, '本轮现算': 0, '落地当天：**初赛分数永久锁定**': 0,
}
for k, want in stale.items():
    got = t.count(k)
    check('%-38s' % k, got <= want, '出现 %d 次（上限 %d）' % (got, want))

print('\n=== ③ 收官现行值到位 ===')
o, s, d = facts['official'], facts['selfscore'], facts['derived']
want = {
    '94.8585': '%s' % round(o['values']['score'], 4),
    '2.3865': '%s' % round(o['values']['mae'], 4),
    '2.3165': '%s' % round(d['base_mae_ident'], 4),
    '-3.02%': '%.2f%%' % (o['values']['mae_improve'] * 100),
    '第 6 / 267': '第 %d / %d' % (o['values']['score_rank'], o['score']['qualified']),
    '20 个记分日': '%d 个记分日' % o['score_days'],
    '100.60': '实交 %.2f' % s['last_day_price'],
    '98.32': '结算 %.2f' % s['last_day_settle'],
    '+40%': '仓位 +40%（台账 sub_pos=0.4）',
    '267 队': '入榜 %d' % o['score']['qualified'],
    '138 队': 'NA %d' % o['score']['qualification']['excluded'],
}
for k, src in want.items():
    check('%-14s 出现' % k, t.count(k) >= 1, '%d 次 | 源：%s' % (t.count(k), src))

print('\n=== ④ 逐日实盘表：20 行 + 两条 Σ 闭合 ===')
sec = t[t.index('### 1.4.1'):t.index('### 1.4.2')]
rows = [l for l in sec.split('\n') if re.match(r'^\| (10|11)/\d\d \|', l)]
ours = [float(re.sub(r'\*', '', l.strip('|').split('|')[5])) for l in rows]
base = [float(re.sub(r'\*', '', l.strip('|').split('|')[6])) for l in rows]
check('逐日行数 = 20', len(rows) == 20, '实际 %d，末行 %s' % (len(rows), rows[-1][:60]))
check('Σ我方误差 = 47.73', abs(sum(ours) - s['sum_err']) < 0.02, '算得 %.2f / facts %.2f' % (sum(ours), s['sum_err']))
check('Σ照抄误差 = 46.33', abs(sum(base) - s['sum_anchor_err']) < 0.02, '算得 %.2f / facts %.2f' % (sum(base), s['sum_anchor_err']))
check('MAE 恒等式', abs(s['sum_err'] / 20 - o['values']['mae']) < 0.0001, '47.73/20=%.4f' % (s['sum_err'] / 20))
check('11/06 行 = 100.60/涨/+40%/98.32/2.28/0.03', all(x in rows[-1] for x in ['100.60', '涨', '+40%', '98.32', '2.28', '0.03']), rows[-1][:90])

print('\n=== ⑤ D 项兑换率表与 facts 逐位一致 ===')
seg = t[t.index('**① 【甲·可信】'):t.index('⇒ 用法：')]
m = o['score']['our']['metrics']
check('Accuracy 0.00500 = facts', '0.00500' in seg and abs(m['accuracy']['marginal_per_rank'] - 0.005) < 1e-6, 'facts %.6f' % m['accuracy']['marginal_per_rank'])
check('Macro/WF1/MCC 三行 0.00495', seg.count('0.00495') == 3, '出现 %d 次' % seg.count('0.00495'))
check('三者 facts 均为 0.0049505', all(abs(m[k]['marginal_per_rank'] - 0.0049505) < 1e-6 for k in ['macro_f1', 'weighted_f1', 'mcc']),
      ' / '.join('%.7f' % m[k]['marginal_per_rank'] for k in ['macro_f1', 'weighted_f1', 'mcc']))

print('\n=== ⑥ 事实源 ===')
check('facts_drift 为空', not br.facts_drift(), str(br.facts_drift())[:120])
check('endgame.left = 0', d['endgame']['left'] == 0, str(d['endgame']['left']))
check('official.table = 【1106】', '【1106】' in o['table'], o['table'])
check('score_days = 20', o['score_days'] == 20, str(o['score_days']))

print('\n=== ⑦ 结构 ===')
check('H1 章节 = 19', len(re.findall(r'^# ', t, re.M)) == 19, str(len(re.findall(r'^# ', t, re.M))))
check('11.8 分节 = 16（含 11.8 本体与 b–p；i–o 历史留档、p 收官现行）', len(re.findall(r'^## 11\.8', t, re.M)) == 16, str(len(re.findall(r'^## 11\.8', t, re.M))))
check('图引用 ≥ 30', len(re.findall(r'!\[', t)) >= 30, str(len(re.findall(r'!\[', t))))

print('\n=== 结论 ===')
print('全部通过' if ok else '★ 有 FAIL，需修复后再重建')
sys.exit(0 if ok else 1)
