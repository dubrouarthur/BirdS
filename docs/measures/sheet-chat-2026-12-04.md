# Panneau Bird dans le classeur — mesures avant / après, 04/12/2026

Branche `feat/sheet-chat` (docs/SPREADSHEET.md, « Panneau Bird dans le classeur »). Base : c54dc96. Hors ligne
(règles du harnais seules) ; la mesure en ligne du planificateur avec la ligne « Sélection » reste à faire
(`scripts/workbook_eval.py` en mode live, cas `WORKBOOK_SCOPED`).

## Bancs fixes

| Mesure | Avant (c54dc96) | Après |
|---|---|---|
| `scripts/trigger_bench.py` total | 14691/14691 | **14703/14703** (+12 famille `workbook`) ; toutes les autres familles identiques |
| famille `workbook` (YES / NO) | 57/57 (30 / 27) | **69/69** (38 / 31 : +8 demandes du panneau avec une plage, +4 faux amis du panneau) |
| `workbook_eval.py --rules`, 50 cas `WORKBOOK_PLAN` | intent 44/50, règles 42/42, op_valid / ops_ok / exact / summary_ok 29/29 | identique |

| `pytest -q` (en 6 lots : conteneur à court de mémoire, la passe d'un seul tenant tuée par l'OOM) | 4320 passés avant l'arrêt `-x` sur un test de durée | **7798 passés**, 2 échecs de charge qui passent seuls (`test_search_chain` santé, `test_workbook_formula` total courant long) |
| `node --test tests/js/*.mjs` | 529/530 | **536/537** ; le seul échec est le test de durée de `rich.test.mjs` (98 ms pour 30 ms, charge moyenne 34), déjà en échec avant |
| `ruff check birds tests scripts` | propre | propre |

## Demandes du panneau (`workbook_eval.py --rules`, bloc `scoped`, 15 cas `router_data.WORKBOOK_SCOPED`)

« Avant » = la même demande sans la sélection (ce que recevait le planificateur avant le panneau).

| Mesure | Sans sélection | Avec la sélection |
|---|---|---|
| intention juste | 6/15 | **15/15** |
| ops valides / attendues / résultat exact / résumé | 4/4 | **9/9** |
| ops dans la sélection (`in_selection`) | 1/4 | **8/8** |
| faux amis (« merci », « écris un mail à Paul ») | 2/2 « none » | 2/2 « none » |

Manqués sans sélection : « en pourcentage », « explique cette formule », « what does this formula do? », les trois
graphiques, « nettoie ça », « trouve les erreurs ici », « analyse » : des demandes qui n'ont de sens qu'avec la plage.

## Données d'entraînement

`birds/synth/workbook_specs.scoped_examples()` : 80 exemples (40 FR, 40 EN) avec la ligne « Sélection », cibles
vérifiées par `planner.check` ; `examples()` inchangé (300).

## Interface (e2e `tests/e2e/sheet_assist.spec.js`, serveur de démo, 4 configurations)

Bureau 1280 et téléphone 360, clair et sombre : panneau ouvert sans fermer le classeur, `aria-expanded`, focus dans
la saisie, puce qui suit la sélection, « Rien à changer » sans version vide, nettoyage appliqué (v2, cellules
marquées, puce = cellules modifiées, ligne d'énergie, 2-3 suites), « Annuler » → v1, colonne calculée, suppression
en aperçu (bandeau « non appliqué », version inchangée) puis appliquée (v3, la carte ne redemande plus), graphique
ajouté sur la feuille sans chevaucher celui du fichier, formule expliquée, Échap ferme le panneau seul, Ctrl+I le
rouvre, F6 grille ↔ panneau, erreur puis « Réessayer », feuille du bas repliable, pas de défilement horizontal,
questions dans la conversation avec leur plage ; axe-core 4.10.2 : 0 violation ; aucune requête tierce, aucune
erreur CSP.
