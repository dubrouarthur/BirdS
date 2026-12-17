// The first visit's welcome and its guided tour (views.js openWelcome, welcome-tour.js): a small card about the chat
// (a title, one sentence, three things to do), « Démarrer », which accepts the terms of use linked under it, and an
// optional tour of coach marks on the real interface. On a first visit « Démarrer » is the one way on (no close
// button; Escape and a click beside the card change nothing); replayed from Réglages › Aide it closes like any dialog.
// An account sees it too, once per browser, after its sync question.
// On the demo server (no model); the account part runs on tests/fixtures/account_server.py --workspace, started
// here on a free port unless BIRD_ACCOUNT_URL names one:
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9476 &
//   BIRD_URL=http://127.0.0.1:9476/ SHOTS=/tmp/shots node tests/e2e/welcome.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const { spawn } = require("child_process");
const fs = require("fs");
const net = require("net");
const path = require("path");
const { navTo, settingsSection } = require("./nav-ui");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9476/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
fs.mkdirSync(SHOTS, { recursive: true });

let checks = 0;
function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  checks += 1;
  console.log(`  ok  ${what}`);
}

async function open(browser, { width = 1280, height = 800, scheme = "light", lang = "fr", prefs = {}, motion, url = URL } = {}) {
  const phone = width < 600;
  const ctx = await browser.newContext({
    viewport: { width, height },
    colorScheme: scheme,
    isMobile: phone,
    hasTouch: phone,
    reducedMotion: motion || "no-preference",
  });
  const p = await ctx.newPage();
  p.errors = [];
  p.external = [];
  p.on("pageerror", (e) => p.errors.push(String(e)));
  p.on("request", (r) => {
    if (!r.url().startsWith(url) && !/^(data|blob):/.test(r.url())) p.external.push(r.url());
  });
  await p.addInitScript(
    ([l, extra]) => {
      try {
        if (window.top === window && !localStorage.getItem("bird.prefs"))
          localStorage.setItem("bird.prefs", JSON.stringify({ lang: l, ...extra }));
      } catch {
        /* a sandboxed frame has no storage */
      }
    },
    [lang, prefs],
  );
  await p.goto(url);
  // the whole style sheets are in: the layout measured is the final one
  await p.waitForFunction(() => !document.querySelector("link[data-all]"), null, { timeout: 15000 }).catch(() => {});
  return p;
}

const settled = (p, sel) =>
  p.locator(sel).evaluate((d) => Promise.all(d.getAnimations({ subtree: true }).map((a) => a.finished.catch(() => null))));
const welcomed = (p) => p.evaluate(() => JSON.parse(localStorage.getItem("bird.prefs") || "{}").welcomed === true);
// closed, and its « close » handler has run (the acceptance is kept, the focus given back)
const closed = (p) =>
  p.waitForFunction(() => !document.querySelector("#welcome").open && JSON.parse(localStorage.getItem("bird.prefs") || "{}").welcomed === true && document.activeElement !== document.querySelector("#welcome"));
const isOpen = (p, sel) => p.evaluate((s) => !!document.querySelector(s)?.open, sel);
const focused = (p) =>
  p.evaluate(() => {
    const a = document.activeElement;
    return a?.id || a?.dataset?.try || a?.dataset?.act || a?.dataset?.lang || a?.className || a?.tagName;
  });

