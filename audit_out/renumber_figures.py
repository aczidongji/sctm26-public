# -*- coding: utf-8 -*-
"""把报告图号统一为「章-序」：图 1-1 / 7-3 / 11-12 / A3-1 ……

范围：
  * docs/报告/sections/          原件（根报告构建源）
  * docs/报告/精简版/sections/    精简版（当前主线）
  两套的图题注逐字相同，故同一映射直接套两遍；正文引用按语境逐条替换。
  人工润色稿不在这里改，跑 audit_out/rebuild_rungao.py 从原件重生成。

不动的：
  * docs/00、docs/03 里的历史 § 记录按 append-only 保留旧图号；
    新图号映射见 audit_out/图号统一记录.md，历史引用按该表换算。
  * 图片文件本身不重出、不改名。

用法：python3 audit_out/renumber_figures.py [--dry]
"""
import os, re, sys, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOTS = [os.path.join(ROOT, 'docs', '报告', 'sections'),
         os.path.join(ROOT, 'docs', '报告', '精简版', 'sections')]
README = os.path.join(ROOT, 'docs', '报告', 'figures', 'src', 'README.md')
REPORT = os.path.join(ROOT, 'audit_out', '图号统一记录.md')

# 每个文件按「正文出现顺序」给出新图号；08/09/10/11 保留已存在的章-序号
CAPTIONS = {
    '01-摘要.md': ['1-1', '1-2', '1-3'],
    '02-赛题理解与提交口径.md': ['2-1'],
    '03-得分函数逆向工程.md': ['3-1', '3-2', '3-3'],
    '07-仓位与风控.md': ['7-1', '7-2', '7-3'],
    '08-多智能体架构与提示词.md': ['8-2', '8-1'],
    '09-运维纪律与质量保证.md': ['9-2', '9-1'],
    '10-实验与结果.md': ['10-1', '10-3', '10-2', '10-4'],
    '11-局限与后续.md': ['11-2', '11-3', '11-4', '11-5', '11-1',
                         '11-6', '11-7', '11-8', '11-9', '11-10', '11-11', '11-12'],
    'A3-指标定义.md': ['A3-1'],
}

# 正文引用：逐条按语境映射；命不中不报错（某些句子只在原件/只在精简版）
REPL = [
    # 明确指向某张图的
    ('见图 1', '见图 1-1'),
    ('也是图 1 的', '也是图 1-1 的'),
    ('图 8 同一套重算', '图 11-12 同一套重算'),
    ('图 5 / 图 7 见 §11.8c', '图 11-4 / 图 11-5 见 §11.8c'),
    ('图 7 见 §11.8c⑤', '图 11-5 见 §11.8c⑤'),
    ('13 日那格图 5 存档', '13 日那格图 11-4 存档'),
    ('图 5 与 `scripts/make_figures.py` 现在都走未舍入原值',
     '图 11-4 与 `scripts/make_figures.py` 现在都走未舍入原值'),
    # 4/5 日版图件未存档 ⇒ 不硬指到别的版本，改成诚实指针
    ('0.6125（前八线，405 队分布见图 9）',
     '0.6125（前八线，405 队分布；4 日版图件未存档，六期合并见 A3.3o 图 A3-1）'),
    ('1.2560（**当前**前八线，405 队分布见图 9）',
     '1.2560（**当前**前八线，405 队分布；5 日版图件未存档，六期合并见 A3.3o 图 A3-1）'),
    ('详见 §11.8b① 与图 5',
     '详见 §11.8b①（4 日版图件未存档；13 日存档见 图 11-4）'),
    ('最大的一条是"最大连续亏损天数"219 队同值；图 7',
     '最大的一条是"最大连续亏损天数"219 队同值；并列带 4 日版图件未存档（13 日存档见 图 11-5）'),
    ('后两项见图 7 现算',
     '后两项见当期并列带图（7/8 日版未存档；13 日存档见 图 11-5）'),
    # MAE 分布：现行版 = 11-9，六期合并 = A3-1
    ('图 9（{{official.teams}} 队 MAE 整列直方图）随表重出',
     '图 A3-1 / 图 11-9（{{official.teams}} 队 MAE 整列直方图）随表重出'),
    ('图 9 的六期合并版见 A3.3o', '图 11-9 的六期合并版见 A3.3o（图 A3-1）'),
    ('图 9 的 10 日面板见 A3.3o', '图 11-9 的 10 日面板见 A3.3o（图 A3-1）'),
    # 历史引文（无图）：保留旧号但标成“旧图号”，避免看起来像现行引用
    ('（图 9 · 第五份表那一版没有存档件）', '（旧图号 9 · 第五份表那一版没有存档件）'),
    ('> 图 9 ｜ 405 队的 5 记分日', '> 旧图号 9 ｜ 405 队的 5 记分日'),
    # 脚本图名（figN）不是报告图号
    ('图 5 右侧轴标题', '`fig5` 右侧轴标题'),
    ('为把图 5 的逐日序列', '为把 `fig5` 的逐日序列'),
    ("`gap_rows`/图 2/图 3 用", "`gap_rows`/`fig2`/`fig3` 用"),
    ('图 2/3/5/6 的参数', '`fig2`/`fig3`/`fig5`/`fig6` 的参数'),
    ('编号口径：`figN` **等于报告的「图 N」**，按正文出现顺序排（§1.3→§7→§10→§11→A3），不是生成顺序',
     '编号口径：`figN` 是出图脚本的历史文件名（fig1–fig11），**不再等于报告图号**；'
     '报告图号已统一为「章-序」（图 1-1、图 7-3、图 11-12…），对应关系见 '
     '`docs/报告/figures/src/README.md` 与 `audit_out/图号统一记录.md`'),
]

