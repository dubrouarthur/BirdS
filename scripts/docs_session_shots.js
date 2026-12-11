// Screenshots of the document editors over a short session (docs_session_eval.py's counterpart in the page): a
// document, a deck and a sheet, each made then changed by a follow-up, at 1280 and 360 px, light and dark. Look at
// them: the updated element must show after each turn, with 2-3 next-step chips and the version history.
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9617 &
//   BIRD_URL=http://127.0.0.1:9617/ SHOTS=/tmp/docshots node scripts/docs_session_shots.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const URL = process.env.BIRD_URL || "http://127.0.0.1:9617/";
const OUT = process.env.SHOTS || "/tmp/docshots";
const SIZES = (process.env.SIZES || "1280,360").split(",").map(Number);
const SCHEMES = (process.env.SCHEMES || "light,dark").split(",");
const SESSIONS = {
  doc: ["Rédige un rapport sur l'éolien en mer en France", "Ajoute un tableau comparatif des principaux parcs"],
  deck: ["Fais une présentation de 10 diapositives pour pitcher une start-up de vélos cargo", "Change le thème pour un thème sombre"],
  sheet: ["Crée un tableur de budget mensuel avec les colonnes Poste, Prévu et Réel", "Ajoute une colonne Écart en %"],
};
fs.mkdirSync(OUT, { recursive: true });

async function ask(p, q) {
  await p.locator("#composer-input").fill(q);
  await p.locator("#btn-send").click();
  await p.waitForFunction(() => !document.querySelector("#btn-stop") || document.querySelector("#btn-stop").hidden, null, { timeout: 90000 }).catch(() => {});
  await p.waitForTimeout(2500);
}

const facts = () => {
  const last = [...document.querySelectorAll(".turn-bird")].pop();
  const vis = (e) => !!e && e.getBoundingClientRect().width > 0 && getComputedStyle(e).visibility !== "hidden";
  return {
    panelOpen: vis(document.querySelector(".cv:not([hidden])")),
    chips: last ? [...last.querySelectorAll("button")].filter((b) => b.closest("[class*='sugg'], [class*='follow'], [class*='chip'], [class*='next']")).map((b) => b.textContent.trim()).slice(0, 5) : [],
    cards: last ? last.querySelectorAll(".cv-card").length : 0,
    versionsUi: !!document.querySelector(".cv .cv-versions, .cv [class*='version']"),
    hscroll: document.documentElement.scrollWidth > innerWidth + 1,
    answer: (last?.querySelector(".md")?.innerText || "").slice(0, 200),
  };
};

(async () => {
  const browser = await chromium.launch();
  const rows = [];
  for (const [kind, turns] of Object.entries(SESSIONS))
    for (const w of SIZES)
      for (const scheme of SCHEMES) {
        const phone = w < 600;
        const ctx = await browser.newContext({ viewport: { width: w, height: phone ? 760 : 820 }, colorScheme: scheme, isMobile: phone, hasTouch: phone, locale: "fr-FR" });
        const p = await ctx.newPage();
        const errs = [];
        p.on("pageerror", (e) => errs.push(String(e)));
        await p.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true })));
        await p.goto(URL);
        await p.waitForTimeout(900);
        for (let i = 0; i < turns.length; i++) {
          await ask(p, turns[i]);
          const tag = `${kind}-${w}-${scheme}-t${i + 1}`;
          await p.screenshot({ path: path.join(OUT, `${tag}.png`) });
          const f = await p.evaluate(facts);
          rows.push({ tag, ...f, errors: errs.slice() });
          console.log(JSON.stringify(rows.at(-1)));
          if (phone) {
            // a phone: the deliverable opens in a full-screen sheet from its card; look at it, then close it again
            if (!f.panelOpen) {
              const open = p.locator(".turn-bird .cv-card-open").last();
              if (await open.isVisible().catch(() => false)) {
                await open.click();
                await p.waitForTimeout(900);
              }
            }
            await p.screenshot({ path: path.join(OUT, `${tag}-panel.png`) });
            const close = p.locator(".cv-head .cv-close, .cv-close").first();
            if (await close.isVisible().catch(() => false)) {
              await close.click();
              await p.waitForTimeout(500);
            }
          }
        }
        await ctx.close();
      }
  fs.writeFileSync(path.join(OUT, "shots.json"), JSON.stringify(rows, null, 1));
  await browser.close();
})();
