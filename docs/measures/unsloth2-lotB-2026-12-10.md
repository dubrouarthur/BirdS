# Lot B : le contexte réel de Bird 35B Fast, et une jauge qui le montre — mesures du 10/12/2026

Deux changements, mesurés avant / après sur un jeu fixe, hors ligne (aucun point de terminaison appelé) :

- **B1. Le budget d'historique tient dans le contexte servi.** Quand le déploiement dit le contexte de son moteur
  (`BIRD_MODEL_35B_FAST_CONTEXT`, llama-server `-c 32768` pour Fast), `models_web.build_extra` :
  - mesure le message système que l'agent envoie à chaque étape (persona, identité, **catalogue complet des 35 outils**),
    rendu avec le gabarit du modèle (`models_web.system_tokens`) ;
  - ajuste l'historique : `min(48 000, contexte − système − max_tokens − marge)` (`models.fit_history`, marge 2 048 jetons
    pour le message du tour, la note et les faits des tours résumés, la ligne de date ; plafond d'un message = moitié) ;
  - fixe `llm.context_limit` dès le départ : plus de requête refusée pour apprendre la limite.
  - Sans `BIRD_MODEL_35B_FAST_CONTEXT`, le sélecteur n'affiche plus « Contexte 1 M » (la fenêtre d'entraînement) : il
    affiche le contexte servi quand il est dit, sinon rien (`models.capabilities`).
- **B2. Jauge « Conversation longue »**, à côté du bouton Envoyer, **seulement à partir de 60 %** du budget
  d'historique (`history_tokens_est / budget` de l'événement `usage`, déjà envoyé par le serveur). Anneau + part en
  chiffres (« 72 % », masquée sur téléphone), `role="meter"` avec `aria-valuenow` / `aria-valuetext`, bouton
  transparent qui ouvre la note de contexte (même panneau que « Contexte résumé »). Rien en dessous de 60 %.

## Jeu fixe et commande

`evals/compaction/long_chats.json` (8 conversations, 5 FR / 3 EN, 24 tours, celles de `compaction-2026-12-10.md`),
rejouées **tour par tour** (chaque tour comme le plus récent, un sur deux, le dernier toujours, puis la première
question de rappel) par le vrai chemin de la première étape de l'agent : `prepare_turn` (fenêtre d'historique) →
gabarit du modèle avec le catalogue d'outils (`birds.render.prompt`) → `CompletionsClient.generate` contre un **faux
serveur à 32 768 jetons** qui compte le prompt avec le **tokenizer du modèle** et refuse comme vLLM toute requête dont
prompt + `max_tokens` dépasse le contexte. Un client par bras, partagé par les 8 conversations (comme un processus).

Deux versions du jeu : **telles quelles** (≈ 8 300 jetons chacune, 13 tours rejoués par conversation, rappel compris) et **allongées** (chaque
conversation suivie des 22 tours ordinaires des 7 autres : 178 tours, ≈ 60 000 jetons, 90 tours rejoués par conversation),
pour que l'historique dépasse le contexte servi comme dans une vraie longue session.

```
PYTHONPATH=<tokenizers> .venv/bin/python scripts/context_fit_eval.py --every 2 --json docs/measures/unsloth2-lotB-2026-12-10.json
```

Message système mesuré (tokenizer du modèle) : **7 666 jetons** FR, 7 610 EN, pour 28 049 caractères (3,66
caractères par jeton). Estimation de Bird au démarrage (caractères / 3,5) : **8 015 jetons** (prudente, +4,6 %).
Budget d'historique ajusté : 32 768 − 8 015 − 8 192 − 2 048 = **14 513 jetons** (au lieu de 48 000).

## B1. Résultats

| Jeu | Bras | Tours | Requêtes | Refus (nouvelle tentative) | `context_full` | Réponses avec 8 192 jetons de marge | Marge min. | Prompt max. |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| telles quelles | avant | 104 | 104 | 0 | 0 | 104/104 | 8 192 | 15 012 |
| telles quelles | **après** | 104 | 104 | **0** | **0** | 104/104 | 8 192 | 15 012 |
| allongées | avant | 720 | 729 | **278** | **269** | 241/720 | 64 | 45 696 |
| allongées | **après** | 720 | 720 | **0** | **0** | **720/720** | 8 192 | 19 743 |

- Telles quelles, les 8 conversations tiennent déjà dans 32 768 jetons (≈ 15 000 au plus) : aucun changement, comme
  attendu.
- Allongées, **avant** : 37 % des tours (269/720) échouent en `context_full` (« la conversation remplit le contexte »),
  278 requêtes refusées puis renvoyées, et parmi les réponses obtenues, 210 ont une marge réduite (jusqu'à 64 jetons :
  réponse coupée). La compaction ne démarrait qu'à 48 000 jetons d'historique, au-delà des 32 768 servis.
- **Après** : 0 refus, 0 `context_full`, chaque réponse garde ses 8 192 jetons ; le prompt le plus long fait 19 743
  jetons (60 % du contexte), la compaction démarre à temps.
- Variante essayée et **non gardée** : fixer aussi `llm.chars_per_token = 3,5` au démarrage. Résultat identique à
  l'après (0 / 0 / 720 sur 720) : le client recalcule ce ratio dès la première réponse (`usage.prompt_tokens`). Retirée.

