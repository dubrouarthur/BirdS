// Mode Réflexion in the browser, on the demo server (recorded answers, no model): the bird picker in the composer,
// the request it sends, and the answer's « A réfléchi 3 s · Précis · Faucon » header with its summary and checks.
//   .venv/bin/python scripts/serve.py --demo --port 9351 &
//   BIRD_URL=http://127.0.0.1:9351/ SHOTS=/tmp/shots node tests/e2e/reflexion.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks: six choices with their drawings, the keyboard (Enter opens, arrows move, Escape closes and gives the
// focus back), the choice kept after a reload and sent as `reflexion`, Faucon's header (votre choix, summary, the
// calculations redone by Bird), Auto's header (« choix de la démo »: no model in the demo, the fallback cues choose), Colibri for « bonjour » (no reasoning), no motion
// with prefers-reduced-motion, no third-party request, no CSP or script error, no horizontal scroll; screenshots at
// 360 px and 1440 px, light and dark (look at them). ONLY=<config part> narrows.
const { chromium } = require("playwright");
const { navTo } = require("./nav-ui"); // the profile menu's entries (UI/UX batch B)
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9351/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
fs.mkdirSync(OUT, { recursive: true });
const CALC = "Un abonnement coûte 14,90 € par mois, ou 149 € par an. Sur deux ans, lequel est le moins cher et de combien ?";
const CONFIGS = [
  { name: "m360-light", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
  { name: "desk-light", viewport: { width: 1440, height: 900 }, colorScheme: "light" },
  { name: "desk-dark", viewport: { width: 1440, height: 900 }, colorScheme: "dark", reducedMotion: "reduce" },
];

// a phone's empty one-row composer shows the reasoning pill with the first words only (first-screen.css, 3f96df9):
// type a draft first, as a person picks the bird for the message they are writing
async function showPill(page) {
  if (await page.locator("#rf-button").isVisible()) return;
  await page.fill("#composer-input", "Combien font 17 × 23 ?");
  await page.locator("#rf-button").waitFor({ state: "visible", timeout: 5000 });
}

async function send(page, text) {
  const before = await page.locator(".turn-user").count();
  for (let attempt = 0; attempt < 2; attempt++) {
    await page.fill("#composer-input", text);
    await page.press("#composer-input", "Control+Enter");
    await page.waitForTimeout(1200);
    if ((await page.locator(".turn-user").count()) > before) break;
  }
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
  await page.waitForTimeout(500);
}

async function newConv(page) {
  const narrow = await page.evaluate(() => innerWidth < 900);
  await page.click(narrow ? "#btn-new-top" : "#btn-new").catch(() => {});
  await page.waitForTimeout(200);
}

(async () => {
  const browser = await chromium.launch();
  const problems = [];
  for (const cfg of CONFIGS) {
    if (ONLY && !cfg.name.includes(ONLY)) continue;
    const { name, ...opts } = cfg;
    const ctx = await browser.newContext({ ...opts, locale: "fr-FR", timezoneId: "Europe/Paris" });
    const page = await ctx.newPage();
    // a returning visitor: the first-visit welcome (a modal) opens once the late modules are in, possibly after the
    // dialog[open] sweep below; this spec is not about the welcome
    await page.addInitScript(() => {
      try {
        const prefs = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
        if (!prefs.welcomed) localStorage.setItem("bird.prefs", JSON.stringify({ ...prefs, welcomed: true }));
      } catch {}
    });
    const bodies = [];
    page.on("request", (r) => {
      const u = r.url();
      if (!u.startsWith("http://127.0.0.1") && !u.startsWith("data:") && !u.startsWith("blob:"))
        problems.push(`${name}: third-party request ${u}`);
      if (u.includes("/api/chat") && r.method() === "POST") bodies.push(r.postData() || "");
    });
    page.on("console", (m) => {
      if (m.type() === "error" || /Content Security Policy|Refused/.test(m.text()))
        problems.push(`${name}: console ${m.type()}: ${m.text()}`);
    });
    page.on("pageerror", (e) => problems.push(`${name}: pageerror ${e.message}`));
    await page.goto(URL, { waitUntil: "networkidle" });
    await page.waitForTimeout(1000);
    await page.evaluate(() => document.querySelector("dialog[open]")?.close());
    const pill = page.locator("#rf-button");
    if ((await pill.getAttribute("aria-label")) !== "Réflexion\u00a0: Auto") problems.push(`${name}: pill label ${await pill.getAttribute("aria-label")}`);
    // ---- the menu (as ChatGPT's model picker), with the keyboard: « Auto » then five birds, one row each
    await showPill(page);
    await pill.focus();
    await page.keyboard.press("Enter");
    await page.waitForTimeout(250);
    if ((await page.locator("#rf-menu").getAttribute("role")) !== "dialog") problems.push(`${name}: popover role`);
    // Auto, three levels and « Plus » in view; Instantané and Endurance folded under « Plus » (UI/UX batch A, N2)
    const rows = await page.locator("#rf-menu .rf-opt:not([hidden])").count();
    if (rows !== 5) problems.push(`${name}: ${rows} rows in the menu`);
    if ((await page.locator("#rf-menu .rf-opt[data-level][hidden]").count()) !== 2) problems.push(`${name}: Instantané and Endurance not under « Plus »`);
    if (await page.locator("#rf-menu .rf-opt-bird").count()) problems.push(`${name}: a bird's name shown in a row`);
    if ((await page.locator('#rf-menu .rf-opt[data-level="auto"]').getAttribute("aria-checked")) !== "true") problems.push(`${name}: Auto not checked on open`);
    const drawn = await page.locator("#rf-menu .rf-opt:not([hidden]) svg path").count();
    if (drawn < 4) problems.push(`${name}: ${drawn} drawings`);
    const focused = await page.evaluate(() => document.activeElement?.dataset?.level);
    if (focused !== "auto") problems.push(`${name}: focus on open ${focused}`);
    await page.screenshot({ path: path.join(OUT, `rf-menu-${name}.png`) });
    for (const _ of [1, 2]) await page.keyboard.press("ArrowDown");
    await page.waitForTimeout(100);
    if ((await page.evaluate(() => document.activeElement?.dataset?.level)) !== "faucon") problems.push(`${name}: arrows`);
    await page.keyboard.press("Enter");
    await page.waitForTimeout(200);
    if (!(await page.locator("#rf-menu").isHidden())) problems.push(`${name}: a choice did not close the menu`);
    if ((await page.evaluate(() => document.activeElement?.id)) !== "rf-button") problems.push(`${name}: focus not returned`);
    if ((await pill.getAttribute("data-level")) !== "faucon") problems.push(`${name}: Faucon not picked`);
    // ---- opened by a click or a tap: focus on the sheet itself, no focus ring drawn on a row
    await showPill(page);
    await pill.click();
    await page.waitForTimeout(250);
    const tapFocus = await page.evaluate(() => document.activeElement?.id);
    if (tapFocus !== "rf-menu") problems.push(`${name}: focus on click-open ${tapFocus}`);
    await page.keyboard.press("Escape");
    await page.waitForTimeout(150);
    if (!(await page.locator("#rf-menu").isHidden())) problems.push(`${name}: Escape after a click did not close`);
    await page.reload({ waitUntil: "networkidle" });
    await page.waitForTimeout(800);
    await page.evaluate(() => document.querySelector("dialog[open]")?.close());
    if ((await pill.getAttribute("data-level")) !== "faucon") problems.push(`${name}: choice not kept after reload`);
    await page.screenshot({ path: path.join(OUT, `rf-pill-${name}.png`) });
    // ---- Faucon, chosen
    await newConv(page);
    await send(page, CALC);
    if (!/"reflexion":"faucon"/.test(bodies.at(-1) || "")) problems.push(`${name}: request body ${String(bodies.at(-1)).slice(0, 80)}`);
    let last = page.locator(".turn-bird").last();
    const flight = last.locator("details.rf-flight");
    if (!(await flight.count())) {
      problems.push(`${name}: no flight header`);
      await page.screenshot({ path: path.join(OUT, `FAIL-rf-${name}.png`) });
      await ctx.close();
      continue;
    }
    const line = (await flight.locator(".rf-line").innerText()).trim();
    // plain words (C2): « A réfléchi 3 s » (or « Réflexion »), the level and the bird after it, who chose in the tooltip
    if (!/^(A réfléchi \d+\s?s|Réflexion)$/.test(line)) problems.push(`${name}: « ${line} »`);
    const meta = (await flight.locator(".rf-meta").innerText()).trim();
    if (meta !== "Précis · Faucon") problems.push(`${name}: meta « ${meta} »`);
    if (!/votre choix/.test((await flight.locator(".rf-meta").getAttribute("title")) || "")) problems.push(`${name}: who chose, not in the tooltip`);
    if (await flight.evaluate((el) => el.open)) problems.push(`${name}: header opens by itself`);
    await flight.locator(":scope > summary").focus();
    await page.keyboard.press("Enter");
    await page.waitForTimeout(200);
    if (!(await flight.evaluate((el) => el.open))) problems.push(`${name}: Enter did not open the header`);
    const sum = await flight.locator(".rf-sum li").count();
    if (sum < 2) problems.push(`${name}: summary lines ${sum}`);
    const facts = await flight.locator(".rf-facts").innerText();
    if (!/calculs refaits par Bird\s:\stous justes/.test(facts)) problems.push(`${name}: facts « ${facts} »`);
    // « Voir la réflexion complète » only when it says more than the summary (TURN-11: the demo's repeats it)
    const fullSaysMore = await last.evaluate((el) => {
      const flat = (s) => String(s || "").toLowerCase().replace(/[\s•·\-–—*]+/g, " ").trim();
      const sum = flat([...el.querySelectorAll(".rf-sum li")].map((li) => li.textContent).join(" "));
      const full = flat(el.querySelector(".rf-full .reasoning-body")?.textContent);
      return !full || (full !== sum && !sum.includes(full));
    });
    if (!fullSaysMore) problems.push(`${name}: the full reasoning repeats the summary`);
    // one logo only (owner, 02/12/2026): no bird drawing in the flight line, Bird's own mark above is enough
    if (await flight.locator(".rf-badge, .rf-bird").count()) problems.push(`${name}: a bird drawing in the flight line`);
    const [sw, cw] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
    if (sw > cw + 1) problems.push(`${name}: horizontal scroll ${sw} > ${cw}`);
    await page.waitForTimeout(900);
    const vp = page.viewportSize();
    await page.setViewportSize({ width: vp.width, height: 1500 });
    await page.waitForTimeout(250);
    await page.locator(".turn-user").last().scrollIntoViewIfNeeded();
    await page.screenshot({ path: path.join(OUT, `rf-faucon-${name}.png`) });
    await last.screenshot({ path: path.join(OUT, `rf-faucon-${name}-crop.png`) });
    await page.setViewportSize(vp);
    await page.waitForTimeout(300);
    // ---- Auto: Bird chooses (in the demo, the fallback cues: no model)
    await showPill(page);
    await pill.click();
    await page.waitForTimeout(200);
    await page.locator('#rf-menu .rf-opt[data-level="auto"]').click({ timeout: 5000 });
    await page.waitForTimeout(150);
    await newConv(page);
    await send(page, CALC);
    last = page.locator(".turn-bird").last();
    const meta2 = (await last.locator(".rf-flight .rf-meta").innerText().catch(() => "")).trim();
    // the demo is said once (the pill, the welcome note): not « choix de la démo » on each answer (TURN-15)
    if (meta2 !== "Précis · Faucon") problems.push(`${name}: auto meta « ${meta2} »`);
    await send(page, "bonjour");
    last = page.locator(".turn-bird").last();
    // an instant answer has no flight line: nothing was thought (TURN-05)
    if (await last.locator(".rf-flight").count()) problems.push(`${name}: bonjour shows a flight line`);
    if (await last.locator("details.rf-full").count()) problems.push(`${name}: Colibri shows a reasoning`);
    const [sw2, cw2] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
    if (sw2 > cw2 + 1) problems.push(`${name}: horizontal scroll ${sw2} > ${cw2}`);
    await last.screenshot({ path: path.join(OUT, `rf-colibri-${name}-crop.png`) });
    await ctx.close();
  }
  // ---- Settings and the picker say the same thing: a bird picked survives a theme change, the switch still works
  if (!ONLY || "settings".includes(ONLY)) {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: "fr-FR" });
    const page = await ctx.newPage();
    page.on("pageerror", (e) => problems.push(`settings: pageerror ${e.message}`));
    await page.addInitScript(() => {
      if (sessionStorage.getItem("seeded")) return;
      sessionStorage.setItem("seeded", "1");
      localStorage.setItem("bird.prefs", JSON.stringify({ thinking: false, thinkingV: 2, lang: "fr", welcomed: true }));
    });
    await page.goto(URL, { waitUntil: "networkidle" });
    await page.waitForTimeout(800);
    await page.evaluate(() => document.querySelector("dialog[open]")?.close());
    const pill = page.locator("#rf-button");
    if ((await pill.getAttribute("data-level")) !== "colibri") problems.push(`settings: reasoning off reads ${await pill.getAttribute("data-level")}`);
    await pill.click();
    await page.locator('#rf-menu .rf-opt[data-level="faucon"]').click();
    await page.waitForTimeout(200);
    await navTo(page, "#nav-settings");
    await page.waitForTimeout(400);
    // UX audit 03/12/2026: Settings holds the composer's six levels (a select), never an on/off switch beside them
    if ((await page.inputValue("#set-reflexion")) !== "faucon") problems.push("settings: the default level did not follow Faucon");
    if ((await page.locator("#set-reflexion option").count()) !== 6) problems.push("settings: the six levels are not all offered");
    if (await page.locator("#set-thinking").count()) problems.push("settings: the old on/off switch is still there");
    await page.selectOption("#set-theme", "dark");
    await page.waitForTimeout(300);
    if ((await pill.getAttribute("data-level")) !== "faucon") problems.push(`settings: a theme change reset the bird to ${await pill.getAttribute("data-level")}`);
    if ((await page.evaluate(() => localStorage.getItem("bird.reflexion"))) !== "faucon") problems.push("settings: stored bird changed");
    await page.selectOption("#set-reflexion", "colibri");
    await page.waitForTimeout(300);
    if ((await pill.getAttribute("data-level")) !== "colibri") problems.push("settings: Colibri chosen in Settings is not the composer's");
    await page.selectOption("#set-reflexion", "auto");
    await page.waitForTimeout(300);
    if ((await pill.getAttribute("data-level")) !== "auto") problems.push("settings: Auto chosen in Settings is not the composer's");
    if ((await page.evaluate(() => localStorage.getItem("bird.reflexion"))) !== "auto") problems.push("settings: Auto not remembered");
    await ctx.close();
  }
  await browser.close();
  if (problems.length) {
    console.log("PROBLEMS:\n" + problems.join("\n"));
    process.exit(1);
  }
  console.log("reflexion e2e: all checks passed");
})();
