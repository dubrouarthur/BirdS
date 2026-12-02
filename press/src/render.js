// Renders the press visuals with the pre-installed Playwright (Chromium); never run `playwright install`.
//   node press/src/render.js            logos (PNG 512 / 1024 / 2048, transparent), clear-space sheet, hero, OG image
// No screenshot in the kit (owner decision): the visuals are drawn. Then press/src/optimize.py makes the PNG / WebP exports.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const ROOT = path.resolve(__dirname, "..");
const SVG = path.join(ROOT, "logos/svg");
const PNG = path.join(ROOT, "logos/png");
const VIS = path.join(ROOT, "visuals");
fs.mkdirSync(PNG, { recursive: true });
fs.mkdirSync(VIS, { recursive: true });

(async () => {
  const b = await chromium.launch();

  // ---- logos: the official SVGs, longest side = 512 / 1024 / 2048 px, transparent background
  for (const f of fs.readdirSync(SVG).filter((x) => x.endsWith(".svg"))) {
    const src = fs.readFileSync(path.join(SVG, f), "utf8");
    const [, , vw, vh] = src.match(/viewBox="([^"]+)"/)[1].split(/\s+/).map(Number);
    for (const n of [512, 1024, 2048]) {
      const w = vw >= vh ? n : Math.round((n * vw) / vh);
      const h = vw >= vh ? Math.round((n * vh) / vw) : n;
      const p = await b.newPage({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
      await p.setContent(`<style>html,body{margin:0;background:transparent}svg{display:block;width:${w}px;height:${h}px}</style>${src}`);
      await p.screenshot({ path: path.join(PNG, f.replace(".svg", `-${n}.png`)), omitBackground: true });
      await p.close();
    }
  }

  // ---- HTML sheets
  const pages = [
    ["clear-space.html", 1600, 1000, [["bird-logo-zone-de-protection.png", 2]], "bird-logo-zone-de-protection.pdf"],
    ["hero.html", 1600, 900, [["bird-hero-1600x900-dark.png", 1], ["bird-hero-3200x1800-dark.png", 2]]],
    ["hero.html?theme=light", 1600, 900, [["bird-hero-1600x900-light.png", 1], ["bird-hero-3200x1800-light.png", 2]]],
    ["og.html", 1200, 630, [["bird-og-1200x630.png", 1]]],
  ];
  for (const [file, w, h, outs, pdf] of pages) {
    for (const [out, dpr] of outs) {
      const p = await b.newPage({ viewport: { width: w, height: h }, deviceScaleFactor: dpr });
      await p.goto("file://" + path.join(__dirname, file));
      await p.evaluate(() => document.fonts.ready);
      await p.waitForLoadState("networkidle");
      await p.waitForTimeout(200);
      const dir = file.startsWith("clear-space") ? path.join(ROOT, "logos") : VIS;
      await p.screenshot({ path: path.join(dir, out) });
      if (pdf) await p.pdf({ path: path.join(dir, pdf), width: `${w}px`, height: `${h}px`, printBackground: true, pageRanges: "1" });
      await p.close();
    }
  }
  await b.close();
})();
