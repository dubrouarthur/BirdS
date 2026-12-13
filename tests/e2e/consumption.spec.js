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
  await toggle();
  await panel.waitFor({ state: "hidden" });
  await panel.locator(".acct-usage").waitFor({ state: "detached" });
  assert.doesNotMatch(await panel.textContent(), /Private|453|BirdStudio/);
  // Sign out the current session, then open the form as a visitor. No account data may be reused.
  if (mode === "switch") {
    await open();
    mode = "logout";
    await toggle();
    await panel.waitFor({ state: "hidden" });
  }
  await page.waitForFunction(() => !document.getElementById("nav-account")?.classList.contains("is-member"));
  const before = historyRequests;
  if (mobile) await page.locator("#btn-menu").tap();
  await navTo(page, "#nav-account");
  await panel.locator(".use-visitor").waitFor();
  assert.match(await panel.innerText(), lang === "en" ? /Signed out/ : /Non connecté/);
  assert.match(await panel.locator(".use-visitor").innerText(), /Messages 0\/10\s+Missions 0\/2/);
  assert.doesNotMatch(await panel.innerText(), /Private|453|BirdStudio|Premium|€/);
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
    browser = await chromium.launch({ executablePath: process.env.CHROME || undefined });
    for (const mobile of [false, true]) {
      await journey(browser, mobile, "fr", "light");
      await journey(browser, mobile, "en", "dark");
    }
  } finally {
    await browser?.close();
    server.kill();
  }
})();
