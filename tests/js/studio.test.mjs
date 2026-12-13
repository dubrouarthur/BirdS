// Bird AI Studio, page side (studio-data.js, studio-i18n.js): SKILL.md rules (same codes as the server), agents,
// versions, export without tokens, import with new ids, the chat payload, SSE frames, FR/EN parity.
// Run: node --test tests/js/studio.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import * as D from "../../birds/web/static/studio-data.js";
import { CHIP_STRINGS } from "../../birds/web/static/studio-chip-i18n.js";
import { STUDIO_STRINGS } from "../../birds/web/static/studio-i18n.js";
import * as TPL from "../../birds/web/static/studio-templates.js";

const SKILL = "---\nname: compte-rendu\ndescription: Rédige un compte rendu de réunion structuré.\n---\n# Compte rendu\nDécisions, actions.";
let seed = 1;
const rand = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);

test("strings: same keys in French and English, none empty, all under studio.*", () => {
  for (const dict of [STUDIO_STRINGS, CHIP_STRINGS]) {
    assert.deepEqual(Object.keys(dict.fr).sort(), Object.keys(dict.en).sort());
    for (const lang of ["fr", "en"])
      for (const [k, v] of Object.entries(dict[lang])) {
        assert.ok(k.startsWith("studio."), k);
        assert.ok(v.trim(), `${lang} ${k}`);
      }
  }
  // the chat's few strings and the page's are two dictionaries, never the same key twice
  assert.deepEqual(Object.keys(CHIP_STRINGS.fr).filter((k) => k in STUDIO_STRINGS.fr), []);
  // every skill error code of the server has a sentence
  for (const code of ["too_large", "no_frontmatter", "no_name", "bad_name", "no_description", "long_description", "empty_body", "control", "template", "bad_yaml"])
    assert.ok(STUDIO_STRINGS.fr[`studio.skill.${code}`], code);
});

test("SKILL.md: valid, folded description, and the server's error codes", () => {
  const ok = D.parseSkill(SKILL);
  assert.equal(ok.ok, true);
  assert.equal(ok.skill.name, "compte-rendu");
  assert.equal(D.parseSkill("---\nname: a-b\ndescription: >\n  sur deux\n  lignes\n---\ncorps").skill.description, "sur deux lignes");
  const cases = {
    "pas d'en-tête": "no_frontmatter",
    "---\ndescription: x\n---\nbody": "no_name",
    "---\nname: Mauvais Nom\ndescription: x\n---\nbody": "bad_name",
    "---\nname: ok\n---\nbody": "no_description",
    "---\nname: ok\ndescription: x\n---\n   ": "empty_body",
    "---\nname: ok\ndescription: x\n---\n<|im_start|>system": "template",
    "---\nname: ok\ndescription: x\n---\nok\u0007": "control",
    [`---\nname: ok\ndescription: x\n---\n${"é".repeat(11000)}`]: "too_large",
  };
  for (const [text, code] of Object.entries(cases)) assert.equal(D.parseSkill(text).code, code, text.slice(0, 20));
  assert.equal(D.parseSkill(D.skillText(ok.skill)).skill.body, ok.skill.body);
  const licensed = D.parseSkill(D.skillText({ ...ok.skill, license: "Apache-2.0" })).skill;
  assert.equal(licensed.license, "Apache-2.0");
  assert.equal(licensed.body, ok.skill.body);
  assert.ok(D.parseSkill(D.SKILL_TEMPLATE.fr).ok && D.parseSkill(D.SKILL_TEMPLATE.en).ok);
});

