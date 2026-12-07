// A page loaded before a deployment (production report 03/12/2026): on the demo server, the browser is first given an
// « old » page, version A (its index and files served under /static/v/aaaaaaaaaaaa/, with the drawing card and the
// drawing tool's label taken out, as before the drawing tool shipped), while the server says A too. Then the server
// « deploys » B (the real version: /api/health and the chat's X-Bird-Version say it, « / » serves the real page).
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9491 &
//   BIRD_URL=http://127.0.0.1:9491/ SHOTS=/tmp/shots node tests/e2e/update.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks:
//   1. « Dessine un chat » on the old page: the step reads « Draw scene » (never a bare « Outil »), the answer says
//      « Cet élément demande la nouvelle version de Bird · Recharger » instead of dropping the card in silence, and
//      one line above the message box offers the reload (no modal, not during the stream: the answer ends first);
//   2. the tab seen again with nothing to lose: the page reloads itself, once, on the same conversation, and the
//      drawing of that past turn appears; no line any more;
//   3. a CDN still serving the old page after the reload: no second reload (one per version), the line instead;
//   4. a message sent from a stale page: the page reloads first and sends it right after, with the drawing card;
//   5. English: the same line in English;
//   6. a message typed in a new chat: the reload reopens that new chat (never the last saved one) and sends it there;
//   7. a rollout answering old and new versions in turn: one reload, never back and forth. Screenshots at 1440 and 360 px, light and dark. No third-party request, no CSP
//      or page error, no horizontal scroll.
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL0 = process.env.BIRD_URL || "http://127.0.0.1:9491/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
fs.mkdirSync(OUT, { recursive: true });
const failures = [];
const OLD = "aaaaaaaaaaaa";

function check(cond, what) {
  if (cond) return console.log(`  ok    ${what}`);
  console.log(`  FAIL  ${what}`);
  failures.push(what);
}

/** A browser context where the server runs `server.ver` and « / » serves the old page while `server.oldIndex`. */
async function open(browser, real, { width = 1440, scheme = "light", lang = "fr" } = {}) {
  const server = { ver: OLD, oldIndex: true };
  const ctx = await browser.newContext({
    viewport: { width, height: 1000 },
    colorScheme: scheme,
    locale: lang === "en" ? "en-GB" : "fr-FR",
  });
  await ctx.addInitScript((l) => {
    if (!localStorage.getItem("bird.prefs"))
      localStorage.setItem("bird.prefs", JSON.stringify({ welcomed: true, lang: l }));
  }, lang);
  const page = await ctx.newPage();
  page.errors = [];
  page.thirdParty = [];
  page.csp = [];
  page.loads = 0;
  page.on("pageerror", (e) => page.errors.push(String(e)));
  page.on("console", (m) => /Content Security Policy|Refused to/.test(m.text()) && page.csp.push(m.text()));
  page.on("request", (r) => {
    const u = new URL(r.url());
    if (!["127.0.0.1", "localhost"].includes(u.hostname) && !u.protocol.startsWith("data") && u.protocol !== "blob:")
      page.thirdParty.push(r.url());
  });
  page.on("load", () => page.loads++);
  await page.route((u) => u.pathname === "/", async (route) => {
    const res = await route.fetch();
    let body = await res.text();
    if (server.oldIndex) body = body.split(`/static/v/${real}/`).join(`/static/v/${OLD}/`);
    await route.fulfill({ response: res, body });
  });
  // the old page's files: today's, without the drawing card nor the drawing tool's label (as before it shipped)
  await page.route(`**/static/v/${OLD}/**`, async (route) => {
    const url = route.request().url().replace(`/static/v/${OLD}/`, `/static/v/${real}/`);
    const res = await route.fetch({ url });
    let body = await res.body(); // fonts and pictures as they are
    if (url.endsWith("/widgets.js")) body = (await res.text()).replace(/^\s*\.\.\.DRAW_RENDER,.*$/m, "");
    if (url.endsWith("/answers-i18n.js")) body = (await res.text()).replace(/^\s*"tool\.draw_scene":.*$/gm, "");
    await route.fulfill({ response: res, body, headers: { ...res.headers(), "cache-control": "no-store" } });
  });
  // every API answer carries the version (X-Bird-Version): the « server » of this page says its own on all of them
  await page.route(
    (u) => u.pathname.startsWith("/api/") && !["/api/health", "/api/chat"].includes(u.pathname),
    async (route) => {
      const res = await route.fetch();
      await route.fulfill({ response: res, headers: { ...res.headers(), "x-bird-version": server.ver } });
    },
  );
  await page.route("**/api/health", async (route) => {
    const res = await route.fetch();
    const json = await res.json();
    await route.fulfill({
      response: res,
      json: { ...json, version: server.ver },
      headers: { ...res.headers(), "x-bird-version": server.ver },
    });
  });
  await page.route("**/api/chat", async (route) => {
    const res = await route.fetch();
    await route.fulfill({ response: res, headers: { ...res.headers(), "x-bird-version": server.ver } });
  });
  await page.goto(URL0);
  await page.locator("#composer-input").waitFor();
  await page.waitForTimeout(400);
  return { ctx, page, server };
}

