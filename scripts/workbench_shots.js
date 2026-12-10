// Bird's computer as a workstation (docs/RUNNER.md, v5): « /demo poste de travail » replays a session recorded on the
// real runner (a TypeScript project set up with npm through the gate, built, tested, archived). The console under the
// answer: each « $ command », its output, the files written with their folder, the « Réseau » line (registry
// reached), the note. 1440 px and 360 px, light and dark; no request to a third party, no horizontal overflow.
//
//   .venv/bin/python scripts/serve.py --demo --port 9378 &
//   node scripts/workbench_shots.js http://127.0.0.1:9378/ docs/screenshots
//
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const fs = require("fs");

const URL = process.argv[2] || "http://127.0.0.1:9378/";
const OUT = process.argv[3] || "workbench-shots";
const SIZES = [["desk", { width: 1440, height: 900 }], ["m360", { width: 360, height: 780 }]];

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  let failed = 0;
  for (const [tag, viewport] of SIZES) {
    for (const theme of ["light", "dark"]) {
      const name = `workbench-${tag}-${theme}`;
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
      await p.locator("#composer-input").fill("/demo poste de travail");
      await p.locator("#btn-send").click();
      await p.waitForFunction(() => document.querySelectorAll(".turn-bird").length >= 1
        && !document.querySelector('.turn-bird[aria-busy="true"]') && document.querySelector(".widget-terminal"),
        null, { timeout: 60000 }).catch(() => {});
      await p.waitForTimeout(1200);
      const term = p.locator(".widget-terminal").last();
      const row = {
        runs: await term.locator(".term-run").count(),
        net: await term.locator(".term-net li").allInnerTexts().catch(() => []),
        files: await term.locator(".term-written:not(.term-net) li").allInnerTexts().catch(() => []),
        note: await term.locator(".term-note").innerText().catch(() => ""),
        overflow: await p.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1),
        outside,
        errors,
      };
      await term.evaluate((el) => el.scrollIntoView({ block: "start" })).catch(() => {});
      await p.waitForTimeout(300);
      await p.screenshot({ path: `${OUT}/${name}.png` });
      await term.screenshot({ path: `${OUT}/${name}-card.png` }).catch(() => {});
      const ok = row.runs === 3 && row.net.length === 1 && !row.overflow && !outside.length && !errors.length;
      failed += ok ? 0 : 1;
      console.log(ok ? "ok  " : "FAIL", name, JSON.stringify(row));
      await b.close();
    }
  }
  process.exit(failed ? 1 : 0);
})();
