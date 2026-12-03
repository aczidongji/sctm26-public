# -*- coding: utf-8 -*-
"""第三阶段·精简执行器（**只删不写**）。

设计底线（对应用户"不要有幻觉"）：
  * 不生成任何新的事实性文字。输出里的每一行都逐字来自原件 sections；
    脚本自带 `verify_no_invention()` 校验这一点（除纯空行外，每行必须能在原件里找到）。
  * 删减单元 = 原文整段（连续非空、非标题、非表格的叙述行）或原文整块。
  * 保留：所有标题行、所有表格行、含 `{{` 占位符的段落、含红线关键词的段落。
  * 红线关键词 = 方案点名的不利结果 / 自我推翻 / 唯一证据 / 冻结读数 / 关键数值。
  * 压缩后的子块若既无表格也无红线段落，连它的标题一起删（不留空小节）。

规则按方案逐章配置：
  squash_sections —— 把"被取代/冻结的旧轮次"节压成 标题+表格+红线段落（ch11/A3/A5/ch10/09）
  drop_blocks     —— 整块删除方案点名的重复/过期小节（01/12/ch11）

用法：
  python3 audit_out/slim_execute.py --dry    # 只统计，不写文件
  python3 audit_out/slim_execute.py          # 执行，写精简版 sections + 留痕 JSON
"""
import os, re, json, sys, hashlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORIG = os.path.join(ROOT, 'docs', '报告', 'sections')
SLIM = os.path.join(ROOT, 'docs', '报告', '精简版', 'sections')
LOG = os.path.join(ROOT, 'audit_out', 'slim_exec_log.json')

# 红线关键词：命中即整段保留。刻意避开"唯一/首次/结论"这类满篇都是的泛词。
RED = [
    '作废', '自我推翻', '否决', '漏交', '坏卡', '资格线', '反证', '不声称',
    '检验器', '反解', '符号错', '被证伪', '勘误', '没做成', '不成立', '归因为',
    '0.86', '0.82', '82%', '换月', '解耦', '零差分', '吸收态', '杠杆', '定仓',
    '465', 'PIT', '泄漏', '负改进', '2.0838', '0.0178', '0.00031', '0.290',
    '5/7', 't=0.82', 'p=0.32', 'McNemar', '3.02%', '94.8585', '2.3865',
    '2.3165', '15.6pp', '50.1', '−15.5', '22.4', '−74.61', '−32.53',
    '20 个记分日', '20个记分日', '不改口', '不偷看未来', '不绕', '不粉饰',
    '不构成任何改动', '没做成', '没做', '不是"通过"', '不作弊',
]

CONFIG = {
    # 文件 : (squash 目标标题正则列表, 整块删除的精确标题前缀列表)
    # squash 目标 = 方案点名的"逐轮档案 / 过程流水 / 与别处重述 / 常识铺垫 / 细节移附录"
    # §11.5 不整块删：正文表格与 A7 都有 `§11.5` 交叉引用，删了会悬空。
    # 方案虽把 §11.5 列为"过期处方"，但"保留骨架 + 压缩叙述"同样达到去冗长目的。
    '11-局限与后续.md': ([r'^## 11\.8[b-o] ', r'^## 11\.5 '], []),
    'A3-指标定义.md': ([r'^## A3\.3[b-n] '], []),
    'A5-提交与影子台账.md': ([r'^## A5\.2[f-m] '], []),
    '10-实验与结果.md': ([r'^### 10\.5\.1 '], []),
    '09-运维纪律与质量保证.md': ([r'^## 9\.4 '], []),
    '01-摘要.md': ([r'^## 1\.0 '], []),
    '12-结论.md': ([], ['## 12.4 小结']),
    '02-赛题理解与提交口径.md': ([r'^## 2\.3 '], []),
    '03-得分函数逆向工程.md': ([r'^## 3\.5 '], []),
    '04-数据方案与合规.md': ([r'^## 4\.4 '], []),
    '06-模型.md': ([r'^## 6\.1 ', r'^### 第一轮', r'^### 第二轮', r'^### 第三轮'], []),
    '07-仓位与风控.md': ([r'^## 7\.9 '], []),
    '08-多智能体架构与提示词.md': ([r'^## 8\.4 '], []),
    'A2-提示词与上下文.md': ([r'^## A2\.3 '], []),
    'A6-代码清单与复现.md': ([r'^## A6\.2 ', r'^## A6\.8 '], []),
    'A7-术语与符号.md': ([r'^## A7\.4 '], []),
}

