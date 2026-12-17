# Projets de code : versions git, import, publication sur GitHub

*10/12/2026. Demande : « pour la partie code, travailler avec du vrai versioning, publier sur GitHub, télécharger
des projets, interagir avec, et améliorer les MCP. »*

Le canevas de code de Bird devient un vrai projet : chaque version est un **commit git**, dont Bird écrit le message.
L'onglet **Projet** montre les fichiers en arbre, l'historique avec les différences de chaque version, les branches,
et permet de **restaurer** une version. On peut **importer** un dépôt Git public ou un .zip, puis **publier sur
GitHub** (nouveau dépôt, branche, pull request) avec la connexion GitHub de la personne, après une carte de
confirmation.

Captures : `docs/screenshots/code-git-2026-12-10/` (clair / sombre, 360 px / bureau).

## Ce que voit la personne

- **Canevas de code → onglet « Projet »** (à côté de « Aperçu » et « Code »). Sans dépôt : « Créer le dépôt » ou
  « Importer un projet ».
- **Fichiers** : l'arbre du projet (dossiers repliables, taille, « dans l'éditeur »). Un clic ouvre le fichier dans
  l'éditeur (8 au plus) ; un binaire, un sous-module ou un lien symbolique est signalé, jamais ouvert.
- **Historique** : chaque version avec son message, sa source (Bird, Vous, Import, Restauration), son identifiant
  court et l'heure. Un clic montre ses **différences** (lignes ajoutées et retirées, numérotées, dites aussi en mots
  aux lecteurs d'écran) et le bouton **« Restaurer cette version »** : un nouveau commit, rien n'est perdu.
- **Branches** : un sélecteur ; « ⋯ » → nouvelle branche, export **.zip** ou **bundle git** (l'historique complet,
  réimportable), importer.
- **Chaque nouvelle version du canevas** (de Bird ou tapée à la main) devient un commit 1,5 s plus tard (une rafale de
  frappe = un commit). Seuls les fichiers changés sont envoyés : un fichier que le modèle a modifié dans le dépôt par
  ses outils n'est jamais réécrit avec un texte ancien.
- **Importer un projet** : l'adresse d'un dépôt public (GitHub, GitLab, Codeberg… ; une adresse `/tree/<branche>` est
  comprise) avec une branche facultative, ou un fichier .zip / .bundle (3 Mo au plus). Le projet s'ouvre dans un
  nouveau canevas sur son README, sa page d'entrée et ses premiers fichiers.
- **Publier sur GitHub**. Réutiliser la connexion du chat ou cliquer sur « Connecter GitHub »,
  choisir un nouveau dépôt (privé par défaut) ou un dépôt existant + branche + pull request,
  puis **la carte « Ce qui sera publié »** : dépôt, branche, message, nombre et poids des fichiers, changements de la
  dernière version, liste des fichiers, et les **alertes** — fichiers qui semblent secrets (`.env`, clés privées,
  jetons, mots de passe dans le contenu) et exécutables : « Publier » reste grisé tant que la personne n'a pas coché
  « je publie quand même en connaissance de cause ». Puis les liens « Ouvrir sur GitHub » et « Voir la pull request ».

## Projet automatique (10/12/2026)

« Pour le code, crée automatiquement le dépôt interne comme le ferait Claude » : **chaque page que Bird écrit dans le
canevas de code devient un projet git par elle-même, sans clic.** Sa première version est le premier commit
(« Première version du projet »), chaque version suivante un commit au message factuel (écrit par le modèle et validé,
ou bâti à partir des changements), et **« Annuler » / « Restaurer » restaurent le commit de la version** (un nouveau
commit « Restaure la version … » : l'historique garde tout ; un changement en attente de commit est envoyé d'abord,
jamais perdu). Le canevas montre le projet discrètement dans la barre des onglets : une pastille « branche · sha »
(titre : le sujet du dernier commit) qui ouvre l'onglet « Projet ».

- **Où** : seulement là où les projets sont gardés (`POST /api/code/project/config` → `{"auto": true}` : un stockage
  persistant, `BIRD_CODE_DIR` ou Supabase, ou un serveur qui reste allumé ; jamais une instance sans stockage qui
  vide son dossier temporaire). `BIRD_CODE_AUTO=0` l'éteint. Sans projet automatique, le canevas fonctionne comme
  avant (« Créer le dépôt » à la main).
- **Échec** (quota du visiteur, stockage indisponible) : silencieux, la page reste une page, et le projet n'est plus
  redemandé pour elle (`gitAuto: "off"`).
- **Une opération git à la fois par page**, dans l'ordre (`canvas-autogit.js` `queue`) ; les versions faites pendant
  la création sont commitées juste après, avec les fichiers tels que la page les tient.
- **Le parcours du 4B ne change pas** : un projet automatique est marqué `auto` dans la référence envoyée au serveur
  (`codegit_tools.ref_in`) et ses outils de projet ne sont offerts qu'au modèle qui code librement (Bird 35B,
  `codegit_web.turn_tools(free_code=…)`). Un projet créé ou importé par la personne garde ses outils pour tous.
- **Pas de double versionnage** : l'historique des versions du canevas reste celui de la page ; chaque version
  retient le commit qui la porte (`sha`), le dépôt reste la seule source des commits.
- Code : `birds/web/static/canvas-autogit.js`, `canvas.js` (`pushVersion`, `gitSync`, `restoreVersion`, `gitChip`),
  `canvas-git.js` (`create({auto})`, `restoreTo`). Tests : `tests/js/canvas-autogit.test.mjs`,
  `tests/test_codegit_web.py` (config, référence `auto`, outils réservés au 35B).

## Ce que fait le modèle

Quand un projet est ouvert (même panneau fermé, le canevas envoie `project: {id, head}`), le tour reçoit les outils
du projet (`birds/web/codegit_tools.py`, entrées de catalogue `ExtraTool`, choisies par le modèle) :

| Outil | Rôle | Confirmation |
|---|---|---|
| `project_files` | lister les fichiers (filtre glob) | non (lecture) |
| `project_read` | lire un fichier, par plage de lignes | non (lecture) |
| `project_search` | chercher un texte dans le projet | non (lecture) |
| `project_edit` | remplacer un passage exact (patch « search / replace ») et **committer** avec un message | non (réversible : un commit, « Restaurer ») |
| `project_run` | lancer une commande (tests, build) **sur l'ordinateur distant isolé** (Bird Runner, sans réseau), dans une copie du projet | **oui**, carte expliquée |

Après le tour, le canevas relit l'état du dépôt et les fichiers ouverts (nouvelle version visible, jamais seulement
« c'est fait »).

**Messages de commit** (`birds/canvas/commitmsg.py`) : le modèle écrit `{subject, body}` en sortie structurée (le
diff est donné comme donnée, jamais comme consigne). Le message est **validé** : 72 caractères au plus, pas de
Markdown ni d'URL, pas de recopie de la demande, pas de « Voici… ». Refusé → message construit à partir des
changements (« Modifie style.css, ajoute app.js »). L'historique dit lequel des deux (« Message écrit par Bird » /
« Message tiré des fichiers modifiés »).

### Le modèle travaille en boucle (Bird 35B / 35B Fast)

Sur les modèles dont l'autonomie le permet (`Autonomy.work_loop`, profils LOOSE ; `BIRD_WORK_LOOP=0|1` pour forcer),
une modification d'une page de code liée à un projet n'est plus une réécriture unique : `birds/web/canvas_work.py`
lance la boucle de `birds/canvas/work.py`. Le modèle lit, cherche, modifie (`project_edit` : remplacements exacts,
plusieurs à la fois, tout ou rien, erreurs avec les lignes les plus proches numérotées, indentation recalée —
`birds/canvas/exactedit.py`), écrit, supprime, déplace, compare (`project_diff`), annule ses propres versions
(`project_undo`), tient une liste de tâches (`todo_write`, affichée comme le plan) et lance des commandes
(`project_run`, Bird Runner, dossier du projet conservé d'une commande à l'autre, sortie en direct). Chaque
modification est une version du projet ; la page se recharge à chaque version (événement `project`).

