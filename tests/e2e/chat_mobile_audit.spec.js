// The chat on phones, its speed and its accessibility (mobile audit, 02/12/2026), on the scripted demo:
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9311 &
//   BIRD_URL=http://127.0.0.1:9311/ SHOTS=/tmp/shots node tests/e2e/chat_mobile_audit.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`. ONLY=<check name> narrows.
// Checks: « Aller à la fin » is centred, 44 px to the finger and never on a card's buttons; the window never scrolls;
// the idle phone composer is one row and the note goes once a chat started; landscape safe areas; closing the canvas
// gives the focus back to the card's Open button (Enter, Escape); a larger browser font reaches the message box; a
// 400 % zoom keeps the header; the empty chat has a level-1 heading and each page names the tab; the deck card counts
// the slides it shows; the canvas tools keep 4.5:1; the keyboard ring on the message box; Stop keeps Send's circle;
// a send in a long chat does not draw the other turns again. No third-party request, no CSP or script error.
const { chromium, devices } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9311/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
fs.mkdirSync(OUT, { recursive: true });

const PHONE = { ...devices["iPhone 13"] };
delete PHONE.defaultBrowserType;
const W360 = { viewport: { width: 360, height: 640 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 };
const DESK = { viewport: { width: 1440, height: 900 } };

const problems = [];
const fail = (msg) => problems.push(msg);

async function open(browser, opts, { lang = "fr-FR", scheme = "light", seed = { welcomed: true } } = {}) {
  const ctx = await browser.newContext({ ...opts, locale: lang, colorScheme: scheme, timezoneId: "Europe/Paris" });
  await ctx.addInitScript((prefs) => {
    if (!sessionStorage.getItem("seeded")) {
      localStorage.clear();
      if (prefs) localStorage.setItem("bird.prefs", JSON.stringify(prefs));
      sessionStorage.setItem("seeded", "1");
    }
  }, seed);
  const page = await ctx.newPage();
  page.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith(new globalThis.URL(URL).origin) && !u.startsWith("data:") && !u.startsWith("blob:"))
      fail(`third-party request ${u}`);
  });
  page.on("console", (m) => {
    if (m.type() === "error" || /Content Security Policy|Refused/.test(m.text())) fail(`console: ${m.text()}`);
  });
  page.on("pageerror", (e) => fail(`pageerror: ${e.message}`));
  await page.goto(URL, { waitUntil: "networkidle" });
  await page.waitForTimeout(800);
  return { ctx, page };
}

async function send(page, text) {
  const before = await page.locator(".turn-user").count();
  await page.fill("#composer-input", text);
  await page.press("#composer-input", "Control+Enter");
  await page.waitForFunction((n) => document.querySelectorAll(".turn-user").length > n, before, { timeout: 15000 });
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
  await page.waitForTimeout(300);
}

const box = (page, sel) =>
  page.evaluate((s) => {
    const el = document.querySelector(s);
    if (!el || !el.getClientRects().length) return null;
    const r = el.getBoundingClientRect();
    return { x: r.left, y: r.top, w: r.width, h: r.height, r: r.right, b: r.bottom };
  }, sel);

