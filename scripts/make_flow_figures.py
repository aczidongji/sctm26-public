#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_flow_figures.py：论文风「全流程」图组 —— SVG 源 + Chrome 无头渲染 PNG。

为什么是 SVG 而不是 matplotlib（本仓 40 张图的默认选择）：这组图画的是**结构**
（赛季时间线、每日闭环、三层架构、评分回路），不是数据坐标。SVG 的 text-anchor、
渐变、投影、椭圆弧、旋转文字就是为这种图准备的；源文件是纯文本，改一个字不用
重排坐标，diff 也看得动。

渲染链（2026-11-07 实测）：google-chrome --headless=new --screenshot。
PNG 按 device-scale-factor=2 出图（2400×H → 4800×2H px），放进 Word 远超 300 dpi。

版式语言（v3）：用户两轮反馈「太单调」→「框太多、不精简」，据此定稿：
  - **不用文字+方框**：所有流程节点是圆点/流线/色带，方框只出现在报头铭牌
  - 报头：全幅深蓝 + 右侧数据铭牌 + 淡环纹装饰
  - ① 赛季：无边框渐变阶段带 + 技术制图式尺寸标注线（20 记分日跨度）
  - ② 每日：椭圆环形闭环，蓝/红半透明弧带 = 电子盘窗口/禁区，节点圆点 +
    径向引线标签，中央计时章；无一个方框
  - ③ 系统：三条无边框色带（HARNESS/LOOP/GRAPH），带上圆点流线，
    带间右侧「调用/驱动」短箭头；Loop 收敛到 8 个关键节点（共 12 步）
  - ④ 评分：一条渐变箭头缎带 + 5 个编号检查点 + 贝塞尔回线 + 「0 通过」大字
  - 配色沿用报告 40 张图同一套（make_figures.py 注明过 dataviz CVD 校验）

用法：
  python3 scripts/make_flow_figures.py            # 全部
  python3 scripts/make_flow_figures.py overview   # 只出指定图

产物（源 → 图）：
  docs/报告/figures/src/flow_overview.svg → docs/报告/figures/flow_overview.png
