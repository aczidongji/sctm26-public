# -*- coding: utf-8 -*-
"""把误放到文件第 1 行的收官横幅移到"新会话怎么接"段落之前。"""
P = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'docs/00-进度交接.md')
t = open(P, encoding='utf-8').read()

BANNER_MARK = '> **⚠ 11/7 夜间收官 · 跨会话第一条**：'
i = t.find(BANNER_MARK)
assert i == 0, '横幅不在文件开头，位置 %d' % i
j = t.find('\n', i)
banner = t[i:j]
# 摘掉开头两行（横幅 + 其后空行）
rest = t[j:]
assert rest.startswith('\n\n'), repr(rest[:10])
rest = rest[2:]

# 插到"新会话怎么接"段落之前
k = rest.find('**新会话怎么接**：')
assert k > 0, '找不到新会话怎么接'
out = rest[:k] + banner + '\n\n' + rest[k:]
open(P, 'w', encoding='utf-8').write(out)

print('修复完成')
L = out.split('\n')
for n in range(1, 7):
    print('%3d len=%-5d | %s' % (n, len(L[n-1]), L[n-1][:120]))
print('...')
for n in range(52, 59):
    print('%3d len=%-5d | %s' % (n, len(L[n-1]), L[n-1][:120]))
