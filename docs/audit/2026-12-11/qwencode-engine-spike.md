# Spike : le vrai moteur Qwen Code, sans tête, dans une machine Atelier, contre le modèle de Bird

*11-12/12/2026. Demande du propriétaire, mot pour mot : « on peut pas reprendre vraiment tout de qwen code il a lair
vraiment plus performant que nous ! c apache 2 on pourrai reprendre le code et le faire evoluer de notre coté ».
Suite de `qwencode-source-study.md` et `qwencode-atelier-PLAN.md`. Ce plan avait écarté la voie (2), « lancer la CLI
dans la machine » ; ce spike la met à l'épreuve en vrai. Marques : **[V]** mesuré ou lu dans le code · **[U]** à
prouver. Aucun fichier du dépôt n'a été modifié, à part ce document. Tout ce qui a tourné était jetable et a été
détruit.*

---

## 0. En une page

- **Ça marche [V].** Qwen Code 0.29.9, le paquet npm officiel installé dans la prison d'une machine Atelier, a fait
  la tâche « crée un fichier hello.py qui affiche bonjour et exécute-le » contre le modèle de Bird en **3 tours**.
  - Il a d'abord appelé `write_file`, puis `run_shell_command` (`python3 hello.py` → `bonjour`).
  - Il a fini sur une réponse en français : « Le fichier `hello.py` affiche `bonjour` à l'exécution. »
  - Le harnais a vérifié de son côté : le fichier contient `print("bonjour")`, son exécution donne `bonjour`,
    code 0.
  - Tous les appels d'outils sont sortis au format OpenAI `tool_calls`, analysés sans aucune retouche.
- **Chiffres clés [V] :**

  | Mesure | Valeur |
  |---|---|
  | Installation npm | 4,2 s |
  | Téléchargement | 49 Mo |
  | Taille sur disque | 155 Mo |
  | Démarrage jusqu'à l'événement `system init` | 1,4 à 2,0 s |
  | Premier appel d'outil | 9,9 s si le slot du modèle est libre, 24,6 s s'il est occupé |
  | Tâche complète | 19,6 s si le slot est libre, 43,0 s s'il est occupé |
  | Jetons d'entrée, total des 3 tours | 24 072, dont 15 993 servis par le cache du serveur |
  | Jetons de sortie | 182 |
  | Prompt système + schémas d'outils, réglage sobre | **5 880 jetons**, 18 % de la fenêtre de 32 768 |
  | Idem, réglage par défaut | 6 917 jetons |

- **Trois réglages sont obligatoires**, sinon le moteur se trompe de fenêtre et bavarde sur le réseau :
  - `contextWindowSize: 32768` : par défaut, Qwen croit avoir 200 000 jetons et demande `max_tokens` = 32 000.
  - Télémétrie, catalogue de modèles et mémoire coupés : par défaut, Qwen tente de joindre `*.rum.aliyuncs.com` et
    `models.dev`, et la porte de la machine refuse.
  - `--approval-mode yolo` dans la prison : la prison est la seule garde. Bird peut ensuite reprendre la main sur
    chaque outil par le protocole de contrôle (§ 5.4).
- **Ce qui bloque la mise en service, sans être une impossibilité :**
  - Le runner v10 ne sait pas ouvrir sa porte à un relais de modèle : quotas montants de 1 Mo par session et
    256 Ko par tunnel, coupure d'un tunnel muet au bout de 60 s, fichiers limités à 50 Mo. C'est un besoin du
    **runner v11** (§ 6).
  - La clé du modèle n'existe aujourd'hui que derrière le proxy du conteneur de développement. Pour le spike, un
    pont la tient hors de toute machine (§ 3.3). En service, le relais tient la clé lui-même.
  - L'identité « You are Qwen Code, … developed by Alibaba Group » est dans le prompt système. Il faut la
    remplacer avant que quiconque voie une réponse (§ 5.6).
- **Lecture pour la décision A du plan [V/U].** La voie (2) est techniquement viable et coûte peu en fenêtre.
  Les objections du plan restent vraies, mais elles ont maintenant une réponse mesurée :
  - la clé hors de la prison : relais et jeton par machine, § 3 ;
  - la sortie réseau : un seul hôte en plus, § 3.4 ;
  - la fenêtre de 32 k : réglages du § 2.3 ;
  - la vérification : protocole `can_use_tool`, § 5.4 ;
  - la maintenance : fork et image dorée, § 7.

  Il reste à la mesurer sur le banc, sur des tâches longues (compaction réelle, § 8).

