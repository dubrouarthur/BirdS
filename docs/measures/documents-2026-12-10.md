# Documents canvas — targeted operations — 10/12/2026

Rapports, comptes rendus, notes et lettres du canevas : chaque modification touche les sections demandées et elles
seules, se vérifie, et s'affiche comme une nouvelle version qui nomme ce qu'elle a changé. Trois signalements à
l'origine :

1. « ajoute que le budget évoluera de 100 à 120… » a abîmé la section 1 et raccourci le texte ;
2. une image demandée n'a pas été insérée (le modèle a planifié une recherche) ;
3. « insère une courbe du bitcoin dans ce document » est parti sur une recherche sans rapport, puis un refus.

Branche fusionnée : `worktree-agent-a1faa704d2108bcdf` (89134af, `intents.chart_insertion`).

## Measures (before → after)

Same fixed sets before (4b90279, the tree before this work) and after.

| Set | Before | After |
|---|---|---|
| `scripts/bench_documents.py` (rules, new: bugs 17, ops 21, guard 5, adapter 3) | **12/46** (bugs 2/17, ops 7/21, guard 1/5, adapter 2/3) | **46/46** |
| `scripts/canvas_eval.py` doc cases, real model (Bird S 4B), 12 new cases | **5/12** | **11/12** (the 12th: see « Limits ») |
| `scripts/bench_canvas_followups.py` / `bench_doc_followups.py` | 32/32 | 32/32 |
| `scripts/trigger_bench.py` | 33150/33150 | 33150/33150 |
| `tests/e2e/documents_ops.spec.js`, real model, desktop + 360 px, light + dark | — | 11 checks each |

Live doc cases (`canvas_eval.py --only doc_*`), before → after:

| Case | Ask | Before | After |
|---|---|---|---|
| doc_budget | ajoute que le budget évoluera de 100 000 à 120 000 euros en 2027 | ok | ok (fact in Budget, other sections byte-identical) |
| doc_fact | un fait ajouté à une section | ok | ok |
| doc_cell | une cellule du tableau (« Toiture » = 15 000) | ok | ok (`@cell b4 Toiture = 15 000`) |
| doc_section | une section ajoutée après une autre | ok | ok |
| doc_shorten | raccourcis la section contexte | no version | ok (71 → 59 words) |
| doc_rewrite | réécris une section | ok | ok |
| doc_delete | supprime la section objectifs | Objectifs rewritten, not deleted | ok (direct, no model call) |
| doc_move | déplace le calendrier après le budget | no version | ok (direct) |
| doc_image | insère l'image jointe | no version (Commons search) | ok (the user's own picture) |
| doc_bitcoin | insère une courbe du bitcoin dans ce document | « Bitcoin » section with no chart | plain « Je n'ai pas pu obtenir les données… », no version |
| doc_chart_said | un graphique de chiffres tapés dans la demande | chart in the chat, not the document | ok (figures as typed, « Source : vos chiffres ») |
| doc_en | add that the budget will grow… (EN) | no version / web search | ok |

The first live after-run gave 4/12 (before the fixes listed below); every fix was re-measured on the failing case,
then the 12 cases were run again together: 11/12.

## Practice by practice: what existed, what changed, measured by

1. **Block model with an outline and ids.** Existed: blocks with ids (`b1`…) in `dsl`, the whole text shown to the
   model. Changed: `docops.outline_for` shows the whole text when short, else one line per section plus the FULL
   text of the sections the request is about (`relevant`: named refs, then shared words, title weighted), and
   `@read bN` to read another one first. Measured: bench `ops/json_read`, `test_read_first_then_act`.
