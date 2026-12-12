# Atelier : la machine privée d'un projet (essais Railway du 11/12/2026)

*Décision d'architecture : `docs/audit/2026-12-11/env-DECISION.md`. Modèle d'environnement et panneau Session :
`docs/ENVIRONMENTS.md`. Le runner : `docs/RUNNER.md`. Ce document dit ce qui existe pour la machine « Atelier », ce
qui a été prouvé sur Railway avec les sorties exactes, et ce qui ne l'est pas. Marques : **[V]** vérifié ce jour par un
**appel réel** (API Railway, commande dans la machine, test) · **[D]** lu seulement dans la documentation Railway ·
**[U]** non vérifié · **[O]** au propriétaire.*

## État au 11/12/2026, 23:30 UTC : prêt à brancher (machine dorée unique, réserve chaude, battement de cœur, accès)

| Sujet | État | Chiffres **[V]** |
|---|---|---|
| Machine dorée | (remplacé le 12/12/2026 par `bird-runner-v10-d5c6d8ae-toolbox`, voir la section suivante) **un seul** point de reprise sur Railway : `bird-runner-v10-35126aab-browser` (runner v10, `start.sh` corrigé et revu, **Chromium compris**) ; l'ancien `bird-runner-v10-73b191ec` (sans le correctif de `start.sh`) est supprimé | nom = hachage des fichiers actuels (`scripts/atelier_golden.py --chromium`) ; capturé seulement si le script de preuve **et** un vrai contrôle de page rendent `ok` |
| Chromium (`/v1/check-page`) dans l'Atelier | **tient** dans une machine de 4 Go : le runner annonce `"browser": true` ; contrôle d'une page à 360 et 1 280 px : `ok`, rendu, 0 erreur, 6,2 s | pendant le contrôle, mémoire disponible la plus basse 1 519 Mio sur 2 003 visibles ; pic du groupe de contrôle (`memory.peak`) 626 Mio |
| Mémoire réelle | une machine voit **la moitié** de sa taille au démarrage et grandit jusqu'à la taille demandée ; maximum de l'offre **8 Go** (au-delà : refus `at most 8 GB`) | 4 Go demandés : `memory.max` 3 999 997 952 o, `MemTotal` 2 003 Mio au démarrage, un programme a tenu **4 050 Mio** ; un bloc unique de 1 400 Mio passe, un de 2 500 Mio échoue (heuristique du noyau sur la mémoire visible) ; 1 / 2 / 8 Go : `MemTotal` 467 / 979 / 3 795 Mio |
| Réglage retenu | `BIRD_ATELIER_MEMORY_GB` = **4** (défaut) ; `RUNNER_MEM_MB` = **1 536** par processus, `RUNNER_CONCURRENCY` = 2, `/tmp` 128 Mo par exécution : au pire ≈ 3,3 Go < 4 Go, une exécution gourmande rencontre son propre plafond (`MemoryError`) avant que le noyau ne tue quoi que ce soit, et jamais le runner (≈ 40 Mo) | — |
| Réserve chaude (`BIRD_ATELIER_POOL`, défaut 2) | `lifecycle.Manager` : machines démarrées d'avance, runner prêt et contrôlé, attribuées à personne ; prise atomique en base ; jamais rendues ni réutilisées | **sans réserve : prête en 5,8 à 8,0 s** (3 essais par `Manager.ensure`) ; **avec réserve : prête en 1,0 à 1,6 s** (3 essais) ; remplir une place : 5,4 à 5,8 s |
| Battement de cœur | `Manager.keepalive(owner, projet)` (au plus un appel Railway par machine et par `keepalive_s` = 10 min pour 30 min d'inactivité, quel que soit le nombre d'appelants, processus compris) ; `Manager.heartbeat(...)` : bloc `with` qui bat en arrière-plan et ne lève jamais | 4 demandes juste après la prise d'une machine : **0** appel Railway (la prise vient d'en envoyer un) |
| Accès | comptes **connectés** seulement (`resolver.atelier_open`) : un visiteur sans compte reste en « Calcul », quelle que soit la valeur de `BIRD_ATELIER` ; 2 machines par compte, 40 en tout (réserve comprise) ; refus clairs `install_atelier_full_account` / `install_atelier_full_fleet` | — |
| Jeton d'une machine de la réserve | dérivé par le serveur de sa clé et du nonce de la ligne de réserve (`lifecycle.pool_token`), donné à la machine à sa création, **stocké nulle part** ; à la prise, la ligne du compte reçoit ce nonce et seul ce compte reçoit le jeton | par le domaine public : jeton du compte → **200**, autre jeton → **401** |
| Railway après les essais | 0 machine active ; 1 point de reprise | `sandboxes` : toutes `DESTROYED` |

Scripts de mesure : `scripts/atelier_pool_live.py` (réserve, avec / sans, jeton, battement, contrôle de page),
`scripts/atelier_memory.py` (mémoire par taille demandée), `scripts/atelier_golden.py` (machine dorée). Tests :
`tests/test_workshop_pool.py` (réserve, battement, accès, plafonds ; mémoire et contrat SQL), 174 tests de l'Atelier
passent.

## Exécuteur de l'agent sur la machine du projet, façon Qwen Code (12/12/2026)

> Propriétaire : « reprend qwen code ! », « dans les sandbox Bird doit pouvoir faire plein de choses ».

Plan : `docs/audit/2026-12-11/qwencode-atelier-PLAN.md` (lots P3, P5a, P6 et la boîte à outils). Rien n'est branché
dans le chat : tout passe par `Workspace` et `agent_tools.atelier_tools`, prêts pour le câblage (P7, voir la fin).

