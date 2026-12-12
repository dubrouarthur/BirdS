import assert from "node:assert/strict";
import { test } from "node:test";
import { instructions, readFlow } from "../../birds/web/static/studio-flow.js";
import { cleanAgent, emptyAgent } from "../../birds/web/static/studio-data.js";

test("the same draft, saved version and exported instructions contain the ordered steps", () => {
  for (const lang of ["fr", "en"]) {
    for (const goal of ["", "Rôle\n\n1. Un exemple\n2. Un autre\n\n## Format\nEn français."]) {
      const agent = emptyAgent();
      const model = readFlow(goal, lang);
      assert.equal(instructions(model), goal);
      model.steps.push("Analyser.", "Relire. Corriger.");
      const saved = cleanAgent({ ...agent, instructions: instructions(model) });
      assert.deepEqual(readFlow(saved.instructions, lang === "en" ? "fr" : "en"), model);
      assert.deepEqual(saved.tools, agent.tools);
      assert.deepEqual(saved.mcp, []);
      assert.equal(instructions({ ...model, steps: [] }), goal);
    }
  }
});

test("ordinary numbered prose, edited templates and incomplete steps stay intact", () => {
  for (const source of ["1. A\n2. B", "## Working steps\n2. B", "Hello\n\n## Working steps\n1. A\nText",
    "## Étapes de travail\n1. ", "### Étapes de travail\n1. A", "## Working steps\n1. X\n\nA."]) {
    const model = readFlow(source, "en");
    assert.deepEqual(model.steps, []);
    assert.equal(instructions(model), source);
  }
});
