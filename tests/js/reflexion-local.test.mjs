// Bird local's Mode Réflexion (birds/harness/capacity.py → /api/health « local_model »): the limits read, the
// choice that falls back to « Auto » and comes back with the hosted model, and the picker that greys out the birds
// the model server cannot hold, with the reason on hover and in the hint. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";
import * as R from "../../birds/web/static/reflexion-data.js";

const LM8K = {
  context: 8192, tokens_per_s: 48.2, levels: ["colibri", "hirondelle"], agent: false,
  off: { faucon: { why: "context" }, chouette: { why: "context" }, albatros: { why: "context" } },
}; // prettier-ignore

test("limits come from the server only, and are null elsewhere", () => {
  assert.equal(R.localLimits(null), null);
  assert.equal(R.localLimits({ levels: "x" }), null);
  assert.equal(R.localLimits({ levels: [] }), null);
  const l = R.localLimits(LM8K);
  assert.deepEqual(l.levels, ["colibri", "hirondelle"]);
  assert.equal(l.context, 8192);
  assert.equal(l.agent, false);
  assert.equal(R.isLimited(l), true);
  assert.equal(R.isLimited(R.localLimits({ levels: R.LEVELS, agent: true })), false);
  assert.deepEqual(R.localLimits({ levels: ["albatros", "bogus", "colibri"] }).levels, ["colibri", "albatros"]);
});

test("a bird the server cannot hold gives way to Auto; the person's choice is untouched", () => {
  const l = R.localLimits(LM8K);
  assert.equal(R.effectiveChoice("chouette", l), "auto");
  assert.equal(R.effectiveChoice("hirondelle", l), "hirondelle");
  assert.equal(R.effectiveChoice("auto", l), "auto");
  assert.equal(R.effectiveChoice("chouette", null), "chouette"); // the hosted model: their choice again
  assert.equal(R.clampLevel("albatros", l), "hirondelle");
  assert.equal(R.clampLevel("colibri", l), "colibri");
});

test("the reason names the context or the speed", () => {
  const l = R.localLimits(LM8K);
  assert.deepEqual(R.offReason(l, "faucon"), { key: "rf.off.context", vars: { k: "8 k" } });
  assert.equal(R.offReason(l, "hirondelle"), null);
  const slow = R.localLimits({ levels: ["colibri", "hirondelle"], tokens_per_s: 11.6, off: { faucon: { why: "speed" } } });
  assert.deepEqual(R.offReason(slow, "faucon"), { key: "rf.off.speed", vars: { n: 12 } });
  assert.equal(R.kTokens(4096), "4 k");
  assert.equal(R.kTokens(16384), "16 k");
});

test("the slider offers available levels and explains local limits", async () => {
  const document = install();
  globalThis.window.matchMedia = () => ({ matches: false });
  globalThis.window.innerWidth = 1280;
  globalThis.window.innerHeight = 900;
  document.removeEventListener = () => {};
  const proto = Object.getPrototypeOf(document.createElement("div"));
  proto.getBoundingClientRect ||= () => ({ left: 100, top: 700 });
  const setAttr = proto.setAttribute;
  proto.setAttribute = function (k, v) {
    setAttr.call(this, k, v);
    if (k === "hidden") this.hidden = true; // as a browser does: the attribute is the property
  };
  proto.replaceWith ||= function (...nodes) {
    const p = this.parentNode;
    const i = p.childNodes.indexOf(this);
    this.remove();
    for (const n of nodes) {
      n.remove?.();
      n.parentNode = p;
    }
    p.childNodes.splice(i, 0, ...nodes);
  };
  proto.after ||= function (...nodes) {
    const p = this.parentNode;
    const i = p.childNodes.indexOf(this) + 1;
    for (const n of nodes) {
      n.remove?.();
      n.parentNode = p;
    }
    p.childNodes.splice(i, 0, ...nodes);
  };
  const { state } = await import("../../birds/web/static/core.js");
  const { mountPicker, updatePicker } = await import("../../birds/web/static/reflexion.js");
  state.prefs.lang = "fr";
  state.reflexion = "auto";
  state.reflexionLimits = R.localLimits(LM8K);
  const slot = document.createElement("span");
  document.body.append(slot);
  const picked = [];
  mountPicker(slot, (c) => {
    picked.push(c);
    state.reflexion = c;
    updatePicker();
  });
  const button = document.getElementById("rf-button");
  button.dispatch("click", { detail: 1 });
  const menu = document.getElementById("rf-menu");
  assert.equal(menu.hidden, false);
  const slider = document.getElementById("rf-range");
  const move = n => { slider.value = String(n); slider.dispatch("input"); };
  const thumb = menu.querySelector(".rf-thumb");
  assert.equal(thumb.style.props["--stop"], 0);
  assert.equal(slider.max, "2");
  assert.equal(slider.getAttribute("aria-valuetext"), "Auto");
  const note = document.getElementById("rf-local-note");
  assert.equal(note.hidden, false);
  assert.match(note.textContent, /contexte 8\sk/);
  move(4);
  assert.deepEqual(picked, []);
  assert.equal(slider.value,"0");
  move(2);
  assert.deepEqual(picked, ["hirondelle"]);
  assert.equal(slider.getAttribute("aria-valuetext"),"Rapide");
  assert.equal(menu.hidden,false);
  assert.equal(thumb.style.props["--stop"], 1);
  assert.equal(thumb.dataset.level, "hirondelle");
  // Local capacity can change while the popover is open. Do not lose the saved choice.
  state.reflexionLimits = {levels:["colibri","faucon"],off:{}};
  updatePicker();
  assert.equal(slider.value,"0");
  assert.equal(state.reflexion,"hirondelle");
  move(2);
  assert.equal(state.reflexion,"faucon");
  state.reflexionLimits = null;
  updatePicker();
  assert.equal(slider.max,"5");
  assert.equal(thumb, menu.querySelector(".rf-thumb"), "the same thumb slides as the scale changes");
  assert.equal(thumb.style.props["--stop"], 3 / 5);
  assert.equal(slider.value,"3");
  assert.equal(note.hidden,true);
  move(5);
  assert.equal(state.reflexion,"albatros");
  move(0);
  assert.equal(state.reflexion,"auto");
});
