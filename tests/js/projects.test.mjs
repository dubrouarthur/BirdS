// « Projets » (docs/PROJECTS.md): the pure logic (projects-data.js), the strings' parity, the backup round trip, the
// project's files kept by keep.js, and the membership carried by the synced index (sync-data.js).
import test from "node:test";
import assert from "node:assert/strict";
import * as D from "../../birds/web/static/projects-data.js";
import { PROJECT_STRINGS } from "../../birds/web/static/projects-i18n.js";
import { exportData, importData } from "../../birds/web/static/backup.js";
import { planPrune } from "../../birds/web/static/keep.js";
import { metaOf, mergeIndex } from "../../birds/web/static/sync-data.js";

function memStore(init = {}) {
  const m = new Map(Object.entries(init));
  return {
    get: (k) => (m.has(k) ? m.get(k) : null),
    set(k, v) {
      if (v === null || v === undefined) m.delete(k);
      else m.set(k, String(v));
      return true;
    },
    json(k, fallback) {
      try {
        return JSON.parse(m.get(k) ?? "null") ?? fallback;
      } catch {
        return fallback;
      }
    },
    keys: (p) => [...m.keys()].filter((k) => k.startsWith(p)),
    map: m,
  };
}

test("strings: French and English have the same keys, none empty", () => {
  const fr = Object.keys(PROJECT_STRINGS.fr).sort();
  assert.deepEqual(fr, Object.keys(PROJECT_STRINGS.en).sort());
  for (const lang of ["fr", "en"]) for (const v of Object.values(PROJECT_STRINGS[lang])) assert.ok(v.trim());
  assert.equal(PROJECT_STRINGS.fr["prj.side"], "Projets");
});

test("create, update, remove: names cleaned, the quota, tombstones only for what the server knows", () => {
  assert.deepEqual(D.create([], { name: "   " }), { error: "name" });
  const a = D.create([], { name: "  Thèse\n chapitre 3 ", emoji: "🎓", color: "violet" }, 100, "pAAAA1");
  assert.equal(a.project.name, "Thèse chapitre 3");
  assert.equal(a.project.dirty, true);
  const bad = D.create(a.list, { name: "x", emoji: "<script>", color: "#f00" }, 100, "pBBBB2").project;
  assert.equal(bad.emoji, "");
  assert.equal(bad.color, "");
  const full = Array.from({ length: D.MAX_PROJECTS }, (_, i) => ({ id: `pFull${i}`, name: `P${i}` }));
  assert.deepEqual(D.create(D.readProjects(full), { name: "un de plus" }), { error: "full" });
  let list = D.update(a.list, "pAAAA1", { name: "", instructions: "a".repeat(5000) }, 50);
  assert.equal(list[0].name, "Thèse chapitre 3"); // an emptied name keeps the old one
  assert.equal(list[0].instructions.length, D.MAX_INSTRUCTIONS);
  assert.ok(list[0].updated > 100); // the clock always moves forward
  assert.deepEqual(D.remove(list, "pAAAA1"), []); // never sent: simply gone
  list = list.map((p) => ({ ...p, rev: 7 }));
  const tomb = D.remove(list, "pAAAA1", 999)[0];
  assert.equal(tomb.deleted, 999);
  assert.equal(tomb.dirty, true);
  assert.deepEqual(D.live([tomb]), []);
});

test("readProjects drops what is broken; live hides another account's projects and sorts by name", () => {
  const list = D.readProjects('[{"id":"pZed01","name":"zèbre"},{"id":"../x","name":"bad"},{"id":"pAbc01","name":"Alpha","own":"0123456789abcdef"},{"id":"pZed01","name":"dup"}]');
  assert.deepEqual(list.map((p) => p.id), ["pZed01", "pAbc01"]);
  assert.deepEqual(D.live(list).map((p) => p.name), ["Alpha", "zèbre"]);
  assert.deepEqual(D.live(list, "fedcba9876543210").map((p) => p.name), ["zèbre"]);
  assert.deepEqual(D.readProjects("not json"), []);
});

test("conversations: move in and out, counts, release on delete, the sidebar shows them under the project", () => {
  let index = [{ id: "c1", updated: 1 }, { id: "c2", updated: 2 }, { id: "c3", updated: 3, arch: 5 }];
  index = D.moveConv(index, "c1", "pAAAA1", 10);
  index = D.moveConv(index, "c2", "pAAAA1", 11);
  index = D.moveConv(index, "c3", "pAAAA1", 12);
  assert.deepEqual(D.convsOf(index, "pAAAA1").map((c) => c.id), ["c2", "c1"]);
  assert.equal(D.counts(index).get("pAAAA1"), 2);
  assert.equal(index[0].flagsAt, 10);
  assert.equal("project" in D.moveConv(index, "c1", "", 20)[0], false);
  assert.equal(D.moveConv(index, "c1", "../evil", 20)[0].project, undefined);
  const known = new Set(["pAAAA1"]);
  assert.equal(D.inSidebar(index[0], known, false), false);
  assert.equal(D.inSidebar(index[0], known, true), true); // a search finds it anyway
  assert.equal(D.inSidebar(index[0], new Set(), false), true); // an unknown project: shown in the dates
  const { index: out, changed } = D.releaseConvs(index, () => false);
  assert.equal(changed, true);
  assert.ok(out.every((c) => !c.project));
});

