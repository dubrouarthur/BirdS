// The operator can inspect capabilities and calibrate a model without publishing a price or switching routes.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const root = path.resolve(__dirname, "../../birds/web");

async function check(browser, lang, width) {
  const page = await browser.newPage({ viewport:{width,height:820}, hasTouch:width < 600,
    locale:lang, colorScheme:lang === "fr" ? "light" : "dark", serviceWorkers:"block" });
  page.setDefaultTimeout(9000);
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({lang})), lang);
  const errors = [], writes = [];
  let chosen = null, reads = 0;
  const models = ["bird-35b","bird-35b-factory"].map((id,i) => ({id, label:"Bird35B", configured:true, enabled:!i}));
  const plans = ["free","essential","plus","pro","max"].map((id,i)=>({
    id, months:i===1?12:1, price_cents:[0,100,500,1999,10000][i],credit_cents:[7,43,216,1080,8000][i],
  }));
  const rates = ["bird35","bird-factory"].map(id=>({id,label:id==="bird35"?"Bird35B":"Bird Factory",enabled:true,min_plan:"free",
    input_micros:900000,output_micros:3000000,cost_input_micros:90000,cost_output_micros:300000}));
  const systems = () => ({shared:true, models:[{...models[0], chosen, state:{system:chosen || "guided",context_tokens:32768},
    systems:[{id:"guided",allowed:true,label:{fr:"Guidé",en:"Guided"}},{id:"agent",allowed:true,label:{fr:"Agent",en:"Agent"}}]}]});
  page.on("pageerror", e=>{console.error(e.message);errors.push(e.message)});
  await page.route("**/*",route=>{
    const req = route.request(), file = new URL(req.url()).pathname;
    const send = json=>route.fulfill({json});
    if (file === "/admin") return route.fulfill({path:path.join(root,"admin/index.html")});
    if (file.startsWith("/admin/assets/")) return route.fulfill({path:path.join(root,"admin",path.basename(file))});
    if (file.startsWith("/static/")) return route.fulfill({path:path.join(root,file)});
    if (req.method() === "POST") {
      const body = req.postDataJSON();
      writes.push(body);
      if (file === "/api/admin/agent-systems") { chosen = body.system; return send({ok:true,...systems()}); }
      if (file === "/api/admin/birdcloud/energy") return send({ok:true,profile:{...body,revision:1}});
      errors.push("unexpected write " + file);
      return route.abort();
    }
    if (file === "/api/admin/birdcloud/energy") { reads++; return send({ok:true,profiles:[]}); }
    const data = {session:{signed_in:true},overview:{counts:{users:1}},models:{models,shared:true},
      "agent-systems":systems(),pricing:{ok:true,pricing:{version:1,published:false,models:rates,plans,topup_cents:500}}};
    return data[path.basename(file)] ? send(data[path.basename(file)]) : route.fulfill({status:404});
  });
  const click = selector => width < 600 ? page.tap(selector) : page.press(selector,"Enter");
  await page.goto("http://127.0.0.1/admin#models");
  await page.waitForSelector("#energy-model");
  assert.equal(reads,0);
  await click(".model-nav [aria-controls=model-energy]");
  await click("#model-energy summary");
  const input = page.locator("#calibration-bird35-in");
  await input.fill("0.12");
  await page.selectOption("#energy-model","bird-factory");
  await page.fill("#calibration-bird-factory-in","0.27");
  await page.selectOption("#energy-model","bird35");
  assert.equal(await input.inputValue(),"0.12");
  await page.fill("#calibration-bird35-out","0.81");
  await click("#model-energy .sub-energy .btn-outline");
  await page.locator("#model-energy [role=status]").filter({hasText:/enregistrée|saved/}).waitFor();
  assert.deepEqual(writes,[{model_id:"bird35",revision:0,wh_per_1k_in:0.12,wh_per_1k_out:0.81}]);
  assert.equal(reads,2);
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth));
  await click(".model-preview button");
  await click("#agent-settings-bird-35b");
  await page.locator("#agent-bird-35b-agent").check();
  await page.locator("#agent-reset-bird-35b").waitFor();
  assert.deepEqual(writes[1],{model:"bird-35b", system:"agent"});
  assert.ok(await page.locator("#agent-bird-35b-agent").isChecked());
  assert.equal(writes.length,2);
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth));
  assert.deepEqual(errors,[]);
  await page.close();
  console.log("OK",lang,width);
}
(async()=>{
  const browser = await chromium.launch({executablePath:process.env.BROWSER_PATH || undefined});
  try { for (const [lang,width] of [["fr",360],["en",1280]]) await check(browser,lang,width); }
  finally {await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
