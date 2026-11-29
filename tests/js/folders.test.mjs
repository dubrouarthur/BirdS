// « Mon ordinateur · bêta » in the page (folders-data.js): only with Bird local, the chip's words, the API calls (fake
// fetch: a JSON call, the page's language, refusals told apart from an older Bird local or one that does not answer),
// and the FR/EN parity of its strings. Run: node --test tests/js/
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

test("the chip counts the folders Bird can read now", () => {
  assert.equal(F.chipKey(0), null);
  assert.equal(F.chipKey(1), "local.fold.chip.one");
  assert.equal(F.chipKey(2), "local.fold.chip");
  const data = { folders: [{ available: true }, { available: false }, {}] };
  assert.equal(F.usableCount(data), 2);
  assert.equal(F.usableCount(null), 0);
  assert.equal(LOCAL_STRINGS.fr["local.fold.chip"].replace("{n}", 2), "2 dossiers");
  assert.equal(LOCAL_STRINGS.en["local.fold.chip.one"], "1 folder");
});

test("the example follows the machine (a Windows path under WSL)", () => {
  assert.equal(F.examplePath({ example: "C:\\Users\\ana\\Documents", system: "wsl" }), "C:\\Users\\ana\\Documents");
  assert.equal(F.examplePath({ system: "wsl" }), "C:\\Users\\vous\\Documents");
  assert.equal(F.examplePath({ system: "linux" }), "~/Documents");
});

test("calls: GET to list, a JSON POST / DELETE with the path, the page's language", async () => {
  const seen = [];
  const fetchFn = async (url, init) => {
    seen.push({ url, init });
    return { ok: true, status: 200, json: async () => ({ folders: [{ path: "/d", name: "d" }] }) };
  };
  assert.deepEqual((await F.callFolders(fetchFn)).data.folders[0].name, "d");
  await F.callFolders(fetchFn, "POST", "C:\\Users\\ana\\Documents", "en");
  await F.callFolders(fetchFn, "DELETE", "/d");
  assert.equal(seen[0].url, F.FOLDERS_API);
  assert.equal(seen[0].init.method, "GET");
  assert.equal(seen[0].init.body, undefined);
  assert.equal(seen[1].init.headers["Content-Type"], "application/json");
  assert.equal(seen[1].init.headers["X-Bird-Lang"], "en");
  assert.deepEqual(JSON.parse(seen[1].init.body), { path: "C:\\Users\\ana\\Documents" });
  assert.equal(seen[2].init.method, "DELETE");
  assert.deepEqual(JSON.parse(seen[2].init.body), { path: "/d" });
});

test("a refusal carries Bird local's sentence; an older Bird local or a silent one is told apart", async () => {
  const no = await F.callFolders(reply(400, { detail: { code: "secret", message: "Bird ne l'ouvre jamais." } }), "POST", "~/.ssh");
  assert.deepEqual(no, { ok: false, status: "refused", code: "secret", message: "Bird ne l'ouvre jamais." });
  const gone = await F.callFolders(reply(404, { detail: { code: "not_found", message: "pas dans la liste" } }), "DELETE", "/x");
  assert.equal(gone.status, "refused");
  assert.equal((await F.callFolders(reply(404, { detail: "Not Found" }))).status, "unsupported");
  assert.equal((await F.callFolders(reply(405, null))).status, "unsupported");
  assert.equal((await F.callFolders(reply(401, { detail: { code: "pair_required" } }))).status, "down");
  assert.equal((await F.callFolders(reply(500, null))).status, "down");
  assert.equal((await F.callFolders(async () => Promise.reject(new TypeError("Failed to fetch")))).status, "down");
});

test("strings of the panel: French and English alike, the read-only promise in both", () => {
  const keys = (lang) => Object.keys(LOCAL_STRINGS[lang]).filter((k) => k.startsWith("local.fold."));
  assert.deepEqual(keys("fr").sort(), keys("en").sort());
  assert.ok(keys("fr").length >= 20);
  assert.match(LOCAL_STRINGS.fr["local.fold.lead"], /Lecture seule/);
  assert.match(LOCAL_STRINGS.fr["local.fold.lead"], /rien ne quitte votre ordinateur/);
  assert.match(LOCAL_STRINGS.en["local.fold.lead"], /Read only/);
  assert.equal(LOCAL_STRINGS.fr["local.fold.title"], "Mon ordinateur");
});
