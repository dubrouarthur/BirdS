// The thread and the answer (UI/UX batch A), in the browser, on the demo server with the conversation recorded in
// tests/fixtures/answer_content.json:
//   BIRD_RATE_LIMIT=0 BIRD_DEMO_DELAY=2 .venv/bin/python scripts/serve.py --demo --port 9363 &
//   BIRD_URL=http://127.0.0.1:9363/ node tests/e2e/answer_summary.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks: one answer summary for every kind (C3: `action · n sources · durée ›`, one font, never « 0,0 s »); plain
// words for Mode Réflexion (C2); no « Bird » label above the answers (C9); a failed turn has one alert (C8); the
// table's « Télécharger ▾ » (C7); code wrapped under 480 px (C14); stored turns stay still on reload (N9b); one
// network toast at a time, under the top bar (C4); on a phone, the end of a turn (actions, receipt, next steps) above
// the message box and no « ↓ » once it is in view (C6); the next steps under the receipt, no placeholder (C5).
// FR and EN, 360 px and 1280 px.
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9363/";
const FIXTURE = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "fixtures", "answer_content.json"), "utf8"));
const CONFIGS = [
  { name: "m360-fr", lang: "fr", viewport: { width: 360, height: 780 }, isMobile: true, hasTouch: true },
  { name: "desk-en", lang: "en", viewport: { width: 1280, height: 860 } },
];
// what each recorded answer opens on, in the one grammar (the demo fixture has no time thought before the answer)
const EXPECTED = {
  fr: ["Lecture du document", "1 recherche · Fiche encyclopédique · 1 source · 1,3 s", "Lecture du document", "5 recherches · 5,0 s", "Réflexion", "Brouillon de mail", "Réflexion"],
  en: ["Reading the document", "1 search · Encyclopedia card · 1 source · 1.3 s", "Reading the document", "5 searches · 5.0 s", "Reasoning", "Email draft", "Reasoning"],
};

function seed([fixture, lang]) {
  const id = "sumfix01";
  const now = Date.now();
  const conv = { id, title: fixture.title, created: now - 60000, updated: now, turns: fixture.turns, attachments: [], canvas: { list: {}, active: null }, lang: "fr" };
  localStorage.setItem(`bird.conv.${id}`, JSON.stringify(conv));
  localStorage.setItem("bird.convs", JSON.stringify([{ id, title: fixture.title, created: conv.created, updated: now, n: fixture.turns.length }]));
  localStorage.setItem("bird.current", id);
  localStorage.setItem("bird.prefs", JSON.stringify({ lang, theme: "system", thinking: true, thinkingV: 2, mode: "", endpoint: "", token: "", model: "", access: "", welcomed: true }));
}