| Sujet | État | Chiffres **[V]** |
|---|---|---|
| Machine dorée **avec boîte à outils** | **un seul** point de reprise : `bird-runner-v10-d5c6d8ae-toolbox` (`scripts/atelier_golden.py --toolbox`) ; l'ancien `bird-runner-v10-35126aab-browser` est supprimé | 16 preuves depuis une vraie session, sous les limites d'une personne : **16/16** à la construction, **16/16 à nouveau sur une machine restaurée** de ce point (27,1 s ; mémoire disponible la plus basse 1 476 Mio, pic 1 969 Mio) ; machine restaurée prête en **2,4 s** ; disque 6 941 Mo utilisés sur 29 665 |
| Exécuteur (`birds/workshop/workspace.py`) | la machine du projet comme exécutant : prise dans la réserve au premier appel, battement de cœur autour de chaque appel, copie du projet synchronisée avec git, tâches de fond, aperçu d'un serveur de dev, capture, conversion ; machine perdue = la commande suivante en prépare une autre | parcours réels ci-dessous : **15/15** puis **22/22 étapes** (passage étendu), 0 machine laissée |
| Outils de l'agent (`birds/workshop/agent_tools.py`) | deux bras mesurables (`BIRD_WORK_TOOLSET`) : `qwen` (noms et arguments de Qwen Code) et `project` (outils `project_*` d'aujourd'hui, défaut) | schémas : `qwen` 14 outils, 7 939 caractères ≈ **1 984 jetons** ; `project` 15 outils, 9 025 ≈ 2 256 ; outils de travail d'aujourd'hui 6 313 ≈ 1 578 |
| Synchronisation (`birds/envs/sync.py`) | git reste la vérité ; envoi des seuls changements, récolte d'une commande = **un** commit « Commande : `…` » | parcours réel : 4 envois (2 complets, 37 549 octets en tout), 3 récoltes, 3 commits |
| Console et vue de travail | `terminal-data.js`, `work-data.js`, `work-view.js` connaissent les nouveaux noms ; la capture arrive dans la carte de la console (images du résultat de l'outil, jamais du texte du modèle) | carte regardée en clair / sombre, 360 et 1 280 px, FR / EN : 0 débordement, 0 erreur de page, 0 requête tierce |

### Boîte à outils (image dorée)

`deploy/atelier/toolbox/` : `install.sh` (une fois, en root, par le script de la machine dorée), `check.py` (les 16
preuves, chacune une vraie tâche jugée sur ce que la session a écrit ou imprimé), `manifest.py`
(`/opt/bird-atelier/toolbox.json`, lu par `Workspace.facts`), et les commandes de Bird :

- `bird-new vite-react [dossier]` : un projet Vite + React prêt sans réseau (`node_modules` déjà installés) ;
- `bird-shot <url> <png>` : la page dans Chromium sans écran (largeur, hauteur, sombre, page entière), avec statut HTTP,
  titre, débordement horizontal et erreurs de la page ;
- `bird-convert <entrée> <sortie>` : LibreOffice, pandoc, ImageMagick ou ffmpeg selon les extensions ;
- `bird-postgres run | wait | psql` : un PostgreSQL à la demande, dans la session, en tâche de fond.

Versions (manifeste de la machine restaurée) : Python 3.14.4 ; pandas 3.1.2, numpy 2.5.5, scipy 1.18.1,
scikit-learn 1.10.0, matplotlib 3.11.2, plotly 7.2.0, polars 2.2.0, duckdb 2.0.1, pyarrow 26.0.1, openpyxl 3.1.5,
python-docx 1.2.0, python-pptx 1.0.2, reportlab 5.1.3, pillow 13.0.0, psycopg 3.3.10, SQLAlchemy 2.1.10, ipykernel
7.4.0, nbconvert 7.18.0, Playwright 1.63.0 ; Node.js 22.22.1, npm 9.2.0, pnpm 12.29.0 ; git 2.53.0, SQLite 3.46.1,
PostgreSQL 18.7, LibreOffice 26.2.7.3, pandoc 3.7.0.2, ffmpeg 8.0.1, ImageMagick 7.1.2, gcc 15.2.0, jq 1.8.1,
ripgrep 15.1.0, Chromium 153 (sans écran, celui du contrôle de page du runner).

**Écarté, et pourquoi** : TeX Live (1 à 4 Go ; un PDF passe par HTML puis LibreOffice), l'interface JupyterLab (personne
ne l'ouvrirait : le noyau et `nbconvert` exécutent les carnets), Docker (pas de conteneur dans la prison du runner),
PyTorch / TensorFlow (plusieurs Go pour un usage rare ; non essayés par la passerelle), Chrome complet (le Chromium sans
écran suffit), un PostgreSQL toujours lancé (mémoire prise pour rien : `bird-postgres` à la demande), Node.js 24 (la
version 22 du système, encore maintenue, est celle que les sessions trouvent ; npm 9.2.0 est celui du système).

**Cinq pièges trouvés en le prouvant** (chacun corrigé, puis prouvé à nouveau) :

1. le shell root de l'image met d'autres Python et Node.js en tête (`mise`) : les paquets installés là étaient
   invisibles des sessions (7/16) → `install.sh` n'utilise que `/usr/bin/python3` et `/usr/bin/npm` ;
2. le plafond mémoire d'une session (`RLIMIT_DATA`, 1 536 Mio par processus) compte l'espace **réservé** : pyarrow en
   réserve 1 Gio dès que pandas tient une colonne de texte ; avec numpy, scikit-learn et polars, le processus était à
   **1 470 Mio** avant DuckDB (lu sur la machine), qui échouait (« Allocation failure », à trois constructions) →
   `bird-atelier.pth` règle l'allocateur du système pour pyarrow dans chaque Python (en local, au même point :
   1 362 Mio sans le réglage, **330 Mio** avec ; sous 1 536 Mio, DuckDB échoue sans, passe avec) ; la preuve vérifie
   maintenant ce réglage et que le processus reste sous la moitié du plafond ;
