// Bird AI Studio end to end (docs/STUDIO.md), against the real app in demo mode and a real (fake) MCP server:
//   node tests/e2e/studio.spec.js            (starts both servers itself; ports 9481 and 9472, or STUDIO_PORT / MCP_PORT)
//   SHOTS=/tmp/shots ONLY=desk-light node tests/e2e/studio.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// At 1440 px and 360 px, light and dark, French and English:
//   - the Studio page from the sidebar, the storage line (« dans ce navigateur uniquement »);
//   - a skill pasted as SKILL.md, checked as it is typed, saved;
//   - an MCP server (Streamable HTTP, SSE answers, bearer token) connected by the server, its tools listed with
//     « lecture » / « demande votre accord »; the token never stays in the page nor in localStorage (sealed only);
//   - an agent created (instructions with a counter, a starter, the skill, two MCP tools), saved as version 1,
//     tested in « Tester » (the MCP tool really called), saved again (version 2), the history restores version 1;
//   - « Utiliser dans le chat »: the agent's hello and starter, an answer under the agent's byline, a write tool
//     that asks first (« Autoriser »), then the note created on the MCP server;
//   - export (.json without token), delete with confirmation.
// No CSP or script error, no third-party request, no horizontal scroll. Screenshots: look at them.
const { chromium } = require("playwright");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const http = require("http");

const ROOT = path.resolve(__dirname, "..", "..");
const PY = process.env.PYTHON || path.join(ROOT, ".venv", "bin", "python");
const PORT = Number(process.env.STUDIO_PORT || 9481);
const MCP_PORT = Number(process.env.MCP_PORT || 9472);
const URL = `http://127.0.0.1:${PORT}/`;
const MCP_URL = `http://127.0.0.1:${MCP_PORT}/mcp`;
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

