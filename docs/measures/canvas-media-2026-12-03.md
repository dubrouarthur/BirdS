# Images des pages et des documents : jamais une adresse inventée (03/12/2026)

Rapport du propriétaire (production, 02/12/2026), canevas Code « Châteaux de la Loire » (4 fichiers, 900 lignes) :

- tour N : « Lecture du document canvas/kit.css — échec » deux fois, puis « Nouvelle version du code : style.css » ;
- tour N+1, « ajoute des images » : aucune étape d'outil, un bloc de code vide « HTML · Copier · index.html » dans la
  réponse, et dans la console de l'aperçu une adresse Unsplash **inventée**
  (`photo-1548625361-987767906794`, invérifiable, peut-être pas un château ; l'aperçu isolé n'a de toute façon pas de
  réseau) ; puces proposées : « Ajoute des images aux châteaux » (ce qui venait d'être fait).

## Causes trouvées

| Symptôme | Cause racine |
| --- | --- |
| Image inventée (code) | Aucun chemin d'images pour une page : le modèle écrivait seul un `<img src="https://…">` ; rien ne vérifiait les adresses des fichiers. |
| Image inventée (documents) | `![alt](url)` ou `<img>` **au milieu d'une phrase** restait du texte avec son adresse (seule une image seule sur sa ligne devenait une recherche). |
| Pas d'étapes | Un tour d'édition de code = un seul patch à l'aveugle : aucun plan, aucun outil d'images. |
| Pas assez de réflexion | Un tour de canevas tournait **sans niveau du Mode Réflexion** (`reflexion` jamais passé à `agent.run`) : ni budget de raisonnement, ni choix « Auto ». |
| `canvas/kit.css — échec` ×2 | `read_file` refusait `.css` et `.js` (« unsupported file type ») : **aucun** fichier CSS/JS du canevas n'était lisible ; `canvas/kit.css` et `kit.css` étaient deux appels différents pour la garde de répétition. |
| Bloc de code vide | Le modèle écrit parfois une clôture qui ne contient que le nom du fichier (`html index.html` / `index.html`) avant la vraie : `parse_files` l'écartait, mais elle restait dans le texte « avant » montré dans le chat. |
| Puce « Ajoute des images » juste après | Les indices de la page (`code.hints`) ne savaient pas si elle avait des images ; les puces du modèle n'étaient filtrées que sur l'égalité exacte avec la demande. |
| (vu en capture) Aperçu vide après la v2 | Deux versions dessinées coup sur coup : chaque cadre retirait « les autres », donc l'un l'autre (`shown()` de canvas.js). |
| (vu en capture) `ReferenceError: totals` à chaque fin de tour | `syncConvFootprint` appelait `totals(convUsages())` hors de `views.js` (app.js, déjà dans HEAD). |

## Corrections (à la racine)

- **`birds/canvas/codemedia.py`** (nouveau) : sur « ajoute des images » dans une page ouverte, **Bird choisit** ce que
  montre chaque image (un appel structuré, schéma validé par `check` ; les titres h2–h4 et les noms listés par le script
  en secours), le harnais lance **une étape « Images sous licence libre » par sujet** (`images.search_web` :
  Openverse puis Wikimedia Commons, licence lue et vérifiée, auteur et source gardés), et les images trouvées
  deviennent **des fichiers de la page** (`images/chateau-de-chambord.jpg`, 960–1200 px, ≤ 110 ko) : octets envoyés
  comme `canvas_media`, crédit gardé dans `doc.media[id].file`. Le modèle reçoit la liste des fichiers à utiliser ;
  une image trouvée qu'il n'a pas placée va sous le titre qui la nomme.
- **Garde** (après chaque tour de code, création comprise) : toute adresse d'image (`<img src>`, `srcset`, `<source>`,
  `url()` CSS, chaîne de script) qui ne vient ni des mots de la personne ni d'un résultat d'outil de la conversation, et
  tout nom local qu'aucun fichier ne porte, est remplacée par l'image libre du même sujet (son `alt`, le nom à côté
  dans le script) ou **retirée** ; la réponse le dit (« 1 adresse d'image écrite sans source vérifiable : 1 remplacée
  … »).
- **Crédits visibles** : pied de page « Crédits des images » écrit et tenu à jour par Bird (auteur, licence, lien
  source), `alt` ajouté à chaque image ; le .zip contient les fichiers images et un `CREDITS.md`.
