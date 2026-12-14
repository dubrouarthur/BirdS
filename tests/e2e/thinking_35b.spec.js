// Bird 35B's thinking and actions in the browser (docs/measures/thinking-35b-2026-12-10.md):
//  1. the trace « Réflexion »: each reasoning in its place between the steps (search → thinking → page read →
//     thinking), collapsible, with durations, on the demo server (recorded answers, the same « thought » events);
//  2. the slider describes the chosen model's effort (Bird 35B: « Effort élevé »), synthetic health unless live;
//  3. « Comparer les modèles » from the model selector: the same message to two models side by side, with the
//     server's figures, on a server whose Bird 35B is live (BIRD_LIVE_URL), the other model as it really is there;
//  4. the console's « Relancer » on a finished command (a recorded console card: no Bird Runner here), opened from
//     its step in the details: never in the thread.
// Light and dark, 360 px and 1280 px, FR and EN; no CSP or script error, no third-party request, no horizontal
// scroll. Uses the preinstalled Playwright (never `playwright install`).
//   BIRD_RATE_LIMIT=240 .venv/bin/python scripts/serve.py --demo --port 9092 &
//   BIRD_MODEL_35B_BASE_URL=… BIRD_MODEL_35B=… .venv/bin/python scripts/serve.py --from-env --port 9091 &
//   BIRD_URL=http://127.0.0.1:9092/ BIRD_LIVE_URL=http://127.0.0.1:9091/ SHOTS=docs/screenshots/thinking-35b-2026-12-10 \
//     node tests/e2e/thinking_35b.spec.js
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const DEMO = process.env.BIRD_URL || "http://127.0.0.1:9092/";
const LIVE = process.env.BIRD_LIVE_URL || "";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
fs.mkdirSync(OUT, { recursive: true });
const ASK = {
  fr: "Cherche pourquoi les petits modèles consomment moins, cite tes sources",
  en: "Search why small models use less energy, cite your sources",
};
const CONFIGS = [
  { name: "360-light", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "360-dark", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
  { name: "1280-light", viewport: { width: 1280, height: 860 }, colorScheme: "light" },
  { name: "1280-dark", viewport: { width: 1280, height: 860 }, colorScheme: "dark", reducedMotion: "reduce" },
];
let failures = 0;
const check = (cond, what) => {
  if (!cond) {
    failures += 1;
    console.log(`  FAIL ${what}`);
  } else console.log(`  ok   ${what}`);
};

async function prepare(ctx, base, lang, extra = {}) {
  const page = await ctx.newPage();
  const problems = [];
  page.on("console", (m) => m.type() === "error" && problems.push(m.text()));
  page.on("pageerror", (e) => problems.push(String(e)));
  page.on("request", (r) => {
    const u = new URL(r.url());
    if (!["127.0.0.1", "localhost"].includes(u.hostname) && !u.protocol.startsWith("data") && !u.protocol.startsWith("blob"))
      problems.push(`third party: ${r.url()}`);
  });
  await page.addInitScript(([lg, ex]) => {
    localStorage.setItem("bird.prefs", JSON.stringify({ lang: lg, welcomed: true, thinking: true, thinkingV: 2, ...ex }));
    localStorage.setItem("bird.reflexion", "faucon");
  }, [lang, extra]);
  await page.goto(base);
  await page.waitForSelector("#composer-input", { timeout: 20000 });
  return { page, problems };
}

async function send(page, text) {
  const before = await page.locator(".turn-user").count();
  for (let attempt = 0; attempt < 2; attempt++) {
    await page.fill("#composer-input", text);
    await page.press("#composer-input", "Control+Enter");
    await page.waitForTimeout(1000);
    if ((await page.locator(".turn-user").count()) > before) break;
  }
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 180000 });
  await page.waitForTimeout(400);
}

const noScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1);

