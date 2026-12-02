# Mode sécurisé de Bird : recommandation finale (2026-11-29)

Ce document s'appuie sur trois rapports passés en vérification adversariale (OpenClaw, agents locaux et MCP, bac à sable), sur `/tmp/claude-0/secaudit/PLAN.md` et sur la preuve `/tmp/claude-0/securemode/poc/`.

Légende :

- **[V]** : vérifié sur la source primaire, rouverte le 2026-11-29.
- **[NV]** : non revérifié, ou source secondaire seule.
- **[S]** : supposition ou proposition de conception, à tester.

Décision du propriétaire, qui sert de cadre :

- le mode sécurisé est le **seul** mode qui accède au PC ;
- ses conversations ne sortent **jamais** de ce mode ;
- une conversation qui a lu un fichier est **hors ligne par défaut**, et toute sortie demande un accord explicite.

---

## 1. Verdict sur OpenClaw : **éviter**, et ne reprendre que des idées

On n'intègre ni le cœur, ni les skills, ni ClawHub, ni les canaux, ni les plugins. On ne le prend pas non plus comme base de code.

### Pourquoi

1. **Le modèle de confiance est inverse du nôtre.** OpenClaw se décrit comme une « local-first agent infrastructure for trusted operators ».
   - Les plugins sont de confiance : « reading env/files or running host commands is expected ».
   - Les attaques par injection de prompt seule, sans contournement d'une frontière, sont hors périmètre.
   - Sources : SECURITY.md, lignes 5, 93, 156 et 177, https://github.com/openclaw/openclaw/blob/main/SECURITY.md [V].
   - Pour Bird, un fichier lu est hostile par principe. OpenClaw ne protège pas contre ce cas.
