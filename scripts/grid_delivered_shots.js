// The grid beside the chat shows the version Bird delivered by editing the person's workbook (edit_office_file:
// « ventes-v4.xlsx »), read only, said above the grid (docs/measures/multiturn-docs-2026-12-11.md). The page is the
// real app (demo backend: no model); the conversation holds the person's file and an answer that delivered version 4,
// then « Ouvrir dans le tableur » of the card is used (workbook.js openDelivered). 1440 px and 360 px, light and dark;
// no request to a third party, no horizontal overflow, no page error.
//
//   .venv/bin/python scripts/serve.py --demo --port 9391 &
//   node scripts/grid_delivered_shots.js http://127.0.0.1:9391/ ventes-v1.xlsx ventes-v4.xlsx docs/screenshots/grid-delivered
//
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const fs = require("fs");

const [URL = "http://127.0.0.1:9391/", ORIG, DELIVERED, OUT = "grid-shots"] = process.argv.slice(2);
const SIZES = [["desk", { width: 1440, height: 900 }], ["m360", { width: 360, height: 780 }]];
const b64 = (p) => fs.readFileSync(p).toString("base64");

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  let failed = 0;
  for (const [tag, viewport] of SIZES) {
    for (const theme of ["light", "dark"]) {
      const name = `grid-delivered-${tag}-${theme}`;
      const b = await chromium.launch({ args: ["--disable-dev-shm-usage", "--single-process", "--no-zygote"] });
      const ctx = await b.newContext({ viewport, locale: "fr-FR", colorScheme: theme });
      await ctx.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true })));
      const p = await ctx.newPage();
      const outside = [];
      const errors = [];
      p.on("pageerror", (e) => errors.push(String(e)));
      p.on("request", (r) => {
        const u = new globalThis.URL(r.url());
        if (!["127.0.0.1", "localhost"].includes(u.hostname) && !/^(data|blob):/.test(u.protocol)) outside.push(r.url());
      });
      await p.goto(URL);
      await p.waitForTimeout(1200);
      const got = await p.evaluate(async ({ orig, delivered }) => {
        // the app's own modules (the versioned base the page loaded them from: one instance of `state`)
        const core = performance.getEntriesByType("resource").map((e) => e.name).find((n) => /\/core\.js(\?|$)/.test(n));
        const base = core.replace(/core\.js.*$/, "");
        const { state } = await import(`${base}core.js`);
        const W = await import(`${base}workbook.js`);
        const card = { type: "officeedit", lang: "fr", file: "ventes_mensuelles_2026-v4.xlsx", name: "ventes_mensuelles_2026.xlsx",
          kind: "xlsx", version: 4, from: 1, how: "operations", versions: [1, 4], counts: { changed: 13, added: 1, removed: 0 } };
        state.conv = { id: "shot", title: "Ventes 2026", turns: [
          { role: "user", text: "ajoute une colonne total, un graphique et mets les montants en euros" },
          { role: "assistant", files: [{ name: card.file, data: delivered }], widgets: [card] },
        ], attachments: [{ name: "ventes_mensuelles_2026.xlsx", content: orig, encoding: "base64", wb: { patches: [] } }] };
        await W.openDelivered(card.file, { lang: "fr" });
        await new Promise((r) => setTimeout(r, 1500));
        const root = document.querySelector(".wb-viewer");
        return {
          note: root?.querySelector(".wb-delivered")?.innerText || "",
          ver: root?.querySelector(".wb-ver")?.innerText || "",
          title: root?.querySelector(".wb-vtitle")?.innerText || "",
          d1: [...(root?.querySelectorAll('[role="gridcell"]') || [])].map((c) => c.innerText).filter((t) => /Total|20.?700/.test(t)).slice(0, 3),
          undo: !!root?.querySelector(".wb-vtools .wb-vsel"),
        };
      }, { orig: b64(ORIG), delivered: b64(DELIVERED) });
      // an edit is refused with a word (read only)
      await p.keyboard.press("Delete").catch(() => {});
      await p.waitForTimeout(400);
      const toast = await p.locator(".toast").allInnerTexts().catch(() => []);
      const overflow = await p.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
      await p.screenshot({ path: `${OUT}/${name}.png` });
      const row = { ...got, toast, overflow, outside, errors };
      const ok = /Version 4 livrée par Bird/.test(got.note) && /v4/.test(got.ver) && got.d1.length > 0 && !got.undo
        && !overflow && !outside.length && !errors.length;
      failed += ok ? 0 : 1;
      console.log(ok ? "ok  " : "FAIL", name, JSON.stringify(row));
      await b.close();
    }
  }
  process.exit(failed ? 1 : 0);
})();
