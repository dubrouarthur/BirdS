// The conversation pass of 02/12/2026 (docs/measures/conversation-pass-2026-12-02.md), on the demo server:
//   BIRD_RATE_LIMIT=0 BIRD_IMG_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9771 &
//   BIRD_URL=http://127.0.0.1:9771/ SHOTS=/tmp/shots node tests/e2e/conversation_pass2.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// At 360 px (touch) and 1440 px, light and dark: « / » and « ? » typed in a canvas inline edit stay there; a title the
// user typed survives an edit of the first question; files dropped on the conversation are attached (the tab stays);
// a table's Copier / CSV / Excel bar; Regenerate under every answer; ↑ in the empty box edits the last question;
// Enter writes a new line on a phone; a draft stays with its conversation (and goes with « Effacer les conversations »);
// a file dropped on the canvas joins the message; the shortcuts dialog lists the new keys.
const { chromium } = require("playwright");
const { settingsSection } = require("./nav-ui"); // Réglages is in sections: a phone lists them first
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9771/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
fs.mkdirSync(OUT, { recursive: true });
const CONFIGS = [
  { name: "m360-light", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
  { name: "d1440-light", viewport: { width: 1440, height: 900 }, colorScheme: "light" },
  { name: "d1440-dark", viewport: { width: 1440, height: 900 }, colorScheme: "dark" },
];

let failures = 0;

async function idle(page) {
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
  await page.waitForTimeout(300);
}

async function send(page, text) {
  const before = await page.locator(".turn-user").count();
  await page.fill("#composer-input", text);
  await page.click("#btn-send");
  await page.waitForFunction((n) => document.querySelectorAll(".turn-user").length > n, before, { timeout: 10000 });
  await idle(page);
}

async function newChat(page) {
  await page.evaluate(() => document.querySelectorAll("dialog[open]").forEach((d) => d.close()));
  const narrow = await page.evaluate(() => innerWidth < 900);
  if (narrow && (await page.evaluate(() => document.body.classList.contains("side-open"))))
    await page.click("#btn-side-close").catch(() => {});
  await page.click(narrow ? "#btn-new-top" : "#btn-new").catch(() => {});
  await page.waitForTimeout(250);
}

async function run(cfg) {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ ...cfg, locale: "fr-FR", permissions: ["clipboard-read", "clipboard-write"] });
  const page = await ctx.newPage();
  // a returning visitor: the first-visit welcome (a modal) opens once the late modules are in, after the
  // dialog[open] sweep below could close it; this spec is about the conversation, not the welcome
  await page.addInitScript(() => {
    try {
      const prefs = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
      if (!prefs.welcomed) localStorage.setItem("bird.prefs", JSON.stringify({ ...prefs, welcomed: true }));
    } catch {}
  });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && /Content Security Policy|Refused/.test(m.text()) && errors.push(m.text()));
  page.on("request", (r) => !r.url().startsWith(URL.replace(/\/$/, "")) && !r.url().startsWith("data:") && !r.url().startsWith("blob:") && errors.push(`third party: ${r.url()}`));
  const fail = (msg) => {
    failures++;
    console.log(`  FAIL [${cfg.name}] ${msg}`);
  };
  const ok = (msg) => console.log(`  ok   [${cfg.name}] ${msg}`);
  const shot = (n) => page.screenshot({ path: path.join(OUT, `cp2-${cfg.name}-${n}.png`) });
  const phone = cfg.viewport.width < 900;
  await page.goto(URL);
  await page.waitForSelector("#composer-input");
  await page.evaluate(() => document.querySelectorAll("dialog[open]").forEach((d) => d.close()));

  // 1. a table: the copy / CSV / Excel bar
  await newChat(page);
  await send(page, "ordre du jour"); // the scripted minutes, with their table of actions
  const bar = page.locator(".turn-bird .tbl-head").last();
  if (!(await bar.count())) fail("no bar over the table");
  else {
    const labels = await bar.locator("button").allInnerTexts();
    // « Tableur », « Copier », then CSV and Excel under one « Télécharger ▾ » (C7)
    const names = labels.map((x) => x.trim().split("\n")[0]).join("|");
    if (!/^(?:Tableur|Ouvrir[^|]*)\|Copier\|Télécharger\|CSV[^|]*\|Excel[^|]*$/.test(names)) fail(`table bar buttons: ${names}`);
    const copyBtn = bar.locator("button", { hasText: "Copier" }).first();
    const size = await copyBtn.boundingBox();
    if (phone && size.height < 44) fail(`table button ${size.height}px high on a phone`);
    await bar.scrollIntoViewIfNeeded();
    await shot("table-bar");
    await copyBtn.click();
    await page.waitForTimeout(300);
    const clip = await page.evaluate(() => navigator.clipboard.readText().catch(() => ""));
    if (!/^Action\tResponsable\tÉchéance\nPrévenir le client/.test(clip)) fail(`table copy: ${JSON.stringify(clip.slice(0, 80))}`);
    else ok("table copied as tab-separated columns");
    await bar.locator("button", { hasText: "Télécharger" }).first().click();
    const [dl] = await Promise.all([page.waitForEvent("download", { timeout: 5000 }), bar.locator("button", { hasText: "CSV" }).first().click()]);
    const csv = fs.readFileSync(await dl.path(), "utf8");
    if (!/\.csv$/.test(dl.suggestedFilename()) || !csv.includes("Action;Responsable;Échéance")) fail(`csv ${dl.suggestedFilename()}`);
    else ok(`CSV downloaded (${dl.suggestedFilename()})`);
  }

  // 2. Regenerate under every answer, ↑ in the empty box edits the last question
  await send(page, "Quelle est la capitale de l'Australie ?");
  const regen = await page.locator('.turn-bird [data-act="regenerate"]').count();
  if (regen !== 2) fail(`regenerate buttons: ${regen} (want 2)`);
  else ok("regenerate under both answers");
  await page.locator('.turn-bird [data-act="regenerate"]').first().click(); // « Réessayer »: one click (the chevron beside it opens the other intents)
  await idle(page);
  if (await page.locator(".turn-user").count() !== 1) fail("regenerating the first answer did not branch from there");
  else if (!(await page.locator(".cx-pager").count())) fail("no version pager after regenerating answer 1");
  else ok("regenerate answer 1: a new version from there, the pager keeps the other");
  await page.focus("#composer-input");
  await page.keyboard.press("ArrowUp");
  await page.waitForTimeout(250);
  if (!(await page.locator(".cx-edit-input").count())) fail("↑ in the empty box did not open the edit");
  else ok("↑ opens the last question in place");
  await shot("arrowup-edit");
  await page.keyboard.press("Escape");

  // 3. a title the user typed survives an edit of the first question
  await newChat(page);
  await send(page, "Cite trois fleuves de France.");
  if (phone) await page.click("#btn-menu");
  await page.waitForTimeout(250);
  await page.evaluate(() => document.querySelector(".conv.is-current .conv-more").click()); // the ⋯ menu
  await page.locator('[data-conv-act="rename"]').click();
  await page.fill(".rename", "Mes fleuves");
  await page.keyboard.press("Enter");
  await page.waitForTimeout(250);
  if (phone) await page.click("#btn-side-close").catch(() => {});
  await page.locator('.turn-user [data-act="edit"]').first().click({ force: true });
  await page.fill(".cx-edit-input", "Cite quatre fleuves de France.");
  await page.locator('[data-act="edit-send"]').click();
  await idle(page);
  await page.waitForTimeout(600);
  const title = await page.evaluate(() => JSON.parse(localStorage.getItem("bird.convs") || "[]")[0]?.title);
  if (title !== "Mes fleuves") fail(`title after editing the first question: ${title}`);
  else ok("the title the user typed is kept");

  // 4. Enter on a phone writes a new line; on a laptop it sends
  await newChat(page);
  await page.fill("#composer-input", "Ligne 1");
  await page.press("#composer-input", "Enter");
  await page.keyboard.type("Ligne 2");
  await page.waitForTimeout(200);
  const value = await page.inputValue("#composer-input");
  const sent = await page.locator(".turn-user").count();
  if (phone && (sent || value !== "Ligne 1\nLigne 2")) fail(`phone Enter: sent=${sent} value=${JSON.stringify(value)}`);
  else if (!phone && !sent) fail("laptop Enter did not send");
  else ok(phone ? "Enter is a new line on a phone" : "Enter sends on a laptop");
  if (phone) {
    const hint = await page.getAttribute("#composer-input", "enterkeyhint");
    if (hint !== "enter") fail(`enterkeyhint ${hint}`);
    await shot("multiline");
  }
  if (!phone) await idle(page);

  // 5. a draft stays with its conversation
  await newChat(page);
  await send(page, "Bonjour");
  await page.fill("#composer-input", "brouillon important non envoyé");
  await page.waitForTimeout(500);
  await newChat(page);
  const fresh = await page.inputValue("#composer-input");
  if (fresh) fail(`a new chat starts with ${JSON.stringify(fresh)}`);
  if (phone) await page.click("#btn-menu");
  await page.locator(".conv-open", { hasText: "Bonjour" }).first().click();
  await page.waitForTimeout(300);
  const back = await page.inputValue("#composer-input");
  if (back !== "brouillon important non envoyé") fail(`draft back: ${JSON.stringify(back)}`);
  else if (!fresh) ok("the draft stays with its conversation, a new chat starts empty");
  await page.fill("#composer-input", "");
  await page.waitForTimeout(500);

  // 6. files dropped on the conversation (not the composer): attached, the tab stays on Bird
  await newChat(page);
  const dropped = await page.evaluate(async () => {
    const dt = new DataTransfer();
    dt.items.add(new File(["Budget validé : 48 500 euros.\n"], "notes.txt", { type: "text/plain" }));
    const target = document.querySelector("#scroll") || document.body;
    target.dispatchEvent(new DragEvent("dragenter", { bubbles: true, cancelable: true, dataTransfer: dt }));
    const over = new DragEvent("dragover", { bubbles: true, cancelable: true, dataTransfer: dt });
    target.dispatchEvent(over);
    const layer = document.body.classList.contains("is-page-drop");
    const drop = new DragEvent("drop", { bubbles: true, cancelable: true, dataTransfer: dt });
    target.dispatchEvent(drop);
    return { over: over.defaultPrevented, drop: drop.defaultPrevented, layer };
  });
  await page.waitForTimeout(500);
  if (!dropped.over || !dropped.drop) fail(`page drop not prevented: ${JSON.stringify(dropped)}`);
  else if (!dropped.layer) fail("no drop layer over the window");
  else if (!(await page.locator(".att-tray .att-card").count())) fail("the dropped file is not attached");
  else ok("a file dropped on the conversation is attached; the browser never opens it");
  // the layer itself, for the screenshot
  await page.evaluate(() => {
    const dt = new DataTransfer();
    dt.items.add(new File(["x"], "x.txt", { type: "text/plain" }));
    document.querySelector("#scroll").dispatchEvent(new DragEvent("dragenter", { bubbles: true, cancelable: true, dataTransfer: dt }));
  });
  await page.waitForTimeout(200);
  await shot("drop-layer");
  await page.evaluate(() => {
    const dt = new DataTransfer();
    dt.items.add(new File(["x"], "x.txt", { type: "text/plain" }));
    document.querySelector("#scroll").dispatchEvent(new DragEvent("dragleave", { bubbles: true, cancelable: true, dataTransfer: dt }));
  });
  if (await page.evaluate(() => document.body.classList.contains("is-page-drop"))) fail("the drop layer stayed");
  await page.evaluate(() => document.querySelectorAll('.att-tray [data-act="remove"], .att-tray .att-remove').forEach((b) => b.click()));

  // 7. « / » and « ? » typed in a canvas inline edit stay there (laptop: a phone edits through « Demander à Bird »)
  if (!phone) {
    await newChat(page);
    await send(page, "Rédige un document Word : note de cadrage pour le projet CRM de l'équipe commerciale");
    const t = page.locator('#canvas [data-path="title"]').first();
    if (!(await t.count())) fail("no document title in the canvas");
    else {
      // the history is a button and its list since the canvas UX pass (canvas-ui.js), no longer a <select>
      const versions = () => page.locator("#canvas .cv-versions .cv-ver").count();
      const v0 = await versions();
      await t.click();
      await page.keyboard.press("End");
      await page.keyboard.type(" 2024/2025 ?");
      await page.keyboard.press("Control+b");
      await page.keyboard.press("Control+k");
      await page.waitForTimeout(200);
      const state = await page.evaluate(() => ({
        focus: document.activeElement?.dataset?.path || document.activeElement?.id,
        text: document.activeElement?.textContent || "",
        composer: document.getElementById("composer-input").value,
        dialog: !!document.querySelector("dialog[open]"),
      }));
      if (state.focus !== "title" || !state.text.endsWith(" 2024/2025 ?") || state.composer || state.dialog)
        fail(`inline edit lost its keys: ${JSON.stringify(state)}`);
      else ok("« / », « ? », Ctrl+B and Ctrl+K stay in the inline edit");
      await shot("inline-edit");
      await page.keyboard.press("Enter");
      await page.waitForTimeout(300);
      const v1 = await versions();
      const saved = await t.innerText();
      if (v1 !== v0 + 1 || !saved.endsWith("2024/2025 ?")) fail(`saved « ${saved} », versions ${v0} → ${v1}`);
      else ok("the whole edit is one new version");
    }
    // a file dropped on the canvas (it takes none of its own) joins the message, as the layer over it says
    const onCanvas = await page.evaluate(() => {
      const target = document.querySelector("#canvas .cv-doc, #canvas") || null;
      if (!target) return null;
      const dt = new DataTransfer();
      dt.items.add(new File(["Annexe : calendrier.\n"], "annexe.txt", { type: "text/plain" }));
      target.dispatchEvent(new DragEvent("dragenter", { bubbles: true, cancelable: true, dataTransfer: dt }));
      const over = new DragEvent("dragover", { bubbles: true, cancelable: true, dataTransfer: dt });
      target.dispatchEvent(over);
      const drop = new DragEvent("drop", { bubbles: true, cancelable: true, dataTransfer: dt });
      target.dispatchEvent(drop);
      return { over: over.defaultPrevented, drop: drop.defaultPrevented };
    });
    await page.waitForTimeout(500);
    const onTray = await page.locator(".att-tray .att-card", { hasText: "annexe" }).count();
    if (!onCanvas) fail("no canvas to drop on");
    else if (!onCanvas.over || !onCanvas.drop || !onTray)
      fail(`a file dropped on the canvas is lost: ${JSON.stringify({ ...onCanvas, onTray })}`);
    else ok("a file dropped on the canvas is attached to the message");
    await page.evaluate(() => document.querySelectorAll('.att-tray [data-act="remove"], .att-tray .att-remove').forEach((b) => b.click()));
  }

  // 8. the shortcuts dialog
  if (!phone) {
    await page.locator('#canvas [data-k="close"]').click().catch(() => {});
    await page.click("body", { position: { x: 5, y: 450 } }).catch(() => {});
    await page.evaluate(() => document.activeElement?.blur());
    await page.keyboard.press("?");
    await page.waitForSelector("#shortcuts[open]");
    const rows = await page.locator("#shortcuts dd").allInnerTexts();
    for (const want of ["Modifier la dernière question", "Copier la dernière réponse", "Rechercher dans les conversations"])
      if (!rows.some((r) => r.startsWith(want))) fail(`shortcuts: no « ${want} »`);
    await shot("shortcuts");
    await page.keyboard.press("Escape");
    await page.keyboard.press("Control+Shift+F");
    await page.waitForTimeout(250);
    if ((await page.evaluate(() => document.activeElement?.id)) !== "conv-search") fail("Ctrl+Shift+F did not reach the search");
    else ok("Ctrl+Shift+F searches the conversations");
  }

  // 9. « Effacer les conversations » also takes what was typed and not sent (a draft is the user's words too)
  await page.evaluate(() => document.querySelectorAll("dialog[open]").forEach((d) => d.close()));
  await newChat(page);
  await send(page, "Bonsoir");
  await page.fill("#composer-input", "texte privé jamais envoyé");
  await page.waitForTimeout(500);
  await newChat(page);
  const draftKeys = () => page.evaluate(() => Object.keys(localStorage).filter((k) => k.startsWith("bird.draft.")).length);
  const before = await draftKeys();
  // « Effacer toutes les conversations » lives in Réglages › Données (UX audit 03/12/2026)
  await page.evaluate(() => document.querySelector("#nav-settings")?.click());
  await settingsSection(page, '[data-act="clear-all"]');
  await page.click('[data-act="clear-all"]');
  await page.click('[data-act="confirm-ok"]');
  await page.waitForTimeout(400);
  const after = await draftKeys();
  const composer = await page.inputValue("#composer-input");
  if (!before) fail("no draft was kept before « Effacer »");
  else if (after || composer) fail(`drafts left after « Effacer les conversations »: ${after} key(s), composer ${JSON.stringify(composer)}`);
  else ok("« Effacer les conversations » also clears the drafts");

  const wide = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1);
  if (wide) fail("horizontal scroll");
  for (const e of errors) fail(e);
  await browser.close();
}

(async () => {
  for (const cfg of CONFIGS) {
    if (ONLY && !cfg.name.includes(ONLY)) continue;
    console.log(cfg.name);
    await run(cfg);
  }
  console.log(failures ? `${failures} failure(s)` : "all good");
  process.exit(failures ? 1 : 0);
})();
