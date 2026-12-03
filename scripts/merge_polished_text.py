#!/usr/bin/env python3
"""Merge human-polished prose into the latest report DOCX.

The polished DOCX is treated as a read-only text source. The base DOCX keeps
its styles, images, tables, equations, sections, layout and new figure blocks.
"""

from __future__ import annotations

import argparse
import copy
import json
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph


PROTECTED_PREFIXES = (
    "图 3-4  方向三分类",
    "图 3-4 显示",
    "图 3-5  二十日记分",
    "图 3-5 把收益",
    "图 3-6  总分与",
    "图 3-6 用上下",
    "图 3-9  320",
    "图 3-9 把单个",
    "图 3-10  预测误差",
    "图 3-10 把前述",
    "图 3-11  价格水平",
)

MANUAL_EXCLUDE_PREFIXES = (
    "公式中的原始变量名",
    "其中，名次变量表示第 i 队",
    "其中，仓位变量表示目标仓位",
)

FIGURE_REMAP = {
    "3-4": "3-7",
    "3-5": "3-8",
}

TABLE_CELL_REPLACEMENTS = (
    ("Z 直接报锚", "Z 直接照抄锚点"),
    ("跨周末报锚意见同日被否决", "跨周末照抄锚点意见同日被否决"),
    ("报锚意见已于", "照抄锚点意见已于"),
    ("改进率分母本就是报锚", "改进率分母本就是照抄锚点"),
    ("固化 sub_src 留痕", "确立 sub_src 留痕"),
    ("固化为 checklist", "确立为 checklist"),
)

CAPTION_RE = re.compile(r"^(图|表)\s*(\d+-\d+) {2,}")
HEADING_RE = re.compile(r"^([1-5](?:\.\d+)*)\s+")


@dataclass
class Section:
    number: str
    heading: str
    paras: list[tuple[Paragraph, str]] = field(default_factory=list)
    captions: list[tuple[Paragraph, str]] = field(default_factory=list)
    protected: list[tuple[Paragraph, str]] = field(default_factory=list)


def normalize(text: str) -> str:
    return re.sub(r"\s+", "", text).replace("\u200b", "")


def remap_figure_refs(text: str) -> str:
    text = re.sub(r"图\s*3-4", "图 3-7", text)
    text = re.sub(r"图\s*3-5", "图 3-8", text)
    return text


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


def insert_paragraph_after(reference: Paragraph, text: str) -> Paragraph:
    p = OxmlElement("w:p")
    ppr = reference._p.find(qn("w:pPr"))
    if ppr is not None:
        p.append(copy.deepcopy(ppr))

    run = OxmlElement("w:r")
    rpr = first_run_properties(reference)
    if rpr is not None:
        run.append(rpr)
    node = OxmlElement("w:t")
    node.set(qn("xml:space"), "preserve")
    node.text = text
    run.append(node)
    p.append(run)
    reference._p.addnext(p)
    return Paragraph(p, reference._parent)


def parse_sections(doc: Document, *, manual: bool) -> list[Section]:
    sections: list[Section] = []
    current: Section | None = None

    for paragraph in doc.paragraphs:
        text = paragraph.text.strip()
        heading_match = (
            HEADING_RE.match(text)
            if paragraph.style.name.startswith("Heading")
            else None
        )
        if heading_match:
            current = Section(heading_match.group(1), text)
            sections.append(current)
            continue

        if current is None or not text:
            continue
        if paragraph._p.xpath('.//*[local-name()="drawing"]'):
            continue
        if paragraph._p.xpath('.//*[local-name()="oMath"]'):
            continue

        if CAPTION_RE.match(text):
            if text.startswith(PROTECTED_PREFIXES):
                current.protected.append((paragraph, text))
            else:
                current.captions.append((paragraph, text))
            continue

        if text.startswith(PROTECTED_PREFIXES):
            current.protected.append((paragraph, text))
            continue

        if manual and text.startswith(MANUAL_EXCLUDE_PREFIXES):
            continue

        current.paras.append((paragraph, text))

    return sections


