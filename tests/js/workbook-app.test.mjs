// The workbook's patch log reaches the server every turn (app.js runTurn): without it a second turn works on the
// original file, and version 3 silently becomes version 2 (lost once in a merge, 03/12/2026, caught by the e2e).
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
const { selectionOf } = await import("../../birds/web/static/core.js");
const K = await import("../../birds/web/static/workbook-core.js");
const { __test: { Viewer } } = await import("../../birds/web/static/workbook.js");

test("Shift extends the grid selection to line, page and sheet edges, but Shift+Tab moves one cell", () => {
  const v = new Viewer({}, "fr");
  v.sheet = { rows: 80, cols: 12 };
  v.grid = { clientHeight: v.rowH * 12 };
  v.selected = () => {}; // the keyboard handler and selection are real, only painting is skipped
  for (const [key, modifiers, r, c] of [
    ["Home", {}, 5, 1], ["End", {}, 5, 12], ["PageDown", {}, 15, 4], ["PageUp", {}, 1, 4],
    ["Home", { ctrlKey: true }, 1, 1], ["End", { metaKey: true }, 80, 12], ["ArrowLeft", {}, 5, 3],
    ["Tab", {}, 5, 3], ["Tab", { shiftKey: false }, 5, 5], ["End", { shiftKey: false }, 5, 12],
  ]) {
    v.select({ r: 5, c: 4 });
    let handled = false;
    v.key({ target: v.grid, key, shiftKey: true, ...modifiers, preventDefault() { handled = true; } });
    const extend = modifiers.shiftKey !== false && key !== "Tab";
    assert.ok(handled, key);
    assert.deepEqual(v.cur, { r, c }, key);
    assert.deepEqual(v.sel, { r0: extend ? 5 : r, c0: extend ? 4 : c, r1: r, c1: c }, key);
  }
});

const APP = readFileSync(new URL("../../birds/web/static/app.js", import.meta.url), "utf8");

