// The chat's polish pass of 10/12/2026 (docs/UX_BACKLOG.md « Passe du 10/12/2026 »), on the demo server:
//  - 360 px: the folded summary wraps between its parts only (no line starts with « · »), its chevron follows the words;
//  - 360 px: an opened step keeps its name, duration and chevron on screen, even with two badges (the recipe);
//  - desktop: a toast stays above the message box when files are in its tray, centred on the column;
//  - an attachment's « · prêt » sits one space after its size;
//  - the empty chat's cards are all in place 700 ms after the page shows (entrance in --dur-3).
// Light and dark, French and English.
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9311 &
//   BIRD_URL=http://127.0.0.1:9311/ SHOTS=/tmp/ux node tests/e2e/ux_polish_1210.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9311/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
fs.mkdirSync(SHOTS, { recursive: true });
const problems = [];
const check = (ok, what) => {
  if (!ok) problems.push(what);
};

async function open(browser, { w, scheme, lang }) {
  const phone = w < 600;
  const ctx = await browser.newContext({
    viewport: { width: w, height: phone ? 740 : 800 },
    colorScheme: scheme,
    locale: lang === "en" ? "en-US" : "fr-FR",
    isMobile: phone,
    hasTouch: phone,
  });
  await ctx.addInitScript((l) => {
    if (sessionStorage.getItem("seeded")) return;
    localStorage.clear();
    localStorage.setItem("bird.prefs", JSON.stringify({ lang: l, welcomed: true }));
    sessionStorage.setItem("seeded", "1");
  }, lang);
  const page = await ctx.newPage();
  page.on("pageerror", (e) => problems.push(`page error: ${e.message}`));
  await page.goto(URL);
  return { ctx, page };
}

async function ask(page, text, wait = 7000) {
  await page.locator("#composer-input").fill(text);
  await page.locator("#btn-send").click();
  await page.waitForTimeout(wait);
}

(async () => {
  const browser = await chromium.launch();
  for (const c of [
    { name: "m360-light-fr", w: 360, scheme: "light", lang: "fr" },
    { name: "m360-dark-en", w: 360, scheme: "dark", lang: "en" },
  ]) {
    // the empty chat: every card's entrance ends within 0.6 s of its start (it took a second)
    let { ctx, page } = await open(browser, c);
    await page.waitForTimeout(700);
    const ends = await page.evaluate(() =>
      [...document.querySelectorAll(".starters li, .empty-title")].flatMap((el) =>
        el.getAnimations().map((a) => Math.round(a.effect.getComputedTiming().endTime)),
      ),
    );
    check(ends.length > 0 && Math.max(...ends) <= 600, `${c.name}: entrance animations end at ${Math.max(...ends)} ms`);
    await page.screenshot({ path: `${SHOTS}/polish-empty-${c.name}.png` });

    // the folded summary at 360 px
    await ask(page, c.lang === "en" ? "Search sources on the price of electricity in France" : "Cherche des sources sur le prix de l'électricité en France", 9000);
    const sum = await page.locator(".turn-bird").last().locator("summary:has(> .steps-count)").first().evaluate((s) => {
      const count = s.querySelector(".steps-count");
      const parts = [...count.querySelectorAll(".sum-part")];
      const lines = new Set(parts.map((p) => Math.round(p.getBoundingClientRect().top)));
      const chev = s.querySelector(".chev").getBoundingClientRect();
      const last = parts.at(-1).getBoundingClientRect();
      return {
        text: count.textContent,
        split: parts.filter((p) => p.getClientRects().length > 1).length,
        lines: lines.size,
        chevGap: Math.round(chev.left - last.right),
        chevSameLine: Math.abs(chev.top + chev.height / 2 - (last.top + last.height / 2)) < 8,
      };
    });
    check(sum.split === 0, `${c.name}: a part of the summary is split over two lines (${sum.text})`);
    check(!/^\s*·/.test(sum.text) && / · /.test(sum.text), `${c.name}: summary text « ${sum.text} »`);
    check(sum.chevSameLine && sum.chevGap >= 0 && sum.chevGap < 16, `${c.name}: chevron not after the words (gap ${sum.chevGap})`);
    await page.locator(".turn-bird").last().screenshot({ path: `${SHOTS}/polish-summary-${c.name}.png` });

    // a step with two badges keeps its duration and chevron on screen
    await ask(page, c.lang === "en" ? "A pancake recipe for 6" : "Prépare une recette de crêpes pour 6");
    const steps = page.locator(".turn-bird").last().locator("details.steps").first();
    if (!(await steps.evaluate((d) => d.open))) await steps.locator(":scope > summary").click();
    await page.waitForTimeout(300);
    const row = await steps.locator(".step-box > summary").first().evaluate((s) => {
      const W = document.documentElement.clientWidth;
      const right = (sel) => s.querySelector(sel)?.getBoundingClientRect().right ?? 0;
      return { W, status: right(".step-status"), chev: right(":scope > .chev"), target: s.querySelector(".step-target")?.getBoundingClientRect().width ?? -1 };
    });
    check(row.status <= row.W && row.chev <= row.W, `${c.name}: step row runs off screen (status ${row.status}, chevron ${row.chev}, width ${row.W})`);
    check(row.target !== 0, `${c.name}: the step's target is squeezed to nothing`);
    await steps.screenshot({ path: `${SHOTS}/polish-step-${c.name}.png` });
    await ctx.close();
  }

  for (const c of [
    { name: "desk-light-fr", w: 1280, scheme: "light", lang: "fr" },
    { name: "desk-dark-en", w: 1280, scheme: "dark", lang: "en" },
  ]) {
    const { ctx, page } = await open(browser, c);
    await page.waitForTimeout(800);
    await page.locator("#file-input").setInputFiles([
      { name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("Ordre du jour\n- budget\n".repeat(20)) },
      { name: "budget.csv", mimeType: "text/csv", buffer: Buffer.from("a,b\n1,2\n") },
      { name: "archive.zip", mimeType: "application/zip", buffer: Buffer.from("zzzz") },
    ]);
    await page.waitForTimeout(900);
    const geo = await page.evaluate(() => {
      const t = document.querySelector("#toasts .toast")?.getBoundingClientRect();
      const box = document.getElementById("composer").getBoundingClientRect();
      const col = document.querySelector(".main").getBoundingClientRect();
      return t && { toastBottom: t.bottom, boxTop: box.top, toastMid: (t.left + t.right) / 2, colMid: (col.left + col.right) / 2 };
    });
    check(!!geo, `${c.name}: no toast for the unsupported file`);
    if (geo) {
      check(geo.toastBottom <= geo.boxTop, `${c.name}: the toast covers the message box (${Math.round(geo.toastBottom)} > ${Math.round(geo.boxTop)})`);
      check(Math.abs(geo.toastMid - geo.colMid) < 4, `${c.name}: the toast is not centred on the column`);
    }
    await page.screenshot({ path: `${SHOTS}/polish-toast-${c.name}.png` });
    const gap = await page.locator(".att-card").first().evaluate((card) => {
      const sub = card.querySelector(".att-sub");
      const st = card.querySelector(".att-status");
      const range = document.createRange();
      range.selectNodeContents(sub.firstChild);
      return Math.round(st.getBoundingClientRect().left - range.getBoundingClientRect().right);
    });
    check(gap <= 1, `${c.name}: « · prêt » sits ${gap} px after the size`);
    await ctx.close();
  }
  await browser.close();
  if (problems.length) {
    console.log(`FAIL (${problems.length})\n- ${problems.join("\n- ")}`);
    process.exit(1);
  }
  console.log("ok: polish pass of 10/12/2026");
})();
