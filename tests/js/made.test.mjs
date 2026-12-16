// The files Bird delivered earlier travel back with the next message (made-data.js, docs/HARNESS.md § 32): the newest
// first, one per name, within the request's budget; a file the canvas has moved on from is left out. Pure rules.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  MADE_MAX, madeFiles, mediaWithin, namesFormat, bindReview, madePayload,
  reviewDocs, reviewError, reviewFor, reviewName, selectForReview, nextOfficeName, turnDocs, withOriginals,
} from "../../birds/web/static/made-data.js";
import { workbookDocs, workbookRecord, setOpenWorkbook } from "../../birds/web/static/workbook-core.js";

const file = (name, data = "QUJD") => ({ name, data, mime: "application/octet-stream" });
const bird = (...files) => ({ role: "assistant", content: "", files });
const me = (content) => ({ role: "user", content });

test("a translation version is not a request for the source, even after losing the edited bytes", () => {
  for (const ext of ["pptx", "docx"]) {
    const old = {name:"Plan." + ext, content:"VjE=", encoding:"base64", sent:true};
    const copy = {...file("Plan-v2." + ext, "VjI="), nativeEdit:true, originalUpload:old.name};
    const lastUser = me(""), turn = bird();
    const conv = {attachments:[old], turns:[bird(copy), lastUser, turn]};
    const send = text => {
      lastUser.content = text;
      const docs = turnDocs(conv, null, text);
      return [docs, madePayload(conv, turn, {docs, lastUser}).made?.map(f => f.name)];
    };
    for (const q of ["Fais une version en français", "Make an English version", "Convert the latest version to PDF",
      "Translate into French and keep the original layout", "Traduis en gardant la mise en page originale"])
      assert.deepEqual(send(q), [[], [copy.name]]);
    copy.data = null;
    for (const q of ["Traduis-la en français", "Translate " + copy.name + " into French", "Convert the latest version to PDF"])
      assert.deepEqual(send(q), [[], undefined]);
    for (const q of ["Translate the original", "Traduis la première version", "Convert the previous version", "Compare les versions", "Export V1"])
      assert.deepEqual(send(q), [[old], undefined]);
    old.sent = false;
    assert.deepEqual(send("Translate the latest version"), [[old], undefined]);
    // The composer flips sent before prepareTurn builds the payload.
    old.sent = true;
    lastUser.attachments = [{name:old.name}];
    assert.deepEqual(send("Translate this upload"), [[old], undefined]);
    copy.data = "VjI=";
    assert.deepEqual(send("Translate this upload"), [[old], [copy.name]]);
  }
});

test("manual revisions keep independent families and explicit version requests", () => {
  const v2 = {...file("Plan-v2.pptx"), nativeEdit:true};
  const v3 = {...file("Plan-v3.pptx"), nativeEdit:true};
  const other = {...file("Other-v2.pptx"), nativeEdit:true};
  const lastUser = me("Translate the latest version"), turn = bird();
  const conv = {turns:[bird(v3,v2,file("Plan.pptx")), bird(other,file("Other.pptx")), lastUser, turn]};
  const send = () => madePayload(conv,turn,{docs:[],lastUser}).made.map(f => f.name);
  assert.deepEqual(send(), [other.name,v3.name]);
  for (const text of ["Traduis la version 2", "Translate Plan-v2.pptx into French"]) {
    lastUser.content = text;
    assert.deepEqual(send(), [other.name,v3.name,v2.name]);
  }
});

test("a generated revision supersedes the earlier upload even without a manual edit", () => {
  const old = {name:"Plan.pptx", encoding:"base64", content:"VjE=", sent:true};
  const another = {...old, name:"Plan.docx"};
  const conv = {attachments:[old,another],turns:[bird(file("Plan-v2.pptx", null))]};
  assert.deepEqual(turnDocs(conv,null,"Translate into English"), [another]);
  assert.deepEqual(turnDocs(conv,null,"Compare versions"), [old,another]);
  assert.deepEqual(turnDocs(conv,null,"Traduis la V1"), [old,another]);
  conv.turns.push({...me("Nouveau"),attachments:[{name:old.name}]});
  assert.deepEqual(turnDocs(conv,null,"Traduis ce fichier"), [old,another]);
});

