const theme = require("./theme");
const { MX, addHeader, addFooter } = require("./helpers");

const slideConfig = {
  index: 14,
  type: "content",
  title: "给接下来 7 场精彩答辩的“观赛坐标系”",
};

function createSlide(pres) {
  const slide = pres.addSlide();
  slide.background = { color: theme.navy };

  addHeader(slide, "13 · 01 号开篇 · 全局定位收束", slideConfig.title, { dark: true });

  // Left 58%: Clean 2x2 vector crosshair plane centered vertically around Y = 4.10"
  const leftX = MX;
  const topY = 1.66;
  const planeW = 7.12;
  const planeH = 4.88; // top 1.66 + bottom 6.54 -> center 4.10"
  const cx = leftX + planeW / 2;
  const cy = topY + planeH / 2; // 4.10"

  // Crosshair Axes in crisp McKinsey dark-surface blue
  slide.addShape(pres.shapes.LINE, {
    x: leftX + 0.12,
    y: cy,
    w: planeW - 0.24,
    h: 0,
    line: { color: "2E5475", width: 1.5 },
  });
  slide.addShape(pres.shapes.LINE, {
    x: cx,
    y: topY + 0.36,
    w: 0,
    h: planeH - 0.72,
    line: { color: "2E5475", width: 1.5 },
  });

  // Axis End Labels
  slide.addText("↑ 报告叙事占优（90–93 分）", {
    x: cx - 1.90,
    y: topY,
    w: 3.80,
    h: 0.32,
    fontFace: theme.fontCN,
    fontSize: 15,
    bold: true,
    color: theme.midBlue,
    align: "center",
    valign: "middle",
    margin: 0,
  });
  slide.addText("↓ 实盘交易占优（初赛前 6）", {
    x: cx - 1.90,
    y: topY + planeH - 0.32,
    w: 3.80,
    h: 0.32,
    fontFace: theme.fontCN,
    fontSize: 15,
    bold: true,
    color: theme.mutedOnDark,
    align: "center",
    valign: "middle",
    margin: 0,
  });
  slide.addText("← 弹性爆发", {
    x: leftX,
    y: cy - 0.42,
    w: 1.90,
    h: 0.32,
    fontFace: theme.fontCN,
    fontSize: 15,
    bold: true,
    color: theme.mutedOnDark,
    valign: "middle",
    margin: 0,
  });
  slide.addText("稳态底盘 →", {
    x: leftX + planeW - 1.90,
    y: cy - 0.42,
    w: 1.90,
    h: 0.32,
    fontFace: theme.fontCN,
    fontSize: 15,
    bold: true,
    color: theme.midBlue,
    align: "right",
    valign: "middle",
    margin: 0,
  });

  // 3 Quiet Rival Quadrants
  const quads = [
    { x: leftX + 0.25, y: topY + 0.82, t: "叙事逆袭型象限", s: "F2 / F3 / F6 / F7" },
    { x: cx + 0.32, y: topY + 0.82, t: "均衡全能型象限", s: "F1 · 稳步爬坡" },
    { x: leftX + 0.25, y: cy + 0.72, t: "锐刺押注型象限", s: "F4 · 高弹性爆发" },
  ];
  quads.forEach((q) => {
    slide.addText(q.t, {
      x: q.x,
      y: q.y,
      w: 2.95,
      h: 0.36,
      fontFace: theme.fontCN,
      fontSize: 18,
      bold: true,
      color: theme.textOnDark,
      align: "center",
      valign: "middle",
      margin: 0,
    });
    slide.addText(q.s, {
      x: q.x,
      y: q.y + 0.40,
      w: 2.95,
      h: 0.30,
      fontFace: theme.fontCN,
      fontSize: 14.5,
      color: theme.mutedOnDark,
      align: "center",
      valign: "middle",
      margin: 0,
    });
  });

  // Glowing Gilded Gold Coordinate for Our Team (Bottom Right Quadrant — sole gold focal point)
  slide.addShape(pres.shapes.OVAL, {
    x: cx + 1.46,
    y: cy + 0.50,
    w: 0.68,
    h: 0.68,
    fill: { color: theme.goldDark, transparency: 78 },
    line: { color: theme.goldDark, width: 1.6 },
  });
  slide.addShape(pres.shapes.OVAL, {
    x: cx + 1.66,
    y: cy + 0.70,
    w: 0.28,
    h: 0.28,
    fill: { color: theme.goldDark },
    line: { type: "none" },
  });
  slide.addText("我方 261 队 (F5)", {
    x: cx + 0.36,
    y: cy + 1.30,
    w: 2.88,
    h: 0.38,
    fontFace: theme.fontCN,
    fontSize: 19,
    bold: true,
    color: theme.goldDark,
    align: "center",
    valign: "middle",
    margin: 0,
  });
  slide.addText("统计诚实 · 全勤稳态", {
    x: cx + 0.36,
    y: cy + 1.70,
    w: 2.88,
    h: 0.32,
    fontFace: theme.fontCN,
    fontSize: 15,
    color: theme.white,
    align: "center",
    valign: "middle",
    margin: 0,
  });

  // Right 35%: Strictly centered 3 monumental manifesto lines around Y = 4.10"
  const manifesto = [
    { txt: "405 队全景已铺开", col: theme.white, y: 2.72 },
    { txt: "20 日纪律守底线", col: theme.white, y: 3.78 },
    { txt: "静待 7 强各展锋芒", col: theme.goldDark, y: 4.84 },
  ];
  manifesto.forEach((m) => {
    slide.addText(m.txt, {
      x: 8.32,
      y: m.y,
      w: 4.36,
      h: 0.64,
      fontFace: theme.fontCN,
      fontSize: 32,
      bold: true,
      charSpacing: -0.4,
      color: m.col,
      valign: "middle",
      margin: 0,
    });
  });

  addFooter(slide, "261 队 · ID 711504137 · 01 号开篇定调", "14 / 15", { dark: true });

  slide.addNotes(
    "【5:30-5:45 | 首场定调收束】最后 15 秒，作为 01 号开篇队伍，我们把 405 队博弈的全景观赛坐标系铺在这里。接下来还有 7 支强队将从锐刺押注、均衡爬坡、高分叙事等象限展开精彩答卷；而我们 261 队守住的是统计诚实与全勤工程底线。"
  );

  return slide;
}

module.exports = { createSlide, slideConfig };
