# Bird Runner : un ordinateur distant pour Bird (09/12/2026)

Bird sait désormais confier du code à **un ordinateur distant, isolé et jetable**, au lieu de le faire tourner sur la
machine qui héberge l'application. C'est ce qui permet d'ouvrir l'outil `run_python` (entraîné depuis le début comme
« exécuter du code Python dans un bac à sable », resté éteint faute de bac à sable) et, avec lui, le module
« analyse de données ».

Code : `deploy/runner/` (le service, bibliothèque standard seule), `birds/harness/runner.py` (le client),
`birds/harness/tools/actions.py` (`run_python`) · tests : `tests/test_runner.py` (15 tests, le service démarré pour
de vrai).

## 1. Ce que c'est

```
navigateur ──> application Bird (Vercel) ──HTTPS + jeton──> Bird Runner (conteneur à part)
               conversations, clés, modèle                  rien : un dossier de travail par conversation
```

- `POST /v1/exec` : `{"session", "kind": "python" | "shell", "code", "timeout"}` → `{exit_code, stdout, stderr,
  timed_out, truncated, duration_ms, files}`. `GET /healthz` dit la vérité sur l'isolation (`network: isolated |
  open`, `user: sandbox | same`).
- **Un dossier par conversation**, nommé par un hachage (le runner ne voit jamais d'identifiant de conversation),
  gardé 30 minutes après le dernier appel : une étape retrouve les fichiers de la précédente (« charge le CSV »,
  puis « trace la courbe »). Une autre conversation ne les voit pas.
- **Ce qui protège** : jeton comparé en temps constant (sans jeton d'au moins 24 caractères, le service refuse de
  démarrer) ; environnement de l'enfant vidé (aucun jeton, aucune variable de la plateforme) ; plafonds CPU, mémoire,
  taille de fichier, processus, fichiers ouverts ; groupe de processus tué en entier à l'échéance ; utilisateur
  `sandbox` sans privilège ; **réseau coupé par défaut** (espace de noms réseau vide) quand le noyau le permet.
- **Côté Bird** : l'adresse du runner est un réglage de l'opérateur (`BIRD_RUNNER_URL`, HTTPS obligatoire hors
  boucle locale), jamais une valeur venue du modèle ou d'une page ; le jeton (`BIRD_RUNNER_TOKEN`) part dans un
  en-tête, jamais dans un journal, jamais vers le modèle. Sans ces deux variables, rien ne change : l'outil reste
  éteint.
- **Ce que ce n'est pas** : une frontière entre deux conversations aussi forte que deux machines (même noyau, même
  utilisateur ; les dossiers sont introuvables par leur nom, pas inaccessibles par construction). Pour une machine
  par conversation, voir le § 4.

## 2. Le déployer sur Railway

1. Dans Railway, créer un service à partir du dépôt, avec le fichier de configuration `deploy/runner/railway.json`
   (image `deploy/runner/Dockerfile` : Python 3.13, numpy, pandas, matplotlib, scipy, sympy, openpyxl, python-docx,
   python-pptx, pypdf, git, curl, jq, ripgrep, sqlite3, ffmpeg, poppler).
2. Variables du service : `RUNNER_TOKEN` (long, aléatoire : `openssl rand -hex 32`). Options : `RUNNER_NETWORK=on`
   (laisser le code accéder à Internet ; **éteint par défaut**), `RUNNER_MAX_TIMEOUT_S` (120 depuis la v5), `RUNNER_MEM_MB` (1024),
   `RUNNER_CPU_S` (60), `RUNNER_PACKAGES` (vide : aucun registre), `RUNNER_CONCURRENCY` (4), `RUNNER_SESSION_TTL_S` (1800).
3. Générer un domaine public pour le service, ouvrir `/healthz` et lire `network` : `isolated` attendu. S'il affiche
   `open`, le noyau de l'hébergeur ne permet pas de couper le réseau depuis le conteneur : le code exécuté peut alors
   joindre Internet, à décider en connaissance de cause.
4. Dans l'application Bird (Vercel) : `BIRD_RUNNER_URL=https://…` et `BIRD_RUNNER_TOKEN=…` (le même), puis
   redéployer. Le panneau « Outils disponibles » affiche alors « Exécute du code Python sur un ordinateur distant
   isolé, séparé de vos conversations ».

Le même conteneur tourne sur n'importe quel hôte Docker (VPS, serveur de l'entreprise) :
`docker build -f deploy/runner/Dockerfile deploy/runner -t bird-runner && docker run -e RUNNER_TOKEN=… -p 8080:8080 bird-runner`,
derrière un proxy HTTPS.

## 3. Ce que cela ouvre

- Calculs et simulations exacts au lieu d'approximations du modèle ; statistiques sur un fichier joint.
- Graphiques produits par code, conversions de fichiers, extraction de données, petits scripts.
- Le protocole porte déjà `kind: "shell"` : la ligne de commande distante est prête côté machine.

## 4. Suite prévue

- ~~Outil « ligne de commande »~~ : fait (`run_command`, console, § « La console »), puis élargi en vrai poste de
  travail (v5, § « Un vrai poste de travail »).
