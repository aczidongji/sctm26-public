#!/usr/bin/env python3
"""2026 四川统计建模竞赛 · EIA dnav 官方数据入库（免 API key 通道）。

背景(2026-10-02 实测): 本机代理下 www.eia.gov / ir.eia.gov 可达, EIA Petroleum
Today 的 dnav 页面直接挂出官方 .xls 时间序列全量历史 —— 周度库存 41 个序列
(1982-08-20 → 2026-09-25)、Brent/WTI 日现货(1986 → 2026-09-29)。
docs/03 §10 的"EIA 周度库存 ⏳ 需注册免费 API key"这一项由本脚本解决;
API key 的剩余价值只是"按周自动增量 + PIT 发布时刻可证"。

合规: 只请求 EIA 公开发布的静态页面/静态文件; 单文件单请求; 请求间 sleep >=3s;
不绕过任何访问控制(403/404 即跳过, 不重试硬打)。下载记录 sha256[:16] 并登记台账。
.xls -> CSV 由本机 LibreOffice headless 完成, 不经过网络。

用法: python3 scripts/fetch_eia_bulk.py [--only spot_daily weekly_stocks ...]
输出: data/raw/eia_official_spot_daily.csv 等(Date x 官方序列号宽表)
      + data/source_log.md 追加登记行
"""
import csv
import datetime as dt
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
import srclib  # noqa: E402  # 11/07（§85）：留痕表**唯一的写入口与读者**；本文件原来自己 replace ⇒ 四份复制粘贴里三份带同一颗粘行 bug
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

TARGETS = [
    ("spot_daily", "https://www.eia.gov/dnav/pet/pet_pri_spt_s1_d.htm",
     "eia_official_spot_daily.csv", "日度(收盘后评估)",
     "官方 Brent/WTI 日现货; F6 镜像质量核对 + 期现基差"),
    ("weekly_stocks", "https://www.eia.gov/dnav/pet/pet_stoc_wstk_dcu_nus_w.htm",
     "eia_wpsr_weekly_stocks.csv", "周度(WPSR, 周五截止)",
     "WPSR 周度库存面板(原油/SPR/汽/柴/喷/丙烷/乙醇), 基本面特征族主数据"),
    ("weekly_refinery", "https://www.eia.gov/dnav/pet/pet_pnp_wprodb_s1_w.htm",
     "eia_wpsr_weekly_refinery.csv", "周度(WPSR, 周五截止)",
     "周度炼厂产量(按 PADD/产品), 开工率冲击"),
    ("weekly_imports", "https://www.eia.gov/dnav/pet/pet_move_wimpc_s1_w.htm",
     "eia_wpsr_weekly_imports.csv", "周度(WPSR, 周五截止)",
     "周度原油进口(按 PADD), 供给端冲击识别"),
]

EN_MONTH = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
            "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}
NUM = re.compile(r"^-?[\d,]+(\.\d+)?([eE][-+]?\d+)?$")


def log(*a):
    print(*a, flush=True)


def norm_date(s):
    """dnav 日期单元格; LibreOffice 按本机 locale 输出 '8月 20, 1982' 或 'Aug 20, 1982'。"""
    s = s.strip().strip('"').strip()
    m = re.match(r"^(\d{1,2})月\s*(\d{1,2}),\s*(\d{4})$", s)
    if m:
        return "%04d-%02d-%02d" % (int(m.group(3)), int(m.group(1)), int(m.group(2)))
    m = re.match(r"^([A-Za-z]{3,9})\.?\s*(\d{1,2}),\s*(\d{4})$", s)
    if m:
        mo = EN_MONTH.get(m.group(1)[:3].lower())
        if mo:
            return "%04d-%02d-%02d" % (int(m.group(3)), mo, int(m.group(2)))
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", s)
    if m:
        return "%04d-%02d-%02d" % (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return None


def fetch_page(url):
    """返回 (页面文本, 最终落点 URL)。urllib 自动跟 301/302 ⇒ 落点就是"这条路怎么死的"的唯一
    凭据（11/05 实测：`pet_pri_spt_s1_d.htm` 301 到 `/petroleum/prices/table.php?...`，新页是
    JS 渲染、页面里根本没有 `.xls` 批量链接了）。旧实现把落点丢掉 ⇒ 日志只能说"可能改版"，
    等于每天报一个无法行动的错。"""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=45) as r:
        return r.read().decode("utf-8", "ignore"), r.geturl()


