# 附录 A  数据、代码与复现材料

本附录补充正文未展开的数据字典、提示词与上下文、公式、参数变更、台账、代码索引和复现方法。完整源代码随《初赛代码.py》与《其他支撑材料.zip》提交；本附录提供完整索引与运行入口。赛题提供的数据不在报告内重复，统一放入 DataPack。

## A.1 数据源与数据字典

### A.1.1 数据来源、采集方式与授权状态

表 A-1 逐来源列出用途、采集时间与授权状态。“待核实”表示使用条款或再分发许可尚未逐项确认，本文不将其表述为已获授权。

TABLE 表 A-1  数据来源、采集方式与授权状态 [14,22,30,20,14]
| 来源 | 用途 | 采集方式与时间 | 授权或许可状态 | 是否随包分发 |
|---|---|---|---|---|
| Yahoo Finance chart API | Brent/WTI 日线与小时线 | 2026-09 起历史抓取，2026-10-10 起每日增量 | 公开行情接口；使用条款待核实 | 是（OHLC 原始值） |
| CNBC 公开行情端点 | 第二价源交叉核对 | 2026-10 起每日 | 公开端点；使用条款待核实 | 是 |
| EIA Open Data / dnav | Brent 现货、WPSR 周度库存 | 2026-09–10 起 | 美国政府公开数据 | 是 |
| CBOE | VIX 日线（宏观旁证） | 2026-10 起 | 公开下载；使用条款待核实 | 是 |
| ICE Futures Daily Market Report | 官方结算价口径校验 | 2026-10-09 起人工取得 | 仅供内部校验 | 否（仅派生对账表） |
| 新闻 RSS（7 源） | 事件层输入（只登记） | 2026-10-04 起每日 | 版权归发布者；仅存标题和摘要 | 是（标题/摘要） |
| GDELT DOC 2.0 | 关注度与情绪（影子层） | 2026-10 起 | 公开数据集；使用条款待核实 | 是（聚合数） |
| Wikipedia pageviews API | 关注度替代通道（影子层） | 2026-10 起 | 公开统计接口；使用条款待核实 | 是（聚合数） |
| 官方逐轮结算表 | 指标核对与评分复现 | 赛中每日 | 赛事材料；仅用于核对和复盘 | 否（当前共 22 份） |

### A.1.2 数据包结构与文件说明

TABLE 表 A-2  DataPack 主要文件与复现用途 [28,28,9,35]
| 文件（data/final_data/ 下） | 用途 | 数据行 | 字段或结构 |
|---|---|---|---|
| raw/BZ_F_daily_max.csv | Brent 近月连续日线 | 4799 | Date,Open,High,Low,Close |
| raw/CL_F_daily_max.csv | WTI 连续日线 | 6573 | Date,Open,High,Low,Close |
| raw/brent_daily_cnbc.csv | CNBC 第二价源日线 | 515 | Date,Open,High,Low,Close,Volume |
| raw/bz_intraday_1h.csv | 布伦特小时线 | 1421 | ts_utc,close |
| raw/bz_hourly_manual.csv | 人工下载并归一化的小时线 | 11325 | ts_utc,close |
| raw/eia_brent_daily.csv | EIA Brent 现货序列 | 9097 | Date,Price |
| raw/eia_official_spot_daily.csv | EIA 官方现货序列 | 10219 | Date,RWTC,RBRTE |
| raw/eia_wpsr_weekly_stocks.csv | WPSR 周度库存 | 2296 | 日期与库存分项 |
| raw/cboe_vix_daily.csv | VIX 日线 | 9285 | DATE,OPEN,HIGH,LOW,CLOSE |
| raw/ice/settle_long.csv | ICE 结算长表 | 1327 | date,contract,expiry,open,high,low,close,settle,... |
| raw/ice/front.csv | ICE 近月结算对账 | 9 | date,front_contract,front_settle,change,total_volume |
| raw/ice/curve_features.csv | 期限结构特征 | 9 | date,front_contract,front_settle,c2_contract,c2_settle,... |
| raw/gdelt_oil_daily.csv | GDELT 聚合关注度与情绪 | 33 | date,theme,vol_raw,tone |
| raw/wiki_pageviews_daily.csv | 维基百科关注度 | 2475 | 日期与主题列 |
| submissions_log.csv | 提交与实交台账 | 138 | run_at,anchor_date,pred_price,position,sub_price,sub_pos,... |
| anchor_log.csv | 锚点抓取与仲裁台账 | 156 | date,used,used_source,flag,cap_mult,... |
| event_log.csv | 事件影子调用台账 | 55 | date,event_score,prompt_sha16,raw_sha16,... |
| shadow_variants.csv | 九档配置逐日影子台账 | 20 | F/S1–S8 的价格、仓位和方向标签 |
| runs/<日期>/submission.json | 每日卡面、参数与信号原语 | — | row,cfg,primitives |
| news/<北京日>.json | 每日新闻输入 | — | items,feeds,window_hours |
| events/<北京日>/events.json | 事件卡片与原始响应摘要 | — | events,dropped,prompt_sha16 |
| measured.json | 冻结参数唯一入口 | — | JSON 配置 |

