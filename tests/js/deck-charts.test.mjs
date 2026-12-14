// Charts of decks and documents (docs/CHARTS.md § Présentations et documents): the preview follows the layout the
// server decided once for every renderer (birds/harness/chartsense.look) — horizontal bars, the value range, an
// axis or values, gaps kept — and every theme's series colours read against the slide (≥ 3:1, WCAG 1.4.11).
// Under Node with the tiny DOM of tests/fixtures/fakedom.mjs. Run: node --test tests/js/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

const document = install();
document.createElementNS = (_ns, tag) => document.createElement(tag);

const { chartSvg } = await import("../../birds/web/static/previews.js");

const all = (el) => [el, ...(el.childNodes || []).flatMap((c) => all(c))];
const tags = (svg, tag) => all(svg).filter((e) => String(e.tagName || "").toLowerCase() === tag);
const attr = (e, k) => (e.getAttribute ? e.getAttribute(k) : e.attributes?.[k]);

const pal = ["1E5BD8", "0B1B3F"];

test("long labels: horizontal bars, every label written whole", () => {
  const ch = { t: "barh", u: "", cats: ["Auvergne-Rhône-Alpes", "Provence-Alpes-Côte d'Azur"], pal,
               ser: [{ n: "V", v: [42, 35] }], lk: { orient: "h", ymin: 0, ymax: 50, step: 10 } }; // prettier-ignore
  const svg = chartSvg(ch, 960, 420);
  const texts = tags(svg, "text").map((e) => e.textContent);
  assert.ok(texts.includes("Auvergne-Rhône-Alpes") && texts.includes("Provence-Alpes-Côte d'Azur"));
  const rects = tags(svg, "rect");
  assert.equal(rects.length, 2);
  assert.ok(Number(attr(rects[0], "width")) > Number(attr(rects[1], "width"))); // 42 drawn longer than 35
});

test("a missing value is a gap, never a bar or a point at zero", () => {
  const bars = chartSvg({ t: "bar", u: "", cats: ["A", "B", "C"], pal, ser: [{ n: "V", v: [3, null, 5] }],
                          lk: { ymin: 0, ymax: 5, step: 1 } }, 960, 420); // prettier-ignore
  assert.equal(tags(bars, "rect").length, 2);
  const line = chartSvg({ t: "line", u: "", cats: ["2019", "2020", "2021", "2022"], pal,
                          ser: [{ n: "V", v: [1, 2, null, 4] }] }, 960, 420); // prettier-ignore
  assert.equal(tags(line, "circle").length, 3); // no point for 2021
  assert.equal(tags(line, "polyline").length, 1); // 2019-2020 drawn, the lone 2022 point is not bridged
});

test("the value range of the look is the drawing's: an axis off zero is drawn with its values and its unit", () => {
  const ch = { t: "line", u: "%", cats: ["2020", "2021", "2022"], pal, ser: [{ n: "Chômage", v: [8.1, 7.9, 7.4] }],
               lk: { ymin: 7.4, ymax: 8.2, step: 0.2, break: true, labels: "values" } }; // prettier-ignore
  const svg = chartSvg(ch, 960, 420);
  const grid = all(svg).filter((e) => attr(e, "class") === "sh-grid");
  assert.equal(grid.length, 5); // 7.4, 7.6, 7.8, 8.0, 8.2
  assert.ok(all(svg).some((e) => attr(e, "class") === "sh-unit" && e.textContent === "%"));
});

test("many points: an axis and gridlines instead of a value on every mark", () => {
  const cats = Array.from({ length: 20 }, (_, i) => String(2000 + i));
  const svg = chartSvg({ t: "line", u: "", cats, pal, ser: [{ n: "V", v: cats.map((_, i) => i + 1) }],
                        lk: { labels: "axis", ymin: 0, ymax: 20, step: 5 } }, 960, 420); // prettier-ignore
  assert.ok(all(svg).filter((e) => attr(e, "class") === "sh-grid").length >= 4);
  assert.ok(!tags(svg, "text").some((e) => e.textContent === "20" && attr(e, "font-weight") === "700"));
});

// ------------------------------------------------------------------ the theme palettes (≥ 3:1 on the slide)

const lum = (hex) => {
  const c = [0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const l = c.map((x) => (x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4));
  return 0.2126 * l[0] + 0.7152 * l[1] + 0.0722 * l[2];
};
const ratio = (a, b) => {
  const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
};
const css = readFileSync(new URL("../../birds/web/static/canvas.css", import.meta.url), "utf8");
const BG = Object.fromEntries([...css.matchAll(/\.cvt-([a-z]+)\s*\{[^}]*?--d-bg:\s*#([0-9a-f]{6})/gi)]
  .map(([, theme, value]) => [theme, value.toUpperCase()]));

test("every series colour of every theme reads against its slide (≥ 3:1), the five a pie may use", () => {
  const src = readFileSync(new URL("../../birds/web/static/canvas.js", import.meta.url), "utf8");
  const block = src.slice(src.indexOf("const PALETTES = {"), src.indexOf("};", src.indexOf("const PALETTES = {")));
  const themes = [...block.matchAll(/(\w+): \[([^\]]+)\]/g)].map((m) => [m[1], m[2].match(/[0-9A-F]{6}/g)]);
  assert.equal(themes.length, 20);
  assert.deepEqual(Object.keys(BG).sort(), themes.map(([theme]) => theme).sort());
  for (const [theme, colors] of themes)
    for (const c of colors.slice(0, 5))
      assert.ok(ratio(c, BG[theme]) >= 3, `${theme} ${c}: ${ratio(c, BG[theme]).toFixed(2)}:1 on ${BG[theme]}`);
});
