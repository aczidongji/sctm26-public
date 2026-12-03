#!/usr/bin/env python3
"""build_report.py：把 `docs/报告/sections/*.md` 装配成复赛报告的 HTML 与 .docx。

为什么要它：评委要的是 Word（命名"队号-队长姓名-复赛.docx"），而写作与校对在 Markdown 里做
最省事（表格、代码块、批量改口径）。本机没有 pandoc、python-docx 也装不上（PEP 668），
但有 LibreOffice ⇒ **Markdown → HTML → docx** 这条链最短、且完全可复现。

转换只支持本项目实际用到的 Markdown 子集：
`#`~`####` 标题、段落、`-`/`*` 无序列表（含一层缩进）、`1.` 有序列表、`|` 表格（GFM 含分隔行）、
``` 围栏代码、`>` 引用、`---` 分割线、行内 `code` / **粗** / *斜* / ~~删除~~ / [链接](url)。
用法：python3 scripts/build_report.py [--no-docx] [--no-facts]

10/22 新增【事实源通道】（P1-1）：正文里写 `{{key}}` 即可引用 `docs/报告/facts.json`
（由 `scripts/report_facts.py` 现算），装配时替换成真实值。同一个通道还兼任**陈旧度门禁**：
① facts.json 与现算不一致 → 在体检里报一行（`--no-facts` 可跳过）；
② A6.3 清单里登记的行数与源码不符 → 报一行。以前这两件事靠人肉对（10/18 那次
用了整整一轮），现在每次都自动对。**它们只报不改文档**——我不替作者改句子。
"""
import html
import json
import os
import re
import subprocess
import sys
import zipfile
from urllib.parse import unquote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEC = os.path.join(ROOT, "docs", "报告", "sections")
OUT_DIR = os.path.join(ROOT, "docs", "报告")
FACTS = os.path.join(OUT_DIR, "facts.json")
TEAM_ID, CAPTAIN = "ID711504137", "熊懿平"
DOCX_NAME = "%s-%s-复赛.docx" % (TEAM_ID, CAPTAIN)

CSS = """
@page { size: A4; margin: 2.2cm 2.4cm; }
body { font-family: "Noto Serif CJK SC", "Source Han Serif SC", serif;
       font-size: 10.5pt; line-height: 1.58; color: #1c2b33; }
h1 { font-family: "Noto Sans CJK SC", "Source Han Sans SC", sans-serif; font-size: 17pt;
     color: #0e3a4f; margin: 22pt 0 10pt; border-bottom: 1.5pt solid #c9963c;
     page-break-before: always; }
h1.first { page-break-before: avoid; }
h2 { font-family: "Noto Sans CJK SC", "Source Han Sans SC", sans-serif; font-size: 13.5pt;
     color: #0e3a4f; margin: 17pt 0 6pt; }
h3 { font-family: "Noto Sans CJK SC", "Source Han Sans SC", sans-serif; font-size: 11pt;
     color: #1f6f78; margin: 13pt 0 4pt; }
h4 { font-size: 10.5pt; margin: 10pt 0 4pt; font-weight: bold; color: #1c2b33; }
p { margin: 4pt 0; text-align: left; }
ul, ol { margin: 5pt 0 5pt 17pt; }
li { margin: 2pt 0; }
table { border-collapse: collapse; margin: 8pt 0; font-size: 8.8pt; width: 100%; }
th, td { border: none; border-bottom: 0.5pt solid #d8d2c6; padding: 3pt 5pt;
         vertical-align: top; text-align: left; }
th { background: #0e3a4f; color: #ffffff; font-weight: bold; }
code, pre { font-family: "DejaVu Sans Mono", "Courier New", monospace; font-size: 8.8pt; }
pre { background: #f5f3ee; border: 0.5pt solid #e0dbd0; padding: 6pt; white-space: pre-wrap;
      page-break-inside: avoid; color: #24313a; }
code { background: #f3f1eb; color: #7a4b1e; }
blockquote { margin: 7pt 0 7pt 0; padding: 6pt 10pt; border-left: 3pt solid #c9963c;
             background: #fbf7ef; color: #33414a; }
hr { border: none; border-top: 0.5pt solid #d8d2c6; margin: 10pt 0; }
.note { color: #5b6770; font-size: 8.8pt; }
.fig { text-align: center; margin: 10pt 0; page-break-inside: avoid; }
.fig img { width: 16.0cm; max-width: 100%; }
.cap { text-align: center; font-size: 8.8pt; color: #5b6770; margin: 3pt 0 0; }
"""


def inline(s, table=False):
    """行内格式。顺序要紧：先转义，再插断点，再挖 code（防止 code 里的 * 被当强调），最后替换其余标记。

    `table=True` 时连反引号里的长串也插不可见断点（见 `new_block`）——只有表格需要，正文要保可复制。
    """
    s = html.escape(s, quote=False)
    s = new_block(s, table)
    stash = []

    def keep(m):
        stash.append(m.group(1))
        return "\x00%d\x00" % (len(stash) - 1)

    s = re.sub(r"`([^`]+)`", keep, s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"<em>\1</em>", s)
    s = re.sub(r"~~([^~]+)~~", r"<s>\1</s>", s)
    for i, v in enumerate(stash):
        s = s.replace("\x00%d\x00" % i, "<code>%s</code>" % v)
    if table:
        # `` `A`/`B`/`C` `` 这类"代码串用斜杠连着写"的清单：断点插在两段 code **之间**才有效，
        # 而 new_block 逐段处理时看不到邻居（A1 第 11 行的 EIA 序列号清单因此顶出 5668 twips）。
        s = re.sub(r"</code>(\s*[/,;])\s*(?=<code>)", lambda m: "</code>%s\u200b<code>" % m.group(1), s)
    return s