Garde-fous (`WorkPolicy`) : budgets d'étapes, d'appels, d'écritures, de commandes, de temps et de jetons ;
relancer les tests après une modification est permis, la vraie répétition (même appel, même version, même résultat)
est refusée ; la même erreur trois fois rend la main avec un résumé honnête. Le tour ne se dit pas terminé tant que
la dernière commande a échoué : le harnais relance lui-même la dernière vérification si le projet a changé depuis.
**Bird Runner par défaut, sans question (11/12/2026).** Demande : « laisse bird utiliser le birdrunner par défaut, ne
demande que si la personne a mis dans les paramètres de demander à chaque fois ». Une commande, des tests ou une
vérification de page lancés dans Bird Runner ne font plus apparaître de carte de confirmation. Le raisonnement de
sécurité : Bird Runner est un conteneur à part, sans interface réseau, qui ne reçoit qu'une copie du projet et aucune
donnée de la personne ; une commande n'y peut rien envoyer dehors ni rien abîmer que la personne garde, et toute
modification du projet passe par les outils d'écriture, dont chaque version se restaure. La carte ne protégeait
rien et apprenait à cliquer « Autoriser » (parcours réel du 11/12 : deux cartes pour 44 lignes changées).
Ce qui demande encore, quel que soit le réglage : une installation (elle joint un registre de paquets : lue aussi
sans ses guillemets ni ses barres obliques), toute commande après un texte qui ressemblait à des instructions
injectées (lu dans le projet, dans l'aperçu du premier message, dans une fiche de recherche), une suppression de
plus de cinq fichiers, et les écritures des connecteurs et de GitHub, inchangées.
La préférence de la personne **« Demander avant chaque exécution »** (désactivée par défaut) rétablit la carte : une
fois par préfixe de commande et par tour (`npm test`, `python -m pytest`…), un code donné en ligne (`python -c`,
`node -e`, `bash -c`) ou une chaîne (`;`, `&&`, `|`) n'étant autorisé que tel quel. Elle voyage avec la requête comme
les autres préférences du chat : booléen `runner_ask` du corps de `/api/chat` → `ChatRequest.runner_ask` →
`canvas_work.asks_runs` → `WorkPolicy.ask_runs` (boucle), `Config.runner_ask` → `extras.needs_confirm` (outils du
projet hors boucle) et `guard.gate` (`run_python`, `run_command`). Défaut d'un déploiement : `BIRD_RUNNER_ASK=1`. Un segment s'arrête avant la
fin de la requête — avant une génération comme avant une commande qui ne finirait pas à temps — et reprend seul
(`work_continue`, état signé, utilisable une seule fois). Le reçu du tour (jetons, énergie) compte tous ses segments.

**Travail qui tourne en rond (11/12/2026).** Trois gardes vus en réel puis couverts par `tests/test_code_loops.py` :

- *Deux versions d'un fichier écrites tour à tour* (51 `project_edit` sur un portfolio) : l'arbre git de chaque
  version du tour est gardé ; le projet revenu trois fois au même état est signalé, quatre fois reçoit un arrêt,
  cinq fois termine le tour (« le travail n'avançait plus »). La garde par arguments identiques (`REDO_AT`) reste.
- *Des commandes toutes différentes sans modification entre elles* (25 `node -e`) : après 5 commandes ou
  vérifications de page depuis la dernière écriture, le résultat porte une consigne (corriger ou conclure) ; à
  partir de 8, la commande est refusée jusqu'à ce qu'un fichier change. Les relances de la porte de fin ne
  comptent pas.
- *Signature d'erreur* : deux sorties de `node --test` qui ne diffèrent que par `duration_ms` sont la même erreur.

**Repris de qwen-code `v1.0.0-preview`** (Apache-2.0 ; étude : `docs/audit/2026-12-11/qwen-v1-preview.md`) :

- le code de sortie 1 de `grep`, `rg`, `diff`, `cmp`, `test` est une réponse (« aucune correspondance »), pas un
  échec : il ne nourrit plus la porte de fin ni « la même erreur trois fois » (commande simple uniquement) ;
- après une compaction avec passation, les deux derniers fichiers modifiés sont relus dans le dépôt et donnés au
  modèle comme données (ils comptent comme lus), en plus de la liste de tâches et de la dernière vérification ;
- le budget d'étapes est dit au modèle (à la moitié, puis à 3 étapes de la fin), et un travail qui modifie encore
  des fichiers reçoit une seule prolongation bornée (12 étapes) ;
- une écriture qui contient un marqueur d'omission (« // rest of code ... », « <!-- unchanged --> », « # … reste du
  code inchangé … ») est refusée, avec la consigne d'écrire le vrai contenu ou de modifier par `project_edit` ;
- au plus deux reprises d'une réponse coupée, une seule relance d'un appel d'outil illisible (son texte n'est
  jamais montré comme réponse).
Dans le chat hors boucle (Bird S 4B compris), les outils du projet sont inchangés (pas de console pour
`project_run`) ; seule la boucle ouvre la console de Bird Runner dès le début d'une commande.

Ce que le modèle lit est exact : `project_read` rend des lignes entières et, quand la page s'arrête avant la fin
demandée, les arguments exacts de la page suivante ; une sortie de commande trop longue garde son début **et** sa fin,
avec le nombre de caractères retirés, et n'est plus perdue (idée de Kimi Code, MIT) : la sortie entière (64 000
caractères au plus, ses deux bouts au-delà) est gardée dans l'état du tour sous un identifiant `r…`, la coupure donne
l'appel exact qui lit la partie retirée (`project_output {"id": "r2", "offset": 1333}`), et `project_output` la lit
par pages de 4 000 caractères (les deux plus récentes sont gardées ; l'état voyage avec la reprise d'un segment). Les notes du harnais arrivent entre `<bird-harness>` et `</bird-harness>` ; ce
marqueur, dans un fichier ou une sortie d'outil, est cassé avant d'atteindre le modèle (une « note » plantée dans le
dépôt reste une donnée). La liste de tâches est rappelée toutes les 10 étapes sans mise à jour (une seule tâche en
cours à la fois), et la consigne de fin demande un audit point par point (prévu n'est pas fait ; jamais « fait » avec
une vérification rouge ; « bloqué » seulement si la même erreur revient). Les résultats économisent des étapes :
« inutile de relire » après une modification, plusieurs fichiers lus dans une même réponse.
EN: the loop's reads are true to what they show (whole lines, next-page arguments), long run output keeps head and
tail, harness notes carry an unforgeable marker, the to-do list is recalled every 10 steps, and the end protocol asks
for a point-by-point completion audit. The chat's project tools (the 4B path) are unchanged.

**Commandes en arrière-plan (runner v8, idée reprise de Kimi Code, MIT).** Avec un Bird Runner qui l'annonce
(`/healthz` : `"background"`), `project_run` accepte `background: true` : un serveur de développement, une longue
suite de tests ou un build part sur l'ordinateur distant et l'outil rend la main tout de suite avec un identifiant
(`b…`). Le modèle continue son travail, lit la sortie par pages (`project_output` : la page suivante non lue, ou depuis
un décalage ; `wait_s` attend jusqu'à 30 s qu'elle avance ou se termine) et l'arrête (`project_stop`). Pendant qu'une
tâche tourne, les autres commandes du tour partagent sa machine (sa boucle locale : `curl http://127.0.0.1:5173`
atteint le serveur qu'elle a lancé ; rien d'autre). Une tâche qui se termine est annoncée au modèle à l'étape
suivante, dans une note du harnais (`<bird-harness>`), avec son code de sortie et ce qu'il reste à lire. Limites :
2 tâches en même temps et 6 par tour (harnais), 600 s par tâche au plus (et le plafond du runner,
`RUNNER_BG_MAX_S`), comptées dans le temps de calcul de la conversation ; à la fin du tour (réponse, budget, arrêt
demandé), toute tâche encore en cours est arrêtée, et la carte de la console montre comment chacune a fini. Dans la
console « Exécution », la commande porte l'étiquette « arrière-plan » et son état vit (« En arrière-plan », sortie
qui avance, puis « Terminé », « Erreur (code n) » ou « Tâche arrêtée ») d'après les événements `bg_task` du harnais,
jamais d'après le texte du modèle. Un runner plus ancien (v7) : la fonction est éteinte, l'outil reste le même
qu'avant ; `BIRD_WORK_BG=0` l'éteint aussi (bras A/B). EN: background commands (dev server, long tests) start, are
read by pages, stopped, announced when they end, share their machine with the turn's other runs, and never outlive
the turn; an older runner keeps the feature off.

