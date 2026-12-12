// The glossary should never require a course payload, a certificate renderer or a user account.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const origin = new URL(process.env.BIRD_URL || "http://127.0.0.1:9420").origin;

async function scenario(browser, lang, width) {
  const page = await browser.newPage({ viewport: { width, height: 800 }, locale: lang });
  const errors = [], resources = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("response", r => {
    const path = new URL(r.url()).pathname;
    if (r.status() >= 400) errors.push([path, r.status()]);
    if (path.includes("/static/")) resources.push(path);
  });
  const fr = lang === "fr";
  const index = require("../../birds/web/static/academy/glossary-" + lang + ".json");
  const count = Object.values(index).flatMap(c => Object.values(c).flat()).length;
  await page.goto(origin + (fr ? "/academie/glossaire" : "/en/academy/glossary"));
  const find = page.locator("#ac-lookup");
  await find.waitFor();
  const results = page.locator(".ac-gloss-all dt:visible");
  assert.equal(await results.count(), count);
  assert.equal(resources.filter(p => p.endsWith("/glossary-" + lang + ".json")).length, 1);
  assert(!resources.some(p => p.includes("/courses/") || p.endsWith("/cert.js")));
  for (const suffix of ["/catalog.json", "/sources.json", "/manifest.json", "/account.js"]) {
    assert.equal(resources.filter(p => p.endsWith(suffix)).length, 1, suffix);
  }
  await find.fill(fr ? "MiX electrique" : "BIAS");
  assert((await results.allTextContents()).includes(fr ? "Mix électrique" : "Bias"));
  await find.fill("qxyzz0000");
  assert.equal(await results.count(), 0);
  await find.fill("");
  assert.equal(await results.count(), count);
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  const first = page.locator(".ac-gloss-all dd a").first();
  const href = await first.getAttribute("href");
  await first.click();
  await page.locator(".ac-lesson-art").waitFor();
  assert.equal(new URL(page.url()).pathname, href);
  assert.equal(resources.filter(p => p.includes("/courses/")).length, 1);
  assert.deepEqual(errors, []);
  console.log("Glossary", lang, width, count, "entries, filter, empty state and lesson link OK");
  await page.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    await scenario(browser, "fr", 360);
    await scenario(browser, "en", 1366);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
