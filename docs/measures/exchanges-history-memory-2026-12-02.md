# Échanges parfaits — historique et mémoire (02/12/2026)

Zone « history-memory » de l'audit des échanges : ce que Bird garde d'un tour à l'autre (mémo d'outils, résumé des
tours retirés, consignes de la personne, livrable du canevas, Mode Agent). Sept défauts confirmés, tous corrigés.

## Méthode

Le bac à sable n'atteint pas le modèle réel : on mesure **ce que le modèle reçoit** au tour suivant, sur un jeu fixe
et déterministe (`scripts/history_memory_bench.py`, sans réseau ni modèle), avant et après, sur le même code de
référence (commit `0674e6b`). Résultats bruts : `exchanges-history-memory-2026-12-02-before.json` et `-after.json`.

```
.venv/bin/python scripts/history_memory_bench.py --json docs/measures/exchanges-history-memory-2026-12-02-after.json
```

## Résultats

| Cas (jeu fixe)                                                                                         | Avant                    | Après             |
| ------------------------------------------------------------------------------------------------------ | ------------------------ | ----------------- |
| A. Graphique sourcé 2019-2025 (5 résultats, 6 sources, 3 pages lues) → « en barres plutôt » : lignes retracées | **0 / 7** (ligne du graphique coupée) | **7 / 7**, aucune ligne parasite |
| A. Taille du mémo                                                                                      | 2 400 (coupé à l'aveugle) | 2 385 (parties raccourcies, aucune coupée) |
| B. Consigne du tour 1 (tutoiement, sans emoji, 3 points max) encore visible au tour 5 / 10             | oui / oui                | oui / oui         |
| B. … au tour 15 (7 tours retirés)                                                                      | **non** (« - Salut ! » seul) | **oui** (3 consignes épinglées) |
| C. 30 tours (un rapport sourcé Insee chacun) : dernier tour retiré présent dans le résumé              | **non** (coupé)          | oui               |
| C. Tours les plus anciens mentionnés                                                                   | **non** (12 derniers seulement) | oui (ligne d'ensemble : fichiers, sites) |
| C. URL de sources dans le résumé                                                                       | 0                        | 5                 |
| C. Sources cassées « sources : [1 »                                                                    | **11**                   | 0                 |
| C. Taille du résumé                                                                                    | 2 100 (plafond, fin coupée) | 2 019          |
| D. Mémo avec résultats et pages lues : deux numérotations concurrentes                                 | **oui** (« 2. » ≠ « [2] ») | non ([1] [2] lues, [3] [4] non lues) |
| E. Consignes durables reconnues (16 phrases explicites FR/EN)                                          | 0 / 16 (inexistant)      | 16 / 16           |
| E. Faux déclenchements (12 demandes ponctuelles ou sosies : « liste en 5 points », « emoji ? »…)       | 0 / 12                   | 0 / 12            |
| F. Livrable bâti sur la conversation (12 cas : fichier d'un tour précédent, « ce qu'on vient de dire », sujets propres) | 0 / 12 (inexistant) | 12 / 12 |

Lecture franche : les jeux E et F ont été écrits en même temps que les indices (ce sont des gardes contre la
régression, pas une mesure de généralisation) ; ces indices ne décident que d'un affichage ou d'un chemin
(épingler une consigne déjà dite, lire l'historique plutôt que le seul message) et restent un filet de secours :
les champs de `standing.merge(decided=…)` sont typés pour être remplis par la sortie structurée du routeur quand
il les portera (le routeur appartient à une autre équipe ce jour). Une consigne n'est retenue que si elle est
explicite et durable (« toujours », « maximum », « tutoie-moi ») ; elle ne vient jamais d'une pièce jointe ni d'un
texte collé, et elle est rendue par des gabarits, jamais recopiée.

## Corrections (et tests)

1. **Mémo coupé sur un tour sourcé** (haute) : parties raccourcies puis retirées dans l'ordre (résultats, sources,
   outils, chiffres), jamais coupées ; une ligne de graphique retire des lignes entières (« ; … »), et
   `_previous_answer` ne lit plus les autres parties du mémo ni la ligne du canevas comme des lignes du graphique.
   `tests/test_history_memory.py::test_a_sourced_chart_turn_still_retypes_all_its_rows`, `…never_cut_inside_a_part`.
2. **« Quelles sont tes sources ? »** (moyenne) : sans nouvelle page lue, les pages de la dernière réponse sourcée
   sont relues dans son mémo serveur (jamais dans le texte du modèle) et affichées en cartes « Sources de la réponse
   précédente » ; une seule numérotation dans le mémo. `…your_sources_after_a_web_answer…`, `…one_numbering…`.
3. **Résumé des tours retirés** (haute) : premières phrases entières de la demande, première phrase de la réponse
   de Bird (la décision, le nom retenu), consignes durables épinglées. `…standing_instructions_survive_the_cut`,
   `…keeps_bird_s_answer…`.
4. **Note de résumé mal formée** (moyenne) : mémo relu par champs (`memo_parts`, `memo_sources`), sources
   « titre (url) », tours numérotés depuis le début, les plus récents gardés entiers, les anciens regroupés.
   `…keeps_the_newest_turns_whole_and_folds_the_oldest`.
5. **Présentation faite en étapes sans la conversation** (haute) : « fais-en une présentation » sur un fichier d'un
   tour précédent, ou « transforme ce qu'on vient de dire », passe par la génération unique qui lit l'historique
   (et `read_file` pour un fichier). `…deck_from_an_earlier_attachment_is_made_from_the_conversation` (de bout en
   bout, serveur web).
6. **Contenu du canevas invisible** (haute) : panneau fermé, la référence porte le texte du livrable (16 000
   caractères au plus) ; le serveur l'écrit dans `canvas/*.md` et une note le signale au modèle, panneau ouvert ou
   fermé. `…question_about_the_closed_deck_is_answered_from_its_text` (de bout en bout : note, lecture,
   réponse), `tests/js/canvas-ref.test.mjs`.
7. **Mode Agent sans les consignes antérieures** (moyenne) : consignes typées de toute la conversation dans le brief
   partagé, le planificateur, le rédacteur de la recherche approfondie, et l'état d'une tranche longue.
   `tests/test_crew.py::test_the_team_follows_the_standing_instructions_of_the_whole_conversation`.

## Non modifié, mesuré

- **Seuil bas de la coupe** (LOW = budget / 2) : gardé. Le passer à 0,75 × budget retirerait moins de tours à la
  fois mais ferait bouger la coupe deux fois plus souvent (cache de préfixe vLLM perdu à chaque mouvement). Avec les
  consignes épinglées et le résumé par tour, ce qui sort de la fenêtre n'est plus perdu (cas B et C ci-dessus).
- **Invariants de cache** (`tests/test_history_cache.py`, 40 conversations aléatoires) : inchangés, tous verts. Les
  consignes épinglées viennent des seuls tours retirés : la note système ne change que quand la coupe bouge.
- **Banc des déclenchements** (`scripts/trigger_bench.py`) : 6 988 / 6 988 après les corrections, le maximum (aucune
  régression).