DataPack 解压后的核心目录为 `data/ori_data/`、`data/final_data/` 和 `data/data_dictionary/`。逐文件的来源、采集时间、许可、分发范围、行数和日期范围见 `data_dictionary/files.csv`。

### A.1.3 数据质量与已知缺口

Brent 主序列共 4799 个交易日，覆盖 2007-07-30 至 2026-11-06。原始缺口、重复、换月、来源冲突和 OHLC 不自洽记录均原样保留，不通过插值或回填改写历史行情。回放只使用决策时点已经可用的数据。

### A.1.4 完备字段字典

表 A-3 至表 A-6 给出四类台账的关键字段。完整字段表、主数据表头和 JSON 结构见 DataPack 的 `data_dictionary/fields.md`；字段名与实际文件逐字一致。

TABLE 表 A-3  提交台账字段（data/final_data/submissions_log.csv） [18,30,30,22]
| 字段 | 含义 | 单位或取值 | 写入或来源 |
|---|---|---|---|
| run_at | 本次流水线运行时刻 | ISO 8601 文本 | daily.py |
| anchor_date | 锚点所属交易日 | YYYY-MM-DD | daily.py |
| anchor | 采用锚点价 | 美元/桶 | anchor.py |
| anchor_src | 锚点来源通道 | 来源标签 | anchor.py |
| flag | 锚点状态码 | OK/REVIEW/STALE/BLOCK | anchor.py |
| pred_price | 卡面预测价 | 美元/桶 | daily.py |
| chg_pct | 预测价相对锚点的偏离 | 带符号比例 | daily.py |
| label | 派生方向标签 | −1/0/+1；±1% 归平 | daily.py |
| position | 模型目标仓位 | 带符号比例 | daily.py + w_fix |
| cap_mult | 降级敞口乘数 | 1.0 或 0.5 | 状态机 |
| profile | 参数档 | price/aggr | daily.py |
| signal | 标准化动量 s | 无量纲 | pitlib.py |
| sigma | EWMA 日波动估计 | 比例 | pitlib.py |
| review_pass | 提交前复核是否通过 | True/False | daily.py |
| note | 降级或人工说明 | 文本 | daily.py |
| model_position | 仓位链原始输出 | 带符号比例 | daily.py |
| sub_price | 实际提交价 | 美元/桶 | 人工登记 |
| sub_pos | 实际提交仓位 | 带符号比例 | 人工登记 |
| sub_src | 实际提交来源 | model/manual_same/manual_changed | 人工登记 |
| changed | 提交值是否偏离卡面 | 0/1 | 人工登记 |
| sub_src_legacy | 旧版来源列 | 文本 | 历史迁移 |
| beijing_day | 提交日（北京日） | YYYY-MM-DD | daily.py |
| anchor_lag_td | 锚点滞后 | 交易日数 | daily.py |

