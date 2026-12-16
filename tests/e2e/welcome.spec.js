// The first visit's welcome and its guided tour (views.js openWelcome, welcome-tour.js): what Bird is, four examples
// that write a request in the message box, three plain facts, then (optional) coach marks on the real interface.
// Shown once, closed by « Commencer », Escape or a click beside it; replayed from Réglages › Aide.
// On the demo server (no model):
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9476 &
//   BIRD_URL=http://127.0.0.1:9476/ SHOTS=/tmp/shots node tests/e2e/welcome.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const fs = require("fs");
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

async function open(browser, { width = 1280, height = 800, scheme = "light", lang = "fr", prefs = {}, motion } = {}) {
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
    if (!r.url().startsWith(URL) && !/^(data|blob):/.test(r.url())) p.external.push(r.url());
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
  await p.goto(URL);
  // the whole style sheets are in: the layout measured is the final one
  await p.waitForFunction(() => !document.querySelector("link[data-all]"), null, { timeout: 15000 }).catch(() => {});
  return p;
}

const settled = (p, sel) =>
  p.locator(sel).evaluate((d) => Promise.all(d.getAnimations({ subtree: true }).map((a) => a.finished.catch(() => null))));
const welcomed = (p) => p.evaluate(() => JSON.parse(localStorage.getItem("bird.prefs") || "{}").welcomed === true);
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
    const shown = (el) => !!el.getClientRects().length;
    const cta = d.querySelector("#welcome-start").getBoundingClientRect();
    return {
      tag: d.tagName,
      modal: d.matches(":modal"),
      labelled: document.getElementById(d.getAttribute("aria-labelledby"))?.textContent,
      described: document.getElementById(d.getAttribute("aria-describedby"))?.textContent,
      text: d.innerText,
      examples: [...d.querySelectorAll(".w-ex")].filter(shown).map((b) => ({
        key: b.dataset.try,
        name: b.querySelector(".w-ex-name").textContent,
        say: b.querySelector(".w-ex-say").textContent,
        h: b.getBoundingClientRect().height,
        hint: !!document.getElementById(b.getAttribute("aria-describedby")),
      })),
      notes: [...d.querySelectorAll(".w-note")].filter(shown).length,
      scroll: d.scrollHeight - d.clientHeight,
      fits: r.top >= 0 && r.bottom <= innerHeight + 1 && r.left >= 0 && r.right <= innerWidth + 1,
      bottom: r.bottom,
      cta: cta.top >= 0 && cta.bottom <= innerHeight,
      overflow: document.documentElement.scrollWidth - innerWidth,
      focus: document.activeElement === d,
      images: d.querySelectorAll("img, picture, video").length,
    };
  });
  check(w.tag === "DIALOG" && w.modal, `${tag}: a modal dialog (focus kept inside, the page behind inert)`);
  check(
    (fr ? /Rapprocher les besoins de l’énergie disponible/ : /Bringing needs closer to available energy/).test(w.labelled),
    `${tag}: named by the brand line`,
  );
  check(
    (fr ? /^C'est ça Bird\s: un assistant de travail léger.*liberté d'installer nos modèles où vous voulez/ : /^That's Bird: a light work assistant.*freedom to install our models wherever you want/).test(w.described),
    `${tag}: described by what Bird is`,
  );
  check(/Conçu en France|Designed in France/.test(w.text), `${tag}: designed in France`);
  check(w.focus, `${tag}: the sheet takes the focus (no ring before a key is pressed)`);
  check(w.examples.length === (phone ? 3 : 4), `${tag}: ${w.examples.length} examples`);
  check(
    w.examples.every((e) => e.name && e.say.length > 8 && e.h >= 44 && e.hint),
    `${tag}: each example has a name, its request, a 44 px target and the hint`,
  );
  check(w.notes === (phone ? 2 : 3), `${tag}: ${w.notes} facts (files${phone ? "" : ", the ways to use Bird"}, privacy)`);
  check(
    (fr ? /Joignez un document/ : /Attach a document/).test(w.text) && (fr ? /gardées dans ce navigateur/ : /kept in this browser/).test(w.text),
    `${tag}: files and privacy, in one line each`,
  );
  check(!/GPU|\d+ messages|carte graphique|graphics card/i.test(w.text), `${tag}: no hardware, no number of messages`);
  check(w.fits && w.scroll <= 2 && w.cta, `${tag}: the whole sheet and « Commencer » on screen, nothing to scroll`);
  check(w.overflow <= 0 && w.images === 0, `${tag}: no horizontal scroll, drawn in SVG (no image file)`);
  if (phone) check(Math.abs(w.bottom - height) < 2, `${tag}: a bottom sheet`);
  await p.screenshot({ path: path.join(SHOTS, `welcome-${tag}.png`) });
  check(p.errors.length === 0 && p.external.length === 0, `${tag}: no script error, no third-party request`);
  return p;
}

