// Real subscription cards and dialogs, local assets only. Versioned writes are simulated below.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const root = path.resolve(__dirname, "../../birds/web");
const pricing = "/api/admin/birdcloud/pricing";
const access = "/api/admin/birdcloud/plans/pro/models";
const ids = ["free", "essential", "plus", "pro", "max"];
const oss = "ext-oss-120b", qwen = "ext-qwen35-397b";
const plans = ids.map((id, i) => ({
  id, price_cents:[0, 100, 500, 1790, 10000][i], credit_cents:[7, 43, 216, 1080, 8000][i], months:i === 1 ? 12 : 1,
}));
const accounts = plans.map((p, i) => ({
  ...p, tier:i < 3 ? "free" : "pro", name:["Free", "Essential", "Plus", "Premium", "Max"][i],
  messages:50 * (i + 1), agent:10 * (i + 1), members:10 - i, status:"active", version:i + 2,
}));
const rates = {enabled:true, input_micros:360000, output_micros:2160000, cost_input_micros:60000, cost_output_micros:360000};
const book = {version:19, published:true, plans, topup_cents:500, models:[
  {...rates, id:"bird35", label:"Bird Full", min_plan:"free"},
  {...rates, id:"bird-factory", label:"Bird Factory", min_plan:"free"},
  {...rates, id:oss, label:"GPT-OSS 120B", provider:"hf", remote_model:"openai/gpt-oss-120b:example",
    cached_input_micros:120006, cost_cached_input_micros:20001,
    context:131072, vision:false, min_plan:"plus", plan_ids:["plus", "pro", "max"]},
  {...rates, id:qwen, label:"Qwen3.5 397B", provider:"ovh", remote_model:"Qwen3.5-397B-A17B",
    context:65536, vision:true, min_plan:"max", plan_ids:["max"]},
]};