---

## 1. Ce qui a tourné

```
 prison de la session (uid 0 dans un user-namespace, seule interface : lo)
   qwen -p … --output-format stream-json --approval-mode yolo
        │  HTTPS_PROXY=http://127.0.0.1:3128 (undici EnvHttpProxyAgent, lu dans le code de Qwen)
        ▼
 porte du Bird Runner v10 (inchangé sur disque, enveloppé : + 1 hôte, le relais)
        │  CONNECT 443 → registry.npmjs.org / pypi …  +  <relais>.up.railway.app
        ▼
 relais (petite machine du projet bird-atelier, env sandboxes) : vérifie le jeton de la machine, plafonne,
 réécrit (modèle, max_tokens, pas de « thinking »), journalise SANS contenu
        │  spike uniquement : file d'attente sur disque  ⇄  pont dans le conteneur de dev (§ 3.3)
        ▼
 endpoint compatible OpenAI du modèle de Bird (32 768 jetons, un seul slot partagé avec la production)
```

Respect des règles dures :
- **Commandes écrites par le modèle :** elles n'ont tourné que dans la prison de la machine `6c958486…`. Le pont du
  conteneur de dev transporte du JSON HTTP et n'exécute rien de ce que le modèle écrit.
- **Clé du modèle :** elle n'est jamais entrée dans une machine.
  - La prison ne voit qu'un jeton `bt1.<machine>.<expiration>.<hmac>` valable 2 h.
  - Le relais ne connaît que la clé de signature des jetons, dans sa variable d'environnement, sur une autre
    machine que la session.
- **Sortie réseau de la prison :**
  - Pendant l'installation : `registry.npmjs.org` seulement.
  - Pendant les tâches : l'hôte du relais seulement.
  - `example.com` et `api.github.com` ont été refusés au test de sondage.
- **Projet Railway :** rien n'a été touché à `prolific-happiness`, ni à `deploy/runner/**`, ni à Vercel.
- **Machines créées :** le relais `9bcd8ab8…` (1 Go) et la session `6c958486…` (4 Go), toutes deux du checkpoint
  `bird-runner-v10-35126aab-browser`.
  - Elles sont **DESTROYED** et ont été vérifiées dans la liste des sandboxes.
  - Les sandboxes des autres agents n'ont pas été touchées.
- **Nettoyage local :** les clés de signature locales sont effacées, les jetons émis sont masqués dans les scripts
  du spike, et le pont est arrêté.

---

## 2. Étape 1 : faire tourner Qwen Code sans tête (lu dans le code, puis vérifié)

### 2.1 Ligne de commande

```sh
export OPENAI_BASE_URL=https://<relais>/v1 OPENAI_API_KEY=<jeton bt1 de la machine> OPENAI_MODEL=bird-code \
       QWEN_CODE_SUPPRESS_YOLO_WARNING=1 NO_COLOR=1 QWEN_CODE_MAX_OUTPUT_TOKENS=8192
qwen -p "crée un fichier hello.py qui affiche bonjour et exécute-le" \
     --output-format stream-json --approval-mode yolo --auth-type openai --model bird-code \
     --max-wall-time 8m --max-session-turns 20 --max-tool-calls 20
```

- **Sortie :** `--output-format stream-json` produit une ligne JSON par événement, avec les types suivants :
  - `system/init` donne les outils, les agents, les commandes et `qwen_code_version` ;
  - `stream_event` (dont `goal_state`) ;
  - `assistant` : texte, `thinking` et `tool_use`, avec l'`usage` par tour ;
  - `user` : `tool_result` ;
  - `result` donne `num_turns`, `duration_ms`, `duration_api_ms`, l'`usage` total et le texte final.

  `--include-partial-messages` ajoute les fragments en cours de génération.
- **Budgets [V] :**
  - `--max-tool-calls 0` arrête la tâche au premier appel d'outil, avec le code de sortie **55** (« tool-call budget
    of 0 exceeded »).
  - `--max-session-turns` fait sortir avec le code 53 ; `--max-wall-time` borne la durée.
- **Endpoint OpenAI :**
  - variables `OPENAI_API_KEY`, `OPENAI_BASE_URL` et `OPENAI_MODEL` (lues dans `packages/core/src/models/constants.ts`) ;
  - option `--auth-type openai` ;
  - ou, dans les réglages, `security.auth.selectedType: "openai"`.
- **Autres options utiles, lues dans le code et non testées :** `--exclude-tools`, `--bare`, `--safe-mode`,
  `--system-prompt`, `--append-system-prompt`, et `--input-format stream-json` (protocole de contrôle, § 5.4).

