# Diagnostic « Tableur » — 12/12/2026

Demande du propriétaire, en production (askbird.io, commit `8edad2c`, branche `claude/hopeful-cray-drzc5i`) :
« crée un tableau des ventes d'une boutique par mois » → « A travaillé 41 s · Tableur », réponse « Le tableur est
prêt : 12 mois, avec ventes et variation, en valeurs d'exemple à remplacer par les tiennes. », fiche « Ventes d'une
boutique par mois · Tableau · Version 1 · 12 lignes, 3 colonnes », colonne **Variation vide**, puces « Ajoute une
ligne Total », « Fais-en un graphique », « Ajoute trois lignes ». Remarque : « le problème c'est surtout que là on a
re la vieille version du tableur sans raison ».

## En bref

1. **Pas de régression de déploiement.** En production, un *nouveau* tableau passe, depuis le 03/12, par la boucle
   d'agent → `make_sheet` → adoption dans le canevas → mini-tableur « Tableau » (`canvas-sheet.js`). C'est le cas de
   toutes les demandes de tableau des journaux (18 `make_sheet` sur 6 déploiements, 0 autre chemin) et de 7 rejeux
   sur 7 (3 commits). La « nouvelle version » que le propriétaire a vue est le **Classeur** (`workbook.js` : grille,
   barre de formule, versions), qui ne s'ouvre que pour un tableau *déjà là* (« Ouvrir dans le tableur » sous un
   tableau de réponse, pièce jointe CSV/XLSX, `edit_workbook`). Bird a donc deux tableurs, et le chemin « nouveau
   tableau » mène toujours à l'ancien. La bibliothèque `birdsheet` (lot DocsNative) n'est pas en production.
2. **Variation vide = le modèle a écrit `""` dans les 12 lignes**, prouvé par la longueur journalisée des arguments
   (277 caractères exactement), et le harnais n'a aucun contrôle « colonne entièrement vide » : il a livré, et la
   réponse a annoncé la colonne. Reproduit 1 fois sur 7 rejeux (code plus ancien `a526757`, colonne « Écart »).
3. **« Valeurs d'exemple » n'existe que dans le texte de la réponse** : 0 fichier .xlsx sur 10 et 0 fiche du canevas
   ne le disent (sous-titre vide).

## 1. La requête du propriétaire dans les journaux de production (Vercel)

- Requête `5lbls-1797033697795-8f3172375867`, déploiement `dpl_EJFrXdgUPKnxdWJeojeHjzvcUtPj` (= `8edad2c`, mis en
  ligne 11/12 23:55 UTC), 12/12 00:01:38 → 00:02:22 UTC.
- Aucun événement de routeur ni de planificateur (agent-first), aucun événement `nextsteps` : les trois puces sont
  celles du harnais (`turn.sheet_chips`), pas du modèle.
