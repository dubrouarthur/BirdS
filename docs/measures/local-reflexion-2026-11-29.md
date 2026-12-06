# Bird local : Mode Réflexion adapté au modèle local (29/11/2026)

Demande : « en mode local, assure-toi que Bird soit sur le mode Auto ou le bon mode de réflexion par rapport à la
taille du modèle ; limite les modes si nécessaire ». Code : `birds/harness/capacity.py` (politique et mesures du
serveur), `birds/web/server.py` (application), `scripts/bird_local.py` (mesure au démarrage),
`birds/web/static/reflexion*.js` (interface). Chiffres : `scripts/local_levels.py`, sortie complète dans
`docs/measures/local-reflexion-2026-11-29.json`.

## Ce qui est mesuré sur le serveur du modèle

- **Contexte**, au démarrage et à chaque reconnexion (au plus toutes les 30 s, depuis `/api/health`, en arrière-plan) :
  vLLM `/v1/models` → `max_model_len` du modèle servi ; sinon llama.cpp `/props` → `default_generation_settings.n_ctx`
  (le contexte réel par emplacement, jamais `n_ctx_train`). Un contexte plus petit appris d'un refus (`llm.py`,
  `context_limit`) l'emporte. Le contexte mesuré borne aussi chaque requête dès le départ (`llm.context_limit`).
- **Débit** : une génération courte (48 jetons, température 0) au démarrage, puis chaque vraie génération d'au moins
  32 jetons ; débit de décodage = (jetons − 1) / (durée − premier jeton) ; médiane des 5 dernières. Reconnexion après
  une panne : mesuré à nouveau.
- Exposé dans `/api/health` (une fois appairé) : `"local_model": {"context", "context_source", "tokens_per_s",
"levels", "agent", "agent_why", "off"}`, et dans `bird_local.local_model` (même objet).

## La table (une seule, calculée à partir des budgets du code)

Contexte nécessaire d'un niveau = invite (système, outils routés, date, demande : `PROMPT_TOKENS`) + un résultat
d'outil à son plafond (`Config.max_result_chars` 6 000 car. / 3,5 = 1 715 jetons) + la réponse précédente
(`max_tokens` 1 536 : une relance la garde) + la génération (`max_tokens` + `Level.think_tokens`) + le brouillon renvoyé
une fois quand le niveau vérifie ou relit (`max_tokens`). Temps = jetons de sortie / débit ≤ `max_seconds` (240 s).

**`PROMPT_TOKENS` mesuré** (`local_levels.py --measure-prompt`) : première invite d'un tour rendue par le harnais pour
les 938 phrases du banc des déclenchements et des cas de réflexion, comptée avec le tokenizer de Bird : p50 1 282,
p95 1 607, max 3 811 (une page web créée dans le canevas, son invite propre). Retenu : le p95 arrondi, 1 600. Rapport
mesuré caractères / jeton : 3,84 sur les invites, 3,64 sur du français rédigé (`answers_fr.json`) ; 3,5 retenu (celui
de `history.py`, prudent).

| Niveau     | Réflexion (jetons) | Contexte nécessaire | Sortie au pire | Débit minimal (240 s) |
| ---------- | ------------------ | ------------------- | -------------- | --------------------- |
| Colibri    | 0                  | 6 387               | 1 536          | 6,4 jetons/s          |
| Hirondelle | 1 064              | 7 451               | 2 600          | 10,8 jetons/s         |
| Faucon     | 2 148              | 10 071              | 5 220          | 21,8 jetons/s         |
| Chouette   | 4 064              | 11 987              | 7 136          | 29,7 jetons/s         |
| Albatros   | 5 898              | 13 821              | 8 970          | 37,4 jetons/s         |

Table recalculée le 06/12/2026 (budgets de réflexion relevés, auto-vérification : docs/HARNESS.md § 26). Hirondelle
relit sa réponse une fois quand le contexte le permet : sur un serveur qui tient Hirondelle mais pas Faucon
(8 192), elle garde sa réflexion et ne relit pas (`reflexion.lean`), donc sa ligne ne compte pas de brouillon renvoyé.

**Mode Agent** (équipe) : Albatros permis, plus le contexte du plus long rédacteur (invite 1 600 + sources d'une tâche
longue `LONG_TOTAL_CAP` 20 000 car. = 5 715 + résumé de la conversation `HISTORY_CAP` 2 000 car. = 572 + une version
avec réflexion `DRAFT_TOKENS` 1 500 + `DRAFT_THINK_TOKENS` 800 = **10 187 jetons**), et un débit **mesuré** d'au moins
2 300 jetons / (`DRAFTS_END_S` 190 − `BRIEF_S` 90) = **23 jetons/s** (Albatros en exige déjà 37,4). Tant que le débit
n'est pas mesuré, l'équipe attend.

Colibri reste toujours permis (le plancher : `llm.py` borne `max_tokens` au contexte) ; « Auto » toujours proposé.

## Les seuils qui en sortent

