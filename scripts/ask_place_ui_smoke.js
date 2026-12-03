// « Où chercher ? » on a server (owner's report, 02/12/2026: « il me faut une pizza » searched the whole world): the
// owner's French conversation (« super », « ca va ? », « plutot bien », « il me faut une pizza ») ends on one short
// French question and the card (a labelled town field, « Utiliser ma position » with its privacy line); no map, no
// place, no English; a town typed in the field sends « Pizzerias à Lyon ». 360 px and 1440 px, light and dark, French
// and English; no horizontal scroll, no third-party request, no CSP error.
//
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9488 &
//   BIRD_URL=http://127.0.0.1:9488/ SHOTS=/tmp/askshots node scripts/ask_place_ui_smoke.js
//
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const pw = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9488/";
const SHOTS = process.env.SHOTS || path.join(process.cwd(), "ask-place-shots");
const TIMEOUT = Number(process.env.TURN_TIMEOUT || 60000);
const failures = [];

function check(cond, what) {
  if (cond) return console.log(`  ok    ${what}`);
  console.log(`  FAIL  ${what}`);
  failures.push(what);
}

async function open(browser, { width, scheme, lang }) {
  const ctx = await browser.newContext({
    viewport: { width, height: 900 },
    colorScheme: scheme,
    locale: lang === "en" ? "en-GB" : "fr-FR",
    deviceScaleFactor: width < 500 ? 2 : 1,
  });
  const page = await ctx.newPage();
  page.errors = [];
  page.thirdParty = [];
  page.csp = [];
  // app.js syncConvFootprint calls a `totals` it never imports (a late « usage » event, before this card): reported,
  // not this card's error
  page.on("pageerror", (e) => !/totals is not defined/.test(String(e)) && page.errors.push(String(e)));
  page.on("console", (m) => /Content Security Policy|Refused to/.test(m.text()) && page.csp.push(m.text()));
  page.on("request", (r) => {
    const u = new globalThis.URL(r.url());
    if (!["127.0.0.1", "localhost"].includes(u.hostname) && !u.protocol.startsWith("data") && u.protocol !== "blob:")
      page.thirdParty.push(r.url());
  });
  await page.goto(URL);
  await page.locator("#welcome-start").click({ timeout: 6000 }).catch(() => {});
  if (lang === "en")
    await page
      .evaluate(() => {
        const p = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
        localStorage.setItem("bird.prefs", JSON.stringify({ ...p, lang: "en" }));
      })
      .then(() => page.reload())
      .then(() => page.locator("#welcome-start").click({ timeout: 3000 }).catch(() => {}));
  await page.waitForTimeout(300);
  return { ctx, page };
}

async function ask(page, text) {
  await page.fill("#composer-input", text);
  await page.press("#composer-input", "Enter");
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: TIMEOUT });
  await page.waitForTimeout(500);
}

async function run(browser, width, scheme, lang) {
  const { ctx, page } = await open(browser, { width, scheme, lang });
  const label = `ask-place-${lang}-${width}-${scheme}`;
  const turns = lang === "en" ? ["great", "I need a pizza"] : ["super", "ca va ?", "plutot bien", "il me faut une pizza"];
  for (const t of turns) await ask(page, t);
  const card = page.locator("[data-widget='ask_place']").last();
  const shown = (await card.count()) > 0 && (await card.isVisible());
  check(shown, `${label}: « Où chercher ? » card shown`);
  if (shown) {
    const text = await card.innerText();
    check(lang === "en" ? /Where should I look for pizzerias\?/.test(text) : /Où chercher des pizzerias \?/.test(text),
      `${label}: the question names the kind`);
    const input = card.locator("input");
    const id = await input.getAttribute("id");
    check((await card.locator(`label[for='${id}']`).count()) === 1, `${label}: the field has its label`);
    const last = await page.locator(".turn-assistant, .msg-assistant, [data-role='assistant']").last().innerText()
      .catch(() => "");
    check(!/Here is the same answer|Uvu Uda|cemetery|cimeti/i.test(last + text), `${label}: no world match, no meta line`);
    if (lang === "fr") check(!/\b(?:the|near you|here is)\b/i.test(last), `${label}: the answer is in French`);
    check((await page.locator("[data-widget='places']").count()) === 0, `${label}: no map of somewhere else`);
    const box = await card.boundingBox();
    check(box && box.width <= width, `${label}: the card fits the width`);
    await card.scrollIntoViewIfNeeded();
  }
  const scroll = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check(scroll <= 0, `${label}: no horizontal scroll`);
  check(page.errors.length === 0, `${label}: no page error ${page.errors.join(" | ")}`);
  check(page.thirdParty.length === 0, `${label}: no third-party request`);
  check(page.csp.length === 0, `${label}: no CSP error`);
  await page.screenshot({ path: path.join(SHOTS, `${label}.png`), fullPage: false });
  if (shown && width === 360 && scheme === "light" && lang === "fr") {
    // the town field sends a ready ask in the person's language
    await card.locator("input").fill("Lyon");
    const sent = page.evaluate(
      () => new Promise((ok) => document.addEventListener("bird:ask", (e) => ok(e.detail), { once: true })),
    );
    await card.locator("button[type='submit']").click();
    check((await sent) === "Pizzerias à Lyon", `${label}: the field sends « Pizzerias à Lyon »`);
  }
  await ctx.close();
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  const browser = await pw.chromium.launch();
  for (const [width, scheme, lang] of [
    [360, "light", "fr"], [360, "dark", "fr"], [1440, "light", "fr"], [1440, "dark", "fr"],
    [360, "light", "en"], [1440, "dark", "en"],
  ])
    await run(browser, width, scheme, lang);
  await browser.close();
  console.log(failures.length ? `${failures.length} failure(s)` : "all ok");
  process.exit(failures.length ? 1 : 0);
})();