async function welcome(browser, opts) {
  const { width = 1280, height = 800, scheme = "light", lang = "fr" } = opts;
  const tag = `${width}x${height}-${scheme}-${lang}`;
  const fr = lang === "fr";
  const phone = width < 600;
  console.log(`welcome ${tag}`);
  const p = await open(browser, opts);
  await p.waitForSelector("#welcome[open] .w-title", { timeout: 10000 });
  await settled(p, "#welcome");
  const w = await p.evaluate(() => {
    const d = document.querySelector("#welcome");
    const r = d.getBoundingClientRect();
    const cta = d.querySelector("#welcome-start").getBoundingClientRect();
    const link = d.querySelector("#welcome-terms a");
    return {
      tag: d.tagName,
      modal: d.matches(":modal"),
      labelled: document.getElementById(d.getAttribute("aria-labelledby"))?.textContent,
      described: document.getElementById(d.getAttribute("aria-describedby"))?.textContent,
      text: d.innerText,
      dos: [...d.querySelectorAll(".w-do")].map((li) => li.innerText.trim()),
      start: d.querySelector("#welcome-start").textContent,
      terms: d.querySelector("#welcome-terms").textContent,
      link: link && { href: link.getAttribute("href"), target: link.target, rel: link.rel, text: link.textContent },
      close: !!d.querySelector("#welcome-close"),
      tour: d.querySelector("#welcome-tour").textContent,
      width: r.width,
      scroll: d.scrollHeight - d.clientHeight,
      fits: r.top >= 0 && r.bottom <= innerHeight + 1 && r.left >= 0 && r.right <= innerWidth + 1,
      centred: Math.abs(r.left + r.width / 2 - innerWidth / 2) < 2,
      bottom: r.bottom,
      cta: cta.top >= 0 && cta.bottom <= innerHeight,
      overflow: document.documentElement.scrollWidth - innerWidth,
      focus: document.activeElement === d,
      drawings: d.querySelectorAll("img, picture, video, .w-energy").length,
    };
  });
  check(w.tag === "DIALOG" && w.modal, `${tag}: a modal dialog (focus kept inside, the page behind inert)`);
  check(w.labelled === (fr ? "Bienvenue sur Bird" : "Welcome to Bird"), `${tag}: « ${w.labelled} »`);
  check(
    (fr ? /^Votre assistant de travail\s: documents, diapositives, graphiques et code/ : /^Your work assistant: documents, slides, charts and code/).test(w.described),
    `${tag}: one sentence on what is done here`,
  );
  check(
    w.dos.join(" | ") === (fr ? "Écrivez votre demande | Joignez un fichier | Retrouvez vos conversations" : "Write your request | Attach a file | Find your conversations"),
    `${tag}: three things to do (${w.dos.join(", ")})`,
  );
  check(w.start === (fr ? "Démarrer" : "Get started") && !w.close, `${tag}: « ${w.start} », the one way on (no close button on a first visit)`);
  check(
    w.terms.replace(/\s+/g, " ") === (fr ? "En cliquant sur Démarrer, vous acceptez les conditions d'utilisation." : "By clicking Get started, you accept the terms of use."),
    `${tag}: « ${w.terms} »`,
  );
  check(
    w.link && /\/(conditions|terms)$/.test(w.link.href) && w.link.target === "_blank" && /noopener/.test(w.link.rel),
    `${tag}: the terms open in a new tab (${w.link?.href})`,
  );
  check(!/énergie|energy|Conçu en France|Designed in France|GPU|\d+ messages/i.test(w.text), `${tag}: about the chat only (no philosophy, no hardware, no number of messages)`);
  check(w.drawings === 0, `${tag}: no drawing, no image`);
  check(w.focus, `${tag}: the card takes the focus (no ring before a key is pressed)`);
  check(w.fits && w.scroll <= 2 && w.cta, `${tag}: the whole card on screen, nothing to scroll`);
  check(w.overflow <= 0, `${tag}: no horizontal scroll`);
  if (phone) check(Math.abs(w.bottom - height) < 2 && w.width === width, `${tag}: a bottom sheet`);
  else check(w.centred && w.width <= 460, `${tag}: a small centred card (${Math.round(w.width)} px)`);
  await p.screenshot({ path: path.join(SHOTS, `welcome-${tag}.png`) });
  check(p.errors.length === 0 && p.external.length === 0, `${tag}: no script error, no third-party request`);
  return p;
}

