// Run against scripts/serve.py --demo with BIRD_URL=http://127.0.0.1:9461.
// Use Bird’s actual About pages and assets. Only the public pricing response is simulated.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");

const base = (process.env.BIRD_URL || "http://127.0.0.1:9461").replace(/\/$/, "");
const shots = process.env.SHOTS;
const pricing = {
  topup_cents: 500,
  models: [
    {id: "bird-factory", min_plan: "free", label: "Bird Factory", input_micros: 360000, output_micros: 2160000, cached_input_micros: 18000},
    {id: "bird35", min_plan: "essential", label: "Bird Full", input_micros: 360000, output_micros: 2160000},
    {id: "gpt-oss-120b", min_plan: "plus", label: "GPT-OSS 120B", input_micros: 540000, output_micros: 3240000},
    {id: "deepseek-v41-flash", min_plan: "plus", label: "DeepSeek V4.1 Flash", input_micros: 900000, output_micros: 3600000, cached_input_micros: 18000},
    {id: "qwen3-coder", min_plan: "pro", label: "Qwen3 Coder", input_micros: 1800000, output_micros: 6000000, cached_input_micros: 600000},
    {id: "qwen3-vl", min_plan: "pro", label: "Qwen3 VL", input_micros: 1200000, output_micros: 5280000, cached_input_micros: 660000},
    {id: "deepseek-v4-pro", min_plan: "max", label: "DeepSeek V4 Pro", input_micros: 7800000, output_micros: 15600000, cached_input_micros: 600000},
    {id: "mimo-v26-pro", min_plan: "max", label: "MiMo V2.6 Pro", input_micros: 2322000, output_micros: 4698000, cached_input_micros: 19440},
  ],
  plans: [
    {id: "free", price_cents: 0, months: 1},
    {id: "essential", price_cents: 100, months: 12},
    {id: "plus", price_cents: 500, months: 1},
    {id: "pro", price_cents: 1999, months: 1},
    {id: "max", price_cents: 10000, months: 1},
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
  const clean = async selector => (await root.locator(selector).innerText()).replace(/\s/g,"");
  const view = base + "/a-propos/" + (en ? "en/" : "");
  const anchor = en ? "#pricing" : "#tarifs";
  const url = base + "/api/birdcloud/pricing";
  let reply = { json: { ok: true, pricing } };
  await page.route(url, route => route.fulfill(reply));
  page.setDefaultTimeout(5000);
  await page.goto(view);
  assert.match(await page.locator(".lede").first().innerText(),
    en ? /documents and code.*reopens the workbook/ : /documents et votre code.*rouvre le classeur/);
  if (shots && (width === 360 || width === 1280)) {
    await page.evaluate(() => document.fonts.ready);
    await page.screenshot({path: path.join(shots, "hero-" + tag + ".png")});
  }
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
  const picker = panel.locator("#cloud-plan");
  const modelList = panel.locator("[data-models] li");
  const checkWidth = () => page.evaluate(() => Array.from(document.querySelectorAll(".where, .where *"))
    .filter(x => x.clientWidth && x.scrollWidth > x.clientWidth + 1).map(x => x.tagName + x.className));
  const models = pricing.models.map(model => model.label);
  assert.equal(await panel.locator("[data-plan]").count(), 5);
  assert.equal(await picker.inputValue(), "plus");
  assert.deepEqual(await modelList.allInnerTexts(), models.slice(0, 4));
  assert.equal(await panel.locator("progress").getAttribute("value"), "35");
  assert.match(await clean('[data-plan="essential"]'), en ? /€12/ : /12€/);
  assert.match(await clean('[data-plan="pro"]'), en ? /€19\.99/ : /19,99€/);
  assert.equal(await clean('[data-plan="max"] [data-price]'), en ? "€100" : "100€");
  assert.doesNotMatch(await panel.innerText(), /cr[ée]dit|0[,.]36|per million|million de jetons/i);
  assert.equal(await panel.locator("[data-rates] li").count(), 0);
  assert.deepEqual(await checkWidth(), [], tag);
  if (shots) {
    const section = page.locator(".where");
    await section.evaluate(el => window.scrollTo(0, window.scrollY + el.getBoundingClientRect().top - 100));
    await section.screenshot({path: path.join(shots, tag + ".png")});
  }
  for (const [plan, limit] of [["free",1],["essential",2],["plus",4],["pro",6],["max",8]]) {
    if (plan === "free" || plan === "max") {
      const button = panel.locator('[data-plan="' + plan + '"] button');
      if (mobile) await button.tap();
      else { await button.focus(); await page.keyboard.press("Enter"); }
      assert.equal(await picker.evaluate(el => document.activeElement === el), true);
    } else await picker.selectOption(plan);
    assert.equal(await picker.inputValue(), plan);
    assert.equal(await panel.locator("[data-selected]").getAttribute("data-plan"), plan);
    assert.equal(await panel.locator('[aria-pressed="true"]').count(), 1);
    assert.deepEqual(await modelList.allInnerTexts(), models.slice(0, limit));
    assert.deepEqual(await checkWidth(), [], tag + plan);
  }
  const help = panel.locator("summary");
  if (mobile) await help.tap();
  else { await help.focus(); await page.keyboard.press("Space"); }
  const rates = panel.locator("[data-rates] li");
  await rates.first().waitFor();
  assert.equal(await rates.count(), models.length);
  assert.match(await rates.nth(3).innerText(), /0[.,]018/);
  assert.doesNotMatch(await rates.nth(1).innerText(), /cache/);
  assert.doesNotMatch(await panel.innerText(), /cr[ée]dit/i);
  assert.deepEqual(await checkWidth(), [], tag + " usage");
  await help.click();
  if (width === 360 || width === 1280) {
    const {min_plan, ...defaultTier} = pricing.models[1];
    reply = { json: {ok: true, pricing: {
      ...pricing, topup_cents: 999,
      models: [{ ...defaultTier, input_micros: 780001, output_micros: 2500000 }],
      plans: [...pricing.plans].reverse().map(p => p.id === "essential" ? {...p, price_cents: 199} : p)
    }}};
    await page.reload();
    await panel.waitFor();
    await picker.selectOption("free");
    assert.deepEqual(await modelList.allInnerTexts(), ["Bird Full"]);
    assert.match(await clean('[data-plan="essential"]'), /23[.,]88/);
    await help.click();
    await rates.first().waitFor();
    assert.match(await rates.first().innerText(), /0[.,]780001/);
    assert.match(await clean("[data-topup]"), /9[.,]99/);
    assert.deepEqual(await checkWidth(), []);
    const many = Array.from({length: 32}, (_, i) => i === 0 ? defaultTier : ({
      ...defaultTier, id: "custom-" + i, label: "Modèle métier " + i,
    }));
    reply = {json: {ok: true, pricing: {...pricing, models: many}}};
    await page.reload();
    await panel.waitFor();
    assert.equal(await modelList.count(), 32);
    assert.deepEqual(await checkWidth(), []);
    const malformed = [
      { models: [] }, { models: [...many, pricing.models[0]] },
      { models: [pricing.models[0], pricing.models[0]] },
      { models: [pricing.models[0], {...pricing.models[1], label: pricing.models[0].label}] },
      { models: [{...pricing.models[0], label: "<script>"}] },
      { models: [{...pricing.models[0], min_plan: "unknown"}] },
      { models: [{...pricing.models[0], output_micros: -5}] },
      { models: [{...pricing.models[0], cached_input_micros: 360001}] },
      { models: [{...pricing.models[0], cached_input_micros: 0}] },
      { plans: pricing.plans.map(p => ({...p, price_cents: 0})) },
    ];
    for (reply of [
      { json: {ok: true, pricing: null} }, { status: 503, body: "Offline" }, { status: 404 },
      ...malformed.map(data => ({ json: {ok: true, pricing: {...pricing, ...data}} })),
      { json: {ok: true, pricing: {...pricing, plans: pricing.plans.slice(1)}} },
      { json: {ok: true, pricing: {...pricing, plans: pricing.plans.map(() => pricing.plans[0])}} },
      { json: {ok: true, pricing: {...pricing, plans: pricing.plans.map(p => ({...p, months:1}))}} },
    ]) {
      await page.reload();
      await page.locator('[data-cloud][aria-busy="false"]').waitFor();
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