def tail_date(path):
    """宽表 CSV 里最后一个日期（第一列）。读不到 ⇒ None，由调用方如实写"文件不存在"。"""
    if not os.path.exists(path):
        return None
    try:
        for line in reversed(open(path).read().strip().splitlines()):
            m = re.match(r"^(\d{4}-\d\d-\d\d)", line)
            if m:
                return m.group(1)
    except Exception:
        return None
    return None


def xls_link(html):
    m = re.search(r'href="[^"]*?/xls/([A-Za-z0-9_.-]+\.xls)"', html)
    if not m:
        return None
    return "https://www.eia.gov/dnav/pet/xls/" + m.group(1), m.group(1)


def convert(xls_path, outdir):
    filt = ("csv:Text - txt - csv (StarCalc):"
            "44,34,76,1,,0,false,true,true,false,false,-1")
    subprocess.run(["soffice", "--headless",
                    f"-env:UserInstallation=file://{outdir}/lo",
                    "--convert-to", filt, "--outdir", outdir, xls_path],
                   check=True, capture_output=True, timeout=900)


def parse_sheet(path):
    """返回 (keys, {date: {key: value}}); 结构: Sourcekey 行 / Date+说明行 / 数据行。"""
    with open(path, newline="", encoding="utf-8", errors="ignore") as f:
        rows = list(csv.reader(f))
    for i, r in enumerate(rows):
        if not r or r[0].strip().strip('"') != "Sourcekey":
            continue
        keys = [c.strip().strip('"') for c in r[1:]]
        if not keys:
            return None
        out = {}
        for d_row in rows[i + 2:]:
            if len(d_row) < 2:
                continue
            d = norm_date(d_row[0])
            if d is None:
                continue
            vals = {}
            for k, v in zip(keys, d_row[1:]):
                v = v.strip().strip('"').replace(",", "")
                if k and v and NUM.match(v):
                    vals[k] = v
            if vals:
                out[d] = vals
        return keys, out
    return None


def best_sheet(tmpdir, base):
    """工作簿可能有多张 Data 表; 取数值单元格最多的一张。"""
    best = None
    for fn in sorted(os.listdir(tmpdir)):
        if not (fn.startswith(base[:-4] + "-Data") and fn.endswith(".csv")):
            continue
        p = parse_sheet(os.path.join(tmpdir, fn))
        if not p:
            continue
        keys, out = p
        score = sum(len(v) for v in out.values())
        if best is None or score > best[0]:
            best = (score, keys, out, fn)
    return best


def write_wide(keys, out, path):
    ks = [k for k in keys if k]
    ks = [k for k in ks if any(k in v for v in out.values())]
    if not ks:
        return None
    dates = sorted(out)
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Date"] + ks)
        for d in dates:
            w.writerow([d] + [out[d].get(k, "") for k in ks])
    return len(dates), ks


def append_log(name, xls_url, csv_path, nrows, ncol, span, purpose, freq):
    with open(csv_path, "rb") as f:
        h = hashlib.sha256(f.read()).hexdigest()[:16]
    # 11/07（docs/03 §85）：改走唯一写入口。原来这里 `txt.replace("\n## 外部价位的交叉核对",
    # row + marker, 1)` 与另两支复制粘贴的写法共用同一颗**粘行** bug。
    written = srclib.append_row(
        ["", "%s（EIA dnav 官方序列, 免 key）" % name, "US EIA Petroleum Today",
         "`%s`" % xls_url,
         time.strftime("%Y-%m-%d %H:%M", time.gmtime()),
         "`Date` + %d 个官方序列号(表头即 seriesID)" % ncol,
         "%s → %s" % (span[0], span[1]),
         nrows,
         purpose,
         "EIA 公开数据; soffice 离线转 CSV, sha256[:16]=%s; 频率: %s" % (h, freq)],
        dedup=xls_url.rsplit("/", 1)[-1],
        quiet=True)
    if written:
        log("  → source_log.md 登记 %s" % name)