README_REPL = [
    ('| 图 0-1 全流程总览 |', '| —（未嵌入）全流程总览 |'),
    ('| 图 1-2 全流程总览（报版） |', '| 图 1-3 全流程总览（报版） |'),
    ('| 图 1-1 总分瀑布 |', '| 图 1-2 总分瀑布 |'),
    ('| 图 7-1 锚点状态机 |', '| 图 7-3 锚点状态机 |'),
    ('# 图 1-2 报版', '# 图 1-3 报版'),
    ('# 图 1-1 / 2-1 / 3-1 / 3-2', '# 图 1-2 / 2-1 / 3-1 / 3-2'),
    ('# 图 7-1', '# 图 7-3'),
    ('图 0-1 / 8-2', '（未嵌入）/ 图 8-2'),
]

CAP_RE = re.compile(r'^(!\[)图\s*[^\s｜|]+(\s*[｜|].*)$')


def process_captions(lines, new_nums, label, dry, changes):
    out = []
    k = 0
    for ln in lines:
        m = CAP_RE.match(ln)
        if m:
            if k >= len(new_nums):
                raise SystemExit('%s 题注比映射多：%s' % (label, ln[:80]))
            old = re.match(r'^!\[图\s*([^\s｜|]+)', ln).group(1)
            new = new_nums[k]
            out.append(m.group(1) + '图 ' + new + m.group(2))
            changes.append((label, '题注', old, new))
            k += 1
        else:
            out.append(ln)
    if k != len(new_nums):
        raise SystemExit('%s 题注 %d 条，映射 %d 条' % (label, k, len(new_nums)))
    return out


def main(dry=False):
    changes = []
    hit = collections.Counter()
    for root in ROOTS:
        all_files = sorted(f for f in os.listdir(root) if f.endswith('.md'))
        for fname in all_files:
            path = os.path.join(root, fname)
            lines = open(path, encoding='utf-8').read().split('\n')
            nums = CAPTIONS.get(fname)
            if nums:
                lines = process_captions(lines, nums, os.path.basename(root) + '/' + fname, dry, changes)
            out = []
            for ln in lines:
                if ln.startswith('!['):
                    out.append(ln); continue
                for old, new in REPL:
                    if old in ln:
                        hit[(os.path.basename(root), old)] += ln.count(old)
                        ln = ln.replace(old, new)
                out.append(ln)
            if not dry:
                open(path, 'w', encoding='utf-8').write('\n'.join(out))

    # README
    txt = open(README, encoding='utf-8').read()
    for old, new in README_REPL:
        if old in txt:
            hit[('README', old)] += txt.count(old)
            txt = txt.replace(old, new)
    if not dry:
        open(README, 'w', encoding='utf-8').write(txt)

    print('=== 题注映射（前 40 条）===')
    for label, kind, old, new in changes[:40]:
        print('  %-38s %s → 图 %s' % (label, old, new))
    print('  共 %d 条题注' % len(changes))
    print('=== 正文替换命中 ===')
    for (where, old), n in sorted(hit.items()):
        print('  %-28s ×%-2d  %s' % (where, n, old[:70]))
    # 未命中的规则（允许：只出现在另一套/已删句）
    miss = [old for old, new in REPL if not any(k[1] == old for k in hit)]
    if miss:
        print('=== 未命中规则（允许，供复核）===')
        for x in miss:
            print('  -', x[:90])
    # 报告源码里残留的旧式引用
    print('=== 报告源码残留的「图 N」引用（题注除外）===')
    left = 0
    for root in ROOTS:
        for fname in sorted(f for f in os.listdir(root) if f.endswith('.md')):
            p = os.path.join(root, fname)
            for i, ln in enumerate(open(p, encoding='utf-8'), 1):
                if ln.startswith('!['): continue
                for m in re.finditer(r'图\s?\d+(?:-\d+)?', ln):
                    print('  %-46s:%4d %s' % (os.path.basename(root) + '/' + fname, i, m.group(0)))
                    left += 1
    print('  残留 %d 处' % left)
    if dry:
        print('\n[dry] 未写盘')
    return 0


if __name__ == '__main__':
    sys.exit(main('--dry' in sys.argv))