2. **Les défauts sont dangereux.**
   - `agents.defaults.sandbox.mode` vaut `off`, donc l'exécution se fait sur l'hôte (SECURITY.md, ligne 146 [V]).
   - La doc du sandbox dit elle-même « This is not a perfect security boundary » et prévoit la porte de sortie `tools.elevated` (https://docs.openclaw.ai/gateway/sandboxing, lignes 12 et 66 [V]).
   - Les approbations d'exec ne lient la commande au fichier que « best-effort » (exec-approvals.md, ligne 70 [V]).
3. **Les petits modèles sont déconseillés par OpenClaw lui-même.**
   - « Do not use older/weaker/smaller tiers for tool-enabled agents or untrusted inboxes ». Les petits modèles restent « markedly easier to steer », et des attaquants adaptatifs dépassent 80 % de réussite contre l'état de l'art (https://docs.openclaw.ai, prompt-injection.md, lignes 16 et 48 [V]).
   - Bird est un modèle de 4B : c'est exactement le cas déconseillé.
   - La configuration automatique ignore aussi les modèles dont le contexte est inférieur à 16 384 tokens (local-models.md, ligne 336 [V]).
4. **Le bilan de vulnérabilités est lourd.**
   - NVD, recherche par mot-clé : 685 CVE publiées du 2026-02-01 au 2026-10-14, toutes nommant OpenClaw, dont 31 critiques et 287 hautes [V]. Ce comptage n'est pas dédoublonné.
   - **CVE-2026-25253** (2026-02-01, CVSS 8.8) : `gatewayUrl` est lu dans la query, puis une WebSocket est ouverte automatiquement et le jeton est envoyé (https://nvd.nist.gov/vuln/detail/CVE-2026-25253 [V]). Le qualificatif « RCE en un clic » vient de la presse, pas du NVD.
   - Snyk Labs (2026-02-26, mise à jour le 2026-10-22) décrit deux contournements du sandbox, dont une course `renameat2(RENAME_EXCHANGE)` qui réussit environ 25 % du temps (https://labs.snyk.io/resources/bypass-openclaw-security-sandbox/ [V]).
5. **La chaîne d'approvisionnement est compromise.**
   - Koi a trouvé 341 skills malveillants sur 2 857 dans ClawHub, dont 335 de la campagne ClawHavoc avec l'infostealer AMOS pour macOS (The Hacker News, 2026-02-02 [V presse]).
   - Le 2026-02-17, `cline@2.3.0` a été publié avec un jeton npm volé, et son postinstall installait `openclaw@latest` (https://cline.bot/blog/post-mortem-unauthorized-cline-cli-npm [V]).
   - La vérification de mise à jour quotidienne est active par défaut. Elle transmet la version, la plateforme et une localisation approximative, et le même réglage pilote les **mises à jour automatiques** (README, ligne 22 [V]).
6. **L'exposition réseau a déjà fait des dégâts.**
   - Selon The Register (2026-02-09), le bot écoutait par défaut sur toutes les interfaces. La doc actuelle annonce un bind sur la boucle locale [V].
   - SecurityScorecard a compté 40 214 instances exposées, sur 28 663 IP (Infosecurity Magazine, 2026-02-09 [V presse]).
7. **Licence** : MIT, « Copyright (c) 2026 OpenClaw Foundation » (https://raw.githubusercontent.com/openclaw/openclaw/main/LICENSE [V]). La licence ne bloque rien ; ce sont les raisons ci-dessus qui l'excluent.

### Ce qu'on reprend comme idées, réécrites dans Bird

- Retirer du contenu lu les jetons spéciaux du gabarit de chat (`<|im_start|>`, `<tool_call>`…), pour qu'ils ne puissent pas fabriquer un appel d'outil. Source : prompt-injection.md, lignes 56 à 64 [V].
- Une approbation est liée à la **cible exacte**, et on refuse quand la cible n'est pas identifiable. Source : exec-approvals.md [V].
- Des modes d'approbation explicites : deny, ask, allowlist. Jamais de mode « auto » ni « full » dans le mode sécurisé.
- Un autodiagnostic (`openclaw doctor`), qui deviendra `bird doctor --secure`.
- La leçon du bind : Bird refuse de démarrer hors de 127.0.0.1 sans configuration explicite.

Les forks « sûrs » (NanoClaw, MIT [V] ; IronClaw, MIT ou Apache-2.0 [V] ; ZeroClaw [NV]) et Hermes Agent (Nous Research, MIT [V], en Python) restent des **agents généralistes** dotés du réseau. Aucun ne donne la garantie « ne sort jamais ». Ce sont des lectures utiles, pas des moteurs pour ce mode.

---

## 2. Comparatif des options

| Option                                                            | Sécurité pour « ne sort jamais »                                                                                                                                                                                                                                  | Effort                                       | Plateformes                                     | Licence                                      |
| ----------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------- | ----------------------------------------------- | -------------------------------------------- |
| **OpenClaw** (cœur + sandbox)                                     | Faible. Sandbox coupé par défaut et « not a perfect boundary » ; 685 CVE ; injection hors périmètre                                                                                                                                                               | Moyen, mais une dette permanente             | Win, mac, Linux (Node 24.16+)                   | MIT [V]                                      |
| Forks : NanoClaw, IronClaw, Hermes Agent                          | Meilleure que le cœur, mais un agent réseau généraliste                                                                                                                                                                                                           | Moyen                                        | Variable                                        | MIT [V] ; MIT ou Apache-2.0 [V] ; MIT [V]    |
| Goose, Open Interpreter, Cline…                                   | Faible. Goose est autonome par défaut et ses approbations sont « best effort » (https://goose-docs.ai/docs/guides/managing-tools/goose-permissions [V])                                                                                                           | Moyen                                        | Multi                                           | Apache-2.0 [V/NV]                            |
| Serveur MCP Filesystem officiel                                   | Moyenne. CVE-2025-53109 (liens symboliques) et CVE-2025-53110 (préfixe), corrigées en 2025.7.1 [V] ; aucun confinement de l'OS                                                                                                                                    | Faible                                       | Multi (Node)                                    | MIT, puis Apache-2.0 [NV]                    |
| **sandbox-runtime (`srt`, Anthropic)**                            | Bonne sous Linux, où l'espace réseau est retiré. **Insuffisante sous Windows** (Alpha ; DNS, SMB, WSL et jetons non couverts) et **sous macOS** (DNS non filtré) (README [V])                                                                                     | Faible à moyen (Node, bwrap, socat, ripgrep) | Linux, mac, Win (Alpha)                         | Apache-2.0 [V]                               |
| **bubblewrap appelé depuis Python** (`--unshare-net`)             | Très bonne sous Linux et WSL2 : espace réseau vide, DNS compris                                                                                                                                                                                                   | Moyen                                        | Linux, WSL2                                     | LGPL-2.0+ [V : COPYING]                      |
| **Landlock + seccomp en Python** (courtier/lecteur, preuve faite) | Très bonne pour les fichiers et les syscalls, **à condition** de refuser socket et connect par seccomp. Landlock filtre le réseau par port, sans adresse, et l'UDP n'est filtré qu'à partir de l'ABI 10 (https://docs.kernel.org/userspace-api/landlock.html [V]) | Moyen (preuve dans `poc/`)                   | Linux ≥ 5.13, WSL2 6.6 et 6.18 (config-wsl [V]) | Fonctions du noyau (GPL) ; aucune dépendance |
| Bac à sable de Codex CLI (référence de code)                      | Bonne. Sous Linux : bwrap, no_new_privs, seccomp réseau, Landlock en repli. Sous macOS : Seatbelt                                                                                                                                                                 | Lecture seulement                            | Linux, mac                                      | Apache-2.0 [V]                               |
| nsjail, gVisor                                                    | Très bonne (gVisor isole le noyau) ; gVisor coûte cher en E/S [S]                                                                                                                                                                                                 | Élevé                                        | Linux                                           | Apache-2.0 [V]                               |
| **WASI / wasmtime** pour les analyseurs                           | Excellente par construction : ni réseau, ni fichier hors des descripteurs donnés ; identique sur les trois OS                                                                                                                                                     | Élevé (porter les analyseurs pdf et docx)    | Win, mac, Linux                                 | Apache-2.0 avec exception LLVM [S]           |
| macOS : Seatbelt, puis App Sandbox                                | Bonne si tout le réseau est refusé. `sandbox_init` est en voie de dépréciation pour les profils nommés (liste OpenSSH, 2026-08-14 [V de seconde main])                                                                                                            | Moyen                                        | macOS                                           | Fonction de l'OS                             |
| Windows : AppContainer / LPAC sans `internetClient`               | Probablement bonne [S] ; à prototyper avec des sondes DNS et SMB                                                                                                                                                                                                  | Élevé                                        | Windows                                         | Fonction de l'OS                             |
| **CaMeL** (motif d'architecture)                                  | C'est la seule défense « prouvable » contre l'injection : 77 % des tâches avec sécurité prouvable, contre 84 % sans défense (https://arxiv.org/abs/2503.18813 v2, 2025-06-24 [V])                                                                                 | Moyen à élevé                                | Indépendant de l'OS                             | Apache-2.0 (code de recherche) [NV]          |

**Choix :** Landlock + seccomp + openat2 en Python pur, complétés par bubblewrap quand il est disponible, sous Linux et WSL2. Seatbelt avec refus total sous macOS. Sous Windows, on passe par WSL2. Les analyseurs de fichiers vont en WASI dans une étape suivante. `srt` sert de référence et de banc de comparaison, **pas** de garantie.

---

## 3. Architecture recommandée

### 3.1 Principe

> Le mode sécurisé est une **île** : des processus distincts, un magasin distinct et un modèle distinct.
> Son « hors ligne » repose sur l'OS, pas sur le modèle, ni sur des regex, ni sur le harnais seul.

Les règles écrites restent un filet de secours, conformément à CLAUDE.md. Ce qui garantit, c'est l'absence de socket réseau.

### 3.2 Processus, du moins confiné au plus confiné

```
 Navigateur / fenêtre dédiée ──(HTTP 127.0.0.1 + secret d'appairage, Host vérifié)──► bird-secure-front
                                                                                         │ socket Unix
                                                                                         ▼
                                                     bird-secure (harnais : boucle modèle, outils, magasin)
                                                     [aucun réseau : seccomp refuse socket et connect ; Landlock]
                                                     │ socket Unix (--uds)          │ socketpair
                                                     ▼                              ▼
                                       vLLM dédié au mode sécurisé            courtier (petit, sans fil d'exécution)
                                       [espace réseau vide, GPU monté]        openat2 BENEATH|NO_SYMLINKS|
                                                                               NO_MAGICLINKS|NO_XDEV
                                                                                    │ passe un descripteur (SCM_RIGHTS)
                                                                                    ▼
                                                                         lecteur / analyseur
                                                                         [exec neuf, close_fds, aucun accès FS,
                                                                          aucun réseau, RLIMIT, plus tard WASI]
```

1. **`bird-secure-front`** est le seul processus qui écoute.
   - Il écoute sur 127.0.0.1 uniquement et refuse de démarrer sur une autre interface.
   - Il exige le secret d'appairage du lot 1 (C3) sur chaque requête, ce qui est indispensable aussi sous WSL2, car le transfert localhost expose le port à tous les processus Windows.
   - Il vérifie l'en-tête `Host` et l'`Origin`, contre le DNS rebinding.
   - Il ne fait que relayer vers `bird-secure` par socket Unix et n'a aucun accès aux fichiers.
2. **`bird-secure`** est le harnais du mode sécurisé, un processus séparé du Bird normal.
   - Le verrouillage est posé **avant** tout fil d'exécution (imports d'uvicorn, tokenizers et OpenMP), ou bien avec `LANDLOCK_RESTRICT_SELF_TSYNC` et `SECCOMP_FILTER_FLAG_TSYNC`. On le contrôle au démarrage dans `/proc/self/task`.
   - **seccomp en liste d'autorisation** :
     - `socket`, `connect`, `socketpair`, `bind` et `listen` sont refusés pour toutes les familles, une fois les sockets Unix ouvertes ;
     - `execve` et `execveat` sont refusés ;
     - sont refusés aussi : `keyctl`, `add_key`, `request_key`, `ptrace`, `process_vm_*`, `process_madvise`, `kcmp`, `open_by_handle_at`, `kill`/`tkill`/`tgkill`/`pidfd_send_signal` hors de ses propres fils, et `io_uring_*`.
   - Cela ferme aussi le **serveur d'interop WSL** (`$WSL_INTEROP`), qui sinon permettrait de lancer un `.exe` Windows doté du réseau sans `execve`.
   - **Landlock** : écriture limitée à `~/.bird/secure/` (0700), lecture limitée au code de Bird et au modèle. Il n'a **pas** d'accès direct aux dossiers de la personne.
   - Mesures contre les fuites mémoire : `PR_SET_DUMPABLE=0` et `RLIMIT_CORE=0`, contre les rapports de plantage (apport, WER, CrashReporter).
3. **vLLM dédié** au mode sécurisé.
   - Il est lancé dans un espace réseau vide (bwrap `--unshare-net`) avec `--uds` : host et port sont alors ignorés (https://docs.vllm.ai/en/latest/cli/ [V]).
   - Le GPU est monté par `/dev/nvidia*`, ou `/dev/dxg` sous WSL.
   - Variables : `VLLM_NO_USAGE_STATS=1` et `DO_NOT_TRACK=1` (https://docs.vllm.ai/en/latest/usage/usage_stats.html [V]), plus `HF_HUB_OFFLINE=1` [S].
   - Les journaux de requêtes restent coupés.
   - Il n'est **jamais partagé** avec le mode normal, à cause du canal auxiliaire par mesure de temps sur le cache de préfixes (CVE-2025-46570, https://osv.dev/vulnerability/CVE-2025-46570 [V]).
   - Repli s'il n'y a qu'une instance : `cache_salt` propre au mode, ou cache de préfixes désactivé.
   - Le coût en mémoire GPU d'une seconde instance est à mesurer [S]. Sinon, on bascule toute l'instance d'un mode à l'autre avec un redémarrage à froid.
   - Note : un 127.0.0.1 dans un espace réseau isolé n'est **pas** celui de l'hôte. Seul un socket Unix monté relie vLLM au harnais (README de srt [V]).
4. **Courtier.**
   - C'est le seul processus qui ouvre les fichiers de la personne, seulement dans les dossiers accordés.
   - Il ouvre par `openat2` avec `RESOLVE_BENEATH | NO_SYMLINKS | NO_MAGICLINKS | NO_XDEV`, d'abord en `O_PATH`, puis vérifie `S_ISREG`, puis rouvre en `O_RDONLY|O_NONBLOCK`.
   - Les dossiers sont listés par `getdents` sur un descripteur obtenu par openat2, ce qui couvre `find_files`.
   - Il ne renvoie **que des descripteurs**, jamais de chemins à rouvrir. Cela ferme la course entre vérification et réouverture (C4) et la classe de bugs de MCP Filesystem.
   - Pas de règle Landlock par chemin sur `/mnt/c` (9p ou drvfs) : on y travaille par descripteurs seulement.
5. **Lecteur / analyseur.**
   - Il est lancé par `posix_spawn` d'un `python -I` neuf, avec `close_fds=True`, **jamais par `fork()`** : un fork hériterait des sockets du parent.
   - Il appelle ensuite `close_range` sur tout sauf la paire de sockets, puis `setsid()`, sans TTY.
   - Landlock lui interdit tout accès aux fichiers ; seccomp lui interdit toute socket et tout exec ; `RLIMIT_NPROC`, `RLIMIT_AS` et une limite de temps CPU s'appliquent.
   - Il reçoit un descripteur, rend du texte borné en taille, puis meurt.

### 3.3 Isolation par OS

| OS                      | Mise en œuvre                                                                                                                                                                                                                                                                                                                                                                   | Statut                                                                                                                                                                                                                                                                                                    |
| ----------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Linux natif**         | Landlock (ABI détectée à l'exécution) + seccomp + openat2 ; bwrap `--unshare-net` pour vLLM et, quand c'est possible, pour le harnais                                                                                                                                                                                                                                           | Preuve faite (`poc/reader_poc.py`, Linux 6.18, ABI 7, exécuté en root) [V]. À rejouer sous un compte non root                                                                                                                                                                                             |
| **Windows**             | Tout le mode sécurisé tourne **dans WSL2**. L'interop est coupée (`[interop] enabled=false`, `appendWindowsPath=false` dans `/etc/wsl.conf` : https://learn.microsoft.com/windows/wsl/wsl-config [V]). Ni `/mnt/c`, ni `/run/WSL`, ni `/init` ne sont montés dans la cage, et `WSL_INTEROP` est vidée. Les dossiers Windows sont lus par le courtier, en descripteurs seulement | Landlock et seccomp sont présents dans les noyaux WSL 6.6 et 6.18 [V]. Il faut supporter l'**ABI 3** (6.6) : pas de filtre TCP, pas de périmètres, pas de TSYNC. **seccomp seul doit donc suffire** pour le réseau et les signaux. Ne **pas** utiliser srt-win (Alpha ; DNS, SMB et WSL non couverts [V]) |
| **macOS**               | Profil Seatbelt avec refus total du réseau (`(deny network*)`) et accès aux fichiers par le courtier. La cible durable est l'App Sandbox d'une application signée                                                                                                                                                                                                               | La fuite DNS sans proxy est à tester ; la dépréciation de `sandbox_init` est à suivre [V de seconde main]                                                                                                                                                                                                 |
| Windows natif, sans WSL | Mode sécurisé **indisponible**, avec une explication. Piste : AppContainer ou LPAC sans `internetClient` [S], à prototyper                                                                                                                                                                                                                                                      | Plus tard                                                                                                                                                                                                                                                                                                 |

**Échec fermé :** si une primitive manque (ABI trop ancienne, userns bloqué par AppArmor sous Ubuntu 24.04+, seccomp indisponible), le mode sécurisé **ne démarre pas**. On ne propose jamais de mode « dégradé ».

### 3.4 Ce qui reste dans le harnais (logique, pas garantie)

- **Contamination côté serveur** (lot 2 du PLAN). Une conversation qui a lu un fichier est marquée `tainted`, et ce marquage ne se lève jamais.
  - Il n'existe **aucun outil de sortie** dans le catalogue du mode sécurisé : ni web, ni egress, ni envoi.
  - « Sortir » un extrait est une action de la **personne**. Le chemin est : aperçu exact du texte, puis accord explicite, puis transfert direct de processus Bird à processus Bird vers une conversation normale. Pas de presse-papiers, dont l'historique et la synchronisation cloud de Windows feraient sortir le texte.
- **Le contenu lu est traité comme donnée.**
  - Il est encadré et débarrassé des jetons de gabarit.
  - Le modèle ne peut pas appeler un outil avec des arguments copiés d'un fichier sans validation de schéma.
  - Une étape suivante évalue un motif de type **CaMeL** : le modèle « planificateur » ne voit jamais le contenu brut ; un second passage, en quarantaine, l'analyse et rend des valeurs typées.
- **Les outils sont choisis par le modèle**, en sorties structurées validées par schéma (règle CLAUDE.md). Les regex ne servent que d'indices et de garde-fous.
- **Magasin séparé** `~/.bird/secure/` en 0700, chiffré au repos avec une clé dans le trousseau de l'OS [S]. Il est exclu des sauvegardes (Time Machine) et rien n'est indexé par la recherche système. Sans chiffrement, Windows le lit par `\\wsl.localhost` [NV].
- **Aucune télémétrie, aucune mise à jour automatique, aucun skill ni registre tiers** dans ce mode.

### 3.5 Ce que la personne voit

- Une entrée **« Mode sécurisé »** distincte, avec un repère visuel permanent (bandeau et icône de cadenas, en clair comme en sombre) et le message : « Les conversations de ce mode restent sur ce PC ».
- Le **choix des dossiers**, dossier par dossier, révocable, avec la liste visible des accès accordés.
- Sur chaque réponse qui a lu un fichier, une **fiche source** : nom, chemin relatif, extrait cité. Rien n'est inventé.
- Un bouton **« Copier vers une conversation normale »** : aperçu exact, accord explicite, puis journal local de cette sortie.
- Un **panneau « État de la protection »** qui affiche les résultats de `bird doctor --secure` au démarrage, chacun réussi ou échoué :
  - TCP vers une adresse non locale ;
  - socket UDP ;
  - DNS ;
  - connexion à `$WSL_INTEROP` ;
  - `powershell.exe` depuis WSL ;
  - SMB vers `\\127.0.0.1` ;
  - D-Bus ;
  - descripteurs ouverts (`/proc/self/fd`) ;
  - fils confinés ;
  - bind et `Host` ;
  - sonde de temps sur le cache de préfixes.
- **Fenêtre dédiée** (pywebview ou WebView d'une application signée) plutôt que le navigateur habituel.
  - CSP : `default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; form-action 'none'; frame-ancestors 'none'`, plus `Referrer-Policy: no-referrer`.
  - Aucune URL rendue en lien, aucune ressource distante.
  - `WDA_EXCLUDEFROMCAPTURE` sous Windows [S].
  - Tant que la page s'ouvre dans le navigateur, on **prévient** que les extensions, le correcteur orthographique « amélioré », la traduction et la synchronisation du navigateur voient la page.

### 3.6 Couches de livraison

| Étape                                                   | Contenu                                                                                                                                                                                                                                                                                          | Condition de sortie                                                                                              |
| ------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------- |
| **0. Banc**                                             | Lot 0 du PLAN, plus les sondes de sortie du § 3.5 en tests automatisés (pytest) sur Linux, WSL2 et macOS                                                                                                                                                                                         | Tous les tests sont rouges avant les correctifs, verts après                                                     |
| **1. Lecture seule (maintenant)**                       | Lots 1 à 4 du PLAN : appairage, contamination, couche fichiers, secrets. Puis courtier et lecteur, harnais sous seccomp et Landlock, vLLM dédié en `--uds`, magasin séparé, interface et fiches sources                                                                                          | Sondes vertes ; banc des déclenchements sans régression ; captures en clair et en sombre, à 360 px et sur bureau |
| **2. Fenêtre dédiée + chiffrement au repos**            | WebView sans réseau, clé dans le trousseau de l'OS, exclusion de capture                                                                                                                                                                                                                         | Le test manuel extension / correcteur n'a plus de prise                                                          |
| **3. Analyseurs en WASI**                               | pdf, docx et xlsx portés en Wasm (wasmtime), même cage sur les trois OS                                                                                                                                                                                                                          | Parité des résultats ; plus aucun analyseur natif dans le lecteur                                                |
| **4. Écriture et rangement (plus tard)**                | Le modèle **propose** un plan ; la personne voit un **diff** chemin par chemin ; le courtier exécute avec `renameat2(RENAME_NOREPLACE)` et `openat2`, dans les dossiers accordés en écriture seulement ; la corbeille ou une annulation est disponible ; rien n'est supprimé de façon définitive | Chaque chemin est affiché ; l'annulation est testée ; un fichier piégé ne peut pas faire valider un plan         |
| **5. Exécution (beaucoup plus tard, peut-être jamais)** | Uniquement dans bwrap ou nsjail avec un espace réseau vide, ou en WASI, sur une copie de travail ; jamais sur l'hôte ; aucun mode « auto »                                                                                                                                                       | Revue de sécurité dédiée avant d'ouvrir l'étape                                                                  |

---

**Recherche avant de rédiger** (`birds/harness/grounding.py`) : sans `lookup_entity` autorisé, aucune fiche n'est
cherchée (aucun appel) et la fiche a le statut `unavailable`. Le harnais du mode sécurisé passera
`unavailable="secure"` : le fichier portera alors l'encadré « Rédigé sans recherche (mode sécurisé : hors ligne) —
noms et dates à vérifier » (`grounding.notice(..., secure=True)`, testé ; le branchement reste à faire avec ce mode).

## 4. MCP : ce qu'on reprend et ce qu'on laisse

**On reprend :**

- les **schémas d'outils** (JSON Schema), proches de notre catalogue, avec validation stricte des arguments et des résultats ;
- la séparation hôte / client / serveur comme **vocabulaire** ;
- l'idée de passer les dossiers **par configuration du serveur ou par paramètre**, comme la spec le recommande maintenant (https://modelcontextprotocol.io/specification/draft/client/roots [V]) ;
- la forme des résultats d'outil (contenu typé, erreurs), pour rester compatibles si l'on expose un jour nos outils en dehors.

**On laisse :**

- **les serveurs MCP tiers dans le mode sécurisé, sans exception.** Un serveur stdio hérite de l'environnement et des droits du processus, et rien ne garantit qu'il ne sort pas.
  - Exemples : CVE-2025-53109 et CVE-2025-53110 pour Filesystem [V] ; CVE-2025-49596 (MCP Inspector, CVSS 9.4) [V] ; CVE-2025-6514 (mcp-remote) [NV].
  - Sur Windows, les serveurs MCP confinés gardent l'accès à Internet (doc Microsoft, 2025-12-04 [V]).
- **les Roots comme mécanisme de sécurité** : ils sont dépréciés depuis la version 2026-07-28 et la spec dit « does not enforce » [V].
- **le transport HTTP/SSE** dans ce mode. On garde des appels de fonction internes et des sockets Unix.
- **les registres ou marketplaces** d'outils : ClawHub et les extensions Claude Desktop montrent le risque (Koi PromptJacking, CVSS 8.9 ; LayerX, CVSS 10, non corrigé à l'époque [V]).

**Conclusion :** compatibles par le format, isolés par la conception. Le mode sécurisé ne parle à **aucun** serveur MCP. Le mode normal pourra en parler plus tard, sous la porte d'egress.

---

## 5. Risques résiduels

Même avec tout ce qui précède, ces risques restent :

1. **Une faille du noyau** (Landlock, seccomp, espaces de noms, ou le GPU via `/dev/nvidia*` / `/dev/dxg`) peut casser la cage. Exemple réel : SharedRoot ou CVE-2026-46331 dans Cowork, avec Anthropic qui a classé le rapport « Informative » (CSA, 2026-07-24 [V]).
   - Parade : noyau à jour, vérifié par `bird doctor`.
2. **L'interface.** Tant que la page passe par le navigateur habituel, extensions, synchronisation, correcteur, traduction, rapports de plantage et captures (Recall) peuvent lire ou envoyer le texte. Le CSP n'empêche pas la navigation (`location=`).
   - La fenêtre dédiée réduit le risque sans l'annuler : l'OS reste capable de capturer l'écran.
3. **Les autres programmes du même compte.** Un logiciel déjà malveillant sur le PC, ou n'importe quel processus Windows qui lit `\\wsl.localhost`, peut lire le magasin s'il n'est pas chiffré. Le mode sécurisé protège contre Bird et les fichiers piégés, **pas** contre un PC déjà compromis.
4. **L'injection reste possible à l'intérieur de l'île.** Un fichier piégé ne peut pas sortir, mais il peut pousser le modèle de 4B à lire d'autres fichiers accordés, à mal résumer, ou plus tard à proposer un rangement nuisible.
   - OpenClaw cite plus de 80 % de réussite pour des attaques adaptatives [V].
   - Parades : diff obligatoire, accord par chemin, motif CaMeL à évaluer, cas d'évaluation dédiés.
5. **La personne elle-même** peut recopier ou capturer une réponse. C'est son droit ; on l'informe.
6. **Les canaux auxiliaires** : mesure de temps sur le GPU partagé, et cache de préfixes si vLLM n'est pas dédié. Une instance dédiée ou un redémarrage à froid entre les modes les réduisent ; ils ne disparaissent pas au niveau matériel [S].
7. **L'hétérogénéité des PC.**
   - WSL en noyau 6.6 (ABI 3) : il faut tout porter par seccomp.
   - Ubuntu 24.04+ bloque les userns non privilégiés.
   - Sous macOS, l'avenir de Seatbelt est incertain.
   - Windows natif n'est pas couvert.
   - Conséquence : certains PC n'auront pas le mode sécurisé. On le dit clairement, sans le simuler.
8. **La chaîne d'approvisionnement de Bird.** Paquets Python, vLLM, analyseurs et poids du modèle : il faut un verrouillage par hash, sans mise à jour automatique dans ce mode, et le lot 8 du PLAN.
9. **Limites de cette étude.**
   - Plusieurs sources n'ont pas pu être relues : Censys (403), VentureBeat (429), l'avis GHSA de CVE-2026-25253 (403), PromptArmor, Mindgard.
   - Les licences de Minijail, landrun, wasmtime et de l'App Sandbox restent à confirmer sur les dépôts.
   - La preuve n'a été exécutée qu'en root, sous Linux 6.18.

**Formulation honnête pour la communication :** « Dans le mode sécurisé, le système d'exploitation empêche Bird d'envoyer quoi que ce soit hors de votre PC : vos fichiers et vos conversations restent chez vous. » C'est vrai pour les processus de Bird une fois l'étape 1 livrée et le doctor au vert. On ne promet rien au-delà, ni pour le navigateur, ni pour un PC déjà compromis.

---

## Sources principales (consultées ou relues le 2026-11-29)

- OpenClaw : https://github.com/openclaw/openclaw (README, LICENSE, SECURITY.md), https://docs.openclaw.ai/gateway/sandboxing ; copies locales : `/tmp/claude-0/securemode/oc_*.md`
- NVD : https://nvd.nist.gov/vuln/detail/CVE-2026-25253 ; export de 685 entrées : `/tmp/claude-0/securemode/nvd_openclaw.json`
- Snyk Labs : https://labs.snyk.io/resources/bypass-openclaw-security-sandbox/ (2026-02-26, mise à jour le 2026-10-22)
- Presse : The Hacker News (2026-02-02), The Register (2026-02-09 et 2026-02-16), Infosecurity Magazine (2026-02-09), Unit 42 (2026-06-23), NeuralTrust (2026-10-27) ; copies dans `/tmp/claude-0/securemode/verify/`
- Cline, post-mortem : https://cline.bot/blog/post-mortem-unauthorized-cline-cli-npm
- sandbox-runtime : https://github.com/anthropic-experimental/sandbox-runtime (copie locale du README : `/tmp/claude-0/securemode/srt_readme.md`)
- Landlock : https://docs.kernel.org/userspace-api/landlock.html
- Noyau WSL : https://github.com/microsoft/WSL2-Linux-Kernel (config-wsl 6.6.y et 6.18.y) ; https://learn.microsoft.com/windows/wsl/wsl-config
- vLLM : https://docs.vllm.ai/en/latest/cli/ (`--uds`), https://docs.vllm.ai/en/latest/usage/usage_stats.html, https://docs.vllm.ai/en/latest/design/prefix_caching.html, https://osv.dev/vulnerability/CVE-2025-46570
- MCP : https://modelcontextprotocol.io/specification/draft/client/roots ; https://www.tenable.com/cve/CVE-2025-49596 ; https://www.wiz.io/vulnerability-database/cve/cve-2025-53109
- Goose : https://goose-docs.ai/docs/guides/managing-tools/goose-permissions
- Claude Desktop : https://www.koi.ai/blog/promptjacking-the-critical-rce-in-claude-desktop-that-turn-questions-into-exploits ; https://www.akamai.com/blog/security-research/2026/feb/claude-desktop-extensions-rce
- Codex sandbox : https://developers.openai.com/codex/concepts/sandboxing
- CaMeL : https://arxiv.org/abs/2503.18813 (v2, 2025-06-24)
- Seatbelt : https://lists.mindrot.org/pipermail/openssh-unix-dev/2026-August/042691.html
- 9p et Landlock : https://kernsec.org/pipermail/linux-security-module-archive/2026-July/058546.html
- Preuve Bird : `/tmp/claude-0/securemode/poc/reader_poc.py` et `reader_poc.out` ; plan : `/tmp/claude-0/secaudit/PLAN.md`
