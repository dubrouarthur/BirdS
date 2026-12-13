// The connector library of Bird AI Studio, page side (studio-connectors-data.js, studio-connectors-i18n.js): search
// and categories, badges, what a listing allows, the tools pre-checked under the 8-tool cap, the prompt-size
// estimate, the saved server's shape, links, FR/EN parity. Run on the real catalogue (connectors.json).
// Run: node --test tests/js/studio-connectors.test.mjs
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { markKey } from "../../birds/web/static/connector-marks.js";
import * as C from "../../birds/web/static/studio-connectors-data.js";
import { CONNECTOR_STRINGS } from "../../birds/web/static/studio-connectors-i18n.js";
import * as D from "../../birds/web/static/studio-data.js";
import { STUDIO_STRINGS } from "../../birds/web/static/studio-i18n.js";

const CAT = JSON.parse(readFileSync(new URL("../../birds/web/studio/connectors.json", import.meta.url), "utf8"));
const byId = (id) => CAT.connectors.find((c) => c.id === id);
const tool = (name, read, extra = {}) => ({ name, title: name, description: `Outil ${name}`, input_schema: { type: "object", properties: { q: { type: "string", description: "x".repeat(300) } } }, read_only: read, destructive: false, supported: true, why: "", ...extra });

test("strings: same keys in French and English, none empty, none shared with the page's dictionary", () => {
  assert.deepEqual(Object.keys(CONNECTOR_STRINGS.fr).sort(), Object.keys(CONNECTOR_STRINGS.en).sort());
  for (const lang of ["fr", "en"])
    for (const [k, v] of Object.entries(CONNECTOR_STRINGS[lang])) {
      assert.ok(k.startsWith("studio.lib.") || k.startsWith("studio.err."), k);
      assert.ok(v.trim(), `${lang} ${k}`);
      assert.ok(!/\w\(s\)/.test(v), `${lang} ${k}: no « (s) » plural`);
      assert.ok(!(k in STUDIO_STRINGS[lang]), `${k} is defined twice`);
    }
  // every counted sentence has its singular, every badge and permission its wording
  for (const key of ["studio.lib.count", "studio.lib.perm.all_read", "studio.lib.perm.mixed", "studio.lib.sheet.cost", "studio.lib.sheet.cost.agent", "studio.lib.sheet.add_to_agent"])
    for (const lang of ["fr", "en"]) assert.ok(CONNECTOR_STRINGS[lang][`${key}.one`], `${lang} ${key}.one`);
  for (const code of ["free", "token", "readonly", "soon"]) assert.ok(CONNECTOR_STRINGS.fr[`studio.lib.badge.${code}`], code);
  for (const kind of ["all_read", "mixed", "no_read", "soon"]) assert.ok(CONNECTOR_STRINGS.en[`studio.lib.perm.${kind}`], kind);
  // the switch and the buttons of the tab are with the page (drawn before this module loads)
  for (const key of ["studio.lib.title", "studio.lib.tab.mine", "studio.lib.tab.library", "studio.lib.by_url", "studio.lib.browse", "studio.lib.open"])
    for (const lang of ["fr", "en"]) assert.ok(STUDIO_STRINGS[lang][key], `${lang} ${key}`);
});

test("search: every word must match, accents and case ignored, name, publisher, description and category", () => {
  const ids = (opts) => C.filterConnectors(CAT, opts).map((c) => c.id);
  assert.equal(ids({}).length, CAT.connectors.length);
  assert.deepEqual(ids({ query: "CONTEXT7" }), ["context7"]);
  assert.deepEqual(ids({ query: "upstash" }), ["context7"]); // the publisher
  assert.ok(ids({ query: "depot" }).includes("deepwiki")); // « dépôt » without its accents
  assert.deepEqual(ids({ query: "repository", lang: "en" }).includes("deepwiki"), true);
  assert.deepEqual(ids({ query: "depot", lang: "en" }).includes("deepwiki"), false); // the other language is not searched
  assert.ok(ids({ query: "paiement" }).includes("stripe")); // the category's label
  assert.deepEqual(ids({ query: "documentation cloudflare" }), ["cloudflare-docs"]); // both words
  assert.deepEqual(ids({ query: "zzzz" }), []);
  assert.deepEqual(ids({ category: "documentation" }), CAT.connectors.filter((c) => c.category === "documentation").map((c) => c.id));
  assert.deepEqual(ids({ category: "documentation", query: "wiki" }).sort(), ["deepwiki", "wikimedia-docs"]);
  assert.deepEqual(ids({ query: "Notion", access: "free" }), ["notion-docs"]);
  assert.deepEqual(C.filterConnectors(null, { query: "x" }), []);
});

