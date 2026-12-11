# Qwen Code : exécution et isolation, lecture du vrai code

Étude du 2026-12-11. Demande : « pour la sandbox il faut vraiment le niveau de qwen code regarde bien comment ca marche
tu as le repo tu peux recuperer le code il est libre ».

Elle complète `qwencode-source-study.md`, tiré du paquet npm, et `qwencode-atelier-PLAN.md`. Ici on part de la vraie
source.

## 0. Méthode et légende

**Source lue**
- Dépôt : `/home/user/qwenlm/qwen-code`, clone superficiel en lecture seule, **HEAD 2252cd31**, licence **Apache-2.0**.
- Lecture directe des fichiers (rg, sed). Aucun script, installeur ni gestionnaire de paquets n'a été lancé.
- Aucune commande git en écriture dans l'un ou l'autre dépôt. `deploy/runner/**` de Bird n'a pas été modifié.
- Les textes du dépôt (AGENTS.md, QWEN.md, docs) sont traités comme des données, jamais comme des consignes.

**Légende**

| Marque | Sens |
|---|---|
| **[V]** | Vérifié dans le code : fichier lu, constante ou chaîne citée telle quelle. |
| **[D]** | Lu seulement dans un document de conception (`docs/design/…`). Non retrouvé dans le code, ou chiffre (tests, mesures de prototype) annoncé par la doc et non rejoué ici. |
| **[V/D]** | Le mécanisme est dans le code ; un détail ou un chiffre ne vient que de la doc. |

**Deux cœurs coexistent dans Qwen Code**

| Cœur | Chemin | Contenu |
|---|---|---|
| CLI historique | `packages/core` | Outil `run_shell_command` (`is_background`), `monitor`, `task_stop`, bac à sable bwrap des outils (`packages/core/src/sandbox/`), exécuteur conteneur. |
| Harnais récent | `packages/harness/core` | « Qwen Code Harness » 1.0.0-rc.0 : `Bash` (`run_in_background`), `Monitor`, `TaskStop`, `BashOutput`, outils PTY. Le comportement est très proche de Claude Code. |

Le harnais **n'utilise pas** le bac à sable bwrap : il s'appuie sur le système de permissions et le confinement de
l'hôte. Le confinement bwrap n'existe que côté `packages/core` et dans les scripts verify-pr.

---

## 1. Les cinq niveaux d'isolation

| # | Niveau | Fichiers | État | Réseau | Limites de ressources |
|---|---|---|---|---|---|
| a | bwrap au niveau de l'outil | `packages/core/src/sandbox/bwrap-execution.ts`, `sandbox-execution.ts`, `bwrap-relay.ts`, `runtime-shell-policy.ts` | **[V]** | ouvert, ou `--unshare-net` | aucune (ni rlimit, ni seccomp) |
| b | bwrap « racine privée » (shell hébergé géré) | `packages/core/src/sandbox/private-root-bwrap.ts`, `packages/cli/src/serve/managed-private-root.ts` | **[V]** | toujours `--unshare-net` | sortie tamponnée 64 KiB, délai ≤ 600 000 ms |
| c | bwrap verify-pr (revue de PR non fiables) | `scripts/verify-pr-bwrap-host.mjs` (3 593 lignes) | **[V]** | `--unshare-all`, modèle joint par socket UNIX | prlimit `--fsize` 4 GiB, `--nproc` optionnel, délai 1 800 s, **seccomp** |
| d | microVM (Firecracker/jailer, vfkit, VM fournisseur) | `docs/design/2026-11-23-verify-pr-tiered-microvm.md` + scripts hôtes | **[D]** (conception + PoC), passerelle de dépendances **[V]** | aucune carte réseau, points d'accès vsock | ceux de la VM |
| e | Conteneur Docker/Podman | `packages/core/src/services/container-execution-environment.ts` | **[V]** | `--network none`, sauf travailleur séparé pour une installation de paquets | aucune limite mémoire, pids ni CPU trouvée |

Principe commun, écrit partout : **jamais de repli non confiné**.
- `docs/design/2026-09-16-runtime-shell-sandbox.md` : « A failed admission or launch never falls back to an
  unconfined command. » [D]
- Le code l'applique [V] : `admitShellSandbox` refuse, il ne dégrade pas.
- Microvm : « No tier falls back automatically to the host. » [D]

---

## 2. Niveau (a) : bwrap au niveau de l'outil (`packages/core/src/sandbox/`)

### 2.1 Arguments exacts [V]

Source : `packages/core/src/sandbox/bwrap-execution.ts`, fonction `executeBwrap`.

```
--ro-bind / /  --unshare-pid  --proc /proc  --dev /dev  --die-with-parent
--bind <scratch> <scratch>
[workspace-write]    --bind <workspace> <workspace>
[maskedPaths]        --tmpfs <chemin>
[réseau fermé]       --unshare-net
--chdir <cwd> -- <exécutable> <args…>
```

Points clés :
- **Toute la racine est montée en lecture seule.** Seuls le scratch et, si demandé, l'espace de travail sont en écriture.
- Il y a un espace de noms PID, mais aucun espace utilisateur explicite, aucun `--cap-drop` et aucun seccomp.
- `bwrap` est pris à `/usr/bin/bwrap` par défaut.
- L'auteur le dit lui-même : « This is write and command-network confinement, not secret confidentiality or complete
  host isolation » (`docs/design/2026-09-17-bwrap-execution-foundation.md`) [D].

### 2.2 Relais et reçu d'exécution [V]

`bwrap-relay.ts` est un petit processus Node placé entre le CLI et bwrap.
- **Lancement.** argv `[relay, pid, statusPath, payloadEnvPath, inputBridge, bwrap, …]`. Environnement minimal :
  `PATH=/usr/bin:/bin`, `LANG=C.UTF-8`, `TERM`, `PWD`.
- **Liveness du parent.** Il vérifie `process.ppid`, puis le surveille toutes les **100 ms**. Si le CLI meurt, le relais
  et bwrap (`--die-with-parent`) suivent.
- **Reçu.** Le fichier de statut est ouvert en `O_EXCL | O_NOFOLLOW`, mode `0600`. bwrap y écrit son état via
  `--json-status-fd 3`, et éventuellement `--info-fd 4`.
- **Environnement de la commande.** Il est lu dans `payload-env.json` (écrit en `0600`, drapeau `wx`), **puis le fichier
  est supprimé**. Il ne passe jamais par l'argv, où un `ps` le verrait. La doc avait noté ce risque de `--setenv` en argv
  avant le correctif [D].
