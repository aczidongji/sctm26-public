#!/usr/bin/env python3
"""Extract chapters 1-5 from the assembled report for plagiarism/AIGC checks."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph


def paragraph_text(element) -> str:
    return "".join(element.xpath(".//w:t/text()"))


def is_heading(element, document, expected: str) -> bool:
    if element.tag != qn("w:p"):
        return False
    paragraph = Paragraph(element, document)
    return paragraph.style.name == "Heading 1" and paragraph.text.strip() == expected


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--source",
        type=Path,
        default=Path("docs/报告/报告产物/711504137-熊懿平-复赛报告.docx"),
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("docs/报告/报告产物/711504137-熊懿平-正文送检版.docx"),
    )
    args = parser.parse_args()

    document = Document(args.source)
    body = document.element.body
    children = list(body.iterchildren())

    body_start = next(
        (i for i, child in enumerate(children) if is_heading(child, document, "1 引言")),
        None,
    )
    appendix_start = next(
        (
            i
            for i, child in enumerate(children)
            if child.tag == qn("w:p")
            and Paragraph(child, document).style.name == "Heading 1"
            and paragraph_text(child).strip().startswith("附录 A")
        ),
        None,
    )
    if body_start is None or appendix_start is None:
        raise SystemExit("未找到正文起点或附录起点")
    if appendix_start <= body_start:
        raise SystemExit("附录起点早于正文起点，停止处理")

    for child in children[:body_start]:
        body.remove(child)
    for child in children[appendix_start:]:
        if child.tag != qn("w:sectPr"):
            body.remove(child)

    # The extracted file starts directly at chapter 1; remove any inherited first-page break.
    first = body[0]
    if first.tag == qn("w:p"):
        ppr = first.find(qn("w:pPr"))
        if ppr is not None:
            page_break = ppr.find(qn("w:pageBreakBefore"))
            if page_break is not None:
                ppr.remove(page_break)

    props = document.core_properties
    props.title = "正文送检版"
    props.subject = "复赛报告正文"
    props.author = ""
    props.last_modified_by = ""
    props.comments = ""
    props.keywords = ""

    args.out.parent.mkdir(parents=True, exist_ok=True)
    document.save(args.out)

    check = Document(args.out)
    text = "\n".join(p.text.strip() for p in check.paragraphs if p.text.strip())
    forbidden = (
        "队伍编号",
        "原创性及知识产权声明",
        "摘  要",
        "目  录",
        "附录 A  数据、代码与复现材料",
        "A.8 知网查重报告",
        "A.9 AIGC 检测报告",
    )
    hits = [item for item in forbidden if item in text]
    if hits:
        raise SystemExit(f"正文提取后仍包含非正文内容: {hits}")
    if not text.startswith("1 引言"):
        raise SystemExit(f"正文第一段不是“1 引言”: {text[:40]!r}")

    # A plagiarism submission should contain the body text only; remove
    # inherited running headers and page-number footers from the full report.
    for section in check.sections:
        for container in (
            section.header,
            section.footer,
            section.first_page_header,
            section.first_page_footer,
            section.even_page_header,
            section.even_page_footer,
        ):
            container.is_linked_to_previous = False
            for paragraph in container.paragraphs:
                for run in list(paragraph.runs):
                    run._element.getparent().remove(run._element)
            for table in container.tables:
                table._element.getparent().remove(table._element)
    check.save(args.out)

    digest = hashlib.sha256(args.out.read_bytes()).hexdigest()
    canonical = "\n".join(
        p.text for p in check.paragraphs
    ) + "\n" + "\n".join(
        cell.text for table in check.tables for row in table.rows for cell in row.cells
    )
    text_digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    print(f"output={args.out}")
    print(f"sha256={digest}")
    print(f"body_text_sha256={text_digest}")
    print(
        "paragraphs=%d tables=%d figures=%d omml=%d"
        % (
            len(check.paragraphs),
            len(check.tables),
            len(check.inline_shapes),
            len(check.element.body.xpath(".//m:oMath")),
        )
    )


if __name__ == "__main__":
    main()
