// McKinsey Deep Sea Blue x Apple Minimalist Keynote Palette
// >=95% Pure McKinsey Blue System + <5% Gold Focal Point
// All colors are 6-char uppercase hex without '#' (PptxGenJS requirement).

const theme = {
  navy: "051C2C",        // Deep Sea Blue (cover/closing bg, top titles, hero card, primary ink)
  white: "FFFFFF",       // Pure White (all content & appendix backgrounds)
  blue: "0052A3",        // McKinsey Primary Blue (bars, lines, nodes, solid pills)
  midBlue: "3B7DDD",     // Mid Business Blue (secondary data series, mid funnel)
  softBlue: "B9D3EE",    // Soft Transition Blue (funnel tier 2)
  steel: "5C7085",       // Steel Blue-Gray (axes, metadata, footer)
  line: "D8E4F0",        // Ultra-light Blue-Gray (1px dividers & gridlines)
  ice: "EDF3F9",         // Glacier Light Blue (weak bento cards, tier-1 bars, table headers)
  icePale: "F4F8FC",     // Pale Ice Blue (highlight rows, subtle tints)
  slateMuted: "CBD5E1",  // Muted Slate (non-core chart series)
  textOnDark: "D8E4F0",  // Crisp body text on #051C2C
  mutedOnDark: "8BA3B8", // Subtle captions on #051C2C
  lineOnDark: "243F54",  // Thin divider on #051C2C
  gold: "C8821B",        // Amber Gold (sole accent on light slides, <5% area)
  goldDark: "E5A93C",    // Gilded Gold (sole accent on #051C2C dark surfaces, <5% area)
  fontCN: "PingFang SC",
  fontNum: "SF Pro Display",
};

module.exports = theme;
