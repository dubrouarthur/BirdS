// Open-data cards on the demo server (real tools on recorded provider answers, no model): every card shows its
// source and licence, renders at 360 px and 1280 px, light and dark, without horizontal scroll, contacts no third
// party, and its « Pour continuer » asks start the next card.
//
//   .venv/bin/python scripts/serve.py --demo --port 9477 &
//   BIRD_URL=http://127.0.0.1:9477/ SHOTS=/tmp/odshots node scripts/opendata_ui_smoke.js [case ...]
//
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const pw = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9477/";
const SHOTS = process.env.SHOTS || path.join(process.cwd(), "opendata-shots");
const failures = [];
const WIDE = Number(process.env.WIDE || 1280); // the desktop width (WIDE=1440 for a wider review)

const CASES = {
  calendar: { ask: "jours fériés de mai 2027", sel: ".widget-calendar", source: /calendrier\.api\.gouv\.fr/, next: true, ics: /DTSTART;VALUE=DATE:20270506\r\nDTEND;VALUE=DATE:20270507\r\nSUMMARY:Ascension/ },
  year: { ask: "quels sont les jours fériés en 2027 ?", sel: ".widget-calendar", source: /calendrier/, next: true },
  germany: { ask: "public holidays in Germany in 2027", sel: ".widget-calendar", source: /Nager/i, lang: "en" },
  entity: { ask: "c'est quoi l'Unesco ?", sel: ".widget-entity", source: /Wikip/ },
  // Bird's own card (about_bird, live 02/12/2026 « qui est Arthur Dubrou »): the press kit's facts, never Wikipedia
  about: { ask: "Qui est Arthur Dubrou ?", sel: ".widget-entity", source: /Bird Models · dossier de presse/, has: ["Arthur Dubrou", "Cofondateur de Bird Models", "Paris", "Bird S 4B", "4 milliards de paramètres", "dubrou.arthur@gmail.com"], chips: 3 },
  "about-en": { ask: "who made you?", sel: ".widget-entity", source: /Bird Models · press kit/, lang: "en", has: ["Bird Models", "Bird S 4B", "4 billion parameters"] },
  "no-about": { ask: "qui est le fondateur de Mistral ?", none: true },
  stats: { ask: "le chômage en France et en Allemagne depuis 2015", sel: ".od-chart-src", source: /Eurostat/ },
  worldbank: { ask: "PIB de la France et du Japon depuis 2010", sel: ".od-chart-src", source: /Banque mondiale|World Bank/, timeChips: true },
  insee: { ask: "population de Roubaix depuis 1968", sel: ".od-chart-src", source: /Insee|INSEE/ },
  tenders: { ask: "appels d'offres maintenance informatique", sel: ".widget-tenders", source: /BOAMP/, next: true },
  papers: { ask: "articles scientifiques sur les batteries sodium-ion", sel: ".widget-papers", source: /OpenAlex/, next: true },
  doi: { ask: "vérifie ce DOI 10.1038/nature14539", sel: ".widget-papers", source: /Crossref/ },
  commune: { ask: "code postal de Roubaix", sel: ".widget-commune", source: /geo\.api\.gouv\.fr/, next: true },
  address: { ask: "normalise cette adresse : 20 av de segur paris", sel: ".widget-commune", source: /Adresse/ },
  // the working days between two dates (« until »): two month grids, the split of the days, next asks
  range: { ask: "combien de jours ouvrés entre le 3 mars et le 17 avril 2027 ?", sel: ".widget-calendar", source: /calendrier\.api\.gouv\.fr/, next: true, has: ["32", "jours ouvrés", "46 jours calendaires", "Lundi de Pâques"] },
  "range-year": { ask: "combien de jours ouvrés entre le 20 décembre 2026 et le 5 janvier 2027 ?", sel: ".widget-calendar", source: /calendrier/, has: ["10", "Jour de Noël", "1er janvier"] },
  "range-en": { ask: "how many working days between March 3 and April 17, 2027?", sel: ".widget-calendar", source: /calendrier/, lang: "en", has: ["32", "working days", "both included"] },
  "no-range": { ask: "combien de jours entre le 3 mars et le 17 avril 2027 ?", none: true },
  // school holidays (work_calendar « school », data.education.gouv.fr) and their .ics export
  school: { ask: "vacances de février zone B", sel: ".widget-calendar", source: /data\.education\.gouv\.fr/, next: true, ics: /SUMMARY:Vacances d'Hiver/ },
  "school-year": { ask: "vacances scolaires 2026-2027", sel: ".widget-calendar", source: /data\.education\.gouv\.fr/, ics: /SUMMARY:Vacances de Noël \(Zone A\\, Zone B\\, Zone C\)/ },
  "school-day": { ask: "le 22 février 2027, c'est les vacances en zone C ?", sel: ".widget-calendar", source: /data\.education\.gouv\.fr/ },
  "school-en": { ask: "when are the school holidays in zone A?", sel: ".widget-calendar", source: /data\.education\.gouv\.fr/, lang: "en" },
  "no-school-mail": { ask: "rédige un mail aux parents pour annoncer les vacances de la Toussaint", none: true },
  // near misses: the user's own figures, leave or bids, a bare J+N, a task on their text: no open-data card at all
  "no-invoice": { ask: "Calcule J+30 sur la facture du 3 décembre", none: true },
  "no-leave": { ask: "combien de jours ouvrés de congés me reste-t-il ?", none: true },
  "no-translate": { ask: "Translate into French: public holidays in Germany in 2027", none: true, lang: "en" },
  "no-rent": { ask: "inflation de mes loyers depuis 2020", none: true },
  "no-bids": { ask: "appels d'offres que nous avons perdus en 2025", none: true },
  // the widgets.js cards (tools pass 02/12/2026): source AND licence linked, the namesakes open their card in Bird
  company: { ask: "fiche entreprise Airbus", sel: ".widget-company", source: /Annuaire des entreprises/, chips: 2, has: ["Licence Ouverte 2.0", "Construction aéronautique et spatiale"] },
  fx: { ask: "convertis 250 euros en dollars", sel: ".widget-fx", source: /BCE/, next: true, has: ["réutilisation autorisée"] },
  places: { ask: "restaurants près de la gare de Lyon", sel: ".widget-places", source: /OpenStreetMap/, chips: 2, has: ["ODbL"], menu: true },
  images: { ask: "photos du Mont-Saint-Michel", sel: ".web-images", source: /CC BY 2\.0/, foot: ".web-image-list > li", chips: 2 },
};
const OD_CARDS = ".widget-calendar, .widget-entity, .widget-tenders, .widget-papers, .widget-commune, .od-chart-src";

function check(cond, what) {
  if (cond) return console.log(`  ok    ${what}`);
  console.log(`  FAIL  ${what}`);
  failures.push(what);
}

async function open(browser, { width, scheme, lang }) {
  const ctx = await browser.newContext({
    viewport: { width, height: 2400 }, // tall: a whole card fits above the composer in its screenshot
    colorScheme: scheme,
    locale: lang === "en" ? "en-GB" : "fr-FR",
    deviceScaleFactor: process.env.DSF ? Number(process.env.DSF) : width < 500 ? 2 : 1,
  });
  const page = await ctx.newPage();
  page.errors = [];
  page.thirdParty = [];
  page.csp = [];
  page.on("pageerror", (e) => page.errors.push(String(e)));
  page.on("console", (m) => /Content Security Policy|Refused to/.test(m.text()) && page.csp.push(m.text()));
  page.on("request", (r) => {
    const u = new globalThis.URL(r.url());
    if (!["127.0.0.1", "localhost"].includes(u.hostname) && !u.protocol.startsWith("data") && u.protocol !== "blob:")
      page.thirdParty.push(r.url());
  });
  await page.goto(URL);
  await page.locator("#welcome-start").click({ timeout: 6000 }).catch(() => {});
  if (lang === "en")
    await page.evaluate(() => {
      const p = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
      localStorage.setItem("bird.prefs", JSON.stringify({ ...p, lang: "en" }));
    }).then(() => page.reload()).then(() => page.locator("#welcome-start").click({ timeout: 3000 }).catch(() => {}));
  await page.waitForTimeout(300);
  return { ctx, page };
}

async function ask(page, text) {
  await page.fill("#composer-input", text);
  await page.press("#composer-input", "Enter");
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 30000 });
  await page.waitForTimeout(400);
}