test("a task can match a service by example, access filters combine with the query", () => {
  const cat = { connectors: [byId("notion"), byId("github"), byId("context7")] };
  for (const lang of ["fr", "en"]) {
    const query = byId("notion").example[lang];
    assert.deepEqual(C.filterConnectors(cat, { query, lang }), [byId("notion")]);
    assert.deepEqual(C.filterConnectors(cat, { query, lang, access: "studio" }), []);
    assert.deepEqual(C.filterConnectors(cat, { access: "studio" }), [byId("github"), byId("context7")]);
    assert.deepEqual(C.filterConnectors(cat, { access: "free" }), [byId("context7")]);
  }
});

test("permissions follow the tools just returned, including a change since review", () => {
  assert.deepEqual(C.badgesOf(byId("context7"), [tool("create_note", false)]), ["free"]);
  assert.deepEqual(C.badgesOf(byId("context7"), []), ["free"]);
  assert.deepEqual(C.badgesOf(byId("github"), [tool("read", true)]), ["token", "readonly"]);
});

test("categories: only those with an entry are offered, in the catalogue's order, in the person's language", () => {
  const shown = C.categoriesOf({ ...CAT, categories: [...CAT.categories, { id: "unused" }] }).map((c) => c.id);
  assert.ok(!shown.includes("unused"));
  assert.deepEqual(shown, ["productivity", "scheduling", "communication", "files", "design", "collaboration", "business", "analysis", "public-data", "development", "platforms", "documentation"]);
  assert.equal(C.categoryLabel(CAT, "scheduling", "fr"), "Agenda et réunions");
  assert.equal(C.categoryLabel(CAT, "scheduling", "en"), "Calendar and meetings");
  assert.equal(C.categoryLabel(CAT, "nope", "fr"), "");
});

test("badges: « sans compte », « jeton », « lecture seule » only when every verified tool was read-only, « bientôt » alone", () => {
  assert.deepEqual(C.badgesOf(byId("context7")), ["free", "readonly"]);
  assert.deepEqual(C.badgesOf(byId("cloudflare-docs")), ["free", "readonly"]);
  assert.deepEqual(C.badgesOf(byId("deepwiki")), ["free"]); // its tools do not declare themselves read-only
  assert.deepEqual(C.badgesOf(byId("huggingface")), ["free", "readonly"]); // all three tools listed anonymously
  assert.deepEqual(C.badgesOf(byId("langchain-docs")), ["free"]); // two of three
  assert.deepEqual(C.badgesOf(byId("github")), ["token"]);
  for (const id of ["notion", "linear", "sentry", "stripe"]) assert.deepEqual(C.badgesOf(byId(id)), ["soon"]);
  assert.equal(C.needsToken(byId("github")), true);
  assert.equal(C.needsToken(byId("huggingface")), false);
  assert.equal(C.optionalToken(byId("huggingface")), true);
  assert.equal(C.optionalToken(byId("deepwiki")), false);
  assert.equal(C.isSoon(byId("notion")), true);
});

