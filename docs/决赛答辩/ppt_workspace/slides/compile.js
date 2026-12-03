const { execSync } = require("child_process");
const path = require("path");

// Ensure global npm root is discoverable regardless of NODE_PATH
const globalRoot = execSync("npm root -g").toString().trim();
if (!module.paths.includes(globalRoot)) {
  module.paths.push(globalRoot);
}

const pptxgen = require("pptxgenjs");
const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.333" x 7.5"
pres.author = "261队 · ID 711504137 熊懿平 等";
pres.company = "西南财经大学";
pres.title = "当统计建模遇上真实赛场：405 支队伍的全景解剖与我们的克制解法";

const TOTAL_SLIDES = 18;
for (let i = 1; i <= TOTAL_SLIDES; i++) {
  const num = String(i).padStart(2, "0");
  const mod = require(`./slide-${num}.js`);
  mod.createSlide(pres);
}

const outPath = path.resolve(__dirname, "..", "..", "711504137-熊懿平-决赛答辩.pptx");
pres.writeFile({ fileName: outPath }).then(() => {
  console.log(`Compiled ${TOTAL_SLIDES}-slide PPTX successfully ->`, outPath);
}).catch((err) => {
  console.error("Failed to write PPTX:", err);
  process.exit(1);
});
