// Mode Réflexion in the browser, on the demo server (recorded answers, no model): the bird picker in the composer,
// the request it sends, and the answer's « A réfléchi 3 s · Précis · Faucon » header with its summary and checks.
//   BIRD_RATE_LIMIT=240 .venv/bin/python scripts/serve.py --demo --port 9351 &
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
  if (!(await page.locator(".turn-user").count())) return; // the pencil is disabled on an empty phone chat
  const narrow = await page.evaluate(() => innerWidth < 900);
  await page.click(narrow ? "#btn-new-top" : "#btn-new");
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
    // ---- A single native slider: Auto then five levels, selected as the thumb moves.
    await showPill(page);
    await pill.focus();
    await page.keyboard.press("Enter");
    await page.waitForTimeout(250);
    if ((await page.locator("#rf-menu").getAttribute("role")) !== "dialog") problems.push(`${name}: popover role`);
    const slider = page.locator('#rf-menu input[type="range"]');
    if ((await slider.count()) !== 1 || (await page.getByRole("slider", { name: "Niveau de réflexion" }).count()) !== 1)
      problems.push(`${name}: expected one named native slider`);
    if (!(await slider.evaluate(el => el.min === "0" && el.max === "5" && el.step === "1" && el === document.activeElement)))
      problems.push(`${name}: wrong range or keyboard focus`);
    if (!(await slider.getAttribute("aria-describedby") || "").split(/\s+/).includes("rf-summary"))
      problems.push(`${name}: missing accessible level hint`);
    if ((await page.locator("#rf-menu .rf-model").innerText()) !== (await page.locator("#md-button .md-pill-name").textContent()))
      problems.push(`${name}: reasoning names a different model than the composer`);
    await page.screenshot({ path: path.join(OUT, `rf-menu-${name}.png`) });
    const levels = ["auto", "colibri", "hirondelle", "faucon", "chouette", "albatros"];
    const labels = ["Auto", "Instantané", "Rapide", "Précis", "Approfondi", "Endurance"];
    const hints = new Set(), captions = new Set(), drawings = new Set();
    const current = page.locator('#rf-menu .rf-stops [data-state="current"]');
    for (const [i, level] of levels.entries()) {
      if (i) await page.keyboard.press("ArrowRight");
      if ((await slider.inputValue()) !== String(i) || (await pill.getAttribute("data-level")) !== level)
        problems.push(`${name}: arrow did not select ${level}`);
      if ((await slider.getAttribute("aria-valuetext")) !== labels[i] || (await page.locator("#rf-current").innerText()) !== labels[i])
        problems.push(`${name}: wrong accessible or visible name for ${level}`);
      hints.add(await page.locator("#rf-summary").textContent());
      captions.add(await page.locator("#rf-menu .rf-description").innerText());
      if ((await current.getAttribute("data-level")) !== level) problems.push(`${name}: wrong current icon for ${level}`);
      drawings.add(await current.locator("svg.rf-bird").innerHTML());
    }
    if ([hints, captions, drawings].some(values => values.size !== 6 || values.has("")))
      problems.push(`${name}: missing level descriptions or drawings`);
    await page.keyboard.press("ArrowLeft");
    await page.keyboard.press("ArrowLeft");
    await page.keyboard.press("Enter");
    await page.waitForTimeout(200);
    if (!(await page.locator("#rf-menu").isHidden())) problems.push(`${name}: a choice did not close the menu`);
    if ((await page.evaluate(() => document.activeElement?.id)) !== "rf-button") problems.push(`${name}: focus not returned`);
    if ((await pill.getAttribute("data-level")) !== "faucon") problems.push(`${name}: Faucon not picked`);
    // ---- Pointer open focuses the sheet. Dragging picks a level even before the pointer is released.
    await showPill(page);
    await pill.click();
    await page.waitForTimeout(250);
    const tapFocus = await page.evaluate(() => document.activeElement?.id);
    if (tapFocus !== "rf-menu") problems.push(`${name}: focus on click-open ${tapFocus}`);
    const box = await slider.boundingBox();
    const moveTo = step => page.mouse.move(box.x + box.width * step / 5, box.y + box.height / 2);
    await moveTo(3);
    await page.mouse.down();
    await moveTo(1);
    if ((await pill.getAttribute("data-level")) !== "colibri") problems.push(`${name}: drag not applied immediately`);
    await moveTo(3);
    await page.mouse.up();
    await page.keyboard.press("Escape");
    await page.waitForTimeout(150);
    if (!(await page.locator("#rf-menu").isHidden())) problems.push(`${name}: Escape after a click did not close`);
    if (!(await pill.evaluate(el => el === document.activeElement))) problems.push(`${name}: Escape did not return focus`);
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
    await slider.press("Home");
    await slider.press("Enter");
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
    const slider = page.locator('#rf-menu input[type="range"]');
    await slider.press("ArrowRight");
    await slider.press("ArrowRight");
    await slider.press("Enter");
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
