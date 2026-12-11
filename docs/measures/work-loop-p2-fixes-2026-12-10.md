# Boucle de code : correctifs de revue et apports Kimi — mesure (10/12/2026)

Changement : correctifs des deux revues (segment borné par la fin de la requête, jeton « continue » utilisable une
seule fois, reçu jetons/énergie, indentation jamais doublée, édition linéaire, signature d'erreur, aperçu non fiable,
chemin 4B rétabli) et apports Kimi (lecture exacte avec page suivante, sortie début + fin, notes du harnais
infalsifiables, rappel de la liste de tâches, audit de fin, notes qui économisent des étapes).

Mesure live courte (consigne : petits jeux, en série), Bird 35B Fast, `scripts/work_loop_eval.py --arms loop
--only total,stats` ; avant = `work-loop-2026-12-10.json` (même script, mêmes cas, avant ces correctifs).

| cas | avant : réussi / s / générations / jetons | après : réussi / s / générations / jetons | étapes après |
|---|---|---|---|
| total | oui / 6,7 / 3 / 200 | oui / 13,4 / 3 / 176 | project_edit, project_run |
| stats | oui / 26,4 / 4 / 384 | oui / 4,4 / 5 / 568 | todo_write, project_read, project_edit, project_run, todo_write |

Verdict : 2/2 avant, 2/2 après ; pas de régression. Le temps varie surtout avec la charge partagée du point de terminaison
(premier appel à froid sur `total`). `stats` tient maintenant sa liste de tâches (2 générations de plus).
L'énergie vaut `null` dans les deux bras : la configuration du script d'évaluation n'a pas d'étalonnage. Les tests
(`test_a_work_turn_reports_its_tokens_and_energy`) vérifient le reçu de l'application.
Données brutes : `work-loop-p2-fixes-2026-12-10.json`.

Hors ligne : `tests/test_work_loop.py` 45 passés ; fichiers ciblés (boucle, codegit, canevas de code, runner,
modèles) 233 passés ; `node --test tests/js` 970/970 ; banc des déclenchements 36397/36397 (inchangé) ;
`scripts/canvas_4b_fingerprint.py --check` ok (305fff1f…, 127 éléments).
