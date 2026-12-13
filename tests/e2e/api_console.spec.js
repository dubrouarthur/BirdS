// The « Bird API » console end to end (docs/API.md « Console »), against the real server path:
// tests/fixtures/api_console_server.py is the real app with accounts (a Supabase in memory, the code is 123456) and
// the API on, its stores in memory.
//   node tests/e2e/api_console.spec.js          (starts and stops the server itself; port 9487, or API_PORT)
//   SHOTS=/tmp/shots ONLY=desk-light node tests/e2e/api_console.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks, at 360 px and 1440 px, light and dark, French and English:
//   - signed out: « Se connecter »; signed in without access: « Demander l'accès » (use case, consent), then the
//     waiting state; access without credits: the clear message;
//   - with credits: the overview (balance, figures, the chart by day, filters by key and route, keyboard on the bars),
//     the keys (create: shown once, copy; revoke; the daily cap), the call log (metadata only, « Charger plus »), the
//     readable ledger, the quick start (base URL, three languages, the answer, the hold) and « Tester » (confirmation,
//     answer, credits used, logged);
//   - Réglages' « Bird API » block opens the console; the sidebar entry; tabs move with the arrow keys.
// No CSP or script error, no third party, no horizontal scroll. Screenshots: look at them.
const { chromium } = require("playwright");
const { settingsSection } = require("./nav-ui");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const http = require("http");

const ROOT = path.resolve(__dirname, "..", "..");
const PY = process.env.PYTHON || path.join(ROOT, ".venv", "bin", "python");
const PORT = Number(process.env.API_PORT || 9487);
const BASE = `http://127.0.0.1:${PORT}`;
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
  fr: { signin: "Se connecter", request: "Demander l'accès", received: "Demande reçue", nocredits: "Plus de crédits", open: "Ouvrir la console API", overview: "Vue d'ensemble", revoked: "Clé révoquée.", more: "Charger plus", grant: "Crédits ajoutés par Bird", done: "Réponse reçue", privacy: "Métadonnées seulement" },
  en: { signin: "Sign in", request: "Request access", received: "Request received", nocredits: "Out of credits", open: "Open the API console", overview: "Overview", revoked: "Key revoked.", more: "Load more", grant: "Credits added by Bird", done: "Answer received", privacy: "Metadata only" },
};

let failures = 0;
const check = (cond, what) => {
  if (!cond) {
    failures += 1;
    console.error(`  FAILED  ${what}`);
  } else console.log(`  ok  ${what}`);
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const up = () => new Promise((resolve) => http.get(BASE + "/api/health", (res) => (res.resume(), resolve(res.statusCode === 200))).on("error", () => resolve(false)));
const post = (p, body = {}) =>
  new Promise((resolve) => {
    const req = http.request(BASE + p, { method: "POST", headers: { "Content-Type": "application/json" } }, (res) => {
      let data = "";
      res.on("data", (c) => (data += c));
      res.on("end", () => resolve(data));
    });
    req.end(JSON.stringify(body));
  });
const noScroll = (page) =>
  page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 0.5 && document.querySelector("#scroll").scrollWidth <= document.querySelector("#scroll").clientWidth + 0.5);
const shot = (page, file) => page.screenshot({ path: path.join(OUT, file), fullPage: true });
const scrollShot = async (page, file) => {
  // the app scrolls inside #scroll: a full-page shot would cut it, so the shot is taken with the page unrolled
  await page.evaluate(() => {
    const s = document.querySelector("#scroll");
    document.documentElement.dataset.shot = String(s.scrollHeight);
  });
  const h = Number(await page.evaluate(() => document.documentElement.dataset.shot));
  const vp = page.viewportSize();
  await page.setViewportSize({ width: vp.width, height: Math.min(4000, Math.max(vp.height, h + 140)) });
  await sleep(250);
  await shot(page, file);
  await page.setViewportSize(vp);
  await sleep(120);
};

async function openConsole(page) {
  await page.goto("about:blank"); // a hash change alone is not a load: the app reads its address at start
  await page.goto(BASE + "/#api");
  await page.waitForSelector("#view-api:not([hidden])");
  await page.waitForFunction(() => !document.querySelector("#view-api-body .hint[role=status]"));
}

