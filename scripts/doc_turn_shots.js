// Screenshots of a recorded « crée un document sur … avec des graphiques » turn (docs/measures/
// doc-turn-quality-2026-12-11.md): the chat answer with its chips, then the document in the canvas and its chart
// figure, at 1280 and 360 px. The turn is replayed in the real page from the live bench's events (no model call):
//   .venv/bin/python scripts/doc_turn_quality_live.py --label after --out /tmp/dq   # writes SC.events.json
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9631 &
//   BIRD_URL=http://127.0.0.1:9631/ EVENTS=/tmp/dq/SC.events.json SHOTS=docs/screenshots/doc-turn-2026-12-11 \
//     node scripts/doc_turn_shots.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9631/";
const OUT = process.env.SHOTS || "/tmp/doc-turn-shots";
const EVENTS = process.env.EVENTS;
const TAG = process.env.TAG || "sc";
const SIZES = (process.env.SIZES || "1280,360").split(",").map(Number);
const SCHEMES = (process.env.SCHEMES || "light").split(",");
fs.mkdirSync(OUT, { recursive: true });
const events = JSON.parse(fs.readFileSync(EVENTS, "utf8"));
const ask = process.env.ASK || "crée un document sur la ville de Saint-Cloud et mets-y des graphiques de l'évolution de la population à Saint-Cloud en France";
const body = events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join("");

(async () => {
  const browser = await chromium.launch();
  const rows = [];
  for (const w of SIZES)
    for (const scheme of SCHEMES) {
      const phone = w < 600;
      const ctx = await browser.newContext({ viewport: { width: w, height: phone ? 780 : 860 }, colorScheme: scheme,
                                             isMobile: phone, hasTouch: phone, locale: "fr-FR" }); // prettier-ignore
      const p = await ctx.newPage();
      const errs = [];
      p.on("pageerror", (e) => errs.push(String(e)));
      await p.route("**/api/chat", (route) =>
        route.fulfill({ status: 200, headers: { "content-type": "text/event-stream; charset=utf-8" }, body }));
      await p.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true })));
      await p.goto(URL);
      await p.waitForTimeout(900);
      await p.locator("#composer-input").fill(ask);
      await p.locator("#btn-send").click();
      await p.waitForTimeout(3500);
      const tag = `${TAG}-${w}-${scheme}`;
      if (phone) {
        // 0. on a phone the chat stays in front (a « Document prêt · Ouvrir » toast): the chat first, then open it
        await p.screenshot({ path: path.join(OUT, `${tag}-chat.png`) });
        const open = p.getByRole("button", { name: /^Ouvrir$/ }).first();
        if ((await open.count()) > 0) await open.click().catch(() => {});
        else await p.locator(".cv-card").first().click().catch(() => {});
        await p.waitForTimeout(1500);
      }
      // 1. the canvas as it opens (the document, its cover or first page)
      await p.screenshot({ path: path.join(OUT, `${tag}-canvas.png`) });
      // 2. the chart figure of the document, scrolled into view
      const fig = p.locator(".cv-figure-chart").first();
      const hasFig = (await fig.count()) > 0;
      if (hasFig) {
        await fig.scrollIntoViewIfNeeded();
        await p.waitForTimeout(400);
        await p.screenshot({ path: path.join(OUT, `${tag}-chart.png`) });
      }
      // 3. the end of the document: its notes (the turn's real sources) or its « Sources » list
      const end = p.locator(".cv-notes, .cv-figure-chart").last();
      if ((await end.count()) > 0) {
        await end.scrollIntoViewIfNeeded();
        await p.waitForTimeout(300);
        await p.screenshot({ path: path.join(OUT, `${tag}-sources.png`) });
      }
      const facts = await p.evaluate(() => ({
        toc: !!document.querySelector(".cv-toc"),
        tocPages: [...document.querySelectorAll(".cv-toc-page")].map((e) => e.textContent),
        figures: document.querySelectorAll(".cv-figure-chart").length,
        breaks: document.querySelectorAll(".cv-figure-chart .sh-break").length,
        lists: document.querySelectorAll(".cv-doc ol, .cv-doc ul").length,
        chips: [...document.querySelectorAll("button")].filter((b) => b.closest("[class*='sugg'], [class*='follow'], [class*='next']"))
          .map((b) => b.textContent.trim()).filter(Boolean).slice(0, 6),
        hscroll: document.documentElement.scrollWidth > innerWidth + 1,
      }));
      // 4. the chat side on a desktop (the answer, its chart card, its chips), scrolled to its end
      if (!phone) {
        await p.locator(".turn-bird").last().evaluate((e) => e.scrollIntoView({ block: "end" })).catch(() => {});
        await p.waitForTimeout(300);
        await p.screenshot({ path: path.join(OUT, `${tag}-chat.png`) });
      }
      rows.push({ tag, hasFig, ...facts, errors: errs.slice(0, 5) });
      await ctx.close();
    }
  await browser.close();
  fs.writeFileSync(path.join(OUT, `${TAG}-facts.json`), JSON.stringify(rows, null, 1));
  console.log(JSON.stringify(rows, null, 1));
})();
