// Bird AI Studio end to end (docs/STUDIO.md), against the real app in demo mode and a real (fake) MCP server:
//   node tests/e2e/studio.spec.js            (starts both servers itself on free ports, or STUDIO_PORT / MCP_PORT)
//   SHOTS=/tmp/shots ONLY=desk-light node tests/e2e/studio.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// At 1440 px and 360 px, light and dark, French and English:
//   - the happy path « modèle → test → utiliser » from the chat home, in 6 clicks at most (desktop; the profile menu's click included);
//   - the same instructions in Flow and text mode, reordering steps, opening Tester and undoing the edits;
//   - the tool switches: 36×20 at least, a different track colour on and off;
//   - a skill written with the simple form (Nom, Quand l'utiliser, Méthode), saved once on a double click;
//   - an MCP server (Streamable HTTP, SSE answers, bearer token) from the Servers tab: a private address refused by
//     the server, the token asked only after the server's 401; the token never stays in the page nor in
//     localStorage (sealed only);
//   - the same server added inline from the agent: read-only tools pre-checked, the write tool left unchecked
//     (checked by hand: it asks before each use); tested in « Tester » (the MCP tool really called, its step card
//     unfolds); focus never on BODY after publish, a pane switch or a dialog;
//   - the draft kept on reload (#studio/agent/<id>), browser Back to the list; the history (change summary,
//     instructions diff, restore); export named without accents (« assistant-reunions »);
//   - the composer's agent picker: « Bird », then the agent, each option really under the pointer;
//   - in the chat: the hello and starter, an answer under the agent's byline, a write tool that asks first
//     (« Autoriser »), then the note created on the MCP server; delete with « Annuler ».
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
// free ports by default; a port given and already taken fails at once (another session's server answers otherwise,
// without BIRD_STUDIO_DEV_MCP, and the spec fails in ways that look like bugs). REUSE=1 runs against servers already up.
let PORT = Number(process.env.STUDIO_PORT || 0);
let MCP_PORT = Number(process.env.MCP_PORT || 0);
let URL = "";
let MCP_URL = "";
const TOKEN = "carnet-e2e-token-0123456789";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
fs.mkdirSync(OUT, { recursive: true });

