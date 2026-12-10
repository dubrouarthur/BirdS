// Bird local in closed beta, end to end (docs/LOCAL.md § Bêta fermée), against the real server path:
// tests/fixtures/account_server.py --beta closed (the real app, a Supabase in memory, the code is always 123456).
//   node tests/e2e/beta.spec.js              (starts and stops the server itself; port 9465, or BETA_PORT)
//   SHOTS=/tmp/shots ONLY=desk-light node tests/e2e/beta.spec.js
// Checks, at 360 px and 1440 px, light and dark, French and English:
//   - signed out: « Bird local · bêta fermée » with « Demander l'accès », which opens the sign-in panel; no install
//     command anywhere, /install.sh refused;
//   - signed in, not allowed: « Demander l'accès » adds to the waitlist, « Demande envoyée »; Settings → Modèle shows
//     the closed-beta card, never the install card;
//   - allowed (the owner's grant): the install command carries a ticket, and that exact URL serves the script.
// No CSP or script error, no third party, no horizontal scroll. Screenshots: look at them.
const { chromium } = require("playwright");
const { navTo, settingsSection } = require("./nav-ui"); // the profile menu's entries (UI/UX batch B)
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const http = require("http");

const ROOT = path.resolve(__dirname, "..", "..");
const PY = process.env.PYTHON || path.join(ROOT, ".venv", "bin", "python");
const PORT = Number(process.env.BETA_PORT || 9465);
const URL = `http://127.0.0.1:${PORT}/`;
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
fs.mkdirSync(OUT, { recursive: true });

