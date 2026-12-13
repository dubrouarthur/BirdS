// Self-contained admin workflow. No external traffic or database is allowed.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const root = path.resolve(__dirname, "../../birds/web");
const defaults = {max_reflexion:"albatros",chat:true,agent:true,files:true,studio:true,office:true,connectors:true,images:null};

async function check(browser, lang, width) {
  const phone = width < 600;
  const page = await browser.newPage({ viewport: { width, height: phone ? 768 : 960 }, isMobile: phone, hasTouch: phone,
    locale: lang, colorScheme: lang === "en" ? "dark" : "light", serviceWorkers: "block" });
  page.setDefaultTimeout(15000);
  const plans = ["free", "pro"].map((id,i) => ({
    id, tier:id, name:i ? "Premium" : "Free", price_cents:i ? 1999 : 0, status:"active", version:i+1,
    members:i ? 5 : 213, messages:i ? 1000 : 100, agent:i ? 100 : 10,
  }));
  plans.unshift({id:"anon",tier:"anon",name:"Non connecté",status:"active",version:1,members:0,price_cents:0,messages:10,agent:2});
  plans[2].access = {...defaults};
  const daily = Array.from({length:30}, (_,i) => ({
    day:"2026-11-" + String(i+1).padStart(2, "0"), messages: 200 + i*10 + i*47%100, agent: 40 + i*31%100, active: 12 + i,
  }));
  const user = { id:"ada", email:"ada@example.org", tier:"free", plan_id:"free", created_at:"2026-10-12", today_m:11, today_a:2 };
  const writes = [], errors = [];
  let conflict = true, available = true;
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
    if (file === "/api/admin/users/ada/usage") return send({ok:true,plan:plans.find(p=>p.id === user.plan_id),
      daily:daily.map(d=>({...d,messages:11,agent:2}))});
    if (file === "/api/admin/subscriptions" && req.method() === "GET") return send({
      ok:true,plans,today:daily.at(-1),daily,suggestions:[],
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
    if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,name+"-"+lang+"-"+width+".png"),
      animations:"disabled",fullPage:name==="catalogue",caret:"hide"});
  };
  await page.goto("http://127.0.0.1/admin");
  await ready("#sub-user-ada");
  await shot("accounts");
  await press("#manage-plans");
  await ready("#sub-create");
  assert.equal(new URL(page.url()).hash,"#subscriptions");
  assert.equal(await el(".sub-trend tbody tr").count(),30);
  await shot("catalogue");
  assert.deepEqual(await el(".sub-card h4").allTextContents(),[lang==="fr"?"Non connecté":"Signed out","Free","Premium"]);
  const limits = await el(".sub-card dd").allTextContents();
  assert.deepEqual(limits.map(s=>Number(s.replace(/\D/g,""))),[10,2,100,10,1000,100]);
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
  await el("#sub-messages").fill("12");
  await press(".sub-access summary");
  await el("#sub-reasoning").selectOption("colibri");
  await shot("signed-out");
  await press("#sub-save");
  await press("dialog[open]:has(#dlg-confirm-title) .btn-primary");
  await page.waitForFunction(()=>document.querySelector(".sub-card dd")?.textContent==="12");
  assert.deepEqual(writes[1].body,{id:"anon",name:"Non connecté",tier:"anon",price_cents:0,messages:12,agent:2,status:"active",version:1,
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
