// A deliverable's name the model wrote as a link to nowhere (live 04/12/2026: « [métriques-….xlsx](//) »).
// Run: node --test tests/js/*.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import { renderMarkdown } from "../../birds/web/static/markdown.js";

test("a file name linked to nowhere reads as its label, never « (//) »", () => {
  const html = renderMarkdown("Le tableau est prêt : [métriques-20261204.xlsx](//) avec deux colonnes.");
  assert.match(html, /prêt : métriques-20261204\.xlsx avec/);
  assert.doesNotMatch(html, /\(\/\/\)|<a /);
});

test("any other inert link stays visible as written; http(s) stays a link", () => {
  assert.match(renderMarkdown("[voir](javascript:alert(1))"), /\[voir\]/);
  assert.match(renderMarkdown("[rapport.pdf](https://example.org/r.pdf)"), /<a [^>]*href="https:\/\/example\.org\/r\.pdf"/);
});
