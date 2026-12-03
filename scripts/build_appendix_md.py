#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build the compact report appendix.

The appendix contains the reviewable data dictionary, prompt/context, formulas,
frozen parameters, ledger index, code index and reproducibility instructions.
Complete source files are delivered separately in 初赛代码.py and
其他支撑材料.zip; they are intentionally not duplicated in the Word report.
"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "报告" / "正文源" / "A-附录.md"


LEDGER_FIELDS = {
    "submissions_log.csv": [
        ("run_at", "本次流水线运行时刻", "ISO 8601 文本", "daily.py"),
        ("anchor_date", "锚点所属交易日", "YYYY-MM-DD", "daily.py"),
        ("anchor", "采用锚点价", "美元/桶", "anchor.py"),
        ("anchor_src", "锚点来源通道", "来源标签", "anchor.py"),
        ("flag", "锚点状态码", "OK/REVIEW/STALE/BLOCK", "anchor.py"),
        ("pred_price", "卡面预测价", "美元/桶", "daily.py"),
        ("chg_pct", "预测价相对锚点的偏离", "带符号比例", "daily.py"),
        ("label", "派生方向标签", "−1/0/+1；±1% 归平", "daily.py"),
        ("position", "模型目标仓位", "带符号比例", "daily.py + w_fix"),
        ("cap_mult", "降级敞口乘数", "1.0 或 0.5", "状态机"),
        ("profile", "参数档", "price/aggr", "daily.py"),
        ("signal", "标准化动量 s", "无量纲", "pitlib.py"),
        ("sigma", "EWMA 日波动估计", "比例", "pitlib.py"),
        ("review_pass", "提交前复核是否通过", "True/False", "daily.py"),
        ("note", "降级或人工说明", "文本", "daily.py"),
        ("model_position", "仓位链原始输出", "带符号比例", "daily.py"),
        ("sub_price", "实际提交价", "美元/桶", "人工登记"),
        ("sub_pos", "实际提交仓位", "带符号比例", "人工登记"),
        ("sub_src", "实际提交来源", "model/manual_same/manual_changed", "人工登记"),
        ("changed", "提交值是否偏离卡面", "0/1", "人工登记"),
        ("sub_src_legacy", "旧版来源列", "文本", "历史迁移"),
        ("beijing_day", "提交日（北京日）", "YYYY-MM-DD", "daily.py"),
        ("anchor_lag_td", "锚点滞后", "交易日数", "daily.py"),
    ],
    "anchor_log.csv": [
        ("date", "记录日期", "YYYY-MM-DD", "anchor.py"),
        ("used", "采用锚点价", "美元/桶", "anchor.py"),
        ("used_source", "采用来源", "来源标签", "anchor.py"),
        ("fut_yahoo_q1", "Yahoo query1 期货价格", "美元/桶", "anchor.py"),
        ("fut_yahoo_q2", "Yahoo query2 期货价格", "美元/桶", "anchor.py"),
        ("cash_eia", "EIA 现货价旁证", "美元/桶", "anchor.py"),
        ("flag", "状态码", "OK/REVIEW/MANUAL", "anchor.py"),
        ("cash_ret_gap", "期货与现货一日收益差", "比例", "anchor.py"),
        ("cap_mult", "当日敞口乘数", "1.0 或 0.5", "状态机"),
        ("note", "备注", "文本", "anchor.py"),
        ("logged_at", "写入时刻", "ISO 8601 文本", "srclib.py"),
    ],
    "event_log.csv": [
        ("date", "北京日", "YYYY-MM-DD", "event_agent.py"),
        ("run_at_utc", "调用时刻", "UTC ISO 8601", "event_agent.py"),
        ("model", "语言模型标识", "文本", "event_agent.py"),
        ("n_news_in", "输入新闻条数", "整数", "event_agent.py"),
        ("n_events_out", "输出事件条数", "整数", "event_agent.py"),
        ("event_score", "事件影子分", "带符号小数", "event_agent.py"),
        ("top_event", "影响最大的事件", "文本", "event_agent.py"),
        ("prompt_sha16", "提示词哈希前 16 位", "hex", "event_agent.py"),
        ("raw_sha16", "原始响应哈希前 16 位", "hex", "event_agent.py"),
        ("tokens_total", "本次消耗 token 数", "整数", "event_agent.py"),
        ("http_status", "接口状态码", "整数", "event_agent.py"),
        ("note", "备注", "文本", "event_agent.py"),
    ],
    "shadow_variants.csv": [
        ("run_at", "写入时刻", "ISO 8601 文本", "shadow_track.py"),
        ("sub_date", "提交日（北京日）", "YYYY-MM-DD", "shadow_track.py"),
        ("anchor_date", "锚点交易日", "YYYY-MM-DD", "shadow_track.py"),
        ("anchor", "锚点价", "美元/桶", "shadow_track.py"),
        ("a", "电子盘跳变", "带符号比例", "shadow_track.py"),
        ("asian", "电子盘窗口价", "美元/桶", "shadow_track.py"),
        ("card_pred", "卡面预测价", "美元/桶", "每日卡片"),
        ("card_pos", "卡面仓位", "带符号比例", "每日卡片"),
        ("F_pred/F_pos/F_lab", "在用档 F 的价格、仓位、标签", "美元/桶；比例；−1/0/+1", "shadow_track.py"),
        ("S1–S8_*", "八个影子候选的逐日价格、仓位、标签", "同上", "shadow_track.py"),
    ],
}