test("a generated V3 supersedes the native V2 even if V3 cannot be sent", () => {
  const original = {name:"Plan.pptx",content:"VjE=",encoding:"base64",sent:true};
  const v2 = {...file("Plan-v2.pptx"), nativeEdit:true, originalUpload:original.name};
  const v3 = file("Plan-v3.pptx", null);
  const lastUser = me("Traduis la dernière version en anglais"), turn = bird();
  const conv = {attachments:[original], turns:[bird(v2), bird(v3), lastUser, turn]};
  const send = () => {
    const docs = turnDocs(conv, null, lastUser.content);
    assert.deepEqual(docs, []);
    return madePayload(conv,turn,{docs,lastUser,health:ui.health}).made?.map(f => f.name);
  };
  assert.equal(send(), undefined);
  v3.data = "AAAA".repeat(5); // 20 characters for a 16-character base64 budget.
  assert.equal(send(), undefined);
  v3.data = "VjM=";
  assert.deepEqual(send(), [v3.name]);
  assert.equal(nextOfficeName(conv,v2), "Plan-v4.pptx");
  lastUser.content = "Convert V2 to PDF";
  assert.deepEqual(send(), [v3.name, v2.name]);
});

test("a missing copy never falls back to a homonym or generator, including an explicit request for V2", () => {
  const base = file("Plan.pptx");
  const v2 = {...file("Plan-v2.pptx", null), nativeEdit:true};
  const other = file("Other.docx");
  const lastUser = me("Traduis Plan-v2.pptx en anglais"), turn = bird();
  const conv = {turns:[bird(base,other), bird(file(v2.name)), bird(v2), lastUser, turn]};
  const send = () => madePayload(conv,turn,{docs:[],lastUser}).made?.map(f => f.name);
  assert.deepEqual(send(), [other.name]);
  v2.data = "VjI=";
  assert.deepEqual(send(), [v2.name,other.name]);
  lastUser.content = "Compare versions";
  assert.deepEqual(send(), [v2.name,base.name,other.name]);
});

test("the native revision replaces stale sources unless both versions are requested", () => {
  const before = file("Plan.pptx"), after = {...file("Plan-v2.pptx","QUJE"),nativeEdit:true};
  const lastUser = me("Change le titre"), turn = bird();
  const conv = {turns:[bird(after,before),lastUser,turn]};
  assert.equal(nextOfficeName(conv,before),"Plan-v3.pptx");
  const send = () => madePayload(conv,turn,{docs:[],lastUser}).made?.map(f=>f.name);
  assert.deepEqual(send(),[after.name]);
  after.data = null;
  assert.equal(send(),undefined);
  after.data = "QUJE";
  lastUser.content = "Compare les versions";
  assert.deepEqual(send(),[after.name,before.name]);
});

const ui = { prefs: { lang: "fr" }, health: { limits: { max_binary_chars: 200_016 } } };
function prepare(conv, selected) {
  const prompt = "Modifie « " + reviewName(conv, selected) + " ».\nPage 1 — Correction\nConserve le reste et fournis une nouvelle version modifiable.";
  selectForReview(conv, selected, prompt);
  return { prompt, target: reviewFor(conv, prompt) };
}

