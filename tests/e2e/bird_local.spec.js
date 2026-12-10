// « Se connecter au Bird local » end to end: a fake OpenAI-compatible server (tests/fixtures/fake_vllm.py) stands in
// for vLLM, scripts/bird_local.py runs the local Bird on 127.0.0.1:8765, and a hosted-mode page (serve.py --demo on
// another port, its origin allowed by the local Bird) connects to it and runs a full turn through it.
//   node tests/e2e/bird_local.spec.js            (starts and stops the three servers itself; ports 8399, 8765, 9417)
//   SHOTS=/tmp/shots ONLY=desk-light node tests/e2e/bird_local.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks: the third choice in Settings → Modèle; with Bird local stopped, the three-step card (never a raw error); the
// installer's link (#bird-local=8765:SECRET) connects in one click, nothing typed; without the secret, the « collez le
// lien » card (FR and EN; a wrong link refused, the right one accepted); the header badge « Bird local »; a turn
// answered by the machine, every /api/ call of the turn sent to 127.0.0.1:8765 and none to the hosted server; a tab
// with no secret: still the machine, which asks for it, never the hosted server; the footprint note; Bird local
// stopped mid-conversation: the card in the turn; disconnect returns to the hosted model; the page served by Bird
// local itself (http://127.0.0.1:8765/#pair=SECRET, or the paste dialog without it). No CSP or script error, no third
// party, no horizontal scroll. Screenshots at 360 px and 1280 px, light and dark (look at them).
const { chromium } = require("playwright");
const { backToChat, navTo, settingsSection } = require("./nav-ui"); // the arrow, or the browser's Back on a desk with the sidebar open
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const http = require("http");

const ROOT = path.resolve(__dirname, "..", "..");
const PY = process.env.PYTHON || path.join(ROOT, ".venv", "bin", "python");
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
const HOSTED = `http://127.0.0.1:${process.env.HOSTED_PORT || 9417}`;
const LOCAL = "http://127.0.0.1:8765";
// Bird local's pairing secret (27 symbols): written where bird_local.py keeps it (0600), never on its command line
const SECRET = "K7QMW4XD23456789ABCDEFGHJKM";
const LINK = `${HOSTED}/#bird-local=8765:${SECRET}`; // what the installer opens
fs.mkdirSync(OUT, { recursive: true });
// « Mon ordinateur »: Bird local runs as an ordinary account (uid 1000 when this test runs as root: Bird grants no
// folder to root) with a home of its own in /tmp (never inside Bird's own folder), $BIRD_HOME inside it, and a
// stand-in for zenity (tests/fixtures/fake_dialogs/zenity) answering the system's windows from $BIRD_E2E_DIALOG
const os = require("os");
const { execFileSync } = require("child_process");
const LOCAL_HOME = fs.mkdtempSync(path.join(os.tmpdir(), "bird-local-e2e-"));
const BIRD_HOME = path.join(LOCAL_HOME, ".bird");
const TEST_FOLDER = path.join(LOCAL_HOME, "Rapports");
const DIALOG = path.join(LOCAL_HOME, ".e2e-dialog");
for (const d of ["Rapports", "Documents"]) fs.mkdirSync(path.join(LOCAL_HOME, d), { recursive: true });
// the pairing secret where Bird local keeps it: its own config folder (0700), a 0600 file of its account
const CFG = path.join(LOCAL_HOME, ".config", "bird");
fs.mkdirSync(CFG, { recursive: true, mode: 0o700 });
fs.chmodSync(path.join(LOCAL_HOME, ".config"), 0o700);
fs.chmodSync(CFG, 0o700);
fs.writeFileSync(path.join(CFG, "local.json"), JSON.stringify({ secret: SECRET }), { mode: 0o600 });
fs.chmodSync(path.join(CFG, "local.json"), 0o600);
const AS_ROOT = process.getuid && process.getuid() === 0;
if (AS_ROOT) execFileSync("chown", ["-R", "1000:1000", LOCAL_HOME]);
const answer = (choice, yes) => fs.writeFileSync(DIALOG, `${choice}\n${yes ? "yes" : "no"}\n`, { mode: 0o644 });
answer("cancel", false);