TITLE = re.compile(r'^(#{1,6})\s')
IMAGE = re.compile(r'^\s*!\[')


def is_title(l):
    return bool(TITLE.match(l))


def is_table(l):
    return l.lstrip().startswith('|')


def level(l):
    m = TITLE.match(l)
    return len(m.group(1)) if m else 99


def split_blocks(lines):
    """按标题切成 [(title_line, [body lines])]；标题行本身单独作为块首。"""
    blocks, cur = [], None
    for l in lines:
        if is_title(l):
            if cur is not None:
                blocks.append(cur)
            cur = [l, []]
        else:
            if cur is None:
                cur = ['', []]
            cur[1].append(l)
    if cur is not None:
        blocks.append(cur)
    return blocks


def split_subblocks(lines, lv):
    """把一块按指定级别（如 ###）切成 [(标题行, body)]；标题前的行归到 t='' 的块。"""
    out, cur = [], ['', []]
    for l in lines:
        if is_title(l) and level(l) == lv:
            if cur[0] or cur[1]:
                out.append(cur)
            cur = [l, []]
        else:
            cur[1].append(l)
    if cur[0] or cur[1]:
        out.append(cur)
    return out


def squash(block_lines):
    """块内：保留标题/表格/空行/代码块；叙述段**逐行**保留含红线词或 {{}} 的行，其余删。
    返回 (新行, 删除行数, 删除字符数)。"""
    out, i = [], 0
    removed_lines = removed_chars = 0
    n = len(block_lines)
    in_code = False
    while i < n:
        l = block_lines[i]
        if l.strip().startswith('```'):
            in_code = not in_code
            out.append(l); i += 1
            continue
        if in_code or is_title(l) or is_table(l) or IMAGE.match(l) or not l.strip():
            out.append(l); i += 1
            continue
        j = i
        para = []
        while j < n and block_lines[j].strip() and not is_title(block_lines[j]) and not is_table(block_lines[j]):
            para.append(block_lines[j]); j += 1
        for x in para:
            if '{{' in x or any(k in x for k in RED):
                out.append(x)
            else:
                removed_lines += 1
                removed_chars += len(x) + 1
        i = j
    return out, removed_lines, removed_chars


def clean_empty(lines):
    """连续空行压成一个；去掉首尾空行。"""
    out = []
    for l in lines:
        if not l.strip() and out and not out[-1].strip():
            continue
        out.append(l)
    while out and not out[0].strip():
        out.pop(0)
    while out and not out[-1].strip():
        out.pop()
    return out