test("the selected original outranks homonyms and recent files, including a newer canvas", () => {
  const source = file("Résumé.docx", "YQ==");
  const conv = { turns: [
    bird(source), bird(file("Resume-v2.docx", "Yg==")),
    bird(file("RESUME-v1.docx"), file("Resume.docx")),
    ...Array.from({ length: 10 }, (_, n) => bird(file("annexe" + n + ".pdf"))),
  ] };
  const before = JSON.stringify(conv);
  const { prompt, target } = prepare(conv, source);
  assert.equal(JSON.stringify(conv), before);
  assert.match(prompt, /« Resume-v1.docx »/);
  assert.equal(reviewError(target, conv, ui), "");
  const lastUser = me(prompt + "\nMerci");
  bindReview(lastUser, target);
  bindReview(conv, null);
  const turn = bird();
  conv.turns.push(lastUser, turn);
  const sent = madePayload(conv, turn, {
    lastUser, target: reviewFor(lastUser, lastUser.content), docs: [], resend: true,
    canvas: { payload() { assert.fail("do not rebuild from the canvas"); }, fileStale: () => true },
  });
  assert.deepEqual(sent, { made: [
    { name:"Resume-v1.docx", content: source.data, turn:0 },
    { name:"Resume-v2.docx", content:"Yg==", turn:1 },
  ] });
  assert.equal(madeFiles(conv.turns, { target, budget: 1024 }).length, MADE_MAX);
  assert.deepEqual(madeFiles(conv.turns, { target, budget: 4 }), sent.made.slice(0, 1));
  assert.deepEqual(madeFiles(conv.turns, { target, budget: 3 }), []);
  assert.equal(madeFiles(conv.turns, { budget: 1024 })[0].name, "annexe9.pdf");
});

test("the numbered slide deck remains explicit, even with other copies of that exact version", () => {
  const selected = file("Deck-v2.pptx", "YQ==");
  const conv = { turns: [bird(file("Deck.pptx")), bird(selected), bird(file("DECK-v2.pptx")), bird(file("Deck-v4.pptx"))] };
  const { target } = prepare(conv, selected);
  assert.deepEqual(madeFiles(conv.turns, { budget: 12, target }), [
    { name:"Deck-v2.pptx", content:"YQ==", turn:1 },
    { name:"Deck-v4.pptx", content:"QUJD", turn:3 },
    { name:"Deck.pptx", content:"QUJD", turn:0 },
  ]);
  assert.equal(reviewName({ turns:[bird(selected)] }, selected), selected.name);
  const unique = file("Budget.pptx");
  assert.equal(reviewName({ turns:[bird(unique)] }, unique), unique.name);
});

test("the composer keeps edited notes bound but never guesses when a reference is lost or invalid", () => {
  const source = file("Notes.docx");
  const conv = { turns:[bird(source)] };
  const { prompt, target } = prepare(conv, source);
  assert.equal(reviewFor(conv, "Dear Bird\n" + prompt.replace("Correction", "Correction B")), target);
  assert.equal(reviewFor(conv, "unrelated"), null);
  assert.match(reviewError(reviewFor(conv, prompt + "\n" + prompt), conv, ui), /un document/);
  assert.match(reviewError(reviewFor(conv, prompt.replace("Notes", "Plan")), conv, ui), /Rouvrez/);
  const restored = JSON.parse(JSON.stringify(conv));
  assert.match(reviewError(reviewFor(restored, prompt), restored, ui), /Rouvrez/);
  assert.match(reviewError(target, conv, ui, [], true), /tour/);
  source.data = "YQ==";
  assert.match(reviewError(target, conv, ui), /Rouvrez/);
  source.data = "QUJD";
  conv.turns.push(bird(file("Notes-v2.docx")));
  assert.match(reviewError(target, conv, ui), /Rouvrez/);
  conv.turns[0].hidden = true;
  assert.match(reviewError(target, conv, ui), /Rouvrez/);
});

test("binary room includes attachments and images, excludes old duplicate sources and blocks fresh duplicates", () => {
  const source = file("Plan.pptx", "A".repeat(12));
  const old = { name:"Plan.pptx", content:"Yg==", encoding:"base64", sent:true };
  const attachment = { ...old, name:"source.pdf" };
  const conv = { turns:[bird(source)], attachments:[old, attachment] };
  const { target } = prepare(conv, source);
  assert.equal(reviewError(target, conv, ui), "");
  assert.match(reviewError(target, conv, ui, [{url:"A"}]), /volumineux/);
  assert.deepEqual(reviewDocs(conv.attachments, target), [attachment]);
  assert.deepEqual(reviewDocs([{...old, sent:false}], target, true), []);
  old.sent = false;
  assert.match(reviewError(target, conv, ui), /même nom/);
  old.sent = true;
  for (const data of ["", null, "xyz", "xx=y", "1234===="]) {
    source.data = data;
    assert.match(reviewError(prepare(conv, source).target, conv, ui), /Rouvrez/);
  }
});

