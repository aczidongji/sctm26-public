# -*- coding: utf-8 -*-
"""逐句溯源验证：精简版每个散文句必须是原件里出现过的完整句/串。

R1 去掉了 ** 加粗、R2 删了冗余前缀短语，故"独有句"允许作为原件句的
子串出现（证明是删前缀，不是编造）。任何非子串 ⇒ 判 FAIL。
"""
import glob, re, collections, sys, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPLIT = re.compile(r'(?<=[。；！？])')


def sentences(paths):
    c = collections.Counter()
    for f in paths:
        incode = False
        for l in open(f, encoding='utf-8').read().split('\n'):
            if l.strip().startswith('```'):
                incode = not incode; continue
            if incode: continue
            if (l.lstrip().startswith('|') or re.match(r'^#{1,6} ', l)
                    or re.match(r'^\s*!\[', l) or not l.strip()):
                continue
            for s in SPLIT.split(l):
                if s.strip():
                    c[s.strip().replace('**', '')] += 1
    return c


# A8/A9 是 2026-11-08 从「精简版-归并」移植的汇总附录：
# 引言是编辑性说明（交代表怎么来的），不是从原件改写的散文；
# 其数值/占位符由 verify_rewrite.py 与移植留痕单独复核，故此处豁免逐句溯源。
EXEMPT = {'A8-逐轮轨迹总表.md', 'A9-逐日对账总表.md'}

# ch11 去重时在三个删除位插入的指针句（2026-11-08 移植），属编辑性指路文字，
# 不是从原件改写的散文；数据仍在 A9.1（逐日行）与 A9.2（合计异文）逐字保留。
ALLOW = re.compile(r'^(> )?逐日对账表的各日行见 .*A9\.1（10 天全量，较早各日逐字相同）；$'
                   r'|^本表 [789] 日合计的异文见 A9\.2，此处不重复。$')

o = sentences(glob.glob(ROOT + '/docs/报告/sections/*.md'))
s = sentences([p for p in glob.glob(ROOT + '/docs/报告/精简版/sections/*.md')
               if os.path.basename(p) not in EXEMPT])
onew = set(o)
new = [k for k in s if k not in onew]
sub = [k for k in new if any(k in x for x in onew)]
bad = [k for k in new if not any(k in x for x in onew) and not ALLOW.match(k)]
print('=== 逐句溯源 ===')
print('  原件不同句 %d / 精简版不同句 %d' % (len(onew), len(s)))
print('  精简版独有句 %d 种：原件句子子串 %d（删前缀）/ 非子串 %d（疑似编造）'
      % (len(new), len(sub), len(bad)))
for k in bad[:10]:
    print('   ✗', k[:140])
print('\n=== 结论 ===')
if bad:
    print('FAIL：%d 句无法溯源' % len(bad))
    sys.exit(1)
print('PASS：精简版所有散文句都可溯源到原件，无编造句子。')