TABLE 表 A-4  锚点台账字段（data/final_data/anchor_log.csv） [18,30,30,22]
| 字段 | 含义 | 单位或取值 | 写入或来源 |
|---|---|---|---|
| date | 记录日期 | YYYY-MM-DD | anchor.py |
| used | 采用锚点价 | 美元/桶 | anchor.py |
| used_source | 采用来源 | 来源标签 | anchor.py |
| fut_yahoo_q1 | Yahoo query1 期货价格 | 美元/桶 | anchor.py |
| fut_yahoo_q2 | Yahoo query2 期货价格 | 美元/桶 | anchor.py |
| cash_eia | EIA 现货价旁证 | 美元/桶 | anchor.py |
| flag | 状态码 | OK/REVIEW/MANUAL | anchor.py |
| cash_ret_gap | 期货与现货一日收益差 | 比例 | anchor.py |
| cap_mult | 当日敞口乘数 | 1.0 或 0.5 | 状态机 |
| note | 备注 | 文本 | anchor.py |
| logged_at | 写入时刻 | ISO 8601 文本 | srclib.py |

TABLE 表 A-5  事件台账字段（data/final_data/event_log.csv） [18,30,30,22]
| 字段 | 含义 | 单位或取值 | 写入或来源 |
|---|---|---|---|
| date | 北京日 | YYYY-MM-DD | event_agent.py |
| run_at_utc | 调用时刻 | UTC ISO 8601 | event_agent.py |
| model | 语言模型标识 | 文本 | event_agent.py |
| n_news_in | 输入新闻条数 | 整数 | event_agent.py |
| n_events_out | 输出事件条数 | 整数 | event_agent.py |
| event_score | 事件影子分 | 带符号小数 | event_agent.py |
| top_event | 影响最大的事件 | 文本 | event_agent.py |
| prompt_sha16 | 提示词哈希前 16 位 | hex | event_agent.py |
| raw_sha16 | 原始响应哈希前 16 位 | hex | event_agent.py |
| tokens_total | 本次消耗 token 数 | 整数 | event_agent.py |
| http_status | 接口状态码 | 整数 | event_agent.py |
| note | 备注 | 文本 | event_agent.py |

TABLE 表 A-6  影子队列字段（data/final_data/shadow_variants.csv） [18,30,30,22]
| 字段 | 含义 | 单位或取值 | 写入或来源 |
|---|---|---|---|
| run_at | 写入时刻 | ISO 8601 文本 | shadow_track.py |
| sub_date | 提交日（北京日） | YYYY-MM-DD | shadow_track.py |
| anchor_date | 锚点交易日 | YYYY-MM-DD | shadow_track.py |
| anchor | 锚点价 | 美元/桶 | shadow_track.py |
| a | 电子盘跳变 | 带符号比例 | shadow_track.py |
| asian | 电子盘窗口价 | 美元/桶 | shadow_track.py |
| card_pred | 卡面预测价 | 美元/桶 | 每日卡片 |
| card_pos | 卡面仓位 | 带符号比例 | 每日卡片 |
| F_pred/F_pos/F_lab | 在用档 F 的价格、仓位、标签 | 美元/桶；比例；−1/0/+1 | shadow_track.py |
| S1–S8_* | 八个影子候选的逐日价格、仓位、标签 | 同上 | shadow_track.py |

## A.2 提示词、上下文与 Agent 配置

### A.2.1 事件标注系统提示词

```text
你是原油市场的**事件标注员**，为量化策略标注突发新闻。规则（违反即作废）：
1. 只依据我给你的新闻条目，**禁止使用你自己的记忆或推测填补事实**；不确定就 direction=0 且 confidence≤0.3。
2. **不预测价格数值、不给目标价、不建议仓位**。你只标注事件的定性影响。
3. 同一事件被多家媒体转载 → **合并成一条**，source_ids 里列出所有条目 id。
4. direction 指对**次日布伦特结算价**的影响方向：+1 利多 / −1 利空 / 0 中性或不明。
5. strength=该事件对价格的量级影响（0 无关痛痒 ~ 1 单日可移动数个百分点）；confidence=你对这条标注本身的把握（转述不清、标题党、单一小报 → 压低）。
6. horizon_hours=影响预计持续的时长（突发地缘常 <24，OPEC 决定/库存趋势 >24）。
7. 每个事件必须给 evidence_quote：从输入条目标题/摘要里**逐字摘一小段**（≤40 字），摘不出来就不要输出这个事件。
8. 只输出一个 JSON 对象，不要解释、不要 Markdown 代码块。
输出结构：
{"events":[{"event":"一句话事实","category":"供给|库存|需求|地缘|政策|宏观|其他","direction":1,"strength":0.4,"confidence":0.6,"horizon_hours":24,"source_ids":["..."],"evidence_quote":"..."}]}
```

