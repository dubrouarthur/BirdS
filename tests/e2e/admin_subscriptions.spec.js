// Self-contained admin workflow. No external traffic or database is allowed.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const root = path.resolve(__dirname, "../../birds/web");
const defaults = {max_reflexion:"albatros",chat:true,agent:true,files:true,studio:true,office:true,connectors:true,images:null,sandbox:null,sandbox_limit:null};

async function check(browser, lang, width) {
  const phone = width < 600;
  const page = await browser.newPage({ viewport: { width, height: phone ? 768 : 960 }, isMobile: phone, hasTouch: phone,
    locale: lang, colorScheme: lang === "en" ? "dark" : "light", serviceWorkers: "block" });
  page.setDefaultTimeout(15000);
  const plans = ["free", "pro"].map((id,i) => ({
    id, tier:id, name:i ? "Premium" : "Free", price_cents:i ? 1999 : 0, status:"active", version:i+1,
    members:i ? 5 : 213, messages:i ? 1000 : 100, agent:i ? 100 : 10,
  }));
  plans.unshift({id:"anon",tier:"anon",name:"Non connecté",status:"active",version:1,members:0,price_cents:0,messages:2,agent:2});
  plans[2].access = {...defaults};
  const daily = Array.from({length:30}, (_,i) => ({
    day:"2026-11-" + String(i+1).padStart(2, "0"), messages: 200 + i*10 + i*47%100, agent: 40 + i*31%100, active: 12 + i,
  }));
  const user = { id:"ada", email:"ada@example.org", tier:"free", plan_id:"free", created_at:"2026-10-12", today_m:11, today_a:2 };
  const writes = [], errors = [];
  let conflict = true, available = true, breakdown, monthlyPolicy;
  const monthly = {month:"2026-12",plan_id:"free",included_micros:70000,amount_micros:825,remaining_micros:69175,incomplete:false};
  const items = {images:2, image_unknown:0, image_amount_micros:125, models:[
    {id:"bird-factory",measured:2,incomplete:0,prompt_tokens:123,completion_tokens:56,amount_micros:824},
    {id:"gpt-oss-120b",measured:1,incomplete:0,prompt_tokens:1,completion_tokens:1,amount_micros:1},
  ]};
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ lang })), lang);
  await page.route("**/*", route => {
    const req = route.request(), url = new URL(req.url()), file = url.pathname;
    if (url.origin !== "http://127.0.0.1") return route.abort();
    const send = json => route.fulfill({ json });
    if (file === "/admin") return route.fulfill({ path: path.join(root, "admin/index.html") });
    if (file.startsWith("/admin/assets/")) return route.fulfill({ path: path.join(root, "admin", path.basename(file)) });
    if (file === "/static/theme.js" || file.startsWith("/static/type/")) return route.fulfill({ path: path.join(root, file) });
    if (file === "/api/admin/session") return send({signed_in:true});
    if (file === "/api/admin/overview") return send({counts:{users:218,active_7d:73,active_today:41,beta:22}});
    if (file === "/api/admin/users") return send({subscriptions:available,rows:[user],total:1,page:1});
    if (file === "/api/admin/users/ada/usage") return send({ok:true,plan:{...plans.find(p=>p.id === user.plan_id),credit_cents:undefined},
      credits:breakdown, daily:daily.map(d=>({...d,messages:11,agent:2}))});
    if (file === "/api/admin/subscriptions" && req.method() === "GET") return send({
      ok:true,plans,today:daily.at(-1),daily,suggestions:[],monthly_policy:monthlyPolicy,
    });
    if (req.method() === "POST") {
      const body = req.postDataJSON();
      assert.equal(req.headers()["x-bird-admin"], "1");
      writes.push({file,body});
      if (file === "/api/admin/users/ada/subscription") {
        user.plan_id = body.plan_id;
        return send({ok:true,plan:plans.find(p=>p.id===body.plan_id)});
      }
      if (file === "/api/admin/subscriptions") {
        if (conflict) return route.fulfill({status:409,json:{detail:{code:"conflict"}}});
        const plan = plans.find(p=>p.id===body.id) || {members:0};
        if (!plan.id) plans.push(plan);
        Object.assign(plan,body,{version:body.version+1});
        return send({ok:true,plan});
      }
    }
    return route.abort();
  });
  const el = selector => page.locator(selector);
  const press = selector => phone ? el(selector).tap() : el(selector).press("Enter");
  const ready = selector => el("#panel:not([aria-busy]) " + selector).waitFor();
  const shot = async name => {
    await page.evaluate(()=>document.fonts.ready);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth+1 &&
      [...document.querySelectorAll(".sub-root, .sub-dialog[open], .sub-dialog form, .sub-header, .sub-card, .sub-fields")]
        .every(e=>e.scrollWidth<=e.clientWidth+1)), name);
    if (name === "credits-plans") await el(".sub-allowance").first().evaluate(e => e.scrollIntoView({block:"center"}));
    if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,name+"-"+lang+"-"+width+".png"),
      animations:"disabled",fullPage:name==="catalogue",caret:"hide"});
  };
  await page.goto("http://127.0.0.1/admin");
  await ready("#sub-user-ada");
  await shot("accounts");

  // Signed-in usage is shown independently of daily quotas. No edits while inspecting usage.
  const numbers = selector => el(selector).innerText().then(s => s.replace(/,/g, ".").replace(/\s/g,""));
  async function showCredits(c, detail) {
    user.credits = c;
    breakdown = detail;
    await page.reload();
    await ready("#sub-user-ada");
    assert.doesNotMatch(await el("#panel tbody").innerText(),/11 msg/);
  }
  async function closeUsage() {
    await page.keyboard.press("Escape");
    await el(".sub-dialog").waitFor({state:"detached"});
    assert.ok(await el("#sub-user-ada").evaluate(el=>el===document.activeElement));
    assert.equal(writes.length,0);
  }
  plans[1].credit_cents = 7;
  plans[2].credit_cents = 1080;
  plans[2].access.images = 7; // A positive legacy cap grants permission under monthly billing.
  await showCredits(monthly, {...monthly,...items});
  assert.match(await numbers(".cell-credits strong"),/1\.17%/);
  assert.match(await numbers(".cell-credits .credit-balance"),/0\.07/);
  assert.equal(await el(".cell-credits progress").getAttribute("max"), "70000");
  assert.equal(await el(".cell-credits progress").getAttribute("value"), "825");
  assert.match((await el(".cell-credits progress").getAttribute("aria-valuetext")).replace(/,/g, "."), /0\.000825/);
  assert.ok(await el(".cell-credits").isVisible());
  await shot("credits-accounts");
  await press("#sub-user-ada");
  await el(".credit-detail").waitFor();
  assert.match(await numbers(".sub-dialog .credit-summary strong"),/0\.000825(sur|of)0\.07/);
  assert.match(await numbers(".sub-dialog .credit-balance"),/0\.069175/);
  assert.match(await el(".credit-summary h3").innerText(),/2026/);
  assert.match(await el(".credit-detail li").first().innerText(), /Bird35B · Hugging Face/);
  assert.match(await numbers(".credit-detail li:last-child"),/0\.000001/);
  assert.match(await numbers(".credit-images"),/0\.000125/);
  assert.match(await el(".credit-images").innerText(),/BirdImage v1/);
  assert.equal(await el(".sub-dialog .credit-partial").count(),0);
  assert.ok(await el(".sub-dialog .sub-trend").isHidden());
  assert.doesNotMatch(await el(".sub-dialog .sub-selected").innerText(), /Messages par jour|Daily messages/);
  assert.match(await numbers(".sub-dialog .sub-selected"), /0\.07/);
  await shot("credits-usage");
  await press(".sub-dialog .sub-daily > summary");
  assert.ok(await el(".sub-dialog .sub-trend").isVisible());
  assert.equal(await el(".sub-dialog .sub-daily .sub-quotas").count(), 0);
  await press(".sub-dialog .sub-daily > summary");
  await el("#sub-assignment").selectOption("pro");
  assert.match(await numbers(".sub-dialog .sub-selected"), /10\.8/);
  assert.ok(await el(".sub-dialog .sub-selected").evaluate(recap =>
    recap.getBoundingClientRect().bottom <= recap.closest("form").querySelector(".dialog-actions").getBoundingClientRect().top));
  await press("#sub-save");
  await el("#dlg-confirm-title").waitFor();
  assert.match(await numbers("dialog[open]:has(#dlg-confirm-title)"),/10\.8/);
  const dailyCaps = /limites de secours|fallback limits|limites quotidiennes|daily limits|messages par jour|daily messages|dont missions agent|of which agent tasks|images par jour|daily images/i;
  assert.doesNotMatch(await el("#dlg-confirm-body").textContent(), dailyCaps);
  assert.match(await el("#dlg-confirm-body").textContent(), /BirdImage v1 autorisé|BirdImage v1 allowed/);
  await page.keyboard.press("Escape");
  await el("#dlg-confirm-title").waitFor({state:"hidden"});
  await closeUsage();
  const partial = {...monthly,incomplete:true};
  await showCredits(partial,{...partial,...items,image_unknown:1,models:[{...items.models[0],amount_micros:825,incomplete:1}]});
  assert.ok(await el(".cell-credits .credit-partial").isVisible());
  await press("#sub-user-ada");
  await el(".sub-dialog .credit-partial").waitFor();
  assert.match(await el(".credit-images").innerText(),lang==="fr" ? /inconnu/ : /Unknown/);
  await shot("credits-partial");
  await closeUsage();
  const over = {...monthly, amount_micros:70001, remaining_micros:0};
  await showCredits(over, {...over,...items,models:[{...items.models[0],amount_micros:70001}]});
  assert.match(await numbers(".cell-credits strong"),/100%/);
  assert.equal(await el(".cell-credits progress").getAttribute("value"), "70000");
  await press("#sub-user-ada");
  await el(".sub-dialog .credit-partial").waitFor();
  assert.match(await el(".sub-dialog .credit-partial").innerText(),lang==="fr" ? /dépassée/ : /exceeded/);
  assert.match(await numbers(".sub-dialog .credit-summary strong"),/0\.070001(sur|of)0\.07/);
  await closeUsage();
  await showCredits({...monthly, remaining_micros:0}, null);
  assert.ok(await el(".cell-credits .credit-missing").isVisible());
  // With a catalogue in credits, an incomplete response must not restore a daily allowance.
  await showCredits(undefined, undefined);
  assert.ok(await el(".cell-credits .credit-missing").isVisible());
  await press("#sub-user-ada");
  await el(".sub-dialog .credit-missing").waitFor();
  assert.ok(await el(".sub-dialog .sub-trend").isHidden());
  await closeUsage();
  const unexpected = {...monthly, plan_id:"pro"};
  await showCredits(unexpected, {...unexpected,...items});
  assert.ok(await el(".cell-credits .credit-missing").isVisible());
  await press("#sub-user-ada");
  await el(".sub-dialog .credit-missing").waitFor();
  assert.doesNotMatch(await numbers(".sub-dialog .sub-selected"), /0\.07|10\.8/);
  await closeUsage();
  await showCredits(null, null);
  assert.ok(await el(".cell-credits .credit-missing").isVisible());
  await press("#sub-user-ada");
  await el(".sub-dialog .credit-missing").waitFor();
  assert.equal(await el(".sub-dialog .credit-summary,.credit-detail").count(),0);
  assert.ok(await el(".sub-dialog .sub-trend").isHidden());
  await closeUsage();
  await press("#manage-plans");
  await ready("#sub-create");
  assert.deepEqual((await el(".sub-allowance").allInnerTexts()).map(s=>s.replace(/[^0-9.,]/g,"").replace(",",".")),["0.07","10.8"]);
  assert.ok(await el(".sub-trend").isHidden());
  assert.equal(await el(".sub-card .sub-quotas,.sub-card .sub-daily").count(),0);
  assert.match(await el(".sub-card").first().innerText(), lang === "fr" ? /0,02 crédit par jour/ : /0\.02 credit a day/);
  await shot("credits-plans");
  const sandbox = el("#sub-sandbox");
  const capacity = el("#sub-sandbox-limit");
  const perAccount = n => " · " + n + (lang === "fr" ? " par compte" : " per account");
  const inherited = n => (lang === "fr" ? "Par défaut" : "Default") + " · " + n;
  const shared = lang === "fr" ? "Atelier partagé" : "Shared workspace";
  const dedicated = lang === "fr" ? "Sandbox dédiée" : "Dedicated sandbox";
  assert.deepEqual(await el(".sub-workspace").allTextContents(), [shared,shared,dedicated+" · auto"+perAccount(4)]);
  await press("#sub-edit-anon");
  assert.ok(await sandbox.isDisabled());
  assert.ok(await capacity.isHidden());
  assert.equal(await sandbox.inputValue(),"shared");
  // the visitor's day is edited in credits, never as a number of messages
  assert.equal(await el("#sub-credits").inputValue(), lang === "fr" ? "0,02" : "0.02");
  assert.equal(await el("#sub-messages").count(), 0);
  assert.doesNotMatch(await el(".sub-dialog").innerText(), /[Mm]essage/);
  assert.equal(await el("#sub-images,#sub-allow-images").count(), 0);
  await page.keyboard.press("Escape");
  await el(".sub-dialog").waitFor({state:"detached"});
  await press("#sub-edit-pro");
  assert.equal(await sandbox.inputValue(),"auto");
  assert.ok(await capacity.isVisible());
  assert.equal(await capacity.inputValue(), "");
  assert.deepEqual(await capacity.locator("option").allTextContents(), [inherited(4),..."123456789","10"]);
  await capacity.selectOption("1");
  await capacity.evaluate(e => e.scrollIntoView({block:"center"}));
  await shot("sandbox-limit");
  await sandbox.selectOption("shared");
  assert.ok(await capacity.isHidden());
  assert.ok(await capacity.isDisabled());
  await shot("sandbox");
  assert.equal(await el("#sub-messages,#sub-agent,#sub-images,.sub-dialog .sub-daily").count(), 0);
  assert.doesNotMatch(await el(".sub-dialog").textContent(), dailyCaps);
  await press(".sub-access summary");
  const images = el("#sub-allow-images");
  assert.ok(await images.isChecked());
  await el("#sub-allow-chat").uncheck();
  assert.ok(await images.isDisabled());
  assert.equal(await images.isChecked(), false);
  await el("#sub-allow-chat").check();
  assert.ok(await images.isChecked());
  await images.uncheck();
  await shot("image-permission");
  await el("#sub-name").fill("Premium Plus");
  await press("#sub-save");
  await el("#dlg-confirm-title").waitFor();
  assert.doesNotMatch(await el("#dlg-confirm-body").textContent(), dailyCaps);
  assert.match(await el("#dlg-confirm-body").textContent(), /(?:Accès désactivés|Disabled access).*BirdImage v1/);
  assert.ok((await el("#dlg-confirm-body").textContent()).includes(shared));
  await press("dialog[open]:has(#dlg-confirm-title) .btn-primary");
  await el(".sub-dialog [role=alert]").waitFor();
  const edited = writes.pop().body;
  assert.equal(edited.name, "Premium Plus");
  assert.equal(edited.messages, 1000);
  assert.equal(edited.agent, 100);
  assert.equal(edited.access.images, 0);
  assert.equal(edited.access.sandbox, false);
  assert.equal(edited.access.sandbox_limit, null);
  plans[2].access.images = 0;
  await page.keyboard.press("Escape");
  await el(".sub-dialog").waitFor({state:"detached"});
  delete plans[1].credit_cents;
  delete plans[2].credit_cents;
  delete user.credits;
  breakdown = undefined;
  // The monthly policy is still authoritative when neither pricing call returns an allowance.
  monthlyPolicy = phone ? "unavailable" : "check";
  await page.reload();
  await ready("#sub-create");
  assert.equal(await el(".sub-card .sub-quotas").count(), 0);
  await press("#sub-edit-pro");
  await press(".sub-access summary");
  assert.equal(await images.isChecked(), false);
  await images.check();
  await press("#sub-save");
  await el("#dlg-confirm-title").waitFor();
  assert.match(await el("#dlg-confirm-body").textContent(), /BirdImage v1 autorisé|BirdImage v1 allowed/);
  await press("dialog[open]:has(#dlg-confirm-title) .btn-primary");
  await el(".sub-dialog [role=alert]").waitFor();
  assert.equal(writes.pop().body.access.images, null);
  await page.keyboard.press("Escape");
  await el(".sub-dialog").waitFor({state:"detached"});
  plans[2].access.images = null;
  await press("#sub-edit-free");
  assert.equal(await el("#sub-messages,#sub-agent,#sub-images").count(), 0);
  assert.doesNotMatch(await el(".sub-dialog").textContent(), dailyCaps);
  assert.ok(await images.isDisabled());
  await el("#sub-price").fill("1");
  assert.ok(await images.isDisabled());
  assert.ok(await sandbox.isDisabled());
  assert.ok(await capacity.isHidden());
  await page.keyboard.press("Escape");
  await el(".sub-dialog").waitFor({state:"detached"});
  await press("#sub-create");
  assert.equal(await el("#sub-messages,#sub-agent").count(), 0);
  assert.doesNotMatch(await el(".sub-dialog").textContent(), dailyCaps);
  await el("#sub-name").fill("Monthly");
  assert.ok(await images.isDisabled());
  assert.ok(await sandbox.isDisabled());
  assert.ok(await capacity.isHidden());
  await el("#sub-price").fill("1");
  assert.ok(await images.isEnabled());
  assert.ok(await images.isChecked());
  assert.equal(await sandbox.inputValue(),"auto");
  assert.equal(await capacity.locator("option:checked").textContent(), inherited(2));
  await el("#sub-name").fill("Max");
  assert.equal(await capacity.locator("option:checked").textContent(), inherited(6));
  await el("#sub-name").fill("Monthly");
  await sandbox.selectOption("dedicated");
  await capacity.selectOption("10");
  await el("#sub-price").fill("0");
  assert.ok(await sandbox.isDisabled());
  assert.ok(await capacity.isHidden());
  assert.equal(await sandbox.inputValue(),"shared");
  await el("#sub-price").fill("1");
  assert.equal(await sandbox.inputValue(),"dedicated");
  assert.equal(await capacity.inputValue(), "10");
  conflict = false;
  await press("#sub-save");
  await ready("#sub-edit-monthly");
  const created = writes.pop().body;
  assert.equal(created.status, "draft");
  assert.equal(created.messages, 0);
  assert.equal(created.agent, 0);
  assert.equal(created.access.images, null);
  assert.equal(created.access.sandbox, true);
  assert.equal(created.access.sandbox_limit, 10);
  const draft = el(".sub-card").filter({has:el("#sub-edit-monthly")});
  assert.equal(await draft.locator(".sub-workspace").textContent(), dedicated+perAccount(10));
  for (const [before, after, value] of [["dedicated","shared",false],["shared","auto",null]]) {
    await press("#sub-edit-monthly");
    assert.equal(await sandbox.inputValue(), before);
    assert.equal(await capacity.inputValue(), before === "dedicated" ? "10" : "");
    await sandbox.selectOption(after);
    await press("#sub-save");
    await el(".sub-dialog").waitFor({state:"detached"});
    await ready("#sub-edit-monthly");
    const updated = writes.pop().body.access;
    assert.equal(updated.sandbox, value);
    assert.equal(updated.sandbox_limit, null);
    assert.equal(await draft.locator(".sub-workspace").textContent(), value === false ? shared : dedicated+" · auto"+perAccount(2));
  }
  assert.equal(await draft.locator(".sub-quotas").count(), 0);
  assert.doesNotMatch(await draft.textContent(), dailyCaps);
  assert.equal(plans.pop().id, "monthly");
  conflict = true;
  monthlyPolicy = undefined;
  await press("#sub-accounts");
  await ready("#sub-user-ada");
  assert.equal(await el(".cell-credits").count(),0);
  // Existing plan edits and account assignment keep exactly the same payload.

  await press("#manage-plans");
  await ready("#sub-create");
  assert.equal(new URL(page.url()).hash,"#subscriptions");
  assert.equal(await el(".sub-trend tbody tr").count(),30);
  await shot("catalogue");
  assert.deepEqual(await el(".sub-card h4").allTextContents(),[lang==="fr"?"Non connecté":"Signed out","Free","Premium"]);
  const limits = await el(".sub-card dd").allTextContents();
  assert.deepEqual(limits.map(s=>Number(s.replace(/\D/g,""))),[100,10,1000,100]);
  // the signed-out profile: credits a day, never messages or missions, on legacy installations too
  assert.match(await el(".sub-card").first().innerText(), lang === "fr" ? /0,02 crédit par jour/ : /0\.02 credit a day/);
  assert.doesNotMatch(await el(".sub-card").first().innerText(), /[Mm]essages|[Mm]issions|tasks/);
  assert.doesNotMatch(await el(".sub-card").first().innerText(),/0 (comptes|accounts)/);
  assert.match(await el(".sub-card .sub-price").last().innerText(),/19[,.]99/);
  await press("#sub-edit-pro");
  assert.equal(await el("#sub-id").isDisabled(),true);
  assert.equal(await el("#sub-status").isDisabled(),true);
  assert.equal(await el("#sub-tier").isDisabled(),true);
  assert.equal(await el("#sub-price").inputValue(),lang==="fr"?"19,99":"19.99");
  await shot("edit");
  await press(".sub-access summary");
  assert.equal(await el("#sub-allow-studio").isChecked(),true);
  assert.equal(await el("#sub-images").inputValue(),"");
  assert.equal(await el("#sub-reasoning option").count(),5);
  await el(".sub-access").evaluate(el=>el.scrollIntoView({block:"start"}));
  await shot("access");
  await el("#sub-messages").fill("1500");
  await el("#sub-reasoning").selectOption("faucon");
  await el("#sub-allow-studio").uncheck();
  await el("#sub-allow-connectors").uncheck();
  await el("#sub-images").fill("1001");
  await press("#sub-save");
  assert.equal(writes.length,0);
  assert.equal(await el("dialog[open]").count(),1);
  await el("#sub-images").fill("0");
  await el(".sub-access").evaluate(el=>el.scrollIntoView({block:"start"}));
  await shot("access-updated");
  await press("#sub-save");
  await el("#dlg-confirm-title").waitFor();
  await page.keyboard.press("Escape");
  await el("#dlg-confirm-title").waitFor({state:"detached"});
  assert.equal(writes.length,0);
  await press("#sub-save");
  await press("dialog[open]:has(#dlg-confirm-title) .btn-primary");
  await el(".sub-dialog [role=alert]").waitFor();
  assert.equal(await el("#sub-messages").inputValue(),"1500");
  assert.deepEqual(writes[0].body,{id:"pro",name:"Premium",tier:"pro",price_cents:1999,messages:1500,agent:100,status:"active",version:2,
    access:{...defaults,studio:false,connectors:false,max_reflexion:"faucon",images:0}});
  await page.keyboard.press("Escape");
  await el(".sub-dialog").waitFor({state:"detached"});
  conflict = false;
  await press("#sub-edit-anon");
  assert.equal(await el("#sub-price,#sub-id,#sub-name,#sub-status,#sub-tier,#sub-allow-office,#sub-images").count(),0);
  assert.equal(await el("#sub-messages").count(), 0);
  assert.equal(await el("#sub-agent").count(), 0); // no count of missions: credits only
  assert.doesNotMatch(await el(".sub-dialog").innerText(), /[Mm]ission|task/);
  for (const bad of ["0,125", "abc", "-1"]) { // three decimals, not a number, negative
    await el("#sub-credits").fill(bad);
    await press("#sub-save");
    await el(".sub-dialog [role=alert]:not(:empty), .sub-dialog .sub-error:not(:empty)").first().waitFor();
    assert.match(await el(".sub-dialog").innerText(), lang === "fr" ? /Indiquez des crédits entre 0 et 10 000/ : /Enter credits from 0 to 10,000/);
  }
  assert.equal(writes.length, 1);
  await el("#sub-credits").fill(lang === "fr" ? "0,12" : "0.12");
  await press(".sub-access summary");
  await el("#sub-reasoning").selectOption("colibri");
  await shot("signed-out");
  await press("#sub-save");
  await press("dialog[open]:has(#dlg-confirm-title) .btn-primary");
  await page.waitForFunction(()=>/0[,.]12 cr[ée]dit/.test(document.querySelector(".sub-card strong")?.textContent||""));
  assert.match(await el(".sub-card").first().innerText(), lang === "fr" ? /0,12 crédit par jour/ : /0\.12 credit a day/);
  assert.deepEqual(writes[1].body,{id:"anon",name:"Non connecté",tier:"anon",price_cents:0,messages:12,agent:0,status:"active",version:1,
    access:{...defaults,max_reflexion:"colibri"}});
  await press("#sub-create");
  await el("#sub-name").fill("Exemple");
  assert.equal(await el("#sub-id").inputValue(),"exemple");
  await el("#sub-price").fill("9,50");
  await el("#sub-messages").fill("300");
  await el("#sub-agent").fill("301");
  await press("#sub-save");
  await el(".sub-dialog [role=alert]").waitFor();
  assert.equal(writes.length,2);
  await el("#sub-agent").fill("30");
  await press("#sub-save");
  await ready("#sub-edit-exemple");
  assert.equal(writes[2].body.status,"draft");
  assert.equal(writes[2].body.version,0);
  assert.equal(writes[2].body.price_cents,950);
  assert.deepEqual(writes[2].body.access,defaults);
  await press("#sub-accounts");
  await ready("#sub-user-ada");
  await press("#sub-user-ada");
  await el("#sub-assignment").waitFor();
  assert.deepEqual(await el("#sub-assignment option").allTextContents(),["Free","Premium"]);
  await shot("usage");
  await el("#sub-assignment").selectOption("pro");
  await press("#sub-save");
  await el("#dlg-confirm-title").waitFor();
  assert.equal(writes.length,3);
  await shot("confirmation");
  await press("dialog[open]:has(#dlg-confirm-title) .btn-primary");
  await page.waitForFunction(()=>document.querySelector("#sub-user-ada")?.textContent.includes("Premium"));
  assert.deepEqual(writes[3],{file:"/api/admin/users/ada/subscription",body:{plan_id:"pro",previous:"free"}});
  assert.ok(await el("#sub-user-ada").evaluate(el=>el===document.activeElement));
  available = false;
  await page.reload();
  await ready(".cell-email");
  assert.equal(await el("#sub-user-ada, #panel tbody select").count(),0);
  assert.deepEqual(errors,[]);
  console.log("OK subscriptions",width,lang);
  await page.close();
}

(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM || undefined});
  try {
    for (const [lang,width] of [["fr",1366],["en",360],["fr",320],["en",1200]])
      await check(browser,lang,width);
  } finally { await browser.close(); }
})().catch(err=>{console.error(err); process.exitCode=1;});
