// Code projects in the canvas (docs/CODE_PROJECTS.md): the file tree, the diff read into lines, a commit's source,
// the names proposed for a repository and a branch, and the strings of the « Projet » tab in French and English.
import assert from "node:assert/strict";
import { test } from "node:test";
import fs from "node:fs";

import * as gd from "../../birds/web/static/canvas-git-data.js";
import { refresh } from "../../birds/web/static/canvas-git.js";
import { state } from "../../birds/web/static/core.js";

const STATIC = new URL("../../birds/web/static/", import.meta.url);

test("refresh recovers missing linked assets from the pinned project, never a sibling, removed file or stale read", async t => {
  state.prefs.lang = "fr";
  const project = "cp_" + "1".repeat(32), head = "b".repeat(40);
  const html = '<link href="../site.css?v=1" rel="stylesheet"><script src="/app.js"></script>' +
    '<link href="/.env.css"><script src="../link.js"></script><script src="/big.js"></script>';
  const doc = { kind: "code" }, page = "pages/index.html";
  const st = { project, head, branch: "main", log: [], files: [page, "site.css", "app.js", "unrelated.css", ".env.css", "big.js", "link.js"]
    .map(path => ({ path, kind: path === "link.js" ? "link" : "file", size: path === "big.js" ? 60001 : 60 })) };
  const calls = [], updates = [], options = [];
  const a = { aid: "a1", project: { id: project, head }, versions: [{ doc, bird: true }] };
  const ctx = { a, doc: () => doc, committing: () => false, files: () => [{ name: page, text: html, lang: "html" }],
    headers: () => ({}), save() {}, render() {}, setFiles(files, _, opts) {
      updates.push(files);
      options.push(opts);
    } };
  let latest = html, interrupt = false;
  t.mock.method(globalThis, "fetch", async (url, init) => {
    const body = JSON.parse(init.body);
    if (url.endsWith("/state")) return { ok: true, json: async () => st };
    calls.push(body);
    if (interrupt && body.paths.length > 1) a.versions.push({ doc: { manual: true } });
    const files = body.paths.map(path => ({ path, text: path === page ? latest : "/* style */" }));
    return { ok: true, json: async () => ({ files: [...files, { path: "unrelated.css", text: "not requested" }], head }) };
  });
  await refresh(ctx);
  assert.deepEqual(calls.map(b => b.paths), [[page], [page, "site.css", "app.js"]]);
  assert.ok(calls.every(b => b.project === project && b.rev === head));
  assert.deepEqual(updates[0].map(f => f.name), [page, "site.css", "app.js"]);
  assert.equal(options[0].complete, true);
  calls.length = updates.length = 0;
  st.head = "c".repeat(40);
  latest = "<h1>Une page sans styles</h1>";
  await refresh(ctx);
  assert.deepEqual(calls.map(b => b.paths), [[page]]);
  assert.deepEqual(updates[0].map(f => f.name), [page]);
  calls.length = updates.length = 0;
  st.head = "d".repeat(40);
  st.files = st.files.filter(f => f.path !== "site.css");
  latest = html;
  interrupt = true;
  await refresh(ctx);
  assert.deepEqual(calls.map(b => b.paths), [[page], [page, "app.js"]]);
  assert.equal(updates.length, 0);
  assert.equal(a.project.head, "c".repeat(40));
  a.versions.pop();
  interrupt = false;
  ctx.files = () => [{ name: page, text: html, lang: "html" }, { name: "site.css", text: "old", lang: "css" }];
  await refresh(ctx);
  assert.deepEqual(options.at(-1).removed, ["site.css"]);
  assert.equal(options.at(-1).complete, false);
  assert.deepEqual(updates[0].map(f => f.name), [page, "app.js"]);
});

test("a repository read never replaces a newer turn, a local edit, a pending write or a selected version", () => {
  const project = { id:"cp_test", head:"abc" }, doc = {};
  const a = { project, cur:0, versions:[{doc}] };
  const ctx = {a, doc:()=>a.draft || a.versions[a.cur].doc, committing:()=>!!a.saving};
  const first = gd.refreshGuard(ctx), latest = gd.refreshGuard(ctx);
  assert.ok(!first() && latest());
  a.project = {...project, head:"def"};
  assert.ok(!latest());
  const pending = gd.refreshGuard(ctx);
  a.versions.push({doc:{}});
  assert.ok(!pending() && !gd.refreshGuard(ctx)());
  a.cur++;
  assert.ok(!pending() && gd.refreshGuard(ctx)());
  const files = gd.refreshGuard(ctx);
  a.draft = {};
  assert.ok(!files() && !gd.refreshGuard(ctx)());
  a.draft = null;
  a.saving = true;
  assert.ok(!gd.refreshGuard(ctx)());
  a.saving = false;
  assert.ok(gd.refreshGuard(ctx)());
});