def align_groups(manual_texts: list[str], current_texts: list[str]) -> list[list[int]]:
    """Map contiguous polished paragraphs to each current paragraph."""
    m, n = len(manual_texts), len(current_texts)
    if m < n:
        raise ValueError(f"manual has fewer paragraphs than current: {m} < {n}")
    if m == n:
        return [[i] for i in range(m)]

    manual_norm = [normalize(text) for text in manual_texts]
    current_norm = [normalize(text) for text in current_texts]
    inf = 1e18
    dp = [[inf] * (m + 1) for _ in range(n + 1)]
    back: list[list[tuple[int, int, int, float] | None]] = [
        [None] * (m + 1) for _ in range(n + 1)
    ]
    dp[0][0] = 0.0

    for i in range(n):
        for j in range(m):
            if dp[i][j] >= inf:
                continue
            max_k = m - n + i + 1
            for k in range(1, max_k + 1):
                if j + k > m:
                    break
                similarity = SequenceMatcher(
                    None,
                    current_norm[i],
                    "".join(manual_norm[j : j + k]),
                    autojunk=False,
                ).ratio()
                cost = 1.0 - similarity + 0.05 * (k - 1)
                if dp[i + 1][j + k] > dp[i][j] + cost:
                    dp[i + 1][j + k] = dp[i][j] + cost
                    back[i + 1][j + k] = (i, j, k, similarity)

    if dp[n][m] >= inf:
        raise ValueError("unable to align section paragraphs")

    groups: list[list[int]] = []
    i, j = n, m
    while i:
        op = back[i][j]
        if op is None:
            raise ValueError("broken alignment traceback")
        _, start, count, _ = op
        groups.append(list(range(start, start + count)))
        i -= 1
        j -= count
    return list(reversed(groups))


def replace_in_paragraph(paragraph: Paragraph, old: str, new: str) -> bool:
    if old not in paragraph.text:
        return False
    for run in paragraph.runs:
        if old in run.text:
            run.text = run.text.replace(old, new)
            return True
    # The phrase spans multiple runs. Preserve the first run's formatting.
    set_paragraph_text(paragraph, paragraph.text.replace(old, new))
    return True


def update_abstracts(base: Document, manual: Document) -> dict[str, int]:
    base_paras = list(base.paragraphs)
    manual_paras = list(manual.paragraphs)

    def between(paras, start_text, end_text):
        start = next(i for i, p in enumerate(paras) if p.text.strip() == start_text)
        end = next(
            i for i, p in enumerate(paras[start + 1 :], start + 1)
            if p.text.strip().startswith(end_text)
        )
        return [p for p in paras[start + 1 : end] if p.text.strip()]

    result = {}
    for label, start_text, end_text in (
        ("zh", "摘  要", "关键词"),
        ("en", "Abstract", "Keywords"),
    ):
        base_body = between(base_paras, start_text, end_text)
        manual_body = between(manual_paras, start_text, end_text)
        if not base_body or not manual_body:
            raise ValueError(f"missing {label} abstract body")

        for paragraph, source in zip(base_body, manual_body):
            set_paragraph_text(paragraph, source.text.strip())

        anchor = base_body[-1]
        for source in manual_body[len(base_body) :]:
            anchor = insert_paragraph_after(anchor, source.text.strip())
        result[f"{label}_body"] = len(manual_body)

    base_keywords = next(
        p for p in base_paras if p.text.strip().startswith("关键词：")
    )
    manual_keywords = next(
        p for p in manual_paras if p.text.strip().startswith("关键词：")
    )
    set_paragraph_text(base_keywords, manual_keywords.text.strip())

    base_en_keywords = next(
        p for p in base_paras if p.text.strip().startswith("Keywords:")
    )
    manual_en_keywords = next(
        p for p in manual_paras if p.text.strip().startswith("Keywords:")
    )
    set_paragraph_text(base_en_keywords, manual_en_keywords.text.strip())
    return result


def update_toc_titles(base: Document, heading_map: dict[str, str]) -> int:
    changed = 0
    for paragraph in base.paragraphs:
        text = paragraph.text
        if "\t" not in text:
            continue
        for old, new in heading_map.items():
            if text.startswith(old + "\t") and paragraph.runs:
                paragraph.runs[0].text = new
                changed += 1
                break
    return changed


