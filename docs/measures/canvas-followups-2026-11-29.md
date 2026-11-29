# Suivis sur un livrable ouvert — mesure avant / après (29/11/2026)

Retour du propriétaire (conversation « vélos cargo », 8 tours) : un suivi sur la page ouverte lançait le Mode Agent
(recherche approfondie), créait des documents (make_document ×3) ou affirmait « je l'ai intégré » sans changement.

Jeu fixe : `scripts/bench_canvas_followups.py` — 62 suivis code / document / diapos, FR et EN (36 éditions, 4 nouveaux
livrables, 20 tours ordinaires, 2 recherches explicites) + la conversation rejouée (8 tours). Point d'entrée mesuré :
`canvas_web.plan_for` côté serveur (sans modèle : repli des règles), avec la décision Albatros du Mode Agent
émulée au pire cas (le routeur confirme l'équipe dès qu'il ne dit pas « off »). Même script avant et après.

| Mesure                                   | Avant (fee9df3) | Après |
| ---------------------------------------- | --------------- | ----- |
| Suivis bien routés                       | 43 / 62         | 62 / 62 |
| — éditions code                          | 9 / 24          | 24 / 24 |
| — éditions document                      | 7 / 9           | 9 / 9 |
| — éditions diapos                        | 5 / 7           | 7 / 7 |
| — nouveaux livrables, tours ordinaires, recherches explicites | 22 / 22 | 22 / 22 |
| Équipe lancée sur une édition            | 2               | 0 |
| Conversation rejouée (tours corrects)    | 5 / 8 (équipe aux tours 5 et 7, tour 6 ordinaire) | 8 / 8 (v1 → v8) |
| trigger_bench total                      | 3550 / 3550     | 3613 / 3613 (familles `canvas_followups`, `canvas_replay` ajoutées) |

Rejeu de bout en bout par la pile web (tests/test_canvas_followups.py, modèle scripté, Albatros, Mode Agent Auto) :
une seule suite de versions v1 → v8, 0 événement d'équipe, 0 make_*, titre « Vélos cargo à Paris » lu dans le
`<title>` de la page.

À mesurer en direct (point d'accès du modèle indisponible dans cet environnement, non exécuté) :
`scripts/router_eval.py --canvas` (le champ `canvas` du routeur sur les 62 cas + 10 cas que seul le modèle peut
trancher, `MODEL_ONLY`) et `scripts/canvas_eval.py --only velo1,…,velo8` (la conversation avec le vrai modèle :
même lignée, 0 équipe, 0 coupure).
