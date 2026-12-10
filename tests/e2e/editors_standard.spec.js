// The editors' standard affordances (docs/measures/editors-standard-2026-12-10.md), on a fixed document served in
// place of the first /api/chat answer (the checks are exact), then:
//   - the title renamed in place (click, F2): a version « Renommé », the chat card follows;
//   - a paragraph edited, Ctrl+S: « Enregistré · v3 », never the browser's « save page »;
//   - « Afficher les modifications »: the words added underlined (<ins>), « Revenir à la v2 », « Masquer »;
//   - « Plan » brings a section to the top; « ? » shows the shortcuts (Échap closes, the focus comes back);
//   - « Télécharger » → Markdown and web page: the files are written here (no request), the page has no script and
//     a CSP that forbids any fetch;
//   - words selected → « Demander à Bird »: the next message carries the section (target) and the words (quote);
//   - tooltips name their shortcut (« Rechercher et remplacer (Ctrl+F) »).
// 1280 and 360 px, light and dark, French and English; no third-party request, no script error, no horizontal scroll.
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9611 &
//   BIRD_URL=http://127.0.0.1:9611/ SHOTS=/tmp/shots node tests/e2e/editors_standard.spec.js [desktop|phone] [light|dark] [fr|en]
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium, devices } = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9611/";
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
      parts: [{ t: "text", text: "L'école Jules Ferry, construite en 1962, accueille 240 élèves. Le budget initial est de 100 000 euros." }],
    },
    { id: "b2", title: "Objectifs", parts: [{ t: "list", ordered: false, items: ["Réduire de 40 % la consommation", "Améliorer le confort d'été"] }] },
    {
      id: "b3",
      title: "Budget",
      parts: [
        { t: "text", text: "Le budget se répartit en trois postes." },
        { t: "table", rows: [["Poste", "Montant"], ["Isolation des combles", "60 000 euros"], ["Fenêtres", "30 000 euros"]] },
      ],
    },
    { id: "b4", title: "Calendrier", parts: [{ t: "text", text: "Diagnostic en mars, chantier en juillet, réception en septembre." }] },
  ],
};
const sse = (events) => events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join("");
const CREATE = sse([
  { type: "user", content: "Rédige une note de cadrage" },
  { type: "canvas", phase: "final", aid: "a0e1d2c3b4a5f", base: null, kind: "doc", label: "Création", open: true, doc: DOC },
  { type: "answer", content: "Le document « Rénovation énergétique de l'école Jules Ferry » est prêt dans le canevas.", canvas: { aid: "a0e1d2c3b4a5f", version: 1 } },
  { type: "final" },
  { type: "done" },
]);

function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}

