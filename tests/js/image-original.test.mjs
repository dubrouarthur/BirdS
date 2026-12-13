import assert from "node:assert/strict";
import { test } from "node:test";
import { install } from "../fixtures/fakedom.mjs";
install();
const { photoFollowUp, photoSource } = await import("../../birds/web/static/photo-intent.js");
const { editPayload } = await import("../../birds/web/static/image-edit.js");

const pair = (id, version, bytes) => [
  { role: "user", id: "u" + id + version },
  { role: "assistant", id: id + version, files: [{ name: "bird-image-" + id + "-v" + version + ".jpg", data: bytes }] },
];
function reload() {
  const turns = [...pair("1234abcd", 1, "U0VDUkVU"), ...pair("12345678", 1, "QUFB"),
    ...pair("12345678", 2, "QkJC"), ...pair("12345678", 3, "Q0ND")];
  turns[3].files.unshift({ name: "private.txt", data: "U0VDUkVU" });
  return JSON.parse(JSON.stringify({ turns }));
}
const request = "Retouche l’image originale en aquarelle.";

function failed(scope, status="error") {
  const conv = reload();
  conv.turns.push({role:"user", id:"edit", scope, images:[]}, {role:"assistant", id:"failure", status, files:[]});
  return conv;
}
const selected = {kind:"photo", source:"123456781", name:"bird-image-12345678-v1.jpg", index:1};

test("reattached photos belong to one request, even for identical filenames", () => {
  const scope = {kind:"photo",name:"photo.jpg",index:0};
  const conv = failed(scope);
  const upload = {name:scope.name,url:"data:image/jpeg;base64,QUFB"};
  const sent = new WeakMap([[scope,[upload]]]);
  const content = "Edit this image. Blue sky.";
  const retry = {content, scope};
  assert.deepEqual(editPayload(conv,retry,sent).images,[upload]);
  assert.equal(photoFollowUp(conv,"Improve this photo",sent,"en").scope,scope);
  assert.equal(editPayload(conv, {content, scope:{...scope}},sent),null);
  assert.equal(editPayload(conv, {content, scope:{...scope,source:"u123456783"}},sent),null);
  assert.equal(JSON.stringify(conv).includes(upload.url),false);
  const reopened = JSON.parse(JSON.stringify(conv));
  assert.equal(editPayload(reopened,reopened.turns.at(-2),sent),null);
  assert.equal(photoFollowUp(reopened,"Improve this photo",sent,"en").lost,true);
  upload.url = "blob:thumbnail";
  assert.equal(editPayload(conv,retry,sent),null);
});

