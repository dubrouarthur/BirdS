# Prochain lot : 6 chantiers à fichiers disjoints (plan du 11/12/2026, soir)

Sources : `next-boucle.md`, `next-outils.md`, `next-documents.md`, `next-chat.md` (même dossier). Chemins et faits
revérifiés ce soir dans le code courant (lecture seule, aucun appel au modèle). Les lignes bougent : le nom fait foi.
**Préalable** : ce lot part quand le lot en cours (bloc-notes, vérifications des jeux, Excel, panneau, image) est
fusionné ; il touche les mêmes fichiers (`work.py`, `canvas_work.py`, `acceptance.py`, `officemap.py`, `server.py`).
Règle commune : un fichier = un seul chantier ; chaque chantier apporte ses tests dans des fichiers **nouveaux**,
`pytest -q`, `ruff`, `trigger_bench.py` sans régression, chiffres avant / après notés dans `docs/measures/`.
Mesures réelles l'une après l'autre (un seul emplacement de modèle) ; avant chiffré d'abord, sur l'arbre fusionné.

| # | Chantier | Pour la personne | Taille |
| --- | --- | --- | --- |
| 1 | Fin de tour sans générations de confirmation | création plus rapide, tests repassés sur la version finale | S–M |
| 2 | Arguments et commandes des outils de travail | moins d'étapes perdues, commande longue non comptée en échec | S–M |
| 3 | Projet : `check_page` court, « Continuer », réponse sans doublon | gros projets finis, réponse lisible | M |
| 4 | Outils du chat agent | bon outil trouvé, longs fichiers lus, decks moins uniformes | M |
| 5 | Vrais fichiers Office : pertes dites, suivi des modifications, formules calculées | fichier fiable, relecture de contrat juste | M |
| 6 | Composeur et pièces jointes | premier écran au niveau de Qwen Chat, 5 images | M |

## 1. Fin de tour sans générations de confirmation
- **Fichiers** : `birds/canvas/work.py`, `scripts/project_create_eval.py`, nouveau `tests/test_work_endgate.py`.
- **Constat vérifié** : `Loop.run`, branche `gate[0] in ("rerun", "check")` (~1389) : le harnais relance la commande ou
  `check_page`, puis redemande toujours au modèle. `_gate` (~1750) relance `last_run`, quelle que soit la commande.
  `cached_tokens` est lu par génération (~1051), absent du rapport. `mem["errors"][sig]` est cumulé sur tout le tour.
- **Changements** : (a) enchaîner les contrôles du harnais sans génération ; s'ils passent tous sur la version finale,
  livrer la réponse déjà écrite ; retour au modèle seulement sur un échec ou une note. (b) `_gate` relance
  `st["last_check"]` s'il existe (clé écrite par le chantier 2), sinon la dernière commande en échec, sinon
  `last_run`. (c) `cached_tokens`, délai du premier jeton et `gates` dans `run.report["work"]` et dans le tableau de
  `project_create_eval.py`. (d) « bloqué » : essais **consécutifs** sur la même signature, remis à zéro quand elle
  change. (e) message envoyé pendant le travail : encadré (« envoyé pendant que tu travaillais ; traite-le sans
  abandonner la tâche »). (f) `GATE_TODO` muette quand tous les contrôles passent.
- **Mesure** : `scripts/project_create_eval.py --arms project --only kanban,budget,portfolio` et les sept parcours
  de `code-path-2026-12-11.md` : générations et secondes par tour, part servie par le cache. Référence : snake t1 =
  19 appels, 109 026 jetons lus, 115,3 s.
- **Acceptation** : 1 à 3 générations de moins par tour de création ; snake 5/5 et todo 4/4 tenus ; test scripté
  « tests, modification, `ls`, fini » : les tests repassent sur la version finale ; lignes « vérifié » inchangées.
- **Risque** : réponse écrite avant le dernier contrôle : nul quand il passe (les faits viennent du harnais).

## 2. Arguments et commandes des outils de travail
- **Fichiers** : `birds/harness/coerce.py`, `birds/harness/extras.py`, `birds/web/codegit_tools.py`, nouveau
  `tests/test_work_args.py`.