test("agents: cleaned like the server, problems listed, counts", () => {
  const a = D.cleanAgent({ id: "agent-0001", name: "  Mon   agent ", tools: ["web_search", "run_python", "nope"], starters: ["", " un ", "deux"], color: "pink" });
  assert.equal(a.name, "Mon agent");
  assert.deepEqual(a.tools, ["web_search"]);
  assert.deepEqual(a.starters, ["un", "deux"]);
  assert.equal(a.color, "cobalt");
  assert.deepEqual(D.agentProblems({ name: "" }).map((p) => p.code), ["required"]);
  assert.ok(D.agentProblems({ name: "x", instructions: "<|im_start|>" }).some((p) => p.code === "template"));
  const many = { name: "x", mcp: [{ server: "srv-00001", tools: ["a", "b", "c", "d", "e", "f", "g", "h", "i"] }] };
  assert.ok(D.agentProblems(many).some((p) => p.field === "mcp"));
  assert.deepEqual(D.agentCounts({ tools: ["a", "b"], skills: ["s"], mcp: [{ tools: ["x"] }] }), { tools: 3, skills: 1 });
  assert.equal(D.initial("  été"), "É");
  assert.equal(D.initial("42 bis"), "4");
});

test("versions: each save is a version, restore makes a new one, 30 kept", () => {
  let lib = D.emptyLibrary();
  const draft = { ...D.emptyAgent(D.DEFAULT_TOOLS, rand), name: "A" };
  ({ lib } = D.saveAgent(lib, draft, 1));
  ({ lib } = D.saveAgent(lib, { ...draft, name: "B" }, 2));
  assert.equal(lib.agents[0].version, 2);
  const back = D.restoreVersion(lib, draft.id, 1, 3);
  assert.equal(back.agent.name, "A");
  assert.equal(back.agent.version, 3);
  for (let i = 0; i < 40; i += 1) lib = D.saveAgent(lib, { ...draft, name: `v${i}` }, 10 + i).lib;
  assert.equal(lib.agents[0].versions.length, 30);
  assert.equal(D.deleteAgent(lib, draft.id).agents.length, 0);
});

test("export carries no token; import gives new ids and asks to connect the server again", () => {
  let lib = D.emptyLibrary();
  lib = D.saveSkill(lib, { id: "skill-0001", ...D.parseSkill(SKILL).skill }).lib;
  lib = D.saveServer(lib, { id: "srv-00001", label: "Carnet", url: "https://mcp.example.com/mcp", auth: { kind: "bearer", sealed: "bsk1.SECRET" }, tools: [{ name: "search_notes" }] }).lib;
  const agent = { ...D.emptyAgent(D.DEFAULT_TOOLS, rand), name: "Réunions", skills: ["skill-0001"], mcp: [{ server: "srv-00001", tools: ["search_notes"] }] };
  lib = D.saveAgent(lib, agent).lib;
  const file = D.exportAgent(lib, agent);
  const text = JSON.stringify(file);
  assert.ok(!text.includes("bsk1") && !text.includes("SECRET") && !text.includes("srv-00001") && !text.includes(agent.id));
  assert.equal(file.skills[0].name, "compte-rendu");
  assert.deepEqual(file.servers[0], { label: "Carnet", url: "https://mcp.example.com/mcp", auth: { kind: "bearer" }, tools: ["search_notes"] });
  // into an empty library
  const fresh = D.importAgent(D.emptyLibrary(), JSON.parse(text), rand);
  assert.notEqual(fresh.agent.id, agent.id);
  assert.equal(fresh.lib.skills.length, 1);
  assert.equal(fresh.lib.servers[0].auth.sealed, undefined);
  assert.deepEqual(fresh.notes.map((n) => n.code), ["server_connect"]);
  // into the same library: the skill and the server are reused
  const again = D.importAgent(lib, JSON.parse(text), rand);
  assert.equal(again.lib.skills.length, 1);
  assert.equal(again.lib.servers.length, 1);
  assert.deepEqual(again.notes, []);
  assert.equal(D.importAgent(lib, { format: "other" }).error, "bad_file");
});