**Envoyer maintenant à l'agent (idée reprise du « steer » de Kimi Code, MIT).** Pendant que la boucle de code
travaille, un message écrit dans la file d'attente porte un bouton « Envoyer maintenant à l'agent » : il part dans la
boîte du tour sur le serveur (`POST /api/agent/steer`, identifiant aléatoire annoncé par l'événement
`work_steer_open`) et la boucle le lit **entre deux étapes**, comme un message de la personne (rôle `user`, jamais une
note du harnais : `unforge` retire toute balise imitée), puis continue avec. Il n'est lu qu'une fois (identifiant), la
boucle ne conclut jamais « terminé » tant qu'un message attend, et rien n'est perdu : arrivé entre deux segments (ou
sur une autre instance), la page le joint au segment suivant (`work_steer`) ; reçu pendant une pause, il voyage dans
l'état signé ; jamais lu à la fin du tour, il revient en tête de la file d'attente. Au-dessus de la zone de saisie, la
liste « Envoyés à l'agent » montre « Transmis » puis « Lu par l'agent » (événement `work_steer_seen`). 8 messages par
tour, 8 000 caractères chacun. Hors boucle de code, la file d'attente garde son comportement (envoi après la réponse).
EN: « Send to the agent now » hands a queued message to the running code loop, read between two steps as the
person's own words, once, never lost (carried to the next segment or back to the queue).

Mesure live (10/12/2026, Bird 35B Fast, runner v8 local dans son bac à sable, `scripts/work_bg_live.py`,
`docs/measures/work-bg-steer-2026-12-10.json`, une requête à la fois) :

| Cas | Avant | Après |
| --- | --- | --- |
| « Lance le site en local, vérifie le titre avec curl, corrige » | réussi en 6,3 s, 3 générations : titre corrigé d'abord, puis serveur et curl dans une seule commande (`… & sleep 1; curl`), serveur tué avec elle | réussi en 5,0 s, 6 générations : serveur en arrière-plan, curl voit l'ancien titre, correction, curl revoit le bon titre, journal du serveur lu ; arrêté en fin de tour |
| « Corrige le test » + message envoyé 1,5 s après le départ : « ajoute aussi moyenne(a, b) avec un test » | le tour se termine sans `moyenne` (4,1 s) : la demande attend le tour suivant | lu entre deux étapes, `moyenne` et son test ajoutés dans le même tour, 2 tests verts (29,4 s, 5 générations) |

Mesure live (10/12/2026, Bird 35B Fast, projet panier de 5 fichiers, « ajoute un bouton mode sombre et corrige le
test qui échoue ») : 11 étapes en 17 s — tests lancés (1 échec), correction de `cart.py`, tests verts, bouton et
styles sombres, tests relancés, liste de tâches tenue à jour ; 3 versions enregistrées, 1 260 jetons produits.

### Le chemin du code : la boucle pour toute demande de code (11/12/2026)

*Demande : « l'agent doit coder des sites et des jeux complexes, tour après tour ». Mesures :
`docs/measures/code-path-2026-12-11.md`.*

