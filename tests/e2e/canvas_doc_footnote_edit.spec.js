// Footnote calls while a document's text is edited in place (owner bug 04/12/2026: « quand on veut éditer le texte
// les ¹ en exposant ne reviennent pas »: a bullet clicked then left showed « Paul[^1] » for good). On the demo server
// (no model): the demo « note de cadrage » gets bullets with calls (« Budget validé[^1] »…), then:
//   - a bullet being edited shows its call as the page's superscript (one atom, its note as name and tooltip), never
//     « [^1] »; left unchanged (a blur, Échap) the superscript is still there;
//   - typed text is saved with the call where it was (« …mars[^1] — … (avant avril) ») and shown as a superscript;
//   - Backspace removes the call whole, Ctrl+Z brings it back; deleted and saved: no superscript, the text kept;
//   - a copy keeps « [^1] », a paste keeps the calls to this document's notes and drops the others;
//   - a paragraph (rendered Markdown) edited then left: its Markdown and superscript come back;
//   - v1 in the history keeps its superscripts; the .docx keeps the call (« ¹ ») and its note.
// 1280 and 360 px, light and dark; no third-party request, no script error.
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9361 &
//   BIRD_URL=http://127.0.0.1:9361/ SHOTS=/tmp/shots node tests/e2e/canvas_doc_footnote_edit.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const { execFileSync } = require("child_process");
const fs = require("fs");
const path = require("path");
const { openReady, pickVersion } = require("./canvas-ui.js");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9361/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");

// a .docx's paragraphs as text, its superscript runs as « ^n » (python's zipfile: nothing to install)
const DOCX_TEXT = `
import json, re, sys, zipfile
xml = zipfile.ZipFile(sys.argv[1]).read("word/document.xml").decode()
out = []
for p in re.findall(r"<w:p[ >].*?</w:p>", xml, re.S):
    text = ""
    for r in re.findall(r"<w:r[ >].*?</w:r>", p, re.S):
        t = "".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", r))
        text += ("^" + t) if 'w:val="superscript"' in r else t
    out.append(text)
print(json.dumps(out))
`;

function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}

async function idle(page) {
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
}

/** The document as the conversation stores it (the version shown). */
const stored = (page) =>
  page.evaluate(() => {
    const id = JSON.parse(localStorage.getItem("bird.convs"))[0].id;
    const conv = JSON.parse(localStorage.getItem(`bird.conv.${id}`));
    const a = Object.values(conv.canvas.list)[0];
    return { doc: a.versions[a.cur].doc, count: a.versions.length };
  });

const field = (page, p) => page.locator(`#canvas [data-path="${p}"]`);

/** Leaves the field being edited the way a person does: a click elsewhere on the page. */
async function clickAway(page) {
  await page.locator("#canvas .cv-kicker").first().click();
  await page.waitForTimeout(250);
}

async function editAt(page, p) {
  const el = field(page, p);
  await el.scrollIntoViewIfNeeded();
  await el.click();
  await page.waitForTimeout(120);
  check(await el.evaluate((e) => e.isContentEditable), `${p} is being edited`);
  return el;
}

/** The superscripts of a field: [text, contenteditable, title]. */
const sups = (el) =>
  el.evaluate((e) =>
    [...e.querySelectorAll("sup.cv-fn")].map((s) => [s.textContent, s.getAttribute("contenteditable"), s.title || ""]),
  );

