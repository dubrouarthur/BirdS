// Free accounts and the soft sign-up wall, end to end (docs/QUOTAS.md § Comptes gratuits), against the real server
// path: tests/fixtures/account_server.py is the real app with a stable signing key, 0.10 credit a day without an
// account, and a Supabase in memory (tests/fake_supabase.py: no network, no email, the code is always 123456).
//   node tests/e2e/account.spec.js            (starts and stops the server itself; port 9464, or ACCOUNT_PORT)
//   SHOTS=/tmp/shots ONLY=desk-light node tests/e2e/account.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks, at 360 px and 1440 px, light and dark, French and English:
//   - far from the limit: the usual note; from 3 left: « Encore 20 % de vos crédits sans compte · Créer un compte gratuit »;
//   - at the limit: the sign-up card IN the conversation (no modal, no card over the message box), true benefits,
//     a typed message stays in the box and Send focuses the email field;
//   - the code step (one-time-code, paste of « 123 456 »), a wrong code, then the right one: signed in, a toast,
//     the kept message goes at once, the card leaves;
//   - the sidebar entry and panel, cancel/accept sign-out with unsynced work, confirmed deletion;
//   - account history enabled, sync unavailable on this fixture: no chat copy left on the device.
// No CSP or script error, no third party, no horizontal scroll. Screenshots: look at them.
const { chromium } = require("playwright");
const { navTo } = require("./nav-ui"); // the profile menu's entries (UI/UX batch B)
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const http = require("http");

const ROOT = path.resolve(__dirname, "..", "..");
const PY = process.env.PYTHON || path.join(ROOT, ".venv", "bin", "python");
const PORT = Number(process.env.ACCOUNT_PORT || 9464);
const URL = `http://127.0.0.1:${PORT}/`;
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
  fr: {
    caution: /Bird (montre|cite) ses sources/, // the phone shows the short line (composer.caution.short)
    line: "Encore 20 % de vos crédits sans compte · Créer un compte gratuit",
    one: "Encore 10 % de vos crédits sans compte",
    title: "Continuez avec un compte gratuit",
    benefits: ["Une limite quotidienne plus large", "10 missions du Mode Agent par jour", "Conversations limitées à cet onglet"],
    send: "Recevoir mon code",
    sent: "Un code à 6 chiffres vient de partir vers",
    wrong: "Ce code ne fonctionne pas ou a expiré",
    welcome: "Bienvenue ! Votre message est parti.",
    kept: "Votre message partira dès la connexion",
    short: "Une limite quotidienne plus large et 10 missions du Mode Agent, gratuitement.",
    what: "Ce que Bird garde",
    fine: "Ces relevés ne contiennent ni adresse IP ni conversation.",
    tier: "Free",
    logout: "Se déconnecter",
    unsaved: "les éléments non synchronisés seront perdus",
    cancel: "Annuler",
    del: "Supprimer mon compte",
    delGo: "Supprimer définitivement",
    closed: "Les conversations ouvertes sont fermées.",
    join: "Se connecter",
  },
  en: {
    caution: /Bird (shows|cites) its sources/,
    line: "20% of your credits left without an account · Create a free account",
    one: "10% of your credits left without an account",
    title: "Keep going with a free account",
    benefits: ["A higher daily limit", "10 Agent Mode missions a day", "Chats stay in this tab"],
    send: "Get my code",
    sent: "A 6-digit code is on its way to",
    wrong: "This code does not work or has expired",
    welcome: "Welcome! Your message is on its way.",
    kept: "Your message goes as soon as you are signed in",
    short: "A higher daily limit and 10 Agent Mode missions, free.",
    what: "What Bird keeps",
    fine: "These totals exclude your IP address and conversations.",
    tier: "Free",
    logout: "Sign out",
    unsaved: "Unsynced changes will be lost",
    cancel: "Cancel",
    del: "Delete my account",
    delGo: "Delete for good",
    closed: "Open chats are closed.",
    join: "Sign in",
  },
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

