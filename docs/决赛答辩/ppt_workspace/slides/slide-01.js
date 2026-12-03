const theme = require("./theme");
const { MX, chartPath, addFitImage, addVLine, addHLine } = require("./helpers");

const slideConfig = {
  index: 1,
  type: "cover",
  title: "当统计建模遇上真实赛场",
};

function createSlide(pres) {
  const slide = pres.addSlide();
  slide.background = { color: theme.navy };

  // Quiet top category eyebrow
  slide.addText("2026 四川省大学生数据科学与统计建模竞赛 · 决赛 01 号开篇", {
    x: MX,
    y: 0.94,
    w: 6.45,
    h: 0.34,
    fontFace: theme.fontCN,
    fontSize: 13,
    bold: true,
    color: theme.mutedOnDark,
    valign: "middle",
    margin: 0,
  });

  // Main Title (Apple Keynote style: tight tracking, large PingFang SC Semibold/Bold)
  slide.addText("当统计建模遇上\n真实赛场", {
    x: MX,
    y: 1.54,
    w: 6.35,
    h: 1.85,
    fontFace: theme.fontCN,
    fontSize: 48,
    bold: true,
    charSpacing: -0.6,
    color: theme.white,
    lineSpacing: 58,
    valign: "middle",
    margin: 0,
  });

  // Subtitle
  slide.addText("405 支队伍的全景解剖与我们的克制解法", {
    x: MX,
    y: 3.54,
    w: 6.35,
    h: 0.44,
    fontFace: theme.fontCN,
    fontSize: 20,
    color: theme.textOnDark,
    valign: "middle",
    margin: 0,
  });

  addHLine(pres, slide, MX, 4.24, 6.00, { color: theme.lineOnDark, width: 0.9 });

  // 3 strictly equal centered editorial stat columns (2.00" each -> 6.00" total)
  const stats = [
    { num: "405", unit: " 队", lbl: "全程追踪样本", col: theme.white },
    { num: "20", unit: " 日", lbl: "19 份榜单校准", col: theme.midBlue },
    { num: "91.18", unit: " 分", lbl: "复赛第 5 · 稳态晋级", col: theme.goldDark },
  ];
  const colW = 2.00;
  stats.forEach((st, idx) => {
    const bx = MX + idx * colW;
    slide.addText(
      [
        { text: st.num, options: { fontFace: theme.fontNum, fontSize: 28, bold: true, color: st.col } },
        { text: st.unit, options: { fontFace: theme.fontCN, fontSize: 16, bold: true, color: st.col } },
      ],
      { x: bx, y: 4.46, w: colW, h: 0.52, align: "center", valign: "bottom", margin: 0 }
    );
    slide.addText(st.lbl, {
      x: bx,
      y: 5.04,
      w: colW,
      h: 0.30,
      fontFace: theme.fontCN,
      fontSize: 13,
      color: theme.mutedOnDark,
      align: "center",
      valign: "middle",
      margin: 0,
    });
    if (idx < 2) {
      addVLine(pres, slide, bx + colW, 4.54, 0.72, { color: theme.lineOnDark, width: 0.8 });
    }
  });

  // Simplified single-line presenter metadata block (keep 261 队, remove ID & bottom venue line)
  slide.addText("261 队 ｜ 西南财经大学 · 熊懿平 等", {
    x: MX,
    y: 6.18,
    w: 6.45,
    h: 0.38,
    fontFace: theme.fontCN,
    fontSize: 16,
    bold: true,
    color: theme.white,
    valign: "middle",
    margin: 0,
  });

  // Right floating cover visual directly on #051C2C canvas (vertically centered)
  addFitImage(slide, chartPath("chart_01_cover_art.png"), 6.96, 0.56, 5.82, 6.42);

  slide.addNotes(
    "【0:00-0:20 | 开篇定调】各位评委老师、参赛同学们好！我们是来自西南财经大学的 261 队（队号 ID 711504137）。\n" +
    "作为今天第一支上台展示的队伍，我们不想只讲一份传统的单队模型报告。过去一个多月里，我们不仅给布伦特原油建了模，还把这场 405 支队伍共同参与的真实竞赛本身，做了一次全景统计解剖。今天，我们先带大家看清整片赛场，再汇报我们的克制解法。"
  );

  return slide;
}

module.exports = { createSlide, slideConfig };