SCRIPT_OUTPUTS = {
    "anchor.py": "锚点仲裁与状态码",
    "daily.py": "每日卡面、预测、仓位与台账",
    "pitlib.py": "PIT 特征与回放样本",
    "srclib.py": "台账唯一写入口",
    "asian_check.py": "电子盘影子建议",
    "shadow_track.py": "九档配置逐日配对",
    "optimum_check.py": "表 3-6、3-8 的配对复检",
    "parse_settlement.py": "表 3-4、3-9、3-10 对账",
    "report_facts.py": "正文官方读数与终局算术",
    "score_sim.py": "总分、名次与反解",
    "verify_scoring_rules.py": "式 5–6 的逐队重算",
    "backtest_sweep.py": "19 个同构窗口与参数扫描",
    "asian_live_backtest.py": "表 2-8、表 3-5、图 3-5",
    "asian_window_backtest.py": "窗口估计器对照",
    "position_sizing.py": "仓位赔付测算",
    "event_agent.py": "事件提示词、上下文与影子卡片",
    "build_official_report.py": "正文、附录 DOCX/PDF",
    "build_appendix_md.py": "附录源文件",
    "make_figures.py": "图 3-1–3-3 等",
    "make_p0_figures.py": "图 2-1、2-3 及备用图",
    "make_p1_figures.py": "图 3-7、3-8 及备用图",
    "make_review_figures_signal_cartography.py": "图 3-4–3-6、3-9–3-11",
    "make_flow_figures.py": "图 1-1、2-2、2-4、4-2",
    "make_daily_loop.py": "图 4-1",
    "crop_figure_vertical_margins.py": "三张终稿图的上下白边裁切",
    "sync_docx_to_markdown.py": "人工 DOCX 修改回写正文源",
    "merge_polished_text.py": "人工润色文字合并",
    "fix_report_terminology.py": "术语统一",
    "extract_submission_body.py": "正文送检 DOCX",
}

