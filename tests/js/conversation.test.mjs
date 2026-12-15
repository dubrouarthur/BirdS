// Conversation engine, pure part (conversation-data.js) and its strings (conversation-i18n.js). Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import * as C from "../../birds/web/static/conversation-data.js";
import { CONVERSATION_STRINGS } from "../../birds/web/static/conversation-i18n.js";

const u = (content, extra = {}) => ({ role: "user", content, ...extra });
const a = (content, extra = {}) => ({ role: "assistant", id: `a-${content}`, answer: { content }, ...extra });

test("strings: French and English have the same keys, all under cx.", () => {
  const fr = Object.keys(CONVERSATION_STRINGS.fr).sort();
  const en = Object.keys(CONVERSATION_STRINGS.en).sort();
  assert.deepEqual(fr, en);
  for (const k of fr) {
    assert.ok(k.startsWith("cx."), k);
    assert.ok(CONVERSATION_STRINGS.fr[k].trim() && CONVERSATION_STRINGS.en[k].trim(), k);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(CONVERSATION_STRINGS.fr[k]), vars(CONVERSATION_STRINGS.en[k]), k);
  }
});

test("R1: documents split into pending, in context and lost", () => {
  const d = C.contextDocs([{ name: "a" }, { name: "b", sent: true }, { name: "c", sent: true, lost: true }, { name: "d", lost: true }]);
  assert.deepEqual(d.pending.map((x) => x.name), ["a"]);
  assert.deepEqual(d.context.map((x) => x.name), ["b"]);
  assert.deepEqual(d.lost.map((x) => x.name), ["c", "d"]);
  assert.deepEqual(C.contextDocs(undefined), { pending: [], context: [], lost: [] });
});

test("R3: a regenerated answer keeps the first one as version 1/2", () => {
  const turns = [u("q1"), a("r1"), u("q2"), a("r2")];
  assert.equal(C.versionInfo(turns, 3), null);
  C.fork(turns, 3, [a("r2b")]);
  assert.deepEqual(turns.map((x) => x.content || x.answer.content), ["q1", "r1", "q2", "r2b"]);
  assert.deepEqual(C.versionInfo(turns, 3), { n: 2, at: 2 });
  assert.ok(C.switchVersion(turns, 3, 0));
  assert.equal(turns[3].answer.content, "r2");
  assert.deepEqual(C.versionInfo(turns, 3), { n: 2, at: 1 });
  assert.equal(C.switchVersion(turns, 3, 0), false); // already shown
  assert.equal(C.switchVersion(turns, 3, 5), false);
  assert.ok(C.switchVersion(turns, 3, 1));
  assert.equal(turns[3].answer.content, "r2b");
});

test("R3/R6: editing an earlier question branches the whole tail and gives it back as it was", () => {
  const turns = [u("q1"), a("r1"), u("q2"), a("r2")];
  C.fork(turns, 3, [a("r2b")]); // a regenerate deeper down
  C.fork(turns, 0, [u("q1 edited"), a("r1 new")]);
  assert.equal(turns.length, 2);
  assert.deepEqual(C.versionInfo(turns, 0), { n: 2, at: 2 });
  C.switchVersion(turns, 0, 0);
  assert.deepEqual(turns.map((x) => x.content || x.answer.content), ["q1", "r1", "q2", "r2b"]);
  assert.deepEqual(C.versionInfo(turns, 3), { n: 2, at: 2 }); // the nested group survived
  C.switchVersion(turns, 0, 1);
  assert.deepEqual(turns.map((x) => x.content || x.answer.content), ["q1 edited", "r1 new"]);
});

test("R3: at most MAX_VERSIONS versions, the first one kept", () => {
  const turns = [u("q"), a("v0")];
  for (let i = 1; i <= C.MAX_VERSIONS + 3; i++) C.fork(turns, 1, [a(`v${i}`)]);
  const g = turns[1].alts;
  assert.equal(g.list.length, C.MAX_VERSIONS);
  assert.equal(g.at, C.MAX_VERSIONS - 1);
  C.switchVersion(turns, 1, 0);
  assert.equal(turns[1].answer.content, "v0");
});

test("R3: mapTree reaches hidden versions; validGroup refuses a broken stored group", () => {
  const turns = [u("q"), a("r1")];
  C.fork(turns, 1, [a("r2")]);
  const seen = [];
  const out = C.mapTree(turns, (x) => (seen.push(x.content || x.answer.content), { ...x }));
  assert.deepEqual(seen.sort(), ["q", "r1", "r2"]);
  assert.ok(C.validGroup(out[1].alts, "assistant"));
  assert.equal(JSON.parse(JSON.stringify(out))[1].alts.list[1], null);
  assert.equal(C.validGroup({ list: [null], at: 0 }, "assistant"), false);
  assert.equal(C.validGroup({ list: [[u("x")], null], at: 1 }, "assistant"), false);
  assert.equal(C.validGroup({ list: [[a("x")], [a("y")]], at: 1 }, "assistant"), false);
});