### 2.2 Réglages sobres (`~/.qwen/settings.json` dans le HOME de la session)

```json
{
  "security": {"auth": {"selectedType": "openai"}},
  "model": {"name": "bird-code", "catalogRefresh": false,
            "generationConfig": {"contextWindowSize": 32768, "timeout": 600000, "maxRetries": 2}},
  "context": {"autoCompactThreshold": 0.7},
  "tools": {"shell": {"enableInteractiveShell": false},
            "eager": ["run_shell_command", "read_file", "write_file", "edit", "glob", "grep_search"],
            "toolSearch": {"enabled": false}},
  "permissions": {"deny": ["web_fetch", "web_search"]},
  "privacy": {"usageStatisticsEnabled": false},
  "telemetry": {"enabled": false},
  "general": {"enableAutoUpdate": false},
  "memory": {"enableManagedAutoMemory": false, "enableManagedAutoDream": false, "enableAutoSkill": false},
  "ui": {"enableFollowupSuggestions": false},
  "experimental": {"emitToolUseSummaries": false}
}
```

À savoir sur ces réglages [V] :
- **`enableInteractiveShell: false`.** Sans pty, puisque `@lydell/node-pty` est une dépendance optionnelle omise,
  le shell passe par `child_process`. `python3 hello.py` a bien rendu `bonjour`.
- **`tools.eager` avec `toolSearch.enabled: false`.** Les 17 outils « différés » (agent, cron_*, worktrees,
  mémoire, goals, artefacts…) ne sont **pas proposés** au modèle, ce que Qwen signale sur stderr.
  - Le modèle reçoit alors 9 schémas : `edit`, `glob`, `grep_search`, `notebook_edit`, `read_file`,
    `run_shell_command`, `task_stop`, `write_file`, `zoom_image`.
  - Écrire `list_directory` et `todo_write` dans `eager` ne sert à rien en 0.29.9 headless : Qwen les déclare dans
    `tool-names.ts` mais ne les découvre pas (« matches no discovered tool »).
  - Pour retirer `notebook_edit`, `zoom_image` et `task_stop`, il faut passer par `permissions.deny` ou
    `tools.disabled`. Ce n'est pas mesuré **[U]**.
- **`model.chatCompression.contextPercentageThreshold` n'existe plus.** Le réglage est
  `context.autoCompactThreshold`.

### 2.3 Fenêtre de 32 768 jetons : ce que fait le moteur (calculé depuis le code)

- **Sans réglage**, `DEFAULT_TOKEN_LIMIT` vaut 200 000 et `DEFAULT_OUTPUT_TOKEN_LIMIT` 32 000.
  - La sonde par défaut a demandé `max_tokens: 32000` ; le relais l'a ramené à 8 192.
  - La compaction automatique ne se déclencherait jamais avant le débordement, qui arrive à 32 768.
  - **D'où `contextWindowSize: 32768`.**
- **Seuils de compaction** (`computeThresholds`, `chatCompressionService.ts`) :
  - Fenêtre effective : 32 768 − 20 000 de réserve de résumé = 12 768.
  - Le plafond absolu (12 768 − 13 000) est négatif, donc Qwen retombe sur la part proportionnelle.

  | `autoCompactThreshold` | compaction automatique | compaction forcée (« hard ») |
  |---|---|---|
  | 0,85 (défaut) | 27 853 jetons | 30 853 jetons |
  | **0,70 (choisi)** | **22 938 jetons** | **25 938 jetons** |

  À 0,85, il resterait au plus 1 915 jetons de sortie au seuil forcé. 0,70 laisse environ 6 800 jetons à la
  dernière réponse et environ 9 800 au résumé de compaction.
- **Sortie** (`clampOutputTokensToWindow`, `tokenLimits.ts`) : la formule est
  `min(plafond, max(plancher, fenêtre − prompt − marge))`. La marge vaut max(10 000, 5 % de la fenêtre), soit
  **10 000**. Le plancher vaut min(4 000, fenêtre − prompt).
  - **Premier tour [V] :** Qwen n'a encore que son estimation du prompt. Il y ajoute un coussin de 20 000 jetons
    (`ESTIMATE_CLAMP_OVERHEAD_PAD`) et demande donc **4 000** jetons de sortie. Mesuré : `asked_max_tokens: 4000`.
  - **Tours suivants :** le compte réel de l'API est connu et Qwen demande 8 192 (`QWEN_CODE_MAX_OUTPUT_TOKENS`).
  - **Conséquence :** un gros fichier écrit dès le premier tour peut être tronqué à 4 000 jetons. Qwen relance
    alors avec un plafond plus haut (escalade sur `MAX_TOKENS`). C'est à vérifier sur un vrai cas **[U]**.
