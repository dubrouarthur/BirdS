// The MCP path of Bird AI Studio, page side: what a tool is allowed (lecture, accord, suspect), the agent built in
// one tap around a server, who uses a server, the duration of « Tester la connexion », and the card's view checked
// again in the browser (mcp-step.js): a server's answer is shown as rows, a table, a list or text, never raw JSON.
// Run: node --test tests/js/studio-mcp.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { CHIP_STRINGS } from "../../birds/web/static/studio-chip-i18n.js";
import * as D from "../../birds/web/static/studio-data.js";
import { STUDIO_STRINGS } from "../../birds/web/static/studio-i18n.js";

globalThis.document ??= { documentElement: { lang: "fr" }, addEventListener() {}, createElement: () => ({ style: {}, setAttribute() {}, append() {} }) };
globalThis.localStorage ??= { getItem: () => null, setItem() {} };
const M = await import("../../birds/web/static/mcp-step.js");

const tool = (name, extra = {}) => ({ name, title: name, description: "", input_schema: { type: "object", properties: {} }, read_only: false, destructive: false, supported: true, why: "", ...extra });
const server = (tools) => ({ id: "srv_carnet01", label: "Carnet", url: "https://carnet.example.com/mcp", auth: { kind: "none" }, tools });
let seed = 7;
const rand = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);

test("a tool is read-only, asks first, is suspicious or unsupported: one state, the most careful wins", () => {
  assert.equal(D.toolState(tool("a", { read_only: true })), "readonly");
  assert.equal(D.toolState(tool("a")), "write");
  assert.equal(D.toolState(tool("a", { read_only: true, suspicious: true })), "suspicious");
  assert.equal(D.toolState(tool("a", { supported: false, suspicious: true })), "unsupported");
  assert.equal(D.toolState(null), "unsupported");
});

test("« Utiliser dans un agent »: read-only tools enabled, never a suspicious one, a write-only server still usable", () => {
  const s = server([tool("search", { read_only: true }), tool("create"), tool("trap", { read_only: true, suspicious: true }), tool("odd", { supported: false })]);
  const agent = D.agentForServer(s, { name: "Agent Carnet" }, rand);
  assert.equal(agent.name, "Agent Carnet");
  assert.deepEqual(agent.mcp, [{ server: s.id, tools: ["search"] }]);
  // nothing read-only: the first supported tools, each of which asks before every call
  const writes = D.agentForServer(server([tool("create"), tool("trap", { suspicious: true }), tool("remove")]), {}, rand);
  assert.deepEqual(writes.mcp[0].tools, ["create", "remove"]);
  // nothing usable: the agent is created without the server rather than with an empty link
  assert.deepEqual(D.agentForServer(server([tool("odd", { supported: false })]), {}, rand).mcp, []);
  // under the agent's cap
  const many = D.agentForServer(server(Array.from({ length: 20 }, (_, i) => tool(`t${i}`, { read_only: true }))), {}, rand);
  assert.ok(many.mcp[0].tools.length <= D.LIMITS.mcpTools);
});

test("who uses a server: only the agents with at least one of its tools enabled", () => {
  const lib = { agents: [{ id: "a1", mcp: [{ server: "srv_x", tools: ["t"] }] }, { id: "a2", mcp: [{ server: "srv_x", tools: [] }] }, { id: "a3", mcp: [{ server: "srv_y", tools: ["t"] }] }, { id: "a4" }] };
  assert.deepEqual(D.agentsUsing(lib, "srv_x").map((a) => a.id), ["a1"]);
  assert.deepEqual(D.agentsUsing(null, "srv_x"), []);
});

test("the duration of a connection test reads like a person says it", () => {
  assert.equal(D.testTime(9), "9 ms");
  assert.equal(D.testTime(999.4), "999 ms");
  assert.equal(D.testTime(1240, "en-GB"), "1.2 s");
  assert.match(D.testTime(1240, "fr-FR"), /^1,2 s$/);
  assert.equal(D.testTime("nope"), "0 ms");
  assert.equal(D.testTime(-5), "0 ms");
});