async function open(browser, cfg) {
  const { name, lang, ...options } = cfg;
  const context = await browser.newContext(options);
  const page = await context.newPage();
  const seen = { chats: 0, exits: 0, errors: [], third: [] };
  page.on("console", (m) => m.type() === "error" && !/status of (4\d\d)/.test(m.text()) && seen.errors.push(m.text()));
  page.on("pageerror", (e) => seen.errors.push(String(e)));
  page.on("request", (r) => {
    if (r.url().includes("/api/chat")) seen.chats += 1;
    if (r.method() === "POST" && [URL + "api/auth/logout", URL + "api/auth/delete"].includes(r.url())) seen.exits++;
    if (!r.url().startsWith(URL) && !/^(data|blob):/.test(r.url()) && !r.url().startsWith("http://127.0.0.1:8765")) seen.third.push(r.url());
  });
  await page.addInitScript((l) => localStorage.setItem("bird.prefs", JSON.stringify({ lang: l, welcomed: true })), lang);
  await page.goto(URL);
  await page.waitForSelector("#composer-input");
  await page.waitForFunction(() => !!document.querySelector(".dock-note")?.textContent.trim());
  // the account's sidebar entry comes with the late modules: the app is ready to send and to open the panel then
  await page.waitForSelector("#nav-account", { state: "attached" });
  return { context, page, seen, T: TEXT[lang], name, mobile: !!cfg.isMobile };
}

async function say(page, text) {
  // each message becomes its own turn before the next one is typed (a send before the conversation's modules are
  // in keeps only the last message asked: the box's text when they arrive)
  const before = await page.locator(".turn-user").count();
  await page.fill("#composer-input", text);
  await page.click("#btn-send");
  await page.waitForFunction((n) => document.querySelectorAll(".turn-user").length > n, before, { timeout: 15000 });
  await page.waitForFunction(() => !document.getElementById("btn-send").hidden, null, { timeout: 15000 });
  await sleep(120);
}
const note = (page) => page.locator(".dock-note").innerText().then((x) => x.replace(/[\u00a0\u202f]/g, " "));
const wallShown = (page) => page.evaluate(() => !!document.getElementById("account-wall") && !document.getElementById("account-wall").hidden);
const noScroll = (page) =>
  page.evaluate(() =>
    document.documentElement.scrollWidth <= document.documentElement.clientWidth &&
    [...document.querySelectorAll("#account-wall:not([hidden]), #account-wall:not([hidden]) *, #account-panel[open] *")].every((el) => el.getBoundingClientRect().right <= window.innerWidth + 0.5),
  );
const shot = (page, file) => page.screenshot({ path: path.join(OUT, file), scale: "css" });
const toastText = (page) => page.evaluate(() => [...document.querySelectorAll("#toasts .toast")].map((t) => t.textContent.replace(/[\u00a0\u202f]/g, " ")).join(" | "));

async function openSide(s) {
  if (s.mobile) {
    await s.page.click("#btn-menu");
    await sleep(350);
  }
  await navTo(s.page, "#nav-account");
  await s.page.waitForSelector("#account-panel[open]");
  await sleep(300);
}

async function noChatCopy(page) {
  return page.evaluate(async () => {
    const stores = [localStorage, sessionStorage];
    return !JSON.stringify(stores).includes("Mon message important") &&
      !stores.some(store => Object.keys(store).some(key => /^bird\.(?:conv\.|draft\.|convs$|current$|sync$|reopen$|resend$|signin\.draft$)/.test(key))) &&
      !(await indexedDB.databases()).some(db => db.name === "bird-files");
  });
}

async function signOut(page, T, accept) {
  // Playwright dismisses native dialogs by default. Check the risk warning before answering it.
  await Promise.all([
    page.waitForEvent("dialog", { timeout: 5000 }).then(async dialog => {
      check(dialog.type() === "confirm" && dialog.message().includes(T.unsaved), "sign-out warns about unsynced changes");
      if (accept) await dialog.accept();
      else await dialog.dismiss();
    }),
    page.locator("#account-panel").getByRole("button", { name: T.logout, exact: true }).click(),
  ]);
}

