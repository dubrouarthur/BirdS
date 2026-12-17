// Unit tests of the image card (image-card.js, generate_image): strings in both languages, the shape check, the
// plain-text copy, the next asks, and the card itself under the tiny DOM (picture from the answer's file through a
// blob: address, alt text, caption « BirdImage v1 · licence … », actions, versions, refusal and quota states,
// « no longer on this device »).
// Run: node --test tests/js/image-card.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
const asked = [];
globalThis.CustomEvent = class {
  constructor(type, init) {
    this.type = type;
    this.detail = init?.detail;
  }
};
globalThis.document.dispatchEvent = (e) => (asked.push(e.detail), true);
const made = [];
globalThis.URL.createObjectURL = (blob) => (made.push(blob), `blob:test/${made.length}`);
globalThis.URL.revokeObjectURL = () => {};

const { state } = await import("../../birds/web/static/core.js");
const { STRINGS } = await import("../../birds/web/static/i18n.js");
const { IMAGE_RENDER, IMAGE_STRINGS, checkImage, fileName, findFile, imageAsks, imageText, imageProgress, renderImage, sourceLine } = await import(
  "../../birds/web/static/image-card.js"
);

state.prefs.lang = "fr";
const B64 = Buffer.from([0xff, 0xd8, 0xff, 0xd9]).toString("base64");
const W = {
  type: "image", v: 1, state: "ok", id: "0a1b2c3d", version: 2, file: "bird-image-0a1b2c3d-v2.jpg", mime: "image/jpeg",
  width: 1344, height: 768, bytes: 204000, title: "Chat astronaute", lang: "fr",
  alt: "Image générée par IA : Chat astronaute. a photorealistic astronaut cat at sunset",
  prompt: "a photorealistic astronaut cat at sunset", negative: "text", seed: 11, aspect: "wide",
  date: "2026-12-11T10:00:00+00:00",
  source: { label: "Hugging Face Inference Providers", model: "Qwen-Image-2512", license: "Apache-2.0" },
  history: [{ version: 1, file: "bird-image-0a1b2c3d-v1.jpg", title: "Chat astronaute", prompt: "an astronaut cat", seed: 11 }],
  left: 1, limit: 3,
}; // prettier-ignore
const turnOf = (...names) => ({ answer: {}, files: names.map((name) => ({ name, mime: "image/jpeg", size: 4, data: B64 })) });
const texts = (el) => el.textContent;
const acts = (el) => el.querySelectorAll("[data-act]").map((b) => b.getAttribute("data-act"));

test("only a real image task shows activity, without exposing prompts or suggesting a percentage", () => {
  const cached = {};
  const step = { index: 4, tool: "generate_image", arguments: { edit: "change", prompt: "sensitive" }, status: "running" };
  const turn = { status: "running", steps: [] };
  assert.equal(imageProgress(turn, null, cached), null);
  const el = imageProgress(turn, step, cached);
  assert.equal(el.getAttribute("data-phase"), "preparing");
  turn.steps.push(step);
  assert.equal(imageProgress(turn, null, cached), el);
  assert.equal(el.getAttribute("data-phase"), "editing");
  assert.doesNotMatch(el.textContent, /sensitive|%/);
  for (const status of ["stopped", "done", "error"]) assert.equal(imageProgress({ ...turn, status }, null, cached), null);
  for (const s of ["refused", "quota", "closed"]) {
    assert.equal(imageProgress({ ...turn, widgets: [{ step: 4, type: "image", state: s }] }, null, cached), null);
  }
  assert.equal(imageProgress({ ...turn, answer: {} }, null, cached), null);
  assert.equal(imageProgress({ ...turn, steps: [{...step, tool: "read_image"}] }, null, cached), null);
});

