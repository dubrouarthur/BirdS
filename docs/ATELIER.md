# Atelier : la machine privée d'un projet (essais Railway du 11/12/2026)

*Décision d'architecture : `docs/audit/2026-12-11/env-DECISION.md`. Modèle d'environnement et panneau Session :
`docs/ENVIRONMENTS.md`. Le runner : `docs/RUNNER.md`. Ce document dit ce qui existe pour la machine « Atelier », ce
qui a été prouvé sur Railway avec les sorties exactes, et ce qui ne l'est pas. Marques : **[V]** vérifié ce jour par un
**appel réel** (API Railway, commande dans la machine, test) · **[D]** lu seulement dans la documentation Railway ·
**[U]** non vérifié · **[O]** au propriétaire.*

## Résultat du 11/12/2026, 21:50 UTC : l'Atelier fonctionne sur les bacs à sable Railway

- **Une vraie machine Atelier a tourné** : un bac à sable Railway (« Sandbox », une machine virtuelle) en
  **Europe (`europe-west4-drams3a`, Pays-Bas)**, avec Bird Runner v10 et le profil Atelier. Le script de preuve
  (`deploy/atelier/selftest.py`), joué **dans la machine contre son propre domaine public HTTPS**, rend `"ok": true` :
  espaces de noms utilisateur acceptés (le runner ne dit pas « REFUSING »), réseau isolé, sessions séparées, 401 sans
  jeton et avec un mauvais jeton, `pip install humanize` et `npm install is-odd` par la passerelle, `example.com`
  refusé, connexion directe refusée **[V]**.
- **Machine dorée** : un point de reprise (« checkpoint ») `bird-runner-v10-73b191ec`, construit et prouvé par
  `scripts/atelier_golden.py` **au travers du pilote de Bird** (80 s). Une machine neuve en repart prête en **4 à 6 s**
  **[V]**. C'est la seule ressource laissée sur Railway.
- **Le pilote correspond à la réalité** : `birds/workshop/railway.py` utilise les noms confirmés par introspection
  GraphQL et par appel réel ; `Manager.ensure` a été joué de bout en bout contre Railway (`tests/test_workshop_railway_live.py`,
  `BIRD_ATELIER_LIVE=1`) : prête en 5,4 s, perdue (comme à l'expiration), recréée prête en 5,8 s, rangée **[V]**.
- **Deux surprises mesurées** : (1) le trafic HTTPS vers le domaine public **ne repousse pas** l'arrêt pour
  inactivité ; seuls une commande ou `sandboxHeartbeat` le font ; (2) la taille demandée (`memoryGB: 2`) **n'est pas
  donnée** : la machine voit environ 1 Go et une allocation de 1,5 Go échoue (`MemoryError`) **[V]**.
- **Ce qui n'est pas branché** : rien dans le chat n'utilise encore l'Atelier (`BIRD_ATELIER` = 0, migration 0022 non
  appliquée) ; le plan de branchement exact est plus bas (« Reste à brancher »).

### Ce qui sépare une personne de l'Internet ouvert

Chaque bac à sable a une sortie Internet par la passerelle NAT de Railway **[D]** et **[V]** (dans la machine, en root,
hors du bac à sable du runner : `curl https://example.com` → 200). Entre le code d'une personne ou du modèle et ce NAT :

1. **Le seul chemin d'entrée du code est `/v1/exec` du runner** (et `/v1/bg`, `/v1/check-page`), protégé par le jeton
   propre à la machine (401 sinon **[V]**). Le code y tourne sous un uid propre à la session, dans des espaces de noms
   utilisateur, montage, processus et **réseau sans autre interface que `lo`** **[V]** (`ip -br addr` vu par une
   session : `lo` seul). La seule sortie est la passerelle du runner, qui n'ouvre que `pypi.org`,
   `files.pythonhosted.org` et `registry.npmjs.org` sur 443 (`example.com` : 403 de la passerelle **[V]**).
2. **Règle du noyau en plus** (`deploy/atelier/start.sh`, remise à chaque démarrage) : `nft … oifname eth0 meta skuid != 0 drop`
   — seul root (le runner et sa passerelle) peut sortir par `eth0`. Vérifié : l'utilisateur `sandbox` ne résout plus
   rien (`Could not resolve host`), root continue d'atteindre `pypi.org` **[V]**.
3. **L'exécution « root hors du bac à sable »** (`sandboxExec`) n'est ouverte qu'au détenteur du jeton de projet
   Railway, qui ne vit que sur le serveur de Bird ; Bird ne s'en sert que pour `start.sh` et l'entretien, jamais pour du
   code d'une personne (`RailwayDriver.exec`, docstring). Le jeton de projet ne voit que l'environnement « sandboxes » :
   interrogé sur un autre environnement, Railway répond `Not Authorized` **[V]**.
4. Reste le risque déjà écrit dans la décision : une évasion du noyau depuis la session donne root dans **sa** machine,
   donc le NAT. Rien de secret n'y est (ni clé de Bird, ni jeton Railway), une machine = un compte + un projet.

