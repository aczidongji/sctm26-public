# -*- coding: utf-8 -*-
"""修复 docs/00 "新会话怎么接"段落：把误插进段落中间的半截横幅摘掉，
原段落恢复完整，完整横幅作为独立段落放在该段之前。"""
P = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'docs/00-进度交接.md')
t = open(P, encoding='utf-8').read()

BAD = ('> **⚠ 11/7 夜间收官 · 跨会话第一条**：上面这整段"新会话怎么接"是 11/3–11/4 的入口，')
BANNER = (
    '> **⚠ 11/7 夜间收官 · 跨会话第一条**：上面这整段"新会话怎么接"是 11/3–11/4 的入口，'
    '**现状先读本页"当前状态"表格的最首行"11/7 收官现行 =【1106】"与 `docs/03 §86`**——'
    '最后一份官方表已入库、20 个记分日全部结算、初赛分数按名次制永久锁定'
    '（94.8585 第 6 / 267、`left = 0`）；不再有"等表 / 明天 / 还差哪份表"这类动作，'
    '剩下的全部工作在**报告侧**（11/15 截止）。下面历史指针按 §74③ 原文不改。'
)

# 当前形态：<前半段>\n\n<BAD>）→ `§73`（<后半段>\n\n---
assert t.count(BAD) == 1, t.count(BAD)
i = t.find(BAD)
assert t[i:i+len(BAD)] == BAD

# 前半段 = BAD 之前，去掉末尾的 "\n\n"
front = t[:i]
assert front.endswith('\n\n'), repr(front[-10:])
front = front[:-2]

# 后半段 = BAD 之后到该行结束（含 "）→ `§73`（"）
rest_start = i + len(BAD)
rest_end = t.find('\n', rest_start)
back = t[rest_start:rest_end]
tail = t[rest_end:]   # 从该行结束的 \n 开始

# 重组：完整横幅独立成段在前；原段落拼回一整行；其余照旧
fixed = BANNER + '\n\n' + front + back + tail
open(P, 'w', encoding='utf-8').write(fixed)

print('修复完成')
L = fixed.split('\n')
for n in range(52, 60):
    print('%3d len=%-5d | %s' % (n, len(L[n-1]), L[n-1][:120]))
