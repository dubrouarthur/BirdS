// The connector library of Bird AI Studio end to end (docs/STUDIO.md « Bibliothèque de connecteurs »), against the
// real app in demo mode with a fixture catalogue served in memory (tests/e2e/studio_connectors_server.py):
//   node tests/e2e/studio_connectors.spec.js           (starts the server itself on a free port, or PORT=…)
//   SHOTS=/tmp/shots ONLY=m360-dark node tests/e2e/studio_connectors.spec.js
//   LIVE=1 BIRD_PIN_DNS=0 SHOTS=… node tests/e2e/studio_connectors.spec.js   (the real catalogue: screenshots only)
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// At 1280 px and 360 px, light and dark, French and English:
//   - « Serveurs MCP » empty: « Parcourir la bibliothèque » first, « Ajouter par adresse » stays;
//   - the library: search (accents ignored, an empty result and its way out), category and access filters, cards with badges;
//   - the detail sheet: the live tool list with « lecture » / « demande votre accord », permissions, what leaves
//     Bird, the catalogue's facts; Escape gives the focus back to the card;
//   - a connector that asks nothing connects in one click and shows « Connecté »; it is an ordinary server in
//     « Mes serveurs »;
//   - a connector that asks for a token: no token says so, a wrong one is refused in words, the right one is
//     sealed (never in the page nor in localStorage), the official link opens apart (noopener);
//   - an OAuth-only connector opens its chat card with no automatic connection;
//   - from an agent: read-only tools pre-checked, the write tool left to the person, the size estimate, « Ajouter à
//     l'agent (n outils) », the 8-tool cap.
// No CSP or script error, no third-party request, no horizontal scroll. Screenshots: look at them.
const { chromium } = require("playwright");
const { navTo } = require("./nav-ui"); // the profile menu's entries (UI/UX batch B)
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const http = require("http");
const net = require("net");

const ROOT = path.resolve(__dirname, "..", "..");
const PY = process.env.PYTHON || path.join(ROOT, ".venv", "bin", "python");
const LIVE = process.env.LIVE === "1";
const TOKEN = "coffre-token-0123456789-SECRET"; // tests/fixtures/connectors_fixture.py
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
let PORT = Number(process.env.PORT || 0);
let URL = "";
fs.mkdirSync(OUT, { recursive: true });

