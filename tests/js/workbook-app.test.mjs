// The workbook's patch log reaches the server every turn (app.js runTurn): without it a second turn works on the
// original file, and version 3 silently becomes version 2 (lost once in a merge, 03/12/2026, caught by the e2e).
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const APP = readFileSync(new URL("../../birds/web/static/app.js", import.meta.url), "utf8");

test("runTurn sends each workbook attachment's patch log", () => {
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
  assert.match(APP, /lastUser\?\.scope\?\.name === name && lastUser\.scope\.range/);
  assert.match(APP, /\{ selection: \{ sheet: lastUser\.scope\.sheet, range: lastUser\.scope\.range \} \}/);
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
  assert.match(WB, /refreshViewer\(card\.name, card\.patch\.diff\?\.changed, turn\)/);
  // one reload at a time, whoever asked: the newest wins
  assert.match(WB, /async reload\(\{ changed = null, at = null, chartSheet = null, focus = true, say = false \} = \{\}\)/);
  assert.match(WB, /if \(my !== this\.reloads \|\| !this\.root\) return;/);
});

test("a panel question leaves the quotes and files of the message box for the next typed message", () => {
  assert.match(APP, /const quotes = scope \? \[\] : \(conv\.quotes \|\| \[\]\)\.slice\(\);/);
  assert.match(APP, /if \(!scope\) conv\.quotes = \[\];/);
  assert.match(APP, /if \(!scope\) \{\n\s+pending\.images = \[\];\n\s+input\(\)\.value = "";\n\s+setDraft\(conv, ""\);\n\s+renderQuotes\(\);/);
});
