// Screenshots of a table Bird made (one spreadsheet system, docs/measures/tableur-2026-12-12.md): the answer with the
// Classeur's card (title, « Valeurs d'exemple », what is still missing, « Ouvrir dans le Classeur »), then the Classeur
// itself (beside the chat on a desktop, full screen on a phone) with a formula's computed value in the grid and the
// formula in the formula bar. The turn is replayed in the real page from the live bench's events (no model call):
//   .venv/bin/python -I scripts/tableur_live.py --label after --follow   # writes out/tableur/after/*.events.json
//   BIRD_RATE_LIMIT=0 .venv/bin/python -I scripts/serve.py --demo --port 9633 &
//   BIRD_URL=http://127.0.0.1:9633/ EVENTS=out/tableur/after/ventes-boutique-r1-t1.events.json TAG=ventes LANG_UI=fr \
//     ASK="crée un tableau des ventes d'une boutique" SHOTS=docs/screenshots/tableur-2026-12-12 node scripts/tableur_shots.js
// 1280 and 360 px, light and dark, deviceScaleFactor 1; no request to a third party, no horizontal overflow, no page
// error. Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9633/";
const OUT = process.env.SHOTS || "/tmp/tableur-shots";
const EVENTS = process.env.EVENTS;
const TAG = process.env.TAG || "table";
const LANG = process.env.LANG_UI === "en" ? "en" : "fr";
const SIZES = (process.env.SIZES || "1280,360").split(",").map(Number);
const SCHEMES = (process.env.SCHEMES || "light,dark").split(",");
const ASK = process.env.ASK || "crée un tableau des ventes d'une boutique";
fs.mkdirSync(OUT, { recursive: true });
const events = JSON.parse(fs.readFileSync(EVENTS, "utf8"));
const body = events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join("");

/** In the open Classeur: click the cells until one holds a formula; its grid text and its formula bar. */
async function formulaCell(p) {
  const cells = p.locator(".wb-viewer [role='gridcell'].is-f");
  const n = Math.min(await cells.count(), 40);
  for (let i = 0; i < n; i++) {
    const c = cells.nth(i);
    const shown = ((await c.innerText().catch(() => "")) || "").trim();
    if (!shown) continue;
    await c.click({ force: true }).catch(() => {});
    await p.waitForTimeout(150);
    const bar = await p.locator(".wb-viewer .wb-fbar").inputValue().catch(() => "");
    if (bar.startsWith("=")) return { shown, bar };
  }
  return { shown: "", bar: "" };
}

(async () => {
  const browser = await chromium.launch({ args: ["--disable-dev-shm-usage"] });
  const rows = [];
  let failed = 0;
  for (const w of SIZES)
    for (const scheme of SCHEMES) {
      const phone = w < 600;
      const ctx = await browser.newContext({ viewport: { width: w, height: phone ? 780 : 860 }, colorScheme: scheme,
        deviceScaleFactor: 1, isMobile: phone, hasTouch: phone, locale: LANG === "en" ? "en-GB" : "fr-FR" }); // prettier-ignore
      const p = await ctx.newPage();
      const errs = [];
      const outside = [];
      p.on("pageerror", (e) => errs.push(String(e)));
      p.on("request", (r) => {
        const u = new globalThis.URL(r.url());
        if (!["127.0.0.1", "localhost"].includes(u.hostname) && !/^(data|blob):/.test(u.protocol)) outside.push(r.url());
      });
      await p.route("**/api/chat", (route) =>
        route.fulfill({ status: 200, headers: { "content-type": "text/event-stream; charset=utf-8" }, body }));
      await p.addInitScript(
        ({ s, lang }) => localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true, theme: s })),
        { s: scheme, lang: LANG },
      );
      await p.goto(URL);
      await p.waitForTimeout(900);
      await p.locator("#composer-input").fill(ASK);
      await p.locator("#btn-send").click();
      await p.waitForTimeout(4500);
      const tag = `${TAG}-${LANG}-${w}-${scheme}`;
      const card = p.locator(".wb-card").last();
      const has = (await card.count()) > 0;
      if (has) await card.evaluate((e, block) => e.scrollIntoView({ block }), phone ? "start" : "center");
      await p.waitForTimeout(600);
      const facts = await p.evaluate(() => {
        const c = [...document.querySelectorAll(".wb-card")].pop();
        return {
          title: c?.querySelector(".wb-title, h3, strong")?.textContent?.trim() || "",
          sample: c?.querySelector(".wb-sample")?.textContent?.trim() || "",
          missing: [...(c?.querySelectorAll(".wb-missing li") || [])].map((x) => x.textContent.trim()),
          open: !!c?.querySelector(".wb-open"),
          privacy: !!c?.querySelector(".wb-foot"),
          downloadCards: document.querySelectorAll(".file-card").length,
          chips: [...document.querySelectorAll(".chips-row .chip, .chips-row button")].map((x) => x.textContent.trim()).slice(0, 4),
          docked: !!document.querySelector(".wb-viewer"),
          hscroll: document.documentElement.scrollWidth > innerWidth + 1,
        };
      });
      await p.screenshot({ path: path.join(OUT, `${tag}.png`) });
      // the Classeur: beside the chat on a desktop (opened by itself), from the card's button on a phone
      if (!(await p.locator(".wb-viewer").count()) && has) {
        await card.locator(".wb-open").click().catch(() => {});
        await p.waitForTimeout(2500);
      }
      const grid = (await p.locator(".wb-viewer").count()) ? await formulaCell(p) : { shown: "", bar: "" };
      await p.waitForTimeout(300);
      await p.screenshot({ path: path.join(OUT, `${tag}-classeur.png`) });
      const row = { tag, has, ...facts, grid, outside, errors: errs.slice(0, 5) };
      const ok = has && facts.open && !facts.privacy && grid.bar.startsWith("=") && grid.shown && !grid.shown.startsWith("=")
        && !facts.hscroll && !outside.length && !errs.length;
      failed += ok ? 0 : 1;
      rows.push({ ok, ...row });
      console.log(ok ? "ok  " : "FAIL", JSON.stringify(row));
      await ctx.close();
    }
  await browser.close();
  fs.writeFileSync(path.join(OUT, `${TAG}-${LANG}-facts.json`), JSON.stringify(rows, null, 1));
  process.exit(failed ? 1 : 0);
})();
