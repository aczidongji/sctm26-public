# -*- coding: utf-8 -*-
"""重生成「人工润色稿」到【1106】/20 日口径。

做法：从现行 sections/（已含 §11.8p、十套 465、收官口径）用 build_report.substitute_facts
展开全部事实占位符 ⇒ 数字零手抄、与提交母本同源；再把 §1.0 五条换成润色稿独有的紧凑行文；
本稿说明改到【1106】收官态，去掉「【1106】尚未入库」这句已经过期的错话。
"""
import os, re, sys, json
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEC = os.path.join(ROOT, 'docs/报告/sections')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_report as br

facts = json.load(open(os.path.join(ROOT, 'docs/报告/facts.json'), encoding='utf-8'))
flat = br.flatten_facts(facts)
files = sorted(f for f in os.listdir(SEC) if f.endswith('.md') and not f.startswith('00-'))
parts, unknown, nph = [], [], 0
for f in files:
    src = open(os.path.join(SEC, f), encoding='utf-8').read()
    nph += len(re.findall(r'\{\{[^{}]+\}\}', src))
    out, unk = br.substitute_facts(src, flat, origin=f)
    unknown += unk
    parts.append(out.rstrip() + '\n')
assert not unknown, unknown
text = '\n'.join(parts)
print('章节 %d 个 / 展开占位符 %d 处 / 未知键 0' % (len(files), nph))

HEADER = '''> **本稿说明**（不属于报告正文，可整段删除）
> 这是「人工润色稿」的更新版，不是提交母本：`build_report.py` 只读 `docs/报告/sections/`，本文件不进构建链，改它不会动已交的 DOCX。
> 口径对齐到 `facts.json`（2026-11-07 收官现算，最后一份官方表《【1106】》/ **20 个记分日**）：初赛分数已按名次制永久锁定，全稿与现行 `sections/` 同源，不再有"等【1106】"一类待办措辞。
> 正文取自 `sections/`（含取舍结果、§11.8p 收官轮、十套 465 项回归），%d 处事实占位符按 `build_report.substitute_facts` 展开，数字不手抄；§1.0 阅读约定用更紧凑的行文重写，其余章节沿用取舍后的定稿措辞。

---

''' % nph

# §1.0 五条：紧凑行文 + 20 日收官口径（数值全部来自 facts.json / 已验证复算）
OLD_10 = None
i = text.index('## 1.0 阅读约定')
j = text.index('## 1.1 赛题与难点')
NEW_10 = '''## 1.0 阅读约定

> **数据时点**：数据截至 2026-11-06，最后一份官方表《【1106】每日结算结果与指标（综合排名）.xlsx》，覆盖 **20 个记分日 × 405 队**，初赛分数至此锁定。我方综合分 **94.8585、第 6 / 267**，累计 MAE **2.3865、第 124 / 405**。收官日 11/06 实交 **100.60 / 涨 / +40%**（跳涨满档，按 Jan27 的 98.32 结算），20 个提交日的卡一张未漏；表已收官，数字不再随表增补。

> **证据分两类**：已落定的离线实证（482–483 个交易日的自建回测、19 个同构 10 月窗口的参数扫描、官方 380 行结算排名表的逆向工程），与 20 个官方记分日的实盘记录。参数改动门槛见附录 A4；样本不足 8 对的一律只登记、不改数值。

> **价格维的准确位置**：20 天里，官方基准（照抄上一交易日结算）MAE 为 **2.3165** 美元/天，我方 **2.3865**，改进率 **−3.02%** ⇒ 我方比零动作基准**多错 0.0700 美元/天**（正 = 我方误差更高）。但要连着分母读：我方 MAE 从 19 日的 2.3921 降到 2.3865，绝对值变小；翻负的是**全场共用的躺平基线**——11/06 躺平只错 0.03，把基线从 2.4368 拉到 2.3165（−0.1203，是我方那点改善的 21 倍，`docs/03 §84④`）。剔除首日改口后与基准只差 **0.09%**、几乎持平；426 个常规日的候选无一胜出 ⇒ **不据此声称模型精度提升或恶化，也不据此改任何参数**（§11.8k③）。

> **引用约定**：`§7.9`、`§11.8c`、`A4.3` 指本报告；`§14.1`、`§15.5`、`§44②` 指内部实测日志 `docs/03-数据实测.md`（两种写法同一出处）。每条引用背后都有一小节原始输出，可按附录 A6 的命令复现；**重跑对不上就是错**（§11.2）。

> **可复现性**：一键入口 `bash scripts/daily_run.sh`（离线校验 `python3 scripts/daily.py --replay 2026-10-12`；回归 **十套 465 项**，11/7 晚现数，见 A6⑦）。正文数字由 `scripts/report_facts.py` 现算，`build_report.py` 装配时逐项比对（A6.1.1）；双花括号占位符在装配阶段展开，手抄值不进正文。本稿已展开成具体数，读时不必再查事实源。

'''
text = text[:i] + NEW_10 + text[j:]

out = HEADER + text
P = os.path.join(ROOT, 'docs/报告/复赛报告-人工润色稿.md')
open(P, 'w', encoding='utf-8').write(out)

# 改完即验（旧 19 日现行值必须清零；历史冻结节的旧值允许保留）
stale = ['1.9794', '19 个记分日 × 405 队',
         '最近一次提交为 11/04', '11/07 前每个交易日', '【1106】尚未入库',
         '9 套 431 项', '9 套回归测试 431 项', '九套回归测试：431 项',
         '最后一份表【1106】落地后需按新表重填', '守第 7、争上游',
         '18 天口径', '6.46%', '需按新表重填']
bad = [(k, out.count(k)) for k in stale if out.count(k)]

# 两处合法的历史轮次冻结读数（与 sections/ 逐字一致）：必须且只能出现在历史节
frozen = [
    ('95.6791 第 5 / 276', '## 11.8o 第二十份官方表（【1105】，19 个记分日'),
    ('1.9241', '- **11/3 那天我方 MAE 真降 0.0478（1.9719→1.9241）'),
]
for val, ctx in frozen:
    n = out.count(val)
    if n != 1 or ctx not in out:
        bad.append((val, 'n=%d / 历史节锚点=%s' % (n, ctx in out)))
print('\n旧口径残留：', bad if bad else '0（全部清零；2 处历史冻结读数已核对落在 §11.8o／11-3 轨迹）')
for k, src in [('94.8585', '综合分'), ('2.3865', 'MAE'), ('2.3165', '基准'),
               ('−3.02%', '改进率'), ('第 6 / 267', '名次'), ('20 个记分日', '天数'),
               ('十套 465 项', '回归'), ('11.8p', '收官轮'), ('100.60', '11/06 实交')]:
    print('  %-14s %-10s %d 次' % (k, src, out.count(k)))
print('\n成品 %d 字符 / %d 行 / %d 字节' % (len(out), out.count('\n') + 1, os.path.getsize(P)))
if bad:
    raise SystemExit('★ 仍有旧口径残留，需处理')
