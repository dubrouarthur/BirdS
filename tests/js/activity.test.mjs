// While Bird is still working on a turn (owner, 07/12/2026): the one activity line, the grouped steps, the folded
// summary, the long-wait line, the checklist's compact progress. Pure rules (activity-data.js), with the words of
// both languages checked. Run: node --test tests/js/*.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import { STRINGS, makeT } from "../../birds/web/static/i18n.js";
import {
  SLOW_AFTER_S,
  SLOWER_AFTER_S,
  TIME_AFTER_S,
  activityNow,
  activitySummary,
  applyThinkEvent,
  beforeAnswer,
  endThinking,
  LIVE_KEEP,
  thinkingTail,
  groupSteps,
  hasWork,
  isFailure,
  isInternal,
  planProgress,
  reasoningPeek,
  showsTime,
  slowKey,
  stepTarget,
} from "../../birds/web/static/activity-data.js";

const tr = (lang) => {
  const t = makeT(() => lang);
  return (key, vars) => t(key, vars).replace(/[\u00a0\u202f]/g, " "); // French spaces before « : » read as plain ones here
};
const T = { fr: tr("fr"), en: tr("en") };
const search = (index, query, status = "done", info = {}) => ({ index, tool: "web_search", arguments: { query }, status, info });
const read = (index, url, status = "done", extra = {}) => ({ index, tool: "read_page", arguments: { url }, status, info: {}, ...extra });
const refused = (index, tool = "make_chart") => ({ index, tool, arguments: {}, status: "error", code: null, info: { internal: true }, summary: "Tool make_chart is not offered for this request." });
const failed = (index) => read(index, "https://www.lesechos.fr/x", "error", { code: "page_timeout", summary: "La page n'a pas répondu à temps", info: { code: "page_timeout" } });
// the session the owner saw: six steps of which five near-identical searches, two refusals in the middle
const SESSION = [
  search(0, "TotalEnergies résultat net 2024", "empty", { code: "empty" }),
  search(1, "TotalEnergies résultat net 2024 communiqué", "done", { ladder: "narrow" }),
  refused(2),
  refused(3),
  search(4, "TotalEnergies résultat net ajusté 2024", "done", { ladder: "narrow" }),
  search(5, "TotalEnergies résultats annuels 2024", "done", { ladder: "narrow" }),
  search(6, "TotalEnergies net income 2024", "running", { ladder: "other_language" }),
];

test("an internal refusal is not a failure; a provider's failure is; a refused file keeps its retry card", () => {
  assert.ok(isInternal(refused(0)) && !isFailure(refused(0)));
  assert.ok(isFailure(failed(0)) && !isInternal(failed(0)));
  assert.ok(!isInternal(search(0, "x")) && !isFailure(search(0, "x", "empty")));
  // an older page's event (no flag) stays what it was: a failure, never silently hidden
  assert.ok(isFailure({ tool: "web_search", status: "error", info: {} }));
  assert.ok(!isInternal(refused(0, "make_slides")), "« Le fichier n'a pas été créé » keeps its card");
});

test("five searches around two refusals fold into ONE row, the refusals into one quiet line", () => {
  const rows = groupSteps(SESSION);
  assert.equal(rows.length, 2);
  assert.equal(rows[0].kind, "search");
  assert.equal(rows[0].steps.length, 5);
  assert.equal(rows[0].status, "running");
  assert.deepEqual(rows[1], { quiet: true, tool: "make_chart", n: 2 });
  // finished: the group is done as soon as one search found something
  const done = groupSteps(SESSION.map((s) => (s.status === "running" ? { ...s, status: "done" } : s)));
  assert.equal(done[0].status, "done");
  assert.equal(groupSteps([search(0, "a", "empty"), search(1, "b", "empty")])[0].status, "empty");
});

