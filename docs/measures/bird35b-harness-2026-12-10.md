# Bird 35B dans le harnais — mesures avant / après (10/12/2026)

Changement : Bird 35B devient un modèle de premier rang (son gabarit, son identité, la route chat aux outils natifs,
la vision, ses capacités dans l'interface, Bird local). Bird S 4B ne doit pas bouger d'un octet. Mesuré hors ligne,
sans endpoint 35B (il n'en existe pas encore) ; les mesures en direct sont prêtes (§ 3).

## 1. Bird S 4B : inchangé

| Mesure (jeu fixe) | Avant | Après |
|---|---|---|
| Banc des déclenchements (`scripts/trigger_bench.py`) | 33150/33150 | **33150/33150** |
| Prompts du 4B rendus sur le banc d'entraînement (1 369 cas × réflexion on/off, outils compris) | 2 738 rendus, 6 774 143 caractères, sha256 `28e166ee…5ece61a` | **identique octet pour octet** (même somme) |
| `models.tokenizer_for(tok, 4B)` | `tok` | `tok` (le même objet) |
| Fermeture de la réflexion du 4B (`close_reasoning`) | `think + "\n</think>\n\n"` | identique (`'abc\n</think>\n\n'`, `'</think>\n\n'` sans réflexion) |
| Route du 4B | `/v1/completions` | `/v1/completions` (jamais la route chat, jamais d'image) |

Méthode du rendu : `TemplateTokenizer().apply_chat_template` sur chaque cas de `bench.jsonl`, une fois avec l'arbre
`HEAD` (`git archive HEAD birds`), une fois avec le worktree ; somme SHA-256 de la concaténation.

## 2. Bird 35B : ce qui change (hors ligne)

| | Avant | Après |
|---|---|---|
| Gabarit du prompt | celui du 4B (outils et système dans un seul tour, pas de ligne d'effort, `<think>` non ouvert) | le sien (`chat_template_35b.jinja`, sha256 `33d8fe1c…`), celui de son entraînement |
| Identité dans le prompt système | absente | présente une fois (FR/EN) ; 30 cas d'évaluation (`tests/data/identity_35b_eval.jsonl`) |
| Contexte du registre | 1 000 000 | 1 048 576 (sa configuration) ; `BIRD_MODEL_35B_CONTEXT` pour ce qui est servi |
| Images jointes | transcription seulement | envoyées au modèle (`image_url`, 8 / 1 568 px / 5 Mo) en plus de la transcription |
| Outils natifs (`/v1/chat/completions`) | non | route `auto` : chat quand le tour porte des images, repli `raw` mémorisé sur refus |
| Bird local | « En ligne uniquement » | installable (48 Go+ Q4_K_M, 72 Go+ Q8_0), vision `--mmproj` |
| Interface | aucune capacité affichée | indices de capacités, bouton Réflexion selon le modèle, refus clair d'une image |

Prompts prêts pour la mesure en direct (`scripts/model_bench.py --dry-run`) : Bird 35B 1 407 (banc 1 369, identité
30, vision 8) ; Bird S 4B 1 399 (pas de vision : il ne lit pas les pixels).

Relâchement des béquilles du 4B : le profil `LOOSE` du 35B (routeur `model`, budgets d'étapes, d'appels et de
résultats, contexte, `think_scale` 2,0…) était déjà dans le registre ; ce passage y ajoute les budgets d'historique
et de sortie tirés du registre côté Bird local (`build_server_backend`) et le contexte réellement servi. Aucun
interrupteur de `LOOSE` n'est gardé sans mesure en direct : à faire dès que l'endpoint existe (§ 3).

## 3. À mesurer en direct (endpoint 35B requis)

```sh
.venv/bin/python -I scripts/model_bench.py --profile bird-s-4b --base-url "$BIRD_BASE_URL" --bench bench.jsonl --out out/bench_4b.json
.venv/bin/python -I scripts/model_bench.py --profile bird-35b --base-url "$BIRD_MODEL_35B_BASE_URL" --bench bench.jsonl --out out/bench_35b.json
.venv/bin/python -I scripts/model_bench.py --compare out/bench_4b.json out/bench_35b.json
.venv/bin/python -I scripts/router_eval.py --base-url "$BIRD_MODEL_35B_BASE_URL" --model bird-35b --mode model
```

Puis les interrupteurs de `LOOSE` un par un (docs/MODELS.md § 6), la route chat sur le vrai serveur (vLLM avec
`--enable-auto-tool-choice` et l'analyseur d'appels, `llama-server --jinja`, TGI), et la vision (`evals/vision`).
