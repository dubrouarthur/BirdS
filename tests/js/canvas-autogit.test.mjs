// The automatic project of the code canvas (canvas-autogit.js, docs/CODE_PROJECTS.md § Projet automatique): a page
// becomes a project by itself where the server keeps projects, once, its first version the first commit; the
// versions made meanwhile committed after; a project that cannot be made is never asked again; nothing at all where
// the server says « auto »: false; one git operation at a time per page; the chip says branch and last commit.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { autoGit, chipOf, sameFiles } from "../../birds/web/static/canvas-autogit.js";

const SHA = "a".repeat(40);
const SHA2 = "b".repeat(40);
const page = (text) => ({ kind: "code", code: { files: [{ name: "index.html", text }] } });
const filesOf = (doc) => doc.code.files;

function setup({ auto = true, create = null } = {}) {
  const calls = [];
  const git = {
    create: async (ctx, opts) => {
      calls.push(["create", ctx.files().map((f) => f.text), opts]);
      if (create === "fail") return null;
      ctx.a.project = { id: "cp_x", head: SHA, branch: "main", auto: true };
      return { project: "cp_x", head: SHA, branch: "main", log: [{ sha: SHA, subject: "Première version du projet" }] };
    },
    sync: async (ctx, words, source) => {
      calls.push(["sync", ctx.files().map((f) => f.text), words, source]);
      return { commit: { sha: SHA2 }, state: { head: SHA2 } };
    },
  };
  let configs = 0;
  const saved = [];
  const ag = autoGit({
    config: async () => {
      configs++;
      return { auto };
    },
    loadGit: async () => git,
    ctxFor: (a, files) => ({ a, files: () => files }),
    filesOf,
    save: (a) => saved.push(a.aid),
  });
  return { ag, calls, saved, configs: () => configs };
}

const artifact = (text) => {
  const v = { n: 1, doc: page(text) };
  return { a: { aid: "c1", kind: "code", versions: [v] }, v };
};

test("a page becomes a project by itself: its first version is the first commit", async () => {
  const { ag, calls, saved } = setup();
  const { a, v } = artifact("<h1>1</h1>");
  const st = await ag.onVersion(a, v, "fais un jeu");
  assert.equal(st.head, SHA);
  assert.deepEqual(calls, [["create", ["<h1>1</h1>"], { auto: true }]]);
  assert.equal(v.sha, SHA);
  assert.equal(a.project.id, "cp_x");
  assert.deepEqual(saved, ["c1"]);
  assert.equal(ag.onVersion(a, v), null); // a project already: never made twice
});

test("versions made while the project is being made are committed right after, with the page's files", async () => {
  const { ag, calls } = setup();
  const { a, v } = artifact("<h1>1</h1>");
  const p = ag.onVersion(a, v, "fais un jeu");
  const v2 = { n: 2, doc: page("<h1>2</h1>") };
  a.versions.push(v2);
  assert.equal(ag.onVersion(a, v2), null); // being made: not a second project
  await p;
  assert.deepEqual(calls.map((c) => c[0]), ["create", "sync"]);
  assert.deepEqual(calls[1].slice(1), [["<h1>2</h1>"], "fais un jeu", "bird"]);
  assert.equal(v.sha, SHA);
  assert.equal(v2.sha, SHA2);
});

test("where the server keeps no project, nothing happens and the config is asked once", async () => {
  const { ag, calls, configs } = setup({ auto: false });
  const { a, v } = artifact("<p>x</p>");
  assert.equal(await ag.onVersion(a, v), null);
  assert.equal(await ag.onVersion(a, v), null);
  assert.deepEqual(calls, []);
  assert.equal(configs(), 1);
  assert.equal(a.project, undefined);
  assert.equal(a.gitAuto, undefined); // not marked: a server that keeps projects later makes it
});

test("a project that cannot be made (quota, store down) is never asked again for that page", async () => {
  const { ag, calls, saved } = setup({ create: "fail" });
  const { a, v } = artifact("<p>x</p>");
  assert.equal(await ag.onVersion(a, v), null);
  assert.equal(a.gitAuto, "off");
  assert.deepEqual(saved, ["c1"]);
  assert.equal(ag.onVersion(a, v), null);
  assert.equal(calls.length, 1);
});

test("a server that cannot be asked counts as « no »", async () => {
  const ag = autoGit({ config: () => Promise.reject(new Error("offline")), loadGit: async () => ({}),
    ctxFor: () => ({}), filesOf, save: () => {} });
  assert.equal(await ag.enabled(), false);
});

