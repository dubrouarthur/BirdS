// Bird's drawing card on a server (the demo runs the real drawing tool: it needs no network): card shown with its
// title, the SVG drawn from the whitelisted nodes (role img, title and description), a hidden item list, SVG and PNG
// downloads, the source and licence line, 2-3 « Pour continuer » asks that re-draw the next version (continuity: v2
// shown, earlier versions listed); 360 px and 1280 px, light and dark, no horizontal scroll, no third-party request,
// no CSP error. The near misses (a formula, figures to chart) show no drawing.
//
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9484 &
//   BIRD_URL=http://127.0.0.1:9484/ SHOTS=/tmp/drawshots node scripts/draw_ui_smoke.js [case ...]
//
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const pw = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9484/";
const SHOTS = process.env.SHOTS || path.join(process.cwd(), "draw-shots");
const TIMEOUT = Number(process.env.TURN_TIMEOUT || 60000);
const failures = [];

const CASES = {
  sheep: { ask: "dessine-moi un mouton", title: /mouton/i, next: true },
  house: { ask: "dessine une maison, un arbre et un soleil", title: /maison/i },
  "night-cat": { ask: "sketch a cat sitting next to a flower at night", title: /cat/i, lang: "en" },
  birthday: { ask: "un dessin pour l'anniversaire de ma fille : un gâteau et des ballons", title: /anniversaire|gâteau/i },
  logo: { ask: "esquisse un logo avec un oiseau et le nom « Atelier Lune »", title: /logo|oiseau/i },
  // drawing v2: a style (the crayon filter), a pose on a support, a room; « Une autre version » first among the asks
  "cat-crayon": { ask: "un chat qui dort sur un canapé, style crayon", title: /chat/i, next: true, style: "crayon" },
  "fox-autumn": { ask: "un renard dans la forêt en automne, à l'aquarelle", title: /renard/i, style: "watercolor" },
  "city-rain": { ask: "dessine une ville sous la pluie", title: /ville/i },
  // review 03/12/2026: « Une autre version » of a duo keeps both animals (the dog was lost); the style is no title
  "cat-dog": { ask: "dessine un chat et un chien", title: /chat/i, next: true, keep: /chat[\s\S]*chien|chien[\s\S]*chat/i },
  // near misses: a formula (the grapher), figures (a chart): no drawing card
  "no-formula": { ask: "dessine la courbe de x² - 4x + 3", none: true },
  "no-chart": { ask: "dessine un graphique des ventes : janvier 120, février 135, mars 160", none: true },
};

function check(cond, what) {
  if (cond) return console.log(`  ok    ${what}`);
  console.log(`  FAIL  ${what}`);
  failures.push(what);
}

async function open(browser, { width, scheme, lang }) {
  const ctx = await browser.newContext({
    viewport: { width, height: 1400 },
    colorScheme: scheme,
    locale: lang === "en" ? "en-GB" : "fr-FR",
    deviceScaleFactor: width < 500 ? 2 : 1,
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
    await page
      .evaluate(() => {
        const p = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
        localStorage.setItem("bird.prefs", JSON.stringify({ ...p, lang: "en" }));
      })
      .then(() => page.reload())
      .then(() => page.locator("#welcome-start").click({ timeout: 3000 }).catch(() => {}));
  await page.waitForTimeout(300);
  return { ctx, page };
}

async function waitTurn(page) {
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: TIMEOUT });
  await page.waitForTimeout(600);
}

async function ask(page, text) {
  await page.fill("#composer-input", text);
  await page.press("#composer-input", "Enter");
  await waitTurn(page);
}

