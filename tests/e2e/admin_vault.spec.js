// « Réglages sécurisés » of the owner's console end to end (docs/ADMIN.md § Réglages sécurisés), against the real app
// (tests/fixtures/admin_server.py: accounts off, the admin code, a Supabase in memory, a throwaway BIRD_DATA_KEY).
//   node tests/e2e/admin_vault.spec.js        (starts and stops the server itself; port 9483, or ADMIN_PORT)
//   SHOTS=/tmp/shots ONLY=m360-dark node tests/e2e/admin_vault.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks, at 360 px and 1280 px, light and dark, French and English:
//   - the tab, the GitHub card, « Non défini » on both settings;
//   - the paste field: password type, autocomplete new-password (never offered to a password manager), no
//     spellcheck, a max length; « Afficher » reveals and hides;
//   - an empty paste and a malformed value: an inline error, nothing sent or nothing kept;
//   - saving: the field is cleared and masked again, the state reads « Défini le … · •••• + 2 characters », the page
//     never holds the value (DOM, responses), « Remplacer », « Supprimer » (asks first);
//   - « Tester »: the checks and the callback URL (an http callback: a warning), no request outside Bird;
//   - a write past the step-up window: the console asks for the admin code, then the same write goes through;
//   - no CSP or script error, no third party, no horizontal scroll. Screenshots: look at them.
const { chromium } = require("playwright");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const http = require("http");

const ROOT = path.resolve(__dirname, "..", "..");
const PY = process.env.PYTHON || path.join(ROOT, ".venv", "bin", "python");
const PORT = Number(process.env.ADMIN_PORT || 9483);
const BASE = `http://127.0.0.1:${PORT}`;
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
const CODE = "e2e-owner-console-code";
const CID = "Ov23liE2eTestClient0";
const SECRET = "e2e0secret0value0abcdef0123456789abcd7k"; // never a real secret; ends in « 7k »
fs.mkdirSync(OUT, { recursive: true });

const CONFIGS = [
  { name: "desk-light", lang: "fr", viewport: { width: 1280, height: 900 }, colorScheme: "light" },
  { name: "desk-dark", lang: "en", viewport: { width: 1280, height: 900 }, colorScheme: "dark" },
  { name: "m360-light", lang: "fr", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark", lang: "en", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
].filter((c) => !ONLY || c.name === ONLY);

const TEXT = {
  fr: { https: "URL de rappel en https", reauth: "Confirmer avec le code", tab: /Réglages/, none: "Non défini", set: "Défini le", show: "Afficher", hide: "Masquer", empty: "Collez d'abord une valeur.", form: "n'a pas la forme attendue", saved: "scellé et enregistré", replace: "Remplacer", del: "Supprimer", deleted: "supprimé", test: "Tester", ready: "Tout est prêt", notReady: "pas encore prête" },
  en: { https: "Callback URL in https", reauth: "Confirm with the admin code", tab: /Settings|Secure settings/, none: "Not set", set: "Set on", show: "Show", hide: "Hide", empty: "Paste a value first.", form: "does not have the expected form", saved: "sealed and saved", replace: "Replace", del: "Delete", deleted: "deleted", test: "Test", ready: "Everything is ready", notReady: "not ready yet" },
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
    const req = http.request(BASE + p, { method: "POST", headers: { "Content-Type": "application/json" } }, (res) => (res.resume(), res.on("end", resolve)));
    req.end(JSON.stringify(body));
  });
const noScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 0.5);
const shot = (page, file) => page.screenshot({ path: path.join(OUT, file), fullPage: true });
const toastHas = (page, x) => page.waitForFunction((t) => document.getElementById("toast").textContent.includes(t), x);
const SEC_IN = "#vault-in-bird-github-client-secret";
const ID_IN = "#vault-in-bird-github-client-id";
const SEC_ST = "#vault-st-bird-github-client-secret";