2. **Targeted operations, untouched blocks byte-identical.** Existed: `@replace`, `@after`, `@delete`, `@move`,
   `@title` in `patch.py`. Changed: `@append bN` (adds to the end of a section without rewriting it), `@cell bN
   <row label> = <value>` (or row/column numbers), `@figure after|in bN <source>` (a chart, table or picture the
   conversation holds), `@read`; a JSON form of the same catalogue (`docops.OPERATIONS`, `from_json`). Byte
   identity is tested per operation (`test_documents_ops.py`). Deleting and moving a section named by its title are
   direct operations, no model call (`docops.title_ops`). Shortening only when asked: a shorten request gets its own
   prompt with a word budget (`turn.length_hint`). Measured: bench `ops` 7/21 → 21/21; live doc_shorten,
   doc_delete, doc_move.
3. **Inspect → act → verify.** Existed: `selfcheck.judge_edit` re-reads the change. Changed: `docops.guard` rolls
   back, section by section, what the request did not ask: a section deleted, shrunk below 80 % of its words, or
   rewritten to under 60 % of its words on a request that only adds; and (new on 10/12) new sections made for a
   single fact (« ajoute que… ») when the section it belongs to exists. Each rollback comes with an error written
   for the model (« Section b1 « Contexte » lost 52 of its 71 words although the request does not ask to shorten:
   it was restored as it was. To add …, write « @append b1 »… ») and the turn is retried once with it. The diff
   summary (« Changes: b4 “Budget” changed (+9 / −0 words, 18 → 27). Identical byte for byte: 4 block(s). ») goes to
   the judge. Measured: bench `guard` 1/5 → 5/5 (the reported budget bug is `guard/budget_bug`),
   `test_a_damaging_answer_is_rolled_back_and_asked_again_with_the_reason`.
4. **Nothing invented.** Changed: a chart of public data (« courbe du bitcoin », « évolution du chômage ») is a
   direct `data_chart` operation: the harness calls the data tool (`get_quote`, statistics) and places ITS series;
   if the tool fails, the document stays as it is and Bird says so. A chart of figures typed in the request is drawn
   as typed (`own_chart_plan`). A picture attached by the user is inserted as is (`inserts.picture_part`), placed by
   section title (« après le contexte »). `@figure` with a source the conversation does not hold is refused with
   « Never draw figures from memory: ask the user… ». Measured: bench `bugs` 2/17 → 17/17; live doc_image,
   doc_chart_said, doc_bitcoin.
5. **Versions, undo, compare, continuity.** Existed: a version per turn, the history menu (« v4 Image insérée »,
   Bird / you), restore, « Annuler », chips. Changed: every document version carries the server's list of changed
   sections (`docops.diff(...).ui()`, model edits and direct ones alike) and the panel shows it as a strip above
   the pages (`canvas.js docChangeStrip`, sticky): one chip per section, « +12 » / « −3 » words, « ajoutée »,
   « retirée », « déplacée »; a click brings the section into view and flashes it. A change made by hand is diffed
   in the browser (`canvas-docdiff.js`, the same reading, key order ignored). Measured: `tests/js/canvas-docdiff`,
   `test_a_direct_version_carries_the_servers_change_list`, e2e spec.
6. **Styles and export.** Existed and verified: the .docx export (`docx_out`) reads back in python-docx with Title
   and Heading 1 styles, numbered headings (« 1. Contexte »), a table of contents (TOC Heading / TOC 1), page
   breaks, a header with the title and a footer with a PAGE field, the table, the chart and the picture as inline
   pictures and numbered captions (SEQ field, « Figure 1 » once computed); LibreOffice 7 converts it to a 4-page
   PDF with every element in place (checked on the bench document with an inserted chart and picture). The PDF
   of the panel is the browser's print of the preview (the same pages). Not changed in this pass.
7. **Errors written for the model.** Every refusal says what was wrong and what to write instead: « no block 'b9';
   the blocks are b1, b2… », « cell: block b4 has no table cell (5, 1): its table has 4 rows and 2 columns, row 0
   is the header », « no row « Toitures » in b4: the rows are Isolation des combles, Fenêtres, Toiture ».
   Measured: `test_documents_ops.py` (errors), bench `ops/cell_wrong_row`.

