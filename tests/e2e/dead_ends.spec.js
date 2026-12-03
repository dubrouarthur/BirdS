// Dead ends of an exchange (audit « échanges parfaits », 02/12/2026), on the demo server with /api/chat routed:
//   - an answer cut by the length limit shows a calm row and « Continuer », keeps its next-step chips, and
//     « Continuer » picks the answer up where it ended (one turn, no « réponse coupée » jargon);
//   - a team that abstained (no verifiable figure) offers « Répondre en mode simple » once done, and the click
//     resends the request with agent « off »;
//   - a 70-message conversation still gets an answer (the server keeps the latest messages, never a 413).
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9481 &
//   BIRD_URL=http://127.0.0.1:9481/ SHOTS=/tmp/shots node tests/e2e/dead_ends.spec.js
// At 360 px and 1280 px, light and dark. Uses the preinstalled Playwright; never run `playwright install`.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9481/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
fs.mkdirSync(SHOTS, { recursive: true });
const sse = (events) => events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join("");
const CUT = "Le compostage transforme les déchets organiques en humus. Il demande trois choses : de l'air, de l'eau et";
const REST = " des matières variées, brunes et vertes, en couches alternées.";
const LANES = [
  { id: "chercheur", role: "chercheur", label: "Recherche", group: "research" },
  { id: "redacteur_a", role: "redacteur", label: "Version A", group: "drafts" },
];

let failures = 0;
function check(cond, what) {
  if (!cond) {
    failures++;
    console.log(`  FAIL ${what}`);
  } else console.log(`  ok  ${what}`);
}

async function open(browser, cfg) {
  const ctx = await browser.newContext({ viewport: cfg.viewport, colorScheme: cfg.scheme, isMobile: cfg.phone,
    hasTouch: cfg.phone, locale: "fr-FR", timezoneId: "Europe/Paris" });
  const page = await ctx.newPage();
  page.problems = [];
  page.bodies = [];
  page.on("pageerror", (e) => page.problems.push(String(e)));
  page.on("console", (m) => /Content Security Policy|Refused/.test(m.text()) && page.problems.push(m.text()));
  page.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith(URL) && !u.startsWith("data:") && !u.startsWith("blob:")) page.problems.push(`third party ${u}`);
  });
  await page.route("**/api/chat", async (route) => {
    const body = JSON.parse(route.request().postData() || "{}");
    page.bodies.push(body);
    const last = String(body.messages?.at(-1)?.content || "");
    let events;
    if (/compostage/i.test(last))
      events = [{ type: "answer", content: CUT, sources: [], stop_reason: "length" },
        { type: "final", pending: ["suggestions"] },
        { type: "suggestions", source: "model", items: [{ label: "Compost en appartement", prompt: "comment composter en appartement ?" }] }];
    else if (/Continue ta réponse/.test(last))
      events = [{ type: "answer", content: REST, sources: [], stop_reason: "answer" }];
    else if (/marché des vélos cargo/.test(last) && body.agent !== "off")
      events = [{ type: "agent_start", recipe: "deck_research", lanes: LANES },
        { type: "agent_done", ok: false, reason: "no_facts", caveats: [] },
        { type: "answer", content: "Je n'ai trouvé aucun chiffre vérifiable dans les sources consultées, et je ne mets jamais de chiffres inventés dans un fichier. Donnez-moi les chiffres ou une source, ou je réponds directement : « Répondre en mode simple ».", sources: [], stop_reason: "answer" }];
    else events = [{ type: "answer", content: `Réponse simple (${body.agent || "auto"}).`, sources: [], stop_reason: "answer" }];
    await route.fulfill({ status: 200, headers: { "content-type": "text/event-stream" }, body: sse([...events, { type: "done" }]) });
  });
  await page.goto(URL, { waitUntil: "networkidle" });
  await page.waitForTimeout(800);
  await page.evaluate(() => document.querySelector("dialog[open]")?.close());
  return { ctx, page };
}

async function send(page, text) {
  await page.fill("#composer-input", text);
  await page.press("#composer-input", "Control+Enter");
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 20000 });
  await page.waitForTimeout(400);
}

