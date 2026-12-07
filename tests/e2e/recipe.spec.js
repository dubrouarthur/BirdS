// « Fiche recette » in the browser, on the demo server (the real find_recipe tool on Bird's own demo recipe pages
// of birds/web/static/demo/, no model, no network: the page's schema.org/Recipe read by the harness):
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9617 &
//   BIRD_URL=http://127.0.0.1:9617/ SHOTS=/tmp/shots NODE_PATH=$(npm root -g) node tests/e2e/recipe.spec.js [case ...]
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks per ask: one « Fiche recette » with the recipe's title, its publisher linked (« Recette de … »), the times,
// checkable ingredients, numbered steps, the servings control (− / + rescale the leading quantities, a line with no
// quantity stays, « Revenir à … » restores the recipe's own), « Copier les ingrédients », the source line saying the
// text belongs to its publisher, 2-3 next asks; look-alikes (« recette fiscale », « la recette du succès ») show no
// card; no request to any third party, no CSP or script error, no horizontal scroll. Screenshots at 360 px dark and
// 1280 px light (and the two other pairs).
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9617/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
fs.mkdirSync(OUT, { recursive: true });
const failures = [];

const CASES = {
  crepes: { ask: "recette des crêpes", title: "Crêpes", base: 4, unit: "personnes", site: "Bird · recette de démonstration",
    first: "250 g de farine", plus: { n: 5, first: "313 g de farine", eggs: "5 œufs" }, twice: { n: 8, first: "500 g de farine", frac: "1 c. à café d'extrait de vanille" },
    plain: "Huile pour la poêle", steps: 5, has: ["Préparation", "10 min", "Cuisson", "20 min", "En tout", "1 h 30", "La pâte", "La cuisson"] },
  "crepes-8": { ask: "comment faire des crêpes pour 8 personnes ?", title: "Crêpes", base: 4, start: 8, unit: "personnes",
    site: "Bird · recette de démonstration", first: "500 g de farine", plain: "Huile pour la poêle", steps: 5, has: ["Quantités recalculées par Bird pour 8 personnes"] },
  "pancakes-en": { ask: "a recipe for pancakes", title: "Pancakes", base: 4, unit: "people", site: "Bird · demo recipe", lang: "en",
    first: "1 1/2 cups all-purpose flour", twice: { n: 8, first: "3 cups all-purpose flour", frac: "½ tsp salt" }, plain: "Butter for the pan",
    steps: 4, has: ["Recipe", "Prep", "Cooking", "15 min", "Ingredients", "Steps"] },
  "shopping": { ask: "Liste de courses pour la recette de Crêpes", title: "Crêpes", base: 4, unit: "personnes", site: "Bird · recette de démonstration",
    first: "250 g de farine", plain: "Huile pour la poêle", steps: 5, has: [], answer: "- 250 g de farine" },
  "no-fiscal": { ask: "recette fiscale", none: true },
  "no-state": { ask: "les recettes de l'État en 2025", none: true },
  "no-success": { ask: "quelle est la recette du succès ?", none: true },
  "no-rate": { ask: "taux de recette", none: true },
}; // prettier-ignore

function check(cond, what) {
  if (cond) return;
  console.log(`  FAIL  ${what}`);
  failures.push(what);
}

async function open(browser, width, scheme, lang) {
  const ctx = await browser.newContext({
    viewport: { width, height: 1800 },
    colorScheme: scheme,
    locale: lang === "en" ? "en-GB" : "fr-FR",
    deviceScaleFactor: 1,
  });
  const page = await ctx.newPage();
  page.errors = [];
  page.thirdParty = [];
  page.csp = [];
  page.on("pageerror", (e) => page.errors.push(String(e)));
  page.on(
    "console",
    (m) =>
      /Content Security Policy|Refused to/.test(m.text()) &&
      page.csp.push(m.text()),
  );
  page.on("request", (r) => {
    const u = new globalThis.URL(r.url());
    if (
      !["127.0.0.1", "localhost"].includes(u.hostname) &&
      !u.protocol.startsWith("data") &&
      u.protocol !== "blob:"
    )
      page.thirdParty.push(r.url());
  });
  await page.goto(URL);
  await page
    .locator("#welcome-start")
    .click({ timeout: 6000 })
    .catch(() => {});
  if (lang === "en") {
    await page.evaluate(() => {
      const p = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
      localStorage.setItem("bird.prefs", JSON.stringify({ ...p, lang: "en" }));
    });
    await page.reload();
    await page
      .locator("#welcome-start")
      .click({ timeout: 3000 })
      .catch(() => {});
  }
  await page.waitForTimeout(300);
  return { ctx, page };
}

