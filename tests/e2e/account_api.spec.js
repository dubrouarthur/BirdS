// Réglages' « Bird API » block across a change of person, end to end (docs/API.md, docs/QUOTAS.md § Comptes gratuits):
// tests/fixtures/account_server.py --api (the real app, a Supabase in memory, the memory key store and wallet).
//   node tests/e2e/account_api.spec.js         (starts and stops the server itself; isolated port, or API_PORT)
//   SHOTS=/tmp/shots ONLY=m360-dark node tests/e2e/account_api.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks, at 360 px and 1440 px, light and dark, French and English:
//   - signed out: a titled section (the label's id exists), the lead, one line and « Se connecter », which opens the
//     account panel; the panel's title says « Connectez-vous ou créez un compte », the sidebar « Se connecter »;
//   - signed in from there: the block says where the person stands at once (no reload) and « Ouvrir la console API »,
//     the sidebar the person's initials;
//   - let into the beta: the balance and the console's button;
//   - signed out (a shared computer): Réglages shows the signed-out section again, never the previous balance.
// No CSP or script error, no third party, no horizontal scroll. Screenshots: look at them.
const { chromium } = require("playwright");
const { navTo, settingsSection } = require("./nav-ui"); // the profile menu's entries (UI/UX batch B)
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const http = require("http");

const ROOT = path.resolve(__dirname, "..", "..");
const PY = process.env.PYTHON || path.join(ROOT, ".venv", "bin", "python");
let URL;
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
fs.mkdirSync(OUT, { recursive: true });