const CONFIGS = [
  { name: "desk-light", lang: "fr", viewport: { width: 1440, height: 960 }, colorScheme: "light" },
  { name: "desk-dark", lang: "en", viewport: { width: 1440, height: 960 }, colorScheme: "dark" },
  { name: "m360-light", lang: "fr", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark", lang: "en", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
].filter((c) => !ONLY || c.name === ONLY);

const T = {
  fr: { where: /dans ce navigateur uniquement/, valid: /Valide · compte-rendu/, read: "lecture", write: "demande votre accord", ask: "Que dit le carnet sur le budget ?", note: "Crée une note Courses du samedi", by: "agent Bird",
    name: "Assistant réunions", slug: "assistant-reunions", needs: /demande un jeton/, exists: /Déjà dans votre bibliothèque · Carnet/, hello: "Bonjour", limited: /demandes.*message est conservé/, agentPh: /Comptes rendus/, title: "Compte rendu", when: "Rédiger un compte rendu de réunion structuré avec décisions et actions.", method: "1. Décisions\n2. Actions\n3. Points ouverts" },
  en: { where: /in this browser only/, valid: /Valid · compte-rendu/, read: "read", write: "asks for your go-ahead", ask: "What does the notebook say about the budget?", note: "Create a note Saturday shopping", by: "Bird agent",
    name: "Meeting assistant", slug: "meeting-assistant", needs: /asks for a token/, exists: /Already in your library · Carnet/, hello: "Hello", limited: /requests.*message is still here/, agentPh: /Meeting minutes/, title: "Compte rendu", when: "Write structured meeting minutes with decisions and actions.", method: "1. Decisions\n2. Actions\n3. Open points" },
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
const taken = (port) => new Promise((resolve) => {
  const srv = net.createServer().once("error", () => resolve(true)).listen(port, "127.0.0.1", () => srv.close(() => resolve(false)));
});

async function start() {
  const reuse = process.env.REUSE === "1";
  for (const [label, port] of [["STUDIO_PORT", PORT], ["MCP_PORT", MCP_PORT]])
    if (port && !reuse && (await taken(port))) throw new Error(`${label} ${port} is already in use: pick a free port, or REUSE=1 to run against it`);
  PORT = PORT || (await freePort());
  MCP_PORT = MCP_PORT || (await freePort());
  URL = `http://127.0.0.1:${PORT}/`;
  MCP_URL = `http://127.0.0.1:${MCP_PORT}/mcp`;
  const procs = [];
  if (!(await up(`http://127.0.0.1:${MCP_PORT}/`))) {
    procs.push(spawn(PY, [path.join(ROOT, "tests", "fixtures", "fake_mcp.py"), "--port", String(MCP_PORT), "--sse", "--token", TOKEN], { cwd: ROOT, stdio: "inherit" }));
  }
  if (!(await up(URL + "api/health"))) {
    procs.push(spawn(PY, [path.join(ROOT, "scripts", "serve.py"), "--demo", "--port", String(PORT)], {
      cwd: ROOT, stdio: "inherit", env: { ...process.env, BIRD_STUDIO_DEV_MCP: `http://127.0.0.1:${MCP_PORT}`, BIRD_STUDIO_CONNECTS_PER_MIN: "120", BIRD_RATE_LIMIT: "0" }, // four runs in a row from one address
    }));
  }
  for (let i = 0; i < 80 && !((await up(URL + "api/health")) && (await up(`http://127.0.0.1:${MCP_PORT}/`))); i++) await sleep(250);
  return procs;
}

const noHScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
const focused = (page) => page.evaluate(() => document.activeElement?.tagName || "");

async function shot(page, cfg, name) {
  await sleep(250);
  await page.screenshot({ path: path.join(OUT, `studio-${name}-${cfg.name}.png`) });
}

async function openStudio(page, mobile) {
  if (mobile) await page.click("#btn-menu");
  await navTo(page, "#nav-studio");
  await page.waitForSelector("#view-studio-body .sd-tabs, #view-studio-body .sd-top");
}

/** Publish and wait for « Publié · vN ». */
async function publish(page, v) {
  await page.click("#sd-save");
  await page.waitForFunction((n) => new RegExp(`v${n}\\b`).test(document.getElementById("sd-status")?.textContent || ""), v);
}

async function run(browser, cfg) {
  console.log(`\n${cfg.name}`);
  const { name, lang, ...options } = cfg;
  const tx = T[lang];
  const mobile = !!cfg.isMobile;
  const context = await browser.newContext({ ...options, acceptDownloads: true });
  const page = await context.newPage();
  cfg.page = page; // a failure leaves a screenshot of where it stopped
  const errors = [];
  const third = [];
  page.on("console", (m) => m.type() === "error" && !/status of (401|422|429|502)/.test(m.text()) && errors.push(m.text())); // refusals the spec asks for
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("request", (r) => {
    if (!r.url().startsWith(URL) && !/^(data|blob):/.test(r.url())) third.push(r.url());
  });
  await page.addInitScript((l) => {
    if (!localStorage.getItem("bird.prefs")) localStorage.setItem("bird.prefs", JSON.stringify({ lang: l, welcomed: true }));
  }, lang);
  await page.goto(URL);
  await page.waitForSelector("#composer-input");

  // ---- the happy path « modèle → test → utiliser », clicks counted from the chat home
  let clicks = 0;
  const click = async (sel) => ((clicks += 1), page.click(sel));
  if (mobile) await click("#btn-menu");
  await click("#nav-studio");
  await page.waitForSelector(".sd-tpl-btn");
  check(tx.where.test(await page.locator("#sd-where").innerText()), "the storage is said: this browser only");
  await shot(page, cfg, "empty");
  check(await page.locator("#nav-studio").getAttribute("aria-current") === "page", "Studio is a direct, active sidebar item");
  await page.click(".sd-ideas button:nth-child(2)");
  const prompt = await page.inputValue("#sd-describe");
  await page.click("#sd-tab-skills");
  await page.click("#sd-tab-agents");
  check(prompt.length > 40 && await page.inputValue("#sd-describe") === prompt, "an example remains editable across tabs");
  await page.fill("#sd-describe", "");
  await click('.sd-tpl-btn[data-template="minutes"]');
  await page.waitForSelector("#sd-pane-edit");
  check(/#studio\/agent\/agent-/.test(await page.evaluate(() => location.hash)), "the workspace has its address (#studio/agent/<id>)");
  const top = await page.evaluate(() => ({ first: document.querySelector("#sd-pane-edit :is(input, textarea)").getBoundingClientRect().top, input: document.getElementById("sd-test-input").getBoundingClientRect().bottom }));
  // a phone's workspace bar has two lines since 11/12/2026 (the name and status whole, « Utiliser dans le chat » in
  // words): the first field starts lower, still in the first fifth of the screen
  check(top.first < (mobile ? 180 : 160) && top.input <= (mobile ? 9999 : 960), `the first field (${Math.round(top.first)}) and, on a desktop, the test input (${Math.round(top.input)}) are in view`);
  await shot(page, cfg, "editor");
  for (const id of ["sd-s-servers", "sd-s-tools", "sd-s-sources", "sd-instructions"]) {
    await page.click(`.sd-jumps [aria-controls="${id}"]`);
    check(await page.evaluate((id) => {
      const el = document.getElementById(id);
      const rect = el.getBoundingClientRect();
      return document.activeElement === el && rect.top >= document.querySelector(".sd-jumps").getBoundingClientRect().bottom - 1 && rect.top < innerHeight;
    }, id), "jump to " + id + " stays visible and transfers focus");
  }
  // An optional detour through Flow. Its edits belong to the same draft and must not run a test on their own.
  const original = await page.inputValue("#sd-instructions");
  const [first, second] = lang === "fr" ? ["Résumer les décisions", "Relire les notes"] : ["Summarize decisions", "Review the notes"];
  const act = (target) => mobile ? target.tap() : target.click();
  const flow = page.locator("#sd-flow");
  const steps = flow.locator(".sf-step");
  const next = flow.locator("#sd-flow-next");
  await act(page.locator("#sd-flow-open"));
  await act(page.locator('.sd-jumps [aria-controls="sd-flow-goal"]'));
  check(await flow.locator(".sf-goal:focus").isVisible(), "Instructions focuses the mission without changing views");
  await next.fill(first);
  await next.press("Enter");
  await next.fill(second);
  await act(flow.locator("#sd-flow-add"));
  await steps.nth(1).waitFor();
  check(await steps.count() === 2, "Enter and Add each create one flow step");
  await act(steps.nth(1).locator("[data-move=up]"));
  const ordered = await page.inputValue("#sd-instructions");
  check(ordered.startsWith(original) && ordered.endsWith(`1. ${second}\n2. ${first}`), "moving a step updates the numbered instructions immediately");
  check(await flow.evaluate((el) => el.scrollWidth <= el.clientWidth + 1) && await noHScroll(page), "no horizontal scroll (flow)");
  if (mobile) await steps.first().evaluate((el) => el.scrollIntoView({ block: "center" }));
  else await flow.evaluate(el => el.closest(".sd-field").scrollIntoView({ block: "start" }));
  await shot(page, cfg, "flow");
  await act(page.locator("#sd-flow-close"));
  await flow.waitFor({ state: "hidden" });
  check(await page.isVisible("#sd-instructions") && await page.inputValue("#sd-instructions") === ordered, "text mode shows the same instructions");
  await act(page.locator("#sd-flow-open"));
  await flow.waitFor(); // dynamic import on each open, including a tap on a busy mobile device
  check(await steps.count() === 2 && await steps.first().locator("input").inputValue() === second &&
    await steps.last().locator("input").inputValue() === first, "reopening the flow preserves both steps in order");
  await act(page.locator("#sd-flow-test"));
  await page.waitForSelector("#sd-test-input:focus");
  check(await page.locator("#sd-test-input:focus").isVisible() && (!mobile || await page.getAttribute("#sd-ptab-test", "aria-selected") === "true"),
    "Test in Flow opens Tester and focuses the prompt");
  if (mobile) await page.tap("#sd-ptab-edit");
  await act(steps.first().locator("[data-move=down]"));
  check(await steps.first().locator("input").inputValue() === first, "moving a flow step down restores its position");
  await act(steps.last().locator("[data-remove]"));
  await act(steps.first().locator("[data-remove]"));
  check(await steps.count() === 0 && await page.inputValue("#sd-instructions") === original, "removing both steps restores the complete template");
  await act(page.locator("#sd-flow-close"));
  if (mobile) await click("#sd-ptab-test");
  const [testRequest] = await Promise.all([page.waitForRequest("**/api/chat"), click(".sd-test-empty .sd-starter")]);
  check(testRequest.postDataJSON().studio?.agent?.instructions === original, "Tester receives the restored instructions without deleted steps");
  await page.waitForSelector(".sd-msg-bot .sd-msg-actions", { timeout: 15000 });
  check((await page.evaluate(() => document.activeElement?.id)) === "sd-test-input", "a Tester starter leaves the focus in the test box");
  check(!await page.locator("#sd-test-log .sd-step").count(), "configured tools alone never appear as test activity");
  await shot(page, cfg, "tester");
  // a failed test says it in words (never « HTTP 429 » or « Failed to fetch »), with « Réessayer » under the turn
  let limitedRequests = 0;
  await page.route("**/api/chat", (r) => {
    limitedRequests++;
    return r.fulfill({ status: 429, headers: lang === "fr" ? { "Retry-After": "2" } : {},
      json: { detail: { code: lang === "fr" ? "concurrency_limit" : "rate_limited",
        retry_after: lang === "fr" ? 60 : 2, message: "gateway diagnostic" } } });
  });
  await page.fill("#sd-test-input", tx.hello);
  await page.press("#sd-test-input", lang === "fr" ? "Enter" : "Control+Enter");
  await page.waitForSelector("[data-sd-retry]");
  const failText = await page.locator(".sd-msg-fail").textContent();
  check(!/HTTP|Failed|fetch|gateway/.test(failText) && tx.limited.test(failText), "429 explains the wait without a gateway diagnostic");
  check(await page.isDisabled("[data-sd-retry]") && failText.includes("2 s.") &&
    await page.locator(".sd-msg-user").last().innerText() === tx.hello, "the failed prompt remains and retry waits for the server delay");
  // the log follows to the end two frames after the turn (its real height measured): « Réessayer » under the pointer
  const retryHit = await page.waitForFunction(() => {
    const r = document.querySelector("[data-sd-retry]").getBoundingClientRect();
    return !!document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)?.closest("[data-sd-retry]");
  }, null, { timeout: 2000 }).then(() => true, () => false);
  check(retryHit, "« Réessayer » is in view, not under the test box");
  await shot(page, cfg, "tester-error");
  await page.waitForSelector("[data-sd-retry]:enabled", { timeout: 5000 });
  check(limitedRequests === 1 && !/\d+ s\./.test(await page.locator(".sd-msg-fail").textContent()), "no automatic retries or stale countdown");
  await page.unroute("**/api/chat");
  await page.click("[data-sd-retry]");
  await page.waitForFunction(() => !document.querySelector("[data-sd-retry]") && document.querySelectorAll(".sd-msg-bot .sd-msg-actions").length >= 2, null, { timeout: 15000 });
  check(true, "« Réessayer » runs the turn again");
  await click("#sd-use");
  await page.waitForSelector("#sd-hello:not([hidden]) .sd-hello-name");
  await sleep(100);
  const chatFocus = await page.evaluate(() => document.activeElement?.id || document.activeElement?.tagName);
  check(mobile ? chatFocus !== "composer-input" : chatFocus === "composer-input", `« Utiliser » lands on the chat ${mobile ? "with the keyboard down" : "ready to type"} (${chatFocus})`);
  check(clicks <= (mobile ? 6 : 5), `template → test → use in ${clicks} clicks`);
  check((await page.locator("#sd-pick").count()) === 1, "the composer shows the agent chip");
  // the agent stays in sight (a phone's one-row composer too) and its placeholder does not rotate to Bird's examples
  check(await page.locator("#sd-pick").isVisible(), "the agent chip is visible in the composer");
  const ph0 = await page.getAttribute("#composer-input", "placeholder");
  await page.locator("#composer-input").evaluate((el) => el.blur());
  await sleep(5000);
  const ph1 = await page.getAttribute("#composer-input", "placeholder");
  check(ph0 === ph1 && tx.agentPh.test(ph1), `the placeholder names the agent and stays (${ph1})`);

  // ---- back to the Studio: the agent, renamed, with a skill and an MCP server
  await openStudio(page, mobile);
  if (await page.locator(".sd-top").count()) await page.click(".sd-back");
  await page.waitForSelector(".sd-card [data-use]");
  await shot(page, cfg, "list");

  // a skill, with the simple form; a double click saves it once
  await page.click("#sd-tab-skills");
  await page.click("#sd-skill-new");
  await page.click("#sd-sk-tab-file");
  await page.fill("#sd-skill-text", "---\nname: Mauvais Nom\n---\nx");
  check(await page.locator("#sd-skill-save").isDisabled(), "an invalid SKILL.md cannot be saved");
  await page.click("#sd-sk-tab-form");
  await page.fill("#sd-skill-title", tx.title);
  await page.fill("#sd-skill-when", tx.when);
  await page.fill("#sd-skill-method", tx.method);
  await page.waitForFunction((re) => new RegExp(re).test(document.getElementById("sd-skill-check")?.textContent || ""), tx.valid.source);
  check(true, "the form makes a valid SKILL.md (name derived from the title)");
  await shot(page, cfg, "skill");
  await page.dblclick("#sd-skill-save");
  await page.waitForSelector("#sd-panel .sd-row-name");
  await sleep(300);
  const named = await page.evaluate(() => JSON.parse(localStorage.getItem("bird.studio.v1") || "{}").skills.filter((x) => x.name === "compte-rendu").length);
  check(named === 1, "a double click saves the skill once");

  // the Servers tab: inline, a private address refused, the token asked after a 401
  await page.click("#sd-tab-servers");
  await page.click("#sd-server-new");
  await page.fill("#sd-srv-url", "http://169.254.169.254/latest/");
  await page.press("#sd-srv-url", "Enter");
  await page.waitForSelector("#sd-srv-msg.is-bad");
  check(true, "a private address is refused by the server");
  await page.fill("#sd-srv-url", MCP_URL);
  await page.press("#sd-srv-url", "Enter");
  await page.waitForFunction((re) => new RegExp(re).test(document.getElementById("sd-srv-msg")?.textContent || ""), tx.needs.source);
  check(await page.locator("#sd-srv-token").isVisible(), "the token field appears after the server's 401");
  await page.fill("#sd-srv-token", TOKEN);
  await page.press("#sd-srv-token", "Enter");
  await page.waitForSelector(".sd-tools-read li");
  const listing = await page.locator(".sd-listing").innerText();
  check(listing.includes("Chercher dans le carnet") && listing.includes(tx.read) && listing.includes(tx.write), "the tools are listed with read / write");
  await page.fill("#sd-srv-label", "Carnet");
  await shot(page, cfg, "mcp");
  await page.click("#sd-srv-save");
  await page.waitForSelector("#sd-lib-servers [data-edit-server]");
  const stored = await page.evaluate(() => localStorage.getItem("bird.studio.v1") || "");
  check(!stored.includes(TOKEN) && stored.includes("bsk1."), "localStorage holds the sealed token only");
  check(!(await page.content()).includes(TOKEN), "the token is gone from the page");

  // the agent: renamed, its skill, a second server added inline from the agent
  await page.click("#sd-tab-agents");
  await page.click(".sd-card:not(.sd-card-new) .sd-card-link");
  await page.waitForSelector("#sd-name");
  await page.fill("#sd-name", tx.name);
  const sw = async () => page.evaluate(() => {
    const s = document.getElementById("sd-sw-web");
    const tr = s.querySelector(".switch-track").getBoundingClientRect();
    return { w: tr.width, h: tr.height, bg: getComputedStyle(s.querySelector(".switch-track")).backgroundColor, on: s.getAttribute("aria-checked") };
  });
  const off = await sw();
  await page.click("#sd-sw-web");
  await sleep(200);
  const on = await sw();
  check(off.w >= 36 && off.h >= 20 && on.on === "true" && off.on === "false" && on.bg !== off.bg, `a switch is 36×20 and its track changes colour (${off.bg} → ${on.bg})`);
  check((await page.locator("#sd-s-tools").innerText()).match(/2/), "the tools title counts the families on");
  // skills and servers are in view (« Avancé » holds only the reasoning level since 11/12/2026)
  await page.check(".sd-checks input[type=checkbox]");
  // the library's server the agent does not use yet: one line, « Ajouter », no tool list
  check((await page.locator("#sd-servers [data-link-server]").count()) === 1 && !(await page.locator("#sd-servers .sd-tools input").count()),
    "a library server not used by the agent is one line (« Ajouter »), its tools folded");
  // the same address typed again from the agent: that server, never a second card
  await page.click("#sd-server-add");
  await page.fill(".sd-server.is-new #sd-srv-url", MCP_URL);
  await page.press(".sd-server.is-new #sd-srv-url", "Enter");
  await page.waitForFunction((re) => new RegExp(re).test(document.querySelector(".sd-server.is-new #sd-srv-msg")?.textContent || ""), tx.exists.source);
  check(true, "the same address again says « Déjà dans votre bibliothèque »");
  // the address edited away (here into an invalid one): « Utiliser ce serveur » goes, nothing is linked on save
  await page.fill(".sd-server.is-new #sd-srv-url", "notanurl");
  check(await page.locator(".sd-server.is-new #sd-srv-save").isDisabled(), "an address edited away from the library's server: save is off");
  await page.fill(".sd-server.is-new #sd-srv-url", MCP_URL);
  await page.press(".sd-server.is-new #sd-srv-url", "Enter");
  await page.waitForFunction((re) => new RegExp(re).test(document.querySelector(".sd-server.is-new #sd-srv-msg")?.textContent || ""), tx.exists.source);
  await shot(page, cfg, "mcp-inline");
  await page.click(".sd-server.is-new #sd-srv-save");
  await page.waitForFunction(() => !document.querySelector(".sd-server.is-new"));
  const servers = await page.evaluate(() => JSON.parse(localStorage.getItem("bird.studio.v1") || "{}").servers.length);
  check(servers === 1 && (await page.locator("#sd-servers .sd-server[data-server]").count()) === 1, `one server in the library and one card (${servers})`);
  const pre = await page.evaluate(() => Object.fromEntries([...document.querySelectorAll("#sd-servers .sd-server .sd-tools input")].map((i) => [i.dataset.tool, i.checked])));
  check(pre.search_notes === true && pre.create_note === false, `read-only tools pre-checked, the write tool not (${JSON.stringify(pre)})`);
  await page.check('#sd-servers .sd-server .sd-tools input[data-tool="create_note"]');
  check(/^3 \/ 8/.test(await page.locator("#sd-mcp-count").innerText()), "MCP tools counted (3 / 8)");
  await shot(page, cfg, "advanced");
  await publish(page, 2); // version 1 was published by « Utiliser dans le chat »
  check((await focused(page)) !== "BODY", "focus is not on BODY after publishing");

  // « Tester »: the MCP tool, its step card unfolds
  if (mobile) {
    await page.click("#sd-ptab-test");
    check((await focused(page)) !== "BODY", "focus is not on BODY after a pane switch");
  }
  // Hold the first request so the next draft is typed while the response is still in flight.
  let release;
  const pending = new Promise(resolve => { release = resolve; });
  await page.route("**/api/chat", async r => { await pending; await r.continue(); }, { times: 1 });
  await page.fill("#sd-test-input", tx.ask);
  const firstTest = page.waitForRequest("**/api/chat");
  await page.press("#sd-test-input", lang === "fr" ? "Enter" : "Control+Enter");
  await firstTest;
  try {
    await page.fill("#sd-test-input", tx.note);
    await page.press("#sd-test-input", "Enter");
    const wait = page.locator("#sd-test-status.sd-wait");
    check(await wait.isVisible() && (await wait.textContent()).includes(lang === "fr" ? "Brouillon" : "Draft") &&
      await page.inputValue("#sd-test-input") === tx.note, "early Enter explains why the next draft is still in the box");
  } finally { release(); }
  await page.waitForFunction(() => /Réunion budget 2027/.test(document.getElementById("sd-test-log")?.textContent || ""), null, { timeout: 15000 });
  check(true, "« Tester » answers with the MCP tool's result");
  const lastReply = page.locator("#sd-test-log .sd-msg-bot").last();
  const activity = lastReply.locator(".sd-step-card > summary");
  check(await activity.count() === 1 && (await activity.innerText()).includes("Chercher dans le carnet") &&
    (await activity.innerText()).includes(lang === "fr" ? "terminé" : "done"), "a completed test shows only the called tool, once");
  await page.click(".sd-step-card > summary");
  const card = page.locator(".sd-step-card .mcp-card").first();
  check((await card.isVisible()) && (await card.getAttribute("data-mcp-server")) === "Carnet" && /search_notes/.test(await card.innerText()) && /Réunion budget 2027/.test(await card.innerText()) && !/[{}]/.test(await card.innerText()),
    "an MCP step unfolds as a card: the server, the tool, what was sent and the answer in words, no raw JSON");
  await shot(page, cfg, "tester-mcp");

  // The demo MCP server asks before writing. Declining resumes without info.studio on the final step.
  await page.waitForSelector("#sd-test-send:not(.is-stop)");
  check(await page.inputValue("#sd-test-input") === tx.note && !await page.locator(".sd-wait").count(),
    "the draft stays ready when the reply is complete, without auto-sending");
  await page.press("#sd-test-input", "Enter");
  await page.waitForSelector("[data-sd-deny]");
  check(!await activity.count(), "a pending approval is not listed as a tool already running");
  await page.click("[data-sd-deny]");
  await lastReply.locator(".sd-step.is-denied").waitFor();
  check(await activity.count() === 1 && (await activity.innerText()).includes("Créer une note") &&
    (await activity.innerText()).includes(lang === "fr" ? "refusé" : "denied") && !await lastReply.locator(".sd-step-source").count(),
    "a declined action keeps the connector label without claiming execution");
  await lastReply.locator(".sd-msg-actions").waitFor();

  // Simulate a connector failure, including a duplicate terminal frame and another available but unused tool.
  const lookup = lang === "fr" ? "Recherche · Carnet" : "Lookup · Carnet";
  const offline = lang === "fr" ? "Le carnet est hors ligne." : "The notebook is offline.";
  const failure = { type: "step", index: 0, tool: "lookup", status: "error", summary: offline };
  const frames = [{ type: "studio", tools: { lookup, unused: "Unused" } },
    { ...failure, status: "running" }, failure, failure, { type: "answer", content: offline }];
  await page.route("**/api/chat", r => r.fulfill({ contentType: "text/event-stream",
    body: frames.map(e => `data: ${JSON.stringify(e)}\n\n`).join("") }), { times: 1 });
  await page.fill("#sd-test-input", tx.ask);
  await page.press("#sd-test-input", "Enter");
  await lastReply.locator(".sd-step.is-error").waitFor();
  check(await activity.count() === 1 && (await activity.innerText()).includes(lookup) &&
    (await activity.innerText()).includes(lang === "fr" ? "échec" : "failed") && !(await lastReply.innerText()).includes("Unused"),
    "one failed action, with the supplied label and no extra tool");
  if (mobile) {
    await page.locator("#sd-test-log").evaluate(el => { el.scrollTop = 0; });
    const jump = page.locator("#sd-test-jump");
    await jump.waitFor();
    check((await jump.boundingBox()).width <= 48 && !!(await jump.getAttribute("aria-label")),
      "a named compact arrow leaves the messages readable on mobile");
    await jump.click();
    await page.waitForFunction(() => {
      const log = document.getElementById("sd-test-log");
      return log.scrollHeight - log.clientHeight - log.scrollTop < 2 && document.getElementById("sd-test-jump").hidden;
    }, null, { timeout: 5000 });
  }
  await shot(page, cfg, "tester-outcomes");
  await checkInterruptedReplies(page, lang, check);
  if (mobile) await page.click("#sd-ptab-edit");

  // the draft survives a reload; Back goes to the list
  await page.fill("#sd-description", "v2");
  await sleep(800);
  const hash = await page.evaluate(() => location.hash);
  await page.reload();
  await page.waitForSelector("#sd-description");
  check((await page.inputValue("#sd-description")) === "v2" && (await page.evaluate(() => location.hash)) === hash, "the draft is back after a reload, on its address");
  check((await page.locator("#sd-banner").count()) === 1, "the restored draft says so (« Revenir à la version 2 »)");
  await page.focus("#sd-instructions");
  await page.keyboard.press("Escape");
  await sleep(150);
  check((await page.locator("#sd-pane-edit").isVisible()) && (await page.evaluate(() => location.hash)) === hash, "Escape in a field keeps the workspace open");
  check((await focused(page)) !== "BODY", "Escape in a field: the focus stays in the pane");
  // « Améliorer avec Bird » (the demo's script): the agent changed, never replaced; « Annuler » puts it back
  const before = await page.inputValue("#sd-instructions");
  await page.fill("#sd-refine", lang === "fr" ? "plus formel et ajoute la météo" : "more formal and add the weather");
  await page.press("#sd-refine", "Enter");
  await page.waitForSelector("#sd-ai-undo");
  const refined = await page.inputValue("#sd-instructions");
  check((await page.inputValue("#sd-name")) === tx.name && refined.startsWith(before) && refined.length > before.length, "« Améliorer » keeps the name and the instructions, adds the request");
  check((await page.evaluate(() => document.activeElement?.id)) === "sd-refine", "« Améliorer »: the focus stays in its box");
  await shot(page, cfg, "improve");
  await page.click("#sd-ai-undo");
  check((await page.inputValue("#sd-instructions")) === before, "« Annuler » puts the agent back");
  await publish(page, 3);

  // history: change summary, diff, restore
  if (mobile) {
    await page.click("#sd-more");
    await page.click('.sd-pop-item[data-act="versions"]');
  } else await page.click("#sd-history");
  await page.waitForSelector(".sd-version [data-restore]");
  check(/v2|Description/.test(await page.locator(".sd-version-sum").first().innerText()), "a version says what changed");
  await shot(page, cfg, "versions");
  await page.click(".sd-version [data-restore]");
  await page.waitForFunction(() => document.getElementById("sd-description")?.value !== "v2");
  check(/v4\b/.test(await page.locator("#sd-status").innerText()), "version 1 restored (as version 4)");
  check((await focused(page)) !== "BODY", "focus is not on BODY after the history dialog");

  // export: an accent-free file name
  await page.click("#sd-more");
  const [dl] = await Promise.all([page.waitForEvent("download"), page.click('.sd-pop-item[data-act="export"]')]);
  const file = fs.readFileSync(await dl.path(), "utf8");
  check(dl.suggestedFilename() === `${tx.slug}.bird-agent.json`, `export named ${dl.suggestedFilename()}`);
  check(file.includes('"format": "bird-agent"') && !file.includes("bsk1.") && !file.includes(TOKEN), "the export holds no token");

  // Back from the workspace goes to the list
  await page.goBack();
  await page.waitForSelector(".sd-card [data-use]");
  check(true, "browser Back: from the workspace to the list");
  // a way back to the chat is always in sight: the back arrow on a phone (or with the sidebar closed), « Nouvelle
  // conversation » in the open sidebar on a large screen, even on a first visit with no conversation yet
  check(await page.locator(cfg.isMobile ? "#btn-back" : "#btn-new").isVisible(), "the list has a visible way back to the chat; the workspace only its own back arrow");
  await page.goForward();
  await page.waitForSelector("#sd-pane-edit");
  check(/#studio\/agent\//.test(await page.evaluate(() => location.hash)), "browser Forward: the workspace again, on its address");
  check(!(await page.locator("#btn-back").isVisible()), "one back arrow in the workspace");
  check(/· Bird AI Studio$/.test(await page.title()), `the tab names the agent (${await page.title()})`);
  await page.goBack();
  await page.waitForSelector(".sd-card [data-use]");
  // a template only looked at leaves nothing behind
  const cards = await page.locator(".sd-card:not(.sd-card-new)").count();
  await page.click("#sd-tpl-more > summary");
  await page.click('#sd-tpl-more .sd-tpl-btn[data-template="minutes"]');
  await page.waitForSelector("#sd-pane-edit");
  await page.click(".sd-back");
  await page.waitForSelector(".sd-card [data-use]");
  check((await page.locator(".sd-card:not(.sd-card-new)").count()) === cards && !(await page.locator(".sd-card.is-draft").count()), "a template opened and left untouched is not a draft");

  // ---- in the chat: picker, hello, byline, a write tool asks first
  await page.click(".sd-card [data-use]");
  await page.waitForSelector("#sd-hello:not([hidden]) .sd-hello-name");
  await page.click("#sd-pick");
  await page.waitForSelector("#sd-menu .sd-opt");
  await sleep(450); // the sheet slides in on a phone
  const hit = await page.evaluate(() => [...document.querySelectorAll("#sd-menu .sd-opt")].every((o) => {
    const r = o.getBoundingClientRect();
    return o.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)) && r.left >= 0 && r.right <= innerWidth;
  }));
  check(hit, "every picker option is under the pointer, inside the screen");
  await shot(page, cfg, "picker");
  await page.click('#sd-menu .sd-opt[data-agent=""]');
  check(!(await page.locator("#sd-pick").getAttribute("class")).includes("is-on"), "« Bird » chosen: the chip says no agent");
  await page.click("#sd-pick");
  await page.click("#sd-menu .sd-opt[data-agent]:not([data-agent=''])");
  check((await page.locator("#sd-pick").getAttribute("class")).includes("is-on"), "the agent chosen again from the picker");
  await shot(page, cfg, "chat-hello");
  await page.click(".sd-hello-starters li:nth-child(2) .sd-starter"); // a read request (the demo's script: « write » would ask first)
  await page.waitForFunction(() => !document.getElementById("btn-send").hidden && document.querySelectorAll(".byline-name").length > 0, null, { timeout: 20000 });
  const by = await page.locator(".byline").last().innerText();
  check(by.includes(tx.name) && by.includes(tx.by), "the answer's byline names the agent");
  await page.fill("#composer-input", tx.note);
  await page.click("#btn-send");
  await page.waitForSelector("[data-confirm-allow]", { timeout: 20000 });
  await shot(page, cfg, "chat-confirm");
  await page.click("[data-confirm-allow]");
  await page.waitForFunction(() => /Note (créée|created)/i.test(document.getElementById("conversation")?.textContent || ""), null, { timeout: 20000 });
  check(true, "the write tool ran after « Autoriser »");
  await sleep(400);
  await shot(page, cfg, "chat");
  check(await noHScroll(page), "no horizontal scroll (chat)");

  // ---- delete, with « Annuler », then for good
  await openStudio(page, mobile);
  if (await page.locator(".sd-top").count()) await page.click(".sd-back");
  await page.waitForSelector(".sd-card [data-use]");
  await page.click(".sd-card:not(.is-draft) .sd-more");
  await page.click('.sd-pop-item[data-act="delete"]');
  await page.waitForSelector(".sd-tpls:not(.is-row)");
  await page.click('#toasts [data-scope="studio"] .toast-action');
  await page.waitForSelector(".sd-card [data-use]");
  check(true, "« Annuler » brings the agent back");
  await page.click(".sd-card:not(.is-draft) .sd-more");
  await page.click('.sd-pop-item[data-act="delete"]');
  await sleep(5600);
  check(!(await page.evaluate(() => localStorage.getItem("bird.studio.v1") || "")).includes(tx.name), "deleted for good after 5 s");
  check(await noHScroll(page), "no horizontal scroll (studio)");
  check(!errors.length, `no console or script error ${errors.slice(0, 3).join(" | ")}`);
  check(!third.length, `no third-party request ${third.slice(0, 3).join(" ")}`);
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
        await cfg.page?.screenshot({ path: path.join(OUT, `studio-FAILED-${cfg.name}.png`) }).catch(() => null);
      }
    }
  } finally {
    await browser.close();
    for (const p of procs) p.kill();
  }
  console.log(failures ? `\n${failures} failure(s)` : "\nall good");
  process.exit(failures ? 1 : 0);
})();

