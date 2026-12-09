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
   (laisser le code accéder à Internet ; **éteint par défaut**), `RUNNER_MAX_TIMEOUT_S` (60), `RUNNER_MEM_MB` (1024),
   `RUNNER_CPU_S` (30), `RUNNER_CONCURRENCY` (4), `RUNNER_SESSION_TTL_S` (1800).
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

- **Outil « ligne de commande » pour le modèle** (`run_command`) : le service l'exécute déjà ; il reste, selon nos
  règles, l'entrée de catalogue, les exemples d'entraînement, les cas d'évaluation et une fiche « Terminal » dans
  l'interface (commande, sortie, fichiers produits, téléchargement). Tant que ce n'est pas mesuré, le modèle n'a
  que `run_python`, qu'il connaît.
- **Fichiers** : envoyer une pièce jointe dans le dossier de la session, récupérer un fichier produit (image,
  tableur) et l'afficher dans la conversation.
- **Une machine par conversation** : Railway propose des « Sandboxes » pilotables par HTTP (jeton de session de
  5 minutes, délai d'inactivité, points de reprise). Un adaptateur derrière les deux mêmes routes donnerait une
  isolation par machine ; sa documentation n'était pas joignable depuis l'environnement de développement le
  09/12/2026, rien n'a donc été codé sur des suppositions.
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

- Avant la première exécution d'un tour, le harnais dépose dans le dossier de la session les fichiers de la
  conversation (pièces jointes, documents que Bird vient de créer ; 8 fichiers, 20 Mo chacun) : `POST /v1/files`.
- Après chaque exécution, les fichiers **écrits ou modifiés par ce run** (le runner compare avant / après) reviennent
  dans `bird_out/runner/` et sont proposés en téléchargement (8 fichiers, 12 Mo en tout) : `POST /v1/file`.
  « Convertis ce PDF en JPEG », « fusionne ces deux PDF », « extrais l'audio de cette vidéo », « passe ce CSV en
  Excel » deviennent possibles : l'image embarque poppler, PyMuPDF, ImageMagick, Ghostscript, qpdf, pandoc, ffmpeg,
  Tesseract (français), pandas, openpyxl, python-docx, python-pptx, reportlab, img2pdf.
- Le résultat de l'outil dit au modèle quels fichiers sont disponibles et lesquels ont été remis à la personne.

## Sécurité : état au 09/12/2026

| Risque | Parade | Vérifié par |
| --- | --- | --- |
| Appel par un inconnu | jeton long comparé en temps constant ; le service refuse de démarrer sans jeton | `test_token_is_required` |
| Le code lit les secrets du service | environnement vide pour l'enfant, utilisateur `sandbox`, espace de processus séparé | `test_child_environment_holds_no_secret` |
| Une session lit les fichiers d'une autre | espaces de montage et de processus propres : seul le dossier de la session est monté ; un second espace utilisateur empêche de lever le masque (`umount` refusé) | `test_sessions_do_not_see_each_other` |
| Le code fait écrire le service ailleurs (lien symbolique) | script, dépôt et lecture ouverts avec `O_NOFOLLOW` dans le dossier ; noms de fichiers simples uniquement | `test_the_service_never_follows_a_link_left_by_the_code`, `test_file_names_are_plain` |
| Sortie vers Internet ou le réseau privé de l'hébergeur | espace réseau sans interface ; `RUNNER_STRICT=1` (défaut de l'image) : sans isolation, rien ne s'exécute (503 `not_isolated`) | `test_no_network_when_isolated`, `test_strict_mode_refuses_to_run_without_isolation` |
| Boucle, bombe mémoire ou disque | plafonds CPU, mémoire, taille de fichier, processus ; délai qui tue tout le groupe ; dossier vidé au-delà du quota | `test_deadline_kills_the_whole_group`, `test_errors_and_limits` |
| Client lent qui bloque le service | connexion coupée après 30 s de silence, 4 exécutions à la fois | lecture du code |

Limites connues : les sessions partagent un noyau (une faille du noyau les traverserait : pour des données très
sensibles, une machine par conversation) ; la remise au navigateur est plafonnée à 3 Mo par fichier ; le modèle
n'appelle `run_python` que s'il le juge utile (mesure avec le modèle réel à faire).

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
- Les images rapportées (PNG, JPEG, WebP, GIF ; 3 au plus, 400 ko chacune) s'affichent dans la fiche « Exécution »,
  sous la sortie, à partir des octets écrits par le runner ; elles restent aussi téléchargeables. Le SVG d'un
  programme n'est jamais affiché comme image.
- Un résultat demandé « en Python » auquel Bird répond par un programme à copier est renvoyé une fois vers
  `run_python` (`turnchecks.code_not_run`, un indice ; le modèle décide). Non mesuré avec le modèle réel.
