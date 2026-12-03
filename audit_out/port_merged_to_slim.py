# -*- coding: utf-8 -*-
"""把「精简版-归并」的 A8/A9 与 ch11 去重移植进最新「精简版」。

只在最新精简版上做三件事：
  1) 从 docs/报告/精简版-归并/sections/ 复制 A8-逐轮轨迹总表.md、A9-逐日对账总表.md
     （标题去掉「（归并）」，A8 补一句建档范围说明，其余逐字不动）。
  2) 11-局限与后续.md：4 张累计逐日对账表 → 保留最全的 10 天版，删掉 7/8/9 天版；
     每个删除位插一行指针指向 A9.1（逐日行）与 A9.2（本表合计异文）。
  3) 每个被删数据行必须能在「保留表 / A9.2 / reconcile 主线池」找到逐字副本，否则中止。

用法：python3 audit_out/port_merged_to_slim.py [--dry]
"""
import os, re, json, shutil, sys, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SLIM = os.path.join(ROOT, 'docs', '报告', '精简版')
SLIM_SEC = os.path.join(SLIM, 'sections')
MERGE_SEC = os.path.join(ROOT, 'docs', '报告', '精简版-归并', 'sections')
AUD = os.path.join(ROOT, 'audit_out', '归并总表')
TS = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
BAK = os.path.join(ROOT, 'audit_out', 'port_backup_' + TS)
CH11 = '11-局限与后续.md'
A8 = 'A8-逐轮轨迹总表.md'
A9 = 'A9-逐日对账总表.md'


def find_tables(L):
    tabs = []
    for i, l in enumerate(L):
        if l.startswith('| 记分日 | 结算 |') and '我方实交' in l:
            j = i
            while j < len(L) and L[j].lstrip().startswith('|'):
                j += 1
            tabs.append((i, j))
    return tabs


