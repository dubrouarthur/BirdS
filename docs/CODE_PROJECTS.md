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
- **Publier sur GitHub** : se connecter (bouton « Se connecter avec GitHub » si l'OAuth est configuré, sinon un jeton
  d'accès à grain fin), choisir un nouveau dépôt (privé par défaut) ou un dépôt existant + branche + pull request,
  puis **la carte « Ce qui sera publié »** : dépôt, branche, message, nombre et poids des fichiers, changements de la
  dernière version, liste des fichiers, et les **alertes** — fichiers qui semblent secrets (`.env`, clés privées,
  jetons, mots de passe dans le contenu) et exécutables : « Publier » reste grisé tant que la personne n'a pas coché
  « je publie quand même en connaissance de cause ». Puis les liens « Ouvrir sur GitHub » et « Voir la pull request ».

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
Une commande demande confirmation une fois par préfixe (`npm test`, `python -m pytest`, `bash run_tests.sh`…) ; un
code donné en ligne (`python -c`, `node -e`, `bash -c`) ou une chaîne (`;`, `&&`, `|`) n'est autorisé que tel quel, une
installation demande toujours (lue aussi sans ses guillemets ni ses barres obliques), et un texte suspect lu dans le
projet — y compris dans l'aperçu du premier message, traité comme une donnée externe, secrets masqués, `.env` jamais
montré — fait redemander. Cette confirmation est un consentement, pas un bac à sable : le modèle peut modifier les
scripts du projet (package.json, conftest.py, Makefile) qu'une commande déjà autorisée lance ; la barrière est
l'isolement de Bird Runner (conteneur à part, réseau coupé par défaut, docs/RUNNER.md). Un segment s'arrête avant la
fin de la requête — avant une génération comme avant une commande qui ne finirait pas à temps — et reprend seul
(`work_continue`, état signé, utilisable une seule fois). Le reçu du tour (jetons, énergie) compte tous ses segments.
Dans le chat hors boucle (Bird S 4B compris), les outils du projet sont inchangés (pas de console pour
`project_run`) ; seule la boucle ouvre la console de Bird Runner dès le début d'une commande.

Ce que le modèle lit est exact : `project_read` rend des lignes entières et, quand la page s'arrête avant la fin
demandée, les arguments exacts de la page suivante ; une sortie de commande trop longue garde son début **et** sa fin,
avec le nombre de caractères retirés. Les notes du harnais arrivent entre `<bird-harness>` et `</bird-harness>` ; ce
marqueur, dans un fichier ou une sortie d'outil, est cassé avant d'atteindre le modèle (une « note » plantée dans le
dépôt reste une donnée). La liste de tâches est rappelée toutes les 10 étapes sans mise à jour (une seule tâche en
cours à la fois), et la consigne de fin demande un audit point par point (prévu n'est pas fait ; jamais « fait » avec
une vérification rouge ; « bloqué » seulement si la même erreur revient). Les résultats économisent des étapes :
« inutile de relire » après une modification, plusieurs fichiers lus dans une même réponse.
EN: the loop's reads are true to what they show (whole lines, next-page arguments), long run output keeps head and
tail, harness notes carry an unforgeable marker, the to-do list is recalled every 10 steps, and the end protocol asks
for a point-by-point completion audit. The chat's project tools (the 4B path) are unchanged.

Mesure live (10/12/2026, Bird 35B Fast, projet panier de 5 fichiers, « ajoute un bouton mode sombre et corrige le
test qui échoue ») : 11 étapes en 17 s — tests lancés (1 échec), correction de `cart.py`, tests verts, bouton et
styles sombres, tests relancés, liste de tâches tenue à jour ; 3 versions enregistrées, 1 260 jetons produits.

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
   ├─ birds/canvas/gitrepo.py   git en Python pur : objets zlib, arbres, commits, refs (compare-and-swap),
   │                            packs v2 (lecture avec deltas, écriture), bundles v2, zip
   ├─ birds/canvas/gitremote.py clone « smart HTTP » (v0/v1, profondeur 1) par le garde d'egress
   ├─ birds/canvas/commitmsg.py message de commit écrit par le modèle, validé
   ├─ codegit_github.py         GitHub par son serveur MCP (jeton scellé), scan secrets / exécutables
   └─ codegit_tools.py          outils du tour (lecture, patch + commit, exécution sur Bird Runner)
```

- **Aucun binaire `git` sur le serveur**, aucun hook, aucun sous-module ni LFS téléchargé (signalés à l'import),
  aucun code du projet exécuté sur le serveur web : seulement sur Bird Runner, avec ses limites, après confirmation.
- **Capacité** : un projet = un jeton `cp_` + 32 hex, connu du seul navigateur qui l'a créé ; le dossier porte un
  HMAC du jeton (un jeton deviné ou forgé → 404).
- **Pas d'état serveur caché** : le canevas garde ses versions (localStorage) ; le dépôt est la mémoire git. Si le
  dépôt a disparu (stockage temporaire), l'onglet propose « Recréer à partir du canevas » ou de réimporter un bundle.

## Sécurité

- **Egress** : import par URL = `guard.check_url` + connexion épinglée (`pinned_stream`), https seulement, redirections
  sur le même hôte seulement, IP privées refusées, 25 s au plus. Le navigateur ne contacte aucun tiers (CSP) : tout
  passe par le serveur.
- **Limites** : 2 000 fichiers, 2 Mo par fichier, 25 Mo au total, chemins ≤ 240 caractères et 16 niveaux, 60 000
  objets, pack 40 Mo, 120 Mo décompressés (les bombes zlib et zip sont coupées en cours de lecture), dépôt privé → «
  privé » expliqué.
- **Chemins** : `..`, chemins absolus, `.git/`, caractères de contrôle refusés ; liens symboliques gardés comme liens,
  jamais suivis.
- **Jetons GitHub** : jamais dans le navigateur ni chez le modèle. Le serveur les **scelle** (AES-GCM, lié à la
  personne et à l'URL du serveur MCP de GitHub) ; le navigateur ne garde que la valeur scellée (`bird.github`).
  L'OAuth utilise un `state` signé + un cookie HttpOnly ; le retour (`github-done.js`) ne voit que la valeur scellée.
- **Publication** : `prepare` signe une carte (projet, tête, cible, empreinte des fichiers, alertes) valable 10 min ;
  `publish` refuse si la tête, la cible ou les fichiers ont changé, ou si une alerte n'a pas été cochée
  (`409 ack_required`). Secrets et exécutables jamais publiés sans confirmation explicite.
- **Messages** : tout texte d'un dépôt (noms, messages, contenu) est posé en `textContent` ; les résultats des outils
  passent par `guard.redact`, `defang`, `scan_injection` et `wrap_untrusted` comme toute donnée externe.

## Réglages à faire par le propriétaire

1. **Stockage persistant** : `BIRD_CODE_DIR=/chemin/persistant` (Bird local, VPS, volume monté). Sans lui, un dossier
   temporaire (l'onglet le dit) — sur un hébergement serverless, les dépôts ne survivent pas aux redémarrages.
   `BIRD_CODE_TTL_DAYS` (30 par défaut) : un projet non touché est supprimé.
2. **OAuth GitHub (facultatif, recommandé)** : créer une *GitHub OAuth App* (Settings → Developer settings → OAuth
   Apps), URL de rappel `https://<domaine>/api/code/github/oauth/callback`, puis `BIRD_GITHUB_CLIENT_ID`,
   `BIRD_GITHUB_CLIENT_SECRET` et `BIRD_PUBLIC_URL=https://<domaine>`. Portée demandée : `repo read:user`. Sans OAuth,
   la personne colle un jeton à grain fin (droits : Contents en écriture, Pull requests en écriture, Metadata en
   lecture), scellé aussitôt.
3. **Egress** : `api.githubcopilot.com` et `github.com` (échange OAuth) doivent être permis par le garde ; les hôtes
   Git publics à importer aussi (github.com, gitlab.com, codeberg.org…).
4. **Bird Runner** configuré pour `project_run` (sinon l'outil n'est pas offert).

## Limites connues et suite

- Import de **dépôts privés** (clone avec le jeton scellé) : pas encore.
- Publication : `push_files` du MCP GitHub ne porte que du texte ; les **binaires** sont signalés et non publiés, les
  **suppressions** ne sont pas propagées (dit sur la carte).
- Retirer un fichier dans le canevas ne le supprime pas du dépôt (le canevas n'ouvre qu'une partie d'un gros projet).
- Stockage objet (Supabase / S3) pour le serverless ; fusion de branches ; résolution de conflits dans l'interface.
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
and `project_run` on the isolated Bird Runner after confirmation). **Publish to GitHub** goes only through the
person's own GitHub connection (OAuth app or fine-grained token, sealed server-side, never sent to the browser or the
model) via GitHub's MCP server: new repo, branch, pull request, after a signed confirmation card that lists files and
flags secrets and executables (explicit acknowledgement required). GitHub MCP results show as readable cards with
github.com links and the source; GitHub errors are explained. Owner setup: `BIRD_CODE_DIR` (persistent storage),
optional `BIRD_GITHUB_CLIENT_ID` / `BIRD_GITHUB_CLIENT_SECRET` / `BIRD_PUBLIC_URL`, egress for
`api.githubcopilot.com` and Git hosts, Bird Runner for `project_run`. Not yet: private-repo import, binary push and
deletions on push, object storage for serverless, training examples and live measurement of commit messages.

**Work loop (Bird 35B / 35B Fast).** On models whose autonomy allows it, editing a code page tied to a project runs an
agent loop (`birds/canvas/work.py`): read, search, exact multi-edit with nearest-lines errors, write, delete, move,
diff, undo its own versions, a to-do list, and commands on Bird Runner with the project folder kept between runs.
Budgets, a repetition guard that still allows re-running tests after an edit, a stuck stop after the same error
three times, an end gate (never "done" while the last run failed) and automatic continuation of long turns (a
segment stops before the request's end, before a generation or a run that could not finish in time; each continue
token runs once). Command confirmation is consent, not a sandbox: Bird Runner's isolation is the barrier. The
project overview of the first message is treated as untrusted data (secrets redacted, `.env` never shown). The
turn's receipt counts every segment's tokens and energy. In the chat outside the loop, `project_run` now shows its
console card like any Bird Runner run.
Live: 11 steps in 17 s on Bird 35B Fast, failing test fixed and dark-mode toggle added, tests green.
