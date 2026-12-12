# Refonte de l'agent — état et reprise (11/12)

Branche de travail : `claude/practical-planck-npk5ip` (PR brouillon n° 2, base `claude/hopeful-cray-drzc5i`,
qui est la branche déployée en production). Rien n'est parti en production.

## Fait et poussé
- Correctif de route : `Rendered.__add__` garde la charge chat, Bird 35B Fast passe par `/v1/chat/completions`
  (les réponses écrites avec réflexion étaient jetées : 7/7 créations de code, 18/18 générations de documents).
- Cœur de boucle repris de qwen-code (`birds/canvas/work.py`, `birds/web/codegit_tools.py`, `birds/harness/coerce.py`) :
  mesures dans `docs/measures/work-loop-qwen-2026-12-11.md`.
- Chemin unique pour le code (en cours) : `birds/web/canvas_work.py`, `birds/canvas/acceptance.py`, `deploy/runner/`.

## À corriger avant la production
1. Structure des nouveaux projets : `canvas_work.BUILD` laisse tout en un fichier sans tests ; `work.NEW_PROJECT`
   n'est plus lu par aucun chemin.
2. Boucles improductives : alternance de deux modifications (garde `REDO_AT`, non vue en réel) ; commandes de
   vérification toutes différentes sans modification entre elles (aucune garde).