test("groups follow the order of the work: searches, pages, another tool, searches again", () => {
  const rows = groupSteps([
    search(0, "a"), search(1, "b"), read(2, "https://a.fr/1"), failed(3),
    { index: 4, tool: "make_chart", arguments: { title: "T" }, status: "done", info: {} },
    search(5, "c"),
  ]);
  assert.deepEqual(rows.map((r) => [r.kind, r.steps.length, r.status]), [["search", 2, "done"], ["read", 2, "done"], ["", 1, "done"], ["search", 1, "done"]]);
  // a suspicious page keeps its own row (its warning must be seen); a team's steps are not the turn's
  const flagged = groupSteps([read(0, "https://a.fr"), { ...read(1, "https://b.fr"), flags: ["possible_injection"] }, read(2, "https://c.fr")]);
  assert.deepEqual(flagged.map((r) => r.steps.length), [1, 1, 1]);
  assert.equal(groupSteps([{ ...search(0, "a"), agent: "a1" }]).length, 0);
  assert.deepEqual(groupSteps(null), []);
});

test("the activity says what Bird is doing now, from the events only", () => {
  const turn = (extra) => ({ status: "running", steps: [], text: "", reasoning: "", ...extra });
  assert.equal(activityNow(turn()).state, "starting");
  // « Réflexion » once a reasoning is really seen; a turn only ALLOWED to reason says nothing it did not do
  assert.equal(activityNow(turn({ thinking: true })).key, "live.starting");
  assert.equal(activityNow(turn({ thinking: true, thinkingLive: "" })).key, "act.thinking");
  assert.equal(activityNow(turn({ reasoning: "Je compare." })).key, "act.thinking");
  // the whole answer is in (the stream's text is emptied a few events before the turn ends): still « writing », so
  // the folded summary stays; it never comes back as « Bird lit les résultats et rédige… » over a finished answer
  assert.equal(activityNow(turn({ steps: [search(0, "a")], text: "", answer: { content: "Voici." } })).state, "writing");
  assert.equal(activityNow(turn({ text: "", answer: { content: "Voici." } })).state, "writing");
  assert.deepEqual(activityNow(turn({ flight: { level: "faucon" } })).vars, { level: "faucon" });
  // a search: its words; a retry: a quiet line (« 5ᵉ recherche », « nouvel essai · autre langue »)
  const now = activityNow(turn({ steps: SESSION }));
  assert.equal(now.state, "tool");
  assert.equal(T.fr(now.key, now.vars), "Recherche : TotalEnergies net income 2024");
  assert.equal(T.en(now.key, now.vars), "Searching: TotalEnergies net income 2024");
  assert.deepEqual(now.ctx.map((c) => T.fr(c.key, c.vars)), ["5ᵉ recherche", "nouvel essai · autre langue"]);
  assert.equal(activityNow(turn({ steps: [search(0, "a", "running")] })).ctx.length, 0, "a first search has no counter");
  // pages
  const one = activityNow(turn({ steps: [read(0, "https://www.totalenergies.com/fr/r", "running")] }));
  assert.equal(T.fr(one.key, one.vars), "Lecture : totalenergies.com");
  const two = activityNow(turn({ steps: [read(0, "https://a.fr", "running"), read(1, "https://b.fr", "running")] }));
  assert.equal(T.fr(two.key, two.vars), "Lecture de 2 pages");
  // another tool keeps its own sentence (turns' i18n « live.<tool> »): the key is left to the caller
  const deck = activityNow(turn({ steps: [{ index: 0, tool: "make_slides", arguments: { title: "Bilan" }, status: "running" }] }));
  assert.equal(deck.key, "");
  assert.equal(deck.vars.what, "Bilan");
  // tools ended, nothing written yet; then the answer writes
  assert.equal(activityNow(turn({ steps: [search(0, "a")] })).state, "results");
  assert.equal(activityNow(turn({ steps: [search(0, "a")], text: "Voici" })).state, "writing");
  assert.equal(activityNow(turn({ live: { state: "waking" } })).state, "waking");
});