test("retry and submission require the very same earlier, unambiguous image", () => {
  for (const state of ["ok", "later", "missing", "duplicate", "shared", "hidden", "wrong-index", "empty"]) {
    const conv = failed({...selected});
    const user = conv.turns.at(-2), owner = conv.turns[3], sent = new WeakMap();
    user.content = "Edit this image. Blue sky.";
    if (state === "later") conv.turns.unshift(conv.turns.splice(-2,1)[0]);
    if (state === "missing") conv.turns.splice(3,1);
    if (state === "duplicate") conv.turns.push({...owner});
    if (state === "shared" || state === "hidden") owner[state] = true;
    if (state === "wrong-index") user.scope.index = 0;
    if (state === "empty") owner.files[1].data = "";
    assert.equal(photoSource(conv,user.scope,sent,user), state === "ok" ? owner : undefined, state);
    assert.equal(!!editPayload(conv,user,sent), state === "ok", state);
  }
});
test("a failed scoped edit keeps the selected old version, including after a reload", () => {
  const sent = new WeakMap();
  for (const status of ["error","stopped","done"]) {
    const conv = JSON.parse(JSON.stringify(failed(selected,status)));
    for (const [content,lang,expected] of [
      ["Retouche cette image en aquarelle", "fr", "Retouche cette image en aquarelle"],
      ["En aquarelle", "fr", "Retouche cette image. En aquarelle"],
      ["She is wearing a jacket", "en", "Edit this image. She is wearing a jacket"],
    ]) {
      const {scope} = photoFollowUp(conv, content, sent, lang);
      const user = {content, scope};
      const body = editPayload(conv,user,sent);
      assert.deepEqual(body.images,[{name:selected.name,url:"data:image/jpeg;base64,QUFB"}]);
      assert.equal(body.made,undefined);
      assert.deepEqual(body.messages,[{role:"user", content:expected}]);
      assert.equal(user.content,content);
      assert.deepEqual(body.attachments,[]);
    }
  }
});
test("a failed edit does not select another image or treat a question as a new generation", () => {
  const sent = new WeakMap();
  for (const change of [{hidden:true}, {shared:true}, {id:"gone"}, {files:[]},
    {files:[null,{name:selected.name,data:"*invalid*"}]},
    {files:[null,{name:selected.name,data:""}]}, {files:[null,{name:"bird-image-98765432-v1.jpg",data:"AAAA"}]}]) {
    const conv = failed(selected);
    Object.assign(conv.turns[3],change);
    assert.match(photoFollowUp(conv,"En aquarelle",sent,"fr").error,/Retoucher/);
    assert.match(photoFollowUp(conv,"Improve this photo",sent,"en").error,/Edit/);
  }
  const conv = failed(selected);
  for (const words of ["Elle porte une veste ?", "Comment améliorer cette photo ?", "Retouche cette image ?",
    "Describe the photo", "She is drinking a coffee?", "Écris une lettre", "Ajoute une image au document",
    "Crée une autre image", "Non merci", "Transforme ce fichier en PDF", "Style de vie",
    "Dans un style formel", "In a formal style", "Dans un style littéraire"])
    assert.equal(photoFollowUp(conv,words,sent,"fr"),null,words);
  const {scope} = photoFollowUp(conv,"En aquarelle",sent,"fr");
  // Editing a previous instruction in the conversation must not add the verb to a new question.
  for (const content of ["Quelle est la couleur du ciel ?", "Retouche cette image ?", "Tell me a joke"])
    assert.deepEqual(editPayload(conv,{scope,content},sent).messages,[{role:"user",content}]);
  conv.turns[2].id=selected.source;
  assert.ok(photoFollowUp(conv,"En aquarelle",sent,"fr").error);
});
test("a completed image wins over the old selection and an unrelated document ends the scope", () => {
  const conv = failed(selected), sent = new WeakMap();
  const result = pair("abcdefab",1,"WFla")[1];
  conv.turns[conv.turns.length - 1] = result;
  const content = "En aquarelle";
  const {scope} = photoFollowUp(conv,content,sent,"fr");
  assert.equal(scope.source,result.id);
  assert.deepEqual(editPayload(conv,{scope,content},sent).messages,[{role:"user",content}]);
  result.files=[{name:"report.docx",data:"WFla"}];
  assert.equal(photoFollowUp(conv,"Improve this image",sent,"en"),null);
});
test("a scoped upload remains tied to the exact in-memory pixels and never to a thumbnail", () => {
  const scope = {kind:"photo",source:"u123456783",name:"photo.jpg",index:1};
  const conv = failed(scope), source = conv.turns.at(-4);
  source.images = [{name:"photo.jpg"}, {name:"photo.jpg",thumb:"blob:old"}];
  const upload = {name:"photo.jpg",url:"data:image/jpeg;base64,QkJC"};
  const sent = new WeakMap([[source,[{name:"photo.jpg",url:"data:image/jpeg;base64,QUFB"},upload]]]);
  const content = "Améliore cette photo";
  const next = photoFollowUp(conv,content,sent,"fr");
  assert.deepEqual(editPayload(conv,{scope:next.scope,content},sent).images,[upload]);
  assert.equal(photoFollowUp(conv,content,new WeakMap(),"fr").error,"Joignez de nouveau l’image d’origine.");
  upload.url = "blob:thumbnail";
  assert.equal(photoFollowUp(conv,content,sent,"en").error,"Reattach the original picture.");
});
test("reload: explicit original starts a branch from this series, style changes use its latest JPEG", () => {
  const conv = reload(), sent = new WeakMap();
  for (const content of [request, "Retouche l’original", "Transforme la photo d’origine en dessin animé",
    "Edit the original image, in watercolor"]) {
    const {scope} = photoFollowUp(conv, content, sent, "fr");
    const body = editPayload(conv, {scope,content}, sent);
    assert.deepEqual(body.images, [{ name:"bird-image-12345678-v1.jpg", url:"data:image/jpeg;base64,QUFB" }]);
    assert.equal(body.made, undefined);
    assert.deepEqual(body.attachments, []);
  }
  for (const content of ["Dans un style original", "Retouche l’image dans un style original",
    "Edit the original style of the photo"]) {
    const {scope} = photoFollowUp(conv, content, sent, "fr");
    const body = editPayload(conv, {scope,content}, sent);
    assert.deepEqual(body.made, [{ name:"bird-image-12345678-v3.jpg", content:"Q0ND", turn:7 }]);
  }
  for (const text of ["Donne-lui un style original", "Analyse l’image originale", "Comment retoucher l’original ?",
    "Décris la photo d’origine", "Explain how to edit the original image"])
    assert.equal(photoFollowUp(conv, text, sent, "fr"), null);
});

