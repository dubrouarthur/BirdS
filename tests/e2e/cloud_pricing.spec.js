// Run against scripts/serve.py --demo with BIRD_URL=http://127.0.0.1:9461.
// Use Bird’s actual About pages and assets. Only the public pricing response is simulated.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");

const base = (process.env.BIRD_URL || "http://127.0.0.1:9461").replace(/\/$/, "");
const shots = process.env.SHOTS;
const pricing = {
  input_micros: 360000, output_micros: 2160000, topup_cents: 500,
  plans: [
    { id: "free", price_cents: 0, credits: 20, months: 1 },
    { id: "essential", price_cents: 100, credits: 120, months: 12 },
    { id: "plus", price_cents: 500, credits: 600, months: 1 },
    { id: "pro", price_cents: 1999, credits: 3000, months: 1 },
  ],
};
async function check(browser, lang, width, colorScheme) {
  const en = lang === "en";
  const mobile = width < 600;
  const page = await browser.newPage({
    locale: en ? "en-GB" : "fr-FR", colorScheme, reducedMotion: "reduce",
    viewport: { width, height: 900 }, isMobile: mobile, hasTouch: mobile,
  });
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  const tag = [lang, width, colorScheme].join("-");
  const root = page.locator("[data-cloud]");
  const panel = root.locator("[data-prices]");
  const fallback = root.locator("[data-on-request]");
  const input = page.locator("#cloud-in"), output = page.locator("#cloud-out");
  const clean = async selector => (await root.locator(selector).innerText()).replace(/\s/g,"");
  const view = base + "/a-propos/" + (en ? "en/" : "");
  const anchor = en ? "#pricing" : "#tarifs";
  const url = base + "/api/birdcloud/pricing";
  let reply = { json: { ok: true, pricing } };
  await page.route(url, route => route.fulfill(reply));
  page.setDefaultTimeout(5000);
  await page.goto(view);
  const shortcut = page.locator('.about-links a[href="' + anchor + '"]');
  if (mobile) await shortcut.tap();
  else { await shortcut.focus(); await page.keyboard.press("Enter"); }
  await panel.waitFor();
  await page.evaluate(() => document.fonts.ready);
  const paths = page.locator(".where-list");
  assert.equal(await paths.locator("li").count(), 2);
  assert.match(await page.locator(".where .section-head").innerText(),
    en ? /same BirdAgent engine runs on BirdCloud/ : /même moteur BirdAgent fonctionne dans BirdCloud/);
  const [cloud, local] = await paths.locator("li").allInnerTexts();
  assert.match(cloud, en ? /BirdCloud hosts and manages BirdAgent/ : /BirdCloud héberge et gère BirdAgent/);
  assert.match(local, /BirdAgent[\s\S]*Python[\s\S]*vLLM[\s\S]*Ollama[\s\S]*OpenAI/);
  assert.match(local, en ? /local Word, Excel and PowerPoint/ : /Word, Excel et PowerPoint locaux/);
  assert.match(await page.locator(".where-foot").innerText(),
    en ? /does not include the Workshop or the agent’s browser/ : /n’inclut ni l’Atelier ni le navigateur/);
  assert.match(await page.locator(".cloud-option").innerText(), /BirdModel/);
  assert.equal(new URL(page.url()).hash, anchor);
  assert.equal(await fallback.isVisible(), false);
  assert.equal(await clean("#cloud-estimate"), en ? "€0.90" : "0,90€");
  assert.match(await clean('[data-plan="essential"]'), en ? /€12/ : /12€/);
  assert.match(await clean('[data-plan="pro"]'), en ? /€19\.99/ : /19,99€/);
  const checkWidth = () => page.evaluate(() => Array.from(document.querySelectorAll(".where, .where *"))
    .filter(x => x.clientWidth && x.scrollWidth > x.clientWidth + 1).map(x => x.tagName + x.className));
  assert.deepEqual(await checkWidth(), [], tag);
  if (shots) {
    const section = page.locator(".where");
    await section.evaluate(el => window.scrollTo(0, window.scrollY + el.getBoundingClientRect().top - 100));
    await section.screenshot({path: path.join(shots, tag + ".png")});
  }
  const help = panel.locator("summary");
  if (mobile) await help.tap();
  else { await help.focus(); await page.keyboard.press("Space"); }
  assert.equal(await panel.locator("details p").isVisible(), true);
  await help.click();
  if (mobile) await input.tap();
  else await input.focus();
  await input.fill("4000");
  if (!mobile) {
    await page.keyboard.press("Tab");
    assert.equal(await output.evaluate(x => document.activeElement === x), true);
  }
  await output.fill("1000");
  assert.equal(await clean("#cloud-estimate"), en ? "€0.0036" : "0,0036€");
  await input.fill(en ? "4,000" : "4 000");
  assert.equal(await clean("#cloud-estimate"), en ? "€0.0036" : "0,0036€");
  await input.fill("-2");
  assert.equal(await input.getAttribute("aria-invalid"), "true");
  assert.doesNotMatch(await clean("#cloud-estimate"), /€/);
  await input.fill("0");
  await output.fill("0");
  assert.equal(await clean("#cloud-estimate"), en ? "€0.00" : "0,00€");
  await output.fill("1");
  assert.match(await clean("#cloud-estimate"), /0[.,]00000216/);
  await output.fill("");
  assert.doesNotMatch(await clean("#cloud-estimate"), /€/);
  if (width === 360 || width === 1280) {
    reply = { json: {ok: true, pricing: {
      ...pricing, input_micros: 780001, output_micros: 2500000, topup_cents: 999,
      plans: [...pricing.plans].reverse().map(p => p.id === "essential" ? {...p, price_cents: 199, credits: 321} : p)
    }}};
    await page.reload();
    await panel.waitFor();
    assert.equal(await clean("#cloud-estimate"), en ? "€1.405001" : "1,405001€");
    const plan = await clean('[data-plan="essential"]');
    assert.match(plan, /321/);
    assert.match(plan, /23[.,]88/);
    assert.match(await clean("[data-topup]"), /9[.,]99/);
    assert.deepEqual(await checkWidth(), []);
    for (reply of [
      { json: {ok: true, pricing: null} }, { status: 503, body: "Offline" }, { status: 404 },
      { json: {ok: true, pricing: {...pricing, output_micros: -5}} },
      { json: {ok: true, pricing: {...pricing, plans: pricing.plans.slice(1)}} },
      { json: {ok: true, pricing: {...pricing, plans: pricing.plans.map(() => pricing.plans[0])}} },
      { json: {ok: true, pricing: {...pricing, plans: pricing.plans.map(p => ({...p, months:1}))}} },
    ]) {
      await page.reload({ waitUntil: "networkidle" });
      assert.equal(await panel.isVisible(), false);
      assert.equal(await fallback.isVisible(), true);
      assert.doesNotMatch(await root.innerText(), /€/);
    }
  }
  assert.deepEqual(errors, [], tag);
  await page.close();
  console.log("OK", tag);
}
(async () => {
  if (shots) fs.mkdirSync(shots, {recursive: true});
  const browser = await chromium.launch({headless:true});
  try {
    for (const lang of ["fr", "en"]) {
      for (const [width, theme] of [[1280,"light"], [360,"dark"], [320,"light"], [768,"light"], [1024,"dark"]]) {
        await check(browser, lang, width, theme);
      }
    }
  } finally { await browser.close(); }
})().catch(err => {console.error(err); process.exitCode = 1;});