test("project checkout shares unchanged photos but never overwrites the bytes of an older version", () => {
  const meta = { file: "images/photo.jpg", kind: "user", fmt: "jpeg" };
  const entry = { ...meta, id: "ab9999", data: "one" };
  const saved = new Map(), read = id => saved.get(id);
  const first = gd.projectMedia({}, [entry], read);
  assert.deepEqual(first, { media: { ab9999: meta }, add: [entry], changed: true });
  saved.set(entry.id, entry);
  assert.deepEqual(gd.projectMedia(first.media, [entry], read), { media: first.media, add: [], changed: false });
  const next = gd.projectMedia(first.media, [{ ...entry, data: "two" }], read);
  assert.deepEqual(next, { media: { ab0000: meta }, add: [{ ...entry, id: "ab0000", data: "two" }], changed: true });
  saved.set("ab0000", next.add[0]);
  assert.deepEqual(gd.projectMedia(next.media, [entry], read), { media: first.media, add: [], changed: true });
  assert.deepEqual(gd.projectMedia(next.media, [], read), { media: {}, add: [], changed: true });
  // Reload after IndexedDB eviction: restore under the displaced ID, shared with the same version's metadata.
  const restored = gd.projectMedia(next.media, [{ ...entry, data: "two" }], () => null, true);
  assert.deepEqual(restored, { ...next, changed: false });
});

test("project checkout retains a sourced credit only for the same photo", () => {
  const web = { file: "images/photo.jpg", kind: "web", credit: "Photographer" };
  const entry = { file: web.file, id: "ak0001", kind: "user", data: "one" };
  const read = id => id === "w1" ? { ...web, data: "one" } : null;
  assert.deepEqual(gd.projectMedia({ w1: web }, [entry], read).media, { w1: web });
  const edited = gd.projectMedia({ w1: web }, [{ ...entry, data: "two" }], read);
  assert.deepEqual(edited.media, { ak0001: { file: web.file, kind: "user" } });
});

test("the 24 canvas slots include sourced assets already held only by the canvas", () => {
  const web = { w1: { kind: "web", file: "images/web.jpg", credit: "Photographer" } };
  const files = Array.from({ length: 24 }, (_, i) =>
    ({ file: `images/${i}.png`, id: "ab" + String(i).padStart(4, "0"), kind: "user", data: "png" }));
  const { media, add } = gd.projectMedia(web, files, () => null);
  assert.equal(add.length, 23);
  assert.equal(Object.keys(media).length, 24);
  assert.deepEqual(media.w1, web.w1);
});

test("buildTree puts folders first, sorted, and counts their files", () => {
  const tree = gd.buildTree([
    { path: "src/b.js", size: 3, kind: "file" },
    { path: "README.md", size: 10, kind: "file" },
    { path: "src/lib/a.js", size: 1, kind: "file" },
    { path: "src/a.js", size: 2, kind: "file" },
    { path: "", size: 0, kind: "file" },
  ]);
  assert.deepEqual(tree.files.map((f) => f.name), ["README.md"]);
  assert.equal(tree.dirs[0].name, "src");
  assert.deepEqual(tree.dirs[0].files.map((f) => f.path), ["src/a.js", "src/b.js"]);
  assert.equal(tree.dirs[0].dirs[0].path, "src/lib");
  assert.equal(gd.countFiles(tree), 4);
});

test("parseDiff numbers the old and new lines and keeps binaries apart", () => {
  const patch = [
    "diff --git a/app.js b/app.js",
    "--- a/app.js",
    "+++ b/app.js",
    "@@ -1,3 +1,3 @@",
    " const a = 1;",
    "-const b = 2;",
    "+const b = 3;",
    " end();",
    "\\ No newline at end of file",
    "diff --git a/logo.png b/logo.png",
    "Binary files a/logo.png and b/logo.png differ",
  ].join("\n");
  const [js, png] = gd.parseDiff(patch);
  assert.equal(js.path, "app.js");
  assert.deepEqual(
    js.lines.map((l) => [l.kind, l.a, l.b]),
    [["hunk", undefined, undefined], ["ctx", 1, 1], ["del", 2, undefined], ["add", undefined, 2], ["ctx", 3, 3], ["note", undefined, undefined]],
  );
  assert.equal(png.binary, true);
  assert.deepEqual(gd.parseDiff(""), []);
});

