// Local admin assets with a simulated, versioned pricing API. No external traffic or payment.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const root = path.resolve(__dirname, "../../birds/web");
const api = "/api/admin/birdcloud/pricing";

async function check(browser, lang, width, colorScheme) {
  const phone = width < 600;
  const page = await browser.newPage({ viewport: { width, height: phone ? 720 : 930 }, isMobile: phone, hasTouch: phone,
    locale: lang, colorScheme, serviceWorkers: "block" });
  page.setDefaultTimeout(5000);
  const plans = [
    { id: "free", price_cents: 0, credit_cents: 7, months: 1 },
    { id: "essential", price_cents: 100, credit_cents: 43, months: 12 },
    { id: "plus", price_cents: 500, credit_cents: 216, months: 1 },
    { id: "pro", price_cents: 1999, credit_cents: 1080, months: 1 },
    { id: "max", price_cents: 10000, credit_cents: 8000, months: 1 },
  ];
  let stored = { version: 1, published: false, topup_cents: 500,
    models: [
      { id:"bird35", label:"Bird Full", min_plan:"essential", enabled:true, input_micros:360000, output_micros:2160000,
        cost_input_micros:60000, cost_output_micros:360000 },
      { id:"gpt-oss-120b", label:"GPT-OSS 120B", min_plan:"plus", enabled:true, input_micros:540000, output_micros:3240000,
        cost_input_micros:37000, cost_output_micros:170000 },
      { id:"deepseek-v41-flash", label:"DeepSeek V4.1 Flash", min_plan:"pro", enabled:true, input_micros:900000, output_micros:3600000,
        cost_input_micros:150000, cost_output_micros:600000, cached_input_micros:18000, cost_cached_input_micros:3000 },
      { id:"bird-factory", label:"Bird Factory", min_plan:"free", enabled:true, input_micros:360000, output_micros:2160000,
        cost_input_micros:60000, cost_output_micros:360000, cached_input_micros:18000, cost_cached_input_micros:3000 },
    ], plans };
  const models = structuredClone(stored.models);
  const usage = {month:"2026-12", images:3, image_unknown:1, image_amount_micros:300000, amount_micros:301234, models:[
    {id:"bird35", measured:2, incomplete:1, prompt_tokens:123, completion_tokens:456, amount_micros:301234},
  ]};
  const writes = [], errors = [], accountWrites = [];
  let unavailable = true, mismatch = false;
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ lang })), lang);
  await page.route("**/*", route => {
    const req = route.request(), url = new URL(req.url()), file = url.pathname;
    if (url.origin !== "http://127.0.0.1") return route.abort();
    const send = json => route.fulfill({ json });
    if (file === "/admin") return route.fulfill({ path: path.join(root, "admin/index.html") });
    if (file.startsWith("/admin/assets/")) return route.fulfill({ path: path.join(root, "admin", path.basename(file)) });
    if (file === "/static/theme.js" || file.startsWith("/static/type/")) return route.fulfill({ path: path.join(root, file) });
    if (file === "/api/admin/session") return send({ signed_in: true });
    if (req.method() === "GET" && (file === "/api/admin/models" || file === "/api/admin/agent-systems"))
      return send({ models:[], shared:true });
    if (file === "/api/admin/overview") return send({ counts: { users: 1, active_7d: 1, active_today: 1, beta: 0 } });
    if (file !== api && req.method() !== "GET") {
      accountWrites.push(file);
      return route.abort();
    }
    if (file === "/api/admin/subscriptions") return send({ ok: true,
      catalogue_version:stored.published ? stored.version : null,
      catalogue_prices:stored.published ? Object.fromEntries(stored.plans.map(p => [p.id, p.price_cents])) : {},
      plans: [
      { id:"free", tier:"free", name:"Free", price_cents:0, status:"active", version:2, members:0, messages:50, agent:10 },
      { id:"legacy", tier:"free", name:"Essential", price_cents:100, status:"active", version:1, members:0, messages:20, agent:5 },
      { id:"plus", tier:"free", name:"Plus", price_cents:500, status:"archived", version:4, members:0, messages:200, agent:20 },
      { id:"pro", tier:"pro", name:"Business", price_cents:stored.published ? stored.plans[3].price_cents : 2500,
        status:"active", version:stored.published ? 8 : 7, members:1, messages:550, agent:70,
        access:{ studio:false, max_reflexion:"faucon", images:3 } },
    ], today: { active:1, messages:1, agent:0 }, daily: [] });
    if (file !== api) return route.abort();
    if (req.method() === "POST") {
      const body = req.postDataJSON();
      writes.push(body);
      assert.equal(req.headers()["x-bird-admin"], "1");
      if (body.version !== stored.version) return route.fulfill({ status:409, json:{ detail:{code:"conflict"} } });
      if (mismatch) return send({ ok:true, pricing:{...stored, ...body, models:body.models.slice(0,1), version:body.version + 1} });
      if (!unavailable) stored = { ...stored, ...body, version: body.version + 1 };
    }
    if (unavailable) return route.fulfill({ status:503, json:{ detail:{code:"unavailable"} } });
    return send({ ok:true, pricing:stored, ...(req.method()==="GET" ? {usage} : {}) });
  });
  const el = selector => page.locator(selector);
  const press = selector => phone ? el(selector).tap() : el(selector).press("Enter");
  const save = () => press("#sub-save");
  const confirm = () => press("dialog[open]:has(#dlg-confirm-title) .btn-primary");
  const closed = () => el(".sub-dialog").waitFor({ state:"detached" });
  const alert = el(".sub-dialog [role=alert]");
  const shot = async name => {
    await page.evaluate(() => document.fonts.ready);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1 &&
      [...document.querySelectorAll(".sub-root, .sub-cloud, dialog[open], dialog[open] form, .sub-fields")]
        .every(e => e.scrollWidth <= e.clientWidth + 1)), name);
    if (process.env.SHOTS && (!process.env.SHOTS_ONLY || name.startsWith(process.env.SHOTS_ONLY))) {
      if (phone) await page.waitForTimeout(250); // Allow Chromium's transient tap highlight to fade.
      await page.screenshot({path:path.join(process.env.SHOTS,name+"-"+lang+"-"+width+".png"),
        animations:"disabled", caret:"hide", fullPage:name === "compare" && phone});
    }
  };
  await page.goto("http://127.0.0.1/admin#subscriptions");
  await el("#cloud-pricing button").waitFor();
  assert.ok(await el("#sub-edit-pro").isVisible());
  assert.equal(await el("#cloud-edit").count(), 0);
  unavailable = false;
  await press("#cloud-pricing button");
  await el("#cloud-edit").waitFor();
  await shot("pricing");
  await press(".sub-cloud-usage summary");
  assert.match(await el(".sub-cloud-usage summary").innerText(),/0[,.]301234/);
  assert.match(await el(".sub-cloud-usage li").innerText(),/Bird35B · Inference Endpoint[\s\S]*123[\s\S]*456[\s\S]*0[,.]301234/);
  await el(".sub-cloud-usage").evaluate(e => e.scrollIntoView({block:"center"}));
  assert.match(await el(".sub-cloud-usage").innerText(),/Images and edits|Images et retouches/);
  assert.match(await el(".sub-cloud-usage").innerText(),/unpriced 1|tarif inconnu pour 1/);
  await shot("simulation");
  await press(".sub-cloud-usage summary");
  await press(".sub-cloud-offers summary");
  const matched = el(".sub-cloud-offers li .sub-status");
  assert.deepEqual(await matched.allTextContents(), lang === "fr"
    ? ["Même prix","Offre absente","Offre inactive","Écart de prix","Offre absente"]
    : ["Same price","Missing plan","Inactive plan","Price differs","Missing plan"]);
  if (phone) await page.evaluate(() => window.scrollTo(0, 0)); // Keep the sticky header at the top in full-page captures.
  else await el(".sub-cloud-offers").evaluate(e => e.scrollIntoView({block:"start"}));
  await shot("compare");
  await press("#cloud-offer-essential");
  assert.equal(await el("#sub-id").inputValue(), "essential");
  assert.equal(await el("#sub-price").inputValue(), "1");
  assert.equal(await el("#sub-status").inputValue(), "draft");
  for (const id of ["tier","messages","agent"]) {
    assert.equal(await el("#sub-"+id).inputValue(), "");
    assert.equal(await el("#sub-"+id).getAttribute("required"), "");
  }
  await shot("prepare");
  await press(".sub-dialog .btn-quiet");
  await closed();
  assert.ok(await el("#cloud-offer-essential").evaluate(e => document.activeElement === e));
  await press("#cloud-offer-plus");
  assert.equal(await el("#sub-status").inputValue(), "archived");
  await page.keyboard.press("Escape");
  await closed();
  await press("#cloud-offer-pro");
  assert.equal(await el("#sub-name").inputValue(), "Business");
  assert.equal(await el("#sub-price").inputValue(), lang === "fr" ? "19,99" : "19.99");
  assert.equal(await el("#sub-messages").inputValue(), "550");
  assert.equal(await el("#sub-agent").inputValue(), "70");
  assert.equal(await el("#sub-status").isDisabled(), true);
  assert.equal(await el("#sub-tier").isDisabled(), true);
  assert.equal(await el("#sub-reasoning").inputValue(), "faucon");
  assert.equal(await el("#sub-images").inputValue(), "3");
  assert.equal(await el("#sub-allow-studio").isChecked(), false);
  await shot("suggest");
  await el("#sub-messages").fill("580");
  await save();
  await el("#dlg-confirm-title").waitFor();
  assert.match(await el("#dlg-confirm-body").innerText(), /580/);
  await page.keyboard.press("Escape");
  await el("#dlg-confirm-title").waitFor({state:"detached"});
  assert.equal(await el("#sub-messages").inputValue(), "580");
  await page.keyboard.press("Escape");
  await closed();
  await press("#sub-edit-pro");
  assert.equal(await el("#sub-price").inputValue(), "25");
  assert.ok(await el("#sub-price").isEnabled());
  assert.equal(await el("#sub-messages").inputValue(), "550");
  await page.keyboard.press("Escape");
  await closed();
  assert.deepEqual(accountWrites, []);
  assert.equal(writes.length, 0);
  await press("#cloud-edit");
  assert.equal(await el("#cloud-model-0-input_micros").inputValue(), lang === "fr" ? "0,36" : "0.36");
  assert.ok(await el("#cloud-model-0-enabled").isDisabled());
  assert.ok(await el("#cloud-model-0-id").isDisabled());
  assert.ok(await el("#cloud-model-0-label").isHidden());
  const summaryText = (await el(".sub-cloud-model > summary").allInnerTexts()).join(" ");
  assert.match(summaryText, /Bird35B · Inference Endpoint/);
  assert.match(summaryText, /Bird35B · Hugging Face/);
  assert.doesNotMatch(summaryText, /Bird Full|Bird Factory/);
  assert.ok(await el("#cloud-model-1-id").isDisabled());
  assert.match(await el(".sub-cloud-model:first-child output").innerText(), /0[.,]90/);
  assert.doesNotMatch(await el(".sub-dialog").innerText(),/reserve|réserve|900 comptes|card fees|publication bloquée|publishing is blocked/i);
  assert.match(summaryText, /83[.,]33\s*%.*83[.,]33\s*%/s);
  await el("#cloud-model-0-cost_output_micros").fill("0,15");
  await el("#cloud-model-0-output_micros").fill("0,50");
  const demo = el(".sub-cloud-model:first-child");
  assert.match(await demo.locator(":scope > summary").innerText(), /83[.,]33\s*%.*70\s*%/s);
  assert.match(await demo.locator("output").innerText(), /0[.,]485/);
  assert.match(await demo.locator(".sub-unit-rates").innerText(), /0[.,]0975.*0[.,]485.*79[.,]9/s);
  await shot("example");
  await el("#cloud-model-0-cost_output_micros").fill("0,36");
  await el("#cloud-model-0-output_micros").fill("0,90");
  assert.match(await el("#cloud-model-0-output_micros-net").innerText(),/0[,.]9.*60\s*%/s);
  await shot("approved");
  await el("#cloud-model-0-cost_output_micros").fill("0.36");
  await el("#cloud-model-0-output_micros").fill("2.16");
  assert.equal(await el("#cloud-model-0-min_plan").inputValue(), "essential");
  assert.equal(await el("#cloud-model-3-min_plan").inputValue(), "free");
  assert.ok(await el("#cloud-model-3-enabled").isEnabled());
  assert.deepEqual(await el("#cloud-model-0-min_plan option").evaluateAll(options=>options.map(o=>o.value)),
    ["free","essential","plus","pro","max"]);
  await shot("rates");
  await press(".sub-cloud-model:nth-child(3) > summary");
  const cached = el("#cloud-model-2-cached_input_micros"), cacheCost = el("#cloud-model-2-cost_cached_input_micros");
  assert.equal(await cached.inputValue(), lang === "fr" ? "0,018" : "0.018");
  assert.equal(await cacheCost.inputValue(), lang === "fr" ? "0,003" : "0.003");
  await el(".sub-cloud-model:nth-child(3)").evaluate(e=>e.scrollIntoView({block:"start"}));
  await shot("cached");
  const calculator = ".sub-cloud-model:nth-child(3) .sub-cloud-calc";
  const suggestion = el(calculator + " [role=status]");
  const target = el("#cloud-model-2-target"), apply = "#cloud-model-2-apply";
  await press(calculator+" summary");
  assert.equal(await target.inputValue(),"40");
  assert.match(await suggestion.innerText(),/0[,.]25.*1.*0[,.]005/);
  assert.match(await el(calculator).innerText(),/0[,.]36.*0[,.]60/);
  await target.fill("59.99");
  assert.doesNotMatch(await el(calculator).innerText(),/0[,.]36.*0[,.]60/);
  assert.ok(await el(apply).isEnabled());
  await target.fill("100");
  assert.ok(await el(apply).isDisabled());
  await target.fill("65,50");
  const old = await suggestion.innerText();
  await el("#cloud-topup").fill("1");
  assert.equal(await suggestion.innerText(),old);
  await el("#cloud-topup").fill("5");
  await cacheCost.fill("0.3");
  assert.ok(await el(apply).isDisabled());
  await cacheCost.fill("0.003");
  await target.press("Enter");
  assert.match(await suggestion.innerText(),/0[.,]434783.*1[.,]739131.*0[.,]008696/);
  assert.equal(await cached.inputValue(), lang === "fr" ? "0,018" : "0.018");
  assert.equal(writes.length,0);
  await el(calculator).evaluate(e=>e.scrollIntoView({block:"center"}));
  await shot("calculator");
  await press(apply);
  assert.ok(await el(apply).isDisabled());
  assert.ok(await suggestion.evaluate(e=>document.activeElement === e));
  for (const [k,v] of Object.entries({input_micros:"0.434783", output_micros:"1.739131", cached_input_micros:"0.008696"}))
    assert.equal((await el("#cloud-model-2-"+k).inputValue()).replace(",","."),v);
  assert.equal(await cacheCost.inputValue(),"0.003");
  assert.equal((await el("#cloud-model-0-input_micros").inputValue()).replace(",","."),"0.36");
  assert.equal(writes.length,0);
  await page.keyboard.press("Escape");
  await closed();
  await press("#cloud-edit");
  await press(".sub-cloud-model:nth-child(3) > summary");
  assert.equal(await cached.inputValue(), lang === "fr" ? "0,018" : "0.018");
  await cacheCost.fill("");
  await save();
  assert.ok(await el(".sub-cloud-model:nth-child(3) .sub-cloud-cache .error").isVisible());
  assert.equal(writes.length,0);
  await cacheCost.fill("0.003");
  await cached.fill("0.91");
  await save();
  assert.equal(writes.length,0);
  await cached.fill("0,001");
  await el("#cloud-publish").check();
  await save();
  await el("#dlg-confirm-title").waitFor();
  await page.keyboard.press("Escape");
  assert.equal(writes.length,0);
  await el("#cloud-publish").uncheck();
  await cached.fill("0.018");
  await press(".sub-cloud-model:nth-child(2) > summary");
  await el("#cloud-model-1-cost_input_micros").fill("0.3");
  await el("#cloud-model-1-enabled").uncheck();
  await el("#cloud-model-1-enabled").check();
  await el("#cloud-model-1-cost_input_micros").fill("0.037");
  await press("#cloud-add");
  await press(".sub-cloud-model:last-child .sub-cloud-calc summary");
  assert.ok(await el("#cloud-model-4-apply").isDisabled());
  await el("#cloud-model-4-cost_input_micros").fill("0.06");
  await el("#cloud-model-4-cost_output_micros").fill("100000");
  assert.ok(await el("#cloud-model-4-apply").isDisabled());
  await el("#cloud-model-4-cost_output_micros").fill("0,36");
  await press("#cloud-model-4-apply");
  assert.equal((await el("#cloud-model-4-input_micros").inputValue()).replace(",","."),"0.1");
  assert.equal((await el("#cloud-model-4-output_micros").inputValue()).replace(",","."),"0.6");
  assert.equal(await el("#cloud-model-4-cached_input_micros").inputValue(),"");
  assert.equal(writes.length,0);
  await press(".sub-cloud-model:last-child .btn-quiet");
  assert.equal(await el(".sub-cloud-model").count(), 4);
  await el("#cloud-model-0-input_micros").fill("0.0000001");
  await save();
  assert.ok(await alert.isVisible());
  await el("#cloud-model-0-input_micros").fill("0,123456");
  await el("#cloud-topup").fill("0.009");
  await save();
  assert.equal(writes.length,0);
  await el("#cloud-topup").fill("4,50");
  assert.match(await el(".sub-cloud-model:first-child output").innerText(), /0[.,]663456/);
  await el("#cloud-publish").check();
  await save();
  assert.equal(writes.length,0);
  await el("#dlg-confirm-title").waitFor();
  await shot("low-margin-confirm");
  await page.keyboard.press("Escape");
  await el("#cloud-topup").fill("1");
  await el("#cloud-topup").fill("4,50");
  await el("#cloud-publish").uncheck();
  unavailable = true;
  await save();
  await el("#sub-save:enabled").waitFor();
  assert.equal(await el("#cloud-model-0-input_micros").inputValue(), "0,123456");
  assert.ok(await alert.isVisible());
  unavailable = false;
  await save();
  await closed();
  assert.deepEqual(writes.at(-1), {version:1, published:false, models:[{...models[0],input_micros:123456},...models.slice(1)], plans, topup_cents:450});
  assert.ok(await el("#cloud-edit").evaluate(e => document.activeElement === e));
  assert.equal(await el("#cloud-pricing .error").count(),0);
  await press("#cloud-edit");
  await el("#cloud-model-0-input_micros").fill("0,403456");
  await el("#cloud-topup").fill("5.00");
  await press(".sub-cloud-plans > summary");
  const premium = ".sub-cloud-plans .sub-margin[data-plan=pro]";
  await press(premium+" summary");
  await el("#cloud-pro-price").fill("12");
  assert.equal(await el("#cloud-free-allowance-target").count(), 0);
  await press(".sub-cloud-calc:has(#cloud-pro-allowance-target) summary");
  const allowanceTarget = el("#cloud-pro-allowance-target");
  assert.equal(await allowanceTarget.inputValue(), "40");
  await press("#cloud-pro-allowance-apply");
  assert.equal(await el("#cloud-pro-credits").inputValue(), "6");
  assert.equal(await el("#cloud-pro-price").inputValue(), "12");
  assert.match(await el(premium+" [data-amount=allowance-margin]").innerText(),/40\s*%/);
  await allowanceTarget.fill("100");
  assert.ok(await el("#cloud-pro-allowance-apply").isDisabled());
  await allowanceTarget.fill("25");
  await press("#cloud-pro-allowance-apply");
  assert.equal((await el("#cloud-pro-credits").inputValue()).replace(",","."), "7.5");
  await el("#cloud-pro-credits").fill("10.8");
  await el("#cloud-pro-price").fill("17.90");
  const income = el(premium+" [data-amount=net]");
  assert.match(await income.innerText(),/14[.,]92/);
  await el("#cloud-pro-price").fill("19.99");
  assert.match(await income.innerText(),/16[.,]66/);
  await press(premium+" summary");
  assert.ok(await el("#cloud-free-price").isDisabled());
  assert.equal(await el("#cloud-max-price").inputValue(), "100");
  assert.equal(await el("#cloud-max-credits").inputValue(), "80");
  await el("#cloud-max-credits").fill("100");
  await el("#cloud-max-credits").fill("80");
  await el("#cloud-max-credits").evaluate(e=>e.scrollIntoView({block:"center"}));
  await shot("max");
  await el("#cloud-essential-price").fill("1.29");
  assert.match(await el(".sub-cloud-plans output").innerText(), /15[.,]48/);
  await el("#cloud-plus-credits").fill("1.001");
  await save();
  assert.equal(writes.length, 2);
  assert.ok(await alert.isVisible());
  await el("#cloud-plus-credits").fill("10000");
  await el("#cloud-publish").check();
  await save();
  assert.equal(writes.length, 2);
  await el("#dlg-confirm-title").waitFor();
  await page.keyboard.press("Escape");
  await el("#cloud-plus-credits").fill("2.35");
  await el("#cloud-essential-price").scrollIntoViewIfNeeded();
  await shot("bundles");
  await save();
  await el("#dlg-confirm-title").waitFor();
  assert.match(await el("#dlg-confirm-body").innerText(), /2[,.]35/);
  assert.match(await el("#dlg-confirm-body").innerText(), /0[,.]018/);
  await shot("publish");
  await page.keyboard.press("Escape");
  assert.equal(writes.length,2);
  assert.equal(await el("#cloud-plus-credits").inputValue(), "2.35");
  // A concurrent edit changes an untouched price and allowance. Keep both when merging.
  stored.version++;
  stored.plans[3].credit_cents = 1100;
  stored.models[0].output_micros = 2111111;
  await save();
  await confirm();
  await el(".sub-cloud-review button").waitFor();
  assert.ok(await el("#sub-save").isDisabled());
  unavailable = true;
  await press(".sub-cloud-review button");
  await el(".sub-dialog[aria-busy=false]").waitFor();
  assert.ok(await el("#sub-save").isDisabled());
  unavailable = false;
  await press(".sub-cloud-review button");
  await el(".sub-cloud-review strong").waitFor();
  assert.equal(await el("#cloud-essential-price").inputValue(), "1.29");
  assert.equal(await el("#cloud-plus-credits").inputValue(), "2.35");
  assert.equal(await el("#cloud-pro-credits").inputValue(), "11");
  await shot("review");
  await save();
  await confirm();
  await closed();
  assert.deepEqual(writes.at(-1), { version:3, published:true, models:[{...models[0],input_micros:403456,output_micros:2111111},...models.slice(1)], topup_cents:500,
    plans:plans.map(plan => ({ ...plan, ...(plan.id==="plus" ? { credit_cents:235 } : plan.id==="essential" ? { price_cents:129 }
      : plan.id==="pro" ? {credit_cents:1100} : {}) })) });
  assert.ok(await el("#cloud-pricing .active").isVisible());
  assert.equal(await el("#cloud-pricing .error").count(),0);
  assert.ok(await el(".sub-cloud-compare[open]").isVisible());
  const pro = el(".sub-card:has(#sub-edit-pro) .sub-price");
  assert.match(await pro.innerText(), /19[,.]99/);
  await press("#sub-edit-pro");
  assert.ok(await el("#sub-price").isDisabled());
  await press("#sub-price-link");
  await el("#cloud-pro-price").waitFor();
  await page.keyboard.press("Escape");
  await closed();
  await press("#sub-edit-legacy");
  assert.ok(await el("#sub-price").isEnabled());
  await page.keyboard.press("Escape");
  await closed();
  await press("#cloud-offer-essential");
  assert.equal(await el("#sub-price").inputValue(), lang === "fr" ? "1,29" : "1.29");
  await el("#sub-price").fill("10");
  await el("#sub-status").selectOption("active");
  assert.ok(await el("#sub-price").isDisabled());
  assert.equal(await el("#sub-price").inputValue(), lang === "fr" ? "1,29" : "1.29");
  await el("#sub-status").selectOption("draft");
  assert.equal(await el("#sub-price").inputValue(), "10");
  await page.keyboard.press("Escape");
  await closed();
  assert.deepEqual(accountWrites, []);
  await press("#cloud-edit");
  await el("#cloud-model-0-input_micros").fill("0.07");
  await el("#cloud-publish").uncheck();
  mismatch = true;
  await save();
  await confirm();
  await alert.waitFor();
  assert.equal(await el("#cloud-publish").isChecked(), false);
  mismatch = false;
  await save();
  await confirm();
  await closed();
  assert.deepEqual(writes.at(-1).plans, stored.plans);
  assert.ok(await el("#cloud-pricing .draft").isVisible());
  // The models tab opens this same editor. No account or provider changes on navigation.
  await press("#tab-models");
  await el("#manage-cloud-models").waitFor();
  assert.equal(await el("#manage-image-models").count(),0);
  assert.ok(await el("#model-add").isVisible());
  await el("#manage-cloud-models").evaluate(e=>e.scrollIntoView({block:"center"}));
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth));
  await shot("new-model-entry");
  await press("#manage-cloud-models");
  await el("#cloud-add").waitFor();
  assert.equal(new URL(page.url()).hash,"#subscriptions");
  assert.equal(await el(".sub-dialog[open]").count(), 1);
  await shot("new-model-editor");
  await press(".sub-cloud-model:nth-child(2) > summary");
  await el("#cloud-model-1-enabled").uncheck();
  await press("#cloud-add");
  for (const [k,v] of Object.entries({ id:"bird35", label:"Bird Test", input_micros:"1.2", output_micros:"4.8",
      cost_input_micros:"0,1", cost_output_micros:"0,3" })) await el("#cloud-model-4-"+k).fill(v);
  const before = writes.length;
  await save();
  assert.ok(await alert.isVisible());
  assert.equal(writes.length,before);
  await el("#cloud-model-4-id").fill("bird-lab");
  await save();
  assert.match(await alert.innerText(),/ext-/);
  await el("#cloud-model-4-id").fill("ext-bird-lab");
  await el("#cloud-model-4-label").fill("bird full");
  await save();
  assert.equal(writes.length,before);
  assert.ok(await alert.isVisible());
  await el("#cloud-model-4-label").fill("Bird35B preview");
  await save();
  assert.match(await alert.innerText(), /réservé|reserved/i);
  await el("#cloud-model-4-label").fill("Bird Test");
  const ext = k => el("#cloud-model-4-" + k);
  assert.equal(await ext("provider").inputValue(), "");
  assert.equal(await ext("enabled").isChecked(), false);
  assert.equal(await ext("vision").isChecked(), false);
  assert.equal(await el(".sub-cloud-model:last-child .sub-cloud-access input:checked").count(),0);
  await save();
  assert.match(await alert.innerText(),/fournisseur|provider/i);
  await ext("provider").selectOption("hf");
  assert.match(await el(".sub-cloud-model:last-child .sub-external").innerText(),/BIRD_CATALOGUE_HF_TOKEN/);
  await ext("remote_model").fill("https://example.invalid");
  await save();
  assert.match(await alert.innerText(),/org\//);
  await ext("remote_model").fill("example/Model-10:fastest");
  await save();
  assert.match(await alert.innerText(),/org\//);
  await ext("remote_model").fill("example/Model-10:provider");
  await ext("context").fill("8191");
  await save();
  assert.match(await alert.innerText(),/8[ ,]192/);
  await ext("context").fill("32768");
  await save();
  assert.match(await alert.innerText(),/forfait|plan/i);
  assert.equal(writes.length,before);
  await ext("vision").check();
  await ext("plan-plus").check();
  await ext("plan-max").check();
  await el("#cloud-model-4-enabled").check();
  await el(".sub-cloud-model:last-child").evaluate(e=>e.scrollIntoView({block:"start"}));
  await shot("new-model");
  // Another admin adds a rate with the same ID. Preserve both changes and
  // require explicit resolution, instead of replacing their saved model.
  const concurrent = {...models[1], id:"ext-bird-lab", label:"Lab", enabled:false, provider:"ovh",
    remote_model:"Modele-123", plan_ids:["plus","max"], context:8192, vision:false};
  stored.models.push(concurrent);
  stored.version++;
  await save();
  await press(".sub-cloud-review button");
  await el(".sub-cloud-review strong").waitFor();
  assert.equal(await el("#cloud-model-4-label").inputValue(), "Bird Test");
  assert.equal(await el("#cloud-model-5-label").inputValue(), "Lab");
  assert.ok(await el("#cloud-model-5-id").isDisabled());
  await save();
  assert.ok(await alert.isVisible());
  assert.equal(writes.length,before + 1);
  await el("#cloud-model-4-id").fill("ext-bird-lab-2");
  await save();
  await confirm();
  await closed();
  assert.deepEqual(writes.at(-1).models.slice(1), [{...models[1],enabled:false},models[2],models[3],
    {id:"ext-bird-lab-2",label:"Bird Test",enabled:true,min_plan:"plus",input_micros:1200000,output_micros:4800000,
      cost_input_micros:100000,cost_output_micros:300000,provider:"hf",remote_model:"example/Model-10:provider",
      context:32768,vision:true,plan_ids:["plus","max"]},concurrent]);
  const saved = structuredClone(stored.models[4]);
  await press("#cloud-edit");
  await press(".sub-cloud-model:nth-child(5) > summary");
  assert.ok(await ext("id").isDisabled());
  assert.equal(await ext("remote_model").inputValue(), saved.remote_model);
  assert.ok(await ext("vision").isChecked());
  assert.equal(await ext("plan-pro").isChecked(),false);
  await ext("provider").selectOption("ovh");
  assert.match(await el(".sub-cloud-model:nth-child(5) .sub-external").innerText(),/BIRD_CATALOGUE_OVH_TOKEN/);
  await save();
  assert.match(await alert.innerText(),/OVHcloud/);
  await ext("remote_model").fill("Modele-1234");
  await ext("vision").uncheck();
  await ext("plan-plus").uncheck();
  await ext("plan-essential").check();
  await el(".sub-cloud-model:nth-child(5) .sub-external").evaluate(e=>e.scrollIntoView({block:"start"}));
  await shot("new-model-ovh");
  await press(".sub-cloud-model:nth-child(2) > summary");
  await el("#cloud-model-1-plan-pro").uncheck();
  await save();
  await closed();
  assert.deepEqual(stored.models[1].plan_ids, ["plus","max"]);
  assert.deepEqual(stored.models[4], {...saved, provider:"ovh", remote_model:"Modele-1234", vision:false,
    min_plan:"essential", plan_ids:["essential","max"]});
  // Clearing both overrides returns to the ordinary input rate, without nulls or zero prices.
  await press("#cloud-edit");
  await press(".sub-cloud-model:nth-child(3) > summary");
  await cached.fill("");
  await cacheCost.fill("");
  await save();
  await closed();
  assert.equal("cached_input_micros" in writes.at(-1).models[2],false);
  assert.equal("cost_cached_input_micros" in writes.at(-1).models[2],false);
  assert.ok(await el(".sub-cloud-usage").isVisible());
  assert.deepEqual(accountWrites, []);
  assert.deepEqual(errors,[]);
  console.log("OK BirdCloud",width,lang,colorScheme);
  await page.close();
}

(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM || undefined});
  try {
    for (const args of [["fr",1366,"light"],["en",360,"dark"],["fr",320,"light"],["en",1200,"dark"]])
      await check(browser,...args);
  } finally { await browser.close(); }
})().catch(err=>{console.error(err); process.exitCode=1;});