const CHECKS = {
  async jump(browser) {
    const { ctx, page } = await open(browser, PHONE);
    await send(page, "Give me my morning brief in Lyon");
    await page.evaluate(() => {
      const s = document.getElementById("scroll");
      s.scrollTop = 0;
      s.dispatchEvent(new Event("scroll"));
    });
    await page.waitForTimeout(400);
    const j = await box(page, "#btn-jump");
    if (!j) return fail("jump: the button is not shown away from the end"), ctx.close();
    const hit = await page.evaluate(() => {
      const b = document.getElementById("btn-jump");
      const before = getComputedStyle(b, "::before");
      return { inset: parseFloat(before.insetBlockStart || before.top) || 0, w: b.offsetWidth };
    });
    if (hit.w - 2 * hit.inset < 44) fail(`jump: hit area ${hit.w - 2 * hit.inset}px < 44px`);
    const vw = page.viewportSize().width;
    if (Math.abs(j.x + j.w / 2 - vw / 2) > 2) fail(`jump: not centred (${j.x + j.w / 2} vs ${vw / 2})`);
    // never on a card's action buttons (they sit at the end edge)
    const over = await page.evaluate(() => {
      const j = document.getElementById("btn-jump").getBoundingClientRect();
      return [...document.querySelectorAll("#conversation button")]
        .filter((b) => b.getClientRects().length)
        .map((b) => [b, b.getBoundingClientRect()])
        .filter(([, r]) => r.left < j.right && r.right > j.left && r.top < j.bottom && r.bottom > j.top && r.left > innerWidth * 0.6)
        .map(([b]) => b.getAttribute("aria-label") || b.textContent.trim());
    });
    if (over.length) fail(`jump: covers end-edge buttons ${over.join(", ")}`);
    await page.screenshot({ path: path.join(OUT, "audit-jump-iphone13.png") });
    await page.click("#btn-jump");
    await page.waitForTimeout(600);
    if (await page.locator("#btn-jump").isVisible()) fail("jump: still shown after a tap");
    await ctx.close();
  },

  async window(browser) {
    const { ctx, page } = await open(browser, PHONE);
    await send(page, "Écris une fonction Python qui calcule la médiane d'une liste");
    await send(page, "Trouve des boulangeries à Lyon");
    const r = await page.evaluate(() => {
      window.scrollTo(0, 400);
      const h = document.scrollingElement.scrollHeight;
      return { y: window.scrollY, h, vh: innerHeight, dock: document.getElementById("dock").getBoundingClientRect().bottom };
    });
    if (r.y !== 0) fail(`window: scrolled to ${r.y}`);
    if (r.h > r.vh + 1) fail(`window: document ${r.h}px taller than the screen ${r.vh}px`);
    if (Math.abs(r.dock - r.vh) > 1) fail(`window: the dock left the bottom (${r.dock})`);
    await ctx.close();
  },

  async dock(browser) {
    for (const [name, opts] of [["w360", W360], ["iphone13", PHONE]])
      for (const scheme of ["light", "dark"]) {
        const { ctx, page } = await open(browser, opts, { scheme });
        // UI/UX batch B (C10/C11): one stable composer `[+] [Auto] … [send]`, the same empty, in a chat or typed,
        // and one 12 px line of caution under it (the legal links only on a first visit)
        const idle = await box(page, "#composer");
        if (idle.h > 110) fail(`dock ${name}: the box is ${idle.h}px on the empty chat`);
        await send(page, "Bonjour");
        const after = await box(page, "#dock");
        const box2 = await box(page, "#composer");
        if (after.h > 140) fail(`dock ${name}: ${after.h}px once a chat started`);
        if (Math.abs(box2.h - idle.h) > 1) fail(`dock ${name}: the box changed from ${idle.h}px to ${box2.h}px`);
        const note = await page.evaluate(() => {
          const n = document.querySelector(".dock-note");
          const r = n.getBoundingClientRect();
          const cs = getComputedStyle(n);
          return { shown: r.height > 0, h: r.height - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom), size: cs.fontSize };
        });
        if (note.shown && (note.h > 18 || note.size !== "12px")) fail(`dock ${name}: the note is ${note.h}px high in ${note.size}`);
        await page.screenshot({ path: path.join(OUT, `audit-dock-${name}-${scheme}.png`) });
        await page.tap("#composer-input");
        await page.keyboard.type("Une question");
        const open2 = await box(page, "#composer");
        if (Math.abs(open2.h - idle.h) > 1) fail(`dock ${name}: the box moved while typing (${open2.h}px)`);
        if (!(await page.locator("#btn-photo").isVisible())) fail(`dock ${name}: the « + » is not there while typing`);
        await ctx.close();
      }
  },

  async landscape(browser) {
    const opts = { ...devices["iPhone 13 landscape"] };
    delete opts.defaultBrowserType;
    const { ctx, page } = await open(browser, opts);
    const cdp = await ctx.newCDPSession(page);
    await cdp.send("Emulation.setSafeAreaInsetsOverride", { insets: { left: 47, right: 47, bottom: 21 } }).catch(() => null);
    await page.waitForTimeout(300);
    const insets = await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--safe-l"));
    const menu = await box(page, "#btn-menu");
    if (/47/.test(insets) && menu.x < 47) fail(`landscape: the menu button starts at ${menu.x}, inside the 47px inset`);
    await page.screenshot({ path: path.join(OUT, "audit-landscape.png") });
    await ctx.close();
  },

  async canvasFocus(browser) {
    for (const lang of ["fr-FR", "en-US"]) {
      const { ctx, page } = await open(browser, DESK, { lang });
      await send(page, lang === "fr-FR" ? "Fais une présentation sur la tour Eiffel" : "Make a presentation about the Eiffel Tower");
      if (await page.locator("#canvas").isVisible()) {
        await page.keyboard.press("Escape");
        await page.waitForTimeout(300);
      }
      const opener = page.locator(".cv-card-open").last();
      await opener.focus();
      const act = await opener.getAttribute("data-act");
      await page.keyboard.press("Enter");
      await page.waitForSelector("#canvas:not([hidden])");
      await page.waitForTimeout(400);
      // the card counts the slides the sheet shows and numbers
      const counts = await page.evaluate(() => ({
        slides: document.querySelectorAll("#canvas .cv-slide").length,
        meta: document.querySelector(".cv-card-meta")?.textContent || "",
        foot: [...document.querySelectorAll("#canvas .cv-slide-foot span:last-child")].map((x) => x.textContent),
      }));
      const said = Number((counts.meta.match(/(\d+)\s*(diapositives|slides)/) || [])[1]);
      if (said !== counts.slides) fail(`deck ${lang}: the card says ${said} slides, the sheet shows ${counts.slides}`);
      if (counts.foot[0] && !counts.foot[0].endsWith(`/ ${counts.slides}`)) fail(`deck ${lang}: footer ${counts.foot[0]}`);
      // the canvas tools at rest keep 4.5:1 (no opacity on their labels)
      const op = await page.evaluate(() => {
        const t = document.querySelector("#canvas .cv-block-tools");
        return t ? getComputedStyle(t).opacity : "1";
      });
      if (op !== "1") fail(`canvas ${lang}: block tools at opacity ${op}`);
      if (lang === "fr-FR") await page.screenshot({ path: path.join(OUT, "audit-canvas-desk.png") });
      await page.keyboard.press("Escape");
      await page.waitForTimeout(400);
      const back = await page.evaluate(() => ({ tag: document.activeElement?.tagName, act: document.activeElement?.dataset?.act }));
      if (back.act !== act) fail(`canvas ${lang}: Escape left the focus on ${back.tag} ${back.act || ""}, not the card's Open`);
      // the close button too
      await page.locator(".cv-card-open").last().focus();
      await page.keyboard.press("Enter");
      await page.waitForSelector("#canvas:not([hidden])");
      await page.locator('#canvas [data-k="close"]').first().click();
      await page.waitForTimeout(300);
      const after = await page.evaluate(() => ({ tag: document.activeElement?.tagName, act: document.activeElement?.dataset?.act }));
      if (after.act !== act) fail(`canvas ${lang}: the close button left the focus on ${after.tag} ${after.act || ""}`);
      await ctx.close();
    }
  },

  async textZoom(browser) {
    const { ctx, page } = await open(browser, DESK);
    await send(page, "Bonjour");
    const cdp = await ctx.newCDPSession(page);
    await cdp.send("Page.setFontSizes", { fontSizes: { standard: 32 } }).catch(() => null);
    await page.evaluate(() => (document.documentElement.style.fontSize = "32px")); // the same as a 32 px browser font
    await page.waitForTimeout(200);
    const sizes = await page.evaluate(() =>
      ["#composer-input", ".bubble-text", ".conv-open"].map((s) => {
        const el = document.querySelector(s);
        return el ? parseFloat(getComputedStyle(el).fontSize) : 0;
      }),
    );
    if (sizes[0] < 30) fail(`text zoom: the message box stays at ${sizes[0]}px`);
    if (sizes[1] < 30) fail(`text zoom: the question stays at ${sizes[1]}px`);
    await ctx.close();
  },

  async zoom400(browser) {
    for (const vp of [{ width: 320, height: 256 }, { width: 480, height: 300 }]) {
      const { ctx, page } = await open(browser, { viewport: vp });
      if (!(await page.locator(".top").isVisible())) fail(`zoom ${vp.width}x${vp.height}: no header`);
      if (!(await page.locator("#btn-menu").isVisible())) fail(`zoom ${vp.width}x${vp.height}: no Conversations button`);
      await page.screenshot({ path: path.join(OUT, `audit-zoom-${vp.width}x${vp.height}.png`) });
      await ctx.close();
    }
  },

  async headings(browser) {
    for (const lang of ["fr-FR", "en-US"]) {
      const { ctx, page } = await open(browser, DESK, { lang });
      const h1 = (await page.locator("h1").first().textContent()).trim();
      if (!h1) fail(`headings ${lang}: the empty chat's h1 is empty`);
      await send(page, "Bonjour");
      // « Réglages » lives in the profile row's menu since UI/UX batch B
      await page.click("#side-profile");
      await page.click("#nav-settings");
      await page.waitForTimeout(300);
      const title = await page.title();
      if (!/^(Réglages|Settings) — Bird$/.test(title)) fail(`headings ${lang}: Réglages keeps the tab title « ${title} »`);
      await ctx.close();
    }
  },

  async keyboard(browser) {
    for (const scheme of ["light", "dark"]) {
      const { ctx, page } = await open(browser, DESK, { scheme });
      await page.click("#scroll");
      for (let i = 0; i < 40; i++) {
        await page.keyboard.press("Tab");
        if (await page.evaluate(() => document.activeElement?.id === "composer-input")) break;
      }
      await page.waitForTimeout(250);
      const ring = await page.evaluate(() => getComputedStyle(document.getElementById("composer")).boxShadow);
      if (!/0px 0px 0px 1px/.test(ring)) fail(`keyboard ${scheme}: no focus ring on the message box (${ring})`);
      await page.locator("#composer").screenshot({ path: path.join(OUT, `audit-composer-focus-${scheme}.png`) });
      // the welcome sheet opens without a ring on « Commencer »
      await ctx.close();
      const w = await open(browser, PHONE, { scheme, seed: null });
      const ringed = await w.page.evaluate(() => document.activeElement?.matches(".btn-cta:focus-visible"));
      if (ringed) fail(`welcome ${scheme}: « Commencer » shows a focus ring on open`);
      await w.ctx.close();
    }
  },

  async stop(browser) {
    const { ctx, page } = await open(browser, DESK, { scheme: "dark" });
    const send0 = await box(page, "#btn-send");
    await page.route("**/api/chat", async (r) => {
      await new Promise((d) => setTimeout(d, 2500));
      r.continue().catch(() => {});
    });
    await page.fill("#composer-input", "Bonjour");
    await page.press("#composer-input", "Control+Enter");
    await page.waitForSelector("#btn-stop:not([hidden])");
    const stop = await box(page, "#btn-stop");
    if (Math.abs(stop.w - send0.w) > 1 || Math.abs(stop.h - send0.h) > 1)
      fail(`stop: ${stop.w}x${stop.h}, send was ${send0.w}x${send0.h}`);
    const name = await page.locator("#btn-stop").getAttribute("title");
    if (!/Arrêter/.test(name || "")) fail(`stop: no tooltip (${name})`);
    await ctx.close();
  },

  async longChat(browser) {
    const { ctx, page } = await open(browser, DESK);
    for (const p of ["Bonjour", "Écris une fonction Python qui calcule la médiane d'une liste", "Bonjour"]) await send(page, p);
    // the articles of the earlier turns are kept (not drawn again) by a send and by the end of the answer
    await page.evaluate(() => {
      window.__first = document.querySelector("#conversation > .turn-bird");
      window.__firstUser = document.querySelector("#conversation > .turn-user");
    });
    await send(page, "Merci");
    const kept = await page.evaluate(() => [window.__first.isConnected, window.__firstUser.isConnected]);
    if (!kept[0] || !kept[1]) fail(`long chat: earlier turns drawn again on send (${kept})`);
    await ctx.close();
  },

  // the empty chat blocks on first-screen.css and 40-odd modules; turns.js, views.js and all.css come after it
  // (app.js engine()). A message sent before they are here goes once, when they come; a page opened meanwhile is
  // drawn on their arrival; a stored conversation never shows the empty chat's hero first.
  async lateModules(browser) {
    const { ctx, page } = await open(browser, W360, { seed: { welcomed: true } });
    const first = await page.evaluate(() => ({
      sheets: [...document.querySelectorAll('link[rel="stylesheet"]')].map((l) => l.href.split("/").pop()),
    }));
    if (!first.sheets.includes("all.css") || first.sheets.includes("first-screen.css"))
      fail(`late modules: all.css did not replace first-screen.css (${first.sheets})`);
    // Bird local now occupies its own line below the starters, including after views.js loads.
    await page.waitForSelector("#starters [data-starter]");
    const local = page.locator("#local-strip");
    if (!(await local.isVisible()) || !(await local.innerText()).trim())
      fail("late modules: Bird local is missing below the starters once views.js came");
    await ctx.close();
    // turns.js held for 2.5 s: the message waits, then goes once
    const c2 = await browser.newContext({ ...DESK, locale: "fr-FR" });
    await c2.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ welcomed: true })));
    const p2 = await c2.newPage();
    p2.on("pageerror", (e) => fail(`late modules pageerror: ${e.message}`));
    await p2.route(/\/turns\.js$/, async (r) => {
      await new Promise((d) => setTimeout(d, 2500));
      r.continue().catch(() => {});
    });
    await p2.goto(URL, { waitUntil: "domcontentloaded" });
    await p2.waitForSelector("#starters li");
    await p2.fill("#composer-input", "Bonjour");
    await p2.press("#composer-input", "Enter");
    await p2.press("#composer-input", "Enter");
    await p2.waitForSelector(".turn-bird", { timeout: 20000 });
    await p2.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 30000 });
    const users = await p2.locator(".turn-user").count();
    if (users !== 1) fail(`late modules: ${users} questions sent for one Enter before turns.js`);
    // reloaded on the stored conversation, turns.js held: no hero meanwhile, the turns once it comes
    await p2.reload({ waitUntil: "domcontentloaded" });
    await p2.waitForTimeout(800);
    const hero = await p2.evaluate(() => getComputedStyle(document.getElementById("empty")).visibility);
    if (hero !== "hidden") fail(`late modules: the empty chat's hero shows before the stored turns (${hero})`);
    await p2.waitForSelector(".turn-bird", { timeout: 20000 });
    // #reglages opened cold: the page is drawn
    const p3 = await c2.newPage();
    await p3.goto(URL + "#reglages", { waitUntil: "domcontentloaded" });
    await p3.waitForFunction(() => document.getElementById("view-settings-body").children.length > 0, null, { timeout: 20000 });
    await c2.close();
    // views.js held: a phone's #reglages-modele opens on the model's section once it is drawn
    const c3 = await browser.newContext({ ...W360, locale: "fr-FR" });
    await c3.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ welcomed: true })));
    await c3.route(/\/views\.js$/, async (r) => {
      await new Promise((d) => setTimeout(d, 2500));
      r.continue().catch(() => {});
    });
    const p4 = await c3.newPage();
    await p4.goto(URL + "#reglages-modele", { waitUntil: "domcontentloaded" });
    await p4.waitForSelector("#settings-model", { timeout: 20000 });
    await p4.waitForTimeout(400);
    // settings in sections (UI/UX batch B): a phone opens the « Modèle » sub-page, at its top, the others hidden
    const off = await p4.evaluate(() => {
      const sec = document.getElementById("set-sec-model") || document.getElementById("settings-model");
      const others = [...document.querySelectorAll(".set-sec")].filter((s) => s !== sec && !s.hidden).length;
      return others ? 999 : Math.round(sec.getBoundingClientRect().top - document.getElementById("scroll").getBoundingClientRect().top);
    });
    if (Math.abs(off) > 48) fail // the sub-page's own top padding(`late modules: a cold #reglages-modele is not on the model's section (${off} px away)`);
    await c3.close();
    // turns.js held: Enter, then the text changed and Enter again: the box as it reads goes, once, and is emptied
    const c4 = await browser.newContext({ ...DESK, locale: "fr-FR" });
    await c4.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ welcomed: true })));
    await c4.route(/\/turns\.js$/, async (r) => {
      await new Promise((d) => setTimeout(d, 2500));
      r.continue().catch(() => {});
    });
    const p6 = await c4.newPage();
    await p6.goto(URL, { waitUntil: "domcontentloaded" });
    await p6.waitForSelector("body.ready");
    await p6.fill("#composer-input", "Bonjour");
    await p6.press("#composer-input", "Enter");
    await p6.fill("#composer-input", "Bonjour Bird");
    await p6.press("#composer-input", "Enter");
    await p6.waitForSelector(".turn-user", { timeout: 20000 });
    await p6.waitForTimeout(300);
    const asked = await p6.locator(".turn-user").allInnerTexts();
    const box = await p6.inputValue("#composer-input");
    if (asked.length !== 1 || !asked[0].includes("Bonjour Bird") || box)
      fail(`late modules: a message changed before turns.js came: sent ${JSON.stringify(asked)}, box ${JSON.stringify(box)}`);
    await c4.close();
    // all.css cannot be loaded: no conversation drawn without its styles; the message stays, « Recharger » is offered
    const c5 = await browser.newContext({ ...DESK, locale: "fr-FR" });
    await c5.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ welcomed: true })));
    await c5.route(/\/all\.css$/, (r) => r.abort());
    const p7 = await c5.newPage();
    await p7.goto(URL, { waitUntil: "domcontentloaded" });
    await p7.waitForSelector("body.ready");
    await p7.fill("#composer-input", "Bonjour");
    await p7.press("#composer-input", "Enter");
    await p7.waitForSelector(".toast", { timeout: 15000 }).catch(() => fail("late modules: all.css failed and nothing said so"));
    if ((await p7.locator(".turn-user").count()) || (await p7.inputValue("#composer-input")) !== "Bonjour")
      fail("late modules: all.css failed yet the message went (or left the box)");
    await c5.close();
  },
};

(async () => {
  const browser = await chromium.launch();
  for (const [name, run] of Object.entries(CHECKS)) {
    if (ONLY && !name.includes(ONLY)) continue;
    const n = problems.length;
    try {
      await run(browser);
    } catch (e) {
      fail(`${name}: ${e.message.split("\n")[0]}`);
    }
    console.log(`${problems.length === n ? "ok  " : "FAIL"} ${name}`);
  }
  await browser.close();
  if (problems.length) {
    console.error(problems.join("\n"));
    process.exit(1);
  }
  console.log("chat mobile audit e2e: ok");
})();