test("French first, English parity: the same keys, no empty string, the same placeholders", () => {
  const flat = (o, p = "") =>
    Object.entries(o).flatMap(([k, v]) => (v && typeof v === "object" && !Array.isArray(v) ? flat(v, `${p}${k}.`) : [[`${p}${k}`, v]]));
  const fr = Object.fromEntries(flat(IMAGE_STRINGS.fr));
  const en = Object.fromEntries(flat(IMAGE_STRINGS.en));
  assert.deepEqual(Object.keys(fr).sort(), Object.keys(en).sort());
  for (const k of Object.keys(fr)) {
    if (Array.isArray(fr[k])) {
      assert.equal(fr[k].length, en[k].length, k);
      for (const pair of [...fr[k], ...en[k]]) assert.ok(pair[0] && pair[1], k);
      continue;
    }
    assert.ok(fr[k] && en[k], k);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(fr[k]), vars(en[k]), k);
  }
  for (const l of ["fr", "en"]) assert.ok(STRINGS[l]["tool.generate_image"] && STRINGS[l]["live.generate_image"], l);
  assert.equal(IMAGE_RENDER.image, renderImage);
});

test("the shape check: Bird's own file name, the same element and version", () => {
  assert.ok(checkImage(W));
  assert.ok(!checkImage({ ...W, file: "x.jpg" }));
  assert.ok(!checkImage({ ...W, file: "bird-image-ffffffff-v2.jpg" }));
  assert.ok(!checkImage({ ...W, version: 3 }));
  assert.ok(!checkImage({ ...W, type: "qr" }));
  assert.ok(!checkImage({ ...W, state: "weird" }));
  assert.ok(checkImage({ type: "image", state: "refused", rule: "sexual" }));
  assert.equal(renderImage({ ...W, file: "https://evil.example/x.jpg" }, turnOf()), null);
});

test("caption, copy text, file name and next asks", () => {
  assert.equal(sourceLine(W), "BirdImage v1 · licence Apache-2.0");
  const text = imageText(W);
  // the copy keeps saying the picture was made by AI; its last line is the caption
  assert.match(text, /^Image générée par IA — Chat astronaute \(Version 2\)/);
  assert.match(text, /a photorealistic astronaut cat at sunset/);
  assert.match(text, /À éviter : text/);
  assert.match(text, /\nBirdImage v1 · licence Apache-2\.0$/);
  assert.doesNotMatch(text, /qwen|hugging face|inference providers|\bvia\b/i);
  assert.equal(fileName(W), "chat-astronaute-v2.jpg");
  assert.equal(fileName({ title: "Été à la plage !", version: 1 }), "ete-a-la-plage-v1.jpg");
  assert.deepEqual(imageAsks(W).map((c) => c[0]), ["Plus réaliste", "Au coucher du soleil", "En aquarelle"]); // already wide
  assert.equal(imageAsks({ ...W, aspect: "square" }).length, 4);
  assert.deepEqual(imageAsks({ ...W, state: "quota" }), []);
  state.prefs.lang = "en";
  assert.equal(sourceLine(W), "BirdImage v1 · licence Apache-2.0");
  assert.match(imageText(W), /^AI-generated picture — Chat astronaute \(Version 2\)\n[^]*\nBirdImage v1 · licence Apache-2\.0$/);
  state.prefs.lang = "fr";
});