- ~~Fichiers~~ : faits (v2, et sous-dossiers en v5).
- **Une machine par conversation** : Railway propose des « Sandboxes » pilotables par HTTP (jeton de session de
  5 minutes, délai d'inactivité, points de reprise). Un adaptateur derrière les deux mêmes routes donnerait une
  isolation par machine ; sa documentation n'était pas joignable depuis l'environnement de développement le
  09/12/2026, rien n'a donc été codé sur des suppositions. En attendant, la v5 donne déjà à chaque session son propre
  utilisateur Unix, son `/tmp` et sa boucle locale (même noyau partagé : c'est la limite qui reste).
- **Serveur de l'utilisateur** (« connecter mon serveur ») : le même runner, installé par la personne sur sa
  machine, dont elle colle l'adresse et le jeton dans ses réglages ; à concevoir avec une liste de commandes
  permises et une approbation par commande, comme le mode sécurisé.

## Fiche « Exécution »

Chaque exécution réussie sur Bird Runner laisse une fiche sous la réponse (`birds/web/static/terminal.js`,
`terminal_card` dans `birds/harness/tools/actions.py`) : le code envoyé, la sortie, les erreurs, le code de retour,
la durée, les fichiers écrits et l'état du réseau annoncé par le runner. Tout vient du résultat du runner, jamais du
texte du modèle ; une sortie longue garde sa fin et la fiche le dit. Une erreur d'outil (runner injoignable, temps
dépassé) ne laisse pas de fiche dans la réponse.

## Console en direct (09/12/2026)

La fiche est une **console** : les exécutions d'une même réponse sont les commandes successives d'une seule session
(`$ python` et le programme, `$ bird-job pdf_to_images --format jpg` pour un travail sur fichier), chacune avec sa
sortie, ses erreurs à part, son état en toutes lettres et sa durée, puis les images et les fichiers écrits.

- **Pendant l'exécution**, la console est déjà là : l'événement `step` de départ porte `info.runner` (posé par
  `backends.runner_mark` seulement si un runner est configuré : un calcul sur la machine de l'application n'est
  jamais montré comme « ordinateur distant »), la page affiche la commande réellement envoyée, un curseur et un
  chronomètre.
- **La sortie arrive ligne par ligne** : le harnais appelle `/v1/exec` avec `"stream": true` ; le runner (version 4,
  `/healthz` → `"stream": true`) répond en NDJSON (`{"stream": "stdout" | "stderr", "text": …}` puis l'objet résultat
  habituel sur la dernière ligne). Sans `stream`, la réponse est inchangée ; un runner plus ancien répond en un bloc
  et tout fonctionne comme avant. Mêmes limites (délai, groupe tué, sortie coupée), 32 000 caractères par flux en
  direct ; un client qui s'en va arrête le programme. Chemin : `runner.execute(on_output=…)` → `ctx.progress`
  (posé par l'agent autour de l'appel d'outil) → `Hooks.on_step_output` → événement `step_output`
  `{index, stream, text}` → `terminal.js feedLive` (texte seulement, séquences d'échappement retirées).
- Une exécution arrêtée au délai garde ce qu'elle avait affiché (la fiche reste sur l'étape, marquée « Arrêté :
  temps dépassé ») ; une exécution sans résultat reste dans la session avec la phrase du harnais.
- Démo : « /demo console » rejoue une exécution enregistrée sur le vrai runner, à son rythme.
- Pas de relance depuis le navigateur : la console montre, elle ne commande pas.

## Fichiers : l'ordinateur de Bird travaille sur les pièces jointes (v2)

- Pour un remplacement, le quota porte sur le volume final. Le runner écrit un fichier temporaire sur le même
  volume, hors du dossier de la session. Seul un fichier complet et synchronisé remplace la version précédente.
- Les commandes simultanées partagent les fichiers du projet. Leur code Python arrive séparément par un descripteur
  privé à chaque processus. Dans les traces et dans `__file__`, `.bird_run.py` est un nom de diagnostic.
  Ouvrir ce chemin depuis un script ne permet plus de relire le programme courant.
- Avant les commandes de premier plan, le lanceur copie les fichiers ordinaires dans une archive anonyme hors
  du projet. Les dépendances et les fichiers cachés comptent, quelle que soit la longueur de la liste affichée.
  La copie est commune aux commandes simultanées. Elle intègre les téléversements confirmés et les écritures
  constatées à la fin d’une commande parallèle réussie. Le lanceur peut garder deux archives de 64 Mio chacune
  pour réutiliser les données inchangées. Il vérifie chaque entrée à nouveau, puis le ménage périodique ferme
  les archives inutilisées depuis une minute. Prévoir en plus du quota du projet la place des copies actives
  et de la réécriture temporaire des archives lors de téléversements répétés.
- Un déplacement reconnu pendant une autre commande ne compte qu’une fois dans le quota. Si le fichier a gardé
  son identité sur disque, ses permissions, sa date de modification et ses octets, le lanceur peut protéger son
  nouveau chemin et laisser l’ancien libre, même pour un fichier caché d’un dossier déplacé. Il compare les deux
  versions archivées par blocs, car un numéro d’inode peut être réutilisé. Prévoir de la place sur disque pour
  les deux versions pendant le contrôle. Un nouvel envoi confirmé à l’ancien emplacement reste protégé,
  même si les octets sont identiques.
- En cas de dépassement, le lanceur signale `session_full` avec le code de sortie de la commande. Quand la dernière
  commande se termine, il retire les plus gros fichiers nouveaux nécessaires pour revenir dans le quota et
  restaure les fichiers précédents, y compris dans les dossiers supprimés. Une commande peut avoir écrit
  des fichiers avant le signal. Vérifier le projet avant de relancer.
- Si la copie initiale échoue, `checkpoint_failed` indique que la commande n’a pas démarré. Après une exécution
  concurrente, le même code accompagné du message de fin signale qu’une écriture n’a pas pu être confirmée.
  En cas d’échec de restauration, le lanceur indique `recovery_pending` et garde le fichier anonyme ouvert.
  La prochaine demande d’écriture tente d’abord la récupération. Une erreur persistante peut nécessiter une intervention
  avant l’expiration de la session. Aucune commande n’est rejouée automatiquement.
- **Limites** — Le dossier reste temporaire. Un arrêt du service pendant la commande interrompt la protection.
  Les tâches de fond seules ne créent aucune archive. Les commandes partagent le même dossier. Le lanceur
  constate les changements à la fin d’une commande réussie sans pouvoir attribuer chaque écriture à un processus.
  Il peut conserver les deux chemins en cas de doute, notamment si le contenu a changé pendant le déplacement,
  si la destination existait déjà ou si plusieurs liens physiques désignent le fichier.
- Avant la première exécution d'un tour, le harnais dépose dans le dossier de la session les fichiers de la
  conversation (pièces jointes, documents que Bird vient de créer ; 8 fichiers, 20 Mo chacun) : `POST /v1/files`.
- Après chaque exécution, les fichiers **écrits ou modifiés par ce run** (le runner compare avant / après) reviennent
  dans `bird_out/runner/` et sont proposés en téléchargement (8 fichiers, 12 Mo en tout) : `POST /v1/file`.
  « Convertis ce PDF en JPEG », « fusionne ces deux PDF », « extrais l'audio de cette vidéo », « passe ce CSV en
  Excel » deviennent possibles : l'image embarque poppler, PyMuPDF, ImageMagick, Ghostscript, qpdf, pandoc, ffmpeg,
  Tesseract (français), pandas, openpyxl, python-docx, python-pptx, reportlab, img2pdf.
- Le résultat de l'outil dit au modèle quels fichiers sont disponibles et lesquels ont été remis à la personne.
- Les fichiers que Bird a livrés plus tôt dans la conversation sont déposés aussi (`.bird_made/`, `birds/web/made.py`) :
  les entrées de la tâche d'abord, dans la limite des 8 fichiers. Ce sont des données de la personne, non fiables,
  comme une pièce jointe.

## Un vrai poste de travail (runner v5, 10/12/2026)

Bird est libre sur son ordinateur, dans un cadre sûr : le dossier de la conversation est un vrai poste de travail
qui dure toute la session.

- **Projets en dossiers** : le listage descend dans les sous-dossiers (`src/app.ts`, 6 niveaux, 4 000 fichiers ;
  `node_modules`, `__pycache__`, environnements virtuels et dossiers cachés ignorés) ; un module du projet s'importe
  depuis le dossier courant, après les bibliothèques de l'image (un `json.py` du projet ne masque pas `json`).
- **Construire, tester, servir** : Node.js, npm, TypeScript (`tsc`), gcc/make, pytest dans l'image ; boucle locale
  levée dans l'espace réseau de l'exécution : `python -m http.server` puis `curl 127.0.0.1:8000` fonctionne, et ce
  serveur n'existe que pour cette exécution (le serveur doit s'arrêter avec la commande, sinon le délai le tue).
- **Rendre le travail** : les fichiers écrits reviennent dans la conversation (téléchargement, visionneuses de Bird) ;
  pour un projet entier, la description de l'outil apprend au modèle à faire `zip -r projet.zip projet`.
- **Image** (`deploy/runner/Dockerfile`) : en plus de numpy, pandas, matplotlib, python-docx, python-pptx, openpyxl,
  reportlab, pypdf, pillow… : nodejs, npm, typescript, build-essential, graphviz, librsvg, 7zip, xz, tree ; pytest,
  jinja2, markdown, pyyaml, tabulate, plotly, networkx, cairosvg, python-dateutil. Licences permissives : python-docx,
  python-pptx, openpyxl (MIT), pandas, numpy, reportlab, pypdf (BSD), matplotlib (licence PSF), TypeScript
  (Apache-2.0), Node.js (MIT).

### Documents réels (chemin pour l'agent Documents)

`actions.runner_run(ctx, programme, need=["rapport.docx"])` dépose les pièces jointes nommées dans le dossier de la
session, exécute le programme (python-docx, python-pptx, openpyxl…) et ramène les fichiers modifiés dans
`bird_out/runner/` (téléchargeables, ouverts par les visionneuses) ; l'original de la personne n'est jamais modifié.
Testé de bout en bout avec un .docx, un .pptx et un .xlsx réels : `test_real_office_documents_go_in_are_edited_and_come_back`.

Les sorties Excel de la console suivent le même parcours que les classeurs générés par les outils spécialisés.
Le harnais signale au modèle les fichiers temporaires, les copies intactes des entrées, les archives incomplètes
et les écritures en échec. Il retire également les classeurs supprimés ou remplacés lors d’une commande ultérieure.
Un dossier de travail peut contenir des fichiers intermédiaires sans que Bird les ajoute aux livrables.

Pour chaque sortie `.xlsx` ou `.xlsm` retenue, le serveur relit le classeur avec le lecteur de Bird avant de
proposer son ouverture. Le téléchargement conserve les octets du fichier, y compris les macros éventuelles,
sans exécuter celles-ci. Une révision sous le même nom reçoit le suffixe de version suivant pour préserver
l’original. Si le classeur dépasse la limite de la grille mais tient dans celle du téléchargement, seul le
téléchargement est proposé. Les tests de parcours sont dans `tests/test_console_workbooks.py`.

### Paquets : la passerelle des registres (option, éteinte par défaut)

Avec `RUNNER_PACKAGES=pypi,npm` sur le service, `pip install` et `npm install` fonctionnent dans la session, et rien
d'autre ne sort. Chemin : le programme parle à `127.0.0.1:3128` (variables `HTTPS_PROXY` posées seulement dans ce
cas) ; un petit relais dans l'espace réseau de l'exécution passe chaque connexion à un socket Unix du dossier de la
session ; le service, hors de l'espace réseau, n'accepte que `CONNECT` vers les noms de la liste, sur le port 443,
vers des adresses publiques. pip n'installe que des roues, npm sans scripts ; les paquets vont dans le dossier de la
session (`.local`, `node_modules`) et partent avec lui. Chaque tunnel est journalisé ; le résultat de l'exécution
porte un résumé (`egress` : hôte, octets reçus, refus) que la console affiche (puces « Réseau ») et le modèle apprend
quel hôte a été refusé. Sans l'option, le modèle apprend qu'il n'y a pas de réseau et propose une autre voie.

