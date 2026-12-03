#!/usr/bin/env python3
"""`srclib.py`（留痕表唯一写入口 + 第一个读者）的回归自检（纯离线、写入只发生在临时目录）。

为什么要有（docs/03 §85）：`data/source_log.md` 那张"已获取"表被四支 fetch 写了五周，其中三支
用的是同一句 `txt.replace("\n## 外部价位的交叉核对", row + marker, 1)`。marker 自带的前导换行
会被 `replace` **当作上一行的行尾吃掉**、又补到新行之后 ⇒ 只要表末行与那节标题之间没有空行
（这张表的实际版式就是没有），新行就**粘在上一行屁股后面**，两根 10 列的行焊成一根 22 根竖线的
坏行。11/07 第三次实测触发（前两次留下的坏行 = #24、#32）。

它能活五周不响的真正原因是**这张表从来没有读者**。所以这里同时钉三件事：
  · 写入口不再可能产出坏行（①–⑩）；
  · 读者确实认得出四类缺陷、且 `--check` 的返回码就是门禁挂的那一条（⑪–⑯）；
  · 四支 fetch 确实接到了这一个写入口上（⑰–⑳，含离线真跑一遍看它们递了几格）。
⑲ 对现网那张表**只做只读体检**，跑完还要证明它一字节没变。

用法: python3 scripts/test_srclib.py     # 全过打印 ALL PASS，否则非零退出
"""
import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import srclib  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
REAL = os.path.join(ROOT, "data", "source_log.md")
fails = []


def check(name, got, want):
    pairs = list(zip(got, want)) if isinstance(want, (tuple, list)) and \
        isinstance(got, (tuple, list)) and not isinstance(want, str) else [(got, want)]
    for i, (g, w) in enumerate(pairs):
        ok = (w[1:] in (g or "")) if isinstance(w, str) and w.startswith("*") else (g == w)
        if not ok:
            fails.append("%s 第%d项：%r != %r" % (name, i, g, w))
            print("  ✗ %s → %r" % (name, got))
            return
    print("  ✓ %s" % name)


def raises(fn, *a, **kw):
    try:
        fn(*a, **kw)
    except ValueError as e:
        return str(e)
    except Exception as e:                        # 非 ValueError = 契约没立住
        return "WRONG-EXC:%r" % e
    return None


# ---- 临时目录里的一张"够小就行"的表：锚点前那张"已获取" + 后面另一张《脚本状态》 ----
HEADER = ("| # | 数据集 | 原始出处 | 获取网址 | 采集时间(UTC) | 字段 | 时间范围 "
          "| 行数 | 用途 | 许可 |")
SEP = "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"
TAIL = ["", "## 外部价位的交叉核对（非建模输入，仅用于口径判定）", "", "正文一句", "",
        "## 脚本状态", "", "| 脚本 | 状态 |", "| --- | --- |", "| fetch_x | ok |"]


def arow(n, tag):
    return ("| %s | %s | 出处%s | 网址%s | 2026-11-07 07:00 | 字段 | 范围 | %d | 用途 | 许可 |"
            % (n, tag, tag, tag, 124))


def fixture(blank=True):
    """blank=False = 这张表**历史上真实的版式**：表末行下面直接就是那节标题，中间没有空行。"""
    lines = [HEADER, SEP, arow(24, "A"), arow(32, "B")]
    return "\n".join(lines + (TAIL if blank else TAIL[1:])) + "\n"


def tmpfile(text):
    d = tempfile.mkdtemp(prefix="srclib_")
    p = os.path.join(d, "source_log.md")
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)
    return p


CELLS = ["", "新数据集", "出处N", "网址N", "2026-11-07 07:30", "字段N", "范围N", 42, "用途N", "许可N"]
TMP_DIRS = []


def make(text):
    p = tmpfile(text)
    TMP_DIRS.append(os.path.dirname(p))
    return p


