// « Mon ordinateur · bêta » in the page (folders-data.js): only with Bird local, the chip's words, the API calls (fake
// fetch: a JSON call, the page's language, the chooser's own route, ids never paths, the person's « non » told apart
// from a refusal, an older Bird local or one that does not answer), the lines of the list, and the FR/EN parity of
// its strings. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import * as F from "../../birds/web/static/folders-data.js";
import { LOCAL_STRINGS } from "../../birds/web/static/local-i18n.js";

const reply = (status, body) => async () => ({ ok: status < 300, status, json: async () => body });

test("only linked to Bird local, or on the page it serves: never on the hosted chat alone", () => {
  assert.equal(F.foldersShown({ mode: "local", onLocal: false }), true);
  assert.equal(F.foldersShown({ mode: "server", onLocal: true }), true);
  for (const mode of ["server", "demo", "user", "", undefined]) assert.equal(F.foldersShown({ mode, onLocal: false }), false);
  assert.equal(F.foldersShown(), false);
});

test("the chip counts the folders Bird can read now, not one being removed", () => {
  assert.equal(F.chipKey(0), null);
  assert.equal(F.chipKey(1), "local.fold.chip.one");
  assert.equal(F.chipKey(2), "local.fold.chip");
  const data = { folders: [{ id: "a", available: true }, { id: "b", available: false }, { id: "c" }] };
  assert.equal(F.usableCount(data), 2);
  assert.equal(F.usableCount(data, new Set(["c"])), 1);
  assert.deepEqual(F.visibleFolders(data, new Set(["a"])).map((f) => f.id), ["b", "c"]);
  assert.equal(F.usableCount(null), 0);
  assert.equal(LOCAL_STRINGS.fr["local.fold.chip"].replace("{n}", 2), "2 dossiers");
  assert.equal(LOCAL_STRINGS.en["local.fold.chip.one"], "1 folder");
  // « Bientôt » next to the count until Bird local says its file search exists (never the page's own guess)
  assert.equal(F.searchReady({ folders: [] }), false);
  assert.equal(F.searchReady(null), false);
  assert.equal(F.searchReady({ search: "yes" }), false);
  assert.equal(F.searchReady({ search: true }), true);
});

test("the placeholder follows the machine, never a real path", () => {
  assert.equal(F.examplePath({ example: "C:\\Users\\…\\Documents", system: "wsl" }), "C:\\Users\\…\\Documents");
  assert.equal(F.examplePath({ system: "wsl" }), "C:\\Users\\…\\Documents");
  assert.equal(F.examplePath({ system: "linux" }), "~/Documents");
});

test("what the panel offers: the chooser, a confirmation, or neither", () => {
  assert.deepEqual(F.offers({ picker: true, confirm: "dialog" }), { picker: true, confirm: "dialog", manual: true, none: false });
  assert.deepEqual(F.offers({ picker: false, confirm: "terminal" }), { picker: false, confirm: "terminal", manual: true, none: false });
  assert.deepEqual(F.offers({ picker: false, confirm: null }), { picker: false, confirm: null, manual: false, none: true });
  assert.equal(F.offers({ picker: "yes", confirm: "x" }).none, true);
});

test("the number of files, bounded, in both languages", () => {
  assert.equal(F.filesText(null), null);
  assert.deepEqual(F.filesText({ n: 0, more: false }), { key: "local.fold.files.none", n: "0" });
  assert.deepEqual(F.filesText({ n: 1, more: false }), { key: "local.fold.files.one", n: "1" });
  assert.equal(F.filesText({ n: 1240, more: false }, "fr").n.replace(/\s/g, " "), "1 240");
  assert.deepEqual(F.filesText({ n: 2000, more: true }, "en"), { key: "local.fold.files.more", n: "2,000" });
});

test("calls: GET to list, the chooser's route, a JSON POST with a shortcut, DELETE by id, the page's language", async () => {
  const seen = [];
  const fetchFn = async (url, init) => {
    seen.push({ url, init });
    return { ok: true, status: 200, json: async () => ({ ok: true, folders: [{ id: "f1", name: "d" }], added: { id: "f1" } }) };
  };
  assert.deepEqual((await F.callFolders(fetchFn)).data.folders[0].name, "d");
  const picked = await F.callFolders(fetchFn, "POST", {}, "en", { pick: true });
  await F.callFolders(fetchFn, "POST", { shortcut: "documents" });
  await F.callFolders(fetchFn, "DELETE", { id: "f1" }, "fr", { keepalive: true });
  assert.equal(seen[0].url, F.FOLDERS_API);
  assert.equal(seen[0].init.method, "GET");
  assert.equal(seen[0].init.body, undefined);
  assert.equal(seen[1].url, F.PICK_API);
  assert.equal(seen[1].init.headers["Content-Type"], "application/json");
  assert.equal(seen[1].init.headers["X-Bird-Lang"], "en");
  assert.equal(picked.added.id, "f1");
  assert.deepEqual(JSON.parse(seen[2].init.body), { shortcut: "documents" });
  assert.equal(seen[3].init.method, "DELETE");
  assert.deepEqual(JSON.parse(seen[3].init.body), { id: "f1" });
  assert.equal(seen[3].init.keepalive, true); // the page may close before the undo delay ends
});

