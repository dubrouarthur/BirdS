// A deck asked in the chat and edited, on the demo server (no model).
//   .venv/bin/python scripts/serve.py --demo --port 9072 &
//   BIRD_URL=http://127.0.0.1:9072/ SHOTS=/tmp/shots node tests/e2e/office_editor.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Since the canvas (decks and documents, 6be8e48, « one deliverable, one card » 109a911), « Prépare une présentation
// pptx… » opens the deck in the canvas; the old in-chat file preview and its editor dialog (previews.js deckPreview)
// only draw a v2 make_* file. The editing is the canvas' now: checked here are the slides, an inline title edit that
// makes one new version, a theme, the card's « Ouvrir » and .pptx, on a laptop and a phone (the sheet opened from the
// card or its toast), no horizontal scroll, no console error, no third-party request.
const { chromium, devices } = require("playwright");
const fs = require("fs");
const path = require("path");
const { closeMenus, openReady, pickTheme, versionCount } = require("./canvas-ui.js");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9072/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");

function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}

async function idle(page) {
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
}

async function run(name, options) {
  console.log(name);
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ ...options, locale: "fr-FR" });
  const page = await ctx.newPage();
  const errors = [];
  const external = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("request", (r) => !r.url().startsWith(URL) && !/^(blob|data|about):/.test(r.url()) && external.push(r.url()));
  await page.addInitScript(() => {
    try {
      const prefs = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
      if (!prefs.welcomed) localStorage.setItem("bird.prefs", JSON.stringify({ ...prefs, welcomed: true }));
    } catch {}
  });
  await page.goto(URL);
  await page.fill("#composer-input", "Prépare une présentation pptx sur la sobriété numérique");
  await page.press("#composer-input", "Control+Enter");
  // the conversation's modules may still be on their way: the message is a turn once they are in
  await page.waitForSelector(".turn-user", { timeout: 15000 });
  await idle(page);
  const phone = name !== "desktop";
  if (phone) check((await openReady(page)) !== "none", "phone: the card (or its toast) opens the deck");
  await page.waitForSelector("#canvas:not([hidden]) .cv-slide", { timeout: 20000 });
  await page.waitForSelector("#canvas .cv-status:not(.is-writing)", { state: "attached", timeout: 60000 });
  const layouts = await page.locator("#canvas .cv-slide").evaluateAll((els) => els.map((e) => e.dataset.layout));
  check(layouts[0] === "cover" && layouts.length >= 5, `a cover and its slides (${layouts.join(", ")})`);
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}-deck.png`) });

  // an inline edit of the title (a laptop: a phone edits through « Demander à Bird »): one new version, words kept
  if (!phone) {
    const v0 = await versionCount(page);
    const title = page.locator('#canvas [data-path="title"]').first();
    await title.click();
    await page.keyboard.press("End");
    await page.keyboard.type(" en 2025");
    await page.keyboard.press("Enter");
    await page.waitForFunction((n) => document.querySelectorAll("#canvas .cv-versions .cv-ver").length === n + 1, v0, { timeout: 5000 });
    check((await title.innerText()).endsWith("en 2025"), `the edited title is kept (« ${await title.innerText()} »)`);
    check((await versionCount(page)) === v0 + 1, `the edit is one new version (${v0} → ${v0 + 1})`);
  }
  // a theme: drawn at once
  await pickTheme(page, "warm");
  await page.waitForSelector("#canvas .cv-body.cvt-warm", { timeout: 3000 });
  check(true, "the Terracotta theme is drawn");
  await closeMenus(page);
  await page.screenshot({ path: path.join(SHOTS, `${name}-deck-edited.png`) });

  // the chat's card: « Ouvrir » and the .pptx, one card for the deck (no second file card)
  if (await page.evaluate(() => !!document.querySelector(".main")?.inert)) await page.locator('#canvas [data-k="close"]').click();
  const card = page.locator(".turn-bird").last().locator(".cv-card");
  check((await card.count()) === 1, "one card for the deck in the answer");
  check((await card.locator('[data-act^="cv-open-"]').count()) === 1 && (await card.locator('[data-act^="cv-pptx-"]').count()) === 1, "the card offers « Ouvrir » and the .pptx");
  check((await page.locator(".turn-bird").last().locator(".cards .file-card").count()) === 0, "no second file card");

  const sw = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check(sw <= 1, "no horizontal scroll");
  check(!errors.filter((e) => !/favicon|ERR_ABORTED/.test(e)).length, `no console errors ${errors.join(" | ")}`);
  check(!external.length, `no third-party request ${external.join(" ")}`);
  await browser.close();
}

(async () => {
  await run("desktop", { viewport: { width: 1440, height: 900 }, colorScheme: "light" });
  await run("iphone", { ...devices["iPhone 14"], colorScheme: "dark" });
  console.log("all good");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
