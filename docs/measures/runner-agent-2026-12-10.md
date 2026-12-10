# Bird Runner, outil de travail du 35B : description « calculer, pas estimer », interrupteurs, échelle de répétition (10/12/2026)

Lot B du chantier « runner agent » : la description de `run_python` propre au 35B (`birds/harness/pytool.py`), les
interrupteurs `py_state` / `py_prompt` / `repeat_ladder` (`models.Autonomy`, `LOOSE`), l'échelle de répétition des
outils à état du Runner (`birds/harness/repeats.py`) et l'évaluation fixe `scripts/runner_agent_eval.py`.

## Mise en place

- Modèle : Bird 35B Fast (`bird-35b-fast`), point d'accès partagé, requêtes strictement en série.
- Vrai serveur local (`birds.web.server`, SSE), un processus par bras ; Runner **local** (`deploy/runner/runner.py`,
  jeton aléatoire), Python du Runner avec les paquets de l'image : numpy 2.5.5, pandas 3.1.2, matplotlib 3.11.2,
  scipy 1.18.1, sympy 1.14.0, Python 3.13.18.
- Jeu fixe : 18 cas (19 tours), FR/EN, 16 cas de calcul + 2 témoins ; références recalculées au démarrage.
- Bras : `before` = `BIRD_PY_STATE=0 BIRD_PY_PROMPT=0`, `after` = `1/1`. L'état Python (lot A, `pystate.py`) n'est
  pas encore dans la base : `py_state` n'a donc aucun effet ici et la phrase « variables gardées » n'est jamais dite
  (`pytool.state_on` vérifie que le module existe). Le bras `state` (ablation de l'état) se mesurera après la fusion
  du lot A.
- Lignes brutes : `runner-agent-2026-12-10-{before,after,base,before-pass2,after-pass2,after-ladder,after-ladder-followup}.json`.

## Passage 1 : jeu complet

| cas | before : juste · exéc. (échecs) · s | after : juste · exéc. (échecs) · s | base (commit de départ) |
|---|---|---|---|
| arith | ✓ · 0 (0) · 10 | ✓ · 0 (0) · 20 | ✓ · 0 (0) · 17 |
| interest | ✗ · 0 (0) · 4 | ✗ · 0 (0) · 12 | — |
| loan | ✓ · 1 (0) · 4 | ✓ · 0 (0) · 6 | — |
| stats | ✓ · 1 (0) · 5 | ✓ · 1 (0) · 12 | — |
| csv | ✗ · 1 (0) · 6 | ✓ · 1 (0) · 12 | — |
| units | ✗ · 0 (0) · 4 | ✗ · 0 (0) · 10 | — |
| dates | ✓ · 1 (0) · 5 | ✓ · 0 (0) · 9 | — |
| fri13 | ✓ · 1 (0) · 6 | ✓ · 1 (0) · 10 | — |
| primes | ✓ · 1 (0) · 24 | ✓ · 1 (0) · 39 | ✓ · 1 (0) · 30 |
| claim | ✗ · 0 (0) · 3 | ✓ · 0 (0) · 8 | — |
| invoice | ✗ · 0 (0) · 5 | ✗ · 0 (0) · 7 | — |
| sheet | ✗ · 0 (0) · 4 | ✗ · 0 (0) · 8 | — |
| welch | ✓ · 1 (0) · 11 | ✓ · 1 (0) · 12 | — |
| price | ✗ · 0 (0) · 26 | ✗ · 0 (0) · 8 | — |
| chart | ✗ · 0 (0) · 11 | ✗ · 0 (0) · 10 | — |
| followup | ✗ · 0 (0) · 18 | ✓ · 2 (0) · 22 | — |
| ctrl_hello | ✓ · 0 (0) · 4 | ✓ · 0 (0) · 6 | — |
| ctrl_capital | ✓ · 0 (0) · 5 | ✓ · 0 (0) · 7 | ✓ · 0 (0) · 8 |

| agrégat | before | after |
|---|---|---|
| exactitude (16 cas de calcul) | **0,438** | **0,625** |
| crédit partiel | 0,522 | 0,656 |
| usage de Python (calcul) | 0,438 | 0,375 |
| exécutions / taux d'échec / NameError | 7 / 0 / 0 | 7 / 0 / 0 |
| durée médiane / p90 (s) | 5,2 / 23,7 | 10,1 / 22,2 |
| générations (moyenne) | 2,56 | 2,56 |
| Python sur les témoins | 0 | 0 |

Base : `arith`, `primes`, `ctrl_capital` lancés avec le commit de départ (via `PYTHONPATH`) donnent 3/3, comme le bras
`before` : interrupteurs éteints = comportement de la base.

## Passage 2 : les cas dont le verdict a changé (`csv`, `claim`, `followup`, 2 essais de plus par bras)

| cas | before (2 essais) | after (2 essais) |
|---|---|---|
| csv | ✗✗ | ✗✗ |
| claim | ✓✓ | ✓✗ |
| followup | ✓✗ | ✓✓ |

Sur les trois essais de chaque bras (passages 1 et 2) : **before 3/9, after 6/9**. Dans ce passage, Python est utilisé
sur 1,0 des cas de calcul avec la nouvelle description contre 0,167 sans.

## Durée, mesure appariée

Le point d'accès est partagé : les durées non appariées du passage 1 (médiane 5,2 s → 10,1 s) mesurent surtout la
charge du moment. Passage apparié (8 cas, `before` et `after` alternés cas par cas, deux tours dans les deux ordres,
16 tours par bras) : **médiane 23,1 s → 22,0 s**, total 345 s → 361 s (+4,7 %).

## Échelle de répétition (3/5/8/12) pour `run_python` et `run_command`

Avant : un appel identique déjà fait est refusé, l'outil est retiré, le deuxième refus arrête le tour
(`stop_reason="loop"`). Juste pour une recherche, faux pour un programme ou une commande du Runner : le bac à sable garde
ses fichiers (et l'état Python avec le lot A), la même commande après une modification est un nouveau travail.
Maintenant (35B, `repeat_ladder`, idée reprise de Kimi Code `toolDedupeService`, MIT) : 1-2 fois de suite, l'appel tourne ;
3-4, il tourne et son résultat se termine par « dis en une phrase ce que tu attends de nouveau » ; 5-7, « choisis :
une autre vérification, une question à la personne, ou conclure » ; 8-11, il ne tourne pas : « réponds maintenant » ;
12, le tour s'arrête comme avant. Les autres outils gardent le refus immédiat ; le 4B est inchangé (interrupteur éteint,
test).

Coordination avec unsloth2 lot A (`wf_a4c39be3-d02-6`, garde de répétition « nouveau travail après une modification ») :
ce garde décide si un appel est une répétition ; l'échelle décide de ce qui arrive à une répétition d'un outil à état.
Le seul point de contact est `Ladder.exempt(keys)`, les clés que le refus immédiat laisse à l'échelle.

Contrôle en ligne rapide (bras `after`, échelle allumée, `BIRD_EVAL_LADDER=1`) : `stats` ✓, `primes` ✓ (2 exécutions,
1 échec corrigé), `csv` ✗ (13,5 % au lieu de 13,47, même défaut que les autres bras), `ctrl_capital` ✓ sans Python,
`followup` ✗ puis ✓✓ sur deux essais de plus (3 essais : 2/3, comme `after` sans échelle). Aucune répétition
identique dans ces tours : l'échelle n'a rien changé au comportement, comme attendu (elle ne joue qu'à partir du
3ᵉ appel identique d'affilée ; les tests `tests/test_repeats.py` couvrent chaque palier).

## Règle de livraison

| critère | verdict |
|---|---|
| exactitude `after` ≥ `before` | ✓ 0,625 contre 0,438 ; 6/9 contre 3/9 sur les cas instables |
| taux d'échec en baisse, NameError ≈ 0 avec l'état | — taux 0 dans les deux bras ; l'état (lot A) n'est pas dans la base |
| témoins : 0 usage de Python | ✓ dans tous les bras |
| durée médiane ≤ +25 % | ✓ en mesure appariée (−5 % en médiane, +4,7 % au total) |
| banc des déclenchements | ✓ 36 397 / 36 397, identique à la base |
| tests ciblés, node, ruff | ✓ |

`py_prompt` et `repeat_ladder` restent allumés pour le 35B (`LOOSE`). `py_state` reste allumé : sans le lot A il n'a
aucun effet ; sa mesure propre se fera avec lui. Restent fausses avec la nouvelle description : `interest`, `units`,
`invoice`, `sheet`, `price`, `chart` (le modèle calcule de tête ou n'ajoute pas la figure) ; c'est la prochaine piste
(exemples d'entraînement), pas une règle écrite à la main.
