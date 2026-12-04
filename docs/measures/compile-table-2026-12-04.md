# Tableau compilé de sources publiques : « fais pour tous les episodes » (04/12/2026)

Branche `fix/agentic-gather`. Signalement : « on a un gros souci ».

## Le signalement

Bird (Albatros · Endurance) a d'abord répondu, sources à l'appui, sur les audiences de la Star Academy 2026. La personne
a ensuite écrit « fais pour tous les episodes », « tous les episodes », puis « fais le pour tous les episodes ». Bird a
renvoyé quatre fois le même bloc « Ce que je vous demande / Format utile / Suites possibles » :

- il demandait les dates et les scores à la personne ;
- il n'appelait aucun outil ;
- il montrait une ligne d'exemple « 1 | 10/10/2026 | 17h30 | 1,33 | 14,0 ».

## Causes (rejouées sur les quatre tours, sans réseau)

1. **Le web était retiré.** `self_contained` jugeait « fais pour tous les episodes » autonome (`WEB_NOT_NEEDED`). Le
   tour s'appuyait pourtant sur la conversation précédente, qui avait cherché sur le web.
2. **Le routeur ne voyait pas le sujet.** `previous_summary` ne donnait que la dernière demande (« fais pour tous les
   episodes »). Aucun module du catalogue ne décrivait « compiler un tableau de données publiques ».
3. **Le plan n'avait pas d'étape de recherche.** `taskplan.with_search` ne couvrait pas cette suite de conversation.
4. **Rien n'empêchait une réponse en double** ni une demande à la personne de données publiques.
5. **Les suites proposées dépendaient des données de la personne** (« Vous me donnez la liste… ») au lieu de
   décrire ce que Bird peut faire lui-même.

## Ce qui change

| Élément | Fichiers |
| --- | --- |
| Le sujet de la conversation est donné au routeur : la dernière demande qui le nomme, sinon la dernière recherche du mémo. Le routeur reçoit aussi le module `compile_table` (indice), ses exemples, un exemple négatif (« voici mes ventes ») et un indice des analyseurs. Le modèle décide ; l'indice ne sert qu'en repli. | `router.py` (fin du fichier), `catalog.py`, `turnchecks.conversation_subject` |
| Le web n'est plus retiré à une suite de conversation qui s'appuie sur un tour sourcé. Le plan ajoute une recherche. | `agent.py`, `turnchecks.leans_on_history / compile_ask` |
| Équipe **Compile** (Mode Agent), en boucle bornée : plan d'au plus 8 requêtes, recherches, lecture des pages, relevé des lignes avec citation (`record_rows`), vérification par le code. Une citation doit figurer mot pour mot dans sa page, avec la clé et les chiffres de la ligne. Le code écrit le tableau : une colonne Source, « non trouvé » pour une case absente, au plus 60 lignes. La ligne de compte donne « N trouvés sur M au total » quand une source donne le total. On y trouve aussi la carte de recherche, la carte tableau (`matrix`) et « Ce que Bird a fait ». | `compile_table.py`, `crew.py`, `crew_plan.py`, `crew_web.compile_decision`, `backends.py` |
| Une réponse quasi identique à la précédente est renvoyée une fois, avec le web proposé. La deuxième est remplacée par une question courte et précise. Une réponse qui demande des données publiques est aussi renvoyée une fois. Une offre « si vous me donnez… » est retirée de la fin de la réponse quand le web est proposé. Les données de la personne (« mes ventes ») sont toujours demandées. | `agent._gather_check`, `turnchecks.repeat_of / asks_public_data / drop_data_offer` |
| « je ne peux pas produire le tableau » est traité comme un refus (indice) : le relanceur repart avec les outils. | `refusal.py` |
| Suites proposées : un exemple qui propose ce que Bird fait lui-même (chercher et compiler), jamais « donnez-moi les dates ». | `nextsteps.py` (fin du fichier), `router_data.NEXTSTEPS_CASES` |