async function ask(page, text) {
  await page.fill("#composer-input", text);
  await page.press("#composer-input", "Control+Enter");
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 30000 });
  await page.waitForTimeout(400);
}

const firstLine = (card) => card.locator(".rc-ing-text").first().innerText();

async function run(browser, name, c, width, scheme) {
  const { ctx, page } = await open(browser, width, scheme, c.lang);
  const label = `${name}-${width}-${scheme}`;
  await ask(page, c.ask);
  const cards = page.locator(".widget-recipe");
  if (c.none) {
    check((await cards.count()) === 0, `${label}: no recipe card`);
    check(
      (await page.locator(".turn-bird").count()) > 0,
      `${label}: an answer is shown`,
    );
  } else {
    check(
      (await cards.count()) === 1,
      `${label}: one recipe card (${await cards.count()})`,
    );
    const card = cards.last();
    if (await card.count()) {
      const text = await card.innerText();
      check(
        (await card.locator(".rc-name").innerText()) === c.title,
        `${label}: title « ${c.title} »`,
      );
      for (const s of c.has)
        check(text.includes(s), `${label}: card says « ${s} »`);
      // the publisher: named, linked to the page, and the text said to be theirs
      const site = card.locator(".rc-site");
      check(
        (await site.innerText()).includes(c.site),
        `${label}: publisher named (${await site.innerText()})`,
      );
      check(
        /^https:\/\//.test((await site.getAttribute("href")) || ""),
        `${label}: publisher linked`,
      );
      const source = await card.locator(".od-source").innerText();
      check(
        /(appartient à son éditeur|belongs to its publisher)/.test(source),
        `${label}: source line « ${source} »`,
      );
      check(
        (await card.locator(".od-source a[href]").count()) === 1,
        `${label}: source linked`,
      );
      // ingredients: checkable, the first as the recipe (or the servings asked) writes it
      check(
        (await firstLine(card)) === c.first,
        `${label}: first ingredient « ${await firstLine(card)} »`,
      );
      const boxes = card.locator(".rc-check");
      check(
        (await boxes.count()) === 8,
        `${label}: 8 checkable ingredients (${await boxes.count()})`,
      );
      await card.locator(".rc-ing-label").nth(1).click();
      check(
        await boxes.nth(1).isChecked(),
        `${label}: an ingredient can be ticked`,
      );
      check(
        (await card.locator(".rc-step-row").count()) === c.steps,
        `${label}: ${c.steps} steps`,
      );
      check(
        (await card.locator(".rc-num").last().innerText()) === String(c.steps),
        `${label}: steps numbered to ${c.steps}`,
      );
      // the servings control
      const count = card.locator(".rc-count");
      check(
        (await count.innerText()) === `${c.start || c.base} ${c.unit}`,
        `${label}: servings « ${await count.innerText()} »`,
      );
      const less = card.locator(".rc-less");
      const more = card.locator(".rc-more");
      check(
        !!(await less.getAttribute("aria-label")) &&
          !!(await more.getAttribute("aria-label")),
        `${label}: − / + are named`,
      );
      if (c.plus) {
        await more.click();
        check(
          (await count.innerText()) === `${c.plus.n} ${c.unit}`,
          `${label}: + gives ${c.plus.n}`,
        );
        check(
          (await firstLine(card)) === c.plus.first,
          `${label}: + rescales « ${await firstLine(card)} »`,
        );
        check(
          (await card.innerText()).includes(c.plus.eggs),
          `${label}: + rescales the eggs`,
        );
        await less.click();
        check(
          (await firstLine(card)) === c.first,
          `${label}: − comes back to the recipe`,
        );
      }
      if (c.twice) {
        for (let i = c.base; i < c.twice.n; i += 1) await more.click();
        check(
          (await firstLine(card)) === c.twice.first,
          `${label}: x2 gives « ${await firstLine(card)} »`,
        );
        const all = await card.locator(".rc-ings").innerText();
        check(
          all.includes(c.twice.frac),
          `${label}: the fraction is rescaled (${c.twice.frac})`,
        );
        check(
          all.includes(c.plain),
          `${label}: a line with no quantity stays as it is`,
        );
        check(
          await boxes.nth(1).isChecked(),
          `${label}: the tick survives a change of servings`,
        );
        check(
          await card.locator(".rc-scaled").isVisible(),
          `${label}: the card says the quantities were rescaled`,
        );
      }
      if (c.start) {
        check(
          await card.locator(".rc-scaled").isVisible(),
          `${label}: opened on the servings asked, and says so`,
        );
        if (width === 1280) {
          await card.locator(".rc-reset").click();
          check(
            (await count.innerText()) === `${c.base} ${c.unit}`,
            `${label}: « Revenir à » restores the recipe's servings`,
          );
          check(
            (await firstLine(card)) === "250 g de farine",
            `${label}: and its quantities`,
          );
          check(
            await card.locator(".rc-scaled").isHidden(),
            `${label}: no rescaling note at the recipe's own servings`,
          );
          for (let i = c.base; i < c.start; i += 1) await more.click();
        }
      }
      check(
        (await card.locator(".rc-copy").count()) === 1,
        `${label}: « Copier les ingrédients »`,
      );
      if (c.answer) {
        const said = await page.locator(".turn-bird").last().innerText();
        check(
          said.includes(c.answer.replace(/^- /, "")),
          `${label}: the shopping list holds the recipe's own lines`,
        );
      }
      const chips = page
        .locator(".turn-bird")
        .last()
        .locator(".chips-row .mchip");
      const n = await chips.count();
      check(n >= 2 && n <= 4, `${label}: 2-3 next asks (${n})`);
      const box = await card.boundingBox();
      check(box && box.width <= width, `${label}: card fits the screen`);
      await card.scrollIntoViewIfNeeded();
      await card.screenshot({ path: path.join(OUT, `recipe-${label}.png`) });
      if (width === 1280 && scheme === "light")
        await page.screenshot({
          path: path.join(OUT, `recipe-${label}-page.png`),
          fullPage: true,
        });
    }
  }
  const overflow = await page.evaluate(
    () =>
      document.documentElement.scrollWidth -
      document.documentElement.clientWidth,
  );
  check(overflow <= 1, `${label}: no horizontal scroll (${overflow}px)`);
  check(
    page.thirdParty.length === 0,
    `${label}: no third-party request ${page.thirdParty.slice(0, 2).join(" ")}`,
  );
  check(page.csp.length === 0, `${label}: no CSP error`);
  check(
    page.errors.length === 0,
    `${label}: no page error ${page.errors.slice(0, 1).join(" ")}`,
  );
  await ctx.close();
}

(async () => {
  const browser = await chromium.launch();
  const names = process.argv.slice(2).length
    ? process.argv.slice(2)
    : Object.keys(CASES);
  let n = 0;
  for (const name of names)
    for (const [width, scheme] of [
      [360, "dark"],
      [1280, "light"],
      [360, "light"],
      [1280, "dark"],
    ]) {
      await run(browser, name, CASES[name], width, scheme);
      n += 1;
    }
  await browser.close();
  console.log(
    failures.length
      ? `${failures.length} FAILED`
      : `ok: ${n} runs (${names.length} asks x 4 configs), no third-party request, no CSP error, no overflow`,
  );
  process.exit(failures.length ? 1 : 0);
})();
