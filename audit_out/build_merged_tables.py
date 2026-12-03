# -*- coding: utf-8 -*-
"""归并总表生成器 + 逐字段/逐行对账（全部新建文件，不修改任何已有文件）。

产出（均为新文件）：
  docs/报告/精简版-归并/sections/A8-逐轮轨迹总表.md
  docs/报告/精简版-归并/sections/A9-逐日对账总表.md
  audit_out/归并总表/逐行对账.md
  audit_out/归并总表/reconcile.json

纪律：
  * 总表每个字段值 = 从**原件指定行**按列切分取出的子串，绝不手打、绝不重算。
  * 每个字段记录 (源文件, 行号, 原文行, 提取值)，复核 `提取值 in 原文行`；
    另加**语义校验**（改进率不能是权重 10%、MAE 必须是数字等），防"值在行里但取错列"。
  * 提取不到写 `—`（该字符原件表格中出现过，属结构性占位），并登记「未提取」，不猜不补。
  * A9 为逐字搬运：每一行都是原文整行，同样逐行登记来源。
  * 每轮用到的原文行全文列入对账报告，供人工复核。

用法：python3 audit_out/build_merged_tables.py
"""
import os, re, json, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEC = os.path.join(ROOT, 'docs', '报告', 'sections')
OUT = os.path.join(ROOT, 'docs', '报告', '精简版-归并', 'sections')
AUD = os.path.join(ROOT, 'audit_out', '归并总表')
LEDGER = []
EVIDENCE = []

F_A3 = os.path.join(SEC, 'A3-指标定义.md')
F_11 = os.path.join(SEC, '11-局限与后续.md')
F_A5 = os.path.join(SEC, 'A5-提交与影子台账.md')


def lines(path):
    return open(path, encoding='utf-8').read().split('\n')


def cells(raw):
    # 表格里的 {{键|格式}} 自带管道符，直接 split 会把列切崩；先保护再还原
    tmp = re.sub(r'\{\{[^{}]*\}\}', lambda m: m.group(0).replace('|', '\x00'), raw)
    return [c.strip().replace('\x00', '|') for c in tmp.split('|')]


def bare(s):
    return s.replace('*', '').strip()


def rec(kind, field, value, src, lineno, raw, semantic=True, note=''):
    ok = (value == '—') or (value in raw)
    good = bool(ok) and bool(semantic)
    LEDGER.append(dict(kind=kind, field=field, value=value, src=os.path.basename(src),
                       lineno=lineno, raw=raw, verbatim=bool(ok), semantic=bool(semantic),
                       verified=good, note=note))
    return value if good else '—'


def ev(tag, src, lineno, raw):
    EVIDENCE.append((tag, os.path.basename(src), lineno, raw))


