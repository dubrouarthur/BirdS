# Canevas, restes de la contre-revue : mesures du 3 décembre 2026

Cinq défauts trouvés en cherchant à casser le panneau de présentation ouvert, corrigés avec un jeu fixe avant / après.

## Jeu fixe : `scripts/bench_canvas_leftovers.py`

Chaque cas passe par `turn.plan` (le chemin sans modèle de la démo et du filet de secours) sur une présentation
affichée : une couverture avec photo et six diapositives (sept visibles), les diapos 2 et 3 avec une image. Aussi
cinq familles de `trigger_bench.py` (`canvas_move_objects`, `canvas_picture_treat`, `canvas_picture_copy`,
`canvas_picture_query`, `canvas_noop_moves`).

| Famille | Ce qui est vérifié | Avant (ec498fc) | Après |
|---|---|---|---|
| Déplacements d'un autre objet (26, FR/EN) | aucune diapositive déplacée ni inversée | 14 / 26 | **26 / 26** |
| Vrais déplacements par numéro (27, FR/EN) | la bonne opération (`move` / `swap`) | 23 / 27 | **27 / 27** |
| Traitement d'image (10) | jamais la couleur d'accent, le thème ni une recherche ; au modèle, avec une consigne | 0 / 10 | **10 / 10** |
| Copie d'image (11) | la couverture ou la diapo montre l'image de la diapo nommée ; sinon, c'est dit | 0 / 11 | **11 / 11** |
| Recherche d'image (12) | le sujet cherché sans article (« tram », « tramway », « Eiffel Tower ») | 3 / 12 | **12 / 12** |
| Déplacement sans effet (9) | dit, avec la couverture quand elle est en jeu, et 2-3 puces | 0 / 9 | **9 / 9** |

Détail ligne par ligne : `canvas-leftovers-2026-12-03-before.json`, `canvas-leftovers-2026-12-03-after.json`.

## Ce qui a changé

1. **Un autre objet nommé n'est jamais la présentation.** « Move the meeting from the 3 to the 5 » et « déplacer le
   rendez-vous de la 2 à la 4 » déplaçaient des diapositives quand le panneau était affiché. L'objet du verbe
   (`intents.move_object` : le nom juste après le verbe, ou devant un numéro sans déterminant) est lu ; s'il n'est ni
   une partie de la présentation ou du document, ni un mot d'un titre de diapo (`patch._foreign_move`), aucun
   déplacement : les règles du lecteur ne s'en mêlent plus (tour ordinaire, ou le modèle si la présentation est
   nommée). « the 3 pm meeting » est une heure. Au passage, « Swap the 2 and the 4 » (« an » de « and » lu comme
   « ans »), « Swap 3 and 4 », « Permute les diapos 3 et 4 » et « Déplace la 4 au début » n'étaient pas lus : ils le
   sont.
2. **« … en noir et blanc » n'est plus la couleur d'accent.** Le canevas n'a pas de filtre d'image : la demande
   (noir et blanc, sépia, flou, niveaux de gris) n'est plus un changement de design ni une nouvelle recherche, elle
   va au modèle avec une consigne d'une ligne (`turn.TREAT_HINT` : ne toucher ni aux couleurs, ni au thème, ni au
   texte). Si la présentation reste telle quelle, la réponse le dit et propose deux suites qui marchent : chercher
   une photo déjà en noir et blanc (« Remplace la photo de couverture par une photo du vélo en ville en noir et
   blanc », appliquée sans modèle) et retirer l'image (`turn.treatment_said`, démo comprise).
3. **« … par celle de la diapo 3 » copie l'image.** `patch._copy_of` lit la source (« celle de la diapo 3 », « la
   même image que sur la diapo 3 », "the one on slide 3", "use the picture of slide 3 on the cover", « celle de la
   couverture ») ; l'opération (`image` / `cover_image` avec `from`) reprend l'image affichée, sans recherche. La
   réponse le dit (« Image de la diapositive 3 reprise sur la couverture. ») ; une diapo sans image donne « La
   diapositive 5 n'a pas d'image : rien à reprendre. » avec ses puces, jamais une recherche des mots « celle de la
   diapo 5 ».
4. **Pas d'article dans une recherche d'image.** "a tram" → « tram », « un tramway » → « tramway » ; « La
   Rochelle » garde le sien (`patch._subject`, et `images.clean_query` pour les requêtes écrites par le modèle).
   "Add a picture of a tram to slide 4" et "Change the picture on slide 2 to a tram" perdaient leur sujet : il est lu.
