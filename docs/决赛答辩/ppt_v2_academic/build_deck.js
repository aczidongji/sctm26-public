#!/usr/bin/env node
"use strict";

const path = require("path");
const pptxgen = require("pptxgenjs");

const ROOT = path.resolve(__dirname, "..", "..", "..");
const REPORT_FIGS = path.join(ROOT, "docs", "报告", "figures");
const LOCAL_CHARTS = path.join(__dirname, "charts");
const OUT_PPTX = path.join(ROOT, "docs", "决赛答辩", "711504137-熊懿平-决赛答辩.pptx");

// Strict NBER / AFA / AQR Monochrome Palette (6-char uppercase, NO '#')
const C = {
  white: "FFFFFF",
  navy: "1F4E79",   // Primary Deep Academic Blue
  steel: "5B84B1",  // Secondary Steel Blue
  ink: "1A1A1A",    // Charcoal Ink
  dark: "333333",   // Readable Secondary Ink
  gray: "666666",   // Muted Gray (subtitles, footnotes, captions, page numbers)
  line: "D9E1E8",   // Hairline Divider Gray
  hair: "E8EEF3",   // Subtle group separator inside booktabs tables
};

const FONT_ZH = "Microsoft YaHei";
const FONT_EN = "Arial";
const FONT_CODE = "Consolas";

// Helper: NBER/AFA Academic chrome (NO left vertical bar, 0.5pt hairline underline)
function addPageChrome(slide, pres, titleText, pageNum, totalPages = 10, marginX = 0.65) {
  slide.background = { color: C.white };
  const usableW = 13.333 - 2 * marginX;

  slide.addText(titleText, {
    x: marginX, y: 0.34, w: usableW, h: 0.56,
    fontFace: FONT_ZH, fontSize: 26, bold: true, color: C.ink,
    align: "left", valign: "middle", margin: 0,
  });

  slide.addShape(pres.shapes.LINE, {
    x: marginX, y: 1.02, w: usableW, h: 0,
    line: { color: C.line, width: 0.5 },
  });

  slide.addText(`${pageNum} / ${totalPages}`, {
    x: 11.40, y: 7.02, w: 1.28, h: 0.30,
    fontFace: FONT_EN, fontSize: 12, color: C.gray,
    align: "right", valign: "middle", margin: 0,
  });
}

// Helper: true LaTeX booktabs borders (pure white bg, zero vertical borders, zero zebra)
function booktabsBorders(rowIdx, totalRows, groupBreaks = []) {
  const none = { type: "none" };
  const topHeavy = { pt: 1.5, color: C.navy };
  const hdrBot = { pt: 0.75, color: C.navy };
  const grpThin = { pt: 0.4, color: C.hair };
  const botHeavy = { pt: 1.5, color: C.navy };

  const top = rowIdx === 0 ? topHeavy : none;
  let bottom = none;
  if (rowIdx === 0) {
    bottom = hdrBot;
  } else if (rowIdx === totalRows - 1) {
    bottom = botHeavy;
  } else if (groupBreaks.includes(rowIdx)) {
    bottom = grpThin;
  }
  return [top, none, bottom, none];
}

// Helper: code token run (Consolas, bodySize - 1pt, preserved underscore)
function codeRun(name, bodyPt = 14, color = C.navy, bold = false) {
  return {
    text: name,
    options: { fontFace: FONT_CODE, fontSize: bodyPt - 1, color, bold },
  };
}

// Helper: inline math italic letter + optional subscript
function mathRun(sym, sub = null, bodyPt = 16, color = C.ink) {
  const runs = [{ text: sym, options: { fontFace: FONT_EN, fontSize: bodyPt, italic: true, color } }];
  if (sub !== null) {
    runs.push({ text: sub, options: { fontFace: FONT_EN, fontSize: bodyPt, italic: true, subscript: true, color } });
  }
  return runs;
}

// Slide 1: Cover
function buildSlide1(pres) {
  const slide = pres.addSlide();
  slide.background = { color: C.white };

  slide.addText("布伦特原油 T+1 日结算价预测与目标仓位决策", {
    x: 0.90, y: 2.20, w: 11.53, h: 0.90,
    fontFace: FONT_ZH, fontSize: 38, bold: true, color: C.ink,
    align: "left", valign: "middle", margin: 0,
  });

  slide.addText("2026 年四川省大学生数据科学与统计建模竞赛决赛答辩", {
    x: 0.90, y: 3.24, w: 11.20, h: 0.48,
    fontFace: FONT_ZH, fontSize: 20, color: C.gray,
    align: "left", valign: "middle", margin: 0,
  });

  slide.addShape(pres.shapes.LINE, {
    x: 0.90, y: 4.12, w: 1.10, h: 0,
    line: { color: C.navy, width: 1.5 },
  });

  slide.addText([
    { text: "261 队", options: { bold: true, color: C.navy } },
    { text: "（ID 711504137）  ｜  西南财经大学  ｜  熊懿平 等", options: { color: C.dark } },
  ], {
    x: 0.90, y: 4.56, w: 11.20, h: 0.46,
    fontFace: FONT_ZH, fontSize: 16.5, align: "left", valign: "middle", margin: 0,
  });
}

