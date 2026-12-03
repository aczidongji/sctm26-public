const theme = require("./theme");
const { MX, CONTENT_W, centerY, chartPath, addFitImage, addHeader, addFooter, addHLine } = require("./helpers");

const slideConfig = {
  index: 6,
  type: "content",
  title: "建模与报告近乎正交，离散度重塑有效权重",
};

function createSlide(pres) {
  const slide = pres.addSlide();
  slide.background = { color: theme.white };

  addHeader(slide, "05 · 复赛 160 队双重能力正交性与有效权重", slideConfig.title);

  // Vertically centered composition around Y = 4.10" (charts + 1px divider + single-line big summary)
  const topY = 1.38;

  addFitImage(slide, chartPath("chart_05a_model_vs_report.png"), 0.48, topY, 6.18, 4.58);
  addFitImage(slide, chartPath("chart_05b_variance_decomp.png"), 6.76, topY, 6.02, 4.58);

  addHLine(pres, slide, MX, topY + 4.70, CONTENT_W, { color: theme.line, width: 1.0 });

  slide.addText(
    [
      { text: "共享方差 ", options: { fontFace: theme.fontCN, fontSize: 20, bold: true, color: theme.steel } },
      { text: "7.8%", options: { fontFace: theme.fontNum, fontSize: 26, bold: true, color: theme.blue } },
      { text: "     ｜     报告占 ", options: { fontFace: theme.fontCN, fontSize: 20, bold: true, color: theme.steel } },
      { text: "56%–79%", options: { fontFace: theme.fontNum, fontSize: 26, bold: true, color: theme.gold } },
      { text: " 方差     ｜     前 16 强回归 ", options: { fontFace: theme.fontCN, fontSize: 20, bold: true, color: theme.steel } },
      { text: "1 : 1", options: { fontFace: theme.fontNum, fontSize: 26, bold: true, color: theme.navy } },
    ],
    {
      x: MX,
      y: topY + 4.80,
      w: CONTENT_W,
      h: 0.62,
      align: "center",
      valign: "middle",
      margin: 0,
    }
  );

  addFooter(slide, "数据来源：复赛 160 队全量总成绩及方差分解（含/不含 3 支 0 分队双口径）", "06 / 15");

  slide.addNotes(
    "【2:05-2:40 | 复赛发现③】来到复赛 160 队，方差分解揭示了更本质的结构：\n" +
    "第一，建模好不等于报告好——初赛总分与报告分共享方差只有 7.8%（r=+0.28），纯方向块与报告相关接近于 0。\n" +
    "第二，名义上初赛、报告各占 50%，但初赛分集中于 81–97 分，而报告在 0–93 充分展开，导致复赛总分方差中报告独立贡献了 56% 到 79%。而在头部前 16 强，有效极差重新回到 4.93 vs 4.75（约 1:1）共同决胜。另外单人队报告均值 83.87 高于多人队，也提示一人统稿叙事连贯的重要性。"
  );

  return slide;
}

module.exports = { createSlide, slideConfig };
