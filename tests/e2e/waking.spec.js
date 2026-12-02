// The waiting sheet while the hosted model's machine starts (waking.js, docs/WAKING.md), end to end. A fake
// OpenAI-compatible server (tests/fixtures/fake_vllm.py --wake-seconds) answers 503 like a scaled-to-zero endpoint,
// then serves; serve.py --base-url points the hosted mode at it.
//   node tests/e2e/waking.spec.js                 (starts and stops both servers; ports 8412 and 9612)
//   SHOTS=/tmp/shots ONLY=desk-light node tests/e2e/waking.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks, at 1440 and 360 px, light and dark: the chat opened on a starting model shows a card above the message box
// (title, bar, « Votre message partira dès que Bird est prêt », « Jouer en attendant »), never a modal on arrival and
// never the opening card; the message box stays usable; « Jouer en attendant » opens the sheet (title, honest line,
// bar, game); Space starts the game; « Fermer » mid-run keeps the record; closed once, the sheet does not come back
// when a message is sent during the same start; the card says « Votre message est gardé »; the turn that ran out of
// time goes on its own once the health says ready (the card leaves, the answer is drawn); a message in flight while
// the machine starts: « Prêt » on the first words. No CSP or script error, no third party, no horizontal scroll.
// Also: at 360 × 640 (touch) the whole sheet fits, « Fermer » included, the hint says « Touchez »; a model gone
// « down » while it is open closes it for the paused card; « Masquer le jeu » hides the game (keyboard, focus kept,
// remembered across a reload) and « Jouer en attendant » brings it back.
// Screenshots: look at them.
const { chromium } = require("playwright");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");

const ROOT = path.resolve(__dirname, "..", "..");
const PY = process.env.PYTHON || path.join(ROOT, ".venv", "bin", "python");
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
const FAKE = Number(process.env.FAKE_PORT) || 8412;
const PORT = Number(process.env.PORT) || 9612;
const URL = `http://127.0.0.1:${PORT}/`;
fs.mkdirSync(OUT, { recursive: true });

const procs = [];
function start(args) {
  const p = spawn(PY, args, { cwd: ROOT, env: { ...process.env, BIRD_RATE_LIMIT: "0" }, stdio: ["ignore", "pipe", "pipe"] });
  p.log = "";
  p.stdout.on("data", (d) => (p.log += d));
  p.stderr.on("data", (d) => (p.log += d));
  procs.push(p);
  return p;
}
const stopAll = () => procs.forEach((p) => p.kill());
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function up(url) {
  for (let i = 0; i < 80; i++) {
    try {
      await fetch(url);
      return;
    } catch {
      await sleep(250);
    }
  }
  throw new Error(`not up: ${url}`);
}
const asleep = (seconds) =>
  fetch(`http://127.0.0.1:${FAKE}/__sleep`, { method: "POST", body: JSON.stringify({ seconds }) });

const check = (cond, what) => {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
};

const CONFIGS = [
  { name: "desk-light", width: 1440, height: 900, colorScheme: "light" },
  { name: "desk-dark", width: 1440, height: 900, colorScheme: "dark" },
  { name: "phone-light", width: 360, height: 780, colorScheme: "light" },
  { name: "phone-dark", width: 360, height: 780, colorScheme: "dark" },
];

async function newPage(browser, cfg, problems, health) {
  const ctx = await browser.newContext({
    viewport: { width: cfg.width, height: cfg.height },
    colorScheme: cfg.colorScheme,
    deviceScaleFactor: 2,
    locale: "fr-FR",
    timezoneId: "Europe/Paris",
    ...(cfg.touch ? { hasTouch: true, isMobile: true } : {}),
  });
  const page = await ctx.newPage();
  // French, welcomed; a choice made on the page (« Masquer le jeu ») survives a reload
  await page.addInitScript(() => {
    const kept = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
    localStorage.setItem("bird.prefs", JSON.stringify({ ...kept, lang: "fr", welcomed: true }));
  });
  // the health says what the test decides (« waking » until it lets go), the rest of it is the real server's
  await page.route("**/api/health*", async (route) => {
    const r = await route.fetch();
    const j = await r.json();
    if (health.waking) j.model_state = "waking";
    if (health.state) j.model_state = health.state;
    await route.fulfill({ response: r, json: j });
  });
  page.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith("http://127.0.0.1") && !u.startsWith("data:") && !u.startsWith("blob:"))
      problems.push(`third-party request ${u}`);
  });
  page.on("console", (m) => {
    if (m.type() === "error" && !/Failed to load resource/.test(m.text())) problems.push(`console: ${m.text()}`);
  });
  page.on("pageerror", (e) => problems.push(`pageerror: ${e.message}`));
  return { ctx, page };
}

