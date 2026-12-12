# Le canevas de Bird

Code : `birds/canvas/` (format, patchs, images, exports, tours), `birds/web/canvas_web.py` (événements, points d'accès,
cadre d'aperçu), `birds/web/canvas_demo.py` (démo scriptée), `birds/web/static/canvas*.js|css` (panneau).
Tests : `tests/test_canvas.py`, `tests/js/canvas.test.mjs`, `tests/e2e/canvas.spec.js`. Essai réel : `scripts/canvas_eval.py`.
Retouches de design (couleurs, polices, mises en page, composants, chartes) : `docs/DESIGN_TOOLS.md`.

## 1. Le principe

Bird est un petit modèle : il ne dessine jamais une mise en page. Il écrit du **contenu** dans un petit format texte,
proche du Markdown, que le harnais lit avec indulgence et range dans un **modèle de document** unique ; ce document est
dessiné dans des thèmes déjà conçus (Sobre, Moderne, Chaleureux — les mêmes que le moteur bureautique), en direct dans
le canevas et en .pptx / .docx / .xlsx. Comme les artefacts de Claude : le modèle écrit, le harnais compose.

```
---
title: Plan mobilité 2027
subtitle: Comité de direction
theme: moderne
---
# Contexte
- 40 % des trajets font moins de 5 km
::: image query="vélo en ville"
:::
# Chiffres clés
::: kpi
1,2 M€ | Budget | +8 %
31 % | Part modale
:::
# Évolution
::: chart type=bar unit="M€"
2023: 1,1
2024: 1,4
:::
# Calendrier
::: timeline
T1 2026 : pilote
:::
> « Mesurer avant de généraliser. » — Une élue
```

Blocs : `kpi`, `chart` (bar, line, pie), `table` (ou un tableau `| a | b |`), `timeline`, `steps` (étapes d'une
méthode), `compare` (`A | B` puis les points, ou « A : » suivi de puces), `cards` (`Nom : description`),
`image query="…"`, `quote` (ou `>`), `code` (ou une clôture ` ``` `), `note` / `attention` (encadrés), `notes` (notes
de l'orateur). En tête : `image: <mots>` pour la photo de couverture. Une mise en page peut être demandée
(`# Titre {versus}` ou `layout: étapes`) ; le harnais ne la garde que si le contenu s'y prête (§ 9). Les
alias français sont lus (`graphique`, `frise`, `citation`, `tableau`, `chiffres`…). Un `chart` n'a jamais de
source écrite par le modèle : la provenance, le type qui va avec les données, la phrase à retenir, la mise en page
commune aperçu / .pptx / .docx et l'alternative texte viennent du harnais ([CHARTS.md](CHARTS.md)).

**Le parseur ne plante jamais** (`dsl.parse`, essai à données aléatoires dans les tests) et liste ses réparations :
bloc `:::` non fermé, titres numérotés (« Diapositive 3 : »), titre du deck en `#` et diapositives en `##`, « Titre : »
au lieu d'un en-tête, séparateurs `---` (Marp), image Markdown `![vélo](url)` (l'URL n'est **jamais** suivie : ses mots
deviennent la requête), phrase d'introduction avant le premier titre (laissée dans le chat), réponse coupée par la
limite de longueur (le début est gardé, le chat le dit). Une liste simple est lue pour ce qu'elle est (`convert.enrich`,
mêmes règles que le moteur bureautique) : « 2023 : 1,1 M€ » × 4 → graphique, dates → frise, « « … » — Auteur » →
citation, 1 à 4 chiffres courts → tuiles. Aucun chiffre n'est inventé : tout vient des puces.

## 2. Quand le canevas s'ouvre

`birds/canvas/intents.py`, sur les seuls mots de l'utilisateur : une présentation, un document (rapport, note de
synthèse, compte rendu…), une page web / du code visuel (HTML, CSS, JS, SVG, script Python), un schéma (organigramme,
logigramme, flowchart). Jamais sur une question pratique (« comment faire une présentation ? »), un mail, un résumé, une
traduction ; la liste `OFFICE_NO` du banc de déclenchement ne l'ouvre pas (test). **Un format de fichier nommé**
(« une présentation pptx », « un document Word ») garde le chemin entraîné `make_slides` / `make_document` : le fichier
est livré comme avant **et** proposé dans le canevas (« Ouvrir dans le canevas »). Un tableur reste fait par
`make_sheet` et s'ouvre en mini-tableur. Les présentations de recherche du Mode Agent restent à l'équipe ; leur
fichier est aussi proposé dans le canevas.

## 3. Un tour de canevas

- **Création.** Pour ce tour seulement, `make_slides` / `make_document` / `make_sheet` sortent du bloc d'outils, et
  le message utilisateur reçoit la courte spécification du format (`turn.SPEC`, ~170 tokens). Les tours ordinaires
  gardent le bloc d'outils entraîné **octet pour octet** (test). Pendant que le modèle écrit, le texte est relu toutes
  les 0,35 s : chaque nouveau bloc apparaît dans le canevas (`canvas` phase `stream`), le chat ne reçoit pas le
  contenu (une carte « Rédaction en cours… »). Rattrapages d'un 4B : un appel `make_slides` fait quand même est capté
  (`canvas_sink`) et ses arguments deviennent le document ; les arguments écrits en JSON dans le texte aussi ; les
  relances « aucun fichier n'a été créé » / « appelle make_chart » sont coupées sur ces tours.
- **Modification, sans modèle** (`patch.direct_ops`) : « supprime la diapo 3 », « duplique la slide 2 », « inverse
  les slides 2 et 3 », « mets la diapo 4 au début », « passe en thème chaleureux », « remplace l'image de la slide 1 par
  une photo de tramway », « une autre image pour la diapo 2 », « retire l'image… », « renomme la slide 2 en … ».
- **Modification par le modèle** (`patch.parse_patch`) : il reçoit le plan avec les repères `[b1]`, `[b2]`… et écrit
  `@replace b3` + le bloc, `@after b4` + le bloc, `@delete b2`, `@theme warm`. Indulgent : verbes français, `@`
  oublié (ligne en capitales), bloc qui garde son repère `[b3]` (= remplacer b3), nouveaux blocs sans opération
  (placés où l'utilisateur l'a dit, sinon avant la diapositive de clôture), document entier réécrit (« plus court ») :
  nouvelle version qui garde le thème, les images et les repères des blocs au même titre. Sur un tour de
  modification, aucun outil n'est proposé, sauf la recherche web si les mots la demandent.
- **« Demander à Bird » sur un bloc** : seul ce bloc est donné au modèle, qui le réécrit.
- **Code** : le fichier complet est rendu et réécrit en entier (« mets le bouton en vert »).

Chaque résultat est une **version** (v1, v2…) du même artefact ; le navigateur les garde (localStorage, 24 au plus,
v1 toujours) et passe de l'une à l'autre sans diff. L'historique du modèle reçoit une ligne de mémo
(`[canvas deck v3 « … »: b1 Contexte; b2 …]`).

## 4. Le panneau

Bureau : à droite du chat (la barre latérale se replie sous 1 700 px tant qu'il est ouvert, la préférence enregistrée
n'est pas touchée). Téléphone (< 1 000 px) : feuille plein écran, Échap ou × pour revenir au chat.

**Séparateur redimensionnable** (bureau, > 1 000 px ; `canvas.js` « the divider », `canvas.css` `.cv-resizer`) : entre
le chat et le panneau, pour tous les types (présentation, document, code, tableur, classeur). On le glisse à la souris,
au doigt ou au stylet (événements pointeur, capture du pointeur, une écriture de `--cv-w` par image) ; les cadres
d'aperçu du code ne captent jamais le glissement (`html.cv-resizing` : `pointer-events: none` et voile). Bornes : le
chat garde 420 px, le panneau 360 px ; à moins de 24 px de la largeur par défaut, il s'y aimante. Double-clic ou
Entrée : largeur par défaut. Clavier : `role="separator"` focalisable, `aria-valuenow` / `min` / `max` (part du
panneau en %), ← / → par 16 px (Maj : 64 px), Origine = minimum, Fin = maximum. La part est mémorisée dans ce
navigateur seulement (`localStorage` « bird.cv.ratio », lectures et écritures sous `try`) et suit la barre latérale
et la fenêtre sans dériver. Au repos, un trait de 1 px ; au survol, au focus et pendant le glissement, une pastille
d'accent (jetons du thème, clair et sombre ; sans transition si mouvement réduit). « Agrandir » reste un préréglage
(≈ 70 %) ; « Réduire » rend la largeur choisie ; un simple clic sur le séparateur le garde (seul un vrai glissement
l'abandonne), et il n'est proposé que s'il élargit le panneau. La zone de prise déborde côté panneau : la barre de
défilement du chat, collée au séparateur, reste au chat. Caché sur téléphone et tablette (feuille plein écran).

- **Présentation / document** : couverture, puis une diapositive ou une section par bloc, dessinée selon son contenu
  principal (graphique, tableau, frise, tuiles, citation, image à côté du texte, phrase seule). Clic (ou Entrée / F2)
  sur un texte : édition sur place, Entrée ou sortie du champ = nouvelle version, Échap annule. Par bloc : monter,
  descendre, dupliquer, supprimer, image (chercher, une autre, importer, retirer), « Demander à Bird ». Thème en trois
  pastilles. Télécharger : .pptx, .docx (moteur bureautique, mêmes thèmes, graphiques natifs, images créditées, sans
  sommaire ni diapositive de clôture que le canevas ne montre pas), PDF (impression, une diapositive 16:9 par page).
  « Copier » donne le Markdown.
- **Code** : onglets Aperçu / Code (aperçu par défaut une fois le fichier complet). HTML, CSS, JS et SVG tournent dans
  `/canvas/frame` ; les erreurs de console s'affichent, avec « Corriger avec Bird ». Les schémas `flowchart` / `graph`
  sont dessinés par un petit moteur maison (`canvas-flow.js`, formes, étiquettes, retours en arrière) : pas de
  bibliothèque Mermaid. Python et JSON : vérification de syntaxe côté serveur (`/api/canvas/check`), **jamais
  d'exécution**.
- **Mini-tableur** : grille éditable (barre de formule, flèches, Maj+flèches pour sélectionner), formules `=SOMME`,
  `=MOYENNE`, `MIN`, `MAX`, `NB`, `ARRONDI(x;n)`, `SI(c;a;b)`, `PRODUIT` (et leurs noms anglais), références et plages,
  `%`, décimales françaises ; erreurs `#DIV/0!`, `#CYCLE!`, `#NOM?`… — évaluées sans `eval()`. Tri par colonne,
  « Graphique » sur une sélection (libellés + colonnes numériques), « Demander à Bird » sur une sélection (tableau
  Markdown dans la zone de saisie), export .xlsx et CSV. À l'export .xlsx (`birds/canvas/sheetfx.py`), les formules
  passent en OOXML (noms anglais, séparateur `,`, décimales `.`, lignes décalées sous l'en-tête) et chaque valeur
  calculable est écrite en cache (`<v>`), pour les aperçus de fichiers. À côté du chat, la grille prend la hauteur du
  panneau (elle défile en dedans, ligne d'en-tête et numéros figés) ; panneau étroit (≤ 780 px) : la barre de formule
  garde sa ligne, tri, « Graphique », « Demander à Bird » et « + Ligne / + Colonne » passent dans le menu « ⋯ »
  (fenêtre ancrée ; Échap, un clic ailleurs ou une action la ferment). « Plein écran » (bureau) : le tableau occupe
  toute la fenêtre, le chat derrière est inerte ; « Afficher à côté du chat » ou Échap le ramène.

Accessibilité : boutons nommés, barre d'outils par bloc, onglets au clavier (flèches), grille `role=grid` avec
cellule active, statut `aria-live` (« Bird écrit… 3 diapositives »), annonce de chaque nouvelle version, focus rendu
au bouton d'origine à la fermeture.

## 5. Sécurité

- Le texte du modèle et de l'utilisateur n'entre dans la page qu'en nœuds texte (`textContent`) ou par le rendu
  Markdown échappé du chat. Les icônes sont des constantes.
- **Aperçu du code** : `iframe src="/canvas/frame" sandbox="allow-scripts"` (sans `allow-same-origin` : origine
  opaque, aucun accès à l'application, à son stockage ni à ses cookies). Le cadre a sa propre CSP :
  `default-src 'none'; connect-src 'none'; img-src data: blob:; font-src data:; form-action 'none'; sandbox
allow-scripts` — **aucune requête réseau**. La CSP de l'application n'autorise que `frame-src 'self'` : le cadre ne
  peut pas naviguer ailleurs. Le code arrive par `postMessage` ; la console revient de même (source vérifiée). Le test
  de bout en bout vérifie depuis le cadre : `parent.document`, `localStorage`, `fetch` local et distant échouent.
- **Images** : `::: image query="…"` est résolu par le harnais (Wikimedia Commons, fichiers bitmap, licence lue sur
  Commons et vérifiée libre — CC0, domaine public, CC BY, CC BY-SA ; NC/ND refusées —, crédit et lien source gardés,
  octets re-encodés côté serveur). Jamais une URL écrite par le modèle. En démo : une illustration abstraite dessinée
  sur place, étiquetée « Illustration (démo) ». Aucune image trouvée : un emplacement « Chercher une image », rien
  d'inventé. Le navigateur ne contacte aucun tiers (test : aucune requête hors origine).
- **Courbe, tableau, section nommée** (30/11/2026) : « insère cette courbe dans le document » place le graphique
  (ou le tableau) que la conversation contient déjà, à l'identique, sans passer par le modèle
  (`birds/canvas/inserts.py`) ; « améliore la section 2 », « développe la partie sur le marché » visent ce bloc
  (`patch.named_target`). Mesure : `docs/measures/doc-followups-2026-11-30.md` (11/32 → 32/32).
- **Édition de code jamais coupée** (30/11/2026) : quand la limite de longueur tombe pendant une édition, seul ce
  que le modèle a fini est appliqué (jamais la copie tronquée d'un fichier), puis le harnais redemande une fois le
  reste en blocs RECHERCHER / REMPLACER ; s'il en reste encore, la réponse nomme le fichier. Mesure :
  `docs/measures/code-cut-2026-11-30.md` (5 → 0 réponses « coupée », 3 → 0 fichiers tronqués).
- **Images des documents** (30/11/2026, `birds/canvas/pictures.py`) : un document qui arrive sans image (fait par
  `make_document` puis adopté, ou écrit dans le canevas) reçoit une image d'en-tête (`doc.cover`, bandeau au-dessus
  du titre, dans le .docx aussi) et jusqu'à trois figures légendées, là où le sujet se montre. Le modèle choisit
  (appel court, schéma validé) ; les titres ne sont que le filet ; le harnais cherche, vérifie la licence et crédite ;
  rien n'est laissé vide. Mesures : `docs/measures/doc-pictures-2026-11-30.md` (0 → 2,5 images par document, 10/10
  avec en-tête ; requêtes françaises 20/23 → 22/23 une fois la langue transmise à la recherche).
- **Images gardées** (30/11/2026) : chaque image appartient à UN livrable d'UNE conversation
  (`canvas-media.js`, clé conversation / artefact / id : deux decks numérotent tous deux w1, w2…). Les octets vont
  dans IndexedDB (`keep.js`, 40 Mo / 30 jours, rien ne quitte le navigateur), la légende, la licence et la source
  restent avec la conversation ; une petite image (≤ 90 000 caractères base64) y reste aussi pour s'afficher avant
  la réponse d'IndexedDB. Sans IndexedDB (fenêtre privée), une copie allégée (≤ 960 px) est gardée avec la
  conversation. Avant : cache global par id seul (le deck B remplaçait la photo du deck A) et photo de plus de
  90 000 caractères jamais gardée (une photo de 1280 px en fait ~270 000) : au rechargement ou au retour sur la
  conversation, 6 images sur 7 dans `tests/e2e/canvas_media_keep.spec.js` ; après : 7 sur 7, bureau et 360 px,
  clair et sombre. Tests : `tests/js/canvas-media.test.mjs` (8 cas).
- **Points d'accès** (`same-origin`, limite de débit, code d'accès comme `/api/tool`) : `POST /api/canvas/export`
  (document revalidé champ par champ — types, tailles, identifiants `b\d+`, parties connues ; corps ≤ 4,4 Mo pour
  Vercel ; images ≤ 10 × 700 Ko base64 ; aucun chemin de fichier venu du client), `POST /api/canvas/image` (requête de
  mots, identifiant de média contrôlé), `POST /api/canvas/check`, `GET /canvas/frame`, `POST /api/canvas/import`
  (un .docx joint, ≤ 2 Mo, ouvert en document : `birds/canvas/docx_round.py`, rien n'est gardé ; l'export reçoit le
  fichier d'origine, vérifié par son SHA-256, et rend ce fichier avec les changements écrits dedans, en-tête
  `X-Bird-Docx: patched`, sinon un nouveau fichier, `rebuilt`). Le document envoyé avec un
  message est revalidé ; invalide, il est ignoré (le tour reste ordinaire), trop gros (> 400 000 caractères) : 413.
- **Injection de formules** : à l'export .xlsx, les formules qui sortent du fichier (`HYPERLINK`, `WEBSERVICE`, DDE
  `cmd|…`, liens externes…) sont écrites comme texte (moteur bureautique) ; le CSV préfixe d'une apostrophe toute
  cellule texte commençant par `= + - @`.

## 6. Mesures

|                                                     | avant (base + office-engine) | après                                                                |
| --------------------------------------------------- | ---------------------------- | -------------------------------------------------------------------- |
| pytest                                              | 1 510 réussis                | 1 616 réussis (+106 canevas)                                         |
| node --test tests/js                                | 39                           | 48                                                                   |
| banc de déclenchement                               | 872/875                      | 872/875 (inchangé : le canevas a sa propre détection, testée à part) |
| poids statique de l'app                             | 736 Ko                       | 863 Ko (+126 Ko brut, +34 Ko gzip)                                   |
| e2e canevas (démo, 1440 et 360 px, clair et sombre) | —                            | 4 parcours, 60 vérifications, 0 erreur de page, 0 requête tierce     |

## 7. Ce qui reste à vérifier

- **Le vrai modèle** : mesuré le 27/11/2026 (Bird S 4B, vLLM, `scripts/canvas_eval.py`, 16 générations en tout),
  voir § 8. Le format texte est suivi ; les opérations de modification copiaient l'exemple du format (corrigé, à
  re-mesurer en direct).
- La recherche d'images Commons n'a été testée qu'avec un faux client (pas de réseau ici).
- L'impression PDF repose sur les pages nommées CSS (Chromium) ; Firefox imprime en portrait.
- L'édition sur place utilise `contenteditable="plaintext-only"` (repli sur `true` ailleurs).

## 8. Le canevas, interrupteur mesuré (`BIRD_CANVAS_OFF`)

`BIRD_CANVAS_OFF=1` (réglage du déploiement, `Settings.canvas`) : chaque tour est ordinaire, les outils entraînés
`make_slides` / `make_document` / `make_sheet` font le fichier, et le canevas l'adopte seulement (« Ouvrir dans le
canevas »). Par défaut (activé) : une demande de création claire est écrite au format texte à côté du chat ; tout ce
qui n'est pas clairement une création reste un tour ordinaire, où le modèle choisit lui-même son outil entraîné.

