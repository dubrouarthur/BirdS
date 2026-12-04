// The morning brief in the browser, on the demo server (the real get_brief tool on recorded answers: MET Norway,
// public and school holidays, ECB rates; fictional demo headlines, labelled), no model:
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9483 &
//   BIRD_URL=http://127.0.0.1:9483/ SHOTS=/tmp/shots node tests/e2e/brief.spec.js [case ...]
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks per ask: one brief card; the greeting line with the date and the town; the sections in order (weather,
// headlines, the day, markets, energy: « unavailable » in the demo, which records no éCO2mix answer) separated by
// hairlines inside ONE card; each with its source; the privacy line; 2-3
// next asks; refresh and copy; a town the demo has no forecast for shows the place form, the other sections still
// show; « Utiliser ma position » sends a position rounded to 2 decimals, once, and nothing after; look-alikes show
// no card; no request to any third party, no CSP or script error, no horizontal scroll. Screenshots at 360 px and
// 1440 px, light and dark.
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9483/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
fs.mkdirSync(OUT, { recursive: true });
const failures = [];

const CASES = {
  brief: { ask: "Fais-moi mon brief du matin", has: ["Bonjour", "lundi 23 novembre", "Lyon", "MET Norway", "CC BY 4.0",
    "Partiellement nuageux, 5° à 9° · jour ouvré · Jour de Noël dans 32 j", "Exemples fictifs",
    "À la une", "Jour ouvré", "Jour de Noël", "Vacances de Noël", "EUR/USD", "BCE", "Titres de démonstration", "Lever 07:52"],
    sections: ["weather", "news", "calendar", "markets", "energy"], chips: 3 },
  nantes: { ask: "brief du jour à Nantes", has: ["Nantes", "Pays de la Loire", "Vacances scolaires (Zone B) : le calendrier ne répond pas", "Ville de votre message"],
    sections: ["weather", "news", "calendar", "markets", "energy"], chips: 3 },
  ask: { ask: "brief du matin à Brest", has: ["Aucun lieu trouvé pour « Brest »", "Votre ville", "Utiliser ma position",
    "À la une", "Jour ouvré"], form: true, chips: 1 },
  en: { ask: "Give me my morning brief", lang: "en", has: ["Good morning", "Monday 23 November", "Lyon", "Headlines", "Fictional examples",
    "Working day", "Christmas Day", "EUR/USD", "Demo headlines"], sections: ["weather", "news", "calendar", "markets", "energy"], chips: 3 },
  "no-write": { ask: "rédige le brief créatif pour l'agence", none: true },
}; // prettier-ignore

function check(cond, what) {
  if (cond) return;
  console.log(`  FAIL  ${what}`);
  failures.push(what);
}

async function open(browser, width, scheme, lang, geo = false) {
  const ctx = await browser.newContext({
    viewport: { width, height: 2000 },
    colorScheme: scheme,
    locale: lang === "en" ? "en-GB" : "fr-FR",
    deviceScaleFactor: 1,
    ...(geo ? { permissions: ["geolocation"], geolocation: { latitude: 45.764043, longitude: 4.835659 } } : {}),
  });
  const page = await ctx.newPage();
  page.errors = [];
  page.thirdParty = [];
  page.csp = [];
  page.bodies = [];
  page.on("pageerror", (e) => page.errors.push(String(e)));
  page.on("console", (m) => /Content Security Policy|Refused to/.test(m.text()) && page.csp.push(m.text()));
  page.on("request", (r) => {
    const u = new globalThis.URL(r.url());
    if (!["127.0.0.1", "localhost"].includes(u.hostname) && !u.protocol.startsWith("data") && u.protocol !== "blob:")
      page.thirdParty.push(r.url());
    if (u.pathname === "/api/chat" && r.method() === "POST") page.bodies.push(JSON.parse(r.postData() || "{}"));
  });
  await page.goto(URL);
  await page.locator("#welcome-start").click({ timeout: 6000 }).catch(() => {});
  if (lang === "en") {
    await page.evaluate(() => {
      const p = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
      localStorage.setItem("bird.prefs", JSON.stringify({ ...p, lang: "en" }));
    });
    await page.reload();
    await page.locator("#welcome-start").click({ timeout: 3000 }).catch(() => {});
  }
  await page.waitForTimeout(300);
  return { ctx, page };
}

async function ask(page, text) {
  await page.fill("#composer-input", text);
  await page.press("#composer-input", "Control+Enter");
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 30000 });
  await page.waitForTimeout(600);
}