## Avant : l'essai sur un service Railway (refusé par la plateforme)

- Une machine Atelier n'est **pas un second programme** : c'est l'image de Bird Runner (`deploy/runner`, même contrat
  HTTP `/v1/exec`, `/v1/files`, `/v1/file`, `/v1/bg`, `/v1/check-page`, `/healthz`) démarrée avec un autre **profil**
  (`deploy/atelier/atelier.py`) : passerelle des registres ouverte, jeton propre, dossier de travail sur un volume,
  mise en veille. La boucle de travail reste sur le serveur web.
- **Prouvé sur Railway** (service de test `bird-atelier-test`) : le service se crée et se règle entièrement par
  l'API, `/healthz` répond, le jeton généré par Railway est un vrai secret de 64 caractères hexadécimaux, un appel
  sans jeton ou avec un autre reçoit 401, le volume garde le dossier d'un démarrage à l'autre, la veille se règle.
- **Bloqué par la plateforme, et c'est le résultat le plus important de l'essai** : depuis le passage à l'offre
  payante, un service Railway démarre dans un **conteneur** qui refuse les espaces de noms (`unshare` : « Permission
  denied », en root comme en utilisateur simple, dans deux régions, avec et sans volume). Le runner y perd son bac à
  sable : pas d'isolation réseau, pas de sessions séparées, donc pas de passerelle de paquets. Avec `RUNNER_STRICT=1`
  il **refuse alors toute exécution** (503 `not_isolated`) : il échoue fermé, rien ne tourne réseau ouvert.
  **Aucune installation `pip` / `npm` n'a donc pu être prouvée sur Railway** ; elles le sont en local (ci-dessous).
- **Alerte pour la production (rien n'a été touché)** : le service `bird-runner` en service a démarré pour la
  dernière fois à 19:52 UTC, **avant** le changement d'offre (20:03 UTC), et son journal dit « Booting VM for
  replica 1 » puis « network isolated · sessions separated ». Le service de test, même image, même projet, même
  région, créé après le changement, dit « Starting Container » puis « REFUSING: no network isolation ». Il est donc
  probable **[U]** qu'un redéploiement de `bird-runner` sous l'offre payante le fasse passer en conteneur : il
  refuserait alors toute exécution et « Calcul » s'arrêterait (proprement, mais s'arrêterait). **Ne pas redéployer
  `bird-runner` avant d'avoir tranché ce point** (voir « À décider »).
- **Conséquence** : la décision avait raison de placer Atelier sur la primitive **machine virtuelle** de Railway
  (« Sandboxes »), pas sur un service. Le profil, le jeton par machine, le contrat et le script de preuve de ce lot
  s'y réutilisent tels quels ; l'essai d'un bac à sable (WP-E5) reste à faire.

## Bacs à sable Railway : l'essai complet (21:10 – 21:50 UTC)

Projet Railway vide `bird-atelier` (`91df0797-…`), environnement `sandboxes` (`7c63619a-…`), qui ne contient que ces
machines ; jeton de projet injecté par le proxy de la session de développement (jamais lu, jamais écrit). Le projet de
production `prolific-happiness` n'a pas été touché.

### L'API réelle (confirmée par introspection GraphQL **et** par un appel réel)

| Besoin | Opération | Remarques mesurées |
|---|---|---|
| créer | `sandboxCreate(input: SandboxCreateInput!)` → `{id status region domains{domain port}}` | champs d'entrée : `environmentId`, `networkIsolation` (`ISOLATED`/`PRIVATE`), `publicDomains [{port, prefix}]`, `idleTimeoutMinutes`, `resources {cpu, memoryGB}`, `variables`, `region`, `template {name, instructions, region, variables}`, `image`, `registryCredentials`, `sourceSandboxId`. **Pas de champ `env` ni `checkpoint`** (ceux du pilote d'avant étaient faux) |
| repartir d'un point de reprise | `template: {name: "<nom du checkpoint>"}` | la machine contient les fichiers du point de reprise ; elle démarre dans sa région |
| état | `sandbox(environmentId, id)` | `CREATING` → `RUNNING` ; `DESTROYING`, `DESTROYED`, `FAILED` (+ `failureReason`) ; id inconnu → `null` sans erreur |
| domaine public | `publicDomains: [{port: 8080}]` + `networkIsolation: PRIVATE` | `bird-atelier-<16 hex>.up.railway.app`, rendu dans `domains` dès `RUNNING` ; variables `RAILWAY_PUBLIC_DOMAIN_8080` dans la machine |
| commande | `sandboxExec(environmentId, id, command, timeoutSec)` → `{exitCode stdout stderr timedOut truncated}` | **déprécié mais répond**, port 443 ; 16 000 caractères passent, 34 000 refusés (« Problem processing request ») ; un appel tenu plus de ~100 s revient sans JSON ; machine détruite → « Sandbox is destroyed, cannot exec » |
| commande (voie documentée) | `POST /api/v1/shell-sessions` (en-tête `Project-Access-Token`) → `{token, baseUrl, expiresInSec: 300}` puis `POST <baseUrl>/http/exec` | `baseUrl` = `https://ssh.railway.com:2226` : **port 2226**, que le proxy de la session de développement ne laisse pas passer → session obtenue **[V]**, commande par cette voie **non prouvée** |
| garder en vie | `sandboxHeartbeat(environmentId, id)` → `{id status}` | 0,15 s ; repousse l'arrêt pour inactivité **[V]** |
| détruire | `sandboxDestroy(environmentId, id)` → `{id status}` | `DESTROYED` 0,2 s après ; id inconnu → `null` |
| point de reprise | `sandboxCheckpointCreate(environmentId, name, sandboxId)` → `{id key createdAt}` ; `sandboxCheckpoints`, `sandboxCheckpointDelete`, `sandboxCheckpointRename` | 2,6 à 6,4 s ; garde le disque, pas les processus ni les règles du noyau |
| liste | `sandboxes(environmentId, active, first…)` | |
| limite d'appels | en-tête `RateLimit-Policy: "default";q=1000;w=3600` | 1 000 requêtes par heure |