- **Échecs.** Une erreur de spawn donne `payloadExitObserved:false`. Si stdin demande un pont absent, sortie **125**.

`sandbox-status.ts` lit au plus `MAX_STATUS_BYTES` = **16 KiB** et en tire trois états, avec ces messages au modèle :
- « Sandbox payload did not run: setup failed before execution (the sandbox runner or payload binary may be missing). »
- « **Sandbox execution status could not be confirmed. The command may have run; do not automatically retry it.** »
- « Sandbox execution was interrupted. »

C'est l'idée la plus forte du module. **« Non confirmé » n'est pas « échoué » :** on ne relance pas automatiquement une
commande qui a peut-être tourné.

`sandbox-execution.ts`, `finalize` [V] : le scratch et le répertoire de contrôle sont **conservés** sauf preuve qu'aucune
exécution n'a eu lieu, pour l'analyse. `waitForNamespaceStop` attend jusqu'à **2 000 ms** que l'espace de noms PID soit
vide.

### 2.3 Admission et sonde [V]

`packages/core/src/sandbox/sandbox-execution.ts`, `executeSandboxRelay` :
- **Linux seulement.**
- **Racines protégées**, jamais en écriture : installation, état, racines du runner, `/proc /dev /sys /etc /usr /bin
  /sbin /lib /lib64`, plus un contrôle des ancêtres de HOME.
- Le cwd doit être dans l'espace de travail.
- Les variables secrètes internes sont retirées (`packages/core/src/utils/sanitize-child-env.ts` : liste étroite,
  `QWEN_SERVER_TOKEN`…).
- Scratch par exécution : `mkdtemp` préfixe `qwen-sandbox-`. `TMPDIR`, `TMP` et `TEMP` pointent dessus.

`packages/core/src/sandbox/runtime-shell-policy.ts` :
- `admitShellSandbox` **refuse** l'environnement hérité et les appels venant du SDK, d'ACP, de MCP, de LSP ou
  d'extensions. Il refuse aussi les racines protégées qui se chevauchent.
- `probeShellSandbox` lance `/bin/bash -c true` sous le confinement, avec un délai de **10 000 ms**, **avant** d'admettre
  le shell.
- En mode `auto`, il essaie bwrap, puis Landlock. **Landlock est refusé quand le réseau doit être fermé**, car il ne sait
  pas couper le réseau.

`packages/core/src/sandbox/runtime-shell.ts` [V] :
- Sans politique de confinement, la commande passe par `ShellExecutionService.execute`, non confiné. C'est le mode par
  défaut du CLI.
- Avec une politique : `/bin/bash -c <commande>`, avec un environnement assaini (`QWEN_CODE=1`, `TERM`, variables de
  pager, identifiants de session).

### 2.4 Réglage [D]

D'après `docs/design/2026-09-16-bwrap-public-integration.md` :
- `tools.executionSandbox` n'est lu que dans les réglages Utilisateur ou Système, **jamais dans ceux de l'espace de
  travail**. Un dépôt hostile ne peut donc pas désactiver le confinement.
- « approval/YOLO cannot disable confinement ».

---

## 3. Niveau (b) : bwrap « racine privée » pour le shell hébergé géré [V]

`packages/core/src/sandbox/private-root-bwrap.ts`. C'est le jeu d'arguments le plus strict du dépôt :

```
--unshare-user --disable-userns --unshare-pid --as-pid-1 --unshare-net --unshare-ipc --unshare-uts
--cap-drop ALL --new-session --die-with-parent
--ro-bind <rootfs> /
--bind|--ro-bind <workspace> /workspace
--tmpfs /tmp --dev /dev
--clearenv --setenv PATH /usr/bin:/bin --setenv LANG C --setenv HOME /tmp --setenv PWD /workspace
--setenv TMPDIR|TMP|TEMP /tmp
--chdir /workspace
```

Préconditions vérifiées avant le lancement :
- Le travailleur ne tourne pas en root, et `bwrap` n'est ni setuid ni setgid.
- Le rootfs ne chevauche pas les racines de l'hôte. Les points de montage `workspace`, `tmp` et `dev` du rootfs sont
  vides.
- `maxBufferedOutputBytes` = **64 × 1024**. `verifyBwrapNamespaceStop` est activé.
- `--disable-userns` empêche la charge de recréer un espace utilisateur imbriqué. `--new-session` coupe l'injection
  TIOCSTI vers le terminal.

`packages/cli/src/serve/managed-private-root.ts` :
- La recette épingle `rootfsIdentity` et `bwrapIdentity` sous la forme `dev:ino`. Remplacer le binaire ou le rootfs par
  un autre fichier fait échouer l'admission.
- `admitsConfinedShell` n'accepte que `command`, `description` et `timeout` (1..600 000), avec `is_background=false`.
  Ni arrière-plan, ni PTY dans ce mode.
- Textes renvoyés :
  - `not_started` avec `managed_runtime_confinement_unavailable` ;
  - « Shell was cancelled. Partial changes may remain. » ;
  - « Shell exited with code N. »

Le shell de session direct est aussi **désactivé par défaut** (`docs/design/2026-06-12-session-shell-permission-policy.md`)
[D] :
- Il faut `--enable-session-shell`, un jeton ou un loopback de confiance, et un identifiant client lié.
- Erreurs : `session_shell_disabled`, `client_id_required`.

---

## 4. Niveau (c) : verify-pr, bwrap + seccomp + prlimit [V/D]

`scripts/verify-pr-bwrap-host.mjs`, 3 593 lignes. Il sert à faire relire une PR non fiable par l'agent.

```
--unshare-all --hostname verify-bwrap --die-with-parent --new-session
--tmpfs /                                  # racine vide, pas l'hôte
--ro-bind /usr /usr  [liens racine : /bin → usr/bin, …]
--dir /etc  --ro-bind-try /etc/ld.so.cache, /etc/alternatives, bundles CA un par un
--ro-bind-data <fd> <fichier /etc synthétisé>   # passwd, group, hosts, resolv… minimaux
--proc /proc --dev /dev --tmpfs /tmp --dir /home --tmpfs /home/verify
--bind <clone> /work
--seccomp <fd>
```

**Seccomp** (`buildNestedUsernsSeccompBpf`) [V], un BPF minimal :
- architecture inattendue → `EPERM` ;
- appel x32 → `EPERM` ;
- `clone3` → `ENOSYS`, ce qui force libc à revenir à `clone`, filtrable ;
- `unshare` ou `clone` avec `CLONE_NEWUSER` → `EPERM` ;
- tout le reste est autorisé.