const CONFIGS = [
  { name: "desk-light", lang: "fr", viewport: { width: 1440, height: 900 }, colorScheme: "light" },
  { name: "desk-dark", lang: "en", viewport: { width: 1440, height: 900 }, colorScheme: "dark" },
  { name: "m360-light", lang: "fr", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark", lang: "en", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
].filter((c) => !ONLY || c.name === ONLY);

const TEXT = {
  fr: { line: "Bird local · bêta fermée", ask: "Demander l'accès", sent: "Demande envoyée", title: "Bird local · bêta fermée" },
  en: { line: "Bird local · closed beta", ask: "Ask for access", sent: "Request sent", title: "Bird local · closed beta" },
};

let failures = 0;
const check = (cond, what) => {
  if (!cond) {
    failures += 1;
    console.error(`  FAILED  ${what}`);
  } else console.log(`  ok  ${what}`);
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const up = () =>
  new Promise((resolve) => {
    http.get(URL + "api/health", (res) => (res.resume(), resolve(res.statusCode === 200))).on("error", () => resolve(false));
  });
const post = (p, body) =>
  new Promise((resolve, reject) => {
    const data = JSON.stringify(body);
    const req = http.request(URL + p, { method: "POST", headers: { "Content-Type": "application/json", "Content-Length": Buffer.byteLength(data) } }, (res) => (res.resume(), res.on("end", resolve)));
    req.on("error", reject);
    req.end(data);
  });
const flat = (x) => String(x || "").replace(/[  ]/g, " ");
const noScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth && [...document.querySelectorAll(".local-cmd, .beta-card, #local-strip")].every((el) => el.getBoundingClientRect().right <= window.innerWidth + 0.5));
const installShown = (page) => page.evaluate(() => /install\.(sh|ps1)/.test(document.body.innerText));

async function settings(page, mobile) {
  if (mobile) {
    await page.click("#btn-menu");
    await sleep(350);
  }
  await navTo(page, "#nav-settings");
  await sleep(400);
}

async function journey(browser, cfg) {
  const { name, lang, ...options } = cfg;
  const T = TEXT[lang];
  const mobile = !!cfg.isMobile;
  const context = await browser.newContext(options);
  const page = await context.newPage();
  const errors = [];
  const third = [];
  // the Bird local panel looks for Bird local on this machine (127.0.0.1 / localhost:8765): refused here, expected
  page.on("console", (m) => m.type() === "error" && !/status of 4\d\d|ERR_CONNECTION_REFUSED/.test(m.text()) && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("request", (r) => !r.url().startsWith(URL) && !/^(data|blob):/.test(r.url()) && !/^http:\/\/(127\.0\.0\.1|localhost):8765\//.test(r.url()) && third.push(r.url()));
  await page.addInitScript((l) => localStorage.setItem("bird.prefs", JSON.stringify({ lang: l, welcomed: true })), lang);
  await page.goto(URL);
  await page.waitForSelector("#local-strip[data-beta]:not([hidden])", { timeout: 10000 });
  console.log(`\n[${name}] closed beta`);
  const strip = page.locator("#local-strip");
  check(flat(await strip.innerText()).includes(T.line), `signed out: « ${T.line} »`);
  check(!(await installShown(page)), "no install command on the page");
  check((await page.evaluate(() => fetch("/install.sh").then((r) => r.status))) === 403, "/install.sh refused without a ticket");
  check(await noScroll(page), "no horizontal scroll");
  await page.screenshot({ path: path.join(OUT, `beta-home-${name}.png`) });
  // « Demander l'accès » signed out: the sign-in panel first
  await page.click('#local-strip [data-act="beta-ask"]');
  await page.waitForSelector("#account-panel[open]");
  check(true, "signed out, « Demander l'accès » opens the sign-in panel");
  await page.fill("#acct-email-panel", `${name}-beta@example.org`);
  await page.click("#account-panel .acct-go");
  await page.waitForSelector("#acct-code-panel");
  await page.fill("#acct-code-panel", "123456");
  await page.waitForFunction(() => !document.querySelector("#account-panel[open]"), null, { timeout: 8000 });
  await page.waitForFunction(() => window.__x || document.querySelector("#local-strip [data-act=beta-ask]"), null, { timeout: 8000 });
  await sleep(400);
  check(await page.evaluate(() => fetch("/api/health").then((r) => r.json()).then((h) => h.local_bird.signed_in === true)), "signed in, still closed");
  await page.click('#local-strip [data-act="beta-ask"]');
  await page.waitForSelector("#local-strip .beta-done");
  check(flat(await strip.innerText()).includes(T.sent), `« ${T.sent} »`);
  await page.screenshot({ path: path.join(OUT, `beta-requested-${name}.png`) });
  // Settings → Modèle: the closed-beta card, never the install card
  await settings(page, mobile);
  await page.waitForSelector("#beta-card", { state: "attached" });
  await settingsSection(page, "#beta-card"); // a phone: the section's own page (UI/UX batch B)
  await page.waitForSelector("#beta-card");
  const card = flat(await page.locator("#beta-card").innerText());
  check(card.includes(T.title) && card.includes(T.sent), "Settings: the closed-beta card, the request noted");
  check(!(await page.evaluate(() => !!document.querySelector(".mode-local"))), "no « Bird local » mode card");
  check(!(await installShown(page)), "no install command in Settings");
  check(await noScroll(page), "no horizontal scroll in Settings");
  await page.locator("#beta-card").scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(OUT, `beta-settings-${name}.png`) });
  // the owner grants access: the install command carries a ticket that the server honours
  await post("__test/grant", { email: `${name}-beta@example.org` });
  await page.goto(URL);
  await page.waitForSelector("#composer-input", { state: "attached" });
  await sleep(500);
  check(await page.evaluate(() => fetch("/api/health").then((r) => r.json()).then((h) => h.local_bird.beta === "allowed")), "allowed after the grant");
  if (!mobile) {
    await settings(page, mobile);
    await page.click(".mode-local");
    await page.waitForFunction(() => /install\.sh\?t=|install\.ps1\?t=/.test(document.querySelector(".local-cmd code")?.textContent || ""), null, { timeout: 15000 });
    const cmd = await page.locator(".local-cmd code").first().innerText();
    const url = cmd.match(/https?:\/\/\S+?install\.(sh|ps1)\?t=\S+/)[0];
    const served = await page.evaluate((u) => fetch(new URL(u).pathname + new URL(u).search).then((r) => r.text().then((t) => [r.status, t])), url);
    check(served[0] === 200 && served[1].includes(url.split("?t=")[1]), "the command's own URL serves the script with its ticket");
    check(await noScroll(page), "the long command wraps, no horizontal scroll");
    await page.locator(".local-cmd").first().scrollIntoViewIfNeeded();
    await page.screenshot({ path: path.join(OUT, `beta-allowed-${name}.png`) });
  } else {
    check(!(await page.evaluate(() => !!document.querySelector("#local-strip[data-beta]"))), "allowed: no closed-beta line any more");
  }
  check(errors.length === 0, `no script or CSP error ${errors.join(" | ")}`);
  check(third.length === 0, `no third party ${third.join(" ")}`);
  await context.close();
}

(async () => {
  let server = null;
  if (!(await up())) {
    server = spawn(PY, [path.join(ROOT, "tests", "fixtures", "account_server.py"), "--port", String(PORT), "--beta", "closed"], { cwd: ROOT, stdio: "inherit" });
    for (let i = 0; i < 80 && !(await up()); i++) await sleep(150);
  }
  const browser = await chromium.launch();
  try {
    for (const cfg of CONFIGS) await journey(browser, cfg);
  } finally {
    await browser.close();
    if (server) server.kill();
  }
  console.log(failures ? `\n${failures} check(s) failed` : "\nall checks passed");
  process.exit(failures ? 1 : 0);
})();