| Contexte du serveur                         | Niveaux permis (débit ≥ 38 jetons/s) | Mode Agent          |
| ------------------------------------------- | ------------------------------------ | ------------------- |
| 4 096 (installeur, mode minimal)            | Auto, Colibri                        | non                 |
| 8 192 (FP8 sur 8 Go, llama.cpp `-c 8192`)   | Auto, Colibri, Hirondelle            | non                 |
| 12 288                                      | + Faucon, Chouette                   | non                 |
| 16 384 (llama.cpp `-c 16384`, vLLM complet) | les cinq                             | oui (≥ 23 jetons/s) |

Le débit retire à son tour : 30 jetons/s → sans Albatros ; 22 → Colibri, Hirondelle, Faucon ; 12 (processeur seul) →
Colibri, Hirondelle. Écart avec la proposition de départ (< 6 k : Colibri, Hirondelle ; ≥ 32 k pour Albatros) : les
budgets du code donnent 7 451 jetons à Hirondelle (au-dessus de 4 096 et de 6 k) et 13 821 à Albatros (16 k suffit si
le débit suit) ; on garde les chiffres calculés.

## Ce que le serveur applique (source de vérité)

Sans Bird local, rien ne change (aucun `LocalModel` : test `test_without_bird_local_nothing_changes`, banc des
déclenchements identique). Avec Bird local, à chaque tour : niveau non permis ramené au plus proche permis en dessous
(`capacity.within`) ; « Auto » : le schéma de décision n'offre que les niveaux permis, une réponse hors liste (serveur
sans sorties structurées) est ramenée, un seul niveau permis = aucun appel (source « local ») ; Mode Agent forcé à
« off » si l'équipe n'est pas permise ; historique borné : `contexte − (besoin du niveau − max_tokens)`, plancher 512,
plafond `history_tokens` (6 000) ; le plafond d'un message suit.

## Avant / après (simulation, `local_levels.py --simulate`)

Serveur simulé qui tient N jetons ; 20 tours (`REFLEXION_LEVELS` + `REFLEXION_CALC`), un sur deux est une relance avec
deux échanges précédents dont les réponses vont jusqu'à `max_tokens` ; le modèle choisit comme les indices. Une
génération « déborde » quand invite (car. / 3,8) + `max_tokens` demandé dépasse le contexte : le moteur refuse et
`llm.py` redemande moins, donc la réflexion promise est coupée. Générations qui débordent :

| Serveur | Choix    | Avant | Après                          |
| ------- | -------- | ----- | ------------------------------ |
| 4 096   | Auto     | 26/40 | 0/20 (Colibri)                 |
| 4 096   | Chouette | 30/40 | 0/20 (Colibri)                 |
| 4 096   | Albatros | 30/40 | 0/20 (Colibri)                 |
| 8 192   | Auto     | 0/40  | 0/40 (Hirondelle)              |
| 8 192   | Chouette | 10/40 | 0/40 (Hirondelle)              |
| 8 192   | Albatros | 10/40 | 0/40 (Hirondelle)              |
| 16 384  | tous     | 0/40  | 0/40 (inchangé : niveaux tels) |

Lecture franche : la simulation n'ajoute aucun résultat d'outil ; sur 8 192 en « Auto », Faucon et Chouette passaient
encore sans outil ; la politique les retire parce qu'un tour avec une page lue (jusqu'à 1 715 jetons) et une relance ne
tiendrait plus. Non mesuré en réel : la justesse des réponses par niveau sur un vrai serveur 8 k (à faire avec
`reflexion_eval.py --levels --local-levels colibri,hirondelle` et `--calc` sur une carte 8 Go).

## Cas d'évaluation

`router_data.REFLEXION_LOCAL` : les 12 phrases de `REFLEXION_LEVELS` sur un serveur 8 k, niveau attendu ramené au plus
proche permis ; `reflexion_eval.py --levels --local-levels colibri,hirondelle` les joue en réel ; hors ligne,
`test_local_evaluation_cases_stay_within_what_the_server_holds`. Le choix « Auto » du mode en ligne ne change pas
(schéma et invite identiques sans Bird local).

## Interface

En passant sur Bird local, un oiseau non permis cède la place à « Auto » avec une ligne discrète (« Bird local :
réflexion adaptée à votre carte », une fois, retirée quand le curseur s'ouvre), les oiseaux hors de portée sont grisés
(`aria-disabled`), leur raison au survol et dans l'aide lue (`aria-live`) : « Indisponible sur ce modèle local :
contexte 8 k » ou « … : 12 jetons/s » ; le curseur s'arrête au plus haut permis ; la dernière ligne du curseur le
rappelle. Le choix de la personne reste enregistré et revient avec le modèle hébergé. Vu à 360 px et 1 280 px, clair et
sombre, FR et EN (`tests/e2e/local_reflexion.spec.js`) ; un défaut vu à la capture et corrigé : la ligne discrète
couvrait le curseur ouvert juste après la bascule.

## Tests

`tests/test_local_capacity.py` (24), `tests/js/reflexion-local.test.mjs` (4), `tests/e2e/local_reflexion.spec.js`
(4 configurations) ; non-régression : `pytest -q`, `node --test tests/js/*.mjs`, `tests/e2e/reflexion.spec.js`,
`tests/e2e/bird_local.spec.js`, banc des déclenchements 3 550/3 550 avant et après (sorties identiques).
