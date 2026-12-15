// « Contexte résumé »: the note under the last answer of a long conversation (context-note-data.js): counts from the
// server's usage event only, FR/EN parity. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  CONTEXT_STRINGS,
  METER_FROM,
  contextInfo,
  contextLines,
  contextMeter,
  meterText,
} from "../../birds/web/static/context-note-data.js";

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
  const info = contextInfo({ history: { dropped_turns: 9, summary: "facts", facts: 3, full_tokens_est: 13345, history_tokens_est: 4000, summary_tokens_est: 1000 } });
  assert.deepEqual(info, { turns: 9, facts: 3, saved: 8300 });
  assert.equal(contextInfo({ history: { dropped_turns: 2, summary: "extractive", facts: 4 } }).facts, 0);
  assert.equal(contextInfo({ history: { dropped_turns: 2, full_tokens_est: 500, history_tokens_est: 433 } }).saved, 0);
  assert.equal(contextInfo({ history: { dropped_turns: 2, full_tokens_est: 500, history_tokens_est: 200, summary_tokens_est: 100 } }).saved, 200);
  assert.equal(contextInfo({ history: { dropped_turns: 2, full_tokens_est: 100, history_tokens_est: 300 } }).saved, 0);
});

test("no savings claimed for incomplete receipts or a summary larger than the dropped text", () => {
  const history = { dropped_turns: 4, full_tokens_est: 5000, history_tokens_est: 3200 };
  for (const summary_tokens_est of [undefined, null, "?", 0, -5, 1800, 2200]) {
    assert.equal(contextInfo({ history: { ...history, summary_tokens_est } }).saved, 0);
  }
  assert.equal(contextInfo({ history: { ...history, summary_tokens_est: 700 } }).saved, 1100);
});

test("lines: what was summarised, what was kept, what it saves, that nothing is hidden", () => {
  const fr = contextLines({ turns: 9, facts: 3, saved: 8300 }, tr("fr"));
  assert.deepEqual(fr, [
    "Bird a résumé les 9 premiers échanges.",
    "3 faits retenus par Bird (chiffres, noms, dates), vérifiés dans la conversation.",
    "Le résumé a réduit l’historique envoyé d’environ 8300 jetons pour cette réponse.",
    "Tous les échanges restent affichés ici, en entier.",
  ]);
  const en = contextLines({ turns: 1, facts: 0, saved: 0 }, tr("en"));
  assert.deepEqual(en, [CONTEXT_STRINGS.en["cn.turns.one"], CONTEXT_STRINGS.en["cn.extract"], CONTEXT_STRINGS.en["cn.kept"]]);
  assert.equal(contextLines({ turns: 4, facts: 1, saved: 0 }, tr("fr"))[1], CONTEXT_STRINGS.fr["cn.facts.one"]);
  assert.deepEqual(contextLines(null, tr("fr")), []);
});

// ---------------------------------------------------------------- the composer's context meter (« Conversation longue »)
const at = (pct, extra = {}) => ({ history: { budget: 10000, history_tokens_est: pct * 100, ...extra } });

test("meter: nothing below 60 % of the history budget, shown from 60 %, capped at 100", () => {
  assert.equal(METER_FROM, 0.6);
  assert.equal(contextMeter(at(0)), null);
  assert.equal(contextMeter(at(59)), null);
  assert.equal(contextMeter({ history: { budget: 10000, history_tokens_est: 5999 } }), null);
  assert.deepEqual(contextMeter(at(60)), { pct: 60, share: 0.6, summarised: false });
  assert.deepEqual(contextMeter(at(100)), { pct: 100, share: 1, summarised: false });
  const over = contextMeter(at(120));
  assert.equal(over.pct, 100);
  assert.equal(over.share, 1.2);
});

test("meter: no budget, no stats, nonsense values: nothing shown", () => {
  for (const u of [null, undefined, {}, { history: null }, { history: "x" }, { history: { history_tokens_est: 9000 } },
    { history: { budget: 0, history_tokens_est: 9000 } }, { history: { budget: -5, history_tokens_est: 9000 } },
    { history: { budget: "abc", history_tokens_est: 9000 } }, { history: { budget: 10000, history_tokens_est: "x" } }])
    assert.equal(contextMeter(u), null);
});

test("meter text: FR first, EN parity; « will be » before the cut, « are » after; the note's lines", () => {
  const fr = meterText(contextMeter(at(72)), tr("fr"));
  assert.equal(fr.label, "Conversation longue : les premiers échanges seront résumés");
  assert.equal(fr.value, "72 % de la mémoire de conversation utilisée");
  assert.equal(fr.name, "Mémoire de la conversation");
  assert.equal(fr.lines.length, 3);
  const en = meterText(contextMeter(at(72)), tr("en"));
  assert.equal(en.label, "Long conversation: the earliest exchanges will be summarised");
  assert.equal(en.value, "72% of the conversation memory used");
  const usage = at(80, { dropped_turns: 6, full_tokens_est: 20000 });
  const done = meterText(contextMeter(usage), tr("fr"), contextInfo(usage));
  assert.equal(done.label, "Conversation longue : les premiers échanges sont résumés");
  assert.equal(done.lines[0], "Bird a résumé les 6 premiers échanges.");
  assert.equal(meterText(null, tr("fr")), null);
});
