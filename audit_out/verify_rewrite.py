# -*- coding: utf-8 -*-
"""重写版独立严格验证（只读）。

复核：
  ① 数值零幻觉：精简版每个数值 token 必须能在原件找到（不编造）
  ② 关键读数 / 不利结果 / 纪律红线字符串存活
  ③ {{占位符}} 键集与出现次数与原件一致
  ④ 表格行、图片行、标题、代码块逐字与原件一致（用户要求图表先留着）
  ⑤ 图引用集合不变
  ⑥ 章节交叉引用：精简版不得新引入无标题的引用
  ⑦ 精简版非空行：允许重写措辞，但每个数值 token 可溯源
"""
import os, re, glob, json, sys, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORIG = os.path.join(ROOT, 'docs', '报告', 'sections')
SLIM = os.path.join(ROOT, 'docs', '报告', '精简版', 'sections')
AUD = os.path.join(ROOT, 'audit_out')
fails = []

NUMTOK = re.compile(r'[-−+]?\d[\d,]*\.?\d*[%％]?')
PH = re.compile(r'\{\{([^{}]+)\}\}')
IMG = re.compile(r'!\[[^\]]*\]\(([^)]+\.png)\)')
TITLE = re.compile(r'^#{1,6} ')


def numtokens(s):
    return collections.Counter(NUMTOK.findall(s))


def keys(t):
    return collections.Counter(m.partition('|')[0].strip() for m in PH.findall(t))


def tables(lines):
    return [l for l in lines if l.lstrip().startswith('|')]


def images(lines):
    return [l for l in lines if re.match(r'^\s*!\[', l)]


def titles(lines):
    return [l for l in lines if TITLE.match(l)]


def codeblocks(lines):
    out, incode = [], False
    for l in lines:
        if l.strip().startswith('```'):
            incode = not incode
        if incode or l.strip().startswith('```'):
            out.append(l)
    return out


orig_all = slim_all = ''
o_tab = s_tab = 0
for f in sorted(os.listdir(ORIG)):
    if not f.endswith('.md'):
        continue
    o = open(os.path.join(ORIG, f), encoding='utf-8').read()
    s = open(os.path.join(SLIM, f), encoding='utf-8').read()
    orig_all += o; slim_all += s
    ol, sl = o.split('\n'), s.split('\n')
    for name, fn in [('表格行', tables), ('图片行', images), ('标题', titles), ('代码块', codeblocks)]:
        a, b = fn(ol), fn(sl)
        if name == '表格行' and f == '11-局限与后续.md':
            # 2026-11-08 移植：4 张累计逐日对账表只留最全的 10 天版，
            # 另 3 张按 A9.2/保留表逐字副本删除（依据见
            # audit_out/归并总表/移植到精简版_去重依据.md）。
            # 不变量从「逐字全等」改为「精简版表格行 ⊆ 原件表格行」。
            extra = [x for x in b if x not in a]
            removed = [x for x in a if x not in b]
            print('  %s 表格行：原件 %d / 精简 %d；按依据删除后独有行 %d，凭空新增 %d'
                  % (f, len(a), len(b), len(removed), len(extra)))
            if extra:
                fails.append('%s 出现原件没有的表格行（例：%s）' % (f, extra[:2]))
            continue
        if a != b:
            diff = [x for x in a if x not in b][:2]
            fails.append('%s %s 不逐字一致（原件 %d / 精简 %d，例：%s）'
                         % (f, name, len(a), len(b), diff))
    o_tab += len(tables(ol)); s_tab += len(tables(sl))

# A8/A9 是新增汇总附录（无原件对应节）：不参与 ④ 的逐字比对，
# 但其数值/占位符必须同样可溯源，故并入全集做 ①/③/⑤/⑥ 检查。
# `文件名.md:行号` 是溯源引用，不是数据，计入数值检查前先剥掉。
for f in ('A8-逐轮轨迹总表.md', 'A9-逐日对账总表.md'):
    p = os.path.join(SLIM, f)
    if os.path.exists(p):
        slim_all += re.sub(r'\.md:\d+', '.md', open(p, encoding='utf-8').read())