"""
import math
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(ROOT, "docs", "报告", "figures", "src")
FIG_DIR = os.path.join(ROOT, "docs", "报告", "figures")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import academic_blue_theme as AB  # noqa: E402

FONT = "Liberation Sans, Noto Sans CJK SC, STIXGeneral"

# Academic Blue 单色系：语义靠明度、线型和空间关系区分。
INK = AB.NAVY
NAVY = AB.NAVY
NAVY2 = AB.BLUE
WHITE = AB.WHITE
TEAL = AB.BLUE
AMBER = AB.MEDIUM
BLUE = AB.BLUE
SOFT = AB.SOFT
MEDIUM = AB.MEDIUM
ORANGE = AB.NAVY
GREEN = AB.MEDIUM
GRAY = AB.GRAY
MUTED = AB.GRAY
RULE = AB.GRID
SAND = AB.LIGHT
PALE = AB.LIGHT
BLUE_L = AB.LIGHT
AMBER_L = AB.LIGHT
ORANGE_L = AB.LIGHT
HEAD_SUB = AB.PALE
DOT_LINE = AB.SOFT


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def tw(s, fs):
    """估宽：CJK/全角 1.0em，拉丁 0.55em。只用于排版估算，居中交给 text-anchor。"""
    wide = "，。；：、（）【】《》「」『』—…·①②③④⑤⑥⑦⑧⑨⑩±≤≥→←×÷％"
    w = 0.0
    for ch in s:
        if ord(ch) > 0x2E7F or ch in wide:
            w += fs
        else:
            w += fs * 0.55
    return w


class Doc:
    """一个 SVG 画布。figure 函数往它上面堆元素，最后 save()。"""

    def __init__(self, w, h):
        self.w, self.h = w, h
        self._body = []
        self._defs = []
        self._markers = {}
        self._solids = {}
        self.marker_refx = 13
        self.min_fs = math.ceil(9.0 * w / 396.85)

    # ---- defs ----
    def grad(self, gid, c1, c2, x1=0, y1=0, x2=0, y2=1):
        # Keep the legacy API while resolving every "gradient" to a flat fill.
        self._solids[gid] = c1

    def _paint(self, value):
        if isinstance(value, str) and value.startswith("url(#"):
            return self._solids.get(value[5:-1], AB.LIGHT)
        return value

    def _marker(self, color):
        mid = "a" + color.lstrip("#")
        if mid not in self._markers:
            self._markers[mid] = True
            self._defs.append(
                '<marker id="%s" markerUnits="userSpaceOnUse" markerWidth="15" '
                'markerHeight="13" refX="%s" refY="6.5" orient="auto">'
                '<path d="M0,0 L13,6.5 L0,13 L4,6.5 Z" fill="%s"/></marker>'
                % (mid, self.marker_refx, color))
        return mid

    # ---- 低层 ----
    def rect(self, x, y, w, h, fill="#fff", stroke="none", rx=8, sw=1.5,
             dash=None, shadow=None, opacity=None):
        da = ' stroke-dasharray="%s"' % dash if dash else ""
        op = ' opacity="%s"' % opacity if opacity else ""
        self._body.append(
            '<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="%.1f" '
            'fill="%s" stroke="%s" stroke-width="%.1f"%s%s%s/>'
            % (x, y, w, h, rx, self._paint(fill), stroke, sw, da, "", op))

    def ellipse(self, cx, cy, rx, ry, fill="none", stroke=RULE, sw=2, dash=None):
        da = ' stroke-dasharray="%s"' % dash if dash else ""
        self._body.append(
            '<ellipse cx="%.1f" cy="%.1f" rx="%.1f" ry="%.1f" fill="%s" '
            'stroke="%s" stroke-width="%.1f"%s/>'
            % (cx, cy, rx, ry, self._paint(fill), stroke, sw, da))

    def text(self, x, y, s, fs=18, fill=INK, anchor="start", weight="normal",
             halo=False, rotate=None, ls=None):
        """单行/多行文本。多行按 \\n 拆，行高 1.35fs，整块绕 (x,y) 垂直居中。"""
        # All SVGs are embedded at 14 cm.  Clamp to the shared 9 pt floor in
        # this canvas's own pixel units so dense diagrams cannot hide 5 pt text.
        fs = max(fs, self.min_fs)
        lines = s.split("\n")
        lh = fs * 1.35
        y0 = y - (len(lines) - 1) * lh / 2
        st = ""
        if halo:
            st += (' style="paint-order:stroke;stroke:#FFFFFF;stroke-width:4px;'
                   'stroke-linejoin:round"')
        if ls is not None:
            st += ' letter-spacing="%s"' % ls
        tr = ' transform="rotate(%s %.1f %.1f)"' % (rotate, x, y) if rotate else ""
        for i, ln in enumerate(lines):
            self._body.append(
                '<text x="%.1f" y="%.1f" font-family="%s" font-size="%.1f" fill="%s" '
                'text-anchor="%s" font-weight="%s" dominant-baseline="central"%s%s>%s</text>'
                % (x, y0 + i * lh, FONT, fs, fill, anchor, weight, st, tr, esc(ln)))

    def line(self, x1, y1, x2, y2, stroke=GRAY, sw=2, dash=None, marker=False,
             opacity=None):
        da = ' stroke-dasharray="%s"' % dash if dash else ""
        m = ' marker-end="url(#%s)"' % self._marker(stroke) if marker else ""
        op = ' opacity="%s"' % opacity if opacity else ""
        self._body.append(
            '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" '
            'stroke-width="%.1f"%s%s%s/>' % (x1, y1, x2, y2, stroke, sw, da, m, op))

    def path(self, d, stroke=GRAY, sw=2, dash=None, marker=False, fill="none",
             shadow=None, opacity=None):
        da = ' stroke-dasharray="%s"' % dash if dash else ""
        m = ' marker-end="url(#%s)"' % self._marker(stroke) if marker else ""
        op = ' opacity="%s"' % opacity if opacity else ""
        self._body.append(
            '<path d="%s" fill="%s" stroke="%s" stroke-width="%.1f"%s%s%s%s/>'
            % (d, self._paint(fill), stroke, sw, da, m, "", op))

    def circle(self, cx, cy, r, fill, stroke="none", sw=2, shadow=None, dash=None,
               opacity=None):
        da = ' stroke-dasharray="%s"' % dash if dash else ""
        op = ' opacity="%s"' % opacity if opacity else ""
        self._body.append(
            '<circle cx="%.1f" cy="%.1f" r="%.1f" fill="%s" stroke="%s" '
            'stroke-width="%.1f"%s%s%s/>'
            % (cx, cy, r, self._paint(fill), stroke, sw, "", da, op))

    def diamond(self, cx, cy, r, fill, stroke="none", sw=2):
        self._body.append(
            '<path d="M%.1f,%.1f L%.1f,%.1f L%.1f,%.1f L%.1f,%.1f Z" fill="%s" '
            'stroke="%s" stroke-width="%.1f"/>'
            % (cx, cy - r, cx + r, cy, cx, cy + r, cx - r, cy,
               self._paint(fill), stroke, sw))

    def poly(self, pts, fill="#fff", stroke="none", sw=1.5, dash=None,
             opacity=None):
        d = "M" + " L".join("%.1f,%.1f" % p for p in pts) + " Z"
        da = ' stroke-dasharray="%s"' % dash if dash else ""
        op = ' opacity="%s"' % opacity if opacity else ""
        self._body.append(
            '<path d="%s" fill="%s" stroke="%s" stroke-width="%.1f"%s%s/>'
            % (d, self._paint(fill), stroke, sw, da, op))

    def arc(self, cx, cy, rx, ry, a1, a2, stroke=GRAY, sw=2, dash=None,
            marker=False, fill="none", opacity=None):
        """椭圆弧（角度制，屏幕坐标 y 向下，a 递增 = 顺时针）。"""
        r1, r2 = math.radians(a1), math.radians(a2)
        x1, y1 = cx + rx * math.cos(r1), cy + ry * math.sin(r1)
        x2, y2 = cx + rx * math.cos(r2), cy + ry * math.sin(r2)
        large = 1 if (a2 - a1) % 360 > 180 else 0
        d = "M%.1f,%.1f A%.1f,%.1f 0 %d 1 %.1f,%.1f" % (x1, y1, rx, ry, large, x2, y2)
        da = ' stroke-dasharray="%s"' % dash if dash else ""
        m = ' marker-end="url(#%s)"' % self._marker(stroke) if marker else ""
        op = ' opacity="%s"' % opacity if opacity else ""
        self._body.append(
            '<path d="%s" fill="%s" stroke="%s" stroke-width="%.1f"%s%s%s/>'
            % (d, self._paint(fill), stroke, sw, da, m, op))

    # ---- 组合件 ----
    def section(self, y, num, title, kicker):
        """章节题头：编号圆徽 + 标题 + 字距 kicker + 细线。返回内容顶 y。"""
        self.circle(M + 24, y + 34, 24, fill=NAVY)
        self.text(M + 24, y + 34, num, fs=24, fill="#FFFFFF",
                  anchor="middle", weight="bold")
        self.text(M + 66, y + 34, title, fs=28, fill=NAVY, weight="bold")
        self.text(X1, y + 34, kicker, fs=14, fill=GRAY,
                  anchor="end", weight="bold", ls="3")
        self.line(M, y + 70, X1, y + 70, stroke=RULE, sw=1)
        return y + 86

    def dot_row(self, items, x0, x1, y_name, y_dot, y_det):
        """一条流线上的节点圆点行。items = [{n,d,c,st}] 或 (n,d,c,st) 元组，
        st: solid|dash|gray。"""
        items = [dict(zip(("n", "d", "c", "st"), it)) if isinstance(it, tuple)
                 else it for it in items]
        n = len(items)
        xs = ([x0] if n == 1 else
              [x0 + i * (x1 - x0) / (n - 1) for i in range(n)])
        # 分段连线（带箭头，绕开圆点）
        for i in range(n - 1):
            a, b = xs[i] + 13, xs[i + 1] - 13
            if b > a:
                self.line(a, y_dot, b, y_dot, stroke=DOT_LINE, sw=2, marker=True)
        for x, it in zip(xs, items):
            st = it.get("st", "solid")
            if st == "dash":
                self.circle(x, y_dot, 9, fill="#FFFFFF", stroke=it["c"], sw=3,
                            dash="5 4")
            elif st == "gray":
                self.circle(x, y_dot, 9, fill=GRAY, stroke="#FFFFFF", sw=2)
            else:
                self.circle(x, y_dot, 9, fill=it["c"], stroke="#FFFFFF", sw=2.5)
            self.text(x, y_name, it["n"], fs=15, fill=NAVY,
                      anchor="middle", weight="bold")
            if it.get("d"):
                col = {"dash": ORANGE, "gray": GRAY}.get(st, MUTED)
                self.text(x, y_det, it["d"], fs=13, fill=col, anchor="middle")
        return xs

    def save(self, path, dx=0, dy=0):
        """dx/dy：整幅内容微移（画布尺寸不变）。用于把一侧多余的留白
        挪到另一侧，出图时仍保持原宽高比。"""
        body = "".join(self._body)
        if dx or dy:
            body = '<g transform="translate(%.1f,%.1f)">%s</g>' % (dx, dy, body)
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
            'viewBox="0 0 %d %d"><defs>%s</defs>'
            '<rect width="100%%" height="100%%" fill="#FFFFFF"/>%s</svg>'
            % (self.w, self.h, self.w, self.h,
               "".join(self._defs), body))
        with open(path, "w", encoding="utf-8") as f:
            f.write(svg)
        return path


def render(svg_path, png_path, scale=3):
    """Chrome 无头截图：HTML 壳内联 SVG，14 cm 成图按 300 dpi 以上输出。"""
    with open(svg_path, encoding="utf-8") as f:
        svg = f.read()
    html = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<style>html,body{margin:0;padding:0;background:#fff;overflow:hidden}</style>"
        "</head><body>%s</body></html>" % svg)
    tmp = svg_path + ".render.html"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(html)
    m = re.search(r'width="(\d+)" height="(\d+)"', svg)
    w, h = int(m.group(1)), int(m.group(2))
    cmd = [
        "google-chrome", "--headless=new", "--disable-gpu", "--no-sandbox",
        "--hide-scrollbars", "--force-device-scale-factor=%d" % scale,
        "--window-size=%d,%d" % (w, h), "--virtual-time-budget=3000",
        "--screenshot=%s" % png_path, "file://%s" % tmp,
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    os.remove(tmp)
    if not os.path.exists(png_path):
        raise SystemExit("渲染失败：%s\n%s" % (png_path, r.stderr[-2000:]))
    from PIL import Image
    im = Image.open(png_path)
    print("  %-30s %d×%d px" % (os.path.basename(png_path), im.size[0], im.size[1]))
    return png_path


# ================================================================ 图：全流程总览
def flow_overview():
    """总览大图：报头铭牌 + ① 赛季 + ② 每日环 + ③ 系统三层 + ④ 评分回路。"""
    global M, X1
    W = 2400
    M = 48
    X1 = W - M
    PW = X1 - M
    d = Doc(W, 2070)
    d.grad("gHead", NAVY, NAVY2, 0, 0, 1, 1)
    d.grad("gPale", PALE, "#EAF2F8", 0, 0, 1, 0)
    d.grad("gSand", SAND, "#C7DCEB", 0, 0, 1, 0)
    d.grad("gW1", "#EAF2F8", "#EAF2F8", 0, 0, 1, 0)
    d.grad("gW2", "#EAF2F8", "#EAF2F8", 0, 0, 1, 0)
    d.grad("gW3", "#EAF2F8", "#C7DCEB", 0, 0, 1, 0)
    d.grad("gRib", TEAL, GREEN, 0, 0, 1, 0)

    # ================================================================ 报头
    HH = 176
    d.rect(0, 0, W, HH, fill="url(#gHead)")
    # 淡环纹装饰（呼应②的闭环）
    d.circle(W - 210, HH / 2, 118, fill="none", stroke="#FFFFFF", sw=2, opacity="0.10")
    d.circle(W - 210, HH / 2, 158, fill="none", stroke="#FFFFFF", sw=2, opacity="0.07")
    d.text(M, 44, "GRAPHICAL ABSTRACT ｜ 复赛报告 · 全流程图解",
           fs=16, fill=AMBER, weight="bold", ls="5")
    d.text(M, 96, "2026 四川统计建模竞赛 · 「以数观油 以智决策」全流程总览",
           fs=42, fill="#FFFFFF", weight="bold")
    d.text(M, 144,
           "每日滚动提交 · 预测次日布伦特收盘价 + 目标仓位 · "
           "复赛 = 50% 初赛 + 50% 报告",
           fs=19, fill=HEAD_SUB)
    stats = [("405", "参赛队"), ("20", "记分日"),
             ("2.3865", "末表 MAE（美元）"), ("6", "名次 / 405")]
    sx = W - M - 4 * 216
    for i, (v, lab) in enumerate(stats):
        x = sx + i * 216
        if i:
            d.line(x - 16, HH / 2 - 44, x - 16, HH / 2 + 44,
                   stroke="#FFFFFF", sw=1, opacity="0.35")
        d.text(x + 100, HH / 2 - 14, v, fs=44, fill="#FFFFFF",
               anchor="middle", weight="bold")
        d.text(x + 100, HH / 2 + 34, lab, fs=15, fill=HEAD_SUB, anchor="middle")

    y = HH + 24

    # ================================================================ ① 赛季
    H1 = 390
    top = d.section(y, "1", "赛季时间线", "SEASON · 10/11 → 11/22")
    ax_y = top + 150
    ms = [
        ("10/11", "通知发布", True),
        ("10/12", "首个记分日", True),
        ("10/28", "综合评分公式公布", True),
        ("11/06", "最后记分日（第 20 日）", True),
        ("11/07", "初赛锁定\nMAE 2.3865 · 第 6/405", True),
        ("11/15", "复赛报告 23:59 截止", False),
        ("11/22", "决赛报告 23:59 截止", False),
    ]
    x0, x1 = M + 130, X1 - 90
    step = (x1 - x0) / (len(ms) - 1)
    # 无边框渐变阶段带
    mid_x = x0 + 4.5 * step
    d.rect(x0 - 44, ax_y - 36, mid_x - x0 + 44, 72, fill="url(#gPale)", rx=12)
    d.rect(mid_x, ax_y - 36, x1 + 44 - mid_x, 72, fill="url(#gSand)", rx=12)
    d.text((x0 - 44 + mid_x) / 2, ax_y - 22, "初赛（机器评分 · 已锁定）",
           fs=16, fill=TEAL, anchor="middle", weight="bold", halo=True)
    d.text((mid_x + x1 + 44) / 2, ax_y - 22, "复赛 / 决赛（报告评审）",
           fs=16, fill=AMBER, anchor="middle", weight="bold", halo=True)
    d.line(x0 - 34, ax_y, x1 + 40, ax_y, stroke=GRAY, sw=3, marker=True)
    # 尺寸标注线：20 个记分日跨度（带外侧，技术制图式）
    xs, xe = x0 + 1 * step, x0 + 3 * step
    by = ax_y + 52
    d.line(xs, by, xe, by, stroke=TEAL, sw=1.5)
    d.line(xs, by - 7, xs, by + 7, stroke=TEAL, sw=1.5)
    d.line(xe, by - 7, xe, by + 7, stroke=TEAL, sw=1.5)
    d.text((xs + xe) / 2, by + 22, "20 个记分日（10/12–11/06）",
           fs=15, fill=TEAL, anchor="middle", weight="bold")
    # 里程碑
    for i, (date, desc, done) in enumerate(ms):
        mx = x0 + i * step
        above = i % 2 == 0
        if done:
            d.diamond(mx, ax_y, 11, fill=BLUE, stroke="#FFFFFF", sw=2)
        else:
            d.diamond(mx, ax_y, 11, fill="#FFFFFF", stroke=AMBER, sw=3)
        if above:
            d.line(mx, ax_y - 42, mx, ax_y - 60, stroke=RULE, sw=1.5)
            d.text(mx, ax_y - 78, date, fs=22, fill=NAVY,
                   anchor="middle", weight="bold")
            d.text(mx, ax_y - 110, desc, fs=16, fill=MUTED, anchor="middle")
        else:
            d.line(mx, ax_y + 42, mx, ax_y + 60, stroke=RULE, sw=1.5)
            d.text(mx, ax_y + 78, date, fs=22, fill=NAVY,
                   anchor="middle", weight="bold")
            d.text(mx, ax_y + 106, desc, fs=16, fill=MUTED, anchor="middle")
    d.text(x0 + 4 * step, ax_y + 66, "初赛分数此后锁定", fs=14,
           fill=ORANGE, anchor="middle", weight="bold")
    y += H1 + 24

    # ================================================================ ② 每日环
    H2 = 540
    top = d.section(y, "2", "每日闭环", "DAILY LOOP · 北京时间 · 两圈/日")
    rx, ry = 760, 130
    cx = W / 2
    cy = top + 16 + 209
    # 半透明窗口弧带：蓝 = 电子盘+提交窗口；红 = 禁区
    d.arc(cx, cy, rx, ry, -67.5, 135, stroke=BLUE, sw=26, opacity="0.30")
    d.arc(cx, cy, rx, ry, -135, -90, stroke=ORANGE, sw=26, opacity="0.26")
    # 空缺段（左下）细虚线补全闭环
    d.arc(cx, cy, rx, ry, 135, 225, stroke=RULE, sw=2, dash="3 7")
    # 弧带标注（放到圆环**内侧**：环线+26px 弧带在这一半径上留白，文字不再骑线）
    lb = math.radians(-22.5)
    d.text(cx + rx * math.cos(lb) * 0.74, cy + ry * math.sin(lb) * 0.52,
           "电子盘 08:00–11:59 · 提交窗口", fs=15, fill=BLUE,
           anchor="middle", weight="bold", halo=True)
    lr = math.radians(-112.5)
    d.text(cx + rx * math.cos(lr) * 1.06, cy + ry * math.sin(lr) * 1.30,
           "禁区 00:00–06:00", fs=15, fill=ORANGE,
           anchor="middle", weight="bold", halo=True)
    # 段间顺时针流箭头
    nodes = [
        (-90, "06:00", "锚点落定", BLUE),
        (-45, "09:00", "全量抓取", BLUE),
        (0, "10:00", "出卡（圈 1 · 不含 a）", BLUE),
        (45, "10:30–11:00", "主提交", GREEN),
        (90, "11:40", "兜底复检（圈 2）", AMBER),
        (135, "12:00", "截止 → 审计保护", ORANGE),
        (180, "15:08", "官方表落地", GREEN),
        (225, "15:08 后", "自评 · 影子台账", TEAL),
    ]
    for i in range(len(nodes)):
        d.arc(cx, cy, rx, ry, nodes[i][0] + 12, nodes[i][0] + 33,
              stroke=TEAL, sw=2.5, marker=True)
    # 节点圆点 + 径向引线标签（无框）
    for ang, t1, t2, col in nodes:
        r = math.radians(ang)
        px_, py_ = cx + rx * math.cos(r), cy + ry * math.sin(r)
        qx = cx + rx * math.cos(r) * 1.16
        qy = cy + ry * math.sin(r) * 1.30
        d.line(px_, py_, qx, qy, stroke=RULE, sw=1.5)
        d.circle(px_, py_, 11, fill=col, stroke="#FFFFFF", sw=3)
        c = math.cos(r)
        if c > 0.35:
            d.text(qx + 8, qy, t1, fs=19, fill=NAVY, anchor="start", weight="bold")
            d.text(qx + 8, qy + 26, t2, fs=16, fill=MUTED, anchor="start")
        elif c < -0.35:
            d.text(qx - 8, qy, t1, fs=19, fill=NAVY, anchor="end", weight="bold")
            d.text(qx - 8, qy + 26, t2, fs=16, fill=MUTED, anchor="end")
        elif math.sin(r) < 0:      # 顶部
            d.text(qx, qy - 26, t1, fs=19, fill=NAVY, anchor="middle", weight="bold")
            d.text(qx, qy - 54, t2, fs=16, fill=MUTED, anchor="middle")
        else:                       # 底部
            d.text(qx, qy + 26, t1, fs=19, fill=NAVY, anchor="middle", weight="bold")
            d.text(qx, qy + 54, t2, fs=16, fill=MUTED, anchor="middle")
    # 中央计时章
    mr = 108
    d.circle(cx, cy, mr, fill="#FFFFFF", stroke=NAVY, sw=2.5, shadow="sh2")
    d.circle(cx, cy, mr - 10, fill="none", stroke=RULE, sw=1, dash="4 6")
    ic_y = cy - 50
    d.circle(cx, ic_y, 22, fill="none", stroke=NAVY, sw=2.5)
    d.line(cx, ic_y, cx, ic_y - 12, stroke=NAVY, sw=2.5)
    d.line(cx, ic_y, cx + 8, ic_y + 4, stroke=NAVY, sw=2.5)
    d.text(cx, cy + 10, "每日一圈", fs=28, fill=NAVY,
           anchor="middle", weight="bold")
    d.text(cx, cy + 46, "目标日 = 提交日", fs=14, fill=MUTED, anchor="middle")
    d.text(cx, cy + 72, "20 个交易日", fs=14, fill=TEAL,
           anchor="middle", weight="bold")
    y += H2 + 24

    # ================================================================ ③ 系统能力条
    # 用户反馈：这一段和图 8-2（等轴测详图）内容同构 ⇒ 总览只留"规模感"，
    # 节点名全部让给详图。三段能力条 + 段间调用/驱动箭头。
    H3 = 260
    top = d.section(y, "3", "系统三层架构", "HARNESS → LOOP → GRAPH")
    bar_y, bar_h, seg_gap = top + 22, 96, 38
    seg_w = (PW - 2 * seg_gap) / 3
    segs = [
        ("HARNESS", "5 个脚本 · shell 流水线", "无 AI 会话也能跑",
         "url(#gW1)", BLUE),
        ("LOOP", "12 步 × 每天 2 圈", "圈 1 不含 a · 圈 2 兜底复检",
         "url(#gW2)", TEAL),
        ("GRAPH", "7 Agent · 5/7 真在跑", "磁盘 CSV/JSON 通信",
         "url(#gW3)", AMBER),
    ]
    for i, (name, line1, line2, wash, accent) in enumerate(segs):
        x = M + i * (seg_w + seg_gap)
        d.rect(x, bar_y, seg_w, bar_h, fill=wash, rx=16)
        d.rect(x, bar_y, 7, bar_h, fill=accent, rx=3)
        d.text(x + 30, bar_y + 30, name, fs=24, fill=accent,
               weight="bold", ls="2")
        d.text(x + 30, bar_y + 62, line1, fs=17, fill=NAVY, weight="bold")
        d.text(x + 30, bar_y + 84, line2, fs=14, fill=MUTED)
        if i:
            ay = bar_y + bar_h / 2
            d.line(x - seg_gap + 8, ay, x - 8, ay,
                   stroke=TEAL, sw=2.5, marker=True)
            d.text(x - seg_gap / 2, ay - 18, ("调用", "驱动")[i - 1],
                   fs=14, fill=TEAL, anchor="middle", weight="bold")
    d.text(W / 2, bar_y + bar_h + 28,
           "各层可单独重跑 · 5/7 层真在跑，2 层未闭环",
           fs=15, fill=MUTED, anchor="middle")
    y += H3 + 24

    # ================================================================ ④ 评分回路
    H4 = 320
    top = d.section(y, "4", "评分与质量回路", "SCORING LOOP")
    rib_y = top + 84
    stat_w = 300
    rib_w = PW - 48 - stat_w
    bx = M + 24
    # 渐变缎带 + 箭头
    d.rect(bx, rib_y - 7, rib_w - 26, 14, fill="url(#gRib)", rx=7)
    d.path("M%.1f,%.1f L%.1f,%.1f L%.1f,%.1f Z"
           % (bx + rib_w - 30, rib_y - 18, bx + rib_w, rib_y,
              bx + rib_w - 30, rib_y + 18),
           stroke=GREEN, sw=1, fill=GREEN)
    # 5 个编号检查点
    cps = [
        ("每日 12:00 提交", "微信接龙 · 人工"),
        ("官方结算", "4 维 17 指标"),
        ("真值反推 · 自评", "parse_settlement"),
        ("影子台账 9 档", "逐日留痕"),
        ("回归闸门", "7 套 · 377 项"),
    ]
    n = len(cps)
    cp_xs = [bx + 46 + i * (rib_w - 130) / (n - 1) for i in range(n)]
    for i, (t1, t2) in enumerate(cps):
        x = cp_xs[i]
        d.circle(x, rib_y, 17, fill="#FFFFFF", stroke=NAVY, sw=2.5, shadow="sh")
        d.text(x, rib_y, str(i + 1), fs=16, fill=NAVY,
               anchor="middle", weight="bold")
        if i % 2 == 0:
            d.line(x, rib_y - 20, x, rib_y - 30, stroke=RULE, sw=1.5)
            d.text(x, rib_y - 48, t1, fs=17, fill=NAVY,
                   anchor="middle", weight="bold")
            d.text(x, rib_y - 76, t2, fs=14, fill=MUTED, anchor="middle")
        else:
            d.line(x, rib_y + 20, x, rib_y + 30, stroke=RULE, sw=1.5)
            d.text(x, rib_y + 48, t1, fs=17, fill=NAVY,
                   anchor="middle", weight="bold")
            d.text(x, rib_y + 74, t2, fs=14, fill=MUTED, anchor="middle")
    # 「0 通过」大字
    stat_cx = bx + rib_w + 150
    d.text(stat_cx, rib_y - 14, "0", fs=72, fill=AMBER,
           anchor="middle", weight="bold")
    d.text(stat_cx, rib_y + 40, "个改动通过 · 只登记",
           fs=17, fill=NAVY, anchor="middle", weight="bold")
    d.text(stat_cx, rib_y + 68, "永不回写已锁定的提交", fs=14,
           fill=MUTED, anchor="middle")
    # 贝塞尔回线（压到下方标签之下，线的中点恰好承托说明文字）
    d.path("M%.1f,%.1f C%.1f,%.1f %.1f,%.1f %.1f,%.1f"
           % (bx + rib_w - 60, rib_y + 14,
              bx + rib_w - 60, rib_y + 150,
              bx + 46, rib_y + 150,
              bx + 46, rib_y + 24),
           stroke=TEAL, sw=2.5, dash="8 6", marker=True)
    d.text(bx + rib_w / 2, rib_y + 117, "结论只进台账与次日决策",
           fs=16, fill=TEAL, anchor="middle", weight="bold", halo=True)
    y += H4 + 24

    # ================================================================ 页脚
    d.line(M, y, X1, y, stroke=RULE, sw=1)
    fy = y + 30
    d.text(M, fy, "图 0-1 ｜ 全流程总览：赛季 → 每日 → 系统 → 评分",
           fs=16, fill=MUTED, weight="bold")
    # 读图注：② 的节点配色语义（状态圆点图例已随 §3 简化退场，细节留给图 8-2）
    d.text(X1, fy,
           "配色：蓝 = 自动流程 · 绿 = 提交 / 官方 · 金 = 兜底 · 橙 = 截止 · 青 = 自评",
           fs=14, fill=MUTED, anchor="end")
    d.h = int(fy + 34)

    out = os.path.join(SRC_DIR, "flow_overview.svg")
    d.save(out)
    render(out, os.path.join(FIG_DIR, "flow_overview.png"))


# ================================================================ 图 8-2 多智能体架构
def agent_arch():
    """Three-layer Academic Blue architecture diagram.

    Reading order is Graph -> Loop -> Harness.  The figure keeps only the
    structural facts: seven agents, eight loop stages, five shell scripts,
    the EventAgent side branch, the review limitation, and the fallback exit.

    Layout is one uniform grid (2026-11-13): all three rows share the same
    52 px side margins and a single 40 px inter-card gap, so their left and
    right edges coincide.  Vertically every row sits one 64 px section gap
    below the previous block, every rule sits 8 px above its cards, and the
    footer repeats the same 64 px gap.  Every connector is centred in its
    gap with 6 px clearance on both sides.
    """
    W, H = 1520, 804
    d = Doc(W, H)
    d.marker_refx = 10
    # Box widths below are tuned to the 30/29 px type in this drawing.  The
    # global 9 pt floor would rescale this wider canvas by 5 px and undo the
    # horizontal spacing work, so keep this figure at its explicit sizes.
    d.min_fs = 0
    M, X1 = 52, 1468
    SPAN = X1 - M
    GAP = 40        # the single inter-card gap shared by all three rows
    HEAD_RULE = 24  # layer header baseline -> rule
    RULE_TOP = 8    # rule -> card top
    SEC_GAP = 64    # card-row bottom -> next layer header baseline
    CARD_H = 92
    HARNESS_H = 122

    def layout(n):
        """Centres and common width for n cards sharing one uniform pitch.

        The card width absorbs each row's remainder, which preserves the
        40 px gap and lands every row on the same 52 / 1468 margins.
        """
        w = (SPAN - (n - 1) * GAP) / n
        return [M + w / 2 + i * (w + GAP) for i in range(n)], w

    def layer_header(y, key, desc):
        d.text(M, y, key, fs=34, fill=BLUE, weight="bold")
        # Descriptions start at M+220 so the LOOP line ends left of the
        # centreline connectors (x=760) instead of running through them.
        d.text(M + 220, y, desc, fs=30, fill=NAVY, weight="bold")
        d.line(M, y + HEAD_RULE, X1, y + HEAD_RULE, stroke=RULE, sw=1.2)
        return y + HEAD_RULE + RULE_TOP  # first pixel row of the cards

    def node(cx, cy, w, name, detail, fill=WHITE, stroke=BLUE,
             dash=None, h=CARD_H):
        d.rect(cx - w / 2, cy - h / 2, w, h, fill=fill, stroke=stroke,
               rx=3, sw=1.5, dash=dash)
        if "\n" in detail:
            # Name + command lines occupy evenly spaced visual rows; 34 px
            # keeps the 30/26 px baselines well clear of each other.
            lines = detail.split("\n")
            rows = [name] + lines
            step = 34
            first = cy - step * (len(rows) - 1) / 2 + 1
            for i, row in enumerate(rows):
                d.text(cx, first + i * step, row,
                       fs=30 if i == 0 else 26,
                       fill=NAVY if i == 0 else MUTED,
                       anchor="middle", weight="bold" if i == 0 else "normal")
        else:
            # These baseline offsets place the *ink* block, not the font box,
            # on the card's vertical centre.
            d.text(cx, cy - 15, name, fs=30, fill=NAVY,
                   anchor="middle", weight="bold")
            d.text(cx, cy + 20, detail, fs=29, fill=MUTED,
                   anchor="middle")

    SIDE_GAP = 6  # equal clearance between the arrow and each card border

    def connector(x_from, x_to, y, marker=True):
        # The head tip overhangs the line end by 3 px, so subtracting it
        # keeps the visible arrow (shaft + head) centred in the 40 px gap.
        d.line(x_from + SIDE_GAP, y, x_to - SIDE_GAP - 3, y,
               stroke=SOFT, sw=1.8, marker=marker)

    def chain(xs, y, labels, w, fills=None, h=CARD_H):
        fills = fills or [WHITE] * len(xs)
        for i, x in enumerate(xs):
            if i:
                connector(xs[i - 1] + w / 2, x - w / 2, y)
            node(x, y, w, labels[i][0], labels[i][1], fill=fills[i],
                 stroke=BLUE if fills[i] != WHITE else NAVY, h=h)

    # ------------------------------------------------------------ GRAPH
    top = layer_header(54, "GRAPH", "7 个 Agent · 5/7 在用 · CSV/JSON 消息总线")
    graph_items = [
        ("Data", "在用"),
        ("Feature", "PIT 特征"),
        ("Forecast", "k=0"),
        ("Risk", "风险开关"),
        ("Review", "告警"),
        ("Submit", "人工扫码"),
    ]
    # Six cards on the shared pitch; the 40 px gap is split equally around
    # each connector, so every arrow shaft in the figure has one length.
    graph_x, graph_w = layout(6)
    graph_y = top + CARD_H / 2
    chain(graph_x, graph_y, graph_items, graph_w,
          fills=[WHITE, WHITE, WHITE, WHITE, "#EAF2F8", "#D9E0E6"])
    graph_bottom = graph_y + CARD_H / 2

    # EventAgent observes the graph bus but has no downstream numeric edge.
    ex = graph_x[1]
    d.line(ex, graph_bottom, ex, graph_bottom + 24, stroke=SOFT, sw=1.5,
           dash="5 4")
    node(ex, graph_bottom + 24 + CARD_H / 2, 280,
         "EventAgent", "只登记 · 不接数值",
         fill="#EAF2F8", stroke=MEDIUM, dash="5 4")
    block_bottom = graph_bottom + 24 + CARD_H

    # ------------------------------------------------------------ LOOP
    # The vertical links sit on the canvas centreline, which falls in the
    # gap between the two middle LOOP cards and on the anchor card's centre
    # in HARNESS.  The GRAPH->LOOP link spans the whole EventAgent band: its
    # tail leaves 8 px below the GRAPH row, and every link stops its tip 8 px
    # above the next rule, so the layers read as one connected stack.
    bus_x = W / 2
    TIP_GAP = 8  # clear pixels between the arrowhead tip and the layer rule

    def vlink(y_from, y_rule, label):
        end = y_rule - TIP_GAP - 3  # +3 = marker overhang past the line end
        d.line(bus_x, y_from, bus_x, end, stroke=TEAL, sw=2.0, marker=True)
        d.text(bus_x + 16, (y_from + end + 3) / 2, label,
               fs=30, fill=TEAL, weight="bold")

    loop_head = block_bottom + SEC_GAP
    vlink(graph_bottom + RULE_TOP, loop_head + HEAD_RULE, "驱动")
    top = layer_header(loop_head, "LOOP",
                       "daily.run_day() · 每个 UTC 日两圈")
    loop_items = [
        ("锚点仲裁", "旗标"),
        ("PIT 特征", "avail_at"),
        ("预测", "k=0"),
        ("仓位链", "σ 映射"),
        ("电子盘层", "仅圈 2"),
        ("复核出卡", "4 项"),
        ("写台账", "9 档"),
        ("提交登记", "人工"),
    ]
    # Eight cards keep the same 40 px gap; their width absorbs the remainder.
    loop_x, loop_w = layout(8)
    loop_y = top + CARD_H / 2
    chain(loop_x, loop_y, loop_items, loop_w,
          fills=[WHITE, WHITE, WHITE, WHITE, WHITE,
                 "#EAF2F8", WHITE, "#D9E0E6"])
    loop_bottom = loop_y + CARD_H / 2

    # ------------------------------------------------------------ HARNESS
    harness_head = loop_bottom + SEC_GAP
    vlink(loop_bottom + RULE_TOP, harness_head + HEAD_RULE, "调用")
    top = layer_header(harness_head, "HARNESS",
                       "daily_run.sh · 无 AI 会话也可运行")
    harness_items = [
        ("shadow_track", "--score"),
        ("fetch_yahoo", "BZ=F · CL=F"),
        ("anchor", "仲裁 · 落定"),
        ("asian_check", "UTC 00–03"),
        ("daily", "--today\n--asian-live"),
    ]
    harness_x, harness_w = layout(5)
    harness_y = top + HARNESS_H / 2
    chain(harness_x, harness_y, harness_items, harness_w, h=HARNESS_H)
    harness_bottom = harness_y + HARNESS_H / 2

    footer_y = harness_bottom + SEC_GAP
    d.text(M, footer_y,
           "异常出口：锚点 STALE / BLOCK → 兜底卡（cap×0.5）",
           fs=30, fill=NAVY, weight="bold")
    d.text(X1, footer_y, "复核层：只告警，不回退",
           fs=30, fill=MUTED, anchor="end")

    out = os.path.join(SRC_DIR, "flow_agents.svg")
    d.save(out)
    render(out, os.path.join(FIG_DIR, "flow_agents.png"))

# ================================================================ 图 2-4 锚点状态机
def anchor_state():
    """锚点状态机与降级路径：5 行判定清单 + 右侧出卡。

    2026-11-11 放大重做：原 Mermaid 图内宽 989 px、字号 13/11 px，按 14 cm
    版心折算只有约 5.2/4.4 pt。重排为纵向五行后画布压到 1060×726，字号
    22/26 px，纸面约 8.2/9.7 pt。语义与配色不变（CASH_GAP 仍是灰色虚线死件）。
    """
    W, H = 1060, 726
    d = Doc(W, H)

    F_ANCHOR, F_OK, F_WARN = "#EAF2F8", "#EAF2F8", "#EAF2F8"
    F_BAD, F_DEAD = "#EAF2F8", "#D9E0E6"
    BAD = "#173B5E"
    CARD = "#65717D"

    def box(cx, cy, w, h, fill, stroke, sw=2, dash=None):
        d.rect(cx - w / 2, cy - h / 2, w, h, fill=fill, stroke=stroke, sw=sw,
               dash=dash, rx=8)

    def pill(cx, cy, w, h, txt):
        d.rect(cx - w / 2, cy - h / 2, w, h, fill="#FFFFFF", stroke=CARD,
               sw=2, rx=h / 2)
        d.text(cx, cy, txt, fs=22, fill=MUTED, anchor="middle")

    # ---- 起点与取锚 ----
    pill(150, 46, 220, 40, "每日 08:00 前")
    d.line(150, 66, 150, 94, stroke=GRAY, sw=2, marker=True)
    box(150, 118, 110, 44, F_ANCHOR, BLUE)
    d.text(150, 118, "取锚", fs=26, fill=NAVY, anchor="middle", weight="bold")

    # 判定竖轨
    d.line(150, 140, 150, 575, stroke=GRAY, sw=2)

    # ---- 五行判定 ----
    rows = [
        (200, "多源一致", "锚龄 ≤4 天", "OK｜正常", F_OK, TEAL, None, 200, 48, 26),
        (290, "源分歧 / 应急源", "日历不齐", "REVIEW｜复核", F_WARN, AMBER, None, 210, 48, 26),
        (380, "期现 1 日差", "> 6pp", "CASH_GAP｜已废除", F_DEAD, GRAY, "5 4", 280, 62, 21),
        (480, "锚龄 >4 天", "全源失败", "STALE｜兜底", F_BAD, BAD, None, 200, 48, 26),
        (575, None, "无可用锚点", "BLOCK｜停手", F_BAD, BAD, None, 200, 48, 26),
    ]
    for y, l1, l2, name, fill, stroke, dash, bw, bh, fs in rows:
        left = 470 - bw / 2
        d.line(150, y, left - 2, y, stroke=GRAY, sw=2, marker=True)
        if l1:
            d.text(166, y - 42, l1, fs=22, fill=MUTED)
            d.text(166, y - 18, l2, fs=22, fill=MUTED)
        else:
            d.text(166, y - 16, l2, fs=22, fill=MUTED)
        box(470, y, bw, bh, fill, stroke, 2, dash)
        if name.startswith("CASH"):
            d.text(470, y - 11, name, fs=fs, fill=NAVY, anchor="middle", weight="bold")
            d.text(470, y + 15, "只登记 note · 不改数值", fs=fs, fill=MUTED,
                   anchor="middle")
        else:
            d.text(470, y, name, fs=fs, fill=NAVY, anchor="middle", weight="bold")

    # ---- 状态 → 出卡 ----
    # 前三档汇入正常卡
    for xr, yr in ((570, 200), (575, 290), (610, 380)):
        d.line(xr, yr, 620, yr, stroke=GRAY, sw=2)
    d.line(620, 200, 620, 380, stroke=GRAY, sw=2)
    d.line(620, 290, 638, 290, stroke=GRAY, sw=2, marker=True)
    # STALE → 兜底卡；BLOCK → 停手
    d.line(570, 480, 638, 480, stroke=BAD, sw=2, marker=True)
    d.line(570, 575, 598, 575, stroke=BAD, sw=2, marker=True)

    # ---- 出卡 ----
    d.rect(640, 248, 340, 84, fill=F_OK, stroke=TEAL, sw=2, rx=8)
    d.text(810, 272, "正常卡", fs=26, fill=NAVY, anchor="middle", weight="bold")
    d.text(810, 305, "cap_mult=1.0 · predict", fs=22, fill=MUTED, anchor="middle")

    d.rect(640, 415, 340, 100, fill=F_BAD, stroke=BAD, sw=2, rx=8)
    d.text(810, 440, "兜底卡", fs=26, fill=NAVY, anchor="middle", weight="bold")
    d.text(810, 470, "标签=平 · 价=昨收", fs=22, fill=MUTED, anchor="middle")
    d.text(810, 497, "cap×0.5 · 跳过电子盘与影子", fs=22, fill=MUTED, anchor="middle")

    d.rect(600, 535, 280, 100, fill=F_BAD, stroke=BAD, sw=2, rx=8)
    d.text(740, 562, "停手", fs=26, fill=NAVY, anchor="middle", weight="bold")
    d.text(740, 592, "不交方向仓 · 人工介入", fs=22, fill=MUTED, anchor="middle")
    d.text(740, 616, "台账不追加", fs=22, fill=MUTED, anchor="middle")

    # ---- 终态 ----
    pill(740, 682, 170, 44, "人工介入")
    pill(940, 682, 200, 44, "提交合法三元组")
    # 正常卡 → 提交（右侧走廊）；兜底卡 → 提交（停手卡右侧）
    d.line(980, 290, 1005, 290, stroke=GRAY, sw=2)
    d.line(1005, 290, 1005, 658, stroke=GRAY, sw=2, marker=True)
    d.line(900, 515, 900, 658, stroke=BAD, sw=2, marker=True)
    # 停手 → 人工介入
    d.line(740, 635, 740, 658, stroke=BAD, sw=2, marker=True)

    out = os.path.join(SRC_DIR, "anchor_state.svg")
    # 左缘 40 px、右缘 20 px；整幅左移 10 px 使两侧光学边距各约 30 px。
    d.save(out, dx=-10)
    render(out, os.path.join(FIG_DIR, "anchor_state.png"))


# ================================================================ 图 0-1 报版总览
def overview_report():
    """总览的"报版"：1260 画布，按 14 cm 版心反推字号（26 px ≈ 8.2 pt）。

    2026-11-11 重做：保留四块框架与逻辑，去掉全部灰线与阴影/同心圆环/
    半透明色带；正文级标签统一 26 px（8.2 pt），区块标题 32 px，报头标题
    44 px。第一块把 MAE/名次移入报头统计，11/07 只写"初赛锁定"；第二块改
    粗环 + 禁区虚线（保留"禁区"注记）；第三块保留浅渐变并加粗箭头。报头
    分隔线与圆内数字按几何/墨迹重心校正。
    """
    global M, X1
    W = 1260
    M, X1 = 34, 1226
    PW = X1 - M
    d = Doc(W, 1250)
    d.grad("gW1", "#EAF2F8", "#EAF2F8", 0, 0, 1, 0)
    d.grad("gW2", "#EAF2F8", "#EAF2F8", 0, 0, 1, 0)
    d.grad("gW3", "#EAF2F8", "#C7DCEB", 0, 0, 1, 0)

    def sec(y, num, title):
        d.circle(M + 20, y + 26, 20, fill=NAVY)
        # 章节序号以圆心为唯一锚点，不再额外上移。
        d.text(M + 20, y + 26, num, fs=26, fill="#FFFFFF",
               anchor="middle", weight="bold")
        d.text(M + 50, y + 26, title, fs=32, fill=NAVY, weight="bold")
        return y + 74

    # ---- 报头 ----
    HH = 120
    d.rect(0, 0, W, HH, fill=NAVY, rx=0)
    d.text(M, 44, "全流程总览", fs=44, fill="#FFFFFF", weight="bold")
    d.text(M, 90, "每日提交 · 预测次日结算价 + 目标仓位",
           fs=26, fill=HEAD_SUB)
    stats = [("405", "参赛队"), ("20", "记分日"),
             ("2.3865", "末表 MAE"), ("6", "名次 / 405")]
    sx = W - M - 4 * 168
    for i, (v, lab) in enumerate(stats):
        x = sx + i * 168
        if i:
            d.line(x, 16, x, 112, stroke="#FFFFFF", sw=1.5,
                   opacity="0.35")
        d.text(x + 84, 44, v, fs=40, fill="#FFFFFF",
               anchor="middle", weight="bold")
        d.text(x + 84, 90, lab, fs=26, fill=HEAD_SUB, anchor="middle")
    y = HH + 14

    # ---- ① 赛季 ----
    top = sec(y, "1", "赛季时间线")
    ms = [("10/11", "通知发布", True), ("10/12", "首个记分日", True),
          ("10/28", "公式公布", True), ("11/06", "最后记分日", True),
          ("11/07", "初赛锁定", True), ("11/15", "复赛截止", False),
          ("11/22", "决赛截止", False)]
    x0, x1 = M + 70, X1 - 60
    step = (x1 - x0) / (len(ms) - 1)
    ax_y = top + 116
    mid_x = x0 + 4.5 * step
    # 两段平色轴带（语义：初赛 / 复赛·决赛），无渐变；外侧四角小圆角，接缝保持直角
    band_x0, band_x1 = x0 - 20, x1 + 20
    d.rect(band_x0, ax_y - 22, band_x1 - band_x0, 44, fill="#EAF2F8", rx=6)
    d.rect(mid_x, ax_y - 22, band_x1 - mid_x, 44, fill="#EAF2F8", rx=6)
    d.rect(mid_x, ax_y - 22, 8, 44, fill="#EAF2F8", rx=0)
    d.line(x0 - 20, ax_y, mid_x, ax_y, stroke=TEAL, sw=4)
    d.line(mid_x, ax_y, x1 + 20, ax_y, stroke=AMBER, sw=4)
    # 阶段名放在轴带下方，避开上排里程碑
    # 阶段名与轴带留出约 8 px 打印安全距；下排日期仍保持 >8 px 的净空。
    d.text(440, ax_y + 46, "初赛 · 机器评分（已锁定）",
           fs=26, fill=TEAL, anchor="middle", weight="bold")
    d.text((mid_x + x1 + 20) / 2, ax_y + 46, "复赛/决赛（评审）",
           fs=26, fill=AMBER, anchor="middle", weight="bold")
    for i, (date, desc, done) in enumerate(ms):
        mx = x0 + i * step
        if done:
            d.diamond(mx, ax_y, 9, fill=BLUE, stroke="#FFFFFF", sw=1.5)
        else:
            d.diamond(mx, ax_y, 9, fill="#FFFFFF", stroke=AMBER, sw=2)
        if i % 2 == 0:
            d.text(mx, ax_y - 72, date, fs=28, fill=NAVY,
                   anchor="middle", weight="bold")
            d.text(mx, ax_y - 106, desc, fs=26, fill=MUTED, anchor="middle")
        else:
            d.text(mx, ax_y + 84, date, fs=28, fill=NAVY,
                   anchor="middle", weight="bold")
            d.text(mx, ax_y + 118, desc, fs=26, fill=MUTED, anchor="middle")
    y = top + 257 + 12

    # ---- ② 每日闭环 ----
    top = sec(y, "2", "每日闭环（北京时间）")
    cx = W / 2
    cy = top + 168
    rx, ry = 350, 98
    # 粗环：实线为主；禁区段（15:08+ → 06:00，225°–270°）先垫白再画橙色虚线
    d.ellipse(cx, cy, rx, ry, stroke="#8EAFCA", sw=12)
    d.arc(cx, cy, rx, ry, -135, -90, stroke="#FFFFFF", sw=16)
    d.arc(cx, cy, rx, ry, -135, -90, stroke=ORANGE, sw=12, dash="10 8")

    def arrow_head(a2):
        """手绘三角箭头：尖端比弧线终点前移 2.5°，线端藏在三角内，不露线头。"""
        th = math.radians(a2 + 2.5)
        tipx, tipy = cx + rx * math.cos(th), cy + ry * math.sin(th)
        tx, ty = -rx * math.sin(th), ry * math.cos(th)
        n = math.hypot(tx, ty)
        tx, ty = tx / n, ty / n
        nx, ny = -ty, tx
        bx_, by_ = tipx - tx * 16, tipy - ty * 16
        d.poly([(tipx, tipy),
                (bx_ + nx * 6.5, by_ + ny * 6.5),
                (bx_ - nx * 6.5, by_ - ny * 6.5)], fill=TEAL)

    for a1, a2 in ((-78, -58), (12, 32), (102, 122), (192, 212)):
        d.arc(cx, cy, rx, ry, a1, a2, stroke=TEAL, sw=3)
        arrow_head(a2)
    nodes = [
        (-90, "06:00 锚点落定", BLUE), (-45, "09:00 全量抓取", BLUE),
        (0, "10:00 出卡", BLUE), (45, "10:30 主提交", GREEN),
        (90, "11:40 兜底复检", AMBER), (135, "12:00 截止", ORANGE),
        (180, "15:08 官方表", GREEN), (225, "15:08+ 自评", TEAL),
    ]
    for ang, lab, col in nodes:
        r = math.radians(ang)
        px_, py_ = cx + rx * math.cos(r), cy + ry * math.sin(r)
        qx = cx + rx * math.cos(r) * 1.12
        qy = cy + ry * math.sin(r) * 1.30
        d.circle(px_, py_, 9, fill=col, stroke="#FFFFFF", sw=2)
        c = math.cos(r)
        if c > 0.35:
            d.text(qx + 8, qy, lab, fs=26, fill=NAVY, anchor="start",
                   weight="bold")
        elif c < -0.35:
            # 左侧两个外围标签整体外移 6 px，避让椭圆弧与禁区虚线起点。
            d.text(qx - 14, qy, lab, fs=26, fill=NAVY, anchor="end",
                   weight="bold")
        elif math.sin(r) < 0:
            # 顶部标签再上移 10 px，与下方粗虚线保持足够打印净空。
            d.text(qx, qy - 32, lab, fs=26, fill=NAVY, anchor="middle",
                   weight="bold")
        else:
            d.text(qx, qy + 22, lab, fs=26, fill=NAVY, anchor="middle",
                   weight="bold")
    # 虚线在椭圆左上方穿过原标签左缘；标签右移 40 px 并加白描边，
    # 保持原语义与字号，同时与虚线和中央说明都留出打印净空。
    d.text(560, cy - 62, "禁区 00:00–06:00", fs=26, fill=ORANGE,
           anchor="middle", weight="bold", halo=True)
    d.text(cx, cy - 18, "每日一圈", fs=32, fill=NAVY,
           anchor="middle", weight="bold")
    d.text(cx, cy + 22, "20 个交易日", fs=26, fill=TEAL,
           anchor="middle", weight="bold")
    d.text(cx + 80, cy + 62, "电子盘 08:00–11:59", fs=26, fill=BLUE,
           anchor="middle", weight="bold")
    y = top + 352

    # ---- ③ 系统三层 ----
    top = sec(y, "3", "系统三层")
    # 三个框及其全部文字上移，缩小与本节标题的间距、拉开与第 ④ 块的距离
    # 间隔由 56 px 增至 72 px：允许“调用/驱动”按指定方向各外移 4 px 后，
    # 文字与相邻浅色块仍保持至少 6 px 净空。
    bar_y, bar_h, seg_gap = top, 80, 72
    seg_w = (PW - 2 * seg_gap) / 3
    segs = [
        ("HARNESS", "5 个脚本 · 无 AI 也能跑", "url(#gW1)", BLUE),
        ("LOOP", "12 步 × 每天 2 圈", "url(#gW2)", TEAL),
        ("GRAPH", "7 Agent · 5/7 真在跑", "url(#gW3)", AMBER),
    ]
    for i, (name, line1, wash, accent) in enumerate(segs):
        x = M + i * (seg_w + seg_gap)
        d.rect(x, bar_y, seg_w, bar_h, fill=wash, rx=6)
        d.rect(x, bar_y, 6, bar_h, fill=accent, rx=3)
        d.text(x + 18, bar_y + 26, name, fs=30, fill=accent,
               weight="bold", ls="2")
        d.text(x + 18, bar_y + 60, line1, fs=26, fill=NAVY, weight="bold")
        if i:
            ay = bar_y + bar_h / 2
            d.line(x - seg_gap + 14, ay, x - 30, ay, stroke=TEAL, sw=4)
            d.poly([(x - 30, ay - 9), (x - 12, ay), (x - 30, ay + 9)],
                   fill=TEAL)
            label_dx = -4 if i == 1 else 4
            d.text(x - seg_gap / 2 + label_dx, ay - 26,
                   ("调用", "驱动")[i - 1],
                   fs=26, fill=TEAL, anchor="middle", weight="bold")
    y = top + 12 + bar_h + 12

    # ---- ④ 评分与质量回路 ----
    top = sec(y, "4", "评分与质量回路")
    rib_y = top + 54
    stat_w = 200
    rib_w = PW - stat_w
    bx = M + 14
    cps = ["每日提交", "官方结算", "真值反推", "影子台账", "回归闸门"]
    n = len(cps)
    cp_xs = [bx + 40 + i * (rib_w - 110) / (n - 1) for i in range(n)]
    # 顶部/底部检查点标签先画，主横线随后压在其上，最后再把白色编号圆
    # 和数字补回最上层。这样轴线永远不会被文字或虚线箭头盖住。
    for i, t in enumerate(cps):
        x = cp_xs[i]
        if i % 2 == 0:
            d.text(x, rib_y - 44, t, fs=26, fill=NAVY,
                   anchor="middle", weight="bold")
        else:
            d.text(x, rib_y + 44, t, fs=26, fill=NAVY,
                   anchor="middle", weight="bold")
    stat_cx = bx + rib_w + 105
    d.text(stat_cx, rib_y - 10, "0", fs=44, fill=AMBER,
           anchor="middle", weight="bold")
    d.text(stat_cx, rib_y + 30, "个改动通过", fs=26, fill=NAVY,
           anchor="middle", weight="bold")
    d.text(stat_cx, rib_y + 60, "只登记", fs=26, fill=NAVY,
           anchor="middle", weight="bold")
    # 左右对称回线：两段镜像虚线从说明文字两侧起笔，文字处留空。
    # 整组下移 7 px，与上方“官方结算 / 影子台账”拉开打印净空。
    loop_drop = 7
    # 右段：从文字右缘向右，再抬到检查点 5 下方
    d.path("M%.1f,%.1f C%.1f,%.1f %.1f,%.1f %.1f,%.1f"
           % (bx + 662, rib_y + 90 + loop_drop,
              bx + 792, rib_y + 90 + loop_drop,
              bx + 862, rib_y + 60 + loop_drop,
              bx + 932, rib_y + 20 + loop_drop),
           stroke=TEAL, sw=1.8, dash="6 5")
    # 左段：从文字左缘向左，再抬到检查点 1 下方并带箭头
    d.path("M%.1f,%.1f C%.1f,%.1f %.1f,%.1f %.1f,%.1f"
           % (bx + 330, rib_y + 90 + loop_drop,
              bx + 200, rib_y + 90 + loop_drop,
              bx + 130, rib_y + 60 + loop_drop,
              bx + 60, rib_y + 20 + loop_drop),
           stroke=TEAL, sw=1.8, dash="6 5", marker=True)
    d.text(bx + rib_w / 2, rib_y + 90 + loop_drop, "结论只进台账与次日决策",
           fs=26, fill=TEAL, anchor="middle", weight="bold", halo=True)
    # 深蓝主横线与末端箭头最后压在文字和回线之上。
    d.rect(bx, rib_y - 4, rib_w - 10, 8, fill=TEAL, rx=4)
    d.poly([(bx + rib_w - 26, rib_y - 14), (bx + rib_w, rib_y),
            (bx + rib_w - 26, rib_y + 14)], fill=TEAL)
    # 白底编号圆和数字始终位于轴线最上层。
    for i, x in enumerate(cp_xs):
        d.circle(x, rib_y, 17, fill="#FFFFFF", stroke=NAVY, sw=2.5)
        # 26 px 数字的墨迹中心略高于文本框中心，保留 1 px 光学补偿。
        d.text(x, rib_y - 1, str(i + 1), fs=26, fill=NAVY,
               anchor="middle", weight="bold")
    y = top + 166

    d.h = int(y + 8)
    out = os.path.join(SRC_DIR, "flow_overview_report.svg")
    d.save(out)
    render(out, os.path.join(FIG_DIR, "flow_overview_report.png"))


# ================================================================ 图 11-1 因果链
def _causal_1028_redesign(stem):
    """10/28 坏卡因果链的重排版（1260 宽，报告 14cm 宽）。

    设计约束：报告正文区宽约 14.1cm，图按 14cm 置入；因此 1260 画布中
    1px 约等于 0.315pt。正文至少 28px（≈8.8pt），主要说明 30–32px，
    标题 38px，关键结果 56px。内容按「输入 → 防线 → 结果」三条阅读带组织。
    """
    W, H = 1260, 820
    d = Doc(W, H)
    M, X1 = 52, 1208

    def pill(cx, cy, text, fg, bg, fs=28):
        w = tw(text, fs) + 36
        d.rect(cx - w / 2, cy - 21, w, 42, fill=bg, stroke=fg, rx=21, sw=1.5)
        d.text(cx, cy, text, fs=fs, fill=fg, anchor="middle", weight="bold")
        return w

    def slab(x0, y, w, h, slot_cx, slot_w, fill, stroke, dash):
        d.rect(x0, y, w, h, fill=fill, stroke=stroke, rx=18, sw=2.2,
               dash=dash, shadow="sh")
        d.rect(slot_cx - slot_w / 2, y - 1.5, slot_w, h + 3,
               fill="#FFFFFF", stroke="none")
        d.line(slot_cx - slot_w / 2, y - 1, slot_cx - slot_w / 2, y + h + 1,
               stroke=stroke, sw=2.2, dash=dash)
        d.line(slot_cx + slot_w / 2, y - 1, slot_cx + slot_w / 2, y + h + 1,
               stroke=stroke, sw=2.2, dash=dash)

    def rounded_triangle(pts, radius=3.5):
        """凸三角形三顶点等半径圆角：沿两条邻边各收进 radius，再用二次曲线过顶点。"""
        q_in, q_out = [], []
        for i, (px, py) in enumerate(pts):
            prev_x, prev_y = pts[i - 1]
            next_x, next_y = pts[(i + 1) % 3]
            pv = math.hypot(prev_x - px, prev_y - py)
            nv = math.hypot(next_x - px, next_y - py)
            q_in.append((px + (prev_x - px) * radius / pv,
                         py + (prev_y - py) * radius / pv))
            q_out.append((px + (next_x - px) * radius / nv,
                          py + (next_y - py) * radius / nv))
        path = "M%.2f,%.2f" % q_out[0]
        for i in (1, 2, 0):
            path += " L%.2f,%.2f Q%.2f,%.2f %.2f,%.2f" % (
                q_in[i][0], q_in[i][1], pts[i][0], pts[i][1],
                q_out[i][0], q_out[i][1])
        d.path(path + " Z", fill=ORANGE, stroke="none")

    # ---- 题头 ----
    d.text(M, 44, "10/28 坏卡：污染在输入，不在卡面", fs=38, fill=NAVY,
           weight="bold")
    d.text(M, 84, "一张卡穿过三道防线，结果名次 3 → 14", fs=28, fill=MUTED)
    d.line(M, 108, X1, 108, stroke=RULE, sw=1.5)

    # ---- ① 输入 ----
    d.text(M, 132, "① 输入层", fs=26, fill=TEAL, weight="bold")
    d.text(M, 174, "锚点    Dec26 113.88", fs=32, fill=NAVY, weight="bold")
    d.text(M, 218, "小时线  Jan27 110.69", fs=32, fill=ORANGE, weight="bold")
    d.text(M, 256, "≠  a = −2.80%，信号反向", fs=28, fill=ORANGE,
           weight="bold")

    cx = 620
    d.rect(cx - 160, 126, 320, 150, fill="#FFFFFF", stroke=ORANGE, rx=14,
           sw=2.5, shadow="sh")
    d.text(cx, 158, "污染卡面", fs=26, fill=MUTED, anchor="middle")
    d.text(cx, 207, "112.60", fs=52, fill=ORANGE, anchor="middle",
           weight="bold")
    d.text(cx, 251, "跌 · −10%", fs=30, fill=MUTED, anchor="middle")
    # 线段末端收在箭头内部，避免横线从箭尖穿出
    d.line(391, 207, 425, 207, stroke=ORANGE, sw=4)
    arrow_pts = [(442, 207), (424, 194), (424, 220)]
    rounded_triangle(arrow_pts)

    # ---- ② 三道防线 ----
    d.text(M, 302, "② 三道防线", fs=26, fill=TEAL, weight="bold")
    slab_y = [330, 430, 530]
    SH, SW_ = 70, 150
    slab(100, slab_y[0], 1060, SH, cx, SW_, "#FFFFFF", ORANGE, "7 5")
    slab(100, slab_y[1], 1060, SH, cx, SW_, "#FFFFFF", ORANGE, "7 5")
    slab(100, slab_y[2], 1060, SH, cx, SW_, "#EAF2F8", BLUE, None)

    # 下落虚线放在防线之后，穿过三道白槽；箭头头部单独绘制以便整体加粗
    d.line(cx, 276, cx, 647, stroke=ORANGE, sw=5, dash="9 8")
    arrow_pts = [(cx, 671), (cx - 18, 646), (cx + 18, 646)]
    rounded_triangle(arrow_pts)

    labels = ["① 合约锁", "② 回退自证", "③ 卡面自检"]
    for y, lab in zip(slab_y, labels):
        d.text(130, y + SH / 2, lab, fs=32, fill=NAVY, weight="bold")

    # 右栏小标签统一居中到“名次”结果指标的中线
    status_cx = 940
    pill(status_cx, slab_y[0] + SH / 2, "当时未装", ORANGE, "#EAF2F8")
    w_no = tw("当时未装", 28) + 36
    w_fix = tw("10/29 补", 28) + 36
    pair_gap = 16
    pair_x0 = status_cx - (w_no + pair_gap + w_fix) / 2
    pill(pair_x0 + w_no / 2, slab_y[1] + SH / 2, "当时未装",
         ORANGE, "#EAF2F8")
    pill(pair_x0 + w_no + pair_gap + w_fix / 2,
         slab_y[1] + SH / 2, "10/29 补", GREEN, "#EAF2F8")
    pill(status_cx, slab_y[2] + SH / 2, "4 项全过 · 不查合约",
         BLUE, "#EAF2F8")

    # ---- ③ 结果 ----
    d.text(M, 632, "③ 结果", fs=26, fill=TEAL, weight="bold")
    metric_y = 668
    value_y = 708
    d.text(300, metric_y, "结算价", fs=24, fill=MUTED, anchor="middle")
    d.text(300, value_y, "115.32", fs=36, fill=NAVY, anchor="middle",
           weight="bold")
    d.text(510, metric_y, "单日 MAE", fs=24, fill=MUTED, anchor="middle")
    d.text(510, value_y, "2.72", fs=36, fill=NAVY, anchor="middle",
           weight="bold")
    d.text(720, metric_y, "综合分", fs=24, fill=MUTED, anchor="middle")
    d.text(720, value_y, "−2.0838", fs=56, fill=ORANGE, anchor="middle",
           weight="bold")
    d.text(940, metric_y, "名次", fs=24, fill=MUTED, anchor="middle")
    d.text(940, value_y, "3 → 14", fs=36, fill=ORANGE, anchor="middle",
           weight="bold")

    d.rect(100, 765, 1060, 50, fill="#EAF2F8", stroke=GREEN, rx=14, sw=1.8)
    d.text(630, 790, "若当时拦下：114.83  →  第 5（+1.90 分）",
           fs=30, fill=GREEN, anchor="middle", weight="bold")

    out = os.path.join(SRC_DIR, stem + ".svg")
    # 成品实测上留白 28、下留白 4（SVG 坐标）；内容上移 12 后上下各约 16。
    d.save(out, dy=-12)
    render(out, os.path.join(FIG_DIR, stem + ".png"))


def causal_1028_report():
    _causal_1028_redesign("flow_causal")


# ================================================================ 图 9-1 四道闸门
def gates_funnel():
    """参数改动的淘汰漏斗（图 9-1）。860×470 画布，16cm 下约 8.7cm 高。

    事实口径（make_figures.py fig6 / §11.8b）：8 个折价候选全部更差，
    全在「影子 ≥8 对 · 0 输」出局；B 方案当天被 483 天 PIT 复检撤回；
    最终 0 个通过 ⇒ 只登记、不改数值。
    """
    W, H = 860, 470
    d = Doc(W, H)
    M, X1 = 30, 830
    cx = 320

    def xl(y):
        return 150 + 130 * (y - 148) / 242

    def xr(y):
        return 490 - 130 * (y - 148) / 242

    # ---- 题头（左对齐） ----
    d.text(M, 28, "8 个折价候选过闸门：0 个通过", fs=21, fill=NAVY,
           weight="bold")
    d.text(M, 52, "判据全部预注册；8 个在「影子队列」出局，B 方案当天被 483 天复检撤回",
           fs=12, fill=MUTED)

    # ---- 8 个候选（两行 × 四列，短名） ----
    names = ["跌 kd→0.2", "涨 ku→0.6", "跌 kd→0.6", "跌 kd→0.7",
             "涨 ku→0.5", "报锚·跌侧", "报锚·涨侧", "全部报锚"]
    for i, nm in enumerate(names):
        row, col = divmod(i, 4)
        x, y = 164 + col * 80, 72 + row * 30
        d.rect(x, y, 72, 24, fill=BLUE_L, stroke=BLUE, rx=6, sw=1.2)
        d.text(x + 36, y + 12, nm, fs=11.5, fill=NAVY, anchor="middle")

    # ---- 漏斗主体 ----
    d.poly([(150, 148), (490, 148), (360, 390), (280, 390)],
           fill="#FFFFFF", stroke=RULE, sw=1.5)
    gates = [(188, "① 预注册判据", False),
             (228, "② 影子 ≥8 对 · 0 输", True),
             (269, "③ McNemar p<0.05", False),
             (309, "④ PIT 复检 483 天", True),
             (350, "⑤ 7 套回归 + 队长授权", False)]
    for gy, lab, kill in gates:
        col = ORANGE if kill else GRAY
        d.line(xl(gy) + 8, gy, xr(gy) - 8, gy, stroke=col, sw=1.5)
        d.text(xl(gy) - 8, gy, lab, fs=12, fill=(ORANGE if kill else NAVY),
               anchor="end", weight="bold" if kill else "normal")

    # ---- 8 个全出局：闸② + 滑道 + 登记筐（贴漏斗右侧） ----
    d.rect(cx - 60, 215, 120, 26, fill="#FFFFFF", stroke=ORANGE, rx=13, sw=1.2)
    d.text(cx, 228, "✗ 8 个全出局", fs=12, fill=ORANGE,
           anchor="middle", weight="bold")
    d.line(xr(228) + 2, 230, 556, 258, stroke=ORANGE, sw=2, dash="5 4",
           marker=True)
    d.rect(560, 226, 260, 68, fill=SAND, stroke=GRAY, rx=10, sw=1.2)
    d.text(690, 250, "只登记 · 不改数值", fs=13, fill=NAVY,
           anchor="middle", weight="bold")
    d.text(690, 274, "影子台账继续记账", fs=12, fill=MUTED, anchor="middle")

    # ---- B 方案：走到闸④被撤回 ----
    d.rect(395, 156, 30, 24, fill="#EAF2F8", stroke=AMBER, rx=5, sw=1.5)
    d.text(410, 168, "B", fs=13, fill=AMBER, anchor="middle", weight="bold")
    d.text(385, 168, "B 方案", fs=12, fill=AMBER, anchor="end", weight="bold")
    d.path("M410,180 C400,225 375,260 370,284", stroke=AMBER, sw=2, dash="5 4")
    d.line(362, 287, 378, 303, stroke=ORANGE, sw=2.4)
    d.line(378, 287, 362, 303, stroke=ORANGE, sw=2.4)
    d.text(415, 295, "当天撤回", fs=12, fill=ORANGE, anchor="start",
           weight="bold")

    # ---- 底部结论 ----
    d.text(cx, 420, "0 通过", fs=30, fill=ORANGE, anchor="middle", weight="bold")
    d.text(cx, 446, "没有一条改动能进生产卡面 · 全部只登记", fs=12,
           fill=MUTED, anchor="middle")

    out = os.path.join(SRC_DIR, "flow_gates.svg")
    d.save(out)
    render(out, os.path.join(FIG_DIR, "flow_gates.png"))


FIGURES = {"overview": flow_overview, "agents": agent_arch,
           "report": overview_report, "causal": causal_1028_report,
           "gates": gates_funnel, "anchor": anchor_state}


def main(argv):
    os.makedirs(SRC_DIR, exist_ok=True)
    os.makedirs(FIG_DIR, exist_ok=True)
    names = argv[1:] or list(FIGURES)
    for nm in names:
        if nm not in FIGURES:
            raise SystemExit("未知图：%s（可选：%s）" % (nm, ", ".join(FIGURES)))
        print("== %s ==" % nm)
        FIGURES[nm]()


if __name__ == "__main__":
    main(sys.argv)
