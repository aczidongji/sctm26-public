const theme = require("./theme");
const { addFooter, addHLine } = require("./helpers");

const slideConfig = {
  index: 15,
  type: "closing",
  title: "感谢聆听 · 敬请指正",
};

function createSlide(pres) {
  const slide = pres.addSlide();
  slide.background = { color: theme.navy };

  // Strictly horizontally & vertically centered closing composition
  slide.addText("2026 四川省大学生数据科学与统计建模竞赛 · 决赛答辩", {
    x: 1.50,
    y: 1.96,
    w: 10.333,
    h: 0.36,
    fontFace: theme.fontCN,
    fontSize: 15,
    bold: true,
    color: theme.mutedOnDark,
    align: "center",
    valign: "middle",
    margin: 0,
  });

  slide.addText("感谢聆听 · 敬请指正", {
    x: 1.20,
    y: 2.58,
    w: 10.933,
    h: 1.18,
    fontFace: theme.fontCN,
    fontSize: 52,
    bold: true,
    charSpacing: -0.5,
    color: theme.white,
    align: "center",
    valign: "middle",
    margin: 0,
  });

  slide.addText("261 队 · ID 711504137 ｜ 西南财经大学 · 熊懿平 等", {
    x: 1.50,
    y: 3.96,
    w: 10.333,
    h: 0.46,
    fontFace: theme.fontCN,
    fontSize: 21,
    bold: true,
    color: theme.goldDark,
    align: "center",
    valign: "middle",
    margin: 0,
  });

  addHLine(pres, slide, 4.166, 4.78, 5.00, { color: theme.lineOnDark, width: 1.0 });

  slide.addText("全量数据经 5 套脚本 53 项硬断言复核（误差 < 10⁻¹³），随时接受现场核验", {
    x: 1.50,
    y: 5.08,
    w: 10.333,
    h: 0.40,
    fontFace: theme.fontCN,
    fontSize: 15.5,
    color: theme.textOnDark,
    align: "center",
    valign: "middle",
    margin: 0,
  });

  addFooter(slide, "后附 3 页答辩问答支撑", "15 / 15", { dark: true });

  slide.addNotes(
    "【5:45-5:50 准时收口】谢谢各位专家老师！我们的汇报到此结束，请各位评委指正。（留足 10 秒余量，绝不触碰 6:00 停止铃）"
  );

  return slide;
}

module.exports = { createSlide, slideConfig };
