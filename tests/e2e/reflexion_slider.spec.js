// Run against scripts/serve.py --demo. The native range owns levels, focus and keys.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const path = require("node:path");

const url = process.env.BIRD_URL || "http://127.0.0.1:9351/";
const levels = ["auto", "colibri", "hirondelle", "faucon", "chouette", "albatros"];

async function exercise(browser, phone, lang, reduced) {
  const name = [phone ? "touch" : "mouse", lang, reduced ? "reduced" : "motion"].join("-");
  const ctx = await browser.newContext({
    viewport: phone ? { width: 360, height: 780 } : { width: 1366, height: 850 },
    hasTouch: phone, isMobile: phone, colorScheme: lang === "fr" ? "light" : "dark",
    reducedMotion: reduced ? "reduce" : "no-preference",
  });
  const page = await ctx.newPage();
  page.setDefaultTimeout(6000);
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({lang, welcomed: true})), lang);
  await page.goto(url);
  const button = page.locator("#rf-button");
  const menu = page.locator("#rf-menu"), range = menu.locator("#rf-range");
  const thumb = menu.locator(".rf-thumb");
  const shot = async stage => {
    if (process.env.SHOTS) await menu.screenshot({path: path.join(process.env.SHOTS, name + "-" + stage + ".png")});
  };
  const settle = () => menu.evaluate(async m => {
    void m.offsetWidth;
    await Promise.all(m.getAnimations({subtree:true}).map(a => a.finished.catch(() => {})));
  });
  const center = async el => {
    const b = await el.boundingBox();
    return b.x + b.width / 2;
  };
  await page.fill("#composer-input", "17 × 23");
  await (phone ? button.tap() : button.click());
  await menu.waitFor();
  await settle();
  await shot("start");
  const x0 = await center(menu.locator('[data-level=auto]').first());
  const x1 = await center(menu.locator('[data-level=albatros]').first());
  const pos = n => x0 + (x1 - x0) * n / 5;
  const box = await range.boundingBox(), y = box.y + box.height / 2;
  const check = async (index, n = index) => {
    const x = await center(thumb);
    assert(Math.abs(x - pos(n)) < 2, name + " thumb " + x + " expected " + pos(n));
    assert.equal(await range.inputValue(), String(index));
    assert.equal(await button.getAttribute("data-level"), levels[index]);
    assert.equal(await thumb.getAttribute("data-level"), levels[index]);
    assert.equal(await range.getAttribute("aria-valuetext"), await menu.locator("#rf-current").innerText());
  };
  assert.equal(await page.getByRole("slider").count(), 1);
  await check(0);
  const touch = phone && await ctx.newCDPSession(page);
  const finger = (type, n) => touch.send("Input.dispatchTouchEvent", {
    type: "touch" + type, touchPoints: n == null ? [] : [{ x: pos(n), y }],
  });
  if (phone) await finger("Start", 0);
  else { await page.mouse.move(pos(0), y); await page.mouse.down(); }
  for (const n of [1.25, 2.4, 3.65, 4.3]) {
    if (phone) await finger("Move", n);
    else await page.mouse.move(pos(n), y);
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    await check(Math.round(n), n);
    assert.equal(await menu.locator(".rf-stops svg:visible").count(), 0, "icons stay clear of the moving bird");
    if (n === 2.4) await shot("drag");
  }
  if (phone) await finger("End");
  else await page.mouse.up();
  await settle();
  await check(4);
  const selectedStop = menu.locator('.rf-stops [data-state="current"]');
  assert.equal(await selectedStop.evaluate(el => getComputedStyle(el).visibility), "hidden");
  if (reduced) assert.equal(await selectedStop.evaluate(el => getComputedStyle(el).transitionProperty), "none");
  await menu.locator(".rf-stops svg:visible").first().waitFor();
  assert.equal(await menu.locator(".rf-stops svg:visible").count(), 5);
  await shot("release");
  const animated = await thumb.evaluate(el => getComputedStyle(el).transitionProperty.split(", ").includes("left"));
  assert.equal(animated, !reduced);
  await (phone ? page.touchscreen.tap(pos(1), y) : page.mouse.click(pos(1), y));
  await settle();
  await check(1);
  await range.focus();
  // Inspect the transition halfway through synchronously, independent of a busy test machine's frame rate.
  const mid = await range.evaluate(el => {
    const thumb = el.parentNode.querySelector(".rf-thumb");
    el.value = el.max;
    el.dispatchEvent(new Event("input", {bubbles:true}));
    const slide = thumb.getAnimations().find(a => a.transitionProperty === "left");
    if (!slide) return null;
    slide.currentTime = slide.effect.getTiming().duration / 2;
    const r = thumb.getBoundingClientRect();
    return r.left + r.width / 2;
  });
  if (reduced) assert.equal(mid, null);
  else assert(mid > pos(1) && mid < pos(5), "the visible bird crosses the track");
  await settle();
  await range.press("Home");
  await range.press("End");
  await settle();
  await check(5);
  await range.press("Home");
  await settle();
  await check(0);
  await range.press("ArrowRight");
  await settle();
  await check(1);
  await range.press("Escape");
  await menu.waitFor({state:"hidden"});
  assert.equal(await page.evaluate(() => localStorage.getItem("bird.reflexion")), "colibri");
  assert.deepEqual(errors, []);
  await ctx.close();
  console.log(name, "drag, release, tap, keys, accessible name and saved level passed");
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const phone of [false, true]) for (const lang of ["fr", "en"]) await exercise(browser, phone, lang, lang === "en");
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
