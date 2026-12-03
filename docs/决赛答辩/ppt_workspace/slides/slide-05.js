const theme = require("./theme");
const { centerY, chartPath, addFitImage, addHeader, addFooter, addHLine, addMetricRun } = require("./helpers");

const slideConfig = {
  index: 5,
  type: "content",
  title: "一次两连亏扣 1.54 分，高达邻名分差的 6 倍",
};

function createSlide(pres) {
  const slide = pres.addSlide();
  slide.background = { color: theme.white };

  addHeader(slide, "04 · 名次制下的非线性重罚效应", slideConfig.title);

  // Composition 4A (Flipped back): Left enlarged bar chart (62%) + Right strictly 2-layer naked KPIs (34%)
  const imgBox = addFitImage(slide, chartPath("chart_04b_streak_cost.png"), 0.58, 1.50, 7.62, 5.20);
  const optCenterY = imgBox.centerY - 0.08;

  const rx = 8.56;
  const rw = 4.123;
  const blockH = 3.82;
  const topY = centerY(blockH, optCenterY);

  addMetricRun(slide, "−1.54", " 分", rx, topY, rw, 0.96, {
    numSize: 64,
    unitSize: 24,
    color: theme.gold,
    align: "right",
  });
  slide.addText("多 1 次两连亏即扣分", {
    x: rx,
    y: topY + 1.04,
    w: rw,
    h: 0.42,
    fontFace: theme.fontCN,
    fontSize: 22,
    bold: true,
    color: theme.navy,
    align: "right",
    valign: "middle",
    margin: 0,
  });

  addHLine(pres, slide, rx, topY + 1.88, rw, { color: theme.line, width: 1.0 });

  addMetricRun(slide, "≈ 6", " 倍", rx, topY + 2.26, rw, 0.96, {
    numSize: 64,
    unitSize: 24,
    color: theme.blue,
    align: "right",
  });
  slide.addText("远超邻名分差，避错至上", {
    x: rx,
    y: topY + 3.30,
    w: rw,
    h: 0.42,
    fontFace: theme.fontCN,
    fontSize: 22,
    bold: true,
    color: theme.navy,
    align: "right",
    valign: "middle",
    margin: 0,
  });

  addFooter(slide, "数据来源：【1106】官方终榜最大连续亏损天数与邻名加权总分差实测核算", "05 / 15");

  slide.addNotes(
    "【1:45-2:05 | 初赛发现②-下】更震撼的是名次制规则下的非线性重罚：在最大连续亏损天数这一项上，从连亏 1 天变成 2 天，单项排名就从第 49 跌到第 204，直接扣掉 1.54 分！\n" +
    "对比一下，我方与前一名、后一名全部分差一共才 0.24 到 0.26 分——一次两连亏的代价足足是邻名分差的 6 倍。在这样的机制下，死守避错纪律远比微调预测点位更有价值。"
  );

  return slide;
}

module.exports = { createSlide, slideConfig };