### La machine telle qu'elle est (lu dedans)

Ubuntu 26.04.1, noyau `6.18.60-railway`, root, `CapEff: 000001ffffffffff` (toutes les capacités), `Seccomp: 2`,
`unshare --user --map-root-user --net --mount --pid --fork true` → OK ; 2 vCPU ; ~1 Go de mémoire (voir plus bas) ;
29 Go de disque. Python 3.14 et Node.js de l'image vivent sous `/root/.local/share/mise` (hors d'atteinte d'un uid de
session) : la machine dorée ajoute `python3`, `pip`, `nodejs` 22, `npm` du système, l'utilisateur `sandbox` (uid
10001), enlève le marqueur Ubuntu « externally managed » (les installations ne se font que dans le dossier de la
session, par la passerelle), copie `runner.py`, `start.sh`, `selftest.py`. Chromium n'est **pas** installé : le
contrôle de page (`/v1/check-page`) n'est pas disponible dans l'Atelier pour l'instant (`"browser": false`).

### Preuves (sorties exactes)

Machine 1 (neuve, `12b4949b-…`), runner lancé par une commande :
```
Bird Runner v10 on :8080 · network isolated · user per_session · sessions separated · packages pypi,npm
```
Script de preuve dans la machine, `ATELIER_URL=https://$RAILWAY_PUBLIC_DOMAIN_8080` (sortie par le NAT, retour par le
bord de Railway) :
```
health {"ok": true, "version": 10, "network": "isolated", "user": "per_session", "sessions": "separated", "ready": true, "packages": ["pypi", "npm"]}
auth {"no_token": 401, "wrong_token": 401}
pip {"status": 200, "exit": 0, "ok": true, "gate": true, "egress": [{"host": "files.pythonhosted.org", "up": 2950, "down": 151773, "tunnels": 1, "denied": 0}, {"host": "pypi.org", "up": 2304, "down": 22024, "tunnels": 1, "denied": 0}], "ms": 1225, "tail": "imported humanize\n"}
npm {"status": 200, "exit": 0, "ok": true, "gate": true, "egress": [{"host": "registry.npmjs.org", "up": 8561, "down": 34042, "tunnels": 4, "denied": 0}], "ms": 1528, "tail": "\nadded 2 packages in 286ms\nrequired true\n"}
egress {"status": 200, "other_host_refused": true, "direct_refused": true, "denied": ["example.com"], "tail": "other=refused URLError <urlopen error Tunnel connection failed: 403 Forbidden>\ndirect=refused OSError\n"}
ok true
```
Sessions séparées, par l'API du runner : la session A écrit `mine.txt` dans `/work/25a579d5…` et laisse un `sleep`
tourner ; la session B est dans `/work/0cf0f34d…`, ne voit dans `/work` que son propre dossier,
`cat /work/25a579d5…/mine.txt` → « No such file or directory », `ps` ne montre que ses propres processus, `lo` seule
interface **[V]**.

Même preuve, même résultat (`ok true`, pip et npm par la passerelle, `example.com` refusé) sur une machine **repartie
du point de reprise** avec un **autre** jeton (machine 2), et dans `scripts/atelier_golden.py` (machine de construction).

### Mesures

