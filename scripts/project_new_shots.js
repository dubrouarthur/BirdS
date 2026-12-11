// A new project from the chat (docs/CODE_PROJECTS.md, « Un projet neuf ») in the real page, with a real loop model:
// one app request, Bird creates a code project, writes its folders, runs its tests on Bird Runner, checks the page,
// and the canvas shows the entry page (its css/ and js/ files resolved under the strict CSP), then the « Projet » tab
// with the files. One request only; the same page is then shot at 1280 px and 360 px, light and dark.
//
//   BIRD_BASE_URL=... BIRD_MODEL=... BIRD_RUNNER_URL=... BIRD_RUNNER_TOKEN=... \
//     .venv/bin/python scripts/serve.py --from-env --port 9641 &
//   BIRD_URL=http://127.0.0.1:9641/ SHOTS=docs/screenshots/project-new node scripts/project_new_shots.js
//
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const pw = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9641/";
const SHOTS = process.env.SHOTS || path.join(process.cwd(), "project-new-shots");
const ASK = process.env.ASK || "Crée une application de suivi d'habitudes : ajout d'habitudes, cases à cocher par jour, "
  + "séries en cours, statistiques de la semaine et sauvegarde locale.";
const SIZES = [["desk", { width: 1280, height: 860 }], ["m360", { width: 360, height: 780 }]];

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  const browser = await pw.chromium.launch({ args: ["--disable-dev-shm-usage"] });
  const ctx = await browser.newContext({ locale: "fr-FR", colorScheme: "light", viewport: SIZES[0][1] });
  await ctx.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true })));
  const page = await ctx.newPage();
  const outside = [];
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("request", (r) => {
    const u = new globalThis.URL(r.url());
    if (!["127.0.0.1", "localhost"].includes(u.hostname) && !/^(data|blob|about):/.test(u.protocol)) outside.push(r.url());
  });
  await page.goto(URL);
  await page.waitForTimeout(1200);
  const t0 = Date.now();
  await page.locator("#composer-input").fill(ASK);
  await page.locator("#btn-send").click();
  // Progress shots while the loop works (the canvas fills as files are committed); the tests and the page check
  // run on Bird Runner after the person's « Autoriser », clicked here as a person would
  let n = 0;
  let allowed = 0;
  while (Date.now() - t0 < 600000) {
    await page.waitForTimeout(5000);
    const allow = page.locator('button:has-text("Autoriser")').last();
    if (await allow.isVisible().catch(() => false)) {
      if (!allowed) await page.screenshot({ path: `${SHOTS}/confirm.png` });
      await allow.click();
      allowed += 1;
      continue;
    }
    const busy = await page.evaluate(() => !!document.querySelector('.turn-bird[aria-busy="true"]'));
    if (n < 2 && busy && Date.now() - t0 > 20000 * (n + 1)) await page.screenshot({ path: `${SHOTS}/progress-${++n}.png` });
    if (!busy) break;
  }
  console.log("allowed", allowed);
  await page.waitForTimeout(2500);
  console.log("seconds", Math.round((Date.now() - t0) / 1000));
  for (const [tag, viewport] of SIZES) {
    for (const theme of ["light", "dark"]) {
      await page.setViewportSize(viewport);
      await page.emulateMedia({ colorScheme: theme });
      await page.waitForTimeout(900);
      await page.screenshot({ path: `${SHOTS}/page-${tag}-${theme}.png` });
      for (const id of ["code", "project", "preview"]) {
        const tab = page.locator(`#cv-tab-${id}`).last();
        if (!(await tab.count())) continue;
        await tab.click().catch(() => {});
        await page.waitForTimeout(1200);
        if (id !== "preview") await page.screenshot({ path: `${SHOTS}/${id}-${tag}-${theme}.png` });
      }
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
      console.log(tag, theme, JSON.stringify({ overflow }));
    }
  }
  const answer = await page.locator(".turn-bird").last().innerText().catch(() => "");
  console.log("answer", JSON.stringify(answer.slice(0, 1500)));
  console.log("outside", JSON.stringify(outside), "errors", JSON.stringify(errors));
  await browser.close();
  process.exit(outside.length || errors.length ? 1 : 0);
})();
