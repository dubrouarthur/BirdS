// Bird AI Studio « Déroulé » (docs/STUDIO_WORKFLOWS.md, chantier 1) against the real app in demo mode:
//   node tests/e2e/studio_workflow.spec.js     (starts the app on a free port, or STUDIO_PORT with REUSE=1)
//   SHOTS=docs/screenshots/studio-workflows-2026-12-11 node tests/e2e/studio_workflow.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// At 1440 px and 360 px, light and dark, French and English:
//   - « Cas complexes » lists the seven templates with what their steps are; « Réponse à un appel d'offres » opens
//     with its Déroulé (step cards, inputs, deliverable), a step unfolds (on a phone, as a full-screen sheet);
//   - keyboard reorder on a handle: Space, ↓, Escape puts it back, announced in the live region;
//   - « Tester » → « Lancer le déroulé » with the sample: the card shows the steps, pauses on the matrix (its table
//     from the event), « Valider et continuer » goes on to the memo, the deliverable offers its Word export, and
//     the export really downloads a .docx; the harness's next-step chips act (export chips download, the column chip
//     joins its step's table);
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
let PORT = Number(process.env.STUDIO_PORT || 0);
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
  fr: { row: "Cas complexes", run: "Lancer le déroulé", ok: "Valider et continuer", word: "Exporter en Word", moved: /déplacée en position 2/, cancel: /Déplacement annulé/ },
  en: { row: "Complex cases", run: "Run the workflow", ok: "Approve and continue", word: "Export as Word", moved: /moved to position 2/, cancel: /Move cancelled/ },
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
  await sleep(150);
  await page.screenshot({ path: path.join(OUT, `${name}-${cfg.name}.png`) });
}

