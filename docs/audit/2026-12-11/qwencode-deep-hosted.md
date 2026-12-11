# Qwen Code lu dans ses sources : le runtime hébergé (Managed Agent), et ce que Bird en reprend pour l'Atelier

*11/12/2026. Demande du propriétaire, mot pour mot : « pour la sandbox il faut vraiment le niveau de qwen code regarde
bien comment ca marche tu as le repo tu peux recuperer le code il est libre ». Cette étude complète
`qwencode-source-study.md` (lu dans le paquet npm, sans les sources) et `qwencode-atelier-PLAN.md` ; elle couvre un seul
domaine : **le runtime hébergé** (le serveur qui fait tourner des sessions d'agent pour d'autres personnes, leurs
fichiers, leur machine d'exécution, leur image).*

**Source.** Dépôt `QwenLM/qwen-code`, clone en lecture seule à `/home/user/qwenlm/qwen-code`, HEAD `2252cd31`
(« docs(design): record the cloud J5 results for the Hosted Store transport and parsed append (#20042) »), version
`0.29.9` (`package.json`). Licence **Apache-2.0** (en-têtes `SPDX-License-Identifier: Apache-2.0`, « Copyright 2026 Qwen
Team ») : tout code repris doit garder une ligne « adapté de Qwen Code (Apache-2.0), `<chemin source>` ». Les chemins
ci-dessous sont relatifs à la racine du dépôt Qwen Code, sauf ceux qui commencent par `birds/`, `deploy/atelier/` ou
`docs/` côté Bird.

**Méthode.** Lecture directe des fichiers (`sed`, `rg`, `cat`). Rien n'a été installé, construit ni exécuté dans le dépôt
Qwen Code ; ses fichiers `AGENTS.md` / `CLAUDE.md` / `QWEN.md` n'ont pas été suivis. Aucun chiffre de ce document n'a été
mesuré par nous.

**Marques.** **[C]** vérifié dans le code source (fichier et ligne donnés) · **[D]** lu seulement dans la documentation
ou un document de conception de Qwen Code (le code n'a pas été relu pour ce point) · **[M]** mesure publiée par l'équipe
Qwen dans un document (non refaite ici) · **[B]** lu dans le code de Bird · **[U]** non vérifié.

---

## 0. En une page

- **Trois runtimes, pas un.** (1) le démon local `qwen serve` (Node, un processus fils `qwen --acp` par espace de travail) ;
  (2) « Managed local » `qwen serve --managed` (le même démon + un serveur Java avec base H2 embarquée) ; (3) le **Managed
  Agent hébergé** : un plan de contrôle Java/Spring + MySQL, un **pool de « Hosted Harness »** (processus Node sans
  port d'écoute qui *tirent* le travail), un **Runtime Broker** qui place des **workers** Node exécutant les outils sur
  l'espace de travail. Le domaine « runtime hébergé » de cette étude, c'est (3) ; (1) et (2) donnent le modèle de capacité
  et les chiffres de démarrage à froid.
- **Le principe qui traverse tout le code : rien d'incertain n'est rejoué.** Une exécution d'outil dont l'issue est
  inconnue passe à `UNKNOWN` ; seule la réponse du runtime d'origine la règle ; jamais un autre runtime ne la relance
  (`packages/managed-agent-server/docs/runtime-broker.md`, « it never replays the call ») **[D]**, appliqué dans
  `RuntimeExecutionReconciler.java` / `RuntimeExecutionRecovery.java` **[C : classes présentes]**.
- **La conversation vit en base, les fichiers vivent sur un disque gardé.** Le journal de session (SQL, baux d'écriture
  à génération) permet à n'importe quel Harness de recharger une session « à froid » sans fichier local ; les fichiers
  de l'espace de travail restent **en place** sur un volume, protégés par une **identité physique** (marqueur
  `.qwen-managed-storage.json`, date de naissance du dossier, HMAC de l'identifiant de l'hôte). Pas de synchronisation
  vers git : git sert seulement à isoler (worktrees par session ou par agent enfant).
- **L'isolation des outils est faible par défaut** et le dit : en mode Kubernetes « les outils s'exécutent avec les
  droits du compte du serveur et peuvent atteindre des chemins hors de l'espace de travail »
  (`deploy/kubernetes/README.md`) **[D]**. Un profil confiné (`bwrap`, racine privée) existe dans le code mais n'admet
  que le shell au premier plan à la racine de l'espace (`WorkspaceExecutionProfile.java` l. 59) **[C]**, et **l'image
  d'exécution n'embarque pas `bwrap`** **[C]**. Sur ce point, l'Atelier de Bird (espaces de noms, réseau `lo` seul,
  passerelle de paquets, `nft`) est **déjà plus strict** : à ne pas régresser.
- **Cycle de vie hébergé, en chiffres** : prise (« claim ») par long sondage de 20 s ; au plus **8** ouvertures à froid
  simultanées par Harness ; bail d'écriture **60 s** renouvelé toutes les **20 s** ; mise en veille après **10 min**
  d'inactivité ; un tour non pris en **120 s** échoue `hosted_harness_capacity_unavailable` ; drain **45 s** au
  `SIGTERM` ; un Harness qui ne joint plus le plan de contrôle **45 s** laisse lui-même expirer ses baux **[C]**.
- **Ce que Bird devrait reprendre en premier** (§ 7) : préparer la machine **dès l'admission du tour** (événements
  `environment.provisioning` → `ready`/`failed`) ; un état **« inconnu »** pour une commande dont la machine a disparu,
  jamais rejouée ; une **génération** sur chaque machine, vérifiée à la récolte ; une création **idempotente** qui
  retrouve la machine peut-être créée au lieu d'en créer une seconde (défaut vérifié dans `birds/workshop/lifecycle.py`) ;
  un plafond d'ouvertures à froid simultanées et deux jauges de demande pour dimensionner la réserve chaude.

---

## 1. La carte : qui fait quoi

| Pièce | Où | Rôle | Marque |
|---|---|---|---|
| Plan de contrôle Java (Spring Boot, JDK 21) | `packages/managed-agent-server/**` (réacteur Maven : `contracts`, `control-plane`, `runtime-broker`, `persistence`, `runtime-http`, `runtime-host`, `runtime-local`, `runtime-external`, `runtime-ssh`, `runtime-static`, `adapters`, `server`, `verification`) | API publique signée `/v1/agents/**`, état des sessions, files d'opérations durables, Session Store privé, Runtime Broker embarqué | **[C]** (modules et paquets listés) |
| Session Store privé | routes `/internal/managed-session-store/v1/**`, tables `ma_*` (schéma `persistence/src/main/resources/db/managed-schema/V1__managed_schema.sql` : **58** `CREATE TABLE`) | journal de chaque session : baux d'écriture à génération, CAS de la tête, reçus idempotents, pages de restauration | **[D]** README l. 633-712 ; limites **[C]** `ManagedSessionStoreModels.java` |
| Hosted Harness | `qwen serve --profile hosted-harness --no-web` ; `packages/cli/src/serve/hosted-*.ts`, `hosted-harness-session/**` | fait tourner la boucle de l'agent ; **sans port d'écoute** en mode « pull » : il sonde `/internal/managed-harness-work/v1/poll` | **[C]** `hosted-harness-profile.ts`, `hosted-harness-work-poll.ts` |
| Runtime Broker | `runtime-broker/**` (`RuntimeBrokerService.java`, 1 849 lignes) | place, atteste, renouvelle, draine les workers ; règle les exécutions d'outils | **[C]** |
| Worker d'exécution | le même bundle `cli.js`, lancé `managed-runtime-worker` ; fournisseurs `local-process`, `ssh-process`, `external-scratch`, `external-workspace`, `static` | exécute fichiers et shell sur l'espace de travail | **[C]** `LocalProcessRuntimeProvisioner.java`, `ExternalWorkspaceProvisioner.java` |
| Déploiement | `deploy/kubernetes/**` (Helm), distribution de référence `packages/managed-agent-server/distribution/**` (systemd) | 1 serveur + 2 Harness + MySQL 8.4 par défaut | **[C]** |
| Démon local | `qwen serve` ; `packages/cli/src/serve/**` (706 fichiers) ; `packages/serve/**` ne contient que des utilitaires (`@qwen-code/serve`, « The daemon behind qwen serve », 74 fichiers) | Web Shell, sessions locales multi-clients | **[C]** |

Les trois niveaux de déploiement documentés (`docs/users/managed-agent-reference-deployment.md`) **[D]** : niveau 1
« texte seul » (Java + 1 Harness + MySQL sur un hôte Linux de confiance) ; niveau 2 « outils local-process » (Broker
embarqué, workers sur le même hôte, clé de chiffrement des identifiants, dossier d'état) ; niveau 3 Kubernetes (« hors du
périmètre d'acceptation de la distribution »).

---

## 2. Cycle de vie

### 2.1 Une session hébergée : créer, prendre, ouvrir à froid, mettre en veille, fermer

| Étape | Ce qui se passe | Chiffres | Source |
|---|---|---|---|
| **Créer** | `POST /v1/agents/sessions` avec en-tête `Idempotency-Key` **obligatoire** ; même clé = même session. Côté Harness, création stricte (`409` si l'autorité existe déjà) et chargement strict (`404` si elle manque, jamais d'initialisation) | — | **[D]** `docs/users/managed-agent-reference-deployment.md` § « Run a first Session » ; README l. 565-580 |
| **Demande** | une session sans détenteur vivant **enregistre une demande** de prise et attend | — | **[D]** README l. 795-802 |
| **Prendre (claim)** | chaque Harness sonde `/internal/managed-harness-work/v1/poll` ; le serveur garde la requête **20 s** au plus ; il ne remet une prise que dans un emplacement libre annoncé ; un Harness plein resonde toutes les **250 ms** ; jusqu'à **100** emplacements par sondage, **32** requêtes, **16 Mio** par requête | `WAIT_MILLIS = 20_000`, `FULL_WAIT_MILLIS = 250`, `MAX_SLOTS = 100`, `MAX_REQUESTS = 32`, `MAX_REQUEST_BYTES = 16L << 20` | **[C]** `hosted-harness-work-poll.ts` l. 26, 30 ; `HarnessWorkPoll.java` l. 53-61 |
| **Contrat** | le premier Harness dont les capacités se négocient fixe le contrat ; un Harness au contrat différent ne reçoit **aucune** prise ; fonctions exigées : `work-pull/1`, `harness-pool-owner/1`, `harness-instance-lifecycle/1`, `holder-channel/1`, `event-ingest/1`, `first-placement/1` | empreinte `sha256:` partagée Java ↔ Harness | **[C]** `HarnessWorkPoll.java` l. 64-65 ; **[D]** README l. 790-794 |
| **Ouvrir à froid** | la prise porte une `placementEpoch` et, pour une session déjà créée, sa charge (`load`) ; le Harness rejoue le chargement **dans son propre processus** ; au plus **8** ouvertures à froid simultanées, sinon `409 hosted_session_open_busy` (refus *avant* de publier quoi que ce soit) | `HOSTED_COLD_OPEN_LIMIT = 8` (« Candidate per-instance concurrent cold-open cap; measured likewise ») | **[C]** `hosted-session-suspension.ts` l. 16-18 ; `hosted-harness-session/session-open.ts` l. 1780-1783 |
| **Délai de prise** | un tour non soumis échoue `hosted_harness_capacity_unavailable` quand l'attente dépasse le délai, compté depuis la plus tardive de l'acceptation du tour et de la demande | `claimDeadline = 120 s` | **[C]** `ManagedAgentProperties.java` l. 780 |
| **Préparer l'environnement** | à chaque tour d'une session liée à un espace de travail, le plan de contrôle publie `environment.provisioning` puis « chauffe » le runtime ; le tour n'est soumis au Harness qu'une fois le runtime prêt (`environment.ready`) ou en échec (`environment.failed`) | attente bornée par `load-timeout` 120 s ; worker local prêt en ≤ **30 s** | **[C]** `HarnessCoordinator.java` l. 1248-1300 ; `ManagedAgentService.java` l. 1942-1944 ; `LocalProcessRuntimeProvisioner.java` l. 66 |
| **Résident** | bail d'écriture du journal renouvelé environ toutes les `bail / 3` | bail **60 s**, renouvellement **20 s** ; bail permis de 1 s à 300 s | **[C]** `ManagedAgentProperties.java` l. 792, l. 1024-1026 ; `ManagedSessionStoreModels.java` l. 40-41 |
| **Veille (suspension)** | après **10 min** sans activité, si aucun travail admis : le Harness scelle la tête du journal, libère la placement, retire la session de sa mémoire ; la prochaine requête refait demande → prise → ouverture à froid. Travail admis attendu au plus **30 s** ; **5** tentatives de démontage puis récupération opérateur | `HOSTED_IDLE_SUSPEND_MS = 10 * 60 * 1000` (« Candidate idle period; measured before suspension is enabled »), `HOSTED_SUSPEND_WORK_WAIT_MS = 30_000`, `HOSTED_SUSPEND_TEARDOWN_RETRY_CAP = 5` ; la variable d'environnement de test ne peut que **raccourcir** le délai, jamais désactiver la veille | **[C]** `hosted-session-suspension.ts` l. 16-22 ; `hosted-harness-session/session-suspension.ts` l. 133-145 (`QWEN_E2E_IDLE_SUSPEND_MS`) ; jusqu'à 10 % de gigue pour que les sessions ne s'endorment pas en même temps (`hosted-session-suspension.ts` l. 104-109) |
| **Réveil programmé** | avec `wake-dispatch.enabled`, une session en veille dont les seules entrées sont différées est scellée avec l'heure due ; un balayage SQL toutes les **2 s**, **8** sessions par passe, **30 s** de délai après une prise, la recharge à l'heure dite | défaut `false` | **[D]** README l. 737-780 |
| **Fermer / archiver / supprimer** | opérations durables `ma_operation`, réponse `202` + opération lisible ; fermer et supprimer refusent un tour actif et **scellent l'entrée** dès l'admission ; un travailleur de fond ferme la session côté Harness, attend qu'aucun Harness ne détienne le bail d'écriture, **draine la liaison du runtime**, puis termine ; supprimer pose une pierre tombale, la collecte des corps se fait plus tard par opérations typées | réessais avec recul exponentiel jusqu'au succès (« a `202` never means that tools stopped ») | **[D]** README l. 465-560 |
| **Perte d'un Harness** | ses baux expirent (≤ 60 s) ; la session enregistre une demande ; un autre Harness la prend et la recharge depuis le journal. Preuve publiée : tuer Java et Harness, **effacer leurs dossiers locaux**, et un second tour retrouve le contexte du premier | — | **[D]** README l. 680-700 ; `deploy/kubernetes/README.md` § « Verify a Session » |

**Ce qui n'est pas repris en vol** **[D]** (README l. 2255-2290) : un appel shell en cours, une continuation de préfixe
inachevée, une requête modèle trop grosse ou avec images, une session avec Hooks ou MCP. Le tour finit alors
`managed_runtime_recovery_blocked` avec une raison typée, et la session ne peut plus admettre de tour : « close it and
start a new Session ».

### 2.2 Un espace de travail : créer, lier, clôturer, migrer

1. **Créer** **[D]** (README l. 1034-1040) : `POST /api/agent/web-shell/v1/workspaces/create` (`displayName` 1-128
   caractères, `idempotencyKey`) ; gèle un reçu `WORKSPACE_CREATE` par acteur, crée un dossier séparé par locataire sous
   `QWEN_MANAGED_AGENT_WORKSPACE_CREATION_ROOT`, **enregistre son identité native et son marqueur**, publie l'espace
   `ACTIVE` avec le droit `OWNER` du créateur, le tout atomiquement. « There is no automatic storage deletion or arbitrary
   host-path import. »
2. **Lier** : une session porte `workspace.workspace_id` ; l'identité `(tenantId, workspaceId, sessionId)` est la même
   pour la session publique, le journal privé et la liaison du runtime **[D]** README l. 670-680.
3. **Exécuter** : un worker **par session** par défaut (`bound-session-isolation-class` = `session` ; `workspace`
   partage un worker) **[D]** `docs/users/managed-agent-configuration-reference.md` l. 269, 285.
4. **Clôturer, restaurer, migrer** : `fence` / `restore-original` (incrémente la révision de montage), migration hors
   ligne W1c (`retire` → `fence` → capture « W1b bundle » → copie externe → `prepare` → `promote`) **[D]** README
   l. 1720-1760, 2338-2358. Aucune migration en ligne, aucune récupération d'une source perdue.

### 2.3 Un worker d'exécution (fournisseur `local-process`)

- **Démarrer et attester** : le Broker lance le worker sur stdin et ne rend un bail qu'après que le processus s'est
  **attesté** comme la même identité ; poignée de main ≤ 30 s, 32 Kio de record « ready » au plus, 16 opérations, 64
  lecteurs, 4 arrêts simultanés au plus ; 5 s de grâce avant l'arrêt forcé **[C]** `LocalProcessRuntimeProvisioner.java`
  l. 66-71 (`READY_RECORD_LIMIT = 32 * 1024`, `MAXIMUM_OPERATIONS = 16`, `MAXIMUM_READERS = 64`, `MAXIMUM_STOPS = 4`).
- **États de la liaison** **[D]** README l. 2255-2265 et `docs/runtime-broker.md` : `READY`, `DRAINING`, `RELEASED`,
  `FAILED`, `LOST`, `RECOVERY_BLOCKED`, `OPERATOR_RECOVERY`. Une liaison `READY` persistée n'est **jamais réutilisée
  par un nouveau processus sans preuve** : adoption seulement après que le fournisseur a observé la ressource physique
  et que le Broker a ré-attesté l'identité ; sinon `runtime_reconciliation_required`.
- **Survivre au redémarrage du Broker** : `durable-local-process` (défaut `true`) inscrit chaque lancement dans le
  dossier d'état pour qu'un Broker redémarré **adopte** le même worker vivant ; l'unité systemd du serveur utilise
  `KillMode=process` « so Runtime workers survive a Broker restart » **[C]**
  `distribution/systemd/qwen-managed-agent-server.service` ; **[D]** configuration l. 276.
- **Arrêt prouvé** : sous Linux, chaque worker peut vivre dans une **cgroup v2 déléguée** propre
  (`qwen-runtime-<64 hex>`), avec un « trampoline » qui écrit le PID puis attend `start` avant `exec` ; l'arrêt écrit
  `cgroup.kill` et attend ; l'identité de la cgroup est enregistrée pour pouvoir la rouvrir après la mort du worker
  **[C]** `LinuxRuntimeCgroup.java` l. 22-75, l. 144. Aucune limite `memory.max` / `pids.max` / `cpu.max` n'est écrite :
  la cgroup sert à **contenir et tuer**, pas à plafonner **[C]** (aucune occurrence dans le code Java hors tests).

### 2.4 Le démon local (`qwen serve`)

- Un fils `qwen --acp` **préchauffé** pour l'espace principal ; un fils **à la demande** par espace secondaire de
  confiance ; aucun pour un espace non fiable. Plusieurs sessions d'un même espace se **multiplexent** dans le même
  fils. Après la dernière session, le fils est tué immédiatement par défaut (`channelIdleTimeoutMs` = 0) ou après une
  grâce **[D]** `docs/users/qwen-serve.md` l. 1136-1150 ; `docs/design/2026-07-31-daemon-capacity-model-and-memory-bounds.md`.
- Inactivité d'une session du démon : **30 min** par défaut **[C]** `server.ts` l. 919
  (`DEFAULT_SESSION_IDLE_TIMEOUT_MS = 30 * 60_000`).
- Durabilité **[D]** `qwen-serve.md` « Durability model » : un redémarrage du démon perd toutes les sessions vivantes ;
  les transcriptions restent sur disque et se rechargent ; l'anneau de rejeu SSE garde **8 000** trames.

### 2.5 Arrêt, santé, drain

- **Fichier de santé** au lieu d'un port : `$QWEN_RUNTIME_DIR/hosted-harness-health.json`, format
  `qwen-hosted-harness-health/1`, écrit **atomiquement** (fichier temporaire 0600 puis `rename`) avec `pid`,
  `instanceId`, `bootId`, `state` (`ACCEPTING` / `QUIESCING` / `DRAINED`), `pollStatus` (`starting` / `ok` / `refused`
  / `failed` / `stalled`), `lastPollAt`, `updatedAt` **[C]** `hosted-harness-health.ts`.
- **Sondes Kubernetes** : vivant = le PID existe, le format est le bon et `updatedAt` a moins de **30 s** ; prêt = en
  plus `state == ACCEPTING` et `pollStatus == ok` ; démarrage : 5 s × 60 essais **[C]**
  `deploy/kubernetes/chart/templates/deployment-harness.yaml` l. 122-141.
- **Drain** : au `SIGTERM` le Harness draine les sessions qu'il détient, **45 s** par défaut
  (`DEFAULT_HOSTED_HARNESS_DRAIN_TIMEOUT_MS = 45_000`), dans une grâce Kubernetes de **60 s** **[C]**
  `hosted-harness-profile.ts` l. 18-20 ; `deployment-harness.yaml` l. 64.
- **Auto-clôture** : si aucun sondage n'a abouti depuis **45 s** (« More than twice the long-poll wait »), le Harness
  arrête de renouveler les baux de ses sessions pour qu'ils expirent et qu'un autre les reprenne **[C]**
  `hosted-harness-work-poll.ts` l. 41-43, l. 640-653.

---

## 3. Persistance des fichiers

### 3.1 Où vivent les choses

| Donnée | Kubernetes (`deploy/kubernetes/chart/**`) | Managed local (`docs/users/managed-local-serve.md`) | Marque |
|---|---|---|---|
| Conversation (journal, ressources ≤ 64 Kio, pointeurs de point de contrôle) | MySQL 8.4 (StatefulSet, PVC 10 Gio) | H2 embarquée `database/managed.mv.db` | **[C]** chart ; **[D]** local |
| Fichiers des espaces de travail | PVC `<release>-workspaces` **ReadWriteOnce**, 10 Gio, monté sur `/workspaces`, `helm.sh/resource-policy: keep` | `~/.qwen/managed-local/workspaces/` | **[C]** `templates/runtime-pvc.yaml`, `deployment.yaml` l. 209, 306 |
| État privé du Broker et maison des workers (`QWEN_HOME`, `file-history`) | PVC `<release>-runtime`, 1 Gio, `/runtime-data` (`state/`, `home/`) | `runtime/`, `worker-home/` | **[C]** `deployment.yaml` l. 150-175, 211 |
| Harness | **rien de durable** : `/home/node/.qwen`, `/tmp`, `/workspace` en `emptyDir` | — | **[C]** `deployment-harness.yaml` l. 160-169 |
| Identité de l'hôte | `/etc/machine-id` monté en lecture seule (`hostPath`) | `IOPlatformUUID` sous macOS | **[C]** `deployment.yaml` l. 212-213, 310-312 ; **[D]** README l. 1685 |

« SQL, both PVCs, the credential Secret, node identity and original file identities form one deployment; copying PVC
contents to another host is not takeover authority. » **[D]** `deploy/kubernetes/README.md`. Sauvegarde : tout ensemble,
après avoir fermé les sessions et prouvé que plus aucun écrivain ne tourne **[D]** `managed-local-serve.md` l. 160-168.

### 3.2 Identité physique du stockage (W1a)

**[D]** README l. 1679-1720. Le dossier racine porte un marqueur `.qwen-managed-storage.json` (v2) avec : la **date de
naissance** du dossier (Linux : lue dans un seul instantané d'attributs JDK avec mtime, périphérique et inode ; refusée si
≤ époque ou égale à mtime ; macOS : `stat` natif en nanosecondes recoupé avec le JDK), et un **HMAC-SHA256 de
l'identifiant de l'hôte** (clé = `machine-id` ou `IOPlatformUUID`, entrée `Qwen-Code/verified-workspace/v2`), sans jamais
stocker l'identifiant brut. Règles : « An unregistered mount is never registered from the directory found at startup » ;
un marqueur manquant ou en conflit **ferme l'admission** ; aucune réparation automatique. La racine doit être **hors de
tout worktree git** ; le marqueur ne doit être ni lu ni écrit par les outils du modèle. « Tools are not confined by this
layout. »

### 3.3 Historique des fichiers (annuler, revenir en arrière)

Chaque session garde des **sauvegardes des fichiers suivis** par instantané, dans `QWEN_HOME/file-history` du worker ;
au rechargement, chaque instantané est revalidé et une sauvegarde manquante bloque (« Hosted file history backup is
unavailable ») **[C]** `packages/cli/src/serve/managed-runtime-file-history.ts`. Cet historique doit être conservé avec
le reste ; il ne suit pas une migration d'espace **[D]** README l. 2338-2345.

### 3.4 Git : isolation, pas synchronisation

- **Worktree par session** **[C]** `adapters/.../SessionWorktreeGit.java` l. 126 :
  `git worktree add -b <branche> -- <cible> <commit de base>` ; l. 186 `git worktree remove`. **[D]**
  `docs/users/managed-session-worktrees.md` : le premier message crée une copie isolée depuis HEAD sur sa propre branche ;
  les fichiers non commités, la configuration ignorée et les dépendances installées **restent dans la source** ; fermer,
  archiver ou supprimer la session **garde** la copie et la branche ; le nettoyage ne retire qu'une copie **propre** et
  **ne fusionne rien**. Git ≥ 2.40 exigé.
- **Agents enfants** : worktrees dans le stockage du parent, fusionnés ou jetés à la fermeture ; enfants « instantané »
  en lecture seule sur une copie gelée toujours jetée **[D]** configuration l. 270-273.
- **Git durci** quand le serveur lance le binaire git sur un dépôt non fiable **[C]**
  `adapters/.../ChildWorktreeGit.java` l. 1285-1335 : environnement **vidé** (seul `PATH` gardé), `HOME` et
  `XDG_CONFIG_HOME` privés, `GIT_CONFIG_NOSYSTEM=1`, `GIT_CONFIG_GLOBAL=<fichier privé>`, `GIT_ATTR_NOSYSTEM=1`,
  `-c core.hooksPath=<dossier vide>`, `-c core.fsmonitor=`, `-c gc.auto=0`, `-c maintenance.auto=false`,
  `GIT_TERMINAL_PROMPT=0`, `GIT_OPTIONAL_LOCKS=0`, `GIT_NO_REPLACE_OBJECTS=1`, `GIT_NO_LAZY_FETCH=1`,
  `GIT_ALLOW_PROTOCOL=none`, `GIT_CEILING_DIRECTORIES=<racine>`, `LC_ALL=C`, auteur et date fixes, sortie bornée.

### 3.5 Instantanés et récupération après perte

| Perte | Ce que fait Qwen Code | Marque |
|---|---|---|
| Un Harness | bail expiré, reprise par un autre, rechargement depuis le journal (instantané natif + queue) | **[D]** |
| Un worker, issue d'un outil inconnue | `UNKNOWN` ; `reconcileExecution` interroge le runtime **d'origine** et ne règle que sur sa réponse terminale ; jamais rejoué | **[D]** `docs/runtime-broker.md` |
| Une capture shell incomplète qui retient le bail de l'espace | procédure opérateur `operator-recovery` `inspect` → `prepare` → arrêt prouvé de **tous** les écrivains → fichier de preuve JSON (≤ 8 Kio, 0600, `restartPrevention: true`, `verifiedAt` ≤ 5 min dans le futur) → `complete` ; l'appel shell d'origine n'est ni fini, ni rejoué, ni certifié | **[D]** `docs/users/hosted-workspace-recovery.md` |
| Le disque de l'espace | aucune récupération : l'admission reste fermée tant que la correspondance d'origine vérifiée n'est pas présentée | **[D]** README l. 1745 |

« The software can check the registered worker identity and exact SQL holder, but it cannot prove that arbitrary escaped
descendants have stopped. The operator's statement is the trust boundary for that fact. »
(`docs/users/hosted-workspace-recovery.md`) **[D]**.

---

## 4. Locataires, isolation, authentification

### 4.1 Authentification de l'API publique

**[D]** README l. 1240-1290. Mode `auto` (défaut) : `open` sur la boucle locale, **refus de démarrer** ailleurs. Mode
`signed` : chaque requête porte `X-Qwen-Actor-Id`, `X-Qwen-Signature-Timestamp` (dérive permise **5 min**) et
`X-Qwen-Signature: v1=<HMAC-SHA256 hex>` sur la chaîne canonique
`"qwen-broker-auth-v1\n" + METHODE + chemin + requête brute + locataire + acteur + horodatage + SHA-256 du corps + Idempotency-Key`,
clé ≥ 32 octets ; corps signé ≤ **10 Mio**. Les en-têtes de locataire et d'acteur **seuls** n'authentifient personne.
Dérive par défaut confirmée **[C]** `BrokerSecurity.java` l. 136.

### 4.2 Identifiants internes (Helm)

**[D]** `deploy/kubernetes/README.md` : secret `<release>-keys` créé au premier `helm install`, **conservé** à la
désinstallation et réutilisé : `auth-signing-key`, `session-store-binding-key` (le jeton d'écriture devient un HMAC sur
`(tenantId, workspaceId, sessionId)` ; seul son SHA-256 est stocké), `harness-token`, `capability-digest`,
`mysql-password`, `mysql-root-password`, `model-api-key`, `runtime-broker-token`, `runtime-credential-key` (32 octets,
chiffrement AES-GCM des graines de provision), `web-token`. TLS interne : AC auto-signée de 10 ans, certificat de 365 j.
« Never replace a missing credential on a retained deployment with a new random value. »

### 4.3 Locataires et droits

Lecture/écriture SQL toujours filtrées par locataire ; droits par espace `OWNER` / `OPERATOR` / lecture ; une réponse
d'approbation shell ne peut venir **que du propriétaire enregistré** de la session (« that answer runs a command »)
**[D]** README l. 1086-1120. Limite reconnue : le Harness indexe ses sessions en mémoire par `sessionId` seul et ne compare
pas le locataire à l'attachement : « tenant isolation on attach is the caller's responsibility in this slice » **[D]**
README l. 565-580.

### 4.4 Isolation des outils (le point faible, assumé)

- **Par défaut, aucune** : « The tools execute with the server account's filesystem permissions and can reach paths
  outside the Workspace; use trusted workloads. » **[D]** `deploy/kubernetes/README.md`. En mode Kubernetes « LOCAL », les
  workers tournent **dans le conteneur du serveur Java** (uid 10001), à côté de ses identifiants **[C]**
  `deployment.yaml` l. 146-175, 209-213.
- **Environnement nettoyé** : les workers ne reçoivent aucune variable commençant par `QWEN_MANAGED_AGENT_`,
  `QWEN_MANAGEDAGENT_`, `QWEN_MANAGED_RUNTIME_BROKER_`, `SPRING_`, `OSS_`, `OTEL_` **[C]**
  `LocalProcessRuntimeProvisioner.java` l. 75-80 ; la carte `environment` est **refusée** au démarrage avec
  `local-process` **[D]** configuration l. 278. Démon local : `QWEN_SERVER_TOKEN` retiré, ainsi que `NODE_OPTIONS`,
  `npm_config_node_options`, `NODE_PATH`, `OPENSSL_CONF`, `NODE_REPL_EXTERNAL_MODULE`, `LD_PRELOAD`, `LD_AUDIT`,
  `DYLD_INSERT_LIBRARIES`, `BASH_ENV`, `ZDOTDIR`, `BASH_FUNC_*` **[D]** `qwen-serve.md` l. 836.
- **Profil confiné (optionnel)** : empreinte de capacité `PRIVATE_ROOT_CAPABILITY_DIGEST` ; la poignée enregistre la racine
  privée et l'identité (périphérique:inode) de `/usr/bin/bwrap` ; sans `bwrap` ou si la racine a changé :
  `managed_runtime_confinement_unavailable` ; ce profil n'admet que « confined foreground Shell at the Workspace root »
  **[C]** `WorkspaceExecutionProfile.java` l. 48-59 ; `LocalRuntimeStore.java` l. 470-482. Le document de conception
  le présente encore comme une « proposal » **[D]** `docs/design/2026-10-22-managed-local-process-confinement.md`.
- **Processus d'extensions** (Hooks, serveurs MCP) : contenus dans une cgroup v2 déléguée (`linux-cgroup`) ou un groupe de
  processus (`developer-process-group`, macOS) **[D]** configuration l. 241-243.
- **`web_fetch` du worker** : HTTPS public seulement, DNS vérifié **et épinglé** à chaque requête, réessai et
  redirection même hôte ; adresses privées et de métadonnées refusées ; pas de proxy hérité ; texte borné à **16 Kio**
  **[D]** README l. 713-735.
- **Conteneurs** : `runAsNonRoot`, uid 1000 (Harness) / 10001 (serveur), `readOnlyRootFilesystem: true`,
  `allowPrivilegeEscalation: false`, `capabilities: drop [ALL]`, `seccompProfile: RuntimeDefault`,
  `automountServiceAccountToken: false` **[C]** `deployment*.yaml`. **Aucune `NetworkPolicy`** dans le chart et **aucune
  limite CPU** (seulement des limites mémoire) **[C]** (`grep` vide ; `values.yaml`).
- **Distribution systemd** : `NoNewPrivileges=true`, `PrivateTmp=true`, `ProtectSystem=strict`, `ProtectHome=true`,
  `ReadWritePaths` restreints ; Harness en `KillMode=mixed` (ses outils meurent avec lui) **[C]**
  `distribution/systemd/*.service`.
- **Démon local** : « Multi-workspace mode is intended for one operator hosting several repos; it is not a multi-tenant
  isolation boundary » ; un démon par personne ou principal de sécurité, l'orchestrateur multi-locataire est « out of
  scope » **[D]** `qwen-serve.md` l. 1000-1010.

---

## 5. Capacité et mémoire

### 5.1 Hébergé

| Réglage | Valeur | Source |
|---|---|---|
| Requêtes / limites Kubernetes | serveur 250m / 512 Mio (limite 2 Gio) ; Harness idem ; MySQL idem ; passerelle Web 100m / 128 Mio (512 Mio) ; total demandé 1 000m et 2 Gio pour 1 + 2 + 1 | **[C]** `values.yaml` ; **[D]** README |
| Sessions par Harness | `QWEN_HOSTED_HARNESS_MAX_SESSIONS` (vide = seulement la limite de 8 ouvertures à froid : « one busy Pod can keep claiming until it runs out of memory ») ; `QWEN_HOSTED_HARNESS_MAX_TURNS` | **[C]** `hosted-harness-profile.ts` l. 16-46 ; **[D]** README K8s |
| Cache des corps de messages | **256 Mio** par Harness (`QWEN_HOSTED_HARNESS_MESSAGE_BODY_CACHE_MIB`) | **[D]** |
| Base | MySQL `max_connections=151`, pool Druid `max-active=20` par serveur → ≈ **6** répliques serveur | **[D]** |
| Journal | ressource en ligne ≤ **64 Kio**, transaction ≤ **8 Mio** et **256** événements, événement ≤ **1 Mio**, pièce jointe ≤ **8 Mio**, requête modèle ≤ **32 Mio**, page de restauration ≤ 1 000 transactions / 8 Mio | **[C]** `ManagedSessionStoreModels.java` l. 19-41 ; **[D]** README l. 650 |
| Téléversement | ≤ **8 Mio** par fichier, jamais d'écrasement | **[D]** README l. 1028-1032 |
| Jauges de dimensionnement | `managed.harness.claim.demand` (sessions en demande sans réservation vivante) et `managed.harness.claim.oldest_age` ; une requête pour toute la base, en cache **5 s** ; à agréger par `max`, pas `sum` | **[D]** README l. 820-833 |
| Coût d'une session résidente inactive | « 51–56 SQL statements per idle minute per Session » sur un banc historique, « must be measured again » | **[M]** `docs/design/2026-11-16-managed-stateless-harness.md` l. 41 |

### 5.2 Démon local (le modèle qui a fait école)

**[D]** `docs/design/2026-07-31-daemon-capacity-model-and-memory-bounds.md`, constantes **[C]** :

- **Une limite de nombre n'est pas une limite de mémoire.** La mémoire est dans les fils (30-50 Mio par session), pas
  dans la racine : « a byte budget over the root's heap does not observe it, bound it, or refuse it ».
- **D'abord un dénominateur** : `availableMemoryMb` = limite de la cgroup sinon `os.totalmem()` ; budget = 50 % ; réserve
  de la racine `clamp(10 %, 256, 1024)` Mio ; « insufficientMemory » sous 1 024 Mio, **jamais gonflé**.
- **Observer avant d'imposer** : niveaux `soft` / `hard` / `critical` à **0,5 / 0,65 / 0,8** du dénominateur
  (`daemon-memory-pressure.ts` l. 19-21 **[C]**) ; source `rss`, `heap` ou `unknown` (« `unknown` is not the same as
  `normal` »).
- **Partition fixe** : un plafond constant par fils, admission plafonnée pour que la somme reste dans le pool (« V8 cannot
  lower a running child's ceiling »).
- **Borner chaque conteneur** : trame ACP ≤ **64 Mio**, file ≤ **256** messages / 64 Mio, profondeur JSON 64, 10 000
  nœuds, 4 096 éléments ; dépassement = retrait de la seule génération du canal fautif.
- **Admission à la charge** : échantillon toutes les **2 s** ; entrée si charge par cœur ≥ **2** et retard p99 de la
  boucle ≥ **250 ms**, ou p99 ≥ **1 000 ms** seul, pendant **3** échantillons → `503 system_overloaded`,
  `Retry-After: 15` ; seules les créations qui lancent un fils sont refusées **[C]** `load-admission.ts` l. 10-17 ;
  **[D]** `qwen-serve.md` l. 171.
- Coût à N = 5 sessions sur un espace : démon **30-50 Mo**, fils partagé **60-100 Mo** **[D]** `qwen-serve.md` l. 1140-1150.
- Plafonds par défaut : 256 espaces enregistrés, **800** sessions au total, 32 par espace, 5 invites en attente par
  session, SSE à 80 % du plafond de connexions **[D]** `qwen-serve.md` l. 165-175, 855.

---

## 6. Démarrage à froid : les chiffres

| Mesure | Valeur | Source |
|---|---|---|
| Démon : départ du processus → port ouvert | **203 ms** (un essai) | **[M]** `docs/design/2026-07-13-cold-first-session-support.md` |
| Démon : `/health` puis `POST /session` à froid | **1 033 ms** navigateur / **962 ms** démon (un essai) | **[M]** idem |
| Démon : `POST /session` préchauffé | **222 ms** / **221 ms** | **[M]** idem |
| Démon : échantillon aval `0.19.3-preview.2` | P50 **2 534 ms** de la santé à la session ; P50 **1 713 ms** pour `POST /session` | **[M]** idem |
| Fils ACP : `config_setup` / `startChat` | ≈ **200 ms** / ≈ **140 ms** | **[M]** idem |
| Sessions suivantes du même espace | « <200 ms after first session » | **[D]** `qwen-serve.md` l. 1150 |
| Harness hébergé, banc J5 (4,00 tours/s offerts, 180 s) | premier texte durable P95 **1,261 → 0,896 s** ; CPU du Harness par tour vérifié **279,0 → 268,5 ms** ; fil principal **244,6 → 236,3 ms** ; fil principal saturé à **4 tours/s** ; **138-143** commits de texte par tour | **[M]** `docs/design/2026-12-11-hosted-store-parsed-append.md` l. 10, 77-80 |
| Worker local prêt | ≤ **30 s** (délai fixe) | **[C]** `LocalProcessRuntimeProvisioner.java` l. 66 |
| Fournisseur externe : démarrage / requête | **2 min** / **30 s** (connexion 5 s) | **[C]** `ManagedAgentProperties.java` l. 1119-1121 ; **[D]** configuration l. 282-283 |
| Après redémarrage d'un Harness | un nouveau tour peut attendre le bail précédent : **60 s** | **[D]** `deploy/kubernetes/README.md`, `managed-local-serve.md` |
| Ouverture à froid avec MCP | connexion et découverte jusqu'à **25 s** chacune | **[D]** `2026-11-16-managed-stateless-harness.md` l. 269 |
| Sondes Kubernetes | Harness 5 s × 60 = **300 s** ; serveur 5 s × 120 = **600 s** (Flyway avant prêt) | **[C]** chart |

L'équipe Qwen écrit elle-même que ses valeurs de veille (10 min) et d'ouvertures (8) sont des « candidats » à mesurer,
et que ses mesures locales sont « illustrative single runs, not an acceptance benchmark » ; la conclusion de performance
exige « at least 30 serialized cold starts in the representative downstream environment » **[D]**.

Repère Bird (mesuré par Bird, `docs/ATELIER.md`) **[B]** : machine prise dans la réserve chaude prête en **1,0 à 1,6 s** ;
sans réserve, depuis le point de reprise avec Chromium, **5,8 à 8,0 s**.

---

## Image d'exécution

### Comment elle est construite

`deploy/kubernetes/runtime.Dockerfile` (22 lignes) **[C]** n'est pas une image partant de zéro : elle **assemble deux
images construites depuis la même révision** :

1. `SERVER_IMAGE` = `packages/managed-agent-server/Dockerfile` : construction `maven:3.9.11-eclipse-temurin-21`, puis
   exécution `eclipse-temurin:21-jre` (**étiquette, pas d'empreinte**), JAR exécutable `qwen-managed-agent-server-*-exec.jar`
   renommé `/app/qwen-managed-agent-server.jar`, `USER 10001`, `EXPOSE 8080` **[C]**.
2. `HARNESS_IMAGE` = `Dockerfile` racine (l'image « CLI », aussi image bac à sable `SANDBOX=qwen-code-sandbox`,
   `sandboxImageUri` = `ghcr.io/qwenlm/qwen-code:0.29.9`) **[C]**.

`runtime.Dockerfile`, ligne par ligne **[C]** :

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
| Base | `docker.io/library/node:22-slim@sha256:83f487e0a63425e5b4d146fb5e5be574bcbe1b7b843d3ebafdd95eaf7767a7e5`, **épinglée par empreinte** (« a co-resident job can retag a mutable base tag with a poisoned image, but a digest cannot be moved ») | Node 22 (+ npm et corepack fournis par l'image officielle **[U]**) ; Debian « slim » (version de Debian non lue) | **[C]** `Dockerfile` l. 2-7, 101 |
| Paquets apt (18), `--no-install-recommends`, **versions non épinglées** (celles de la Debian de la base) | `python3`, `man-db`, `curl`, `dnsutils`, `less`, `jq`, `bc`, `gh`, `git`, `unzip`, `rsync`, `ripgrep`, `procps`, `psmisc`, `lsof`, `socat`, `ca-certificates`, `fonts-dejavu-core` | — | **[C]** `Dockerfile` l. 119-139 |
| Préfixe npm global | `NPM_CONFIG_PREFIX=/usr/local/share/npm-global`, ajouté au `PATH` | — | **[C]** l. 143 |
| Paquet npm global 1 | `@qwen-code/qwen-code` (bundle `cli.js` unique fait par esbuild, `vendor/`, profils `*.sb`) | **0.29.9**, `engines.node >= 22.0.0` | **[C]** `Dockerfile` l. 89-96, 153-180 ; `package.json` |
| Paquet npm global 2 | `@qwen-code/native-linux-x64` ou `-arm64` : outils natifs **`ripgrep`**, **`session-scan`**, **`landlock-run`** (le dossier `packages/core/vendor/` contient aussi `tree-sitter`) | même version | **[C]** `scripts/release-packages.mjs` l. 31, 39 |
| Dépendances optionnelles déclarées du paquet 1 | `sharp` (version installée exacte, `^0.35.5` exigé par le cœur), `@lydell/node-pty*` `1.2.0-beta.10`, `@qwen-code/audio-capture`, `@teddyzhu/clipboard*` `0.0.5` ; présentes seulement si le registre npm était joignable au moment du `npm install -g` | — | **[C]** `scripts/prepare-package.js` l. 744-779, 832-846 ; installation effective **[U]** |
| Java | JRE **Temurin 21** copié dans `/opt/java/openjdk` | 21 (étiquette `21-jre`) | **[C]** |
| Application | `/app/qwen-managed-agent-server.jar` (Spring Boot ; H2, pilote MySQL, fastjson2 2.0.65) | même révision | **[C]** ; fastjson2 **[D]** |
| Lanceur | `/opt/qwen/bin/start-server` (§ ci-dessous) | — | **[C]** |
| Utilisateurs | `qwen-managed` uid **10001**, gid 1000, maison `/runtime-data/home` non créée ; l'image CLI seule n'a **pas** de `USER` (root), Kubernetes impose uid 1000 pour le Harness | — | **[C]** |
| Point d'entrée | `ENTRYPOINT ["/opt/qwen/bin/start-server"]`, `CMD []` ; l'image CLI seule : `CMD ["qwen"]` | — | **[C]** |
| Contrôles au build | `node --version`, `java -version`, `test -r …/cli.js`, `test -x /usr/bin/stat` | — | **[C]** |
| Environnement au lancement (chart) | `QWEN_MANAGED_AGENT_NODE_EXECUTABLE=/usr/local/bin/node`, `…_RUNTIME_WORKER_ENTRY=/usr/local/share/npm-global/lib/node_modules/@qwen-code/qwen-code/cli.js`, `…_RUNTIME_PROVISIONER=local-process`, `…_RUNTIME_ISOLATION=session`, `…_APPROVAL_MODE=default`, `…_WORKSPACE_CHILD_AGENTS_ENABLED=false`, `…_TOOL_PUBLICATION_ENABLED=false`, `QWEN_HOME=/runtime-data/home` | — | **[C]** `deployment.yaml` l. 146-175 |

### Le lanceur `start-server.sh` (27 lignes) **[C]**

`set -eu` ; `umask 077` ; si le Broker n'est pas explicitement désactivé, pour le dossier d'état et `QWEN_HOME` : refus
d'un lien symbolique (« Runtime private directory must not be a symlink. »), création en `0700` s'il manque, refus de
toute entrée qui n'appartient pas à l'uid courant ou qui n'est ni dossier ni fichier (« Runtime private state contains an
unowned or unsupported entry. »), puis `chmod 700` des dossiers et `600` des fichiers (Kubernetes peut les avoir élargis
avec `fsGroup`) ; enfin `exec java -jar`. Testé par `deploy/kubernetes/runtime.test.mjs` (lien symbolique refusé, uid
étranger refusé, modes restaurés).

### Ce qu'elle n'a pas

**Pas de `bwrap`** (le profil confiné exige `/usr/bin/bwrap` : il est donc indisponible dans cette image), pas de
`pip` ni de `venv`, **pas de compilateur** (`make`, `g++` seulement à l'étape de construction), pas de navigateur, pas de
LibreOffice, pandoc, ffmpeg ou ImageMagick, pas de client ni de serveur de base de données, aucune bibliothèque Python de
données. Système de fichiers racine **en lecture seule** : seuls `/workspace`, `/tmp`, `/workspaces` et `/runtime-data`
sont inscriptibles, donc rien ne s'installe globalement ; `npm install` dans un espace de travail reste possible tant que
la sortie réseau est ouverte, ce que le chart ne restreint pas **[C]**.

### Face à la boîte à outils de l'Atelier **[B]** (`deploy/atelier/toolbox/install.sh`, `manifest.py`)

| | Qwen Code (image d'exécution) | Atelier de Bird |
|---|---|---|
| Langages | Node 22, Python 3 (sans pip), Java 21 | Python 3 + venv + dev, Node, npm, pnpm, gcc / build-essential |
| Recherche, git | git, ripgrep, jq, gh | git, ripgrep, jq |
| Diagnostic de processus et de ports | `procps`, `psmisc`, `lsof`, `socat`, `less`, `bc`, `dnsutils`, `rsync`, `man-db` | non listés dans `install.sh` (présence dans Ubuntu 26.04 de base **[U]**) |
| Documents, médias, données | aucun | LibreOffice, pandoc, ffmpeg, ImageMagick, Chromium, PostgreSQL, SQLite, pandas, polars, duckdb, Jupyter, Playwright… |
| Confinement | aucun dans l'image | jail du runner (espaces de noms, `lo`, passerelle) + `nft` |

---

## 7. Ce que Bird devrait reprendre (classé)

Chaque point : la source Qwen Code, le fichier de Bird visé, pourquoi, et la mesure avant / après exigée par `CLAUDE.md`.
Aucun ne touche `deploy/runner/**`.

1. **Préparer la machine dès l'admission du tour, avec des événements d'état venant du harnais.**
   Source : `packages/managed-agent-server/control-plane/.../session/HarnessCoordinator.java` l. 1248-1300
   (`warmRuntime` publie `environment.provisioning` puis chauffe le runtime ; le tour n'est soumis qu'une fois prêt),
   `ManagedAgentService.java` l. 1942-1944 (`starting` / `ready` / `failed`). Bird : au début d'un tour sur un projet dont
   la politique est Atelier, lancer `Manager.ensure` en arrière-plan (`birds/workshop/lifecycle.py`) sans attendre que le
   modèle demande un outil ; une ligne d'état « Atelier : démarrage… / prêt / indisponible » vient du résultat réel de
   `ensure` (jamais du texte du modèle). Pourquoi : masquer 1,0-1,6 s (réserve) ou 5,8-8,0 s (à froid) derrière les
   premiers jetons. Mesure : délai envoi → premier résultat d'outil sur les parcours fixes de `qwencode-atelier-PLAN.md`
   § 6, avant / après.

2. **Un état « inconnu » pour une commande dont la machine a disparu, jamais rejoué automatiquement.**
   Source : `packages/managed-agent-server/docs/runtime-broker.md` (« fails ambiguous dispatch outcomes as `UNKNOWN` …
   it never replays the call »), `runtime-broker/.../RuntimeExecutionReconciler.java`, README l. 2275 (« An in-flight
   Shell call and unknown external effects stay blocked rather than replayed »). Bird : Railway détruit une machine
   inactive et un manque de mémoire peut tuer une commande ; le résultat de `run_shell_command` doit alors dire, en
   français et en données structurées, « issue inconnue : la commande a pu modifier des fichiers ou des services ; vérifie
   avant de relancer », la récolte de cette machine est refusée et aucun réessai n'est lancé sur la machine suivante ; le
   modèle décide en le sachant. Tests : `FakeDriver.vanish` pendant une commande (`tests/test_workshop_*.py`).

3. **Création idempotente : retrouver la machine peut-être créée au lieu d'en créer une seconde.**
   Source : `docs/runtime-broker.md` § « External scratch Runtime » et `docs/design/2026-10-23-external-runtime-provider.md`
   (poignée logique persistée **avant** le premier appel, `provision` idempotent sur `provisionRequestId`, « It must not
   replace an existing physical resource after a lost response », `observe` en lecture seule, `GONE` ne déclenche jamais
   de remplacement silencieux). Défaut vérifié chez Bird **[B]** : `Manager._create` (`birds/workshop/lifecycle.py`
   l. 402-410) traite toute `DriverError` de `driver.create` comme un échec (`_failed`), y compris `down` levé par
   `RailwayDriver._post` sur une erreur de transport (`birds/workshop/railway.py` l. 157-160) : si Railway a créé la
   machine mais que la réponse s'est perdue, elle n'est inscrite nulle part, tourne et se facture jusqu'à son arrêt pour
   inactivité, et l'appel suivant en crée une autre. Correctif : sur `down` ou `bad_answer`, lister
   `sandboxes(environmentId)` et chercher le libellé `bird-<12 hex>` de la ligne avant tout nouvel `sandboxCreate` ;
   adopter la machine trouvée, détruire les doublons dans `reap`. Mesure : test avec un pilote factice qui crée puis
   perd la réponse ; nombre de machines orphelines avant / après.

4. **Une génération par machine, vérifiée à chaque appel et à chaque récolte.**
   Source : `ManagedSessionStoreModels.java` l. 40-41 (bail de 1 s à 300 s), `ManagedAgentProperties.java` l. 792 et
   l. 1024-1026 (60 s, renouvelé toutes les 20 s), `hosted-session-suspension.ts` l. 41-43 (`suspensionReconcileMs` =
   bail + délai de requête + marge, « any acquire bumps the generation and fences the old seal »),
   `hosted-harness-work-poll.ts` l. 41-43 et 640-653 (auto-clôture après 45 s sans contact). Bird : un entier
   `generation` sur la ligne de machine (`birds/workshop/store.py`), incrémenté à chaque création ou adoption ; il voyage
   avec chaque commande et chaque récolte ; `birds/envs/sync.py` `accept` refuse une récolte d'une génération dépassée
   (deux processus serveur, ou une relance après un délai dépassé, ne doivent jamais faire accepter la récolte d'une
   machine remplacée). Le serveur garde aussi l'empreinte du manifeste qu'il a poussé, au lieu de croire le manifeste
   écrit dans `/work/<session>/` par du code qui tourne sous le même uid que la session.

5. **Plafond d'ouvertures à froid simultanées, délai de prise, et deux jauges de demande.**
   Source : `hosted-session-suspension.ts` l. 18 (`HOSTED_COLD_OPEN_LIMIT = 8`) et `session-open.ts` l. 1780-1783
   (`409 hosted_session_open_busy` **avant** de publier quoi que ce soit), `ManagedAgentProperties.java` l. 780
   (`claimDeadline` 120 s), README l. 820-833 (`managed.harness.claim.demand`, `managed.harness.claim.oldest_age`, cache
   5 s, agrégation `max`). Bird : borner les `sandboxCreate` simultanés par processus serveur (Railway limite à 1 000
   requêtes par heure, `docs/ATELIER.md`) avec un refus clair et un `Retry-After` ; un délai au-delà duquel le tour
   continue en « Calcul » ou s'arrête avec un message français ; deux chiffres exposés (machines attendues, plus vieille
   attente) pour régler `BIRD_ATELIER_POOL` sur la demande mesurée plutôt que sur 2 fixe.

6. **Mise en veille seulement quand rien n'est admis ; dernière récolte avant destruction.**
   Source : `hosted-session-suspension.ts` (compteur `admittedWork`, attente bornée de 30 s, porte
   `open` / `closing` / `blocked`, 5 essais de démontage), `hosted-harness-instance.ts` (`ACCEPTING` / `QUIESCING` /
   `DRAINED`). Bird : `Manager._put_away` et `reap` (`birds/workshop/lifecycle.py` l. 536, 578, 584) rangent une machine
   « prête » inactive d'après `last_used_at` ; avant de la détruire : la marquer `draining` (plus aucune commande, plus
   de prise depuis la réserve), vérifier qu'aucune tâche de fond ne tourne, faire une dernière récolte, puis détruire.
   Sinon une tâche de fond longue perd ce qu'elle a produit. Mesure : test avec une tâche de fond en cours au moment du
   balayage.

7. **Environnement des commandes vérifié propre.**
   Source : `LocalProcessRuntimeProvisioner.java` l. 75-80 (préfixes retirés), `qwen-serve.md` l. 836 (variables du
   chargeur retirées : `NODE_OPTIONS`, `LD_PRELOAD`, `LD_AUDIT`, `BASH_ENV`, `ZDOTDIR`, `BASH_FUNC_*`, `OPENSSL_CONF`,
   `NODE_PATH`…). Bird : ajouter à `deploy/atelier/selftest.py` une preuve qu'une session ne voit ni jeton du runner, ni
   variable `BIRD_*` / `RAILWAY_*` (dont `RAILWAY_PUBLIC_DOMAIN_8080`), et qu'une variable du chargeur posée par une
   commande ne survit pas à la suivante. Coût faible, gain de sécurité direct.

8. **Lanceur qui vérifie l'état privé au démarrage.**
   Source : `deploy/kubernetes/start-server.sh` (umask 077, refus des liens symboliques et des entrées étrangères, modes
   0700 / 0600) et son test `deploy/kubernetes/runtime.test.mjs`. Bird : la même vérification dans
   `deploy/atelier/start.sh` sur les dossiers d'état du profil Atelier, avec un test équivalent ; la machine refuse de
   servir si l'état ne lui appartient pas.

9. **Image : contrôles au build et outils de diagnostic.**
   Source : `deploy/kubernetes/runtime.Dockerfile` l. 14-18 (le build échoue si `node`, `java`, `cli.js` ou `stat`
   manquent), `Dockerfile` l. 119-139 (paquets). Bird : le nom du point de reprise est déjà le hachage des fichiers
   **[B]** ; ajouter à `deploy/atelier/toolbox/check.py` la présence de `ps` / `pkill` (procps), `killall` / `fuser`
   (psmisc), `lsof`, `less`, `rsync`, `unzip`, `bc` : ce sont les outils dont l'agent se sert pour trouver un serveur de
   développement bloqué sur un port ou un processus orphelin ; les installer s'ils manquent. `gh`, `dnsutils`, `socat`
   n'ont pas d'usage derrière la passerelle de l'Atelier.

10. **Mesurer la pression mémoire avec un dénominateur, avant d'imposer.**
    Source : `docs/design/2026-07-31-daemon-capacity-model-and-memory-bounds.md`, `daemon-memory-pressure.ts` l. 19-21
    (0,5 / 0,65 / 0,8 ; `unknown` n'est pas `normal`). Bird fait déjà la « partition fixe » que ce document recommande
    (`RUNNER_MEM_MB` 1 536 × 2 ≈ 3,3 Go < 4 Go, `docs/ATELIER.md`) **[B]**. Reste à exposer `memory.current / memory.max`
    de la machine dans ses faits (`Workspace.facts`), à refuser une nouvelle tâche de fond au niveau `critical` avec un
    message clair, et à noter les niveaux observés sur les parcours.

11. **Worktree (branche) par session pour les tâches parallèles d'un même projet.**
    Source : `adapters/.../SessionWorktreeGit.java` l. 126 et 186, `docs/users/managed-session-worktrees.md` (copie depuis
    HEAD, fermer garde la branche, le nettoyage ne retire qu'une copie propre, rien n'est fusionné d'office). Bird : deux
    conversations sur le même projet écriraient chacune sur `bird/session/<n>` côté serveur et dans leur propre
    `/work/<session>/project`, avec fusion proposée en carte. Moins urgent : Bird a déjà une branche de côté
    `bird/machine/<n>` pour les conflits **[B]** `birds/envs/sync.py`.

12. **Recette « git durci » pour tout binaire git lancé sur un dépôt non fiable.**
    Source : `adapters/.../ChildWorktreeGit.java` l. 1285-1335 (§ 3.4). Le git du serveur de Bird est écrit en Python et
    n'exécute ni crochet ni filtre **[B]** `birds/canvas/gitrepo.py` : rien à changer aujourd'hui. À appliquer le jour où
    Bird lance `git` (import d'un dépôt, outil côté serveur) hors de la jail.

### Ce que Bird ne doit **pas** reprendre

- **Des outils non confinés** : le mode LOCAL de Qwen Code exécute les outils avec les droits du serveur, dans son
  conteneur. L'Atelier a une jail réseau et processus prouvée **[B]** ; c'est un avantage à garder.
- **Une sortie réseau ouverte** : le chart n'a aucune `NetworkPolicy` **[C]**. La passerelle de paquets de Bird et la
  règle `nft` restent la référence.
- **L'approbation `yolo` par défaut** du serveur (`ManagedAgentProperties.java` l. 753 **[C]** ; le chart la remet à
  `default`) : Bird garde ses consentements signés.
- **La récupération opérateur avec déclaration écrite et l'identité par date de naissance du dossier** : utiles pour des
  disques précieux et des hôtes durables ; une machine Atelier est jetable et git est la vérité, détruire la machine est
  une preuve d'arrêt plus forte qu'une déclaration.
- **L'empilement Java + MySQL + Helm** : le modèle de cycle de vie se reprend sans lui.

---

## 8. Limites de cette lecture

- Le code Java (660 fichiers sous `src/main/java`) a été lu par sa structure, ses constantes et ses classes clés
  (`HarnessWorkPoll`, `HarnessCoordinator`, `LocalProcessRuntimeProvisioner`, `LocalRuntimeStore`, `LinuxRuntimeCgroup`,
  `WorkspaceExecutionProfile`, `ChildWorktreeGit`, `SessionWorktreeGit`, `ManagedAgentProperties`,
  `ManagedSessionStoreModels`), pas ligne à ligne ; les machines à états complètes des liaisons et des exécutions sont
  rapportées depuis la documentation **[D]**.
- Aucune mesure n'a été refaite ; les chiffres **[M]** sont ceux publiés par l'équipe Qwen, souvent sur un seul essai.
- La version de Debian de `node:22-slim` et la présence effective des dépendances optionnelles npm dans l'image n'ont pas
  été vérifiées (pas de construction d'image).
- L'équipe Qwen marque elle-même plusieurs pièces comme non acceptées en production : Kubernetes « outside this
  distribution's acceptance scope », réplication multiple, reprise entre hôtes, CSI, fournisseur externe pour les outils
  (« do not enable this provisioner for production tool use yet ») **[D]**.