# ---- ① 那颗雷本身：表末行与标题之间没有空行 ⇒ 新行必须独立成行 --------------
p = make(fixture(blank=False))
srclib.append_row(CELLS, path=p, quiet=True)
ls = open(p, encoding="utf-8").read().split("\n")
h = [i for i, l in enumerate(ls) if l.startswith(srclib.HEADING)][0]
check("① 无空行版式：新行独立成行、标题仍是自己一行（旧写法在这里产出 22 竖线的焊行）",
      (ls[h - 1] == "", "新数据集" in ls[h - 2], ls[h].startswith(srclib.HEADING)),
      (True, True, True))
check("① 插完自动补上那个空行 ⇒ 体检 0 处坏行、表 3 行",
      (srclib.check_rows(p), srclib.count_rows(p)), ([], 3))

# ---- ② 反证：把旧写法原样跑一遍，读者必须当场喊出来 ------------------------
p2 = make(fixture(blank=False))
old = open(p2, encoding="utf-8").read()
glue_line = "| | C | D | E | F | G | H | I | J | K |"
open(p2, "w", encoding="utf-8").write(
    old.replace("\n" + srclib.HEADING, glue_line + "\n" + srclib.HEADING, 1))
bad2 = srclib.check_rows(p2)
stick = [b for b in bad2 if b["kind"] == "粘行"]
check("② 反证：旧 replace 写法同样版式必焊出一根 22 竖线的行，读者报『粘行』",
      (len(stick), stick[0]["pipes"], stick[0]["line"]), (1, 22, 4))
check("② 顺带报出『表末行与标题之间没空行』这条（写入口依赖的版式）",
      [b["kind"] for b in bad2], ["粘行", "空行数"])

# ---- ③ 已有空行的版式（fetch_news 那种）不许再插第二个空行 ----------------
p3 = make(fixture(blank=True))
srclib.append_row(CELLS, path=p3, quiet=True)
l3 = open(p3, encoding="utf-8").read().split("\n")
h3 = [i for i, l in enumerate(l3) if l.startswith(srclib.HEADING)][0]
check("③ 已有一个空行 ⇒ 行插在空行之前，小节前仍正好一个空行",
      (l3[h3 - 1] == "", l3[h3 - 2].startswith("|"), l3[h3 - 3].startswith("|"),
       l3[h3 - 4].startswith("|")), (True, True, True, True))

# ---- ④ 列数契约：不是 10 格就抛 ValueError，且不写出半根行 ----------------
before4 = open(p3, encoding="utf-8").read()
m9 = raises(srclib.append_row, CELLS[:9], path=p3, quiet=True)
m11 = raises(srclib.append_row, CELLS + ["多的一格"], path=p3, quiet=True)
check("④ 9 格 / 11 格都拒写（报错点名『必须 10 列』）、文件一字节不动",
      (bool(m9) and "10 列" in m9, bool(m11) and "10 列" in m11,
       open(p3, encoding="utf-8").read() == before4), (True, True, True))

# ---- ⑤ 单元格含竖线/换行 ⇒ 直接拒绝（否则列数守恒必被破） ----------------
for k, v in (("竖线", "含|的格子"), ("换行", "含\n的格子")):
    cells = list(CELLS)
    cells[2] = v
    b5 = open(p3, encoding="utf-8").read()
    msg = raises(srclib.append_row, cells, path=p3, quiet=True)
    check("⑤ 第 3 格含%s ⇒ 报错（第 3 格点名）且文件不动" % k,
          (bool(msg) and k in msg and "第 3 格" in msg, open(p3, encoding="utf-8").read() == b5),
          (True, True))

# ---- ⑥ 首格：numbered 填"现有最大编号+1"，非 numbered 留 `| |`（历史形状） --
def drows(path):
    """锚点小节前面那张表的数据行（不含表头/分隔行，也不含后面《脚本状态》那张）。"""
    ls = srclib._lines(path)
    stop = [i for i, l in enumerate(ls) if l.startswith(srclib.HEADING)][0]
    return [l for l in ls[:stop] if srclib._is_row(l)
            and not l.startswith(srclib.HEADER_START) and l != SEP]


