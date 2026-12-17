// Unit tests of the canvas's code mode without a browser (canvas-code.js): the files of a document, the page the
// preview runs, where an error comes from, the per-file change (same numbers as birds/canvas/code.py), the .zip.
import assert from "node:assert/strict";
import { test } from "node:test";

import * as cc from "../../birds/web/static/canvas-code.js";
import { finishCode, onAnswer, onEvent, payload } from "../../birds/web/static/canvas.js";
import { accountCopy } from "../../birds/web/static/sync-data.js";

const page = {
  kind: "code",
  code: {
    lang: "html",
    text: "",
    files: [
      {
        name: "index.html",
        lang: "html",
        text: '<!doctype html>\n<html>\n<head>\n<link rel="stylesheet" href="./style.css">\n</head>\n<body>\n<h1>Hi</h1>\n<script>\nconsole.log(1)\n</script>\n<script src="script.js" defer></script>\n<p>end</p>\n</body>\n</html>',
      },
      { name: "style.css", lang: "css", text: "h1 { color: red }" },
      { name: "script.js", lang: "js", text: 'const s = "</script>";\nnull.x();' },
      { name: "extra.css", lang: "css", text: "p { margin: 0 }" },
    ],
  },
};

function linkedCanvas() {
  const project = { id: "cp_" + "1".repeat(32), head: "a".repeat(40), branch: "main" };
  const a = { aid: "a1", kind: "code", project, versions: [{ n: 1, doc: page }], cur: 0, draft: null };
  const c = { turns: [], canvas: { active: a.aid, list: { a1: a } } };
  const doc = structuredClone(page);
  doc.code.files.splice(1);
  const stream = { type: "canvas", phase: "stream", aid: a.aid, base: 1, project, doc };
  return { a, c, stream };
}

test("a background project is available to the first follow-up after account reload, without opening its card", () => {
  for (const previous of [false, true]) {
    const { c, stream } = linkedCanvas();
    if (!previous) delete c.canvas;
    const turn = { id: "reply", role: "assistant", status: "running" };
    c.turns = [{ role: "user", content: "Fais une application de budget" }, turn];
    payload(c);
    const aid = "budget", project = { ...stream.project, id: "cp_" + "2".repeat(32) };
    onEvent(c, turn, { type: "canvas", phase: "final", aid, project, doc: structuredClone(page), open: true });
    const ref = { aid, version: 1, kind: "code" };
    turn.answer = { content: "Budget", canvas: ref };
    onAnswer(c, turn, ref);
    turn.status = "done";
    const saved = structuredClone(accountCopy(c).conv);
    saved.turns.push({ role: "user", content: "Ajoute un filtre par région" }, { role: "assistant", status: "running" });
    const { canvas } = payload(saved);
    assert.equal(canvas?.aid, aid);
    assert.equal(canvas.open, false);
    assert.deepEqual(canvas.doc, page);
    assert.deepEqual(canvas.project, { id: project.id, head: project.head });
  }
});

test("a late background delivery respects a newer selection, edit, explicit repository or later question", () => {
  for (const reason of ["selection", "edit", "repo", "later", "closed", "draft", "shared", "hidden"]) {
    const { c, a, stream } = linkedCanvas();
    const turn = { id: "reply", role: "assistant", status: "running" };
    c.turns = [{ role: "user" }, turn];
    payload(c);
    if (reason === "selection") {
      c.canvas.list.other = { ...a, aid: "other" };
      c.canvas.active = "other";
    }
    if (reason === "edit") a.cur = a.versions.push({ n: 2, doc: structuredClone(page) }) - 1;
    if (reason === "repo") c.repo = { id: a.project.id };
    if (reason === "later") c.turns.push({ role: "user" });
    if (reason === "shared" || reason === "hidden") turn[reason] = true;
    const project = { ...stream.project, id: "cp_" + "2".repeat(32) };
    onEvent(c, turn, { type: "canvas", phase: reason === "draft" ? "stream" : "final", aid: "budget",
      project, doc: structuredClone(page), open: reason !== "closed" });
    assert.equal(c.canvas.active, reason === "selection" ? "other" : "a1", reason);
  }
});