test("the person's « non » or a closed window is not an error", async () => {
  const no = await F.callFolders(reply(200, { ok: false, outcome: "denied", folders: [] }), "POST", { shortcut: "documents" });
  assert.equal(no.ok, false);
  assert.equal(no.status, "denied");
  const closed = await F.callFolders(reply(200, { ok: false, outcome: "cancelled", folders: [] }), "POST", {}, "fr", { pick: true });
  assert.equal(closed.status, "cancelled");
});

test("a refusal carries Bird local's sentence; an older Bird local or a silent one is told apart", async () => {
  const no = await F.callFolders(reply(400, { detail: { code: "secret", message: "Choisissez plutôt un dossier de documents." } }), "POST", { path: "~/.ssh" });
  assert.deepEqual(no, { ok: false, status: "refused", code: "secret", message: "Choisissez plutôt un dossier de documents." });
  const gone = await F.callFolders(reply(404, { detail: { code: "not_found", message: "plus dans la liste" } }), "DELETE", { id: "x" });
  assert.equal(gone.status, "refused");
  assert.equal((await F.callFolders(reply(409, { detail: { code: "busy", message: "déjà ouverte" } }))).code, "busy");
  assert.equal((await F.callFolders(reply(503, { detail: { code: "no_window", message: "--folder" } }))).code, "no_window");
  assert.equal((await F.callFolders(reply(404, { detail: "Not Found" }))).status, "unsupported");
  assert.equal((await F.callFolders(reply(405, null))).status, "unsupported");
  assert.equal((await F.callFolders(reply(401, { detail: { code: "pair_required" } }))).status, "down");
  assert.equal((await F.callFolders(reply(500, null))).status, "down");
  assert.equal((await F.callFolders(async () => Promise.reject(new TypeError("Failed to fetch")))).status, "down");
});

test("strings of the panel: French and English alike, the read-only promise in both, no typed path first", () => {
  const keys = (lang) => Object.keys(LOCAL_STRINGS[lang]).filter((k) => k.startsWith("local.fold."));
  assert.deepEqual(keys("fr").sort(), keys("en").sort());
  assert.ok(keys("fr").length >= 30);
  // nothing is promised: Bird reads no file yet (the secure mode, the only one that will reach the computer, is in
  // preparation), the panel and the chip say so in both languages
  assert.equal(
    LOCAL_STRINGS.fr["local.fold.lead"],
    "Choisissez à l'avance les dossiers que Bird pourra consulter en mode sécurisé. Ce mode est en préparation : aujourd'hui, Bird ne lit aucun fichier de votre ordinateur.",
  );
  assert.match(LOCAL_STRINGS.en["local.fold.lead"], /in preparation: today, Bird reads no file/);
  assert.equal(LOCAL_STRINGS.fr["local.fold.soon"], "Bientôt : Bird cherchera dans ces dossiers");
  assert.equal(LOCAL_STRINGS.en["local.fold.soon"], "Soon: Bird will search these folders");
  for (const lang of ["fr", "en"]) {
    const said = keys(lang).map((k) => LOCAL_STRINGS[lang][k]).join("\n");
    assert.doesNotMatch(said, /cherche et lise|lisibles par Bird|accessibles à Bird|Mon ordinateur/);
    assert.doesNotMatch(said, /search and read|Bird can read|My computer/);
  }
  assert.equal(LOCAL_STRINGS.fr["local.fold.pick"], "Choisir un dossier…");
  assert.equal(LOCAL_STRINGS.fr["local.fold.title"], "Mode sécurisé");
  assert.equal(LOCAL_STRINGS.fr["local.fold.beta"], "en préparation");
  assert.equal(LOCAL_STRINGS.en["local.fold.title"], "Secure mode");
  assert.equal(LOCAL_STRINGS.en["local.fold.beta"], "in preparation");
  for (const lang of ["fr", "en"]) {
    for (const k of keys(lang)) assert.ok(LOCAL_STRINGS[lang][k].trim(), `${lang} ${k}`);
    assert.ok(!Object.values(LOCAL_STRINGS[lang]).some((v) => /Indiquez le chemin|Enter the path/.test(v)));
  }
});