async function run(browser, cfg) {
  console.log(`\n${cfg.name}`);
  const { name, lang, ...options } = cfg;
  const tx = T[lang];
  const mobile = !!cfg.isMobile;
  const context = await browser.newContext({ ...options, acceptDownloads: true });
  const page = await context.newPage();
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
  await navTo(page, "#nav-studio");
  await page.waitForSelector("#view-studio-body .sd-tabs, #view-studio-body .sd-top");
  if (await page.locator(".sd-top").count()) await page.click(".sd-back");
  await page.waitForSelector(".sd-tpl-btn");
  // « Cas complexes »: the seven templates, each with what its steps are
  if (!(await page.locator(".sd-complex").isVisible())) await page.click("#sd-tpl-more summary").catch(() => null);
  await page.waitForSelector(".sd-complex .sd-tpl-btn", { timeout: 10000 });
  check((await page.locator(".sd-complex .sd-tpl-btn").count()) === 7, "seven complex templates");
  check((await page.locator("#sd-complex-title").textContent()) === tx.row, "the row's title");
  await shot(page, cfg, "01-complex-row", "#sd-complex-title");
  await page.click('.sd-complex .sd-tpl-btn[data-complex="tender"]');
  await page.waitForSelector(".wf-step", { timeout: 10000 });
  const n = await page.locator(".wf-step").count();
  check(n >= 4, `the tender template opens with its steps (${n})`);
  check(await noHScroll(page), "no horizontal scroll (editor)");
  await shot(page, cfg, "02-editor", "#sd-wf-sec");
  // keyboard reorder: Space, ↓, then Escape puts it back (announced)
  const handle = page.locator(".wf-step").first().locator(".wf-handle");
  await handle.focus();
  await page.keyboard.press("Space");
  await page.keyboard.press("ArrowDown");
  await sleep(120);
  check(tx.moved.test(await page.locator("#sd-wf-live").textContent()), "move announced");
  await page.keyboard.press("Escape");
  await sleep(120);
  check(tx.cancel.test(await page.locator("#sd-wf-live").textContent()), "cancel announced, step back");
  check((await page.locator(".wf-step").first().getAttribute("data-step")) === "s1", "s1 first again");
  // a step unfolds (a full-screen sheet on a phone)
  await page.locator(".wf-step").nth(1).locator(".wf-open").click();
  await page.waitForSelector(".wf-step-body");
  await shot(page, cfg, "03-step-open", mobile ? null : ".wf-step.is-open");
  if (mobile) await page.click(".wf-sheet-head button");
  else await page.locator(".wf-step.is-open .wf-open").click();
  // Tester: launch with the sample
  if (mobile) await page.click("#sd-ptab-test");
  await page.waitForSelector(".wf-launch", { timeout: 10000 });
  await shot(page, cfg, "04-launch", ".wf-launch");
  await page.locator(".wf-launch .btn", { hasText: lang === "fr" ? "Utiliser l'exemple" : "Use the sample" }).first().click();
  await page.waitForSelector(".wfc-pause", { timeout: 20000 });
  check(await page.locator(".wfc-table td").count() > 0, "the paused step's table, from the event");
  await shot(page, cfg, "05-pause", ".wfc");
  await page.locator(".wfc-pause .btn", { hasText: tx.ok }).click();
  await page.waitForSelector(".wfc-done", { timeout: 20000 });
  check(await page.locator(".wfc-deliv-item").count() >= 1, "the deliverable is offered");
  await page.waitForSelector(".sd-next", { timeout: 20000 }).catch(() => null);
  check(await page.locator(".sd-next").count() >= 2, "the harness's next-step chips");
  check(await noHScroll(page), "no horizontal scroll (card)");
  await shot(page, cfg, "06-done", ".wfc-done");
  const [dl] = await Promise.all([page.waitForEvent("download", { timeout: 20000 }), page.locator(".wfc-deliv-btns .btn", { hasText: tx.word }).first().click()]);
  check(/\.docx$/.test(dl.suggestedFilename()), `the memo downloads as Word (${dl.suggestedFilename()})`);
  // the chips act: an export chip downloads the file itself (never a message the agent cannot act on), another goes
  // with its step's validated output joined (the agent works on the real table)
  const chip = page.locator(".sd-next");
  const [dl2] = await Promise.all([page.waitForEvent("download", { timeout: 20000 }), chip.nth(0).click()]);
  check(/\.docx$/.test(dl2.suggestedFilename()), `the export chip downloads Word (${dl2.suggestedFilename()})`);
  const [dl3] = await Promise.all([page.waitForEvent("download", { timeout: 20000 }), chip.nth(1).click()]);
  check(/\.xlsx$/.test(dl3.suggestedFilename()), `the table's chip downloads Excel (${dl3.suggestedFilename()})`);
  const bots = await page.locator(".sd-msg-bot").count();
  const [req] = await Promise.all([page.waitForRequest((r) => r.url().endsWith("/api/chat") && r.method() === "POST", { timeout: 20000 }), chip.nth(2).click()]);
  const sentBody = JSON.parse(req.postData() || "{}");
  const joined = (sentBody.attachments || [])[0];
  check(joined && /\.json$/.test(joined.name) && joined.content.includes("rows"), `the column chip joins the step's table (${joined?.name})`);
  await page.waitForFunction((n) => [...document.querySelectorAll(".sd-msg-bot")].slice(n).some((x) => x.classList.contains("sd-msg-done")), bots, { timeout: 20000 });
  // a file of the person's own (a name with spaces and accents): the pause resumes with it (the resume token is bound
  // to the conversation, its files included, so the page sends them again)
  if (mobile) await page.keyboard.press("Control+Shift+K"); // the pane's head (and its button) is hidden on a phone
  else await page.click("#sd-test-reset");
  await page.waitForSelector(".wf-launch input[type=file]", { timeout: 10000 });
  await page.locator(".wf-launch input[type=file]").first().setInputFiles({ name: "Appel d'offres – ville été.md", mimeType: "text/markdown",
    buffer: Buffer.from("# Appel d'offres\n\nExigence 1 : hébergement en France.\nExigence 2 : support 24/7.\n") });
  await page.locator(".wf-launch .btn-primary").click();
  await page.waitForSelector(".wfc-pause", { timeout: 20000 });
  await page.locator(".wfc-pause .btn", { hasText: tx.ok }).click();
  await page.waitForSelector(".wfc-done", { timeout: 20000 });
  check(await page.locator(".wfc-deliv-item").count() >= 1, "a run on the person's own file resumes after its pause");
  check(errors.length === 0, `no script or CSP error ${errors.slice(0, 3).join(" | ")}`);
  check(third.length === 0, `no third-party request ${third.slice(0, 3).join(" ")}`);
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