test("R15: search ignores case and accents and gives a snippet", () => {
  const text = "Bonjour.\nLe plombier dit que la fuite vient du joint sous l'évier, il passe jeudi.";
  const hit = C.findIn(text, "FUITE");
  assert.equal(hit.match, "fuite");
  assert.ok(hit.before.endsWith("que la "));
  assert.ok(hit.after.startsWith(" vient du joint"));
  assert.equal(C.findIn(text, "evier").match, "évier");
  assert.equal(C.findIn(text, "zzz"), null);
  assert.equal(C.findIn(text, "  "), null);
  const conv = { turns: [u("Où est la fuite ?"), a("Sous l'évier."), u("x", { hidden: true })] };
  assert.equal(C.convText(conv), "Où est la fuite ?\nSous l'évier.");
});

test("R14: the proposed title is cleaned and checked, else the fallback", () => {
  assert.equal(C.cleanTitle("« Demande de congé vendredi »", "Écris un mail"), "Demande de congé vendredi");
  assert.equal(C.cleanTitle("Titre : **recette des crêpes**.", "x"), "Recette des crêpes");
  assert.equal(C.cleanTitle("", "fallback"), "fallback");
  assert.equal(C.cleanTitle("ok", "fallback"), "fallback");
  assert.equal(C.cleanTitle("a ".repeat(40), "fallback"), "fallback");
  assert.equal(C.cleanTitle("voir https://x.y", "fallback"), "fallback");
  assert.equal(C.cleanTitle("Budget 2026\nautre ligne", "f"), "Budget 2026");
});

test("R5: kept files are pruned by age, then oldest first to the byte cap", async () => {
  const { planPrune, KEEP_DAYS } = await import("../../birds/web/static/keep.js");
  const now = 1_000 * 86_400_000;
  const rows = [
    { key: "old", at: now - (KEEP_DAYS + 1) * 86_400_000, bytes: 10 },
    { key: "a", at: now - 3, bytes: 60 },
    { key: "b", at: now - 2, bytes: 30 },
    { key: "c", at: now - 1, bytes: 30 },
  ];
  assert.deepEqual(planPrune(rows, now, 100).sort(), ["a", "old"]);
  assert.deepEqual(planPrune(rows, now, 1000), ["old"]);
});

test("conversation language: the server's (user event) is kept and sent back; a pin from the interface is not", () => {
  // owner's report (02/12/2026): an English interface, « Fais une présentation sur Gérard Larcher… »
  const conv = { turns: [] };
  assert.deepEqual(C.convLangToSend(conv), {}); // first message: the server reads the text
  assert.equal(C.keepConvLang(conv, "fr", "text"), true);
  // « ajoute des images »: the conversation stays French, marked as read in the text
  assert.deepEqual(C.convLangToSend(conv), { conv_lang: "fr", conv_lang_src: "text" });
  assert.equal(C.keepConvLang(conv, undefined), false); // a user event without it (a resumed confirmation)
  assert.equal(C.keepConvLang(conv, "de"), false);
  assert.equal(conv.lang, "fr");
  // a conversation pinned by an older app from the interface's language: dropped, the server decides again
  const legacy = { turns: [], lang: "en" };
  assert.deepEqual(C.convLangToSend(legacy), {});
  assert.equal(legacy.lang, undefined);
  assert.deepEqual(C.convLangToSend(null), {});
});

test("conversation language: a provisional choice (« ok ») is kept and sent back as such", () => {
  // the text said nothing: the interface's language at that time, so the persona and a confirmation token do not
  // follow a later interface toggle; the first message that says the language replaces it once
  const conv = { turns: [] };
  assert.equal(C.keepConvLang(conv, "en", "ui"), true);
  assert.deepEqual(C.convLangToSend(conv), { conv_lang: "en", conv_lang_src: "ui" });
  assert.equal(C.keepConvLang(conv, "fr", "text"), true);
  assert.deepEqual(C.convLangToSend(conv), { conv_lang: "fr", conv_lang_src: "text" });
  assert.equal(C.keepConvLang({}, "fr"), true); // an event from an older server: a decision read in the text
});

