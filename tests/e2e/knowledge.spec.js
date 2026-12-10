// « Bases de connaissances » and « Bird sur mesure » in the browser, on the demo server (docs/KNOWLEDGE.md):
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9477 &
//   BIRD_URL=http://127.0.0.1:9477/ SHOTS=/tmp/shots node tests/e2e/knowledge.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks:
//   - the « Connaissances » page: empty state, a base created (a name is required), the six fixture documents added
//     with the counters, a refused file said with its reason, everything kept on this device (localStorage list,
//     IndexedDB passages; nothing of the documents in localStorage);
//   - « # » in the message box: the menu (keyboard: arrows, Enter), the chip, the turn carries the base and the
//     preselected passages (explicit), the answer cites [1] from the documents' own sentences, the « Dans vos
//     documents » card, the source opens the viewer at the cited passage (highlighted), Échap closes it;
//   - « Bird sur mesure »: examples proposed (the demo: extraction, labelled), checked, the readiness meter, the export
//     refused without the statement, then a zip downloaded;
//   - no third-party request, no CSP or script error, no horizontal scroll.
// Screenshots at 360 px and 1440 px, light and dark (look at them). ONLY=<config part> narrows.
const { chromium } = require("playwright");
const { navTo } = require("./nav-ui"); // the profile menu's entries (UI/UX batch B)
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9477/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
const FIX = path.join(__dirname, "..", "fixtures", "knowledge");
fs.mkdirSync(OUT, { recursive: true });
const CONFIGS = [
  { name: "m360-light", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
  { name: "desk-light", viewport: { width: 1440, height: 900 }, colorScheme: "light" },
  { name: "desk-dark", viewport: { width: 1440, height: 900 }, colorScheme: "dark" },
];
const FILES = fs.readdirSync(FIX).filter((f) => /\.(pdf|docx|xlsx|csv|md|txt)$/.test(f)).sort();

async function noScroll(page, label, problems) {
  const [sw, cw] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
  if (sw > cw + 1) problems.push(`${label}: horizontal scroll ${sw} > ${cw}`);
}

async function openSide(page, narrow) {
  if (narrow && (await page.locator("#btn-menu").isVisible())) {
    if ((await page.locator("#btn-menu").getAttribute("aria-expanded")) !== "true") await page.click("#btn-menu");
    await page.waitForTimeout(350);
  }
}

(async () => {
  const browser = await chromium.launch();
  const problems = [];
  for (const cfg of CONFIGS) {
    if (ONLY && !cfg.name.includes(ONLY)) continue;
    const { name, ...opts } = cfg;
    const narrow = opts.viewport.width < 900;
    const ctx = await browser.newContext({ ...opts, locale: "fr-FR", timezoneId: "Europe/Paris", acceptDownloads: true });
    const page = await ctx.newPage();
    const bodies = [];
    page.on("request", (r) => {
      const u = r.url();
      if (!u.startsWith("http://127.0.0.1") && !u.startsWith("data:") && !u.startsWith("blob:")) problems.push(`${name}: third-party request ${u}`);
      if (u.endsWith("/api/chat")) bodies.push(JSON.parse(r.postData() || "{}"));
    });
    page.on("console", (m) => {
      if (m.type() === "error" || /Content Security Policy|Refused/.test(m.text())) problems.push(`${name}: console ${m.type()}: ${m.text()}`);
    });
    page.on("pageerror", (e) => problems.push(`${name}: pageerror ${e.message}`));
    const shot = (what, el = page) => el.screenshot({ path: path.join(OUT, `knowledge-${what}-${name}.png`) });
    try {
      await page.goto(URL, { waitUntil: "networkidle" });
      await page.waitForTimeout(900);
      await page.keyboard.press("Escape").catch(() => {});

      // ---------------------------------------------------------------- the page, empty
      await openSide(page, narrow);
      await navTo(page, "#nav-knowledge");
      await page.waitForSelector("#view-knowledge:not([hidden]) .kb-empty", { timeout: 10000 });
      if (!/#connaissances$/.test(page.url())) problems.push(`${name}: no address for the page`);
      await page.waitForTimeout(300);
      await shot("empty");
      await noScroll(page, `${name}/empty`, problems);

      // ---------------------------------------------------------------- a base, its documents
      await page.click(".kb-new button[type=submit]");
      if (!(await page.locator(".kb-new .kb-err").isVisible())) problems.push(`${name}: an empty name is not refused`);
      await page.fill("#kb-new-name", "Coopérative Lumen");
      await page.press("#kb-new-name", "Enter");
      await page.waitForSelector(".kb-base");
      const chooser = page.waitForEvent("filechooser");
      await page.click('[data-act="kb-add"]');
      const fc = await chooser;
      const bad = path.join(OUT, "virus.exe");
      fs.writeFileSync(bad, "MZ");
      await fc.setFiles([...FILES.map((f) => path.join(FIX, f)), bad]);
      await page.waitForSelector(".kb-report", { timeout: 60000 });
      const docs = await page.locator(".kb-doc").count();
      if (docs !== FILES.length) problems.push(`${name}: ${docs} documents indexed, ${FILES.length} expected`);
      const report = await page.locator(".kb-report").innerText();
      if (!/1 refusé/.test(report) || !/virus\.exe/.test(report)) problems.push(`${name}: the refused file is not said: ${report}`);
      const kept = await page.evaluate(() => ({ ls: localStorage.getItem("bird.kb") || "", all: JSON.stringify({ ...localStorage }) }));
      if (/télétravail/i.test(kept.all)) problems.push(`${name}: a document's words are in localStorage`);
      if (!/Coop/.test(kept.ls)) problems.push(`${name}: the base is not kept`);
      await page.waitForTimeout(300);
      await shot("base");
      await noScroll(page, `${name}/base`, problems);

      // ---------------------------------------------------------------- « # » in the message box
      if (await page.locator("#btn-back").isVisible()) await page.click("#btn-back");
      else await openSide(page, narrow).then(() => page.click("#btn-new"));
      await page.waitForSelector("#view-chat:not([hidden])");
      await page.click("#composer-input");
      await page.keyboard.type("Combien de jours de télétravail par semaine ? #lum");
      await page.waitForSelector("#kb-menu:not([hidden]) [role=option]");
      if ((await page.locator("#composer-input").getAttribute("aria-activedescendant")) !== "kb-opt-0") problems.push(`${name}: the menu is not the combobox's`);
      await shot("hash", page.locator(".dock"));
      await page.keyboard.press("Enter");
      await page.waitForSelector("#kb-chips:not([hidden]) .kb-chip");
      const typed = await page.inputValue("#composer-input");
      if (/#lum/.test(typed)) problems.push(`${name}: the « #lum » stays in the message: ${typed}`);
      await shot("chip", page.locator(".dock"));
      await page.press("#composer-input", "Control+Enter");
      await page.waitForFunction(() => document.querySelector(".turn-bird") && !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
      await page.waitForTimeout(600);
      const body = bodies[bodies.length - 1] || {};
      const k = body.knowledge;
      if (!k || !k.explicit || k.bases?.[0]?.name !== "Coopérative Lumen" || !k.passages?.length) problems.push(`${name}: the turn does not carry the base: ${JSON.stringify(k || {}).slice(0, 200)}`);
      else if (k.passages.reduce((n, p) => n + p.text.length, 0) > 72000) problems.push(`${name}: the passages are over the turn's cap`);
      const answer = await page.locator(".turn-bird").last().innerText();
      if (!/2 jours par semaine/.test(answer)) problems.push(`${name}: the answer is not the document's: ${answer.slice(0, 200)}`);
      if (!(await page.locator('.turn-bird [data-widget="knowledge"] .kb-hit').count())) problems.push(`${name}: no « Dans vos documents » card`);
      await page.locator('[data-widget="knowledge"]').scrollIntoViewIfNeeded();
      await shot("answer");
      await noScroll(page, `${name}/answer`, problems);

      // ---------------------------------------------------------------- the citation opens the document at the passage
      await page.locator(".turn-bird sup.cite > a").first().click();
      await page.waitForSelector(".cite-bubble button.cite-bubble-title");
      await shot("bubble");
      await page.click(".cite-bubble button.cite-bubble-title");
      await page.waitForSelector(".kb-viewer[open] mark.kb-cited", { timeout: 8000 });
      const cited = await page.locator(".kb-viewer mark.kb-cited").innerText();
      if (!/télétravail/i.test(cited)) problems.push(`${name}: the viewer does not show the cited passage: ${cited.slice(0, 120)}`);
      await page.waitForTimeout(300);
      await shot("viewer");
      await page.keyboard.press("Escape");
      await page.waitForTimeout(200);
      if (await page.locator(".kb-viewer[open]").count()) problems.push(`${name}: Échap does not close the viewer`);

      // ---------------------------------------------------------------- « Bird sur mesure »
      await openSide(page, narrow);
      await navTo(page, "#nav-knowledge");
      await page.click("#kb-tab-dataset");
      await page.click('[data-act="kb-propose"]');
      await page.waitForSelector(".kb-pair", { timeout: 30000 });
      await page.waitForSelector('[data-act="kb-check"]', { timeout: 30000 });
      if (!(await page.locator(".kb-note").first().isVisible())) problems.push(`${name}: the extraction is not labelled`);
      await page.click('[data-act="kb-check"]');
      await page.waitForSelector(".kb-pair.is-ok", { timeout: 10000 });
      const count = await page.locator(".kb-ready-count").innerText();
      if (!/^\d+ prêts sur \d+$/.test(count.trim())) problems.push(`${name}: the readiness count reads « ${count} »`);
      await page.waitForTimeout(300);
      await shot("dataset");
      await noScroll(page, `${name}/dataset`, problems);
      await page.locator(".kb-export").scrollIntoViewIfNeeded();
      await page.click('[data-act="kb-export"]');
      await page.waitForTimeout(300);
      if (!/Cochez la déclaration/.test(await page.locator("#toasts").innerText().catch(() => ""))) problems.push(`${name}: an export without the statement is not refused`);
      await page.fill("#kb-x-holder", "Coopérative Lumen");
      await page.check("#kb-x-owns");
      await shot("export", page.locator(".kb-export"));
      const dl = page.waitForEvent("download", { timeout: 15000 });
      await page.click('[data-act="kb-export"]');
      const file = await dl;
      if (!/\.zip$/.test(file.suggestedFilename())) problems.push(`${name}: the download is ${file.suggestedFilename()}`);
    } catch (e) {
      problems.push(`${name}: ${e.message.split("\n")[0]}`);
      await shot("failure").catch(() => {});
    }
    await ctx.close();
  }
  await browser.close();
  if (problems.length) {
    console.log(problems.join("\n"));
    process.exit(1);
  }
  console.log("knowledge: all checks passed");
})();
