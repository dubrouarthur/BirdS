# Le chat autour de l'agent : ce qui coûte encore de la qualité (11/12/2026, soir)

Étude en lecture seule, sans appel au modèle, aucun code modifié. Références : `chat-plan.md` (Qwen Chat vu sur sa page
servie : accueil, composeur, menus, téléphone ; jamais vu en conversation), `qwenchat.md`, `agents-compare.md`,
`docs/measures/chat-ux-2026-12-11.md`, `code-path-2026-12-11.md`. Kimi n'a pas été rouvert ce soir.
**Mesures de ce soir** : la vraie application sur le backend enregistré (`scripts/chat_ux_rig.py`), Chromium, 1440×900 et
360×740, clair, FR ; captures regardées dans `/tmp/claude-0/s/774047353808/scratchpad/shots/` (temporaire, non versionné).
Les numéros de ligne bougent : le nom fait foi. Tailles : S ≤ 1 jour, M quelques jours, L une semaine.
Hors de ce document (lots en cours) : bloc-notes, vérifications des jeux, Excel, panneau de session, génération d'image.

## État des lots de `chat-plan.md`

| Lot | État ce soir | Preuve |
| --- | --- | --- |
| WP1 route de réponse 35B | **fait** | `models.py:327` `route="chat"` ; réel : premier mot 7,4 à 12,3 s, texte écrit au fil de l'eau |
| WP2 contrôles qui corrigent | reste | `tests/test_selfcheck_recompute.py` absent ; non remesuré |
| WP3 bogues visibles | **presque fait** | « null », « false », barre du haut corrigés ; reste le bouton « aller à la fin » sur téléphone |
| WP4 tour lisible | **moitié** | vue de travail faite (`work-view.js`) ; pastille de réflexion, hauteur stable, « passer » : non faits |
| WP5 poids du prompt | reste | suivi dans `next-boucle.md` (6 000 jetons relus par appel) |
| WP6 sources | interface **faite** | pastille, liste, bulle avec extrait (`turns.js`, `answers.js:501`) ; reste le fournisseur (propriétaire) |
| WP7 composeur | **reste** | 6 contrôles mesurés à 1440 px (écart 1) |
| WP9 code visible pendant l'écriture | **reste** | le canevas suit fichier par fichier, pas mot à mot (écart 3) |
| WP10 exécution de code | **fait** en production | Bird Runner par défaut (`REPRISE.md`) |
| WP11 pièces jointes | **reste** | 3 images, 2 Mo, mesurés ce soir (écart 2) |
| WP12 menu du modèle | **fait** sur ce que j'ai vu | 3 lignes utilisables, une phrase chacune, rien de grisé (`model-1440.png`, démo ; non vu avec un modèle hébergé) |
| WP16 premier chargement | **reste, a empiré** | 204 requêtes ce soir, 194 dans le plan (écart 5) |
| WP8, WP13 | non revérifiés | écran « Ce que Bird retient » présent (`personal-i18n.js:179`) |
| WP14 voix, WP17 « Apprendre » | non commencés | `voice_api.py`, `tools/learn.py` absents ; WP15 image : autre lot |

Déjà au niveau, non reproposé : flux incrémental de la réponse (`turns.js` `updateStream`), reprise après coupure
(`/api/chat/resume`), file d'attente, Stop + Continuer, régénérer, puces de suite (`canvas_work.chips`, `nextsteps.py`),
fiches tenues jusqu'à la réponse. Mesuré ce soir : connexion refusée → carte « La réponse n'a pas abouti » + « Réessayer »
en **0,28 s**, message gardé ; à 360 px aucun débordement horizontal, aucune cible de la conversation sous 40 px.

## Les 8 écarts qui comptent maintenant, par effet / effort