async function consent(browser) {
  console.log("« Démarrer » and the keyboard");
  let p = await welcome(browser, {});
  // Tab: the language, « Démarrer », the terms, the tour; nothing else
  const order = [];
  for (let i = 0; i < 10; i++) {
    await p.keyboard.press("Tab");
    const at = await focused(p);
    if (order.includes(at)) break;
    order.push(at);
  }
  check(["fr", "en", "welcome-start", "welcome-tour"].every((k) => order.includes(k)), `Tab reaches ${order.join(", ")}`);
  check(await isOpen(p, "#welcome"), "Tab never leaves the open dialog");
  // nothing but « Démarrer » accepts: Escape (twice: a browser lets the second one through), a click beside the card
  await p.keyboard.press("Escape");
  await p.waitForTimeout(250);
  await p.keyboard.press("Escape");
  await p.waitForTimeout(400);
  check((await isOpen(p, "#welcome")) && !(await welcomed(p)), "Escape: the card stays, nothing is accepted");
  await p.mouse.click(30, 400);
  await p.waitForTimeout(400);
  check((await isOpen(p, "#welcome")) && !(await welcomed(p)), "a click beside the card: it stays, nothing is accepted");
  await p.evaluate(() => document.querySelector("#welcome").close());
  await p.waitForTimeout(400);
  check((await isOpen(p, "#welcome")) && !(await welcomed(p)) && (await p.evaluate(() => document.querySelector("#welcome").matches(":modal"))), "closed any other way: it comes back, still modal");
  // the terms: a new tab, the card untouched
  const [tab] = await Promise.all([p.context().waitForEvent("page"), p.click("#welcome-terms a")]);
  check(/\/conditions\/?$/.test(tab.url().split(/[?#]/)[0]), `the terms open in a new tab (${tab.url()})`);
  await tab.close();
  check((await isOpen(p, "#welcome")) && !(await welcomed(p)), "reading the terms neither closes the card nor accepts them");
  await p.reload();
  await p.waitForSelector("#welcome[open]", { timeout: 10000 });
  check(true, "not accepted: the card is there again after a reload");
  // « Démarrer », with the keyboard
  await p.locator("#welcome-start").focus();
  await p.keyboard.press("Enter");
  await closed(p);
  check((await welcomed(p)) && (await focused(p)) === "composer-input", "« Démarrer » closes it, remembers the acceptance, the message box has the focus");
  check((await p.inputValue("#composer-input")) === "", "nothing is written or sent");
  await p.reload();
  await p.waitForTimeout(2500);
  check(!(await isOpen(p, "#welcome")), "shown once: a reload does not bring it back");
  // replayed from Réglages › Aide: a close button, Escape and the backdrop work, « Visite guidée » keeps its name
  await navTo(p, "#nav-settings");
  await settingsSection(p, '[data-act="intro"]');
  await p.click('[data-act="intro"]');
  await p.waitForSelector("#welcome[open] #welcome-close");
  check((await p.textContent("#welcome-tour")) === "Visite guidée", "replayed: a close button, « Visite guidée »");
  await p.keyboard.press("Escape");
  await closed(p);
  await p.click('[data-act="intro"]');
  await p.waitForSelector("#welcome[open]");
  await settled(p, "#welcome");
  await p.mouse.click(30, 400);
  await closed(p);
  await p.click('[data-act="intro"]');
  await p.waitForSelector("#welcome[open]");
  await p.click("#welcome-close");
  await closed(p);
  check(await welcomed(p), "replayed: Escape, a click beside it and the cross close it");
  check(p.errors.length === 0, `no script error ${p.errors.slice(0, 1)}`);
  await p.context().close();

  // the language, from the card
  p = await open(browser, {});
  await p.waitForSelector("#welcome[open]");
  await p.click('#welcome [data-lang="en"]');
  await p.waitForFunction(() => document.querySelector("#welcome .w-title").textContent === "Welcome to Bird");
  const en = await p.evaluate(() => ({
    focus: document.activeElement?.dataset?.lang,
    start: document.querySelector("#welcome-start").textContent,
    href: document.querySelector("#welcome-terms a")?.getAttribute("href"),
    close: !!document.querySelector("#welcome-close"),
  }));
  check(en.start === "Get started" && en.focus === "en" && !en.close, "EN: the card is redrawn in English, the focus stays on EN, still no close button");
  check(/\/terms$/.test(en.href), `EN: the terms in English (${en.href})`);
  await p.click("#welcome-start");
  await closed(p);
  check(await welcomed(p), "« Get started » closes it");
  await p.context().close();

  // a short window (a small laptop, a phone on its side): the action stays in reach
  for (const [width, height] of [[1024, 600], [1366, 650], [740, 360], [360, 640], [360, 560], [320, 480]]) {
    p = await open(browser, { width, height });
    await p.waitForSelector("#welcome[open]");
    await settled(p, "#welcome");
    const cta = await p.evaluate(() => {
      const b = document.querySelector("#welcome-start").getBoundingClientRect();
      return b.top >= 0 && b.bottom <= innerHeight && document.documentElement.scrollWidth <= innerWidth;
    });
    check(cta, `${width}×${height}: « Démarrer » on screen`);
    await p.context().close();
  }
}

async function tour(browser, opts) {
  const { width = 1280, height = 800, scheme = "light", lang = "fr" } = opts;
  const tag = `${width}x${height}-${scheme}-${lang}`;
  const fr = lang === "fr";
  const phone = width < 600;
  console.log(`tour ${tag}`);
  const p = await open(browser, opts);
  await p.waitForSelector("#welcome[open]");
  await settled(p, "#welcome");
  await p.click("#welcome-tour");
  await p.waitForSelector("#tour[open]");
  check(!(await isOpen(p, "#welcome")) && (await welcomed(p)), `${tag}: « Démarrer par la visite guidée » accepts, the tour replaces the card`);
  const step = async () => {
    await settled(p, "#tour");
    return p.evaluate(() => {
      const d = document.querySelector("#tour");
      const c = d.querySelector(".tour-card").getBoundingClientRect();
      const r = d.querySelector(".tour-ring").getBoundingClientRect();
      const hit = document.querySelector("#tour").dataset.step;
      const target = { write: "#composer", attach: "#btn-attach, #btn-photo", tools: "#starters", convs: "#conv-list, #btn-menu" }[hit];
      const seen = (el) => {
        const b = el.getBoundingClientRect();
        return b.width > 0 && b.right > 0 && b.left < innerWidth;
      };
      const t = target.split(", ").map((sel) => document.querySelector(sel)).find(seen).getBoundingClientRect();
      return {
        key: hit,
        modal: d.matches(":modal"),
        labelled: document.getElementById(d.getAttribute("aria-labelledby"))?.textContent,
        described: document.getElementById(d.getAttribute("aria-describedby"))?.textContent,
        live: d.querySelector("[aria-live]")?.contains(d.querySelector(".tour-title")),
        count: d.querySelector(".tour-count").textContent,
        inside: c.left >= 0 && c.top >= 0 && c.right <= innerWidth && c.bottom <= innerHeight,
        apart: c.right <= r.left || c.left >= r.right || c.bottom <= r.top || c.top >= r.bottom,
        around: r.left <= t.left + 1 && r.top <= t.top + 1 && r.right >= t.right - 1 && r.bottom >= t.bottom - 1,
        next: d.querySelector('[data-act="next"]').textContent,
        skip: !d.querySelector('[data-act="skip"]').hidden,
        back: !d.querySelector('[data-act="back"]').hidden,
        focus: document.activeElement?.dataset?.act,
        small: [...d.querySelectorAll("button:not([hidden])")].every((b) => b.getBoundingClientRect().height >= 40),
      };
    });
  };
  const keys = ["write", "attach", "tools", "convs"];
  for (let i = 0; i < keys.length; i++) {
    const s = await step();
    const last = i === keys.length - 1;
    check(s.key === keys[i] && s.count === (fr ? `Étape ${i + 1} sur 4` : `Step ${i + 1} of 4`), `${tag}: ${s.count} (${s.key})`);
    check(s.modal && s.labelled && s.described && s.live, `${tag}: ${s.key}: a named, described dialog whose text is announced`);
    check(s.inside && s.apart && s.around, `${tag}: ${s.key}: the ring is around the control, the card beside it, on screen`);
    check(s.next === (last ? (fr ? "Terminer" : "Done") : fr ? "Suivant" : "Next") && s.skip === !last && s.back === i > 0 && s.small, `${tag}: ${s.key}: ${s.next}${last ? "" : " / skip"}${i ? " / back" : ""}`);
    if (!opts.quiet) await p.screenshot({ path: path.join(SHOTS, `tour-${tag}-${i + 1}-${s.key}.png`) });
    if (i === 0) check(s.focus === "next", `${tag}: the focus starts on « ${s.next} »`);
    // forward with the button, the keyboard's arrow, Enter
    if (last) break;
    if (i === 0) await p.click('#tour [data-act="next"]');
    else if (i === 1) await p.keyboard.press("ArrowRight");
    else await p.keyboard.press("Enter");
  }
  if (phone) check(await p.evaluate(() => !!document.querySelector("#btn-menu").getClientRects().length && !document.body.classList.contains("side-open")), `${tag}: the conversations' step points at the menu button, drawer closed`);
  await p.keyboard.press("ArrowLeft");
  check((await step()).key === "tools", `${tag}: ← goes back a step`);
  await p.keyboard.press("ArrowRight");
  await p.click('#tour [data-act="next"]'); // « Terminer »
  await p.waitForFunction(() => !document.querySelector("#tour"));
  check(phone || (await focused(p)) === "composer-input", `${tag}: finished: the tour is gone, the message box has the focus`);
  check(p.errors.length === 0 && p.external.length === 0, `${tag}: no script error, no third-party request`);
  await p.context().close();
}

async function tourExits(browser) {
  console.log("tour: skip, Escape, replay, reduced motion");
  let p = await open(browser, {});
  await p.waitForSelector("#welcome[open]");
  await p.click("#welcome-tour");
  await p.waitForSelector("#tour[open]");
  await p.click('#tour [data-act="skip"]');
  await p.waitForFunction(() => !document.querySelector("#tour"));
  check(true, "« Passer » leaves the tour at the first step");
  await p.reload();
  await p.waitForTimeout(2500);
  check(!(await isOpen(p, "#welcome")) && !(await p.locator("#tour").count()), "neither the welcome nor the tour comes back by itself");
  // replay: Réglages › Aide › « Revoir la présentation » › « Visite guidée », from another page than the chat
  await navTo(p, "#nav-settings");
  await settingsSection(p, '[data-act="intro"]');
  await p.click('[data-act="intro"]');
  await p.waitForSelector("#welcome[open] #welcome-tour");
  await p.click("#welcome-tour");
  await p.waitForSelector("#tour[open]");
  const back = await p.evaluate(() => ({ chat: !document.querySelector("#view-chat").hidden, step: document.querySelector("#tour").dataset.step }));
  check(back.chat && back.step === "write", "replayed from Réglages: back on the chat, first step on the message box");
  await p.keyboard.press("Tab");
  await p.keyboard.press("Tab");
  await p.keyboard.press("Tab");
  check(await p.evaluate(() => document.querySelector("#tour").contains(document.activeElement) || document.activeElement === document.body), "Tab stays in the tour");
  await p.keyboard.press("Escape");
  await p.waitForFunction(() => !document.querySelector("#tour"));
  check(true, "Escape leaves the tour at any step");
  check(p.errors.length === 0, `no script error ${p.errors.slice(0, 1)}`);
  await p.context().close();

  p = await open(browser, { motion: "reduce" });
  await p.waitForSelector("#welcome[open]");
  await p.click("#welcome-tour");
  await p.waitForSelector("#tour[open]");
  const still = await p.evaluate(() => {
    const dur = (el) => getComputedStyle(el).transitionDuration.split(",").every((d) => parseFloat(d) < 0.01);
    return dur(document.querySelector(".tour-ring")) && dur(document.querySelector(".tour-card"));
  });
  check(still, "reduced motion: the ring and the card do not slide");
  await p.context().close();
}


// ---- an account (tests/fixtures/account_server.py --workspace: the code is always 123456)
async function accountServer() {
  if (process.env.BIRD_ACCOUNT_URL) return { url: process.env.BIRD_ACCOUNT_URL, stop: () => {} };
  const port = await new Promise((done) => {
    const s = net.createServer().listen(0, "127.0.0.1", () => {
      const { port: free } = s.address();
      s.close(() => done(free));
    });
  });
  const root = path.join(__dirname, "..", "..");
  const python = process.env.BIRD_PYTHON || path.join(root, ".venv", "bin", "python");
  const server = spawn(python, ["tests/fixtures/account_server.py", "--workspace", "--messages", "100", "--port", String(port)], {
    cwd: root,
    env: { ...process.env, BIRD_RATE_LIMIT: "0" },
    stdio: "ignore",
  });
  const url = `http://127.0.0.1:${port}/`;
  for (let i = 0; i < 150; i++) {
    if (await fetch(`${url}api/health`).then((r) => r.ok, () => false)) return { url, stop: () => server.kill() };
    await new Promise((done) => setTimeout(done, 200));
  }
  server.kill();
  throw new Error("FAILED: the account server did not start");
}

const dialogs = (p) => p.evaluate(() => [...document.querySelectorAll("dialog[open]")].map((d) => d.id));

async function signIn(p, email, phone) {
  if (phone) await p.tap("#btn-menu");
  await navTo(p, "#nav-account");
  await p.fill("#acct-email-panel", email);
  await p.locator("#account-panel .acct-go").click();
  await p.fill("#acct-code-panel", "123456");
  await p.waitForSelector("#ws-consent[open]"); // the account's own question, right after the sign-in
}

/** The same browser, as on a first connection: signed in (the session's cookie), nothing remembered of the welcome. */
async function firstConnection(p, lang = "fr") {
  await p.evaluate((l) => localStorage.setItem("bird.prefs", JSON.stringify({ lang: l })), lang);
  await p.reload();
  await p.waitForFunction(() => !document.querySelector("link[data-all]"), null, { timeout: 15000 }).catch(() => {});
}

async function account(browser, url) {
  console.log("account");
  // a visitor who saw the welcome, then signs in: the account's question comes alone, the welcome never again
  let p = await open(browser, { url });
  await p.waitForSelector("#welcome[open]");
  await p.click("#welcome-start");
  await signIn(p, "welcome-sync@example.org");
  check((await dialogs(p)).join() === "ws-consent", "sign-in after the welcome: the sync question alone");
  await p.click('#ws-consent [data-act="ws-sync-yes"]');
  await p.click('#ws-consent [data-act="ws-memory-no"]');
  await p.locator('#ws-consent [data-act="ws-done"]').click({ timeout: 5000 }).catch(() => {});
  await p.waitForFunction(() => !document.querySelector("dialog[open]"), null, { timeout: 8000 });
  await p.waitForTimeout(1200);
  check((await dialogs(p)).length === 0 && (await welcomed(p)), "already welcomed on this browser: no second welcome for the account");

  // the account's first connection on a browser: the welcome, once, with the account's privacy line
  await firstConnection(p);
  await p.waitForSelector("#welcome[open] .w-title", { timeout: 10000 });
  await settled(p, "#welcome");
  const first = await p.evaluate(() => ({
    title: document.querySelector("#welcome .w-title").textContent,
    close: !!document.querySelector("#welcome-close"),
    terms: !!document.querySelector("#welcome-terms a"),
    scroll: document.querySelector("#welcome").scrollHeight - document.querySelector("#welcome").clientHeight,
    cta: document.querySelector("#welcome-start").getBoundingClientRect().bottom <= innerHeight,
  }));
  check((await dialogs(p)).join() === "welcome", "account, first connection on this browser: the welcome, alone");
  check(first.title === "Bienvenue sur Bird" && !first.close && first.terms, "account: the same card, « Démarrer » and the terms");
  check(first.scroll <= 2 && first.cta, "account: the whole card and « Démarrer » on screen");
  await p.screenshot({ path: path.join(SHOTS, "welcome-account-1280x800-light-fr.png") });
  await p.click("#welcome-start");
  await p.reload();
  await p.waitForTimeout(2500);
  check((await dialogs(p)).length === 0 && (await welcomed(p)), "account: shown once, a reload does not bring it back");
  // signed out, then in again on the same browser: still once
  await navTo(p, "#nav-signout");
  await p.locator("dialog[open] .btn-primary, dialog[open] .btn-danger").first().click({ timeout: 3000 }).catch(() => {});
  await p.waitForFunction(() => document.querySelector("#nav-signout-item")?.hidden !== false, null, { timeout: 10000 });
  await p.waitForFunction(() => !document.querySelector("dialog[open]"), null, { timeout: 8000 });
  await p.waitForTimeout(800);
  check((await dialogs(p)).length === 0, "signed out: no welcome");
  await navTo(p, "#nav-account");
  await p.fill("#acct-email-panel", "welcome-sync@example.org");
  await p.locator("#account-panel .acct-go").click();
  await p.fill("#acct-code-panel", "123456");
  await p.waitForFunction(() => document.querySelector("#nav-signout-item")?.hidden === false, null, { timeout: 10000 });
  await p.waitForTimeout(2000);
  check(!(await isOpen(p, "#welcome")) && (await welcomed(p)), "signed in again: no welcome");
  check(p.errors.length === 0 && p.external.length === 0, `account: no script error, no third-party request ${p.errors.slice(0, 1)}`);
  await p.context().close();

  // a phone; the sync question still unanswered on a first connection: it is asked first, the welcome follows it
  p = await open(browser, { url, width: 360, height: 740 });
  await p.waitForSelector("#welcome[open]");
  await p.tap("#welcome-start");
  await signIn(p, "welcome-later@example.org", true);
  await firstConnection(p);
  // whichever is ready first comes first; the other follows it, never both at once
  await p.waitForSelector("dialog[open]", { timeout: 10000 });
  await p.waitForTimeout(1500);
  const order = await dialogs(p);
  check(order.length === 1 && ["ws-consent", "welcome"].includes(order[0]), `first connection with the sync question due: one dialog (${order.join()})`);
  if (order[0] === "welcome") {
    await p.tap("#welcome-start");
    await p.waitForSelector("#ws-consent[open]", { timeout: 10000 });
    check((await dialogs(p)).join() === "ws-consent" && (await welcomed(p)), "the sync question follows the accepted welcome");
    await p.tap('#ws-consent [data-act="ws-later-both"]');
    await firstConnection(p);
  } else await p.tap('#ws-consent [data-act="ws-later-both"]');
  await p.waitForSelector("#welcome[open] .w-title", { timeout: 10000 });
  await settled(p, "#welcome");
  check((await dialogs(p)).join() === "welcome", "the welcome, alone, once the question is answered");
  const later = await p.evaluate(() => {
    const d = document.querySelector("#welcome");
    return { scroll: d.scrollHeight - d.clientHeight, bottom: d.getBoundingClientRect().bottom };
  });
  check(later.scroll <= 2 && Math.abs(later.bottom - 740) < 2, "account, phone: a bottom sheet, nothing to scroll");
  await p.screenshot({ path: path.join(SHOTS, "welcome-account-360x740-light-fr.png") });
  await p.tap("#welcome-start");
  await p.waitForTimeout(1500);
  check((await dialogs(p)).length === 0 && (await welcomed(p)), "account, phone: closed, remembered, nothing opens after it");
  check(p.errors.length === 0, `account, phone: no script error ${p.errors.slice(0, 1)}`);
  await p.context().close();
}

(async () => {
  const browser = await chromium.launch();
  let fixture = null;
  try {
    for (const [width, height] of [[1280, 800], [360, 740]])
      for (const scheme of ["light", "dark"])
        for (const lang of ["fr", "en"]) await (await welcome(browser, { width, height, scheme, lang })).context().close();
    await consent(browser);
    for (const [width, height] of [[1280, 800], [360, 740]])
      for (const scheme of ["light", "dark"])
        for (const lang of ["fr", "en"]) await tour(browser, { width, height, scheme, lang });
    await tourExits(browser);
    fixture = await accountServer();
    await account(browser, fixture.url);
    console.log(`\nwelcome.spec.js: ${checks} checks passed`);
  } finally {
    fixture?.stop();
    await browser.close();
  }
})().catch((e) => {
  console.error(e.message || e);
  process.exit(1);
});
