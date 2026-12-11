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
