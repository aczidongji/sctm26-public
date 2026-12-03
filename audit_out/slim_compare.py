# -*- coding: utf-8 -*-
"""第四阶段·交付物生成（只读原件，写 audit_out/ 与精简版差异记录）。
① 精简前后逐章对比表（字数/行/表/图/占位符 + 压缩率）⇒ audit_out/精简前后对比.md
② 每节 unified diff（原件→精简版）⇒ audit_out/slim_diffs/<file>.diff（可追溯可恢复）
不修改任何报告源文件。
"""
import os, re, json, difflib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORIG = os.path.join(ROOT, 'docs/报告/sections')
SLIM = os.path.join(ROOT, 'docs/报告/精简版/sections')
DIFFDIR = os.path.join(ROOT, 'audit_out/slim_diffs')
os.makedirs(DIFFDIR, exist_ok=True)

sep = re.compile(r'^\s*\|[\s:\-|]+\|\s*$')
figre = re.compile(r'!\[[^\]]*\]\(([^)]+)\)')
phre = re.compile(r'\{\{[^{}]+\}\}')

def stats(text):
    lines = text.split('\n')
    tbl = sum(1 for l in lines if sep.match(l) and '-' in l)
    figs = [os.path.basename(g) for g in figre.findall(text) if g.lower().endswith('.png')]
    return dict(chars=len(text), lines=len(lines), tbl=tbl, fig=len(figs), ph=len(phre.findall(text)))

files = sorted(f for f in os.listdir(ORIG) if f.endswith('.md'))
rows, tot_o, tot_s = [], {}, {}
for f in files:
    o = open(os.path.join(ORIG, f), encoding='utf-8').read()
    sp = os.path.join(SLIM, f)
    s = open(sp, encoding='utf-8').read() if os.path.exists(sp) else ''
    so, ss = stats(o), stats(s)
    for k in so: tot_o[k] = tot_o.get(k, 0) + so[k]
    for k in ss: tot_s[k] = tot_s.get(k, 0) + ss[k]
    ratio = (1 - ss['chars'] / so['chars']) * 100 if so['chars'] else 0
    rows.append((f, so, ss, ratio))
    # diff 留痕
    diff = difflib.unified_diff(o.split('\n'), s.split('\n'),
                                fromfile='原件/' + f, tofile='精简版/' + f, lineterm='')
    with open(os.path.join(DIFFDIR, f + '.diff'), 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(diff))

# 页码（来自审计反解的原件页码；精简版页数需构建后反解，此处先列原件页与字数压缩率）
pages = {'01-摘要.md': 'p7–15', '02-赛题理解与提交口径.md': 'p16–22', '03-得分函数逆向工程.md': 'p23–34',
         '04-数据方案与合规.md': 'p35–39', '05-特征工程.md': 'p40–42', '06-模型.md': 'p43–48',
         '07-仓位与风控.md': 'p49–61', '08-多智能体架构与提示词.md': 'p62–68', '09-运维纪律与质量保证.md': 'p69–79',
         '10-实验与结果.md': 'p80–102', '11-局限与后续.md': 'p103–170', '12-结论.md': 'p171–173',
         'A1-数据源台账.md': 'p174–187', 'A2-提示词与上下文.md': 'p188–192', 'A3-指标定义.md': 'p193–222',
         'A4-参数表.md': 'p223–229', 'A5-提交与影子台账.md': 'p230–253', 'A6-代码清单与复现.md': 'p254–272',
         'A7-术语与符号.md': 'p273–279', '00-封面.md': '前置'}

out = ['# 精简前后逐章对比表', '',
       '> 原件页码来自 DOCX 目录反解（≈279 页）；精简版页数为构建后反解（见质量审查报告）。字数压缩率为源文件实测。',
       '> 每节完整 diff 见 `audit_out/slim_diffs/<file>.diff`（原件→精简版，可追溯可恢复）。', '',
       '| 章/附录 | 原件页码 | 原字数 | 精简字数 | 压缩率 | 原行 | 精简行 | 原表 | 精简表 | 原图 | 精简图 | 原ph | 精简ph |',
       '|---|---|---|---|---|---|---|---|---|---|---|---|---|']
for f, so, ss, ratio in rows:
    out.append('| %s | %s | %d | %d | %.0f%% | %d | %d | %d | %d | %d | %d | %d | %d |' %
               (f[:-3], pages.get(f, '—'), so['chars'], ss['chars'], ratio,
                so['lines'], ss['lines'], so['tbl'], ss['tbl'], so['fig'], ss['fig'], so['ph'], ss['ph']))
out.append('| **合计** | ≈279页 | **%d** | **%d** | **%.1f%%** | %d | %d | %d | %d | %d | %d | %d | %d |' %
           (tot_o['chars'], tot_s['chars'], (1 - tot_s['chars'] / tot_o['chars']) * 100,
            tot_o['lines'], tot_s['lines'], tot_o['tbl'], tot_s['tbl'], tot_o['fig'], tot_s['fig'],
            tot_o['ph'], tot_s['ph']))
out += ['', '注：ph=事实占位符；图仅计真实 .png 引用（A6 的 x.png/路径 示意文字不计）。',
        'diff 留痕目录：`audit_out/slim_diffs/`（%d 支）。' % len(files)]
with open(os.path.join(ROOT, 'audit_out/精简前后对比.md'), 'w', encoding='utf-8') as fh:
    fh.write('\n'.join(out))
print('\n'.join(out))
print('\n已写 audit_out/精简前后对比.md 与 audit_out/slim_diffs/（%d 支 diff）' % len(files))