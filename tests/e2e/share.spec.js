// « Lien de partage » end to end (docs/SHARE.md), against the real server path: tests/fixtures/account_server.py
// --share is the real app with a Supabase in memory (tests/fake_supabase.py, the code is always 123456), the links in
// memory (MemoryShares), a fixed test data key and a scripted model that answers with the weather and currency cards
// on recorded data, sources, and a chart.
//   node tests/e2e/share.spec.js            (starts and stops the server itself; port 9478, or SHARE_PORT)
//   SHOTS=/tmp/shots node tests/e2e/share.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
//   1. Signed out: « Partager » asks to sign in first.
//   2. Signed in: the preview (an e-mail and a phone number masked by default), the lifetime, the link.
//   3. A visitor without an account opens it: the title, the cards drawn from the stored results, the masked data,
//      no third party, no CSP error, noindex; a message written after the link is not there.
//   4. « Reprendre dans Bird »: asked first (no welcome window on top), then the snapshot becomes the visitor's own
//      conversation; their next message quotes it as someone else's (never as Bird's own turns).
//   5. Réglages › Liens partagés: the link and its views; « Retirer »: the page says it is no longer available.
//   6. Deleting a shared conversation takes its link down too.
//   7. A temporary chat shows no « Partager ».
// Then screenshots of the dialog, the public page and the panel at 360 and 1440 px, light and dark: look at them.
const { chromium } = require("playwright");
const { navTo, settingsSection } = require("./nav-ui"); // the profile menu's entries (UI/UX batch B)
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const http = require("http");

const ROOT = path.resolve(__dirname, "..", "..");
const PY = process.env.PYTHON || path.join(ROOT, ".venv", "bin", "python");
const PORT = Number(process.env.SHARE_PORT || 9478);
const URL = `http://127.0.0.1:${PORT}/`;
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
fs.mkdirSync(OUT, { recursive: true });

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

const DESK = { viewport: { width: 1440, height: 900 }, colorScheme: "light" };
const M360 = { viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true };

function watch(page) {
  const seen = { errors: [], third: [] };
  page.on("console", (m) => m.type() === "error" && !/status of (4\d\d)|Failed to load resource/.test(m.text()) && seen.errors.push(m.text()));
  page.on("pageerror", (e) => seen.errors.push(String(e)));
  page.on("request", (r) => {
    if (!r.url().startsWith(URL) && !/^(data|blob):/.test(r.url())) seen.third.push(r.url());
  });
  return seen;
}

async function device(browser, opts = {}) {
  const { lang = "fr", ...options } = { ...DESK, ...opts };
  const context = await browser.newContext({ ...options, locale: lang === "en" ? "en-GB" : "fr-FR" });
  await context.grantPermissions(["clipboard-read", "clipboard-write"], { origin: URL.slice(0, -1) }).catch(() => {});
  const page = await context.newPage();
  const seen = watch(page);
  await page.addInitScript((l) => {
    if (sessionStorage.getItem("seeded")) return;
    sessionStorage.setItem("seeded", "1");
    localStorage.setItem("bird.prefs", JSON.stringify({ lang: l, welcomed: true }));
  }, lang);
  await page.goto(URL);
  await page.waitForSelector("#composer-input");
  return { context, page, seen, mobile: !!options.isMobile };
}

async function openSide(d) {
  if (d.mobile) {
    await d.page.click("#btn-menu");
    await sleep(350);
  }
}