def main(dry=False):
    # ---------- 0. 前置检查 ----------
    for f in (CH11, A8, A9):
        assert os.path.exists(os.path.join(SLIM_SEC, f)) or f in (A8, A9), f
    for f in (A8, A9):
        assert os.path.exists(os.path.join(MERGE_SEC, f)), '缺归并源文件：' + f

    L = open(os.path.join(SLIM_SEC, CH11), encoding='utf-8').read().split('\n')
    tabs = find_tables(L)
    if len(tabs) != 4:
        sys.exit('预期 4 张累计表，实见 %d 张，中止' % len(tabs))

    pool = set(x['raw'] for x in
               json.load(open(os.path.join(AUD, 'reconcile.json'), encoding='utf-8'))['ledger']
               if x['kind'] == 'daily')
    a9_lines = [l.strip() for l in
                open(os.path.join(MERGE_SEC, A9), encoding='utf-8').read().split('\n') if l.strip()]

    def in_a9(row):
        # A9.2 的异文行带 `文件:行号` 前缀，故按子串判断
        return any(row in l for l in a9_lines)

    tabs.sort(key=lambda x: x[1] - x[0], reverse=True)
    keep = tabs[0]
    keep_block = L[keep[0]:keep[1]]
    drop = tabs[1:]

    # ---------- 1. 逐行核验 ----------
    evidence = []          # (原表起止, 天数, 行, 副本位置)
    for i, j in drop:
        block = L[i:j]
        data = [r for r in block[2:] if r.strip()]
        if not data or not data[-1].startswith('| 合计'):
            sys.exit('表 %d-%d 末行不是合计行，中止' % (i + 1, j))
        days = len(data) - 1
        for r in data:
            if r in keep_block:
                where = '保留的 10 天表'
            elif in_a9(r):
                where = 'A9.2 异文'
            elif r in pool:
                where = 'reconcile 主线池'
            else:
                sys.exit('表 %d-%d 有行无逐字副本，中止：%s' % (i + 1, j, r[:120]))
            evidence.append((i + 1, j, days, r, where))
        print('删除 7/8/9 天表：行 %d-%d（%d 天 + 合计，%d 行）'
              % (i + 1, j, days, len(data)))
    print('保留最全表：行 %d-%d（%d 行）' % (keep[0] + 1, keep[1], keep[1] - keep[0]))

    # ---------- 2. 生成新 ch11 ----------
    out, idx = [], 0
    for i, j in sorted(drop):
        block = L[i:j]
        days = len([r for r in block[2:] if r.strip()]) - 1
        ptr = ('> 逐日对账表的各日行见 **附录 A9.1**（10 天全量，较早各日逐字相同）；'
               '本表 %d 日合计的异文见 **A9.2**，此处不重复。' % days)
        out.extend(L[idx:i])
        out.append(ptr)
        idx = j
        print('  插入指针（%d 天）：%s' % (days, ptr))
    out.extend(L[idx:])
    new_ch11 = '\n'.join(out)

    # ---------- 3. A8/A9 ----------
    a8 = open(os.path.join(MERGE_SEC, A8), encoding='utf-8').read()
    a8 = a8.replace('# 附录 A8：逐轮轨迹总表（归并）', '# 附录 A8：逐轮轨迹总表', 1)
    note = ('> 本表只汇总 A3.3 已建档的 14 份官方表；'
            '第 6、11、12、17–20 份在 A3.3 无独立建档节（不是漏数）。')
    if note not in a8:
        anchor = '> 提取不到的格写 `—`，不猜测、不补数。'
        if anchor not in a8:
            sys.exit('A8 引言锚点缺失，中止')
        a8 = a8.replace(anchor, anchor + '\n' + note, 1)
    a9 = open(os.path.join(MERGE_SEC, A9), encoding='utf-8').read()
    a9 = a9.replace('# 附录 A9：逐日对账总表（归并）', '# 附录 A9：逐日对账总表', 1)

    if dry:
        print('\n[dry] 不写盘。新 ch11 字符 %d → %d' % (len('\n'.join(L)), len(new_ch11)))
        print('[dry] A8 字符 %d，A9 字符 %d' % (len(a8), len(a9)))
        return 0

    # ---------- 4. 备份 ----------
    os.makedirs(os.path.join(BAK, 'sections'), exist_ok=True)
    for f in os.listdir(SLIM_SEC):
        if f.endswith('.md'):
            shutil.copyfile(os.path.join(SLIM_SEC, f), os.path.join(BAK, 'sections', f))
    for f in ('复赛报告.html', 'ID711504137-熊懿平-复赛.docx'):
        p = os.path.join(SLIM, f)
        if os.path.exists(p):
            shutil.copyfile(p, os.path.join(BAK, f))
    print('备份：%s' % BAK)

    # ---------- 5. 写盘 ----------
    open(os.path.join(SLIM_SEC, CH11), 'w', encoding='utf-8').write(new_ch11)
    open(os.path.join(SLIM_SEC, A8), 'w', encoding='utf-8').write(a8)
    open(os.path.join(SLIM_SEC, A9), 'w', encoding='utf-8').write(a9)

    # ---------- 6. 留痕 ----------
    rep = ['# 移植到最新精简版 · 去重依据', '',
           '> 生成：%s；脚本 `audit_out/port_merged_to_slim.py`。' % TS,
           '> 目标：`docs/报告/精简版/sections/`（唯一改动点）；源：`docs/报告/精简版-归并/`。', '',
           '## 1. 累计表处理', '',
           '| 表 | 原行号 | 天数 | 处理 |', '|---|---|---|---|']
    rep.append('| 保留（最全） | %d-%d | 10 | 保留 |' % (keep[0] + 1, keep[1]))
    for i, j in sorted(drop):
        days = len([r for r in L[i:j][2:] if r.strip()]) - 1
        rep.append('| 删除 | %d-%d | %d | 换成指向 A9.1/A9.2 的指针 |' % (i + 1, j, days))
    rep += ['', '## 2. 每个被删数据行的逐字副本', '',
            '| 原表起始行 | 天数 | 原文行 | 副本位置 |', '|---|---|---|---|']
    for ln, j, days, r, where in evidence:
        rep.append('| %d | %d | %s | %s |' % (ln, days, r.replace('|', '\\|'), where))
    rep += ['', '## 3. A8/A9', '',
            '- A8 标题去掉「（归并）」；补一句建档范围说明（第 6/11/12/17–20 份在 A3.3 无独立节）。',
            '- A9 标题去掉「（归并）」；正文逐字复制。',
            '- 数值与占位符由 `audit_out/verify_port.py` 独立复核。', '',
            '## 4. 备份', '', '- `%s`' % BAK]
    open(os.path.join(AUD, '移植到精简版_去重依据.md'), 'w', encoding='utf-8').write('\n'.join(rep) + '\n')
    print('留痕：%s' % os.path.join(AUD, '移植到精简版_去重依据.md'))
    return 0


if __name__ == '__main__':
    sys.exit(main('--dry' in sys.argv))