test("turn: the project's files follow the conversation's own within the attachment limits", () => {
  const project = { name: "P", instructions: "  Cite le CCTP.  ", files: [{ name: "a.txt" }, { name: "b.pdf" }, { name: "c.txt" }, { name: "gone.txt" }] };
  const contents = new Map([
    ["a.txt", { content: "AAA", encoding: "text" }],
    ["b.pdf", { content: "JVBE", encoding: "base64" }],
    ["c.txt", { content: "x".repeat(70_000), encoding: "text" }],
  ]);
  const got = D.turnFiles(project, [{ name: "own.txt", content: "z" }], contents, { max_attachments: 4 });
  assert.deepEqual(got.attachments.map((a) => [a.name, a.encoding, a.fresh]), [["a.txt", "text", false], ["b.pdf", "base64", false]]);
  assert.deepEqual(got.skipped.sort(), ["c.txt", "gone.txt"]); // too long, not on this device
  const tight = D.turnFiles(project, [{ name: "1" }, { name: "2" }, { name: "3" }], contents, { max_attachments: 4 });
  assert.deepEqual(tight.attachments.map((a) => a.name), ["a.txt"]);
  assert.deepEqual(D.turnPayload(project, ["a.txt"]), { project: { name: "P", instructions: "Cite le CCTP.", files: ["a.txt"] } });
  assert.deepEqual(D.turnPayload(null), {});
});

test("sync: forSync sends text files' words only; mergeRemote is last write wins", () => {
  const p = D.cleanProject({ id: "pAAAA1", name: "P", updated: 10, files: [{ name: "a.txt", encoding: "text" }, { name: "b.pdf", encoding: "base64" }] });
  const out = D.forSync(p, new Map([["a.txt", { content: "AAA" }], ["b.pdf", { content: "JVBE" }]]));
  assert.equal(out.project.files[0].content, "AAA");
  assert.equal("content" in out.project.files[1], false);
  const remote = (updated, extra = {}) => ({ id: "pAAAA1", rev: 5, updated, project: { name: "Distant", files: [{ name: "a.txt", encoding: "text", content: "R" }] }, ...extra });
  // ours, newer and not sent: kept
  let m = D.mergeRemote([{ ...p, dirty: true, updated: 50 }], [remote(20)], "o");
  assert.equal(m.list[0].name, "P");
  assert.equal(m.list[0].rev, 5);
  // theirs, newer: taken with its text file
  m = D.mergeRemote([p], [remote(20)], "o");
  assert.equal(m.list[0].name, "Distant");
  assert.deepEqual(m.files, [["pAAAA1", "a.txt", "R"]]);
  // deleted elsewhere: gone here
  m = D.mergeRemote([{ ...p, rev: 4 }], [{ id: "pAAAA1", rev: 6, updated: 30, deleted: true }], "o");
  assert.deepEqual(m.drop, ["pAAAA1"]);
  assert.deepEqual(m.list, []);
  // unreadable or foreign ids: ignored
  assert.equal(D.mergeRemote([], [{ id: "x", rev: 1 }, { id: "pAAAA2", unreadable: true }]).changed, false);
});

test("backup: projects, their instructions, text files and membership survive an export and an import", () => {
  const src = memStore();
  const conv = { id: "c1", title: "T", created: 1, updated: 2, turns: [{ role: "user", id: "u1", content: "q" }] };
  src.set("bird.convs", JSON.stringify([{ id: "c1", title: "T", created: 1, updated: 2, n: 1, att: "", project: "pAAAA1" }]));
  src.set("bird.conv.c1", JSON.stringify(conv));
  src.set(D.KEY, JSON.stringify([
    { id: "pAAAA1", name: "Thèse", instructions: "APA", updated: 5, rev: 3, own: "0123456789abcdef",
      files: [{ name: "plan.txt", encoding: "text", size: 4 }, { name: "corpus.pdf", encoding: "base64", size: 9 }] },
    { id: "pGONE1", name: "Supprimé", deleted: 9, rev: 2 },
  ])); // prettier-ignore
  src.set(D.textKey("pAAAA1", "plan.txt"), "Plan");
  const file = JSON.parse(JSON.stringify(exportData(src)));
  assert.deepEqual(file.projects.map((p) => p.id), ["pAAAA1"]); // no tombstone, no sync mark
  assert.equal("rev" in file.projects[0] || "own" in file.projects[0], false);
  const dst = memStore();
  assert.deepEqual(importData(dst, file), { added: 1, updated: 0, projects: 1 });
  const got = D.readProjects(dst.get(D.KEY));
  assert.equal(got[0].instructions, "APA");
  assert.equal(got[0].dirty, true);
  assert.equal(dst.get(D.textKey("pAAAA1", "plan.txt")), "Plan");
  assert.equal(dst.json("bird.convs")[0].project, "pAAAA1");
  // imported again: ours is as new, nothing changes
  assert.deepEqual(importData(dst, file), { added: 0, updated: 0 });
});

test("keep: a project's files are never pruned with the conversations' ones", () => {
  const rows = [
    { key: "a", conv: "c1", at: 0, bytes: 10 },
    { key: "p", conv: "project:pAAAA1", at: 0, bytes: 10 },
  ];
  assert.deepEqual(planPrune(rows, 100 * 86_400_000), ["a"]);
});

test("synced index: the membership travels in the sealed meta and comes back", () => {
  assert.equal(metaOf({ title: "T", project: "pAAAA1" }).project, "pAAAA1");
  assert.equal(metaOf({ title: "T", project: "../x" }).project, "");
  const local = [{ id: "c1", title: "T", updated: 1, rev: 1, own: "o", project: "pAAAA1" }];
  let { index } = mergeIndex(local, [{ id: "c1", rev: 2, updated: 2, meta: { title: "T", project: "" } }], "o");
  assert.equal("project" in index[0], false);
  ({ index } = mergeIndex([], [{ id: "c2", rev: 3, updated: 3, meta: { title: "U", project: "pBBBB2" } }], "o"));
  assert.equal(index[0].project, "pBBBB2");
});