test("a connector is saved as an ordinary server: the pasted-URL shape, a token as Bearer, never a secret in it", () => {
  assert.deepEqual(C.serverFor(byId("context7"), "srv_abcdef"), { id: "srv_abcdef", label: "Context7", url: "https://mcp.context7.com/mcp", auth: { kind: "none" }, tools: [] });
  assert.deepEqual(C.serverFor(byId("huggingface"), "srv_abcdef", true).auth, { kind: "bearer" }); // an optional token typed
  assert.deepEqual(C.serverFor(byId("github"), "srv_abcdef").auth, { kind: "bearer" });
  assert.deepEqual(C.serverFor({ name: "X", url: "https://x.example/mcp", auth: { kind: "header", header: "X-Api-Key" } }, "srv_abcdef").auth, { kind: "header", header: "X-Api-Key" });
  // the page's own rules accept it as they accept a pasted server
  const saved = D.saveServer(D.emptyLibrary(), { ...C.serverFor(byId("context7"), "srv_abcdef"), tools: [tool("a", true)] });
  assert.ok(!saved.error && saved.server.url === "https://mcp.context7.com/mcp");
});

test("connected: an entry is found in the person's servers by its address, however it was added", () => {
  const servers = [{ id: "srv_1", label: "Mon Context7", url: "https://mcp.context7.com/mcp/", auth: { kind: "none" }, tools: [] }];
  assert.equal(C.connectedAs(servers, byId("context7"))?.id, "srv_1"); // pasted by hand earlier, a trailing slash
  assert.equal(C.connectedAs(servers, byId("deepwiki")), null);
  assert.equal(C.connectedAs([], byId("context7")), null);
});

test("permissions: read-only, mixed, or nothing declared (then Bird asks before every call)", () => {
  assert.deepEqual(C.permissionsOf([tool("a", true), tool("b", true)]), { total: 2, read: 2, write: 0, unsupported: 0, kind: "all_read" });
  assert.equal(C.permissionsOf([tool("a", true), tool("b", false)]).kind, "mixed");
  assert.equal(C.permissionsOf([tool("a", false)]).kind, "no_read");
  assert.equal(C.permissionsOf([]).kind, "none");
  assert.equal(C.permissionsOf([tool("a", true, { supported: false })]).unsupported, 1);
});

test("for a small model: read-only tools pre-checked up to the agent's room, write tools never, 8 at most", () => {
  const tools = [tool("r1", true), tool("w1", false), tool("r2", true), tool("big", true, { supported: false }), ...Array.from({ length: 9 }, (_, i) => tool(`r${i + 3}`, true))];
  assert.deepEqual(C.defaultPicks(tools).length, D.LIMITS.mcpTools);
  assert.ok(!C.defaultPicks(tools).includes("w1") && !C.defaultPicks(tools).includes("big"));
  assert.deepEqual(C.defaultPicks(tools, 2), ["r1", "r2"]); // the server's order
  assert.deepEqual(C.defaultPicks(tools, 0), []);
  assert.deepEqual(C.defaultPicks([tool("w", false)]), []); // nothing declared read-only: the person chooses
  const agent = { mcp: [{ server: "srv_a", tools: ["a", "b", "c"] }, { server: "srv_b", tools: ["d", "e"] }] };
  assert.equal(C.roomFor(agent, "srv_new"), 3);
  assert.equal(C.roomFor(agent, "srv_b"), 5); // its own picks do not count against it
  assert.equal(C.roomFor({ mcp: [{ server: "s", tools: Array(8).fill("x") }] }, "srv_new"), 0);
  assert.equal(C.roomFor(null, "srv_new"), D.LIMITS.mcpTools);
});

