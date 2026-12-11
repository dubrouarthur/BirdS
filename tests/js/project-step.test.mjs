// The card of one of Bird's OWN code-project tools (owner, 11/12/2026: a failed `project_edit` read « serveur MCP »,
// « avec votre accord », « Service externe… » and « L'outil a répondu par une erreur », with its edits as raw JSON).
// What is checked here, on the step exactly as the server streams it (backends._step_event): no server wording,
// the consent badge only when the person was asked, the reason of the failure, the edits as a red / green diff.
// Run: node --test tests/js/project-step.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import { CHIP_STRINGS } from "../../birds/web/static/studio-chip-i18n.js";

// a small DOM: what core.js h() and icon() need, and the text a person reads back
const node = (tag) => ({
  nodeType: 1, tag, className: "", attrs: {}, children: [], style: {},
  set textContent(v) { this.children = [{ nodeType: 3, text: String(v) }]; },
  set innerHTML(v) { this.children = [{ nodeType: 1, tag: "svg", className: "icon", attrs: {}, children: [] }]; },
  get firstChild() { return this.children[0]; },
  setAttribute(k, v) { this.attrs[k] = String(v); },
  addEventListener() {},
  append(...c) { this.children.push(...c); },
}); // prettier-ignore
globalThis.document ??= { documentElement: { lang: "fr" }, addEventListener() {}, createElement: node, createTextNode: (text) => ({ nodeType: 3, text }) };
globalThis.localStorage ??= { getItem: () => null, setItem() {} };
const { STRINGS } = await import("../../birds/web/static/i18n.js");
const { state } = await import("../../birds/web/static/core.js");
const M = await import("../../birds/web/static/mcp-step.js");
for (const lang of ["fr", "en"]) Object.assign(STRINGS[lang], CHIP_STRINGS[lang]);

const text = (el) => (el.nodeType === 3 ? el.text : el.children.map(text).join(""));
const plain = (el) => text(el).replace(/[  ]/g, " ");
const all = (el, cls, out = []) => {
  if (el.nodeType !== 1) return out;
  if (String(el.className).split(" ").includes(cls)) out.push(el);
  for (const c of el.children) all(c, cls, out);
  return out;
};

const EDITS = [{ old: " for (let i = -2; i < 14; i++) {", new: " for (let i = 0; i < 6; i++) {" }];
// the step of the owner's screenshot, as backends._step_event sends it once the reason travels
const failedEdit = (failed = { code: "edit_not_found" }, summary = "Le texte à remplacer n'a pas été trouvé dans index.html.") => ({
  index: 7, tool: "project_edit", status: "error", summary, preview: "",
  arguments: { path: "index.html", edits: EDITS, message: "Corriger la boucle de positionnement des voitures" },
  info: { studio: { server: "Projet · Un mini jeu 3D style GTA où on", tool: "project_edit", title: "Modifier (commit)", project: true, label: "Modification", read_only: false, failed } },
});

test("a project tool is Bird's own: its step is a project step, an MCP tool's is not", () => {
  assert.equal(M.isProjectStep(failedEdit()), true);
  assert.equal(M.isProjectStep({ info: { studio: { server: "Carnet", tool: "search" } } }), false);
  assert.equal(M.isProjectStep({ info: { studio: { project: true } } }), false); // no server label: not an extra tool's step
  assert.equal(M.isProjectStep({ tool: "web_search" }), false);
});

test("the failed edit of the report: no server wording, no consent badge, the real reason, the edit as a diff", () => {
  for (const lang of ["fr", "en"]) {
    state.prefs.lang = lang;
    const step = failedEdit({ code: "edit_not_found" }, lang === "fr" ? "Le texte à remplacer n'a pas été trouvé dans index.html." : "The text to replace was not found in index.html.");
    const card = M.mcpCard(step);
    const said = plain(card);
    for (const k of ["studio.mcp.card.kind", "studio.mcp.card.perm.write", "studio.mcp.card.note", "studio.mcp.card.failed", "studio.mcp.card.tool"])
      assert.ok(!said.includes(CHIP_STRINGS[lang][k].replace(/[  ]/g, " ")), `${lang}: « ${CHIP_STRINGS[lang][k]} » on Bird's own tool`);
    assert.ok(!/MCP|rien d'autre n'a été fait|nothing else was done|Service externe|External service/.test(said), said);
    assert.equal(all(card, "mcp-perm").length, 0); // nobody was asked: no « avec votre accord »
    assert.ok(said.includes(step.summary.replace(/[  ]/g, " ")), said);
    assert.ok(said.includes(lang === "fr" ? "Le fichier est resté tel quel." : "The file was left as it was."));
    assert.ok(said.includes("index.html") && said.includes("Corriger la boucle de positionnement des voitures"));
    // old → new as two lines, each with its sign and its class (never the raw JSON)
    const lines = all(card, "mcp-diff-line");
    assert.deepEqual(lines.map((l) => l.className.split(" ")[1]), ["mcp-diff-del", "mcp-diff-add"]);
    assert.ok(text(lines[0]).includes("−  for (let i = -2; i < 14; i++) {") && text(lines[1]).includes("+  for (let i = 0; i < 6; i++) {"));
    assert.ok(text(lines[0]).startsWith(lang === "fr" ? "Retiré" : "Removed") && text(lines[1]).startsWith(lang === "fr" ? "Ajouté" : "Added"));
    assert.ok(!said.includes('"old"') && !said.includes("[{"), said);
    assert.equal(card.attrs["data-project-tool"], "project_edit");
  }
  state.prefs.lang = "fr";
});

test("« avec votre accord » only when the person was really asked before the call", () => {
  const step = failedEdit();
  step.info.studio.asked = true;
  const badge = all(M.mcpCard(step), "mcp-perm");
  assert.equal(badge.length, 1);
  assert.equal(plain(badge[0]), "avec votre accord");
});