PURPOSE_OVERRIDES = {
    "anchor.py": "锚点获取、仲裁与兜底提交预案",
    "daily.py": "每日卡面、预测、仓位与台账流水线",
    "asian_check.py": "亚洲电子盘跳变检查与影子建议",
    "shadow_track.py": "九档配置逐日影子留痕",
    "attention_bootstrap.py": "关注度层结论的置信区间与置换检验",
    "backtest_sweep.py": "同构窗口回测与参数扫描",
    "event_backtest.py": "事件层影子回测",
    "measure_anchor_hours.py": "截止时刻与锚点新鲜度实测",
    "scorer.py": "18 项官方指标的自建评分器",
    "weekend_check.py": "周末关注度影子检查",
    "test_score_sim.py": "总分与名次复现链回归测试",
    "extract_submission_body.py": "从完整报告中提取正文送检版",
    "tone_bootstrap.py": "GDELT 平均情绪对次日方向的影子检验",
    "make_figures.py": "为复赛报告生成全部配图",
    "build_report.py": "旧版报告装配管线（仅备查）",
    "daily_run.sh": "每日确定性流水线、日志与门禁",
    "ingest_manual_hourly.py": "人工下载小时线的归一化入库",
    "parse_ice_report.py": "ICE 官方日报解析与对账",
    "make_p0_figures.py": "图 2-1、2-3 及备用图",
}


CATEGORIES = [
    ("生产链", {
        "anchor.py", "daily.py", "pitlib.py", "srclib.py", "daily_run.sh",
    }),
    ("影子、核对与评分", {
        "asian_check.py", "shadow_track.py", "optimum_check.py",
        "parse_settlement.py", "report_facts.py", "score_sim.py",
        "verify_scoring_rules.py",
    }),
    ("数据采集与处理", {
        "fetch_yahoo.py", "fetch_cnbc.py", "fetch_eia_bulk.py", "fetch_news.py",
        "ice_web_pull.py", "parse_ice_report.py", "fill_series_from_ice.py",
        "ingest_manual_hourly.py", "gdelt_pull.py", "wiki_pull.py",
        "wiki_pull_broad.py", "wiki_broad_stats.py",
    }),
    ("证据与研究", {
        "asian_live_backtest.py", "asian_window_backtest.py",
        "backtest_sweep.py", "position_sizing.py", "event_agent.py",
        "event_backtest.py", "attention_bootstrap.py", "tone_bootstrap.py",
        "weekend_check.py", "weekend_gap_backtest.py",
        "measure_anchor_hours.py", "measure_eia.py", "measure_eia_api.py",
        "measure_futures.py", "measure_futures_long.py", "measure_wpsr.py",
        "term_structure.py", "analyze_opponents.py", "scorer.py",
    }),
    ("报告生成与可复现", {
        "build_appendix_md.py", "build_official_report.py",
        "academic_blue_theme.py", "make_figures.py", "make_p0_figures.py",
        "make_p1_figures.py", "make_review_figures_signal_cartography.py",
        "make_flow_figures.py", "make_daily_loop.py",
        "crop_figure_vertical_margins.py", "sync_docx_to_markdown.py",
        "merge_polished_text.py", "fix_report_terminology.py",
    }),
    ("回归测试", {
        "test_arbitrate.py", "test_asian_rule.py",
        "test_asian_window_backtest.py", "test_fill_series.py",
        "test_optimum_check.py", "test_position_chain.py",
        "test_report_facts.py", "test_score_sim.py",
        "test_shadow_hook.py", "test_srclib.py",
    }),
    ("旧版管线（备查）", {"build_report.py", "style_report.py"}),
]