test("the card recognises an MCP step and nothing else", () => {
  assert.equal(M.isMcpStep({ info: { studio: { server: "Carnet" } } }), true);
  for (const step of [null, {}, { info: {} }, { info: { studio: {} } }, { info: { studio: { server: "" } } }, { info: { studio: { server: 3 } } }]) assert.equal(M.isMcpStep(step), false);
});

test("arguments are shown as short text, objects as compact JSON, nothing unbounded", () => {
  assert.equal(M.argText("budget 2027"), "budget 2027");
  assert.equal(M.argText(3), "3");
  assert.equal(M.argText(false), "false");
  assert.equal(M.argText(null), "—");
  assert.equal(M.argText({ a: [1, 2] }), '{"a":[1,2]}');
  assert.equal(M.argText("x".repeat(5000)).length, 400);
  const loop = {};
  loop.self = loop;
  assert.equal(M.argText(loop), "…");
});

test("the view is checked again in the page: bounded, well formed, or not shown at all", () => {
  assert.deepEqual(M.cleanView({ kind: "text", text: "Bonjour", more: 0 }), { kind: "text", text: "Bonjour", more: 0 });
  assert.equal(M.cleanView({ kind: "text", text: "x".repeat(5000) }).text.length, 900);
  assert.deepEqual(M.cleanView({ kind: "list", items: ["a", 2], more: 3 }), { kind: "list", title: "", items: ["a", "2"], more: 3 });
  assert.deepEqual(M.cleanView({ kind: "kv", rows: [["ville", "Lyon"], "bad", ["x"]], more: -4 }), { kind: "kv", rows: [["ville", "Lyon"]], more: 0 });
  const table = M.cleanView({ kind: "table", title: "clients", columns: ["a", "b", "c", "d", "e", "f"], rows: [[1, 2], "bad", ...Array.from({ length: 40 }, () => [1, 2, 3, 4, 5, 6])] });
  assert.equal(table.columns.length, 4);
  assert.deepEqual(table.rows[0], ["1", "2", "", ""]);
  assert.ok(table.rows.length <= 12 && table.rows.every((r) => r.length === 4));
  for (const bad of [null, "text", {}, { kind: "html", text: "<b>" }, { kind: "text", text: "  " }, { kind: "list", items: [] }, { kind: "table", columns: [], rows: [[1]] }, { kind: "table", columns: ["a"], rows: ["x"] }])
    assert.equal(M.cleanView(bad), null);
});

test("a saved change of the work loop: files with their counts, bounded diff lines, unknown marks neutral", () => {
  const v = M.cleanView({ kind: "diff", files: [{ path: "calc.py", plus: 1, minus: "x" }, { nope: 1 }], rows: [["-", "return a - b"], ["+", "return a + b"], ["<script>", "bad mark"], "bad"] });
  assert.deepEqual(v.files, [{ path: "calc.py", plus: 1, minus: 0 }]);
  assert.deepEqual(v.rows, [["-", "return a - b"], ["+", "return a + b"], [" ", "bad mark"]]);
  assert.equal(M.cleanView({ kind: "diff", files: [], rows: [] }), null);
  assert.equal(M.cleanView({ kind: "diff", rows: Array.from({ length: 300 }, () => ["+", "x"]) }).rows.length, 200);
});

test("the card never builds markup from a server's words", () => {
  const src = readFileSync(new URL("../../birds/web/static/mcp-step.js", import.meta.url), "utf8");
  assert.ok(!/innerHTML|insertAdjacentHTML|outerHTML/.test(src));
});

test("every state the card and the page can show has its sentence in both languages", () => {
  for (const lang of ["fr", "en"]) {
    for (const k of ["kind", "tool", "sent", "noargs", "answer", "said", "failed", "note", "cut", "more", "more.one", "perm.read", "perm.write", "perm.suspicious"])
      assert.ok(CHIP_STRINGS[lang][`studio.mcp.card.${k}`], `${lang} ${k}`);
    // every public error code of the server (birds/web/studio/mcp.py MESSAGES) reads as a sentence in the page
    for (const code of ["unauthorized", "not_mcp", "timeout", "too_large", "unreachable", "server_down", "server_busy", "rpc_error", "session_expired"])
      assert.ok(STUDIO_STRINGS[lang][`studio.err.${code}`], `${lang} ${code}`);
  }
});
