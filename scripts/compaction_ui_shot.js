// « Contexte résumé » in the real page (scripts/compaction_demo.py: scripted model, small history budget): four
// long turns, then the badge under the last answer and its panel (FR: the facts kept; EN: the extractive line); light / dark, 360 px and desktop, FR and EN; no
// third-party request, no horizontal scroll, the panel inside the screen, Escape closes it.
//
//   .venv/bin/python scripts/compaction_demo.py --port 9273 &
//   BIRD_URL=http://127.0.0.1:9273/ SHOTS=docs/screenshots node scripts/compaction_ui_shot.js
//
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const pw = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9273/";
const SHOTS = process.env.SHOTS || path.join(process.cwd(), "compaction-shots");
const ASKS = {
  fr: [
    "Bonjour Bird ! J'ai besoin d'aide pour un projet qui me tient à cœur depuis des semaines. On part à Lisbonne avec ma sœur du 14 au 19 mars et notre budget total ne doit pas dépasser 1 450 euros pour nous deux.",
    "Et pour le logement, plutôt hôtel ou appartement ?",
    "Quel quartier conseilles-tu ?",
    "Que faire le premier jour ?",
  ],
  en: [
    "Hi Bird! I need help with a trip I've been planning for weeks. We fly to Lisbon on 14 March and our total budget is 1,450 euros for two.",
    "Hotel or flat?",
    "Which area do you suggest?",
    "What should we do on day one?",
  ],
};
const failures = [];
const check = (cond, what) => {
  console.log(`  ${cond ? "ok  " : "FAIL"}  ${what}`);
  if (!cond) failures.push(what);
};

async function send(page, text) {
  await page.fill("#composer-input", text);
  await page.locator("#btn-send").click();
  await page.waitForFunction(() => document.querySelectorAll(".turn-bird").length > 0, null, { timeout: 30000 });
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
  await page.waitForTimeout(300);
}

async function run(browser, size, theme, lang) {
  const tag = `${lang}-${size[0]}-${theme}`;
  console.log(`# ${tag}`);
  const ctx = await browser.newContext({ locale: lang === "en" ? "en-GB" : "fr-FR", colorScheme: theme, ...size[1] });
  await ctx.addInitScript((l) => {
    try {
      const p = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
      localStorage.setItem("bird.prefs", JSON.stringify({ ...p, lang: l }));
    } catch {}
  }, lang);
  const page = await ctx.newPage();
  const errors = [];
  const outside = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("request", (r) => {
    const u = new globalThis.URL(r.url());
    if (!["127.0.0.1", "localhost"].includes(u.hostname) && !u.protocol.startsWith("data")) outside.push(r.url());
  });
  await page.goto(URL);
  await page.locator("#welcome-start").click({ timeout: 5000 }).catch(() => {});
  for (const a of ASKS[lang]) await send(page, a);
  const last = page.locator(".turn-bird").last();
  const badge = last.locator(".cn-badge");
  check((await badge.count()) === 1, `${tag}: badge under the last answer`);
  check((await page.locator(".cn-badge").count()) === 1, `${tag}: one badge only (the last answer)`);
  await badge.click();
  await page.waitForTimeout(250);
  const pop = last.locator(".cn-pop");
  check((await pop.count()) === 1, `${tag}: panel opens`);
  check((await badge.getAttribute("aria-expanded")) === "true", `${tag}: aria-expanded`);
  const text = await pop.innerText();
  // the demo's scripted model restates the French facts only: the English run shows the extractive line instead
  const want = lang === "fr" ? /faits retenus/i : /keeps the essentials/i;
  check(want.test(text), `${tag}: says what was kept (${text.replace(/\n/g, " | ")})`);
  const box = await pop.boundingBox();
  const vw = page.viewportSize().width;
  check(box && box.x >= 0 && box.x + box.width <= vw + 1, `${tag}: panel inside the screen (${box && Math.round(box.x)}..${box && Math.round(box.x + box.width)} of ${vw})`);
  const scrollW = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  check(scrollW <= 1, `${tag}: no horizontal scroll (${scrollW})`);
  fs.mkdirSync(SHOTS, { recursive: true });
  const file = path.join(SHOTS, `context-note-${tag}.png`);
  await page.screenshot({ path: file, fullPage: false });
  console.log(`  shot ${file}`);
  await page.keyboard.press("Escape");
  await page.waitForTimeout(150);
  check((await last.locator(".cn-pop").count()) === 0, `${tag}: Escape closes the panel`);
  check(!errors.length, `${tag}: no page error ${errors.join(" ")}`);
  check(!outside.length, `${tag}: no third-party request ${outside.join(" ")}`);
  await ctx.close();
}

(async () => {
  const browser = await pw.chromium.launch();
  const sizes = [
    ["1440", { viewport: { width: 1440, height: 900 } }],
    ["360", { viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true }],
  ];
  for (const lang of ["fr", "en"])
    for (const size of sizes) for (const theme of ["light", "dark"]) await run(browser, size, theme, lang);
  await browser.close();
  console.log(failures.length ? `FAILED ${failures.length}` : "all ok");
  process.exit(failures.length ? 1 : 0);
})();