const CONFIGS = [
  { name: "desk-light", lang: "fr", viewport: { width: 1440, height: 900 }, colorScheme: "light" },
  { name: "desk-dark", lang: "en", viewport: { width: 1440, height: 900 }, colorScheme: "dark" },
  { name: "m360-light", lang: "en", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark", lang: "fr", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
].filter((c) => !ONLY || c.name === ONLY);

const TEXT = {
  fr: { signin: "Se connecter", out: "Connectez-vous pour demander l'accès", panel: "Connectez-vous ou créez un compte", none: "Bêta sur invitation : demandez l'accès depuis la console.", balance: /12\s500 crédits/, open: "Ouvrir la console API", logout: "Se déconnecter" },
  en: { signin: "Sign in", out: "Sign in to request access", panel: "Sign in or create an account", none: "Invitation-only beta: request access from the console.", balance: /12,500 credits/, open: "Open the API console", logout: "Sign out" },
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
const shot = (page, file) => page.screenshot({ path: path.join(OUT, file) });
const noScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);

async function nav(page, mobile, id) {
  // the profile menu's entries open the drawer and the menu themselves (UI/UX batch B); Réglages then opens « Compte »
  // on a phone, where each section is its own page
  const onSettings = id === "nav-settings" && (await page.locator("#view-settings").isVisible());
  if (!onSettings) await navTo(page, `#${id}`);
  if (id === "nav-settings") {
    await page.waitForSelector("#reglages-api", { state: "attached" });
    await settingsSection(page, "#reglages-api");
  }
  await sleep(300);
}

const section = (page) => page.locator("#reglages-api");
const sectionText = (page) => section(page).innerText().then((x) => x.replace(/[  ]/g, " "));

async function journey(browser, cfg) {
  const { name, lang, ...options } = cfg;
  const T = TEXT[lang];
  const mobile = !!cfg.isMobile;
  const email = `api-${name}@example.org`;
  const context = await browser.newContext(options);
  const page = await context.newPage();
  const seen = { errors: [], third: [] };
  page.on("response", r => {
    if (r.status() >= 500) seen.errors.push(`${r.request().method()} ${r.url().split("?")[0]} ${r.status()}`);
  });
  const connectors = () => page.evaluate(() => fetch("/api/connectors", {cache:"no-store"})
    .then(async r => r.ok && (await r.json()).storage));
  page.on("console", (m) => m.type() === "error" && !/status of (4\d\d)/.test(m.text()) && seen.errors.push(m.text()));
  page.on("pageerror", (e) => seen.errors.push(String(e)));
  page.on("request", (r) => {
    if (!r.url().startsWith(URL) && !/^(data|blob):/.test(r.url())) seen.third.push(r.url());
  });
  await page.addInitScript((l) => localStorage.setItem("bird.prefs", JSON.stringify({ lang: l, welcomed: true })), lang);
  await page.goto(URL);
  await page.waitForSelector("#composer-input");
  console.log(`\n[${name}] Réglages → Bird API across a sign-in and a sign-out`);
  // --- signed out
  await page.waitForSelector("#nav-account", { state: "attached", timeout: 8000 });
  if (mobile) {
    await page.click("#btn-menu");
    await sleep(350);
  }
  check((await page.locator("#nav-account").innerText()).trim() === T.signin, `the sidebar says « ${T.signin} »`);
  await navTo(page, "#nav-settings");
  await page.waitForSelector("#reglages-api .apikeys-line", { state: "attached" });
  await settingsSection(page, "#reglages-api"); // « Compte » is its own page on a phone (UI/UX batch B)
  await page.waitForSelector("#reglages-api .apikeys-line");
  // the line reads « Chargement… » while /api/keys answers (api-keys.js block(true)): wait for the answer, not a delay
  await page.waitForSelector('#reglages-api [data-act="apikeys-signin"]', { timeout: 10000 }).catch(() => {});
  const out = await sectionText(page);
  check(out.includes(T.out), `signed out: « ${T.out} »`);
  check(await page.evaluate(() => !!document.getElementById(document.getElementById("reglages-api").getAttribute("aria-labelledby"))), "the section's label points to a title that exists");
  check(await page.locator('#reglages-api [data-act="apikeys-signin"]').isVisible(), `« ${T.signin} » is a button`);
  check(await noScroll(page), "no horizontal scroll");
  await page.locator("#reglages-api").scrollIntoViewIfNeeded();
  await shot(page, `api-anon-${name}.png`);
  // --- « Se connecter » opens the panel; signed in, the block says where the person stands at once
  await page.click('#reglages-api [data-act="apikeys-signin"]');
  await page.waitForSelector("#account-panel[open]");
  check((await page.locator("#account-panel-title").innerText()).trim() === T.panel, `the panel: « ${T.panel} »`);
  await page.fill("#acct-email-panel", email);
  await page.click("#account-panel .acct-go");
  await page.waitForSelector("#acct-code-panel");
  await page.fill("#acct-code-panel", "123456");
  await page.waitForFunction(() => !document.querySelector("#account-panel[open]"), null, { timeout: 8000 });
  await page.waitForFunction((want) => document.getElementById("reglages-api")?.innerText.includes(want), T.none, { timeout: 8000 }).catch(() => {});
  const inside = await sectionText(page);
  check(inside.includes(T.none) && inside.includes(T.open) && !inside.includes(T.out), `signed in: « ${T.none} » at once, no reload`);
  check(await connectors() === "account", "signed in: connectors resolve against the account store");
  await page.locator("#reglages-api").scrollIntoViewIfNeeded();
  await shot(page, `api-signedin-${name}.png`);
  // the sidebar: initials, never the signed-out glyph
  check(await page.evaluate(() => /^[A-Z]{2}$/.test(document.querySelector("#nav-account .acct-avatar")?.textContent || "")), "the sidebar shows the person's initials");
  // --- let into the beta: the balance and the console's button
  await page.request.post(URL + "__test/api-beta", { data: { email, balance: 12500 } });
  await page.reload(); // the grant happens on Bird's side, out of band: the person comes back later
  await page.waitForSelector("#composer-input", { state: "attached" });
  await sleep(500);
  if (!(await section(page).isVisible().catch(() => false))) await nav(page, mobile, "nav-settings");
  await page.waitForSelector("#reglages-api .apikeys-line.num", { timeout: 8000 }).catch(() => {});
  const inBeta = await sectionText(page);
  check(T.balance.test(inBeta) && inBeta.includes(T.open), "in the beta: the balance and « Ouvrir la console API »");
  check((await page.locator("#nav-api").textContent()).trim() === "API", "after a reload, the sidebar's « API » entry is translated (never a raw key)");
  await page.locator("#reglages-api").scrollIntoViewIfNeeded();
  await shot(page, `api-member-${name}.png`);
  // --- signed out on a shared computer: never the previous balance (on a desk, Réglages stays open behind the panel)
  if (mobile) {
    await page.click("#btn-back");
    await sleep(350);
    await page.click("#btn-menu");
    await sleep(350);
  }
  await navTo(page, "#nav-account");
  await page.waitForSelector("#account-panel[open]");
  await page.click('#account-panel [data-act="logout"]');
  await page.waitForFunction(() => !document.querySelector("#account-panel[open]"));
  await sleep(400);
  const me = await page.evaluate(() => fetch("/api/auth/me").then((r) => r.json()));
  check(me.account === null, "nobody is signed in any more");
  check(await connectors() === "browser", "signed out: connector storage returns to the browser");
  if (!(await section(page).isVisible().catch(() => false))) await nav(page, mobile, "nav-settings");
  await page.waitForSelector("#reglages-api .apikeys-line", { timeout: 8000 }).catch(() => {});
  const after = await sectionText(page);
  check(!T.balance.test(after) && !after.includes(T.open), "after the sign-out: no balance, no console button");
  check(after.includes(T.out), "after the sign-out: the signed-out section again");
  await page.locator("#reglages-api").scrollIntoViewIfNeeded();
  await shot(page, `api-after-logout-${name}.png`);
  check(seen.errors.length === 0, `no script or CSP error ${seen.errors.join(" | ")}`);
  check(seen.third.length === 0, `no third party ${seen.third.join(" ")}`);
  await context.close();
}

(async () => {
  // Parallel campaigns must never grant the same simulated wallet twice.
  const PORT = Number(process.env.API_PORT) || await require("./test-port")();
  URL = `http://127.0.0.1:${PORT}/`;
  let server = null;
  if (!process.env.API_PORT || !(await up())) {
    server = spawn(PY, [path.join(ROOT, "tests", "fixtures", "account_server.py"), "--port", String(PORT), "--api"], { cwd: ROOT, stdio: "inherit" });
    for (let i = 0; i < 80 && !(await up()); i++) await sleep(150);
  }
  const browser = await chromium.launch({ executablePath: process.env.CHROME || undefined });
  try {
    for (const cfg of CONFIGS) await journey(browser, cfg);
  } finally {
    await browser.close();
    if (server) server.kill();
  }
  console.log(failures ? `\n${failures} check(s) failed` : "\nall checks passed");
  process.exit(failures ? 1 : 0);
})();