def is_sep_row(line):
    return bool(re.match(r"^\s*\|?[\s:|-]+\|[\s:|-]*$", line)) and "-" in line


def split_row(line):
    r"""按**未转义**的 `|` 切列。

    正文里大量出现 `|a|`、`|raw|`、`{**cache, **hourly}` 这类写法，早先用裸 `line.split("|")`
    会把一个单元格切成三块（10/13 在 §11.4 新表上撞见），既多出错列、又把 `\|` 的反斜杠留在纸上。
    """
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|") and not line.endswith("\\|"):
        line = line[:-1]
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line)]


# 没有任何断点（连字符/斜杠/下划线都没有）的长串：哈希、序列号、驼峰字段名、URL 的一段域名。
# Word 只在连字符和零宽空格处断拉丁词，16 字符起就能把一列顶到 1800+ twips（A1 表实测）。
LONGRUN = re.compile(r"[A-Za-z0-9]{16,}")


def _chunk(m):
    s = m.group(0)
    return "\u200b".join(s[i:i + 9] for i in range(0, len(s), 9))


def new_block(text, table=False):
    r"""在**不会折行**的长串里插不可见断点（LibreOffice 的 HTML 导入只认连字符和零宽空格）。

    10/13 用户在 Word 里实测：表格里的长串（URL、`Date,Open,High,…` 字段清单）把列顶宽
    ⇒ 只压 `gridCol` 治不了，因为宽度是**内容顶出来的**；实测 4 张表因此需要 11k–23k twips，版心只有 9184。
    - 正文/段落：只在**非 code** 文本里插断点（`_` 与长 URL），**反引号里的命令必须逐字可复制**；
    - 表格单元格（`table=True`）：连 code 一起插，断点集合放宽到 `-_./:;=&?%,`
      —— 评审要看得见这串 URL 是什么，比从 Word 里原样复制它重要得多；复制到终端请从 `.md` 源文件取。
    """
    brk = r"(?<=[\-./])(?=[A-Za-z0-9])"
    out = []
    for i, p in enumerate(re.split(r"(`[^`]*`)", text)):
        code = i % 2
        if code and not table:
            out.append(p)
            continue
        if code:
            body = p[1:-1]
            body = re.sub(r"(?<=[\-_./:;=&?%,])(?=[A-Za-z0-9\u4e00-\u9fff])", "\u200b", body)
            body = LONGRUN.sub(_chunk, body)
            out.append("`" + body + "`")
            continue
        p = re.sub(r"(?<=[A-Za-z0-9])_(?=[A-Za-z0-9])", "_\u200b", p)
        p = re.sub(r"[A-Za-z0-9][A-Za-z0-9\-./:%]{32,}[A-Za-z0-9]",
                   lambda m: re.sub(brk, "\u200b", m.group(0)), p)
        if table:
            p = LONGRUN.sub(_chunk, p)
        out.append(p)
    return "".join(out)


# 单元格数与表头不一致的行 = 表格里混进了未转义的竖线，或表中间被空行截断；
# 没有以竖线收尾的行 = 一行写不下换行了（Markdown 表格不允许），续行会掉到表外变成段落。
# 这两类缺陷都不会报错、只会静默错列/丢内容（10/13 在 A4.6、A6.8、A3.4 各撞一次），所以必须显式列出来。
BAD_ROWS = []
# 装配过程中顺手记下"源文件里每张表的每一格渲染成什么"，交付前再与 docx 逐字对账
MD_CELLS = []
# 版心再宽也塞不下的表（Σ最低列需求 > 版心）—— 这种表只能缩短或转置，不能硬塞
UNFITTED = []
# 装配过程中遇到的图片引用，交付前拿 docx 里的 <w:drawing> 数量对账（少一张 = 图没进产物）
FIGS = []