TERMS = [
    ("行情结算价代理（anchor）", "作为 T 日出卡锚点的期货价格代理"),
    ("官方日结算价（ICE settle）", "ICE 官方日报给出的结算价"),
    ("方向准确率（Accuracy）", "三分类方向标签的准确率"),
    ("综合排名", "官方综合排名的名次"),
    ("累计收益率指标名次", "累计收益率一项的名次"),
    ("照抄锚点基准", "价格取锚点、仓位取零的基线"),
    ("k=0 锚点预测", "日频动量项系数为零的价格预测"),
    ("恒报平方向基线", "所有日期均预测平方向的基线"),
    ("人工改价（偏离卡面）", "实际提交价不同于当日卡面预测价"),
    ("人工处置", "按状态机或人工流程执行的操作"),
    ("人工干预净贡献", "人工动作相对照抄卡面的配对差异"),
    ("当日策略收益率", "当日仓位乘以市场日收益率"),
    ("影子晋升门槛", "影子候选进入生产前需满足的预注册判据"),
    ("信号四关判据", "候选信号进入模型层前通过的四项检验"),
    ("F + S1–S8", "一个在用档加八个影子候选，合计九档配置"),
]


def csv_rows(path: Path) -> int:
    if not path.exists():
        return 0
    with path.open(encoding="utf-8", errors="ignore", newline="") as fh:
        return max(sum(1 for _ in fh) - 1, 0)


def first_doc_line(path: Path) -> str:
    text = path.read_text(encoding="utf-8", errors="ignore")[:5000]
    match = re.search(r'"""(.*?)"""', text, re.S)
    if match:
        lines = [x.strip() for x in match.group(1).strip().splitlines() if x.strip()]
        value = lines[0] if lines else ""
    else:
        value = ""
    value = re.sub(r"^(?:[\w_]+\.(?:py|sh)[:：])\s*", "", value)
    value = re.sub(r"docs/\d+[^，。；;）)]*", "内部说明", value)
    value = value.replace("用户", "团队").replace("队长", "团队")
    value = value.replace("拍板", "决定").replace("我", "本队")
    return value[:90] or path.name


def official_table_count() -> int:
    d = ROOT / "docs" / "每日结算与指标排名"
    if not d.exists():
        return 0
    return len(list(d.glob("*.xls*")))


def add_table(out: list[str], caption: str, header: list[str], rows: list[tuple]) -> None:
    out.append(f"TABLE {caption}")
    out.append("| " + " | ".join(header) + " |")
    out.append("|" + "---|" * len(header))
    for row in rows:
        out.append("| " + " | ".join(str(v).replace("|", "／") for v in row) + " |")
    out.append("")