async function ask(page, text) {
  await page.locator("#composer-input").fill(text);
  await page.locator("#btn-send").click();
  await page.waitForFunction(() => document.querySelector("#btn-stop")?.hidden !== false, null, { timeout: 30000 });
  await page.waitForTimeout(600);
}

const drawn = (page) => page.locator(".turn .widgets svg.dr-svg, .turn .widgets .dr-svg").count();

async function clean(page, what) {
  const wide = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
  check(!wide, `${what}: no horizontal scroll`);
  check(!page.errors.length, `${what}: no page error ${page.errors.join(" | ")}`);
  check(!page.csp.length, `${what}: no CSP error`);
  check(!page.thirdParty.length, `${what}: no third-party request`);
}

(async () => {
  const real = await (await fetch(new URL("/api/health", URL0))).json().then((j) => j.version);
  check(/^[0-9a-f]{12}$/.test(real || ""), `the server says its version (${real})`);
  const browser = await chromium.launch();

  // 1-2. the production case, then the reload when the tab is seen again
  for (const [width, scheme] of [[1440, "light"], [360, "dark"], [1440, "dark"], [360, "light"]]) {
    const tag = `${width}-${scheme}`;
    console.log(`case ${tag}`);
    const { ctx, page, server } = await open(browser, real, { width, scheme });
    check(!(await page.locator("#update-line").count()), `${tag}: an up-to-date page shows no line`);
    await ask(page, "Bonjour");
    server.ver = real; // the deployment
    server.oldIndex = false;
    await ask(page, "Dessine un chat");
    const label = await page.locator(".turn .step-label").allTextContents();
    check(label.some((l) => l.includes("Draw scene")), `${tag}: the new tool's step reads as words (${label})`);
    check(!label.some((l) => l.trim() === "Outil"), `${tag}: never a bare « Outil »`);
    check((await drawn(page)) === 0, `${tag}: the old page cannot draw the card`);
    const need = page.locator(".update-need");
    check(await need.isVisible(), `${tag}: the answer says the card needs the new version`);
    check(/Cet élément demande la nouvelle version de Bird/.test(await need.textContent()), `${tag}: in French`);
    const line = page.locator("#update-line");
    check(await line.isVisible(), `${tag}: one line above the message box`);
    check((await line.textContent()).includes("Nouvelle version de Bird disponible"), `${tag}: its words`);
    check((await page.locator("#update-line button.update-reload").textContent()) === "Recharger", `${tag}: Recharger`);
    check(!(await page.locator("dialog[open]").count()), `${tag}: no modal`);
    await clean(page, tag);
    await page.screenshot({ path: path.join(OUT, `update-stale-${tag}.png`) });
    const turns = await page.locator(".turn").count();
    const loads = page.loads;
    await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange"))); // the tab seen again
    await page.waitForTimeout(800);
    await page.waitForLoadState("load");
    await page.waitForFunction(() => document.body?.classList.contains("ready"));
    await page.waitForTimeout(1200);
    check(page.loads === loads + 1, `${tag}: the page reloaded itself once`);
    check((await page.locator(".turn").count()) === turns, `${tag}: the same conversation is open again`);
    check((await drawn(page)) === 1, `${tag}: the drawing of the past turn appears`);
    check(!(await page.locator("#update-line, .update-need").count()), `${tag}: no line once up to date`);
    await clean(page, `${tag} reloaded`);
    await page.screenshot({ path: path.join(OUT, `update-reloaded-${tag}.png`) });
    await ctx.close();
  }

  // 3. one reload per version: a CDN still serving the old page gets the line, never a loop
  {
    console.log("case guard");
    const { ctx, page, server } = await open(browser, real);
    await ask(page, "Bonjour");
    server.ver = real; // deployed, but « / » still gives the old page
    await ask(page, "Bonjour encore");
    const loads = page.loads;
    await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    await page.waitForTimeout(800);
    await page.waitForFunction(() => document.body?.classList.contains("ready"));
    await page.waitForTimeout(1500);
    await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    await page.waitForTimeout(1500);
    check(page.loads === loads + 1, `guard: one reload, not a loop (${page.loads - loads})`);
    check(await page.locator("#update-line").isVisible(), "guard: the line offers the reload instead");
    await page.locator("#update-line .update-close").click();
    check(!(await page.locator("#update-line").count()), "guard: the line can be dismissed");
    await clean(page, "guard");
    await ctx.close();
  }

  // 4. a message sent from a stale page: reload first, then sent with the new code
  {
    console.log("case send");
    const { ctx, page, server } = await open(browser, real, { width: 360 });
    await ask(page, "Bonjour");
    server.ver = real;
    server.oldIndex = false;
    await ask(page, "Bonjour encore"); // the stream says the new version: the line, no reload during the answer
    check(await page.locator("#update-line").isVisible(), "send: the line after the answer");
    const loads = page.loads;
    await page.locator("#composer-input").fill("Dessine un chat");
    await page.locator("#btn-send").click();
    await page.waitForTimeout(800);
    await page.waitForLoadState("load");
    await page.waitForFunction(() => document.body?.classList.contains("ready"));
    await page.waitForFunction(() => document.querySelectorAll(".turn .widgets .dr-svg").length > 0, null, { timeout: 30000 });
    check(page.loads === loads + 1, "send: the page reloaded before sending");
    check((await drawn(page)) === 1, "send: the message went right after, with its drawing");
    check((await page.locator(".turn").count()) === 6, "send: once, in the same conversation");
    const label = await page.locator(".turn .step-label").allTextContents();
    check(label.includes("Dessin"), `send: the step has its label (${label})`);
    await clean(page, "send");
    await page.screenshot({ path: path.join(OUT, "update-sent-360-light.png") });
    await ctx.close();
  }

  // 6. a message typed in a new chat of a stale page (another conversation was the last one with turns): the reload
  //    reopens the new chat, not that conversation, and the message goes there
  {
    console.log("case new chat");
    const { ctx, page, server } = await open(browser, real);
    await ask(page, "Bonjour");
    server.ver = real;
    server.oldIndex = false;
    await ask(page, "Bonjour encore");
    await page.locator("#btn-new").first().click();
    await page.waitForTimeout(400);
    check(!(await page.locator(".turn").count()), "new chat: empty");
    const loads = page.loads;
    await page.locator("#composer-input").fill("Dessine un chat");
    await page.locator("#btn-send").click();
    await page.waitForTimeout(800);
    await page.waitForLoadState("load");
    await page.waitForFunction(() => document.body?.classList.contains("ready"));
    await page.waitForFunction(() => document.querySelectorAll(".turn .widgets .dr-svg").length > 0, null, { timeout: 30000 });
    check(page.loads === loads + 1, "new chat: the page reloaded before sending");
    const n = await page.locator(".turn").count();
    check(n === 2, `new chat: sent in the new chat, not in the earlier one (${n} turns)`);
    check(!(await page.locator("#composer-input").inputValue()), "new chat: the message box is empty (sent once)");
    await clean(page, "new chat");
    await ctx.close();
  }

  // 7. a rollout where instances answer old and new in turn: one reload, never back and forth
  {
    console.log("case rollout");
    const { ctx, page, server } = await open(browser, real);
    await ask(page, "Bonjour");
    server.ver = real;
    server.oldIndex = false;
    await ask(page, "Bonjour encore");
    const loads = page.loads;
    await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    await page.waitForTimeout(800);
    await page.waitForFunction(() => document.body?.classList.contains("ready"));
    await page.waitForTimeout(800);
    check(page.loads === loads + 1, "rollout: reloaded once for the new version");
    server.ver = OLD; // an old instance answers the new page's health
    await page.reload().catch(() => {}); // a person's own reload: the new page, an old instance answering
    await page.waitForFunction(() => document.body?.classList.contains("ready"));
    await page.waitForTimeout(1200);
    const after = page.loads;
    for (let i = 0; i < 3; i++) {
      await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
      await page.waitForTimeout(700);
    }
    check(page.loads === after, `rollout: an old instance's answer never reloads the page back (${page.loads - after})`);
    await clean(page, "rollout");
    await ctx.close();
  }

  // 5. English
  {
    console.log("case en");
    const { ctx, page, server } = await open(browser, real, { width: 360, scheme: "dark", lang: "en" });
    await ask(page, "Hello");
    server.ver = real;
    server.oldIndex = false;
    await ask(page, "Draw a cat");
    check((await page.locator("#update-line").textContent()).includes("A new version of Bird is available"), "en: line");
    check((await page.locator("#update-line .update-reload").textContent()) === "Reload", "en: Reload");
    check((await page.locator(".update-need").textContent()).includes("This item needs the new version of Bird"), "en: note");
    await clean(page, "en");
    await page.screenshot({ path: path.join(OUT, "update-stale-360-dark-en.png") });
    await ctx.close();
  }

  await browser.close();
  if (failures.length) {
    console.log(`\n${failures.length} failure(s)`);
    process.exit(1);
  }
  console.log("\nall good");
})();
