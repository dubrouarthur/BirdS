// « Connecter un dépôt » (repo-picker-data.js): the repositories this browser knows, the one a new conversation
// starts with, what each turn sends, what the button says. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  REG_MAX,
  RP_STRINGS,
  branchRows,
  chipName,
  cleanRegistry,
  cleanRepo,
  filterRepos,
  fromState,
  githubOf,
  initialRepo,
  locked,
  newProjectFiles,
  nextProjectNumber,
  ownedRepos,
  pickerShown,
  registryAdd,
  registryDrop,
  repoLine,
  repoPayload,
  visibleRepos,
} from "../../birds/web/static/repo-picker-data.js";

const id = (n) => `cp_${String(n).padStart(32, "0")}`;
const t = (k) => RP_STRINGS.fr[k] || k;

test("the project menu only restores the signed owner's code projects", () => {
  const state = {
    convs:[{id:"old",own:"other"},{id:"guest"},{id:"active",own:"me"},{id:"synced",own:"me"}],
    conv:{id:"active",repo:{id:id(2),name:"Current"}},
  };
  const read = key => {
    assert.equal(key, "bird.conv.synced");
    return JSON.stringify({canvas:{list:{code:{project:{id:id(3),name:"Restored"}}}}});
  };
  assert.deepEqual(ownedRepos(state,read),[]);
  state.wsOwner="me";
  assert.deepEqual(ownedRepos(state,read).map(r=>r.name),["Current","Restored"]);
  assert.deepEqual(ownedRepos(state,read,new Set([id(3)])).map(r=>r.name),["Current"]);
  state.conv.repo.where="local";
  assert.deepEqual(ownedRepos(state,read).map(r=>r.name),["Restored"]);
  assert.deepEqual(ownedRepos(state,()=>"{cp_"),[]);
});

test("a known repository is checked: capability, GitHub name, branch", () => {
  assert.equal(cleanRepo({ id: "cp_short" }), null);
  assert.equal(cleanRepo(null), null);
  assert.deepEqual(cleanRepo({ id: id(1), name: " Mon  <b>site</b> ", branch: "main", at: 5 }), {
    id: id(1),
    name: "Mon bsite/b",
    kind: "bird",
    full: "",
    branch: "main",
    where: "web",
    at: 5,
  });
  const g = cleanRepo({ id: id(2), full: "ada/site", branch: "feat/x" });
  assert.equal(g.kind, "github");
  assert.equal(g.name, "site");
  assert.equal(g.branch, "feat/x");
  assert.equal(cleanRepo({ id: id(3), full: "../evil", branch: "a b" }).kind, "bird"); // a bad name: no GitHub
  assert.equal(cleanRepo({ id: id(3), branch: "a b" }).branch, "main");
});

test("the recent list: newest first, one entry per project, capped, broken ones dropped", () => {
  let list = [];
  for (let i = 0; i < REG_MAX + 5; i++) list = registryAdd(list, { id: id(i), name: `P${i}` }, 1000 + i);
  assert.equal(list.length, REG_MAX);
  assert.equal(list[0].id, id(REG_MAX + 4));
  list = registryAdd(list, { id: id(REG_MAX + 1), name: "again" }, 99_999);
  assert.equal(list[0].name, "again");
  assert.equal(list.filter((r) => r.id === id(REG_MAX + 1)).length, 1);
  assert.equal(registryDrop(list, id(REG_MAX + 1)).some((r) => r.id === id(REG_MAX + 1)), false);
  assert.deepEqual(cleanRegistry([{ id: "x" }, "nope", null, { id: id(1) }]).map((r) => r.id), [id(1)]);
  assert.deepEqual(cleanRegistry("garbage"), []);
});

test("the server's project state becomes an entry (a GitHub copy keeps its repository and branch)", () => {
  const st = { project: id(7), name: "site", branch: "dev", source: { kind: "github", full_name: "ada/site" } };
  assert.deepEqual(fromState(st), { id: id(7), name: "site", kind: "github", full: "ada/site", branch: "dev", where: "web", at: 0 });
  assert.equal(fromState(st, "local").where, "local");
  assert.equal(fromState({ project: id(8), name: "Démo", branch: "main", source: { kind: "canvas" } }).kind, "bird");
  assert.equal(fromState({}), null);
});

test("hidden in the secure mode only (Bird local's own page)", () => {
  assert.equal(pickerShown(null), true);
  assert.equal(pickerShown({ modes: { server: true } }), true);
  assert.equal(pickerShown({ bird_local: { version: 1 } }), false);
});

