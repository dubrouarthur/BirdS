# Environnement de service et échantillonnage de Bird 35B (audit du 11/12/2026)

> **Document interne.** Il nomme la famille du modèle de base, le moteur, la quantification et le serveur. Aucun de
> ces détails ne va dans un texte visible par les utilisateurs (règle de `CLAUDE.md` : jamais le modèle de base, jamais
> le matériel, jamais où le modèle tourne).

Statuts : **vérifié en réel** = mesuré aujourd'hui sur l'endpoint `bird-35b-fast` ou exécuté sur le code du dépôt ;
**à confirmer** = lu dans une source (doc, code tiers) ou déduit, pas mesuré de bout en bout.

Fichiers de preuve (même dossier) : `props.json`, `models.json`, `slots.json`, `chat_template.jinja`,
`live_results.json` (A, B, C, D, G), `live2_E.json`, `live2_E_think.json`, `live2_F_*.json`, `F_*.py.txt`,
`live3_results.json`, scripts `live.py`, `live2.py`, `live3.py`.

## 0. L'essentiel

1. **Le serveur et le modèle sont sains.** Appels d'outils natifs fiables (39 valides sur 40 sans réflexion, 18 sur 20
   avec ; les 3 « écarts » sont un `read_file` avant un `edit_file`, ce qui est le bon réflexe), appels parallèles,
   coupure de la réflexion, sorties structurées, fichier de 530 à 620 lignes écrit d'un seul appel `write_file` avec
   un JSON complet qui compile, à 150-182 jetons/s. Le problème de qualité ne vient pas de l'endpoint.
2. **Trois réglages côté Bird contredisent ce que le modèle attend :**
   - le profil `bird-35b` part par défaut sur la route brute `/v1/completions`, où ce serveur n'imprime pas
     `</think>` : réflexion et réponse arrivent collées (vérifié : « 391391 ») ;
   - hors Canevas code, les générations sans réflexion partent avec `presence_penalty 1.5`, y compris quand le modèle
     écrit du code dans un appel d'outil (vu en direct dans `/slots` sur une requête du harnais) ; pour cette famille,
     Unsloth recommande 1.0 / 0.95 / 20 et pénalité 0 ;
   - le profil d'autonomie est dimensionné pour 1 M de jetons alors que le serveur en sert 32 768.
3. **Le serveur n'a qu'un seul slot.** Toute requête attend la fin de la précédente (mesuré). Une page de 30 s bloque
   routeur, autres utilisateurs et évaluations.
4. **Un appel d'outil coupé par `max_tokens` est perdu côté Bird** (argument `_raw`, pas de reprise), là où qwen-code
   relance avec un plafond plus haut puis continue.

## 1. qwen.ai/qwencode et la documentation de qwen-code

**`https://qwen.ai/qwencode` n'a pas pu être lu** : l'hôte `qwen.ai` n'est pas dans la liste réseau autorisée de la
session (`getaddrinfo ENOTFOUND`). Il faut l'autoriser dans les réglages réseau pour le lire ; je n'ai pas cherché
ailleurs. Ce qui suit vient du dépôt local `ref/qwen-code` (docs et code, lus comme des données).