async function run(browser, name, c, width, scheme) {
  const { ctx, page } = await open(browser, width, scheme, c.lang);
  const label = `${name}-${width}-${scheme}`;
  await ask(page, c.ask);
  const cards = page.locator(".widget-brief");
  if (c.none) {
    check((await cards.count()) === 0, `${label}: no brief card`);
  } else {
    check((await cards.count()) === 1, `${label}: one brief card (${await cards.count()})`);
    const card = cards.last();
    if (await card.count()) {
      const text = await card.innerText();
      for (const s of c.has) check(text.includes(s), `${label}: card says « ${s} »`);
      const secs = await card.locator(".brief-sec[data-sec]").evaluateAll((els) => els.map((e) => e.dataset.sec));
      if (c.sections) check(JSON.stringify(secs) === JSON.stringify(c.sections), `${label}: sections ${secs}`);
      check((await card.locator(".widget, .card").count()) === 0, `${label}: no card inside the card`);
      const hair = await card.locator(".brief-sec").first().evaluate((e) => getComputedStyle(e).borderTopWidth);
      check(hair === "1px", `${label}: 1px hairline between sections (${hair})`);
      const radius = await card.evaluate((e) => getComputedStyle(e).borderTopLeftRadius);
      check(radius === "12px", `${label}: radius 12px (${radius})`);
      check((await card.locator(".brief-src").count()) >= 3, `${label}: source lines`);
      check((await card.locator(".brief-privacy").count()) === 1, `${label}: privacy line`);
      // the card's asks are in the shared chip row under the answer, never inside the card
      check((await card.locator(".od-next-chip").count()) === 0, `${label}: no chips inside the card`);
      check((await page.locator(".turn-bird").last().locator(".chips-row .mchip").count()) === c.chips, `${label}: ${c.chips} next asks`);
      check((await card.locator('[data-act="refresh"]').count()) === 1, `${label}: refresh`);
      check((await card.locator('[data-act="copy"]').count()) === 1, `${label}: copy`);
      const fig = await card.locator(".brief-hours, .brief-quotes").first().evaluate((e) => getComputedStyle(e).fontVariantNumeric).catch(() => "tabular-nums");
      check(fig.includes("tabular-nums"), `${label}: tabular figures (${fig})`);
      if (c.form) check((await card.locator("form.brief-place input").count()) === 1, `${label}: the place form`);
      const box = await card.boundingBox();
      check(box && box.width <= width, `${label}: card fits the screen`);
      await card.scrollIntoViewIfNeeded();
      await card.screenshot({ path: path.join(OUT, `brief-${label}.png`) });
    }
  }
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check(overflow <= 1, `${label}: no horizontal scroll (${overflow}px)`);
  check(page.thirdParty.length === 0, `${label}: no third-party request ${page.thirdParty.slice(0, 2).join(" ")}`);
  check(page.csp.length === 0, `${label}: no CSP error`);
  check(page.errors.length === 0, `${label}: no page error ${page.errors.slice(0, 1).join(" ")}`);
  await ctx.close();
}

/** The empty chat's large « Brief du matin » card: it fills one request with the town selected, Enter sends it,
 * the card builds (the owner's ask, 2/12/2026). */