- **Constat vérifié** : `extras.validate` passe par `coerce_args`, mais `_FLAT_ALIASES` (`coerce.py:426`) ne couvre
  que les outils de widgets ; mesuré hors ligne : 9 formes d'arguments de Claude Code, qwen-code et Kimi sur 9
  refusées. `run_command` (~1025) rend « timed out » = échec ; `st["last_run"]` écrasé à chaque commande (~1030).
- **Changements** : (a) alias par outil : `file_path → path`, `pattern → text`, `offset/limit → from_line/to_line`,
  `old/new` et `old_string/new_string` à plat → `edits[0]`, statuts `completed` / `cancelled` et forme
  `{content, activeForm}` de `todo_write` ; réparations notées dans `step.repairs`. (b) `project_run {check: true}`
  (« cette commande vérifie le projet »), gardée dans `st["last_check"]`. (c) délai dépassé avec `bg_offer` : la
  commande continue en arrière-plan, identifiant `b…` rendu, hors `mem["errors"]`. (d) `todo_write` identique au
  précédent refusé sans frais ; sa description demande la mise à jour dans la même réponse que l'action.
  (e) `step.info["reject"] = {subtype, param, expected, got}` dans `extras.call`.
- **Mesure** : 9 formes en test (0 → 9) ; étapes `rejected` et part des générations dont le seul appel est
  `todo_write` sur `project_create_eval.py` (référence : 5 `todo_write` sur 17 appels) ; `test_work_background.py`.
- **Acceptation** : 9/9 ; aucun refus pour forme d'argument sur les sept parcours ; `npm start` au premier plan ne
  finit plus en « bloqué ». **Risque** : faible ; `check` jamais posé = comportement actuel.

## 3. Projet : `check_page` court, « Continuer » sur budget, réponse sans doublon
- **Fichiers** : `birds/web/canvas_work.py`, `birds/canvas/acceptance.py`, nouveau `tests/test_canvas_work_next.py`.
- **Constat vérifié** : `check_tool` (~570) : `description = CHECK_DESC + acceptance.HOW`, 4 440 caractères, 37 % du
  bloc d'outils, relus à chaque génération. `chips` (~978) n'a pas de puce « Continuer » ; un tour fini sur budget
  repart de zéro. `_overview` (~181) ne lit aucun `AGENTS.md`. « Projet créé : … » (~1028) et « Non vérifié dans le
  navigateur » (~1113) doublent le bilan affiché.
- **Changements** : (a) description de 3 lignes + un exemple ; le mode d'emploi complet rendu avec `NO_CHECKS` et
  `ON_FAILED`. **A/B obligatoire** : ce texte a fait passer snake de 3/5 à 5/5. (b) état `{objectif, todos, résumé,
  last_check, last_page, tours}` gardé avec le projet à la fin « budget » ; puce « Continuer » ; tour suivant ouvert
  par la note de passation ; 3 tours enchaînés au plus ; l'objectif reste une donnée. (c) puces de journal retirées
  quand l'événement de bilan est parti. (d) `AGENTS.md` / `CLAUDE.md` du projet lus dans `_overview`, 2 000
  caractères, enveloppe « donnée externe ».
- **Mesure** : jetons lus par appel (référence 5 700 snake t1, 7 400 todo t2, 6 900 jeu 3D) ; cas
  `long-running-site`, `game-3d-multi-turn`, `codebase-change` de `complex_cases.json` : part finie en 1, 2, 3 tours ;
  lignes du texte qui répètent le bilan sur les sept parcours (cible 0).
- **Acceptation** : environ 1 000 jetons de moins par appel **et** contrôles valides au premier `check_page` non
  dégradés, sinon (a) est retiré ; `long-running-site` fini en 3 tours au plus ; test d'injection par `AGENTS.md`.
- **Risque** : (a) régression des jeux ; (b) dépense : plafond de tours, somme dans le panneau Consommation.

## 4. Outils du chat agent
- **Fichiers** : `birds/harness/agentfirst.py`, `birds/harness/catalog.py`, `birds/harness/tools/actions.py`,
  `birds/harness/tools/files.py`, `birds/harness/guard.py`, nouveau `tests/test_agentfirst_tools.py`.
