# -*- coding: utf-8 -*-
r"""按官方 2026 复赛格式生成报告（当前支持第 1–2 章试读）。

用法：
  python3 scripts/build_official_report.py --out audit_out/official_pilot/第1-2章_试读.docx \
      docs/报告/复赛重写/sections/01-引言.md docs/报告/复赛重写/sections/02-初赛方案与实施.md

约定：
  - 以 docs/报告/复赛指引.docx 的封面/扉页/声明为底，删除前面的“复赛指引”说明页；
  - Markdown 语法：`#/##/###` 标题、空行分段、`TABLE 表 x-y ...` 表格、
    `FIGURE 图 x-y ... | path` 图、`FORMULA latex` 公式（自动编号）、`NOTE ...` 表注；
  - 正文小四宋体、1.37 倍行距、首行缩进 2 字符；标题按官方字号；
  - 表格默认全部居中（按用户 2026-11-08 的 Word 修改口径），密集表加浅灰行线；
  - 公式用 latex2mathml + mathml2omml 转 OMML，避免 \hat 之类 accent（会渲染成倒问号）。
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

from docx import Document
from docx.shared import Cm, Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'docs', '报告', '复赛指引.docx')
VENV = os.path.join(ROOT, '.venv-formula', 'lib', 'python3.12', 'site-packages')
sys.path.insert(0, VENV)

CM = 567
TEXT_W = 11906 - round(3.45 * CM) * 2
TEXT_W_CM = TEXT_W / CM
# 横向页：按官方模板第 6 节（A4 横向，pgSz 16838×11906，pgMar 上下 1800、左右 1440）
LAND_W, LAND_MAR = 16838, 1440
LAND_TEXT_W = LAND_W - LAND_MAR * 2


# ---------------------------------------------------------------- 低层格式
def set_run_font(run, east='宋体', ascii_='Times New Roman', size=12, bold=None, color=None):
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.find(qn('w:rFonts'))
    if rFonts is None:
        rFonts = OxmlElement('w:rFonts')
        rPr.insert(0, rFonts)
    rFonts.set(qn('w:ascii'), ascii_)
    rFonts.set(qn('w:hAnsi'), ascii_)
    rFonts.set(qn('w:eastAsia'), east)
    rFonts.set(qn('w:cs'), ascii_)
    for tag, val in (('w:sz', str(int(size * 2))), ('w:szCs', str(int(size * 2)))):
        e = rPr.find(qn(tag))
        if e is None:
            e = OxmlElement(tag)
            rPr.append(e)
        e.set(qn('w:val'), val)
    if bold is not None:
        for tag in ('w:b', 'w:bCs'):
            e = rPr.find(qn(tag))
            if bold and e is None:
                e = OxmlElement(tag)
                rPr.append(e)
            if e is not None:
                e.set(qn('w:val'), '1' if bold else '0')
    if color:
        e = rPr.find(qn('w:color'))
        if e is None:
            e = OxmlElement('w:color')
            rPr.append(e)
        e.set(qn('w:val'), color)


def set_para(p, align=WD_ALIGN_PARAGRAPH.JUSTIFY, line=329, before=0, after=0,
             first_chars=200, first_twips=480, keep_next=False):
    pPr = p._p.get_or_add_pPr()
    sp = pPr.find(qn('w:spacing'))
    if sp is None:
        sp = OxmlElement('w:spacing')
        pPr.append(sp)
    sp.set(qn('w:line'), str(line))
    sp.set(qn('w:lineRule'), 'auto')
    sp.set(qn('w:before'), str(int(before * 20)))
    sp.set(qn('w:after'), str(int(after * 20)))
    ind = pPr.find(qn('w:ind'))
    if ind is None:
        ind = OxmlElement('w:ind')
        pPr.append(ind)
    if first_chars:
        ind.set(qn('w:firstLineChars'), str(first_chars))
        ind.set(qn('w:firstLine'), str(first_twips))
    else:
        for k in ('w:firstLineChars', 'w:firstLine'):
            if ind.get(qn(k)) is not None:
                del ind.attrib[qn(k)]
    if keep_next:
        pPr.append(OxmlElement('w:keepNext'))
    p.alignment = align


def add_runs_with_markup(p, text, size=12, east='宋体', bold=False):
    """支持 **粗体**、`代码` 与 $行内公式$ 的轻量行内标记。"""
    pos = 0
    token = re.compile(r'(\*\*.+?\*\*|`[^`]+`|\$[^$\n]+\$)')
    for m in token.finditer(text):
        if m.start() > pos:
            r = p.add_run(text[pos:m.start()])
            set_run_font(r, east=east, size=size, bold=bold)
        tok = m.group(0)
        if tok.startswith('**'):
            r = p.add_run(tok[2:-2])
            set_run_font(r, east=east, size=size, bold=True)
        elif tok.startswith('`'):
            r = p.add_run(tok[1:-1])
            set_run_font(r, east='Consolas', ascii_='Consolas', size=size - 1.5)
        else:
            # 行内公式：转 OMML 直接挂在段落里，避免正文出现字面 $
            try:
                p._p.append(_omml(tok[1:-1]))
            except Exception:
                r = p.add_run(tok[1:-1])
                set_run_font(r, east=east, size=size, bold=bold)
        pos = m.end()
    if pos < len(text):
        r = p.add_run(text[pos:])
        set_run_font(r, east=east, size=size, bold=bold)


def _softbr(text):
    """数字串之间补零宽空格：LibreOffice 不把 "、" 当断行点（后面紧跟数字时），
    "10/12（−0.0369%）、10/16（…）" 这类长串会整串挪到下一行、上一行被拉伸成
    "五 个 亏 损 日 为"。在 、 后插入 U+200B 给出断行点（Word 同样识别，且不显示）。"""
    return re.sub(r'(?<=、)(?=\d)', '\u200b', text)


def add_para(doc, text='', size=12, east='宋体', bold=False,
             align=WD_ALIGN_PARAGRAPH.JUSTIFY, line=329, before=0, after=0,
             first_chars=200, first_twips=480, keep_next=False):
    p = doc.add_paragraph()
    set_para(p, align=align, line=line, before=before, after=after,
             first_chars=first_chars, first_twips=first_twips, keep_next=keep_next)
    if text:
        add_runs_with_markup(p, _softbr(text), size=size, east=east, bold=bold)
    return p


def add_heading(doc, text, level, page_break=False):
    p = doc.add_paragraph(style='Heading %d' % level)
    pPr = p._p.get_or_add_pPr()
    numPr = pPr.find(qn('w:numPr'))
    if numPr is not None:
        pPr.remove(numPr)
    if page_break:
        p.paragraph_format.page_break_before = True
    r = p.add_run(text)
    if level == 1:
        set_run_font(r, east='宋体', size=22, bold=True)
        set_para(p, align=WD_ALIGN_PARAGRAPH.LEFT, line=576, before=17, after=16.4,
                 first_chars=0, keep_next=True)
    elif level == 2:
        set_run_font(r, east='黑体', size=16, bold=True)
        set_para(p, align=WD_ALIGN_PARAGRAPH.LEFT, line=413, before=13, after=13,
                 first_chars=0, keep_next=True)
    else:
        set_run_font(r, east='黑体', size=12, bold=True)
        set_para(p, align=WD_ALIGN_PARAGRAPH.LEFT, line=240, before=13, after=13,
                 first_chars=0, keep_next=True)
    return p


# ---------------------------------------------------------------- 表格
# 表格宽度用真实字体实测：中文=宋体替代（Noto Serif CJK），西文=Times 度量兼容（Liberation Serif）
_FONT_CJK = '/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc'
_FONT_LAT = '/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf'
_FONT_CACHE = {}


def _font(path, px):
    key = (path, px)
    if key not in _FONT_CACHE:
        from PIL import ImageFont
        _FONT_CACHE[key] = ImageFont.truetype(path, px)
    return _FONT_CACHE[key]


def _text_pt(text, size_pt):
    """返回字符串在给定字号下的排印宽度（pt）。"""
    px = max(int(round(size_pt * 20)), 20)
    cjk, lat = _font(_FONT_CJK, px), _font(_FONT_LAT, px)
    total = 0.0
    for ch in str(text):
        total += cjk.getlength(ch) if ord(ch) > 127 else lat.getlength(ch)
    return total / 20.0


def _text_tw(text, size_pt):
    return _text_pt(text, size_pt) * 20


TABLE_FONT_SIZE = float(os.environ.get('TABLE_FONT', '10.5'))  # 官方：表格内容宋体五号
CELL_MAR_TW = 130   # 左右各 60 twips + 少量余量
CELL_PAD_TW = 25


def _tokens(s):
    """不可断行的最小单元：西文按空格切，中文按 2 字切（避免孤字行）。

    只有东亚全角字符（W/F）才允许逐字断行；−、± 等数学符号与 ASCII
    一起并入词内，避免“−74.61%”被当成「− / 74.61%」拆开测宽。
    """
    import unicodedata
    out = []
    for chunk in re.split(r'(\s+)', str(s)):
        if not chunk.strip():
            continue
        buf = ''
        for ch in chunk:
            if unicodedata.east_asian_width(ch) in ('W', 'F'):
                if buf:
                    out.append(buf)
                    buf = ''
                out.append(ch)
            else:
                buf += ch
        if buf:
            out.append(buf)
    if not out:
        return [str(s)]
    # 相邻两个中文字符合并成最小单元，降低“单字一行”的概率
    merged, i = [], 0
    while i < len(out):
        t = out[i]
        if len(t) == 1 and ord(t) > 127 and i + 1 < len(out) and len(out[i + 1]) == 1 and ord(out[i + 1]) > 127:
            merged.append(t + out[i + 1])
            i += 2
        else:
            merged.append(t)
            i += 1
    return merged


def _auto_widths(data, cols, size_pt, text_w=None):
    """按实测文字宽度分配列宽（twips）。返回 (widths, wraps)。"""

    def _w(s):
        return max(_text_tw(ln, size_pt) for ln in str(s).split('\n'))

    TW = text_w or TEXT_W
    need = [max(_w(row[ci]) for row in data) + CELL_MAR_TW + CELL_PAD_TW
            for ci in range(cols)]
    floor = [max(max(_text_tw(t, size_pt) for t in _tokens(row[ci])) + CELL_MAR_TW + CELL_PAD_TW
                 for row in data) for ci in range(cols)]
    total = sum(need)
    if total <= TW:
        # 表格统一与正文同宽：按内容比例放大，列间留白均匀
        f = TW / total
        widths = [int(w * f) for w in need]
    else:
        widths = list(need)
        frozen = set()
        for _ in range(cols + 3):
            free = [i for i in range(cols) if i not in frozen]
            cur = sum(widths[i] for i in frozen)
            budget = TW - cur
            free_need = sum(need[i] for i in free)
            if free_need <= budget or not free:
                break
            f = budget / free_need
            for i in free:
                widths[i] = max(int(need[i] * f), int(floor[i]))
            for i in free:
                if widths[i] > int(need[i] * f) + 1:
                    frozen.add(i)
        if sum(widths) > TW:
            over = sum(widths) - TW
            order = sorted(range(cols), key=lambda i: widths[i] - floor[i], reverse=True)
            for i in order:
                cut = min(over, widths[i] - floor[i])
                if cut > 0:
                    widths[i] -= cut
                    over -= cut
                if over <= 0:
                    break
    widths[-1] += TW - sum(widths)
    wrapped = sum(1 for ci in range(cols) for row in data
                  if _text_tw(row[ci], size_pt) + CELL_MAR_TW + CELL_PAD_TW > widths[ci])
    return widths, wrapped


def _cell_kind(data, ci, size_pt):
    vals = [str(row[ci]).strip() for row in data[1:] if str(row[ci]).strip()]
    if not vals:
        return 'center'
    if all(re.fullmatch(r'[-+]?\d+(?:\.\d+)?%?', v) for v in vals):
        # 大表用右对齐便于纵向扫读；小表居中，避免与表头错位
        return 'right' if len(data) >= 12 else 'center'
    if max(_text_tw(v, size_pt) for v in vals) <= 85:   # ≈3.0 cm
        return 'center'
    return 'left'


def _set_cell_border(cell, **kwargs):
    tcPr = cell._tc.get_or_add_tcPr()
    tcBorders = tcPr.find(qn('w:tcBorders'))
    if tcBorders is None:
        tcBorders = OxmlElement('w:tcBorders')
        tcPr.append(tcBorders)
    for edge, spec in kwargs.items():
        el = tcBorders.find(qn('w:' + edge))
        if el is None:
            el = OxmlElement('w:' + edge)
            tcBorders.append(el)
        el.set(qn('w:val'), spec.get('val', 'single'))
        el.set(qn('w:sz'), str(spec.get('sz', 4)))
        el.set(qn('w:space'), '0')
        el.set(qn('w:color'), spec.get('color', '000000'))


def add_table(doc, data, caption=None, note=None, widths_pct=None, text_w=None,
              no_split=False):
    TW = text_w or TEXT_W
    # 表头前缀标记强制该列对齐：# 居中、< 靠左、> 靠右（标记不打印）
    data = [list(r) for r in data]
    force_align = {}
    for ci in range(len(data[0])):
        h = data[0][ci]
        if h[:1] in ('#', '<', '>'):
            force_align[ci] = {'#': 'center', '<': 'left', '>': 'right'}[h[0]]
            data[0][ci] = h[1:].strip()
    if caption:
        cbefore = 3.0 if text_w else 5.25
        add_para(doc, caption, size=10.5, east='黑体', bold=True,
                 align=WD_ALIGN_PARAGRAPH.CENTER, line=240, before=cbefore,
                 after=cbefore, first_chars=0, keep_next=True)
    rows, cols = len(data), len(data[0])
    font_size = TABLE_FONT_SIZE
    if widths_pct and len(widths_pct) == cols:
        widths = [max(int(TW * x / 100), int(TW * 0.03)) for x in widths_pct]
        widths[-1] += TW - sum(widths)
    else:
        widths, _wrapped = _auto_widths(data, cols, font_size, text_w=TW)
    kinds = [_cell_kind(data, ci, font_size) for ci in range(cols)]
    for ci, k in force_align.items():
        kinds[ci] = k
    if all(k == 'center' for k in kinds):
        aligns = [WD_ALIGN_PARAGRAPH.CENTER] * cols
    else:
        aligns = [{'right': WD_ALIGN_PARAGRAPH.RIGHT,
                   'center': WD_ALIGN_PARAGRAPH.CENTER,
                   'left': WD_ALIGN_PARAGRAPH.LEFT}[k] for k in kinds]
    table = doc.add_table(rows=rows, cols=cols)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    tbl = table._tbl
    tblPr = tbl.tblPr
    # 按 OOXML schema 顺序重建 tblPr（顺序错会被 Word/LO 忽略）
    for tag in ('w:tblW', 'w:jc', 'w:tblBorders', 'w:tblLayout', 'w:tblCellMar'):
        for e in tblPr.findall(qn(tag)):
            tblPr.remove(e)
    tblW = OxmlElement('w:tblW')
    tblW.set(qn('w:w'), str(TW))
    tblW.set(qn('w:type'), 'dxa')
    tblPr.append(tblW)
    jc = OxmlElement('w:jc')
    jc.set(qn('w:val'), 'center')
    tblPr.append(jc)
    tblBorders = OxmlElement('w:tblBorders')
    for edge, val, sz in (('top', 'single', 12), ('left', 'nil', 0), ('bottom', 'single', 12),
                          ('right', 'nil', 0), ('insideH', 'nil', 0), ('insideV', 'nil', 0)):
        e = OxmlElement('w:' + edge)
        e.set(qn('w:val'), val)
        e.set(qn('w:sz'), str(sz))
        e.set(qn('w:space'), '0')
        e.set(qn('w:color'), '000000')
        tblBorders.append(e)
    tblPr.append(tblBorders)
    layout = OxmlElement('w:tblLayout')
    layout.set(qn('w:type'), 'fixed')
    tblPr.append(layout)
    # 官方只规定“表格内容 宋体五号 单倍行距”，单元格上下留白未规定；
    # 留 60 twips（3pt）上下内边距，行高更透气，且不动单倍行距本身
    # 横向宽表（16 列×20 行）行距收紧到 20 twips，争取一页放下；纵向表保持 60 的透气度
    vmar = 0 if text_w else 60
    mar = OxmlElement('w:tblCellMar')
    for side, w in (('top', vmar), ('left', 60), ('bottom', vmar), ('right', 60)):
        e = OxmlElement('w:' + side)
        e.set(qn('w:w'), str(w))
        e.set(qn('w:type'), 'dxa')
        mar.append(e)
    tblPr.append(mar)
    for i, gc in enumerate(tbl.tblGrid.findall(qn('w:gridCol'))):
        gc.set(qn('w:w'), str(widths[i]))
    for ri, row in enumerate(data):
        tr = table.rows[ri]._tr
        trPr = tr.get_or_add_trPr()
        cant = OxmlElement('w:cantSplit')
        trPr.append(cant)
        if ri == 0:
            th = OxmlElement('w:tblHeader')
            th.set(qn('w:val'), 'true')
            trPr.append(th)
        for ci, val in enumerate(row):
            cell = table.cell(ri, ci)
            tcPr = cell._tc.get_or_add_tcPr()
            tcW = tcPr.find(qn('w:tcW'))
            if tcW is None:
                tcW = OxmlElement('w:tcW')
                tcPr.append(tcW)
            tcW.set(qn('w:w'), str(widths[ci]))
            tcW.set(qn('w:type'), 'dxa')
            tcMar = OxmlElement('w:tcMar')
            for side, w in (('top', vmar), ('left', 60), ('bottom', vmar), ('right', 60)):
                e = OxmlElement('w:' + side)
                e.set(qn('w:w'), str(w))
                e.set(qn('w:type'), 'dxa')
                tcMar.append(e)
            tcPr.append(tcMar)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            p = cell.paragraphs[0]
            for r in list(p.runs):
                r._element.getparent().remove(r._element)
            # 表头与数据同向；短表全居中，长文本表按列型对齐
            p.alignment = aligns[ci]
            # <br>（解析时转为 \n）= 表头内强制换行，与官方模板的两行表头一致
            parts = _softbr(str(val)).split('\n')
            for pi, part in enumerate(parts):
                add_runs_with_markup(p, part, size=font_size, bold=(ri == 0))
                if pi < len(parts) - 1:
                    br = p.add_run()
                    br.add_break()
                    set_run_font(br, size=font_size, bold=(ri == 0))
            set_para(p, align=aligns[ci], line=240,
                     before=0, after=0, first_chars=0)
            if text_w:
                # 横向宽表关闭“对齐文档网格”，否则 12pt 行高被 linePitch(312=15.6pt)
                # 吸附放大，20 行表加表注就挤不进一页
                pPr = p._p.get_or_add_pPr()
                snap = OxmlElement('w:snapToGrid')
                snap.set(qn('w:val'), '0')
                sp = pPr.find(qn('w:spacing'))
                if sp is not None:
                    sp.addprevious(snap)
                else:
                    pPr.append(snap)
            # 12 行以内整表不跨页（避免“表尾两行被挤到下一页”）；更长的表允许跨页，
            # 表头由 tblHeader 自动重复
            if ri == 0 or (rows <= 12 and ri < rows - 1) or (no_split and ri < rows - 1):
                p.paragraph_format.keep_with_next = True
            if ri == 0:
                # 官方范本：表头下线 sz=4（0.5pt），顶/底线 sz=12（1.5pt），表内无横线
                _set_cell_border(cell, bottom={'val': 'single', 'sz': 4, 'color': '000000'})
    if note:
        # 表注只有一行才好看；超宽会折出孤字，构建时直接报出来（改措辞，不要靠折行）
        _w = _text_pt(note, 9)
        if _w > TW / 20 - 6:
            print('  [note 超宽] %.0fpt > %.0fpt  %s' % (_w, TW / 20, note[:34]))
        add_para(doc, note, size=9, align=WD_ALIGN_PARAGRAPH.LEFT, line=240,
                 before=3, after=6, first_chars=0)
    return table


# ---------------------------------------------------------------- 图 / 公式
def add_figure(doc, caption, path, width_cm=14.0):
    path = path.strip()
    if not os.path.isabs(path):
        path = os.path.join(ROOT, path)
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    # 图与图题绝不能分页：图在页脚、图题跑到下一页是最扎眼的排版事故
    p.paragraph_format.keep_with_next = True
    r = p.add_run()
    r.add_picture(path, width=Cm(width_cm))
    if caption:
        add_para(doc, caption, size=10.5, east='黑体', bold=True,
                 align=WD_ALIGN_PARAGRAPH.CENTER, line=240, before=5.25, after=5.25,
                 first_chars=0)


def _omml(latex):
    import latex2mathml.converter
    import mathml2omml
    text = mathml2omml.convert(latex2mathml.converter.convert(latex))
    text = text.replace('<m:oMath>', '<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">', 1)
    return parse_xml(text)


def add_formula(doc, latex, number):
    table = doc.add_table(rows=1, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    tbl = table._tbl
    tblPr = tbl.tblPr
    tblBorders = OxmlElement('w:tblBorders')
    for edge in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        e = OxmlElement('w:' + edge)
        e.set(qn('w:val'), 'nil')
        tblBorders.append(e)
    tblPr.append(tblBorders)
    w2 = int(TEXT_W * 0.15)
    w1 = TEXT_W - w2
    for i, gc in enumerate(tbl.tblGrid.findall(qn('w:gridCol'))):
        gc.set(qn('w:w'), str(w1 if i == 0 else w2))
    for i, cell in enumerate(table.rows[0].cells):
        tcPr = cell._tc.get_or_add_tcPr()
        tcW = OxmlElement('w:tcW')
        tcW.set(qn('w:w'), str(w1 if i == 0 else w2))
        tcW.set(qn('w:type'), 'dxa')
        tcPr.append(tcW)
        # 公式与（式 x）垂直居中，保证编号与公式同一条水平线
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        p = cell.paragraphs[0]
        if i == 0:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p._p.append(_omml(latex))
        else:
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            r = p.add_run('（式 %d）' % number)
            set_run_font(r, size=9.5)
        # 公式：上下各 0.5 行（12pt 正文 ≈ 6pt），单倍行距
        set_para(p, align=p.alignment, line=240, before=6, after=6, first_chars=0)


CODE_FONT_SIZE = float(os.environ.get('CODE_FONT', '9'))


def add_code(doc, text):
    """附录源码：等宽 9pt、精确行距 10pt、无首行缩进，保留行首缩进。"""
    for ln in text.split('\n'):
        p = doc.add_paragraph()
        set_para(p, align=WD_ALIGN_PARAGRAPH.LEFT, line=200,
                 before=0, after=0, first_chars=0)
        r = p.add_run(ln if ln.strip() else ' ')
        set_run_font(r, east='Consolas', ascii_='Consolas', size=CODE_FONT_SIZE)


# ---------------------------------------------------------------- Markdown 解析
def parse_md(path):
    blocks = []
    lines = open(path, encoding='utf-8').read().splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        if not line.strip():
            i += 1
            continue
        m = re.match(r'^(#{1,3})\s+(.*)$', line)
        if m:
            blocks.append(('h', len(m.group(1)), m.group(2).strip()))
            i += 1
            continue
        if line.startswith('TABLE '):
            caption = line[6:].strip()
            widths = None
            land = False
            nosplit = False
            # 行末标记可任意顺序叠加：[横向] [不跨页] [列宽]
            while True:
                m1 = re.search(r'\[(?:横向|landscape)\]\s*$', caption, re.I)
                if m1:
                    land = True
                    caption = caption[:m1.start()].strip()
                    continue
                m2 = re.search(r'\[(?:不跨页|nosplit)\]\s*$', caption, re.I)
                if m2:
                    nosplit = True
                    caption = caption[:m2.start()].strip()
                    continue
                m3 = re.search(r'\[([0-9.,\s]+)\]\s*$', caption)
                if m3:
                    widths = [float(x.strip()) for x in m3.group(1).split(',') if x.strip()]
                    caption = caption[:m3.start()].strip()
                    continue
                break
            i += 1
            rows = []
            while i < len(lines) and lines[i].strip().startswith('|'):
                raw = lines[i].strip().strip('|')
                cells = [c.strip().replace('<br>', '\n') for c in raw.split('|')]
                if not all(re.fullmatch(r':?-{2,}:?', c) for c in cells):
                    rows.append(cells)
                i += 1
            if rows:
                blocks.append(('table', caption, rows, widths, land, nosplit))
            continue
        if line.startswith('FIGURE '):
            body = line[7:].strip()
            if '|' in body:
                caption, path = [x.strip() for x in body.rsplit('|', 1)]
            else:
                caption, path = body, ''
            blocks.append(('figure', caption, path))
            i += 1
            continue
        if line.startswith('FORMULA '):
            blocks.append(('formula', line[8:].strip()))
            i += 1
            continue
        if line.startswith('NOTE '):
            blocks.append(('note', line[5:].strip()))
            i += 1
            continue
        if line.startswith('```'):
            n = len(re.match(r'`+', line).group(0))
            i += 1
            code = []
            while i < len(lines) and not re.match(r'^`{%d,}' % n, lines[i]):
                code.append(lines[i])
                i += 1
            i += 1
            blocks.append(('code', '\n'.join(code)))
            continue
        if line.startswith('- '):
            blocks.append(('bullet', line[2:].strip()))
            i += 1
            continue
        # 普通段落：合并连续非空行
        para = [line.strip()]
        i += 1
        while i < len(lines) and lines[i].strip() and not re.match(
                r'^(#{1,3}\s|TABLE |FIGURE |FORMULA |NOTE |- )', lines[i].strip()):
            para.append(lines[i].strip())
            i += 1
        blocks.append(('p', ' '.join(para)))
    return blocks


# ---------------------------------------------------------------- 封面 / 前置页
def strip_instructions(doc):
    body = doc.element.body
    cover_start = decl_end = None
    for p in doc.paragraphs:
        t = p.text.strip()
        if cover_start is None and t.startswith('队伍编号'):
            cover_start = p._p
        if t == '年   月   日':
            decl_end = p._p
    if cover_start is None or decl_end is None:
        raise RuntimeError('找不到封面/声明边界')
    started = False
    for child in list(body.iterchildren()):
        if child is cover_start:
            started = True
            continue
        if not started:
            body.remove(child)
    after = False
    for child in list(body.iterchildren()):
        if child is decl_end:
            after = True
            continue
        if after and child.tag != qn('w:sectPr'):
            body.remove(child)


def set_section(sec, landscape=False):
    sec.page_width = Cm(21.0 if not landscape else 29.7)
    sec.page_height = Cm(29.7 if not landscape else 21.0)
    sec.orientation = WD_ORIENT.LANDSCAPE if landscape else WD_ORIENT.PORTRAIT
    if landscape:
        # 官方模板横向节：pgMar 上下 1800、左右 1440 twips
        sec.top_margin = sec.bottom_margin = Cm(1800 / CM)
        sec.left_margin = sec.right_margin = Cm(LAND_MAR / CM)
    else:
        sec.top_margin = Cm(3.9)
        sec.bottom_margin = Cm(3.4)
        sec.left_margin = Cm(3.45)
        sec.right_margin = Cm(3.45)
    sec.header_distance = Cm(2.8)
    sec.footer_distance = Cm(2.5)
    sec.start_type = WD_SECTION.NEW_PAGE
    sectPr = sec._sectPr
    dg = sectPr.find(qn('w:docGrid'))
    if dg is None:
        dg = OxmlElement('w:docGrid')
        sectPr.append(dg)
    dg.set(qn('w:type'), 'default')
    dg.set(qn('w:linePitch'), '312')


def _clear_pgnum(sec):
    """新节继承正文节的 pgNumType(start=1)，会重置页码；横向节须删掉才能续排。"""
    pg = sec._sectPr.find(qn('w:pgNumType'))
    if pg is not None:
        sec._sectPr.remove(pg)


def add_page_field(p, instr='PAGE'):
    fld = OxmlElement('w:fldSimple')
    fld.set(qn('w:instr'), instr)
    r = OxmlElement('w:r')
    t = OxmlElement('w:t')
    t.text = '1'
    r.append(t)
    fld.append(r)
    p._p.append(fld)


def add_header_footer(sec):
    sec.header.is_linked_to_previous = False
    sec.even_page_header.is_linked_to_previous = False
    sec.footer.is_linked_to_previous = False
    sec.even_page_footer.is_linked_to_previous = False
    for header, text in ((sec.header, '2026 年四川省大学生数据科学与统计建模竞赛复赛报告'),
                         (sec.even_page_header, '布伦特原油 T+1 结算价预测与目标仓位决策')):
        p = header.paragraphs[0]
        p.text = ''
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(text)
        set_run_font(r, size=9, color='595959')
        pPr = p._p.get_or_add_pPr()
        pBdr = OxmlElement('w:pBdr')
        bottom = OxmlElement('w:bottom')
        bottom.set(qn('w:val'), 'single')
        bottom.set(qn('w:sz'), '4')
        bottom.set(qn('w:space'), '1')
        bottom.set(qn('w:color'), 'BFBFBF')
        pBdr.append(bottom)
        pPr.append(pBdr)
    for footer in (sec.footer, sec.even_page_footer):
        p = footer.paragraphs[0]
        p.text = ''
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run('第 ')
        set_run_font(r, size=9)
        add_page_field(p)
        r = p.add_run(' 页')
        set_run_font(r, size=9)


def _add_run_with_rpr(p, rpr, text):
    import copy
    r = OxmlElement('w:r')
    if rpr is not None:
        r.append(copy.deepcopy(rpr))
    t = OxmlElement('w:t')
    t.set(qn('xml:space'), 'preserve')
    t.text = text
    r.append(t)
    p._p.append(r)
    return r


def _halfwidth(s):
    return sum(2 if ord(c) > 127 else 1 for c in s)


def _add_tab_run(p, rpr):
    """在段尾追加一个制表符 run（用右对齐 + 下划线前导符画扉页横线）。"""
    import copy
    r = OxmlElement('w:r')
    if rpr is not None:
        r.append(copy.deepcopy(rpr))
    r.append(OxmlElement('w:tab'))
    p._p.append(r)
    return r


def fill_cover(doc):
    """封面/扉页按官方范本填字段；扉页保留下划线（官方模板用 w:u 画横线）。"""
    title_lines = ['布伦特原油 T+1 结算价预测', '与目标仓位决策']
    values = {
        '队伍编号：': '711504137',
        '队长学校：': '西南财经大学',
        '队长专业：': '计算机科学与技术',
        '队长姓名：': '熊懿平',
        '队长电话：': os.environ.get('TEAM_PHONE', '***********'),
        '队员1学校：': '西南财经大学',
        '队员1专业：': os.environ.get('MEMBER1_MAJOR', '***'),
        '队员1姓名：': os.environ.get('MEMBER1_NAME', '***'),
        '队员2学校：': '无',
        '队员2专业：': '无',
        '队员2姓名：': '无',
    }
    ULINE_RIGHT = Cm(10.8)   # 横线右端（相对左边距）
    LABEL_LEFT = Cm(1.85)    # 模板 w:ind left=1050 twips

    def _label_w(s):
        """标签实际宽度（15pt 黑体加粗 + 模板每字 2.5pt 字距），用于算横线起点。"""
        from PIL import ImageFont
        px = 300
        cjk = ImageFont.truetype(
            '/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc', px)
        lat = ImageFont.truetype(
            '/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf', px)
        return sum((cjk if ord(c) > 127 else lat).getlength(c) / 20.0 for c in s) + 2.5 * len(s)

    for p in doc.paragraphs:
        t = p.text.strip()
        if t.startswith('（中文）报告题目'):
            for r in list(p.runs):
                r._element.getparent().remove(r._element)
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r = p.add_run(title_lines[0])
            set_run_font(r, east='华文中宋', size=22, bold=True)
            r.add_break()
            r2 = p.add_run(title_lines[1])
            set_run_font(r2, east='华文中宋', size=22, bold=True)
            continue
        for k, v in values.items():
            if not t.startswith(k):
                continue
            if k == '队伍编号：':
                for r in list(p.runs):
                    r._element.getparent().remove(r._element)
                r = p.add_run(k + v)
                set_run_font(r, east='华文宋体', size=12)
                break
            runs = list(p.runs)
            label_rpr = runs[0]._element.find(qn('w:rPr')) if runs else None
            ul_rpr = None
            for r in runs:
                rpr = r._element.find(qn('w:rPr'))
                if rpr is not None and rpr.find(qn('w:u')) is not None:
                    ul_rpr = rpr
                    break
            for r in runs:
                r._element.getparent().remove(r._element)
            # 三段横线必须同粗：左/右是“制表位前导符”(约 2px)，数值下方是文字下划线。
            # 下划线 single 只有 1px，改 thick 才能和前导符齐平；
            # 制表符 run 一律不给下划线，否则会和前导符叠成 3px。
            if ul_rpr is not None:
                u = ul_rpr.find(qn('w:u'))
                if u is not None:
                    u.set(qn('w:val'), 'thick')
            _add_run_with_rpr(p, label_rpr, k)
            # 横线用「下划线前导符」画，数值文字在横线上居中：
            #   label → tab(居中位) → 值 → tab(右端)
            # 之前是“补空格”，模板每字带 2.5pt 字距，补出来的右端必然参差。
            span_l = LABEL_LEFT + Pt(_label_w(k))
            span_c = (span_l + ULINE_RIGHT) // 2
            p.paragraph_format.tab_stops.add_tab_stop(
                span_c, WD_TAB_ALIGNMENT.CENTER, WD_TAB_LEADER.LINES)
            p.paragraph_format.tab_stops.add_tab_stop(
                ULINE_RIGHT, WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.LINES)
            _add_tab_run(p, label_rpr)
            _add_run_with_rpr(p, ul_rpr, v)
            _add_tab_run(p, label_rpr)
            break


def fix_declaration(doc):
    """声明的“2、☑不保密”在模板里是 Word 的 EQ 域（eq \\o\\ac(□,√)）。

    LibreOffice 不认这个域，转 PDF 时方框与勾会整段消失，必须以字符形式落地。
    """
    import copy
    for p in doc.paragraphs:
        if not p.text.strip().startswith('2、'):
            continue
        runs = p._p.findall(qn('w:r'))
        if not any(r.find(qn('w:fldChar')) is not None or r.find(qn('w:instrText')) is not None
                   for r in runs):
            continue
        rpr = None
        for r in runs:
            if r.find(qn('w:instrText')) is not None:
                rpr = r.find(qn('w:rPr'))
                break
        for r in runs:
            if r.find(qn('w:fldChar')) is not None or r.find(qn('w:instrText')) is not None:
                p._p.remove(r)
        # 插在“2、”之后
        anchor = None
        for r in runs:
            if r.find(qn('w:t')) is not None and r.find(qn('w:t')).text == '、':
                anchor = r
        new = _add_run_with_rpr(p, rpr, '☑')
        # ☑ 必须指定一个确有该字形的字体，否则会回退到彩色 emoji 字体（PDF 里是蓝的）
        fonts = new.find(qn('w:rPr')).find(qn('w:rFonts'))
        if fonts is None:
            fonts = OxmlElement('w:rFonts')
            new.find(qn('w:rPr')).insert(0, fonts)
        for a in ('w:ascii', 'w:hAnsi', 'w:eastAsia', 'w:cs'):
            fonts.set(qn(a), 'DejaVu Sans')
        if anchor is not None:
            anchor.addnext(new)
        break


def add_handwritten_fields(doc):
    """Insert the supplied handwritten signatures and replace the blank date."""
    sign_dir = os.path.join(ROOT, 'docs', '手写图片')
    signatures = [
        os.path.join(sign_dir, '熊懿平.jpeg'),
        os.path.join(sign_dir, 'member1.jpeg'),
    ]
    date_image = os.path.join(sign_dir, '日期.jpeg')
    missing = [p for p in signatures + [date_image] if not os.path.exists(p)]
    if missing:
        raise RuntimeError('签名图片缺失：%s' % '、'.join(missing))

    signature_done = False
    date_done = False
    for p in doc.paragraphs:
        text = p.text.strip()
        if not signature_done and text == '团队成员签名：':
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            p.paragraph_format.first_line_indent = Cm(0)
            p.paragraph_format.left_indent = Cm(0)
            for image in signatures:
                r = p.add_run('  ')
                r.add_picture(image, height=Cm(1.35))
            signature_done = True
            continue
        if not date_done and text.replace(' ', '') == '年月日':
            for r in list(p.runs):
                r._element.getparent().remove(r._element)
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            p.paragraph_format.first_line_indent = Cm(0)
            p.paragraph_format.left_indent = Cm(0)
            p.add_run().add_picture(date_image, width=Cm(6.2))
            date_done = True
    if not signature_done or not date_done:
        raise RuntimeError(
            '签名模板位置未找到：signature=%s date=%s' %
            (signature_done, date_done)
        )


def _read_abstract_markdown(path):
    sections = {}
    current = None
    for raw in open(path, encoding='utf-8'):
        line = raw.strip()
        if line.startswith('## '):
            current = line[3:].strip()
            sections[current] = []
        elif line and current:
            sections[current].append(line)
    required = ('中文摘要', '中文关键词', '英文摘要', '英文关键词')
    missing = [name for name in required if not sections.get(name)]
    if missing:
        raise RuntimeError('摘要源缺少章节：' + '、'.join(missing))
    return sections


def _add_abstracts_from_markdown(doc, path):
    sections = _read_abstract_markdown(path)

    p = doc.add_paragraph()
    p.paragraph_format.page_break_before = True
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run('摘  要')
    set_run_font(r, east='华文中宋', size=22, bold=True)
    set_para(p, align=WD_ALIGN_PARAGRAPH.CENTER, line=360, before=0, after=12,
             first_chars=0)
    for text in sections['中文摘要']:
        add_para(doc, text)
    add_para(doc, sections['中文关键词'][0], first_chars=0)

    p = doc.add_paragraph()
    p.paragraph_format.page_break_before = True
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run('Abstract')
    set_run_font(r, east='Times New Roman', ascii_='Times New Roman', size=22, bold=True)
    set_para(p, align=WD_ALIGN_PARAGRAPH.CENTER, line=360, before=0, after=12,
             first_chars=0)
    for text in sections['英文摘要']:
        add_para(doc, text, east='Times New Roman')
    add_para(doc, sections['英文关键词'][0], east='Times New Roman', first_chars=0)


def add_abstracts(doc):
    abstract_md = os.path.join(ROOT, 'docs', '报告', '正文源', '00-摘要.md')
    if os.path.exists(abstract_md):
        _add_abstracts_from_markdown(doc, abstract_md)
        return

    # 用标题段落自带的 page-break-before 起新页，而不是插一个空的分页段：
    # 摘要正文正好填满一页时，空分页段会被挤到下一页，白出一整页。
    p = doc.add_paragraph()
    p.paragraph_format.page_break_before = True
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run('摘  要')
    set_run_font(r, east='华文中宋', size=22, bold=True)
    set_para(p, align=WD_ALIGN_PARAGRAPH.CENTER, line=360, before=0, after=12, first_chars=0)
    add_para(doc, '本文面向布伦特原油 T+1 结算价预测与目标仓位决策，构建了一条从数据采集、时点对齐、价格预测、仓位映射到每日复盘的完整链路。价格维以 T 日已落定结算价为锚，日频动量项取零，仅由北京时间 08:00–11:59 的亚洲电子盘窗口做非对称修正：跌侧保留实测折价（kd=0.4），涨侧越过 ±2% 阈值后取电子盘价；11 个候选信号经四关检验全部否决，事件层未接入任何提交数值。仓位维由动量、地板、跳变档与同号修正共同生成，锚点状态机、兜底提交与截止保护约束尾部风险。数据、预测、仓位、提交与结算分别落在只追加的台账中，全部重放遵循时点约束，参数改动原则上须通过配对复检或影子门槛。在 2026-10-12 至 11-06 的 20 个记分日上，方案总分 94.8585，在 267 支过线队伍中排名第 6（共 405 队参赛），距第 1 名 2.2624 分；MAE 2.3865 美元（相对照抄锚点基准 −3.02%）、RMSE 3.2841 美元（+4.68%），累计收益率 2.0758%，最大回撤 0.4143%，方向准确率 50.0%，有效提交 20/20、正常交易占比 100%。收益为官方记分口径，不含手续费与滑点，不等同于提交后可交易收益。')
    add_para(doc, '证据来自 4790 个交易日、482–483 个决策日重放与 19 个同构 10 月窗口。消融与反事实表明，跳变层是唯一有强历史证据的部件（涨侧 20/20 延续）；贴锚方案在 483 天配对复检后当天撤回；320 组官方口径反事实与 8 个影子档显示，样本内更优的配置依赖个别日期、跨表重做后增益大幅缩水，故 10/16 之后冻结参数。反馈机制在赛中逐步固化：单日名次只提假设、先复检后实现、一次只动一个自由度，两次授权例外均留痕。未闭合项同样如实报告：事件层同一输入三次运行给出两个符号，复核回退尚未接通，20 天样本也不足以证明稳定的方向预测能力。预测与收益两本账的分离是最可复用的经验——收益公式不含提交价，改善预测与改善收益并非同一优化问题。')
    add_para(doc, '关键词：布伦特原油；短期价格预测；目标仓位；时点对齐；风险控制', first_chars=0)
    p = doc.add_paragraph()
    p.paragraph_format.page_break_before = True
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run('Abstract')
    set_run_font(r, east='Times New Roman', ascii_='Times New Roman', size=22, bold=True)
    set_para(p, align=WD_ALIGN_PARAGRAPH.CENTER, line=360, before=0, after=12, first_chars=0)
    add_para(doc, 'This paper builds an end-to-end pipeline that forecasts the next-day settlement price of Brent crude oil and maps it to a target position. The price component anchors on the latest settled price with a zero momentum term and is adjusted only by an asymmetric rule on the Asian electronic session (08:00–11:59 Beijing time): the downside keeps a measured discount (kd = 0.4), while the upside adopts the electronic-session price once the deviation exceeds ±2%. Eleven candidate signals all fail a four-gate test, and the event layer feeds no submitted value. The position component combines momentum, a floor, jump tiers and a sign-consistency correction, while a state machine, fallback submission and deadline protection constrain tail risk. All inputs, outputs and parameter changes sit in append-only, point-in-time ledgers. Over the 20 scoring days from 2026-10-12 to 2026-11-06, the scheme scored 94.8585 overall, ranking 6th among 267 qualified teams of 405. It recorded MAE 2.3865 USD (−3.02% against the copy-the-anchor benchmark), RMSE 3.2841 USD (+4.68%), cumulative return 2.0758%, maximum drawdown 0.4143%, direction accuracy 50.0%, and 20/20 valid submissions at 100% normal trading. Returns follow the official scoring definition, exclude costs, and are not tradable returns.', east='Times New Roman')
    add_para(doc, 'Evidence comes from 4,790 daily observations, 482–483 decision-day replays and 19 isomorphic October windows. The jump tier is the only component with strong historical evidence (20/20 upside continuation); anchor-hugging was withdrawn after a 483-day paired recheck; and 320 official-metric counterfactuals plus eight shadow tiers showed that better in-sample settings depend on individual days and lose most of their gain on adjacent tables, so parameters have been frozen after 16 October. Feedback rules were consolidated in-contest: single-day rankings only raise hypotheses, rechecks precede implementation, and both exceptions are documented. Unclosed items are also reported: the event layer gives two signs over three runs, automatic rollback after failed reviews is not connected, and the 20-day sample cannot establish a stable directional ability. Keeping forecast error and strategy return separate is the most reusable lesson: the return formula ignores the submitted price, so the two are different problems.', east='Times New Roman')
    add_para(doc, 'Keywords: Brent crude oil; price forecasting; target position; risk control', east='Times New Roman', first_chars=0)


def add_toc(doc, entries):
    p = doc.add_paragraph()
    p.paragraph_format.page_break_before = True
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run('目  录')
    set_run_font(r, east='华文中宋', size=22, bold=True)
    set_para(p, align=WD_ALIGN_PARAGRAPH.CENTER, line=360, before=0, after=12, first_chars=0)
    toc = []
    for level, text in entries:
        p = doc.add_paragraph()
        set_para(p, align=WD_ALIGN_PARAGRAPH.LEFT, line=300, before=2, after=2, first_chars=0)
        p.paragraph_format.tab_stops.add_tab_stop(Cm(14.0), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        if level == 2:
            p.paragraph_format.left_indent = Cm(0.46)
        elif level == 3:
            p.paragraph_format.left_indent = Cm(0.92)
        r = p.add_run(text)
        set_run_font(r, size=12 if level == 1 else 10.5, bold=(level == 1))
        p.add_run('\t')
        run = p.add_run('—')
        set_run_font(run, size=10.5, bold=(level == 1))
        toc.append((p, text, run))
    return toc


def strip_embedded_fonts(path):
    tmp = path + '.tmp'
    with zipfile.ZipFile(path) as z:
        items = {n: z.read(n) for n in z.namelist()}
        infos = {i.filename: i for i in z.infolist()}
    if 'word/fontTable.xml' in items:
        x = items['word/fontTable.xml'].decode('utf-8')
        x = re.sub(r'<w:embed(?:Regular|Bold|Italic|BoldItalic)[^>]*/>', '', x)
        items['word/fontTable.xml'] = x.encode('utf-8')
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as z:
        for n, b in items.items():
            zi = zipfile.ZipInfo(n, date_time=infos[n].date_time if n in infos else (2026, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            if n in infos:
                zi.external_attr = infos[n].external_attr
            z.writestr(zi, b)
    os.replace(tmp, path)


# ---------------------------------------------------------------- 主流程
def build(out_path, md_paths, front=True):
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    shutil.copyfile(SRC, out_path)
    doc = Document(out_path)
    strip_instructions(doc)
    for sec in doc.sections:
        set_section(sec)
    fill_cover(doc)
    fix_declaration(doc)
    add_handwritten_fields(doc)

    # 先解析，收集标题
    all_blocks = []
    for p in md_paths:
        all_blocks.extend(parse_md(p))
    entries = [(b[1], b[2]) for b in all_blocks if b[0] == 'h']
    if front:
        add_abstracts(doc)
        toc = add_toc(doc, entries)
    else:
        # 附录模式：保留封面与声明，跳过摘要与目录
        toc = None

    body_sec = doc.add_section(WD_SECTION.NEW_PAGE)
    set_section(body_sec)
    pg = body_sec._sectPr.find(qn('w:pgNumType'))
    if pg is None:
        pg = OxmlElement('w:pgNumType')
        body_sec._sectPr.append(pg)
    pg.set(qn('w:start'), '1')
    add_header_footer(body_sec)

    formula_no = 0
    first_h1 = True
    no_h1_break = False      # 横向节结束后的首个 h1：该节已是新页，不再加空白分页
    i_blk = 0
    while i_blk < len(all_blocks):
        block = all_blocks[i_blk]
        tag = block[0]
        if tag == 'h':
            _, level, text = block
            brk = level == 1 and not first_h1 and not no_h1_break
            no_h1_break = False
            add_heading(doc, text, level, page_break=brk)
            if level == 1:
                first_h1 = False
        elif tag == 'p':
            no_h1_break = False
            add_para(doc, block[1])
        elif tag == 'bullet':
            no_h1_break = False
            p = add_para(doc, '· ' + block[1], first_chars=0)
            p.paragraph_format.left_indent = Cm(0.74)
        elif tag == 'table':
            _, caption, rows, widths, land, nosplit = block
            if land:
                # 横向页：按官方模板横向节的页面尺寸与页边距开新节，表后恢复纵向
                no_h1_break = False
                lsec = doc.add_section(WD_SECTION.NEW_PAGE)
                set_section(lsec, landscape=True)
                _clear_pgnum(lsec)
                add_header_footer(lsec)
                add_table(doc, rows, caption=caption, widths_pct=widths,
                          text_w=LAND_TEXT_W, no_split=nosplit)
                # 表注随表留在横向页
                if (i_blk + 1 < len(all_blocks)
                        and all_blocks[i_blk + 1][0] == 'note'):
                    i_blk += 1
                    add_para(doc, all_blocks[i_blk][1], size=9,
                             align=WD_ALIGN_PARAGRAPH.LEFT, line=205,
                             before=2, after=0, first_chars=0)
                psec = doc.add_section(WD_SECTION.NEW_PAGE)
                set_section(psec)
                _clear_pgnum(psec)
                add_header_footer(psec)
                no_h1_break = True
            else:
                no_h1_break = False
                add_table(doc, rows, caption=caption, widths_pct=widths,
                          no_split=nosplit)
        elif tag == 'figure':
            no_h1_break = False
            _, caption, path = block
            add_figure(doc, caption, path)
        elif tag == 'formula':
            no_h1_break = False
            formula_no += 1
            add_formula(doc, block[1], formula_no)
        elif tag == 'note':
            no_h1_break = False
            add_para(doc, block[1], size=9, align=WD_ALIGN_PARAGRAPH.LEFT, line=240,
                     before=3, after=6, first_chars=0)
        elif tag == 'code':
            no_h1_break = False
            add_code(doc, block[1])
        i_blk += 1

    # 官方要求“页眉与页脚：奇偶页不同”，必须打开文档级开关，否则 even 页眉页脚不生效
    st = doc.settings.element
    if st.find(qn('w:evenAndOddHeaders')) is None:
        st.append(OxmlElement('w:evenAndOddHeaders'))
    doc.save(out_path)
    strip_embedded_fonts(out_path)
    # 目录页码回写（附录模式无目录）
    if toc is not None:
        update_toc(out_path, toc)
    return out_path, len(entries)


def _pdf_pages(path):
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(['soffice', '--headless', '--convert-to', 'pdf', '--outdir', td, path],
                       capture_output=True, timeout=600)
        pdf = os.path.join(td, os.path.splitext(os.path.basename(path))[0] + '.pdf')
        if not os.path.exists(pdf):
            return None
        txt = os.path.join(td, 't.txt')
        subprocess.run(['pdftotext', '-layout', pdf, txt], capture_output=True, timeout=180)
        if not os.path.exists(txt):
            return None
        return open(txt, encoding='utf-8', errors='ignore').read().split('\f')


def _norm(s):
    return re.sub(r'[\s　​]', '', s)


def update_toc(path, toc):
    pages = _pdf_pages(path)
    if not pages:
        return
    norms = [_norm(p) for p in pages]
    body_start = 0
    header = _norm('2026 年四川省大学生数据科学与统计建模竞赛复赛报告')
    for i, pg in enumerate(pages):
        # 跳过目录页：目录页以“目录”开头，正文页带页眉
        if header in norms[i] and '1引言' in norms[i] and not norms[i].startswith('目录'):
            body_start = i
            break
    doc = Document(path)
    # 按段落对象重新定位（toc 里的 p 属于旧 doc，不能用）
    toc_ps = []
    for p in doc.paragraphs:
        if '\t' in p.text and p.runs and p.runs[-1].text.strip() in ('—', ''):
            head = p.text.rsplit('\t', 1)[0].strip()
            if head:
                toc_ps.append((p, head, p.runs[-1]))
    cursor = body_start
    changed = 0
    for p, head, run in toc_ps:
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
        want = str(found - body_start + 1)
        if run.text.strip() != want:
            run.text = want
            changed += 1
        cursor = max(cursor, found)
    if changed:
        doc.save(path)
        strip_embedded_fonts(path)
    print('目录页码回写：%d 条（正文起于 PDF 第 %d 页）' % (changed, body_start + 1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=os.path.join(ROOT, 'audit_out', 'official_pilot', '第1-2章_试读.docx'))
    ap.add_argument('--appendix', action='store_true', help='附录模式：跳过摘要与目录')
    ap.add_argument('md', nargs='+')
    args = ap.parse_args()
    out, n = build(args.out, args.md, front=not args.appendix)
    print('saved', out, 'TOC entries', n)
    subprocess.run(['soffice', '--headless', '--convert-to', 'pdf', '--outdir',
                    os.path.dirname(out), out], capture_output=True, timeout=600)
    print('pdf', os.path.splitext(out)[0] + '.pdf')


if __name__ == '__main__':
    main()
