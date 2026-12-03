// Design edits in the canvas, on the demo server (no model; EditIntent's offline rules stand in for the model's
// short JSON, the code does the edit): a document from a template (boilerplate), a section put on two columns (a new
// version, the .cv-cols box, 2-3 chips), the brand's colours and font applied (CSSOM variables, the font file loaded
// from our own origin, the .pptx carrying the colour), a deck slide refused two columns because of its picture (the
// nearest layout + the chip that would allow it), an unknown component (« jauge ») shown as the nearest one, never an
// empty block, and a kit page (boilerplate) given a pricing section from the kit's own component, prices
// « [à compléter] » (nothing invented). 1280 and 360 px, light and dark; no third-party request.
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9377 &
//   BIRD_URL=http://127.0.0.1:9377/ SHOTS=/tmp/shots node tests/e2e/canvas_design.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const { chooseDownload, openReady, versionCount } = require("./canvas-ui.js");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9377/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";

function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}

async function idle(page) {
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
}

async function say(page, text) {
  if (await page.evaluate(() => !!document.querySelector(".main")?.inert))
    await page.locator('#canvas [data-k="close"]').click();
  await page.fill("#composer-input", text);
  await page.keyboard.press("Control+Enter");
  await page.waitForTimeout(150);
  await idle(page);
  if (
    (await page.evaluate(() => matchMedia("(max-width: 1000px)").matches)) &&
    !(await page.locator("#canvas:not([hidden])").count())
  )
    await openReady(page);
  await page.waitForTimeout(300);
}

/** The chips under the last answer (the next steps), once their labels are drawn (they arrive as placeholders). */
async function chips(page) {
  await page
    .waitForFunction(
      () => {
        const row = [...document.querySelectorAll(".chips-row")].at(-1);
        const c = row ? [...row.querySelectorAll(".mchip")] : [];
        return c.length > 0 && c.every((x) => x.innerText.trim());
      },
      null,
      { timeout: 15000 },
    )
    .catch(() => {});
  const row = page.locator(".chips-row").last();
  return (await row.locator(".mchip").allInnerTexts()).map((x) => x.trim()).filter(Boolean);
}

async function shownFrame(page) {
  await page.waitForSelector("#canvas .cv-frame:not(.cv-loading)", { timeout: 15000 });
  const handles = await page.$$("#canvas .cv-frame:not(.cv-loading)");
  return handles.at(-1).contentFrame();
}

async function shot(page, file) {
  await chips(page); // the next steps drawn (not their placeholders) in the picture looked at
  await page.waitForTimeout(500);
  await page.screenshot({ path: path.join(SHOTS, file) });
}

async function fresh(browser, options, scheme) {
  const ctx = await browser.newContext({ ...options, locale: "fr-FR", colorScheme: scheme, acceptDownloads: true });
  // an init script runs in every frame, the sandboxed preview of a page too (no storage there: it throws). That was
  // the « SecurityError: localStorage » of the design audit (item 10): the test's own script, not the page's.
  await ctx.addInitScript(() => {
    if (window.top !== window) return;
    localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true }));
  });
  const page = await ctx.newPage();
  page.errors = [];
  page.external = [];
  page.on("pageerror", (e) => page.errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && page.errors.push(m.text()));
  page.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith(URL) && !/^(blob|data|about):/.test(u)) page.external.push(u);
  });
  await page.goto(URL);
  return { ctx, page };
}