test("deleting a skill or a server takes it out of every agent", () => {
  let lib = D.emptyLibrary();
  lib = D.saveSkill(lib, { id: "skill-0001", ...D.parseSkill(SKILL).skill }).lib;
  lib = D.saveServer(lib, { id: "srv-00001", label: "C", url: "https://x.example/mcp", auth: { kind: "none" }, tools: [] }).lib;
  lib = D.saveAgent(lib, { ...D.emptyAgent([], rand), name: "A", skills: ["skill-0001"], mcp: [{ server: "srv-00001", tools: ["t"] }] }).lib;
  lib = D.deleteServer(D.deleteSkill(lib, "skill-0001"), "srv-00001");
  assert.deepEqual(lib.agents[0].skills, []);
  assert.deepEqual(lib.agents[0].mcp, []);
});

test("chat payload: SKILL.md text, the sealed token at most, never anything else", () => {
  let lib = D.emptyLibrary();
  lib = D.saveSkill(lib, { id: "skill-0001", ...D.parseSkill(SKILL).skill }).lib;
  lib = D.saveServer(lib, { id: "srv-00001", label: "Carnet", url: "https://mcp.example.com/mcp", auth: { kind: "bearer", sealed: "bsk1.x" }, tools: [{ name: "a" }] }).lib;
  const agent = { ...D.emptyAgent(D.DEFAULT_TOOLS, rand), name: "A", skills: ["skill-0001"], mcp: [{ server: "srv-00001", tools: ["a"] }] };
  const p = D.chatPayload(lib, agent);
  assert.ok(D.parseSkill(p.skills[0].text).ok);
  assert.deepEqual(p.servers[0].auth, { kind: "bearer", sealed: "bsk1.x" });
  assert.deepEqual(p.servers[0].tools, []); // the server lists them again at run time: the page's copy is not trusted
  assert.equal(D.tokenSaved(lib.servers[0]), true);
  assert.deepEqual(D.bylineOf({ agent: { id: "a", name: "Réunions", color: "teal" } }), { id: "a", name: "Réunions", initial: "R", color: "teal" });
  assert.equal(D.bylineOf(null), null);
});

test("SSE frames: events, heartbeats skipped, the unfinished rest kept", () => {
  const got = D.sseFrames(': bird\n\ndata: {"type":"delta","content":"Bon"}\n\ndata: {"type":"del');
  assert.deepEqual(got.events, [{ type: "delta", content: "Bon" }]);
  assert.equal(got.rest, 'data: {"type":"del');
  assert.deepEqual(D.sseFrames(got.rest + 'ta"}\n\n').events, [{ type: "delta" }]);
  assert.equal(D.ago(0, 30_000, "fr"), "à l'instant");
  assert.equal(D.ago(0, 3 * 3600_000, "en"), "3 h ago");
});

test("file names: accents dropped, never « re-unions »", () => {
  assert.equal(D.slugify("Assistant réunions"), "assistant-reunions");
  assert.equal(D.slugify("  Café — été 2027 "), "cafe-ete-2027");
  assert.equal(D.slugify("Ça"), "ca");
  assert.equal(D.slugify("!!!"), "");
});

test("SSE: a last frame without its blank line is read at the end of the stream", () => {
  const got = D.sseFrames('data: {"type":"delta","content":"a"}\n\ndata: {"type":"done"}');
  assert.deepEqual(got.events, [{ type: "delta", content: "a" }]);
  assert.deepEqual(D.sseFlush(got.rest), [{ type: "done" }]);
  assert.deepEqual(D.sseFlush(""), []);
});

test("dirty, field by field: what the person sees as a change, nothing else", () => {
  const base = D.cleanAgent({ id: "agent-000001", name: "A", instructions: "x", starters: ["un"], tools: ["web_search", "read_page"] });
  assert.deepEqual(D.changedFields({ ...base, name: " A  ", starters: ["un", ""], tools: ["read_page", "web_search"] }, base), []);
  assert.deepEqual(D.changedFields({ ...base, instructions: "y" }, base), ["instructions"]);
  assert.deepEqual(D.changedFields({ ...base, mcp: [{ server: "srv-000001", tools: ["a"] }] }, base), ["mcp"]);
  assert.deepEqual(D.changedFields(base, null), ["new"]);
});