test("the review budget and payload omit the already sent upload that the selected native edit replaces", () => {
  for (const ext of ["docx", "pptx"]) {
    const old = { name:"Original." + ext, content:"YQ==", encoding:"base64", sent:true };
    const revision = { ...file("Original-v2." + ext, "A".repeat(12)), nativeEdit:true, originalUpload:old.name };
    const annex = { ...old, name:"source.pdf" };
    const conv = { turns:[bird(revision)], attachments:[old, annex] };
    const { target, prompt } = prepare(conv, revision);
    const error = text => reviewError(target, conv, ui, [], false, text);
    assert.equal(error(prompt), "");
    assert.deepEqual(turnDocs(conv, null, "Corrige le titre"), [annex]);
    assert.deepEqual(turnDocs(conv, null, "Compare les versions"), [old, annex]);
    assert.deepEqual(turnDocs(conv, target, target.header + "\nProofread.\nPreserve the rest and return a new editable version."), [annex]);
    const docs = turnDocs(conv, target, prompt);
    assert.deepEqual(docs, [annex]);
    const turn = bird(), lastUser = me(prompt);
    conv.turns.push(lastUser, turn);
    assert.deepEqual(madePayload(conv, turn, {target, docs, lastUser, health:ui.health}).made,
      [{name:revision.name, content:revision.data, turn:0}]);
    for (const note of ["Compare avec la V1", "Include the attached file", "Conserve l’original"]) {
      assert.match(error(prompt + "\n" + note), /volumineux/);
      assert.deepEqual(turnDocs(conv, target, prompt + "\n" + note), [old, annex]);
    }
    assert.match(reviewError(target, conv, ui, [{url:"A"}]), /volumineux/);
    old.sent = false;
    assert.match(error(prompt), /volumineux/);
  }
});

test("the selected workbook travels once as the attachment, with no older or newer family member in made", () => {
  const source = file("Budget-v2.xlsx", "YQ==");
  source.wb = { patches: [{ id: "p1" }] };
  const user = me("Calculate the selected total");
  user.sel = { kind: "workbook", name: source.name, sheet: "Ventes", range: "B3:B6" };
  const turn = bird();
  const conv = { turns: [
    bird(file("Budget.xlsx"), source, file("Budget-v2.xlsm")), me("Retouche"),
    bird(file("BUDGET-v3.XLSX"), file("Annexe.xlsx"), file("Outdated.docx")), user, turn,
  ] };
  setOpenWorkbook(conv, workbookRecord(source));
  const docs = workbookDocs(conv, [{ name: "Budget.xlsx", sent: true }], user);
  assert.deepEqual(docs.map(d => [d.name, d.content, d.wb]), [[source.name, source.data, source.wb]]);
  const payload = madePayload(conv, turn, {
    docs, lastUser: user, health: { limits: { max_binary_chars: 200_016 } },
    canvas: { payload: () => ({}), fileStale: (_, __, name) => name === "Outdated.docx" },
    sent: () => ["Budget-v4.xlsx", "logo.jpg"].map(name => ({ name, url: "data:image/png;base64,QUJD" })),
  });
  assert.deepEqual(payload.made.map(f => f.name), ["logo.jpg", "Annexe.xlsx", "Budget-v2.xlsm"]);
});

test("an ordinary attachment leaves earlier deliveries available as references", () => {
  const turn = bird();
  const conv = { turns: [bird(file("Ventes-v3.xlsx")), me("Compare"), turn] };
  const docs = [{ name: "Ventes.xlsx", content: "YWJj", encoding: "base64" }];
  const payload = madePayload(conv, turn, { docs });
  assert.deepEqual(payload.made.map(f => f.name), ["Ventes-v3.xlsx"]);
});

