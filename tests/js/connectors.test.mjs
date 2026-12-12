// The chat's MCP connectors, page side (connectors-data.js, connectors-i18n.js): what this browser keeps (sealed values
// only), what a turn sends, the server's event, the card's facts, FR/EN parity. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import * as D from "../../birds/web/static/connectors-data.js";
import { CONNECTORS_STRINGS } from "../../birds/web/static/connectors-i18n.js";

const SEALED = "v1.AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-";
const rec = (over = {}) => ({
  id: "c-0123456789abcdef",
  label: "Carnet",
  url: "https://carnet.example.com/mcp",
  auth: { kind: "bearer" },
  about: { publisher: "carnet.example.com", source: "address", registry: "" },
  tools: [{ name: "search_notes", title: "Chercher", read_only: true }],
  sealed: SEALED,
  ...over,
});

function fakeStorage() {
  const m = new Map();
  return {
    getItem: (k) => (m.has(k) ? m.get(k) : null),
    setItem: (k, v) => m.set(k, String(v)),
    removeItem: (k) => m.delete(k),
    raw: m,
  };
}

test("strings: French and English have the same keys, none empty", () => {
  const fr = Object.keys(CONNECTORS_STRINGS.fr).sort();
  const en = Object.keys(CONNECTORS_STRINGS.en).sort();
  assert.deepEqual(fr, en);
  for (const lang of ["fr", "en"])
    for (const [k, v] of Object.entries(CONNECTORS_STRINGS[lang])) {
      assert.ok(k.startsWith("cn."), k);
      assert.ok(v.trim().length > 0, `${lang} ${k}`);
    }
  // the same placeholders on both sides
  for (const k of fr) {
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(CONNECTORS_STRINGS.fr[k]), vars(CONNECTORS_STRINGS.en[k]), k);
  }
});

test("a record is kept only when it is one: https, a Bird id, a sealed value or none", () => {
  assert.deepEqual(D.cleanRecord(rec()).sealed, SEALED);
  assert.equal(D.cleanRecord(rec({ url: "http://carnet.example.com/mcp" })), null);
  assert.equal(D.cleanRecord(rec({ id: "../x" })), null);
  assert.equal(D.cleanRecord(rec({ auth: { kind: "header", header: "X Api" } })), null);
  assert.equal(D.cleanRecord(rec({ auth: { kind: "basic" } })).auth.kind, "none");
  assert.equal(D.cleanRecord(rec({ sealed: "my-token <script>" })).sealed, undefined); // never a token in clear
  assert.equal(D.cleanRecord(rec({ label: "" })).label, "carnet.example.com");
});

test("this browser's list: upsert by id, remove, at most 20, storage off is harmless", () => {
  const st = fakeStorage();
  let list = D.upsert([], rec());
  list = D.upsert(list, rec({ label: "Carnet 2" }));
  assert.equal(list.length, 1);
  assert.equal(list[0].label, "Carnet 2");
  D.writeLocal(st, list);
  assert.equal(D.readLocal(st)[0].label, "Carnet 2");
  D.writeLocal(st, D.without(D.readLocal(st), "c-0123456789abcdef"));
  assert.equal(st.getItem(D.KEY), null);
  const many = Array.from({ length: 25 }, (_, i) => rec({ id: `c-${String(i).padStart(16, "0")}` }));
  assert.equal(D.writeLocal(st, many).length, 20);
  st.setItem(D.KEY, "{not json");
  assert.deepEqual(D.readLocal(st), []);
  const broken = { getItem: () => { throw new Error("off"); }, setItem: () => { throw new Error("off"); } }; // prettier-ignore
  assert.deepEqual(D.readLocal(broken), []);
  assert.equal(D.writeLocal(broken, [rec()]), null);
  assert.equal(D.writeLocal(null, []), null);
});

test("a turn sends the account's connectors, or this browser's, or nothing", () => {
  const st = fakeStorage();
  assert.deepEqual(D.payload({ owner: null, local: [], count: 0 }), {});
  assert.deepEqual(D.payload({ owner: null, local: [rec()], count: 0 }), { connectors: { items: [rec()] } });
  assert.deepEqual(D.payload({ owner: "a@x.fr", local: [], count: 0 }), {}); // no list call on every turn for nothing
  D.setAccountCount(st, "a@x.fr", 2);
  assert.equal(D.accountCount(st, "a@x.fr"), 2);
  assert.equal(D.accountCount(st, "b@x.fr"), 0); // someone else on a shared computer
  assert.deepEqual(D.payload({ owner: "a@x.fr", local: [], count: D.accountCount(st, "a@x.fr") }), { connectors: { account: true } });
});