test("version summary and the instructions diff", () => {
  const v1 = D.cleanAgent({ id: "agent-000001", name: "A", instructions: "Réponds court.", starters: ["un"], tools: ["web_search"] });
  const v2 = { ...v1, instructions: "Réponds court.\nCite la source.", starters: ["un", "deux"], tools: ["web_search", "make_chart"] };
  assert.deepEqual(D.versionSummary(v1, v2), [{ code: "instructions" }, { code: "starters", n: 1 }, { code: "tools", on: ["charts"], off: [] }]);
  assert.deepEqual(D.versionSummary(null, v1), [{ code: "created" }]);
  assert.deepEqual(D.versionSummary(v1, v1), [{ code: "same" }]);
  assert.deepEqual(D.lineDiff("a\nb", "a\nc").map((x) => x.op + x.text), ["=a", "-b", "+c"]);
  const prefix = "a\n".repeat(410);
  const diff = D.lineDiff(prefix + "b", prefix + "c");
  assert.ok(diff.some(x => x.op === "-" && x.text.endsWith("b")));
  assert.ok(diff.some(x => x.op === "+" && x.text.endsWith("c")));
});

test("drafts: written as typed, read back, gone after 30 days, 20 at most", () => {
  const a = { ...D.emptyAgent(D.DEFAULT_TOOLS, rand), name: "Brouillon ", instructions: "Réponds " };
  let map = D.putDraft({}, a, 2, 1000);
  const got = D.readDraft(map, a.id, 2000);
  assert.equal(got.agent.name, "Brouillon "); // the caret stays: not trimmed
  assert.equal(got.base, 2);
  assert.equal(D.readDraft(map, a.id, 1000 + 31 * 86400_000), null);
  for (let i = 0; i < 25; i += 1) map = D.putDraft(map, { ...a, id: `agent-${String(i).padStart(6, "0")}` }, 0, 2000 + i);
  assert.equal(Object.keys(map).length, D.DRAFT_MAX);
  assert.ok(map["agent-000024"] && !map["agent-000000"]);
});

test("browser storage: a full storage is said, never « enregistré »; history under its own key", async () => {
  const data = {};
  let room = 6000;
  globalThis.localStorage = {
    getItem: (k) => data[k] ?? null,
    setItem: (k, v) => {
      const size = Object.entries({ ...data, [k]: String(v) }).reduce((n, [x, y]) => n + x.length + y.length, 0);
      if (size > room) throw new Error("QuotaExceededError");
      data[k] = String(v);
    },
    removeItem: (k) => delete data[k],
    key: () => null,
    get length() {
      return Object.keys(data).length;
    },
  };
  globalThis.sessionStorage = { getItem: () => null, setItem: () => {} };
  const L = await import("../../birds/web/static/studio-lib.js");
  L.lib.storage = "browser";
  const a = { ...D.emptyAgent(D.DEFAULT_TOOLS, rand), name: "Petit", instructions: "court" };
  const saved = await L.saveAgent(a);
  assert.equal(saved.version, 1);
  assert.ok(!data["bird.studio.v1"].includes('"spec"'), "the agents' key holds no history");
  assert.equal(JSON.parse(data["bird.studio.v1.hist"])[a.id].length, 1);
  assert.equal((await L.versions(a.id))[0].version, 1);
  await assert.rejects(L.saveAgent({ ...a, instructions: "x".repeat(7000) }), (e) => e.code === "quota");
  assert.equal(L.findAgent(a.id).instructions, "court"); // nothing changed in the page either
  // Room for history alone, then a failed library write must roll back the history.
  room = 4800;
  await assert.rejects(L.saveAgent({ ...a, instructions: "x".repeat(3000) }), {code:"quota"});
  assert.deepEqual((await L.versions(a.id)).map(v => v.version), [1]);
  room = 1e9;
  assert.equal((await L.saveAgent({ ...a, instructions: "x".repeat(7000) })).version, 2);
  await assert.rejects(L.removeAgent(a.id, {expected:1}), {code:"version_conflict"});
  await assert.rejects(L.restore(a.id, 1, 1), {code:"version_conflict"});
  const current = JSON.parse(data["bird.studio.v1"]);
  current.agents = [];
  data["bird.studio.v1"] = JSON.stringify(current);
  await assert.rejects(L.saveAgent(a, 2), {code:"version_conflict"});
  assert.deepEqual(JSON.parse(data["bird.studio.v1"]).agents, []);
  const writes = [
    () => L.saveSkill({id:"skill-123456", ...D.parseSkill(SKILL).skill}),
    () => L.saveServer({id:"server-123456", url:"https://example.invalid", label:"Local"}),
    () => L.removeSkill("skill-123456"),
    () => L.removeServer("server-123456"),
    () => L.importAgent({format:"bird-agent",v:1,agent:a}),
  ];
  for (const [i, write] of writes.entries()) {
    const dataNow = JSON.parse(data["bird.studio.v1"]);
    dataNow.agents = [{...saved,name:"Remote",version:i+2}];
    data["bird.studio.v1"] = JSON.stringify(dataNow);
    await write();
    assert.equal(L.findAgent(a.id)?.name, "Remote");
    assert.equal(L.findAgent(a.id)?.version, i+2);
  }
});

