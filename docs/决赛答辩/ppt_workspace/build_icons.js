const { execSync } = require("child_process");
const fs = require("fs");
const path = require("path");

const globalRoot = execSync("npm root -g").toString().trim();
if (!module.paths.includes(globalRoot)) module.paths.push(globalRoot);

const React = require("react");
const ReactDOMServer = require("react-dom/server");
const sharp = require("sharp");
const fi = require("react-icons/fi");

const OUT_DIR = path.join(__dirname, "icons");
fs.mkdirSync(OUT_DIR, { recursive: true });

const ICONS = [
  ["zap", fi.FiZap],
  ["trending", fi.FiTrendingUp],
  ["file", fi.FiFileText],
  ["shield", fi.FiShield],
  ["cpu", fi.FiCpu],
  ["check_sq", fi.FiCheckSquare],
  ["check", fi.FiCheckCircle],
  ["eye", fi.FiEye],
  ["alert", fi.FiAlertTriangle],
  ["lock", fi.FiLock],
  ["compass", fi.FiCompass],
  ["sliders", fi.FiSliders],
  ["terminal", fi.FiTerminal],
];

const COLORS = {
  navy: "#051C2C",
  blue: "#0052A3",
  midBlue: "#3B7DDD",
  steel: "#5C7085",
  gold: "#C8821B",
  goldDark: "#E5A93C",
  white: "#FFFFFF",
};

async function run() {
  for (const [name, IconComp] of ICONS) {
    for (const [cname, hex] of Object.entries(COLORS)) {
      const svg = ReactDOMServer.renderToStaticMarkup(
        React.createElement(IconComp, { size: 256, color: hex, strokeWidth: 2.0 })
      );
      const outPath = path.join(OUT_DIR, `${name}_${cname}.png`);
      const rawBuf = await sharp(Buffer.from(svg)).resize(256, 256).png().toBuffer();
      await sharp(rawBuf)
        .trim()
        .resize(212, 212, { fit: "contain", background: { r: 0, g: 0, b: 0, alpha: 0 } })
        .extend({ top: 22, bottom: 22, left: 22, right: 22, background: { r: 0, g: 0, b: 0, alpha: 0 } })
        .png()
        .toFile(outPath);
    }
  }
  console.log(`Generated ${ICONS.length * Object.keys(COLORS).length} icons in ${OUT_DIR}`);
}

run().catch((err) => {
  console.error(err);
  process.exit(1);
});
