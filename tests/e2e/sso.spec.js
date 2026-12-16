// Sign-in with Google / Microsoft, end to end (docs/SSO.md), against the real server path:
// tests/fixtures/account_server.py --sso google,azure (0.01 credit a day without an account, Supabase in memory).
//   node tests/e2e/sso.spec.js                 (starts and stops the servers itself; isolated ports, or SSO_PORT and SSO_PORT+1)
//   SHOTS=/tmp/shots ONLY=desk-light node tests/e2e/sso.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks, at 360 px and 1440 px, light and dark, French and English:
//   - SSO only (no email): the panel and the wall show « Continuer avec Google / Microsoft », no email field;
//   - the buttons are links to Bird's own server (/api/auth/sso/…), real top-level navigations;
//   - a full trip: Bird's server → « Supabase » (the consent screen played by the fixture) → the callback → signed in,
//     the message kept in the box goes at once, « ?signin=ok » removed from the address, the provider's name and
//     « Connecté avec Google » shown. Playwright calls a route only for the FIRST URL of a redirect chain, so the 302
//     from /api/auth/sso/google to Supabase would reach the real network: the click is checked on its own (href,
//     aria-busy, the kept draft), then the authorize hop is made by hand (page.request, no redirect followed) and the
//     browser goes to redirect_to with the code, as Supabase would send it;
//   - a cancelled consent, an address the provider did not verify: back on the page, a calm sentence where the
//     buttons are (no session for the unverified address);
//   - SSO and email together: the buttons, « ou avec votre adresse e-mail », the field.
// No CSP or script error, no fetch to a third party, no horizontal scroll. Screenshots: look at them.
const { chromium } = require("playwright");
const { navTo } = require("./nav-ui"); // the profile menu's entries (UI/UX batch B)
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const http = require("http");

const ROOT = path.resolve(__dirname, "..", "..");
const PY = process.env.PYTHON || path.join(ROOT, ".venv", "bin", "python");
let PORT, PORT_BOTH;
const base = (port) => `http://127.0.0.1:${port}/`;
const SUPABASE = "https://fake-project.supabase.co";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
fs.mkdirSync(OUT, { recursive: true });

