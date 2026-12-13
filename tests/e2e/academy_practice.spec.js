// .venv/bin/python scripts/serve.py --demo --port 9420
// BIRD_URL=http://127.0.0.1:9420 node tests/e2e/academy_practice.spec.js
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const path = require("node:path");
const fs = require("node:fs");

const origin = new URL(process.env.BIRD_URL || "http://127.0.0.1:9420").origin;
assert.equal(new URL(origin).hostname, "127.0.0.1");

async function practice(browser, lang, width) {
  const fr = lang === "fr";
  const page = await browser.newPage({
    locale: lang, colorScheme: fr ? "light" : "dark", viewport: { width, height: 800 }, hasTouch: width === 320,
  });
  const errors = [];
  page.setDefaultTimeout(7500);
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/*", route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
  const loc = sel => page.locator(sel);
  const open = async (lesson, course = "usage") => {
    await page.goto(origin + (fr ? "/academie" : "/en/academy") + "/" + course + "/" + lesson + "#ac-activity");
    await loc("#ac-activity .aw-work, #ac-activity .aw-practice").waitFor();
    await page.evaluate(() => document.fonts.ready);
  };
  const fits = async () => {
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    assert.ok(await loc("#ac-activity").evaluate(el => el.scrollWidth <= el.clientWidth + 1));
  };

  // Dropping the course request must not poison the cache or require a full page reload.
  let interrupted = true, requested = 0;
  await page.route(origin + "/static/**/academy/courses/usage.json", route => {
    ++requested;
    return interrupted ? route.abort("failed") : route.continue();
  });
  await page.goto(origin + (fr ? "/academie" : "/en/academy") + "/usage/consigne#ac-activity");
  const retry = loc("#ac .ac-load-retry");
  await retry.waitFor();
  assert(requested > 0);
  const requestsBeforeRetry = requested;
  if (process.env.SHOTS) {
    fs.mkdirSync(process.env.SHOTS, { recursive: true });
    await page.screenshot({ path: path.join(process.env.SHOTS, lang + "-" + width + "-interrupted.png") });
  }
  interrupted = false;
  if (width === 320) await retry.tap();
  else await retry.press("Enter");
  await loc("#ac-activity .aw-prompt-builder").waitFor();
  assert(requested > requestsBeforeRetry);
  assert.equal(await page.evaluate(() => performance.getEntriesByType("navigation")[0].type), "navigate");
  if (process.env.SHOTS) {
    await page.evaluate(() => document.fonts.ready);
    const clip = await loc("#ac-activity").evaluate(el => {
      const { x, y, width, height } = el.getBoundingClientRect();
      return { x: x + scrollX, y: y + scrollY, width, height };
    });
    await page.screenshot({ path: path.join(process.env.SHOTS, lang + "-" + width + "-resumed.png"), fullPage: true, clip });
  }
  const prompt = loc(".aw-built");
  const base = await prompt.textContent();
  const toggles = loc(".aw-prompt-builder .aw-opt");
  assert.equal(await toggles.count(), 5);
  for (let i = 0; i < 5; i++) {
    await toggles.nth(i).press("Space");
    assert.equal(await loc(".aw-progress progress").evaluate(el => el.value), i + 1);
    if (!i) assert.ok((await prompt.textContent()).includes(base));
    await fits();
  }
  assert.match(await loc(".aw-mail").textContent(), /4521/);
  await loc(".aw-coach .is-happy").waitFor();
  await toggles.nth(0).click();
  assert.doesNotMatch(await loc(".aw-mail").textContent(), /4521/);
  await loc(".aw-coach .is-thinking").waitFor();

  await open("iterer");
  const history = loc(".aw-history button");
  const draft = loc(".aw-invite p");
  const first = await draft.textContent();
  const choose = async index => {
    await loc(".aw-choices .aw-chip").nth(index).press("Enter");
    await fits();
  };
  await choose(1);
  const second = await draft.textContent();
  await history.first().click();
  assert.equal(await draft.textContent(), first);
  await choose(0); // Return to the newest version before editing
  assert.equal(await draft.textContent(), second);
  await choose(0);
  assert.ok((await draft.textContent()).startsWith(second));
  await choose(1);
  const compact = await draft.textContent();
  assert.match(compact, /•/);
  const venue = fr ? "maison de quartier" : "community centre";
  assert.ok(!compact.includes(venue));
  await choose(0); // Incorrect answer
  await loc(".aw-choices .is-thinking").waitFor();
  await choose(1);
  await loc(".aw-choices .is-happy").waitFor();
  await choose(0); // Add the confirmed time and place
  assert.equal(await history.count(), 5);
  assert.ok((await draft.textContent()).includes(venue));
  await history.nth(3).click();
  assert.equal(await draft.textContent(), compact);
  await history.last().click();
  await loc(".aw-choices .ac-btn").click();
  assert.equal(await history.count(), 1);
  assert.equal(await draft.textContent(), first);

  for (const i of [0, 1, 0, 0]) await choose(i);
  await loc(".aw-choices .is-happy").waitFor();
  assert.equal(await history.count(), 4);
  assert.ok((await draft.textContent()).includes(venue));

  const verify = async (...indices) => {
    for (const i of indices) await loc(".aw-seg").nth(i).press("Space");
    await loc(".aw-foot .aw-actions button").first().press("Enter");
    await loc(".aw-foot .aw-result.is-right").waitFor();
    await loc(".aw-lab").waitFor();
    await fits();
  };
  await open("tableaux", "travail");
  await verify(2, 3);
  const total = loc(".aw-lab tfoot td");
  const line = loc(".aw-lab tbody tr:last-child td:last-child");
  const buttons = loc(".aw-lab .aw-opt");
  assert.match(await total.textContent(), /200/);
  assert.match(await loc(".aw-formula").textContent(), /\+F2/);
  assert.ok(await buttons.last().isDisabled());
  await loc(".aw-lab input").press("Space");
  assert.match(await total.textContent(), /100/);
  assert.doesNotMatch(await loc(".aw-formula").textContent(), /\+F2/);
  const bar = () => line.evaluate(el => parseFloat(getComputedStyle(el, "::after").width));
  const widthBefore = await bar();
  await buttons.last().click();
  assert.match(await total.textContent(), /106/);
  assert.match(await line.textContent(), /30/);
  assert.ok(await bar() > widthBefore);
  await fits();
  await buttons.first().click();
  assert.match(await total.textContent(), /100/);
  await loc(".aw-foot .aw-actions button").click();
  assert.equal(await loc(".aw-lab").count(), 0);

  await open("atelier", "travail");
  const hint = loc(".aw-foot .aw-actions button").last();
  await hint.click();
  await hint.click();
  assert.ok(await hint.isDisabled());
  await verify(1);
  const comparison = loc(".aw-comparison code");
  assert.ok((await comparison.allTextContents()).every(value => value.endsWith("False")));
  await buttons.nth(1).click();
  assert.deepEqual(await comparison.allTextContents(), ["10 > 10 → False", "10 >= 10 → True"]);
  await buttons.last().click();
  assert.ok((await comparison.allTextContents()).every(value => value.endsWith("True")));
  await fits();
  assert.deepEqual(errors, []);
  await page.close();
  console.log("Academy practice OK", lang, width);
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const lang of ["fr", "en"]) for (const width of [320, 1366]) await practice(browser, lang, width);
  } finally {
    await browser.close();
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
