// Unit tests of « Votre empreinte avec Bird », the carte sobriété and the Easter egg's keys (green-data.js), and of
// their strings (green-i18n.js). Run: node --test tests/js/green.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import * as F from "../../birds/web/static/footprint-data.js";
import * as G from "../../birds/web/static/green-data.js";
import { GREEN_STRINGS } from "../../birds/web/static/green-i18n.js";

const sum = (over = {}) => ({ n: 4, energyN: 4, wh: 0.2, low: 0.08, high: 2.4, ...over });

test("the large assistants carry their sourced per-prompt water next to their energy", () => {
  const [pub, stated] = F.REFERENCES;
  assert.deepEqual([pub.wh, pub.ml], [0.24, 0.26]); // Google, August 2025
  assert.deepEqual([stated.wh, stated.ml], [0.34, 0.32]); // Sam Altman, June 2025
  assert.ok(/^https:\/\//.test(pub.url) && /^https:\/\//.test(stated.url));
  assert.equal(G.PHONE.value, 19); // US EPA smartphone charge, Wh
  assert.ok(/epa\.gov/.test(G.PHONE.url));
});

test("« more than N times less » is rounded against Bird and never claimed below 2", () => {
  assert.equal(G.timesLess(3.4), 3);
  assert.equal(G.timesLess(3), 2); // exactly 3 is not « more than 3 »
  assert.equal(G.timesLess(4.86), 4); // 0.34 / 0.07, the site's « plus de 4× »
  assert.equal(G.timesLess(1.9), null);
  assert.equal(G.timesLess(0.5), null);
  assert.equal(G.timesLess(null), null);
  assert.equal(G.timesLess(Infinity), null);
});

test("the figures come from the sum and the references only", () => {
  const s = G.sobriety(sum(), F.REFERENCES);
  assert.equal(s.wh, 0.2);
  assert.equal(s.ml, F.water(0.2));
  assert.equal(s.perAnswer, 0.05);
  // the lowest reference first: the comparison least favourable to Bird
  assert.deepEqual(s.vs.map((v) => v.key), ["published", "stated"]);
  const b = s.base;
  assert.ok(Math.abs(b.refWh - 4 * 0.24) < 1e-12 && Math.abs(b.refMl - 4 * 0.26) < 1e-12);
  assert.ok(Math.abs(b.saved - (0.96 - 0.2)) < 1e-12);
  assert.ok(Math.abs(b.ratio - 4.8) < 1e-12);
  assert.equal(b.times, 4);
  assert.ok(Math.abs(s.drop - F.water(0.2) / 1.04) < 1e-12);
  assert.ok(Math.abs(s.phoneShare - 0.2 / 19) < 1e-12);
  assert.equal(s.phoneFull, 0);
  assert.ok(Math.abs(s.answersPerCharge - 380) < 1e-9);
});

test("no energy figure, nothing drawn; no reference, no comparison; Bird above the reference, no « times less »", () => {
  assert.equal(G.sobriety(sum({ energyN: 0, wh: 0 }), F.REFERENCES).n, 0);
  const alone = G.sobriety(sum(), []);
  assert.equal(alone.base, null);
  assert.equal(alone.drop, 0);
  const heavy = G.sobriety(sum({ wh: 2 }), F.REFERENCES);
  assert.ok(heavy.base.ratio < 1 && heavy.base.saved < 0 && heavy.base.times === null);
  assert.equal(heavy.drop, 1); // the drop overflows: drawn full, never more
  const many = G.sobriety(sum({ energyN: 900, n: 900, wh: 45 }), F.REFERENCES);
  assert.equal(many.phoneFull, 2);
});

test("an illustration shows a share above zero with a thin floor, never smaller than true", () => {
  assert.equal(G.visibleShare(0), 0);
  assert.equal(G.visibleShare(0.001), 0.02);
  assert.equal(G.visibleShare(0.5), 0.5);
  assert.equal(G.visibleShare(3), 1);
  assert.equal(G.dropLevel(0), G.DROP_BOX.bottom);
  assert.equal(G.dropLevel(1), G.DROP_BOX.top);
});

const model = (over = {}) => ({
  lang: "fr",
  kicker: "Une conversation avec Bird",
  title: "Ma carte sobriété",
  big: "≈ 0,2 Wh",
  bigLabel: "d'électricité pour 4 réponse(s)",
  stats: [
    { label: "CO₂e (France)", value: "≈ 5,8 mg CO₂e" },
    { label: "Charge de smartphone", value: "1,1 %" },
    { label: "Économisé (estimation)", value: "≈ 0,76 Wh" },
  ],
  headline: "Plus de 4 fois moins d'électricité qu'un grand assistant",
  notes: ["Bird : estimé d'après les tokens.", "Grand assistant : Gemini 0,24 Wh (Google, août 2025). Estimation."],
  demo: "",
  drop: 0.2,
  dropLabel: "Eau : Bird (plein) · grand assistant (pointillés)",
  tagline: "Léger · conçu en France",
  url: "",
  ...over,
});

test("the card is a self-contained SVG of the figures it is given", () => {
  const svg = G.cardSvg(model());
  assert.ok(svg.startsWith("<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"1200\" height=\"630\""));
  for (const s of ["≈ 0,2 Wh", "≈ 5,8 mg CO₂e", "≈ 0,76 Wh", "Plus de 4 fois moins", "Léger · conçu en France", "Estimation."])
    assert.ok(svg.includes(s), s);
  // nothing fetched, nothing run: no script, no external reference, no event handler
  assert.ok(!/<script|<image|<foreignObject|href=|xlink|on\w+=/i.test(svg));
  assert.ok(!/url\((?!#card-drop\))/.test(svg));
  // a demo card says so
  assert.ok(G.cardSvg(model({ demo: "Démo : réponses scriptées" })).includes("Démo : réponses scriptées"));
});

test("the card escapes what it writes and wraps its notes", () => {
  const svg = G.cardSvg(model({ title: '<script>"x"&</script>' }));
  assert.ok(svg.includes("&lt;script&gt;&quot;x&quot;&amp;&lt;/script&gt;") && !svg.includes("<script>"));
  assert.deepEqual(G.wrap("un deux trois quatre", 9), ["un deux", "trois", "quatre"]);
  const long = "mot ".repeat(80);
  const lines = G.wrap(long, 136);
  assert.ok(lines.every((l) => l.length <= 136) && lines.join(" ") === long.trim());
  assert.equal(G.cardName("fr", new Date("2026-12-02T10:00:00Z"), "png"), "carte-sobriete-bird-2026-12-02.png");
  assert.equal(G.cardName("en", new Date("2026-12-02T10:00:00Z"), "svg"), "bird-frugality-card-2026-12-02.svg");
});

test("the Easter egg's keys: the Konami code, case-insensitive, and a repeated ↑ does not restart it", () => {
  let p = 0;
  for (const k of ["ArrowUp", "ArrowUp", "ArrowUp", "ArrowDown", "ArrowDown", "ArrowLeft", "ArrowRight", "ArrowLeft", "ArrowRight", "B", "a"])
    p = G.konamiStep(p, k);
  assert.equal(p, G.KONAMI.length);
  assert.equal(G.konamiStep(5, "x"), 0);
  assert.equal(G.konamiStep(5, "ArrowUp"), 1);
});

test("French and English strings have the same keys and the same placeholders", () => {
  const { fr, en } = GREEN_STRINGS;
  assert.deepEqual(Object.keys(fr).sort(), Object.keys(en).sort());
  const vars = (s) => (s.match(/\{\w+\}/g) || []).sort();
  for (const k of Object.keys(fr)) assert.deepEqual(vars(fr[k]), vars(en[k]), k);
  assert.ok(Object.keys(fr).every((k) => /^(green|delight)\./.test(k)));
  // the brand line: light, designed in France
  assert.match(fr["green.card.tagline"], /conçu en France/);
  assert.match(en["green.card.tagline"], /designed in France/);
});
