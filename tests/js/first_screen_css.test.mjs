// The first screen's style sheet (first-screen.css, scripts/first_screen_css.mjs): a copy of the app's sheets, rule
// for rule and in their order, so all.css replacing it changes nothing on screen. An edited rule makes this fail:
// write the file again (the script's header says how). Run: node --test tests/js/
import assert from "node:assert/strict";
import fs from "node:fs";
import { test } from "node:test";

import { OUT, allRules, ruleKey, splitCss, writeCss } from "../../scripts/first_screen_css.mjs";

test("the splitter keeps each rule whole, with its conditions, and drops comments", () => {
  const css = `/* a } in a comment */
.a { color: red; }
@media (max-width: 600px) {
  .b::after { content: "}"; }
  @supports (display: grid) { .c { display: grid; } }
}
@keyframes spin { to { transform: rotate(1turn); } }
@font-face { font-family: X; src: url(x.woff2); }`;
  const rules = splitCss(css);
  assert.deepEqual(
    rules.map((r) => [r.kind, r.ctx, r.prelude]),
    [
      ["rule", [], ".a"],
      ["rule", ["@media (max-width: 600px)"], ".b::after"],
      ["rule", ["@media (max-width: 600px)", "@supports (display: grid)"], ".c"],
      ["at", [], "@keyframes spin"],
      ["at", [], "@font-face"],
    ],
  );
  assert.equal(rules[1].text, '.b::after { content: "}"; }');
  // written back, read again: the same rules
  assert.deepEqual(splitCss(writeCss(rules)).map(ruleKey), rules.map(ruleKey));
});

test("the critical sheet folds indentation but preserves strings, escapes and cascade", () => {
  const css = '@media (max-width: 480px) {\n  .card {\n    display: flex;\n    gap: 4px;\n  }\n}\n' +
    '.label::before { content: "a  b"; }\n' +
    '.label::after { content: "first\\\n  second"; }';
  const original = splitCss(css);
  const generated = writeCss(original);
  assert.ok(generated.includes(".card {display:flex;gap:4px}"));
  assert.ok(generated.includes('"a  b"'));
  const vars = ":root { --font: system-ui,\n    sans-serif; }";
  assert.ok(writeCss(splitCss(vars)).includes(vars));
  assert.ok(generated.includes('"first\\\n  second"'));
  assert.deepEqual(splitCss(generated).map(ruleKey), original.map(ruleKey));
});

test("the critical sheet only compacts declaration boundaries", () => {
  const selector = '.row :is([title="a:  b; c"], :focus-visible)::after';
  const content = '"keep:  a; color: red; "';
  const fn = "custom(nested(a; color: red), calc(100% - var(--gap, 2px)))";
  const comment = "/* keep: a;\n  display: grid; */";
  const source = `${selector} { content: ${content}; padding: ${fn}; ${comment} color: red; }`;
  const raw = splitCss(source);
  const css = writeCss(raw);
  assert.ok(css.includes(`${selector} {content:${content};padding:${fn};${comment} color: red}`));
  assert.equal(writeCss(splitCss(css)), css);
  assert.deepEqual(splitCss(css).map(ruleKey), raw.map(ruleKey));
  assert.notEqual(ruleKey(raw[0]), ruleKey(splitCss(source.replace("keep:  a", "keep: a"))[0]));
  const mixed = ".theme { gap: 2px; /* spacing */ --space:  a; color: blue; }";
  assert.ok(writeCss(splitCss(mixed)).includes(mixed));
});

test("first-screen.css is a copy of the sheets: every rule there, in the same order", () => {
  const all = allRules();
  const order = new Map();
  all.forEach((r, i) => {
    const k = ruleKey(r);
    if (!order.has(k)) order.set(k, []);
    order.get(k).push(i);
  });
  const first = splitCss(fs.readFileSync(OUT, "utf8"));
  assert.ok(first.length > 200, "the first screen keeps its own rules");
  let at = -1;
  for (const r of first) {
    const places = order.get(ruleKey(r));
    assert.ok(places, `not in the sheets any more (run scripts/first_screen_css.mjs): ${ruleKey(r).slice(0, 160)}`);
    const next = places.find((i) => i > at);
    assert.ok(next !== undefined, `out of the sheets' order: ${ruleKey(r).slice(0, 160)}`);
    at = next;
  }
  // the first screen blocks on a small part of the sheets (350 kB before the split)
  const size = fs.statSync(OUT).size;
  assert.ok(size < 120_000, `first-screen.css weighs ${size} bytes`);
});