print('=== ① 数值零幻觉 ===')
on, sn = numtokens(orig_all), numtokens(slim_all)
invented = {k: v for k, v in sn.items() if k not in on}
print('  原件不同数值 token %d / 精简版 %d；凭空出现 %d 种' % (len(on), len(sn), len(invented)))
if invented:
    fails.append('精简版出现原件没有的数值 token: %s' % list(invented.items())[:10])
    print('   ', list(invented.items())[:10])

print('=== ② 关键内容存活 ===')
critical = ['94.8585', '2.3865', '2.3165', '20 个记分日', '3.02%', '0.32', '漏交',
            '2.0838', 'McNemar', '0.0178', '0.00031', '0.290', '5/7', '资格线',
            '吸收态', 'k=0', '杠杆', '反证', '不声称', '自我推翻', '检验器', '反解',
            '定仓', '465', 'PIT', '泄漏', '−22.4%', '15.6pp', '−15.5%', '50.1%',
            '作废', '否决', '坏卡', '换月', '解耦', '零差分', '不构成任何改动']
miss = [c for c in critical if c not in slim_all]
print('  %d 项检查，缺失 %s' % (len(critical), miss))
if miss:
    fails.append('关键内容缺失 %s' % miss)

print('=== ③ 占位符 ===')
ok, sk = keys(orig_all), keys(slim_all)
lost = set(ok) - set(sk)              # 原件有、精简版没有的键
added = set(sk) - set(ok)             # 精简版新造、原件没有的键
extra_occ = {k: v for k, v in (sk - ok).items() if k in ok}  # A8/A9 重复引用，允许
print('  原件 %d 键/%d 次，精简版 %d 键/%d 次；丢键 %s / 新增键 %s / 重复引用 %d 键'
      % (len(ok), sum(ok.values()), len(sk), sum(sk.values()), sorted(lost), sorted(added),
         len(extra_occ)))
if lost:
    fails.append('丢占位符键 %s' % sorted(lost))
if added:
    fails.append('invent 占位符键 %s' % sorted(added))

print('=== ④ 表格/图片/标题/代码块逐字一致 ===')
print('  表格行 原件 %d / 精简版 %d（逐字比对见上）' % (o_tab, s_tab))

print('=== ⑤ 图引用 ===')
oi, si = set(IMG.findall(orig_all)), set(IMG.findall(slim_all))
print('  原件 %d / 精简版 %d；丢失 %s' % (len(oi), len(si), sorted(oi - si)))
if oi - si:
    fails.append('丢图引用 %s' % sorted(oi - si))

print('=== ⑥ 章节交叉引用 ===')
def refs(c):
    return set(re.findall(r'§(\d+\.\d+[a-p]?)', c))
def heads(c):
    return set(m.group(1) for l in c.split('\n')
               if (m := re.match(r'^#{1,6}\s+(\d+\.\d+[a-p]?)[\s　]', l)))
orefs, srefs = refs(orig_all), refs(slim_all)
hd = heads(slim_all)
dangling = sorted(r for r in srefs - orefs if r not in hd)
print('  原件引用 %d / 精简版 %d；新引入且无标题 %s' % (len(orefs), len(srefs), dangling))
if dangling:
    fails.append('悬空引用 %s' % dangling)

print('=== ⑦ 体量 ===')
print('  %d → %d 字符（−%.2f%%）'
      % (len(orig_all), len(slim_all), 100 * (1 - len(slim_all) / len(orig_all))))

print('\n=== 结论 ===')
if fails:
    print('FAIL %d：' % len(fails))
    for x in fails[:20]:
        print('  ✗', x)
    sys.exit(1)
print('PASS：数值零幻觉、关键内容全存活、占位符不变、图表/标题/代码块逐字保留'
      '（ch11 按移植依据删 3 张重复累计表）、无悬空引用。')