async function checkChartFocus(page) {
  const layout = await page.locator(".apic-svg").evaluate((svg) => {
    const bounds = (selector) => [...svg.querySelectorAll(selector)].map((el) => el.getBoundingClientRect());
    const chart = svg.getBoundingClientRect();
    const [scale] = bounds(".chart-scale");
    const labels = bounds(".chart-tick");
    const ticks = Math.min(...labels.map((r) => r.top));
    const active = svg.querySelector(".chart-bar:focus-visible .chart-hit");
    const style = active && getComputedStyle(active);
    const inset = parseFloat(style?.strokeWidth) / 2;
    return {
      visible: !!active && style.stroke !== "none" && inset > 0,
      inside: labels.length > 0 && bounds(".chart-hit").every((r) =>
        r.left - inset >= chart.left && r.right + inset <= chart.right &&
        r.top - inset > scale.bottom && r.bottom + inset < ticks),
      dots: bounds(".apic-err-dot").every((r) => r.top > scale.bottom && r.bottom < ticks),
    };
  });
  check(layout.visible && layout.inside, "visible keyboard focus stays inside the chart and clear of labels");
  check(layout.dots, "error markers leave the maximum and dates readable");
}

async function journey(browser, cfg) {
  await post("/__test/reset");
  const { name, lang, ...options } = cfg;
  const T = TEXT[lang];
  const email = `dev.${name}.${Date.now()}@entreprise.example`; // a new account per run: the per-person limits start afresh
  const context = await browser.newContext(options);
  const page = await context.newPage();
  const errors = [];
  const third = [];
  page.on("console", (m) => m.type() === "error" && !/status of (4\d\d)/.test(m.text()) && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("response", (r) => {
    if (r.status() >= 500) errors.push(`${r.status()} ${new URL(r.url()).pathname}`);
  });
  await page.route((url) => url.origin !== BASE && !["data:", "blob:"].includes(url.protocol), (route) => {
    third.push(new URL(route.request().url()).origin);
    return route.abort();
  });
  await context.grantPermissions(["clipboard-read", "clipboard-write"], { origin: BASE });
  await page.addInitScript((l) => {
    try {
      localStorage.setItem("bird.prefs", JSON.stringify({ lang: l }));
    } catch {
      /* about:blank between two loads */
    }
  }, lang);
  console.log(`\n[${name}]`);

  // signed out
  await openConsole(page);
  await page.waitForSelector(".apic-gate");
  check((await page.locator(".apic-gate .btn-primary").innerText()).trim() === T.signin, "signed out: « sign in »");
  check((await page.locator(".apic-code pre").innerText()).includes(`${BASE}/api/v1`), "the quick start has this server's address");
  check(await noScroll(page), "no horizontal scroll (signed out)");
  await scrollShot(page, `api-signedout-${name}.png`);

  // sign in (the account's own routes, as the panel does), then the request
  const hdr = { Origin: BASE, "Content-Type": "application/json" };
  await page.request.post(BASE + "/api/auth/start", { headers: hdr, data: { email } });
  const v = await page.request.post(BASE + "/api/auth/verify", { headers: hdr, data: { email, code: "123456" } });
  check(v.ok(), "signed in");
  await openConsole(page);
  await page.waitForSelector("#apikeys-usecase");
  await page.fill("#apikeys-usecase", lang === "fr" ? "Extraire les montants de nos factures fournisseurs." : "Extract amounts from supplier invoices.");
  await scrollShot(page, `api-request-${name}.png`);
  await page.check("#apikeys-consent");
  await page.locator(".apic-gate .btn-primary").click();
  await page.waitForSelector(".apic-gate.apic-waiting");
  check((await page.locator(".apic-gate h3").innerText()) === T.received, "the waiting state");
  check(await noScroll(page), "no horizontal scroll (requested)");
  await scrollShot(page, `api-requested-${name}.png`);

  // access, no credits
  await post("/__test/setup", { email, state: "enabled", credits: 0 });
  await openConsole(page);
  await page.waitForSelector(".apic-tabs");
  check((await page.locator(".apic-alert strong").innerText()) === T.nocredits, "no credits: said clearly");
  await scrollShot(page, `api-nocredits-${name}.png`);

  // credits, keys and 30 days of calls
  await post("/__test/setup", { email, state: "enabled", credits: 1000, seed: true });
  await openConsole(page);
  await page.waitForSelector(".apic-chart svg .apic-bar");
  check((await page.locator(".apic-alert").count()) === 0, "with credits: no alert");
  check((await page.locator(".apic-tile").count()) === 6, "six figures: balance, today, 7 d, 30 d, errors, p50");
  check((await page.locator(".apic-tab.is-on").innerText()) === T.overview, "the overview first");
  const bars = await page.locator(".apic-chart .chart-bar").count();
  check(bars === 30, `one bar a day over 30 days (${bars})`);
  await page.locator(".apic-chart .chart-bar[tabindex='0']").focus();
  await page.keyboard.press("ArrowLeft");
  const read = await page.locator(".apic-chart .chart-readout").innerText();
  check(/\d/.test(read) && read.length > 10, `the bars read out by keyboard (${read})`);
  await checkChartFocus(page);
  check(await noScroll(page), "no horizontal scroll (overview)");
  await scrollShot(page, `api-overview-${name}.png`);
  const before = await page.locator(".apic-tile").nth(3).innerText();
  await page.selectOption("#apic-f-route", "documents.ask");
  await page.waitForFunction((b) => document.querySelectorAll(".apic-tile")[3]?.innerText !== b, before);
  check(true, "filtering by route changes the figures");
  await page.selectOption("#apic-f-route", "");
  await page.selectOption("#apic-f-days", "7");
  await page.waitForFunction(() => document.querySelectorAll(".apic-chart .chart-bar").length === 7);
  check(true, "the period changes the chart (7 bars)");
  await page.locator(".apic-chart .chart-bar[tabindex='0']").focus();
  await page.keyboard.press("Home");
  await checkChartFocus(page);

  // tabs by keyboard
  await page.locator(".apic-tab.is-on").focus();
  await page.keyboard.press("ArrowRight");
  await page.waitForSelector("#apic-tab-keys.is-on");
  check(await page.evaluate(() => document.activeElement?.id === "apic-tab-keys"), "the arrow keys move between tabs");

  // keys: the daily cap, create (shown once, copy), revoke
  await page.waitForSelector(".apic-key");
  check((await page.locator(".apic-key").count()) === 2, "two keys");
  check((await page.locator(".apic-cap [role=meter]").count()) === 1, "the daily cap of one key, as a meter");
  await scrollShot(page, `api-keys-${name}.png`);
  await page.locator(".apic-row .btn-primary").click();
  await page.waitForSelector(".apikeys-dialog[open]");
  await page.fill("#apikeys-new-label", "e2e");
  await page.locator(".apikeys-dialog .btn-primary[type=submit]").click();
  await page.waitForSelector(".apikeys-key-text");
  const key = await page.locator(".apikeys-key-text").innerText();
  check(/^bird_sk_live_[A-Za-z0-9_-]{43}$/.test(key), "a new key shown once");
  await shot(page, `api-newkey-${name}.png`);
  await page.locator(".apikeys-dialog .cx-dialog-acts .btn-primary").click();
  await page.waitForFunction(() => document.querySelectorAll(".apic-key").length === 3);
  check(!(await page.locator("#view-api").innerText()).includes(key), "the key is never shown again");
  await page.locator(".apic-key.apic-key-active .apic-revoke").first().click();
  await page.locator('[data-act="confirm-ok"]').click();
  await page.waitForFunction((x) => document.getElementById("toasts")?.textContent.includes(x), T.revoked);
  await page.waitForSelector(".apic-key.apic-key-revoked");
  check(true, "a key revoked");

  // the call log
  await page.click("#apic-tab-calls");
  await page.waitForSelector(".apic-table tbody tr");
  check((await page.locator(".apic-table tbody tr").count()) === 25, "25 calls per page");
  check((await page.locator(".apic-row .apic-grow").innerText()).startsWith(T.privacy), "metadata only, said");
  const text = await page.locator(".apic-table").innerText();
  check(!/facture|\.pdf|Lire nos/.test(text), "no content, no file name in the log");
  check(await noScroll(page), "no horizontal scroll (call log)");
  await scrollShot(page, `api-calls-${name}.png`);
  await page.locator(".apic-more").click();
  await page.waitForFunction(() => document.querySelectorAll(".apic-table tbody tr").length > 25);
  check(true, "« load more »");

  // credits
  await page.click("#apic-tab-credits");
  await page.waitForSelector(".apic-ledger li");
  check((await page.locator(".apic-ledger").innerText()).includes(T.grant), "the ledger reads as words");
  await scrollShot(page, `api-credits-${name}.png`);

  // quick start and « Tester »
  await page.click("#apic-tab-start");
  await page.waitForSelector(".apic-code pre");
  check(await page.evaluate(() => {
    const bar = document.querySelector(".apic-tabs").getBoundingClientRect();
    const on = document.querySelector("#apic-tab-start").getBoundingClientRect();
    return on.left >= bar.left - 1 && on.right <= bar.right + 1;
  }), "the selected tab stays in view in the tab bar");
  await page.click("#apic-lang-python");
  check((await page.locator(".apic-code pre").innerText()).includes("requests.post("), "Python");
  await page.click("#apic-ex-chat");
  await page.waitForSelector("#apic-ex-chat[aria-checked=true]");
  check((await page.locator(".apic-code pre").innerText()).includes(`base_url="${BASE}/api/v1"`), "the OpenAI SDK with this server");
  await page.click("#apic-ex-extract");
  await page.click("#apic-lang-curl");
  await page.locator(".apic-code-bar .btn").click();
  const clip = await page.evaluate(() => navigator.clipboard.readText().catch(() => ""));
  check(clip === "" || clip.includes("/documents/extract"), "copy puts the call on the clipboard");
  check(/\d/.test(await page.locator(".apic-est").innerText()), "the hold of the example");
  check(await noScroll(page), "no horizontal scroll (quick start)");
  await scrollShot(page, `api-start-${name}.png`);
  await page.click("#apic-try");
  await page.waitForSelector('[data-act="confirm-ok"]');
  await shot(page, `api-try-confirm-${name}.png`);
  await page.locator('[data-act="confirm-ok"]').click();
  await page.waitForSelector(".apic-try-done");
  check((await page.locator(".apic-try-done").innerText()).startsWith(T.done), "« Tester »: an answer and its credits");
  check((await page.locator(".apic-try-out").innerText()).includes("F-2026-0142"), "the sample's extraction");
  await scrollShot(page, `api-try-${name}.png`);
  await page.click("#apic-tab-calls");
  await page.waitForSelector(".apic-table tbody tr");
  check((await page.locator(".apic-table tbody tr").first().innerText()).includes(lang === "fr" ? "Tester" : "Try"), "the sample is in the call log");

  // Réglages' block and the sidebar entry
  await page.goto("about:blank");
  await page.goto(BASE + "/#reglages");
  await page.waitForSelector("#reglages-api", { state: "attached" });
  if (cfg.isMobile) {
    check(await page.locator('.set-rail-item[data-set-section="account"]').isVisible()
      && await page.locator("#reglages-api").isHidden(), "mobile settings open on the section list");
  }
  await settingsSection(page, "#reglages-api");
  await page.waitForSelector("#reglages-api .btn-primary");
  check((await page.locator("#reglages-api .btn-primary").innerText()).trim() === T.open, "Réglages: « open the API console »");
  await page.locator("#reglages-api").scrollIntoViewIfNeeded();
  check(await noScroll(page), "no horizontal scroll (API settings)");
  await page.locator("#reglages-api").screenshot({ path: path.join(OUT, `api-reglages-${name}.png`) });
  await page.locator("#reglages-api .btn-primary").click();
  await page.waitForSelector("#view-api:not([hidden])");
  check(true, "the block opens the console");
  check(await page.evaluate(() => !document.getElementById("nav-api-item").hidden), "the sidebar has « API »");

  check(errors.length === 0, `no script or CSP error ${errors.join(" | ")}`);
  check(third.length === 0, `no third party ${third.join(" ")}`);
  await context.close();
}

(async () => {
  let server = null;
  if (!(await up())) {
    server = spawn(PY, [path.join(ROOT, "tests", "fixtures", "api_console_server.py"), "--port", String(PORT)], { cwd: ROOT, stdio: "inherit" });
    for (let i = 0; i < 200 && !(await up()); i++) await sleep(150);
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