async function noScroll(page, label) {
  const [sw, cw] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
  check(sw <= cw + 1, `${label}: no horizontal scroll (${sw} ≤ ${cw})`);
}

(async () => {
  const browser = await chromium.launch();
  for (const cfg of [
    { name: "m360-light", viewport: { width: 360, height: 780 }, scheme: "light", phone: true },
    { name: "m360-dark", viewport: { width: 360, height: 780 }, scheme: "dark", phone: true },
    { name: "desk-light", viewport: { width: 1280, height: 900 }, scheme: "light", phone: false },
    { name: "desk-dark", viewport: { width: 1280, height: 900 }, scheme: "dark", phone: false },
  ]) {
    console.log(cfg.name);
    const { ctx, page } = await open(browser, cfg);
    // 1. a cut answer: the row, « Continuer », the chips; then the continuation in the same turn
    await send(page, "Explique-moi le compostage en détail");
    const row = page.locator('[data-notice="cut"]');
    check(await row.count() === 1, "cut answer: one calm row");
    // the calm row's words since b9a16e6 (i18n turn.cut « La réponse s'arrête ici : Bird peut la poursuivre. »)
    const cutWords = await row.innerText();
    check(/s'arrête ici[\s\S]*poursuivre/.test(cutWords) && !/limite|longueur|token/i.test(cutWords), "cut answer: plain words, no « limite de longueur »");
    check(await page.locator('[data-act="continue"]').count() === 1, "cut answer: « Continuer »");
    check(await page.locator(".chips-row .mchip").count() >= 1, "cut answer: next-step chips");
    await noScroll(page, "cut");
    await page.screenshot({ path: path.join(SHOTS, `dead-ends-cut-${cfg.name}.png`) });
    await page.click('[data-act="continue"]');
    await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 20000 });
    await page.waitForTimeout(400);
    const full = (await page.locator(".turn-bird").last().locator(".md").innerText()).trim();
    check(full.startsWith("Le compostage") && full.includes("couches alternées"), "« Continuer »: the answer goes on");
    check(await page.locator(".turn-bird").count() === 1, "« Continuer »: still one turn");
    check(await page.locator('[data-notice="cut"]').count() === 0, "« Continuer »: the row is gone");
    // 2. the team abstained: « Répondre en mode simple » once done, resent with agent « off »
    await page.evaluate(() => document.querySelector("#btn-new, [data-act='new-chat']")?.click());
    await page.waitForTimeout(400);
    await send(page, "Fais une présentation sur le marché des vélos cargo en Europe");
    const simple = page.locator('[data-act="agent-simple"]');
    check(await simple.count() === 1, "abstained team: « Répondre en mode simple »");
    await noScroll(page, "abstain");
    await page.screenshot({ path: path.join(SHOTS, `dead-ends-abstain-${cfg.name}.png`) });
    if (await simple.count()) {
      await simple.click();
      await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 20000 });
      await page.waitForTimeout(400);
      check(page.bodies.at(-1)?.agent === "off", "the click resends with agent « off »");
      check(/Réponse simple \(off\)/.test(await page.locator(".turn-bird").last().innerText()), "the simple answer shows");
    }
    check(!page.problems.length, `no page error, CSP or third-party request ${page.problems.join(" | ")}`);
    await ctx.close();
  }
  // 3. a 70-message conversation, straight to the real server (demo backend): an answer, never a 413
  const ctx = await browser.newContext();
  const many = [];
  for (let i = 0; i < 35; i++) many.push({ role: "user", content: `question ${i}` }, { role: "assistant", content: `réponse ${i}` });
  many.push({ role: "user", content: "et la suite ?" });
  const r = await ctx.request.post(`${URL}api/chat`, { data: { messages: many, lang: "fr" }, headers: { origin: URL.replace(/\/$/, "") } });
  check(r.status() === 200, `70 messages: ${r.status()} (no « too_many_messages »)`);
  await ctx.close();
  await browser.close();
  console.log(failures ? `${failures} failure(s)` : "all ok");
  process.exit(failures ? 1 : 0);
})();