const CONFIGS = [
  { name: "m360-light", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
  { name: "desk-light", viewport: { width: 1280, height: 900 }, colorScheme: "light" },
  { name: "desk-dark", viewport: { width: 1280, height: 900 }, colorScheme: "dark" },
].filter((c) => !ONLY || c.name.includes(ONLY));

const procs = [];
function start(args, name) {
  const env = { ...process.env, XDG_CONFIG_HOME: path.join(OUT, ".cfg"), BIRD_HOME };
  let cmd = PY;
  let argv = args;
  if (name === "bird_local") {
    Object.assign(env, {
      HOME: LOCAL_HOME,
      XDG_CONFIG_HOME: path.join(LOCAL_HOME, ".config"),
      DISPLAY: ":99",
      PATH: `${path.join(ROOT, "tests", "fixtures", "fake_dialogs")}:${process.env.PATH}`,
      BIRD_E2E_DIALOG: DIALOG,
    });
    if (AS_ROOT) {
      for (const k of ["SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"]) delete env[k]; // root's, unreadable
      cmd = "setpriv";
      argv = ["--reuid=1000", "--regid=1000", "--init-groups", PY, ...args];
    }
  }
  const p = spawn(cmd, argv, { cwd: ROOT, env, stdio: ["ignore", "pipe", "pipe"] });
  p.log = "";
  p.stdout.on("data", (d) => (p.log += d));
  p.stderr.on("data", (d) => (p.log += d));
  p.name = name;
  procs.push(p);
  return p;
}
function stop(p) {
  if (p && p.exitCode === null) p.kill("SIGTERM");
}
async function waitUp(url, ms = 30000) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    const ok = await new Promise((res) => {
      http.get(url, (r) => (r.resume(), res(r.statusCode < 500))).on("error", () => res(false));
    });
    if (ok) return;
    await new Promise((r) => setTimeout(r, 300));
  }
  throw new Error(`not up: ${url}`);
}
async function waitDown(url, ms = 10000) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    const up = await new Promise((res) => http.get(url, (r) => (r.resume(), res(true))).on("error", () => res(false)));
    if (!up) return;
    await new Promise((r) => setTimeout(r, 200));
  }
}
const startLocal = () =>
  start(["scripts/bird_local.py", "--vllm-url", "http://127.0.0.1:8399/v1", "--no-browser",
    "--allow-origin", HOSTED, "--port", "8765"], "bird_local"); // prettier-ignore

const problems = [];
function watch(page, name, apiCalls) {
  page.on("request", (r) => {
    const u = r.url();
    // the hosted page and Bird local are both on this machine (127.0.0.1, or localhost for the second probe)
    if (!/^http:\/\/(127\.0\.0\.1|localhost):/.test(u) && !u.startsWith("data:") && !u.startsWith("blob:"))
      problems.push(`${name}: third-party request ${u}`);
    if (/\/api\//.test(u)) apiCalls.push(u);
  });
  page.on("console", (m) => {
    const text = m.text();
    // a fetch to a stopped Bird local logs « Failed to load resource » / ERR_CONNECTION_REFUSED: expected there
    if (/ERR_CONNECTION_REFUSED|Failed to load resource|Failed to fetch/.test(text)) return;
    if (m.type() === "error" || /Content Security Policy|Refused/.test(text)) problems.push(`${name}: console ${m.type()}: ${text}`);
  });
  page.on("pageerror", (e) => problems.push(`${name}: pageerror ${e.message}`));
}
async function noHScroll(page, name, where) {
  const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  if (over > 1) problems.push(`${name}: horizontal scroll ${over}px on ${where}`);
}
const prefs = (extra = {}) =>
  JSON.stringify({ lang: "fr", theme: "system", welcomed: true, thinking: true, thinkingV: 2, ...extra });

async function newPage(browser, cfg, init) {
  const { name, ...opts } = cfg;
  const ctx = await browser.newContext({ ...opts, locale: "fr-FR", timezoneId: "Europe/Paris" });
  await ctx.addInitScript(init.script, init.arg);
  const page = await ctx.newPage();
  const apiCalls = [];
  watch(page, name, apiCalls);
  return { ctx, page, apiCalls };
}
const setStorage = ([p, pair]) => {
  // once per tab (a reload keeps what the page stored); a second tab of the same browser keeps it too (e2e.keep)
  if (sessionStorage.getItem("e2e.init") || localStorage.getItem("e2e.keep")) return;
  sessionStorage.setItem("e2e.init", "1");
  localStorage.setItem("bird.prefs", p);
  if (pair) localStorage.setItem("bird.localPair", pair);
};

async function openModelSettings(page) {
  // the model pill opens its menu, « Plus de réglages » the model choice; on a phone the pill shows only in Bird
  // local, else the side menu leads there
  if (await page.locator("#btn-model").isVisible()) {
    await page.click("#btn-model");
    await page.click("#model-menu .mm-more");
  } else {
    await page.click("#btn-menu");
    await navTo(page, "#nav-settings");
  }
  await page.waitForSelector("#settings-model", { state: "attached" });
  await settingsSection(page, "#settings-model"); // a phone: the section's own page (UI/UX batch B)
  await page.waitForSelector("#settings-model");
}
async function chooseLocal(page) {
  await page.locator('.mode-local').click();
  await page.waitForSelector('#local-panel [data-local="found"], #local-panel [data-local="down"], #local-panel [data-local="connected"], #btn-model.is-local', { timeout: 15000 });
}
async function shot(page, file, locator) {
  if (locator) await locator.scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(OUT, file) });
}
async function send(page, text) {
  await page.fill("#composer-input", text);
  await page.press("#composer-input", "Control+Enter");
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
  await page.waitForTimeout(400);
}

