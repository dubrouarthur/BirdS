// Bird local's Mode Réflexion fitted to the model server (birds/harness/capacity.py), end to end: a fake vLLM that
// says « max_model_len 8192 » (the installer's FP8 mode), scripts/bird_local.py in front of it, the hosted page in
// Bird local mode with « Chouette » chosen earlier.
//   node tests/e2e/local_reflexion.spec.js        (ports 8398, 8765, 9418; starts and stops its servers)
//   SHOTS=/tmp/shots ONLY=desk-light node tests/e2e/local_reflexion.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks: /api/health of Bird local says context 8192 and levels Colibri, Hirondelle; the pill falls back to « Auto »
// with one quiet line; the slider stops at Hirondelle and explains « Indisponible sur ce modèle local :
// contexte 8 k » in an accessible note; a turn sends « auto » to the machine; back on the hosted model the
// person's own Chouette comes back. FR and EN, light and dark, 360 px and 1280 px; no CSP error, no third party,
// no horizontal scroll. Screenshots (look at them).
const { chromium } = require("playwright");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const http = require("http");

const ROOT = path.resolve(__dirname, "..", "..");
const PY = process.env.PYTHON || path.join(ROOT, ".venv", "bin", "python");
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
const HOSTED_PORT = process.env.HOSTED_PORT || "9418";
const HOSTED = `http://127.0.0.1:${HOSTED_PORT}`;
const LOCAL = "http://127.0.0.1:8765";
// Bird local's pairing secret, where it keeps it (0600): required on every call, never on its command line
const CODE = "K7QMW4XD23456789ABCDEFGHJKM";
fs.mkdirSync(OUT, { recursive: true });
const HOME = path.join(OUT, ".home-lref");
fs.mkdirSync(HOME, { recursive: true });
const CFG = path.join(HOME, ".cfg", "bird");
fs.mkdirSync(CFG, { recursive: true, mode: 0o700 });
fs.chmodSync(path.join(HOME, ".cfg"), 0o700);
fs.chmodSync(CFG, 0o700);
fs.writeFileSync(path.join(CFG, "local.json"), JSON.stringify({ secret: CODE }), { mode: 0o600 });
fs.chmodSync(path.join(CFG, "local.json"), 0o600);

const CONFIGS = [
  {
    name: "m360-light",
    lang: "fr",
    viewport: { width: 360, height: 780 },
    deviceScaleFactor: 2,
    colorScheme: "light",
    isMobile: true,
    hasTouch: true,
  },
  {
    name: "m360-dark-en",
    lang: "en",
    viewport: { width: 360, height: 780 },
    deviceScaleFactor: 2,
    colorScheme: "dark",
    isMobile: true,
    hasTouch: true,
  },
  {
    name: "desk-light-en",
    lang: "en",
    viewport: { width: 1280, height: 900 },
    colorScheme: "light",
  },
  {
    name: "desk-dark",
    lang: "fr",
    viewport: { width: 1280, height: 900 },
    colorScheme: "dark",
  },
].filter((c) => !ONLY || c.name.includes(ONLY));

