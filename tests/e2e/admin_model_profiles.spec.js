// Real console assets with in-memory catalogue and image prices. No customer data or provider calls.
const {chromium} = require("playwright");
const path = require("node:path");
const assert = require("node:assert/strict");
const root = path.resolve(__dirname, "../../birds/web");
const pricing = "/api/admin/birdcloud/pricing";
const rate = {enabled:true, input_micros:900000, output_micros:3000000, cost_input_micros:90000, cost_output_micros:300000};
const hf = {...rate, id:"ext-example", label:"Example", provider:"hf", remote_model:"org/Example:provider",
  context:32768, vision:true, min_plan:"plus", plan_ids:["plus","max"]};

async function check(browser, lang, width) {
  const en = lang === "en", phone = width < 600;
  const page = await browser.newPage({viewport:{width,height:phone?800:920}, hasTouch:phone, isMobile:phone,
    colorScheme:en?"dark":"light", locale:lang, serviceWorkers:"block"});
  page.setDefaultTimeout(7500);
  await page.addInitScript(lang => localStorage.setItem("bird.prefs",JSON.stringify({lang})),lang);
  const plans = ["free","essential","plus","pro","max"].map((id,i)=>({
    id, months:i===1?12:1, price_cents:[0,100,500,1999,10000][i],credit_cents:[7,43,216,1080,8000][i],
  }));
  const builtins = [
    {...rate,id:"bird35",label:"Bird35B",min_plan:"free"},
    {...rate,id:"qwen3-vl",label:"Example legacy",enabled:false,min_plan:"pro"},
  ];
  let stored = {version:1,published:false,models:[...builtins,hf],plans,topup_cents:500};
  const image = {id:"hf-image", model_label:"birdimage", model:"internal/image", enabled:true,
    default:true, kind:"hf_providers", provider:"fal-ai", key_set:true,
    cost_micros:27000, price_micros:162000,
    rate_defaults:{cost_micros:18000,price_micros:108000,edit_cost_micros:31000,edit_price_micros:186000}};
  let available = true;
  const errors = [], writes = [];
  page.on("pageerror",err=>errors.push(err.message));
  await page.route("**/*",route=>{
    const req = route.request(), url = new URL(req.url()), file = url.pathname;
    if (url.origin !== "http://127.0.0.1") { errors.push("external request"); return route.abort(); }
    const send = json => route.fulfill({json});
    if (file === pricing && req.method() === "POST") {
      const body = req.postDataJSON();
      assert.equal(req.headers()["x-bird-admin"], "1");
      assert.equal(body.version,stored.version);
      writes.push(body);
      stored = {...body,version:stored.version + 1};
      return send({ok:true,pricing:stored});
    }
    if (req.method() !== "GET") { errors.push(file); return route.abort(); }
    if (file === "/admin") return route.fulfill({path:path.join(root,"admin/index.html")});
    if (file.startsWith("/admin/assets/")) return route.fulfill({path:path.join(root,"admin",path.basename(file))});
    if (file.startsWith("/static/")) return route.fulfill({path:path.join(root,file)});
    if (file === pricing) return send({ok:true,pricing:stored});
    if (file === "/api/admin/images") return available ? send({active:image.id,endpoints:[image],
      kinds:[{id:image.kind,fr:"Hugging Face",en:"Hugging Face"}]}) : route.fulfill({status:503});
    const response = {session:{signed_in:true}, overview:{counts:{}}, models:{shared:true, models:[
      {id:"bird-35b",label:"Bird35B",enabled:true,configured:true},
      {id:"bird-35b-factory",label:"Bird35B",enabled:false,configured:true},
      {id:"bird-s-4b",label:"Bird 4B",enabled:true,configured:true},
    ]}, "agent-systems":{shared:true,models:[]}}[path.basename(file)];
    if (!response) errors.push(file);
    return response ? send(response) : route.fulfill({status:404});
  });
  const el = s=>page.locator(s);
  const press = s=>phone?el(s).tap():el(s).press("Enter");
  const shot = async name=>{
    await page.evaluate(()=>document.fonts.ready);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth &&
      [...document.querySelectorAll(".model-box,dialog[open],dialog[open] form")].every(e=>e.scrollWidth<=e.clientWidth+1)));
    if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,name+"-"+lang+"-"+width+".png"), animations:"disabled"});
  };
  await page.goto("http://127.0.0.1/admin#models");
  await el("#model-add").waitFor();
  await page.evaluate(()=>document.fonts.ready);
  if (width >= 1200) assert.ok(await el(".tabs").evaluate(e=>e.scrollWidth<=e.clientWidth+1), "desktop admin tabs fit");
  const profiles = el("#model-profiles");
  assert.doesNotMatch(await profiles.innerText(),/legacy|Bird35B/);
  assert.match(await profiles.innerText(),/org\/Example:provider/);
  assert.match(await profiles.innerText(),/Plus, Max/);
  await shot("catalogue");
  await press("#edit-ext-example");
  assert.equal(await el(".sub-cloud-model:visible").count(),1);
  assert.ok(await el("#cloud-publish").isHidden());
  assert.ok(await el("#cloud-model-2-plan-max").isChecked());
  await el("#cloud-model-2-plan-plus").uncheck();
  await el("#cloud-model-2-plan-essential").check();
  await shot("profile");
  await press("#sub-save");
  await el(".sub-dialog").waitFor({state:"detached"});
  assert.deepEqual(stored.models,[...builtins,{...hf,plan_ids:["essential","max"],min_plan:"essential"}]);
  assert.match(await profiles.innerText(),/Essentiel, Max|Essential, Max/);
  await press("#model-add");
  const input = k=>el("#cloud-model-3-"+k);
  await input("id").fill("ext-ovh");
  await input("label").fill("Example 2");
  await input("provider").selectOption("ovh");
  await input("remote_model").fill("Modele-123");
  await input("plan-pro").check();
  for (const [k,v] of Object.entries(rate)) if (k !== "enabled") await input(k).fill(String(v/1e6));
  await input("enabled").check();
  await press("#sub-save");
  await el("#edit-ext-ovh").waitFor();
  assert.deepEqual(stored.models[3],{...rate, id:"ext-ovh",label:"Example 2",provider:"ovh", remote_model:"Modele-123",
    min_plan:"pro",plan_ids:["pro"],context:8192,vision:false});
  assert.equal(writes.length,2);
  assert.deepEqual(stored.plans,plans);
  assert.equal(stored.published,false);
  assert.match(await profiles.innerText(),/OVHcloud/);
  await page.evaluate(()=>window.scrollTo(0,0));
  await shot("catalogue-both");
  assert.equal(await el("#tab-images").innerText(),en?"Image generators":"Générateurs d’image");
  await press("#tab-images");
  await el("#manage-image-models").waitFor();
  assert.equal(await el("#manage-image-models").getAttribute("href"),"/admin/images");
  assert.equal(await el("#image-model-heading").innerText(),"birdimage");
  const content = await el("#panel").innerText();
  assert.match(content, /0[.,]027.*0[.,]162/s);
  assert.match(content, /0[.,]031.*0[.,]186/s);
  assert.match(content, /payants.*Free|paid.*Free/s);
  assert.doesNotMatch(content,/internal\/image|0[.,]018|org\/Example/);
  await shot("generators");
  available=false;
  await page.reload();
  await el("#manage-image-models").waitFor();
  assert.match(await el("#panel").innerText(),/indisponible|unavailable/);
  assert.equal(await el(".model-image-prices").count(),0);
  assert.deepEqual(errors,[]);
  await page.close();
  console.log("OK model profiles",lang,width);
}
(async()=>{
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM || undefined});
  try { for(const args of [["fr",1366],["en",360],["fr",320],["en",1200]]) await check(browser,...args); }
  finally {await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
