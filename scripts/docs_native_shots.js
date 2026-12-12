// Screenshots of a make_word / make_excel answer in the chat (docs/CANVAS.md § 27, docs/measures/
// documents-native-2026-12-11.md): the file card with its pages as Bird rendered them, at 1280 and 360 px, light and
// dark. The turn is replayed in the real page from the live bench's events (no model call):
//   .venv/bin/python scripts/docs_native_live.py --label after2 --follow    # writes out/docs-native/after2/*.events.json
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9632 &
//   BIRD_URL=http://127.0.0.1:9632/ EVENTS=out/docs-native/after2/cv-t1.events.json TAG=cv \
//     SHOTS=docs/screenshots/documents-after-2026-12-11/chat node scripts/docs_native_shots.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9632/";
const OUT = process.env.SHOTS || "/tmp/docs-native-shots";
const EVENTS = process.env.EVENTS;
const TAG = process.env.TAG || "doc";
const SIZES = (process.env.SIZES || "1280,360").split(",").map(Number);
const SCHEMES = (process.env.SCHEMES || "light,dark").split(",");
const ASK = process.env.ASK || "Fais-moi le document";
fs.mkdirSync(OUT, { recursive: true });
const events = JSON.parse(fs.readFileSync(EVENTS, "utf8"));
const body = events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join("");

(async () => {
  const browser = await chromium.launch();
  const rows = [];
  for (const w of SIZES)
    for (const scheme of SCHEMES) {
      const phone = w < 600;
      const ctx = await browser.newContext({ viewport: { width: w, height: phone ? 780 : 900 }, colorScheme: scheme,
                                             isMobile: phone, hasTouch: phone, locale: "fr-FR" }); // prettier-ignore
      const p = await ctx.newPage();
      const errs = [];
      p.on("pageerror", (e) => errs.push(String(e)));
      await p.route("**/api/chat", (route) =>
        route.fulfill({ status: 200, headers: { "content-type": "text/event-stream; charset=utf-8" }, body }));
      await p.addInitScript(
        (s) => localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true, theme: s })),
        scheme,
      );
      await p.goto(URL);
      await p.waitForTimeout(900);
      await p.locator("#composer-input").fill(ASK);
      await p.locator("#btn-send").click();
      await p.waitForTimeout(3500);
      const card = p.locator(".a4-wrap").last();
      const has = (await card.count()) > 0;
      const tag = `${TAG}-${w}-${scheme}`;
      if (has) {
        await card.evaluate((e) => e.scrollIntoView({ block: "start" }));
        await p.waitForTimeout(500);
      }
      await p.screenshot({ path: path.join(OUT, `${tag}.png`) });
      const facts = await p.evaluate(() => {
        const imgs = [...document.querySelectorAll(".a4-page img")];
        return {
          pages: imgs.length,
          loaded: imgs.filter((i) => i.complete && i.naturalWidth > 0).length,
          alts: imgs.map((i) => (i.alt || "").slice(0, 60)),
          labels: [...document.querySelectorAll(".a4-page-n")].map((e) => e.textContent),
          download: !!document.querySelector(".a4-wrap .btn-primary, .file-card [data-download], .file-card button"),
          hscroll: document.documentElement.scrollWidth > innerWidth + 1,
        };
      });
      rows.push({ tag, has, ...facts, errors: errs.slice(0, 5) });
      await ctx.close();
    }
  await browser.close();
  fs.writeFileSync(path.join(OUT, `${TAG}-facts.json`), JSON.stringify(rows, null, 1));
  console.log(JSON.stringify(rows, null, 1));
})();
