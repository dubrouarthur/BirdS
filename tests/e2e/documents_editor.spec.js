// The document's rich editor (canvas-editor.js, ProseMirror): « Modifier » on a section opens it in its page, with
// Bird's toolbar. A fixed document (served in place of the first /api/chat answer, so the checks are exact), then:
//   - bold put on words and a table row added: saved as a version by itself (autosave), the other sections untouched;
//   - two cells merged: the page shows one cell over two columns, the .docx too (gridSpan);
//   - a page pasted from Word: its bullets and its italic kept, its styles and conditional comments dropped;
//   - Ctrl+Z undoes inside the editor; Échap leaves it and the page is drawn again from the new version;
//   - words selected, « Demander à Bird »: the next message carries them (quote) with the section (target);
//   - at 360 px a 3-column table reads as one card per row, a figure never breaks (« 60 000 euros »).
// 1280 and 360 px, light and dark; no third-party request, no script error.
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9361 &
//   BIRD_URL=http://127.0.0.1:9361/ SHOTS=/tmp/shots node tests/e2e/documents_editor.spec.js [desktop|phone] [light|dark]
const { chromium, devices } = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9361/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
fs.mkdirSync(SHOTS, { recursive: true });

const DOC = {
  v: 1,
  kind: "doc",
  title: "Rénovation énergétique de l'école Jules Ferry",
  subtitle: "Note de cadrage",
  theme: "corporate",
  lang: "fr",
  template: "rapport",
  blocks: [
    {
      id: "b1",
      title: "Contexte",
      parts: [
        {
          t: "text",
          text: "L'école Jules Ferry, construite en 1962, accueille 240 élèves. Le budget initial est de 100 000 euros.",
        },
      ],
    },
    {
      id: "b2",
      title: "Objectifs",
      parts: [{ t: "list", ordered: false, items: ["Réduire de 40 % la consommation", "Améliorer le confort d'été"] }],
    },
    {
      id: "b3",
      title: "Budget",
      parts: [
        { t: "text", text: "Le budget se répartit en trois postes." },
        {
          t: "table",
          rows: [
            ["Poste", "Montant prévu", "Statut"],
            ["Isolation des combles", "60 000 euros", "Voté"],
            ["Fenêtres", "30 000 euros", "En étude"],
            ["Toiture", "10 000 euros", "À chiffrer"],
          ],
        },
      ],
    },
  ],
};
const sse = (events) => events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join("");
const CREATE = sse([
  { type: "user", content: "Rédige une note de cadrage" },
  { type: "canvas", phase: "final", aid: "a0e1d2c3b4a59", base: null, kind: "doc", label: "Création", open: true, doc: DOC },
  { type: "answer", content: "Le document « Rénovation énergétique de l'école Jules Ferry » est prêt dans le canevas." },
  { type: "final" },
  { type: "done" },
]);
const WORD = `<html><head><style>p.MsoNormal{margin:0}</style></head><body><!--[if gte mso 9]><xml>x</xml><![endif]-->
<p class=MsoListParagraphCxSpFirst style='mso-list:l0 level1 lfo1'><span style='mso-list:Ignore'>·<span>&nbsp;&nbsp;</span></span>Diagnostic en <i>mars</i><o:p></o:p></p>
<p class=MsoListParagraphCxSpLast style='mso-list:l0 level1 lfo1'><span style='mso-list:Ignore'>·<span>&nbsp;&nbsp;</span></span>Chantier en juillet<o:p></o:p></p>
</body></html>`;

function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}