test("the reason: the server's sentence when it carries a code, a plain one for a step stored before", () => {
  assert.equal(M.projectWhy(failedEdit()), "Le texte à remplacer n'a pas été trouvé dans index.html.");
  // an older stored step: the sentence written for a remote server is never repeated
  const old = failedEdit({ code: "tool_error", detail: "" }, "L'outil a répondu par une erreur : rien d'autre n'a été fait.");
  assert.equal(M.projectWhy(old).replace(/[  ]/g, " "), "La modification n'a pas été appliquée.");
  assert.ok(!plain(M.mcpCard(old)).includes("rien d'autre"));
  const read = { ...old, tool: "project_read", info: { studio: { ...old.info.studio, tool: "project_read" } } };
  assert.equal(M.projectWhy(read), "L'action n'a pas abouti dans le projet.");
  // the lines the harness named for an ambiguous replacement
  const many = failedEdit({ code: "edit_many", n: 3, lines: [12, 40, 77] }, "Le texte à remplacer apparaît 3 fois dans index.html : Bird ne sait pas lequel changer.");
  assert.equal(M.failedLines(many), "12, 40, 77");
  assert.ok(plain(M.mcpCard(many)).includes("Lignes concernées : 12, 40, 77."));
  assert.equal(M.failedLines(failedEdit({ code: "edit_many", n: 11, lines: [1, 2, 3, 4, 5, 6, 7, 8] })), "1, 2, 3, 4, 5, 6, 7, 8, …");
  assert.equal(M.failedLines(failedEdit({ code: "edit_many", lines: ["x", -1, 2.5] })), "");
});

test("the edits as diff rows: both shapes, long sides cut with their count, at most six replacements", () => {
  assert.deepEqual(M.editBlocks({ edits: EDITS }), { blocks: [{ rows: [["-", EDITS[0].old], ["+", EDITS[0].new]], all: false }], more: 0 });
  assert.deepEqual(M.editBlocks({ search: "a\nb\n", replace: "" }).blocks[0].rows, [["-", "a"], ["-", "b"]]); // the older shape; a deletion
  const long = Array.from({ length: 15 }, (_, i) => `line ${i}`).join("\r\n");
  const rows = M.editBlocks({ edits: [{ old: long, new: "x", replace_all: true }] }).blocks[0];
  assert.equal(rows.rows.length, 14);
  assert.deepEqual(rows.rows[12], ["…", "3"]);
  assert.equal(rows.all, true);
  const eight = M.editBlocks({ edits: Array.from({ length: 8 }, (_, i) => ({ old: `a${i}`, new: `b${i}` })) });
  assert.equal(eight.blocks.length, 6);
  assert.equal(eight.more, 2);
  for (const bad of [null, {}, { edits: "x" }, { edits: [null, 3, {}] }]) assert.deepEqual(M.editBlocks(bad), { blocks: [], more: 0 });
  assert.equal(M.editsEl({}), null);
  const el = M.editsEl({ edits: [...EDITS, { old: "x".repeat(400), new: "y", replace_all: true }] });
  assert.ok(plain(el).includes("Remplacement 2 sur 2") && plain(el).includes("partout dans le fichier"));
  assert.ok(text(all(el, "mcp-diff-del")[1]).length < 320); // a very long line is cut
});

test("a saved change shows its version's own diff, a file written its line count, a run its command", () => {
  const done = failedEdit();
  Object.assign(done, { status: "done", summary: "" });
  delete done.info.studio.failed;
  done.info.studio.view = { kind: "diff", rows: [["-", "a"], ["+", "b"]], files: [{ path: "index.html", plus: 1, minus: 1 }] };
  const card = M.mcpCard(done);
  assert.equal(all(card, "mcp-edits").length, 0); // not twice: the commit's diff is the truth
  assert.equal(all(card, "mcp-diff").length, 1);
  assert.equal(all(card, "mcp-error").length, 0);
  const write = { index: 1, tool: "project_write", status: "running", arguments: { path: "src/app.js", content: "a\nb\nc\n", message: "Crée app.js" }, info: { studio: { server: "Projet · Jeu", tool: "project_write", project: true } } };
  const said = plain(M.mcpCard(write));
  assert.ok(said.includes("src/app.js") && said.includes("3 lignes") && !said.includes("a\nb"), said);
  const run = { index: 2, tool: "project_run", status: "done", arguments: { command: "node --test" }, info: { studio: { server: "Projet · Jeu", tool: "project_run", project: true, view: { kind: "text", text: "# pass 2" } } } };
  assert.ok(plain(M.mcpCard(run)).includes("node --test") && plain(M.mcpCard(run)).includes("# pass 2"));
});

test("an MCP server's card keeps its own wording", () => {
  const step = { index: 0, tool: "mcp_carnet_search", status: "error", summary: "L'outil a répondu par une erreur : rien d'autre n'a été fait.", arguments: { q: "x" }, info: { studio: { server: "Carnet", tool: "search", read_only: false, failed: { code: "tool_error", detail: "boom" } } } };
  const said = plain(M.mcpCard(step));
  assert.ok(said.includes("serveur MCP") && said.includes("avec votre accord") && said.includes("Service externe") && said.includes("rien d'autre n'a été fait"));
});

test("the project card's words exist in both languages", () => {
  const keys = Object.keys(CHIP_STRINGS.fr).filter((k) => k.startsWith("studio.proj."));
  assert.ok(keys.length >= 20);
  for (const k of keys) assert.ok(CHIP_STRINGS.en[k], k);
  assert.equal(Object.keys(CHIP_STRINGS.en).filter((k) => k.startsWith("studio.proj.")).length, keys.length);
});
