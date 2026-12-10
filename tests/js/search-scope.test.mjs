// Search sources and speed (« + Outils » › Recherche, search-scope-data.js): the choice kept in this browser and
// sent with a request only when it is not the default; the server checks it again (tests/test_search_scope.py).
import test from "node:test";
import assert from "node:assert/strict";
import * as S from "../../birds/web/static/search-scope-data.js";
import { CHATUX_STRINGS } from "../../birds/web/static/chatux-i18n.js";

test("search scope: normalized, stored only when not the default, sent only when chosen", () => {
  assert.deepEqual(S.normalize(null), { sources: "web", depth: "fast" });
  assert.deepEqual(S.normalize('{"sources":"academic","depth":"deep"}'), { sources: "academic", depth: "deep" });
  assert.deepEqual(S.normalize({ sources: "evil.com", depth: "max" }), { sources: "web", depth: "fast" });
  assert.deepEqual(S.normalize("{not json"), { sources: "web", depth: "fast" });
  const mem = new Map();
  const store = { get: (k) => mem.get(k) ?? null, set: (k, v) => (v === null ? mem.delete(k) : mem.set(k, v)) };
  assert.deepEqual(S.load(store), S.DEFAULT);
  S.save(store, { sources: "public", depth: "fast" });
  assert.deepEqual(S.load(store), { sources: "public", depth: "fast" });
  S.save(store, S.DEFAULT);
  assert.equal(mem.size, 0, "the default is not stored");
  assert.deepEqual(S.payload(S.DEFAULT), {});
  assert.deepEqual(S.payload({ sources: "public", depth: "deep" }), { search: { sources: "public", depth: "deep" } });
  const t = (k) => CHATUX_STRINGS.fr[k];
  assert.equal(S.label({ sources: "public", depth: "deep" }, t), "Sources publiques · Approfondi");
  const broken = {
    get: () => {
      throw new Error("blocked");
    },
    set: () => {
      throw new Error("blocked");
    },
  };
  assert.deepEqual(S.load(broken), S.DEFAULT);
  assert.deepEqual(S.save(broken, { sources: "academic" }), { sources: "academic", depth: "fast" });
});