def process(fname, squash_res, drop_prefixes):
    src = open(os.path.join(ORIG, fname), encoding='utf-8').read().split('\n')
    sqs = [re.compile(p) for p in squash_res]

    def want_squash(title):
        return any(p.match(title) for p in sqs)
    out = []
    rm_lines = rm_chars = 0
    squashed = dropped = 0

    # 先按 ## 级切大节，便于整块删除与判断 squash 范围
    # 简化：逐行走，维护 "当前是否处于 squash 目标节 / 是否处于 drop 块"
    i, n = 0, len(src)
    # 预先找出所有标题；节边界 = 下一个**同级或更高级**标题
    heads = [(k, level(src[k])) for k in range(n) if is_title(src[k])]

    def section_end(k):
        lv = level(src[k])
        for h, hlv in heads:
            if h > k and hlv <= lv:
                return h
        return n

    k = 0
    while k < n:
        l = src[k]
        if is_title(l) and level(l) == 1:
            out.append(l); k += 1
            continue
        if is_title(l):
            end = section_end(k)
            block = src[k:end]
            # 整块删除（方案点名的重复/过期小节）
            if any(l.startswith(p) for p in drop_prefixes):
                rm_lines += len(block)
                rm_chars += sum(len(x) + 1 for x in block)
                dropped += 1
                k = end
                continue
            # squash 目标节
            if want_squash(l):
                nb, rl, rc = squash(block)
                nb = prune_empty_subblocks(nb)
                out.extend(nb)
                rm_lines += rl; rm_chars += rc
                squashed += 1
                k = end
                continue
            # 未匹配：节内若还有 ### 子块命中 squash 规则，则只压那些子块
            if sqs:
                sub = split_subblocks(block, 3)
                changed = False
                merged = []
                for t, body in sub:
                    if t and want_squash(t):
                        nb, rl, rc = squash([t] + body)
                        nb = prune_empty_subblocks(nb)
                        merged.extend(nb)
                        rm_lines += rl; rm_chars += rc
                        squashed += 1; changed = True
                    else:
                        merged.extend(([t] if t else []) + body)
                if changed:
                    out.extend(merged)
                    k = end
                    continue
            out.extend(block)
            k = end
            continue
        out.append(l); k += 1

    out = clean_empty(out)
    return out, dict(file=fname, orig_lines=n, new_lines=len(out),
                     orig_chars=len('\n'.join(src)), new_chars=len('\n'.join(out)),
                     removed_lines=rm_lines, removed_chars=rm_chars,
                     squashed_sections=squashed, dropped_blocks=dropped)


def prune_empty_subblocks(lines):
    """**保留全部标题行**，不删任何子块。

    理由：这些 ### 标题本身承载"该轮有什么"的独特结论（坏卡、换月、NA 语义、
    反事实等），且报告正文大量用 §11.8e② 这类编号交叉引用；删标题既丢信息
    又制造悬空引用。压缩只发生在叙述行层面，标题是结构性骨架，一律保留。
    """
    return lines


def verify_no_invention(fname, new_lines):
    """零幻觉校验：精简版每一行（非空）都必须逐字出现在原件里。"""
    orig = set(open(os.path.join(ORIG, fname), encoding='utf-8').read().split('\n'))
    bad = [x for x in new_lines if x.strip() and x not in orig]
    return bad


def main():
    dry = '--dry' in sys.argv
    log = {'rules': {'squash': '仅保留标题/表格/含{{}}或红线词的段落',
                     'no_new_text': True}, 'files': []}
    total_o = total_s = 0
    all_bad = {}
    for fname, (sq, drops) in CONFIG.items():
        new, stat = process(fname, sq, drops)
        bad = verify_no_invention(fname, new)
        stat['invention_lines'] = len(bad)
        log['files'].append(stat)
        total_o += stat['orig_chars']; total_s += stat['new_chars']
        if bad:
            all_bad[fname] = bad[:5]
        print('%-32s %7d→%-7d  −%5.1f%%  squash=%d drop=%d  幻觉行=%d'
              % (fname[:30], stat['orig_chars'], stat['new_chars'],
                 100 * (1 - stat['new_chars'] / stat['orig_chars']),
                 stat['squashed_sections'], stat['dropped_blocks'], len(bad)))
        if not dry:
            with open(os.path.join(SLIM, fname), 'w', encoding='utf-8') as fh:
                fh.write('\n'.join(new) + '\n')
    print('\n受处理 7 章合计：%d → %d（−%.1f%%）' % (total_o, total_s, 100 * (1 - total_s / total_o)))
    if all_bad:
        print('!! 幻觉行（非空且原件没有）:', json.dumps(all_bad, ensure_ascii=False)[:800])
        return 1
    print('零幻觉校验：通过（精简版所有非空中行均逐字来自原件）')
    if not dry:
        with open(LOG, 'w', encoding='utf-8') as fh:
            json.dump(log, fh, ensure_ascii=False, indent=1)
        print('留痕已写：audit_out/slim_exec_log.json')
    return 0


if __name__ == '__main__':
    sys.exit(main())
