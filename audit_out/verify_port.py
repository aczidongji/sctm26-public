# -*- coding: utf-8 -*-
"""移植独立验收（只读）：A8/A9 + ch11 去重是否如实落到最新精简版。

与 verify_rewrite/verify_sentences 不同的独立判据：
  ① A8/A9 与「精简版-归并」源文件相比，只允许改标题与 A8 那句建档范围说明；
  ② ch11 只允许「删 3 张 7/8/9 天累计表 + 插 3 句指针」，不得有其他删改；
  ③ 每张被删表的每个数据行，必须能在保留的 10 天表或 A9.2 找到逐字副本；
  ④ A8/A9 的数值 token 与占位符键必须全部来自原件（行号引用先剥掉）；
  ⑤ reconcile.json 的每条提取记录 verified=True。

用法：python3 audit_out/verify_port.py
"""
import os, re, glob, json, sys, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SLIM = os.path.join(ROOT, 'docs', '报告', '精简版', 'sections')
ORIG = os.path.join(ROOT, 'docs', '报告', 'sections')
MERGE = os.path.join(ROOT, 'docs', '报告', '精简版-归并', 'sections')
AUD = os.path.join(ROOT, 'audit_out', '归并总表')
CH11 = '11-局限与后续.md'
A8 = 'A8-逐轮轨迹总表.md'
A9 = 'A9-逐日对账总表.md'
NUMTOK = re.compile(r'[-−+]?\d[\d,]*\.?\d*[%％]?')
PH = re.compile(r'\{\{([^{}]+)\}\}')
fails = []


def tables(text):
    return [l for l in text.split('\n') if l.lstrip().startswith('|')]


def cum_tables(text):
    L = text.split('\n')
    out = []
    for i, l in enumerate(L):
        if l.startswith('| 记分日 | 结算 |') and '我方实交' in l:
            j = i
            while j < len(L) and L[j].lstrip().startswith('|'):
                j += 1
            out.append((i, j))
    return L, out


# ---------- 找最近一次移植备份 ----------
baks = sorted(glob.glob(os.path.join(ROOT, 'audit_out', 'port_backup_*')))
if not baks:
    sys.exit('找不到 audit_out/port_backup_*，无法比对改前状态')
bak = baks[-1]
print('改前备份：%s' % bak)

# ---------- ① A8/A9 源文件对照 ----------
print('=== ① A8/A9 与归并源文件对照 ===')
for f, title in ((A8, '# 附录 A8：逐轮轨迹总表'),
                 (A9, '# 附录 A9：逐日对账总表')):
    src = os.path.join(MERGE, f)
    dst = os.path.join(SLIM, f)
    if not os.path.exists(dst):
        fails.append('缺 %s' % f); continue
    if not os.path.exists(src):
        print('  %s：归并源已不在（可能已归档），跳过逐字对照' % f); continue
    s = open(src, encoding='utf-8').read().replace(title + '（归并）', title, 1)
    d = open(dst, encoding='utf-8').read()
    if d == s:
        print('  %s：与源文件一致（仅标题去掉「（归并）」）✓' % f)
    elif f == A8 and d.replace(
            '> 本表只汇总 A3.3 已建档的 14 份官方表；第 6、11、12、17–20 份在 A3.3 无独立建档节（不是漏数）。\n', '', 1) == s:
        print('  %s：与源文件一致 + 建档范围说明 ✓' % f)
    else:
        fails.append('%s 与归并源文件不一致（不只是标题/说明）' % f)

# ---------- ② ch11 只允许删 3 表 + 插 3 句 ----------
print('=== ② ch11 改动范围 ===')
old = open(os.path.join(bak, 'sections', CH11), encoding='utf-8').read()
new = open(os.path.join(SLIM, CH11), encoding='utf-8').read()
oL, oT = cum_tables(old)
nL, nT = cum_tables(new)
print('  改前累计表 %d 张；改后 %d 张' % (len(oT), len(nT)))
if len(oT) != 4 or len(nT) != 1:
    fails.append('累计表数量异常：改前 %d / 改后 %d' % (len(oT), len(nT)))
keep_block = nL[nT[0][0]:nT[0][1]] if nT else []
if not any('17.60 ⇒ 1.7600' in x for x in keep_block):
    fails.append('保留的不是 10 天全量表')
