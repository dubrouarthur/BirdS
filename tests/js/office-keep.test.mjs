// Large native revisions have a local key, even when their filename is shared.
import assert from "node:assert/strict";
import { test } from "node:test";

import * as K from "../../birds/web/static/keep.js";
import { zip } from "../../birds/web/static/canvas-code.js";
import { KEEP_FILE_B64, slimForSync } from "../../birds/web/static/sync-data.js";

const conv = { id: "c1" };
const turn = { id: "t1", role: "assistant" };
const data = "A".repeat(KEEP_FILE_B64 + 4);

test("a failed IndexedDB open affects only that attempt and a pending upgrade cannot cause a retry loop", async t => {
  const store = await import("../../birds/web/static/keep.js?reopen");
  let attempts = 0, closed = 0, request;
  const descriptor = Object.getOwnPropertyDescriptor(globalThis, "indexedDB");
  t.after(() => {
    if (descriptor) Object.defineProperty(globalThis, "indexedDB", descriptor);
    else delete globalThis.indexedDB;
  });
  Object.defineProperty(globalThis, "indexedDB", { configurable: true, value: {
    open() {
      if (++attempts === 1) throw new DOMException("Test", "SecurityError");
      request = { result: { close() { closed++; } } };
      return request;
    },
  } });
  const write = () => store.keepGenerated(conv, turn, { name: "Budget.docx", data });
  assert.deepEqual(await Promise.all([write(), write()]), [false, false]);
  assert.equal(attempts, 1);
  const pending = write();
  assert.equal(attempts, 2);
  request.onblocked();
  assert.equal(await pending, false);
  assert.equal(await write(), false);
  assert.equal(attempts, 2);
  request.onsuccess();
  assert.equal(closed, 1);
  const retry = write();
  assert.equal(attempts, 3);
  request.onerror();
  assert.equal(await retry, false);
});

test("stale tabs retain native revisions in their own conversation and turn only", () => {
  const file = { name: "R-v2.pptx", nativeEdit: true, data: "AAAA" };
  const source = { name: "R.pptx", data: "AAAA" };
  const current = { ...turn, files:[source] };
  const chat = { ...conv, turns:[current] };
  const other = { ...conv, turns:[{ ...turn, files:[file, source] }] };
  for (const flags of [{temp:true},{id:"another"}]) {
    assert.equal(K.revisions({...chat,...flags},other).size,0);
    assert.equal(K.revisions(chat,{...other,...flags}).size,0);
  }
  for (const flags of [{shared:true},{hidden:true},{id:"other"},{role:"user"}]) {
    assert.equal(K.revisions(chat,{...other,turns:[{...other.turns[0],...flags}]}).size,0);
    assert.equal(K.revisions({...chat,turns:[{...current,...flags}]},other).size,0);
  }
  other.turns[0].files.push({...file,name:"agent.docx",nativeEdit:false},{...file,name:"file.zip"});
  const found = K.revisions(chat,other);
  assert.deepEqual(current.files,[source]);
  K.includeRevisions(found);
  assert.deepEqual(current.files,[file,source]);
  assert.equal(K.revisions(chat,other).size,0);
});

test("large Office revisions get unique keys synchronously even if IndexedDB is blocked", async () => {
  for (const name of ["Présentation.pptx", "Rapport.DOCX", "Ventes.xlsx", "journal.XLSM", "ventes.xls"]) {
    const original = { name, data }, revision = { name, data };
    const pending = K.keepGenerated(conv, turn, original);
    const key = K.generatedKey(turn, original);
    assert.ok(key);
    assert.equal(await pending, false); // Node has no IndexedDB
    assert.equal(await K.keepGenerated(conv, turn, revision), false);
    assert.notEqual(key, K.generatedKey(turn, revision));
    assert.notEqual(key, K.generatedKey({ ...turn, id: "t2" }, original));
    assert.equal(K.generatedKey(turn, JSON.parse(JSON.stringify({ ...original, data: null }))), key);
    assert.equal(K.generatedKey(turn, { name }), "");
    assert.equal(K.generatedKey(turn, { name, localRevision: "../" }), "");
    assert.equal(K.generatedKey({ ...turn, shared: true }, original), "");
  }
});