Le but est d'empêcher la charge de se recréer des privilèges dans un espace utilisateur imbriqué. Ce n'est pas une liste
blanche complète. La liste de refus plus large du design Landlock (ptrace, mount, bpf, keyctl…) reste au stade « P2 »
de `docs/design/2026-09-09-linux-kernel-sandbox.md` [D].

**Ressources** [V] :
- `prlimit --fsize`, **4 GiB** par défaut. `--nproc` seulement sur option.
- `DEFAULT_TIMEOUT_SEC` = **1 800**.
- La doc l'assume : `resourceBudgetMode: "prlimit-only"` [D].

Aussi d'après la doc (`docs/design/2026-12-01-verify-pr-bwrap-backend.md`) [D] :
- Le modèle est joint par un **proxy sur socket UNIX avec jeton**, pas par le réseau.
- Un marqueur d'exécution prouve que la commande a démarré.
- Un scan de secrets tourne avant publication, et l'arbre propre est haché.

---

## 5. Niveau (d) : microVM, conception et PoC [D]

`docs/design/2026-11-23-verify-pr-tiered-microvm.md`.

**Deux axes**
- `prTrust`.
- `executionClass` : `hardware-isolated` ou `trusted-shared-kernel`.
- « No tier falls back automatically to the host. »

**Décisions**

| Décision | Contenu |
|---|---|
| D1 | Tout l'agent tourne dans une seule frontière. |
| D2 | Aucun répertoire partagé ; une copie de disque inscriptible par exécution. |
| D3 | **Aucune carte réseau.** Trois classes de points d'accès : entrée/sortie de l'exécution, courtier du modèle, passerelle de dépendances. |
| D4 | Un jeton par tour, considéré comme divulgable. |
| D5 | Collecteur tramé. |
| D6 | jailer. |
| D8 | Une PR par tour. |
| D9 | **Registre d'exécution écrit par l'hôte** : l'invité ne certifie jamais lui-même son résultat. |
| D10 | Publication en échec fermé. |

**Mesures de PoC annoncées**
- Bac à sable Aliyun : démarrage à froid **2 438 ms**, arrêt **276 ms**.
- Firecracker : `bootToInput` **294 ms**, contre **749 ms** pour Docker.
- Bombe fork : **3 810 processus** invités, table de processus de l'hôte passée de **386 à 388** seulement.
- Constat utile : le gabarit Aliyun intégré avait **l'egress public ouvert**. On ne fait donc pas confiance au réglage
  réseau par défaut d'un fournisseur.

Le fournisseur externe (`docs/design/2026-10-23-external-runtime-provider.md`) est en cours de travail [D] :
- Provision et observation en HTTP : corps de 64 KiB au plus, pas de redirection, codes réessayables 408, 429 et 5xx.
- **Volontairement aucun point de libération.**
- « TTL expiration is loss, not a graceful stopped-writer receipt ».

---

## 6. Niveau (e) : conteneur Docker/Podman [V]

`packages/core/src/services/container-execution-environment.ts` :

```
create --init --interactive --cap-drop ALL --security-opt no-new-privileges
-v <workspace>:<workspace>    bundle monté :ro    --tmpfs <home>:rw,mode=1777
.git masqué par un montage vide en lecture seule
--network none    (sauf autorisation)    --user <uid>:<gid>
```

**Installations de paquets.** `isPackageInstallation` :
1. refuse tout `\n`, `\r`, `$` ou backtick ;
2. analyse la commande avec `shell-quote` ;
3. n'accepte que `npm install|ci`, `pnpm install` ou `yarn install`, **seuls**.

Une telle commande tourne dans un **nouveau travailleur avec réseau**, jamais dans le conteneur de travail. Message :
« Network-enabled package installations must run in the foreground. »

Aucune option `--memory`, `--pids-limit` ni `--cpus` n'a été trouvée.

---

## 7. Modèle réseau

### 7.1 `packages/network-policy` (220 lignes) [V]

Elle sert aux récupérations côté hôte (`packages/core/src/utils/fetch.ts`, `utils/network-policy.ts`) et aux
extensions, **pas aux commandes shell**.

**Politiques**
- `public` : HTTPS obligatoire.
- `allow-private`.
- Dans les deux cas : pas d'identifiants dans l'URL.

**Plages refusées**

| Famille | Plages |
|---|---|
| IPv4 bloquées | 0/8, 100.64/10, 169.254/16, 192.0.0/24, 192.0.2/24, 192.88.99/24, 198.18/15, 198.51.100/24, 203.0.113/24, 224/4, 240/4 |
| IPv6 bloquées | 2001::/23, 2001:db8::/32, 2002::/16, 3fff::/20, fd00:ec2::254 ; toute adresse IPv6 doit être dans 2000::/3 |
| Privées (refusées en `public`) | 10/8, 127/8, 172.16/12, 192.168/16, ::1, fc00::/7 |