- **Constat vérifié** : `agentfirst.call` (~457) valide les arguments bruts : « unknown tool », « invalid
  arguments », sans exemple ni `coerce_args`. `_search` (~694) : sous-chaînes sur des descriptions anglaises, 20/30
  requêtes françaises. `_edit` (~656) : une substitution exacte. `actions.py:545`, `:818` : sortie gardée par la fin,
  sans le dire. `guard.truncate` (601) coupe en tête, « [truncated] ». `DECK_OPTIONS` (~833) : `theme`, `accent`,
  `total` seulement, alors que `office_plan.py:277` accepte `notes`, `image`, `layout`, `side`, `chart`.
- **Changements** : (a) `coerce_args` avant validation, erreur avec argument nommé + appel valide à copier, nom
  inconnu → outils proches. (b) `search_tools` : mots-clés fr / en par module dans `catalog.py`, accents repliés,
  mots entiers. (c) `write_file` : « une page, un site, une application : create_in_canvas ». (d) `edit_file` appelle
  `birds/canvas/exactedit.py`, accepte `edits[]`. (e) terminal : tête + queue, caractères retirés dits. (f) `read_file`
  expose `pages` et `start` ; la coupe dit « A–B sur N ; suite : read_file {path, start: B} ». (g) profil agent de
  `make_slides` : `subtitle`, `slides[].notes`, `slides[].layout`, `slides[].image` (le schéma du 4B ne bouge pas).
- **Mesure** : 30 requêtes en test (20 → 30) ; `scripts/agent_first_eval.py` (étapes `rejected`) ;
  `documents_journeys.py` session F (sous-titre rédigé, dispositions distinctes sur 5 passages) et
  `--complex site-from-document` (part de `create_in_canvas`) ; cas « la réponse est page 30 » (PDF, CSV).
- **Acceptation** : 30/30 ; `write_file {content: {…}}` réparé ; F : sous-titre et 3 dispositions au moins sur 7
  diapos ; banc des déclenchements inchangé. **Risque** : schéma de `make_slides` +600 caractères.

## 5. Vrais fichiers Office : pertes dites, suivi des modifications, formules calculées
- **Fichiers** : `birds/canvas/officemap.py`, `birds/harness/officetools.py`, `birds/harness/tools/deckcheck.py`,
  `evals/office_edit/cases.json` et ses fixtures, nouveau `tests/test_officemap_truth.py`.
- **Constat vérifié** : `officemap.facts` (~1301) et `report` (~1355) n'appellent pas
  `workbook/model.py` `inventory` / `predicted_losses` (385, 432) : essai hors ligne, sparkline 1 → 0, zones de texte
  2 → 0, compte rendu « kept: True ». `_docx_body` (~124) ignore `w:ins`, `w:del`, commentaires, `w:sdt`.
  `_apply_xlsx` (~1002) vérifie la syntaxe (`formula_problem`) sans évaluer ni écrire de valeur en cache
  (`workbook/export.py:55` `write_cached` existe) : colonne Total vide à l'aperçu pour les 12 mois.