test("the caption under a picture is « BirdImage v1 · licence … » and nothing else, in both languages", () => {
  for (const lang of ["fr", "en"]) {
    state.prefs.lang = lang;
    assert.equal(sourceLine(W), "BirdImage v1 · licence Apache-2.0", lang);
    // no licence known: the name alone, never a dangling separator
    for (const w of [{ ...W, source: { label: "Hugging Face Inference Providers", model: "birdimage" } },
      { ...W, source: { license: "" } }, { ...W, source: { license: "  " } }, { ...W, source: { license: 2 } },
      { ...W, source: undefined }, { ...W, source: null }, {}]) {
      assert.equal(sourceLine(w), "BirdImage v1", `${lang} ${JSON.stringify(w.source)}`);
    }
    // conversations saved before: another engine name or a provider in source.label / source.model
    for (const source of [
      { label: "Hugging Face Inference Providers", model: "Qwen-Image-2512", license: "Apache-2.0" },
      { label: "Qwen-Image (Hugging Face)", model: "Qwen Image Edit Plus", license: "Apache-2.0" },
      { label: "Bird Image", model: "Bird Image", license: "Apache-2.0" },
      { label: "API d'images compatible OpenAI", model: "birdimage", license: "Apache-2.0" },
    ]) {
      assert.equal(sourceLine({ ...W, source }), "BirdImage v1 · licence Apache-2.0", `${lang} ${source.label}`);
      assert.match(imageText({ ...W, source }), /\nBirdImage v1 · licence Apache-2\.0$/);
    }
    // the card itself: the caption reads exactly that, the provider is never on screen
    const el = renderImage({ ...W, source: { label: "Hugging Face Inference Providers", model: "Qwen-Image-2512",
      license: "Apache-2.0" } }, turnOf(W.file));
    const caption = el.querySelector(".image-caption");
    assert.equal(caption.textContent, "BirdImage v1 · licence Apache-2.0");
    assert.equal(caption.getAttribute("data-part"), "source");
    assert.doesNotMatch(caption.textContent, /hugging|qwen|providers|\bvia\b|IA|AI|modèle|model\b/);
    assert.doesNotMatch(texts(el), /hugging face|inference providers|qwen/i);
    // « générée par IA » stays where it informs: the alt text (written by the server in the conversation's language)
    assert.match(el.querySelector(".image-picture").getAttribute("alt"), /^Image générée par IA : Chat astronaute/);
    assert.match(texts(el.querySelector("summary")), lang === "fr" ? /^Description envoyée à BirdImage v1$/
      : /^Description sent to BirdImage v1$/);
  }
  state.prefs.lang = "fr";
  // a picture without its alt text still says it was made by AI when it has no title either
  const bare = renderImage({ ...W, alt: "", title: "" }, turnOf(W.file));
  assert.equal(bare.querySelector(".image-picture").getAttribute("alt"), "Image générée par IA");
  // the paid-plan invitation names the same public name
  const anon = renderImage({ type: "image", state: "quota", cap: "closed", limit: 0, tier: "anon", resets: 0 }, turnOf());
  assert.match(texts(anon), /Créer avec BirdImage v1/);
  state.prefs.lang = "en";
  assert.match(texts(renderImage({ type: "image", state: "quota", cap: "closed", limit: 0, tier: "anon", resets: 0 },
    turnOf())), /Create with BirdImage v1/);
  state.prefs.lang = "fr";
});

