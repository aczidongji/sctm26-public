#!/usr/bin/env python3
"""Rebuild report Markdown from the current DOCX while preserving build metadata."""

from __future__ import annotations

import argparse
import importlib.util
import re
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph


CAPTION_RE = re.compile(r"^(图|表)\s*(\d+-\d+) {2,}")
HEADING_RE = re.compile(r"^([1-5](?:\.\d+)*)\s+")
EQ_RE = re.compile(r"（式\s*(\d+)）")


@dataclass
class Block:
    kind: str
    text: str = ""
    level: int = 0
    caption: str = ""
    rows: list[list[str]] = field(default_factory=list)
    equation: int | None = None
    math: bool = False


def load_builder(path: Path):
    spec = importlib.util.spec_from_file_location("build_official_report", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot import build_official_report.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def normalize_math_text(text: str) -> str:
    text = re.sub(r"累计收益(?!率)", "累计收益率", text)
    return text


def parse_source_metadata(parser, source_dir: Path):
    figure_paths: dict[str, str] = {}
    table_meta: dict[str, dict] = {}
    formulas: list[str] = []
    math_paragraphs: list[str] = []
    chapter_files: OrderedDict[str, Path] = OrderedDict()

    for path in sorted(source_dir.glob("0[1-5]-*.md")):
        blocks = parser.parse_md(str(path))
        chapter = str(int(path.name[:2]))
        chapter_files[chapter] = path
        for block in blocks:
            kind = block[0]
            if kind == "figure":
                _, caption, image_path = block
                match = CAPTION_RE.match(caption)
                if not match:
                    raise ValueError(f"bad FIGURE caption: {caption}")
                figure_paths[match.group(2)] = image_path
            elif kind == "table":
                _, caption, rows, widths, land, nosplit = block
                match = CAPTION_RE.match(caption)
                if not match:
                    raise ValueError(f"bad TABLE caption: {caption}")
                table_meta[match.group(2)] = {
                    "source_rows": rows,
                    "widths": widths,
                    "land": land,
                    "nosplit": nosplit,
                }
            elif kind == "formula":
                formulas.append(block[1])
            elif kind == "p" and "$" in block[1]:
                math_paragraphs.append(normalize_math_text(block[1]))

    return figure_paths, table_meta, formulas, math_paragraphs, chapter_files


def table_rows(table: Table) -> list[list[str]]:
    rows = []
    for row in table.rows:
        rows.append([cell.text.replace("\n", "<br>").strip() for cell in row.cells])
    return rows


def parse_docx(path: Path) -> OrderedDict[str, list[Block]]:
    doc = Document(path)
    chapters: OrderedDict[str, list[Block]] = OrderedDict()
    current_chapter: str | None = None
    pending_table_caption: str | None = None

    for child in doc.element.body.iterchildren():
        if child.tag == qn("w:p"):
            paragraph = Paragraph(child, doc)
            text = paragraph.text.strip()
            style = paragraph.style.name

            if style.startswith("Heading"):
                match = HEADING_RE.match(text)
                if not match:
                    continue
                level = int(style.split()[-1])
                if level == 1:
                    current_chapter = match.group(1)
                    chapters.setdefault(current_chapter, [])
                if current_chapter is None:
                    continue
                chapters[current_chapter].append(
                    Block("heading", text=text, level=level)
                )
                continue

            if current_chapter is None:
                continue
            if not text:
                continue
            if paragraph._p.xpath('.//*[local-name()="drawing"]'):
                continue

            caption_match = CAPTION_RE.match(text)
            if caption_match:
                if caption_match.group(1) == "图":
                    chapters[current_chapter].append(
                        Block("figure", caption=text)
                    )
                else:
                    pending_table_caption = text
                continue

            chapters[current_chapter].append(
                Block(
                    "paragraph",
                    text=text,
                    math=bool(paragraph._p.xpath('.//*[local-name()="oMath"]')),
                )
            )

        elif child.tag == qn("w:tbl"):
            if current_chapter is None:
                continue
            table = Table(child, doc)
            rows = table_rows(table)
            joined = "\n".join("|".join(row) for row in rows)

            if pending_table_caption is not None:
                chapters[current_chapter].append(
                    Block("table", caption=pending_table_caption, rows=rows)
                )
                pending_table_caption = None
                continue

            eq_match = EQ_RE.search(joined)
            if not eq_match:
                raise ValueError(f"unclassified table after chapter {current_chapter}")
            chapters[current_chapter].append(
                Block("formula", equation=int(eq_match.group(1)), rows=rows)
            )

    return chapters


def format_table(caption: str, rows: list[list[str]], meta: dict) -> list[str]:
    suffix = ""
    widths = meta.get("widths")
    if widths:
        suffix += " [" + ",".join(f"{x:.2f}".rstrip("0").rstrip(".") for x in widths) + "]"
    if meta.get("land"):
        suffix += " [横向]"
    if meta.get("nosplit"):
        suffix += " [不跨页]"

    source_rows = meta.get("source_rows") or []
    out = [f"TABLE {caption}{suffix}"]
    for row_index, row in enumerate(rows):
        rendered = []
        for column, value in enumerate(row):
            prefix = ""
            # Table alignment prefixes are header-only syntax. Data cells may
            # legitimately start with "<" or ">", so never treat those as layout.
            if row_index == 0 and row_index < len(source_rows) and column < len(source_rows[row_index]):
                prefix_match = re.match(r"^([#<>])", source_rows[row_index][column])
                if prefix_match:
                    prefix = prefix_match.group(1)
            rendered.append(prefix + value)
        out.append("| " + " | ".join(rendered) + " |")
        if row_index == 0:
            out.append("|" + "---|" * len(row))
    return out


def render_chapter(
    chapter: str,
    blocks: list[Block],
    figure_paths: dict[str, str],
    table_meta: dict[str, dict],
    formulas: list[str],
    math_source: list[str],
    math_cursor: list[int],
) -> str:
    lines: list[str] = []
    for block in blocks:
        if lines:
            lines.append("")

        if block.kind == "heading":
            lines.append("#" * block.level + " " + block.text)
        elif block.kind == "paragraph":
            if block.math:
                if math_cursor[0] >= len(math_source):
                    raise ValueError(f"not enough inline-math source paragraphs in chapter {chapter}")
                text = math_source[math_cursor[0]]
                math_cursor[0] += 1
            else:
                text = block.text
            if text.startswith(("注：", "口径注：", "口径说明：")):
                lines.append("NOTE " + text)
            elif text.startswith("· "):
                lines.append("- " + text[2:])
            else:
                lines.append(text)
        elif block.kind == "figure":
            match = CAPTION_RE.match(block.caption)
            if not match:
                raise ValueError(f"bad figure caption: {block.caption}")
            number = match.group(2)
            if number not in figure_paths:
                raise ValueError(f"missing figure path for {number}")
            lines.append(f"FIGURE {block.caption} | {figure_paths[number]}")
        elif block.kind == "table":
            match = CAPTION_RE.match(block.caption)
            if not match:
                raise ValueError(f"bad table caption: {block.caption}")
            number = match.group(2)
            if number not in table_meta:
                raise ValueError(f"missing table metadata for {number}")
            lines.extend(format_table(block.caption, block.rows, table_meta[number]))
        elif block.kind == "formula":
            if block.equation is None or not (1 <= block.equation <= len(formulas)):
                raise ValueError(f"missing formula expression for equation {block.equation}")
            lines.append("FORMULA " + formulas[block.equation - 1])
        else:
            raise ValueError(f"unknown block kind: {block.kind}")
    return "\n".join(lines).rstrip() + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--docx", type=Path, required=True)
    parser.add_argument("--source-dir", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--builder", type=Path, default=Path("scripts/build_official_report.py"))
    args = parser.parse_args()

    builder = load_builder(args.builder)
    figure_paths, table_meta, formulas, math_source, chapter_files = parse_source_metadata(
        builder, args.source_dir
    )
    chapters = parse_docx(args.docx)

    if list(chapters) != list(chapter_files):
        raise ValueError(
            f"chapter mismatch: docx={list(chapters)} source={list(chapter_files)}"
        )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    math_cursor = [0]
    for chapter in chapters:
        rendered = render_chapter(
            chapter,
            chapters[chapter],
            figure_paths,
            table_meta,
            formulas,
            math_source,
            math_cursor,
        )
        destination = args.out_dir / chapter_files[chapter].name
        destination.write_text(rendered, encoding="utf-8")
        print(destination, len(rendered), "chars")

    if math_cursor[0] != len(math_source):
        raise ValueError(
            f"inline-math source paragraphs not fully consumed: "
            f"{math_cursor[0]}/{len(math_source)}"
        )


if __name__ == "__main__":
    main()
