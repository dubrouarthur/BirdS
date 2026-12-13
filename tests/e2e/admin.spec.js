// The owner's console end to end (docs/ADMIN.md), against the real server path: tests/fixtures/admin_server.py is
// the real app with accounts OFF (as in production today), the admin code, and a Supabase in memory.
//   node tests/e2e/admin.spec.js            (starts and stops the server itself; port 9481, or ADMIN_PORT)
//   SHOTS=/tmp/shots ONLY=desk-light node tests/e2e/admin.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks, at 360 px and 1440 px, light and dark, French and English:
//   - the sign-in card; a wrong code (an inline error), the right one (the console);
//   - the counts (a compact strip on a phone), the accounts table (or one card per person on a phone: the address,
//     one muted line, the actions), search, the tier select (undone from its toast), Bird local: a badge and a quiet
//     « Retirer » that asks first in a dialog, granted and removed with « Annuler » in the toast;
//   - at 360 px the four tabs fit whole (« Clés » for « Clés API »);
//   - the requests (approve one, refuse one), the « give access » form, the keys (revoke), the webinar + CSV link;
//   - deleting an account: the dialog wants the address typed again;
//   - keyboard: the tabs move with the arrow keys; sign out.
// No CSP or script error, no third party, no horizontal scroll. Screenshots: look at them.
const { chromium } = require("playwright");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const http = require("http");

const ROOT = path.resolve(__dirname, "..", "..");
const PY = process.env.PYTHON || path.join(ROOT, ".venv", "bin", "python");
const PORT = Number(process.env.ADMIN_PORT || 9481);
const BASE = `http://127.0.0.1:${PORT}`;
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
const CODE = "e2e-owner-console-code";
fs.mkdirSync(OUT, { recursive: true });