test("a draft sent back: re-reading, the complementary search named, what was missing said", () => {
  const base = { status: "running", text: "Premier jet entier.", redraft: true, steps: [search(0, "a")] };
  const check = { action: "search", missing: ["2021", "2020"], steps: 1 };
  const a = activityNow({ ...base, checking: check });
  assert.equal(a.state, "review");
  assert.equal(T.fr(a.key), "Relecture de la réponse : Bird cherche ce qui manque");
  assert.equal(T.fr(a.ctx[0].key, a.ctx[0].vars), "À compléter : 2021 · 2020");
  assert.equal(T.fr(activityNow({ ...base, checking: { action: "rewrite", missing: [], steps: 1 } }).key), "Relecture de la réponse");
  // the new search, while the draft stays on screen
  const b = activityNow({ ...base, checking: check, steps: [search(0, "a"), search(1, "résultat net 2021 2020", "running")] });
  assert.equal(T.fr(b.key, b.vars), "Recherche complémentaire : résultat net 2021 2020");
  assert.equal(T.fr(b.ctx[0].key, b.ctx[0].vars), "À compléter : 2021 · 2020");
  // it ended: Bird completes its answer (never « Bird écrit » over a draft that has not moved)
  const c = activityNow({ ...base, checking: check, steps: [search(0, "a"), search(1, "b")] });
  assert.equal(c.state, "review");
  assert.equal(T.fr(c.key), "Bird complète sa réponse");
});

test("the folded line counts what really happened: thought, searches, pages, sources, what did not come through", () => {
  const turn = { thought_s: 12.4, steps: [...SESSION.map((s) => ({ ...s, status: s.status === "running" ? "done" : s.status })), read(7, "https://a.fr"), failed(8)] };
  const fr = (t) => activitySummary(t).map((p) => (/^act\.sum\.(thought|worked)$/.test(p.key) ? T.fr(p.key, { time: `${p.vars.s} s` }) : T.fr(p.key, p.vars))).join(" · ");
  assert.equal(fr(turn), "A travaillé 12 s · 5 recherches · 1 page lue · 1 étape sans résultat");
  // the sources are counted once the answer is here, never guessed while it writes
  assert.equal(fr({ ...turn, answer: { sources: [{}, {}] } }), "A travaillé 12 s · 5 recherches · 1 page lue · 2 sources · 1 étape sans résultat");
  // refusals count for nothing; other tools are named (the caller writes their label)
  assert.deepEqual(activitySummary({ steps: [refused(0), refused(1)] }), []);
  assert.deepEqual(activitySummary({ steps: [{ tool: "make_chart", status: "done" }, { tool: "make_chart", status: "done" }] }), [{ key: "act.sum.tool", vars: { tool: "make_chart" } }]);
  assert.deepEqual(activitySummary({ steps: [search(0, "a")] }).map((p) => T.en(p.key, p.vars)), ["1 search"]);
  assert.deepEqual(activitySummary({ thought_s: 0.4, steps: [] }), [], "a quick answer says nothing");
  assert.ok(!hasWork({ steps: [], reasoning: " " }) && hasWork({ steps: [], reasoning: "Je compare." }) && hasWork({ steps: [search(0, "a")] }));
});

test("the timer waits 8 s, the long-wait line 20 s, the way out 60 s; each says what still runs", () => {
  assert.ok(TIME_AFTER_S === 8 && SLOW_AFTER_S === 20 && SLOWER_AFTER_S === 60);
  assert.ok(!showsTime(7.9, "thinking") && showsTime(8, "thinking") && showsTime(0, "waking"));
  assert.equal(slowKey(19, "thinking"), "");
  assert.equal(slowKey(20, "thinking"), "act.slow.think");
  assert.equal(slowKey(25, "starting"), "act.slow.think");
  assert.equal(slowKey(25, "results"), "act.slow.think");
  assert.equal(slowKey(25, "tool"), "act.slow.tool");
  assert.equal(slowKey(25, "review"), "act.slow.review");
  assert.equal(slowKey(60, "tool"), "act.slower");
  assert.equal(slowKey(90, "writing"), "", "the answer writes: nothing to reassure about");
  assert.equal(slowKey(90, "waking"), "", "a wake-up has its own line");
  assert.match(T.fr("act.slower"), /Arrêter/);
  assert.match(T.en("act.slower"), /Stop/);
});

test("the live reasoning is a short plain summary: no tags, no bullets, the last thoughts", () => {
  assert.equal(reasoningPeek(""), "");
  assert.equal(reasoningPeek("<think>\n- **Comparer** les périmètres\n- Vérifier l'unité\n</think>"), "Comparer les périmètres Vérifier l'unité");
  assert.equal(reasoningPeek("Premier temps.\n\nJe compare d'abord les périmètres."), "Je compare d'abord les périmètres.");
  assert.equal(reasoningPeek("<|channel|>analysis\n\n```json\n{\"a\":1}\n```\n\nPuis je conclus."), "Puis je conclus.");
  // a long last thought shows its END (as the live text did): the line never jumps back to an older sentence
  const long = reasoningPeek(`${"mot ".repeat(200)}la fin.`);
  assert.ok(long.length <= 321 && long.startsWith("…") && long.endsWith("la fin."), long);
});

