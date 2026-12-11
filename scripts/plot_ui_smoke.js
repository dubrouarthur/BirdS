// The scientific graph card on a server (the demo runs the real grapher: it needs no network): card shown with its
// legend in readable notation, graded axes, the curves drawn and cut at asymptotes, the remarkable points marked and
// listed, a text description, PNG and SVG exports, the source and licence line, 2-3 « Pour continuer » asks that
// re-draw the updated graph (continuity); 360 px and 1280 px, light and dark, no horizontal scroll, no third-party
// request, no CSP error. The near misses (figures to chart, « fonction de la mitochondrie ») show no graph.
//
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9483 &
//   BIRD_URL=http://127.0.0.1:9483/ SHOTS=/tmp/plotshots node scripts/plot_ui_smoke.js [case ...]
//
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const pw = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9483/";
const SHOTS = process.env.SHOTS || path.join(process.cwd(), "plot-shots");
const TIMEOUT = Number(process.env.TURN_TIMEOUT || 60000);
const failures = [];

const CASES = {
  trig: {
    ask: "trace sin(x) et cos(x) entre -2π et 2π",
    legend: /y = sin x[\s\S]*y = cos x/,
    points: 5,
    pi: true,
    next: true,
  },
  roots: {
    ask: "courbe de x² - 4x + 3, où s'annule-t-elle ?",
    legend: /y = x² − 4x \+ 3/,
    points: 3,
    text: /x = 1[\s\S]*x = 3/,
    edit: true,
  },
  polar: {
    ask: "trace la cardioïde r = 1 + cos θ",
    legend: /r = 1 \+ cos θ/,
    points: 0,
  },
  gauss: { ask: "plot e^-x²", legend: /y = e\^\(−x²\)/, points: 1, lang: "en" },
  tan: {
    ask: "trace tan(x) sur [-π ; π]",
    legend: /y = tan/,
    points: 1,
    cuts: true,
  },
  // near misses: figures to chart, another sense of « fonction »: no graph card
  "no-data": {
    ask: "graphique des ventes : janvier 120, février 135, mars 160",
    none: true,
  },
  "no-bio": { ask: "fonction de la mitochondrie", none: true },
};

function check(cond, what) {
  if (cond) return console.log(`  ok    ${what}`);
  console.log(`  FAIL  ${what}`);
  failures.push(what);
}

async function open(browser, { width, scheme, lang }) {
  const ctx = await browser.newContext({
    viewport: { width, height: 2000 },
    colorScheme: scheme,
    locale: lang === "en" ? "en-GB" : "fr-FR",
    deviceScaleFactor: width < 500 ? 2 : 1,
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
  if (lang === "en")
    await page
      .evaluate(() => {
        const p = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
        localStorage.setItem(
          "bird.prefs",
          JSON.stringify({ ...p, lang: "en" }),
        );
      })
      .then(() => page.reload())
      .then(() =>
        page
          .locator("#welcome-start")
          .click({ timeout: 3000 })
          .catch(() => {}),
      );
  await page.waitForTimeout(300);
  return { ctx, page };
}

async function waitTurn(page) {
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: TIMEOUT });
  await page.waitForTimeout(500);
}

async function ask(page, text) {
  await page.fill("#composer-input", text);
  await page.press("#composer-input", "Enter");
  await waitTurn(page);
}

