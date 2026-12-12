// « Mon ordinateur · bêta » end to end, on the page Bird local serves itself (http://127.0.0.1:8766/): the real
// scripts/bird_local.py, its real native-window code (birds/web/local_dialogs.py) running a stand-in for zenity
// (tests/fixtures/fake_dialogs/zenity) that answers what this test wrote. Run as an ordinary account (when the test
// runs as root, Bird local is started as uid 1000: Bird grants nothing to root), with a home of its own in /tmp.
//   node tests/e2e/local_folders.spec.js            (ports 8398 and 8766; screenshots in shots/folders/)
//   SHOTS=/tmp/shots ONLY=fr-light node tests/e2e/local_folders.spec.js
// Checks: the welcoming empty state (one sentence, « Choisir un dossier… », the shortcuts of this machine); a system
// folder chosen in the window is refused in plain words; a chosen folder is listed (short path, number of files);
// a shortcut asks the native question first (« Non » changes nothing, « Autoriser » adds it); « 2 dossiers » above
// the message box; « Retirer » then « Annuler »; the typed path behind « Saisir un chemin »; no real path of the home
// in the page; no CSP or script error, no third party, no horizontal scroll. Screenshots FR/EN, light/dark, 360 px
// and 1280 px (deviceScaleFactor 1) of: empty, error, after a choice, two folders. Look at them.
const { chromium } = require("playwright");
const { backToChat, navTo, settingsSection } = require("./nav-ui"); // the arrow, or the browser's Back on a desk with the sidebar open
const { spawn, execFileSync } = require("child_process");
const path = require("path");
const fs = require("fs");
const os = require("os");
const http = require("http");

const ROOT = path.resolve(__dirname, "..", "..");
const PY = process.env.PYTHON || path.join(ROOT, ".venv", "bin", "python");
const OUT = process.env.SHOTS || path.join(ROOT, "shots", "folders");
const ONLY = process.env.ONLY || "";
const LOCAL = "http://127.0.0.1:8766";
fs.mkdirSync(OUT, { recursive: true });

// a person of their own: a home in /tmp (never inside Bird's own folder), Documents, Bureau, Téléchargements, a folder
const WORK = fs.mkdtempSync(path.join(os.tmpdir(), "bird-folders-e2e-"));
const HOME = path.join(WORK, "camille");
const CHOSEN = path.join(HOME, "Rapports 2026");
for (const d of [
  "Documents/Factures",
  "Desktop",
  "Downloads",
  "Rapports 2026/Annexes",
])
  fs.mkdirSync(path.join(HOME, d), { recursive: true });
for (let i = 0; i < 12; i++)
  fs.writeFileSync(path.join(CHOSEN, `rapport-${i}.docx`), "x");
fs.writeFileSync(path.join(CHOSEN, "Annexes", "budget.xlsx"), "x");
for (let i = 0; i < 5; i++)
  fs.writeFileSync(path.join(HOME, "Documents", `note-${i}.txt`), "x");
// Bird local's pairing secret, where it keeps it (0600): every call carries it, the page opens with it (#pair=)
const SECRET = "K7QMW4XD23456789ABCDEFGHJKM";
const CFG = path.join(HOME, ".config", "bird");
fs.mkdirSync(CFG, { recursive: true, mode: 0o700 });
fs.chmodSync(path.join(HOME, ".config"), 0o700);
fs.chmodSync(CFG, 0o700);
fs.writeFileSync(path.join(CFG, "local.json"), JSON.stringify({ secret: SECRET }), { mode: 0o600 });
fs.chmodSync(path.join(CFG, "local.json"), 0o600);
const DIALOG = path.join(HOME, ".e2e-dialog");
const AS_ROOT = process.getuid && process.getuid() === 0;
if (AS_ROOT) execFileSync("chown", ["-R", "1000:1000", WORK]);
const answer = (choice, yes) =>
  fs.writeFileSync(DIALOG, `${choice}\n${yes ? "yes" : "no"}\n`, {
    mode: 0o644,
  });
const dialogLog = () =>
  fs.existsSync(DIALOG + ".log")
    ? fs.readFileSync(DIALOG + ".log", "utf8")
    : "";
answer("cancel", false);

const CONFIGS = [];
for (const lang of ["fr", "en"])
  for (const scheme of ["light", "dark"])
    for (const w of [360, 1280])
      CONFIGS.push({
        name: `${lang}-${scheme}-${w}`,
        lang,
        viewport: { width: w, height: w === 360 ? 780 : 900 },
        deviceScaleFactor: 1,
        colorScheme: scheme,
        ...(w === 360 ? { isMobile: true, hasTouch: true } : {}),
      });
