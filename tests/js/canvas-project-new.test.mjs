// A project Bird built (birds/web/canvas_work.py run_new): its page has files in folders (css/, js/), several pages,
// and is bound to its repository by the canvas event (canvas.js projectOf). The preview runs it as a browser would.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as cc from "../../birds/web/static/canvas-code.js";

const page = (title, body) =>
  `<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>${title}</title>` +
  `<link rel="stylesheet" href="css/style.css"></head><body>${body}` +
  `<script src="js/store.js" defer></script><script src="./js/app.js" defer></script></body></html>`;

const doc = {
  kind: "code",
  code: {
    entry: "index.html",
    files: [
      { name: "index.html", lang: "html", text: page("Accueil", '<a href="about.html#top">À propos</a>') },
      { name: "css/style.css", lang: "css", text: "body{margin:0}" },
      { name: "js/store.js", lang: "js", text: "window.App={n:1};" },
      { name: "js/app.js", lang: "js", text: "document.title=String(App.n);" },
      { name: "about.html", lang: "html", text: page("À propos", '<a href="./index.html">Accueil</a>') },
    ],
  },
};

test("a project's page: stylesheets and scripts in folders are put inline, in order", () => {
  const b = cc.bundle(doc);
  assert.ok(b.previewable);
  assert.ok(b.html.includes('<style data-file="css/style.css">body{margin:0}</style>'));
  const store = b.html.indexOf("window.App={n:1};");
  const app = b.html.indexOf("document.title=String(App.n);");
  assert.ok(store > 0 && app > store, "store.js runs before app.js (defer order kept)");
  assert.ok(!/<script[^>]*src=/.test(b.html), "no script left to fetch: the preview has no network");
  assert.ok(b.html.includes("<title>Accueil</title>"));
});

test("a link to another page of the site opens that page in the preview; an address never does", () => {
  assert.equal(cc.linkedPage(doc, "about.html#top"), "about.html");
  assert.equal(cc.linkedPage(doc, "./index.html"), "index.html");
  assert.equal(cc.linkedPage(doc, "ABOUT.html?x=1"), "about.html");
  assert.equal(cc.linkedPage(doc, "https://example.com/about.html"), null);
  assert.equal(cc.linkedPage(doc, "/etc/about.html"), null);
  assert.equal(cc.linkedPage(doc, "css/style.css"), null);
  assert.equal(cc.linkedPage(doc, "missing.html"), null);
  const b = cc.bundle(doc, { page: "about.html" });
  assert.ok(b.html.includes("<title>À propos</title>") && b.html.includes("window.App={n:1};"));
  // an unknown page falls back to the entry
  assert.ok(cc.bundle(doc, { page: "nope.html" }).html.includes("<title>Accueil</title>"));
});

test("page-specific scripts and styles stay on their pages, implicit project files work everywhere", () => {
  const site = { code: { files: [
    { name: "index.html", text: '<link rel="stylesheet" href="css/global.css">' },
    { name: "pages/archive.html", text: '<link href="/css/global.css" rel="stylesheet">' +
        '<link rel="stylesheet" href="../css/archive.css?v=4"><script src="./archive.js#test"></script>' },
    { name: "css/global.css", text: "header{background:orange}" },
    { name: "css/archive.css", text: "header{background:black}" },
    { name: "pages/archive.js", text: "archive()" },
    { name: "tokens.css", text: ":root{--accent:orange}" },
    { name: "implicit.js", text: "common()" },
  ] } };
  const start = cc.bundle(site);
  const next = cc.bundle(site, { page: "pages/archive.html" });
  assert.doesNotMatch(start.html, /archive\(\)|background:black/);
  assert.match(next.html, /background:black/);
  assert.match(next.html, /archive\(\)/);
  for (const result of [start, next]) {
    assert.match(result.html, /background:orange/);
    assert.match(result.html, /--accent:orange/);
    assert.match(result.html, /common\(\)/);
    assert.doesNotMatch(result.html, /console\.warn/);
    assert.equal(result.html.match(/background:orange/g).length, 1);
  }
  assert.equal(cc.linkedPage(site, "/pages/archive.html"), "pages/archive.html");
  assert.equal(cc.linkedPage(site, "../index.html#start", "pages/archive.html"), "index.html");
  for (const path of ["../../index.html", "//example.com/index.html", "https://example.com/index.html"])
    assert.equal(cc.linkedPage(site, path, "pages/archive.html"), null);
});

test("canvas.js binds a page to its project only with a project id of the store's shape", async () => {
  const src = readFileSync(new URL("../../birds/web/static/canvas.js", import.meta.url), "utf8");
  assert.ok(src.includes("export function projectOf(ev)"));
  const { projectOf } = await import("../../birds/web/static/canvas.js");
  const id = "cp_" + "a".repeat(32);
  assert.deepEqual(projectOf({ project: { id, head: "f".repeat(40), branch: "main", name: "Kanban" } }), {
    id,
    head: "f".repeat(40),
    branch: "main",
    name: "Kanban",
  });
  assert.equal(projectOf({ project: { id: "../x" } }), null);
  assert.equal(projectOf({}), null);
  assert.equal(projectOf({ project: { id, name: 4 } }).name, "Projet");
  // the version the event brings is never committed back to the repository that made it (gitQuiet around it)
  const at = src.indexOf("const bind = projectOf(ev);");
  assert.ok(at > 0 && src.slice(at, at + 600).includes("gitQuiet = true"));
});

test("a project's draft is a saved version, shown in the preview at once", () => {
  // live 10/12/2026: while Bird built the project the preview said « Bird code… » until the end; each commit is whole
  const src = readFileSync(new URL("../../birds/web/static/canvas.js", import.meta.url), "utf8");
  const bound = src.indexOf("const ref = projectOf(ev);");
  assert.ok(bound > 0 && src.slice(bound, bound + 100).includes("a.draftWhole = !!ref;"));
  assert.match(src.slice(bound, bound + 370), /a\.draftWhole && a\.versions\.length[\s\S]*cc\.missingWebFiles[\s\S]*a\.draftWhole = false;/);
  assert.ok(src.includes("const done = a.draft && !a.draftWhole ? a.versions[a.cur]?.doc || null : doc;"));
  const reset = src.indexOf("a.draftWhole = false;");
  assert.ok(reset > 0 && reset < bound);
});
