# -*- coding: utf-8 -*-
"""第一阶段·只读批量统计。绝不修改任何报告源文件。
产出：每节字数/行数/表行/图引用/占位符/代码块/标题清单 + 全图引用映射 + 孤儿图。
落盘 audit_out/slim_audit_stats.json 供审计报告与第四阶段前后对比复用。
"""
import os, re, json, collections
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEC = os.path.join(ROOT, 'docs/报告/sections')
FIG = os.path.join(ROOT, 'docs/报告/figures')

files = sorted(f for f in os.listdir(SEC) if f.endswith('.md'))
stats, headings, figref = [], collections.OrderedDict(), collections.defaultdict(list)
total = dict(chars=0, lines=0, tbl=0, fig=0, ph=0, code=0)
for f in files:
    src = open(os.path.join(SEC, f), encoding='utf-8').read()
    lines = src.split('\n')
    chars = len(src)
    tbl = sum(1 for l in lines if l.lstrip().startswith('|'))
    figs = re.findall(r'!\[[^\]]*\]\(([^)]+)\)', src)
    ph = len(re.findall(r'\{\{[^{}]+\}\}', src))
    code = len(re.findall(r'^```', src, re.M)) // 2
    hs = [l.strip() for l in lines if re.match(r'^#{1,4}\s', l)]
    headings[f] = hs
    for g in figs:
        figref[os.path.basename(g)].append(f)
    stats.append(dict(file=f, chars=chars, lines=len(lines), tbl=tbl,
                      fig=len(figs), ph=ph, code=code, nhead=len(hs)))
    for k, v in [('chars', chars), ('lines', len(lines)), ('tbl', tbl),
                 ('fig', len(figs)), ('ph', ph), ('code', code)]:
        total[k] += v

# 全图清单 + 孤儿（在 figures/ 但无任何节引用）
allpng = sorted(p for p in os.listdir(FIG) if p.lower().endswith(('.png', '.jpg', '.svg')))
orphans = [p for p in allpng if p not in figref]
# 存档图（文件名含"存档"或"合并"）—— 历史轮次冻结图，压缩重点候选
archive_figs = [p for p in allpng if ('存档' in p or '合并' in p)]

out = dict(total=total, per_section=stats, headings=headings,
           figref=dict(figref), all_png=allpng, orphan_png=orphans,
           archive_png=archive_figs)
json.dump(out, open(os.path.join(ROOT, 'audit_out/slim_audit_stats.json'), 'w', encoding='utf-8'),
          ensure_ascii=False, indent=1)

print('=== 每节统计（字数 / 行 / 表行 / 图 / 占位符 / 代码块 / 标题数）===')
for s in stats:
    print('%-34s %7d %5d %4d %3d %4d %3d %4d' %
          (s['file'], s['chars'], s['lines'], s['tbl'], s['fig'], s['ph'], s['code'], s['nhead']))
print('合计', total)
print('\n=== 图引用映射（%d 张被引用）===' % len(figref))
for g, fs in sorted(figref.items()):
    print('  %-44s <- %s' % (g, ', '.join(sorted(set(fs)))))
print('\n=== figures/ 共 %d 张；孤儿（无节引用）%d 张 ===' % (len(allpng), len(orphans)))
for p in orphans:
    print('  ORPHAN', p)
print('\n=== 存档/合并图（历史轮次冻结，压缩候选）%d 张 ===' % len(archive_figs))
for p in archive_figs:
    print('  ', p, '<-', ', '.join(sorted(set(figref.get(p, [])))) or '(未引用)')