- **Débordement** (`contextLengthError.ts`) : Qwen reconnaît le message du serveur
  (« exceeds the available context size ») et lance une compaction unique (`shrinkAfterOverflow`). Le cas n'a pas
  été provoqué en vrai, pour ne pas occuper le slot partagé avec 30 k jetons de préremplissage **[U]**.

### 2.4 Taille mesurée du prompt système et des outils

Mesure exacte : le pont tokenise chaque requête réelle avec `/apply-template` et `/tokenize` de l'endpoint, une fois
par préfixe.

| Configuration | outils envoyés | prompt système | schémas d'outils | système + outils | 1re requête complète |
|---|---|---|---|---|---|
| Défaut (aucun réglage) | 9 sur 29 enregistrés (`edit`, `glob`, `grep_search`, `read_file`, `run_shell_command`, `skill`, `tool_call`, `tool_search`, `write_file`) | 3 216 (15 487 car.) | 3 701 (15 318 car.) | **6 917** | 9 150 |
| Sobre (§ 2.2) | 9 sur 26 (§ 2.2) | **2 299** (11 538 car.) | **3 581** (14 546 car.) | **5 880** | **7 837** |

Les quelque 1 950 jetons entre « système + outils » et la première requête sont le message d'ouverture : contexte
d'environnement, date, répertoire et consigne. Avec le réglage sobre, il reste donc environ **15 000 jetons de
travail** avant la première compaction, à 0,70.

---

## 3. Étape 2 : le relais (compatible OpenAI, streaming, jeton par machine)

### 3.1 Ce qu'il fait

Le relais est écrit en Python, bibliothèque standard seulement, en 528 lignes. Il est lancé comme
`/usr/bin/python3 -I /opt/bird-relay.py` sur sa machine.

