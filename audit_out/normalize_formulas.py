# -*- coding: utf-8 -*-
"""公式规范化（方案 A：保持文本/Unicode，不转 OMML）。

做两件事：
  1) 给 10 条主公式加 `式 1–式 10` 标记（只在首次出现处；重复出现处按编号引用）。
  2) 在 A3 末尾新增 `A3.7 公式索引（式 1–式 10）`，列出公式文本、含义、首次出现。

范围：docs/报告/sections/ 与 docs/报告/精简版/sections/ 的 03/06/07/A2/A3。
不改公式含义、不改代码块内容、不重出图、不转 OMML。
用法：python3 audit_out/normalize_formulas.py [--dry]
"""
import os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOTS = [os.path.join(ROOT, 'docs', '报告', 'sections'),
         os.path.join(ROOT, 'docs', '报告', '精简版', 'sections')]

# (file, old, new, first_only)
REPL = [
    # 式 1/2：官方 Z 分与总分（ch3 §3.0、A3.6 两处都标）
    ('03-得分函数逆向工程.md',
     '`Zij = 60 + 40 × [max(Y·j) − Yij] / [max(Y·j) − min(Y·j)]`，`总分_i = Σ_j Wj × Zij`',
     '`Zij = 60 + 40 × [max(Y·j) − Yij] / [max(Y·j) − min(Y·j)]`（式 1），`总分_i = Σ_j Wj × Zij`（式 2）', False),
    ('A3-指标定义.md',
     '`Zij = 60 + 40 × [max(Y·j) − Yij] / [max(Y·j) − min(Y·j)]`，`总分_i = Σ_j Wj × Zij`',
     '`Zij = 60 + 40 × [max(Y·j) − Yij] / [max(Y·j) − min(Y·j)]`（式 1），`总分_i = Σ_j Wj × Zij`（式 2）', False),
    # 式 3/4：反解仓位与误差
    ('03-得分函数逆向工程.md',
     '`pos = ((1 + cum_cur)/(1 + cum_prev) − 1) ÷ m`，',
     '`pos = ((1 + cum_cur)/(1 + cum_prev) − 1) ÷ m`（式 3），', False),
    ('03-得分函数逆向工程.md',
     '`|e| = n·MAE_cur − (n−1)·MAE_prev`，',
     '`|e| = n·MAE_cur − (n−1)·MAE_prev`（式 4），', False),
    # 式 5/6：收益公式（ch3 §3.4 与 A3.5）
    ('03-得分函数逆向工程.md',
     '`策略收益率 = 持仓比例 × 市场收益率`，',
     '`策略收益率 = 持仓比例 × 市场收益率`（式 5），', False),
    ('03-得分函数逆向工程.md',
     '"收益 = 本金 × 仓位 × (T+1价 − T价)/T价"、本金复利滚动。',
     '"收益 = 本金 × 仓位 × (T+1价 − T价)/T价"（式 6）、本金复利滚动。', False),
    ('A3-指标定义.md',
     '`策略收益率 = 持仓比例 × 市场收益率`，',
     '`策略收益率 = 持仓比例 × 市场收益率`（式 5），', False),
    ('A3-指标定义.md',
     '`收益 = 本金 × 仓位 × (T+1价 − T价)/T价`',
     '`收益 = 本金 × 仓位 × (T+1价 − T价)/T价`（式 6）', False),
    # 式 7：仓位链（代码块不改，标题下加一行指路）
    ('07-仓位与风控.md',
     '## 7.1 仓位链：七步都在 `daily.py` 里，参数一律读冻结表',
     '## 7.1 仓位链：七步都在 `daily.py` 里，参数一律读冻结表\n\n仓位链（式 7；第一行 `raw = cap · tanh(0.5 · s)`，完整七步见下）：', False),
    # 式 8：地板死区阈值（只标首次）
    ('07-仓位与风控.md',
     '死区阈值 `atanh(minpos/cap)/0.5`',
     '死区阈值 `atanh(minpos/cap)/0.5`（式 8）', True),
    # 式 9：事件影子分
    ('A2-提示词与上下文.md',
     '`event_score = Σ direction × clip(strength,0,1) × clip(confidence,0,1)`。',
     '`event_score = Σ direction × clip(strength,0,1) × clip(confidence,0,1)`（式 9）。', False),
    # 式 10：基线预测
    ('06-模型.md',
     '基线定义为 `pred = 锚点 × (1 + k · s · σ̂)`，',
     '基线定义为 `pred = 锚点 × (1 + k · s · σ̂)`（式 10），', False),
]