// Slide 2: 任务与评分结构
function buildSlide2(pres) {
  const slide = pres.addSlide();
  addPageChrome(slide, pres, "任务与评分结构", 2, 10, 0.58);

  const rawRows = [
    ["评估维度", "包含指标（共 12 项）", "权重", "评分与排名口径"],
    ["方向分类（4 项）", "Accuracy、Macro-F1、Weighted-F1、MCC", "20%", "由预测价 ±1% 偏离派生，名次映射"],
    ["预测误差（2 项）", "MAE 改进率、RMSE 改进率", "20%", "相对照抄基准锚点计算改进幅度"],
    ["交易收益（2 项）", "累计收益率、盈利交易日占比", "20%", "仓位乘以市场实际收益逐日复利"],
    ["回撤控制（2 项）", "最大回撤、最大连续亏损天数", "20%", "越低越优，名次映射至 60–100 分"],
    ["提交合规（2 项）", "有效提交占比、正常交易占比", "20%", "80% 出勤资格线叠加价仓同向约束"],
  ];

  const tableRows = rawRows.map((row, rIdx) => {
    const isHdr = rIdx === 0;
    const borders = booktabsBorders(rIdx, rawRows.length, []);
    return row.map((cell, cIdx) => ({
      text: cell,
      options: {
        fontFace: FONT_ZH,
        fontSize: isHdr ? 18 : 16.5,
        bold: isHdr || cIdx === 0,
        color: isHdr ? C.navy : C.ink,
        fill: { color: C.white },
        align: cIdx === 2 ? "right" : "left",
        valign: "middle",
        margin: [4, 4, 4, 4],
        border: borders,
      },
    }));
  });

  slide.addTable(tableRows, {
    x: 0.58, y: 1.36, w: 12.17,
    colW: [2.16, 5.12, 0.76, 4.13],
    rowH: [0.54, 0.62, 0.62, 0.62, 0.62, 0.62],
    autoPage: false,
  });

  const cols = [
    {
      lead: "双值提交机制",
      body: "每日仅提交次日结算价与目标仓位",
      x: 0.58, w: 3.82,
    },
    {
      lead: "派生方向约束",
      body: "方向标签由预测价 ±1% 偏离自动派生",
      x: 4.56, w: 3.92,
    },
    {
      lead: "核心评分矛盾",
      body: "预测更准未必高收益，合规与风控同等关键",
      x: 8.64, w: 4.11,
    },
  ];

  cols.forEach((col) => {
    slide.addText([
      { text: col.lead, options: { bold: true, fontSize: 18, color: C.navy, breakLine: true } },
      { text: col.body, options: { fontSize: 15.2, color: C.ink } },
    ], {
      x: col.x, y: 5.34, w: col.w, h: 1.00,
      fontFace: FONT_ZH, lineSpacing: 26,
      align: "left", valign: "top", margin: 0,
    });
  });

  slide.addText([
    { text: "单项名次映射公式为 ", options: { color: C.gray } },
    ...mathRun("Z", "j", 12, C.gray),
    { text: " = 60 + 40 × (max − rank) / (max − min)，并列取最小名次，12 项加权汇总为综合总分。", options: { color: C.gray } },
  ], {
    x: 0.58, y: 6.64, w: 10.70, h: 0.36,
    fontFace: FONT_ZH, fontSize: 12, align: "left", valign: "middle", margin: 0,
  });
}

// Slide 3: 可逐日复算的决策链
function buildSlide3(pres) {
  const slide = pres.addSlide();
  slide.background = { color: C.white };

  slide.addText("可逐日复算的决策链", {
    x: 0.65, y: 0.34, w: 4.90, h: 0.56,
    fontFace: FONT_ZH, fontSize: 26, bold: true, color: C.ink,
    align: "left", valign: "middle", margin: 0,
  });

  slide.addShape(pres.shapes.LINE, {
    x: 0.65, y: 1.02, w: 4.75, h: 0,
    line: { color: C.line, width: 0.5 },
  });

  const principles = [
    { lead: "严格信息边界", body: "仅用 12:00 前公开数据，杜绝未来函数" },
    { lead: "落定基准锚点", body: "采用伦敦已落定结算价代理" },
    { lead: "单自由度调参", body: "每次仅改单一维度，改前配对复检" },
    { lead: "只追加审计链", body: "全链路追加留痕，支持任意日重放" },
  ];

  principles.forEach((p, idx) => {
    const py = 1.42 + idx * 1.36;
    slide.addText([
      { text: p.lead, options: { bold: true, fontSize: 19, color: C.navy, breakLine: true } },
      { text: p.body, options: { fontSize: 16.5, color: C.ink } },
    ], {
      x: 0.65, y: py, w: 4.80, h: 1.06,
      fontFace: FONT_ZH, lineSpacing: 26,
      align: "left", valign: "top", margin: 0,
    });
    if (idx < principles.length - 1) {
      slide.addShape(pres.shapes.LINE, {
        x: 0.65, y: py + 1.18, w: 4.75, h: 0,
        line: { color: C.hair, width: 0.5 },
      });
    }
  });

  // Right diagram preserved unchanged (flow_overview_report.png, ratio 0.9481)
  slide.addImage({
    path: path.join(REPORT_FIGS, "flow_overview_report.png"),
    x: 5.72, y: 0.20, w: 6.561, h: 6.92,
  });

  slide.addText("3 / 10", {
    x: 11.40, y: 7.02, w: 1.28, h: 0.30,
    fontFace: FONT_EN, fontSize: 12, color: C.gray,
    align: "right", valign: "middle", margin: 0,
  });
}

