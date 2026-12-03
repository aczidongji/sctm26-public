#!/usr/bin/env python3
"""parse_ice_report.py：把 **ICE 官方《Futures Daily Market Report》布伦特结算单**（别人给的
`B_YYYY_MM_DD.pdf`/`.xlsx`）解析成结构化数据。

为什么需要它（10/11 反省）：我们此前所有价格都来自 Yahoo BZ=F 的 close——一个**代理**。
docs/03 §14.1 的口径冻结令卡的就是"结算价到底是哪个数"，而 Yahoo 会事后修订
（10/09 实测 104.43→104.72）。ICE 这张结算单的 `SETTLE/PRICE` 列才是**评分口径的权威源**，
且它同时给出**整条远期曲线**（Dec26…Mar39）与量能/持仓——这些是 Yahoo 免费通道拿不到的。
本脚本 = 把"别人每天弄给我们的这张纸"变成可回测、可校验锚点的数据。

定位（延续 docs/02 §M4 影子纪律）：**只入库、只校验，绝不改 daily.py 的任何提交数值**。
它产出的权威锚点先用来**对账**（Yahoo 代理 vs 官方结算，量化修订风险），
是否改用官方值做锚点属于"改数值"，需用户拍板 + 影子验证。

支持两种输入（ICE 同一份报告常同时发 PDF 与 XLSX）：
  · XLSX（首选，无歧义）：stdlib zipfile+XML 解析，按表头标签定位列。
  · PDF （兜底，已用 data/数据/B_2026_10_09.pdf 跑通）：zlib 解压内容流 + 坐标重建表格。

用法:
  python3 scripts/parse_ice_report.py data/数据/B_2026_10_09.pdf        # 解析并入库
  python3 scripts/parse_ice_report.py --dir data/数据                    # 批量解析目录下所有报告
  python3 scripts/parse_ice_report.py --selftest                         # 解析样例并打印核对
  python3 scripts/parse_ice_report.py --show                             # 打印已入库的近月表
输出:
  data/raw/ice/settle_long.csv   长表：date,contract,expiry,open,high,low,close,settle,
                                 change,total_volume,oi,oi_change,efp,efs,block,spread,source
  data/raw/ice/front.csv         每日主力：date,front_contract,front_settle,change,total_volume
  （curve/features 见 scripts/term_structure.py）
"""
import csv
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICE_DIR = os.path.join(ROOT, "data", "raw", "ice")
LONG = os.path.join(ICE_DIR, "settle_long.csv")
FRONT = os.path.join(ICE_DIR, "front.csv")
LONG_HEADER = ["date", "contract", "expiry", "open", "high", "low", "close", "settle",
               "change", "total_volume", "oi", "oi_change", "efp", "efs", "block", "spread",
               "source"]