test("a large generated PDF keeps a separate local key per version and never syncs its bytes", async () => {
  const file = { name: "Rapport.PDF", mime: "application/pdf", data: "JVBERi0" + data };
  const other = { ...file };
  for (const sample of [file, other]) {
    assert.equal(await K.keepGenerated(conv, turn, sample), false); // no IndexedDB in Node
    const stored = { ...sample, data: null };
    assert.ok(K.generatedKey(turn, stored));
    assert.equal(K.generatedKey(turn, { ...stored, mime: "text/plain" }), "");
    assert.equal(K.generatedKey(turn, { ...stored, name: "Rapport.pdf.exe" }), "");
    assert.deepEqual(slimForSync({ turns: [{ ...turn, files: [stored] }] }).turns[0].files, []);
  }
  assert.notEqual(K.generatedKey(turn, file), K.generatedKey(turn, other));
  const fresh = { ...file, localRevision: undefined };
  assert.equal(await K.keepGenerated({ ...conv, temp: true }, turn, fresh), false);
  assert.equal(await K.keepGenerated(conv, { ...turn, shared: true }, fresh), false);
  assert.equal(fresh.localRevision, undefined);
});

test("temporary and shared files stay out of the store, old image keys remain valid", async () => {
  const file = { name: "Budget.docx", data };
  assert.equal(await K.keepGenerated({ ...conv, temp: true }, turn, file), false);
  assert.equal(await K.keepGenerated(conv, { ...turn, shared: true }, file), false);
  assert.equal(await K.keepGenerated(conv, {}, file), false);
  assert.equal(file.localRevision, undefined);
  for (const name of ["source.xlsx.exe", "rapport.docx.pdf"]) {
    const other = { name, data };
    assert.equal(await K.keepGenerated(conv, turn, other), false);
    assert.equal(K.generatedKey(turn, other), "");
  }
  assert.equal(K.generatedKey(turn, { name: "bird-image-a7dd1234-v3.jpg" }), "t1:bird-image-a7dd1234-v3.jpg");
});

test("smaller revisions stay inline, device-only references never go to the account", async () => {
  assert.equal(K.KEEP_FILE_B64, KEEP_FILE_B64);
  const inline = { name: "Budget.docx", data: data.slice(0, KEEP_FILE_B64) };
  assert.equal(await K.keepGenerated(conv, turn, inline), true);
  assert.equal(inline.localRevision, undefined);
  const large = { name: inline.name, data };
  await K.keepGenerated(conv, turn, large);
  const t = { ...turn, files: [{ ...large, data: null }, inline] };
  const synced = slimForSync({ turns: [{ ...t, alts: { list: [[t]] } }] });
  assert.deepEqual(synced.turns[0].files, [inline]);
  assert.deepEqual(synced.turns[0].alts.list[0][0].files, [inline]);
  assert.equal(t.files.length, 2);
});


test("duplicate events keep one editable file, genuine variants and manual revisions survive", () => {
  const f = {name:"Luxe.pptx", data:"YWJj", size:3};
  const files = [];
  assert.equal(K.acceptFile(files, {...f}), true);
  assert.equal(K.acceptFile(files, {...f, preview:{title:"Luxe", rendered:true}}), false);
  assert.equal(files[0].preview.title, "Luxe");
  const distinct = [{...f, name:"Copie.pptx"}, {...f, data:"ZGVm"}, {...f, nativeEdit:true},
    {...f, wb:{patches:[{}]}}, {...f, data:null}, {...f, data:null}];
  const loaded = K.uniqueFiles([...files, {...f}, ...distinct]);
  assert.deepEqual(loaded, [...files, ...distinct]);
  assert.equal(K.uniqueFiles([{...f}]).length, 1); // separate answer
});

test("saved PowerPoints compare actual parts and source, never just the title or the supplied fingerprint", async () => {
  function deck(name, seconds, notes = "First", source = "Deck()") {
    const meta = { title:"Coût 2026", fp:"a".repeat(24), seconds };
    const xml = '<deck xmlns="urn:bird:deck:1"><script>' + source + '</script><manifest>' +
      JSON.stringify(meta) + '</manifest></deck>';
    const bytes = zip([
      {name:"ppt/presentation.xml", text:"cover"},
      {name:"ppt/notesSlides/notesSlide1.xml", text:notes},
      {name:"customXml/birdDeck.xml", text:xml},
    ], new Date(2026, 8, 1, 0, 0, seconds));
    return {name, data:Buffer.from(bytes).toString("base64")};
  }
  const first = deck("cout-2026.pptx", 2);
  const retry = deck("cout-2026-2.pptx", 4);
  retry.preview = { rendered:true, title:"Coût 2026" };
  const other = [
    deck("cout-2026-3.pptx", 6, "Second"),
    deck("cout-2026-4.pptx", 8, "First", "Other()"),
    {...first, name:"cout-2026-v2.pptx"},
    {...first, name:"copie.pptx"},
    {...first, nativeEdit:true},
    {...first, name:"cout-2026-5.pptx", data:"UEsDBA=="},
  ];
  assert.equal(K.indexDecks([first]), null);
  const files = [first, retry, ...other];
  await K.indexDecks(files);
  assert.deepEqual(K.uniqueFiles(files), [first, ...other]);
  assert.equal(first.preview, retry.preview);
  retry.name = "copie.pptx";
  assert.equal(K.uniqueFiles([first, retry]).length, 2);
  retry.name = "cout-2026-2.pptx";
  retry.data = other[0].data;
  assert.equal(K.uniqueFiles([first, retry]).length, 2);
});