test("sourceOf tells Bird, the person, an import and a restore apart", () => {
  assert.equal(gd.sourceOf({ source: "model" }), "bird");
  assert.equal(gd.sourceOf({ source: "fallback" }), "bird");
  assert.equal(gd.sourceOf({ source: "person" }), "you");
  assert.equal(gd.sourceOf({ source: "import" }), "import");
  assert.equal(gd.sourceOf({ source: "restore" }), "restore");
  assert.equal(gd.sourceOf(null), "bird");
});

test("ago says a relative time in both languages", () => {
  const now = 1_800_000_000;
  assert.equal(gd.ago(now - 10, now), "à l'instant");
  assert.equal(gd.ago(now - 300, now, "en"), "5 min ago");
  assert.equal(gd.ago(now - 7200, now), "il y a 2 h");
  assert.equal(gd.ago(now - 90000, now, "en"), "yesterday");
});

test("firstFiles opens the README and the entry page first, else the first text files", () => {
  const files = [
    { path: "src/deep/x.js", kind: "file", size: 10 },
    { path: "index.html", kind: "file", size: 10 },
    { path: "README.md", kind: "file", size: 10 },
    { path: "big.js", kind: "file", size: 900000 },
    { path: "mod", kind: "submodule" },
  ];
  assert.deepEqual(gd.firstFiles(files), ["README.md", "index.html"]);
  assert.deepEqual(gd.firstFiles([{ path: "a/b/c.txt", kind: "file", size: 3 }]), ["a/b/c.txt"]);
  assert.deepEqual(gd.firstFiles([]), []);
});

test("repoName and branchFor follow GitHub's characters", () => {
  assert.equal(gd.repoName("Mon jeu d'été !"), "mon-jeu-d-ete");
  assert.equal(gd.repoName("..."), "bird-project");
  assert.match(gd.branchFor("Ajoute le score"), /^bird\/ajoute-le-score$/);
  assert.deepEqual(gd.sums([{ plus: 3, minus: 1 }, { plus: 2 }]), { plus: 5, minus: 1 });
});

test("the strings exist in French and English, and every key the tab uses is there", () => {
  const fr = Object.keys(gd.GIT_STRINGS.fr).sort();
  const en = Object.keys(gd.GIT_STRINGS.en).sort();
  assert.deepEqual(fr, en);
  const src = fs.readFileSync(new URL("canvas-git.js", STATIC), "utf8") + fs.readFileSync(new URL("canvas.js", STATIC), "utf8");
  const used = new Set([...src.matchAll(/t\(\s*"(git\.[a-z0-9.]+)"/g)].map((m) => m[1]));
  assert.ok(used.size > 40);
  for (const k of used) assert.ok(k in gd.GIT_STRINGS.fr, `missing ${k}`);
  for (const step of ["help", "off", "failed", "lost", "waiting"]) assert.ok(`git.pub.connect.${step}` in gd.GIT_STRINGS.en, step);
  // the sources and the publish warnings built from a variable
  for (const s of ["bird", "you", "import", "restore"]) assert.ok(`git.src.${s}` in gd.GIT_STRINGS.en);
  for (const w of ["name", "private_key", "aws_key", "github_token", "api_key", "password", "mode", "magic", "extension"])
    assert.ok(`git.pub.why.${w}` in gd.GIT_STRINGS.en, w);
});

test("the tab sets every project string as text: no innerHTML in canvas-git.js", () => {
  const src = fs.readFileSync(new URL("canvas-git.js", STATIC), "utf8");
  assert.doesNotMatch(src, /innerHTML|insertAdjacentHTML|outerHTML/);
  // Publication delegates authorization and never stores a credential or an account identity.
  assert.doesNotMatch(src, /localStorage\.setItem|gh-token|type: "password"/);
  assert.match(src, /await githubAccess\(ctx\.headers\(\)\)/);
  assert.match(src, /startGithub\("publish"\)/);
  assert.match(src, /"bird.github.connected"/);
});
