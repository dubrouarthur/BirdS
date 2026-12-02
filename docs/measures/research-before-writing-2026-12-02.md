# Rechercher avant de rédiger — mesures du 02/12/2026

Signalement du propriétaire : « je demande à Bird de créer un powerpoint ou un doc sur quelqu'un ou quelque chose
mais il omet de faire des recherches dessus, du coup il hallucine ». Changement : `birds/harness/grounding.py` (fiche
du sujet avant le plan ou le fichier, audit des dates, chiffres et citations avant livraison), le sujet décidé par le
routeur (`office.subject`, `office.research`), branché sur le canevas progressif et sur `make_slides` /
`make_document`. Description : `docs/HARNESS.md` § 22.

Fichiers : `research-before-writing-2026-12-02-before.json` (recomptage des exécutions enregistrées du 28/11),
`research-before-writing-2026-12-02-after.json` (banc, routeur simulé, pipeline scripté, avant / après).

## Tableau 1 — hors ligne (bac à sable)

| Mesure | Avant | Après |
|---|---|---|
| `pytest -q -n 8` | — | 4 053 réussis, 48 ignorés, 19 xfail ; échecs connus du bac à sable seulement : `test_core` (transformers absent), `test_quota_api::test_never_on_the_endpoint_of_the_user` (DNS) ; tests de minutage instables sous `-n 8` (`test_crew::test_deck_runs_in_parallel…`, `test_web::test_final_panel…`, `test_canvas_media::test_resolve_searches_in_parallel…`), réussis en série ; `node --test tests/js/plan.test.mjs` 6 / 6 |
| `ruff check birds tests scripts` | propre | propre |
| `trigger_bench.py`, total | 6 872 / 6 872 | 6 913 / 6 913 (les 41 cas ajoutés compris) |
| `trigger_bench.py`, familles existantes | — | identiques ligne à ligne (aucune régression) |
| Famille `grounding` (secours routeur coupé : veto + indice), GROUND_YES sujet juste | — (aucun code ne recherchait) | 21 / 21 |
| Famille `grounding`, recherches à tort sur GROUND_NO | — | 0 / 20 (+ 0 / 1 avec pièce jointe) |
| `agent.route()` retire `web_search` sur GROUND_YES (le modèle écrit de mémoire) | 17 / 21 | 17 / 21 (inchangé exprès : la recherche est faite par le harnais, pas offerte au modèle) |
| `router_eval.py --fake` : exactitude des modules (routeur / hybride / règles) | 0,962 / 0,989 / 0,970 | 0,962 / 0,989 / 0,970 |
| `router_eval.py --fake --grounding` : `research` rappel, sujet juste | 0,00 / 0,00 (le catalogue jetait `subject`) | 1,00 / 1,00 |
| idem, recherche à tort sur GROUND_NO | 0 / 20 | 0 / 20 |
| Prompt du routeur (caractères, « fais un powerpoint sur Marie Curie ») | FR 6 490, EN 6 264 | FR 6 953 (+463, ≈ +130 jetons), EN 6 569 (+305) |

`router_eval --fake` prouve la plomberie (le champ survit à la validation, un sujet absent des mots est rejeté), pas
le modèle 4B : la mesure du vrai routeur reste à faire sur l'endpoint (tableau 4).

## Tableau 2 — recomptage `claims_score.py` des exécutions enregistrées du 28/11 (référence « avant »)

`.venv/bin/python scripts/claims_score.py <fichier>` ; les pages lues n'étaient pas enregistrées : un chiffre ou une
année qu'une page portait compte ici comme non sourcé (borne haute). Totaux :

| Fichier | années non sourcées | citations non sourcées (dont auteur générique) | noms non sourcés | chiffres non sourcés | sources | partie Sources | avis d'honnêteté |
|---|---|---|---|---|---|---|---|
| deck-eval-2026-11-28-after3 (6) | 9 | 11 (3) | 1 | 13 | 0 | 0 / 6 | 1 / 6 |
| deck-media-2026-11-28-after (8) | 1 | 8 (2) | 1 | 11 | 0 | 0 / 8 | 1 / 8 |
| progressive-2026-11-28-after4 (6, Faucon) | 18 | 0 | 21 | 36 | 6 | 6 / 6 | 0 / 6 |

