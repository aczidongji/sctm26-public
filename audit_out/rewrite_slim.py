# -*- coding: utf-8 -*-
"""精简版·逐句重写压缩器（用户本轮授权：可逐段逐句重写）。

输入：原件 sections（只读）→ 输出：docs/报告/精简版/sections/（覆盖）
**报告改动全部落在 精简版/ 内**；audit_out/ 下只新增脚本/备份/diff/日志。

用户本轮约束：
  * 表格与图片**一律逐字保留**（"图表都先留着"）；标题、代码块也逐字保留。
  * 因此可压缩对象是散文；「无用图表」只列清单、不删。
  * 允许逐句重写措辞，但不得编造/改动数值、不得删不利结果。

重写规则（确定性、每条可验证、每处可 diff 追溯）：
  R1 散文去 ** 加粗标记（纯排版）
  R2 冗余短语替换（明确清单）
  R3 非档案节：句级删「无数值/无占位符/无引用/无红线」的纯议论句
  R4 非档案节：句内按逗号切子句，保留事实子句、删修饰子句
  R5 档案节（方案点名的四处"逐轮重算"叙述）：散文只保留含
     不利结果/纪律红线/占位符的句子；其余叙述删（该轮数据已在保留的表格里）
  R6 压缩连续空行

「不要有幻觉」的可机器复核保证（verify_rewrite.py）：
  * 精简版出现的每个数值 token 必须能在原件找到（不编造）
  * 关键读数/不利结果字符串存活（28+ 项）
  * {{占位符}} 键集与出现次数不变
  * 表格行、图片行、标题、代码块逐字与原件一致
  * 图引用集合不变、章节交叉引用不悬空

用法：python3 audit_out/rewrite_slim.py [--dry]
"""
import os, re, sys, json, shutil, difflib, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORIG = os.path.join(ROOT, 'docs', '报告', 'sections')
SLIM = os.path.join(ROOT, 'docs', '报告', '精简版', 'sections')
BAK = os.path.join(ROOT, 'audit_out', 'rewrite_backup')
DIFF = os.path.join(ROOT, 'audit_out', 'rewrite_diff')
LOG = os.path.join(ROOT, 'audit_out', 'rewrite_log.json')

# 档案节 = 方案点名的「同一套账逐轮重算」四处；这些节的散文是复述，可激进压缩
ARCHIVE = {
    '11-局限与后续.md': re.compile(r'^## 11\.8[b-o] '),
    'A3-指标定义.md': re.compile(r'^## A3\.3[b-n] '),
    'A5-提交与影子台账.md': re.compile(r'^## A5\.2[f-m] '),
    '10-实验与结果.md': re.compile(r'^### 10\.5\.1 '),
}

# 不利结果 / 自我推翻 / 纪律红线：命中即强制保留（窄表，避免"什么都留"）
HARD = [
    '作废', '自我推翻', '否决', '漏交', '坏卡', '资格线', '反证', '不声称',
    '检验器', '反解', '符号错', '被证伪', '勘误', '没做成', '不成立', '归因为',
    '未闭环', '不是"通过"', '不作弊', '不构成任何改动', '不改口', '不偷看未来',
    '不绕', '不粉饰', '不得', '禁删', '禁改', '红线', '不利', '弱化', '退化',
    '零误差', '吸收态', '杠杆', '定仓', '解耦', '零差分', '换月', 'PIT',
    '泄漏', 'McNemar', '没做', '不是成绩', '不是技能', '不是优势', '不是模型',
]

FILLER = [
    ('值得注意的是，', ''), ('值得注意的是', ''), ('换句话说，', ''),
    ('也就是说，', ''), ('可以看到，', ''), ('可以看到', ''),
    ('需要强调的是，', ''), ('必须指出的是，', ''), ('必须指出，', ''),
    ('事实上，', ''), ('总的来说，', ''), ('综上所述，', ''),
    ('显而易见，', ''), ('不难看出，', ''), ('一言以蔽之，', ''),
    ('这里要特别说明的是，', ''), ('特别要说明的是，', ''),
    ('需要说明的是，', ''), ('需要说明的是', ''), ('总而言之，', ''),
    ('换句话说', ''), ('也就是说', ''), ('由此可见，', ''),
    ('这一列告诉我们什么', ''), ('这一格告诉我们什么', ''),
]

# 只按真正句末标点切句；⇒ 与 ： 在中文里是句内连接，不能当句末
SPLIT_SENT = re.compile(r'(?<=[。；！？])')
NUM = re.compile(r'\d')
PH_RE = re.compile(r'\{\{[^{}]+\}\}')

stats = collections.Counter()