### 1. Composeur : 6 contrôles et 315 px de vide, là où Qwen en a 4 collés au titre — S à M
- **Les meilleurs** : Qwen Chat, accueil = une phrase + composeur (« + », champ, niveau, UN bouton d'action), rien dessous
  tant qu'aucun mode n'est choisi ; menu de niveau à 3 choix (WP7, vu sur la page servie).
- **Bird** (mesuré) : trombone, « + Outils », dépôt, niveau, modèle, envoyer = **6** (`index.html:195-231`). Bas du titre
  vers 250 px, haut du composeur à **567 px**. Dessous : 4 amorces, la puce « Plus d'outils » qui double « + Outils », une
  ligne « Bêta », une note, deux liens. Le menu « + Outils » ouvert **recouvre le titre** (`plus-1440.png`). Niveau : 6
  choix (`reflexion-data.js:5-6`).
- **Effet** : premier écran plus chargé que celui des meilleurs, deux entrées pour la même chose.
- **Changement** : un seul « + » sur bureau (Joindre, modes, Outils) ; trombone et puce « Plus d'outils » retirés ; dépôt
  seulement quand un dépôt ou le mode code est actif ; modèle dans la barre du haut (`btn-model` l'ouvre déjà) ; niveau en 3
  choix, le détail dans Réglages ; composeur 40 px sous le titre ; menu sous le composeur. Fichiers : `index.html`,
  `first-screen.css`, `quick-actions.js`, `reflexion.js`, nouveau `tests/e2e/composer.spec.js`.
- **Mesure** : contrôles visibles (6 → 4), écart titre-composeur (315 → 40 px), captures 1440 et 390, clair et sombre ;
  `trigger_bench.py` inchangé. **Risque** : dépôt et niveaux fins moins découvrables (accord du propriétaire, déjà demandé).

### 2. Images : la page plafonne à 3 alors que Bird 35B en lit 8 ; document refusé à 2 Mo sans issue — S puis M
- **Les meilleurs** : Qwen Chat, 5 images et 5 documents par tour, 20 Mo chacun (`/api/config` servi).
- **Bird** : `server.py:1511` écrit `"max": 3` en dur dans `/api/health` ; `models.py:336` donne `count: 8` à Bird 35B.
  Mesuré : 5 images déposées → « 2 images ignorées : 3 au plus par message » ; un PDF de 3 Mo → toast « big.pdf dépasse
  2 Mo. » et rien d'autre (`attach.js:26`, `:409`).
- **Effet** : un rapport ordinaire ou cinq photos sont refusés, sans suite proposée.
- **Changement** : (S) `max` lu dans les limites du modèle servi ; le refus propose une action (« Envoyer les premières
  pages », « Coller le texte »). (M) envoi par morceaux au-delà des 4,5 Mo d'une requête : le propriétaire dit où garder
  le fichier et combien de temps. Fichiers : `server.py`, `attach.js`, `tools/files.py`.
- **Mesure** : 5 images acceptées et lues en réel (photo, capture, PDF scanné) ; refus sur 20 documents réels de 1 à 20 Mo.
  **Risque** : 8 images à 1 568 px pèsent sur la fenêtre de 32 768 jetons : ouvrir à 5 d'abord, mesurer.

### 3. Pendant qu'un fichier s'écrit, la personne ne voit qu'une ligne — M à L
- **Les meilleurs** : Qwen Chat (Web Dev) remplit l'onglet Code pendant l'écriture puis bascule sur l'aperçu (WP9, lu dans
  son CSS, jamais vu en marche) ; Claude Code et Qwen Code affichent le diff dès l'appel.
- **Bird** : `canvas_work.py` envoie la page au canevas après chaque fichier écrit (`emit_doc(…, "stream")`, vers 388-397) ;
  aucun delta d'appel d'outil dans `llm.py`. Réel : carte du canevas à 11,4 s pour 30 lignes ; un tour de création dure 95 à
  115 s (`code-path-2026-12-11.md`) avec, par fichier, « Écrit score.test.js… » et des secondes.
- **Effet** : sur les tours les plus longs du produit, rien ne prouve que Bird avance tant qu'un gros fichier n'est pas fini.
- **Changement** : diffuser le champ `content` de `project_write` pendant sa génération (lecture partielle du JSON de
  l'appel) vers l'onglet Code, en brouillon sans version. Premier pas S : compteur de lignes écrites sur la ligne d'étape.
  Fichiers : `llm.py`, `work.py`, `canvas_work.py` (occupés : au lot de la boucle), `canvas-code.js`, `work-view.js`.
- **Mesure** : délai avant le premier caractère de code visible (cible < 3 s après le début de l'appel) sur le compteur de
  clics et le snake ; durée du tour inchangée. **Risque** : JSON partiel mal lu (n'afficher que ce qui est sûr).

### 4. Réflexion : la zone change de hauteur, pas de pastille calme, pas de « passer » — S (pastille), M (passer)
- **Les meilleurs** : Qwen, une pastille sur une ligne (titre qui miroite, puis « Réflexion terminée · 12 s »), résumé
  derrière un filet à l'ouverture, `think_skip` (WP4).
- **Bird** : zone de travail mesurée en réel à 57 → 102 → 80 px quand l'aperçu paraît puis part (`chat-ux-2026-12-11.md`,
  « Reste à faire ») ; ni miroitement ni « passer » (recherche dans `static/` et `agent.py` : rien).
- **Effet** : la page bouge pendant l'attente ; en niveau élevé on ne peut qu'arrêter tout le tour.
- **Changement** : hauteur réservée fixe pour l'aperçu (2 lignes) ; pastille selon la spécification du plan, statique sous
  `prefers-reduced-motion` ; « Passer la réflexion » = signal d'arrêt de la réflexion dans `agent.py` (lot de la boucle).
  Fichiers : `turns.js`, `activity.js`, `reflexion.css`, `i18n.js`.
- **Mesure** : hauteur du tour sondée toutes les 0,4 s sur `rig work` (une seule valeur pendant le travail) ; délai entre
  « passer » et le premier mot. **Risque** : réponse moins bonne après « passer » : le dire sur le reçu du tour.

### 5. Premier chargement : 204 requêtes, 4,62 Mo décodés — M
- **Les meilleurs** : cible du plan (WP16), moins de 30 requêtes et 1,5 Mo.
- **Bird** (mesuré, local, accueil) : **204 réponses, 4 621 296 octets** décodés (gzip actif), 44 `modulepreload` ;
  `cache-control: max-age=0, must-revalidate` sur `/static/app.js` : chaque retour revalide chaque fichier.
  `test_static_payload_budget` dépasse déjà son plafond (5 442 171 pour 5 440 000).
- **Effet** : sur un téléphone en 4G le premier écran attend des dizaines d'allers-retours ; le local cache le problème.
- **Changement** : un paquet pour le premier écran, noms avec empreinte et cache long, le reste à la demande (`lazy.js`).
  Fichiers : `birds/web/assets.py`, `index.html`, `scripts/perf_measure.js`.
- **Mesure** : `perf_measure.js` en profil bridé : requêtes, octets transférés, délai avant composeur utilisable.
  **Risque** : un cache long sans empreinte servirait une vieille page.

### 6. Téléphone 360 px : composeur à 5 contrôles, bouton « aller à la fin » sur les étapes — S
- **Les meilleurs** : Qwen, « + », champ, action ; niveau en première ligne de la feuille « + », modes à plat dessous.
- **Bird** (mesuré) : « + », dépôt, niveau, modèle, envoyer ; pendant un tour de travail le bouton rond recouvre la fin de
  la dernière ligne d'étape (`work-360-12000.png`, `app.css` `.btn-jump` vers 12336) ; la feuille « + » a 4 lignes et
  renvoie les modes à un second écran (`plus-360.png`).
- **Changement** : niveau et modes dans la feuille ; bouton « aller à la fin » au-dessus du composeur, hors de la colonne
  des étapes. Fichiers : `index.html`, `first-screen.css`, `app.css`.
- **Mesure** : contrôles (5 → 3), recouvrement nul sur `rig work` à 360 et 390 px, sombre et EN. **Risque** : faible.

### 7. Texte d'un tour de travail : puces de journal, et carte d'accord au mauvais motif — S
- **Les meilleurs** : Claude Code et Kimi finissent par une phrase ; fichiers et tests sont dans l'interface.
- **Bird** : `canvas_work.py:1028` « Projet créé : n fichiers, n lignes (…) » et `:1113` « Non vérifié dans le navigateur
  (…). » restent dans le texte alors que le bilan de la page les affiche (vu en double en réel) ; la carte d'accord du
  réglage « Demander avant chaque exécution » parle d'un « contenu lu pendant cette requête » et d'un « brouillon »
  (`i18n.js:617`), faux ici.
- **Effet** : la réponse se lit comme un journal et se déprécie ; la carte inquiète à tort.
- **Changement** : retirer ces puces quand l'événement de bilan part ; motif `reason: "setting"` sur l'événement `confirm`
  avec son texte. Fichiers : `canvas_work.py` (occupé), `i18n.js`, `ask-user.js`.
- **Mesure** : sur les 7 parcours, lignes du texte qui répètent le bilan (cible 0) ; capture de la carte.
  **Risque** : un tour sans bilan perdrait l'information : garder la puce si l'événement n'est pas parti.

### 8. Attente longue sans premier mot : 57 s avec la seule ligne d'activité — M
- **Les meilleurs** : Qwen Chat et Kimi (recherche) listent les requêtes lancées puis les pages lues, une par une.
- **Bird** : réel, « trouve-moi des applis pour apprendre le piano » : premier signe 0,75 s, premier mot **57,1 s**, « ligne
  d'activité seule » ; le message générique n'arrive qu'à 25 s (`turns.js` `SLOW_AFTER_S`). La durée comprend l'attente de
  l'unique emplacement du modèle, que la page ne dit pas.
- **Effet** : près d'une minute sans savoir si Bird cherche, attend son tour ou est bloqué.
- **Changement** : état « Bird termine une autre demande » quand la génération n'a pas commencé (événement `status`) ;
  requêtes et pages lues listées dans la zone de travail comme les étapes de code (`work-data.js` replie déjà les lectures).
  Fichiers : `backends.py`, `activity-data.js`, `work-data.js`.
- **Mesure** : plus long silence sans changement visible (sonde de 0,4 s) sur 5 tours de recherche réels.
  **Risque** : ne jamais nommer matériel ni lieu. Ce tour avait la recherche refusée par le bac à sable : à remesurer.

## Vu en passant (autre lot) et non vérifié
- Panneau de session : ouvert pendant le tour de travail à 1440 px, avec l'avertissement jaune « Bird écrit et relit le
  code, mais ne l'exécute pas » (`work-1440-5000.png`, backend enregistré) : ton à revoir par le lot du panneau.
- Rien de réel ce soir (emplacement occupé) : les chiffres réels viennent des mesures du jour.
- Non tranché : dépôt de fichier sur toute la zone de conversation, menu de niveau ouvert, délai de la carte d'erreur sur
  un point d'accès mort (8,7 s dans le plan), puces de suite après un tour réel.
- Qwen Chat en conversation n'a jamais été vu : les cibles des écarts 3 et 4 viennent de son CSS et de ses libellés.
