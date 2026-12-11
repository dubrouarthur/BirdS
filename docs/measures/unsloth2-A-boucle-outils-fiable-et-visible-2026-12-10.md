# Lot A — boucle d'outils fiable et visible (10/12/2026)

Plan : `unsloth2/PLAN.md` § 2 lot A (points 2, 3, 4 de l'étude « appels d'outils et réflexion »). Unsloth Studio est
sous AGPL : seules les idées ont servi, aucun code, texte ni design repris.

Jeu fixe : `tests/tool_loop_scenarios.py` (modèle scripté, aucun réseau), lancé sur le code avant (commit `dce5a44`)
puis après, avec le même fichier. Les tests `tests/test_tool_loop_guard.py` gardent les chiffres « après ».

## A1. Garde anti-répétition, décidé appel par appel

10 scénarios : test → correction → test (×2, dont deux cycles), relecture d'un fichier réécrit, recherche après une
panne simulée (délai dépassé), page relue après un délai dépassé, deux programmes qui ne diffèrent que par la casse,
deux par l'indentation, un lot mêlant une répétition et un appel neuf, et 2 vrais doublons (même `read_file`, même
`run_python`, sans rien de changé entre les deux).

| Mesure | Avant | Après |
|---|---|---|
| Appels légitimes refusés à tort (sur 9 attendus) | **9** | **0** |
| Scénarios légitimes avec au moins un refus à tort (sur 8) | 8 | 0 |
| Appel neuf refusé parce qu'un autre appel du même lot répétait | 1 | 0 |
| Vrais doublons arrêtés | 2/2 | 2/2 |
| `stop_reason == "loop"` sur ces 10 scénarios | 0 | 0 |

Ce qui a changé (`repair.canonical`, `agent.py` : `Agent._mark`, la garde, `RERUN_AFTER_WORK`, `CHANGING_TOOLS`,
`toolerrors.transient`) :

- la clé garde la casse et l'indentation du code, des commandes, des chemins et des textes (`EXACT_KEYS`,
  `EXACT_TOOLS`) ; requêtes, noms et lieux restent lus sans casse ni espaces (« Taux livret A » = « taux livret a ») ;
- un appel ne compte comme fait qu'**après** avoir tourné, et pas s'il a rencontré une panne passagère (délai, service
  injoignable, surcharge, réponse illisible) ; un argument faux ou une page introuvable reste une répétition ;
- un appel qui peut changer des fichiers ou des résultats (édition, commande, programme, fichier produit, outil
  d'écriture d'un agent) rend de nouveau permis les tests, commandes et lectures de fichier faits avant lui — jamais
  sa propre clé : la même commande deux fois de suite reste une répétition ;
- seul l'appel répété est refusé ; les appels neufs du même lot tournent ; seul son outil est retiré, et jamais un
  outil de console ou de lecture de fichier (il redevient utile après une modification) ; un second doublon après le
  rappel arrête toujours le tour (`loop`, test `test_a_true_repeat_still_ends_in_loop_after_its_reminder`).

Pas retenu : « une recherche peut être relancée une fois ». La recherche après panne passe déjà grâce à la règle des
pannes passagères (scénario 4 : refusée avant, exécutée après). Relancer une recherche **réussie** identique ne
rapporte rien (mêmes résultats) et coûte un appel réseau et une génération par répétition : pas de gain mesurable,
donc pas gardé.

## A2. Appels au-delà du plafond par étape

Une génération écrit plus d'appels que `max_calls_per_step` (lecture de fichiers, aucun réseau).

| Cas | Appels écrits | Exécutés | Ignorés sans le dire, avant | Après |
|---|---|---|---|---|
| 35B, plafond 6 | 9 | 6 | **3** | **0** |
| 4B, plafond 3 | 5 | 3 | **2** | **0** |

Chaque appel en trop figure dans l'historique de l'assistant et reçoit un résultat d'outil court et neutre, dans la
langue de la conversation : « Pas encore exécuté, limite de N appels par étape. Rappelle read_file avec les mêmes
arguments à ta prochaine étape, puis sers-toi de son résultat ; d'ici là, ne donne aucun résultat pour cet appel. »
(EN : « Not run yet, limit of N calls per step. Call read_file again with the same arguments in your next step… »).
Même forme que les autres résultats d'outil, aucun rôle nouveau. La frise n'affiche rien pour eux.

### En direct, Bird 35B Fast (plafond 6), 8 demandes, une à la fois

`scripts/overcap_live.py` : chaque demande veut le montant de 7 à 10 petits fichiers de l'espace de travail (FR/EN,
aucun réseau sauf le modèle). Le modèle écrit tous les appels dans une seule génération (8/8 demandes au-delà du
plafond). Avant = le code de base (`dce5a44`, appels en trop supprimés sans rien dire), même script.

