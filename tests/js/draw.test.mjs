// Unit tests of the drawing card's pure parts (draw.js): strings in both languages, the node whitelist (the same as
// birds/harness/draw.py), the silhouette underlays, the standalone file (escaped text, the server's colours inside the
// file only), the file name and the plain-text copy.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { state } from "../../birds/web/static/core.js";
import {
  DRAW_STRINGS,
  checkNodes,
  drawText,
  expand,
  fileName,
  standaloneSvg,
} from "../../birds/web/static/draw.js";

state.prefs.lang = "fr";

const W = {
  type: "draw",
  title: "Un mouton",
  version: 2,
  alt: "Dessin : un mouton blanc au centre sur l'herbe ; un ciel de jour.",
  css: ".dr-f-white{fill:#ffffff}",
  nodes: [
    "svg",
    { viewBox: "0 0 800 600", class: "dr-svg dr-bg-day dr-style-flat", role: "img", focusable: "false" },
    ["title", {}, "Un mouton </title><script>alert(1)</script>"],
    ["g", { class: "dr-it dr-c-white", transform: "translate(400 544) scale(2.4 2.4)" },
      ["g", { class: "dr-f-m dr-u" }, ["circle", { cx: "0", cy: "-40", r: "14" }], ["circle", { cx: "10", cy: "-50", r: "14" }]]],
  ],
  source: { label: "Dessin de Bird à partir de votre demande", license: "Libre réutilisation (CC0 / vos créations)" },
};

test("French first, English parity: the same keys, no empty string, the same placeholders", () => {
  const { fr, en } = DRAW_STRINGS;
  assert.deepEqual(Object.keys(fr).sort(), Object.keys(en).sort());
  for (const k of Object.keys(fr)) {
    assert.ok(fr[k] && en[k], k);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(fr[k]), vars(en[k]), k);
  }
});

test("the whitelist refuses scripts, links, handlers, styles and url()", () => {
  assert.ok(checkNodes(W.nodes));
  for (const bad of [
    ["svg", {}, ["script", {}, "alert(1)"]],
    ["svg", {}, ["image", { href: "http://x" }]],
    ["svg", {}, ["circle", { onclick: "x()" }]],
    ["svg", {}, ["g", { style: "fill:red" }]],
    ["svg", {}, ["rect", { class: "url(#a)" }]],
    ["svg", {}, ["foreignObject", {}]],
    ["svg", {}, ["path", { d: 'M0 0"/><script>' }]],
    ["svg", [], []],
    "just text",
  ])
    assert.equal(checkNodes(bad), typeof bad === "string" ? true : false, JSON.stringify(bad));
});

test("a silhouette gets its ink underlay, under the fill", () => {
  const out = expand(W.nodes);
  const item = out[3];
  assert.equal(item[2][0], "g");
  assert.equal(item[2][1].class, "dr-ou");
  assert.equal(item[3][1].class, "dr-f-m");
  assert.equal(item[2].length, 4); // the same two circles
});

test("the standalone file escapes the text and holds the colours inside it", () => {
  const svg = standaloneSvg(W);
  assert.match(svg, /^<\?xml version="1\.0" encoding="UTF-8"\?>\n<svg xmlns="http:\/\/www\.w3\.org\/2000\/svg" width="800"/);
  assert.match(svg, /<style>\.dr-f-white\{fill:#ffffff\}<\/style>/);
  assert.ok(!svg.includes("<script"));
  assert.ok(svg.includes("&lt;/title&gt;&lt;script&gt;"));
  assert.ok(svg.includes('class="dr-ou"'));
  assert.equal(standaloneSvg({ ...W, nodes: ["svg", {}, ["script", {}, "x"]] }), "");
  assert.ok(!standaloneSvg({ ...W, css: "</style><script>x</script>" }).includes("<script"));
});

test("a stored card cannot point the downloaded file outside it (CSS references, a foreign namespace)", () => {
  for (const css of ["svg{background:url(https://x.example/t.png)}", "@import 'https://x.example/a.css';",
    ".a{fill:\\75 rl(x)}", ".a{background-image:image-set('x.png' 1x)}"]) {
    const svg = standaloneSvg({ ...W, css });
    assert.ok(svg.includes("<style></style>"), css);
    assert.ok(!/url\(|@import|image-set/.test(svg), css);
  }
  const xhtml = ["svg", {}, ["g", { xmlns: "http://www.w3.org/1999/xhtml" }, ["text", {}, "x"]]];
  assert.equal(checkNodes(xhtml), false);
  assert.equal(standaloneSvg({ ...W, nodes: xhtml }), "");
  assert.equal(checkNodes(["svg", { xmlns: "http://www.w3.org/2000/svg" }]), true);
});

test("file name and plain text", () => {
  assert.equal(fileName(W), "Un-mouton-v2");
  assert.equal(fileName({ title: "Éléphant / rose !", version: 1 }), "Elephant-rose");
  const text = drawText(W);
  assert.match(text, /^Dessin — Un mouton \(Version 2\)/);
  assert.match(text, /CC0/);
});

test("the styles' filters: fixed ids only, and the only reference kept in the file is one of them", () => {
  const fx = ["defs", {}, ["filter", { id: "dr-fx-crayon" }, ["feTurbulence", { type: "fractalNoise", baseFrequency: "0.03" }]]];
  const ok = [W.nodes[0], W.nodes[1], fx, ...W.nodes.slice(2)];
  assert.equal(checkNodes(ok), true);
  const badId = ["defs", {}, ["filter", { id: "x-evil" }]];
  assert.equal(checkNodes([W.nodes[0], W.nodes[1], badId]), false);
  const href = ["defs", {}, ["filter", { id: "dr-fx-crayon", href: "#x" }]];
  assert.equal(checkNodes([W.nodes[0], W.nodes[1], href]), false);
  const local = standaloneSvg({ ...W, nodes: ok, css: ".dr-style-crayon .dr-scene{filter:url(#dr-fx-crayon)}" });
  assert.match(local, /url\(#dr-fx-crayon\)/);
  const outside = standaloneSvg({ ...W, nodes: ok, css: ".dr-scene{filter:url(#dr-fx-crayon)}.x{background:url(https://e.x)}" });
  assert.doesNotMatch(outside, /url\(/);
});