def render(md, break_before_first=True):
    out, toc, first_h1 = [], [], not break_before_first
    lines = md.split("\n")
    i = 0
    while i < len(lines):
        ln = lines[i]
        s = ln.strip()
        if not s:
            i += 1
            continue
        if s.startswith("```"):
            buf = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1
            out.append("<pre>%s</pre>" % html.escape("\n".join(buf), quote=False))
            continue
        if re.match(r"^!\[", s):
            m = re.match(r"^!\[([^\]]*)\]\(([^)\s]+)\)\s*(.*)$", s)
            if not m:
                BAD_ROWS.append(("图注", "图片行不符合 `![题注](路径)` 语法：%s" % s[:70]))
                i += 1
                continue
            cap, src = m.group(1), m.group(2)
            png = os.path.join(OUT_DIR, src)
            if not os.path.exists(png):
                BAD_ROWS.append(("缺图", "`%s` 引用了 %s，但该文件不存在 ⇒ docx 里会是空白" % (cap[:30], src)))
            FIGS.append(src)
            out.append("<div class=\"fig\"><p><img src=\"%s\"></p><p class=\"cap\">%s</p></div>"
                       % (src, inline(cap) if cap else ""))
            i += 1
            continue
        m = re.match(r"^(#{1,4})\s+(.*)$", s)
        if m:
            lvl = len(m.group(1))
            txt = m.group(2).strip()
            if lvl == 1:
                cls = ' class="first"' if first_h1 else ""
                first_h1 = False
                toc.append((1, txt))
                out.append("<h1%s>%s</h1>" % (cls, inline(txt)))
            else:
                if lvl <= 3:
                    toc.append((lvl, txt))
                out.append("<h%d>%s</h%d>" % (lvl, inline(txt), lvl))
            i += 1
            continue
        if re.match(r"^-{3,}$", s):
            out.append("<hr>")
            i += 1
            continue
        if s.startswith("|") and i + 1 < len(lines) and is_sep_row(lines[i + 1]):
            head = split_row(s)
            i += 2
            body = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                r = split_row(lines[i])
                if len(r) != len(head):
                    BAD_ROWS.append(("错列", "表头 %d 列 / 该行 %d 列：%s"
                                     % (len(head), len(r), " ".join(r)[:70])))
                elif not re.search(r"(?<!\\)\|\s*$", lines[i]):
                    BAD_ROWS.append(("断行", "该行没以竖线收尾 ⇒ 内容换行续写，下一行会变成表外段落：%s"
                                     % lines[i].strip()[:70]))
                body.append(r)
                i += 1
            t = ["<table>"]
            hdr = []
            for c in head:
                hc = inline(c, True)
                MD_CELLS.append(hc)
                hdr.append("<th>%s</th>" % hc)
            t.append("<tr>" + "".join(hdr) + "</tr>")
            for r in body:
                row = []
                for c in r:
                    cc = inline(c, True)
                    MD_CELLS.append(cc)
                    row.append("<td>%s</td>" % cc)
                t.append("<tr>" + "".join(row) + "</tr>")
            t.append("</table>")
            out.append("".join(t))
            continue
        if s.startswith(">"):
            buf = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                buf.append(lines[i].strip()[1:].strip())
                i += 1
            out.append("<blockquote>%s</blockquote>" % para_html(buf))
            continue
        if re.match(r"^[-*]\s+", s) or re.match(r"^\d+[.)]\s+", s):
            ordered = bool(re.match(r"^\d+[.)]\s+", s))
            tag = "ol" if ordered else "ul"
            list_re = re.compile(r"^(\s*)([-*]|\d+[.)])\s+(.*)$")
            base_indent = len(list_re.match(s).group(1))
            items, cur, last_kid = [], None, [None]

            while i < len(lines):
                ln = lines[i]
                m2 = list_re.match(ln)
                if m2:
                    indent = len(m2.group(1))
                    if indent <= base_indent + 1:
                        cur = {"text": m2.group(3), "kids": []}
                        items.append(cur)
                        last_kid[0] = None
                    elif cur is not None:
                        cur["kids"].append(m2.group(3))
                        last_kid[0] = cur["kids"]
                    i += 1
                    continue
                if not ln.strip():
                    j = i + 1
                    while j < len(lines) and not lines[j].strip():
                        j += 1
                    if j < len(lines) and (list_re.match(lines[j])
                                           or re.match(r"^\s{2,}\S", lines[j])):
                        i = j
                        continue
                    break
                if re.match(r"^\s{2,}\S", ln) and cur is not None:
                    if last_kid[0] is not None:
                        txt = last_kid[0][-1]
                        sep = "" if txt and ord(txt[-1]) > 0x2E7F else " "
                        last_kid[0][-1] = txt + sep + ln.strip()
                    else:
                        sep = "" if cur["text"] and ord(cur["text"][-1]) > 0x2E7F else " "
                        cur["text"] += sep + ln.strip()
                    i += 1
                    continue
                break
            buf = ["<%s>" % tag]
            for it in items:
                cell = inline(it["text"])
                if it["kids"]:
                    cell += "<ul>" + "".join("<li>%s</li>" % inline(k) for k in it["kids"]) + "</ul>"
                buf.append("<li>%s</li>" % cell)
            buf.append("</%s>" % tag)
            out.append("".join(buf))
            continue
        buf = [s]
        i += 1
        while i < len(lines) and lines[i].strip() and not re.match(
                r"^(#{1,4}\s|[-*]\s|\d+[.)]\s|\||>|```|-{3,}$)", lines[i].strip()):
            buf.append(lines[i].strip())
            i += 1
        out.append("<p>%s</p>" % para_html(buf))
    return "\n".join(out), toc


def para_html(buf):
    """**整段**先过一次 inline，再把换行变 <br>。
    原来逐行 inline 会让跨行的 **粗**/~~删除~~ 匹配不上、把标记原样吐进 Word
    （实测 30 处 ** 残留）。斜体仍不跨行——那条正则本身就排除 \\n，符合 Markdown 语义。"""
    return inline("\n".join(buf)).replace("\n", "<br>")


TEXT_W = 9184   # 版心宽（twips）兜底值：A4 11906 − 左右页边距各 1361（=2.4cm，见 CSS @page）
FIG_CM = 16.0   # 图在纸面上的目标宽度（cm）。生成端 `FIG_W=6.30in × dpi=200 = 1260px` 就是按它算的；
                # 落进 docx 的宽度由 fit_images() 写死成这个数（LO 不认 CSS、也不看 PNG dpi，见 A6.8 第 8 行）
MIN_COL = 560   # 单列最低 1cm，再窄中文就一字一行
CELL_PAD = 130  # 单元格左右内边距 + 边框（twips）
TABLE_PT = 9.5  # 表内字号（CSS），用来估字符宽度


