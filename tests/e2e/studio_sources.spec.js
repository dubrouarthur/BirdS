// Bird AI Studio, an agent's « Sources » and the Studio fixes of 11/12/2026 (docs/STUDIO.md, docs/measures/
// studio-2026-12-11.md), against the real app in demo mode:
//   node tests/e2e/studio_sources.spec.js        (starts the app on a free port, or STUDIO_PORT with REUSE=1)
//   SHOTS=docs/screenshots/studio-2026-12-11 node tests/e2e/studio_sources.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// At 1440 px and 360 px, light and dark, French and English:
//   - « Sources » is in the editor (not under « Avancé »): files added (the server reads them, the device keeps them,
//     a base « Sources · <agent> »), each refused file with its reason, the limits said; a base attached to another
//     agent; a reference whose base is not on this device says so; a document removed;
//   - « Tester » sends the chat's body: the agent's reasoning level, the agent mode, the passages of its sources
//     (preselected here) and search_knowledge offered; the real server takes it (no 422); the « Dans vos documents »
//     card and the cited passages open the viewer at the passage, as in the chat;
//   - in the chat, the agent's sources go with the message;
//   - « Améliorer » that changes nothing: why, and requests to try; one tried: « Voir les changements » before/after;
//   - a template only tried in « Tester » leaves no « Brouillon »; the skill dialog shows no error before typing and
//     names its own fields; Escape in the connector library goes back to « Mes serveurs »; on a phone, « Utiliser
//     dans le chat » in words and the status whole; skills and servers in view without opening « Avancé ».
// No CSP or script error, no third-party request, no horizontal scroll. Screenshots: look at them.
const { chromium } = require("playwright");
const { navTo } = require("./nav-ui");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const http = require("http");
const net = require("net");

const ROOT = path.resolve(__dirname, "..", "..");
const PY = process.env.PYTHON || path.join(ROOT, ".venv", "bin", "python");
const FIX = path.join(ROOT, "tests", "fixtures", "knowledge");
let PORT = Number(process.env.STUDIO_PORT || 0);
let URL = "";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
fs.mkdirSync(OUT, { recursive: true });
const TMP = fs.mkdtempSync(path.join(require("os").tmpdir(), "studio-sources-")); // refused files, never in OUT

