// Local demo, synthetic roles and delayed plan information. Read-only public comparison.
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require("playwright");
const { navTo } = require("./nav-ui");
const url = new URL(process.env.BIRD_URL || "http://127.0.0.1:9461/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(url.hostname));
const pricing = {
  models: [{ id: "bird35", label: "Bird35B", min_plan: "free" },
    { id: "ext-orange", label: "Mandarine", min_plan: "plus", plan_ids: ["plus", "max"] }],
  plans: [
    { id:"free", price_cents:0, months:1, workspaces:0, examples:{ reports:3 } },
    { id:"essential", price_cents:125, months:12, workspaces:1, examples:{ reports:51, images:9 } },
    { id:"plus", price_cents:765, months:1, workspaces:2, examples:{ reports:111, images:24, edits:11 } },
    { id:"pro", price_cents:2199, months:1, workspaces:4, examples:{ reports:1111, edits:99 } },
    { id:"max", price_cents:9900, months:1, workspaces:6, examples:{ reports:2222, images:231, edits:122 } },
  ],
  image_model:"BirdImage v1", provider:"private-label", credit_cents:987654, cost_input_micros:987655,
};
async function scenario(browser, lang, width, role, scope) {
  const en = lang === "en", phone = width < 600, max = role === "max";
  const page = await browser.newPage({ viewport:{ width, height:phone ? 740 : 850 },
    isMobile:phone, hasTouch:phone, colorScheme:phone ? "dark" : "light", locale:lang, reducedMotion:"reduce" });
  page.setDefaultTimeout(14000);
  const errors = [], writes = [], reads = [];
  const published = structuredClone(pricing);
  let failed = false, calls = 0;
  const account = role && { name:"Camille", email:"camille@example.test", tier:role === "free" ? "free" : "pro" };
  const usage = { month:"2026-12", percent:30, version:4, simulation:true };
  const quota = account && { tier:account.tier, scope, reset_in:3600, plan:{ id:role, tier:account.tier,
    name:max ? "Max" : role === "pro" ? "Premium" : "Free", price_cents:pricing.plans.find(p => p.id === role).price_cents },
    messages:{ used:scope ? 101 : 12, remaining:scope ? 0 : 89, limit:101 }, agent:{ used:0, limit:9 } };
  const click = el => phone ? el.tap() : el.press("Enter");
  const shot = async name => {
    if (process.env.SHOTS) await page.screenshot({ animations:"disabled", path:path.join(process.env.SHOTS,
      ["offers", role, lang, width, name].join("-") + ".png") });
  };
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed:true })), lang);
  await page.route("**/*", route => {
    const req = route.request(), u = new URL(req.url());
    if (u.origin !== url.origin) return route.abort();
    const reply = (json, status = 200) => route.fulfill({ json, status });
    if (u.pathname === "/api/auth/me") return reply({ enabled:true, account, quota });
    if (u.pathname === "/api/health") return reply({ modes:{ server:true }, default_mode:"server", accounts:true,
      site_url:"/a-propos/", model_state:"ready", monthly_tracking:true, bird_local:false });
    if (u.pathname === "/api/birdcloud/usage") return reply({ ok:true, account, usage });
    if (u.pathname === "/api/birdcloud/pricing") {
      reads.push(req.method());
      if (failed) return reply({ ok:true, pricing:{ ...pricing, plans:pricing.plans.slice(1) } });
      return reply({ ok:true, pricing:published });
    }
    if (u.pathname === "/api/chat") {
      calls++;
      if (max) {
        usage.percent = 100;
        return reply({ detail:{ code:"monthly_limit_reached", cloud_usage:usage } }, 429);
      }
      quota.plan.access = { files:false };
      return reply({ detail:{ code:"plan_restricted", feature:"files", quota } }, 403);
    }
    if (req.method() !== "GET" && u.pathname.startsWith("/api/")) writes.push(u.pathname);
    return route.continue();
  });
  const input = page.locator("#composer-input");
  const modal = page.locator("#upgrade-panel");
  const detail = modal.locator(".upgrade-detail");
  const fits = async () => assert.ok(await modal.evaluate(el =>
    el.scrollWidth <= el.clientWidth + 1 && el.getBoundingClientRect().right <= innerWidth + 1));
  try {
    await page.goto(url.href);
    if (!account) {
      await navTo(page, "#nav-account");
      await page.locator("#account-panel[open]").waitFor();
      assert.equal(await page.locator('[data-act="upgrade"]').count(), 0);
      assert.deepEqual(reads, []);
      return;
    }
    const token = "Synthèse de la réunion";
    await input.fill(token);
    if (scope) {
      const card = page.locator('#quota-card[data-scope="' + scope + '"]');
      await card.waitFor();
      const action = card.locator('[data-act="upgrade"]');
      if (scope === "address") {
        assert.equal(await action.count(), 0);
        assert.deepEqual(reads, []);
      } else {
        await click(action);
        await detail.waitFor();
        await fits();
        assert.equal(await modal.locator(".upgrade-list label:has(small)").getAttribute("data-offer"), role);
        assert.equal(await detail.locator("h3").textContent(), "Max");
        await page.keyboard.press("Escape");
        await modal.waitFor({state:"detached"});
        assert.equal(await input.inputValue(), token);
        assert.deepEqual(reads, ["GET"]);
      }
      assert.equal(calls, 0);
      assert.deepEqual(writes, []);
      assert.deepEqual(errors, []);
      return;
    }
    const meter = page.locator(phone ? "#monthly-top" : "#monthly-badge");
    await click(meter);
    await page.locator("#account-panel .use-month [aria-valuenow='30']").waitFor();
    assert.deepEqual(reads, []);
    const action = page.locator('#account-panel [data-act="upgrade"]');
    assert.equal(await action.innerText(), max ? en ? "View plans" : "Voir les offres" : en ? "Upgrade" : "Mettre à niveau");
    await shot("account");
    await click(action);
    await detail.waitFor();
    await fits();
    assert.deepEqual(reads, ["GET"]);
    assert.match(await modal.innerText(), en ? /Subscriptions are coming soon/ : /Souscription à venir/);
    const target = await modal.locator("a").getAttribute("href");
    assert.equal(target, en ? "/a-propos/en/#pricing" : "/a-propos/#tarifs");
    assert.equal(await modal.locator("input").count(), 5);
    assert.deepEqual(await modal.locator(".upgrade-list small").allTextContents(), [en ? "Current" : "Actuel"]);
    assert.equal(await modal.locator(".upgrade-list label:has(small)").getAttribute("data-offer"), role);
    await shot("plans");
    if (phone) await modal.locator("select").selectOption("essential");
    else await modal.locator('input[value="essential"]').press("Space");
    assert.match(await detail.innerText(), en ? /€15\s*\/ year/ : /15\s*€\s*\/ an/);
    assert.match(await detail.innerText(), en ? /€1\.25\s*\/ month/ : /1,25\s*€\s*\/ mois/);
    if (phone) await modal.locator("select").selectOption("plus");
    else await modal.locator('input[value="essential"]').press("ArrowDown");
    await detail.getByText(/Mandarine/).waitFor();
    assert.match(await detail.innerText(), /BirdImage v1 \+ BirdCloud/);
    assert.doesNotMatch(await modal.textContent(), /private-label|987654|987655/);
    await fits();
    await shot("plus");
    // Publish in another admin tab. Keep the selected plan, composer and contract.
    published.models[1].label = "Orange";
    published.plans[2].price_cents = 889;
    await page.evaluate(() => {
      const channel = new BroadcastChannel("bird.catalogue");
      channel.postMessage("changed");
      channel.close();
    });
    await detail.getByText(/Orange/).waitFor();
    assert.match(await detail.innerText(), /8[,.]89/);
    assert.equal(await modal.locator("select").inputValue(), "plus");
    assert.equal(await modal.locator(".upgrade-list label:has(small)").getAttribute("data-offer"), role);
    assert.equal(await input.inputValue(), token);
    published.models[1].label = "Mandarine";
    await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    await detail.getByText(/Mandarine/).waitFor();
    if (phone) await modal.locator("select").selectOption("pro");
    else await modal.locator('input[value="plus"]').press("ArrowDown");
    assert.doesNotMatch(await detail.innerText(), /Mandarine/);
    await page.keyboard.press("Escape");
    await modal.waitFor({state:"detached"});
    assert.ok(await action.evaluate(el => document.activeElement === el));
    await page.keyboard.press("Escape");
    assert.equal(await input.inputValue(), token);
    if (!max) {
      await page.setInputFiles("#file-input", { name:"note.txt", mimeType:"text/plain", buffer:Buffer.from("Note") });
      await page.locator("#attachments .att-tray .att-card").waitFor();
    }
    await click(page.locator("#btn-send:enabled"));
    const refusal = page.locator((max ? "#model-status" : "#send-why") + ' [data-act="upgrade"]');
    await refusal.waitFor();
    await shot("refusal");
    failed = true;
    await click(refusal);
    await modal.locator(".upgrade-body button").waitFor();
    assert.doesNotMatch(await modal.innerText(), /€|Mandarine/);
    failed = false;
    await click(modal.locator(".upgrade-body button"));
    await detail.waitFor();
    await click(modal.locator(".modal-head button"));
    assert.deepEqual(reads, ["GET", "GET", "GET", "GET", "GET"]);
    assert.equal(await input.inputValue(), token);
    if (!max) assert.equal(await page.locator("#attachments .att-tray .att-card").count(), 1);
    assert.equal(calls, 1);
    assert.deepEqual(writes, []);
    assert.deepEqual(errors, []);
  } finally { await page.close(); }
}

(async () => {
  const browser = await chromium.launch({ executablePath:process.env.BROWSER_PATH || process.env.CHROME || undefined });
  try {
    for (const args of [["fr",1280,"free"],["en",360,"max"],["fr",320,"free"],["en",1024,"max"],["fr",1024,null],
        ["fr",360,"pro","messages"],["en",1280,"pro","address"]]) {
      console.log("Compare", ...args);
      await scenario(browser, ...args);
    }
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
