// node tests/e2e/consumption.spec.js — real local chat, synthetic account and quota responses.
const { chromium } = require("playwright");
const { navTo } = require("./nav-ui");
const { spawn } = require("node:child_process");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const { setTimeout: wait } = require("node:timers/promises");
const root = path.resolve(__dirname, "../..");
const port = process.env.CONSUMPTION_PORT || "19143";
const base = "http://127.0.0.1:" + port + "/";
const shots = process.env.SHOTS;
if (shots) fs.mkdirSync(shots, { recursive: true });

async function monthly(browser, mobile, lang, colorScheme, managed, free = false) {
  const name = [free ? "free" : managed ? "managed" : "tracking", mobile ? "phone" : "desk", lang, colorScheme].join("-");
  console.log(name);
  const page = await browser.newPage({ viewport: mobile ? { width: 320, height: 740 } : { width: 1280, height: 880 },
    isMobile: mobile, hasTouch: mobile, colorScheme, timezoneId: "America/New_York" });
  page.setDefaultTimeout(7500);
  const account = { email: "bird@example.test", tier: free ? "free" : "pro" };
  const quota = { plan:{ id:account.tier, tier:account.tier, name:free ? "Free" : "Premium", price_cents:free ? 0 : 1790 },
    messages: { used: 36, limit: 1000 }, agent: { used: 3, limit: 100 } };
  if (mobile && !free) Object.assign(quota.plan, { id: "essential", name: "Essentiel", price_cents: lang === "en" ? 199 : 100 });
  const usage = { month: "2026-12", percent: 0.14, simulation: true, version: 3 };
  const images = { label: "BirdImage v1", count: 3, enabled: true, percent: 0.08, incomplete: false,
    credit_cents: 50001, tokens: 90002 };
  const errors = [];
  let mode = "ok", requests = 0, history = 0;
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/*", async r => {
    const url = new URL(r.request().url());
    if (url.origin !== new URL(base).origin) return r.abort();
    if (url.pathname === "/api/auth/me") return r.fulfill({ json: { enabled: true, account, quota } });
    if (url.pathname === "/api/health") {
      const fields = managed ? { cloud_usage: { ...usage, percent: 23 } } : { monthly_tracking: true };
      return r.fulfill({ json: { modes: { server: true }, default_mode: "server", model_state: "ready",
        model_choice: false, models_off: false, accounts: true, bird_local: false, ...fields } });
    }
    if (url.pathname === "/api/account/usage") {
      history++;
      return r.fulfill({ status: 503, json: { ok: false } });
    }
    if (url.pathname !== "/api/birdcloud/usage") return r.continue();
    if (url.searchParams.get("summary") === "true") return r.fulfill({ json: { ok: true,
      account: mode === "no-owner" ? null : account, usage: mode === "missing" ? null : usage } });
    requests++;
    if (mode === "error") return r.fulfill({ status: 503, json: { ok: false } });
    const owner = mode === "switch" ? { email: "other@example.test" } : mode === "no-owner" ? null : account;
    return r.fulfill({ json: { ok: true, account: owner, ...(!free && { images }),
      usage: mode === "missing" ? null : usage } });
  });
  await page.addInitScript(({ lang, theme }) =>
    localStorage.setItem("bird.prefs", JSON.stringify({ lang, theme, welcomed: true })), { lang, theme: colorScheme });
  await page.goto(base);
  const panel = page.locator("#account-panel");
  const meter = panel.locator(".use-month [role=progressbar]");
  const image = panel.locator(".use-images");
  const retry = panel.locator(".use-month button");
  const activate = el => mobile ? el.tap() : el.press("Enter");
  const open = async () => {
    if (mobile) await page.locator("#btn-menu").tap();
    await navTo(page, "#nav-account");
  };
  const close = async () => {
    await page.keyboard.press("Escape");
    await panel.waitFor({ state: "hidden" });
  };
  const shot = async label => {
    assert.ok(await panel.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
    if (shots) await page.screenshot({ animations: "disabled",
      path: path.join(shots, "consumption-" + name + "-" + label + ".png") });
  };
  await page.locator("#nav-account.is-member").waitFor({ state: "attached" });
  assert.equal(requests, 0);
  await open();
  await panel.locator('.use-month [aria-valuenow="0.14"]').waitFor();
  assert.equal(requests, 1);
  assert.match(await meter.getAttribute("aria-valuetext"), lang === "en" ? /0\.14%/ : /0,14\s*%/);
  assert.match(await meter.getAttribute("aria-label"), lang === "en" ? /Monthly usage/ : /Consommation du mois/);
  const text = await panel.innerText();
  assert.match(text, lang === "en" ? /December 2026/ : /décembre 2026/i);
  assert.match(text, /Estima/);
  if (free) assert.match(text, /varies with the model|varie selon le modèle/);
  assert.equal(await panel.locator(".use-limits,.use-today,.use-details").count(), 0);
  const en = lang === "en";
  assert.equal(await panel.locator(".use-plan strong").innerText(),
    free ? (en ? "Discovery" : "Découverte") : mobile ? (en ? "Essential" : "Essentiel") : "Premium");
  assert.equal((await panel.locator(".use-price").innerText()).replace(/\s/g, ""),
    free ? (en ? "€0/month" : "0€/mois") : mobile ? (en ? "€23.88/year" : "12€/an") : (en ? "€17.90/month" : "17,90€/mois"));
  assert.doesNotMatch(await panel.locator(".acct-usage").innerText(), /€/);
  assert.doesNotMatch(text, /36 (of|sur)|credits?|crédits?|tokens?|jetons?|50001|90002/i);
  assert.equal(await panel.getByRole("progressbar").count(), 1);
  assert.equal(await image.count(), free ? 0 : 1);
  if (free) {
    assert.doesNotMatch(text, /birdimage|images|undefined|null/i);
    await close();
    await page.close();
    return;
  }
  const sharedBalance = async () => {
    const summary = await panel.locator(".use-month").innerText();
    assert.equal(await image.innerText(), en ? "Text and images share one monthly balance." :
      "Le texte et les images utilisent le même solde mensuel.");
    assert.equal((summary.match(/%/g) || []).length, 1);
    assert.doesNotMatch(summary, /\d\s+images?\b|included in this total|dans ce total|birdimage|undefined|null/i);
    assert.equal(await panel.getByRole("progressbar").count(), 1);
  };
  await sharedBalance();
  await shot("month");
  assert.equal(history, 0);
  await close();
  images.count = 1;
  await open();
  await image.waitFor();
  await sharedBalance();
  await shot("one");
  await close();
  mode = "error";
  await open();
  await retry.waitFor();
  assert.equal(await meter.count(), managed ? 1 : 0);
  assert.equal(await image.count(), 0);
  assert.doesNotMatch(await panel.innerText(), /\b0\s*%|36 (of|sur)|30 derniers jours|Last 30 days/);
  assert.equal(await panel.locator(".use-limits,.use-today,.use-details").count(), 0);
  mode = "ok";
  Object.assign(usage, { percent: 100, incomplete: true });
  Object.assign(images, { count: null, percent: null, incomplete: true });
  await activate(retry);
  await panel.locator('.use-month [aria-valuenow="100"]').waitFor();
  assert.match(await panel.innerText(), /parti/i);
  await sharedBalance();
  await shot("missing");
  await close();
  usage.incomplete = false;
  Object.assign(images, { enabled: false, count: 7, percent: null, incomplete: true });
  await open();
  await image.waitFor();
  assert.match(await panel.innerText(), /parti/i);
  await sharedBalance();
  await close();
  Object.assign(images, { enabled: true, count: 0, percent: 0, incomplete: false });
  await open();
  await image.waitFor();
  await sharedBalance();
  await shot("zero");
  await close();
  const composer = page.locator("#composer-input");
  if (!managed) {
    await composer.fill("Bonjour");
    await page.locator('#btn-send[aria-disabled="true"]').waitFor();
    await page.locator("#model-status [data-check-model]").waitFor();
  }
  mode = "no-owner";
  await open();
  await retry.waitFor();
  assert.equal(await image.count(), 0);
  assert.equal(await meter.count(), managed ? 1 : 0);
  await close();
  if (!managed) {
    // A summary without an account cannot keep a previous balance locked.
    await page.locator('#btn-send:enabled:not([aria-disabled="true"])').waitFor();
    assert.equal(await composer.inputValue(), "Bonjour");
    await composer.fill("");
    mode = "missing";
    await open();
    await retry.waitFor();
    assert.equal(await meter.count(), 0);
    assert.equal(await image.count(), 0);
    mode = "ok";
    Object.assign(usage, { percent: 0, incomplete: false });
    await activate(retry);
    await panel.locator('.use-month [aria-valuenow="0"]').waitFor();
    await close();
  }
  mode = "switch";
  const reads = requests;
  await open();
  await panel.waitFor({ state: "hidden" });
  assert.equal(requests, reads + 1);
  assert.deepEqual(errors, []);
  await page.close();
}

async function journey(browser, mobile, lang, colorScheme) {
  const name = [mobile ? "phone" : "desk", lang, colorScheme].join("-");
  console.log(name);
  const page = await browser.newPage({
    viewport: mobile ? { width: 360, height: 780 } : { width: 1280, height: 880 },
    isMobile: mobile, hasTouch: mobile, colorScheme, timezoneId: "America/New_York",
  });
  page.setDefaultTimeout(30000);
  const panel = page.locator("#account-panel");
  const summary = panel.locator(".use-details summary");
  const errors = [], lazy = [];
  let historyRequests = 0, mode = "ok";
  const account = { email: "bird@example.test", tier: "pro", name: "Bird Studio" };
  const plan = { name: "Premium", id: "pro", tier: "pro", messages: 1000, agent: 100, price_cents: 1999 };
  const used = { messages: 453, agent: 39 };
  const counter = key => ({ limit: plan[key], used: used[key],
    remaining: plan[key] ? Math.max(0, plan[key] - used[key]) : null });
  const quota = () => ({
    tier: account.tier, plan, messages: counter("messages"), agent: counter("agent"),
    reset_at: Date.UTC(2026, 11, 13, 23) / 1000, reset_in: 3000,
  });
  const daily = Array.from({ length: 30 }, (_, i) => ({
    day: new Date(Date.UTC(2026, 11, i - 16)).toISOString().slice(0, 10),
    messages: i === 29 ? used.messages : ((i * 43) % 181) * 4,
    agent: i === 29 ? used.agent : (i * 7) % 18, active: i ? 1 : 0,
  }));
  page.on("pageerror", e => errors.push(e.message));
  page.on("console", e => { if (/Content Security Policy/i.test(e.text())) errors.push(e.text()); });
  page.on("request", r => { if (/\/consumption\.(css|js)/.test(r.url())) lazy.push(r.url()); });
  await page.route(url => !url.href.startsWith(base) || ["/api/auth/me", "/api/account/usage"].includes(url.pathname), route => {
    const url = route.request().url();
    if (!url.startsWith(base)) return route.abort();
    if (url === base + "api/auth/me") return route.fulfill({ json: {
      enabled: true, account: mode === "logout" ? null : account, quota: mode === "logout" ? null : quota(),
      offer: { messages: 100, agent: 10 },
    } });
    if (url !== base + "api/account/usage") return route.continue();
    historyRequests++;
    if (mode === "error") return route.fulfill({ status: 503, json: { ok: false } });
    if (mode === "logout") return route.fulfill({ status: 401, json: { ok: false } });
    if (mode === "switch") return route.fulfill({ json: {
      ok: true, daily, account: { email: "other@example.test" }, plan: { ...plan, name: "Private" },
    } });
    return route.fulfill({ json: { ok: true, account, plan, daily: mode === "partial" ? daily.slice(1) : daily } });
  });
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true })), lang);
  await page.goto(base, { timeout: 60000, waitUntil: "domcontentloaded" });
  await page.locator("#nav-account").waitFor({ state: "attached" });
  assert.equal(lazy.length, 0);
  const open = async () => {
    if (mobile) await page.locator("#btn-menu").tap();
    await navTo(page, "#nav-account");
    await summary.waitFor();
    await page.waitForFunction(() => getComputedStyle(document.querySelector(".use-today")).display === "grid");
  };
  const shot = async label => {
    await wait(210);
    assert.ok(await panel.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
    if (shots) await page.screenshot({ path: path.join(shots, "consumption-" + name + "-" + label + ".png") });
  };
  const toggle = () => mobile ? summary.tap() : summary.press("Enter");
  await open();
  assert.equal(historyRequests, 0);
  assert.ok(lazy.some(u => u.includes("consumption.js")) && lazy.some(u => u.includes("consumption.css")));
  const text = await panel.innerText();
  assert.match(text, /Premium/);
  assert.match(text, lang === "en" ? /€19\.99 \/ month/ : /19,99\s*€ \/ mois/);
  assert.match(text, lang === "en" ? /18:00/ : /18\s*h/);
  assert.match(text, /453 (of|sur) 1[\s,]000/);
  assert.match(text, /39 (of|sur) 100/);
  await shot("today");
  if (mobile) mode = "error";
  await toggle();
  if (mobile) {
    const retry = panel.locator(".use-result button");
    await retry.waitFor();
    mode = "ok";
    await retry.tap();
  }
  const slider = panel.locator("input[type=range]");
  await slider.waitFor();
  assert.match(await slider.getAttribute("aria-valuetext"), /13.*453.*39/);
  await slider.press("ArrowLeft");
  assert.match(await slider.getAttribute("aria-valuetext"), /12.*472/);
  assert.equal(await panel.locator(".use-bars > span").count(), 30);
  await shot("history");
  await toggle();
  await slider.waitFor({ state: "detached" });
  mode = "partial";
  await toggle();
  await panel.locator(".use-result button").waitFor();
  assert.equal(await slider.count(), 0);
  await page.keyboard.press("Escape");
  await panel.waitFor({ state: "hidden" });
  account.tier = "free";
  Object.assign(used, { messages: 48, agent: 3 });
  Object.assign(plan, { messages: 100, agent: 10, name: "Free", tier: "free", id: "free", price_cents: 0 });
  await open();
  assert.match(await panel.innerText(), /48 (of|sur) 100/);
  assert.match(await panel.innerText(), /3 (of|sur) 10/);
  assert.match(await panel.innerText(), lang === "en" ? /Free\s*€0 \/ month/ : /Free\s*0\s*€ \/ mois/);
  assert.doesNotMatch(await panel.innerText(), /Premium|453/);
  await shot("free");
  await page.keyboard.press("Escape");
  await panel.waitFor({ state: "hidden" });
  // Corner cases on the same tier: an administrator has changed the caps during the day.
  account.name = "BirdStudio".repeat(5);
  Object.assign(plan, { messages: 20, agent: 0 });
  await open();
  assert.match(await panel.innerText(), /3 · (Unlimited|Illimité)/);
  assert.match(await panel.innerText(), /48 (of|sur) 20/);
  const progress = panel.getByRole("progressbar");
  assert.equal(await progress.count(), 1);
  assert.equal(await progress.getAttribute("aria-valuenow"), "20");
  assert.match(await progress.getAttribute("aria-valuetext"), /48 (of|sur) 20/);
  await shot("changed-caps");
  mode = mobile ? "switch" : "logout";
  // A 401 now expires the whole document. A mismatched usage receipt
  // only closes the dialog until /me confirms the identity change.
  async function expire() {
    await Promise.all([page.waitForEvent("domcontentloaded"), toggle()]);
    await page.locator("#nav-account").waitFor({state:"attached"});
    assert.equal(await page.locator("#account-panel .acct-usage").count(), 0);
    assert.doesNotMatch(await page.locator("body").textContent(), /Private|453|BirdStudio/);
  }
  if (mode === "logout") await expire();
  else {
    await toggle();
    await panel.waitFor({ state: "hidden" });
    await panel.locator(".acct-usage").waitFor({ state: "detached" });
    assert.doesNotMatch(await panel.textContent(), /Private|453|BirdStudio/);
  }
  // Sign out the current session, then open the form as a visitor. No account data may be reused.
  if (mode === "switch") {
    await open();
    mode = "logout";
    await expire();
  }
  await page.waitForFunction(() => !document.getElementById("nav-account")?.classList.contains("is-member"));
  const before = historyRequests;
  if (mobile) await page.locator("#btn-menu").tap();
  await navTo(page, "#nav-account");
  await panel.locator(".use-visitor").waitFor();
  assert.match(await panel.innerText(), lang === "en" ? /Signed out/ : /Non connecté/);
  assert.equal(await panel.locator(".use-images").count(), 0);
  assert.match(await panel.locator(".use-visitor").innerText(), lang === "en" ? /Today's credits: 100% left\s*$/ : /Crédits du jour\s:\s100\s%\srestants\s*$/);
  assert.doesNotMatch(await panel.locator(".use-visitor").innerText(), /[Mm]ission/);
  assert.doesNotMatch(await panel.innerText(), /Private|453|BirdStudio|Premium|€|Messages/);
  assert.equal(await summary.count(), 0);
  assert.equal(historyRequests, before);
  await shot("visitor");
  assert.deepEqual(errors, []);
  await page.close();
}

(async () => {
  const server = spawn(process.env.PYTHON || path.join(root, ".venv/bin/python"),
    ["tests/fixtures/account_server.py", "--port", port], { cwd: root, stdio: "inherit" });
  let browser;
  try {
    for (let i = 0; i < 300; i++) {
      if (server.exitCode !== null) throw Error("Local server failed to start");
      if (await fetch(base + "api/health").then(r => r.ok).catch(() => false)) break;
      await wait(160);
    }
    browser = await chromium.launch({ executablePath: process.env.CHROME || process.env.BROWSER_PATH || undefined });
    await monthly(browser, true, "fr", "dark", false, true);
    await monthly(browser, false, "en", "light", false, true);
    for (const mobile of [false, true]) {
      await monthly(browser, mobile, "fr", mobile ? "light" : "dark", false);
      await monthly(browser, mobile, "en", mobile ? "dark" : "light", mobile);
      await journey(browser, mobile, "fr", "light");
      await journey(browser, mobile, "en", "dark");
    }
  } finally {
    await browser?.close();
    server.kill();
  }
})();