test("a failed continuation cannot substitute another version or an unrelated project", () => {
  const { c, a } = linkedCanvas();
  const t = { role: "assistant", status: "error", canvasMade: { aid: a.aid, n: 1 } };
  c.turns = [{ role: "user" }, t, { role: "user" }];
  c.canvas.active = null;
  assert.deepEqual(payload(c).canvas.doc, page);
  t.canvasMade.n = 2;
  assert.deepEqual(payload(c), {});
  t.canvasMade.n = 1;
  c.canvas.active = "chosen";
  c.canvas.list.chosen = { ...a, aid: "chosen", project: { id: "cp_" + "b".repeat(32) } };
  assert.equal(payload(c).canvas.aid, "chosen");
});

test("a failed continuation keeps a committed game's context but never publishes a draft", () => {
  for (const failed of ["verified", "stopped", "unbound", "incomplete", "invalid"]) {
    const { c, stream } = linkedCanvas();
    c.canvas.active = null;
    c.canvas.list = {};
    const turn = { id: "t1", role: "assistant", status: failed === "stopped" ? "stopped" : "error",
      error: { code: "factory_notice_required" } };
    c.turns = [{ role: "user", content: "Fais le jeu" }, turn];
    if (failed === "unbound") delete stream.project;
    if (failed === "invalid") stream.project.head = "not-a-commit";
    if (failed !== "incomplete") stream.doc = structuredClone(page);
    onEvent(c, turn, { ...stream, base: null });
    finishCode(c, turn);
    assert.deepEqual(c.canvas.list, {});
    c.turns.push({ role: "user", content: "Montre le chat de derrière" }, { role: "assistant", status: "running" });
    const { canvas } = payload(structuredClone(c));
    if (failed !== "verified") {
      assert.equal(canvas, undefined);
      continue;
    }
    assert.deepEqual(canvas.doc, page);
    assert.equal(canvas.project.head, stream.project.head);
    assert.equal(canvas.open, false);
    assert.equal(canvas.fresh, true);
    for (const key of ["hidden", "shared"]) {
      turn[key] = true;
      assert.deepEqual(payload(c), {});
      delete turn[key];
    }
    c.repo = { id: "cp_" + "b".repeat(32) };
    assert.deepEqual(payload(c), {});
    delete c.repo;
    c.turns.push({ role: "user", content: "Autre sujet" });
    assert.deepEqual(payload(c), {});
  }
});

test("project: an incomplete draft never replaces the saved preview after an answer without a final event", () => {
  const { a, c, stream } = linkedCanvas();
  const turn = {};
  assert.equal(onEvent(c, turn, stream), true);
  assert.equal(a.draftWhole, false);
  onAnswer(c, turn, null);
  assert.equal(turn.canvasLive, null);
  assert.equal(a.draft, null);
  assert.equal(a.versions.length, 1);
  assert.equal(a.versions[0].doc, page);
});

test("code: stopping a stream only clears its own temporary preview, including on an unbound page", () => {
  const { a, c, stream } = linkedCanvas();
  const first = {}, next = {};
  onEvent(c, first, { ...stream, project: null });
  onEvent(c, next, { ...stream, project: null, doc: structuredClone(page) });
  finishCode(c, first);
  assert.ok(a.draft);
  finishCode(c, next);
  assert.equal(a.draft, null);
  assert.equal(next.canvasLive, null);
  assert.equal(a.versions[0].doc, page);
  const other = { ...stream, aid: "a2", base: null };
  onEvent(c, next, stream);
  onEvent(c, next, other);
  assert.equal(a.draft, null);
  assert.ok(c.canvas.list.a2.draft);
  c.canvas.active = "a2";
  finishCode(c, next);
  assert.equal(c.canvas.list.a2, undefined);
  assert.equal(c.canvas.active, null);
  assert.equal(a.versions.length, 1);
});

test("project: an obsolete stream cannot replace newer edits or attach another project's files", () => {
  const { a, c, stream } = linkedCanvas();
  const turn = {};
  assert.equal(onEvent(c, turn, { ...stream, project: { id: "cp_" + "2".repeat(32) } }), false);
  assert.equal(onEvent(c, turn, { ...stream, base: 3 }), false);
  assert.equal(a.draft, null);
  onEvent(c, turn, stream);
  const next = {}, doc = structuredClone(page);
  cc.setFile(doc, "style.css", "h1{color:orange}");
  onEvent(c, next, { ...stream, doc });
  assert.equal(a.draftWhole, true);
  onAnswer(c, turn, null);
  assert.equal(a.draft, doc);
  onEvent(c, next, { ...stream, phase: "final", doc, label: "Orange" });
  assert.equal(onEvent(c, next, { ...stream, base: 2 }), false);
  assert.equal(a.draft, null);
  assert.equal(a.versions.length, 2);
  assert.match(cc.bundle(a.versions[a.cur].doc).html, /h1\{color:orange\}/);
});

