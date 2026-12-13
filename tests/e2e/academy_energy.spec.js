// Real lesson, arithmetic and controls. Local demo only. Never follow a source link.
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require("playwright");
const root = new URL(process.env.BIRD_URL || "http://127.0.0.1:9420/");
assert.equal(root.hostname, "127.0.0.1");

async function exercise(browser, lang, width, colorScheme) {
  const mobile = width < 600, fr = lang === "fr";
  const page = await browser.newPage({ locale:lang, viewport:{ width, height:800 }, isMobile:mobile,
    hasTouch:mobile, colorScheme, reducedMotion:mobile ? "reduce" : "no-preference" });
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/*", r => new URL(r.request().url()).origin === root.origin ? r.continue() : r.abort());
  const open = async (slug, selector) => {
    await page.goto(root.origin + (fr ? "/academie/" : "/en/academy/") + "consomme/" + slug + "#ac-activity");
    await page.locator(selector).waitFor();
    await page.evaluate(() => document.fonts.ready);
  };
  const hit = el => mobile ? el.tap() : el.press("Enter");
  const check = async (name, focus) => {
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), name);
    assert.ok(await page.locator(".aw-energy").evaluate(el => el.scrollWidth <= el.clientWidth + 1), name);
    if (!process.env.SHOTS) return;
    await page.locator(focus).evaluate(el => el.scrollIntoView({block:"center", behavior:"instant"}));
    await page.screenshot({path:path.join(process.env.SHOTS, [name,lang,width].join("-")+".png"), animations:"disabled"});
  };
  const invalid = async (input, result, text) => {
    await input.fill(text);
    assert.equal(await input.getAttribute("aria-invalid"), "true");
    const id = await input.getAttribute("aria-describedby");
    assert.match(await page.locator("#"+id).innerText(), fr ? /entier/i : /whole number/i);
    assert.equal(await result.textContent(), "");
  };
  await open("entrainer-utiliser", ".aw-multiplier");
  const volume = page.locator(".aw-multiplier");
  const fields = volume.locator(".aw-number");
  const detail = volume.locator("summary");
  if (await detail.count()) await hit(detail);
  const own = volume.locator(".aw-big");
  assert.match(await own.innerText(), /876\s*kWh/);
  await invalid(fields.first(), own, "");
  await invalid(fields.nth(1), own, "0.5");
  await fields.first().fill("10");
  assert.equal(await own.textContent(), "");
  await fields.nth(1).fill("1000");
  assert.match(await own.innerText(), /876\s*kWh/);
  await invalid(fields.last(), own, "3651");
  await fields.last().fill("0");
  assert.match(await own.innerText(), /0\s*Wh/);
  await fields.last().fill("365");
  await hit(detail);
  const days = volume.locator('input[type="range"]');
  const feedback = volume.locator(".aw-result[role=status]");
  const refs = volume.locator(".aw-chip");
  await days.fill("5");
  assert.match(await feedback.innerText(), /87\s*MWh/);
  await check("before", ".aw-multiplier");
  await days.press("ArrowRight");
  assert.equal(await feedback.evaluate(el => el.classList.contains("is-right")),true);
  assert.match((await feedback.innerText()).replace(/[,\s]/g,""), /1200MWh.*1440MWh/);
  await check("solved", ".aw-multiplier");
  await days.press("End");
  assert.equal(await feedback.evaluate(el => el.classList.contains("is-right")),false);
  await hit(refs.last());
  assert.equal(await refs.last().getAttribute("aria-pressed"),"true");
  await days.fill("4");
  assert.equal(await feedback.evaluate(el => el.classList.contains("is-right")),true);
  assert.match((await feedback.innerText()).replace(/[,\s]/g,""), /1020MWh.*1360MWh/);
  await hit(detail);
  assert.match(await own.innerText(), /1[.,]24\s*MWh/);
  await check("personal", ".aw-multiplier details");
  await open("geants-oiseau", ".aw-giant-vs-bird");
  const scale = page.locator(".aw-giant-vs-bird");
  const weights = scale.locator('input[type="range"]');
  await weights.first().press("Home");
  await weights.last().press("End");
  const ratio = scale.locator(".aw-result strong");
  assert.match(await ratio.innerText(), fr ? /même/i : /same/i);
  const circles = await scale.locator("circle").evaluateAll(els => els.map(el => el.getAttribute("r")));
  assert.equal(circles[0], circles[1]);
  await weights.first().fill("70");
  assert.match(await ratio.innerText(), fr ? /1,4/ : /1\.4/);
  await check("ratio", ".aw-giant-vs-bird");
  await open("une-reponse", ".aw-energy-calc");
  const annual = page.locator(".aw-energy-calc");
  const estimate = annual.locator(".aw-figs");
  await invalid(annual.locator("input"),estimate,"-3");
  await annual.locator("select").first().selectOption("0.34");
  assert.equal(await estimate.textContent(),"");
  await annual.locator("input").fill("0");
  assert.match(await estimate.innerText(), /\b0\s*mL/);
  assert.equal(await estimate.locator(".aw-eq").count(),0);
  await annual.locator("input").fill("20");
  assert.match(await estimate.innerText(), /2[,.]48\s*kWh/);
  assert.match(await estimate.innerText(), /2[,.]34\s*L/); // 2,336 mL at three significant figures
  assert.match(await estimate.locator(".aw-source a").last().getAttribute("href"), /blog.samaltman.com/);
  for (const key of ["eu","world","fr"]) {
    await annual.locator("select").last().selectOption(key);
    const unit = key === "fr" ? /CO₂e/ : /CO₂(?!e)/;
    assert.match(await annual.locator("select").last().locator("option:checked").textContent(),unit);
    assert.match(await estimate.locator(".aw-stats").innerText(),unit);
  }
  await check("yearly", ".aw-energy-calc");
  await open("carbone", ".aw-grid-switch");
  const bars = page.locator(".aw-grid-switch .aw-bar-val");
  assert.match(await bars.first().innerText(), /CO₂e/);
  assert.match(await bars.last().innerText(), /CO₂(?!e)/);
  await open("energie-disponible", ".aw-energy-map");
  await hit(page.locator(".aw-map button").nth(2));
  assert.match(await page.locator(".aw-energy-map .aw-result").innerText(), /0[.,]00024 kWh × 473 g CO₂\/kWh/);
  await check("world", ".aw-energy-map");
  await open("eau-chaleur", ".aw-water-explorer");
  const water = page.locator(".aw-water-explorer");
  await invalid(water.locator("input"), water.locator(".aw-result"), "10000001");
  await hit(water.locator('[data-zone="cooling"]'));
  assert.equal(await water.locator(".aw-result").textContent(),"");
  await check("invalid", ".aw-water-explorer input");
  await water.locator("input").fill("0");
  assert.match(await water.locator(".aw-result").innerText(), /≈ 0\s*mL/);
  await water.locator("input").fill("1");
  assert.match(await water.locator(".aw-result").innerText(), fr ? /1 réponse ≈/ : /1 answer ≈/);
  await water.locator("input").fill("100");
  assert.match(await water.locator(".aw-result").innerText(), /26\s*mL/i);
  assert.deepEqual(errors,[]);
  console.log(lang,width,colorScheme,"threshold, custom calculation, source and numeric validation OK");
  await page.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const config of [["fr",320,"dark"],["en",1280,"light"],["fr",1366,"light"],["en",390,"dark"]])
      await exercise(browser,...config);
  } finally {await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