完整调用样本、原始响应与当次新闻上下文随其他支撑材料一同提交，位于 `prompts/sample_2026-11-06_*`。事件输出只写入影子台账，不进入任何提交价格或仓位。

### A.2.2 上下文构造与 Agent 职责

上下文每日按固定模板重建：决策时点、锚点与最近六根价格、过去约 36 小时最多 60 条新闻。输出侧检查新闻编号、证据摘录和事件类别；不合法的输出被丢弃或归入“其他”。

TABLE 表 A-7  Agent 职责与实现边界 [18,30,30,22]
| 角色 | 职责 | 实现体 | 状态 |
|---|---|---|---|
| DataAgent | 锚点采集、仲裁、新鲜度与降级 | anchor.py + fetch_*.py | 在用 |
| FeatureAgent | PIT 特征与防未来信息泄漏 | pitlib.py | 在用 |
| ForecastAgent | 价格预测与电子盘规则 | daily.py | 在用 |
| RiskAgent | 仓位链、同号修正与风险约束 | daily.py | 在用 |
| ReviewAgent | 提交前核查与告警 | daily.py | 部分闭环 |
| SubmitAgent | 打印卡片、人工提交与回填 | daily.py + 人工流程 | 在用 |
| EventAgent | 新闻事件卡片 | event_agent.py | 仅影子 |

## A.3 指标定义与公式

表 A-8 按正文顺序列出全部编号公式。

TABLE 表 A-8  正文公式索引 [8,52,26,14]
| 式号 | 公式（LaTeX 源） | 含义 | 出处 |
|---|---|---|---|
| 1 | pred = anchor \times (1 + k \cdot s \cdot \sigma) | 锚点收缩预测 | 2.3 预测方案 |
| 2 | a = \frac{P_{asia} - anchor}{anchor} | 亚洲电子盘跳变 | 2.3 预测方案 |
| 3 | raw = cap \cdot \tanh(0.5 \cdot s) | 原始仓位 | 2.4 从预测到仓位决策的转换 |
| 4 | \lvert s\rvert < \frac{\operatorname{atanh}(minpos/cap)}{0.5} | 地板死区阈值 | 2.4 从预测到仓位决策的转换 |
| 5 | Z_{ij} = 60 + 40 \times \frac{\max(Y_{\cdot j}) - Y_{ij}}{\max(Y_{\cdot j}) - \min(Y_{\cdot j})} | 官方 Z 分 | 3.1 实验设置与评价口径 |
| 6 | S_i = \sum_{j=1}^{12} W_j \cdot Z_{ij} | 官方总分 | 3.1 实验设置与评价口径 |
| 7 | r_t = w_t \times \left(\frac{S_t}{A_t} - 1\right) | 策略日收益 | 3.1 实验设置与评价口径 |

## A.4 参数冻结与变更记录

表 A-9 汇总会改变提交数值或仓位评价口径的调整。工程修复、异常处置和同日撤回的候选均单独说明。10月19日以后，生产参数冻结至收官。

TABLE 表 A-9  参数变更与冻结记录 [12,20,32,36]
| 日期 | 对象 | 变更 | 依据与状态 |
|---|---|---|---|
| 10/12 | 跳涨满档 | 20% → 35% | 历史跳涨延续证据；当日人工改价一次，留痕 |
| 10/13 | 常规日价格候选 | 贴锚候选 B 实现后同日撤回 | 483 天配对复检劣于在用规则；降为影子 S4 |
| 10/15 | 仓位档 | cap 0.10→0.40；迟滞关闭；地板 0.02→0.08 | 团队授权，未达到影子晋升门槛；保留回滚 |
| 10/15 | 跳涨满档 | 0.35 → 0.40 | 避免跳涨日仓位低于常规日 |
| 10/16 | 地板 | 0.08 → 0.10 | 加注后地板偏低；0.12 当日试算后自行退回 |
| 10/19 | 冻结 | 地板保持 0.10；日常敞口不抬高；S7 重定义为 20% | 数值零改动；此后冻结至收官 |

## A.5 提交台账、影子台账与每日完整记录

