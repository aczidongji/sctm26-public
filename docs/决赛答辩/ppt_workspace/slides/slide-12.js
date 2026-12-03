const theme = require("./theme");
const { MX, CONTENT_W, centerY, iconPath, addHeader, addFooter, addHLine, addPillWithIcon, addMetricRun } = require("./helpers");

const slideConfig = {
  index: 12,
  type: "content",
  title: "从坏卡事故到换月零污染：五日工程止血实录",
};

function createSlide(pres) {
  const slide = pres.addSlide();
  slide.background = { color: theme.white };

  addHeader(slide, "11 · 真实排雷战例：10/28 → 11/02", slideConfig.title);

  // Composition 3: Boxless open canvas + centered small blue pills linked by 1px line + strictly baseline-aligned big numbers & 22pt conclusions
  const totalH = 2.92;
  const topY = centerY(totalH); // 2.64"

  // Horizontal 1px timeline line running behind the 3 pills
  const pillH = 0.48;
  addHLine(pres, slide, MX, topY + pillH / 2, CONTENT_W, { color: theme.line, width: 1.5 });

  const nodes = [
    {
      pill: "10/28 · 事故暴露",
      pillBg: theme.blue,
      icon: iconPath("alert", "white"),
      num: "−2.08",
      unit: " 分",
      nCol: theme.gold,
      title: "合约错配，排名 3 → 14",
      isCN: false,
    },
    {
      pill: "10/29 · 连夜排雷",
      pillBg: theme.blue,
      icon: iconPath("lock", "white"),
      num: "$0.05",
      unit: "",
      nCol: theme.blue,
      title: "加装合约锁，全期最小",
      isCN: false,
    },
    {
      pill: "11/02 · 换月实战",
      pillBg: theme.navy,
      icon: iconPath("shield", "white"),
      num: "零污染",
      unit: "",
      nCol: theme.navy,
      title: "精准切新锚，单日 +0.76%",
      isCN: true,
    },
  ];

  nodes.forEach((n, idx) => {
    const tx = MX + idx * 4.14;
    const tw = 3.75;
    const pillW = 2.90;
    const pillX = tx + (tw - pillW) / 2;

    // Small blue pill anchor with white line icon centered inside column
    addPillWithIcon(pres, slide, n.icon, n.pill, pillX, topY, pillW, pillH, {
      fill: n.pillBg,
      fontSize: 16,
      color: theme.white,
    });

    // Huge metric impact aligned strictly on identical bottom baseline & centered in column
    if (n.isCN) {
      slide.addText(n.num, {
        x: tx,
        y: topY + 0.84,
        w: tw,
        h: 1.00,
        fontFace: theme.fontCN,
        fontSize: 54,
        bold: true,
        color: n.nCol,
        align: "center",
        valign: "bottom",
        margin: 0,
      });
    } else {
      addMetricRun(slide, n.num, n.unit, tx, topY + 0.84, tw, 1.00, {
        numSize: 62,
        unitSize: 24,
        color: n.nCol,
        align: "center",
        valign: "bottom",
      });
    }

    const lineW = 3.25;
    addHLine(pres, slide, tx + (tw - lineW) / 2, topY + 2.12, lineW, { color: theme.line, width: 1.0 });

    // Strictly 2 layers only: conclusion centered on single baseline
    slide.addText(n.title, {
      x: tx,
      y: topY + 2.38,
      w: tw,
      h: 0.44,
      fontFace: theme.fontCN,
      fontSize: 22,
      bold: true,
      color: theme.navy,
      align: "center",
      valign: "middle",
      margin: 0,
    });
  });

  addFooter(slide, "数据来源：10/28–11/02 工程排雷日志、ICE 日报复核记录及 10/19 参数冻结台账", "12 / 15");

  slide.addNotes(
    "【4:50-5:05 | 提示音 A 前后 · 我方策略②-下】讲一个真实的工程排雷战例：\n" +
    "10 月 28 日，Jan27 小时线误配了 Dec26 日线锚点，但卡面内部自检全部通过，导致结算误差 $2.72、单日失掉 2.08 分、排名从第 3 跌至 14；\n" +
    "我们连夜上线“输入层合约锁 + 回退自证 + ICE 日报核对”，次日 10/29 误差骤降至全 20 天最小的 5 美分，并在 11/01 夜间补齐换月守卫；\n" +
    "11 月 2 日换月两合约锚差 $4.21，守卫精准切至新主力锚 113.43，实现换月零污染、单日盈利 +0.763%。同时从 10 月 19 日起冻结参数拒绝过拟合。"
  );

  return slide;
}

module.exports = { createSlide, slideConfig };