def update_table_cells(base: Document) -> int:
    changed = 0
    for table in base.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    for old, new in TABLE_CELL_REPLACEMENTS:
                        if replace_in_paragraph(paragraph, old, new):
                            changed += 1
    return changed


def merge(manual_path: Path, base_path: Path, output_path: Path) -> dict:
    manual_doc = Document(manual_path)
    base_doc = Document(base_path)
    manual_sections = parse_sections(manual_doc, manual=True)
    base_sections = parse_sections(base_doc, manual=False)

    if len(manual_sections) != len(base_sections):
        raise ValueError("different numbered heading counts")
    if [s.number for s in manual_sections] != [s.number for s in base_sections]:
        raise ValueError("numbered heading sequence differs")

    heading_map = {}
    for manual_section, base_section in zip(manual_sections, base_sections):
        if manual_section.heading != base_section.heading:
            heading_map[base_section.heading] = manual_section.heading

    abstract_counts = update_abstracts(base_doc, manual_doc)
    toc_changes = update_toc_titles(base_doc, heading_map)

    group_log = []
    for manual_section, base_section in zip(manual_sections, base_sections):
        # Heading paragraphs are not in `paras`; replace by exact old heading.
        for paragraph in base_doc.paragraphs:
            if paragraph.text.strip() == base_section.heading:
                set_paragraph_text(paragraph, manual_section.heading)
                break

        manual_texts = [text for _, text in manual_section.paras]
        current_items = base_section.paras
        current_texts = [text for _, text in current_items]
        groups = align_groups(manual_texts, current_texts)

        for (paragraph, _), group in zip(current_items, groups):
            texts = [remap_figure_refs(manual_texts[index]) for index in group]
            set_paragraph_text(paragraph, texts[0])
            anchor = paragraph
            for text in texts[1:]:
                anchor = insert_paragraph_after(anchor, text)
            if len(group) > 1:
                group_log.append(
                    {
                        "section": manual_section.number,
                        "manual_indices": group,
                        "inserted": len(group) - 1,
                    }
                )

    manual_figure_captions = {}
    manual_table_captions = {}
    for section in manual_sections:
        for _, text in section.captions:
            match = CAPTION_RE.match(text)
            if not match:
                continue
            kind, number = match.groups()
            if kind == "图":
                target = FIGURE_REMAP.get(number, number)
                manual_figure_captions[target] = remap_figure_refs(text)
            else:
                manual_table_captions[number] = text

    figure_caption_changes = 0
    table_caption_changes = 0
    for section in base_sections:
        for paragraph, text in section.captions:
            match = CAPTION_RE.match(text)
            if not match:
                continue
            kind, number = match.groups()
            if kind == "图" and number in manual_figure_captions:
                set_paragraph_text(paragraph, manual_figure_captions[number])
                figure_caption_changes += 1
            elif kind == "表" and number in manual_table_captions:
                set_paragraph_text(paragraph, manual_table_captions[number])
                table_caption_changes += 1

    table_cell_changes = update_table_cells(base_doc)
    base_doc.save(output_path)

    return {
        "manual_sections": len(manual_sections),
        "base_sections": len(base_sections),
        "heading_changes": len(heading_map),
        "toc_title_changes": toc_changes,
        "abstract_paragraphs": abstract_counts,
        "paragraph_groups": sum(
            len(section.paras) for section in base_sections
        ),
        "multi_paragraph_groups": len(group_log),
        "inserted_manual_paragraphs": sum(item["inserted"] for item in group_log),
        "figure_caption_changes": figure_caption_changes,
        "table_caption_changes": table_caption_changes,
        "table_cell_changes": table_cell_changes,
        "multi_groups": group_log,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("manual", type=Path)
    parser.add_argument("base", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()

    report = merge(args.manual, args.base, args.output)
    encoded = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report:
        args.report.write_text(encoded + "\n", encoding="utf-8")
    print(encoded)


if __name__ == "__main__":
    main()