test("the card: the picture from the answer's own file, alt text, caption, actions, chips, versions", () => {
  const turn = turnOf(W.file);
  state.conv = { turns: [turnOf("bird-image-0a1b2c3d-v1.jpg"), turn] };
  const el = renderImage(W, turn);
  assert.equal(el.getAttribute("data-widget"), "image");
  assert.equal(el.getAttribute("data-version"), "2");
  const fig = el.querySelector(".image-figure");
  assert.equal(fig.style.props["--image-ratio"], "1344 / 768");
  const img = el.querySelector(".image-picture");
  assert.match(img.src, /^blob:test\//); // from memory: never an address of the image service
  assert.equal(img.getAttribute("alt"), W.alt);
  assert.equal(img.getAttribute("width"), "1344");
  assert.equal(fig.getAttribute("data-loading"), "1"); // the skeleton, until the picture is decoded
  img.dispatch("load");
  assert.equal(fig.getAttribute("data-loading"), null);
  assert.equal(el.querySelector(".image-status"), null);
  assert.match(texts(el), /Version 2/);
  assert.equal(texts(el.querySelector(".image-caption")), "BirdImage v1 · licence Apache-2.0");
  assert.doesNotMatch(texts(el), /qwen|hugging face/i);
  assert.deepEqual(acts(el).filter((a) => !/chip|restore|copy|details/.test(a)), ["image-edit", "image-download", "image-regen", "image-vary", "image-zoom", "image-versions"]);
  // Suggestions open the review dialog on exactly this file. No unbound send.
  asked.length = 0;
  el.querySelectorAll("[data-act]").find((b) => b.getAttribute("data-act") === "image-regen").click();
  el.querySelectorAll("[data-act]").find((b) => b.getAttribute("data-act") === "image-vary").click();
  el.querySelector(".image-chip").click();
  assert.equal(asked.length, 3);
  assert.equal(asked[0].file, turn.files[0]);
  assert.match(asked[0].prompt, /^Régénère cette image/);
  assert.match(asked[2].prompt, /plus réaliste/);
  // the earlier version: its thumbnail comes from the earlier turn's file, and can be taken back
  const list = el.querySelector(".image-versions");
  assert.equal(list.getAttribute("hidden"), ""); // closed at first
  list.hidden = true; // the tiny DOM does not reflect the attribute as a browser does
  const toggle = el.querySelector(".image-versions-toggle");
  toggle.click();
  assert.equal(list.hidden, false);
  assert.equal(toggle.getAttribute("aria-expanded"), "true");
  const thumb = list.querySelector(".image-thumb");
  assert.match(thumb.getAttribute("src"), /^blob:test\//);
  assert.equal(thumb.getAttribute("alt"), "Version 1 : Chat astronaute");
  list.querySelectorAll("[data-act]")[0].click();
  assert.equal(asked[3].file, state.conv.turns[0].files[0]);
  assert.match(texts(el), /1 sur 3 images restantes aujourd'hui/);
  assert.match(texts(el.querySelector(".image-details")), /a photorealistic astronaut cat at sunset/);
  assert.match(texts(el.querySelector(".image-details")), /1344 × 768 px · Graine 11/);
});

test("a first version has no versions button, and nothing reads « null »", () => {
  const first = { ...W, version: 1, file: "bird-image-0a1b2c3d-v1.jpg", history: [] };
  const el = renderImage(first, turnOf(first.file));
  assert.deepEqual(acts(el).filter((a) => !/chip|copy|details/.test(a)), ["image-edit", "image-download", "image-regen", "image-vary", "image-zoom"]);
  assert.doesNotMatch(texts(el), /null|undefined/);
  assert.doesNotMatch(texts(el), /Version 1/);
});

test("findFile: this turn first, then the newest earlier one; never a file without data", () => {
  const a = turnOf("a.jpg");
  const b = turnOf("a.jpg");
  b.files[0].data = Buffer.from("zz").toString("base64");
  assert.equal(findFile("a.jpg", a, [b]), a.files[0]);
  const empty = { files: [] };
  assert.equal(findFile("a.jpg", empty, [a, empty, b]), a.files[0]);
  assert.equal(findFile("a.jpg", empty, [empty, b]), null);
  assert.equal(findFile("a.jpg", { files: [] }, [a, b]), b.files[0]);
  assert.equal(findFile("a.jpg", null, [{ files: [{ name: "a.jpg", data: "" }] }]), null);
});

test("a picture that is no longer on this device: show a placeholder while waiting for the original", () => {
  state.conv = { turns: [] };
  const el = renderImage(W, { answer: {}, files: [] });
  assert.equal(el.getAttribute("data-state"), "ok"); // the skeleton first: files may follow the card
  assert.match(texts(el), /Affichage de l'image/);
});

test("refusal and quota cards: plain words, no picture, no prompt echoed", () => {
  const r = renderImage({ type: "image", state: "refused", rule: "sexual", title: "x", prompt: "" }, turnOf());
  assert.equal(r.getAttribute("data-state"), "refused");
  assert.match(texts(r), /Image non générée/);
  assert.match(texts(r), /Bird ne crée pas d'images à caractère sexuel/);
  assert.equal(r.querySelector("img"), null);
  const odd = renderImage({ type: "image", state: "refused", rule: "constructor" }, turnOf());
  assert.match(texts(odd), /filtre de sécurité/);
  const q = renderImage({ type: "image", state: "quota", cap: "person", limit: 3, tier: "anon", resets: 1797033600 }, turnOf());
  assert.match(texts(q), /Vous avez créé vos 3 images d'aujourd'hui/);
  assert.match(texts(q), /forfait payant/);
  const d = renderImage({ type: "image", state: "quota", cap: "deployment", limit: 3, tier: "anon", resets: 0 }, turnOf());
  assert.match(texts(d), /Bird a atteint son nombre d'images/);
  assert.doesNotMatch(texts(d), /compte gratuit/);
  // a tier closed by the owner (its daily number is 0): said as such, never « vos 0 images »
  const c = renderImage({ type: "image", state: "quota", cap: "closed", limit: 0, tier: "anon", resets: 0 }, turnOf());
  assert.match(texts(c), /Connectez-vous avec un forfait payant/);
  assert.doesNotMatch(texts(c), /0 images/);
  state.prefs.lang = "en";
  const ce = renderImage({ type: "image", state: "quota", cap: "closed", limit: 0, tier: "free", resets: 0 }, turnOf());
  assert.match(texts(ce), /does not allow image creation or editing/);
  state.prefs.lang = "fr";
  // markup in a title or a prompt stays text
  const x = renderImage({ type: "image", state: "refused", rule: "gore", title: "<img src=x onerror=alert(1)>" }, turnOf());
  assert.equal(x.querySelector("img"), null);
});

test("one daily image reads as a singular limit on the image and quota card", () => {
  for (const [lang, re, used] of [["fr", /Votre image du jour/, /utilisé votre image/], ["en", /image for today/, /used your image/]]) {
    state.prefs.lang = lang;
    const ok = renderImage({ ...W, limit: 1, left: 0 }, turnOf(W.file));
    const q = renderImage({ type: "image", state: "quota", cap: "person", tier: "pro", limit: 1, resets: 1735689600 }, turnOf());
    assert.match(texts(ok), re);
    const now = Math.floor(Date.now() / 1000);
    const current = renderImage({ ...W, limit: 1, left: 0, resets: now + 3600 }, turnOf(W.file));
    assert.match(texts(current), /Word.*PowerPoint.*\d\d:\d\d/);
    const previous = renderImage({ ...W, limit: 1, left: 0, resets: now - 1 }, turnOf(W.file));
    assert.doesNotMatch(texts(previous), re);
    assert.ok(previous.querySelector("img"));
    assert.match(texts(q), used);
    assert.doesNotMatch(texts(q), /1 (images|pictures)|Qwen/);
  }
  state.prefs.lang = "fr";
});

test("photo selection survives retry, never falls back to another image or a thumbnail", async () => {
  const { locate, editPayload } = await import("../../birds/web/static/image-edit.js");
  const user = { id: "one", role: "user", images: [{ name: "same.jpg" }, { name: "same.jpg" }] };
  const sent = new WeakMap([[user, [1, 2].map(n => ({ name: "same.jpg", url: "data:image/jpeg;base64," + Buffer.from([n]).toString("base64") }))]]);
  const first = { ...turnOf(W.history[0].file), id: "two", role: "assistant" };
  const conv = { turns: [user, first] };
  const intent = { scope: locate(conv, { turn: user, index: 1 }), content: "Edit this image. Blur the background." };
  assert.deepEqual(editPayload(conv, intent, sent).images, [sent.get(user)[1]]);
  assert.equal(editPayload(conv, intent, new WeakMap()), null);
  const scope = locate(conv, { file: first.files[0] });
  const task = { ...intent, scope };
  assert.deepEqual(editPayload(conv, task, sent).made, [{ name: W.history[0].file, turn: 1, content: B64 }]);
  conv.turns.push({ ...turnOf(W.file), id: "three", role: "assistant" });
  assert.equal(editPayload(conv, task, sent).images[0].url, "data:image/jpeg;base64," + B64);
  first.files[0].data = "";
  assert.equal(editPayload(conv, task, sent), null);
  assert.equal(editPayload({ turns: [] }, intent, sent), null);
  user.shared = true;
  assert.equal(locate(conv, { turn: user, index: 1 }), null);
});

test("chat edits reuse only the immediately preceding photo, never a later upload or a thumbnail", async () => {
  const { photoFollowUp } = await import("../../birds/web/static/made-data.js");
  const { editPayload } = await import("../../birds/web/static/image-edit.js");
  const user = { id: "one", role: "user", images: [{ name: "photo.jpg", thumb: "blob:local" }] };
  const reply = { id: "two", role: "assistant", files: [] };
  const conv = { turns: [user, reply] };
  const original = { name: "photo.jpg", url: "data:image/jpeg;base64,QUJD" };
  const sent = new WeakMap([[user, [original]]]);
  for (const text of ["Mets-le dans un avion", "ameliore le met le dans un avion", "Transforme-moi en cartoon",
    "garde le même pilote, au coucher du soleil", "Rends-la plus lumineuse", "Améliore cette photo",
    "Put him in an airplane", "Keep the same pilot, at sunset", "Improve this photo", "Remove the background"]) {
    const { scope } = photoFollowUp(conv, text, sent, "fr");
    assert.deepEqual(scope, { kind: "photo", source: user.id, name: "photo.jpg", index: 0 });
    const data = editPayload(conv, { scope, content: text }, sent);
    assert.deepEqual(data.images, [original]);
    assert.deepEqual(data.attachments, []);
    assert.deepEqual(data.messages, [{ role: "user", content: text }]);
    assert.equal(data.made, undefined);
  }
  const ask = "Mets-le dans un avion";
  assert.match(photoFollowUp(conv, ask, new WeakMap(), "fr").error, /origine/);
  const scope = photoFollowUp(conv, ask, sent).scope;
  const future = { scope, role: "user", content: ask };
  assert.equal(editPayload({ turns: [future, user, reply] }, future, sent), null);
  user.images.push({ name: "other.jpg" });
  assert.match(photoFollowUp(conv, ask, sent, "en").error, /Choose Edit/);
  const generated = { ...turnOf(W.file), id: "three", role: "assistant" };
  const current = { turns: [user, generated] };
  const followUp = photoFollowUp(current, ask, sent, "en");
  assert.deepEqual(editPayload(current, { scope: followUp.scope, content: ask }, sent).made,
    [{ name: W.file, content: B64, turn: 1 }]);
  assert.match(photoFollowUp({ turns: [user, { ...generated, files: [...generated.files, ...generated.files] }] },
    ask, sent, "fr").error, /Retoucher/);
});

test("short art direction uses the last generated picture and no private attachment", async () => {
  const {photoFollowUp}=await import("../../birds/web/static/made-data.js");
  const {editPayload}=await import("../../birds/web/static/image-edit.js");
  const request={id:"u",role:"user",images:[{name:"original.jpg"}]};
  const answer={...turnOf(W.file),id:"a",role:"assistant"};
  const sent=new WeakMap([[request,[{name:"original.jpg",url:"data:image/jpeg;base64,QUJD"}]]]);
  const conv={turns:[request,answer]};
  for(const text of ["dans un style wes anderson","et maintenant dans le style d’Hokusai","style : Art déco",
    "à la manière de Van Gogh","en style pop art","in the style of Monet","in a minimalist style",
    "Plus réaliste","En aquarelle","Au coucher du soleil","en noir et blanc"]){
    const reuse=photoFollowUp(conv,text,sent,"fr");
    assert.equal(reuse?.scope?.source,"a",text);
    const result=editPayload(conv,{scope:reuse.scope,content:text},sent);
    assert.deepEqual(result.made,[{name:W.file,content:B64,turn:1}]);
    assert.equal(result.images,undefined);
    assert.deepEqual(result.attachments,[]);
    assert.deepEqual(result.messages,[{role:"user",content:text}]);
  }
  for(const text of ["dans un style wes anderson ?","dans un style de rédaction","dans un style plus professionnel pour le mail",
    "style d’écriture","style css","Dans le style de la première version","in the style of my email","style de la présentation",
    "dans le style de Monet pour Word","et sinon comment dessiner dans un style manga","pas dans ce style"]){
    assert.equal(photoFollowUp(conv,text,sent),null,text);
  }
  for(const after of [{...answer,files:[]},{...answer,hidden:true},{...answer,shared:true}]){
    assert.equal(photoFollowUp({turns:[request,after]},"dans un style wes anderson",sent),null);
  }
});

test("photo reuse never turns ordinary conversation, analysis or document requests into a photo edit", async () => {
  const { photoFollowUp, madeFiles } = await import("../../birds/web/static/made-data.js");
  const request = { id: "one", role: "user", images: [{ name: "portrait.jpg" }] };
  const answer = { ...turnOf(W.file), id: "two", role: "assistant" };
  const conv = { turns: [request, answer] };
  const sent = new WeakMap();
  for (const text of ["Décris cette image", "Comment retoucher cette photo ?", "Don't edit this image.",
    "Traduis le texte de la photo", "Transforme cette photo en PDF", "Change la couleur du graphique Excel",
    "Régénère la réponse", "Refais la présentation", "Une nouvelle image", "Reprends la version 1",
    "Change la photo de la diapo", "Transforme ma photo en tableau", "Mets-le dans un document",
    "Garde le même format", "Comment mettre le pilote dans un avion ?", "Make a new image of a dog"]) {
    assert.equal(photoFollowUp(conv, text, sent), null, text);
  }
  const edit = "Mets-le dans un avion";
  for (const extra of [{ repo: {} }, { project: "project" }, { studio: "agent" }, { canvas: {active: "doc"} }])
    assert.equal(photoFollowUp({ ...conv, ...extra }, edit, sent), null);
  for (const flags of [{ shared: true }, { hidden: true }]) {
    assert.equal(photoFollowUp({ turns: [request, { ...answer, ...flags }] }, edit, sent), null);
    assert.deepEqual(madeFiles([{ ...answer, ...flags }], { budget: 12000 }), []);
  }
  assert.equal(photoFollowUp({ turns: [...conv.turns, { role: "user", id: "x" },
    { role: "assistant", id: "y", files: [] }] }, edit, sent), null);
});

test("the initial uploaded photo is not duplicated as an earlier file on a concrete edit", async () => {
  const { madePayload } = await import("../../birds/web/static/made-data.js");
  const lastUser = { role: "user", content: "ameliore le met le dans un avion" };
  const images = [{ name: "photo.jpg", url: "data:image/jpeg;base64,QUJD" }];
  const turn = { role: "assistant" };
  const conv = { turns: [{ ...turnOf(W.file), role: "assistant" }, lastUser, turn] };
  const args = { lastUser, images, docs: [], sent: () => images, health: { tools: ["generate_image"] } };
  assert.deepEqual(madePayload(conv, turn, args), {});
  lastUser.content = "Insère cette photo dans le document";
  assert.equal(madePayload(conv, turn, args).made.length, 2);
});

test("rendering a referenced person reuses one original without reviving unrelated files", async () => {
  const { madePayload, photoFollowUp } = await import("../../birds/web/static/made-data.js");
  const images = [{ name: "image.png", url: "data:image/jpeg;base64,QUJD" }];
  const lastUser = { id: "pasted", role: "user", images: [{name:"image.png"}] };
  const turn = { role: "assistant", id: "reply", files: [] };
  const conv = { turns: [{ ...turnOf(W.file), role: "assistant" }, lastUser, turn] };
  const sent = new WeakMap([[lastUser, images]]);
  const args = { lastUser, images, docs: [], sent: t => sent.get(t) || [], health: { tools: ["generate_image"] } };
  lastUser.content = "cette personne assise a un café";
  assert.deepEqual(madePayload(conv,turn,args), {});
  lastUser.content += " ?";
  assert.ok(madePayload(conv,turn,args).made?.length);
  for (const text of [
    "fais un rendu ultra realiste de cette personne assise a un café a paris :",
    "genere cette personne assise a un café",
    "Fais-moi un rendu ultra-réaliste de cette personne à Paris",
    "Peux-tu faire un rendu photoréaliste de cette personne ?",
    "Crée une photo de cette personne", "Fais un portrait de moi",
    "Place cette personne assise à un café", "Génère un portrait de la personne sur cette photo",
    "Create a rendering of this person sitting at a café in Paris", "Place this person at a café",
    "Could you make an ultra-realistic portrait of me?", "Generate a photo of the person in the picture",
  ]) {
    lastUser.content = text;
    assert.deepEqual(madePayload(conv, turn, args), {}, text);
    assert.equal(photoFollowUp(conv, text, sent)?.scope?.source, lastUser.id, text);
  }
  for (const text of [
    "Fais un portrait d’une autre personne", "Fais un rendu réaliste de Paris",
    "Comment faire un rendu réaliste de cette personne ?", "Décris cette personne assise à un café",
    "Peux-tu décrire cette photo ?", "Fais une description de cette personne",
    "Cette personne assise à un café ?", "cette personne assise a un café",
    "Fais un portrait de moi en 100 mots", "Create a portrait of me in a few lines",
    "Ne fais pas de rendu de moi", "Crée une photo de cette personne sans la transmettre",
    "Fais un portrait de moi dans un document Word", "Crée une image de cette personne mais ne la génère pas",
    "Create a photo of another person", "Show me how to make a portrait of this person",
    "Don't create a portrait of me", "Make a rendering of me without using my photo",
  ]) assert.equal(photoFollowUp(conv, text, sent), null, text);
});