**Contrôle en direct (Bird 35B Fast, servi à 32 768 jetons, en série, 4 requêtes par bras)** : 2 conversations
allongées (`voyage_lisbonne` FR, `garden_en` EN), leurs 2 premières questions de rappel posées comme tour le plus récent,
par le vrai `build_extra` (script : `scripts/context_fit_eval.py` pour le jeu, une requête `generate` de 8 192 jetons).

| Bras | Requêtes acceptées | `context_full` | Prompt réel (`prompt_tokens`) | Durée |
|---|---:|---:|---:|---:|
| avant (budget 48 000, contexte non dit) | 0/4 | **4/4** | — (≈ 164 000 caractères) | 0,1 s (refus) |
| **après** (`BIRD_MODEL_35B_FAST_CONTEXT=32768`) | **4/4** | **0/4** | 13 547 – 14 075 | 0,4 – 2,5 s |

Avant, le serveur réel refuse chaque requête : l'utilisateur voit « la conversation remplit le contexte ». Après, les
4 reçoivent une réponse. Le rappel des faits des tours 1-2 dans ces conversations de 178 tours est **0/4** dans ce
contrôle, qui n'appelle pas l'étape « faits des tours résumés » (`history_facts`, un appel au modèle par bloc résumé,
plus de 150 tours ici) : seule la note extractive suit. 3/4 réponses disent que l'information manque plutôt que de l'inventer ;
la 4ᵉ (« What must stay out of every plan? ») répond à côté, par une généralité. La justesse avec les faits reste celle de `compaction-2026-12-10.md` (15/16 à 6 000 et
2 000 jetons d'historique, des budgets plus serrés que les 14 513 d'ici) ; elle n'est pas remesurée ici (jeu court
demandé). Ratio mesuré sur le serveur : 4,13 caractères par jeton sur le prompt entier (système et outils compris).

**À faire côté déploiement** : définir `BIRD_MODEL_35B_FAST_CONTEXT=32768` en production. Sans lui, Fast garde
l'ancien comportement (budget 48 000, limite apprise au premier refus) et le sélecteur n'affiche plus de contexte.

## B2. Jauge : estimation contre tokenizer

| Jeu | Mesures (historique ≥ 500 jetons) | Écart moyen | Écart max. | FR | EN | Dans ± 10 % |
|---|---:|---:|---:|---:|---:|---:|
| telles quelles | 96 | +27,4 % | +32,4 % | +25,0 % | +31,4 % | 0/96 |
| allongées (après) | 712 | +27,0 % | +32,4 % | +26,7 % | +27,4 % | 0/712 |

**Cible ± 10 % non atteinte.** L'estimation (`history.tokens` : caractères / 3,5 + 4 par message) **surestime**
toujours, de 25 à 32 % : le tokenizer de ce modèle compte ≈ 4,4 caractères par jeton sur la prose de ces conversations.
Ce que la jauge affiche reste juste pour son usage : la **part du budget**, car le budget et l'historique sont comptés
avec la même estimation ; la coupe a lieu exactement quand la jauge passe 100 %. L'erreur est du côté prudent (le
contexte n'est jamais dépassé), et coûte ≈ 27 % d'historique réel en moins dans le budget ajusté.

Correction proposée (hors des fichiers de ce lot : `birds/harness/history.py`) : un ratio caractères / jeton par modèle
(4,4 mesuré ici pour le 35B, à vérifier sur du code et des tableaux, plus denses), puis rejouer ce banc : cible ± 10 % et
≈ +3 900 jetons d'historique réel à budget de contexte égal.

## B2. Interface

- Tests JS purs (`tests/js/context-note.test.mjs`) aux bornes **0, 59, 60, 100 et 120 %** (rien sous 60 %, 60 → 60,
  100 → 100, 120 → plafonné à 100), valeurs absentes ou absurdes, libellés FR / EN (« seront résumés » avant la coupe,
  « sont résumés » après), parité des clés. `node --test tests/js/*.test.mjs` : **977/977**.
- Captures regardées, 8 vues (FR / EN × 1 440 px / 360 px × clair / sombre), jauge fermée et note ouverte :
  `docs/screenshots/context-meter-*.png` (`scripts/compaction_demo.py` + `scripts/context_meter_shot.js`). Contrôles :
  rien après 2 tours (≈ 37 %), anneau au 3ᵉ (72-75 %), `aria-valuenow` 60-100, `aria-valuetext` avec « % », cible
  ≥ 32 × 32 px (40 px sur téléphone), note dans l'écran et **vue** (point central = la note), pas de défilement
  horizontal, Échap ferme, aucune requête tierce : **136/136**.
- **axe-core 4.10.2 : 0 violation** sur la jauge et sa note, fermée et ouverte, dans les 8 vues. (Sur le compositeur
  entier, axe signale `aria-allowed-role` sur `#composer-input` — `role="combobox"` d'un `textarea` — qui existait
  avant ce lot.)
- Corrigé en regardant les captures : (1) la note, d'abord en `position: absolute`, était coupée par le dock qui défile :
  elle est maintenant fixe et placée au-dessus du compositeur (comme le menu Réflexion) ; (2) un anneau seul à côté
  d'Envoyer se lisait comme « chargement » : la part en chiffres l'accompagne sur ordinateur.

## Vérifications

- `pytest -q` ciblé (`test_models`, `test_bird35b`, `test_context_limit`, `test_energy_35b`, `test_web`,
  `test_compaction*`) : 229 passés ; complet : voir le rapport du lot.
- `ruff check birds tests scripts` : propre.
- `scripts/trigger_bench.py` : **36 397/36 397**, sans régression.