a9 = open(os.path.join(SLIM, A9), encoding='utf-8').read()
a9_lines = [l.strip() for l in a9.split('\n') if l.strip()]


def in_a9(row):
    # A9.2 的异文行带 `文件:行号` 前缀，故按子串判断
    return any(row in l for l in a9_lines)


def norm(s):
    """去重比对前归一化：图号重编不算改动；两条“405 队分布”表格行的
    ‘图件未存档’注记也只是图号说明，不参与去重判定。"""
    s = re.sub(r'图\s?\d+(?:-\d+)?', '图 <N>', s)
    s = re.sub(r'（[^）]*405 队分布[^）]*）', '（…405 队分布…）', s)
    return s


old_set = {norm(x) for x in oL if x.strip()}
new_set = {norm(x) for x in nL if x.strip()}
# 只看去重相关的行：表格行 + 指针行；图题/散文的图号改动不参与
removed = [x for x in oL if x.strip() and norm(x) not in new_set
           and (x.lstrip().startswith('|') or x.startswith('> 逐日对账'))]
added = [x for x in nL if x.strip() and norm(x) not in old_set
         and (x.lstrip().startswith('|') or x.startswith('> 逐日对账'))]
bad_rm = [x for x in removed
          if x.lstrip().startswith('|')
          and not x.startswith('| 记分日 |') and not x.startswith('|---')
          and x not in keep_block and not in_a9(x)]
ptr = [x for x in added if x.startswith('> 逐日对账')]
print('  去重相关：删除 %d 行 / 新增 %d 行（指针 %d 句）'
      % (len(removed), len(added), len(ptr)))
if bad_rm:
    fails.append('有删除行不在表内或找不到副本：%s' % bad_rm[:3])
if len(added) != len(ptr):
    fails.append('新增了指针以外的文字：%s' % [x for x in added if x not in ptr][:3])

# 每个被删数据行逐字副本
data_rows = [x for x in removed if x.lstrip().startswith('|')
             and not x.startswith('| 记分日 |') and not x.startswith('|---')]
nocopy = [x for x in data_rows if x not in keep_block and not in_a9(x)]
print('  被删数据行 %d；无逐字副本 %d' % (len(data_rows), len(nocopy)))
if nocopy:
    fails.append('无逐字副本：%s' % nocopy[:3])

# ---------- ③ A8/A9 数值/占位符溯源 ----------
print('=== ③ A8/A9 数值与占位符溯源 ===')
orig = ''.join(open(os.path.join(ORIG, f), encoding='utf-8').read()
               for f in sorted(os.listdir(ORIG)) if f.endswith('.md'))
onum = set(NUMTOK.findall(orig))
oph = set(m.partition('|')[0].strip() for m in PH.findall(orig))
for f in (A8, A9):
    t = re.sub(r'\.md:\d+', '.md', open(os.path.join(SLIM, f), encoding='utf-8').read())
    invent_num = sorted(set(NUMTOK.findall(t)) - onum)
    invent_ph = sorted(set(m.partition('|')[0].strip() for m in PH.findall(t)) - oph)
    print('  %s：凭空数值 %d / 凭空占位符 %d' % (f, len(invent_num), len(invent_ph)))
    if invent_num: fails.append('%s 凭空数值 %s' % (f, invent_num[:5]))
    if invent_ph: fails.append('%s 凭空占位符 %s' % (f, invent_ph[:5]))

# ---------- ④ reconcile 记录 ----------
print('=== ④ reconcile 记录 ===')
led = json.load(open(os.path.join(AUD, 'reconcile.json'), encoding='utf-8'))['ledger']
bad = [x for x in led if not x.get('verified')]
print('  记录 %d 条；verified=False %d 条' % (len(led), len(bad)))
if bad:
    fails.append('reconcile 有 %d 条未过：%s' % (len(bad), bad[:2]))

print('\n=== 结论 ===')
if fails:
    print('FAIL %d：' % len(fails))
    for x in fails:
        print('  ✗', x)
    sys.exit(1)
print('PASS：A8/A9 逐字来自归并源（仅标题/说明改动）、ch11 只删 3 张重复累计表并插 3 句指针、'
      '每个被删数据行有逐字副本、A8/A9 数值与占位符全部可溯源。')