const sheet = (page) => page.locator("dialog.wk-sheet");
const card = (page) => page.locator("#model-status .wake-card");

/** The page opened on a starting model: the card, never a modal; « Jouer en attendant » opens the sheet. */
async function openSheet(page) {
  await card(page).waitFor({ state: "visible", timeout: 15000 });
  await page.locator('[data-act="wake-play-open"]').click();
  await sheet(page).waitFor({ state: "visible", timeout: 5000 });
}

async function noHScroll(page, what) {
  const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check(over <= 0, `${what}: no horizontal scroll`);
}

/** The chat opens on a starting model; a message runs out of time; it goes on its own once the model is ready. */
async function queued(browser, cfg) {
  const problems = [];
  const health = { waking: true };
  const { ctx, page } = await newPage(browser, cfg, problems, health);
  let chats = 0;
  // the first message meets a machine still starting until the turn's time is over: the server's « waking » error
  await page.route("**/api/chat", async (route) => {
    chats += 1;
    if (chats > 1) return route.continue();
    await sleep(1500);
    await route.fulfill({
      status: 200,
      contentType: "text/event-stream",
      body:
        'data: {"type":"status","state":"waking","attempt":1,"retry_in":3}\n\n' +
        'data: {"type":"error","code":"waking","message":"Le modèle se réveille."}\n\n' +
        'data: {"type":"done"}\n\n',
    });
  });
  await page.goto(URL);
  await card(page).waitFor({ state: "visible", timeout: 15000 });
  await sleep(2600);
  check((await page.locator("dialog[open]").count()) === 0, `${cfg.name}: no modal on arrival`);
  const words = await card(page).innerText();
  check(/Bird démarre une machine/.test(words) && /Votre message partira dès que Bird est prêt/.test(words) && /Jouer en attendant/.test(words),
    `${cfg.name}: the card above the message box says it (title, « partira dès que Bird est prêt », « Jouer en attendant »)`); // prettier-ignore
  check(!/déjà écrire|Fermez/.test(await page.locator("#model-status").innerText()), `${cfg.name}: one wording, no contradiction`);
  await page.waitForFunction(() => Number(document.querySelector("#model-status [role=progressbar]")?.getAttribute("aria-valuenow")) > 0, null, { timeout: 8000 }).catch(() => {});
  const barNow = Number(await card(page).locator('[role="progressbar"]').getAttribute("aria-valuenow"));
  check(barNow > 0 && barNow < 100, `${cfg.name}: the card's bar moves (${barNow} %)`);
  await page.fill("#composer-input", "test");
  check(!(await page.locator("#btn-send").isDisabled()), `${cfg.name}: the message box is usable while the machine starts`);
  await page.fill("#composer-input", "");
  await page.screenshot({ path: path.join(OUT, `waking-card-${cfg.name}.png`) });
  await page.locator('[data-act="wake-play-open"]').click();
  await sheet(page).waitFor({ state: "visible", timeout: 5000 });
  const s = sheet(page);
  check(/Bird démarre une machine/.test(await s.innerText()), `${cfg.name}: « Jouer en attendant » opens the sheet`);
  check(/soucieux de son énergie/.test(await s.innerText()), `${cfg.name}: the honest line`);
  check(!/trafic/i.test(await s.innerText()), `${cfg.name}: no traffic claimed`);
  check((await page.locator(".launch-card, .launch").count()) === 0 || !(await page.locator(".launch-card").isVisible().catch(() => false)),
    `${cfg.name}: never the opening card for a starting model`); // prettier-ignore
  check(await s.locator('canvas.wk-canvas').isVisible(), `${cfg.name}: the game is drawn`);
  await sleep(2200);
  const now1 = Number(await s.locator('[role="progressbar"]').getAttribute("aria-valuenow"));
  check(now1 > 0 && now1 < 100, `${cfg.name}: the bar moves (${now1} %)`);
  await page.screenshot({ path: path.join(OUT, `waking-open-${cfg.name}.png`) });
  // Space plays: the score moves
  await page.keyboard.press("Space");
  await sleep(1600);
  const score = await s.locator(".wk-score").innerText();
  check(/Score [1-9]/.test(score), `${cfg.name}: Space starts the game (${score})`);
  await page.screenshot({ path: path.join(OUT, `waking-game-${cfg.name}.png`) });
  await noHScroll(page, cfg.name);
  // « Fermer » mid-run: the record is kept, the composer gets the focus back
  await s.locator('[data-act="wake-close"]').click();
  const best = await page.evaluate(() => Number(localStorage.getItem("bird.wake.best")) || 0);
  check(best > 0, `${cfg.name}: closed mid-run, the record is kept (${best})`);
  await s.waitFor({ state: "detached", timeout: 3000 });
  check(await page.evaluate(() => document.activeElement?.dataset.act === "wake-play-open"),
    `${cfg.name}: closed, the focus is back on « Jouer en attendant »`); // prettier-ignore
  // a message while it starts: closed once, the sheet stays closed for this start; the card says the message waits
  await page.fill("#composer-input", "Bonjour Bird");
  await page.keyboard.press("Control+Enter");
  await sheet(page).waitFor({ state: "visible", timeout: 5000 });
  check(/Votre message est gardé/.test(await sheet(page).innerText()), `${cfg.name}: the message is kept`);
  // the turn runs out of time: the message stays queued (« Me prévenir » armed), the sheet stays
  await page.waitForFunction(() => document.querySelector('[data-error="waking"]'), null, { timeout: 15000 });
  check((await page.locator("dialog.wk-sheet").count()) === 0, `${cfg.name}: closed once, the sheet does not come back on send`);
  await page.waitForFunction(() => /Votre message est gardé/.test(document.querySelector("#model-status")?.innerText || ""), null, { timeout: 5000 });
  check(true, `${cfg.name}: the card says the message is kept`);
  await page.screenshot({ path: path.join(OUT, `waking-queued-${cfg.name}.png`) });
  // the machine runs: the card leaves and the message goes on its own
  health.waking = false;
  await card(page).waitFor({ state: "detached", timeout: 15000 });
  check(true, `${cfg.name}: the card leaves once the health says ready`);
  await page.waitForFunction(() => /Ici Bird/.test(document.getElementById("conversation")?.innerText || ""), null, { timeout: 20000 });
  check(chats === 2, `${cfg.name}: the queued message went on its own (${chats} requests)`);
  await page.screenshot({ path: path.join(OUT, `waking-sent-${cfg.name}.png`) });
  check(problems.length === 0, `${cfg.name}: no CSP or script error, no third party ${problems.join(" | ")}`);
  await ctx.close();
}