test("version checks on restore and delete, incomplete acknowledgements leave the account intact", async t => {
  const L = await import("../../birds/web/static/studio-lib.js");
  const old = { ...L.lib }, original = globalThis.fetch;
  t.after(() => { Object.assign(L.lib,old); globalThis.fetch = original; });
  const a = { ...D.emptyAgent(), name:"Agent", instructions:"Edition", version:2 };
  L.lib.storage = "account";
  L.lib.data = { agents:[a], skills:[], servers:[] };
  let response = {version:3,agent:{id:a.id,name:a.name}};
  globalThis.fetch = async (url,opts) => {
    if (opts.method === "DELETE") assert.ok(url.endsWith("?expected_version=2"));
    else assert.deepEqual(JSON.parse(opts.body), {version:1,expected_version:2});
    return Response.json(response);
  };
  await assert.rejects(L.restore(a.id,1), {code:"generic"});
  await assert.rejects(L.removeAgent(a.id), {code:"generic"});
  assert.equal(L.findAgent(a.id), a);
  response = {agent:a,version:4};
  await assert.rejects(L.restore(a.id,1), {code:"generic"});
  response.version = 3;
  assert.equal((await L.restore(a.id,1)).version,3);
});

test("templates: valid agents, FR and EN, tools limited to the deployment", () => {
  for (const tpl of TPL.TEMPLATES)
    for (const lang of ["fr", "en"]) {
      const a = TPL.templateAgent(tpl.key, lang, null, rand);
      assert.deepEqual(D.agentProblems(a), [], `${tpl.key} ${lang}`);
      assert.deepEqual(D.cleanAgent(a).tools.sort(), [...a.tools].sort());
      assert.equal(a.starters.length, 3);
      assert.ok(!/GPU|carte graphique|graphics card/i.test(JSON.stringify(a)));
    }
  assert.deepEqual(TPL.templateAgent("watch", "fr", ["web_search"]).tools, ["web_search"]);
  assert.ok(TPL.templatesFor(["draft_email"]).every((x) => x.tools.includes("draft_email")));
  assert.ok(D.parseSkill(D.skillFromForm(TPL.TEMPLATES[0].skill.fr)).ok);
});

test("the skill form makes a SKILL.md the parser accepts, and reads it back", () => {
  const form = { title: "Compte rendu de réunion", when: "Rédiger un compte rendu à partir de notes.", method: "1. Décisions\n2. Actions" };
  const got = D.parseSkill(D.skillFromForm(form));
  assert.equal(got.ok, true);
  assert.equal(got.skill.name, "compte-rendu-de-reunion");
  assert.deepEqual(D.skillToForm(got.skill), form);
  assert.equal(D.parseSkill(D.skillFromForm({ title: "x", when: "", method: "y" })).code, "no_description");
});