test("files of both shapes; the entry; setFile keeps the mirror", () => {
  assert.deepEqual(
    cc.filesOf({ code: { lang: "python", text: "print(1)" } }).map((f) => f.name),
    ["main.py"],
  );
  const files = cc.filesOf(page);
  assert.equal(files[cc.entryIndex(files)].name, "index.html");
  const d = structuredClone(page);
  cc.setFile(d, "style.css", "h1{}");
  cc.setFile(d, "new.js", "1");
  assert.equal(d.code.entry, "index.html");
  assert.equal(d.code.lang, "html");
  assert.ok(d.code.text.startsWith("<!doctype"));
  assert.equal(cc.filesOf(d).find((f) => f.name === "new.js").lang, "js");
  assert.equal(cc.nameLang("a.MJS"), "js");
});

test("bundle: linked files inline, defer at the end, unlinked styles added, sourceURL on every script", () => {
  const b = cc.bundle(page);
  assert.ok(b.previewable);
  assert.ok(!/<link/.test(b.html), "the linked stylesheet is inlined");
  assert.match(b.html, /<style data-file="style.css">h1 \{ color: red \}<\/style>/);
  assert.match(b.html, /<style data-file="extra.css">p \{ margin: 0 \}<\/style><\/head>/);
  assert.ok(!/src="script.js"/.test(b.html));
  // the deferred script runs after the page is parsed: it is placed at the end of body, after <p>end</p>
  assert.ok(b.html.indexOf("null.x()") > b.html.indexOf("<p>end</p>"));
  assert.match(b.html, /<\\\/script>/, "a closing tag in a string cannot end the inlined script");
  assert.match(b.html, /\/\/# sourceURL=script\.js/);
  assert.match(b.html, /\/\/# sourceURL=index\.html@8/, "an inline script names its line in the page");
  assert.deepEqual(b.used.sort(), ["extra.css", "index.html", "script.js", "style.css"]);
  // a file still being written is left out
  const partial = cc.bundle(page, { skip: new Set(["script.js"]), partial: true });
  assert.ok(!partial.html.includes("null.x()"));
  assert.ok(!partial.html.includes("absent"), "a file that may still come is not reported while streaming");
  const lost = cc.bundle({ code: { files: [{ name: "index.html", lang: "html", text: '<link rel="stylesheet" href="theme.css"><script src="app.js"></script>' }] } });
  assert.ok(!/href="theme.css"|src="app.js"/.test(lost.html), "no request for a file nobody wrote");
  assert.match(lost.html, /console\.warn\("fichier absent : theme\.css"\)/);
  assert.match(lost.html, /console\.warn\("fichier absent : app\.js"\)/);
  // an online library is never requested by the frame: named in the console (an error: what uses it breaks)
  const ext = cc.bundle({ code: { files: [{ name: "index.html", lang: "html", text: '<script src="https://cdn.example/x.js"></script>' }] } });
  assert.ok(!/https:\/\/cdn\.example\/x\.js/.test(ext.html));
  assert.match(ext.html, /console\.error\("cdn\.example n'est pas chargé dans l'aperçu/);
  assert.deepEqual(ext.external, [{ name: "cdn.example", host: "cdn.example", kind: "script" }]);
  // a fragment is wrapped; svg, css, js alone are previewable; python is not
  assert.match(cc.bundle({ code: { lang: "html", text: "<p>x</p>" } }).html, /^<!doctype html>/);
  assert.ok(cc.bundle({ code: { lang: "svg", text: "<svg/>" } }).previewable);
  assert.ok(!cc.bundle({ code: { lang: "python", text: "print(1)" } }).previewable);
  // JSON data blocks are not scripts
  const data = cc.bundle({ code: { lang: "html", text: '<script type="application/json">{"a":1}</script>' } });
  assert.ok(!data.html.includes("sourceURL"));
});

test("whereIs: the frame's location turned into file and line", () => {
  assert.deepEqual(cc.whereIs("TypeError: x (script.js, l. 2)"), { text: "TypeError: x", file: "script.js", line: 2 });
  assert.deepEqual(cc.whereIs("Oops (index.html@8, l. 3)"), { text: "Oops", file: "index.html", line: 10 });
  assert.deepEqual(cc.whereIs("plain"), { text: "plain", file: null, line: null });
});

test("diffFiles: added, changed, removed, unchanged left out; same numbers as code.py", () => {
  const a = { code: { files: [
    { name: "index.html", text: "a\nb\nc" },
    { name: "style.css", text: "x" },
    { name: "old.js", text: "1\n2" },
  ] } };
  const b = { code: { files: [
    { name: "index.html", text: "a\nB\nc\nd" },
    { name: "style.css", text: "x" },
    { name: "new.js", text: "z" },
  ] } };
  assert.deepEqual(cc.diffFiles(a, b), [
    { name: "index.html", status: "changed", plus: 2, minus: 1 },
    { name: "new.js", status: "added", plus: 1, minus: 0 },
    { name: "old.js", status: "removed", plus: 0, minus: 2 },
  ]);
});

test("zip: a valid stored archive with UTF-8 names and CRC-32", () => {
  assert.equal(cc.crc32(new TextEncoder().encode("123456789")), 0xcbf43926);
  const files = [
    { name: "index.html", text: "<p>é</p>" },
    { name: "café.js", text: "x" },
  ];
  const z = cc.zip(files, new Date(2026, 10, 28, 10, 30, 0));
  const dv = new DataView(z.buffer);
  const end = z.length - 22;
  assert.equal(dv.getUint32(end, true), 0x06054b50);
  assert.equal(dv.getUint16(end + 10, true), 2);
  let off = dv.getUint32(end + 16, true);
  const dec = new TextDecoder();
  for (const f of files) {
    assert.equal(dv.getUint32(off, true), 0x02014b50);
    const nlen = dv.getUint16(off + 28, true);
    const local = dv.getUint32(off + 42, true);
    assert.equal(dec.decode(z.slice(off + 46, off + 46 + nlen)), f.name);
    const size = dv.getUint32(local + 18, true);
    const lnl = dv.getUint16(local + 26, true);
    const data = z.slice(local + 30 + lnl, local + 30 + lnl + size);
    assert.equal(dec.decode(data), f.text);
    assert.equal(dv.getUint32(local + 14, true), cc.crc32(data));
    off += 46 + nlen;
  }
});

// ------------------------------------------------------------------ what the offline preview cannot run, named

import { readFileSync } from "node:fs";

const live = JSON.parse(
  readFileSync(new URL("../../docs/measures/code-eval-2026-11-28-before.json", import.meta.url), "utf8"),
);
const recorded = (id) => live.find((r) => r.id === id);

test("the live calculator's buttons are named: append() and clear() are the browser's, not the page's", () => {
  // the model's real page, 28/11/2026: « 7 » ran button.append('7') (the digit went into the button, not the
  // display) and « C » ran document.clear(); no error at all, the probe saw « no change »
  const calc = recorded("calculator");
  const b = cc.bundle(calc);
  assert.deepEqual(b.shadowed, [
    { handler: "onclick", name: "append", owner: "element" },
    { handler: "onclick", name: "clear", owner: "document" },
  ]);
  assert.match(b.html, /<head[^>]*><script>console\.error\("onclick=\\"append\(\)\\" appelle l'élément\.append\(\)/);
  // the other recorded pages have no such handler: nothing added
  for (const r of live.filter((x) => x.code && x.id !== "calculator"))
    assert.deepEqual(cc.bundle(r).shadowed, [], r.id);
  // a name the page does not declare itself is the browser's own on purpose
  assert.deepEqual(cc.shadowedHandlers('<button onclick="submit()">', ""), []);
  assert.deepEqual(cc.shadowedHandlers('<form><button onclick="reset()">', "const reset = () => {}"), [
    { handler: "onclick", name: "reset", owner: "form" },
  ]);
});

test("a library from a CDN is never requested: an error for a script, a warning for a style, a list for the note", () => {
  const doc = {
    code: {
      files: [
        {
          name: "index.html",
          lang: "html",
          text:
            '<!doctype html><html><head><link rel="preconnect" href="https://fonts.googleapis.com">' +
            '<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">' +
            '<script src="https://cdn.tailwindcss.com"></script><link rel="stylesheet" href="style.css"></head>' +
            '<body><canvas id="c"></canvas><script src="https://cdn.jsdelivr.net/npm/chart.js"></script>' +
            '<script src="script.js"></script></body></html>',
        },
        { name: "style.css", lang: "css", text: "@import url('https://fonts.googleapis.com/css2?family=Inter');\nbody{margin:0}" },
        { name: "script.js", lang: "js", text: "new Chart(document.getElementById('c'), {});" },
      ],
    },
  };
  const b = cc.bundle(doc, { notes: { external: (lib, kind) => `${kind}:${lib}`, shadow: () => "" } });
  assert.ok(!/https?:\/\//.test(b.html), "no online address left in the page the frame runs");
  assert.deepEqual(
    b.external.map((x) => [x.name, x.kind]),
    [["Bootstrap", "style"], ["Tailwind CSS", "script"], ["Chart.js", "script"], ["Google Fonts", "style"]],
  );
  assert.match(b.html, /console\.warn\("style:Bootstrap \(cdn\.jsdelivr\.net\)"\)/);
  assert.match(b.html, /console\.error\("script:Chart\.js \(cdn\.jsdelivr\.net\)"\)/);
  // the error comes before the page's own script, which then fails on « Chart »: the first error names the cause
  assert.ok(b.html.indexOf("script:Chart.js") < b.html.indexOf("new Chart"));
  // the downloaded files keep the real addresses (the published page loads them)
  assert.match(doc.code.files[0].text, /cdn\.jsdelivr\.net\/npm\/chart\.js/);
  // while the files stream, nothing is said yet
  assert.ok(!/console\.(?:warn|error)/.test(cc.bundle(doc, { partial: true }).html));
});

// ---------------------------------------------------------------- a script that imports, a page that is a script
// Production, 17/12/2026 (« mini jeu 3D »): script.js started with « import * as THREE from "three" » behind a classic
// <script src>, and index.html held JavaScript; the preview showed « Cannot use import statement outside a module ».

const THREE_JS = 'import * as THREE from "three";\nconst scene = new THREE.Scene();\nconsole.log(scene.type);';
const shell = (tag) => `<!doctype html><html><head></head><body><canvas id="c"></canvas>${tag}</body></html>`;
const site = (...files) => ({ kind: "code", code: { files: files.map(([name, text]) => ({ name, text })) } });

test("a script with a static import or an export is recognised, a dynamic import is not", () => {
  for (const js of [
    THREE_JS,
    "#!/usr/bin/env node\nimport a from 'b';",
    'import "./side.js";',
    "import { a, b } from './m.js';",
    "let a = 1;import d, { e } from 'c';",
    "export const n = 7;",
    "const n = 7;\nexport { n };",
    "export default function () {}",
    "// note\n/* import x from 'y' */\nexport * from './a.js';",
  ])
    assert.equal(cc.usesModules(js), true, js);
  for (const js of [
    "const m = await import('./a.js');",
    "console.log(import.meta.url)",
    "// import a from 'b'\nvar a;",
    "const s = `\nimport x from 'y'\n`;",
    "const s = 'import x from \"y\"';",
    "module.exports = {}; exports.x = 1; obj.import = 2;",
    "",
  ])
    assert.equal(cc.usesModules(js), false, js);
});

test("<script src> without a type whose file imports is inlined as a module, and three resolves offline", () => {
  const b = cc.bundle(site(["index.html", shell('<script src="script.js"></script>')], ["script.js", THREE_JS]));
  assert.match(b.html, /<script type="module">import \* as THREE from "three";/);
  assert.deepEqual(b.vendor, ["three"]);
  assert.match(b.html, /<script type="importmap" data-bird-vendor="map">\{"imports":\{"three":"bird-vendor:three"\}\}/);
  assert.ok(b.html.indexOf("importmap") < b.html.indexOf('type="module">import'));
  assert.equal((b.html.match(/type="module"/g) || []).length, 1);
  assert.deepEqual(b.external, []);
  assert.ok(!b.html.includes("https://"));
  // a defer on the promoted tag: a module is already deferred, it keeps its place and its type once
  const d = cc.bundle(site(["index.html", shell('<script defer src="script.js"></script>')], ["script.js", THREE_JS]));
  assert.match(d.html, /<canvas id="c"><\/canvas><script type="module">import/);
});

test("the implicit script, an inline block and a lone script become modules only when they import or export", () => {
  const tail = cc.bundle(site(["index.html", shell("")], ["script.js", "export const n = 7;\nconsole.log(n);"]));
  assert.match(tail.html, /<script type="module">export const n = 7;/);
  const inline = cc.bundle(site(["index.html", shell(`<script>\n${THREE_JS}\n</script>`)]));
  assert.match(inline.html, /<script type="module">\nimport \* as THREE/);
  assert.deepEqual(inline.vendor, ["three"]);
  const lone = cc.bundle(site(["main.js", THREE_JS]));
  assert.match(lone.html, /<script type="module">import/);
  // classic scripts are left exactly as they were
  const classic = cc.bundle(
    site(["index.html", shell('<script src="a.js"></script><script>var x = 1;</script>')], ["a.js", "var a = 1;"], ["b.js", "var b = 2;"]),
  );
  assert.ok(!classic.html.includes('type="module"'));
  assert.match(classic.html, /<script>var a = 1;/);
  // a page that already says module is not given the type twice; a JSON block is never touched
  const typed = cc.bundle(
    site(
      ["index.html", shell('<script type="module" src="script.js"></script><script type="application/json">{"import":1}</script>')],
      ["script.js", THREE_JS],
    ),
  );
  assert.equal((typed.html.match(/type="module"/g) || []).length, 1);
  assert.match(typed.html, /<script type="application\/json">\{"import":1\}<\/script>/);
});

test("the .zip gives type=module to the tag of a script that imports, and changes nothing else", () => {
  const files = [
    { name: "index.html", lang: "html", text: shell('<script src="script.js"></script><script src="a.js"></script><!-- <script src="script.js"></script> -->') },
    { name: "script.js", lang: "js", text: THREE_JS },
    { name: "a.js", lang: "js", text: "var a = 1;" },
    { name: "pages/game.html", lang: "html", text: shell('<script src="../script.js" defer></script><script>export const z = 1;</script>') },
  ];
  const out = cc.moduleZipFiles(files);
  assert.equal(out[0].text, shell('<script src="script.js" type="module"></script><script src="a.js"></script><!-- <script src="script.js"></script> -->'));
  assert.equal(out[3].text, shell('<script src="../script.js" defer type="module"></script><script type="module">export const z = 1;</script>'));
  assert.equal(out[1], files[1]);
  const same = [files[2], { name: "index.html", lang: "html", text: shell('<script type="module" src="script.js"></script>') }, files[1]];
  assert.equal(cc.moduleZipFiles(same), same);
});

test("an entry page that is a script is shown as text, never run, and the console names the file (fr and en)", () => {
  const vectors = JSON.parse(readFileSync(new URL("../data/page_kind_vectors.json", import.meta.url), "utf8"));
  for (const [text, bad] of vectors) assert.equal(cc.notPage(text) === "js", bad, text);
  const js = `#!/usr/bin/env node\n${THREE_JS}\nconst tpl = \`<div>&lt;b&gt;</div>\`;\n<script>\nalert(1)\n</script>\n`;
  const b = cc.bundle(site(["index.html", js], ["script.js", "console.log('never')"]));
  assert.equal(b.notHtml, "index.html");
  assert.match(b.html, /console\.error\("index\.html ne contient pas de HTML/);
  assert.match(b.html, /index\.html holds no HTML: it is code/);
  assert.ok(!/<script>\s*alert\(1\)/.test(b.html) && !b.html.includes("never"), "nothing of the project runs");
  assert.match(b.html, /<pre data-bird-not-html[^>]*>#!\/usr\/bin\/env node/);
  const en = cc.bundle(site(["index.html", js]), { notes: { notHtml: (n) => `${n}: not a page </script>` } });
  assert.match(en.html, /console\.error\("index\.html: not a page \\u003c\/script>"\)/);
  // while the files stream nothing is said yet; a real page and a text fragment say nothing at all
  assert.ok(!cc.bundle(site(["index.html", js]), { partial: true }).html.includes("console.error"));
  for (const ok of ["<h1>Titre</h1>", "Bonjour", shell("")]) {
    const fine = cc.bundle(site(["index.html", ok]));
    assert.equal(fine.notHtml, "");
    assert.ok(!fine.html.includes("data-bird-not-html") && !fine.html.includes("console.error"));
  }
});