/** A message in flight while the real (fake) machine starts: the server waits, « Prêt » on the first words. */
async function inflight(browser, cfg) {
  const problems = [];
  const health = { waking: true };
  const { ctx, page } = await newPage(browser, cfg, problems, health);
  await page.goto(URL);
  await card(page).waitFor({ state: "visible", timeout: 15000 });
  await asleep(14);
  await page.fill("#composer-input", "Bonjour");
  await page.keyboard.press("Control+Enter");
  // the answer shows its own waking line: the card keeps one line (« Jouer en attendant »), never a second bar
  await page.waitForFunction(() => document.querySelector("#model-status .wake-card.is-compact"), null, { timeout: 10000 });
  check(true, `${cfg.name}: in flight, the card turns to one line`);
  await page.locator('[data-act="wake-play-open"]').click();
  await sheet(page).waitFor({ state: "visible", timeout: 5000 });
  await page.waitForFunction(() => /Prêt/.test(document.querySelector("dialog.wk-sheet")?.innerText || ""), null, { timeout: 40000 });
  check(true, `${cfg.name}: in flight, « Prêt » when the model writes`);
  health.waking = false;
  await sheet(page).waitFor({ state: "detached", timeout: 5000 });
  await page.waitForFunction(() => /Ici Bird/.test(document.getElementById("conversation")?.innerText || ""), null, { timeout: 20000 });
  await page.screenshot({ path: path.join(OUT, `waking-inflight-${cfg.name}.png`) });
  check(problems.length === 0, `${cfg.name}: no CSP or script error ${problems.join(" | ")}`);
  await ctx.close();
}

