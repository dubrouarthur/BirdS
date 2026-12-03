// « Bird API » console, page side (api-console-data.js, api-console-i18n.js): the views from the server's answer, the
// filters that may leave the page, the overview's figures, the readable ledger, the call log's metadata only, the
// quick-start snippets (the person's base URL, a placeholder key, valid shapes), FR/EN parity, never a price.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import * as D from "../../birds/web/static/api-console-data.js";
import { API_CONSOLE_STRINGS } from "../../birds/web/static/api-console-i18n.js";
import { API_KEYS_STRINGS } from "../../birds/web/static/api-keys-i18n.js";

const BASE = "https://bird.example/api/v1";

test("the console's view follows the server, links stay same-origin", () => {
  assert.deepEqual(D.consoleView(404, null), { view: "hidden" });
  assert.deepEqual(D.consoleView(401, null), { view: "signed_out" });
  assert.deepEqual(D.consoleView(0, null), { view: "down" });
  const none = D.consoleView(200, { beta: "none", base_url: BASE, docs_url: "/a-propos/documents", openapi_url: "//evil.test/x" });
  assert.equal(none.view, "none");
  assert.equal(none.base, BASE);
  assert.equal(none.docs, "/a-propos/documents");
  assert.equal(none.openapi, null);
  assert.equal(D.consoleView(200, { beta: "requested" }).view, "requested");
  assert.equal(D.consoleView(200, { beta: "none", base_url: 'https://x"/api/v1' }).base, "https://<app>/api/v1");
  const on = D.consoleView(200, { beta: "enabled", balance: 12.9, keys: [{ prefix: "bird_sk_live_Ab3x" }, null],
    examples: { chat: 3, extract: 9, ask: 5, ocr: 4, x: 1 }, samples: { chat: 2, extract: 0, shell: 9 } });  // prettier-ignore
  assert.equal(on.view, "enabled");
  assert.equal(on.balance, 12);
  assert.equal(on.keys.length, 1);
  assert.deepEqual(on.examples, { chat: 3, extract: 9, ask: 5, ocr: 4 });
  assert.deepEqual(on.samples, { chat: 2 });
});

test("only a key id, a known route and a known period ever leave the page", () => {
  assert.equal(D.query({}), "");
  assert.equal(D.query({ key: "' or 1=1", route: "admin", days: 3 }), "");
  const id = "7aac9026-d281-40b1-b4bc-8da4b9e6f702";
  assert.equal(D.query({ key: id, route: "documents.ask", days: 30 }), `?days=30&key=${id}&route=documents.ask`);
  assert.equal(D.query({ before: 42, limit: 500 }), "?before=42&limit=100");
  assert.equal(D.query({ before: -1 }), "");
});

test("overview figures: windows, error rate, p50, a day series", () => {
  const u = D.overview({
    windows: { today: { calls: 2, errors: 1, credits: 5 }, d7: { calls: 4, errors: 1, credits: 9 }, d30: { calls: 8, errors: 2, credits: 20 } },
    p50_ms: 1234.4,
    days: [{ day: "2026-12-01", calls: 1, errors: 0, credits: 4 }, { day: "bad", calls: 9 }, { day: "2026-12-02", calls: 2, errors: 1, credits: 5 }],
    routes: ["run", "drop"],
  });  // prettier-ignore
  assert.equal(u.today.credits, 5);
  assert.equal(u.errorRate, 0.25);
  assert.equal(u.p50, 1234);
  assert.equal(u.days.length, 2);
  assert.deepEqual(u.routes, ["run"]);
  assert.equal(D.overview({}).errorRate, null);
  assert.equal(D.overview({}).p50, null);
  const b = D.bars(u.days);
  assert.equal(b.max, 5);
  assert.deepEqual(b.items.map((x) => x.ratio), [0.8, 1]);
  assert.equal(D.bars([{ credits: 0 }]).items[0].ratio, 0);
});

