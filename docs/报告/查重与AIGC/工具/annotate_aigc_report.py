#!/usr/bin/env python3
"""Create a review copy with CNKI AIGC fragments highlighted."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from docx import Document
from docx.enum.text import WD_COLOR_INDEX


RED = WD_COLOR_INDEX.RED
YELLOW = WD_COLOR_INDEX.YELLOW


RED_PARAGRAPHS = [
    "短期油价预测还受到数据口径",
    "本文的目标是构建一套",
    "围绕这一链路",
    "表 2-1  业务问题、建模目标与评价指标的对应关系",
    "提高预测精度不是唯一的目标",
    "表 2-2  数据来源与用途",
    "注：锚点与冗余覆盖",
    "数据采集需要同时守住两件事",
    "表 2-7 的锚点滞后对照表明",
    "表 2-7  锚点滞后对误差的影响",
    "注：改进率为逐窗比值的平均",
    "所以价格维的目标从追求正 alpha",
    "2.3.2 亚洲电子盘跳变信号",
    "本文唯一进入提交链路的日内信号",
    "表 2-12  仓位链七步",
    "实际方案以已落定的行情结算价代理为锚点",
    "实验证据来自四个样本",
    "表 3-2  实验样本与用途",
    "图 3-5 二十日记分口径累计收益率",
    "图 3-5 把收益与风险放在同一条时间轴上",
    "两个现象共同说明",
    "在两年期、482 个决策日的重放样本上",
    "表 3-5  策略层消融",
    "这些案例表明",
    "图 3-10 预测误差与策略收益解耦",
    "图 3-10 把前述案例放到同一坐标系中",
    "以官方总分口径衡量前面的对照",
    "风险控制的价值不体现在差值里",
    "整体来看，模型和映射的边际调整",
    "这一取舍与全场表现大体一致",
    "表 3-9 给出了 20 个记分日的提交与结算情况",
    "口径注：①按官方 FAQ",
    "事件输出一直没有进入任何提交数值",
    "复核机制的检查输入项后来随着守卫扩充",
    "初始映射沿用 2.4 节的设定",
    "表 4-2  逐日调整案例与效果核对",
    "可确认的执行结果包括20个记分日",
    "所以适用范围应予收窄",
    "仍待验证的判断与下一步动作",
]


YELLOW_PARAGRAPHS = [
    "表 2-4  六族特征的最终状态",
    "当前方案选择较少的可执行组件",
    "信号筛选采用 3.3.3 节的四关判据",
    "收官官方表上",
]


# (table index, first data-row index, last data-row index)
RED_TABLES = [
    (0, 0, 4),   # 表 2-1
    (1, 4, 8),   # 表 2-2，报告标出的后半部分
    (7, 0, 3),   # 表 2-7
    (14, 0, 7),  # 表 2-12
    (17, 3, 7),  # 表 2-?，风险控制后半部分
    (22, 0, 4),  # 表 3-2
    (25, 1, 2),  # 表 3-5，V0/V1 片段
    (31, 1, 3),  # 表 4-1，10/12–10/14
    (31, 6, 8),  # 表 4-1，10/19–10/21
    (32, 1, 2),  # 表 4-2，前两个案例
    (33, 1, 5),  # 表 4-3
]


YELLOW_TABLES = [
    (3, 0, 6),   # 表 2-4
    (12, 3, 4),  # GARCH / LLM 两行
]


def mark_paragraph(paragraph, color):
    for run in paragraph.runs:
        if run.text:
            run.font.highlight_color = color


def mark_table_rows(table, first, last, color):
    for row in table.rows[first:last + 1]:
        for cell in row.cells:
            for paragraph in cell.paragraphs:
                mark_paragraph(paragraph, color)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--source",
        type=Path,
        default=Path("docs/报告/查重与AIGC/送检材料/711504137-熊懿平-正文送检版.docx"),
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(
            "docs/报告/查重与AIGC/送检材料/"
            "711504137-熊懿平-正文送检版_AIGC标注版.docx"
        ),
    )
    args = parser.parse_args()

    doc = Document(args.source)

    def norm(text):
        return re.sub(r"[\s\u200b\u3000]+", "", text)

    def apply_paragraphs(prefixes, color):
        remaining = set(prefixes)
        for paragraph in doc.paragraphs:
            text = norm(paragraph.text)
            match = next((p for p in remaining if text.startswith(norm(p))), None)
            if match is None:
                continue
            mark_paragraph(paragraph, color)
            remaining.remove(match)
        if remaining:
            raise RuntimeError(f"未找到段落：{sorted(remaining)}")

    apply_paragraphs(RED_PARAGRAPHS, RED)
    apply_paragraphs(YELLOW_PARAGRAPHS, YELLOW)

    for table_index, first, last in RED_TABLES:
        mark_table_rows(doc.tables[table_index], first, last, RED)
    for table_index, first, last in YELLOW_TABLES:
        mark_table_rows(doc.tables[table_index], first, last, YELLOW)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(args.out)
    print(args.out)


if __name__ == "__main__":
    main()
