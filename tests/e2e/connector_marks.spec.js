// Run against a local demo with the real catalogue. No connecting, account, model or external requests.
// BIRD_URL=http://127.0.0.1:9411/ node tests/e2e/connector_marks.spec.js
const { chromium } = require("playwright");
const { navTo, settingsSection } = require("./nav-ui");
const { createHash } = require("node:crypto");
const { mkdirSync } = require("node:fs");
const assert = require("node:assert/strict");
const { connectors } = require("../../birds/web/studio/connectors.json");
const expectedMarks = connectors.map((c) => c.id).filter((id) => id !== "data-gouv").sort();

const url = new URL(process.env.BIRD_URL || "http://127.0.0.1:9411/");
assert.equal(url.hostname, "127.0.0.1");
const shots = process.env.SHOTS;
if (shots) mkdirSync(shots, { recursive: true });

async function run(browser, width, lang, colorScheme) {
  const page = await browser.newPage({
    viewport: { width, height: width === 320 ? 568 : width === 360 ? 780 : 900 },
    isMobile: width < 600, hasTouch: width < 600, colorScheme,
  });
  const errors = [];
  const images = [];
  const shot = (name) => shots && page.screenshot({ path: `${shots}/marks-${width}-${name}.png` });
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route("**/*", (route) => {
    const target = new URL(route.request().url());
    if (target.origin !== url.origin || /\/(connect|oauth)\b/.test(target.pathname)) {
      errors.push(target.pathname);
      return route.abort();
    }
    if (target.pathname.endsWith("/connector-marks.svg")) images.push(target.pathname);
    return route.continue();
  });
  const address = "https://api.githubcopilot.com/mcp/";
  const id = "c-" + createHash("sha256").update(address).digest("hex").slice(0, 16);
  await page.addInitScript(({ lang, id, address }) => {
    localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true }));
    localStorage.setItem("bird.connectors", JSON.stringify([
      { id, label: "GitHub", url: address, auth: { kind: "bearer" } },
      { id: "c-0123456789abcdef", label: "GitHub", url: "https://example.org/mcp", auth: { kind: "none" } },
    ]));
  }, { lang, id, address });
  async function check(selector, n) {
    await page.waitForSelector(selector);
    const marks = page.locator(selector);
    assert.equal(await marks.count(), n);
    await marks.evaluateAll((imgs) => Promise.all(imgs.map((img) => img.decode())));
    assert.ok(await marks.evaluateAll((imgs) => imgs.every((img) => img.alt === "" && img.naturalWidth && img.clientWidth)));
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  }
  async function checkCatalogue(selector) {
    await check(selector, expectedMarks.length);
    const displayed = await page.locator(selector).evaluateAll((imgs) => imgs.map((img) => {
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = 32;
      const ctx = canvas.getContext("2d");
      ctx.drawImage(img, 0, 0, 32, 32);
      const data = ctx.getImageData(0, 0, 32, 32).data;
      if (!data.some((x, i) => i % 4 === 3 && x > 0)) throw new Error("empty logo " + img.src);
      return new URL(img.src).hash.slice(1);
    }));
    assert.deepEqual(displayed.sort(), expectedMarks);
  }
  await page.goto(url.href);
  await page.waitForSelector("#composer-input");
  assert.equal(images.length, 0);
  await page.goto(new URL("?connecteurs=1", url).href);
  await checkCatalogue(".cn-tile img.cn-mono");
  assert.equal(new URL(page.url()).search, "");
  await page.keyboard.press("Escape");
  await page.waitForSelector(".cn-tile", { state: "hidden" });
  await navTo(page, "#nav-settings");
  const panel = "#reglages-connecteurs";
  await page.waitForSelector(panel, { state: "attached" });
  await settingsSection(page, panel);
  await check(panel + ' img[src$="#github"]', 1);
  assert.equal(await page.locator(panel + " .cn-row img").count(), 1);
  await page.locator(panel).scrollIntoViewIfNeeded();
  await shot("saved");
  await page.click(panel + ' [data-act="cn-catalog"]');
  await checkCatalogue(".cn-tile img.cn-mono");
  assert.equal(await page.locator(".cn-tile .is-data-gouv").innerText(), "FR");
  await shot("catalogue");
  const search = page.locator('.cn-query input');
  await search.fill(lang === "fr" ? "livres d’art" : "photography");
  await page.waitForFunction(() => document.querySelectorAll(".cn-tile").length === 1);
  await check('.cn-tile img[src$="#artbook-society"]', 1);
  await shot("artbooks");
  await search.fill("");
  await page.locator('[data-host="api.githubcopilot.com"].cn-tile').click();
  await check('.cn-detail img[src$="#github"]', 1);
  await shot("detail");
  assert.equal(images.length, 1, "the views share one local file");
  await page.keyboard.press("Escape");
  await page.goto(url.href);
  await page.waitForSelector("#composer-input");
  await navTo(page, "#nav-studio");
  await page.click("#sd-tab-servers");
  await page.click("#sd-server-browse");
  await checkCatalogue(".sdc-card img.sdc-mono");
  await page.locator(".sdc-card").first().evaluate((el) => el.scrollIntoView({ block: "center" }));
  await shot("studio");
  await page.fill("#sdc-search", lang === "fr" ? "liste de lecture" : "reading lists");
  await page.waitForFunction(() => document.querySelectorAll(".sdc-card").length === 1);
  await check('.sdc-card img[src$="#most-recommended-books"]', 1);
  await shot("reading");
  await page.locator("#sdc-search").press("Escape");
  assert.equal(await page.locator("#sdc-search").inputValue(), "");
  await page.click("#sdc-open-github");
  await check('.sdc-sheet img[src$="#github"]', 1);
  if (width === 320) {
    await page.route("**/connector-marks.svg*", (route) => route.abort());
    await page.goto(url.href);
    await navTo(page, "#nav-settings");
    await page.waitForSelector(panel, { state: "attached" });
    await settingsSection(page, panel);
    await page.click(panel + ' [data-act="cn-catalog"]');
    await page.waitForSelector('.cn-tile[data-host="api.githubcopilot.com"] span.cn-mono');
    assert.equal(await page.locator('.cn-tile[data-host="api.githubcopilot.com"] .cn-mono').innerText(), "GH");
  }
  assert.deepEqual(errors, []);
  console.log(`ok: ${width} ${lang} ${colorScheme}`);
  await page.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const config of [[320, "fr", "dark"], [360, "en", "light"], [960, "en", "dark"], [1280, "fr", "light"]])
      await run(browser, ...config);
  } finally {
    await browser.close();
  }
})().catch((e) => { console.error(e); process.exitCode = 1; });