async function docFlow(browser, options, scheme, tag) {
  const { ctx, page } = await fresh(browser, options, scheme);
  // 1. a document from a template (the « rapport » boilerplate: cover, contents, numbered sections)
  await say(page, "Rédige un document Word : rapport sur la mobilité douce dans notre ville");
  await page.waitForSelector("#canvas:not([hidden]) .cv-doc .cv-a4", { timeout: 15000 });
  const kicker = (await page.locator("#canvas .cv-kicker").first().innerText()).toLowerCase();
  check(/rapport/.test(kicker), `${tag} doc: the template's name on the page (${kicker})`);
  const heads = await page.locator("#canvas .cv-h1").allInnerTexts();
  check(heads.length >= 4, `${tag} doc: the template's numbered sections (${heads.join(" | ")})`);
  const second = heads[1].replace(/^\d+\.\s*/, "");
  await shot(page, `design-${tag}-1-doc-boilerplate.png`);

  // 2. a structural change: the section on two columns, a new version, chips
  const v0 = await versionCount(page);
  await say(page, `Mets la section ${second} sur deux colonnes`);
  check((await versionCount(page)) === v0 + 1, `${tag} columns: a new version (${v0} → ${v0 + 1})`);
  check((await page.locator("#canvas .cv-cols").count()) === 1, `${tag} columns: the section in a two-column box`);
  const cols = String(await page.locator("#canvas .cv-cols").first().evaluate((e) => getComputedStyle(e).gridTemplateColumns.split(" ").length));
  check(cols === (tag.startsWith("phone") ? "1" : "2"), `${tag} columns: ${cols} column(s) at this width`);
  const said = await page.locator(".turn-bird .md").last().innerText();
  check(/colonnes/i.test(said), `${tag} columns: the answer says what changed (${said.slice(0, 80)})`);
  const c2 = await chips(page);
  check(c2.length >= 2 && c2.length <= 3, `${tag} columns: next-step chips (${c2.join(" | ")})`);
  await page.locator("#canvas .cv-cols").first().scrollIntoViewIfNeeded();
  await shot(page, `design-${tag}-2-doc-columns.png`);

  // 3. the brand kit: colours and font named in the words (never invented), applied by tokens
  await say(page, "Change les couleurs : violet #6D28D9 et police Poppins");
  check((await versionCount(page)) === v0 + 2, `${tag} brand: a new version`);
  const look = await page.evaluate(() => {
    const b = document.querySelector("#canvas .cv-body");
    return {
      accent: b?.style.getPropertyValue("--d-accent") || "",
      sans: b?.style.getPropertyValue("--deck-sans") || "",
      font: !!document.querySelector('link[href$="canvas-fonts.css"]'),
      cls: b?.className || "",
    };
  });
  check(/#6d28d9/i.test(look.accent), `${tag} brand: the accent variable is the colour asked (${look.accent})`);
  check(/Poppins/.test(look.sans) && look.font, `${tag} brand: Poppins set and its font file linked`);
  await page.waitForFunction(() => document.fonts.check('16px "Poppins"'), null, { timeout: 5000 }).catch(() => {});
  const label = await page.locator(".turn-bird .md").last().innerText();
  check(/#6D28D9/i.test(label) && /Poppins/.test(label), `${tag} brand: the answer names the colour and the font`);
  await page.locator("#canvas .cv-a4").first().scrollIntoViewIfNeeded();
  await shot(page, `design-${tag}-3-doc-brand.png`);

  // 4. a colour the words do not give is never invented: the brand ask without colours asks for them
  await say(page, "Mets les couleurs de ma marque");
  check((await versionCount(page)) === v0 + 2, `${tag} brand without colours: no new version`);
  const c4 = (await chips(page)).join(" | ");
  check(/couleurs/i.test(c4), `${tag} brand without colours: a chip asks for them (${c4})`);
  // the chip writes the start of the message (the person's own colours), it never sends an example as theirs
  await page.locator(".chips-row").last().locator(".mchip", { hasText: /couleurs/i }).first().click();
  await page.waitForTimeout(200);
  const typed = await page.inputValue("#composer-input");
  check(/^Mes couleurs : $/.test(typed) && (await versionCount(page)) === v0 + 2,
    `${tag} brand chip: fills the composer (« ${typed} »), nothing sent, no version`);
  await shot(page, `design-${tag}-4-brand-chip-fill.png`);
  await page.fill("#composer-input", "");
  await ctx.close();
  return page;
}

async function deckFlow(browser, options, scheme, tag) {
  const { ctx, page } = await fresh(browser, options, scheme);
  await say(page, "Fais une présentation sur le plan vélo 2027 de notre ville");
  await page.waitForSelector("#canvas:not([hidden]) .cv-deck .cv-slide", { timeout: 15000 });
  const v0 = await versionCount(page);
  // a slide with a picture cannot run in two columns: the nearest layout is applied, and the chip that would allow it
  const pic = await page.evaluate(() => {
    const s = [...document.querySelectorAll("#canvas .cv-slide")];
    // (the cover is slide 1, as on the slide footer: the slide at index i is « la diapo i + 1 », patch.first_no)
    return s.findIndex((x, i) => i > 0 && x.querySelector("img, .cv-figure, .cv-img"));
  });
  check(pic > 0, `${tag} deck: content slide ${pic + 1} has a picture`);
  await say(page, `Mets la diapo ${pic + 1} en deux colonnes`);
  const said = await page.locator(".turn-bird .md").last().innerText();
  check((await versionCount(page)) === v0 + 1, `${tag} relayout: a new version, never a silent « pas modifié »`);
  const c1 = (await chips(page)).join(" | ");
  check(/image|photo/i.test(c1 + said), `${tag} relayout: the alternative and the chip (${said.slice(0, 90)} / ${c1})`);
  await shot(page, `design-${tag}-4-deck-relayout.png`);

  // an unknown component, a gauge: shown as its nearest built-in (a key figure), never an empty block
  await say(page, "Ajoute une jauge du taux de remplissage");
  const said2 = await page.locator(".turn-bird .md").last().innerText();
  check((await versionCount(page)) === v0 + 2, `${tag} gauge: a new version (${said2.slice(0, 80)})`);
  const empty = await page.evaluate(
    () =>
      [...document.querySelectorAll("#canvas .cv-slide")].filter(
        (s) => (s.innerText || "").trim().split(/\n+/).filter(Boolean).length < 2,
      ).length,
  );
  check(empty === 0, `${tag} gauge: no empty slide`);
  await page.locator("#canvas .cv-slide").last().scrollIntoViewIfNeeded();
  await shot(page, `design-${tag}-5-deck-gauge.png`);

  // the brand on the deck, and the .pptx carries it
  await say(page, "Change les couleurs : violet #6D28D9 et police Poppins");
  await page.locator("#canvas .cv-slide").first().scrollIntoViewIfNeeded();
  await shot(page, `design-${tag}-6-deck-brand.png`);
  if (!tag.startsWith("phone")) {
    const [dl] = await Promise.all([page.waitForEvent("download", { timeout: 30000 }), chooseDownload(page, "pptx")]);
    const file = path.join(SHOTS, `design-${tag}.pptx`);
    await dl.saveAs(file);
    const { execFileSync } = require("child_process");
    const xml = execFileSync("unzip", ["-p", file, "ppt/slides/*.xml", "ppt/theme/*.xml"], { maxBuffer: 1 << 26 })
      .toString()
      .toUpperCase();
    check(xml.includes("6D28D9"), `${tag} brand: the .pptx carries #6D28D9`);
    check(/POPPINS/.test(xml), `${tag} brand: the .pptx names Poppins`);
  }
  await ctx.close();
  return page;
}

async function siteFlow(browser, options, scheme, tag) {
  const { ctx, page } = await fresh(browser, options, scheme);
  // a page from a kit template (boilerplate), then a custom section from the kit's own component
  await say(page, "Crée un site vitrine pour un atelier de vélos");
  let frame = await shownFrame(page);
  check((await frame.locator("section").count()) >= 2, `${tag} site: the kit page has its sections`);
  await shot(page, `design-${tag}-7-site-boilerplate.png`);
  const v0 = await versionCount(page);
  await say(page, "Ajoute une section tarifs");
  check((await versionCount(page)) === v0 + 1, `${tag} site pricing: a new version`);
  frame = await shownFrame(page);
  const pricing = frame.locator('[data-section="pricing"]');
  check((await pricing.count()) === 1, `${tag} site pricing: the kit's pricing section`);
  const txt = await pricing.innerText();
  check(/compléter/.test(txt) && !/\d+\s?€/.test(txt), `${tag} site pricing: no invented price`);
  await pricing.scrollIntoViewIfNeeded();
  await shot(page, `design-${tag}-8-site-pricing.png`);
  // the brand colour on the site: only tokens.css changes
  await say(page, "Passe le site en violet #6D28D9");
  frame = await shownFrame(page);
  const accent = await frame.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--accent"));
  const hex = accent.trim().toLowerCase();
  if (scheme === "light") check(hex === "#6d28d9", `${tag} site brand: --accent ${hex}, the colour asked`);
  else {
    // dark mode: the same violet made lighter for contrast on a dark page (tokens.kit_css, AA clamp)
    const [r, g, bl] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
    check(bl > r && r > g && bl > 200, `${tag} site brand: --accent ${hex}, the violet lightened for the dark page`);
  }
  await shot(page, `design-${tag}-9-site-brand.png`);
  await ctx.close();
  return page;
}

async function run(name, options, scheme) {
  console.log(`${name} (${scheme})`);
  const browser = await chromium.launch();
  const tag = `${name}-${scheme}`;
  const pages = [];
  try {
    if (!ONLY || ONLY === "doc") pages.push(await docFlow(browser, options, scheme, tag));
    if (!ONLY || ONLY === "deck") pages.push(await deckFlow(browser, options, scheme, tag));
    if (!ONLY || ONLY === "site") pages.push(await siteFlow(browser, options, scheme, tag));
  } finally {
    await browser.close();
  }
  const errors = pages.flatMap((p) => p.errors);
  const external = pages.flatMap((p) => p.external);
  check(errors.length === 0, `${tag}: no page error (${errors.slice(0, 3).join(" ; ")})`);
  check(external.length === 0, `${tag}: no third-party request (${external.slice(0, 3).join(" ")})`);
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  const desktop = { viewport: { width: 1280, height: 860 } };
  const phone = { viewport: { width: 360, height: 760 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 };
  await run("desktop", desktop, "light");
  await run("desktop", desktop, "dark");
  await run("phone", phone, "light");
  await run("phone", phone, "dark");
  console.log("canvas design: all checks passed");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
