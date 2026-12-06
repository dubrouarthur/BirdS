// Errors and waits (audit « errors-waits », 02/12/2026), on the demo server with a scripted /api/chat stream
// (the page's fetch is replaced in the test only, so each failure is played exactly):
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9231 &
//   BIRD_URL=http://127.0.0.1:9231/ SHOTS=/tmp/shots node tests/e2e/errors_waits.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks: (1) the server fails mid-answer: the words stay, « Continuer » leads, « Réessayer » follows, the text
// survives a reload and no « Mode Agent » chip appears; (2) a draft sent back for a check stays, named « Premier jet », under
// « Bird vérifie et complète sa réponse… » until the new text replaces it; (3) a timeout after some words: the
// cut row with « Continuer » and three next steps; (4) the give-up line has its chips and no jargon. No CSP or
// script error, no horizontal scroll; screenshots at 360 px and 1280 px, light and dark (look at them).
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9231/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
fs.mkdirSync(OUT, { recursive: true });
const CONFIGS = [
  { name: "m360-light", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
  { name: "desk-light", viewport: { width: 1280, height: 900 }, colorScheme: "light" },
  { name: "desk-dark", viewport: { width: 1280, height: 900 }, colorScheme: "dark" },
];
const check = (cond, what) => {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
};

const WORDS =
  "Voici les trois points clés de la situation. Premier point : la trésorerie reste solide, avec trois mois " +
  "de charges couvertes. Deuxième point : le carnet de commandes progresse ";
const usage = { type: "usage", prompt_tokens: 10, completion_tokens: 40, seconds: 1.2, model: "bird" };
const SCRIPTS = {
  // the server fails after the first words (EndpointError « server » with words already sent)
  midfail: [[0, { type: "user", conv_lang: "fr" }], [200, { type: "delta", content: WORDS }],
    [200, { type: "error", code: "server", message: "Upstream 502" }]],
  // a whole draft, sent back once to be checked, then the checked answer
  check: [[0, { type: "delta", content: WORDS + "fort." }], [300, { type: "delta_reset", why: "check", action: "search", missing: ["résultats 2024", "résultats 2023"] }],
    [2500, { type: "delta", content: "Voici la version vérifiée : trésorerie solide, commandes en hausse." }],
    [100, { type: "answer", content: "Voici la version vérifiée : trésorerie solide, commandes en hausse.", stop_reason: "answer" }],
    [0, usage], [0, { type: "final", pending: [] }], [0, { type: "done" }]],
  // the time budget ends while the answer streams: kept as cut, with next steps
  cut: [[0, { type: "delta", content: WORDS }], [100, { type: "answer", content: WORDS.trim(), stop_reason: "timeout" }],
    [0, { type: "suggestions", source: "harness", items: [
      { label: "Relancer", prompt: "Reprends ma demande et réponds-y en entier." },
      { label: "Réponse courte", prompt: "Réponds à ma demande directement, en quelques lignes." },
      { label: "Étape par étape", prompt: "Découpe ma demande en étapes et réponds tout de suite à la première." }] }],
    [0, usage], [0, { type: "final", pending: [] }], [0, { type: "done" }]],
  // nothing usable: the calm give-up line and its chips
  giveup: [[300, { type: "answer", content: "J'ai déjà avancé : 2 recherches web. Je préfère vous donner une réponse sûre et complète. Choisissez une suite ci-dessous : je m'y mets tout de suite.", stop_reason: "max_steps" }],
    [0, { type: "suggestions", source: "harness", items: [
      { label: "Relancer", prompt: "Reprends ma demande et réponds-y en entier." },
      { label: "Réponse courte, sans recherche", prompt: "Réponds à ma demande directement, en quelques lignes, sans recherche en ligne." },
      { label: "Étape par étape", prompt: "Découpe ma demande en étapes et réponds tout de suite à la première." }] }],
    [0, usage], [0, { type: "final", pending: [] }], [0, { type: "done" }]],
};

function fakeFetch(scripts) {
  // runs in the page: /api/chat answers the scripted events of window.__play, with their delays
  const real = window.fetch.bind(window);
  window.fetch = (input, init) => {
    const url = typeof input === "string" ? input : input.url;
    const name = window.__play;
    if (!url.includes("/api/chat") || !name) return real(input, init);
    const steps = scripts[name];
    const enc = new TextEncoder();
    const body = new ReadableStream({
      async start(ctrl) {
        for (const [ms, ev] of steps) {
          await new Promise((r) => setTimeout(r, ms));
          ctrl.enqueue(enc.encode(`data: ${JSON.stringify(ev)}\n\n`));
        }
        ctrl.close();
      },
    });
    return Promise.resolve(new Response(body, { status: 200, headers: { "content-type": "text/event-stream" } }));
  };
}

async function ask(page, play, text) {
  await page.evaluate((p) => (window.__play = p), play);
  const before = await page.locator(".turn-user").count();
  await page.fill("#composer-input", text);
  await page.press("#composer-input", "Control+Enter");
  // the question shows once the conversation's modules are here (app.js engine(): just after the first screen)
  await page.waitForFunction((n) => document.querySelectorAll(".turn-user").length > n, before, { timeout: 15000 });
}

async function idle(page) {
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 20000 });
  await page.waitForTimeout(400);
}