def build_md() -> tuple[Path, int, int]:
    out: list[str] = []
    append = out.append

    append("# 附录 A  数据、代码与复现材料")
    append("")
    append(
        "本附录补充正文未展开的数据字典、提示词与上下文、公式、参数变更、"
        "台账、代码索引和复现方法。完整源代码随《初赛代码.py》与"
        "《其他支撑材料.zip》提交；本附录提供完整索引与运行入口。"
        "赛题提供的数据不在报告内重复，统一放入 DataPack。"
    )
    append("")

    append("## A.1 数据源与数据字典")
    append("")
    append("### A.1.1 数据来源、采集方式与授权状态")
    append("")
    append(
        "表 A-1 逐来源列出用途、采集时间与授权状态。“待核实”表示使用条款"
        "或再分发许可尚未逐项确认，本文不将其表述为已获授权。"
    )
    append("")
    add_table(
        out,
        "表 A-1  数据来源、采集方式与授权状态 [14,22,30,20,14]",
        ["来源", "用途", "采集方式与时间", "授权或许可状态", "是否随包分发"],
        [
            ("Yahoo Finance chart API", "Brent/WTI 日线与小时线",
             "2026-09 起历史抓取，10-10 起每日增量", "公开行情接口；使用条款待核实",
             "是（OHLC 原始值）"),
            ("CNBC 公开行情端点", "第二价源交叉核对", "2026-10 起每日",
             "公开端点；使用条款待核实", "是"),
            ("EIA Open Data / dnav", "Brent 现货、WPSR 周度库存",
             "2026-09–10 起", "美国政府公开数据", "是"),
            ("CBOE", "VIX 日线（宏观旁证）", "2026-10 起",
             "公开下载；使用条款待核实", "是"),
            ("ICE Futures Daily Market Report", "官方结算价口径校验",
             "2026-10-09 起人工取得", "仅供内部校验", "否（仅派生对账表）"),
            ("新闻 RSS（7 源）", "事件层输入（只登记）", "2026-10-04 起每日",
             "版权归发布者；仅存标题和摘要", "是（标题/摘要）"),
            ("GDELT DOC 2.0", "关注度与情绪（影子层）", "2026-10 起",
             "公开数据集；使用条款待核实", "是（聚合数）"),
            ("Wikipedia pageviews API", "关注度替代通道（影子层）", "2026-10 起",
             "公开统计接口；使用条款待核实", "是（聚合数）"),
            ("官方逐轮结算表", "指标核对与评分复现", "赛中每日",
             "赛事材料；仅用于核对和复盘", f"否（当前共 {official_table_count()} 份）"),
        ],
    )

    append("### A.1.2 数据包结构与文件说明")
    append("")
    data_files = [
        ("raw/BZ_F_daily_max.csv", "Brent 近月连续日线", "Date,Open,High,Low,Close"),
        ("raw/CL_F_daily_max.csv", "WTI 连续日线", "Date,Open,High,Low,Close"),
        ("raw/brent_daily_cnbc.csv", "CNBC 第二价源日线", "Date,Open,High,Low,Close,Volume"),
        ("raw/bz_intraday_1h.csv", "布伦特小时线", "ts_utc,close"),
        ("raw/bz_hourly_manual.csv", "人工下载并归一化的小时线", "ts_utc,close"),
        ("raw/eia_brent_daily.csv", "EIA Brent 现货序列", "Date,Price"),
        ("raw/eia_official_spot_daily.csv", "EIA 官方现货序列", "Date,RWTC,RBRTE"),
        ("raw/eia_wpsr_weekly_stocks.csv", "WPSR 周度库存", "日期与库存分项"),
        ("raw/cboe_vix_daily.csv", "VIX 日线", "DATE,OPEN,HIGH,LOW,CLOSE"),
        ("raw/ice/settle_long.csv", "ICE 结算长表", "date,contract,expiry,open,high,low,close,settle,..."),
        ("raw/ice/front.csv", "ICE 近月结算对账", "date,front_contract,front_settle,change,total_volume"),
        ("raw/ice/curve_features.csv", "期限结构特征", "date,front_contract,front_settle,c2_contract,c2_settle,..."),
        ("raw/gdelt_oil_daily.csv", "GDELT 聚合关注度与情绪", "date,theme,vol_raw,tone"),
        ("raw/wiki_pageviews_daily.csv", "维基百科关注度", "日期与主题列"),
        ("submissions_log.csv", "提交与实交台账", "run_at,anchor_date,pred_price,position,sub_price,sub_pos,..."),
        ("anchor_log.csv", "锚点抓取与仲裁台账", "date,used,used_source,flag,cap_mult,..."),
        ("event_log.csv", "事件影子调用台账", "date,event_score,prompt_sha16,raw_sha16,..."),
        ("shadow_variants.csv", "九档配置逐日影子台账", "F/S1–S8 的价格、仓位和方向标签"),
        ("runs/<日期>/submission.json", "每日卡面、参数与信号原语", "row,cfg,primitives"),
        ("news/<北京日>.json", "每日新闻输入", "items,feeds,window_hours"),
        ("events/<北京日>/events.json", "事件卡片与原始响应摘要", "events,dropped,prompt_sha16"),
        ("measured.json", "冻结参数唯一入口", "JSON 配置"),
    ]
    rows = []
    for rel, use, fields in data_files:
        p = ROOT / "data" / rel
        n = csv_rows(p) if p.suffix.lower() == ".csv" else "—"
        rows.append((rel, use, n, fields))
    add_table(
        out,
        "表 A-2  DataPack 主要文件与复现用途 [28,28,9,35]",
        ["文件（data/final_data/ 下）", "用途", "数据行", "字段或结构"],
        rows,
    )
    append(
        "DataPack 解压后的核心目录为 `data/ori_data/`、`data/final_data/` 和 "
        "`data/data_dictionary/`。逐文件的来源、采集时间、许可、分发范围、"
        "行数和日期范围见 `data_dictionary/files.csv`。"
    )
    append("")

    append("### A.1.3 数据质量与已知缺口")
    append("")
    bz = ROOT / "data" / "raw" / "BZ_F_daily_max.csv"
    quality = "主序列及派生表的逐文件质量信息见 DataPack 数据字典。"
    if bz.exists():
        with bz.open(encoding="utf-8", errors="ignore", newline="") as fh:
            rows_bz = list(csv.DictReader(fh))
        quality = (
            f"Brent 主序列共 {len(rows_bz)} 个交易日，覆盖 "
            f"{rows_bz[0]['Date']} 至 {rows_bz[-1]['Date']}。"
        )
    append(
        quality
        + "原始缺口、重复、换月、来源冲突和 OHLC 不自洽记录均原样保留，"
        "不通过插值或回填改写历史行情。回放只使用决策时点已经可用的数据。"
    )
    append("")

    append("### A.1.4 完备字段字典")
    append("")
    append(
        "表 A-3 至表 A-6 给出四类台账的关键字段。完整字段表、主数据表头和 JSON "
        "结构见 DataPack 的 `data_dictionary/fields.md`；字段名与实际文件逐字一致。"
    )
    append("")
    table_no = 3
    headings = {
        "submissions_log.csv": "提交台账字段（data/final_data/submissions_log.csv）",
        "anchor_log.csv": "锚点台账字段（data/final_data/anchor_log.csv）",
        "event_log.csv": "事件台账字段（data/final_data/event_log.csv）",
        "shadow_variants.csv": "影子队列字段（data/final_data/shadow_variants.csv）",
    }
    for filename, fields in LEDGER_FIELDS.items():
        add_table(
            out,
            f"表 A-{table_no}  {headings[filename]} [18,30,30,22]",
            ["字段", "含义", "单位或取值", "写入或来源"],
            fields,
        )
        table_no += 1

    append("## A.2 提示词、上下文与 Agent 配置")
    append("")
    append("### A.2.1 事件标注系统提示词")
    append("")
    sys.path.insert(0, str(ROOT / "scripts"))
    import event_agent
    prompt = event_agent.SYSTEM
    append("```text")
    append(prompt.strip())
    append("```")
    append("")
    append(
        "完整调用样本、原始响应与当次新闻上下文随其他支撑材料一同提交，"
        "位于 `prompts/sample_2026-11-06_*`。事件输出只写入影子台账，"
        "不进入任何提交价格或仓位。"
    )
    append("")
    append("### A.2.2 上下文构造与 Agent 职责")
    append("")
    append(
        "上下文每日按固定模板重建：决策时点、锚点与最近六根价格、过去约 36 小时"
        "最多 60 条新闻。输出侧检查新闻编号、证据摘录和事件类别；不合法的输出"
        "被丢弃或归入“其他”。"
    )
    append("")
    add_table(
        out,
        "表 A-7  Agent 职责与实现边界 [18,30,30,22]",
        ["角色", "职责", "实现体", "状态"],
        [
            ("DataAgent", "锚点采集、仲裁、新鲜度与降级", "anchor.py + fetch_*.py", "在用"),
            ("FeatureAgent", "PIT 特征与防未来信息泄漏", "pitlib.py", "在用"),
            ("ForecastAgent", "价格预测与电子盘规则", "daily.py", "在用"),
            ("RiskAgent", "仓位链、同号修正与风险约束", "daily.py", "在用"),
            ("ReviewAgent", "提交前核查与告警", "daily.py", "部分闭环"),
            ("SubmitAgent", "打印卡片、人工提交与回填", "daily.py + 人工流程", "在用"),
            ("EventAgent", "新闻事件卡片", "event_agent.py", "仅影子"),
        ],
    )

    append("## A.3 指标定义与公式")
    append("")
    append("表 A-8 按正文顺序列出全部编号公式。")
    append("")
    formula_rows = []
    formula_no = 0
    formula_meaning = {
        1: "锚点收缩预测",
        2: "亚洲电子盘跳变",
        3: "原始仓位",
        4: "地板死区阈值",
        5: "官方 Z 分",
        6: "官方总分",
        7: "策略日收益",
    }
    for filename in ("01-引言.md", "02-初赛方案与实施.md", "03-实验设计与结果分析.md",
                     "04-复盘反馈与方案迭代.md", "05-总结.md"):
        path = ROOT / "docs" / "报告" / "正文源" / filename
        section = ""
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("## "):
                section = line[3:].strip()
            if line.startswith("FORMULA "):
                formula_no += 1
                formula_rows.append((
                    formula_no,
                    line[8:].strip(),
                    formula_meaning.get(formula_no, ""),
                    section,
                ))
    add_table(
        out,
        "表 A-8  正文公式索引 [8,52,26,14]",
        ["式号", "公式（LaTeX 源）", "含义", "出处"],
        formula_rows,
    )

    append("## A.4 参数冻结与变更记录")
    append("")
    append(
        "表 A-9 汇总会改变提交数值或仓位评价口径的调整。工程修复、"
        "异常处置和同日撤回的候选均单独说明。10 月 19 日以后，生产参数"
        "冻结至收官。"
    )
    append("")
    add_table(
        out,
        "表 A-9  参数变更与冻结记录 [12,20,32,36]",
        ["日期", "对象", "变更", "依据与状态"],
        [
            ("10/12", "跳涨满档", "20% → 35%", "历史跳涨延续证据；当日人工改价一次，留痕"),
            ("10/13", "常规日价格候选", "贴锚候选 B 实现后同日撤回", "483 天配对复检劣于在用规则；降为影子 S4"),
            ("10/15", "仓位档", "cap 0.10→0.40；迟滞关闭；地板 0.02→0.08", "团队授权，未达到影子晋升门槛；保留回滚"),
            ("10/15", "跳涨满档", "0.35 → 0.40", "避免跳涨日仓位低于常规日"),
            ("10/16", "地板", "0.08 → 0.10", "加注后地板偏低；0.12 当日试算后自行退回"),
            ("10/19", "冻结", "地板保持 0.10；日常敞口不抬高；S7 重定义为 20%", "数值零改动；此后冻结至收官"),
        ],
    )

    append("## A.5 提交台账、影子台账与每日完整记录")
    append("")
    ledger_rows = []
    for filename in ("submissions_log.csv", "anchor_log.csv", "event_log.csv", "shadow_variants.csv"):
        path = ROOT / "data" / filename
        ledger_rows.append((filename, csv_rows(path), "DataPack 原文件", "逐行可追溯"))
    add_table(
        out,
        "表 A-10  核心台账索引 [24,12,30,34]",
        ["文件", "数据行", "位置", "说明"],
        ledger_rows,
    )
    append(
        "逐日提交与结算记录见正文表 3-9；每日反馈与问题诊断见正文表 4-1；"
        "代表性调整案例见正文表 4-2。本节不重复这些表，避免同一版本数字出现两处。"
    )
    append("")

    append("## A.6 代码索引、运行说明与复现命令")
    append("")
    append(
        "完整代码随 `初赛代码.py` 和 `其他支撑材料.zip/scripts/` 提交。"
        "表 A-11 是本报告所用脚本的完整索引，路径均为包内相对路径。"
    )
    append("")
    script_files = sorted(
        list((ROOT / "scripts").glob("*.py")) + list((ROOT / "scripts").glob("*.sh")),
        key=lambda p: p.name,
    )
    assigned = set()
    script_rows = []
    for category, names in CATEGORIES:
        for path in script_files:
            if path.name not in names:
                continue
            script_rows.append((
                f"scripts/{path.name}",
                category,
                PURPOSE_OVERRIDES.get(path.name, first_doc_line(path)),
                SCRIPT_OUTPUTS.get(path.name, ""),
            ))
            assigned.add(path.name)
    for path in script_files:
        if path.name in assigned:
            continue
        script_rows.append((
            f"scripts/{path.name}",
            "其他辅助",
            PURPOSE_OVERRIDES.get(path.name, first_doc_line(path)),
            SCRIPT_OUTPUTS.get(path.name, ""),
        ))
    add_table(
        out,
        "表 A-11  脚本完整索引 [28,18,42,20]",
        ["文件", "类别", "用途", "主要输出"],
        script_rows,
    )
    append("### A.6.1 环境与入口")
    append("")
    append(
        "复现入口只用 Python 标准库，实测 Python 3.12。出图和报告构建所需的"
        "可选依赖见 `其他支撑材料.zip/requirements.txt`。"
    )
    append("")
    append("```bash")
    append("python3 初赛代码.py --selftest")
    append("python3 初赛代码.py --reproduce")
    append("python3 初赛代码.py --metrics")
    append("python3 初赛代码.py --tests")
    append("```")
    append("")
    append("### A.6.2 正文结果复算")
    append("")
    add_table(
        out,
        "表 A-12  主要结果复算命令 [28,42,24]",
        ["对象", "命令（仓库或包根运行）", "说明"],
        [
            ("官方逐日指标", "python3 scripts/parse_settlement.py --selfscore", "对账并复算逐日指标"),
            ("贴锚 483 天配对", "python3 scripts/optimum_check.py --replay --pit", "PIT 配对复检"),
            ("19 个同构窗口", "python3 scripts/backtest_sweep.py --quick", "跨窗口稳定性"),
            ("名次与总分", "python3 scripts/score_sim.py --backsolve", "依赖官方结算表"),
            ("报告事实源", "python3 scripts/report_facts.py --check", "正文关键数字核对"),
            ("图表重建", "python3 scripts/make_figures.py", "可选依赖；终稿 PNG 已随报告保存"),
        ],
    )
    append(
        "冷启动不要求重新抓取网络数据，也不要求逐日主观判断完全重放。"
        "可复现部分为模型、规则、台账和评分链；人工改价及人工确认的时点"
        "由 `submissions_log.csv` 的 `sub_src`、`changed` 和备注列保留。"
    )
    append("")

    append("## A.7 术语和符号")
    append("")
    add_table(
        out,
        "表 A-13  统一术语与符号 [34,52]",
        ["术语", "含义"],
        TERMS,
    )
    append(
        "“方向正确”“方向错误”“综合排名”“累计收益率指标名次”等表述均按上表"
        "固定含义使用。配对复检、配对检验和配对打分在正文中按具体动作区分，"
        "不作同义替换。"
    )
    append("")

    append("## A.8 知网查重报告")
    append("")
    append(
        "本节将在正文定稿后插入正式知网查重简要报告。检测只针对正文，"
        "不包含本附录。检测完成前不填写或推断查重率。"
    )
    append("")
    append("## A.9 AIGC 检测报告")
    append("")
    append(
        "本节将在正文定稿后插入正式 AIGC 检测报告。检测完成前不填写或"
        "推断 AIGC 率；如指标超过官方门槛，将保留原始报告并按要求说明。"
    )
    append("")

    text = "\n".join(out) + "\n"
    OUT.write_text(text, encoding="utf-8")
    return OUT, len(out), formula_no


if __name__ == "__main__":
    output, lines, formulas = build_md()
    print(f"written {output} lines={lines} formulas={formulas}")
