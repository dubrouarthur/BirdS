// A deck about Bird itself, end to end on a local server (the live model, Bird's card, Bird's visuals; the web is
// unreachable here): the research step, the cover and a content slide, 1440 px and 360 px, light and dark, and no
// request to a third party. docs/measures/deck-about-bird-2026-12-02.md.
//
//   BIRD_API_KEY=… .venv/bin/python scripts/serve.py --base-url … --model … --port 9271 &
//   node scripts/deck_about_bird_shots.js http://127.0.0.1:9271/ /tmp/deck-shots ["Prépare une présentation sur Bird Models"]
//
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const fs = require("fs");

const URL = process.argv[2] || "http://127.0.0.1:9271/";
const OUT = process.argv[3] || "deck-shots";
const ASK = process.argv[4] || "Prépare une présentation sur Bird Models";
const SIZES = [["desk", { width: 1440, height: 900 }], ["m360", { width: 360, height: 780 }]];
const ONLY = (process.env.ONLY || "").split(",").filter(Boolean); // e.g. ONLY=desk-light

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const b = await chromium.launch();
  const rows = [];
  for (const [tag, viewport] of SIZES) {
    for (const theme of ["light", "dark"]) {
      if (ONLY.length && !ONLY.includes(`${tag}-${theme}`)) continue;
      const ctx = await b.newContext({ viewport, locale: "fr-FR", colorScheme: theme });
      await ctx.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true })));
      const p = await ctx.newPage();
      const outside = [];
      const errors = [];
      let body = null;
      p.on("pageerror", (e) => errors.push(String(e)));
      p.on("request", (r) => {
        const u = new globalThis.URL(r.url());
        if (!["127.0.0.1", "localhost"].includes(u.hostname) && !/^(data|blob):/.test(u.protocol)) outside.push(r.url());
      });
      p.on("response", async (r) => {
        if (r.url().includes("/api/chat") && r.request().method() === "POST") body = await r.text().catch(() => null);
      });
      await p.goto(URL);
      await p.waitForTimeout(1200);
      await p.locator("#composer-input").fill(ASK);
      const t0 = Date.now();
      await p.locator("#btn-send").click();
      await p.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]') && !!document.querySelector(".turn-bird"),
        null, { timeout: 420000 }).catch(() => {});
      for (let i = 0; i < 40 && body === null; i++) await p.waitForTimeout(500);
      await p.waitForTimeout(1500);
      const name = `${tag}-${theme}`;
      await p.screenshot({ path: `${OUT}/${name}-page.png` });
      if (!(await p.locator("#canvas:not([hidden])").count())) {  // 360 px: the deck opens from its card
        await p.locator(".turn-bird").last().getByRole("button", { name: /^Ouvrir|^Open/ }).first().click().catch(() => {});
        await p.waitForTimeout(1200);
      }
      const cv = p.locator("#canvas:not([hidden])");
      if (await cv.count()) await p.screenshot({ path: `${OUT}/${name}-cover.png` });
      // a content slide (the third), then the next slide that carries one of Bird's visuals
      const slides = p.locator("#canvas [data-block]");
      const n = await slides.count();
      const snap = async (s, file) => {
        await s.scrollIntoViewIfNeeded().catch(() => {});
        await p.waitForTimeout(500);
        await s.screenshot({ path: file }).catch(() => {});
      };
      if (n > 2) await snap(slides.nth(2), `${OUT}/${name}-slide.png`);
      for (let i = 1; i < n; i++) {
        if (await slides.nth(i).locator("img").count()) { await snap(slides.nth(i), `${OUT}/${name}-visual.png`); break; }
      }
      const evs = String(body || "").split("\n\n").filter((f) => f.startsWith("data: "))
        .map((f) => { try { return JSON.parse(f.slice(6)); } catch { return {}; } });
      const fin = evs.filter((e) => e.type === "canvas" && e.phase === "final").at(-1);
      const media = evs.filter((e) => e.type === "canvas_media").flatMap((e) => e.media || []);
      const research = evs.find((e) => e.type === "canvas_research");
      const doc = fin?.doc || null;
      const row = { name, secs: Math.round((Date.now() - t0) / 1000), slides: (doc?.blocks || []).length,
        titles: (doc?.blocks || []).map((x) => x.title), sources: (doc?.sources || []).map((s) => s.url),
        card: research ? { first_party: !!research.widget?.first_party, title: research.widget?.title } : null,
        pictures: media.map((m) => `${m.title} · ${m.credit}`), slideNodes: n, outside, errors };
      rows.push(row);
      console.log(JSON.stringify(row));
      fs.writeFileSync(`${OUT}/${name}.sse.txt`, String(body || ""));
      await ctx.close();
    }
  }
  fs.writeFileSync(`${OUT}/results.json`, JSON.stringify(rows, null, 1));
  await b.close();
})();
