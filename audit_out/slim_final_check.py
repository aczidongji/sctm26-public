# -*- coding: utf-8 -*-
"""第三阶段·独立最终校验（只读）。直接读磁盘上最终落盘的精简版 sections，
不依赖 slim_execute.py 的任何中间状态。逐项给出 PASS/FAIL 与证据数字。
"""
import os, re, json, sys, glob

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
O = os.path.join(ROOT, 'docs', '报告', 'sections')
S = os.path.join(ROOT, 'docs', '报告', '精简版', 'sections')
PH = re.compile(r'\{\{([^{}]+)\}\}')
IMG = re.compile(r'!\[[^\]]*\]\(([^)]+\.png)\)')
TITLE = re.compile(r'^#{1,6} ')
fails = []


def keys(t):
    return set(m.partition('|')[0].strip() for m in PH.findall(t))


def titles(t):
    return set(l for l in t.split('\n') if TITLE.match(l))


def tables(t):
    return [l for l in t.split('\n') if l.lstrip().startswith('|')]


files = sorted(f for f in os.listdir(O) if f.endswith('.md'))
orig_corpus = slim_corpus = ''
tot_o = tot_s = 0
inv_total = ph_lost = img_lost = title_lost = tbl_lost = 0

for f in files:
    ot = open(os.path.join(O, f), encoding='utf-8').read()
    st = open(os.path.join(S, f), encoding='utf-8').read()
    orig_corpus += ot + '\n'; slim_corpus += st + '\n'
    tot_o += len(ot); tot_s += len(st)
    ol = set(ot.split('\n'))

    inv = [x for x in st.split('\n') if x.strip() and x not in ol]
    inv_total += len(inv)
    if inv:
        fails.append('%s 有 %d 行非原件原文（幻觉）: %s' % (f, len(inv), inv[:2]))

    lost = keys(ot) - keys(st)
    added = keys(st) - keys(ot)
    ph_lost += len(lost)
    if lost:
        fails.append('%s 丢了占位符键 %s' % (f, sorted(lost)))
    if added:
        fails.append('%s invent 了占位符键 %s' % (f, sorted(added)))

    li = set(IMG.findall(ot)) - set(IMG.findall(st))
    img_lost += len(li)
    if li:
        fails.append('%s 丢了图 %s' % (f, sorted(li)))

    lt = titles(ot) - titles(st)
    # 允许方案点名整块删除的 12.4
    lt = {x for x in lt if '12.4 小结' not in x}
    title_lost += len(lt)
    if lt:
        fails.append('%s 丢了标题 %s' % (f, sorted(lt)[:3]))

    # 表格行：精简版必须是原件的子集（只删不改）
    oset = set(tables(ot))
    sbad = [x for x in tables(st) if x not in oset]
    tbl_lost += len(sbad)
    if sbad:
        fails.append('%s 出现非原件表格行 %s' % (f, sbad[:2]))

print('=== ① 体量 ===')
print('  20 节：%d → %d 字符（−%.2f%% / −%d）' % (tot_o, tot_s, 100 * (1 - tot_s / tot_o), tot_o - tot_s))
print('=== ② 零幻觉（逐行溯源）===')
print('  精简版非原件行：%d' % inv_total)
print('=== ③ 占位符 / 图 / 标题 / 表格 ===')
print('  丢失占位符键 %d / 丢失图 %d / 丢失标题 %d（12.4 为方案点名删除）/ 非原件表格行 %d'
      % (ph_lost, img_lost, title_lost, tbl_lost))

# facts 语义同源
def flat(o, p=''):
    d = {}
    if isinstance(o, dict):
        for k, v in o.items(): d.update(flat(v, p + '/' + k))
    elif isinstance(o, list): d[p] = json.dumps(o, ensure_ascii=False, sort_keys=True)
    else: d[p] = o
    return d

a = flat(json.load(open(os.path.join(ROOT, 'docs', '报告', 'facts.json'), encoding='utf-8')))
b = flat(json.load(open(os.path.join(ROOT, 'docs', '报告', '精简版', 'facts.json'), encoding='utf-8')))
diff = [k for k in set(a) & set(b) if a[k] != b[k]]
print('=== ④ facts.json 数字同源 ===')
print('  叶子键 原件 %d / 精简 %d；仅原件 %s / 仅精简 %s；同键不同值 %s'
      % (len(a), len(b), sorted(set(a) - set(b)), sorted(set(b) - set(a)), diff))
if set(a) != set(b) or any(k != '/generated_at' for k in diff):
    fails.append('facts.json 不止 generated_at 不同')

# 关键内容存活
crit = ['94.8585', '2.3865', '2.3165', '20 个记分日', '3.02%', '0.32', '漏交',
        '2.0838', 'McNemar', '0.0178', '0.00031', '0.290', '5/7', '资格线',
        '吸收态', 'k=0', '杠杆', '反证', '不声称', '自我推翻', '检验器', '反解',
        '定仓', '465', 'PIT', '泄漏', '−22.4%', '15.6pp']
miss = [c for c in crit if c not in slim_corpus]
print('=== ⑤ 关键内容存活 ===')
print('  %d 项检查，缺失 %s' % (len(crit), miss))
if miss:
    fails.append('关键内容缺失 %s' % miss)

# 悬空引用：
# 报告里 `§x.y` 有两类目标——本报告章节（有 ## 标题）与 docs/02、docs/03 内部日志编号
# （01-摘要「引用约定」明确写：§14.1/§15.5/§44② 指 docs/03）。后者没有本报告标题，
# 不能判为悬空。判据 = 精简版**新引入**的引用，且在本报告里找不到对应标题。
def refs_of(corpus):
    return set(re.findall(r'§(\d+\.\d+[a-p]?)', corpus))


def heads_of(corpus):
    return set(m.group(1) for l in corpus.split('\n')
               if (m := re.match(r'^#{1,6}\s+(\d+\.\d+[a-p]?)[\s　]', l)))

orefs, srefs = refs_of(orig_corpus), refs_of(slim_corpus)
heads = heads_of(slim_corpus)
new_refs = srefs - orefs                       # 精简版新引入的引用
dangling = sorted(r for r in new_refs if r not in heads)
print('=== ⑥ 章节交叉引用 ===')
print('  原件引用编号 %d / 精简版 %d；精简版新增 %s；消失 %s'
      % (len(orefs), len(srefs), sorted(new_refs), sorted(orefs - srefs)))
print('  真悬空（新增且无对应标题）: %s' % dangling)
if dangling:
    fails.append('悬空章引用 %s' % dangling)

print('\n=== 结论 ===')
if fails:
    print('FAIL %d：' % len(fails))
    for x in fails: print('  ✗', x)
    sys.exit(1)
print('PASS：零幻觉、占位符/图/标题/表格完整、facts 同源、关键内容存活、无悬空章引用。')
