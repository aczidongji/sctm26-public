const theme = require("./theme");
const { MX, centerY, iconPath, addHeader, addFooter, addHLine, addVLine, addPill, addPillWithIcon, addRoundedBar } = require("./helpers");

const slideConfig = {
  index: 18,
  type: "content",
  title: "53 项自动断言兜底复现，严守四条推论边界",
};

function createSlide(pres) {
  const slide = pres.addSlide();
  slide.background = { color: theme.white };

  addHeader(slide, "附录 03 · 可复现工程管线与推论边界", slideConfig.title);

  // Vertically centered composition around Y = 4.10" (topY = 1.66" .. botY = 6.54")
  const totalH = 4.88;
  const topY = centerY(totalH); // 1.66"

  addVLine(pres, slide, 6.84, topY, totalH, { color: theme.line, width: 1.0 });

  // Left 48%: Pill title + clean ice-header 4-row McKinsey blue table
  const lx = MX;
  const lw = 5.96;
  addPillWithIcon(pres, slide, iconPath("terminal", "white"), "5 套验证脚本 · 53 项硬断言", lx, topY, 3.48, 0.44, {
    fill: theme.blue,
    fontSize: 15,
    color: theme.white,
  });

  const hdrY = topY + 0.68;
  addRoundedBar(pres, slide, "", lx, hdrY, lw, 0.48, {
    fill: theme.ice,
    rectRadius: 0.08,
  });
  slide.addText("脚本文件", { x: lx + 0.12, y: hdrY, w: 2.38, h: 0.48, fontFace: theme.fontCN, fontSize: 15, bold: true, color: theme.navy, valign: "middle", margin: 0 });
  slide.addText("断言", { x: lx + 2.52, y: hdrY, w: 0.72, h: 0.48, fontFace: theme.fontCN, fontSize: 15, bold: true, color: theme.navy, align: "center", valign: "middle", margin: 0 });
  slide.addText("核心验证（误差 < 10⁻¹³）", { x: lx + 3.30, y: hdrY, w: 2.62, h: 0.48, fontFace: theme.fontCN, fontSize: 15, bold: true, color: theme.navy, valign: "middle", margin: 0 });

  const scripts = [
    ["analyze_opponents.py", "10 项", "12 项 Z 分公式误差 7.1e-14", theme.blue],
    ["analyze_semifinal.py", "13 项", "50/50 误差 9.9e-14 (终榜)", theme.blue],
    ["analyze_fairness.py", "9 项", "双口径方差分解与千次扰动", theme.blue],
    ["two_rivals + rest (.py)", "21 项", "决赛 8 强分项及分差全拆解", theme.gold],
  ];

  scripts.forEach((s, idx) => {
    const sy = hdrY + 0.56 + idx * 0.88;
    slide.addText(s[0], {
      x: lx + 0.12,
      y: sy,
      w: 2.38,
      h: 0.72,
      fontFace: theme.fontNum,
      fontSize: 13.5,
      bold: true,
      color: theme.navy,
      valign: "middle",
      margin: 0,
    });
    slide.addText(s[1], {
      x: lx + 2.52,
      y: sy,
      w: 0.72,
      h: 0.72,
      fontFace: theme.fontCN,
      fontSize: 15,
      bold: true,
      color: s[3],
      align: "center",
      valign: "middle",
      margin: 0,
    });
    slide.addText(s[2], {
      x: lx + 3.30,
      y: sy,
      w: 2.62,
      h: 0.72,
      fontFace: theme.fontCN,
      fontSize: 14,
      color: theme.steel,
      valign: "middle",
      margin: 0,
    });
    addHLine(pres, slide, lx, sy + 0.80, lw, {
      color: idx === scripts.length - 1 ? theme.navy : theme.line,
      width: idx === scripts.length - 1 ? 1.2 : 0.75,
    });
  });

  // Right 46%: Pill title + 4 pill-badged 1-sentence inference boundaries aligned vertically
  const rx = 7.16;
  const rw = 5.52;
  addPillWithIcon(pres, slide, iconPath("shield", "white"), "严格恪守的四条统计推论边界", rx, topY, 3.56, 0.44, {
    fill: theme.navy,
    fontSize: 15,
    color: theme.white,
  });

  const bounds = [
    ["01", theme.gold, "能力正交 ≠ 评审偏差：", "低相关仅证独立，公平须凭过程信度。"],
    ["02", theme.blue, "扰动模拟 ≠ 实测波动：", "σ=0.5/1.0 仅测紧边界离散敏感性。"],
    ["03", theme.blue, "D−4 为实测归纳：", "9 表全中，非红头规则且不外推决赛。"],
    ["04", theme.navy, "收益跃升 ≠ 真实杠杆：", "F4 单步 +8.31pp 源于结果反推。"],
  ];

  bounds.forEach((b, idx) => {
    const by = topY + 0.76 + idx * 1.04;
    // Pill vertically aligned with row center (row h = 0.80, pill h = 0.36 -> by + 0.22)
    addPill(pres, slide, b[0], rx, by + 0.22, 0.56, 0.36, {
      fill: b[1],
      fontFace: theme.fontNum,
      fontSize: 14,
      color: theme.white,
    });

    slide.addText(
      [
        { text: b[2], options: { fontFace: theme.fontCN, fontSize: 16.5, bold: true, color: b[1] } },
        { text: b[3], options: { fontFace: theme.fontCN, fontSize: 16.5, bold: true, color: theme.navy } },
      ],
      {
        x: rx + 0.72,
        y: by,
        w: rw - 0.72,
        h: 0.80,
        valign: "middle",
        margin: 0,
      }
    );
    if (idx < bounds.length - 1) {
      addHLine(pres, slide, rx, by + 0.92, rw, { color: theme.line, width: 0.75 });
    }
  });

  addFooter(slide, "答辩问答支撑 · 5 套脚本 53 项断言全通过，全部推论严格限定证据边界", "附 3");

  slide.addNotes(
    "【问答备战 3】若专家追问全局发现的统计边界、样本代表性或脚本复现性，切到此页逐条核验。"
  );

  return slide;
}

module.exports = { createSlide, slideConfig };
