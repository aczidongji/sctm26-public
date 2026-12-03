const theme = require("./theme");
const { MX, centerY, iconPath, addHeader, addFooter, addHLine, addRoundedBar } = require("./helpers");

const slideConfig = {
  index: 11,
  type: "content",
  title: "20/20 全勤零连亏，如实披露 7-Agent 真实边界",
};

function createSlide(pres) {
  const slide = pres.addSlide();
  slide.background = { color: theme.white };

  addHeader(slide, "10 · 实盘纪律记录与多智能体真实状态", slideConfig.title);

  // Composition 2 (Asymmetric 3 Weak + 1 Strong Bento): vertically centered at Y = 4.10"
  const totalH = 4.68;
  const topY = centerY(totalH); // 1.76"

  // Left 38%: 3 equal compact #EDF3F9 glacier ice-blue bars locked to hero card top & bottom
  const lw = 4.55;
  const weakH = 1.40;
  const gap = 0.24; // 1.40*3 + 0.24*2 = 4.68"

  const weakModules = [
    { key: "数据 · 特征 · 预测 · 风控 Agent", val: "4 核心模块实战运行", kCol: theme.blue, icon: iconPath("cpu", "blue") },
    { key: "提交 Agent", val: "自动出卡，人工照抄", kCol: theme.blue, icon: iconPath("check_sq", "blue") },
    { key: "事件 LLM · 复检 Agent", val: "仅记影子，只告不退", kCol: theme.gold, icon: iconPath("eye", "gold") },
  ];

  weakModules.forEach((m, idx) => {
    const cy = topY + idx * (weakH + gap);
    addRoundedBar(pres, slide, "", MX, cy, lw, weakH, {
      fill: theme.ice,
      rectRadius: 0.12,
    });
    // Pure line icon transparent on ice card background (optically centered to 15pt CJK line)
    slide.addImage({
      path: m.icon,
      x: MX + 0.28,
      y: cy + 0.375,
      w: 0.22,
      h: 0.22,
    });
    // Symmetric top/bottom padding = 0.30" around 0.80" text block
    slide.addText(m.key, {
      x: MX + 0.58,
      y: cy + 0.30,
      w: lw - 0.82,
      h: 0.34,
      fontFace: theme.fontCN,
      fontSize: 15.0,
      bold: true,
      color: m.kCol,
      valign: "middle",
      margin: 0,
    });
    slide.addText(m.val, {
      x: MX + 0.28,
      y: cy + 0.70,
      w: lw - 0.56,
      h: 0.40,
      fontFace: theme.fontCN,
      fontSize: 22,
      bold: true,
      color: theme.navy,
      valign: "middle",
      margin: 0,
    });
  });

  // Right 60%: Single #051C2C Deep Sea Blue hero bento card with gilded gold hero metric
  const rx = 5.48;
  const rw = 7.20;
  addRoundedBar(pres, slide, "", rx, topY, rw, totalH, {
    fill: theme.navy,
    rectRadius: 0.14,
  });

  // Top & bottom padding inside hero card symmetrically ~0.68"
  slide.addText("20 / 20", {
    x: rx + 0.40,
    y: topY + 0.68,
    w: rw - 0.80,
    h: 1.00,
    fontFace: theme.fontNum,
    fontSize: 72,
    bold: true,
    color: theme.goldDark,
    align: "center",
    valign: "middle",
    margin: 0,
  });
  slide.addText("全勤有效提交，零缺卡零失误", {
    x: rx + 0.40,
    y: topY + 1.80,
    w: rw - 0.80,
    h: 0.44,
    fontFace: theme.fontCN,
    fontSize: 24,
    bold: true,
    color: theme.white,
    align: "center",
    valign: "middle",
    margin: 0,
  });

  addHLine(pres, slide, rx + 0.60, topY + 2.48, rw - 1.20, { color: theme.lineOnDark, width: 1.0 });

  const subKpis = [
    { num: "100%", unit: "", lbl: "正常交易占比" },
    { num: "1", unit: " 天", lbl: "最大连续亏损" },
    { num: "75.0%", unit: "", lbl: "盈利交易日占比" },
  ];
  const colW = (rw - 0.90) / 3; // 2.10"
  subKpis.forEach((sk, idx) => {
    const sx = rx + 0.45 + idx * colW;
    const runs = [
      { text: sk.num, options: { fontFace: theme.fontNum, fontSize: 38, bold: true, color: theme.white } },
    ];
    if (sk.unit) {
      runs.push({ text: sk.unit, options: { fontFace: theme.fontCN, fontSize: 18, bold: true, color: theme.white } });
    }
    slide.addText(runs, {
      x: sx,
      y: topY + 2.74,
      w: colW,
      h: 0.72,
      align: "center",
      valign: "bottom",
      margin: 0,
    });
    slide.addText(sk.lbl, {
      x: sx,
      y: topY + 3.54,
      w: colW,
      h: 0.40,
      fontFace: theme.fontCN,
      fontSize: 18,
      bold: true,
      color: theme.textOnDark,
      align: "center",
      valign: "middle",
      margin: 0,
    });
  });

  addFooter(slide, "数据来源：20 记分日只追加台账与 7-Agent 系统运行状态审计表", "11 / 15");

  slide.addNotes(
    "【4:30-4:50 | 我方策略②-上】算法定上限，工程纪律守底线。我们拿满 20/20 全勤与 100% 正常交易，把最大连亏锁死在 1 天，盈利日占比达 75%。\n" +
    "左侧 7-Agent 状态绝不虚构闭环：4 个核心建模与风控模块实战运行，提交 Agent 自动出卡后人工照抄，而新闻大模型事件 Agent 仅记影子、复检 Agent 只告不退——全部如实披露。"
  );

  return slide;
}

module.exports = { createSlide, slideConfig };
