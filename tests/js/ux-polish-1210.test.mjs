// UI/UX polish pass of 10/12/2026 (docs/UX_BACKLOG.md « Passe du 10/12/2026 »): counted strings say their plural
// instead of « (s) », a long duration reads in minutes, and the folded summary keeps each « · » with the words before
// it (a line wrapped at 360 px never starts with a separator). Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
globalThis.CustomEvent = class {};

const { state, fmtSeconds } = await import("../../birds/web/static/core.js");
const { STRINGS, makeT } = await import("../../birds/web/static/i18n.js");
const { PROJECT_STRINGS } = await import("../../birds/web/static/projects-i18n.js");
const { REFLEXION_STRINGS } = await import("../../birds/web/static/reflexion-i18n.js");
for (const extra of [PROJECT_STRINGS, REFLEXION_STRINGS])
  for (const [lang, strings] of Object.entries(extra)) Object.assign(STRINGS[lang], strings);

const COUNTED = ["agent.score.bad", "agent.caveats", "fp.bar.tools", "files.notes", "prj.sync.nokeep", "prj.skipped", "rf.fact.calc.wrong"];

test("counted strings: a singular and a plural in both languages, never « (s) »", () => {
  for (const lang of ["fr", "en"]) {
    const t = makeT(() => lang);
    for (const key of COUNTED) {
      assert.ok(STRINGS[lang][`${key}.one`] && STRINGS[lang][`${key}.other`], `${lang} ${key}`);
      for (const n of [0, 1, 2, 5]) {
        const text = t(key, { n, p: "80 %" });
        assert.ok(!/\(s\)/.test(text), `${lang} ${key} ${n}: ${text}`);
        assert.ok(text.includes(String(n)), `${lang} ${key} ${n}: ${text}`);
      }
    }
  }
  const fr = makeT(() => "fr");
  const en = makeT(() => "en");
  assert.equal(fr("agent.caveats", { n: 1 }), "1 point à vérifier");
  assert.equal(fr("agent.caveats", { n: 3 }), "3 points à vérifier");
  assert.equal(en("agent.caveats", { n: 1 }), "1 point to check");
  assert.equal(en("agent.caveats", { n: 0 }), "0 points to check");
  assert.equal(fr("files.notes", { n: 1 }), "Notes de l'orateur sur 1 diapositive.");
  assert.equal(en("files.notes", { n: 4 }), "Speaker notes on 4 slides.");
  // no « (s) » left in a string of the chat's main dictionary
  for (const lang of ["fr", "en"]) {
    const left = Object.entries(STRINGS[lang]).filter(([k, v]) => /\(s\)/.test(String(v)) && !k.startsWith("footprint.") && !k.startsWith("green."));
    assert.deepEqual(left, [], lang);
  }
});

test("a duration under a minute keeps its tenth; past a minute it reads « 4 min 32 s »", () => {
  state.prefs.lang = "fr";
  assert.equal(fmtSeconds(4.24), "4,2 s");
  assert.equal(fmtSeconds(59.4), "59,4 s");
  assert.equal(fmtSeconds(59.97), "1 min 00 s");
  assert.equal(fmtSeconds(272.4), "4 min 32 s");
  assert.equal(fmtSeconds(0), "0,0 s");
  state.prefs.lang = "en";
  assert.equal(fmtSeconds(65), "1 min 05 s");
  assert.equal(fmtSeconds(4.24), "4.2 s");
  state.prefs.lang = "fr";
});