**Backward compatibility.** A `make_document` call (the whole document rewritten) still works: `merge_tool_doc`
turns it into operations through `docops.ops_from_tool_doc` (sections matched by title, replaced only if changed,
new ones inserted after their neighbour, removed only if the request asks to delete) and then through the guard.
Bench `adapter` 2/3 → 3/3; `test_todays_make_document_calls_are_replayed_as_operations` replays them.

## Prompt changes (measured above)

- `turn.DOC_PATCH` (fr/en): the operations catalogue for documents (`@append`, `@after`, `@replace` with the
  COMPLETE section, `@cell <repère> <libellé de la ligne> = <valeur>`, `@figure`, `@delete`, `@move`, `@read`,
  « n'invente aucun chiffre »). Live: doc_cell went from « @cell b4 2 = 15 000 » (wrong row) to the row label.
- Shorten prompt with a word budget (`length_hint`): live doc_shorten from « copied back » to 71 → 59 words.

## Fixes found by the live runs (10/12)

- « add that the budget… » (EN) read as another object (« the budget ») → `_ADD_FACT` checked first.
- « 120,000 » blanked by the figures check → numbers with a thousands comma read whole.
- « insère l'image jointe dans le document après le contexte » placed at the end → the place word nearest the end
  names the section.
- A typed-figures chart titled « Consommation dans le document » → where it goes is not its title.
- The strip showed a section « changed » with no word changed (the server wrote a chart's keys in another order)
  → key order ignored, and the server's own list sent with every version.
- One fact answered by two new sections → the guard rule in practice 3.

## Limits

- doc_bitcoin: the finance data host does not resolve in the measuring sandbox; the harness answers plainly and
  makes no version (before: a « Bitcoin » section with no chart). With the host reachable, the rules bench covers
  the routing (bugs family) and `test_the_bitcoin_chart_is_fetched_and_placed_by_the_harness` the placement.
- A picture inserted from the conversation has no caption text until the user gives one (the « Ajouter une
  légende » chip): nothing is invented.

## Payload

`canvas-docdiff.js` 2.9 kB, the strip in `canvas.js` and `canvas.css` +5 kB, strings +0.9 kB: +8.8 kB, measured
4389648 bytes, ceiling 4390000 (`tests/test_web.py::test_static_payload_budget`).

The phone run found the chip's scroll cut short (`scrollIntoView` on the sheet): the pages now scroll themselves
to the section, under the sticky strip (checked: the section lands 118 px from the top at 360 px).

## Screenshots (looked at)

`tests/e2e/documents_ops.spec.js` with the real model, desktop 1280 and phone 360, light and dark:
`doc-edit-diff-*` (the fact added, the strip « v2 Budget et calendrier +12 »), `doc-chart-*` (chart from typed
figures, « Figure 1 – … · source : vos chiffres »), `doc-image-*` (the user's picture after « Contexte et
enjeux »), `doc-history-*` (v1 Création, v2 the edit, v3 Graphique inséré, v4 Image insérée).

## Review of the screenshots (10/12, second pass)

- « point : » before every bullet (the model's label): `docops._tidy` takes a placeholder label (point, élément,
  item, puce, ligne, entrée…) away when every item of a list carries it.
- « 120 000 euros » written in « Statut » as well as « Montant prévu »: a cell given by its row label goes to the
  figures column (`_value_column`); in a table of 3 columns or more with no column named, the edit is refused with
  « @cell bN <ligne> | <colonne> = v » and its columns listed; a value copied into another column of the same row is
  put back (`_tidy`). The prompt's `@cell` line now names the column.
- « Vérifications faites 0/1 » on the harness's own sentence after an edit: the figures check skips it
  (`run.harness_answer`); the user's figures were already evidence.
- The section flash: a 3 px bar in the accent at the page's edge and an underline of the heading (no fill, nothing
  over the title); reduced motion: no animation.
- Tables at 360 px: a table written inside a text, and a table of 3 columns or more, read as one card per row
  (« column  value » lines, an empty cell left out); a figure never breaks (« 60 000 euros »).
- « Document prêt · Ouvrir » over the open document: never offered once it is shown; on a phone with the document
  open the toast sits on the bottom safe area.

Checked: `documents_ops.spec.js` with the real model (desktop light, phone dark: all checks), the replayed fixed
document (`doc-tables-*`, `doc-table3-*`, 4 combinations), unit tests for each guard rule.

## Step 2 — the rich editor (ProseMirror, vendored)

« Modifier la section » (the pencil in a section's tools) opens the section in place, in its page, with Bird's own
toolbar: undo / redo, paragraph style (text, sub-heading, minor heading, callout), bold, italic, underline, code,
link (http(s) and mailto only), bulleted and numbered lists (Tab: a sub-item), insert a table; in a table: add a row
(the caret in it) or a column, delete a row, a column or the table, merge cells (texts kept apart) and split;
« Demander à Bird sur la sélection »; « Terminé » (Échap, a click outside). A paste from Word or a web page is
read by the schema: bullets, bold, italic, underline and links kept, styles and Word's markup dropped (inline styles
are never applied: the CSP's `style-src 'self'`; they are read as data).

- The schema is the document's own block tree (`canvas-pmdoc.js`): untouched paragraphs, lists, tables and parts
  come back byte-identical, the very part objects (`tests/js/canvas-pmdoc.test.mjs`); a picture or a chart is one
  atom, shown as drawn, moved or deleted, never rewritten.
- Marks are the Markdown the document stores: `canvas-marks.js` and its Python twin `birds/canvas/marks.py`, one
  fixture for both (`tests/fixtures/canvas_marks.json`). The page draws italic, underline and links; the .docx too
  (real hyperlinks, `w:i`, `w:u`), merged cells (`gridSpan` / `vMerge`) and a picture's width.
- Autosave: each pause (1.2 s) is a version, one per section and 30 s of typing; the page is not redrawn under
  the caret. A version from Bird while a section is open: the typing is saved first, Bird's on top.
- The selection asked about goes with the next message (`quote`, with the section as `target`); the server keeps it
  only if the section holds those words (`canvas_web.quote_in`) and the prompt names it.
- Library: ProseMirror (model, state, view, transform, keymap, history, commands, schema-list, tables, gapcursor,
  dropcursor), pinned versions listed in `birds/web/static/vendor/prosemirror/LICENSE` with their MIT texts; one
  minified ES module, 260 kB (81 kB gzip), fetched at the first « Modifier », never with the chat. Its own budget in
  `test_static_payload_budget` (270000); the rest of the static payload measured 4449228 (ceiling 4450000), 4454620 after the review polish (ceiling 4455000).

Checked: `tests/e2e/documents_editor.spec.js` (desktop 1280 and phone 360, light and dark, all checks: bold, a row
added and typed in, two cells merged, Ctrl+Z / Ctrl+Y, a Word paste, the autosave, the selection sent with the
next message, the page redrawn with only « Budget » changed, the 360 px cards); `canvas_doc_footnote_edit.spec.js`
and `documents_ops.spec.js` unchanged and passing. Screenshots: `doc-editor-table-*`, `doc-editor-ask-*`,
`doc-editor-done-*`, `doc-table-cards-phone-*`.

### Review polish (10/12, third pass)

- The section « ⋯ » on a touch screen is a quiet 40 px icon at the end of the heading's line (it was a white square
  above each heading); on a desktop it still shows on hover or focus only.
- The editor's table commands sit in one « Tableau » menu (`role="menu"`, arrows, Échap); with a narrower style menu
  and « Terminé » as a label alone on a narrow page, the toolbar fits one row at a 520 px panel (463 × 42 px,
  « Terminé » at its end; it took two rows, 463 × 74 px, before).
- At 360 px the table being edited scrolls inside itself (figures on one line), the page no longer shifts sideways:
  the page and its editor may shrink below their content (`min-inline-size: 0`).

Checked: `documents_editor.spec.js` in the four combinations, with a 520 px check of the toolbar; screenshots
`v4/doc-editor-bar-520-*`, `v4/doc-editor-table-phone-*`, `v4/doc-table-cards-phone-*`. Full pytest 10236 passed
(the two known flaky tests pass alone), node 864/864, ruff clean.

## Step 3 — a Word file opened in Bird, saved back into itself

`birds/canvas/docx_round.py`, `POST /api/canvas/import`, `/api/canvas/export` with `original`, « Modifier dans
Bird » under a .docx sent (`turns.js`), `openDocx` / `originalOf` (`canvas.js`).

- **Reading.** The paragraphs styled Title / Titre and Subtitle / Sous-titre give the title and subtitle. The highest
  heading level present opens the sections (style names in English or French, the `basedOn` chain, or `outlineLvl`);
  the next levels are subheadings. Text paragraphs in a row form one text part; lists are bulleted or numbered
  according to the numbering's `numFmt` (two levels). Tables keep their merged cells (`gridSpan`, `vMerge`). Pictures
  are re-encoded (`office_media.prepare`) with their caption (the « Figure 1 : » prefix is the page's own). Bold,
  italic, underline and links become the document's marks. Anything the editor cannot hold (a table over 20 columns
  or 200 rows, an EMF picture, a paragraph over 4,000 characters) shows as a note and stays in the file untouched.
  Text before the first heading becomes a section with no heading. Sources: `source` {name, SHA-256, where each
  section's heading sits}.
- **Writing back.** Sections are matched by id. Within a section, paragraphs, items, tables and pictures are matched
  by content (`difflib`), so a section rewritten by the model, which comes back without any trace of the file, still
  leaves its unchanged paragraphs alone.
  - Equal: not touched, same XML.
  - Changed: edited in place, run by run. Only the words that differ are rewritten. A replacement takes the format
    of the words it replaces: « 100 000 euros » in red italic → « 120 000 euros » in red italic.
  - New: made from a paragraph of the same kind in the file (style, indentation, numbering), a row cloned from the
    same table, a heading from a heading.
  - Gone: removed. A section moved takes its content along.
  - Package: every part of the package Bird did not change is copied byte for byte: header, footer, styles,
    numbering, settings, pictures. Then the file is read again and compared with the document (`verified`).
- **Limits measured, honestly.**
  - Footnotes, comments and tracked changes stay in the file but are not shown in the editor. A paragraph edited
    across a footnote call keeps the call.
  - Changing a list's kind (bullets ↔ numbers) makes new items from the other kind's paragraphs only if the file
    has one.
  - A new numbered list continues the numbering of the list it was cloned from.
  - Content controls and a Word table of contents are kept but not shown.
  - The original lives in this browser (memory, then IndexedDB `docx-src/<sha>`); without it, the export makes a new
    file and says so.

Numbers:

| Check | Result |
|---|---|
| No change | the very same bytes as the original |
| One figure changed (`test_a_changed_figure…`) | 1 body element of 19 rewritten, `word/document.xml` the only part changed |
| Live, desktop light: « 240 » → « 260 » by hand in the editor, then Bird (the real model) « ajoute à la liste à puces : Former les agents… » | 18 of 19 body elements byte-identical (C14N), 1 element added, `word/document.xml` the only part changed; the model's turn took 79 s, the machine waking up first |
| LibreOffice 7 (`soffice --convert-to txt/pdf`) | opens every patched file; a file saved by LibreOffice (docx → odt → docx) is read and patched too |
| Tests | `tests/test_docx_round.py` 19 passed (reading, notes for what is too large, no change, run format, lists, tables, sections removed / added / moved, a model rewrite, merged cells and a new column, a picture added, title and headings, LibreOffice ×2, the endpoints, refusals, same origin) |
| `tests/e2e/documents_docx.spec.js` | 4/4 (desktop light and phone dark with the real model; desktop dark and phone light with the model's turn replayed) |

Also fixed on the way: the numbers of a document's numbered list were drawn at a slide badge's size (1.4cqi: a dot
on the page); they are now at the text's size (checked in the spec: ratio 1.00). A Word file's page shows no date
the file does not carry.

Payload: +5.9 kB (measured 4460493, ceiling 4461000).

Screenshots (looked at): `v5/docx-card-*`, `v5/docx-opened-*`, `v5/docx-bird-edit-desktop-light.png`,
`v5/docx-bird-edit-phone-dark.png`, and the patched file rendered by LibreOffice `v5/docx-roundtrip-libreoffice-1.png`
(header, red italic figure, link, indented paragraph, the new bullet in the same list, the styled table, the
picture and its caption, footer).

## Step 3 review fixes: next steps, the change line, the edit turn's cost

**Chips left as two grey pills.** The answer of a document edit ended with `final {pending: ["suggestions"]}`. The
chip row stayed a ghost row until the model's next-steps call (birds/harness/nextsteps.py, up to 6 s, after the
answer) came back. The screenshot was taken 0.8 s after the answer, so it caught the ghost. Fixes:
- The document's own next steps (`canvas_web.ref` → `templates.next_steps`) are now sent with the answer as the
  harness's `suggestions`. When they fill the row (three), the model's call is not made.
- The client draws a ghost row only while fewer than two next steps are known.
- A Word file gets next steps that suit it: « Corriger l'orthographe », « Tableau de synthèse » when it has no
  table, « Plus concis », « Développer « <its first section> » ». The « rapport » template's sections
  (« Ajouter « Synthèse » ») are never offered on someone else's file.

**« 5 → 6 points ».** The change line counted every list of the section's neighbours. It now counts the list that
was edited: « Section 2 « Objectifs » complétée : 1 point ajouté (3 → 4) ». A bullet written with
`@append b2` now joins the section's last list instead of making a second list of one under it.

**91 s for one bullet.** The server log of that turn shows the router falling back twice with `waking`, then one
generation of 78.9 s (`busy_seconds` 5.4). The time went to the endpoint starting up, not to the turn. Warm, the
same turn took 5.7 s wall (router 1.0 s before it). Measured with a scripted model
(`tests/test_docx_edit_turn.py`, every call recorded):

| Calls on « ajoute un point aux objectifs : … » | Before | After |
|---|---|---|
| Router (short structured call) | 1 | 1 |
| Reasoning-level decider (short) | 1 | 1 |
| The edit (`@append b2`, the bullet only; never a section rewrite) | 1 | 1 |
| Edit check (`selfcheck.judge_edit`) | 1 | 0: the words added are the user's own, checked word for word by the harness (`docops.dictated_append`: one section, nothing lost, at most 40 words, at least 80 % of them in the request) |
| Next steps (after the answer) | 1 | 0: the document's three next steps fill the row |
| **Model calls** | **5** | **3** |

Not re-measured live: the model endpoint is paused today (« The endpoint is paused »). The live spec
(`documents_docx.spec.js`) now also checks for 2-3 real chips under Bird's edit and no ghost row. It is to be run
again once the endpoint is back.

Checks: `tests/test_docx_edit_turn.py` 5 passed (new), `tests/js/chips-waiting.test.mjs` 2 passed (new),
`scripts/bench_documents.py` whole (the `fact` check now accepts a bullet joined to the section's last list, the
old items first and unchanged), full pytest 10257 passed (two order-dependent tests, `test_errors_waits` and
`test_web_images`, pass alone), node 866/866, trigger bench 33150/33150, ruff clean.
