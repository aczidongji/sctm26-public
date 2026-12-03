# -*- coding: utf-8 -*-
"""把归并总表落进**全新目录** docs/报告/精简版-归并/，并构建 HTML+DOCX。

【已归档 2026-11-08】`精简版-归并/` 已整目录移入 `.trash/2026-11-08-精简版-归并/`；
A8/A9 与 ch11 去重已移植进 `docs/报告/精简版/`（留痕见
`audit_out/归并总表/移植到精简版_去重依据.md`）。本脚本只作历史留痕，**不要再对当前
精简版运行**：`prepare()` 只复制不存在的文件，且 `dedup_ch11()` 假设 4 张累计表仍在。

不改任何已有文件：从 精简版/ 复制出一套新文件，改动只发生在新目录内。
去重是「可验证的」：每删一个表格行，必须能在保留处（最全累计表或 A9.2 异文）
找到逐字相同的副本，并把依据写进 audit_out/归并总表/去重依据.md。

用法：python3 audit_out/build_merged_report.py [--no-docx]
"""
import os, re, json, sys, shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'docs', '报告', '精简版')
DST = os.path.join(ROOT, 'docs', '报告', '精简版-归并')
AUD = os.path.join(ROOT, 'audit_out', '归并总表')
SCRIPTS = os.path.join(ROOT, 'scripts')
ORIG_FIG = os.path.join(ROOT, 'docs', '报告', 'figures')


def prepare():
    os.makedirs(os.path.join(DST, 'sections'), exist_ok=True)
    # 复制（新文件），不覆盖已生成的 A8/A9
    copied = 0
    for f in sorted(os.listdir(os.path.join(SRC, 'sections'))):
        if not f.endswith('.md'):
            continue
        dst = os.path.join(DST, 'sections', f)
        if not os.path.exists(dst):
            shutil.copyfile(os.path.join(SRC, 'sections', f), dst)
            copied += 1
    shutil.copyfile(os.path.join(SRC, 'facts.json'), os.path.join(DST, 'facts.json'))
    fig = os.path.join(DST, 'figures')
    if not os.path.exists(fig):
        os.symlink(os.path.relpath(ORIG_FIG, DST), fig)
    print('prepare: 新目录 %s，复制 %d 支 sections + facts.json，figures 软链' % (DST, copied))


def dedup_ch11():
    """删掉 4 张累计逐日对账表里与主线重复的整张表；每删行需有逐字副本依据。"""
    p = os.path.join(DST, 'sections', '11-局限与后续.md')
    L = open(p, encoding='utf-8').read().split('\n')
    led = json.load(open(os.path.join(AUD, 'reconcile.json'), encoding='utf-8'))['ledger']
    # 保留副本池 = 主线行 + 异文行（都逐字来自原件）
    pool = set(x['raw'] for x in led if x['kind'] == 'daily')
    # 定位 4 张累计表
    tabs = []
    for i, l in enumerate(L):
        if l.startswith('| 记分日 | 结算 |') and '我方实交' in l:
            j = i
            while j < len(L) and L[j].lstrip().startswith('|'): j += 1
            tabs.append((i, j))
    tabs.sort(key=lambda x: x[1] - x[0], reverse=True)
    keep = tabs[0]
    drop_ranges = []
    evidence = []
    for i, j in tabs[1:]:
        block = L[i:j]
        data = [r for r in block[2:] if r.strip()]
        uncovered = [r for r in data if r not in pool]
        if uncovered:
            print('  ⚠ 表 %d-%d 有 %d 行无逐字副本，跳过删除' % (i + 1, j, len(uncovered)))
            for r in uncovered[:2]:
                print('     ', r[:100])
            continue
        for r in data:
            evidence.append((i + 1, r))
        drop_ranges.append((i, j))
    # 从后往前删，避免下标漂移
    for i, j in sorted(drop_ranges, reverse=True):
        del L[i:j]
    L = [l for l in L if True]
    # 压缩连续空行
    out = []
    for l in L:
        if not l.strip() and out and not out[-1].strip():
            continue
        out.append(l)
    open(p, 'w', encoding='utf-8').write('\n'.join(out) + '\n')
    rep = ['# 精简版-归并 · 去重依据', '',
           '> 每删一个表格行，必须在「保留的最全累计表」或「A9.2 异文」里有逐字副本。', '',
           '- 检测到累计表 %d 张；保留最全 1 张，删除 %d 张' % (len(tabs), len(drop_ranges)),
           '- 删除的数据行 %d 行，全部有逐字副本（无副本的表整表跳过不删）' % len(evidence), '',
           '| 原表起始行 | 被删数据行（逐字，副本见 A9） |', '|---|---|']
    for ln, r in evidence:
        rep.append('| %d | %s |' % (ln, r.replace('|', '\\|')))
    open(os.path.join(AUD, '去重依据.md'), 'w', encoding='utf-8').write('\n'.join(rep) + '\n')
    print('dedup: 删 %d 张表 / %d 行（均有逐字副本），保留最全 1 张' % (len(drop_ranges), len(evidence)))
    return len(drop_ranges), len(evidence)


def build(no_docx=False):
    sys.path.insert(0, SCRIPTS)
    import build_report as br
    br.SEC = os.path.join(DST, 'sections')
    br.OUT_DIR = DST
    br.FACTS = os.path.join(DST, 'facts.json')
    sys.argv = ['build_merged_report.py'] + (['--no-docx'] if no_docx else [])
    print('build: SEC=%s OUT_DIR=%s' % (br.SEC, br.OUT_DIR))
    return br.build()


if __name__ == '__main__':
    if '--build-only' not in sys.argv:
        prepare()
        dedup_ch11()
    sys.exit(build('--no-docx' in sys.argv))
