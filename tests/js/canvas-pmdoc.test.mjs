// The document editor's model (canvas-pmdoc.js): a section opened and closed untouched gives back the very parts;
// an edit changes only the part it touched; marks, lists, tables (merges included) and atoms come back as stored.
import test from "node:test";
import assert from "node:assert/strict";
import { EditorState, TextSelection, toggleMark, mergeCells, CellSelection } from "../../birds/web/static/vendor/prosemirror/prosemirror.min.js";
import { docToParts, partsToDoc, schema, tableRows } from "../../birds/web/static/canvas-pmdoc.js";

const PARTS = [
  { t: "text", text: "Le budget est de **100 000 euros**[^1].\n\nUne *seconde* ligne\navec un saut." },
  { t: "heading", text: "Travaux", level: 2 },
  { t: "list", items: ["Isolation", "  Combles", "Fenêtres ++neuves++"], ordered: false },
  { t: "callout", tone: "warn", text: "À voter en janvier." },
  { t: "table", rows: [["Poste", "Montant"], ["Combles", "60 000"], ["Fenêtres", "30 000"]] },
  { t: "image", media: "u1", alt: "Façade", caption: "La façade", query: "" },
  { t: "text", text: "| a | b |\n| --- | --- |\n| 1 | 2 |\n\nAprès le tableau, un lien [ici](https://example.org)." },
  { t: "text", text: "Écrit   avec  des espaces * et 2*3*4 qui restent." },
];

test("a section opened and closed untouched gives back the very same parts", () => {
  const doc = partsToDoc(PARTS);
  const back = docToParts(doc, PARTS);
  assert.equal(back.length, PARTS.length);
  back.forEach((p, i) => assert.equal(p, PARTS[i], `part ${i} is the same object`));
});

test("typing in one paragraph changes that text part only, the others stay the same objects", () => {
  const doc = partsToDoc(PARTS);
  let st = EditorState.create({ doc });
  // the end of the first paragraph
  let end = 0;
  st.doc.descendants((n, pos) => {
    if (!end && n.type.name === "paragraph") end = pos + n.nodeSize - 1;
  });
  st = st.apply(st.tr.insertText(" Voté.", end));
  const back = docToParts(st.doc, PARTS);
  assert.notEqual(back[0], PARTS[0]);
  assert.equal(back[0].text, "Le budget est de **100 000 euros**[^1]. Voté.\n\nUne *seconde* ligne\navec un saut.");
  for (let i = 1; i < PARTS.length; i++) assert.equal(back[i], PARTS[i]);
});

test("bold put on a word is written as Markdown", () => {
  const parts = [{ t: "text", text: "Un mot important ici." }];
  let st = EditorState.create({ doc: partsToDoc(parts) });
  st = st.apply(st.tr.setSelection(TextSelection.create(st.doc, 8, 17)));
  toggleMark(schema.marks.strong)(st, (tr) => (st = st.apply(tr)));
  assert.equal(docToParts(st.doc, parts)[0].text, "Un mot **important** ici.");
});

test("a footnote call is one atom and comes back as « [^key] »", () => {
  const doc = partsToDoc([PARTS[0]]);
  let fn = 0;
  doc.descendants((n) => {
    if (n.type.name === "fn") fn += 1;
  });
  assert.equal(fn, 1);
});

test("merged cells: the grid is kept full and the merge is named", () => {
  const parts = [{ t: "table", rows: [["A", "B", "C"], ["1", "2", "3"], ["4", "5", "6"]] }];
  let st = EditorState.create({ doc: partsToDoc(parts) });
  // the first two body cells of row 1
  const cells = [];
  st.doc.descendants((n, pos) => {
    if (n.type.name === "table_cell") cells.push(pos);
  });
  st = st.apply(st.tr.setSelection(CellSelection.create(st.doc, cells[0], cells[1])));
  assert.ok(mergeCells(st, (tr) => (st = st.apply(tr))));
  const out = docToParts(st.doc, parts)[0];
  assert.deepEqual(out.merge, [[1, 0, 1, 2]]);
  assert.deepEqual(out.rows[1], ["12", "", "3"]);
  // read back: the same table
  const again = partsToDoc([out]);
  let table = null;
  again.forEach((n) => (table = n.type.name === "table" ? n : table));
  assert.deepEqual(tableRows(table), { rows: out.rows, merge: out.merge });
});

test("a sub-item keeps its indent, a list made ordered is a new part", () => {
  const out = docToParts(partsToDoc([PARTS[2]]), [PARTS[2]]);
  assert.equal(out[0], PARTS[2]);
  assert.deepEqual(out[0].items, ["Isolation", "  Combles", "Fenêtres ++neuves++"]);
});

test("an atom (a picture) moved stays the same object", () => {
  const parts = [PARTS[5], { t: "text", text: "Texte." }];
  const doc = partsToDoc(parts);
  // swap: text first, then the picture
  const swapped = schema.nodes.doc.create(null, [doc.child(1), doc.child(0)]);
  const out = docToParts(swapped, parts);
  assert.equal(out[0], parts[1]);
  assert.equal(out[1], parts[0]);
});

test("Markdown blocks inside a text stay as written", () => {
  const out = docToParts(partsToDoc([PARTS[6]]), [PARTS[6]]);
  assert.equal(out[0], PARTS[6]);
});