async function journey(browser, cfg) {
  await post("/__test/reset");
  const { name, lang, ...options } = cfg;
  const T = TEXT[lang];
  const context = await browser.newContext(options);
  const page = await context.newPage();
  const errors = [];
  const third = [];
  const bodies = [];
  page.on("console", (m) => m.type() === "error" && !/status of (4\d\d)/.test(m.text()) && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("request", (r) => !r.url().startsWith(BASE) && !/^(data|blob):/.test(r.url()) && third.push(r.url()));
  page.on("response", async (r) => {
    if (r.url().includes("/api/admin/")) bodies.push(await r.text().catch(() => ""));
  });
  await page.addInitScript((l) => localStorage.setItem("bird.prefs", JSON.stringify({ lang: l })), lang);
  console.log(`\n[${name}]`);

  await page.goto(BASE + "/admin");
  await page.waitForSelector("#admin-code");
  await page.fill("#admin-code", CODE);
  await page.keyboard.press("Enter");
  await page.waitForSelector("#panel table, #panel .empty");
  await page.click("#tab-vault");
  await page.waitForSelector(".vault-group");
  check(T.tab.test(await page.locator("#tab-vault").innerText()), "the « Réglages sécurisés » tab");
  const github = page.locator('.vault-group[aria-labelledby="vault-g-github"]');
  check(await github.locator(".vault-item").count() === 2 &&
    await github.locator(SEC_IN + ", " + ID_IN).count() === 2, "two settings in the GitHub card");
  const partners = page.locator('.vault-group[aria-labelledby="vault-g-catalogue"] .vault-item input');
  check(await partners.evaluateAll(inputs => inputs.length >= 2 && inputs.every(field =>
    field.type === "password" && field.autocomplete === "new-password" && !field.value)),
    "partner model tokens have their own card with empty masked fields");
  check((await page.locator(SEC_ST).innerText()) === T.none, "the secret is « not set »");
  const attrs = await page.evaluate((sel) => {
    const el = document.querySelector(sel);
    return { type: el.type, ac: el.getAttribute("autocomplete"), sp: el.getAttribute("spellcheck"), max: el.maxLength, label: !!document.querySelector(`label[for="${el.id}"]`) };
  }, SEC_IN);
  check(attrs.type === "password" && attrs.ac === "new-password" && attrs.sp === "false" && attrs.max === 128 && attrs.label, `the paste field is masked, new-password for autocomplete, no spellcheck, max 128, labelled (${JSON.stringify(attrs)})`);
  check((await page.locator(ID_IN).getAttribute("type")) === "text", "the client id (not a secret) is a plain field");
  check(await noScroll(page), "no horizontal scroll");
  await shot(page, `admin-vault-empty-${name}.png`);

  // an empty paste, then a malformed one
  const sec = page.locator(".vault-item", { has: page.locator(SEC_IN) });
  await sec.locator("button[type=submit]").click();
  await page.waitForSelector("#vault-err-bird-github-client-secret:not([hidden])");
  check((await page.locator("#vault-err-bird-github-client-secret").innerText()) === T.empty, "an empty paste: said inline");
  await page.fill(SEC_IN, "short value with spaces");
  await sec.locator("button[type=submit]").click();
  await page.waitForFunction((x) => document.getElementById("vault-err-bird-github-client-secret").textContent.includes(x), T.form);
  check((await page.inputValue(SEC_IN)) === "", "a malformed value: refused, and the field cleared all the same");

  // reveal toggle
  await page.fill(SEC_IN, SECRET);
  const reveal = sec.locator(".vault-reveal");
  check((await reveal.getAttribute("aria-pressed")) === "false", "« Afficher » is off by default");
  await reveal.click();
  check((await page.locator(SEC_IN).getAttribute("type")) === "text" && (await reveal.innerText()) === T.hide, "« Afficher » reveals the value");
  await shot(page, `admin-vault-typing-${name}.png`);

  // save
  await sec.locator("button[type=submit]").click();
  await toastHas(page, T.saved);
  check(!(await page.locator("#toast").innerText()).includes("null"), "the toast says the sentence only");
  await page.waitForFunction((sel) => document.querySelector(sel)?.textContent.includes("•"), SEC_ST);
  const st = await page.locator(SEC_ST).innerText();
  check(st.startsWith(T.set) && st.endsWith("•••• 7k"), `the state line: date and the last 2 characters only (${st})`);
  check((await page.inputValue(SEC_IN)) === "" && (await page.locator(SEC_IN).getAttribute("type")) === "password", "the field is cleared and masked again");
  check(!(await page.content()).includes(SECRET.slice(0, -2)), "the page never holds the value");
  check(!bodies.some((b) => b.includes(SECRET.slice(0, -2))), "no answer from the server carries the value");
  check((await sec.locator("button[type=submit]").innerText()) === T.replace, "« Enregistrer » became « Remplacer »");

  // the client id, then the check
  const idItem = page.locator(".vault-item", { has: page.locator(ID_IN) });
  await page.fill(ID_IN, CID);
  await idItem.locator("button[type=submit]").click();
  await toastHas(page, T.saved);
  await page.waitForFunction((v) => document.querySelector("#vault-st-bird-github-client-id")?.textContent.includes(v), CID);
  check(true, "the client id is shown whole (not a secret)");
  await page.click("#vault-test-github");
  await page.waitForSelector("#vault-res-github");
  const res = await page.locator("#vault-res-github").innerText();
  check(res.includes(T.ready) && res.includes("/api/code/github/oauth/callback"), "« Tester »: ready, with the callback URL");
  check(res.includes(T.https) && (await page.locator("#vault-res-github .vault-check-warn").count()) === 1 && (await page.locator("#vault-res-github .vault-check-ko").count()) === 0,
    "an http callback (no BIRD_PUBLIC_URL here): one warning, no failure");
  check(await noScroll(page), "no horizontal scroll (after the check)");
  await shot(page, `admin-vault-set-${name}.png`);

  // delete asks first; past the step-up window (shortened to 1 s here), the admin code is asked again
  await post("/__test/step_up", { s: 1 });
  await sleep(1200);
  await sec.locator(`#vault-del-bird-github-client-secret`).click();
  await page.waitForSelector("dialog.dialog[open]");
  check(await page.evaluate(() => !document.activeElement.classList.contains("btn-danger")), "deleting asks first, the focus on « Annuler »");
  await shot(page, `admin-vault-delete-${name}.png`);
  await page.click("dialog.dialog[open] .btn-danger");
  await page.waitForSelector("#dlg-code-input");
  check((await page.locator("#dlg-code-title").innerText()).startsWith(T.reauth), "the code is asked again before a sealed setting changes");
  check(await page.evaluate(() => document.activeElement?.id === "dlg-code-input"), "the focus is on the code field");
  check((await page.locator("#dlg-code-input").getAttribute("type")) === "password", "the code field is masked");
  check(await noScroll(page), "no horizontal scroll (code dialog)");
  await shot(page, `admin-vault-reauth-${name}.png`);
  await page.fill("#dlg-code-input", CODE);
  await page.click("dialog.dialog[open] button[type=submit]");
  await toastHas(page, T.deleted);
  check((await page.locator("#dlg-code-input").count()) === 0, "the code dialog is gone (and its field emptied)");
  await post("/__test/step_up", { s: 300 });
  await page.waitForFunction(([sel, x]) => document.querySelector(sel)?.textContent === x, [SEC_ST, T.none]);
  check(true, "deleted: « not set » again");
  await page.click("#vault-test-github");
  await page.waitForFunction((x) => document.getElementById("vault-res-github")?.textContent.includes(x), T.notReady);
  check(true, "« Tester » without the secret: not ready");

  check(third.length === 0, `no third party (${third.join(", ") || "none"})`);
  check(errors.length === 0, `no script or CSP error (${errors.join(" | ") || "none"})`);
  await context.close();
}

(async () => {
  let server = null;
  if (!(await up())) {
    server = spawn(PY, [path.join(ROOT, "tests", "fixtures", "admin_server.py"), "--port", String(PORT)], { cwd: ROOT, stdio: "inherit" });
    for (let i = 0; i < 200 && !(await up()); i++) await sleep(150); // a cold import of the app can take 15 s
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