test("no substitute if v1 is unavailable, hidden, shared, or ambiguous", () => {
  for (const extra of [{shared:true}, {hidden:true}, {files:[]}, {files:[{name:"bird-image-12345678-v1.jpg"}]},
    {files: Array(2).fill({name:"bird-image-12345678-v1.jpg",data:"QUFB"})}]) {
    const conv = reload();
    Object.assign(conv.turns[3], extra);
    assert.match(photoFollowUp(conv, request, new WeakMap(), "fr").error, /indisponible/);
    assert.match(photoFollowUp(conv, request, new WeakMap(), "en").error, /unavailable/);
  }
});

test("a visual scene uses just the newest generated version, with the original user wording", () => {
  const conv = reload(), sent = new WeakMap();
  for (const content of [
    "elle bois un café et s'est fait un maquillage violet , elle dis que cest parce quelle a le teint jaune",
    "Et maintenant il boit un thé sur une terrasse", "Elle porte une veste rouge et un chapeau",
    "Elle est assise à la terrasse d'un café", "Ils tiennent des fleurs", "Il marche dans la neige",
    "She is drinking coffee and wearing purple makeup.", "He wears a blue jacket",
    "Now they're sitting on the terrace", "She's holding a bouquet of flowers",
  ]) {
    const ref = photoFollowUp(conv, content, sent, "fr");
    assert.equal(ref?.scope?.source, conv.turns.at(-1).id, content);
    const data = editPayload(conv, {scope:ref.scope, content}, sent);
    assert.deepEqual(data.made, [{name:"bird-image-12345678-v3.jpg", content:"Q0ND", turn:7}]);
    assert.deepEqual(data.messages, [{role:"user", content}]);
    assert.equal(data.images, undefined);
    assert.deepEqual(data.attachments, []);
  }
});

test("no implicit photo edit for questions, writing, uploads or an unrelated subject", () => {
  const conv = reload(), sent = new WeakMap();
  for (const text of [
    "Elle boit un café ?", "elle bois un café, corrige cette phrase", "elle boit un café, traduis en anglais",
    "Elle boit un café, analyse la lumière", "Écris une histoire où elle boit un café",
    "elle tient un livre, explique le titre", "elle boit un café, fais un résumé de l’article",
    "Elle porte plainte demain", "Il prend sa retraite", "Elle aimerait boire un café",
    "Elle boit un café tous les matins", "Elle boit un café, donne-moi des idées",
    "She is drinking coffee every day", "Elle boit un café, crée une autre image avec un train",
    "Une autre femme boit un café", "Il boit un thé dans la version 1", "Elle boit un café sur l’original",
    "She is drinking coffee, translate to French", "She wears a hat, write a story",
    "She's standing outside. What time is it?", "He is wearing a jacket without sleeves",
  ]) assert.equal(photoFollowUp(conv, text, sent, "fr"), null, text);
  const text = "elle boit un café";
  const user = {role:"user",id:"u",images:[{name:"private.jpg"}]};
  sent.set(user,[{name:"private.jpg",url:"data:image/jpeg;base64,QUFB"}]);
  assert.equal(photoFollowUp({turns:[user,{role:"assistant",id:"a"}]},text,sent,"fr"),null);
  for (const state of [{hidden:true},{shared:true},{files:[]}]) {
    const chat = reload();
    Object.assign(chat.turns.at(-1),state);
    assert.equal(photoFollowUp(chat,text,sent,"fr"),null);
  }
  conv.turns.at(-1).files[0].data = "";
  assert.match(photoFollowUp(conv,text,sent,"fr").error,/Joignez/);
});
