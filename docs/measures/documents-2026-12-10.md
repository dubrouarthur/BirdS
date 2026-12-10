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