test("one git operation at a time per page, in order, whatever the previous one did", async () => {
  const { ag } = setup();
  const seen = [];
  const slow = (x, ms, fail = false) => () =>
    new Promise((res, rej) => setTimeout(() => (seen.push(x), fail ? rej(new Error(x)) : res(x)), ms));
  const p1 = ag.queue("c1", slow("first", 30, true));
  const p2 = ag.queue("c1", slow("second", 1));
  const other = ag.queue("c2", slow("other page", 1));
  await assert.rejects(p1);
  assert.equal(await p2, "second");
  await other;
  assert.deepEqual(seen, ["other page", "first", "second"]);
});

test("the chip: branch and short sha, the last commit's subject as text", () => {
  assert.deepEqual(chipOf({ id: "cp_x", head: SHA, branch: "main", last: { subject: "Ajoute  le\\nscore" } }), {
    branch: "main", sha: "aaaaaaa", subject: "Ajoute le\\nscore", text: "main · aaaaaaa", short: "aaaaaaa" });
  assert.equal(chipOf({ id: "cp_x", head: SHA, branch: "essai" }).short, "essai · aaaaaaa");
  assert.equal(chipOf({ id: "cp_x", head: "not a sha" }), null);
  assert.equal(chipOf(null), null);
  assert.equal(chipOf({ id: "cp_x", head: SHA }).branch, "main");
});

test("sameFiles compares names and texts", () => {
  assert.ok(sameFiles([{ name: "a", text: "1" }], [{ name: "a", text: "1" }]));
  assert.ok(!sameFiles([{ name: "a", text: "1" }], [{ name: "a", text: "2" }]));
  assert.ok(!sameFiles([{ name: "a", text: "1" }], [{ name: "b", text: "1" }]));
  assert.ok(!sameFiles([], [{ name: "a", text: "1" }]));
});

test("a background page's automatic repository is saved only with the chat that created it", async t => {
  const cv = await import("../../birds/web/static/canvas.js");
  const dom = { window: globalThis.window, document: globalThis.document };
  t.after(() => {
    for (const [k, v] of Object.entries(dom)) {
      if (v === undefined) delete globalThis[k];
      else globalThis[k] = v;
    }
  });
  globalThis.window = { addEventListener() {}, setTimeout };
  globalThis.document = { addEventListener() {}, getElementById: () => ({}) };
  const project = "cp_" + "a".repeat(32);
  let release, started, done;
  const creating = new Promise(resolve => { started = resolve; });
  const response = new Promise(resolve => { release = resolve; });
  const saved = new Promise(resolve => { done = resolve; });
  t.mock.method(globalThis, "fetch", async path => {
    if (path === "/api/code/project/config") return Response.json({ auto: true });
    if (path !== "/api/code/project/new") throw new Error("unexpected request");
    started();
    await response;
    return Response.json({ project, head: SHA, branch: "main" });
  });
  const turn = { role: "assistant", status: "running" };
  const origin = { id: "origin", turns: [{ role: "user", content: "Fais un budget" }, turn] };
  const writes = [];
  cv.setup({ save(c) {
    writes.push(structuredClone(c));
    if (writes.length === 2) done();
  } });
  cv.setConversation({ id: "second" });
  cv.onEvent(origin, turn, { type: "canvas", phase: "final", aid: "a1", doc: page("<h1>Budget</h1>") });
  await creating;
  cv.setConversation({ id: "third" });
  release();
  await saved;
  assert.deepEqual(writes.map(c => c.id), ["origin", "origin"]);
  const restored = writes.at(-1);
  assert.equal(restored.canvas.list.a1.versions[0].sha, SHA);
  assert.deepEqual(cv.payload(restored).canvas.project, { id: project, head: SHA, auto: true });
});

test("canvas.js makes the project, restores a version's own commit and tells the server which project is auto", async () => {
  const fs = await import("node:fs");
  const src = fs.readFileSync(new URL("../../birds/web/static/canvas.js", import.meta.url), "utf8");
  assert.match(src, /autoProject\.onVersion\(a, out\.v, lastWords\(owner\)\)/);
  assert.match(src, /m\.restoreTo\(gitCtx\(a, c\), old\.sha\)/);
  assert.match(src, /\.\.\.\(a\.project\.auto \? \{ auto: true \} : \{\}\)/);
  const git = fs.readFileSync(new URL("../../birds/web/static/canvas-git.js", import.meta.url), "utf8");
  assert.match(git, /export async function create\(ctx, \{ auto = false \} = \{\}\)/);
  assert.match(git, /export async function restoreTo\(ctx, sha\)/);
});