- **Aperçu sans réseau** : chaque `images/…` de la page reçoit ses octets en `data:` (la CSP du cadre n'accepte que
  `data:`/`blob:`) ; aucune requête vers un tiers (vérifié en e2e).
- **Documents** : une image écrite dans une phrase (Markdown ou `<img>`) devient une figure à part, cherchée par ses
  mots ; une adresse qui ne nomme rien (identifiant Unsplash) est abandonnée.
- **Réflexion** : un tour de canevas reçoit maintenant le niveau du Mode Réflexion ; en « Auto », plancher
  **Faucon** (4 000 caractères ≈ 1 731 jetons de raisonnement, forcé) quand le harnais a planifié des étapes
  (images), **Hirondelle** (1 500 ≈ 689 jetons) pour toute autre édition ; un oiseau choisi par la personne n'est
  jamais changé. Pas d'auto-vérification de la réponse sur des fichiers (le harnais les vérifie : coderepair, garde).
- **Fichiers du canevas lisibles** : `.css .js .mjs .ts .svg .py .sql .sh .mmd .htm` ; `canvas/kit.css` lu = résumé
  du kit (variables, classes, « ne le réécris jamais ») au lieu de 740 lignes ; `canvas/kit.css` = `kit.css` pour la
  garde de répétition (jamais deux lectures identiques en échec).
- **Chat** : plus aucune clôture de code dans la réponse d'un tour de code (`code.prose`).
- **Puces** : `hints.images` ; « Ajouter des images » proposée seulement à une page sans images ; une puce de Bird qui
  redemande des images à une page qui en a est écartée (`followups.justDone`). La garde générique reste
  `nextsteps.already_asked` (autre chantier).

## Mesures (avant = HEAD f221175, après = cette branche), hors ligne, jeu fixe `evals/canvas_media.json`

`scripts/canvas_media_eval.py --before <copie de HEAD>` (aucun modèle, aucun réseau ; même instrument des deux côtés :
toute adresse des fichiers que la personne n'a pas écrite).

| Mesure | Avant | Après |
| --- | --- | --- |
| Demandes d'images sur une page ouverte qui planifient la recherche d'images | 0 / 15 | **15 / 15** |
| Faux plans sur d'autres éditions (« ajoute une page contact », « retire les images »…) | 0 / 13 | 0 / 13 |
| Réponses de code laissant une adresse d'image inventée | 7 / 10 | **0 / 10** |
| Adresses inventées restant dans les pages | 14 | **0** |
| Adresse donnée par la personne gardée | 1 / 1 | 1 / 1 |
| Réponses de chat avec un bloc de code (dont le bloc vide) | 1 / 10 | **0 / 10** |
| Documents laissant une adresse d'image inventée | 3 / 5 | **0 / 5** |
| Figures cherchées dans ces documents | 2 | 4 |
| `read_file` canvas/kit.css · style.css · script.js | échec · échec · échec | 993 · 33 · 113 caractères |

Banc des déclenchements (`scripts/trigger_bench.py`) : avant **12463/12463**, après **12491/12491** (nouvelle famille
`code_pictures` 28/28 : 15 demandes, 13 non ; aucune autre famille ne bouge).

Latence (bornes, le réseau d'images étant fermé dans ce bac à sable) : plan de Bird ≤ 5 s (un appel structuré de
≤ 240 jetons), recherches 3 en parallèle bornées à 18 s avant le patch, garde ≤ 10 s après (cache LRU des recherches) ;
raisonnement borné à 1 731 jetons (Faucon) ou 689 (Hirondelle) au lieu d'un raisonnement non borné jusqu'au
`think_chars` de 12 000 caractères. Sondes live non faites : l'endpoint n'a pas été sollicité et Openverse / Commons
répondent 403 par le proxy de ce bac à sable ; les recherches réelles sont celles déjà en production pour les
documents (§ 12 de docs/CANVAS.md).

## Tests

- `tests/test_canvas_code_media.py` (24) : demandes d'images oui/non, plan validé, titres en secours, garde
  (img, srcset, CSS, script, nom local absent, adresse de la personne gardée), crédits et `alt` tenus à jour, `file`
  gardé au retour du navigateur, tour complet (2 étapes, invite, `canvas_media`, plus d'Unsplash, pied de crédits,
  pas de clôture, puce), aucune image trouvée (rien d'ajouté, dit), fichiers du canevas lisibles, plancher de
  réflexion (et oiseau choisi respecté), image dans une phrase d'un document.
- `tests/js/canvas-code-media.test.mjs` : `data:` dans l'aperçu, .zip avec images et CREDITS.md, puces.
- `tests/e2e/canvas_code_pictures.spec.js` + `tests/e2e/canvas_pictures_server.py` (modèle scripté, vraies photos
  libres enregistrées du Mont-Saint-Michel, aucun réseau) : 12 vérifications × 4 (1440/360, clair/sombre), toutes ok.

Captures regardées : `docs/screenshots/canvas-media-*.png` (page avec images créditées 1440 clair, crédits 1440
sombre, 360 sombre, crédits 360 clair ; document avec figures créditées 1440 clair, 360 sombre).

## Reste à faire

- Sonde live sur l'endpoint (taux de pages où le modèle place lui-même les fichiers donnés, latence réelle des
  recherches) dès qu'il répond ; exemples d'entraînement de l'appel `codemedia.ask` à ajouter au prochain lot.
- « refais le design » sur une page ouverte n'est pas reconnu comme une édition par `intents.edit_ask` (hors de ce
  chantier : routeur / autre workflow).
