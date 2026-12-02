# Échanges parfaits : les impasses (02/12/2026)

Audit « les échanges avec Bird doivent être parfaits », zone **impasses** : un échange qui se termine sans issue
(une réponse qui dit « c'est fait » alors que rien n'est fait, un « redemandez », un message coupé sans suite, un
bouton qui ne mène nulle part). Huit défauts confirmés, corrigés dans ce lot. Le modèle n'étant pas joignable depuis
le bac à sable, les mesures sont faites hors ligne : banc des déclenchements, rejeu des sorties **réelles** du modèle
enregistrées en live (`tests/test_canvas.py`, `LIVE_SHORT`), et tests de bout en bout sur le serveur de démo.

## Banc des déclenchements (`scripts/trigger_bench.py`)

| | avant | après |
|---|---|---|
| total | 6904/6904 | 6916/6916 |
| `canvas_followups` | 62/62 | 62/62 |
| `canvas_replay` | 1/1 | 1/1 |
| `canvas_ranges` (nouvelle famille, 12 cas) | 3/12 (code d'avant, même jeu) | 12/12 |

`canvas_ranges` (scripts/bench_canvas_followups.py, `RANGES`) : « supprime les diapositives 1 à 4 », « delete slides
2-4 », « supprime la diapositive 2 et la 3 », « supprime les diapos 2 à 9 » sur une présentation de 5… Avant : seule
la première diapositive d'une plage était supprimée (3 cas justes sur 12 : les listes complètes et la diapo seule).
Après : toutes les diapositives nommées, ou aucune et le modèle écrit le changement quand un numéro sort du deck.
Aucune autre famille n'a bougé.

## Les huit impasses, avant / après

| # | Échange | Avant | Après | Preuve |
|---|---|---|---|---|
| 1 | « supprime les diapositives 1 à 4 » | 1 diapo supprimée, « C'est supprimé. » | 4 supprimées, « Diapositives 1 à 4 supprimées : la présentation compte maintenant 1 diapositive. » | `canvas_ranges` 3/12 → 12/12 ; tests/test_dead_ends.py |
| 2 | « fais un graphique des naissances 2020-2023 », réponse « Voici le graphique : » + tableau, sans make_chart | tout remplacé par « Redemandez-le en redonnant les chiffres » : ni tableau ni graphique | tableau gardé, accroche retirée, graphique tracé par le harnais (make_chart, provenance vérifiée) ; sans chiffres : une question précise + puce « Chercher les chiffres » | rejeu FakeClient : 0 → 1 graphique |
| 3 | « plus court » sur un deck, sortie live enregistrée (`LIVE_SHORT` : b3 rallongée, une diapo ajoutée, b2 supprimée) | « précisez le bloc à changer », aucune version | 2e génération dans le tour, avec le motif des refus ; si refusée encore : une question et 3 puces (« Organisation », « Outils », « Toutes ») qui visent la bonne diapositive | rejeu : version produite quand la 2e sortie est valide ; les deux générations comptent dans le reçu |
| 4 | réponse coupée à 1536 jetons | coupée au milieu d'une phrase, sans avis, sans « Continuer », sans puces | ligne calme « La réponse continue au-delà de ce message. » + « Continuer » (même tour) + puces de suite | e2e dead_ends.spec.js, 4 configurations |
| 5 | « ajoute une section budget au document », section écrite en ligne + « la section a été ajoutée au document » | tout remplacé par « Redemandez-le en reprenant le contenu » | section gardée, seule la phrase fausse retirée, puce « Créer le fichier » (crée le fichier avec ce contenu) | rejeu FakeClient |
| 6 | Mode Agent sans chiffre vérifiable | « relancez en mode simple », aucun bouton une fois l'équipe finie | bouton « Répondre en mode simple » (renvoi en un clic, agent « off »), texte confiant | e2e + tests/js/agents.test.mjs |
| 7 | puce « Itinéraire » sous une carte | « itinéraire pour aller à X » : même épingle, pas de départ | itinéraire depuis le centre de la recherche (« de la gare Lille-Flandres à Le Moderne », carte A → B) ; sans centre : « En savoir plus » | tests/js/modules.test.mjs |
| 8 | 31e question d'une conversation | 413 « commencez-en une nouvelle », pour toujours | les messages les plus anciens tombent (le modèle ne les voyait déjà plus : history.window), réponse normale | test 70 messages (pytest + e2e) |

## Ce qui reste à mesurer en live

- `scripts/canvas_eval.py --base-deck` (cas « plus court », « ajoute une slide ») dès que le point d'accès répond :
  taux de tours canevas qui produisent une version, avant (commit parent de ce lot) et après, et nombre de
  générations par tour (la relance ajoute une génération seulement quand la première est refusée).
- `scripts/answer_eval.py` sur les demandes de graphique : part des « Voici le graphique » sans appel qui finissent
  tracées par le harnais.

## Tests

- `tests/test_dead_ends.py` (23 tests Python : un par défaut ou plus, rejeux FakeClient, serveur complet)
- `tests/js/modules.test.mjs`, `tests/js/agents.test.mjs` (puces de carte, bouton mode simple)
- `tests/e2e/dead_ends.spec.js` : 360 px et bureau, clair et sombre — 49 vérifications, aucune erreur de page, CSP
  ou requête tierce, pas de défilement horizontal ; captures regardées.