### Modèle de menace et parades

| Menace | Parade |
| --- | --- |
| Chaîne d'approvisionnement (paquet piégé, typosquat) | passerelle éteinte par défaut ; roues seulement, `ignore-scripts` ; aucun secret dans la machine ; tout meurt avec la session |
| Exfiltration (données de la personne envoyées dehors) | pas d'interface réseau ; seule sortie possible : registres sur 443, 256 ko montants par tunnel, 1 Mo par session, puis exécution tuée et session bloquée |
| Accès au réseau interne de l'hébergeur | noms exacts, adresses résolues et vérifiées publiques, connexion à l'adresse vérifiée (pas de DNS rebinding) |
| Minage de cryptomonnaie | 900 s de calcul par session et par heure, CPU 60 s par processus, 2 exécutions à la fois par session |
| Abus de ressources (mémoire, disque, téléchargements) | données 1 Go par processus, 500 Mo de disque par session, 300 Mo téléchargés, 120 tunnels/min |
| Injection (sortie ou fichier qui donne des ordres) | données externes non fiables (`guard.EXTERNAL_TOOLS`) ; commande comptée comme action |

### Limites par profil de modèle (mesurées)

| | Bird 4B | Bird 35B |
| --- | --- | --- |
| Temps de mur d'une exécution (harnais) | 10 s | 60 s (`Autonomy.runner_wall_s`) |
| Fichiers rendus par exécution | 8 | 16 |
| Plafond du service | 120 s par exécution, CPU 60 s | idem |

Le 35B mène des builds et des tests : mesuré sur le runner v5 local, `npm install typescript` 1,7 à 2,2 s (6,4 Mo
reçus), `npm install express` 2,4 à 3,2 s (65 paquets), `tsc` 1,9 à 3,2 s, `pip install tabulate` 1,9 s, serveur
local + `curl` 0,7 s, `zip` 64 ms : 60 s laissent une marge large pour une installation et une suite de tests, 10 s
suffisent aux calculs du 4B. La remise au navigateur reste à 3 Mo par fichier et 12 Mo en tout (fichiers remis en
ligne dans le flux de la réponse) ; un projet plus gros se rend zippé.

### Déployer la v5 (à faire par le propriétaire, rien n'a été déployé)

1. Reconstruire l'image Railway du service runner depuis `deploy/runner/Dockerfile` (nouveaux paquets).
2. Facultatif : `RUNNER_PACKAGES=pypi,npm` pour ouvrir les registres (laisser vide = aucun réseau).
3. Vérifier `/healthz` : `"version": 5`, `"loopback": true`, `"tmp": "private"`, `"user": "per_session"` (service
   lancé en root ; sinon `sandbox`), `"packages"` conforme au choix.
4. Garder `RUNNER_MAX_TIMEOUT_S` ≥ 60 (défaut 120) pour le temps du 35B ; côté Vercel, `maxDuration` 300 inchangé.
5. Régler la limite mémoire du service Railway (les plafonds par processus ne bornent pas la somme).

## Sécurité : état au 10/12/2026 (runner v5)

| Risque | Parade | Vérifié par |
| --- | --- | --- |
| Appel par un inconnu | jeton long comparé en temps constant ; le service refuse de démarrer sans jeton | `test_token_is_required` |
| Le code lit les secrets du service | environnement vide pour l'enfant (seules des variables propres à la session : dossier personnel, paquets installés dans ce dossier), utilisateur sans privilège, espace de processus séparé | `test_child_environment_holds_no_secret` |
| Une session lit les fichiers d'une autre | espaces de montage et de processus propres : seul le dossier de la session est monté ; un second espace utilisateur empêche de lever le masque (`umount` refusé) ; **v5 : un utilisateur Unix par session** (dossiers 0700 de deux utilisateurs différents) | `test_sessions_do_not_see_each_other`, `test_each_session_is_its_own_user` |
| Une session laisse un fichier à une autre par `/tmp` (v5) | `/tmp`, `/var/tmp` et `/dev/shm` neufs à chaque exécution (système de fichiers en mémoire, 128 Mo) | `test_tmp_is_each_runs_own` |
| Le code fait écrire le service ailleurs (lien symbolique) | script, dépôt et lecture ouverts avec `O_NOFOLLOW` dans le dossier ; noms de fichiers simples uniquement ; le listage des sous-dossiers ne suit aucun lien | `test_the_service_never_follows_a_link_left_by_the_code`, `test_file_names_are_plain`, `test_a_project_lives_in_folders` |
| Sortie vers Internet ou le réseau privé de l'hébergeur | espace réseau sans interface (v5 : boucle locale levée, propre à l'exécution : le port du service sur l'hôte n'y est pas) ; `RUNNER_STRICT=1` (défaut de l'image) : sans isolation, rien ne s'exécute (503 `not_isolated`) | `test_no_network_when_isolated`, `test_strict_mode_refuses_to_run_without_isolation`, `test_a_local_server_answers_the_run_and_nothing_else` |
| Paquets : accès à autre chose qu'un registre (v5, option) | seule porte : la passerelle du service (socket Unix dans le dossier de la session, 0600) ; `CONNECT` obligatoire, nom exact de la liste (`pypi.org`, `files.pythonhosted.org`, `registry.npmjs.org`), port 443 seulement ; tout le reste reçoit un 403 qui dit pourquoi ; **éteint par défaut** | `test_the_gate_lets_out_nothing_but_the_registries`, `test_gate_refuses_what_is_not_a_tunnel_to_443`, `test_the_gate_is_off_unless_the_operator_turns_it_on` |
| Paquets : nom de registre détourné vers l'intérieur (DNS rebinding, métadonnées du nuage) | adresses résolues par le service, toutes publiques exigées, connexion à l'adresse vérifiée (pas de seconde résolution) | `test_gate_never_follows_a_registry_name_inside` (127.0.0.1, 10/8, 169.254.169.254, 192.168/16, ::1, fd00::/8) |
| Paquets : exfiltration (envoi de données vers un registre, p. ex. `npm publish`) | octets sortants plafonnés : 256 ko par tunnel, 1 Mo par session ; au-delà : tunnels fermés, exécution tuée, session bloquée ; chaque tunnel journalisé (session en 8 caractères de hachage, hôte, octets, durée) | `test_gate_kills_the_run_that_sends_too_much_out` |
| Paquets : abus (téléchargements massifs, connexions en rafale) | 300 Mo téléchargés par session, 120 tunnels par minute, 16 à la fois | `test_gate_limits_tunnels_per_minute` |
| Paquets : chaîne d'approvisionnement (paquet piégé) | `pip` : roues seulement (`PIP_ONLY_BINARY=:all:`, aucun `setup.py` exécuté à l'installation) ; `npm` : `ignore-scripts` ; ce qui s'installe reste dans le dossier de la session et meurt avec elle ; aucun secret dans la machine | `test_child_environment_holds_no_secret` (aucun secret), lecture du code (`PKG_ENV`) |
| Minage, boucle relancée sans fin | 900 s de calcul par session et par heure ; 2 exécutions à la fois par session (une conversation ne prend pas toutes les places) ; CPU 60 s par processus, délai qui tue le groupe | `test_a_session_has_a_computing_quota_and_one_run_at_a_time`, `test_a_conversation_out_of_computing_time_is_told_so`, `test_deadline_kills_the_whole_group` |
| Bombe mémoire | `RLIMIT_DATA` 1 Go par processus (mémoire réellement utilisée) ; espace d'adressage plafonné à 16 Go (réservations de Node.js et WebAssembly) | `test_memory_is_bounded_but_node_style_reservations_work`, `test_errors_and_limits` |
| Disque | 500 Mo par session (paquets compris), 50 Mo par fichier. Récupération des fichiers antérieurs en cas de dépassement au premier plan | `test_errors_and_limits`, `test_quota_recovery_protects_file_contents_and_permissions` |
| Client lent qui bloque le service | connexion coupée après 30 s de silence, 4 exécutions à la fois | lecture du code |
| Injection par une sortie ou un fichier | la sortie d'une commande et les fichiers sont des données externes (`guard.EXTERNAL_TOOLS`), marquées comme telles dans le prompt ; une commande est une action comptée et soumise à accord après une page qui donnait des ordres | `test_command_output_stays_untrusted_data`, `tests/test_console.py` |