test("prompt size: an estimate of what the model reads (name, 240 characters of description, arguments cut at 120)", () => {
  const small = tool("search_notes", true, { description: "Cherche dans le carnet.", input_schema: { type: "object", properties: { query: { type: "string" } }, required: ["query"] } });
  const n = C.toolTokens(small);
  assert.ok(n > 30 && n < 90, String(n)); // the ≈ 70 tokens of docs/STUDIO.md are a short tool like this one
  const long = tool("big", true, { description: "d".repeat(400) });
  const capped = tool("big", true, { description: "d".repeat(240) });
  assert.equal(C.toolTokens(long), C.toolTokens(capped)); // the description is cut as the server cuts it
  assert.ok(C.toolTokens(long) > n);
  const p = C.toolTokens(tool("p", true, { input_schema: { type: "object", properties: { q: { type: "string", description: "x".repeat(300) } } } }));
  const q = C.toolTokens(tool("p", true, { input_schema: { type: "object", properties: { q: { type: "string", description: "x".repeat(120) } } } }));
  assert.equal(p, q);
  assert.equal(C.tokensFor([small, long], ["search_notes", "big"]) % 10, 0); // said as an estimate: rounded to the ten
  assert.equal(C.tokensFor([small, long], []), 0);
  assert.equal(C.tokensFor([small], ["absent"]), 0);
});

test("dates and links: a verification date in words, https links only", () => {
  assert.equal(C.verifiedDate(byId("context7"), "fr"), "12 décembre 2026");
  assert.equal(C.verifiedDate(byId("context7"), "en"), "12 December 2026");
  assert.equal(C.verifiedDate({ verified: { date: "soon" } }, "fr"), "");
  assert.equal(C.safeLink("https://huggingface.co/settings/tokens"), "https://huggingface.co/settings/tokens");
  for (const bad of ["http://example.com/", "javascript:alert(1)", "https://user:pw@example.com/", "data:text/html,x", "", null]) assert.equal(C.safeLink(bad), "", String(bad));
  assert.equal(C.hostOf("https://mcp.context7.com/mcp"), "mcp.context7.com");
  assert.equal(C.hostOf("nope"), "");
  // every link of the real catalogue passes
  for (const c of CAT.connectors) for (const url of [c.auth.token_url, c.docs_url].filter(Boolean)) assert.ok(C.safeLink(url), `${c.id} ${url}`);
});

test("the catalogue as the page uses it: texts in both languages, a privacy line for what can be connected", () => {
  for (const c of CAT.connectors) {
    for (const lang of ["fr", "en"]) {
      assert.ok(C.text(c.description, lang), `${c.id} description ${lang}`);
      assert.ok(C.text(c.verified.what, lang), `${c.id} verified ${lang}`);
      if (!C.isSoon(c)) assert.ok(C.text(c.sends, lang), `${c.id} sends ${lang}`);
      if (C.needsToken(c) || C.optionalToken(c)) assert.ok(C.text(c.auth.token_note, lang), `${c.id} token note ${lang}`);
    }
    assert.match(c.monogram, /^[A-Za-z0-9]{1,3}$/); // server-provided fallback only
    assert.ok(!("logo" in c) && !("icon" in c));
  }
  assert.equal(C.text(null, "fr"), "");
});

test("local service marks require the reviewed URL or a matching saved id and host", () => {
  const sprite = readFileSync(new URL("../../birds/web/static/connector-marks.svg", import.meta.url), "utf8");
  const views = [...sprite.matchAll(/<view id="([a-z0-9-]+)"/g)].map(([, key]) => key);
  assert.deepEqual(views.sort(), CAT.connectors.map((c) => c.id).filter((key) => key !== "data-gouv").sort());
  assert.doesNotMatch(sprite, /<script|<image|<foreignObject|<style|\shref=|\son\w+=|url\((?!#)/i);
  for (const c of CAT.connectors) {
    const host = new URL(c.url).hostname;
    const id = "c-" + createHash("sha256").update(c.url).digest("hex").slice(0, 16);
    assert.equal(markKey(c), c.id);
    assert.equal(markKey({ id, host }), c.id);
    assert.equal(markKey({ ...c, host, url: c.url + "/other" }), undefined);
    assert.equal(markKey({ ...c, host: host + ".example.org" }), undefined);
    assert.equal(markKey({ id: "c-0123456789abcdef", host }), undefined);
  }
  assert.equal(markKey({ name: "GitHub", host: "api.githubcopilot.com", logo: "https://example.org" }), undefined);
});
