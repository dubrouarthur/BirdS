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
const { backToChat, navTo, settingsSection } = require("./nav-ui"); // the profile menu's entries (UI/UX batch B)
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
  let expectedStatus;
  page.on("console", (m) => {
    if (m.type() !== "error") return;
    if (expectedStatus && m.location().url === URL + "api/connectors/connect" && m.text().includes("status of " + expectedStatus)) {
      expectedStatus = null;
      return;
    }
    errors.push(m.text());
  });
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
  expectedStatus = 422;
  await page.click('[data-act="cn-token-go"]');
  const alert = page.locator(".cn-sheet [role=alert]");
  await alert.waitFor();
  expectedStatus = null;
  check(/droits|permissions/.test(await alert.textContent()) && await invalid.inputValue() === "",
    "a rejected credential gives a usable remedy, clears the secret and keeps the sheet open");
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

  // The catalogue is fetched only on demand. Retain the three signed fixture cards and append two unavailable
  // entries to exercise the catalogue beyond the four-result limit of an individual chat answer.
  check(!await page.evaluate(() => performance.getEntriesByType("resource").some((r) => /connectors-catalog|connectors\/catalog/.test(r.name))), "browsing is lazy");
  let fetches = 0;
  await page.route("**/api/connectors/catalog?*", async (route) => {
    if (++fetches === 1) return route.fulfill({ json: {} }); // an incomplete reply, then retry
    const res = await route.fetch();
    const data = await res.json();
    for (const n of [1, 2]) data.candidates.push({
      name: `Test ${n}`, url: `https://test${n}.example.com/mcp`, category: "agenda", auth: "oauth",
      uses: [n === 2 ? "Récapituler les réunions" : "Archives"], disabled: true, reason: "Maintenance",
    });
    await route.fulfill({ json: data });
  });
  const browse = panel.locator('[data-act="cn-catalog"]');
  await browse.click();
  const catalog = page.locator(".cn-catalog[open]");
  await catalog.locator(".cn-blank [role=alert]").waitFor();
  await catalog.locator(".cn-blank button").click();
  await catalog.locator(".cn-tile").first().waitFor();
  const tileCount = () => catalog.locator(".cn-tile").count();
  check(await tileCount() === 5 && await catalog.locator('[data-access=saved]').count() === 2, "catalogue includes all five services and both saved connections");
  await shot(page, cfg, "9-catalogue");
  const query = catalog.getByRole("searchbox");
  await query.fill(lang === "fr" ? "sans compte" : "no account");
  check(await tileCount() === 1 && await catalog.locator(".cn-tile strong").innerText() === "Carnet",
    "search matches the access method on a saved service");
  await query.fill(lang === "fr" ? "lecture seule" : "read only");
  check(await tileCount() === 0, "the real tools supersede a stale read-only claim in search");
  await query.fill("reunions RECAPITULER");
  check(await tileCount() === 1, "search matches words in a task in any order, ignoring case and accents");
  await catalog.locator(".cn-tile").click();
  check(await catalog.getByText("Maintenance").isVisible() && !await catalog.locator(".cn-connect").count(), "an unavailable connector gives a reason and no connection action");
  const catalogBack = catalog.locator(".cn-top button").first();
  await catalogBack.click();
  check(await catalog.locator(".cn-tile").evaluate((el) => el === document.activeElement), "the result keeps keyboard focus and the query survives navigation");
  await catalog.getByRole("combobox").selectOption("notes");
  check(await tileCount() === 0, "category and search combine");
  await catalog.locator(".cn-blank button").click();
  await catalog.getByRole("combobox").selectOption("notes");
  check(await tileCount() === 2, "category filters on its own");
  await catalog.getByRole("combobox").selectOption("@bearer");
  check(await tileCount() === 1 && await catalog.locator(".cn-tile strong").innerText() === "Coffre",
    "access filters distinguish token services from authorization and open services");
  await catalog.getByRole("combobox").selectOption("");
  await catalog.locator(".cn-filters button").nth(1).click();
  check(await tileCount() === 2, "saved filter shows only the existing records");
  await catalog.locator('[data-host="coffre.example.com"].cn-tile').click();
  const reconnect = catalog.locator('[data-act="cn-connect"]');
  check(/Reconnect/.test(await reconnect.innerText()), "a protected service allows renewal without deleting its record");
  await shot(page, cfg, "9-reconnect");
  await reconnect.click();
  await page.waitForSelector(".cn-sheet input[type=password]");
  await page.keyboard.press("Escape");
  await page.waitForFunction(() => document.activeElement?.matches('[data-act="cn-connect"]'));
  check(JSON.parse(await page.evaluate(() => localStorage.getItem("bird.connectors"))).length === 2,
    "cancelling renewal leaves the existing access in place");
  await reconnect.click();
  await page.fill(".cn-sheet input[type=password]", TOKEN);
  await page.click('[data-act="cn-token-go"]');
  await catalog.locator(".cn-done").waitFor();
  check(JSON.parse(await page.evaluate(() => localStorage.getItem("bird.connectors"))).length === 2,
    "renewal updates the same record without a duplicate");
  await catalogBack.click();
  const carnet = catalog.locator('[data-host="carnet.example.com"].cn-tile');
  await carnet.click();
  await catalog.locator('[data-act="cn-remove"]').click();
  await page.click('[data-act="confirm-ok"]');
  await catalog.locator(".cn-grid").waitFor();
  check(await tileCount() === 1, "removal updates the saved filter");
  await catalog.locator(".cn-filters button").first().click();
  await carnet.click();
  check(await catalog.locator(".cn-facts").isVisible() && await panel.locator(".cn-row").count() === 1, "opening a service shows access and data sharing before connecting");
  await shot(page, cfg, "10-details");
  expectedStatus = 400;
  await page.route("**/api/connectors/connect", (route) => route.fulfill({
    status: 400, json: { detail: { code: "card_expired", message: "old signature" } },
  }), { times: 1 });
  await catalog.locator('[data-act="cn-connect"]').click();
  const fresh = catalog.locator('[data-act="cn-refresh"]');
  await fresh.waitFor();
  expectedStatus = null;
  check(!await catalog.locator(".cn-connect").count() && /expir/.test(await catalog.locator(".cn-error").innerText()),
    "a stale signed action is replaced with a localized refresh");
  await shot(page, cfg, "10-expired");
  await fresh.click();
  await catalog.locator(".cn-connect").waitFor();
  check(fetches === 3 && await catalog.locator(".cn-name").innerText() === "Carnet" && await panel.locator(".cn-row").count() === 1,
    "refresh retrieves a signed card for the same service and still requires consent");
  await page.route("**/api/connectors/connect", (route) => route.fulfill({ json: {} }), { times: 1 });
  await catalog.locator('[data-act="cn-connect"]').click();
  await catalog.locator(".cn-error").waitFor();
  check(await catalog.locator(".cn-error").evaluate((el) => {
    const pane = el.closest(".cn-detail").getBoundingClientRect();
    const bounds = el.getBoundingClientRect();
    return bounds.top >= pane.top - 1 && bounds.bottom <= pane.bottom + 1;
  }), "the error scrolls into view above the action on a short screen");
  await catalog.locator('[data-act="cn-connect"]').click();
  await catalog.locator(".cn-done").waitFor();
  check(await panel.locator(".cn-row").count() === 2, "a signed catalogue card connects through the same endpoint and updates settings");
  await catalogBack.click();
  check(await carnet.getAttribute("data-access") === "saved" && fetches === 3, "connection updates the list without fetching the catalogue for every filter");
  await page.keyboard.press("Escape");
  await page.waitForFunction(() => document.activeElement?.matches('#reglages-connecteurs [data-act="cn-catalog"]'));
  await backToChat(page);
  const draft = "Draft 123";
  await page.fill("#composer-input", draft);
  if (cfg.isMobile) {
    await page.click("#btn-photo");
    await page.click("#plus-tools");
  } else await page.click("#btn-tools");
  const shortcut = page.locator('#slash-menu [data-act="cn-catalog"]');
  await shortcut.waitFor();
  if (cfg.isMobile) await page.setViewportSize({ width: 320, height: 568 });
  check(await page.locator("#slash-list").evaluate((list) => {
    const first = list.querySelector('[role="option"]').getBoundingClientRect();
    const menu = list.parentElement;
    return first.top >= menu.querySelector(".ss-head").getBoundingClientRect().bottom - 1
      && first.bottom <= Math.min(list.getBoundingClientRect().bottom, menu.getBoundingClientRect().bottom) + 1;
  }), "the shortcut leaves the first quick action visible, even on a short screen");
  await shot(page, cfg, "11-tools");
  if (cfg.isMobile) await shortcut.tap();
  else await shortcut.press("Enter");
  await catalog.locator(".cn-grid").waitFor();
  check(await page.locator("#slash-menu").isHidden() && await catalog.locator('[data-access=saved]').count() === 2, "tools opens the same catalogue with the current connections");
  await page.keyboard.press("Escape");
  await page.waitForFunction(() => document.activeElement?.id === "composer-input");
  check(await page.inputValue("#composer-input") === draft, "the draft is unchanged and the message box has focus again");
  // An old chat card can get a fresh signature without sending the question again.
  await ask(page, tx.add("Agenda"));
  const oldCard = lastCard(page);
  expectedStatus = 400;
  await page.route("**/api/connectors/connect", (route) => route.fulfill({
    status: 400, json: { detail: { code: "card_expired", message: "old signature" } },
  }), { times: 1 });
  await oldCard.locator('[data-act="cn-connect"]').click();
  const refresh = oldCard.locator('[data-act="cn-refresh"]');
  await refresh.waitFor();
  expectedStatus = null;
  await refresh.click();
  await catalog.locator(".cn-connect").waitFor();
  check(await catalog.locator(".cn-name").innerText() === "Agenda" && !(await page.locator(".cn-sheet[open]").count()),
    "a stale chat card opens the right catalogue entry without starting authorization");
  await page.keyboard.press("Escape");
  await page.waitForFunction(() => document.activeElement?.matches('[data-act="cn-refresh"]'));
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