Limites connues : les sessions partagent un noyau (une faille du noyau les traverserait : pour des données très
sensibles, une machine par conversation, § « Une machine par conversation ») ; la remise au navigateur est plafonnée
à 3 Mo par fichier ; quand l'opérateur ouvre les registres, un faible volume peut encore sortir vers eux (1 Mo par
session au plus) : c'est pourquoi la passerelle est éteinte par défaut ; une mémoire partagée anonyme n'est bornée
que par l'espace d'adressage : régler aussi la limite mémoire du service chez l'hébergeur.

## Tâches en arrière-plan (runner v8, 10/12/2026)

Idée reprise de Kimi Code (MIT) : une commande longue (serveur de développement, longue suite de tests, build en
mode veille) démarre et rend la main ; on lit sa sortie par pages ; on l'arrête. `POST /v1/bg` (jeton
`RUNNER_TOKEN`) : `{"action": "start", "code", "timeout"}` → `{"id": "b1f2e3d4", "status": "running"}` ;
`{"action": "read", "id", "offset"?, "limit"?}` → état (`running`, `done`, `stopped`, `timed_out`), code de sortie,
texte (stdout et stderr mêlés, dans l'ordre), `next`, `size`, `dropped` ; `{"action": "stop", "id"}` ;
`{"action": "list"}`. La tâche tourne dans le même bac à sable qu'une exécution (espaces de noms, utilisateur de la
session, limites) ; sa sortie reste en mémoire du service (sa fin au-delà de `RUNNER_BG_KEEP_KB`, 1 Mo), jamais dans
le dossier de la session. `/v1/exec` avec `"join": "<id>"` exécute la commande **dans les espaces de noms de la
tâche** (sa boucle locale, son `/tmp`) : c'est ainsi qu'un `curl http://127.0.0.1:PORT` atteint le serveur qu'elle a
lancé, et rien d'autre ; le service (root) entre lui-même dans ces espaces puis devient l'utilisateur de la session,
et la commande tourne dans un espace utilisateur à elle (elle ne peut pas défaire les montages qui cachent les autres
sessions). Une autre session ne voit ni ne rejoint la tâche (404). Limites : `RUNNER_BG_PER_SESSION` (3) tâches en
même temps, `RUNNER_BG_MAX_S` (900 s) chacune, temps compté dans le quota horaire de la session ; le ménage arrête
les tâches d'une session expirée. `/healthz` annonce `"version": 8` et `"background": {max_s, per_session, join,
keep_kb}` ; un harnais face à un runner v7 n'offre pas la fonction (rétrocompatible). Tests :
`tests/test_runner_bg.py` (service réel), `tests/test_work_background.py` (boucle de travail).

Pour lire la suite, reprendre l’`offset` indiqué par `next`. Ce curseur compte les octets effectivement lus,
y compris quand la sortie contient un octet invalide. Un caractère UTF-8 coupé à la fin d’une page attend la
suivante, même si la commande est terminée. Avec un `offset` explicite et une limite de 1 à 3 octets, la page
peut contenir un seul caractère plus long que cette limite pour faire avancer le curseur. La limite zéro
reste réservée aux métadonnées. Le maximum par lecture reste de 64 000 octets.

## Vérifier une page : le navigateur de Bird (runner v6, 10/12/2026)

Le harnais exécute et vérifie : quand Bird 35B (`models.Autonomy.free_code`) écrit ou modifie une page du canevas
de code, Bird la lance dans un vrai navigateur sur son ordinateur distant avant de la montrer, puis affiche sous la
réponse la fiche « Vérifiée » construite uniquement à partir de ce que le navigateur a mesuré. Le 4B garde son
parcours tel quel (`scripts/canvas_4b_fingerprint.py --check` inchangé).

**Route.** `POST /v1/check-page` (jeton `RUNNER_TOKEN`), corps : les fichiers de la page, le bundler de l'aperçu
(`canvas-code.js`, `canvas-vendor.js`, le manifeste de three.js, envoyés à chaque vérification : la page est
assemblée exactement comme dans le navigateur de la personne), le cadre de l'aperçu et sa CSP
(`canvas_web.FRAME_HTML`, `FRAME_CSP`), les largeurs (360 et 1280 px). Réponse : la page dessine-t-elle (part de
pixels hors de la couleur dominante, éléments visibles, texte), les erreurs JavaScript avec fichier et ligne
(5 au plus, au chargement ou après un clic), ce que la CSP a refusé, ce que les règles réseau ont refusé, le
débordement horizontal par largeur, un clic sur chaque bouton (8 au plus), une petite capture PNG facultative
(≤ 640 px, ≤ 200 ko). `/healthz` annonce `"browser": true` et `"check": {max_s, three, widths, chromium}`.

**Exécution.** `check_page.cjs` (Node) pilote le Chromium de Debian avec `playwright-core` 1.63.0 (version et
empreinte figées par `package-lock.json`, `npm ci --ignore-scripts`). Il tourne comme une exécution ordinaire de la
session (`kind="check"`) : même utilisateur Unix de la session, mêmes espaces de noms (utilisateur, réseau, montage,
processus), même `/tmp` privé, même délai qui tue le groupe, et son temps compte dans les 900 s de calcul par heure
de la session. Plafonds propres : 15 s de mur au plus (démarrage du navigateur compris ; une page en boucle sans fin
rend `timed_out` en ~14 s), 12 vérifications par minute et par session (8 avant la v10), corps ≤ 3 Mo, mémoire écrite 1 Go par
processus (`RLIMIT_DATA`). Seule différence avec une exécution : pas de plafond d'espace d'adressage (Chromium
réserve des téraoctets d'adresses virtuelles et s'arrête sur « Trace/breakpoint trap » sous 16 Go).

**Drapeaux de Chromium** (et pourquoi) :

| Drapeau | Raison |
| --- | --- |
| `--no-sandbox` | l'exécution est déjà « root » dans son propre espace utilisateur (`unshare --map-root-user`) : le bac à sable de Chromium (setuid ou espaces de noms imbriqués) ne peut pas s'y monter. La frontière est celle du runner : utilisateur Unix de la session, espaces de noms, pas d'interface réseau, `/tmp` privé, limites de ressources. Le bac à sable interne aurait ajouté une seconde couche entre le moteur de rendu et le processus navigateur : son absence est assumée car les deux sont de toute façon enfermés dans la session |
| `--host-resolver-rules=MAP * ~NOTFOUND`, `--no-proxy-server` | aucun nom ne se résout, aucun proxy n'est essayé |
| `--disable-background-networking`, `--disable-component-update`, `--disable-domain-reliability`, `--disable-sync`, `--no-pings`, `--disable-breakpad`, `--disable-crash-reporter`, `--metrics-recording-only`, `--disable-features=…` | aucun trafic propre au navigateur (mises à jour, télémétrie, traduction, rapports) |
| `--force-webrtc-ip-handling-policy=disable_non_proxied_udp` | WebRTC n'ouvre pas d'UDP |
| `--use-angle=swiftshader --enable-unsafe-swiftshader --ignore-gpu-blocklist` | WebGL logiciel, pour que three.js dessine sans carte graphique |
| `--disable-dev-shm-usage`, `--disable-extensions`, `--no-first-run`, `--disable-default-apps`, `--mute-audio` | conteneur sans grand `/dev/shm`, navigateur nu |

**Réseau : trois verrous.** (1) L'exécution n'a pas d'interface réseau (sa boucle locale lui est propre : le port du
service n'y est pas) ; (2) `page.route("**/*")` répond au seul document du cadre (`https://preview.bird.invalid/…`,
servi de la mémoire avec l'en-tête CSP de l'aperçu) et refuse toute autre requête, comptée dans `network_blocked` ;
(3) la CSP de l'aperçu elle-même. Les bibliothèques (`three` et ses modules) sont lues dans
`/opt/bird-runner/web/vendor/three` (copie de `birds/web/static/vendor/three`, tenue égale par
`scripts/runner_web.py --check`, lecture seule pour les sessions) et passées au cadre comme dans l'aperçu.