p6 = make(fixture(blank=True))
srclib.append_row(CELLS, path=p6, numbered=True, quiet=True)
srclib.append_row(CELLS, path=p6, quiet=True)
l6 = drows(p6)[-2:]                          # 最新的一行贴着表尾 ⇒ 倒数第二根是编号那行
check("⑥ numbered=True → 首格 33（表内最大 32 +1）", l6[0].startswith("| 33 | "), True)
check("⑥ numbered=False → 首格留空 `| |`（与脚本自动抓取那批旧行同形，不许突然有号）",
      l6[1].startswith("| | "), True)
check("⑥ 两种写法插完表都干净、行数 2+2=4", (srclib.check_rows(p6), srclib.count_rows(p6)), ([], 4))

# ---- ⑦ 逐字节同形：空格子只留一个空格，格与格之间正好一个 " | " -----------
l7 = [l for l in open(p6, encoding="utf-8").read().split("\n") if l.startswith("| | ")][0]
check("⑦ 未编号行 == `| | ` + 逐格 ` 内容 `（顶层竖线 11 根，与表头同）",
      (l7 == "| | " + " | ".join(str(c) for c in CELLS[1:]) + " |", l7.count("|"),
       srclib.head_pipes()), (True, 11, 11))

# ---- ⑧ dedup：全部命中才跳过；只命中一部分照常写 --------------------------
p8 = make(fixture(blank=True))
w8a = srclib.append_row(CELLS, path=p8, dedup="新数据集", quiet=True)
w8b = srclib.append_row(CELLS, path=p8, dedup="新数据集", quiet=True)
check("⑧ 同一 dedup 重跑 ⇒ 只写一次（同日重跑不重复登记）",
      (w8a, w8b, srclib.count_rows(p8)), (True, False, 3))
w8c = srclib.append_row(CELLS, path=p8, dedup=["新数据集", "不存在的东西"], quiet=True)
w8d = srclib.append_row(CELLS, path=p8, dedup=["新数据集", "2026-11-07 07:30"], quiet=True)
check("⑧ dedup 列表要**全部**命中才跳过（半个命中不算已登记）",
      (w8c, w8d, srclib.count_rows(p8)), (True, False, 4))

# ---- ⑨ 锚点小节被人改没了 ⇒ 不写、退 False（宁可少一行登记，不产坏表） ----
p9 = make(fixture(blank=True).replace(srclib.HEADING, "## 标题被人改了"))
b9 = open(p9, encoding="utf-8").read()
check("⑨ 找不到锚点小节 → 返回 False、不写、文件不动、并给出『表版式被人改过』这句",
      (srclib.append_row(CELLS, path=p9) , open(p9, encoding="utf-8").read() == b9), (False, True))

# ---- ⑩ 调用方直接递 int（行数、条数）不许 TypeError ----------------------
p10 = make(fixture(blank=True))
check("⑩ 单元格给 int（行数/条数这类）照样写成字符串",
      (raises(srclib.append_row, CELLS[:7] + [1234, "用途", "许可"], path=p10, quiet=True),
       srclib.count_rows(p10)), (None, 3))

# ---- ⑪–⑭ 读者认得四类缺陷（每类都是历史上真出现过的形状） ----------------
def mutate(fn):
    q = make(fixture(blank=True))
    txt = open(q, encoding="utf-8").read()      # 先读完再开 "w"：反过来会把文件截成空的
    with open(q, "w", encoding="utf-8") as f:
        f.write(fn(txt))
    return srclib.check_rows(q)