async function starter(browser, width) {
  const { ctx, page } = await open(browser, width, "light", "fr");
  const tile = page.locator('#starters [data-starter="brief"]');
  check((await tile.count()) === 1, `starter-${width}: the « Brief du matin » card is on the empty chat`);
  check((await tile.getAttribute("class")).includes("is-featured"), `starter-${width}: a large card`);
  await tile.click();
  const sel = await page.evaluate(() => {
    const el = document.querySelector("#composer-input");
    return { text: el.value, sel: el.value.slice(el.selectionStart, el.selectionEnd) };
  });
  check(sel.text === "Fais-moi mon brief du matin à Lyon" && sel.sel === "Lyon", `starter-${width}: the request waits, the town selected (${JSON.stringify(sel)})`);
  await page.press("#composer-input", "Control+Enter");
  await page.waitForSelector(".widget-brief", { timeout: 30000 });
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 30000 });
  const card = page.locator(".widget-brief").last();
  check((await card.locator(".brief-summary").innerText()).includes("jour ouvré"), `starter-${width}: the day in one line`);
  // the site's « Essayer le brief du matin » link (/?qa=brief): the same request waits, the address is cleaned;
  // a key outside the catalogue does nothing
  await page.goto(`${URL}?qa=brief`);
  await page.waitForTimeout(700);
  const linked = await page.evaluate(() => {
    const el = document.querySelector("#composer-input");
    return { text: el.value, sel: el.value.slice(el.selectionStart, el.selectionEnd), search: location.search };
  });
  check(linked.text === "Fais-moi mon brief du matin à Lyon" && linked.sel === "Lyon" && linked.search === "", `starter-${width}: /?qa=brief fills the request (${JSON.stringify(linked)})`);
  // the box keeps the conversation's draft across a reload (bird.draft.<id>, 3869db0): an unknown key changes nothing
  const draft = await page.inputValue("#composer-input");
  await page.goto(`${URL}?qa=%3Cscript%3E`);
  await page.waitForTimeout(500);
  const after = await page.inputValue("#composer-input");
  check(after === draft && !/script/i.test(after), `starter-${width}: an unknown ?qa= does nothing (${JSON.stringify(after)})`);
  check(page.errors.length === 0 && page.csp.length === 0, `starter-${width}: no page or CSP error`);
  check(page.thirdParty.length === 0, `starter-${width}: no third-party request`);
  await ctx.close();
}

/** « Utiliser ma position »: the position leaves rounded to 2 decimals, with that one message only. */
async function position(browser) {
  const { ctx, page } = await open(browser, 1440, "light", "fr", true);
  await ask(page, "brief du matin à Brest");
  const card = page.locator(".widget-brief").last();
  await card.locator('[data-act="position"]').click();
  // the position comes back asynchronously, then the ask is sent: wait for the second card
  await page.waitForFunction(() => document.querySelectorAll(".widget-brief").length >= 2, null, { timeout: 30000 }).catch(() => {});
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 30000 });
  await page.waitForTimeout(1500); // the scripted next steps arrive after the answer
  const body = page.bodies[page.bodies.length - 1] || {};
  check(JSON.stringify(body.home) === JSON.stringify({ lat: 45.76, lon: 4.84 }), `position: rounded to ≈ 1 km (${JSON.stringify(body.home)})`);
  check((await page.locator(".widget-brief").count()) === 2, "position: a new card");
  check((await page.locator(".widget-brief").last().innerText()).includes("la position n'est pas utilisée"), "position: the demo says it is not used");
  await ask(page, "merci");
  const after = page.bodies[page.bodies.length - 1] || {};
  check(!after.home, `position: not sent again (${JSON.stringify(after.home)})`);
  // « Retenir … comme ma ville » is offered on a live card only; « Ma ville » saved by hand goes with the next asks
  await page.evaluate(() => localStorage.setItem("bird.brief.city", "Nantes"));
  await ask(page, "Fais-moi mon brief du matin");
  const saved = page.bodies[page.bodies.length - 1] || {};
  check(JSON.stringify(saved.home) === JSON.stringify({ name: "Nantes" }), `home: « Ma ville » sent (${JSON.stringify(saved.home)})`);
  const last = page.locator(".widget-brief").last();
  check((await last.innerText()).includes("Nantes"), "home: the brief is Nantes'");
  check((await last.innerText()).includes("« Ma ville »"), "home: the privacy line says where the town comes from");
  await last.screenshot({ path: path.join(OUT, "brief-home-1440-light.png") });
  check(page.thirdParty.length === 0, "position: no third-party request");
  check(page.errors.length === 0, `position: no page error ${page.errors.slice(0, 1).join(" ")}`);
  await ctx.close();
}

(async () => {
  const browser = await chromium.launch();
  const names = process.argv.slice(2).length ? process.argv.slice(2) : [...Object.keys(CASES), "starter", "position"];
  let n = 0;
  for (const name of names) {
    if (name === "starter") {
      for (const width of [1440, 360]) await starter(browser, width);
      n += 2;
      continue;
    }
    if (name === "position") {
      await position(browser);
      n += 1;
      continue;
    }
    for (const [width, scheme] of [[1440, "light"], [360, "dark"], [360, "light"], [1440, "dark"]]) {
      await run(browser, name, CASES[name], width, scheme);
      n += 1;
    }
  }
  await browser.close();
  console.log(failures.length ? `${failures.length} FAILED` : `ok: ${n} runs, no third-party request, no CSP error, no overflow`);
  process.exit(failures.length ? 1 : 0);
})();
