# Boucle de travail de l'agent : ce qui coûte encore de la qualité (11/12/2026, soir)

Étude en lecture seule (aucun appel au modèle, aucun code modifié). Références : `agents-compare.md`, `qwen-v1-preview.md`
(qwen-code Apache-2.0, Kimi Code MIT, documentation de Claude Code) ; mesures `code-path-2026-12-11.md/.json`,
`documents-2026-12-11.md`, `work-loop-qwen-2026-12-11.md`, `project-create-2026-12-11b.json`. Les numéros de ligne bougent
(d'autres agents modifient l'arbre) : le nom de la fonction fait foi. Tailles : S ≤ 1 jour, M quelques jours, L une semaine.

Déjà en place, non reproposé : compaction en jetons, garde de troncature, lecture avant écriture, rappels gradués,
alternance, commandes sans modification, budget annoncé et prolongé, appel illisible, tâches d'arrière-plan, lignes
« vérifié » du harnais. Hors de ce document (lot en cours) : bloc-notes, vérifications des jeux, Excel, panneau, image.

## Le constat chiffré : dans la boucle, chaque appel relit environ 6 000 jetons (2 400 le matin)

- Snake, tour 1 : matin 45 327 jetons lus pour 19 appels (2 400 par appel, 95,6 s) ; soir, dans la boucle, 109 026
  pour 19 appels (5 700 par appel, 115,3 s) alors que les jetons écrits baissent (13 595 → 6 346). Todo tour 2 : 7 400
  par appel ; jeu 3D r2 : 6 900 par appel sur 32 appels. Documents (boucle du chat) : 6 400 par appel pour 488 écrits.
- Mesuré hors ligne ce soir (caractères, `json.dumps` des schémas) : consigne d'un projet neuf 7 226 (système 190,
  `PROTOCOL` 2 891, `NEW_PROJECT` 3 434, `PAGE_RULE` 711) + 11 outils 6 121 + `check_page` 4 487 = 17 800 caractères,
  plus `project_run` / `project_stop` et les outils du bloc-notes : près de 6 000 jetons, 18 % de la fenêtre de 32 768.
- Les mesures ne disent pas quelle part est servie par le cache de préfixe : `cached_tokens` est gardé par génération
  (`work.py` `generate`) mais absent de `run.report["work"]` et des tableaux. Premier geste : l'y mettre.

## Écarts, classés par effet / effort

### 1. Les portes de fin coûtent une génération chacune, même quand elles passent — S, effet fort sur la vitesse
- Les meilleurs : aucun n'a de porte de fin ; la fin coûte une génération. Bird a raison d'en avoir une, pas de la payer trois fois.
- Bird : `Loop.run`, branche `gate[0] in ("rerun", "check")` (`work.py` ~1385-1400) : le harnais relance la commande ou
  `check_page`, puis redemande toujours au modèle, qui redit « fini », puis la porte suivante. Jusqu'à 4 tours de porte
  pour un projet neuf (`NEW_GATES = 4`). Trace kanban : la fin est `check_page, todo_write, project_run`, puis une génération.
- Effet : 1 à 3 générations de pure confirmation par tour, soit 6 000 à 18 000 jetons relus (durée non mesurée).
- Changement : enchaîner les contrôles du harnais sans génération ; s'ils passent tous sur la version finale, livrer la
  réponse déjà écrite (les faits viennent de `canvas_work.summary`). Retour au modèle seulement sur un échec ou une note.
- Mesure : générations et secondes par tour sur `scripts/project_create_eval.py` et les 7 parcours ; `gates` du rapport.
- Risque : une réponse écrite avant le contrôle ; nul quand il passe, et les lignes « vérifié » restent celles du harnais.

### 2. `check_page` pèse 4 487 caractères à chaque étape de chaque tour — S, effet fort sur les jetons lus
- Les meilleurs : descriptions courtes, détail à la demande (qwen v1 § 3.4 et 6.1, skills de Kimi et Claude Code).
- Bird : `canvas_work.check_tool` : `description = CHECK_DESC + acceptance.HOW` (474 + 2 748) + schéma 981 : 42 % du bloc
  d'outils, 1 300 jetons environ relus à chaque génération, y compris celles qui n'écrivent qu'un fichier.