## Mesures

Banc des déclenchements (`scripts/trigger_bench.py`), même machine, même jeu :

| | total | dont familles « compile » |
| --- | --- | --- |
| avant (base `claude/loving-keller-wv69g2`) | **16 375 / 16 375** | — |
| après | **16 453 / 16 453** | 78 / 78 (nouvelles) |

Les quatre nouvelles familles, toutes à 100 % :

| Famille | Résultat | Ce qui est vérifié |
| --- | --- | --- |
| `compile` | 34/34 | 21 suites à compiler, 13 négatifs : données collées, CSV, mail, météo |
| `compile_web` | 27/27 | 23 cas où le web n'est plus retiré, 4 cas où il reste inutile |
| `compile_repeat` | 8/8 | réponses répétées, et réponses proches mais différentes |
| `compile_asks_public` | 9/9 | 4 demandes de données publiques, 5 questions légitimes |

Aucune famille existante ne régresse.

Jeu du routeur (`router_data.items()`) : nouvelle famille `compile_followup`, avec 21 « oui » et 13 « non » qui
attendent le web. Avec un routeur scripté parfait, le banc entier reste dans la limite : au plus 2 erreurs, qui sont
des doublons entre familles. Avec un routeur bruité, une réponse sur quatre cassée, la précision reste ≥ 0,93
(`test_whole_bench_through_the_scripted_router_holds`).

Tests :

- `tests/test_compile_followup.py` : **68 réussis**. Ils rejouent les quatre tours avec de faux moteurs de recherche
  et de faux serveurs de pages : répétition renvoyée puis recherche, deuxième répétition remplacée, demande de données
  publiques renvoyée, « mes ventes » toujours demandées. Ils couvrent aussi l'équipe de bout en bout, la démo et les
  exemples v4.
- Lot ciblé `test_router`, `test_harness_pass2`, `test_no_refusals`, `test_research`, `test_crew`, `test_crew_w2` :
  417 réussis, 1 ignoré.
- `test_tools_mix` et `test_nextsteps` : 38 réussis.
- `ruff check birds tests scripts` : propre.

Mesure en direct : `scripts/compile_live.py` rejoue les quatre tours exacts contre le vrai point d'accès (avec
SearXNG). Option `--team` : décision de l'application web puis équipe Compile. Critères pour chaque suite : `searched`,
`no_ask`, `no_repeat`, `table` (ou une seule question courte), `no_template`. Elle n'a pas été lancée dans cette
session, faute de point d'accès joignable. À lancer avant la mise en ligne ; noter les chiffres ici.

## Capture (démo, `scripts/compile_ui_smoke.js`)

Démonstration sur une émission fictive, « La Grande Académie », et deux pages fictives (example.org, example.net).
Elle fait tourner la vraie équipe Compile, avec un modèle scripté. Le relevé scripté contient un chiffre absent des
pages (« 20,1 % ») : la vérification le vide et la case affiche « non trouvé ».

**40 vérifications sur 40** : bureau et 360 px, clair et sombre. Aucune requête vers un tiers, aucun défilement
horizontal de la page, aucune erreur dans la console.

- `compile-table-2026-12-04/page-desk-light.png`, `page-desk-dark.png` : la carte de recherche, la carte tableau
  (Source, « non trouvé ») et les suites « Complète les cases manquantes · Trace la courbe · Exporte en tableur ».
- `compile-table-2026-12-04/page-m360-light.png`, `card-table-m360-dark.png` : à 360 px, le tableau défile dans sa
  carte, la page ne défile pas.
- `compile-table-2026-12-04/board-m360-light.png` : le tableau de bord en direct (sous-questions, requêtes, sources
  retenues).

## Relecture du 04/12/2026 : cinq défauts corrigés

