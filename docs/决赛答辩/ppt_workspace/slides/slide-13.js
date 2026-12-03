const theme = require("./theme");
const { MX, centerY, iconPath, addHeader, addFooter, addHLine, addVLine, addPillWithIcon, addMetricRun } = require("./helpers");

const slideConfig = {
  index: 13,
  type: "content",
  title: "跳出单队视角：给原油风控与多维评测两条冷思考",
};

function createSlide(pres) {
  const slide = pres.addSlide();
  slide.background = { color: theme.white };

  addHeader(slide, "12 · 产业迁移与统计方法论反思", slideConfig.title);

  // Composition 3 Variant: Strictly mirror-symmetric centered dual columns around X = 6.666"
  const totalH = 4.46;
  const topY = centerY(totalH); // 1.87"

  addVLine(pres, slide, 6.666, topY, totalH, { color: theme.line, width: 1.0 });

  const cw = 5.56;
  const lx = MX;     // center = 3.43"
  const rx = 7.123;  // center = 9.903"
  const pillW = 3.60;

  // Top Pills centered inside their respective columns with white line icons
  addPillWithIcon(pres, slide, iconPath("compass", "white"), "01 · 给企业原油套保实践", lx + (cw - pillW) / 2, topY, pillW, 0.48, {
    fill: theme.blue,
    fontSize: 16,
    color: theme.white,
  });
  addPillWithIcon(pres, slide, iconPath("sliders", "white"), "02 · 给多维复合评测体系", rx + (cw - pillW) / 2, topY, pillW, 0.48, {
    fill: theme.navy,
    fontSize: 16,
    color: theme.white,
  });

  // Row 1 (matched baselines across both columns, centered)
  const r1NumY = topY + 0.82;
  const r1TxtY = topY + 1.72;

  slide.addText("$7.35 / $8.73", {
    x: lx,
    y: r1NumY,
    w: cw,
    h: 0.80,
    fontFace: theme.fontNum,
    fontSize: 44,
    bold: true,
    color: theme.gold,
    align: "center",
    valign: "bottom",
    margin: 0,
  });
  slide.addText("预测仓位分账，大误差高赚", {
    x: lx,
    y: r1TxtY,
    w: cw,
    h: 0.42,
    fontFace: theme.fontCN,
    fontSize: 21,
    bold: true,
    color: theme.navy,
    align: "center",
    valign: "middle",
    margin: 0,
  });

  slide.addText("56% – 79%", {
    x: rx,
    y: r1NumY,
    w: cw,
    h: 0.80,
    fontFace: theme.fontNum,
    fontSize: 44,
    bold: true,
    color: theme.gold,
    align: "center",
    valign: "bottom",
    margin: 0,
  });
  slide.addText("组内标准化对齐有效权重", {
    x: rx,
    y: r1TxtY,
    w: cw,
    h: 0.42,
    fontFace: theme.fontCN,
    fontSize: 21,
    bold: true,
    color: theme.navy,
    align: "center",
    valign: "middle",
    margin: 0,
  });

  // Mid row dividers centered inside each column
  const lineW = 4.60;
  addHLine(pres, slide, lx + (cw - lineW) / 2, topY + 2.44, lineW, { color: theme.line, width: 1.0 });
  addHLine(pres, slide, rx + (cw - lineW) / 2, topY + 2.44, lineW, { color: theme.line, width: 1.0 });

  // Row 2 (matched baselines across both columns, centered)
  const r2NumY = topY + 2.74;
  const r2TxtY = topY + 3.64;

  slide.addText("−15.5% ~ +50.1%", {
    x: lx,
    y: r2NumY,
    w: cw,
    h: 0.80,
    fontFace: theme.fontNum,
    fontSize: 40,
    bold: true,
    color: theme.blue,
    align: "center",
    valign: "bottom",
    margin: 0,
  });
  slide.addText("高噪短窗下防错胜于黑箱", {
    x: lx,
    y: r2TxtY,
    w: cw,
    h: 0.42,
    fontFace: theme.fontCN,
    fontSize: 21,
    bold: true,
    color: theme.navy,
    align: "center",
    valign: "middle",
    margin: 0,
  });

  addMetricRun(slide, "0.0158", " 分", rx, r2NumY, cw, 0.80, {
    numSize: 44,
    unitSize: 22,
    color: theme.blue,
    align: "center",
    valign: "bottom",
  });
  slide.addText("打分粒度匹配紧边界密度", {
    x: rx,
    y: r2TxtY,
    w: cw,
    h: 0.42,
    fontFace: theme.fontCN,
    fontSize: 21,
    bold: true,
    color: theme.navy,
    align: "center",
    valign: "middle",
    margin: 0,
  });

  addFooter(slide, "基于 20 个记分日台账、19 个历史同构窗口及 160 队边界敏感性反演", "13 / 15");

  slide.addNotes(
    "【5:05-5:30 | 升华洞察】听到 5 分钟提示音后，我们提炼两条对实战与评测都有价值的冷思考：\n" +
    "给企业原油风控：必须把点预测账和仓位决策账分开算（11/02、11/04 误差最大反而赚到 +0.763%、+0.867%），在 19 个历史十月窗跨度达 −15.5% 到 +50.1% 的体制下，PIT 对齐与可审计防错胜过复杂黑箱。\n" +
    "给多维复合评测：当两维度方差相差 2.3 倍以上（标准差约 1.5 倍）时，先做组内 Z-score 标准化，并匹配 0.5 分打分粒度与 0.0158 分的紧边界，可让模型深度与表达高度实现更均衡映射。"
  );

  return slide;
}

module.exports = { createSlide, slideConfig };
