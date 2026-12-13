import assert from "node:assert/strict";
import { test } from "node:test";
import { install } from "../fixtures/fakedom.mjs";
install();
const { photoFollowUp } = await import("../../birds/web/static/photo-intent.js");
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