test("formats: durations, rates, statuses, units", () => {
  assert.equal(D.fmtMs(840, "fr"), "840 ms");
  assert.equal(D.fmtMs(1250, "en"), "1.3 s");
  assert.equal(D.fmtMs(1250, "fr"), "1,3 s");
  assert.equal(D.fmtMs(NaN), "—");
  assert.equal(D.fmtRate(null), "—");
  assert.equal(D.fmtRate(0.025, "en"), "2.5%");
  assert.deepEqual([200, 402, 429, 500, 503].map(D.statusKind), ["ok", "client", "client", "server", "server"]);
  assert.deepEqual(D.units({ pages: 3, ocr_pages: 0, images: 1 }), [["pages", 3], ["images", 1]]);
});

test("the call log keeps the metadata fields only", () => {
  const page = D.callRows({
    rows: [
      { id: 9, at: "2026-12-02T10:00:00Z", ref: "req_x", route: "documents.extract", status: 200, credits: 4, ms: 900,
        level: "faucon", key_prefix: "bird_sk_live_Ab3x", mode: "live", pages: 3, ocr_pages: 1, images: 0,
        content: "secret", file: "bilan.pdf", metadata: { a: 1 } },
      { id: 8, route: "evil" },
    ],
    next: 9,
  });  // prettier-ignore
  assert.equal(page.rows.length, 1);
  assert.deepEqual(Object.keys(page.rows[0]).sort(),
    ["at", "credits", "id", "images", "key_prefix", "level", "mode", "ms", "ocr_pages", "pages", "ref", "route", "status"]);  // prettier-ignore
  assert.equal(page.next, 9);
  assert.equal(D.callRows({ rows: "x", next: "1" }).next, null);
});

test("the ledger reads as calls with their net cost, grants apart", () => {
  const rows = D.readableLedger([
    { at: "t3", delta: 7, reason: "settle_refund", ref: "req_a" },
    { at: "t2", delta: -10, reason: "hold", ref: "req_a", key_prefix: "bird_sk_live_Ab3x" },
    { at: "t1", delta: -6, reason: "hold", ref: "req_b" },
    { at: "t0", delta: 1000, reason: "grant", ref: "admin:1", note: "pilote" },
    { at: "t", delta: 6, reason: "settle_refund", ref: "req_c", note: "stale" },
  ]);
  assert.equal(rows.length, 4);
  assert.deepEqual({ ...rows[0] }, { kind: "call", ref: "req_a", at: "t2", held: 10, back: 7, settled: true,
    key_prefix: "bird_sk_live_Ab3x", stale: false, net: 3 });  // prettier-ignore
  assert.equal(rows[1].settled, false);
  assert.equal(rows[1].net, 6);
  assert.deepEqual([rows[2].kind, rows[2].delta, rows[2].note], ["grant", 1000, "pilote"]);
  assert.equal(rows[3].stale, true);
});

test("a key's daily cap", () => {
  assert.equal(D.capOf({ daily_cap: null }), null);
  assert.deepEqual(D.capOf({ daily_cap: 500, spent_today: 125 }), { cap: 500, spent: 125, ratio: 0.25 });
  assert.equal(D.capOf({ daily_cap: 10, spent_today: 40 }).ratio, 1);
});