test("runTurn sends each workbook attachment's patch log", () => {
  assert.match(APP, /\.workbookDocs\(conv, docs, lastUser\)/);
  assert.match(APP, /attachments: docs\.map\(\(\{ name, content, encoding, ocr, wb \}\)/);
  assert.match(APP, /\.\.\.\(wb\?\.patches\?\.length \? \{ patches: wb\.patches \} : \{\}\)/);
});

test("a changed patch log is saved with the conversation, « Tableur » opens the file picker", () => {
  assert.match(APP, /addEventListener\("bird:saveconv", \(\) => saveConv\(\)\)/);
  // …unless the file is already attached: the request is about it (no second picker)
  assert.match(APP, /if \(qa\.byKey\(key\)\?\.pick && !withDoc\(\)\) \$\("file-input"\)\?\.click\(\);/);
});

// « Demander à Bird » in a workbook: the person stays on the sheet, a panel asks there (sheet-assist.js), its turns are
// ordinary turns of the conversation (app.js): the selection reaches the server with the file's log.
const WB = readFileSync(new URL("../../birds/web/static/workbook.js", import.meta.url), "utf8");
const SA = readFileSync(new URL("../../birds/web/static/sheet-assist.js", import.meta.url), "utf8");

test("the selection of a panel question reaches the server with its file", () => {
  assert.match(APP, /\.\.\.selectionOf\(lastUser, name\),/);
  const user = { scope: { kind: "workbook", name: "v.xlsx", sheet: "Ventes", range: "D4:D15" } };
  assert.deepEqual(selectionOf(user, "v.xlsx"), { selection: { sheet: "Ventes", range: "D4:D15" } });
  assert.deepEqual(selectionOf(user, "autre.xlsx"), {}); // another file of the conversation: nothing
  assert.deepEqual(selectionOf({ scope: { ...user.scope, range: "=1+1" } }, "v.xlsx"), {});
  assert.deepEqual(selectionOf({ scope: { ...user.scope, range: undefined } }, "v.xlsx"), {}); // the whole workbook
});

// 10/12/2026 — « on dirait que les sélections ne renvoient rien au modèle »: a message typed in the main message box
// while the sheet is open beside the chat carries what is selected there, and Ctrl + click sends every range.
test("a message typed in the message box carries the selection of the sheet open beside the chat", () => {
  assert.match(APP, /new CustomEvent\("bird:selection-request", \{ detail: d \}\)/);
  assert.match(APP, /const sheetSel = scope\?\.range \|\| scope\?\.kind === "photo" \? null : openSheetSelection\(conv, scope\);/);
  assert.match(APP, /\.\.\.\(sheetSel \? \{ sel: sheetSel \} : \{\}\),/);
  // only for a file of this conversation
  assert.match(APP, /\(conv\.attachments \|\| \[\]\)\.some\(\(a\) => a\.name === sc\.name && !a\.lost\)/);
  assert.match(APP, /state\.conv !== conv \|\| !sc \|\| \(!d\.workbookSource &&/);
  assert.match(WB, /document\.addEventListener\("bird:selection-request", \(e\) => \{\n\s+const scope = K\.openSelection\(viewer, /);
  const sel = { kind: "workbook", name: "v.xlsx", sheet: "Ventes", range: "E4:E5", ranges: ["E12:E13", "E4:E5", "x"] };
  assert.deepEqual(selectionOf({ sel }, "v.xlsx"), { selection: { sheet: "Ventes", range: "E4:E5", ranges: ["E12:E13", "E4:E5"], soft: true } });
  // the panel's own scope wins over the sheet's selection
  assert.deepEqual(selectionOf({ scope: { kind: "photo", name: "cover.jpg" }, sel }, "v.xlsx"), {});
  assert.deepEqual(selectionOf({ scope: { ...sel, range: "A1", ranges: undefined }, sel }, "v.xlsx"), { selection: { sheet: "Ventes", range: "A1" } });
  const many = Array.from({ length: 14 }, (_, i) => `A${i + 1}`);
  assert.equal(selectionOf({ sel: { ...sel, ranges: many } }, "v.xlsx").selection.ranges.length, 10);
});

test("what the open sheet answers: the person's selection, every range of a Ctrl + click, never the opening cell", () => {
  const v = (over = {}) => ({ mode: "split", sheet: { name: "Ventes" }, att: { name: "v.xlsx" }, previewing: false, picks: 2,
    sel: { r0: 4, c0: 5, r1: 7, c1: 5 }, extra: [], ranges() { return [...this.extra, this.sel]; }, ...over }); // prettier-ignore
  assert.deepEqual(K.openSelection(v()), { kind: "workbook", name: "v.xlsx", sheet: "Ventes", range: "E4:E7" });
  assert.deepEqual(K.openSelection(v({ extra: [{ r0: 12, c0: 5, r1: 13, c1: 5 }] })),
    { kind: "workbook", name: "v.xlsx", sheet: "Ventes", range: "E4:E7", ranges: ["E12:E13", "E4:E7"] }); // prettier-ignore
  const cell = { r0: 1, c0: 1, r1: 1, c1: 1 };
  assert.equal(K.openSelection(v({ sel: cell, picks: 1 })), null); // the cell the sheet opened on
  assert.deepEqual(K.openSelection(v({ sel: cell, picks: 3 }))?.range, "A1"); // a cell the person clicked
  assert.equal(K.openSelection(v({ mode: "full" })), null); // full screen: only the workbook's own panel asks
  assert.equal(K.openSelection(v({ mode: "full" }), { any: true }).range, "E4:E7");
  assert.equal(K.openSelection(v({ previewing: true })), null);
  assert.equal(K.openSelection(null), null);
  // the panel sends every range too, the active one last
  assert.match(SA, /this\.v\.extra\?\.length \? this\.v\.ranges\(\)\.map\(\(x\) => K\.rangeName\("", x\)\)/);
  assert.match(APP, /\.\.\.\(ranges\.length > 1 \? \{ ranges \} : \{\}\) \}; \/\/ prettier-ignore/);
});

test("a figure of the selection is drawn from the card, in the chat and in the panel", () => {
  assert.match(WB, /if \(card\.calc\) parts\.push\(calcSection\(card, lang\)\);/);
  assert.match(SA, /if \(card\.calc\) parts\.push\(this\.calcNode\(card\)\);/);
  for (const lang of ["fr", "en"]) assert.ok(K.L(lang).calcCite && K.L(lang).calcCount, lang);
});

test("the panel asks through app.js, validated, and hears each turn's news once per frame", () => {
  assert.match(APP, /document\.addEventListener\("bird:send-scoped"/);
  // the scope is checked before it is sent: a sheet name, an A1 range, a short question
  assert.match(APP, /\/\^\[A-Z\]\{1,3\}\\d\{1,7\}\(:\[A-Z\]\{1,3\}\\d\{1,7\}\)\?\$\/\.test\(sc\.range\)/);
  assert.match(APP, /if \(state\.busy\) return void \(d\.status = "busy"\);/);
  assert.match(APP, /new CustomEvent\("bird:turn", \{ detail: \{ turn, conv: state\.conv \} \}\)/);
  assert.match(APP, /requestAnimationFrame\(\(\) => \{\n\s+newsing\.delete\(turn\);/);
  assert.match(APP, /document\.addEventListener\("bird:stop", \(\) => stop\(\)\)/);
  assert.match(SA, /new CustomEvent\("bird:send-scoped"/);
});

test("« Demander à Bird » opens the panel, the workbook stays open", () => {
  assert.doesNotMatch(WB, /askBird\(\)|composerInsert/);
  assert.match(WB, /"aria-controls": "wb-assist"/);
  assert.match(WB, /onclick: \(\) => this\.togglePanel\(\) \}, icon\("spark"\)/);
  // Escape closes the panel only, never the workbook
  assert.match(SA, /e\.stopPropagation\(\); \/\/ the panel closes, never the workbook/);
});

test("a panel question never cuts a message being edited, nor takes the files waiting in the message box", () => {
  assert.match(APP, /if \(state\.editing\) return void \(d\.status = "editing"\);/);
  assert.match(APP, /const edited = !!state\.editing && !scope;/);
  assert.match(APP, /const newDocs = scope \? \[\] : conv\.attachments\.filter/);
  assert.match(APP, /return void \(d\.status = "quota"\)/);
  assert.match(APP, /return void \(d\.status = "lost"\)/);
});

test("the panel: next steps for the workbook, a retry on its first range, a quiet log, undo read from the log", () => {
  assert.match(SA, /this\.send\(n\.ask \|\| n\.label, \{ scoped: false \}\)/);
  assert.match(SA, /this\.send\(asked, \{ scope: u\.scope \}\)/);
  assert.match(SA, /role: "log", "aria-live": "off"/);
  assert.match(SA, /old\.replaceChildren\(\.\.\.el\.childNodes\)/); // the streaming article is renewed in place
  assert.match(SA, /K\.patchState\(this\.v\.att, p\.id, card\.version\)/);
  assert.match(SA, /\{ redo: true \}/);
  assert.match(WB, /undone: !!att && K\.patchState\(att, p\.id, card\.version\) === "undone"/);
  // a preview gone stale is run again; an edit ends a preview first; the banner never stays over the real cells
  assert.match(SA, /this\.previewRes\.version === K\.logOf\(this\.v\.att\)\.length \+ 2/);
  assert.match(WB, /if \(this\.previewing\) await this\.endPreview\(\);/);
  assert.match(WB, /this\.banner\.hidden = true; \/\/ the real state again/);
});

// the split view merged with the panel (04/12/2026): the panel lives in both of the viewer's places, its keys on the
// viewer's root, one reload per version, a panel question never takes the quotes waiting in the message box
test("the Bird panel works beside the chat and full screen, its keys on the viewer's root", () => {
  assert.doesNotMatch(WB, /this\.dialog\b/);
  assert.doesNotMatch(SA, /this\.v\.dialog/);
  assert.match(WB, /rootKey\(e\) \{\n\s+const k = e\.key\.toLowerCase\(\);/);
  assert.match(WB, /root\.classList\.toggle\("has-assist", !!this\.assistOpen\);/);
  assert.match(WB, /r\.classList\.toggle\("is-wbsheet", !!this\.assistOpen && !wide\);/);
  // the panel's own turns: the panel adopts them, the grid is not reloaded a second time by the chat's card
  assert.match(WB, /if \(turn && v\.assistOpen && v\.assist\?\.live\.has\(turn\.id\)\) return;/);
  assert.match(WB, /refreshViewer\(card\.name, card\.patch\.diff\?\.changed, turn, actOf\(card, att\)\)/);
  // one reload at a time, whoever asked: the newest wins (Bird's steps replayed after it: bird-cursor.test.mjs)
  assert.match(WB, /async reload\(\{ changed = null, at = null, chartSheet = null, focus = true, say = false, act = null \} = \{\}\)/);
  assert.match(WB, /if \(my !== this\.reloads \|\| !this\.root\) return;/);
});

test("a panel question leaves the quotes and files of the message box for the next typed message", () => {
  assert.match(APP, /const quotes = scope \? \[\] : \(conv\.quotes \|\| \[\]\)\.slice\(\);/);
  assert.match(APP, /if \(!scope\) conv\.quotes = \[\];/);
  assert.match(APP, /if \(!scope\) \{\n\s+pending\.images = \[\];\n\s+input\(\)\.value = "";\n\s+setDraft\(conv, ""\);\n\s+renderQuotes\(\);/);
});

// docs/measures/multiturn-docs-2026-12-11.md: a version the agent delivered (edit_office_file) is what the grid shows
test("the grid follows the delivered file, allows editing and protects detached versions", () => {
  assert.match(WB, /const newer = K\.newestDelivered\(state\.conv\?\.turns, name\);/); // openViewer
  assert.match(WB, /document\.addEventListener\("bird:turn", \(e\) => \{\n\s+const v = viewer;/);
  assert.match(WB, /export async function openDelivered\(file/);
  assert.match(WB, /K\.setOpenWorkbook\(v\.owner, v\.att\)/);
  assert.match(WB, /K\.workbookRecord\(file, got\.version, family\)/);
  assert.match(WB, /if \(!this\.locked\) return false/);
  assert.match(WB, /this\.locked \? \[\] : \[versionSel, this\.undoBtn\]/);
  // Every edit path refuses a detached file.
  for (const fn of ["commit", "redo", "undo"]) assert.match(WB, new RegExp(`async ${fn}\\([^)]*\\) \\{\\n(?:.*\\n){0,2}\\s+if \\(this\\.readOnly\\(\\)\\) return`));
  assert.match(WB, /if \(!n \|\| n === this\.version \|\| this\.readOnly\(\)\) return;/);
  assert.match(WB, /h\("p", \{ class: "wb-delivered", role: "note" \}/);
});