async function leave(s, deleting) {
  const { page, T, seen } = s;
  const panel = page.locator("#account-panel");
  check((await panel.innerText()).includes(T.closed), "deletion warns that open conversations close");
  const cancel = panel.getByRole("button", { name: T.cancel, exact: true });
  check(await cancel.evaluate(el => el.matches(".acct-delete-cancel:focus")), "Cancel has initial focus, not permanent deletion");
  await page.keyboard.press("Enter");
  check(seen.exits === 0 && await panel.locator(".acct-delete:focus").isVisible(),
    "Enter cancels deletion and returns focus to the button that opened the warning");
  if (deleting) {
    await panel.locator(".acct-delete").click();
    check(await cancel.evaluate(el => el.matches(".acct-delete-cancel:focus")), "reopening keeps Cancel as the safe default");
  } else {
    await signOut(page, T, false);
    check(seen.exits === 0 && await panel.isVisible(), "cancelling both actions makes no logout or deletion request");
    check(!await page.locator("#ws-out-remove").count(), "the account cannot leave a copy on this device");
    check((await page.locator("#conversation").innerText()).includes("Mon message important"), "cancellation preserves the open chat");
    check((await panel.locator(".acct-email").innerText()).includes(`${s.name}@example.org`), "cancellation keeps the same account");
  }

  // expire() replaces the document at the clean pathname. A transient toast or a hidden panel is
  // insufficient evidence that the chat is gone. Start with a query to distinguish a simple reload.
  const length = await page.evaluate(() => {
    history.replaceState(history.state, "", "?account-test=1");
    return history.length;
  });
  const endpoint = URL + (deleting ? "api/auth/delete" : "api/auth/logout");
  const [response] = await Promise.all([
    page.waitForResponse(r => r.url() === endpoint && r.request().method() === "POST", { timeout: 10000 }),
    page.waitForEvent("domcontentloaded", { timeout: 10000 }),
    deleting ? panel.locator(".acct-delete-go").and(panel.getByRole("button", { name: T.delGo, exact: true })).click() : signOut(page, T, true),
  ]);
  check(response.ok() && seen.exits === 1, "exactly one successful " + (deleting ? "account deletion" : "logout"));
  if (deleting) check(response.request().postDataJSON().confirm === true, "deletion carries explicit confirmation");
  await page.waitForSelector("#nav-account:not(.is-member)", { state: "attached" });
  check(page.url() === URL && await page.evaluate(() => history.length) === length, "the new document replaces the old URL without a history entry");
  check(!(await page.locator("#account-panel[open], #conv-list .conv-title, .turn-user").count()), "no open panel, sidebar history or retained turns");
  const body = await page.locator("body").textContent();
  check(!(await page.inputValue("#composer-input")) && !body.includes("Mon message important") && !body.includes(`${s.name}@example.org`),
    "the new document contains no previous message, draft or email");
  check(await noChatCopy(page), "no chat content, index or file cache left in browser storage");
}