**Résolution**
- **Toutes** les adresses résolues doivent passer : une seule mauvaise suffit à refuser.
- La résolution est épinglée (`lookup` d'un `Agent` undici, et `curlResolve`). On se connecte à l'adresse vérifiée, pas
  à une nouvelle résolution.
- Redirections en `redirect:'manual'`, revérifiées à chaque saut.

**Bird est à parité.** `birds/harness/guard.py`, `check_url` : toutes les IP publiques, DNS épinglé, redirections
manuelles.

### 7.2 Le réseau des commandes

- **Niveaux (a), (b), (e)** : tout ou rien. C'est `--unshare-net`, ou `--network none`. Il n'y a **aucun proxy filtrant
  pour le shell** dans ces niveaux.
- **Ancien design « tout le CLI dans le bac »** (`2026-09-09-linux-kernel-sandbox.md`, D5) [D] : modes `open`, `closed`
  et `proxied`.
  - Le mode fermé laissait un **canal latéral DNS** par la socket de systemd-resolved.
  - D6 : pas d'espace PID pour ce mode.
  - Ce design est dépassé par le niveau (a).

### 7.3 Les registres de paquets : deux modèles

1. **Travailleur séparé** (niveau e) [V]. Le réseau est ouvert, mais seulement pour une commande d'installation
   reconnue et seule, au premier plan, hors du conteneur de travail.
2. **Passerelle de dépendances en miroir lecture seule** [V], `scripts/verify-pr-vm-dep-gateway.mjs`, 1 248 lignes.
   - **Méthodes** : GET et HEAD seulement. **CONNECT est refusé** : pas de tunnel, donc pas de flux montant arbitraire.
   - **Jeton** : un par tour, comparé par `timingSafeEqual`. Révocation par `tokenFile`.
   - **Chemin** : `/t/<jeton>/<route>/<chemin>`. Le client parle en HTTP simple à la passerelle, qui seule fait le TLS
     sortant.
   - **Destination** : HTTPS port 443 uniquement. IP littérales refusées. Toutes les IP résolues doivent être publiques.
     Connexion à l'IP épinglée avec `servername` TLS. `maxRedirects` **5**, chaque saut revalidé.
   - **Limites** : **16** connexions, **500** requêtes, **128 MiB** par réponse, **512 MiB** au total, **60 s** par
     requête, **30 s** d'inactivité.
   - **Routes** : npm `registry.npmjs.org`, npmmirror, Maven `repo1.maven.org`, CDN Playwright.
   - **En-têtes montants** : liste blanche (`accept`, `accept-encoding`, `if-none-match`, `if-modified-since`, `range`,
     `user-agent`). **En-têtes descendants** : `set-cookie` et en-têtes hop-by-hop retirés.

### 7.4 Bird face à ce modèle

La passerelle de l'Atelier (`docs/ATELIER.md`, `docs/RUNNER.md`) est un **CONNECT sur liste blanche** :
- hôtes autorisés : pypi.org, files.pythonhosted.org, registry.npmjs.org, port 443 ;
- plafond montant : 256 KB par tunnel, 1 MB par session ;
- plafond descendant : 300 MB ;
- 120 tunnels par minute ;
- règle nft `oifname eth0 meta skuid != 0 drop`.

C'est déjà fermé et chiffré. Mais un tunnel CONNECT reste un tuyau TLS opaque : 1 MB montant par session vers un hôte
autorisé reste un canal possible. Le miroir GET/HEAD de Qwen ferme ce canal par construction (§ 18, point 6).

---

## 8. Groupes de processus et sémantique d'arrêt

### 8.1 Harnais [V]

**Lancement** (`packages/harness/core/src/utils/Shell.ts`)
- `detached: true` pour bash : chaque commande a son propre groupe.
- stdio `['pipe', fd, fd]` en mode fichier : stdout et stderr vont **directement dans un fichier**, sans passer par Node.
- `ShellCommand.ts` **ferme stdin immédiatement**.

**Arrêt** (`packages/harness/core/src/utils/process-utils.ts`)
1. Photographier les descendants : `ps -A -o pid= -o ppid=`, délai **500 ms**. Cela rattrape ceux qui ont changé de
   groupe (`setsid`).
2. Envoyer **SIGTERM** au leader, puis au groupe (`-pid`), puis à chaque descendant photographié.
3. Interroger toutes les **100 ms**, jusqu'à `SIGKILL_TIMEOUT_MS` = **1 500 ms**.
4. Passer à **SIGKILL** sur le même ensemble.
5. `onlyLinuxZombiesRemain` tolère les zombies restants, avec un contrôle `hidepid`.
6. Sinon, l'erreur est « Could not confirm process tree exit after SIGKILL ».

Sous Windows : `taskkill /f /t`, délai 2 s.

**Comportements de `ShellCommand.ts`**
- Il **ne re-signale jamais un leader déjà sorti** : son PID a pu être réutilisé.
- États : `running`, `backgrounded`, `completed`, `killed`.
- L'arrêt d'une tâche de fond est réessayé.
- Si l'arrêt échoue, `shellExecutionService.ts` renvoie « Process tree termination failed; the command result could not
  be confirmed. »

**Garde des processus détachés** (`packages/harness/core/src/services/detachedProcessGuard.ts`)
- Un processus garde séparé tient la liste des groupes enregistrés. Chaque groupe est identifié par pid **et** heure de
  démarrage (`ps -axo pid=,pgid=,lstart=` chaque seconde), contre la réutilisation de PID.
- Quand **son stdin se ferme**, c'est-à-dire quand l'hôte est mort, il envoie **SIGKILL** à chaque groupe enregistré.
- Les tâches de fond ne survivent donc pas à un plantage du CLI.

### 8.2 CLI historique [V]

`packages/core/src/services/shellExecutionService.ts` :
- `SIGKILL_TIMEOUT` **200 ms** ;
- drain après sortie **1 000 ms** ;
- tampon **64 MiB** par défaut (plafond 256 MiB).

Le design de fondation bwrap reprend le drain de 1 s [D].

### 8.3 Bird aujourd'hui

`deploy/runner/runner.py`, lu sans modification :
- `start_new_session=True` et `stdin=DEVNULL`.
- **`os.killpg(p.pid, signal.SIGKILL)` directement**, au délai dépassé et dans le `finally`, avec le commentaire
  « whatever the command left running in the background ».
- **Aucun SIGTERM préalable**, donc aucune chance pour un `pytest`, un serveur ou un `npm` de vider ses tampons ou de
  libérer un verrou.
- Pas de photo des descendants. C'est compensé par l'espace PID (`unshare --pid --fork`) : tuer le PID 1 de l'espace
  tue tout.

---

## 9. Délais (timeouts)

**Harnais** (`packages/harness/core/src/tools/definitions/dynamic-declaration-helpers.ts`) [V]

| Cas | Défaut | Maximum |
|---|---|---|
| Premier plan | 120 000 ms | 600 000 ms |
| Arrière-plan | 600 000 ms | 7 200 000 ms |

- Un `sleep` en tête d'au moins **25 s** est mis en arrière-plan d'office.
- Au délai dépassé, `ShellCommand.ts` **met en arrière-plan** si c'est permis, sinon tue. `sleep` n'est jamais mis en
  arrière-plan au délai.
- Une commande passée en arrière-plan en cours de route reçoit le délai d'arrière-plan par défaut à partir de ce moment.
  Texte au modèle : « A command moved to the background after starting in the foreground gets the default limit from
  that point. Bash attempts to stop the command at the limit and reports the outcome in a task notification. »

**CLI historique** (`packages/core/src/tools/shell.ts`) [V]
- `FOREGROUND_TIMEOUT_WARNING_LEAD_MS` = **15 000** : prévient l'interface 15 s avant le délai.
- Une sortie de secours « sommeil intentionnel » existe.
- Il donne au modèle la note `kill -- -PGID` pour tuer un groupe.

**Délai = erreur** (`docs/design/shell-timeout-error-semantics.md`) [D, appliqué en V dans `shell-result.ts`]
- Un délai dépassé renvoie `EXECUTION_TIMEOUT` comme **erreur**, avec la **sortie partielle** pour le modèle.
- La première cause gagne : délai, annulation et plafond disque ne se masquent pas.
- Texte : « Command timed out after Ns and was terminated. »

**Bird** : délai par commande de l'Atelier, avec `timed_out` dans la réponse du runner (`birds/workshop/railway.py`).

---

## 10. Battements de cœur et progression

- **CLI historique** [V] : `DEFAULT_SHELL_HEARTBEAT_INTERVAL_MS` = **10 000**.
  - Si la commande ne produit rien, il émet un événement `shell_progress` :
    `{elapsedMs, lastOutputAgeMs, totalLines, totalBytes, timeoutMs}`.
  - **Pour l'interface et les clients headless seulement, jamais pour le modèle.**
- **Harnais** [V] :
  - `SHELL_PROGRESS_THRESHOLD_MS` = **2 000** : la progression ne s'affiche qu'après 2 s.
  - `TaskOutput.ts` interroge le fichier de sortie toutes les **1 000 ms** et lit une queue de **4 096 octets** pour
    l'aperçu.
- **Maintien de session** (`docs/design/2026-08-13-active-work-background-shell.md`) [D] : une réservation agrégée
  « shell » garde la session vivante tant qu'un shell tourne.

Bird a la même séparation : battement Railway côté machine, progression à la console, rien au modèle
(`qwencode-atelier-PLAN.md`).

---

## 11. Flux de sortie et troncature sur disque [V]

**Deux modes** (`packages/harness/core/src/utils/task/TaskOutput.ts`)
- Mode fichier : le fd du fichier est donné directement au processus.
- Mode tuyau : mémoire jusqu'à **8 MB**, puis débordement sur disque.

**Écriture sur disque** (`packages/harness/core/src/utils/task/diskOutput.ts`)
- Chemin : `<tmp>/<slug>-<uid>/<projet>/<session>/tasks/<taskId>.output`.
- Ouverture en `O_NOFOLLOW` ; création en `O_EXCL`.
- Une seule file de vidage.
- `MAX_TASK_OUTPUT_BYTES` = **5 GiB**. Au-delà : « [output truncated: exceeded 5GB disk cap] ».
- En lecture de queue, la partie sautée est signalée : « [NKB of earlier output omitted] ».

**Surveillance de taille** (`ShellCommand.ts`)
- Vérification toutes les **5 000 ms**. Au-delà de 5 GB, le groupe est tué.
- Message : « Command killed: output file exceeded 5GB. »

**Budget envoyé au modèle** (`packages/harness/core/src/utils/shellOutputPolicy.ts`)

| Constante | Valeur |
|---|---|
| Sortie en ligne | **30 000 octets** |
| Aperçu | **2 000 caractères**, tête **et** queue |
| Sortie persistée | jusqu'à **64 MiB** |
| Aperçu de progression | 4 096 octets |

**Persistance** (`packages/harness/core/src/tools/shell-result.ts`)
- Au-delà du budget, la sortie va dans `<projectTemp>/tool-outputs/session-<id>/` (répertoire `0700`, fichier `0600`).
- Publication par **lien physique**, sinon copie atomique du préfixe.
- Texte :

  ```
  Output too large (X). Full output saved to:
  <chemin>

  Preview (head and tail, up to 2000 characters):
  …
  ```

- Sortie vide : « (Command produced no output) ».

**Budget unique** (`docs/design/shell-output-budget-single-entry.md`) [D]
- Un seul budget par corps de résultat : 30 000 côté producteur.
- La porte générique (25 000 + 3 000) ne retronque pas derrière.
- But : jamais deux troncatures successives qui se contredisent.

**Bird.** `MAX_OUT` = **64 000 caractères** par flux, moitié tête et moitié queue (`deploy/runner/runner.py`, l. 407).
Il n'y a pas de fichier complet que le modèle puisse relire ensuite : ce qui est coupé est perdu pour lui.

---

## 12. Registre des tâches de fond et notifications [V]

### 12.1 Harnais

**Achèvement** (`packages/harness/core/src/services/executionLifecycleService.ts`)
- Comportements possibles : `inject`, `notify` ou `silent`. Un shell de fond utilise toujours `notify`.
- Priorité : **`later`** pour la fin d'une commande bash, ce qui n'interrompt pas un tour en cours ; **`next`** sinon.
- **Un arrêt explicite par l'utilisateur ne produit pas de notification.**
- Résumés exacts :
  - « Background command "X" timed out after N ms. The command was stopped. »
  - « … Process tree termination could not be confirmed. »
  - « Could not confirm termination of background command … »
  - « … was stopped: output file exceeded 5GB »
  - « … timed out after N ms. The stop attempt failed. The task may still be running and is available to TaskStop. »

**Notification** (`packages/harness/core/src/services/taskNotification.ts`)

```xml
<task-notification>
  <task-id>…</task-id><tool-use-id>…</tool-use-id><output-file>…</output-file>
  <status>completed|failed|killed|stopped</status><summary>…</summary>
</task-notification>
```

- `buildCompletionSummary` produit : « Background command "d" completed (exit code N) », « … failed with exit code N »
  ou « … was stopped ».
- La sortie n'est **pas** dans la notification. Le modèle reçoit le **chemin** du fichier et le relit avec `Read` s'il
  en a besoin.

**Détection de blocage** (`packages/harness/core/src/services/stallDetection.ts`)
- Vérifie toutes les **5 000 ms**. Seuil **45 000 ms** sans sortie. Lit une queue de **1 024 octets**.
- Motifs d'invite : `(y/n)`, `[y/n]`, `(yes/no)`, `Do you…?`, `Would you…?`, `Press any key/Enter`, `Continue?`,
  `Overwrite?`.
- Message : « The command is likely blocked on an interactive prompt. Kill this task and re-run with piped input (e.g.,
  `echo y | command`) or a non-interactive flag if one exists. »

### 12.2 CLI historique

`packages/core/src/services/backgroundShellRegistry.ts` :
- `MAX_RETAINED_TERMINAL_SHELLS` = **32**.
- Queue de notification : **8 192 octets**.
- Le XML contient `kind shell`, statut, résumé, commande, cwd, pid, code de sortie, résultat,
  `<output-tail truncated="…">` et le fichier de sortie.

Cette variante, avec la queue **dans** la notification, convient mieux à un petit contexte que la variante « chemin
seulement » du harnais : le modèle n'a pas besoin d'un tour de plus pour lire.

### 12.3 Bird

`/v1/bg` (runner v8) : `start`, `read`, `stop` et `list`.
- Queue de 1 MB gardée en mémoire.
- Rejoint les espaces de noms de la session.
- 3 tâches par session, 900 s chacune.

Le plan v11 prévoit une notification avec les 2 000 derniers caractères (`qwencode-atelier-PLAN.md`) : même famille que
§ 12.2.

---

## 13. Monitor [V]

`packages/harness/core/src/tools/monitor.ts` :
- **Paramètres** : `command`, `description`, `timeout_ms`, `persistent`.
- **Délais** : défaut **300 000 ms**, maximum **3 600 000 ms** (1 800 000 en distant).
- Les caractères de contrôle dans la commande sont refusés.
- **Description** : « Run a background shell command as a live event monitor. Each complete stdout line becomes a
  notification… »
- **Résultat** : « Monitor started (task X, timeout Nms). You will be notified on each event. Keep working — do not poll
  or sleep. Events may arrive while you are waiting for the user — an event is not their reply. »

`packages/harness/core/src/services/monitorEventPipeline.ts` :
- **Seau à jetons** : capacité **10**, un jeton toutes les **2 000 ms**.
- Arrêt du moniteur après **30 000 ms** de surcharge continue.
- Plafonds : **500 caractères** par ligne, **3 000** par lot. Fenêtre de regroupement **200 ms**. Ligne incomplète
  **1 MiB** au plus.

Bird n'a pas adopté Monitor : « chaque ligne devient un message : trop cher pour 32 k » (`qwencode-atelier-PLAN.md`).
Le seau à jetons est la réponse de Qwen à ce coût.

---

## 14. TaskStop [V/D]

`packages/harness/core/src/tools/task-stop.ts` :
- Description : « Stops a running background task by its ID… »
- Résultat JSON :
  `{message: "Successfully stopped task: <id> (<commande>)", task_id, task_type, command}`.
- Contrôle de propriétaire : `tasks/task-control.ts`, erreur `not_owner`.

La doc (`2026-08-13-active-work-background-shell.md`) précise que `task_stop` **ne promet pas** la confirmation de sortie
au niveau OS [D]. Le harnais, lui, remonte l'échec d'arrêt en clair (§ 8.1, § 12.1) [V].

---

## 15. Limites de ressources : où Qwen est faible, où Bird est fort

| Limite | (a) outil | (b) racine privée | (c) verify-pr | (e) conteneur | Harnais | **Bird runner v10** |
|---|---|---|---|---|---|---|
| Mémoire | — | — | — | — | — | **RLIMIT_DATA 1 GB, AS** |
| CPU | — | — | — | — | — | **60 s/processus, 900 s/session-heure** |
| Processus | — | — | `--nproc` optionnel | — | — | **NPROC 256** + espace PID |
| Fichier | — | — | **fsize 4 GiB** | — | — | **FSIZE 50 MB** |
| Disque | — | tmpfs | tmpfs | — | sortie 5 GB | **500 MB** |
| Descripteurs | — | — | — | — | — | **NOFILE 256** |
| Core | — | — | — | — | — | **CORE 0** |
| Délai | outil | ≤ 600 s | 1 800 s | outil | 120 s / 600 s / 7 200 s | par commande, bg 900 s |

Conclusion :
- **Bird est déjà nettement au-dessus de Qwen Code sur les quotas.**
- Qwen gagne sur trois autres plans :
  - la **forme** du confinement : racine minimale, seccomp, `--disable-userns`, `cap-drop` ;
  - la **sémantique des issues** : non confirmé, ne pas relancer ; arrêt en deux temps ;
  - le **canal des dépendances** : miroir GET/HEAD.

---

## 16. Ce que voit le modèle : textes exacts [V]

**Paramètres de `Bash`** (`dynamic-declaration-helpers.ts`)
- `risk` : « Set true if the full command, including its arguments and any nested shell commands, could cause data loss
  or significant system changes. In Auto mode, true requests additional review. Set false for routine commands.
  Permission rules apply to either value. »
- `description` : « Describe what the command does in plain words and active voice. The user may read this description
  without seeing the command. For simple commands, use about 5–10 words. … »
- `run_in_background` : « Set to true to run a non-PTY command detached and send a task notification when it ends. » +
  la consigne de délai (§ 9).
- `timeout` : « Time limit in milliseconds for non-PTY Bash (foreground default 120000, max 600000). A command started in
  the background uses a positive timeout (default 600000, max 7200000). »

**Consignes de la description**
- « Use `run_in_background` when you can continue without the result. Omit the trailing `&`. Bash notifies you when it
  ends. »
- « If waiting for a background task you started with `run_in_background`, you will be notified when it completes — do
  not poll. »

**Mise en arrière-plan** (`packages/harness/core/src/tools/shell.ts`, `formatBackgroundMessage`)
- Utilisateur : « Command was manually moved to background by the user (ID: X). Use /tasks to view. »
- Modèle : « Command running in background with ID: X. Output is being written to: P You will be notified when it
  completes. To check interim output, use Read on that file path. »
- Délai : « Command exceeded its timeout and was moved to background (ID: X). »
- Automatique : « Command was automatically moved to background … You will be notified when it completes. »

**Annulation et cwd**
- « Command was cancelled by user before it could start. »
- « … Below is the output before it was cancelled:\n… », ou « There was no output before it was cancelled. »
- « Shell cwd was recovered from A to B. »

**Codes de sortie** (`packages/harness/core/src/tools/shell-exit-status.ts`)
- Préfixe : « Exit code N » ou « Signal: N ».
- `EXPECTED_EXIT_ONE` interprète le code 1 sans lire la sortie :

| Commande | Texte ajouté |
|---|---|
| `grep`, `rg`, `egrep`, `fgrep`, `git grep` | « No matches found » |
| `find` | « Some directories were inaccessible » |
| `diff`, `git diff` | « Files differ » |
| `test`, `[` | « Condition is false » |

**Fichiers modifiés** (`packages/harness/core/src/tools/shell-file-state.ts`)
- Photographie (stat, 16 en parallèle) des seuls fichiers **déjà lus** par le modèle, avant et après la commande.
- Texte : « [N previously read file(s) changed during this command: a, b, c, d, e and M more. Read the relevant content
  before editing.] »

**Confinement** (`sandbox-status.ts`, `managed-private-root.ts`) : voir § 2.2 et § 3.

**Tâches de fond** : notifications § 12, Monitor § 13, TaskStop § 14, blocage sur invite § 12.1.

---

## 17. Bird aujourd'hui face à Qwen Code

| Sujet | Qwen Code | Bird (Atelier, runner v10) | Verdict |
|---|---|---|---|
| Frontière | bwrap (a/b/c), conteneur, microVM [D] | VM Railway (pool chaud, point de contrôle doré) + uid par session + espaces user/mount/pid/net (`lo` seul) | **Bird ≥** (VM, noyau séparé du serveur Bird) |
| Racine | (b) rootfs privé, (c) tmpfs + `/usr` ro + `/etc` synthétisé | système de la VM, tmpfs par exécution pour /tmp, /var/tmp, /dev/shm | Qwen (c) plus minimal |
| userns imbriqué | `--disable-userns` (b), seccomp `CLONE_NEWUSER` (c) | non bloqué | **à reprendre** |
| Capacités | `--cap-drop ALL` (b, e) | root mappé dans l'espace utilisateur | à reprendre |
| Quotas | presque rien | rlimits complets + disque + CPU de session | **Bird ≫** |
| Réseau commande | tout ou rien ; miroir GET/HEAD (verify-pr) | CONNECT sur liste blanche avec plafonds montants | Qwen plus étanche pour les paquets |
| Garde d'URL hôte | `network-policy` | `guard.check_url` | parité |
| Arrêt | SIGTERM → 1,5 s → SIGKILL, descendants, garde détachée | SIGKILL direct du groupe | **à reprendre** |
| Issue incertaine | « could not be confirmed… do not automatically retry » | pas d'état « non confirmé » | **à reprendre** |
| Sortie | fichier complet + aperçu tête/queue 2 000 | 64 000 tête/queue, reste perdu | **à reprendre** |
| Délai | erreur + sortie partielle, ou mise en arrière-plan | `timed_out` | à aligner |
| Code 1 | interprété (grep, diff…) | brut | **à reprendre** |
| Fichiers changés | indice sur fichiers déjà lus | non | à reprendre |
| Fond | registre, XML, priorité `later`, blocage sur invite | `/v1/bg`, 3/session, queue 1 MB | à compléter |
| Réception | registre d'exécution écrit par l'hôte [D] | réponse JSON du runner (dans la VM) | à reprendre |

---

## 18. Ce que Bird devrait reprendre (classé)

### Cadre

Rien ici ne modifie `deploy/runner/**` dans cette étude. Ce qui touche le runner est une **proposition pour un runner
v11** :
- livrée par un **nouveau point de contrôle** (checkpoint doré),
- activée par des **variables propres à l'Atelier** (`RUNNER_*`), au défaut inchangé,
- mesurée avant / après sur la suite du runner (174 tests) et sur le banc de l'Atelier.

### Attribution

Tout code porté porte en tête :

```
# Adapted from Qwen Code (Apache-2.0), <chemin source>@2252cd31
```

Bird n'a pas encore de fichier `NOTICE` : il faut le créer à la racine avec la mention Apache-2.0 de Qwen Code.

### Liste

1. **Issue « non confirmée » : ne pas relancer, et jamais de repli non confiné.**
   - Source : `packages/core/src/sandbox/sandbox-status.ts`, `bwrap-relay.ts`, `runtime-shell-policy.ts`.
   - Pourquoi : quand le runner ou Railway ne répond plus en cours de commande, Bird ne sait pas si `pip install` ou
     `git commit` a eu lieu. Une relance automatique peut doubler un effet.
   - Comment : un état `unconfirmed` distinct de `failed`, avec le texte « l'état de la commande n'a pas pu être
     confirmé ; elle a peut-être tourné : ne pas la relancer automatiquement » (FR/EN). Aucun repli d'exécution hors
     runner.
   - Mesure : injection de coupures (fin de VM, délai réseau) sur N commandes à effet. On compte les doubles effets
     avant et après, la cible est 0.

2. **Arrêt en deux temps de l'arbre de processus.**
   - Source : `packages/harness/core/src/utils/process-utils.ts`, `ShellCommand.ts`.
   - Pourquoi : aujourd'hui `killpg(SIGKILL)` est immédiat (`runner.py`). Des fichiers restent à moitié écrits, des
     verrous `.git/index.lock` restent orphelins, les rapports de tests sont perdus.
   - Comment (runner v11) : SIGTERM au groupe, attente de **1 500 ms** par pas de 100 ms, puis SIGKILL. L'espace PID
     garde le filet. Message « l'arrêt de l'arbre de processus n'a pas pu être confirmé » si quelque chose survit.
   - Mesure : nombre de `index.lock` orphelins et de rapports JUnit vides après délai dépassé, sur un banc de 50
     commandes longues.

3. **Sortie complète sur disque, aperçu tête et queue.**
   - Source : `packages/harness/core/src/tools/shell-result.ts`, `utils/task/diskOutput.ts`,
     `utils/shellOutputPolicy.ts`.
   - Pourquoi : à 64 000 caractères coupés, le milieu est perdu pour de bon. Avec un contexte de 32 k, même 64 000
     caractères coûtent trop cher en ligne.
   - Comment : fichier `0600` dans la session du runner (`O_NOFOLLOW`, `O_EXCL`). Aperçu « tête + queue » d'environ
     2 000 caractères. Texte « Sortie trop longue (X). Sortie complète enregistrée dans : <chemin> ». Le modèle relit
     une tranche avec l'outil de lecture existant.
   - Mesure : jetons par tour et taux de réussite des tâches de débogage du banc de l'Atelier. Comparer le budget
     actuel au bras A/B déjà prévu (1/5 tête, 4/5 queue).

4. **Délai = erreur explicite, avec la sortie partielle ; la première cause gagne.**
   - Source : `docs/design/shell-timeout-error-semantics.md`, `shell-result.ts`.
   - Pourquoi : le modèle doit distinguer « la commande a échoué » de « je l'ai arrêtée », et voir jusqu'où elle est
     allée.
   - Comment : « La commande a dépassé N s et a été arrêtée. Sortie avant l'arrêt : … ». Délai, annulation et plafond
     disque ne se masquent pas.
   - Mesure : relances identiques après délai (la cible est la baisse), sur les cas lents du banc.

5. **Interprétation du code 1 sans lire la sortie.**
   - Source : `packages/harness/core/src/tools/shell-exit-status.ts`.
   - Pourquoi : `grep` sans résultat ou `diff` avec différences sont lus comme des échecs par un petit modèle, qui
     « répare » alors ce qui n'est pas cassé.
   - Comment : une table de commandes fixe côté harnais, en indice seulement, sans heuristique sur le texte.
   - Mesure : tours gaspillés après un `grep` ou un `diff` à code 1 dans les traces de l'Atelier.

6. **Miroir de dépendances GET/HEAD à jeton, au lieu de CONNECT ; réseau seulement pour une installation seule.**
   - Sources : `scripts/verify-pr-vm-dep-gateway.mjs` ; `packages/core/src/services/container-execution-environment.ts`
     (`isPackageInstallation`).
   - Pourquoi : un tunnel CONNECT est un tuyau opaque, même plafonné à 1 MB montant par session. Un miroir HTTP
     simple, qui seul fait le TLS sortant, ferme l'exfiltration par construction.
   - Comment :
     - routes `/t/<jeton>/<pypi|npm>/…` ;
     - en-têtes en liste blanche, `set-cookie` retiré ;
     - IP épinglées, redirections revalidées (5 au plus) ;
     - limites : 16 connexions, 500 requêtes, 128 MiB par réponse, 512 MiB par tour ;
     - `pip` et `npm` configurés vers ce miroir (`PIP_INDEX_URL`, `npm_config_registry`).
   - Mesure : suite de tests d'egress (tentative d'envoi par tunnel, puis par miroir : 0 octet arbitraire sorti).
     Taux de réussite des installations du banc avant et après.

