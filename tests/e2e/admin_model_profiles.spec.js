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
  // the stored label as the server keeps it: the internal id (fresh install), or an older engine's name (a list saved
  // before the rename); the console shows neither
  const image = {id:"hf-image", label:width >= 1200 ? "birdimage" : "Qwen-Image (Hugging Face)",
    model_label:"birdimage", model:"internal/image", enabled:true,
    default:true, kind:"hf_providers", provider:"fal-ai", key_set:true,
    cost_micros:27000, price_micros:162000, rate_revision:"a".repeat(32), pricing:{generate:"custom", edit:"automatic"},
    rate_defaults:{cost_micros:18000,price_micros:108000,edit_cost_micros:31000,edit_price_micros:186000}};
  let energy = null;
  let available = true;
  let blockedSwitch = false;
  const errors = [], writes = [], imageWrites = [];
  page.on("pageerror",err=>errors.push(err.message));
  await page.route("**/*",route=>{
    const req = route.request(), url = new URL(req.url()), file = url.pathname;
    if (url.origin !== "http://127.0.0.1") { errors.push("external request"); return route.abort(); }
    const send = json => route.fulfill({json});
    if (file === "/api/admin/birdcloud/energy") {
      if (req.method() === "GET") return send({ok:true,profiles:energy?[energy]:[],scenario:{wh_per_1k_in:0.024,wh_per_1k_out:0.958}});
      assert.equal(req.headers()["x-bird-admin"], "1");
      const b=req.postDataJSON();
      assert.equal(b.revision, energy?.revision || 0);
      energy={...b, revision:b.revision+1};
      return send({ok:true,profile:energy});
    }
    if (file === pricing && req.method() === "POST") {
      const body = req.postDataJSON();
      assert.equal(req.headers()["x-bird-admin"], "1");
      assert.equal(body.version,stored.version);
      writes.push(body);
      stored = {...body,version:stored.version + 1};
      return send({ok:true,pricing:stored});
    }
    if (file === "/api/admin/models" && req.method() === "POST" && !blockedSwitch) {
      blockedSwitch = true;
      assert.ok(req.postDataJSON().enabled.includes("bird-35b-factory"));
      return route.fulfill({status:422,json:{detail:{code:"missing_provider_rate"}}});
    }
    if (file === "/api/admin/images/hf-image/rates" && req.method() === "PATCH") {
      assert.equal(req.headers()["x-bird-admin"], "1");
      const {previous, rate_revision, ...next} = req.postDataJSON();
      if (rate_revision !== image.rate_revision) return route.fulfill({status:409,json:{detail:{code:"conflict"}}});
      const keys = ["cost_micros","edit_cost_micros","edit_price_micros","price_micros"];
      assert.deepEqual(Object.keys(next).sort(),keys);
      assert.deepEqual(previous,Object.fromEntries(keys.map(k=>[k,image[k]??null])));
      imageWrites.push(next);
      Object.assign(image,next);
      return send({active:image.id,endpoints:[image]});
    }
    if (req.method() !== "GET") { errors.push(file); return route.abort(); }
    if (file === "/admin") return route.fulfill({path:path.join(root,"admin/index.html")});
    if (file.startsWith("/admin/assets/")) return route.fulfill({path:path.join(root,"admin",path.basename(file))});
    if (file.startsWith("/static/")) return route.fulfill({path:path.join(root,file)});
    if (file === pricing) return send({ok:true,pricing:stored,image_rates:available ? [
      {cost_micros:image.cost_micros, price_micros:image.price_micros},
      {cost_micros:image.edit_cost_micros ?? image.rate_defaults.edit_cost_micros,
        price_micros:image.edit_price_micros ?? image.rate_defaults.edit_price_micros},
    ] : null});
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
  const confirm = () => press("dialog[open]:has(#dlg-confirm-title) .btn-primary");
  const shot = async name=>{
    await page.evaluate(()=>document.fonts.ready);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth &&
      [...document.querySelectorAll(".model-provider,.model-tariff,.model-box,dialog[open],dialog[open] form")].every(e=>e.scrollWidth<=e.clientWidth+1)));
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
  const initial = stored.models;
  assert.match(await el("#provider-prices").innerText(),/0[.,]09.*0[.,]9/s);
  await el("#model-provider").selectOption("hf");
  await press("#model-apply");
  await confirm();
  await press(".toast-act");
  assert.ok(blockedSwitch);
  assert.equal(await el("#model-provider").inputValue(),"endpoint");
  assert.equal(await el(".sub-cloud-model:visible").count(),1);
  assert.equal(await el("#cloud-model-4-cost_input_micros").inputValue(),"");
  for (const [k,v] of Object.entries(rate)) if (k !== "enabled") await el("#cloud-model-4-"+k).fill(String(v/1e6));
  await press("#sub-save");
  await el(".sub-dialog").waitFor({state:"detached"});
  assert.deepEqual(stored.models,[...initial,{...rate,id:"bird-factory",label:"Bird35B HF",min_plan:"free"}]);
  assert.equal(stored.published,false);
  stored = {...stored,published:true,version:stored.version+1};
  await page.reload();
  await press("#edit-bird35");
  await press(".sub-dialog .sub-energy summary");
  await el("#energy-in").fill("0,025");
  await press(".sub-dialog .sub-energy .btn-outline");
  assert.equal(energy, null);
  await el("#energy-out").fill("0.78");
  await el("#energy-out").press("Enter");
  await el(".sub-dialog .sub-energy [role=status]").filter({hasText:/enregistrée|saved/}).waitFor();
  assert.deepEqual(energy,{model_id:"bird35",revision:1,wh_per_1k_in:0.025,wh_per_1k_out:0.78});
  assert.equal(writes.length,3);
  await el(".sub-dialog .sub-energy").evaluate(el=>el.scrollIntoView({block:"center"}));
  await shot("energy");
  await press(".sub-dialog .sub-energy summary");
  await press(".sub-cloud-model:visible .sub-cloud-calc summary");
  await press("#cloud-model-0-apply");
  // A 40% gross margin uses the supplier cost and credit price before VAT.
  assert.match(await el("#cloud-model-0-input_micros").inputValue(),/^0[.,]15$/);
  assert.match(await el("#cloud-model-0-output_micros").inputValue(),/^0[.,]5$/);
  await press(".sub-cloud-model:visible .sub-cloud-calc summary");
  await el("#cloud-model-0-output_micros").fill("3");
  await el("#cloud-model-0-input_micros").fill("0,9");
  await el("#cloud-model-0-cost_input_micros").fill("0,8");
  await press("#sub-save");
  // A low margin must still reach the publication confirmation, without silently changing the prices.
  await press("dialog[open]:has(#dlg-confirm-title) .btn-quiet");
  assert.equal(writes.length,3);
  await el("#cloud-model-0-cost_input_micros").fill("0,12");
  await el("#cloud-model-0-input_micros").fill("1,1");
  await shot("provider-editor");
  await press("#sub-save");
  const approval = await el("dialog[open]:has(#dlg-confirm-title)").innerText();
  assert.match(approval,/Inference Endpoint.*0[.,]12.*1[.,]1/s);
  assert.doesNotMatch(approval,/Example legacy|OVHcloud/);
  await confirm();
  await el(".sub-dialog").waitFor({state:"detached"});
  assert.equal(stored.published,true);
  assert.equal(writes.length,4);
  assert.deepEqual(stored.plans,plans);
  assert.deepEqual(stored.models,[{...initial[0],cost_input_micros:120000,input_micros:1100000},...writes[2].models.slice(1)]);
  assert.match(await el("#provider-prices").innerText(),/0[.,]12.*1[.,]1/s);
  await shot("providers");
  assert.equal(await el("#tab-images").innerText(),en?"Image generators":"Générateurs d’image");
  await press("#tab-images");
  await el("#manage-image-models").waitFor();
  assert.equal(await el("#manage-image-models").getAttribute("href"),"/admin/images");
  assert.equal(await el("#image-model-heading").innerText(),"BirdImage v1");
  const content = await el("#panel").innerText();
  assert.match(content, /0[.,]027.*0[.,]162/s);
  assert.match(content, /0[.,]031.*0[.,]186/s);
  assert.match(content, /payants.*Free|paid.*Free/s);
  assert.doesNotMatch(content,/internal\/image|0[.,]018|org\/Example/);
  await press(".model-image-prices .sub-unit-rates summary");
  assert.match(await el(".model-image-prices .sub-unit-rates").innerText(),/×6.*83[,.]33\s*%/s);
  await shot("generators");
  const hidden = /birdimage|[Qq]wen|hf-image/; // the internal id, the old engine, the endpoint's id
  assert.doesNotMatch(content, hidden);
  await press("#edit-image-rates");
  const rates = await el(".sub-dialog").innerText();
  assert.match(rates, en ? /BirdImage v1 · Edit rates/ : /BirdImage v1 · Modifier les tarifs/);
  assert.match(rates, en ? /^1 MP image$/m : /^Image de 1 Mpx$/m);
  assert.doesNotMatch(rates, hidden);
  await el("#image-cost_micros").fill("0,03");
  await el("#image-price_micros").fill("");
  await press("#sub-save");
  await el(".sub-dialog .error").waitFor();
  assert.equal(imageWrites.length,0, "an incomplete price pair is invalid even without a margin floor");
  await press("#image-min-price_micros");
  assert.match(await el("#image-price_micros").inputValue(),/^0[.,]05$/);
  assert.match(await el(".sub-dialog").innerText(),/×1[,.]667.*40\s*%/s);
  await el("#image-price_micros").fill("0,09");
  assert.match(await el(".sub-dialog").innerText(),/×3.*66[,.]67\s*%/s);
  await el("#image-price_micros").fill("0,05");
  assert.match(await el(".sub-dialog").innerText(),/×1[,.]667.*40\s*%/s);
  await shot("generator-editor");
  await press("#sub-save");
  const approve = await el("dialog[open]:has(#dlg-confirm-title)").innerText();
  assert.match(approve, en ? /Apply these rates to BirdImage v1\?/ : /Appliquer ces tarifs à BirdImage v1/);
  assert.match(approve, en ? /1 MP image · Generation · / : /Image de 1 Mpx · Création · /);
  assert.doesNotMatch(approve, hidden);
  await shot("generator-confirm");
  await confirm();
  await el(".model-image-prices td").filter({hasText:/^0[.,]05$/}).waitFor();
  assert.deepEqual(imageWrites,[{cost_micros:30000,price_micros:50000,edit_cost_micros:null,edit_price_micros:null}]);
  await press("#edit-image-rates");
  image.rate_revision = "b".repeat(32);
  await el("#image-edit_cost_micros").fill("0.04");
  await el("#image-edit_price_micros").fill("0.24");
  await press("#sub-save");
  await confirm();
  await el(".sub-dialog .error").waitFor();
  assert.ok(await el("#sub-save").isDisabled());
  assert.equal(imageWrites.length,1);
  assert.equal(writes.length,4);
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
