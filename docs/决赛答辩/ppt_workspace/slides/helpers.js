const fs = require("fs");
const path = require("path");
const theme = require("./theme");

const CHARTS_DIR = path.resolve(__dirname, "..", "charts");
const ICONS_DIR = path.resolve(__dirname, "..", "icons");

// Global Slide Geometry Constants (16:9 WIDE 13.333" x 7.500")
const MX = 0.65;
const CONTENT_W = 12.033;
const BODY_TOP = 1.38;
const BODY_BOT = 6.82;
const BODY_MID_Y = 4.10;

function centerY(blockH, midY = BODY_MID_Y) {
  return midY - blockH / 2;
}

function getPngSize(filePath) {
  const buf = fs.readFileSync(filePath);
  return { width: buf.readUInt32BE(16), height: buf.readUInt32BE(20) };
}

/**
 * Place a transparent PNG inside box (x, y, maxW, maxH) preserving exact aspect ratio.
 * Returns rendered bounds including optical centerY.
 */
function addFitImage(slide, filePath, x, y, maxW, maxH, align = "center", valign = "middle") {
  const { width, height } = getPngSize(filePath);
  const imgRatio = width / height;
  const boxRatio = maxW / maxH;
  let drawW, drawH;
  if (imgRatio > boxRatio) {
    drawW = maxW;
    drawH = maxW / imgRatio;
  } else {
    drawH = maxH;
    drawW = maxH * imgRatio;
  }
  let drawX = x;
  if (align === "center") drawX = x + (maxW - drawW) / 2;
  else if (align === "right") drawX = x + (maxW - drawW);
  let drawY = y;
  if (valign === "middle") drawY = y + (maxH - drawH) / 2;
  else if (valign === "bottom") drawY = y + (maxH - drawH);

  slide.addImage({ path: filePath, x: drawX, y: drawY, w: drawW, h: drawH });
  return { x: drawX, y: drawY, w: drawW, h: drawH, centerY: drawY + drawH / 2 };
}

function chartPath(filename) {
  return path.join(CHARTS_DIR, filename);
}

function iconPath(name, color) {
  return path.join(ICONS_DIR, `${name}_${color}.png`);
}

/**
 * Apple Keynote x McKinsey editorial header (pure Chinese eyebrow + 28pt tight title, zero underlines).
 */
function addHeader(slide, eyebrow, title, opts = {}) {
  const dark = Boolean(opts.dark);
  slide.addText(eyebrow, {
    x: MX,
    y: 0.34,
    w: CONTENT_W,
    h: 0.28,
    fontFace: theme.fontCN,
    fontSize: 12,
    bold: true,
    color: dark ? theme.mutedOnDark : theme.blue,
    valign: "middle",
    margin: 0,
  });

  slide.addText(title, {
    x: MX,
    y: 0.62,
    w: CONTENT_W,
    h: 0.58,
    fontFace: theme.fontCN,
    fontSize: opts.titleSize || 28,
    bold: true,
    charSpacing: opts.charSpacing !== undefined ? opts.charSpacing : -0.4,
    color: dark ? theme.white : theme.navy,
    valign: "middle",
    margin: 0,
  });
}

/**
 * Quiet single-line source footer + minimalist page indicator.
 */
function addFooter(slide, sourceText, pageLabel, opts = {}) {
  const dark = Boolean(opts.dark);
  if (sourceText) {
    slide.addText(sourceText, {
      x: MX,
      y: 6.98,
      w: 10.60,
      h: 0.26,
      fontFace: theme.fontCN,
      fontSize: 10.5,
      color: dark ? theme.mutedOnDark : theme.steel,
      valign: "middle",
      margin: 0,
    });
  }
  if (pageLabel) {
    slide.addText(String(pageLabel), {
      x: 11.40,
      y: 6.98,
      w: 1.283,
      h: 0.26,
      fontFace: theme.fontCN,
      fontSize: 10.5,
      bold: true,
      color: dark ? theme.mutedOnDark : theme.steel,
      align: "right",
      valign: "middle",
      margin: 0,
    });
  }
}

/**
 * Crisp 1px horizontal divider line.
 */
function addHLine(pres, slide, x, y, w, opts = {}) {
  slide.addShape(pres.shapes.LINE, {
    x,
    y,
    w,
    h: 0,
    line: { color: opts.color || theme.line, width: opts.width || 0.9 },
  });
}

/**
 * Crisp 1px vertical divider line.
 */
function addVLine(pres, slide, x, y, h, opts = {}) {
  slide.addShape(pres.shapes.LINE, {
    x,
    y,
    w: 0,
    h,
    line: { color: opts.color || theme.line, width: opts.width || 0.9 },
  });
}

/**
 * Full-pill rounded label with text bound directly inside shape (strict center + middle).
 */