MONTHS = {"Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6, "Jul": 7,
          "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12}
CONTRACT_RE = re.compile(r"^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)(\d{2})$")

# PDF 列 x 中心（从 ICE 模板 Dec26 数据行的右对齐数字 x 推得；同一模板每日不变）。
# 若哪天版式变了、--selftest 报大量 unassigned，就照此法重新取一次中心。
PDF_COLS = [("open", 193.8), ("high", 236.2), ("low", 277.3), ("close", 323.2),
            ("settle", 369.1), ("change", 421.0), ("total_volume", 480.1),
            ("oi", 540.0), ("oi_change", 566.0), ("efp", 607.0), ("efs", 636.5),
            ("block", 671.5), ("spread", 721.0)]
PDF_COL_TOL = 24.0


def expiry_of(code):
    m = CONTRACT_RE.match(code or "")
    if not m:
        return None
    return "%04d-%02d" % (2000 + int(m.group(2)), MONTHS[m.group(1)])


def _num(s):
    """'358,565'→358565；'' / '-' / 'N/A'→''；其余尽力转 float。"""
    if s is None:
        return ""
    t = str(s).strip().replace(",", "")
    if t in ("", "-", "N/A", "NA", "--"):
        return ""
    try:
        f = float(t)
        return int(f) if f == int(f) and abs(f) >= 1000 else f
    except ValueError:
        return ""


# ----------------------------------------------------------------------------- PDF
def _pdf_items(path):
    """解压内容流，按 (page, y, x, text) 返回文本片段（流内顺序=视觉顺序）。"""
    import zlib
    with open(path, "rb") as f:
        data = f.read()
    streams = re.findall(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S)

    def inf(s):
        try:
            return zlib.decompress(s)
        except Exception:
            return b""
    blob = b"\n".join(inf(s) for s in streams)
    unit = re.compile(rb"1 0 0 1 ([-\d.]+) ([-\d.]+) Tm\s*\(((?:\\.|[^\\()])*)\)\s*Tj")
    raw = []
    for m in unit.finditer(blob):
        x, y = float(m.group(1)), float(m.group(2))
        txt = m.group(3).decode("latin1").replace("\\(", "(").replace("\\)", ")")
        raw.append((x, y, txt))
    page = 0
    prev_y = None
    out = []
    for x, y, txt in raw:
        if prev_y is not None and y - prev_y > 100:   # y 向上跳 = 翻页
            page += 1
        prev_y = y
        out.append((page, y, x, txt))
    return out


def parse_pdf(path):
    items = _pdf_items(path)
    date = None
    for _, _, _, t in items:
        m = re.match(r"^(\d{2})-([A-Za-z]{3})-(\d{4})$", t.strip())
        if m:
            date = "%s-%02d-%s" % (m.group(3), MONTHS.get(m.group(2).title(), 0), m.group(1))
            break
    # 按 (page, y) 聚行
    rows = {}
    for page, y, x, t in items:
        rows.setdefault((page, round(y, 1)), []).append((x, t))
    recs, unassigned = [], []
    for (page, y), toks in sorted(rows.items(), key=lambda kv: (kv[0][0], -kv[0][1])):
        toks.sort()
        month = next((t for _, t in toks if CONTRACT_RE.match(t)), None)
        if not month:
            continue
        rec = {"contract": month, "expiry": expiry_of(month)}
        for x, t in toks:
            if CONTRACT_RE.match(t) or t == "B":
                continue
            val = _num(t)
            if val == "" and not re.match(r"^[\d,.\-]+$", t):
                continue
            best, bd = None, 1e9
            for name, cx in PDF_COLS:
                dd = abs(x - cx)
                if dd < bd:
                    best, bd = name, dd
            if best and bd <= PDF_COL_TOL:
                rec[best] = val
            else:
                unassigned.append((date, month, t, x))
        recs.append(rec)
    return date, recs, unassigned


# ----------------------------------------------------------------------------- XLSX
def _xlsx_grid(path):
    """stdlib 读 xlsx 首个 sheet → 二维字符串表（共享字符串 + 内联字符串）。"""
    from xml.etree import ElementTree as ET
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    z = zipfile.ZipFile(path)

    def _safe_read(name):
        # xlsx 的 XML 用数字共享串引用，正常不含 DTD/ENTITY；出现即视为可疑，拒绝解析（防实体膨胀/外部实体）。
        raw = z.read(name)
        head = raw[:4096].upper()
        if b"<!DOCTYPE" in head or b"<!ENTITY" in head:
            raise ValueError("xlsx 内 %s 含 DTD/ENTITY 声明，拒绝解析" % name)
        return raw
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        root = ET.fromstring(_safe_read("xl/sharedStrings.xml"))
        for si in root.findall(ns + "si"):
            shared.append("".join(t.text or "" for t in si.iter(ns + "t")))
    sheet_name = next((n for n in z.namelist()
                       if re.match(r"xl/worksheets/sheet\d+\.xml", n)), None)
    if not sheet_name:
        return []
    root = ET.fromstring(_safe_read(sheet_name))
    grid = []
    for row in root.iter(ns + "row"):
        cells = {}
        for c in row.findall(ns + "c"):
            ref = c.get("r") or ""
            col = re.match(r"([A-Z]+)", ref)
            ci = 0
            if col:
                for ch in col.group(1):
                    ci = ci * 26 + (ord(ch) - 64)
            t = c.get("t")
            v = c.find(ns + "v")
            isv = c.find(ns + "is")
            if t == "s" and v is not None:
                val = shared[int(v.text)]
            elif t == "inlineStr" and isv is not None:
                val = "".join(x.text or "" for x in isv.iter(ns + "t"))
            elif v is not None:
                val = v.text or ""
            else:
                val = ""
            cells[ci] = val.strip()
        if cells:
            width = max(cells)
            grid.append([cells.get(i, "") for i in range(width + 1)])
    return grid


def parse_xlsx(path):
    grid = _xlsx_grid(path)
    date = None
    for r in grid[:8]:
        for cell in r:
            m = re.search(r"(\d{1,2})-([A-Za-z]{3})-(\d{4})", str(cell))
            if m:
                date = "%s-%02d-%02d" % (m.group(3), MONTHS.get(m.group(2).title(), 0),
                                         int(m.group(1)))
    header_row, hmap = None, {}
    for r in grid[:12]:
        joined = [c.upper() for c in r]
        if any("CONTRACT" in c for c in joined) and any("PRICE" in c or "SETTLE" in c
                                                        for c in joined):
            header_row = r
            break
    if header_row is None:
        return date, [], [("xlsx 未找到表头行",)]
    LABELS = {"OPEN#": "open", "OPEN": "open", "HIGH": "high", "LOW": "low",
              "CLOSE#": "close", "CLOSE": "close", "PRICE": "settle", "SETTLE": "settle",
              "TOTAL VOLUME": "total_volume", "OI": "oi", "EFP": "efp", "EFS": "efs",
              "BLOCK VOLUME": "block", "SPREAD VOLUME": "spread"}
    for i, c in enumerate(header_row):
        cu = " ".join(str(c).upper().split())
        if cu == "CONTRACT" or cu == "MONTH" or cu == "CONTRACT MONTH":
            hmap[i] = "contract"
        elif cu in LABELS:
            hmap[i] = LABELS[cu]
    recs, unassigned = [], []
    for r in grid[(grid.index(header_row) + 1):]:
        month = next((str(x) for i, x in enumerate(r)
                      if hmap.get(i) == "contract" and CONTRACT_RE.match(str(x))), None)
        if not month:
            continue
        rec = {"contract": month, "expiry": expiry_of(month)}
        for i, cell in enumerate(r):
            key = hmap.get(i)
            if key and key != "contract":
                rec[key] = _num(cell)
        recs.append(rec)
    return date, recs, unassigned


# ----------------------------------------------------------------------------- 入库
def parse_any(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        return parse_pdf(path)
    if ext in (".xlsx", ".xlsm"):
        return parse_xlsx(path)
    raise ValueError("不支持的格式：%s（仅 .pdf/.xlsx）" % path)


def _read_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def _write_csv(path, header, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=header)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in header})