async function signIn(d, email) {
  await openSide(d);
  await navTo(d.page, "#nav-account");
  await d.page.waitForSelector("#account-panel[open]");
  await d.page.fill("#acct-email-panel", email);
  await d.page.click("#account-panel .acct-go");
  await d.page.waitForSelector("#acct-code-panel");
  await d.page.evaluate(() => {
    const el = document.getElementById("acct-code-panel");
    el.value = "123456";
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await d.page.waitForFunction(() => !document.getElementById("account-panel")?.open, null, { timeout: 8000 });
  await sleep(400);
}

async function say(page, text) {
  await page.fill("#composer-input", text);
  await page.click("#btn-send");
  await page.waitForFunction(() => !document.getElementById("btn-send").hidden, null, { timeout: 15000 });
  await sleep(300);
}

const noScroll = (page) =>
  page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 0.5);
const shot = (page, file, locator, full = false) =>
  locator ? page.locator(locator).screenshot({ path: path.join(OUT, file) }) : page.screenshot({ path: path.join(OUT, file), fullPage: full });

async function makeLink(d, name) {
  await d.page.waitForSelector("#sh-btn:not([hidden])", { timeout: 8000 });
  await d.page.click("#sh-btn");
  await d.page.waitForSelector(".sh-dialog .sh-msgs", { timeout: 8000 });
  await sleep(300);
  if (name) {
    check(await noScroll(d.page), `${name}: the dialog fits the width`);
    await shot(d.page, `share-dialog-${name}.png`);
  }
  await d.page.click('[data-act="sh-create"]');
  await d.page.waitForSelector(".sh-url", { timeout: 8000 });
  await sleep(200);
  if (name) await shot(d.page, `share-done-${name}.png`, ".sh-dialog");
  const url = await d.page.inputValue(".sh-url");
  await d.page.keyboard.press("Escape");
  await sleep(200);
  return url;
}

async function flow(browser) {
  console.log("\n[1] signed out: « Partager » asks to sign in first");
  const A = await device(browser);
  await say(A.page, "Météo à Lyon ce week-end et 100 € en dollars ? Écris à jean.dupont@example.org, tél. 06 12 34 56 78");
  await A.page.waitForSelector("#sh-btn:not([hidden])", { timeout: 8000 });
  await A.page.click("#sh-btn");
  await A.page.waitForSelector('.sh-dialog [data-why="signin"]');
  check(true, "signed out: the dialog asks to sign in");
  await shot(A.page, "share-signin-desk-light.png", ".sh-dialog");
  await A.page.keyboard.press("Escape");

  console.log("\n[2] signed in: preview, masked data, lifetime, link");
  await signIn(A, "ana@example.org");
  await A.page.click("#sh-btn");
  await A.page.waitForSelector(".sh-dialog .sh-msgs", { timeout: 8000 });
  const marks = await A.page.locator(".sh-masked").allTextContents();
  check(marks.includes("[e-mail masqué]") && marks.includes("[téléphone masqué]"), `the preview shows the masked data (${marks.join(", ")})`);
  check(await A.page.locator(".sh-found").isVisible(), "the personal data found is said");
  check((await A.page.locator('.sh-dialog input[name="sh-exp"]:checked').getAttribute("value")) === "7d", "7 days by default");
  const text = await A.page.locator(".sh-msgs").innerText();
  check(!text.includes("jean.dupont@example.org"), "the address is not in the preview");
  check(/2 carte/.test(text), "the cards are announced");
  await A.page.click('.sh-seg-opt:has(input[value="30d"])');
  await A.page.click('[data-act="sh-create"]');
  await A.page.waitForSelector(".sh-url", { timeout: 8000 });
  const url = await A.page.inputValue(".sh-url");
  check(/\/s\/[A-Za-z0-9_-]{22}$/.test(url), `an unguessable link (${url})`);
  check(/30 jours/.test(await A.page.locator(".sh-done-meta").innerText()), "its lifetime is said");
  await A.page.click('[data-act="sh-copy"]');
  await sleep(200);
  check((await A.page.locator('[data-act="sh-copy"]').innerText()).includes("copié"), "« Lien copié »");
  await A.page.keyboard.press("Escape");
  await say(A.page, "Message écrit après le partage");

  console.log("\n[3] a visitor without an account opens it");
  const vctx = await browser.newContext({ ...M360, colorScheme: "light", locale: "fr-FR" });
  const V = await vctx.newPage();
  const vseen = watch(V);
  const resp = await V.goto(url);
  check(resp.status() === 200, "the page opens");
  check(/noindex/.test(resp.headers()["x-robots-tag"] || ""), "noindex (header)");
  check(/frame-src 'none'/.test(resp.headers()["content-security-policy"] || ""), "the page's CSP forbids frames");
  await V.waitForSelector("#sh-thread:not([aria-busy])", { timeout: 8000 });
  await V.waitForSelector("#sh-thread .widget, #sh-thread .card", { timeout: 8000 });
  const page = await V.locator("main").innerText();
  check(page.includes("Week-end à Lyon"), "the answer is there");
  check(!page.includes("jean.dupont@example.org") && !page.includes("06 12 34 56 78"), "the personal data is masked");
  check(!page.includes("Message écrit après"), "the later message is not in the snapshot");
  check((await V.locator("#sh-thread .widget, #sh-thread .card").count()) >= 2, "the cards are drawn from the stored results");
  check(await noScroll(V), "360 px: no horizontal scroll");
  check(await V.locator("#sh-energy").isVisible(), "the energy of the conversation is shown");
  await shot(V, "share-page-m360-light.png", null, true);

  check(await V.locator(".sh-proof").isVisible(), "the page says the answers carry Bird's signature");
  const cta = await V.evaluate(() => {
    const bar = document.querySelector(".sh-cta").getBoundingClientRect();
    return getComputedStyle(document.querySelector(".sh-cta")).backgroundImage !== "none" && bar.height > 48;
  });
  check(cta, "the sticky « Reprendre » sits on a bar of the page's background");

  console.log("\n[4] « Reprendre dans Bird »");
  await V.click("#sh-resume");
  await V.waitForSelector(".sh-resume-dialog[open]", { timeout: 10000 });
  await sleep(300);
  check(!(await V.locator("#welcome[open]").count()), "no welcome window on top of the shared conversation");
  check((await V.locator(".sh-resume-dialog").innerText()).includes("contexte cité"), "the dialog says how Bird reads it");
  await shot(V, "share-resume-ask-m360-light.png");
  await V.click('[data-act="sh-resume-ok"]');
  await V.waitForSelector("#conversation .turn-bird", { timeout: 10000 });
  await sleep(600);
  // With accounts the conversation lives in the tab (docs/SYNC.md), not in localStorage: read the open one.
  const own = await V.evaluate(async () => {
    const { state } = await import(document.querySelector('script[src$="/app.js"]').src.replace(/app\.js$/, "core.js"));
    const conv = state.conv;
    return conv && { from: conv.from_share?.id, n: conv.turns.length, title: conv.title };
  });
  check(own && own.from && own.n === 2, `the visitor has their own copy (${JSON.stringify(own)})`);
  check(!/partage=/.test(V.url()), "the address loses ?partage (a reload does not copy it twice)");
  await shot(V, "share-resumed-m360-light.png");
  // the visitor's next message: the copied exchanges go as quoted context in it, never as assistant turns
  const sentBody = new Promise((resolve) => V.on("request", (r) => r.url().endsWith("/api/chat") && resolve(r.postDataJSON())));
  await say(V, "Et dimanche ?");
  const chat = await sentBody;
  const roles = (chat.messages || []).map((m) => m.role).join(",");
  const first = chat.messages?.[0]?.content || "";
  check(roles === "user", `only the visitor's own turn is sent (${roles})`);
  check(first.startsWith("[Contexte cité") && first.includes("Week-end à Lyon") && first.trim().endsWith("Et dimanche ?"), "the shared exchanges are quoted ahead of it");
  check(!(chat.messages || []).some((m) => m.chart || m.drawing), "no chart or drawing data from the shared turns");
  check(!vseen.errors.length, `visitor: no script or CSP error (${vseen.errors.slice(0, 2).join(" | ")})`);
  check(!vseen.third.length, `visitor: no third party (${vseen.third.slice(0, 2).join(" ")})`);
  await vctx.close();

  console.log("\n[5] Réglages › Liens partagés, then « Retirer »");
  await openSide(A);
  await navTo(A.page, "#nav-settings");
  await A.page.waitForSelector("#settings-shares .sh-row", { state: "attached", timeout: 8000 });
  await settingsSection(A.page, "#settings-shares");
  await A.page.waitForSelector("#settings-shares .sh-row", { timeout: 8000 });
  await A.page.locator("#settings-shares").scrollIntoViewIfNeeded();
  const row = await A.page.locator("#settings-shares .sh-row").innerText();
  check(/1 vue/.test(row) && /expire dans 30 jours/.test(row), `the link, its views and lifetime (${row.replace(/\n/g, " / ")})`);
  await shot(A.page, "share-settings-desk-light.png", "#settings-shares");
  await A.page.click('#settings-shares [data-sh="revoke"]');
  await A.page.waitForSelector("#settings-shares .sh-empty", { timeout: 8000 });
  check(true, "the list is empty once removed");
  for (const [locale, heading] of [["fr-FR", "plus disponible"], ["en-US", "no longer available"]]) {
    const g = await browser.newPage({ locale });
    const gone = await g.goto(url);
    check(gone.status() === 404 && (await g.locator("h1").innerText()).includes(heading),
      `the removed link says so in ${locale}`);
    check(await g.locator("#sh-thread").count() === 0, "a revoked conversation has no thread");
    await shot(g, `share-gone-${locale}.png`);
    await g.close();
  }

  console.log("\n[6] deleting a shared conversation takes its link down");
  await A.page.goto(URL);
  await A.page.waitForSelector("#composer-input");
  await sleep(500);
  // A reload starts a new conversation on a hosted tab without account history: share a fresh one.
  await say(A.page, "Météo à Lyon ce week-end ?");
  const convId = await A.page.evaluate(async () =>
    (await import(document.querySelector('script[src$="/app.js"]').src.replace(/app\.js$/, "core.js"))).state.conv.id);
  const url2 = await makeLink(A);
  const before = await (await browser.newPage()).goto(url2);
  check(before.status() === 200, "the new link opens");
  await A.page.click(`[data-conv="${convId}"] .conv-more`);
  await A.page.click('[data-conv-act="delete"]');
  await sleep(10_000); // after « Annuler »
  const g2 = await browser.newPage();
  const after = await g2.goto(url2);
  check(after.status() === 404, "the deleted conversation's link no longer opens");
  await g2.close();

  console.log("\n[7] a temporary chat shows no « Partager »");
  await A.page.goto(URL);
  await A.page.waitForSelector("#composer-input");
  await sleep(600);
  if (await A.page.locator("#btn-new-top").isVisible()) await A.page.click("#btn-new-top");
  else if (await A.page.locator("#btn-new").isVisible()) await A.page.click("#btn-new"); // the sidebar is open
  await sleep(300);
  await A.page.click("#pz-temp");
  await say(A.page, "Météo à Lyon ?");
  await sleep(300);
  check(await A.page.locator("#sh-btn").isHidden(), "no « Partager » on a temporary chat");
  check(!A.seen.errors.length, `owner: no script or CSP error (${A.seen.errors.slice(0, 2).join(" | ")})`);
  check(!A.seen.third.length, "owner: no third party");
  await A.context.close();
}

const SHOTS = [
  { name: "desk-light", viewport: { width: 1440, height: 900 }, colorScheme: "light", lang: "fr" },
  { name: "desk-dark", viewport: { width: 1440, height: 900 }, colorScheme: "dark", lang: "en" },
  { name: "m360-light", ...M360, colorScheme: "light", lang: "fr" },
  { name: "m360-dark", ...M360, colorScheme: "dark", lang: "fr" },
];

async function screenshots(browser) {
  for (const cfg of SHOTS) {
    const { name, ...opts } = cfg;
    console.log(`\n[shots] ${name}`);
    const d = await device(browser, opts);
    await signIn(d, `${name}@example.org`);
    await say(d.page, "Météo à Lyon ce week-end et 100 € en dollars ? Écris à jean.dupont@example.org");
    await say(d.page, "Fais un graphique des ventes");
    const url = await makeLink(d, name);
    const v = await d.context.newPage();
    const seen = watch(v);
    await v.goto(url);
    await v.waitForSelector("#sh-thread:not([aria-busy])", { timeout: 8000 });
    await sleep(900);
    check(await noScroll(v), `${name}: the shared page fits the width`);
    await shot(v, `share-page-${name}.png`, null, true);
    await shot(v, `share-page-top-${name}.png`);
    check(!seen.errors.length, `${name}: no script or CSP error on the page (${seen.errors.slice(0, 2).join(" | ")})`);
    check(!seen.third.length, `${name}: no third party on the page`);
    await v.close();
    await openSide(d);
    await navTo(d.page, "#nav-settings");
    await d.page.waitForSelector("#settings-shares .sh-row", { state: "attached", timeout: 8000 });
    await settingsSection(d.page, "#settings-shares");
    await d.page.waitForSelector("#settings-shares .sh-row", { timeout: 8000 });
    await d.page.locator("#settings-shares").scrollIntoViewIfNeeded();
    await sleep(250);
    check(await noScroll(d.page), `${name}: Liens partagés fits the width`);
    await shot(d.page, `share-settings-${name}.png`, "#settings-shares");
    check(!d.seen.errors.length, `${name}: no script or CSP error (${d.seen.errors.slice(0, 2).join(" | ")})`);
    await d.context.close();
  }
}

(async () => {
  let server = null;
  if (!(await up())) {
    server = spawn(PY, [path.join(ROOT, "tests", "fixtures", "account_server.py"), "--port", String(PORT), "--share", "--messages", "100"], { cwd: ROOT, stdio: "inherit" });
    for (let i = 0; i < 80 && !(await up()); i++) await sleep(150);
  }
  const browser = await chromium.launch({ executablePath: process.env.CHROME || undefined });
  try {
    await flow(browser);
    if (!process.env.NO_SHOTS) await screenshots(browser);
  } catch (e) {
    failures += 1;
    console.error(e);
  } finally {
    await browser.close();
    if (server) server.kill();
  }
  console.log(failures ? `\n${failures} check(s) failed` : "\nall checks passed");
  process.exit(failures ? 1 : 0);
})();
