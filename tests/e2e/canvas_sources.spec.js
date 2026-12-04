// The sources of a deck in the real app (birds/canvas/citations.py, canvas.js): chips that name and link their
// source on a slide that mixes sources, the slide's one source in its footer, the « Sources » slide (rows, short
// links, no raw address), and the rules a chip must keep: Enter or a click opens it and never starts editing the
// text around it; on a phone, touching a chip, a credit's ⓘ or the footer link never opens the presenter; its
// tooltip reads on the night theme.
//   .venv/bin/python tests/e2e/canvas_sources_server.py 9263 &
//   BIRD_URL=http://127.0.0.1:9263/ SHOTS=/tmp/shots node tests/e2e/canvas_sources.spec.js [phone|desktop] [light|dark]
const { chromium, devices } = require("playwright");
const fs = require("fs");
const path = require("path");
const { openReady, pickTheme } = require("./canvas-ui.js");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9263/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
fs.mkdirSync(SHOTS, { recursive: true });
const MIXED = "Fais une présentation sur le travail à distance des salariés français pour le comité de direction";
const ONE = "Fais une présentation sur la prise de la Bastille pour des collégiens";

function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}

async function ask(page, words) {
  await page.locator("#composer-input").fill(words);
  await page.locator("#btn-send").click();
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]') && !!document.querySelector(".turn-bird"), null, { timeout: 120000 });
  await page.waitForTimeout(800);
  await openReady(page);
  await page.waitForSelector("#canvas .cv-L-sources", { timeout: 30000 });
}