def _txt_of(cell_xml):
    s = re.sub(r"(?s)<w:tcPr>.*?</w:tcPr>", "", cell_xml)
    return html.unescape(re.sub(r"<[^>]+>", "", s))


def _pt(s):
    """估宽（磅）：CJK 一个字 ≈ 1em，拉丁/数字 ≈ 0.55em。"""
    return sum(TABLE_PT if ord(c) > 0x2E7F else TABLE_PT * 0.55 for c in s)


def _frags(txt):
    """Word 必须**整块**放下的片段。可断位置 = 空白、零宽空格、连字符/下划线，以及 CJK 字符的前后
    （中日韩本来就允许 anywhere 断行）。"""
    parts = re.split(r"[\s\u200b_\u2013\u2014-]|(?<=[^\x00-\x7f])|(?=[^\x00-\x7f])", txt)
    return [p for p in parts if p]


def col_demands(tbl, ncol):
    """按**内容**算每列的最低宽度（twips）与内容体量（用于分剩余宽度）。"""
    need, vol = [MIN_COL] * ncol, [1] * ncol
    for row in re.findall(r"(?s)<w:tr(?: [^>]*)?>.*?</w:tr>", tbl):
        cells = re.findall(r"(?s)<w:tc(?: [^>]*)?>.*?</w:tc>", row)
        for i, c in enumerate(cells[:ncol]):
            t = _txt_of(c)
            vol[i] += max(_pt(t), 1)
            need[i] = max(need[i], int(max((_pt(f) for f in _frags(t)), default=0) * 20) + CELL_PAD)
    return need, vol


