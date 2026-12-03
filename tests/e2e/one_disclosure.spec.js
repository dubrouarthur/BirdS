// Audit 03/12/2026, deferred items, on the demo server: #21 a turn shows ONE disclosure for its work (steps and
// reasoning together), while it runs and once done, never a « Réflexion » fold beside the steps; #32 on a phone the
// chat card of a deck shows its cover across the card (a real preview, a tap opens the deck), on a laptop a small one.
//   BIRD_RATE_LIMIT=0 .venv/bin/python -I scripts/serve.py --demo --port 9377
//   BIRD_URL=http://127.0.0.1:9377/ SHOTS=/tmp/shots node tests/e2e/one_disclosure.spec.js
// At 1280 px and 360 px, light and dark. No page error, no third party, no horizontal scroll. Look at the shots.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9377/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
fs.mkdirSync(SHOTS, { recursive: true });

function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}

/** The top-level disclosures of the last answer (a disclosure inside another one is part of it). */
const topFolds = (page) =>
  page.evaluate(() => {
    const t = [...document.querySelectorAll(".turn-bird")].at(-1);
    if (!t) return [];
    return [...t.querySelectorAll("details")]
      .filter((d) => !d.parentElement.closest("details") && !d.closest(".cv-card, .dk-card, .md"))
      .map((d) => d.className.split(" ")[0]);
  });

async function send(page, text) {
  await page.fill("#composer-input", text);
  await page.keyboard.press("Control+Enter");
  const seen = [];
  for (let k = 0; k < 120; k++) {
    await page.waitForTimeout(100);
    seen.push((await topFolds(page)).join(","));
    if (k > 3 && (await page.evaluate(() => !document.querySelector('.turn-bird[aria-busy="true"]')))) break;
  }
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
  await page.waitForTimeout(500);
  return seen;
}

async function fresh(browser, options, scheme) {
  const ctx = await browser.newContext({ ...options, locale: "fr-FR", colorScheme: scheme });
  await ctx.addInitScript(() => {
    if (window.top !== window) return;
    localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true, thinking: true, thinkingV: 2 }));
    localStorage.setItem("bird.reflexion", "auto");
  });
  const page = await ctx.newPage();
  page.errors = [];
  page.external = [];
  page.on("pageerror", (e) => page.errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && page.errors.push(m.text()));
  page.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith(URL) && !/^(blob|data|about):/.test(u)) page.external.push(u);
  });
  await page.goto(URL);
  return { ctx, page };
}

async function flow(browser, options, scheme, tag) {
  const { ctx, page } = await fresh(browser, options, scheme);
  // #21: a web search with a reasoning (Auto in the demo): steps and reasoning, one fold all along
  const seen = await send(page, "Fais une recherche sur le vélo en ville et résume");
  const most = Math.max(...seen.map((s) => (s ? s.split(",").length : 0)));
  check(most <= 1, `${tag}: one work disclosure at a time while it runs (${[...new Set(seen)].filter(Boolean).join(" | ")})`);
  check((await topFolds(page)).length === 1, `${tag}: one once done (${(await topFolds(page)).join(",")})`);
  const fold = page.locator(".turn-bird").last().locator("details").first();
  await fold.locator("summary").first().click();
  await page.waitForTimeout(300);
  const reasoning = page.locator(".turn-bird").last().locator(".work-h-reasoning");
  check((await reasoning.count()) === 1, `${tag}: the reasoning is a section of it, not a fold of its own`);
  await page.locator(".turn-bird").last().screenshot({ path: path.join(SHOTS, `fold-${tag}-1-search.png`) });

  // #32: the deck's card
  await send(page, "Fais une présentation sur le vélo en ville");
  await page.waitForTimeout(800);
  if (await page.evaluate(() => !!document.querySelector(".main")?.inert)) await page.locator('#canvas [data-k="close"]').click();
  const card = page.locator(".turn-bird").last().locator(".cv-card");
  const [cw, tw] = await card.evaluate((c) => [c.getBoundingClientRect().width, c.querySelector(".cv-dthumb").getBoundingClientRect().width]);
  const phone = (options.viewport?.width || 1280) <= 480;
  check(phone ? tw > cw * 0.8 : tw < 160, `${tag}: the cover is ${phone ? "across the card" : "a small picture"} (${Math.round(tw)} of ${Math.round(cw)} px)`);
  await card.scrollIntoViewIfNeeded();
  await card.screenshot({ path: path.join(SHOTS, `fold-${tag}-2-card.png`) });
  await card.locator(".cv-dthumb").click();
  await page.waitForSelector("#canvas:not([hidden]) .cv-deck .cv-slide", { timeout: 8000 });
  check(true, `${tag}: a tap on the cover opens the deck`);

  check(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), `${tag}: no horizontal scroll`);
  check(!page.errors.length, `${tag}: no page error (${page.errors.join(" | ")})`);
  check(!page.external.length, `${tag}: no third party (${page.external.join(" ")})`);
  await ctx.close();
}

(async () => {
  const browser = await chromium.launch();
  const configs = [
    ["desk-light", { viewport: { width: 1280, height: 900 } }, "light"],
    ["desk-dark", { viewport: { width: 1280, height: 900 } }, "dark"],
    ["phone-light", { viewport: { width: 360, height: 780 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 }, "light"],
    ["phone-dark", { viewport: { width: 360, height: 780 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 }, "dark"],
  ].filter(([n]) => !ONLY || n === ONLY);
  let failed = 0;
  for (const [tag, options, scheme] of configs) {
    console.log(`\n[${tag}]`);
    try {
      await flow(browser, options, scheme, tag);
    } catch (e) {
      failed += 1;
      console.error(String(e));
    }
  }
  await browser.close();
  process.exit(failed ? 1 : 0);
})();
