// Run with a local demo server, no user account.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const discovery = require("../../birds/web/static/academy/courses/decouvrir.json");
const origin = new URL(process.env.BIRD_URL || "http://127.0.0.1:9420").origin;
assert.equal(new URL(origin).hostname, "127.0.0.1");

async function exercise(browser, lang, width) {
  const base = origin + (lang === "fr" ? "/academie" : "/en/academy");
  const mobile = width < 600;
  const page = await browser.newPage({ locale: lang, viewport: { width, height: 900 }, hasTouch: mobile,
    isMobile: mobile, colorScheme: mobile ? "dark" : "light", reducedMotion: "reduce" });
  const errors = [];
  page.setDefaultTimeout(7500);
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/*", route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
  const loc = sel => page.locator(sel);
  const fits = async () => assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  await page.goto(base);
  const groups = loc(".ac-interests button");
  await groups.first().waitFor();
  assert.equal(await groups.count(), 4);
  const found = new Set();
  for (const i of [0, 3, 2, 1]) {
    await groups.nth(i).press("Space");
    assert.equal(await groups.nth(i).getAttribute("aria-pressed"), "true");
    assert.equal(await loc(".ac-practice-link").count(), 4);
    for (const item of await loc(".ac-practice-link").all()) found.add(await item.getAttribute("href"));
    await fits();
  }
  assert.equal(found.size, 16);
  if (process.env.SHOTS) await loc(".ac-practice").screenshot({ path: process.env.SHOTS + "/orientation-" + lang + width + ".png" });
  await loc(".ac-practice-link").nth(1).click();
  await loc(".ac-try").waitFor();
  assert.equal(page.url(), base + "/travail/tableaux");
  const prompt = await loc(".ac-try-text").textContent();
  assert.equal(await loc(".ac-try a").getAttribute("href"), "/?academie=travail.tableaux");
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"], { origin });
  await loc(".ac-try button").click();
  await page.waitForFunction(() => document.querySelector(".ac-try [role=status]").textContent);
  assert.equal(await page.evaluate(() => navigator.clipboard.readText()), prompt);
  await page.evaluate(() => Object.defineProperty(navigator, "clipboard", { value: null }));
  await loc(".ac-try button").click();
  assert.equal(await page.evaluate(() => window.getSelection().toString()), prompt);
  await fits();
  await page.goBack();
  await loc(".ac-interests button").nth(1).waitFor();
  assert.equal(await loc(".ac-interests button").nth(1).getAttribute("aria-pressed"), "true");
  await page.goto(base + "/usage/trois-modes#ac-activity");
  const cards = loc(".aw-mode-picker .aw-card");
  await cards.first().waitFor();
  const labels = await cards.first().locator("button").allTextContents();
  assert.deepEqual(labels, lang === "fr" ? ["En ligne", "Sur l’appareil", "Décision humaine"]
    : ["Online", "On the device", "Human decision"]);
  for (const [i, choice] of [0, 1, 2, 2].entries()) {
    await cards.nth(i).locator("button").nth(choice).press("Space");
    await fits();
  }
  assert.equal(await loc(".aw-mode-picker .aw-card.is-right").count(), 4);
  // Skim the whole course, finish the last lesson, then pick up an earlier skipped check.
  const keys = discovery.lessons.map(l => discovery.id + "." + l.id);
  const missed = discovery.lessons[1];
  await page.evaluate(keys => {
    const seen = Object.fromEntries(keys.map((k, i) => [k, i + 1]));
    localStorage.setItem("bird.academy.v1", JSON.stringify({ v: 1, seen, done: keys.filter(k => k !== keys[1]) }));
  }, keys);
  const course = base + "/" + discovery.id;
  const next = new URL(course + "/" + missed.id).pathname;
  await page.goto(base);
  assert.equal(await loc(".ac-hero .ac-btn-primary").getAttribute("href"), next);
  await page.goto(course);
  const resume = loc(".ac-course-hero .ac-btn-primary");
  assert.equal(await resume.getAttribute("href"), next);
  assert.equal(await loc(".ac-lesson-row.is-next a.ac-card-link").getAttribute("href"), next);
  await fits();
  if (process.env.SHOTS) await page.screenshot({ path: process.env.SHOTS + "/resume-" + lang + width + ".png" });
  const press = control => mobile ? control.tap() : control.press("Enter");
  await press(resume);
  for (const [i, q] of missed.check.entries()) await press(loc(".ac-check .ac-q-wrap").nth(i).getByRole("button").nth(q.answer));
  await page.goto(course);
  assert.equal(await resume.getAttribute("href"), new URL(course).pathname + "#quiz");
  assert.deepEqual(errors, []);
  await page.close();
  console.log("Academy orientation OK", lang, width);
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const lang of ["fr", "en"]) for (const width of [320, 1366]) await exercise(browser, lang, width);
  } finally {
    await browser.close();
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
