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

test("the picker greys out the birds out of reach and says why", async () => {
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
  const ticks = menu.querySelectorAll(".rf-tick").filter((b) => b.getAttribute("data-level") !== "auto");
  // the main levels come first and the others sit under « Plus »: a row is found by its level, not its place
  const at = (lvl) => ticks.find((b) => b.getAttribute("data-level") === lvl);
  const off = ticks.filter((b) => b._cls().includes("rf-off")).map((b) => b.getAttribute("data-level"));
  assert.deepEqual(off, ["faucon", "chouette", "albatros"]);
  assert.match(at("chouette").title, /Indisponible sur ce modèle local\s:\scontexte 8\sk/);
  assert.equal(at("chouette").getAttribute("aria-disabled"), "true");
  assert.equal(at("hirondelle").getAttribute("aria-disabled"), null);
  // the row out of reach says why in its own hint line (visible, not only on hover)
  assert.match(document.getElementById("rf-hint-chouette").textContent, /^Indisponible sur ce modèle local\s:\scontexte 8\sk$/);
  const note = document.getElementById("rf-local-note");
  assert.equal(note.hidden, false);
  assert.match(note.textContent, /^Bird local\s:\sréflexion adaptée à votre carte$/);
  // a bird out of reach (aria-disabled): nothing chosen, nothing stored (the person's own bird comes back with the
  // hosted model), the reason read aloud (aria-live)
  at("chouette").click();
  assert.deepEqual(picked, []);
  assert.equal(state.reflexion, "auto");
  assert.match(document.getElementById("rf-now-hint").textContent, /^Indisponible sur ce modèle local\s:\scontexte 8\sk$/);
  // a bird it can hold: chosen, checked, the menu closes
  at("hirondelle").click();
  assert.deepEqual(picked, ["hirondelle"]);
  assert.equal(state.reflexion, "hirondelle");
  assert.equal(at("hirondelle").getAttribute("aria-checked"), "true");
  assert.equal(menu.hidden, true);
  // back on the hosted model: reopened, nothing greyed, no note
  state.reflexionLimits = null;
  updatePicker();
  button.dispatch("click", { detail: 1 });
  assert.equal(menu.hidden, false);
  assert.equal(menu.querySelectorAll(".rf-tick").filter((b) => b._cls().includes("rf-off")).length, 0);
  assert.equal(document.getElementById("rf-local-note").hidden, true);
});
