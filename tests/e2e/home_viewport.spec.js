// Mobile home regression. No message is sent. BIRD_URL can point at the local demo or the public site.
// The window has always been fixed. The inner #scroll and .dock-inner were still movable.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const path = require("node:path");
const fs = require("node:fs");
const base = process.env.BIRD_URL || "http://127.0.0.1:9311/";
const local = ["127.0.0.1", "localhost", "[::1]"].includes(new URL(base).hostname);
const out = process.env.SHOTS;
if (out) fs.mkdirSync(out, { recursive: true });

async function measure(page, name, { keyboard = false } = {}) {
  await page.waitForFunction(() => Math.abs(parseFloat(getComputedStyle(document.documentElement)
    .getPropertyValue("--vvh")) - visualViewport.height) <= 1);
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(300);
  const m = await page.evaluate(() => {
    const box = sel => document.querySelector(sel).getBoundingClientRect();
    const frame = box("#scroll"), title = box("#empty-title"), composer = box("#composer");
    const moved = [];
    for (const sel of ["html", "#scroll", ".dock-inner"]) {
      const el = document.querySelector(sel);
      el.scrollTo({ left: 100, top: 100, behavior: "instant" });
      // Touch targets can extend outside an overflow:visible footer without making it scrollable.
      // Check movement everywhere, and check the full scroll range on the actual scroll containers.
      const { overflowX, overflowY } = getComputedStyle(el);
      if (el.scrollLeft || el.scrollTop ||
          (overflowX !== "visible" && el.scrollWidth > el.clientWidth + 1) ||
          (overflowY !== "visible" && el.scrollHeight > el.clientHeight + 1))
        moved.push([sel, el.scrollWidth - el.clientWidth, el.scrollHeight - el.clientHeight, el.scrollLeft, el.scrollTop]);
    }
    const inside = r => r.width && r.left >= 0 && r.right <= innerWidth + 1 && r.top >= 0 && r.bottom <= visualViewport.height + 1;
    const actions = [...document.querySelectorAll("#starters [data-starter]")].map(el => el.getBoundingClientRect());
    return {
      moved, centered: Math.abs(title.left + title.width / 2 - (composer.left + composer.width / 2)) <= 1,
      title: !!inside(title) && title.top >= frame.top - 1 && title.bottom <= frame.bottom + 1,
      composer: !!inside(composer) && !!inside(box("#btn-send")), y: composer.top,
      starters: actions.filter(inside).length,
    };
  });
  if (out) await page.screenshot({ path: path.join(out, "viewport-" + name + ".png") });
  assert.deepEqual(m.moved, [], name + " moved");
  assert.ok(m.centered && m.title && m.composer, name + " " + JSON.stringify(m));
  if (!keyboard) assert.equal(m.starters, 4, name);
  return m;
}

async function home(browser, lang, scheme) {
  const page = await browser.newPage({ viewport: { width: 393, height: 771 }, isMobile: true, hasTouch: true,
    locale: lang === "fr" ? "fr-FR" : "en-US", colorScheme: scheme });
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  page.setDefaultTimeout(15000);
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: lang !== "fr" })), lang);
  if (local) {
    // Match the online home, without the demo-only note or local installation link.
    await page.route("**/api/health*", async route => {
      const response = await route.fetch();
      const j = await response.json();
      await route.fulfill({ response, json: { ...j, local_bird: { offered: false }, model_state: "ready",
        modes: { demo: false, server: true, user: false }, default_mode: "server" } });
    });
  }
  await page.goto(base);
  if (lang === "fr") {
    await page.tap("#welcome-start");
    await page.waitForSelector("#welcome", { state: "hidden" });
  }
  await page.waitForSelector(".is-home #starters [data-starter]");
  assert.notEqual(await page.evaluate(() => document.activeElement?.id), "composer-input");
  for (const [width, height] of [[320, 568], [360, 640], [412, 860], [430, 932], [844, 390], [393, 771]]) {
    await page.setViewportSize({ width, height });
    await measure(page, lang + "-" + width);
  }
  const pos = await measure(page, lang + "-idle");
  await page.tap("#composer-input");
  const focused = await measure(page, lang + "-focus");
  assert.ok(Math.abs(focused.y - pos.y) <= 1, "The composer moved on focus before the keyboard opened");
  await page.setViewportSize({ width: 393, height: 335 });
  await page.waitForSelector("html.kb-open");
  await measure(page, lang + "-keyboard", { keyboard: true });
  await page.setViewportSize({ width: 393, height: 771 });
  await page.waitForSelector("html:not(.kb-open)");
  const restored = await measure(page, lang + "-restored");
  assert.ok(Math.abs(restored.y - pos.y) <= 1);
  assert.deepEqual(errors, []);
  console.log(lang, scheme, "home, focus, keyboard, resize and orientation OK");
  await page.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    await home(browser, "fr", "dark");
    await home(browser, "en", "light");
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