// Slide 4: 价格层策略
function buildSlide4(pres) {
  const slide = pres.addSlide();
  addPageChrome(slide, pres, "价格层策略", 4, 10, 0.55);

  slide.addShape(pres.shapes.LINE, {
    x: 7.12, y: 1.28, w: 0, h: 5.58,
    line: { color: C.line, width: 0.5 },
  });

  // Left column
  slide.addText([
    { text: "经 19 年（4,790 交易日）检验，日频动量系数设为 ", options: { color: C.ink } },
    ...mathRun("k", null, 17.5, C.ink),
    { text: " = 0", options: { color: C.ink } },
  ], {
    x: 0.55, y: 1.34, w: 6.38, h: 0.42,
    fontFace: FONT_ZH, fontSize: 17.5, align: "left", valign: "middle", margin: 0,
  });

  // eq_slide4_base.png: 2909x193 (ratio 15.0725) -> w=6.10, h=0.405
  slide.addImage({
    path: path.join(LOCAL_CHARTS, "eq_slide4_base.png"),
    x: 0.62, y: 1.92, w: 6.10, h: 0.405,
  });

  slide.addText([
    { text: "北京时间 08:00–11:59 亚洲电子盘偏离 ", options: { color: C.ink } },
    ...mathRun("a", null, 17.5, C.ink),
    { text: " 实施非对称修正", options: { color: C.ink } },
  ], {
    x: 0.55, y: 2.58, w: 6.38, h: 0.42,
    fontFace: FONT_ZH, fontSize: 17.5, align: "left", valign: "middle", margin: 0,
  });

  // eq_slide4_asian.png: 3165x1178 (ratio 2.6868) -> w=5.90, h=2.196
  slide.addImage({
    path: path.join(LOCAL_CHARTS, "eq_slide4_asian.png"),
    x: 0.62, y: 3.14, w: 5.90, h: 2.196,
  });

  slide.addShape(pres.shapes.LINE, {
    x: 0.55, y: 5.52, w: 6.38, h: 0,
    line: { color: C.hair, width: 0.5 },
  });

  // Reconciled per Annot 1: price layer vs +/-2% position jump threshold
  slide.addText([
    { text: "价格层涨侧全区间取 ", options: { color: C.dark } },
    ...mathRun("k", "u", 14.8, C.dark),
    { text: " = 1.0（即电子盘价）、跌侧取 ", options: { color: C.dark } },
    ...mathRun("k", "d", 14.8, C.dark),
    { text: " = 0.4；±2% 为仓位跳变阈值：482 天重放中 ", options: { color: C.dark } },
    ...mathRun("a", null, 14.8, C.dark),
    { text: " > +2% 共 20 次全部延续（95% 下界 86.1%）触发满档，", options: { color: C.dark } },
    ...mathRun("a", null, 14.8, C.dark),
    { text: " < −2% 延续率 65.2% 轻空应对。", options: { color: C.dark } },
  ], {
    x: 0.55, y: 5.68, w: 6.40, h: 1.30,
    fontFace: FONT_ZH, fontSize: 14.8, lineSpacing: 22.5,
    align: "left", valign: "top", margin: 0,
  });

  // Right column: 3 funnel boxes
  slide.addShape(pres.shapes.RECTANGLE, {
    x: 7.38, y: 1.28, w: 5.40, h: 1.16,
    fill: { color: C.white },
    line: { color: C.navy, width: 1.0 },
  });
  slide.addText([
    { text: "11 项候选日频信号", options: { bold: true, fontSize: 19, color: C.navy, breakLine: true } },
    { text: "技术、跨市场、宏观与跳空（4,790 日 PIT 对齐）", options: { fontSize: 15.5, color: "444444" } },
  ], {
    x: 7.44, y: 1.28, w: 5.28, h: 1.16,
    fontFace: FONT_ZH, align: "center", valign: "middle", lineSpacing: 24, margin: 0,
  });

  slide.addShape(pres.shapes.LINE, {
    x: 10.08, y: 2.44, w: 0, h: 0.28,
    line: { color: C.steel, width: 1.0, endArrowType: "triangle" },
  });

  slide.addShape(pres.shapes.RECTANGLE, {
    x: 7.48, y: 2.72, w: 5.20, h: 1.46,
    fill: { color: C.white },
    line: { color: C.navy, width: 1.0 },
  });
  slide.addText([
    { text: "四关统计筛选检验", options: { bold: true, fontSize: 19, color: C.navy, breakLine: true } },
    { text: "全样本 ", options: { fontSize: 15.5, color: "444444" } },
    { text: "|", options: { fontFace: FONT_EN, fontSize: 15.5, color: "444444" } },
    ...mathRun("t", null, 15.5, "444444"),
    { text: "| > 2.6、子样本同向", options: { fontFace: FONT_ZH, fontSize: 15.5, color: "444444", breakLine: true } },
    { text: "10 月窗 ", options: { fontSize: 15.5, color: "444444" } },
    { text: "|", options: { fontFace: FONT_EN, fontSize: 15.5, color: "444444" } },
    ...mathRun("t", null, 15.5, "444444"),
    { text: "| > 2、去 1% 极值稳健", options: { fontFace: FONT_ZH, fontSize: 15.5, color: "444444" } },
  ], {
    x: 7.54, y: 2.72, w: 5.08, h: 1.46,
    fontFace: FONT_ZH, align: "center", valign: "middle", lineSpacing: 24, margin: 0,
  });

  slide.addShape(pres.shapes.LINE, {
    x: 10.08, y: 4.18, w: 0, h: 0.28,
    line: { color: C.steel, width: 1.0, endArrowType: "triangle" },
  });

  // Per Annot 2: "11 项全部否决，权重置零"
  slide.addShape(pres.shapes.RECTANGLE, {
    x: 7.58, y: 4.46, w: 5.00, h: 1.18,
    fill: { color: C.white },
    line: { color: C.steel, width: 1.0, dashType: "dash" },
  });
  slide.addText([
    { text: "11 项全部否决，权重置零", options: { bold: true, fontSize: 19, color: C.navy, breakLine: true } },
    { text: "RSS 与 LLM 仅记入影子台账，不进入提交值", options: { fontSize: 15.5, color: "444444" } },
  ], {
    x: 7.64, y: 4.46, w: 4.88, h: 1.18,
    fontFace: FONT_ZH, align: "center", valign: "middle", lineSpacing: 24, margin: 0,
  });

  slide.addShape(pres.shapes.LINE, {
    x: 7.38, y: 5.84, w: 5.40, h: 0,
    line: { color: C.hair, width: 0.5 },
  });
  slide.addText("有效输入仅保留基准锚点、零动量项与亚洲电子盘跳变。", {
    x: 7.38, y: 6.00, w: 5.40, h: 0.72,
    fontFace: FONT_ZH, fontSize: 17, lineSpacing: 24, color: C.ink,
    align: "left", valign: "top", margin: 0,
  });
}