check("⑪ 粘行：两根行之间少了换行 ⇒ 22 竖线，报『粘行』",
      [b["kind"] for b in mutate(lambda t: t.replace("\n" + arow(32, "B"), arow(32, "B"), 1))],
      ["粘行"])
check("⑫ 短行：最后一格被漏掉（少 1 根竖线）⇒ 报『短行』并给出缺几列",
      (lambda b: (b[0]["kind"], b[0]["pipes"], b[0]["note"])) (mutate(
          lambda t: t.replace(arow(24, "A"), arow(24, "A").replace(" | 许可 |", " |", 1), 1))),
      ("短行", 10, "*少 1 列"))
check("⑬ 行尾缺竖线：最后一格会被读者当成不存在 ⇒ 单独报这一类（不再误报短行）",
      [b["kind"] for b in mutate(lambda t: t.replace(arow(32, "B"), arow(32, "B")[:-1], 1))],
      ["行尾缺竖线"])
check("⑭ 锚点小节前的空行数 ≠ 1 ⇒ 有人手工动过表尾（少一个、多一个都报）",
      sorted([b["kind"] for b in mutate(lambda t: t.replace("\n\n" + srclib.HEADING,
                                                            "\n" + srclib.HEADING, 1))] +
             [b["kind"] for b in mutate(lambda t: t.replace("\n\n" + srclib.HEADING,
                                                            "\n\n\n" + srclib.HEADING, 1))]),
      ["空行数", "空行数"])

# ---- ⑮ 只数锚点小节前面那张表；表头没了必须自认是瞎的 --------------------
check("⑮ 文件后面还有《脚本状态》那张表 ⇒ 只数这一张（4 行里 2 根数据行）",
      srclib.count_rows(make(fixture(blank=False))), 2)
check("⑮ 找不到表头 ⇒ 报『无表头』而不是静默通过",
      srclib.check_rows(make(fixture(blank=True).replace(HEADER, "| # | 别的表 |")))[0]["kind"],
      "无表头")

# ---- ⑯ --check 的返回码就是流水线与 CI 挂的那一条 -----------------------
ok16 = make(fixture(blank=True))
bad16 = make(fixture(blank=False))
srclib.append_row(CELLS, path=bad16, quiet=True)
txt16 = open(bad16, encoding="utf-8").read().replace(       # 把"补上的那个空行"删掉 ⇒ 复现带病表
    "\n\n" + srclib.HEADING, "\n" + srclib.HEADING, 1)
with open(bad16, "w", encoding="utf-8") as f16:
    f16.write(txt16)
_saved = srclib.SRCLOG
try:
    srclib.SRCLOG = ok16
    out_clean = io.StringIO()
    with contextlib.redirect_stdout(out_clean):
        rc_clean = srclib.main(["--check"])
    srclib.SRCLOG = bad16
    out_bad = io.StringIO()
    with contextlib.redirect_stdout(out_bad):
        rc_bad = srclib.main(["--check"])
finally:
    srclib.SRCLOG = _saved
cli = subprocess.run([sys.executable, os.path.join(HERE, "srclib.py"), "--check"],
                     capture_output=True, text=True)
# 两句打印都钉：门禁的"喊话"就是靠这句，改文案等于悄悄关掉报警器
check("⑯ main(--check)：干净退 0 并打印『列数全对』、有坏行退 1 并点名第几行哪一类",
      (rc_clean, "列数全对" in out_clean.getvalue(), rc_bad, "空行数" in out_bad.getvalue()),
      (0, True, 1, True))
check("⑯ 命令行走同一条路（`python3 scripts/srclib.py --check` 在现网那张表上退 0）",
      cli.returncode, 0)

# ---- ⑰ 四支 fetch 都接到了这个写入口，不再自己拼字符串 -------------------
src = {}
for f in ("fetch_yahoo.py", "fetch_cnbc.py", "fetch_eia_bulk.py", "fetch_news.py"):
    src[f] = open(os.path.join(HERE, f), encoding="utf-8").read()