def main():
    only = None
    if "--only" in sys.argv:
        i = sys.argv.index("--only")
        only = {x for x in sys.argv[i + 1:] if not x.startswith("-")}
    os.makedirs(RAW, exist_ok=True)
    tmp = f"/tmp/eia_bulk_{os.getpid()}"
    ok = 0
    done = set()
    for i, (name, page_url, out_name, freq, purpose) in enumerate(TARGETS):
        if only and name not in only:
            continue
        if i:
            time.sleep(5)
        log(f"\n[{name}] {page_url}")
        try:
            page_html, landed = fetch_page(page_url)
            link = xls_link(page_html)
        except Exception as e:
            log(f"  页面抓取失败: {e}")
            continue
        if not link:
            log(f"  !! 页面里已不挂 ./xls/*.xls 批量文件（请求落在 {landed}）"
                f"⇒ 官方把这张表改成 JS 渲染，bulk 这条路已断，重试取不回数据")
            continue
        xls_url, base = link
        time.sleep(3)
        xp = os.path.join(RAW, base)
        # urllib 读大 .xls 会被代理截断(IncompleteRead, 实测), curl 同 URL 单次可完整拿到
        r = subprocess.run(["curl", "-sSL", "--max-time", "120",
                            "-A", UA, "-o", xp, "-w", "%{http_code} %{size_download}",
                            xls_url], capture_output=True, text=True, timeout=150)
        if r.returncode != 0 or not os.path.exists(xp) or os.path.getsize(xp) < 4096:
            log(f"  下载 {base} 失败: {r.stdout} {r.stderr[:120]}")
            continue
        blob = open(xp, "rb").read()
        log(f"  下载 {base}  {len(blob):,} B  [{r.stdout}]  "
            f"sha256={hashlib.sha256(blob).hexdigest()[:16]}")
        sub = os.path.join(tmp, name)
        os.makedirs(sub, exist_ok=True)
        try:
            convert(xp, sub)
        except Exception as e:
            log(f"  soffice 转换失败: {e}")
            continue
        best = best_sheet(sub, base)
        if not best:
            log("  未解析到 Data 工作表")
            continue
        _, keys, out, fn = best
        w = write_wide(keys, out, os.path.join(RAW, out_name))
        if not w:
            log("  规整后无有效数值")
            continue
        nrows, ks = w
        dates = sorted(out)
        log(f"  → data/raw/{out_name}  {nrows} 行 x {len(ks)} 序列  "
            f"{dates[0]} → {dates[-1]}  ({fn})")
        append_log(name, xls_url, os.path.join(RAW, out_name),
                   nrows, len(ks), (dates[0], dates[-1]), purpose, freq)
        ok += 1
        done.add(name)
    shutil.rmtree(tmp, ignore_errors=True)
    log(f"\n完成: {ok} 个数据集入库")
    dead = [t for t in TARGETS if (not only or t[0] in only) and t[0] not in done]
    if dead:
        # 报"多久没更新"而不是只报"这次失败"：读这些文件的是护栏，护栏不知道自己断了才是最坏的
        log("!! 下面这些数据本次**一字节没更新**，谁在读它们就得知道那条保护是不是空转：")
        for _name, _url, out_name, _freq, purpose in dead:
            last = tail_date(os.path.join(RAW, out_name))
            days = ((dt.date.today() - dt.date.fromisoformat(last)).days if last else None)
            log("   %-38s 止于 %s%s ⇒ %s" % (
                out_name, last or "（文件不存在）",
                ("、落后 %d 天" % days) if days is not None else "", purpose))
        if any(t[0] == "spot_daily" for t in dead):
            log("   ↳ 现货日序列过期 ⇒ `anchor.cash_gap_check`（期现收益差越 6pp ⇒ cap×0.5）"
                "这条护栏现在**没有输入**，是断的，不是「跑过且通过」")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