| Mesure | Valeur |
|---|---|
| création neuve → `RUNNING` | 2,7 s (appel `sandboxCreate` 0,8 s) |
| installation des outils (apt) dans une machine neuve | 50,7 s puis 55,1 s ; copie des trois fichiers 9 s ; construction complète de la machine dorée 80 s |
| point de reprise → `RUNNING` | 1,8 à 2,4 s (6 essais) |
| point de reprise → runner prêt (`/healthz` ready, isolé, séparé) | **3,6 à 5,7 s** (6 essais) ; par `Manager.ensure` : 5,4 s et 5,8 s |
| `start.sh` (règle + runner + attente de `/healthz`) | 1,1 à 2,1 s |
| aller-retour `sandboxExec` (`true`) | médiane 0,76 s (min 0,71, max 1,42 ; 8 essais) |
| aller-retour `/v1/exec` du runner par le domaine public (`true`) | médiane 0,078 s (min 0,066, max 0,138 ; 8 essais, depuis une autre machine de la même région) |
| `sandboxHeartbeat` | médiane 0,15 s |
| arrêt pour inactivité réglé à 2 min, aucune commande | `DESTROYED` 113 s après la dernière commande (deux fois) ; le runner lancé en arrière-plan **ne retient pas** la machine ; lire l'état ne la retient pas |
| trafic HTTPS vers le domaine public toutes les 15 s (réponses 200) | machine **détruite quand même** ~2 min après le dernier battement : le trafic ne compte pas |
| `sandboxHeartbeat` toutes les 40 s | machine de 2 min gardée 330 s, jusqu'à l'arrêt des battements |
| « réveil » | **il n'y en a pas** : une machine expirée est détruite ; son domaine répond `404 {"message":"Application not found"}` en 0,03 s ; l'appel suivant en recrée une depuis le point de reprise (≈ 5–6 s) et retrouve le projet par la synchronisation |
| région | `europe-west4-drams3a` accepté à la création **[V]** ; le point de reprise y est, les machines qui en partent y restent |
| taille | `resources: {cpu: 2, memoryGB: 2}` accepté sans erreur, mais `MemTotal` 0,74 à 1,0 Go et une allocation de 1,5 Go échoue : **la mémoire demandée n'est pas donnée** (plafond de l'offre ? **[U]**, à demander à Railway) |

### Ce que le pilote a changé (`birds/workshop/railway.py`, `lifecycle.py`)

- noms confirmés : `variables` (pas `env`), `template: {name}` pour repartir d'un point de reprise (pas `checkpoint`),
  région seulement sans point de reprise (sinon erreur **[D]**), `sandboxDestroy … { id status }`, `null` = disparue,
  « is destroyed » = disparue ;
- `keepalive` = `sandboxHeartbeat` (plus une commande `true`) ; `start` = `sandboxExec` de `/opt/bird-atelier/start.sh`
  (30 s au plus), un code de sortie non nul est une erreur ; transport des commandes `graphql` par défaut (seul prouvé),
  `http` (passerelle port 2226) en option ;
- `memoryGB` 2 par défaut (4 risquait un refus au-delà du plafond) ; région par défaut `europe-west4-drams3a`
  (`BIRD_ATELIER_REGION`) ;
- `lifecycle.serving` exige `sessions == "separated"` (le silence ne vaut plus « séparé ») ; `Manager.keepalive_s` est
  ramené au tiers du délai d'inactivité, puisque le trafic ne repousse pas l'arrêt.

## Reste à brancher (rien n'est fait ; derrière `BIRD_ATELIER`, `docs/ENVIRONMENTS-POLICY.md` § 7)

Les fichiers marqués « occupé » sont en cours de réécriture par un autre lot : **ne pas les modifier avant sa fin**.

1. `birds/web/server.py`, avant `session_web.register(...)` : `atelier = workshop.build(s)` ; passer
   `workspaces=atelier.registry() if atelier else None`.
2. `birds/web/session_web.py`, instantané : `store.list_policies`, `policy.pick`, `facts.session_facts(resolution)`
   dans le bloc `environment`.
3. **(occupé)** `birds/web/codegit_tools.py`, `run_command` et `upload` : `resolver.resolve(…, manager=atelier)` avant
   `runner.execute` / `put_file` ; refus rendu par `res.refusal.tool_result(lang)` ; sinon `res.routed(cfg)` et
   session par `route.session_for`.
4. **(occupé)** `birds/harness/tools/actions.py`, `_runner_run` : refus `install_needs_project` sans projet.
5. **Nouveau, mesuré aujourd'hui** : pendant une commande longue ou une tâche de fond (`/v1/bg`) dans l'Atelier, le
   harnais (**occupé** : `birds/harness/runner.py`) doit appeler `atelier.keepalive` / `Manager._use` au moins toutes
   les `idle_min / 3` minutes, sinon Railway détruit la machine en pleine commande (le trafic vers le domaine ne compte
   pas). À défaut, régler l'inactivité au-dessus de la plus longue commande permise.
6. `birds/web/accounts.py`, `delete` : `atelier.destroy_account(...)` **avant** `bird_forget`.
7. Appel planifié de `atelier.reap()` toutes les 5 minutes (route interne + tâche Vercel Cron, ou le futur
   `bird-driver`). L'arrêt pour inactivité de Railway est le second filet.
8. `birds/web/settings.py` : déclarer les variables ci-dessous ; `docs/MIGRATIONS_PENDING.md` : `0022`.
9. Routes d'écriture des politiques (carte signée) — le modèle n'a aucun outil qui en écrit une.
10. Synchronisation (WP-E3) : une machine perdue revient vide ; tant que `birds/envs/sync.py` manque, les fichiers créés
    par une commande dans l'Atelier ne survivent pas à l'expiration.

