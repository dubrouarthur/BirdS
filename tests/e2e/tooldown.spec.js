// « Source unavailable » card in the browser, on the demo server (the scripted outage of the weather service, said so
// by its explicit phrase; the step, the answer and the card are the harness's own words, birds/harness/toolerrors.py):
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9483 &
//   BIRD_URL=http://127.0.0.1:9483/ SHOTS=/tmp/shots node tests/e2e/tooldown.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks: one calm card (role status) with the sentence and « Rien n'a été inventé », no HTTP code or English
// transport text in the card nor in the step; « Réessayer » sends the person's own words again and the recorded
// weather card comes back; no third-party request, no CSP or page error, no horizontal scroll. Screenshots at 1440 and
// 360 px, light and dark, French and English.
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9483/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
fs.mkdirSync(OUT, { recursive: true });
const failures = [];

const CASES = {
  fr: { ask: "/demo source indisponible : météo à Lyon demain", title: "Source momentanément indisponible",
    has: ["La météo a mis trop de temps à répondre", "Rien n'a été inventé"], retry: "Réessayer" },
  en: { ask: "/demo source down: weather in Lyon tomorrow", title: "Source temporarily unavailable", lang: "en",
    has: ["The weather forecast took too long to answer", "Nothing was made up"], retry: "Try again" },
}; // prettier-ignore

function check(cond, what) {
  if (cond) return;
  console.log(`  FAIL  ${what}`);
  failures.push(what);
}

async function open(browser, width, scheme, lang) {
  const ctx = await browser.newContext({
    viewport: { width, height: 1400 },
    colorScheme: scheme,
    locale: lang === "en" ? "en-GB" : "fr-FR",
    deviceScaleFactor: 1,
  });
  const page = await ctx.newPage();
  page.errors = [];
  page.thirdParty = [];
  page.csp = [];
  page.on("pageerror", (e) => page.errors.push(String(e)));
  page.on("console", (m) => /Content Security Policy|Refused to/.test(m.text()) && page.csp.push(m.text()));
  page.on("request", (r) => {
    const u = new globalThis.URL(r.url());
    if (!["127.0.0.1", "localhost"].includes(u.hostname) && !u.protocol.startsWith("data") && u.protocol !== "blob:")
      page.thirdParty.push(r.url());
  });
  await page.goto(URL);
  await page.locator("#welcome-start").click({ timeout: 6000 }).catch(() => {});
  if (lang === "en") {
    await page.evaluate(() => {
      const p = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
      localStorage.setItem("bird.prefs", JSON.stringify({ ...p, lang: "en" }));
    });
    await page.reload();
    await page.locator("#welcome-start").click({ timeout: 3000 }).catch(() => {});
  }
  await page.waitForTimeout(300);
  return { ctx, page };
}

async function ask(page, text) {
  await page.fill("#composer-input", text);
  await page.press("#composer-input", "Control+Enter");
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 30000 });
  await page.waitForTimeout(400);
}

async function run(browser, name, c, width, scheme) {
  const { ctx, page } = await open(browser, width, scheme, c.lang);
  const label = `${name}-${width}-${scheme}`;
  await ask(page, c.ask);
  const cards = page.locator('[data-widget="unavailable"]');
  check((await cards.count()) === 1, `${label}: one unavailable card (${await cards.count()})`);
  const card = cards.last();
  if (await card.count()) {
    check((await card.getAttribute("role")) === "status", `${label}: role status`);
    const text = await card.innerText();
    check(text.includes(c.title), `${label}: title « ${c.title} »`);
    for (const s of c.has) check(text.includes(s), `${label}: card says « ${s} »`);
    check(!/HTTP|could not be reached|Timeout|Error/.test(text), `${label}: no transport text in the card`);
    const box = await card.boundingBox();
    check(box && box.width <= width, `${label}: card fits the screen`);
    const turn = page.locator(".turn-bird").last();
    await turn.scrollIntoViewIfNeeded();
    await turn.screenshot({ path: path.join(OUT, `tooldown-${label}.png`) });
    const steps = await page.locator(".step-summary").allInnerTexts();
    check(steps.every((s) => !/HTTP|could not be reached/.test(s)), `${label}: the step shows the calm sentence`);
    if (width === 1440 && scheme === "light") {
      const btn = card.locator("button", { hasText: c.retry });
      check((await btn.count()) === 1, `${label}: « ${c.retry} »`);
      if (await btn.count()) {
        await btn.click();
        await page.waitForSelector("#btn-send:not([hidden])", { timeout: 30000 });
        await page.waitForTimeout(600);
        const last = await page.locator(".turn-user").last().innerText();
        check(/Lyon/.test(last) && !/demo/.test(last), `${label}: the retry sends the person's words (« ${last} »)`);
        check((await page.locator(".widget-weather").count()) >= 1, `${label}: the weather card comes back`);
        await page.screenshot({ path: path.join(OUT, `tooldown-${label}-retry.png`) });
      }
    }
  }
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check(overflow <= 1, `${label}: no horizontal scroll (${overflow}px)`);
  check(page.thirdParty.length === 0, `${label}: no third-party request ${page.thirdParty.slice(0, 2).join(" ")}`);
  check(page.csp.length === 0, `${label}: no CSP error`);
  check(page.errors.length === 0, `${label}: no page error ${page.errors.slice(0, 1).join(" ")}`);
  await ctx.close();
}

(async () => {
  const browser = await chromium.launch();
  const names = process.argv.slice(2).length ? process.argv.slice(2) : Object.keys(CASES);
  let n = 0;
  for (const name of names)
    for (const [width, scheme] of [[1440, "light"], [360, "dark"], [360, "light"], [1440, "dark"]]) {
      await run(browser, name, CASES[name], width, scheme);
      n += 1;
    }
  await browser.close();
  console.log(failures.length ? `${failures.length} FAILED` : `ok: ${n} runs (${names.length} asks x 4 configs), no third-party request, no CSP error, no overflow`);
  process.exit(failures.length ? 1 : 0);
})();