TABLE 表 A-10  核心台账索引 [24,12,30,34]
| 文件 | 数据行 | 位置 | 说明 |
|---|---|---|---|
| submissions_log.csv | 138 | DataPack 原文件 | 逐行可追溯 |
| anchor_log.csv | 156 | DataPack 原文件 | 逐行可追溯 |
| event_log.csv | 55 | DataPack 原文件 | 逐行可追溯 |
| shadow_variants.csv | 20 | DataPack 原文件 | 逐行可追溯 |

逐日提交与结算记录见正文表 3-9；每日反馈与问题诊断见正文表 4-1；代表性调整案例见正文表 4-2。本节不重复这些表，避免同一版本数字出现两处。

## A.6 代码索引、运行说明与复现命令

完整代码随 `初赛代码.py` 和 `其他支撑材料.zip/scripts/` 提交。表 A-11 是本报告所用脚本的完整索引，路径均为包内相对路径。

TABLE 表 A-11  脚本完整索引 [28,18,42,20]
| 文件 | 类别 | 用途 | 主要输出 |
|---|---|---|---|
| scripts/anchor.py | 生产链 | 锚点获取、仲裁与兜底提交预案 | 锚点仲裁与状态码 |
| scripts/daily.py | 生产链 | 每日卡面、预测、仓位与台账流水线 | 每日卡面、预测、仓位与台账 |
| scripts/daily_run.sh | 生产链 | 每日确定性流水线、日志与门禁 |  |
| scripts/pitlib.py | 生产链 | PIT 数据层 —— DataAgent + FeatureAgent 的初赛形态（stdlib only）。 | PIT 特征与回放样本 |
| scripts/srclib.py | 生产链 | srclib.py —— `data/source_log.md` 那张"已获取"表的**唯一写入口**与**第一个读者**。 | 台账唯一写入口 |
| scripts/asian_check.py | 影子、核对与评分 | 亚洲电子盘跳变检查与影子建议 | 电子盘影子建议 |
| scripts/optimum_check.py | 影子、核对与评分 | 每日"最优两个数"核验器（10月12日正赛首日的教训固化成脚本）。 | 表 3-6、3-8 的配对复检 |
| scripts/parse_settlement.py | 影子、核对与评分 | 自动核对官方《每日结算与指标排名》xlsx 与本地提交台账。 | 表 3-4、3-9、3-10 对账 |
| scripts/report_facts.py | 影子、核对与评分 | 报告的**事实源**（10月22日 P1-1）。 | 正文官方读数与终局算术 |
| scripts/score_sim.py | 影子、核对与评分 | 官方综合表的**名次↔分数复现** + **全场反解** + 下一日记分日的**情景**（三件事，可信度不同）。 | 总分、名次与反解 |
| scripts/shadow_track.py | 影子、核对与评分 | 九档配置逐日影子留痕 | 九档配置逐日配对 |
| scripts/verify_scoring_rules.py | 影子、核对与评分 | 把官方《每日结算与指标排名》的评分函数**逐列重算一遍**。 | 式 5–6 的逐队重算 |
| scripts/fetch_cnbc.py | 数据采集与处理 | 第二价源：CNBC 公开行情端点的 ICE Brent 日线（@LCO.1）入库 + 与 Yahoo 逐日交叉核对。 |  |
| scripts/fetch_eia_bulk.py | 数据采集与处理 | 2026 四川统计建模竞赛 · EIA dnav 官方数据入库（免 API key 通道）。 |  |
| scripts/fetch_news.py | 数据采集与处理 | 原油相关新闻的公开 RSS 抓取（纯 stdlib）→ `data/news/<日期>.json`，供 EventAgent 读。 |  |
| scripts/fetch_yahoo.py | 数据采集与处理 | 2026 四川统计建模竞赛 · Yahoo chart API 期货日线入库。 |  |
| scripts/fill_series_from_ice.py | 数据采集与处理 | fill_series_from_ice.py —— 用 ICE 官方日报补研究主序列里缺失的交易日 bar。 |  |
| scripts/gdelt_pull.py | 数据采集与处理 | GDELT DOC 2.0 历史新闻回填：按主题 × (文章量 timelinevolraw, 平均情绪 toneline/timelinetone)。 |  |
| scripts/ice_web_pull.py | 数据采集与处理 | **免费**抓 ICE 布伦特**主力结算价**（无订阅、无人转发），并对账。 |  |
| scripts/ingest_manual_hourly.py | 数据采集与处理 | 人工下载小时线的归一化入库 |  |
| scripts/parse_ice_report.py | 数据采集与处理 | ICE 官方日报解析与对账 |  |
| scripts/wiki_broad_stats.py | 数据采集与处理 | BROAD attention-index stats vs the 10-page baseline. |  |
| scripts/wiki_pull.py | 数据采集与处理 | C 方案替代新闻源：英文维基按日浏览量 = 全球公众关注度序列（无 GDELT 限流问题）。 |  |
| scripts/wiki_pull_broad.py | 数据采集与处理 | BROAD attention index: pull per-article daily pageviews from MANY Wikipedia language |  |
| scripts/analyze_opponents.py | 证据与研究 | 初赛赛后对手分析。 |  |
| scripts/asian_live_backtest.py | 证据与研究 | 把 M6「电子盘跳变延续」规则放到**多年小时线**上做真正的样本外体检。 | 表 2-8、表 3-5、图 3-5 |
| scripts/asian_window_backtest.py | 证据与研究 | 把电子盘 `a` 从**单点**改成**窗口聚合**——先用 PIT 配对检验判生死。 | 窗口估计器对照 |
| scripts/attention_bootstrap.py | 证据与研究 | 关注度层结论的置信区间与置换检验 |  |
| scripts/backtest_sweep.py | 证据与研究 | 同构窗口回测与参数扫描 | 19 个同构窗口与参数扫描 |
| scripts/event_agent.py | 证据与研究 | EventAgent：把 `fetch_news.py` 抓到的新闻喂给大模型，抽出**结构化事件卡片**。 | 事件提示词、上下文与影子卡片 |
| scripts/event_backtest.py | 证据与研究 | 事件层影子回测 |  |
| scripts/measure_anchor_hours.py | 证据与研究 | 截止时刻与锚点新鲜度实测 |  |
| scripts/measure_eia.py | 证据与研究 | 2026 四川统计建模竞赛 · 核心数据实测（EIA 布伦特日线 + CBOE VIX）。 |  |
| scripts/measure_eia_api.py | 证据与研究 | EIA v2 API 通道实测与本地 dnav 序列交叉校验（第五轮，2026-10-02 拿到 key）。 |  |
| scripts/measure_futures.py | 证据与研究 | 2026 四川统计建模竞赛 · 期货口径复核（BZ=F / CL=F 日收盘）。 |  |
| scripts/measure_futures_long.py | 证据与研究 | 2026 四川统计建模竞赛 · 期货口径 19 年长历史复测（BZ=F 2007→ / CL=F 2000→）。 |  |
| scripts/measure_wpsr.py | 证据与研究 | 2026 四川统计建模竞赛 · WPSR 周度基本面 + 官方现货核对（第三轮实测）。 |  |
| scripts/position_sizing.py | 证据与研究 | position_sizing.py —— 回答"仓位到底该交多大"。结论先写在脸上：**Kelly 在这里不适用**。 | 仓位赔付测算 |
| scripts/scorer.py | 证据与研究 | 18 项官方指标的自建评分器 |  |
| scripts/term_structure.py | 证据与研究 | 从 ICE 结算单长表算**远期曲线特征**，并把官方结算价与本队们的 Yahoo 锚点对账。 |  |
| scripts/tone_bootstrap.py | 证据与研究 | GDELT 平均情绪对次日方向的影子检验 |  |
| scripts/weekend_check.py | 证据与研究 | 周末关注度影子检查 |  |
| scripts/weekend_gap_backtest.py | 证据与研究 | 休市间隙（跨周末/长假）之后第一个记分日，电子盘信息到底可不可信？ |  |
| scripts/academic_blue_theme.py | 报告生成与可复现 | Shared Academic Blue visual system for every report figure. |  |
| scripts/build_appendix_md.py | 报告生成与可复现 | Build the compact report appendix. | 附录源文件 |
| scripts/build_official_report.py | 报告生成与可复现 | 按官方 2026 复赛格式生成报告（当前支持第 1–2 章试读）。 | 正文、附录 DOCX/PDF |
| scripts/crop_figure_vertical_margins.py | 报告生成与可复现 | Crop only verified vertical white margins; never resize or resample content. | 三张终稿图的上下白边裁切 |
| scripts/fix_report_terminology.py | 报告生成与可复现 | Apply the terminology fixes recorded in the report comparison log. | 术语统一 |
| scripts/make_daily_loop.py | 报告生成与可复现 | Fig. 4-1: the daily submission feedback loop in Academic Blue. | 图 4-1 |
| scripts/make_figures.py | 报告生成与可复现 | 为复赛报告生成全部配图 | 图 3-1–3-3 等 |
| scripts/make_flow_figures.py | 报告生成与可复现 | 论文风「全流程」图组 —— SVG 源 + Chrome 无头渲染 PNG。 | 图 1-1、2-2、2-4、4-2 |
| scripts/make_p0_figures.py | 报告生成与可复现 | 图 2-1、2-3 及备用图 | 图 2-1、2-3 及备用图 |
| scripts/make_p1_figures.py | 报告生成与可复现 | 复赛报告 P1 图（不依赖 11月3日新表的稳定图）。 | 图 3-7、3-8 及备用图 |
| scripts/make_review_figures_signal_cartography.py | 报告生成与可复现 | A–F 六张报告图的 Academic Blue 版本。 | 图 3-4–3-6、3-9–3-11 |
| scripts/merge_polished_text.py | 报告生成与可复现 | Merge human-polished prose into the latest report DOCX. | 人工润色文字合并 |
| scripts/sync_docx_to_markdown.py | 报告生成与可复现 | Rebuild report Markdown from the current DOCX while preserving build metadata. | 人工 DOCX 修改回写正文源 |
| scripts/test_arbitrate.py | 回归测试 | `anchor.arbitrate()` / `anchor.witness_last()` 的回归自检（纯离线、不打网络、不写台账）。 |  |
| scripts/test_asian_rule.py | 回归测试 | 电子盘跳变层回归 —— 守初赛那两次**决定级**改动（一次生效、一次当场撤回）。 |  |
| scripts/test_asian_window_backtest.py | 回归测试 | 电子盘 `a` 的**估计器选择**回归（10月22日）。 |  |
| scripts/test_fill_series.py | 回归测试 | `fill_series_from_ice.py` 的回归自检（纯离线、不打网络、不写 data/）。 |  |
| scripts/test_optimum_check.py | 回归测试 | 守 10月12日中午栽过的那一类错——**检验器的零分布**。 |  |
| scripts/test_position_chain.py | 回归测试 | 仓位链接口回归——专门守 10月12日查出来的那个真 bug。 |  |
| scripts/test_report_facts.py | 回归测试 | 报告事实源通道的回归（10月22日 P1-1）。 |  |
| scripts/test_score_sim.py | 回归测试 | 总分与名次复现链回归测试 |  |
| scripts/test_shadow_hook.py | 回归测试 | 守 `daily.py --asian-live` 里的影子记录钩子（任务 #22）。 |  |
| scripts/test_srclib.py | 回归测试 | `srclib.py`（留痕表唯一写入口 + 第一个读者）的回归自检（纯离线、写入只发生在临时目录）。 |  |
| scripts/build_report.py | 旧版管线（备查） | 旧版报告装配管线（仅备查） |  |
| scripts/style_report.py | 旧版管线（备查） | 在 build_report.py 产出 docx **之后**做版式层。 |  |
| scripts/extract_submission_body.py | 其他辅助 | 从完整报告中提取正文送检版 | 正文送检 DOCX |