| Variante | Montants justes | Montants inventés | Fichiers jamais lus | Temps total |
|---|---|---|---|---|
| Avant (silence) | 68/68 | 0 | 0 | 34,9 s |
| 1re formulation (« rappelle-le si tu en as encore besoin ») | 66/68 | 0 | 2 | 47,5 s |
| **Formulation livrée** (« rappelle-le avec les mêmes arguments à ta prochaine étape ») | **68/68** | **0** | **0** | 40,1 s |

Lecture : sur ce jeu, Fast ne remplissait déjà pas les trous (il relançait les appels sans résultat). La première
formulation l'a fait s'arrêter à 7 fichiers sur 7 demandés (« il me reste note7.txt à lire ») : 2 montants perdus.
La formulation livrée revient à 68/68, sans invention, et l'historique n'a plus d'appel sans résultat (format du
modèle respecté). Écart de temps : bruit du routeur sur un cas (9 s contre 4,5 s), les autres cas sont à ±1 s.
Le 4B (plafond 3) est en pause : seul le scénario scripté le couvre.

## A3. « Bird prépare le document… · 1 240 caractères écrits »

`AnswerStream` lit le nom de l'outil dès qu'il est entier et déclaré (`<function=…>` ou `"name": "…"` d'un appel
JSON), puis appelle `Hooks.on_step_pending(tool, chars)` au plus toutes les 250 ms ; le serveur envoie l'événement SSE
`step_pending` `{index, tool, chars}`. Jamais d'argument ni de balisage. La page affiche le libellé vivant de l'outil
déjà existant (`live.make_document` « Bird prépare le document », `live.run_python`, `live.draft_email`…) et, dessous,
la taille écrite ; l'étape réelle prend la place au même index.

6 tours fichier/code rejoués à la vitesse mesurée de Fast (186 jetons/s, ~4 caractères par jeton,
`scratchpad/lotA/measure_pending.py`) :

| Outil | Taille de l'appel | Secondes sans progrès visible, avant | Après | Écart max entre deux mises à jour | Fuites |
|---|---|---|---|---|---|
| make_document | 5 436 car. | 7,31 s | 0,05 s | 0,25 s | 0 |
| make_slides | 2 757 car. | 3,70 s | 0,04 s | 0,25 s | 0 |
| draft_email | 1 019 car. | 1,37 s | 0,04 s | 0,25 s | 0 |
| run_python | 2 230 car. | 2,99 s | 0,04 s | 0,25 s | 0 |
| make_sheet | 1 760 car. | 2,37 s | 0,04 s | 0,25 s | 0 |
| make_diagram | 1 466 car. | 1,97 s | 0,04 s | 0,25 s | 0 |

Cible < 1 s : atteinte sur 6/6 (moyenne 3,29 s → 0,04 s). Fuites de balisage ou d'argument : 0 (aucun `<tool_call`,
`<function`, `<parameter` ni valeur d'argument dans ce qui part vers la page ; test bout en bout
`test_the_page_gets_step_pending_before_the_step_and_never_markup`).

Branchement côté page : la logique et le rendu sont dans `turns.js` (`applyStepPending`, `pendingNow`, `pendingText`,
la ligne d'activité, annonce polie une fois par appel via la région `aria-live="polite"`) ; `app.js` transmet
l'événement (`case "step_pending"` dans `handleEvent`, 3 lignes). Captures reprises sur le code livré (clair/sombre,
360 px/bureau, FR/EN, 8/8) : la ligne nomme le document, aucun balisage ni argument, annonce polie, pas de défilement
horizontal, ligne retirée à la fin du tour, aucune erreur de page, aucune requête vers un tiers.

## Contrôles

- Banc des déclenchements : 36 397/36 397, aucune régression.
- `ruff check birds tests scripts` : propre.
- Tests ciblés Python et `node --test tests/js/*.mjs` : voir le rapport du lot.

## Coordination avec l'échelle de répétition du Runner

La branche `wf_7084cd80-271-4` (`birds/harness/repeats.py`, 35B seulement) décide de ce qui arrive à un `run_python`
ou `run_command` **identique écrit plusieurs fois de suite** (rappel à 3, choix à 5, non exécuté à 8, arrêt à 12).
Ce lot décide si un appel **est** une répétition (clé `repair.canonical`, `Agent._mark`, refus appel par appel, appels
au-delà du plafond). Pas de logique en double : à la fusion des deux, la garde devient
`again = [k in seen and k not in reps.exempt(keys) for k in keys]` ; le reste s'additionne.