const RUN = CONFIGS.filter((c) => !ONLY || c.name.includes(ONLY));

const procs = [];
function start(cmd, args, name, env = {}) {
  const full = { ...process.env, ...env };
  for (const k of Object.keys(full)) if (full[k] === null) delete full[k];
  const p = spawn(cmd, args, {
    cwd: ROOT,
    env: full,
    stdio: ["ignore", "pipe", "pipe"],
  });
  p.log = "";
  p.stdout.on("data", (d) => (p.log += d));
  p.stderr.on("data", (d) => (p.log += d));
  p.name = name;
  procs.push(p);
  return p;
}
async function waitUp(url, ms = 30000) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    const ok = await new Promise((res) => {
      http
        .get(url, (r) => (r.resume(), res(r.statusCode < 500)))
        .on("error", () => res(false));
    });
    if (ok) return;
    await new Promise((r) => setTimeout(r, 300));
  }
  throw new Error(`not up: ${url}`);
}
// the list kept by Bird local, emptied between two configurations (the page served here: its own origin)
async function api(method, sub = "", body = null) {
  hits.api.push(Date.now());
  const r = await fetch(`${LOCAL}/api/local/folders${sub}`, {
    method,
    headers: {
      Origin: LOCAL,
      "Sec-Fetch-Site": "same-origin",
      "X-Bird-Pair": SECRET,
      "Content-Type": "application/json",
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  return r.json();
}
async function reset() {
  const got = await api("GET");
  for (const f of got.folders || []) await api("DELETE", "", { id: f.id });
}

// Bird local allows 240 page requests and 240 API requests a minute (a sliding window, birds/web/local.py): the
// test waits before a fresh page when the window is too full for one more load (never a limit loosened for it)
const hits = { page: [], api: [] };
let perLoad = 0;
async function roomForALoad() {
  const need = Math.max(perLoad, 60) + 40;
  for (;;) {
    const now = Date.now();
    for (const k of Object.keys(hits)) hits[k] = hits[k].filter((t) => now - t < 61000);
    // A cold load plus the margin can exceed one window. Once it is empty, waiting
    // cannot free any more room and Math.min(...[]) would schedule an infinite retry.
    if (!hits.page.length && !hits.api.length) return;
    if (hits.page.length + need < 240 && hits.api.length + 60 < 240) return;
    const oldest = Math.min(...[...hits.page, ...hits.api]);
    await new Promise((r) => setTimeout(r, Math.max(500, oldest + 61000 - now)));
  }
}
const problems = [];
function watch(page, name) {
  page.on("request", (r) => {
    const u = r.url();
    if (u.startsWith(LOCAL)) hits[/\/api\//.test(u) && !/\/api\/(img|map|icon)/.test(u) ? "api" : "page"].push(Date.now());
    if (
      !u.startsWith(LOCAL) &&
      !u.startsWith("data:") &&
      !u.startsWith("blob:")
    )
      problems.push(`${name}: third-party request ${u}`);
  });
  page.on("console", (m) => {
    const text = m.text();
    // a refusal of Bird local (400) is a sentence in the panel; the browser still logs the status
    if (/status of 40[09]/.test(text)) return;
    if (m.type() === "error" || /Content Security Policy|Refused/.test(text))
      problems.push(`${name}: console ${m.type()}: ${text}`);
  });
  page.on("pageerror", (e) => problems.push(`${name}: pageerror ${e.message}`));
}
async function noHScroll(page, name, where) {
  const over = await page.evaluate(
    () =>
      document.documentElement.scrollWidth -
      document.documentElement.clientWidth,
  );
  if (over > 1)
    problems.push(`${name}: horizontal scroll ${over}px on ${where}`);
}
const setStorage = (p) => {
  if (sessionStorage.getItem("e2e.init")) return;
  sessionStorage.setItem("e2e.init", "1");
  localStorage.setItem("bird.prefs", p);
};
async function openSettings(page) {
  if (await page.locator("#btn-model").isVisible()) {
    await page.click("#btn-model");
    await page.click("#model-menu .mm-more");
  } else {
    await page.click("#btn-menu");
    await navTo(page, "#nav-settings");
  }
  await page.waitForSelector("#settings-computer [data-act='folder-pick']", { state: "attached", timeout: 15000 });
  await settingsSection(page, "#settings-computer"); // a phone: the section's own page (UI/UX batch B)
  await page.waitForSelector("#settings-computer [data-act='folder-pick']", {
    timeout: 15000,
  });
}
async function shot(page, file, panel) {
  await page.evaluate(() =>
    document.getElementById("toasts")?.replaceChildren(),
  ); // a toast over the panel: not in the picture
  await panel.scrollIntoViewIfNeeded();
  await page.mouse.move(1, 1); // no hover left on a line of the list
  await page.waitForTimeout(250);
  await panel.screenshot({
    path: path.join(OUT, file),
    animations: "disabled",
  });
}
const L = (cfg, fr, en) => (cfg.lang === "en" ? en : fr);

(async () => {
  start(
    PY,
    ["tests/fixtures/fake_vllm.py", "--port", "8398", "--structured"],
    "fake_vllm",
  );
  await waitUp("http://127.0.0.1:8398/v1/models");
  const localArgs = [
    "scripts/bird_local.py",
    "--vllm-url",
    "http://127.0.0.1:8398/v1",
    "--no-browser",
    "--port",
    "8766",
  ];
  const env = {
    HOME,
    XDG_CONFIG_HOME: path.join(HOME, ".config"),
    BIRD_HOME: path.join(HOME, ".bird"),
    DISPLAY: ":99", // a desktop to show the windows on (the stand-in for zenity draws nothing)
    PATH: `${path.join(ROOT, "tests", "fixtures", "fake_dialogs")}:${process.env.PATH}`,
    BIRD_E2E_DIALOG: DIALOG,
    // root's certificate bundles are not readable by the account Bird local runs as (it calls only 127.0.0.1)
    ...(AS_ROOT
      ? { SSL_CERT_FILE: null, REQUESTS_CA_BUNDLE: null, CURL_CA_BUNDLE: null }
      : {}),
  };
  const local = AS_ROOT
    ? start(
        "setpriv",
        ["--reuid=1000", "--regid=1000", "--init-groups", PY, ...localArgs],
        "bird_local",
        env,
      )
    : start(PY, localArgs, "bird_local", env);
  const browser = await chromium.launch();
  try {
    await waitUp(`${LOCAL}/api/health`);
    for (const cfg of RUN) {
      await reset();
      answer("cancel", false);
      const { name, lang, ...opts } = cfg;
      const ctx = await browser.newContext({
        ...opts,
        locale: lang === "en" ? "en-GB" : "fr-FR",
        timezoneId: "Europe/Paris",
      });
      await ctx.addInitScript(
        setStorage,
        JSON.stringify({
          lang,
          theme: "system",
          welcomed: true,
          thinking: true,
          thinkingV: 2,
        }),
      );
      const page = await ctx.newPage();
      watch(page, name);
      await roomForALoad();
      const startHits = hits.page.length;
      await page.goto(`${LOCAL}/#pair=${SECRET}`, { waitUntil: "networkidle" });
      perLoad = Math.max(perLoad, hits.page.length - startHits);
      try {
        await openSettings(page);
      } catch {
        problems.push(
          `${name}: no « Mon ordinateur » panel with « Choisir un dossier… »`,
        );
        await page.screenshot({ path: path.join(OUT, `FAIL-${name}.png`) });
        await ctx.close();
        continue;
      }
      const panel = page.locator("#settings-computer");

      // 1. empty: one sentence, the button, the shortcuts of this machine, one line on safety
      const text = await panel.innerText();
      // the secure mode is in preparation and Bird reads no file yet: the title and the sentence say so, no promise
      if (
        !L(
          cfg,
          /Mode sécurisé\s*en préparation[\s\S]*aujourd['’]hui, Bird ne lit aucun fichier/i,
          /Secure mode\s*in preparation[\s\S]*today, Bird reads no file/i,
        ).test(text)
      )
        problems.push(`${name}: empty state title or sentence « ${text.slice(0, 200)} »`);
      if (/Mon ordinateur|My computer|bêta|beta|cherche et lise|search and read/i.test(text))
        problems.push(`${name}: an old promise in the empty state`);
      if (
        /Indiquez le chemin|Enter the path|Chemin du dossier|Folder path/.test(
          text,
        )
      )
        problems.push(`${name}: a path to type in the empty state`);
      const chips = (
        await panel.locator('[data-act="folder-shortcut"]').allInnerTexts()
      ).map((s) => s.trim());
      const want = L(
        cfg,
        ["Documents", "Bureau", "Téléchargements"],
        ["Documents", "Desktop", "Downloads"],
      );
      if (chips.join("|") !== want.join("|"))
        problems.push(`${name}: shortcuts « ${chips.join(", ")} »`);
      if (text.includes(HOME))
        problems.push(`${name}: the real home path in the page`);
      const pickH = await panel
        .locator('[data-act="folder-pick"]')
        .evaluate((b) => b.getBoundingClientRect().height);
      if (pickH < 44)
        problems.push(`${name}: « Choisir un dossier… » is ${pickH}px tall`);
      await noHScroll(page, name, "empty");
      await shot(page, `empty-${name}.png`, panel);

      // 2. a system folder chosen in the window: refused, in plain words, nothing added
      answer("/etc", false);
      await panel.locator('[data-act="folder-pick"]').click();
      await panel
        .locator(".lf-note.is-error")
        .waitFor({ timeout: 10000 })
        .catch(() => {});
      const why = await panel
        .locator(".lf-note")
        .innerText()
        .catch(() => "");
      if (!L(cfg, /réglages du système/, /system settings/).test(why))
        problems.push(`${name}: refusal of /etc says « ${why} »`);
      if (/\/etc/.test(why)) problems.push(`${name}: the refusal shows a path`);
      if (await panel.locator(".lf-item").count())
        problems.push(`${name}: /etc listed`);
      await noHScroll(page, name, "error");
      await shot(page, `error-${name}.png`, panel);

      // 3. a folder chosen in the system's window: listed with its short path and its number of files
      answer(CHOSEN, false);
      await panel.locator('[data-act="folder-pick"]').click();
      const item = panel.locator(".lf-item", { hasText: "Rapports 2026" });
      try {
        await item.waitFor({ timeout: 10000 });
      } catch {
        problems.push(`${name}: the chosen folder is not listed`);
        await ctx.close();
        continue;
      }
      const line = await item.innerText();
      if (!/~\/Rapports 2026/.test(line))
        problems.push(`${name}: short path in « ${line} »`);
      if (!L(cfg, /13 fichiers/, /13 files/).test(line))
        problems.push(`${name}: number of files in « ${line} »`);
      if ((await panel.innerText()).includes(HOME))
        problems.push(`${name}: the real home path in the list`);
      const soon = await panel
        .locator('[data-local="folders-soon"]')
        .innerText()
        .catch(() => "");
      if (
        !L(
          cfg,
          /^Bientôt\s:\sBird cherchera dans ces dossiers\. Aujourd['’]hui, Bird ne lit encore aucun fichier\.$/,
          /^Soon: Bird will search these folders\. Today, Bird reads no file yet\.$/,
        ).test(soon.trim())
      )
        problems.push(`${name}: no « Bientôt » line next to the list « ${soon} »`);
      await page.waitForTimeout(1700); // the new line's highlight fades
      await noHScroll(page, name, "after a choice");
      await shot(page, `chosen-${name}.png`, panel);

      // 4. a shortcut asks the native question: « Non » changes nothing, « Autoriser » adds it
      const before = dialogLog()
        .split("\n")
        .filter((x) => x === "question").length;
      answer("cancel", false);
      await panel
        .locator('[data-act="folder-shortcut"][data-key="documents"]')
        .click();
      await page
        .waitForFunction(
          () =>
            /rien n'a changé|nothing changed/.test(
              document.querySelector("#lf-note")?.textContent || "",
            ),
          null,
          { timeout: 10000 },
        )
        .catch(() => problems.push(`${name}: « Non » not said`));
      if ((await panel.locator(".lf-item").count()) !== 1)
        problems.push(`${name}: a shortcut added without « Autoriser »`);
      answer("cancel", true);
      await panel
        .locator('[data-act="folder-shortcut"][data-key="documents"]')
        .click();
      await panel
        .locator(".lf-item", { hasText: "Documents" })
        .waitFor({ timeout: 10000 })
        .catch(() =>
          problems.push(`${name}: Documents not added after « Autoriser »`),
        );
      const asked =
        dialogLog()
          .split("\n")
          .filter((x) => x === "question").length - before;
      if (asked !== 2)
        problems.push(
          `${name}: ${asked} native questions for two clicks on a shortcut`,
        );
      if (
        await panel
          .locator('[data-act="folder-shortcut"][data-key="documents"]')
          .count()
      )
        problems.push(`${name}: Documents still offered`);
      await page.waitForTimeout(1700);
      await noHScroll(page, name, "two folders");
      await shot(page, `two-${name}.png`, panel);

      if (name === "fr-light-1280" || name === "en-dark-360") {
        // 5. « 2 dossiers » above the message box
        await backToChat(page);
        const chip = page.locator("#local-folders .lf-chip");
        try {
          await chip.waitFor({ timeout: 5000 });
          const c = (await chip.innerText()).trim();
          // nothing promised: no file search yet, « Bientôt » next to the count
          const want = L(
            cfg,
            /^2\sdossiers\s*Bientôt\s:\sBird cherchera dans ces dossiers$/,
            /^2\sfolders\s*Soon: Bird will search these folders$/,
          );
          if (!want.test(c)) problems.push(`${name}: chip « ${c} »`);
          const box = await chip.boundingBox();
          if (box && box.x + box.width > cfg.viewport.width)
            problems.push(`${name}: the chip overflows`);
          await page.screenshot({ path: path.join(OUT, `chip-${name}.png`) });
          await chip.click();
          await page.waitForSelector("#settings-computer .lf-item");
        } catch {
          problems.push(`${name}: no « 2 dossiers » chip`);
          await openSettings(page);
        }
        // 6. « Retirer » then « Annuler »: still there; « Retirer » and wait: gone from Bird local
        const rm = panel
          .locator(".lf-item", { hasText: "Documents" })
          .locator('[data-act="folder-remove"]');
        await rm.focus();
        await page.waitForTimeout(250);
        if ((await rm.evaluate((b) => getComputedStyle(b).opacity)) !== "1")
          problems.push(`${name}: « Retirer » not shown on focus`);
        await rm.click();
        if ((await panel.locator(".lf-item").count()) !== 1)
          problems.push(`${name}: « Retirer » did not take the line away`);
        const undo = page.locator(".toast .toast-action");
        await undo.click();
        await page.waitForTimeout(300);
        if ((await panel.locator(".lf-item").count()) !== 2)
          problems.push(`${name}: « Annuler » did not bring it back`);
        await panel
          .locator(".lf-item", { hasText: "Documents" })
          .locator('[data-act="folder-remove"]')
          .click();
        await page.waitForTimeout(5800);
        const left = (await api("GET")).folders.map((f) => f.name);
        if (left.join("|") !== "Rapports 2026")
          problems.push(
            `${name}: after « Retirer », Bird local keeps ${left.join(", ")}`,
          );
        // 7. a typed path, behind « Saisir un chemin »: the same native question
        await panel.locator('[data-act="folder-manual"]').click();
        await panel.locator("#lf-path").fill(path.join(HOME, "Downloads"));
        answer("cancel", true);
        await panel.locator('[data-act="folder-add"]').click();
        await panel
          .locator(".lf-item", { hasText: "Downloads" })
          .waitFor({ timeout: 10000 })
          .catch(() => problems.push(`${name}: typed path not added`));
        await panel.locator('[data-act="folder-manual"]').click();
        await panel.locator("#lf-path").fill("/etc");
        await panel.locator('[data-act="folder-add"]').click();
        await panel
          .locator("#lf-path-err")
          .waitFor({ timeout: 10000 })
          .catch(() => {});
        if (
          !/réglages du système|system settings/.test(
            await panel
              .locator("#lf-path-err")
              .innerText()
              .catch(() => ""),
          )
        )
          problems.push(`${name}: typed /etc not refused inline`);
        if (
          (await panel.locator("#lf-path").getAttribute("aria-invalid")) !==
          "true"
        )
          problems.push(`${name}: typed /etc not marked invalid`);
        await shot(page, `typed-error-${name}.png`, panel);
        // « En savoir plus »: four short lines, folded by default
        await panel.locator('[data-act="folder-more"]').click();
        if ((await panel.locator("#lf-more li").count()) !== 4)
          problems.push(`${name}: « En savoir plus »`);
        await shot(page, `more-${name}.png`, panel);
      }
      await ctx.close();
    }
  } finally {
    await browser.close();
    for (const p of procs) if (p.exitCode === null) p.kill("SIGTERM");
    await new Promise((r) => setTimeout(r, 300));
    for (const p of procs) if (p.exitCode === null) p.kill("SIGKILL");
    fs.rmSync(WORK, { recursive: true, force: true });
  }
  if (problems.length) {
    console.log(problems.join("\n"));
    const lp = procs.find((p) => p.name === "bird_local");
    if (lp) console.log("--- bird_local log ---\n" + lp.log.slice(-3000));
    process.exit(1);
  }
  console.log(
    `local folders e2e ok (${RUN.length} configurations), screenshots in ${OUT}`,
  );
})().catch((e) => {
  console.error(e);
  for (const p of procs) console.error(`--- ${p.name} ---\n${p.log.slice(-2000)}`);
  for (const p of procs) if (p.exitCode === null) p.kill("SIGKILL");
  process.exit(1);
});
