# Le bac à sable de Qwen Code, lu dans ses sources : étude fusionnée et écarts avec l'Atelier de Bird

Demande du propriétaire : « pour la sandbox il faut vraiment le niveau de qwen code regarde bien comment ca marche ».

Cette étude fusionne quatre lectures du code source de Qwen Code. Le dépôt lu est `QwenLM/qwen-code`, révision
`2252cd31`, version publiée 0.29.9, licence Apache-2.0. Les quatre lectures datent du 11/12/2026 :

| Note | Domaine |
|---|---|
| `docs/audit/2026-12-11/qwencode-deep-exec.md` | exécution, isolation, arrêt, sorties, tâches de fond, réseau |
| `docs/audit/2026-12-11/qwencode-deep-hosted.md` | runtime hébergé (Managed Agent), cycle de vie, capacité, image d'exécution |
| `docs/audit/2026-12-11/qwencode-deep-preview.md` | aperçu, fichiers, différences, captures, interface |
| `docs/audit/2026-12-11/qwencode-deep-loop.md` | boucle de l'agent, outils, arrêts, compaction, méthode de mesure |

Autres sources lues :

- `qwencode-atelier-PLAN.md` : décisions A à F, lots P0 à P10, parcours J1 à J5 ;
- `qwencode-engine-spike.md` : la vraie CLI Qwen Code dans une machine de l'Atelier ;
- `docs/ATELIER.md` ;
- `REPRISE.md` : état du 12/12, 00:45 UTC ;
- le code de Bird au commit `cfd8139`.

Les détails, citations longues et tables complètes restent dans les quatre notes : ce document les résume, les
corrige quand il le faut et en tire les écarts et le plan.

**Marques**

| Marque | Sens |
|---|---|
| **[V]** | lu dans le code de Qwen Code (la note hébergée écrit **[C]**) |
| **[D]** | documentation ou conception de Qwen, non vérifiée dans le code |
| **[M]** | chiffre mesuré par l'équipe Qwen, non refait ici |
| **[B]** | constaté dans le code de Bird (`chemin` l. N, au commit `cfd8139`) |
| **[U]** | non vérifié |

**Conventions**

- Chemins Qwen relatifs à la racine du dépôt Qwen Code ; `H/` = `packages/harness/core/src/`.
- Code repris : en-tête « Adapted from Qwen Code (Apache-2.0), `<chemin>`@2252cd31 », licence d'origine gardée,
  ligne dans `NOTICE` (lot R0).

---

## Vue d'ensemble

### Deux noyaux, cinq bacs à sable, un runtime hébergé

**Deux noyaux dans le même dépôt.**

- **Le noyau publié** `packages/core` (0.29.9) a les outils `run_shell_command`, `read_file`, `write_file`, `edit`,
  `glob`, `grep_search`, `list_directory`, `todo_write`… C'est ce que les gens installent. C'est aussi ce que le lot
  moteur de Bird embarque dans la machine. **[V]**
- **Le nouveau noyau** `packages/harness/core` (1.0.0-rc.0, privé) a les outils `Bash`, `Read`, `Write`, `Edit`,
  `Glob`, `Grep`, `TodoWrite`, `Agent`, `Monitor`. **[V]**
  - Ses prompts et descriptions d'outils reprennent mot pour mot ceux d'un outil de code tiers (note boucle § 1.2).
  - Bird en **porte les mécanismes, jamais les textes**. Les prompts de Bird sont écrits par Bird, en français
    d'abord.

**Pas un bac à sable, cinq**, avec une même règle écrite partout : « A failed admission or launch never falls back to
an unconfined command » (`docs/design/2026-09-16-runtime-shell-sandbox.md`) **[D]**, appliquée par
`admitShellSandbox` **[V]**. Les cinq niveaux sont détaillés dans « Exécution et isolation ».

**Un runtime hébergé.** Il se compose de :

- un plan de contrôle Java ;
- des « Hosted Harness » Node qui tirent le travail ;
- un Runtime Broker qui place des workers d'outils.

Sa règle : **rien d'incertain n'est rejoué** (« it never replays the call »,
`packages/managed-agent-server/docs/runtime-broker.md`) **[D]**.

**Une image d'exécution** `deploy/kubernetes/runtime.Dockerfile` : un Node 22 « slim », 18 paquets apt, Java 21, pas
de `bwrap`.

### Où en est Bird

L'Atelier : chaque compte inscrit reçoit une machine Railway (VM) pour son projet. Elle démarre depuis un point de
reprise doré, `bird-runner-v10-35126aab-browser`. Le Bird Runner v10 y enferme chaque session :

- espaces de noms utilisateur, montage, processus et réseau, avec `lo` seul ;
- une passerelle de paquets limitée à `pypi.org`, `files.pythonhosted.org` et `registry.npmjs.org` ;
- une règle `nft` qui ne laisse sortir par `eth0` que root.

Autour de la machine :

- une réserve chaude de 2 machines ;
- un battement de cœur ;
- des plafonds : 2 machines par compte, 40 en tout.

Git côté serveur est la vérité. `/work/<session>/project` n'est qu'une copie de travail, synchronisée par
`birds/envs/sync.py` (envoi du delta, récolte, acceptation).

**Bird est déjà devant Qwen Code** sur six points :

1. **Le confinement réseau et processus.** Qwen exécute ses outils avec les droits du serveur et sans `NetworkPolicy`
   **[V]**.
2. **Les quotas.** Qwen n'a presque aucune limite de ressources (note exec § 15).
3. **Le contrôle automatique des pages.** `birds/canvas/pagecheck.py` vérifie à 360 et 1 280 px, en sombre, et lit les
   erreurs JS ; Qwen n'a rien d'équivalent dans son harnais.
4. **Les projets de départ** (`bird-new vite-react`).
5. **La boîte à outils documentaire** : LibreOffice, pandoc, ffmpeg, ImageMagick, Chromium, PostgreSQL, pandas…
6. **La vérité git côté serveur.**

**Qwen Code est devant** sur six points :

1. **La sémantique des commandes.**
   - Une commande au délai dépassé passe au fond au lieu de mourir.
   - Une issue inconnue n'est jamais rejouée.
   - L'arrêt se fait en deux temps.
   - La sortie complète est gardée sur disque.
2. **Les notifications de fond**, avec la fin de la sortie.
3. **Le cycle de vie de la machine** : création idempotente, génération, préparation dès l'admission du tour, vidange.
4. **La forme du confinement** : seccomp contre les espaces utilisateur imbriqués, `cap-drop`, `--clearenv`.
5. **Les versions figées de l'aperçu** et l'état « en préparation » des cartes d'outils.
6. **Plusieurs gardes de la boucle** : bloc d'environnement en delta, fraîcheur des lectures, budget par paliers.

La liste classée est dans « Écarts avec Bird ».

### Ce qui a changé depuis les quatre notes

- **Contexte du modèle.** La production est passée à 262 144 jetons, partagés entre deux emplacements (`REPRISE.md`,
  00:25 UTC). Les notes raisonnaient à 32 768.
  - Les écarts « sortie sur disque » et « compaction » restent justifiés : coût, latence, cache de préfixe, et un
    petit modèle se perd dans 60 000 caractères de journal.
  - Leurs **seuils sont à remesurer**.
- **Deux bras de moteur.**
  - **Le bras bird** : la boucle de Bird (`birds/canvas/work.py`) et les outils de l'Atelier
    (`birds/workshop/agent_tools.py`, `BIRD_WORK_TOOLSET=project|qwen`).
  - **Le bras moteur** : la vraie CLI Qwen Code, construite depuis ses sources et durcie, dans la machine
    (`BIRD_ATELIER_ENGINE=upstream|bird`, lot `wf_12fa98ef-da5`). Le lot `wf_4f5e01e2-2cc` en fait l'agent du mode
    Agent (`BIRD_AGENT_ENGINE=engine|bird`).
  - Les écarts de la **machine** (exécution, isolation, cycle de vie, image, aperçu) valent pour **les deux bras**.
  - Ceux de la **boucle et des outils** valent pour le **bras bird seulement**, puisque le bras moteur apporte la
    boucle de Qwen.
- **Correction de la note hébergée (§ 7, point 3).** La création d'un bac à sable Railway ne porte **ni nom ni
  libellé** : `create_input` envoie environnement, domaines, isolation réseau, délai d'inactivité, ressources,
  variables, gabarit et région (`birds/workshop/railway.py` l. 193-209) **[B]**.
  - « Chercher le libellé `bird-<12 hex>` » est donc impossible.
  - `machine_name()` de `deploy/atelier/atelier.py` nomme des services Railway (`Fleet`), pas les bacs à sable de
    `RailwayDriver`.
  - L'idempotence passe par un balayage des orphelins (écart E8).

---

## Exécution et isolation

Source détaillée : `qwencode-deep-exec.md` § 1-17.

### Les cinq niveaux

