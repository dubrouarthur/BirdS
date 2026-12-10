# Éditeurs du canevas : passage aux standards du domaine (10/12/2026)

Demande : « continue les améliorations du harnais et de l'UI/UX, éditeurs de documents etc… inspire-toi d'Unsloth,
d'Anthropic, d'OpenAI et des plus grands noms du domaine pour avoir quelque chose de plus standard ».

Périmètre : la couche interface et interaction des éditeurs du panneau (document, diapos, tableur, code) et leur lien
avec le chat. Les planificateurs, la liberté du canevas de code, la boucle d'agent et la compaction sont traités
ailleurs. Seules des idées ont été reprises (Claude Artifacts, ChatGPT Canvas, Google Docs, Notion, Word, VS Code,
Unsloth Studio) : aucun code ni aucune ressource tierce.

## Audit : motifs standard et état de Bird

| Motif standard (où on le trouve) | Avant | Action |
|---|---|---|
| En-tête unique titre + versions + actions (Claude, ChatGPT Canvas) | présent | conservé |
| Historique des versions et restauration (Claude, Google Docs) | présent | enrichi : entrée « Voir les modifications » |
| **Voir les modifications** entre deux versions (ChatGPT Canvas « Show changes », Google Docs) | absent (seulement des puces « +5 ») | **ajouté** : vue comparée mot à mot (doc, diapos) et ligne à ligne (code), résumé +/−, « Revenir à la vN » |
| Renommer le document en cliquant sur le titre (Docs, Notion, Word) | absent | **ajouté** : clic ou F2, Entrée valide, Échap annule ; la carte du chat suit ; versionné |
| Plan / navigation par sections (Docs « Plan », Word « Navigation ») | absent | **ajouté** : menu « Plan » (sections numérotées, diapos), défile, met en évidence et place le focus |
| Barre flottante sur sélection pour demander une modification (ChatGPT Canvas, Notion AI) | absent (menu ✦ par bloc seulement) | **ajouté** : « Demander à Bird » + « Copier » ; la demande part avec le bloc et la citation ciblés |
| Raccourcis standard Ctrl/⌘ S, P, K (Docs, Word) | partiels | **ajouté** : Ctrl+S enregistre (version), Ctrl+P imprime/PDF, Ctrl+K lien, Ctrl+Alt+Maj+H modifications ; pour le code, Ctrl+S = « Appliquer » |
| Feuille des raccourcis « ? » (Docs, GitHub, Linear) | absent dans le canevas | **ajouté** : boîte de dialogue accessible, groupée (canevas, texte, tableur, conversation), libellés Mac ⌘⌥⇧ |
| Info-bulles qui affichent le raccourci (VS Code, Figma) | absent | **ajouté** : « Rechercher (Ctrl+F) », « Gras (Ctrl+B) »… + `aria-keyshortcuts` |
| Export Markdown et HTML autonome (Claude, Notion) | .docx/.pptx/PDF seulement | **ajouté** : .md et .html (page autonome, CSP stricte, sans script, clair/sombre, sources et notes) |
| Mode présentation et notes de l'orateur | présent | conservé |
| Nombre de mots, temps de lecture | présent | conservé |
| Réordonner les diapos par glisser | présent | conservé |
| Rechercher / remplacer | présent | conservé |
| Écriture progressive « Bird écrit… » | présent | conservé |

## Ce qui a changé

- `birds/web/static/canvas-compare.js` (nouveau, pur, chargé à la demande) : diff par mots et par lignes (LCS borné,
  repli au-delà de 400 000 cellules), comparaison de documents, de diapos et de fichiers de code.
- `birds/web/static/canvas-export.js` (nouveau, pur, chargé à la demande) : page HTML autonome (CSP
  `default-src 'none'`, images en `data:` seulement, liens http(s)/mailto seulement, tableaux avec `th scope`).
- `birds/web/static/canvas-shortcuts.js` (nouveau, pur) : libellés de touches FR/EN/Mac, commandes du panneau,
  groupes de la feuille « ? », plan du document.
- `canvas.js` : titre renommable, menu Plan, bouton et vue « Modifications », barre de sélection, feuille « ? »,
  raccourcis du panneau, exports .md/.html ; une sélection à la souris n'ouvre plus l'édition du bloc.