const procs = [];
function start(args, name) {
  const env = {
    ...process.env,
    XDG_CONFIG_HOME: path.join(HOME, ".cfg"),
    BIRD_HOME: path.join(HOME, ".bird"),
    HOME,
  };
  const p = spawn(PY, args, {
    cwd: ROOT,
    env,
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
    const ok = await new Promise((res) =>
      http
        .get(url, (r) => (r.resume(), res(r.statusCode < 500)))
        .on("error", () => res(false)),
    );
    if (ok) return;
    await new Promise((r) => setTimeout(r, 300));
  }
  throw new Error(`not up: ${url}`);
}
const getJson = (url, headers = {}) =>
  new Promise((res, rej) =>
    http
      .get(url, { headers }, (r) => {
        let b = "";
        r.on("data", (d) => (b += d));
        r.on("end", () => res(JSON.parse(b)));
      })
      .on("error", rej),
  );

const problems = [];
function watch(page, name, chats) {
  page.on("request", (r) => {
    const u = r.url();
    if (
      !/^http:\/\/(127\.0\.0\.1|localhost):/.test(u) &&
      !u.startsWith("data:") &&
      !u.startsWith("blob:")
    )
      problems.push(`${name}: third-party request ${u}`);
    if (u.endsWith("/api/chat"))
      chats.push({ url: u, body: JSON.parse(r.postData() || "{}") });
  });
  page.on("console", (m) => {
    const text = m.text();
    if (
      /ERR_CONNECTION_REFUSED|Failed to load resource|Failed to fetch/.test(
        text,
      )
    )
      return;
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
const init = ([prefs, choice]) => {
  if (sessionStorage.getItem("e2e.init")) return;
  sessionStorage.setItem("e2e.init", "1");
  localStorage.setItem("bird.prefs", prefs);
  localStorage.setItem("bird.reflexion", choice);
};
const prefs = (lang, extra = {}) =>
  JSON.stringify({
    lang,
    theme: "system",
    welcomed: true,
    thinking: true,
    thinkingV: 2,
    ...extra,
  });

// a phone's empty one-row composer shows the reasoning pill with the first words only (first-screen.css, 3f96df9):
// type a draft first, as a person picks the bird for the message they are writing
async function showPill(page) {
  if (await page.locator("#rf-button").isVisible()) return;
  await page.fill("#composer-input", "Bonjour");
  await page.locator("#rf-button").waitFor({ state: "visible", timeout: 5000 });
}

(async () => {
  start(
    [
      "tests/fixtures/fake_vllm.py",
      "--port",
      "8398",
      "--structured",
      "--max-model-len",
      "8192",
    ],
    "fake_vllm",
  );
  start(["scripts/serve.py", "--demo", "--port", HOSTED_PORT], "hosted");
  await waitUp("http://127.0.0.1:8398/v1/models");
  await waitUp(`${HOSTED}/api/health`);
  start(["scripts/bird_local.py", "--vllm-url", "http://127.0.0.1:8398/v1", "--no-browser",
    "--allow-origin", HOSTED, "--port", "8765", "--lang", "fr"], "bird_local"); // prettier-ignore
  await waitUp(`${LOCAL}/api/health`);
  const browser = await chromium.launch();
  try {
    // the server says what it measured (paired: the page served here, or the code)
    const h = await getJson(`${LOCAL}/api/health`, {
      "X-Bird-Pair": CODE,
      Host: "127.0.0.1:8765",
    });
    const lm = h.local_model || {};
    if (
      lm.context !== 8192 ||
      JSON.stringify(lm.levels) !== '["colibri","hirondelle"]' ||
      lm.agent !== false
    )
      problems.push(`health local_model: ${JSON.stringify(lm)}`);
    const log = procs.find((p) => p.name === "bird_local").log;
    if (!/contexte 8 192 jetons/.test(log))
      problems.push(`bird_local console: no context line (${log.slice(-400)})`);

    for (const cfg of CONFIGS) {
      const { name, lang, ...opts } = cfg;
      const ctx = await browser.newContext({
        ...opts,
        locale: lang === "en" ? "en-GB" : "fr-FR",
        timezoneId: "Europe/Paris",
      });
      await ctx.addInitScript(init, [
        prefs(lang, { mode: "local" }),
        "chouette",
      ]);
      const page = await ctx.newPage();
      const chats = [];
      watch(page, name, chats);
      // the installer's link: the chat already paired (the secret in the fragment)
      await page.goto(`${HOSTED}/#bird-local=8765:${CODE}`, { waitUntil: "networkidle" });
      await page
        .waitForSelector("#btn-model.is-local", { timeout: 15000 })
        .catch(() => problems.push(`${name}: not in Bird local`));
      await page.waitForFunction(() => document.getElementById("rf-button")?.dataset.level === "auto", null, { timeout: 8000 })
        .catch(async () => problems.push(`${name}: pill « ${await page.locator("#rf-button").getAttribute("data-level")} », not auto`)); // prettier-ignore
      const said =
        lang === "en"
          ? /reasoning fitted to your card/
          : /réflexion adaptée à votre carte/;
      const toastText = await page
        .locator(".toast")
        .allInnerTexts()
        .catch(() => []);
      if (!toastText.some((x) => said.test(x)))
        problems.push(
          `${name}: no quiet line on the switch (${toastText.join(" | ")})`,
        );
      await page.screenshot({ path: path.join(OUT, `lref-home-${name}.png`) });

      // Three unsupported levels are out of range; the explanation is linked to the slider.
      await showPill(page);
      await page.click("#rf-button");
      await page.waitForSelector("#rf-menu:not([hidden])");
      const slider = page.locator('#rf-menu input[type="range"]');
      if (!(await slider.evaluate(el => el.min === "0" && el.max === "2" && el.value === "0")))
        problems.push(`${name}: expected Auto through Hirondelle only`);
      const stops = await page.locator("#rf-menu .rf-stops [data-level]").evaluateAll(els => els.map(el => el.dataset.level));
      if (stops.join() !== "auto,colibri,hirondelle")
        problems.push(`${name}: visible local levels ${stops}`);
      const describedBy = (await slider.getAttribute("aria-describedby") || "").split(/\s+/);
      if (!describedBy.includes("rf-summary") || !describedBy.includes("rf-local-note"))
        problems.push(`${name}: the accessible description omits the level hint or the local limit`);
      const why =
        lang === "en"
          ? /Not available on this local model: 8 k context/
          : /Indisponible sur ce modèle local\s:\scontexte 8\sk/;
      const note = page.locator("#rf-local-note");
      if (!(await note.isVisible()) || !why.test(await note.innerText()))
        problems.push(`${name}: missing local limit « ${await note.textContent()} »`);
      if ((await page.locator("#rf-current").innerText()) !== "Auto")
        problems.push(`${name}: local fallback is not shown as Auto`);
      const stored = await page.evaluate(() => localStorage.getItem("bird.reflexion"));
      if (stored !== "chouette")
        problems.push(`${name}: the person's Chouette was overwritten by ${stored}`);
      await noHScroll(page, name, "reflexion menu");
      await page.waitForTimeout(600); // the popover's rise and the bird's flight are over
      await page.screenshot({ path: path.join(OUT, `lref-menu-${name}.png`) });
      // still on Auto, a turn: « auto » goes to the machine
      await page.keyboard.press("Escape");
      await page.fill("#composer-input", lang === "en" ? "Hello" : "Bonjour");
      await page.press("#composer-input", "Control+Enter");
      await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
      const sent = chats.at(-1);
      if (
        !sent ||
        !sent.url.startsWith(LOCAL) ||
        sent.body.reflexion !== "auto"
      )
        problems.push(
          `${name}: turn sent ${JSON.stringify(sent && { url: sent.url, r: sent.body.reflexion })}`,
        );
      const answer = await page.locator(".turn-bird").last().innerText();
      if (!/votre machine/.test(answer))
        problems.push(`${name}: answer « ${answer.slice(0, 80)} »`);
      await page.screenshot({ path: path.join(OUT, `lref-turn-${name}.png`) });

      // the hosted model again, in the same page (the model menu): the person's Chouette comes back
      await page.click("#btn-model");
      await page.locator('#model-menu [data-mode="demo"]').click();
      await page.waitForFunction(() => document.getElementById("rf-button")?.dataset.level === "chouette", null, { timeout: 8000 })
        .catch(async () => problems.push(`${name}: hosted model shows ${await page.locator("#rf-button").getAttribute("data-level")}, not the person's Chouette`)); // prettier-ignore
      await showPill(page);
      await page.click("#rf-button");
      await page.waitForSelector("#rf-menu:not([hidden])");
      if (!(await slider.evaluate(el => el.max === "5" && el.value === "4")))
        problems.push(`${name}: hosted slider did not restore the full range and Chouette`);
      if (await page.locator("#rf-local-note").isVisible())
        problems.push(`${name}: hosted model shows the local note`);
      await ctx.close();
    }
  } catch (e) {
    problems.push(`crash: ${e.stack || e}`);
  } finally {
    await browser.close();
    for (const p of procs) if (p.exitCode === null) p.kill("SIGTERM");
  }
  if (problems.length) {
    for (const p of procs)
      if (p.log.trim()) console.error(`--- ${p.name}\n${p.log.slice(-1500)}`);
    console.error(problems.join("\n"));
    process.exit(1);
  }
  console.log(
    `local_reflexion e2e: OK (${CONFIGS.length} configs), shots in ${OUT}`,
  );
})();