| # | Niveau | Fichiers | Réseau | Limites |
|---|---|---|---|---|
| a | bwrap au niveau de l'outil | `packages/core/src/sandbox/bwrap-execution.ts`, `sandbox-execution.ts`, `bwrap-relay.ts`, `runtime-shell-policy.ts` **[V]** | ouvert, ou `--unshare-net` | aucune : ni rlimit, ni seccomp |
| b | bwrap « racine privée » (shell hébergé géré) | `packages/core/src/sandbox/private-root-bwrap.ts`, `packages/cli/src/serve/managed-private-root.ts` **[V]** | toujours `--unshare-net` | sortie tamponnée 64 KiB, délai ≤ 600 000 ms |
| c | verify-pr (revue de PR non fiables) | `scripts/verify-pr-bwrap-host.mjs`, 3 593 lignes **[V]** | `--unshare-all`, modèle joint par socket UNIX | prlimit `--fsize` 4 GiB, délai 1 800 s, seccomp |
| d | microVM (Firecracker, vfkit, VM d'un fournisseur) | `docs/design/2026-11-23-verify-pr-tiered-microvm.md` **[D]** | pas de carte réseau, vsock | ceux de la VM |
| e | conteneur Docker ou Podman | `packages/core/src/services/container-execution-environment.ts` **[V]** | `--network none`, sauf un travailleur séparé pour une installation (`isPackageInstallation`) | aucune limite de mémoire, de pids ni de CPU |

**Arguments qui comptent**

- **(a)** `--ro-bind / /` et `--unshare-pid` ; `--unshare-net` est optionnel. Le repli Landlock ne ferme pas le
  réseau, et Qwen le refuse lui-même dans ce cas.
- **(b)** `--unshare-user --disable-userns --cap-drop ALL --new-session --clearenv`. Les binaires sont épinglés par
  `dev:ino`.
- **(c)** `--tmpfs /`, `/usr` en lecture seule, `/etc` synthétisé, et un filtre seccomp
  (`buildNestedUsernsSeccompBpf`) :
  - il refuse `CLONE_NEWUSER` ;
  - il fait répondre `ENOSYS` à `clone3`, qui force le repli sur `clone`, filtrable.

### Issue non confirmée, jamais relancée

`packages/core/src/sandbox/sandbox-status.ts` l. 31 **[V]** : « Sandbox execution status could not be confirmed. The
command may have run; do not automatically retry it. » Le runtime hébergé applique la même règle : état `UNKNOWN`,
réglé seulement par le runtime d'origine (`RuntimeExecutionReconciler.java`). Le README dit l. 2275 : « An in-flight
Shell call and unknown external effects stay blocked rather than replayed » **[D]**.

### Arrêt en deux temps

Source : `H/utils/process-utils.ts` l. 20, `SIGKILL_TIMEOUT_MS = 1500` **[V]**.

1. `SIGTERM` au chef, au groupe, et aux descendants relevés par `ps` avant l'envoi.
2. Sondage toutes les 100 ms.
3. Puis `SIGKILL`.

`H/services/detachedProcessGuard.ts` tue les groupes inscrits quand l'hôte meurt, identifiés par pid **et** heure de
démarrage.

### Délais

Source : `H/tools/definitions/dynamic-declaration-helpers.ts` **[V]**.

| Cas | Défaut | Maximum |
|---|---|---|
| premier plan | 120 000 ms | 600 000 ms |
| arrière-plan | 600 000 ms | 7 200 000 ms |

- **Nouveau noyau.**
  - Une commande au délai dépassé **passe au fond** si c'est permis (`ShellCommand.ts`).
  - Un `sleep` d'au moins **25 s** en tête part au fond d'office.
- **Noyau publié** (`docs/design/shell-timeout-error-semantics.md` **[D]**, appliqué dans `shell-result.ts` **[V]**).
  - Le délai dépassé est une **erreur** qui porte la sortie partielle : « Command timed out after Ns and was
    terminated. »
  - La première cause gagne : délai, annulation et plafond disque ne se masquent pas.
  - L'interface est prévenue 15 s avant le délai.

### Sortie

Source : `H/utils/shellOutputPolicy.ts` et `H/tools/shell-result.ts:385-395` **[V]**.

| Réglage | Valeur |
|---|---|
| texte remis en ligne au modèle | 30 000 octets |
| au-delà : sortie complète sur disque | jusqu'à 64 MiB |
| aperçu « tête + queue », avec « … middle omitted … » | 2 000 caractères |
| plafond disque (`diskOutput.ts`) | 5 GB |

### Codes de sortie qui ne sont pas des échecs

Source : `H/tools/shell-exit-status.ts:34-45` **[V]**. Le code 1 est lu comme une réponse, sans lire la sortie, pour :

- `grep`, `rg`, `git grep` ;
- `find` ;
- `diff`, `git diff` ;
- `test` et `[`.

`H/tools/shell-file-state.ts:110` ajoute l'indice « fichiers déjà lus que cette commande a modifiés ».

### Tâches de fond

- **Le noyau publié** (`packages/core/src/services/backgroundShellRegistry.ts`) met **8 192 octets de fin de sortie**
  dans la notification XML.
- **Le nouveau noyau** (`H/services/taskNotification.ts`) normalise les statuts : `completed`, `failed`, `killed`,
  `stopped`. Il ne notifie pas un arrêt voulu et utilise la priorité `later`.
- **Détection de blocage** (`H/services/stallDetection.ts`) : après 45 s sans sortie, il cherche des motifs d'invite.
- **Monitor** (`H/services/monitorEventPipeline.ts`) :
  - seau de 10 jetons, un de plus toutes les 2 s ;
  - 500 caractères par ligne, 3 000 par lot ;
  - arrêt après 30 s de surcharge.

### Réseau des dépendances

Source : `scripts/verify-pr-vm-dep-gateway.mjs` **[V]**. C'est un miroir, pas un tunnel :

- GET et HEAD seulement, CONNECT refusé ;
- jeton par tour, routes `/t/<jeton>/<pypi|npm>/…` ;
- en-têtes en liste blanche, IP épinglées, 5 redirections revalidées au plus ;
- limites : 16 connexions, 500 requêtes, 128 MiB par réponse, 512 MiB en tout.

`packages/network-policy` fait 220 lignes. Le chart Kubernetes n'a **aucune** `NetworkPolicy` **[V]**.

### Limites de ressources : Bird au-dessus

Note exec § 15, profil Atelier lu dans `birds/workshop/__init__.py` l. 51-55 **[B]** :

| Limite | Qwen (tous niveaux) | Bird Runner v10, profil Atelier |
|---|---|---|
| mémoire | aucune | `RUNNER_MEM_MB` 1 536 par processus (`RLIMIT_DATA`), 2 exécutions par session |
| CPU | aucune | `RUNNER_CPU_S` 1 800 s par processus ; `RUNNER_SESSION_RUN_S` 3 600 s par session et par heure |
| processus | `--nproc` optionnel (c) | `NPROC` 256 + espace PID (`deploy/runner/runner.py` l. 211) |
| fichier | 4 GiB (c) | `RLIMIT_FSIZE` **50 MB** : `RUNNER_FILE_MB` n'est pas posé, le défaut l. 118 s'applique |
| disque | tmpfs (b, c) ; sortie 5 GB | `RUNNER_SESSION_MB` 1 500 ; `/tmp` en mémoire de 128 MB par exécution (`RUNNER_TMP_MB`, l. 126) |
| descripteurs | aucune | `NOFILE` 256, codé en dur (l. 208) |
| délai | 600 s (b), 1 800 s (c) | 600 s au premier plan, 7 200 s en fond |

Bird est au-dessus pour la sûreté. Certaines de ses limites **bloquent pourtant des tâches que Qwen réussit** :
grosse roue Python, entraînement long, serveur de dev qui tourne une heure. C'est l'écart E3.

### Bird face à ce chapitre

| Sujet | Bird aujourd'hui | Bilan |
|---|---|---|
| groupe de processus, pas de TTY | `start_new_session=True`, `stdin=DEVNULL` (`deploy/runner/runner.py` l. 901-903, l. 985) **[B]** | au niveau de `--new-session`, sans risque TIOCSTI |
| arrêt | `os.killpg(SIGKILL)` immédiat (l. 522-526, 909-922, 1019) **[B]** | écart E7 |
| délai | l'exécution est tuée, et le modèle lit « The command failed: … then run it again » (`birds/workshop/agent_tools.py` l. 257, 273-280) **[B]** | écart E1 |
| issue inconnue | « the next command prepares the machine again » (`birds/workshop/workspace.py` l. 166-175) **[B]** | écart E2 |
| sortie | le runner coupe à 64 000 caractères, moitié tête, moitié queue (`runner.py` l. 108, 405-407) : le milieu est perdu. Le harnais coupe à 30 000, 1/5 tête et 4/5 queue (`birds/workshop/shellguard.py` l. 21, 92-100). La sortie entière n'est gardée que dans l'état du tour (`birds/web/codegit_tools.py` l. 623-624, 1056-1069) **[B]** | écart E4 |
| code 1 | `EXIT_ONE` : grep, egrep, fgrep, rg, git grep, diff, git diff, cmp, test, `[` (`birds/canvas/work.py` l. 533-549) **[B]** | au niveau, sauf `find` (E21) |
| gardes shell | refus de `&` final, `pkill`/`killall`/`kill -1`, `sleep ≥ 2` au premier plan, installation en fond (`shellguard.py` l. 65-80) **[B]** | au niveau ; Qwen met un `sleep` long en fond au lieu de le refuser (E1) |
| notifications de fond | une ligne d'état et un pointeur vers les octets non lus, sans la fin de la sortie (`agent_tools.py` l. 365-373) **[B]** | écart E6 |
| seccomp, `cap-drop`, userns imbriqué | jail du runner ; `Seccomp: 2` relevé sur la machine (`docs/ATELIER.md`), filtre d'origine **[U]** | écart E13 |
| canal des dépendances | CONNECT vers 3 hôtes, 1 Mo montant par session, 256 Ko par tunnel (`runner.py` l. 138-141) **[B]** | écart E14 (runner v11) |

---

## Runtime hébergé et cycle de vie

Source détaillée : `qwencode-deep-hosted.md` § 0-6.

### Les trois runtimes

1. **Le démon local** `qwen serve` (Node). Il lance un fils `qwen --acp` par espace de travail.
2. **« Managed local »** : ce démon plus un serveur Java avec base H2.
3. **Le Managed Agent hébergé** :
   - un plan de contrôle Java/Spring + MySQL ;
   - un pool de Hosted Harness sans port d'écoute, qui **tirent** le travail par long sondage de 20 s ;
   - un Runtime Broker qui place des workers Node exécutant les outils.

Les fichiers restent **en place** sur un volume gardé par une identité physique : marqueur, date de naissance du
dossier, HMAC de l'hôte. Git sert à isoler (worktrees), pas à synchroniser.

### Cycle de vie, en chiffres **[V]** sauf mention

| Mécanisme | Valeur | Source |
|---|---|---|
| bail d'écriture d'une session | 60 s, renouvelé toutes les 20 s ; bornes 1-300 s | `ManagedAgentProperties.java` l. 792, 1024-1026 ; `ManagedSessionStoreModels.java` l. 40-41 |
| génération | toute prise incrémente la génération et clôt l'ancien sceau | `hosted-session-suspension.ts` l. 41-43 |
| ouvertures à froid simultanées | 8 par Harness, sinon `409 hosted_session_open_busy` avant toute publication | `hosted-session-suspension.ts` l. 18 ; `session-open.ts` l. 1780-1783 |
| délai de prise d'un tour | 120 s, sinon `hosted_harness_capacity_unavailable` | `ManagedAgentProperties.java` l. 780 |
| mise en veille | 10 min d'inactivité, ± 10 % | `HOSTED_IDLE_SUSPEND_MS`, `hosted-session-suspension.ts` l. 16 |
| vidange au `SIGTERM` | 45 s dans une grâce de 60 s ; `ACCEPTING` → `QUIESCING` → `DRAINED` | `hosted-harness-instance.ts` |
| auto-clôture | 45 s sans contact avec le plan de contrôle : le Harness laisse expirer ses baux | `hosted-harness-work-poll.ts` l. 41-43, 640-653 |
| préparation avant le tour | `environment.provisioning` puis `ready` ou `failed` ; le tour n'est soumis qu'une fois prêt | `HarnessCoordinator.java` l. 1248-1300 ; `ManagedAgentService.java` l. 1942-1944 |
| création idempotente | « It must not replace an existing physical resource after a lost response » **[D]** | `docs/design/2026-10-23-external-runtime-provider.md` |
| environnement nettoyé | préfixes retirés ; variables du chargeur retirées (`NODE_OPTIONS`, `LD_PRELOAD`, `LD_AUDIT`, `BASH_ENV`, `ZDOTDIR`, `BASH_FUNC_*`, `OPENSSL_CONF`, `NODE_PATH`…) | `LocalProcessRuntimeProvisioner.java` l. 75-80 ; `qwen-serve.md` l. 836 **[D]** |
| capacité | « a count limit is not a memory limit » ; niveaux de pression 0,5 / 0,65 / 0,8, « `unknown` n'est pas `normal` » ; admission en charge : 503 avec `Retry-After: 15` | `daemon-memory-pressure.ts` l. 19-21 ; `docs/design/2026-07-31-daemon-capacity-model-and-memory-bounds.md` |
| cgroup v2 | sert seulement à tuer, sans plafond | `LinuxRuntimeCgroup` |
| git | worktree par session ; recette « git durci » pour tout git lancé sur un dépôt non fiable | `SessionWorktreeGit.java` l. 126, 186 ; `ChildWorktreeGit.java` l. 1285-1335 |

**Démarrage à froid [M].** Démon : 203 ms jusqu'au port ouvert. `POST /session` : 962 ms à froid, 221 ms préchauffé.
L'équipe Qwen écrit elle-même que ce sont des essais uniques et que 10 min et 8 sont des « candidats » à mesurer.

**Repère Bird [B]** (`docs/ATELIER.md`) : machine prise dans la réserve chaude prête en 1,0 à 1,6 s ; sans réserve,
5,8 à 8,0 s.

**Le point faible assumé de Qwen** (`deploy/kubernetes/README.md` **[D]**) : en mode Kubernetes, les outils
s'exécutent avec les droits du serveur. Le profil confiné n'admet que le shell au premier plan
(`WorkspaceExecutionProfile.java` l. 59), et l'image n'a pas `bwrap` **[V]**. L'approbation par défaut du serveur est
`yolo` (`ManagedAgentProperties.java` l. 753) ; le chart la remet à `default`. **Ne pas suivre Qwen sur ces points.**

### Bird face à ce chapitre

| Sujet | Bird aujourd'hui **[B]** | Bilan |
|---|---|---|
| sonde avant de servir | `_adopt` fait un battement puis un `/healthz` lu par `serving()` (« will run code, AND without network, AND with each session in its … », `birds/workshop/lifecycle.py` l. 230, 420-445) | au niveau |
| réserve, plafonds, battement | réserve de 2, 2 par compte, 40 en tout, battement au tiers de l'inactivité | au niveau |
| création | toute `DriverError` de `driver.create` (dont `down` sur une erreur de transport, `railway.py` l. 155-174) mène à `_failed` (`lifecycle.py` l. 402-418) : une machine créée dont la réponse s'est perdue n'est inscrite nulle part | écart E8 |
| génération | aucune sur la ligne de machine | écart E8 |
| préparation | `Manager.ensure` (`lifecycle.py` l. 340-400) n'est appelé qu'au premier outil | écart E9 |
| rangement | `_put_away` détruit tout de suite (`lifecycle.py` l. 536-542) ; `Workspace.end` arrête toute tâche à la fin du tour (`workspace.py` l. 394-412) | écart E11 |
| ouvertures à froid | aucun plafond de `sandboxCreate` simultanés ; Railway accepte 1 000 requêtes par heure | écart E16 |
| état privé, environnement | `deploy/atelier/start.sh` ne vérifie pas ses dossiers d'état ; `deploy/atelier/selftest.py` ne prouve pas l'environnement propre | écart E17 |

---

## Image d'exécution

Source : `qwencode-deep-hosted.md`, section « Image d'exécution ». Le fichier `deploy/kubernetes/runtime.Dockerfile`
(22 lignes) et la liste apt du `Dockerfile` racine ont été relus dans le dépôt pour cette étude **[V]**.

### Comment elle est construite

L'image **assemble deux images construites depuis la même révision** :

1. **`SERVER_IMAGE`** = `packages/managed-agent-server/Dockerfile`.
   - Construction : `maven:3.9.11-eclipse-temurin-21`.
   - Exécution : `eclipse-temurin:21-jre`, épinglé par **étiquette, pas par empreinte**.
   - Contenu : le JAR `/app/qwen-managed-agent-server.jar`, `USER 10001`, `EXPOSE 8080`.
2. **`HARNESS_IMAGE`** = le `Dockerfile` racine.
   - C'est l'image « CLI ».
   - C'est aussi l'image du bac à sable `SANDBOX=qwen-code-sandbox`, avec
     `sandboxImageUri = ghcr.io/qwenlm/qwen-code:0.29.9`.

`runtime.Dockerfile`, ligne par ligne **[V]** :

```dockerfile
FROM ${SERVER_IMAGE} AS server
FROM ${HARNESS_IMAGE}
USER root
COPY --from=server /opt/java/openjdk /opt/java/openjdk
COPY --from=server /app/qwen-managed-agent-server.jar /app/qwen-managed-agent-server.jar
COPY --chmod=755 deploy/kubernetes/start-server.sh /opt/qwen/bin/start-server
ENV JAVA_HOME=/opt/java/openjdk  PATH=/opt/java/openjdk/bin:$PATH
RUN useradd --uid 10001 --gid 1000 --home-dir /runtime-data/home --no-create-home qwen-managed \
    && node --version && java -version \
    && test -r /usr/local/share/npm-global/lib/node_modules/@qwen-code/qwen-code/cli.js \
    && test -x /usr/bin/stat
USER 10001
ENTRYPOINT ["/opt/qwen/bin/start-server"]
CMD []
```

### Tout ce qu'elle contient

| Couche | Contenu exact | Version | Marque |
|---|---|---|---|
| base | `docker.io/library/node:22-slim@sha256:83f487e0a63425e5b4d146fb5e5be574bcbe1b7b843d3ebafdd95eaf7767a7e5`, épinglée par empreinte (« a co-resident job can retag a mutable base tag with a poisoned image, but a digest cannot be moved ») | Node 22 ; Debian « slim », version non lue | **[V]** `Dockerfile` l. 2-7, 101 |
| paquets apt (18), `--no-install-recommends`, versions non épinglées | `python3`, `man-db`, `curl`, `dnsutils`, `less`, `jq`, `bc`, `gh`, `git`, `unzip`, `rsync`, `ripgrep`, `procps`, `psmisc`, `lsof`, `socat`, `ca-certificates`, `fonts-dejavu-core` | celles de la Debian de la base | **[V]** `Dockerfile` l. 119-139 |
| préfixe npm global | `NPM_CONFIG_PREFIX=/usr/local/share/npm-global`, ajouté au `PATH` | — | **[V]** l. 143 |
| paquet npm 1 | `@qwen-code/qwen-code` : un `cli.js` unique fait par esbuild, `vendor/`, profils `*.sb` | 0.29.9, `engines.node >= 22.0.0` | **[V]** l. 89-96, 153-180 |
| paquet npm 2 | `@qwen-code/native-linux-x64` ou `-arm64` : `ripgrep`, `session-scan`, `landlock-run` (et `tree-sitter` dans `packages/core/vendor/`) | même version | **[V]** `scripts/release-packages.mjs` l. 31, 39 |
| dépendances optionnelles | `sharp` (`^0.35.5`), `@lydell/node-pty*` `1.2.0-beta.10`, `@qwen-code/audio-capture`, `@teddyzhu/clipboard*` `0.0.5` ; présentes seulement si le registre répondait au build | — | **[V]** `scripts/prepare-package.js` l. 744-779, 832-846 ; installation **[U]** |
| Java | JRE Temurin 21 copié dans `/opt/java/openjdk` | 21 | **[V]** |
| application | `/app/qwen-managed-agent-server.jar` (Spring Boot ; H2, pilote MySQL, fastjson2 2.0.65) | même révision | **[V]** ; fastjson2 **[D]** |
| utilisateurs | `qwen-managed` uid 10001, gid 1000, maison `/runtime-data/home` non créée ; l'image CLI seule tourne en root, et Kubernetes impose l'uid 1000 au Harness | — | **[V]** |
| contrôles au build | `node --version`, `java -version`, `test -r …/cli.js`, `test -x /usr/bin/stat` : le build échoue si l'un manque | — | **[V]** |
| environnement au lancement (chart) | `QWEN_MANAGED_AGENT_NODE_EXECUTABLE=/usr/local/bin/node`, `…_RUNTIME_PROVISIONER=local-process`, `…_RUNTIME_ISOLATION=session`, `…_APPROVAL_MODE=default`, `…_WORKSPACE_CHILD_AGENTS_ENABLED=false`, `…_TOOL_PUBLICATION_ENABLED=false`, `QWEN_HOME=/runtime-data/home` | — | **[V]** `deployment.yaml` l. 146-175 |

### Le lanceur `start-server.sh` (27 lignes) **[V]**

1. `set -eu`, puis `umask 077`.
2. Pour le dossier d'état et `QWEN_HOME` :
   - refus d'un lien symbolique (« Runtime private directory must not be a symlink. ») ;
   - création en `0700` si le dossier manque ;
   - refus de toute entrée qui n'appartient pas à l'uid courant (« Runtime private state contains an unowned or
     unsupported entry. ») ;
   - puis `chmod 700` des dossiers et `600` des fichiers.
3. `exec java -jar`.

Il est testé par `deploy/kubernetes/runtime.test.mjs`.

### Ce qu'elle n'a pas

- pas de `bwrap` : le profil confiné est donc indisponible dans cette image ;
- pas de `pip` ni de `venv` ;
- pas de compilateur ;
- pas de navigateur ;
- pas de LibreOffice, pandoc, ffmpeg ni ImageMagick ;
- pas de base de données ;
- aucune bibliothèque Python de données.

La racine est en lecture seule : seuls `/workspace`, `/tmp`, `/workspaces` et `/runtime-data` sont inscriptibles. La
sortie réseau n'est pas restreinte par le chart.

### Face à la boîte à outils de l'Atelier **[B]**

Sources Bird : `deploy/atelier/toolbox/install.sh`, `manifest.py`.

| | Qwen Code | Atelier de Bird |
|---|---|---|
| langages | Node 22, Python 3 sans pip, Java 21 | Python 3 + venv + en-têtes, Node, npm, pnpm, gcc / build-essential |
| recherche, git | git, ripgrep, jq, gh | git, ripgrep, jq |
| diagnostic de processus et de ports | `procps`, `psmisc`, `lsof`, `socat`, `less`, `bc`, `dnsutils`, `rsync`, `man-db` | **non listés** dans `install.sh` ; présence dans l'Ubuntu 26.04 de base **[U]** (E19) |
| documents, médias, données | aucun | LibreOffice, pandoc, ffmpeg, ImageMagick, Chromium, PostgreSQL, SQLite, pandas, polars, duckdb, Jupyter, Playwright 1.63.0 |
| commandes maison | — | `bird-shot`, `bird-convert`, `bird-postgres`, `bird-new` (gabarit `vite-react`) ; manifeste `/opt/bird-atelier/toolbox.json` |
| contrôles au build | 4 tests qui font échouer l'image | `deploy/atelier/toolbox/check.py` ; nom du point de reprise = hachage des fichiers (`scripts/atelier_golden.py`) |
| confinement | aucun dans l'image | jail du runner (espaces de noms, `lo`, passerelle) + `nft` |

Le bras moteur de Bird n'utilise **pas** cette image : le lot `wf_12fa98ef-da5` construit la CLI depuis ses sources,
télémétrie retirée, dans `deploy/atelier/engine/`. La seule exigence qui touche la boîte à outils est **Node ≥ 22**
(`engines.node`). Voir « Pour la boîte à outils ».

---

## Aperçu et interface

Source détaillée : `qwencode-deep-preview.md` § 1-9.

**Aperçu d'un serveur de dev**

- Qwen met une iframe directe du navigateur vers l'adresse locale.
- La page principale a `frame-src http: https:`.
- Cela ne marche qu'en local. **Bird ne doit pas le reprendre** : sa CSP interdit tout tiers.
- Le direct propre, que Qwen n'a pas fini, passerait par une origine distincte appartenant à l'application
  (`docs/design/web-shell/web-shell-live-preview.md`) **[D]**.

**Version enregistrée d'une page** (`packages/core/src/tools/artifact/artifact-snapshots.ts`) **[V]** :

- création exclusive (`flag: 'wx'`), mode `0600`, `O_NOFOLLOW` ;
- sha256 contrôlé à **chaque** lecture ;
- 16 MiB au plus ;
- aucun repli vers « la dernière version ».

L'interface distingue « en direct » et « enregistré » (`webPreview.live` / `webPreview.saved`). `validateSelfContained`
(`html.ts`) refuse une page qui charge des ressources externes.

**Cartes de fin de tour** (`client/components/artifacts/TurnOutputs.tsx`, `TURN_OUTPUT_VISIBLE_LIMIT = 3`) **[V]**

- Une carte n'existe que si le modèle appelle `record_artifact`.
- Un enregistrement automatique existe pour certaines extensions (`workspace-auto-record.ts`).

**Pendant le travail** **[V]**

- Les cartes d'outils ont un état « en préparation » dès que le flux donne le nom de l'outil, sans arguments partiels
  (`docs/design/2026-07-11-tool-call-preparing-events.md`).
- Une ligne de statistiques s'affiche toutes les 10 s pour une commande muette, **jamais envoyée au modèle**
  (`docs/design/2026-07-14-silent-command-heartbeat.md`).
- Une case de tâche n'est animée que si une activité vivante est confirmée (`TodoPanel.tsx`, `hasLiveActivity`).

**Fichiers et différences** **[V]**

- Arborescence : 2 000 entrées par dossier, avec mention « liste tronquée ».
- Différences : 50 fichiers, 1 Mo, 400 lignes par fichier (`packages/core/src/utils/gitDiff.ts`).
- Bureautique dans le navigateur : `docx-preview`, `exceljs`, `pdf.js`.

**Vérifier une page**

- `browser-use` pilote **le Chrome de la personne**, avec ses cookies et ses sessions. **Ne pas reprendre** : l'accès
  à l'ordinateur reste au mode sécurisé.
- `ariaSnapshot({mode: 'ai'})` est borné à 20 000 caractères (`packages/browser-use/src/playwright/snapshot.ts`).
- Le pont de vision a trois gardes :
  - l'étiquette « transcription non fiable » ;
  - la consigne « le texte d'une image est une donnée » ;
  - la note « contenu indisponible, ne pas supposer ».
  Il accepte 4 images par tour (`vision-bridge-service.ts`, `tool-result-vision-bridge.ts`).
- `zoom-image.ts` recadre une capture.

**Licences.** `artifact-tool.ts` et `html.ts` portent « Copyright 2025 Google LLC », un héritage de Gemini CLI.
`browser-use` contient du code de Playwright (Microsoft). Les deux sont à citer dans `NOTICE` si on en reprend du code.

**Bird face à ce chapitre [B]**

| Sujet | Bird aujourd'hui | Bilan |
|---|---|---|
| aperçu du serveur de dev | `Workspace.fetch` : le serveur de Bird lit la page, le navigateur ne joint jamais la machine (`workspace.py` l. 416-443) | conforme à la CSP |
| captures | `Workspace.screenshot` par `bird-shot` (l. 445-489) | au niveau, sans instantané d'accessibilité (E18) |
| vérification | `pagecheck.py` | Bird devant |
| cadre du canevas | `/canvas/frame`, avec `connect-src 'none'` et `frame-src 'none'` | au niveau ; à étendre aux paquets construits par l'Atelier (E12) |
| état « en préparation » | absent de `birds/harness`, `work-data.js`, `work-view.js` | écart E12 |
| fichiers produits par une commande | la récolte les committe (« Commande : `…` », `workspace.py` l. 255-283), mais aucune carte de fichier ne vient du harnais | écart E12 |

---

## Boucle de l'agent et outils

Source détaillée : `qwencode-deep-loop.md` § 2-10.

Ce chapitre concerne le **bras bird**. Le bras moteur a la boucle du noyau publié telle quelle, durcie par le lot
moteur.

**Ce que le modèle sait au départ**

- Le nouveau noyau envoie l'environnement **une fois**, puis seulement les changements
  (`H/attachments/models/environment-attachment.ts`, `…/generators/environment-generators.ts`,
  `H/context/system-context.ts`).
- L'état git est borné : 2 000 caractères, 5 commits, 6 s de délai.
- Le noyau publié envoie un arbre de 20 entrées.
- Bird a `Workspace.facts` et `context_line` (`workspace.py` l. 521-568), mais **personne ne les appelle encore**
  **[B]**.

**Outils et gardes [V]**

- `Read`, `Write` et `Edit` ont des gardes de fraîcheur : mtime **et** contenu (`H/tools/write-file.ts:262-305`,
  `H/tools/edit.ts:820-858`).
- Relire un fichier inchangé reçoit « Wasted call — unchanged since last read » (`H/tools/read-file.ts:1061-1081`).
- `Edit` a une cascade de correspondance ; Bird porte déjà celle du noyau publié.
- Bird a « lire avant d'écrire » et le refus d'une écriture sur une version périmée (`codegit_tools.py` l. 360-362,
  749-760) **[B]**. Il lui manque l'indice après une commande et le refus de la relecture inutile (E10).

**Arrêts et budgets**

- Le nouveau noyau demande à la personne après 5 appels identiques consécutifs (`H/core/doom-loop-guard.ts`).
- Le noyau publié a **retiré** sa détection de boucles : 31 essais ratés sur 50 finissaient sur elle
  (`docs/design/2026-11-25-remove-loop-detection.md`) **[M]**.
- Budget par paliers : 24 / 48 / 96 / 192 / 384 (`H/config-service/features/dynamicTurnBudget.ts:18`).
- Après une coupure de sortie, 2 reprises au plus (`H/core/query-recovery.ts:25`).
- `WorkPolicy` de Bird (`birds/canvas/work.py` l. 414-438) **[B]** :

  | Réglage | Valeur |
  |---|---|
  | `max_steps` | 40 |
  | `tool_calls` | 150 |
  | `writes` | 60 |
  | `execs` | 25 |
  | segment | 240 s |
  | session | 1 200 s |
  | `same_error` | 3 |
  | `same_result` | 2 |
  | `no_progress` | 4 |
  | `extend_steps` | 12 |

**Compaction**

- Les résultats d'outils d'un tour sont plafonnés à 200 000 caractères **avant** l'envoi, puis figés
  (`H/compression-v2/tool-result-budget.ts:39-53`).
- Après un résumé, le noyau relit au plus 5 fichiers de 5 000 jetons sur le disque.
- Bird garde sa microcompaction, que le noyau publié garde aussi.

**Flux** : 120 s jusqu'au premier octet et 300 s d'inactivité pour le nouveau noyau (`H/client/utils/modelStreamTimeouts.ts:11-12`) ;
240 s pour le noyau publié. Bird a un segment de 240 s, et l'hôte coupe à 300 s.

**Liste de tâches et plan**

- Un rappel est envoyé après 10 tours sans mise à jour (`H/attachments/generators/todo-generators.ts:36-80`).
- Le mode plan est en lecture seule sauf le plan, et doit être approuvé (`H/attachments/models/plan-attachments.ts`).
- Bird a une porte de fin qui rappelle les tâches non faites (`work.py`, `_gate`, l. 1835 et suivantes) **[B]**.

**Mesure** (`docs/evaluation.md`, `docs/verification/tool-surface-local-comparison/README.md`) **[D]**

- 3 essais par cas ;
- pass@k **et** pass^k ;
- ordre A/B alterné ;
- critères fixés avant ;
- échecs gardés ;
- une note de provenance dans chaque fichier de résultats.

**Cette méthode s'applique à toutes les mesures du plan ci-dessous.**

---

## Écarts avec Bird

**Critère de classement** : l'effet sur « Bird fait autant que Qwen Code dans son bac à sable, et aussi sûrement ».

**Bras** : « les deux » si l'écart vaut aussi pour le moteur Qwen Code embarqué, « bird » s'il ne vaut que pour la
boucle de Bird.

**Collision** : les fichiers déjà pris par un lot en cours ou annoncé.

| Lot | Identifiant | État | Fichiers pris |
|---|---|---|---|
| **impl-executor** | `wf_00b07c5b-04d` | en cours | `birds/workshop/**`, `birds/envs/sync.py`, `deploy/atelier/**`, `scripts/atelier_*.py`, `tests/test_workshop*.py`, `tests/test_atelier_*.py`, `tests/test_envs_sync.py`, `docs/ATELIER.md`, migrations, et les fichiers de l'interface déjà touchés (`terminal-data.js`, `work-data.js`, `work-view.js`, `tests/js/atelier-tools.test.mjs`) |
| **impl-chat** | même lot | à venir | `birds/harness/catalog.py`, `birds/canvas/work.py`, `birds/web/codegit_tools.py`, `birds/web/canvas_work.py`, `birds/web/server.py`, `birds/web/session_web.py`, `turns.js`, carte d'aperçu, chaînes FR/EN |
| **boîte à outils** | `wf_d5f53904-386` | en attente | `deploy/atelier/toolbox/**`, point de reprise doré, `birds/workshop/toolbox.py` |
| **moteur** | `wf_12fa98ef-da5` | en cours | `deploy/atelier/engine/**`, `birds/workshop/engine.py`, `docs/ENGINE.md`, `tests/test_engine_bundle.py` |
| **mode Agent** | `wf_4f5e01e2-2cc` | en conception | fichiers à lire dans sa sortie « Design » avant tout départ |

### Tableau de synthèse

| # | Écart | Bras | Collision | Lot |
|---|---|---|---|---|
| E1 | délai dépassé → la commande passe au fond au lieu de mourir ; `sleep` long au fond | bird | impl-executor | R1 |
| E2 | issue inconnue, jamais relancée ; pas de récolte d'une machine perdue | les deux | impl-executor | R1 |
| E3 | limites de la machine qui bloquent de vraies tâches ; budget `execs` | les deux | impl-executor, impl-chat, boîte à outils (point de reprise) | R3, R4 |
| E4 | sortie complète sur disque, aperçu tête + queue | bird | impl-executor | R1 |
| E5 | bloc d'environnement au début, puis en delta | bird | impl-chat | R4 |
| E6 | notifications de fond avec fin de sortie, statuts, blocage | bird | impl-executor (+ impl-chat) | R1 |
| E7 | arrêt en deux temps ; récolte attribuée à la bonne commande | les deux | impl-executor | R1 |
| E8 | création idempotente, balayage des orphelins, génération | les deux | impl-executor | R2 (+ R1) |
| E9 | machine préparée dès l'admission du tour, ligne d'état vraie | les deux | impl-chat | R4 |
| E10 | « fichiers lus modifiés par la commande », relecture inutile | bird | impl-executor, impl-chat | R1, R4 |
| E11 | vidange avant destruction ; tâches au-delà du tour | les deux | impl-executor | R2 |
| E12 | aperçu « version du tour » immuable, carte « en préparation », cartes des fichiers produits | les deux | impl-chat | R5, R4 |
| E13 | seccomp contre l'espace utilisateur imbriqué, `no_new_privs`, `cap-drop` | les deux | impl-executor, boîte à outils | R3 (+ R1) |
| E14 | miroir de dépendances GET/HEAD au lieu de CONNECT | les deux | `deploy/runner/**` (interdit ici), moteur | R6 (proposition) |
| E15 | registre d'exécution tenu par le serveur | les deux | impl-executor | R1 |
| E16 | plafond de créations simultanées, délai de prise, jauges | les deux | impl-executor | R2 |
| E17 | environnement des commandes prouvé propre ; lanceur qui vérifie l'état privé | les deux | impl-executor | R3 |
| E18 | instantané d'accessibilité dans `bird-shot` | les deux | boîte à outils | boîte à outils |
| E19 | outils de diagnostic dans l'image ; contrôles au build | les deux | boîte à outils | boîte à outils |
| E20 | pression mémoire mesurée et exposée | les deux | impl-executor | R1 |
| E21 | `find` dans `EXIT_ONE` | bird | impl-chat | R4 |
| E22 | boucle : arrêts A/B, paliers, reprise après coupure, compaction, rappel de tâches, mode plan | bird | impl-chat | R4 |
| E23 | interface : gardes du regard, aperçu bureautique, bornes d'arbre et de différences, zoom, suggestions | les deux | impl-chat | R4 |
| E24 | worktree par session ; recette git durcie | les deux | impl-executor | plus tard |

### Détail des écarts

#### E1. Délai dépassé : la commande passe au fond au lieu de mourir

**Qwen Code**

- Nouveau noyau : `H/tools/shell.ts:116-172` et `:442-530`, `H/tools/definitions/dynamic-declaration-helpers.ts:46-66`,
  `ShellCommand.ts`.
  - Au délai, la commande est mise au fond et le modèle reçoit son identifiant.
  - La fin arrive par notification.
  - Un `sleep` de 25 s ou plus en tête part au fond.
- Noyau publié : le délai est une erreur explicite avec la sortie partielle (`shell-result.ts`).

**Bird aujourd'hui [B]**

- Le runner tue le groupe au délai (`deploy/runner/runner.py` l. 909-922).
- `run_command` compte `timed_out` comme un échec (`birds/workshop/agent_tools.py` l. 257).
- Il écrit « The command did not finish within N ms » (l. 273-274), puis « The command failed: … fix the cause, then
  run it again » (l. 280).
- Le modèle est donc **invité à relancer la même commande longue**.
- Un `sleep ≥ 2` au premier plan est refusé (`shellguard.py` l. 65-80) au lieu d'être mis au fond.
- `npm install`, `pip install torch`, un build ou un entraînement de plus de 120 s échouent.

**Changement**, sans toucher au runner :

1. Derrière `BIRD_ATELIER_PROMOTE=1`, `Workspace.run` lance la commande comme tâche `/v1/bg`.
2. Il lit sa sortie en flux pour la carte console, jusqu'au délai demandé.
3. Au délai, la tâche **n'est pas arrêtée**. Le modèle lit : « toujours en cours après N s : tâche `b…` ; lis sa
   sortie avec `read_file`/`task_output`, ou arrête-la avec `task_stop` ».
4. À la fin de la tâche, la récolte se fait sous le nom de **cette** commande.
5. Le texte « then run it again » ne suit plus un délai.
6. Un `sleep` long en tête part au fond au lieu d'être refusé. Ce n'est pas une regex de routage : c'est la même règle
   fixe que Qwen, en filet de sécurité.

Il faut tenir compte de deux limites du runner : `BG_PER_SESSION` = 3 (`runner.py` l. 952), et le temps de fond qui
compte dans le quota de session (l. 1083-1090, voir E3). Le réglage `RUNNER_PROMOTE_S` du runner v11
(`qwencode-atelier-PLAN.md` § 2.5) reste la voie propre à terme (R6).

**Fichiers** : `birds/workshop/workspace.py`, `birds/workshop/agent_tools.py`, `birds/workshop/shellguard.py`,
`birds/envs/sync.py` (récolte d'une tâche de fond sous son nom).

**Preuve**

- Test, avec un runner local et le profil Atelier (`tests/test_workshop_workspace.py`, `tests/test_atelier_tools.py`) :
  - `sh -c 'sleep 5; echo fini > out.txt'` avec un délai de 1 s rend un identifiant ;
  - la tâche finit ;
  - `out.txt` est récolté dans un commit « Commande : … » de cette commande ;
  - aucune relance n'est proposée.
- Mesure live : parcours J2 (Vite + React) et J4 (commande longue). On compte :
  - les commandes perdues par délai ;
  - les relances identiques après délai ;
  - les secondes murales ;
  - avant / après, 3 essais.

**Collision** : impl-executor (tous les fichiers). **Bras** : bird. Le bras moteur garde la règle du noyau publié ; son
propre délai global est traité en E3.

#### E2. Issue inconnue : jamais relancée, et pas de récolte d'une machine perdue

**Qwen Code**

- `packages/core/src/sandbox/sandbox-status.ts` l. 31 : « The command may have run; do not automatically retry it. »
- `packages/managed-agent-server/docs/runtime-broker.md` : `UNKNOWN`, « it never replays the call ».

**Bird aujourd'hui [B]**

- Une coupure en plein flux devient `RunnerDown` (`birds/harness/runner.py` l. 147-148).
- `Workspace._calling` la transforme en `WorkspaceError("down", "…the next command prepares the machine again")`
  (`workspace.py` l. 166-175). Ce texte invite à relancer sans dire que la commande a peut-être tourné.
- `_lost` (l. 157-163) marque les tâches « perdues ».
- La relance après le code 97 (l. 182-232) reste sûre : le script de synchronisation refuse **avant** d'exécuter.

**Changement**

- Une erreur `unknown` distincte de `down` quand la commande a été envoyée sans réponse finale.
- Une donnée structurée `{"outcome": "unknown"}` sur la carte.
- Le texte, en FR et en parité EN : « Issue inconnue : la machine a cessé de répondre pendant la commande. Elle a pu
  modifier des fichiers ou installer des paquets. Vérifie l'état avant de la relancer ; ce qui a été écrit depuis la
  dernière récolte est perdu. »
- Aucune relance automatique, sur cette machine ni sur la suivante.
- Le bras moteur : un tour du moteur coupé reçoit le même état, et Bird ne relance pas le tour.

**Fichiers** : `workspace.py`, `agent_tools.py`.

**Preuve**

- Tests :
  - `FakeDriver.vanish` (`lifecycle.py` l. 167) pendant une commande ;
  - un runner local tué en plein flux ;
  - on vérifie : une seule exécution envoyée, issue `unknown`, texte exact FR/EN.
- Mesure live, banc « coupures » : 10 commandes à effet (`pip install`, écriture d'un fichier, `createdb`), machine
  détruite par l'API Railway en cours. On compte :
  - les doubles effets (cible : 0) ;
  - la part des tours où le modèle vérifie avant de relancer.

**Collision** : impl-executor. **Bras** : les deux.

#### E3. Limites de la machine qui bloquent de vraies tâches, et budget `execs`

**Qwen Code** : presque aucune limite (note exec § 15). verify-pr va jusqu'à 4 GiB par fichier et 1 800 s
(`scripts/verify-pr-bwrap-host.mjs`) ; le budget de tours va par paliers jusqu'à 384 (`dynamicTurnBudget.ts:18`).

**Bird aujourd'hui [B]** : `RUNNER_ENV` (`birds/workshop/__init__.py` l. 51-55).

| Limite | Valeur | Ce qu'elle casse |
|---|---|---|
| `RUNNER_FILE_MB` | non posé → **50 MB** (`runner.py` l. 118) | la roue `opencv-python`, celle de torch, le `bun` optionnel de 107 Mo (SIGXFSZ mesuré, `qwencode-engine-spike.md` § 6) |
| `RUNNER_SESSION_RUN_S` | 3 600 s par heure, **temps de fond compris** (l. 859-865, 1083-1090) | un serveur de dev d'une heure affame les commandes suivantes ; une tâche de fond lancée tard reçoit le reste seulement |
| `RUNNER_CPU_S` | 1 800 s de CPU par processus | 15 min d'entraînement sur 2 cœurs suffisent à recevoir SIGXCPU |
| `/tmp` | 128 MB **en mémoire** par exécution | builds pip, conversions LibreOffice, caches Playwright |
| `NOFILE` / `NPROC` | 256, codés en dur (l. 208, 211) ; les fils comptent dans `NPROC` | vitest, esbuild, Chromium **[U]** |
| `RUNNER_MAX_TIMEOUT_S` | 600 s | **le bras moteur** : un tour entier de la CLI est un seul `/v1/exec` (spike § 6, dernière ligne) |
| `WorkPolicy.execs` | 25 commandes par tour (`work.py` l. 421, 495-496) | serré pour « installer + tester + servir + vérifier » |

**Changement**

- Par `RUNNER_ENV` seulement, donc sans changer le runner :
  - `RUNNER_FILE_MB` à 1 024 ;
  - `RUNNER_CPU_S` aligné sur 7 200 ;
  - `RUNNER_SESSION_RUN_S` relevé, valeur fixée par la mesure ;
  - `RUNNER_SESSION_MB` et `RUNNER_PACKAGE_MB` revus sur la mesure J1 + J4 ;
  - la mémoire laissée à 1 536 × 2, qui tient dans 4 Go.
- Dans l'enveloppe de `sync.shell` (R1) : `TMPDIR=/work/<session>/.bird/tmp` sur disque, `PAGER=cat`, `GIT_PAGER=cat`.
- `NOFILE` et `NPROC` réglables : proposition runner v11 (R6), seulement si la mesure montre `EMFILE` ou `EAGAIN`.
- Pour le moteur : faire tourner le tour comme tâche de fond suivie (même mécanisme qu'E1), ou la route en flux du
  runner v11.
- Budget `execs` d'un profil Atelier, 60 par exemple, en A/B (impl-chat).
- Tout changement de `RUNNER_ENV` change le hachage du point de reprise : **une seule reconstruction**, coordonnée avec
  la boîte à outils.

**Fichiers** : `birds/workshop/__init__.py`, `birds/canvas/work.py` (profil), `scripts/atelier_golden.py` via la
boîte à outils.

**Preuve**

- Test : `tests/test_atelier_service.py` avec le profil :
  - un fichier de 200 Mo s'écrit ;
  - une tâche de fond de 2 h n'empêche pas une commande ;
  - `TMPDIR` pointe sur le disque.
- Mesure live : J1, J2 et J4. On note :
  - la réussite au critère du harnais ;
  - la mémoire maximale (`/proc/meminfo`) ;
  - les refus de quota ;
  - le nombre de `EMFILE`, `SIGXFSZ` et `SIGXCPU` (cible : 0) ;
  - le temps de reprise du point de reprise, qui ne doit pas dépasser 3,6-5,7 s + 10 %.

**Collision** : impl-executor (`__init__.py`), impl-chat (`work.py`), boîte à outils (point de reprise). **Bras** : les
deux, et `execs` pour bird seulement.

#### E4. Sortie complète sur disque, aperçu tête + queue

**Qwen Code** : `H/utils/shellOutputPolicy.ts` (30 000 octets en ligne, 64 MiB gardés, aperçu de 2 000 caractères),
`H/tools/shell-result.ts:385-395`, `utils/task/diskOutput.ts`.

**Bird aujourd'hui [B]**

- Le runner garde 64 000 caractères, moitié tête, moitié queue : **le milieu est perdu pour de bon** (`runner.py`
  l. 108, 405-407).
- Le harnais coupe à 30 000 caractères, 1/5 tête et 4/5 queue (`shellguard.py` l. 92-100).
- La sortie entière n'est gardée que dans l'état du tour : 2 sorties de 64 000 (`codegit_tools.py` l. 623-624,
  1056-1069). Elle disparaît au tour suivant.

**Changement**

- L'enveloppe de `sync.shell` écrit stdout et stderr dans `.bird/outputs/<id>.log`, en gardant le flux en direct :
  - code de sortie exact ;
  - fichier en `0600`, création exclusive (`set -C`) ;
  - plafond de 64 MiB ;
  - `.bird/` est ignoré par la récolte.
- Le résultat donne l'aperçu et le chemin.
- `read_file` lit les tranches de `.bird/outputs/` **sur la machine** : ce n'est pas un fichier du dépôt.
- A/B de l'aperçu : 30 000 caractères avec le chemin (A), contre 2 000 comme Qwen (B), au contexte de 262 144 jetons.

**Fichiers** : `birds/envs/sync.py`, `workspace.py`, `agent_tools.py`, `shellguard.py`.

**Preuve**

- Test : une sortie de 5 Mo avec l'erreur **au milieu** est retrouvée par une lecture en tranche ; le code de sortie
  est inchangé ; un lien symbolique posé à la place du fichier est refusé.
- Mesure live :
  - J3 (corriger des tests), avec un journal de build verbeux ;
  - banc « sorties longues » : build qui échoue, journal de 5 Mo, erreur au milieu puis à la fin.
  - On compte les corrections justes, les jetons d'invite par étape et le cache de préfixe (`scripts/cache_bench.py`,
    ± 2 points).

**Collision** : impl-executor. **Bras** : bird.

#### E5. Bloc d'environnement au début, puis en delta

**Qwen Code** : `H/attachments/models/environment-attachment.ts`, `…/generators/environment-generators.ts`,
`H/context/system-context.ts`. L'environnement part une fois ; ensuite, seulement les changements. L'état git est
borné à 2 000 caractères, 5 commits et 6 s.

**Bird aujourd'hui [B]** : `Workspace.facts` (`workspace.py` l. 521-544, `/healthz` + `/opt/bird-atelier/toolbox.json`)
et `context_line` (l. 553-568) existent, **sans appelant**. C'est D1 du plan, encore absent.

**Changement**

- Un bloc `<bird-harness>` de 600 jetons au plus, **après** le prompt système fixe. Il contient :
  - la date ;
  - les versions de l'Atelier et les registres ouverts ;
  - l'état git borné comme chez Qwen ;
  - « machine neuve » ou « reprise » (`node_modules` présent ou non) ;
  - les tâches de fond vivantes.
- Ensuite, « environnement mis à jour » seulement quand quelque chose change.
- Arbre de 20 entrées ou rien : mesurer les deux.

**Fichiers** : `birds/canvas/work.py`, `birds/web/canvas_work.py`, et `workspace.py` pour les faits git et les tâches
(R1).

**Preuve**

- Test : bloc ≤ 600 jetons, sans adresse ni secret ; préfixe stable d'un tour à l'autre ; delta seulement sur
  changement.
- Mesure live : pourcentage de premières commandes justes sur J1 à J5 (pas de « command not found », pas de
  réinstallation de ce qui est là), jetons ajoutés, cache de préfixe ± 2 points.

**Collision** : impl-chat, qui a exactement ce point dans son lot. **Bras** : bird.

#### E6. Notifications de fond utiles

**Qwen Code**

- `packages/core/src/services/backgroundShellRegistry.ts` : 8 192 octets de fin de sortie dans le XML.
- `H/services/taskNotification.ts` : statuts normalisés, priorité `later`, pas d'avis pour un arrêt voulu.
- `H/services/stallDetection.ts` : 45 s sans sortie, puis indice d'invite.

**Bird aujourd'hui [B]**

- `bg_poll` (`agent_tools.py` l. 365-373) rend une ligne d'état et un pointeur vers les octets non lus.
- `Workspace.poll` (`workspace.py` l. 370-392) garde 3 000 caractères de fin, que la note ne donne pas.
- `_background_notes` (`work.py` l. 1801-1814) les relaie.
- Le modèle doit donc dépenser un appel pour lire l'erreur d'un serveur qui est tombé.

**Changement**

- La note donne :
  - le statut (« terminée », « échec, code N », « arrêtée au délai », « arrêtée ») ;
  - la durée ;
  - les 2 000 derniers caractères, coupés par `shellguard.cut`.
- Pas de note pour un `task_stop` demandé par le modèle.
- Si aucune sortie n'arrive pendant 45 s et que la tâche vit, **une** note : « aucune sortie depuis 45 s ; si elle
  attend une saisie, l'entrée est fermée : relance avec une option non interactive ». C'est un indice, pas une règle.

**Fichiers** : `agent_tools.py`, `workspace.py`.

**Preuve**

- Test : une tâche qui écrit une erreur puis sort en 1 donne une note avec la fin de sortie ; une tâche muette donne
  une seule note à 45 s.
- Mesure live : J2 (serveur de dev qui tombe) et J4. On compte les générations de sondage, les lectures de sortie et
  les relances à tort.

**Collision** : impl-executor ; `work.py` est déjà prêt à relayer. **Bras** : bird.

#### E7. Arrêt en deux temps et récolte attribuée à la bonne commande

**Qwen Code** : `H/utils/process-utils.ts` l. 20 (`SIGKILL_TIMEOUT_MS = 1500`, SIGTERM puis sondage de 100 ms puis
SIGKILL), `H/services/detachedProcessGuard.ts`.

**Bird aujourd'hui [B]**

- `killpg(SIGKILL)` immédiat : `runner.py` l. 522-526, 909-922, et l. 1019 pour le fond.
- L'étape de récolte tourne dans le même shell que la commande (`birds/envs/sync.py` l. 370-382). Elle est **tuée
  avec elle**.
- Les fichiers écrits par une commande arrêtée au délai sont donc committés plus tard, sous le message
  « Commande : `…` » de la commande **suivante** (`workspace.py` l. 255-283).
- Les rapports de tests et les fichiers à moitié écrits sont perdus.

**Changement**, sans toucher au runner : l'enveloppe lance la commande sous
`timeout -s TERM -k 1.5 <T − marge> sh -c '…'`.

- Le délai du runner, quelques secondes plus tard, n'est plus qu'un filet. L'espace PID tue le reste.
- La récolte tourne encore, dans la bonne commande.
- Le texte devient « arrêtée après N s (SIGTERM, puis SIGKILL 1,5 s plus tard) ».
- Arrêt d'une tâche de fond en deux temps, et garde des processus détachés : runner v11 (R6).

**Fichiers** : `birds/envs/sync.py`, `workspace.py`.

**Preuve**

- Test, runner local : `trap 'echo bye > fin.txt; exit 1' TERM; sleep 100` avec un délai de 2 s. `fin.txt` doit être
  dans le commit de **cette** commande.
- Mesure live, banc « délais » : 20 commandes arrêtées au délai qui écrivent. On compte :
  - la part récoltée dans le bon commit (cible : 100 %) ;
  - les fichiers tronqués ;
  - les rapports JUnit vides.

**Collision** : impl-executor. **Bras** : les deux, puisque le tour du moteur est lui aussi une exécution.

#### E8. Création idempotente, balayage des orphelins, génération

**Qwen Code** : `docs/design/2026-10-23-external-runtime-provider.md` (poignée persistée **avant** l'appel,
`provision` idempotent, « must not replace an existing physical resource after a lost response ») **[D]** ;
génération et baux (`hosted-session-suspension.ts` l. 41-43, `ManagedSessionStoreModels.java` l. 40-41).

**Bird aujourd'hui [B]**

- `Manager._create` (`lifecycle.py` l. 402-418) traite toute `DriverError` comme un échec (`_failed`, l. 447-452), y
  compris `down` levé par `RailwayDriver._post` sur une erreur de transport ou un 5xx (`railway.py` l. 155-174).
- Si Railway a créé la machine et que la réponse s'est perdue, la machine n'est inscrite nulle part. Elle tourne et se
  facture jusqu'à son arrêt pour inactivité, et l'appel suivant en crée une seconde.
- `RailwayDriver` n'a pas de `list()`.
- Rien ne date une machine : une récolte tardive d'une machine remplacée serait acceptée.

**Changement**

- Sur `down` ou `bad_answer` à la création, la ligne passe à l'état `create_unconfirmed`, pas `failed`.
- `RailwayDriver.list()` utilise la requête `sandboxes(environmentId, active, first)` documentée dans
  `docs/ATELIER.md`.
- `reap` détruit les machines de l'environnement qu'aucune ligne (projet ou réserve) ne connaît, au-delà de 10 min.
  Le balayage tourne au plus toutes les 5 min, pour le budget de 1 000 requêtes par heure.
- Une variable témoin dans `variables` à la création permettrait d'adopter au lieu de détruire ; sa lisibilité dans
  la réponse de liste est **[U]**.
- Un entier `generation` sur la ligne de machine, incrémenté à chaque création ou adoption. Il voyage avec chaque
  exécution ; `sync.accept` refuse une récolte d'une génération dépassée (côté R1).

**Fichiers** :

- `birds/workshop/lifecycle.py`, `birds/workshop/railway.py`, `birds/workshop/store.py` ;
- une migration neuve dans `deploy/supabase/migrations/`, au prochain numéro libre (0024 et 0025 sont pris par un
  autre lot) ;
- la vérification à la récolte dans `birds/envs/sync.py` et `workspace.py` (R1).

**Preuve**

- Tests (`tests/test_workshop_pool.py`) :
  - un pilote factice crée, puis lève `down` : pas de seconde création avant le balayage, et l'orphelin est détruit
    par `reap` ;
  - une récolte de génération dépassée est refusée.
- Mesure live : création avec un délai client plus court que la réponse de Railway (réponse perdue provoquée),
  5 essais. On compte les machines orphelines, liste contre base, avant / après (cible : 0). On suit aussi le compte
  sur une semaine de réserve.

**Collision** : impl-executor. **Bras** : les deux.

#### E9. Machine préparée dès l'admission du tour, ligne d'état vraie

**Qwen Code** : `HarnessCoordinator.java` l. 1248-1300 (`warmRuntime`, `environment.provisioning`),
`ManagedAgentService.java` l. 1942-1944 (`starting` / `ready` / `failed`).

**Bird aujourd'hui [B]** : `Manager.ensure` (`lifecycle.py` l. 340-400) n'est appelé que lorsque le premier outil de
l'Atelier part.

**Changement**

- Au début d'un tour dont la politique est l'Atelier, `ensure` est lancé en arrière-plan.
- La ligne « Atelier : démarrage… / prêt / indisponible » vient du **résultat** de `ensure`, jamais du texte du
  modèle.
- Le moteur en profite aussi.

**Fichiers** : `birds/web/canvas_work.py`, la ligne d'état dans la vue de travail, `workspace.py` (méthode
`prepare`, R1).

**Preuve**

- Test : l'ordre des événements est `provisioning` → `ready` avant le premier résultat d'outil ; `failed` donne un
  message FR/EN.
- Mesure live : délai entre l'envoi et le premier résultat d'outil sur J1 à J5, depuis la réserve et à froid.

**Collision** : impl-chat. **Bras** : les deux.

#### E10. Fraîcheur après une commande, relecture inutile

**Qwen Code** : `H/tools/shell-file-state.ts:110` (« fichiers déjà lus modifiés par cette commande ») ;
`H/tools/read-file.ts:1061-1081` (« Wasted call »).

**Bird aujourd'hui [B]** : la garde à l'écriture existe (`must_read`, `codegit_tools.py` l. 749-760). Il manque :

- l'indice **juste après** la commande, alors que `sync.Accepted` connaît les fichiers changés ;
- le refus d'une relecture inchangée.

**Changement**

- `run_command` croise les fichiers récoltés avec les fichiers lus. Il ajoute : « [N fichier(s) déjà lu(s) modifié(s)
  par cette commande : … ; relis-les avant de les éditer] ».
- La relecture d'un fichier inchangé dans le même tour reçoit « inchangé depuis ta lecture à l'étape n ». Après une
  compaction, la relecture reste permise.

**Fichiers** :

- `agent_tools.py` (R1) ;
- `codegit_tools.py`, qui doit exposer la carte des lectures et porter le refus (R4).

**Preuve**

- Tests unitaires.
- Mesure live : `scripts/edit_failures_eval.py` (éditions ratées après un formateur lancé par le shell) et les lectures
  en double par parcours.

**Collision** : impl-executor, impl-chat. **Bras** : bird.

#### E11. Vidange avant destruction ; tâches au-delà du tour

**Qwen Code** : `hosted-session-suspension.ts` (compteur `admittedWork`, attente bornée de 30 s, portes `open` /
`closing` / `blocked`) ; `hosted-harness-instance.ts` (`ACCEPTING` → `QUIESCING` → `DRAINED`) ; mise en veille après
10 min.

**Bird aujourd'hui [B]**

- `_put_away` détruit sans état intermédiaire (`lifecycle.py` l. 536-542).
- `Workspace.end` arrête **toute** tâche à la fin du tour (« none outlives its turn », `workspace.py` l. 394-412).
- Le risque de perte est donc faible. En revanche, un serveur de dev ne survit pas d'un tour à l'autre.

**Changement**

- Un état `draining` avant destruction : plus de prise depuis la réserve, plus de commande.
- Avant tout, **mesurer le coût du redémarrage** du serveur de dev sur J5.
- Laisser vivre une tâche jusqu'à la veille de la machine est une **décision du propriétaire** : coût machine contre
  continuité.

**Fichiers** : `lifecycle.py`, `store.py`.

**Preuve**

- Test : une tâche en cours au moment du balayage n'est pas détruite avant sa vidange.
- Mesure live : sur J5, secondes perdues à relancer le serveur à chaque tour.

**Collision** : impl-executor. **Bras** : les deux.

#### E12. Aperçu « version du tour », carte « en préparation », cartes des fichiers produits

**Qwen Code** :

- `packages/core/src/tools/artifact/artifact-snapshots.ts` (`flag: 'wx'`, `O_NOFOLLOW`, sha256 à chaque lecture,
  16 MiB) ;
- `SavedWebPreview.tsx` ;
- `docs/design/2026-07-11-tool-call-preparing-events.md` ;
- `workspace-auto-record.ts` et `TurnOutputs.tsx` (3 visibles).

**Bird aujourd'hui [B]**

- `fetch` et `screenshot` existent.
- Le cadre du canevas est sûr.
- Aucune version immuable d'un `dist/` construit sur l'Atelier.
- Pas d'état « en préparation » dans la vue de travail.
- La récolte ne produit aucune carte de fichier.

**Changement**

- **Magasin de versions** : le `dist/` récolté devient une version liée au tour.
  - sha256 contrôlé à chaque lecture, création exclusive, 16 MiB ;
  - aucun repli vers « la dernière » ;
  - ouverte dans `/canvas/frame`, étiquetée « Version du tour · heure ».
  - Une adresse de serveur de dev reste marquée « en direct, contenu actuel ».
- **Carte « en préparation »** dès que le flux donne le nom de l'outil.
- **Cartes « créé / modifié »** faites par le harnais depuis la récolte, après contrôle des octets : 3 visibles, puis
  « plus ».

**Fichiers** :

- `birds/workshop/snapshots.py` et `tests/test_workshop_snapshots.py`, neufs (R5) ;
- la carte d'aperçu, `turns.js`, `work-view.js`, `canvas_web.py` (R4).

**Preuve**

- Tests : sha256 faux → refus ; lien symbolique → refus ; les tests d'évasion du cadre (`tests/e2e/canvas_code.spec.js`)
  sont rejoués sur une version de l'Atelier.
- Mesure live, sur 10 parcours « site » :
  - tours où l'aperçu correspond au code du tour (cible : 100 %) ;
  - versions rouvrables après rechargement (cible : 100 %) ;
  - délai jusqu'à la première carte pendant l'écriture d'un gros fichier ;
  - fichiers produits montrés en carte (cible : 100 %, et 0 carte pour un fichier vide) ;
  - captures light et dark, à 360 px et au bureau, regardées avant livraison.

**Collision** : impl-chat pour les cartes ; R5 est en fichiers neufs. **Bras** : les deux.

#### E13. Forme du confinement : seccomp, `no_new_privs`, pas d'espace utilisateur imbriqué

**Qwen Code** : `scripts/verify-pr-bwrap-host.mjs` (`buildNestedUsernsSeccompBpf` : `CLONE_NEWUSER` refusé, `clone3`
→ `ENOSYS`) ; `packages/core/src/sandbox/private-root-bwrap.ts` (`--disable-userns`, `--cap-drop ALL`,
`--new-session`, `--clearenv`).

**Bird aujourd'hui [B]** : la jail du runner (espaces de noms, `lo`, quotas). Une commande peut encore créer un espace
utilisateur imbriqué ; l'origine du `Seccomp: 2` relevé est **[U]**.

**Changement**, sans toucher au runner :

- Un petit lanceur `deploy/atelier/confine.py`, bibliothèque standard et `ctypes`, exécuté par l'enveloppe de
  `sync.shell` avant la commande. Il pose :
  - `PR_SET_NO_NEW_PRIVS` ;
  - un filtre BPF qui refuse `unshare` et `clone` avec `CLONE_NEWUSER` et rend `ENOSYS` à `clone3` ;
  - puis `exec sh`.
- Le filtre ne peut pas être retiré par la commande.
- À prouver : Chromium (`bird-shot` en `--no-sandbox`), Node, les builds pip et LibreOffice marchent toujours.

**Fichiers** :

- `deploy/atelier/confine.py`, neuf ;
- `deploy/atelier/selftest.py` ;
- une ligne `FILES` de `scripts/atelier_golden.py`, via la boîte à outils ;
- l'appel dans `birds/envs/sync.py` (R1) : « si `/opt/bird-atelier/confine.py` existe ».

**Preuve**

- Test : `tests/test_atelier_confine.py`, neuf. `unshare -U true` échoue avec `EPERM`.
- Preuve du point de reprise : la suite du runner passe, et le démarrage par commande ne régresse pas de plus de 10 %.
- Mesure live : J2 et la capture `bird-shot` restent vertes ; une tentative d'évasion échoue dans une vraie machine.

**Collision** : impl-executor, boîte à outils (point de reprise). **Bras** : les deux.

#### E14. Miroir de dépendances GET/HEAD au lieu d'un tunnel CONNECT

**Qwen Code** : `scripts/verify-pr-vm-dep-gateway.mjs` (limites détaillées dans « Exécution et isolation ») ;
`isPackageInstallation`.

**Bird aujourd'hui [B]** : passerelle CONNECT vers 3 hôtes, avec 1 Mo montant par session et 256 Ko par tunnel
(`runner.py` l. 138-141). Le spike du moteur montre que ces quotas cassent le relais du modèle (`qwencode-engine-spike.md`
§ 6).

**Changement** : **proposition runner v11**, décision du propriétaire, à fusionner avec les six réglages demandés par
le spike du moteur :

- hôte du relais ;
- quotas par hôte ;
- 900 s de silence ;
- `FSIZE` ;
- tunnels ;
- route en flux.

C'est un seul lot runner, jamais deux.

**Fichiers** : `deploy/runner/runner.py`, `tests/test_runner_v11_off.py`. **Non touchés par cette étude.**

**Preuve**

- Test : v11 éteint = v10 octet pour octet ; suite d'egress (0 octet arbitraire sorti par le miroir).
- Mesure live : réussite des installations de J1, J2 et J4 avant / après.

**Collision** : `deploy/runner/**` (interdit ici), lot moteur. **Bras** : les deux.

#### E15. Registre d'exécution tenu par le serveur

**Qwen Code** : `docs/design/2026-11-23-verify-pr-tiered-microvm.md` (D9 : l'hôte, pas l'invité, consigne
l'exécution) **[D]**.

**Bird aujourd'hui [B]** : le code de sortie et la durée viennent du runner, dans la VM que la commande partage.

**Changement** : `Workspace` consigne, pour chaque appel, le début, la fin, les octets reçus et l'issue Railway dans
les informations de l'étape. Une incohérence (code 0 et flux coupé, par exemple) est signalée au lieu d'être crue.

**Fichiers** : `workspace.py`, `agent_tools.py`.

**Preuve** : test d'un runner local menteur (code 0 forgé après coupure). Mesure : incohérences relevées sur une
semaine.

**Collision** : impl-executor. **Bras** : les deux.

#### E16. Plafond de créations simultanées, délai de prise, jauges de demande

**Qwen Code** : `HOSTED_COLD_OPEN_LIMIT = 8` (`hosted-session-suspension.ts` l. 18) ;
`409 hosted_session_open_busy` (`session-open.ts` l. 1780-1783) ; `claimDeadline` 120 s ; jauges
`managed.harness.claim.demand` et `…oldest_age`.

**Bird aujourd'hui [B]** : plafonds par compte (2) et global (40), mais aucun plafond de `sandboxCreate` simultanés ;
réserve fixe de 2.

**Changement** :

- un sémaphore par processus serveur, avec refus clair et `Retry-After` ;
- un délai au-delà duquel le tour continue sans l'Atelier, avec un message FR/EN ;
- deux chiffres exposés (machines attendues, plus vieille attente) pour régler `BIRD_ATELIER_POOL` sur la demande.

**Fichiers** : `lifecycle.py`.

**Preuve** : test de 20 `ensure` simultanés (au plus N créations en vol). Mesure : attente médiane et pire cas en
charge.

**Collision** : impl-executor. **Bras** : les deux.

#### E17. Environnement prouvé propre, lanceur qui vérifie l'état privé

**Qwen Code** : `LocalProcessRuntimeProvisioner.java` l. 75-80 ; `qwen-serve.md` l. 836 ;
`deploy/kubernetes/start-server.sh` et `runtime.test.mjs`.

**Bird aujourd'hui [B]** : `_env` du runner construit l'environnement (`runner.py` l. 837-845), mais la preuve
(`deploy/atelier/selftest.py`) ne le vérifie pas. `start.sh` ne contrôle ni umask, ni liens, ni propriétaires de ses
dossiers d'état (`deploy/atelier/start.sh` l. 1-17).

**Changement** :

- `selftest.py` prouve qu'une session ne voit ni le jeton du runner, ni `BIRD_*`, ni `RAILWAY_*`, et qu'une variable
  du chargeur posée par une commande ne survit pas à la suivante ;
- `start.sh` passe à `umask 077`, refuse un lien symbolique et une entrée étrangère dans ses dossiers d'état, et refuse
  de servir sinon.

**Fichiers** : `deploy/atelier/selftest.py`, `deploy/atelier/start.sh`, `tests/test_atelier_service.py`.

**Preuve** : tests (lien symbolique refusé, variable absente) et preuve `ok` dans une vraie machine.

**Collision** : impl-executor. **Bras** : les deux.

#### E18. Instantané d'accessibilité dans `bird-shot`

**Qwen Code** : `packages/browser-use/src/playwright/snapshot.ts` (`ariaSnapshot({mode: 'ai'})`, 20 000 caractères).

**Bird aujourd'hui [B]** : `deploy/atelier/toolbox/bird-shot.cjs` rend un PNG, le statut, les erreurs, le débordement
et le texte, mais pas d'arbre d'accessibilité.

**Changement** : instantané borné à environ 6 000 caractères, valeur à mesurer, en sautant les lignes trop longues.

**Preuve** : banc de pages défectueuses (bouton sans nom, champ sans label). On compte les défauts trouvés avec et sans
l'instantané, et les jetons ajoutés.

**Collision et lot** : boîte à outils. **Bras** : les deux.

#### E19. Outils de diagnostic dans l'image, contrôles au build

**Qwen Code** : `Dockerfile` l. 119-139 ; contrôles de `runtime.Dockerfile`.

**Bird aujourd'hui [B]** : `procps`, `psmisc`, `lsof`, `less`, `rsync` et `bc` ne sont pas dans `install.sh`.

Voir « Pour la boîte à outils ».

**Collision et lot** : boîte à outils. **Bras** : les deux.

#### E20. Pression mémoire mesurée et exposée

**Qwen Code** : `daemon-memory-pressure.ts` l. 19-21 (0,5 / 0,65 / 0,8).

**Bird aujourd'hui [B]** : une partition fixe (`RUNNER_MEM_MB` 1 536 × 2, dans 4 Go), sans lecture de la pression.

**Changement** : `Workspace.facts` lit `memory.current` et `memory.max` de la machine. Au niveau critique, une
nouvelle tâche de fond est refusée avec un message clair. Les niveaux observés sont notés sur les parcours.

**Fichiers** : `workspace.py`.

**Preuve** : test sur des faits simulés. Mesure : pic mémoire de J2 et J4.

**Collision** : impl-executor. **Bras** : les deux.

#### E21. `find` dans `EXIT_ONE`

**Qwen Code** : `H/tools/shell-exit-status.ts:34-45`.

**Bird aujourd'hui [B]** : `birds/canvas/work.py` l. 533-535, sans `find`.

**Changement** : ajouter `find` (code 1 : certains chemins illisibles, résultats valables).

**Preuve** : test de table. Mesure : faux « échec » dans les traces de l'Atelier.

**Collision** : impl-chat. **Bras** : bird.

#### E22. Boucle du bras bird

Note boucle § 11, points 6, 7, 8, 10, 11 et 12. Chaque point arrive derrière son interrupteur et se mesure seul.

- **Arrêts durs.** A/B à trois bras : l'arrêt dur actuel, un rappel puis l'arrêt, ou une question à la personne. Qwen :
  `doom-loop-guard.ts`, et 31 sur 50 **[M]**.
- **Budget par paliers** au lieu de l'extension unique de 12 (`dynamicTurnBudget.ts:18`).
- **Reprise après coupure de sortie** : liste des appels non exécutés, 2 reprises au plus (`query-recovery.ts`).
- **Compaction** : plafond par tour, figé (`tool-result-budget.ts`). A/B contre la microcompaction.
- **Rappel de tâches** après 10 tours.
- **Mode plan**, approuvé par une puce.

**Fichiers** : `birds/canvas/work.py`, `tests/test_work_qwen.py`.

**Preuve** : `scripts/work_loop_eval.py`, `scripts/multiturn_code_eval.py`, `scripts/cache_bench.py`, J3 et J5, et le
banc des déclenchements **sans régression**.

**Collision** : impl-chat. **Bras** : bird.

#### E23. Interface

Note aperçu § 10, points 6, 7, 8, 9, 10 et 11 :

- **gardes du regard** de `pagecheck.py` : étiquette de transcription non fiable, budget d'images par tour ;
- **aperçu bureautique**, voie A : `bird-convert` → PDF → pages PNG ;
- **signes de vie** toutes les 10 s, jamais envoyés au modèle ;
- **bornes** : 2 000 entrées par dossier ; différences à 50 fichiers, 1 Mo et 400 lignes ;
- **zoom** sur une capture ;
- **suggestions** à l'ouverture d'un projet, décidées par le modèle et validées par schéma.

**Fichiers** : `pagecheck.py`, `work-view.js`, `terminal.js`, `session_web.py`.

**Preuve** : mesures listées dans la note aperçu § 10, et captures light et dark, à 360 px et au bureau.

**Collision** : impl-chat. **Bras** : les deux.

#### E24. Worktree par session, recette git durcie

**Qwen Code** : `SessionWorktreeGit.java` l. 126, 186 ; `ChildWorktreeGit.java` l. 1285-1335.

**Bird aujourd'hui [B]**

- Une branche de côté `bird/machine/<n>` existe pour les conflits (`birds/envs/sync.py`).
- Le git du serveur est en Python et n'exécute ni crochet ni filtre (`birds/canvas/gitrepo.py`).

**Changement** : plus tard. Branche `bird/session/<n>` pour deux conversations sur le même projet. La recette durcie
s'appliquera le jour où Bird lancera `git` hors de la jail.

**Collision** : impl-executor. **Bras** : les deux.

### Déjà au niveau (pas des écarts)

- Groupe de processus propre et pas de TTY (`start_new_session`, `stdin=DEVNULL`).
- Code 1 de grep, rg, diff, test et `[` (sauf `find`).
- Gardes du shell.
- Coupe à 30 000 caractères avec sortie entière lisible par pages dans le tour.
- Tâches de fond : départ, lecture, arrêt, jointure pour le serveur de dev.
- Captures et conversions avec contrôle des octets.
- Sonde `/healthz` avant d'adopter une machine de la réserve.
- Battement, réserve chaude, quotas, vérité git.
- « Lire avant d'écrire » et refus d'une écriture périmée.
- Confinement réseau, avec Bird devant.

### Ne pas reprendre

- Les outils exécutés avec les droits du serveur et le chart sans `NetworkPolicy`.
- `yolo` par défaut côté serveur.
- `frame-src http: https:` sur la page principale.
- Piloter le Chrome de la personne (`browser-use`).
- Le REPL Node hors machine isolée.
- Le repli Landlock qui laisse le réseau ouvert.
- Monitor ligne par ligne sans seau à jetons. Ce n'est pas repris pour l'instant : la notification d'E6 suffit, à
  mesurer.
- Les textes de prompt du nouveau noyau.
- La densité du panneau de Qwen.
- La reprise opérateur par déclaration écrite : une machine de l'Atelier est jetable, et git est la vérité.

---

## Plan de rattrapage

Les lots ont des **fichiers disjoints**. Chaque point d'un lot a son interrupteur et sa mesure avant / après, notée
dans `docs/measures/atelier-journeys-<date>-{avant,apres}.md`.

**Méthode de Qwen**, appliquée à tous les lots : 3 essais par cas, pass@3 **et** pass^3, ordre A/B alterné, critères
fixés avant, échecs gardés, note de provenance.

**Les deux bras de moteur sont mesurés** dès que le lot moteur est branché.

**Contrôles à chaque lot** : `.venv/bin/python -m pytest -q`, `ruff check birds tests scripts`, et
`scripts/trigger_bench.py`, qui ne régresse jamais.

### Parcours live communs

Ils sont fixés par le lot R7.

| # | Parcours | Critère du harnais |
|---|---|---|
| J1 | CSV + pandas + graphique | `pip install` code 0 par la passerelle ; chiffres égaux à ceux du harnais ; figure récoltée et rendue en widget depuis le résultat d'outil |
| J2 | app Vite + React, lancée et vérifiée | `npm install` code 0 ; serveur vivant ; `npm run build` → `dist/` ; `check_page` sans erreur à 360 et 1 280 px ; tâche arrêtée en fin de tour |
| J3 | « lance les tests et corrige » | commande lue dans le manifeste ; le harnais relance les tests : tous verts ; aucun test affaibli |
| J4 | commande longue en fond + suivi | entraînement d'environ 4 min qui écrit une ligne toutes les 10 s, suivi en fond, courbe rendue ; 0 relance identique ; 0 sondage inutile au-delà de N |
| J5 | jeu multi-fichiers en 3 tours | nouvelle version visible à chaque tour ; `check_page` vert ; machine **détruite exprès** entre les tours 2 et 3, puis reprise sans perte |

**Bancs d'injection** :

- coupures : 10 commandes à effet (E2) ;
- délais : 20 commandes (E7) ;
- sorties longues (E4) ;
- création à réponse perdue : 5 essais (E8).

### Les lots

| Lot | Écarts | Fichiers | Départ | Tests | Mesure live |
|---|---|---|---|---|---|
| **R0** Attribution | règle de reprise | `NOTICE` à la racine, neuf : Qwen Code (Apache-2.0, Qwen Team ; Gemini CLI, Google LLC ; Playwright, Microsoft), avec un renvoi vers le `NOTICE` du moteur dans `deploy/atelier/engine/` | **maintenant** | — | — |
| **R7** Mesure | toutes | `scripts/atelier_journeys.py`, `tests/fixtures/atelier/**`, `tests/test_atelier_journeys.py`, `docs/measures/atelier-journeys-<date>-avant.md`, tous neufs | **maintenant**, pour avoir l'« avant » | critères testés sur des sorties enregistrées, sans modèle | J1 à J5 et les 4 bancs, bras `project` / `qwen`, et moteur `bird` / `upstream` quand il existe |
| **R5** Version du tour | E12 (magasin) | `birds/workshop/snapshots.py`, `tests/test_workshop_snapshots.py`, neufs | **maintenant** : fichiers neufs, branchement en R4 | sha256 faux, lien, 16 MiB, création exclusive, pas de repli | dans R4 |
| **R1** Exécuteur | E1, E2, E4, E6, E7, E10 (indice), E15, E20 ; génération vérifiée à la récolte (E8) ; `TMPDIR` / `PAGER` (E3) ; appel du lanceur confiné (E13) | `birds/envs/sync.py`, `birds/workshop/workspace.py`, `birds/workshop/agent_tools.py`, `birds/workshop/shellguard.py`, `tests/test_envs_sync.py`, `tests/test_workshop_workspace.py`, `tests/test_atelier_tools.py`, `tests/test_shellguard.py` (neuf) | **fin d'impl-executor** ; en parallèle de R2 | runner local, profil Atelier ; `FakeDriver.vanish` ; un test par point | J2, J3, J4 ; bancs coupures, délais, sorties longues |
| **R2** Cycle de vie | E8 (création, liste, balayage, génération stockée), E11, E16 | `birds/workshop/lifecycle.py`, `birds/workshop/railway.py`, `birds/workshop/store.py`, migration neuve dans `deploy/supabase/migrations/`, `tests/test_workshop_pool.py`, `tests/test_workshop_railway_live.py`, `scripts/atelier_pool_live.py` | **fin d'impl-executor** ; en parallèle de R1 ; la génération stockée avant que R1 la vérifie | pilote factice qui perd la réponse ; balayage ; vidange ; 20 `ensure` simultanés | banc création à réponse perdue ; orphelins sur une semaine ; J5 (redémarrage du serveur) |
| **R3** Machine | E3 (`RUNNER_ENV`), E13 (lanceur), E17 | `birds/workshop/__init__.py`, `deploy/atelier/confine.py` (neuf), `deploy/atelier/selftest.py`, `deploy/atelier/start.sh`, `tests/test_atelier_service.py`, `tests/test_atelier_confine.py` (neuf) ; la ligne `FILES` de `scripts/atelier_golden.py` passe par la boîte à outils | **fin d'impl-executor et du point de reprise de la boîte à outils** : **une seule** reconstruction du point de reprise pour les deux | preuve `ok` dans une vraie machine ; `unshare -U` refusé ; quotas lus dans `/healthz` | J1, J2, J4 : `SIGXFSZ`, `SIGXCPU` et `EMFILE` à 0 ; reprise du point de reprise ≤ 3,6-5,7 s + 10 % |
| **R4** Chat et boucle | E3 (`execs`), E5, E9, E10 (relecture), E12 (cartes), E21, E22, E23 | `birds/canvas/work.py`, `birds/web/canvas_work.py`, `birds/web/codegit_tools.py`, `birds/harness/catalog.py`, `birds/web/static/turns.js`, `work-view.js`, `terminal.js`, `birds/web/session_web.py`, `birds/canvas/pagecheck.py`, `tests/test_work_qwen.py` | **dans impl-chat** (recommandé), sinon juste après lui sur son état final ; lire d'abord la sortie « Design » du lot mode Agent, qui peut toucher `canvas_work.py` et `catalog.py` | un test par point ; tests e2e du cadre | J1 à J5 ; `work_loop_eval.py`, `cache_bench.py`, `edit_failures_eval.py` ; captures light et dark, à 360 px et au bureau |
| **R6** Runner v11 (proposition) | E14, `NOFILE`/`NPROC` réglables, sortie de fond en fichier, bascule au fond, arrêt en deux temps du fond, garde des détachés, et les 6 réglages du spike du moteur | `deploy/runner/runner.py`, `tests/test_runner_v11_off.py` | **décision du propriétaire** ; un seul lot partagé avec le lot moteur | v11 éteint = v10 octet pour octet ; suite d'egress | installations J1, J2, J4 ; relais du moteur sur J5 |
| **Boîte à outils** | E18, E19 | `deploy/atelier/toolbox/**`, `birds/workshop/toolbox.py` | déjà lancé (`wf_d5f53904-386`) | `check.py` par capacité | voir la note ci-dessous |

### Ordre

1. **Maintenant**, en parallèle et sans fichier commun : R0, R7 (« avant »), R5.
2. **Fin d'impl-executor** : R1 et R2 en parallèle. R2 livre la colonne `generation` ; R1 la vérifie.
3. **Point de reprise de la boîte à outils prêt** : R3, avec une reconstruction unique.
4. **impl-chat** : R4, dans son lot ou juste après.
5. **Mesure « après »** de R7 : bras `project` / `qwen`, moteur `bird` / `upstream`.
6. **Décision du propriétaire** : R6.

**Coordination avec le lot moteur.** Son exécution du tour doit passer par `Workspace`. C'est là que vivent l'issue
inconnue, l'arrêt en deux temps et la récolte attribuée. Sans cela, E2 et E7 ne couvrent pas le bras moteur.

---

## Pour la boîte à outils

Note pour le lot `wf_d5f53904-386`. Source : la section « Image d'exécution » ci-dessus.

1. **Diagnostic de processus et de ports.** Installer et contrôler dans `check.py` : `procps` (`ps`, `pgrep`,
   `free`), `psmisc` (`fuser`), `lsof`, `rsync`, `bc`, `unzip` (déjà là), `file` (déjà là). L'agent s'en sert pour
   trouver un serveur de dev bloqué sur un port (`lsof -i :5173`, `fuser 5173/tcp`) ou un processus orphelin.
   - `pkill`, `killall` et `kill -1` restent refusés au modèle par `shellguard.refusal` : les installer ne change pas
     cette garde.
   - `less` est inutile sans TTY : l'enveloppe posera `PAGER=cat` et `GIT_PAGER=cat` (R1).
   - `gh`, `dnsutils`, `socat` et `man-db` n'ont pas d'usage derrière la passerelle.
2. **Contrôles qui font échouer le build**, comme `runtime.Dockerfile` l. 14-18. `check.py` échoue si l'un de ces
   outils manque : `python3`, `pip`, `venv`, `node`, `npm`, `pnpm`, `git`, `rg`, `jq`, `ps`, `lsof`, `chromium`,
   `bird-shot`, `bird-convert`, `soffice`, `pandoc`, `ffmpeg`, `convert`, `psql`.
3. **Node ≥ 22** est exigé par Qwen Code (`engines.node >= 22.0.0`), que le lot moteur fait tourner dans la machine.
   `check.py` doit le vérifier ; la version d'Ubuntu 26.04 est **[U]**.
4. **Versions consignées.** Qwen épingle sa base par empreinte. L'Atelier part de l'image Ubuntu de Railway, qu'on ne
   choisit pas. Il faut donc consigner dans `/opt/bird-atelier/toolbox.json` les versions réellement installées :
   `dpkg-query` pour apt, `pip freeze` pour la pile Python, versions npm globales, Chromium et Playwright 1.63.0.
   - La roue de dépendances (wheelhouse) doit être installée avec `--require-hashes`.
   - Ce manifeste alimente le bloc d'environnement (E5), qui ne doit jamais inventer une version.
5. **Instantané d'accessibilité dans `bird-shot.cjs`** (E18) :
   - `page.ariaSnapshot({mode: 'ai'})`, que Qwen appelle avec Playwright 1.62.1 ; l'existence de l'API en 1.63.0 est à
     confirmer par un essai ;
   - borné à environ 6 000 caractères, lignes trop longues sautées ;
   - champ séparé du texte de la page dans la sortie JSON ;
   - mesuré sur un banc de pages défectueuses.
   - Attribution : « Adapted from Qwen Code (Apache-2.0), `packages/browser-use/src/playwright/snapshot.ts`@2252cd31 ».
     Ce paquet contient aussi du code Playwright (Microsoft, `NOTICE`).
6. **Fichiers temporaires.** `/tmp` est en mémoire, 128 Mo par exécution. `bird-convert`, `bird-shot` et les installs
   doivent respecter `TMPDIR`, que R1 posera sur le disque de la session. Tester une conversion LibreOffice de 50 pages
   avec `TMPDIR` sur disque.
7. **Taille de fichier.** Tant que `RUNNER_FILE_MB` vaut 50 (E3, R3), tout gros binaire doit être **préinstallé** dans
   le point de reprise, jamais téléchargé dans une session : roues de plus de 50 Mo, navigateurs, le `bun` optionnel de
   107 Mo.
8. **Une seule reconstruction du point de reprise** avec R3, qui change `RUNNER_ENV` et ajoute
   `deploy/atelier/confine.py` à `FILES`. Mesurer avant et après la reprise (3,6-5,7 s aujourd'hui) et la taille du
   point de reprise.
9. **À ne pas ajouter** : `bwrap`. Le runner a déjà sa jail, et l'image de Qwen n'en a pas non plus.

---

## Limites

- **Lecture de code, aucune exécution de Qwen Code.**
  - Les comportements « en marche » viennent du code et de la documentation de Qwen, pas d'une observation.
  - Seul le spike du moteur (`qwencode-engine-spike.md`) a fait tourner la CLI publiée.
- **Les chiffres [M] sont ceux de l'équipe Qwen**, souvent sur un seul essai, et non refaits.
- **Côté Bird**, le lot impl-executor écrit encore dans `birds/workshop/**`, `birds/envs/sync.py` et
  `deploy/atelier/**`.
  - Les numéros de ligne **[B]** sont ceux du commit `cfd8139`. À relire sur l'état final de ce lot avant de lancer R1
    à R3.
- **Points [U]** à lever par la mesure :
  - l'origine du `Seccomp: 2` de la machine ;
  - la présence de `procps`, `lsof` et des autres outils dans l'Ubuntu de base ;
  - la version de Node ;
  - l'effet réel de `NOFILE` et `NPROC` à 256 ;
  - la lisibilité d'une variable témoin dans la liste des bacs à sable Railway ;
  - `ariaSnapshot` en 1.63.0.
- **Le contexte du modèle est passé à 262 144 jetons après la rédaction des quatre notes.** Les seuils de sortie et de
  compaction sont donc à remesurer, pas à reprendre tels quels.
- **Provenance.** Les textes du nouveau noyau de Qwen reprennent ceux d'un outil tiers (note boucle § 1.2). Ce document
  signale un risque, il ne tranche pas une question de droit.
