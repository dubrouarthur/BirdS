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
    { id: "free", price_cents: 0, credits: 20, months: 1 },
    { id: "essential", price_cents: 100, credits: 120, months: 12 },
    { id: "plus", price_cents: 500, credits: 600, months: 1 },
    { id: "pro", price_cents: 1999, credits: 3000, months: 1 },
  ];
  let stored = { version: 1, published: false, input_micros: 360000, output_micros: 2160000, topup_cents: 500, plans };
  const writes = [], errors = [], accountWrites = [];
  let unavailable = true, mismatch = false, belowFloor = false;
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
    if (file === "/api/admin/overview") return send({ counts: { users: 1, active_7d: 1, active_today: 1, beta: 0 } });
    if (file !== api && req.method() !== "GET") {
      accountWrites.push(file);
      return route.abort();
    }
    if (file === "/api/admin/subscriptions") return send({ ok: true, plans: [
      { id:"free", tier:"free", name:"Free", price_cents:0, status:"active", version:2, members:0, messages:50, agent:10 },
      { id:"legacy", tier:"free", name:"Essential", price_cents:100, status:"active", version:1, members:0, messages:20, agent:5 },
      { id:"plus", tier:"free", name:"Plus", price_cents:500, status:"archived", version:4, members:0, messages:200, agent:20 },
      { id:"pro", tier:"pro", name:"Business", price_cents:2500, status:"active", version:7, members:1, messages:550, agent:70,
        access:{ studio:false, max_reflexion:"faucon", images:3 } },
    ], today: { active:1, messages:1, agent:0 }, daily: [] });
    if (file !== api) return route.abort();
    if (req.method() === "POST") {
      const body = req.postDataJSON();
      writes.push(body);
      assert.equal(req.headers()["x-bird-admin"], "1");
      if (body.version !== stored.version) return route.fulfill({ status:409, json:{ detail:{code:"conflict"} } });
      if (belowFloor) return route.fulfill({ status:422, json:{ detail:{code:"margin"} } });
      if (mismatch) return send({ ok:true, pricing:{...stored, ...body, input_micros:1, version:body.version + 1} });
      if (!unavailable) stored = { ...stored, ...body, version: body.version + 1 };
    }
    if (unavailable) return route.fulfill({ status:503, json:{ detail:{code:"unavailable"} } });
    return send({ ok:true, pricing:stored });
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
    if (process.env.SHOTS) {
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
  await press(".sub-cloud-compare summary");
  const matched = el(".sub-cloud-compare li .sub-status");
  assert.deepEqual(await matched.allTextContents(), lang === "fr"
    ? ["Même prix","Offre absente","Offre inactive","Écart de prix"]
    : ["Same price","Missing plan","Inactive plan","Price differs"]);
  if (phone) await page.evaluate(() => window.scrollTo(0, 0)); // Keep the sticky header at the top in full-page captures.
  else await el(".sub-cloud-compare").evaluate(e => e.scrollIntoView({block:"start"}));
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
  assert.equal(await el("#sub-messages").inputValue(), "550");
  await page.keyboard.press("Escape");
  await closed();
  assert.deepEqual(accountWrites, []);
  assert.equal(writes.length, 0);
  await press("#cloud-edit");
  assert.equal(await el("#cloud-input").inputValue(), lang === "fr" ? "0,36" : "0.36");
  assert.match(await el("#cloud-sample").innerText(), /0[.,]90/);
  assert.deepEqual((await el(".sub-cloud-stats dd").allTextContents()).map(s=>s.replace(/[^\d]/g,"")),["6136","6136","6394"]);
  await shot("rates");
  await press(".sub-cloud-margins summary");
  assert.ok(await el(".sub-cloud-margins details[open] p").first().isVisible());
  await press(".sub-cloud-margins summary");
  await el("#cloud-input").fill("0.0000001");
  await save();
  assert.ok(await alert.isVisible());
  await el("#cloud-input").fill("0,123456");
  await el("#cloud-topup").fill("0.009");
  await save();
  assert.equal(writes.length,0);
  await el("#cloud-topup").fill("4,50");
  assert.match(await el("#cloud-sample").innerText(), /0[.,]663456/);
  await el("#cloud-publish").check();
  await save();
  assert.equal(writes.length,0);
  assert.equal(await el("#dlg-confirm-title").count(),0);
  assert.match(await el("#cloud-warning").innerText(),/0[.,]347939/);
  await shot("margin-warning");
  await el("#cloud-topup").fill("1");
  assert.doesNotMatch(await el("#cloud-warning").innerText(),/Infinity|∞/);
  await el("#cloud-topup").fill("4,50");
  await el("#cloud-publish").uncheck();
  unavailable = true;
  await save();
  await el("#sub-save:enabled").waitFor();
  assert.equal(await el("#cloud-input").inputValue(), "0,123456");
  assert.ok(await alert.isVisible());
  unavailable = false;
  await save();
  await closed();
  assert.deepEqual(writes.at(-1), {version:1, published:false, input_micros:123456, output_micros:2160000, topup_cents:450});
  assert.ok(await el("#cloud-edit").evaluate(e => document.activeElement === e));
  assert.ok(await el("#cloud-pricing .error").isVisible());
  await press("#cloud-edit");
  await el("#cloud-input").fill("0,403456");
  await press(".sub-cloud-plans summary");
  assert.ok(await el("#cloud-free-price").isDisabled());
  await el("#cloud-essential-price").fill("1.29");
  assert.match(await el(".sub-cloud-plans output").innerText(), /15[.,]48/);
  await el("#cloud-plus-credits").fill("1000001");
  await save();
  assert.equal(writes.length, 2);
  assert.ok(await alert.isVisible());
  await el("#cloud-plus-credits").fill("1000000");
  await el("#cloud-publish").check();
  await save();
  assert.equal(writes.length, 2);
  assert.match(await el("#cloud-warning").innerText(),/Plus/);
  await el("#cloud-plus-credits").fill("730");
  assert.ok(await el("#cloud-warning").isHidden());
  await el("#cloud-essential-price").scrollIntoViewIfNeeded();
  await shot("bundles");
  await save();
  await el("#dlg-confirm-title").waitFor();
  assert.match(await el("#dlg-confirm-body").innerText(), /730/);
  await shot("publish");
  await page.keyboard.press("Escape");
  assert.equal(writes.length,2);
  assert.equal(await el("#cloud-plus-credits").inputValue(), "730");
  // A concurrent edit changes an untouched price and allowance. Keep both when merging.
  stored.version++;
  stored.plans[3].credits = 4500;
  stored.output_micros = 2111111;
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
  assert.equal(await el("#cloud-plus-credits").inputValue(), "730");
  assert.equal(await el("#cloud-pro-credits").inputValue(), "4500");
  await shot("review");
  belowFloor = true;
  await save();
  await confirm();
  await alert.waitFor();
  assert.match(await alert.innerText(),/60/);
  assert.equal(await el("#cloud-plus-credits").inputValue(),"730");
  belowFloor = false;
  await save();
  await confirm();
  await closed();
  assert.deepEqual(writes.at(-1), { version:3, published:true, input_micros:403456, output_micros:2111111, topup_cents:450,
    plans:plans.map(plan => ({ ...plan, ...(plan.id==="plus" ? { credits:730 } : plan.id==="essential" ? { price_cents:129 } : {}) })) });
  assert.ok(await el("#cloud-pricing .active").isVisible());
  assert.equal(await el("#cloud-pricing .error").count(),0);
  assert.ok(await el(".sub-cloud-compare[open]").isVisible());
  await press("#cloud-offer-essential");
  assert.equal(await el("#sub-price").inputValue(), lang === "fr" ? "1,29" : "1.29");
  await page.keyboard.press("Escape");
  await closed();
  assert.deepEqual(accountWrites, []);
  await press("#cloud-edit");
  await el("#cloud-input").fill("0.07");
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
  assert.ok(!("plans" in writes.at(-1)));
  assert.ok(await el("#cloud-pricing .draft").isVisible());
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