# ---------- A8 逐轮轨迹总表 ----------
def trajectory():
    L = lines(F_A3)
    secs = [(i, l) for i, l in enumerate(L) if re.match(r'^## A3\.3[b-p] ', l)]
    g1, g2, g3 = [], [], []
    for idx, (s, title) in enumerate(secs):
        e = secs[idx + 1][0] if idx + 1 < len(secs) else len(L)
        body = L[s:e]
        code = re.match(r'^## (A3\.3[b-p]) ', title).group(1)
        if code == 'A3.3o':
            continue                      # 六期分布合并图，不是官方表轮次
        tag = code
        ev(tag + ' 标题', F_A3, s + 1, title)

        m = re.search(r'第\s*([一二三四五六七八九十百\d]+)\s*份官方表', title)
        if not m:
            m = re.search(r'第\s*(\d+)\s*个记分日', title)
        rnd = rec('traj', '轮次', m.group(1) if m else '—', F_A3, s + 1, title)
        m = re.search(r'(\d+)\s*个记分日', title)
        ndays = rec('traj', '记分日数', m.group(1) if m else '—', F_A3, s + 1, title)

        mae = rank = improve = score = score_rank = '—'
        grp2 = code in ('A3.3k', 'A3.3l', 'A3.3m', 'A3.3n', 'A3.3p')
        for off, raw in enumerate(body):
            ln = s + 1 + off
            c = cells(raw)
            if len(c) < 4 or not raw.lstrip().startswith('|'):
                continue
            c1 = bare(c[1])
            if c1 == 'MAE' and '改进率' not in c[1] and mae == '—':
                ev(tag + ' MAE行', F_A3, ln, raw)
                v = bare(c[2])
                mae = rec('traj', '我方MAE', v, F_A3, ln, raw,
                          semantic=bool(re.fullmatch(r'[\d.]+', v)))
                v = bare(c[3])
                rank = rec('traj', 'MAE名次', v, F_A3, ln, raw,
                           semantic=bool(re.fullmatch(r'\d+', v)))
            elif c1.startswith('MAE 较基准改进率') and improve == '—':
                ev(tag + ' 改进率行', F_A3, ln, raw)
                v = bare(c[3] if grp2 else c[2])
                # 语义：改进率不能是权重（10%），且必须是数值/百分数/活键
                # 原文负号/百分号有全角（− / ％）与半角两种，逐字保留不换算
                sem = (v != '10%') and bool(
                    re.fullmatch(r'[-−]?[\d.]+[%％]?', v) or ('{{' in v and '}}' in v))
                improve = rec('traj', '改进率', v, F_A3, ln, raw, semantic=sem,
                              note=('取第3列（第2列为权重）' if grp2 else '取第2列'))
            elif c1 == '合计' and score == '—' and len(c) > 7:
                ev(tag + ' 合计行', F_A3, ln, raw)
                v = bare(c[4])
                score_rank = rec('traj', '综合分名次', v, F_A3, ln, raw)
                v = bare(c[7])
                score = rec('traj', '综合分', v, F_A3, ln, raw,
                            semantic=bool(re.fullmatch(r'[\d.]+', v) or '{{' in v))
        row = (rnd, ndays, mae, rank, improve, score, score_rank)
        (g2 if grp2 else g1).append((tag, row))
        if code == 'A3.3p':
            g3.append((tag, row))
    # A3.3p 属于 g2 的收官轮，单独再列一节，g2 里去掉避免重复
    g2 = [x for x in g2 if x[0] != 'A3.3p']
    return g1, g2, g3


# ---------- A9 逐日对账总表 ----------
def daily():
    L11 = lines(F_11); L5 = lines(F_A5)
    cands = []
    for i, l in enumerate(L11):
        if l.startswith('| 记分日 | 结算 |') and '我方实交' in l:
            j = i
            while j < len(L11) and L11[j].lstrip().startswith('|'): j += 1
            cands.append((i, j, L11[i:j]))
    cands.sort(key=lambda x: len(x[2]), reverse=True)
    si, ei, tbl = cands[0]
    head, sep = tbl[0], tbl[1]
    main = []
    for off, raw in enumerate(tbl[2:]):
        ln = si + 3 + off
        rec('daily', '主线整行', raw, F_11, ln, raw, note='逐字搬运')
        main.append((ln, raw))
    variants = []
    for i, j, t in cands[1:]:
        for off, raw in enumerate(t[2:]):
            ln = i + 3 + off
            if raw not in [x[1] for x in main]:
                rec('daily', '异文整行', raw, F_11, ln, raw, note='逐字搬运/未并入主线')
                variants.append((ln, raw))
    # A5 各轮 ① 表有 8 列版与收官 6 列版两种表头；按表头分组，
    # 各用各的原文表头/分隔行，避免把 6 列行塞进 8 列头下（错列）。
    a5_groups = {}
    for i, l in enumerate(L5):
        if l.startswith('| 提交日 |') and '结算' in l and '我方误差' in l:
            j = i
            while j < len(L5) and L5[j].lstrip().startswith('|'): j += 1
            hdr, sp = L5[i], L5[i + 1]
            grp = a5_groups.setdefault((i + 1, hdr, sp), [])
            for off, raw in enumerate(L5[i + 2:j]):
                ln = i + 3 + off
                rec('daily', 'A5整行', raw, F_A5, ln, raw, note='逐字搬运')
                grp.append((ln, raw))
    return head, sep, main, variants, a5_groups