| Sujet | Ce que fait qwen-code | Source |
|---|---|---|
| Fournisseurs | Tout serveur compatible OpenAI (vLLM, Ollama, LM Studio…) avec `baseUrl`, `envKey`, `generationConfig` par modèle | `docs/users/configuration/model-providers.md:589-668` |
| Fenêtre | Déduite de l'identifiant du modèle ; **à épingler** (`contextWindowSize`) quand le serveur sert moins. Défaut 200 000 ; famille Qwen3.x : 1 M | même fichier `:392-393`, `:693-707` ; `packages/core/src/core/tokenLimits.ts:17,283` |
| Sortie | Défaut 32 000 jetons, 64 000 pour Qwen3.x. Si la réponse est coupée : une relance à 64 000, puis jusqu'à 3 reprises « Resume directly… » | `tokenLimits.ts:18,25,368` ; `docs/users/configuration/settings.md:271-277` |
| Échantillonnage | **Aucune température imposée** : `samplingParams` n'est envoyé que s'il est défini, sinon les défauts du serveur s'appliquent | `core/openaiContentGenerator/pipeline.ts:2298` ; `model-providers.md:335-338` |
| Réflexion | Sur serveur local : `chat_template_kwargs.enable_thinking` (profil `qwen-chat-template`) ; un `enable_thinking` au premier niveau n'est pas lu par ces serveurs | `model-providers.md:709-718` ; `pipeline.ts:196` |
| Réflexion entre appels d'outils | `reasoning_content` est renvoyé dans l'historique ; `preserve_thinking: true` toujours posé sur DashScope | `core/openaiContentGenerator/converter.ts:600,754` ; `provider/dashscope.ts:381-413` |
| Format des appels d'outils | Outils natifs (`tools`) à chaque requête ; le serveur doit avoir son analyseur d'outils et de réflexion (vLLM : `--enable-auto-tool-choice`, `--tool-call-parser qwen3_xml`, `--reasoning-parser qwen3`). Repli XML côté client si le serveur laisse `<function=…>` dans le texte | `model-providers.md:713-718` ; étude `audit:qwen-core` (`core/xml-tool-call-fallback.ts`) |
| Résultats d'outils | `toolResultContent` : `parts` (défaut) ou `string` pour les gabarits anciens | `settings.md:281` |
| Compaction | Automatique à 85 % de la fenêtre ; vieux résultats d'outils vidés, les 5 derniers gardés | `settings.md:387` ; étude `audit:qwen-core` |
| Limites de tour | 100 tours de modèle par message ; `maxToolCallsPerTurn`, `maxSessionTurns`, `sessionTokenLimit` optionnels | `settings.md:206-222` ; `core/client.ts:264` |
| Modes d'approbation | Plan (lecture seule), Ask Permissions, Auto-Edit, **Auto** (défaut : un classifieur approuve), YOLO | `docs/users/features/approval-mode.md:1-25` |
| Sous-agents | Boucle neuve, prompt système et sous-ensemble d'outils propres, contexte séparé ; seul le texte final remonte | `docs/users/features/sub-agents.md:1-14` |
| Skills | Dossier avec `SKILL.md`, chargé par le modèle quand c'est pertinent | `docs/users/features/skills.md:1-14` |
| Mémoire | `QWEN.md` (instructions relues à chaque session), auto-mémoire, recherche externe optionnelle | `docs/users/features/memory.md:1-16` |
| Bac à sable | Linux : bubblewrap, `filesystem: workspace-write`, `network: closed` ; macOS Seatbelt ; Docker/Podman | `docs/users/features/sandbox.md:5-30` |
| Web Shell | `qwen serve` : démon HTTP + SSE qui sert une interface web sur la même origine, flux reprenable (`Last-Event-ID`), transcriptions paginées, permissions partagées entre clients | `docs/users/qwen-serve.md:1-12` |

Ce qu'il faut en retenir pour Bird : qwen-code **ne corrige pas le modèle par l'échantillonnage**. Il laisse les
défauts du serveur, donne beaucoup de place de sortie (32 000 à 64 000), garde la réflexion entre les appels d'outils,
épingle la fenêtre réelle, et traite la coupure comme un cas normal (relance puis reprise).

## 2. Unsloth

Clone réussi : `ref/unsloth`, commit `2fb3ef0` du 11/12/2026.

**Ce qu'Unsloth fournit.** Trois produits dans un dépôt : la bibliothèque de fine-tuning (`unsloth/`, export GGUF dans
`unsloth/save.py:3033`), Unsloth Studio (`studio/`, interface web + serveur qui pilote `llama-server`, vLLM ou
SGLang), et `unsloth start` (`unsloth_cli/commands/start.py`) qui branche Claude Code, Codex, OpenCode, Hermes, etc.
sur un modèle local. Ce n'est pas un harnais d'agent meilleur que les autres : c'est une couche de service qui
**enlève les erreurs de configuration** entre le modèle et l'agent.