test("title: editing the first question keeps a title the user typed, an automatic one follows the question", () => {
  const first = u("Cite trois fleuves de France.");
  // a rename (userTitled), whatever the title
  assert.equal(C.userTitled({ title: "Mes fleuves", titled: true, userTitled: true }, first), true);
  // the title Bird proposed: replaced by the new question, then proposed again
  assert.equal(C.userTitled({ title: "Fleuves de France", titled: true, proposed: "Fleuves de France" }, first), false);
  // the start of the question (no proposal yet)
  assert.equal(C.userTitled({ title: C.autoTitle(first.content) }, first), false);
  // saved before the flag existed: in doubt the user's words are kept, the start of the question is not
  assert.equal(C.userTitled({ title: "Mes fleuves", titled: true }, first), true);
  assert.equal(C.userTitled({ title: C.autoTitle(first.content), titled: true }, first), false);
  assert.equal(C.userTitled(null, first), false);
});

test("title: the start of a question, cut on a word", () => {
  assert.equal(C.autoTitle("  Cite   trois fleuves "), "Cite trois fleuves");
  const long = C.autoTitle("En trois phrases, qu'est-ce que la Bretagne a vécu au Moyen Âge et après ?");
  assert.ok(long.endsWith("…") && long.length <= 53, long);
});

test("deliverableTitle: a deck or document made by the answer names the conversation (no title call)", () => {
  const conv = { canvas: { list: { a1: { kind: "deck", cur: 0, versions: [{ n: 1, doc: { kind: "deck", title: "La tour Eiffel" } }] } } } };
  assert.equal(C.deliverableTitle(conv, { answer: { canvas: { aid: "a1", version: 1 } } }), "La tour Eiffel");
  assert.equal(C.deliverableTitle(conv, { answer: { canvas: { aid: "a1", doc: { kind: "doc", title: "Le métro" } } } }), "Le métro");
  const code = { canvas: { list: { c: { kind: "code", cur: 0, versions: [{ doc: { kind: "code", title: "index.html" } }] } } } };
  assert.equal(C.deliverableTitle(code, { answer: { canvas: { aid: "c" } } }), "");
  assert.equal(C.deliverableTitle(conv, { answer: { content: "texte" } }), "");
  assert.equal(C.deliverableTitle(conv, { answer: { canvas: { aid: "missing" } } }), "");
});

test("« Livrables »: every file of the conversation, newest first", () => {
  const conv = {
    turns: [
      { role: "user" },
      { role: "assistant", id: "a1", files: [{ name: "deck.pptx", preview: { kind: "slides", title: "Deck" } }], crew: {} },
      { role: "assistant", id: "a2", files: [{ name: "note.docx" }] },
    ],
  };
  assert.deepEqual(
    C.outputsOf(conv).map((d) => [d.name, d.kind, d.team]),
    [
      ["note.docx", "document", false],
      ["Deck", "deck", true],
    ],
  );
});

test("Office edit scripts stay downloadable without adding cards or inflating the inventory", () => {
  const files = ["budget-v2.xlsx", "budget-v2.pptx", "budget-v3.pptx", "budget-v3.script.txt",
    "budget-v4.pptx", "budget-v4.script.txt"].map((name, i) => ({name, data: "bytes"+i}));
  const step = {tool:"run_office_script",status:"done",info:{office:{how:"script",file:files[2].name}}};
  const widget = {type:"officeedit",how:"script",file:files[4].name,script:files[5].name};
  const turn = a("edited", {files, steps:[step], answer:{widgets:[widget]}});
  const question = u("Livre uniquement les deux versions corrigées");
  const conv = {turns:[question,turn]};
  assert.deepEqual(C.deliveryView(turn,question).scripts, [files[3],files[5]]);
  assert.deepEqual(C.outputsOf(conv).map(d=>d.index), [0,4]);
  assert.equal(C.outputsOf(conv,true), 2);
  assert.equal(C.outputsOf(conv)[1].version, 3);
  assert.deepEqual(C.deliveryView(turn,question,[files[0].name]).groups[0].indexes,[1,2,4]);
  assert.equal(files.length, 6);
  for (const q of ["Livre aussi les scripts", "Include the source code", "Joins budget-v4.script.txt"]) {
    assert.equal(C.outputsOf({turns:[u(q),turn]},true), 4);
  }
  for (const q of ["Livre sans les scripts", "No script, just the two files"]) {
    assert.equal(C.outputsOf({turns:[u(q),turn]},true), 2);
  }
  assert.equal(C.outputsOf({turns:[a("other",{files})]},true), 4);
  step.status = "error";
  widget.script = "other.script.txt";
  assert.equal(C.outputsOf(conv,true), 4);
  step.status = "done";
  delete files[2].data;
  assert.equal(C.outputsOf(conv,true), 4, "keep a script on its own if the matching document is missing");
});