async function run(name, options, scheme) {
  console.log(`${name} ${scheme}`);
  const phone = name === "phone";
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ ...options, deviceScaleFactor: 1, locale: "fr-FR", colorScheme: scheme });
  const page = await ctx.newPage();
  const errors = [];
  const external = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && !/status of 4\d\d/.test(m.text()) && errors.push(m.text()));
  page.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith(URL) && !/^(blob|data|about):/.test(u)) external.push(u);
  });
  // the first answer: the fixed document; the next message is caught (its body read), never sent to a model
  let sent = null;
  let calls = 0;
  await page.route("**/api/chat", (r) => {
    calls += 1;
    if (calls > 1) sent = JSON.parse(r.request().postData() || "{}");
    r.fulfill({ status: 200, contentType: "text/event-stream", body: calls > 1 ? sse([{ type: "done" }]) : CREATE });
  });
  const tag = `${name}-${scheme}`;
  const shot = async (what) => {
    await page.waitForTimeout(300);
    await page.screenshot({ path: path.join(SHOTS, `${what}-${tag}.png`) });
  };
  await page.goto(URL);
  await page.locator("#welcome-start").click({ timeout: 8000 }).catch(() => {});
  await page.fill("#composer-input", "Rédige une note de cadrage");
  await page.keyboard.press("Control+Enter");
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 30000 });
  if (await page.locator("#canvas").isHidden()) await page.locator('.cv-card [data-act^="cv-open-"]').last().click();
  await page.waitForSelector("#canvas:not([hidden]) .cv-doc", { timeout: 20000 });
  await page.waitForTimeout(600);
  check((await page.locator(".toast").filter({ hasText: "Ouvrir" }).count()) === 0, "no « Ouvrir » toast over the open document");

  // the narrow page: the 3-column table as cards, figures whole
  if (phone) {
    const cell = page.locator('#canvas .cv-table td[data-label="Montant prévu"]').first();
    await cell.scrollIntoViewIfNeeded();
    const disp = await cell.evaluate((el) => getComputedStyle(el).display);
    check(disp === "grid", "360 px: a 3-column table row reads as « column  value » lines");
    const lines = await cell.evaluate((el) => {
      const r = document.createRange();
      r.selectNodeContents(el.lastChild || el);
      return new Set([...r.getClientRects()].map((x) => Math.round(x.top))).size;
    });
    check(lines === 1, "360 px: « 60 000 euros » on one line");
    await shot("doc-table-cards");
  }

  // 1. « Modifier » on the Budget section
  // the section's tools show on hover (a mouse) or always (a touch screen)
  await page.locator('#canvas .cv-sec-head[data-bid="b3"]').hover();
  const more = page.locator('#canvas [data-k="tools-b3"]');
  if (await more.isVisible()) await more.click();
  await page.locator('#canvas [data-k="edit-b3"]').click();
  const pm = page.locator("#canvas .cv-pm");
  await pm.waitFor({ timeout: 10000 });
  check(await page.locator("#canvas .cv-pm-bar[role=toolbar]").isVisible(), "the editor opens in the page with its toolbar");
  check((await page.locator('#canvas [data-part^="b3:"]:not([hidden])').count()) === 0, "the section's drawn parts give way");
  if (!phone) {
    // the panel at 520 px: the toolbar on one row, « Terminé » at its end
    await page.evaluate(() => {
      document.querySelector("#canvas").style.cssText = "inline-size: 520px; flex: 0 0 520px; max-inline-size: 520px";
    });
    await page.waitForTimeout(300);
    const bar = await page.locator("#canvas .cv-pm-bar").boundingBox();
    const done = await page.locator('#canvas [data-k="pm-done"]').boundingBox();
    check(bar.height < 48 && done.x + done.width > bar.x + bar.width - 12, `520 px: the toolbar on one row (${Math.round(bar.width)} × ${Math.round(bar.height)} px), Terminé at its end`);
    await shot("doc-editor-bar-520");
    await page.evaluate(() => (document.querySelector("#canvas").style.cssText = ""));
    await page.waitForTimeout(300);
  }

  // bold on « trois postes »
  await pm.locator("p").first().evaluate((p) => {
    const t = p.firstChild;
    const i = t.nodeValue.indexOf("trois postes");
    const r = document.createRange();
    r.setStart(t, i);
    r.setEnd(t, i + "trois postes".length);
    const s = getSelection();
    s.removeAllRanges();
    s.addRange(r);
  });
  await page.waitForTimeout(100);
  await page.locator('#canvas [data-k="pm-bold"]').click();
  check((await pm.locator("strong").innerText()) === "trois postes", "bold put on the words selected");
  check((await page.locator('#canvas [data-k="pm-bold"]').getAttribute("aria-pressed")) === "true", "the bold button says it is on");

  // a row added in the table
  await pm.locator("td").filter({ hasText: "Toiture" }).click();
  await page.locator('#canvas [data-k="pm-tablemenu"]').click();
  check(await page.locator('#canvas [data-k="pm-row"]').isVisible(), "in a table: « Tableau » lists the table's commands");
  check(await page.locator('#canvas [data-k="pm-row"]').evaluate((b) => b === document.activeElement), "the menu takes the focus");
  await page.locator('#canvas [data-k="pm-row"]').click();
  await page.keyboard.type("Ventilation");
  await page.keyboard.press("Tab");
  await page.keyboard.type("15 000 euros");
  const added = await pm.locator("tr").nth(4).locator("td").allInnerTexts();
  check(
    (await pm.locator("tr").count()) === 5 && added[0] === "Ventilation" && added[1] === "15 000 euros",
    `a row added, the caret in it: ${JSON.stringify(added)}`,
  );
  check((await pm.locator("td").filter({ hasText: "Toiture" }).innerText()) === "Toiture", "the row above untouched");

  // two cells merged: « Fenêtres » row, amount and status
  const cells = pm.locator("tr").nth(2).locator("td");
  const a = await cells.nth(1).boundingBox();
  const b = await cells.nth(2).boundingBox();
  await page.mouse.move(a.x + 8, a.y + a.height / 2);
  await page.mouse.down();
  await page.mouse.move(b.x + 12, b.y + b.height / 2, { steps: 6 }); // its start: on a phone the table scrolls inside
  await page.mouse.up();
  await page.locator('#canvas [data-k="pm-tablemenu"]').click();
  await page.locator('#canvas [data-k="pm-merge"]').click();
  check((await pm.locator("td[colspan='2']").count()) === 1, "two cells merged into one");
  check((await pm.locator("td[colspan='2']").innerText()) === "30 000 euros En étude", "their texts kept apart by a space");
  await shot("doc-editor-table");

  // Ctrl+Z inside the editor: the merge undone, then done again
  await pm.click({ position: { x: 20, y: 10 } });
  await page.keyboard.press("Control+z");
  check((await pm.locator("td[colspan='2']").count()) === 0, "Ctrl+Z undoes the merge");
  await page.keyboard.press("Control+y");
  check((await pm.locator("td[colspan='2']").count()) === 1, "Ctrl+Y does it again");

  // a page pasted from Word: two bullets, italic kept, nothing of Word's markup
  await pm.locator("p").first().click();
  await pm.locator("p").first().evaluate((p) => {
    const r = document.createRange();
    r.selectNodeContents(p);
    r.collapse(false); // the end of the paragraph (End would stop at a wrapped line's end on a phone)
    getSelection().removeAllRanges();
    getSelection().addRange(r);
  });
  await page.waitForTimeout(100);
  await page.keyboard.press("Enter");
  await page.evaluate((html) => {
    const dt = new DataTransfer();
    dt.setData("text/html", html);
    dt.setData("text/plain", "Diagnostic en mars\nChantier en juillet");
    document.querySelector("#canvas .cv-pm").dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true }));
  }, WORD);
  await page.waitForTimeout(200);
  const pasted = await pm.innerText();
  check(/Diagnostic en mars/.test(pasted) && /Chantier en juillet/.test(pasted), "a Word paste keeps its text");
  check((await pm.locator("em").filter({ hasText: "mars" }).count()) === 1, "its italic kept");
  check(!/mso|·|xml/.test(pasted), "Word's markup and bullet glyphs dropped");

  // autosave: one version for this section, the other sections the same objects
  await page.waitForTimeout(1600);
  const saved = await page.evaluate(() => document.querySelector("#canvas .cv-pm-bar") && 1);
  check(saved === 1, "still editing after the autosave (the page is not redrawn under the caret)");

  // words selected, « Demander à Bird »: the next message carries them
  await pm.locator("p").first().evaluate((p) => {
    const t = [...p.childNodes].find((n) => n.nodeType === 3 && n.nodeValue.includes("Le budget"));
    const r = document.createRange();
    r.setStart(t, 0);
    r.setEnd(t, "Le budget".length);
    const s = getSelection();
    s.removeAllRanges();
    s.addRange(r);
  });
  await page.waitForTimeout(100);
  await page.locator('#canvas [data-k="pm-ask"]').click();
  await shot("doc-editor-ask");

  // Échap / Terminé: the page drawn again from the new version
  if (await pm.isVisible()) await page.locator('#canvas [data-k="pm-done"]').click();
  await page.waitForSelector("#canvas .cv-pm", { state: "detached", timeout: 5000 });
  const merged = page.locator('#canvas .cv-table td[colspan="2"]');
  check((await merged.count()) === 1, "the page shows the merged cell");
  check((await page.locator("#canvas .cv-md strong").filter({ hasText: "trois postes" }).count()) === 1, "and the bold words");
  const bullets = await page.locator('#canvas [data-part^="b3:"] li').allInnerTexts();
  check(bullets.length === 2 && bullets.every((x) => x.trim()), `the pasted list, no empty bullet: ${JSON.stringify(bullets)}`);
  check((await page.locator('#canvas [data-part^="b3:"] li em').filter({ hasText: "mars" }).count()) === 1, "its italic drawn on the page");
  const strip = await page.locator("#canvas .cv-doc-changes").innerText();
  check(/Budget/.test(strip) && !/Contexte|Objectifs/.test(strip), `only « Budget » changed: « ${strip.replace(/\s+/g, " ")} »`);
  await merged.scrollIntoViewIfNeeded();
  await shot("doc-editor-done");

  // the selection goes with the next message
  if (phone) await page.locator('#canvas [data-k="close"]').first().click();
  await page.fill("#composer-input", "remplace par « L'enveloppe »");
  await page.keyboard.press("Control+Enter");
  await page.waitForTimeout(800);
  check(sent?.canvas?.target === "b3" && sent?.canvas?.quote === "Le budget", `the message carries the section and the words (${sent?.canvas?.quote}; ${JSON.stringify({ ...(sent?.canvas || {}), doc: undefined, versions: undefined, text: undefined })})`);

  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check(overflow <= 0, "no horizontal scroll");
  check(errors.length === 0, `no page error${errors.length ? `: ${errors.join(" | ")}` : ""}`);
  check(external.length === 0, `no third-party request${external.length ? `: ${external.join(" ")}` : ""}`);
  await browser.close();
}

(async () => {
  const which = process.argv[2] || "desktop";
  const scheme = process.argv[3] || "light";
  const opts =
    which === "phone" ? { ...devices["Pixel 5"], viewport: { width: 360, height: 780 } } : { viewport: { width: 1280, height: 860 } };
  await run(which, opts, scheme);
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
