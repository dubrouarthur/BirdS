// Design edits in the canvas: a document section « en deux colonnes » (canvas-doc.js, as birds/canvas/docx_out.py
// writes w:cols num=2) and the design tokens set with CSSOM (canvas-tokens.js). Run: node --test tests/js/
import assert from "node:assert/strict";
import fs from "node:fs";
import { test } from "node:test";

import { columnsOf } from "../../birds/web/static/canvas-doc.js";
import { apply, copy, lookOf } from "../../birds/web/static/canvas-tokens.js";

const CSS = fs.readFileSync(new URL("../../birds/web/static/canvas.css", import.meta.url), "utf8");

/** A stand-in element: the CSSOM calls canvas-tokens.js makes (style.setProperty, classList). */
function el() {
  const props = new Map();
  const classes = new Set();
  const style = {
    setProperty: (k, v) => props.set(k, v),
    getPropertyValue: (k) => props.get(k) || "",
    get length() {
      return props.size;
    },
  };
  return new Proxy(
    { style, classList: { add: (c) => classes.add(c), contains: (c) => classes.has(c) }, props, classes },
    {
      get(target, key) {
        if (key === "style") {
          return new Proxy(style, { get: (s, k) => (/^\d+$/.test(String(k)) ? [...props.keys()][Number(k)] : s[k]) });
        }
        return target[key];
      },
    },
  );
}

test("columnsOf: a section with layout columns, never in a letter", () => {
  assert.equal(columnsOf({ layout: "columns" }, { letter: false }), true);
  assert.equal(columnsOf({ layout: "columns" }, { letter: true }), false);
  assert.equal(columnsOf({}, { letter: false }), false);
});

test("two columns on the A4 page at any zoom (as on paper), one when a phone reflows the document", () => {
  assert.match(CSS, /\.cv-cols \{\s*display: grid;\s*grid-template-columns: repeat\(2, minmax\(0, 1fr\)\);/);
  assert.match(CSS, /\.cv-doc\.is-narrow \.cv-cols \{\s*grid-template-columns: minmax\(0, 1fr\);/);
  // the page is an A4 at zoom: no container query may drop the second column of a desktop page
  assert.doesNotMatch(CSS, /@container[^{]*\{\s*\.cv-cols/);
});

const DOC = {
  theme: "corporate",
  look: {
    theme: "corporate",
    vars: { "--d-accent": "#6d28d9", "--deck-sans": '"Poppins", Carlito, Calibri, sans-serif', "--t-space": "1.25" },
    fonts: ["Poppins"],
  },
};

test("apply: the resolved variables set with setProperty, the classes of font and density", () => {
  const e = el();
  assert.equal(apply(e, DOC), true);
  assert.equal(e.props.get("--d-accent"), "#6d28d9");
  assert.equal(e.props.get("--deck-sans"), '"Poppins", Carlito, Calibri, sans-serif');
  assert.ok(e.classes.has("has-tokens") && e.classes.has("has-font") && e.classes.has("cv-airy"));
  const stage = el();
  copy(e, stage);
  assert.equal(stage.props.get("--d-accent"), "#6d28d9");
});

test("apply: nothing for another theme, a bad name or a value that could load or break out", () => {
  assert.equal(lookOf({ ...DOC, theme: "night" }), null); // a theme picked by hand afterwards
  const e = el();
  const bad = {
    theme: "corporate",
    look: { theme: "corporate", vars: { "--d-accent": "red;background:url(x)", "color": "#000000", "--d-ink": "url(http://x)" } },
  };
  assert.equal(apply(e, bad), false);
  assert.equal(e.props.size, 0);
});