Mesure en direct, 27/11/2026, Bird S 4B (endpoint de production, mêmes cas que `canvas_eval.py`) :

| Cas                                   | Canevas activé (format texte)                                   | `BIRD_CANVAS_OFF=1` (outil entraîné adopté)        |
| ------------------------------------- | --------------------------------------------------------------- | -------------------------------------------------- |
| Présentation 5 diapositives           | ✔ 5 diapositives, kpi + graphique + frise + citation, 1 réparation (bloc non fermé) | ✔ 5 diapositives, listes seules ; le chat recopie tout le contenu |
| Note de synthèse                      | ✔ 5 sections, encadré, 351 jetons, 7 s                          | ✔ 5 sections, 373 jetons                           |
| Page web                              | ✔ HTML complet (après une recherche web)                        | —                                                  |
| Schéma                                | ✔ Mermaid, 123 jetons                                           | —                                                  |
| **Format suivi (création)**           | **4/4**                                                         | 2/2 par l'outil (sans blocs riches)                |
| Bloc ciblé (« Demander à Bird »)      | ✔ réécrit, 6/6 identifiants gardés                              | —                                                  |
| « ajoute une slide sur les risques »  | ✘ 2/2 : l'exemple du format recopié (`@replace b3`, `@delete b2`) : une diapositive perdue | —                         |
| « plus court »                        | ✘ 2/2 : même recopie, le deck s'allonge                         | —                                                  |
| « passe en thème chaleureux »         | ✘ non reconnu comme modification (corrigé : `passe` est un verbe d'édition, appliqué sans modèle) | —           |
| **Modifications réussies**            | **1/6** avant correction                                        | —                                                  |

Décision : le canevas reste activé pour la création (le format est suivi et plus riche que le chemin entraîné).
Les modifications libres sont réparées côté harnais (exemple sans identifiants réels, opérations non demandées
écartées, voir le commit suivant) ; à re-mesurer en direct avant toute autre décision. Si elles restent sous 5/6,
`BIRD_CANVAS_OFF=1` reste le repli.

Réparations du harnais après cette mesure (rejouées hors ligne sur les réponses réelles, `tests/test_canvas.py`
`LIVE_ADD` / `LIVE_SHORT`) : l'exemple du format n'a plus d'identifiant réel (`@after <repère>`) ; une opération que
les mots de la personne ne demandent pas est écartée (`patch.fit` : suppression, thème ou déplacement non demandés, un
remplacement à côté du bloc demandé en ajout, un ajout ou un bloc rallongé sur « plus court ») ; si rien ne reste, le
chat le dit au lieu d'afficher les opérations. Sur les deux réponses réelles : « ajoute une slide » donne 6 diapositives
sur 6 attendues, toutes gardées ; « plus court » ne casse plus rien. L'effet du nouvel exemple sur le modèle reste à
mesurer en direct (budget de générations atteint).

## 9. Diapositives « exceptionnelles » : 21 mises en page, quatre thèmes, images libres (branche `canvas-decks`)

Code : `birds/canvas/layouts.py` (catalogue et choix), `birds/canvas/deck_pptx.py` (le .pptx), `birds/canvas/images.py`
(Openverse, Commons, cache), `birds/web/static/canvas-layouts.js` (la même règle dans le navigateur). Tests :
`tests/test_canvas_decks.py`, `tests/js/canvas-layouts.test.mjs`, `tests/e2e/canvas-decks.spec.js`. Mesure :
`scripts/deck_eval.py`, fichiers `docs/measures/deck-eval-2026-11-28-*.json`.

**Le modèle type, le harnais compose.** Le modèle écrit des diapositives typées (`kpi`, `compare`, `steps`, `cards`,
`chart`, `image`…) et peut nommer une mise en page ; `layouts.pick` choisit parmi 21 mises en page conçues —
intercalaire, sommaire, message clé, points, deux colonnes, chiffre clé géant, rangée de chiffres, face à face (VS),
comparaison à 3 colonnes, frise, étapes, citation, image à gauche / à droite, plein cadre, galerie, graphique + message
clé, tableau, cartes (équipe, piliers), clôture, code — plus la couverture plein cadre avec photo. Le choix du modèle
n'est gardé que si le contenu s'y prête (`fits` : un « chiffre clé » sans chiffre est refusé, jamais forcé). Une liste
écrite à côté d'un bloc dessiné seul (`- …` puis `::: cards`, habitude du 4B) devient deux diapositives (`split`) :
rien n'est perdu. Menu « Mise en page » par diapositive : seules les mises en page compatibles sont proposées.

**Aperçu = fichier.** Le navigateur (`canvas-layouts.js`) et le .pptx (`deck_pptx.py`) appliquent la même règle,
vérifiée sur un jeu commun (`tests/fixtures/canvas_layouts.json`, 34 cas, pytest et node). Les palettes CSS (`--d-*`)
sont celles de `deck_pptx.PALETTES` (test). Même grille (1 pouce = 7,5 cqi), même police (Carlito, jumelle métrique de
Calibri ; Georgia pour les titres Terracotta). Chaque thème a son masque .pptx (fond) ; graphiques natifs éditables ;
crédit de chaque image sur la diapositive et dans les notes.

**Thèmes** : Bleu Bird, Forêt, Terracotta, Nuit (sombre). « passe en thème nuit » est appliqué sans modèle.

**Images** : la requête vient du modèle (en anglais depuis la mesure ci-dessous, les fonds Openverse / Commons étant
surtout anglophones), jamais une URL. Openverse d'abord (licences demandées à l'API ET revérifiées par résultat :
CC0, marque domaine public, CC BY, CC BY-SA ; auteur obligatoire hors domaine public), puis Commons ; le résultat doit
parler de la requête (`relevant` : un mot pour une requête courte, deux au-delà ; Commons aussi depuis la mesure),
une requête longue est retentée courte, rien plutôt qu'une image hors sujet. Récupération par le garde d'egress,
ré-encodage serveur, cache mémoire (96 entrées, 1 h), 8 images par deck au plus en 20 s. Le navigateur reçoit des
octets (blob:) : aucune requête tierce (e2e). « Une autre image » / « Sans image » par diapositive et pour la couverture.

**Panneau** : diapositives qui apparaissent une à une pendant l'écriture (animation coupée si `prefers-reduced-motion`),
poignée pour glisser-déposer (les flèches restent pour le clavier), ✦ « Demander à Bird » par diapositive, versions
avec « Restaurer cette version », thème appliqué à l'instant. Carte du chat : la couverture en miniature, « N
diapositives · M mises en page », puis 2-3 suites concrètes selon ce qui manque (images, chiffres clés, clôture,
« Plus court », thème suivant).

### Mesure en direct, 28/11/2026 (Bird S 4B, endpoint de production, 6 demandes fixes, 26 générations au total)

« avant » = la base `8d439bd` ; « après » = cette branche (passage `after3`, spécification finale ; `after` et
`after2` sont les passages intermédiaires, gardés). Mises en page comptées telles que dessinées (règle de canvas.js
pour la base, `layouts.pick` après). Recherche d'images : `BIRD_PIN_DNS=0` (le bac à sable passe par un proxy).

| Demande | avant : sortie | avant : diapos / mises en page distinctes | après : sortie | après : diapos / distinctes | images après (demandées / trouvées) | réparations après | s (avant → après) |
|---|---|---|---|---|---|---|---|
| 1 mobilité douce, conseil municipal | ✘ chat (veto « conseil ») | — | ✔ canevas | 10 / 6 | 1 / 1 | 1 | 12,4 → 20,2 |
| 2 pitch deck livraison à vélo | ✔ canevas | 7 / 3 | ✔ canevas | 11 / 8 | 1 / 0 | 5 | 12,2 → 19,5 |
| 3 cybersécurité, nouveaux arrivants | ✔ canevas | 7 / 4 | ✔ canevas | 7 / 5 | 2 / 0 | 2 | 13,6 → 10,6 |
| 4 bilan du club (chiffres donnés) | fichier de l'équipe Agent, 2 diapos | 2 / 2 | idem (l'Agent garde ce cas) | 2 / 2 | 0 / 0 | 0 | 8,5 → 9,2 |
| 5 télétravail vs bureau | ✘ fichier .pptx seul (veto « compare ») | — | ✔ canevas | 12 / 5 | 1 / 0 | 4 | 16,4 → 16,6 |
| 6 train de nuit en Europe | ✘ chat (le modèle refuse) | — | ✔ canevas | 10 / 7 | 2 / 1 (écartée ensuite par la règle des deux mots) | 3 | 5,9 → 22,2 |
| **Total** | **2 decks / 6 au canevas** | moyenne 3,5 mises en page | **5 / 6 au canevas** | moyenne **6,2** mises en page (4 à 8) | **7 demandées, 2 trouvées** | — | — |