async function run(browser, name, c, width, scheme) {
  const { ctx, page } = await open(browser, { width, scheme, lang: c.lang });
  const label = `${name}-${width}-${scheme}`;
  await ask(page, c.ask);
  const card = page.locator(".widget-draw").last();
  if (c.none) {
    check((await page.locator(".widget-draw").count()) === 0, `${label}: no drawing card`);
    await page.screenshot({ path: path.join(SHOTS, `${label}.png`), fullPage: false });
  } else {
    const shown = (await card.count()) > 0 && (await card.isVisible());
    check(shown, `${label}: drawing card shown`);
    if (shown) {
      const text = await card.innerText();
      check(c.title.test(text), `${label}: title`);
      check(!/style crayon|aquarelle/i.test(await card.locator(".draw-name").first().innerText()),
        `${label}: the style is not in the title`); // prettier-ignore
      check((await card.locator("svg.draw-svg[role=img] .dr-it").count()) >= 1, `${label}: shapes drawn`);
      check((await card.locator("svg.draw-svg title").count()) === 1, `${label}: svg title`);
      const alt = await card.locator("p.sr-only").first().innerText();
      check(/Dessin|Drawing/.test(alt) && alt.length > 20, `${label}: alt text from the scene (${alt.slice(0, 60)})`);
      check((await card.locator(".sr-only li").count()) >= 1, `${label}: hidden item list`);
      check((await card.locator('[data-act="draw-svg"]').count()) === 1, `${label}: SVG download`);
      check((await card.locator('[data-act="draw-png"]').count()) === 1, `${label}: PNG download`);
      check(/Dessin de Bird|Drawn by Bird/.test(text) && /CC0/.test(text), `${label}: source and licence shown`);
      check((await card.locator("svg [style], svg image, svg foreignObject, svg script").count()) === 0,
        `${label}: no style attribute, image, foreignObject or script in the SVG`); // prettier-ignore
      if (c.style) {
        check((await card.locator(`svg.draw-svg.dr-style-${c.style} filter#dr-fx-${c.style}`).count()) === 1,
          `${label}: style ${c.style} with its own filter`); // prettier-ignore
        const applied = await card.locator("svg.draw-svg .dr-scene").evaluate((g) => getComputedStyle(g).filter);
        check(/url\(/.test(applied), `${label}: the style's filter applied by the stylesheet (${applied.slice(0, 40)})`);
      }
      const box = await card.locator("svg.draw-svg").boundingBox();
      check(box && Math.abs(box.width / box.height - 4 / 3) < 0.03, `${label}: 4:3 drawing`);
      await card.scrollIntoViewIfNeeded();
      await page.screenshot({ path: path.join(SHOTS, `${label}.png`), fullPage: false });
      await card.screenshot({ path: path.join(SHOTS, `${label}-card.png`) });
      if (width === 1280 && scheme === "light") {
        const dl = page.waitForEvent("download", { timeout: 8000 }).catch(() => null);
        await card.locator('[data-act="draw-png"]').click();
        const got = await dl;
        check(got && /\.png$/.test(got.suggestedFilename()), `${label}: PNG downloaded (${got?.suggestedFilename()})`);
      }
      if (c.next && scheme === "light") {
        const next = page.locator(".chips-row .mchip");
        check((await next.count()) >= 2, `${label}: 2-3 next asks`);
        check(/Une autre version|Another version/.test(await next.first().innerText()), `${label}: « Une autre version » first`);
        const before = await page.locator(".widget-draw").count();
        const firstSvg = await card.locator("svg.draw-svg").innerHTML();
        await next.first().click();
        await waitTurn(page);
        check((await page.locator(".widget-draw").count()) > before, `${label}: a next ask re-draws the drawing`);
        const last = page.locator(".widget-draw").last();
        check(/Version 2/.test(await last.innerText()), `${label}: the new version is numbered`);
        check((await last.locator("svg.draw-svg").innerHTML()) !== firstSvg, `${label}: the new version looks different`);
        const again = await page.locator(".chips-row").last().innerText();
        check(/Une autre version|Another version/.test(again), `${label}: « Une autre version » offered again`);
        check((await last.locator('[data-act="draw-versions"]').count()) === 1, `${label}: earlier versions listed`);
        if (c.keep) {
          const items = await last.locator(".sr-only li").allInnerTexts();
          check(c.keep.test(items.join(" ")), `${label}: the new version keeps what was asked (${items.join(", ")})`);
        }
        await last.scrollIntoViewIfNeeded();
        await page.screenshot({ path: path.join(SHOTS, `${label}-next.png`), fullPage: false });
      }
    }
  }
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check(overflow <= 1, `${label}: no horizontal scroll (${overflow}px)`);
  check(page.thirdParty.length === 0, `${label}: no third-party request ${page.thirdParty.slice(0, 2).join(" ")}`);
  check(page.csp.length === 0, `${label}: no CSP error ${page.csp.slice(0, 1).join(" ")}`);
  check(page.errors.length === 0, `${label}: no page error ${page.errors.slice(0, 1).join(" ")}`);
  await ctx.close();
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  const browser = await pw.chromium.launch();
  const names = process.argv.slice(2).length ? process.argv.slice(2) : Object.keys(CASES);
  const layouts = (process.env.LAYOUTS || "1280:light,360:dark,360:light,1280:dark")
    .split(",")
    .map((x) => x.split(":"))
    .map(([w, s]) => [Number(w), s]);
  for (const name of names) {
    console.log(name);
    for (const [width, scheme] of layouts) await run(browser, name, CASES[name], width, scheme);
  }
  await browser.close();
  console.log(failures.length ? `${failures.length} FAILED` : "all checks passed");
  process.exit(failures.length ? 1 : 0);
})();