// Bird local found, this browser without its key: the « collez le lien » card. Shape refused, a wrong link refused
// (the right shape, another key), then the right link: connected, the key kept, nothing else typed
async function pasteFlow(page, cfg, lang) {
  await chooseLocal(page);
  const card = page.locator('#local-panel [data-local="found"]');
  try {
    await card.locator('[data-local="pair-form"]').waitFor({ timeout: 10000 });
  } catch {
    problems.push(`${cfg.name}/${lang}: no « collez le lien » card without the key`);
    await shot(page, `FAIL-local-paste-${lang}-${cfg.name}.png`);
    return;
  }
  const text = await card.innerText();
  const want = lang === "en" ? /Bird local link/ : /Lien de Bird local/;
  if (!want.test(text)) problems.push(`${cfg.name}/${lang}: paste card text « ${text.slice(0, 160)} »`);
  if (/null|undefined|ABCD-EFGH/.test(text)) problems.push(`${cfg.name}/${lang}: stray text in the paste card`);
  const label = await page.locator('label[for="local-code"]').count();
  if (!label) problems.push(`${cfg.name}/${lang}: the link field has no label`);
  await noHScroll(page, cfg.name, `paste card ${lang}`);
  await shot(page, `local-paste-${lang}-${cfg.name}.png`, page.locator("#local-panel"));
  await page.fill("#local-code", "https://bird-s.vercel.app/");
  await page.click('[data-act="local-connect"]');
  await page.waitForFunction(() => document.getElementById("local-code-err")?.textContent.trim());
  if ((await page.locator("#local-code").getAttribute("aria-invalid")) !== "true") problems.push(`${cfg.name}/${lang}: bad link not marked invalid`);
  await page.fill("#local-code", `${HOSTED}/#bird-local=8765:${"Z".repeat(27)}`);
  await page.click('[data-act="local-connect"]');
  await page.waitForFunction((t) => (document.getElementById("local-code-err")?.textContent || "") !== t, await page.locator("#local-code-err").innerText()).catch(() => {});
  if (await page.locator("#btn-model.is-local").count()) problems.push(`${cfg.name}/${lang}: a wrong key was accepted`);
  await noHScroll(page, cfg.name, `paste card error ${lang}`);
  await shot(page, `local-paste-error-${lang}-${cfg.name}.png`, page.locator("#local-panel"));
  await page.fill("#local-code", `  ${LINK}  `);
  await page.click('[data-act="local-connect"]');
  try {
    await page.waitForSelector("#btn-model.is-local", { timeout: 10000 });
  } catch {
    problems.push(`${cfg.name}/${lang}: the right link did not connect`);
    await shot(page, `FAIL-local-paste-ok-${lang}-${cfg.name}.png`);
  }
}

