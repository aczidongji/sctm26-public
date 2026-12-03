const theme = require("./theme");
const { MX, centerY, chartPath, addFitImage, addHeader, addFooter, addHLine, addPill, addRoundedBar } = require("./helpers");

const slideConfig = {
  index: 16,
  type: "content",
  title: "预测账与仓位账分离：误差最大两日盈利最高",
};

function createSlide(pres) {
  const slide = pres.addSlide();
  slide.background = { color: theme.white };

  addHeader(slide, "附录 01 · 7 步仓位链与两本账解耦", slideConfig.title);

  // Vertically centered composition around Y = 4.10" (topY = 1.60" .. botY = 6.60")
  const totalH = 5.00;
  const topY = centerY(totalH); // 1.60"

  // Left 43%: Pure blue pill title + crisp 7-step horizontal hairline list
  addPill(pres, slide, "7 步防错仓位规则链", MX, topY, 2.65, 0.44, {
    fill: theme.navy,
    fontSize: 15,
    color: theme.white,
  });

  const steps = [
    ["1. 信号压缩", "20 日标准化动量压缩进有界区间"],
    ["2. 原始仓位", "仓位上限 0.40 控制最大敞口"],
    ["3. 波动缩放", "EWMA 动态缩放（下限 0.25）"],
    ["4. 迟滞滤波", "反号且更小时继承前值防换仓"],
    ["5. 地板保护", "绝对仓位低于 10% 取地板 ±10%"],
    ["6. 跳变接管", "涨超 2% 满档 +40%；跌侧 −10%"],
    ["7. 合规修正", "强制价仓同号（降级缩放 ×0.5）"],
  ];

  const rowStart = topY + 0.64;
  const rowStep = 0.62;
  addHLine(pres, slide, MX, rowStart, 5.40, { color: theme.navy, width: 1.2 });

  steps.forEach((s, idx) => {
    const sy = rowStart + idx * rowStep;
    const isKey = idx >= 5;
    if (isKey) {
      addRoundedBar(pres, slide, "", MX, sy + 0.04, 5.40, 0.54, {
        fill: theme.ice,
        rectRadius: 0.08,
      });
    }
    slide.addText(s[0], {
      x: MX + 0.10,
      y: sy + 0.04,
      w: 1.50,
      h: 0.54,
      fontFace: theme.fontCN,
      fontSize: 15.5,
      bold: true,
      color: isKey ? theme.blue : theme.navy,
      valign: "middle",
      margin: 0,
    });
    slide.addText(s[1], {
      x: MX + 1.66,
      y: sy + 0.04,
      w: 3.66,
      h: 0.54,
      fontFace: theme.fontCN,
      fontSize: 15,
      bold: isKey,
      color: isKey ? theme.navy : theme.steel,
      valign: "middle",
      margin: 0,
    });
    addHLine(pres, slide, MX, sy + 0.61, 5.40, {
      color: idx === steps.length - 1 ? theme.navy : theme.line,
      width: idx === steps.length - 1 ? 1.1 : 0.75,
    });
  });

  // Right 53%: Dual-axis chart + 1px divider + crisp single takeaway line
  addFitImage(slide, chartPath("chart_qa1_two_ledgers.png"), 6.28, topY, 6.40, 4.24);
  addHLine(pres, slide, 6.32, topY + 4.36, 6.36, { color: theme.line, width: 1.0 });
  slide.addText("仓位 × 真实涨跌结算：11/02、11/04 空头获最高收益", {
    x: 6.32,
    y: topY + 4.46,
    w: 6.36,
    h: 0.54,
    fontFace: theme.fontCN,
    fontSize: 15.5,
    bold: true,
    color: theme.gold,
    valign: "middle",
    margin: 0,
  });

  addFooter(slide, "答辩问答支撑 · 对应正文第 2.4 节与第 4.4 节 20 日台账明细", "附 1");

  slide.addNotes(
    "【问答备战 1】若评委问“为什么误差最大的两天收益最高”或“预测到仓位怎么映射”，直接切到此页展示 7 步仓位链与 20 日双轴图。"
  );

  return slide;
}

module.exports = { createSlide, slideConfig };