def has_fact(c):
    if '{{' in c or NUM.search(c) or '§' in c or 'docs/' in c or '`' in c:
        return True
    if re.search(r'\.(py|json|csv|md|sh|png|xlsx)', c):
        return True
    return any(k in c for k in HARD)


def has_red(c):
    return ('{{' in c) or any(k in c for k in HARD)


def filler(s):
    for a, b in FILLER:
        if a in s:
            stats['filler:' + a] += s.count(a)
            s = s.replace(a, b)
    return s


def finish(s):
    """句子只整句保留/整句删除，绝不切断；这里仅去掉行尾空白。
    原文里以逗号/冒号收尾的列表引导句属正常现象，不擅自补句号。"""
    return s.rstrip()


def compress_prose(line, archive):
    s = line.replace('**', '')
    s = filler(s)
    parts = [p for p in SPLIT_SENT.split(s) if p]
    if len(parts) <= 1:
        if archive and not has_red(s):
            stats['archive_line_dropped'] += 1
            return ''
        return finish(s)
    if archive:
        kept = [p for p in parts if has_red(p)]
        if not kept:
            stats['archive_line_dropped'] += 1
            return ''
        stats['archive_sent_kept'] += len(kept)
        return finish(''.join(kept))
    kept = [p for p in parts if has_fact(p)]
    if not kept:
        stats['sent_dropped_whole_line'] += 1
        return ''
    if len(kept) < len(parts):
        stats['sent_dropped'] += len(parts) - len(kept)
    return finish(''.join(kept))


def process(text, archive_pat):
    L = text.split('\n')
    out = []
    incode = False
    in_archive = False
    for l in L:
        if l.strip().startswith('```'):
            incode = not incode
            out.append(l); continue
        if incode:
            out.append(l); continue
        if archive_pat and re.match(r'^## ', l):
            in_archive = bool(archive_pat.match(l))
        if archive_pat and re.match(r'^### ', l) and archive_pat.pattern.startswith('^###'):
            in_archive = bool(archive_pat.match(l))
        # 表格 / 图片 / 标题 / 空行：逐字保留
        if (re.match(r'^#{1,6} ', l) or re.match(r'^\s*!\[', l)
                or l.lstrip().startswith('|') or not l.strip()):
            out.append(l); continue
        out.append(compress_prose(l, in_archive))
    res = []
    for l in out:
        if not l.strip() and res and not res[-1].strip():
            continue
        res.append(l)
    while res and not res[0].strip(): res.pop(0)
    while res and not res[-1].strip(): res.pop()
    return '\n'.join(res) + '\n'


def main():
    dry = '--dry' in sys.argv
    os.makedirs(BAK, exist_ok=True)
    os.makedirs(DIFF, exist_ok=True)
    tot_o = tot_n = 0
    log = {'files': [], 'rules': ['R1 散文去**', 'R2 冗余短语', 'R3 句级删纯议论',
                                 'R4 子句级重写', 'R5 档案节只留红线句', 'R6 空行'],
           'untouched': '表格行/图片行/标题/代码块逐字保留',
           'archive_sections': {k: v.pattern for k, v in ARCHIVE.items()}}
    for f in sorted(os.listdir(ORIG)):
        if not f.endswith('.md'):
            continue
        src = open(os.path.join(ORIG, f), encoding='utf-8').read()
        new = process(src, ARCHIVE.get(f))
        tot_o += len(src); tot_n += len(new)
        log['files'].append(dict(file=f, orig=len(src), new=len(new)))
        print('%-32s %7d→%-7d −%5.1f%%' %
              (f[:30], len(src), len(new), 100 * (1 - len(new) / len(src))))
        if not dry:
            dst = os.path.join(SLIM, f)
            shutil.copyfile(dst, os.path.join(BAK, f))
            with open(dst, 'w', encoding='utf-8') as fh:
                fh.write(new)
            d = difflib.unified_diff(src.split('\n'), new.split('\n'),
                                     fromfile='原件/' + f, tofile='精简版/' + f, lineterm='')
            with open(os.path.join(DIFF, f + '.diff'), 'w', encoding='utf-8') as fh:
                fh.write('\n'.join(d))
    print('\n全集：%d → %d（−%.2f%% / −%d 字符）'
          % (tot_o, tot_n, 100 * (1 - tot_n / tot_o), tot_o - tot_n))
    print('规则命中：', dict(stats))
    if not dry:
        log['total'] = dict(orig=tot_o, new=tot_n)
        log['hits'] = dict(stats)
        with open(LOG, 'w', encoding='utf-8') as fh:
            json.dump(log, fh, ensure_ascii=False, indent=1)
        print('备份→audit_out/rewrite_backup/，diff→audit_out/rewrite_diff/')
    return 0


if __name__ == '__main__':
    sys.exit(main())