test("a new conversation starts with the last choice; a started one keeps its own", () => {
  const reg = [cleanRepo({ id: id(1), name: "A" }), cleanRepo({ id: id(2), name: "B" })];
  assert.equal(initialRepo({ turns: [] }, { repo: { id: id(2) } }, reg).name, "B");
  assert.equal(initialRepo({ turns: [] }, { repo: "" }, reg), null); // « Aucun dépôt » remembered
  assert.equal(initialRepo({ turns: [] }, { repo: { id: id(9) } }, reg), null); // forgotten here: none
  assert.equal(initialRepo({ turns: [], repo: null }, { repo: { id: id(2) } }, reg), null); // decided: kept
  assert.equal(initialRepo({ turns: [{}] }, { repo: { id: id(2) } }, reg), null); // started without one
  assert.equal(locked({ turns: [] }), false);
  assert.equal(locked({ turns: [{ role: "user" }] }), true);
});

test("each turn sends the repository's capability only", () => {
  assert.deepEqual(repoPayload({ repo: { id: id(1), name: "A", full: "ada/a", branch: "dev" } }), { repo: { id: id(1) } });
  assert.deepEqual(repoPayload({ repo: null }), {});
  assert.deepEqual(repoPayload({}), {});
  assert.deepEqual(repoPayload({ repo: { id: "cp_forged" } }), {});
});

test("the button's words: the repository's short name, nothing without one", () => {
  assert.equal(chipName(null), "");
  assert.equal(chipName({ id: id(1), name: "Nouveau projet 2" }), "Nouveau projet 2");
  assert.equal(chipName({ id: id(1), name: "x", full: "ada/site" }), "site");
  assert.equal(repoLine({ id: id(1), full: "ada/site", branch: "dev" }, t), "GitHub · ada/site · dev");
  assert.equal(repoLine({ id: id(1), name: "P" }, t), "Projet Bird · main");
});

test("GitHub repositories filtered by what is typed; branches with the default first", () => {
  const repos = [
    { full_name: "ada/site", description: "Le site" },
    { full_name: "ada/api", description: "Backend Python" },
    { full_name: "bad name" },
  ];
  assert.deepEqual(filterRepos(repos, "").map((r) => r.full_name), ["ada/site", "ada/api"]);
  assert.deepEqual(filterRepos(repos, "PYTHON").map((r) => r.full_name), ["ada/api"]);
  assert.deepEqual(filterRepos(repos, "site").map((r) => r.full_name), ["ada/site"]);
  assert.deepEqual(branchRows(["dev", "main", "x y"], "main"), { rows: ["main", "dev"], selected: "main" });
  assert.deepEqual(branchRows([], ""), { rows: ["main"], selected: "main" });
  assert.deepEqual(branchRows(["trunk"], undefined), { rows: ["trunk"], selected: "trunk" });
});

test("« Nouveau projet »: a first README, the next free number, in the page's language", () => {
  assert.equal(nextProjectNumber([]), 1);
  assert.equal(nextProjectNumber([{ name: "Nouveau projet 3" }, { name: "New project 5" }, { name: "Autre" }]), 6);
  assert.match(newProjectFiles("fr", 2)[0].text, /^# Nouveau projet 2/);
  assert.match(newProjectFiles("en", 1)[0].text, /^# New project 1/);
  assert.equal(newProjectFiles("fr")[0].path, "README.md");
});

test("the GitHub connection is the sealed value only", () => {
  assert.deepEqual(githubOf(JSON.stringify({ sealed: "a".repeat(40), login: "ada" })), { sealed: "a".repeat(40), login: "ada" });
  assert.equal(githubOf("not json"), null);
  assert.equal(githubOf(JSON.stringify({ sealed: "short" })), null);
  assert.equal(githubOf(null), null);
});

test("French and English say the same things", () => {
  assert.deepEqual(Object.keys(RP_STRINGS.fr).sort(), Object.keys(RP_STRINGS.en).sort());
  for (const lang of ["fr", "en"]) for (const v of Object.values(RP_STRINGS[lang])) assert.ok(v.trim().length > 0);
});

test("Bird local's projects and the hosted ones are listed apart (each server holds its own)", () => {
  const list = cleanRegistry([{ id: id(1), where: "local" }, { id: id(2) }, { id: id(3), where: "elsewhere" }]);
  assert.deepEqual(visibleRepos(list, "local").map((r) => r.id), [id(1)]);
  assert.deepEqual(visibleRepos(list, "web").map((r) => r.id).sort(), [id(2), id(3)]);
});
