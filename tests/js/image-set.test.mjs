// Unit tests of the carousel (image-set.js): two or more pictures of one answer are one card, grouped from the
// answer's own image results (never from its text); one picture at a time with its name, caption, source and
// licence; previous / next, thumbnails, keys, swipe, never past either end; the slide shown survives a redraw; the
// actions of a slide act on that slide's picture; « Agrandir » moves through the group; the text export keeps every
// picture. Run: node --test tests/js/image-set.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

const sheet = () => readFileSync(new URL("../../birds/web/static/image-card.css", import.meta.url), "utf8");

install();
const asked = [];
globalThis.CustomEvent = class {
  constructor(type, init) {
    this.type = type;
    this.detail = init?.detail;
  }
};
globalThis.document.dispatchEvent = (e) => (asked.push(e.detail), true);
let blobs = 0;
globalThis.URL.createObjectURL = () => `blob:test/${++blobs}`;
globalThis.URL.revokeObjectURL = () => {};

const { state } = await import("../../birds/web/static/core.js");
const { IMAGE_STRINGS } = await import("../../birds/web/static/image-card.js");
const { IMAGE_SET_RENDER, frameOf, groupImages, renderImageSet, stepTo } = await import("../../birds/web/static/image-set.js");

state.prefs.lang = "fr";
const B64 = Buffer.from([0xff, 0xd8, 0xff, 0xd9]).toString("base64");
const pic = (id, title, extra = {}) => ({
  type: "image", v: 1, state: "ok", id, version: 1, file: `bird-image-${id}-v1.jpg`, mime: "image/jpeg", width: 1344,
  height: 768, title, alt: `Image générée par IA : ${title}`, prompt: `Monaco ${title}`, aspect: "wide", seed: 3,
  source: { label: "Hugging Face Inference Providers", model: "birdimage", license: "Apache-2.0" }, history: [], ...extra,
}); // prettier-ignore
const A = pic("0a1b2c3d", "Rocher de Monaco");
const B = pic("1b2c3d4e", "Port Hercule");
const C = pic("2c3d4e5f", "Casino de Monte-Carlo");
const turnOf = (...ws) => ({ answer: { widgets: ws }, files: ws.map((w) => ({ name: w.file, mime: "image/jpeg", size: 4, data: B64 })) });
const acts = (el, act) => el.querySelectorAll("[data-act]").filter((b) => b.getAttribute("data-act") === act);
const key = (el, k, target = el) => el.dispatch("keydown", { key: k, target });
const draw = (turn, items = turn.answer.widgets) => {
  state.conv = { turns: [turn] };
  const el = renderImageSet({ type: "image_set", items }, turn);
  for (const img of el.querySelectorAll(".image-picture")) img.dispatch("load"); // decoded: thumbnails, viewer
  return el;
};

test("grouping: two or more ready pictures of the answer become one entry, at the place of the first", () => {
  const weather = { type: "weather" };
  const refused = { type: "image", state: "refused", rule: "gore" };
  const out = groupImages([weather, A, refused, B, C]);
  assert.deepEqual(out.map((w) => w.type), ["weather", "image_set", "image"]);
  assert.deepEqual(out[1].items, [A, B, C]);
  assert.equal(out[2], refused); // a refusal stays its own notice
  assert.deepEqual(groupImages([weather, A, refused]), [weather, A, refused]); // one picture: its own card
  assert.deepEqual(groupImages([A, { ...B, file: "https://evil.example/x.jpg" }]).map((w) => w.type), ["image", "image"]); // not ours
  assert.equal(IMAGE_SET_RENDER.image_set, renderImageSet);
});

test("navigation never wraps; one frame as tall as the tallest picture and as wide as the widest", () => {
  assert.equal(stepTo(0, -1, 3), 0);
  assert.equal(stepTo(0, 1, 3), 1);
  assert.equal(stepTo(2, 1, 3), 2);
  assert.deepEqual(frameOf([A, { ...B, width: 768, height: 1344 }]), { tall: 0.571, wide: 1.75 }); // portrait + landscape
  assert.deepEqual(frameOf([A, B]), { tall: 1.75, wide: 1.75 }); // one shape: the frame is that picture's
});

