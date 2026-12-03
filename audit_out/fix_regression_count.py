# -*- coding: utf-8 -*-
"""回归套数 9套431 → 10套465 全量收口（§85⑦ 明确要求）。

现数（本轮实跑，尺子 = A6⑦ 的 grep -cE '^ *(✓|✗)'）：
  13 + 61 + 23 + 26 + 41 + 73 + 111 + 10 + 73 + 34 = 465（十套）
  test_report_facts 111（A6⑦ 表内旧写 109，§84⑨ 点名要刷齐）
  test_position_chain 73（A6⑦ 表内旧写 68，同型）
  test_srclib 34（§85⑤ 新增，未在 A6 登记）
§85⑦ 还要求把 srclib.py / test_srclib.py 两只新文件登记进 A6。
"""
import os
ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'docs/报告/sections')
E = []
def add(fn, old, new, tag): E.append((fn, old, new, tag))

# ── 01 摘要 ──
add('01-摘要.md', '回归 **9 套 431 项**，11/6 晚实测，见附录 A6⑦',
                  '回归 **十套 465 项**，11/7 晚现数，见附录 A6⑦', '01-a')
add('01-摘要.md', '**9 套回归测试 431 项**（每次改动必跑）',
                  '**十套回归测试 465 项**（每次改动必跑）', '01-b')

# ── 09 运维 ──
add('09-运维纪律与质量保证.md', '## 9.4 九套回归测试：431 项（11/6 晚现数）',
                                '## 9.4 十套回归测试：465 项（11/7 晚现数）', '09-title')
add('09-运维纪律与质量保证.md', '① 九套回归 ALL PASS（11/6 晚现数 431 项）',
                                '① 十套回归 ALL PASS（11/7 晚现数 465 项）', '09-accept')
add('09-运维纪律与质量保证.md', '代码层 = 9 套回归 431 项；',
                                '代码层 = 十套回归 465 项；', '09-fig')

# §9.4 表格：合计行 + 新增 test_srclib 行
add('09-运维纪律与质量保证.md',
'| **合计** | **431** |',
'| `test_srclib.py` | **34** | **11/07 新增**（§85⑤）：`data/source_log.md` 留痕表的唯一写入口 `srclib.append_row` —— 雷本身与反证（旧 `replace` 写法在临时目录原样跑一遍，读者必须当场报出「粘行 22 根竖线」）、9／11 格与格内含竖线的拒绝面、「跑完现网文件一字节没变」的门禁。全离线、只写临时目录 |\n| **合计** | **465** |', '09-table')

# ── 12 结论 ──
add('12-结论.md', '**九套 431 项**回归（11/6 晚现数，A6⑦）',
                  '**十套 465 项**回归（11/7 晚现数，A6⑦）', '12-a')

# ── A4 参数表 ──
add('A4-参数表.md', '**改动前跑 9 套 431 项回归 + 五张基线卡 `--replay` diff 为空**',
                    '**改动前跑十套 465 项回归 + 五张基线卡 `--replay` diff 为空**', 'A4-a')

# ── A6 代码清单 ──
add('A6-代码清单与复现.md', '### ⑦ 离线回归自检（9 套 / 431 项）',
                            '### ⑦ 离线回归自检（十套 / 465 项）', 'A6-title')
# 表内旧值刷齐（§84⑨）
add('A6-代码清单与复现.md',
'| `test_position_chain.py` | {{code.per_file.test_position_chain.py}} | 七步仓位链的接口与 §24 那个迟滞污染真 bug（±20/35% 与 `cap_mult` 不得进迟滞输入）；**⑪ 块 18 项守 10/15 新增的 `aggr` 档**（其中 4 项是当天晚些时候补的**默认档**守卫）（cap/hyst/minpos 取值、A 块与 `price` 逐字段相等、`w_fix` 随档传参且默认参向后兼容、地板取号、`s=1.2` 时两档必须给 0.2148 vs 0.0537）；**10/22 P1-2 加 18 项**（实交登记的**行口径 / 日口径**两层不得混）、**10/23 加 4 项**（当天重跑出的新卡行必须继承 `changed` —— 少搬这一列，台账日口径的「照抄 N 天」会静悄悄少一天，`docs/03 §65`） | **68** |',
'| `test_position_chain.py` | {{code.per_file.test_position_chain.py}} | 七步仓位链的接口与 §24 那个迟滞污染真 bug（±20/35% 与 `cap_mult` 不得进迟滞输入）；**⑪ 块 18 项守 10/15 新增的 `aggr` 档**（其中 4 项是当天晚些时候补的**默认档**守卫）（cap/hyst/minpos 取值、A 块与 `price` 逐字段相等、`w_fix` 随档传参且默认参向后兼容、地板取号、`s=1.2` 时两档必须给 0.2148 vs 0.0537）；**10/22 P1-2 加 18 项**（实交登记的**行口径 / 日口径**两层不得混）、**10/23 加 4 项**（当天重跑出的新卡行必须继承 `changed` —— 少搬这一列，台账日口径的「照抄 N 天」会静悄悄少一天，`docs/03 §65`） | **73** |', 'A6-68to73')
add('A6-代码清单与复现.md', '`daily.live()` 的接线断言） | **109** |',
                            '`daily.live()` 的接线断言） | **111** |', 'A6-109to111')