**Ce qui explique le bon comportement des agents servis avec Unsloth :**

| Levier | Détail | Source |
|---|---|---|
| Échantillonnage par famille | Table de défauts par famille de modèles. **`qwen4` : température 1.0, top_p 0.95, top_k 20, min_p 0.0, repetition_penalty 1.0, presence_penalty 0.0.** Les familles `qwen3.5/3.6/3.8` gardent 0.7 / 0.8 / 20 / presence 1.5 ; `qwen3-coder` : 0.7 / 0.8 / 20 sans pénalité | `studio/backend/assets/configs/inference_defaults.json:18-58` |
| Gabarit du modèle, non remplacé | `--jinja` toujours ; analyseurs natifs choisis d'après la syntaxe du gabarit ; « Unsloth does not replace the template » | `studio/backend/core/inference/llama_cpp.py:38717-38718` ; `studio/INFERENCE_ENGINES.md:46-51` |
| Réflexion pilotée par le gabarit | `enable_thinking` passe par `--reasoning on/off`, le reste par `--chat-template-kwargs` ; `preserve_thinking` activé par défaut pour les modèles `qwen3.8` et `qwen4` quand le gabarit le connaît | `llama_cpp.py:10215-10226`, `:3507-3508`, `:3713-3717` |
| Pas de glissement de contexte | `--no-context-shift` : erreur franche à `n_ctx` au lieu d'une rotation silencieuse du cache qui fait perdre le début du prompt | `llama_cpp.py:38309-38314` |
| Place de sortie | `--max-tokens` de l'agent : un quart de la fenêtre, jusqu'à 32 000, plafonné à la moitié | `unsloth_cli/commands/start.py:452-461` |
| Fenêtre minimale par agent | Prompt de départ de Claude Code mesuré à ~16 000 jetons ; planchers de fenêtre par agent (16 384 à 65 536) ; mode `--lean` (4 outils, ~4 000 jetons) pour les petites fenêtres | `start.py:86-100`, `README.md:108-115` |
| Slots et cache | `--parallel` avec `--kv-unified` dès qu'il y a plusieurs slots ; `--cache-ram` ; une note mesurée : un client qui se reconnecte reçoit un autre slot sans préfixe en cache et tout le prompt est retraité | `llama_cpp.py:8940-8946`, `:14041` ; `start.py:65` |
| Réparation des appels d'outils | `tool_healing.py` (1 957 lignes) : récupère les appels mal balisés (`<tool_call>`, `<function=…>`), sans jamais promouvoir un appel nu vers un outil d'exécution | `studio/backend/core/tool_healing.py:1-60` |
| Quantification | Les GGUF « UD » (dynamiques, calibrés par imatrix) sont publiés sur le hub ; le code d'export local fait du `q4_k_m` classique. Le dépôt ne contient pas la recette des UD | `unsloth/save.py:244` ; noms `UD-Q4_K_XL` dans `unsloth_cli/tests/` |

Lecture honnête : aucun de ces points n'est une astuce d'agent. C'est le bon gabarit, les réglages du fabricant, une
fenêtre connue de l'agent, de la place de sortie et un cache de préfixe qui tient. Le gain de la quantification
dynamique par rapport à notre Q4_K_M n'est **pas mesuré** ici.

## 3. Notre endpoint, mesuré

Base : `…endpoints.huggingface.cloud`, modèle `bird-35b-fast`, llama.cpp build `b13151-f7c9e791e`.

### 3.1 Ce que le serveur déclare (`/props`, `/v1/models`, `/slots`)

| Élément | Valeur |
|---|---|
| Fichier | `bird-35b-v3-Q4_K_M.gguf`, 36,07 Go, vocabulaire 248 320 |
| Fenêtre | `n_ctx` 32 768 ; `n_ctx_train` 1 048 576 |
| **Slots** | **`total_slots` 1** |
| Défauts d'échantillonnage | température 1.0, top_k 20, top_p 0.95, **min_p 0.05**, repeat_penalty 1.0, presence_penalty 0 |
| Gabarit | « Qwen4 Jinja chat template » ; capacités : outils, appels parallèles, `preserve_reasoning`, efforts `low` / `high` / `xhigh` (rejette `minimal`, `medium`, `max`) |
| Modalités | vision et vidéo oui, audio non |
| Exposition | `endpoint_slots: true`, `endpoint_metrics: true`, `ui: true` |

