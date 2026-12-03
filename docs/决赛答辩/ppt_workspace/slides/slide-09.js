const theme = require("./theme");
const { MX, centerY, addHeader, addFooter, addHLine, addRoundedBar } = require("./helpers");

const slideConfig = {
  index: 9,
  type: "content",
  title: "看透高噪油价的克制解法：做统计证伪，不做炼丹",
};

function createSlide(pres) {
  const slide = pres.addSlide();
  slide.background = { color: theme.white };

  addHeader(slide, "08 · 4,790 日严格 PIT 过滤漏斗", slideConfig.title);

  // Composition 1 (Full-canvas): 4-tier tapering rounded bars vertically centered at Y = 4.10"
  // Color progression: ice -> midBlue -> blue -> navy (with goldDark focal anchor inside tier 4)
  const tiers = [
    {
      w: 5.90,
      fill: theme.ice,
      anchor: "k = 0",
      aFont: theme.fontNum,
      aSize: 40,
      aCol: theme.navy,
      text: "19 年锁游走锚（k=0.3 误差升 9.99%）",
      tCol: theme.navy,
    },
    {
      w: 4.50,
      fill: theme.midBlue,
      anchor: "11 → 0",
      aFont: theme.fontNum,
      aSize: 40,
      aCol: theme.white,
      text: "11 项宏观四关全否（IC −0.143）",
      tCol: theme.navy,
    },
    {
      w: 3.30,
      fill: theme.blue,
      anchor: "LLM 拒接",
      aFont: theme.fontCN,
      aSize: 28,
      aCol: theme.white,
      text: "3 跑 2 号拒进实盘，仅记影子",
      tCol: theme.navy,
    },
    {
      w: 2.25,
      fill: theme.navy,
      anchor: "08–12 时",
      aFont: theme.fontCN,
      aSize: 28,
      aCol: theme.goldDark,
      text: "唯一放行亚洲电子盘跳变窗口",
      tCol: theme.gold,
    },
  ];

  const barH = 0.96;
  const gap = 0.30;
  const totalH = tiers.length * barH + (tiers.length - 1) * gap; // 4.74"
  const startY = centerY(totalH); // 1.73"
  const railX = 7.04;
  const railW = 5.64;

  tiers.forEach((t, idx) => {
    const sy = startY + idx * (barH + gap);
    addRoundedBar(pres, slide, t.anchor, MX, sy, t.w, barH, {
      fill: t.fill,
      rectRadius: 0.24,
      fontFace: t.aFont,
      fontSize: t.aSize,
      bold: true,
      color: t.aCol,
      align: "center",
      valign: "middle",
    });

    const barEnd = MX + t.w;
    if (railX - barEnd > 0.26) {
      addHLine(pres, slide, barEnd + 0.14, sy + barH / 2, railX - barEnd - 0.30, {
        color: theme.line,
        width: 1.0,
      });
    }

    slide.addText(t.text, {
      x: railX,
      y: sy,
      w: railW,
      h: barH,
      fontFace: theme.fontCN,
      fontSize: 21,
      bold: true,
      color: t.tCol,
      valign: "middle",
      margin: 0,
    });
  });

  addFooter(slide, "数据来源：4,790 交易日全样本、482–483 决策日 PIT 重放与三轮显著性筛选", "09 / 15");

  slide.addNotes(
    "【3:40-4:05 | 我方策略①-上】看清赛场规律后，我们的解法就是“统计证伪与做减法”：\n" +
    "第一步，19 年扫描先锁定 k=0 锚点基线（k=0.3 时 MAE 反而恶化 9.99%）；第二步，修正跨市场时点错位后 t>10 假象瞬间清零，11 项宏观与库存信号（十月 IC=−0.143）四关全否；第三步，大模型事件层同一输入三次运行给出正负两种符号（+0.140/−0.485/−0.705），坚决拒进报价只记影子。\n" +
    "四道筛子过滤下来，唯一获准放行的只有提交截止前的 08:00–12:00 亚洲电子盘窗口。"
  );

  return slide;
}

module.exports = { createSlide, slideConfig };