async function run(name, options, scheme, lang) {
  console.log(`${name} ${scheme} ${lang}`);
  const phone = name === "phone";
  const en = lang === "en";
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ ...options, deviceScaleFactor: 1, locale: en ? "en-GB" : "fr-FR", colorScheme: scheme, acceptDownloads: true });
  const page = await ctx.newPage();
  const errors = [];
  const external = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && !/status of 4\d\d/.test(m.text()) && errors.push(m.text()));
  page.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith(URL) && !/^(blob|data|about):/.test(u)) external.push(u);
  });
  page.on("dialog", (d) => {
    errors.push(`unexpected dialog: ${d.message()}`);
    d.dismiss().catch(() => {});
  });
  await page.addInitScript((l) => {
    try {
      if (!sessionStorage.getItem("es")) {
        localStorage.clear();
        localStorage.setItem("bird.prefs", JSON.stringify({ lang: l, welcomed: true }));
      }
      sessionStorage.setItem("es", "1");
    } catch {}
  }, lang);
  let sent = null;
  let calls = 0;
  await page.route("**/api/chat", (r) => {
    calls += 1;
    if (calls > 1) sent = JSON.parse(r.request().postData() || "{}");
    r.fulfill({ status: 200, contentType: "text/event-stream", body: calls > 1 ? sse([{ type: "done" }]) : CREATE });
  });
  const tag = `${name}-${scheme}-${lang}`;
  const shot = async (what) => {
    await page.waitForTimeout(300);
    await page.screenshot({ path: path.join(SHOTS, `${what}-${tag}.png`) });
  };
  const sheet = async () => {
    // a phone keeps the header's tools behind ⋯ (a sheet at the bottom)
    const more = page.locator('#canvas [data-k="more"]');
    if ((await more.isVisible()) && (await more.getAttribute("aria-expanded")) !== "true") await more.click();
  };
  const versions = () => page.locator("#canvas .cv-versions .cv-ver").count();

  await page.goto(URL);
  await page.fill("#composer-input", "Rédige une note de cadrage");
  await page.keyboard.press("Control+Enter");
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 30000 });
  if (await page.locator("#canvas").isHidden()) await page.locator('.cv-card [data-act^="cv-open-"]').last().click();
  await page.waitForSelector("#canvas:not([hidden]) .cv-doc", { timeout: 20000 });
  await page.waitForTimeout(600);
  await shot("doc-open");

  // 1. the title, renamed in place
  const rename = page.locator('#canvas [data-k="rename"]');
  check(await rename.isVisible(), "the title is a control (rename in place)");
  if (!phone) check(/F2/.test((await rename.getAttribute("title")) || ""), "its tooltip names F2");
  await rename.click();
  const input = page.locator("#canvas .cv-title-input");
  check(await input.isVisible(), "a click turns the title into a field");
  await input.press("End");
  await input.type(" 2027");
  await shot("doc-rename");
  await input.press("Enter");
  await page.waitForTimeout(300);
  const title = (await page.locator("#cv-title").innerText()).trim();
  check(title.endsWith("2027"), `the new name is shown (« ${title} »)`);
  await page.waitForFunction(() => /2027/.test(document.querySelector(".cv-card:last-of-type")?.innerText || [...document.querySelectorAll(".cv-card")].pop()?.innerText || ""), null, { timeout: 4000 }).catch(() => {});
  const card = await page.locator(".cv-card").last().innerText();
  check(card.includes("2027"), `the chat card follows the new name (« ${card.replace(/\s+/g, " ").slice(-120)} »)`);
  // Escape gives the old name back
  await page.locator('#canvas [data-k="rename"]').click();
  await page.locator("#canvas .cv-title-input").fill("Autre chose");
  await page.locator("#canvas .cv-title-input").press("Escape");
  check((await page.locator("#cv-title").innerText()).trim() === title, "Échap keeps the name it had");
  check(await page.locator("#canvas").isVisible(), "…and leaves the panel open");

  // 2. a paragraph edited, then Ctrl+S
  const para = page.locator('#canvas .cv-doc [data-part="b1:0"]');
  await para.scrollIntoViewIfNeeded();
  await para.click();
  await page.keyboard.press("Control+End"); // the end of the paragraph, not of its first line
  await page.keyboard.type(" Les travaux commencent en juillet.");
  await page.keyboard.press("Control+s");
  await page.waitForTimeout(500);
  const saved = await page.locator("#toasts").innerText();
  check(en ? /Saved · v3/.test(saved) : /Enregistré · v3/.test(saved), `Ctrl+S keeps the typing as v3 and says so (« ${saved.replace(/\s+/g, " ").slice(0, 60)} »)`);

  // 3. the comparison: the words added, underlined
  if (phone) {
    await sheet();
    await page.locator('#canvas [data-k="versions"]').click();
    await page.locator('#canvas [data-k="ver-compare"]').click();
  } else {
    const cmp = page.locator('#canvas [data-k="compare"]');
    check(/Ctrl\+Alt\+(Maj|Shift)\+H/.test((await cmp.getAttribute("title")) || ""), "« Modifications » names its shortcut");
    await cmp.click();
  }
  await page.waitForSelector("#canvas .cv-compare", { timeout: 5000 });
  const ins = await page.locator("#canvas .cv-compare ins").allInnerTexts();
  check(ins.some((x) => /travaux commencent en juillet/.test(x)), `the words added are marked as added (${JSON.stringify(ins).slice(0, 80)})`);
  check((await page.locator("#canvas .cv-compare del").count()) === 0, "nothing marked removed (nothing was)");
  check(/v3/.test(await page.locator("#canvas .cv-cmp-head").innerText()), "the bar names the version compared");
  await shot("doc-compare");
  await page.locator('#canvas [data-k="compare-off"]').click();
  check((await page.locator("#canvas .cv-compare").count()) === 0, "« Masquer » gives the pages back");
  // the keyboard: Ctrl+Alt+Shift+H toggles it, the version menu offers it too
  if (!phone) {
    await page.locator("#cv-title").focus();
    await page.keyboard.press("Control+Alt+Shift+H");
    check((await page.locator("#canvas .cv-compare").count()) === 1, "Ctrl+Alt+Maj+H shows the changes");
    await page.keyboard.press("Control+Alt+Shift+H");
    check((await page.locator("#canvas .cv-compare").count()) === 0, "…and hides them");
  }

  // 4. « Plan » (desktop: the status row; a phone has no room for it and scrolls)
  if (!phone) {
    await page.locator('#canvas [data-k="outline"]').click();
    const rows = await page.locator("#canvas .cv-outline .cv-outline-item").allInnerTexts();
    check(rows.length === 4 && /Budget/.test(rows[2]), `the outline lists the 4 sections (${rows.map((x) => x.replace(/\s+/g, " ")).join(" | ")})`);
    await shot("doc-outline");
    await page.locator('#canvas [data-k="toc-b3"]').click();
    await page.waitForTimeout(700);
    const top = await page.evaluate(() => {
      const body = document.querySelector("#canvas .cv-body").getBoundingClientRect();
      const head = document.querySelector('#canvas .cv-sec-head[data-bid="b3"]').getBoundingClientRect();
      // at the top, or as high as the pages can scroll (a short document ends before)
      const pane = document.querySelector("#canvas .cv-body");
      const end = pane.scrollTop + pane.clientHeight >= pane.scrollHeight - 2;
      return { top: Math.round(head.top - body.top), end, inside: head.bottom <= body.bottom };
    });
    check(top.top >= 0 && top.inside && (top.top < 140 || top.end), `« Budget » brought into view, to the top when the pages allow (${JSON.stringify(top)})`);
    check(await page.evaluate(() => !!document.activeElement?.closest('.cv-sec-head[data-bid="b3"]')), "the focus follows to « Budget »");

    // 5. « ? »: the shortcuts
    await page.locator('#canvas [data-k="keys"]').focus();
    await page.keyboard.press("?");
    check(await page.locator(".cv-keys[role=dialog]").isVisible(), "« ? » opens the shortcuts");
    const keys = await page.locator(".cv-keys").innerText();
    check(/Ctrl\+S/.test(keys) && /Ctrl\+F/.test(keys) && /Ctrl\+P/.test(keys), "the sheet lists Ctrl+S, Ctrl+F, Ctrl+P");
    check((await page.locator("#shortcuts-dialog[open], dialog[open]").count()) === 0, "the chat's own sheet stays closed");
    await shot("doc-keys");
    await page.keyboard.press("Escape");
    check((await page.locator(".cv-keys").count()) === 0, "Échap closes it");
    check(await page.evaluate(() => document.activeElement?.dataset?.k === "keys"), "the focus is back on « ? »");
    check(await page.locator("#canvas").isVisible(), "…and the panel stays open");
    const find = page.locator('#canvas [data-k="find"]');
    check(/\(Ctrl\+F\)$/.test((await find.getAttribute("title")) || ""), "the find tooltip names Ctrl+F");
  }

  // 6. downloads written here: Markdown and a web page
  if (phone) await sheet();
  // a phone shows the formats in place in its tools sheet; a laptop opens the menu
  if (!(await page.locator('#canvas [data-k="dl-md"]').isVisible())) await page.locator('#canvas [data-k="download"]').click();
  check(await page.locator('#canvas [data-k="dl-md"]').isVisible(), "« Markdown (.md) » in the download menu");
  await shot("doc-download");
  const before = external.length;
  const [md] = await Promise.all([page.waitForEvent("download"), page.locator('#canvas [data-k="dl-md"]').click()]);
  const mdText = fs.readFileSync(await md.path(), "utf8");
  check(md.suggestedFilename().endsWith(".md") && mdText.startsWith("# Rénovation") && mdText.includes("## Budget"), `the .md file (${md.suggestedFilename()})`);
  if (phone) await sheet();
  if (!(await page.locator('#canvas [data-k="dl-html"]').isVisible())) await page.locator('#canvas [data-k="download"]').click();
  const [html] = await Promise.all([page.waitForEvent("download"), page.locator('#canvas [data-k="dl-html"]').click()]);
  const page2 = fs.readFileSync(await html.path(), "utf8");
  check(html.suggestedFilename().endsWith(".html"), `the .html file (${html.suggestedFilename()})`);
  check(/<h1>Rénovation[^<]*2027<\/h1>/.test(page2) && /<th scope="col">Poste<\/th>/.test(page2), "its title and its table");
  check(!/<script/i.test(page2) && /default-src 'none'/.test(page2), "no script, a CSP that forbids any fetch");
  check(external.length === before, "written in this browser: no request");
  // the menu (or the phone sheet) put away, the panel kept
  await page.evaluate(() => document.querySelector('#canvas .cv-head.is-more [data-k="more"]')?.click());
  await page.mouse.click(5, 5).catch(() => {});
  if (await page.locator("#canvas").isHidden()) await page.locator('.cv-card [data-act^="cv-open-"]').last().click();

  // 7. words selected → « Demander à Bird »
  const target = page.locator('#canvas .cv-doc [data-part="b4:0"]');
  await target.scrollIntoViewIfNeeded();
  if (phone) {
    // a touch selection: the words picked the way a long press picks them
    await target.evaluate((el) => {
      const node = el.querySelector("p")?.firstChild || el.firstChild;
      const r = document.createRange();
      r.setStart(node, 0);
      r.setEnd(node, "Diagnostic en mars".length);
      getSelection().removeAllRanges();
      getSelection().addRange(r);
    });
  } else {
    const bx = await target.boundingBox();
    await page.mouse.move(bx.x + 2, bx.y + 10);
    await page.mouse.down();
    await page.mouse.move(bx.x + 140, bx.y + 10, { steps: 8 });
    await page.mouse.up();
  }
  await page.waitForTimeout(400);
  const bar = page.locator(".cv-selbar:not([hidden])");
  check(await bar.isVisible(), "the selection shows the bar over the words");
  check(!(await target.evaluate((el) => !!el.querySelector("[contenteditable]") || el.isContentEditable)), "a drag selects, it never starts the editing");
  const picked = (await page.evaluate(() => String(getSelection()))).trim();
  await shot("doc-selection");
  await page.locator('.cv-selbar [data-k="sel-ask"]').click();
  await page.locator("#cv-selbar-input").fill(en ? "Make it more precise" : "Précise les dates");
  await shot("doc-selection-ask");
  await page.locator("#cv-selbar-input").press("Enter");
  await page.waitForTimeout(900);
  check(sent?.canvas?.target === "b4" && sent?.canvas?.quote === picked.replace(/\s+/g, " "), `the message carries the section and the words (${sent?.canvas?.target}, « ${sent?.canvas?.quote} »)`);

  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check(overflow <= 0, "no horizontal scroll");
  check(errors.length === 0, `no page error${errors.length ? `: ${errors.join(" | ")}` : ""}`);
  check(external.length === 0, `no third-party request${external.length ? `: ${external.join(" ")}` : ""}`);
  await browser.close();
}

(async () => {
  const which = process.argv[2] || "desktop";
  const scheme = process.argv[3] || "light";
  const lang = process.argv[4] || "fr";
  const opts =
    which === "phone" ? { ...devices["Pixel 5"], viewport: { width: 360, height: 780 } } : { viewport: { width: 1280, height: 860 } };
  await run(which, opts, scheme, lang);
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