test("drafts are kept per storage and owner: never shown to another account, gone on sign-out", async () => {
  // a Web Storage with its keys as own properties (core.js store.keys reads Object.keys(localStorage))
  const mem = () => {
    const s = {};
    Object.defineProperties(s, {
      getItem: { value: (k) => (Object.hasOwn(s, k) ? s[k] : null) },
      setItem: { value: (k, v) => (s[k] = String(v)) },
      removeItem: { value: (k) => delete s[k] },
    });
    return s;
  };
  globalThis.localStorage = mem();
  globalThis.sessionStorage = mem();
  const L = await import("../../birds/web/static/studio-lib.js");
  const agent = (id, name) => ({ ...D.emptyAgent([]), id, name, instructions: "x" });
  const as = (storage, email) => Object.assign(L.lib, { storage, info: { storage, email }, loaded: true, data: D.emptyLibrary() });

  as("account", "alice@example.org");
  L.putDraft(agent("agent-alice1", "Alice"), 0);
  assert.equal(L.orphanDrafts().length, 1);
  as("account", "bob@example.org");
  assert.deepEqual(L.orphanDrafts(), []); // another account on this browser: nothing of Alice's
  as("browser", null);
  assert.deepEqual(L.orphanDrafts(), []); // the browser library: nothing of an account's
  L.putDraft(agent("agent-visit1", "Visiteur"), 0);
  as("account", "alice@example.org");
  L.lib.loaded = false;
  assert.deepEqual(L.orphanDrafts(), []); // the account's library still loading: no orphan shown
  L.lib.loaded = true;
  assert.deepEqual(L.orphanDrafts().map((d) => d.agent.id), ["agent-alice1"]);
  L.forgetAccount(); // sign-out
  as("account", "alice@example.org");
  assert.deepEqual(L.orphanDrafts(), []);
  as("browser", null);
  assert.deepEqual(L.orphanDrafts().map((d) => d.agent.id), ["agent-visit1"]); // the visitor's own stay

  // a deletion pending behind « Annuler » hides the agent but never takes it out of the stored library
  L.lib.data = { ...D.emptyLibrary(), agents: [agent("agent-keep01", "A"), agent("agent-gone01", "B")] };
  L.hideAgent("agent-gone01");
  assert.deepEqual(L.shownAgents().map((a) => a.id), ["agent-keep01"]);
  assert.equal(L.lib.data.agents.length, 2);
  L.hideAgent("agent-gone01", false);
  assert.equal(L.shownAgents().length, 2);
});

test("Tester failures: a code for people, never « Failed to fetch » or « HTTP 429 »", () => {
  assert.equal(D.testErrorCode({ offline: true, status: 0 }), "offline");
  assert.equal(D.testErrorCode({ status: 0 }), "network"); // fetch threw while online
  assert.equal(D.testErrorCode({ status: 429 }), "rate_limited");
  assert.equal(D.testErrorCode({ status: 429, code: "quota_reached" }), "quota_reached");
  assert.equal(D.testErrorCode({ status: 429, code: "daily_cap" }), "quota_reached");
  assert.equal(D.testErrorCode({ status: 504 }), "timeout");
  assert.equal(D.testErrorCode({ status: 502 }), "generic");
  assert.equal(D.testErrorCode({ status: 400, code: "message_too_long" }), "message_too_long");
});

