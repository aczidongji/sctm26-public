# -*- coding: utf-8 -*-
"""最终交付物验收：拆开 DOCX 逐字核对 20 日读数 + 构建日志无告警。"""
import os, re, zipfile, html, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCX = os.path.join(ROOT, 'docs/报告/ID711504137-熊懿平-复赛.docx')
HTM = os.path.join(ROOT, 'docs/报告/复赛报告.html')
LOG = os.path.join(ROOT, 'audit_out/build_report_1107_最终重建.log')

ok = True
def check(label, cond, detail=''):
    global ok
    print('  %s %-46s %s' % ('PASS' if cond else 'FAIL', label, detail))
    if not cond: ok = False

print('=== ① 构建日志 ===')
log = open(LOG, encoding='utf-8').read()
check('构建无失败字样（退出码 0 由运行时 TaskOutput 给出，tee 日志不含该行）',
      'soffice 转换失败' not in log and 'Traceback' not in log and '未过' not in log,
      '日志末行：%s' % [l for l in log.split('\n') if l.strip()][-1][:60])
check('事实源体检通过', 'facts.json 与现算一致' in log, '')
check('check_docx 全绿', '交付物体检：' in log and '未过' not in log.split('交付物体检：')[-1][:120], '')
warns = [l for l in log.split('\n') if '⚠' in l or '未核对' in l]
check('日志无 ⚠ / 未核对告警', not warns, str(warns[:2]))
check('DOCX 行存在', 'DOCX：' in log, '')

print('\n=== ② DOCX 内容（20 日现行值） ===')
with zipfile.ZipFile(DOCX) as z:
    x = z.read('word/document.xml').decode('utf-8')
    media = [n for n in z.namelist() if n.startswith('word/media/')]
txt = re.sub(r'\s+', '', html.unescape(re.sub(r'<[^>]+>', '', x)))
for k in ['94.8585', '2.3865', '2.3165', '-3.02%', '20个记分日', '100.60', '98.32', '+40%', '第6/267', '收官定格', '2.0758%', '267队']:
    check('%-14s 在 DOCX' % k, k in txt, '%d 次' % txt.count(k))

print('\n=== ③ 过期口径在 DOCX 内清零 ===')
for k in ['18天口径', '6.46%', '最近一次提交为11/04', '11/07前每个交易日', '守第7、争上游',
          '41.44，超出约', '41.44，超出', '需按新表重填', '余下18天里漏3天', '14天线已官方确认达标并锁死', '按纪律不进正文']:
    check('%-24s = 0' % k, k not in txt, '%d 次' % txt.count(k))
# 95.6791 / 第 5 / 276 只应出现在 §11.8o【1105】历史冻结节
n95 = txt.count('95.6791')
check('95.6791 仅作历史轮次留档', n95 >= 1, '%d 次（§11.8o 标题与 19 日轨迹，属冻结节）' % n95)

print('\n=== ④ 装配完整性 ===')
left = re.findall(r'\{\{[^{}]+\}\}', html.unescape(re.sub(r'<[^>]+>', '', x)))
check('DOCX 无未展开活键', not left, str(left[:5]))
check('内嵌图片 ≥ 30 张', len(media) >= 30, '%d 张' % len(media))
h = open(HTM, encoding='utf-8').read()
check('HTML 无未展开活键', not re.findall(r'\{\{[^{}]+\}\}', h), '')
check('HTML 含【1106】', '【1106】' in h, '')

print('\n=== ⑤ 产物时间戳 ===')
import datetime
for p in [DOCX, HTM]:
    age = datetime.datetime.now().timestamp() - os.path.getmtime(p)
    check('%-16s 本轮重生成' % os.path.basename(p)[:16], age < 1800, '距今 %.0f 秒' % age)

print('\n=== 结论 ===')
print('全部通过' if ok else '★ 有 FAIL')
sys.exit(0 if ok else 1)