test("the checklist: « 2 / 3 », the item in hand, nothing claimed once the turn has ended", () => {
  const plan = (...s) => ({ items: s.map((status, i) => ({ label: `i${i}`, status })) });
  assert.deepEqual(planProgress(plan("done", "running", "todo"), true), { done: 1, total: 3, current: 1, busy: true });
  // no item said to be running: the next one to do is highlighted, never announced as « en cours »
  assert.deepEqual(planProgress(plan("done", "todo", "todo"), true), { done: 1, total: 3, current: 1, busy: false });
  assert.deepEqual(planProgress(plan("done", "done", "todo"), false), { done: 2, total: 3, current: -1, busy: false });
  assert.deepEqual(planProgress(null, true), { done: 0, total: 0, current: -1, busy: false });
  // Stop or a failure while an item was « en cours »: nothing is in hand any more (this crashed the turn's drawing)
  assert.deepEqual(planProgress(plan("running", "todo"), false), { done: 0, total: 2, current: -1, busy: false });
  // ONE count, the same words for the eye and the screen reader (was « 1 / 2 » beside « 1 sur 2 faites »)
  assert.equal(T.fr("plan.count.short", { done: 2, total: 3 }), "2 sur 3");
  assert.equal(T.en("plan.count.short", { done: 2, total: 3 }), "2 of 3");
  assert.equal(T.fr("plan.left", { items: "tableau" }), "Reste à faire : tableau");
  assert.equal(T.en("plan.left", { items: "table" }), "Still to do: table");
  for (const lang of ["fr", "en"]) assert.doesNotMatch(STRINGS[lang]["plan.left"] + STRINGS[lang]["plan.status.failed"], /manque|missing|échec|failed|Partiellement|Partly/i);
});

test("what a step is about; every activity word exists in both languages, calm and without jargon", () => {
  assert.equal(stepTarget(read(0, "https://www.lesechos.fr/a/b")), "lesechos.fr");
  assert.equal(stepTarget({ tool: "draft_email", arguments: { to: ["a@b.fr"], subject: "Bilan" } }), "a@b.fr — Bilan");
  assert.equal(stepTarget({ tool: "x", arguments: { url: "javascript:alert(1)" } }), "javascript:alert(1)"); // shown as text only
  const keys = Object.keys(STRINGS.fr).filter((k) => k.startsWith("act."));
  assert.ok(keys.length >= 25);
  for (const k of [...keys, "plan.count.short"]) {
    assert.ok(STRINGS.en[k], `EN ${k}`);
    for (const lang of ["fr", "en"]) assert.doesNotMatch(STRINGS[lang][k], /échec|erreur|failed|error|GPU|serveur|server/i, `${lang} ${k}`);
  }
});

test("« A réfléchi » only for a pure reasoning; « A travaillé » as soon as tools ran or a draft was sent back", () => {
  const fr = (t) => activitySummary(t).map((p) => T.fr(p.key, { ...p.vars, time: `${p.vars.s} s` }))[0];
  assert.equal(beforeAnswer({ steps: [], reasoning: "Je compare les périmètres." }), "thought");
  assert.equal(fr({ thought_s: 6.2, steps: [], reasoning: "Je compare." }), "A réfléchi 6 s");
  assert.equal(T.en("act.sum.thought", { time: "6 s" }), "Thought for 6 s");
  // tools ran (an internal refusal too: its time is in the count), a first draft was re-read, or nothing was reasoned
  assert.equal(beforeAnswer({ steps: [search(0, "a")], reasoning: "Je cherche." }), "worked");
  assert.equal(beforeAnswer({ steps: [refused(0)], reasoning: "Je cherche." }), "worked");
  assert.equal(beforeAnswer({ steps: [], reasoning: "Je relis.", worked: true }), "worked");
  assert.equal(beforeAnswer({ steps: [], reasoning: "Je relis.", redraft: true }), "worked");
  assert.equal(beforeAnswer({ steps: [], reasoning: "" }), "worked");
  assert.equal(fr({ thought_s: 12.4, steps: [search(0, "a")], reasoning: "x" }), "A travaillé 12 s");
  assert.equal(T.en("act.sum.worked", { time: "12 s" }), "Worked for 12 s");
  // a team's steps are its own: they do not make the turn's line « worked »
  assert.equal(beforeAnswer({ steps: [{ ...search(0, "a"), agent: "a1" }], reasoning: "Je compare." }), "thought");
});

