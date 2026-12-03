// What the next message carries about the conversation's deliverable once the panel is closed: a reference with the
// deck's or document's TEXT (« qu'as-tu mis sur la diapo 4 ? » is answered from it), never the whole document.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { state } from "../../birds/web/static/core.js";
import { payload } from "../../birds/web/static/canvas.js";

state.prefs.lang = "fr";

function conv(kind, doc) {
  return {
    turns: [],
    canvas: { active: "a0123456789ab", list: { a0123456789ab: { aid: "a0123456789ab", kind, cur: 0, versions: [{ n: 3, doc }] } } },
  };
}

const DECK = {
  kind: "deck",
  title: "Vélos cargo",
  blocks: [
    { id: "b1", title: "Le marché", parts: [{ t: "text", text: "Ventes 2023 : 42 000 vélos cargo." }] },
    { id: "b2", title: "Les usages", parts: [{ t: "list", items: ["Livraison", "Familles"] }] },
  ],
};

test("panel closed: a reference with the deck's text, no document", () => {
  const out = payload(conv("deck", DECK)).canvas;
  assert.equal(out.aid, "a0123456789ab");
  assert.equal(out.version, 3);
  assert.equal(out.open, false);
  assert.equal(out.doc, undefined);
  assert.match(out.text, /^# Vélos cargo/);
  assert.match(out.text, /## Le marché\nVentes 2023 : 42 000 vélos cargo\./);
  assert.match(out.text, /- Livraison/);
});

test("the text is capped and a code page sends none", () => {
  const big = { ...DECK, blocks: [{ id: "b1", title: "x", parts: [{ t: "text", text: "y".repeat(40000) }] }] };
  assert.equal(payload(conv("deck", big)).canvas.text.length, 16000);
  const code = payload(conv("code", { kind: "code", title: "Site", files: [{ name: "index.html", text: "<p>x</p>" }] }));
  assert.equal(code.canvas.text, undefined);
});

test("a phone, sheet closed: the deliverable in hand goes whole, so a named edit applies (revue 03/12/2026)", () => {
  const w = globalThis;
  const had = w.matchMedia;
  w.matchMedia = (q) => ({ matches: /max-width: 1000px/.test(q), addEventListener() {} });
  try {
    const out = payload(conv("deck", DECK)).canvas;
    assert.equal(out.open, false);
    assert.equal(out.doc.title, "Vélos cargo");
    assert.equal(out.text, undefined);
    // a deliverable that is not the one in hand, or a huge one: still a reference
    const other = conv("deck", DECK);
    other.canvas.active = null;
    assert.equal(payload(other).canvas, undefined);
    const big = { ...DECK, blocks: [{ id: "b1", title: "x", parts: [{ t: "text", text: "y".repeat(320000) }] }] };
    const ref = payload(conv("deck", big)).canvas;
    assert.equal(ref.doc, undefined);
    assert.equal(ref.text.length, 16000);
  } finally {
    w.matchMedia = had;
  }
});
