// The chat's MCP connectors end to end (docs/MCP.md), against the real app in demo mode with fake MCP servers in
// memory (tests/e2e/connectors_chat_server.py): no real third-party account, no request leaves the machine.
//   node tests/e2e/connectors_chat.spec.js            (starts the server itself on a free port, or PORT=…)
//   SHOTS=/tmp/shots ONLY=m360-dark node tests/e2e/connectors_chat.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// At 1280 px and 360 px, light and dark, French and English:
//   - « ajoute le connecteur Carnet »: the card (name, publisher, address, access, tools, what leaves Bird, source);
//     nothing is connected before « Connecter »; one click connects an open server and says its tools;
//   - « Coffre » asks for a token: a password field in a sheet; the token is sealed (never in the page, in
//     localStorage or in the conversation);
//   - « Agenda » uses OAuth: the sheet sends to the service's page in a new tab, the tab that comes back tells the
//     chat, which says « Connecté » (the service's page is the fake authorization server, routed by the spec);
//   - « cherche budget dans Carnet »: the connector's tool answers as a readable card in the steps;
//     « crée une note … dans Carnet »: a write asks first (the confirmation card);
//   - Réglages · Connecteurs lists them, « Retirer » removes one; « mes connecteurs » in the chat lists them.
// No CSP or script error, no third-party request from the page, no horizontal scroll. Screenshots: look at them.
const { chromium } = require("playwright");
const { navTo, settingsSection } = require("./nav-ui"); // the profile menu's entries (UI/UX batch B)
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const http = require("http");
const net = require("net");

const ROOT = path.resolve(__dirname, "..", "..");
const PY = process.env.PYTHON || path.join(ROOT, ".venv", "bin", "python");
const TOKEN = "coffre-token-0123456789-SECRET"; // tests/fixtures/connectors_fixture.py
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
let PORT = Number(process.env.PORT || 0);
let URL = "";
fs.mkdirSync(OUT, { recursive: true });

const CONFIGS = [
  { name: "desk-light", lang: "fr", viewport: { width: 1280, height: 900 }, colorScheme: "light" },
  { name: "desk-dark", lang: "en", viewport: { width: 1280, height: 900 }, colorScheme: "dark" },
  { name: "m360-light", lang: "fr", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark", lang: "en", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
].filter((c) => !ONLY || c.name === ONLY);

const T = {
  fr: { add: (n) => `ajoute le connecteur ${n}`, search: "cherche budget dans Carnet", write: "crée une note courses dans Carnet", list: "mes connecteurs",
    connected: /Connecté/, sends: /Ce qui sort de Bird/, source: /Catalogue de Bird, vérifié le/, title: "Connecteurs", oauthGo: /Continuer vers agenda\.example\.com/ },
  en: { add: (n) => `add the ${n} connector`, search: "search budget in Carnet", write: "create a note groceries in Carnet", list: "my connectors",
    connected: /Connected/, sends: /What leaves Bird/, source: /Bird's catalogue, checked on/, title: "Connectors", oauthGo: /Continue to agenda\.example\.com/ },
};

let failures = 0;
const check = (cond, what) => {
  if (!cond) {
    failures += 1;
    console.error(`  FAILED  ${what}`);
  } else console.log(`  ok  ${what}`);
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const up = (url) => new Promise((resolve) => http.get(url, (res) => (res.resume(), resolve(true))).on("error", () => resolve(false)));
const freePort = () => new Promise((resolve, reject) => {
  const srv = net.createServer().once("error", reject).listen(0, "127.0.0.1", () => {
    const { port } = srv.address();
    srv.close(() => resolve(port));
  });
});

async function start() {
  PORT = PORT || (await freePort());
  URL = `http://127.0.0.1:${PORT}/`;
  const procs = [];
  if (!(await up(URL + "api/health"))) {
    procs.push(spawn(PY, [path.join(ROOT, "tests", "e2e", "connectors_chat_server.py"), String(PORT)], { cwd: ROOT, stdio: "inherit" }));
    for (let i = 0; i < 80 && !(await up(URL + "api/health")); i++) await sleep(250);
  }
  return procs;
}

const noHScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1 && [...document.querySelectorAll("dialog[open]")].every((d) => d.scrollWidth <= d.clientWidth + 1));

async function shot(page, cfg, name, target = null) {
  await sleep(300);
  check(await noHScroll(page), `no horizontal scroll (${name})`);
  const file = path.join(OUT, `chat-connectors-${name}-${cfg.name}.png`);
  if (target) await target.screenshot({ path: file });
  else await page.screenshot({ path: file });
}

async function ask(page, text) {
  await page.fill("#composer-input", text);
  await page.press("#composer-input", "Control+Enter");
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 30000 });
  await sleep(300);
}