Le gabarit servi est **identique** à `birds/harness/chat_template_35b.jinja` aux fins de ligne près (le fichier du
dépôt est en CRLF, 228 octets de plus pour 228 lignes ; contenu égal une fois normalisé).

`/slots` répond sans restriction et montre en direct les paramètres des requêtes des autres appelants. J'y ai vu
deux requêtes qui ne sont pas les miennes : l'une à 10 811 jetons de prompt, `max_tokens` 16 384, température 1.0 ;
l'autre à 5 162 jetons de prompt, `max_tokens` 8 192, **température 0.7, top_p 0.8, presence_penalty 1.5, format
`peg-native`** (donc avec outils), déjà 4 477 jetons écrits. C'est le profil « plain » de Bird en train d'écrire un
long contenu.

### 3.2 Tests en réel (séquentiels)

| Test | Résultat | Statut |
|---|---|---|
| Appels d'outils parallèles | 3 appels `get_weather` en une génération (défaut et `parallel_tool_calls: true`) ; 1 seul avec `false` | vérifié en réel |
| `enable_thinking: false` par `chat_template_kwargs` | 0 caractère de réflexion ; le prompt finit par `<think></think>` | vérifié en réel |
| `reasoning_effort` | `low`, `high`, `xhigh` acceptés ; `off` accepté avec `enable_thinking: false` ; **`medium` → HTTP 500** (exception du gabarit) | vérifié en réel |
| Réflexion renvoyée | `/apply-template` : le `reasoning_content` des messages assistant est réécrit dans le prompt, tours passés compris, par défaut et avec `preserve_thinking: true` ; avec `false`, seule la réflexion depuis la dernière question reste | vérifié en réel |
| `response_format` `json_schema` | JSON conforme au schéma, sans et avec réflexion (la réflexion reste à part). **Refusé avec `tools`** : HTTP 400 « Cannot use response_format or json_schema with tools » | vérifié en réel |
| `json_object` | JSON valide mais forme libre | vérifié en réel |
| Route brute `/v1/completions` | Prompt rendu par le gabarit, réflexion ouverte : texte reçu « 391391 », **sans `</think>`** (jeton spécial non imprimé) | vérifié en réel |
| Débit | 137 à 185 jetons/s en écriture ; prompt à froid ~8 900 jetons/s (7 013 jetons en 0,79 s) | vérifié en réel |
| Cache de préfixe | Séquence A, A, B, A sur un prompt de 7 013 jetons : 7 009 jetons repris du cache au 2e **et** au 4e appel (le cache survit à une requête intercalée) | vérifié en réel |
| Concurrence | Une requête courte lancée 1 s après une longue attend la fin de la longue : 2,93 s pour 2 jetons (10 ms de génération) | vérifié en réel |

**Fiabilité des appels d'outils**, schéma de 6 outils (`read_file`, `write_file`, `edit_file`, `run_command`,
`web_search`, `get_weather`), 10 demandes par réglage :

| Réglage | Réflexion | Appels valides | Remarque |
|---|---|---|---|
| température 0 | non | 10 / 10 | |
| 0.6, top_p 0.95, top_k 20 (profil « code » de Bird) | non | 10 / 10 | |
| 1.0, top_p 0.95, top_k 20 (profil « thinking ») | non | 10 / 10 | |
| 0.7, top_p 0.8, presence 1.5 (profil « plain ») | non | 9 / 10 | l'écart : `read_file` avant un renommage |
| 0.6, top_p 0.95 | oui (high) | 9 / 10 | même écart |
| 1.0, top_p 0.95 | oui (high) | 9 / 10 | même écart |

JSON des arguments toujours valide, aucun balisage d'outil dans le texte, 0,6 à 0,9 s par appel. Les trois écarts
sont un comportement d'agent correct (lire avant de modifier), pas une erreur.

