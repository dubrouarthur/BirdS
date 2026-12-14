// Real subscription cards and dialogs, local assets only. Only the plan's model list can be written.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const root = path.resolve(__dirname, "../../birds/web");
const pricing = "/api/admin/birdcloud/pricing";
const access = "/api/admin/birdcloud/plans/pro/models";
const ids = ["free", "essential", "plus", "pro", "max"];
const oss = "ext-oss-120b", qwen = "ext-qwen35-397b";
const plans = ids.map((id, i) => ({
  id, price_cents:[0, 100, 500, 1999, 10000][i], credit_cents:[7, 43, 216, 1080, 8000][i], months:i === 1 ? 12 : 1,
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
    context:131072, vision:false, min_plan:"plus", plan_ids:["plus", "pro", "max"]},
  {...rates, id:qwen, label:"Qwen3.5 397B", provider:"ovh", remote_model:"Qwen3.5-397B-A17B",
    context:65536, vision:true, min_plan:"max", plan_ids:["max"]},
]};

async function check(browser, lang, width, colorScheme) {
  const phone = width < 600;
  const page = await browser.newPage({viewport:{width, height:phone ? 770 : 920}, locale:lang, colorScheme,
    isMobile:phone, hasTouch:phone, serviceWorkers:"block"});
  page.setDefaultTimeout(10000);
  const errors = [], writes = [];
  let stored = structuredClone(book), collateral = false;
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({lang})), lang);
  await page.route("**/*", route => {
    const req = route.request(), url = new URL(req.url()), file = url.pathname;
    const reject = () => { errors.push(req.method() + " " + req.url()); return route.abort(); };
    const send = json => route.fulfill({json});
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
    if (req.method() !== "GET") return reject();
    if (file === "/admin") return route.fulfill({path:path.join(root, "admin/index.html")});
    if (file.startsWith("/admin/assets/")) return route.fulfill({path:path.join(root, "admin", path.basename(file))});
    if (file.startsWith("/static/")) return route.fulfill({path:path.join(root, file)});
    if (file === "/api/admin/session") return send({signed_in:true});
    if (file === "/api/admin/overview") return send({counts:{users:40, active_7d:18, active_today:6}});
    if (file === "/api/admin/subscriptions")
      return send({ok:true, plans:accounts, today:{active:6, messages:12, agent:2}, daily:[]});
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
  await el("#sub-models-pro").evaluate(e => e.scrollIntoView({block:"center"}));
  await shot("cards");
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
