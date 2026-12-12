import assert from "node:assert/strict";
import { test } from "node:test";
import { moveCourse, invite } from "../../birds/web/admin/programs.js";

test("course order remains stable at the ends and invalid moves do nothing", () => {
  const ids = Object.freeze(["usage", "decouvrir", "limites"]);
  const next = moveCourse(ids, "decouvrir", -1);
  assert.deepEqual(next, ["decouvrir", "usage", "limites"]);
  assert.deepEqual(moveCourse(next, "decouvrir", 1), ids);
  for (const [id, by] of [["usage", -1], ["usage", 2], ["limites", 1], ["unknown", 1]]) {
    assert.equal(moveCourse(ids, id, by), ids);
  }
});

test("invitation contains one code separate from a public, language-specific link", () => {
  const program = { partner: "Équipe R&D", title: "L’IA en pratique" };
  const code = "DEMO-SAMP-LE00-TEST";
  for (const [lang, path] of [["fr", "/academie"], ["en", "/en/academy"]]) {
    const text = invite(lang, "https://example.test", program, code);
    assert.ok(text.includes(program.partner) && text.includes(program.title));
    assert.deepEqual(text.split("\n").slice(-2), ["https://example.test" + path + "#programme", code]);
    assert.equal(text.split(code).length, 2);
  }
});


test("team invitations contain one guest link, never private creator details", () => {
  const program = { self_service: true, title: "L’IA au quotidien", partner: "Équipe R&D",
    contact_email: "qa@example.org", contact_first: "Test", contact_last: "Personne" };
  for (const [lang, path] of [["fr", "/academie"], ["en", "/en/academy"]]) {
    const text = invite(lang, "https://example.test", program, "DEMO-SAMP-LE00-TEST");
    assert.ok(text.endsWith("https://example.test" + path + "#programme=DEMO-SAMP-LE00-TEST"));
    assert.doesNotMatch(text, /qa@example|Personne|sign in|connectez-vous|×/i);
  }
});