test("PPTX reissues share a card, keeping the exact index of the selected file", () => {
  const deck = (name, title = "Coût 2026") => ({name, preview:{title}, data:"bytes"});
  const original = deck("cout-2026.pptx"), last = deck("cout-2026-2.pptx");
  const files = [original, deck("annexe.pptx"), last, deck("cout-2027.pptx"),
    deck("cout-2026-3.pptx", "Projet distinct"), deck("cout-2026.pdf")];
  const turn = a("new", {files});
  const conv = {turns:[a("old", {files:[original]}), turn]};
  assert.deepEqual(C.outputsOf(conv).map(d=>d.index), [2,1,3,4,5,0]);
  assert.equal(C.outputsOf(conv,true), 6);
  assert.equal(C.outputsOf(conv)[0].version, 2);
  turn.ui = {deckPicks:new WeakMap([[last, original]])};
  assert.equal(C.outputsOf(conv)[0].index, 0);
  const newer = {...deck("cout-2026-v3.pptx"), nativeEdit:true};
  files.unshift(newer);
  assert.equal(C.outputsOf(conv)[0].index, 0, "new saved edits take priority");
  newer.data = null;
  assert.equal(C.outputsOf(conv)[0].index, 3, "missing bytes do not hide an available file");
  assert.equal(C.outputsOf(conv)[0].version, 3);
  assert.doesNotMatch(JSON.stringify(C.outputsOf(conv)), /bytes/);
  const years = ["2025", "2026"].map(y=>deck("bilan-" + y + ".pptx", "Bilan"));
  assert.equal(C.outputsOf({turns:[a("annual", {files:years})]}, true), 2);
});

test("Livrables hides duplicates in their own turn only and shares a chronological count with Session", () => {
  const conv = {
    canvas: { list: { d: { aid: "d", kind: "doc", versions: [{ at: 20, doc: { title: "Résumé" } }] } } },
    turns: [
      a("old", { ts: 10, files: [{ name: "rapport.docx" }] }),
      a("canvas", { ts: 20, answer: { canvas: { aid: "d", files: ["rapport.docx"] } }, files: [{ name: "rapport.docx" }] }),
      a("draft", { ts: 30, answer: { draft_email: { subject: "Invitation", to: ["mail@example.org"] } } }),
      a("sheet", { ts: 40, files: [null, { name: "data.xlsm", preview: { kind: "document" }, data: "bytes" }] }),
      a("new", { ts: 50, files: [{ name: "rapport.docx" }] }),
    ],
  };
  const out = C.outputsOf(conv);
  assert.equal(C.outputsOf(conv, true), out.length);
  assert.deepEqual(out.map(r => [r.kind, r.name, r.turn]), [
    ["document", "rapport.docx", "a-new"],
    ["sheet", "data.xlsm", "a-sheet"],
    ["mail", "Invitation", "a-draft"],
    ["document", "Résumé", undefined],
    ["document", "rapport.docx", "a-old"],
  ]);
  assert.equal(out[1].index, 1);
  assert.doesNotMatch(JSON.stringify(out), /mail@example.org|bytes/);
});


test("tool research stays out of the thread unless the user asks for an encyclopedia card", () => {
  const deity = {type:"entity",title:"Hermès"}, brand = {type:"entity",title:"Hermès International"};
  const book = {type:"workbook"}, cards = [deity, brand, book];
  const turn = {role:"assistant", status:"running"};
  const show = (text, list=cards) => C.resultCards([u("Fiches"), {role:"assistant"}, u(text), turn], turn, list);
  assert.deepEqual(show("Prépare un diaporama sur les sacs de luxe."), [book]);
  turn.status = "done";
  turn.answer = {content:"Here it is."};
  turn.files = [{name:"Hermes.pptx"}];
  for (const q of ["Show me these slides", "Fiche de synthèse", "Sans fiche encyclopédique",
    "Crée la fiche produit", "No encyclopedia cards please", "Quel chiffre d’affaires ?"]) {
    assert.deepEqual(show(q), [book]);
  }
  assert.deepEqual(show("Affiche la fiche d’Hermès International"), [brand,book]);
  assert.deepEqual(show("Show me an encyclopedia card for the company"), [brand,book]);
  assert.deepEqual(show("Montre les deux fiches"), cards);
  assert.deepEqual(show("Show me both Wikipedia cards"), cards);
  turn.answer = {content:""};
  assert.deepEqual(show("Une présentation", [brand]), []);
  turn.files = [];
  assert.deepEqual(show("Hermès International ?", [brand]), [brand]);
  assert.deepEqual(show("Ne montre pas de fiche", [brand]), []);
});