Lecture :
- Variété : 3,5 → 6,2 mises en page distinctes par deck (base : surtout « liste » et tuiles de chiffres). Les
  diapositives alternent souvent points / bloc depuis `split` (la liste n'est plus perdue).
- Réparations : surtout des blocs `:::` non fermés (lus comme voulu) et une tête sans `---` d'ouverture (réparée).
- Images : le modèle demande une image de couverture presque toujours, rarement sur les diapositives malgré la
  consigne. Trouvées : 2 sur 7, car l'API anonyme d'Openverse et celle de Commons renvoyaient **429 (limite de
  débit)** depuis le bac à sable pendant la mesure : chiffre plancher, à refaire depuis le déploiement. Une image
  trouvée hors sujet (« Calendrier sept 2024 » pour « équipe en réunion », Commons) a conduit à vérifier aussi
  Commons ; une autre (« Praha Hilton » pour « night train europe luxury ») à exiger deux mots d'une requête longue.
- La demande 4 (« bilan 2025 … 320 adhérents … ») part à l'équipe du Mode Agent (signaux « chiffres » + « 2025 ») et
  sort en fichier de 2 diapositives : non modifié ici (le Mode Agent reste en Auto ; un essai « deck d'abord au
  canevas » cassait les decks de recherche sourcés de l'Agent, testés : retiré).
- Le modèle écrit parfois un chiffre qui n'est pas dans la demande (« 30 % » dans le deck 1) : la consigne le
  défend, aucun contrôle automatique ici.
- Déclenchement : 2094/2094 avant et après (`trigger_bench.py`) ; les deux faux veto corrigés ont leurs tests.

Captures regardées : chaque mise en page en 1280 et 360 px, clair et sombre, et les quatre thèmes
(`tests/e2e/canvas-decks.spec.js`). Le .pptx de la galerie a été rendu par LibreOffice et regardé.

Reste à vérifier : les images en production (limites Openverse / Commons ; une clé Openverse enregistrée lèverait la
limite), l'ouverture du .pptx dans PowerPoint (seul LibreOffice a été regardé), l'effet de la consigne « image sur 2-3
diapositives » (peu suivie), le rendu des thèmes dans Keynote / Google Slides.
### Images et graphiques dans les présentations (28/11/2026, demande du produit)

Plainte : « les images marchent mal dans les prez ; il faut pouvoir intégrer des graphes aussi ». Mesuré, corrigé,
remesuré. Code : `birds/canvas/images.py` (recherche), `birds/canvas/figures.py` (provenance des chiffres),
`birds/harness/office_media.py` (`Fetcher`). Tests : `tests/test_canvas_media.py` (18). Mesures :
`scripts/deck_media_eval.py` (8 demandes fixes, de bout en bout), `scripts/image_ab.py` (20 requêtes d'image fixes,
ancienne et nouvelle recherche en alternance, donc sous les mêmes limites de débit), fichiers
`docs/measures/deck-media-2026-11-28-*.json` et `docs/measures/deck-images-ab-2026-11-28.json`.

**Pourquoi les images échouaient** (constaté, pas supposé) :
- **Production : 0 image sur 10 demandées** (8 decks, `--url https://www.askbird.io`). Le point d'accès
  `/api/canvas/image` de production trouve « brittany coast » mais pas « honey bee » : la chaîne fonctionne, ce sont
  les **limites de débit (HTTP 429)** d'Openverse (API anonyme) et de l'API Commons (`imageinfo` + vignettes) qui
  refusent par fenêtres courtes, depuis des adresses partagées (Vercel comme le bac à sable). Un 429 était lu comme
  « rien trouvé », sans seconde tentative.
- **Pertinence** : la règle des mots acceptait les mots-clés Flickr (« Venice, canalside view » étiquetée
  « train ») et le nom de l'auteur (« … - Flickr - Avel-Breizh » pour « breizh »). Regardées une à une, 3 images sur 8
  étaient hors sujet (une femme photographe pour « Bretagne tourism », Venise pour « night train »).
- **Requêtes** : le modèle écrit « happy cyclist delivering food » (zéro résultat tel quel sur Commons) ou demande
  la photo d'un graphique (« chart showing quarterly growth » donnait le tracé radio d'un pulsar).
- **Temps** : 8 recherches l'une après l'autre (jusqu'à 10 téléchargements chacune) dans les 20 s du tour.

**Corrections** :
- **Le modèle regarde chaque candidate** (`images.vision_judge`, il lit les images) : « Does this photo show « … »,
  well enough to illustrate a slide about it? » — oui / non, vignette 448 px, 3 jetons, 0,2 à 0,4 s ; 6 regards au
  plus par recherche, puis aucune image plutôt qu'une fausse. Sur 20 images étiquetées à la main, d'accord 15 fois
  (une formulation plus permissive testée : 12/20, et elle acceptait une oratrice pour « night train » : écartée).
- Règle des mots : titre nettoyé (auteur Flickr, n° geograph / panoramio, nom de fichier d'appareil), un mot du
  titre exigé, mots-clés comptés pour une requête d'un ou deux mots seulement, deux mots du titre au-delà.
- Variantes de requête (`variants`) : telle quelle, sans les mots qui ne se photographient pas (« happy »,
  « modern »…), puis ses deux premiers mots ; aucune recherche pour un graphique ou un tableau (il se dessine).
- 429 : une seconde demande après 1,2 s (`Fetcher.json`) ; User-Agent conforme à la politique Wikimedia (contact
  `BIRD_CONTACT`) pour Commons ; le refus est noté (`images.COOL`) et « Chercher une image » répond « Les banques
  d'images libres sont très demandées : réessayez dans une minute » au lieu de « aucune image ». Une mise à l'écart
  de la source pendant 20 à 120 s a été essayée puis retirée : mesurée, elle perdait des images que l'appel suivant
  aurait eues.
- Recherches **en parallèle** (3 à la fois) : une requête partagée par la couverture et une diapositive ne cherche
  qu'une fois.
- Format du deck : l'exemple montre une diapositive illustrée (`::: image`) ; s'il manque des chiffres, « écris
  quand même la présentation, avec « à compléter » » (avant : « Fais une présentation sur notre boulangerie » →
  refus « je n'ai pas accès à vos chiffres », vu en direct ; après : 7 diapositives).

**Graphiques** (« graphique + message clé », natif et éditable dans le .pptx) :
- **Aucun chiffre inventé** (`figures.check`) : un graphique n'est gardé que si chacune de ses valeurs est dans la
  demande, les messages précédents, les résultats d'outils du tour (statistiques, données ouvertes, moteur de
  données, page lue) ou le deck lui-même (« fais un graphique de ce tableau ») ; une différence de deux chiffres
  donnés compte (calcul, pas invention). Sinon il devient l'encadré « Graphique à compléter : donnez vos chiffres
  (2023, 2024, 2025) et Bird le trace » (`need: figures`), le chat le dit, et la puce « Donner les chiffres »
  **écrit le début du message** dans la zone de saisie (puce `fill`) au lieu d'envoyer « ajoute des chiffres ».
  Mesuré avant : le pitch deck de la livraison à vélo traçait « 2023 : 12 %, 2024 : 15 %, 2025 : 18 % », chiffres
  que personne n'avait donnés.
- Les chiffres des **tableaux et tuiles** sans source deviennent « à compléter » (`figures.cells`) : vu en direct,
  « ajoute une diapositive avec un graphique de nos ventes » donnait un tableau de 20 montants inventés ; il garde
  sa forme, pas les montants.
- « Voici les chiffres du graphique : pain 45 %, viennoiseries 30 %, pâtisseries 25 % » : tracé **sans appel au
  modèle** (`figures.fill_ops`, les chiffres tels que tapés) à la place de l'encadré, ou du tableau dont les lignes
  sont nommées ; une part en % qui fait 100 devient un camembert. Sans le mot « graphique », les cases « à
  compléter » du tableau reçoivent les chiffres. Le modèle ne recopie plus le plan (« [b1] Introduction… ») dans
  une diapositive ajoutée (retiré, `patch._drop_outline_copies`). La puce « Une diapo de chiffres clés » (qui
  appelait des chiffres inventés) est remplacée par « Un graphique de vos chiffres » (`fill`).

**Avant / après** (Bird S 4B en direct ; Mode Agent désactivé comme décidé aujourd'hui ; images regardées une à une) :

| Mesure | avant | après |
|---|---|---|
| Production, 8 decks : images trouvées / demandées | **0 / 10** | (pas encore déployé ici) |
| Local, 8 decks : images trouvées / demandées | 8 / 12 | 5 / 8 |
| Local, 8 decks : images hors sujet affichées (à l'œil) | 3 sur 8 | 2 sur 5 (rue de New York pour « cyclists », pulsar pour un graphique, corrigé depuis) |
| 20 requêtes fixes, alternées (`image_ab`) : trouvées | 20 | 14 |
| 20 requêtes fixes : **justes à l'œil** / **fausses affichées** | 13 / **7** | 12 / **2** |
| 20 requêtes fixes : secondes par requête (moyenne) | 0,7 | 2,6 (en parallèle dans un deck) |
| Licence + crédit présents, image qui s'ouvre, image dans le .pptx | 8 / 8 / 8 sur 8 | 5 / 5 / 5 sur 5 |
| Graphiques des decks aux chiffres donnés (6 et 7) | 2 sur 2 (7 valeurs sur 7 sourcées) ; production : 1 sur 2 | 2 sur 2 (8 sur 8, l'objectif 2026 compris), 2 graphiques natifs dans le .pptx |
| Graphiques aux chiffres inventés affichés (8 decks) | local 1 (deck 2 : 12 / 15 / 18 %) ; production 1 (deck 2 : 45 / 20) | 0 (encadré « à compléter » si le modèle en écrit un) |
| « Fais une présentation sur notre boulangerie » | refus, pas de deck | 7 diapositives |

Lecture honnête : la recherche affiche nettement moins d'images fausses (7 → 2 sur 20) pour une image juste de moins
(13 → 12) ; le nombre d'images trouvées dépend surtout des limites de débit du moment (le bac à sable est limité
par Wikimedia pendant toute la mesure, Openverse par intermittence). En production, le chiffre de départ est 0 sur
10 : à remesurer dès le déploiement (`scripts/deck_media_eval.py --url https://www.askbird.io`). Une clé
Openverse (`client_credentials`) relèverait la limite : non branchée (aucune clé ici).

## 10. Documents type Word (branche `canvas-docs`)

Un document se lit et s'édite comme une page Word, au niveau des diapositives :

- **Un livrable, une carte.** « Rédige un document Word : … », « une lettre en Word », « le compte rendu en docx »
  ouvrent le canevas (`intents.ask` : un format Word nommé n'envoie plus vers l'outil entraîné, sauf avec un autre
  format, une question, un mail, une traduction, un résumé). Si le modèle appelle quand même `make_document` (tour
  ordinaire), le document est adopté, le canevas s'ouvre aussitôt (`ref.open`), sa carte remplace la carte fichier
  (`ref.files`) et la ligne « Fichier : x.docx » est retirée du texte (`canvas_web.strip_file_lines`). Une
  présentation ou un tableur adoptés gardent leur carte fichier. La carte du chat montre la première page, le modèle,
  « Version N », et télécharge .docx / PDF sur place ; la carte la plus récente suit les éditions faites depuis.
- **Modèles** (`birds/canvas/templates.py`) : note de cadrage, compte rendu, rapport, proposition commerciale,
  procédure, lettre. **Le modèle choisit** (`template:` dans l'en-tête du format, lu avec indulgence : accents,
  alias, anglais) ; un indice tiré des mots de la personne ne sert que s'il n'a rien écrit (`template_by` = `model`
  | `hint` | `default`). Le code vérifie la structure (sections attendues trouvées, manquantes, taux sur les
  obligatoires) et n'ajoute **jamais** de contenu : une section manquante devient une puce de suite (« Ajouter
  « Périmètre » »), placée à son rang du modèle quand on l'ajoute (`patch._template_place`). Un auteur ou un
  destinataire n'est gardé que si la demande le nomme ; la date est fixée une fois (aperçu et fichier identiques).
- **Page** (`canvas-doc.js`) : pages A4 (210 × 297, unités de conteneur, mise en page refaite à chaque changement et
  au redimensionnement ; une feuille continue sous 520 px), couverture (nom du modèle, titre, sous-titre, date,
  auteur), sommaire avec numéros de page, titres numérotés « 1. » / « 1.1 » (H1-H3), encadrés « À retenir » /
  « Attention » / « Info », tableaux à en-tête, figures numérotées « Figure n – légende · Source : crédit · licence »
  (images par le même chemin serveur Commons, ou graphiques du moteur), notes `[^1]` en exposant puis listées à la fin,
  en-tête courant et « n / N ». Lettre : expéditeur, date, destinataire, « Objet : », corps sans titres.
- **Édition** : texte sur place par bloc ; par section : monter, descendre, dupliquer, supprimer, **Insérer** (image,
  tableau, trois encadrés, sous-titre), **✦ Retravailler** (plus concis / clair / formel / développer, ou une
  consigne) : le modèle écrit **deux variantes** (`turn.VARIANTS`, `parse_variants`), montrées côte à côte à la place
  de la section (`canvas` phase `variants`) ; « Choisir » crée la version suivante, « Garder l'actuelle » ne change
  rien ; une seule variante lisible est appliquée comme un « Demander à Bird ». Historique : chaque version porte son
  libellé et son heure ; une version ancienne affichée propose « Restaurer » (nouvelle version, rien n'est perdu).
- **Export fidèle** (`birds/canvas/docx_out.py`) : le .docx suit le même plan que la page (`outline`) — couverture,
  sommaire Word (champ TOC), titres numérotés aux mêmes niveaux, encadrés, tableaux, figures à légende numérotée
  (champ SEQ) avec crédit et licence, notes, numéros de page. Vérifié : `tests/test_canvas_docs.py` (python-docx,
  rendu LibreOffice), et l'e2e télécharge le .docx depuis la carte, `scripts/check_docx.py` compare ses titres à ceux
  de l'aperçu (identiques) et le rend en PNG.
- **Continuité** : chaque tour qui fait évoluer le document dit « Version N du document », la carte montre la nouvelle
  version, et 2-3 puces viennent de la structure (`templates.next_steps` : section manquante, tableau d'actions /
  de risques / de tarifs, image, plus concis ; lettre : plus formelle, plus courte).

### Mesures

| | avant (base 8d439bd) | après |
| --- | --- | --- |
| pytest | 2 432 réussis, 1 ignoré | 2 467 réussis, 1 ignoré (+35 documents) |
| node --test tests/js | 93 | 96 (+3 plan de page) |
| banc de déclenchement | 2 094/2 094 | 2 094/2 094 |
| e2e `canvas_docs.spec.js` (démo, 1280 et 360 px, clair et sombre) | — | 4 parcours (36 vérifications au bureau, 32 au téléphone), 0 erreur de page, 0 requête tierce ; `canvas.spec.js` inchangé : réussi |
| poids statique de l'app | 1 380 878 o (398 Ko gzip) | 1 427 833 o (+47 Ko brut, +12 Ko gzip) |
| .docx téléchargé vs aperçu (`check_docx.py`) | — | titres identiques (8/8), tableau, figure, notes, n° de page |

**En réel, avant** (production, base, 28/11/2026, `scripts/canvas_docs_live.js`, 6 demandes fixes, une conversation
chacune ; complétude = sections obligatoires du modèle attendu présentes, calculée après coup par `templates.check`) :

| Demande | Chemin | Cartes | Canevas ouvert | « Fichier : » | Sections | Complétude | Temps |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Note de cadrage (Word) | `make_document` adopté | 2 (canevas + fichier) | non | oui | 4 | 0,8 (Contexte manque) | 14 s |
| Compte rendu | canevas | 1 | oui | non | 4 | 1,0 | 7 s |
| Rapport | canevas | 1 | oui | non | 5 | 0,33 | 14 s |
| Proposition commerciale | canevas | 1 | oui | non | 5 | 0,75 | 18 s |
| Procédure | `make_document` **échoué** : contenu recopié dans le chat | 0 | non | non | 0 | 0 | 34 s |
| Lettre (Word) | `make_document` adopté | 2 | non | non | 5 | 1,0 | 12 s |

Base : 3/6 en une carte, 3/6 canevas ouvert, modèle choisi 0/6 (aucun), réparations non comptées.

**En réel, après : non mesuré.** Le serveur local de cette branche n'a pas d'accès à l'endpoint du modèle dans cette
session (pas de clé dans l'environnement) ; la mesure se relance telle quelle sur un serveur `--from-env` :
`node scripts/canvas_docs_live.js http://127.0.0.1:<port>/ out/docs-after` (≤ 6 générations + 3 pour ✦). À
relever : modèle choisi par le modèle (`template_by`), complétude, réparations (`ref.repairs`), temps ; puis ✦ sur une
section (deux variantes lues ou non). Hors ligne, le chemin entraîné réel de la note de cadrage (4 sections
`make_document`) donne désormais une seule carte, le canevas ouvert, sans ligne « Fichier » (test
`test_an_adopted_word_document_opens_in_the_canvas_with_one_card`).

## 11. Présentations et documents progressifs (`birds/canvas/progressive.py`)

Une nouvelle présentation ou un nouveau document (pas un fichier joint ; `BIRD_CANVAS_PROGRESSIVE=0` revient à la
génération unique) se fait en quatre temps, avant l'équipe du Mode Agent (Mode Agent « activé » garde l'équipe) :

1. **Plan** — une génération en sortie structurée, validée champ par champ (`parse_outline`) : public, message, 6 à
   12 diapositives (4 à 8 sections), et pour chacune son visuel : `image` (une requête concrète en anglais),
   `chart` (seulement une vraie série : `get_statistics`, ou les chiffres de l'utilisateur), `diagram` (dessiné en
   étapes), `kpi`, `table`, `timeline`, `compare`, `cards`, `quote` ou `none`. Garde-fous (veto, jamais des choix) :
   une photo « de statistiques » devient un graphique ou des chiffres clés ; une requête sans chose à montrer
   (« uniquement une photo », écho des consignes) ou déjà prise par une autre diapositive ne crée pas d'emplacement
   photo ; une série que ni la demande ni la diapositive ne nomme (la population dans une présentation sur la
   mobilité douce) est remplacée par des faits du web ; une série n'est tracée qu'une fois.
2. **Collecte en parallèle** (5 fils, 38 s au plus) — images libres de droits (Openverse, Commons, Pexels si une clé
   est configurée ; licence vérifiée, cache, jamais deux fois le même fichier), séries officielles, recherche web
   et lecture d'une page par diapositive qui demande des faits (un résultat qui ne partage aucun mot avec la
   diapositive n'est pas lu). Filet de secours : un plan qui ne demande aucun fait reçoit des faits du web pour ses
   premières sections (Faucon, Chouette, Albatros ; Colibri et Hirondelle : plan, images et rédaction seulement).
3. **Rédaction** — une génération par diapositive ou section, avec SES faits et son visuel : 4 à 6 points précis
   (un fait, un nom, une date, un chiffre des faits) par diapositive, 2 à 4 paragraphes par section. Chaque
   diapositive apparaît dans le canevas dès qu'elle est écrite ; les lignes de progression disent « Plan :
   7 diapositives », « 1 graphique à partir de Eurostat », « 3 images trouvées », « Rédaction : 4/7 ».
3 bis. **Relecture** (modèle, 06/12/2026) — une diapositive ou section coupée ou vide est réécrite une fois ; puis un
   appel court en sortie structurée désigne au plus 3 diapositives faibles (creuses, hors sujet, redites) avec leur
   défaut, chacune est réécrite avec ce défaut en consigne ; une réécriture plus pauvre que l'original est refusée.
   Rien quand il reste moins de 45 s. Détail et mesure : docs/HARNESS.md § 26.
4. **Vérification** (code) — tout chiffre absent de la demande, des faits lus et des séries est retiré ; la notation
   du modèle (« [Graphique des données officielles : …] », « <étape> ») et un point qui ne fait qu'annoncer le
   graphique sont retirés ; une liste qui répète la frise de la même diapositive part ; sources numérotées dans
   l'ordre de lecture (diapositive « Sources » avec leurs adresses, notes de bas de page dans un document).

Une image introuvable devient un **emplacement conçu** (`missing`) : « Image à ajouter », les mots de la recherche
nettoyés, « Chercher une image » et « Importer une image » ; il n'est pas recherché une seconde fois dans le tour, et
la puce « Compléter les N images manquantes » relance la recherche (modification directe, `patch.direct_ops`). La
génération unique applique la même règle aux photos (`turn.photo_queries`). Exports : photos et graphiques natifs
dans le .pptx (la photo de couverture est désormais envoyée par le navigateur), figures dans le .docx (test
`test_exports_carry_the_pictures_and_a_native_chart` ; un .pptx de production relu : photo et crédit présents).

### Mesure en direct, 28/11/2026 (production, Faucon, 6 demandes fixes, 27 générations au total)

`scripts/progressive_eval.py` (par défaut les demandes 1, 2, 3 : présentations — chômage pour des lycéens, mobilité
douce pour un conseil municipal, pitch de livraison de repas à vélo ; 6, 7, 8 : documents — population des grandes
villes, note sur le vélo en ville, cadrage d'un jardin partagé). Tout est compté sur les événements, rien n'est
jugé à la main : visuels = diapositives ou sections avec une image affichée, un graphique, des chiffres clés, un
tableau, une frise… ; « précis » = part des phrases et des points portant un chiffre ou un nom propre ; fuites =
notation du modèle visible ou requête d'image « statistique ». Fichiers : `docs/measures/progressive-2026-11-28-*.json`.

| Version | Canevas | Visuels | Images trouvées | Emplacements | Graphiques réels | Citations avec adresse | Précis | Mots / bloc | Fuites | 1re diapo | Total |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Avant (une génération) | 5/6 | 13/39 | 1/6 | 3 | 0/1 | 0/0 | 0,22 | 49 | 0 | 17,7 s | 40,4 s |
| Après 4e9342f | 6/6 | 19/44 | 5/7 | 1 | 4/4 | 1/3 | 0,36 | 80 | 2 | 15,0 s | 23,1 s |
| Après 00b3309 | 6/6 | 17/43 | 1/11 | 8 | 5/5 | 10/10 | 0,39 | 80 | 0 | 18,9 s | 30,3 s |
| Après 486b330 | 6/6 | 23/45 | 3/8 | 4 | 5/5 | 16/16 | 0,32 | 88 | 0 | 22,6 s | 32,6 s |
| **Après 5fb370f** | **6/6** | 18/41 | 3/8 | 4 | **3/3** | **16/16** | **0,38** | **83** | **0** | **16,8 s** | **26,4 s** |

Lecture :
- **Avant**, la présentation sur le chômage n'était pas faite (réponse dans le chat), aucun graphique ne venait de
  données réelles, aucune citation n'avait d'adresse, 1 image sur 6 demandées.
- **Images** : leur nombre varie d'un passage à l'autre avec les mêmes demandes (5/7, 1/11, 3/8, 3/8) et des
  requêtes correctes (« Paris skyline », « cyclist delivering food to office » non trouvées) : les banques libres
  limitent les adresses partagées de l'hébergeur (429). Les 5 images de 4e9342f comptaient trois fois la même photo
  d'un studio pour « uniquement » (corrigé dans 00b3309 : écho, doublon). Sur 5fb370f, lues une à une : « City
  Mobility Center », un jardin partagé aux Clayes-sous-Bois (pertinentes), « Bois de Boulogne with People Walking »
  de Van Gogh pour « people walking on a city street » (littérale).
- **Graphiques** : tous tracés depuis Eurostat, la Banque mondiale ou l'Insee ; 486b330 traçait chômage, croissance
  et créations d'entreprises dans la présentation chômage (pertinents).
- **Contenu** : deux fois plus de texte utile par bloc, toutes les citations ont leur source ; les chiffres non
  sourcés sont retirés (15 sur le pitch, où le modèle invente un marché). La note sur le vélo (demande 7) reste
  générale (0,13 de phrases précises) malgré 4 sources lues : le modèle reformule plus qu'il ne cite.
- **Temps** : 26 s en moyenne au lieu de 40 s (les diapositives s'écrivent en parallèle), première diapositive
  visible en 17 s.

Pas vérifié ici : la recherche d'images depuis cet environnement (le garde d'egress se connecte sans le proxy du
bac à sable : `ConnectError`) ; la capture d'un emplacement d'image en production (aucun dans la présentation
capturée) a été faite sur le serveur de démonstration en simulant l'échec (bureau clair, téléphone sombre).
Configuration : `BIRD_PEXELS_API_KEY` (clé gratuite, pexels.com/api) donne une source d'images à quota par clé,
non limitée par l'adresse partagée ; c'est le levier principal pour que les emplacements se remplissent.

### Recherche avant le plan (02/12/2026)

Une présentation ou un document sur un sujet réel (une personne, une entreprise, un événement, un lieu, une œuvre,
un thème daté) reçoit d'abord sa **fiche** (`birds/harness/grounding.py`, `docs/HARNESS.md` § 22) : à tous les
niveaux, Colibri et Hirondelle compris, une recherche `lookup_entity` (Wikipédia CC BY-SA 4.0, Wikidata CC0), sinon une
recherche web ; 6 lignes numérotées au plus, données au plan et à chaque rédaction, sources numérotées comme les
autres (licence dans la diapositive Sources et les notes). Les faits du plan qu'aucune source ne porte deviennent une
intention et ne valident plus aucun chiffre ; la vérification retire aussi les années et les citations non sourcées
(une citation d'« auteur inconnu » toujours). Sans source : encadré « Rédigé sans recherche … — noms et dates à
vérifier » en tête du fichier, et le chat le dit. La recherche est une étape de la liste montrée dans le chat.
Mesures : `docs/measures/research-before-writing-2026-12-02.md`.

## 12. Images libres de droits : les causes mesurées, corrigées à la racine (28/11/2026)

Retour répété : « il manque encore souvent des images dans les prez ». Mesure d'abord, sur un jeu **fixe** de
38 requêtes (`scripts/image_eval.py` : FR et EN, animaux, lieux, métiers, objets, sujets abstraits, et une
« statistique » qui ne doit donner aucune photo), passées au chemin de production (`images.search_web` ici,
`POST /api/canvas/image` en production, une requête toutes les 5 s, ou par paquets de 8 comme une présentation).
Chaque recherche journalise ce que chaque source a répondu (`images.tracing`, renvoyé par l'endpoint et, pour les
présentations progressives, dans l'évènement `canvas_image_trace`) : plus de supposition.

**Causes trouvées dans la trace de production** (avant correction) :

1. **Wikimedia Commons refusait tout.** Son API donne désormais les vignettes sur `thumb.wikimedia.org/…?utm_source=…`
   au lieu de `upload.wikimedia.org` : lu comme « pas un fichier Commons », chaque résultat était rejeté
   (« Paris skyline » : 10 résultats, 10 rejetés `licence`). Corrigé : `office_media.wikimedia_upload` (hôte et
   paramètres de suivi normalisés), aussi pour les images des fichiers .pptx/.docx de recherche.
2. **Les originaux Openverse (Flickr surtout) ne se téléchargent pas depuis l'hébergeur** (`ConnectError` sur
   `live.staticflickr.com` pour 7 à 10 résultats sur 10) alors que l'API répond. Corrigé : la copie d'Openverse
   (`/thumb/?full_size=true`, même image, même licence) est essayée ensuite. La trace nomme chaque copie refusée
   et son hôte. Son 406 venait de Bird, pas de l'hébergeur : voir « Relecture » plus bas.
3. **Un échec passager était mémorisé une heure** (cache des recherches) : une minute de refus réseau devenait
   une heure sans image. Corrigé : seul un « rien » dû aux résultats eux-mêmes (licence, sujet, taille) est gardé ;
   un refus réseau, un 429, l'échéance ou la limite des regards du modèle ne le sont plus.
4. **Requêtes françaises sur une banque anglophone** (« chaton heureux » : 1 résultat Openverse, 0 Commons).
   Échelle de requêtes : telle qu'écrite → sans les mots qui ne se photographient pas (aussi en français :
   « heureux », « moderne ») → plus courte → les mots anglais que le modèle a donnés (`also=` ; le plan progressif
   et la génération unique écrivent déjà leurs requêtes d'image en anglais : le modèle décide) → pour le français, le
   nom principal seul (filet déterministe). Commons, multilingue, répond aux mots français.
5. Autres : le `Retry-After` de l'API est respecté (Wikimedia demande 4 s, la seconde tentative à 1,2 s était
   toujours refusée ; plafond 4 s), la source qui vient de répondre 429 est interrogée en second, et l'endpoint
   envoie le contact de l'exploitant dans le User-Agent Wikimedia (sa politique).

**Chat.** « montre-moi une photo du Mont-Saint-Michel » donnait 0 image (SearXNG → Brave ne porte plus de
vignettes, HARNESS § 19). Quand des images sont demandées et que le web n'en donne pas, Bird cherche dans les banques
libres (`backends.free_pictures`, 2 images, 6 s au plus) : titre, **auteur — licence — banque**, lien source, servies
par le proxy signé `/api/img` (le navigateur ne contacte aucun tiers). Section « Images libres de droits » avec sa
note (FR/EN). Vérifié en production : 2 photos Commons CC BY-SA 4.0 (avant : 0).

### Mesure avant / après (même jeu de 38 requêtes, `docs/measures/image-eval-2026-11-28-*.json`)

| Où | Trouvées (37 demandes photo) | Licence libre vérifiée | Mot du sujet dans le titre | Banques | Médiane / p90 | Statistique sans photo |
| --- | --- | --- | --- | --- | --- | --- |
| Production, avant (e023e14), 1 / 5 s | 32/37 | 32/32 | 32/32 | Openverse 27, Commons 5 | 0,70 s / 1,44 s | oui |
| Production, avant, paquets de 8 | 32/37 | 32/32 | 32/32 | Openverse 27, Commons 5 | 0,68 s / 0,97 s | oui |
| **Production, après (a921d1f), 1 / 5 s** | **37/37** | 37/37 | 37/37 | Openverse 26, **Commons 11** | 0,75 s / 1,54 s | oui |
| **Production, après, paquets de 8** | **37/37** | 37/37 | 37/37 | — | 0,75 s | oui |
| Ici (bac à sable), avant | 33/37 | 33/33 | 32/33 | Openverse 33 | 2,15 s / 6,23 s | oui |
| Ici, après | 36/37 | 36/36 | 35/36 | Openverse 36 | 0,78 s / 5,55 s | oui |

Manquées avant, en production : « chaton heureux », « dauphin », « Paris skyline », « Mont-Saint-Michel »,
« électricien au travail » ; toutes trouvées après. Ici, « électricien au travail » reste manquée (Commons limite ce
bac à sable en 429 : l'échéance de 12 s passe avant le nom seul). Le critère « mot du sujet dans le titre » est
large : à l'œil, 3 à 4 réponses sont des homonymes ou hors sujet dans les deux versions (« Albatros » → un avion,
« cyclist delivering food » → une arme saisie, « Lyon vieille ville » → un plan ancien). Dans les présentations, le
modèle regarde chaque candidate (`vision_judge`) et écarte ces cas ; la recherche manuelle « Chercher une image »
n'a pas ce regard.

Présentations progressives en direct : **non mesurées après correction** — le serveur du modèle était en erreur
(`endpoint_down`) au moment de la mesure. `scripts/progressive_eval.py` enregistre maintenant la trace des images
(`image_trace`) ; à relancer dès que le modèle répond.

Captures regardées : `tests/e2e/canvas_images.spec.js` (galerie de démonstration dont chaque image est remplacée par
la vraie réponse serveur de `scripts/image_fixture.py` : 5 photos Openverse/Commons, crédit auteur — licence —
banque et lien source sur chaque diapositive, images en `blob:`, aucune requête tierce, le .pptx porte 7 images et
les 5 crédits), 1280 px et 360 px, clair et sombre. Le crédit en haut des photos plein cadre a désormais une pastille
sombre : il restait illisible sur une photo claire (forêt ensoleillée). Les emplacements « Image à ajouter »
(Chercher / Importer) sont inchangés.

### Relecture adverse : la copie Openverse refusée en 406 (28/11/2026)

Le 406 attribué à l'hébergeur venait de l'en-tête `Accept` de Bird : `image/webp,image/png,image/jpeg,image/gif`
sans `*/*`. Openverse répond 406 Not Acceptable à cet en-tête tant que sa copie n'est pas dans son cache (reproduit
ici avec le `Fetcher` de production : 15 copies froides sur 15 refusées ; avec `*/*;q=0.1` en dernier, 10 sur 10
servies ; une copie déjà servie l'est ensuite à tous). En production, la trace « après » montrait 119 candidates
Openverse perdues ainsi (`ConnectError@live.staticflickr.com+406@api.openverse.org`). Corrigé dans
`guard.fetch_image` (`IMAGE_ACCEPT`) ; le type de contenu reste vérifié (seuls PNG, JPEG, WebP, GIF passent).

Mesure dans les conditions de l'hébergeur (originaux Flickr refusés, simulés ici :
`scripts/image_eval.py --local --refuse-host staticflickr.com`), même jeu de 38 requêtes,
`docs/measures/image-eval-2026-11-28-noflickr-{before,after}-accept.json` :

| Ici, originaux Flickr refusés | Trouvées | Licence libre | Mot du sujet | Banques | Médiane / p90 | Copies Openverse en 406 |
| --- | --- | --- | --- | --- | --- | --- |
| Avant (`Accept` sans `*/*`) | 33/37 | 33/33 | 33/33 | Openverse 24, Commons 9 | 2,63 s / 9,05 s | 140 |
| **Après** | **37/37** | 37/37 | 36/37 | Openverse 37 | **0,71 s / 3,73 s** | 0 |

En production après déploiement (5b6236a, 1 / 5 s, `image-eval-2026-11-28-after-accept-prod.json`) : 37/37
trouvées, licence libre 37/37, **Openverse 36** et Commons 1 (avant : 26 et 11), **0 copie refusée en 406** (avant :
119), médiane / p90 **0,55 s / 1,10 s** (avant : 0,75 s / 1,54 s). Réserve : une partie des copies venait d'être
servie par les mesures ci-dessus, donc déjà dans le cache d'Openverse ; trois requêtes jamais posées (« loutre de
mer », « phare breton », « moulin à vent hollandais ») trouvent aussi leur photo Openverse au premier résultat.

Manquées avant : « dauphin », « électricien au travail », « chef cuisinier en cuisine », « croissant ». Après, la
seule réponse sans mot du sujet est « innovation » (un sujet abstrait). Commons reste la deuxième banque, et le
filet quand Openverse ne répond pas.

« Trouvée » n'est pas « juste » : les 37 titres relus à l'œil, 3 réponses sont hors sujet net — « albatros » et
« Albatros en vol sur l'océan » donnent des avions (Aero L-39, Aviasud), « dauphin » une Renault Dauphine (en
production, avant cette relecture : un fromage, « WikiCheese - Dauphin ») — et 2 discutables (« renard roux » : un
crâne ; « électricien au travail » : une manifestation). Le critère « un mot du sujet dans le titre » (préfixe de
5 lettres) les laisse passer. Dans les présentations, le regard du modèle (`vision_judge`) les écarte ; la recherche
manuelle « Chercher une image » et les images libres du chat (`free_pictures`) n'ont pas ce regard : c'est le
prochain chantier, pas une liste de mots à exclure.

Chat : le crédit des images libres (auteur — licence — banque) tenait sur une ligne coupée par des points de
suspension : sur la vignette de 128 px d'un téléphone, la licence disparaissait ; et le lien, nommé par son
`aria-label`, ne la lisait pas. Le crédit est maintenant entier et lu. La note ne nomme plus de banque (une photo
Pexels n'est pas sous licence libre ; chaque vignette nomme la sienne). `tests/e2e/chat_free_pictures.spec.js`
(réponse enregistrée de `free_pictures('Mont-Saint-Michel')`) : 16 problèmes avant, 0 après sur 60 contrôles, 360 et
1280 px, clair et sombre, aucune requête tierce ; captures regardées.

### Actions du propriétaire

1. **Relancer le serveur du modèle** (console Hugging Face, Inference Endpoints) : il répond `endpoint_down`, ce
   qui bloque toute génération (et la mesure en direct des présentations).
2. **Clé Pexels** (`BIRD_PEXELS_API_KEY`, gratuite sur pexels.com/api) : une troisième banque à quota par clé, non
   partagée avec les autres clients de l'hébergeur. Déjà prise en charge, interrogée après Openverse et Commons.
3. **Identifiants Openverse** (enregistrement d'une application, api.openverse.org/v1/auth_tokens/register) :
   relèvent la limite anonyme par adresse. Non branchés dans ce lot (aucun 429 Openverse vu dans les traces de
   production) ; à faire si la trace en montre.
4. **SearXNG** : rien à redéployer pour ce lot. Les moteurs `openverse` et `wikicommons.images` sont déjà actifs
   dans `deploy/searxng/settings.yml` ; ils ne donnent pas la licence, donc Bird ne s'en sert pas pour des images à
   publier. Piste si les originaux Flickr restent refusés à l'hébergeur : le proxy d'images de SearXNG (route
   `/image`, signée par `SEARXNG_SECRET`) depuis l'adresse de l'instance.
## 13. Le code : le kit de Bird, modèles de pages, patrons et sources (28/11/2026)

Code : `birds/canvas/codekit/` (`kit.css`, `templates/<famille>/`, `patterns.py`, `sources.py`, le choix et le
contexte dans `__init__.py`), `birds/canvas/turn.py` (message du tour, `kit.css` ajouté), `birds/web/canvas_web.py`
(`pick_kit`, outils du tour, cadre d'aperçu). Mesure : `scripts/code_eval.py --live https://www.askbird.io`
(15 demandes fixes) et `scripts/code_check.cjs` (le vrai cadre `/canvas/frame`). Tests : `tests/test_codekit.py`,
`tests/e2e/canvas_codekit.spec.js`.

**Ce qui aide un petit modèle à écrire une belle page :**

- **`kit.css`, le système de design de Bird**, ajouté par le harnais à toute page créée et relié en premier (les
  styles de la page passent après et gagnent) : variables, thème clair / sombre selon le système, typographie,
  focus visible, mouvement réduit, composants accessibles (en-tête et menu mobile, héros, cartes, chiffres clés,
  fiche, graphiques SVG, tableau triable, onglets, `<dialog>`, accordéon, interrupteur, frise, encadrés). Le
  modèle ne l'écrit jamais ; il n'est ni montré ni réécrit sur un tour de modification. Une variable définie par
  elle-même (`--bg: var(--bg)`, vue en production : tout le texte disparaissait en sombre) est retirée par le
  harnais.
- **11 modèles de pages** (landing, minisite, page produit, tableau de bord, formulaire, convertisseur,
  calculatrice, mini-jeu, portfolio, événement, météo) : index.html + style.css + script.js complets, sans avis,
  note ni ancien prix inventés à recopier. Chacun passe `code_check` : rendu, 0 erreur, 360 px, contraste AA en
  clair et en sombre, accessibilité 5/5, sa fonction (graphique, tri, validation, conversion…).
- **20 patrons** (`patterns.py`) : extraits courts et accessibles, sans réseau.
- **Les sources** (`sources.py`) : une référence HTML / CSS / JS / accessibilité, et 7 API publiques sans clé
  (Open-Meteo CC BY 4.0, geo.api.gouv.fr et API Adresse Licence Ouverte 2.0, Wikipédia CC BY-SA 4.0, REST Countries
  MPL 2.0, Frankfurter MIT / BCE, Nager.Date MIT) avec appel, champs à lire et réponse d'exemple.

**La contrainte réelle de l'aperçu.** Le cadre `/canvas/frame` n'a aucun réseau (`connect-src 'none'`, images
`data:` / `blob:` seulement) et aucun relais serveur n'est prévu pour les pages. Donc : une page qui lit une API
embarque sa réponse d'exemple, l'affiche avec la note « Aperçu hors ligne : données d'exemple » et lit l'API une
fois publiée. Dans le cadre, `fetch` échoue tout de suite avec « Aperçu sans réseau » (pas d'erreur CSP muette), et
une image en ligne devient un cadre « Image en ligne : visible une fois la page publiée » au lieu d'une icône
cassée ; le code téléchargé garde la vraie adresse.

**Le modèle décide.** Pour une nouvelle page, un appel court contraint par schéma (`codekit.schema()` : les noms du
catalogue en énumérations) répond `{"template": "dashboard", "patterns": ["data-table"], "apis": []}` ; la réponse
est validée (`codekit.check`). Les règles (`codekit.hint`) ne sont qu'indices dans l'invite et repli si l'appel
échoue. Le tour reçoit le modèle choisi, les extraits, les API, la référence et les règles ; la réponse peut aller
jusqu'à 3 200 jetons. Sur ce tour, seuls `web_search`, `read_page`, `read_file` restent offerts et pré-appelables : en
production, « tableau de bord des ventes » partait en `make_chart` et « page météo » en `get_weather`, puis le
modèle répondait dans le chat au lieu d'écrire la page. Le chat nomme la base : « Base : modèle « Tableau de bord »
du kit Bird · données : open-meteo (CC BY 4.0) ». Cas fixes : `router_data.CODEKIT_CASES` (24, règles 24/24) ;
entraînement : `build_tools_mix.codekit_records` (tâche « codekit », gabarits tenus à l'écart, phrases d'évaluation
bannies). L'ouverture du canevas reste décidée par les indices de `intents.ask` (familles de pages ajoutées :
banc 2715 → 2743/2743 avant fusion, 2770/2770 après).

**Mesure, production, 15 demandes fixes, sans boucle de correction** (`docs/measures/code-eval-2026-11-28-before.json`,
`…-after.json`). Le serveur du modèle est tombé pendant la mesure « après » (`endpoint_down`) : 9 demandes mesurées,
comparées aux mêmes 9 d'avant.

| sur les 9 mêmes demandes                   | avant | après                                                        |
| ------------------------------------------ | ----- | ------------------------------------------------------------ |
| canevas de code ouvert                     | 2/9   | **7/9**                                                      |
| page rendue, sans erreur JS ni blocage CSP | 2/9   | **7/9**                                                      |
| 360 px sans défilement horizontal          | 1/9   | **7/9**                                                      |
| mode sombre suivi                          | 0/9   | **6/9**                                                      |
| contraste AA clair et sombre               | 2/9   | **6/9** (7/9 avec la correction `--x: var(--x)`, revérifiée) |
| accessibilité de base 5/5                  | 2/9   | **6/9** (7/9 idem)                                           |
| qualité visuelle (0-5, moyenne sur 9)      | 0,56  | **3,44**                                                     |
| fonction attendue (sonde)                  | 2/9   | **6/9**                                                      |
| temps médian                               | 9,6 s | 32,3 s (une page entière au lieu d'un refus)                 |

Sur les 15 demandes avant : canevas 6/15, sombre 0/15, qualité moyenne 0,93. Les 2 pages manquantes après (tableau
de bord, météo) sont la cause corrigée ensuite (outils du tour) ; les 6 demandes non mesurées (tarifs, minisite
Lychaons, calculatrice, jeu, portfolio, événement) et ces 2 corrections attendent le redémarrage du serveur du
modèle pour la mesure live. Captures regardées : e2e `canvas_codekit.spec.js` (minisite Lychaons, site vitrine,
tableau de bord ; clair / sombre ; 360 px et bureau) et les pages de production (landing, produit, tableau).

## 14. Audit du 02/12/2026 : demandes sur tout le livrable, aperçu = fichier, pages réparées

Mesures et liste des faiblesses : `docs/measures/canvas-audit-2026-12-02.md`.

- **Tout le livrable** (`scripts/bench_canvas_whole.py`, famille `canvas_whole`) : « ajoute des images »,
  « illustre la présentation », « il faudrait des images » → opération `illustrate` ; Bird choisit les diapositives
  ou sections et ce que montre chaque photo (`pictures.ask` avec `asked=True` : 5 au plus, la couverture en plus),
  le harnais cherche, garde ce qu'il trouve et cite chaque image dans la réponse (`canvas_web.illustrate_asked`) ;
  « enlève toutes les images », « sans images » → `unimage` sur chaque bloc et `uncover`. Thème, traduction, « plus
  court », conclusion restent des réécritures du modèle (tour de modification sans bloc visé).
- **Aperçu = fichier pour le texte en ligne** : `canvas-inline.js` dessine `**gras**`, `` `code` `` et le libellé
  d'un lien comme `office.inline_runs` (jeu commun `tests/fixtures/canvas_inline.json`) ; une ligne tout en gras est
  un sous-titre (`dsl._BOLD_LINE`), `<br>` une espace.
- **Code** : `coderepair.tidy_html` (doctype, `lang`, charset, viewport, éléments laissés ouverts) sur une création
  et sur les seuls fichiers réécrits d'une modification ; dans l'aperçu, une bibliothèque en ligne n'est jamais
  demandée au réseau, elle est nommée (erreur pour un script, avertissement pour un style, note « Hors ligne dans
  l'aperçu ») ; un gestionnaire `onclick="clear()"` / `append()` masqué par le navigateur est nommé en erreur.
- **Sources numérotées** : `citations.attach` (diapositive « Sources » ou notes du document) est le point
  d'accroche des étapes de recherche.

## 15. Images des pages : cherchées, créditées, jamais inventées (03/12/2026)

Rapport du 02/12/2026 (« ajoute des images » à « Châteaux de la Loire » : une adresse Unsplash inventée, aucune étape).
`birds/canvas/codemedia.py` : Bird choisit ce que montre chaque image (appel structuré validé ; titres de la page en
secours), le harnais lance une étape « Images sous licence libre » par sujet (Openverse, Wikimedia Commons, licence
vérifiée), les images deviennent des fichiers de la page (`images/…jpg`, octets en `canvas_media`, crédit dans
`doc.media[id].file`), l'aperçu les reçoit en `data:` (aucun réseau, aucun tiers), un pied « Crédits des images »
(auteur, licence, lien) et les `alt` sont écrits par Bird, le .zip contient les images et `CREDITS.md`. Garde après
chaque tour de code : toute adresse d'image qui ne vient ni de la personne ni d'un outil est remplacée par l'image
libre du même sujet ou retirée, et la réponse le dit. Documents : une image écrite dans une phrase devient une figure
cherchée. Les tours de canevas ont un niveau de Mode Réflexion (plancher Faucon quand des étapes sont planifiées,
Hirondelle sinon). Mesures avant / après : `docs/measures/canvas-media-2026-12-03.md`.

## 16. Présentations et documents : sources, faits, images (04/12/2026)

Audit « la Boulogne (rivière) » : citations en pastilles (une seule source par diapositive : une ligne « Source : … »
liée dans le pied), diapositive Sources structurée (titre, site · licence, lien court, crédits photos ; jamais
d'adresse brute), un fait une seule fois dans la présentation, chiffre clé seulement pour un vrai chiffre, garde
contre l'écho du prompt et des intentions du plan, image ancrée sur l'entité recherchée (homonymes refusés, pas
d'image plutôt qu'une fausse), crédits courts et liés, étapes / comparaison / cartes dans le document et le .docx,
vraies notes de bas de page Word avec liens, titre propre à chaque moitié d'une diapositive découpée, chiffres
calculés depuis les tableaux de la demande permis, texte collé après « à partir de ce texte : » lu comme contenu.
Banc fixe `scripts/deck_quality_bench.py` (5 cas, `evals/decks/quality_cases.json`) ; mesures avant / après :
`docs/measures/deck-quality-2026-12-04.md`.
Deuxième passe : sources tenues à jour à chaque modification ou traduction (`citations.refresh`, `[n]` rendus au
modèle dans sa vue), « Sources (suite) » au-delà de 6 sources, pied « Source » seulement si chaque point est cité,
notes de la personne jamais prises pour un écho, une diapositive d'un seul point cité fusionnée avec sa voisine,
correspondance d'images déterministe FR/EN, notes Word au même numéro que la liste ; banc étendu à 7 cas.

### Pages neuves avec images, recherche et suites (04/12/2026)

Rapport live : « Crée un mini-site sur biarritz avec des images » → emoji dans `.art`, « à compléter », puces mail.
- **Décision par le modèle** : `codekit` (sortie structurée validée par schéma) choisit aussi `images` (la page en veut)
  et `subject` (de quoi elle parle) ; `codekit.hint` (règles) n'est que le secours, « sans images » reste un garde-fou.
  Exemples d'entraînement dans `scripts/build_tools_mix.py` (ck_minisite, ck_place, ck_landing_photos,
  ck_portfolio_noimg…), cas d'évaluation dans `evals/canvas_media.json` (`create_cases`, `edit_cases`).
- **Recherche avant rédaction** : un sujet réel passe par la fiche de recherche (`agent._ground`, Wikipédia via le
  garde d'egress) ; la page cite les « Faits établis » par numéro, un pied « Sources » est écrit, une phrase sans appui
  est retirée (`codemedia.audit_page`), « à compléter » seulement quand aucune source ne donne le chiffre.
- **Images** : Bird choisit ce que montre chaque photo (`codemedia.create_messages` : la première = le sujet entier,
  les suivantes = ses parties, cherchées avec son nom), le harnais les cherche (Openverse / Commons), Pillow réencode
  (EXIF retiré, 1200 px, 110 Ko). La première remplace `.art` (`.hero-media`, `fetchpriority="high"`), les autres vont
  dans une galerie « En images » (`loading="lazy"`), `alt` en français, pied « Crédits des images », `CREDITS.md` dans
  le .zip. Le harnais les place même si le modèle les oublie (`codemedia.place_unused`).
- **Tours suivants** (`codemedia.ask_edit`, structuré ; règles en secours) : « toujours pas d'images » ajoute,
  « change l'image du haut » cherche une autre photo (nouveau fichier `-2.jpg`, crédit à jour, jamais la même source),
  « sans images » retire images, galerie vide et crédits — exécutés par le harnais, sans réécriture par le modèle.
- **Suites** : sous une page web, les puces de la page passent d'abord (« Ajouter des images », « Changer l'image du
  haut », « Ajouter une galerie ») ; une suite mail est écartée (`nextsteps.validate`, raison `off_element`).
- Hôtes d'egress (déjà autorisés) : api.openverse.org, commons.wikimedia.org, upload.wikimedia.org,
  fr/en.wikipedia.org, www.wikidata.org. Le navigateur ne contacte aucun tiers (images en `data:` dans l'aperçu).
- Mesures avant / après : `docs/measures/canvas-code-create-images-2026-12-04.md` (`pictures_asked` 0/2 → 2/2,
  `researched` 0/1 → 1/1, tours suivants 0/3 → 3/3, puces mail écartées 0/1 → 1/1 ; banc 14691 → 14725, sans
  régression). E2E : `tests/e2e/canvas_code_create_pictures.spec.js`.
- **Revue du 04/12/2026** : un refus (« pas d'images », « je ne veux pas d'images », « no pictures », « sans les
  photos ») retire les images, jamais n'en ajoute (`codemedia.refused`, `settle_edit`), et reste valable aux tours
  suivants tant que la personne ne redemande pas d'images (`refused_since` : le garde retire une adresse inventée sans la
  remplacer) ; « retire toutes les images » lu par le modèle retire tout (`check_edit`), jamais la seule image du haut.
  Sur une page qui a des images, toute demande qui parle d'images passe par la lecture du modèle (`ask_edit`) avant les
  règles. L'audit lit une tuile de chiffre, une définition (`dt`/`dd`) ou une ligne de tableau comme une seule
  affirmation, chiffres vérifiés tels qu'écrits dans la fiche ; sans appui, elle part entière (jamais un nouveau « à
  compléter ») ; une légende sans appui devient le texte alternatif de la photo ; une question sans réponse ou une
  section réduite à son titre part aussi (avec son lien de menu). « Sans images » rend au héros son illustration
  `.art` ; une image remplacée change aussi de légende ; une galerie d'une seule photo l'affiche large (`.gallery.one`) ;
  la licence des crédits renvoie à sa page Creative Commons (`codemedia.deed`) ; la ligne « Sources : à citer » du
  modèle de page disparaît quand Bird écrit son pied « Sources ». Mesures : même document, section « Revue ».

## 17. Modifications relues, jamais de second document (06/12/2026)

- Création et modification tournent en **Faucon au moins** (`reasoning_floor`), reprises d'un patch refusé ou coupé
  comprises (elles tournaient sans niveau de réflexion).
- Une modification appliquée à une présentation ou un document est **jugée par le modèle** contre la demande
  (`selfcheck.judge_edit` : avant, changement, après, opérations refusées ; sortie structurée validée). Verdict
  `revise` → une reprise qui cite le défaut (« la diapositive 3 n'a pas été raccourcie »), puis la nouvelle version
  s'affiche. Pas de jugement sous 50 s restantes, ni sur un endpoint sans sorties structurées (la version part).
- Quand un livrable est ouvert et que le modèle répond à une demande de modification par l'outil de fichiers, le
  résultat devient la **version suivante du livrable ouvert** (`_edit_of_open` : réécriture si au moins 60 % des
  blocs changent, sinon ajout), sauf si le routeur a lu « un nouveau document ». L'historique des versions reste.
- Une seule diapositive (ou section) écrite par l'outil de fichiers pendant une modification **s'ajoute** au
  livrable ouvert (`merge_tool_doc`) ; avant, elle remplaçait toute la présentation.
- Des opérations qui recopient le texte tel quel (aucun bloc changé) sont redemandées une fois, avec la raison, avant
  tout « précisez le changement ».
- Une phrase sans opération (« La diapositive de l'équipe est ajoutée. ») : le modèle juge si elle répond à la
  demande (une question sur le livrable) ou si une modification reste due ; due → une reprise ; toujours rien →
  « Je n'ai pas modifié… », jamais l'annonce du modèle sans nouvelle version.
- Tests : `tests/test_canvas_edit_check.py` (13), `tests/test_canvas_progressive.py` (relecture, réécriture),
  scénarios `edit_*` et `deck_*` de `scripts/reasoning_data.py`. Mesure : docs/HARNESS.md § 26 (hors ligne ; en réel à faire).

## 18. Éditeur de documents : rechercher et remplacer, taille en mots, gras au clavier (09/12/2026)

- **Rechercher et remplacer** (documents et présentations ; bouton loupe de l'en-tête ou Ctrl+F dans le canevas) :
  le nombre de résultats, « précédent / suivant » (Entrée, Maj+Entrée), « Mot entier », « Respecter la casse »,
  « Tout remplacer » en **une** nouvelle version (l'historique garde l'ancienne). Les résultats sont peints avec
  l'API CSS Highlight : aucun élément n'est ajouté à la page, la mise en page et l'édition sur place ne bougent pas.
  Le remplacement ne touche que ce qu'une personne peut modifier sur place (titres, notes, paragraphes, listes,
  cellules, encadrés, citations, cartes, légendes) : jamais un programme, une adresse, la requête d'une image, les
  valeurs d'un graphique ni le texte d'une source (`canvas-find.js`, pur ; `tests/js/canvas-find.test.mjs`).
- **Taille du document** dans la ligne d'état : « 5 sections · 228 mots · 1 min de lecture » (230 mots par minute,
  marqueurs et appels de note non comptés).
- **Gras et code au clavier** pendant l'édition d'un texte : Ctrl+B et Ctrl+E posent (ou retirent) `**` et `` ` ``
  autour de la sélection, par la commande d'édition du navigateur (Ctrl+Z les annule).

## 19. Documents approfondis : cadrage, recherche par section, relecture selon le niveau (09/12/2026)

**Constat (audit du code).** Un document était planifié, écrit et relu **sans aucune réflexion** (chaque appel du
pipeline coupait le raisonnement), et Faucon, Chouette et Albatros faisaient tourner **exactement le même pipeline** :
choisir un niveau plus profond n'achetait rien. Recherche : une page lue par section au plus, quatre faits de 240
caractères, six pages par document, 38 s ; sections plafonnées à 900 jetons ; une seule relecture ; un sujet doté d'une
fiche encyclopédique limitait le document à 3 ou 4 sections ; et le code jetait sans rien dire le troisième
sous-titre d'une section et les suivants. Tous les contrôles retiraient du contenu, aucun n'en demandait davantage.

**Ce qui change** (`birds/canvas/progressive.py`, `Depth` : un profil par niveau, documents seulement ; les
présentations et les niveaux rapides gardent leurs budgets).

| | avant (tous niveaux) | Faucon | Chouette | Albatros |
| --- | --- | --- | --- | --- |
| cadrage avant le plan | non | oui | oui | oui |
| réflexion avant chaque section | non | non | 420 jetons | 600 jetons |
| jetons par section | 900 | 1 300 | 1 500 | 1 700 |
| pages lues par document | 6 | 8 | 10 | 12 |
| sites croisés par section | 1 | 2 | 2 | 3 |
| faits donnés à une section | 4 × 240 car. | 6 × 320 | 7 × 360 | 8 × 400 |
| temps de recherche | 38 s | 48 s | 60 s | 72 s |
| fiche sujet | 8 s | 14 s | 18 s | 20 s |
| relectures | 1 | 1 | 2 | 2 |
| plancher de mots d'une section sourcée | aucun | 110 | 130 | 150 |

- **Cadrage** : avant le plan, le modèle écrit ses notes de travail (lecteur, questions auxquelles répondre, faits à
  chercher, ce qui serait creux). Le plan est une sortie structurée (du JSON dès le premier jeton) : il ne peut pas
  raisonner à découvert, le raisonnement a donc lieu un appel plus tôt. Les chiffres écrits de mémoire dans ces notes
  sont retirés avant d'atteindre le plan.
- **Recherche par section** : chaque section qui porte du contenu cherche ses propres faits (avant : seulement si le
  plan le demandait, quatre sections au plus) et croise deux ou trois sites ; le budget de pages est compté page par
  page. La fiche encyclopédique ne plafonne plus le nombre de sections d'un document approfondi.
- **Rédaction** : consigne développée (idée principale, chaque affirmation appuyée sur un fait, un exemple concret,
  causes et conséquences, tableau dès trois éléments comparables, sous-titres permis, « dis ce qu'il faudrait
  vérifier plutôt que d'inventer »), avec les titres des autres sections pour éviter les redites. À partir de
  Chouette, le modèle raisonne avant d'écrire ; son raisonnement ne peut pas entrer dans le document, et une
  réflexion qui prend toute la place fait réécrire la section sans elle.
- **Richesse** : une section qui avait des faits sourcés et reste sous le plancher est réécrite une fois, avec la
  raison ; une réécriture qui n'est pas plus étoffée est refusée. Le code compte, le modèle écrit.
- **Relecture** : le relecteur voit 1 200 à 1 500 caractères de chaque section (700 avant) ; deuxième passage en
  Chouette et Albatros quand le premier a fait réécrire quelque chose.
- **Sous-titres** : toutes les parties sous-titrées d'une section sont gardées (les titres deviennent des
  intertitres).

**Mesure.** `tests/test_canvas_depth.py` (11 tests, modèle simulé) : cadrage puis plan, 5 recherches et 8 pages pour
5 sections en Faucon, jetons et réflexion par niveau, section mince développée, tours de relecture, sous-titres
gardés, raisonnement jamais dans le document. `scripts/reasoning_scenarios.py` : 39/39 (inchangé) ;
`scripts/deck_quality_bench.py` : inchangé. **Ce que cela ne dit pas** : la qualité réelle et la latence avec le
vrai modèle, non joignable depuis l'environnement de développement le 09/12. À mesurer avant / après sur le jeu fixe
de `scripts/progressive_eval.py` ; `BIRD_CANVAS_DEPTH=classic` rend les budgets d'avant (le bras « avant »). Attendu :
des tours plus longs (le plafond du pipeline reste 170 s ; la moyenne mesurée avant était 26 s).

## 20. Création libre : jeux, simulations, scènes 3D et applications entières (10/12/2026)

**Constat.** Bird 35B écrit en un tour des pages interactives complètes (un jeu three.js, une simulation de fluide en
WebGL2, un trou noir en ray marching, un aquarium), mais le Canevas code le bridait : budget de réponse de 3 200 jetons
(celui du 4B), kit et modèle de page imposés à toute page (kit.css ajouté même à un jeu plein écran), aucune
bibliothèque servie (l'aperçu n'a pas de réseau : `import "three"` depuis un CDN échouait), rien dans son prompt sur
l'endroit où sa page s'exécute. Le propriétaire : « limité par les kits déjà dispos ».

**Ce qui change.**

- **three.js servi par Bird** (`scripts/vendor_three.mjs`, `birds/web/static/vendor/three/`, MIT, licence à côté) :
  three.js 0.187, 73 extensions minifiées chacune à part (OrbitControls, EffectComposer, UnrealBloomPass,
  GPUComputationRenderer, lil-gui…) et une version globale (`window.THREE` avec les extensions courantes) pour les pages
  à l'ancienne. `canvas-vendor.js` réécrit les adresses unpkg / jsDelivr / esm.sh / cdnjs et les import maps de la page
  en spécificateurs nus, place une seule import map (`bird-vendor:<spec>`), et le cadre d'aperçu change ces adresses en
  URL `blob:` à partir des fichiers que `canvas.js` lit chez Bird. Rien n'est jamais demandé à un CDN ; une bibliothèque
  que Bird n'a pas est nommée dans la console. CSP du cadre : `script-src 'unsafe-inline' 'unsafe-eval' blob:`,
  `connect-src 'none'` inchangé, bac à sable `allow-scripts allow-forms` (origine opaque, pas de navigation du haut,
  stockage en mémoire). Budget statique à part : 1 992 688 octets, plafond 2 100 000, chargés seulement par une page qui
  importe three, et seulement les fichiers importés.
- **Création libre pour Bird 35B** (`models.Autonomy.free_code`, `docs/MODELS.md`). Au choix du kit, le modèle peut
  répondre `template: "none"` : aucun kit.css, aucun modèle, le contexte `_FREE_KIT` (sa structure, son design, canvas
  2D, WebGL, three.js et lil-gui hors ligne, 360 px comme grand écran). Et le kit n'est **jamais une cage** : une page qui
  apporte son propre design (ses styles, ni les variables ni les classes du kit : `codekit.own_design`) est exécutée
  **telle qu'il l'a écrite**, même quand un modèle de page lui était proposé. Bird S 4B garde son chemin de modèles mesuré,
  octet pour octet (`tests/test_code_freedom.py`).
- **L'environnement dit au modèle** (`models.CODE_ENV`, Bird 35B, réponses principales seulement, jamais un appel
  routeur ou structuré) : une page qu'il écrit s'ouvre dans le canevas et s'exécute telle quelle dans un aperçu isolé
  sans réseau ; un `index.html` autonome, prêt dès l'ouverture (dessiné et animé tout de suite), clavier, souris et
  tactile, de 360 px au grand écran ; three.js et lil-gui fournis hors ligne. Le modèle décide toujours d'écrire du code
  ou non ; quand il écrit une page dans le chat, le canevas l'adopte (`canvas_web._adopt`), comme avant.
- **Budgets** : 16 384 jetons pour une nouvelle page comme pour une modification (Bird 35B ; `code_tokens`,
  `code_patch_tokens`), et une modification voit jusqu'à ~52 000 caractères de fichiers (`turn.files_budget_for`).
- **Dans le chat** : sous une nouvelle page interactive, « Ce qu'il y a dedans » lu dans les fichiers par le harnais
  (`birds/canvas/codeinside.py` : fichiers et lignes, three.js et extensions servis par Bird, WebGL2 / canvas 2D, shaders,
  boucle d'animation, commandes, curseurs ; rien pour une page statique), et la vitesse de génération discrète dans le
  reçu (« · 169 jetons/s », seulement quand le serveur du modèle a compté les jetons).
- **Aperçu** : bouton plein écran (sur la scène de l'aperçu). L'ouverture dans un onglet a été retirée : la politique
  `Cross-Origin-Opener-Policy: same-origin` de l'application coupe le canal avec l'onglet, et on ne relâche pas un
  en-tête de sécurité pour cela. Recharger, code affiché ou caché, téléchargement et versions existaient déjà.

**Mesurer** (`scripts/creative_eval.py`, `scripts/creative_check.cjs`). Dix demandes fixes : jeu 3D d'hiver, fluide
WebGL2, trou noir, aquarium, bac à sable physique, épidémie simulée animée, visualiseur sans audio, jeu de plateforme,
tableau de bord, application kanban. Chaque page tourne dans le vrai cadre d'aperçu (Chromium, WebGL par SwiftShader), à
1 280 px et à 360 px ; tout vient du navigateur, rien à l'œil : la page se dessine (pixels du canvas lus, hors couleur
dominante), 0 erreur JavaScript, 0 blocage CSP, contexte de dessin créé, images qui avancent (rAF et capture qui change,
seule ou une fois lancée), commandes qui répondent (les gestionnaires de la page s'exécutent sur une vraie entrée, sans
erreur), rien ne déborde à 360 px. Hors ligne : `--recorded DIR` ; en ligne : l'application locale sur le vrai modèle,
bras `before` (budgets du 4B, modèles de kit toujours, pas de phrase d'environnement), `template` et `free`, un tour de
correction depuis la première erreur de console.

Les pages de référence (`tests/fixtures/creative/`, écrites pour vérifier l'aperçu, **pas des sorties du modèle**) :
10/10 sur tous les critères (`docs/measures/creative-code-2026-12-10-reference.json`). Le contrôle de rendu par pixels a
trouvé deux vrais défauts dans ces pages pendant leur écriture (un `smoothstep` aux bornes inversées qui rendait le disque
noir, un premier pas de temps négatif) : c'est pour cela qu'il lit les pixels au lieu de croire qu'un canvas présent
est dessiné.

**Mesure en ligne, Bird 35B, avant / après (10/12/2026)** (`docs/measures/creative-code-2026-12-10.json` ; une
génération par demande et par bras : une indication, pas une statistique).

| | avant | après |
|---|---|---|
| pages qui passent tout (1 280 px et 360 px) | 3/10 | **5/10** (6/10 après un tour « Corriger ») |
| se dessine | 7/10 | 7/10 |
| 0 erreur JavaScript | 8/10 | 8/10 |
| contexte de dessin créé | 8/10 | **10/10** |
| images qui avancent | 5/10 | **9/10** |
| commandes qui répondent | 6/10 | **8/10** |
| tient à 360 px | 7/10 | **9/10** |
| lignes (médiane) | 194 | 239 |
| débit de génération (médiane) | 175 jetons/s | 183 jetons/s |

Ce que disent les pages : avec la phrase d'environnement, le jeu d'hiver s'ouvre sur un écran titre avec ses commandes,
le jeu de plateforme et l'épidémie animée tiennent à 360 px (avant : un canvas de 800 px de large), le trou noir est une
page entière (avant : un shader GLSL seul, sans page). L'application kanban : avant, le modèle choisissait déjà « none »
mais kit.css lui était ajouté (922 lignes livrées) ; après, sa page telle qu'il l'a écrite (214 lignes). Le tableau de
bord garde le modèle « dashboard » du kit, choisi par le modèle lui-même. Restent des défauts du modèle : la simulation
de fluide (framebuffer WebGL incomplet, non réparé en un tour), le bac à sable physique (une variable non définie,
réparée en un tour), le trou noir (canvas noir), le visualiseur (déborde à 360 px).

**Un vrai défaut de Bird trouvé par la mesure** : le garde des secrets (`guard.redact`, appliqué à toute réponse)
prenait `{passive: false}` — présent dans presque tous les jeux — pour un mot de passe et le remplaçait par
`[REDACTED]` : erreur de syntaxe, page blanche (l'aquarium « avant », le fluide « après »). Corrigé : « pass » seulement
comme mot à part (pass, password, passwd, passphrase, passwordHash) ; les vrais identifiants restent masqués
(`tests/test_code_freedom.py`).

**Ce que la mesure dit aussi.** Huit pages sur dix sont écrites **dans le chat** puis adoptées par le canevas, dans les
deux bras : ces demandes (« Crée un jeu 3D… », « Fais une simulation… ») ne nomment ni page ni HTML, les règles ne
planifient pas de canevas, et le modèle écrit la page dans sa réponse. Elles s'exécutent, mais sans aperçu en direct
pendant l'écriture ni « Ce qu'il y a dedans ». Prochaine étape : que le modèle décide lui-même d'ouvrir le canevas pour
une création (le champ `canvas` du routeur, aujourd'hui seulement quand un livrable est ouvert), mesuré sur le banc des
déclenchements et ce jeu fixe — pas un mot de plus dans les règles.

**Reste** : la mesure en ligne de Bird 35B sur plusieurs tirages et le bras `template` ; la décision de canevas par le
modèle pour une création ; l'aperçu qui se remplit pendant l'écriture pour une page adoptée ; le Python du canevas sur
Bird Runner (aujourd'hui dans le chat, `docs/RUNNER.md`).

## 21. Canevas libre du grand modèle : grille, encadrés, exercices, style et pages (10/12/2026)

Un modèle aux capacités suffisantes (registre `birds/harness/models.py` : réponse ≥ 6 000 jetons et contexte
≥ 32 768, lu de sa fiche, jamais de son nom ; Bird 35B aujourd'hui ; `BIRD_CANVAS_FREE=0|1` force) écrit ses
présentations et documents librement. Les modèles et les 21 mises en page fixes restent des aides, jamais une cage.
Code : `birds/canvas/free.py` (invites, budgets, `settle`), `birds/canvas/grid.py` ↔ `birds/web/static/canvas-grid.js`
(même règle, appareil de test partagé `tests/fixtures/canvas_grid.json`), `deck_pptx.draw_grid`,
`docx_out._free_part`.

- **Diapos composées sur une grille 12 × 6** sous le titre : `# Titre {grid}`, chaque bloc `at="col,ligne,l,h"` et
  `fill=soft|accent|dark`. Une seule règle pure, en Python et en JS, donne cases, rectangles, tailles de texte (même
  estimation que le dessin du `.pptx`) et couleur du texte sur chaque fond (AA ≥ 4,5, sinon refus). Débordement,
  chevauchement, bloc hors case, case trop petite pour un graphique : la diapo revient à une mise en page fixe, avec
  la raison dans les réparations ; rien n'est coupé ni perdu.
- **Documents** : structure, nombre et longueur des sections choisis par le modèle (plan 5 à 24 sections, decks 8 à
  30 diapos, jusqu'à 36 si la demande le dit) ; `::: aside` (encadré), `::: exercise` (énoncé, questions, « Corrigé : »
  séparé, numéroté sur tout le document ; dans un deck, le corrigé va dans les notes), sections en deux colonnes.
- **Style et pages** : accent, police des titres et du texte (polices servies par Bird seulement), densité ; garde,
  sommaire, numérotation (jamais sur une lettre). Les couleurs passent par `tokens.clean/resolve` : un jaune illisible
  est assombri pour le texte, et la réparation est nommée.
- **Aperçu = fichier** : cases, tailles et couleurs de l'aperçu viennent du même plan que le `.pptx` (palette du
  fichier envoyée par le serveur, `doc.gridpal`, posées par CSSOM : CSP stricte) ; titres et numéros du `.docx` =
  plan de l'aperçu. Encadrés et exercices éditables sur place (titre, texte, points, corrigé).
- **Bird S 4B inchangé** : tout est conditionné au drapeau du tour ; `scripts/canvas_4b_fingerprint.py --check`
  (invites, schémas, budgets rendus pour 4 demandes fixes, 127 éléments) donne la même empreinte qu'avant ; les mots
  `::: exercice` / `::: sidebar` ne sont lus comme tels que sur un tour libre (`dsl.FREE_PARSE`) ; sur les dix
  références, le chemin 4B rend des documents identiques octet pour octet à ceux du commit de départ.

**Mesure.** `docs/measures/canvas-free-2026-12-10.md` : jeu fixe `evals/canvas_free` (dix demandes exigeantes,
références écrites à la main), contrôles hors ligne `scripts/free_canvas_eval.py` 10/10, navigateur
`tests/e2e/canvas_free.spec.js` 40 vues sur 40 (1280 / 360 px, clair / sombre), mesure en direct avant / après sur
Bird 35B `scripts/free_canvas_live.py`.

## 22. Fichiers réels : plan avec identifiants, documents écrits en code (10/12/2026)

Pour le grand modèle (Bird 35B), un document, un deck ou un tableur peut avoir pour **source un script Python** que le
modèle écrit (python-docx, python-pptx, openpyxl, matplotlib) : formes, flèches, schémas, graphiques, toute mise en
page que ces bibliothèques savent dessiner. Bird S 4B n'y vient jamais ; la DSL du canevas reste le chemin rapide.

- **Plan avec identifiants** (`birds/canvas/officemap.py`) : un seul modèle pour les trois formats. `outline(data,
  nom)` donne un plan compact où chaque élément a un identifiant (`p3` paragraphe, `t1.r2.c1` cellule de tableau,
  `s2.5` forme d'une diapo, `s2.notes` notes, toujours listées, `Budget!B4` cellule) avec style, formats et formules.
  `apply(data, nom, ops)` applique des opérations validées par schéma (`OP_SCHEMA` : `set_text`, `set_value`,
  `insert_after`, `delete`) en gardant les styles des runs, formats de nombre et formules ; le résultat doit se
  rouvrir, sinon rien n'est rendu.
- **Documents écrits en code** (`birds/canvas/officecode.py`, `make`) : le modèle écrit le script (avec le plan du
  fichier joint, posé dans son dossier sous `in.<ext>`) ; le script est contrôlé avant de tourner (`check_code` :
  modules de document et bibliothèque standard inoffensive seulement, ni processus, ni réseau, ni chemin système ou
  `../`), exécuté sur le **Bird Runner** (`docs/RUNNER.md`, jamais sur la machine de Bird), le fichier `out.<ext>`
  validé (`validate` : vrai fichier Office de son type, ≤ 20 Mo, sans macro, plan lisible). Une erreur (fin de la
  sortie d'erreur, ou refus) revient **une fois** au modèle pour qu'il corrige son script. La source reste avec le
  fichier (`Made.code`).
- **Sécurité inchangée** : limites du runner, aucune sortie réseau hors du garde d'egress de Bird, sorties validées.

**Mesure** : `docs/measures/office-files-live-2026-12-10.md` (Bird 35B en direct : modification par identifiant
7 / 8 avec styles gardés contre 0 / 8 en réécrivant le texte ; documents en code 4 / 4 fichiers réels contre 1 / 4,
schéma en 8 formes dont 4 flèches, .docx joint modifié 3 / 3 en gardant ses styles). Tests :
`tests/test_officemap.py`, `tests/test_officecode.py` (runner réel lancé sur un port local).

**Reste** : onglet « Code » et différences de source dans l'interface, choix de ce chemin par le routeur, aides de
style Bird dans le runner (thème, contraste AA vérifié dans le fichier).

## 23. Page vérifiée : le navigateur de Bird relit la page du 35B (10/12/2026)

Après chaque nouvelle version d'une page écrite par Bird 35B (`Autonomy.free_code`), le harnais la lance dans un
vrai navigateur sur l'ordinateur distant de Bird (runner v6, `POST /v1/check-page`, docs/RUNNER.md « Vérifier une
page ») : même bundler, même cadre et même CSP que l'aperçu, three.js de Bird, aucun réseau, largeurs 360 et
1280 px, un clic sur chaque bouton. Si le navigateur signale des problèmes (erreur JavaScript avec fichier et ligne,
page blanche, débordement à 360 px, chargement sans fin), jusqu'à 5 faits repartent au modèle pour 2 tours de
correction au plus, en SEARCH/REPLACE sur la version vérifiée ; chaque correction est revérifiée et gardée seulement
si elle n'est pas pire. Sous la réponse, la fiche « Page vérifiée » (`pagecheck.js`, FR/EN, clair/sombre, 360 px,
libellés lus par les lecteurs d'écran) vient du seul résultat du navigateur ; sans runner, ou runner occupé, elle dit
clairement « Page non vérifiée » et pourquoi. Le parcours du 4B ne change pas. Code : `birds/canvas/pagecheck.py`,
`canvas_web.verify_page` ; tests : `tests/test_pagecheck.py`, `tests/test_runner_check.py`,
`tests/js/pagecheck.test.mjs`.

## 24. Le code au niveau d'un produit fini : un vrai cahier des charges pour Bird 35B (10/12/2026)

**Constat** (propriétaire : « la partie code marche toujours très mal » ; mesure `scripts/code_eval.py`, 15 demandes
fixes, et `scripts/code_session_eval.py`, sessions de plusieurs tours). Les causes sont dans le harnais, pas dans le
modèle :

- **la mesure ne mesurait pas ce que vivent les personnes** : le banc n'envoyait pas de Mode Réflexion, donc aucune
  réflexion (15/15 cas), alors que l'application envoie « auto » (plancher Chouette pour le code du 35B) ;
- **le choix du modèle était écrasé** : `pick_kit` remplaçait tout modèle de page choisi par le 35B par « none », et le
  journal disait encore « model » ;
- **une page libre partait sans cahier des charges** : ni thème sombre (2/15), ni contraste AA, ni typographie, ni rien
  sur le cadre d'aperçu. D'où `prompt()` comme saisie du kanban, `ctx.fillStyle = var(--primary)`, un chrono qui comptait
  des dixièmes pour des secondes et « © 2023 ». Le contexte libre disait aussi « jamais … API » à côté de l'API choisie :
  un `fetch` nu, puis, au « Corriger », une météo inventée avec `Math.random` ;
- **le code s'écrivait avec l'échantillonnage du chat** (presence_penalty 1,5, qui écarte chaque jeton déjà écrit :
  identifiants, accolades, `ctx.`), et une réflexion coupée qui contenait déjà la page était réécrite de mémoire, à
  moitié de sa longueur ;
- **une création sans fichier n'était pas rattrapée** : un « ``` ``` » vide (1 cas sur 15) partait tel quel dans le chat ;
- **un point de terminaison en réveil** faisait planifier tout le tour par les règles (le repli du routeur était gardé
  pour le tour).

**Ce qui change** (le modèle décide toujours ; ce sont des faits et une exigence qui lui sont donnés, jamais des règles
appliquées par le harnais) :

- **Cahier des charges d'une page libre** (`codekit._FREE_DESIGN`, `_FRAME_FACTS`, `FREE_REF`, FR et EN à parité) :
  système de design en variables CSS avec `prefers-color-scheme`, contraste 4,5:1 dans les deux thèmes, police système
  et échelle fluide, structure d'un site (en-tête, ouverture, sections, pied de page), application qui s'ouvre sur un
  état utile, tableaux lisibles à 360 px ; et ce que fait le cadre d'aperçu : `alert` / `confirm` ne bloquent pas,
  `prompt` ne demande rien, `var()` n'existe qu'en CSS (`getComputedStyle` en JS), le temps se mesure avec
  `performance.now()`, l'année vient de `new Date()`, un canvas prend la taille de son conteneur × devicePixelRatio,
  le glisser-déposer a une voie clavier. La réflexion commence par la liste des fonctions demandées.
- **Une seule règle pour les données** (`_FREE_RULES`, `models.CODE_ENV`) : une API se lit dans try/catch, avec sa
  réponse d'exemple embarquée et la note « Aperçu hors ligne : données d'exemple » ; jamais de donnée inventée présentée
  comme réelle. Une modification ou un « Corriger avec Bird » d'une page du 35B garde les faits de l'aperçu et
  l'entrée des API que le modèle a choisies (`kit.apis`, au plus `MAX_APIS` ; `codekit.edit_context`) ; jamais une
  lecture du code de la page pour en deviner d'autres, et les pages de Bird S 4B ne changent pas.
- **Réponse de qualité production** (`turn.CODE_FREE_SPEC`, même format de fichiers) : chaque fonction qui marche,
  états vides et erreurs, clair et sombre, puis 2 ou 3 phrases d'explication. Bird S 4B garde `SPEC["code"]` octet pour
  octet.
- **Le choix du modèle est gardé** (`canvas_web.pick_kit`) : un modèle de page choisi par le 35B lui est proposé, jamais
  imposé (`open` : une page qui écrit son propre design tourne sans kit.css) ; il est montré comme exemple dans le
  cahier des charges libre, sans le texte du kit (`_KIT`, kit.css) ; un repli des règles ne donne jamais de modèle
  (« pas de kit par défaut »), noté `forced_free` ; le journal `codekit` dit `brief` : free, offered ou kit. Si un modèle
  proposé aide ou gêne le 35B reste à mesurer : un bras d'évaluation (même demandes, `brief` offered contre free).
- **Échantillonnage de code** (`models.BIRD_35B.sampling["code"]` : température 0,6, top_p 0,95, top_k 20,
  presence_penalty 0 ; `Config.sampling_task`, posé par `turn.derive_agent` pour tout tour de code) : réflexion, réponse
  après coupure et suite.
- **Brouillon repris** (`reflexion.CLOSE_DRAFT`) : une réflexion coupée qui contenait déjà les fichiers est close sur
  « mon brouillon ci-dessus est la base » ; le modèle écrit toujours les fichiers finaux dans sa réponse. Seulement pour
  un modèle qui code librement (`free_code`) : Bird S 4B garde sa note habituelle.
- **Création sans fichier redemandée une fois** (`canvas_web.empty_answer_why`, `CODE_CREATE_RETRY_NOTE`), pour le 35B
  seulement (`canvas_web.free_coder`) : lue dans la structure de la réponse (bloc vide, appel d'outil, rien) ; une
  réponse en mots (une question de précision, une raison) est la décision du modèle et n'est jamais redemandée ; après
  un second échec, « La page n'a pas pu être générée — réessayez. » et une puce « Réessayer » qui renvoie la demande, ou,
  si elle est vide ou trop longue pour une puce, « Reprends ma demande et écris la page en entier. »
- **Repli passager du routeur** (`router.transient_fallback`) : seulement quand le point de terminaison n'était pas
  levé (réveil, arrêt, injoignable), jamais pour un délai ou une erreur serveur ; il est gardé de côté et devient le
  plan du tour dès que la branche du canevas est choisie dessus (`router.keep_transient`, `turn.derive_agent`).
- **Mesure honnête** : `code_eval.py` et `code_session_eval.py` envoient « auto » par défaut (`--reflexion off` rejoue
  l'ancienne mesure), notent le niveau qui a tourné et sa réflexion, comptent à part un cas jamais servi (`infra`) et
  refusent de comparer deux séries à des réglages différents (`--compare`) ; une référence écrite avant le champ
  `asked` se compare en le déclarant (`--assume-legacy auto`), jamais deviné. `code_check.cjs` ne compte plus un
  message d'erreur affiché comme un changement, sauf pour la sonde `invalid` où il est la fonction attendue, et lit
  l'affichage en lecture seule d'une calculatrice. Les faits de l'aperçu sont notés dans chaque page écrite
  (`code_eval.preview_facts`) et 12 cas d'incident, FR et EN, les mesurent (`--set facts`).

**Mesure.** Avant (`/api/chat` sans Mode Réflexion, 15 cas) : design moyen 2,47 sur 5, sombre 2/15, contraste AA 5/15,
pages créées 13/15 (un bloc vide, un réveil), fonctions 10/15. Avant à « auto » (6 cas) : design 2,5, sombre 0/6,
contraste AA 3/6, fonctions 3/6, 3 831 jetons écrits en médiane.
L'après, sur les mêmes cas à « auto », n'a pas pu tourner le 10/12/2026 : le point de terminaison de Bird 35B était en
pause (les 8 cas lancés sont notés `infra: endpoint_down` par le banc, rien n'est compté comme qualité). À lancer dès
qu'il répond :

    BIRD_BASE_URL=… BIRD_MODEL=bird-35b BIRD_SERVED_MODEL=bird-35b BIRD_API_KEY=… BIRD_RATE_LIMIT=0 \
      .venv/bin/python scripts/code_eval.py --frame http://127.0.0.1:9251/ --label after --compare <avant à auto>

Faits de l'aperçu (12 cas d'incident FR/EN, Bird 35B Fast, `docs/measures/code-35b-2026-12-10.md`) : 5/12 avant,
4/12 après, mais 9 cas sur 12 passent par le chat et non par le canevas de code dans les deux bras : le cahier des
charges ne les atteint pas. Le levier suivant est le choix du canevas par le routeur, à mesurer sur ce jeu.

Coût connu : le message d'une création libre passe de 2 993 à 5 803 caractères (environ 750 jetons de plus, sur un
contexte d'un million). Tests : `tests/test_code_turns.py`, `tests/test_code_eval.py`, `tests/js/code-check.test.mjs`.

**Reste** (non fait, à décider ou à mesurer d'abord) : le relais de données du cadre (un `fetch` vers une API du
catalogue servi par le garde d'egress de Bird : nouvelle sortie réseau, licence commerciale d'Open-Meteo à trancher) ;
une relecture du code par le modèle, validée par schéma, avant de livrer ; l'attente du réveil avant les appels de
décision (`wait_ready`) ; « auto » côté serveur pour un appel d'API sans Mode Réflexion.

## 25. Documents en plusieurs tours : le modèle ouvre, livre et garde (10/12/2026)

Mesure de départ : `scripts/docs_session_eval.py` sur Bird 35B, 9 sessions, 29 tours
(`docs/measures/docs-sessions-live-2026-12-10-baseline.json`) : 12 tours réussis, 17 tours restés dans le chat
(cours, CV, lettres écrits en texte), un export refusé (« aucun changement n'est nécessaire »), des sections
dupliquées sur un changement de ton, des emplacements du format (`<nombre>`, « chez . ») dans les livrables.

- **Un nouveau livrable décidé par le modèle** (`canvas_web.router_create`) : quand les règles ne voient rien,
  la décision `office` du routeur (document → canevas document, présentation → canevas présentation) ouvre le
  canevas. Même appel que celui du tour (mémorisé : aucune génération de plus). Restent dans le chat : un mail, un
  tableur (le fichier de `make_sheet`), une question, un « comment… », un texte court (« en 3 lignes »), un résumé
  ou une traduction de texte, un tour avec fichier joint. Le catalogue apprend le cours, le CV et la lettre.
- **« deliver »** (`catalog.CANVAS_CHOICES`, `birds/canvas/deliver.py`) : « Exporte-le en .docx » rend le fichier
  de la version affichée, sans rien réécrire. La page le fabrique (`canvas.js exportAs` : ses images, et un .docx
  ouvert depuis le fichier de la personne revient « patched »), la phrase et 2-3 suites viennent du harnais.
- **Une modification ne duplique plus** (`patch.fit`) : sur une demande qui n'ajoute rien, une section réécrite
  sous son propre titre remplace cette section, un sous-titre réécrit en section est refusé, et un `@replace` d'un
  repère inconnu est refusé au lieu d'être inséré.
- **Notes de l'orateur seules** : `@notes <repère>` puis le texte (canevas libre) ne touche que les notes ; un
  `@replace` garde les notes qu'il ne mentionne pas.
- **Tableur sur sa grille Excel** (modèle libre, `turn.FREE_SHEET_PATCH`) : lettres, numéros, titres en ligne 1 ;
  les cellules calculées s'écrivent en formules avec ces adresses, relues dans la convention du panneau. Bird S 4B
  garde `SHEET_PATCH` à l'octet près (`scripts/canvas_4b_fingerprint.py --check` : ok).
- **Montants** : une colonne dont le titre nomme sa devise (« Prévu (€) ») a ses chiffres au format `# ##0 "€"`.
- **Vérité** : un emplacement du format au milieu d'un champ fait tomber la phrase, la puce ou la cellule entière
  (jamais « chez . ») ; pas de graphique « des chiffres de la demande » sans chiffre ; une puissance, une énergie,
  une distance ou une masse sans source devient « à compléter » comme un montant.
- **Pas de recherche web sur une modification** que le routeur n'a pas demandée : une adresse qui n'en est pas une
  n'est plus racontée comme un « blocage de sécurité ».

Mesure : `docs/measures/docs-sessions-fixes-2026-12-10.md`.

**Reste** : modifier un .docx / .pptx joint en place depuis le chat (champ du routeur pour le fichier joint,
`officemap` branché, journal des versions côté page), modifications « tout le document » bloc par bloc, partie
`flow` (formes et flèches) et graphiques natifs pour les tableurs faits par Bird.

## 26. Présentations écrites en code PowerPoint natif par Bird 35B (11/12/2026)

Pourquoi : `make_slides` ne prend que des titres et des puces, et la disposition est devinée d'après la forme des
puces. Résultat : tous les decks se ressemblaient (13,2 / 32 sur la grille, `docs/measures/decks-native-2026-12-11.md`).
Avec ce chemin, Bird 35B **conçoit** le deck : il écrit un court script Python avec la bibliothèque de Bird, et le
harnais l'exécute, le rend, le contrôle et le livre.

- **La bibliothèque `birddeck`** (`birds/canvas/birddeck.py`, python-pptx et la bibliothèque standard seulement) :
  - une méthode par intention : `cover`, `section`, `bullets(…, message=)`, `big_number`, `kpis`, `two_columns`,
    `compare`, `table`, `image_text`, `timeline`, `steps`, `chart` (graphique natif et modifiable, avec son
    message), `quote` et `closing` ;
  - une trappe vers python-pptx : `custom(title)` renvoie une diapo placée sur la grille de Bird.
- **Jetons de design** :
  - les palettes de `tokens.py`, égales et vérifiées par un test ;
  - Arial, dont Liberation Sans est le jumeau métrique sur le runner : le rendu du runner est celui de PowerPoint ;
  - une échelle de tailles fixe, des marges de 0,6 pouce et un interligne exact.
- **Contrôles de la bibliothèque** : chaque texte est mesuré avant d'être posé ; trop long, il descend d'un pas sur
  l'échelle, jamais sous le plancher. Au-delà, la bibliothèque refuse avec une `DeckError` écrite pour le modèle
  (« slide 4 (timeline): 7 dates, 2 to 6 »). Elle refuse aussi les bouche-trous (« à préciser », « [X] ») et les
  images ou sources inconnues. Les notes de l'orateur sont écrites sur chaque diapo. Les sources et les crédits des
  images sont posés sur la diapo, puis repris sur une diapo finale.
- **Le tour** (`birds/harness/deckcode.py`, outil `make_deck`) :
  - le script est contrôlé (liste blanche : `birddeck`, `pptx` et des modules standard inoffensifs ; ni `open`, ni
    attribut dunder) ;
  - il s'exécute **sur le Bird Runner**, jamais sur le serveur de Bird, sans réseau. Le runner reçoit avec lui
    `birddeck.py`, `sources.json` et `images.json`, plus les images trouvées par les outils de Bird ;
  - le fichier produit est validé ;
  - il est rendu sur le runner par du code du harnais (`deckrender.py` : LibreOffice durci, puis `pdftoppm`).
- **Contrôles du rendu** (`deckrender.check`, sans modèle) :
  - encre hors de sa boîte ou hors de la diapo ;
  - textes superposés ;
  - texte sous le plancher ;
  - diapo vide ;
  - trois dispositions identiques de suite ;
  - deck sans visuel ;
  - deck trop court (sauf si la personne a donné un nombre de diapos) ;
  - chiffre de la demande absent du deck.

  La liste des défauts revient **une fois** au modèle, puis le deck est livré et ce qui reste est dit.
- **Ce que la personne voit** : les diapositives **telles que rendues** (aperçu v2, une image par diapo, clé par
  contenu) et le .pptx à télécharger.
- **Continuité** : le script et le manifeste sont rangés **dans** le .pptx (une partie XML personnalisée, que
  PowerPoint conserve). La note de contexte du tour suivant redonne le script au modèle. « Ajoute une diapo »,
  « plus sobre » ou « mets la 3 en premier » deviennent `make_deck(path=…, replace=[…])`. Le harnais refait la
  version suivante du même fichier (`…-v2.pptx`) et garde les précédentes.
  - La suite garde les **sources** du deck sous leurs numéros et ses **images** sous leurs identifiants, reprises
    du fichier lui-même avec leurs crédits ; les pages et images du nouveau tour viennent après.
  - Le script n'est repris que d'un deck **fait par Bird** (`bird_out`, `.bird_made`) et **inchangé depuis**
    (empreinte des parties du deck dans le manifeste). Un fichier joint par la personne n'est jamais lu comme un
    script, et un deck modifié par `edit_office_file` se modifie ensuite avec `edit_office_file` : son script
    effacerait la modification.
- **Ce que le fichier ne porte pas** (`deckcode.package_problems`) : aucune partie liée depuis l'extérieur (image
  distante ou chemin réseau ouvert à l'ouverture du fichier), aucun lien autre que web ou courriel, aucun objet,
  film ou son incorporé. Le contrôle du script refuse aussi `os`, `sys`, `environ`, `add_ole_object` et `add_movie`
  en attribut (`birddeck.os` passait).
- **Qui prend quel chemin** :
  - Bird 35B avec un runner configuré : `make_deck`. `make_slides` reste chargeable (`search_tools`) comme repli,
    mais n'est plus dans la liste visible, pour qu'un seul outil de deck soit en vue.
  - Bird S 4B, ou un déploiement sans runner : `make_slides` et la DSL du canevas, sans changement.
  - Interrupteur : `BIRD_DECK_NATIVE=0`.

Mesure avant / après : `docs/measures/decks-native-2026-12-11.md`.

## 27. Documents Word et classeurs Excel écrits en code natif par Bird 35B (12/12/2026)

Pourquoi : `make_document` versait des sections de texte dans un seul gabarit et `make_sheet` écrivait une grille
d'une feuille. Un CV, une lettre, un contrat et un rapport sortaient avec la même page (titre, intertitres,
paragraphes) ; un budget sortait sans hypothèses, sans graphique ni tableau Excel nommé
(`docs/measures/documents-native-2026-12-11.md`). Avec ce chemin, Bird 35B **conçoit** le fichier comme il conçoit un
deck (§ 26) : un court script Python sur la bibliothèque de Bird, que le harnais exécute, rend, contrôle et livre.

- **La bibliothèque `birddoc`** (`birds/canvas/birddoc.py`, python-docx, plus python-pptx pour écrire les
  graphiques) :
  - des styles Word réels : Titre, Sous-titre, Titre 1 à 3, Sommaire 1 et 2, Légende, une échelle de tailles fixe ;
    Arial, dont Liberation Sans est le jumeau métrique sur le runner ;
  - un genre de document par `kind`, chacun avec ses marges et sa mise en page :
    - `report` / `memo` : `cover` (bandeau sombre, accroche, faits), `toc` (sommaire avec numéros de page),
      `heading`, `para`, `bullets`, `kpis`, `table` (en-tête répété, zébrage, chiffres alignés, ligne de total,
      légende « Tableau n — »), `chart` (graphique Word **natif**, avec son classeur incorporé, modifiable), `callout`,
      `quote`, `image` ;
    - `letter` : expéditeur, destinataire, lieu et date, objet, formule d'appel, corps, politesse, signature, sur
      une page à la française ;
    - `cv` : bandeau, colonne latérale (compétences, langues), colonne principale (expériences, formation) ;
    - `contract` : parties (« ENTRE LES SOUSSIGNÉS »), articles numérotés « Article n — », signatures, paraphes en
      pied de page ;
  - en-tête (titre) et pied de page (« Page X sur Y » en champs Word) ;
  - les palettes des decks (`birddeck.THEMES`), égales et vérifiées par un test ;
  - **champs** : un fait sur la personne qui n'a pas été donné (nom, adresse, entreprise, dates) s'écrit
    `{{Nom de la société}}`. Il apparaît surligné « [Nom de la société] » et il est listé dans le manifeste. Il n'est
    jamais inventé ; au-delà de 30, la bibliothèque refuse. Un champ n'est jamais un chiffre : un chiffre clé fait
    d'un champ (« {{montant}} € »), un graphique dont une catégorie, une série, l'unité ou le titre est un champ, un
    tableau dont plus de la moitié des lignes sont nommées par des champs sont refusés (mesure du 12/12 : KPI vides,
    graphique « 12 / 18 {{unité}} » inventé, grilles de blancs). Le manifeste compte les champs (`field_uses`).
  - Contrôles : bouche-trous (« à compléter », « [X] »), niveau de titre sauté, tableau aux cellules vides, série de
    graphique non numérique, image ou source inconnue. Chaque problème revient **à la fois** dans une `DocError`
    écrite pour le modèle, avec le bloc et la correction.
- **La bibliothèque `birdsheet`** (`birds/canvas/birdsheet.py`, openpyxl) :
  - `inputs` : un onglet d'hypothèses, chaque valeur une cellule bleue nommée (nom Excel) que les formules lisent ;
  - `table` : un vrai tableau Excel (objet Table) dont les formules s'écrivent avec les noms de colonnes : `[Col]`
    pour la ligne, `[^Col]` pour la ligne du dessus, `Tableau[@Col]` pour la même ligne d'un autre tableau (même
    sur un autre onglet), `Tableau[Col]` pour une colonne entière, les noms d'hypothèses. Le harnais les traduit en
    références Excel à l'enregistrement. Une formule de tableau qui nomme une adresse (`=SUM(B2:E2)`, `=B3*taux`)
    est refusée, une fois par tableau : en mesure, ces adresses visaient la mauvaise ligne (charges à 0 € de janvier
    à mars, #VALUE! sur toute une trésorerie). Viennent avec : formats de nombre
    (€, %, entiers, dates), ligne de total en formules, mises en forme conditionnelles (négatif en rouge, barres,
    échelle), volets figés ;
  - `chart` : graphiques Excel natifs (colonnes, barres, courbes, aires, empilés, secteurs) ;
  - `kpis` : chiffres clés en formules sur une feuille de synthèse ;
  - mise en page d'impression (A4, ajusté à la largeur, pied de page avec le nom de l'onglet) ;
  - contrôles : nom inconnu dans une formule, parenthèses, nombre écrit en texte, colonne inconnue. Tout revient à
    la fois dans une `BookError`. Les écarts sans ambiguïté sont lus comme voulus et signalés (`warnings` du
    manifeste, repris par le contrôle du rendu) : `[taux]` pour l'hypothèse `taux`, une formule écrite sans `=`, une
    hypothèse jamais lue.
- **Le tour** (`birds/harness/doccode.py`, outils `make_word` et `make_excel`) :
  - le script est contrôlé : liste blanche avec la bibliothèque, python-docx ou openpyxl et des modules standard
    inoffensifs ; ni `open`, ni dunder, ni les attributs refusés par `deckcode` ;
  - il s'exécute **sur le Bird Runner**, jamais sur le serveur de Bird, sans réseau ;
  - le fichier est validé (`officecode.validate`), puis passé à `package_problems` : aucune partie liée de
    l'extérieur, aucun objet incorporé hors des graphiques ;
  - il est rendu sur le runner par du code du harnais (`birds/harness/docrender.py`) : LibreOffice durci, dans la
    langue de la personne (« 760 375 € » en français : la locale est écrite sous `/org.openoffice.Setup/L10N`, que
    LibreOffice lit), puis `pdftoppm` (pages en images) et `pdftotext` (texte par page). Un classeur est aussi
    **recalculé** par LibreOffice.
- **Contrôles du rendu** (`docrender.check_doc` / `check_book`, sans modèle) :
  - page vide ;
  - lettre de plus d'une page, CV de plus d'une page (ou une deuxième page presque vide), CV d'une page remplie à
    moins de 72 % (mesuré sur l'image : jusqu'où descend le contenu) ;
  - nombre de pages demandé non tenu ;
  - rapport long sans sommaire, sommaire dans un document de 3 pages ou moins, rapport trop maigre ;
  - trop de champs, ou un rapport qui est un formulaire à trous (plus d'un champ pour 12 mots) ;
  - chiffres de la demande absents ;
  - pour un classeur : **cellules en erreur après recalcul** (#DIV/0!, #NAME?…, avec la formule écrite), colonnes
    presque toutes à zéro (l'onglet d'hypothèses mis à part), graphiques demandés absents, écarts lus comme voulus.

  La liste revient **une fois** au modèle (**deux fois** quand des cellules sont en erreur après recalcul), puis le
  fichier est livré et ce qui reste est dit.
- **Pas de « c'est fait » sans fichier** : si le dernier `make_word` / `make_excel` du tour a échoué, qu'aucun n'a
  réussi après et qu'il reste des essais, la réponse est renvoyée une fois au modèle (`doccode.unfinished`, note
  `doccode:unfinished` dans `agent.py`) : il rappelle l'outil avec le script corrigé ou dit en une phrase que c'est
  impossible. En mesure, deux tours sur quinze annonçaient « J'ai fait le classeur » sans fichier.
- **Le sommaire** : chaque ligne porte un champ `PAGEREF` vers le signet de son titre. Le harnais lit sur le rendu la
  page de chaque titre et l'écrit dans le fichier : Word affiche les bons numéros dès l'ouverture et peut les mettre
  à jour.
- **Ce que la personne voit** : les **pages telles que rendues** (aperçu `document` v2 avec `pages` : une image par
  page, son texte en texte alternatif, le nom de l'onglet pour un classeur ; `previews.js` `docPreview`). Elle a
  aussi le .docx ou le .xlsx à télécharger et, avec `pdf=true`, le PDF rendu (rangé sous `bird_out/runner/`, pour
  que l'aperçu reste celui du fichier).
- **Continuité** : comme pour les decks, le script et le manifeste sont rangés **dans** le fichier (partie XML
  personnalisée reliée depuis la partie principale, que Word et Excel conservent). La note de contexte du tour
  suivant redonne le script. « Ajoute une section », « plus formel », « ajoute un onglet » deviennent
  `make_word(path=…, replace=[…])` ou `make_excel(path=…, …)`, et le harnais fait `…-v2.docx`. Le script n'est
  repris que d'un fichier **fait par Bird et inchangé depuis** (empreinte), jamais d'un fichier joint.
- **Qui prend quel chemin** :
  - Bird 35B avec un runner : `make_word` et `make_excel`. `make_document` et `make_sheet` restent chargeables par
    leur nom, comme replis : un seul outil par genre de fichier en vue. L'indice du tour, la recherche d'outils et le
    canevas pointent vers les nouveaux outils, et le contrôle « document demandé, pas fait » (`docturn`) les compte.
    Le canevas n'offre alors plus que `deck` et `code` (un CV y était parti en mesure, rendu en « RAPPORT » de
    4 pages).
  - Bird S 4B, ou un déploiement sans runner : `make_document`, `make_sheet` et le canevas, sans changement.
  - Interrupteur : `BIRD_DOCS_NATIVE=0`.

Mesure avant / après : `docs/measures/documents-native-2026-12-11.md`.
