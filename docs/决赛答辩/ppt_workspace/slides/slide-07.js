const theme = require("./theme");
const { MX, centerY, chartPath, iconPath, addFitImage, addHeader, addFooter, addRoundedBar } = require("./helpers");

const slideConfig = {
  index: 7,
  type: "content",
  title: "大洗牌后的决赛 8 强：四种截然不同的通关原型",
};

function createSlide(pres) {
  const slide = pres.addSlide();
  slide.background = { color: theme.white };

  addHeader(slide, "06 · 决赛圈全匿名群像演化 (F1–F8)", slideConfig.title);

  // Composition 2/4 hybrid: Left 3 weak ice-blue + 1 strong #051C2C mini-bento column (36%) + Right trajectory chart (60%)
  const imgBox = addFitImage(slide, chartPath("chart_06_final8_trajectories.png"), 5.18, 1.50, 7.50, 5.20);

  const lw = 4.24;
  const weakH = 0.96;
  const heroH = 1.50;
  const gap = 0.18;
  const totalH = weakH * 3 + heroH + gap * 3; // 4.92"
  const topY = centerY(totalH, imgBox.centerY);

  const weakCards = [
    { key: "F4 · 锐刺押注型", desc: "单步突刺，回撤锁 0.43%", icon: iconPath("zap", "blue") },
    { key: "F1 · 均衡爬坡型", desc: "全程陡升，三项无短板", icon: iconPath("trending", "blue") },
    { key: "F2 / F3 / F6 / F7", desc: "报告 91–93 分高阶逆袭", icon: iconPath("file", "blue") },
  ];

  weakCards.forEach((c, idx) => {
    const cy = topY + idx * (weakH + gap);
    addRoundedBar(pres, slide, "", MX, cy, lw, weakH, {
      fill: theme.ice,
      rectRadius: 0.12,
    });
    // Pure line icon transparent on ice background (optically centered to 16pt CJK line)
    slide.addImage({
      path: c.icon,
      x: MX + 0.24,
      y: cy + 0.195,
      w: 0.22,
      h: 0.22,
    });
    // Strictly symmetric vertical padding inside card (top/bottom = 0.12")
    slide.addText(c.key, {
      x: MX + 0.56,
      y: cy + 0.12,
      w: lw - 0.80,
      h: 0.34,
      fontFace: theme.fontCN,
      fontSize: 16,
      bold: true,
      color: theme.blue,
      valign: "middle",
      margin: 0,
    });
    slide.addText(c.desc, {
      x: MX + 0.24,
      y: cy + 0.48,
      w: lw - 0.48,
      h: 0.36,
      fontFace: theme.fontCN,
      fontSize: 20,
      bold: true,
      color: theme.navy,
      valign: "middle",
      margin: 0,
    });
  });

  // 4th hero card: Deep Sea Blue #051C2C with gilded gold stat & pure-line shield icon
  const hy = topY + 3 * (weakH + gap);
  addRoundedBar(pres, slide, "", MX, hy, lw, heroH, {
    fill: theme.navy,
    rectRadius: 0.12,
  });
  slide.addImage({
    path: iconPath("shield", "goldDark"),
    x: MX + 0.24,
    y: hy + 0.460,
    w: 0.27,
    h: 0.27,
  });
  slide.addText(
    [
      { text: "我方 F5 · ", options: { fontFace: theme.fontCN, fontSize: 22, bold: true, color: theme.goldDark } },
      { text: "σ = 2.91", options: { fontFace: theme.fontNum, fontSize: 32, bold: true, color: theme.goldDark } },
    ],
    {
      x: MX + 0.59,
      y: hy + 0.24,
      w: lw - 0.83,
      h: 0.56,
      valign: "middle",
      margin: 0,
    }
  );
  slide.addText("官方期稳态全勤晋级", {
    x: MX + 0.24,
    y: hy + 0.86,
    w: lw - 0.48,
    h: 0.38,
    fontFace: theme.fontCN,
    fontSize: 20,
    bold: true,
    color: theme.white,
    valign: "middle",
    margin: 0,
  });

  addFooter(slide, "数据来源：全赛 19 份可用榜单轨迹与复赛成绩汇总（全部对手匿名脱敏）", "07 / 15");

  slide.addNotes(
    "【2:40-3:10 | 对手解码①】把决赛 8 强放回初赛 19 期轨迹，大洗牌一目了然：半数决赛队初赛在 20 名外，而初赛第 2 与第 4 却遗憾止步。\n" +
    "场上沉淀出四种通关原型：F4 锐刺押注型（单步 +8.31pp，回撤 0.43%）；F1 均衡爬坡型（σ=21.9 陡升无短板，复赛第 1）；F2/3/6/7 叙事逆袭型（凭 91–93 分报告跃迁）；以及我方 F5 稳态纪律型（官方期 σ=2.91 极稳、8/9 稳居前十，初赛#6 到复赛#5）。"
  );

  return slide;
}

module.exports = { createSlide, slideConfig };