/** A small phone (360 × 640, touch): the whole sheet fits, « Fermer » included; « Touchez »; close to write. */
async function smallPhone(browser, colorScheme) {
  const problems = [];
  const health = { waking: true };
  const cfg = { name: `phone640-${colorScheme}`, width: 360, height: 640, colorScheme, touch: true };
  const { ctx, page } = await newPage(browser, cfg, problems, health);
  await page.goto(URL);
  await card(page).waitFor({ state: "visible", timeout: 15000 });
  const composer = await page.locator("#composer").boundingBox();
  check(composer && composer.y + composer.height <= 640, `${cfg.name}: the card leaves the message box on screen`);
  await page.screenshot({ path: path.join(OUT, `waking-card-${cfg.name}.png`) });
  await page.locator('[data-act="wake-play-open"]').tap();
  const s = sheet(page);
  await s.waitFor({ state: "visible", timeout: 5000 });
  await sleep(600);
  const box = await s.locator('[data-act="wake-close"]').boundingBox();
  check(box && box.y >= 0 && box.y + box.height <= 640 && box.x + box.width <= 360, `${cfg.name}: « Fermer » is on screen (${JSON.stringify(box)})`);
  const scrolls = await s.evaluate((d) => d.scrollHeight - d.clientHeight);
  check(scrolls <= 0, `${cfg.name}: the sheet fits without scrolling (${scrolls} px over)`);
  const text = await s.innerText();
  check(/Touchez pour battre des ailes/.test(text), `${cfg.name}: the touch hint`);
  check(/Votre message partira dès que Bird est prêt/.test(text) && !/déjà écrire|Fermez/.test(text), `${cfg.name}: one wording`);
  await page.screenshot({ path: path.join(OUT, `waking-open-${cfg.name}.png`) });
  // a tap plays; a first flap lives well past the first seconds
  await s.locator("canvas.wk-canvas").tap();
  await sleep(2200);
  check(!/Touché/.test(await s.locator(".wk-hint").innerText()), `${cfg.name}: a single first tap survives 2 s`);
  await page.screenshot({ path: path.join(OUT, `waking-game-${cfg.name}.png`) });
  // no more taps: the first smokestack ends the run, « Touché » on the scene and under it
  await page.waitForFunction(() => /Touché/.test(document.querySelector(".wk-hint")?.innerText || ""), null, { timeout: 12000 });
  check(/Touchez pour rejouer/.test(await s.locator(".wk-hint").innerText()), `${cfg.name}: game over, « Touchez pour rejouer »`);
  await sleep(500);
  await page.screenshot({ path: path.join(OUT, `waking-over-${cfg.name}.png`) });
  const best = await page.evaluate(() => Number(localStorage.getItem("bird.wake.best")) || 0);
  // the model is ready after a run: « Prêt » with the run's score beside it
  health.waking = false;
  await page.waitForFunction(() => /Prêt/.test(document.querySelector("dialog.wk-sheet")?.innerText || ""), null, { timeout: 10000 });
  check(/Votre score\s*:\s*\d+/.test(await s.innerText()), `${cfg.name}: « Prêt » with the final score (record ${best})`);
  await page.screenshot({ path: path.join(OUT, `waking-ready-${cfg.name}.png`) });
  await noHScroll(page, cfg.name);
  check(problems.length === 0, `${cfg.name}: no error ${problems.join(" | ")}`);
  await ctx.close();
}

/** The model goes « down » while the sheet is open: the sheet closes, the paused line (or opening card) says it. */
async function wentDown(browser) {
  const problems = [];
  const health = { waking: true };
  const cfg = { name: "down", width: 1440, height: 900, colorScheme: "light" };
  const { ctx, page } = await newPage(browser, cfg, problems, health);
  await page.goto(URL);
  await openSheet(page);
  health.waking = false;
  health.state = "down";
  await sheet(page).waitFor({ state: "detached", timeout: 9000 });
  const said = await page.evaluate(
    () => !!(document.querySelector("#model-status:not([hidden])") || document.querySelector(".launch-card")),
  );
  check(said, "down: the sheet closed, the paused line or the opening card says it");
  await page.screenshot({ path: path.join(OUT, "waking-down.png") });
  check(problems.length === 0, `down: no error ${problems.join(" | ")}`);
  await ctx.close();
}

/** « Masquer le jeu »: the game goes (keyboard), the focus stays in the sheet, the choice survives a reload, and
 *  « Jouer en attendant » brings it back; Space is the page's again while it is hidden. */