test("snippets: the person's base URL, the key from the environment, every route and language", () => {
  for (const ex of D.EXAMPLES)
    for (const lang of D.LANGS) {
      const code = D.snippet(ex, lang, BASE, "fr");
      assert.ok(code.includes(BASE), `${ex}/${lang} has the base URL`);
      assert.ok(code.includes("BIRD_API_KEY"), `${ex}/${lang} reads the key from the environment`);
      assert.ok(!/bird_sk_(live|test)_[A-Za-z0-9_-]{10,}/.test(code), "never a real-looking key");
      if (ex !== "chat") assert.ok(code.includes(".pdf"), "a file is sent");
    }
  const curl = D.snippet("extract", "curl", BASE);
  const json = curl.slice(curl.indexOf("-d '") + 4).replace(/'$/, "").replace(`"'"$(base64 < facture.pdf | tr -d '\\n')"'"`, '"QQ=="');
  const body = JSON.parse(json);
  assert.equal(body.schema.type, "object");
  assert.equal(body.files[0].name, "facture.pdf");
  assert.ok(D.snippet("chat", "python", BASE).includes(`base_url="${BASE}"`));
  assert.ok(D.snippet("ask", "javascript", BASE, "en").includes("What is the total"));
  for (const ex of D.EXAMPLES) assert.ok(JSON.parse(D.excerpt(ex).replace(/…/g, "x")));
  assert.equal(D.exampleRoute("ocr"), "/api/v1/documents/ocr");
});

test("the playground's answer and refused codes", () => {
  const chat = D.tryResult({ choices: [{ message: { content: "Bonjour" } }], bird: { id: "run_1", credits: { charged: 2, balance: 98 } } });
  assert.deepEqual([chat.text, chat.charged, chat.balance, chat.id], ["Bonjour", 2, 98, "run_1"]);
  const ext = D.tryResult({ object: "document.extract", id: "ext_1", data: { numero: "F-1" }, credits: { charged: 3 } });
  assert.ok(ext.text.includes("F-1"));
  assert.equal(D.tryResult(null), null);
  assert.equal(D.errorCode({ error: { code: "insufficient_credits" } }), "insufficient_credits");
  assert.equal(D.errorCode({ detail: { code: "no_confirm" } }), "no_confirm");
  assert.equal(D.errorCode({ detail: { code: "<script>" } }), "");
});

test("FR/EN parity, every code has its sentence, no price", () => {
  const fr = Object.keys(API_CONSOLE_STRINGS.fr).sort();
  assert.deepEqual(fr, Object.keys(API_CONSOLE_STRINGS.en).sort());
  assert.deepEqual(Object.keys(API_KEYS_STRINGS.fr).sort(), Object.keys(API_KEYS_STRINGS.en).sort());
  for (const r of D.ROUTES) assert.ok(API_CONSOLE_STRINGS.fr[`apic.route.${r}`], r);
  for (const tab of D.TABS) assert.ok(API_CONSOLE_STRINGS.en[`apic.tab.${tab}`], tab);
  for (const ex of D.EXAMPLES) assert.ok(API_CONSOLE_STRINGS.fr[`apic.ex.${ex}.text`], ex);
  for (const lang of ["fr", "en"])
    for (const [k, v] of Object.entries(API_CONSOLE_STRINGS[lang])) assert.ok(!/€|\$\d|EUR|USD/.test(v), `${lang} ${k} names a price`);
});

test("the API open without accounts: no menu entry, a true line with the documentation, no 404 call (audit 4)", () => {
  assert.equal(D.navShown({ api: { enabled: true }, accounts: false }), false);
  assert.equal(D.navShown({ api: { enabled: true }, accounts: true }), true);
  assert.equal(D.navShown({ api: { enabled: false }, accounts: true }), false);
  assert.deepEqual(D.healthView({ api: { enabled: true }, accounts: false, site_url: "/a-propos/" }),
    { view: "no_accounts", docs: "/a-propos/documents", openapi: "/a-propos/assets/bird-api-openapi.json" });
  assert.deepEqual(D.healthView({ api: { enabled: true }, accounts: false, site_url: null }), { view: "no_accounts", docs: null, openapi: null });
  assert.equal(D.healthView({ api: { enabled: true }, accounts: true }), null);
  assert.equal(D.healthView({ api: { enabled: false }, accounts: false }), null);
  assert.equal(D.healthView(null), null);
});

test("the balance says what it buys at least, at the extraction hold (audit 4)", () => {
  assert.equal(D.atLeastCalls(1000, 120), 8);
  assert.equal(D.atLeastCalls(120, 120), 1);
  assert.equal(D.atLeastCalls(50, 120), null);
  assert.equal(D.atLeastCalls(1000, 0), null);
  assert.equal(D.atLeastCalls(null, null), null);
});