### A.6.1 环境与入口

复现入口只用 Python 标准库，实测 Python 3.12。出图和报告构建所需的可选依赖见 `其他支撑材料.zip/requirements.txt`。

```bash
python3 初赛代码.py --selftest
python3 初赛代码.py --reproduce
python3 初赛代码.py --metrics
python3 初赛代码.py --tests
```

### A.6.2 正文结果复算

TABLE 表 A-12  主要结果复算命令 [28,42,24]
| 对象 | 命令（仓库或包根运行） | 说明 |
|---|---|---|
| 官方逐日指标 | python3 scripts/parse_settlement.py --selfscore | 对账并复算逐日指标 |
| 贴锚 483 天配对 | python3 scripts/optimum_check.py --replay --pit | PIT 配对复检 |
| 19 个同构窗口 | python3 scripts/backtest_sweep.py --quick | 跨窗口稳定性 |
| 名次与总分 | python3 scripts/score_sim.py --backsolve | 依赖官方结算表 |
| 报告事实源 | python3 scripts/report_facts.py --check | 正文关键数字核对 |
| 图表重建 | python3 scripts/make_figures.py | 可选依赖；终稿 PNG 已随报告保存 |

冷启动不要求重新抓取网络数据，也不要求逐日主观判断完全重放。可复现部分为模型、规则、台账和评分链；人工改价及人工确认的时点由 `submissions_log.csv` 的 `sub_src`、`changed` 和备注列保留。

