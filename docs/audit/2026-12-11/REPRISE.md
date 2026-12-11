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
