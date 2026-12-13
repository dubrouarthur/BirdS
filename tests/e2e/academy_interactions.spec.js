// Exercises on real lesson pages. Use scripts/serve.py --demo. No account and no external services.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const origin = new URL(process.env.BIRD_URL || "http://127.0.0.1:9420").origin;
assert.equal(new URL(origin).hostname, "127.0.0.1");

async function exercise(browser, lang, width) {
  const touch = width < 600, fr = lang === "fr";
  const page = await browser.newPage({ locale: lang, hasTouch: touch, colorScheme: touch ? "dark" : "light",
    viewport: { width, height: 820 }, reducedMotion: fr ? "no-preference" : "reduce" });
  page.setDefaultTimeout(6000);
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/*", r => new URL(r.request().url()).origin === origin ? r.continue() : r.abort());
  const open = async (slug, key) => {
    await page.goto(origin + (fr ? "/academie/" : "/en/academy/") + slug + "#ac-activity");
    const widget = page.locator(".ac-widget-body.aw-" + key);
    await widget.waitFor();
    await page.evaluate(() => document.fonts.ready);
    return widget;
  };
  const shot = async (widget, tag) => {
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), tag);
    assert(await widget.evaluate(el => el.scrollWidth <= el.clientWidth + 1), tag);
    // Keep the sticky header outside Playwright's stitched capture of tall activities.
    if (process.env.SHOTS) {
      const head = page.locator(".ac-head");
      await head.evaluate(el => el.style.position = "static");
      try {
        await widget.screenshot({ path: process.env.SHOTS + "/" + tag + "-" + lang + width + ".png" });
      } finally { await head.evaluate(el => el.style.removeProperty("position")); }
    }
  };
  const press = b => touch ? b.tap() : b.press("Space");
  const picked = b => b.getAttribute("aria-pressed");
  const focus = b => b.evaluate(el => el === document.activeElement);

  const order = await open("travail/agents", "workflow");
  const steps = order.locator(".aw-step");
  const down = steps.first().locator('[data-d="1"]');
  const movedId = await down.getAttribute("data-id");
  await press(down);
  const moved = steps.nth(1).locator('[data-d="1"]');
  assert.equal(await moved.getAttribute("data-id"), movedId);
  assert.ok(await focus(moved), "keep the direction of the previous move");
  await page.keyboard.press("Space");
  assert.equal(await steps.nth(2).locator('[data-d="1"]').getAttribute("data-id"), movedId);
  const check = order.locator(".aw-actions button").first();
  const ids = ["scope", "facts", "confirm", "draft", "validate", "send"];
  for (const [i, id] of ids.entries()) {
    const up = order.locator('[data-id="' + id + '"][data-d="-1"]');
    const position = await up.evaluate(el => Array.from(el.closest("ol").children).indexOf(el.closest("li")));
    for (let j = position; j > i; j--) {
      await up.press("Enter");
    }
  }
  await press(check);
  await order.locator(".aw-result.is-right").waitFor();
  assert.ok(await focus(check));
  await order.locator('[data-id="send"][data-d="-1"]').press("Space");
  assert.equal(await order.locator(".aw-result").count(), 0);
  await press(check);
  await order.locator(".aw-rule").waitFor();
  await shot(order, "workflow");
  await press(order.locator(".aw-actions button").last());
  assert.equal(await order.locator(".aw-rule, .is-right").count(), 0);
  assert.notDeepEqual(await order.locator('[data-d="1"]').evaluateAll(ns => ns.map(n => n.dataset.id)), ids);

  const cards = await open("usage/trois-modes", "mode-picker");
  const rows = cards.locator(".aw-card");
  for (const [i, j] of [1, 1, 2, 2].entries()) await press(rows.nth(i).locator(".aw-opt").nth(j));
  assert.equal(await rows.locator(".aw-why").count(), 4);
  assert.equal(await cards.locator(".aw-card.is-right").count(), 3);
  await shot(cards, "choices");
  await press(rows.first().locator(".aw-opt").first());
  assert.equal(await cards.locator(".aw-card.is-right").count(), 4);
  await press(cards.locator(".aw-foot button"));
  assert.equal(await rows.locator(".aw-why").count(), 0);
  assert(await focus(rows.first().locator(".aw-opt").first()));

  const spot = await open("limites/hypertrucages", "deepfake-clues");
  const segments = spot.locator(".aw-seg");
  const submit = spot.locator(".aw-actions button").first();
  assert(await submit.isDisabled());
  const hand = spot.locator('.aw-portrait [data-clue="0"]').first();
  if (touch) await hand.tap(); else await hand.click();
  assert.equal(await picked(segments.first()), "true");
  const earrings = spot.locator('.aw-portrait [data-clue="1"]');
  for (const target of await earrings.all()) {
    if (touch) await target.tap(); else await target.click();
  }
  assert.equal(await picked(segments.nth(1)), "false");
  await segments.last().press("Space");
  await press(submit);
  assert.equal(await spot.locator(".aw-seg.is-right").count(), 1);
  assert.equal(await spot.locator(".aw-seg.is-wrong").count(), 1);
  await shot(spot, "clues");
  await press(submit);
  assert.equal(await picked(segments.first()), "true");
  assert.equal(await picked(segments.last()), "true");
  for (const i of [7, 1, 2, 3, 4, 5]) await segments.nth(i).press("Space");
  await press(submit);
  await spot.locator(".aw-result.is-right").waitFor();
  await press(submit);
  assert.equal(await spot.locator('.aw-seg[aria-pressed="true"]').count(), 0);
  assert.equal(await spot.locator(".aw-portrait[data-locked]").count(), 0);

  const hidden = await open("limites/consignes-cachees", "hidden-instruction");
  const faint = hidden.locator(".aw-seg[data-hidden]");
  const dim = await faint.evaluate(el => getComputedStyle(el).color);
  await faint.press("Space");
  assert.notEqual(await faint.evaluate(el => getComputedStyle(el).color), dim);
  await press(hidden.locator(".aw-actions button").first());
  assert.equal(await hidden.locator("[data-hidden]").count(), 0);
  await press(hidden.locator(".aw-actions button").last());
  assert.equal(await picked(faint), "false");

  const rose = await open("ethique/cadre", "values-rose");
  const petal = rose.locator(".aw-petal").nth(1);
  if (touch) await petal.tap(); else await petal.click();
  assert.equal(await picked(rose.locator(".aw-opt").nth(1)), "true");
  await rose.locator(".aw-opt").nth(2).press("Enter");
  assert(await rose.locator(".aw-petal").nth(2).evaluate(p => p.classList.contains("is-on")));
  await shot(rose, "rose");

  const split = await open("ethique/emploi", "task-split");
  const compare = split.locator(".aw-split .ac-btn").first();
  assert(await compare.isDisabled());
  for (const row of await split.locator(".aw-card").all()) await press(row.locator(".aw-opt").first());
  await press(compare);
  assert.equal(await split.locator(".aw-why").count(), 6);
  await shot(split, "tasks");
  await press(compare);
  assert.equal(await split.locator(".aw-why").count(), 0);
  assert.equal(await split.locator('[aria-pressed="true"]').count(), 6);

  const dilemma = await open("ethique/principes", "dilemma-w");
  const opts = dilemma.locator(".aw-opt");
  await press(opts.nth(6));
  await press(opts.first());
  await press(dilemma.locator(".aw-actions button").first());
  assert.match(await dilemma.locator(".aw-reveal-box").textContent(), fr ? /en trop/ : /extra/);
  await shot(dilemma, "dilemma");
  await press(dilemma.locator(".aw-actions button").last());
  assert.equal(await picked(opts.nth(6)), "true");
  await press(opts.first());
  await press(dilemma.locator(".aw-actions button").first());
  assert.doesNotMatch(await dilemma.locator(".aw-reveal-box").textContent(), fr ? /en trop/ : /extra/);
  await press(dilemma.locator(".aw-actions button").first());
  assert.equal(await dilemma.locator('[aria-pressed="true"]').count(), 0);

  const timeline = await open("decouvrir/histoire", "timeline");
  const tabs = timeline.getByRole("tab"), panel = timeline.getByRole("tabpanel");
  await tabs.first().press("End");
  assert(await focus(tabs.last()));
  assert.equal(await panel.getAttribute("aria-labelledby"), await tabs.last().getAttribute("id"));
  assert.equal(await tabs.last().getAttribute("aria-controls"), await panel.getAttribute("id"));
  await page.keyboard.press("Home");
  assert(await focus(tabs.first()));

  const sheet = await open("societe/environnement", "balance-sheet");
  const beam = sheet.locator(".aw-balance g");
  const neutral = await beam.getAttribute("transform");
  for (const column of ["benefits", "costs"]) {
    const entry = sheet.locator(".aw-sheet-col.is-" + column);
    for (let i = 0; i < 3; i++) await press(entry.locator("button"));
    if (column === "benefits") assert.notEqual(await beam.getAttribute("transform"), neutral);
    assert.equal(await entry.locator("li").count(), 3);
    assert(await focus(entry.locator("li").last()));
  }
  assert.equal(await beam.getAttribute("transform"), neutral);
  await press(sheet.locator("button").last());
  assert.equal(await sheet.locator("li").count(), 0);
  assert(await focus(sheet.locator(".aw-sheet-col button").first()));

  const tiles = await open("ethique/domaines", "tiles");
  const reveal = tiles.locator(".aw-tile button").first();
  const more = tiles.locator(".aw-tile-more").first();
  await press(reveal);
  assert(await more.isVisible());
  assert.equal(await reveal.getAttribute("aria-expanded"), "true");
  await press(reveal);
  assert(!await more.isVisible());

  const pledges = await open("societe/gouvernance", "pledge");
  const commitments = pledges.locator(".aw-pledge");
  for (const i of [1, 3, 5]) await press(commitments.nth(i));
  assert(await commitments.first().isDisabled());
  await page.reload();
  await commitments.first().waitFor();
  assert.equal(await commitments.evaluateAll(nodes => nodes.filter(n => n.getAttribute("aria-pressed") === "true").length), 3);
  await press(commitments.nth(1));
  assert(await commitments.first().isEnabled());
  assert.deepEqual(errors, []);
  await page.close();
  console.log("Academy interactions OK", lang, width);
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const lang of ["fr", "en"]) for (const width of [320, 1280]) await exercise(browser, lang, width);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