async function journey(browser, cfg) {
  const s = await open(browser, cfg);
  const { page, T, name, seen } = s;
  const email = `${name}@example.org`;
  console.log(`\n[${name}] approach, the wall, the code, the panel`);
  check(await page.locator("html[data-account-history]").count(), "account history applies from first paint");
  check(T.caution.test(await note(page)), "before any message: the usual note");
  for (let i = 1; i <= 6; i++) await say(page, `Message ${i}`);
  check(T.caution.test(await note(page)), "40 % of the day's credits left: still nothing");
  await say(page, "Message 7");
  check(T.caution.test(await note(page)), "30 % left: still nothing");
  await say(page, "Message 8");
  const flat = (x) => x.replace(/\s*·\s*/g, " ").replace(/\s+/g, " ").trim(); // the dot steps aside on a phone
  check(flat(await note(page)) === flat(T.line), `a fifth left: « ${T.line} »`);
  check(await page.locator(".dock-note .acct-line-cta").isVisible(), "the sign-up link is a real button in the line");
  await shot(page, `account-approach-${name}.png`);
  await say(page, "Message 9");
  check((await note(page)).includes(T.one), `a tenth left: « ${T.one} »`);
  check(!/messages?\b/i.test(await note(page)), "never a number of messages");
  await say(page, "Message 10");
  check(await wallShown(page), "the day's credits are used up: the sign-up card is shown");
  const wall = page.locator("#account-wall");
  check(await page.evaluate(() => document.getElementById("view-chat").contains(document.getElementById("account-wall"))), "the card is in the conversation, not a modal");
  check(await page.evaluate(() => !document.getElementById("quota-card") || document.getElementById("quota-card").hidden), "no limit card over the message box");
  check(await page.evaluate(() => !document.querySelector("dialog[open]")), "no dialog open");
  const words = await wall.innerText();
  check(!/\bnull\b/.test(words), "no « null » printed on the card (production, 18/12/2026)");
  check(words.includes(T.title), `« ${T.title} »`);
  if (s.mobile) {
    // a phone: one line of what the account gives, no list, no mark: the buttons are on the first screen
    check(words.includes(T.short) && !words.includes(T.benefits[2]), `one line on a phone: « ${T.short} »`);
    const fits = await page.evaluate(() => {
      const w = document.getElementById("account-wall").getBoundingClientRect();
      const top = document.querySelector(".main > header.top")?.getBoundingClientRect().bottom || 0;
      return { h: Math.round(w.height), top: Math.round(w.top), bar: Math.round(top), vh: innerHeight };
    });
    check(fits.h < fits.vh * 0.85, `the card fits on a phone screen (${fits.h} px for ${fits.vh})`);
    check(fits.top >= fits.bar - 1, `its title is not under the top bar (${fits.top} ≥ ${fits.bar})`);
  } else check(T.benefits.every((b) => words.includes(b)), "the server offers a higher daily limit, 10 missions and tab-only chats");
  check(await page.evaluate(() => getComputedStyle(document.getElementById("btn-jump")).visibility === "hidden"), "« Aller à la fin » steps aside while the card is up");
  check(!words.includes(T.fine) && words.includes(T.what), `the privacy text folded under « ${T.what} »`);
  await page.click("#account-wall .acct-what summary");
  check((await wall.innerText()).includes(T.fine), "« Ce que Bird garde » opens the privacy fine print");
  await page.click("#account-wall .acct-what summary");
  const legal = await page.evaluate(() => [...document.querySelectorAll("#account-wall .acct-legal a")].map((a) => `${a.getAttribute("href")} ${a.target}`));
  const site = cfg.lang === "en" ? ["/a-propos/en/terms", "/a-propos/en/privacy"] : ["/a-propos/conditions", "/a-propos/confidentialite"];
  check(legal.length === 2 && site.every((u, i) => legal[i] === `${u} _blank`), `under the form: the terms of use and the privacy policy (${legal.join(", ")})`);
  for (const u of site) {
    const st = (await page.request.get(URL.replace(/\/$/, "") + u)).status();
    check(st === 200, `${u} answers 200 (${st})`);
  }
  if (!s.mobile) check(await page.evaluate(() => !!document.querySelector("#account-wall .acct-mark")?.getBoundingClientRect().width), "Bird's own mark on the card");
  check((await page.locator("#acct-email-wall").getAttribute("autocomplete")) === "email", "the email field: autocomplete=email");
  await page.fill("#composer-input", "Mon message important");
  const before = seen.chats;
  await page.click("#btn-send", { force: true }); // held (aria-disabled) but pressable: it shows the card again
  await sleep(600);
  check(seen.chats === before, "Send at the limit makes no request");
  check(await page.evaluate(() => document.activeElement?.id === "acct-email-wall"), "Send at the limit focuses the email field");
  check((await wall.innerText()).includes(T.kept), `« ${T.kept} »`);
  // UX audit 03/12/2026: the kept message and the hour on one line of the card, not repeated under the message box
  check(!/revient|comes back|zone de saisie|stays in the box/.test(await note(page)), `the dock does not repeat the card (« ${await note(page)} »)`);
  check(!(await wall.locator(".acct-later [data-act=use-local]").count()), "no Bird local button on the card's last line");
  check(await noScroll(page), "no horizontal scroll");
  await page.evaluate(() => document.activeElement.blur());
  await page.locator("#account-wall").scrollIntoViewIfNeeded();
  await shot(page, `account-wall-${name}.png`);
  // --- the address, then the code
  await page.fill("#acct-email-wall", "pas-une-adresse");
  await page.click("#account-wall .acct-go");
  await sleep(200);
  check(await page.locator("#account-wall .acct-error").isVisible(), "an address that cannot be one is refused on the page");
  await page.fill("#acct-email-wall", email);
  await page.click("#account-wall .acct-go");
  await page.waitForSelector("#acct-code-wall");
  check((await wall.innerText()).includes(T.sent) && (await wall.innerText()).includes(email), "the code step names the address");
  check((await page.locator("#acct-code-wall").getAttribute("autocomplete")) === "one-time-code", "the code field: autocomplete=one-time-code");
  check((await page.locator("#acct-code-wall").getAttribute("inputmode")) === "numeric", "the code field: numeric keyboard");
  check(await noScroll(page), "the code step fits the width");
  check(await page.evaluate(() => document.activeElement?.id === "acct-code-wall"), "the code field is focused");
  check(await page.locator("#account-wall .acct-resend").isDisabled(), "« Renvoyer le code » waits a little");
  await shot(page, `account-code-${name}.png`);
  await page.fill("#acct-code-wall", "000000");
  await page.waitForSelector("#account-wall .acct-error");
  check((await wall.innerText()).includes(T.wrong), "a wrong code: a clear message, nothing else");
  check(await page.evaluate(() => document.getElementById("acct-code-wall").getAttribute("aria-invalid") === "true"), "the field is marked invalid");
  await shot(page, `account-code-wrong-${name}.png`);
  // paste « 123 456 »: the digits are kept, and six digits sign in on their own
  const chatsBefore = seen.chats;
  await page.evaluate(() => {
    const el = document.getElementById("acct-code-wall");
    el.value = "123 456";
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await page.waitForFunction(() => document.getElementById("account-wall").hidden, null, { timeout: 8000 });
  check(true, "signed in: the card leaves");
  await page.waitForFunction(() => !document.getElementById("btn-send").hidden, null, { timeout: 15000 });
  await sleep(300);
  check(seen.chats === chatsBefore + 1, "the kept message went at once");
  check((await page.inputValue("#composer-input")) === "", "the box is empty: the message is in the conversation");
  const toasts = await toastText(page);
  check(toasts.includes(T.welcome), `« ${T.welcome} » (${toasts})`);
  check(T.caution.test(await note(page)), "a member far from the limit: the usual note");
  check(await noChatCopy(page), "the member's open chat is not copied to browser storage");
  await shot(page, `account-signed-in-${name}.png`);
  // --- the sidebar entry and the panel
  if (s.mobile) await page.evaluate(() => document.querySelector(".toasts")?.replaceChildren());
  await openSide(s);
  const panel = page.locator("#account-panel");
  const ptext = await panel.innerText();
  check(ptext.includes(email) && ptext.includes(T.tier), "the panel: the address and the tier");
  check(/1\s*(sur|of)\s*100/.test(ptext), "today's use: 1 of 100 messages");
  check(await page.evaluate(() => !!document.querySelector("#account-panel .acct-bar[role=progressbar]")), "the meters are progress bars");
  check(await noScroll(page), "no horizontal scroll with the panel");
  await shot(page, `account-panel-${name}.png`);
  await page.click(`#account-panel button:has-text("${T.del}")`);
  await sleep(200);
  const cancelBox = await panel.locator(".acct-delete-cancel").boundingBox();
  const deleteBox = await panel.locator(".acct-delete-go").boundingBox();
  check(cancelBox && deleteBox && (deleteBox.x >= cancelBox.x + cancelBox.width + 8 ||
    deleteBox.y >= cancelBox.y + cancelBox.height + 8), "separate targets for cancel and permanent deletion");
  check(await noScroll(page), "the deletion actions fit the viewport");
  await shot(page, `account-delete-${name}.png`);
  await leave(s, name.includes("dark"));
  check(await page.evaluate(() => fetch("/api/auth/me").then((r) => r.json()).then((m) => m.account === null)), "nobody is signed in any more");
  await page.waitForSelector("#account-wall:visible", { timeout: 8000 });
  check(await wallShown(page), "back without an account at the limit: the card again");
  if (s.mobile) {
    await page.click("#btn-menu");
    await sleep(350);
  }
  check((await page.locator("#nav-account").innerText()).trim() === T.join, `the sidebar says « ${T.join} »`);
  check(seen.errors.length === 0, `no script or CSP error ${seen.errors.join(" | ")}`);
  check(seen.third.length === 0, `no third party ${seen.third.join(" ")}`);
  await s.context.close();
}

async function anonPanel(browser, cfg) {
  const s = await open(browser, cfg);
  await openSide(s);
  const visitor = s.page.locator("#account-panel .use-visitor");
  await visitor.waitFor();
  check((await visitor.innerText()).includes(cfg.lang === "en" ? "Signed out" : "Non connecté"), "a visitor, no paid plan");
  check((await s.page.locator("#account-panel .use-details").count()) === 0, "visitors have no account history");
  check((await s.page.locator("#account-panel").innerText()).includes(s.T.send), `[${s.name}] the panel without an account offers the form`);
  await shot(s.page, `account-panel-anon-${s.name}.png`);
  await s.context.close();
}

(async () => {
  let server = null;
  if (!(await up())) {
    server = spawn(PY, [path.join(ROOT, "tests", "fixtures", "account_server.py"), "--port", String(PORT)], { cwd: ROOT, stdio: "inherit" });
    for (let i = 0; i < 80 && !(await up()); i++) await sleep(150);
  }
  const browser = await chromium.launch({ executablePath: process.env.CHROME || undefined });
  try {
    for (const cfg of CONFIGS) {
      await journey(browser, cfg);
      await anonPanel(browser, cfg);
    }
  } finally {
    await browser.close();
    if (server) server.kill();
  }
  console.log(failures ? `\n${failures} check(s) failed` : "\nall checks passed");
  process.exit(failures ? 1 : 0);
})();
