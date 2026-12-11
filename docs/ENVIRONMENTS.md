# Environnements et panneau Session

*11/12/2026. Demande : « où en es-tu des environnements cloud ? ». Décision d'architecture :
`docs/audit/2026-12-11/env-DECISION.md` (études : `env-bird-today.md`, `env-railway.md`, `env-panel-study.md`).
Ce document dit ce qui est livré, comment c'est fait, et ce qui reste — honnêtement marqué « pas construit ».*

Un **environnement** de Bird est une **politique enregistrée**, pas une machine : niveau de réseau, variables non
secrètes, script de préparation, limites. L'espace de travail est un cache jetable ; l'historique git du projet reste
la seule source de vérité. Le **panneau Session** montre, pour la conversation ouverte, où Bird travaille et ce qu'il
a produit.

Captures : `docs/screenshots/session-panel-2026-12-11/` (clair / sombre, 390 px / 1440 px, français / anglais).
Mesures : `docs/measures/session-panel-2026-12-11.md`.

## Ce que voit la personne (livré)

- **Une pastille « Session »** dans la barre du haut : un point d'état, le mot « Session » et un seul fait vivant,
  dans cet ordre : `2 tâches`, `+40 −2`, `3 livrables`. **Absente dans une conversation simple** (ni projet, ni
  livrable, ni tâche, ni travail en cours) : une réponse ordinaire en train de s'écrire ne la fait pas apparaître.
  Tant qu'elle est là, l'ancienne pastille « Livrables » s'efface ; sa liste reste ouverte depuis le panneau.
- **Le panneau**, six blocs, chacun avec un titre qui le replie et un résumé d'une ligne. Un bloc vide n'est pas
  dessiné.

| Bloc | Résumé | Contenu | D'où vient la donnée |
|---|---|---|---|
| **Environnement** | `Calcul · Prêt` | la phrase de lieu (« Ordinateur partagé, sans réseau »), le projet ou `propriétaire/dépôt`, la branche et « 2 versions non publiées », le réseau réellement appliqué, les outils que l'ordinateur distant déclare, « Aucune clé dans l'environnement : vos accès restent chez Bird. » | `POST /api/session/state` : la politique (`birds/envs/model.py`), la route (`birds/envs/route.py`), le `/healthz` du runner |
| **Contexte** | `≈ 38 %` | part de la fenêtre utilisée (barre + phrase), documents joints, fichiers lus par Bird avec « lu 2 fois », « Le début de la conversation est résumé » | l'événement `usage` et les étapes du tour, tenus par la page |
| **Connecteurs** | `2 connectés` | un connecteur par ligne avec son état en mots ; « Les connecteurs passent par Bird, pas par l'environnement. » | les connecteurs de ce navigateur, ou `GET /api/connectors` pour un compte (lu à l'ouverture du panneau) |
| **Livrables** | `3 fichiers` | du plus récent au plus ancien, cinq lignes puis « Afficher les fichiers précédents (6) » ; un clic ouvre le canevas ou ramène à l'échange ; « Ouvrir tous les livrables » | le canevas, les mails rédigés et les fichiers de la conversation (page) |
| **Modifications** | `+40 −2` | « Non publié · 2 versions · 3 fichiers », dernière version, total du projet, « Publié sur GitHub · en retard sur Bird » avec le lien « Voir sur GitHub » | le dépôt git du projet et sa marque de publication (`meta["github"]`, écrite par la carte « Publier ») |
| **Tâches en arrière-plan** | `1 en cours` | « Bird travaille · étape 7 », chaque commande lancée en fond : nom, durée qui s'écoule, état en mots (« terminée · code 0 », « échec · code 1 », « arrêtée »), ■ Arrêter | les cartes de console et les événements `bg_task` du tour (page) |

- **États dits honnêtement.** Aucun ordinateur distant configuré : « Calcul · Non configuré » et « Bird écrit et relit
  le code, mais ne l'exécute pas. » Ordinateur distant muet : « Indisponible » + « Réessayer ». Un runner qui déclare
  lui-même que ses programmes atteignent le réseau : « Réseau ouvert sur cet ordinateur », jamais « Sans réseau ».
  Écart inconnu avec GitHub : dit comme inconnu, jamais un nombre inventé. Fenêtre du modèle inconnue : « Part de la
  fenêtre non mesurée ».
