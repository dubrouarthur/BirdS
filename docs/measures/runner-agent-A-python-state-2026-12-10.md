# Bird Runner, lot A : état Python gardé entre les `run_python` (10/12/2026)

Mesure en ligne sur **Bird 35B Fast**, appli réelle (route `/api/chat` en SSE) et Bird Runner **local**
(`deploy/runner/runner.py`, jeton aléatoire), exécutions strictement en série. Paquets du runner : numpy 2.5.5,
pandas 3.1.2, scipy 1.18.1, sympy 1.14.0, matplotlib 3.11.2. Script : `scripts/runner_state_eval.py` (18 cas,
références recalculées au démarrage, `--check`). Lignes brutes : `runner-agent-A-python-state-2026-12-10.json`.

Bras : `before` = `BIRD_PY_STATE=0` (aujourd'hui) ; `state` = `BIRD_PY_STATE=1`. Le texte de l'outil `run_python`
n'est pas changé ici (c'est le lot B, `BIRD_PY_PROMPT`).

## Résultats

| passe | cas | justes before | justes state | erreurs « état perdu » before / state | échecs d'exécution before / state | durée médiane before / state |
| --- | --- | --- | --- | --- | --- | --- |
| 1 (jeu complet) | 16 calcul + 2 témoins | 10/16 | 10/16 | 0 / 0 | 0/11 / 1/13 | 5,1 s / 8,6 s |
| 2 (cas à plusieurs étapes) | 7 calcul + 1 témoin | 4/7 | 4/7 | 0 / 0 | 0/7 / 0/7 | 21,5 s / 26,7 s |
| 3 (12 premiers cas, bras alternés) | 12 calcul | 6/12 | 8/12 | 0 / 0 | 0/5 / 3/9 | 14,8 s / 10,3 s |
| vérification finale (code final) | `followup`, `ctrl_hello` | – | 0/1, témoin 1/1 | – / 0 | – / 0/1 | – |

Cumul (passes 1-3) : **20/35 avant, 22/35 avec l'état** ; témoins : 0 usage de `run_python` à tort dans les deux bras.

Lecture honnête :

- **L'état marche en vrai** : dans `primes` (passe 3), la 5ᵉ exécution reprend 5 variables, la 6ᵉ en reprend 8 ; dans
  `followup`, le 2ᵉ tour réutilise `squares` du 1ᵉʳ. Aucune erreur due à une variable perdue dans aucun bras (la
  sonde de l'étude en avait 2 sur 4 ; avec ce jeu, le modèle écrit le plus souvent des programmes autonomes).
- **Les échecs du bras `state` ne viennent pas de l'état** : import inexistant (`from sympy import primes`), deux
  boucles de division trop lentes arrêtées à 60 s (`primes`), un `import sympy` oublié (`claim`, passe 1). Ce sont des
  choix du modèle, que `pyfix` a fait corriger.
- **L'écart de justesse (+2) est dans le bruit** : les cas gagnés en passe 3 (`csv`, `arith`) n'ont pas, ou peu,
  d'exécution. Le facteur limitant est ailleurs : le modèle répond souvent de tête (`interest`, `units`, `invoice`,
  `sheet` sans aucune exécution ; vérification finale : 2ᵉ tour de `followup` répondu de tête, faux). C'est
  l'objet du lot B (description de `run_python` « calcule, ne devine pas »).
- **Correctif trouvé par la mesure** : en passe 2, le modèle finissait un programme sur `sum(...)` sans `print` ; la
  sortie vide, il écrivait un nombre non calculé (3 des 4 suivis faux). L'enveloppe affiche maintenant la valeur d'une
  dernière expression nue, comme une cellule de notebook (test `test_a_last_bare_expression_is_shown_as_in_a_notebook`).

Coût : programme vide sur runner local, 782 ms sans état, 704 ms avec (écart dans le bruit ; seuil du test 150 ms).

## Verdict

L'état ne dégrade rien de mesurable (justesse égale ou meilleure, 0 faux usage sur les témoins, 0 erreur d'état
perdu, durée médiane comparable) et supprime une classe d'échec connue. Livrable **éteint par défaut**
(`BIRD_PY_STATE` / `py_state`), à allumer pour le 35B avec le lot B, qui mesure les deux interrupteurs ensemble.

Banc des déclenchements : 36 396 / 36 397 sur la branche, 36 387 / 36 397 sur la base (aucune régression ; les
différences sont dans `calc_values`, hors de ce lot). Après fusion de `claude/hopeful-cray-drzc5i` : 38 565 / 38 565
sur la base comme sur la branche.