const lastCard = (page) => page.locator(".widget-connector").last();

async function run(browser, cfg) {
  console.log(`\n${cfg.name}`);
  const { name, lang, ...options } = cfg;
  const tx = T[lang];
  const context = await browser.newContext(options);
  // the service's own authorization page (https://agenda.example.com/authorize): the fake authorization server the
  // test server mounts at /__agenda answers for it (only in this spec). A redirect is not routed by Playwright, so
  // Bird's /start is fetched here and its redirect followed to the fake, whose answer (back to Bird's callback) is
  // given with /start's own cookie
  await context.route(/\/api\/connectors\/oauth\/start\?/, async (route) => {
    const res = await route.fetch({ maxRedirects: 0 });
    const to = new globalThis.URL(res.headers()["location"]);
    if (to.hostname !== "agenda.example.com") return route.fulfill({ response: res });
    const fake = await route.fetch({ url: `${URL}__agenda${to.pathname}${to.search}`, maxRedirects: 0 });
    await route.fulfill({ status: 302, headers: { location: fake.headers()["location"], "set-cookie": res.headers()["set-cookie"] || "" } });
  });
  const page = await context.newPage();
  const errors = [];
  const third = [];
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("request", (r) => {
    if (!r.url().startsWith(URL) && !/^(data|blob):/.test(r.url())) third.push(r.url());
  });
  await page.addInitScript((l) => {
    if (!localStorage.getItem("bird.prefs")) localStorage.setItem("bird.prefs", JSON.stringify({ lang: l, welcomed: true }));
  }, lang);
  await page.goto(URL);
  await page.waitForSelector("#composer-input");
  check(!(await page.evaluate(() => [...document.scripts, ...document.querySelectorAll("link")].some((x) => /connectors\.(js|css)/.test(x.src || x.href || "")))), "the connectors' UI is not loaded with the first screen");

  await ask(page, tx.list);
  const empty = page.locator('.widget-connector[data-mode="list"]').first();
  await empty.locator(".widget-note").waitFor();
  check(!/null|false|undefined/.test(await empty.textContent()), "no placeholder leaks into an empty connector list");

  // ---- the card: what it is, nothing connected yet
  await ask(page, tx.add("Carnet"));
  await page.waitForSelector(".widget-connector .cn-item");
  const card = lastCard(page);
  const text = await card.innerText();
  check(/Carnet/.test(text) && /carnet\.example\.com/.test(text) && tx.sends.test(text) && tx.source.test(text), "the card names the service, its address, what leaves Bird and its source");
  check((await page.evaluate(() => localStorage.getItem("bird.connectors"))) === null, "nothing is connected before « Connecter »");
  await shot(page, cfg, "1-card", card);
  await page.evaluate(() => {
    const write = Storage.prototype.setItem;
    Storage.prototype.setItem = function (key, value) {
      if (key !== "bird.connectors") return write.call(this, key, value);
      Storage.prototype.setItem = write;
      throw new DOMException("Quota exceeded", "QuotaExceededError");
    };
  });
  await card.locator('[data-act="cn-connect"]').click();
  await card.locator('[role="alert"]').waitFor();
  check(!(await card.locator(".cn-done").count()) && await card.locator(".cn-connect").isEnabled(), "failed storage never claims a connection and offers a retry");
  await shot(page, cfg, "1-storage-error", card);
  await card.locator('[data-act="cn-connect"]').click();
  await card.locator(".cn-done").waitFor();
  check(tx.connected.test(await card.locator(".cn-done").innerText()) && /3/.test(await card.locator(".cn-done").innerText()), "one click: « Connecté » with its tools");
  check(/3.*2/.test(await card.locator(".cn-facts").innerText().then((text) => text.replace(/\s+/g, " "))), "the live listing supersedes the stale catalogue claim that every tool is read-only");
  const kept = JSON.parse((await page.evaluate(() => localStorage.getItem("bird.connectors"))) || "[]");
  check(kept.length === 1 && kept[0].label === "Carnet" && !kept[0].sealed, "the open server is kept in this browser, with no secret");
  await shot(page, cfg, "2-connected", card);

  // ---- a token: a sealed field
  await ask(page, tx.add("Coffre"));
  const tokenOpen = lastCard(page).locator('[data-act="cn-connect"]');
  await tokenOpen.click();
  await page.waitForSelector(".cn-sheet input[type=password]");
  check((await page.evaluate(() => document.activeElement?.type)) === "password", "the sheet opens on the token field (a password field)");
  await page.keyboard.press("Escape");
  await page.waitForFunction(() => document.activeElement?.matches('[data-act="cn-connect"]'));
  check(await tokenOpen.evaluate((el) => el === document.activeElement), "Escape returns keyboard focus to the right connector");
  await tokenOpen.press("Enter");
  await page.click('[data-act="cn-token-go"]');
  const invalid = page.locator('.cn-sheet input[aria-invalid="true"]');
  check(await invalid.evaluate((el) => el === document.activeElement && el.getAttribute("aria-describedby").split(" ").includes(document.querySelector(".cn-sheet [role=alert]").id)), "a missing token focuses the field and associates the message");
  await shot(page, cfg, "3-token-error");
  await invalid.fill("a");
  check(await page.locator(".cn-sheet [role=alert]").isHidden(), "correcting the token clears its error");
  await shot(page, cfg, "3-token-sheet");
  await page.fill(".cn-sheet input[type=password]", TOKEN);
  await page.click('[data-act="cn-token-go"]');
  await lastCard(page).locator(".cn-done").waitFor();
  const all = await page.evaluate(() => JSON.stringify(localStorage) + document.documentElement.outerHTML);
  check(!all.includes(TOKEN), "the token is nowhere in the page nor in localStorage");
  const two = JSON.parse(await page.evaluate(() => localStorage.getItem("bird.connectors")));
  check(two.length === 2 && two.some((r) => r.label === "Coffre" && /^[A-Za-z0-9_.~-]{20,}$/.test(r.sealed || "")), "« Coffre » is kept with its sealed value only");

  // ---- OAuth: the service's own page in a new tab, the chat hears it came back
  await ask(page, tx.add("Agenda"));
  await lastCard(page).locator('[data-act="cn-connect"]').click();
  await page.waitForSelector('[data-act="cn-oauth-go"]');
  check(tx.oauthGo.test(await page.locator('[data-act="cn-oauth-go"]').innerText()), "the sheet names the host it sends to");
  await shot(page, cfg, "4-oauth-sheet");
  await page.locator('[data-act="cn-oauth-go"]').evaluate((link) => {
    link.addEventListener("click", (e) => e.preventDefault(), { once: true });
    link.click();
    const other = JSON.parse(localStorage.getItem("bird.connectors"))[0];
    window.dispatchEvent(new StorageEvent("storage", { key: "bird.connectors.done", newValue: JSON.stringify({ id: other.id, label: other.label }) }));
  });
  check(await page.locator(".cn-sheet[open]").isVisible(), "an unrelated authorization from another tab does not close this sheet");
  const [tab] = await Promise.all([context.waitForEvent("page"), page.click('[data-act="cn-oauth-go"]')]);
  await tab.waitForSelector("#cn-done-msg a, main a", { timeout: 15000 }).catch(() => {});
  await tab.waitForLoadState();
  check(tx.connected.test(await tab.locator("main").innerText()) || /connect/i.test(await tab.locator("main").innerText()), "the authorization tab says it is done");
  await shot(tab, cfg, "5-callback");
  await lastCard(page).locator(".cn-done").waitFor({ timeout: 10000 });
  check((await page.locator("dialog[open]").count()) === 0, "the chat's sheet closed when the tab came back");
  const three = JSON.parse(await page.evaluate(() => localStorage.getItem("bird.connectors")));
  check(three.length === 3 && three.some((r) => r.auth.kind === "oauth" && r.sealed), "« Agenda » is kept with its sealed OAuth access");
  await tab.close();

  // ---- a turn that uses a connector: its result as a readable card
  await ask(page, tx.search);
  await page.evaluate(() => document.querySelectorAll(".turn:last-child details, .turn-bird:last-of-type details").forEach((d) => (d.open = true)));
  await page.evaluate(() => document.querySelectorAll("details").forEach((d) => (d.open = true)));
  const mcpCard = page.locator(".mcp-card").last();
  await mcpCard.waitFor({ timeout: 10000 }).catch(() => {});
  check((await mcpCard.count()) === 1 && /Carnet/.test(await mcpCard.innerText()), "the connector's tool answered as a card naming its server");
  if (await mcpCard.count()) {
    await mcpCard.scrollIntoViewIfNeeded();
    await shot(page, cfg, "6-tool-result");
  }

  // ---- a write asks first
  await ask(page, tx.write);
  const sheet = page.locator(".sheet").last();
  await sheet.waitFor({ timeout: 10000 }).catch(() => {});
  check((await sheet.count()) === 1, "a write to the service shows the confirmation card");
  if (await sheet.count()) {
    await sheet.scrollIntoViewIfNeeded();
    await shot(page, cfg, "7-confirm");
    await page.click("[data-confirm-allow]");
    await page.waitForSelector("#btn-send:not([hidden])", { timeout: 30000 });
    await page.evaluate(() => document.querySelectorAll("details").forEach((d) => (d.open = true)));
    await page.waitForFunction(() => [...document.querySelectorAll(".mcp-card")].some((c) => /create_note/.test(c.textContent)), null, { timeout: 10000 }).catch(() => {});
    check(await page.evaluate(() => [...document.querySelectorAll(".mcp-card")].some((c) => /create_note/.test(c.textContent))), "once allowed, the write runs and shows its card");
  }

  // ---- « mes connecteurs » in the chat, then Réglages · Connecteurs and « Retirer »
  await ask(page, tx.list);
  await page.waitForSelector('.widget-connector[data-mode="list"] .cn-row');
  check((await page.locator('.widget-connector[data-mode="list"] .cn-row').count()) === 3, "« mes connecteurs » lists the three");
  if (cfg.isMobile) await page.click("#btn-menu");
  await navTo(page, "#nav-settings");
  await page.waitForSelector("#reglages-connecteurs .cn-row", { state: "attached" });
  await settingsSection(page, "#reglages-connecteurs"); // a phone opens Réglages as a list of sections: « Modèle »
  await page.waitForSelector("#reglages-connecteurs .cn-row");
  const panel = page.locator("#reglages-connecteurs");
  check((await panel.locator("h3").innerText()).trim() === tx.title && (await panel.locator(".cn-row").count()) === 3, "Réglages lists the connectors");
  await panel.scrollIntoViewIfNeeded();
  await shot(page, cfg, "8-settings", panel);
  await panel.locator('[data-act="cn-remove"]').first().click();
  await page.click('[data-act="confirm-ok"]');
  await page.waitForFunction(() => document.querySelectorAll("#reglages-connecteurs .cn-row").length === 2);
  check(JSON.parse(await page.evaluate(() => localStorage.getItem("bird.connectors"))).length === 2, "« Retirer » removes it from this browser");

  check(errors.length === 0, `no CSP or script error${errors.length ? `: ${errors[0]}` : ""}`);
  check(third.length === 0, `the page contacts no third party${third.length ? `: ${third[0]}` : ""}`);
  await context.close();
}

(async () => {
  const procs = await start().catch((e) => {
    console.error(`FAILED  ${e.message}`);
    process.exit(2);
  });
  const browser = await chromium.launch();
  try {
    for (const cfg of CONFIGS) await run(browser, cfg);
  } catch (e) {
    failures += 1;
    console.error(`FAILED  ${e.stack || e.message}`);
  } finally {
    await browser.close();
    for (const p of procs) p.kill();
  }
  console.log(failures ? `\n${failures} failure(s)` : "\nall passed");
  process.exit(failures ? 1 : 0);
})();
