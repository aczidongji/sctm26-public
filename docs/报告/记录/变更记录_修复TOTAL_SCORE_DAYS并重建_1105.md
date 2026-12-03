# 变更记录：修复 TOTAL_SCORE_DAYS + 刷新 facts.json + 重建 html/docx

时间：2026-11-05 17:3x–17:56 CST
授权：用户「授权 修复 TOTAL_SCORE_DAYS 并 刷新 facts.json 重建 html/docx」
范围：**只做这三项**；正文写死数字（审计问题 2）与 4 张孤儿图（问题 3）未授权，**未动**。

---

## 1. 取值依据（为什么是 20）

- `docs/02-赛题解读与作战计划.md:37`：「一场**为期 20 个交易日**的在线量化评测」；`:571`「初赛 20 个交易日有效提交 ≥80%」；`:322`「初赛 20 个交易日」。
- 日历核对：2026-10-12（周一，10/11 是周日故为首个提交日）→ 2026-11-06（周五）共 **20 个工作日**；**11/07 是 Saturday**，无结算。
- 台账已交 19 个提交日（10/12–11/05），11/06 正好是第 20 个 ⇒ 自洽。
- 旧值 17 是把「官方表当时只记到 11/03 的 17 天」误当成「初赛总天数」，11/4 已被现实证伪（平台照常收卡）。

## 2. 实际改动（精确清单）

### 我这次改的（8 处）

| 文件 | 位置 | 改动 |
|---|---|---|
| `scripts/parse_settlement.py` | :23 | `TOTAL_SCORE_DAYS = 17 → 20`，注释补出处与旧值致错原因 |
| `scripts/report_facts.py` | :36 | 同上（两个脚本同一常量） |
| `scripts/report_facts.py` | :763 | 注释「初赛共 17 个记分日…后 17−n 天」→ 20 |
| `scripts/report_facts.py` | :795 | 注释「可控日 = 17 − 表内天数 − 1」→ 20 |
| `scripts/verify_scoring_rules.py` | :6 | docstring「17×80% ⇒ ≥14 天」→「20×80% ⇒ ≥16 天」 |
| `scripts/test_report_facts.py` | :539 | 断言「ceil(17×80%)=14」→ 引用 `report_facts.TOTAL_SCORE_DAYS`（与常量解耦） |
| `scripts/test_report_facts.py` | :546 | 断言「可控日 = 17 − n − ahead」→ `max(0, TOTAL_SCORE_DAYS − n − ahead)` |

**没有改任何函数逻辑**：`score_days_from_rank()` 的 `range(TOTAL_SCORE_DAYS, 0, -1)` 原样保留，上界从 17 提到 20 就够推出 18；`endgame` 计算式也一行未动。

⚠ `git diff --stat` 显示 `test_report_facts.py` 有 74 行变化，其中**只有上面 2 条断言是我的**；其余 70 行（含 ⑪ 组「11/05 修：台账涨到 19 个提交日…」注释、`_offn` 退路等）是 11/05 早些时候 qodercn 的改动，diff 相对 HEAD 把三层叠在一起了，别算到本次头上。

### 数据产物（脚本写入，非手改）

| 文件 | 变化 |
|---|---|
| `docs/报告/facts.json` | `17:35` 那次（他人）已把 `score_days: None` + endgame 假数写进去；本次 `17:54` 重新刷新为【1104】18 天口径 |
| `docs/报告/复赛报告.html` | `17:55` 重建 |
| `docs/报告/ID711504137-熊懿平-复赛.docx` | `17:56` 重建（soffice + fit_tables/fit_images + style_report） |

### 备份（本次新建，全在 `audit_out/`）

`backup_facts_before_fix.json`、`backup_复赛报告_before_fix.html`、`backup_复赛报告_before_fix.docx`、
`backup_parse_settlement_before_fix.py`、`backup_report_facts_before_fix.py`（均 `cp -p` 保留原时间戳）。
回滚：把这 5 个文件按原名拷回即可。

## 3. 修复前后对照

