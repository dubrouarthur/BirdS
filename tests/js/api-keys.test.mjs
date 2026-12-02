// « Clés API » in Réglages, page side (api-keys-data.js, api-keys-i18n.js): the panel's states from the server's
// answer, key states, FR/EN parity, never a price. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import * as D from "../../birds/web/static/api-keys-data.js";
import { API_KEYS_STRINGS } from "../../birds/web/static/api-keys-i18n.js";

test("the panel's view follows the server", () => {
  assert.deepEqual(D.panelView(404, null), { view: "hidden" });
  assert.deepEqual(D.panelView(401, null), { view: "signed_out" });
  assert.deepEqual(D.panelView(503, null), { view: "down" });
  assert.deepEqual(D.panelView(200, { beta: "none" }), { view: "none" });
  assert.deepEqual(D.panelView(200, { beta: "requested" }), { view: "requested" });
  const v = D.panelView(200, { beta: "enabled", balance: 997.6, keys: [{ prefix: "bird_sk_live_Ab3x" }, { x: 1 }],
    ledger: [{ delta: 1000, reason: "grant" }], docs_url: "/a-propos/documents" });  // prettier-ignore
  assert.equal(v.view, "enabled");
  assert.equal(v.balance, 997);
  assert.equal(v.keys.length, 1);
  assert.equal(v.docs, "/a-propos/documents");
  assert.equal(D.panelView(200, { beta: "enabled", docs_url: "https://evil.test" }).docs, null);
});

test("a kept answer is drawn only for the person it was asked for, a signed-out one never", () => {
  const enabled = { view: "enabled", balance: 12500, keys: [], ledger: [] };
  assert.equal(D.keepView(null, null, null), false); // nothing asked yet
  assert.equal(D.keepView(enabled, "a@x.fr", "a@x.fr"), true);
  assert.equal(D.keepView(enabled, "a@x.fr", null), false); // signed out on a shared computer: never her balance
  assert.equal(D.keepView(enabled, "a@x.fr", "b@x.fr"), false); // someone else signed in
  assert.equal(D.keepView({ view: "signed_out" }, null, null), false); // asked again each time: a sign-in shows at once
  assert.equal(D.keepView({ view: "signed_out" }, null, "a@x.fr"), false);
  assert.equal(D.keepView({ view: "none" }, "a@x.fr", "a@x.fr"), true);
  assert.equal(D.keepView({ view: "hidden" }, null, undefined), true);
});

test("key states and order", () => {
  const now = Date.parse("2026-12-02T10:00:00Z");
  assert.equal(D.keyState({}, now), "active");
  assert.equal(D.keyState({ revoked_at: "2026-12-01" }, now), "revoked");
  assert.equal(D.keyState({ expires_at: "2026-12-01T00:00:00Z" }, now), "expired");
  assert.equal(D.keyState({ expires_at: "2027-01-01T00:00:00Z" }, now), "active");
  const keys = [
    { prefix: "a", revoked_at: "x", created_at: "2026-12-02" },
    { prefix: "b", created_at: "2026-11-01" },
    { prefix: "c", created_at: "2026-12-01" },
  ];
  assert.deepEqual(D.sortKeys(keys, now).map((k) => k.prefix), ["c", "b", "a"]);
});

test("deltas and error codes", () => {
  assert.equal(D.fmtDelta(1000, "en"), "+1,000");
  assert.equal(D.fmtDelta(-12, "fr"), "−12");
  assert.equal(D.fmtDelta(0), "0");
  assert.equal(D.errorCode({ detail: { code: "too_many_keys" } }), "too_many_keys");
  assert.equal(D.errorCode({ detail: { code: "<script>" } }), "");
});

test("FR/EN parity, the beta wording, no price", () => {
  const fr = Object.keys(API_KEYS_STRINGS.fr).sort();
  assert.deepEqual(Object.keys(API_KEYS_STRINGS.en).sort(), fr);
  for (const lang of ["fr", "en"])
    for (const [k, v] of Object.entries(API_KEYS_STRINGS[lang])) {
      assert.ok(v.trim(), k);
      assert.doesNotMatch(v, /€|\$|\beur\b|\bprix\b|\bprice\b/i, `${lang} ${k}`);
    }
  assert.equal(API_KEYS_STRINGS.fr["apikeys.title"], "Mode API · bêta sur invitation");
  assert.equal(API_KEYS_STRINGS.fr["apikeys.pricing"], "tarif bêta, susceptible d'évoluer");
  assert.equal(API_KEYS_STRINGS.fr["apikeys.request"], "Demander l'accès");
  assert.match(API_KEYS_STRINGS.fr["apikeys.shown.warn"], /plus jamais affichée.*jamais dans une page web/);
});