test("the newest file of each name is sent, with the turn it came from", () => {
  const turns = [me("a"), bird(file("rapport.docx", "AAAA")), me("b"), bird(file("figure-1.png"), file("rapport.docx", "BBBB"))];
  const out = madeFiles(turns, { budget: 1000 });
  assert.deepEqual(out, [
    { name: "figure-1.png", content: "QUJD", turn: 3 },
    { name: "rapport.docx", content: "BBBB", turn: 3 },
  ]);
});

test("only what Bird delivers, never a user turn's file, a hidden turn or a file whose bytes are gone", () => {
  const turns = [
    { role: "user", content: "x", files: [file("mine.pdf")] },
    bird(file("run.sh"), file("page.svg"), file("old.pdf", null), file("vide.pdf", ""), file("bad.pdf", "not base64 !")),
    { ...bird(file("cache.pdf")), hidden: true },
    bird(file("ok.pdf")),
  ];
  assert.deepEqual(madeFiles(turns, { budget: 1000 }).map((f) => f.name), ["ok.pdf"]);
  assert.deepEqual(madeFiles(null, { budget: 1000 }), []);
  assert.deepEqual(madeFiles([null, {}, bird(null, {})], { budget: 1000 }), []);
});

test("the budget is never exceeded and an older smaller file may still go", () => {
  const turns = [bird(file("petit.pdf", "A".repeat(40))), bird(file("gros.docx", "A".repeat(400)))];
  assert.deepEqual(madeFiles(turns, { budget: 100 }).map((f) => f.name), ["petit.pdf"]);
  assert.deepEqual(madeFiles(turns, { budget: 0 }), []);
  assert.deepEqual(madeFiles(turns), []); // no budget given: nothing travels
  // a file too large never lets its older namesake through in its place
  const twice = [bird(file("rapport.docx", "A".repeat(40))), bird(file("rapport.docx", "A".repeat(400)))];
  assert.deepEqual(madeFiles(twice, { budget: 100 }), []);
});

test("at most eight files, the newest ones", () => {
  const turns = Array.from({ length: 12 }, (_, i) => bird(file(`f${i}.png`)));
  const out = madeFiles(turns, { budget: 10_000 });
  assert.equal(out.length, MADE_MAX);
  assert.equal(out[0].name, "f11.png");
  assert.equal(out.at(-1).name, "f4.png");
});

test("a file the canvas has moved on from is left out: the open version stands for it", () => {
  const turns = [bird(file("rapport.docx")), bird(file("figure-1.png"))];
  const out = madeFiles(turns, { budget: 1000, stale: (turn, f) => f.name === "rapport.docx" });
  assert.deepEqual(out.map((f) => f.name), ["figure-1.png"]);
});

test("a long name is cut; the server checks it again anyway", () => {
  const name = `${"a".repeat(300)}.pdf`;
  const [f] = madeFiles([bird(file(name))], { budget: 1000 });
  assert.equal(f.name.length, 160);
});

test("a message that names a file format takes the document's pictures with it", () => {
  for (const t of ["exporte en PDF", "Export as pdf", "mets tout dans un zip", "en JPG stp"]) assert.equal(namesFormat(t), true, t);
  for (const t of ["ajoute une section", "rapide", "", null, "zippé"]) assert.equal(namesFormat(t), false, String(t));
});

test("the pictures of the open document fit the budget, the smallest first", () => {
  const entries = [
    { id: "u1", data: "A".repeat(300) },
    { id: "m2", data: "A".repeat(50) },
    { id: "../x", data: "AAAA" },
    { id: "c3", data: "not base64 !" },
    { id: "u4" },
    null,
  ];
  assert.deepEqual(Object.keys(mediaWithin(entries, 1000)), ["m2", "u1"]);
  assert.deepEqual(Object.keys(mediaWithin(entries, 100)), ["m2"]);
  assert.deepEqual(mediaWithin(entries, 0), {});
  assert.deepEqual(mediaWithin(null, 1000), {});
  assert.deepEqual(mediaWithin([{ id: "u1", data: "A".repeat(700_001) }], 5_000_000), {}); // one picture too heavy
});

