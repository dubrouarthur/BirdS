// « Outils ajoutés » (birds/harness/toolshelf.py): the step of a tool Bird took from its shelf reads as words in
// both languages, never as tool ids. Run: node --test tests/js/*.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import { activityNow, activitySummary, stepTarget } from "../../birds/web/static/activity-data.js";
import { ANSWER_STRINGS } from "../../birds/web/static/answers-i18n.js";
import { state, toolLabel } from "../../birds/web/static/core.js";

const step = (status = "done") => ({ index: 0, tool: "select_tools", arguments: { names: ["get_weather", "make_sheet"] }, status, info: {} });

test("the step has its own label in French and in English", () => {
  assert.equal(ANSWER_STRINGS.fr["tool.select_tools"], "Outils ajoutés");
  assert.equal(ANSWER_STRINGS.en["tool.select_tools"], "Tools added");
});

test("its target names the tools loaded with the page's own labels", () => {
  for (const [lang, want] of [["fr", "Météo · Tableur"], ["en", "Weather · Spreadsheet"]]) {
    state.prefs = { ...(state.prefs || {}), lang };
    const got = stepTarget(step(), toolLabel);
    assert.ok(!/get_weather|make_sheet/.test(got), got);
    assert.equal(got.split(" · ").length, 2);
    assert.ok(want.split(" · ").every((w) => got.toLowerCase().includes(w.toLowerCase().slice(0, 4))), `${lang}: ${got}`);
  }
  assert.equal(stepTarget({ tool: "select_tools", arguments: { names: "x" } }), "");
  assert.equal(stepTarget({ tool: "select_tools", arguments: { names: [3, null] } }), "");
});

test("while it runs, the activity line never shows an id", () => {
  const now = activityNow({ steps: [step("running")] });
  assert.equal(now.tool, "select_tools");
  assert.equal(now.vars.what, "");
  assert.equal(ANSWER_STRINGS.fr["live.select_tools"], "Bird ajoute les outils utiles");
  assert.equal(ANSWER_STRINGS.en["live.select_tools"], "Bird is adding the tools it needs");
});

test("the folded line names what was done, not the tools added", () => {
  const weather = { index: 1, tool: "get_weather", arguments: { place: "Lyon" }, status: "done", info: {} };
  const parts = activitySummary({ steps: [step(), weather] });
  const tools = parts.filter((p) => p.key === "act.sum.tool").map((p) => p.vars.tool);
  assert.deepEqual(tools, ["get_weather"]);
});