- La garde générique des puces (`nextsteps`) est traitée par l'autre chantier.

## Revue adverse (03/12/2026)

Mêmes scripts (`scripts/canvas_media_eval.py --before <copie>`, `scripts/trigger_bench.py`), jeu fixe agrandi :
3 réponses de code de plus (`review_svg_poster_meta` : `<svg><image href>`, `<video poster>`, `<meta og:image>`,
`<link rel=icon>` ; `review_image_set` : `image-set("…")` et `url()` sans extension ; `review_js_noext` : `img.src`,
`photo:` sans extension) et 11 non-demandes (« image de marque », « imagine… », « ajoute une icône », « change la
taille des images », « une image vaut mille mots », « meilleure image de l'entreprise », « compresse les images »…).

| Mesure (jeu agrandi)                              | Base f221175 | Bâtisseur fa83e40 | Après revue |
| ------------------------------------------------- | ------------ | ----------------- | ----------- |
| Demandes d'images qui planifient la recherche     | 0/15         | 15/15             | **15/15**   |
| Faux plans sur d'autres demandes                  | 0/24         | 3/24              | **0/24**    |
| Réponses de code avec une adresse inventée        | 10/13 (23)   | 3/13 (9 adresses) | **0/13 (0)**|
| Adresse donnée par la personne gardée             | 1/1          | 1/1               | 1/1         |
| Documents avec une adresse inventée               | 3/5          | 0/5               | 0/5         |
| Réponses de chat avec un bloc de code             | 1/13         | 0/13              | 0/13        |
| Banc des déclenchements                           | —            | 12491/12491       | **12502/12502** (`code_pictures` 39/39) |

Corrections :
- garde : `<image href|xlink:href>`, `poster`, `<input type=image>`, toute adresse d'image dans une autre balise
  (`<link>`, `<meta>`, `<object>`, `<embed>`, `<iframe>` ; jamais `<a href>`), tout `url()` distant hors `@import` et
  `@font-face`, `image-set("…")`, et une chaîne de script qui est une image par sa place (`.src =`, `photo:`,
  `backgroundImage`…) même sans extension ; un appel d'API (`fetch` vers open-meteo) reste ;
- indice `wants` : un déterminant seul (« des », « une ») ne suffit plus, un mot d'ajout ou la demande réduite aux
  images ; « image de marque / de l'entreprise », « brand image », « une image vaut », taille / alignement / poids des
  images exclus ;
- garde de répétition : seuls `canvas/`, `pieces-jointes/` et `./` sont retirés du chemin (« data/a.csv » et
  « b/a.csv » étaient pris pour le même appel et `read_file` retiré du tour).

Latence (bornes, débit mesuré de l'endpoint ≈ 51 jetons/s) : plancher Hirondelle ≤ 689 jetons ≈ 13,5 s au plus sur
un tour de canevas écrit par le modèle, Faucon ≤ 1 731 jetons ≈ 34 s au plus sur un tour d'images, plus ≤ 18 s de
recherche ; ce sont des plafonds (le raisonnement est coupé au budget), pas des durées mesurées.

Reste ouvert : une image en définition de référence Markdown (`![a][1]` + `[1]: https://…`) ou dans un SVG écrit dans
un paragraphe de document reste du texte affiché (jamais chargé : le rendu échappe) ; adresse coupée en morceaux
dans un script (`"https://images.unsplash" + ".com/…"`) non vue ; réponses de code hors canevas (chat) non gardées.