**Variables Vercel (noms seulement)** : `BIRD_ATELIER` (`0` → `owner` → `1`), `BIRD_ATELIER_RAILWAY_TOKEN` (jeton du
projet `bird-atelier`, environnement `sandboxes` — posé par le propriétaire), `BIRD_ATELIER_RAILWAY_ENVIRONMENT`
(`7c63619a-f7e4-4c9e-8883-63dd4fafd923`), `BIRD_ATELIER_CHECKPOINT` (`bird-runner-v10-73b191ec`), et au besoin
`BIRD_ATELIER_REGION`, `BIRD_ATELIER_CAP`, `BIRD_ATELIER_FLEET_CAP`, `BIRD_ATELIER_IDLE_MIN`. Les variables Supabase
existantes servent au registre des machines.

**Migration `0022_environments.sql`** : **aucun changement nécessaire**. `machine_id` (1 à 120 caractères) reçoit
l'identifiant UUID d'un bac à sable ; le contrôle `url ~ '^https://[a-z0-9.-]+$'` accepte
`https://bird-atelier-<16 hex>.up.railway.app` ; rien de secret n'est stocké (le jeton de la machine est dérivé). Non
appliquée.

**Ce qui reste sur Railway** : le seul point de reprise `bird-runner-v10-73b191ec` (environnement `sandboxes`). Aucune
machine active (`sandboxes(active: true)` vide, vérifié à 21:48 UTC). Les 10 machines de l'essai (2 neuves, dont celle de
construction, et 8 reparties d'un point de reprise) sont détruites ; le premier point de reprise a été remplacé. Coût du stockage d'un point de reprise : **[U]**.

**À décider [O]** : la mémoire (1 Go réel pour 2 Go demandés : suffit pour pip/npm, peut-être pas pour une construction
Vite lourde) ; Chromium dans la machine dorée (contrôle de page dans l'Atelier, ~+400 Mo) ; poser une limite de
dépense ; reconstruire le point de reprise à chaque version du runner (`scripts/atelier_golden.py --prune`).

## Ce qui existe (fichiers)

| Fichier | Rôle |
|---|---|
| `deploy/atelier/atelier.py` | le profil (`variables()`, `settings()`, `START_COMMAND`), le nom d'une machine (`machine_name`, dérivé d'une clé opaque : ni compte ni projet), et `Fleet` : créer / lire l'état / arrêter / relancer / supprimer une machine par l'API publique de Railway. Bibliothèque standard seule. Aucun jeton dans un plan, un `repr` ou une erreur. |
| `deploy/atelier/selftest.py` | la preuve : parle à une machine par son contrat et imprime **une** ligne `ATELIER-SELFTEST {json}` (forme du jeton, 401, isolation, dossier gardé, `pip` et `npm` par la passerelle, tout le reste refusé). N'imprime aucun secret. |
| `deploy/atelier/README.md` | mode d'emploi court |
| `deploy/atelier/start.sh` | dans la machine dorée : règle du noyau (seul root sort par `eth0`) puis runner détaché ; une commande par démarrage |
| `scripts/atelier_golden.py` | construit, prouve (script de preuve `ok`) et capture la machine dorée, au travers du pilote ; `--prune` supprime les autres points de reprise |
| `birds/workshop/railway.py` | le pilote des bacs à sable (noms confirmés) ; `lifecycle.py` : création, état, garde en vie, rangement |
| `tests/test_workshop_railway_live.py` | le pilote sur les réponses réelles enregistrées (sans secret) ; `BIRD_ATELIER_LIVE=1` : une vraie machine par `Manager` |
| `tests/test_atelier_service.py` | 15 tests : profil, flotte contre une fausse API Railway, et le **vrai runner** lancé en local avec le profil (contrat, jeton, passerelle, dossier qui survit à un redémarrage, script de preuve) |

`deploy/runner/runner.py` **n'a pas été modifié** : aucun interrupteur n'a été nécessaire.

## Le profil

