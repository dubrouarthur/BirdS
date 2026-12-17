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
  let release;
  const queueGate = new Promise(resolve => { release = resolve; });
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
      const images = url.searchParams.get("summary") === "true" ? {} :
        { images: { label:"BirdImage v1", enabled:true, count:1, percent:0.5, incomplete:false } };
      return route.fulfill({ json: { ok: true, account: { email: owner }, usage, ...images } });
    }
    if (url.pathname === "/api/session/state") return route.fulfill({ json: {
      v: 1, environment: { etag: "e1", name: "Shared", kind: "shared", mode: "online", state: "ready" },
    } });
    if (url.pathname !== "/api/chat") return route.continue();
    assert.equal(request.method(), "POST");
    posts.push(request.postDataJSON().messages.at(-1).content);
    if (posts.length === 5) await queueGate;
    usage.percent = [38, 100, 100, 79, 99, 100, 15, 20][posts.length - 1];
    usage.incomplete = posts.length === 1;
    if (posts.length === 3 || posts.length === 6) return route.fulfill({ status:429,
      json:{ detail:{code:"monthly_limit_reached", cloud_usage:usage} } });
    wrongOwner = posts.length === 4;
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
    assert.equal(await button.innerText(), phone ? "This month" : "Ce mois");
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
      assert.ok(meter.track >= 60);
      const profile = await page.locator("#side-profile").boundingBox();
      const gauge = await badge.boundingBox();
      const caret = await page.locator(".side-profile-caret").boundingBox();
      assert.ok(profile.x + profile.width <= gauge.x && caret.x + caret.width <= gauge.x &&
        Math.abs(profile.y + profile.height / 2 - gauge.y - gauge.height / 2) < 2,
        "menu and meter have separate horizontal hit targets");
      assert.ok(plan.x + plan.width <= caret.x && name.x + name.width <= caret.x);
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
    assert.match(await panel.innerText(), phone ? /one monthly balance/ : /même solde mensuel/);
    assert.doesNotMatch(await panel.innerText(), /\b1\s+image\b|included in this total|dans ce total/i);
    assert.equal(await panel.getByRole("progressbar").count(), 1);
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
  const profile = page.locator("#side-profile");
  const menu = page.locator("#side-menu");
  const chevron = page.locator(".side-profile-caret");
  const box = await chevron.boundingBox();
  const point = [box.x + box.width / 2, box.y + box.height / 2];
  if (phone) await page.touchscreen.tap(...point);
  else await page.mouse.click(...point);
  await menu.waitFor();
  assert.ok(!await panel.isVisible());
  await shot("menu");
  await page.keyboard.press("Escape");
  await menu.waitFor({state:"hidden"});
  assert.ok(await profile.evaluate(el => document.activeElement === el));
  if (!phone) {
    await page.keyboard.press("Tab");
    assert.ok(await badge.evaluate(el => document.activeElement === el));
    await open(badge, 38);
    assert.ok(!await menu.isVisible());
  }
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
  const draft = phone ? "Add the dates." : "Ajoute les dates.";
  const status = page.locator("#model-status");
  await input.fill(draft);
  await input.press("Control+Enter");
  assert.equal(posts.length, 2);
  assert.equal(await input.inputValue(), draft);
  assert.equal(await page.locator("#btn-send").getAttribute("aria-disabled"), "true");
  assert.match(await status.innerText(), /limite mensuelle|monthly limit/);
  usage.percent = 75;
  await activate(status.locator("[data-check-model]"));
  await check(top, 75);
  await status.waitFor({state:"hidden"});
  assert.equal(await input.inputValue(), draft);
  // The balance changes after the last reading. A refusal must restore the draft without a countdown.
  await input.press("Control+Enter");
  await status.waitFor();
  await check(top, 100);
  assert.equal(posts.length, 3);
  assert.equal(await input.inputValue(), draft);
  assert.equal(await page.locator("[data-error=rate_limited]").count(), 0);
  usage.percent = 50;
  await activate(status.locator("[data-check-model]"));
  await check(top, 50);
  await status.waitFor({state:"hidden"});
  await send(draft, 4);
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
  assert.equal(await badge.evaluate(el => getComputedStyle(el, "::after").display), "none");
  if (!phone) {
    // An unconfirmed reading must allow a real check by the server. Refusing
    // the queued message must not replace the new text in the composer.
    await input.fill("Génère le rapport");
    await input.press("Control+Enter");
    await page.locator("#conversation.is-busy").waitFor();
    for (const text of ["Complète le graphique", "Retire la préface"]) {
      await input.fill(text);
      await input.press("Control+Enter");
    }
    await page.locator("#queue .qu-item").nth(1).waitFor();
    const unsent = "Brouillon à garder";
    await input.fill(unsent);
    release();
    const resume = page.locator('#queue [data-act="qu-resume"]');
    await resume.waitFor();
    await check(badge, 100);
    assert.deepEqual(posts.slice(4), ["Génère le rapport", "Complète le graphique"]);
    assert.deepEqual(await page.locator("#queue .qu-text").allInnerTexts(), ["Complète le graphique", "Retire la préface"]);
    assert.equal(await input.inputValue(), unsent);
    usage.percent = 12;
    await activate(status.locator("[data-check-model]"));
    await check(badge, 12);
    assert.equal(posts.length, 6);
    await activate(resume);
    await page.locator("#conversation:not(.is-busy) .turn-bird .md").filter({hasText:"OK 8"}).waitFor();
    assert.deepEqual(posts.slice(6), ["Complète le graphique", "Retire la préface"]);
    assert.equal(await input.inputValue(), unsent);
    assert.equal(await page.locator("#queue .qu-item").count(), 0);
  }
  await activate(page.locator("#side-profile"));
  await page.locator("#nav-signout").waitFor();
  // These chats have no sync service. Playwright otherwise dismisses the
  // unsaved-chats warning, which correctly leaves the account signed in.
  const prompts = [];
  page.on("dialog", async d => {
    prompts.push(d.message());
    if (prompts.length === 1) await d.dismiss();
    else await d.accept();
  });
  await activate(page.locator("#nav-signout"));
  assert.equal(signedOut, false);
  assert.match(prompts[0], phone ? /Unsynced changes/ : /non synchronisés/);
  assert.ok(await page.locator("#conversation .turn-bird").count());
  if (!await page.locator("#nav-signout").isVisible()) await activate(page.locator("#side-profile"));
  await Promise.all([page.waitForEvent("domcontentloaded"), activate(page.locator("#nav-signout"))]);
  assert.equal(prompts.length, 2);
  await page.locator("#nav-account").waitFor({state:"attached"});
  await page.locator("#nav-account.is-member").waitFor({ state: "detached" });
  assert.equal(await input.inputValue(), "");
  assert.equal(await page.locator("#conversation .turn-bird").count(), 0);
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
