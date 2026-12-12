import assert from "node:assert/strict";
import { test } from "node:test";
import { install } from "../fixtures/fakedom.mjs";

install();
const { state, t } = await import("../../birds/web/static/core.js");
const { MODULES, moduleText } = await import("../../birds/web/static/modules.js");

for (const lang of ["fr", "en"]) {
  test(`calculator (${lang}): read-only results keep copy, notes and sources without edit hints`, () => {
    state.prefs.lang = lang;
    const value = lang === "fr" ? "307 303" : "307,303";
    const w = {
      type: "calc", kind: "arithmetic", lang, inputs: [], title: "Bird",
      rows: [{ label: "713 × 431 =", value, main: true }],
    };
    const card = MODULES.calc(w);
    assert.equal(card.querySelector(".calc-inputs"), null);
    assert.equal(card.querySelector(".widget-source"), null);
    assert.equal(card.querySelector("output").textContent, value);
    assert.equal(card.querySelector("[data-act]").dataset.act, "calc-copy");
    assert.equal(moduleText(w), `Bird\n713 × 431 = ${value}`);
    const annotated = MODULES.calc({ ...w, note: "A1", source: "B2" });
    assert.equal(annotated.querySelector(".widget-source").textContent, lang === "fr" ? "A1 Source : B2." : "A1 Source: B2.");
    const editable = MODULES.calc({
      ...w, kind: "percent_of",
      inputs: [{ key: "base", label: "Base", value: "30" }, { key: "pct", label: "%", value: "10" }],
      rows: [{ label: "10 %", value: "3" }],
    });
    assert.equal(editable.querySelector(".widget-source").textContent, t("mod.calc.note"));
    const base = editable.querySelector("input");
    base.value = "40";
    base.dispatch("input");
    assert.equal(editable.querySelector("output").textContent, "4");
  });
}