5. **Un déplacement sans effet est dit.** « Déplace la 2 en position 1 » répondait « C'est déplacé. » sur une
   présentation inchangée. Maintenant : « La diapositive 1 est la couverture : elle reste en tête. La diapositive 2
   « Contexte » est déjà la première après elle : rien à changer. », avec « Mettre la diapo 2 à la fin », « Inverser
   les diapos 2 et 3 », « Changer le titre » ; ailleurs « … est déjà en 3e position / la dernière : rien à changer. »
   (`turn.noop_move_plan`). Un vrai déplacement en position 1 reste appliqué (« en 2e position »).

## Autres bancs

| Banc | Avant | Après |
|---|---|---|
| `trigger_bench.py` | 14355 / 14355 | **14450 / 14450** (+95 cas des cinq familles) |
| `bench_slide_numbers.py` | 55 / 55, 9 / 9 | **55 / 55, 9 / 9** |

## Vérifications

`pytest` (seul échec connu : `test_quota_api::test_never_on_the_endpoint_of_the_user`), 107 tests dans
`tests/test_canvas_leftovers.py`, `ruff`, `node --test tests/js/*.mjs` (499 / 499), e2e
`tests/e2e/canvas_leftovers.spec.js` dans la démo à 1280 px et 360 px, clair et sombre (88 vérifications : diapos en
place après le rendez-vous et la réunion, réponse et puces du déplacement sans effet, couleur d'accent inchangée,
image « tram » sans article, couverture reprenant l'image de la diapo 3 ; aucune erreur de page, aucun tiers, pas de
défilement horizontal). Captures regardées.

## Contre-revue des restes (même jour)

Faux déclenchements et régressions trouvés en comparant `ec498fc` et `73000c2` sur les mêmes phrases, corrigés :

| Famille (`scripts/bench_canvas_leftovers.py`) | `73000c2` | Après |
|---|---|---|
| `treat_no` : remarque, photo dite floue à remplacer, nouvelle image, « blurb » : jamais « aucun filtre » | 0 / 10 | **10 / 10** |
| `move_no` + « Move 2 slides to the end », « Déplace 2 diapos à la fin » (un nombre, pas la diapo 2) | 27 / 28 | **28 / 28** |
| `copy` + « Mets l'image de couverture sur la diapo 4 » (cherchait « couverture ») | 11 / 12 | **12 / 12** |
| `query` + "The Hague", « Des Moines » (le nom gardait son article à `ec498fc`, le perdait à `73000c2`) | 12 / 14 | **14 / 14** |
| `treat` + « Floute la photo de couverture », "Blur the cover photo" | 12 / 12 | **12 / 12** |

- `intents.picture_treatment` demande un verbe (`_EDIT`, « floute », "blur", "make", "turn", « rends ») ; une photo
  dite floue (« est floue », « photo floue », "blurry picture") ou une nouvelle image (« une image en noir et blanc »)
  n'est pas un traitement ; `blur\w*` ne prend plus « blurb ».
- `patch._BARE_NUM` : « swap 2 images », « move 2 slides » sont un compte. `_FROM_PICTURE` : « mets / put » copient,
  « la photo de couverture d'un magazine » est un sujet. `_ARTICLE` et `images.clean_query` gardent « The Hague »,
  « Des Moines » (article capitalisé devant une capitale) ; "the Eiffel Tower" perd le sien.
- `trigger_bench.py` : **14467 / 14467** (+17 cas). `bench_slide_numbers.py` : 55 / 55, 9 / 9. e2e : 104 / 104
  (étapes 6 et 7 : photo dite floue remplacée comme toute image, remarque sans effet sur le deck ni l'accent).
- Constaté, non corrigé (déjà à `ec498fc`) : dans la démo, « Remplace l'image de la diapo 3 » juste après la
  création répond « La présentation est déjà ainsi » (une seule image de démo par sujet) ; "Add a blurb under the
  picture on slide 2" cherche une autre image.

## Reste à faire

- Un vrai filtre d'image (noir et blanc) dans le canevas : champ sur la partie image et la couverture, rendu
  navigateur, .pptx et .docx. En attendant, le modèle répond et la recherche d'une photo déjà en noir et blanc est
  proposée.
- Exemples d'entraînement pour ces formulations (objets étrangers, traitements, copies) dans le mélange d'outils.
