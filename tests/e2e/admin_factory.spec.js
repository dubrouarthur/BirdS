// Real admin UI, synthetic endpoints. Nothing leaves the browser, including on activation.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const root = path.resolve(__dirname, "../../birds/web");
const factory = "bird-35b-factory", primary = "bird-35b";
const older = ["bird-35b-fast", primary, "bird-s-4b"];
const labels = ["Bird 35B Fast", "Bird35B", "Bird S 4B", "Bird35B"];

async function check(browser, lang, width) {
  const mobile = width < 600;
  const page = await browser.newPage({ viewport:{width, height:mobile ? 812 : 960}, isMobile:mobile,
    hasTouch:mobile, serviceWorkers:"block", locale:lang, colorScheme:lang === "en" ? "dark" : "light" });
  page.setDefaultTimeout(16000);
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({lang})), lang);
  const errors = [], writes = [];
  let active = older, missing = "", partial = false;
  const view = () => ({shared:true, models:[...older, factory].map((id,i) => ({
    id, label:labels[i], description:{fr:"Modèle hébergé par Bird",en:"Model hosted by Bird"},
    configured:id !== missing, enabled:active.includes(id), fallback_only:id === factory, priority:i,
  }))});
  const systems = () => ({shared:true, models:[
    {id:primary, configured:true, state:{route:"chat", endpoint_context_tokens:65536, context_tokens:16384, context_source:"served"}},
    {id:factory, configured:missing !== factory, state:{route:"chat", provider_context_max:1048576, context_tokens:32768, context_source:"service"}},
  ]});
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/*", route => {
    const req = route.request(), url = new URL(req.url()), file = url.pathname;
    if (url.hostname === "127.0.0.1" && req.method() === "GET") {
      if (file === "/admin") return route.fulfill({ path:path.join(root, "admin/index.html") });
      if (file.startsWith("/admin/assets/")) return route.fulfill({path:path.join(root,"admin",path.basename(file))});
      if (file.startsWith("/static/")) return route.fulfill({path:path.join(root,file)});
      const json = {session:{signed_in:true}, overview:{counts:{users:1}}, users:{rows:[],total:0,page:1},
        models:view(), "agent-systems":systems()}[path.basename(file)];
      return json ? route.fulfill({json}) : route.fulfill({status:404});
    }
    if (url.hostname === "127.0.0.1" && file === "/api/admin/models" && req.method() === "POST"
        && req.headers()["x-bird-admin"] === "1") {
      const body = req.postDataJSON();
      writes.push(body);
      if (body.previous.join() !== active.join())
        return route.fulfill({status:409, json:{detail:{code:"conflict"}}});
      if (partial) return route.fulfill({json:{ok:true,...view()}});
      active = body.enabled;
      return route.fulfill({json:{ok:true,...view()}});
    }
    errors.push("unexpected request");
    return route.abort();
  });
  const hit = el => mobile ? el.tap() : el.press("Enter");
  const shot = suffix => process.env.SHOTS && page.screenshot({path:path.join(process.env.SHOTS,
    "factory-" + lang + "-" + width + suffix + ".png"), animations:"disabled"});
  const picker = page.locator("#model-provider"), apply = page.locator("#model-apply");
  const pause = page.locator("#model-pause"), dialog = page.getByRole("dialog");
  const wait = mode => page.waitForFunction(value =>
    document.querySelector("#model-provider:not(:disabled)")?.value === value, mode);
  const open = async () => {
    await page.goto("http://127.0.0.1/admin");
    await hit(page.locator("#tab-models"));
    await picker.waitFor();
    await page.evaluate(() => document.fonts.ready);
  };
  const choose = async mode => {
    await picker.selectOption(mode);
    assert.ok(await apply.isEnabled());
    await hit(apply);
  };
  const confirm = async () => hit(dialog.locator(".btn-primary, .btn-danger"));
  await open();
  await wait("endpoint");
  assert.equal(await page.getByRole("switch").count(), 2);
  assert.equal(await page.locator("#model-switch-" + factory + ",#model-switch-" + primary).count(),0);
  assert.deepEqual(await picker.locator("option").allTextContents(), ["Inference Endpoint","Hugging Face"]);
  assert.ok(await apply.isDisabled());
  assert.match(await page.locator("#provider-help").innerText(), /Bird 35B Fast, Bird S 4B/);
  assert.doesNotMatch(await page.locator("#panel").innerText(), /secours|fallback|urgence/i);
  await shot("-providers");
  const hfWindow = page.locator(".agent-card").filter({hasText:"Hugging Face"});
  const dedicated = page.locator(".agent-card").filter({hasText:"Inference Endpoint"});
  assert.match(await hfWindow.innerText(), lang === "en" ? /Up to 1,048,576 tokens/ : /Jusqu’à 1\s048\s576 jetons/);
  assert.match(await hfWindow.innerText(), lang === "en" ? /request to 32,768/ : /requête à 32\s768/);
  assert.match(await dedicated.innerText(), /65[,\s]536[\s\S]*16[,\s]384/);
  assert.ok(await page.locator(".agent-chip").evaluateAll(nodes => nodes.every(n => n.scrollWidth <= n.clientWidth)));
  await hfWindow.scrollIntoViewIfNeeded();
  await shot("-context");
  await picker.scrollIntoViewIfNeeded();
  await choose("hf");
  await dialog.waitFor();
  assert.match(await dialog.innerText(), /Hugging Face Inference Providers/);
  assert.match(await dialog.innerText(), lang === "en" ? /billed/ : /facturée/);
  assert.ok(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth));
  await shot("-confirm");
  if (mobile) await hit(dialog.locator(".btn-quiet"));
  else await page.keyboard.press("Escape");
  await dialog.waitFor({state:"detached"});
  await wait("endpoint");
  assert.equal(writes.length,0);
  if (!mobile) assert.ok(await picker.evaluate(el => el === document.activeElement));
  await choose("hf");
  await confirm();
  await wait("hf");
  const external = [older[0],older[2],factory];
  assert.deepEqual(writes, [{previous:older,enabled:external}]);
  await open();
  await wait("hf");
  await choose("endpoint");
  await wait("endpoint");
  assert.deepEqual(writes[1], {previous:external,enabled:older});
  await hit(pause);
  await pause.waitFor({state:"hidden"});
  await picker.waitFor();
  assert.deepEqual(writes[2],{previous:older,enabled:[older[0],older[2]]});
  assert.ok(await apply.isEnabled());
  await hit(apply);
  await pause.waitFor();
  assert.deepEqual(active,older);

  // A legacy mixed state needs an explicit resolution. Never carry both routes over.
  active = [...older, factory];
  await open();
  await wait("");
  assert.ok(await apply.isDisabled());
  assert.ok(await page.locator("#model-switch-bird-s-4b").isDisabled());
  assert.match(await page.locator("#provider-help").innerText(),lang === "en" ? /Choose one/ : /Choisissez un seul/);
  assert.equal(await picker.locator("option:checked").textContent(), lang === "en" ? "Choose a provider" : "Choisir un fournisseur");
  assert.equal(await picker.locator("option:not([hidden])").count(), 2);
  await shot("-mixed");
  await choose("endpoint");
  await wait("endpoint");
  assert.deepEqual(writes[4],{previous:[...older,factory],enabled:older});
  assert.ok(await page.locator("#model-switch-bird-s-4b").isEnabled());

  // A stale selection or partial response must not be reported as a successful change.
  active = [primary];
  await choose("hf");
  await confirm();
  await page.locator("#model-switch-bird-s-4b[aria-checked=false]").waitFor();
  assert.deepEqual(active, [primary]);
  assert.equal(await picker.inputValue(), "endpoint");
  assert.doesNotMatch(await page.locator("#provider-help").innerText(), /Bird S 4B/);
  assert.match(await page.locator("#toast").innerText(), lang === "en" ? /changed elsewhere/ : /changé ailleurs/);
  partial = true;
  await choose("hf");
  await confirm();
  await wait("endpoint");
  assert.match(await page.locator("#toast").innerText(), lang === "en" ? /not confirmed/ : /pas été confirmé/);
  assert.equal(writes.length,7);
  assert.ok(writes.every(({ enabled }) => !(enabled.includes(primary) && enabled.includes(factory))));
  partial = false;
  await hit(pause);
  assert.match(await dialog.innerText(),lang === "en" ? /Pause every/ : /tous les modèles/);
  await confirm();
  await pause.waitFor({state:"hidden"});
  assert.deepEqual(active,[]);
  missing = factory;
  await open();
  assert.equal(await picker.inputValue(), "endpoint");
  assert.ok(await picker.locator('option[value="hf"]').isDisabled());
  assert.ok(await picker.locator('option[value="endpoint"]').isEnabled());
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  assert.deepEqual(errors, []);
  await page.close();
  console.log("OK", lang, width);
}

(async () => {
  const browser = await chromium.launch({executablePath:process.env.BROWSER_PATH || undefined});
  try {
    for (const [lang, width] of [["fr",1366],["en",360],["fr",320],["en",1200]]) await check(browser, lang, width);
  } finally { await browser.close(); }
})().catch(err => {console.error(err); process.exitCode = 1;});
