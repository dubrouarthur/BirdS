// Bird AI Studio « Cas d'usage » (docs/STUDIO_WORKFLOWS.md, chantier 2) against the real app in demo mode, with an
// account and the share switch on (tests/e2e/studio_cases_server.py: memory stores, a throwaway key):
//   node tests/e2e/studio_cases.spec.js        (starts the test server on a free port, or CASES_PORT with REUSE=1)
//   SHOTS=docs/screenshots/studio-cases-2026-12-12 node tests/e2e/studio_cases.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// At 1440 px and 360 px, light and dark, French and English:
//   - « Cas d'usage » lists the cases; an example opens its Note de cadrage with the readiness score (gauges, verdict,
//     points to fix, energy with its source); the note downloads as a real .docx;
//   - the AI Act check ticked, « Prototyper » makes the agent and its evaluation set; « Lancer l'évaluation » runs the
//     cases through the chat's path, the dashboard shows figures only (rate, latency, tokens, go/no-go);
//   - « Partager une version d'essai »: « Vérifier » lists what leaves, the link is made; a visitor (no account) opens
//     /p/<id>: strict CSP, noindex, no instructions in the page's data, asks, rates the answer, runs the workflow on a
//     text file of their own through its pause; the author revokes: the page then says the link has ended (410).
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
let PORT = Number(process.env.CASES_PORT || 0);
let URL = "";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
fs.mkdirSync(OUT, { recursive: true });

