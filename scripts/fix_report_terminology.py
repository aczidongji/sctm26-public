#!/usr/bin/env python3
"""Apply the terminology fixes recorded in the report comparison log."""

from __future__ import annotations

import argparse
import copy
import json
import re
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph


def first_run_properties(paragraph: Paragraph):
    for run in paragraph.runs:
        rpr = run._r.find(qn("w:rPr"))
        if rpr is not None:
            return copy.deepcopy(rpr)
    return None


def set_paragraph_text(paragraph: Paragraph, text: str) -> None:
    ppr = paragraph._p.find(qn("w:pPr"))
    rpr = first_run_properties(paragraph)
    for child in list(paragraph._p):
        if child is not ppr:
            paragraph._p.remove(child)
    run = OxmlElement("w:r")
    if rpr is not None:
        run.append(rpr)
    node = OxmlElement("w:t")
    node.set(qn("xml:space"), "preserve")
    node.text = text
    run.append(node)
    paragraph._p.append(run)


def replace_in_paragraph(paragraph: Paragraph, old: str, new: str) -> bool:
    if old not in paragraph.text:
        return False
    for run in paragraph.runs:
        if old in run.text:
            run.text = run.text.replace(old, new)
            return True
    # The phrase spans multiple runs. Modify only visible text nodes so inline
    # OMML equations, tabs, bookmarks and other paragraph children survive.
    nodes = paragraph._p.xpath(".//w:t")
    full = "".join(node.text or "" for node in nodes)
    if old not in full:
        return False
    updated = full.replace(old, new)
    nodes[0].text = updated
    for node in nodes[1:]:
        node.text = ""
    return True


def replace_everywhere(doc: Document, old: str, new: str) -> int:
    changed = 0
    for paragraph in doc.paragraphs:
        if replace_in_paragraph(paragraph, old, new):
            changed += 1
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    if replace_in_paragraph(paragraph, old, new):
                        changed += 1
    return changed


def replace_regex_everywhere(doc: Document, pattern: str, replacement: str) -> int:
    changed = 0
    regex = re.compile(pattern)

    def transform(text: str) -> str:
        return regex.sub(replacement, text)

    for paragraph in doc.paragraphs:
        nodes = paragraph._p.xpath(".//w:t")
        full = "".join(node.text or "" for node in nodes)
        updated = transform(full)
        if updated != full:
            nodes[0].text = updated
            for node in nodes[1:]:
                node.text = ""
            changed += 1
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    nodes = paragraph._p.xpath(".//w:t")
                    full = "".join(node.text or "" for node in nodes)
                    updated = transform(full)
                    if updated != full:
                        nodes[0].text = updated
                        for node in nodes[1:]:
                            node.text = ""
                        changed += 1
    return changed