async function check(browser, lang, width, colorScheme) {
  const phone = width < 600;
  // One branch has a deliberately more expensive image edit: the worst cost per credit wins.
  const imageHeavy = lang === "en" && phone;
  let imageRates = [
    {cost_micros:20000, price_micros:120000},
    {cost_micros:imageHeavy ? 60000 : 30000, price_micros:180000},
  ];
  const page = await browser.newPage({viewport:{width, height:phone ? 770 : 920}, locale:lang, colorScheme,
    isMobile:phone, hasTouch:phone, serviceWorkers:"block"});
  page.setDefaultTimeout(10000);
  const errors = [], writes = [], budgets = [];
  let stored = structuredClone(book), collateral = false;
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({lang})), lang);
  await page.route("**/*", route => {
    const req = route.request(), url = new URL(req.url()), file = url.pathname;
    const reject = () => { errors.push(req.method() + " " + req.url()); return route.abort(); };
    const send = json => route.fulfill({json:json.pricing ? {...json, image_rates:imageRates} : json});
    if (url.origin !== "http://127.0.0.1") return reject();
    if (req.method() === "POST" && file === access) {
      const body = req.postDataJSON();
      writes.push(body);
      if (req.headers()["x-bird-admin"] !== "1" || !Array.isArray(body.models)) return reject();
      if (body.version !== stored.version) return route.fulfill({status:409, json:{detail:{code:"conflict"}}});
      const models = stored.models.map(m => {
        if (!m.plan_ids) return m;
        const plan_ids = ids.filter(id => id === "pro" ? body.models.includes(m.id) : m.plan_ids.includes(id));
        return {...m, plan_ids, min_plan:plan_ids[0]};
      });
      if (collateral) {
        // A 200 that also removes access on Max must not be reported as a successful save.
        const row = models.find(m => m.id === oss);
        row.plan_ids = row.plan_ids.filter(id => id !== "max");
        return send({ok:true, pricing:{...stored, models, version:stored.version + 1}});
      }
      stored = {...stored, models, version:stored.version + 1};
      return send({ok:true, pricing:stored});
    }
    if (req.method() === "POST" && file === pricing) {
      const body = req.postDataJSON();
      if (req.headers()["x-bird-admin"] !== "1" || !Array.isArray(body.plans)) return reject();
      budgets.push(body);
      if (body.version !== stored.version) return route.fulfill({status:409, json:{detail:{code:"conflict"}}});
      if (collateral) return send({ok:true, pricing:{...body, topup_cents:900, version:stored.version + 1}});
      stored = {...body, version:stored.version + 1};
      return send({ok:true, pricing:stored});
    }
    if (req.method() !== "GET") return reject();
    if (file === "/admin") return route.fulfill({path:path.join(root, "admin/index.html")});
    if (file.startsWith("/admin/assets/")) return route.fulfill({path:path.join(root, "admin", path.basename(file))});
    if (file.startsWith("/static/")) return route.fulfill({path:path.join(root, file)});
    if (file === "/api/admin/session") return send({signed_in:true});
    if (file === "/api/admin/overview") return send({counts:{users:40, active_7d:18, active_today:6}});
    if (file === "/api/admin/subscriptions")
      return send({ok:true, plans:accounts.map((p,i) => ({...p,...stored.plans[i]})),
        catalogue_version:stored.version, catalogue_prices:Object.fromEntries(stored.plans.map(p=>[p.id,p.price_cents])),
        monthly_policy:phone ? "check" : "estimate", today:{active:6, messages:12, agent:2}, daily:[]});
    if (file === pricing) return send({ok:true, pricing:stored, configured_models:[oss, qwen]});
    return reject();
  });
  const el = selector => page.locator(selector);
  const hit = selector => phone ? el(selector).tap() : el(selector).press("Enter");
  const box = id => "#sub-model-" + id;
  const toggle = id => phone ? el(box(id)).tap() : el(box(id)).press("Space");
  const form = el(".sub-dialog");
  const confirm = "dialog[open]:has(#dlg-confirm-title)";
  const shot = async name => {
    await page.evaluate(() => document.fonts.ready);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1 &&
      [...document.querySelectorAll(".sub-card, dialog[open], dialog[open] form")].every(e => e.scrollWidth <= e.clientWidth + 1)),
      name + " must fit the viewport");
    if (process.env.SHOTS) {
      if (phone) await page.waitForTimeout(250); // Chromium tap highlight.
      await page.screenshot({path:path.join(process.env.SHOTS, "plan-" + name + "-" + lang + "-" + width + ".png"),
        animations:"disabled", caret:"hide"});
    }
  };
  async function checkChoices(selected) {
    for (const id of [oss, qwen]) assert.equal(await el(box(id)).isChecked(), selected.includes(id), id);
  }
  async function open(id, selected) {
    const card = el(".sub-card").filter({has:el("#sub-models-" + id)});
    const tags = await card.locator(".sub-model-tags span").allTextContents();
    assert.deepEqual(tags, ["Bird35B", ...selected.map(k => book.models.find(m => m.id === k).label)]);
    await hit("#sub-models-" + id);
    await el(box(oss)).waitFor();
    const text = await form.innerText();
    assert.equal(text.match(/Bird35B/g)?.length, 1, "one public Bird35B for the two internal routes");
    assert.doesNotMatch(text, /Bird Full|Bird Factory|bird-factory/);
    assert.equal(await form.locator('input[type="checkbox"]:enabled').count(), 2);
    const bird = form.locator(".sub-model-option").filter({hasText:"Bird35B"});
    assert.equal(await bird.locator(".sub-status.active").innerText(), lang === "fr" ? "Inclus" : "Included");
    assert.ok(await el("#sub-save").isDisabled());
    await checkChoices(selected);
  }
  async function cancel() {
    if (phone) await hit(".sub-dialog .dialog-actions .btn-quiet");
    else await page.keyboard.press("Escape");
    await form.waitFor({state:"detached"});
  }
  async function commit(selected) {
    const previous = stored.version, n = writes.length;
    await hit("#sub-save");
    await el(confirm).waitFor();
    assert.equal(writes.length, n, "confirmation required");
    const refreshed = page.waitForResponse(r => new URL(r.url()).pathname === pricing && r.request().method() === "GET");
    await Promise.all([refreshed, hit(confirm + " .btn-primary")]);
    await form.waitFor({state:"detached"});
    assert.deepEqual(writes.slice(n), [{version:previous, models:selected}]);
    assert.equal(stored.version, previous + 1);
    await el("#sub-models-pro:enabled").waitFor();
  }

  await page.goto("http://127.0.0.1/admin#subscriptions");
  for (const id of ids) await el(".sub-card #sub-models-" + id + ":enabled").waitFor();
  await el("#quick-plan").selectOption("pro");
  await el("#quick-model").selectOption("bird35");
  await el(".sub-pricing-choices").evaluate(e => e.scrollIntoView({block:"center"}));
  assert.match(await el(".sub-pricing-facts").innerText(),/10[,.]8/);
  assert.match(await el(".sub-quick-table").innerText(),/0[,.]36/);
  await shot("pricing");
  await hit("#quick-credits");
  assert.match(await form.innerText(), /contrats en cours|existing contracts/i);
  await hit("#cloud-monthly-allowance-target-quick");
  assert.equal((await el("#cloud-monthly-credits").inputValue()).replace(",","."), "8.95");
  await cancel();
  await hit("#quick-public");
  assert.ok(await el("#cloud-pro-price").evaluate(e => document.activeElement === e));
  assert.equal(await form.locator(".sub-cloud-plans fieldset:visible").count(), 1);
  assert.equal(await form.locator(".sub-cloud-model:visible").count(), 0);
  await cancel();
  await el("#quick-model").selectOption(oss);
  await hit("#quick-rate");
  assert.ok(await el("#cloud-model-2-output_micros").isVisible());
  assert.equal(await form.locator(".sub-external:visible, .sub-cloud-access:visible").count(), 0);
  await cancel();
  await el("#quick-model").selectOption("bird35");
  await hit("#quick-rate");
  assert.equal(await el(".sub-cloud-model:visible").count(),1);
  await hit("#cloud-model-0-target-quick");
  assert.equal((await el("#cloud-model-0-output_micros").inputValue()).replace(",","."), "0.6");
  assert.equal((await el("#cloud-model-0-input_micros").inputValue()).replace(",","."), "0.1");
  await shot("pricing-rate");
  await cancel();
  await hit("#sub-vm-pro");
  assert.ok(await el("#sub-sandbox").isVisible());
  assert.equal(await el("#sub-sandbox-limit option").count(), 11);
  await cancel();
  assert.deepEqual(budgets, []);
  assert.deepEqual(writes, []);
  await el("#sub-models-pro").evaluate(e => e.scrollIntoView({block:"center"}));
  assert.match(await el(".sub-root").innerText(), phone ? /solde avant chaque demande|balance before each request/
    : /indicatif pour Bird35B|indicative for Bird35B/);
  assert.equal(await el(".sub-card .sub-daily, .sub-card .sub-quotas").count(), 0);
  assert.equal(await el(".sub-card .sub-allowance").count(), ids.length);
  for (const text of await el(".sub-card .sub-allowance").allInnerTexts())
    assert.match(text, lang === "fr" ? /crédits Bird\s*\/\s*mois/ : /Bird credits\s*\/\s*month/);
  await shot("cards");
  assert.equal(await el(".sub-card .sub-margin:not([open])").count(),ids.length);
  const premium = ".sub-card .sub-margin[data-plan=pro]";
  assert.match(await el(premium+" summary").innerText(),imageHeavy ? /75[,.]87\s*%/ : /87[,.]93\s*%/);
  await hit(premium+" summary");
  const numbers = await el(premium+" [data-amount]").evaluateAll(rows => Object.fromEntries(rows.map(row =>
    [row.dataset.amount, row.querySelector("dd").innerText.replace(/\D/g, "")])));
  // 17.90 incl. VAT / 1.20, less the provider's cost of all 10.80 credits. No fees or reserve.
  assert.deepEqual(numbers, {gross:"1790", net:"1492", credits:"1080", inference:imageHeavy ? "360" : "180",
    "allowance-margin":"276", "model-margin":imageHeavy ? "6667" : "8333",
    result:imageHeavy ? "1132" : "1312", margin:imageHeavy ? "7587" : "8793"});
  assert.equal(await el(".sub-card .sub-margin[data-plan=free] [data-amount=margin]").count(),0);
  assert.match(await el(".sub-card .sub-margin[data-plan=essential]").textContent(),/12 mois|12 months/);
  assert.match(await el(premium).innerText(),/Texte et images|Text and images/);
  assert.doesNotMatch(await el(".sub-card .sub-margin[data-plan=free]").textContent(),/Texte et images|Text and images/);
  assert.doesNotMatch(await el(premium).innerText(),/publication bloquée|publishing is blocked/i);
  await el(premium).evaluate(e=>e.scrollIntoView({block:"center"}));
  await shot("margin");
  await hit(premium+" summary");
  const credit = el("#cloud-monthly-credits");
  const amount = el(".sub-card").filter({has:el("#sub-credits-pro")}).locator(".sub-allowance");
  await hit("#sub-credits-pro");
  assert.equal(await credit.inputValue(), lang === "fr" ? "10,8" : "10.8");
  assert.ok(await el("#sub-save").isDisabled());
  await hit(".sub-dialog .sub-cloud-calc summary");
  await hit("#cloud-monthly-allowance-apply");
  assert.equal((await credit.inputValue()).replace(",","."), "8.95");
  assert.deepEqual(budgets, []);
  await credit.fill("10.8");
  await hit(".sub-dialog .sub-margin summary");
  assert.match(await form.locator(".sub-margin [data-amount=inference]").innerText(),imageHeavy ? /3[.,]60/ : /1[.,]80/);
  await credit.fill("1000");
  assert.match(await form.locator(".sub-margin[open] [data-amount=inference]").innerText(),
    imageHeavy ? /333[.,]33/ : /166[.,]67/);
  assert.match(await form.locator("[data-amount=margin] dd").innerText(),/[-−]/);
  assert.ok(await el("#sub-save").isEnabled(), "negative margins are allowed after confirmation");
  await hit("#sub-save");
  await hit(confirm + " .btn-quiet");
  assert.deepEqual(budgets, []);
  await credit.fill("8.237");
  assert.ok(await form.locator(".sub-margin").isHidden());
  assert.ok(await el("#sub-save").isDisabled());
  await credit.fill("8.23");
  assert.match(await form.locator(".sub-margin[open] [data-amount=inference]").innerText(),
    imageHeavy ? /2[.,]74/ : /1[.,]37/);
  await hit(".sub-dialog .sub-margin summary");
  await hit(".sub-dialog .sub-daily summary");
  assert.match(await form.innerText(), /GPT-OSS 120B/);
  assert.match(await form.innerText(), /0[,.]120006/);
  assert.equal(await form.locator('a[href="/admin/images"]').getAttribute("target"), "_blank");
  assert.doesNotMatch(await form.innerText(), /Qwen3.5 397B/);
  await shot("allowance");
  await hit("#sub-save");
  await hit(confirm + " .btn-quiet");
  assert.deepEqual(budgets, []);
  await hit("#sub-save");
  collateral = true;
  await hit(confirm + " .btn-primary");
  await form.locator('[role="alert"]').waitFor();
  assert.match(await amount.innerText(), /10[,.]8/);
  collateral = false;
  await hit("#sub-save");
  await hit(confirm + " .btn-primary");
  await form.waitFor({state:"detached"});
  const edited = structuredClone(book);
  edited.plans[3].credit_cents = 823;
  assert.deepEqual(budgets, [edited, edited], "only the selected plan's allowance changes");
  assert.match(await amount.innerText(), /8[,.]23/);
  assert.equal(await el("#sub-credits-pro").evaluate(e => document.activeElement === e), true);
  await hit("#sub-edit-pro");
  assert.match(await form.innerText(), /8[,.]23/);
  assert.equal(await form.locator("#sub-messages,#sub-agent,.sub-daily").count(), 0);
  assert.doesNotMatch(await form.textContent(), /limites de secours|fallback limits|limites quotidiennes|daily limits/i);
  await shot("monthly-plan");
  await cancel();
  await hit("#sub-credits-pro");
  await credit.fill("8.42");
  await hit("#sub-save");
  stored.version++;
  await hit(confirm + " .btn-primary");
  await form.locator('[role="alert"]').waitFor();
  assert.match(await form.locator('[role="alert"]').innerText(), /grille a changé|catalogue changed/);
  assert.match(await amount.innerText(), /8[,.]23/);
  await cancel();
  await page.reload();
  await el("#sub-credits-pro").waitFor();
  assert.match(await amount.innerText(), /8[,.]23/, "fresh pricing supersedes stale account data");
  await open("pro", [oss]);
  await shot("choices");
  await toggle(qwen);
  await cancel();
  await open("pro", [oss]);
  await toggle(qwen);
  await hit("#sub-save");
  await hit(confirm + " .btn-quiet");
  await checkChoices([oss, qwen]);
  assert.deepEqual(writes, []);

  await commit([oss, qwen]);
  await open("pro", [oss, qwen]);
  await toggle(oss);
  await commit([qwen]);
  await open("pro", [qwen]);
  await toggle(qwen);
  await commit([]);
  await page.reload(); // Read back all cards from the saved version, independently of the optimistic UI.
  await el("#sub-models-pro:enabled").waitFor();
  for (const [id, selected] of [["free", []], ["essential", []], ["plus", [oss]], ["max", [oss, qwen]]]) {
    await open(id, selected);
    await cancel();
  }
  await open("pro", []);
  await toggle(oss);
  collateral = true;
  await hit("#sub-save");
  await hit(confirm + " .btn-primary");
  await form.locator('[role="alert"]').waitFor();
  assert.match(await form.locator('[role="alert"]').innerText(), /non confirmé|not confirmed/);
  await checkChoices([oss]);
  assert.equal(await el('#toast.show[data-kind="ok"]').count(), 0);
  assert.equal(writes.length, 4);
  assert.deepEqual(writes.at(-1), {version:stored.version, models:[oss]});
  await cancel();
  collateral = false;
  await open("pro", []);
  await toggle(oss);
  const stale = stored.version;
  stored.version++; // A concurrent save must not silently overwrite the choices in this dialog.
  await hit("#sub-save");
  await hit(confirm + " .btn-primary");
  await form.locator('[role="alert"]').waitFor();
  await checkChoices([oss]);
  assert.equal(writes.length, 5);
  assert.match(await form.locator('[role="alert"]').innerText(), /grille a changé|catalogue changed/);
  assert.deepEqual(writes.at(-1), {version:stale, models:[oss]});
  assert.equal(await el('#toast.show[data-kind="ok"]').count(), 0);
  await shot("conflict");
  await cancel();
  // An unknown image rate is not the same as a plan with no image service.
  imageRates = phone ? null : [];
  await page.reload();
  await page.evaluate(() => {
    const channel = new BroadcastChannel("bird.catalogue");
    window.notices = [];
    channel.onmessage = e => window.notices.push(e.data);
  });
  await el("#sub-models-pro:enabled").waitFor();
  await hit(premium+" summary");
  assert.match(await el(premium+" [data-amount=inference] dd").innerText(),/1[.,]37/);
  const warning = /tarifs des images indisponibles|image rates unavailable/i;
  assert.equal(warning.test(await el(premium).innerText()), phone);
  assert.equal(/texte seul|text only/i.test(await el(premium+" summary").innerText()), phone);
  assert.doesNotMatch(await el(".sub-card .sub-margin[data-plan=free]").textContent(), warning);
  assert.doesNotMatch(await el(premium).innerText(),/Texte et images|Text and images/);
  // Exactly one tariff changes. Reopen the already published price book and
  // edit only one public plan, keeping the model and all permissions intact.
  await el("#quick-model").selectOption(oss);
  await hit("#quick-rate");
  await el("#cloud-model-2-output_micros").fill("0.60");
  const targetedRate = structuredClone(stored);
  targetedRate.models[2].output_micros = 600000;
  await hit("#sub-save");
  await hit(confirm + " .btn-primary");
  await form.waitFor({state:"detached"});
  assert.deepEqual(budgets.at(-1), targetedRate);
  await el("#quick-plan").selectOption("essential");
  await hit("#quick-public");
  await el("#cloud-essential-price").fill("1.20");
  const targetedPlan = structuredClone(stored);
  targetedPlan.plans[1].price_cents = 120;
  await hit("#sub-save");
  await hit(confirm + " .btn-primary");
  await form.waitFor({state:"detached"});
  assert.deepEqual(budgets.at(-1), targetedPlan);
  assert.match(await el(".sub-card:has(#sub-edit-essential) .sub-price").innerText(),/1[.,]20/);
  assert.deepEqual(await page.evaluate(() => [...new Set(window.notices)]), ["changed"]);
  // A concurrent publication must neither close the dialog nor drop its draft.
  await page.reload();
  await el("#sub-models-pro:enabled").waitFor();
  await hit("#sub-edit-pro");
  await el("#sub-name").fill("Équipe de Lyon");
  stored.plans[3].price_cents = 2134;
  stored.version++;
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await page.waitForTimeout(200);
  assert.equal(await el("#sub-name").inputValue(), "Équipe de Lyon");
  await cancel();
  await el(".sub-card:has(#sub-edit-pro) .sub-price").filter({hasText:/21[,.]34/}).waitFor();
  await hit("#sub-edit-pro");
  assert.equal(await el("#sub-name").inputValue(), "Premium");
  assert.ok(await el("#sub-price").isDisabled());
  await cancel();
  assert.deepEqual(errors, []);
  await page.close();
  console.log("OK subscription model choices", lang, width, colorScheme);
}

(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM || undefined});
  try {
    for (const args of [["fr",1366,"light"], ["en",360,"dark"], ["fr",320,"dark"], ["en",1200,"light"]])
      await check(browser, ...args);
  } finally { await browser.close(); }
})().catch(err => {console.error(err); process.exitCode = 1;});