// Slide 5: 仓位层与尾部保护
function buildSlide5(pres) {
  const slide = pres.addSlide();
  addPageChrome(slide, pres, "仓位层与尾部保护", 5, 10, 0.48);

  const steps = [
    {
      title: "1 原始信号",
      sub: [...mathRun("s", null, 14, C.gray), { text: " = 0.5×动量", options: { fontSize: 14, color: C.gray } }],
    },
    {
      title: "2 仓位上限",
      sub: [
        codeRun("cap", 14, C.navy),
        { text: "·tanh(0.5", options: { fontSize: 14, color: C.gray } },
        ...mathRun("s", null, 14, C.gray),
        { text: ")", options: { fontSize: 14, color: C.gray } },
      ],
    },
    {
      title: "3 波动缩放",
      sub: [
        { text: "EWMA", options: { fontFace: FONT_EN, fontSize: 14, color: C.gray, breakLine: true } },
        { text: "波动定标", options: { fontSize: 14, color: C.gray } },
      ],
    },
    {
      title: "4 最低地板",
      sub: [
        { text: "低于 ", options: { fontSize: 14, color: C.gray } },
        codeRun("minpos", 14, C.navy),
        { text: "", options: { fontSize: 14, breakLine: true } },
        { text: "取 ±0.10", options: { fontSize: 14, color: C.gray } },
      ],
    },
    {
      title: "5 跳变接管",
      sub: [
        { text: "涨 +0.40", options: { fontSize: 14, color: C.gray, breakLine: true } },
        { text: "跌 −0.10", options: { fontSize: 14, color: C.gray } },
      ],
    },
    {
      title: "6 同号与降级",
      sub: [
        codeRun("w_fix", 14, C.navy),
        { text: " 与", options: { fontSize: 14, color: C.gray, breakLine: true } },
        codeRun("cap_mult", 14, C.navy),
      ],
    },
  ];

  // 6 boxes across 12.373": boxW=1.954, gap=0.13 -> 6*1.954 + 5*0.13 = 12.374
  const boxW = 1.954, boxH = 1.32, gap = 0.13, by = 1.24;
  steps.forEach((st, i) => {
    const bx = 0.48 + i * (boxW + gap);
    slide.addShape(pres.shapes.RECTANGLE, {
      x: bx, y: by, w: boxW, h: boxH,
      fill: { color: C.white },
      line: { color: C.navy, width: 1.0 },
    });
    slide.addText([
      { text: st.title, options: { bold: true, fontSize: 16.5, color: C.navy, breakLine: true } },
      ...st.sub,
    ], {
      x: bx + 0.04, y: by, w: boxW - 0.08, h: boxH,
      fontFace: FONT_ZH, align: "center", valign: "middle", lineSpacing: 22, margin: 0,
    });
    if (i < steps.length - 1) {
      slide.addShape(pres.shapes.LINE, {
        x: bx + boxW, y: by + boxH / 2, w: gap, h: 0,
        line: { color: C.steel, width: 1.0, endArrowType: "triangle" },
      });
    }
  });

  // Per Annot 3: clarify 6-step compressed view (hyst = 0 disabled in-season)
  slide.addText([
    { text: "仓位链压缩视图（报告正文原为七步，赛中已关闭迟滞 ", options: { color: C.gray } },
    codeRun("hyst = 0", 12.5, C.navy),
    { text: "，此处省略迟滞步）", options: { color: C.gray } },
  ], {
    x: 0.48, y: 2.63, w: 12.373, h: 0.28,
    fontFace: FONT_ZH, fontSize: 12.5, align: "center", valign: "middle", margin: 0,
  });

  // Parameter strip
  slide.addShape(pres.shapes.LINE, {
    x: 0.48, y: 2.98, w: 12.373, h: 0,
    line: { color: C.line, width: 0.5 },
  });
  slide.addText([
    { text: "关键冻结参数    ", options: { bold: true, color: C.ink } },
    codeRun("cap = 0.40", 18.5, C.navy, true),
    { text: "   ｜   ", options: { color: C.line } },
    codeRun("minpos = 0.10", 18.5, C.navy, true),
    { text: "   ｜   涨侧满档 ", options: { color: C.ink } },
    { text: "+0.40", options: { bold: true, color: C.navy } },
    { text: "   ｜   跌侧轻空 ", options: { color: C.ink } },
    { text: "−0.10", options: { bold: true, color: C.navy } },
  ], {
    x: 0.48, y: 3.03, w: 12.373, h: 0.48,
    fontFace: FONT_ZH, fontSize: 18.5, align: "center", valign: "middle", margin: 0,
  });
  slide.addShape(pres.shapes.LINE, {
    x: 0.48, y: 3.56, w: 12.373, h: 0,
    line: { color: C.line, width: 0.5 },
  });

  // Lower left: core risk controls
  slide.addText("核心风控机制", {
    x: 0.48, y: 3.84, w: 5.75, h: 0.36,
    fontFace: FONT_ZH, fontSize: 17.5, bold: true, color: C.navy,
    align: "left", valign: "middle", margin: 0,
  });

  slide.addText([
    { text: "地板死区兜底", options: { bold: true, fontSize: 17.5, color: C.navy, breakLine: true } },
    { text: "|", options: { fontFace: FONT_EN, fontSize: 15.5, color: C.ink } },
    ...mathRun("s", null, 15.5, C.ink),
    { text: "| < 0.511 恒输出 ±10%（占 78.6% 交易日），", options: { fontSize: 15.5, color: C.ink, breakLine: true } },
    { text: "守住正常交易", options: { fontSize: 15.5, color: C.ink } },
  ], {
    x: 0.48, y: 4.42, w: 5.85, h: 1.15,
    fontFace: FONT_ZH, lineSpacing: 24,
    align: "left", valign: "top", margin: 0,
  });

  slide.addText([
    { text: "同号合规修正", options: { bold: true, fontSize: 17.5, color: C.navy, breakLine: true } },
    { text: "通过 ", options: { fontSize: 16, color: C.ink } },
    codeRun("w_fix", 16, C.navy),
    { text: " 强制仓位不逆预测价方向，防止合规失分", options: { fontSize: 16, color: C.ink } },
  ], {
    x: 0.48, y: 5.94, w: 5.75, h: 0.95,
    fontFace: FONT_ZH, lineSpacing: 24,
    align: "left", valign: "top", margin: 0,
  });

  // Lower right: 4-state grid + dual-column lock
  slide.addText([
    { text: "四态锚点状态机（降级乘数 ", options: { bold: true, fontSize: 17.5, color: C.navy } },
    codeRun("cap_mult", 17.5, C.navy, true),
    { text: "）", options: { bold: true, fontSize: 17.5, color: C.navy } },
  ], {
    x: 6.50, y: 3.84, w: 6.35, h: 0.36,
    fontFace: FONT_ZH, align: "left", valign: "middle", margin: 0,
  });

  const states = [
    { code: "OK", desc: "正常", mult: "×1.0" },
    { code: "REVIEW", desc: "复核", mult: "×1.0" },
    { code: "STALE", desc: "兜底", mult: "×0.5" },
    { code: "BLOCK", desc: "停手", mult: "人工介入" },
  ];

  const stW = 6.35 / 4;
  states.forEach((st, idx) => {
    const sx = 6.50 + idx * stW;
    const sy = 4.38;
    slide.addShape(pres.shapes.RECTANGLE, {
      x: sx, y: sy, w: stW, h: 1.36,
      fill: { color: C.white },
      line: { color: C.navy, width: 0.9 },
    });
    const thirdLine = idx < 3
      ? { text: st.mult, options: { fontFace: FONT_CODE, fontSize: 14.5, bold: true, color: C.navy } }
      : { text: st.mult, options: { fontSize: 14.5, color: C.navy } };
    slide.addText([
      { text: st.code, options: { fontFace: FONT_EN, bold: true, fontSize: 20, color: C.navy, breakLine: true } },
      { text: st.desc, options: { fontSize: 14.5, color: C.gray, breakLine: true } },
      thirdLine,
    ], {
      x: sx + 0.04, y: sy, w: stW - 0.08, h: 1.36,
      fontFace: FONT_ZH, align: "center", valign: "middle", lineSpacing: 24, margin: 0,
    });
  });

  slide.addText([
    { text: "台账双列锁定", options: { bold: true, fontSize: 17.5, color: C.navy, breakLine: true } },
    { text: "12:00 后台账锁定禁改，模型仓位与提交仓位分列留痕", options: { fontSize: 16, color: C.ink } },
  ], {
    x: 6.50, y: 5.94, w: 6.35, h: 0.95,
    fontFace: FONT_ZH, lineSpacing: 24,
    align: "left", valign: "top", margin: 0,
  });
}