7. **Notifications de fond structurées, avec queue de sortie, et détection d'invite bloquante.**
   - Sources : `packages/core/src/services/backgroundShellRegistry.ts` (queue dans le XML, 8 192 octets) ;
     `packages/harness/core/src/services/taskNotification.ts` (statuts, priorité `later`) ;
     `services/stallDetection.ts` (45 s, motifs d'invite).
   - Pourquoi : le plan v11 prévoit déjà les 2 000 derniers caractères. Il manque les statuts normalisés (`completed`,
     `failed`, `killed`, `stopped`), la non-notification d'un arrêt voulu par l'utilisateur, et le message d'invite
     bloquante. stdin vaut DEVNULL en premier plan, mais un serveur de fond peut attendre une saisie dans un `script` ou
     un PTY.
   - Mesure : tâches de fond orphelines ou relancées à tort, sur le banc des tâches longues.

8. **Indice « fichiers déjà lus modifiés par la commande ».**
   - Source : `packages/harness/core/src/tools/shell-file-state.ts`.
   - Pourquoi : il évite qu'une édition parte d'un contenu périmé après un formateur ou un générateur. C'est un petit
     coût (stat seulement).
   - Comment : la synchronisation de Bird (`birds/envs/sync.py`, récolte) connaît déjà les fichiers changés. Il suffit
     de croiser avec les fichiers lus et d'ajouter la ligne « [N fichier(s) déjà lu(s) modifié(s) par cette commande :
     … Relire avant d'éditer.] ».
   - Mesure : échecs d'édition (ancre introuvable) après une commande, avant et après.

9. **Durcir la forme du confinement dans la VM.**
   - Sources : `scripts/verify-pr-bwrap-host.mjs` (`buildNestedUsernsSeccompBpf`, `--tmpfs /` + `/usr` en lecture seule +
     `/etc` synthétisé) ; `packages/core/src/sandbox/private-root-bwrap.ts` (`--disable-userns`, `--cap-drop ALL`,
     `--new-session`, `--clearenv`).
   - Pourquoi : les quotas de Bird sont bons, mais la commande peut encore créer un espace utilisateur imbriqué. Elle
     voit aussi tout le système de fichiers de la VM en lecture.
   - Comment (runner v11) : filtre seccomp à 5 règles, portable à l'identique en Python via un petit BPF ou `bwrap
     --seccomp`, plus `--disable-userns` et `--new-session`.
   - Mesure : tests d'évasion du runner (unshare imbriqué, TIOCSTI) et suite complète, avec un temps de démarrage par
     commande qui ne doit pas régresser de plus de 10 %.

10. **Registre d'exécution écrit par l'hôte, et non par l'invité.**
    - Source : `docs/design/2026-11-23-verify-pr-tiered-microvm.md` (D9) [D].
    - Pourquoi : aujourd'hui le code de sortie et la durée viennent du runner, dans la VM que la commande partage. Une
      charge root-mappée pourrait falsifier son propre compte rendu.
    - Comment : Bird date et consigne chaque appel côté serveur (début, fin, octets reçus, issue Railway), et ne
      présente comme fait que ce qui est cohérent avec ce registre.
    - Mesure : test d'un runner menteur (code 0 forgé) détecté par incohérence.

11. **Garde des processus détachés.**
    - Source : `packages/harness/core/src/services/detachedProcessGuard.ts`.
    - Pourquoi : si le processus runner redémarre, les tâches `/v1/bg` doivent mourir avec lui, identifiées par pid **et**
      heure de démarrage.
    - Comment (v11) : un petit garde lié au stdin du runner.
    - Mesure : redémarrage forcé du runner avec 3 tâches de fond ; la cible est 0 processus survivant.

12. **Sonde avant admission et franchise sur l'application réelle du confinement.**
    - Source : `packages/core/src/sandbox/runtime-shell-policy.ts` (`probeShellSandbox`, 10 000 ms) ;
      `resourceBudgetMode` (verify-pr) [D].
    - Pourquoi : une machine du pool dont `unshare` ou nft ne marche plus ne doit pas recevoir de commande. Le panneau
      Atelier peut dire « confinement : complet / partiel » à partir du `/healthz`, jamais d'une supposition.
    - Mesure : machines refusées par la sonde, sur une semaine de pool.

13. **Seau à jetons pour Monitor, seulement si Monitor est un jour adopté.**
    - Source : `packages/harness/core/src/services/monitorEventPipeline.ts` (10 jetons, 1 toutes les 2 s ; 500
      caractères par ligne ; 3 000 par lot ; arrêt après 30 s de surcharge).
    - Pourquoi : c'est la seule façon de rendre l'outil compatible avec un contexte de 32 k.
    - Mesure : jetons par session de surveillance sur le banc.

---

## 19. Ce que Bird ne devrait pas reprendre

- **Le repli Landlock du niveau (a)** : il ne ferme pas le réseau, et Qwen le refuse lui-même dans ce cas.
- **Le bwrap d'outil sans quotas** du niveau (a) : Bird est déjà au-dessus.
- **Le mode « tout le CLI dans le bac » avec réseau « fermé »** : canal latéral DNS par systemd-resolved [D].
- **Monitor ligne par ligne sans seau à jetons** : trop cher pour un petit contexte.
- **La confiance dans le réglage réseau par défaut d'un fournisseur** : le gabarit Aliyun avait l'egress ouvert [D].
  Bird garde sa règle nft et sa passerelle, et les vérifie à chaque point de contrôle.
- **Les chiffres de vérification de la doc** (36 cas, 2 769 tests, 22 + 31 contrôles Linux) [D] : à ne pas citer comme
  des faits mesurés ici.
