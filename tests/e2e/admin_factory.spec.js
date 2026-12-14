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
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/*", route => {
    const req = route.request(), url = new URL(req.url()), file = url.pathname;
    if (url.hostname === "127.0.0.1" && req.method() === "GET") {
      if (file === "/admin") return route.fulfill({ path:path.join(root, "admin/index.html") });
      if (file.startsWith("/admin/assets/")) return route.fulfill({path:path.join(root,"admin",path.basename(file))});
      if (file.startsWith("/static/")) return route.fulfill({path:path.join(root,file)});
      const json = {session:{signed_in:true}, overview:{counts:{users:1}}, users:{rows:[],total:0,page:1},
        models:view(), "agent-systems":{models:[],shared:true}}[path.basename(file)];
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
  const sw = page.locator("#model-switch-" + factory);
  const wait = on => page.locator("#model-switch-" + factory + '[aria-checked="' + on + '"]').waitFor();
  const open = async () => {
    await page.goto("http://127.0.0.1/admin");
    await hit(page.locator("#tab-models"));
    await sw.waitFor();
    await page.evaluate(() => document.fonts.ready);
  };
  await open();
  await wait(false);
  assert.equal(await page.getByRole("switch").count(), 4);
  const policy = page.locator(".model-backup .model-line");
  assert.match(await policy.innerText(), /Hugging Face Inference Providers/);
  assert.ok((await sw.getAttribute("aria-describedby")).split(" ").includes(await policy.getAttribute("id")));
  const picker = page.locator("#model-provider");
  const apply = page.locator("#model-apply");
  const select = async mode => {
    await picker.selectOption(mode);
    assert.ok(await apply.isEnabled());
    await hit(apply);
  };
  assert.equal(await picker.inputValue(), "endpoint");
  assert.ok(await apply.isDisabled());
  assert.match(await page.locator("#provider-help").innerText(), /Bird 35B Fast, Bird S 4B/);
  assert.match(await page.locator("#model-switch-" + primary).getAttribute("aria-label"), /Bird35B · Inference Endpoint/);
  assert.match(await sw.getAttribute("aria-label"), /Bird35B · Hugging Face Inference Providers/);
  await picker.evaluate(el => el.scrollIntoView({block:"center"}));
  await shot("-providers");
  const dialog = page.getByRole("dialog");
  await hit(sw);
  await dialog.waitFor();
  assert.match(await dialog.innerText(), lang === "en" ? /billed/ : /facturée/);
  assert.ok(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth));
  await shot("-confirm");
  if (mobile) await hit(dialog.locator(".btn-quiet"));
  else await page.keyboard.press("Escape");
  await dialog.waitFor({state:"detached"});
  assert.equal(writes.length, 0);
  if (!mobile) assert.ok(await sw.evaluate(el => el === document.activeElement));
  await hit(sw);
  await hit(dialog.locator(".btn-primary"));
  await wait(true);
  assert.deepEqual(writes, [{previous:older,enabled:[...older,factory]}]);
  await open();
  await wait(true);
  await sw.evaluate(el => el.closest("li").scrollIntoView({block:"center"}));
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  assert.ok(await policy.evaluate(el => el.scrollWidth <= el.clientWidth));
  await shot("");
  await hit(sw);
  await wait(false);
  assert.deepEqual(active, older);
  // Another tab pauses two primary models. Do not silently restore them.
  active = [primary];
  await hit(sw);
  await hit(dialog.locator(".btn-primary"));
  await page.locator("#model-switch-bird-s-4b[aria-checked=false]").waitFor();
  await wait(false);
  assert.deepEqual(active,[primary]);
  assert.match(await page.locator("#toast").innerText(), lang === "en" ? /changed elsewhere/ : /changé ailleurs/);
  assert.equal(writes.length, 3);

  // The provider picker changes both switches in one guarded request. Never reset other routes.
  active = older;
  await open();
  await select("hf");
  await dialog.waitFor();
  assert.match(await dialog.innerText(), /Hugging Face Inference Providers/);
  assert.match(await dialog.innerText(), lang === "en" ? /billed/ : /facturée/);
  await page.keyboard.press("Escape");
  await dialog.waitFor({state:"detached"});
  await page.waitForFunction(() => document.getElementById("model-provider")?.value === "endpoint");
  assert.equal(writes.length, 3);
  assert.ok(await picker.evaluate(el => el === document.activeElement));
  await select("hf");
  await hit(dialog.locator(".btn-primary"));
  await wait(true);
  const external = [older[0], older[2], factory];
  assert.deepEqual(writes.slice(3), [{previous:older,enabled:external}]);
  assert.equal(await picker.inputValue(), "hf");
  await select("auto");
  await hit(dialog.locator(".btn-primary"));
  await page.locator("#model-switch-" + primary + "[aria-checked=true]").waitFor();
  assert.equal(await picker.inputValue(), "auto");
  assert.deepEqual(writes[4], {previous:external,enabled:[...older,factory]});
  await select("endpoint");
  await wait(false);
  assert.deepEqual(writes[5], {previous:[...older,factory],enabled:older});
  assert.equal(await picker.inputValue(), "endpoint");

  // A stale selection or incomplete response must not be reported as a successful change.
  active = [primary];
  await select("hf");
  await hit(dialog.locator(".btn-primary"));
  await page.locator("#model-switch-bird-s-4b[aria-checked=false]").waitFor();
  assert.deepEqual(active, [primary]);
  assert.equal(await picker.inputValue(), "endpoint");
  assert.doesNotMatch(await page.locator("#provider-help").innerText(), /Bird S 4B/);
  assert.match(await page.locator("#toast").innerText(), lang === "en" ? /changed elsewhere/ : /changé ailleurs/);
  partial = true;
  await select("hf");
  await hit(dialog.locator(".btn-primary"));
  await page.waitForFunction(() => document.getElementById("model-provider")?.value === "endpoint");
  assert.match(await page.locator("#toast").innerText(), lang === "en" ? /not confirmed/ : /pas été confirmé/);
  assert.equal(writes.length, 8);

  missing = factory;
  active = [];
  await open();
  assert.equal(await picker.inputValue(), "off");
  assert.ok(await picker.locator('option[value="hf"]').isDisabled());
  assert.ok(await picker.locator('option[value="auto"]').isDisabled());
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