// The card as a grapher: the first picture is the harness's; then the keyboard zooms, moves and follows the curve,
// a formula is edited in place (a free letter becomes a slider, a formula that does not parse says why and keeps the
// last curve) and « Réinitialiser » returns to the harness's picture.
async function grapher(page, card, label, c) {
  const area = card.locator(".plot-area");
  const meta = () => card.locator(".plot-meta").innerText();
  const first = await card.locator("svg .plot-curve").first().getAttribute("d");
  const moved = /vue déplacée|view moved/;
  const edited = /modifié dans la fiche|edited in the card/;
  check(!moved.test(await meta()) && !edited.test(await meta()), `${label}: first picture untouched`);
  const inputs = card.locator(".plot-rows .plot-input");
  check((await inputs.count()) >= 1, `${label}: formulas editable in the card`);
  const formula = await inputs.first().inputValue();
  const title = await card.locator(".plot-name").innerText();
  check(formula.length > 2 && title.includes(formula), `${label}: the box holds the readable formula (${formula})`);
  await area.focus();
  await page.keyboard.press("+");
  await page.keyboard.press("ArrowRight");
  await page.waitForTimeout(450);
  check(moved.test(await meta()), `${label}: + and arrows zoom and move the view`);
  check((await card.locator("svg .plot-curve").count()) >= 1, `${label}: curves re-sampled on the new window`);
  check((await card.locator("svg .chart-tick").count()) >= 4, `${label}: axes follow`);
  await page.keyboard.press("t");
  await page.waitForTimeout(150); // the window follows the point when it would leave the frame
  const t1 = await card.locator(".plot-tip").innerText();
  await page.keyboard.press("ArrowRight");
  await page.waitForTimeout(150);
  const t2 = await card.locator(".plot-tip").innerText();
  check(t1.length > 5 && t2.length > 5 && t1 !== t2, `${label}: T follows the curve (${t2.slice(0, 44)})`);
  check((await card.locator("svg .plot-trace").count()) === 1, `${label}: the traced point is drawn`);
  await page.keyboard.press("Escape");
  await page.keyboard.press("0");
  await page.waitForTimeout(450);
  check(!moved.test(await meta()), `${label}: 0 returns to the first view`);
  check((await card.locator("svg .plot-curve").first().getAttribute("d")) === first, `${label}: and to the harness's own curve`);
  // drag with the pointer
  const box = await card.locator("svg.plot-svg").boundingBox();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 - 60, box.y + box.height / 2 + 10, { steps: 4 });
  await page.mouse.up();
  await page.waitForTimeout(450);
  check(moved.test(await meta()), `${label}: drag moves the view`);
  if (c.edit) {
    await inputs.first().fill("a x^2 + 1");
    await page.waitForTimeout(450);
    check(edited.test(await meta()), `${label}: an edited formula is marked as edited`);
    check((await card.locator(".plot-range").count()) === 1, `${label}: a free letter becomes a slider`);
    const before = await card.locator("svg .plot-curve").first().getAttribute("d");
    await card.locator(".plot-range").focus();
    await page.keyboard.press("ArrowRight");
    await page.keyboard.press("ArrowRight");
    await page.waitForTimeout(450);
    check((await card.locator("svg .plot-curve").first().getAttribute("d")) !== before, `${label}: the curve follows the slider`);
    await inputs.first().fill("a x^2 + (");
    await page.waitForTimeout(300);
    const err = await card.locator(".plot-err").first().innerText();
    check(err.length > 5, `${label}: a clear inline error (${err})`);
    check((await inputs.first().getAttribute("aria-invalid")) === "true", `${label}: the box is marked invalid`);
    check((await card.locator("svg .plot-curve").count()) >= 1, `${label}: the last valid curve stays`);
    await card.locator(".plot-area").scrollIntoViewIfNeeded();
    await card.screenshot({ path: path.join(SHOTS, `${label}-edited.png`) });
  }
  await card.locator('[data-act="plot-reset"]').click();
  await page.waitForTimeout(450);
  check(!moved.test(await meta()) && !edited.test(await meta()), `${label}: « Réinitialiser » returns to Bird's graph`);
  check((await card.locator("svg .plot-curve").first().getAttribute("d")) === first, `${label}: the harness's curve again`);
  check((await inputs.first().inputValue()) === formula, `${label}: and its formula`);
  check(await card.locator('[data-act="plot-reset"]').isHidden(), `${label}: nothing left to reset`);
}

