const theme = require("./theme");
const { centerY, chartPath, addFitImage, addHeader, addFooter, addHLine, addMetricRun } = require("./helpers");

const slideConfig = {
  index: 8,
  type: "content",
  title: "全场无全维满分队：长板定上限，短板定风险",
};

function createSlide(pres) {
  const slide = pres.addSlide();
  slide.background = { color: theme.white };

  addHeader(slide, "07 · 决赛 8 强四维结构热力矩阵", slideConfig.title);

  // Composition 4A (Flipped back): Left enlarged heatmap (65%) + Right strictly 3 large coordinates (31%)
  const imgBox = addFitImage(slide, chartPath("chart_07_final8_heatmap.png"), 0.52, 1.48, 8.28, 5.24);

  const rx = 9.16;
  const rw = 3.523;
  const blockH = 4.92;
  const topY = centerY(blockH, imgBox.centerY);

  // Coordinate 1
  slide.addText("19.73", {
    x: rx,
    y: topY,
    w: rw,
    h: 0.86,
    fontFace: theme.fontNum,
    fontSize: 56,
    bold: true,
    color: theme.blue,
    align: "right",
    valign: "bottom",
    margin: 0,
  });
  slide.addText("方向分列决赛第 2", {
    x: rx,
    y: topY + 0.90,
    w: rw,
    h: 0.38,
    fontFace: theme.fontCN,
    fontSize: 20,
    bold: true,
    color: theme.navy,
    align: "right",
    valign: "middle",
    margin: 0,
  });

  addHLine(pres, slide, rx, topY + 1.54, rw, { color: theme.line, width: 1.0 });

  // Coordinate 2
  slide.addText("38.01", {
    x: rx,
    y: topY + 1.78,
    w: rw,
    h: 0.86,
    fontFace: theme.fontNum,
    fontSize: 56,
    bold: true,
    color: theme.navy,
    align: "right",
    valign: "bottom",
    margin: 0,
  });
  slide.addText("纪律分稳居第一梯队", {
    x: rx,
    y: topY + 2.68,
    w: rw,
    h: 0.38,
    fontFace: theme.fontCN,
    fontSize: 20,
    bold: true,
    color: theme.navy,
    align: "right",
    valign: "middle",
    margin: 0,
  });

  addHLine(pres, slide, rx, topY + 3.32, rw, { color: theme.line, width: 1.0 });

  // Coordinate 3 (Unique Gold Accent on slide)
  addMetricRun(slide, "0.81", " 分", rx, topY + 3.56, rw, 0.86, {
    numSize: 56,
    unitSize: 22,
    color: theme.gold,
    align: "right",
  });
  slide.addText("距榜首分差（次席 0.14）", {
    x: rx,
    y: topY + 4.46,
    w: rw,
    h: 0.38,
    fontFace: theme.fontCN,
    fontSize: 20,
    bold: true,
    color: theme.gold,
    align: "right",
    valign: "middle",
    margin: 0,
  });

  addFooter(slide, "数据来源：决赛 8 强【1106】三板块加权分、复赛报告分及决赛起跑分差分解", "08 / 15");

  slide.addNotes(
    "【3:10-3:40 | 对手解码②】再看四维热力矩阵，决赛 8 强没有“全维满分队”：F8 价格双第 1 但用尽 4 天缺卡预算，F6 报告 93 满分却方向 MCC 为负。\n" +
    "反观我方坐标非常清晰：方向分 19.73 列决赛圈第 2，纪律分 38.01 稳居第一梯队，交易端对 5 支对手实现压制；我们也坦诚差距 77% 在报告、交易端在价格收益（37.12）。折算决赛起跑分，距第 2 只差 0.14 分，距第 1 也仅差 0.81 分。"
  );

  return slide;
}

module.exports = { createSlide, slideConfig };
