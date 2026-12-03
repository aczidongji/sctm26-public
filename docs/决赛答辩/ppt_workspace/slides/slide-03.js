const theme = require("./theme");
const { centerY, chartPath, addFitImage, addHeader, addFooter, addHLine } = require("./helpers");

const slideConfig = {
  index: 3,
  type: "content",
  title: "方向判得准 ≠ 赚得多，全赛场相关仅 r = −0.051",
};

function createSlide(pres) {
  const slide = pres.addSlide();
  slide.background = { color: theme.white };

  addHeader(slide, "02 · 初赛 267 入榜队实证解构", slideConfig.title);

  // Composition 4A: Left scatter chart (60%) + Right strictly 2-layer KPI & enlarged block spread
  addFitImage(slide, chartPath("chart_03a_acc_vs_ret.png"), 0.52, 1.48, 7.36, 5.18);

  const rx = 8.42;
  const rw = 4.263;

  slide.addText("−0.051", {
    x: rx,
    y: 1.56,
    w: rw,
    h: 0.86,
    fontFace: theme.fontNum,
    fontSize: 64,
    bold: true,
    color: theme.gold,
    align: "right",
    valign: "bottom",
    margin: 0,
  });
  slide.addText("方向准度与收益无关", {
    x: rx,
    y: 2.48,
    w: rw,
    h: 0.40,
    fontFace: theme.fontCN,
    fontSize: 22,
    bold: true,
    color: theme.navy,
    align: "right",
    valign: "middle",
    margin: 0,
  });

  addHLine(pres, slide, rx, 3.04, rw, { color: theme.line, width: 1.0 });

  slide.addText("前 10 差在价格与纪律", {
    x: rx,
    y: 3.20,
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
  addFitImage(slide, chartPath("chart_03b_block_spread.png"), 7.26, 3.60, 5.423, 2.82, "right", "top");

  addFooter(slide, "数据来源：【1106】官方终榜 267 支有效入榜队（D=20）及前 10 名分块极差", "03 / 15");

  slide.addNotes(
    "【0:50-1:20 | 初赛发现①】第一个反常识发现：方向判得准，完全不等于赚得多。\n" +
    "在 267 支入榜队上，方向准确率与累计收益率相关系数只有 −0.051。同为 50% 准确率，我方收益 +2.08%，锐刺型 F4 做到 +17.42%；甚至有 30% 准确率却靠仓位幅度赚到 +9.75% 排进前 35 的反例。\n" +
    "把初赛前 10 拆成三大块后更清晰：方向维极差只有 1.24 分，真正拉开座次的，是价格+盈利（极差 5.23 分）与运维纪律（极差 3.91 分）。"
  );

  return slide;
}

module.exports = { createSlide, slideConfig };
