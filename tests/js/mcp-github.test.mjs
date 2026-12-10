// GitHub's MCP server in the chat's step card (docs/CODE_PROJECTS.md § MCP): the view the harness built
// (birds/harness/mcp_github.py) checked again in the browser: rows with links to github.com only, the kind of list
// named, and the strings in French and English.
// Run: node --test tests/js/mcp-github.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import { CHIP_STRINGS } from "../../birds/web/static/studio-chip-i18n.js";

globalThis.document ??= { documentElement: { lang: "fr" }, addEventListener() {}, createElement: () => ({ style: {}, setAttribute() {}, append() {} }) };
globalThis.localStorage ??= { getItem: () => null, setItem() {} };
const M = await import("../../birds/web/static/mcp-step.js");

test("a GitHub view keeps its rows and only github.com links", () => {
  const v = M.cleanView({
    kind: "github",
    what: "issues",
    more: 2,
    rows: [
      { title: "Bug du score", sub: "octo", url: "https://github.com/o/r/issues/3", state: "open", n: 3 },
      { title: "Lien piégé", url: "https://evil.example/x", state: "closed", n: 4 },
      { title: "javascript", url: "javascript:alert(1)" },
      { title: "", url: "https://github.com/o/r" },
      "pas un objet",
    ],
  });
  assert.equal(v.kind, "github");
  assert.equal(v.what, "issues");
  assert.equal(v.more, 2);
  assert.deepEqual(v.rows.map((r) => r.url), ["https://github.com/o/r/issues/3", "", ""]);
  assert.equal(v.rows[0].n, 3);
});

test("an unknown kind of list reads as repositories, an empty one is no view", () => {
  assert.equal(M.cleanView({ kind: "github", what: "<img>", rows: [{ title: "a/b" }] }).what, "repos");
  assert.equal(M.cleanView({ kind: "github", what: "repos", rows: [] }), null);
});

test("the GitHub strings exist in French and English", () => {
  for (const k of ["repos", "issues", "pulls", "file", "commits", "private", "source"]) {
    assert.ok(CHIP_STRINGS.fr[`studio.mcp.gh.${k}`], k);
    assert.ok(CHIP_STRINGS.en[`studio.mcp.gh.${k}`], k);
  }
  assert.ok(CHIP_STRINGS.en["studio.mcp.card.todo"]);
});