async function run(browser, name, c, width, scheme) {
  const { ctx, page } = await open(browser, { width, scheme, lang: c.lang });
  const label = `${name}-${width}-${scheme}`;
  await ask(page, c.ask);
  if (c.none) {
    check((await page.locator(OD_CARDS).count()) === 0, `${label}: no open-data card`);
    check((await page.locator(".turn, [data-turn], .msg").count()) > 0, `${label}: an answer is shown`);
    await page.screenshot({ path: path.join(SHOTS, `${label}.png`), fullPage: false });
  }
  const card = page.locator(c.sel || "#no-such-card").last();
  const shown = await card.count().then((n) => n > 0 && card.isVisible());
  if (!c.none) check(shown, `${label}: card shown`);
  if (shown) {
    const host = c.sel === ".od-chart-src" ? page.locator(".chart-card").last() : card;
    const text = await host.innerText();
    check(c.source.test(text), `${label}: source named`);
    for (const piece of c.has || []) check(text.includes(piece), `${label}: card says « ${piece} »`);
    // the source line names the provider AND links its licence: two links at least
    const foot = host.locator(c.foot || ".od-source, .od-chart-src").last();
    const links = await foot.locator("a[href]").count();
    check(links >= 2, `${label}: source and licence linked (${links} links)`);
    // one anatomy for every card: the source and licence line is the card's last line, no chips inside the card
    if (!c.foot && c.sel !== ".od-chart-src") {
      const last = await card.evaluate((e) => e.lastElementChild?.matches("footer, .widget-source") || false);
      check(last, `${label}: the source line is the card's last line`);
      check((await card.locator(".od-next-chip, .chips-row").count()) === 0, `${label}: no chips inside the card`);
    }
    await host.scrollIntoViewIfNeeded();
    await host.screenshot({ path: path.join(SHOTS, `${label}.png`) });
    if (c.ics) {
      // the .ics file is built in the browser (a Blob download): its text holds the card's own days
      const [dl] = await Promise.all([page.waitForEvent("download"), host.locator('[data-act="ics"]').click()]);
      const ics = fs.readFileSync(await dl.path(), "utf8");
      check(/\.ics$/.test(dl.suggestedFilename()) && /^BEGIN:VCALENDAR/.test(ics) && c.ics.test(ics),
        `${label}: .ics export holds the card's days (${dl.suggestedFilename()})`);
    }
    if (c.menu) {
      // the « ⋯ » menu of a place behaves as a menu: Escape closes it (focus back on « ⋯ »), so does a click outside
      const menu = card.locator(".place-menu").first();
      await menu.locator("summary").click();
      check(await menu.evaluate((e) => e.open), `${label}: « ⋯ » opens the place's menu`);
      await page.keyboard.press("Escape");
      check(await menu.evaluate((e) => !e.open && document.activeElement === e.querySelector("summary")),
        `${label}: Escape closes the menu, focus back on « ⋯ »`);
      await menu.locator("summary").click();
      await page.waitForTimeout(150); // the toggle event is asynchronous
      await page.mouse.click(4, 4);
      check(await menu.evaluate((e) => !e.open), `${label}: a click outside closes the menu`);
    }
    if (c.timeChips) await page.waitForSelector(".chips-ghost", { state: "detached", timeout: 8000 }).catch(() => {});
    if (c.timeChips)
      check(!(await page.locator(".chips-row .mchip").allInnerTexts()).some((x) => /camembert|Trie par valeur/.test(x)),
        `${label}: no pie nor sort by value under a series over time`);
    if (c.chips)
      check((await page.locator(".chips-row .mchip").count()) >= c.chips, `${label}: ${c.chips}+ next asks under the answer`);
    if (c.next && width === WIDE && scheme === "light") {
      const chips = page.locator(".chips-row .mchip"); // the card's asks, in the shared chip row under the answer
      check((await chips.count()) >= 2, `${label}: 2-3 next asks`);
      const before = await page.locator(".widget, .chart-card").count();
      await chips.first().click();
      await page.waitForSelector("#btn-send:not([hidden])", { timeout: 30000 });
      await page.waitForTimeout(500);
      check((await page.locator(".turn, [data-turn]").count()) >= 2, `${label}: a next ask starts a new turn`);
      check((await page.locator(".widget, .chart-card").count()) > before, `${label}: the next ask shows its card`);
      await page.screenshot({ path: path.join(SHOTS, `${label}-next.png`), fullPage: false });
    }
  }
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check(overflow <= 1, `${label}: no horizontal scroll (${overflow}px)`);
  check(page.thirdParty.length === 0, `${label}: no third-party request ${page.thirdParty.slice(0, 2).join(" ")}`);
  check(page.csp.length === 0, `${label}: no CSP error`);
  check(page.errors.length === 0, `${label}: no page error ${page.errors.slice(0, 1).join(" ")}`);
  await ctx.close();
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  const browser = await pw.chromium.launch();
  const names = process.argv.slice(2).length ? process.argv.slice(2) : Object.keys(CASES);
  for (const name of names) {
    console.log(name);
    for (const [width, scheme] of [[WIDE, "light"], [360, "dark"], [360, "light"], [WIDE, "dark"]])
      await run(browser, name, CASES[name], width, scheme);
  }
  await browser.close();
  console.log(failures.length ? `${failures.length} FAILED` : "all checks passed");
  process.exit(failures.length ? 1 : 0);
})();