def fit_tables(docx):
    """把每张表**按内容需求**重排到版心里。

    两层缺陷（10/13 用户在 Word 里实测、网页版看不出）：
    ① LibreOffice 不认 `width:100%`/`table-layout`/`word-break`，它按内容给每张表算一个固定宽度
      （实测 113 张里 96 张 = 12701 twips ≈ 22.4cm，比 A4 页面本身还宽）⇒ 表整体戳出右边界；
    ② 只把宽度**按比例**压回来还是不够：压完之后某些列放不下"最宽的不可断片段"
      （长代码名、URL、`2026-10-07T22:00Z` 这种时间戳），实测仍有 8 张表 57 个格顶宽 ⇒ 内容被裁掉。
    所以列宽这样定：**先给每列满足它的最低需求，剩下的版心按内容体量分**。
    真放不下（Σ最低需求 > 版心）就报缺陷 —— 那说明这张表该缩短或转置，不该硬塞。
    """
    with zipfile.ZipFile(docx) as z:
        items = {n: z.read(n) for n in z.namelist()}
    key = "word/document.xml"
    x = items[key].decode("utf-8")
    pg, mar = re.search(r'<w:pgSz w:w="(\d+)"', x), re.search(r'<w:pgMar w:left="(\d+)" w:right="(\d+)"', x)
    text_w = int(pg.group(1)) - int(mar.group(1)) - int(mar.group(2)) if pg and mar else TEXT_W
    done = [0]

    def one_tbl(m):
        t = m.group(0)
        cols = [int(v) for v in re.findall(r'<w:gridCol w:w="(\d+)"', t)]
        if not cols:
            return t
        n = len(cols)
        need, vol = col_demands(t, n)
        if sum(need) > text_w:
            UNFITTED.append((n, sum(need), text_w))
            w = [max(MIN_COL, int(text_w * c / sum(need))) for c in need]
        else:
            extra = text_w - sum(need)
            tv = sum(vol)
            w = [need[i] + int(extra * vol[i] / tv) for i in range(n)]
            w[-1] += text_w - sum(w)
        t = re.sub(r"(?s)<w:tblGrid>.*?</w:tblGrid>",
                   "<w:tblGrid>" + "".join('<w:gridCol w:w="%d"/>' % v for v in w) + "</w:tblGrid>", t, count=1)
        t = re.sub(r'<w:tblW w:w="\d+" w:type="dxa"/>',
                   '<w:tblW w:w="%d" w:type="dxa"/>' % sum(w), t, count=1)
        t = re.sub(r'<w:tblW w:w="\d+" w:type="pct"/>',
                   '<w:tblW w:w="%d" w:type="dxa"/>' % sum(w), t, count=1)
        if "<w:tblLayout" not in t:
            t = t.replace("<w:tblPr>", '<w:tblPr><w:tblLayout w:type="fixed"/>', 1)

        def one_row(rm):
            idx = [0]

            def one_cell(cm):
                wd = w[min(idx[0], len(w) - 1)]
                idx[0] += 1
                return re.sub(r'<w:tcW w:w="\d+" w:type="dxa"/>',
                              '<w:tcW w:w="%d" w:type="dxa"/>' % wd, cm.group(0), count=1)
            return re.sub(r"(?s)<w:tc(?: [^>]*)?>.*?</w:tc>", one_cell, rm.group(0))

        done[0] += 1
        return re.sub(r"(?s)<w:tr(?: [^>]*)?>.*?</w:tr>", one_row, t)

    x = re.sub(r"(?s)<w:tbl>.*?</w:tbl>", one_tbl, x)
    items[key] = x.encode("utf-8")
    with zipfile.ZipFile(docx, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in items.items():
            z.writestr(k, v)
    over = sum(1 for t in re.findall(r"(?s)<w:tbl>.*?</w:tbl>", x)
               if sum(int(v) for v in re.findall(r'<w:gridCol w:w="(\d+)"', t)) > text_w)
    print("表格排版：%d 张已按内容需求压进版心 %d twips；仍超宽 %d 张；放不下 %d 张"
          % (done[0], text_w, over, len(UNFITTED)))
    for n, need, budget in UNFITTED:
        print("   ⚠ %d 列的表最低要 %d twips（版心只有 %d）⇒ 这张表该缩短或转置，硬塞必然裁字" % (n, need, budget))
    return over + len(UNFITTED)


def _png_size(b):
    """从 PNG 头 IHDR 读像素宽高（不引 PIL：签名 8 字节 + 字段长 4 + "IHDR" + 宽 4 + 高 4）。"""
    if b[:8] != b"\x89PNG\r\n\x1a\n" or b[12:16] != b"IHDR":
        return 0, 0
    return int.from_bytes(b[16:20], "big"), int.from_bytes(b[20:24], "big")


def fit_images(docx):
    """把 LibreOffice 留下的**外链图片**改成真正内嵌，并按版心宽度与该图真实像素比定尺。

    10/16 配图时实测的三条 LO 行为，都不会让构建报错，但会让交付物在评委机器上变成空白：
    ① LO 从 HTML 导入 `<img>` 时**不内嵌**：rels 里写的是 `file://~/...` + `TargetMode="External"`，
      `word/media/` 一个字节都没有 ⇒ 本机看着正常（它去读你磁盘上的原图），换台机器就是 N 个空白框。
    ② 既不认 CSS 的 `img width`，也不看 PNG 自带的 pHYs dpi，一律按 96dpi 兜底
      ⇒ 1260px 的原图被排成 33.34cm（比 A4 纸还宽）。
    ③ 外链图片的宽高它不解析，直接给 1:1 正方形 ⇒ 就算宽度压回版心，图里的字仍会被拉扁。
    所以这三件事都由本函数自己做：读源 PNG 字节写进 `word/media/`，给 `[Content_Types].xml` 补 png 声明，
    rels 改成内部关系、`r:link` 改 `r:embed`，宽高按该图真实像素比换算成 EMU。返回缺陷数（0 = 通过）。
    """
    with zipfile.ZipFile(docx) as z:
        items = {n: z.read(n) for n in z.namelist()}
    key, rkey = "word/document.xml", "word/_rels/document.xml.rels"
    x, rels = items[key].decode("utf-8"), items[rkey].decode("utf-8")
    pg, mar = re.search(r'<w:pgSz w:w="(\d+)"', x), re.search(r'<w:pgMar w:left="(\d+)" w:right="(\d+)"', x)
    text_w = int(pg.group(1)) - int(mar.group(1)) - int(mar.group(2)) if pg and mar else TEXT_W
    budget = text_w * 635                                   # twips → EMU
    want = min(int(FIG_CM * 360000), budget)                # 1cm = 360000 EMU
    bad = []
    if x.count("<w:drawing>") != len(FIGS):
        print("   ⚠ drawing 数 %d ≠ 源图数 %d ⇒ 无法逐张对位内嵌，先查 `![题注]` 行"
              % (x.count("<w:drawing>"), len(FIGS)))
        return 1
    rel_tgt = dict(re.findall(r'<Relationship Id="([^"]+)"[^>]*?Target="([^"]*)"', rels))
    rids = []

    def one(m):
        d, i = m.group(0), len(rids)
        blip = re.search(r'<a:blip r:(?:link|embed)="([^"]+)"', d)
        if not blip:
            bad.append("第 %d 张 drawing 里没有 <a:blip> 引用 ⇒ Word 里是空白" % (i + 1))
            return d
        rid = blip.group(1)
        rids.append(rid)
        base = unquote(rel_tgt.get(rid, "").split("/")[-1])
        if base and base != os.path.basename(FIGS[i]):
            bad.append("第 %d 张 drawing 指向 %s，但正文第 %d 个 `![题注]` 是 %s ⇒ 顺序错位"
                       % (i + 1, base, i + 1, os.path.basename(FIGS[i])))
            return d
        src = os.path.join(OUT_DIR, FIGS[i])
        if not os.path.exists(src):
            bad.append("源图缺失：%s" % src)
            return d
        raw = open(src, "rb").read()
        w_px, h_px = _png_size(raw)
        if not w_px:
            bad.append("%s 读不到 IHDR ⇒ 不是合法 PNG" % os.path.basename(src))
            return d
        items["word/media/image%d.png" % (i + 1)] = raw
        cx, cy = want, int(round(want * h_px / w_px))
        d = re.sub(r'cx="\d+" cy="\d+"', lambda em: 'cx="%d" cy="%d"' % (cx, cy), d)
        return d.replace('r:link="%s"' % rid, 'r:embed="%s"' % rid)

    x = re.sub(r"(?s)<w:drawing>.*?</w:drawing>", one, x)
    for i, rid in enumerate(rids):
        rels = re.sub(r'<Relationship [^>]*Id="%s"[^>]*/>' % re.escape(rid),
                      '<Relationship Id="%s" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                      'relationships/image" Target="media/image%d.png"/>' % (rid, i + 1),
                      rels, count=1)
    ct = items["[Content_Types].xml"].decode("utf-8")
    if 'Extension="png"' not in ct:
        ct = ct.replace("</Types>", '<Default Extension="png" ContentType="image/png"/></Types>')
    keep = {"word/media/image%d.png" % (i + 1) for i in range(len(rids))}
    for n in [n for n in items if n.startswith("word/media/") and n not in keep]:
        bad.append("docx 里有一张来历不明的媒体件 %s" % n)
        del items[n]
    for name, blob in ((key, x), (rkey, rels), ("[Content_Types].xml", ct)):
        items[name] = blob.encode("utf-8")
    with zipfile.ZipFile(docx, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in items.items():
            z.writestr(k, v)
    print("图片排版：%d 张已内嵌进 word/media/（LO 原本只写 file:/// 外链，换台机器就是空白）；"
          "纸面 %.2fcm 宽 × 各图真实像素比，版心 %.1fcm" % (len(rids), want / 360000.0, text_w / 566.929))
    for b in bad:
        print("   ⚠ %s" % b)
    return len(bad)


def check_docx(docx, htm):
    """交付物体检（**写完再验一遍**，与 `fit_tables` 里的那套判据互为对照）。

    为什么必须有这一步（10/13 用户在 Word 里实测撞出来的三类静默缺陷，此前**全部漏检**）：
    ① LibreOffice 把表排得比页面还宽 ⇒ 内容戳出右边界；
    ② 长串（`Brent_wti_spread_10d`、URL、时间戳）顶宽单元格 ⇒ 列被撑爆、字被裁掉；
    ③ 装配器自己的缺陷 ⇒ 单元格数与源表对不上、内容整格丢失、`**` 标记漏进纸面。
    这三类都不会让构建报错，所以只能拿**源文件**与**产物**逐字对账。返回缺陷数（0 = 通过）。
    """
    with zipfile.ZipFile(docx) as z:
        x = z.read("word/document.xml").decode("utf-8")
    pg, mar = re.search(r'<w:pgSz w:w="(\d+)"', x), re.search(r'<w:pgMar w:left="(\d+)" w:right="(\d+)"', x)
    text_w = int(pg.group(1)) - int(mar.group(1)) - int(mar.group(2)) if pg and mar else TEXT_W
    bad = []
    tbls = re.findall(r"(?s)<w:tbl>.*?</w:tbl>", x)
    # ① 没有任何一张表宽过版心；② 每一列都必须容得下它最宽的"不可断片段"
    n_over = n_clip = 0
    for t in tbls:
        w = [int(v) for v in re.findall(r'<w:gridCol w:w="(\d+)"', t)]
        if sum(w) > text_w:
            n_over += 1
        dn, _vol = col_demands(t, len(w))
        for i, d in enumerate(dn):
            if w[i] < d - 20:
                n_clip += 1
    if n_over:
        bad.append("%d 张表仍宽过版心" % n_over)
    if n_clip:
        bad.append("%d 列仍放不下最宽的不可断片段（字会被裁）" % n_clip)
    # ③ 内容完整性：逐格比文字。**两侧都从"原始 XML/HTML"过一次同样的归一化**
    #    （先删标签、再解实体）——早先版本对 docx 侧解了两次实体，把 `<北京日>` 当标签删了，
    #    报出 14 处假阳性；docx 里内容其实完好。
    def norm(raw):
        return re.sub(r"\s+", "", html.unescape(re.sub(r"<[^>]+>", "", raw))).replace("\u200b", "")
    miss = 0
    flat = []
    for ti, t in enumerate(tbls):
        for c in re.findall(r"(?s)<w:tc(?: [^>]*)?>.*?</w:tc>", t):
            flat.append((ti + 1, c))
    if len(MD_CELLS) != len(flat):
        bad.append("单元格总数与源文件不一致：源 %d / docx %d" % (len(MD_CELLS), len(flat)))
    for (tn, raw), s in zip(flat, MD_CELLS):
        if norm(raw) != norm(s):
            miss += 1
            if miss <= 5:
                print("   ⚠ 第 %d 张表有一格内容与源文件不一致：\n      源：%s\n      docx：%s"
                      % (tn, norm(s)[:70], norm(raw)[:70]))
    if miss:
        bad.append("%d 个单元格内容与源文件不一致" % miss)
    # ④ 标记残留：<pre>/<code> 之外不许有 ** 或 \|，也不许有没被替换掉的 `{{事实键}}`。
    #    `substitute_facts` 对未知键只打印一行 ⚠ 并把 `{{...}}` 原样留在输出里、退码 0（装配不因此中断）；
    #    所以**必须在这道交付物体检里再抓一次**，否则一个漏键就会让模板语法直接印进提交的 docx。
    #    （第十八份表那轮 `derived.endgame.*` 已恒写键、left=0 时两键渲染成"（无数据）"，正是为了不让
    #     占位符漏进这里；这道检查是兜住"将来又有人引用了一个 facts.json 里没有的键"。）
    h = open(htm, encoding="utf-8").read()
    h = re.sub(r"(?s)<pre>.*?</pre>", "", h)
    h = re.sub(r"(?s)<code>.*?</code>", "", h)
    if "**" in h or "\\|" in h:
        bad.append("`**`/`\\|` 残留 %d 处（正文里不该出现原始标记）" % (h.count("**") + h.count("\\|")))
    left_over = re.findall(r"\{\{[^{}]+\}\}", h)
    if left_over:
        bad.append("未替换的事实键残留 %d 处（`substitute_facts` 报了未知键但装配仍出了产物）：%s"
                   % (len(left_over), "、".join(sorted(set(left_over))[:6])))
    # ⑤ 图件：源几张就得嵌几张，而且必须是**内嵌**、字节与源一致、宽不超版心、长宽比没被写成正方形。
    #     （"有 9 个 <w:drawing>" 只证明版面上有位置，不证明图片跟着文件走——10/16 就是被这条骗过去的：
    #      LO 写的是 file:/// 外链，本机预览一切正常，docx 里却零媒体件。所以下面三查一个都不能省。）
    n_draw = len(re.findall(r"<w:drawing>", x))
    with zipfile.ZipFile(docx) as z:
        rels = z.read("word/_rels/document.xml.rels").decode("utf-8")
        media = {n: z.read(n) for n in z.namelist() if n.startswith("word/media/")}
    if n_draw != len(FIGS):
        bad.append("图件数与源文件不一致：源 %d / docx %d（少的那张在 Word 里是空白）" % (len(FIGS), n_draw))
    if 'TargetMode="External"' in rels:
        bad.append("rels 里还有 %d 处 TargetMode=\"External\" ⇒ 图是外链，换台机器打开就是空白"
                   % rels.count('TargetMode="External"'))
    if len(media) != n_draw:
        bad.append("word/media/ 只有 %d 个媒体件，但正文有 %d 张图 ⇒ 少的那些没跟着 docx 走"
                   % (len(media), n_draw))
    wrong_bytes = []
    for i, (n, b) in enumerate(sorted(media.items(), key=lambda kv: int(re.findall(r"\d+", kv[0])[0]))):
        src = os.path.join(OUT_DIR, FIGS[i]) if i < len(FIGS) else ""
        if b != (open(src, "rb").read() if os.path.exists(src) else None):
            wrong_bytes.append(os.path.basename(n))
    if wrong_bytes:
        bad.append("%d 个内嵌图片字节与源 PNG 不一致：%s" % (len(wrong_bytes), "、".join(wrong_bytes[:3])))
    too_wide = []
    for cx in re.findall(r'<wp:extent cx="(\d+)"', x):
        if int(cx) > text_w * 635 + 6350:      # twips→EMU，容 0.01in 取整误差
            too_wide.append(int(cx) / 635)
    if too_wide:
        bad.append("%d 张图宽过版心（最大 %.0f twips / 版心 %d）⇒ 缩小 figsize 或提高存图 dpi"
                   % (len(too_wide), max(too_wide), text_w))
    # 长宽比：drawing 的 cy/cx 必须等于源 PNG 的像素比，否则 Word 里字被拉扁（LO 给外链图一律 1:1）
    sq = []
    for d in re.findall(r"(?s)<w:drawing>.*?</w:drawing>", x):
        wh = re.search(r'<wp:extent cx="(\d+)" cy="(\d+)"', d)
        if wh:
            cx_, cy_ = int(wh.group(1)), int(wh.group(2))
            if cx_ and abs(cy_ / cx_ - 1.0) < 0.01:
                sq.append("1:1")
    if sq:
        bad.append("%d 张图的宽高比是 1:1 ⇒ 定尺没按源图像素比算，纸面上的字会被拉扁" % len(sq))
    print("图件体检：源 %d 张 / drawing %d 张 / 内嵌 %d 个媒体件（字节逐张对过源 PNG）、外链 %d 处；纸面宽度 %s"
          % (len(FIGS), n_draw, len(media), rels.count('TargetMode="External"'),
             "、".join("%.2f cm" % (int(cx) / 360000.0) for cx in
                       sorted(set(re.findall(r'<wp:extent cx="(\d+)"', x)))) or "无"))
    print("交付物体检：%s" % ("；".join(bad) if bad else
          "%d 张表全部落在版心内、无顶宽列、%d 个单元格内容与源文件逐字一致、无标记残留、"
          "%d 张图已内嵌（字节与源一致、宽不超版心、长宽比正确）"
          % (len(tbls), len(flat), n_draw)))
    return len(bad)


def load_facts():
    """读事实源（`docs/报告/facts.json`，由 scripts/report_facts.py 生成）。缺了就返回 {}。"""
    if not os.path.exists(FACTS):
        return {}
    try:
        with open(FACTS, encoding="utf-8") as fh:
            return json.load(fh)
    except (ValueError, OSError) as e:
        print("  ！facts.json 读不了（%s）⇒ 本次按无事实源装配" % e)
        return {}


def flatten_facts(facts, prefix=""):
    """把嵌套 dict 展平成 `a.b.c` → 值，只保留标量（列表/字典不参与替换）。"""
    out = {}
    for k, v in facts.items():
        key = "%s.%s" % (prefix, k) if prefix else k
        if isinstance(v, dict):
            out.update(flatten_facts(v, key))
        elif isinstance(v, list):
            continue
        else:
            out[key] = v
    return out


def fmt_fact(v, spec):
    """按 `{{key|.4f}}` 里那段 Python 格式说明符渲染；没写就智能默认。"""
    if spec:
        try:
            return format(v, spec)
        except (ValueError, TypeError):
            return str(v)
    if isinstance(v, float):
        return ("%.4f" % v).rstrip("0").rstrip(".") if v not in (0.0,) else "0"
    return str(v)


def substitute_facts(text, flat, origin=""):
    """把 `{{key}}` / `{{key|.4f}}` 换成真实值。**未知键直接报错**——防止打错键名静默留白。"""
    unknown = []

    def repl(m):
        body = m.group(1).strip()
        key, _, spec = body.partition("|")
        key, spec = key.strip(), spec.strip()
        if key not in flat:
            unknown.append(key)
            return m.group(0)
        v = flat[key]
        if v is None:
            return "（无数据）"
        return fmt_fact(v, spec)

    out = re.sub(r"\{\{([^{}]+)\}\}", repl, text)
    for k in unknown:
        print("  ！%s 引用了不存在的事实键 {{%s}}（原样保留）" % (origin or "源文件", k))
    return out, unknown


def facts_drift():
    """事实源与现算是否一致 + A6.3 行数是否过期。**只报不改**。"""
    bad = []
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import report_facts
        facts = report_facts.build()
    except Exception as e:                      # 现算失败不应阻止出报告
        return [("事实源", "report_facts.build() 失败：%s" % e)]
    disk = load_facts()
    if disk:
        a = json.loads(json.dumps(disk))
        b = json.loads(json.dumps(facts))
        a.pop("generated_at", None)
        b.pop("generated_at", None)
        if a != b:
            diff = sorted(k for k in b if a.get(k) != b.get(k))
            bad.append(("事实源", "docs/报告/facts.json 与现算不一致（%s）⇒ 跑 "
                                  "python3 scripts/report_facts.py 刷新" % "、".join(diff[:6])))
    else:
        bad.append(("事实源", "缺 docs/报告/facts.json ⇒ 跑 python3 scripts/report_facts.py 生成"))
    _n, stale = report_facts.per_file_staleness(facts)
    for name, reg, cur in stale:
        bad.append(("代码清单", "A6.3 登记 `%s` %s 行 → 实际 %s 行" % (name, reg, cur)))
    return bad


def build():
    files = sorted(f for f in os.listdir(SEC) if f.endswith(".md"))
    if not files:
        print("sections/ 里没有 .md"); return 1
    use_facts = "--no-facts" not in sys.argv
    flatfacts = flatten_facts(load_facts()) if use_facts else {}
    n_sub, unknown_facts = 0, []
    parts, flat = [], []
    for f in files:
        # 00-封面.md 只是历史存档：封面/目录/页眉页脚由 scripts/style_report.py
        # 在 docx 层重做（HTML→LibreOffice 会丢掉块级底色、内边距与页码字段）。
        if f.startswith("00-"):
            continue
        src = open(os.path.join(SEC, f), encoding="utf-8").read()
        if flatfacts:
            src, unk = substitute_facts(src, flatfacts, origin=f)
            unknown_facts.extend(unk)
            n_sub += len(re.findall(r"\{\{[^{}]+\}\}", src)) * 0   # 计数在替换前才准
        body, t = render(src, break_before_first=True)
        parts.append(body)
        flat.extend(t)
    if use_facts:
        print("事实源：docs/报告/facts.json → 已展开 %d 个可引用键" % len(flatfacts))
    stale = facts_drift() if use_facts else []
    doc = ("<!DOCTYPE html><html><head><meta charset='utf-8'>"
           "<title>%s 复赛报告</title><style>%s</style></head><body>%s</body></html>"
           % (TEAM_ID, CSS, "\n".join(parts)))
    htm = os.path.join(OUT_DIR, "复赛报告.html")
    open(htm, "w", encoding="utf-8").write(doc)
    print("HTML：%s（%d 字符 / 磁盘 %d 字节，章节文件 %d 个，表格 %d 张）"
          % (htm, len(doc), os.path.getsize(htm), len(files), doc.count("<table>")))
    if BAD_ROWS:
        print("⚠ 装配缺陷 %d 处（表格未转义的竖线/换行续写，或图片语法、缺图）：" % len(BAD_ROWS))
        for kind, detail in BAD_ROWS:
            print("   [%s] %s" % (kind, detail))
    if unknown_facts:
        print("⚠ 事实键打错 %d 处（已原样保留在输出里）：%s"
              % (len(unknown_facts), "、".join(sorted(set(unknown_facts)))))
    if stale:
        print("⚠ 事实源体检 %d 项未过：" % len(stale))
        for kind, detail in stale:
            print("   [%s] %s" % (kind, detail))
    elif use_facts:
        print("事实源体检：facts.json 与现算一致，A6.3 行数逐只对得上")
    if "--no-docx" in sys.argv:
        return 0
    r = subprocess.run(["soffice", "--headless", "--convert-to", "docx:MS Word 2007 XML",
                        "--outdir", OUT_DIR, htm], capture_output=True, text=True, timeout=600)
    made = os.path.join(OUT_DIR, "复赛报告.docx")
    if os.path.exists(made):
        os.replace(made, os.path.join(OUT_DIR, DOCX_NAME))
        path = os.path.join(OUT_DIR, DOCX_NAME)
        bad = fit_tables(path) + fit_images(path) + check_docx(path, htm) + len(BAD_ROWS) + len(stale)
        # 版式层：封面 / 目录 / 页眉页脚 / 字体 / 表格 / 引文块。放在最后，
        # 不参与上面的“源文件逐格对账”（它新增封面与目录表格）。
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import style_report
            style_report.style_docx(path)
            style_report.update_toc_pages(path)
        except Exception as e:                  # 版式失败不让内容交付失败
            bad += 1
            print("   ⚠ 版式层失败：%s" % e)
        print("DOCX：%s（%d 字节）%s" % (path, os.path.getsize(path),
                                        "" if not bad else " ⇒ ⚠ 交付物体检 %d 项未过" % bad))
    else:
        print("soffice 转换失败：", r.stdout[-400:], r.stderr[-400:]); return 1
    return 0


if __name__ == "__main__":
    sys.exit(build())
