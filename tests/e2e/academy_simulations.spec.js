// Local demo only. Exercise real lesson data, including the case where a summary precedes eviction.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const root = new URL(process.env.BIRD_URL || "http://127.0.0.1:9420/");
assert.equal(root.hostname, "127.0.0.1");

async function run(browser, lang, width) {
  const mobile = width < 600;
  const fr = lang === "fr";
  const ctx = await browser.newContext({ locale: lang, viewport: { width, height: 800 }, isMobile: mobile,
    hasTouch: mobile, colorScheme: fr ? "light" : "dark", reducedMotion: mobile ? "reduce" : "no-preference" });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  page.setDefaultTimeout(9000);
  await page.route("**/*", r => new URL(r.request().url()).origin === root.origin ? r.continue() : r.abort());
  const loc = sel => page.locator(sel);
  const open = async (slug, selector) => {
    await page.goto(root.origin + (fr ? "/academie/" : "/en/academy/") + slug + "#ac-activity");
    await loc(selector).first().waitFor();
    await page.evaluate(() => document.fonts.ready);
  };
  const check = async name => {
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), name);
    assert.ok(await loc(".ac-widget-body").first().evaluate(el => el.scrollWidth <= el.clientWidth + 1), name);
    if (process.env.SHOTS) {
      await page.evaluate(() => document.querySelector(".ac-widget").scrollIntoView({ block: "start", behavior: "instant" }));
      await page.screenshot({ animations: "disabled", path: path.join(process.env.SHOTS, name + "-" + width + "-" + lang + ".png") });
    }
  };
  const press = el => mobile ? el.tap() : el.press("Enter");
  await open("consomme/electricite", ".aw-dc-bars input");
  const growth = loc(".aw-dc-bars input");
  const bars = loc(".aw-dc-val");
  const gap = loc(".aw-dc-bars .aw-result");
  await growth.press("Home");
  assert.equal(await bars.nth(2).textContent(), await bars.first().textContent());
  assert.match(await gap.innerText(), /530/);
  await growth.fill("14.5");
  assert.match(await gap.innerText(), /935.*2/);
  assert.match(await bars.nth(1).textContent(), /945/);
  await check("projection");
  await growth.press("End");
  assert.doesNotMatch(await gap.getAttribute("class"), /is-right/);

  await open("consomme/carbone", ".aw-grid-switch");
  const volume = loc(".aw-grid-switch select");
  const france = loc(".aw-grid-switch .aw-bar-val").first();
  assert.match(await france.innerText(), /7\s*mg/);
  await volume.selectOption("1000000");
  assert.match(await france.innerText(), /kg/);
  assert.match(await loc(".aw-grid-switch .aw-muted").innerText(), /240\s*kWh/);
  await check("quantity");

  await open("consomme/energie-disponible", ".aw-map");
  const choices = loc(".aw-map button");
  const state = index => choices.nth(index).getAttribute("aria-pressed");
  const result = loc(".aw-energy-map .aw-result");
  assert.equal(await state(0), "true");
  assert.match(await result.innerText(), /7\s*mg/);
  await press(choices.nth(2));
  assert.equal(await state(2), "true");
  assert.match(await result.innerText(), /110\s*mg/);
  await check("grids");
  const pt = async n => {
    const { x, y, width } = await choices.nth(n).boundingBox();
    return { x: x + width / 2, y: y + 24 };
  };
  const start = await pt(2), end = await pt(4);
  if (mobile) {
    const touch = await ctx.newCDPSession(page);
    for (const [type, touchPoints] of [["touchStart",[start]], ["touchMove",[end]], ["touchEnd",[]]]) {
      await touch.send("Input.dispatchTouchEvent", { type, touchPoints });
    }
  } else {
    await page.mouse.move(start.x, start.y);
    await page.mouse.down();
    await page.mouse.move(end.x, end.y, { steps: 5 });
    await page.mouse.up();
  }
  await page.waitForFunction(() => document.querySelectorAll(".aw-map button")[4].matches('[aria-pressed="true"]'));
  const wind = await result.innerText();
  await choices.nth(4).press("ArrowRight");
  assert.equal(await state(5), "true");
  assert.notEqual(await result.innerText(), wind);
  assert.equal(await result.locator("a").count(), 0);
  await check("hydro");

  await open("consomme/eau-chaleur", ".aw-water");
  const cooling = loc(".aw-z").nth(1);
  if (mobile) await cooling.tap(); else await cooling.click();
  assert.equal(await loc('[data-zone="cooling"]').getAttribute("aria-pressed"), "true");
  await check("cooling");
  await loc(".aw-rack").first().click();
  assert.equal(await loc('[data-zone="servers"]').getAttribute("aria-pressed"), "true");

  await open("langage/contexte", ".aw-context-bucket progress");
  const actions = loc(".aw-context-bucket .aw-actions button");
  const message = actions.first(), summary = actions.nth(1), reset = actions.last();
  const audience = fr ? "CM2" : "ten-year-olds";
  const meter = loc(".aw-context-bucket progress");
  const basket = loc(".aw-basket");
  assert.ok(await summary.isDisabled());
  for (let i = 0; i < 5; i++) await press(message);
  assert.equal(await loc(".aw-dropped li").count(), 1);
  assert.ok(await summary.isDisabled());
  await press(message);
  assert.ok(await summary.isDisabled() && await message.isDisabled());
  assert.equal(await loc(".aw-dropped li").count(), 2);
  assert.equal((await basket.innerText()).includes(audience), false);
  assert.equal(await meter.evaluate(m => m.value), 9);
  await check("eviction");
  await press(reset);
  assert.equal(await loc(".aw-dropped li").count(), 0);
  await press(message);
  await press(message);
  assert.ok(await summary.isEnabled());
  assert.equal(await meter.evaluate(m => m.value), 5);
  await press(summary);
  assert.ok(await message.evaluate(b => b === document.activeElement));
  assert.equal(await meter.evaluate(m => m.value), 1);
  for (let i = 0; i < 4; i++) await press(message);
  assert.ok((await basket.innerText()).includes(audience));
  assert.equal(await loc(".aw-dropped li").count(), 0);
  assert.equal(await meter.evaluate(m => m.value), 10);
  await check("summary");

  await open("limites/calibration", ".aw-calib");
  const score = loc(".aw-calibration .aw-actions button");
  const answer = loc(".aw-calib .aw-opt");
  const output = loc(".aw-calibration .aw-result");
  assert.ok(await score.isDisabled());
  await press(answer.first());
  await press(score);
  assert.match(await output.innerText(), /0[.,]09\b/);
  await press(answer.nth(1));
  assert.match(await output.innerText(), /0[.,]49\b/);
  await loc(".aw-calib input").first().press("End");
  assert.match(await loc(".aw-calib .aw-note").innerText(), /1$/);
  await check("score");

  await open("decouvrir/apprendre", ".aw-plane");
  const plane = loc(".aw-plane");
  const points = plane.locator(".aw-pt");
  const n = await points.count();
  const spam = loc(".aw-options button").nth(1);
  await spam.press("Enter");
  assert.ok(await spam.evaluate(b => b === document.activeElement));
  const buttons = loc(".aw-classifier .aw-actions button");
  const field = await plane.locator(".aw-cell").first().elementHandle();
  const cursor = plane.locator(".aw-cursor");
  const cy = Number(await cursor.getAttribute("cy"));
  await plane.press("ArrowDown");
  assert.ok(Number(await cursor.getAttribute("cy")) > cy);
  assert.ok(await field.evaluate(cell => cell.isConnected));
  await plane.press("Enter");
  assert.equal(await points.count(), n + 1);
  await press(buttons.first());
  assert.equal(await points.count(), n);
  if (mobile) await plane.tap(); else await plane.click();
  assert.equal(await points.count(), n + 1);
  await press(buttons.last());
  assert.equal(await points.count(), n);
  assert.equal(await spam.getAttribute("aria-pressed"), "false");
  await check("classifier");
  assert.deepEqual(errors, []);
  console.log(lang, width, "projection, quantity, energy, cooling, context, score and classifier OK");
  await ctx.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const [lang, width] of [["fr", 320], ["en", 1280], ["en", 390], ["fr", 1366]]) await run(browser, lang, width);
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