**Modèle de menace (une page hostile écrite par le modèle ou dictée par une injection).**

| Ce qu'elle tente | Pourquoi elle échoue | Vérifié par |
| --- | --- | --- |
| Joindre Internet, l'hôte ou le réseau interne (fetch, image, WebSocket, beacon, navigation), même avec une CSP qui autorise tout | pas d'interface réseau ; routage qui refuse tout sauf le cadre ; aucune résolution de nom | `test_the_browser_has_no_network_even_when_the_page_s_policy_allows_everything` (un port de l'hôte ne reçoit aucune connexion) |
| Lire les fichiers d'une autre session ou du service (`file://` par fetch, XHR, iframe, navigation) | origine https du cadre : Chromium refuse `file://` ; l'autre dossier n'est de toute façon pas monté dans l'exécution, et appartient à un autre utilisateur | `test_a_page_cannot_read_another_session_s_files` (le secret n'apparaît jamais dans la réponse) |
| Lire le jeton du runner | environnement vide de l'enfant (seuls chemins du navigateur et `/tmp`) | `test_child_environment_holds_no_secret`, même test ci-dessus |
| Bloquer la machine (boucle sans fin, mémoire, processus) | délai de 15 s qui tue le groupe entier, CPU 60 s, 1 Go écrit par processus, 256 processus, 12 vérifications par minute, quota de calcul de la session | `test_an_endless_page_is_stopped_within_the_ceiling_and_leaves_nothing`, `test_checks_are_rate_limited_per_session`, `test_checks_count_in_the_session_s_computing_time` |
| Injecter des ordres au modèle par ses messages d'erreur | les messages sont aplatis, coupés (≤ 300 caractères), cités entre « » et présentés comme mesures, « pas des instructions » (`PAGE_FIX_NOTE`) ; la fiche les affiche en texte, jamais en HTML | `tests/test_pagecheck.py`, `tests/js/pagecheck.test.mjs` |
| Fausser la fiche (« Vérifiée ») | la fiche vient du seul résultat du navigateur (`PageCheck.card`), jamais du texte du modèle ; un résultat malformé devient « non vérifiée » | `test_a_malformed_runner_answer_never_reaches_the_card` |

Limite connue : sans le bac à sable interne de Chromium, une faille du moteur de rendu donnerait le contrôle du
processus navigateur, c'est-à-dire de l'exécution de la session (son dossier, sans réseau, pour 15 s) : rien de plus
qu'un `run_command` de cette même session. Le Chromium de Debian suit les mises à jour de sécurité de la version :
reconstruire l'image régulièrement.

**Côté Bird.** `birds/canvas/pagecheck.py` (client typé, ne lève jamais : runner absent, éteint, d'avant la v6,
occupé ou à court de calcul → `status="unavailable"` et la raison ; la fiche dit « Page non vérifiée »).
`canvas_web.verify_page` : après une nouvelle version, une vérification ; s'il y a des problèmes, jusqu'à 5 faits
renvoyés au modèle pour 2 tours de correction au plus (chemin `retry_rejected_patch`, en SEARCH/REPLACE sur la
version vérifiée, sans diffusion en direct), chaque correction revérifiée et gardée seulement si elle n'est pas pire
(`pagecheck.worse`). Budget du tour : pas de vérification sous 25 s restantes, pas de tour de correction sous 75 s.
`BIRD_PAGECHECK=0` éteint la vérification (bras A/B). Étapes « Vérification de la page » visibles dans le fil.

**Déployer la v6 (Railway reconstruit seul l'image quand `deploy/runner/**` change).** Vérifier ensuite :
`/healthz` → `"version": 6`, `"browser": true`, `check.chromium` renseigné (version de Debian), `check.three` =
`0.187.0` ; une vraie vérification (`POST /v1/check-page` d'une page simple : `rendered: true`, ~3 s) ; une page en
boucle rend `timed_out` en moins de 16 s ; la taille de l'image (Chromium et ses dépendances : estimée à +350 à
+450 Mo, non mesurée ici).

## Scénarios d'usage joués dans le navigateur (runner v10, 11/12/2026)

`POST /v1/check-page` accepte `accept` : 6 scénarios au plus, 8 gestes chacun, écrits par le modèle qui a codé la
page (`birds/canvas/acceptance.py`) et joués par `check_page.cjs`. `/healthz` annonce
`"check": {"accept": {"max": 6, "steps": 8}}` ; un Runner plus ancien ignore le champ et le harnais dit « Scénarios
d'usage non joués ». Rétrocompatible : sans `accept`, la vérification est celle de la v6.

- **Gestes** : `press` (une touche d'une liste fermée, 20 répétitions au plus), `click` (texte visible d'un contrôle,
  ou sélecteur CSS), `type` (champ par sélecteur, placeholder ou étiquette ; `enter`), `wait` (1,5 s au plus).
- **Attendu** : `text` (texte présent dans le DOM), `gone`, `changed` (la page a réagi), `moving` (vrai ou faux : la
  page bouge encore après les gestes).
- **`page`** : le fichier HTML du document sur lequel jouer le scénario (un nom de fichier, jamais une adresse).
- **Résultat** : par scénario, `pass`, `ran`, `why` et des faits (`text_changed`, `pixels_changed`, `animated`,
  `handlers`, `moving_after`, `text_after`, `controls` quand le contrôle visé n'existe pas). Jamais un jugement.

Chaque scénario part d'une page fraîchement chargée, dans un contexte neuf, et partage le délai de la vérification
(15 s) ; un scénario non atteint est rendu « not run ». Faux positifs fermés par des tests réels
(`tests/test_runner_accept.py`) : le texte tapé dans un champ ne compte pas comme texte de la page ; la souris est
garée et les boutons perdent le focus avant la capture ; sur une page animée, `changed` demande qu'un gestionnaire
d'entrée de la page ait tourné.

**Sécurité, inchangée.** Les scénarios sont des données validées par le service (`accept_request` : verbes fixes,
noms de touches en liste fermée, chaînes courtes, 400 sinon) ; aucun code du modèle n'est exécuté hors de la page,
qui tourne toujours dans le bac à sable de la session, sans réseau, sous la CSP de l'aperçu. Plafond porté de 8 à
12 vérifications par minute et par session.

EN: runner v10 plays acceptance checks stated by the model (fixed verbs, validated as data) in the sandboxed
Chromium and returns facts; backwards compatible; same isolation as the v6 page check.

## Regarder un site pour s'en inspirer (runner v9, 10/12/2026)

`POST /v1/look-site` (jeton `RUNNER_TOKEN`) : une page publique que le **serveur** de Bird a cherchée par son garde
d'egress et rendue inerte (scripts retirés, feuilles du même site insérées) est dessinée par `look_site.cjs` dans
l'exécution de la session (`kind="look"`, mêmes verrous que la vérification de page : utilisateur de la session,
pas d'interface réseau, routage qui refuse tout, JavaScript coupé, CSP sans script), à 360 et 1280 px, et ses faits
de design mesurés. Corps ≤ 3,5 Mo, 15 s, compté avec les vérifications (8 par minute et par session). Le résultat
(captures JPEG) passe par un fichier de la session relu sans suivre de lien. `/healthz` annonce `"look": true`.
Parcours, sécurité et tests : `docs/LOOK_AT_SITE.md`. Aucun paquet nouveau dans l'image.

## Déploiement Railway (fait le 09/12/2026)

Service `bird-runner` du projet `prolific-happiness`, construit depuis `deploy/runner` (branche
`claude/hopeful-cray-drzc5i`), domaine `bird-runner-production.up.railway.app`, jeton `RUNNER_TOKEN` généré par
Railway. Pour l'activer dans l'application : `BIRD_RUNNER_URL=https://bird-runner-production.up.railway.app` et
`BIRD_RUNNER_TOKEN` = la valeur de `RUNNER_TOKEN` lue dans Railway (Variables du service).

## Figures et images (v3)

- Un programme Python est lancé comme programme principal, avec ses propres numéros de ligne dans une erreur.
- Une figure matplotlib ou seaborn laissée ouverte (`plt.show()` sans `savefig`) est écrite en `figure-N.png`
  (6 au plus) ; une figure que le programme a enregistrée lui-même n'est pas doublée. `seaborn`, `scikit-learn` et `statsmodels` sont
  dans l'image.
- Les images rapportées (PNG, JPEG, WebP, GIF ; 3 au plus) s'affichent dans la fiche « Exécution », sous la sortie,
  à partir des octets écrits par le runner ; elles restent aussi téléchargeables en taille réelle. Depuis le
  09/12/2026 la fiche porte un **aperçu** : les octets d'origine si l'image est petite, sinon une vignette JPEG
  (640 px au plus, réduite jusqu'à tenir), 27 ko en tout (`TERMINAL_IMAGE_BYTES`), et la fiche entière est plafonnée
  à 46 ko (`MAX_TERMINAL_BYTES`, `birds/web/widgets.py`) : au-delà elle perd ses aperçus un à un plutôt que de
  disparaître. Avant, une fiche dont les images dépassaient 8 ko n'était pas affichée du tout. Le SVG d'un
  programme n'est jamais affiché comme image.
- Un résultat demandé « en Python » auquel Bird répond par un programme à copier est renvoyé une fois vers
  `run_python` (`turnchecks.code_not_run`, un indice ; le modèle décide). Non mesuré avec le modèle réel.

## Tâches de fichiers dans le chat : `file_job` (09/12/2026)

**Le défaut constaté en ligne.** Une personne joint un PDF et écrit « convertis ce PDF en JPG » : Bird lisait le
fichier avec `read_file` puis répondait qu'il ne savait pas convertir. Les programmes existaient
(`birds/harness/filejobs.py`), mais rien dans le chat ne les atteignait.

**Ce qui change.** Un outil du harnais, `file_job`, et son entrée de catalogue : le modèle choisit **une tâche et
quelques paramètres contrôlés**, jamais le code. Le harnais dépose les fichiers de la conversation sur l'ordinateur
distant, lance le programme testé (isolé, sans réseau), rapporte les résultats en téléchargement et laisse la fiche
« Exécution » avec ses aperçus. Le modèle rédige une ou deux phrases à partir du résultat.

| Tâche | Entrées | Paramètres | Programme |
| --- | --- | --- | --- |
| `pdf_to_images` | 1 PDF (60 pages au plus) | `format` jpg, png ; `dpi` 72-300 | pypdfium2 |
| `images_to_pdf` | 1 à 8 images | | Pillow |
| `merge_pdf` | 2 à 8 PDF | | pypdf |
| `split_pdf` | 1 PDF | `pages` (« 2-4 », « 1,3,5-7 ») | pypdf |
| `convert_image` | 1 à 8 images | `format` jpg, png, webp ; `max_side` | Pillow |
| `convert_table` | CSV, TSV, Excel, JSON | `format` xlsx, csv, json | pandas |
| `zip_files` | 1 à 8 fichiers | | zipfile |
| `office_to_pdf` (nouveau) | Word, PowerPoint, Excel, OpenDocument, RTF, Markdown, HTML, texte ; 1 à 8 | | LibreOffice sans interface (`--headless --convert-to pdf`), profil et `HOME` dans le dossier de travail ; Markdown via pandoc |
| `compress_pdf` (nouveau) | 1 PDF | `quality` screen, ebook (défaut), printer | Ghostscript (`pdfwrite`) ; dit en une ligne si le PDF n'a pas maigri, sans rendre de fichier plus lourd |
| `ocr_pdf_or_image` (nouveau) | 1 PDF scanné (20 pages au plus) ou 1 image | | Tesseract (français + anglais), texte rendu en `.txt` |

- **Les noms de fichiers et les paramètres restent des données** : ils entrent dans le programme par un seul littéral
  JSON, `filejobs.check` refuse tout nom de tâche, type de fichier ou paramètre hors liste avant tout envoi
  (`tests/test_filejobs.py` : chaque tâche est un programme Python valide, arguments en données).
- **Durée** : les trois nouvelles tâches demandent 45 à 55 s au runner (son plafond est de 60 s), les autres gardent
  la limite ordinaire. Un programme absent de la machine (image non reconstruite) donne une phrase claire au modèle,
  jamais une trace.
- **Image du runner** (`deploy/runner/Dockerfile`) : `libreoffice-writer`, `libreoffice-impress`, `libreoffice-calc`,
  `fonts-liberation` et `tesseract-ocr-eng` ajoutés ; Ghostscript, Tesseract et pandoc y étaient déjà. **Le service
  Railway doit être reconstruit** pour que `office_to_pdf` fonctionne en ligne ; l'image n'a pas été construite ni
  déployée depuis l'environnement de développement.
- **Quand l'outil est proposé** : seulement si Bird Runner est configuré **et** que la conversation tient un fichier
  utilisable (pièce jointe, fichier que Bird vient de créer dans ce tour, image envoyée avec le message). Sans cela
  `file_job` n'est ni dans les outils ni dans le catalogue du routeur, et la page « Outils » le dit
  (`file_job_off`). Les fichiers livrés par Bird dans un tour **précédent** (document, figure d'un run, fichier
  converti) sont renvoyés par l'application et redeviennent des entrées, au même titre qu'une pièce jointe ; le
  livrable ouvert dans le canevas est converti dans sa version courante (`docs/HARNESS.md` § 32).
- **Fiche « Exécution »** : les images produites y apparaissent en aperçu (voir « Figures et images ») ; les
  fichiers en taille réelle sont dans les téléchargements de la réponse.

**Qui décide.** Le routeur (modèle) choisit `file_job` dans le catalogue ; `intents.file_job` n'est qu'un indice et
un filet de secours, qui lit aussi les noms des fichiers présents (un PDF seul ne propose jamais une fusion). Garde
contre les faux déclenchements connus : une question de méthode (« comment convertir un PDF en JPG ? »), une tâche
sur le **contenu** (« résume », « traduis », « analyse », « que dit la page 3 »), le texte du chat lui-même (« mets
ta réponse en PDF »), un programme à écrire. Une tâche demandée **avec** un travail sur le contenu (« résume ce PDF
et convertis-le en JPG ») : l'outil est proposé, rien n'est lancé d'avance, `read_file` reste disponible.

**Mesures (09/12/2026).** Banc des déclenchements : **22 128/22 128** (20 724/20 724 avant ; +1 404 cas :
`file_job` 94, `file_job_offered` 48, `file_job_cross` 1 262, les « non » et les demandes des autres familles avec
tous les types de fichiers présents ; aucune autre famille ne bouge). Tests : `tests/test_filejobs.py` (les dix
tâches sur un runner local réel, LibreOffice, Ghostscript et Tesseract compris), `tests/test_file_job.py` (indice,
conditions d'offre, tour complet « convertis ce PDF en JPG » avec un modèle scripté et un runner local : fichiers
JPEG remis, fiche avec aperçus, `read_file` non proposé). Exemples d'entraînement : `scripts/file_job_data.py`
(décisions du routeur avec et sans tâche, appels natifs `file_job` / `read_file`, gabarits tenus hors du banc),
cas du routeur : `scripts/router_eval.py --file-job`.

**Non mesuré.** Rien n'a pu être mesuré avec le modèle réel (pas d'accès à l'endpoint depuis l'environnement de
développement) : le choix de `file_job` par le routeur sans l'indice, les arguments qu'il écrit, la phrase de réponse
après la tâche. À lancer : `scripts/router_eval.py --file-job` avant / après le prochain réglage fin.

## Quand Bird utilise son ordinateur (règle du 09/12/2026)

L'ordinateur distant sert à ce qu'aucun autre outil ne fait, ou à ce qui est trop complexe pour eux. Un tour auquel
répond déjà un module (météo, carte, entreprise…), une fiche calculée (prêt, TVA, dates…), un graphique de Bird ou
un fichier Office ne reçoit ni `run_python` ni tâche de fichier (`turnchecks.native_first`). Exception : la personne
demande elle-même du Python (« en Python », « avec seaborn », « exécute »). Tout nouvel usage du Runner se demande
d'abord : un outil existant le fait-il déjà ?

Précision du même jour : quand le tour demande une manipulation de fichier (conversion, fusion, export…) pour
laquelle le Runner est le bon outil, la tâche de fichier reste offerte même si un autre outil répond aussi au tour.
Le Runner sert également aux actions trop complexes pour les outils natifs (analyse sur mesure, enchaînements).

Le plan de tâches du tour (`birds/harness/plan.py`) donne deux indices de plus, sans routeur : un livrable qu'écrit un
outil `make_*` ou `draft_email` (« fais une présentation », « rédige un mail »), et une tâche sur le CONTENU d'une
pièce jointe, que sert `read_file` (« résume ce PDF », « que dit la page 2 »). Gardent l'ordinateur : une tâche de
fichier reconnue (« passe ce CSV en Excel », « convertis ce PDF en JPG » : conversion sans perte, aucun outil ne la
fait), un calcul qu'aucun outil ne fait même avec un fichier demandé (« simule 10 000 lancers et fais un rapport »),
et tout ce que le plan ne reconnaît pas (« extrais les images de ce PDF »). Ce sont des indices : le modèle choisit
parmi les outils proposés. Mesure sur 26 tours types (harnais seul, modèle simulé) : l'ordinateur était proposé à
tort sur 8 tours (présentation, tableur, mail, document Word depuis un PDF, résumé, question et traduction d'une pièce
jointe, FR et EN), 0 après ; banc des déclenchements inchangé.

## La console : Bird travaille sur son ordinateur (`run_command`, 09/12/2026)

Bird ne se contente plus d'envoyer un programme : il peut **agir dans la console** de son ordinateur distant, commande
après commande, dans le dossier de travail de la conversation (les pièces jointes y sont, ce qu'une commande ou un
programme précédent a écrit aussi). Regarder avant d'agir (`ls -l`, `file`, `head`, `unzip -l`, `pdfinfo`), lancer un
outil en ligne de commande (`unzip`, `grep`, `jq`, `sqlite3`, `qpdf`, `ffmpeg`, `tesseract`…), vérifier ce
qu'un programme a produit puis continuer.

- **Outil** : `run_command {command}` (`birds/console_schemas.py`, `tools/actions.run_command`). Une ligne de shell
  POSIX, 4 000 caractères au plus ; mêmes isolement, quotas, limite de temps et absence de réseau qu'un programme. Rien
  ne tourne jamais sur la machine de l'application : sans Bird Runner, l'outil n'existe pas.
- **Quand il est proposé** (le modèle décide ensuite) : les mots de la personne appellent la console
  (`turnchecks.console_wanted` : « dans ta console », « exécute `wc -l` », « dézippe cette archive », « liste les
  fichiers du dossier de travail ») ; ou Bird a déjà lancé un programme dans le tour et poursuit son travail sur place.
  Jamais sur une question À PROPOS d'une commande (« comment utiliser grep ? »), ni sur un tour auquel un outil natif
  répond (règle ci-dessus). Un tour ordinaire garde le bloc d'outils entraîné tel quel.
- **Ce que la personne voit** : la console de Bird, une ligne `$ commande` par action, la sortie qui arrive en direct,
  l'état (terminé, erreur, temps dépassé) et les fichiers que CETTE commande a écrits, offerts en téléchargement.
- **Fichiers que seul l'ordinateur ouvre** : avec Bird Runner, le chat accepte en pièce jointe une archive (`.zip`,
  `.tar`, `.gz`, `.tgz`), une base (`.db`, `.sqlite`), un ancien fichier Office ou OpenDocument (`.doc`, `.xls`,
  `.ppt`, `.odt`, `.ods`, `.odp`, `.rtf`) ou un `.epub` (`runner.COMPUTER_FILES`, annoncés par `/api/health`
  « computer_files » ; refusés sans Runner, comme avant). Un tel fichier n'est jamais « lu » : `read_file` renvoie vers
  la console, le plan de tâches n'exige pas de lecture, et la console est proposée dès que le message en apporte un.
  Mêmes limites de taille que les autres pièces jointes binaires.
- **Garde-fous** : les 12 premières commandes d'un tour ne comptent pas dans la limite des actions (`max_console_commands`), les
  suivantes comptent comme `run_python` (5 actions au total, `max_side_effects`), soumis à accord après une page qui
  donnait des ordres (`guard.needs_approval`), sortie traitée comme contenu externe.
- **Mesure** : indice au banc des déclenchements (famille `console`, 18 oui / 20 non, `scripts/bench_console.py`) ;
  tours complets contre un vrai Runner local avec un modèle simulé (`tests/test_console.py`). Exemples
  d'entraînement : `scripts/console_data.py` (première commande d'un tour, FR et EN, intégrés au mélange d'outils).
  Entrée de catalogue du routeur : `console` (un indice, jamais un appel du harnais), offerte seulement quand le
  Runner est configuré ; choisie par le routeur, elle met `run_command` à disposition du tour même sans les mots de
  l'indice (`tests/test_console.py`). Reste à faire : mesure avec le vrai modèle.

## Audit du parcours web (09/12/2026)

Corrigé, un test par point (`tests/test_runner_web.py`, `tests/js/terminal.test.mjs`) :

- **Figure tracée par `run_python`** : plus de rappel « appelle make_chart » ni de phrase de remplacement après une
  figure rendue ; « bar chart » n'ouvre plus la recherche de lieux (bar).
- **Tâche sans résultat** : une phrase calme FR/EN et la raison (fichier vide, protégé par mot de passe, abîmé, trop
  lourd), une seule fiche, bouton Réessayer ; Runner injoignable ou endormi : trois nouveaux essais (1, 3, 6 s) puis
  « L'ordinateur distant de Bird n'a pas répondu ».
- **Fiches et étapes** : chaque fiche porte le rang de son exécution (`run`) ; à plusieurs exécutions, les images
  des premières partent d'abord quand l'événement dépasse sa taille, la dernière garde les siennes.
- **Navigateur** : une image de console = une seule URL blob, libérée à l'éviction (120 au plus).
- **Noms de fichiers** : accents repliés (`été.pdf` → `ete.pdf`), deux pièces du même nom gardées toutes les deux.
- **Résultats trop lourds** : un fichier au-delà de la limite d'envoi n'est plus annoncé ; le modèle sait qu'il n'a
  pas été remis.
- **LibreOffice** : profil durci écrit avant chaque conversion (macros désactivées, liens non mis à jour), en plus
  de `--norestore`, du réseau coupé et de l'espace de noms.
- **Studio** : `file_job` n'est plus un outil intégré des agents Studio (comme `run_python`).
- **Transferts** : fichiers envoyés et repris à trois de front sur une seule connexion. Mesure locale, 3 fichiers
  de 2 Mo à l'aller et au retour : 0,31 s avant, 0,20 à 0,24 s après (exécution nue : 0,05 s).

Vérifié sans changement : jeton exigé avant toute sortie en mode flux, sauvegarde des figures sans suivre de lien
symbolique, Ghostscript en `-dSAFER`, image abîmée donnée à Tesseract, séparation des sessions par conversation,
plafond de 5 actions par requête.

## Environnement de code : exécuter, observer, corriger (10/12/2026)

Bird écrit un programme, l'exécute sur son ordinateur, lit la vraie sortie ou la vraie erreur, se corrige et relance,
comme l'outil d'analyse des grands assistants.

### Choix : exécution côté serveur plutôt que Pyodide dans le navigateur

| | Bird Runner (retenu) | Pyodide auto-hébergé |
| --- | --- | --- |
| Vérification | le harnais lit un résultat signé par son propre ordinateur (jeton) | résultat renvoyé par le navigateur, invérifiable par le harnais |
| Boucle d'agent | côté serveur, sans aller-retour avec la page | il faudrait suspendre le tour en attendant la page |
| Bibliothèques | toute la pile scientifique, LibreOffice, Tesseract, ffmpeg | sous-ensemble compilé en WebAssembly, pas de LibreOffice |
| Fichiers joints | déjà dans le dossier de la conversation | à recopier dans le navigateur |
| Poids et CSP | rien pour la page | plusieurs Mo de paquets, `'wasm-unsafe-eval'` dans la CSP |
| Isolation | conteneur à part, réseau coupé, un dossier par conversation | bac à sable du navigateur |

Les trois façons d'utiliser Bird : **en ligne**, Bird Runner ; **Bird local** doit garder la même fonction en passant
par le relais de Bird (pas encore fait pour `run_python`) ; le **mode sécurisé** n'envoie rien dehors et aura son propre
bac à sable local (docs/SECURE_MODE.md).

### Ce que fait le harnais

- **Diagnostic** (`birds/harness/pyfix.py`) : avant l'envoi, `compile()` seul (jamais `exec`) attrape les erreurs de
  syntaxe sans aller-retour : la fiche dit « Non lancé : erreur de syntaxe ». Après un échec, la trace est lue : type
  d'erreur, ligne **du programme** (pas celle d'une bibliothèque, ni du lanceur du runner), lignes voisines, et un
  conseil précis : import manquant (`np` → `import numpy as np`), variable d'un appel précédent (nouveau processus,
  ou, état gardé, variable jamais créée), colonne inconnue (colonnes et séparateur réels du CSV, `sep=';'`), fichier absent (liste du
  dossier), virgule décimale (`decimal=','`), API retirée (`df.append` → `pd.concat`, `np.float`, styles seaborn…),
  `input()`, réseau coupé, temps ou mémoire dépassés. Le texte brut de la trace n'est gardé que si l'erreur n'est pas
  reconnue.
- **Boucle bornée** : 3 échecs de suite au plus par requête. Chaque échec dit « tentative n sur 3 » et demande le
  programme corrigé **entier** ; à la limite, l'outil refuse de relancer et le modèle doit répondre sans prétendre à un
  résultat. L'agent accorde les générations nécessaires à la correction au-delà de `max_steps` (et exécute désormais
  les appels d'outils de ces générations accordées : elles étaient perdues avant).
- **Programme collé** (« corrige mon code ») : `turnchecks.verify_wanted` repère un programme Python collé et une demande
  de vérification ; le harnais ajoute une note : lancer d'abord le programme tel quel, corriger, relancer pour vérifier.
  Le modèle décide ; la note n'est qu'un indice, banc `python_verify` (40 cas) contre les faux déclenchements.
- **Module** `run_code` au catalogue (famille données, indice) : garde `run_python` proposé même quand le routeur choisit
  un autre module.

### Fiche « Exécution »

La fiche reprend tout du résultat du runner : « Erreur repérée ligne 3 : … », « Bird corrige son programme (essai 2
sur 3) », puis la correction réussie (« Corrige KeyError ligne 3 ») avec les lignes modifiées et un bouton « Voir les
modifications » qui déplie le diff de la version précédente, ou « Bird s'arrête après 3 essais et explique ce qui
bloque ». Suites cliquables sous la réponse, tirées de la dernière exécution :
« Essaie autrement » après un échec, « Explique la correction », « Figure en PDF », « En fichier Excel », « En
graphique », « Code commenté » (FR/EN).

### Données, banc, mesures

- **Entraînement** : `scripts/python_fix_data.py` (tâche `python_fix`, générateur nommé, Apache-2.0, aucune donnée
  tierce). Chaque trace est exécutée pour de vrai : le premier programme échoue, le message d'outil est le texte exact
  du harnais, le correctif tourne, chaque nombre de la réponse vient de sa sortie. 19 gabarits, 32 traces en
  entraînement, 3 en évaluation (2 gabarits gardés à part). Intégré à `scripts/build_tools_mix.py`.
- **Banc des déclenchements** : 33 150 / 33 150 avant, 33 190 / 33 190 après (famille `python_verify` 40/40, console
  inchangée).
- **Évaluation hors ligne** `scripts/python_fix_eval.py` : 24 programmes fautifs fixes, exécutés sur un runner local ;
  on compare le texte rendu au modèle avant et après. Résultats dans `docs/measures/python-fix-2026-12-10.json`.

| mesure (24 cas) | avant | après |
| --- | --- | --- |
| type d'erreur nommé | 24 | 24 |
| ligne du programme donnée | 24 | 24 |
| code de la ligne montré | 24 | 24 |
| fait nécessaire à la correction présent (colonnes, séparateur, import, fichiers…) | 6 | 24 |
| budget de tentatives annoncé | 0 | 24 |
| retour complet | 0 | 24 |
| allers-retours au runner | 24 | 21 (3 erreurs de syntaxe vues avant l'envoi) |
| longueur médiane (caractères) | 269 | 495 |

Les « faits nécessaires » ont été définis par nous pour chaque cas. La vraie mesure, le **taux de réparation du
modèle en ligne** (`python_fix_eval.py --live URL`), reste à faire : aucun point d'accès du modèle n'a été appelé.

## État Python gardé entre les exécutions (10/12/2026)

Comme le REPL de Claude, Jupyter chez ChatGPT ou IPython chez Kimi, les appels `run_python` d'une même conversation
gardent désormais leurs **variables, fonctions, classes et imports** : un deuxième programme peut reprendre `df` ou
`total` calculés au premier, et une question de suivi (« et la somme des pairs ? ») repart de ce qui a été calculé.

- **Comment** (`birds/harness/pystate.py`) : rien ne change sur le runner déployé. Le harnais envoie le programme du
  modèle dans une petite enveloppe : avant, il remet ce que les exécutions précédentes ont gardé dans `.bird_state/`
  (dossier caché de la session, jamais listé ni rendu) : modules réimportés, `def` / `class` réexécutés depuis leur
  source, autres valeurs dépicklées une à une (une valeur abîmée est écartée, pas les autres) ; après, même en cas
  d'erreur (comme Jupyter), il sauvegarde ce qui peut l'être. Le programme tourne en `__main__` sous le nom
  `.bird_run.py` : traces et diagnostic (`pyfix`) voient ses propres lignes, jamais celles de l'enveloppe. Comme une
  cellule de notebook, la valeur d'une dernière expression nue (`sum(x)` sans `print`) est affichée.
- **Limites** : une valeur de plus de 32 Mo n'est pas gardée, ni au-delà de 100 Mo en tout ; fichiers ouverts,
  générateurs, sockets, figures non plus. Le modèle reçoit une note courte (« Kept for your next run_python call… »,
  « Not kept: fh (open file) »). L'état vit avec le dossier de session : 30 min après la dernière utilisation. Une
  exécution arrêtée (temps dépassé) ne sauvegarde rien ; l'état précédent reste. Un état illisible est effacé et le
  modèle en est prévenu. Le mode local sans runner ne garde pas d'état.
- **Sécurité** : le pickle est écrit et lu seulement dans le bac à sable de la session (même uid, réseau coupé,
  quotas inchangés) ; le harnais ne dépickle jamais rien. La seule information qui en sort est la dernière ligne
  `\x1eBIRD-STATE {json}`, retirée de la console en direct, de la fiche et du texte du modèle, et lue strictement
  (noms d'identifiants, raisons courtes, listes plafonnées) : un programme qui imprime une fausse ligne ne peut rien
  injecter d'autre que des noms valides.
- **Fiche « Exécution »** : une ligne discrète sous l'en-tête, « Reprend 3 variables de l'exécution précédente ·
  garde : df, total, f » (EN « Picks up 3 variables from the previous run · keeps: … »), ou « État Python
  réinitialisé » ; noms en `<code>`, tronqués sur 360 px, `aria-label` avec la phrase entière, clair/sombre.
- **Interrupteur** : `BIRD_PY_STATE=0|1` (prioritaire), sinon le champ `py_state` du profil de modèle (éteint par
  défaut ; le 4B est inchangé). Éteint, le programme envoyé est celui du modèle, octet pour octet (test).
- **Coût mesuré** : programme vide sur un runner local, 782 ms sans état, 704 ms avec (écart dans le bruit, < 150 ms).
- **Mesures en ligne** : `docs/measures/runner-agent-A-python-state-2026-12-10.md`.