const CONFIGS = [
  { name: "1440-light", lang: "fr", viewport: { width: 1440, height: 960 }, colorScheme: "light" },
  { name: "1440-dark", lang: "en", viewport: { width: 1440, height: 960 }, colorScheme: "dark" },
  { name: "360-light", lang: "fr", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "360-dark", lang: "en", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
].filter((c) => !ONLY || c.name === ONLY);

const T = {
  fr: { refused: /2 refusés/, exe: /virus\.exe.*format/, big: /gros\.txt.*2,5 Mo/, missing: /Absente de cet appareil/, same: /rien changé : la demande/, sameMsg: "Bird n'a rien changé : la demande ne dit pas assez quoi modifier.", when: /Quand l'utiliser/, use: /Utiliser dans le chat/, ask: "Quel est le chiffre d'affaires de la coopérative ?" },
  en: { refused: /2 refused/, exe: /virus\.exe.*format/, big: /gros\.txt.*2\.5 MB/, missing: /Not on this device/, same: /changed nothing: the request/, sameMsg: "Bird changed nothing: the request does not say clearly enough what to change.", when: /When to use it/, use: /Use in the chat/, ask: "What is the cooperative's turnover?" },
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
  if (!(await up(URL + "api/health")))
    procs.push(spawn(PY, [path.join(ROOT, "scripts", "serve.py"), "--demo", "--port", String(PORT)], { cwd: ROOT, stdio: "inherit", env: { ...process.env, BIRD_RATE_LIMIT: "0" } }));
  for (let i = 0; i < 120 && !(await up(URL + "api/health")); i++) await sleep(250);
  return procs;
}

const noHScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);

async function shot(page, cfg, name, target = null) {
  await sleep(250);
  if (target) await page.locator(target).first().evaluate((el) => el.scrollIntoView({ block: "start" })).catch(() => null);
  await sleep(100);
  await page.screenshot({ path: path.join(OUT, `${name}-${cfg.name}.png`) });
}

async function openStudio(page) {
  await navTo(page, "#nav-studio");
  await page.waitForSelector("#view-studio-body .sd-tabs, #view-studio-body .sd-top");
  if (await page.locator(".sd-top").count()) await page.click(".sd-back");
}

/** The SSE of a « Tester » answer that searched the agent's documents: the step, the chat's widget event, the
 *  answer with its cited passage (the ids are those of the passages the page sent). */
function sseFor(body) {
  const p = body.knowledge.passages[0];
  const name = body.knowledge.bases[0].docs.find((d) => d.id === p.doc)?.name || "doc";
  const url = `bird-kb://${p.base}/${p.doc}/${p.id}`;
  const ev = [
    { type: "studio", agent: { id: body.studio.agent.id, name: body.studio.agent.name, color: body.studio.agent.color }, skills: [] },
    { type: "step", index: 0, tool: "search_knowledge", status: "done", seconds: 0.1, arguments: { query: "chiffre d'affaires" } },
    { type: "widget", index: 0, widgets: [{ type: "knowledge", query: "chiffre d'affaires", hits: [{ n: 1, base: p.base, doc: p.doc, id: p.id, doc_name: name, label: p.label, text: p.text }], searched: { bases: [body.knowledge.bases[0].name], docs: 2, passages: body.knowledge.passages.length } }] },
    { type: "answer", content: `D'après « ${name} » (${p.label}) : ${p.text.slice(0, 120)} [1]`, sources: [{ n: 1, url, title: name, kind: "kb", kb: { base: p.base, doc: p.doc, id: p.id, label: p.label } }] },
    { type: "done" },
  ];
  return ev.map((e) => `data: ${JSON.stringify(e)}\n\n`).join("");
}

async function run(browser, cfg) {
  console.log(`\n${cfg.name}`);
  const { name, lang, ...options } = cfg;
  const tx = T[lang];
  const mobile = !!cfg.isMobile;
  const context = await browser.newContext({ ...options });
  const page = await context.newPage();
  cfg.page = page;
  const errors = [];
  const third = [];
  page.on("console", (m) => m.type() === "error" && !/status of (401|422|429|502)/.test(m.text()) && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("request", (r) => !r.url().startsWith(URL) && !/^(data|blob):/.test(r.url()) && third.push(r.url()));
  await page.addInitScript((l) => {
    if (!localStorage.getItem("bird.prefs")) localStorage.setItem("bird.prefs", JSON.stringify({ lang: l, welcomed: true }));
  }, lang);
  await page.goto(URL);
  await page.waitForSelector("#composer-input");
  await openStudio(page);
  await page.waitForSelector(".sd-tpl-btn");

  // ---- B4: a template only tried in « Tester » leaves no draft
  await page.click('.sd-tpl-btn[data-template="watch"]');
  await page.waitForSelector("#sd-pane-edit");
  if (mobile) await page.click("#sd-ptab-test");
  await page.fill("#sd-test-input", "Bonjour");
  await page.press("#sd-test-input", "Enter");
  await page.waitForSelector(".sd-msg-bot.sd-msg-done", { timeout: 20000 });
  await page.click(".sd-back");
  await page.waitForSelector(".sd-tpl-btn, .sd-grid");
  const drafts = await page.evaluate(() => Object.keys(JSON.parse(localStorage.getItem("bird.studio.drafts.v1:browser") || "{}")).length);
  check(drafts === 0 && !(await page.locator(".sd-card .sd-badge, .sd-card.is-draft").count()), `a template only tried leaves no « Brouillon » (${drafts} drafts)`);

  // ---- the editor: « Sources » in view, skills and servers too, « Avancé » holds only the reasoning
  await page.click('.sd-tpl-btn[data-template="docs"], #sd-tpl-more .sd-tpl-btn[data-template="docs"]').catch(async () => {
    await page.click("#sd-tpl-more summary");
    await page.click('#sd-tpl-more .sd-tpl-btn[data-template="docs"]');
  });
  await page.waitForSelector("#sd-pane-edit");
  if (mobile && (await page.locator("#sd-ptab-edit").isVisible())) await page.click("#sd-ptab-edit");
  const agentName = await page.inputValue("#sd-name");
  for (const sel of ["#sd-s-sources", "#sd-src-add", "#sd-src-attach", "#sd-s-skills", "#sd-s-servers", "#sd-skill-add", "#sd-server-add"])
    check(await page.locator(sel).isVisible(), `${sel} is in view without opening « Avancé »`);
  check(!(await page.locator("#sd-adv[open]").count()) && (await page.locator("#sd-adv #sd-s-sources, #sd-adv #sd-s-skills").count()) === 0, "« Avancé » is closed and holds neither sources nor skills");
  check(/2,5 Mo|2\.5 MB/.test(await page.locator("#sd-src-limits").innerText()), "the limits are said");
  await shot(page, cfg, "01-sources-empty", "#sd-s-sources");

  // ---- files: two read, two refused with their reason
  const big = path.join(TMP, "gros.txt");
  fs.writeFileSync(big, "a ".repeat(1_400_000));
  const exe = path.join(TMP, "virus.exe");
  fs.writeFileSync(exe, "MZ");
  const chooser = page.waitForEvent("filechooser");
  await page.click("#sd-src-add");
  await (await chooser).setFiles([path.join(FIX, "rapport-annuel-2025.pdf"), path.join(FIX, "reglement-interieur.md"), exe, big]);
  await page.waitForSelector("#sd-src-report .sd-src-sum", { timeout: 60000 });
  const report = await page.locator("#sd-src-report").innerText();
  check(tx.refused.test(report) && tx.exe.test(report.replace(/\n/g, " ")) && tx.big.test(report.replace(/\n/g, " ")), `each refused file says why (${report.replace(/\s+/g, " ").slice(0, 200)})`);
  check((await page.locator(".sd-src-doc").count()) === 2, "two documents listed under the agent's base");
  const own = await page.locator(".sd-src.is-own .sd-row-name").innerText();
  check(own === `Sources · ${agentName}`, `the base is named after the agent (${own})`);
  check(/Sources · 2 documents/.test(await page.locator("#sd-s-sources").innerText()), "the title counts the documents");
  const kept = await page.evaluate(() => ({ kb: localStorage.getItem("bird.kb") || "", all: JSON.stringify({ ...localStorage }) }));
  check(kept.kb.includes("Sources ·") && !/Saint-Marcel/.test(kept.all), "the base is listed on this device; no document text in localStorage");
  await shot(page, cfg, "02-sources-added", "#sd-s-sources");

  // ---- « Tester » sends the chat's body; the real server takes it
  if (mobile) await page.click("#sd-ptab-test");
  let sent = null;
  await page.route("**/api/chat", async (r) => {
    sent = JSON.parse(r.request().postData() || "{}");
    await r.continue();
  });
  await page.fill("#sd-test-input", tx.ask);
  await page.press("#sd-test-input", "Enter");
  await page.waitForFunction(() => document.querySelectorAll(".sd-msg-bot.sd-msg-done").length >= 1, null, { timeout: 30000 });
  await page.unroute("**/api/chat");
  check(sent && sent.knowledge?.passages?.length > 0 && sent.knowledge.bases[0].name.startsWith("Sources ·"), `the turn carries the agent's passages (${sent?.knowledge?.passages?.length})`);
  check(sent?.studio?.agent?.tools?.includes("search_knowledge") && sent.studio.agent.knowledge?.length === 1, "search_knowledge is offered with the documents; the agent keeps its reference");
  check(sent && sent.reflexion && sent.agent && sent.agent !== "off" || sent?.agent === "off", `the agent mode and reasoning level go as in the chat (${sent?.agent}, ${sent?.reflexion})`);
  check(!(await page.locator(".sd-msg-fail").count()), "the server takes the turn (no error)");

  // ---- the answer's documents as in the chat: the card and the cited passage open the viewer
  await page.route("**/api/chat", async (r) => {
    const body = JSON.parse(r.request().postData() || "{}");
    await r.fulfill({ status: 200, contentType: "text/event-stream", body: sseFor(body) });
  });
  await page.fill("#sd-test-input", tx.ask);
  await page.press("#sd-test-input", "Enter");
  await page.waitForSelector(".sd-msg-cards .kb-card", { timeout: 15000 });
  check(await page.locator(".sd-cited-open").first().isVisible(), "the cited passage is listed under the answer");
  // a part with nothing to show is nothing, never the word « false » (a bare `false` given to replaceChildren)
  check(!/\bfalse\b/.test(await page.locator("#sd-test-log").innerText()) && !/\bfalse\b/.test(await page.locator("#sd-pane-edit").innerText()), "no stray « false » in the Tester or the form");
  await shot(page, cfg, "03-tester-documents", ".sd-msg-cards");
  await page.locator(".sd-msg-cards .kb-card [data-act=kb-open]").last().click();
  await page.waitForSelector("dialog.kb-viewer[open] mark.kb-cited", { timeout: 10000 });
  check(true, "« Ouvrir » opens the viewer at the cited passage");
  await shot(page, cfg, "04-tester-viewer");
  await page.keyboard.press("Escape");
  await page.waitForFunction(() => !document.querySelector("dialog.kb-viewer[open]"));
  check((await page.locator("#sd-pane-test").count()) === 1, "Escape closes the viewer, the workspace stays");
  await page.unroute("**/api/chat");

  // ---- B2: « Améliorer » that changes nothing, then a request that does
  if (mobile) await page.click("#sd-ptab-edit");
  let draftCalls = 0;
  await page.route("**/api/studio/draft", async (r) => {
    draftCalls += 1;
    const body = JSON.parse(r.request().postData() || "{}");
    const cur = body.current;
    // the first one as the server says it (api.py: 422 « draft_unchanged », its sentence and generic ideas)
    if (draftCalls === 1) return r.fulfill({ status: 422, contentType: "application/json", body: JSON.stringify({ detail: { code: "draft_unchanged", message: tx.sameMsg, suggestions: ["x"] } }) });
    const agent = { ...cur, instructions: `${cur.instructions}\nVouvoyez la personne.`, tools: [...cur.tools, "get_weather"], starters: [...cur.starters, "Météo de demain ?"] };
    await r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ agent, source: "model", flagged: false }) });
  });
  await page.fill("#sd-refine", "plus formel");
  await page.press("#sd-refine", "Enter");
  await page.waitForSelector("#sd-banner.is-same .sd-try");
  check(tx.same.test(await page.locator("#sd-banner").innerText()), "nothing changed: the banner says why");
  const tries = await page.locator("#sd-banner .sd-try").count();
  check(tries >= 2 && tries <= 3, `${tries} requests to try`);
  await shot(page, cfg, "05-refine-same", "#sd-banner");
  await page.locator("#sd-banner .sd-try").first().click();
  await page.waitForSelector("#sd-ai-diff");
  await page.click("#sd-ai-diff");
  await page.waitForSelector("dialog[open] .sd-ai-block");
  const diff = await page.locator("dialog[open]").innerText();
  check(/Vouvoyez la personne/.test(diff) && (await page.locator("dialog[open] .sd-diff-line.is-add").count()) >= 3, "« Voir les changements »: instructions, tool and starter added");
  await shot(page, cfg, "06-refine-diff");
  await page.keyboard.press("Escape");
  await page.unroute("**/api/studio/draft");
  await page.click("#sd-ai-keep").catch(() => null);

  // ---- B6: a phone keeps « Utiliser dans le chat » in words, the status whole
  const top = await page.evaluate(() => {
    const use = document.getElementById("sd-use");
    const label = use.querySelector(".btn-label");
    const st = document.getElementById("sd-status");
    return { label: label.getBoundingClientRect().width, text: use.innerText, cut: st.scrollWidth > st.clientWidth + 1 };
  });
  check(top.label > 20 && tx.use.test(top.text), `« Utiliser dans le chat » is said in words (${Math.round(top.label)} px)`);
  check(!top.cut, "the status is not cut");
  await shot(page, cfg, "07-editor-top");
  check(await noHScroll(page), "no horizontal scroll in the editor");

  // ---- publish, then a second agent attaches the first one's base
  await page.click("#sd-save");
  await page.waitForFunction(() => /v1\b/.test(document.getElementById("sd-status")?.textContent || ""));
  const firstId = await page.evaluate(() => location.hash.split("/").pop());
  await page.click(".sd-back");
  await page.waitForSelector("#sd-new");
  await page.click("#sd-new");
  await page.waitForSelector("#sd-name");
  await page.fill("#sd-name", lang === "fr" ? "Questions RH" : "HR questions");
  if (mobile && (await page.locator("#sd-ptab-edit").isVisible())) await page.click("#sd-ptab-edit");
  await page.click("#sd-src-attach");
  await page.waitForSelector("[data-attach-base]");
  await shot(page, cfg, "08-attach-menu");
  await page.click("[data-attach-base]");
  await page.waitForSelector(".sd-src:not(.is-own)");
  check(/base jointe|attached base/.test(await page.locator(".sd-src").innerText()), "an attached base says so, its documents read-only");
  check(!(await page.locator(".sd-src [data-doc-remove]").count()), "no document of an attached base can be removed from here");

  // ---- a reference whose base is not on this device
  const id2 = await page.evaluate(() => location.hash.split("/").pop());
  await page.click(".sd-back"); // the draft is written on the way out
  await page.waitForSelector(`[data-agent="${id2}"] .sd-card-link`);
  await page.evaluate((id) => {
    const key = "bird.studio.drafts.v1:browser";
    const all = JSON.parse(localStorage.getItem(key) || "{}");
    all[id].agent.knowledge.push({ id: "kbElsewhere1", name: "Contrats 2026" });
    localStorage.setItem(key, JSON.stringify(all));
  }, id2);
  await page.click(`[data-agent="${id2}"] .sd-card-link`);
  await page.waitForSelector(".sd-src.is-missing");
  check(tx.missing.test(await page.locator(".sd-src.is-missing").innerText()), "a base of another device says « Absente de cet appareil »");
  await shot(page, cfg, "09-sources-missing", "#sd-s-sources");
  await page.click(".sd-src.is-missing [data-src-remove]");
  check(!(await page.locator(".sd-src.is-missing").count()), "« Retirer » takes the reference away");

  // ---- the first agent in the chat: its sources go with the message
  await page.click(".sd-back");
  await page.waitForSelector(`[data-agent="${firstId}"] [data-use]`);
  await page.click(`[data-agent="${firstId}"] [data-use]`);
  await page.waitForSelector("#sd-pick");
  let chatBody = null;
  await page.route("**/api/chat", async (r) => {
    chatBody = JSON.parse(r.request().postData() || "{}");
    await r.continue();
  });
  await page.fill("#composer-input", tx.ask);
  await page.click("#btn-send");
  await page.waitForFunction(() => !!document.querySelector(".turn-bird") && !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 30000 });
  await page.unroute("**/api/chat");
  check(chatBody?.knowledge?.passages?.length > 0 && chatBody.studio?.agent?.tools?.includes("search_knowledge"), `the chat sends the agent's passages too (${chatBody?.knowledge?.passages?.length})`);

  // ---- B5: the skill dialog has no error before typing and names its own fields
  await openStudio(page);
  await page.click("#sd-tab-skills");
  await page.click("#sd-skill-new");
  await page.waitForSelector("#sd-skill-check");
  check(!(await page.locator("#sd-skill-check.is-bad").count()), "no error in a new skill before typing");
  await page.fill("#sd-skill-title", "Note");
  check(tx.when.test(await page.locator("#sd-skill-check").innerText()) && !/description/.test(await page.locator("#sd-skill-check").innerText()), "the message names « Quand l'utiliser », not « description »");
  await shot(page, cfg, "10-skill-dialog");
  await page.keyboard.press("Escape");

  // ---- B7: Escape in the connector library goes back to « Mes serveurs »
  await page.click("#sd-tab-servers");
  if (await page.locator("#sd-srv-library").count()) {
    await page.click("#sd-srv-library");
    await sleep(400);
    await page.locator("#sd-srv-library").focus();
    await page.keyboard.press("Escape");
    await sleep(200);
    const still = await page.evaluate(() => !document.getElementById("view-studio").hidden && document.getElementById("sd-srv-mine")?.getAttribute("aria-pressed") === "true");
    check(still, "Escape in the library goes back to « Mes serveurs », the Studio stays");
  }

  check(!errors.length, `no console error ${errors.slice(0, 2).join(" | ")}`);
  check(!third.length, `no third-party request ${third.slice(0, 3).join(" ")}`);
  await context.close();
}

(async () => {
  const procs = await start();
  const browser = await chromium.launch();
  try {
    for (const cfg of CONFIGS) {
      try {
        await run(browser, cfg);
      } catch (e) {
        failures += 1;
        console.error(`  FAILED  ${cfg.name}: ${e.message.split("\n").slice(0, 3).join(" / ")}`);
        await cfg.page?.screenshot({ path: path.join(OUT, `FAILED-${cfg.name}.png`) }).catch(() => null);
      }
    }
  } finally {
    await browser.close();
    for (const p of procs) p.kill();
  }
  console.log(failures ? `\n${failures} failure(s)` : "\nall good");
  process.exit(failures ? 1 : 0);
})();