const CONFIGS = [
  { name: "desk-light", lang: "en", viewport: { width: 1280, height: 900 }, colorScheme: "light" },
  { name: "desk-dark", lang: "fr", viewport: { width: 1280, height: 900 }, colorScheme: "dark" },
  { name: "m360-dark", lang: "fr", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
  { name: "m360-light", lang: "en", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
].filter((c) => !ONLY || c.name === ONLY);

const T = {
  fr: { browse: "Parcourir la bibliothèque", byUrl: "Ajouter par adresse", free: "sans compte", token: "jeton", soon: "hors Studio", connected: "Connecté", read: "lecture", write: "demande votre accord",
    none: /Aucun connecteur/, missing: /Saisissez le jeton/, refused: /refusé ce jeton/, add: /Ajouter à l'agent \(2 outils\)/, add3: /Ajouter à l'agent \(3 outils\)/, cost: /2 outils choisis · environ \d+ jetons/, oauth: /OAuth/, leaves: /part du serveur de Bird, jamais de votre navigateur/ },
  en: { browse: "Browse the library", byUrl: "Add by address", free: "no account", token: "token", soon: "outside Studio", connected: "Connected", read: "read", write: "asks for your go-ahead",
    none: /No connector matches/, missing: /Type the token/, refused: /refused this token/, add: /Add to the agent \(2 tools\)/, add3: /Add to the agent \(3 tools\)/, cost: /2 tools chosen · about \d+ tokens/, oauth: /OAuth/, leaves: /leaves from Bird's server, never from your browser/ },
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
    procs.push(spawn(PY, [path.join(ROOT, "tests", "e2e", "studio_connectors_server.py"), String(PORT), ...(LIVE ? ["--live"] : [])], { cwd: ROOT, stdio: "inherit" }));
    for (let i = 0; i < 80 && !(await up(URL + "api/health")); i++) await sleep(250);
  }
  return procs;
}

const noHScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1 && [...document.querySelectorAll("dialog[open]")].every((d) => d.scrollWidth <= d.clientWidth + 1));
const activeId = (page) => page.evaluate(() => document.activeElement?.id || "");

async function shot(page, cfg, name) {
  await sleep(300);
  check(await noHScroll(page), `no horizontal scroll (${name})`);
  await page.screenshot({ path: path.join(OUT, `connectors-${name}-${cfg.name}.png`) });
}

async function run(browser, cfg) {
  console.log(`\n${cfg.name}`);
  const { name, lang, ...options } = cfg;
  const tx = T[lang];
  const context = await browser.newContext(options);
  const page = await context.newPage();
  cfg.page = page;
  const errors = [];
  const third = [];
  const popups = [];
  page.on("console", (m) => m.type() === "error" && !/status of (401|422|429|502)/.test(m.text()) && errors.push(m.text())); // refusals the spec asks for
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("request", (r) => {
    if (!r.url().startsWith(URL) && !/^(data|blob):/.test(r.url())) third.push(r.url());
  });
  context.on("page", (p) => popups.push(p));
  await page.addInitScript((l) => {
    if (!localStorage.getItem("bird.prefs")) localStorage.setItem("bird.prefs", JSON.stringify({ lang: l, welcomed: true }));
  }, lang);
  await page.goto(URL);
  await page.waitForSelector("#composer-input");
  if (cfg.isMobile) await page.click("#btn-menu");
  await navTo(page, "#nav-studio");
  await page.waitForSelector("#sd-tab-servers");
  check(!(await page.evaluate(() => [...document.scripts, ...document.querySelectorAll("link")].some((x) => /studio-connectors/.test(x.src || x.href || "")))), "the library's code and style are not loaded before it is opened");
  await page.click("#sd-tab-servers");
  check(await page.locator("#sd-srv-mine").evaluate(el =>
    el.offsetHeight >= 36 && getComputedStyle(el).backgroundColor !== getComputedStyle(el.nextElementSibling).backgroundColor),
    "the current tab stands out before the catalogue loads");

  // ---- the empty tab: the library first, the address flow stays
  await page.waitForSelector("#sd-server-browse");
  check((await page.locator("#sd-server-browse").innerText()).trim() === tx.browse && (await page.locator("#sd-server-new").innerText()).trim() === tx.byUrl, "« Parcourir la bibliothèque » and « Ajouter par adresse » are both offered");
  await shot(page, cfg, "0-empty");
  await page.click("#sd-server-browse");
  await page.waitForSelector(".sdc-card");
  check((await page.getAttribute("#sd-srv-library", "aria-pressed")) === "true", "the switch says « Bibliothèque » is shown");
  const cards = await page.locator(".sdc-card").count();
  check(LIVE ? cards >= 6 : cards === 3, `the cards are drawn (${cards})`);
  await shot(page, cfg, "1-grid");
  if (LIVE) {
    // the real catalogue: screenshots of what a person sees, the flows are checked against the fixture
    await page.locator(".sdc-card").nth(3).scrollIntoViewIfNeeded();
    await shot(page, cfg, "1-grid-more");
    await page.click(".sdc-card .sd-card-link");
    await page.waitForSelector(".sdc-sheet .sdc-toollist, .sdc-sheet .sd-banner", { timeout: 20000 });
    await shot(page, cfg, "2-sheet");
    await page.keyboard.press("Escape");
    await page.click(".sdc-card .sdc-go");
    await page.waitForSelector(".sdc-card .sdc-state", { timeout: 20000 });
    await shot(page, cfg, "3-connected");
    check(errors.length === 0, `no CSP or script error${errors.length ? `: ${errors[0]}` : ""}`);
    check(third.length === 0, `the browser contacts no third party${third.length ? `: ${third[0]}` : ""}`);
    await context.close();
    return;
  }
  const badges = (id) => page.locator(`[data-connector="${id}"] .sdc-badge`).allInnerTexts();
  check((await badges("carnet")).join() === [tx.free, lang === "fr" ? "lecture seule" : "read-only"].join(), "an open connector says « sans compte » (and what its review observed)");
  check((await badges("coffre")).join() === tx.token && (await badges("agenda")).join() === tx.soon, "« jeton » and « hors Studio » are said on the cards");
  check((await page.locator('[data-connector="agenda"] .sdc-go').count()) === 0, "an OAuth-only connector offers no « Connecter »");

  // ---- search and categories
  await page.fill("#sdc-search", lang === "fr" ? "MEME jeton" : "SAME token");
  await page.waitForFunction(() => document.querySelectorAll(".sdc-card").length === 1);
  check((await page.locator(".sdc-card").getAttribute("data-connector")) === "coffre", "the search ignores case and accents, every word counts (« MEME jeton » finds « Le même carnet, derrière un jeton »)");
  await page.fill("#sdc-search", "zzzz");
  await page.waitForSelector(".sdc-none");
  check(tx.none.test(await page.locator(".sdc-none").innerText()) && (await page.locator("#sdc-status").innerText()).length > 0, "an empty result is said, and announced");
  await shot(page, cfg, "1b-none");
  await page.click("#sdc-reset");
  await page.waitForFunction(() => document.querySelectorAll(".sdc-card").length === 3);
  check((await activeId(page)) === "sdc-search", "« Tout afficher » puts the focus back in the search");
  await page.selectOption("#sdc-category", "agenda");
  check((await page.locator(".sdc-card").count()) === 1 && (await page.getAttribute(".sdc-card", "data-connector")) === "agenda", "filter by usage");
  await page.selectOption("#sdc-category", "");
  await page.click('[data-access="studio"]');
  check((await page.locator(".sdc-card").count()) === 2 && !(await page.locator(".sdc-card.is-soon").count()), "agents filter excludes OAuth");
  await page.click('[data-access="free"]');
  check((await page.getAttribute(".sdc-card", "data-connector")) === "carnet" && (await page.getAttribute('[data-access="free"]', "aria-pressed")) === "true", "no account filter excludes tokens and OAuth");
  await page.click('[data-access=""]');

  // ---- a broken or empty listing must not save a server
  const listing = "**/api/studio/mcp/connect";
  await page.route(listing, (route) => route.fulfill({ json: { tools: [] } }), { times: 1 });
  await page.click("#sdc-go-carnet");
  await page.waitForSelector(".sdc-card .sdc-msg[role=alert]");
  check(!(await page.locator(".sdc-card .sdc-state").count()), "a server with no usable tools is not connected");
  await page.route(listing, (route) => route.fulfill({ status: 502, json: { detail: { code: "unreachable" } } }), { times: 1 });

  // ---- the detail sheet of an open connector: live tools, permissions, privacy, keyboard
  await page.focus("#sdc-open-carnet");
  await page.keyboard.press("Enter");
  await page.waitForSelector("#sdc-list-retry");
  check(await page.isDisabled("#sdc-connect"), "the sheet blocks a connection when listing fails");
  await page.click("#sdc-list-retry");
  await page.waitForSelector(".sdc-sheet .sdc-toollist li");
  const rows = await page.locator(".sdc-sheet .sdc-toollist li").count();
  const marks = await page.locator(".sdc-sheet .sdc-toollist .sd-badge").allInnerTexts();
  check(rows === 3 && marks.filter((x) => x === tx.read).length === 2 && marks.filter((x) => x === tx.write).length === 1, "the tool list comes from the server: 2 read-only, 1 that asks first (whatever the catalogue said)");
  check(!(await page.locator(".sdc-sheet .sdc-badge.is-readonly").count()), "the live list overrides the earlier read-only review");
  check(tx.leaves.test(await page.locator(".sdc-sheet").innerText()), "what leaves Bird is said");
  check(await page.evaluate(() => { const d = document.querySelector(".sdc-sheet"); const b = document.getElementById("sdc-connect").getBoundingClientRect(); const r = d.getBoundingClientRect(); return d.scrollTop === 0 && b.bottom <= r.bottom + 1 && b.top >= r.top; }), "the sheet opens at its top with « Connecter » in view");
  check((await page.getAttribute(".sdc-sheet", "aria-labelledby")) === "sdc-sheet-title" && (await page.locator("#sdc-sheet-title").innerText()) === "Carnet", "the sheet is a dialog named after the connector");
  await shot(page, cfg, "2-sheet");
  await page.keyboard.press("Escape");
  check((await activeId(page)) === "sdc-open-carnet", "Escape closes the sheet and gives the focus back to the card");

  // ---- one click: connected, an ordinary server
  await page.click("#sdc-go-carnet");
  await page.waitForSelector('[data-connector="carnet"] .sdc-state');
  check((await page.locator('[data-connector="carnet"] .sdc-state').innerText()).trim() === tx.connected && (await page.locator('[data-connector="carnet"] .sdc-go').count()) === 0, "one click connects: the card says « Connecté »");
  check((await activeId(page)) === "sdc-agent-carnet", "after connecting, the focus is on the card's next step: « Utiliser dans un agent »");
  check((await page.locator("#sd-tab-servers .sd-tab-n").innerText()).trim() === "1", "the tab counts the new server");
  await shot(page, cfg, "3-connected");

  // ---- a token: asked in the sheet, refused in words, sealed, never kept in the page
  await page.click("#sdc-go-coffre");
  await page.waitForSelector(".sdc-sheet #sdc-token");
  check((await activeId(page)) === "sdc-token", "a connector that asks for a token opens on the token field");
  const link = page.locator(".sdc-sheet .sdc-token .sdc-link");
  check((await link.getAttribute("href")) === "https://coffre.example.com/tokens" && (await link.getAttribute("target")) === "_blank" && /noopener/.test(await link.getAttribute("rel")), "« Obtenir un jeton » is the official link, in a new tab, rel=noopener");
  await page.click("#sdc-connect");
  check(tx.missing.test(await page.locator("#sdc-msg").innerText()) && (await page.getAttribute("#sdc-token", "aria-invalid")) === "true", "no token: said on the field, nothing sent");
  await page.fill("#sdc-token", "not-the-token");
  await page.keyboard.press("Enter");
  await page.waitForFunction((re) => new RegExp(re).test(document.getElementById("sdc-msg")?.textContent || ""), tx.refused.source);
  check(true, "a wrong token is refused in words");
  await shot(page, cfg, "4-token");
  await page.fill("#sdc-token", TOKEN);
  await page.click("#sdc-connect");
  await page.waitForSelector('[data-connector="coffre"] .sdc-state');
  const stored = await page.evaluate(() => localStorage.getItem("bird.studio.v1") || "");
  check(!stored.includes(TOKEN) && stored.includes("bsk1.") && !(await page.content()).includes(TOKEN), "the token is sealed: never in the page nor in localStorage");
  check(popups.length === 0, "no tab was opened without a click on the link");

  // ---- OAuth only: said, not connectable
  await page.click("#sdc-open-agenda");
  await page.waitForSelector(".sdc-sheet");
  check(tx.oauth.test(await page.locator(".sdc-sheet #sdc-perm").innerText()) && (await page.locator(".sdc-sheet #sdc-connect").count()) === 0, "an OAuth-only connector says so and has no « Connecter »");
  await shot(page, cfg, "5-soon");
  await page.keyboard.press("Escape");

  // ---- a connected connector's sheet leads to « Mes serveurs »
  await page.click("#sdc-open-carnet");
  await page.waitForSelector("#sdc-manage");
  await page.click("#sdc-manage");
  await page.waitForSelector("#sd-lib-servers .sd-server");
  check((await page.locator("#sd-lib-servers .sd-server").count()) === 2 && (await page.getAttribute("#sd-srv-mine", "aria-pressed")) === "true", "the connectors are ordinary servers in « Mes serveurs »");
  check((await page.locator("#sd-server-new").innerText()).trim() === tx.byUrl, "« Ajouter par adresse » is still there");
  await shot(page, cfg, "6-mine");
  if (!LIVE) {
    // Replacement credentials must be tested before they can replace the working connection.
    const saved = () => page.evaluate(() => JSON.parse(localStorage.getItem("bird.studio.v1")).servers.find(s => /coffre/.test(s.url)));
    const before = await saved();
    const row = page.locator('#sd-lib-servers .sd-server[data-server="' + before.id + '"]');
    await row.locator("[data-edit-server]").click();
    await page.fill("#sd-srv-token", "wrong-replacement");
    await page.press("#sd-srv-token", "Enter");
    await page.waitForSelector("#sd-srv-msg.is-info");
    check(await page.isDisabled("#sd-srv-save"), "a rejected replacement cannot overwrite the saved token");
    check((await saved()).auth.sealed === before.auth.sealed, "the previous connection is intact");
    await page.fill("#sd-srv-token", TOKEN);
    check(await page.isDisabled("#sd-srv-save"), "the new token needs its own successful check");
    await page.press("#sd-srv-token", "Enter");
    await page.waitForSelector("#sd-srv-msg.is-ok");
    check(await page.isEnabled("#sd-srv-save"), "a successful reconnection enables saving again");
    await shot(page, cfg, "6-reconnect");
    await page.fill("#sd-srv-url", "invalid");
    check(await page.isDisabled("#sd-srv-save"), "changing the address invalidates the previous result immediately");
    await page.press("#sd-srv-url", "Escape");
  }

  // ---- from an agent: the tools are chosen in the sheet
  await page.evaluate(() => {
    const lib = JSON.parse(localStorage.getItem("bird.studio.v1"));
    lib.servers = lib.servers.filter((s) => !/carnet/.test(s.url)); // connect « Carnet » again, from the agent this time
    localStorage.setItem("bird.studio.v1", JSON.stringify(lib));
  });
  await page.reload(); // the address is still #studio: the Studio opens again, on its agents
  await page.waitForSelector(".sd-tpl-btn");
  await page.click(".sd-tpl-btn");
  await page.waitForSelector("#sd-pane-edit");
  await page.evaluate(() => document.querySelectorAll("#sd-pane-edit details").forEach((d) => (d.open = true)));
  await page.fill("#sd-name", "Brouillon de test");
  await page.waitForSelector("#sd-server-lib");
  await page.click("#sd-server-lib");
  await page.waitForSelector(".sdc-dialog .sdc-card");
  await shot(page, cfg, "7-agent-library");
  await page.click(".sdc-dialog #sdc-open-agenda");
  await page.click("#sdc-chat");
  await page.waitForSelector(".cn-catalog .cn-detail .cn-name");
  check((await page.locator(".cn-catalog .cn-name").innerText()).includes("Agenda"), "chat opens on the same connector without starting a connection");
  await page.keyboard.press("Escape");
  await page.waitForSelector(".cn-catalog", { state: "detached" });
  check(await page.isVisible(".sdc-sheet"), "closing the chat catalogue returns to the Studio sheet");
  await page.keyboard.press("Escape");
  await page.click(".sdc-dialog #sdc-go-carnet");
  await page.waitForSelector(".sdc-sheet .sdc-toollist input");
  const picks = await page.evaluate(() => [...document.querySelectorAll(".sdc-sheet .sdc-toollist input")].map((x) => [x.dataset.tool, x.checked]));
  check(JSON.stringify(picks) === JSON.stringify([["search_notes", true], ["create_note", false], ["planted", true]]), "read-only tools are pre-checked, the write tool is left to the person");
  check(tx.cost.test(await page.locator("#sdc-cost").innerText()) && tx.add.test(await page.locator("#sdc-connect").innerText()), "the estimate and « Ajouter à l'agent (2 outils) » follow the choice");
  await page.check('.sdc-sheet input[data-tool="create_note"]');
  check(tx.add3.test(await page.locator("#sdc-connect").innerText()), "checking a tool updates the button");
  await shot(page, cfg, "8-agent-sheet");
  await page.uncheck('.sdc-sheet input[data-tool="create_note"]');
  await page.click("#sdc-connect");
  await page.waitForSelector("#sd-pane-edit [data-server] .sd-tools input");
  await sleep(200);
  check((await page.locator("dialog[open]").count()) === 0, "both dialogs close once the connector is added");
  const linked = await page.evaluate(() => [...document.querySelectorAll("#sd-pane-edit [data-server] .sd-tools input")].filter((x) => x.checked).map((x) => x.dataset.tool));
  check(JSON.stringify(linked) === JSON.stringify(["search_notes", "planted"]), "the agent has the connector with the tools chosen");
  check(await page.evaluate(() => !!document.activeElement?.closest("#sd-pane-edit [data-server]")), "the focus is on the server just added, never on the page");
  check((await page.inputValue("#sd-name")) === "Brouillon de test", "the draft survives the nested catalogues");
  await shot(page, cfg, "9-agent-added");
  await page.click("#sd-server-lib");
  await page.waitForSelector(".sdc-dialog #sdc-go-carnet");
  check(await page.isVisible('.sdc-dialog [data-connector="carnet"] .sdc-state'), "the library shows the service is already in this agent");
  await page.click("#sdc-go-carnet");
  await page.check('.sdc-sheet input[data-tool="create_note"]');
  await page.click("#sdc-close");
  await page.keyboard.press("Escape");
  await page.waitForSelector(".sdc-dialog", { state: "detached" });
  check(!(await page.isChecked('#sd-pane-edit input[data-tool="create_note"]')), "cancel leaves the tool selection unchanged");

  check(errors.length === 0, `no CSP or script error${errors.length ? `: ${errors[0]}` : ""}`);
  check(third.length === 0, `the browser contacts no third party${third.length ? `: ${third[0]}` : ""}`);
  await context.close();
}

(async () => {
  const procs = await start().catch((e) => {
    console.error(`FAILED  ${e.message}`);
    process.exit(2);
  });
  const browser = await chromium.launch();
  try {
    for (const cfg of CONFIGS) {
      try {
        await run(browser, cfg);
      } catch (e) {
        failures += 1;
        console.error(`  FAILED  ${cfg.name}: ${e.message.split("\n").slice(0, 3).join(" / ")}`);
        await cfg.page?.screenshot({ path: path.join(OUT, `connectors-FAILED-${cfg.name}.png`) }).catch(() => null);
      }
    }
  } finally {
    await browser.close();
    for (const p of procs) p.kill();
  }
  console.log(failures ? `\n${failures} failure(s)` : "\nall good");
  process.exit(failures ? 1 : 0);
})();