test("French first, English parity for the carousel's words", () => {
  for (const k of ["set", "set.role", "set.slide", "set.label", "set.live", "set.count", "set.pick", "set.thumb", "set.prev", "set.next"]) {
    assert.ok(IMAGE_STRINGS.fr[k] && IMAGE_STRINGS.en[k], k);
  }
  assert.equal(IMAGE_STRINGS.fr["set.role"], "carrousel");
  assert.equal(IMAGE_STRINGS.en["set.role"], "carousel");
});

test("the card: a region, one slide group per picture, the first shown with its source and licence", () => {
  const el = draw(turnOf(A, B, C));
  assert.equal(el.getAttribute("role"), "region");
  assert.equal(el.getAttribute("aria-roledescription"), "carrousel");
  assert.equal(el.getAttribute("data-count"), "3");
  assert.equal(el.style.props["--image-w"], "1.75");
  assert.equal(el.style.props["--image-wide"], "1.75");
  assert.equal(el.style.props["--image-ratio"], undefined); // the set's frame is sized by the stylesheet, not a ratio
  const slides = el.querySelectorAll(".image-slide");
  assert.deepEqual(slides.map((s) => [s.getAttribute("role"), s.getAttribute("aria-roledescription"), s.getAttribute("aria-label")]), [
    ["group", "diapositive", "1 sur 3 : Rocher de Monaco"],
    ["group", "diapositive", "2 sur 3 : Port Hercule"],
    ["group", "diapositive", "3 sur 3 : Casino de Monte-Carlo"],
  ]);
  assert.ok(slides[0].classList.contains("is-current"));
  assert.equal(slides[0].getAttribute("aria-hidden"), null);
  for (const s of slides.slice(1)) assert.deepEqual([s.getAttribute("aria-hidden"), s.getAttribute("inert")], ["true", ""]);
  // every slide is a full picture card: name under the picture, caption with model, source and licence, actions
  for (const s of slides) {
    assert.equal(s.children[0].className, "image-figure");
    assert.match(s.querySelector(".image-caption").textContent, /Image générée par IA · modèle birdimage · via Hugging Face Inference Providers · licence Apache-2.0/);
    assert.deepEqual(s.querySelectorAll("[data-act]").map((b) => b.getAttribute("data-act")).filter((a) => !/chip|copy|details/.test(a)),
      ["image-edit", "image-download", "image-regen", "image-vary", "image-zoom"]);
  }
  assert.equal(el.querySelector(".image-set-count").textContent, "1 / 3");
  assert.equal(acts(el, "image-prev")[0].getAttribute("aria-disabled"), "true");
  assert.equal(acts(el, "image-next")[0].getAttribute("aria-disabled"), "false");
  const thumbs = el.querySelectorAll(".image-set-thumb");
  assert.deepEqual(thumbs.map((b) => b.getAttribute("aria-label")), ["Image 1 : Rocher de Monaco", "Image 2 : Port Hercule", "Image 3 : Casino de Monte-Carlo"]);
  assert.equal(thumbs[0].getAttribute("aria-current"), "true");
  assert.match(thumbs[1].querySelector("img").getAttribute("src"), /^blob:test\//); // from memory, decorative
  assert.equal(thumbs[1].querySelector("img").getAttribute("alt"), "");
  assert.equal(el.querySelector(".sr-only").textContent, ""); // nothing announced before the person moves
});

test("arrows, thumbnails and keys move one picture at a time, announce it, and stop at either end", () => {
  const el = draw(turnOf(A, B, C));
  const [prev] = acts(el, "image-prev");
  const [next] = acts(el, "image-next");
  const live = el.querySelector(".sr-only");
  const shown = () => el.querySelectorAll(".image-slide").findIndex((s) => s.classList.contains("is-current"));
  prev.click();
  assert.equal(shown(), 0);
  next.click();
  assert.equal(shown(), 1);
  assert.equal(el.querySelector(".image-set-count").textContent, "2 / 3");
  assert.equal(live.textContent, "Image 2 sur 3 : Port Hercule");
  assert.equal(el.querySelectorAll(".image-slide")[1].getAttribute("data-enter"), "next");
  el.querySelectorAll(".image-set-thumb")[2].click();
  assert.equal(shown(), 2);
  assert.equal(next.getAttribute("aria-disabled"), "true");
  next.focus();
  key(el, "ArrowRight", next);
  assert.equal(shown(), 2);
  assert.equal(document.activeElement, next); // the arrow keeps the focus at the end
  key(el, "ArrowLeft", next);
  assert.equal(shown(), 1);
  // a thumbnail with the focus: Home and End, and the focus follows the picture shown
  const thumbs = el.querySelectorAll(".image-set-thumb");
  thumbs[1].focus();
  key(el, "End", thumbs[1]);
  assert.equal(shown(), 2);
  assert.equal(document.activeElement, thumbs[2]);
  key(el, "Home", thumbs[2]);
  assert.equal(shown(), 0);
  key(el, "End", next); // Home and End only on the thumbnails
  assert.equal(shown(), 0);
  // a key in a slide: the focus moves to the same action of the new slide, never stays in a hidden one
  const edit0 = acts(el.querySelectorAll(".image-slide")[0], "image-download")[0];
  edit0.focus();
  key(el, "ArrowRight", edit0);
  assert.equal(document.activeElement, acts(el.querySelectorAll(".image-slide")[1], "image-download")[0]);
  // modifiers and fields are left alone
  el.dispatch("keydown", { key: "ArrowRight", altKey: true, target: next });
  assert.equal(shown(), 1);
});

test("a key from a folded control: the focus goes to what unfolds it on the new slide, never to the page", () => {
  // three pictures in their version 2, version 1 in the history: each slide has « Versions précédentes »
  const v2 = (w) => ({ ...w, version: 2, file: w.file.replace("-v1", "-v2"), history: [{ version: 1, file: w.file, title: w.title }] });
  const ws = [A, B, C];
  const el = draw({ answer: { widgets: ws.map(v2) }, files: ws.flatMap((w) => [w.file, v2(w).file].map((name) => ({ name, mime: "image/jpeg", size: 4, data: B64 }))) });
  const slides = el.querySelectorAll(".image-slide");
  const [next] = acts(el, "image-next");
  // « Copier la description » in slide 1's open « Description »; slide 2's is closed: its summary takes the focus
  slides[0].querySelector("details").open = true;
  const copy = acts(slides[0], "image-copy")[0];
  copy.focus();
  key(el, "ArrowRight", copy);
  const summary = slides[1].querySelector("summary");
  assert.equal(document.activeElement, summary);
  assert.equal(summary.getAttribute("data-act"), "image-details");
  // the summary has its twin on the next slide; an open « Description » there gives its own « Copier la description »
  key(el, "ArrowRight", summary);
  assert.equal(document.activeElement, slides[2].querySelector("summary"));
  key(el, "ArrowLeft", slides[2].querySelector("summary"));
  slides[2].querySelector("details").open = true;
  acts(slides[1], "image-copy")[0].focus();
  key(el, "ArrowRight", document.activeElement);
  assert.equal(document.activeElement, acts(slides[2], "image-copy")[0]);
  // « Reprendre la v1 » in slide 2's open versions; slide 3's list is hidden (the tiny DOM does not reflect the
  // attribute: set as the browser has it): its « Versions précédentes » takes the focus
  key(el, "ArrowLeft", document.activeElement);
  slides[2].querySelector(".image-versions").hidden = true;
  const restore = acts(slides[1], "image-restore")[0];
  restore.focus();
  key(el, "ArrowRight", restore);
  assert.equal(document.activeElement, acts(slides[2], "image-versions")[0]);
  // a twin that does not take the focus: the arrow, never the page
  acts(slides[1], "image-download")[0].focus = () => {};
  acts(slides[2], "image-download")[0].focus();
  key(el, "ArrowLeft", document.activeElement);
  assert.equal(slides.findIndex((s) => s.classList.contains("is-current")), 1);
  assert.equal(document.activeElement, next);
});

test("a swipe on the picture moves; a short or vertical move does not", () => {
  const el = draw(turnOf(A, B, C));
  const view = el.querySelector(".image-set-view");
  const on = (sel) => ({ closest: (s) => (s.split(", ").includes(sel) ? {} : null) }); // where the finger lands
  const swipe = (dx, dy = 0, pointerType = "touch", target = on(".image-figure")) => {
    view.dispatch("pointerdown", { pointerType, isPrimary: true, pointerId: 1, clientX: 200, clientY: 100, target });
    view.dispatch("pointermove", { pointerId: 1, clientX: 200 + dx / 2, clientY: 100 + dy / 2 });
    view.dispatch("pointermove", { pointerId: 1, clientX: 200 + dx, clientY: 100 + dy });
    view.dispatch("pointerup", { pointerId: 1 });
  };
  const count = () => el.querySelector(".image-set-count").textContent;
  swipe(-120);
  assert.equal(count(), "2 / 3");
  swipe(-20);
  assert.equal(count(), "2 / 3");
  swipe(-120, 200); // scrolling the chat
  assert.equal(count(), "2 / 3");
  swipe(-120, 0, "mouse"); // a mouse has the arrows
  assert.equal(count(), "2 / 3");
  swipe(140);
  assert.equal(count(), "1 / 3");
  assert.equal(el.querySelector(".sr-only").textContent, "Image 1 sur 3 : Rocher de Monaco");
  swipe(-120, 0, "touch", on(".image-set-arrow")); // started on the arrow over the picture's edge
  assert.equal(count(), "2 / 3");
  swipe(-120, 0, "touch", on(".image-set-thumb")); // the strip of thumbnails scrolls on its own
  assert.equal(count(), "2 / 3");
});

test("two fingers are a pinch, not a swipe; neither is a touch the browser takes over, nor a move on a zoomed page", () => {
  const el = draw(turnOf(A, B, C));
  const view = el.querySelector(".image-set-view");
  const fig = el.querySelectorAll(".image-slide")[0].querySelector(".image-figure"); // the current one
  fig.style.removeProperty = (k) => delete fig.style.props[k];
  const target = { closest: (s) => (s.split(", ").includes(".image-figure") ? {} : null) };
  const down = (id, isPrimary = true, x = 200) => view.dispatch("pointerdown", { pointerType: "touch", isPrimary, pointerId: id, clientX: x, clientY: 100, target });
  const move = (id, x) => view.dispatch("pointermove", { pointerId: id, clientX: x, clientY: 100 });
  const count = () => el.querySelector(".image-set-count").textContent;
  // a pinch: the first finger has moved sideways on its own when the second lands, then both spread
  down(1);
  move(1, 170);
  assert.match(fig.style.props.translate || "", /^-\d+px 0$/); // the picture followed the finger
  down(2, false, 230);
  assert.equal(fig.style.props.translate, undefined); // dropped: the picture back in place
  move(1, 60);
  move(2, 340);
  view.dispatch("pointerup", { pointerId: 1 });
  view.dispatch("pointerup", { pointerId: 2 });
  assert.equal(count(), "1 / 3");
  // the browser takes the touch over (pointercancel: a pinch it zooms, a scroll): no slide change
  down(3);
  move(3, 150);
  move(3, 60);
  view.dispatch("pointercancel", { pointerId: 3 });
  view.dispatch("pointerup", { pointerId: 3 });
  assert.equal(count(), "1 / 3");
  // pinch-zoomed in: a sideways move pans the page; the carousel says it to the stylesheet (touch-action)
  globalThis.visualViewport = { scale: 2.5 };
  try {
    down(4);
    move(4, 150);
    move(4, 60);
    view.dispatch("pointerup", { pointerId: 4 });
    assert.equal(count(), "1 / 3");
    assert.equal(draw(turnOf(A, B, C)).getAttribute("data-zoomed"), "");
  } finally {
    delete globalThis.visualViewport;
  }
  assert.equal(draw(turnOf(A, B, C)).getAttribute("data-zoomed"), null);
  down(5);
  move(5, 150);
  move(5, 60);
  view.dispatch("pointerup", { pointerId: 5 });
  assert.equal(count(), "2 / 3"); // one finger, not zoomed: the swipe
  // the stylesheet leaves two fingers to the browser on the picture and its arrows, and all of it once zoomed in
  const css = sheet();
  assert.match(css, /\.image-set \.image-figure \{[^}]*touch-action: pan-y pinch-zoom;/);
  assert.match(css, /\.image-set-arrow \{[^}]*touch-action: pan-y pinch-zoom;/);
  assert.match(css, /\.image-set\[data-zoomed\] \.image-figure,\s*\.image-set\[data-zoomed\] \.image-set-arrow \{\s*touch-action: auto;/);
  assert.doesNotMatch(css, /touch-action: pan-y;/);
});

test("the slide shown survives a redraw of the answer, and a new picture arriving", () => {
  const turn = turnOf(A, B, C);
  const el = draw(turn);
  acts(el, "image-next")[0].click();
  acts(el, "image-next")[0].click();
  const again = draw(turn);
  assert.equal(again.querySelector(".image-set-count").textContent, "3 / 3");
  const more = draw(turn, [A, B, C, pic("3d4e5f60", "Jardin exotique")]);
  assert.equal(more.querySelector(".image-set-count").textContent, "3 / 4");
  assert.equal(draw(turnOf(A, B)).querySelector(".image-set-count").textContent, "1 / 2"); // another answer: its first
});

test("drawn again, the strip brings the current thumbnail back into its view", () => {
  const el = draw(turnOf(A, B, C));
  const strip = el.querySelector(".image-set-thumbs");
  // the tiny DOM has no layout: a strip 60 px wide over thumbnails of 44 px every 50 px
  el.querySelectorAll(".image-set-thumb").forEach((t, k) => Object.assign(t, { offsetLeft: k * 50, offsetWidth: 44 }));
  Object.assign(strip, { clientWidth: 60, scrollLeft: 0 });
  acts(el, "image-next")[0].click();
  assert.equal(strip.scrollLeft, 42); // centred: 50 - (60 - 44) / 2
  strip.scrollLeft = 0; // a scroller re-attached (the answer drawn again) starts at its beginning
  strip.dispatch("animationstart", { target: el.querySelector(".image-figure") }); // another animation: not the strip's
  assert.equal(strip.scrollLeft, 0);
  strip.dispatch("animationstart", { target: strip }); // the strip's own: it was just drawn
  assert.equal(strip.scrollLeft, 42);
  // the stylesheet gives the strip that animation (no visible effect)
  const css = sheet();
  assert.match(css, /\.image-set-thumbs \{[^}]*animation: image-set-drawn 1ms;/);
  assert.match(css, /@keyframes image-set-drawn \{\s*from \{ opacity: 1; \}\s*\}/);
});

test("forced colours still mark the current picture: a thicker ring, dots that keep their own colours", () => {
  // forced colours repaint borders, drop shadows and give the dots the page's colour: the stylesheet says it again
  const forced = sheet().split("@media (forced-colors: active)")[1] || "";
  assert.match(forced, /^\s*\{\s*\.image-set-thumb\[aria-current="true"\] \{\s*border: 3px solid Highlight;\s*\}/);
  assert.match(forced, /\.image-set-dot \{\s*forced-color-adjust: none;\s*background: CanvasText;\s*\}/);
  assert.match(forced, /\.image-set-thumb\[aria-current="true"\] \.image-set-dot \{\s*background: Highlight;\s*\}/);
});

test("the actions of a slide act on that slide's picture: « Régénérer » on slide 2 sends slide 2's file", () => {
  const turn = turnOf(A, B, C);
  const el = draw(turn);
  acts(el, "image-next")[0].click();
  const slide = el.querySelectorAll(".image-slide")[1];
  asked.length = 0;
  acts(slide, "image-regen")[0].click();
  acts(slide, "image-edit")[0].click();
  slide.querySelector(".image-chip").click();
  assert.equal(asked.length, 3);
  for (const a of asked) assert.equal(a.file, turn.files[1]);
  assert.equal(asked[0].title, "Port Hercule");
  assert.match(asked[0].prompt, /^Régénère cette image/);
  assert.match(asked[2].prompt, /plus réaliste/);
});

test("« Agrandir » opens the viewer on that picture; previous / next and the keys move through the group", () => {
  const el = draw(turnOf(A, B, C));
  acts(el, "image-next")[0].click();
  acts(el.querySelectorAll(".image-slide")[1], "image-zoom")[0].click();
  const dlg = document.body.querySelectorAll(".image-zoom").at(-1);
  const name = dlg.querySelector(".image-zoom-name");
  assert.equal(name.textContent, "2 / 3 · Port Hercule");
  assert.equal(dlg.getAttribute("aria-label"), "Port Hercule");
  dlg.dispatch("keydown", { key: "ArrowRight" });
  assert.equal(name.textContent, "3 / 3 · Casino de Monte-Carlo");
  assert.equal(acts(dlg, "zoom-next")[0].getAttribute("aria-disabled"), "true");
  assert.equal(el.querySelector(".image-set-count").textContent, "3 / 3"); // the carousel follows the viewer
  assert.equal(el.querySelector(".sr-only").textContent, "Image 2 sur 3 : Port Hercule"); // silently (the viewer speaks)
  acts(dlg, "zoom-prev")[0].click();
  acts(dlg, "zoom-prev")[0].click();
  acts(dlg, "zoom-prev")[0].click();
  assert.equal(name.textContent, "1 / 3 · Rocher de Monaco");
});

test("the viewer over pictures of different shapes keeps one frame: previous / next never move", () => {
  const el = draw(turnOf(A, { ...B, width: 768, height: 1344 }, C)); // a portrait between two landscapes
  acts(el.querySelectorAll(".image-slide")[0], "image-zoom")[0].click();
  const dlg = document.body.querySelectorAll(".image-zoom").at(-1);
  assert.ok(dlg.classList.contains("image-zoom-set"));
  // as wide as the widest picture and as tall as the tallest, each fitted to the screen as it would be alone
  const land = (a, b, r) => `min(${a}px, var(--zoom-max-${b}), var(--zoom-max-${b === "w" ? "h" : "w"}) * ${r})`;
  assert.equal(dlg.style.props["--zoom-w"], `max(${land(1344, "w", "1.7500")}, ${land(768, "w", "0.5714")}, ${land(1344, "w", "1.7500")})`);
  assert.equal(dlg.style.props["--zoom-h"], `max(${land(768, "h", "0.5714")}, ${land(1344, "h", "1.7500")}, ${land(768, "h", "0.5714")})`);
  const frame = [dlg.style.props["--zoom-w"], dlg.style.props["--zoom-h"]];
  dlg.dispatch("keydown", { key: "ArrowRight" });
  assert.equal(dlg.querySelector(".image-zoom-name").textContent, "2 / 3 · Port Hercule");
  assert.deepEqual([dlg.style.props["--zoom-w"], dlg.style.props["--zoom-h"]], frame); // the same frame at every step
});

test("a picture alone keeps its own card, with a viewer without arrows", async () => {
  const { renderImage } = await import("../../birds/web/static/image-card.js");
  const turn = turnOf(A);
  state.conv = { turns: [turn] };
  const el = renderImage(A, turn);
  assert.equal(el.getAttribute("data-widget"), "image");
  assert.equal(el.querySelector(".image-head").children[0].tagName, "H3"); // « Image » then the name, above the picture
  el.querySelector(".image-picture").dispatch("load");
  acts(el, "image-zoom")[0].click();
  const dlg = document.body.querySelectorAll(".image-zoom").at(-1);
  assert.equal(dlg.querySelector(".image-zoom-name"), null);
  assert.equal(acts(dlg, "zoom-next").length, 0);
  assert.ok(!dlg.classList.contains("image-zoom-set")); // its own size, as before
  assert.equal(dlg.style.props["--zoom-w"], undefined);
});

test("renderWidgets draws one carousel; the text export still lists every picture", async () => {
  const widgets = await import("../../birds/web/static/widgets.js");
  const turn = turnOf(A, B, C);
  state.conv = { turns: [turn] };
  const el = widgets.renderWidgets(turn, turn.answer.widgets);
  assert.equal(el.querySelectorAll(".image-set").length, 1);
  assert.equal(el.querySelectorAll(".image-slide").length, 3);
  assert.equal(el.children.length, 1);
  const text = widgets.widgetsText(turn);
  for (const w of [A, B, C]) assert.match(text, new RegExp(`Image générée par IA — ${w.title}`));
  const one = widgets.renderWidgets(turnOf(A), [A]);
  assert.equal(one.querySelectorAll(".image-set").length, 0);
});
