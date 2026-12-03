const theme = require("./theme");
const { centerY, chartPath, addFitImage, addHeader, addFooter, addHLine } = require("./helpers");

const slideConfig = {
  index: 17,
  type: "content",
  title: "为何不拉满杠杆？19 窗跨度 65 百分点且样本外衰减",
};

function createSlide(pres) {
  const slide = pres.addSlide();
  slide.background = { color: theme.white };

  addHeader(slide, "附录 02 · 体制依赖与反过拟合冻结", slideConfig.title);

  // Composition 4A (Mirrored from Slide 16): Left dual-panel chart (56%) + Right 3 strictly 2-layer large arguments (39%)
  const imgBox = addFitImage(slide, chartPath("chart_qa2_regime.png"), 0.56, 1.50, 7.00, 5.20);
  const optCenterY = imgBox.centerY - 0.04;

  const rx = 7.86;
  const rw = 4.82;
  const blockH = 4.66;
  const topY = centerY(blockH, optCenterY);

  const args = [
    {
      kpi: "−15.5% ~ +50.1%",
      title: "19 窗强体制依赖，不可外推",
      col: theme.gold,
    },
    {
      kpi: "收益 ×4 = 尾亏 ×4",
      title: "373 天重放：+6.04% 伴 −2.05%",
      col: theme.blue,
    },
    {
      kpi: "衰减 31% – 53%",
      title: "10/19 果断冻结参数防过拟合",
      col: theme.navy,
    },
  ];

  args.forEach((a, idx) => {
    const ay = topY + idx * 1.66;
    slide.addText(a.kpi, {
      x: rx,
      y: ay,
      w: rw,
      h: 0.68,
      fontFace: theme.fontCN,
      fontSize: 34,
      bold: true,
      color: a.col,
      valign: "bottom",
      margin: 0,
    });
    slide.addText(a.title, {
      x: rx,
      y: ay + 0.74,
      w: rw,
      h: 0.40,
      fontFace: theme.fontCN,
      fontSize: 20,
      bold: true,
      color: theme.navy,
      valign: "middle",
      margin: 0,
    });
    if (idx < 2) {
      addHLine(pres, slide, rx, ay + 1.38, rw, { color: theme.line, width: 1.0 });
    }
  });

  addFooter(slide, "答辩问答支撑 · 对应正文第 3 章 320 组反事实与 19 个历史同构窗口", "附 2");

  slide.addNotes(
    "【问答备战 2】若评委问“为什么看到 F4 收益 17.4% 却不加大杠杆或调优到收官”，切此页展示 19 窗离散度、4 倍杠杆尾亏与跨表反事实衰减。"
  );

  return slide;
}

module.exports = { createSlide, slideConfig };
