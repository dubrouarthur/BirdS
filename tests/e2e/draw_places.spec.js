// Drawings (draw_scene) and « Où chercher ? » (a kind of place asked with no place), end to end on the demo server
// (recorded answers, no model). Neither had a spec of its own (e2e review of 03/12/2026: only update.spec drew a cat).
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9495 &
//   BIRD_URL=http://127.0.0.1:9495/ SHOTS=/tmp/shots node tests/e2e/draw_places.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks, on a laptop and a 360 px phone, light and dark:
//   1. « Dessine un chat »: one drawing card (an SVG with its accessible name), SVG and PNG downloads, the source and
//      licence line, 2-3 next steps;
//   2. a next step clicked: the new version is drawn (« Version 2 », the hat in the picture's description), the
//      versions list opens (aria-expanded) and offers version 1 back, new next steps (continuity rule, CLAUDE.md);
//   3. « il me faut une pizza »: no world search, the « Où chercher des pizzerias ? » card with a labelled field,
//      « Utiliser ma position » and its privacy line; a place typed and « Chercher » sends « Pizzerias à Lyon »;
//   4. everywhere: no horizontal scroll, no page or console error, no third-party request.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9495/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";

function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`ok - ${what}`);
}

async function ask(page, text) {
  const before = await page.locator(".turn-user").count();
  await page.fill("#composer-input", text);
  await page.keyboard.press("Control+Enter");
  await answered(page, before);
}

async function answered(page, before) {
  await page.waitForFunction((n) => document.querySelectorAll(".turn-user").length > n, before, { timeout: 15000 });
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
}

// the next steps come after « final » (the « suggestions » event): the real row, not the ghost that holds its place
async function chips(turn) {
  await turn.locator(".chips-row:not(.chips-ghost) .mchip").first().waitFor({ timeout: 15000 });
  return turn.locator(".chips-row:not(.chips-ghost) .mchip").allInnerTexts();
}