async function run(name, options, scheme) {
  console.log(`${name} (${scheme})`);
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ ...options, locale: "fr-FR", colorScheme: scheme, acceptDownloads: true });
  await ctx.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true })));
  const page = await ctx.newPage();
  const errors = [];
  const external = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith(URL) && !/^(blob|data|about):/.test(u)) external.push(u);
  });
  const tag = `${name}-${scheme}`;
  const phone = name === "phone";
  await page.goto(URL, { waitUntil: "domcontentloaded" });
  await page.fill("#composer-input", "Rédige un document Word : note de cadrage pour le projet CRM de l'équipe commerciale");
  await page.keyboard.press("Control+Enter");
  await idle(page);
  await page.waitForFunction(() => {
    const id = JSON.parse(localStorage.getItem("bird.convs") || "[]")[0]?.id;
    return !!id && !!JSON.parse(localStorage.getItem(`bird.conv.${id}`) || "{}").canvas;
  });
  await page.waitForTimeout(1500); // the conversation's last save (its title, its modules) is behind us
  // the fixture: the owner's bullets, each with a call to the document's note
  await page.evaluate(() => {
    const id = JSON.parse(localStorage.getItem("bird.convs"))[0].id;
    const conv = JSON.parse(localStorage.getItem(`bird.conv.${id}`));
    const a = Object.values(conv.canvas.list)[0];
    const doc = a.versions[a.cur].doc;
    doc.blocks[1].parts[0].items = ["Budget validé[^1]", "Pilote lancé en mars[^1]", "Paul gère le planning[^1]"];
    doc.blocks[4].title = "Actions";
    doc.blocks[4].parts[0].items = ["Lancer le pilote en mars[^1] — responsable à préciser", "Gérer le planning — Paul[^1]"];
    localStorage.setItem(`bird.conv.${id}`, JSON.stringify(conv));
  });
  await page.reload({ waitUntil: "domcontentloaded" });
  await page.waitForTimeout(600);
  if (!(await page.locator("#canvas:not([hidden]) .cv-doc").count())) {
    if ((await openReady(page)) === "none") await page.locator(".cv-card-open").last().click();
  }
  await page.waitForSelector("#canvas:not([hidden]) .cv-doc .cv-a4", { state: "attached", timeout: 15000 });
  await page.waitForTimeout(500);

  const A0 = "b5:p0:i0";
  const A1 = "b5:p0:i1";
  check((await sups(field(page, A0))).length === 1, "a bullet's call is a superscript on the page");

  // 1. clicked, left unchanged: the superscript comes back (the owner's « Paul[^1] »)
  let el = await editAt(page, A1);
  let s = await sups(el);
  check(s.length === 1 && s[0][0] === "1" && s[0][1] === "false", "while editing, the call is the superscript, not editable");
  check(/^Note 1\s*:\s*Exemple de source/.test(s[0][2]), `the superscript names its note (${s[0][2]})`);
  check(!(await el.innerText()).includes("[^"), "no « [^1] » while editing");
  await page.screenshot({ path: path.join(SHOTS, `fn-edit-editing-${tag}.png`) });
  await clickAway(page);
  check((await sups(field(page, A1))).length === 1 && !(await field(page, A1).innerText()).includes("[^"),
    "left unchanged (a blur): the superscript is back, no « [^1] »");
  el = await editAt(page, A1);
  await page.keyboard.press("Escape");
  await page.waitForTimeout(150);
  check((await sups(field(page, A1))).length === 1 && !(await field(page, A1).innerText()).includes("[^"),
    "Échap: the superscript is back");
  const v0 = (await stored(page)).count;

  // 2. text typed after the call: saved with the call where it was, drawn as a superscript
  el = await editAt(page, A0);
  await page.keyboard.press("End");
  await page.keyboard.type(" (avant avril)");
  await page.keyboard.press("Enter");
  await page.waitForTimeout(350);
  let doc = (await stored(page)).doc;
  check(doc.blocks[4].parts[0].items[0] === "Lancer le pilote en mars[^1] — responsable à préciser (avant avril)",
    `stored Markdown keeps « [^1] » in place (${doc.blocks[4].parts[0].items[0]})`);
  check((await sups(field(page, A0))).length === 1 && !(await field(page, A0).innerText()).includes("[^"),
    "after the edit: the superscript, not « [^1] »");
  check((await stored(page)).count === v0 + 1, "the edit is a new version");
  await field(page, A0).scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(SHOTS, `fn-edit-after-${tag}.png`) });

  // 3. Backspace removes the call whole; Ctrl+Z brings it back; removed and saved, the text stays
  el = await editAt(page, A1);
  await page.keyboard.press("End");
  await page.keyboard.press("Backspace");
  check((await sups(el)).length === 0 && (await el.innerText()).trim() === "Gérer le planning — Paul",
    "Backspace removes the call whole, the text untouched");
  await page.keyboard.press("Control+z");
  await page.waitForTimeout(100);
  check((await sups(el)).length === 1 && (await el.innerText()).includes("Paul"), "Ctrl+Z brings the call back");
  await page.keyboard.press("End");
  await page.keyboard.press("Backspace");
  await page.keyboard.press("Enter");
  await page.waitForTimeout(350);
  doc = (await stored(page)).doc;
  check(doc.blocks[4].parts[0].items[1] === "Gérer le planning — Paul", `the call deleted and saved (${doc.blocks[4].parts[0].items[1]})`);
  check((await sups(field(page, A1))).length === 0, "no superscript left on it");
  check((await page.locator("#canvas .cv-notes li").count()) === 1, "the note stays listed (other bullets call it)");

  // 4. a copy keeps « [^1] »; a paste keeps this document's calls and drops the others
  el = await editAt(page, "b2:p0:i0");
  const copied = await el.evaluate((e) => {
    const sel = getSelection();
    sel.removeAllRanges();
    const r = document.createRange();
    r.selectNodeContents(e);
    sel.addRange(r);
    const dt = new DataTransfer();
    e.dispatchEvent(new ClipboardEvent("copy", { clipboardData: dt, bubbles: true, cancelable: true }));
    return dt.getData("text/plain");
  });
  check(copied === "Budget validé[^1]", `a copy keeps the call (${copied})`);
  await page.keyboard.press("Escape");
  el = await editAt(page, A1);
  await page.keyboard.press("End");
  await el.evaluate((e) => {
    const dt = new DataTransfer();
    dt.setData("text/plain", " ; budget[^1] voté[^9]");
    e.dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true }));
  });
  await page.keyboard.press("Enter");
  await page.waitForTimeout(350);
  doc = (await stored(page)).doc;
  check(doc.blocks[4].parts[0].items[1] === "Gérer le planning — Paul ; budget[^1] voté",
    `a paste keeps [^1], drops the unknown [^9] (${doc.blocks[4].parts[0].items[1]})`);
  check((await sups(field(page, A1))).length === 1, "the pasted call is drawn as a superscript");

  // 5. a paragraph (rendered Markdown): its call is a superscript while edited, Markdown and superscript after
  const P = "b1:p0:text";
  await field(page, P).scrollIntoViewIfNeeded();
  await field(page, P).click();
  await page.waitForTimeout(150);
  const ed = page.locator(`#canvas [data-path="${P}"] .cv-ed[contenteditable]`);
  check((await ed.count()) === 1 && (await sups(ed)).length === 1 && !(await ed.innerText()).includes("[^"),
    "a paragraph being edited: its call is the superscript");
  await page.keyboard.press("Escape");
  await page.waitForTimeout(150);
  const box = field(page, P);
  check(!(await box.getAttribute("class")).includes("is-raw") && (await sups(box)).length === 1,
    "Échap: the rendered paragraph and its superscript come back");

  // 6. v1 in the history keeps its superscripts; the .docx keeps the call and its note
  await pickVersion(page, 0);
  check((await sups(field(page, A0))).length === 1 && !(await field(page, A0).innerText()).includes("(avant avril)"),
    "v1 in the history: the original text with its superscript");
  await pickVersion(page, (await stored(page)).count - 1);
  if (phone) await page.locator('#canvas [data-k="close"]').click();
  const [dl] = await Promise.all([
    page.waitForEvent("download"),
    page.locator(".turn-bird").last().locator('[data-act^="cv-docx-"]').click(),
  ]);
  const file = path.join(SHOTS, `fn-edit-${tag}.docx`);
  await dl.saveAs(file);
  // each paragraph's text, a superscript run written « ^1 » (the call as Word shows it)
  const paras = JSON.parse(execFileSync("python3", ["-I", "-c", DOCX_TEXT, file]).toString());
  check(paras.includes("Lancer le pilote en mars^1 — responsable à préciser (avant avril)"),
    "the .docx: the edited bullet keeps its call, in superscript");
  check(paras.includes("Gérer le planning — Paul ; budget^1 voté"), "the .docx: the pasted call too");
  check(paras.includes("Notes") && paras.join("\n").includes("Exemple de source (contenu scripté du mode démo)."), "the .docx: the note itself");

  check(!(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)), "no horizontal scroll");
  check(errors.length === 0, `no page error (${errors.slice(0, 3).join(" | ")})`);
  check(external.length === 0, `no third-party request (${external.slice(0, 3).join(" ")})`);
  await browser.close();
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  const only = process.env.ONLY || ""; // « phone », « desktop-dark »…
  for (const scheme of ["light", "dark"]) {
    if (!only || `desktop-${scheme}`.includes(only))
      await run("desktop", { viewport: { width: 1280, height: 900 } }, scheme);
    if (!only || `phone-${scheme}`.includes(only))
      await run("phone", { viewport: { width: 360, height: 760 }, isMobile: true, hasTouch: true }, scheme);
  }
  console.log("canvas_doc_footnote_edit: all checks passed");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