async function run(name, options, scheme) {
  console.log(`${name} ${scheme}`);
  // a loaded machine: no /dev/shm, one process (BIRD_E2E_LIGHT=1)
  const light = process.env.BIRD_E2E_LIGHT ? ["--disable-dev-shm-usage", "--single-process", "--no-zygote"] : [];
  const browser = await chromium.launch({ args: light });
  const ctx = await browser.newContext({ ...options, locale: "fr-FR", colorScheme: scheme });
  await ctx.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true })));
  const page = await ctx.newPage();
  const errors = [];
  const external = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith(URL) && !/^(blob|data|about):/.test(u)) external.push(u);
  });
  ctx.on("page", (p) => p.close().catch(() => {}));
  // the browser never follows a source link to the web during the test: only the attempt is recorded
  await ctx.route((u) => !String(u).startsWith(URL), (route) => route.abort());
  await page.goto(URL);
  await page.locator("#welcome-start").click({ timeout: 3000 }).catch(() => {});
  const tag = `${name}-${scheme}`;

  // 1. a deck that mixes three sources: chips, each named and linked
  await ask(page, MIXED);
  const chips = page.locator("#canvas .cv-slide .cv-cite a");
  const n = await chips.count();
  check(n >= 6, `${name}: chips on the slides that mix sources (${n})`);
  const hrefs = await chips.evaluateAll((as) => as.map((a) => [a.href, a.rel, a.getAttribute("aria-label")]));
  check(hrefs.every(([h, rel, label]) => /^https:\/\//.test(h) && rel.includes("noopener") && label && label.length > 4),
        `${name}: every chip links its source over https, noopener, with a spoken name`); // prettier-ignore
  const src = page.locator("#canvas .cv-L-sources .cv-src-list > li");
  check((await src.count()) === 3, `${name}: the Sources slide has one row per cited source`);
  const raw = await page.locator("#canvas .cv-slide").evaluateAll((els) =>
    els.flatMap((s) => [...s.querySelectorAll("*")].filter((e) => !e.closest(".cv-src-u, a") && e.children.length === 0 && /https?:\/\//.test(e.textContent))).length);
  check(raw === 0, `${name}: no raw address printed on a slide`);
  await page.locator("#canvas .cv-L-sources").first().screenshot({ path: `${SHOTS}/sources-${tag}.png` });

  if (name === "desktop") {
    // 2. the keyboard: Enter on a chip opens its link, never the editing of the point around it
    const chip = chips.first();
    await chip.focus();
    let opened = ctx.waitForEvent("page", { timeout: 5000 }).catch(() => null);
    await page.keyboard.press("Enter");
    check(!!(await opened), "desktop: Enter on a chip opens its source");
    check((await page.locator("#canvas .is-editing").count()) === 0, "desktop: Enter on a chip never starts editing");
    await page.bringToFront();
    opened = ctx.waitForEvent("page", { timeout: 5000 }).catch(() => null);
    await chip.click();
    check(!!(await opened), "desktop: a click on a chip opens its source");
    check((await page.locator("#canvas .is-editing").count()) === 0, "desktop: a click on a chip never starts editing");
    // 3. the tooltip on the night theme: a dark tip, light text
    await pickTheme(page, "night").catch(() => {});
    await page.waitForTimeout(300);
    const tipChip = page.locator("#canvas .cv-slide .cv-cite > [data-tip]").first();
    await tipChip.hover();
    await page.waitForTimeout(150);
    const tip = await page.evaluate(() => {
      const el = document.querySelector(".cv-cite-tip:not([hidden])");
      const s = el && getComputedStyle(el);
      return el ? [s.backgroundColor, s.color] : [];
    });
    check(tip[0] === "rgb(22, 27, 38)" && tip[1] === "rgb(255, 255, 255)", `desktop: the tooltip reads on the night theme (${tip})`);
    // 3b. a chip near the slide's right edge: the whole tip shows, never cut by the slide body (review 04/12/2026);
    // the focus scrolls the chip into view, the tip follows it
    await page.locator("#canvas .cv-slide-wrap").nth(1).screenshot({ path: `${SHOTS}/chips-night-${tag}.png` });
    await page.mouse.click(1020, 78); // a press beside the theme menu closes it
    await page.keyboard.press("Shift"); // the keyboard in use: a focused chip shows its tip (:focus-visible)
    await page.evaluate(() => {
      const chips = [...document.querySelectorAll("#canvas .cv-slide .cv-cite > [data-tip]")];
      const right = (el) => el.getBoundingClientRect().right;
      chips.sort((a, b) => right(b) - right(a))[0].focus();
    });
    await page.waitForTimeout(400);
    const edge = await page.evaluate(() => {
      const chip = document.activeElement;
      const right = (el) => el.getBoundingClientRect().right;
      const t = document.querySelector(".cv-cite-tip:not([hidden])");
      if (!t) return null;
      const r = t.getBoundingClientRect();
      const body = chip.closest(".cv-slide-body").getBoundingClientRect();
      return { left: r.left, right: r.right, vw: document.documentElement.clientWidth, body: body.right, chip: right(chip), text: t.textContent, tip: chip.dataset.tip };
    });
    check(!!edge && edge.text === edge.tip && edge.left >= 0 && edge.right <= edge.vw,
          `desktop: a chip by the slide's edge shows its whole tip (${edge && [Math.round(edge.left), Math.round(edge.right), edge.vw, Math.round(edge.body)]})`); // prettier-ignore
    await page.screenshot({ path: `${SHOTS}/chip-edge-${tag}.png` });
    await page.keyboard.press("Escape");
    check((await page.locator(".cv-cite-tip:not([hidden])").count()) === 0, "desktop: Escape hides the tip");
    check(await page.locator("#canvas .cv-slide").first().isVisible(), "desktop: … and leaves the panel open");
  } else {
    // 4. a phone: a touch on a slide presents it (the control), a touch on a chip opens the source instead
    const slideOf = page.locator("#canvas .cv-slide-wrap").filter({ has: page.locator(".cv-cite a") }).first();
    const chip = slideOf.locator(".cv-cite a").first();
    await slideOf.scrollIntoViewIfNeeded();
    await slideOf.locator(".cv-slide-title").first().tap();
    await page.waitForTimeout(500);
    check((await page.locator(".cv-present").count()) === 1, "phone: a touch on the slide itself presents it (control)");
    await page.keyboard.press("Escape");
    await page.waitForTimeout(500);
    await chip.scrollIntoViewIfNeeded();
    const opened = ctx.waitForEvent("page", { timeout: 5000 }).catch(() => null);
    await chip.tap();
    check(!!(await opened), "phone: a touch on a chip opens its source");
    await page.bringToFront();
    await page.waitForTimeout(300);
    check((await page.locator(".cv-present").count()) === 0, "phone: a touch on a chip never opens the presenter");
    await slideOf.screenshot({ path: `${SHOTS}/chips-${tag}.png` });
  }

  // 5. a deck with one source: the footer says it once, linked; a touch on it never opens the presenter
  await page.locator("#canvas [data-k='close'], #canvas .cv-close").first().click({ timeout: 2000 }).catch(() => {});
  await ask(page, ONE);
  const foot = page.locator("#canvas .cv-slide .cv-slide-src");
  check((await foot.count()) >= 3, `${name}: a slide with one source says it in its footer`);
  const f = await foot.first().evaluate((a) => [a.tagName, a.href, a.textContent]);
  check(f[0] === "A" && /^https:\/\//.test(f[1]) && /^Source/.test(f[2]) && !/https?:/.test(f[2]),
        `${name}: the footer source is a link that reads « Source : site · licence » (${f[2]})`); // prettier-ignore
  check((await page.locator("#canvas .cv-slide .cv-cite").count()) === 0, `${name}: no chip where one source says it all`);
  if (name === "phone") {
    await foot.first().scrollIntoViewIfNeeded();
    await foot.first().tap();
    await page.waitForTimeout(400);
    check((await page.locator(".cv-present").count()) === 0, "phone: a touch on the footer source never opens the presenter");
    const info = page.locator("#canvas .cv-credit-i summary");
    if (await info.count()) {
      const visible = info.first();
      if (await visible.isVisible()) {
        await visible.tap();
        await page.waitForTimeout(300);
        check((await page.locator(".cv-present").count()) === 0, "phone: the credit's ⓘ opens its credit, never the presenter");
      }
    }
  }
  check(errors.length === 0, `${name}: no page error (${errors.slice(0, 2).join(" | ")})`);
  check(external.length === 0 || external.every((u) => !/\/(static|api)\//.test(u)), `${name}: no third party contacted by the page itself`);
  await browser.close();
}

(async () => {
  const which = process.argv[2] || "desktop";
  const scheme = process.argv[3] || "light";
  if (which === "phone") await run("phone", devices["iPhone 13"] ? { ...devices["Pixel 5"], viewport: { width: 360, height: 780 } } : {}, scheme);
  else await run("desktop", { viewport: { width: 1440, height: 900 } }, scheme);
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