async function run(browser, { name, phone, scheme }) {
  const ctx = await browser.newContext({
    viewport: phone ? { width: 360, height: 760 } : { width: 1280, height: 860 },
    isMobile: phone,
    hasTouch: phone,
    colorScheme: scheme,
    locale: "fr-FR",
    timezoneId: "Europe/Paris",
  });
  const page = await ctx.newPage();
  const errors = [];
  const external = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && !/favicon|ERR_ABORTED/.test(m.text()) && errors.push(m.text()));
  page.on("request", (r) => !r.url().startsWith(URL) && !/^(blob|data|about):/.test(r.url()) && external.push(r.url()));
  // a returning visitor: the first-visit welcome is home_quick.spec's
  await page.addInitScript(() => {
    try {
      const prefs = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
      if (!prefs.welcomed) localStorage.setItem("bird.prefs", JSON.stringify({ ...prefs, welcomed: true }));
    } catch {}
  });
  await page.goto(URL);
  await page.waitForSelector("#composer-input");

  // ---- 1. a drawing
  await ask(page, "Dessine un chat");
  let turn = page.locator(".turn-bird").last();
  const card = turn.locator('[data-widget="draw"]');
  check((await card.count()) === 1, `${name}: one drawing card`);
  const svg = card.locator("svg.dr-svg");
  check((await svg.count()) === 1 && (await svg.isVisible()), `${name}: the drawing is drawn`);
  const label = await svg.evaluate((el) => document.getElementById(el.getAttribute("aria-labelledby"))?.textContent || "");
  check(label === "Chat", `${name}: the drawing has its accessible name (« ${label} »)`);
  check(
    (await card.locator('[data-act="draw-svg"]').count()) === 1 && (await card.locator('[data-act="draw-png"]').count()) === 1,
    `${name}: SVG and PNG downloads`,
  );
  const source = (await card.locator(".draw-source").innerText()).trim();
  check(source.length > 0, `${name}: source and licence shown (« ${source} »)`);
  const steps1 = await chips(turn);
  check(steps1.length >= 2 && steps1.length <= 3, `${name}: 2-3 next steps (${steps1.join(" | ")})`);
  await card.scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(SHOTS, `draw-v1-${name}.png`) });

  // ---- 2. a next step: the new version is shown, the history kept
  const hat = steps1.findIndex((s) => /chapeau/i.test(s));
  check(hat >= 0, `${name}: « Ajoute un chapeau de fête » is offered`);
  const before = await page.locator(".turn-user").count();
  await turn.locator(".chips-row:not(.chips-ghost) .mchip").nth(hat).click();
  await answered(page, before);
  turn = page.locator(".turn-bird").last();
  const card2 = turn.locator('[data-widget="draw"]');
  check((await card2.locator("svg.dr-svg").count()) === 1, `${name}: the new version is drawn in the answer`);
  check(/Version 2/.test(await card2.locator(".draw-badge").innerText()), `${name}: « Version 2 » on the card`);
  check(/chapeau/i.test(await card2.locator("p.sr-only").first().textContent()), `${name}: the hat is in the new drawing`);
  const toggle = card2.locator('[data-act="draw-versions"]');
  await toggle.click();
  check((await toggle.getAttribute("aria-expanded")) === "true" && (await card2.locator(".draw-versions").isVisible()), `${name}: the versions open`);
  check((await card2.locator('.draw-versions [data-act="draw-restore"]').count()) >= 1, `${name}: version 1 can be brought back`);
  const steps2 = await chips(turn);
  check(steps2.length >= 2 && steps2.length <= 3 && !steps2.some((s) => /chapeau/i.test(s)), `${name}: new next steps, not the one done (${steps2.join(" | ")})`);
  await card2.scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(SHOTS, `draw-v2-${name}.png`) });

  // ---- 3. « Où chercher ? »: a kind of place with no place is asked, never searched across the world
  await ask(page, "il me faut une pizza");
  turn = page.locator(".turn-bird").last();
  check((await turn.locator('[data-widget="places"], .widget-places').count()) === 0, `${name}: no world search`);
  const askCard = turn.getByText("Où chercher des pizzerias ?");
  check((await askCard.count()) === 1 && (await askCard.isVisible()), `${name}: « Où chercher des pizzerias ? »`);
  const field = turn.getByRole("textbox", { name: /Ville|adresse/i });
  check((await field.count()) === 1, `${name}: the field has a label`);
  check((await turn.getByRole("button", { name: /Utiliser ma position/ }).count()) === 1, `${name}: « Utiliser ma position »`);
  check(/Position arrondie/.test(await turn.innerText()), `${name}: the privacy line of the position`);
  await turn.scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(SHOTS, `places-ask-${name}.png`) });
  const before3 = await page.locator(".turn-user").count();
  await field.fill("Lyon");
  await turn.getByRole("button", { name: "Chercher" }).click();
  await answered(page, before3);
  const sent = (await page.locator(".turn-user").last().innerText()).replace(/\s+/g, " ");
  check(/Pizzerias à Lyon/.test(sent), `${name}: the place typed sends « Pizzerias à Lyon » (« ${sent} »)`);

  // ---- 4. everywhere
  const sw = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check(sw <= 1, `${name}: no horizontal scroll (${sw})`);
  check(errors.length === 0, `${name}: no page or console error ${errors.slice(0, 2).join(" | ")}`);
  check(external.length === 0, `${name}: no third-party request ${external.slice(0, 2).join(" ")}`);
  await ctx.close();
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  const browser = await chromium.launch();
  const configs = [
    { name: "desk-light", phone: false, scheme: "light" },
    { name: "desk-dark", phone: false, scheme: "dark" },
    { name: "m360-light", phone: true, scheme: "light" },
    { name: "m360-dark", phone: true, scheme: "dark" },
  ].filter((c) => !ONLY || c.name === ONLY);
  for (const cfg of configs) await run(browser, cfg);
  await browser.close();
  console.log("all good");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
