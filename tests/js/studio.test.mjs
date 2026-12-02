// Bird AI Studio, page side (studio-data.js, studio-i18n.js): SKILL.md rules (same codes as the server), agents,
// versions, export without tokens, import with new ids, the chat payload, SSE frames, FR/EN parity.
// Run: node --test tests/js/studio.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import * as D from "../../birds/web/static/studio-data.js";
import { STUDIO_STRINGS } from "../../birds/web/static/studio-i18n.js";

const SKILL = "---\nname: compte-rendu\ndescription: Rédige un compte rendu de réunion structuré.\n---\n# Compte rendu\nDécisions, actions.";
let seed = 1;
const rand = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);

test("strings: same keys in French and English, none empty, all under studio.*", () => {
  const fr = Object.keys(STUDIO_STRINGS.fr).sort();
  const en = Object.keys(STUDIO_STRINGS.en).sort();
  assert.deepEqual(fr, en);
  for (const lang of ["fr", "en"])
    for (const [k, v] of Object.entries(STUDIO_STRINGS[lang])) {
      assert.ok(k.startsWith("studio."), k);
      assert.ok(v.trim(), `${lang} ${k}`);
    }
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