test("reissues ignore preview diagnostics and chart workbook clocks, never data, notes or sources", async () => {
  const date = new Date(2026, 8, 1);
  const clock = n => '<dcterms:created xsi:type="dcterms:W3CDTF">2026-09-01T10:00:0' + n +
    'Z</dcterms:created><dcterms:modified xsi:type="dcterms:W3CDTF">2026-09-01T10:00:0' + n + 'Z</dcterms:modified>';
  function deck(n, { value="457", author="E", notes="Paris", source="Report", book=true, broken=false } = {}) {
    const meta = { title:"Budget", fp:String(book ? n : 1).repeat(24), seconds:n,
      sources:{1:{title:source}}, preview_keys:["d" + n], design_suggestions:["Tip " + n] };
    const chart = zip([
      {name:"xl/workbook.xml", text:"workbook"},
      {name:"docProps/core.xml", text:"<dc:creator>" + author + "</dc:creator>" + clock(n)},
      {name:"xl/worksheets/sheet1.xml", text:value},
    ], date);
    const bytes = zip([
      {name:"ppt/presentation.xml", text:"Budget"},
      ...(book ? [{name:"ppt/embeddings/Microsoft_Excel_Sheet1.xlsx", bytes:broken ? chart.slice(0, -1) : chart}] : []),
      {name:"ppt/notesSlides/notesSlide1.xml", text:notes},
      {name:"customXml/birdDeck.xml", text:'<deck xmlns="urn:bird:deck:1"><script>Deck()</script><manifest>' +
        JSON.stringify(meta) + '</manifest></deck>'},
    ], date);
    return {name:"budget" + (n === 1 ? "" : "-" + n) + ".pptx", data:Buffer.from(bytes).toString("base64")};
  }
  for (const book of [false, true]) {
    const first = deck(1, {book}), retry = deck(2, {book});
    const distinct = [deck(3, {book, notes:"Nantes"}), deck(4, {book, source:"Other"})];
    if (book) distinct.push(deck(5, {value:"458"}), deck(6, {author:"A"}), deck(7, {broken:true}), deck(8, {broken:true}));
    const files = [first, retry, ...distinct];
    await K.indexDecks(files);
    assert.deepEqual(K.uniqueFiles(files).map(f => f.name), [first, ...distinct].map(f => f.name));
  }
});

test("storage pressure saves original file and text first, restores previews independently", () => {
  const preview = {title:"Présentation", rendered:true, total:10, media:{p:"photo"}};
  const file = {name:"Slides.pptx", data:"YWJj", preview};
  const plain = {name:"Note.docx", data:"ZGVm", preview:{title:"Note"}};
  const both = { ...turn, files:[file,plain], answer:{content:"Votre document."} };
  const body = {id:"test", turns:[{...both}]};
  assert.equal(K.compactPreviews(body), true);
  const target = body.turns[0].files[0];
  assert.equal(file.preview.media.p, "photo");
  assert.equal(target.preview.media, undefined);
  assert.equal(target.data, file.data);
  assert.equal(body.turns[0].files[1], plain);
  assert.equal(body.turns[0].answer.content, "Votre document.");
  assert.equal(K.restorePreview(target, new Map()), false);
  target.localPreview = "ref";
  assert.equal(slimForSync(body).turns[0].files[0].localPreview, undefined);
  assert.equal(K.restorePreview(target, new Map([["preview/ref", {content:JSON.stringify(preview)}]])), true);
  assert.deepEqual(target.preview, preview);
  assert.deepEqual(K.planPrune([{key:"file",kind:"generated",bytes:6,at:1},
    {key:"image",kind:"preview",bytes:6,at:2}], 3, 10), ["image"]);
  assert.equal(K.compactPreviews({temp:true, turns:[both]}), false);
  assert.equal(K.compactPreviews({turns:[{...both,shared:true}]}), false);
});

