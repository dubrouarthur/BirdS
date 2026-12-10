// « Contexte résumé »: the note under the last answer of a long conversation (context-note-data.js): counts from the
// server's usage event only, FR/EN parity. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { CONTEXT_STRINGS, contextInfo, contextLines } from "../../birds/web/static/context-note-data.js";

const tr = (lang) => (key, vars) => {
  let s = CONTEXT_STRINGS[lang][key] ?? key;
  for (const [k, v] of Object.entries(vars || {})) s = s.replaceAll(`{${k}}`, String(v));
  return s;
};

test("strings: French and English have the same keys, all cn.*, none empty, same placeholders", () => {
  const fr = Object.keys(CONTEXT_STRINGS.fr).sort();
  assert.deepEqual(fr, Object.keys(CONTEXT_STRINGS.en).sort());
  for (const k of fr) {
    assert.match(k, /^cn\./);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    for (const lang of ["fr", "en"]) assert.ok(CONTEXT_STRINGS[lang][k].trim(), `${lang} ${k}`);
    assert.equal(vars(CONTEXT_STRINGS.fr[k]), vars(CONTEXT_STRINGS.en[k]), k);
  }
});

test("no note when nothing was summarised, or without the server's stats", () => {
  for (const u of [null, undefined, {}, { history: null }, { history: { dropped_turns: 0 } }, { history: "x" },
    { history: { dropped_turns: -3 } }, { history: { dropped_turns: "abc" } }])
    assert.equal(contextInfo(u), null);
});

test("counts: dropped turns, facts only when the model's facts were kept, tokens saved rounded", () => {
  const info = contextInfo({ history: { dropped_turns: 9, summary: "facts", facts: 3, full_tokens_est: 12345, history_tokens_est: 4000 } });
  assert.deepEqual(info, { turns: 9, facts: 3, saved: 8300 });
  assert.equal(contextInfo({ history: { dropped_turns: 2, summary: "extractive", facts: 4 } }).facts, 0);
  assert.equal(contextInfo({ history: { dropped_turns: 2, full_tokens_est: 500, history_tokens_est: 433 } }).saved, 0);
  assert.equal(contextInfo({ history: { dropped_turns: 2, full_tokens_est: 500, history_tokens_est: 300 } }).saved, 200);
  assert.equal(contextInfo({ history: { dropped_turns: 2, full_tokens_est: 100, history_tokens_est: 300 } }).saved, 0);
});

test("lines: what was summarised, what was kept, what it saves, that nothing is hidden", () => {
  const fr = contextLines({ turns: 9, facts: 3, saved: 8300 }, tr("fr"));
  assert.deepEqual(fr, [
    "Les 9 premiers échanges sont résumés pour que Bird reste rapide.",
    "3 faits retenus par Bird (chiffres, noms, dates), vérifiés dans la conversation.",
    "Environ 8300 jetons de moins à chaque message : moins d'énergie, des réponses plus rapides.",
    "Tous les échanges restent affichés ici, en entier.",
  ]);
  const en = contextLines({ turns: 1, facts: 0, saved: 0 }, tr("en"));
  assert.deepEqual(en, [CONTEXT_STRINGS.en["cn.turns.one"], CONTEXT_STRINGS.en["cn.extract"], CONTEXT_STRINGS.en["cn.kept"]]);
  assert.equal(contextLines({ turns: 4, facts: 1, saved: 0 }, tr("fr"))[1], CONTEXT_STRINGS.fr["cn.facts.one"]);
  assert.deepEqual(contextLines(null, tr("fr")), []);
});