// Slide 6: 官方结果与得分结构
function buildSlide6(pres) {
  const slide = pres.addSlide();
  addPageChrome(slide, pres, "官方结果与得分结构", 6, 10, 0.52);

  slide.addText([
    { text: "官方终榜总分 ", options: { fontSize: 15.5, color: C.gray } },
    { text: "94.8585", options: { fontFace: FONT_EN, fontSize: 28, bold: true, color: C.navy } },
    { text: "   ｜   排名 ", options: { fontSize: 15.5, color: C.gray } },
    { text: "第 6 / 405 队", options: { fontSize: 23, bold: true, color: C.navy } },
  ], {
    x: 0.52, y: 1.20, w: 6.48, h: 0.46,
    fontFace: FONT_ZH, align: "left", valign: "middle", margin: 0,
  });

  slide.addText("267 支队伍过线入榜（≥80% 出勤资格线），距第 1 名 2.2624 分", {
    x: 0.52, y: 1.68, w: 6.48, h: 0.28,
    fontFace: FONT_ZH, fontSize: 13.5, color: C.gray,
    align: "left", valign: "middle", margin: 0,
  });

  const rawRows = [
    ["维度", "核心指标", "实测值", "排名/得分"],
    ["合规 20%", "有效提交占比", "20/20", "满分 10 分"],
    ["", "正常交易占比", "100.0%", "满分 10 分"],
    ["方向 20%", "方向准确率", "50.0%", "第 11 名"],
    ["误差 20%", "MAE（改进率）", "2.3865（−3.02%）", "第 124 名"],
    ["", "RMSE（改进率）", "3.2841（+4.68%）", "第 58 名"],
    ["收益 20%", "累计收益率", "+2.0758%", "第 105 名"],
    ["", "盈利交易日占比", "75.0%", "第 7 名"],
    ["回撤 20%", "最大回撤", "0.4143%", "第 154（短板）"],
    ["", "最大连续亏损", "1 天", "第 49（零连亏）"],
  ];

  const groupBreaks = [2, 3, 5, 7];
  const tableRows = rawRows.map((row, rIdx) => {
    const isHdr = rIdx === 0;
    const borders = booktabsBorders(rIdx, rawRows.length, groupBreaks);
    return row.map((cell, cIdx) => ({
      text: cell,
      options: {
        fontFace: FONT_ZH,
        fontSize: isHdr ? 14.5 : 13.8,
        bold: isHdr || (cIdx === 0 && cell !== ""),
        color: isHdr ? C.navy : C.ink,
        fill: { color: C.white },
        align: cIdx >= 2 ? "right" : "left",
        valign: "middle",
        margin: [2, 2, 2, 2],
        border: borders,
      },
    }));
  });

  slide.addTable(tableRows, {
    x: 0.52, y: 2.02, w: 6.56,
    colW: [1.14, 1.84, 1.92, 1.66],
    rowH: [0.38, 0.385, 0.385, 0.385, 0.385, 0.385, 0.385, 0.385, 0.385, 0.385],
    autoPage: false,
  });

  // Per Annot 4: exact framing recommended (clear gap below table bottom at y=5.865")
  slide.addText("合规满分与尾部纪律共同支撑总分，最大回撤仍是主要短板", {
    x: 0.52, y: 6.08, w: 6.56, h: 0.34,
    fontFace: FONT_ZH, fontSize: 13.8, bold: true, color: C.navy,
    align: "left", valign: "middle", margin: 0,
  });

  slide.addText("MAE 与 RMSE 单位为美元/桶；收益率采用官方无手续费与滑点口径；其余方向指标为 Macro-F1 0.4694、Weighted-F1 0.4862、MCC 0.2156。", {
    x: 0.52, y: 6.48, w: 6.56, h: 0.50,
    fontFace: FONT_ZH, fontSize: 11.2, lineSpacing: 15.5, color: C.gray,
    align: "left", valign: "top", margin: 0,
  });

  // Right chart gently enlarged (~6.4%) while keeping exact native aspect ratio (1653x1459 -> 1.132968)
  slide.addImage({
    path: path.join(REPORT_FIGS, "fig3-06-总分与名次轨迹.png"),
    x: 7.12, y: 1.18, w: 5.96, h: 5.261,
  });

  slide.addText("图 1\u3000D12–D20 官方总分轨迹（上）与综合名次轨迹（下）", {
    x: 7.31, y: 6.52, w: 5.56, h: 0.30,
    fontFace: FONT_ZH, fontSize: 12, color: C.gray,
    align: "center", valign: "middle", margin: 0,
  });
}