| Besoin | Réglage | Où |
|---|---|---|
| Sortie limitée aux registres de paquets | `RUNNER_PACKAGES=pypi,npm` : la passerelle du runner (`CONNECT` vers `pypi.org`, `files.pythonhosted.org`, `registry.npmjs.org` sur 443, adresses publiques vérifiées, quotas) ; le programme n'a aucune interface réseau. `RUNNER_NETWORK` n'est jamais posé ; `RUNNER_STRICT=1` vient de l'image | variable |
| Installations dans le bac à sable de la session | roues seulement pour `pip`, `ignore-scripts` pour `npm`, paquets dans le dossier de la session (inchangé : `PKG_ENV` du runner). Les scripts d'installation npm restent **éteints** tant que le propriétaire n'a pas tranché (§ 8.8 de la décision) | runner |
| Un jeton par machine | `RUNNER_TOKEN=${{secret(64, "abcdef0123456789")}}` : Railway fabrique la valeur, personne ne la tape ni ne la lit ; ou un jeton dérivé par le serveur de Bird (`variables(token=…)`, 32 caractères au moins) | variable |
| Dossier de travail persistant | volume monté sur `/work` (`RUNNER_WORK=/work`), `RUNNER_SESSION_TTL_S=2592000` (30 jours), `RUNNER_SESSION_MB=1500` | volume + variables |
| Veille sans activité | `sleepApplication: true` (« serverless ») : endormie 5 à 10 minutes après son dernier paquet sortant, réveillée par la requête suivante | réglage du service |
| Limites longues | `RUNNER_MAX_TIMEOUT_S=600`, `RUNNER_SESSION_RUN_S=3600`, `RUNNER_BG_MAX_S=7200`, `RUNNER_PACKAGE_MB=600` ; plafond du service 2 Go / 2 vCPU | variables + réglage |
| Image | dépôt, dossier `/deploy/runner`, `Dockerfile`, contrôle de santé `/healthz`, 1 réplique (un volume exclut les répliques) | réglage du service |

`START_COMMAND` écrit une ligne par démarrage (`atelier preflight boots=N userns=ok|refused …`), lance la preuve si
`ATELIER_SELFTEST_GZ` est posée, puis exécute le runner de l'image, inchangé.