// « Mon ordinateur · bêta », linked to Bird local: the system's window is refused a system folder, a folder chosen
// in it is listed, a shortcut asks first, both counted by the chip above the message box, removed (after the undo
// delay); every call went to the machine, none to the hosted server. tests/e2e/local_folders.spec.js does the rest.
async function foldersFlow(page, cfg, apiCalls) {
  const panel = page.locator("#settings-computer");
  try {
    await panel.locator('[data-act="folder-pick"]').waitFor({ timeout: 8000 });
  } catch {
    problems.push(`${cfg.name}: no « Mon ordinateur » panel with « Choisir un dossier… » linked to Bird local`);
    await shot(page, `FAIL-folders-${cfg.name}.png`);
    return;
  }
  const head = await panel.locator("h3").innerText();
  // the secure mode is the only one that will reach the computer, and it is not there yet: said as such
  if (!/Mode sécurisé/.test(head) || !/en préparation/i.test(head) || /bêta|Mon ordinateur/i.test(head)) problems.push(`${cfg.name}: folders panel title « ${head} »`);
  const lead = await panel.locator('[data-local="folders-none"]').innerText().catch(() => "");
  if (!/Bird\sne\slit\saucun\sfichier/.test(lead)) problems.push(`${cfg.name}: the empty panel promises something « ${lead} »`);
  answer("/etc", false);
  await panel.locator('[data-act="folder-pick"]').click();
  await panel.locator(".lf-note.is-error").waitFor({ timeout: 8000 }).catch(() => {});
  const why = await panel.locator(".lf-note").innerText().catch(() => "");
  if (!/système/.test(why)) problems.push(`${cfg.name}: refusal of /etc says « ${why} »`);
  answer(TEST_FOLDER, false);
  await panel.locator('[data-act="folder-pick"]').click();
  try {
    await panel.locator(".lf-item", { hasText: "Rapports" }).waitFor({ timeout: 8000 });
  } catch {
    problems.push(`${cfg.name}: the chosen folder is not listed`);
    return;
  }
  // Documents is offered, never granted without « Autoriser » in the system's window
  const sug = panel.locator('[data-act="folder-shortcut"][data-key="documents"]');
  if (!(await sug.count())) problems.push(`${cfg.name}: no Documents shortcut`);
  if ((await panel.locator(".lf-item").count()) !== 1) problems.push(`${cfg.name}: Documents granted without a click`);
  if (/null|undefined|false/.test(await panel.innerText())) problems.push(`${cfg.name}: a stray null in the panel`);
  await noHScroll(page, cfg.name, "folders panel");
  await shot(page, `local-folders-${cfg.name}.png`, panel);
  answer("cancel", true);
  await sug.click();
  await panel.locator(".lf-item", { hasText: "Documents" }).waitFor({ timeout: 8000 }).catch(() => problems.push(`${cfg.name}: shortcut not granted`));
  // the chip above the message box: « 2 dossiers », a click comes back here
  await backToChat(page);
  const chip = page.locator("#local-folders .lf-chip");
  try {
    await chip.waitFor({ timeout: 5000 });
    // the chip promises nothing: no file search yet, « Bientôt » next to the count
    if (!/^2\sdossiers\s*Bientôt\s:\sBird cherchera dans ces dossiers$/.test((await chip.innerText()).trim())) problems.push(`${cfg.name}: chip « ${await chip.innerText()} »`);
    await noHScroll(page, cfg.name, "folders chip");
    const box = await chip.boundingBox();
    if (box && box.x + box.width > cfg.viewport.width) problems.push(`${cfg.name}: the folders chip overflows (${Math.round(box.x + box.width)} px)`);
    await shot(page, `local-folders-chip-${cfg.name}.png`);
    await chip.click();
    await page.waitForSelector("#settings-computer .lf-item");
  } catch {
    problems.push(`${cfg.name}: no « 2 dossiers » chip above the message box`);
    await openModelSettings(page);
  }
  for (let n = 2; n > 0; n--) {
    await page.locator('#settings-computer [data-act="folder-remove"]').first().click();
    await page.waitForFunction((k) => document.querySelectorAll("#settings-computer .lf-item").length === k - 1, n).catch(() => {});
  }
  try {
    await page.waitForSelector('#settings-computer [data-local="folders-none"]', { timeout: 5000 });
  } catch {
    problems.push(`${cfg.name}: the folders were not removed`);
  }
  await page.waitForTimeout(5600); // « Annuler » no longer offered: Bird local is told
  const calls = apiCalls.filter((u) => u.includes("/api/local/folders"));
  if (!calls.some((u) => /\/pick$/.test(u))) problems.push(`${cfg.name}: the system's chooser was never asked`);
  if (!calls.length || calls.some((u) => !u.startsWith(LOCAL))) problems.push(`${cfg.name}: folders calls ${calls.join(", ")}`);
  await backToChat(page);
  if (await page.locator("#local-folders .lf-chip").isVisible().catch(() => false)) problems.push(`${cfg.name}: chip stays with no folder`);
  await openModelSettings(page);
}

