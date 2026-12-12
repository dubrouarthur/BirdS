# Documents en plusieurs tours : présentation, classeur, contrat (11/12/2026, 23 h – 23 h 25 UTC)

Priorité du propriétaire : « l'agent, le multi-tours, le travail sur les documents ». Trois parcours fixes de 12 tours
(`evals/office_edit/multiturn.json`), joués par la vraie application (`/api/chat`, Bird Runner local, tour après tour
avec ce que la page renvoie : historique, pièce jointe, fichiers livrés, élément du canevas et ses versions, journal de
patchs du classeur). Chaque fichier que la personne tiendrait après le tour est rouvert (python-pptx, python-docx,
openpyxl ; valeurs des formules recalculées par LibreOffice) et comparé au fichier du tour précédent
(`scripts/multiturn_judge.py`). Rien n'est jugé à la main.

    .venv/bin/python scripts/documents_journeys.py --multiturn --shared-slot --label after --out out/multiturn

- Modèle : Bird 35B Fast (`bird-35b-fast`), un seul créneau de génération, contexte 32 k, partagé pendant la mesure
  avec deux autres bancs (jeux en plusieurs tours de l'Atelier, présentations natives) : les secondes comptent l'attente.
- **2 passages par parcours, pas plus** : « avant » = code du commit `4f0c175` (avant ce lot), « après » = `8f83ec3` +
  les fichiers de ce lot (arbres séparés, mêmes scripts de banc). Données : `multiturn-docs-2026-12-11.json`.
- Pas de web sur la machine de mesure (recherche et Wikipédia refusées) : le deck de la tour Eiffel est fait de la
  fiche encyclopédique enregistrée (`encyclopedia_tour_eiffel.json`), comme pour `documents-2026-12-11.md`.
- Correction du banc pendant le lot : « exporte en PowerPoint » sur le canevas rend un événement `deliver` que la page
  télécharge elle-même (`/api/canvas/export`) ; le banc ne le voyait pas (0/3 au passage « avant »). Il le fait
  maintenant comme la page, et le tour MA t5 du passage « avant » a été rejugé ainsi (sans nouvel appel au modèle) :
  3/3. Le total « avant » est donc 25/46, et non 22/46.

## Résultat

| Parcours | Contrôles avant | Contrôles après | Secondes avant → après | Appels modèle | Jetons lus / écrits avant → après |
| --- | --- | --- | --- | --- | --- |
| MA présentation (5 tours) | 11/15 | 10/15 | 173 → 256 | 12 → 19 | 76 854 / 1 670 → 93 363 / 2 261 |
| MB classeur .xlsx (4 tours) | 6/19 | 10/19 | 104 → 68 | 14 → 14 | 24 184 / 588 → 24 337 / 372 |
| MC contrat .docx (3 tours) | 8/12 | **12/12** | 81 → 51 | 15 → 14 | 94 239 / 932 → 86 306 / 877 |
| **Total** | **25/46** | **32/46** | 358 → 375 | 41 → 47 | |

## Tour par tour

« Même élément » = le tour livre la version suivante du même document (même famille de fichier, même élément du
canevas), jamais un second document.

| Tour | Demande | Avant | Après | Ce que montre le fichier rouvert |
| --- | --- | --- | --- | --- |
| MA t1 | Fais une présentation sur la tour Eiffel | 2/2, 152 s | 2/2, 151 s | 10 diapos les deux fois (`make_deck` refusé, `make_slides` renvoyé 2 fois par le contrôle du deck, puis construit) ; avant : « Ce qu'il faut retenir » en double |
| MA t2 | ajoute une diapo sur sa construction avec des chiffres | 2/4, 15 s | 1/4, 23 s | même élément v2 les deux fois. Avant : « La construction en chiffres » (18 038 pièces, 2,5 millions de rivets…). Après : une 2e diapo « Construite en deux ans » qui recopie le contenu d'une autre diapo, sans chiffre de construction — la réponse dit « ajoutée ». Les deux fois, l'export du canevas n'a ni sommaire, ni sources, ni « Merci » (le fichier de `make_slides` du tour 1 les avait) |
| MA t3 | rends le style plus sobre | 1/3, 1 s | 1/3, 80 s | avant : réponse sans modèle « La présentation est déjà ainsi : rien à changer » (faux : « sobre » lu comme le nom du thème déjà en place). Après : le modèle décide ; il lance 5 commandes sur Bird Runner (dont 4 en échec, voir limites), réécrit le deck dans le canevas sans changer le thème, et répond honnêtement « Je n'ai pas modifié la présentation… précisez ». Style non changé les deux fois |
| MA t4 | mets la diapo 3 en premier | 3/3, 2 s | 3/3, 1 s | v3 : la diapo 3 passe juste après la couverture, l'ordre des autres est gardé |
| MA t5 | exporte en PowerPoint | 3/3 (rejugé), 3 s | 3/3, 1 s | .pptx de la v3, mêmes titres |
| MB t1 | ajoute une colonne total | 2/3, 33 s | 3/3, 19 s | avant : `Total` en D avec **`=B4+C4` en D2** (chaque total additionne le mois de deux lignes plus bas, D12 et D13 = 0), et la réponse le dit. Après : `=B2+C2` … `=B13+C13`, valeurs justes |
| MB t2 | fais un graphique des ventes par mois | 1/5, 27 s | 2/5, 11 s | les deux fois : pas de graphique dans le classeur, une fiche d'analyse dans le chat, calculée sur le fichier **tel que joint** (3 colonnes, sans le total du tour 1). Avant, sa phrase était fausse (« Février arrive en tête avec 11 800 ») |
| MB t3 | ajoute une feuille synthèse avec moyenne et max | 2/6, 17 s | 3/6, 19 s | les deux fois : feuille « Synthèse » = copie des 12 valeurs de Boutique, ni moyenne ni max, sans le dire (« elle présente la moyenne… ») |
| MB t4 | mets en forme les montants en euros | 1/5, 26 s | 2/5, 19 s | les deux fois : € posé sur la seule colonne Total, pas sur Boutique ni En ligne |
| MC t1 | corrige les fautes | 3/3, 39 s | 3/3, 26 s | v2 : fautes corrigées, 4 articles, tableau, en-tête et pied gardés |
| MC t2 | ajoute une section conclusion | 4/4, 26 s | 4/4, 12 s | v3 : titre « Conclusion » et son paragraphe |
| MC t3 | mets le titre en gras et centré | 1/5, 16 s | **5/5**, 12 s | avant : aucune opération pour le faire, rien de livré et la réponse affirme « le titre était déjà en gras et centré » (faux). Après : `format_text` → v4, titre en gras et centré, mots inchangés, conclusion et corrections gardées |

## Causes trouvées, et ce qui a été corrigé

1. **Opérations manquantes sur le vrai fichier** (MC t3, et « mets la diapo 3 en premier » sur un .pptx joint) :
   `edit_office_file` n'avait ni mise en forme du texte ni déplacement de diapo ; le modèle répondait « déjà fait ».
   Ajouts : `format_text` (gras, italique, alignement d'un paragraphe ou d'une forme ; la carte du fichier montre
   « centered, bold » et le compte rendu compte un changement d'aspect) et `move_slide` (la diapo avec tout ce qu'elle
   porte, les autres gardent leur ordre) ; `set_theme theme=…` repeint un deck fait par Bird, jamais le modèle de la
   personne. Mesuré : MC t3 1/5 → 5/5.
2. **Formule de colonne écrite pour la mauvaise ligne** (MB t1 avant, `=B4+C4` recopié sur D2:D13) : la formule d'une
   plage est celle de la première cellule ; quand toutes les cellules qu'elle lit sont sur une autre ligne de la plage,
   elle est refusée avec la formule juste (« …mais elle lit la ligne 4 : écris =B2+C2 »), dans le Classeur
   (`workbook/ops.py`, avant d'appliquer : le planificateur la corrige) et dans `edit_office_file`. Mesuré : MB t1
   2/3 → 3/3 ; au passage « après » le planificateur a écrit `=B2+C2` du premier coup, le refus n'a donc pas été
   déclenché en réel (testé hors ligne).
3. **Formules sans valeur** : une formule écrite par openpyxl n'a pas de valeur en cache, donc la carte du fichier,
   le compte rendu et le modèle voyaient `=SUM(Ventes!B3:B14)` sans le nombre (cause de la Synthèse fausse 2 fois sur
   3 au second lot Excel). Le moteur de formules de Bird (`workbook/formula.py`, borné, sans eval) calcule maintenant
   ces valeurs : la carte montre `=B2+C2 (= 20700)`, le compte rendu donne « Values of the formulas written, computed
   by Bird » et signale une formule en erreur (`#DIV/0!`) ou qui lit au-delà de la dernière valeur d'une colonne
   (signature d'une plage décalée en recopiant) : « CHECK THESE FORMULAS … fix them now ». Non exercé en réel : aucun
   tour des 3 parcours n'est passé par `edit_office_file` sur le classeur (tout MB est resté au planificateur).
4. **Deux numérotations de version pour un même classeur** : le Classeur dit « version 2, 3 » (journal de patchs du
   navigateur) ; si la boucle prenait ensuite la main, elle livrait « ventes-v2.xlsx », une seconde version 2. La
   version suivante du fichier vient maintenant après celles du Classeur (`agenttool.patch_count`). Testé hors ligne.
5. **Relance après une modification entièrement refusée** (`agent.py`, `OFFICE_RETRY`) : un `edit_office_file` ou
   `run_office_script` qui n'a rien changé, sans aucune version livrée dans le tour, renvoie une fois sa raison au
   modèle, comme `MAKE_RETRY` pour `make_*` (au second lot Excel, le tour finissait sur une promesse). Pas déclenché
   dans ces 24 tours (aucun refus total) ; testé hors ligne.
6. **La grille à côté du chat montrait le fichier tel que joint**, jamais la version livrée par la boucle. Elle ouvre
   maintenant la version la plus récente livrée (« Ouvrir dans le tableur » sur la carte du fichier modifié, et
   « Ouvrir comme classeur » sur la pièce jointe), la suit quand un tour en livre une nouvelle (annoncé aux lecteurs
   d'écran), et la dit en lecture seule au-dessus de la ligne de formule (« Version 4 livrée par Bird, en lecture
   seule : pour la modifier, demandez-le à Bird ») : ses modifications ne seraient gardées nulle part, chaque
   tentative le dit. Captures regardées : `docs/screenshots/grid-delivered-2026-12-11/` (1440 px et 360 px, clair et
   sombre ; aucune requête vers un tiers, pas de débordement, aucune erreur de page), script
   `scripts/grid_delivered_shots.js`.
7. **« plus sobre » pris pour le nom d'un thème** (MA t3 avant) : un adjectif de style précédé de « plus / moins / un
   peu » compare avec l'aspect montré ; la règle sans modèle ne s'applique plus, le modèle décide. La fausse
   affirmation « déjà ainsi » a disparu, mais le style n'a pas été changé pour autant (voir plus bas). Banc des
   déclenchements : **38565/38565**.

## Ce qui échoue encore (mesuré, non corrigé ici)

1. **Classeur, planificateur** (MB t2 à t4, 0 progrès sur le fond) : une feuille de synthèse demandée « avec moyenne et
   max » est rendue comme une copie des valeurs ; « les montants en euros » ne formate qu'une colonne ; « fais un
   graphique » donne une fiche d'analyse dans le chat et non un graphique dans le classeur. Ce sont des choix du
   planificateur (`workbook/planner.py`) contre sa propre consigne (« jamais un patch qui ne ferait qu'une partie de
   la demande »). Piste : une vérification du patch contre la demande (statistique demandée absente des formules,
   plage de format plus étroite que les montants) renvoyée au planificateur, et des exemples d'entraînement — à
   mesurer sur ce même jeu.
2. **La fiche d'analyse lit le fichier tel que joint** (MB t2) : le tableau qu'elle profile est lu avant que le journal
   de patchs du navigateur soit rejoué (`analysis/hooks.py`, hors lot) : le total du tour 1 n'y est pas.
3. **Deck dans le canevas** (MA t2, MA t3, hors lot : chemin d'édition du canevas) : une diapo « ajoutée » qui recopie
   une autre diapo ; « plus sobre » sans changement de thème ; et l'export du canevas n'a ni sommaire, ni diapo
   Sources, ni « Merci », alors que le fichier `make_slides` du tour 1 les a — les sources disparaissent du fichier
   téléchargé après la première modification.
4. Le banc lance Bird Runner depuis un arbre de travail dont `.venv` est un lien : dans son bac à sable, l'interpréteur
   n'est pas trouvé (code 127). Seul MA t3 « après » l'a touché (4 commandes sur 5 en échec, ~80 s) ; les autres tours
   n'appellent pas le Runner. À corriger dans le banc (interpréteur résolu avant lancement) avant la prochaine mesure.
5. Le choix de passer « plus sobre » au modèle n'a été mesuré qu'une fois et n'a pas réussi : 1 passage ne dit pas
   si le modèle le fera mieux que la règle.

## Tests

- `tests/test_multiturn_docs.py` (15) : `move_slide`, `format_text`, `set_theme theme`, relance après un refus
  total, valeurs calculées et formules signalées, formule de colonne d'une autre ligne refusée (outil et Classeur),
  numérotation après les versions du Classeur.
- `tests/test_canvas_decks.py` : « plus sobre », « un peu moins sombre », « less dark » vont au modèle ; « passe au
  style sobre » reste appliqué tel quel.
- `tests/js/workbook-core.test.mjs`, `workbook-app.test.mjs`, `officeedit.test.mjs` : famille d'un fichier
  (« -v3 »), version la plus récente livrée, grille en lecture seule, bouton « Ouvrir dans le tableur ».
- Suites des modules touchés : `2151 passed` (documents, Office, classeur, decks, canevas, analyse) ; `node --test
  tests/js/*.test.mjs` : 1179 passés ; `ruff` propre sur les fichiers du lot (les 7 erreurs restantes sont dans `birds/web/academy.py`, hors lot).