async function examples(browser) {
  console.log("examples and the keyboard");
  let p = await welcome(browser, {});
  // Tab: language, close, « En savoir plus » (when the server has a site), the examples, the tour, « Commencer »
  const order = [];
  for (let i = 0; i < 12; i++) {
    await p.keyboard.press("Tab");
    const at = await focused(p);
    if (order.includes(at)) break;
    order.push(at);
  }
  const want = ["deck", "chart", "code", "search", "welcome-tour", "welcome-start"];
  check(want.every((k) => order.includes(k)) && order.indexOf("deck") < order.indexOf("welcome-start"), `Tab reaches ${want.join(", ")}`);
  check(await isOpen(p, "#welcome"), "Tab never leaves the open dialog");
  // an example, with the keyboard: its request is written, nothing is sent
  const say = await p.locator('.w-ex[data-try="chart"] .w-ex-say').textContent();
  await p.locator('.w-ex[data-try="chart"]').focus();
  await p.keyboard.press("Enter");
  await p.waitForFunction(() => !document.querySelector("#welcome").open);
  const after = await p.evaluate(() => {
    const el = document.querySelector("#composer-input");
    return { value: el.value, focus: document.activeElement === el, picked: el.value.slice(el.selectionStart, el.selectionEnd), turns: document.querySelectorAll(".turn").length };
  });
  check(after.value === say && after.value.length > 8, `an example fills the message box (« ${after.value} »)`);
  check(after.focus && after.picked.length > 0 && after.turns === 0, "the box has the focus, its subject selected, nothing sent");
  check(await welcomed(p), "an example counts as the welcome seen");
  await p.reload();
  await p.waitForTimeout(2500);
  check(!(await isOpen(p, "#welcome")), "shown once: a reload does not bring it back");
  await p.context().close();

  // Escape, then a click beside the sheet
  p = await welcome(browser, { lang: "en" });
  await p.keyboard.press("Escape");
  await p.waitForFunction(() => !document.querySelector("#welcome").open);
  check((await welcomed(p)) && (await focused(p)) === "composer-input", "Escape closes it, remembers it, and gives the focus to the message box");
  check((await p.inputValue("#composer-input")) === "", "Escape writes nothing");
  await p.context().close();
  p = await open(browser, {});
  await p.waitForSelector("#welcome[open]");
  await settled(p, "#welcome");
  await p.mouse.click(30, 400);
  await p.waitForFunction(() => !document.querySelector("#welcome").open);
  check(await welcomed(p), "a click beside the sheet closes it");
  await p.context().close();

  // the language, from the sheet
  p = await open(browser, {});
  await p.waitForSelector("#welcome[open]");
  await p.click('#welcome [data-lang="en"]');
  await p.waitForFunction(() => /Bringing needs closer/.test(document.querySelector("#welcome .w-title").textContent));
  const en = await p.evaluate(() => ({
    say: document.querySelector('.w-ex[data-try="deck"] .w-ex-say').textContent,
    focus: document.activeElement?.dataset?.lang,
    start: document.querySelector("#welcome-start").textContent,
    lang: document.documentElement.lang,
  }));
  check(/presentation|deck|slides/i.test(en.say) && en.start === "Get started" && en.focus === "en", "EN: the sheet is redrawn in English, the focus stays on EN");
  await p.click("#welcome-start");
  await p.waitForFunction(() => !document.querySelector("#welcome").open);
  check(await welcomed(p), "« Commencer » closes it");
  await p.context().close();

  // a short window (a small laptop): the action stays in reach
  for (const [width, height] of [[1024, 600], [1366, 650], [740, 360], [360, 560], [320, 480]]) {
    p = await open(browser, { width, height });
    await p.waitForSelector("#welcome[open]");
    await settled(p, "#welcome");
    const cta = await p.evaluate(() => {
      const b = document.querySelector("#welcome-start").getBoundingClientRect();
      return b.top >= 0 && b.bottom <= innerHeight && document.documentElement.scrollWidth <= innerWidth;
    });
    check(cta, `${width}×${height}: « Commencer » on screen`);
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
  check(!(await isOpen(p, "#welcome")) && (await welcomed(p)), `${tag}: the tour replaces the welcome`);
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

(async () => {
  const browser = await chromium.launch();
  try {
    for (const [width, height] of [[1280, 800], [360, 740]])
      for (const scheme of ["light", "dark"])
        for (const lang of ["fr", "en"]) await (await welcome(browser, { width, height, scheme, lang })).context().close();
    await (await welcome(browser, { width: 360, height: 640 })).context().close();
    await examples(browser);
    for (const [width, height] of [[1280, 800], [360, 740]])
      for (const scheme of ["light", "dark"])
        for (const lang of ["fr", "en"]) await tour(browser, { width, height, scheme, lang });
    await tourExits(browser);
    console.log(`\nwelcome.spec.js: ${checks} checks passed`);
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e.message || e);
  process.exit(1);
});
