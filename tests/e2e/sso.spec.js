// Sign-in with Google / Microsoft, end to end (docs/SSO.md), against the real server path:
// tests/fixtures/account_server.py --sso google,azure (1 message a day without an account, Supabase in memory).
//   node tests/e2e/sso.spec.js                 (starts and stops the servers itself; ports 9466 and 9467)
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
const PORT = Number(process.env.SSO_PORT || 9466);
const PORT_BOTH = PORT + 1;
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
  fr: { google: "Continuer avec Google", ms: "Continuer avec Microsoft", or: "ou avec votre adresse e-mail", welcome: "Bienvenue ! Votre message est parti.", cancelled: "Connexion annulée", unverified: "pas confirmé votre adresse", fine: "ne voit jamais votre mot de passe", via: "Connecté avec Google" },
  en: { google: "Continue with Google", ms: "Continue with Microsoft", or: "or with your email address", welcome: "Welcome! Your message is on its way.", cancelled: "Sign-in cancelled", unverified: "not confirmed your email address", fine: "never sees your password", via: "Signed in with Google" },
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
  const seen = { chats: 0, errors: [], third: [], nav: [] };
  page.on("console", (m) => m.type() === "error" && !/status of (4\d\d)/.test(m.text()) && seen.errors.push(m.text()));
  page.on("pageerror", (e) => seen.errors.push(String(e)));
  page.on("request", (r) => {
    if (r.url().includes("/api/chat")) seen.chats += 1;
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
  await s.page.evaluate(() => document.addEventListener("click", (e) => e.target.closest?.(".acct-sso-btn") && e.preventDefault(), { capture: true, once: true }));
  await s.page.click(`#${id}`);
  return s.page.evaluate((x) => {
    const a = document.getElementById(x);
    return { busy: a.getAttribute("aria-busy"), label: a.querySelector(".acct-sso-label").textContent, href: a.getAttribute("href"), draft: sessionStorage.getItem("bird.signin.draft") };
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
  check(held.draft === "Mon message gardé", "the message in the box is kept for the way back (this tab only)");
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
  check(seen.chats === before + 1, "the kept message went at once");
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
  check(seen.errors.length === 0, `no script or CSP error ${seen.errors.join(" | ")}`);
  check(seen.third.length === 0, `no fetch to a third party ${seen.third.join(" ")}`);
  await s.context.close();
}

async function cancelled(browser, cfg) {
  const s = await open(browser, cfg, PORT, "cancel");
  const { page, T, name } = s;
  await openPanel(s);
  await trip(s, (await clickHeld(s, "acct-sso-azure-panel")).href);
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
  await openPanel(s);
  await trip(s, (await clickHeld(s, "acct-sso-azure-panel")).href);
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

(async () => {
  const servers = [];
  for (const [port, extra] of [[PORT, []], [PORT_BOTH, ["--email", "on"]]]) {
    if (await up(port)) continue;
    servers.push(spawn(PY, [path.join(ROOT, "tests", "fixtures", "account_server.py"), "--port", String(port), "--messages", "1", "--sso", "google,azure", ...extra], { cwd: ROOT, stdio: "inherit" }));
    for (let i = 0; i < 80 && !(await up(port)); i++) await sleep(150);
  }
  const browser = await chromium.launch({ executablePath: process.env.CHROME || undefined });
  try {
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
