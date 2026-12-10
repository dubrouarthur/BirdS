// « Votre empreinte avec Bird », the carte sobriété and the small delights, in the browser, on the demo server with its
// opt-in energy estimate:
//   .venv/bin/python scripts/serve.py --demo --demo-energy --port 9213 &
//   BIRD_URL=http://127.0.0.1:9213/ SHOTS=/tmp/shots node tests/e2e/green.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks: the empty Empreinte page's drawing and its button; the bird lands and the receipt's leaf sprouts when an
// answer is metered; the drop, the battery and the estimate after two answers; the card's dialog, its PNG (drawn in
// the page) and SVG downloads; the Konami flock; no third-party request, no console error, no horizontal scroll.
// Screenshots at 360 px and 1440 px, light and dark (look at them). ONLY=<config part> narrows, LANG_UI=en for English.
const { chromium } = require("playwright");
const { navTo } = require("./nav-ui"); // the profile menu's entries (UI/UX batch B)
const fs = require("fs");
const path = require("path");
const OUT = (process.env.SHOTS || path.join(__dirname, "shots")) + "/";
fs.mkdirSync(OUT, { recursive: true });
const URL = process.env.BIRD_URL || "http://127.0.0.1:9213/";
const ONLY = process.env.ONLY || "";
const CONFIGS = [
  { name: "desk-light", viewport: { width: 1440, height: 900 }, colorScheme: "light" },
  { name: "desk-dark", viewport: { width: 1440, height: 900 }, colorScheme: "dark" },
  { name: "m360-light", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
];
async function send(p, text) {
  const before = await p.locator(".turn-user").count();
  for (let i = 0; i < 3; i++) {
    await p.fill("#composer-input", text);
    await p.press("#composer-input", "Control+Enter");
    await p.waitForTimeout(1200);
    if ((await p.locator(".turn-user").count()) > before) break;
  }
  await p.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
  await p.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
}
async function openFootprint(p) {
  if (await p.isVisible("#btn-footprint")) await p.click("#btn-footprint");
  else {
    if (!(await p.isVisible("#nav-footprint"))) await p.click("#btn-menu");
    await navTo(p, "#nav-footprint");
  }
  await p.waitForSelector('[data-fp="hero"], [data-fp="empty"]');
  await p.waitForTimeout(1600);
}
(async () => {
  const b = await chromium.launch();
  const problems = [];
  for (const cfg of CONFIGS) {
    if (ONLY && !cfg.name.includes(ONLY)) continue;
    const ctx = await b.newContext({ ...cfg, acceptDownloads: true, locale: "fr-FR" });
    await ctx.addInitScript((lang) => { if (!localStorage.getItem("bird.prefs")) localStorage.setItem("bird.prefs", JSON.stringify({ lang, theme: "system", welcomed: true })); }, process.env.LANG_UI || "fr");
    const p = await ctx.newPage();
    p.on("console", (m) => m.type() === "error" && problems.push(`${cfg.name} console: ${m.text()}`));
    p.on("pageerror", (e) => problems.push(`${cfg.name} pageerror: ${e.message}`));
    p.on("request", (r) => { if (!r.url().startsWith(URL.replace(/\/$/, "")) && !r.url().startsWith("blob:") && !r.url().startsWith("data:")) problems.push(`${cfg.name} third party: ${r.url()}`); });
    await p.goto(URL);
    await p.waitForTimeout(1200);
    // empty Empreinte page
    await openFootprint(p);
    if (!(await p.locator('[data-fp="empty"]').count())) problems.push(`${cfg.name}: no empty panel`);
    await p.screenshot({ path: `${OUT}${cfg.name}-empty.png` });
    await p.click(".sob-empty-cta");
    await p.waitForTimeout(400);
    // an answer: the landing + sprout classes
    await send(p, "Bonjour");
    const fresh = await p.evaluate(async () => {
      for (let i = 0; i < 30; i++) {
        if (document.querySelector(".receipt-chip.dl-fresh") && document.querySelector(".byline.dl-landing")) return true;
        await new Promise((r) => setTimeout(r, 50));
      }
      return false;
    });
    if (!fresh) problems.push(`${cfg.name}: no landing/sprout`);
    await p.waitForTimeout(250);
    await p.screenshot({ path: `${OUT}${cfg.name}-landing.png` });
    await send(p, "Cherche des sources sur les petits modèles");
    await p.waitForTimeout(1500);
    await openFootprint(p);
    const panel = p.locator('[data-fp="green"]');
    if (!(await panel.count())) problems.push(`${cfg.name}: no green panel`);
    else {
      await panel.scrollIntoViewIfNeeded();
      await p.waitForTimeout(1500);
      await panel.screenshot({ path: `${OUT}${cfg.name}-panel.png` });
    }
    await p.screenshot({ path: `${OUT}${cfg.name}-fp.png`, fullPage: true });
    const [sw, cw] = await p.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
    if (sw > cw + 1) problems.push(`${cfg.name}: horizontal scroll ${sw} > ${cw}`);
    // all history
    await p.click('.page-body .segs button:nth-child(2), #view-footprint .segs button:nth-child(2)').catch(() => {});
    await p.waitForTimeout(1200);
    await p.screenshot({ path: `${OUT}${cfg.name}-fp-all.png`, fullPage: true });
    // the card
    await p.click(".sob-card-open");
    await p.waitForSelector(".sob-card-dialog[open] .sob-card-img");
    await p.waitForTimeout(600);
    await p.screenshot({ path: `${OUT}${cfg.name}-card-dialog.png` });
    const [dl] = await Promise.all([p.waitForEvent("download"), p.click('[data-act="card-png"]')]);
    const pngPath = `${OUT}${cfg.name}-carte.png`;
    await dl.saveAs(pngPath);
    const size = fs.statSync(pngPath).size;
    if (size < 10000) problems.push(`${cfg.name}: png too small ${size}`);
    const [dl2] = await Promise.all([p.waitForEvent("download"), p.click('[data-act="card-svg"]')]);
    await dl2.saveAs(`${OUT}${cfg.name}-carte.svg`);
    await p.keyboard.press("Escape");
    await p.waitForTimeout(300);
    // Easter egg
    await p.locator("body").click({ position: { x: 5, y: 300 } }).catch(() => {});
    await p.evaluate(() => document.activeElement?.blur());
    for (const k of ["ArrowUp", "ArrowUp", "ArrowDown", "ArrowDown", "ArrowLeft", "ArrowRight", "ArrowLeft", "ArrowRight", "b", "a"]) await p.keyboard.press(k);
    await p.waitForTimeout(1300);
    if (!(await p.locator(".dl-flock").count())) problems.push(`${cfg.name}: no flock`);
    await p.screenshot({ path: `${OUT}${cfg.name}-flock.png` });
    await p.waitForTimeout(1000);
    await p.screenshot({ path: `${OUT}${cfg.name}-flock-toast.png` });
    await ctx.close();
  }
  await b.close();
  console.log(problems.length ? problems.join("\n") : "OK");
  if (problems.length) process.exitCode = 1;
})();