| 项 | 修复前（17:35 版 facts） | 修复后 |
|---|---|---|
| `official.score_days` | **None**（反推失败） | **18** |
| `official.table` | 【1104】 | 【1104】 |
| 我方总分 / 名次 / 入榜 | 95.521875 / 7 / 282 | 同（本就对） |
| `endgame.left` | **−1** | **2** |
| `endgame.controllable_days` | **16** | **1** |
| `endgame.total_days / scored` | 17 / 18（自相矛盾） | 20 / 18 |
| `endgame.daily_max_to_line8` | **+6.5522** | **−0.1978**（负号 ⇒ 与正文「不可达」叙述重新吻合） |
| `endgame.ratio_to_pit` | **+5.833** | **−0.1761**（负） |
| `endgame.valid_ok` | **False**（假警报） | **True** |
| `endgame.our_valid_days` | **None** | 18 |
| 资格线 `min_valid_days_final` | 14（按 17 算） | **16**（按 20 算） |
| 正文 5 处 endgame 活键 | 渲染「（无数据）」 | 渲染真实值 |

顺带修好的：`verify_scoring_rules.py` 从「资格线 17 天 × 80% ⇒ ≥14 天；表内 None 天、余 0 天」变成「20 天 × 80% ⇒ ≥16 天；表内 18 天、余 2 天」。

## 4. 验证结果（全部可复现）

| 验证 | 结果 |
|---|---|
| `python3 -m py_compile` 三个脚本 | OK |
| 反推回归：【1102】/【1103】/【1104】 | **16 / 17 / 18** ✓（旧表不受影响） |
| `report_facts.py --check` | **「facts.json 与现算一致」** ✓ |
| `verify_scoring_rules.py`（【1104】） | 405 队总分误差 5.68e-14、12 权重反解偏差 1.33e-15、282 队名次 0 不符 ✓ |
| `test_report_facts.py` | **5 项红 → 2 项红**；剩下 2 项是 git log 已登记的常驻红（`settle_of(11/2)` 应为 None、换月日集合应为空），A/B 都红、与本次改动无关 |
| `test_fill_series.py` / `test_shadow_hook.py` | **ALL PASS** ✓ |
| `parse_settlement.py --selfscore` | n=18、MAE 2.3022、RMSE 3.2866、改进率 +2.79%、累计 +2.4608% ✓ |
| `build_report.py` 交付物体检 | **rc=0**：事实源一致、171 张表 6259 单元格逐字一致、25 张图内嵌且字节与源一致、外链 0、无标记残留 |
| html 首段 | 「最新一份官方表是《【1104】…》（2026-11-04 落地，覆盖 **18 个记分日** × 405 队）。我方 综合分 **95.5219 第 7 / 282**、累计 MAE **2.3022 第 64**」 ✓ |
| html / docx 残留 | 「（无数据）」**0 处**；剥掉 `<pre>/<code>` 后 `{{` 残留 **0**；docx `word/media` 25 / `drawing` 25 ✓ |

## 5. 遗留（未授权、未动，必须知道）

**重建让活键口径追上了【1104】，但正文写死数字没动 ⇒ 同一份文档内部的矛盾反而更醒目**（这是问题 2 的必然结果，不是本次引入的新错）。重建后 html 实测：

| 写死内容 | 出现次数 | 与活键渲染值 |
|---|---|---|
| 「17 个记分日」 | **17** | 活键渲「18 个记分日」16 次 |
| 「第 9」 | **53** | 活键渲「第 7」、总分 95.5219（13 次） |
| 「96.7364 / 95.5960 / 95.3083」 | 各 3 | 现 #1/#2/#3 = 97.2545 / 96.3504 / 96.1688 |
| 「24.2000」「0.7287」 | 4 / 3 | 18 天 Σ误差 41.44、预算 41.04 |
| 「收官」 | 15 | 11/4、11/5 照交，官方从未宣布关窗 |
| 「11/02 的 7.35 是全期最大单日误差」「最好收益 +0.763%」 | 各 1 | **事实错**：11/04 是 8.73 / +0.867% |
| §3.0「17 × 80% = 13.6 ⇒ ≥14 天」 | 3 | facts 现算 16 天（20×80%） |

另：4 张孤儿图（`anchor_state` / `causal_1028` / `change_gates` / `daily_loop`）仍未嵌入产物（问题 3 未授权）。

⇒ **现在这份产物的「事实源口径」是对的，但「叙述口径」仍是旧的，不能直接当终稿交。** 11/15 23:59 前仍需你拍板问题 2（建议按审计报告的「叙述类加留痕横幅 / 活键句改全活键」分两类处理，别逐句手改）。

## 6. 复现命令

```bash
python3 scripts/report_facts.py --check       # 应报「一致」
python3 scripts/verify_scoring_rules.py       # 20 天 / 18 表内 / 0 误差
python3 scripts/test_report_facts.py          # 只剩 2 项已登记常驻红
python3 scripts/build_report.py               # 重建（需重跑时）
```