NOTE = '\n> 本章公式统一编号为 **式 1–式 10**，完整索引见 **A3.7**。\n'

INDEX = '''

## A3.7 公式索引（式 1–式 10）

- **式 1**　`Zij = 60 + 40 × [max(Y·j) − Yij] / [max(Y·j) − min(Y·j)]` —— 官方 Z 分；首次出现 §3.0。
- **式 2**　`总分_i = Σ_j Wj × Zij` —— 官方总分（12 项加权）；首次出现 §3.0。
- **式 3**　`pos = ((1 + cum_cur)/(1 + cum_prev) − 1) ÷ m` —— 相邻两份官方表反解当日仓位；首次出现 §3.0b。
- **式 4**　`|e| = n·MAE_cur − (n−1)·MAE_prev` —— 由 MAE 增量反解当日误差；首次出现 §3.0b。
- **式 5**　`策略收益率 = 持仓比例 × 市场收益率` —— 官方收益公式；首次出现 §3.4。
- **式 6**　`收益 = 本金 × 仓位 × (T+1价 − T价)/T价` —— 本金逐日复利；首次出现 §3.4。
- **式 7**　`raw = cap · tanh(0.5 · s)` —— 仓位链第一行（完整七步见 §7.1）；首次出现 §7.1。
- **式 8**　`atanh(minpos/cap)/0.5` —— 地板死区阈值；首次出现 §7.5。
- **式 9**　`event_score = Σ direction × clip(strength,0,1) × clip(confidence,0,1)` —— 事件影子分（只登记，不进提交数值）；首次出现 A2.5。
- **式 10**　`pred = 锚点 × (1 + k · s · σ̂)` —— 基线预测；首次出现 §6.1。

> 公式仍以文本/Unicode 呈现（不转 OMML）；变量定义见 A7。编号只用于正文交叉引用，不改任何公式含义。
'''


def main(dry=False):
    hits = 0
    for root in ROOTS:
        for fname, old, new, first in REPL:
            p = os.path.join(root, fname)
            t = open(p, encoding='utf-8').read()
            if old not in t:
                print('  ⚠ 未命中：%s :: %s' % (fname, old[:60]))
                continue
            t = t.replace(old, new, 1 if first else -1)
            hits += 1
            if not dry:
                open(p, 'w', encoding='utf-8').write(t)
        # ch3 公式编号说明
        p = os.path.join(root, '03-得分函数逆向工程.md')
        t = open(p, encoding='utf-8').read()
        anchor = '`总分_i = Σ_j Wj × Zij`（式 2）'
        if anchor in t and '本章公式统一编号为' not in t:
            t = t.replace(anchor, anchor + NOTE, 1)
            if not dry:
                open(p, 'w', encoding='utf-8').write(t)
            hits += 1
        # A3.7
        p = os.path.join(root, 'A3-指标定义.md')
        t = open(p, encoding='utf-8').read()
        if '## A3.7 公式索引' not in t:
            t = t.rstrip() + INDEX
            if not dry:
                open(p, 'w', encoding='utf-8').write(t + '\n')
            hits += 1
    print('命中 %d 处%s' % (hits, '（dry，未写盘）' if dry else '，已写盘'))
    return 0


if __name__ == '__main__':
    sys.exit(main('--dry' in sys.argv))