def replace_once(doc: Document, old: str, new: str) -> bool:
    for paragraph in doc.paragraphs:
        if replace_in_paragraph(paragraph, old, new):
            return True
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    if replace_in_paragraph(paragraph, old, new):
                        return True
    return False


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()

    doc = Document(args.input)
    log: dict[str, int | bool] = {}

    # Exact typo and easily disambiguated terms.
    exact_replacements = (
        ("盈利交易日占卜为 75%", "盈利交易日占比为 75%"),
        ("盈利交易日占卜为75%", "盈利交易日占比为75%"),
        ("行情收盘价（close）与日结算价代理", "行情收盘价（close）与行情结算价代理（anchor）"),
        ("日线收盘代理", "行情结算价代理"),
        ("UTC 00–03", "UTC 00:00–03:59"),
        ("全报平基线", "恒报平方向基线"),
        ("恒报平基线", "恒报平方向基线"),
        ("纯锚点预测", "k=0 锚点预测"),
        ("三分类方向命中率", "三分类方向准确率（Accuracy）"),
        ("综合名次", "综合排名"),
        ("收益排名", "累计收益率指标名次"),
        ("人工介入", "人工处置"),
        ("卡侧换月守卫", "卡片生成侧换月守卫"),
        ("纯卡面 2.3435", "纯卡面值 2.3435"),
        ("策略日收益只由仓位与市场收益决定", "当日策略收益率只由仓位与市场收益率决定"),
        ("某一市场的当日收益", "某一市场的当日收益率"),
        ("④当日收益 = 仓位", "④当日策略收益率 = 仓位"),
        ("“收益”为前一日策略日收益", "“收益”为前一日的当日策略收益率"),
        ("当日收益为正的天数占比", "当日策略收益率为正的天数占比"),
        ("最坏单日损失", "最坏单日收益率"),
        ("日均超额收益", "日均超额收益率"),
        ("人工干预的净贡献", "人工改价的净贡献"),
        ("人工干预的长期贡献", "人工改价的长期贡献"),
        ("人工干预净贡献", "人工改价净贡献"),
        ("预注册推正门槛", "事件层预注册转正门槛"),
        ("预注册转正门槛", "事件层预注册转正门槛"),
        ("事件转正判据", "事件层转正门槛"),
        ("转正判据", "事件层转正门槛"),
        ("影子门槛", "影子晋升门槛"),
        ("保留 S5（平时 1%）影子、不晋升", "小地板候选（minpos 0.10→0.02）仅登记、不晋升；S5（平时仓 1%）另作小仓旁证"),
        ("人工干预净贡献未测", "人工改价净贡献未测"),
        ("不调整（单日读数不足动预注册门槛）", "不调整（单日读数不足，未达到预注册判据）"),
    )
    for old, new in exact_replacements:
        log[old] = replace_everywhere(doc, old, new)

    # Plain "晋升门槛" should always mean the shadow promotion gate. Avoid
    # touching the already-correct "影子晋升门槛".
    log["裸晋升门槛"] = replace_regex_everywhere(
        doc, r"(?<!影子)晋升门槛", "影子晋升门槛"
    )

    # Any remaining cumulative-return noun that is not already a rate is
    # normalized because the report consistently reports percentages.
    log["累计收益->累计收益率"] = replace_regex_everywhere(
        doc, r"累计收益(?!率)", "累计收益率"
    )

    # Add one explicit distinction for official Accuracy vs binary hit rate.
    old = "官方评分分为两步。"
    new = (
        "官方评分分为两步。本文以 Accuracy（方向准确率）指官方三分类指标，"
        "以方向命中率指二分类信号或规则的方向正确比例。"
    )
    log["Accuracy区分说明"] = replace_once(doc, old, new)

    # Add one explicit distinction for overall rank vs metric rank.
    old = "并列队数与分数贡献如下。"
    new = (
        "并列队数与分数贡献如下。本文中“综合排名”指全部队伍的总分排名，"
        "“指标名次”指单项指标内部名次。"
    )
    log["排名区分说明"] = replace_once(doc, old, new)

    # Price terminology paragraph in 2.2.1.
    old = (
        "口径上需要区分三类价格。训练与回放使用近月连续日线的收盘价（close）"
        "作为日结算价代理；线上锚点取同一序列中已经落定的行情结算价代理；"
        "正式评价使用 ICE 官方日结算价（ICE settle）。赛题所称收盘价，"
        "评分时按 ICE 官方结算价口径执行。正文仅在描述 Yahoo 或其他行情数据时"
        "使用收盘价（close），在提交与评价语境中统一使用日结算价和官方结算价。"
    )
    new = (
        "口径上需要区分三类价格。训练与回放使用近月连续日线的行情收盘价（close）"
        "作为行情结算价代理（anchor）；线上锚点取同一序列中已经落定的"
        "行情结算价代理（anchor）；正式评价使用 ICE 官方日结算价（ICE settle）。"
        "赛题所称收盘价，评分时按 ICE 官方结算价口径执行。正文仅在描述 Yahoo "
        "等行情数据时使用“行情收盘价（close）”，在提交语境中使用“预测结算价”，"
        "在评价语境中使用“官方日结算价（ICE settle）”。"
    )
    log["价格术语段"] = replace_once(doc, old, new)

    # Table 3-9 keeps the official headers; add the direct terminology map.
    old = "②实际收盘价为 ICE 官方结算价（美元/桶）；"
    new = (
        "②本表列名沿用官方模板；“预测收盘价”即正文“预测结算价”，"
        "“实际收盘价”即 ICE 官方日结算价（美元/桶）；"
    )
    log["表3-9口径映射"] = replace_everywhere(doc, old, new)

    # Name the current production configuration once.
    old = "在用 aggr 档参数为"
    new = "现行生产配置 F（在用 aggr 档）的参数为"
    log["配置F定义"] = replace_once(doc, old, new)

    # Define baseline card on first use.
    old = "每次改动还需执行回归测试与基线卡重放"
    new = "每次改动还需执行回归测试与基线卡（基准配置生成的对照卡）重放"
    log["基线卡定义"] = replace_once(doc, old, new)

    # Make the six-day comparison explicit.
    old = "将 10 月 22 日及相关五个交易日并置观察，可以区分预测误差与仓位配置问题。"
    new = (
        "将 10 月 22 日，以及 10 月 20 日、10 月 21 日、11 月 2 日、"
        "11 月 4 日、10 月 28 日这六个交易日并置观察，可以区分预测误差与"
        "仓位配置问题。"
    )
    log["六个交易日明确化"] = replace_everywhere(doc, old, new)

    doc.save(args.output)
    encoded = json.dumps(log, ensure_ascii=False, indent=2)
    if args.report:
        args.report.write_text(encoded + "\n", encoding="utf-8")
    print(encoded)


if __name__ == "__main__":
    main()