Refusé par le profil : tout niveau de réseau autre que « aucun » ou « paquets » (pas d'« hôtes », pas d'Internet
complet : le runner n'a pas de passerelle pour cela), un jeton court.

## Preuve sur Railway

Service **`bird-atelier-test`** (id `2a0d7ad1-aa79-4f7c-a19d-69ebfdd6fe6d`), projet `prolific-happiness`,
environnement `production`, créé par les outils MCP de Railway. Source : ce dépôt, branche
`claude/practical-planck-npk5ip`, dossier `/deploy/runner` (le dossier `deploy/atelier` n'étant pas encore poussé,
la machine est l'image du runner + le profil posé par l'API, ce qui est précisément le modèle). Volume
`bird-atelier-test-work` (id `3e559c9a-1d2e-4759-b4d9-a2ae06ed8f0a`, 2 Go, `/work`). Domaine généré
`bird-atelier-test-production.up.railway.app` (port 8080) : **non joignable depuis le poste de développement**
(politique de sortie : 403 du proxy), donc tout est lu dans les journaux Railway.

| Point | Résultat | Sortie exacte (journal de déploiement) |
|---|---|---|
| `/healthz` répond | **oui [V]** | `GET /healthz 200` ; déploiement `SUCCESS` (le contrôle de santé de Railway porte sur `/healthz`) |
| Jeton généré par Railway | **oui [V]** | `"token":{"length":64,"hex64":true}` : le générateur `${{secret(…)}}` est bien développé dans une variable de service ordinaire, pas seulement dans un modèle |
| Sans jeton / mauvais jeton | **401 [V]** | `"auth":{"no_token":401,"wrong_token":401}` ; `POST /v1/exec 401` deux fois |
| Script de preuve intact dans la machine | **oui [V]** | `60eba68c169891a28dec61ec311fbf3eeb457fa8c778ead51c0900ad237f16c6  /tmp/atelier_selftest.py` (même empreinte que le fichier du dépôt à ce moment) |
| Bac à sable du runner | **refusé par la plateforme [V]** | `Starting Container` · `unshare: unshare failed: Permission denied` (root, uid 200000, uid 10001) · `CapEff: 00000000800405fb … Seccomp: 2` · `Bird Runner v10 on :8080 · network open · user per_session · sessions shared · packages off · REFUSING: no network isolation` |
| Exécution | **refusée, échec fermé [V]** | `POST /v1/exec 503` ; `"tail":"network isolation is not available on this machine"` |
| `pip` / `npm` par la passerelle | **non prouvé sur Railway** | conséquence du point précédent |
| Mêmes refus ailleurs | **oui [V]** | 7 démarrages : région `iad` avec volume (veille activée, puis non), `iad` sans volume, `ams` sans volume : `unshare` refusé à chaque fois |
| Le volume garde le dossier | **oui [V]** | `atelier preflight boots=1 …` (20:34:19 UTC) puis, après redéploiement, `atelier preflight boots=2 userns=refused lsm=containers-default-0.67.0 (enforce) kernel=6.18.12+deb13-cloud-amd64` (20:36:46 UTC) : le compteur vit sur `/work` |
| Veille sans activité | **oui [V]** | démarrée à 20:36:46 UTC, `Stopping Container` à 20:46:51 UTC, état du déploiement `SLEEPING` : dix minutes sans paquet sortant. **Réveil par une requête : non essayé** (domaine injoignable d'ici) |

À comparer, lu sans y toucher dans le journal du `bird-runner` en service (démarrage du 11/12 à 19:52 UTC, avant le
changement d'offre) : `Booting VM for replica 1` puis
`Bird Runner v10 on :8080 · network isolated · user per_session · sessions separated · packages off`.

### Preuve locale (le même profil, le vrai runner)

`tests/test_atelier_service.py`, sur ce poste (noyau qui autorise les espaces de noms) : `15 passed`. Le script de
preuve contre le runner local, profil Atelier :

```
"health":{"ok":true,"version":10,"network":"isolated","user":"per_session","sessions":"separated","ready":true,"packages":["pypi","npm"]}
"auth":{"no_token":401,"wrong_token":401}
"pip":{"status":200,"exit":0,"ok":true,"gate":true,"egress":[{"host":"files.pythonhosted.org","up":2949,"down":148993,"tunnels":1,"denied":0},{"host":"pypi.org","up":2307,"down":21350,"tunnels":1,"denied":0}],"ms":921,"tail":"imported humanize\n"}
"egress":{"status":200,"other_host_refused":true,"direct_refused":true,"denied":["example.com"]}
```

`npm install` n'a **pas** abouti sur ce poste (trois tunnels vers `registry.npmjs.org` ouverts par la passerelle puis
fermés aussitôt : le réseau de ce poste intercepte TLS, npm refuse le certificat) : ni prouvé ni infirmé ici ; la
mesure existante est celle de `docs/RUNNER.md` (« Limites par profil »).

## Pourquoi le conteneur refuse, et ce que cela change

Le runner construit son bac à sable sans privilège : un espace utilisateur (`unshare --user`), puis réseau, montage
et processus. Dans le conteneur de l'offre payante, la création d'un espace utilisateur est refusée (filtre
d'appels système et profil de sécurité de la plateforme, lu dans la machine : `lsm=containers-default-0.67.0 (enforce)`, `Seccomp: 2` ; capacités réduites, sans `CAP_SYS_ADMIN` ni
`CAP_NET_ADMIN`). Il n'existe alors **aucun** moyen, depuis l'intérieur, de couper le réseau d'un programme ou de
ne lui laisser que les registres : un proxy posé dans des variables n'est pas une barrière. Ouvrir quand même
(`RUNNER_STRICT=0`) donnerait au code écrit par le modèle un accès complet à Internet : **écarté**, c'est le niveau
que la décision interdit.

Trois voies, dans l'ordre :

1. **Bac à sable Railway (machine virtuelle) par compte + projet** : la voie de la décision. Indice favorable **[V]** :
   le `bird-runner` en service, démarré en VM, a bien ses espaces de noms. À mesurer dans l'essai WP-E5 : démarrage du
   runner dans la VM, `/healthz` « isolated », domaine publié, veille, prix réel. Le profil et `selftest.py` s'y
   lancent tels quels (`RUNNER_*` dans l'environnement de la VM, la ligne `ATELIER-SELFTEST` pour verdict).
2. **Demander à Railway** si un service peut tourner sur la primitive VM en offre payante, ou autoriser les espaces
   utilisateur **[O]** (fil de support : à ouvrir par le propriétaire). Si oui, ce lot fonctionne sans autre travail.
3. **Runner « invité » sans espaces de noms** (un seul locataire par conteneur, filtrage des connexions par le
   noyau) : un vrai chantier de sécurité sur `runner.py`, à ne pas improviser. Non commencé.

## Créer et arrêter une machine par programme

**Oui, tout se fait par l'API [V pour les opérations, par les outils MCP qui les enveloppent ; U pour l'appel
direct].** Le service de test a été créé, réglé, doté d'un volume et d'un domaine, déployé, déplacé de région et
redéployé sans le tableau de bord. `atelier.Fleet` fait la même suite par l'API publique GraphQL
(`https://backboard.railway.com/graphql/v2`) ; elle est testée contre une fausse API, **pas encore exécutée contre
Railway** (aucun jeton d'API dans ce poste, et c'est voulu).

| Étape | Opération GraphQL | Outil MCP utilisé pour l'essai |
|---|---|---|
| créer le service vide | `serviceCreate` | `create-service` |
| variables (sans déployer) | `variableCollectionUpsert` (`skipDeploys`) | `set-variables` |
| réglages (dossier, santé, veille, commande) | `serviceInstanceUpdate` | `update-service` |
| plafonds | `serviceInstanceLimitsUpdate` | `update-service` (`limits`) |
| volume | `volumeCreate` | `create-volume` |
| domaine | `serviceDomainCreate` | `generate-domain` |
| source, ce qui lance le premier déploiement | `serviceConnect` | `connect-service-source` |
| état | `deployments(first: 1, …)` | `list-deployments` |
| arrêter / relancer | `deploymentStop` / `serviceInstanceDeployV2` | `redeploy` |
| supprimer | `serviceDelete` | `delete-service` (non utilisé) |

L'ordre compte : la source en dernier, sinon un premier déploiement part sans jeton ni réglages. Une machine qui ne
peut pas être finie est supprimée (`Fleet.ensure`).

- **Jeton d'API** : un jeton d'espace de travail « a accès à toutes les ressources de l'espace » **[V doc]** : trop
  large pour le serveur web, il toucherait aussi `bird-runner`, SearXNG et Redis. Un jeton de projet est limité à
  **un** environnement **[V doc]** ; qu'il suffise à `serviceCreate` est **[U]**. À faire : un projet séparé et vide
  (`bird-ateliers`), un jeton de projet, et `Fleet.ensure` contre lui. Le jeton ne va dans aucune machine.
- **Limites** : 1 000 appels d'API par heure en Hobby, 10 000 en Pro **[V doc]** ; une création = 8 appels, un état
  = 1 ; 50 services par projet en Hobby **[V doc]**. Une image construite par machine prend 2 min 30 de construction
  avec cache **[V mesuré]** puis environ 1 min 30 de mise en route : pour une flotte, publier l'image une fois dans
  un registre et créer chaque machine depuis l'image **[O : compte de registre]**.
- **État final du service de test** : profil complet (volume, veille, jeton, `ATELIER_SELFTEST_GZ` : chaque démarrage réécrit la ligne de preuve), endormi. Il suit la branche : une poussée qui touche `deploy/runner/**` le reconstruit.
- **Fixation de version** : `connect-service-source` avec `commitSha` épingle le service, mais un changement de
  volume a reconstruit le **dernier** commit de la branche **[V observé]** : pour une flotte, l'image publiée et
  étiquetée évite ce piège.

## Coûts

Tarifs des services **[V doc]** : 20 $ par vCPU-mois, 10 $ par Go de mémoire et par mois, facturés à la minute sur
l'usage réel ; sortie réseau 0,05 $ par Go ; un service endormi ne coûte aucun calcul. Tarif des volumes : au Go et à
la minute, montant **[U]** (non rendu par la recherche de documentation).

| État d'une machine | Mesure ou hypothèse | Coût |
|---|---|---|
| Éveillée, au repos | **mesuré [V]** : 0,02 Go de mémoire, processeur ≈ 0 (pointe 0,12 Go au démarrage) | ≈ 0,0003 $ par heure (≈ 0,20 $ par mois si jamais endormie) |
| Au travail | hypothèse : 1 Go et 0,5 vCPU | ≈ 0,03 $ par heure |
| Endormie | aucun calcul **[V doc]** ; reste le volume | volume seul **[U]** |

Coût de l'essai : un service, un volume de 2 Go, une demi-douzaine de constructions d'image, quelques minutes de calcul ; facture en
cours 0 $ au moment de la mesure (crédits de l'offre). Aucune limite de dépense n'est posée sur l'espace de travail
**[V `get-bill` : `hard: null`]** : à poser **[O]**.

Rappel : sur la primitive VM (bacs à sable), les tarifs sont doubles (40 $ par vCPU-mois, 20 $ par Go-mois) et la
mémoire reste facturée tant que la VM attend ; la veille y devient une destruction après inactivité.

## Ce qui n'est PAS fait

| Sujet | État |
|---|---|
| Une installation `pip` / `npm` réussie sur Railway | **oui dans un bac à sable VM** (non dans un service : conteneur) |
| Atelier en service pour un compte | **non** : `birds/envs/route.py` attend un registre `Workspaces.target(owner, project_key) -> (url, jeton)` ; `Fleet` en est la moitié Railway, le registre (table des machines, jeton dérivé, réveil, repli sur Calcul) n'est pas écrit |
| `Fleet` exécutée contre la vraie API | **non** (fausse API seulement) ; noms des opérations à confirmer au premier appel |
| Essai d'un bac à sable VM (WP-E5) | **fait** le 11/12/2026 : voir « Bacs à sable Railway : l'essai complet » |
| Scripts d'installation npm dans Atelier, niveau « hôtes », surveillance mémoire par session, tâches gardées | **non** : runner v11 (WP-E6) |
| Synchronisation à double sens avec l'historique git | **non** (WP-E3) : tant qu'elle manque, le volume est le seul endroit où vivent les fichiers créés par une commande |
| Réveil : la première requête d'une machine endormie peut recevoir 502 **[V doc]** | le client doit réessayer une fois ; non écrit |
| Région européenne | le service de test est en `iad` comme `bird-runner` ; `ams` a été essayée (même refus) |

## À décider (propriétaire)

1. **Ne pas redéployer `bird-runner` sans filet** : soit vérifier d'abord avec le support Railway comment un service
   de l'offre payante démarre (VM ou conteneur), soit préparer le retour (le déploiement actuel peut être rétabli).
2. Atelier sur les bacs à sable VM : autoriser l'essai WP-E5 (projet séparé `bird-sandboxes`, son jeton).
3. Poser une limite de dépense sur l'espace de travail.
4. Garder ou supprimer `bird-atelier-test` : il échoue fermé (aucune exécution possible), dort quand il est inactif,
   et sert de témoin : si un jour sa ligne de démarrage dit `userns=ok`, Railway aura changé.