const CONFIGS = [
  { name: "1440-light", lang: "fr", viewport: { width: 1440, height: 960 }, colorScheme: "light" },
  { name: "1440-dark", lang: "en", viewport: { width: 1440, height: 960 }, colorScheme: "dark" },
  { name: "360-light", lang: "fr", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "360-dark", lang: "en", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
].filter((c) => !ONLY || c.name === ONLY);

const T = {
  fr: { gone: /n'est plus disponible|a pris fin|expir|retiré/i, ask: "Bonjour, que sais-tu faire ?" },
  en: { gone: /no longer available|has ended|expired|withdrawn/i, ask: "Hello, what can you do?" },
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
    procs.push(spawn(PY, [path.join(ROOT, "tests", "e2e", "studio_cases_server.py"), String(PORT)], { cwd: ROOT, stdio: "inherit", env: { ...process.env } }));
  for (let i = 0; i < 160 && !(await up(URL + "api/health")); i++) await sleep(250);
  return procs;
}

const noHScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);

async function shot(page, cfg, name, target = null, full = false) {
  await sleep(250);
  if (target) await page.locator(target).first().evaluate((el) => el.scrollIntoView({ block: "start" })).catch(() => null);
  await sleep(150);
  await page.screenshot({ path: path.join(OUT, `${name}-${cfg.name}.png`), fullPage: full });
}

function watch(page, errors, third) {
  page.on("console", (m) => m.type() === "error" && !/status of (401|404|410|422|429)/.test(m.text()) && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("request", (r) => !r.url().startsWith(URL) && !/^(data|blob):/.test(r.url()) && third.push(r.url()));
}

async function run(browser, cfg) {
  console.log(`\n${cfg.name}`);
  const { name, lang, ...options } = cfg;
  const tx = T[lang];
  const context = await browser.newContext({ ...options, acceptDownloads: true });
  const page = await context.newPage();
  const errors = [];
  const third = [];
  watch(page, errors, third);
  await page.addInitScript((l) => {
    if (!localStorage.getItem("bird.prefs")) localStorage.setItem("bird.prefs", JSON.stringify({ lang: l, welcomed: true }));
  }, lang);
  await page.goto(URL);
  await page.waitForSelector("#composer-input");
  await navTo(page, "#nav-studio");
  await page.waitForSelector("#view-studio-body .sd-tabs, #view-studio-body .sd-top");
  if (await page.locator(".sd-top").count()) await page.click(".sd-back");
  await page.click("#sd-tab-cases");
  await page.waitForSelector("#uc-new", { timeout: 10000 });
  await shot(page, cfg, "01-list");
  // an example: its note filled, the readiness view at once
  await page.locator(".uc-chip[data-example]").first().click();
  await page.waitForSelector(".uc-sec", { timeout: 15000 });
  await page.waitForSelector(".uc-energy-title", { timeout: 15000 });
  check((await page.locator(".uc-sec").count()) >= 5, "the note's sections");
  check((await page.locator(".uc-bar[role=meter]").count()) === 5, "five readiness gauges, as meters");
  check(/\d/.test(await page.locator(".uc-total .uc-ring").textContent()), "the readiness score");
  check((await page.locator(".uc-energy .uc-src").textContent()).length > 10, "the energy estimate says its source");
  check(await noHScroll(page), "no horizontal scroll (note)");
  await shot(page, cfg, "02-cadrage", ".uc-page");
  // the note as Word
  const [dl] = await Promise.all([page.waitForEvent("download", { timeout: 20000 }), page.click("#uc-export")]);
  const file = await dl.path();
  const head = file ? fs.readFileSync(file).subarray(0, 2).toString() : "";
  check(/\.docx$/.test(dl.suggestedFilename()) && head === "PK", `the note downloads as Word (${dl.suggestedFilename()})`);
  // risks: the AI Act level checked by the person
  const risk = page.locator('.uc-sec[data-sec="risques"]');
  await risk.evaluate((d) => (d.open = true));
  await risk.locator(".uc-confirm input").check();
  await shot(page, cfg, "03-risks", '.uc-sec[data-sec="risques"]');
  // Prototyper
  await page.locator("#uc-step-prototyper").scrollIntoViewIfNeeded();
  await page.click("#uc-poc-go");
  await page.waitForSelector(".uc-agent", { timeout: 20000 });
  check(!/\bnull\b/.test(await page.locator("#uc-step-prototyper").innerText()), "no « null » written in the POC step");
  await shot(page, cfg, "04-poc", "#uc-step-prototyper");
  // Évaluer
  await page.waitForSelector("#uc-eval-run:not([aria-disabled=true])", { timeout: 10000 });
  await shot(page, cfg, "05-evalset", "#uc-step-evaluer");
  await page.click("#uc-eval-run");
  await page.waitForSelector(".uc-kpis", { timeout: 90000 });
  await page.waitForFunction(() => !document.querySelector("#uc-eval-stop"), null, { timeout: 120000 });
  check((await page.locator(".uc-kpi").count()) >= 4, "the dashboard's figures");
  check((await page.locator(".uc-res-row").count()) >= 1, "a row per case");
  check(!/\bnull\b/.test(await page.locator("#uc-results").innerText()), "no « null » written in the results");
  await page.locator(".uc-res-row").first().evaluate((d) => (d.open = true));
  check(await noHScroll(page), "no horizontal scroll (results)");
  await shot(page, cfg, "06-results", ".uc-kpis");
  await shot(page, cfg, "06b-rows", ".uc-res");
  // Partager
  await page.waitForSelector("#uc-share-go:not([aria-disabled=true])", { timeout: 10000 });
  await page.click("#uc-share-go");
  await page.waitForSelector(".uc-dialog[open]");
  await page.click("#uc-sh-preview");
  await page.waitForSelector(".uc-rep-name", { timeout: 10000 });
  check(!/\bnull\b/.test(await page.locator(".uc-dialog").innerText()), "no « null » written in the share dialog");
  await shot(page, cfg, "07-share");
  await page.click("#uc-sh-create");
  await page.waitForSelector(".uc-url", { timeout: 10000 });
  const link = await page.locator(".uc-url").inputValue();
  check(new RegExp(`^${URL}p/[A-Za-z0-9_-]{16,}$`).test(link), `a public link (${link})`);
  await shot(page, cfg, "08-shared");
  await page.keyboard.press("Escape");
  await page.waitForSelector(".uc-link.is-live", { timeout: 10000 });
  await shot(page, cfg, "09-links", "#uc-share");

  // the visitor: no account
  const vctx = await browser.newContext({ ...options, extraHTTPHeaders: { "X-Test-Visitor": "1", "Accept-Language": lang } });
  const v = await vctx.newPage();
  const verrors = [];
  const vthird = [];
  watch(v, verrors, vthird);
  const resp = await v.goto(link);
  const csp = resp.headers()["content-security-policy"] || "";
  check(/default-src 'none'/.test(csp) && /frame-ancestors 'none'/.test(csp) && !/unsafe-inline/.test(csp), "the page's strict CSP");
  check(/noindex/.test(resp.headers()["x-robots-tag"] || "") || (await v.locator('meta[name=robots][content*="noindex"]').count()) === 1, "never indexed");
  await v.waitForSelector(".poc-composer", { timeout: 10000 });
  const snap = JSON.parse(await v.locator("#poc-data").textContent());
  const flat = JSON.stringify(snap);
  check(!("instructions" in snap) && !/"(secrets|token|auth|url|endpoint)"\s*:/.test(flat), "the page's data: no instructions, secrets or addresses");
  check(await noHScroll(v), "no horizontal scroll (public page)");
  await shot(v, cfg, "10-public", null, true);
  const chip = v.locator(".poc-chip").first();
  if (await chip.count()) await chip.click();
  else {
    await v.fill("#poc-input", tx.ask);
    await v.click("#poc-send");
  }
  await v.waitForSelector(".poc-fb", { timeout: 30000 });
  check((await v.locator(".poc-md").first().innerText()).trim().length > 10, "the answer streams in");
  await v.locator(".poc-thumb").first().click();
  await v.fill(".poc-fb textarea", lang === "fr" ? "Très clair" : "Very clear");
  await v.locator(".poc-fb .btn-outline").click();
  await v.waitForSelector(".poc-fb-done");
  check(true, "the visitor's thumb and comment are sent");
  await shot(v, cfg, "11-answer", null, true);
  // the workflow on a text file of the visitor's own, through its pause
  if (await v.locator(".poc-wf input[type=file]").count()) {
    await v.locator(".poc-wf input[type=file]").first().setInputFiles({ name: "Appel d'offres – été.md", mimeType: "text/markdown",
      buffer: Buffer.from("# Appel d'offres\nExigence 1 : intervention sous 4 heures.\nExigence 2 : certification ISO 27001.\n") });
    await v.click("#poc-wf-go");
    await v.waitForSelector(".wfc-pause, .wfc-done, .poc-error", { timeout: 40000 });
    await shot(v, cfg, "12-wf-pause", ".wfc");
    if (await v.locator(".wfc-pause").count()) await v.locator(".wfc-pause .btn-primary").click();
    await v.waitForSelector(".wfc-done, .poc-error", { timeout: 40000 });
    check((await v.locator(".wfc-done").count()) === 1 && (await v.locator(".poc-error").count()) === 0, "the workflow resumes after its pause with the visitor's file");
    await shot(v, cfg, "13-wf-done", null, true);
  }
  check(verrors.length === 0, `no script or CSP error on the public page ${verrors.slice(0, 3).join(" | ")}`);
  check(vthird.length === 0, `no third-party request from the public page ${vthird.slice(0, 3).join(" ")}`);

  // the author revokes: the page says the link has ended
  page.once("dialog", (d) => d.accept());
  await page.locator(".uc-link.is-live .uc-revoke").first().click();
  await page.waitForFunction(() => !document.querySelector(".uc-link.is-live"), null, { timeout: 10000 });
  const gone = await v.goto(link);
  check(gone.status() === 410, `a revoked link answers 410 (${gone.status()})`);
  check(tx.gone.test(await v.locator(".poc-gone-card").innerText()), "the page says the link has ended");
  await shot(v, cfg, "14-revoked");
  const api = await v.request.post(`${URL}api/p/${link.split("/p/")[1]}/chat`, { data: { messages: [{ role: "user", content: "x" }], conversation: "0b9f7f2e-1c2d-4e5f-8a9b-0c1d2e3f4a5b" } });
  check(api.status() === 410, `a revoked link refuses the chat (${api.status()})`);
  check(errors.length === 0, `no script or CSP error ${errors.slice(0, 3).join(" | ")}`);
  check(third.length === 0, `no third-party request ${third.slice(0, 3).join(" ")}`);
  await vctx.close();
  await context.close();
}

(async () => {
  const procs = await start();
  const browser = await chromium.launch();
  try {
    for (const cfg of CONFIGS) await run(browser, cfg).catch((e) => ((failures += 1), console.error(`  FAILED  ${cfg.name}: ${e.message.split("\n")[0]}`)));
  } finally {
    await browser.close();
    for (const p of procs) p.kill();
  }
  console.log(failures ? `\n${failures} failure(s)` : "\nall passed");
  process.exit(failures ? 1 : 0);
})();
