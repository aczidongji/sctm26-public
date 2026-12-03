const theme = require("./theme");
const { MX, centerY, chartPath, addFitImage, addHeader, addFooter, addHLine, addMetricRun } = require("./helpers");

const slideConfig = {
  index: 4,
  type: "content",
  title: "56 队同轨撞车，25 队因离散同值集体位移",
};

function createSlide(pres) {
  const slide = pres.addSlide();
  slide.background = { color: theme.white };

  addHeader(slide, "03 · 同质信号集群与排名挤压噪声", slideConfig.title);

  // Composition 4B (Mirrored): Left strictly 2-layer naked KPIs (35%) + Right cluster chart (61%)
  const imgBox = addFitImage(slide, chartPath("chart_04a_clusters.png"), 5.14, 1.50, 7.54, 5.20);
  const optCenterY = imgBox.centerY - 0.08;

  const lw = 4.20;
  const blockH = 3.82;
  const topY = centerY(blockH, optCenterY);

  addMetricRun(slide, "56", " 队", MX, topY, lw, 0.96, {
    numSize: 68,
    unitSize: 24,
    color: theme.gold,
  });
  slide.addText("9 期准确率完全同轨", {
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

  addHLine(pres, slide, MX, topY + 1.88, 3.85, { color: theme.line, width: 1.0 });

  addMetricRun(slide, "25", " 队", MX, topY + 2.26, lw, 0.96, {
    numSize: 68,
    unitSize: 24,
    color: theme.blue,
  });
  slide.addText("离散同值单日跌 23 位", {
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

  addFooter(slide, "数据来源：全 405 队 9 份官方表轨迹聚类及 11/05→11/06 离散同值带实测", "04 / 15");

  slide.addNotes(
    "【1:20-1:45 | 初赛发现②-上】动态追踪 9 份官方表后，我们看到两个显著的结构噪声：\n" +
    "第一，56 队同轨撞车——整整 56 支队伍 9 期准确率完全一致，前三大同轨簇合计 90 队，说明大量队伍共用公共朴素基准。\n" +
    "第二，25 队集体同值位移——由于天数比指标重离散化，11/05 到 11/06 同值队伍仅多错一天便从第 24 名滑落第 47 名。看透这一点，才不会被单日榜单抖动吓退。"
  );

  return slide;
}

module.exports = { createSlide, slideConfig };