async function traceCase(browser, cfg, lang) {
  const { name, ...opts } = cfg;
  const ctx = await browser.newContext({ ...opts, locale: lang === "fr" ? "fr-FR" : "en-GB" });
  const { page, problems } = await prepare(ctx, DEMO, lang, { mode: "demo" });
  const tag = `${name}-${lang}`;
  await send(page, ASK[lang]);
  await page.waitForTimeout(800);
  const bird = page.locator(".turn-bird").last();
  const work = bird.locator("details.worklog, details.steps").first();
  await work.locator(":scope > summary").click();
  await page.waitForTimeout(200);
  const order = await bird.locator("ol.timeline.trace > li").evaluateAll((lis) =>
    lis.map((li) => (li.classList.contains("step-thought") ? "think" : li.querySelector(".step-label")?.textContent || "step")),
  );
  check(order.length === 5 && order[0] === "think" && order[2] === "think" && order[4] === "think" && order[1] !== "think" && order[3] !== "think",
    `${tag}: the trace reads think → search → think → read → think (${order.join(" | ")})`);
  const label = await bird.locator("ol.timeline.trace").getAttribute("aria-label");
  check(lang === "fr" ? /Réflexion et étapes/.test(label) : /Reasoning and steps/.test(label), `${tag}: the trace is named (${label})`);
  check((await bird.locator(".step-thought .num").count()) === 3, `${tag}: each reasoning says how long it took`);
  check((await bird.locator("details.reasoning").count()) === 0, `${tag}: no second « Réflexion » block beside the trace`);
  // a reasoning opens on its whole text
  await bird.locator(".step-thought").nth(1).locator("summary").click();
  await page.waitForTimeout(150);
  const body = await bird.locator(".step-thought").nth(1).locator(".reasoning-body").innerText();
  check(lang === "fr" ? /je le lis en entier/.test(body) : /I read it in full/.test(body), `${tag}: an opened reasoning shows its text`);
  check(await noScroll(page), `${tag}: no horizontal scroll`);
  await bird.locator(".step-thought").nth(1).scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(OUT, `trace-${tag}.png`) });
  // after a reload: the trace is kept with the conversation
  await page.reload();
  await page.waitForSelector(".turn-bird");
  const kept = await page.locator(".turn-bird").last().locator("details.steps").first();
  await kept.locator(":scope > summary").click();
  check((await page.locator(".turn-bird").last().locator(".step-thought").count()) === 3, `${tag}: the trace survives a reload`);
  check(!problems.length, `${tag}: no script, CSP or third-party problem ${problems.join(" / ")}`);
  await ctx.close();
}

async function effortCase(browser, cfg, lang) {
  const { name, ...opts } = cfg;
  const ctx = await browser.newContext({ ...opts });
  if (!LIVE) await ctx.route("**/api/health*", async route => {
    const response = await route.fetch();
    const body = await response.json();
    const capabilities = { thinking: true, effort: true, tools: true,
      effort_levels: { colibri: "off", hirondelle: "low", faucon: "high", chouette: "xhigh", albatros: "xhigh" } };
    Object.assign(body, { modes: { server: true }, default_mode: "server", model_choice: true,
      model_state: "ready", model_label: "Bird 35B",
      models: [{ id: "bird-35b", label: "Bird 35B", available: true, default: true, capabilities }] });
    await route.fulfill({ response, json: body });
  });
  const { page, problems } = await prepare(ctx, LIVE || DEMO, lang, { mode: "server", hostedModel: "bird-35b" });
  const tag = `${name}-${lang}`;
  if (!(await page.locator("#rf-button").isVisible())) await page.fill("#composer-input", "?");
  await page.locator("#rf-button").click();
  await page.waitForSelector("#rf-menu:not([hidden])");
  await page.waitForTimeout(300);
  const slider = page.locator('#rf-menu input[type="range"]');
  check((await slider.getAttribute("aria-describedby") || "").split(/\s+/).includes("rf-summary"),
    `${tag}: the active level's effort is announced`);
  const [low, high, max] = lang === "fr" ? ["Effort faible", "Effort élevé", "Effort maximal"] : ["Low effort", "High effort", "Max effort"];
  for (const [step, expected] of [high, max, max].entries()) {
    if (step) await slider.press("ArrowRight");
    const hint = await page.locator("#rf-summary").textContent();
    check((await slider.inputValue()) === String(step + 3) && hint.endsWith(expected) && hint.length > expected.length,
      `${tag}: Bird 35B level ${step + 3} describes effort (${hint})`);
  }
  await slider.press("Home");
  await slider.press("ArrowRight");
  check(!/effort/i.test(await page.locator("#rf-summary").textContent()), `${tag}: instant mode clears the previous effort`);
  await slider.press("ArrowRight");
  check((await page.locator("#rf-summary").textContent()).endsWith(low), `${tag}: quick mode announces low effort`);
  await slider.press("ArrowRight");
  const box = await page.locator("#rf-menu").boundingBox();
  check(box && box.x >= 0 && box.x + box.width <= cfg.viewport.width + 0.5, `${tag}: the bird menu fits`);
  await page.screenshot({ path: path.join(OUT, `effort-${tag}.png`) });
  check(!problems.length, `${tag}: no problem ${problems.join(" / ")}`);
  await ctx.close();
}

