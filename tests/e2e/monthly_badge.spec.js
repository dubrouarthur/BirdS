// node tests/e2e/monthly_badge.spec.js — real local chat, synthetic account, usage and streaming answers.
const { chromium } = require("playwright");
const { spawn } = require("node:child_process");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { setTimeout: wait } = require("node:timers/promises");
const root = path.resolve(__dirname, "../..");
const port = process.env.MONTHLY_BADGE_PORT || "19146";
const base = new URL("http://127.0.0.1:" + port + "/");
const shots = process.env.SHOTS;
if (shots) fs.mkdirSync(shots, { recursive: true });

async function journey(browser, width) {
  const phone = width < 900;
  const lang = phone ? "en" : "fr";
  const theme = phone ? "dark" : "light";
  const page = await browser.newPage({ viewport: { width, height: phone ? 740 : 880 },
    isMobile: phone, hasTouch: phone, colorScheme: theme, reducedMotion: "reduce" });
  page.setDefaultTimeout(10000);
  const account = { email: "bird@example.test", tier: "pro", name: "Camille Démo" };
  const quota = { tier:"pro", warn_at:3, reset_in:3600, messages:{ used:999, remaining:1, limit:1000 },
    agent:{ used:3, remaining:97, limit:100 } };
  const usage = { month: "2026-12", version: 3, percent: 0, simulation: true,
    credit_cents: 50001, tokens: 90002, provider: "private-backend" };
  const errors = [], summaries = [], posts = [];
  let beforeStyles = null, delayed = false;
  let details = 0, wrongOwner = false, signedOut = false;
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/*", async route => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== base.origin) return route.abort();
    if (url.pathname.endsWith("/monthly-badge.css") && width === 320) {
      await wait(400);
      beforeStyles = await page.locator("#monthly-badge, #monthly-top, #monthly-plan").count();
      return route.continue();
    }
    if (url.pathname === "/api/auth/me") return route.fulfill({ json: {
      enabled: true, account: signedOut ? null : account, quota: signedOut ? null : quota,
    } });
    if (url.pathname === "/api/auth/logout") {
      assert.equal(request.method(), "POST");
      signedOut = true;
      return route.fulfill({ json: { ok: true } });
    }
    if (url.pathname === "/api/health") return route.fulfill({ json: { modes: { server: true },
      default_mode: "server", model_state: "ready", model_choice: false, models_off: false,
      accounts: true, bird_local: false, monthly_tracking: true, session_panel: width === 320 ? "1" : "0" } });
    if (url.pathname === "/api/birdcloud/usage") {
      assert.equal(request.method(), "GET");
      if (!phone && !delayed && posts.length === 1 && url.searchParams.get("summary") === "true") {
        delayed = true;
        return route.fulfill({ json:{ ok:true, account, usage:{ ...usage, percent:0, incomplete:false } } });
      }
      if (url.searchParams.get("summary") === "true") summaries.push(usage.percent);
      else details++;
      const owner = wrongOwner ? "different@example.test" : account.email;
      return route.fulfill({ json: { ok: true, account: { email: owner }, usage } });
    }
    if (url.pathname === "/api/session/state") return route.fulfill({ json: {
      v: 1, environment: { etag: "e1", name: "Shared", kind: "shared", mode: "online", state: "ready" },
    } });
    if (url.pathname !== "/api/chat") return route.continue();
    assert.equal(request.method(), "POST");
    posts.push(request.postDataJSON().messages.at(-1).content);
    usage.percent = [38, 100, 79][posts.length - 1];
    usage.incomplete = posts.length === 1;
    wrongOwner = posts.length === 3;
    // The tightest header includes Session and Deliverables next to the usage button.
    const files = width === 320 ? [{ name: "report.txt", mime: "text/plain", data: "SGVsbG8=", size: 5 }] : [];
    const events = [
      ...(files.length ? [{ type: "step", tool: "write_file", index: 0, info: { engine: true },
        arguments: { file_path: "report.txt" }, status: "done" }] : []),
      { type: "answer", content: "OK " + posts.length, sources: [], files, widgets: [] },
      { type: "usage", model: "bird", prompt_tokens: 40, completion_tokens: 5, seconds: 0.6 },
      { type: "done" },
    ];
    return route.fulfill({ contentType: "text/event-stream",
      body: events.map(event => "data: " + JSON.stringify(event) + "\n\n").join("") });
  });
  await page.addInitScript(prefs => localStorage.setItem("bird.prefs", JSON.stringify(prefs)),
    { lang, theme, welcomed: true });
  const badge = page.locator("#monthly-badge"), top = page.locator("#monthly-top");
  const panel = page.locator("#account-panel"), input = page.locator("#composer-input");
  const activate = el => phone ? el.tap() : el.press("Enter");
  const privateData = /cr[ée]dits?|jetons?|tokens?|50001|90002|€|private-backend|hugging.?face|different@/i;
  async function check(button, value) {
    const percent = new RegExp("\\b" + value + "\\s*%");
    await button.waitFor();
    await page.waitForFunction(({ id, value }) => {
      const el = document.getElementById(id);
      const match = new RegExp("\\b" + value + "\\s*%");
      return el && match.test(el.title) && match.test(el.getAttribute("aria-label"));
    }, { id: button === badge ? "monthly-badge" : "monthly-top", value });
    await (button === badge ? top : badge).waitFor({ state: "hidden" });
    assert.equal(await button.evaluate(el => el.tagName), "BUTTON");
    const label = await button.getAttribute("aria-label");
    assert.match(label, phone ? /Monthly usage/i : /Consommation du mois/i);
    assert.match(label, percent);
    if (value === 38) assert.match(label, phone ? /Partial estimate/ : /Estimation partielle/);
    assert.match(await button.getAttribute("title"), percent);
    assert.equal(await button.innerText(), button === badge ? "Premium" : phone ? "This month" : "Ce mois");
    assert.doesNotMatch(await button.innerText(), /%/);
    const meter = await button.evaluate(el => ({
      fraction: getComputedStyle(el).getPropertyValue("--fraction").trim(),
      fill: parseFloat(getComputedStyle(el, "::before").width),
      track: parseFloat(getComputedStyle(el, "::after").width),
    }));
    assert.equal(meter.fraction, String(value / 100));
    assert.ok(meter.track > 0 && Math.abs(meter.fill - meter.track * value / 100) < 1,
      "usage bar width must reflect the current reading");
    assert.doesNotMatch(await button.evaluate(el => [el.innerText, el.title, el.ariaLabel].join(" ")), privateData);
    if (button === badge) {
      assert.match(label, /Premium/);
      assert.equal(await page.locator("#monthly-plan").innerText(), "Premium");
      const name = await page.locator("#side-profile-name").boundingBox();
      const plan = await page.locator("#monthly-plan").boundingBox();
      assert.ok(Math.abs(name.x - plan.x) < 2 && name.y + name.height <= plan.y + 1,
        "plan label and bar should align below the name");
      assert.ok(meter.track >= 60 && !/Ce mois|This month/.test(await button.innerText()));
      assert.match(await page.locator("#side-profile-name").innerText(), /Camille Démo/);
    }
    assert.ok(await button.evaluate(el => {
      const r = el.getBoundingClientRect();
      return r.left >= -1 && r.right <= innerWidth + 1 && r.top >= -1 && r.bottom <= innerHeight + 1 &&
        r.width >= 40 && r.height >= 40 && el.scrollWidth <= el.clientWidth + 1;
    }), "clipped usage control at " + width);
  }
  async function shot(label) {
    const fits = await page.locator("header.top").evaluate(el => {
      const visible = [...el.children].map(c => c.getBoundingClientRect()).filter(r => r.width && r.height);
      return el.scrollWidth <= el.clientWidth + 1 && document.documentElement.scrollWidth <= innerWidth + 1 &&
        visible.every(r => r.left >= -1 && r.right <= innerWidth + 1);
    });
    assert.ok(fits, "header overflow at " + width + " on " + label);
    if (shots) await page.screenshot({ animations: "disabled",
      path: path.join(shots, ["monthly", width, lang, theme, label].join("-") + ".png") });
  }
  async function open(button, value) {
    const reads = details;
    await activate(button);
    await panel.locator('.use-month [aria-valuenow="' + value + '"]').waitFor();
    assert.ok(details > reads, "the account should fetch the full breakdown on demand");
    assert.doesNotMatch(await panel.innerText(), privateData);
    await page.keyboard.press("Escape");
    await panel.waitFor({ state: "hidden" });
  }
  async function send(text, index) {
    await input.fill(text);
    await activate(page.locator("#btn-send:enabled"));
    await page.locator("#conversation:not(.is-busy) .turn-bird .md").filter({ hasText: "OK " + index }).waitFor();
    assert.equal(posts.length, index);
    assert.equal(posts.at(-1), text);
  }

  await page.goto(base.href);
  await check(phone ? top : badge, 0);
  if (width === 320) assert.equal(beforeStyles, 0, "no unstyled usage controls during a slow CSS download");
  assert.ok(summaries.includes(0));
  assert.equal(await page.locator(".dock-note.is-quota").count(), 0, "no competing daily message meter");
  assert.equal(details, 0);
  await shot("zero");
  await open(phone ? top : badge, 0);
  const initialDetails = details;
  await send(phone ? "Summarize the logistics committee actions for the next board meeting." :
    "Résume les actions du comité logistique pour la prochaine réunion de direction.", 1);
  await check(phone ? top : badge, 38);
  assert.ok(summaries.includes(38));
  assert.equal(delayed, !phone);
  assert.equal(details, initialDetails);
  if (width === 320) {
    await page.locator("#btn-session").waitFor();
    await page.locator("#btn-deliverables").waitFor();
  }
  await shot("updated");
  if (phone) await activate(page.locator("#btn-menu"));
  await check(badge, 38);
  await shot("sidebar");
  if (phone) {
    await open(badge, 38);
    if (await page.locator("body.side-open").count()) await activate(page.locator("#btn-side-close"));
  } else {
    await activate(page.locator("#btn-side-close"));
    await check(top, 38);
    await open(top, 38);
  }
  await check(top, 38);
  await send(phone ? "Which actions are most urgent?" : "Quelles actions sont prioritaires ?", 2);
  await check(top, 100);
  assert.ok(summaries.includes(100));
  await shot("full");
  // Tracking is indicative only. A 100% reading must not disable the composer, and a response for
  // a different account must replace neither the current identity nor its reading with someone else's.
  await send(phone ? "Add the dates." : "Ajoute les dates.", 3);
  await page.waitForFunction(() => {
    const b = document.getElementById("monthly-top");
    return b && /indisponible|unavailable/i.test(b.getAttribute("aria-label"));
  });
  assert.ok(summaries.includes(79));
  for (const button of [badge, top]) {
    const content = await button.evaluate(el => [el.innerText, el.title, el.getAttribute("aria-label")].join(" "));
    assert.doesNotMatch(content, /[\d%]/);
    assert.doesNotMatch(content, privateData);
    assert.ok(await button.evaluate(el => el.classList.contains("no-reading")));
  }
  await shot("unavailable");
  await activate(page.locator("#btn-menu"));
  await badge.waitFor();
  await shot("sidebar-unavailable");
  assert.equal(await badge.evaluate(el => getComputedStyle(el, "::after").visibility), "hidden");
  await activate(page.locator("#side-profile"));
  await page.locator("#nav-signout").waitFor();
  await activate(page.locator("#nav-signout"));
  await page.locator("#nav-account.is-member").waitFor({ state: "detached" });
  await page.locator("#monthly-badge, #monthly-top, #monthly-plan").first().waitFor({ state: "detached" });
  assert.ok(signedOut);
  assert.doesNotMatch(await page.locator(".side-foot").innerText(), /Camille Démo|Premium/);
  await shot("signed-out");
  assert.deepEqual(errors, []);
  await page.close();
  console.log("monthly", width, lang, theme, posts.length, "turns");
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
    for (const width of [1280, 320, 360]) await journey(browser, width);
  } finally {
    await browser?.close();
    server.kill();
  }
})();