const CONFIGS = [
  { name: "desk-light", lang: "fr", viewport: { width: 1440, height: 900 }, colorScheme: "light" },
  { name: "desk-dark", lang: "en", viewport: { width: 1440, height: 900 }, colorScheme: "dark" },
  { name: "m360-light", lang: "fr", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark", lang: "en", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
].filter((c) => !ONLY || c.name === ONLY);

const TEXT = {
  fr: { title: "Console du propriétaire", bad: "Ce n'est pas le code d'administration.", users: "Comptes", requests: "Demandes", keys: "Clés API", webinar: "Webinaire", pro: "passe en Premium", approved: "acceptée", refused: "refusée", revoked: "révoquée", deleted: "Compte supprimé.", mismatch: "L'adresse ne correspond pas.", off: "Les comptes sont désactivés", export: "Exporter en CSV", granted: "peut installer Bird local", undo: "Annuler", undone: "Annulé", remove: "Retirer", removed: "Bird local retiré", allowed: "Autorisé", stays: "restent révoquées" },
  en: { title: "Owner's console", bad: "This is not the admin code.", users: "Accounts", requests: "Requests", keys: "API keys", webinar: "Webinar", pro: "is now on Premium", approved: "accepted", refused: "refused", revoked: "revoked", deleted: "Account deleted.", mismatch: "The address does not match.", off: "Accounts are off", export: "Export as CSV", granted: "may install Bird local", undo: "Undo", undone: "Undone", remove: "Remove", removed: "Bird local removed", allowed: "Allowed", stays: "stay revoked" },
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
const post = (p) =>
  new Promise((resolve) => {
    const req = http.request(BASE + p, { method: "POST", headers: { "Content-Type": "application/json" } }, (res) => (res.resume(), res.on("end", resolve)));
    req.end("{}");
  });
const noScroll = (page) =>
  page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 0.5);
const shot = (page, file) => page.screenshot({ path: path.join(OUT, file), fullPage: true });
const toast = (page) => page.locator("#toast").innerText();

async function journey(browser, cfg) {
  await post("/__test/reset");
  const { name, lang, ...options } = cfg;
  const T = TEXT[lang];
  const context = await browser.newContext(options);
  const page = await context.newPage();
  const errors = [];
  const third = [];
  page.on("console", (m) => m.type() === "error" && !/status of (4\d\d)/.test(m.text()) && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("request", (r) => !r.url().startsWith(BASE) && !/^(data|blob):/.test(r.url()) && third.push(r.url()));
  page.on("dialog", (d) => d.accept());
  await page.addInitScript((l) => localStorage.setItem("bird.prefs", JSON.stringify({ lang: l })), lang);
  console.log(`\n[${name}]`);

  await page.goto(BASE + "/admin");
  await page.waitForSelector("#admin-code");
  check((await page.locator("h1").innerText()) === T.title, "the sign-in card");
  check(await page.evaluate(() => document.activeElement?.id === "admin-code"), "the code field has the focus");
  check(await page.locator("#btn-logout").isHidden(), "no « sign out » before signing in");
  await shot(page, `admin-signin-${name}.png`);
  await page.fill("#admin-code", "not-the-code-at-all");
  await page.keyboard.press("Enter");
  await page.waitForSelector("#signin-error:not([hidden])");
  const said = await page.locator("#signin-error").innerText();
  check(said === T.bad, `a wrong code: an inline error (${said})`);
  await page.fill("#admin-code", CODE);
  await page.keyboard.press("Enter");
  await page.waitForSelector(".stats .stat");
  await page.waitForSelector("#panel table, #panel .empty");
  check((await page.locator(".stats .stat").count()) === 5, "five counts at the top");
  check((await page.locator(".note").innerText()).startsWith(T.off), "accounts are off: said once, calmly");
  check((await page.locator("#panel tbody tr").count()) === 4, "four accounts listed");
  check(await noScroll(page), "no horizontal scroll (accounts)");
  // one row of tabs; on a phone it scrolls sideways (audit 4), so only the chosen tab must be whole on screen
  const tabsRow = await page.evaluate(() => {
    const list = document.querySelector(".tabs").getBoundingClientRect();
    const tabs = [...document.querySelectorAll(".tab")].map((b) => b.getBoundingClientRect());
    const on = document.querySelector('.tab[aria-selected="true"]').getBoundingClientRect();
    return { rows: new Set(tabs.map((r) => Math.round(r.top))).size, whole: on.left >= list.left - 0.5 && on.right <= list.right + 0.5 };
  });
  check(tabsRow.rows === 1 && tabsRow.whole, `the tabs are one row, the chosen one whole (${JSON.stringify(tabsRow)})`);
  if (cfg.isMobile) {
    const stats = await page.evaluate(() => Math.round(document.querySelector(".stats").getBoundingClientRect().height));
    check(stats <= 64, `the counts are one compact strip on a phone (${stats} px)`);
    const card = await page.evaluate(() => Math.round(document.querySelector("#panel tbody tr").getBoundingClientRect().height));
    check(card <= 260, `an account card is short: address, one line, the actions (${card} px)`);
  }
  await shot(page, `admin-users-${name}.png`);

  // The fake store lacks the subscriptions RPC. Its failure must not expose a tier selector.
  check(await page.locator("#panel p[role=status]").isVisible(), "unavailable catalogue announced");
  check((await page.locator("#panel tbody select, #panel tbody .sub-user").count()) === 0, "tiers are read-only when the catalogue is unavailable");
  check((await page.locator("#panel tbody tr").first().locator("td").nth(2).innerText()).trim().length > 0, "the current tier is still visible");

  // Exercise old servers too. Strip just the capability flag. Requests, account changes and undo
  // still run on the local test server with its real API and fake in-memory store.
  const people = /\/api\/admin\/users(?:\?|$)/;
  await page.route(people, async route => {
    const response = await route.fetch();
    const json = await response.json();
    check(json.subscriptions === false, "the server reports the catalogue as unavailable");
    delete json.subscriptions;
    await route.fulfill({ response, json });
  });
  // search
  await page.fill("#q-users", "domi");
  await page.waitForFunction(() => document.querySelectorAll("#panel tbody tr").length === 1);
  check(true, "search narrows to one person");
  await page.fill("#q-users", "");
  await page.waitForFunction(() => document.querySelectorAll("#panel tbody tr").length === 4);

  // tier
  const farid = page.locator("#panel tbody tr", { hasText: "farid@example.org" });
  await farid.locator("select").selectOption("pro");
  await page.waitForFunction((x) => document.getElementById("toast").textContent.includes(x), T.pro);
  check((await toast(page)).includes(T.pro), "tier changed, with a toast");
  await page.click(`#toast .toast-act`);
  await page.waitForFunction((x) => document.getElementById("toast").textContent.includes(x), T.undone);
  await page.waitForFunction(() => [...document.querySelectorAll("#panel tbody tr")].some((r) => r.textContent.includes("farid") && r.querySelector("select").value === "free"));
  check(true, "« Annuler » in the toast puts the plan back");
  await page.unroute(people);
  // Bird local: a badge for the state, a quiet button for the action
  await farid.locator(".beta-cell button").click();
  await page.waitForFunction((x) => document.getElementById("toast").textContent.includes(x), T.granted);
  await page.waitForFunction(() => [...document.querySelectorAll("#panel tbody tr")].some((r) => r.textContent.includes("farid") && r.querySelector(".state-on")));
  check(true, "Bird local granted from the row");
  check(await page.evaluate(() => document.querySelector("#panel tbody tr .state-on")?.tagName === "SPAN"), `« ${T.allowed} » is a badge, not a button`);
  await page.waitForFunction(() => !document.querySelector("#panel[aria-busy]"));
  await farid.getByRole("button", { name: new RegExp(T.remove) }).click();
  await page.waitForSelector("dialog.dialog[open]");
  check(await page.evaluate(() => document.activeElement?.closest("dialog") && !document.activeElement.classList.contains("btn-danger")), "removing asks first; the focus is on « Annuler », never on the action");
  await shot(page, `admin-beta-confirm-${name}.png`);
  await page.keyboard.press("Escape");
  await sleep(200);
  check(await page.evaluate(() => [...document.querySelectorAll("#panel tbody tr")].some((r) => r.textContent.includes("farid") && r.querySelector(".state-on"))), "Escape: nothing removed");
  await farid.getByRole("button", { name: new RegExp(T.remove) }).click();
  await page.click("dialog.dialog[open] .btn-danger");
  await page.waitForFunction((x) => document.getElementById("toast").textContent.includes(x), T.removed);
  await page.waitForFunction(() => ![...document.querySelectorAll("#panel tbody tr")].some((r) => r.textContent.includes("farid") && r.querySelector(".state-on")));
  await page.click(`#toast .toast-act`);
  await page.waitForFunction(() => [...document.querySelectorAll("#panel tbody tr")].some((r) => r.textContent.includes("farid") && r.querySelector(".state-on")));
  check(true, "removed after the dialog, then « Annuler » gives it back");
  await page.waitForFunction((x) => document.getElementById("toast").textContent.includes(x), T.stays);
  check(true, "the undo toast says the removed installs stay revoked (never « as before »)");

  // tabs by keyboard
  await page.waitForFunction(() => !document.querySelector("#panel[aria-busy]"));
  await sleep(300);
  await page.focus("#tab-users");
  await page.keyboard.press("ArrowRight");
  await page.waitForSelector("#panel .reqs, #panel .empty");
  check(await page.evaluate(() => document.activeElement?.id === "tab-requests"), "arrow keys move between tabs");
  await page.waitForSelector("#req-beta");
  check((await page.locator(".req").count()) === 2, "two pending requests (Bird local, API)");
  await shot(page, `admin-requests-${name}.png`);
  await page.locator(".req", { hasText: "dominique" }).getByRole("button", { name: /dominique/ }).last().click();
  await page.waitForFunction((x) => document.getElementById("toast").textContent.includes(x), T.approved);
  check(true, "a Bird local request accepted");
  await page.waitForFunction(() => document.querySelectorAll(".req").length === 1);
  await page.locator(".req").getByRole("button").first().click();
  await page.waitForFunction((x) => document.getElementById("toast").textContent.includes(x), T.refused);
  await page.waitForFunction(() => document.querySelectorAll(".req").length === 0);
  check(true, "an API request refused; both lists empty");
  check(await noScroll(page), "no horizontal scroll (requests)");

  // keys
  await page.click("#tab-keys");
  await page.waitForSelector("#panel table");
  await shot(page, `admin-keys-${name}.png`);
  await page.locator("#panel tbody tr").first().locator(".btn-danger-quiet").click();
  await page.waitForSelector("dialog.dialog[open]");
  check(true, "revoking a key asks in a dialog (no window.confirm)");
  await page.click("dialog.dialog[open] .btn-danger");
  await page.waitForFunction((x) => document.getElementById("toast").textContent.includes(x), T.revoked);
  await page.waitForSelector("#panel .state-revoked");
  check(true, "the key is revoked");

  // webinar
  await page.click("#tab-webinar");
  await page.waitForSelector("#panel table");
  check((await page.locator("#panel tbody tr").count()) === 2, "two webinar sign-ups");
  const href = await page.locator("#panel a.btn").getAttribute("href");
  check(href === "/api/admin/webinar.csv" && (await page.locator("#panel a.btn").innerText()) === T.export, "the CSV export link");
  const csv = await page.evaluate(() => fetch("/api/admin/webinar.csv").then((r) => r.text()));
  check(csv.includes("ana@ville.example") && csv.split("\r\n")[0].endsWith("created_at"), "the CSV holds the sign-ups");
  check(await noScroll(page), "no horizontal scroll (webinar)");
  await shot(page, `admin-webinar-${name}.png`);

  // delete
  await page.click("#tab-users");
  await page.waitForSelector("#panel tbody tr");
  await page.locator("#panel tbody tr", { hasText: "eve.lefebvre" }).locator(".btn-danger-quiet").click();
  await page.waitForSelector("#dlg-delete[open]");
  check(await page.evaluate(() => document.activeElement?.id === "dlg-delete-input"), "the dialog focuses the address field");
  await page.fill("#dlg-delete-input", "someone@else.example");
  await page.click("#dlg-delete-go");
  await page.waitForSelector("#dlg-delete-error:not([hidden])");
  check((await page.locator("#dlg-delete-error").innerText()) === T.mismatch, "a wrong address: refused");
  await shot(page, `admin-delete-${name}.png`);
  await page.fill("#dlg-delete-input", "eve.lefebvre@entreprise-avec-un-nom-long.example");
  await page.click("#dlg-delete-go");
  await page.waitForFunction((x) => document.getElementById("toast").textContent.includes(x), T.deleted);
  await page.waitForFunction(() => document.querySelectorAll("#panel tbody tr").length === 3);
  check(true, "the account is deleted");

  // sign out
  await page.click("#btn-logout");
  await page.waitForSelector("#admin-code");
  const after = await page.evaluate(() => fetch("/api/admin/overview").then((r) => r.status));
  check(after === 401, "signed out: the data is closed");

  check(errors.length === 0, `no script or CSP error ${errors.join(" | ")}`);
  check(third.length === 0, `no third party ${third.join(" ")}`);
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
