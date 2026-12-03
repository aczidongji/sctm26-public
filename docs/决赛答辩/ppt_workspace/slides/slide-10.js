const theme = require("./theme");
const { MX, centerY, chartPath, addFitImage, addHeader, addFooter, addHLine } = require("./helpers");

const slideConfig = {
  index: 10,
  type: "content",
  title: "唯一放行信号：涨侧 100% 延续，跌侧 0.4 折价",
};

function createSlide(pres) {
  const slide = pres.addSlide();
  slide.background = { color: theme.white };

  addHeader(slide, "09 · 亚洲电子盘非对称延续与仓位落地", slideConfig.title);

  // Composition 4B (Mirrored): Left strictly 2-layer asymmetric rules (34%) + Right enlarged error-bar chart
  const imgBox = addFitImage(slide, chartPath("chart_08_asian_signal.png"), 4.48, 1.38, 8.28, 5.42);
  const optCenterY = imgBox.centerY - 0.08;

  const lw = 3.96;
  const blockH = 3.82;
  const topY = centerY(blockH, optCenterY);

  slide.addText("+40%", {
    x: MX,
    y: topY,
    w: lw,
    h: 0.96,
    fontFace: theme.fontNum,
    fontSize: 68,
    bold: true,
    color: theme.gold,
    valign: "bottom",
    margin: 0,
  });
  slide.addText("涨超 2% 满档做多", {
    x: MX,
    y: topY + 1.04,
    w: lw,
    h: 0.42,
    fontFace: theme.fontCN,
    fontSize: 22,
    bold: true,
    color: theme.navy,
    valign: "middle",
    margin: 0,
  });

  addHLine(pres, slide, MX, topY + 1.88, 3.72, { color: theme.line, width: 1.0 });

  slide.addText("−10%", {
    x: MX,
    y: topY + 2.26,
    w: lw,
    h: 0.96,
    fontFace: theme.fontNum,
    fontSize: 68,
    bold: true,
    color: theme.blue,
    valign: "bottom",
    margin: 0,
  });
  slide.addText("跌超 2% 按 0.4 折价轻空", {
    x: MX,
    y: topY + 3.30,
    w: lw,
    h: 0.42,
    fontFace: theme.fontCN,
    fontSize: 22,
    bold: true,
    color: theme.navy,
    valign: "middle",
    margin: 0,
  });

  addFooter(slide, "数据来源：482 个有效决策日 95% 单侧置信下界与 10,000 次置换检验", "10 / 15");

  slide.addNotes(
    "【4:05-4:30 | 我方策略①-下】放大唯一放行的亚洲电子盘窗口（北京时间 08:00–11:59，合法位于 12:00 截稿前）：\n" +
    "在 482 天检验里，涨侧 a > +2.0% 历史上 20 次中 20 次 T+1 延续，95% 下界 86.1%（p<0.0001），因此采电子盘价并给满档 +40% 多仓；而跌侧延续率仅 65.2%，绝不盲目对称做空，而是按 0.4 折价修正价格、配 −10% 谨慎空仓。"
  );

  return slide;
}

module.exports = { createSlide, slideConfig };