- `canvas-editor.js` : Ctrl+K (lien), raccourcis affichés dans les info-bulles.
- `app.js` : la touche « ? » dans le canevas ouvre la feuille du canevas, pas celle du chat.
- `canvas-i18n.js` : 67 chaînes, parité FR/EN vérifiée par test.
- `canvas.css` : styles clair/sombre, requête de conteneur (< 560 px, libellés Plan/Modifications masqués
  visuellement), réglages téléphone, `hover: none` masque les touches dans les menus.

## Mesures

| Contrôle | Résultat |
|---|---|
| e2e `tests/e2e/editors_standard.spec.js` bureau clair FR / bureau sombre EN | 37/37, 37/37 |
| e2e même spec téléphone 360 px clair EN / sombre FR | 23/23, 23/23 |
| Aucune requête vers un tiers, aucune erreur de page, aucun débordement horizontal | vérifié dans les 4 combinaisons |
| Tests JS `node --test tests/js/*.test.mjs` | 908 réussis, 0 échec (17 nouveaux) |
| pytest complet | 10467 réussis ; 2 échecs corrigés ensuite (classes `is-add`/`is-del` déjà prises par studio.css, renommées ; `test_canvas_depth` instable, réussi au nouveau passage) |
| Banc des déclenchements | 33150/33150 (inchangé) |
| `ruff check birds tests scripts` | propre |
| Charge statique | 4 577 775 octets (+63,5 kB ; compare et export chargés seulement à l'usage) |
| e2e existants (documents_editor, canvas-decks, canvas_audit4, canvas_resize, canvas_leftovers, canvas_code) | aucun échec nouveau par rapport à la base |

Échecs déjà présents à la base (HEAD 205298e, rejoués sur une copie servie à part), non causés par ce lot :
`canvas.spec.js` (clic « addrow », outils du tableur derrière ⋯), `canvas_docs.spec.js` (légende de tableau jugée
rognée), `canvas_review_pass2.spec.js` (attente d'un sélecteur dépassée).

## Captures

`docs/screenshots/editors-2026-12-10/` : `before-*` (avant, 1280 clair et 360 sombre pour doc, diapos, tableur, code)
et après : `doc-{open,rename,compare,outline,keys,download,selection,selection-ask}-{desktop,phone}-{light,dark}-{fr,en}`,
`deck-compare-*`, `deck-outline-*`, `code-compare-*`. Toutes regardées.

## Reste à faire

- Comparaison cellule à cellule pour le tableur (la vue Modifications est masquée pour les tableurs).
- Export PDF du tableur ; vignettes des diapos en rail latéral ; zoom du document.
- « Plein écran » unifié entre document et diapos.
- Plan et Modifications sur téléphone : la ligne d'état est masquée sous 640 px ; on y accède par ⋯ → versions.
- Accès clavier à la barre de sélection (aujourd'hui le menu ✦ du bloc est le chemin clavier).
- Corriger les trois échecs e2e préexistants listés plus haut.

## English summary

The side-panel editors now follow the patterns people know from ChatGPT Canvas, Claude, Google Docs and Notion:

- a "Changes" view compares two versions word by word (docs, decks) or line by line (code), with +/− counts and
  "Go back to vN";
- the title is renamed in place (click or F2);
- an Outline menu jumps to sections and slides;
- a floating "Ask Bird" bar appears on a text selection and sends the targeted block and quote;
- standard shortcuts work: Ctrl/⌘ S, P, K and Ctrl+Alt+Shift+H, with a "?" shortcuts sheet and key hints in the
  tooltips;
- Markdown and self-contained HTML exports (strict CSP, no script).

Results:

- e2e: 37/37 on desktop and 23/23 at 360 px, in light and dark, FR and EN, with no third-party request;
- JS tests: 908 pass;
- trigger bench: 33150/33150;
- static payload: +63.5 kB, with the diff and export modules lazy-loaded.

Still to do:

- sheet cell diff;
- sheet PDF;
- a deck thumbnail rail;
- Outline and Changes in the phone status row;
- keyboard access to the selection bar;
- three e2e failures that already exist on the baseline.