- **Trois formes.** À partir de 1280 px : un rail de 320 px qui pousse la conversation. Entre 640 et 1279 px : un
  tiroir de 340 px sur le bord droit (Échap, clic à côté ou la pastille le ferment). Sous 640 px : une feuille basse
  à 90 % de la hauteur, modale (focus retenu, `aria-modal`), **un bloc ouvert à la fois**, cibles de 44 px au moins,
  pastille réduite à son point et un nombre.
- **Avec le canevas ouvert, le panneau ne recouvre jamais l'aperçu.** S'il y a la place de trois colonnes (1220 px
  à droite de la barre latérale : conversation 420, canevas 480, rail 320), le rail se range après le canevas et
  les trois se partagent la largeur (à 1440 px : conversation 458, canevas 662, panneau 320) ; la pastille se
  réduit à son nom et « + Outils » à son « + » pour que la barre et le champ tiennent. Sinon (1024 px, ou barre
  latérale ouverte) le tiroir se pose sur la conversation, contre le bord gauche du canevas, et suit la poignée
  de redimensionnement. Sur téléphone le canevas occupe tout l'écran : le panneau reste fermé dessous.
  Règle pure : `session-panel-data.js` `panelMode` ; placement : `session-panel.css` (`data-cv`, `order`).
- **Ouverture.** Le panneau s'ouvre seul une fois par conversation, sur grand écran, quand Bird se met à travailler
  sur un projet ; plus jamais après que la personne l'a fermé (préférence de l'appareil). **Jamais à côté d'un
  canevas ouvert** : il y est fermé par défaut, et un panneau qui s'était ouvert seul se referme quand le canevas
  s'ouvre (celui que la personne a ouvert reste et partage la largeur).
- **Accessibilité.** Chaque titre est un bouton `aria-expanded` / `aria-controls` ; chaque état a un mot et une icône,
  jamais la couleur seule ; `+N −M` est lu « N lignes ajoutées, M lignes retirées » ; une seule zone `aria-live` ;
  `prefers-reduced-motion` arrête les rotations ; jetons clair / sombre existants, aucune couleur nouvelle.
- **Jamais affiché** : fournisseur, région, taille de machine, mémoire, processeur, noms d'hôte, identifiants,
  jetons, noms d'image. Un test relit chaque charge utile et chaque libellé.

## Le modèle d'environnement (`birds/envs/model.py`)

```
Environment { id        "calcul" | "atelier" | "secure"            (personnalisés : plus tard)
              kind      shared | dedicated | secure                  qui exécute ; jamais un fournisseur ni une taille
              network   { level: none | packages | hosts, hosts: ≤ 10 noms DNS exacts, publics, en minuscules }
              variables ≤ 20, noms [A-Z_][A-Z0-9_]*, valeurs ≤ 500 caractères, non secrètes
              secrets   []   toujours vide : les clés restent chez Bird
              setup     script ≤ 4 000 caractères
              limits    venues du palier, non modifiables }
```

| Intégré | FR / EN | Exécute sur | Réseau | État |
|---|---|---|---|---|
| `calcul` | Calcul / Compute | l'ordinateur distant partagé d'aujourd'hui | aucun | **en service** (c'est le runner actuel) |
| `atelier` | Atelier / Workshop | un ordinateur isolé par compte + projet | aucun, puis paquets après accord | **modèle prêt, flotte pas construite** |
| `secure` | Hors ligne / Offline | rien | aucun, garanti par le système | mode sécurisé (`docs/SECURE_MODE.md`) |

- **Refusé à la validation** : joker (`*.exemple.com`), adresse IP sous toutes ses écritures (`10.0.0.1`,
  `2130706433`, `0x7f.1`, `[::1]`), port, schéma ou chemin, majuscules, nom à un seul label, réseau privé
  (`.local`, `.internal`…) ; variable dont le nom annonce une clé (`KEY`, `TOKEN`, `SECRET`, `PASSWORD`, `PASS`,
  `AUTH`) ou qui pilote le runner, Bird, un proxy ou la chaîne d'outils (`RUNNER_*`, `BIRD_*`, `PATH`, `LD_*`,
  `NPM_CONFIG_*`, `PIP_*`…) ; « Internet complet » n'existe pas.
