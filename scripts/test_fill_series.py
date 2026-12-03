#!/usr/bin/env python3
"""`fill_series_from_ice.py` 的回归自检（纯离线、不打网络、不写 data/）。

为什么要有：这个脚本是"研究主序列能不能拿到那一天"的**唯一写入口**，而它写的 CSV 会被
`fetch_yahoo` 每天整文件重写。它一旦允许覆盖已有行、或把 close 列当成 settle 列，坏数就静悄悄
流进动量信号（今天实测：补没补那根，s 差 0.337）。改这个脚本必须先跑这个。

九条钉的是：
  ① 缺洞 + 有官方日报 ⇒ 补得出来            ② Close 取官方 **settle** 不是 close（两列差 0.67）
  ③ 已有行绝对不许覆盖                      ④ 幂等：再跑补 0 根、一个字节不动、升序无重复
  ⑤ 换月日按 §4.10 挑合约（10/30 前 Dec26）  ⑥ 没日报 covering 的洞 ⇒ 不补、喊人、文件不改
  ⑦ 窗外历史缺口只登记不喊（1783 噪声这一族） ⑧ 有 PDF 没入库 ⇒ 给出 parse_ice_report 命令
  ⑨ --check 一个字节都不写
外加三条钉接线的：⑩ 「补 0 根」这句是 `daily_run.sh:109` 事后核对的 grep 判据；
⑪ `--machine` 的字段与取值是 `daily.py:_ice_fill()` 的接口（改格式=补洞静默失效）；
⑫ 证据源过期时检测必须自认是瞎的；⑬ `daily.py` 里补洞必须排在读序列之前、抓取重写之后再补一次
（`daily.py` 内部会 `open(path,"w")` 整文件重写主序列，只在它前面补一次是不够的）。

用法: python3 scripts/test_fill_series.py     # 全过打印 ALL PASS，否则非零退出
"""
import contextlib
import csv
import hashlib
import io
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fill_series_from_ice as F  # noqa: E402

HDR = ["Date", "Open", "High", "Low", "Close"]
ICE_HDR = ["date", "contract", "expiry", "open", "high", "low", "close", "settle", "change",
           "total_volume", "oi", "oi_change", "efp", "efs", "block", "spread", "source"]
fails = []


def check(name, got, want):
    if got != want:
        fails.append("%s：%r != %r" % (name, got, want))
        print("  ✗ %s → %r" % (name, got))
        return False
    print("  ✓ %s" % name)
    return True


def ice_row(d, contract, o, h, l, close, settle, src="B_test.pdf"):
    return [d, contract, "2027-01", o, h, l, close, settle, "0", "1", "", "",
            "0.0", "0.0", "0", "0", src]


def md5(p):
    return hashlib.md5(open(p, "rb").read()).hexdigest()


