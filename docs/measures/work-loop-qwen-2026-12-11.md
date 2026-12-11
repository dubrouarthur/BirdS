# Boucle de travail : mécanique reprise de qwen-code, avant / après (11/12/2026)

Références : qwen-code (QwenLM/qwen-code, Apache-2.0) pour la compaction en jetons, la garde de troncature, la
lecture avant écriture, les erreurs d'outil rendues comme données, les lectures en parallèle ; Kimi Code (MIT) pour
les rappels gradués et le résumé de passation. Code : `birds/canvas/work.py`, `birds/web/codegit_tools.py`,
`birds/harness/coerce.py` ; tests : `tests/test_work_qwen.py`.

- **Modèle** : Bird 35B Fast (`bird-35b-fast`), fenêtre servie de 32 768 jetons, une requête à la fois.
- **Avant** : `work-loop-2026-12-10.json`, `project-create-2026-12-10.json`. **Après** : relancé ce jour.

## Corrections de code (`scripts/work_loop_eval.py`, bras boucle, 5 cas)

| | Réussis | Secondes (moy.) | Générations (moy.) | Jetons produits (moy.) |
| --- | --- | --- | --- | --- |
| Avant (10/12) | 5/5 | 14,6 | 3,2 | 246 |
| Après (11/12) | 5/5 | 9,0 | 3,6 | 336 |

Les secondes dépendent de la file du point d'accès : elles ne se comparent pas. Deux cas lisent maintenant le
fichier et son test avant de modifier (lecture avant écriture, lectures lancées ensemble) : +0,4 génération et
+90 jetons en moyenne, sans échec.

## Un tour plus long que sa fenêtre (fenêtre forcée à 14 000 jetons côté client)

Projet de 6 modules Python de 233 lignes, une correction par module, tests du harnais : 6/6.

| | Avant le facteur `UNMEASURED` | Après |
| --- | --- | --- |
| Tests du harnais | 6/6 | 6/6 |
| Générations | 20 | 8 |
| Compactions (passation) / microcompactions | 1 / – | 1 / 2 |
| Plus grand « invite + max_tokens » | 14 258 (premier appel : 9 696 jetons pour 9 182 estimés) | 13 880 |

Avant le 11/12, le seul seuil était 160 000 caractères (environ 50 000 jetons), au-delà de la fenêtre : rien n'était
compacté avant le refus du moteur. Le premier appel d'un tour n'a pas encore de ratio mesuré : son estimation est
majorée de 10 % (`UNMEASURED`).

## Projet neuf (`scripts/project_create_eval.py`, bras projet, Bird Runner local)

| Demande | Quand | Fichiers | Lignes | Fonctions | Pages HTML | Tests | `check_page` | Générations | Jetons | Secondes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Kanban | 10/12 | 11 | 695 | 6/6 | 1 | 7/7 | ok | 15 | 8 281 | 72,0 |
| Kanban | 11/12 (1) | 1 | 441 | 6/6 | 1 | aucun | ok | 6 | 4 764 | 48,8 |
| Kanban | 11/12 (2) | 1 | 200 | 6/6 | 1 | aucun | ok | 11 | 4 368 | 111,6 |
| Budget | 10/12 | 12 | 769 | 7/7 | 1 | 6/6 | ok | – | – | 64,9 |
| Budget | 11/12 (1) | 1 | 217 | 7/7 | 1 | aucun | ok | 6 | 4 462 | 42,1 |
| Budget | 11/12 (2) | 1 | 194 | 7/7 | 1 | aucun | ok | 6 | 4 237 | 46,8 |
| Portfolio | 10/12 | 14 | 429 | 7/7 | 4 | 7/7 | ok | – | – | 100,2 |
| Portfolio | 11/12 (1) | 7 | 388 | 7/7 | 4 | aucun | ok | 40 | 12 773 | 141,9 |
| Portfolio | 11/12 (2) | 6 | 415 | 7/7 | 4 | aucun | ok | 41 | 14 728 | 136,4 |

Lecture :

- Toutes les pages s'affichent, sans erreur JavaScript, à 360 px, avec toutes les fonctions demandées.
- Le kanban et le budget tiennent maintenant dans un seul `index.html`, sans tests. Ce jour-là, la consigne d'un
  projet neuf est devenue `canvas_work.BUILD` (« choisis la structure d'après la demande ») à la place de
  `work.NEW_PROJECT` : ce changement de structure vient de cette consigne, pas de la mécanique de la boucle.
  `work.NEW_PROJECT` (structure, jeux, niveau attendu) n'est plus lu par `run_new`.
- Portfolio, passage 1 : 51 `project_edit` alternant entre deux modifications d'un même fichier, chacune une nouvelle
  version, jusqu'au plafond d'écritures du tour. Corrigé : la même modification appliquée 3 fois est signalée, refusée
  à la 5e (`REDO_AT`). Au passage 2, l'alternance n'est pas réapparue ; le garde est couvert par un test, pas encore
  observé en direct.
- Portfolio, passage 2 : 25 `project_run` différents (petits scripts `node -e`) pour vérifier ce que les scénarios de
  `check_page` ne montraient pas. Ce ne sont pas des appels identiques : aucun rappel ne s'applique. À traiter.

## Consignes, en jetons (tokeniseur servi)

| | Avant | Après |
| --- | --- | --- |
| `PROTOCOL` fr / en | 392 / 322 | 720 / 585 |
| `NEW_PROJECT` fr / en | 558 / 480 | 793 / 701 |
