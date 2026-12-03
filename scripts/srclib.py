#!/usr/bin/env python3
"""srclib.py —— `data/source_log.md` 那张"已获取"表的**唯一写入口**与**第一个读者**。

来历（11/07，`docs/03 §85`）：这张表有四支写入者，其中三支（`fetch_yahoo`／`fetch_cnbc`／
`fetch_eia_bulk`）各自复制粘贴了同一段代码：

    txt.replace("\\n## 外部价位的交叉核对", row + marker, 1)

`marker` 自带前导换行，`replace` 把那个换行**当作上一行的行尾吃掉**、又补到新行之后 ⇒
只要"表末行"与那节标题之间**没有空行**（这张表的实际版式就是没有），新行就**粘在上一行屁股
后面**，两根 10 列的行焊成一根 20 列的坏行。11/07 第三次实测触发（前两次留下的坏行 = #24、#32）。
唯一写对的 `fetch_news.py` 用的是**按行 insert**——正确先例本来就在同一个仓库里。

而它能活五周不响，根因不在那三行代码，在于**这张表从来没有读者**：没有脚本、回归、门禁读过它，
写坏了没人喊。所以这里同时放两件事：
  · `append_row()` —— 按行插入（`split("\\n")` 之后插，从源头断掉整类换行 bug）+ 可选自动编号
    + 写完立刻自检；四支 fetch 全部改调它 ⇒ 下次要修只修一处；
  · `check_rows()` —— 列数守恒的判据本身，`daily_run.sh` 末尾、`test_srclib.py` 与人工都用它。

定位：只动**留痕表的形状**，不动任何数据、不碰提交数值链。表格内容一律由调用方给。

用法:
  python3 scripts/srclib.py            # 打印表现状（只读）
  python3 scripts/srclib.py --check    # 只读体检 ⇒ 有坏行退 1（流水线与 CI 挂的就是这一条）
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRCLOG = os.path.join(ROOT, "data", "source_log.md")
HEADING = "## 外部价位的交叉核对"
HEADER_START = "| # | 数据集"
NCOL = 10                       # 表头十列：# 数据集 原始出处 获取网址 采集时间(UTC) 字段 时间范围 行数 用途 许可
NUM_RE = re.compile(r"^\|\s*(\d+)\s*\|")


def _lines(path):
    with open(path, encoding="utf-8") as f:
        return f.read().split("\n")        # 不带行尾换行 ⇒ 插入永远是"插一行"，不是"接一段字符"


def _is_row(l):
    return l.startswith("|") and not set(l) <= set("-|: ")


def _head_pipes(lines):
    for l in lines:
        if l.startswith(HEADER_START):
            return l.count("|")
    return 0


def next_number(lines, stop):
    """表里现有最大编号 + 1（`fetch_news` 原本的算法，抽到这一份）。"""
    nums = [int(m.group(1)) for l in lines[:stop] for m in [NUM_RE.match(l)] if m]
    return (max(nums) + 1) if nums else 1


def check_rows(path=None):
    path = path or SRCLOG        # 不在默认参数里绑 SRCLOG ⇒ 测试可以 monkeypatch
    """只读体检。返回缺陷清单（空表 = 表是干净的）。

    两类判据：
      · **列数守恒**——表内每行的顶层竖线数必须等于表头那行（`> 表头` 就是两根行被焊在一起，
        `< 表头` 就是某一格被合并/漏掉了）；
      · **锚点小节前正好一个空行**——写入口依赖这个版式，多一个少一个都说明有人手工动过表尾。
    """
    lines = _lines(path)
    bad = []
    head = _head_pipes(lines)
    if not head:
        return [{"kind": "无表头", "line": 0, "note": "找不到 `%s` 那一行" % HEADER_START}]
    hit = [i for i, l in enumerate(lines) if l.startswith(HEADING)]
    if not hit:
        return [{"kind": "无锚点小节", "line": 0, "note": "找不到 `%s`" % HEADING}]
    h = hit[0]
    for i in range(h):
        l = lines[i]
        if not _is_row(l) or l.startswith(HEADER_START):
            continue
        tail = l.rstrip().endswith("|")
        if not tail:
            bad.append({"kind": "行尾缺竖线", "line": i + 1, "pipes": l.count("|"), "head": head,
                        "note": "该行没有以 `|` 收尾 ⇒ 最后一格会被读者当成不存在：%s…" % l[:40]})
        # 缺末竖线的行先补上再比列数，免得同一行同时报"缺竖线"和"短行"两条
        n = l.count("|") + (0 if tail else 1)
        if n > head:
            bad.append({"kind": "粘行", "line": i + 1, "pipes": n, "head": head,
                        "note": "%d 根竖线（表头 %d）⇒ 两根行焊在一起：%s…" % (n, head, l[:40])})
        elif n < head:
            bad.append({"kind": "短行", "line": i + 1, "pipes": n, "head": head,
                        "note": "%d 根竖线（表头 %d）⇒ 少 %d 列：%s…" % (n, head, head - n, l[:40])})
    blank = 0
    j = h - 1
    while j >= 0 and lines[j].strip() == "":
        blank += 1
        j -= 1
    if blank != 1:
        bad.append({"kind": "空行数", "line": h + 1, "pipes": blank, "head": 1,
                    "note": "`%s` 前面有 %d 个空行（写入口要求正好 1 个）" % (HEADING, blank)})
    return bad


def count_rows(path=None):
    path = path or SRCLOG
    """"已获取"那张表的数据行数（锚点小节之前的表区，不含表头与分隔行）。
    文件后面还有《脚本状态》等别的表 ⇒ 只数这一张，否则"96 行"这种数是错的。
    `_is_row` 本来就把分隔行（整行只有 `-|: `）挡在外面、表头另有 `HEADER_START` 过滤
    ⇒ 这里**不能再减 1**（11/07 第一次写的时候多减了一次，把 54 行念成 53 行）。"""
    lines = _lines(path)
    hit = [i for i, l in enumerate(lines) if l.startswith(HEADING)]
    stop = hit[0] if hit else len(lines)
    return sum(1 for l in lines[:stop] if _is_row(l) and not l.startswith(HEADER_START))


def append_row(cells, path=None, numbered=False, dedup=None, quiet=False):
    """往"已获取"表插一行。**唯一合法写入口**，别再自己拼 `replace`。

    cells    : 十个单元格的文本（顺序 = 表头十列；`numbered=True` 时首格留空由本函数填号）。
    numbered : True ⇒ 首格填"现有最大编号 +1"（人登记的那种条目）；
               False ⇒ 首格留空 `| |`（脚本自动抓取的条目的历史形状，别改成有号，
               否则与 #13/#17/#24… 那些旧行不一致，而且编号一旦被引用就得整表重排）。
    dedup    : 子串或子串列表；**全部**已在文件里出现 ⇒ 跳过不写（幂等，同日重跑不重复登记）。
    返回 True = 写了 / False = 跳过。写完自检：坏行当场打 `!!`，但**不回滚、不抛异常**——
    数据已经落盘了，留痕的形状问题不该让一次抓取失败。
    """
    path = path or SRCLOG             # 同上：不在默认参数里绑，否则 monkeypatch 无效
    cells = [("" if c is None else str(c)).strip() for c in cells]   # 允许调用方直接给 int（行数、条数）
    if len(cells) != NCOL:
        raise ValueError("srclib.append_row：表格必须 %d 列，收到 %d 列" % (NCOL, len(cells)))
    for k, c in enumerate(cells):
        if "|" in c or "\n" in c:
            raise ValueError("srclib.append_row：第 %d 格含竖线或换行（列数守恒会被破）：%r"
                             % (k + 1, c[:40]))
    lines = _lines(path)
    hit = [i for i, l in enumerate(lines) if l.startswith(HEADING)]
    if not hit:
        print("!! source_log 找不到锚点小节 `%s` ⇒ 没登记这一行（表版式被人改过，先人工看）" % HEADING)
        return False
    h = hit[0]
    keys = [dedup] if isinstance(dedup, str) else list(dedup or [])
    joined = "\n".join(lines)
    if keys and all(k in joined for k in keys):
        if not quiet:
            print("  (source_log 已有登记 %s ⇒ 跳过追加)" % keys[0])
        return False
    body = list(cells)
    body[0] = str(next_number(lines, h)) if numbered else ""
    row = "|".join([""] + [(" %s " % c) if c else " " for c in body]) + "|"
    # 逐格 " 内容 "、空格子只留一个空格 ⇒ 与历史上脚本自动写的那批 `| | BZ=F 日线 …` 逐字节同形
    # 插在锚点小节前面、并保证**小节前正好留一个空行**：原来有空行 ⇒ 插在空行之前；原来没有
    # （这张表的历史版式就是没有）⇒ 插完在新行与标题之间补一个空行。补的位置很关键——补在
    # 新行**上面**等于没补，标题仍然紧贴新行，正是旧写法留下坏行的那一维。
    if h - 1 >= 0 and lines[h - 1].strip() == "":
        lines.insert(h - 1, row)
    else:
        lines.insert(h, row)
        lines.insert(h + 1, "")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    bad = check_rows(path)
    if not quiet:
        print("  → source_log.md 已登记（表内 %d 行）" % count_rows(path))
    if bad:
        print("!! source_log 表有 %d 处坏行（本次写入之后）⇒ 见 `python3 scripts/srclib.py --check`"
              % len(bad))
    return not bad


def head_pipes(path=None):
    return _head_pipes(_lines(path or SRCLOG))


def main(argv):
    bad = check_rows()
    nrows = count_rows()
    hp = head_pipes()
    if "--check" in argv:
        if bad:
            for b in bad:
                print("!! 第 %-4d 行 [%s] %s" % (b["line"], b["kind"], b["note"]))
            print("⇒ 留痕表 %d 行里 %d 处坏行（不影响任何提交数值，但审计留痕不能带病归档）"
                  % (nrows, len(bad)))
            return 1
        print("✓ 留痕表 %d 行、列数全对（顶层竖线 == 表头 %d）、锚点小节前正好一个空行"
              % (nrows, hp))
        return 0
    print("留痕表 %s：%d 行、表头 %d 列、坏行 %d 处" % (SRCLOG, nrows, hp, len(bad)))
    for b in bad:
        print("  第 %d 行 [%s]：%s" % (b["line"], b["kind"], b["note"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