// Slide 7: 预测账与决策账
function buildSlide7(pres) {
  const slide = pres.addSlide();
  addPageChrome(slide, pres, "预测账与决策账", 7, 10, 0.50);

  const insights = [
    { lead: "两本账指标分离", body: "价格看误差与方向，决策看收益、回撤与合规" },
    { lead: "高误差伴随高收益", body: "11/02 与 11/04 误差最大，空头顺势获最高收益" },
    { lead: "方向命中仍可亏损", body: "10/20 方向正确，受 +10% 地板多头拖累收负" },
  ];

  insights.forEach((ins, idx) => {
    const iy = 1.30 + idx * 1.18;
    slide.addText([
      { text: ins.lead, options: { bold: true, fontSize: 18, color: C.navy, breakLine: true } },
      { text: ins.body, options: { fontSize: 15.2, color: C.ink } },
    ], {
      x: 0.50, y: iy, w: 4.72, h: 1.05,
      fontFace: FONT_ZH, lineSpacing: 23,
      align: "left", valign: "top", margin: 0,
    });
  });

  slide.addShape(pres.shapes.LINE, {
    x: 0.50, y: 4.86, w: 4.62, h: 0,
    line: { color: C.line, width: 0.5 },
  });

  // eq_slide7_ret.png: 1066x408 (ratio 2.6127) -> w=2.65, h=1.014
  slide.addImage({
    path: path.join(LOCAL_CHARTS, "eq_slide7_ret.png"),
    x: 1.48, y: 4.98, w: 2.65, h: 1.014,
  });

  slide.addText("收益公式不含预测价，优化预测与提升收益不等价", {
    x: 0.50, y: 6.12, w: 4.72, h: 0.62,
    fontFace: FONT_ZH, fontSize: 14.5, lineSpacing: 21, color: C.ink,
    align: "left", valign: "top", margin: 0,
  });

  // Right regenerated scatter chart: 2160x1530 (ratio 1.4118) -> w=7.48, h=5.298
  slide.addImage({
    path: path.join(LOCAL_CHARTS, "fig_slide7_decoupling.png"),
    x: 5.32, y: 1.16, w: 7.48, h: 5.298,
  });

  slide.addText("图 2\u300020 个记分日绝对价格误差与单日策略收益率分布（实心为方向正确 10 日，空心为方向错误 10 日）", {
    x: 5.15, y: 6.56, w: 7.75, h: 0.34,
    fontFace: FONT_ZH, fontSize: 11.5, color: C.gray,
    align: "center", valign: "middle", margin: 0,
  });
}

