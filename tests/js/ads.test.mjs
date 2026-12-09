// Bird Ads, page side (birds/web/static/ads.js, the « Annonces » tab of birds/web/admin/admin.js): FR/EN parity,
// the conversation's pace, when the page asks, what it accepts from the server.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import * as A from "../../birds/web/static/ads.js";
import { adErrorKey, adNext, adRate, parseKeywords } from "../../birds/web/admin/admin.js";
import { ADMIN_STRINGS } from "../../birds/web/admin/admin-i18n.js";

test("French and English say the same things on the card", () => {
  assert.deepEqual(Object.keys(A.ADS_STRINGS.fr).sort(), Object.keys(A.ADS_STRINGS.en).sort());
  for (const lang of ["fr", "en"]) for (const [k, v] of Object.entries(A.ADS_STRINGS[lang])) assert.ok(v.trim(), `${lang} ${k}`);
  assert.equal(A.ADS_STRINGS.fr.tag, "Sponsorisé");
  assert.equal(A.ADS_STRINGS.en.tag, "Sponsored");
  assert.equal(A.ADS_STRINGS.fr.why, "Pourquoi cette annonce ?");
});

test("the pace: one ad every three answers, four per conversation", () => {
  const cfg = { gap: 3, max: 4 };
  assert.equal(A.paced(cfg, 1, { shown: 0, last: 0 }), true);
  assert.equal(A.paced(cfg, 2, { shown: 1, last: 1 }), false); // never two answers in a row
  assert.equal(A.paced(cfg, 3, { shown: 1, last: 1 }), false);
  assert.equal(A.paced(cfg, 4, { shown: 1, last: 1 }), true);
  assert.equal(A.paced(cfg, 40, { shown: 4, last: 10 }), false);
  assert.equal(A.paced(null, 1, null), false); // the deployment offers no ads
});

test("the page asks only for a plain finished answer of the hosted model", () => {
  const cfg = { gap: 3, max: 4 };
  const turn = { role: "assistant", status: "done", answer: { content: "…" }, mode: "server" };
  assert.equal(A.asks(cfg, turn), true);
  assert.equal(A.asks(cfg, { ...turn, mode: "demo" }), true); // the server refuses unless BIRD_ADS_DEMO
  assert.equal(A.asks(cfg, turn, { temp: true }), false); // a temporary chat
  for (const change of [{ mode: "local" }, { mode: "user" }, { studio: { name: "Agent" } }, { status: "error" }, { status: "stopped" },
    { status: "running" }, { crew: {} }, { answer: null }, { role: "user" }])
    assert.equal(A.asks(cfg, { ...turn, ...change }), false, JSON.stringify(change));
  assert.equal(A.asks(null, turn), false);
});

test("only the current message is sent, with the answer's rank", () => {
  const turns = [
    { role: "user", content: "Un secret d'hier" }, { role: "assistant", id: "a" },
    { role: "user", content: "caché", hidden: true },
    { role: "user", content: "Quel vélo ?" }, { role: "assistant", id: "b" },
  ];
  assert.deepEqual(A.context(turns, turns[4]), { message: "Quel vélo ?", answers: 2 });
  assert.deepEqual(A.context(turns, turns[1]), { message: "Un secret d'hier", answers: 1 });
  assert.equal(A.context(turns, { role: "assistant" }), null);
  assert.equal(A.context([{ role: "assistant", id: "x" }], { role: "assistant" }), null);
});

test("a card takes plain strings and only the server's own redirect as a link", () => {
  const ad = { advertiser: "Cycles Hirondelle", title: "Le vélo", text: "Essai.", host: "example.org", token: "abc.def", go: "/api/ads/go?t=abc.def" };
  assert.deepEqual(A.cleanAd({ ...ad, extra: "<script>" }), ad);
  for (const go of ["https://evil.example/", "//evil.example", "javascript:alert(1)", "/api/ads/go?t=abc&u=https://evil.example", "/elsewhere"])
    assert.equal(A.cleanAd({ ...ad, go }), null, go);
  assert.equal(A.cleanAd({ ...ad, title: 12 }), null);
  assert.equal(A.cleanAd({ ...ad, advertiser: "" }), null); // an ad always names its advertiser
  assert.equal(A.cleanAd(null), null);
});

test("the console: keywords, next statuses, click rate, error sentences", () => {
  assert.deepEqual(parseKeywords(" vélo électrique, vélo ;VAE\nvélo ,, "), ["vélo électrique", "vélo", "VAE"]);
  assert.deepEqual(adNext("pending"), ["active", "rejected"]);
  assert.deepEqual(adNext("active"), ["paused"]);
  assert.deepEqual(adNext("paused"), ["active", "rejected"]);
  assert.deepEqual(adNext("rejected"), ["pending"]);
  assert.deepEqual(adNext("???"), []);
  assert.equal(adRate({ views: 0, clicks: 0 }), "—");
  assert.match(adRate({ views: 200, clicks: 19 }, "fr"), /^9,5\s%$/);
  assert.equal(adRate({ views: 200, clicks: 19 }, "en"), "9.5%");
  assert.equal(adErrorKey(422, "sensitive_keyword"), "ads.err.sensitive_keyword");
  assert.equal(adErrorKey(503, "no_database"), "err.db");
  for (const lang of ["fr", "en"]) {
    for (const s of ["pending", "active", "paused", "rejected"])
      for (const k of [`ads.status.${s}`, `ads.to.${s}`, `ads.to.${s}.aria`, `ads.done.${s}`]) assert.ok(ADMIN_STRINGS[lang][k], `${lang} ${k}`);
    for (const k of ["both", "fr", "en"]) assert.ok(ADMIN_STRINGS[lang][`ads.lang.${k}`]);
    for (const k of ["bad_advertiser", "bad_title", "bad_text", "bad_url", "bad_keywords", "sensitive_keyword", "bad_credits"]) assert.ok(ADMIN_STRINGS[lang][`ads.err.${k}`]);
  }
});
