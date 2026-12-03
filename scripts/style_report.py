#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""style_report.py：在 build_report.py 产出 docx **之后**做版式层。

为什么不继续靠 HTML+CSS：LibreOffice 从 HTML 导入 docx 时会丢掉块级底色、内边距、
单元格底纹和页码字段（10/29 实测：`.hero` 的深色底只落在文字后面，表格斑马纹、
`td` 下边框全部消失）。所以内容仍然走 Markdown→HTML→docx（表格宽度、图片内嵌、
逐格对账都在那一层做），**封面、目录、页眉页脚、标题/表格/引文样式在这一层用 OOXML 重做**。

调用顺序（build_report.py）：
  1. LibreOffice 把 HTML 转成 docx
  2. fit_tables / fit_images / check_docx（源文件逐格对账，此时还没有封面/目录表格）
  3. style_docx()：加封面、目录、页眉页脚，统一字体/颜色/表格
  4. update_toc_pages()：渲染一次 PDF，把目录页码写回
"""
import json
import os
import re
import subprocess
import tempfile

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Emu, Pt, RGBColor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "docs", "报告")
FACTS = os.path.join(OUT_DIR, "facts.json")

# 一套克制的印刷配色：深海军蓝做标题/表头，琥珀做强调线，暖沙色做引文底。
INK = "1C2B33"
NAVY = "0E3A4F"
TEAL = "1F6F78"
AMBER = "C9963C"
SAND = "FBF7EF"
ZEBRA = "F7F5F0"
RULE = "D8D2C6"
MUTED = "5B6770"
PALE = "E9EFF1"
WHITE = "FFFFFF"

BODY_FONT = "Noto Serif CJK SC"
HEAD_FONT = "Noto Sans CJK SC"
MONO_FONT = "DejaVu Sans Mono"

TEXT_W_CM = 16.2          # 版心宽（2.4cm 左右页边距）
TEXT_W_TW = 9184


# ---------------------------------------------------------------- 低层 XML 工具
def _qn(tag):
    return qn("w:" + tag)


def _el(tag, **attrs):
    e = OxmlElement("w:" + tag)
    for k, v in attrs.items():
        e.set(_qn(k), str(v))
    return e


def _insert_ordered(parent, child, order):
    """按 OOXML schema 的先后把 child 插进 parent（Word 对 pPr/tcPr 顺序较真）。"""
    tag = child.tag.split("}")[-1]
    idx = order.index(tag) if tag in order else len(order)
    for i, cur in enumerate(list(parent)):
        cur_tag = cur.tag.split("}")[-1]
        cur_idx = order.index(cur_tag) if cur_tag in order else len(order)
        if cur_idx > idx:
            parent.insert(i, child)
            return
    parent.append(child)


PPR_ORDER = ["pStyle", "keepNext", "keepLines", "pageBreakBefore", "framePr",
             "widowControl", "numPr", "suppressLineNumbers", "pBdr", "shd", "tabs",
             "suppressAutoHyphens", "kinsoku", "wordWrap", "overflowPunct",
             "topLinePunct", "autoSpaceDE", "autoSpaceDN", "bidi", "adjustRightInd",
             "snapToGrid", "spacing", "ind", "contextualSpacing", "mirrorIndents",
             "suppressOverlap", "jc", "textDirection", "textAlignment",
             "textboxTightWrap", "outlineLvl", "divId", "cnfStyle", "rPr", "sectPr"]
TCPR_ORDER = ["cnfStyle", "tcW", "gridSpan", "hMerge", "vMerge", "tcBorders", "shd",
              "noWrap", "tcMar", "textDirection", "tcFitText", "vAlign", "hideMark"]
RPR_ORDER = ["rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps", "strike",
             "dstrike", "outline", "shadow", "emboss", "imprint", "noProof", "snapToGrid",
             "vanish", "webHidden", "color", "spacing", "w", "kern", "position", "sz",
             "szCs", "highlight", "u", "effect", "bdr", "shd", "fitText", "vertAlign",
             "rtl", "cs", "em", "lang", "eastAsianLayout", "specVanish", "oMath"]
TBLPR_ORDER = ["tblStyle", "tblpPr", "tblOverlap", "bidiVisual", "tblStyleRowBandSize",
               "tblStyleColBandSize", "tblW", "jc", "tblCellSpacing", "tblInd",
               "tblBorders", "shd", "tblLayout", "tblCellMar", "tblLook"]


def shade_pr(pr, fill):
    for old in pr.findall(_qn("shd")):
        pr.remove(old)
    _insert_ordered(pr, _el("shd", val="clear", color="auto", fill=fill),
                    PPR_ORDER if pr.tag.endswith("}pPr") else TCPR_ORDER)


def set_cell_shading(cell, fill):
    shade_pr(cell._tc.get_or_add_tcPr(), fill)


def set_cell_margins(cell, top=50, left=90, bottom=50, right=90):
    tcPr = cell._tc.get_or_add_tcPr()
    for old in tcPr.findall(_qn("tcMar")):
        tcPr.remove(old)
    mar = _el("tcMar")
    for side, val in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        mar.append(_el(side, w=val, type="dxa"))
    _insert_ordered(tcPr, mar, TCPR_ORDER)


def set_table_borders(table, top=8, bottom=8, inside_h=4, color_top=NAVY,
                      color_inner=RULE):
    tblPr = table._tbl.tblPr
    for old in tblPr.findall(_qn("tblBorders")):
        tblPr.remove(old)
    b = _el("tblBorders")
    b.append(_el("top", val="single", sz=str(top), space="0", color=color_top))
    b.append(_el("bottom", val="single", sz=str(bottom), space="0", color=color_top))
    b.append(_el("left", val="nil"))
    b.append(_el("right", val="nil"))
    b.append(_el("insideH", val="single", sz=str(inside_h), space="0", color=color_inner))
    b.append(_el("insideV", val="nil"))
    _insert_ordered(tblPr, b, TBLPR_ORDER)


def set_table_width(table, cm=TEXT_W_CM):
    tblPr = table._tbl.tblPr
    for old in tblPr.findall(_qn("tblW")):
        tblPr.remove(old)
    _insert_ordered(tblPr, _el("tblW", w=str(int(cm * 566.93)), type="dxa"), TBLPR_ORDER)


def repeat_header(row):
    trPr = row._tr.get_or_add_trPr()
    if trPr.find(_qn("tblHeader")) is None:
        trPr.append(_el("tblHeader"))


def cant_split(row):
    trPr = row._tr.get_or_add_trPr()
    if trPr.find(_qn("cantSplit")) is None:
        trPr.append(_el("cantSplit"))


def para_border(p, side="bottom", sz=8, color=AMBER, space=4):
    pPr = p._p.get_or_add_pPr()
    pBdr = pPr.find(_qn("pBdr"))
    if pBdr is None:
        pBdr = _el("pBdr")
        _insert_ordered(pPr, pBdr, PPR_ORDER)
    e = _el(side, val="single", sz=str(sz), space=str(space), color=color)
    pBdr.append(e)


def run_font(run, name=BODY_FONT, size=None, bold=None, color=None, italic=None,
             spacing=None):
    run.font.name = name
    rPr = run._r.get_or_add_rPr()
    rFonts = rPr.find(_qn("rFonts"))
    if rFonts is None:
        rFonts = _el("rFonts")
        _insert_ordered(rPr, rFonts, RPR_ORDER)
    rFonts.set(_qn("ascii"), name)
    rFonts.set(_qn("hAnsi"), name)
    rFonts.set(_qn("eastAsia"), name)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold
    if italic is not None:
        run.font.italic = italic
    if color:
        run.font.color.rgb = RGBColor.from_string(color)
    if spacing is not None:
        e = _el("spacing", val=str(spacing))
        _insert_ordered(rPr, e, RPR_ORDER)


def style_font(style, name, size=None, bold=None, color=None):
    style.font.name = name
    rPr = style.element.get_or_add_rPr()
    rFonts = rPr.find(_qn("rFonts"))
    if rFonts is None:
        rFonts = _el("rFonts")
        _insert_ordered(rPr, rFonts, RPR_ORDER)
    for a in ("ascii", "hAnsi", "eastAsia"):
        rFonts.set(_qn(a), name)
    if size is not None:
        style.font.size = Pt(size)
    if bold is not None:
        style.font.bold = bold
    if color:
        style.font.color.rgb = RGBColor.from_string(color)


def add_page_field(p, instr="PAGE", size=8.2, color=MUTED):
    def fld(kind):
        r = p.add_run()
        e = _el("fldChar", fldCharType=kind)
        r._r.append(e)
        run_font(r, BODY_FONT, size, False, color)

    fld("begin")
    r = p.add_run()
    it = _el("instrText")
    it.set(qn("xml:space"), "preserve")
    it.text = " %s " % instr
    r._r.append(it)
    run_font(r, BODY_FONT, size, False, color)
    fld("separate")
    r = p.add_run("1")
    run_font(r, BODY_FONT, size, False, color)
    fld("end")


def add_para(doc, text="", font=BODY_FONT, size=10.5, bold=False, color=INK,
             align=None, before=0, after=0, line=None, spacing=None, style=None):
    p = doc.add_paragraph(style=style) if style else doc.add_paragraph()
    if align is not None:
        p.alignment = align
    pf = p.paragraph_format
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    if line is not None:
        pf.line_spacing = line
    if text:
        r = p.add_run(text)
        run_font(r, font, size, bold, color, spacing=spacing)
    return p


def text_width_cm(section):
    return (section.page_width - section.left_margin - section.right_margin) / 360000.0


# ---------------------------------------------------------------- 事实源
def _facts():
    try:
        with open(FACTS, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def fget(d, path, default=""):
    cur = d
    for k in path.split("."):
        if not isinstance(cur, dict) or k not in cur:
            return default
        cur = cur[k]
    return cur


# ---------------------------------------------------------------- 字体/标题/正文
def style_base(doc):
    # 封面/目录的段落有自己的样式，不能按正文 Normal 重排：从第一个 H1 开始才处理。
    all_paras = list(doc.paragraphs)
    body_i = next((i for i, p in enumerate(all_paras)
                   if p.style is not None and p.style.name == "Heading 1"), 0)
    body_paras = all_paras[body_i:]

    for name, font, size, color, bold in (
            ("Normal", BODY_FONT, 10.5, INK, None),
            ("Body Text", BODY_FONT, 10.5, INK, None),
            ("正文.note", BODY_FONT, 8.8, MUTED, None),
            ("正文.cap", BODY_FONT, 8.8, MUTED, None),
            ("成段引文", BODY_FONT, 9.8, "33414A", None),
            ("预设定格式的文本", MONO_FONT, 8.4, "24313A", None),
            ("源文本", MONO_FONT, 8.8, "7A4B1E", None),
            ("表格内容", BODY_FONT, 8.6, INK, None),
            ("Heading 1", HEAD_FONT, 17, NAVY, True),
            ("Heading 2", HEAD_FONT, 13.5, NAVY, True),
            ("Heading 3", HEAD_FONT, 11, TEAL, True),
            ("Heading 4", HEAD_FONT, 10.5, INK, True)):
        try:
            st = doc.styles[name]
        except KeyError:
            continue
        style_font(st, font, size, bold, color)
        st.font.italic = False

    for st_name in ("Normal", "Body Text", "表格内容"):
        try:
            doc.styles[st_name].paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
        except KeyError:
            pass

    for p in body_paras:
        sname = p.style.name if p.style is not None else ""
        if sname in ("Normal", "Body Text"):
            pf = p.paragraph_format
            pf.left_indent = Cm(0)
            pf.right_indent = Cm(0)
            pf.line_spacing = 1.58
            pf.space_before = Pt(0)
            pf.space_after = Pt(3)
            pf.alignment = WD_ALIGN_PARAGRAPH.LEFT
            pf.widow_control = True
            for r in p.runs:
                if r.style is not None and r.style.name == "源文本":
                    continue
                run_font(r, BODY_FONT, 10.5, None, INK)
        elif sname == "正文.note":
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(6)
            for r in p.runs:
                run_font(r, BODY_FONT, 8.8, None, MUTED)
        elif sname == "正文.cap":
            pf = p.paragraph_format
            pf.left_indent = Cm(0)
            pf.right_indent = Cm(0)
            pf.alignment = WD_ALIGN_PARAGRAPH.CENTER
            pf.space_before = Pt(3)
            pf.space_after = Pt(10)
            pf.keep_together = True
            for r in p.runs:
                run_font(r, BODY_FONT, 8.8, None, MUTED)
        elif sname == "成段引文":
            apply_blockquote(p)
        elif sname == "预设定格式的文本":
            apply_code_block(p)
        elif sname == "源文本":
            apply_inline_code(p)
        elif sname.startswith("Heading"):
            style_heading(p, int(sname[-1]))

    # 列表项：LO 给的是 BodyText + numPr，直接写 pPr 覆盖编号缩进
    for p in body_paras:
        numPr = p._p.pPr.numPr if p._p.pPr is not None else None
        if numPr is None:
            continue
        ilvl = 0
        try:
            ilvl = int(numPr.ilvl.val) if numPr.ilvl is not None else 0
        except Exception:
            pass
        pf = p.paragraph_format
        pf.left_indent = Cm(0.72 + 0.62 * ilvl)
        pf.first_line_indent = Cm(-0.42)
        pf.space_before = Pt(1.2)
        pf.space_after = Pt(1.2)
        pf.line_spacing = 1.45
        for r in p.runs:
            if r.style is not None and r.style.name == "源文本":
                continue
            run_font(r, BODY_FONT, 10.5, None, INK)

    # 图片段落与图注绑定，避免图在页底、题注翻页
    for p in body_paras:
        if p._p.xpath(".//w:drawing"):
            p.paragraph_format.keep_with_next = True
            p.paragraph_format.space_before = Pt(8)
            p.paragraph_format.space_after = Pt(0)
        nxt = p._p.getnext()
        if nxt is not None and nxt.tag == qn("w:tbl"):
            p.paragraph_format.keep_with_next = True


def style_heading(p, level):
    pf = p.paragraph_format
    pf.left_indent = Cm(0)
    pf.right_indent = Cm(0)
    pf.keep_with_next = True
    if level == 1:
        pf.page_break_before = True
        pf.space_before = Pt(8)
        pf.space_after = Pt(12)
        pf.line_spacing = 1.15
        para_border(p, "bottom", 14, AMBER, 6)
        for r in p.runs:
            run_font(r, HEAD_FONT, 17, True, NAVY)
    elif level == 2:
        pf.space_before = Pt(17)
        pf.space_after = Pt(6)
        pf.line_spacing = 1.2
        for r in p.runs:
            run_font(r, HEAD_FONT, 13.5, True, NAVY)
    elif level == 3:
        pf.space_before = Pt(13)
        pf.space_after = Pt(4)
        for r in p.runs:
            run_font(r, HEAD_FONT, 11, True, TEAL)
    else:
        pf.space_before = Pt(9)
        pf.space_after = Pt(3)
        for r in p.runs:
            run_font(r, HEAD_FONT, 10.5, True, INK)


def apply_blockquote(p):
    pf = p.paragraph_format
    pf.alignment = WD_ALIGN_PARAGRAPH.LEFT
    pf.left_indent = Cm(0.34)
    pf.right_indent = Cm(0.18)
    pf.space_before = Pt(3)
    pf.space_after = Pt(3)
    pf.line_spacing = 1.45
    para_border(p, "left", 18, AMBER, 8)
    shade_pr(p._p.get_or_add_pPr(), SAND)
    for r in p.runs:
        run_font(r, BODY_FONT, 9.8, None, "33414A")


def apply_code_block(p):
    pf = p.paragraph_format
    pf.alignment = WD_ALIGN_PARAGRAPH.LEFT
    pf.left_indent = Cm(0.22)
    pf.right_indent = Cm(0.1)
    pf.space_before = Pt(0)
    pf.space_after = Pt(0)
    pf.line_spacing = 1.18
    para_border(p, "left", 12, RULE, 6)
    shade_pr(p._p.get_or_add_pPr(), "F5F3EE")
    for r in p.runs:
        run_font(r, MONO_FONT, 8.4, None, "24313A")


def apply_inline_code(p):
    for r in p.runs:
        if r.style is not None and r.style.name == "源文本":
            run_font(r, MONO_FONT, 8.8, None, "7A4B1E")
            rPr = r._r.get_or_add_rPr()
            if rPr.find(_qn("shd")) is None:
                _insert_ordered(rPr, _el("shd", val="clear", color="auto",
                                         fill="F3F1EB"), RPR_ORDER)


# ---------------------------------------------------------------- 表格
NUM_RE = re.compile(r"^[−\-+]?[\d,]+(?:\.\d+)?(?:%|％)?$")


def style_tables(doc, tables):
    for ti, table in enumerate(tables):
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        set_table_borders(table)
        # dashboard 表单独处理：表头第一格 = 指标
        hdr = [c.text.strip() for c in table.rows[0].cells]
        # 极窄的“同值”列会把两字表头竖排；从最宽的列借 0.1–0.2cm 给它。
        for ci, name in enumerate(hdr):
            if name in ("同值", "同值队数", "日期", "提交日", "截止日", "时间",
                        "结算", "结算价"):
                cur = table.columns[ci].width
                target = Emu((1700 if name in ("结算", "结算价")
                              else 1100 if name in ("日期", "提交日", "截止日", "时间")
                              else 760) * 635)
                if cur < target:
                    widths = [c.width for c in table.columns]
                    donor = max((j for j in range(len(widths)) if j != ci),
                                key=lambda j: widths[j])
                    delta = target - cur
                    if widths[donor] - delta > Cm(1.3):
                        table.columns[ci].width = target
                        table.columns[donor].width = Emu(widths[donor] - delta)
        is_dash = hdr[:2] == ["指标", "当前值"]
        is_a46 = hdr[:2] == ["日期", "改动"]
        # A1.1 数据源台账：8 列里“采集时间/原始出处/用途”都是长文本，
        # 自动分宽会把“采集时间”压成一字一行；这里给固定的人读宽度（总 15.6cm）。
        if hdr and hdr[0] == "#" and any("采集时间" in h for h in hdr) and len(hdr) == 8:
            fixed = [397, 1303, 2153, 1530, 680, 1020, 453, 1303]
            for i, w in enumerate(fixed):
                table.columns[i].width = Emu(w * 635)
        # A1.1 合并“字段/行数”后的 6 列版：给长文本列人读宽度（总 15.9cm）。
        if (hdr and hdr[0] == "#" and len(hdr) == 6 and "数据集" in hdr[1]):
            fixed = [340, 2400, 2150, 1400, 1200, 1500]
            for i, w in enumerate(fixed):
                table.columns[i].width = Emu(w * 635)
        # 3.1 指标冲突表：5 列的语义宽度固定，避免“维度/指标”两列被压成竖排。
        if hdr[:5] == ["维度", "指标", "高分动作", "与谁冲突", "实测结论"]:
            fixed = [700, 1500, 2200, 1500, 3284]
            for i, w in enumerate(fixed):
                table.columns[i].width = Emu(w * 635)
        # 7.7 风险开关表：首列“旗标（anchor.decide）”不能被压成两行/裁字。
        if hdr and hdr[0].startswith("旗标") and len(hdr) == 4:
            fixed = [1800, 3000, 2400, 1984]
            for i, w in enumerate(fixed):
                table.columns[i].width = Emu(w * 635)
        nrows = len(table.rows)
        ncols = len(table.columns)
        # 每列是否纯数值（用于右对齐）
        numeric = [True] * ncols
        for ci in range(ncols):
            seen = 0
            for ri in range(1, nrows):
                txt = table.cell(ri, ci).text.strip()
                if not txt:
                    continue
                seen += 1
                if len(txt) > 24 or not NUM_RE.match(txt.replace(" ", "")):
                    numeric[ci] = False
        keep_table = nrows <= 5
        row_lens = [sum(len(c.text) for c in row.cells) for row in table.rows]
        # 长文本表（台账/代码清单）：缩短行高、允许超长行跨页，避免“标题孤页”
        dense = nrows > 5 and (max(row_lens) > 900 or sum(row_lens) / nrows > 260)
        for ri, row in enumerate(table.rows):
            if row_lens[ri] <= 600:
                cant_split(row)
            if ri == 0:
                repeat_header(row)
            for ci, cell in enumerate(row.cells):
                tight = is_a46 or dense
                set_cell_margins(cell, 42 if tight else 55,
                                 62 if tight else 75,
                                 42 if tight else 55,
                                 62 if tight else 75)
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                if ri == 0:
                    set_cell_shading(cell, NAVY)
                    for p in cell.paragraphs:
                        p.paragraph_format.space_before = Pt(1)
                        p.paragraph_format.space_after = Pt(1)
                        p.paragraph_format.line_spacing = 1.15
                        for r in p.runs:
                            run_font(r, HEAD_FONT, 7.8 if tight else 8.3, True, WHITE)
                else:
                    if ri % 2 == 0:
                        set_cell_shading(cell, ZEBRA)
                    for p in cell.paragraphs:
                        p.paragraph_format.space_before = Pt(1)
                        p.paragraph_format.space_after = Pt(1)
                        p.paragraph_format.line_spacing = 1.15 if tight else 1.3
                        if keep_table and ri < nrows - 1:
                            p.paragraph_format.keep_with_next = True
                        if numeric[ci]:
                            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                        for r in p.runs:
                            if r.style is not None and r.style.name in ("源文本",):
                                run_font(r, MONO_FONT, 7.7 if tight else 8.0, None, "7A4B1E")
                            else:
                                run_font(r, BODY_FONT, 7.9 if dense else 7.8 if is_a46 else 8.5,
                                         None, INK)
                if is_dash and ri > 0 and ci == 1:
                    for p in cell.paragraphs:
                        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
                        for r in p.runs:
                            run_font(r, HEAD_FONT, 13.5, True, NAVY)


# ---------------------------------------------------------------- 封面 / 目录
def _new_table_before(doc, ref, rows, cols):
    t = doc.add_table(rows=rows, cols=cols)
    ref._p.addprevious(t._tbl)
    return t


def _new_para_before(doc, ref, text="", **kw):
    p = add_para(doc, text, **kw)
    ref._p.addprevious(p._p)
    return p


def _cell_text(cell, text, font=BODY_FONT, size=10, bold=False, color=INK,
               align=None, before=0, after=0, line=None, spacing=None):
    p = cell.paragraphs[0]
    p.text = ""
    if align is not None:
        p.alignment = align
    p.paragraph_format.space_before = Pt(before)
    p.paragraph_format.space_after = Pt(after)
    if line is not None:
        p.paragraph_format.line_spacing = line
    r = p.add_run(text)
    run_font(r, font, size, bold, color, spacing=spacing)
    return p


def _cell_add(cell, text, **kw):
    p = cell.add_paragraph()
    p.paragraph_format.space_before = Pt(kw.pop("before", 0))
    p.paragraph_format.space_after = Pt(kw.pop("after", 0))
    if kw.get("align") is not None:
        p.alignment = kw.pop("align")
    r = p.add_run(text)
    run_font(r, kw.pop("font", BODY_FONT), kw.pop("size", 10),
             kw.pop("bold", False), kw.pop("color", INK),
             spacing=kw.pop("spacing", None))
    return p


def build_cover(doc, ref, facts):
    score = fget(facts, "official.values.score", 0)
    srank = fget(facts, "official.values.score_rank", "")
    qual = fget(facts, "official.score.qualified", "")
    mae = fget(facts, "official.values.mae", 0)
    mrank = fget(facts, "official.values.mae_rank", "")
    teams = fget(facts, "official.teams", "")
    vdays = fget(facts, "official.values.valid_submit_days", "")
    vrank = fget(facts, "official.values.valid_submit_rank", "")
    cum = fget(facts, "official.values.cum_ret", 0)
    crank = fget(facts, "official.values.cum_ret_rank", "")
    tdate = fget(facts, "official.table_date", "")
    days = fget(facts, "official.score_days", "")

    # 顶部留白
    p = _new_para_before(doc, ref, before=0, after=0)
    p.paragraph_format.line_spacing = 1.0
    p.add_run("").font.size = Pt(30)

    # 深色主视觉
    hero = _new_table_before(doc, ref, 1, 1)
    set_table_width(hero)
    hero.autofit = False
    cell = hero.cell(0, 0)
    cell.width = Cm(TEXT_W_CM)
    set_cell_shading(cell, NAVY)
    set_cell_margins(cell, 560, 620, 560, 620)
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    _cell_text(cell, "2026 年四川省大学生数据科学与统计建模竞赛 · 复赛",
               HEAD_FONT, 9.6, False, "C9D6DB", before=0, after=12, spacing=24)
    _cell_add(cell, "以数观油，以智决策", font=HEAD_FONT, size=27, bold=True,
              color=WHITE, before=0, after=6, line=1.12)
    _cell_add(cell, "布伦特原油 T+1 结算价预测与目标仓位决策",
              font=BODY_FONT, size=13.5, bold=False, color="E8D9BC",
              before=4, after=2)

    # 四张指标卡
    p = _new_para_before(doc, ref, before=0, after=0)
    p.paragraph_format.line_spacing = 1.0
    p.add_run("").font.size = Pt(14)
    stats = _new_table_before(doc, ref, 1, 4)
    set_table_width(stats)
    stats.autofit = False
    cards = [("综合得分", "%.4f" % score, "第 %s / %s" % (srank, qual)),
             ("累计 MAE", "%.4f" % mae, "第 %s / %s" % (mrank, teams)),
             ("有效提交", "%s / %s" % (vdays, days), "第 %s" % vrank),
             ("累计收益", "%+.2f%%" % (cum * 100), "第 %s / %s" % (crank, teams))]
    for i, (label, value, sub) in enumerate(cards):
        c = stats.cell(0, i)
        c.width = Cm(TEXT_W_CM / 4)
        set_cell_shading(c, SAND if i % 2 == 0 else "F2F0EA")
        set_cell_margins(c, 150, 130, 150, 130)
        c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        _cell_text(c, label, HEAD_FONT, 8.0, False, MUTED, before=0, after=3,
                   spacing=12)
        _cell_add(c, value, font=HEAD_FONT, size=16.5, bold=True, color=NAVY,
                  before=2, after=1)
        _cell_add(c, sub, font=BODY_FONT, size=8.0, bold=False, color=TEAL,
                  before=1, after=0)
        # 顶部琥珀细线
        tcPr = c._tc.get_or_add_tcPr()
        borders = _el("tcBorders")
        borders.append(_el("top", val="single", sz="18", space="0", color=AMBER))
        _insert_ordered(tcPr, borders, TCPR_ORDER)

    # 团队与版本
    p = _new_para_before(doc, ref, before=0, after=0)
    p.paragraph_format.line_spacing = 1.0
    p.add_run("").font.size = Pt(26)
    info = _new_table_before(doc, ref, 2, 4)
    set_table_width(info)
    info.autofit = False
    rows = [("团队 ID", "ID711504137", "学校", "西南财经大学"),
            ("队长", "熊懿平", "队员", "***")]
    for ri, row in enumerate(rows):
        for ci in range(4):
            c = info.cell(ri, ci)
            c.width = Cm(TEXT_W_CM / 4)
            set_cell_margins(c, 50, 40, 50, 40)
            c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            if ci % 2 == 0:
                _cell_text(c, row[ci], HEAD_FONT, 8.2, False, MUTED, before=0, after=0)
            else:
                _cell_text(c, row[ci], BODY_FONT, 10.2, True, INK, before=0, after=0)

    # 说明
    p = _new_para_before(doc, ref, before=18, after=0)
    para_border(p, "top", 6, RULE, 8)
    p.paragraph_format.space_before = Pt(16)
    r = p.add_run("数据时点  %s　｜　官方口径  最新一份表（截止 %s，%s 个记分日）"
                  % ("2026-10-29", tdate, days))
    run_font(r, BODY_FONT, 8.6, False, MUTED)
    p2 = _new_para_before(doc, ref, before=2, after=0)
    r = p2.add_run("本报告全部数字由 scripts/report_facts.py 现算，build_report.py 逐项校验；"
                   "文中 § 编号指本报告，docs/03 § 指内部实测日志。")
    run_font(r, BODY_FONT, 8.2, False, MUTED)


def build_toc(doc, ref):
    title = _new_para_before(doc, ref, "目录", font=HEAD_FONT, size=21, bold=True,
                             color=NAVY, before=0, after=2, spacing=40)
    title.paragraph_format.page_break_before = True
    sub = _new_para_before(doc, ref, "CONTENTS", font=HEAD_FONT, size=8.2, bold=False,
                           color=MUTED, before=0, after=8, spacing=60)
    para_border(sub, "bottom", 8, AMBER, 4)

    entries = [(p.style.name, p.text.strip()) for p in doc.paragraphs
               if p.style is not None
               and p.style.name in ("Heading 1", "Heading 2") and p.text.strip()]
    for lvl, txt in entries:
        p = _new_para_before(doc, ref, before=0, after=0)
        p.style = doc.styles["TOC Entry 1" if lvl == "Heading 1" else "TOC Entry 2"]
        p.paragraph_format.tab_stops.add_tab_stop(
            Cm(TEXT_W_CM - 0.1), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        if lvl == "Heading 1":
            p.paragraph_format.space_before = Pt(8)
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.keep_with_next = True
            r = p.add_run(txt)
            run_font(r, HEAD_FONT, 10.4, True, NAVY)
        else:
            p.paragraph_format.left_indent = Cm(0.46)
            p.paragraph_format.space_before = Pt(1.1)
            p.paragraph_format.space_after = Pt(1.1)
            r = p.add_run(txt)
            run_font(r, BODY_FONT, 8.8, False, INK)
        p.add_run("\t").font.color.rgb = RGBColor.from_string(RULE)
        n = p.add_run("–")
        run_font(n, HEAD_FONT, 8.6, lvl == "Heading 1", NAVY if lvl == "Heading 1" else MUTED)


def build_headers(section):
    section.different_first_page_header_footer = True
    # 第一页（封面）留空
    section.first_page_header.is_linked_to_previous = False
    section.first_page_footer.is_linked_to_previous = False

    hp = section.header.paragraphs[0]
    hp.text = ""
    hp.paragraph_format.tab_stops.add_tab_stop(
        Cm(TEXT_W_CM - 0.1), WD_TAB_ALIGNMENT.RIGHT)
    r = hp.add_run("布伦特原油 T+1 结算价预测与目标仓位决策")
    run_font(r, BODY_FONT, 8.0, False, MUTED)
    hp.add_run("\t")
    r = hp.add_run("ID711504137 · 复赛报告")
    run_font(r, BODY_FONT, 8.0, False, MUTED)
    para_border(hp, "bottom", 4, RULE, 3)

    fp = section.footer.paragraphs[0]
    fp.text = ""
    fp.paragraph_format.tab_stops.add_tab_stop(
        Cm(TEXT_W_CM - 0.1), WD_TAB_ALIGNMENT.RIGHT)
    r = fp.add_run("2026 年四川省大学生数据科学与统计建模竞赛")
    run_font(r, BODY_FONT, 8.0, False, MUTED)
    fp.add_run("\t")
    r = fp.add_run("第 ")
    run_font(r, BODY_FONT, 8.2, False, MUTED)
    add_page_field(fp, "PAGE")
    r = fp.add_run(" 页 / 共 ")
    run_font(r, BODY_FONT, 8.2, False, MUTED)
    add_page_field(fp, "NUMPAGES")
    r = fp.add_run(" 页")
    run_font(r, BODY_FONT, 8.2, False, MUTED)
    para_border(fp, "top", 4, RULE, 4)


# ---------------------------------------------------------------- 主入口
def style_docx(path):
    doc = Document(path)
    facts = _facts()
    body_tables = list(doc.tables)          # 先记住正文表格，封面/目录的新表不参与统一样式

    # 页边距与页眉页脚距离（版心宽度保持 16.2cm，fit_tables 已按它算列宽）
    for sec in doc.sections:
        sec.left_margin = Cm(2.4)
        sec.right_margin = Cm(2.4)
        sec.top_margin = Cm(2.2)
        sec.bottom_margin = Cm(2.1)
        sec.header_distance = Cm(0.95)
        sec.footer_distance = Cm(0.85)

    # 找到正文第一个 H1，封面和目录都插在它前面
    ref = next((p for p in doc.paragraphs
                if p.style is not None and p.style.name == "Heading 1"), None)
    if ref is None:
        raise RuntimeError("找不到 Heading 1，无法插入封面")

    # 删除正文前可能残留的空段落
    body = doc.element.body
    while True:
        prev = ref._p.getprevious()
        if prev is None or prev.tag != qn("w:p"):
            break
        if "".join(prev.itertext()).strip():
            break
        body.remove(prev)

    build_cover(doc, ref, facts)

    # 目录条目的专属样式：_update_toc_once() 靠它认目录，不靠文本猜。
    for nm, size, bold, color in (("TOC Entry 1", 10.4, True, NAVY),
                                  ("TOC Entry 2", 8.8, False, INK)):
        try:
            st = doc.styles[nm]
        except KeyError:
            st = doc.styles.add_style(nm, WD_STYLE_TYPE.PARAGRAPH)
        style_font(st, BODY_FONT, size, bold, color)
    build_toc(doc, ref)
    build_headers(doc.sections[0])
    style_base(doc)
    style_tables(doc, body_tables)

    cp = doc.core_properties
    cp.title = "布伦特原油 T+1 结算价预测与目标仓位决策 · 复赛报告"
    cp.author = "熊懿平 等（ID711504137）"
    cp.subject = "2026 年四川省大学生数据科学与统计建模竞赛"
    cp.keywords = "布伦特原油；T+1 结算价；目标仓位；PIT；多智能体"
    cp.comments = "数字由 scripts/report_facts.py 现算；版式由 scripts/style_report.py 生成。"

    doc.save(path)
    print("版式：封面 + 目录（%d 条）+ 页眉页脚 + %d 张正文表格已重排"
          % (len([p for p in doc.paragraphs
                  if p.style is not None and p.style.name in ("Heading 1", "Heading 2")]), len(body_tables)))


def _norm(s):
    return re.sub(r"[\s​　]", "", s)


def update_toc_pages(path, max_passes=2):
    """渲染 PDF，按标题在 PDF 里的实际页码回写目录。页码变了就再跑一轮。"""
    for k in range(max_passes):
        changed = _update_toc_once(path)
        if not changed:
            break


def _pdf_pages(path):
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(["soffice", "--headless", "--convert-to", "pdf",
                        "--outdir", td, path], capture_output=True, timeout=600)
        pdf = os.path.join(td, os.path.splitext(os.path.basename(path))[0] + ".pdf")
        if not os.path.exists(pdf):
            return None
        txt = os.path.join(td, "t.txt")
        subprocess.run(["pdftotext", "-layout", pdf, txt], capture_output=True,
                       timeout=180)
        if not os.path.exists(txt):
            return None
        raw = open(txt, encoding="utf-8", errors="ignore").read()
    return raw.split("\f")


def _update_toc_once(path):
    pages = _pdf_pages(path)
    if pages is None:
        print("   ！目录页码：PDF 渲染失败，保留占位符")
        return False
    norms = [_norm(pg) for pg in pages]
    header = _norm("布伦特原油 T+1 结算价预测与目标仓位决策")
    # 正文起点：去掉页眉/页脚后，第一行是“1. 摘要”的那一页。
    body_start = 0
    for i, pg in enumerate(pages):
        lines = [ln.strip() for ln in pg.splitlines() if ln.strip()]
        if lines and header in _norm(lines[0]):
            lines = lines[1:]
        if lines and "第" in lines[-1] and "页" in lines[-1]:
            lines = lines[:-1]
        if lines and _norm(lines[0]).startswith("1.摘要"):
            body_start = i
            break
    doc = Document(path)
    entries = []
    for p in doc.paragraphs:
        if p.style is None or p.style.name not in ("TOC Entry 1", "TOC Entry 2") or not p.runs:
            continue
        if "\t" not in p.text:
            continue
        head = p.text.rsplit("\t", 1)[0].strip()
        if head:
            entries.append((p, head, p.runs[-1]))
    if not entries:
        print("   ！目录页码：没找到目录段落")
        return False
    cursor = body_start
    changed = 0
    for p, head, run in entries:
        target = _norm(head)
        found = None
        for i in range(cursor, len(norms)):
            if target and target in norms[i]:
                found = i
                break
        if found is None:
            for i in range(body_start, len(norms)):
                if target and target in norms[i]:
                    found = i
                    break
        if found is None:
            continue
        want = str(found + 1)
        if run.text.strip() != want:
            run.text = want
            changed += 1
        cursor = max(cursor, found)
    if changed:
        doc.save(path)
    print("   目录页码：%d 条已回写（正文起于第 %d 页）" % (changed, body_start + 1))
    return changed > 0


if __name__ == "__main__":
    import sys
    style_docx(sys.argv[1])
    update_toc_pages(sys.argv[1])