1. **Confidentialité.** Après un tour sourcé, « fais un tableau de mes ventes par mois » ajoutait une « recherche
   web » au plan et cherchait « mes ventes par mois », alors que le routeur avait dit `needs_web=false`. Désormais, le
   routeur décide : l'indice `compile_ask` ne sert que quand le routeur est éteint, et il exclut les données de la
   personne (`turnchecks.own_matter`).
2. **L'indice `compile_table` se déclenchait à tort** sur des reformulations et sur les données de la personne
   (« traduis tout le tableau en anglais », « vérifie chaque chiffre », « ils viennent d'où ? », « nos dépenses »).
   `turnchecks.follows_search` et `compile_ask` excluent maintenant reformulations, vérifications, questions propres
   (`_RESHAPE`, `_WH`) et données de la personne. Le banc `compile` passe de 13 à 27 négatifs.
3. **Le garde-fou anti-répétition** remplaçait une recette que la personne avait demandé de répéter.
   `turnchecks.stuck_repeat` ne vise plus que la boucle du signalement : une réponse qui demande des données,
   répétée, sauf si la personne demande de répéter. Sans web, la question ne parle plus de chercher.
4. **Cases inventées.** Le jour ou l'année d'une date passaient pour une audience, et « Prime 24 » pour un épisode
   pris dans la date. Les dates de la citation et le numéro de la clé sont maintenant retirés avant la vérification
   des chiffres.
5. **« diffusés »** devient « au total » (« in all ») : un total annoncé en milieu de saison compte des épisodes pas
   encore diffusés.

Mineur : le mémo du routeur en anglais écrit « searches: » et « sources: ».

| Mesure | avant | après |
| --- | --- | --- |
| banc des déclenchements | 16 453 / 16 453 | **16 474 / 16 474** |
| `scripts/bench_compile.py` | 78 / 78 | **99 / 99** (compile 48, compile_web 30, compile_repeat 12, asks_public 9) |
| `tests/test_compile_followup.py` | 68 réussis | **110 réussis** |
| capture de démo (`compile_ui_smoke.js`) | 40 / 40 | **40 / 40**, captures refaites (« 4 épisodes trouvés sur 12 au total ») |

Lot ciblé `test_router`, `test_harness_pass2`, `test_no_refusals`, `test_crew`, `test_crew_w2`, `test_tools_mix`,
`test_nextsteps`, `test_router_live_fixes`, `test_search_pass2`, `test_demo_continuity_audit4` : réussi. `ruff` :
propre.

Exemples ajoutés (aucun entraînement) : `data/v4/compile_router_neg.jsonl`, 9 enregistrements de routeur. Ce sont des
reformulations et des demandes sur les données de la personne après un tour sourcé, avec la décision « aucun module,
pas de web ». Ils sont écrits par `compile_v4.router_negatives` et non par `build_tools_mix`, pour que l'échantillon
de ce dernier, tiré avec une graine fixe, reste le même.

## Données d'entraînement (fichiers seulement, aucun entraînement lancé)

- `scripts/build_tools_mix.py` : famille de routeur `compile_records`. Elle couvre 8 sujets publics (audiences,
  carburant, taux, sport, chômage, cyclisme), avec des suites en français et en anglais. Elle compte aussi les
  négatifs : accusés de réception et données de la personne. Chaque libellé passe `check` (arguments, ancrage). Les
  formulations restent distinctes de celles du banc.
- `birds/synth/compile_v4.py` produit deux fichiers dans `data/v4` :
  - `compile_table.jsonl` : 8 trajectoires `web_search`, `read_page`, `record_rows`, puis la réponse construite par
    `compile_table` ;
  - `compile_pairs.jsonl` : 12 paires DPO. Les réponses choisies cherchent puis compilent. Les réponses rejetées
    reprennent mot pour mot le gabarit réel et sa répétition.

  Chaque ligne enseignée passe `check_rows` sur sa page (test).
- `compile_v4.downweight` : un enregistrement final_v2 qui finit sur « si vous me donnez… » alors que la demande ne
  porte sur rien de personnel reçoit un poids de 0,2 dans le mélange v4.