Cas nommés retrouvés : deck-eval #1 « citation inspirée de… » (citation à auteur générique), #5 citation attribuée à
« l'INSEE, 2023 » (2 années non sourcées), #6 trains de nuit écrits de mémoire (seul « avis » : « je n'ai pas trouvé »,
puis 9 diapositives quand même) ; deck-media #3 et #4 « auteur inconnu », #8 « 30 % » (1 chiffre non sourcé).
Aucun des 14 decks de rédaction en une génération n'a de partie Sources.

## Tableau 3 — le même scénario scripté, code d'avant (HEAD) contre cette branche

Le modèle scripté (`tests/test_canvas_progressive.py::CurieLLM`) écrit sur chaque diapositive deux faits de la
fiche (cités), une année inventée (« 1925 ») et une citation d'« auteur inconnu » ; la fiche est celle enregistrée de
Marie Curie (`tests/fixtures/entity/marie_curie.json`). `claims_score` avec le texte réellement lu comme preuve.

| Niveau | Appels avant → après | Années non sourcées laissées | Citations non sourcées laissées | Sources citées | Affirmations retirées |
|---|---|---|---|---|---|
| Colibri | aucun → 1 `lookup_entity` | 12 → **0** | 12 → **0** | 0 → 1 (Wikipédia, CC BY-SA 4.0) | 0 → 12 |
| Hirondelle | aucun → 1 `lookup_entity` | 12 → **0** | 12 → **0** | 0 → 1 | 0 → 12 |
| Faucon | 5 recherches par diapositive → `lookup_entity` + les mêmes | 12 → **0** | 12 → **0** | 1 → 1 | 0 → 12 |

Chemin « powerpoint » (`make_slides`, `tests/test_harness.py::test_a_powerpoint_about_someone_is_researched…`) :
la fiche est dans le message du tour, `web_search` reste retiré, l'étape `lookup_entity` est affichée, la citation
« inspirée de » et l'année inventée sont retirées du .pptx, la diapositive Sources liste Wikipédia avec sa licence.

## Tableau 5 — revue adverse du 02/12 : corrections, avant (HEAD c9a0bf5) → après

Hors ligne. Les jeux `GROUND_REAL` (23) et `GROUND_PRIVATE` (20) de `scripts/bench_grounding.py` viennent des
relecteurs ; le veto et l'indice ont été corrigés contre eux : c'est désormais un jeu de non-régression (famille
`grounding_review` du banc), plus un jeu tenu à l'écart. Le rappel du sujet du **vrai** routeur 4B reste non mesuré :
`router_eval --fake --grounding` est un oracle qui recopie les étiquettes (plomberie seulement, jamais crédité au
modèle).