const SKILL = `---
name: compte-rendu
description: Rédige un compte rendu de réunion structuré avec décisions, actions et responsables.
---
# Compte rendu

1. **Décisions** prises, une par ligne.
2. **Actions** : qui, quoi, quand.
3. **Points ouverts**.
`;
const T = {
  fr: { where: /dans ce navigateur uniquement/, valid: /Valide · compte-rendu/, read: "lecture", write: "demande votre accord", saved1: "Version 1 enregistrée.", ask: "Que dit le carnet sur le budget ?", note: "Crée une note Courses du samedi", allow: "Autoriser", by: "agent Bird" },
  en: { where: /in this browser only/, valid: /Valid · compte-rendu/, read: "read", write: "asks for your go-ahead", saved1: "Version 1 saved.", ask: "What does the notebook say about the budget?", note: "Create a note Saturday shopping", allow: "Allow", by: "Bird agent" },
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

async function start() {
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

async function noHScroll(page) {
  return page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
}

async function shot(page, cfg, name) {
  await sleep(250);
  await page.screenshot({ path: path.join(OUT, `studio-${name}-${cfg.name}.png`) });
}

async function openStudio(page, mobile) {
  if (mobile) await page.click("#btn-menu");
  await page.click("#nav-studio");
  await page.waitForSelector("#view-studio-body .sd-tabs, #view-studio-body .sd-ed-head");
}

async function run(browser, cfg) {
  console.log(`\n${cfg.name}`);
  const { name, lang, ...options } = cfg;
  const tx = T[lang];
  const mobile = !!cfg.isMobile;
  const context = await browser.newContext(options);
  const page = await context.newPage();
  const errors = [];
  const third = [];
  page.on("console", (m) => m.type() === "error" && !/status of (422|502)/.test(m.text()) && errors.push(m.text())); // refusals the spec asks for
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("request", (r) => {
    if (!r.url().startsWith(URL) && !/^(data|blob):/.test(r.url())) third.push(r.url());
  });
  await page.addInitScript((l) => {
    if (!localStorage.getItem("bird.prefs")) localStorage.setItem("bird.prefs", JSON.stringify({ lang: l, welcomed: true }));
  }, lang);
  await page.goto(URL);
  await page.waitForSelector("#composer-input");

  // ---- the page
  await openStudio(page, mobile);
  check(tx.where.test(await page.locator("#sd-where").innerText()), "the storage is said: this browser only");
  await shot(page, cfg, "empty");

  // ---- a skill
  await page.click("#sd-tab-skills");
  await page.click("#sd-skill-new");
  await page.fill("#sd-skill-text", "---\nname: Mauvais Nom\n---\nx");
  check(await page.locator("#sd-skill-save").isDisabled(), "an invalid skill cannot be saved");
  await page.fill("#sd-skill-text", SKILL);
  await page.waitForFunction((re) => new RegExp(re).test(document.getElementById("sd-skill-check")?.textContent || ""), tx.valid.source);
  check(true, "the skill is checked as it is typed");
  await shot(page, cfg, "skill");
  await page.click("#sd-skill-save");
  await page.waitForSelector(".sd-row-name");

  // ---- an MCP server
  await page.click("#sd-tab-servers");
  await page.click("#sd-server-new");
  await page.fill("#sd-srv-url", "http://169.254.169.254/latest/");
  await page.click("#sd-srv-connect");
  await page.waitForSelector(".sd-listing .is-bad");
  check(true, "a private address is refused by the server");
  await page.fill("#sd-srv-url", MCP_URL);
  await page.fill("#sd-srv-label", "Carnet");
  await page.selectOption("#sd-srv-auth", "bearer");
  await page.fill("#sd-srv-token", TOKEN);
  await page.click("#sd-srv-connect");
  await page.waitForSelector(".sd-tools-read li");
  const listing = await page.locator(".sd-listing").innerText();
  check(listing.includes("Chercher dans le carnet") && listing.includes(tx.read) && listing.includes(tx.write), "the tools are listed with read / write");
  await shot(page, cfg, "mcp");
  await page.click("#sd-srv-save");
  await page.waitForSelector("#sd-panel .sd-row-name");
  const stored = await page.evaluate(() => localStorage.getItem("bird.studio.v1") || "");
  check(!stored.includes(TOKEN) && stored.includes("bsk1."), "localStorage holds the sealed token only");
  check(!(await page.content()).includes(TOKEN), "the token is gone from the page");

  // ---- an agent
  await page.click("#sd-tab-agents");
  await page.click("#sd-new");
  await page.fill("#sd-name", lang === "fr" ? "Assistant réunions" : "Meeting assistant");
  await page.fill("#sd-description", lang === "fr" ? "Comptes rendus et notes du carnet" : "Minutes and notebook notes");
  await page.fill("#sd-instructions", lang === "fr" ? "Réponds en puces courtes. Cite toujours la note du carnet utilisée." : "Answer in short bullets. Always name the notebook note used.");
  check(/\d+ \/ 8\D?000/.test(await page.locator("#sd-instructions-count").innerText()), "the instructions have a counter");
  await page.click(".sd-starters .sd-add");
  await page.fill(".sd-starter-row input", tx.ask);
  await page.check(".sd-checks input[type=checkbox]");
  for (const tool of ["search_notes", "create_note"]) await page.check(`.sd-tools input[id$="${tool}"]`);
  check((await page.locator("#sd-mcp-count").innerText()).startsWith("2 / 8"), "MCP tools counted (2 / 8)");
  await page.click("#sd-save");
  await page.waitForFunction((v) => document.getElementById("sd-status")?.textContent.includes("1"), null);
  check(true, "saved as version 1");
  await shot(page, cfg, "editor");

  // ---- « Tester »
  if (mobile) await page.click(".sd-panes-tabs .sd-tab:nth-child(2)");
  await page.fill("#sd-test-input", tx.ask);
  await page.click("#sd-test-send");
  await page.waitForFunction(() => /Réunion budget 2027/.test(document.getElementById("sd-test-log")?.textContent || ""), null, { timeout: 15000 });
  check(true, "« Tester » answers with the MCP tool's result");
  await shot(page, cfg, "tester");
  if (mobile) await page.click(".sd-panes-tabs .sd-tab:nth-child(1)");

  // ---- versions
  await page.fill("#sd-description", "v2");
  await page.click("#sd-save");
  await page.waitForFunction(() => /2/.test(document.getElementById("sd-status")?.textContent || ""));
  await page.click(".sd-more > summary");
  await page.click(".sd-more-item:nth-child(2)");
  await page.waitForSelector(".sd-version");
  await shot(page, cfg, "versions");
  await page.click(".sd-version button");
  await page.waitForFunction(() => document.getElementById("sd-description")?.value !== "v2");
  check(true, "version 1 restored (as version 3)");

  // ---- export
  await page.click(".sd-more > summary");
  const [dl] = await Promise.all([page.waitForEvent("download"), page.click(".sd-more-item:nth-child(1)")]);
  const file = fs.readFileSync(await dl.path(), "utf8");
  check(file.includes('"format": "bird-agent"') && !file.includes("bsk1.") && !file.includes(TOKEN), "the export holds no token");

  // ---- in the chat
  await page.click("#sd-use");
  await page.waitForSelector("#sd-hello:not([hidden]) .sd-hello-name");
  check((await page.locator("#sd-pick").count()) === 1, "the composer shows the agent chip");
  await shot(page, cfg, "chat-hello");
  await page.click(".sd-hello-starters .sd-starter");
  await page.waitForFunction(() => !document.getElementById("btn-send").hidden && document.querySelectorAll(".byline-name").length > 0, null, { timeout: 20000 });
  await page.waitForFunction(() => /Réunion budget 2027/.test(document.getElementById("conversation")?.textContent || ""), null, { timeout: 20000 });
  const by = await page.locator(".byline").last().innerText();
  check(/Assistant réunions|Meeting assistant/.test(by) && by.includes(tx.by), "the answer's byline names the agent");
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

  // ---- delete
  await openStudio(page, mobile);
  if (await page.locator(".sd-back").count()) await page.click(".sd-back"); // the page reopens where it was left
  await page.waitForSelector(".sd-card");
  await shot(page, cfg, "list");
  await page.click(".sd-card .sd-card-link");
  await page.click(".sd-more > summary");
  await page.click(".sd-more-item:nth-child(3)");
  await page.click("#sd-delete-yes");
  await page.waitForSelector(".sd-empty");
  check(true, "deleted after confirmation");
  check(await noHScroll(page), "no horizontal scroll (studio)");
  check(!errors.length, `no console or script error ${errors.slice(0, 3).join(" | ")}`);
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
        console.error(`  FAILED  ${cfg.name}: ${e.message.split("\n")[0]}`);
      }
    }
  } finally {
    await browser.close();
    for (const p of procs) p.kill();
  }
  console.log(failures ? `\n${failures} failure(s)` : "\nall good");
  process.exit(failures ? 1 : 0);
})();