add('A6-代码清单与复现.md',
'9 套全部**纯离线**：不打网络、不写台账。**项数是跑一遍数 `✓` 行现得的**，重算命令一条：',
'十套全部**纯离线**：不打网络、不写台账。**项数是跑一遍数 `✓` 行现得的**，重算命令一条：', 'A6-pure')
add('A6-代码清单与复现.md',
'         test_position_chain test_report_facts test_shadow_hook test_fill_series test_score_sim; do',
'         test_position_chain test_report_facts test_shadow_hook test_fill_series test_score_sim test_srclib; do', 'A6-cmd')
add('A6-代码清单与复现.md',
'done   # 11/6 晚现数：13 + 61 + 23 + 26 + 41 + 73 + 111 + 10 + 73 = **431**（9 套）。较 11/3 的 377 多 54 项 = 两套新脚本 36（`fill_series` 26 + `score_sim` 10）+ `test_report_facts` 增 13（`TOTAL_SCORE_DAYS` 解耦那一组，出处 `audit_out/变更记录_修复TOTAL_SCORE_DAYS并重建_1105.md`）',
'done   # 11/7 晚现数：13 + 61 + 23 + 26 + 41 + 73 + 111 + 10 + 73 + 34 = **465**（十套）。较 11/6 的 431 多 34 项 = 新增第十套 `test_srclib`（§85⑤，`srclib.py` 唯一写入口的反证断言）；表内 `test_position_chain` 68→73、`test_report_facts` 109→111 一并按现数刷齐（§84⑨）', 'A6-sum')
# A6.4 表与说明
add('A6-代码清单与复现.md', '| 九套回归 | 每套尾行', '| 十套回归 | 每套尾行', 'A6-row')
add('A6-代码清单与复现.md', '现为 **9 套 431 项**', '现为 **十套 465 项**', 'A6-387')
add('A6-代码清单与复现.md', '"改完立刻跑 9 套 431 项回归 + 对一次已知日期的 `--replay`"',
                            '"改完立刻跑十套 465 项回归 + 对一次已知日期的 `--replay`"', 'A6-394')

# ⑦ 表格末尾新增 test_srclib 行（紧跟 test_report_facts 行之后）
add('A6-代码清单与复现.md',
'9 套全部**纯离线**：不打网络、不写台账。',
'| `test_srclib.py` | {{code.per_file.test_srclib.py}} | **11/07 新增**（§85⑤）：`data/source_log.md` 留痕表唯一写入口 `srclib.append_row` 的 34 项反证 —— ①②③ 是雷本身与反证（旧 `replace` 写法原样跑一遍，读者必须报出「粘行 22 根竖线」）、④⑤⑩ 是 9／11 格与格内含竖线的拒绝面、⑲ 两项钉「跑完现网文件一字节没变」；全离线、只写临时目录 | **34** |\n\n十套全部**纯离线**：不打网络、不写台账。', 'A6-newrow')

# ③ 节登记 srclib.py（§85⑦ 要求把两只新文件登记进 A6）
add('A6-代码清单与复现.md', '### ③ 外部数据入库与跨源对账（8）',
                            '### ③ 外部数据入库与跨源对账（9）', 'A6-sec3')
add('A6-代码清单与复现.md',
'| `parse_ice_report.py` | {{code.per_file.parse_ice_report.py}} | 解析 ICE 官方《Futures Daily Market Report》布伦特结算单 → 每份 **147/148 个合约**的长表（张数随到期变化） | 【按需】 |',
'| `parse_ice_report.py` | {{code.per_file.parse_ice_report.py}} | 解析 ICE 官方《Futures Daily Market Report》布伦特结算单 → 每份 **147/148 个合约**的长表（张数随到期变化） | 【按需】 |\n| `srclib.py` | {{code.per_file.srclib.py}} | **11/07 新增**（§85）：`data/source_log.md` 的**唯一写入口** `append_row` —— 四支 `fetch_*.py` 的复制粘贴收成一处；`--check` 只读体检（列数／空行／坏行，有坏行退 1），`daily_run.sh` 末尾挂只读门禁；回归 `test_srclib.py` 34 项（§A6⑦） | 【在用】 |', 'A6-srclib')

# 施加
by = {}
for fn, old, new, tag in E: by.setdefault(fn, []).append((old, new, tag))
failed = []
for fn, edits in by.items():
    p = os.path.join(ROOT, fn)
    t = open(p, encoding='utf-8').read()
    for old, new, tag in edits:
        c = t.count(old)
        if c != 1:
            failed.append((fn, tag, c)); print('  FAIL %-28s %-14s 命中 %d' % (fn[:28], tag, c)); continue
        t = t.replace(old, new, 1)
        print('  OK   %-28s %-14s' % (fn[:28], tag))
    open(p, 'w', encoding='utf-8').write(t)
print('\n合计 %d 条，失败 %d' % (len(E), len(failed)))
if failed: raise SystemExit('失配：%s' % failed)