- **Routes :** `GET /healthz` ; `GET /v1/models` (renvoie l'alias `bird-code`) ; `POST /v1/chat/completions`,
  avec ou sans `stream`.
- **Jeton de machine :**
  - Format : `bt1.<mid>.<exp>.<sig>` ; `sig` = HMAC-SHA256(clé de signature, `bt1.<mid>.<exp>`), tronqué à
    32 hex.
  - Durée : 24 h au plus. Le spike a utilisé 2 h.
  - Révocation : par `mid` ou par signature, dans `/etc/bird-relay/revoked`, relu quand le fichier change.
  - Le serveur de Bird émettrait ce jeton à la création de la machine.
- **Résultats vérifiés [V], en local, sur le même code :**

  | Jeton | Réponse |
  |---|---|
  | valide | 200 |
  | expiré | 401 `expired` |
  | autre clé | 401 `bad_signature` |
  | durée supérieure à 24 h | 401 `too_long` |
  | après révocation du `mid` | 401 `revoked` |
  | faux jeton, depuis la prison vers le vrai relais | 401 |

- **Plafonds :** 30 requêtes par minute, 1,5 M jetons par heure et une seule requête à la fois par machine.
- **Réécriture de la requête :**
  - le nom de modèle est remplacé par le vrai ;
  - `max_tokens` est plafonné à 8 192 ;
  - `stream_options.include_usage` est ajouté ;
  - le « thinking » est coupé (`chat_template_kwargs: {enable_thinking: false, reasoning_effort: "off"}`) ;
  - l'échantillonnage « code » de Bird (0,6 / 0,95 / top_k 20 / presence 0) s'applique si le client n'en donne pas.
- **Journal JSONL sans contenu :**
  - `mid` et `roles` ;
  - `n_msgs`, `msgs_chars`, `sys_chars`, `tools_chars`, `n_tools` ;
  - `asked_max_tokens` et `max_tokens` ;
  - `prompt_tokens`, `completion_tokens` et `cached_tokens` ;
  - `prompt_ms`, `predicted_ms`, `upstream_ms` et `ms` ;
  - `finish_reason`, `n_tool_calls`, `keepalives` et `status`.

  Il ne contient jamais de texte de message.
- **Streaming :**
  - Mode direct : les morceaux SSE du serveur sont relayés tels quels, avec un commentaire de maintien toutes les
    10 s.
  - Mode pont : la réponse est reconstruite en SSE (§ 3.3).

### 3.2 La machine du relais [V]

- **Création :** à partir du checkpoint du runner, avec 1 Go, en **2,4 s** jusqu'à `RUNNING` et **9,9 s** jusqu'au
  relais prêt.
- **Joignabilité :** `healthz` public 200 en 0,05 s ; depuis la prison 200 en 0,077 s ; sans jeton, 401.
- **Variables :** `PORT`, `RELAY_SIGNING_KEY`, `RELAY_MODEL_ALIAS=bird-code`, `RELAY_MAX_TOKENS=8192`,
  `RELAY_RPM=30`, `RELAY_TOKENS_PER_HOUR=1500000`, `RELAY_THINKING=off` et `RELAY_UPSTREAM(_MODEL)`.

### 3.3 Problème : la clé du modèle n'est accessible que derrière le proxy du conteneur de dev → le pont (spike seulement)

- **Le constat.** Depuis Railway, l'endpoint du modèle répond **401**. La clé n'est pas dans `env.sh` : le proxy de
  ce conteneur l'injecte à la volée.
- **La solution du spike.** Le relais est passé en **mode pont** (`RELAY_BRIDGE=1`) :
  1. Le relais met la requête, déjà réécrite et non streamée, dans `/var/lib/bird-relay/q/<rid>.req`.
  2. Un pont (`bridge.py`) tourne dans ce conteneur. Il la récupère par `sandboxExec`, en tranches de 15 000
     caractères gzip+base64.
  3. Il la poste à l'endpoint à travers le proxy, qui ajoute la clé.
  4. Il repose la réponse en `<rid>.resp`, et le relais la rend au client en SSE reconstruite : rôle,
     `reasoning_content`, texte, `tool_calls` (nom et arguments entiers en un morceau), fin, usage, puis `[DONE]`.
- **Ce que cela coûte et ce qu'on perd :**
  - environ 1,5 à 1,7 s de récupération et 0,7 à 1,1 s de dépôt par requête ;
  - environ 2 s d'accès à l'endpoint depuis ce conteneur ;
  - **pas de streaming jeton par jeton** : le premier jeton arrive avec le dernier.
- **En service, le pont disparaît.** Le relais tient la clé dans une variable de service et parle à l'endpoint en
  mode direct. Ce mode a été vérifié en local contre le vrai endpoint : un appel d'outil streamé, 202 jetons en
  entrée et 44 en sortie, 117 jetons/s.
- **Limites rencontrées :**
  - Le domaine public `*.up.railway.app` du relais n'est pas joignable depuis ce conteneur (403 du proxy). Tous
    les tests passent donc par `sandboxExec`.
  - `sandboxExec` tronque stdout à **16 000 caractères**, mesuré avec des sorties de 60 k, 200 k et 600 k.
  - Un appel tenu plus d'environ 100 s échoue.

### 3.4 Ouvrir la porte de la machine à ce seul hôte

Le runner v10 ne s'y prête pas sans modification, car sa liste d'hôtes est figée. Pour le spike, un enveloppeur de
38 lignes a été posé dans la machine (`/opt/bird-spike/runner_relay.py`). Il charge `/opt/bird-runner/runner.py`
**inchangé** par `importlib`, puis :
- il ajoute `SPIKE_RELAY_HOST` à `PKG_HOSTS` ; tout le reste de la porte tient : CONNECT 443, adresses publiques,
  quotas, journal ;
- il porte à 900 s le délai de silence des tunnels vers cet hôte seulement ; ailleurs, il reste à 60 s.

Session lancée avec `RUNNER_PACKAGES=pypi,npm`, et les quotas montants élevés pour le spike :
`RUNNER_PACKAGE_UP_KB=262144` et `RUNNER_PACKAGE_TUNNEL_UP_KB=262144`. Le § 6 explique pourquoi.

---

## 4. Étape 3 : installation dans la session

```sh
npm install -g @qwen-code/qwen-code@0.29.9 --omit=optional --maxsockets=8 --no-fund --no-audit --loglevel=error
```

| Mesure [V] | Valeur |
|---|---|
| Durée `npm install` | **4 164 ms** (« added 4 packages in 4s ») ; 6,3 s pour toute l'exécution dans la prison |
| Téléchargé | **49,2 Mo** depuis `registry.npmjs.org`, 149 Ko envoyés, 70 tunnels, 12 refusés (plafond de 16 tunnels simultanés ; npm réessaie) |
| Sur disque | **155 Mo** dans `~/.local/lib/node_modules/@qwen-code/qwen-code` (chunks 52, web-shell 32, opentui-assets 26, node_modules 19, `mod-worker.js` 13), plus 53 Mo de cache npm |
| Paquet | 0.29.9, `unpackedSize` 137 857 124 o, 1 558 fichiers, `engines.node >= 22` (la machine a node v22.22.1 et npm 9.2.0) |
| `qwen --version` | 121 ms |

**Premier essai, sans `--omit=optional` : échec en 6,5 s (code 2) [V].**
- Cause : la dépendance optionnelle `@oven/bun-linux-x64` (binaire `bun` d'environ 107 Mo) dépasse la limite de
  taille de fichier du runner, `RLIMIT_FSIZE` = `RUNNER_FILE_MB` = 50 Mo. Le processus reçoit **SIGXFSZ**.
- Effets : 94 Mo déjà téléchargés ; 27 tunnels refusés au-delà de 16 simultanés.
- Dépendances optionnelles omises sans dommage pour l'usage sans tête : `sharp`, `@lydell/node-pty*`,
  `@oven/bun-*`, `@teddyzhu/clipboard*`, `@qwen-code/audio-capture` et `@qwen-code/native-*`.

**Pour l'image dorée.** Préinstaller le paquet épinglé dans l'image, avec `--omit=optional` : 155 Mo, node 22 déjà
présent. On évite ainsi 49 Mo de téléchargement et environ 4 s à chaque session, et l'on ne dépend plus de npm au
démarrage. Autre voie : une archive du fork dans la wheelhouse de l'image, installée hors ligne.

---

## 5. Étape 4 : la tâche témoin et ce qu'elle a appris

### 5.1 Flux capturé (réglage sobre, slot libre ; ms depuis le lancement)

```
 1962 system init tools=26 model=bird-code perm=yolo  (qwen_code_version 0.29.9)
 9867 assistant tool_use:write_file {"file_path": ".../project/hello.py", "content": "print(\"bonjour\")"}
        usage in 7838 / out 75 / cache 0
 9949 tool_result ok  Successfully created and wrote to new file: .../project/hello.py …
15428 assistant tool_use:run_shell_command {"command": "python3 hello.py", "directory": ".../project", …}
        usage in 7992 / out 90 / cache 7912
15597 tool_result ok  bonjour
21573 assistant text: « Le fichier `hello.py` affiche `bonjour` à l'exécution. »   usage in 8242 / out 17 / cache 8081
21586 result success turns=3 duration_ms=19635 api_ms=19348 usage in 24072 / out 182 / cache 15993
QWEN_EXIT=0      wall_ms=21647
```

### 5.2 Chiffres des trois passages

| Passage | configuration | durée totale | premier appel d'outil | tours | jetons entrée (cache) | sortie | sortie réseau de la prison |
|---|---|---|---|---|---|---|---|
| Sonde, `--max-tool-calls 0` | défaut | 14,7 s | 14,6 s | 1 (code 55, voulu) | 9 151 (0) | 76 | relais 41,9 Ko montants / 7,0 Ko descendants ; **refusés : `gb4w8c3ygj-default-sea.rum.aliyuncs.com` ×2, `models.dev` ×1** |
| Tâche témoin | sobre | 44,6 s (Qwen 42,96 s) | 24,6 s | 3 | 24 003 (15 952) | 147 | relais 106,5 / 10,3 Ko, 0 refus |
| Tâche témoin (bis) | sobre | **21,6 s** (Qwen 19,64 s) | **9,9 s** | 3 | 24 072 (15 993) | 182 | relais 108,6 / 15,6 Ko, 0 refus |

Détail serveur, d'après les journaux du relais et du pont :
- **Premier tour :** 7 838 jetons préremplis en 2,3 s, puis 75 jetons générés en 0,66 s (111 jetons/s).
- **Tours 2 et 3 :** le cache de préfixe sert 7 912 puis 8 081 jetons ; le préremplissage tombe à 137-162 ms.
- **Écart entre les deux passages :** dans le premier, le tour 1 a attendu **19,9 s** en amont pour 3 s de calcul,
  soit environ 17 s de file. Le slot unique du serveur est partagé avec la production et les autres agents.
- **Projection [U] :** avec un relais direct (sans pont) et un slot libre, le premier jeton arriverait à environ
  4-5 s du lancement. Le calcul : 1,4-2 s de démarrage, 2,3 s de préremplissage, puis le streaming. La tâche
  témoin prendrait environ 10-12 s.

### 5.3 Format des appels d'outils

- **Aucun correctif nécessaire [V].** Le serveur rend des `tool_calls` OpenAI (`finish_reason: tool_calls`). Les
  6 appels observés sont valides et utilisent des chemins absolus : 1 dans la sonde, 2 par tâche témoin.
- Le paramètre facultatif `directory` de `run_shell_command`, que le modèle a ajouté de lui-même, est accepté.
- **Mode pont :** les arguments arrivent entiers en un seul morceau SSE, et Qwen les a acceptés.
- **Non testé [U] :** le « thinking » activé, que le relais force à `off`. Le pont transmet `reasoning_content`.

### 5.4 Approbations en mode sans tête

- **Ce qu'a utilisé le spike.** `--approval-mode yolo` approuve tout : shell, écriture, édition. Qwen prévient
  (`QWEN_CODE_SUPPRESS_YOLO_WARNING=1` coupe l'avertissement) et rappelle que yolo n'active pas de bac à sable. Ici,
  la prison du runner **est** le bac à sable : namespace, porte réseau, limites. Rien n'a bloqué sur une demande
  d'approbation.
- **Pour Bird, la voie propre est le protocole de contrôle**, lu dans `permissionController.ts`, non testé **[U]** :
  1. On lance `qwen --input-format stream-json --output-format stream-json`.
  2. Qwen envoie une requête `can_use_tool` avant chaque outil.
  3. Le serveur de Bird répond selon sa politique : vérification, lecture avant écriture, garde contre les faux
     déclenchements.
- **Ce que ce protocole demande au runner :** un canal **bidirectionnel**. Le `/v1/exec` du runner v10 est
  « une requête, une réponse » ; il faut une route de processus avec stdin et stdout en flux (§ 6).

### 5.5 Bac à sable imbriqué

- **État de la prison :** `/usr/bin/bwrap` est présent dans l'image ; la prison tourne en uid 0 dans un
  user-namespace, avec `lo` seulement.
- **Côté Qwen :** `tools.executionSandbox` (bwrap/landlock) et `tools.sandbox` sont **désactivés par défaut**, et
  le spike n'en a pas eu besoin. Un bwrap imbriqué dans le namespace du runner n'a pas été essayé : il est inutile,
  et la règle reste « la prison du runner est la frontière ».

### 5.6 Marque, licence, confidentialité

- **Identité dans le prompt système.** Il contient « You are Qwen Code, … developed by Alibaba Group »
  (`packages/core/src/core/prompts.ts:108`). Le modèle peut le répéter à l'utilisateur. Moyens de le remplacer :
  - `--system-prompt` (remplace le prompt de session pour la tâche) ou `QWEN_SYSTEM_MD` (fichier) ;
  - dans un fork, une modification de `prompts.ts`.
- **Autres traces visibles à neutraliser :**
  - le nom de la commande `qwen` et le dossier `~/.qwen` ;
  - `qwen_code_version` dans `system/init` ;
  - les agents `claude-code` et `codex` proposés par défaut (délégation à d'autres CLI : à retirer) ;
  - les commandes slash.

  Les événements bruts ne doivent jamais aller tels quels à l'interface : le harnais les traduit en modules de Bird.
- **Licence :** Apache-2.0. `LICENSE` est à reprendre tel quel, avec une mention d'attribution (NOTICE) dans le
  fork. Le nom « Qwen » n'apparaît pas dans ce que voit l'utilisateur.
- **Confidentialité :** par défaut, le moteur appelle une télémétrie RUM (`*.rum.aliyuncs.com`) et le catalogue
  `models.dev`. La porte les a refusés. Avec le réglage sobre : **0 refus**. Un fork doit couper ces appels **dans
  le code**, pas seulement par réglage.

---

## 6. Ce que le runner v11 doit offrir (constats du spike)

| Constat [V] | Pourquoi ça casse | Réglage v11 proposé |
|---|---|---|
| L'hôte du relais n'est pas autorisable | `PKG_HOSTS` est figé (registres seulement) | `RUNNER_MODEL_RELAY_HOST` : un seul hôte, en plus des registres, posé par le serveur de Bird à la création de la machine |
| Quota montant de 1 Mo par session et 256 Ko par tunnel ; le dépasser = **abus** (session bloquée) | Chaque requête au modèle renvoie toute la conversation. Mesuré : 35 Ko par requête à 8 k jetons (106,5 Ko pour 3 tours) ; environ 130 Ko à 32 k. Le seuil de 1 Mo tombe vers la 8e-28e requête, celui de 256 Ko par tunnel vers le 7e tour (Qwen garde une connexion vivante) | Quotas **par hôte** : relais à environ 64 Mo montants par session et sans plafond par tunnel ; registres inchangés |
| Tunnel muet coupé au bout de 60 s (`_pipe`, `settimeout(60)`) | Pendant une génération longue, le client n'envoie rien vers le relais | Délai de silence par hôte : 900 s pour le relais |
| `RLIMIT_FSIZE` = 50 Mo | Le binaire `bun` optionnel (107 Mo) provoque SIGXFSZ | Préinstallation dans l'image (§ 4), ou `RUNNER_FILE_MB` relevé pour l'installation seulement |
| Plafond de 16 tunnels simultanés | npm en ouvre davantage et 12 à 27 sont refusés | `--maxsockets=8` suffit, ou la préinstallation |
| `/v1/exec` = une requête, une réponse | Pas de stdin en flux, donc pas de `can_use_tool` (§ 5.4) ni de fragments en direct vers le chat | Route de processus en flux (stdin/stdout NDJSON), avec maintien |

Bizarrerie notée.
- **Ce qui s'est passé.** Au démarrage de l'enveloppeur, `sandboxExec` a répondu « Command timed out after 60s »
  (code -1). Pourtant, le runner enveloppé tournait bien : pid 177, bannière « Bird Runner v10 … packages
  pypi,npm », `healthz` ok.
- **Cause :** non élucidée. Le processus détaché par `setsid` avait pourtant toutes ses sorties redirigées.
- **Autre piège :** `pkill -f /opt/bird-relay.py` tuait le shell même de `sandboxExec`. Le motif ancré
  `^/usr/bin/python3 -I /opt/bird-relay` règle le problème.

---

## 7. Si l'on reprend le moteur : ce qu'il faut faire, dans l'ordre

1. **Fork épinglé sur 0.29.9 (Apache-2.0).**
   - Garder `LICENSE` et ajouter un NOTICE.
   - Remplacer l'identité du prompt et le nom visible.
   - Retirer dans le code la télémétrie RUM, `models.dev`, la mise à jour automatique et les agents
     `claude-code`/`codex`.
   - Dans les réglages par défaut : `contextWindowSize` 32 768, `autoCompactThreshold` 0,7, sortie 8 192.
2. **Image dorée.** Le fork préinstallé (155 Mo, sans dépendances optionnelles), avec le fichier de réglages sobres
   dans l'image et non dans le HOME de la session.
3. **Relais en service.** Un service du projet bird-atelier, ou la porte de la machine hors de la prison :
   - il tient la clé du modèle et les jetons par machine émis par le serveur de Bird (création, révocation à la
     destruction) ;
   - il garde les quotas et un journal sans contenu ;
   - il fonctionne en mode direct, qui donne le vrai streaming.
4. **Runner v11.** Les six réglages du § 6.
5. **Harnais Bird.**
   - Lancer le moteur avec `--input-format stream-json` et répondre aux `can_use_tool`.
   - Traduire `stream-json` en modules du chat : fichiers, terminal, aperçu.
   - Vérifier côté harnais, comme ici avec `cat` et `python3 hello.py` relancés hors du modèle.

Les fichiers du spike sont dans le bloc-notes de la session, qui n'est pas durable : `relay.py`, `bridge.py`,
`runner_relay.py`, `spike.py`, `rw.py`, `mint.py`, `summarize.py`, `ts.py`, les réglages
`settings_lean.json` et `settings_min.json`, et les sorties `out/*.json`. Le relais (528 lignes) est le seul candidat
à une reprise dans le dépôt, après revue.

## 8. Mesures qui restent à faire avant de décider

- **[U] Tâches longues sur le banc** : plusieurs fichiers, tests, environ 30 tours, et la même suite avec la
  boucle actuelle de Bird (`birds/canvas/work.py`). Mesurer la réussite, les tours, les jetons, le temps et la
  qualité de la compaction réelle à 22 938 jetons.
- **[U] Débordement provoqué** (fenêtre pleine) : vérifier que la compaction de secours rattrape bien l'erreur du
  serveur.
- **[U] Premier tour tronqué** à 4 000 jetons sur un gros fichier : vérifier l'escalade.
- **[U] Retrait de `notebook_edit`, `zoom_image` et `task_stop`** : jetons gagnés sur les 3 581 des schémas.
- **[U] Premier jeton et durée avec un relais direct** (sans pont), slot libre.
- **[U] Protocole `can_use_tool`** à travers une route de processus en flux.