test("one card per deck even after changing the title or dropping its preview", () => {
  const original = {name:"les-bus-a-aix-en-provence.pptx", data:"A", preview:{title:"Les bus à Aix-en-Provence"}};
  const latest = {name:"les-bus-a-aix-en-provence-v2.pptx", data:"B", nativeEdit:true};
  const retry = {...original, data:"C", preview:{title:"Le réseau d’Aix"}};
  const items = [latest, original, retry, {...original, name:"annexe.pptx"}];
  const turn = {files:items};
  assert.deepEqual(K.deliveryGroups(turn), [{index:0, indexes:[1,2,0]}, {index:3, indexes:[3]}]);
  turn.ui = {deckPicks:new WeakMap([[latest, retry]])};
  assert.equal(K.deliveryGroups(turn)[0].index, 2);
  assert.deepEqual(items.map(f=>f.data), ["B","A","C","A"]);
  const annual = ["Bilan-2025","Bilan-2026","Bilan-2","Bilan"].map(n=>({name:n+".pptx",data:"X"}));
  assert.equal(K.deliveryGroups({files:annual}).length,4);
});

test("numbered Bird revisions survive reload with and without thumbnails, including the corrected download", async () => {
  function report(n, {title="Rapport", cover="Titre", heading="Bénéfice", source="ventes.csv"} = {}) {
    const value = n === 1 ? "135" : "140";
    const manifest = {title, seconds:n, fp:String(n).repeat(24), slides:[{title}, {title:heading, sources:[source]}]};
    const bytes = zip([
      {name:"ppt/presentation.xml", text:"Report"},
      {name:"ppt/slides/slide1.xml", text:cover},
      {name:"ppt/slides/slide2.xml", text:value},
      {name:"customXml/birdDeck.xml", text:'<deck xmlns="urn:bird:deck:1"><script>Deck()</script><manifest>' +
        JSON.stringify(manifest) + '</manifest></deck>'},
    ]);
    return {name:n === 1 ? "rapport.pptx" : "rapport-2.pptx", data:Buffer.from(bytes).toString("base64")};
  }
  for (const preview of [undefined, {total:2}, {title:"Rapport", total:2}]) {
    const files = [report(1), report(2)].map(f => ({...f, preview}));
    const snapshot = JSON.stringify(files);
    assert.equal(await K.indexDecks(files), !preview?.title, "only invalidate the card list if grouping changed");
    const turn = {files:K.uniqueFiles(files)};
    assert.deepEqual(K.deliveryGroups(turn), [{index:1, indexes:[0,1]}]);
    turn.ui = {deckPicks:new WeakMap([[files[1], files[0]]])};
    assert.equal(K.deliveryGroups(turn)[0].index, 0);
    assert.equal(JSON.stringify(turn.files), snapshot);
  }
  for (const opts of [{title:"Rapport 2"}, {cover:"Indépendant"}, {heading:"Prévision"}, {source:"budget.csv"}]) {
    const files = [report(1), report(2,opts)];
    await K.indexDecks(files);
    assert.equal(K.deliveryGroups({files}).length, 2);
    files[1].preview = {title:"Rapport"};
    assert.equal(K.deliveryGroups({files}).length, 2, "a thumbnail title cannot override conflicting originals");
  }
  const files = [report(1), report(2)];
  await K.indexDecks(files);
  files[0].data = "UEsDBA==";
  assert.equal(K.deliveryGroups({files}).length, 2);
});

test("only group revisions of the same Office file, keeping the last available bytes", () => {
  const files=["Orion-v3.docx","Orion.xlsx","Orion.docx","Orion-v2.xlsx","Orion.pptx","Orion-2026.docx"]
    .map((name,i)=>({name,data:"data"+i}));
  const turn={files};
  const g=K.deliveryGroups(turn);
  assert.deepEqual(g.map(x=>x.index),[0,3,4,5]);
  assert.deepEqual(g[0].indexes,[2,0]);
  delete files[3].data;
  assert.equal(K.deliveryGroups(turn)[1].index,1);
  assert.equal(K.deliveryGroups(turn,["Orion.docx"])[0].indexes.length,1);
  assert.equal(files.length,6);
});