async function run(browser, name, c, width, scheme) {
  const { ctx, page } = await open(browser, { width, scheme, lang: c.lang });
  const label = `${name}-${width}-${scheme}`;
  await ask(page, c.ask);
  const card = page.locator(".widget-plot").last();
  if (c.none) {
    check(
      (await page.locator(".widget-plot").count()) === 0,
      `${label}: no graph card`,
    );
    await page.screenshot({
      path: path.join(SHOTS, `${label}.png`),
      fullPage: false,
    });
  } else {
    const shown = (await card.count()) > 0 && (await card.isVisible());
    check(shown, `${label}: graph card shown`);
    if (shown) {
      const text = await card.innerText();
      check(c.legend.test(text), `${label}: legend in readable notation`);
      check(
        (await card.locator("svg .plot-curve").count()) >= 1,
        `${label}: curves drawn`,
      );
      check(
        (await card.locator("svg .chart-tick").count()) >= 6,
        `${label}: graded axes`,
      );
      check(
        (await card.locator("svg .plot-grid").count()) >= 4,
        `${label}: light grid`,
      );
      const pts = await card.locator("svg .plot-pt").count();
      check(pts >= c.points, `${label}: remarkable points marked (${pts})`);
      if (c.text)
        check(c.text.test(text), `${label}: points listed with their values`);
      if (c.pi)
        check(
          /π/.test(
            await card
              .locator("svg")
              .innerText()
              .catch(() => ""),
          ) || /π/.test(text),
          `${label}: π ticks`,
        );
      if (c.cuts) {
        const d = await card
          .locator("svg .plot-curve")
          .first()
          .getAttribute("d");
        check(
          (d.match(/M/g) || []).length >= 2,
          `${label}: curve cut at the asymptote`,
        );
      }
      const desc = await card.locator(".sr-only").first().innerText();
      check(desc.length > 30, `${label}: text description for screen readers`);
      check(
        (await card.locator('[data-act="plot-png"]').count()) === 1,
        `${label}: PNG export`,
      );
      check(
        (await card.locator('[data-act="plot-svg"]').count()) === 1,
        `${label}: SVG export`,
      );
      check(/Calcul de Bird|Computed by Bird/.test(text) && /Libre réutilisation|Free to reuse/.test(text),
            `${label}: source and licence shown`); // prettier-ignore
      await card.scrollIntoViewIfNeeded();
      await page.screenshot({
        path: path.join(SHOTS, `${label}.png`),
        fullPage: false,
      });
      await card.screenshot({ path: path.join(SHOTS, `${label}-card.png`) });
      if (pts > 0) {
        await card.locator(".plot-area").focus();
        await page.keyboard.press("PageDown");
        const tip = await card.locator(".plot-tip").innerText();
        check(
          tip.length > 3,
          `${label}: keyboard steps through the points (${tip.slice(0, 40)})`,
        );
        await page.keyboard.press("Escape");
      }
      await grapher(page, card, label, c);
      if (c.next && width === 1280 && scheme === "light") {
        const next = page.locator(".chips-row .mchip"); // the card's asks, in the chip row under the answer
        check((await next.count()) >= 2, `${label}: 2-3 next asks`);
        const before = await page.locator(".widget-plot").count();
        await next.first().click(); // « … avec la dérivée »
        await waitTurn(page);
        check(
          (await page.locator(".widget-plot").count()) > before,
          `${label}: a next ask re-draws the graph`,
        );
        const last = page.locator(".widget-plot").last();
        check(
          (await last.locator("svg .plot-curve").count()) >= 3,
          `${label}: the updated graph has the derivative`,
        );
        await last.scrollIntoViewIfNeeded();
        await page.screenshot({
          path: path.join(SHOTS, `${label}-next.png`),
          fullPage: false,
        });
      }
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
  fs.mkdirSync(SHOTS, { recursive: true });
  const browser = await pw.chromium.launch();
  const names = process.argv.slice(2).length
    ? process.argv.slice(2)
    : Object.keys(CASES);
  const layouts = (
    process.env.LAYOUTS || "1280:light,360:dark,360:light,1280:dark"
  )
    .split(",")
    .map((x) => x.split(":"))
    .map(([w, s]) => [Number(w), s]);
  for (const name of names) {
    console.log(name);
    for (const [width, scheme] of layouts)
      await run(browser, name, CASES[name], width, scheme);
  }
  await browser.close();
  console.log(
    failures.length ? `${failures.length} FAILED` : "all checks passed",
  );
  process.exit(failures.length ? 1 : 0);
})();
