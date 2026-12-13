// Local demo only. BIRD_URL=http://127.0.0.1:9420 node tests/e2e/academy_prompt.spec.js
const assert = require("node:assert/strict");
const { mkdirSync } = require("node:fs");
const { join } = require("node:path");
const { chromium } = require("playwright");

const origin = new URL(process.env.BIRD_URL || "http://127.0.0.1:9420").origin;
assert.equal(new URL(origin).hostname, "127.0.0.1");

async function challenge(browser, locale, colorScheme, width) {
  const mobile = width === 320;
  const page = await browser.newPage({ locale, colorScheme, viewport: { width, height: 800 }, hasTouch: mobile });
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/*", route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
  await page.addInitScript(() => {
    navigator.clipboard.writeText = async text => { window.testPrompt = text; };
  });
  const fr = locale === "fr";
  await page.goto(origin + (fr ? "/academie" : "/en/academy") + "/usage/consigne#ac-activity");
  const panel = page.locator("#ac-activity .aw-prompt-builder");
  await panel.waitFor();
  await page.evaluate(() => document.fonts.ready);
  const switches = panel.locator(".aw-opt");
  const action = panel.locator(".aw-coach button");
  const prompt = panel.locator(".aw-built");
  const mail = panel.locator(".aw-mail");
  const click = btn => mobile ? btn.tap() : btn.press("Enter");
  const toggle = i => click(switches.nth(i));
  const score = () => panel.locator("progress").evaluate(el => el.value);
  async function check(name) {
    assert.ok(await panel.evaluate(el => el.scrollWidth <= el.clientWidth + 1 && document.documentElement.scrollWidth <= innerWidth + 1));
    if (!process.env.SHOTS) return;
    mkdirSync(process.env.SHOTS, { recursive: true });
    const clip = await panel.evaluate(el => {
      const { x, y, width, height } = el.getBoundingClientRect();
      return { x: x + scrollX, y: y + scrollY, width, height };
    });
    await page.screenshot({ path: join(process.env.SHOTS, `${locale}-${colorScheme}-${width}-${name}.png`), fullPage: true, clip });
  }

  await check("start");
  for (const i of [2, 1, 4, 3, 0]) {
    await toggle(i);
    assert.ok(await prompt.locator("mark").isVisible());
    assert.ok(await mail.locator("mark").isVisible());
  }
  assert.equal(await score(), 5);
  assert.match(await mail.textContent(), /4521/);
  await check("personal");
  await click(action);
  assert.equal(await score(), 3);
  assert.ok(await switches.first().evaluate(el => el === document.activeElement));
  assert.match(await panel.locator(".aw-coach").textContent(), /Martin/);
  await toggle(2);
  assert.match(await panel.locator(".aw-coach").textContent(), fr ? /objet/ : /subject/);
  assert.equal(await score(), 2);
  await toggle(2);
  await toggle(0);
  assert.equal(await score(), 4);
  assert.match(await panel.locator(".aw-coach").textContent(), fr ? /exception/ : /one-off/);
  await check("revise");
  await toggle(3);
  assert.equal(await score(), 5);
  assert.equal(await panel.locator('[aria-pressed="true"]').count(), 3);
  const text = await prompt.textContent();
  assert.doesNotMatch(text + await mail.textContent(), /Martin|4521|livraison offerte|free delivery|ship free/i);
  assert.match(await mail.textContent(), fr ? /excuser/ : /apologise/);
  await check("template");
  await click(panel.locator(".aw-draft button"));
  assert.equal(await page.evaluate(() => window.testPrompt), text);
  await toggle(2);
  assert.equal(await score(), 4);
  assert.equal(await action.count(), 0);
  await toggle(2);
  assert.equal(await prompt.textContent(), text);
  await click(action);
  assert.equal(await score(), 3);
  assert.equal(await panel.locator('[aria-pressed="true"]').count(), 3);
  assert.deepEqual(errors, []);
  await page.close();
  console.log("Academy prompt OK", locale, colorScheme, width);
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const lang of ["fr", "en"]) {
      await challenge(browser, lang, lang === "fr" ? "light" : "dark", 320);
      await challenge(browser, lang, lang === "fr" ? "dark" : "light", 1366);
    }
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