## A.7 术语和符号

TABLE 表 A-13  统一术语与符号 [34,52]
| 术语 | 含义 |
|---|---|
| 行情结算价代理（anchor） | 作为 T 日出卡锚点的期货价格代理 |
| 官方日结算价（ICE settle） | ICE 官方日报给出的结算价 |
| 方向准确率（Accuracy） | 三分类方向标签的准确率 |
| 综合排名 | 官方综合排名的名次 |
| 累计收益率指标名次 | 累计收益率一项的名次 |
| 照抄锚点基准 | 价格取锚点、仓位取零的基线 |
| k=0 锚点预测 | 日频动量项系数为零的价格预测 |
| 恒报平方向基线 | 所有日期均预测平方向的基线 |
| 人工改价（偏离卡面） | 实际提交价不同于当日卡面预测价 |
| 人工处置 | 按状态机或人工流程执行的操作 |
| 人工干预净贡献 | 人工动作相对照抄卡面的配对差异 |
| 当日策略收益率 | 当日仓位乘以市场日收益率 |
| 影子晋升门槛 | 影子候选进入生产前需满足的预注册判据 |
| 信号四关判据 | 候选信号进入模型层前通过的四项检验 |
| F + S1–S8 | 一个在用档加八个影子候选，合计九档配置 |