- **Verrou de sécurité** : les paquets et les hôtes ne s'ouvrent que sur un environnement **dédié** (`atelier`).
  Sur un noyau partagé, le réseau reste fermé quoi qu'on demande, et un enregistrement ancien ou retouché qui dirait
  le contraire est relu comme « Calcul sans réseau ».
- **Où il vit** : les intégrés dans le code ; le choix d'un projet sous `meta["env"]` de ses métadonnées scellées
  (`codegit_store`), jamais dans un fichier de l'arbre, que l'agent peut écrire.
- **Qui le change** : la personne, par une **carte signée** — `model.prepare` (valide, résume, signe pour 10 minutes,
  liée au projet et à l'environnement tel qu'il est) puis `model.accept` / `model.save` (refuse une carte expirée,
  falsifiée, d'un autre projet, d'une autre action, ou préparée avant un autre changement ; revalide avec les règles
  du jour). **Le modèle n'a aucun outil qui modifie un environnement** : un README, une page web ou un résultat
  d'outil qui « demande » du réseau n'est pas une carte. La projection envoyée à la page (`model.public`) ne porte
  que les **noms** des variables, jamais une valeur.
- **Sélection** (`model.select`) : un fait du harnais, pas un mot-clé. Sans projet : Calcul. Projet + compte +
  Atelier ouvert : Atelier. Mode sécurisé : Hors ligne.

## La couture de routage (`birds/envs/route.py`)

L'adresse et le jeton du runner viennent d'un seul endroit. Aujourd'hui tout appel se résout vers le runner partagé
de `BIRD_RUNNER_URL` / `BIRD_RUNNER_TOKEN`, à l'octet près :

```python
from birds.envs import route
runner.execute(route.routed(cfg), code, session=route.legacy_session(cfg, ctx))   # = l'appel d'aujourd'hui
```

- `runner_for(cfg, env, owner=, project_key=, workspaces=)` → `Target(env, url, token, asked, fallback, net)`.
  Atelier sans espace de travail disponible : repli sur Calcul **sans paquets**, dit par `fallback`
  (`atelier_off` / `atelier_unavailable`) et affiché par le panneau.
- `routed(cfg, …)` : la même configuration avec `runner_url` / `runner_token` de la cible ; `repr` sans jeton.
- `session_for(secret, owner, project_key)` : dossier de travail dérivé de la clé du serveur (HKDF) : deux comptes
  n'obtiennent jamais le même, un identifiant connu du navigateur ne dérive rien seul.
- **Les appelants ne sont pas encore branchés** (`birds/web/codegit_tools.py`, `canvas_work.py`,
  `birds/harness/tools/…` lisent toujours `cfg.runner_url`) : ces fichiers sont en cours de réécriture ; le
  remplacement est mécanique (`cfg` → `route.routed(cfg, env, owner=…, project_key=…)`).

## L'instantané (`POST /api/session/state`, `birds/web/session_web.py`, `birds/envs/snapshot.py`)

Sans état, même origine, derrière le code d'accès et le limiteur ; la capacité du projet voyage dans le corps,
jamais dans une URL ; le projet d'une personne connectée ne s'ouvre que pour elle (règle de l'onglet Projet).

```
{project?, lang?, have?: {bloc: etag}}  →  {v: 1, generated_at, environment: {…, etag}, changes?: {…, etag}}
```

Un bloc dont l'etag est déjà tenu revient `{"etag": …, "same": true}` (149 octets au lieu de 1 134 pour un projet
inchangé). L'état du runner est lu sur son `/healthz` (60 s de cache, 15 s quand il ne répond pas) et réduit à des
mots : `ready` / `unavailable` / `not_configured`, outils (`python`, `commands`, `background`, `browser`), réseau
déclaré. La page ne demande l'instantané que lorsqu'il y a quelque chose à montrer : jamais dans une conversation
simple, puis à la fin de chaque tour et quand Bird enregistre une version.

## Interrupteurs