const CONFIGS = [
  { name: "desk-light", lang: "fr", viewport: { width: 1440, height: 900 }, colorScheme: "light" },
  { name: "desk-dark", lang: "en", viewport: { width: 1440, height: 900 }, colorScheme: "dark" },
  { name: "m360-light", lang: "fr", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark", lang: "fr", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
].filter((c) => !ONLY || c.name === ONLY);

const TEXT = {
  fr: { google: "Continuer avec Google", ms: "Continuer avec Microsoft", or: "ou avec votre adresse e-mail", welcome: "Bienvenue ! Votre message est parti.", cancelled: "Connexion annulée", unverified: "pas confirmé votre adresse", fine: "votre nom et votre e-mail à Bird, jamais votre mot de passe", via: "Connecté avec Google" },
  en: { google: "Continue with Google", ms: "Continue with Microsoft", or: "or with your email address", welcome: "Welcome! Your message is on its way.", cancelled: "Sign-in cancelled", unverified: "not confirmed your email address", fine: "your name and email with Bird, never your password", via: "Signed in with Google" },
};

let failures = 0;
const check = (cond, what) => {
  if (!cond) {
    failures += 1;
    console.error(`  FAILED  ${what}`);
  } else console.log(`  ok  ${what}`);
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const up = (port) =>
  new Promise((resolve) => {
    http.get(base(port) + "api/health", (res) => (res.resume(), resolve(res.statusCode === 200))).on("error", () => resolve(false));
  });
const post = (port, p, body) =>
  new Promise((resolve, reject) => {
    const data = JSON.stringify(body);
    const req = http.request(base(port) + p.slice(1), { method: "POST", headers: { "Content-Type": "application/json", "Content-Length": Buffer.byteLength(data) } }, (res) => {
      let text = "";
      res.on("data", (c) => (text += c));
      res.on("end", () => resolve(JSON.parse(text)));
    });
    req.on("error", reject);
    req.end(data);
  });

async function open(browser, cfg, port, consent = "accept") {
  const { name, lang, ...options } = cfg;
  const URL = base(port);
  const context = await browser.newContext(options);
  // nothing may leave for Supabase or a provider from the browser: a request there is a failure of the test itself
  await context.route(`${SUPABASE}/**`, (route) => route.abort());
  const page = await context.newPage();
  const seen = { chats: 0, errors: [], third: [], nav: [], drafts: [], turns: [] };
  // Even a regression in the event listener cannot follow a provider redirect.
  await page.route(u => /^\/api\/auth\/sso\/(google|azure)$/.test(u.pathname), route => route.abort());
  page.on("console", (m) => m.type() === "error" && !/status of (4\d\d)/.test(m.text()) && seen.errors.push(m.text()));
  page.on("pageerror", (e) => seen.errors.push(String(e)));
  page.on("request", (r) => {
    if (r.url() === URL + "api/chat" && r.method() === "POST") {
      seen.chats += 1;
      seen.turns.push(r.postDataJSON().messages);
    }
    if (r.url().startsWith(URL + "api/auth/sso/draft")) seen.drafts.push(r.postDataJSON());
    if (r.isNavigationRequest()) seen.nav.push(r.url());
    else if (!r.url().startsWith(URL) && !/^(data|blob):/.test(r.url()) && !r.url().startsWith("http://127.0.0.1:8765")) seen.third.push(r.url());
  });
  await page.addInitScript(([l, origin]) => location.origin === origin && localStorage.setItem("bird.prefs", JSON.stringify({ lang: l, welcomed: true })), [lang, URL.slice(0, -1)]);
  await page.goto(URL);
  await page.waitForSelector("#composer-input");
  await page.waitForFunction(() => !!document.querySelector(".dock-note")?.textContent.trim());
  await page.waitForSelector("#nav-account", { state: "attached" }); // the late modules are in: the app is ready
  return { context, page, seen, T: TEXT[lang], name, mobile: !!cfg.isMobile, URL, port, consent };
}

/** The click on « Continuer avec … »: its own checks, with the navigation held back (the element's handler runs). */
async function clickHeld(s, id) {
  await s.page.evaluate(() => document.addEventListener("bird:sso-ready", e => {
    e.preventDefault();
    window.held = true;
  }, { once: true }));
  await s.page.click(`#${id}`);
  await s.page.waitForFunction(() => window.held === true, null, { timeout: 10000 });
  return s.page.evaluate((x) => {
    const a = document.getElementById(x);
    return { busy: a.getAttribute("aria-busy"), label: a.querySelector(".acct-sso-label").textContent,
      href: a.getAttribute("href"), tab: sessionStorage.getItem("bird.signin.tab"),
      store: JSON.stringify([localStorage, sessionStorage]) };
  }, id);
}

/** The trip the browser would make: Bird's server (302, read by hand) → « Supabase » consent → redirect_to + code. */
async function trip(s, href, name) {
  const r = await s.page.request.get(s.URL.slice(0, -1) + href, { maxRedirects: 0 });
  const to = new globalThis.URL(r.headers().location || "");
  const back = to.searchParams.get("redirect_to");
  let target;
  if (s.consent === "cancel") target = `${back}&error=access_denied&error_description=denied`;
  else {
    const { code } = await post(s.port, "/__test/consent", { email: `${s.name}@example.org`, challenge: to.searchParams.get("code_challenge"),
      provider: to.searchParams.get("provider"), verified: s.consent !== "unverified", ...(name ? { name } : {}) });  // prettier-ignore
    target = `${back}&code=${encodeURIComponent(code)}`;
  }
  await s.page.goto(target);
  return { status: r.status(), location: `${to.origin}${to.pathname}`, provider: to.searchParams.get("provider") };
}

async function say(page, text) {
  const before = await page.locator(".turn-user").count();
  await page.fill("#composer-input", text);
  await page.click("#btn-send");
  await page.waitForFunction((n) => document.querySelectorAll(".turn-user").length > n, before, { timeout: 15000 });
  await page.waitForFunction(() => !document.getElementById("btn-send").hidden, null, { timeout: 15000 });
  await sleep(120);
}
const shot = (page, file) => page.screenshot({ path: path.join(OUT, file) });
const noScroll = (page) =>
  page.evaluate(() =>
    document.documentElement.scrollWidth <= document.documentElement.clientWidth &&
    [...document.querySelectorAll("#account-wall:not([hidden]) *, #account-panel[open] *")].every((el) => el.getBoundingClientRect().right <= window.innerWidth + 0.5),
  );
const toastText = (page) => page.evaluate(() => [...document.querySelectorAll("#toasts .toast")].map((t) => t.textContent.replace(/[\u00a0\u202f]/g, " ")).join(" | "));

async function openPanel(s) {
  if (s.mobile) {
    await s.page.click("#btn-menu");
    await sleep(350);
  }
  await navTo(s.page, "#nav-account");
  await s.page.waitForSelector("#account-panel[open]");
  await sleep(300);
}

async function ssoOnly(browser, cfg) {
  const s = await open(browser, cfg, PORT);
  const { page, T, name, seen } = s;
  console.log(`\n[${name}] SSO only: the panel, the wall, a full trip`);
  await openPanel(s);
  const panel = page.locator("#account-panel");
  const words = await panel.innerText();
  check(words.includes(T.google) && words.includes(T.ms), "the panel: « Continuer avec Google / Microsoft »");
  check(!(await page.locator("#acct-email-panel").count()), "no email field (BIRD_AUTH_EMAIL off)");
  check(words.includes(T.fine), "the fine print: Bird never sees the password");
  const href = await page.locator("#acct-sso-google-panel").getAttribute("href");
  check(href === "/api/auth/sso/google?next=%2F", `the button is a link to Bird's own server (${href})`);
  check(await page.evaluate(() => [...document.querySelectorAll("#account-panel .acct-sso-btn svg")].every((s) => s.getAttribute("aria-hidden") === "true")), "the logos are decorative (the label says it all)");
  check(await page.evaluate(() => document.activeElement?.id === "acct-sso-google-panel"), "the first button is focused");
  check(await noScroll(page), "no horizontal scroll with the panel");
  await page.evaluate(() => document.activeElement.blur());
  await shot(page, `sso-panel-${name}.png`);
  await page.keyboard.press("Escape");
  await sleep(250);
  // the wall, then a full trip with a message kept in the box
  // the day's one message: its answer brings the card into the conversation and holds « Envoyer » (aria-disabled);
  // the message typed then stays in the box for the way back
  await say(page, "Message 1");
  await page.waitForFunction(() => document.getElementById("account-wall")?.hidden === false, null, { timeout: 10000 });
  check(await page.evaluate(() => !document.getElementById("account-wall")?.hidden), "at the limit: the sign-up card");
  await page.fill("#composer-input", "Mon message gardé");
  // with words in the box, « Envoyer » is held (aria-disabled, its title says when Bird is back), not sent
  check(await page.evaluate(() => document.getElementById("btn-send").getAttribute("aria-disabled") === "true"), "at the limit: « Envoyer » is held");
  // a person may still press it, or Ctrl+Enter: nothing is sent and the message stays in the box (Playwright waits for
  // an enabled button: aria-disabled needs force to be pressed as a person would)
  const chatsHeld = seen.chats;
  await page.click("#btn-send", { force: true });
  await page.focus("#composer-input");
  await page.keyboard.press("Control+Enter");
  await sleep(300);
  check(seen.chats === chatsHeld && (await page.inputValue("#composer-input")) === "Mon message gardé", "a press on the held « Envoyer » sends nothing and keeps the message");
  const wall = await page.locator("#account-wall").innerText();
  check(wall.includes(T.google) && wall.includes(T.ms) && !wall.includes("@"), "the card: the two buttons, no email field");
  check(await noScroll(page), "no horizontal scroll with the card");
  await page.locator("#account-wall").scrollIntoViewIfNeeded();
  await shot(page, `sso-wall-${name}.png`);
  const before = seen.chats;
  const held = await clickHeld(s, "acct-sso-google-wall");
  check(held.busy === "true" && held.label !== T.google, `the click: aria-busy and « ${held.label} »`);
  check(!held.store.includes("Mon message gardé") && !held.store.includes("Message 1") &&
    /^[a-f0-9-]{36}$/.test(held.tab) && !held.href.includes(held.tab), "only a tab nonce in browser storage, nothing in the URL");
  const keep = seen.drafts[0];
  check(seen.drafts.length === 1 && keep.tab === held.tab && keep.text === "Mon message gardé" &&
    Object.keys(keep).length === 2, "only the unsent draft and its nonce went to Bird");
  const cookie = (await s.context.cookies()).find(c => c.name.startsWith("bird_pending_"));
  check(cookie?.httpOnly && cookie.path === "/api/auth/sso/draft" && cookie.sameSite === "Strict",
    "the draft is in an isolated HttpOnly cookie");
  const saved = page.waitForResponse(r => r.ok() && r.request().method() === "PUT" &&
    r.url().includes("/api/workspace/convs/") && r.request().postDataJSON().conv?.turns?.at(-1)?.status === "done",
    { timeout: 25000 });
  const hop = await trip(s, held.href, "Camille Dupont");
  check(hop.status === 302 && hop.location === `${SUPABASE}/auth/v1/authorize` && hop.provider === "google", `Bird's server sends the person to Supabase (${hop.status} ${hop.location})`);
  await page.waitForURL((u) => u.searchParams.get("signin") === null && u.pathname === "/", { timeout: 15000 });
  await page.waitForSelector("#composer-input");
  await page.waitForFunction(() => document.getElementById("account-wall")?.hidden !== false, null, { timeout: 10000 });
  let toasts = "";
  for (let i = 0; i < 60 && (seen.chats === before || !toasts.includes(T.welcome)); i++) {
    toasts += await toastText(page);
    await sleep(100);
  }
  await page.waitForFunction(() => !document.getElementById("btn-send").hidden, null, { timeout: 15000 });
  check(seen.nav.some((u) => u.includes("/api/auth/sso/callback?state=") && u.includes("code=")), "back through the callback with the state and the code");
  check(!page.url().includes("signin="), `« ?signin=ok » removed from the address (${page.url()})`);
  const me = await page.evaluate(() => fetch("/api/auth/me").then((r) => r.json()));
  check(me.account?.email === `${name}@example.org`, "signed in as the provider's address");
  check(seen.chats === before + 1 && seen.turns.at(-1)?.filter(m => m.role === "user").length === 1 &&
    seen.turns.at(-1)?.at(-1)?.content === "Mon message gardé", "only the kept question was sent after login");
  check(seen.drafts.length === 2 && seen.drafts[1].tab === held.tab && Object.keys(seen.drafts[1]).length === 1 &&
    !(await s.context.cookies()).some(c => c.name.startsWith("bird_pending_")), "one take consumed the same nonce and cookie");
  const persisted = await page.request.get((await saved).url(), { headers: { Origin: s.URL.slice(0, -1) } });
  const conversation = (await persisted.json()).conv;
  check(conversation?.turns?.length === 2 && conversation.turns[0].content === "Mon message gardé" &&
    !JSON.stringify(conversation).includes("Message 1"), "saved to the account without guest turns");
  check(await page.evaluate(() => !sessionStorage.getItem("bird.signin.tab") &&
    !JSON.stringify([localStorage,sessionStorage]).includes("Mon message gardé")), "no nonce or chat left in Web Storage");
  check(toasts.includes(T.welcome), `« ${T.welcome} »`);
  check(me.account?.name === "Camille Dupont" && me.account?.provider === "google", "the provider's name and the provider are kept");
  await shot(page, `sso-signed-in-${name}.png`);
  // signed in: the person's initials and name in the sidebar, « Connecté avec Google » and the SSO privacy text
  await page.evaluate(() => document.querySelector("#toasts")?.replaceChildren());
  await openPanel(s);
  const side = await page.evaluate(() => ({ disc: document.querySelector("#nav-account .acct-avatar")?.textContent, label: document.querySelector("#nav-account .acct-side-label")?.textContent, title: document.getElementById("nav-account").title }));
  check(side.disc === "CD" && side.label === "Camille Dupont" && side.title === me.account.email, `the sidebar: « CD » and the name, the address as its title (${JSON.stringify(side)})`);
  const ptext = await page.locator("#account-panel").innerText();
  check(ptext.includes("Camille Dupont") && ptext.includes(me.account.email) && ptext.includes(T.via), `the panel: name, address, « ${T.via} »`);
  check(ptext.includes(T.fine), "the panel's privacy text says the name is kept, as the sign-in said");
  check(await noScroll(page), "no horizontal scroll with the signed-in panel");
  await page.evaluate(() => document.activeElement.blur());
  await shot(page, `sso-panel-member-${name}.png`);
  await page.reload();
  await page.waitForSelector("body.ready");
  check(seen.chats === before + 1 && seen.drafts.length === 2, "reload does not take or send the draft again");
  check(seen.errors.length === 0, `no script or CSP error ${seen.errors.join(" | ")}`);
  check(seen.third.length === 0, `no fetch to a third party ${seen.third.join(" ")}`);
  await s.context.close();
}

async function cancelled(browser, cfg) {
  const s = await open(browser, cfg, PORT, "cancel");
  const { page, T, name } = s;
  await page.fill("#composer-input", "Question conservée");
  await openPanel(s);
  await trip(s, (await clickHeld(s, "acct-sso-azure-panel")).href);
  await page.waitForFunction(() => document.querySelector("#composer-input")?.value === "Question conservée");
  check(s.seen.chats === 0, "an unsuccessful sign-in restores the draft without sending it");
  await page.waitForURL((u) => u.pathname === "/" && !u.search.includes("signin"), { timeout: 15000 });
  await page.waitForSelector("#account-panel[open]", { timeout: 10000 });
  await sleep(300);
  const words = await page.locator("#account-panel").innerText();
  check(words.includes(T.cancelled), `[${name}] a cancelled consent: « ${T.cancelled} » in the panel`);
  check(await page.evaluate(() => !!document.querySelector("#account-panel .acct-error[role=alert]")), "said as an alert, calmly");
  await page.evaluate(() => document.activeElement.blur());
  await shot(page, `sso-cancelled-${name}.png`);
  await s.context.close();
}

// a work address Microsoft did not verify (no xms_edov): Bird opens no session and says why, calmly
async function unverified(browser, cfg) {
  const s = await open(browser, cfg, PORT, "unverified");
  const { page, T, name } = s;
  await page.fill("#composer-input", "Question conservée");
  await openPanel(s);
  await trip(s, (await clickHeld(s, "acct-sso-azure-panel")).href);
  await page.waitForFunction(() => document.querySelector("#composer-input")?.value === "Question conservée");
  check(s.seen.chats === 0, "an unsuccessful sign-in restores the draft without sending it");
  await page.waitForURL((u) => u.pathname === "/" && !u.search.includes("signin"), { timeout: 15000 });
  await page.waitForSelector("#account-panel[open]", { timeout: 10000 });
  await sleep(300);
  const words = await page.locator("#account-panel").innerText();
  check(words.includes(T.unverified), `[${name}] an unverified address: « ${T.unverified} » in the panel`);
  const me = await page.evaluate(() => fetch("/api/auth/me").then((r) => r.json()));
  check(me.account === null, "no session opened");
  check(await noScroll(page), "no horizontal scroll");
  await page.evaluate(() => document.activeElement.blur());
  await shot(page, `sso-unverified-${name}.png`);
  await s.context.close();
}

async function both(browser, cfg) {
  const s = await open(browser, cfg, PORT_BOTH);
  const { page, T, name } = s;
  await openPanel(s);
  const words = await page.locator("#account-panel").innerText();
  check(words.includes(T.google) && words.includes(T.or) && (await page.locator("#acct-email-panel").count()) === 1, `[${name}] SSO and the emailed code: buttons, « ${T.or} », the field`);
  check(await noScroll(page), "no horizontal scroll");
  await page.evaluate(() => document.activeElement.blur());
  await shot(page, `sso-both-${name}.png`);
  await s.context.close();
}

async function failuresAndEdits(browser, cfg) {
  const s = await open(browser, cfg, PORT);
  const { page, seen } = s;
  const button = "#acct-sso-google-panel";
  const oversized = require("node:crypto").randomBytes(4100).toString("hex");
  await page.fill("#composer-input", oversized);
  await openPanel(s);
  const rejected = page.waitForResponse(r => r.url().endsWith("/api/auth/sso/draft"));
  await page.click(button);
  check((await rejected).status() === 413, "a real oversized draft is refused without truncation");
  await page.locator("#acct-sso-err-panel").filter({hasText:/trop long|too long/}).waitFor();
  check(await page.inputValue("#composer-input") === oversized && page.url() === s.URL, "oversize keeps the editor and draft intact");

  await page.keyboard.press("Escape");
  await page.fill("#composer-input", "Question précédente");
  await openPanel(s);
  await page.route("**/api/auth/sso/draft", route => route.abort(), {times:1});
  await page.click(button);
  await page.locator("#acct-sso-err-panel").filter({hasText:/conservé ici|still here/}).waitFor();
  check(await page.inputValue("#composer-input") === "Question précédente" && page.url() === s.URL, "failed transfer stays on the page");

  const held = await clickHeld(s, "acct-sso-google-panel");
  let release;
  const pause = new Promise(resolve => { release = resolve; });
  await page.route("**/api/auth/sso/draft/take", async route => { await pause; await route.continue(); }, {times:1});
  const taking = page.waitForRequest(r => r.url().endsWith("/api/auth/sso/draft/take"));
  await trip(s, held.href);
  await taking;
  await page.fill("#composer-input", "Nouvelle saisie");
  release();
  await page.locator(".toast").filter({hasText:/saisie a changé|draft changed/}).waitFor();
  check(await page.inputValue("#composer-input") === "Nouvelle saisie" && seen.chats === 0,
    "editing during a slow return never replaces the new text or sends either draft");
  await s.context.close();
}

// Exercise the hosted draft cookie and real provider callback. Returning for
// an Office code must never submit the chat draft, even with a wrong next URL.
async function officeDraft(browser, cfg, mismatch) {
  const s = await open(browser, { ...cfg, name: mismatch ? "office-wrong" : "office-return" }, PORT);
  const { page, seen } = s;
  const text = "  Notes privées\n  pour la réunion  ";
  let links = 0;
  await page.route("**/api/microsoft365/link", route => {
    check(route.request().postData() === null, "Office receives no chat content");
    if (++links === 1) return route.fulfill({ status:401, json:{} });
    return route.fulfill({ json:{ code:"bo1_office_test." + "x".repeat(43), expires_in:900 } });
  });
  await page.goto(s.URL + "?office=1");
  await page.locator("#office-install footer button").waitFor();
  await page.locator("#composer-input").evaluate((el, draft) => { el.value = draft; }, text);
  await page.locator("#office-install footer button").click();
  const held = await clickHeld(s, "acct-sso-google-panel");
  check(!held.store.includes("Notes privées") && seen.drafts.length === 1 && seen.drafts[0].text === text,
    "only the pending text goes to Bird's short-lived draft endpoint");
  // Delay the callback module after the account bootstrap. A ready page must
  // have discarded the Office nonce even when the redirect lost its Office flag.
  if (mismatch) await page.route(/\/account-sso\.js(?:\?|$)/, async route => {
    await sleep(350);
    await route.continue();
  }, { times: 1 });
  await trip(s, mismatch ? "/api/auth/sso/google?next=%2F" : held.href);
  await page.waitForSelector("body.ready");
  if (!mismatch) await page.locator("#office-install textarea").waitFor();
  check(await page.inputValue("#composer-input") === (mismatch ? "" : text) && seen.chats === 0,
    mismatch ? "a mismatched return cannot send or restore a pairing draft" : "Office preserves the exact draft without sending");
  check(await page.evaluate(() => !sessionStorage.getItem("bird.signin.tab") &&
    !JSON.stringify([localStorage,sessionStorage]).includes("Notes privées")), "no pairing nonce or draft remains in Web Storage");
  if (!mismatch) {
    check(seen.drafts.length === 2 && !(await s.context.cookies()).some(c => c.name.startsWith("bird_pending_")),
      "the hosted pairing cookie was consumed");
    await page.keyboard.press("Escape");
    await openPanel(s);
    const leave = page.waitForEvent("framenavigated", frame => frame === page.mainFrame());
    await page.click('#account-panel [data-act="logout"]');
    await leave;
    await page.waitForSelector("body.ready");
    check(await page.inputValue("#composer-input") === "" && seen.chats === 0,
      "sign-out removes the restored draft before another person can sign in");
  }
  check(seen.errors.length === 0 && seen.third.length === 0, "pairing stays on Bird without script errors");
  await s.context.close();
}

(async () => {
  const servers = [];
  PORT = Number(process.env.SSO_PORT) || await require("./test-port")();
  PORT_BOTH = process.env.SSO_PORT ? PORT+1 : await require("./test-port")(PORT);
  for (const [port, extra] of [[PORT, []], [PORT_BOTH, ["--email", "on"]]]) {
    if (process.env.SSO_PORT && await up(port)) continue;
    servers.push(spawn(PY, [path.join(ROOT, "tests", "fixtures", "account_server.py"), "--port", String(port), "--messages", "1", "--account-history", "--sso", "google,azure", ...extra], { cwd: ROOT, stdio: "inherit" }));
    for (let i = 0; i < 80 && !(await up(port)); i++) await sleep(150);
  }
  const browser = await chromium.launch({ executablePath: process.env.CHROME || undefined });
  try {
    if (CONFIGS.length) {
      await failuresAndEdits(browser, CONFIGS[0]);
      await officeDraft(browser, CONFIGS[0], false);
      await officeDraft(browser, CONFIGS[0], true);
    }
    for (const cfg of CONFIGS) {
      await ssoOnly(browser, cfg);
      await cancelled(browser, cfg);
      await unverified(browser, cfg);
      await both(browser, cfg);
    }
  } finally {
    await browser.close();
    for (const p of servers) p.kill();
  }
  console.log(failures ? `\n${failures} check(s) failed` : "\nall checks passed");
  process.exit(failures ? 1 : 0);
})();