“方向正确”“方向错误”“综合排名”“累计收益率指标名次”等表述均按上表固定含义使用。配对复检、配对检验和配对打分在正文中按具体动作区分，不作同义替换。

## A.8 知网查重报告

FIGURE 图 A-1  知网查重简洁报告第 1 页（总文字复制比 0%） | docs/报告/查重与AIGC/报告插图/A-8-01.png

FIGURE 图 A-2  知网查重简洁报告第 2 页 | docs/报告/查重与AIGC/报告插图/A-8-02.png

## A.9 AIGC 检测报告

FIGURE 图 A-3  AIGC 检测简洁报告第 1 页（AI 特征值 10.5%） | docs/报告/查重与AIGC/报告插图/A-9-01.png

FIGURE 图 A-4  AIGC 检测简洁报告第 2 页 | docs/报告/查重与AIGC/报告插图/A-9-02.png

FIGURE 图 A-5  AIGC 检测简洁报告第 3 页 | docs/报告/查重与AIGC/报告插图/A-9-03.png

FIGURE 图 A-6  AIGC 检测简洁报告第 4 页 | docs/报告/查重与AIGC/报告插图/A-9-04.png

FIGURE 图 A-7  AIGC 检测简洁报告第 5 页 | docs/报告/查重与AIGC/报告插图/A-9-05.png

FIGURE 图 A-8  AIGC 检测简洁报告第 6 页 | docs/报告/查重与AIGC/报告插图/A-9-06.png

FIGURE 图 A-9  AIGC 检测简洁报告第 7 页 | docs/报告/查重与AIGC/报告插图/A-9-07.png

FIGURE 图 A-10  AIGC 检测简洁报告第 8 页 | docs/报告/查重与AIGC/报告插图/A-9-08.png

FIGURE 图 A-11  AIGC 检测简洁报告第 9 页 | docs/报告/查重与AIGC/报告插图/A-9-09.png

FIGURE 图 A-12  AIGC 检测简洁报告第 10 页 | docs/报告/查重与AIGC/报告插图/A-9-10.png

FIGURE 图 A-13  AIGC 检测简洁报告第 11 页 | docs/报告/查重与AIGC/报告插图/A-9-11.png

