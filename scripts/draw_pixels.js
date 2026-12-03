// The pixel check of the drawings' variety (scripts/bench_draw.py --variety DIR writes the standalone SVGs): each file
// drawn at 80 × 60 in headless Chromium, then the mean absolute difference of every pair (0 = identical, 1 = opposite).
//   - near-identical pairs across different asks (mean difference < 0.06);
//   - a style against the same ask in flat (« cat_crayon » vs « cat_crayon~flat »): visible when ≥ 0.10 at 160 × 120;
//   - « Une autre version » (« reroll-…~a » vs « reroll-…~b »): visibly different when ≥ 0.06.
//
//   node scripts/draw_pixels.js DIR   (prints a JSON summary; uses the preinstalled Playwright, never `playwright install`)
const pw = require("playwright");
const fs = require("fs");
const path = require("path");

const dir = process.argv[2];
const files = fs.readdirSync(dir).filter((f) => f.endsWith(".svg")).sort();

(async () => {
  const browser = await pw.chromium.launch();
  const page = await browser.newPage();
  await page.setContent("<!doctype html><canvas></canvas>");
  const pix = {};
  for (const f of files) {
    const text = fs.readFileSync(path.join(dir, f), "utf8");
    for (const [w, h] of [[80, 60], [160, 120]]) {
      pix[`${f}@${w}`] = await page.evaluate(
        async ([svg, w, h]) => {
          const url = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml" }));
          const img = new Image();
          await new Promise((ok, ko) => ((img.onload = ok), (img.onerror = ko), (img.src = url)));
          const c = document.createElement("canvas");
          c.width = w;
          c.height = h;
          const g = c.getContext("2d");
          g.fillStyle = "#fff";
          g.fillRect(0, 0, w, h);
          g.drawImage(img, 0, 0, w, h);
          URL.revokeObjectURL(url);
          return Array.from(g.getImageData(0, 0, w, h).data);
        },
        [text, w, h],
      );
    }
  }
  await browser.close();
  const diff = (a, b) => {
    let s = 0;
    let n = 0;
    for (let i = 0; i < a.length; i += 4) {
      s += Math.abs(a[i] - b[i]) + Math.abs(a[i + 1] - b[i + 1]) + Math.abs(a[i + 2] - b[i + 2]);
      n += 3;
    }
    return s / n / 255;
  };
  const asks = files.filter((f) => !f.includes("~") && !f.startsWith("reroll-"));
  let pairs = 0;
  const near = [];
  for (let i = 0; i < asks.length; i++)
    for (let j = i + 1; j < asks.length; j++) {
      pairs++;
      const d = diff(pix[`${asks[i]}@80`], pix[`${asks[j]}@80`]);
      if (d < 0.06) near.push([asks[i], asks[j], Math.round(d * 1000) / 1000]);
    }
  const styles = files
    .filter((f) => f.endsWith("~flat.svg"))
    .map((f) => {
      const styled = f.replace("~flat", "");
      const d = files.includes(styled) ? diff(pix[`${styled}@160`], pix[`${f}@160`]) : 0;
      return [styled, Math.round(d * 1000) / 1000];
    });
  const rerolls = files
    .filter((f) => f.endsWith("~a.svg"))
    .map((f) => {
      const b = f.replace("~a", "~b");
      const d = files.includes(b) ? diff(pix[`${f}@80`], pix[`${b}@80`]) : 0;
      return [f.replace("~a.svg", ""), Math.round(d * 1000) / 1000];
    });
  const out = {
    asks: asks.length,
    near_identical_pairs: `${near.length}/${pairs}`,
    near_identical_rate: Math.round((near.length / Math.max(pairs, 1)) * 1000) / 10,
    near,
    styles_visible: `${styles.filter(([, d]) => d >= 0.1).length}/${styles.length}`,
    styles,
    rerolls_visible: `${rerolls.filter(([, d]) => d >= 0.06).length}/${rerolls.length}`,
    rerolls,
  };
  console.log(JSON.stringify(out, null, 1));
})();