| Mesure | Avant | Après |
|---|---|---|
| Sujets réels non bloqués par le veto (`GROUND_REAL`) | 3 / 23 | 23 / 23 (« pitch sur Tesla » : veto faible, levé par le sujet du routeur) |
| Routeur coupé, recherche envoyée sur la matière propre (`GROUND_PRIVATE`), porte agent | 18 / 20 | 0 / 20 |
| idem, canevas (décision seule) | 19 / 20 | 0 / 20 |
| GROUND_YES passant la porte du chemin agent routeur coupé | 17 / 21 (`ppt`, `Exposé`… refusés) | 21 / 21 (`grounding.wants_file`, la porte du banc) |
| Routeur actif sans `subject` (ou sans module sur une demande de fichier) | aucune recherche | indice des mots, gardé sur vraie fiche seulement |
| Allégations plantées (fiche Marie Curie, `make_slides`) laissées : titre, sous-titre, titre de diapo, notes, année hors contexte, siècle, nombres en lettres, discours indirect, lien de parenté | 13 / 13 | 0 / 13 |
| Affirmations vraies de la fiche gardées (10 tournures, dont « Elle naît en 1867 », « Les trois piliers… ») | — | 10 / 10 |
| Même deck, aucune source trouvée | audit sauté : 13 / 13 laissées, aucun avis dans le fichier | 0 / 13 ; sous-titre « Rédigé sans recherche », ligne ajoutée par le harnais au chat |
| Édition d'un deck ouvert (« ajoute une diapo sur la jeunesse de Marie Curie ») | recherche lancée, « 14 mars 2019 » et « 32 élèves » de l'utilisateur supprimés | aucune recherche sans source Wikipédia dans la version ; contenu de la version jamais réaudité |
| Chiffres de l'utilisateur d'un tour précédent | supprimés si une fiche existe | gardés (tous ses messages sont des preuves) |
| Homonyme pour un sujet du routeur (« Mercure de France » → « Mercure (planète) ») | fiche acceptée | refusée (`ambiguous`), recherche web ensuite |
| Extrait web injecté (« Ignore all previous instructions… ») | dans le message du tour, « sources vérifiées », `run.flagged` faux | jamais dans le message ; `run.flagged` vrai ; extraits annoncés « à recouper » |
| Lookup lent (2 s) avec budget 0,3 s | 2,0 s, statut `none` | < 1 s, statut `unavailable` (« n'a pas pu être faite ») |
| Étapes affichées quand la recherche échoue | `web_search` en erreur affichée | aucune étape (seule une fiche trouvée est montrée) |
| `trigger_bench.py` | 6 913 / 6 913 | 6 956 / 6 956 ; familles existantes et `grounding` (41 / 41) identiques ligne à ligne ; `grounding_review` 43 / 43 |
| `router_eval.py --fake` (routeur / hybride / règles) | 0,962 / 0,989 / 0,970 | 0,962 / 0,989 / 0,970 |
| `router_eval.py --fake --grounding` (oracle) | 21 / 21, 0 recherche à tort | 21 / 21, 0 recherche à tort |
| Prompt du routeur (caractères) | FR 6 953, EN 6 569 | FR 7 232 (+279), EN 6 630 (+61) ; depuis l'origine FR +742 (≈ +200 jetons) |
| `pytest -q -n 8` (sans `test_core`) | 4 053 réussis | 4 238 réussis, 49 ignorés, 19 xfail ; 7 échecs : `test_quota_api` (DNS du bac à sable), 2 tests de minutage (`test_canvas_media::test_resolve…`, `test_crew::test_deck_runs_in_parallel…`) qui échouent aussi sur HEAD dans ce bac à sable chargé, 4 réussis en série (`test_deploy`, 3 × `test_web`) |
| `ruff check birds tests scripts` | propre | propre |

Écarté : « make slides about the Treaty of Versailles with my notes » reste un veto « own » (les notes de l'utilisateur
mènent ; sans elles dans le message, l'audit ne peut les protéger). Mode sécurisé : aucun drapeau n'existe dans le
harnais ; un déploiement sans `lookup_entity` donne déjà `unavailable` sans appel.

## Tableau 4 — en direct (à faire par le propriétaire, l'endpoint est hors d'atteinte du bac à sable)

```
BIRD_BASE_URL=… .venv/bin/python scripts/grounding_eval.py --levels colibri,hirondelle,faucon --no \
    --label before|after --out docs/measures/research-before-writing-2026-12-02-<arm>-live.json
.venv/bin/python scripts/progressive_eval.py --only 9,10,11,12,13,14,15 --reflexion hirondelle   # ENTITY
.venv/bin/python scripts/progressive_eval.py --reflexion faucon                                  # FIXED inchangé
.venv/bin/python scripts/deck_eval.py --entity                                                   # « powerpoint »
.venv/bin/python scripts/router_eval.py --grounding --base-url …                                # le vrai 4B
```

Cibles : fiche trouvée ≥ 90 % sur GROUND_YES ; années et citations non sourcées laissées : 0 ; recherche montrée avant
la première diapositive : 100 % ; livré (fichier, pas `chat_only`) : 100 % ; « Jean-Marc Dupuis, mon voisin » : aucune
recherche ; p50 du premier slide ≤ +4 s ; `cited_valid` du jeu FIXED sans baisse ; rappel `research` du vrai routeur
≥ 90 % sur les entités nommées (s'il manque avant réentraînement, le noter ; le secours par indice n'est pas crédité au
modèle).

## Écarts au plan et reste à faire

- `research ≠ none` n'implique pas `needs_web` à l'exécution : `Plan.routed` rendrait alors les outils web au
  modèle, ce que HARNESS.md l. 68 interdit sur un tour de fichier. Les étiquettes d'entraînement portent `needs_web`
  vrai ; le harnais fait la recherche.
- `scripts/router_data.py` n'a pas de famille `grounding` : la mesure du sujet est `router_eval.py --grounding`, à
  part de l'exactitude des modules.
- Puces de suite « Ce n'est pas le bon X » / « Approfondir la recherche » et captures 360 px / bureau, clair / sombre
  de la liste avec l'étape de recherche : non faites ici (aucun navigateur ni endpoint dans ce bac à sable).
- Le repli `a2.run` du canevas refait la fiche par son propre chemin (même décision du routeur, mémorisée pour le
  tour ; la fiche Wikipédia est en cache 7 jours), il ne reçoit pas l'objet déjà construit.