def ingest(path, quiet=False):
    date, recs, unassigned = parse_any(path)
    if not date:
        print("!! 未能从 %s 解析出报告日期" % os.path.basename(path))
        return 0
    src = os.path.basename(path)
    existing = {r["contract"]: i for i, r in enumerate(_read_csv(LONG)) if r["date"] == date}
    allrows = _read_csv(LONG)
    newn = 0
    for rec in recs:
        base = {"date": date, "contract": rec["contract"], "expiry": rec["expiry"],
                "source": src}
        for k in LONG_HEADER[3:-1]:
            base[k] = rec.get(k, "")
        if rec["contract"] in existing:
            i = existing[rec["contract"]]
            allrows[i] = base
        else:
            allrows.append(base)
            existing[rec["contract"]] = len(allrows) - 1
            newn += 1
    allrows.sort(key=lambda r: (r["date"], r["expiry"] or "9999-99"))
    _write_csv(LONG, LONG_HEADER, allrows)
    rebuild_front()
    if not quiet:
        print("解析 %s → 报告日 %s，%d 个合约（新增 %d）；已写 %s"
              % (src, date, len(recs), newn, os.path.relpath(LONG, ROOT)))
        if unassigned:
            print("   ⚠ %d 个数值未能归列（版式可能变了）：%s"
                  % (len(unassigned), unassigned[:5]))
    return len(recs)


