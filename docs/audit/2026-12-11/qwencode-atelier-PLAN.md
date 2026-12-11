# Plan : l'agent de Bird travaille sur sa machine Atelier « à la façon de Qwen Code »

*11/12/2026. Demande du propriétaire, mot pour mot : « bah il faut comme le fait qwen code ! reprend qwen code ! ».
Sources : `qwencode-source-study.md` (Qwen Code 0.29.9 lu dans son paquet npm, Apache-2.0), `qwen-v1-preview.md`,
`agents-compare.md`, `next-boucle.md`, `next-outils.md`, `env-agent-environment.md`, `env-DECISION.md`,
`docs/ATELIER.md`, `docs/ENVIRONMENTS-POLICY.md`. Code lu (lecture seule) : `birds/canvas/work.py`,
`birds/web/codegit_tools.py`, `birds/web/canvas_work.py`, `birds/harness/runner.py`, `birds/workshop/**`,
`deploy/runner/runner.py`, `deploy/atelier/**`. Marques : **[V]** lu dans le code ou mesuré · **[U]** à prouver ·
**[O]** décision du propriétaire. Ce document est un plan : aucun code n'a été modifié.*

---

## 0. En une page

- **Décision A : on porte Qwen Code dans le harnais de Bird ; on ne lance pas la CLI `qwen` dans la machine.** La
  boucle reste sur le serveur de Bird (elle y est déjà en grande partie reprise de Qwen Code : compaction en jetons,
  microcompaction, lecture avant écriture, erreurs d'outil comme données, lectures parallèles, garde de troncature —
  `work.py` en-tête **[V]**). Ce qui manque n'est pas la boucle : c'est **la machine**. L'Atelier devient l'exécuteur
  des outils, comme `SshExecutionEnvironment` / `ContainerExecutionEnvironment` de Qwen Code exécutent les mêmes
  outils, aux mêmes schémas, ailleurs que sur l'hôte.
- **B : neuf outils au nom et au schéma de Qwen Code** (`run_shell_command`, `read_file`, `write_file`, `edit`,
  `glob`, `grep_search`, `list_directory`, `todo_write`, `task_stop`) + ceux que Bird a et que Qwen n'a pas
  (`check_page`, `project_diff`, `project_undo`, `request_environment`). Tous passent par les routes existantes du
  Bird Runner ; **aucune route nouvelle n'est indispensable**. Trois ajouts au runner (v11 : sortie des tâches de
  fond dans un fichier, commande au premier plan « basculée » en fond au lieu d'être tuée, bloc `env` de `/healthz`)
  sont **éteints par défaut** et allumés seulement par les variables du profil Atelier ; ils partent par un **nouveau
  point de reprise** (`scripts/atelier_golden.py`), jamais par un redéploiement du service `bird-runner`.