- Changement : garder 3 lignes dans le schéma (forme d'un contrôle, un exemple) ; rendre le mode d'emploi complet dans
  le résultat du premier `check_page` sans contrôle (`NO_CHECKS` existe) et dans le message d'un contrôle refusé.
  À coordonner avec l'agent qui retouche `acceptance.HOW` (jeux).
- Mesure : jetons du premier appel (tokeniseur servi), contrôles valides au premier appel, parcours 5/5 gardés.
- Risque : plus de contrôles mal formés au premier appel ; le refus guidé existe déjà (`example_of`).

### 3. Le cache de préfixe est cassé par la boucle elle-même, et personne ne le mesure — S mesure, M correctifs
- Les meilleurs : qwen v1 « sticky truncation decisions » (§ 2.3) ; Claude Code garde système et outils identiques au résumé.
- Bird : (a) `wrap_up` et `handoff` rendent l'invite avec `[]` outils et sans réflexion : le bloc d'outils est en tête
  du gabarit, tout le préfixe diffère, la conversation entière est relue, puis relue encore à l'étape suivante ;
  (b) `supersede` réécrit d'anciens messages d'outil à chaque lecture ou modification d'un fichier ; (c) le regard sur
  les captures (`pagecheck.look`) et les appels annexes passent sur l'unique emplacement entre deux étapes.
- Effet : préremplissage complet là où il devrait être incrémental ; hypothèse non mesurée pour le « plus lent ».
- Changement : rapporter `cached_tokens` et `first_token_seconds` par génération ; résumé et conclusion avec les mêmes
  outils (consigne « sans outil », appel éventuel ignoré) ; `supersede` différé à la prochaine microcompaction.
- Mesure : part de jetons servis par le cache et délai du premier jeton, avant / après, sur le projet à 6 modules.
- Risque : (a) le modèle appelle un outil dans le résumé (à ignorer) ; (b) contexte un peu plus gros entre deux compactions.

### 4. Un budget atteint est une impasse : pas de mode objectif, l'état du tour est perdu — M, effet fort sur le travail long
- Les meilleurs : mode objectif de Kimi Code et qwen v1 § 1.1 (objectif persistant, « bloqué » après 3 tours, rappels
  courts) ; Claude Code n'a pas de plafond fixe en interactif.
- Bird : `finish("budget", wrap_up(...))` à 40 + 12 étapes ou 20 minutes ; `canvas_work.chips` n'a aucune puce
  « Continuer » ; au tour suivant `_start` repart de `project_state = {}` : liste de tâches, résumé de passation
  (`mem["summary"]`) et dernier contrôle perdus, il ne reste que le texte « Reste à faire » dans l'historique.
- Effet : un gros projet s'arrête en chemin ; « continue » relit tout et replanifie.
- Changement : garder `{objectif, todos, summary, last_run, last_page, tours}` avec le projet (comme `_keep_checks`),
  puce « Continuer » sur budget, tour suivant ouvert par la note de passation, 3 tours enchaînés au plus puis la main
  à la personne. Fichiers : `work.py` (`finish`), `canvas_work.py` (`chips`, `_start`, `finish`).
- Mesure : cas complexes de `evals/agent_journeys/complex_cases.json` : part finie en 1, 2, 3 tours ; jetons relus au tour 2.
- Risque : dépense sans fin (plafond de tours, panneau Consommation qui somme) ; objectif traité comme donnée, jamais consigne.

### 5. La boucle du chat (documents, recherche) n'a pas reçu la mécanique de la boucle de code — M à L
- Bird : `Agent._fit_window` (`agent.py` ~2473) ne retire que la réflexion (« tool results … are never touched here ») ;
  un débordement passe par le refus puis `shrink_messages` (résultats coupés à 1 500 caractères, tête seule). Le tour
  finit à `timeout_s` par `stop_reason = "timeout"`, réponse vide (~3419) : ni segment continué ni porte sur la liste
  de tâches. Vu : Excel t2 (r2X) « promet une correction qu'elle ne fait pas » ; diaporama A t1 « Le fichier n'est pas
  encore créé » sous le fichier livré.
- Changement : sortir `fit` / `microcompact` / `handoff`, la pause « continue » et la porte de fin (dernier appel en
  échec, tâches ouvertes) dans un module commun appelé par les deux boucles ; ligne de faits du harnais sous la réponse.
- Mesure : `documents-2026-12-11` rejoué (contrôles, appels, jetons), cas de plus de 10 appels, banc des déclenchements.
- Risque : `Agent.run` est long et sert aussi le 4B : garder la branche agent-first seule concernée, derrière un réglage.

### 6. La porte de fin relance « la dernière commande », quelle qu'elle soit — S à M, honnêteté
- Bird : `codegit_tools.run_command` écrase `st["last_run"]` à chaque commande ; `Loop._gate` relance celle-là. Un
  `npm test` suivi de modifications puis d'un `node -e` ou d'un `ls` : la porte relance le `ls`, les tests ne repassent
  jamais sur la version finale. La ligne du harnais reste exacte, mais la garantie voulue n'existe pas.
- Changement, décidé par le modèle : argument `check: true` de `project_run` (« cette commande vérifie le projet »),
  gardé dans `st["last_check"]` ; la porte relance celle-ci ; à défaut, la dernière commande en échec.
- Mesure : test scripté (tests, modification, `ls`, « fini ») ; part des tours finis avec les tests passés sur la version finale.
- Risque : le modèle ne pose jamais `check` ; repli sur le comportement actuel.

### 7. Des générations entières servent à tenir la liste de tâches — S
- Trace budget (`project-create-2026-12-11b.json`) : 5 `todo_write` sur 17 appels, dont 3 d'affilée au début ; 14 puis
  18 générations pour 8 à 9 fichiers. Kimi et Claude Code demandent la mise à jour dans la même réponse que l'action.
- Changement : le dire dans la description et le résultat de `todo_write` ; refuser sans frais un `todo_write`
  identique au précédent ; porte `GATE_TODO` muette quand tous les contrôles passent (le harnais écrit « Reste à faire »).
  Mesure : part des générations dont le seul appel est `todo_write`. Risque : liste moins à jour à l'écran.

### 8. Le seuil de compaction est seulement relatif : à 131 072 jetons, la boucle relira jusqu'à 111 000 jetons par étape — S
- Bird : `FULL_AT = 0.85` de la fenêtre (`work.py` ~539). Sans cache sûr (écart 3), chaque étape devient plus lente.
- Changement : seuil doux absolu pour la seule microcompaction (`min(0,85 × fenêtre, 24 000 jetons)`, réglable par
  modèle) ; la passation reste au seuil relatif. À poser avant le passage du serveur à 131 072.
- Mesure : secondes par étape à 10, 20, 30 étapes avec et sans seuil doux. Risque : relectures en plus (compter `project_read`).

### 9. Une commande qui dépasse son délai est comptée comme un échec — S à M
- Claude Code : la commande passe en arrière-plan au lieu d'être tuée. Bird : `run_command` (~1024) rend « timed out »,
  `failed`, alimente « même erreur ×3 » et `GATE_FAILED` ; un serveur lancé au premier plan (`npm start`) finit en « bloqué ».
- Changement : avec `bg_offer`, relancer en arrière-plan et rendre l'identifiant, hors `mem["errors"]`. Mesure : `tests/test_work_background.py`.

### 10. Petits écarts (S chacun)
- Message envoyé pendant le travail : ajouté brut (`work.py` ~1268, `agent.py` ~3413). qwen v1 § 1.6 l'encadre
  (« envoyé pendant que tu travaillais ; traite-le sans abandonner la tâche en cours »). Mesure : test scripté, tâche finie.
- Conventions du projet : aucun `AGENTS.md` / `CLAUDE.md` lu (`canvas_work._overview`), alors que `PROTOCOL` demande de
  suivre les conventions. Le lire comme donnée non fiable, 2 000 caractères. Mesure : test d'injection + cas de convention.
- « Bloqué » : `mem["errors"][sig]` est cumulé sur tout le tour (~1591) : trois essais sur une même erreur en 52 étapes
  terminent le tour. Compter les essais consécutifs, remis à zéro quand la signature change. Mesure : fins `stuck`.
- Sous-tâches : pas maintenant. Un seul emplacement, pas de parallélisme ; Kimi Code les déconseille par défaut. À revoir
  après les écarts 3 et 8, pour l'exploration d'un dépôt de plus de 40 fichiers.

**Ordre proposé.** Écarts 1, 2 et la mesure de 3 d'abord (deux jours ; estimation à confirmer : 2 à 4 générations
et 1 300 jetons par appel en moins), puis 6 et 7, puis 4 (travail long) et 5 (documents), 8 avant le changement de fenêtre.
