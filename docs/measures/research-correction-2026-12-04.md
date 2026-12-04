# Correction d'un sujet de recherche : « directive pay gap » (04/12/2026)

Transcription du propriétaire sur askbird.io (Bird S 4B) :

1. « c quoila directive pay gap en france fait un document » : le document est construit sur la directive droit
   d'auteur (UE) 2019/790 (« value gap ») au lieu de la directive (UE) 2023/970 sur la transparence des rémunérations.
2. « pas dut tout c'est l'analyse du pay gap entre employés c'est une directive europeenne » : même fiche, même
   recherche, puis « Je ne peux pas répondre avec les seuls éléments fournis … requête autonome ». Le document n'est
   pas refait.
3. « non » : la même réponse, mot pour mot (« 0,0 s » : tous les appels servis par les caches).

## Ce qui change (le modèle décide, le harnais vérifie)

| Tour | Mécanisme | Fichiers |
|---|---|---|
| 1 | `office.query` : la requête autonome et désambiguïsée que le routeur écrit à côté du sujet (vérifiée : un mot de l'utilisateur au moins, pas d'injection) ; la recherche l'utilise, avec le sujet en `alt_query` | `catalog.py`, `router.py` (`_office_query`, exemples FR/EN), `grounding.py` |
| 1 | Pertinence : deux mots distincts de la requête dont un « fort » (« directive », « France » ne suffisent pas) ; deux actes différents (2019/790 et 2023/970) ne sont jamais mélangés (celui de la requête, sinon le plus pertinent, sinon « ambigu » et une question courte) | `grounding.relevant` |
| 1 | Fiche encyclopédique : le premier résultat Wikidata n'est plus pris pour un nom vague qui ne lui ressemble pas | `tools/opendata/entity.py` |
| 2 | Canvas `redo` : « ce livrable porte sur le mauvais sujet » refait le même document en version suivante (même aid, historique gardé, ligne « Compris : la version 2 est refaite… »), recherché sur le nouveau sujet et la nouvelle requête du routeur, les sources de la version rejetée écartées | `catalog.CANVAS_CHOICES`, `canvas_web.redo_plan`, `turn.Plan.redo`, `progressive.Env.query/avoid`, `agent._ground` |
| 2 | Tour de correction : un appel identique à celui du tour rejeté (mémo du serveur) n'est pas rejoué ; le modèle est renvoyé une fois réécrire sa requête | `correction.py`, `agent.py` |
| 2 | « Éléments fournis » / « requête autonome » : renvoi une fois vers une recherche sur requête réécrite ; sinon une question courte et 2-3 puces faites des mots de l'utilisateur ; le méta-langage n'atteint jamais la personne | `refusal.insufficient`, `refusal.strip_leak`, `correction.clarify` |
| 3 | « non » après une réponse : jamais la même réponse (Jaccard ≥ 0,9) ni les mêmes appels ; renvoi, puis question courte | `correction.py`, `agent.py` |

## Mesures

Banc des déclenchements (`scripts/trigger_bench.py`, hors ligne) :

- avant : **16 375 / 16 375** (111 familles)
- après : **16 564 / 16 564** (117 familles ; aucune famille existante ne change)

Nouvelles familles (`scripts/bench_correction.py`), avant → après :