def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(AUD, exist_ok=True)
    g1, g2, g3 = trajectory()
    head, sep, dmain, variants, a5_groups = daily()

    a8 = ['# 附录 A8：逐轮轨迹总表（归并）', '',
          '> 由 `audit_out/build_merged_tables.py` 从原件按列切分提取生成。',
          '> 每个数值的源文件、行号、原文行与复核结果见 `audit_out/归并总表/逐行对账.md`。',
          '> 前 9 轮与第 13–16 轮表格结构不同（后者第 2 列是权重），故分两张表，不硬拼。',
          '> 提取不到的格写 `—`，不猜测、不补数。', '',
          '## A8.1 第 1–10 份官方表：逐列原值轨迹', '',
          '| 节 | 轮次 | 记分日数 | 我方 MAE | MAE 名次 | 改进率 |',
          '|---|---|---|---|---|---|']
    for tag, r in g1:
        a8.append('| %s | %s | %s | %s | %s | %s |' % ((tag,) + r[:5]))
    a8 += ['', '## A8.2 第 13–16 份官方表：评分分解（改进率 / 综合分 / 名次）', '',
           '| 节 | 轮次 | 记分日数 | 改进率 | 综合分 | 综合分名次 |',
           '|---|---|---|---|---|---|']
    for tag, r in g2:
        a8.append('| %s | %s | %s | %s | %s | %s |' % (tag, r[0], r[1], r[4], r[5], r[6]))
    # A8.3：收官轮的活键含 `|`，放进表格会把列切崩；且方案红线要求
    # "A3.3p 的活键禁抄死值"。故不构造表格行，改为引用块逐字搬运原文两行，
    # 装配时由 substitute_facts 现算展开。
    a8 += ['', '## A8.3 收官（第二十一份表）', '',
           '> 收官读数**不在本表抄死值**：A3.3p 的活键须由事实源现算（方案红线）。',
           '> 下列两行逐字搬运自 `A3-指标定义.md` 的 A3.3p 节，装配时展开。', '']
    for t, src, ln, raw in EVIDENCE:
        if t.startswith('A3.3p') and ('改进率行' in t or '合计行' in t):
            a8.append('> ' + raw)

    a9 = ['# 附录 A9：逐日对账总表（归并）', '',
          '> 主线 = `11-局限与后续.md` 中数据行最全的一张逐日对账表（每行均为原文整行）。',
          '> 其余累计表中与主线逐字不同的「异文」单列于 A9.2，不并入主线（数据零丢失）。',
          '> A5 各轮「新增一天」表的数据行逐字搬运，列结构不同故另起 A9.3。', '',
          '## A9.1 逐日对账主线（ch11 口径）', '', head, sep]
    for _, raw in dmain:
        a9.append(raw)
    a9 += ['', '## A9.2 累计表中的异文（原文逐字保留，未并入主线）', '']
    for ln, raw in variants:
        a9.append('- `11-局限与后续.md:%d` %s' % (ln, raw))
    a9 += ['', '## A9.3 A5 各轮「新增一天」表（逐行搬运）', '',
           '> A5 里 8 列版与收官 6 列版表头不同，按原文表头分组，不混拼。']
    for (startln, hdr, sp), grp in a5_groups.items():
        a9 += ['', '**表头来源 `A5-提交与影子台账.md:%d`（原文）**' % startln, '', hdr, sp]
        for _, raw in grp:
            a9.append(raw)

    for name, content in [('A8-逐轮轨迹总表.md', a8), ('A9-逐日对账总表.md', a9)]:
        with open(os.path.join(OUT, name), 'w', encoding='utf-8') as fh:
            fh.write('\n'.join(content) + '\n')

    bad = [x for x in LEDGER if not x['verified']]
    rep = ['# 归并总表 · 逐行对账报告', '',
           '> 生成脚本 `audit_out/build_merged_tables.py`；机器可读记录 `reconcile.json`。',
           '> 双重复核：① 逐字 `提取值 in 原文行`；② 语义（改进率不得为权重 10%、MAE 须为数字等）。', '',
           '## 1. 汇总', '',
           '- 登记字段/行 %d 个；逐字失败 %d 个；语义失败 %d 个'
           % (len(LEDGER), sum(1 for x in LEDGER if not x['verbatim']),
              sum(1 for x in LEDGER if not x['semantic'])),
           '- A8.1 %d 轮 / A8.2 %d 轮 / A8.3 %d 轮；A9 主线 %d 行、异文 %d 行、A5 搬运 %d 行（%d 组）'
           % (len(g1), len(g2), len(g3), len(dmain), len(variants),
              sum(len(v) for v in a5_groups.values()), len(a5_groups)),
           '- `—` = 原件该节无此字段（结构性占位，未猜测）；改进率列第 13–16 轮取第 3 列（第 2 列是权重）。', '',
           '## 2. 逐轮 G1（第 1–10 份表）', '']
    for tag, r in g1:
        rep.append('- %s → 轮次 %s / %s 日 / MAE %s（第 %s）/ 改进率 %s' % (tag, r[0], r[1], r[2], r[3], r[4]))
    rep += ['', '## 3. 逐轮 G2（第 13–16 份表）', '']
    for tag, r in g2:
        rep.append('- %s → 轮次 %s / %s 日 / 改进率 %s / 综合分 %s（%s）' % (tag, r[0], r[1], r[4], r[5], r[6]))
    rep += ['', '## 4. 随附原文行（每轮证据，人工可核）', '',
            '| 标记 | 源文件 | 行号 | 原文行 |', '|---|---|---|---|']
    for tag, src, ln, raw in EVIDENCE:
        rep.append('| %s | %s | %d | %s |' % (tag, src, ln, raw[:150].replace('|', '\\|')))
    rep += ['', '## 5. 逐字段明细', '',
            '| 类别 | 字段 | 提取值 | 源文件 | 行号 | 逐字 | 语义 | 备注 | 原文行（截断） |',
            '|---|---|---|---|---|---|---|---|---|']
    for x in LEDGER:
        rep.append('| %s | %s | `%s` | %s | %d | %s | %s | %s | %s |'
                   % (x['kind'], x['field'], x['value'], x['src'], x['lineno'],
                      '✓' if x['verbatim'] else '✗', '✓' if x['semantic'] else '✗',
                      x['note'], x['raw'][:80].replace('|', '\\|')))
    rep += ['', '## 6. 失败明细', '']
    if bad:
        for x in bad:
            rep.append('- `%s`/`%s`：值 `%s`，%s:%d，逐字=%s 语义=%s'
                       % (x['kind'], x['field'], x['value'], x['src'], x['lineno'],
                          x['verbatim'], x['semantic']))
    else:
        rep.append('- 无。')

    with open(os.path.join(AUD, '逐行对账.md'), 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(rep) + '\n')
    with open(os.path.join(AUD, 'reconcile.json'), 'w', encoding='utf-8') as fh:
        json.dump(dict(ledger=LEDGER, evidence=EVIDENCE,
                       g1=len(g1), g2=len(g2), g3=len(g3), daily_main=len(dmain),
                       variants=len(variants), a5=sum(len(v) for v in a5_groups.values()),
                       a5_groups=len(a5_groups), failed=len(bad)),
                  fh, ensure_ascii=False, indent=1)

    print('A8: G1 %d / G2 %d / G3 %d；A9: 主线 %d / 异文 %d / A5 %d（%d 组）'
          % (len(g1), len(g2), len(g3), len(dmain), len(variants),
             sum(len(v) for v in a5_groups.values()), len(a5_groups)))
    print('登记 %d 项，逐字失败 %d，语义失败 %d'
          % (len(LEDGER), sum(1 for x in LEDGER if not x['verbatim']),
             sum(1 for x in LEDGER if not x['semantic'])))
    print('\nG1:')
    for tag, r in g1: print('  %-7s %s' % (tag, r[:5]))
    print('G2:')
    for tag, r in g2: print('  %-7s %s' % (tag, (r[0], r[1], r[4], r[5], r[6])))
    if bad:
        print('!! 失败:', [(x['field'], x['value'], x['lineno']) for x in bad[:8]])
        return 1
    print('逐行对账：全部通过')
    return 0


if __name__ == '__main__':
    sys.exit(main())