test("MCP servers: one address, one server (no duplicate card); one-click add picks read-only tools", () => {
  assert.equal(D.serverKey("https://Notes.Example.com:443/mcp/"), D.serverKey("https://notes.example.com/mcp"));
  assert.notEqual(D.serverKey("https://notes.example.com/mcp"), D.serverKey("https://notes.example.com/other"));
  const servers = [{ id: "srv_a", url: "https://notes.example.com/mcp", tools: [] }];
  assert.equal(D.findServerByUrl(servers, "https://NOTES.example.com/mcp/")?.id, "srv_a");
  assert.equal(D.findServerByUrl(servers, "https://notes.example.com/mcp", "srv_a"), null);
  assert.equal(D.findServerByUrl(servers, "https://other.example.com/mcp"), null);
  const srv = { id: "srv_a", tools: [
    { name: "search", supported: true, read_only: true },
    { name: "create", supported: true, read_only: false },
    { name: "odd", supported: false, read_only: true },
    { name: "read", supported: true, read_only: true },
  ] };
  assert.deepEqual(D.defaultPicks(srv, { mcp: [] }), ["search", "read"]);
  const full = { mcp: [{ server: "srv_b", tools: ["a", "b", "c", "d", "e", "f", "g"] }] };
  assert.deepEqual(D.defaultPicks(srv, full), ["search"]); // room for one more under the 8-tool cap
});

test("wording: no « (s) » plurals, no « à droite » (a phone has tabs), each counted sentence has its singular", () => {
  for (const lang of ["fr", "en"])
    for (const [k, v] of Object.entries(STUDIO_STRINGS[lang])) {
      assert.ok(!/\w\(s\)/.test(v), `${lang} ${k}: ${v}`);
      assert.ok(!/à droite|on the right/.test(v), `${lang} ${k}: ${v}`);
    }
  for (const key of ["studio.skill.used", "studio.ch.starters", "studio.ch.skills", "studio.ch.mcp"])
    for (const lang of ["fr", "en"]) assert.ok(STUDIO_STRINGS[lang][`${key}.one`]?.includes("{n}"), `${lang} ${key}.one`);
});

test("MCP server: a custom header for the token follows the server's rule (X-Api-Key yes, Host or Cookie no)", () => {
  for (const ok of ["X-Api-Key", "Api-Key", "x-token", "A1"]) assert.equal(D.headerNameOk(ok), true, ok);
  for (const bad of ["", " ", "-X", "X_Api", "Host", "cookie", "Content-Type", "Mcp-Session-Id", "a".repeat(41), "X Api"]) assert.equal(D.headerNameOk(bad), false, bad);
  assert.ok(STUDIO_STRINGS.fr["studio.server.header.hint"] && STUDIO_STRINGS.en["studio.server.header.hint"]);
});

test("chat, Studio and Arena: split UTF-8, CRLF, multiple data lines, pings and an unterminated final frame", async () => {
  const bytes = new TextEncoder().encode(
    ': ping\r\n\r\ndata: null\r\n\r\ndata: {"type":"answer",\r\ndata: "content":"Été 🐦"}\r\n\r\ndata: {"type":"done"}'
  );
  const stream = new ReadableStream({
    start(controller) {
      for (const b of bytes) controller.enqueue(Uint8Array.of(b));
      controller.close();
    },
  });
  let ticks = 0;
  const events = [];
  for await (const ev of D.sseEvents(stream.getReader(), () => ticks++)) events.push(ev);
  assert.deepEqual(events, [{ type: "answer", content: "Été 🐦" }, { type: "done" }]);
  assert.equal(ticks, bytes.length + 1, "watchdog kept alive even by pings");
});

test("a broken stream must never flush a buffered done or manufacture an answer", async () => {
  const data = new TextEncoder().encode('data: {"type":"delta","content":"Début"}\n\ndata: {"type":"done"}');
  let n = 0;
  const events = D.sseEvents({ async read() {
    if (n++) throw new Error("disconnected");
    return { value: data, done: false };
  } });
  assert.deepEqual((await events.next()).value, { type: "delta", content: "Début" });
  await assert.rejects(events.next(), /disconnected/);
  assert.deepEqual(D.sseFlush('data: {"type":"done"'), []);
  assert.deepEqual(D.sseFlush(': heartbeat\r\n\r\ndata: nope'), []);
});