check("⑰ 四支 fetch 都 import srclib 且调 srclib.append_row",
      [f for f in src if "import srclib" not in src[f] or "srclib.append_row" not in src[f]], [])
check("⑰ 四支 fetch 里再没有自己拼的 replace(marker…) 写法（那颗雷的原文）",
      [f for f in src if ".replace(marker" in src[f] or '"\\n## 外部价位的交叉核对"' in src[f]], [])
check("⑰ 四支 fetch 里再没有 SRCLOG 常量（路径与锚点只归 srclib 一家）",
      [f for f in src if "SRCLOG" in src[f]], [])

# ---- ⑱ 门禁确实挂在 daily_run.sh 上（表带病归档之前必须先看见） ----------
dr = open(os.path.join(HERE, "daily_run.sh"), encoding="utf-8").read()
check("⑱ daily_run.sh 挂了 `srclib.py --check` 这道门禁", "srclib.py --check" in dr, True)

# ---- ⑲ 现网那张表：只读体检 0 缺陷，且这份自检没碰它一个字节 -------------
n19 = srclib.count_rows(REAL)
digest = open(REAL, "rb").read()
check("⑲ 现网留痕表 %d 行、0 处坏行、锚点小节前正好一个空行" % n19,
      (srclib.check_rows(REAL), n19 >= 50), ([], True))
check("⑲ 跑完这份自检，现网文件一字节没变（所有写入都发生在临时目录）",
      open(REAL, "rb").read() == digest, True)

# ---- ⑳ 离线真跑一遍四支写入者：它们递给唯一写入口的必须是 10 格 ----------
seen = []
_orig = srclib.append_row


def _spy(cells, **kw):
    seen.append((cells, kw))
    return False


srclib.append_row = _spy
try:
    import fetch_yahoo  # noqa: E402
    import fetch_cnbc   # noqa: E402
    import fetch_eia_bulk  # noqa: E402
    import fetch_news   # noqa: E402
    feed = make(fixture(blank=True))          # 只借它当一个"能读的文件"做 sha256
    fetch_yahoo.append_source_log("BZ=F", feed, [["2026-11-07", 1, 2, 3, 98.32]], {}, "1y")
    fetch_cnbc.append_source_log([["2025-11-07", 1.0], ["2026-11-06", 2.0]])
    fetch_eia_bulk.append_log("Brent", "https://www.eia.gov/xls/a_ept_RWBxCY1_d_w.xlsx",
                              feed, 300, 1, ("2024-01-05", "2026-11-02"), "现货参照", "周频")
    fetch_news.append_source_log("2026-11-07", {"FT": {"status": "ok", "items": 5},
                                                "x": {"status": "fail", "items": 0}}, 72)
finally:
    srclib.append_row = _orig
calls = seen
check("⑳ 四支写入者各递一次、每次正好 10 格（历史上 CNBC 那支只递了 9 格）",
      (len(calls), sorted(len(c[0]) for c in calls)), (4, [10, 10, 10, 10]))
check("⑳ 四支递出的格子里没有一个含竖线或换行（写入口不必再抛）",
      [(i, str(c)[:20]) for i, (cells, _) in enumerate(calls)
       for c in cells if "|" in str(c) or "\n" in str(c)], [])
check("⑳ 只有 RSS 那一支要编号（人读的条目），另外三支保持 `| |`",
      [bool(kw.get("numbered")) for _, kw in calls], [False, False, False, True])
check("⑳ 四支都带了 dedup（同日重跑幂等，不靠写入口猜）",
      [bool(kw.get("dedup")) for _, kw in calls], [True, True, True, True])

for d in TMP_DIRS:
    shutil.rmtree(d, ignore_errors=True)
print("\n%s（%d 项失败）" % ("ALL PASS" if not fails else "FAIL", len(fails)))
for f in fails:
    print("  " + f)
sys.exit(1 if fails else 0)