(async () => {
  const browser = await chromium.launch();
  const problems = [];
  let checks = 0;
  const check = (ok, msg) => {
    checks += 1;
    if (!ok) problems.push(msg);
  };
  for (const cfg of CONFIGS) {
    const { name, lang, ...opts } = cfg;
    const ctx = await browser.newContext({ ...opts, locale: lang === "fr" ? "fr-FR" : "en-GB", timezoneId: "Europe/Paris" });
    const page = await ctx.newPage();
    page.on("request", (r) => {
      const u = r.url();
      if (!u.startsWith("http://127.0.0.1") && !u.startsWith("data:") && !u.startsWith("blob:")) problems.push(`${name}: third-party request ${u}`);
    });
    page.on("pageerror", (e) => problems.push(`${name}: pageerror ${e.message}`));
    await page.goto(URL, { waitUntil: "networkidle" });
    await page.evaluate(seed, [FIXTURE, lang]);
    await page.reload({ waitUntil: "networkidle" });
    await page.waitForTimeout(1500);
    await page.evaluate(() => document.querySelector("dialog[open]")?.close());

    // ---- C3: the summary lines, in one grammar and one style
    const lines = await page.$$eval(".turn-bird", (turns) =>
      turns.map((t) => {
        const s = t.querySelector(":scope > details > summary");
        if (!s) return null;
        const text = (s.querySelector(".steps-count") || s.querySelector(".rf-line") || s).textContent.replace(/⁠/g, "").replace(/\s+/g, " ").trim();
        const words = s.querySelector(".steps-count, .rf-line") || s;
        const cs = getComputedStyle(words);
        return { text, size: cs.fontSize, weight: cs.fontWeight, chev: !!s.querySelector(":scope > .chev"), iconFirst: s.firstElementChild?.matches?.("svg.icon:not(.chev)") || false };
      }),
    );
    check(lines.length === 7, `${name}: ${lines.length} answers`);
    lines.forEach((l, i) => {
      check(!!l, `${name}: answer ${i} opens on no summary line`);
      if (!l) return;
      check(l.text === EXPECTED[lang][i], `${name}: answer ${i} reads « ${l.text} », expected « ${EXPECTED[lang][i]} »`);
      check(!/\b0[,.]0 s\b/.test(l.text), `${name}: answer ${i} shows a zero duration`);
      check(l.chev && !l.iconFirst, `${name}: answer ${i}: the chevron after the words, no icon before them`);
    });
    const styles = new Set(lines.filter(Boolean).map((l) => `${l.size}/${l.weight}`));
    check(styles.size === 1, `${name}: the summaries use ${styles.size} styles (${[...styles].join(", ")})`);
    // C2: the bird's name only as the quiet second part
    const flight = page.locator(".rf-flight").first();
    if (await flight.count()) {
      const meta = await flight.locator(".rf-meta").first().textContent();
      check(/Faucon|Falcon/.test(meta), `${name}: the bird's name in the quiet part (${meta})`);
      check(!/vol|flight/i.test(await flight.locator(":scope > summary").innerText()), `${name}: no « pris son vol » in the line`);
      check(Number(await flight.locator(".rf-line").evaluate((e) => getComputedStyle(e).fontWeight)) < 600, `${name}: the flight line is not bold`);
    }
    // C9: no « Bird » label above the answers, the heading kept for screen readers
    const bylines = await page.$$eval(".turn-bird .byline", (els) => els.map((e) => [e.getBoundingClientRect().height, e.querySelector("h2")?.textContent || ""]));
    check(bylines.every(([hgt, txt]) => hgt <= 1 && txt), `${name}: a visible byline above an answer`);
    // N9b: a reloaded conversation stays still
    check((await page.locator(".conversation > .turn-new").count()) === 0, `${name}: stored turns replay their entrance`);
    // C8: the failed turn has one alert, its plan neutral and folded
    const failed = page.locator(".turn-bird").nth(3);
    check((await failed.locator('[role="alert"]').count()) === 1, `${name}: the failed turn has ${await failed.locator('[role="alert"]').count()} alerts`);
    check((await failed.locator("details.tplan.tplan-failed:not([open])").count()) === 1, `${name}: the failed turn's plan is not neutral and folded`);
    // C14: code under 480 px wraps by default, a wide screen keeps its lines and fades the cut edge
    const wrapped = await page.locator(".turn-bird .code-block").first().evaluate((b) => b.classList.contains("is-wrapped"));
    check(wrapped === !!opts.isMobile, `${name}: code wrapped ${wrapped}`);
    // C7: the table's tools, CSV and Excel under one « Télécharger ▾ »
    const tbl = page.locator(".turn-bird .table-wrap").first();
    await tbl.evaluate((n) => n.scrollIntoView({ block: "center" }));
    if (!opts.isMobile) {
      await page.mouse.move(5, 5);
      await page.waitForTimeout(250);
      const hidden = await tbl.locator(".tbl-actions").evaluate((e) => getComputedStyle(e).opacity);
      await tbl.hover();
      await page.waitForTimeout(300);
      const shown = await tbl.locator(".tbl-actions").evaluate((e) => getComputedStyle(e).opacity);
      check(hidden === "0" && shown === "1", `${name}: table tools on hover (${hidden} -> ${shown})`);
    } else {
      const texts = await tbl.locator(".tbl-btn .code-btn-t").evaluateAll((els) => els.filter((e) => e.getBoundingClientRect().width > 2).length);
      check(texts === 0, `${name}: the table's tools are icons only on touch (${texts} words)`);
    }
    await tbl.locator(".tbl-dl").click();
    await page.waitForTimeout(200);
    const items = await page.locator(".tbl-menu:not([hidden]) [role=menuitem]").allInnerTexts();
    check(items.length === 2 && /CSV/.test(items[0]) && /Excel/.test(items[1]), `${name}: download menu ${items.join(" / ")}`);
    check((await tbl.locator(".tbl-dl").getAttribute("aria-expanded")) === "true", `${name}: download menu not expanded`);
    await page.keyboard.press("Escape");
    check(await page.locator(".tbl-menu").first().isHidden(), `${name}: Escape leaves the download menu open`);

    // ---- C4: one network toast at a time, under the top bar
    await page.evaluate(() => window.dispatchEvent(new Event("offline")));
    await page.waitForTimeout(300);
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await page.waitForTimeout(300);
    const toasts = await page.locator("#toasts .toast:not(.toast-out)").allInnerTexts();
    check(toasts.length === 1 && /ligne|online/i.test(toasts[0]), `${name}: toasts after online: ${toasts.join(" / ")}`);
    const tb = await page.locator("#toasts .toast").first().boundingBox();
    const dock = await page.locator("#dock").boundingBox();
    check(tb && dock && tb.y + tb.height < dock.y - 200, `${name}: the toast sits under the top bar`);

    // ---- C5, C6: a new answer on this page; its end in view above the message box, the chips under the receipt
    await page.locator("#btn-new").click().catch(() => {});
    await page.waitForTimeout(500);
    await page.fill("#composer-input", lang === "fr" ? "Explique la photosynthèse en quelques lignes" : "Explain photosynthesis in a few lines");
    await page.locator("#btn-send").click();
    await page.waitForFunction(() => !document.querySelector("#conversation.is-busy"), null, { timeout: 60000 });
    await page.locator(".turn-bird .chips-row").last().waitFor({ timeout: 15000 }).catch(() => {});
    await page.waitForTimeout(800);
    const end = await page.evaluate(() => {
      const t = [...document.querySelectorAll(".turn-bird")].at(-1);
      const r = (s) => t.querySelector(s)?.getBoundingClientRect() || null;
      return {
        dockTop: document.getElementById("dock").getBoundingClientRect().top,
        actions: r(".actions-row"),
        receipt: r(".receipt-chip"),
        chips: r(".chips-row"),
        ghost: document.querySelectorAll(".chips-ghost, .mchip-ghost").length,
        jump: document.getElementById("btn-jump").hidden,
        fresh: !!t.querySelector(".chips-row.chips-in"),
      };
    });
    check(end.ghost === 0, `${name}: a placeholder chip row`);
    check(end.chips && end.receipt && end.receipt.bottom <= end.chips.top, `${name}: the next steps are not under the receipt`);
    check(end.fresh, `${name}: the new answer's chips do not fade in`);
    check(end.chips && end.chips.bottom <= end.dockTop, `${name}: the next steps end behind the message box (${end.chips?.bottom} > ${end.dockTop})`);
    check(end.jump, `${name}: « ↓ » shown while the end of the turn is in view`);
    const ov = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    check(ov <= 0, `${name}: horizontal overflow ${ov}`);
    await ctx.close();
  }
  await browser.close();
  console.log(`${checks} checks, ${problems.length} problems`);
  if (problems.length) {
    console.log(problems.join("\n"));
    process.exit(1);
  }
})();
