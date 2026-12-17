// Run against scripts/serve.py --demo with BIRD_URL=http://127.0.0.1:9461.
// Use Bird’s actual About pages and assets. Only the public pricing response is simulated.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");

const base = (process.env.BIRD_URL || "http://127.0.0.1:9461").replace(/\/$/, "");
const shots = process.env.SHOTS;
const pricing = {
  image_model: "BirdImage v1",
  models: [
    {id: "bird35", min_plan: "free", label: "Bird35B"},
    {id: "ext-example", min_plan: "plus", label: "Example", plan_ids: ["plus","pro","max"]},
    {id: "ext-qwen35-397b", min_plan: "pro", label: "Qwen3.5 397B", plan_ids: ["pro","max"]},
  ],
  plans: [
    {id: "free", price_cents: 0, months: 1, workspaces: 0, examples: {reports: 7}},
    {id: "essential", price_cents: 100, months: 12, workspaces: 2, examples: {reports: 47, images: 8, edits: 5}},
    {id: "plus", price_cents: 400, months: 1, workspaces: 2, examples: {reports: 240, images: 43, edits: 28}},
    {id: "pro", price_cents: 1500, months: 1, workspaces: 4, examples: {reports: 1200, images: 216, edits: 144}},
    {id: "max", price_cents: 8900, months: 1, workspaces: 6, examples: {reports: 8888, images: 1600, edits: 1066}},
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
  assert.equal(await page.locator("h1").innerText(), en ? "Bird35B and Bird 4B" : "Bird35B et Bird 4B");
  const intro = await page.locator(".hero-copy .lede").innerText();
  assert.match(intro, en ? /documents.*code.*electricity use/ :
    /documents.*code.*limiter la consommation électrique/);
  assert.doesNotMatch(intro, /exemples|examples|fine-tun/i);
  for (const selector of ['meta[name="description"]','meta[property="og:description"]']) {
    assert.equal(await page.locator(selector).getAttribute("content"), intro);
  }
  assert.equal(await page.locator(".header-cta").getAttribute("href"), "/");
  assert.ok(await page.locator('.site-header .about-links a[href="' + anchor + '"]').isVisible());
  assert.equal(await page.locator(".hero-copy .btn").getAttribute("href"), anchor);
  assert.equal(await page.locator("header [data-try], .hero-copy [data-try]").count(), 1);
  if (shots && (width === 360 || width === 1280)) {
    await page.evaluate(() => document.fonts.ready);
    await page.screenshot({path: path.join(shots, "hero-" + tag + ".png")});
  }
  const open = async item => {
    if (mobile) await item.tap();
    else { await item.focus(); await page.keyboard.press("Enter"); }
  };
  const facts = page.locator(".model-facts summary");
  const specs = page.locator(".model-guide");
  assert.ok(await specs.isHidden());
  await open(facts);
  assert.ok(await specs.isVisible());
  assert.deepEqual(await page.locator(".model-guide dt").allTextContents(), ["Bird35B", "Bird 4B"]);
  const guide = await page.locator(".model-guide dd").allInnerTexts();
  assert.match(guide[0], en ? /35 billion.*about 3 billion active per token/ : /35 milliards.*environ 3 milliards actifs par jeton/);
  assert.match(guide[1], en ? /dense model.*4 billion/ : /modèle dense.*4 milliards/);
  await open(facts);
  assert.ok(await specs.isHidden());
  assert.equal(await page.locator("#demo-h").innerText(), "BirdAgent");
  assert.match(await page.locator(".demo-home .section-sub").innerText(),
    en ? /spreadsheet.*reopens the workbook/ : /tableur.*rouvre le classeur/);
  assert.doesNotMatch(await page.locator(".demo-home").innerText(), /\b(?:Excel|Word|PowerPoint)\b/i);
  const sample = page.locator(".budget");
  assert.match(await page.locator(".sc-card-h code").innerText(), /=B2\/\$B\$5/);
  assert.deepEqual(await sample.locator("tbody tr").evaluateAll(rows => rows.map(row =>
    [...row.cells].slice(1).map(cell => Number(cell.textContent.replace(/\D/g, ""))))),
    [[400, 50], [240, 30], [160, 20], [800, 100]]);
  if (shots && [360,1280].includes(width)) {
    await page.locator(".demo-home").screenshot({path: path.join(shots, "agent-" + tag + ".png")});
    await page.locator("#fonctions").screenshot({path: path.join(shots, "examples-" + tag + ".png")});
  }
  const paths = page.locator(".where-list");
  assert.equal(await paths.locator("li").count(), 2);
  const [cloud, local] = await paths.locator("li").allInnerTexts();
  assert.match(cloud, en ? /BirdCloud[\s\S]*BirdAgent in chat.*hosting.*nothing to install/ :
    /BirdCloud[\s\S]*BirdAgent dans le chat.*sans installation.*hébergement/);
  assert.match(local, en ? /same engine.*own servers.*another compatible model/ : /même moteur.*vos serveurs.*autre modèle compatible/);
  const setup = page.locator(".demo-home summary");
  assert.ok(await page.locator(".where-foot").isHidden());
  await open(setup);
  const installation = await page.locator(".where-foot").innerText();
  assert.match(installation, /Python[\s\S]*vLLM[\s\S]*Ollama[\s\S]*OpenAI/);
  assert.match(installation, en ? /local documents, spreadsheets and presentations/ :
    /documents, des tableurs et des présentations en local/);
  assert.match(installation, en ? /does not include the Workshop or the agent’s browser/ : /n’inclut ni l’Atelier ni le navigateur/);
  await open(setup);
  const shortcut = page.locator(width === 360 || width === 1280 ? ".hero-copy .btn" : '.about-links a[href="' + anchor + '"]');
  if (mobile) await shortcut.tap();
  else { await shortcut.focus(); await page.keyboard.press("Enter"); }
  await panel.waitFor();
  await page.evaluate(() => document.fonts.ready);
  await page.waitForFunction(() => {
    const target = document.querySelector("[data-cloud]").getBoundingClientRect();
    return target.top >= document.querySelector(".site-header").getBoundingClientRect().bottom - 1 &&
      target.top < innerHeight / 2 && document.querySelector(".about-links [aria-current]")?.hash === location.hash;
  });
  assert.match(await page.locator("#where-h").innerText(), /BirdCloud/);
  const tuning = page.locator(".cloud-option summary");
  await open(tuning);
  const business = await page.locator(".cloud-option").innerText();
  assert.match(business, /Bird35B.*Bird 4B/);
  assert.match(business, /fine-tun/i);
  assert.match(business, en ? /€8 per hour excluding VAT/ : /8\s*€ HT par heure/);
  await open(tuning);
  assert.equal(new URL(page.url()).hash, anchor);
  assert.equal(await fallback.isVisible(), false);
  const picker = panel.locator("#cloud-plan");
  const modelList = panel.locator("[data-models] li");
  const imageLabel = panel.locator("[data-image-model]");
  const included = panel.locator("[data-image-included]");
  const excluded = panel.locator("[data-image-excluded]");
  assert.match(await panel.innerText(), en
    ? /Each image you generate or edit also uses credits/
    : /Chaque image générée ou retouchée utilise aussi des crédits/);
  assert.equal(await imageLabel.innerText(), "BirdImage v1 + BirdCloud");
  const checkWidth = () => page.evaluate(() => Array.from(document.querySelectorAll(".where, .where *"))
    .filter(x => x.clientWidth && x.scrollWidth > x.clientWidth + 1).map(x => x.tagName + x.className));
  // A stale mobile grid rule once put the estimate and the model link in
  // the same cell. Both elements still individually fit their parent.
  const collisions = () => panel.locator("[data-plan]").evaluateAll(cards => cards.flatMap(card => {
    const boxes = [...card.children].map(el => el.getBoundingClientRect()).filter(r => r.width && r.height);
    return boxes.some((a, i) => boxes.slice(i + 1).some(b =>
      Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 &&
      Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1)) ? [card.dataset.plan] : [];
  }));
  const models = pricing.models.map(model => model.label + " + BirdCloud");
  assert.equal(await panel.locator("[data-plan]").count(), 5);
  const checkPublic = async () => {
    assert.equal(await panel.locator("progress, [data-volume], [data-comparison], [data-rates], [data-topup]").count(), 0);
    const copy = await panel.innerText();
    assert.match(copy, en ? /Bird credits.*all tasks/ : /crédits Bird.*toutes vos tâches/);
    assert.match(copy, en ? /Usage depends on the model.*task/ : /consommation dépend du modèle.*tâche/);
    assert.doesNotMatch(copy, /×|multiple|rounded down|arrondi|top-up|recharge|token|jeton|35\s*%|\d+\s*(?:crédits Bird|Bird credits)/i);
  };
  await checkPublic();
  assert.doesNotMatch(await page.locator("body").innerText(), /Bird(?:35)? (?:Factory|Full)/i);
  assert.equal(await picker.inputValue(), "plus");
  assert.deepEqual(await modelList.allInnerTexts(), models.slice(0, 2));
  assert.equal(await clean('[data-plan="essential"] .cloud-price'), en ? "€12/year" : "12€/an");
  assert.match(await clean('[data-plan="essential"] [data-schedule]'), en ? /€1\/month/ : /1€\/mois/);
  const prices = await panel.locator("[data-plan] [data-price]").allInnerTexts();
  assert.deepEqual(prices.map(price => price.replace(/\s/g, "")), en
    ? ["€0", "€12", "€4", "€15", "€89"]
    : ["0€", "12€", "4€", "15€", "89€"]);
  assert.match(await picker.locator("option:checked").innerText(), en ? /€4 \/ month/ : /4\s*€ \/ mois/);
  assert.doesNotMatch(await panel.innerText(), /0[,.]36|per million|million de jetons/i);
  assert.equal(await panel.locator("[data-rates] li").count(), 0);
  const notice = panel.locator("#cloud-subscribe");
  const subscribe = en ? "Subscribe" : "Souscrire";
  assert.equal(await panel.getByRole("button", {name: new RegExp("^" + subscribe)}).count(), 4);
  assert.equal(await panel.locator('[data-plan="free"] a.cloud-action').getAttribute("href"), "/");
  const requests = [];
  const watch = r => { if (new URL(r.url()).pathname.startsWith("/api/")) requests.push(r.method() + " " + r.url()); };
  page.on("request", watch);
  for (const [i, plan] of pricing.plans.entries()) {
    if (plan.price_cents === 0) continue;
    const card = panel.locator('[data-plan="' + plan.id + '"]');
    const name = await card.locator("h3").innerText();
    const button = card.getByRole("button", {name: subscribe + " · " + name, exact: true});
    assert.ok((await button.boundingBox()).height >= 44);
    if (mobile) await button.tap();
    else if (i === 1) await button.click();
    else await button.press(i === 2 ? "Space" : "Enter");
    await notice.waitFor();
    assert.equal(await notice.locator("h3").innerText(), en ? "Coming soon" : "À venir");
    assert.equal(await notice.locator("#cloud-choice").innerText(),
      name + " · " + prices[i] + (plan.months === 12 ? (en ? " / year" : " / an") : (en ? " / month" : " / mois")));
    assert.match(await notice.innerText(), en ? /plan stays the same.*haven’t been charged/ : /forfait reste inchangé.*aucun paiement/);
    assert.ok(await notice.locator("button").evaluate(el => el === document.activeElement));
    assert.deepEqual(await checkWidth(), [], tag + " " + name);
    if (shots && i === 3 && [360,1280].includes(width))
      await page.screenshot({path: path.join(shots, "subscribe-" + tag + ".png")});
    if (mobile || i % 2) await open(notice.locator("button"));
    else await page.keyboard.press("Escape");
    await notice.waitFor({state: "hidden"});
    assert.ok(await button.evaluate(el => el === document.activeElement));
    assert.equal(await picker.inputValue(), "plus");
    assert.equal(new URL(page.url()).hash, anchor);
  }
  page.off("request", watch);
  assert.deepEqual(requests, [], "checking availability must not contact an API");
  const task = panel.locator("#cloud-task");
  const basis = panel.locator("[data-basis]");
  const method = panel.locator(".cloud-method");
  assert.equal(await task.inputValue(), "reports");
  assert.ok(await task.isVisible());
  for (const key of ["images", "edits", "reports"]) {
    await task.selectOption(key);
    assert.equal(await picker.inputValue(), "plus");
    assert.match(await basis.innerText(), en ? /full monthly allowance/ : /tout le forfait du mois/);
    assert.equal(await panel.locator("[data-estimate]:visible").count(), 5);
    const estimates = await panel.locator("[data-estimate]").allInnerTexts();
    for (const [index, plan] of pricing.plans.entries()) {
      const amount = plan.examples[key];
      if (!amount) assert.equal(estimates[index], en ? "Not included" : "Non inclus");
      else {
        assert.match(estimates[index], /^≈/);
        assert.equal(Number(estimates[index].replace(/\D/g, "")), amount);
        const labels = en ? {reports:"summaries", images:"images", edits:"edits"} :
          {reports:"synthèses", images:"images", edits:"retouches"};
        assert.ok(estimates[index].endsWith(labels[key]));
      }
    }
    await checkPublic();
    assert.deepEqual(await checkWidth(), [], tag + key);
    assert.deepEqual(await collisions(), [], tag + " overlap: " + key);
  }
  await open(method.locator("summary"));
  assert.match(await method.innerText(), en ? /figures do not add up/ : /volumes ne s’additionnent pas/);
  assert.doesNotMatch(await method.innerText(), /\d+\s*(?:crédits Bird|Bird credits)/i);
  assert.deepEqual(await checkWidth(), [], tag + " assumptions");
  await open(method.locator("summary"));
  assert.deepEqual(await checkWidth(), [], tag);
  if (shots) {
    const section = page.locator(".where");
    // Let the entire section fit below the sticky header, even on narrow screens.
    const viewport = page.viewportSize();
    try {
      await page.setViewportSize({width, height: Math.ceil((await section.boundingBox()).height) + 200});
      await section.evaluate(el => window.scrollTo({top: scrollY + el.getBoundingClientRect().top - 130, behavior:"instant"}));
      await section.screenshot({path: path.join(shots, tag + ".png")});
    } finally {
      await page.setViewportSize(viewport);
    }
  }
  for (const [plan, limit] of [["free",1],["essential",1],["plus",2],["pro",3],["max",3]]) {
    if (plan === "free" || plan === "max") {
      const button = panel.locator('[data-plan="' + plan + '"] .cloud-access');
      if (mobile) await button.tap();
      else { await button.focus(); await page.keyboard.press("Enter"); }
      assert.equal(await picker.evaluate(el => document.activeElement === el), true);
    } else await picker.selectOption(plan);
    assert.equal(await picker.inputValue(), plan);
    assert.equal(await included.isVisible(), plan !== "free");
    assert.equal(await excluded.isVisible(), plan === "free");
    assert.equal(await imageLabel.textContent(), plan === "free" ? "" : "BirdImage v1 + BirdCloud");
    if (plan === "free") {
      assert.match(await excluded.innerText(), en ? /visitors.*Discovery/ : /sans compte.*Découverte/);
    } else {
      assert.match(await included.innerText(), en ? /Image creation and editing included/ :
        /Création et retouche incluses/);
    }
    const card = panel.locator('[data-plan="' + plan + '"]');
    const workspace = panel.locator("#cloud-workspace");
    const capacity = pricing.plans.find(p => p.id === plan).workspaces;
    assert.ok(await workspace.isVisible());
    if (capacity) {
      assert.match(await workspace.innerText(), new RegExp(capacity + (en ? " private workspaces" : " ateliers privés")));
      assert.equal(await card.locator("[data-workspace]").innerText(), capacity + (en ? " private workspaces" : " ateliers privés"));
    } else assert.match(await workspace.innerText(), en ? /shared workspace/ : /atelier partagé/);
    if (plan === "essential") assert.match(await picker.locator("option:checked").innerText(), en ? /€12 \/ year/ : /12\s*€ \/ an/);
    assert.equal(await card.locator(".cloud-access").innerText(), (en ? "View " : "Voir ") + limit +
      (en ? " model" : " modèle") + (limit > 1 ? "s" : ""));
    assert.equal(await modelList.filter({hasText: "Bird35B"}).count(), 1);
    assert.equal(await panel.locator("[data-selected]").getAttribute("data-plan"), plan);
    assert.equal(await panel.locator('[aria-pressed="true"]').count(), 1);
    assert.deepEqual(await modelList.allInnerTexts(), models.slice(0, limit));
    assert.deepEqual(await checkWidth(), [], tag + plan);
  }
  if (width === 360 || width === 1280) {
    // A second tab changes rates, capacity and rights. Keep the chosen plan and comparison
    // even if the open quote is for a different plan. No reload or account endpoint.
    await picker.selectOption("pro");
    await task.selectOption("images");
    await open(panel.locator('[data-plan="essential"] button.cloud-action'));
    await notice.waitFor();
    const changed = pricing.plans.map(plan => plan.id === "essential" ? {...plan, price_cents: 199} :
      plan.id === "pro" ? {...plan, price_cents: 2150, workspaces: 1, examples: {reports: 34, images: 64}} : plan);
    const changedModels = [pricing.models[0], {...pricing.models[2], label:"Qwen3.5 397B v2"}];
    reply = {json: {ok:true, pricing:{...pricing, plans:changed, models:changedModels}}};
    const refresh = async () => {
      await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
      await page.locator('[data-cloud][aria-busy="false"]').waitFor();
    };
    await refresh();
    assert.ok(await notice.isVisible());
    assert.match(await notice.locator("#cloud-choice").innerText(), /23[,.]88/);
    assert.ok(await notice.locator("button").evaluate(el => el === document.activeElement));
    await open(notice.locator("button"));
    assert.equal(await picker.inputValue(),"pro");
    assert.equal(await task.inputValue(),"images");
    assert.match(await picker.locator("option:checked").innerText(),/21[,.]50/);
    assert.match(await clean('[data-plan="pro"] [data-price]'),/21[,.]50/);
    assert.match(await clean('[data-plan="pro"] [data-estimate]'),/64/);
    assert.match(await panel.locator("#cloud-workspace").innerText(),en ? /1 private workspace/ : /1 atelier privé/);
    assert.match(await included.innerText(),en ? /creation only/ : /Création uniquement/);
    assert.deepEqual(await modelList.allInnerTexts(),["Bird35B + BirdCloud","Qwen3.5 397B v2 + BirdCloud"]);
    await picker.selectOption("plus");
    assert.deepEqual(await modelList.allInnerTexts(),["Bird35B + BirdCloud"]);
    await open(panel.locator('[data-plan="pro"] button.cloud-action'));
    reply = {json:{ok:true,pricing:null}};
    await refresh();
    assert.ok(await notice.isHidden());
    assert.ok(await fallback.isVisible());
    assert.doesNotMatch(await root.innerText(),/€/);
    reply = {json:{ok:true,pricing}};
    await refresh();
    assert.ok(await panel.isVisible());
    assert.equal(await picker.inputValue(),"plus");
    assert.deepEqual(await modelList.allInnerTexts(),models.slice(0,2));

    // A model open to Plus and Max only must remain absent on Pro.
    const selective = {...pricing.models[1], plan_ids:["plus", "max"]};
    const restricted = pricing.plans.map(p => {
      if (p.id === "pro") return {...p, workspaces: 0, examples: {reports: 99}};
      if (p.id === "plus") return {...p, workspaces: 1, examples: {reports: 1, images: 1}};
      return p;
    });
    reply = {json: {ok:true, pricing:{...pricing, plans:restricted, models:[pricing.models[0], selective]}}};
    await page.reload();
    await panel.waitFor();
    for (const [plan, n] of [["plus",1],["pro",0],["max",1]]) {
      await picker.selectOption(plan);
      assert.equal(await modelList.filter({hasText:selective.label}).count(),n);
      assert.equal(await included.isVisible(), plan !== "pro");
      if (plan === "plus") {
        assert.match(await included.innerText(), en ? /creation only/ : /Création uniquement/);
        assert.equal(await panel.locator('[data-plan="plus"] [data-workspace]').innerText(),
          en ? "1 private workspace" : "1 atelier privé");
      }
      if (plan === "pro") assert.match(await panel.locator("#cloud-workspace").innerText(),
        en ? /shared workspace/ : /atelier partagé/);
    }
    const basicPlans = pricing.plans.map(({id, price_cents, months}) => ({id, price_cents, months}));
    const {min_plan, ...defaultTier} = pricing.models[0];
    reply = { json: {ok: true, pricing: {
      ...pricing, topup_cents: 999,
      models: [{ ...defaultTier, input_micros: 780001, output_micros: 2500000 }],
      plans: [...basicPlans].reverse().map(p => p.id === "essential" ? {...p, price_cents: 199, usage_multiple: 17, credit_cents: 198765} : p)
    }}};
    await page.reload();
    await panel.waitFor();
    assert.ok(await task.isHidden());
    assert.ok(await method.isHidden());
    assert.equal(await panel.locator("[data-estimate]:visible,[data-workspace]:visible").count(), 0);
    await picker.selectOption("free");
    assert.deepEqual(await modelList.allInnerTexts(), ["Bird35B + BirdCloud"]);
    assert.match(await clean('[data-plan="essential"]'), /23[.,]88/);
    // Old servers also sent per-token rates, credit values, top-up and a usage multiplier.
    assert.doesNotMatch(await panel.innerText(), /0[.,]780001|9[.,]99|198765|780001|2500000|999/);
    await checkPublic();
    assert.deepEqual(await checkWidth(), []);
    const many = Array.from({length: 32}, (_, i) => i === 0 ? defaultTier : ({
      ...defaultTier, id: "custom-" + i, label: "Modèle métier " + i,
    }));
    const {image_model, ...legacy} = pricing;
    reply = {json: {ok: true, pricing: {...legacy, models: many, plans: basicPlans}}};
    await page.reload();
    await panel.waitFor();
    assert.equal(await modelList.count(), 32);
    await checkPublic();
    assert.equal(await imageLabel.textContent(), "");
    assert.ok(await included.isVisible());
    assert.deepEqual(await checkWidth(), []);
    // The image label is optional. Unexpected data must never reveal an internal route or break the grid.
    const unexpected = "private/model:" + "t".repeat(200);
    reply = {json: {ok: true, pricing: {...pricing, image_model: unexpected, image_provider: "private-name",
      models: [{...defaultTier, label:"M".repeat(48)}]}}};
    await page.reload();
    await panel.waitFor();
    await picker.selectOption("essential");
    assert.equal(await imageLabel.textContent(), "");
    assert.ok(await included.isVisible());
    assert.doesNotMatch(await panel.innerText(), /private\/model|private-name|unlimited|illimit[ée]/i);
    assert.deepEqual(await checkWidth(), []);
    const malformed = [
      { models: [] }, { models: [...many, pricing.models[0]] },
      { models: [pricing.models[0], pricing.models[0]] },
      { models: [pricing.models[0], {...pricing.models[1], label: pricing.models[0].label}] },
      { models: [{...pricing.models[0], label: "<script>"}] },
      { models: [{...pricing.models[0], min_plan: "unknown"}] },
      { models: [{...pricing.models[0], plan_ids:["unknown"]}] },
      { models: [{...pricing.models[0], plan_ids:["free","free"]}] },
      { models: [{...pricing.models[0], plan_ids:[]}] },
      { plans: pricing.plans.map(p => ({...p, price_cents: 0})) },
      { plans: pricing.plans.map(p => ({...p, price_cents: -1})) },
      { plans: pricing.plans.map(p => p.id === "free" ? {...p, workspaces: 1} : p) },
      { plans: pricing.plans.map(p => p.id === "free" ? {...p, examples: {reports: 7, images: 1}} : p) },
      { plans: pricing.plans.map(p => p.id === "plus" ? {...p, examples: {reports: -1}} : p) },
      { plans: pricing.plans.map(p => p.id === "max" ? {...p, examples: {reports: 1, edits: 0}} : p) },
      { plans: pricing.plans.map(p => p.id === "pro" ? {...p, workspaces: 11} : p) },
      { plans: [...basicPlans.slice(0, 4), pricing.plans[4]] },
    ];
    for (reply of [
      { json: {ok: true, pricing: null} }, { status: 503, body: "Offline" }, { status: 404 },
      ...malformed.map(data => ({ json: {ok: true, pricing: {...pricing, ...data}} })),
      { json: {ok: true, pricing: {...pricing, plans: pricing.plans.slice(1)}} },
      { json: {ok: true, pricing: {...pricing, plans: pricing.plans.map(() => pricing.plans[0])}} },
      { json: {ok: true, pricing: {...pricing, plans: pricing.plans.map(p => ({...p, months:1}))}} },
    ]) {
      // Exercise the same stale-catalogue path as the browser's Back/Forward cache.
      await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent("pageshow", {persisted:true})));
      await page.locator('[data-cloud][aria-busy="false"]').waitFor();
      assert.equal(await panel.isVisible(), false);
      assert.equal(await fallback.isVisible(), true);
      assert.doesNotMatch(await root.innerText(), /€/);
    }
  }
  if (width === 360 || width === 1280) {
    for (const id of ["brief", "documents", "entreprises"]) {
      const topic = page.locator("#" + id + " details.home-fold");
      assert.ok(await topic.locator("h2").isHidden());
      await page.goto(view + "#" + id);
      await topic.locator("h2").waitFor({state: "visible"});
      // Gallery images, the asynchronous price panel and deep-link scrolling
      // can still shift a topic after the browser marks its heading visible.
      const summary = topic.locator("summary");
      await summary.evaluate(el => el.scrollIntoView({block:"center", behavior:"instant"}));
      await open(summary);
      assert.ok(await topic.locator("h2").isHidden());
    }
    await page.reload();
    await page.locator("#entreprises details[open] h2").waitFor({state: "visible"});
  }
  assert.deepEqual(errors, [], tag);
  await page.close();
  console.log("OK", tag);
}
(async () => {
  if (shots) fs.mkdirSync(shots, {recursive: true});
  const browser = await chromium.launch({headless:true, executablePath:process.env.BROWSER_PATH || undefined});
  try {
    for (const lang of ["fr", "en"]) {
      for (const [width, theme] of [[1280,"light"], [360,"dark"], [320,"light"], [768,"light"], [1024,"dark"]]) {
        await check(browser, lang, width, theme);
      }
    }
  } finally { await browser.close(); }
})().catch(err => {console.error(err); process.exitCode = 1;});