- **Changements** : (a) pertes nommées dans le résultat de l'outil et sur la fiche ; la carte d'une feuille cite mise
  en forme conditionnelle, validation, tableaux. (b) carte .docx : `{+inséré+ auteur}`, `{-supprimé-}`, `[c3 sur p12,
  Paul] …`, contrôles de contenu en `sdt1.p1`, en-tête « 2 modifications suivies, 1 commentaire » ; opérations
  `add_comment` et `suggest {id, find, replace}` (auteur « Bird »). (c) après `apply` et après un script : évaluer,
  refuser par cellule une formule en erreur (« Synthèse!B2 : #DIV/0! »), écrire les valeurs en cache ; fonction non
  évaluable : laissée, pas refusée. (d) `deckcheck.defects` : sous-titre réel, 3 dispositions sur 7 diapos, contraste
  texte / fond 4,5:1. (e) 3 cas ajoutés : sparkline, suivi des modifications, formule en erreur.
- **Mesure** : `documents_journeys.py` sessions A, D, H et les nouveaux cas ; `--complex excel-charts`,
  `--complex word-contract-edit` (référence : excel t1 2/4, formules sans valeur 100 %).
- **Acceptation** : pertes nommées 0 → 2 ; « que change la version de Paul ? » et « propose tes corrections en
  suivi » réussis (0/2 avant) ; aucune cellule en erreur livrée ; les 9 sessions existantes ne régressent pas.
- **Risque** : numérotation `p<n>` des .docx (les `sdt` restent à part) ; moteur de calcul incomplet.

## 6. Composeur et pièces jointes
- **Fichiers** : `birds/web/static/index.html`, `first-screen.css`, `quick-actions.js`, `reflexion.js`,
  `reflexion-data.js`, `attach.js`, `app.css` (`.btn-jump` seulement), `i18n.js`, `birds/web/server.py` (ligne
  `image_limits` seulement), nouveau `tests/e2e/composer.spec.js`.
- **Constat vérifié** : `server.py:1511` écrit `"max": 3` alors que `models.py:336` donne `count: 8` ;
  `attach.js:25-26` : 3 images, 2 Mo, refus sans suite. Mesuré : 6 contrôles au composeur à 1440 px, 315 px entre
  titre et composeur, niveau à 6 choix ; à 360 px le bouton « aller à la fin » recouvre la dernière étape.
- **Changements** : (a) `max` lu dans les limites du modèle servi, ouvert à 5 d'abord. (b) refus d'un document trop
  gros avec une action (« Envoyer les premières pages », « Coller le texte »). (c) un seul « + » (Joindre, modes,
  Outils) ; trombone et puce « Plus d'outils » retirés ; dépôt visible seulement en mode code ; modèle dans la barre
  du haut ; niveau en 3 choix ; composeur 40 px sous le titre. (d) `.btn-jump` au-dessus du composeur.
- **Mesure** : `scripts/chat_ux_rig.py` : contrôles visibles (6 → 4, téléphone 5 → 3), écart titre-composeur
  (315 → 40 px), captures regardées à 1440 et 360 px, clair / sombre, FR / EN ; 5 images lues en réel.
- **Acceptation** : chiffres ci-dessus, aucune cible < 40 px, `trigger_bench.py` inchangé, budget statique tenu.
- **Risque** : dépôt et niveaux fins moins découvrables : (c) attend l'accord du propriétaire, (a) (b) (d) non.

## Contrats entre chantiers
- 2 écrit `st["last_check"]`, 1 le lit (repli sur `last_run`) ; 3 le garde dans l'état de « Continuer ».
- 4 expose les champs de `make_slides`, 5 les contrôle dans `deckcheck` : la session F se mesure après les deux.
- Personne ne touche `birds/harness/agent.py`, `llm.py`, `office_plan.py`, `office.py` dans ce lot.

## Plus tard, dans l'ordre
1. Boucle du chat alignée sur la boucle de code (`agent.py` : compaction des résultats, pause « continue », porte de
   fin, ligne de faits) : vu sur Excel t2 « promet une correction qu'elle ne fait pas ». M–L, derrière un réglage.
2. Cache de préfixe : résumé et conclusion avec les mêmes outils, `supersede` différé ; seuil doux de compaction
   (24 000 jetons) **avant** le passage du serveur à 131 072. Après la mesure du chantier 1 (c).
3. Code visible pendant l'écriture (`llm.py`, `canvas-code.js`) ; état « Bird termine une autre demande », requêtes
   et pages listées (57 s sans premier mot) ; pastille de réflexion à hauteur fixe, « passer la réflexion ».
4. Aperçu fidèle et versions du vrai fichier à côté du chat (`filejobs.py`, LibreOffice du Runner).
5. Opérations Office manquantes (image, diapo déplacée, graphique natif) ; `make_sheet` à plusieurs feuilles ;
   recherche → livrable dans le canevas ; PDF : tableaux par positions, formulaires ; anciens .doc / .xls / .ppt.
6. Chat : appels indépendants en parallèle ; `ask_user` en cours de travail ; `web_search` / `read_page` dans la
   boucle de code (un contenu lu ramène les cartes d'autorisation).
7. Premier chargement : 204 requêtes, 4,62 Mo ; paquet du premier écran, empreintes, cache long.
8. Envoi de fichiers au-delà de 4,5 Mo (où et combien de temps : décision du propriétaire) ; sous-tâches : pas maintenant.
