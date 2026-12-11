# « Inspire-toi de ce site » : routeur avant / après sur Bird 35B Fast (10/12/2026)

Jeu fixe : `scripts/router_eval.py --look-at-site` (12 cas rédigés à part des gabarits d'entraînement :
6 demandes d'inspiration FR/EN, 6 sosies — page lue pour son contenu, prix, site sans modèle nommé, fichier).
Bird 35B Fast, sorties structurées `json_schema`, appels en série.

| Catalogue | Exactitude | Précision | Rappel | Arguments faux | Faux déclenchements | p50 / p95 |
|---|---|---|---|---|---|---|
| Avant (sans `look_at_site`, `--without-family`) | 0,500 | — | 0,000 | 0 | 0 | 0,29 s / 0,67 s |
| Après (`look_at_site` au catalogue) | **0,917** | **1,000** | **0,833** | 1 | **0** | 0,37 s / 0,79 s |

JSON invalide 0 %, repli 0 %. Le seul écart : « … le même esprit visuel que https://www.apple.com/fr/iphone/ » —
module choisi, adresse recopiée autrement que mot pour mot (refusée par l'ancrage, rien n'est appelé).
Les règles écrites restent à 0,500 (aucun indice regex pour ce module : c'est le modèle qui décide).

Banc des déclenchements (`scripts/trigger_bench.py`) après fusion : 38 565 / 38 565, sans régression.