// Slide 8: 证据边界与可外推性
function buildSlide8(pres) {
  const slide = pres.addSlide();
  addPageChrome(slide, pres, "证据边界与可外推性", 8, 10, 0.60);

  // Per Annot 5: clarify both "20/20" labels explicitly
  const rawRows = [
    ["已有证据支持", "尚不能支持（推论边界）"],
    [
      [
        { text: "20 个提交日全部有效", options: { bold: true, fontSize: 17.5, color: C.navy, breakLine: true } },
        { text: "全链路追加留痕，任意交易日可逐日复算", options: { fontSize: 16.5, color: C.ink } },
      ],
      [
        { text: "−15.5% 至 +50.1% 跨度", options: { bold: true, fontSize: 17.5, color: C.navy, breakLine: true } },
        { text: "19 个历史同构窗标准差 15.6pp，呈强体制依赖", options: { fontSize: 16.5, color: C.ink } },
      ],
    ],
    [
      [
        { text: "94.8585 分清晰归因", options: { bold: true, fontSize: 17.5, color: C.navy, breakLine: true } },
        { text: "成绩主要源于合规满分、尾部风控与仓位映射", options: { fontSize: 16.5, color: C.ink } },
      ],
      [
        { text: "320 组反事实不稳定", options: { bold: true, fontSize: 17.5, color: C.navy, breakLine: true } },
        { text: "样本内高分参数跨窗失效，已放弃追逐", options: { fontSize: 16.5, color: C.ink } },
      ],
    ],
    [
      [
        { text: "涨侧 20 次全部延续", options: { bold: true, fontSize: 17.5, color: C.navy, breakLine: true } },
        { text: "482 天重放证实亚洲盘规则有效，实盘验证两本账解耦", options: { fontSize: 16.5, color: C.ink } },
      ],
      [
        { text: "置换检验 ", options: { bold: true, fontSize: 17.5, color: C.navy } },
        { text: "p", options: { fontFace: FONT_EN, italic: true, bold: true, fontSize: 17.5, color: C.navy } },
        { text: " = 0.32", options: { bold: true, fontSize: 17.5, color: C.navy, breakLine: true } },
        { text: "373 天重放未证明显著日频方向预测优势", options: { fontSize: 16.5, color: C.ink } },
      ],
    ],
    [
      [
        { text: "10/16 冻结生产参数", options: { bold: true, fontSize: 17.5, color: C.navy, breakLine: true } },
        { text: "调参依据、影子队列与回滚路径完整归档", options: { fontSize: 16.5, color: C.ink } },
      ],
      [
        { text: "事件层尚未闭环", options: { bold: true, fontSize: 17.5, color: C.navy, breakLine: true } },
        { text: "最大回撤 0.4143% 偏弱，两次授权例外均留痕", options: { fontSize: 16.5, color: C.ink } },
      ],
    ],
  ];

  const tRows = rawRows.map((row, rIdx) => {
    const isHdr = rIdx === 0;
    const borders = booktabsBorders(rIdx, rawRows.length, [1, 2, 3]);
    return row.map((cell) => ({
      text: cell,
      options: {
        fontFace: FONT_ZH,
        fontSize: isHdr ? 19 : 16.5,
        bold: isHdr,
        color: isHdr ? C.navy : C.ink,
        fill: { color: C.white },
        align: "left",
        valign: "middle",
        lineSpacing: isHdr ? undefined : 26,
        margin: [8, 12, 8, 12],
        border: borders,
      },
    }));
  });

  slide.addTable(tRows, {
    x: 0.60, y: 1.32, w: 12.13,
    colW: [5.95, 6.18],
    rowH: [0.58, 1.10, 1.10, 1.10, 1.10],
    autoPage: false,
  });

  slide.addText("数据口径涵盖 20 个记分日实盘台账（2026-10-12 至 11-06）、19 个历史 10 月同构窗（2007–2025）、373 天重放及 17/18 日官方表反事实检验。", {
    x: 0.60, y: 6.48, w: 11.50, h: 0.36,
    fontFace: FONT_ZH, fontSize: 11.5, color: C.gray,
    align: "left", valign: "middle", margin: 0,
  });
}

