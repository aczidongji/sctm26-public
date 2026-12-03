const theme = require("./theme");
const { MX, centerY, chartPath, addFitImage, addHeader, addFooter, addHLine, addRoundedBar } = require("./helpers");

const slideConfig = {
  index: 2,
  type: "content",
  title: "从 405 到 8：隐性出勤线先筛掉三分之一队伍",
};

function createSlide(pres) {
  const slide = pres.addSlide();
  slide.background = { color: theme.white };

  addHeader(slide, "01 · 赛场全景漏斗与实测规则", slideConfig.title);

  // Composition 1: Left tapering rounded funnel bars (46%) + Right D-4 chart (50%)
  const tiers = [
    { num: "405", unit: " 队", w: 3.12, fill: theme.ice, nCol: theme.navy, lbl: "初赛报名总规模", lCol: theme.navy },
    { num: "267", unit: " 队", w: 2.52, fill: theme.softBlue, nCol: theme.navy, lbl: "有效出勤入榜", lCol: theme.navy },
    { num: "160", unit: " 队", w: 1.98, fill: theme.blue, nCol: theme.white, lbl: "晋级复赛前 60%", lCol: theme.blue },
    { num: "8", unit: " 强", w: 1.48, fill: theme.navy, nCol: theme.goldDark, lbl: "现场决赛答辩", lCol: theme.gold },
  ];

  const barH = 0.88;
  const gap = 0.28;
  const totalH = tiers.length * barH + (tiers.length - 1) * gap; // 4.36"
  const startY = centerY(totalH); // 1.92"
  const railX = 3.98;

  tiers.forEach((t, idx) => {
    const sy = startY + idx * (barH + gap);
    const runs = [
      { text: t.num, options: { fontFace: theme.fontNum, fontSize: 32, bold: true, color: t.nCol } },
      { text: t.unit, options: { fontFace: theme.fontCN, fontSize: 16, bold: true, color: t.nCol } },
    ];
    addRoundedBar(pres, slide, runs, MX, sy, t.w, barH, {
      fill: t.fill,
      rectRadius: 0.22,
      align: "center",
      valign: "middle",
    });

    // Thin connector from narrowing bar edge to single left-aligned conclusion rail
    const barEnd = MX + t.w;
    if (railX - barEnd > 0.24) {
      addHLine(pres, slide, barEnd + 0.10, sy + barH / 2, railX - barEnd - 0.22, {
        color: theme.line,
        width: 1.0,
      });
    }

    slide.addText(t.lbl, {
      x: railX,
      y: sy,
      w: 2.35,
      h: barH,
      fontFace: theme.fontCN,
      fontSize: 20,
      bold: true,
      color: t.lCol,
      valign: "middle",
      margin: 0,
    });
  });

  // Right: D-4 attendance line chart vertically centered at Y = 4.10"
  addFitImage(slide, chartPath("chart_02_d_minus_4.png"), 6.46, 1.72, 6.22, 4.76);

  addFooter(slide, "数据来源：官方 9 份综合排名表 (10/27–11/06) 及《复赛成绩及决赛名单》160 队", "02 / 15");

  slide.addNotes(
    "【0:20-0:50 | 全局漏斗】先看赛场的四级筛选漏斗：405 支报名队伍里，138 队因有效提交不足变为 NA，267 队入榜；前 60% 即 160 队进复赛，最后剩下 8 支决赛队。\n" +
    "在盘点官方 9 份榜单时，细则写的是不少于 80% 出勤，但在前 8 份表里入榜最少天数严丝合缝等于 D−4、NA 最大等于 D−5，即实际执行“最多缺卡 4 天”，直到第 20 天才与 80% 重合。更意外的是，初赛前 10 里最终只有 3 支留在了决赛圈，半数席位由 20 名开外队伍夺得。"
  );

  return slide;
}

module.exports = { createSlide, slideConfig };