function addPill(pres, slide, text, x, y, w, h, opts = {}) {
  const fillOpt = { color: opts.fill || theme.blue };
  const lineOpt = opts.lineColor
    ? { color: opts.lineColor, width: opts.lineWidth || 1.0 }
    : { type: "none" };
  slide.addText(text, {
    shape: pres.shapes.ROUNDED_RECTANGLE,
    x,
    y,
    w,
    h,
    rectRadius: opts.rectRadius !== undefined ? opts.rectRadius : 0.5,
    fill: fillOpt,
    line: lineOpt,
    fontFace: opts.fontFace || theme.fontCN,
    fontSize: opts.fontSize || 14,
    bold: opts.bold !== undefined ? opts.bold : true,
    color: opts.color || theme.white,
    align: opts.align || "center",
    valign: "middle",
    margin: 0,
  });
}

function estimateTextWidthInches(text, fontSize) {
  let w = 0;
  for (const ch of text) {
    if (ch === "·") {
      w += (fontSize / 72) * 0.55;
    } else if (/[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]/.test(ch)) {
      w += (fontSize / 72) * 1.0;
    } else {
      w += (fontSize / 72) * 0.54;
    }
  }
  return w;
}

/**
 * Full-pill rounded label with a transparent pure-line icon centered alongside the text.
 */
function addPillWithIcon(pres, slide, iconFile, text, x, y, w, h, opts = {}) {
  const fillOpt = { color: opts.fill || theme.blue };
  const lineOpt = opts.lineColor
    ? { color: opts.lineColor, width: opts.lineWidth || 1.0 }
    : { type: "none" };
  slide.addShape(pres.shapes.ROUNDED_RECTANGLE, {
    x,
    y,
    w,
    h,
    rectRadius: opts.rectRadius !== undefined ? opts.rectRadius : 0.5,
    fill: fillOpt,
    line: lineOpt,
  });

  const fontSize = opts.fontSize || 15;
  const iconSize = opts.iconSize || 0.21;
  const gap = opts.iconGap || 0.09;
  const iconDy = opts.iconDy !== undefined ? opts.iconDy : 0.004;
  const estTextW = estimateTextWidthInches(text, fontSize);
  const comboW = iconSize + gap + estTextW;
  const startX = x + Math.max(0.16, (w - comboW) / 2);

  slide.addImage({
    path: iconFile,
    x: startX,
    y: y + (h - iconSize) / 2 + iconDy,
    w: iconSize,
    h: iconSize,
  });

  const textX = startX + iconSize + gap;
  slide.addText(text, {
    x: textX,
    y,
    w: x + w - textX - 0.08,
    h,
    fontFace: opts.fontFace || theme.fontCN,
    fontSize,
    bold: opts.bold !== undefined ? opts.bold : true,
    color: opts.color || theme.white,
    align: "left",
    valign: "middle",
    margin: 0,
  });
}

/**
 * Rounded horizontal bar or card with text bound directly inside (or empty rounded background when runsOrText === "").
 */
function addRoundedBar(pres, slide, runsOrText, x, y, w, h, opts = {}) {
  const fillOpt = { color: opts.fill || theme.ice };
  const lineOpt = opts.lineColor
    ? { color: opts.lineColor, width: opts.lineWidth || 1.0 }
    : { type: "none" };
  const shapeOpts = {
    shape: pres.shapes.ROUNDED_RECTANGLE,
    x,
    y,
    w,
    h,
    rectRadius: opts.rectRadius !== undefined ? opts.rectRadius : 0.22,
    fill: fillOpt,
    line: lineOpt,
    fontFace: opts.fontFace || theme.fontCN,
    fontSize: opts.fontSize || 20,
    bold: opts.bold !== undefined ? opts.bold : true,
    color: opts.color || theme.navy,
    align: opts.align || "center",
    valign: opts.valign || "middle",
    margin: opts.margin !== undefined ? opts.margin : 0,
  };
  slide.addText(runsOrText || "", shapeOpts);
}

/**
 * Mixed-script KPI run helper (SF Pro Display for numerals, PingFang SC for CJK units).
 */
function addMetricRun(slide, numStr, unitStr, x, y, w, h, opts = {}) {
  const numSize = opts.numSize || 58;
  const unitSize = opts.unitSize || 22;
  const color = opts.color || theme.navy;
  const unitColor = opts.unitColor || color;
  const runs = [
    {
      text: numStr,
      options: { fontFace: theme.fontNum, fontSize: numSize, bold: true, color },
    },
  ];
  if (unitStr) {
    runs.push({
      text: unitStr,
      options: { fontFace: theme.fontCN, fontSize: unitSize, bold: true, color: unitColor },
    });
  }
  slide.addText(runs, {
    x,
    y,
    w,
    h,
    align: opts.align || "left",
    valign: opts.valign || "bottom",
    margin: 0,
  });
}

module.exports = {
  MX,
  CONTENT_W,
  BODY_TOP,
  BODY_BOT,
  BODY_MID_Y,
  centerY,
  chartPath,
  iconPath,
  addFitImage,
  addHeader,
  addFooter,
  addHLine,
  addVLine,
  addPill,
  addPillWithIcon,
  addRoundedBar,
  addMetricRun,
};