- Premier appel au modèle 00:01:59 (premier jeton 14,7 s), puis `tool_call make_sheet` à 00:02:04, `repairs []`,
  `flags []`, `error null`. Fin : `stop answer`, `files [".xlsx"]`, `tool_calls 1`, `generations 3`, 15 120 / 304
  jetons, `wall 38,3 s` (les « 41 s » de l'interface), modèle `bird-35b-fast`.
- Les arguments sont journalisés en longueurs (`guard.Audit.log` → `meta_only`, chaînes : `len`, autres :
  `json.dumps(ensure_ascii=False)`) : `{"title": 30, "columns": 31, "rows": 277}`.

Preuve du contenu (calcul : `json.dumps` des 12 mois français avec un montant à 5 chiffres) :

| forme des lignes | longueur |
|---|---|
| `["Janvier", 12400, ""]` × 12 (Variation = chaîne vide) | **277** |
| `["Janvier", 12400, null]` × 12 | 301 |
| `["Janvier", 12400]` × 12 (2 cellules) | 229 |
| Variation en formule `=(B3-B2)/B2` dès la 2ᵉ ligne | 408 |
| Variation en texte `+5,6 %` | 343 |

`title` = « Ventes d'une boutique par mois » (30), `columns` = `["Mois", "Ventes", "Variation"]` (31). Le modèle a
donc nommé la colonne Variation et l'a laissée vide dans les 12 lignes ; pas de ligne Total (la puce « Ajoute une
ligne Total » n'apparaît que sans ligne « Total », `sheet_chips`), pas de formule. La fiche « 12 lignes, 3 colonnes »
le confirme.

Requête voisine sur la même instance (`c99kz…`, 00:02:15, autre conversation avec un .xlsx joint) : planificateur du
classeur en dépassement à 4,01 s → boucle → `read_file` + `edit_office_file` (62 opérations). Les lignes de journal
d'une instance sont rattachées à toutes ses requêtes en cours : ne pas les lire comme une seule requête.

## 2. Régression ? Déploiements et code de routage

| déploiement | commit | mise en ligne (UTC) | `make_sheet` journalisés |
|---|---|---|---|
| `dpl_BGKZ…` | `a526757` | 10/12 ~21:06 | 7 |
| `dpl_MAHc…` | `8d91e4b` | 11/12 15:11 | 1 |
| `dpl_2Qdz…` / `dpl_9PNr…` | `69a379e` / `51d88d2` | 11/12 19:29 / 19:53 | 0 |
| `dpl_UMeH…` | `01b2f3d` | 11/12 20:38 | 2 |
| `dpl_4B37…` / `dpl_6bLa…` | `f9384d9` | 11/12 21:40 / 21:45 | 0 |
| `dpl_DmRK…` | `bd38752` | 11/12 22:04 | 2 |
| `dpl_Fypx…` | `f052f05` | 11/12 23:20 | 5 |
| `dpl_EJFr…` | `8edad2c` | 11/12 23:55 | 1 (la demande du propriétaire) |
| `dpl_2Fss…` | `8edad2c` (contexte 262 144) | 12/12 00:06 | 0 |

Sur trois jours : `make_sheet` 18 fois, `edit_workbook` 1 fois (`Fypx`, 23:26, 68 opérations, sur un classeur déjà
ouvert), `make_excel` 0. Toute demande de *nouveau* tableau a pris le même chemin, avant comme après `8edad2c`.

Code (lu sur `8edad2c`, identique sur `01b2f3d`, `4a6871e`, `a526757` pour ces points) :

- `birds/web/backends.py` (~4405-4470) : agent-first et aucun canevas ouvert → pas de planificateur de canevas
  (`cplan = None`), une seule boucle d'agent.
- `birds/harness/agentfirst.py` : `METHOD` (« Un modèle à remplir … demandé sans chiffres : remplis-le de valeurs
  d'exemple annoncées comme telles, avec ses formules (total) ») et un livrable terminé seulement par
  `make_slides` / `make_document` / `make_sheet` / `create_in_canvas`. L'indice (`agentfirst.hint`) est vide pour
  cette demande (`taskplan.extract` → genre « table », pas « sheet ») sur les trois commits.
- `birds/canvas/turn.py:25` `FILE_TOOLS = ("make_slides", "make_document", "make_sheet")` et
  `birds/web/canvas_web.py` `adopt_files` / `_adopt` (~2893-3000) : le résultat de `make_sheet` devient un document
  de canevas `kind: "sheet"` (`convert.from_tool`), sa fiche remplace la fiche du fichier, puces `sheet_chips`.
  Introduit par `a9a37f7` (03/12), complété par `0db9ad9` (04/12).
- `git diff 01b2f3d..8edad2c` côté serveur : `agent.py` (`_gate_tainted`) et `backends.py` (bibliothèque du Studio,
  fiche `own_project`) — rien sur les tableaux.

Le Classeur (`workbook.js`) n'est atteint que par : `modules.js` `tableBar` (« Ouvrir dans le tableur » sous un
tableau Markdown d'une réponse) → `app.js` `bird:table-workbook` → `workbook.openViewer` ; une pièce jointe CSV/XLSX
(planificateur du classeur, fiche `workbook`) ; `edit_workbook` (`birds/harness/workbook/agenttool.py`, `c5c822e`)
sur un tableau déjà ouvert. En production la fiche `edit_office_file` d'un .xlsx n'a pas de bouton vers la grille.

Même symptôme déjà noté : cas P de `docs/measures/documents-2026-12-11.md` (« un second élément d'un autre type
(canevas « Tableau » v1) à côté du tableur « Apprendre-le-piano » ») et point 5 de `docs/audit/2026-12-11/REPRISE.md`
(« Grille du classeur à côté du chat : montrer la version livrée par la boucle »). Les libellés entretiennent la
confusion : l'étape s'appelle « Tableur » (`i18n.js` `tool.make_sheet`), la fiche « Tableau » (`canvas-i18n.js`
`cv.kind.sheet`), et « Ouvrir dans le tableur » mène à l'autre composant.

## 3. Rejeux en direct (même demande, vrai modèle, une conversation neuve par essai)

Pilote : `/tmp/claude-0/s/774047353808/scratchpad/tableur/drive.py` — arbre extrait par `git archive` (aucune
écriture git), application construite par `create_app_from_env()` comme en ligne, `POST /api/chat` avec le corps de
la page (`agent: auto`, `agent_flow: run`, `lang: fr`), Bird Runner *local* de l'arbre démarré (la production a
`BIRD_RUNNER_URL`), budgets par défaut (`BIRD_WORKBOOK_PLAN_S`, `BIRD_ROUTER_BUDGET_S` retirés), contexte 32 768
comme en production à l'heure de la demande. Limite : le jeu d'outils offert localement est plus large (≈ 20 k
jetons d'invite contre 15,1 k en production).

| arbre | essai | outils | livrable | colonnes (cellules remplies) | formules | s |
|---|---|---|---|---|---|---|
| `8edad2c` (prod) | 1 | `make_sheet` | canevas « Tableau » | Mois, Ventes (€), Objectif (€), Écart (€), Taux (13/13 chacune) | 28 | 37,2 |
| `8edad2c` | 2 | `make_sheet` | canevas « Tableau » | idem | 28 | 27,2 |
| `8edad2c` | 3 | `make_sheet` | canevas « Tableau » | Mois, CA, Nb ventes, Panier moyen (13/13) | 15 | 11,3 |
| `4a6871e` | 1 | `make_sheet` ✗ puis ✓ | canevas « Tableau » | 1ᵉʳ appel : colonne CA toute `null` → refus `HOLDER_SHEET` ; 2ᵉ : Mois, CA, Nb ventes (12/12) | 0 | 9,2 |
| `4a6871e` | 2 | `make_sheet` | canevas « Tableau » | 3 mois + Total (4/4) | 6 | 4,4 |
| `a526757` | 1 | `make_sheet` | canevas « Tableau » | 6 mois seulement (6/6) | 0 | 19,0 |
| `a526757` | 2 | `make_sheet` | canevas « Tableau » | Mois, Ventes, Objectif (12/12), **Écart 0/12** | 0 | 16,0 |
| travail | 1 | `make_excel` | fichier, pas de canevas | Ventes : quantités **toutes à 0** | 27 | 13,9 |
| travail | 2 | `make_excel` | fichier | Ventes : 12 mois + Total, 3 onglets, graphique | 27 | 11,0 |
| travail | 3 | `make_excel` | fichier | Ventes : **Janvier seul** + Total | 5 | 8,7 |

- `8edad2c` : 3/3 ancien mini-tableur, colonnes toutes remplies, formules ; puces « Fais-en un graphique »,
  « Ajoute trois lignes », « Trie par … ». Le défaut Variation ne se reproduit pas en 3 essais : il est
  d'échantillonnage, pas de code.
- `a526757` essai 2 **reproduit le défaut** : « Écart » nommée, vide sur 12 lignes, réponse « … avec l'écart à
  l'objectif calculé pour chaque mois. Les montants sont des exemples … », mêmes trois puces que la capture.
- Autres défauts vus : 6 mois ou 3 mois pour « par mois » (2/7), réponse qui écrit le nom du fichier (`4a6871e` 2).
- Branche de travail (point (b)) : `make_excel` 3/3 (DocsNative : `doccode.offered` vrai dès qu'un runner est
  configuré et `BIRD_DOCS_NATIVE` ≠ "0", `make_sheet` alors différé). Classeur de 3 onglets (Synthèse, Hypothèses
  nommées, Ventes en tableau Excel à formules `[Col]`, total, graphique), mention d'exemple *dans le fichier* 3/3,
  puces écrites par le modèle. Mais : quantités toutes à 0 (1/3), un seul mois (1/3) alors que la réponse dit « une
  ligne par mois » ; aucune grille ni canevas ; le rendu a échoué sur le runner local (`rendered: false`, voir § 6),
  et le message d'outil a pourtant dit au modèle « File created and shown to the person with its pages as rendered ».

Sorties : `/tmp/claude-0/s/774047353808/scratchpad/tableur/out/{prod-8edad2c,bisect-4a6871e,bisect-a526757,work-tree}/`
(`summary.json`, `run{i}.json`, `run{i}.events.json`, fichiers .xlsx, `app.log`).

## 4. Pourquoi « Variation » est vide

- Le modèle a choisi la colonne puis l'a laissée vide (`""` × 12, § 1). Il n'a pas écrit la formule
  (`=(B3-B2)/B2`) que la `METHOD` demande (« avec ses formules »).
- `birds/harness/tools/files.py` `make_sheet` ne refuse que deux cas : aucune valeur du tout (`sheet_rows_empty`)
  et *toutes* les cellules hors 1ʳᵉ colonne vides ou « à compléter » (`sheet_rows_placeholders`). Une seule colonne
  vide sur des lignes par ailleurs remplies passe. L'arbre de travail ajoute `circular_formulas` et, en agent-first,
  la note « no formula: values only », mais toujours aucun contrôle par colonne.
- Rien ne relit la réponse contre le livrable : « avec ventes et variation » est affiché alors que la colonne est
  vide.

## 5. « Valeurs d'exemple à remplacer » : seulement dans le texte (point (d))

- Production et rejeux `8edad2c` / `4a6871e` / `a526757` : 0 fichier sur 10 (.xlsx de `make_sheet` et exports du
  canevas) et 0 document de canevas ne contiennent « exemple » ; `subtitle` vide. Le schéma de `make_sheet`
  (`title`, `columns`, `rows`) n'a pas de place pour une note, et `convert.from_tool` lit un `subtitle` que le
  modèle ne peut pas passer ; pour un tableau, ni l'en-tête du canevas (« Tableau · taille ») ni `sheetView`
  n'affichent `doc.subtitle`.
- La décision « ces chiffres sont inventés » existe déjà pour les graphiques, côté harnais
  (`birds/harness/tools/chart.py` `chart_source` : request / file / web / model) ; elle n'est pas appliquée aux
  tableaux.
- Branche de travail : la mention est dans le fichier 3/3, mais écrite par le modèle (rien ne l'impose).

## 6. Ancienne version, Classeur, DocsNative (point (c))

| | mini-tableur du canevas | Classeur | `make_excel` (DocsNative) |
|---|---|---|---|
| code | `canvas.js` `sheetView`, `canvas-sheet.js` (≤ 200 lignes, 26 colonnes, mini-langage de formules) | `workbook.js` (grille virtualisée, barre de formule, versions, aide Bird) | `birds/harness/doccode.py`, `birds/canvas/birdsheet.py`, `birds/harness/docrender.py` |
| en production | oui : tout nouveau tableau | oui : tableau existant seulement | non |
| ouvert par | `make_sheet` + `_adopt` | « Ouvrir dans le tableur », pièce jointe, `edit_workbook` | fiche fichier + pages rendues (`previews.js` `docPreview`) |

État de DocsNative (branche de travail, en cours, ne pas déployer tel quel) :

- Fait : bibliothèque `birdsheet` (entrées nommées, tableaux Excel à formules `[Col]`, formats, totaux, graphiques,
  indicateurs), outil `make_excel`, rendu LibreOffice sur le runner + recalcul, `check_book` (cellules en erreur,
  classeur tout à zéro, graphique demandé absent), `make_sheet` différé quand `make_excel` est offert.
- Branché : l'outil et sa fiche à pages rendues. **Pas branché** : le résultat de `make_excel` n'entre ni dans le
  canevas (`FILE_TOOLS` inchangé) ni dans le Classeur (aucun bouton vers la grille sur sa fiche ; seul
  `officeedit.js` → `workbook.openDelivered` existe, pour `edit_office_file`, lot multitour, non déployé).
- Reste : rendu vérifié sur le vrai runner (l'image `deploy/runner/Dockerfile` installe LibreOffice ; localement le
  rendu échoue avant LibreOffice : `soffice: cd: can't cd to <dossier de session>` dans le bac à sable du runner
  local, alors que `soffice --convert-to pdf` du même fichier marche hors runner) ; message d'outil exact quand
  `rendered` est faux ; contrôles indépendants du rendu (colonne toute à 0 ou vide, nombre de lignes annoncé) — le
  contrôle « tout à 0 » de `check_book` porte sur tout le classeur et ne voit pas l'essai 1 (prix 25 et TVA 0,2 non
  nuls), et il ne tourne pas sans recalcul ; mesures DocsNative après, revue, tests, déploiement ; bouton « Ouvrir
  dans le tableur » sur sa fiche.

Bird Runner de production (Railway) : non appelé. Son rôle est établi par les journaux et le code : la demande du
propriétaire a un seul appel d'outil (`make_sheet`), qui construit le .xlsx dans la fonction Vercel
(`tools/files.py` → `office.build_xlsx`), sans runner ; le runner ne sert que pour `run_python` / `run_command` et,
sur la branche de travail, pour exécuter et rendre `make_excel`. Variables Vercel lues par nom seulement :
`BIRD_RUNNER_URL` présent, pas de `BIRD_DOCS_NATIVE` — déployer la branche de travail ferait donc passer cette
demande sur `make_excel`.

## 7. Causes racines et corrections minimales

| # | cause | preuve | fichiers | correction minimale |
|---|---|---|---|---|
| 1 | Un nouveau tableau va toujours au mini-tableur du canevas ; le Classeur n'existe que pour un tableau déjà là | journaux (18/18 `make_sheet`), rejeux 7/7, code `_adopt` / `FILE_TOOLS` depuis `a9a37f7` | `birds/canvas/turn.py`, `birds/web/canvas_web.py` (`_adopt`), `static/canvas.js`, `canvas-sheet.js`, `workbook.js`, `officeedit.js` | Décision du propriétaire : un seul tableur. Le plus court : quand aucun canevas n'est ouvert, ne plus adopter `make_sheet` dans le canevas ; garder la fiche fichier, lui donner « Ouvrir dans le tableur » (`workbook.openDelivered`, déjà écrit pour `officeedit.js`) et l'ouvrir dans la grille à côté du chat sur bureau ; puces `sheet_chips` calculées sur le même document. Même bouton sur la fiche de `make_excel` avant de déployer DocsNative. Mesure : la même demande 3 fois avant/après, capture clair/sombre, 360 px et bureau. |
| 2 | Une colonne nommée peut être livrée vide | 277 caractères (§ 1), reproduit `a526757` essai 2 | `birds/harness/tools/files.py` (`make_sheet`), `birds/harness/docrender.py` (`check_book`) | Contrôle structurel (sans mots-clés) : si au moins 3 lignes de données et une colonne sans aucune valeur (vide, `null`, « à compléter »), `ToolError` qui nomme la colonne et propose la formule ou le retrait (sauf `blank_sheet_asked`). Même contrôle par colonne de tableau dans `check_book`, toute à 0 ou vide, sans dépendre du rendu. Test unitaire + banc des déclenchements + 10 essais avant/après. |
| 3 | La mention « exemple » n'est que dans le texte | 0/10 fichiers, 0 fiche | `birds/harness/tools/files.py`, `birds/harness/office.py` (`build_xlsx`), `birds/canvas/convert.py`, `static/canvas.js` (`sheetView`) | Le harnais décide : réutiliser `chart_source` sur les nombres des lignes ; si « model », écrire « Valeurs d'exemple — à remplacer » (EN « Sample values — replace them ») en sous-titre du document et en note du .xlsx, et l'afficher sous le titre de la fiche et de la grille. Pour `make_excel`, une propriété du manifeste posée par le harnais, pas par le modèle. |
| 4 | DocsNative annonce des pages rendues qui n'existent pas | essais travail : `rendered: false`, message « shown … with its pages as rendered » | `birds/harness/doccode.py` (`_deliver`) | Message selon `rendered` (« créé ; aperçu indisponible »), et `render_error` journalisé. |

Observations secondaires : planificateur du classeur à 4 s dépassé sur un créneau occupé (`c99kz…`, puis boucle
sans perte de résultat) ; libellés « Tableur » / « Tableau » à unifier une fois le tableur unique choisi.