| Famille | Avant | Après |
|---|---|---|
| grounding_relevance (résultats factices droit d'auteur / transparence salariale) | 1/5 (filtre « un mot commun ») | 5/5 |
| grounding_query (la requête du routeur atteint la recherche) | 2/6 (la clé `query` n'existait pas : écartée) | 6/6 |
| correction_hint (indice du routeur ; 117 suites de canevas en « non ») | 117/131 (aucun indice) | 131/131 |
| correction_turn | 11/22 | 22/22 |
| check_insufficient | 8/17 (aucun détecteur) | 17/17 |
| canvas_redo (décision « redo » du routeur → version 2) | 4/8 (« redo » inconnu) | 8/8 |

Les colonnes « avant » sont ce que le code précédent fait sur ces mêmes cas (aucun mécanisme : les « non » passent, les « oui » manquent ; la pertinence est recalculée avec l'ancien filtre).

Évaluations live ajoutées (à lancer sur un Bird en service, non lancées ici, pas de réseau dans le bac à sable) :
`scripts/refusal_eval.py` (cas `fix_paygap`, `fix_paygap_non`, `fix_paygap_en`, attendu `requery`).

Tests : `tests/test_research_correction.py` (19 tests, les 3 tours rejoués hors ligne).

Entraînement (fichiers seulement, aucun entraînement lancé) : `scripts/build_tools_mix.py` (`QUERY_BANK` FR/EN :
anglicismes, sigles, demandes familières avec `office.query` ; `CV_REDO` : 7 corrections → `canvas: "redo"`, 14
enregistrements routeur) ; `birds/synth/preference_v2.py` (famille DPO `decision-correction_requery-*` : requête
réécrite choisie, requête précédente ou phrase « éléments fournis » rejetées).

## Relecture 2 (04/12/2026) : aucune fausse correction

Défauts confirmés sur 573d0af et corrections :

| # | Défaut | Correction |
|---|---|---|
| 1 | Tout appel dont l'argument n'est pas noté au mémo (`get_weather`, `convert_currency`, `draft_email`…) était un « rejeu » : « non, plutôt à Lyon » refusait la météo | `correction.replays` : seuls les outils de recherche (`web_search`, `read_page`, `lookup_entity`) avec la même clé non vide |
| 2 | Toute réponse commençant par « non » / "no" (« non c'est parfait », "no, that's fine", « pas ce soir », « je pensais faire… ») était une correction | `correction.LEAD` (un « non » qui n'est ni une approbation ni une suite) + `STRONG` (« pas du tout », « je parlais de », "I meant") ; un « non » qui répond à une question de la réponse précédente (« Voulez-vous que je l'envoie ? ») n'est pas une correction (`correction.asked`) |
| 3 | Ces faux positifs envoyaient l'indice `redo` au routeur du canevas, et en mode prompt l'indice devenait la décision (document refait en v N+1) | `canvas_web._model_plan` lit `correction_turn` ; `router.decide` ne retombe jamais sur « redo » ; `_model_plan` ignore un « redo » venu du repli |
| 4 | `refusal.insufficient` remplaçait les questions de clarification du modèle (« je n'ai pas suffisamment d'éléments : combien de parts… ? ») et les nuances (« avec certitude ») | formulations générales (`WEAK`) seulement sans question ; « avec certitude » n'est plus un abandon |
| 5 | `strip_leak` supprimait la phrase qui porte la réponse, même avec un fichier joint | le cadre (« D'après les éléments fournis, ») est retiré, la phrase gardée ; une phrase avec un chiffre est gardée ; rien n'est retiré quand un fichier est joint |
| 6 | `grounding.relevant` écartait « Cargo bike », « Heat pump », « AI Act », « Curie » | pluriels (`_stem`), sigles de deux lettres en capitales, un mot fort dans le titre suffit pour un sujet court |
| 7 | Le cas du propriétaire (« directive pay gap ») était écrit dans les exemples du routeur, du catalogue, des données d'entraînement : l'éval live mesurait le rappel du prompt | exemples remplacés (DMA, Orange, Python, PAC, droit à la réparation) ; test `test_the_production_case_is_never_a_prompt_example` ; les cas `fix_paygap*` de `refusal_eval.py` restent tenus à l'écart |
| 8 | Colonne « avant » calculée, non mesurée | mesurée ci-dessous en exécutant le banc sur le code de 573d0af |

### Mesures (exécutées)

Le même `scripts/bench_correction.py` (cas de relecture 2 ajoutés aux familles) lancé sur le code de 573d0af puis
sur ce correctif :

| Famille | 573d0af (mesuré) | Après |
|---|---|---|
| correction_hint | 131/159 | 159/159 |
| correction_turn | 25/36 | 36/36 |
| correction_replay (nouvelle) | 5/9 | 9/9 |
| check_insufficient | 17/22 | 22/22 |
| check_leak (nouvelle) | 1/4 | 4/4 |
| grounding_relevance | 5/9 | 9/9 |
| grounding_query (cas DSA, heat pumps, PAC ajoutés) | 10/10 | 10/10 |
| canvas_redo | 9/12 | 12/12 |

Banc des déclenchements complet (`scripts/trigger_bench.py`, 119 familles, mêmes cas des deux côtés) :
573d0af **16 578 / 16 636** → après **16 636 / 16 636** ; aucune autre famille ne change.

Le code d'avant la branche (47655bb) n'a ni `correction`, ni `refusal.insufficient`, ni `office.query` : ces familles
n'y sont pas exécutables, la colonne « avant » de la première partie reste une estimation, signalée comme telle.

Évaluation live (`scripts/refusal_eval.py`, non lancée ici, pas de réseau) : cas ajoutés `fix_meteo_lyon`
(`get_weather`), `plain_non_parfait`, `plain_no_fine_en`, `plain_impot` (attendu `plain` : ni la question de
correction ni « pas trouvé de source »).

Tests : `tests/test_research_correction.py` (30 tests, dont 11 de relecture 2 rejouant les reproductions hors ligne).