| Variable | Valeurs | Défaut | Effet |
|---|---|---|---|
| `BIRD_SESSION_PANEL` | `0` / `owner` / `1` | `1` | le panneau (`0` : route en 404, aucune pastille ; `owner` : comptes de `BIRD_ADMIN_EMAILS`) |
| `BIRD_ENVIRONMENTS` | `0` / `owner` / `1` | `0` | lit `meta["env"]` du projet (sinon l'intégré seul) |
| `BIRD_ATELIER` | `0` / `owner` / `1` | `0` | sélectionne « Atelier » pour un projet d'un compte — sans flotte, repli annoncé sur Calcul |

Lus dans `birds/envs/route.py` (`switch`). À déclarer aussi dans `birds/web/settings.py` quand ce fichier sera libre.

## Ce qui n'est PAS construit

| Sujet | État | Ce qu'il faut |
|---|---|---|
| **Atelier** (un ordinateur isolé par compte + projet, sur Railway) | pas construit ; rien n'a été créé ni modifié sur Railway | voir « Décisions du propriétaire » |
| Feuille de réglages de l'environnement (réseau, variables, script) | pas construite ; `static/env-settings.js` est un bouchon, les routes `/api/env/prepare` et `/save` n'existent pas (les fonctions `model.prepare` / `model.save` et leurs tests, oui) | lot WP-E9 |
| Tâches qui survivent au tour, arrêt d'une seule tâche, sortie paginée | pas construit : une tâche de fond s'arrête avec son tour ; ■ arrête le travail de Bird (et donc ses tâches) | registre des travaux + runner v11 (WP-E4, WP-E6) |
| Part exacte du contexte, répartition par catégorie, « Résumer maintenant » | estimée (moyenne des prompts du tour quand il a utilisé des outils, marquée « ≈ ») | la boucle doit émettre `usage.context = {used, window}` (WP-E7) |
| Suivi des pull requests (état, vérifications), « Marquer prête » | pas construit ; le panneau montre la publication connue de Bird et un lien | WP-E8 |
| Interrupteur « Utiliser dans cette conversation » par connecteur, « utilisé 2 fois » | pas construit | WP-E7 |
| Synchronisation à double sens, travail long serveur fermé, aperçus construits | pas construits | WP-E3, E4, E10 |
| Bird local par relais, panneau du mode sécurisé | le mode est annoncé par l'instantané (`mode`), rien de plus | WP-E11 |

## Décisions du propriétaire (rien n'avance sans elles)

1. **Railway : passer à une offre payante.** La période d'essai s'est terminée le **11/12/2026**. Sans offre payante
   (Hobby au minimum, avec une limite de dépense), les services s'arrêtent, runner compris ; Pro avant d'ouvrir
   Atelier à tous les comptes. Puis redéployer les services.
2. **Essai des bacs à sable (« spike »)** dans un projet Railway séparé et vide : démarrer le runner dans une VM,
   le joindre par son domaine HTTPS avec un jeton par bac, mesurer démarrage à froid, rangement après 30 minutes,
   reconstruction depuis l'historique. Tant que cet essai n'a pas eu lieu, tout ce qui concerne Atelier reste une
   conception, pas un fait.
3. **Région européenne** : le runner actuel est hébergé hors d'Europe. Vérifier qu'une région européenne accueille
   les bacs à sable ; sinon garder Atelier réservé au propriétaire, ou dire où l'exécution a lieu.
4. Les mots : « Session », « Calcul », « Atelier », « Hors ligne » ; l'accord pour retirer l'ancienne fenêtre
   « Livrables » (aujourd'hui conservée et ouverte depuis le panneau).
5. Qui reçoit Atelier (tous les comptes ou offres payantes), budgets de durée, scripts d'installation npm.

## Fichiers et tests

- `birds/envs/` : `model.py`, `route.py`, `snapshot.py`. `birds/web/session_web.py`.
- `birds/web/static/` : `session-panel.js` (le panneau), `session-panel-data.js` (pur : `view(snapshot, page)`),
  `session-panel-i18n.js`, `session-panel.css` ; bouchons `env-settings.js`, `canvas-vfs.js`.
- Branchements : une ligne dans `app.js` (`import("./session-panel.js")` après le premier écran), trois dans
  `server.py` (import, `session_web.register`, `session_panel` dans `/api/health`).
- Tests : `tests/test_envs_model.py`, `test_envs_route.py`, `test_envs_snapshot.py`, `test_session_panel_web.py`,
  `tests/js/session-panel.test.mjs`.
- Banc visuel : `scripts/session_panel_rig.py` (la vraie application, un vrai projet dans un dépôt jetable, un faux
  runner qui ne répond qu'à `/healthz`) et `scripts/session_panel_shots.cjs` (Chromium : captures et 70 contrôles).