test("the reasoning while it is written: pieces add up, « start » begins again, the end drops the live text", () => {
  const turn = { reasoning: "" };
  assert.equal(applyThinkEvent(turn, { type: "reasoning_live", start: true }), false, "nothing was shown yet");
  assert.equal(turn.thinkingLive, "");
  assert.ok(applyThinkEvent(turn, { type: "reasoning_live", content: "Je compare " }));
  assert.ok(applyThinkEvent(turn, { type: "reasoning_live", content: "les périmètres." }));
  assert.equal(turn.thinkingLive, "Je compare les périmètres.");
  // a new generation: the live text starts over
  assert.ok(applyThinkEvent(turn, { type: "reasoning_live", start: true }));
  assert.equal(turn.thinkingLive, "");
  // anything else changes nothing: another event, no content, a content that is not a text
  for (const ev of [{ type: "reasoning", content: "x" }, { type: "reasoning_live" }, { type: "reasoning_live", content: 3 }, null])
    assert.equal(applyThinkEvent(turn, ev), false);
  assert.equal(turn.thinkingLive, "");
  // memory is bounded: the tail is all the line shows
  applyThinkEvent(turn, { type: "reasoning_live", content: "a".repeat(LIVE_KEEP) });
  applyThinkEvent(turn, { type: "reasoning_live", content: " fin" });
  assert.equal(turn.thinkingLive.length, LIVE_KEEP);
  assert.ok(turn.thinkingLive.endsWith(" fin"));
  endThinking(turn);
  assert.ok(!("thinkingLive" in turn), "transient: gone with the whole reasoning, the answer, an error, Stop");
  assert.equal(turn.reasoning, "", "the live text is never the reasoning the turn keeps");
  endThinking(null); // an old server never sends reasoning_live: nothing to end
});

test("the live reasoning shows its freshest words, plain: the tail, no tag, no bullet, no code", () => {
  assert.equal(thinkingTail(""), "");
  assert.equal(thinkingTail("<think>Je compare **les périmètres**.\n\n- puis les `unités`\n2. enfin le change"), "Je compare les périmètres. puis les unités enfin le change");
  assert.equal(thinkingTail("Je vérifie <thi"), "Je vérifie", "a tag cut by the stream is not shown");
  assert.equal(thinkingTail("Avant ```python\nprint(1)\n``` après ```js\nlet a"), "Avant après", "code, even unfinished, is left out");
  const long = Array.from({ length: 80 }, (_, i) => `mot${i}`).join(" ");
  const tail = thinkingTail(long, 60);
  assert.ok(tail.startsWith("…mot") && tail.endsWith("mot79") && tail.length <= 61, tail);
  assert.ok(!/…mot\d*\s*$/.test(tail) && /^…mot\d+ /.test(tail), "cut at a whole word");
  // the summary of a finished reasoning is unchanged
  assert.equal(reasoningPeek("<think>Un.\n\n- Deux **points**"), "Deux points");
  // a tool's or a column's name keeps its underscores; a table is read as words, never as bars and rules; the inside
  // of a script is not even text
  assert.equal(thinkingTail("J'appelle `make_sheet` puis _vérifie_ résultat_net."), "J'appelle make_sheet puis vérifie résultat_net.");
  assert.equal(thinkingTail("Voici :\n\n| Année | Résultat |\n| --- | ---: |\n| 2024 | 15,8 |\n\nFin."), "Voici : Année, Résultat. 2024, 15,8. Fin.");
  assert.equal(thinkingTail("Avant <script>alert(1)</script> <b>après</b>"), "Avant après");
  assert.equal(reasoningPeek("| a | b |\n|---|---|\n| 1 | 2 |"), "a, b. 1, 2.");
});
