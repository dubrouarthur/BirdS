// Access editor, with one synthetic account and no requests outside this page.
const {chromium} = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const web = path.resolve(__dirname, "../../birds/web");

async function check(browser, lang, width) {
  const monthly = lang === "fr", phone = width <= 480, errors = [], writes = [];
  const page = await browser.newPage({viewport:{width,height:phone ? 790 : 910}, isMobile:phone, hasTouch:phone,
    colorScheme:phone ? "dark" : "light"});
  page.setDefaultTimeout(12000);
  page.on("pageerror", e => errors.push(e.message));
  const counts = {users:3280,new_7d:67,pro:143,active_7d:1353,active_today:457,beta:22,beta_pending:4,
    api:{available:true,beta:24,keys:41,pending:3},messages_unread:12,webinar:138};
  const user = {id:"1",email:"ines.dupont@example.org",tier:"pro",plan_id:"pro",created_at:"2026-03-16",last_day:"2026-11-29"};
  const plan = {id:"pro",name:"Premium",price_cents:2000,tier:"pro",messages:120,agent:45,
    access:{chat:true,agent:true,files:true,studio:true,office:true,connectors:true,sandbox:null,sandbox_limit:4,
      images:20,max_reflexion:"albatros"}};
  const models = [{id:"ext-a",label:"Atlas",included:true},{id:"ext-b",label:"Horizon",included:false}];
  let overrides = {files:false,...(monthly && {daily_agent:40})}, version = 0, conflict = false, missing = true;
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({lang})), lang);
  await page.route("**/*", async r => {
    const req=r.request(), url=new URL(req.url()), file=url.pathname;
    if (url.origin!=="http://127.0.0.1") { errors.push(file); return r.abort(); }
    const reply = json => r.fulfill({json});
    if (file==="/admin") return r.fulfill({path:path.join(web,"admin/index.html")});
    if (file.startsWith("/admin/assets/")) return r.fulfill({path:path.join(web,"admin",path.basename(file))});
    if (file==="/static/brand/favicon.svg" || file==="/static/theme.js" || file.startsWith("/static/type/")) return r.fulfill({path:path.join(web,file)});
    if (file==="/api/admin/session") return reply({signed_in:true});
    if (file==="/api/admin/overview") return reply({counts});
    if (file==="/api/admin/users") return reply({rows:[user],total:1,page:1,subscriptions:false,api:true});
    if (file==="/api/admin/users/1/access") {
      if (missing) { missing=false; return reply({}); }
      if (req.method()==="POST") {
        assert.equal(req.headers()["x-bird-admin"],"1");
        const body = req.postDataJSON();
        writes.push(body);
        if (conflict || body.version !== version) return r.fulfill({status:409,json:{detail:{code:"conflict"}}});
        overrides = body.overrides;
        version++;
      }
      return reply({ok:true,plan,models,monthly,version,overrides,effective:{...plan.access,...overrides}});
    }
    errors.push(file);
    return r.abort();
  });
  const locate=s=>page.locator(s);
  const press=s=>phone ? locate(s).tap() : locate(s).click();
  async function shot(name) {
    await page.evaluate(()=>document.fonts.ready);
    assert.ok(await page.evaluate(()=>[document.documentElement,...document.querySelectorAll(".account-sheet,.access-fields")]
      .every(el=>el.scrollWidth<=el.clientWidth+1)));
    assert.ok(await page.evaluate(()=> {
      const fields = document.querySelector(".access-fields");
      return fields.getBoundingClientRect().bottom <= document.querySelector(".account-sheet footer").getBoundingClientRect().top + 1
        && fields.scrollHeight > fields.clientHeight;
    }));
    if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,"access-"+lang+"-"+width+"-"+name+".png")});
  }
  await page.goto("http://127.0.0.1/admin");
  await locate("#q-users").waitFor();
  await page.keyboard.press("Control+k");
  await locate(".sections input").fill(user.email);
  await locate(".sections input").press("Enter");
  await locate('#q-users[value="ines.dupont@example.org"]').waitFor();
  assert.ok(!page.url().includes("ines"));
  await press(".access-open");
  await press(".access-status button");
  await locate("#access-save").waitFor();
  assert.ok(await locate("#access-save").isDisabled());
  assert.equal(await locate("#access-daily_agent").count(),Number(!monthly));
  assert.equal(await locate(".account-sheet footer .access-note").count(),Number(monthly));
  await locate("#access-sandbox").selectOption("0");
  await locate("#access-sandbox_limit").fill("11");
  await press("#access-save");
  assert.equal(writes.length,0);
  await locate("#access-sandbox_limit").fill("3");
  await press("#access-custom");
  await press(".access-models input[value=ext-a]");
  await press(".access-models input[value=ext-b]");
  await locate(".access-fields").evaluate(e=>e.scrollTop=0);
  await shot("edit");
  if (!monthly) {
    await locate("#access-daily_agent").fill("121");
    await press("#access-save");
    assert.equal(writes.length,0);
    await locate("#access-daily_agent").fill("80");
  }
  await press("#access-save");
  await locate(".account-sheet").waitFor({state:"detached"});
  assert.deepEqual(writes,[{plan_id:"pro",version:0,overrides:{files:false,sandbox:true,sandbox_limit:3,models:["ext-b"],
    ...(!monthly && {daily_agent:80})}}]);
  await press(".access-open");
  assert.equal(await locate("#access-sandbox_limit").inputValue(),"3");
  assert.ok(await locate(".access-models input[value=ext-b]").isChecked());
  await locate("#access-sandbox").selectOption("1");
  assert.ok(await locate("#access-sandbox_limit").isDisabled());
  await press("#access-reset");
  await press("#access-save");
  await locate(".account-sheet").waitFor({state:"detached"});
  assert.deepEqual(writes[1],{version:1,plan_id:"pro",overrides:{}});
  conflict=true;
  await press(".access-open");
  await locate("#access-office").selectOption("1");
  await press("#access-save");
  await locate(".account-sheet [role=alert] button").waitFor();
  assert.ok(await locate("#access-save").isDisabled());
  assert.equal(writes.length,3);
  await shot("conflict");
  await page.keyboard.press("Escape");
  await press("#dlg-confirm-title + p + .dialog-actions .btn-danger");
  await locate(".account-sheet").waitFor({state:"detached"});
  conflict=false;
  overrides={models:["ext-retired"]};
  Object.assign(plan,{id:"free",name:"Free",price_cents:0,tier:"free"});
  await press(".access-open");
  assert.ok(await locate("#access-sandbox").isDisabled());
  assert.ok(await locate("#access-sandbox_limit").isDisabled());
  assert.equal(await locate("#access-images").count(),0);
  await locate("#access-office").selectOption("1");
  await press("#access-save");
  assert.equal(writes.length,3);
  await press(".access-models input[value=ext-retired]");
  await press("#access-save");
  await locate(".account-sheet").waitFor({state:"detached"});
  assert.deepEqual(writes[3],{version:2,plan_id:"free",overrides:{models:[],office:false}});
  assert.deepEqual(errors,[]);
  console.log("OK",lang,width,"access, validation, version, reopen, inheritance, conflict, discard");
  await page.close();
}
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROME || undefined});
  try { for (const [lang,width] of [["fr",1280],["en",320]]) await check(browser,lang,width); }
  finally {await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