// A proxy can close a 200 response cleanly while the last SSE frame is still incomplete.
async function checkInterruptedReplies(page, lang, check) {
  const reply = page.locator("#sd-test-log .sd-msg-bot").last();
  const send = async (text) => {
    await page.fill("#sd-test-input", text);
    const request = page.waitForRequest("**/api/chat");
    await page.press("#sd-test-input", "Enter");
    return (await request).postDataJSON().messages;
  };
  const sse = body => page.route("**/api/chat", r => r.fulfill({ contentType: "text/event-stream", body }), { times: 1 });
  const partial = "Paris est la capi";
  for (const raw of ['data: {"type":"delta","content":"Paris est la capi"}\n\ndata: {"type":"answer","con', '']) {
    await sse(raw);
    await send("Quelle est la capitale de la France ?");
    await reply.locator("[data-sd-retry]").waitFor();
    check(!await reply.locator(".sd-msg-actions").count() && (!raw || (await reply.innerText()).includes(partial)),
      "a dropped stream keeps any partial text and offers retry without claiming success");
  }
  let release;
  const pending = new Promise(resolve => { release = resolve; });
  await page.route("**/api/chat", async r => { await pending; await r.abort(); }, { times: 1 });
  try {
    await send("stop");
    await page.click("#sd-test-send.is-stop");
    await page.waitForFunction(expected => document.querySelector("#sd-test-status")?.textContent === expected,
      lang === "fr" ? "Réponse arrêtée." : "Answer stopped.");
    check(!await reply.locator(".sd-msg-actions, [data-sd-retry]").count(), "Stop is announced as an interruption");
  } finally { release(); }
  await sse('data: {"type":"delta","content":"Par"}\r\n\r\ndata: {"type":"answer","content":"Paris."}');
  const history = await send("Et maintenant ?");
  await reply.locator(".sd-msg-actions").waitFor();
  check((await reply.innerText()).includes("Paris.") &&
    !history.some(m => m.role === "assistant" && (!m.content || m.content.includes(partial))),
    "complete trailing frame succeeds and interrupted answers stay out of history");
}