test("the server's event: labels for the steps, a refreshed sealed value kept, who was away", () => {
  const next = "v1.NewSealedValue_0123456789abcdefghij";
  const got = D.applyEvent([rec()], {
    type: "connectors",
    tools: { "mcp_carnet__search_notes": "Chercher · Carnet", "bad name!": "x" },
    sealed: { "c-0123456789abcdef": next, "c-ffffffffffffffff": next },
    unavailable: ["Agenda"],
    expired: [],
  });
  assert.equal(got.changed, true);
  assert.equal(got.list[0].sealed, next);
  assert.deepEqual(Object.keys(got.labels), ["mcp_carnet__search_notes"]);
  assert.deepEqual(got.unavailable, ["Agenda"]);
  assert.equal(D.applyEvent([rec()], { sealed: { "c-0123456789abcdef": "not sealed!" } }).changed, false);
});

test("the card: candidates checked again, their state, access and tools lines", () => {
  const w = {
    type: "connector",
    mode: "add",
    candidates: [
      { name: "Context7", publisher: "Upstash", host: "mcp.context7.com", url: "https://mcp.context7.com/mcp", auth: "none",
        optional_token: true, source: "bird", verified: "2026-12-09", tools: 2, read_only: 2, token: "signed" },
      { name: "Acme", host: "acme.example", url: "https://acme.example/mcp", auth: "oauth", source: "registry", linked: true,
        docs: "javascript:alert(1)" },
      { refused: true, host: "10.0.0.1", why: "Adresse privée" },
    ],
  }; // prettier-ignore
  const [a, b, c] = D.candidates(w);
  assert.equal(a.state, "ready");
  assert.equal(D.authKey(a), "cn.auth.optional");
  assert.deepEqual(D.toolsKey(a), ["cn.tools.ro", { n: 2 }]);
  assert.deepEqual(D.toolsKey({ tools: 3, readOnly: 2 }, true), ["cn.tools.mixed", { n: 3, ro: 2 }]);
  assert.deepEqual(D.toolsKey({ tools: 3, readOnly: 2 }), ["cn.tools.mixed", { n: 3, ro: 2 }]);
  assert.deepEqual(D.toolsKey({ tools: 1, readOnly: 1 }), ["cn.tools.single", { n: 1 }]);
  assert.deepEqual(D.toolsKey({ tools: 1, readOnly: 2 }), ["cn.tools.one", { n: 1 }]);
  assert.deepEqual(D.toolsKey({ tools: 0, readOnly: 0 }, true), ["cn.tools.n", { n: 0 }]);
  assert.deepEqual(D.sourceKey(a), ["cn.source.bird", { date: "2026-12-09" }]);
  assert.equal(b.state, "linked");
  assert.equal(b.docs, ""); // only an https link
  assert.deepEqual(D.toolsKey(b), ["cn.tools.later", {}]);
  assert.equal(c.state, "refused");
  assert.equal(D.modeOf(w), "add");
  assert.equal(D.modeOf({ suggest: true }), "suggest");
  assert.equal(D.modeOf({ mode: "remove" }), "remove");
  for (const k of [D.authKey(a), D.authKey(b), "cn.tools.ro", "cn.source.bird", "cn.source.registry", "cn.source.address"])
    assert.ok(CONNECTORS_STRINGS.fr[k] && CONNECTORS_STRINGS.en[k], k);
});

test("the card as text names services and addresses, never a token", () => {
  const tr = (k, v = {}) => String(CONNECTORS_STRINGS.fr[k] || k).replace(/\{(\w+)\}/g, (_, x) => v[x] ?? "");
  const w = { type: "connector", mode: "add", candidates: [{ name: "Context7", host: "mcp.context7.com", url: "https://mcp.context7.com/mcp", auth: "none", token: "SIGNED-TOKEN" }] };
  const text = D.connectorText(w, tr);
  assert.match(text, /Context7/);
  assert.match(text, /mcp\.context7\.com/);
  assert.doesNotMatch(text, /SIGNED-TOKEN/);
  const list = D.connectorText({ type: "connector", mode: "list", mine: [{ id: "c-0123456789abcdef", label: "Carnet", host: "carnet.example.com", auth: "bearer" }] }, tr, true);
  assert.match(list, /^\*\*Mes connecteurs\*\*\n- Carnet \(carnet\.example\.com\)$/);
});

test("the authorization tab's record: an account marker or a clean record, else nothing", () => {
  assert.deepEqual(D.doneRecord(JSON.stringify({ id: "c-0123456789abcdef", account: true })), { id: "c-0123456789abcdef", account: true });
  assert.equal(D.doneRecord(JSON.stringify(rec())).sealed, SEALED);
  assert.equal(D.doneRecord("<script>"), null);
  assert.equal(D.doneRecord(JSON.stringify({ id: "x", account: true })), null);
});