3. `cp -a` d'un modèle échouait (propriétaire non conservable dans l'espace de noms) → `cp -R --preserve=mode,timestamps` ;
   et ces fichiers datés de 1970 faisaient échouer **en silence** toute récolte suivante (un ZIP ne tient rien avant
   1980) → la récolte les range à 1980, et une récolte qui échoue est dite au modèle (« could not be saved ») ;
4. `cmd > fichier > journal` envoie tout au journal : les lignes des étapes n'étaient jamais lues → le script de la
   machine dorée met chaque commande dans son propre groupe ;
5. capturer une machine de 7 Go dépasse les 120 s d'un appel : le point de reprise était bien créé → le script attend
   600 s puis relit la liste avant de conclure.

### Outils de l'agent → la machine

| Outil (bras `qwen`) | Équivalent `project` | Ce qui s'exécute |
|---|---|---|
| `run_shell_command` {command, timeout ms, is_background, directory, description} | `project_run` | `/v1/exec` (sortie en flux) dans `project/<directory>` : envoi des changements, commande, récolte ; en fond : `/v1/bg start`, puis `/v1/exec` **joint** à la tâche |
| `project_output` {id `r…` ou `b…`, offset, wait_s} | `project_output` | sortie coupée gardée par le serveur (`r…`), ou `/v1/bg read` d'une tâche de fond (`b…`) |
| `task_stop` {task_id} | `project_stop` | `/v1/bg stop`, puis récolte de ce que la tâche a écrit |
| `read_file`, `write_file`, `edit` (texte exact + numéro de ligne), `glob`, `grep_search`, `list_directory`, `todo_write`, `project_diff`, `project_undo` | `project_read`, `project_write`, `project_edit`, `project_files`, `project_search`… | **le git de Bird**, sans machine |
| `screenshot_page` {url `http://127.0.0.1:PORT/…` ou path, width, height, full_page, dark} | idem | `bird-shot` dans la session (joint au serveur qui tourne, ou un fichier du projet servi le temps de la capture) ; PNG relu, sa largeur vérifiée, l'image dans la carte |
| `convert_document` {source, output} | idem | `bird-convert`, puis récolte ; les octets vérifiés (`%PDF-`, ZIP d'Office…) |
| installer | idem | `pip install` / `npm install` dans la commande : PyPI et npm seulement, par la passerelle du runner |

Garde-fous repris de Qwen Code (`birds/workshop/shellguard.py`, Apache-2.0), avant toute machine : `&` final, `sleep`
de 2 s ou plus, `pkill` / `killall` en position de commande, installation en fond → refusés avec la bonne façon de
faire ; une commande lente reçoit un conseil (au-delà de max(1 s, délai / 2)) ; une sortie de plus de 30 000
caractères garde son premier cinquième et ses quatre derniers.

**Aperçu d'un serveur de dev** : la session n'a pas d'interface réseau ; le serveur n'est jamais exposé. Bird le lit
par le runner, au domaine public de la machine, dans une commande jointe à la tâche (`Workspace.fetch`).

### Synchronisation de `/work` avec git

- **Quand** : avant chaque commande, la machine reçoit seulement ce qui a changé dans git depuis sa copie (tout, la
  première fois ou sur une machine neuve ; code 97 si sa copie n'est pas celle attendue, et tout est renvoyé une fois) ;
  après chaque commande, ce qu'elle a créé, changé ou supprimé dans `project/` revient comme **un** commit
  « Commande : `…` ».
- **Ce qui ne va jamais dans git** : `node_modules`, `.venv`, `dist`, caches (liste commune aux deux côtés, plus le
  `.gitignore`), liens, fichiers de plus de 2 Mo ; ils sont listés « sur la machine seulement ».
- **Conflits** : la version déjà dans git gagne (modification du modèle, commit de la personne) ; celle de la machine
  part sur une branche `bird/machine/<n>`, et le résultat le dit.
- **Perte de la machine** : rien n'est perdu de ce que git a reçu ; la commande suivante prépare une autre machine et
  y renvoie tout le projet (parcours réel : `README.md`, `README.pdf`, `app/`, `app.py`, `result.txt` revenus).
- **Confiance** : le serveur revérifie chaque chemin et réhache chaque fichier que la machine envoie.

### Parcours réel du 12/12/2026 (`scripts/atelier_agent_live.py`)

Par le code de Bird seulement (réserve de 1, prise, `Workspace`, bras `qwen`, projet dans le git de Bird). Cette
session ne joint pas `*.up.railway.app` : chaque appel au runner part **de la machine** vers son propre domaine public
(une commande Railway par appel, ≈ 2,5 s chacune) ; en service, le serveur de Bird l'appelle directement.

| Étape | Résultat |
|---|---|
| réserve remplie, puis prise au premier appel | prête en 4,8 s ; prise **0,9 s**, machine de la réserve |
| 16 preuves de la boîte à outils sur cette machine | **16/16** en 27,1 s |
| `write_file app.py` → `pip install humanize` → `python3 app.py \| tee result.txt` | code 0 ; `1,234,567` ; `result.txt` commité |
| `bird-new vite-react app` | 7 fichiers commités (sans `node_modules`) |
| `npm run dev -- --port 5173` en fond, lu par le domaine public | **200**, `<div id="root">`, 24 ms |
| `screenshot_page` à 360 px | PNG 360 × 740, 11 414 octets ; titre « Projet Bird », 0 débordement, 0 erreur |
| `task_stop`, puis `convert_document README.md → README.pdf` | PDF de 27 517 octets (`%PDF-`), commité |
| machine détruite sous le projet | 1ʳᵉ commande : refus clair « down » (fichiers en sûreté dans l'historique) ; 2ᵉ : nouvelle machine, projet renvoyé en entier |
| fin | 5 commits (`Importe`, `Écrire app.py`, 3 « Commande : … ») ; **0 machine de l'essai restante** |

**Second passage, étendu (12/12/2026, 01:04–01:08 UTC) : 22/22 étapes, 3 min 49 s, même point de reprise.**

| Étape | Résultat |
|---|---|
| réserve remplie, prise au premier appel | prête en 5,4 s ; prise **1,1 s**, machine de la réserve ; 16 preuves de la boîte à outils **16/16** en 32,2 s (mémoire disponible la plus basse 1 492 Mio, pic 1 875 Mio) |
| `write_file` → `read_file` → `edit` avec numéro de ligne (la 2ᵉ de deux lignes égales) → `grep_search` | seule la ligne 3 changée (`intcomma` → `intword`), retrouvée par `grep_search` (`app.py:3`) |
| `pip install humanize` puis `python3 app.py \| tee result.txt` | code 0 en 6,9 s ; sortie `1,234,567` / `1.2 million` ; `result.txt` commité |
| `bird-new vite-react app`, `npm run dev -- --port 5173` en fond, liste des tâches du tour | 7 fichiers commités ; « 1 running », dossier `project/app` |
| page du serveur de dev lue par le domaine public de la machine | **200**, `<div id="root">`, 38 ms |
| `screenshot_page` à 360 px, puis `task_stop` | PNG 360 × 740, 11 414 octets, 0 débordement, 0 erreur de page |
| commande longue au premier plan (70 s, une ligne toutes les 5 s) | code 0 en 73,5 s ; **1 battement de cœur pendant la commande** (`keepalive_s` 60 s pour l'essai), 17 morceaux de sortie reçus par la console, conseil « commande lente » donné |
| flux du runner chronométré dans la machine | morceaux reçus à 0,12 / 1,08 / 2,09 / 3,09 s (pendant la commande, pas à la fin) |
| jeton d'un autre compte sur le runner de la machine | **401** ; le sien : 200 |
| `convert_document README.md → README.pdf` | 27 517 octets, `%PDF-`, commité |
| machine détruite sous le projet | 1ʳᵉ commande : refus clair « down » ; 2ᵉ : nouvelle machine, projet renvoyé en entier (`README.pdf`, `app/`, `app.py`, `result.txt`) |
| fin | 6 commits (`Importe`, `Écrire app.py`, `Modifier app.py`, 3 « Commande : … ») ; synchro : 4 envois (2 complets, 37 579 octets), 3 récoltes ; Railway : 2 créations, 5 battements, 2 destructions ; **0 machine de l'essai restante** |

Tests : `tests/test_envs_sync.py` (11), `tests/test_workshop_workspace.py` (15, réponses enregistrées et vrai runner
local), `tests/test_atelier_tools.py` (30), `tests/js/atelier-tools.test.mjs` (3).

### Reste à faire

- **Câblage (P7)** : `birds/web/codegit_tools.py`, `birds/web/canvas_work.py`, `birds/web/server.py` (fichiers d'autres
  lots) doivent appeler `agent_tools.atelier_tools(...)` quand le résolveur donne « atelier » ; la boucle
  (`birds/canvas/work.py`, P8) lit les noms `project_*` pour sa fin de tour : le bras `qwen` reste pour la mesure A/B
  jusque-là.
- **Aperçu pour la personne** : une route du serveur qui sert la page du serveur de dev par `Workspace.fetch` (CSP
  stricte) ; aujourd'hui seuls le modèle et la capture la voient.
- `request_environment` (demander une machine plus grande) et la cascade de correspondance des modifications (P4).
- Prochaine image : dates réelles dans les modèles (`bird-new` copie aujourd'hui des fichiers de 1970, sans effet).
- **Internet dans les machines** (décision du propriétaire du 12/12, « laisse accès à internet à la machine ») : les
  parcours ci-dessus ont été faits avec la passerelle « registres seulement » du point de reprise actuel. L'ouverture
  (réseaux internes, adresse de métadonnées et ports d'envoi de mail fermés), l'interrupteur « Accès à internet » par
  machine et les interrupteurs admin restent à faire, avec la boîte à outils v2 et le paquet 2. Les outils de l'agent
  sont prêts : la description des commandes suit le réseau de la politique (`atelier_tools(..., network="open")`) et
  le bloc d'environnement celui que le runner annonce (`/healthz` `network`), jamais « registres seulement » à tort.

## Résultat du 11/12/2026, 21:50 UTC : l'Atelier fonctionne sur les bacs à sable Railway

- **Une vraie machine Atelier a tourné** : un bac à sable Railway (« Sandbox », une machine virtuelle) en
  **Europe (`europe-west4-drams3a`, Pays-Bas)**, avec Bird Runner v10 et le profil Atelier. Le script de preuve
  (`deploy/atelier/selftest.py`), joué **dans la machine contre son propre domaine public HTTPS**, rend `"ok": true` :
  espaces de noms utilisateur acceptés (le runner ne dit pas « REFUSING »), réseau isolé, sessions séparées, 401 sans
  jeton et avec un mauvais jeton, `pip install humanize` et `npm install is-odd` par la passerelle, `example.com`
  refusé, connexion directe refusée **[V]**.
- **Machine dorée** (remplacée à 22:18 UTC, voir l'état ci-dessus) : un point de reprise (« checkpoint ») `bird-runner-v10-73b191ec`, construit et prouvé par
  `scripts/atelier_golden.py` **au travers du pilote de Bird** (80 s). Une machine neuve en repart prête en **4 à 6 s**
  **[V]**. C'est la seule ressource laissée sur Railway.
- **Le pilote correspond à la réalité** : `birds/workshop/railway.py` utilise les noms confirmés par introspection
  GraphQL et par appel réel ; `Manager.ensure` a été joué de bout en bout contre Railway (`tests/test_workshop_railway_live.py`,
  `BIRD_ATELIER_LIVE=1`) : prête en 5,4 s, perdue (comme à l'expiration), recréée prête en 5,8 s, rangée **[V]**.
- **Deux surprises mesurées** : (1) le trafic HTTPS vers le domaine public **ne repousse pas** l'arrêt pour
  inactivité ; seuls une commande ou `sandboxHeartbeat` le font ; (2) la taille demandée (`memoryGB: 2`) **n'est pas
  visible d'emblée** : la machine voit environ 1 Go et une allocation de 1,5 Go d'un bloc échoue (`MemoryError`) **[V]**.
  Expliqué à 23:00 UTC : la machine démarre avec la moitié de sa taille et grandit à l'usage jusqu'à la taille
  demandée (voir l'état ci-dessus).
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
| taille | `resources: {cpu: 2, memoryGB: N}` : `memory.max` = N Go ; `MemTotal` au démarrage ≈ N/2 (467 / 979 / 2 003 / 3 795 Mio pour 1 / 2 / 4 / 8 Go) puis la mémoire est ajoutée à l'usage : un programme a tenu 950 Mio (1 Go), 1 800 à 1 950 (2 Go), 4 050 (4 Go) ; au-delà de 8 Go ou 8 vCPU : refus **[V]** |
| réserve chaude | prise d'une machine prête : **1,0 à 1,6 s** jusqu'à « prête » (un battement + un `/healthz`) ; sans réserve, par `Manager.ensure` depuis le point de reprise avec Chromium : 5,8 à 8,0 s ; remplir une place : 5,4 à 5,8 s **[V]** |
| contrôle de page dans l'Atelier | `ok`, 6,2 s, mémoire disponible la plus basse 1 519 Mio (4 Go demandés), pic 626 Mio **[V]** |

### Ce que le pilote a changé (`birds/workshop/railway.py`, `lifecycle.py`)

- noms confirmés : `variables` (pas `env`), `template: {name}` pour repartir d'un point de reprise (pas `checkpoint`),
  région seulement sans point de reprise (sinon erreur **[D]**), `sandboxDestroy … { id status }`, `null` = disparue,
  « is destroyed » = disparue ;
- `keepalive` = `sandboxHeartbeat` (plus une commande `true`) ; `start` = `sandboxExec` de `/opt/bird-atelier/start.sh`
  (30 s au plus), un code de sortie non nul est une erreur ; transport des commandes `graphql` par défaut (seul prouvé),
  `http` (passerelle port 2226) en option ;
- `memoryGB` **4** par défaut (`BIRD_ATELIER_MEMORY_GB`, 1 à 8 : le maximum de l'offre ; facturé à l'usage) ; région par défaut `europe-west4-drams3a`
  (`BIRD_ATELIER_REGION`) ;
- `lifecycle.serving` exige `sessions == "separated"` (le silence ne vaut plus « séparé ») ; `Manager.keepalive_s` est
  ramené au tiers du délai d'inactivité, puisque le trafic ne repousse pas l'arrêt.

## Réserve chaude (« elles peuvent être déjà lancées en attente »)

- **Ce qu'elle est** : `BIRD_ATELIER_POOL` machines (défaut 2, de 0 à 10 ; `0` la coupe et la vide) démarrées depuis
  la machine dorée, runner lancé et `/healthz` contrôlé (`ready`, réseau isolé, sessions séparées) avec **leur**
  jeton, attribuées à **personne** (table `bird.environment_pool`, migration `0023_environment_pool.sql`). Nom d'une
  machine de réserve : `bird-pool-<8 hex du nonce>` (ni compte ni projet).
- **Prise** : `ensure(compte, projet)` appelle `machine_claim` avec `pool: true` ; dans **la même instruction**, sous
  le même verrou que les plafonds, la plus ancienne machine prête de la réserve, de la même politique et assez jeune,
  est retirée de la réserve et posée dans la ligne du compte avec son nonce. Puis un battement (le minuteur
  d'inactivité de Railway repart pour toute la durée du compte, et un battement sur une machine détruite échoue : il
  prouve qu'elle est là) et un `/healthz` avec son jeton : « prête ». Si quelque chose cloche, la machine est détruite
  et une machine neuve est faite comme sans réserve. Une politique autre que celle de la réserve (Atelier intégré :
  paquets npm et PyPI) ne prend jamais une machine de la réserve.
- **Jeton** : dérivé (`pool_token` = HKDF(clé du serveur, « pool-token » + nonce)), donné à la machine à sa
  création, stocké nulle part ; un vidage de la base n'ouvre rien. Une fois prise, la ligne du compte garde le nonce
  (`pool`) et seul ce compte reçoit le jeton (mesuré : autre jeton → 401).
- **Jamais rendue, jamais réutilisée** : une machine prise est détruite quand son compte la range (`sleep`, `reap`,
  `destroy`, `destroy_account`) ; aucune opération ne remet une ligne de compte dans la réserve.
- **Renouvellement** : `reap()` puis `refill()` retire les machines de réserve plus vieilles que `pool_max_age_s`
  (25 min pour 30 min d'inactivité : une machine prise garde 5 min au moins pour son premier battement), celles
  restées « en préparation », celles d'une autre politique, puis remplit dans la limite de la flotte.
- **Plafond** : la réserve compte dans les 40 machines ; flotte pleine → une machine de réserve cède sa place à une
  personne (`_shrink_pool`).
- **Retrait sans course (revue du 11/12/2026)** : retirer une machine de la réserve (`refill`, `_shrink_pool`)
  supprime **d'abord** sa ligne (`pool_delete` dit si c'est cet appel qui l'a retirée), **puis** détruit la machine.
  Avant, l'ordre inverse pouvait détruire une machine qu'un compte venait de prendre entre la lecture de la réserve et
  le retrait (flotte pleine, deux comptes en même temps). Une machine créée mais non inscrite (base injoignable) est
  détruite aussitôt. Si Railway refuse une destruction, la machine n'a plus de ligne mais n'a jamais reçu de
  battement : son délai d'inactivité l'emporte en 30 min au plus. Tests : `tests/test_workshop_pool.py` (« review »),
  dont une rafale de 20 comptes puis une heure de travail : 92 puis 154 appels Railway, pour 1 000 permis par heure.
- **Ordre des migrations** : rejouer `0022` **seule** après `0023` recréerait la fonction sans la réserve ; toujours
  rejouer les deux, dans l'ordre (vérifié deux fois de suite sur un Postgres jetable).
- **Pas de battement pour une machine qui attend (choix)** : une machine de réserve est créée avec le délai
  d'inactivité du compte (30 min) et remplacée toutes les 25 min : ≈ 7 appels d'API par machine et par 25 min
  (création, 3-4 lectures d'état, démarrage, destruction), soit ≈ 34 appels par heure pour 2 machines sur 1 000
  permis. La battre plutôt que la remplacer économiserait ≈ 20 appels par heure mais la garderait **sans limite** si
  le ramasseur s'arrêtait ; ainsi, si `reap()` ne tourne plus, Railway détruit toute la réserve en 30 min : elle ne
  peut jamais facturer plus longtemps seule. Avec 1,0-1,6 s contre 5,8-8,0 s, la réserve fait gagner ≈ 5-6 s au
  premier usage d'un projet.
- **Coût** : facturation à l'usage réel (mémoire et processeur) ; une machine de réserve au repos tient ≈ 0,26 Go
  (mesuré : `MemTotal` 2 003 Mio, disponible 1 744 Mio au démarrage) et ≈ 0 de processeur. Au tarif des machines
  virtuelles (20 $ par Go-mois, 40 $ par vCPU-mois **[D]**) : ≈ 5 $ par mois et par machine de réserve, ≈ 10 $ par mois
  pour 2 ; la facture réelle d'une machine au repos reste à lire sur Railway **[U]**.

## Battement de cœur (commandes longues, tâches de fond)

Le trafic vers le domaine d'une machine **ne repousse pas** son arrêt (mesuré) : pendant un `/v1/exec` long ou une
tâche `/v1/bg`, le serveur doit battre.

- `Manager.keepalive(owner, projet) -> bool` : un battement (`sandboxHeartbeat`, 0,15 s) si aucun n'a été envoyé
  depuis `keepalive_s` (défaut 10 min, toujours ≤ un tiers du délai d'inactivité), par ce processus ou par un autre
  (la ligne garde `kept_at`) ; au plus un appel Railway par machine et par période, quel que soit le nombre
  d'appelants. `False` : pas de machine prête, ou Railway dit qu'elle n'est plus là. Ne lève jamais.
- `with atelier.heartbeat(owner, projet): runner.execute(...)` : un fil d'arrière-plan (démon) demande `keepalive`
  toutes les `keepalive_s / 6` (60 s au plus) jusqu'à la fin du bloc ; il s'arrête en moins d'une seconde, ne tient
  aucun verrou pendant qu'il attend, n'interrompt jamais la commande.
- Pour `/v1/bg` (serveur de développement qui dure plus que le tour) : chaque appel `status` / `logs` du harnais
  passe par `keepalive` ; une tâche de fond que personne ne regarde laisse la machine s'arrêter après le délai
  d'inactivité, c'est voulu (coût borné).

## Reste à brancher (rien n'est branché ; derrière `BIRD_ATELIER`, `docs/ENVIRONMENTS-POLICY.md` § 7)

Les fichiers marqués « occupé » sont en cours de réécriture par d'autres lots : **ne pas les modifier avant leur fin**.

1. `birds/web/server.py`, avant `session_web.register(app, s, …)` (l. 2690) : `atelier = workshop.build(s)` ;
   passer `workspaces=atelier.registry() if atelier else None`.
2. `birds/web/session_web.py`, route de l'instantané : `store.list_policies`, `policy.pick(…, atelier=resolver.atelier_open(owner, is_owner=…))`,
   `facts.session_facts(resolution)` dans le bloc `environment`.
3. **(occupé)** `birds/web/codegit_tools.py`, `upload` (l. 969) et `run_command` (l. 986 ; et celle de la l. 164) :
   `res = resolver.resolve(cfg, owner=…, project_key=…, policy=…, needs=Needs.of_command(command), manager=atelier,
   atelier_open=resolver.atelier_open(owner, is_owner=…))` avant `runner.put_file` / `runner.execute` ; refus rendu par
   `res.refusal.tool_result(lang)` ; sinon `res.routed(cfg)` et session par `route.session_for` ; si
   `res.level == "atelier"` : `with atelier.heartbeat(owner, project_key): runner.execute(...)`.
4. **(occupé)** `birds/harness/tools/actions.py`, `_runner_run` (l. 523) : refus `install_needs_project` sans projet ;
   même `heartbeat` autour de l'exécution.
5. **(occupé)** `birds/harness/runner.py`, `background(cfg, session, action, …)` (l. 246) : l'appelant ajoute
   `atelier.keepalive(owner, projet)` à chaque `start` / `status` / `logs` d'une tâche de fond dans l'Atelier.
6. `birds/web/accounts.py`, `delete` (l. 515) : `atelier.destroy_account(f"user:{uid}")` **avant** `bird_forget`.
7. **`reap()` planifié toutes les 5 minutes** : une route interne `POST /internal/atelier/reap` (dans `server.py`),
   protégée par `Authorization: Bearer $CRON_SECRET`, qui appelle `atelier.reap()` (range l'inactif **et** remplit la
   réserve ; ≤ 40 s) ; et dans `vercel.json` : `"crons": [{"path": "/internal/atelier/reap", "schedule": "*/5 * * * *"}]`
   (une planification à la minute demande l'offre Pro de Vercel **[D]** ; à défaut, une tâche quotidienne + le rangement
   fait par `ensure` quand un plafond est plein + l'arrêt pour inactivité de Railway, second filet). Sans cette tâche,
   la réserve ne se remplit jamais (seul `reap()` / `refill()` la remplit).
8. `birds/web/settings.py` : déclarer les variables ci-dessous ; `docs/MIGRATIONS_PENDING.md` : `0022` puis `0023`.
9. Routes d'écriture des politiques (carte signée) — le modèle n'a aucun outil qui en écrit une.
10. Synchronisation (WP-E3) : **écrite** le 12/12/2026 (`birds/envs/sync.py`, utilisée par `birds/workshop/workspace.py`) ;
    reste à passer par `Workspace` dans les outils branchés (point 3).
11. Ouverture : `BIRD_ATELIER=owner` d'abord (le propriétaire), puis `1` = **tous les comptes connectés** (décision du
    propriétaire), jamais les visiteurs sans compte.

**Variables Vercel (noms seulement)** : `BIRD_ATELIER` (`0` → `owner` → `1`), `BIRD_ATELIER_RAILWAY_TOKEN` (jeton du
projet `bird-atelier`, environnement `sandboxes` — posé par le propriétaire), `BIRD_ATELIER_RAILWAY_ENVIRONMENT`
(`7c63619a-f7e4-4c9e-8883-63dd4fafd923`), `BIRD_ATELIER_CHECKPOINT` (**`bird-runner-v10-d5c6d8ae-toolbox`** depuis le 12/12/2026),
`CRON_SECRET` (tâche planifiée), et au besoin `BIRD_ATELIER_POOL` (2), `BIRD_ATELIER_MEMORY_GB` (4),
`BIRD_ATELIER_CAP` (2), `BIRD_ATELIER_FLEET_CAP` (40), `BIRD_ATELIER_IDLE_MIN` (30), `BIRD_ATELIER_REGION`. Les
variables Supabase existantes servent au registre des machines.

**Migrations** : `0022_environments.sql` puis `0023_environment_pool.sql` (réserve : table `bird.environment_pool`,
colonne `pool` des machines, fonction `bird_environments` recréée en entier avec `pool_list` / `pool_add` /
`pool_update` / `pool_delete` et la prise atomique). Rejouables, sécurité au niveau des lignes activée sans
politique, fonction exécutable par `service_role` seulement, **aucun secret stocké**. Non appliquées.

**Ce qui reste sur Railway** (12/12/2026) : le seul point de reprise `bird-runner-v10-d5c6d8ae-toolbox` (boîte
à outils comprise ; `bird-runner-v10-35126aab-browser` supprimé) ; **aucune
machine active** (toutes `DESTROYED`, vérifié après chaque essai). Coût du stockage d'un point de reprise : **[U]**.

**À décider [O]** : poser une limite de dépense sur l'espace de travail Railway ; l'offre Vercel pour la tâche toutes
les 5 minutes ; reconstruire le point de reprise à chaque version du runner
(`scripts/atelier_golden.py --chromium --prune`, puis mettre à jour `BIRD_ATELIER_CHECKPOINT`) ; au-delà de 50
machines par environnement (plafond de l'offre), offre Pro ou second environnement.

## Ce qui existe (fichiers)

| Fichier | Rôle |
|---|---|
| `deploy/atelier/atelier.py` | le profil (`variables()`, `settings()`, `START_COMMAND`), le nom d'une machine (`machine_name`, dérivé d'une clé opaque : ni compte ni projet), et `Fleet` : créer / lire l'état / arrêter / relancer / supprimer une machine par l'API publique de Railway. Bibliothèque standard seule. Aucun jeton dans un plan, un `repr` ou une erreur. |
| `deploy/atelier/selftest.py` | la preuve : parle à une machine par son contrat et imprime **une** ligne `ATELIER-SELFTEST {json}` (forme du jeton, 401, isolation, dossier gardé, `pip` et `npm` par la passerelle, tout le reste refusé). N'imprime aucun secret. |
| `deploy/atelier/README.md` | mode d'emploi court |
| `deploy/atelier/start.sh` | dans la machine dorée : règle du noyau (seul root sort par `eth0`) puis runner détaché ; une commande par démarrage |
| `scripts/atelier_golden.py` | construit, prouve (script de preuve `ok`, et avec `--chromium` un vrai contrôle de page) et capture la machine dorée, au travers du pilote ; `--prune` supprime les autres points de reprise |
| `scripts/atelier_pool_live.py` | mesure sur Railway, par `Manager` : prête sans réserve / avec réserve, jeton d'une machine prise (200 / 401), battements, contrôle de page et mémoire ; détruit tout |
| `scripts/atelier_memory.py` | mémoire réelle par taille demandée (création nue, lecture, allocation, croissance), puis destruction |
| `deploy/supabase/migrations/0023_environment_pool.sql` | la réserve chaude en base (prise atomique, plafond de flotte qui compte la réserve) |
| `tests/test_workshop_pool.py` | réserve, battement de cœur, accès (comptes connectés), plafonds et refus ; contrat du magasin en mémoire et sur la vraie fonction SQL (`BIRD_TEST_PG`) ; battement sur réponses Railway enregistrées |
| `birds/workshop/railway.py` | le pilote des bacs à sable (noms confirmés) ; `lifecycle.py` : création, état, garde en vie, rangement |
| `tests/test_workshop_railway_live.py` | le pilote sur les réponses réelles enregistrées (sans secret) ; `BIRD_ATELIER_LIVE=1` : une vraie machine par `Manager` |
| `deploy/atelier/toolbox/` | la boîte à outils de la machine dorée : `install.sh`, `check.py` (16 preuves), `manifest.py`, `bird-new`, `bird-shot.cjs`, `bird-convert`, `bird-postgres`, `bird-atelier.pth`, le modèle `templates/vite-react` |
| `birds/envs/sync.py` | la copie du projet entre git et la machine : envoi des changements, récolte d'une commande en un commit, conflits, fichiers gardés sur la machine |
| `birds/workshop/workspace.py` | l'exécutant : `Workspace` (prise de la machine, battement, commande, tâches de fond, aperçu, capture, conversion, faits de la machine) |
| `birds/workshop/agent_tools.py`, `birds/workshop/shellguard.py` | les outils de l'agent (bras `qwen` et `project`) et les garde-fous du shell repris de Qwen Code |
| `scripts/atelier_agent_live.py` | le parcours réel sur Railway (réserve, outils, aperçu, capture, conversion, perte de la machine) ; détruit ses machines |
| `tests/test_envs_sync.py`, `tests/test_workshop_workspace.py`, `tests/test_atelier_tools.py`, `tests/js/atelier-tools.test.mjs` | synchronisation, exécutant (réponses enregistrées et vrai runner local), outils, console et vue de travail |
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

### Coûts des bacs à sable (Atelier retenu)

Tarif machines virtuelles **[D]** : 40 $ par vCPU-mois, 20 $ par Go-mois, à l'usage réel (≈ 0,027 $ par Go-heure,
≈ 0,055 $ par vCPU-heure). Bornes posées dans le code : 2 machines par compte, 40 en tout (réserve comprise),
arrêt après 30 min sans commande ni battement (Railway détruit la machine même si Bird ne fait rien), 4 Go et 2 vCPU
au plus par machine.

| Cas | Hypothèse | Coût |
|---|---|---|
| Machine de réserve au repos | ≈ 0,26 Go **[V]**, processeur ≈ 0 | ≈ 0,007 $ par heure ; ≈ 10 $ par mois pour 2 en continu |
| Machine d'un compte au travail | 1 Go et 0,5 vCPU | ≈ 0,055 $ par heure |
| Une session typique | 20 min de travail + 30 min avant l'arrêt au repos | ≈ 0,02 à 0,03 $ |
| Pire cas théorique (plafond) | 40 machines à 4 Go et 2 vCPU en continu | ≈ 8,8 $ par heure : d'où la **limite de dépense** à poser **[O]** |
| API Railway | réserve de 2 renouvelée toutes les 25 min ≈ 34 appels/h ; création ≈ 7 appels ; battement 1 appel par machine et par 10 min | sous les 1 000 appels/h de l'offre jusqu'à ≈ 80 créations/h |

## Ce qui n'est PAS fait

| Sujet | État |
|---|---|
| Une installation `pip` / `npm` réussie sur Railway | **oui dans un bac à sable VM** (non dans un service : conteneur) |
| Atelier en service pour un compte | **non** : `birds/envs/route.py` attend un registre `Workspaces.target(owner, project_key) -> (url, jeton)` ; `Fleet` en est la moitié Railway, le registre (table des machines, jeton dérivé, réveil, repli sur Calcul) n'est pas écrit |
| `Fleet` exécutée contre la vraie API | **non** (fausse API seulement) ; noms des opérations à confirmer au premier appel |
| Essai d'un bac à sable VM (WP-E5) | **fait** le 11/12/2026 : voir « Bacs à sable Railway : l'essai complet » |
| Scripts d'installation npm dans Atelier, niveau « hôtes », surveillance mémoire par session, tâches gardées | **non** : runner v11 (WP-E6) |
| Synchronisation à double sens avec l'historique git | **écrite et prouvée sur Railway** le 12/12/2026 (« Exécuteur de l'agent… ») ; pas encore branchée dans le chat |
| Réveil : la première requête d'une machine endormie peut recevoir 502 **[V doc]** | le client doit réessayer une fois ; non écrit |
| Région européenne | le service de test est en `iad` comme `bird-runner` ; `ams` a été essayée (même refus) |

## À décider (propriétaire)

1. **Ne pas redéployer `bird-runner` sans filet** : soit vérifier d'abord avec le support Railway comment un service
   de l'offre payante démarre (VM ou conteneur), soit préparer le retour (le déploiement actuel peut être rétabli).
2. Atelier sur les bacs à sable VM : autoriser l'essai WP-E5 (projet séparé `bird-sandboxes`, son jeton).
3. Poser une limite de dépense sur l'espace de travail.
4. Garder ou supprimer `bird-atelier-test` : il échoue fermé (aucune exécution possible), dort quand il est inactif,
   et sert de témoin : si un jour sa ligne de démarrage dit `userns=ok`, Railway aura changé.