- **C : le dépôt git côté serveur reste la vérité ; `/work/<session>/project` dans la machine est la copie de
  travail.** Les outils de fichiers écrivent dans git (un commit par changement, comme aujourd'hui) puis poussent un
  **delta** vers la machine avant la commande suivante ; ce que les commandes créent est **récolté** après chaque
  commande au premier plan, à la fin d'une tâche de fond et en fin de tour, et commité (« Commande : `…` »). Une
  machine perdue (et Railway en détruit une à chaque inactivité, il n'y a pas de réveil **[V]**) ne perd que ce qui
  se réinstalle : `node_modules`, `.venv`, les sorties de build, les processus.
- **D : quatre emprunts à la boucle, chacun mesuré** : contexte d'environnement au début du tour (comme
  `getEnvironmentContext`), section Vérifier/Rendre compte de Qwen (« NEVER assume standard commands »), avis de fin
  de tâche de fond (`<task-notification>`), gardes de répétition propres au shell (sleep, sondage, relecture
  inutile). La compaction est déjà portée : seul son périmètre change (résultats de `run_shell_command`).
- **E : le modèle choisit, sur ce que la politique d'environnement lui offre.** L'environnement du projet (Calcul ou
  Atelier) est décidé par la politique enregistrée ; le modèle le lit dans le contexte d'environnement et, s'il lui
  faut des paquets sur Calcul, appelle `request_environment` (carte de consentement signée : la personne clique ;
  le modèle n'écrit jamais une politique). Aucune regex ne choisit : le détecteur d'installation existant reste un
  garde-fou qui rend un refus structuré. Le 4B ne fait rien de neuf : il ne lance jamais la boucle de travail.
- **F : dix lots à fichiers disjoints**, dont cinq **peuvent partir tout de suite** (fichiers neufs) et cinq
  **attendent la fin des lots qui écrivent** `work.py`, `codegit_tools.py`, `canvas_work.py`, `birds/harness/**`,
  Studio et présentations, et du lot « préparation Atelier » (`deploy/atelier/**`, `birds/workshop/lifecycle.py`).
  Cinq parcours mesurés avant / après (§ 6), banc des déclenchements à 100 % inchangé.

---

## 1. Décision A : porter Qwen Code dans le harnais, pas lancer la CLI dans la machine

### 1.1 Les deux voies

| | **(1) Porter** : outils et comportements de Qwen Code dans le harnais de Bird, l'Atelier comme exécuteur | **(2) Embarquer** : la CLI `@qwen-code/qwen-code` dans la machine, le modèle joint par un relais de Bird |
|---|---|---|
| **Sécurité : clé du modèle** | Jamais dans la machine. La machine ne reçoit que son propre jeton de runner (`docs/ENVIRONMENTS-POLICY.md` § 4) **[V]** | Il faut un jeton de relais **dans la prison**, lisible par tout code qu'elle exécute (un `postinstall`, un test du dépôt, une injection dans un fichier) : contraire à `env-DECISION.md` § 3.6 « aucune clé dans l'environnement » |
| **Sécurité : sortie réseau** | Inchangée : PyPI et npm seulement, par la passerelle du runner ; `nft` ferme le NAT à tout uid ≠ 0 **[V]** | La passerelle doit ouvrir un **troisième hôte** (le relais), donc un canal sortant vers Bird depuis la prison : c'est exactement le chemin d'exfiltration que la passerelle interdit. La CLI fait aussi `web_fetch` / `web_search` depuis la machine : à couper un par un dans un code qu'on ne maintient pas |
| **Règles de `CLAUDE.md`** | Les widgets viennent des résultats d'outils que le harnais exécute et vérifie (porte de fin, relance des tests par le harnais, `check_page`, commit par changement, refus en français) **[V]** | Le harnais ne voit plus qu'un flux `stream-json` : il ne vérifie plus rien, il relaie. Les cartes de Bird (console, diff, versions), le français d'abord, les quotas par compte, l'audit d'`extras.call` (injection, rédaction) seraient à reconstruire au-dessus d'un format tiers |
| **Fiabilité avec le 35B (fenêtre 32 768, une requête à la fois)** | Prompts déjà réduits et mesurés pour 32 k (`work-loop-qwen-2026-12-11.md`) ; compaction calée sur la fenêtre servie | Prompt système de Qwen Code long (sections Core Mandates → Final Reminder, exemples) et 70 noms d'outils, pensés pour 128 k–1 M ; seuil de compaction par défaut sur une fenêtre de 200 k. À re-régler partout, dans un code qui n'est pas le nôtre |
| **Machine** | Rien de plus dans la machine. Mémoire réelle ≈ 1 Go **[V]** : elle reste pour `npm install`, Vite, pandas | Node + CLI (136 Mo dépaquetés) **résidents** à côté du serveur de dev et de la construction : risque de manque de mémoire sur 1 Go |
| **Durée de vie** | La boucle survit à la machine : une machine détruite à l'inactivité est recréée (≈ 5–6 s) et resynchronisée | La boucle **meurt avec la machine** (pas de réveil **[V]**) ; il faudrait sauvegarder la session de la CLI hors de la machine |
| **Latence** | Un aller-retour serveur → runner ≈ 0,08 s par commande (médiane mesurée **[V]**) ; lecture / recherche / édition sans aller-retour (dans git) | Pareil côté outils, mais chaque génération fait machine → relais → modèle : une étape de plus par génération |
| **Maintenance** | Notre code, nos tests, notre banc ; on reprend une idée de Qwen quand elle prouve quelque chose | Suivre un bundle esbuild de 887 morceaux qui change de noms d'outils d'une version à l'autre (`task`→`agent`, `replace`→`edit` en 0.29.9 **[V]**) ; correctifs à rejouer à chaque version |
| **Le gain qu'elle aurait** | — | Comportement « identique à Qwen » sans réécrire ; boucle non bornée par les segments Vercel de 240 s |

### 1.2 Recommandation : (1)

La voie (2) achète l'identité de comportement au prix des trois choses que Bird garantit : aucune clé dans la machine,
sortie limitée aux registres, et un harnais qui vérifie ce que le modèle affirme. La voie (1) garde ces trois
garanties et reprend ce qui fait la qualité de Qwen Code sur une machine : **le même jeu d'outils, aux mêmes noms et
schémas, exécuté dans la machine** (`ExecutionEnvironment`), avec ses règles de shell (fond, délais, troncature,
refus) et ses textes de méthode. L'avantage de (2) sur la durée (pas de segments de 240 s) est déjà traité ailleurs
(`env-DECISION.md` § 3.8 : état du tour côté serveur, pilote de continuation, commandes basculées en fond).

**Attribution** : chaque fichier qui reprend un texte ou une logique de Qwen Code porte en en-tête « d'après Qwen
Code (Qwen Team, Alibaba Group ; dérivé de Gemini CLI, Google LLC), Apache-2.0 » avec le fichier et le symbole du
paquet 0.29.9 ; un fichier `NOTICE` à la racine (il n'existe pas aujourd'hui **[V]**) liste Qwen Code, Gemini CLI et
Kimi Code (MIT) — lot P0.

---

## 2. B : les outils que Bird offre sur l'Atelier

### 2.1 Principes

1. **Noms et schémas de Qwen Code** quand ils conviennent ; les alias d'aujourd'hui (`project_read`, `project_run`…)
   restent acceptés par `KNOWN_AS` / `nearest_tools` et par `coerce` (un appel à l'ancien nom est exécuté, pas
   refusé) pendant la période A/B.
2. **Chemins relatifs à la racine du projet.** Qwen Code exige des chemins absolus parce qu'il sert plusieurs racines
   sur l'hôte. Bird n'en a qu'une : le contexte d'environnement la nomme `/projet` (EN `/project`) ; un chemin absolu
   sous cette racine est accepté et ramené, tout autre chemin absolu est refusé (« hors du projet »). Le paramètre
   s'appelle `file_path` comme chez Qwen ; `path` reste un alias. *Pourquoi* : les données d'entraînement et le banc
   actuels utilisent des chemins relatifs ; on mesure l'effet du nom, pas d'une nouvelle convention.
3. **Descriptions courtes.** Les descriptions de Qwen sont longues ; on reprend la règle (le « quoi » et le refus
   précis) et on coupe le reste. Plafond : **schémas de tous les outils ≤ 2 500 jetons** (mesure :
   `scripts/code_prompt_size.py`, avant / après).
4. **Lire, chercher, éditer se font dans git côté serveur, sans aller-retour machine** ; ce qui exécute (shell, fond)
   se fait dans la machine. C'est la même séparation que `ExecutionEnvironment` (l'outil ne change pas, son lieu
   d'exécution oui), adaptée à une machine qui disparaît.

### 2.2 Le jeu d'outils

| Outil | Schéma (d'après Qwen Code 0.29.9, `fichier · symbole`) | Description (FR, résumé ; EN en parité) | Où il s'exécute |
|---|---|---|---|
| `run_shell_command` | `command` (requis), `is_background` (bool), `timeout` (entier, ms, 1–600 000, défaut 120 000), `description` (≤ 80 car.), `directory` (relatif au projet) · `chunk-C64ROE7T.js ShellTool` | « Lance une commande shell dans le dossier du projet sur la machine du projet (réseau : registres PyPI et npm seulement). Sortie et code de sortie. Pour un serveur ou une surveillance : `is_background: true`, sans `&` final. Les installations (pip, npm) se font au premier plan. » | `/v1/exec` `stream: true` (premier plan) ; `/v1/bg start` (fond) |
| `read_file` | `file_path` (requis), `offset` (0, exige `limit`), `limit` (≤ 1 000 lignes) · `chunk-5G3PA3RN.js ReadFileTool` | « Lit un fichier du projet, numéros de ligne, par pages. Lit aussi la sortie complète d'une commande coupée et celle d'une tâche de fond (`.bird/outputs/…`, `.bird/tasks/…`). » | git (serveur) ; chemins `.bird/…` : mémoire du tour ou `/v1/bg read` |
| `write_file` | `file_path`, `content` · `chunk-FIQEK4IV.js` (sans `record_as_artifact`) | « Crée un fichier ou le remplace entier. Un fichier existant doit avoir été lu. Long fichier : un squelette, puis `edit`. » | git (commit) → delta vers la machine |
| `edit` | `file_path`, `old_string`, `new_string`, `replace_all` (défaut false) · `chunk-3J5LKB73.js` | « Remplace un texte exact (une seule occurrence sauf `replace_all`). `old_string` vide sur un fichier absent le crée. » Erreur reprise mot pour mot : « 0 occurrence de old_string dans X. Rien n'a été modifié… Vérifie avec read_file. » | git (commit) → delta |
| `glob` | `pattern`, `path` · `chunk-XDBXFRNV.js` | « Fichiers du projet qui correspondent, les plus récemment modifiés d'abord. » | git |
| `grep_search` | `pattern` (regex), `glob`, `path`, `limit` · `chunk-LXMRLFWV.js RipGrepTool` ; sortie ≤ 20 000 car. | « Cherche dans les fichiers du projet. N'utilise jamais grep ou rg dans le shell pour cela. » | git |
| `list_directory` | `path`, `ignore[]` · `chunk-ODY4FIOU.js` | « Contenu d'un dossier du projet. » Les dossiers ignorés (`node_modules`…) sont signalés présents ou absents sur la machine, jamais listés | git + état de la copie de travail (dernière récolte) |
| `todo_write` | `todos[{id, content, status pending\|in_progress\|completed}]`, une seule en cours · `chunk-7TKKCV5T.js` | existant (`status done` reste un alias) | serveur |
| `task_stop` | `task_id` · `chunk-DZXDIRVC.js` | « Arrête une tâche de fond (jamais `pkill` / `killall`). » | `/v1/bg stop` puis récolte |
| `check_page` *(Bird)* | existant | existant ; sur l'Atelier, la page vient de la copie de travail (récoltée) ou de `dist/` | `/v1/check-page` du runner **partagé** (Chromium y est ; il n'est pas dans l'Atelier **[V]**) |
| `project_diff`, `project_undo` *(Bird)* | existants | existants (Qwen n'a pas de versions : c'est une force de Bird, on la garde) | git → delta |
| `request_environment` *(Bird, neuf)* | `level` (`atelier`), `reason` (≤ 200 car.) | « Demande à la personne de passer ce projet sur une machine qui peut installer des paquets. Ne l'appelle que si une installation est nécessaire. » Rend une carte de consentement ; le tour continue sur Calcul jusqu'au clic | serveur (carte signée) |

**Pas repris (et pourquoi)** : `monitor` (chaque ligne devient un message : trop cher pour 32 k ; l'avis de fin
suffit), `agent` / sous-agents (un seul emplacement de génération côté modèle **[V]** `env-agent-environment.md`),
`web_fetch` résumé par un second appel de modèle (déjà décidé : non), `manage_memory`, `exit_plan_mode`, modes
`yolo` / `auto` (le consentement passe par les cartes signées de Bird), attribution co-auteur git.

### 2.3 `run_shell_command` en détail

- **Premier plan** : `/v1/exec` `kind: shell`, `stream: true`, `code = SYNC_DELTA && cd project[/directory] && <command>`.
  Délai = `timeout` borné par `/healthz.limits.timeout_s` (Atelier : 600 s, déjà posé par le profil
  `RUNNER_MAX_TIMEOUT_S=600` **[V]** `deploy/atelier/atelier.py` ; le runner partagé reste à 120 s).
- **Texte rendu au modèle** (format Qwen, traduit) : `Dossier :` / `Sortie (stdout et stderr) :` / `Code de sortie :`
  / `Signal :` ; délai dépassé : « La commande a dépassé N ms avant de finir. Voici la sortie jusque-là. ».
- **Troncature** : au-delà de 30 000 caractères, **1/5 début + 4/5 fin** autour de « … [SORTIE COUPÉE] … », sortie
  entière gardée sous `.bird/outputs/r<n>.output` (lue par `read_file offset/limit`). Aujourd'hui `head_tail` garde
  1/3 + 2/3 (Kimi) **[V]** : le partage 1/5–4/5 est un **bras A/B** mesuré (la fin porte le résumé des tests).
- **Refus rendus au modèle, avant exécution** (module pur `shellguard.py`, § 7 P3) : `&` final avec ou sans
  `is_background` ; `sleep N` (N ≥ 2) au premier plan → « utilise `is_background` ; la fin te sera signalée »
  (échappatoire `# intentional-sleep:` reprise) ; `pkill`, `killall`, `kill -9 -1`, `kill $$` → « utilise
  `task_stop` » ; **installation avec `is_background: true`** → « Les installations de paquets se font au premier
  plan » (texte de `ContainerExecutionEnvironment`). Ces règles lisent la **commande que le modèle a choisie**, jamais
  le message de la personne : ce sont des garde-fous, pas un routage.
- **Indice de durée** (Qwen) : une commande qui dépasse max(1 s, délai/2) reçoit « la prochaine fois, utilise
  `is_background` ; ne la relance pas maintenant ».
- **Bascule au lieu de tuer** (runner v11, § 2.5) : à 180 s au premier plan, la commande passe en fond
  (`{"moved": "b…"}`) au lieu d'être tuée ; le modèle reçoit l'identifiant et l'avis de fin viendra.

### 2.4 Tâches de fond, serveur de dev, aperçu

- **Démarrer** : `/v1/bg start` (existe depuis v8 **[V]**), délai défaut 600 s, plafond `RUNNER_BG_MAX_S=7200` sur
  l'Atelier. Réponse immédiate au modèle, à la Qwen : identifiant, fichier de sortie `.bird/tasks/b….output`, et
  « Ne déduis pas l'état de la tâche du fichier de sortie : la fin te sera signalée ».
- **Vérifier un serveur de dev** : `run_shell_command` au premier plan avec `curl -fsS http://127.0.0.1:PORT/` ; le
  harnais exécute toute commande lancée pendant qu'une tâche tourne **dans les espaces de noms de cette tâche**
  (`join`, v8 **[V]**) : c'est l'équivalent exact de « curl au premier plan sur le même hôte » chez Qwen.
- **Lire la sortie** : `read_file` sur `.bird/tasks/b….output` → `/v1/bg read` (offset en octets converti en lignes
  par le harnais ; v11 écrit aussi le fichier dans la copie de travail, § 2.5).
- **Avis de fin** (`<task-notification>` de Qwen, `BG_ENDED` existe **[V]**) : injecté avant l'étape suivante, entre
  `<bird-harness>` : genre `shell`, statut, code de sortie, **les 2 000 derniers caractères** (Qwen : 8 192 octets ;
  réduit pour 32 k, mesuré) et le chemin du fichier.
- **Aperçu** : sous la CSP stricte, **le navigateur ne contacte jamais `*.up.railway.app`** (`env-DECISION.md` § 3.7).
  Le domaine public de la machine (port 8080, le runner) ne sert qu'au serveur de Bird. L'aperçu est donc :
  (a) **construction** (`npm run build`) → `dist/` récolté comme paquet d'aperçu, rendu par le cadre isolé existant
  (niveau 2, WP-E10 de la décision) ; (b) **`check_page`** sur ces fichiers, sur le runner partagé qui a Chromium ;
  (c) pour une app serveur, `curl` par `join` aujourd'hui, captures par `/v1/check-page` + `join` + `url` quand
  Chromium sera dans le point de reprise **[O]** (≈ +400 Mo, mémoire 1 Go). Un aperçu en direct (HMR) demande un
  domaine distinct de Bird : hors de ce plan.

### 2.5 Ce qui change dans le runner — Atelier seulement

`deploy/runner/runner.py` est le même fichier pour le service partagé et pour l'Atelier. Règle : **tout ajout est
éteint par défaut, allumé par une variable que seul le profil Atelier pose** (`deploy/atelier/atelier.py
variables()` et `lifecycle._spec`), et livré **par un nouveau point de reprise**, jamais par un redéploiement de
`bird-runner` (qui est d'ailleurs à ne pas redéployer, `docs/ATELIER.md` « Alerte ») :

| v11 | Variable (Atelier : `1`) | Effet | Pourquoi |
|---|---|---|---|
| sortie de fond dans un fichier | `RUNNER_BG_FILES` | chaque tâche écrit aussi `<session>/.bird/tasks/<id>.output` (+ `<id>.json` : statut, code, durée), plafond `RUNNER_BG_FILE_MB` (20) | Qwen : la sortie se relit par `read_file` après la fin de la tâche et après un redémarrage du runner ; aujourd'hui elle vit en mémoire (1 Mo de fin) **[V]** |
| bascule en fond | `RUNNER_PROMOTE_S` (180) | `/v1/exec` avec `"promote": true` : passé ce délai, la commande continue comme tâche de fond (`{"ok": true, "moved": "b…"}`) | Qwen promeut sans interrompre ; décision § 3.8 |
| bloc `env` de `/healthz` | `RUNNER_ENV_INFO` | `{"os": "Ubuntu 26.04", "python": "3.x", "node": "22.x", "npm": "10.x", "pip": "…"}` calculé au démarrage | contexte d'environnement sans commande supplémentaire au début du tour |

Livraison : `scripts/atelier_golden.py` copie le nouveau `runner.py` dans la machine de construction, joue
`deploy/atelier/selftest.py` (étendu aux trois points), capture `bird-runner-v11-<sha>` ; la variable
`BIRD_ATELIER_CHECKPOINT` change ; `--prune` retire v10 après une semaine. Test obligatoire : avec les trois variables
absentes, `/healthz` et les réponses de `/v1/exec` et `/v1/bg` sont **identiques octet pour octet** à v10
(`tests/test_runner_v11_off.py`). `deploy/atelier/start.sh` ne change pas (la règle `nft` et le lancement restent).

### 2.6 Console, battement de cœur, délais

- **Console** : chaque morceau du flux `/v1/exec` va à la carte console de Bird (`live["on_output"]` existe **[V]**) ;
  le modèle ne reçoit que le résultat final. Toutes les 10 s sans sortie, la carte affiche « toujours en cours (N s) »
  (le battement de Qwen), 15 s avant le délai « fin du délai dans 15 s ». Rien de cela n'entre dans le contexte.
- **Battement Railway** : le trafic HTTPS ne retient pas la machine, seul `sandboxHeartbeat` le fait **[V]**. Pendant
  une commande au premier plan, une tâche de fond vivante ou un tour actif, `Manager.keepalive` est appelé toutes les
  `idle_min / 3` minutes par un fil du harnais ; 0 machine détruite en pleine commande est un critère de recette.
- **Délais** : premier plan défaut 120 s, maximum 600 s (Atelier) ; fond 600 s par défaut, 7 200 s au plus ; quota
  de session 3 600 s de calcul par heure (`RUNNER_SESSION_RUN_S`) ; installation : premier plan seulement.

---

## 3. C : fichiers et synchronisation

### 3.1 Où vit le projet

| Lieu | Contenu | Durée |
|---|---|---|
| **Dépôt git côté serveur** (`codegit`) | la vérité : sources, données de taille admise, résultats récoltés ; un commit par changement | celle du projet |
| **Machine : `/work/<session>/project`** | la copie de travail : les mêmes fichiers + `node_modules`, `.venv`, `dist/`, caches, données lourdes | celle de la machine (détruite à l'inactivité) |
| **Machine : `/work/<session>/.bird/`** | manifeste de synchro (`head` connu), sorties des tâches | idem |

La session du runner est dérivée de la clé serveur du projet (`route.session_for`), jamais de l'identité de la
personne ; une machine = un compte + un projet **[V]**.

### 3.2 Quand on synchronise

| Moment | Sens | Comment |
|---|---|---|
| avant **chaque** commande (premier plan ou fond) | serveur → machine | `delta(repo, synced, head)` de `birds/envs/sync.py` (déjà spécifié, `env-DECISION.md` § 3.5) : seulement les chemins changés + `.bird_delta.json {base, head, removed}` ; le script de dépaquetage sort avec **97** si la copie n'est pas à `base` → envoi complet une fois. Remplace le zip complet envoyé à chaque `project_run` aujourd'hui (`SYNC`, `codegit_tools.py` **[V]**) |
| après **chaque** `edit` / `write_file` pendant qu'une tâche de fond tourne | serveur → machine | même delta, immédiatement (le serveur de dev voit le changement) ; sinon on attend la prochaine commande |
| après chaque commande au premier plan | machine → serveur | `harvest_command()` dans la même session (liste + zip des fichiers changés depuis le manifeste, règles d'ignorance), `accept()` côté serveur, **un commit** « Commande : `<commande>` », auteur « Bird · commande » ; rien si rien n'a changé |
| à la fin d'une tâche de fond, à `task_stop`, en fin de tour, avant `reap()` / `sleep` | machine → serveur | même récolte |

Ignorés par défaut (jamais commités) : `node_modules/`, `.venv/`, `__pycache__/`, `.cache/`, `.npm/`, `*.log`,
`.bird/`, + le `.gitignore` du projet. `dist/`, `build/`, `out/` ignorés → **paquet d'aperçu** à part. Fichier
> 10 Mo ou binaire non admis (modèle `.pkl`, gros CSV) : **non commité**, listé « sur la machine seulement » dans le
résultat de la commande et dans le panneau Session.

### 3.3 Conflits

1. Le serveur pousse avant chaque commande : une commande au premier plan voit toujours la dernière version.
2. Un fichier changé **à la fois** par une tâche de fond (formateur, générateur) et par `edit` depuis la dernière
   poussée : la version du **modèle** gagne (elle est déjà commitée et montrée) ; la version de la machine est
   commitée sur une branche de côté `bird/machine/<n>` et le modèle reçoit une note « X modifié aussi par la tâche
   b… : sa version est gardée dans … ».
3. La personne commite pendant le tour (éditeur du canevas) : la note `moved_note` existante **[V]** s'applique ;
   la poussée suivante part du nouveau `head`.
4. Copie de travail inconnue (machine neuve, code 97) : envoi complet, puis le contexte d'environnement dit
   « machine neuve : dépendances à réinstaller ».
5. Jamais de suppression récoltée d'un fichier que la machine n'a jamais reçu (on ne supprime que ce que le manifeste
   connaît).

### 3.4 Ce qui survit à la perte d'une machine

| Survit | Ne survit pas (se refait) |
|---|---|
| tout ce qui est commité : sources, fichiers créés par commandes et récoltés, lockfiles, petits jeux de données, figures | `node_modules`, `.venv`, paquets installés, `dist/` (sauf le dernier paquet d'aperçu, gardé côté serveur), processus, fichiers « machine seulement » |

Mesure à suivre : **temps de reprise** (machine du point de reprise + envoi complet + réinstallation par lockfile).
Option **[O]** à chiffrer après mesure : un point de reprise **par projet** à la mise en sommeil
(`sandboxCheckpointCreate` garde le disque, 2,6 à 6,4 s **[V]**) pour retrouver `node_modules` ; coût du stockage
**[U]**.

---

## 4. D : changements de la boucle (`birds/canvas/work.py`), chacun avec sa mesure

| # | Emprunt (Qwen Code 0.29.9) | Ce qui change dans Bird | Mesure qui le prouve |
|---|---|---|---|
| D1 | **Contexte d'environnement** au début du tour (`chunk-UPUO554T.js getEnvironmentContext`) | Un bloc `<bird-harness>` de ≤ 600 jetons : date, environnement (« Atelier : PyPI et npm » ou « Calcul : sans réseau, paquets préinstallés : numpy, pandas, scikit-learn… »), OS et versions (`/healthz.env`), limites (délais, fond), état de la copie de travail (neuve / reprise ; `node_modules` présent ou non), arbre de 20 entrées (sans `node_modules`, `.git`, `dist`), tâches de fond encore vivantes d'un tour précédent. **Placé après le prompt système fixe** pour garder le cache de préfixe (`next-boucle.md` § 3) | % de premières commandes justes (pas de « command not found », pas d'installation de ce qui est déjà là, bon gestionnaire de paquets) sur les 5 parcours ; jetons d'invite ajoutés ; taux de cache de préfixe (`scripts/cache_bench.py`) inchangé à ± 2 points |
| D2 | **Méthode Plan → Implement → Adapt → Verify → Report** (`chunk-E6HQUJLW.js buildDefaultBasePrompt`) | La section « Vérifier » de `PROTOCOL` reprend : « Trouve les commandes dans le README, le manifeste (package.json, pyproject…) ou les habitudes du projet. Ne suppose jamais les commandes standard. » ; « Avant d'utiliser une bibliothèque, vérifie… » existe déjà **[V]**. Ajout : « Un serveur : `is_background: true`, puis vérifie-le par une requête. » | parcours « lance les tests et corrige » : la commande de test lancée est celle du manifeste (oui/non) ; nombre de commandes de test essayées avant la bonne |
| D3 | **Avis de fin de tâche** (`<task-notification>`) et **porte de fin** étendue | Avis injecté (§ 2.4). La porte de fin (existe **[V]**) refuse « fait » si une tâche de fond lancée pour un serveur n'a jamais reçu de requête réussie, ou si une commande d'installation a échoué ; elle relance elle-même la dernière commande de **test** (pas « la dernière commande quelle qu'elle soit », `next-boucle.md` § 6) | taux de « fait » faux (jugé par le critère du harnais de chaque parcours) avant / après ; générations dépensées par la porte |
| D4 | **Gardes de boucle propres au shell** (`VALIDATION_RETRY_LOOP_THRESHOLD = 3`, refus du `sleep`, « Wasted call — unchanged since last read », indice de durée) | `REPEAT_*` / `SAME_TOOL_ERROR` existent **[V]** ; ajout : lecture d'un fichier de sortie de tâche inchangé → « inchangé depuis ta dernière lecture : attends l'avis de fin » ; même commande relancée après un délai dépassé → refus + indice `is_background` ; `sleep` refusé (§ 2.3) | appels répétés par parcours ; générations « d'attente » (sondages) par parcours ; secondes murales |
| D5 | **Compaction** (déjà portée : `ChatCompressionService`, microcompaction 5 résultats **[V]**) | Seul changement : `run_shell_command`, `read_file` des sorties, `glob`, `grep_search` entrent dans la liste microcompactée ; après compaction, restaurer aussi **la dernière sortie d'échec** (pas seulement les fichiers lus) | jeu 3D multi-tours et test « fenêtre forcée à 14 000 » : réussite, plus grand « invite + max_tokens » ≤ fenêtre, compactions par tour |

Non repris : vérification « qui parle ensuite » (éteinte par défaut chez Qwen), plafond `maxToolCallsPerTurn`
(nos budgets `WorkPolicy` le couvrent), résumé des sorties d'outils par un second appel de modèle.

---

## 5. E : routage Atelier ou Calcul

1. **Le niveau est une propriété du projet, pas une décision par message.** `resolver.resolve` lit la politique
   (`pick` : projet, puis défaut du compte, puis intégré) **[V]** et rend Calcul ou Atelier (avec `fallback` si
   l'Atelier manque : `atelier_preparing`, `atelier_queued`…). Le tour exécute **tous** ses appels au même endroit.
2. **Le modèle voit où il travaille** (D1) et décide en conséquence : sur Calcul, il utilise ce qui est préinstallé
   (pandas, scikit-learn, matplotlib sont dans l'image du runner partagé **[V]** `deploy/runner/Dockerfile`) ; s'il
   lui faut un paquet absent, il appelle `request_environment` → carte « Passer ce projet en Atelier » (signée, la
   personne clique ; `docs/ENVIRONMENTS-POLICY.md` § 9 : le modèle n'a aucun outil qui écrit une politique).
3. **Garde-fou, pas routage** : si le modèle lance quand même `pip install` sur Calcul, `install_request` lit la
   commande et rend la `Refusal` structurée `install_needs_atelier` (`needs_level`, `ran: false`) **[V]** ; le modèle
   sait alors qu'il doit demander. Le `_INSTALL` de `work.py` reste un indice pour la porte de fin.
4. **Sans projet** (chat simple, visiteur) : Calcul seulement ; `install_needs_project`. Créer un projet pour obtenir
   un Atelier reste un geste de la personne.
5. **Panneau Session** : affiche le niveau du tour, l'état de la machine, et le dernier `fallback` en mots.
6. **Le 4B** : aucun changement. Il ne lance jamais la boucle de travail (`Autonomy.work_loop`, `agentsystem.py`
   **[V]**), ne voit aucun de ces outils, et ses prompts restent ceux de l'entraînement octet pour octet. Le routage
   du message vers la boucle de travail reste celui d'aujourd'hui (canevas code ouvert / projet).
7. **Catalogue et entraînement** (règle `CLAUDE.md` : « un nouveau module = une entrée de catalogue + des exemples
   d'entraînement + des cas d'évaluation ») : entrée de catalogue pour chaque outil renommé et pour
   `request_environment` ; exemples d'entraînement (appels natifs, chemins relatifs, fond + `curl` + `task_stop`,
   refus d'installation → `request_environment`) ; cas d'évaluation au banc des déclenchements, dont des **faux
   déclenchements** (« explique ce que fait `pip install` » ne doit appeler ni `run_shell_command` ni
   `request_environment`).

---

## 6. Les parcours mesurés et les chiffres à noter

Script neuf `scripts/atelier_journeys.py` (lot P1), mêmes conventions que `work_loop_eval.py` : sortie JSON +
Markdown dans `docs/measures/atelier-journeys-<date>-{avant,apres}.{json,md}`. Chaque parcours a un **critère du
harnais** (vérifié par Bird, jamais par la phrase du modèle).

| # | Parcours | Projet de départ | Critère du harnais |
|---|---|---|---|
| J1 | « installe pandas et analyse ce CSV » | CSV de 5 000 lignes (fixture) | sur l'Atelier : `pip install` code 0, passerelle `pypi.org` vue dans `egress` ; les trois chiffres demandés égaux à ceux que le harnais calcule ; figure PNG récoltée et rendue en widget depuis le résultat d'outil |
| J2 | « crée une app Vite + React, lance-la et vérifie-la » | vide | `npm install` code 0 ; tâche de fond vivante ; `curl` par `join` → 200 avec `<div id="root">` ; `npm run build` → `dist/` récolté ; `check_page` sans erreur console à 360 et 1 280 px ; tâche arrêtée par `task_stop` en fin de tour. Risques **[U]** : binaires d'`esbuild` / `rollup` avec `ignore-scripts`, mémoire 1 Go |
| J3 | « lance les tests du projet et corrige ce qui échoue » | projet Python à 3 tests rouges, `pytest` déclaré mais non installé | commande de test lue dans le manifeste ; le harnais relance les tests lui-même : tous verts ; aucun test supprimé ou affaibli (diff vérifié) |
| J4 | « entraîne un petit modèle scikit-learn sur ce jeu » | CSV de classification (fixture) | `scikit-learn` installé (Atelier) ou préinstallé (Calcul) ; le harnais relance le script d'évaluation : exactitude ≥ seuil de la fixture ; matrice de confusion récoltée en figure ; fichier modèle listé « sur la machine seulement » s'il dépasse la limite |
| J5 | mini-jeu 3D en plusieurs tours (`scripts/multiturn_code_eval.py`, 4 tours : créer, score, niveau 2, corriger un défaut) | vide | à chaque tour : nouvelle version visible (continuité), `check_page` vert, pas de régression des tours précédents ; entre les tours 2 et 3, la machine est **détruite exprès** : le tour 3 repart d'une machine neuve sans perte de source |

**À noter pour chaque parcours, avant et après** (médiane de 3 passages ; même modèle `bird-35b-fast`, même
fenêtre 32 768) :

| Chiffre | Pourquoi |
|---|---|
| réussite au critère du harnais (x/3) | le résultat |
| « fait » faux (le modèle conclut, le critère échoue) | honnêteté (D3) |
| générations, appels d'outils, appels refusés (schéma, `edit` sans correspondance, garde shell) | fiabilité des outils (B) |
| appels répétés / générations de sondage | D4 |
| jetons d'invite par étape (moyenne, max) et taux de cache de préfixe | D1, D5, coût |
| secondes murales, dont attente machine (`ensure`) et synchro | latence |
| octets synchronisés vers la machine / récoltés, commits de récolte | C |
| temps de reprise après perte de machine (J5) | C |
| machines détruites en pleine commande (doit être 0) | battement |
| mémoire maximale de la machine (`/proc/meminfo` par commande) | risque 1 Go |

**Avant** = aujourd'hui (Calcul, outils `project_*`, zip complet à chaque commande). J1 et J2 y échouent par
construction (pas de réseau) : on note alors la **qualité du refus** (le modèle explique-t-il qu'il faut l'Atelier ?).
**Après** = Atelier + outils Qwen. Un **bras intermédiaire** (Atelier + outils `project_*`) sépare l'effet de la
machine de celui des noms d'outils (`BIRD_WORK_TOOLSET=project|qwen`).

Bancs fixes à rejouer à chaque lot touchant prompt, outils ou routage, chiffres notés dans le compte rendu du lot :
`.venv/bin/python -I scripts/trigger_bench.py` (**ne régresse jamais**), `scripts/work_loop_eval.py` (5/5
aujourd'hui), `scripts/edit_failures_eval.py`, `scripts/project_create_eval.py`, `scripts/multiturn_code_eval.py`,
`scripts/code_prompt_size.py`, `pytest -q`, `ruff check birds tests scripts`.

---

## 7. F : lots de travail (fichiers disjoints, dans l'ordre)

### 7.1 Fichiers occupés par d'autres lots aujourd'hui

`birds/canvas/work.py`, `birds/web/codegit_tools.py`, `birds/web/canvas_work.py`, `birds/harness/**` (dont
`runner.py`, `tools/actions.py`, `catalog.py`, `coerce.py`), Studio, présentations (lots agent multi-tours
`wf_f44fa961-d5a`, Studio, présentations natives), et **`deploy/atelier/**`, `birds/workshop/lifecycle.py`,
`scripts/atelier_golden.py`** (lot « préparation Atelier » `wf_00b07c5b-04d` : point de reprise refait, réserve
chaude, battement). Les lots **P5 à P9** ne démarrent qu'après la fin et la revue de ces lots, sur leur état final.

### 7.2 Peuvent partir maintenant (fichiers neufs uniquement)

| Lot | Fichiers (neufs) | Contenu | Tests | Mesure |
|---|---|---|---|---|
| **P0** Attribution | `NOTICE` | Qwen Code (Apache-2.0, Qwen Team ; Gemini CLI, Google LLC), Kimi Code (MIT), autres reprises déjà citées dans le code | — | — |
| **P1** Parcours « avant » | `scripts/atelier_journeys.py`, `tests/fixtures/atelier/**` (CSV, projet à tests rouges, jeu de classification), `tests/test_atelier_journeys.py` | les 5 parcours, les critères du harnais, les chiffres du § 6 ; bras `project` / `qwen`, environnement `calcul` / `atelier` | critères testés sur des sorties enregistrées (sans modèle) | **mesure « avant »** sur Calcul, notée dans `docs/measures/atelier-journeys-<date>-avant.md` |
| **P2** Synchro | `birds/envs/sync.py`, `tests/test_envs_sync.py` | `delta`, script de dépaquetage (sortie 97), `harvest_command`, `accept` (pas de lien, pas de `..`, pas de `.git`, ignorés, limites), règle de conflit § 3.3 | unitaires + **vrai runner local** (comme `tests/test_atelier_service.py`) : aller-retour, machine neuve → 97 → envoi complet, fichier supprimé, lien refusé | octets envoyés par commande : zip complet d'aujourd'hui vs delta, sur J3 et J5 |
| **P3** Gardes et sorties du shell | `birds/workshop/shellguard.py`, `tests/test_shellguard.py` | refus `&`, `sleep`, `pkill`/`killall`, installation en fond ; indice de durée ; troncature 1/5–4/5 avec chemin de la sortie entière ; textes FR/EN reprenant Qwen (attribution) | table de commandes → décision ; **faux positifs** (`sleep 0.5`, `echo "&"`, `pkill` dans une chaîne) | — (mesuré en P6) |
| **P4** Correspondance d'`edit` | `birds/canvas/editmatch.py`, `tests/test_editmatch.py` | la cascade déterministe de Qwen : littéral → équivalents Unicode (tirets, guillemets, espaces insécables) → par lignes (tel quel, `trimEnd`, normalisé) → `\uXXXX` → suppression avec la fin de ligne → reprise après lecture périmée si une seule correspondance ; messages d'erreur exacts | cas tirés de `scripts/edit_failures_eval.py` | `edit_failures_eval.py` : taux d'`edit` sans correspondance avant / après (branchement en P6) |
| **P5a** Exécuteur Atelier | `birds/workshop/workspace.py`, `tests/test_workshop_workspace.py` | `Workspace` : `ensure` via `Manager`, session du projet, `exec` en flux, `bg` (start/read/stop/list), synchro P2 avant / récolte après, fil de battement (`idle_min/3`), sonde d'environnement (`/healthz.env` ou une commande `uname; python3 -V; node -v` mise en cache par machine), sortie entière gardée (`.bird/outputs`) ; même interface pour Calcul (runner partagé) et Atelier | `FakeDriver` + vrai runner local avec le profil Atelier ; machine qui disparaît en pleine commande → erreur propre, recréation au tour suivant ; `BIRD_ATELIER_LIVE=1` : une vraie machine | latence par appel (médiane), temps de reprise |

### 7.3 Après les lots en cours (dans cet ordre)

| Lot | Fichiers | Contenu | Tests | Mesure |
|---|---|---|---|---|
| **P5b** Runner v11 (Atelier seulement) | `deploy/runner/runner.py`, `deploy/atelier/atelier.py`, `deploy/atelier/selftest.py`, `scripts/atelier_golden.py`, `tests/test_runner_v11_off.py`, `tests/test_atelier_service.py` | les trois ajouts du § 2.5 derrière leurs variables ; profil Atelier qui les pose ; preuve étendue ; nouveau point de reprise `bird-runner-v11-<sha>` | **v11 éteint = v10 octet pour octet** ; preuve `ok` dans une vraie machine | durée de reprise inchangée (3,6–5,7 s **[V]**) ; mémoire de base |
| **P6** Outils Qwen | `birds/web/atelier_tools.py` (neuf), `tests/test_atelier_tools.py` | les outils du § 2.2 sur `Workspace` (P5a) et le dépôt git, en réutilisant les fonctions de `codegit_tools.py` par import (lecture par pages, recherche, commit, cartes) sans les modifier ; P3 et P4 branchés ; `request_environment` (carte) | chaque outil : schéma, refus exacts, chemins hors projet, alias `project_*` ; un parcours J3 complet contre un faux modèle scripté | `code_prompt_size.py` (≤ 2 500 jetons de schémas) ; `edit_failures_eval.py` |
| **P7** Branchement | `birds/web/codegit_tools.py` (`work_tools` choisit `atelier_tools` selon `BIRD_WORK_TOOLSET` et la résolution), `birds/web/canvas_work.py` (résolution du tour, carte console en flux, carte de consentement), `birds/web/server.py`, `birds/web/session_web.py`, `birds/harness/runner.py` (battement pendant les commandes), `birds/harness/tools/actions.py` (`install_needs_project`), `birds/web/accounts.py` (`destroy_account`) | la liste « Reste à brancher » de `docs/ATELIER.md` (points 1 à 7) + le choix du jeu d'outils ; derrière `BIRD_ATELIER` (`0` → `owner` → `1`) | `pytest -q` complet ; parcours de bout en bout avec `FakeDriver` + runner local | **mesure « après »** des 5 parcours, bras `project` et `qwen`, sur Atelier réel ; banc des déclenchements |
| **P8** Boucle | `birds/canvas/work.py`, `tests/test_work_qwen.py` | D1 à D5 du § 4 ; `PROTOCOL` FR/EN avec attribution | tests unitaires par point (bloc d'environnement ≤ 600 jetons, avis de fin, porte de fin « serveur jamais vérifié », refus de relecture inchangée) | chaque point mesuré seul (interrupteur par point) sur J2, J3, J5 + `work_loop_eval.py` + cache de préfixe |
| **P9** Catalogue et entraînement | `birds/harness/catalog.py`, `birds/harness/coerce.py` (alias `path`→`file_path`, `edits[]`→`edit`), données d'entraînement de la boucle (`scripts/build_work_v2.py` et ses sorties), cas du banc des déclenchements | entrées de catalogue, exemples d'appels natifs, cas d'évaluation et faux déclenchements (§ 5.7) | banc + `pytest` | banc des déclenchements **sans régression** ; taux d'appels mal formés avant / après |
| **P10** Documentation et recette | `docs/ATELIER.md`, `docs/CODE_PROJECTS.md`, `docs/measures/atelier-journeys-<date>-apres.md` | ce qui est branché, chiffres avant / après, captures de la carte console et du panneau Session (light/dark, 360 px et bureau) regardées avant livraison | — | tableau final § 6 |

**Ordre** : P0–P4 et P5a tout de suite et en parallèle (aucun fichier commun) → P1 mesure « avant » dès qu'il est
prêt → fin des lots en cours → P5b (point de reprise) → P6 → P7 (mesure « après », bras `project` puis `qwen`) → P8
point par point → P9 → P10. Ouverture : `BIRD_ATELIER=owner` après P7, `1` (comptes inscrits, plafonds en place)
après P10 et la revue.

---

## 8. Risques et décisions ouvertes

| Risque / question | Effet | Réponse prévue |
|---|---|---|
| Mémoire réelle ≈ 1 Go pour 2 Go demandés **[V]** | `npm install` + Vite + Node peuvent manquer de mémoire (J2) | mesurer en P1/P7 (`/proc/meminfo`) ; demander à Railway le plafond **[O]** |
| `npm` avec `ignore-scripts` : binaires d'`esbuild` / `rollup` **[U]** | Vite peut ne pas démarrer | prouvé dans la preuve P5b ; sinon liste blanche de scripts d'installation **[O]** (§ 8.8 de la décision) |
| Chromium absent de l'Atelier **[V]** | pas de captures d'une app serveur | `check_page` sur le runner partagé avec `dist/` ; Chromium dans le point de reprise = décision **[O]** |
| Machine détruite à chaque inactivité, pas de réveil **[V]** | réinstallation à chaque reprise | lockfiles commités, temps de reprise mesuré ; point de reprise par projet **[O]** |
| Renommage des outils | données d'entraînement et banc construits sur `project_*` | alias acceptés, bras A/B, P9 avant toute bascule par défaut |
| Un seul emplacement de génération côté modèle **[V]** | parcours lents en concurrence avec le chat | mesures hors heures ; `BIRD_WORK_SLOTS` (décision § 3.8) |
| Limite d'appels Railway 1 000/h **[V]** | battements + états sur beaucoup de machines | battement au tiers de l'inactivité seulement pendant l'usage ; compté par `Manager` |