// Slide 9: 结论
function buildSlide9(pres) {
  const slide = pres.addSlide();
  addPageChrome(slide, pres, "结论", 9, 10, 0.65);

  const conclusions = [
    {
      lead: "可审计的工程底座",
      body: "方案首先是一条全链路可复算的决策链，20 个记分日全部有效提交。",
    },
    {
      lead: "纪律驱动而非预测驱动",
      body: "成绩主要来自合规满分、尾部风控与仓位映射，而非稳定日频方向预测。",
    },
    {
      lead: "克制的样本外边界",
      body: "现有证据仅支持短窗口竞赛表现，不支持外推为长期可交易收益或持续 Alpha。",
    },
  ];

  conclusions.forEach((c, idx) => {
    const cy = 1.60 + idx * 1.68;
    slide.addText([
      { text: c.lead, options: { bold: true, color: C.navy, fontSize: 22, breakLine: true } },
      { text: c.body, options: { color: C.ink, fontSize: 19 } },
    ], {
      x: 0.95, y: cy, w: 11.43, h: 1.18,
      fontFace: FONT_ZH, lineSpacing: 32,
      align: "left", valign: "top", margin: 0,
    });
    if (idx < conclusions.length - 1) {
      slide.addShape(pres.shapes.LINE, {
        x: 0.95, y: cy + 1.38, w: 11.43, h: 0,
        line: { color: C.hair, width: 0.5 },
      });
    }
  });
}

// Slide 10: Standalone Centered Thank-You Page
function buildSlide10(pres) {
  const slide = pres.addSlide();
  slide.background = { color: C.white };

  slide.addText("感谢各位评委聆听，敬请批评指正", {
    x: 1.00, y: 2.55, w: 11.333, h: 0.85,
    fontFace: FONT_ZH, fontSize: 36, bold: true, color: C.navy,
    align: "center", valign: "middle", margin: 0,
  });

  slide.addShape(pres.shapes.LINE, {
    x: 6.116, y: 3.68, w: 1.10, h: 0,
    line: { color: C.navy, width: 1.5 },
  });

  slide.addText([
    { text: "261 队", options: { bold: true, color: C.navy } },
    { text: "（ID 711504137）  ｜  西南财经大学  ｜  熊懿平 等", options: { color: C.ink } },
  ], {
    x: 1.00, y: 4.08, w: 11.333, h: 0.50,
    fontFace: FONT_ZH, fontSize: 18,
    align: "center", valign: "middle", margin: 0,
  });

  slide.addText("2026 年四川省大学生数据科学与统计建模竞赛决赛答辩", {
    x: 1.00, y: 4.68, w: 11.333, h: 0.42,
    fontFace: FONT_ZH, fontSize: 15, color: C.gray,
    align: "center", valign: "middle", margin: 0,
  });
}

async function main() {
  const pres = new pptxgen();
  pres.layout = "LAYOUT_WIDE";
  pres.author = "261 队（ID 711504137）";
  pres.title = "布伦特原油 T+1 日结算价预测与目标仓位决策";

  buildSlide1(pres);
  buildSlide2(pres);
  buildSlide3(pres);
  buildSlide4(pres);
  buildSlide5(pres);
  buildSlide6(pres);
  buildSlide7(pres);
  buildSlide8(pres);
  buildSlide9(pres);
  buildSlide10(pres);

  await pres.writeFile({ fileName: OUT_PPTX });
  console.log("Generated:", OUT_PPTX);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