async function arenaCase(browser, cfg, lang) {
  const { name, ...opts } = cfg;
  const ctx = await browser.newContext({ ...opts });
  const { page, problems } = await prepare(ctx, LIVE, lang, { mode: "server", hostedModel: "bird-35b" });
  const tag = `${name}-${lang}`;
  await page.fill("#composer-input", lang === "fr" ? "Explique en trois phrases la différence entre puissance et énergie." : "In three sentences, explain the difference between power and energy.");
  await page.locator("#md-button").click();
  await page.waitForSelector("#model-menu:not([hidden])");
  await page.locator('[data-act="arena"]').click();
  await page.waitForSelector(".arena", { state: "visible" });
  await page.waitForFunction(() => getComputedStyle(document.querySelector(".arena")).visibility === "visible");
  const focused = await page.waitForFunction(() => document.activeElement?.id === "arena-q", null, { timeout: 3000 }).then(() => true, () => false);
  check(focused, `${tag}: the message box has the focus (${await page.evaluate(() => `${document.activeElement?.tagName}#${document.activeElement?.id}.${document.activeElement?.className}`)})`);
  const names = await page.locator(".arena-name").allTextContents();
  check(names[0] === "Bird35B" && names[1] === "Bird S 4B", `${tag}: the model in use left, the other right (${names.join(" / ")})`);
  await page.locator('[data-act="arena-go"]').click();
  await page.waitForFunction(() => [...document.querySelectorAll(".arena-col")].every((c) => ["done", "error", "off"].includes(c.dataset.status)),
    null, { timeout: 240000 });
  await page.waitForTimeout(400);
  const big = page.locator('.arena-col[data-model="bird-35b"]');
  check((await big.getAttribute("data-status")) === "done", `${tag}: Bird 35B answered`);
  check((await big.locator(".arena-answer").innerText()).length > 40, `${tag}: its answer is written`);
  const figs = await big.locator(".arena-fig dt").allTextContents();
  check(figs.length >= 3, `${tag}: its figures come from the server (${figs.join(", ")})`);
  const other = await page.locator('.arena-col[data-model="bird-s-4b"]').getAttribute("data-status");
  check(["done", "error", "off"].includes(other), `${tag}: Bird S 4B says what happened (${other})`);
  check(await noScroll(page), `${tag}: no horizontal scroll`);
  const box = await page.locator(".arena").boundingBox();
  check(box && box.x >= -0.5 && box.x + box.width <= cfg.viewport.width + 0.5, `${tag}: the comparison fits the screen`);
  await page.screenshot({ path: path.join(OUT, `arena-${tag}.png`) });
  await page.keyboard.press("Escape");
  await page.waitForTimeout(200);
  check((await page.locator(".arena").count()) === 0, `${tag}: Escape closes it`);
  check(await page.evaluate(() => document.activeElement?.id === "md-button"), `${tag}: the focus goes back to the selector`);
  check((await page.locator(".turn-user").count()) === 0, `${tag}: nothing went into the conversation`);
  check(!problems.length, `${tag}: no problem ${problems.join(" / ")}`);
  await ctx.close();
}

// a recorded console run (birds/harness/tools/actions.py terminal_card), the stream the server sends for it
function consoleStream(lang) {
  const card = { type: "terminal", v: 1, lang: "sh", code: "ls -la bird_out", stdout: "total 24\n-rw-r--r-- 1 bird bird 18432 rapport.docx\n-rw-r--r-- 1 bird bird 4301 ventes.csv",
    stderr: "", cut: false, exit_code: 0, timed_out: false, ms: 412, files: [], isolated: true, run: 0 }; // prettier-ignore
  const step = { type: "step", index: 0, tool: "run_command", arguments: { command: "ls -la bird_out" }, info: { runner: { remote: true } },
    repairs: [], flags: [], preview: "", flagged_excerpt: "", code: null }; // prettier-ignore
  const said = lang === "fr" ? "Le dossier contient deux fichiers : le rapport et le tableau des ventes." : "The folder holds two files: the report and the sales table.";
  return [
    { type: "thought", at: 0, content: lang === "fr" ? "Je liste le dossier dans la console." : "I list the folder in the console.", seconds: 0.6 },
    { ...step, status: "running", summary: "", seconds: 0 },
    { ...step, status: "done", summary: "exit 0", seconds: 0.4 },
    { type: "widget", index: 0, widgets: [card] },
    { type: "delta", content: said },
    { type: "answer", content: said, widgets: [card], sources: [], stop_reason: "answer" },
    { type: "usage", model: "bird", model_id: "bird-35b", thinking: true, prompt_tokens: 900, completion_tokens: 60, seconds: 2.1, tool_calls: 1, bytes_fetched: 0 },
    { type: "final", pending: [] },
    { type: "done" },
  ].map((e) => `data: ${JSON.stringify(e)}\n\n`).join("");
}

async function consoleCase(browser, cfg, lang) {
  const { name, ...opts } = cfg;
  const ctx = await browser.newContext({ ...opts });
  const { page, problems } = await prepare(ctx, DEMO, lang, { mode: "demo" });
  const tag = `${name}-${lang}`;
  let asked = null;
  await page.route("**/api/chat", async (route) => {
    const body = JSON.parse(route.request().postData() || "{}");
    const last = body.messages?.[body.messages.length - 1]?.content || "";
    if (/ls -la bird_out/.test(last) && asked === null && /Relance|again/.test(last)) asked = last;
    await route.fulfill({ status: 200, headers: { "content-type": "text/event-stream" }, body: consoleStream(lang) });
  });
  await send(page, lang === "fr" ? "Liste les fichiers du dossier de sortie" : "List the files of the output folder");
  // the console is never in the thread (owner, 11/12/2026): only in the turn's details, on its step
  check((await page.locator(".turn-bird .widget-terminal").count()) === 0, `${tag}: no console in the thread`);
  await page.locator(".turn-bird details.steps > summary").last().click();
  await page.locator(".turn-bird details.steps li.wk-run > details > summary, .turn-bird details.steps details.step-box:has(.step-console) > summary").first().click();
  const opened = page.locator(".turn-bird details.steps .widget-terminal").first();
  check(await opened.waitFor({ state: "visible", timeout: 5000 }).then(() => true, () => false), `${tag}: the step opens on its console`);
  const rerun = page.locator('[data-act="term-rerun"]').first();
  check(await rerun.isVisible(), `${tag}: a finished command offers « ${lang === "fr" ? "Relancer" : "Run again"} »`);
  check(await noScroll(page), `${tag}: no horizontal scroll`);
  await page.locator(".widget-terminal").first().scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(OUT, `console-${tag}.png`) });
  await rerun.click();
  await page.waitForFunction(() => document.querySelectorAll(".turn-user").length === 2, null, { timeout: 20000 });
  for (let i = 0; i < 50 && asked === null; i++) await page.waitForTimeout(100); // the request reaches the route
  check(asked && asked.includes("`ls -la bird_out`"), `${tag}: « Relancer » asks Bird in words (${asked})`);
  check(!problems.length, `${tag}: no problem ${problems.join(" / ")}`);
  await ctx.close();
}

(async () => {
  const browser = await chromium.launch();
  for (const cfg of CONFIGS) {
    if (ONLY && !cfg.name.includes(ONLY)) continue;
    for (const lang of ["fr", "en"]) {
      if (lang === "en" && cfg.name.endsWith("dark")) continue; // EN once per size: the words, not the colours
      console.log(`[${cfg.name} ${lang}]`);
      await traceCase(browser, cfg, lang);
      await consoleCase(browser, cfg, lang);
      await effortCase(browser, cfg, lang);
      if (LIVE) await arenaCase(browser, cfg, lang);
    }
  }
  await browser.close();
  console.log(failures ? `${failures} check(s) failed` : "all checks passed");
  process.exit(failures ? 1 : 0);
})();
