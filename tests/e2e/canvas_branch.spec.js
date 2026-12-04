// The canvas follows the branch of the conversation (canvas-branch.js), on the demo server (no model):
//   BIRD_RATE_LIMIT=0 BIRD_IMG_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9317 &
//   BIRD_URL=http://127.0.0.1:9317/ SHOTS=/tmp/shots node tests/e2e/canvas_branch.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// A deck, then « ajoute une slide sur les risques » (v2, 9 slides). « Régénérer » on that answer edits v1 again: the
// deck has 9 slides, not 10 (the added slide is not added twice). « ‹ 1/2 » shows the first answer and its v2;
// « 2/2 › » the regenerated one and its v3. Every version stays in the canvas history. 360 px and 1280 px, light and
// dark; no third-party request, no script error.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9317/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
fs.mkdirSync(SHOTS, { recursive: true });
const CONFIGS = [
  { name: "desk-light", viewport: { width: 1280, height: 900 }, colorScheme: "light" },
  { name: "desk-dark", viewport: { width: 1280, height: 900 }, colorScheme: "dark" },
  { name: "m360-light", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
];

function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}

async function idle(page) {
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
  await page.waitForTimeout(300);
}

async function closeSheet(page) {
  if (await page.evaluate(() => !!document.querySelector(".main")?.inert))
    await page.locator('#canvas [data-k="close"]').click();
}

async function say(page, text) {
  await closeSheet(page);
  await page.fill("#composer-input", text);
  await page.keyboard.press("Control+Enter");
  await page.waitForTimeout(150);
  await idle(page);
}

/** The deck as the canvas holds it: the version shown, how many versions, its slide count. */
async function deck(page) {
  return page.evaluate(() => {
    const conv = JSON.parse(localStorage.getItem(`bird.conv.${JSON.parse(localStorage.getItem("bird.convs"))[0].id}`));
    const list = Object.values(conv.canvas?.list || {});
    const a = list[0];
    const v = a.versions[a.cur];
    return { n: v.n, count: a.versions.length, slides: (v.doc.blocks || []).length, decks: list.length };
  });
}

async function run(cfg) {
  console.log(cfg.name);
  const browser = await chromium.launch();
  const { name, colorScheme, ...options } = cfg;
  const ctx = await browser.newContext({ ...options, locale: "fr-FR", colorScheme });
  const page = await ctx.newPage();
  const errors = [];
  const external = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && !/frame-ancestors|Refused to frame|connect-src 'none'|Refused to connect/.test(m.text()) && errors.push(m.text()));
  page.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith(URL) && !/^(blob|data|about):/.test(u)) external.push(u);
  });
  await page.goto(URL);
  await page.locator("#welcome-start").click({ timeout: 8000 }).catch(() => {});

  await say(page, "Fais une présentation sur le plan vélo de l'entreprise");
  const v1 = await deck(page);
  check(v1.n === 1 && v1.slides > 0, `deck v1 made (${v1.slides} blocks)`);
  await say(page, "ajoute une slide sur les risques");
  const v2 = await deck(page);
  check(v2.n === 2 && v2.slides === v1.slides + 1, `v2 adds one slide (${v2.slides} blocks)`);

  await closeSheet(page);
  await page.locator('.turn-bird [data-act="regenerate"]').last().click(); // « Refaire autrement » opens its menu
  await page.locator('.turn-bird [data-act="redo-retry"]').last().click();
  await page.waitForTimeout(500);
  await idle(page);
  const v3 = await deck(page);
  check(v3.slides === v1.slides + 1, `regenerate edits v1 again: one added slide, not two (${v3.slides} blocks)`);
  check(v3.n === 3 && v3.count === 3 && v3.decks === 1, "the regenerated edit is v3, v2 kept in the history");
  await closeSheet(page);
  await page.screenshot({ path: path.join(SHOTS, `canvas-branch-regen-${name}.png`) });

  const pager = page.locator(".turn-bird .cx-pager").last();
  check((await pager.getAttribute("data-versions")) === "2/2", "the answer pager says 2/2");
  await pager.locator('[data-act="ver-prev"]').click();
  await page.waitForTimeout(300);
  check((await deck(page)).n === 2, "« ‹ 1/2 »: the first answer's version (v2) is shown");
  await page.locator(".turn-bird .cx-pager").last().locator('[data-act="ver-next"]').click();
  await page.waitForTimeout(300);
  check((await deck(page)).n === 3, "« 2/2 › »: the regenerated answer's version (v3) is shown");
  const card = page.locator(".cv-card").last();
  if (await card.count()) await card.scrollIntoViewIfNeeded().catch(() => {});
  await page.screenshot({ path: path.join(SHOTS, `canvas-branch-pager-${name}.png`) });

  check(!(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)), "no horizontal scroll");
  check(external.length === 0, `no third-party request (${external.slice(0, 2).join(", ")})`);
  check(errors.length === 0, `no script error (${errors.slice(0, 2).join(" | ")})`);
  await browser.close();
}

(async () => {
  for (const cfg of CONFIGS) await run(cfg);
  console.log("canvas_branch: all checks passed");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