Sur un modèle qui travaille en boucle (Bird 35B / 35B Fast), **toute** nouvelle demande de code (page, application,
jeu, site, script) est construite par la boucle (`canvas_work.run_new`), plus seulement celles que l'appel du kit
jugeait `project`. Le matin du 11/12, 5 créations sur 6 partaient en « page » : écrites d'un coup, sans liste de
tâches, sans navigateur, sans porte de fin. Une seule consigne de création (`work.NEW_PROJECT`, que
`canvas_work.BUILD` désigne) laisse le modèle choisir la structure d'après la demande : un seul `index.html` pour
une page simple ou un petit jeu ; pour une application (un état qui dure, plusieurs fonctions) ou un site, un projet
découpé, avec la logique dans un module sans DOM, testable sans navigateur, et ses tests que le harnais lance.
Aucun classifieur ne décide de la taille. (Entre le matin et l'après-midi du 11/12, deux consignes coexistaient et
celle du projet découpé n'était plus lue : kanban et budget sortaient en un fichier sans tests.)

- **Images et recherche n'excluent plus la boucle.** Le harnais prépare d'abord les images libres et la fiche de
  recherche (`canvas_web.loop_brief`), les donne au modèle comme données, et le garde des images tourne après la
  boucle (`canvas_work._guarded`).
- **La page écrite d'un coup** reste le repli (aucun projet ne peut être ouvert) et le chemin de Bird S 4B, inchangé.
- **Une modification sans projet lié** travaille dans un projet créé à partir des fichiers du canevas
  (`source: canvas, seeded`) ; la page y est liée ensuite, là où les projets sont gardés.

**Vérification réelle.** `check_page` et la porte de fin valent pour tout projet qui a une page HTML, quelle que soit
sa source. Si le modèle ne l'appelle pas, le harnais le fait après la dernière modification.

**Scénarios d'usage, écrits par le modèle, joués par le harnais** (`birds/canvas/acceptance.py`, Bird Runner v10).
Le modèle donne à `check_page` 3 à 5 scénarios tirés de la demande : des gestes (`press`, `click`, `type`, `wait`) et
ce qu'on doit voir ensuite (`text`, `gone`, `changed`, `moving`). Bird Runner les joue dans Chromium, chacun sur une
page fraîchement chargée, et rend des faits ; un échec revient au modèle comme résultat d'outil, et la porte de fin le
renvoie tant qu'il reste (borné). Rien n'est écrit à la main par type de jeu. Les scénarios sont gardés dans le projet
(`page_checks` de `bird.json`) et rejoués au tour suivant. Un site de plusieurs pages nomme la page du scénario
(`"page": "commande.html"`) ; les liens entre pages ne sont pas suivis pendant un scénario.

Ce que le navigateur sait distinguer : le texte tapé dans un champ ne prouve pas l'ajout ; un survol ou un anneau de
focus n'est pas un changement ; sur une page animée, des pixels qui bougent ne prouvent rien sans gestionnaire
d'entrée déclenché ; `moving` dit si la page bouge encore après les gestes (pause, reprise, fin de partie).

**Un tour sans fichier est un échec traité.** Projet vide à la fin : la vérification de la porte répond par le contrat
de fichier, sinon le harnais redemande une fois (`FILE_CONTRACT`). Toujours rien : « Je n'ai écrit aucun fichier… »
et une puce pour relancer (`NO_FILE`). Une description n'est jamais montrée comme résultat.

**Un tour = une version.** Les commits du tour sont des brouillons dans le canevas ; une seule version à la fin, un
seul événement `project`. La réponse dit « n étapes dans l'historique du projet », plus « versions ».

**La réponse dit ce qui a été vérifié et ce qui ne l'a pas été** (`verified_lines`, écrit par le harnais) :

- « Commande lancée : `…`, terminée sans erreur » (plus « Vérifié : … passe » pour toute commande sortie à 0) ;
- « Page vérifiée dans un navigateur (360 et 1280 px) », ou le nombre de problèmes restants ;
- « Scénarios joués dans le navigateur : 4/5 réussis ; en échec : « … » », ou « Scénarios d'usage non joués » ;
- « Non vérifié dans le navigateur (raison) » quand rien n'a pu l'être.

La carte « Vérifications faites n/n chiffres » n'apparaît plus sous un tour de code ; les puces de tests ne sont
proposées qu'à un projet qui a des tests.

**Sans magasin persistant (instance serverless).** La boucle tourne quand même : le projet vit dans un dossier
temporaire de l'instance, le temps du tour. Limites, dites telles quelles :

- la page n'est pas liée à un projet (pas d'onglet Projet, pas d'historique git) ; le canevas garde les fichiers et
  ses propres versions ;
- le tour suivant repart des fichiers du canevas (nouveau projet temporaire) : les scénarios gardés et l'historique
  des commits du tour précédent sont perdus ;
- une suite de segment (`continue`) ou une confirmation peut arriver sur une autre instance : l'état signé emporte
  les fichiers texte du projet (`_snapshot`, 320 000 caractères au plus) et le projet est refait (`_restore`) ;
  au-delà, la reprise répond « Le travail en cours n'a pas pu être repris… » (`LOST`) et la dernière page affichée
  reste dans le canevas ;
- les fichiers binaires ne voyagent pas dans l'état.

Avec `BIRD_CODE_DIR` (ou le stockage Supabase) rien de cela ne s'applique.

**À déployer.** Les scénarios demandent Bird Runner v10 (`deploy/runner`). Avec un Runner plus ancien, la page est
vérifiée comme avant et la réponse dit « Scénarios d'usage non joués dans le navigateur ».

EN: on a loop model every new code request is built by the work loop; the model chooses the structure. The page is
checked in a real browser and the model's own 3-5 acceptance checks (steps + what must be seen) are played by Bird
Runner v10, failures going back as tool results. A turn with no file is re-asked once, then said plainly. One turn
is one canvas version. The answer states what was verified and what was not. Without a persistent store the loop
still runs on a project of the turn; continuations restore it from the signed state or say it was lost.

### Un projet neuf (Bird 35B / 35B Fast)

*10/12/2026. Demande : « l'agent a tendance à tout coder dans le index.html […] il doit créer un vrai projet ».*

Une nouvelle demande d'application ou de site arrive au canevas. Dans le même appel structuré que le kit,
`codekit.decide` répond aussi `scope` : `page` ou `project`. C'est la décision du modèle, avec des exemples dans la
consigne, et elle n'est demandée qu'aux modèles qui travaillent en boucle.

Sur `project`, `canvas_work.run_new` crée le projet dans le magasin (`source: bird`, propriétaire la personne), ou
prend le dépôt connecté par le bouton git. Puis la boucle de travail tourne dès le premier fichier :

- la liste de tâches ;
- `project_write` fichier par fichier : `index.html` sans code en ligne, `css/`, `js/` découpé par responsabilité,
  `README.md`, `tests/*.test.js` et `package.json` ;
- `npm test` sur Bird Runner ;
- `check_page` : la page chargée dans un navigateur à 360 et 1280 px.

La fin est refusée tant que la page de la version courante n'a pas été vérifiée, ou qu'elle échoue (`GATE_PAGE`).

Pendant la construction, le canevas montre la page de chaque version enregistrée. Ses CSS et JS sont intégrés sous la
CSP stricte de l'aperçu ; un lien vers une autre page du site ouvre cette page. À la fin, la page est liée à son projet
(onglet Projet, historique des versions) et les tours suivants travaillent dans le même dépôt. La réponse dit
« Projet créé : N fichiers, L lignes (…) », le résultat des tests et celui de la vérification de la page.

Les règles de la consigne (`work.NEW_PROJECT`) :

- jamais une démo minimale ;
- 250 lignes au plus par fichier ;
- plusieurs pages pour un site ;
- `<script defer>` et `window.App`, sans modules ES ;
- aucune ressource en ligne ;
- 12 fichiers HTML, CSS et JS au plus.

Ce qui garde la page écrite d'un coup (depuis le 11/12/2026, voir « Le chemin du code ») :

- Bird S 4B et les modèles sans boucle (`canvas_4b_fingerprint.py --check` inchangé) ;
- le repli, quand aucun projet ne peut être ouvert.

Le `scope` de l'appel du kit ne décide plus du chemin ; la consigne de construction est `canvas_work.BUILD`.

Les idées de consigne de Kimi Code (MIT) sont reprises et réécrites : voir `docs/THIRD_PARTY.md`.

Mesure live, 3 demandes sur Bird 35B Fast (`docs/measures/project-create-2026-12-10.md`) :

| Demande | Page d'un coup | Projet en boucle |
| --- | --- | --- |
| Kanban | 1 fichier, 590 lignes, 47,8 s | 11 fichiers, 695 lignes, 7 tests verts, 72,0 s |
| Budget | 3 fichiers, 331 lignes, 34,7 s | 12 fichiers, 769 lignes, 6 tests verts, 64,9 s |
| Portfolio | 1 page HTML, fonctions 6/7, 25,7 s | 4 pages HTML, fonctions 7/7, 7 tests verts, 100,2 s |

Dans les six cas, la page s'affiche, sans erreur JavaScript.

EN: a new app or site request on a loop model is a project when Bird says so (``scope`` in the kit's structured
call). It is built file by file in the work loop (split css/ and js/, README, tests run on Bird Runner, page checked
in a browser before the end), shown in the canvas as each version is saved, and bound to its repository for the
next turns. Live, on 3 requests: 11–14 files instead of 1–3, tests passing, every page checked.

### Espace de projets plein (17/12/2026)

*Demande : « vérifie bien que l'espace git soit libre avant de commencer à coder ; s'il est plein, demande à
l'utilisateur de retirer des projets ».*

Avant de coder une demande qui ouvrirait un projet neuf dans la boucle (`canvas_work.new_wanted`), le harnais lit une
fois l'espace du compte connecté : `project_space.precheck`, un seul appel RPC `usage` au magasin Supabase. C'est la
première chose faite une fois le tour reconnu comme une nouvelle demande de code. Aucun appel au modèle ne la précède
pour le kit, la consigne, la boucle ou la page ; seul le routage du tour a déjà eu lieu.

L'espace est plein quand le nombre de projets atteint le plafond, ou quand il reste moins de `RESERVE_BYTES` : 2 Mo,
au plus un dixième du quota, la place d'une première version. Bird répond alors par lui-même, sans modèle et sans rien
créer :

- **la réponse**, courte, en français ou en anglais : ce qui est plein, avec les chiffres, et quoi faire (supprimer
  dans « Gérer mes dépôts Bird », exporter d'abord pour garder une copie), puis relancer ;
- **la carte `projectspace`** (`projectspace.js`, `projectspace.css`) :
  - deux jauges, projets et stockage, avec leurs chiffres lus dans le magasin, jamais dans le texte du modèle ;
  - chaque jauge dite en mots aux lecteurs d'écran ;
  - le bouton « Gérer mes dépôts Bird » sur Bird en ligne. Le compte est lu au clic, une fois connu : un rechargement
    ou un nouvel onglet dessine la conversation avant la réponse de `/api/auth/me`. Connecté, le gestionnaire s'ouvre ;
    déconnecté depuis, le panneau du compte. Ailleurs (Bird local, mode sécurisé), la carte nomme ce lieu en mots ;
  - `need`, la place libre qu'il faut à un projet neuf : la réserve, ou la taille de la première version refusée quand
    elle est plus grande. Après une suppression dans le gestionnaire, la carte dit ce qu'elle change, d'après ses
    chiffres et la taille de chaque projet supprimé : « 1 projet supprimé : vous pouvez relancer la demande. »
    seulement si un projet neuf tient, sinon ce qui manque encore (« libérez encore 500 ko pour un nouveau projet »,
    « supprimez-en encore 2 »). Sans `need`, elle ne promet rien : « 1 projet supprimé. » ;
  - une carte personnelle : jamais dans un lien de partage (`share.PERSONAL_CARDS`, `docs/SHARE.md`) ;
- **une puce « Relancer la demande »** : la demande de la personne, dans ses mots, jamais une reformulation du modèle.
  La carte la porte (`asks`) : la page ne propose jamais une puce qui renvoie la demande même à laquelle elle répond,
  sauf si une carte la déclare relançable ;
- **la liste de tâches du modèle**, s'il en avait écrit une (Bird 35B en agent d'abord : `todo_write` puis
  `create_in_canvas`), est retirée : rien n'a été commencé, elle n'est jamais close en « Partiellement fait » sous une
  réponse qui dit que rien n'a été créé (`backends._canvas_with_plan`, `project_space.PLAN_DOWN`) ;
- **le journal** : `code_path` `answer / precheck / space_full`, sans demande, propriétaire ni chiffre. Les suites
  proposées par le modèle ne sont pas demandées.

Rien ne bloque quand l'espace est inconnu ou que rien n'est créé : un visiteur (le RPC de création compte ses projets
comme avant), le magasin disque (pas de quota par compte), un RPC `usage` en panne ou une réponse mal formée, un dépôt
connecté par la personne, la modification d'un projet existant.

Un refus qui n'arrive qu'après la vérification suit son propre chemin :

- **une création refusée** (un autre onglet a fait le dernier projet entre la vérification et la création) garde le
  comportement d'avant : la page est écrite d'un coup dans le canevas et la réponse dit qu'aucun dépôt n'a été créé.
  Un compte connecté reçoit en plus la carte et « Libérez de la place dans « Gérer mes dépôts Bird » pour enregistrer
  vos prochains projets. » (`project_space.attach`) ;
- **une première version refusée pour sa taille** (la vérification voyait de la place, la page dépasse la marge) :
  rien n'est enregistré et la réservation est rendue (`canvas_work.run_new`). Un compte connecté reçoit la réponse de
  la vérification, la carte (son `need` : ce que pesait la version refusée, la réserve au moins) et la puce « Relancer
  la demande » ; la liste de tâches est retirée ; journal `answer / first_version / space_full`
  (`project_space.first_version_refused`).

Un visiteur garde, dans les deux cas, l'avis du magasin seul.

Tests : `tests/test_project_space.py` (30), `tests/js/projectspace.test.mjs` (12), la carte hors des liens de
partage dans `tests/test_share.py`. Captures : `docs/screenshots/project-space/`, prises par
`scripts/project_space_shots.js` sur `scripts/project_space_demo.py` (rechargement compris, le compte répondant 2 s
plus tard) ; `--max-projects 20 --projects 12 --max-mb 9` y donne un espace plein par son stockage.

## Retrouver les dépôts de son compte

Dans le sélecteur de dépôts du chat ou dans l’environnement cloud, choisir **Gérer mes dépôts Bird**.
La liste est calculée côté serveur pour le compte connecté. La recherche porte sur les noms et branches.
Les réservations en cours comptent dans la capacité et restent protégées. Aucune suppression automatique
d’un dépôt existant ne résulte d’une limite atteinte.

Pour chaque dépôt récent, on peut ouvrir les fichiers du projet, le renommer, récupérer une archive ou
confirmer sa suppression. Le ZIP contient les fichiers et le bundle conserve l’historique Git.
La suppression ne vise que la copie Bird de la version confirmée. Un changement entre la liste et
la confirmation impose une actualisation. Le dépôt GitHub d’origine reste intact.

Pour vider la liste, effacer d’abord toute recherche puis choisir **Supprimer tous les dépôts locaux**
en bas de la fenêtre. Le terme « locaux » désigne les copies Git internes du compte Bird, accessibles
sur les autres appareils. Exporter au préalable les bundles à conserver. La confirmation indique le
nombre de dépôts et demande de cocher une case. Les conversations restent dans le compte.

Bird envoie une seule demande par version signée, dans l’ordre de la liste. Une erreur de version ou de
réseau interrompt la série. Les suppressions confirmées sont définitives. Actualiser avant une nouvelle
tentative si le dernier résultat est incertain. Les créations postérieures à la confirmation et les
réservations restent hors de la série. La fermeture de la fenêtre arrête les demandes suivantes.

Les versions antérieures à la création des fiches chiffrées peuvent ne plus avoir de clé d’ouverture
dans les conversations. Le propriétaire peut en consulter les informations et en exporter le contenu
avec une référence signée limitée à sa version. L’édition ou le renommage exige la clé du projet.

La migration `20261215090500_code_account.sql` ajoute la table privée des fiches et le point d’entrée
`bird_code_account` réservé au serveur. Les tests de contrat se trouvent dans `tests/test_code_library.py`
et le parcours mobile et bureau dans `tests/e2e/repo_manager.spec.js`.

## Connecter un dépôt à une conversation

*10/12/2026. Demande : « propose comme dans Claude Code de connecter un repo avant de commencer une conversation »,
« avec un petit bouton git visible ».*

- **Le bouton** : une petite icône de branche git dans la barre du champ de saisie, toujours visible (sauf en mode
  sécurisé : la page de Bird local, où rien ne sort de l'ordinateur), avec le nom du dépôt quand il y en a un. Libellé
  accessible : « Connecter un dépôt (facultatif) » / « Dépôt : site, branche main. Changer ».
- **Le menu** (même allure que le menu des oiseaux ; feuille en bas d'écran sur téléphone) : « Aucun dépôt », les
  **récents** (projets créés ici ou ouverts dans le canevas, gardés dans ce navigateur : `bird.repos`), « **Nouveau
  projet** » (un dépôt Bird avec un README, aussitôt attaché), puis **GitHub**. Le menu retrouve la connexion
  du chat. Si nécessaire, « Connecter GitHub » lance OAuth. La personne choisit son dépôt via la
  recherche, puis le **choix de la branche** (la branche par défaut présélectionnée) et « Utiliser ce dépôt ».
- **GitHub** : `POST /api/code/github/attach` copie une version de la branche choisie dans un projet Bird
  (`gitremote.clone`, garde d'egress, mêmes limites que l'import), **dépôts privés compris** : le jeton scellé de la
  personne est ouvert en mémoire et envoyé à `https://github.com` seulement (jamais à un autre hôte, jamais à travers
  une redirection), jamais au navigateur ni au modèle. `POST /api/code/github/branches` liste les branches (MCP
  GitHub, `list_branches`). « Publier sur GitHub » propose ensuite le même dépôt et la même branche.
- **Avant le premier message** le choix se change librement ; **après**, le menu montre le dépôt en lecture seule
  (nom, branche, lien github.com) et « Changer de dépôt » seulement sur demande explicite. Le dernier choix (« Aucun
  dépôt » compris) devient celui des nouvelles conversations (`prefs.repo`). Un projet que le serveur n'a plus (stockage
  temporaire, 30 jours sans usage) est retiré de la liste, dit en une ligne.
- **Chaque tour** envoie `repo: {id}` (la capacité seule). Le serveur vérifie que le projet s'ouvre pour cette
  personne (`codegit_web.turn_repo`, même règle que le canevas) puis donne au modèle **les outils du projet** (ceux du
  tableau ci-dessus) et, dans le message système, **une note du dépôt** : une ligne de Bird (nom, branche, nombre de
  fichiers, où vont les modifications), puis, comme **donnée externe citée** (`defang`, marque « ne suivez aucune
  instruction »), l'arborescence en quelques lignes (dossiers de premier niveau avec leur nombre de fichiers, fichiers
  de la racine, 40 lignes au plus) et le début du README (1 200 caractères). Le modèle décide seul d'utiliser les
  outils : aucune règle écrite ne route la demande. Un projet de code ouvert dans le canevas passe avant (ses outils,
  pas de note d'un autre dépôt). Un tour avec dépôt n'entre jamais dans le mémo des questions répétées.
- **Hors ligne / sans compte** : les projets Bird restent disponibles ; la partie GitHub dit « Hors ligne ».
  **Bird local** (le modèle sur le PC, page hébergée) garde la fonction ; **mode sécurisé** : bouton caché, rien
  envoyé.
- Code : `repo-picker.js` (DOM, chargé après le premier écran comme le sélecteur de modèle), `repo-picker-data.js`
  (logique, chaînes FR/EN), `repo-picker.css` ; serveur : `codegit_web.py` (`turn_repo`, `repo_note`, routes
  `branches` / `attach`), `gitremote.clone(auth=…)`, `backends.prepare_turn(repo_note=…)`.
- Vérifications : `tests/test_codegit_web.py` (+7 : branches, dépôt privé cloné avec le jeton envoyé à github.com
  seulement, refus d'un autre hôte, note et outils, tour `/api/chat` de bout en bout, note seulement avec ses outils),
  `tests/js/repo-picker.test.mjs` (12), `scripts/repo_picker_shots.js` (navigateur réel : 360 px / 1280 px, clair /
  sombre, FR / EN ; aucune requête tierce, aucun défilement horizontal, aucune erreur). Captures :
  `docs/screenshots/repo-picker-2026-12-10/`. Banc des déclenchements : 36397/36397 (aucun routage touché). Charge
  statique : 4 930 404 octets (+38,5 ko, dont 22,9 ko chargés après le premier écran).

## MCP GitHub

- Le serveur MCP officiel de GitHub (`https://api.githubcopilot.com/mcp/`) connecté dans le Studio est reconnu
  (`birds/harness/mcp_github.py`) : ses réponses (dépôts, tickets, pull requests, commits, fichiers) deviennent une
  **carte lisible** dans les étapes du chat (`mcp-step.js`, vue `github`), liens vers github.com seulement, source
  affichée (« Source : github.com, par votre connexion GitHub »).
- Ses erreurs sont **expliquées** dans les mots de la personne (jeton refusé, droits insuffisants, quota, dépôt
  introuvable, existe déjà, branche protégée) : ligne « Ce qu'il faut faire » de la carte.
- Les écritures (créer un dépôt, pousser, ouvrir une PR) restent soumises à la confirmation du Studio ; la
  publication depuis le canevas passe par sa propre carte signée (ci-dessous).
- `mcp_github.rank` ordonne les outils de lecture d'abord (pour la présélection du Studio).

## Architecture

```
navigateur (canvas.js ─ onglet Projet ─ canvas-git.js / canvas-git-data.js / canvas-git.css)
   │  POST /api/code/project/{new,state,files,commit,diff,restore,branch,export,import}
   │  POST /api/code/github/{connect,repos,prepare,publish}  · GET /api/code/github/{config,oauth/start,oauth/callback}
   ▼
codegit_web.py (Store : un dossier par projet, nommé HMAC(secret, jeton) ; verrou par projet ; TTL)
   ├─ codegit_store.py          RemoteStore : les projets dans Supabase (serverless), cache local par version
   ├─ birds/canvas/gitrepo.py   git en Python pur : objets zlib, arbres, commits, refs (compare-and-swap),
   │                            packs v2 (lecture avec deltas, écriture), bundles v2, zip
   ├─ birds/canvas/gitremote.py clone « smart HTTP » (v0/v1, profondeur 1) par le garde d'egress
   ├─ birds/canvas/commitmsg.py message de commit écrit par le modèle, validé
   ├─ codegit_github.py         GitHub par son serveur MCP (jeton scellé), scan secrets / exécutables
   └─ codegit_tools.py          outils du tour (lecture, patch + commit, exécution sur Bird Runner)
```

- **Aucun binaire `git` sur le serveur**, aucun hook, aucun sous-module ni LFS téléchargé (signalés à l'import),
  aucun code du projet exécuté sur le serveur web : seulement sur Bird Runner, avec ses limites (sans carte de
  confirmation depuis le 11/12/2026, sauf préférence « Demander avant chaque exécution », installation ou contenu
  suspect).
- **Capacité** : un projet = un jeton `cp_` + 32 hex, connu du seul navigateur qui l'a créé ; le dossier porte un
  HMAC du jeton (un jeton deviné ou forgé → 404).
- **Propriétaire** : un projet créé par une personne connectée (`user:<id>`) n'ouvre que pour elle, même avec le
  jeton (autre compte ou visiteur → 404, et le tour de chat ne reçoit pas ses outils : `vet_canvas`). Le projet d'un
  visiteur reste ouvert par sa seule capacité, comme avant ; son propriétaire `anon:<16 hex>` (HMAC du réseau,
  /64 en IPv6) ne sert qu'aux quotas. Même règle sur disque et dans Supabase.
- **Pas d'état serveur caché** : le canevas garde ses versions (localStorage) ; le dépôt est la mémoire git. Si le
  dépôt a disparu (stockage temporaire), l'onglet propose « Recréer à partir du canevas » ou de réimporter un bundle.

## Stockage : disque ou Supabase

Deux magasins, même contrat (`Store` de `codegit_web.py`) :

| | Disque (`Store`) | Supabase (`RemoteStore`, `codegit_store.py`) |
|---|---|---|
| Pour | Bird local, VPS, volume monté | Vercel (serverless : pas de disque durable, plusieurs instances) |
| Où | `BIRD_CODE_DIR`, sinon un dossier temporaire | table `bird.code_projects` + bucket privé `code-projects` |
| Chiffrement | celui du disque | AES-256-GCM, `BIRD_DATA_KEY` (comme docs/SYNC.md), associé à propriétaire + id + version |
| Quotas | aucun | projets et octets par propriétaire, octets par projet |

**Choix** (`codegit_store.kind_from`) : `BIRD_CODE_STORE=supabase` ou `disk` ; sans lui (`auto`), Supabase **sur
Vercel** quand `BIRD_SUPABASE_URL`, `BIRD_SUPABASE_SECRET_KEY` et `BIRD_DATA_KEY` sont là et que `BIRD_CODE_DIR`
n'est pas donné ; sinon le disque. Sans `BIRD_DATA_KEY`, jamais Supabase (pas d'archive en clair) : un journal
d'erreur le dit et les projets restent dans le dossier temporaire.

**Comment** (migration `deploy/supabase/migrations/0015_code_projects.sql`, à appliquer par le propriétaire) :

- une ligne par projet : id = HMAC du jeton (jamais le jeton), propriétaire, **version** (+1 à chaque écriture), tête,
  taille, chemin de l'archive, dates ; RLS active sans politique, une seule fonction `public.bird_code(op, args)`
  (security definer, `service_role` seulement) : `get`, `create`, `commit`, `delete`, `expired`, `usage` ;
- le dépôt : un tar du dépôt nu, scellé, dans le bucket **privé** `code-projects` (50 Mo au plus), sous un chemin
  **neuf** à chaque version (`<id>/<version>-<aléa>.bin`) ; une politique **restrictive** tient `anon` et
  `authenticated` hors du bucket même si une politique large est ajoutée un jour ;
- **hydratation** : chaque instance télécharge un projet dans son dossier temporaire au premier usage et le garde tant
  que la version de la ligne n'a pas bougé (un petit appel RPC par requête le vérifie ; une nouvelle version est
  retéléchargée une fois) ;
- **écriture** (`Store.lock`) : nouvelle archive envoyée, puis compare-and-swap de la ligne sur la version. Perdu
  (une autre instance a écrit) : la version plus récente est téléchargée, les objets de cette écriture y sont copiés,
  ses commits **rejoués** par-dessus (même message, auteur, date ; ses fichiers modifiés par-dessus ceux de l'autre,
  dont la version reste dans l'historique), ses réglages fusionnés (`sources` réunies), puis nouvel envoi (6 essais).
  **Aucun commit n'est perdu** ; une chaîne non rejouable est gardée sur une branche `bird-recovered-<sha7>`.
  L'ancienne archive est supprimée une fois la nouvelle version en place ; une écriture qui échoue n'envoie rien ;
- **durée** : `BIRD_CODE_TTL_DAYS` (30) sans usage → ligne et archive supprimées (au plus une fois par heure, à la
  création d'un projet) ; compte supprimé → `user_id` passe à null : projet refusé aussitôt, puis balayé ; création
  jamais écrite → balayée après un jour ;
- **quotas** : `BIRD_CODE_MAX_PROJECTS` (500 projets), `BIRD_CODE_QUOTA_MB` (200 Mo d'archives), `BIRD_CODE_PROJECT_MB`
  (45 Mo par archive) par propriétaire, vérifiés dans la base (`413 quota` / `too_large`, message FR/EN) ; Supabase
  injoignable → `503 store_error` « réessayez dans un instant ». Un compte connecté dont l'espace est plein l'apprend
  avant que Bird code un projet neuf (« Espace de projets plein », plus haut).

## Sécurité

- **Egress** : import par URL = `guard.check_url` + connexion épinglée (`pinned_stream`), https seulement, redirections
  sur le même hôte seulement, IP privées refusées, 25 s au plus. Le navigateur ne contacte aucun tiers (CSP) : tout
  passe par le serveur.
- **Limites** : 2 000 fichiers, 2 Mo par fichier, 25 Mo au total, chemins ≤ 240 caractères et 16 niveaux, 60 000
  objets, pack 40 Mo, 120 Mo décompressés (les bombes zlib et zip sont coupées en cours de lecture), dépôt privé → «
  privé » expliqué.
- **Chemins** : `..`, chemins absolus, `.git/`, caractères de contrôle refusés ; liens symboliques gardés comme liens,
  jamais suivis.
- **Connexion GitHub**. Le rappel OAuth vérifie un état signé lié à la personne et un cookie HttpOnly.
  Le jeton reste scellé pour le propriétaire et l’URL exacte du serveur MCP de GitHub. Avec le stockage
  du compte actif, le navigateur ne reçoit aucun jeton, même scellé. Le serveur relit le connecteur
  pour chaque opération. En mode local, le navigateur garde le scellé dans `bird.connectors`.
  La lecture des anciens scellés `bird.github` reste compatible en mode local.
- **Connecter un dépôt** (revue de sécurité du 10/12/2026) : le jeton ouvert du scellé n'est envoyé qu'en en-tête
  `Authorization` (jamais dans l'URL, jamais journalisé, jamais rendu) et seulement à une adresse
  `https://github.com/<owner>/<nom>` exacte : un nom fait de points (`.`, `..`), une page plus profonde ou un autre
  hôte sont refusés (corps de requête et `gitremote.clone`), et les redirections ne quittent pas github.com. Un
  scellé d'une autre personne ne s'ouvre pas (401). **IDOR** : chaque tour renvoie `repo: {id}` ; `turn_repo`
  vérifie `Store.allowed` (le projet d'une personne connectée ne s'ouvre que pour elle) et ne s'ouvre pas si
  l'application n'a pas enregistré qui demande ; un id d'une autre personne est ignoré, le tour continue sans
  dépôt. Le projet d'un visiteur s'ouvre par sa capacité (`cp_` + 128 bits) comme tout projet de visiteur.
  **CSRF** : `branches` et `attach` passent par le contrôle même-origine (403 depuis un autre site, testé).
  **Chemins** : branche nettoyée (`clean_branch`), arborescence contrôlée (`check_files`), arbre et README cités
  comme donnée externe (`defang`) dans le message système.
- **Publication** : `prepare` signe une carte (projet, tête, cible, empreinte des fichiers, alertes) valable 10 min ;
  `publish` refuse si la tête, la cible ou les fichiers ont changé, ou si une alerte n'a pas été cochée
  (`409 ack_required`). Secrets et exécutables jamais publiés sans confirmation explicite.
- **Messages** : tout texte d'un dépôt (noms, messages, contenu) est posé en `textContent` ; les résultats des outils
  passent par `guard.redact`, `defang`, `scan_injection` et `wrap_untrusted` comme toute donnée externe.

## Réglages à faire par le propriétaire

1. **Stockage persistant** : `BIRD_CODE_DIR=/chemin/persistant` (Bird local, VPS, volume monté). Sur Vercel :
   appliquer `0015_code_projects.sql`, puis `BIRD_CODE_STORE=supabase` (ou rien : automatique sur Vercel) avec
   `BIRD_SUPABASE_URL`, `BIRD_SUPABASE_SECRET_KEY` et `BIRD_DATA_KEY` déjà posés pour la synchronisation. Sans l'un
   ni l'autre, un dossier temporaire (l'onglet le dit). `BIRD_CODE_TTL_DAYS` (30 par défaut) : un projet non touché
   est supprimé ; quotas `BIRD_CODE_MAX_PROJECTS`, `BIRD_CODE_QUOTA_MB`, `BIRD_CODE_PROJECT_MB`.
2. **OAuth GitHub (pour connecter GitHub)** : créer une *GitHub OAuth App* (Settings → Developer settings → OAuth
   Apps), URL de rappel `https://<domaine>/api/code/github/oauth/callback`, puis `BIRD_GITHUB_CLIENT_ID`,
   `BIRD_GITHUB_CLIENT_SECRET` (variables d'environnement, ou collés dans `/admin` → « Réglages sécurisés »,
   `docs/ADMIN.md` ; l'environnement a priorité) et `BIRD_PUBLIC_URL=https://<domaine>`. Portée demandée :
   `repo read:user`. Si OAuth est désactivé, les nouvelles connexions sont indisponibles.
   Le chat et les projets ne demandent pas de coller un jeton. L’ancienne API reste compatible.
3. **Egress** : `api.githubcopilot.com` et `github.com` (échange OAuth) doivent être permis par le garde ; les hôtes
   Git publics à importer aussi (github.com, gitlab.com, codeberg.org…).
4. **Bird Runner** configuré pour `project_run` (sinon l'outil n'est pas offert).

## Limites connues et suite

- Import de **dépôts privés** : possible en connectant le dépôt à une conversation (« Connecter un dépôt ») ; pas
  encore depuis « Importer un projet » du canevas.
- « Connecter un dépôt » : exemples d'entraînement et cas d'évaluation (une demande sur le dépôt attaché → lire avant
  de modifier ; une question sans rapport → aucun outil du projet) à ajouter au jeu fixe, puis mesure live.
- Publication : `push_files` du MCP GitHub ne porte que du texte ; les **binaires** sont signalés et non publiés, les
  **suppressions** ne sont pas propagées (dit sur la carte).
- Retirer un fichier dans le canevas ne le supprime pas du dépôt (le canevas n'ouvre qu'une partie d'un gros projet).
- Fusion de branches ; résolution de conflits dans l'interface (un rejeu concurrent garde les deux commits, le
  second par-dessus) ; archive entière renvoyée à chaque écriture (simple et robuste ; envoi incrémental des seuls
  objets nouveaux si les projets grossissent) ; la réponse d'un commit rejoué montre l'état d'avant le rejeu, le
  rechargement suivant montre le bon.
- **Entraînement et évaluation** : exemples d'appels `project_*` et cas d'évaluation (lire avant d'éditer, patch
  exact, message valide, demander avant `project_run`) à ajouter au jeu fixe ; messages de commit du modèle à mesurer
  en live (taux d'acceptation par `commitmsg.check` vs repli) — non mesuré ici (serveur de démonstration sans modèle).
- Idées reprises de Claude Code / Codex : patch « search / replace » exact plutôt que réécriture, commit par
  changement, exécution isolée confirmée, carte de diff avant d'écrire chez un tiers. La page d'Unsloth n'était pas
  joignable depuis cet environnement (hôte non permis) : comparaison faite d'après
  `docs/measures/unsloth-gap-2026-12-10.md`.

## Vérifications (10/12/2026)

- `tests/test_gitrepo.py` (11) : git lit ce que Bird écrit (`git fsck --strict`, `log`, `bundle verify`, clone du
  bundle), Bird lit les packs de git (deltas), bombes refusées, clone contre `git upload-pack` réel, URL interdites.
- `tests/test_codegit_web.py` (16) : API complète avec faux modèle et faux serveur MCP GitHub (aucun compte réel).
- `tests/test_codegit_store.py` (15) : faux Supabase (RPC + bucket, sans réseau), deux instances : hydratation, cache
  par version, commits concurrents (les deux gardés, même fichier, branche, course au compare-and-swap), écriture
  ratée, chiffrement et liaison id/version, quotas, TTL, compte supprimé, Supabase injoignable, règle du
  propriétaire (HTTP, disque aussi), choix du magasin, migration.
- `tests/test_mcp_github.py` (4), `tests/js/canvas-git.test.mjs` (8), `tests/js/mcp-github.test.mjs` (3).
- `tests/e2e/canvas_code_git.spec.js` : créer, committer depuis le chat, diff, restaurer, export .zip réimporté,
  publication jusqu'à la carte et aux liens (réponses GitHub simulées dans la page) ; clair / sombre, 1280 / 360 px ;
  aucune requête tierce, aucune erreur.
- Banc des déclenchements : 33150/33150 (inchangé). Charge statique : 4 598 473 octets (+76 ko, dont 51 ko chargés
  seulement à l'ouverture de l'onglet Projet).

---

## English summary

The code canvas is now a real git project. Every canvas version becomes a commit whose message the model writes
(structured output, validated, with a fallback built from the changes). The **Project** tab shows the file tree, the
history with per-commit diffs, branches, **Restore** (a new commit), and export as .zip or git bundle. Projects are
**imported** from a public Git URL (smart-HTTP shallow clone through the egress guard, size/file limits, no hooks,
submodules or LFS) or a .zip/.bundle upload. The model gets project tools (list, read, search, exact patch + commit,
and `project_run` on the isolated Bird Runner). **Publish to GitHub** goes only through the
person's own GitHub connection (shared OAuth connector, sealed server-side, no raw token sent to the browser or the
model) via GitHub's MCP server: new repo, branch, pull request, after a signed confirmation card that lists files and
flags secrets and executables (explicit acknowledgement required). GitHub MCP results show as readable cards with
github.com links and the source; GitHub errors are explained. **Storage**: on disk (`BIRD_CODE_DIR`, Bird local /
VPS) or, on Vercel, in Bird's Supabase (`BIRD_CODE_STORE=supabase`, automatic on Vercel when Supabase and
`BIRD_DATA_KEY` are set; migration `0015_code_projects.sql`): one row per project with a version for compare-and-swap,
the repository as a sealed tar in the private `code-projects` bucket, a per-instance cache by version, concurrent
writes replayed on top of each other (no commit lost), per-owner quotas, TTL, and projects of a signed-in person
refused to anyone else. Owner setup: `BIRD_CODE_DIR` (persistent storage) or the Supabase store,
optional `BIRD_GITHUB_CLIENT_ID` / `BIRD_GITHUB_CLIENT_SECRET` / `BIRD_PUBLIC_URL`, egress for
`api.githubcopilot.com` and Git hosts, Bird Runner for `project_run`. Not yet: private-repo import, binary push and
deletions on push, object storage for serverless, training examples and live measurement of commit messages.

**Work loop (Bird 35B / 35B Fast).** On models whose autonomy allows it, editing a code page tied to a project runs an
agent loop (`birds/canvas/work.py`): read, search, exact multi-edit with nearest-lines errors, write, delete, move,
diff, undo its own versions, a to-do list, and commands on Bird Runner with the project folder kept between runs.
Budgets, a repetition guard that still allows re-running tests after an edit, a stuck stop after the same error
three times, an end gate (never "done" while the last run failed) and automatic continuation of long turns (a
segment stops before the request's end, before a generation or a run that could not finish in time; each continue
token runs once). **Bird Runner by default, no question (11/12/2026)**: a command, tests or a page check in Bird
Runner no longer raises a confirmation card, because the runner has no network interface and none of the person's
data (only a copy of the project), and every change to the project is a restorable version. Still asked: an install
(it reaches a package registry), any run after content that looked like injected instructions, a delete of more than
five files, connector and GitHub writes. The person's preference "Ask before each execution" (off by default; request
body boolean `runner_ask`; deployment default `BIRD_RUNNER_ASK=1`) brings the card back, once per command prefix per
turn. **Loops that go nowhere**: the project's tree is kept per version (a state reached 3 times is named, 4 times
gets a stop, 5 times ends the turn); 5 runs with no file change get a directive, from 8 the run is refused; two
`node --test` outputs that differ only by `duration_ms` are the same error. **From qwen-code v1.0.0-preview**
(Apache-2.0): exit status 1 of grep/rg/diff/test is an answer; the last two changed files are re-read after a
handoff; the step budget is told to the model with one bounded extension; writes holding omission placeholders are
refused; at most 2 continuations of a cut answer and 1 retry of a malformed call. One creation prompt
(`work.NEW_PROJECT`): the model picks one file for a small page or game, a split project with a DOM-free logic module
and tests for an application. The
project overview of the first message is treated as untrusted data (secrets redacted, `.env` never shown). The
turn's receipt counts every segment's tokens and energy. In the chat outside the loop, `project_run` now shows its
console card like any Bird Runner run.
Live: 11 steps in 17 s on Bird 35B Fast, failing test fixed and dark-mode toggle added, tests green.

`api.githubcopilot.com` and Git hosts, Bird Runner for `project_run`. **Connect a repository** (a small git button in the composer, like Claude Code's « Select repository »): before
the first message, pick none, a recent Bird project, a new one, or one of your GitHub repositories and a branch
(private ones too: a copy made with your sealed token, sent to github.com only); each turn then sends `repo: {id}`
and the model gets the project tools plus a note (name, branch, short tree, README head, quoted as external data).
Read only after the first message unless « Change repository »; the last choice is the default; hidden in secure
mode. Not yet: private-repo import from the canvas, binary push and
deletions on push, training examples and live measurement of commit messages.

**Automatic project (10/12/2026).** Every page Bird writes in the code canvas becomes a git project by itself, with
no click, where projects are kept (`/api/code/project/config`; `BIRD_CODE_AUTO=0` turns it off): its first version
is the first commit, every later version a commit, Undo / Restore restore that version's own commit. A discreet
« branch · sha » chip opens the Project tab. Its project tools go to Bird 35B only; Bird S 4B's turn is unchanged.

**A new project (10/12/2026).** On Bird 35B / 35B Fast, a new app or site request that Bird calls a project (`scope`
in the kit's structured call) is built in the work loop from its first file: split `css/` and `js/`, README, tests
run on Bird Runner, page checked in a browser before the turn may end; the canvas shows each saved version and binds
the page to its repository. Live on 3 requests: 11–14 files instead of 1–3, tests passing, all pages checked
(`docs/measures/project-create-2026-12-10.md`).

**Project space full (17/12/2026).** Before Bird codes a request that would open a NEW project in the work loop, the
harness reads the signed-in account's space once (one `usage` RPC), ahead of any model call for the kit, the brief,
the loop or the page. When the count is reached, or less than 2 MB (at most a tenth of the quota) is left, Bird
answers by itself, with no model call and nothing created: a short FR/EN answer with the numbers, the `projectspace`
card (two meters with their numbers, « Manage Bird repositories » for a signed-in account online, a note after a
deletion) and a « Send the request again » chip carrying the person's own words. An unknown space never blocks
(visitor, disk store, `usage` RPC down, attached repository). A refusal that only shows at creation keeps the page
written at once and adds the same card for an account.
