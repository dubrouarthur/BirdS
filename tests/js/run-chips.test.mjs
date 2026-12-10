// The next steps of a program Bird ran (followups.js on an « Exécution » card, birds/harness/pyfix.py): read from the
// card itself (its error, its fix, its figures, its files), 2-3 concrete chips, FR first with English parity.
// Under Node with the tiny DOM of tests/fixtures/fakedom.mjs. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
const { state } = await import("../../birds/web/static/core.js");
const { mods } = await import("../../birds/web/static/lazy.js");
const widgets = await import("../../birds/web/static/widgets.js");
const { suggestions } = await import("../../birds/web/static/followups.js");
mods.widgets = widgets;

const RUN = { type: "terminal", v: 1, lang: "python", code: "print(1)", stdout: "", stderr: "", exit_code: 0, files: [] };
const labels = (answer) => suggestions(answer).map((c) => c.label);

test("a repaired program: explain the fix, then what its figure or its output allows", () => {
  state.prefs.lang = "fr";
  const fixed = { ...RUN, fix: { after: { kind: "key", error: "KeyError", line: 3 }, lines: [3], diff: "" },
                  images: [{ name: "figure-1.png", mime: "image/png", data: "AA==" }] };
  const chips = suggestions({ widgets: [fixed] });
  assert.deepEqual(chips.map((c) => c.label), ["Explique la correction", "Figure en PDF", "Code commenté"]);
  assert.equal(chips[0].prompt, "Explique l'erreur KeyError de la ligne 3 et ta correction.");
  state.prefs.lang = "en";
  assert.deepEqual(labels({ widgets: [fixed] }), ["Explain the fix", "Figure as PDF", "Commented code"]);
  state.prefs.lang = "fr";
});

test("a run that still fails after Bird stopped: try another way, never a chip about a result", () => {
  const failed = { ...RUN, exit_code: 1, diag: { kind: "import", error: "ModuleNotFoundError", line: 1 } };
  assert.deepEqual(labels({ widgets: [failed] }), ["Essaie autrement"]);
});

test("numbers printed, a table written: a chart and an Excel file of THAT table", () => {
  const out = { ...RUN, stdout: "Nord 2550\nSud 1990\nTotal 4540", downloads: ["totaux.csv"] };
  const chips = suggestions({ widgets: [out] });
  assert.deepEqual(chips.map((c) => c.label), ["En fichier Excel", "En graphique", "Code commenté"]);
  assert.equal(chips[0].prompt, "Convertis totaux.csv en fichier Excel.");
});

test("a console command or a file job gets none of these", () => {
  assert.deepEqual(labels({ widgets: [{ ...RUN, lang: "sh" }] }), []);
  assert.deepEqual(labels({ widgets: [{ ...RUN, job: "PDF en images" }] }), []);
});