(async () => {
  const browser = await chromium.launch();
  for (const cfg of CONFIGS) {
    console.log(cfg.name);
    const ctx = await browser.newContext(cfg);
    const page = await ctx.newPage();
    const problems = [];
    page.on("pageerror", (e) => problems.push(String(e)));
    page.on("console", (m) => m.type() === "error" && /Content Security|Refused/.test(m.text()) && problems.push(m.text()));
    await page.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true })));
    await page.addInitScript(fakeFetch, SCRIPTS);
    await page.goto(URL);
    await page.waitForSelector("#composer-input");

    // (1) mid-answer failure
    await ask(page, "midfail", "Fais le point sur la situation");
    await idle(page);
    const last = page.locator(".turn-bird").last();
    check((await last.innerText()).includes("la trésorerie reste solide"), "the words already shown stay on a failure");
    const acts = await last.locator(".notice-actions button").evaluateAll((b) => b.map((x) => x.dataset.act || ""));
    check(acts[0] === "continue" && acts.includes("retry"), `« Continuer » first, « Réessayer » after (${acts})`);
    check(!/réglages|simplifiez/i.test(await last.locator(".notice").innerText()), "no settings, no blame on the hosted card");
    await page.screenshot({ path: path.join(OUT, `errors-midfail-${cfg.name}.png`) });
    await page.reload();
    await page.waitForSelector(".turn-bird");
    const after = page.locator(".turn-bird").last();
    check((await after.innerText()).includes("la trésorerie reste solide"), "the words survive a reload");
    check((await page.locator(".crew-chip").count()) === 0, "no « Mode Agent activé » chip on a plain turn");

    // (2) a draft checked
    await ask(page, "check", "Et maintenant ?");
    await page.waitForFunction(() => /relit sa réponse|poursuit la recherche/.test(document.querySelector(".turn-bird:last-of-type .live")?.innerText || ""),
      null, { timeout: 5000 }); // prettier-ignore
    const dimmed = await page.locator(".turn-bird").last().locator("[data-redraft]").count();
    check(dimmed === 1, "the draft stays, named « Premier jet », under « Bird relit sa réponse et la complète… »");
    await page.screenshot({ path: path.join(OUT, `errors-check-${cfg.name}.png`) });
    await idle(page);
    const checked = await page.locator(".turn-bird").last().innerText();
    check(checked.includes("version vérifiée") && !checked.includes("carnet de commandes"), "the checked answer replaces the draft");

    // (3) cut by the time budget
    await ask(page, "cut", "Détaille");
    await idle(page);
    const cut = page.locator(".turn-bird").last();
    check((await cut.locator('[data-notice="cut"] [data-act="continue"]').count()) === 1, "a cut answer offers « Continuer »");
    check((await cut.locator(".chips-row .mchip").count()) === 3, "three next steps under a cut answer");
    await page.screenshot({ path: path.join(OUT, `errors-cut-${cfg.name}.png`) });

    // (4) give-up line
    await ask(page, "giveup", "Compare tout");
    await idle(page);
    const gu = page.locator(".turn-bird").last();
    const gtext = await gu.innerText();
    check(!/reformul|limites fixées|tourner en boucle|gaspill/i.test(gtext), "no jargon, no « reformulez »");
    check((await gu.locator(".chips-row .mchip").count()) === 3, "three next steps under the give-up line");
    await page.screenshot({ path: path.join(OUT, `errors-giveup-${cfg.name}.png`) });

    const wide = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
    check(!wide, "no horizontal scroll");
    check(!problems.length, `no script or CSP error ${problems.join(" | ")}`);
    await ctx.close();
  }
  await browser.close();
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
