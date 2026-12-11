// A connector's logo as a tile (connector-tile.js) and the chat card's copy of its rule (connectors-data.js iconOf):
// local files only, a glyph's colour that stands out of its tile at 3:1 on both themes, a monogram's tint that is the
// same every time, the file pattern shared with the server (birds/web/studio/connector_icons.py).
// Run: node --test tests/js/connector-tile.test.mjs
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { test } from "node:test";

import * as T from "../../birds/web/static/connector-tile.js";
import { candidates, iconOf } from "../../birds/web/static/connectors-data.js";

const CAT = JSON.parse(readFileSync(new URL("../../birds/web/studio/connectors.json", import.meta.url), "utf8"));
const ICONS = new URL("../../birds/web/static/connectors/icons/", import.meta.url);

test("an icon is a file of Bird's own directory: never an address, a path or another kind", () => {
  assert.deepEqual(T.cleanIcon({ file: "si-github.svg", kind: "glyph", color: "181717" }), { file: "si-github.svg", kind: "glyph", color: "181717" });
  assert.deepEqual(T.cleanIcon({ file: "logos-aws.svg", kind: "image", color: "FF0000" }), { file: "logos-aws.svg", kind: "image", color: "" }); // no tint on a picture
  assert.deepEqual(T.cleanIcon({ file: "site-x-com.png", kind: "image" }), { file: "site-x-com.png", kind: "image", color: "" });
  for (const bad of [
    { file: "https://cdn.example.com/x.svg", kind: "image" },
    { file: "//cdn.example.com/x.svg", kind: "image" },
    { file: "../../app.js", kind: "image" },
    { file: "si-../x.svg", kind: "glyph" },
    { file: "si-x.svg?u=1", kind: "glyph" },
    { file: "x.svg", kind: "glyph" }, // no source prefix
    { file: "si-x.gif", kind: "image" },
    { file: "si-x.png", kind: "glyph" }, // a mask is an SVG
    { file: "si-x.svg", kind: "script" },
    { file: "si-x.svg" },
    null,
    "si-x.svg",
  ])
    assert.equal(T.cleanIcon(bad), null, JSON.stringify(bad));
  assert.equal(T.cleanIcon({ file: "si-x.svg", kind: "glyph", color: "red" }).color, ""); // a colour is RRGGBB or nothing
  // the chat card keeps the same rule (it cannot import this module at its first turn)
  for (const c of CAT.connectors.filter((x) => x.icon)) {
    const a = T.cleanIcon(c.icon);
    const b = iconOf(c.icon);
    assert.ok(a && b && a.file === b.file && a.kind === b.kind, c.id);
  }
  assert.equal(iconOf({ file: "https://x.example/a.svg", kind: "image" }), null);
  assert.equal(iconOf({ file: "si-x.png", kind: "glyph" }), null);
  assert.equal(candidates({ candidates: [{ name: "X", url: "https://x.example/mcp", icon: { file: "../x.svg", kind: "image" } }] })[0].icon, null);
  assert.deepEqual(candidates({ candidates: [{ name: "X", url: "https://x.example/mcp", icon: { file: "si-x.svg", kind: "glyph", color: "112233" } }] })[0].icon, { file: "si-x.svg", kind: "glyph", color: "112233" });
});

test("the file pattern is the server's (connector_icons.py FILE)", () => {
  const py = readFileSync(new URL("../../birds/web/studio/connector_icons.py", import.meta.url), "utf8");
  const m = /^FILE = re\.compile\(r"(.+)"\)$/m.exec(py);
  assert.ok(m, "FILE in connector_icons.py");
  assert.equal(T.ICON_FILE.source, m[1]);
  const data = readFileSync(new URL("../../birds/web/static/connectors-data.js", import.meta.url), "utf8");
  assert.ok(data.includes(`const ICON_FILE = /${m[1]}/;`), "connectors-data.js ICON_FILE");
});

test("every logo of the catalogue is a file Bird serves, and the address of one stays beside the module", () => {
  for (const c of CAT.connectors.filter((x) => x.icon)) assert.ok(existsSync(new URL(c.icon.file, ICONS)), `${c.id}: ${c.icon.file}`);
  assert.equal(T.iconUrl("si-github.svg", "https://bird.example/static/v/abc123/connector-tile.js"), "https://bird.example/static/v/abc123/connectors/icons/si-github.svg");
});

test("contrast: WCAG luminance and ratio", () => {
  assert.equal(Math.round(T.contrast("#000000", "#FFFFFF")), 21);
  assert.equal(T.contrast("#777777", "#777777"), 1);
  assert.ok(Math.abs(T.contrast("#767676", "#FFFFFF") - 4.54) < 0.01);
});

test("a glyph's colour stands out of its tinted tile at 3:1 at least, in the light and the dark theme", () => {
  const colours = new Set(CAT.connectors.filter((c) => c.icon?.color).map((c) => c.icon.color));
  assert.ok(colours.size >= 40, String(colours.size));
  let tinted = 0;
  for (const hex of [...colours, ...T.PALETTE, "FFD21E", "6AFDEF", "FFFF00", "00FF00", "0000FF"]) {
    const t = T.tileColors(hex);
    if (!t) continue;
    tinted++;
    for (const side of ["light", "dark"]) {
      assert.match(t[side].fg, /^#[0-9A-F]{6}$/);
      assert.ok(T.contrast(t[side].fg, t[side].bg) >= T.MIN_CONTRAST, `${hex} ${side}: ${T.contrast(t[side].fg, t[side].bg).toFixed(2)}`);
    }
    // the tile itself stays close to the page: a tint, never a block of colour
    assert.ok(T.contrast(t.light.bg, "#FFFFFF") < 1.35, `${hex} light tile`);
    assert.ok(T.contrast(t.dark.bg, "#141418") < 1.6, `${hex} dark tile`);
  }
  assert.ok(tinted >= 40);
  // black, white and greys are drawn in the theme's own ink (a black logo would vanish on the dark theme)
  for (const neutral of ["000000", "181717", "0B0D0E", "FFFFFF", "777777", "262627"]) assert.equal(T.tileColors(neutral), null, neutral);
  for (const bad of ["", "red", "#fff", null, "12345G"]) assert.equal(T.tileColors(bad), null, String(bad));
});

test("a monogram: the catalogue's letters, a tint of its own that is the same every time", () => {
  assert.equal(T.lettersOf({ monogram: "Ab", name: "Abstract" }), "Ab");
  assert.equal(T.lettersOf({ monogram: "TOO-LONG", name: "Évaluation 360" }), "Év");
  assert.equal(T.lettersOf({}), "M");
  assert.equal(T.monogramColor("Abstract API"), T.monogramColor("Abstract API"));
  assert.ok(T.PALETTE.includes(T.monogramColor("Abstract API")));
  const spread = new Set(CAT.connectors.filter((c) => !c.icon).map((c) => T.monogramColor(c.publisher)));
  assert.ok(spread.size >= 8, String(spread.size)); // the tints vary along the grid
  for (const hex of T.PALETTE) assert.ok(T.tileColors(hex), hex); // every tint of the palette is a real colour
});