def rebuild_front():
    """主力 = 该日已结算合约中到期最早、且 total_volume>0 的那根（连续合约近似）。"""
    rows = _read_csv(LONG)
    by_date = {}
    for r in rows:
        try:
            vol = float(r.get("total_volume") or 0)
        except ValueError:
            vol = 0
        if not r.get("settle"):
            continue
        cand = (r["expiry"] or "9999-99", -vol, r["contract"], r)
        cur = by_date.get(r["date"])
        if cur is None or (cand[0], cand[1]) < (cur[0], cur[1]):
            by_date[r["date"]] = cand
    out = []
    for date in sorted(by_date):
        _, _, _, r = by_date[date]
        out.append({"date": date, "front_contract": r["contract"],
                    "front_settle": r["settle"], "change": r.get("change", ""),
                    "total_volume": r.get("total_volume", "")})
    _write_csv(FRONT, ["date", "front_contract", "front_settle", "change", "total_volume"], out)
    return out


def show():
    rows = _read_csv(LONG)
    dates = sorted({r["date"] for r in rows})
    if not dates:
        print("（ice 库为空，先跑 parse_ice_report.py <报告文件>）")
        return
    d = dates[-1]
    print("=== ICE 结算单入库：库内 %d 天 %s..%s；显示最新 %s ==="
          % (len(dates), dates[0], dates[-1], d))
    print("%-6s %-7s %8s %8s %8s %8s %8s %7s %10s"
          % ("合约", "到期", "开", "高", "低", "收", "结算", "涨跌", "总量"))
    for r in [x for x in rows if x["date"] == d][:12]:
        print("%-6s %-7s %8s %8s %8s %8s %8s %7s %10s"
              % (r["contract"], r["expiry"], r.get("open", ""), r.get("high", ""),
                 r.get("low", ""), r.get("close", ""), r.get("settle", ""),
                 r.get("change", ""), r.get("total_volume", "")))


def selftest():
    sample = os.path.join(ROOT, "data", "数据", "B_2026_10_09.pdf")
    if not os.path.exists(sample):
        print("找不到样例 %s" % sample)
        return
    date, recs, unassigned = parse_pdf(sample)
    print("样例解析：报告日 %s，%d 个合约，未归列 %d" % (date, len(recs), len(unassigned)))
    byc = {r["contract"]: r for r in recs}
    checks = [("Dec26", "settle", 104.72), ("Jan27", "settle", 101.25),
              ("Feb27", "settle", 98.52), ("Dec26", "open", 103.87),
              ("Dec26", "close", 104.54), ("Dec26", "change", 0.44),
              ("Dec26", "total_volume", 358565), ("Dec26", "block", 14134),
              ("Dec26", "spread", 148422)]
    ok = True
    for c, field, want in checks:
        got = byc.get(c, {}).get(field)
        flag = "OK " if (got == want or str(got) == str(want)) else "!! "
        if flag == "!! ":
            ok = False
        print("   %s %-6s %-13s = %s (期望 %s)" % (flag, c, field, got, want))
    print("自检 %s" % ("通过 ✅" if ok else "有偏差 ❌"))


def main(argv):
    if "--selftest" in argv:
        selftest()
        return
    if "--show" in argv:
        show()
        return
    if "--dir" in argv:
        d = argv[argv.index("--dir") + 1]
        n = 0
        for fn in sorted(os.listdir(d)):
            if os.path.splitext(fn)[1].lower() in (".pdf", ".xlsx", ".xlsm"):
                try:
                    ingest(os.path.join(d, fn), quiet=(n > 0))
                    n += 1
                except Exception as e:
                    print("!! 跳过 %s：%s" % (fn, str(e)[:120]))
        print("共处理 %d 个报告文件" % n)
        return
    files = [a for a in argv if not a.startswith("--")]
    if not files:
        print(__doc__)
        return
    for p in files:
        ingest(p)


if __name__ == "__main__":
    main(sys.argv[1:])