**Sortie longue** : « écris `inventory.py`, environ 900 lignes » par un appel `write_file`, en flux.

| Réglage | `max_tokens` | Fin | Jetons | Lignes | JSON complet | Compile | Durée | Débit |
|---|---|---|---|---|---|---|---|---|
| 0.6 / 0.95, sans réflexion | 16 384 | `tool_calls` | 5 633 | 618 | oui | oui | 31,2 s | 181,5 j/s |
| 0.7 / 0.8 / presence 1.5, sans réflexion | 8 192 | `tool_calls` | 5 205 | 532 | oui | oui | 35,2 s | 149,8 j/s |
| 1.0 / 0.95, réflexion high | 16 384 | `tool_calls` | 4 999 | 563 | oui | oui | 28,3 s | 181,7 j/s |

Lecture : aucune coupure, aucun raccourci « … ». Le modèle s'arrête de lui-même vers 530-620 lignes au lieu de 900.
Avec `presence_penalty 1.5` le fichier est le plus court et le débit baisse de 17 % ; un seul essai par réglage, donc
indicatif seulement.

**Appel coupé** (`max_tokens` 1 200) : `finish_reason: length`, arguments JSON incomplets, en flux comme hors flux
(le serveur rend quand même l'appel partiel dans `tool_calls`).

## 4. Ce que Bird envoie, et les écarts

| # | Écart | Preuve | Effet pour la personne | Statut |
|---|---|---|---|---|
| 1 | **Route brute par défaut sur le profil `bird-35b`.** `route="auto"` = `/v1/completions` sauf image. Seul `bird-35b-fast` est en `route="chat"`. Brancher cet endpoint par `BIRD_MODEL_35B_BASE_URL` (ce que décrit `docs/MODELS.md` § 1) sans `BIRD_MODEL_35B_ROUTE=chat` retombe sur la route où `</think>` manque | `birds/harness/models.py:312` et `:354` ; test G « 391391 » | Réflexion et réponse collées : la réponse (une page, un patch) est lue comme de la réflexion puis redemandée en version plus faible (c'est le commentaire même de `models.py:350-353`) | route brute cassée : vérifié en réel ; variable réellement posée en production : à confirmer |
| 2 | **`presence_penalty 1.5` sur tout ce qui n'est pas un tour Canevas code.** Le profil « code » n'est choisi que si `cfg.sampling_task == "code"`, posé uniquement pour `kind == "code"` du Canevas. Un tour de chat sans réflexion qui écrit un fichier, un script ou une page par outil part en « plain » | `models.py:298-300` ; `birds/harness/agent.py:2513-2514` ; `birds/canvas/turn.py:2058` ; `/slots` observé | Code plus court et moins régulier (le commentaire `models.py:295-297` le dit déjà : page « à moitié de la longueur », une fois un bloc vide) | envoi : vérifié en réel ; ampleur de la dégradation : à confirmer (n = 1) |
| 3 | **Profil « plain » d'une autre génération de modèles.** 0.7 / 0.8 / 20 / 1.5 est la recommandation des familles 3.5 à 3.8 ; pour la famille du gabarit servi, Unsloth donne 1.0 / 0.95 / 20, presence 0, min_p 0. Les défauts du serveur (1.0 / 0.95 / 20) concordent | `inference_defaults.json:18-25` ; `props.json` | Réponses hors réflexion échantillonnées hors des réglages du fabricant | à confirmer (source tierce, pas la fiche du modèle) |
| 4 | **`min_p` jamais envoyé** : le défaut serveur 0.05 s'applique à toutes les générations. Le bras `sampling` envoie `min_p: 0` et `repetition_penalty`, nom que llama.cpp ne connaît pas (`repeat_penalty`) | `birds/harness/codearms.py:48` ; `/slots` (`min_p` 0.05 sur les requêtes du harnais) | Faible ; écart avec la recommandation min_p 0 | vérifié en réel (envoi) ; effet : à confirmer |
| 5 | **Autonomie taillée pour 1 M de jetons sur une fenêtre de 32 768.** `max_context_chars` 160 000 (~45 000 à 53 000 jetons, plus que la fenêtre entière), `max_result_chars` 24 000 (~8 000 jetons par résultat), `history_tokens` 48 000, `code_tokens` 16 384 (la moitié de la fenêtre), prompt système + outils observé à 5 000-10 800 jetons | `models.py:91-118`, `:287-289` ; `/slots` | Dès le 3e ou 4e résultat d'outil, la réflexion ancienne est rognée puis les résultats coupés ; la place de sortie est réduite en silence (`llm.py:514-520`) : le modèle « oublie » et n'itère plus | chiffres : vérifié ; effet dans un tour réel : à confirmer |
| 6 | **Appel d'outil coupé = travail perdu.** `chatroute.call_text` transforme des arguments JSON incomplets en `{"_raw": …}` ; la reprise (`_continue_call`) n'a lieu que s'il n'y a **aucun** appel analysé, or ici il y en a un | `birds/harness/chatroute.py:28-36` ; `agent.py:3519-3521` ; simulation exécutée + test « appel coupé » | Le fichier ou la page en cours d'écriture disparaît ; le modèle reçoit une erreur de validation et recommence ou abandonne | vérifié (serveur en réel, conversion exécutée sur le code) |
| 7 | **Aller-retour JSON → texte balisé → analyse, avec pertes.** Les arguments natifs sont réécrits en `<parameter=…>` puis relus : un contenu contenant `</parameter>` est tronqué sans erreur (`'\n<p>see '` au lieu du fichier entier) ; un contenu qui est du JSON devient un objet puis est reformaté (indentation réécrite) | `chatroute.py:37-41` ; `birds/parse.py:35-42` ; `birds/harness/coerce.py:103-108` ; simulation exécutée | Fichier écrit différent de ce que le modèle a produit (rare pour `</parameter>`, systématique pour les `.json`) | vérifié sur le code |
| 8 | **`response_format` + `tools` refusé par le serveur.** | test D | Toute sortie structurée doit partir sans `tools` | vérifié en réel |
| 9 | **Un seul slot, budget routeur de 6 s.** Une génération longue en cours fait attendre l'appel routeur au-delà de son budget | `models.py:94` ; test de concurrence | Sous charge, le choix des modules retombe sur les règles écrites ; les autres personnes attendent | attente : vérifié en réel ; repli du routeur : à confirmer |
| 10 | **`reasoning_effort: "medium"` → HTTP 500.** Bird n'envoie que `low` / `high` / `xhigh` / `off` | test B ; `models.py:290-293` | Aucun aujourd'hui ; piège pour tout nouveau niveau ou client externe | vérifié en réel |
| 11 | `skip_special_tokens: false` et `cache_salt` sont des champs vLLM, ignorés ici | `chatroute.py:224-226` | Aucun | à confirmer |
| 12 | `/slots`, `/metrics` et l'interface web du serveur sont ouverts sur l'endpoint | `props.json` ; `/slots` lu | Fuite de métadonnées d'usage (tailles de prompt, réglages) vers quiconque atteint l'endpoint | vérifié en réel pour `/slots` |

Ce qui concorde déjà : gabarit identique, `chat_template_kwargs` honorés, niveaux d'effort valides, `reasoning_content`
renvoyé entre les étapes d'outils (`agent.py:3585` et suivantes ; `chatroute.py:163-164`), route chat par défaut sur
`bird-35b-fast`, fenêtre lue sur `/props` (`birds/harness/capacity.py:164`).

## 5. Réglages proposés, par priorité

### 5.1 Harnais

| Priorité | Réglage | Statut |
|---|---|---|
| 1 | Sur ce serveur, toujours la route chat : `BIRD_MODEL_35B_ROUTE=chat`, ou mieux, bascule automatique quand `/v1/models` dit `owned_by: llamacpp` (le test existe déjà : `birds/web/local.py:415`) | vérifié en réel (la route brute perd `</think>`) |
| 2 | Supprimer `presence_penalty 1.5` de toute génération qui peut écrire du code ou appeler un outil : aligner « plain » sur 1.0 / 0.95 / 20 / presence 0, ou au minimum utiliser le profil « code » dès que des outils d'écriture ou d'exécution sont offerts. À mesurer avant / après sur le banc | envoi vérifié en réel ; gain à confirmer |
| 3 | Reprendre un appel d'outil coupé : sur `finish_reason: length` avec arguments incomplets, relancer une fois avec un `max_tokens` plus haut, puis continuer ; ne jamais exécuter ni valider un `_raw` (modèle qwen-code : relance à 64 000 puis 3 reprises) | défaut vérifié ; correctif à confirmer |
| 4 | Redimensionner le profil pour la fenêtre servie : budgets en fraction de `served_context` (résultat d'outil ≤ ~4 000 jetons, total des résultats ≤ ~40 % de la fenêtre, sortie = quart de la fenêtre et au plus la moitié, comme Unsloth), compaction à 85 % (vieux résultats vidés, 5 derniers gardés, comme qwen-code) | chiffres vérifiés ; valeurs cibles à confirmer |
| 5 | Lire les arguments natifs tels que le serveur les donne (dictionnaire JSON) au lieu de l'aller-retour par texte balisé | pertes vérifiées sur le code |
| 6 | Envoyer `min_p: 0` et `repeat_penalty: 1.0` explicitement sur llama.cpp (noms du moteur) | à confirmer |
| 7 | Sorties structurées : toujours sans `tools` dans la même requête ; `response_format: json_schema` fonctionne avec réflexion coupée | vérifié en réel |
| 8 | Normaliser `chat_template_35b.jinja` en LF pour que la somme SHA-256 soit celle du gabarit servi | vérifié (CRLF) |

### 5.2 Lancement du serveur

| Priorité | Réglage | Statut |
|---|---|---|
| 1 | Plusieurs slots : `--parallel 4` avec `--kv-unified` (un budget de contexte partagé), pour que routeur, évaluations et plusieurs personnes ne s'attendent plus | file d'attente vérifiée en réel ; débit par slot à confirmer |
| 2 | Fenêtre plus grande si la mémoire le permet : `-c 65536` (ou plus avec le cache KV quantifié `--cache-type-k/-v q8_0`). 32 768 est sous le plancher que plusieurs agents exigent (Hermes refuse sous 64 000) | à confirmer (mémoire de la carte) |
| 3 | `--no-context-shift` : erreur franche plutôt qu'une rotation silencieuse du contexte | à confirmer (réglage actuel inconnu) |
| 4 | Garder `--jinja`, le gabarit embarqué, `--temp 1.0 --top-k 20 --top-p 0.95` ; ajouter `--min-p 0` | défauts actuels vérifiés en réel ; min_p 0 à confirmer |
| 5 | Fermer `/slots` (`--no-slots`) et l'interface web (`--no-webui`) sur l'endpoint de production ; garder `/metrics` derrière l'authentification | exposition vérifiée en réel |
| 6 | Garder `--cache-ram` (le cache de préfixe survit à une requête intercalée) | vérifié en réel |
| 7 | Comparer une quantification dynamique calibrée (imatrix) au Q4_K_M actuel sur le banc de code | à confirmer |
| 8 | Si la route brute doit rester utilisable : lancer avec `--special` pour imprimer `</think>` | à confirmer |

## 6. Limites de cet audit

- `qwen.ai/qwencode` non lu (hôte hors liste réseau).
- Aucun tour complet du harnais n'a été rejoué ici : les écarts 5 et 9 sont établis par les chiffres et le code, pas
  par une transcription de tour.
- Un seul essai par réglage pour la sortie longue ; la comparaison des profils d'échantillonnage sur la qualité du
  code demande le banc fixe (avant / après, chiffres notés).
- Les options de lancement actuelles du serveur ne sont connues que par `/props` ; `--no-context-shift`, la taille de
  `--cache-ram` et le type de cache KV ne sont pas lisibles de l'extérieur.
