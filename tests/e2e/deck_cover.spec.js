// Fixed chat stream. No call to a model or image search. Use BIRD_URL pointing at the demo server.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { openReady } = require("./canvas-ui.js");

const url = process.env.BIRD_URL || "http://127.0.0.1:19348/";
const shots = process.env.SHOTS;
if (shots) fs.mkdirSync(shots, { recursive: true });

async function run(browser, width, long) {
  const mobile = width < 640;
  const lang = long ? "en" : "fr";
  const page = await browser.newPage({ viewport: { width, height: 800 }, isMobile: mobile, hasTouch: mobile,
    locale: lang, colorScheme: long ? "light" : "dark" });
  page.setDefaultTimeout(10000);
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  const aid = "a0e1d2c3b4a5f";
  const doc = {
    v: 1, kind: "deck", lang, theme: "corporate",
    title: long ? "How an experimental tower at the Paris World’s Fair became a permanent fixture of the city’s skyline" : "La tour Eiffel",
    subtitle: long ? "The designers, the challenge of building to an unprecedented height and the role of radio communications in the survival of the structure" : mobile ? "..." : "",
    blocks: [{ id: "b1", title: long ? "The tower in numbers" : "La tour en chiffres",
      parts: [{ t: "kpi", items: [
        { value: "330 m", label: long ? "Height" : "Hauteur" },
        { value: "125 m", label: long ? "Base width" : "Largeur de la base" },
        { value: "2 500 000", label: "Rivets" },
      ] }] }],
  };
  if (long) doc.blocks[0].parts[0].items.push(
    { value: "1889", label: "Inauguration" },
    { value: "18 038", label: "Metal parts" },
    { value: "7 300 t", label: "Iron framework" },
  );
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true })), lang);
  const events = [
    { type: "canvas", phase: "final", aid, base: null, kind: "deck", label: doc.title, open: true, doc },
    { type: "answer", content: doc.title, canvas: { aid, version: 1 } }, { type: "final" }, { type: "done" },
  ];
  await page.route("**/api/chat", route => route.fulfill({ contentType: "text/event-stream",
    body: events.map(e => "data: " + JSON.stringify(e) + "\n\n").join("") }));
  await page.goto(url);
  await page.fill("#composer-input", doc.title);
  await page.keyboard.press("Control+Enter");
  await page.waitForSelector(".cv-card-deck");
  await openReady(page);
  const cover = page.locator("#canvas .cv-cover");
  await cover.waitFor();
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(300);
  if (shots) await page.screenshot({ path: path.join(shots, "cover-" + lang + "-" + width + ".png") });
  assert.equal(await page.locator(".cv-dthumb .cv-disc,.cv-cover .cv-disc,.cv-cover .cv-cover-date").count(), 0);
  assert.equal(await cover.locator(".cv-cover-title").innerText(), doc.title);
  assert.equal(await cover.locator(".cv-cover-sub").textContent(), long ? doc.subtitle : "");
  const values = page.locator("#canvas .cv-L-kpis .cv-kpi-value");
  assert.equal(await values.count(), long ? 6 : 3);
  assert.equal(await values.evaluateAll(els => new Set(els.map(el => getComputedStyle(el).fontSize)).size), 1);
  assert.ok(await values.evaluateAll(els => els.every(el => el.nextElementSibling.getBoundingClientRect().bottom
    <= el.closest(".cv-slide-body").getBoundingClientRect().bottom + 1)));
  assert.ok(await values.evaluateAll(els => els.every(el => el.scrollWidth <= el.clientWidth + 1 &&
    el.getBoundingClientRect().bottom <= el.nextElementSibling.getBoundingClientRect().top + 1)));
  assert.ok(await cover.evaluate(node => {
    const bounds = node.getBoundingClientRect();
    const text = node.querySelectorAll(".cv-ed");
    return Math.abs(bounds.width / bounds.height - 16 / 9) < 0.01 &&
      Array.from(text).every(el => {
        const r = el.getBoundingClientRect();
        return r.top >= bounds.top && r.bottom <= bounds.bottom && el.scrollWidth <= el.clientWidth + 1;
      });
  }), "The complete title and subtitle fit inside a 16:9 slide");
  if (mobile) {
    assert.equal((await page.locator("#canvas .cv-kind .cv-sub").innerText()).trim(), long ? "· 2 slides" : "· 2 diapositives");
    await cover.tap();
    await page.waitForSelector(".cv-present");
    assert.equal(await page.locator(".cv-present-count").innerText(), "1 / 2");
    await page.locator(".cv-present-next").tap();
    assert.equal(await page.locator(".cv-present-count").innerText(), "2 / 2");
    await page.locator(".cv-present-quit").tap();
    await page.locator("#canvas .cv-btools-more").first().tap();
    assert.equal(await page.locator("#canvas .cv-btools-more").first().getAttribute("aria-expanded"), "true");
  } else if (!long) {
    await cover.locator(".cv-cover-sub").click();
    await page.keyboard.type("Paris, 1889");
    await page.keyboard.press("Enter");
    await page.waitForFunction(() => document.querySelector("#canvas .cv-cover-sub")?.textContent === "Paris, 1889");
  }
  assert.deepEqual(errors, []);
  console.log(lang, width, "cover, text fit and controls OK");
  await page.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const [width, long] of [[360, false], [320, true], [1280, false], [1280, true]]) await run(browser, width, long);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