def run(tmp, series_rows, ice_rows, wti_rows, cut, check_only=False, pdfs=(), machine=False):
    """跑一次脚本，全程只碰 tmp。返回 (退出码, 打印, 序列行, 写前 md5, 写后 md5)。"""
    sp, ip, wp, dird = (os.path.join(tmp, x) for x in ("series.csv", "settle_long.csv",
                                                       "wti.csv", "pdf"))
    os.makedirs(dird, exist_ok=True)
    for name in pdfs:
        open(os.path.join(dird, name), "w").close()
    for path, hdr, body in ((sp, HDR, series_rows), (ip, ICE_HDR, ice_rows), (wp, HDR, wti_rows)):
        with open(path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(hdr)
            w.writerows(body)
    before = md5(sp)
    argv = ["--series", sp, "--settle-long", ip, "--wti", wp, "--ice-dir", dird, "--cut", cut]
    if check_only:
        argv.append("--check")
    if machine:
        argv.append("--machine")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = F.main(argv)
    with open(sp, newline="") as f:
        rows = list(csv.reader(f))[1:]
    return rc, buf.getvalue(), rows, before, md5(sp)


D1, D2, D3 = "2026-11-02", "2026-11-03", "2026-11-04"
# 11/03 用真实两列值：官方 close 104.27 / settle 103.60 ⇒ 差 0.67，取错列必然被抓
ICE = [ice_row(D1, "Jan27", "111.69", "112.41", "103.28", "104.77", "104.77"),
       ice_row(D2, "Jan27", "104.45", "107.24", "100.80", "104.27", "103.60"),
       ice_row(D3, "Jan27", "104.23", "104.96", "93.22", "94.62", "94.62")]
BASE = [["2026-11-01", "1", "1", "1", "1"], [D1, "111.69", "112.41", "103.28", "104.77"]]
# 窗内证据：绝大多数 item 不测"瞎"，所以默认给一份覆盖到窗口内的 WTI 日期（都落在 have/official 里）
WTI_OK = [[D1, "", "", "", "1"], [D2, "", "", "", "1"]]

with tempfile.TemporaryDirectory() as tmp:
    # ---- ① 缺洞 + 有官方日报 ----
    rc, out, rows, _b, _a = run(tmp, BASE, ICE, WTI_OK, cut=D3)
    check("① 缺两天日报 ⇒ 补 2 根、rc=0、打印标了合约与来源",
          (len(rows) - len(BASE), rc, "[写入] 补 2026-11-04" in out, "合约=Jan27" in out),
          (2, 0, True, True))
    d2 = [r for r in rows if r[0] == D2][0]
    check("② Close 取官方 settle 103.60（**不是** close 104.27）", d2[4], "103.6")
    check("② 打印必须明说两列不同", "close 104.27 ≠ settle" in out, True)
    check("② O/H/L 照官方整行搬", d2[1:4], ["104.45", "107.24", "100.80"])

    # ---- ③ 已有行不许覆盖 ----
    keep = BASE + [[D2, "104.51", "107.21", "100.8", "103.55"], [D3, "1", "1", "1", "94.62"]]
    rc, out, rows, b, a = run(tmp, keep, ICE, WTI_OK, cut=D3)
    check("③ 序列里已有的日子 ⇒ 补 0 根、文件没动", (len(rows), rc, b == a), (4, 0, True))
    check("③ 与官方差 0.05 的旧值原样留着（103.55 不许被 103.60 顶掉）",
          [r for r in rows if r[0] == D2][0][4], "103.55")

    # ---- ④ 幂等 + 排序 ----
    rc, out, rows2, b, a = run(tmp, rows, ICE, WTI_OK, cut=D3)
    check("④ 再跑一次 ⇒ 补 0 根、写前后 md5 相同", (rc, "补 0 根" in out, b == a), (0, True, True))
    check("④ 补完必须升序且日期不重复",
          (rows == sorted(rows, key=lambda r: r[0]), len({r[0] for r in rows}) == len(rows)),
          (True, True))

    # ---- ⑤ 换月按 §4.10 ----
    R1, R2 = "2026-10-29", "2026-10-30"
    roll_ice = [ice_row(R1, "Dec26", "1", "1", "1", "1", "114.88"),
                ice_row(R1, "Jan27", "1", "1", "1", "1", "110.80"),
                ice_row(R2, "Dec26", "1", "1", "1", "1", "117.64"),
                ice_row(R2, "Jan27", "1", "1", "1", "1", "113.43")]
    rc, out, rows, _b, _a = run(tmp, [["2026-10-28", "1", "1", "1", "1"]], roll_ice, WTI_OK, cut=R2)
    got = {r[0]: r[4] for r in rows}
    check("⑤ 10/29 取 Dec26 114.88（不是同日 Jan27 的 110.80）", got.get(R1), "114.88")
    check("⑤ 10/30 仍取 Dec26 117.64（Jan27 是 11/02 那张卡才切）", got.get(R2), "117.64")

    # ---- ⑥ 洞没日报覆盖 ⇒ 不补、喊人、文件不动 ----
    before = [["2026-11-02", "1", "1", "1", "1"], ["2026-11-03", "1", "1", "1", "1"]]
    rc, out, rows, b, a = run(tmp, before, [], [[D3, "", "", "", "94.62"]], cut=D3)
    check("⑥ WTI 有、序列没有、日报没覆盖 ⇒ 补 0 根 + !! + rc=2",
          (len(rows), rc, "!! 疑似缺 bar 1 个" in out), (2, 2, True))
    check("⑥ 喊人归喊人，一个字节都不许改（宁可空着也不拿别的源凑）", b == a, True)

    # ---- ⑦ 窗外历史缺口只登记不喊 ----
    rc, out, rows, b, a = run(tmp, before, [], WTI_OK + [["2007-08-01", "", "", "", "1"]], cut=D3)
    check("⑦ 早于窗口的缺口 ⇒ 打 ℹ 不打 !!、rc=0（否则 1783 个噪声埋掉真报警）",
          (rc, "!! 疑似缺 bar" in out, "窗外历史缺口 1 个" in out), (0, False, True))

    # ---- ⑧ 有 PDF 没入库 ----
    rc, out, rows, b, a = run(tmp, before, [], WTI_OK, cut=D3, pdfs=("B_2026_11_04.pdf",))
    check("⑧ 日报在目录里但没进 settle_long ⇒ 喊出来并给现成命令",
          (rc, "还没入库" in out, "parse_ice_report.py data/数据/B_2026_11_04.pdf" in out),
          (0, True, True))

    # ---- ⑨ --check ----
    rc, out, rows, b, a = run(tmp, BASE, ICE, WTI_OK, cut=D3, check_only=True)
    check("⑨ --check 打印[检查]、该补几根说清楚、但文件一字节不动",
          (len(rows), rc, "[检查] 补 2026-11-03" in out, b == a), (2, 0, True, True))

    # ---- ⑩ 「补 0 根」这句是 daily_run.sh 事后核对的 grep 判据 ⇒ 改文案必须红 ----
    full = BASE + [[D2, "1", "1", "1", "1"], [D3, "1", "1", "1", "1"]]
    rc, out, rows, b, a = run(tmp, full, ICE, WTI_OK, cut=D3, check_only=True)
    check("⑩ 序列齐时必打印『补 0 根』（daily_run.sh:109 的事后核对靠 grep 这句，改文案=静默失效）",
          ("补 0 根" in out, rc), (True, 0))

    # ---- ⑪ --machine 是 daily.py 的接线接口 ⇒ 字段与取值都得钉住 ----
    rc, out, rows, b, a = run(tmp, BASE, ICE, WTI_OK, cut=D3, machine=True)
    kv = dict(p.split("=", 1) for p in out.strip().split())
    check("⑪ --machine 取值对（补 2 根、真写了盘、不瞎、无疑似洞、rc=0）",
          (rc, kv.get("FILLED"), kv.get("WROTE"), kv.get("BLIND"), kv.get("SUSPECTS")),
          (0, "2", "1", "0", "0"))
    check("⑪ --machine 不许夹带人话（daily 按空格切 kv，混进 prose 就解析歪）",
          all("=" in p for p in out.strip().split()), True)

    # ---- ⑫ 证据源过期 ⇒ 检测必须自己承认是瞎的（"疑似洞 0 个"不等于干净）----
    rc, out, rows, b, a = run(tmp, BASE, [], [["2007-08-01", "", "", "", "1"]], cut=D3, machine=True)
    kv = dict(p.split("=", 1) for p in out.strip().split())
    check("⑫ WTI 证据止于 2007（连窗口起点都没覆盖）⇒ BLIND=1 且 rc=2，不许当通过",
          (kv.get("BLIND"), kv.get("SUSPECTS"), rc), ("1", "0", 2))

    # ---- ⑬ daily.py 的接线形状：补在"读序列"之前、在"抓取重写"之后再补一次 ----
    src = open(os.path.join(os.path.dirname(F.__file__), "daily.py"), encoding="utf-8").read()
    i0 = src.index("def refresh_local_series")
    rbody = src[i0:src.index("\ndef ", i0 + 10)]
    check("⑬ _ice_fill() 第一次调用在 anchor.local_series() 之前（顺序决定信号吃不吃得到那根）",
          rbody.index("ice = _ice_fill()") < rbody.index("fut_local, _ = anchor.local_series()"), True)
    check("⑬ 抓取之后还有第二次 _ice_fill()（fetch_yahoo 是 open(w) 整文件重写）",
          rbody.count("_ice_fill()") >= 2, True)
    check("⑬ live() 把留痕/告警经由 merge_notes 进 note，而不是自己拼字符串",
          "note = merge_notes(note, refresh_notes)" in src, True)

    # ---- ⑮ merge_notes：这段只在"序列有洞"那天跑到，埋在网络路径里就等于没人测过 ----
    import daily as _d
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        n0 = _d.merge_notes("锚点：1", [])
        n1 = _d.merge_notes("锚点：1", ["官方补洞：主序列缺 1 根", "!! 疑似缺 bar 2 个"])
    check("⑮ 空列表 ⇒ note 原样（没洞时卡面不多字）", n0, "锚点：1")
    check("⑮ 非空 ⇒ 两条都进卡面 note 且顺序稳定（台账里要 grep 得到）",
          n1, "锚点：1 | 官方补洞：主序列缺 1 根 | !! 疑似缺 bar 2 个")
    check("⑮ 逐条打印、不许把补洞留痕并进「!! 信号新鲜度告警」那一句里",
          buf.getvalue().splitlines(), ["官方补洞：主序列缺 1 根", "!! 疑似缺 bar 2 个"])
    check("⑮ None 也不能砸（refresh 老契约返回过 None）", _d.merge_notes("锚点：1", None), "锚点：1")

print("\n%s（%d 项失败）" % ("ALL PASS" if not fails else "FAIL", len(fails)))
for f in fails:
    print("  " + f)
sys.exit(1 if fails else 0)
