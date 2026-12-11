# Atelier : la machine privée d'un projet (essai Railway du 11/12/2026)

*Décision d'architecture : `docs/audit/2026-12-11/env-DECISION.md`. Modèle d'environnement et panneau Session :
`docs/ENVIRONMENTS.md`. Le runner : `docs/RUNNER.md`. Ce document dit ce qui existe pour la machine « Atelier », ce
qui a été prouvé sur Railway avec les sorties exactes, et ce qui ne l'est pas. Marques : **[V]** vérifié ce jour
(journal Railway, test local ou extrait de la documentation Railway) · **[U]** non vérifié · **[O]** au propriétaire.*

## En une page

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

## Ce qui existe (fichiers)

| Fichier | Rôle |
|---|---|
| `deploy/atelier/atelier.py` | le profil (`variables()`, `settings()`, `START_COMMAND`), le nom d'une machine (`machine_name`, dérivé d'une clé opaque : ni compte ni projet), et `Fleet` : créer / lire l'état / arrêter / relancer / supprimer une machine par l'API publique de Railway. Bibliothèque standard seule. Aucun jeton dans un plan, un `repr` ou une erreur. |
| `deploy/atelier/selftest.py` | la preuve : parle à une machine par son contrat et imprime **une** ligne `ATELIER-SELFTEST {json}` (forme du jeton, 401, isolation, dossier gardé, `pip` et `npm` par la passerelle, tout le reste refusé). N'imprime aucun secret. |
| `deploy/atelier/README.md` | mode d'emploi court |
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
| Une installation `pip` / `npm` réussie sur Railway | **non** : la plateforme refuse le bac à sable dans un conteneur |
| Atelier en service pour un compte | **non** : `birds/envs/route.py` attend un registre `Workspaces.target(owner, project_key) -> (url, jeton)` ; `Fleet` en est la moitié Railway, le registre (table des machines, jeton dérivé, réveil, repli sur Calcul) n'est pas écrit |
| `Fleet` exécutée contre la vraie API | **non** (fausse API seulement) ; noms des opérations à confirmer au premier appel |
| Essai d'un bac à sable VM (WP-E5) | **non** : hors de ce lot (un seul service de test autorisé) |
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
