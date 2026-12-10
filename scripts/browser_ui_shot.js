// « Page lue dans un navigateur » in the real page (docs/BROWSER.md): one live turn per shot on a local server whose
// read_page has a local Bird Browser (scripts/browser_eval.py --serve), « Ce que Bird a fait » opened on the read step;
// light / dark, 360 px and desktop; no third-party request from the page.
//
//   .venv/bin/python scripts/browser_eval.py --serve &          # prints BIRD_URL=…
//   BIRD_URL=http://127.0.0.1:PORT/ SHOTS=docs/screenshots node scripts/browser_ui_shot.js
//
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const pw = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9271/";
const SHOTS = process.env.SHOTS || path.join(process.cwd(), "browser-shots");
const ASK = "Lis la page https://odre.opendatasoft.com/explore/ et dis-moi combien de jeux de données compte ce catalogue.";
const failures = [];
const check = (cond, what) => {
  console.log(`  ${cond ? "ok  " : "FAIL"}  ${what}`);
  if (!cond) failures.push(what);
};

async function run(browser, size, theme) {
  const tag = `${size[0]}-${theme}`;
  console.log(`# ${tag}`);
  const ctx = await browser.newContext({ locale: "fr-FR", colorScheme: theme, ...size[1] });
  const page = await ctx.newPage();
  const errors = [];
  const outside = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("request", (r) => {
    const u = new globalThis.URL(r.url());
    if (!["127.0.0.1", "localhost"].includes(u.hostname) && !/^(data|blob):/.test(u.protocol)) outside.push(r.url());
  });
  await page.goto(URL);
  await page.locator("#welcome-start").click({ timeout: 5000 }).catch(() => {});
  await page.fill("#composer-input", ASK);
  await page.locator("#btn-send").click();
  await page.waitForSelector(".turn-bird .steps-count", { timeout: 240000 });
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 240000 });
  await page.waitForTimeout(800);
  const turn = page.locator(".turn-bird").last();
  await turn.locator(".steps-count").first().click();
  await page.waitForTimeout(300);
  // open the read step (a single row, or the group of reads)
  const row = turn.locator(".step").filter({ has: page.locator(".badge-src", { hasText: /navigateur/ }) }).first();
  check((await row.count()) > 0, `${tag}: the read step says « navigateur »`);
  await row.locator("summary").first().click().catch(() => {});
  await page.waitForTimeout(400);
  const card = turn.locator(".step-browser").first();
  check((await card.count()) > 0, `${tag}: « Page lue dans un navigateur » card`);
  const caption = (await card.innerText().catch(() => "")).replace(/\s+/g, " ");
  check(/Page lue dans un navigateur/.test(caption) && /Source/.test(caption), `${tag}: card text (${caption.slice(0, 90)})`);
  const img = card.locator("img.step-browser-shot");
  const loaded = (await img.count()) && (await img.evaluate((i) => i.complete && i.naturalWidth > 0 && i.src.startsWith("blob:")));
  check(!!loaded, `${tag}: thumbnail drawn from a blob: address`);
  check(!!(await img.getAttribute("alt").catch(() => "")), `${tag}: thumbnail has a text alternative`);
  const scrollW = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  check(scrollW <= 1, `${tag}: no horizontal scroll (${scrollW})`);
  check(!errors.length, `${tag}: no page error ${errors.join(" ")}`);
  check(!outside.length, `${tag}: no third-party request ${outside.join(" ")}`);
  fs.mkdirSync(SHOTS, { recursive: true });
  await card.scrollIntoViewIfNeeded().catch(() => {});
  const file = path.join(SHOTS, `browser-read-${tag}.png`);
  await page.screenshot({ path: file, fullPage: false });
  console.log(`  shot ${file}`);
  await ctx.close();
}

(async () => {
  const browser = await pw.chromium.launch();
  const sizes = [
    ["1440", { viewport: { width: 1440, height: 1000 } }],
    ["360", { viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true }],
  ];
  const only = process.env.ONLY || "";
  for (const size of sizes)
    for (const theme of ["light", "dark"]) if (!only || `${size[0]}-${theme}`.match(only)) await run(browser, size, theme);
  await browser.close();
  console.log(failures.length ? `FAILED ${failures.length}` : "all ok");
  process.exit(failures.length ? 1 : 0);
})();