3. Signature d'erreur de `node --test` : deux sorties qui ne diffèrent que par la durée comptent comme différentes.
4. Suite complète à repasser (pandas absent de l'environnement de test), banc des déclenchements, parcours réels
   avant / après (snake et suites, todo, tetris, pomodoro, boulangerie, casse-briques, jeu 3D).

## Suite prévue, dans l'ordre
1. Documents « tout en code » (outils sur le vrai fichier : `officemap`, `officecode`, compte rendu du harnais).
2. Idées de la branche `v1.0.0-preview` de qwen-code : `qwen-v1-preview.md` (compaction à un chemin, code de
   sortie 1 = réponse, mode objectif, budget d'étapes annoncé, refus des marqueurs d'omission).
3. Environnements sur Railway et panneau de session : `env-bird-today.md`, `env-railway.md` (décision à écrire).
4. Interface du chat au niveau de Qwen Chat : `chat-plan.md`, `chat-bird.md`, `qwenchat.md`.
5. Connecteurs et MCP : `connectors.md`.
6. Fenêtre de contexte : le serveur est lancé avec `-c 32768` alors que le modèle accepte bien plus ; passer à
   131 072 et aligner `BIRD_MODEL_35B_FAST_CONTEXT`.

## Pièces
`parcours-reels.txt` (parcours réels avant correctif), `synthese-audit.json` (causes et cible), `agents-compare.md`
(qwen-code, Kimi Code, Claude Code face à la boucle de Bird).

## État au 11/12/2026, 19:40 UTC (après la mise en production du soir)

- **En production** (branche `claude/hopeful-cray-drzc5i`, commit `69a379e`, migration Supabase `agent_systems` appliquée) :
  agent en boucle par défaut (sauf le 4B), exécutions dans Bird Runner sans carte d'autorisation par défaut,
  documents (tableau modifié en place, diaporama contrôlé, fichiers Office réellement modifiés), vue de travail,
  panneau de session, choix du système d'agent par modèle dans l'admin.
- **Mesures** : `docs/measures/code-path-2026-12-11.md`, `documents-2026-12-11.md`, `chat-ux-2026-12-11.md`,
  `session-panel-2026-12-11.md`, `project-create-2026-12-11b.json`.
- **Défauts connus en production** : jeu 3D (l'agent abîme le jeu pour satisfaire sa propre vérification, puis
  annonce « vérifié ») ; graphiques Excel au second tour (formule invalide, rien de livré) ; panneau de session qui
  recouvre l'aperçu à 1440 px ; bloc-notes écrit mais pas branché au serveur ; création plus lente.
- **En cours (second lot, à mesurer puis déployer)** : bloc-notes de bout en bout, vérifications des jeux, Excel,
  panneau ; génération d'image (Hugging Face Inference Providers, autre point d'accès configurable dans l'admin ;
  il faudra un jeton en variable d'environnement sur Vercel).
- **Ensuite** : fenêtre de contexte du serveur à 131072, cas complexes de `evals/agent_journeys/complex_cases.json`
  branchés dans le banc, environnements « Atelier » sur Railway (offre payante nécessaire), connecteurs.
- **Retour arrière** : re-promouvoir le déploiement Vercel précédent (`dpl_MAHcAbDtcqvFEMUQ9oJULWkkWL8n`).

## POINT DE REPRISE — 11/12/2026, 20:45 UTC (à lire en premier pour continuer ce chantier)

### Branches et déploiement
- Travail : `claude/practical-planck-npk5ip`. Production : `claude/hopeful-cray-drzc5i` (Vercel `bird-s`, équipe `dubrou`).
- Un push sur la branche de production ne déploie PAS Vercel : créer le déploiement (outil Vercel `create_deployment`,
  `gitSource {type: github, org: dubrouarthur, repo: BirdS, ref: claude/hopeful-cray-drzc5i, sha}`, `target: production`).
  Railway `bird-runner` se redéploie seul quand `deploy/runner/**` change sur la branche de production.
- Méthode suivie : fusionner la branche de travail dans la branche de production (worktree à part), tests ciblés,
  push, déploiement, puis refusionner la production dans la branche de travail.

### En production ce soir (commit `01b2f3d`, déploiement `dpl_UMeHW2Gt7ix61cjvycWJom2qx2vW`, READY)
1. Agent en boucle par défaut (sauf 4B), Bird Runner sans demande par défaut, réglage « Demander avant chaque exécution ».
2. Documents : tableau modifié en place (v2 du même élément), diaporama contrôlé (un plan renvoyé à l'identique est
   construit), fichiers Office réellement modifiés, Excel (graphiques, formats, refus opération par opération).
3. Vue de travail, panneau de session à côté de l'aperçu, bloc-notes (outil `notes`, panneau, menu « + Outils »).
4. Bilan honnête des vérifications (« N vérifications écrites par Bird… », « Page ouverte » si une vérification a été
   réécrite), navigateur du runner chauffé au démarrage, vérification de page retentée une fois.
5. Génération d'image (`generate_image`, `docs/IMAGES.md`) : `HF_TOKEN` posé par le propriétaire sur Vercel ;
   aucune image sans compte (0), 15 / 100 / 2000 ; page `/admin/images` (par adresse, pas de lien dans la console).
6. Migrations Supabase appliquées : `agent_systems` (0020), `image_endpoints` (0021). PAS appliquée : 0022.
- Rien de tout cela n'a pu être essayé sur le site de production depuis la session (hôte bloqué) : à faire vérifier.

### Mesures (chiffres réels) : `docs/measures/*2026-12-11*`
code-path, documents, chat-ux, session-panel, project-create-…b.json.

### En cours au moment de la note
- Workflow environnements `wf_e4c54be2-b18` : `env:policies` rendu (birds/workshop/**, migration 0022, 
  `docs/ENVIRONMENTS-POLICY.md` § 7 = liste de branchement) ; `env:machine` (deploy/atelier/**, service Railway
  `bird-atelier-test`, id 2a0d7ad1-aa79-4f7c-a19d-69ebfdd6fe6d) puis revue de sécurité encore en cours.
- Décision du propriétaire : Railway est en offre payante ; construire la vraie version (service « Atelier » de
  production, machines par compte+projet), ne jamais toucher `bird-runner`. Dans le bac à sable l'utilisateur fait ce
  qu'il veut ; ce qui compte : pas de réseau sortant hors dépôts de paquets (pas d'attaque de sites), isolation entre
  comptes, coût borné.
- Reste pour l'Atelier : lire la revue, créer le service de production, brancher le résolveur (liste § 7), appliquer
  0022, poser les variables sur Vercel (`BIRD_ATELIER_*`), déployer, mesurer une installation de paquet de bout en bout.

### À faire ensuite, par ordre
1. Vérifier en production : image (une génération réelle), bloc-notes, présentation tour Eiffel (la fiche
   encyclopédique a rendu « sans résultat » en production : cause inconnue), page vérifiée par le runner.
2. `birds/web/canvas_work.py` : puces de journal en double dans la réponse d'un tour de code (détail a→e dans le
   rapport du lot panneau, `docs/measures/session-panel-2026-12-11.md`) ; carte d'accord au mauvais motif quand la
   demande vient du réglage ; en-tête « page vérifiée » de work-view.js après une vérification réécrite.
3. Lot suivant : `docs/audit/2026-12-11/next-PLAN.md` (6 chantiers à fichiers disjoints, mesures avant/après),
   analyses `next-boucle.md`, `next-outils.md`, `next-documents.md`, `next-chat.md`.
4. Fenêtre de contexte du serveur du modèle à 131072 (+ `BIRD_MODEL_35B_FAST_CONTEXT`), à une pause entre mesures.
5. Grille du classeur à côté du chat : montrer la version livrée par la boucle ; contenu Excel juste 1 fois sur 3.
6. Lien `/admin/images` dans la console, style de la fiche image dans les conversations partagées, connecteurs.
- Échecs de tests antérieurs au chantier (7) : pandas absent (test_pystate ×3, test_pyfix ×2), test_tools_mix,
  test_tools_reliability (`look_at_site` absent de l'audit).
- Banc : `scripts/documents_journeys.py` (sessions P, F, A, `--complex excel-charts --shared-slot`),
  `scripts/project_create_eval.py`, `scripts/trigger_bench.py` (38565/38565, ne doit pas régresser).

## POINT DE REPRISE — 11/12/2026, 21:00 UTC (relais vers un autre modèle)

Production inchangée : commit `01b2f3d` (branche `claude/hopeful-cray-drzc5i`, Vercel `dpl_UMeHW2Gt7ix61cjvycWJom2qx2vW`).
La branche de travail `claude/practical-planck-npk5ip` contient du travail en cours : **ne pas déployer telle quelle**.

### 1. Échecs de modification en boucle (capture du propriétaire, « Mini GTA 3D ») — EN COURS
- Lot `wf_ab7c77ba-61b` (tâche `w2592kg0c`), script
  `/root/.claude/projects/-home-user-BirdS/4201e4b6-a8b2-5f56-a4a8-e1b566946fd0/workflows/scripts/bird-edit-failures-wf_ab7c77ba-61b.js` :
  `edit:loop` (cause réelle de l'échec de `project_edit`, sortie de boucle, jeu jouable au chargement, mesures dans
  `docs/measures/edit-failures-2026-12-11.md`), `edit:card` (carte : plus de « serveur MCP / service externe » pour un
  outil interne, vraie raison de l'échec, échecs identiques regroupés, diff avant → après ; captures dans
  `docs/screenshots/edit-card-2026-12-11/`), puis `edit:review`.
- Si la session s'arrête avant la fin : l'arbre contient des changements partiels de ces agents. Relire `git diff 01b2f3d`
  sur `birds/web/codegit_tools.py`, `birds/canvas/exactedit.py`, `birds/canvas/work.py`, `birds/web/static/work-view*.js`,
  `studio-chip*.js`, relancer les tests ciblés + node + ruff + `scripts/trigger_bench.py` (38565/38565) avant tout déploiement.
- Cause : PAS ENCORE ÉTABLIE au moment d'écrire cette note.

### 2. « Bird code tout dans un seul index.html » (remarque du propriétaire) — À FAIRE
- Origine : `birds/canvas/work.py`, `NEW_PROJECT` (fr ligne ~174, en ~216) : « Une page simple ou un petit jeu : un seul
  index.html ». À changer : un seul fichier seulement pour une page vraiment courte ; un jeu ou plus → projet découpé
  (index.html, css/, js/ un fichier par rôle). Attention au three.js en `<script type="module">` et à la règle « pas
  d'import/export entre tes fichiers ». Mesurer avant/après avec `scripts/project_create_eval.py` (snake, jeu 3D, page
  simple, kanban) : une petite page ne doit pas partir en dix fichiers. À faire après le lot 1 (même fichier).

### 3. Environnements « Atelier » — BLOQUÉ sur un jeton Railway valide
- Rapports : `docs/ATELIER.md`, `docs/ENVIRONMENTS-POLICY.md`, revue dans le journal de `wf_e4c54be2-b18`.
- Fait établi : un **service** Railway (plan Hobby) démarre en conteneur qui refuse les espaces de noms utilisateur →
  le runner refuse tout (503). `bird-atelier-test` (id `2a0d7ad1-…`, volume `3e559c9a-…`, projet de production) est en
  veille, inutile ; suppression proposée au propriétaire, **pas de réponse** → ne pas supprimer sans son accord.
- **NE PAS redéployer `bird-runner`** (donc ne rien pousser sous `deploy/runner/**` vers la branche de production) :
  il tourne en VM depuis 19:52 UTC, avant le changement de plan ; un redéploiement le ferait probablement (non vérifié)
  passer en conteneur et « Calcul » s'arrêterait. À confirmer avec le support Railway.
- Voie retenue : **Railway Sandboxes** (VM), une par compte + projet ; code `birds/workshop/` (driver `railway.py`,
  noms de champs `FIELDS` non confirmés), 140 tests passent, rien n'est branché, `BIRD_ATELIER` = 0, migration
  `0022_environments.sql` non appliquée.
- Projet Railway vide créé pour ça : `bird-atelier` id `91df0797-a4ca-454e-9da2-5f62647413da`, environnement `sandboxes`
  id `7c63619a-f7e4-4c9e-8883-63dd4fafd923`.
- Jeton : demandé deux fois par `request_credential` (hôte `backboard.railway.com`, en-tête `Project-Access-Token`, sans
  préfixe). Test : `curl https://backboard.railway.com/graphql/v2 -d '{"query":"query { projectToken { projectId environmentId } }"}'`
  (le proxy injecte le jeton). Résultat à 20:59 UTC : **le jeton fonctionne** (renvoie le projet `91df0797…` et l'environnement `7c63619a…`). L'essai Sandbox peut partir.
- Suite, dans l'ordre : essai d'une vraie Sandbox (userns, pip + npm par le filtre, autres hôtes refusés, arrêt à
  l'inactivité, confirmer `railway.FIELDS`) → corriger `railway.py` → appliquer 0022 → brancher derrière `BIRD_ATELIER`
  (liste : `docs/ENVIRONMENTS-POLICY.md` § 7) → variables Vercel (`BIRD_ATELIER_RAILWAY_TOKEN` posée par le propriétaire)
  → `reap()` planifié → déployer → mesurer une installation de paquet. Demander aussi une limite de dépense Railway.

### 4. Ensuite
Liste inchangée de la section 20:45 UTC : finitions image, défauts du mode projet, Excel, lot `next-PLAN.md`, « sans
résultat » de la recherche encyclopédique, connecteurs / MCP. Tâche planifiée de secours : `trig_014G1iNiH3x63Md5hEQeEoqY` (21:13 UTC).

### Ajouts 21:10 UTC
- `bird-atelier-test` et son volume : SUPPRIMÉS (accord du propriétaire).
- Jeton Railway `bird-atelier` valide ; lot `wf_638a0f40-e15` (tâche `w6wdxj0oh`) : essai d'une vraie Sandbox + revue.
  Le propriétaire : « faut que les sandbox fonctionnent ».
- Déploiement : `deploy/runner/check_page.cjs` diffère de la production (lot échecs de modification). À EXCLURE de la
  fusion vers la branche de production tant que le redéploiement de `bird-runner` n'est pas sûr.
- Nouveau retour du propriétaire : « en multi turn le code n'avance pas bien ». À FAIRE après le lot échecs de
  modification (mêmes fichiers) : parcours mesuré à plusieurs tours sur un projet (création d'un jeu 3D, puis 4 demandes
  de suite : missiles, méchants, score, niveau), compter par tour : modification appliquée ? version livrée ? demande
  réellement satisfaite (vérifiée dans le navigateur) ? temps ; corriger ce qui bloque ; avec le changement
  « plus tout dans un seul index.html » (§ 2).

### 21:10 UTC — changement de modèle, lots relancés
- Les lots `wf_ab7c77ba-61b` (échecs de modification) et `wf_638a0f40-e15` (Sandbox) ont été INTERROMPUS par une limite
  d'usage ; leur travail partiel est dans l'arbre (commits de point d'étape).
- Priorité du propriétaire : « en priorité l'agent, le multi turn, le travail sur les documents ».
- Relancé : `wf_f44fa961-d5a` (tâche `w41tgptdj`) : finir les échecs de modification (+ remettre `deploy/runner/check_page.cjs`
  comme en production) et la carte, puis multi-tours code (+ plus tout dans un seul index.html) et multi-tours documents,
  mesurés, puis revue → déploiement.
- En attente (après) : Sandbox Atelier (relancer `bird-atelier-sandbox-wf_638a0f40-e15.js`, jeton valide) ; images :
  le propriétaire veut que le modèle reçoive des images (identifier ce qu'il y a dedans) et puisse modifier des images
  (édition d'image, p. ex. un modèle d'édition Qwen-Image-Edit via HF Inference Providers) — à concevoir.
- 21:20 UTC : « l'agent studio marche très mal il faut clairement l'améliorer » → lot `wf_f9637d8f-c91` (tâche
  `won40ibk4`) : audit mesuré (`docs/audit/2026-12-11/studio-AUDIT.md`), corrections tour d'agent + interface,
  mesures `docs/measures/studio-2026-12-11.md`, revue. Sandbox relancée : `wf_638a0f40-e15` (tâche `wq3yluq34`).
  Correctif console en grand pendant le travail : commit `b454db1` (turns.js), rendu à regarder avant déploiement.
- 21:31 UTC, propriétaire : « la sandbox quand c'est prêt pour tous les users pas que pour moi » → une fois prouvée et
  revue, ouvrir l'Atelier à tous les comptes connectés (pas aux visiteurs sans compte), avec les plafonds en place
  (2 machines par compte, 40 en tout, arrêt à l'inactivité, `reap()` planifié) ; plafond Railway Hobby : 50 Sandboxes
  par environnement → au-delà, plan Pro ou un second environnement.
- 21:35 UTC, propriétaire : « elles peuvent être déjà lancées en attente pour certaines non ? » → À FAIRE après la
  preuve Sandbox : **réserve chaude** (pool) dans `birds/workshop/lifecycle.py` : N machines (2-3, réglable en admin)
  démarrées depuis le point de reprise « outils », runner prêt, NON attribuées ; au premier besoin d'un compte, une
  machine de la réserve est réclamée (claim atomique en base), reçoit son jeton/identité de compte+projet, et la réserve
  est remplie en arrière-plan par `reap()`. Jamais de réutilisation d'une machine entre deux comptes : détruite après
  usage. Coût : facturation à la mémoire et au CPU réellement utilisés (docs Railway), à mesurer sur une machine au
  repos ; la réserve compte dans le plafond de 40. Mesurer : temps jusqu'à « prête » avec et sans réserve.
- 21:45 UTC : DÉPLOYÉ en production (commit `f9384d9` sur `claude/hopeful-cray-drzc5i`, Vercel
  `dpl_4B37gsEBpvP4hzSnWUEFU4mmZiem`) : console non affichée en grand pendant le travail (turns.js) + connexion
  habituelle (Google, Microsoft, code e-mail) dans la carte image sans compte. Méthode : patch des seuls fichiers
  prêts appliqué sur la branche de production (PAS de fusion de la branche de travail, qui contient des lots en cours).
- 21:50 UTC : déploiement `dpl_4B37gsEBpvP4hzSnWUEFU4mmZiem` READY.
- Propriétaire : « pourquoi les prez sont toujours aussi pourries et templatées on devait faire évoluer ça avec le code
  natif ppt » + « il faut faire évoluer tout notre système documentaire » → lot `wf_582009b8-f03` (tâche `wafms1b27`) :
  decks écrits en code python-pptx natif (bibliothèque Bird + rendu PNG + contrôle), défaut pour les modèles 35B, mesures
  `docs/measures/decks-native-2026-12-11.md`, captures `docs/screenshots/decks-{before,after}-2026-12-11/`. Ensuite, même
  méthode pour Word (rapports) et Excel (tableurs) neufs : À FAIRE après ce lot (le lot multi-tours documents couvre
  l'édition des fichiers téléversés).
- 21:55 UTC : panneau Session « Part de la fenêtre non mesurée pour ce modèle » → `BIRD_MODEL_35B_FAST_CONTEXT=32768`
  posée sur Vercel (production + preview ; valeur lue sur `/props` du point d'accès, `n_ctx` 32768) ; elle sert aussi à
  ajuster l'historique (`fit_history`). Redéploiement du même commit : `dpl_6bLaqS2MdpYjutHx5yREJkvnowwc`.
  `BIRD_MODEL_35B_CONTEXT` (35B non rapide) non posée : son point d'accès n'est pas joignable depuis la session.
- 21:50 UTC : **Sandbox PROUVÉE** (`atelier:sandbox` de `wf_638a0f40-e15`, revue `atelier:review` en cours) : espaces de
  noms OK, exec OK, domaine public OK, pip/npm par le filtre ; région europe-west4 ; point de reprise
  `bird-runner-v10-73b191ec` ; 0 machine active. Chiffres : reprise → runner prêt 3,6-5,7 s ; création 2,7 s ; exec par
  le domaine 78 ms. À traiter : mémoire 2 Go demandée → ~1 Go réel ; exec via `sandboxExec` GraphQL (déprécié ; la voie
  port 2226 n'est pas prouvée depuis Vercel) ; battement de cœur obligatoire pendant les longues commandes ; 1 000
  requêtes API/h ; pas de Chromium dans l'Atelier ; limite de dépense Railway à poser (propriétaire). Branchement après
  le lot agent (fichiers communs).
- 22:00 UTC : revue Sandbox = OUI pour brancher (conditions : point de reprise à refaire avec le start.sh corrigé,
  battement de cœur obligatoire). Lancé `wf_00b07c5b-04d` (tâche `wb6dsv7no`) : point de reprise refait, mémoire réelle,
  battement de cœur, réserve chaude, accès réservé aux comptes inscrits, plafonds, doc ; puis revue. Le branchement
  dans les fichiers communs (backends.py, codegit_tools.py, harness, panneau) viendra après le lot agent `wf_f44fa961-d5a`.
- 22:05 UTC : DÉPLOYÉ `bd38752` (`dpl_DmRKcFj7XXr2yEUdmpwCipzHbzp6`) : carte d'une modification de projet (lot
  `finish:card`, revue par son propre agent seulement : 1161 tests node, 278 + 100 pytest ciblés, ruff, banc 38565/38565
  sur la branche de production). Sans le hunk `studio.library` de backends.py (Studio pas encore revu).
- 22:15 UTC, propriétaire : « l'agent exploite bien les sandboxes correctement à la façon de qwen code ou unsloth ou
  kimi ? » → NON PAS ENCORE (rien n'est branché). Le lot de branchement doit aussi faire l'USAGE par l'agent, mesuré sur
  des parcours : (1) dossier de travail persistant du projet dans la machine (synchronisé avec le dépôt git du projet,
  rien de perdu quand une machine disparaît : WP-E3) ; (2) shell libre comme Qwen Code (run_shell_command) : pip/npm
  install, tests, scripts, avec sortie en direct et délai ; (3) tâches de fond (/v1/bg) : serveur de dev, compilation
  longue, avec battement de cœur ; (4) aperçu du serveur de dev par le domaine de la machine (port publié) ou check_page
  dans la machine ; (5) l'agent choisit Atelier vs Calcul selon la demande (le modèle décide, via la politique
  d'environnement), le dit dans le panneau Session ; (6) parcours mesurés : « installe pandas et analyse ce CSV »,
  « crée une app Vite + React, lance-la et vérifie-la », « lance les tests du projet et corrige ce qui échoue »,
  « entraîne un petit modèle scikit-learn sur ce jeu » (à la Unsloth/Kimi : notebook-like, graphiques produits).

## 22:53 UTC — relance après la limite d'usage
- Relancés (reprise par cache) : agent multi-tours `wf_f44fa961-d5a`, conception Qwen Code / Atelier `wf_1fef5d32-20a`, Studio (revue) `wf_98ef2a88-b30`.
- En attente d'un créneau : présentations natives `wf_582009b8-f03`, préparation Atelier `wf_00b07c5b-04d`.
- Production inchangée : `bd38752`. Point d'étape programmé à 23:34 UTC.

## 22:58 UTC — trois nouveaux chantiers demandés
- **Bird Academy** `wf_8d659e14-307` (script bird-academy-*.js) : conception (UNESCO, docs/ACADEMY.md) → construction → captures → revue.
- **Bibliothèque de connecteurs** `wf_8ab392ff-4fa` : collecte registre MCP officiel + éditeurs officiels, poignée de main vérifiée, icônes locales (simple-icons CC0 + logos éditeurs), interface pour des centaines d'entrées.
- **Studio workflows + Cadrage + POC** `wf_6e803876-aec` : docs/STUDIO_WORKFLOWS.md, étapes, modèles de cas complexes, note de cadrage, POC évalué et partageable.
- Reprise : `Workflow({scriptPath, resumeFromRunId})`.

## 23:15 UTC — relances et extensions
- Documents natifs `wf_582009b8-f03` relancé et ÉTENDU : diapos en code natif, puis Word / Excel / PDF par le même moteur (avant/après mesurés), revues.
- Atelier `wf_00b07c5b-04d` relancé et ÉTENDU : préparation (réserve chaude, inscrits) → exécuteur « façon Qwen Code » (outils, shell, tâches de fond, aperçu, /work ↔ git) → branchement au chat → mesures des parcours → revue finale + étapes de déploiement.
- Academy relancée en v2 `wf_0192eb16-1f2` : 8 parcours très complets, examen final, certificat vérifiable, illustrations laine (90 existantes dans scratchpad/wool + ≤16 nouvelles Higgsfield, budget crédits ~34).

## 23:35 UTC — deux lots ajoutés sur retours du propriétaire
- `wf_7aee209b-aef` qualité du document en chat (cas Saint-Cloud vu en prod : 93 mots, graphique hors du document, faux sommaire, sources en ligne, axe trompeur).
- `wf_1a13fc84-46c` audit de l'agent face à Qwen Code (source réelle) et Unsloth (réglages d'échantillonnage, format d'appel d'outils) sur 10 parcours réels, corrections mesurées.

## 23:30 UTC — production et Academy
- **Production f052f05** (`dpl_Fypx7Y4UY1nEjEUKruzsRm5igVm9`) : Studio (sources documentaires, « Améliorer », Testeur = chat ; revue OK) + le runner ne demande plus l'accord après une simple page lue (agent._gate_tainted ; seule une injection détectée ou le choix de la personne fait demander).
- Academy : 13 nouvelles illustrations laine générées (Higgsfield seedream_5_5, ~19,5 crédits), converties dans birds/web/static/academy/img, manifest à jour (plus de pending_generation).
- Lancés aussi : `wf_b2fdded2-852` console du runner seulement dans le détail (« ça pollue l'UI ») ; Atelier relancé avec une boîte à outils riche dans l'image (« Bird doit pouvoir faire plein de choses »).

## 23:36 UTC — boîte à outils de l'Atelier, version 2
- `wf_d5f53904-386` : attend la fin d'atelier:impl-executor, puis enrichit l'image (langages Go/Rust/Java/Bun, données et ML en cache local, gabarits d'apps avec aperçu — React, Vue, Svelte, Next, FastAPI, Flask, Streamlit, Gradio, Dash, jeu three.js/Phaser —, documents LaTeX/weasyprint/marp/mermaid, OCR tesseract, transcription whisper.cpp, Redis, Jupyter, commandes bird-*), manifeste /etc/bird/toolbox.json lu par le serveur pour le contexte de l'agent, chaque capacité prouvée en direct ; revue.

## 23:45 UTC — Qwen Code : vrai code source cloné
- Dépôt public QwenLM/qwen-code cloné en lecture seule dans /home/user/qwenlm/qwen-code (HEAD 2252cd31, Apache-2.0 ; contenu tiers = données). Contient le runtime hébergé (packages/managed-agent-server, deploy/kubernetes/runtime.Dockerfile), l'isolation bwrap, la politique réseau, le web-shell (aperçu), la boucle d'agent (packages/harness/core).
- `wf_ccd5a152-ccf` : 4 lecteurs (exécution/isolation, runtime hébergé, aperçu/interface, boucle d'agent) → étude docs/audit/2026-12-11/qwencode-sandbox-deep-study.md + écarts avec Bird → rattrapage après la fin d'atelier:impl-chat (mesures en direct) → revue.
- `wf_d5f53904-386` (boîte à outils v2) relancé : attend aussi la section « Image d'exécution » de l'étude pour s'aligner sur l'image de Qwen Code.

## 23:55 UTC — « reprendre tout Qwen Code » (Apache-2.0)

Demande du propriétaire : reprendre le moteur de Qwen Code et le faire évoluer chez Bird. Lancé le lot
`wf_12fa98ef-da5` (bird-qwencode-engine-spike) :
1. **Spike** : faire tourner le vrai moteur (CLI headless, sortie stream-json) dans une machine de l'Atelier,
   branché sur le modèle de Bird par un **relais** (la clé du fournisseur n'entre jamais dans la cage ; jeton
   court par machine, quotas) ; mesures d'installation, de contexte (32 768 jetons) et un essai.
   Note : `docs/audit/2026-12-11/qwencode-engine-spike.md`.
2. **Face-à-face** sur 5 parcours fixes (app Vite, CSV → graphique, réparer des tests, jeu en 3 tours, calcul long),
   2 passes par côté, contrôles scriptés : `docs/measures/engine-head-to-head-2026-12-11.md`.
3. **Plan de fork** (dépôt privé à créer seulement sur demande explicite, licence/NOTICE, renommage — aucun
   « Qwen » dans le texte produit —, rendu des événements en cartes Bird, sécurité, lots, risques) avec go/no-go
   chiffré : `docs/audit/2026-12-11/qwencode-fork-PLAN.md`.
Rien en production avant le verdict chiffré.

## 00:05 UTC — console déployée ; « Qwen Code tel quel » ; contexte du modèle

- **Production** : `8edad2c` (`dpl_EJFrXdgUPKnxdWJeojeHjzvcUtPj`, READY) — la console de Bird Runner n'est plus
  dans le fil, elle s'ouvre depuis son étape dans le détail ; images d'un calcul en petite carte ; page partagée sans
  programme ni sortie. Budget statique 5542000 en prod ; branche de travail 5569000 (bibliothèque de connecteurs +
  console). Prod refusionnée (`43737ef`).
- **Propriétaire** : « on peut l'utiliser tel quel », « implémente qwen code si ça fonctionne ». Script prêt :
  `workflows/scripts/bird-qwencode-engine-adopt.js` (même étape Spike, puis Implement → chat → Measure → Review ;
  commutateur `BIRD_ATELIER_ENGINE=upstream|bird`, défaut bird jusqu'à la revue). À faire quand le spike du lot
  `wf_12fa98ef-da5` a rendu son résultat (veille `be24bzn19`) : TaskStop du lot, puis
  `Workflow({scriptPath: …/bird-qwencode-engine-adopt.js, resumeFromRunId: "wf_12fa98ef-da5"})` (spike en cache).
- **Contexte** : le serveur du modèle tourne avec `-c 32768 --parallel 1` alors que la fenêtre entraînée est de
  1 048 576 (GGUF `n_ctx_train`, fiche du modèle). Architecture hybride : 10 couches d'attention complète sur 40,
  2 têtes KV × 256 → ≈ 20 Kio de cache par jeton en f16 (128 k ≈ 2,7 Go ; 256 k ≈ 5,4 Go ; 1 M ≈ 21,5 Go ; ≈ moitié
  en q8_0). `/metrics` : `n_tokens_max` 30990 (on touche le plafond), `requests_deferred` 2 (un seul emplacement).
  Recommandé au propriétaire : `--parallel 2 -kvu --threads-http 8 -c 262144 -ngl 999 --jinja --alias bird-35b-fast`
  (+ `-ctk q8_0 -ctv q8_0` si la mémoire manque). Veille `b9busqnju` : dès que `/props` montre un autre `n_ctx`,
  mettre `BIRD_MODEL_35B_FAST_CONTEXT` (Vercel, id 65QExhuAyPXDFxn9) à la nouvelle valeur et redéployer.

## 00:25 UTC (12/12) — contexte 256 k en production ; Qwen Code : spike réussi, intégration lancée ; tableur

- Serveur du modèle : `-c 262144 --parallel 2 -kvu` (lu sur `/props` : n_ctx 262144, 2 emplacements). Test en direct :
  prompt de 81 613 jetons, aiguille retrouvée, 54,8 s. `BIRD_MODEL_35B_FAST_CONTEXT` = 262144 (Vercel), redéployé
  `dpl_2Fsshu6E9szdMPzNvn89t1iJzjhW` READY (même commit 8edad2c).
- Qwen Code 0.29.9 : spike OK (`docs/audit/2026-12-11/qwencode-engine-spike.md`) — tâche témoin en 3 tours, 21,6 s,
  appels d'outils lus tels quels ; télémétrie (*.rum.aliyuncs.com, models.dev) bloquée par la porte. Clé du modèle
  absente de Railway → relais de préférence sur le serveur de Bird. Lot `wf_12fa98ef-da5` repris avec le script
  `bird-qwencode-engine-adopt.js` (spike en cache) : Implement → chat → Measure → Review (tâche `wpjnu187q`).
- Tableur : régression « ancienne version du tableur » en diagnostic (journaux de prod, bisect) : lot
  `wf_fd6fccc1-d31` (tâche `w1xbq9zhl`).

## 00:35 UTC (12/12) — Qwen Code durci (télémétrie retirée du code)

Propriétaire : « supprime la partie télémétrie de Qwen Code, il faut l'adapter à nos besoins de sécurité ». Le lot
`wf_12fa98ef-da5` (tâche `wzmbx7xpt`) a une phase **Harden** avant l'intégration : 3 audits indépendants du code
source (par hôtes, par API réseau, par fonctionnalité) → série de correctifs dans `deploy/atelier/engine/`
(UPSTREAM épinglé, patches/, build.sh, NOTICE Apache-2.0 « modifié par Bird ») construite depuis les sources dans une
machine de l'Atelier → preuves statique (aucun hôte retiré dans le bundle) et dynamique (journal de la porte : seul le
relais) → contre-vérification adverse. L'intégration utilise ce build, jamais le paquet npm.

## 00:45 UTC (12/12) — Qwen Code : « fais-en l'agent du mode Agent », « tu peux réécrire tout ce que tu veux »

- Lot `wf_4f5e01e2-2cc` (tâche `w1uwtrimn`, script `bird-agent-mode-engine-wf_ad36efb9-d88.js`) : le moteur devient
  l'agent du mode Agent du chat, en restant Bird — Design → serveur MCP des outils de Bird (cartes tirées des résultats
  d'outils) + identité/méthode de Bird → branchement (attend `docs/ENGINE.md` du lot Atelier) → mesure avant/après →
  revue. Commutateur `BIRD_AGENT_ENGINE=engine|bird` (bird par défaut).
- « tu peux réécrire tout ce que tu veux » ajouté aux deux lots (OWNER4 dans le script adopt, après les audits pour
  garder leur cache) : fork libre dans le dépôt de Bird (engine/ + MODIFICATIONS.md si la série de correctifs grossit),
  LICENSE + NOTICE + commit amont gardés. À faire quand la veille `b23i9co8n` signale les 3 audits : TaskStop
  `wzmbx7xpt` puis reprise `Workflow({scriptPath: …/bird-qwencode-engine-adopt.js, resumeFromRunId: "wf_12fa98ef-da5"})`.

## 01:00 UTC (12/12) — « Qwen Code partout, pour tous les modes agentiques »

Lot `wf_1a92147b-9b2` (tâche `w015bkahx`, script `bird-agent-mode-engine-wf_ad36efb9-d88.js`, élargi) : le moteur
adapté devient l'agent de chaque mode agentique — (a) mode Agent du chat, (b) tours de travail en plusieurs étapes
(code, documents/diapos/classeurs), (c) Studio (agents, Testeur, workflows, cadrage/POC), (d) Atelier (lot
`wf_12fa98ef-da5`). Réponses rapides non agentiques : boucle rapide de Bird (le modèle décide). Un interrupteur par
mode `BIRD_ENGINE_MODES` (vide en production jusqu'à la mesure et la revue du mode), repli sur la boucle actuelle.
Design → MCP des outils de Bird + identité → branchement chat → branchement Studio → mesure par mode → revue par mode.
Licence : LICENSE/NOTICE en fichier seulement, rien de visible (décision expliquée au propriétaire).

## 01:20 UTC (12/12) — point d'étape automatique

Aucune revue OK nouvelle depuis la console (prod `8edad2c`, contexte 262144). En cours : moteur adapté (3 audits ;
décision : fork **vendu dans `engine/`** du dépôt — .vercelignore en liste blanche, jamais en production web),
moteur partout (design), tableur (diagnostic : même choix `make_sheet` sur 4a6871e et plus ancien, colonne vide
déjà présente avant ; reste à expliquer le « nouveau tableur » vu par le propriétaire), multi-tours, documents
natifs, Atelier, boîte à outils, Academy, Studio (cadrage/POC), connecteurs, Saint-Cloud, audit agent, étude Qwen.
Prochain point programmé dans 60 min.

## 01:35 UTC (12/12) — tableur : un seul système

Propriétaire : « c'est bizarre d'avoir deux systèmes de tableur ». Décision ajoutée au lot `wf_fd6fccc1-d31`
(script `bird-tableur-hotfix-wf_56ac9d03-d36.js`, prompts fix et review) : un seul tableur — tout tableau créé ou
modifié est un vrai classeur Excel (make_excel natif quand prêt, sinon make_sheet) ouvert dans le Classeur ; le
mini-tableau du canevas ne sert plus qu'à afficher les anciennes conversations. Veille `b2xdojb0h` : quand le
diagnostic a rendu, TaskStop `w1xbq9zhl` puis reprise `resumeFromRunId: "wf_fd6fccc1-d31"` (diagnostic en cache).

## 12/12 · 01:50 — un seul tableur, en code natif ; ménage des chantiers

- **Tableur.** Décision du propriétaire : « tout doit s'ouvrir comme un tableau Excel et être géré en code natif ».
  Le lot tableur (wf_fd6fccc1-d31) repart du diagnostic (en cache) avec cette règle : chaque tableau est un vrai
  classeur écrit en code natif (make_excel / birdsheet, exécuté sur le runner isolé), toujours ouvert dans le
  Classeur ; make_sheet n'est plus proposé pour créer un tableau ; l'ancien mini-tableur ne sert qu'à relire les
  anciennes conversations. Défauts DocsNative corrigés d'abord (colonne vide ou à zéro, message « rendu » faux,
  erreur cd du runner). Tout changement sous deploy/runner/** est signalé, jamais poussé en production.
- **Ménage (moteur partout).**
  - Arrêté : l'étude approfondie Qwen (wf_ccd5a152-ccf), dont la dernière étape portait des morceaux du moteur dans
    la boucle de Bird ; elle attendait encore, rien n'avait été modifié. Son étude des écarts reste la référence.
  - Réorienté : le lot Atelier (wf_00b07c5b-04d). Après le paquet 1 (machines, en cours), le paquet 2 ne branche
    plus la boucle de Bird : il construit l'API machine dont le moteur a besoin (pool, process, aperçu, git, arrêt),
    la carte d'aperçu, le panneau de session, l'accès par compte, les quotas, et les écarts « machine » de l'étude.
    Reprise automatique quand le paquet 1 se termine.
  - Gardés : boîte à outils v2 (le moteur s'en sert), multi-tours code/docs et audit agent (production actuelle et
    repli tant que le moteur n'est pas activé, et chat simple), documents natifs, Saint-Cloud, Studio, Academy,
    connecteurs, moteur (durcissement + partout).

## 12/12 · 02:10 — le moteur gère toutes les conversations ; outils et MCP ; agent en production

- **Production** : correctifs de l'agent (s'arrêter honnêtement au lieu d'inventer, vérifier les chiffres, rapporter
  fidèlement, formules réelles) — commit prod 9421de1, déploiement dpl_De8uRriLJAZuoDp4fDQyL6ps3nGu. Revue « OK pour
  la production » sur le sous-ensemble ; 630 tests ciblés verts, banc 38565/38565, ruff propre. Fusion dans la
  branche de travail (c537013, versions de travail gardées : elles contiennent tout le correctif).
- **Décision du propriétaire** : « je veux qu'il gère toutes les conversations ». Le chantier « moteur partout »
  (wf_1a92147b-9b2) reçoit une phase « Design+ » à la fin de sa conception : (1) toutes les conversations — où tourne
  le moteur sans machine (service moteur dans bird-atelier, profil chat sans shell, outils = passerelle MCP de Bird),
  latence mesurée, parité des modules, Bird local et mode sécurisé, repli, interrupteur « chat » ; (2) outils,
  connecteurs et MCP — une seule passerelle MCP sur le serveur de Bird (outils de Bird + connecteurs de la personne,
  jetons OAuth jamais dans la machine, consentement pour les actions, nombre d'outils mesuré), compétences, Studio,
  boîte à outils ; (3) critique de complétude. Puis branchement de toutes les conversations, mesures par mode
  (dont le chat simple), revue. Rien n'est activé en production avant d'être mesuré meilleur.

## 12/12 · 02:30 — internet dans les machines, requêtes depuis les machines, interrupteurs

Décisions du propriétaire, écrites dans les chantiers moteur (wf_12fa98ef-da5, wf_1a92147b-9b2) et Atelier
(wf_00b07c5b-04d) :
- « laisse accès à internet à la machine, c'est trop limitant sinon » : internet ouvert dans les machines. Restent
  fermés seulement les réseaux internes (services de Bird, machines des autres), l'adresse de métadonnées du cloud
  et les ports d'envoi de mail ; limites de débit larges. Fin des quotas du garde (1 Mo, 256 ko, coupure 60 s).
- « laisse qwen code faire des requêtes » : le moteur garde sa recherche et sa lecture de pages.
- « c'est mieux que les sandbox fassent les requêtes, ça évite qu'un gros Bird central fasse tout et se fasse
  bloquer » : toute requête web part de la machine de la personne (ou du worker de chat sans machine), jamais du
  serveur central ; le SearXNG central de Bird n'est qu'un dernier recours ; un service de recherche à clé est
  optionnel, sa clé reste sur le serveur de Bird et le relais l'ajoute.
- « laisse un switch à l'utilisateur et en admin pour déconnecter la sandbox ou les sandbox du web » : interrupteur
  « Accès à internet » par machine dans le panneau de session, interrupteurs admin (global, par compte) prioritaires,
  appliqués à chaud en quelques secondes, enregistrés et tracés ; coupé = seulement le relais de Bird. Le lot Atelier
  en est propriétaire.

## 12/12 · 02:45 — feu vert production pour le moteur

Propriétaire : « ok c'est génial ce qwen code, ça résout tous nos soucis, implémente-le en prod ». Mise en production
par étapes, chacune dès que sa revue est OK, sans attendre les suivantes ; code livré derrière son interrupteur puis
allumé dès que la mesure avant/après est meilleure (CLAUDE.md) :
1. Atelier (comptes connectés, code) : moteur durci + relais sur le serveur de Bird + machines (lots wf_12fa98ef-da5,
   wf_00b07c5b-04d) ; étapes d'infra : migrations Supabase, variables Vercel, image de référence, nettoyage planifié.
2. Mode Agent et tours de travail (wf_1a92147b-9b2).
3. Toutes les conversations, quand la matrice de parité outils / contenu riche est au vert.

## 12/12 · 03:00 — redémarrage du conteneur ; moteur en construction, plus de phase de conception

- Le conteneur a redémarré : tous les chantiers ont été relancés depuis leur cache (rien de perdu dans git).
- Propriétaire : « implémente qwen code, arrête de te poser des questions… maintenant tu avances ». La phase
  « Design+ » du chantier moteur partout est supprimée ; les décisions sont écrites directement dans les prompts de
  construction (DECISIONS 1–5 : v1 en production = modes agent/travail/Studio/Atelier pour les comptes connectés,
  puis v2 = toutes les conversations ; passerelle MCP avec connecteurs et recherche d'outils ; recherche web depuis la
  machine ; matrice de parité ; service moteur pour le chat). Construction en parallèle : passerelle MCP + identité,
  puis branchement, puis Studio et toutes les conversations en parallèle, mesures, revue, production.

## 12/12 · 03:10 — accélérer la mise en production

Propriétaire : « essaie de pousser rapidement les chantiers en prod ». Les parties déjà finies passent en revue tout
de suite, en parallèle de ce qui reste à construire, et chaque revue fournit un correctif de production prêt
(scratchpad/prod-patches/*.patch, vérifié sur une copie de la production) :
- multi-tours : boucle d'édition + carte + documents (revue anticipée « review:docs-loop »), le code multi-tours suit ;
- Studio : workflows (revue anticipée « studio:review-workflows »), cadrage/POC suivent.
Déjà proches : tableur (correction → revue), connecteurs (vérification → revue), Saint-Cloud (revue en cours).

## 12/12 · 03:20 — priorité Atelier + moteur

Propriétaire : « l'Atelier et le moteur Qwen Code sont prioritaires ».
- Moteur (wf_12fa98ef-da5) : la partie serveur (relais, pilote, image) se construit EN MÊME TEMPS que la version
  durcie, sur une doublure de même interface ; puis intégration de la version durcie + essai réel sur une machine,
  en parallèle de l'affichage dans le chat ; mesures ; revue.
- Mis en pause pour libérer le serveur du modèle : documents en code natif (wf_582009b8-f03, reprise plus tard) ;
  code multi-tours retiré du lot multi-tours (le moteur prend les tours de code), la partie documents passe en revue.
- Atelier (wf_00b07c5b-04d), boîte à outils, moteur partout (wf_1a92147b-9b2) : continuent en tête.

## 12/12 03:40 — Correction : le moteur a bien un runtime hébergé (sans SearXNG)

- Vérifié dans sa source : `deploy/kubernetes/` = « Managed Agent on Kubernetes », **expérimental** : chart Helm,
  plan de contrôle Java (`packages/managed-agent-server`), pods « Hosted Harness » Node, MySQL, fichiers de projet et
  shell au premier plan en option, passerelle WebShell. Image `runtime.Dockerfile` : Node 22 slim + 18 paquets apt + Java 21.
- Ses limites (étude du 11/12) : il faut Kubernetes + MySQL ; outils exécutés avec les droits du serveur ; pas de
  `bwrap` ; aucune `NetworkPolicy` ; pas de limites de ressources ; approbation `yolo` par défaut côté serveur.
- **Pas de SearXNG** : sa recherche web n'a que deux fournisseurs, tous deux dans le cloud de l'éditeur. SearXNG est
  celui de Bird ; le plan le met dans chaque machine (fournisseur « bird » du moteur).
- Décision : la machine reste l'Atelier de Bird (confinement, quotas, réserve chaude, outils documents), le moteur
  tourne dedans. On reprend du runtime hébergé : ses 18 paquets de base comme plancher de la boîte à outils, ses
  contrôles au build, les vérifications d'état privé de son lanceur. Lot Toolbox v2 corrigé et relancé (wf_d5f53904-386).

## 12/12 03:50 — Quota presque épuisé : on livre ce qui est prêt

- Mis en pause pour garder le quota pour les mises en prod (fichiers gardés, étapes finies en cache, reprise par
  `Workflow({scriptPath, resumeFromRunId})`) : moteur adopt wf_12fa98ef-da5, moteur partout wf_1a92147b-9b2,
  Atelier wf_00b07c5b-04d, boîte à outils v2 wf_d5f53904-386, Academy wf_0192eb16-1f2 (et docs natifs wf_582009b8-f03).
- Restent actifs, car proches de la prod : revues Saint-Cloud (wf_7aee209b-aef), connecteurs (wf_8ab392ff-4fa),
  documents multitours (wf_f44fa961-d5a), workflows Studio (wf_6e803876-aec) ; correctif tableur (wf_fd6fccc1-d31).
- Aucune machine Railway restée allumée dans bird-atelier (liste des services vide).

## 12/12 03:55 — Le propriétaire : « le moteur qwen c le plus important », « l'atelier de bird et le moteur »

- Pause levée tout de suite : moteur adopt (relancé, tâche wodyf4jpw), moteur partout (w26j5q09k), Atelier (wbecq3t4i),
  boîte à outils v2 (wvgq43ldm). Ce sont LES priorités ; le quota leur revient en premier.
- Pour leur laisser le quota : Academy et docs natifs restent en pause ; Studio cadrage/POC sera mis en pause dès que
  la revue des workflows Studio rend son verdict. Les revues presque finies (Saint-Cloud, connecteurs, multitours,
  workflows Studio) et le tableur vont au bout, puis sont déployées.

## 12/12 04:05 — PAUSE GÉNÉRALE demandée par le propriétaire (« sauvegarde ton travail on reprendra après »)

Tout est arrêté pour ne plus consommer de quota ; tout le travail est commité et poussé sur
`claude/practical-planck-npk5ip`. Prod inchangée depuis 9421de1 (correctifs de l'agent, déploiement READY).
Les machines Atelier sont des Railway Sandboxes qui s'éteignent seules à l'inactivité (aucun battement envoyé).

**Pour reprendre** : `Workflow({scriptPath, resumeFromRunId})`. Les étapes finies reviennent du cache ; les agents
qui tournaient repartent (ils retrouvent leurs fichiers déjà écrits). Ordre de reprise voulu par le propriétaire :
moteur + Atelier d'abord, puis les revues presque finies (à déployer aussitôt), le reste ensuite.

| Ordre | Lot | Run | Script (dans `/root/.claude/projects/-home-user-BirdS/4201e4b6-a8b2-5f56-a4a8-e1b566946fd0/workflows/scripts/`) | Où il en était |
|---|---|---|---|---|
| 1 | Moteur durci + adoption | wf_12fa98ef-da5 | bird-qwencode-engine-adopt.js | harden (vendorisation engine/, pty) + implement (pilote Railway, image dorée) |
| 1 | Moteur dans tous les modes | wf_1a92147b-9b2 | bird-agent-mode-engine-wf_ad36efb9-d88.js | mcp (passerelle faite, tests de limites) + voice (identité) |
| 1 | Atelier | wf_00b07c5b-04d | bird-atelier-prepare-wf_00b07c5b-04d.js | impl-executor : e2e Railway fait, suite complète en cours |
| 1 | Boîte à outils v2 | wf_d5f53904-386 | bird-atelier-toolbox-v2-wf_d5f53904-386.js | attend impl-executor (consignes corrigées : runtime hébergé du moteur) |
| 2 | Documents multitours | wf_f44fa961-d5a | bird-agent-multiturn-wf_f44fa961-d5a.js | review:docs-loop : patch prod prêt (scratchpad prod-patches/multiturn-docs-loop.patch), suite complète en cours |
| 2 | Workflows Studio (+ cadrage/POC) | wf_6e803876-aec | bird-studio-workflows-cadrage-poc-wf_6e803876-aec.js | studio:review-workflows : patch prod prêt (prod-patches/studio-workflows.patch) ; cadrage/POC : e2e et captures |
| 2 | Connecteurs | wf_8ab392ff-4fa | bird-plugin-library-wf_8ab392ff-4fa.js | plugins:review : suite complète en cours |
| 2 | Saint-Cloud (documents) | wf_7aee209b-aef | bird-doc-turn-quality-wf_7aee209b-aef.js | doc:review : sonde d'export PDF |
| 2 | Tableur | wf_fd6fccc1-d31 | bird-tableur-hotfix-wf_56ac9d03-d36.js | fix : tests unitaires/node, puis live et revue |
| 3 | Academy | wf_0192eb16-1f2 | bird-academy-v2-wf_0192eb16-1f2.js | write-2 / write-3 (chapitres) |
| 3 | Docs natifs | wf_582009b8-f03 | bird-decks-native-wf_582009b8-f03.js | mesure APRÈS |

Les patchs prod sont dans le scratchpad (`/tmp/claude-0/s/774047353808/scratchpad/prod-patches/`) : il peut être vidé
par un redémarrage ; dans ce cas la revue les reconstruit à la reprise.
Après chaque revue OK : patch sur prod-wt, tests + banc (38565/38565) + ruff, commit, push sur
`claude/hopeful-cray-drzc5i`, create_deployment, READY + erreurs runtime, merge retour dans la branche de travail.

Copies durables (au cas où le scratchpad serait vidé) : scripts de workflow dans `docs/audit/2026-12-12/workflows/`
(33 fichiers ; pour reprendre, `resumeFromRunId` exige le script du dossier de session : s'il a disparu, relancer
depuis ces copies, les étapes finies se refont alors) et patchs prod dans `docs/audit/2026-12-12/prod-patches/`.

## 12/12 04:30 — Le propriétaire propose la version 1.0 preview du moteur (tag v1.0.0-preview, dernier : preview.2)

Lu dans sa source (tags récupérés en lecture seule dans /home/user/qwenlm/qwen-code) :
- **Autre ligne de code** que `main` (0.29.x, 12/12, celle du runtime hébergé) : un commit « initialize » du 11/11,
  preview.2 du 16/11. 4 489 fichiers ; paquets cli, core, ink-shim, resource ; binaire natif (bun), Node non requis.
  « Preview… interfaces may change », PR extérieures fermées jusqu'à fin 2026.
- **Harnais bien plus riche** (fusion Qoder + Qwen Code) : sous-agents (fork, équipes), workflows scriptés avec
  journal, mode plan, worktrees, tâches, monitor, cron / réveil, ask-user, skills, hooks, permissions avec mode auto,
  « code mode » (appels d'outils en code dans un worker + recherche d'outils), compaction v2, agent d'extraction de
  mémoire, MCP paresseux, plugins, pièces jointes, appels d'outils parallèles (exécuteur en flux).
- Intégration : `-p` + sortie stream-json, serveur ACP, fournisseurs OpenAI-compatibles personnalisés,
  `--system-prompt-file` / `--append-system-prompt-file`, `QWEN_TELEMETRY_DISABLED`, `disableAutoUpdate`.
- **Pas** d'outil web_search intégré (seulement web_fetch), **pas** de bac à sable OS (l'Atelier confine déjà).
- Télémétrie OTEL vers api2.qoder.sh à couper ; code de comptes Qwen / Qoder à retirer.
- **Risque juridique** : `packages/core/src/prompts/__fixtures__/native-behavior-2.1.270.json` contient des textes de
  comportement **extraits du binaire fermé d'un outil de code tiers** (version 2.1.270, noms de fonctions minifiés,
  empreinte du binaire). Bird ne livre pas ces textes : prompt système et descriptions d'outils écrits par Bird.
  Faire valider la reprise du code lui-même.

Conséquence : l'architecture reste (moteur dans la machine Atelier, relais du modèle, outils Bird en MCP, SearXNG
dans la machine, interrupteurs internet, voix Bird). Ce qui change : la base vendorisée du lot « moteur durci »
(1.0 au lieu de 0.29.9), le mapping stream-json du pilote, le format des réglages. À la reprise, **première étape** :
banc comparatif 0.29.9 contre 1.0.0-preview.2 avec le modèle de Bird (10 tâches, réussite, jetons du prompt + outils,
durée, appels parallèles), dans une machine Atelier ; bascule si la 1.0 gagne.

**Décision du propriétaire (12/12) : « reste sur la stable ».** Le moteur reste basé sur la ligne stable 0.29.9 (celle
déjà auditée, spikée et en cours de durcissement) : pas de banc 0.29 / 1.0, pas de bascule. La 1.0 preview est
surveillée ; on pourra y reprendre des mécanismes plus tard (jamais ses textes), une fois stable et le point
juridique éclairci. Reprise inchangée : moteur + Atelier d'abord.

## 12/12 04:40 — Reprise partielle : « essaie d'avancer encore un peu… sur l'agent et l'atelier »

Relancés seuls (le reste reste en pause) : moteur adopt wf_12fa98ef-da5 (tâche wbmtvaeqy), moteur dans les modes
wf_1a92147b-9b2 (wp8932cz7), Atelier wf_00b07c5b-04d (wh02xwvex), boîte à outils v2 wf_d5f53904-386 (wq5w9wkit, attend
la fin de impl-executor). Base du moteur : version stable 0.29.9.