(async () => {
  const fake = start(["tests/fixtures/fake_vllm.py", "--port", "8399", "--structured"], "fake_vllm");
  const hosted = start(["scripts/serve.py", "--demo", "--port", HOSTED.split(":").pop()], "hosted");
  await waitUp("http://127.0.0.1:8399/v1/models");
  await waitUp(`${HOSTED}/api/health`);
  const browser = await chromium.launch();
  let local = null;
  try {
    // ---- A. Bird local stopped: the choice, then the three steps
    for (const cfg of CONFIGS) {
      const { ctx, page } = await newPage(browser, cfg, { script: setStorage, arg: [prefs(), null] });
      await page.goto(HOSTED, { waitUntil: "networkidle" });
      await openModelSettings(page);
      if ((await page.locator("#settings-model .mode-local").count()) !== 1) problems.push(`${cfg.name}: no Bird local choice`);
      const title = await page.locator(".mode-local .mode-title").innerText();
      if (!/Bird local · bêta/.test(title)) problems.push(`${cfg.name}: local choice title « ${title} »`);
      await chooseLocal(page);
      const down = page.locator('#local-panel [data-local="down"]');
      if (!(await down.count())) problems.push(`${cfg.name}: no « ne répond pas » card with Bird local stopped`);
      else {
        const text = await down.innerText();
        // one command for the visitor's system, the page waits on its own; the developer steps fold away
        if (!/curl -fsSL https:\/\/\S+\/install\.sh \| sh|irm https:\/\/\S+\/install\.ps1 \| iex/.test(text))
          problems.push(`${cfg.name}: the card lacks the one install command`);
        if (/vllm serve|bird_local\.py|appairage/.test(text)) problems.push(`${cfg.name}: developer steps shown unfolded`);
        if (!/En attente de Bird/.test(text)) problems.push(`${cfg.name}: no « En attente de Bird »`);
        await down.locator('.local-os[data-os="windows"]').click();
        if (!/irm https:\/\/\S+\/install\.ps1 \| iex/.test(await down.innerText())) problems.push(`${cfg.name}: Windows tab`);
        if ((await down.locator(".local-manual .local-step").count()) !== 3) problems.push(`${cfg.name}: manual steps missing`);
        if (/TypeError|Failed|HTTP|ERR_/.test(text)) problems.push(`${cfg.name}: raw error in the card`);
      }
      await noHScroll(page, cfg.name, "settings (down)");
      await shot(page, `local-unreachable-${cfg.name}.png`, page.locator("#local-panel"));
      // the hosted chat alone: no « Mon ordinateur » panel, no folders chip, no call to the folders API
      if (await page.locator("#settings-computer").count()) problems.push(`${cfg.name}: « Mon ordinateur » on the hosted chat alone`);
      await ctx.close();
    }

    // ---- A2. menu → « Bird local » while nothing runs: the settings with the install card, never a loop (red team)
    {
      const cfg = CONFIGS[CONFIGS.length - 1];
      const { ctx, page, apiCalls } = await newPage(browser, cfg, { script: setStorage, arg: [prefs(), null] });
      await page.goto(HOSTED, { waitUntil: "networkidle" });
      if (await page.locator("#btn-model").isVisible()) {
        await page.click("#btn-model");
        await page.click('#model-menu [data-mode="local"]');
        try {
          await page.waitForSelector('#local-panel [data-local="down"]', { timeout: 10000 });
        } catch {
          problems.push("menu → Bird local (not running): no install card");
        }
        await page.waitForTimeout(1500);
        const probes = apiCalls.filter((u) => u.startsWith(LOCAL) && u.includes("/api/health")).length;
        // the menu's one probe, then the panel's (every 4 s while on screen): never dozens
        if (probes > 6) problems.push(`menu → Bird local (not running): ${probes} probes, a loop`);
        if (apiCalls.some((u) => u.includes("/api/local/folders"))) problems.push("hosted chat alone: a call to the folders API");
      }
      await ctx.close();
    }

    // ---- B. Bird local running: connect, a turn through it, footprint, disconnect
    local = startLocal();
    await waitUp(`${LOCAL}/api/health`);
    for (const cfg of CONFIGS) {
      const { ctx, page, apiCalls } = await newPage(browser, cfg, { script: setStorage, arg: [prefs(), null] });
      await page.goto(HOSTED, { waitUntil: "networkidle" });
      await openModelSettings(page);
      await shot(page, `local-settings-${cfg.name}.png`, page.locator("#settings-model"));
      // no secret in this browser: Bird local answers, but only to its key; the hosted origin alone is nothing
      await pasteFlow(page, cfg, "fr");
      if (!(await page.locator("#btn-model.is-local").count())) {
        await ctx.close();
        continue;
      }
      if (!page.url().startsWith(HOSTED)) problems.push(`${cfg.name}: left the web page for ${page.url()}`);
      await openModelSettings(page);
      await page.waitForSelector('#local-panel [data-local="connected"]', { timeout: 10000 });
      await page.waitForFunction(() => /adubrou\/Bird-S-4B/.test(document.querySelector('[data-local="connected"]')?.textContent || ""));
      const chip = await page.locator("#model-name").textContent(); // the pill folds its label on a phone
      if (!/Bird local/.test(chip) || !(await page.locator("#btn-model.is-local").count()))
        problems.push(`${cfg.name}: header pill « ${chip} » without the local badge`);
      const known = await page.evaluate(() => localStorage.getItem("bird.localKnown"));
      if (known !== "1") problems.push(`${cfg.name}: Bird local not remembered for the next visits`);
      await noHScroll(page, cfg.name, "settings (connected)");
      await shot(page, `local-connected-${cfg.name}.png`, page.locator("#local-panel"));
      await foldersFlow(page, cfg, apiCalls);

      // a full turn, answered by the machine; the home screen says where the answers come from
      await backToChat(page);
      const saysLocal = (await page.locator("#local-strip.is-on").isVisible().catch(() => false)) ||
        (await page.locator(".starter-local.is-on").isVisible().catch(() => false));  // phone: the tile
      if (!saysLocal)
        problems.push(`${cfg.name}: the home screen does not say « Bird local · sur votre ordinateur »`);
      const before = apiCalls.length;
      await send(page, "Bonjour, tu tournes où ?");
      const answer = await page.locator(".turn-bird").last().innerText();
      if (!/votre machine/.test(answer)) problems.push(`${cfg.name}: answer not from Bird local: « ${answer.slice(0, 120)} »`);
      const turnCalls = apiCalls.slice(before);
      if (!turnCalls.some((u) => u.startsWith(`${LOCAL}/api/chat`))) problems.push(`${cfg.name}: no /api/chat to Bird local`);
      const leaked = turnCalls.filter((u) => u.startsWith(HOSTED) && !u.includes("/api/health"));
      if (leaked.length) problems.push(`${cfg.name}: the hosted server saw ${leaked.join(", ")}`);
      await noHScroll(page, cfg.name, "conversation");
      await shot(page, `local-conversation-${cfg.name}.png`);

      // the footprint says where the energy is
      await page.click("#btn-footprint");
      const note = page.locator('[data-local="footprint"]');
      await note.waitFor({ timeout: 5000 }).catch(() => {});
      if (!(await note.count()) || !/votre machine/.test(await note.innerText())) problems.push(`${cfg.name}: no local footprint note`);
      else await shot(page, `local-footprint-${cfg.name}.png`, note);

      // reload: still Bird local (sessionStorage), then disconnect returns to the hosted model
      await page.reload({ waitUntil: "networkidle" });
      if (!(await page.locator("#btn-model.is-local").count())) problems.push(`${cfg.name}: not local after reload`);
      await openModelSettings(page);
      await page.click('[data-act="local-off"]');
      await page.waitForTimeout(300);
      if (await page.locator("#btn-model.is-local").count()) problems.push(`${cfg.name}: still local after disconnect`);
      await ctx.close();
    }

    // the page served by Bird local itself, opened by the command with the code in the fragment
    {
      const cfg = CONFIGS[CONFIGS.length - 1] || { name: "desk", viewport: { width: 1280, height: 900 } };
      const { ctx, page, apiCalls } = await newPage(browser, cfg, { script: setStorage, arg: [prefs(), null] });
      await page.goto(`${LOCAL}/#pair=${SECRET}`, { waitUntil: "networkidle" });
      if (page.url().includes("pair=")) problems.push("local page: the code stays in the address bar");
      if (await page.locator("#local-pair[open]").count()) problems.push("local page: asks for the code it was given");
      await send(page, "Bonjour");
      const answer = await page.locator(".turn-bird").last().innerText();
      if (!/votre machine/.test(answer)) problems.push(`local page: answer « ${answer.slice(0, 80)} »`);
      if (apiCalls.some((u) => !u.startsWith(LOCAL))) problems.push("local page: a call left the machine");
      await shot(page, `local-app-${cfg.name}.png`);
      await ctx.close();
      // opened by hand, without the key: the dialog asks for the link once (its own origin is not a key: any program
      // can send it), then the page works
      for (const dcfg of CONFIGS) {
        for (const lang of ["fr", "en"]) {
          const b = await newPage(browser, dcfg, { script: setStorage, arg: [prefs({ lang }), null] });
          await b.page.goto(LOCAL, { waitUntil: "networkidle" });
          const dlg = b.page.locator("#local-pair[open]");
          if (!(await dlg.count())) {
            problems.push(`${dcfg.name}/${lang}: local page without the key: no dialog`);
            await b.ctx.close();
            continue;
          }
          await noHScroll(b.page, dcfg.name, `pair dialog ${lang}`);
          await shot(b.page, `local-pair-dialog-${lang}-${dcfg.name}.png`);
          await b.page.fill("#local-pair-code", "pas un lien");
          await b.page.press("#local-pair-code", "Enter");
          await b.page.waitForFunction(() => document.getElementById("local-pair-err")?.textContent.trim());
          await b.page.fill("#local-pair-code", `${LOCAL}/#pair=${SECRET}`);
          await b.page.press("#local-pair-code", "Enter");
          await b.page.waitForSelector("#local-pair", { state: "detached", timeout: 5000 }).catch(() => problems.push(`${dcfg.name}/${lang}: dialog stays after the right link`));
          if (dcfg === cfg && lang === "fr") {
            await send(b.page, "Bonjour après le lien");
            const own = await b.page.locator(".turn-bird").last().innerText();
            if (!/votre machine/.test(own)) problems.push(`local page after the link: answer « ${own.slice(0, 80)} »`);
            await shot(b.page, `local-app-paired-${dcfg.name}.png`);
          }
          await b.ctx.close();
        }
      }
    }

    // ---- B1c. a browser that already used Bird local, back on the hosted model: the page offers it, one click
    {
      const cfg = CONFIGS[0];
      const { ctx, page } = await newPage(browser, cfg, { script: setStorage, arg: [prefs(), SECRET] });
      await page.goto(HOSTED, { waitUntil: "networkidle" });
      await page.evaluate(() => localStorage.setItem("bird.localKnown", "1"));
      await page.reload({ waitUntil: "networkidle" });
      const offer = page.locator(".toast .toast-action");
      try {
        await offer.waitFor({ timeout: 8000 });
        await shot(page, `local-offer-${cfg.name}.png`);
        await offer.click();
        await page.waitForSelector("#btn-model.is-local", { timeout: 10000 });
      } catch {
        problems.push("offer: no « Bird tourne sur votre ordinateur » with one click to use it");
      }
      await ctx.close();
      // a first-time visitor: no look at the local network (no permission prompt for people without Bird local)
      const first = await newPage(browser, cfg, { script: setStorage, arg: [prefs(), null] });
      await first.page.goto(HOSTED, { waitUntil: "networkidle" });
      await first.page.waitForTimeout(1500);
      if (first.apiCalls.some((u) => u.startsWith(LOCAL))) problems.push("first visit: the page probed the local network");
      if (first.apiCalls.some((u) => u.includes("/api/local/folders"))) problems.push("first visit: a call to the folders API");
      if (await first.page.locator("#local-folders .lf-chip").count()) problems.push("first visit: a folders chip on the hosted chat");
      if (!(await first.page.locator("#local-strip:not([hidden])").count())) problems.push("first visit: no « Bird peut aussi tourner sur votre ordinateur »");
      await shot(first.page, `local-strip-${cfg.name}.png`);
      await first.ctx.close();
    }

    // ---- B1b. the link the installer opens (#bird-local=PORT:SECRET): connected at once, nothing typed, and the
    // key kept for the next visits
    for (const cfg of CONFIGS) {
      const { ctx, page, apiCalls } = await newPage(browser, cfg, { script: setStorage, arg: [prefs(), null] });
      await page.goto(LINK, { waitUntil: "networkidle" });
      if (page.url().includes("bird-local=") || page.url().includes(SECRET)) problems.push(`${cfg.name}: hosted link: the key stays in the address bar`);
      try {
        await page.waitForSelector("#btn-model.is-local", { timeout: 10000 });
      } catch {
        problems.push(`${cfg.name}: the installer's link did not connect in one click`);
        await shot(page, `FAIL-local-link-${cfg.name}.png`);
      }
      if (await page.locator("#local-code").isVisible().catch(() => false)) problems.push(`${cfg.name}: the link asked for something`);
      await send(page, "Bonjour par le lien");
      const t = await page.locator(".turn-bird").last().innerText();
      if (!/votre machine/.test(t)) problems.push(`${cfg.name}: hosted link: answer « ${t.slice(0, 80)} »`);
      if (!apiCalls.some((u) => u.startsWith(LOCAL) && u.includes("/api/chat"))) problems.push(`${cfg.name}: hosted link: the turn did not go to the machine`);
      if (apiCalls.some((u) => u.includes(SECRET))) problems.push(`${cfg.name}: the key went into a URL`);
      if (cfg === CONFIGS[0]) await shot(page, `local-link-${cfg.name}.png`);
      // a new tab of the same browser: still connected (the key kept on this device)
      await page.evaluate(() => localStorage.setItem("e2e.keep", "1"));
      const again = await ctx.newPage();
      await again.goto(HOSTED, { waitUntil: "networkidle" });
      await send(again, "Bonjour, nouvel onglet");
      const t2 = await again.locator(".turn-bird").last().innerText();
      if (!/votre machine/.test(t2)) problems.push(`${cfg.name}: new tab after the link: « ${t2.slice(0, 80)} »`);
      await ctx.close();
    }

    // ---- B1c. a crafted link (#bird-local=8765:OTHER, from a mail or a page) never replaces the key that works:
    // the page stays connected to the machine with the key it kept, and that key stays on this device
    {
      const cfg = CONFIGS[0];
      const WRONG = "ZZZZZZZZZZZZZZZZZZZZZZZZZZZ";
      const { ctx, page } = await newPage(browser, cfg, { script: setStorage, arg: [prefs({ mode: "local" }), SECRET] });
      await page.goto(`${HOSTED}/#bird-local=8765:${WRONG}`, { waitUntil: "networkidle" });
      await page.waitForTimeout(1500);
      const kept = await page.evaluate(() => localStorage.getItem("bird.localPair"));
      if (kept !== SECRET) problems.push(`crafted link: the working key was replaced (${kept})`);
      await page.goto(HOSTED, { waitUntil: "networkidle" });
      try {
        await page.waitForSelector("#btn-model.is-local", { timeout: 10000 });
        await send(page, "Bonjour après un lien piégé");
        const t = await page.locator(".turn-bird").last().innerText();
        if (!/votre machine/.test(t)) problems.push(`crafted link: answer « ${t.slice(0, 80)} »`);
      } catch {
        problems.push("crafted link: no longer connected to the machine");
      }
      await ctx.close();
    }

    // ---- B1d. the paste card in English (FR is checked in B): same flow, same looks
    for (const cfg of CONFIGS) {
      const { ctx, page } = await newPage(browser, cfg, { script: setStorage, arg: [prefs({ lang: "en" }), null] });
      await page.goto(HOSTED, { waitUntil: "networkidle" });
      await openModelSettings(page);
      await pasteFlow(page, cfg, "en");
      await ctx.close();
    }

    // ---- B2. a new tab in Bird local mode, no key stored: still the machine, which asks for its key; never the
    // hosted server, never an answer
    for (const cfg of CONFIGS) {
      const { ctx, page, apiCalls } = await newPage(browser, cfg, { script: setStorage, arg: [prefs({ mode: "local" }), null] });
      await page.goto(HOSTED, { waitUntil: "networkidle" });
      await send(page, "Bonjour, sans clé");
      const leaked = apiCalls.filter((u) => u.startsWith(HOSTED) && !u.includes("/api/health"));
      if (leaked.length) problems.push(`${cfg.name}: no key, the hosted server saw ${leaked.join(", ")}`);
      if (!apiCalls.some((u) => u.startsWith(`${LOCAL}/api/chat`))) problems.push(`${cfg.name}: no key, the turn did not go to the machine`);
      const text = await page.locator(".turn-bird").last().innerText();
      if (/votre machine : vos messages/.test(text) || !/lien/.test(text)) problems.push(`${cfg.name}: no key, turn says « ${text.slice(0, 160)} »`);
      if (cfg === CONFIGS[0] || cfg === CONFIGS[3]) await shot(page, `local-nokey-turn-${cfg.name}.png`, page.locator(".turn-bird").last());
      await ctx.close();
    }

    // ---- B3. the model server (vLLM) stopped while Bird local runs: the vllm command, never a hosted sentence
    stop(fake);
    await waitDown("http://127.0.0.1:8399/v1/models");
    for (const cfg of CONFIGS) {
      const { ctx, page } = await newPage(browser, cfg, { script: setStorage, arg: [prefs({ mode: "local" }), SECRET] });
      await page.goto(HOSTED, { waitUntil: "networkidle" });
      await send(page, "Bonjour");
      const card = page.locator('.turn-bird [data-local="model-down"]').last();
      if (!(await card.count())) {
        problems.push(`${cfg.name}: no « le modèle ne répond pas » card`);
        await shot(page, `FAIL-local-model-down-${cfg.name}.png`);
      } else {
        const text = await card.innerText();
        if (!/vllm serve adubrou\/Bird-S-4B/.test(text) || /Vérifiez l'adresse|HTTP \d/.test(text))
          problems.push(`${cfg.name}: model-down card « ${text.slice(0, 160)} »`);
        await noHScroll(page, cfg.name, "model-down card");
        await shot(page, `local-model-down-${cfg.name}.png`, card);
      }
      await ctx.close();
    }

    // ---- C. Bird local stopped mid-conversation: the card in the turn, never a raw error
    stop(local);
    await waitDown(`${LOCAL}/api/health`);
    for (const cfg of CONFIGS) {
      const { ctx, page } = await newPage(browser, cfg, { script: setStorage, arg: [prefs({ mode: "local" }), SECRET] });
      await page.goto(HOSTED, { waitUntil: "networkidle" });
      if (!(await page.locator("#btn-model.is-local").count())) problems.push(`${cfg.name}: remembered pairing not local`);
      await send(page, "Bonjour");
      const card = page.locator('.turn-bird [data-local="down"]').last();
      if (!(await card.count())) {
        problems.push(`${cfg.name}: no « ne répond pas » card in the turn`);
        await shot(page, `FAIL-local-turn-${cfg.name}.png`);
      } else {
        const text = await card.innerText();
        if (/TypeError|Failed to fetch|HTTP \d/.test(text)) problems.push(`${cfg.name}: raw error in the turn card`);
        if (!(await card.locator('[data-act="local-retry"]').count())) problems.push(`${cfg.name}: no « Réessayer »`);
        await noHScroll(page, cfg.name, "turn card");
        await shot(page, `local-turn-down-${cfg.name}.png`, card);
      }
      await ctx.close();
    }
  } catch (e) {
    problems.push(`crash: ${e.stack || e}`);
  } finally {
    await browser.close();
    for (const p of procs) stop(p);
  }
  if (problems.length) {
    for (const p of procs) if (p.log.trim()) console.error(`--- ${p.name}\n${p.log.slice(-2000)}`);
    console.error(problems.join("\n"));
    process.exit(1);
  }
  console.log(`bird_local e2e: OK (${CONFIGS.length} configs), shots in ${OUT}`);
})();