test("the person's own pictures of earlier messages travel with the next one (held in memory by the page)", () => {
  const u1 = { role: "user", content: "Reconnais le texte de cette image (OCR)." };
  const turns = [u1, { role: "assistant", content: "Voici le texte.", files: [] }];
  const held = new Map([[u1, [{ name: "affiche.jpg", url: "data:image/jpeg;base64,QUJD" }, { name: "x.svg", url: "data:image/svg+xml;base64,QUJD" }]]]);
  const sent = (t) => held.get(t) || [];
  assert.deepEqual(madeFiles(turns, { budget: 1000, sent }), [{ name: "affiche.jpg", content: "QUJD", turn: 0 }]);
  assert.deepEqual(madeFiles(turns, { budget: 2, sent }), []); // over the budget: left out
  assert.deepEqual(madeFiles(turns, { budget: 1000 }), []); // after a reload the page no longer holds it
});

// Audit MT-2 / MT-3 (16/12/2026): « traduis en anglais », « traduis-le en espagnol » (delivered as -v2), then « relis
// le document que j'ai joint »: the request carried the two copies and no original; a regenerate carried nothing.
test("the person's file stays at hand next to the versions Bird made from it, the newest first within the budget", () => {
  for (const ext of ["docx", "pptx"]) {
    const original = { name: "rapport_ventes." + ext, content: "T1JJRw==", encoding: "base64", sent: true };
    const annex = { name: "note.pdf", content: "UERG", encoding: "base64", sent: true };
    const en = file("rapport_ventes-EN." + ext, "RU4="), es = file("rapport_ventes-v2." + ext, "RVM=");
    const lastUser = me("relis le document que j'ai joint et donne-moi mot pour mot sa première phrase"), turn = bird();
    const conv = { attachments: [original, annex], turns: [me("traduis"), bird(en), me("en espagnol"), bird(es), lastUser, turn] };
    const roomy = { limits: { max_binary_chars: 3_400_000 } };
    const send = (health = roomy, extra = {}) => {
      const docs = turnDocs(conv, null, lastUser.content);
      const payload = madePayload(conv, turn, { docs, lastUser, health, ...extra });
      return [withOriginals(conv, docs, { health, payload }).map(a => a.name), payload.made?.map(f => f.name)];
    };
    const both = [[original.name, annex.name], [es.name, en.name]];
    assert.deepEqual(send(), both);
    // The regenerated answer gets what the first one got.
    assert.deepEqual(send(roomy, { resend: true }), both);
    // No room for both: the newer version wins, the original waits (never the other way round).
    const tight = { limits: { max_binary_chars: 200_000 + annex.content.length + es.data.length + en.data.length + 4 } };
    assert.deepEqual(send(tight), [[annex.name], [es.name, en.name]]);
    // A large original travels by reference: it does not count against the inline room.
    const large = { ...original, content: "A".repeat(2_800_000) };
    conv.attachments = [large, annex];
    const staged = { limits: { ...tight.limits, max_upload_bytes: 20_000_000 } };
    assert.deepEqual(send(staged), both);
    conv.attachments = [original, annex];
    // The person's own edit in the editor still takes the upload's place.
    conv.turns.splice(4, 0, bird({ ...file("rapport_ventes-v3." + ext, "TUU="), nativeEdit: true, originalUpload: original.name }));
    assert.deepEqual(send()[0], [annex.name]);
  }
});

test("a selected review keeps its exact documents: no original is added back", () => {
  const old = { name: "Original.docx", content: "YQ==", encoding: "base64", sent: true };
  const revision = file("Original-v2.docx", "A".repeat(12));
  const conv = { turns: [bird(revision)], attachments: [old] };
  const { target, prompt } = prepare(conv, revision);
  const docs = turnDocs(conv, target, prompt);
  assert.deepEqual(docs, []);
  const turn = bird(), lastUser = me(prompt);
  conv.turns.push(lastUser, turn);
  const payload = madePayload(conv, turn, { target, docs, lastUser, health: ui.health });
  assert.equal(withOriginals(conv, docs, { target, health: ui.health, payload }), docs);
  assert.equal(withOriginals(conv, docs, { health: ui.health, payload: null }), docs);
});
