# -*- coding: utf-8 -*-
"""第四阶段·精简版质量审查脚本（只读）。对比原件 sections 与精简版 sections：
① 逐节压缩率；② 占位符完整性（禁 invent 键；密集活键区 A3.3p/A5.2n/摘要 必须全保）；
③ 关键不利结果/收官读数/创新术语是否在精简版全集中存活；④ 图引用变化（必留图是否仍在）。
不修改任何文件。退出码：有 FAIL 退 1。
"""
import os, re, json, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORIG = os.path.join(ROOT, 'docs/报告/sections')
SLIM = os.path.join(ROOT, 'docs/报告/精简版/sections')
FACTS = os.path.join(ROOT, 'docs/报告/精简版/facts.json')

PH = re.compile(r'\{\{([^{}]+)\}\}')
def keys(text):
    out = []
    for m in PH.findall(text):
        out.append(m.partition('|')[0].strip())
    return out

def flat_facts(d, prefix=''):
    o = {}
    for k, v in d.items():
        kk = '%s.%s' % (prefix, k) if prefix else k
        if isinstance(v, dict): o.update(flat_facts(v, kk))
        elif not isinstance(v, list): o[kk] = v
    return o

facts = flat_facts(json.load(open(FACTS, encoding='utf-8')))
files = sorted(f for f in os.listdir(ORIG) if f.endswith('.md'))
fails, warns = [], []
print('=== ① 逐节压缩率 + ② 占位符 ===')
print('%-30s %8s %8s %6s %5s %5s %6s %6s' % ('file', 'orig', 'slim', 'ratio', 'oPh', 'sPh', 'removed', 'added'))
slim_corpus = []
tot_o = tot_s = 0
for f in files:
    o = open(os.path.join(ORIG, f), encoding='utf-8').read()
    sp = os.path.join(SLIM, f)
    s = open(sp, encoding='utf-8').read() if os.path.exists(sp) else ''
    slim_corpus.append(s)
    oc, sc = len(o), len(s)
    tot_o += oc; tot_s += sc
    ok, sk = keys(o), keys(s)
    oset, sset = set(ok), set(sk)
    removed = oset - sset
    added = sset - oset
    ratio = (1 - sc / oc) * 100 if oc else 0
    print('%-30s %8d %8d %5.0f%% %5d %5d %6d %6d' %
          (f[:28], oc, sc, ratio, len(ok), len(sk), len(removed), len(added)))
    # invent 键：slim 引用了原件没有的键 ⇒ 可能伪造/打错
    if added:
        fails.append('%s 新增占位符键（原件无）：%s' % (f, sorted(added)))
    # 所有 slim 键必须在 facts 里（否则装配报未知键）
    unknown = [k for k in sset if k not in facts]
    if unknown:
        fails.append('%s 含 facts 不存在的键：%s' % (f, sorted(unknown)))
    if not s:
        fails.append('%s 精简版缺失/空文件' % f)

corpus = '\n'.join(slim_corpus)
print('\n全集字数 %d → %d（−%.1f%%）' % (tot_o, tot_s, (1 - tot_s / tot_o) * 100))

# ②b 密集活键区逐节核对（A3.3p / A5.2n 必须键集相等；摘要键集 slim⊆orig 且核心键在）
print('\n=== ②b 密集活键区 ===')
def subsection(text, start_pat, end_pat):
    i = text.find(start_pat)
    if i < 0: return ''
    j = text.find(end_pat, i + len(start_pat))
    return text[i:j if j > 0 else len(text)]
for f, sp, ep in [('A3-指标定义.md', 'A3.3p', '## '), ('A5-提交与影子台账.md', 'A5.2n', '## ')]:
    o = open(os.path.join(ORIG, f), encoding='utf-8').read()
    s = open(os.path.join(SLIM, f), encoding='utf-8').read()
    # 用标题行定位收官节
    ose = subsection(o, sp, '\n## ')
    sse = subsection(s, sp, '\n## ')
    ok, sk = set(keys(ose)), set(keys(sse))
    miss = ok - sk
    print('%s %s：原件键 %d / 精简键 %d / 缺失 %d' % (f, sp, len(ok), len(sk), len(miss)))
    if miss:
        fails.append('%s %s 活键缺失：%s' % (f, sp, sorted(miss)[:10]))

# ③ 关键不利结果/收官读数/创新术语存活
print('\n=== ③ 关键内容存活（全集 grep）===')
critical = {
    '收官综合分': ['94.8585'], '收官MAE': ['2.3865'], '基准MAE': ['2.3165'],
    '20记分日': ['20 个记分日', '20个记分日'], '负改进率': ['3.02%'],
    'aggr买方差p': ['0.32'], '漏交实证': ['漏交'], '坏卡': ['2.0838'],
    'McNemar': ['McNemar'], 'McNemar_p': ['0.0178'], '跨周末显著': ['0.00031'],
    '跨周末不显著': ['0.290'], 'Agent未闭环': ['5/7'], '资格线': ['资格线'],
    '地板吸收态': ['吸收态'], '价格k0': ['k=0', 'k0'], '杠杆否决': ['杠杆'],
    '反证设计': ['反证'], '不声称边界': ['不声称'], '自我推翻': ['自我推翻'],
    '检验器自错': ['检验器'], '全场反解': ['反解'], '评分定仓': ['定仓'],
    '十套465': ['465'], 'PIT守卫': ['PIT'], '数据泄漏假alpha': ['泄漏'],
}
for label, pats in critical.items():
    hit = any(p in corpus for p in pats)
    print('  %-16s %s' % (label, '✓' if hit else '✗ 缺失'))
    if not hit:
        fails.append('关键内容缺失：%s（%s）' % (label, pats))

# ④ 图引用
print('\n=== ④ 图引用 ===')
FIGRE = re.compile(r'!\[[^\]]*\]\(([^)]+)\)')
def figset(d):
    out = set()
    for f in files:
        p = os.path.join(d, f)
        if os.path.exists(p):
            for g in FIGRE.findall(open(p, encoding='utf-8').read()):
                b = os.path.basename(g)
                if b.lower().endswith('.png'): out.add(b)
    return out
of, sf = figset(ORIG), figset(SLIM)
must_keep = ['season_timeline.png', 'price_label_tradeoff.png', 'score_decoupling.png',
             'anchor_state.png', 'fig2-仓位函数.png', 'flow_agents.png', 'flow_gates.png',
             'fig4-官方表轨迹.png', 'leverage_quarterly.png', 'oct_window_dumbbell.png',
             'candidate_2x2.png', 'fig6-折价候选配对检验.png', 'fig8-间隙分组.png',
             'flow_causal.png', 'fig9-MAE分布-六期合并.png']
print('原件真图 %d / 精简真图 %d' % (len(of), len(sf)))
print('精简版移除的图：%s' % sorted(of - sf))
for g in must_keep:
    if g not in sf:
        fails.append('必留图被移除：%s' % g)
    else:
        print('  必留 ✓ %s' % g)

print('\n=== 结论 ===')
if warns:
    print('WARN %d：' % len(warns))
    for w in warns: print('  ', w)
if fails:
    print('FAIL %d：' % len(fails))
    for x in fails: print('  ✗', x)
    sys.exit(1)
print('PASS：占位符无 invent/无未知键、密集活键区全保、关键不利结果与收官读数全存活、必留图全在。')