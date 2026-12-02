// The share images (Open Graph, 1200 × 630) of the corporate site's pages, FR and EN, drawn from og.html.
//   node press/src/render-site-og.js     ->  site/assets/og/bird-og-fr.png, site/assets/og/bird-og-en.png
// Uses the pre-installed Playwright (Chromium); never run `playwright install`. The press room keeps its own image
// (bird-og-1200x630.png, render.js). Then quantized to 256 colours with Pillow (optimize=True): about 95 KB each.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const OUT = path.resolve(__dirname, "../../site/assets/og");
fs.mkdirSync(OUT, { recursive: true });

(async () => {
  const b = await chromium.launch();
  for (const lang of ["fr", "en"]) {
    const p = await b.newPage({ viewport: { width: 1200, height: 630 }, deviceScaleFactor: 1 });
    await p.goto("file://" + path.join(__dirname, "og.html") + "?site=" + lang);
    await p.evaluate(() => document.fonts.ready);
    await p.waitForLoadState("networkidle");
    await p.waitForTimeout(200);
    await p.screenshot({ path: path.join(OUT, `bird-og-${lang}.png`) });
    await p.close();
  }
  await b.close();
})();