async function hideGame(browser, cfg) {
  const problems = [];
  const health = { waking: true };
  const { ctx, page } = await newPage(browser, cfg, problems, health);
  await page.goto(URL);
  const s = sheet(page);
  await openSheet(page);
  const hide = s.locator('[data-act="wake-game-hide"]');
  check(/Masquer le jeu/.test(await hide.innerText()), `${cfg.name}: « Masquer le jeu » is there, labelled`);
  await hide.focus();
  await page.keyboard.press("Enter"); // the keyboard hides it too
  await s.locator("canvas.wk-canvas").waitFor({ state: "detached", timeout: 3000 });
  check(await page.evaluate(() => document.activeElement?.dataset.act === "wake-game-show"),
    `${cfg.name}: hidden, the focus is on « Jouer en attendant »`); // prettier-ignore
  check(await s.isVisible(), `${cfg.name}: the sheet stays, only the game went`);
  const kept = await page.evaluate(() => JSON.parse(localStorage.getItem("bird.prefs")).wakeGame);
  check(kept === "off", `${cfg.name}: the choice is kept in Bird's prefs`);
  await sleep(400);
  await page.screenshot({ path: path.join(OUT, `waking-hidden-${cfg.name}.png`) });
  // the next visit: still hidden (remembered), no modal; the card offers « Jouer en attendant »
  await page.keyboard.press("Escape");
  await page.reload();
  await card(page).waitFor({ state: "visible", timeout: 15000 });
  await sleep(500);
  check((await page.locator("dialog[open]").count()) === 0, `${cfg.name}: after a reload, no modal`);
  check((await page.evaluate(() => JSON.parse(localStorage.getItem("bird.prefs")).wakeGame)) === "off", `${cfg.name}: still hidden after a reload`);
  // « Jouer en attendant » (the card's, then the sheet's): the game comes back, the scene has the focus, Space plays
  await page.locator('[data-act="wake-play-open"]').click();
  await s.waitFor({ state: "visible", timeout: 5000 });
  await s.locator("canvas.wk-canvas").waitFor({ state: "visible", timeout: 3000 });
  await sleep(300);
  check(await page.evaluate(() => document.activeElement?.classList.contains("wk-canvas")), `${cfg.name}: shown again, the scene has the focus`);
  await sleep(300);
  await page.keyboard.press("Space");
  await sleep(1600);
  check(/Score [1-9]/.test(await s.locator(".wk-score").innerText()), `${cfg.name}: shown again, Space plays`);
  const back = await page.evaluate(() => JSON.parse(localStorage.getItem("bird.prefs")).wakeGame);
  check(back === undefined, `${cfg.name}: shown again, remembered too`);
  await noHScroll(page, cfg.name);
  check(problems.length === 0, `${cfg.name}: no error ${problems.join(" | ")}`);
  await ctx.close();
}

/** Reduced motion: a still scene, « Jouer » starts a slow run. */
async function reducedMotion(browser) {
  const problems = [];
  const health = { waking: true };
  const cfg = { name: "reduced", width: 1440, height: 900, colorScheme: "light" };
  const { ctx, page } = await newPage(browser, cfg, problems, health);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto(URL);
  await openSheet(page);
  check(/Animations réduites/.test(await sheet(page).innerText()), "reduced motion: said");
  await sleep(1200);
  check(/Score 0/.test(await sheet(page).locator(".wk-score").innerText()), "reduced motion: nothing moves on its own");
  await sheet(page).locator('[data-act="wake-play"]').click();
  await sleep(2500);
  check(/Score [1-9]/.test(await sheet(page).locator(".wk-score").innerText()), "reduced motion: « Jouer » starts a slow run");
  await page.screenshot({ path: path.join(OUT, "waking-reduced.png") });
  check(problems.length === 0, `reduced: no error ${problems.join(" | ")}`);
  await ctx.close();
}

(async () => {
  start(["tests/fixtures/fake_vllm.py", "--port", String(FAKE), "--wake-seconds", "1"]);
  start(["scripts/serve.py", "--base-url", `http://127.0.0.1:${FAKE}/v1`, "--model", "adubrou/Bird-S-4B", "--port", String(PORT)]);
  await up(`http://127.0.0.1:${FAKE}/v1/models`);
  await up(`${URL}api/health`);
  const browser = await chromium.launch();
  try {
    for (const cfg of CONFIGS) {
      if (ONLY && cfg.name !== ONLY) continue;
      console.log(cfg.name);
      await queued(browser, cfg);
      await hideGame(browser, cfg);
    }
    if (!ONLY || ONLY === "desk-light") {
      await inflight(browser, CONFIGS[0]);
      await reducedMotion(browser);
      await wentDown(browser);
    }
    if (!ONLY || ONLY.startsWith("phone640")) {
      for (const scheme of ["light", "dark"]) await smallPhone(browser, scheme);
    }
  } finally {
    await browser.close();
    stopAll();
  }
})().catch((e) => {
  console.error(e);
  for (const p of procs) console.error(p.log.slice(-2000));
  stopAll();
  process.exit(1);
});
