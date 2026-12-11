# Présentations : pourquoi elles sont « templatées », et le passage au code natif (11/12/2026)

Question du propriétaire : « pourquoi les prez sont toujours aussi pourries et templatées, on devait faire évoluer ça
avec le code natif ppt ». Cette page donne l'**avant** mesuré (5 decks réels, rendus et regardés), les **causes lues
dans le code**, ce que le **Bird Runner** a déjà, et le **design** du chemin « deck écrit en code » pour Bird 35B.
L'« après » sera mesuré sur le même jeu, avec la même grille.

- Jeu fixe : `evals/decks_native/cases.json` (5 demandes FR, un tour chacune).
- Banc : `scripts/decks_native_live.py` (la vraie application, `/api/chat`, un Bird Runner local ; chaque .pptx est
  relu avec python-pptx puis rendu par LibreOffice sans interface, une PNG par diapositive).
- Captures : `docs/screenshots/decks-before-2026-12-11/` (`<id>-NN.png` par diapositive, `<id>-all.png` planche).
- Données : `decks-native-2026-12-11.json` (arguments exacts de `make_slides`, faits par diapositive, sondage
  python-pptx brut).
- Modèle : Bird 35B Fast (`bird-35b-fast`), un créneau partagé avec d'autres agents.

## Limites de la machine de mesure, dites telles quelles

- **Pas de web** : Wikipédia, Wikidata, la recherche et la recherche d'images sont refusées par le réseau de la
  machine. Pour la tour Eiffel, le résumé Wikipédia est servi depuis son enregistrement
  (`evals/office_edit/fixtures/encyclopedia_tour_eiffel.json`, comme `documents_journeys.py`) ; la suite de
  `lookup_entity` (Wikidata) échoue quand même, si bien qu'**aucun fait n'a atteint le modèle**. Faits et images
  sont donc sous-estimés ici par rapport à la production. La mise en page, elle, ne dépend pas du web : les causes
  ci-dessous ne dépendent pas de cette limite.
- **Deux demandes ont dû nommer le deck.** Formulées telles quelles, « Formation : les bases de la cybersécurité
  pour des employés » a donné un **.docx** (`make_document`) et « Compare l'énergie solaire et l'éolien pour une
  commune » une **question** (« De quelle commune parlez-vous… »). Elles ont été rejouées en « Fais une présentation
  … » (les deux réponses d'origine sont gardées dans le JSON).
- **Appels réels** : 8 tours de chat (5 + 3 rejoués) et 4 générations du sondage python-pptx brut. Rien d'autre.

## Avant : les 5 decks

| Deck | Secondes | Diapos | Mises en page des diapos de contenu | Puces (dont « à préciser », « à chiffrer »…) | Puces avec un chiffre | Images / graphiques / tableaux | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Tour Eiffel | 11,0 | 9 | 6 × rows | 24 (0) | 0 | 0 / 0 / 0 | 0 |
| Résultats PME | 19,1 | 10 | 6 × cards, 1 kpi | 22 (**10**) | 8 | 0 / 0 / 0 | 1 (auto) |
| Pitch covoiturage | 17,6 | 9 | 6 × cards | 18 (**5**, dont 3 « [à préciser] ») | 0 | 0 / 0 / 0 | 0 |
| Cybersécurité | 14,1 | 11 | 8 × cards | 24 (0) | 0 | 0 / 0 / 0 | 0 |
| Solaire / éolien | 12,0 | 9 | 2 × rows, 4 × cards | 20 (**16**) | 0 | 0 / 0 / 0 | 0 |
| **Total** | | **48** | **34 diapos de contenu, 3 dispositions (rows, cards, kpi)** | **108 (31, soit 29 %)** | **8** | **0 / 0 / 0** | **1** |

Les 5 decks ont **le même squelette** : couverture bleu nuit sans sous-titre (« 11 décembre 2026 · N diapositives »),
« Sommaire », 6 à 8 diapos de 3-4 puces de poids égal numérotées 01-02-03, « Merci — Questions et échanges ».
14 diapos sur 48 (29 %) sont ce squelette ajouté par le harnais.

Ce qu'on voit sur les captures (regardées une à une) :

- **Une seule idée de mise en page par deck.** Eiffel : 6 diapos identiques « 01 … 04 » sur filets. Cybersécurité :
  8 diapos « trois cartes 01 02 03 ». Le pitch ressemble au bilan d'une PME, qui ressemble à la formation.
- **La numérotation est l'élément le plus visible** (« 01 02 03 » bleu 28 pt) et ne veut rien dire : les points ne
  sont pas des étapes.
- **Pas d'élément dominant.** « CA du trimestre : 2,4 M€ » est écrit en 28 pt comme « Base de comparaison à
  préciser » (`pme-03.png`) ; le seul grand chiffre est sur la dernière diapo, avec « 2027 » pris pour un KPI.
- **Le bas de chaque diapo de cartes est vide** (35-45 % de la hauteur), le haut est rempli de titre et de filets.
- **Du remplissage à la place du contenu** : « Objectif : [à préciser] », « Financement : [à préciser] »,
  « Production attendue à préciser pour chaque énergie ». Une comparaison solaire / éolien sans un seul tableau, un
  seul chiffre, ni face-à-face.
- **Taille du corps qui saute d'une diapo à l'autre** : 20 pt puis 28 pt puis 20 pt (cybersécurité, énergie),
  ajustée à la longueur des puces de chaque diapo.
- Ce qui est **bon** et doit rester : vrais titres (plan, lecteurs d'écran), vraies zones de texte éditables,
  aucune forme hors de la diapositive, aucun texte coupé, palette tenue.

## La grille (fixe pour avant / après)

Chaque critère de 0 à 4, lu sur les PNG et sur le fichier relu par python-pptx. Total sur 32.

| Critère | 0 | 2 | 4 |
| --- | --- | --- | --- |
| Variété des mises en page | une seule pour tout le contenu | 3 | ≥ 6, chacune adaptée à son contenu (titre, grand chiffre, 2 colonnes, image + texte, frise, comparaison, graphique + message, citation) |
| Densité du texte | murs (> 70 mots) ou diapos creuses (< 10 mots) | 12-45 mots mais listes de puces parallèles sans message | 12-45 mots, ≤ 4 lignes parallèles, une phrase-message par diapo |
| Hiérarchie | tout au même poids | titre > corps | un élément dominant par diapo (chiffre, message, visuel), lecture en 3 s |
| Éléments visuels | aucun | ≤ 1 diapo sur 4 avec image, graphique, tableau ou schéma | ≥ 1 diapo sur 2, chacun porteur de sens |
| Éditabilité, prêt à présenter | images de texte, titres absents | zones de texte et titres réels, sans notes | + graphiques natifs, tableaux natifs, notes de l'orateur sur chaque diapo |
| Faits sourcés | aucun fait concret, ou remplissage « à préciser » | faits de la demande présents, sans source | faits concrets (dates, chiffres, noms) de la demande ou des outils, sources sur la diapo et en fin de deck, crédits d'images |
| Débordement, équilibre | texte coupé ou hors diapo | rien de coupé, mais diapos à moitié vides | rien de coupé, rien qui se chevauche, espace réparti |
| Cohérence | palettes ou polices mélangées | palette tenue, corps qui saute | palette, échelle typographique et marges identiques partout |

| Deck | Variété | Densité | Hiérarchie | Visuels | Éditabilité | Faits | Débordement | Cohérence | **Total /32** |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Tour Eiffel | 0 | 2 | 1 | 0 | 3 | 0 | 3 | 4 | **13** |
| Résultats PME | 1 | 1 | 1 | 1 | 3 | 1 | 3 | 3 | **14** |
| Pitch covoiturage | 0 | 2 | 1 | 0 | 3 | 0 | 3 | 4 | **13** |
| Cybersécurité | 0 | 2 | 1 | 0 | 3 | 1 | 3 | 3 | **13** |
| Solaire / éolien | 1 | 2 | 1 | 0 | 3 | 0 | 3 | 3 | **13** |
| **Moyenne** | **0,4** | **1,8** | **1,0** | **0,2** | **3,0** | **0,4** | **3,0** | **3,4** | **13,2** |

Le gabarit tient ce qu'un gabarit sait tenir (éditabilité, rien de coupé, cohérence : 9,4 / 12) et rien de ce qui
fait une présentation (variété, hiérarchie, visuels, faits : 2,0 / 16). Objectif de l'« après » : ≥ 24 / 32, aucun
critère sous 2, sans perdre les trois critères tenus.

## Pourquoi : ce qui impose le look « templaté », dans le code

1. **Le modèle ne peut pas dire autre chose que des puces.** Le schéma de `make_slides` (`birds/tools.py`, l. 80-97)
   est `{title, slides: [{title, bullets[]}]}` ; `guard.py` ajoute `notes` et `subtitle`, `agentfirst.DECK_OPTIONS`
   `theme` / `accent` / `total`. Aucun champ pour une mise en page, un grand chiffre, une comparaison, une image, un
   graphique, une citation. Le modèle n'a rien à décider sur le design : dans les 5 decks, **aucun** champ autre que
   `title` et `bullets` n'est rempli.
2. **La mise en page est devinée sur la forme des puces.** `office.render_kind` / `layout_of`
   (`birds/harness/office.py`, l. 367-380 et 568-584) : 2-3 puces de ≤ 90 caractères → `cards`, sinon `rows`
   ou `list`, 1-4 puces courtes avec chiffre → `kpi`. Le modèle écrit toutes ses diapos de la même façon, donc toutes
   les diapos ont la même mise en page : 3 dispositions pour 34 diapos de contenu.
3. **La consigne demande des puces uniformes.** `agentfirst.SLIDES_NEW` : « 6 to 10 content slides … write every
   slide with 3 to 5 bullets ». `deckcheck` (`MIN_CONTENT = 6`) refuse un deck plus court : Eiffel (premier essai,
   sans faits) et PME ont été renvoyés « 4 content slides » ; faute de faits, le modèle **remplit** avec « à
   préciser » (31 puces sur 108). `deckcheck.holder` ne reconnaît un bouche-trou que s'il occupe toute la puce :
   « Objectif : [à préciser] » passe.
4. **Le squelette est ajouté par le constructeur.** `office_plan.expand_deck` (l. 422-430) ajoute « Sommaire » et
   « Merci / Questions et échanges » dès 4 diapos ; `office_deck._build` dessine la même couverture, le même
   pied de page « titre · n / N », le même filet sous le titre, pour tous les sujets.
5. **Images et graphiques ne viennent que de ce que la recherche a déjà vu.** `files.file_media` (l. 456) : images
   jointes, au plus 3 images que l'étape de recherche a rencontrées, graphiques déjà tracés dans le tour avec des
   chiffres sourcés. Le deck ne cherche ni image ni graphique pour lui-même : CA, marge et croissance donnés par
   la personne ne deviennent pas un graphique.
6. **Taille ajustée par diapo** (`_fit_size`, `_group_context`) : la cohérence de l'échelle typographique se perd
   dès qu'une diapo a des puces plus longues.
7. **Le chemin « documents écrits en code » existe mais n'est pas branché sur les nouveaux decks.**
   `birds/canvas/officecode.py` (§ 22 de `docs/CANVAS.md`) : le modèle écrit un script python-pptx, contrôlé
   (`check_code`), exécuté sur le runner, fichier validé, une erreur renvoyée une fois. Il ne sert qu'aux fichiers
   joints (`officetools.script`, outil `run_office_script`). Le canevas DSL (21 mises en page, `layouts.pick`) n'a
   pas été choisi par le 35B dans ces 5 tours : `make_slides` à chaque fois.

## Sondage : python-pptx brut, sans aide (2 demandes, `officecode.make`, runner local)

Pour choisir entre « python-pptx seul avec un guide » et « une bibliothèque Bird au-dessus de python-pptx », les
demandes PME et Eiffel ont été passées au chemin `officecode.make` d'aujourd'hui (consigne libre, une correction).

| Demande | Fichier | Essais | Script | Ce qui a cassé |
| --- | --- | --- | --- | --- |
| PME | **non** | 2 | 149 lignes, 5 464 caractères, 16,5 s par génération | `table.cell(i, 0)` hors du tableau (4 lignes créées, 5 écrites) |
| Tour Eiffel | **non** | 2 | 49 lignes | `add_picture("eiffel_tower.jpg")` : image inventée, absente ; enregistré sous `tour_eiffel.pptx`, pas `out.pptx` |

**0 / 2 fichiers.** Les deux corrections ont renvoyé **exactement** le même script (5 464 et 1 407 caractères deux
fois) : le tour de correction ne corrige pas quand l'erreur est une trace python-pptx brute. Le script PME, lu : le
gabarit nu (`slide_layouts[1]`, titre noir sur blanc), 24 couleurs et tailles écrites à la main. Même constat que le
10/12 (`office-files-live-2026-12-10.md`, « Ce qui reste ») : sans aide, gabarit nu, couleurs au hasard, contraste
sous 4,5:1.

## Ce que le Bird Runner a déjà (lu dans `deploy/runner/`, sans y toucher)

- **python-pptx, python-docx, openpyxl, matplotlib, Pillow, numpy, pandas, pymupdf, pdf2image** (pip, Dockerfile).
- **LibreOffice Impress / Writer / Calc** et **poppler-utils** (`pdftoppm`) : le rendu PPTX → PDF → PNG se fait
  sur le runner, avec le programme déjà écrit et durci par le harnais (`filejobs.py`, `office_to_pdf` : profil
  sans macro, `HOME` dans le dossier de travail) puis pymupdf ou `pdftoppm`. **Aucun redéploiement nécessaire.**
- **Un module posé dans le dossier de la session est importable** (`runner.py`, `_LAUNCH` : `sys.path += [cwd]`,
  après les bibliothèques de l'image) : le harnais peut déposer `birddeck.py` avec `runner.put_file` avant chaque
  exécution. Aucun redéploiement non plus.
- **Polices** : `fonts-dejavu-core`, `fonts-liberation` seulement. **Pas de Carlito** : un deck en Calibri est
  rendu sur le runner avec une police de substitution aux métriques différentes, donc le contrôle de débordement
  y serait faux. Liberation Sans est la jumelle métrique d'**Arial** : un deck en Arial se rend sur le runner comme
  dans PowerPoint. (Cette machine-ci a Carlito, d'où des rendus « avant » fidèles à Calibri.)
- Limites d'une exécution : 60 s par script (`officecode.RUN_SECONDS`), 1 Go de mémoire, pas de réseau.

## Design : un deck écrit en code natif par Bird 35B

### Le choix : une petite bibliothèque Bird au-dessus de python-pptx, avec une trappe vers python-pptx

Preuves : python-pptx brut = 0 / 2 fichiers, corrections inopérantes, 150 lignes pour un deck sans design ; le
look vient du gabarit nu. Un 35B est fiable quand l'API est courte, nommée par intention et qu'une erreur dit quoi
changer. La bibliothèque `birddeck` (un seul fichier, python-pptx et stdlib seulement, ~900 lignes, testée dans le
dépôt) donne :

```python
from birddeck import Deck
d = Deck("La tour Eiffel", subtitle="330 m de fer puddlé, devenus le symbole de Paris", theme="bird")
d.source(1, "Wikipédia — Tour Eiffel", "https://fr.wikipedia.org/wiki/Tour_Eiffel")   # ids de sources.json seulement
d.cover(image="img1")                                   # ids de images.json seulement (crédit posé tout seul)
d.big_number("330 m", "de hauteur avec antennes", context="324 m à l'origine", source=1, notes="…")
d.timeline("Deux ans de chantier", [("1887", "Premières fondations"), ("1889", "Inauguration")], source=1)
d.image_text("Une dentelle de fer", image="img2", text="18 038 pièces…", side="right")
d.compare("Solaire ou éolien ?", ["Solaire", "Éolien"], [("Coût", "…", "…"), ("Emprise", "…", "…")])
d.chart("Un CA en hausse de 12 %", "bar", ["T1", "T2"], {"CA (M€)": [2.1, 2.4]}, message="+12 %")  # graphique natif
d.kpis(…), d.two_columns(…), d.quote(…), d.steps(…), d.section(…), d.bullets(…, message="…")
d.closing("Ce qu'il faut retenir", ["…", "…"], call="…")
s = d.custom("Schéma") ; s.shapes…                      # la trappe : python-pptx pur, sur la grille et le thème
d.save()                                                # out.pptx + deck.json (manifeste)
```

- **Jetons de design, pas de chiffres magiques** : palette et thèmes exportés de `birds/canvas/tokens.py` (même
  source que les decks d'aujourd'hui, contraste AA déjà vérifié), échelle typographique fixe (44 / 32 / 24 / 18 /
  14), grille 12 colonnes, marges 0,6 pouce, police **Arial** (rendu runner = PowerPoint).
- **Le texte est mesuré** (métriques Liberation Sans avec Pillow) : un texte trop long descend d'un cran dans
  l'échelle, jamais sous le plancher ; au-delà, `DeckError("diapo 4 (timeline) : 7 étapes, 5 au plus — fusionne ou
  coupe en deux diapos")`. Les erreurs sont écrites pour le modèle, avec le numéro de diapo et la correction, en
  remplacement des traces python-pptx qui ne se corrigent pas.
- **Garde-fous de contenu dans la bibliothèque** : 5 puces au plus, 12 mots par puce, bouche-trous refusés
  (« à préciser », « [ … ] », « TBD »), image ou source inconnue refusée (fini `eiffel_tower.jpg`).
- **Notes de l'orateur** : paramètre de chaque méthode ; une diapo sans notes en reçoit de la bibliothèque à partir
  de son contenu et de ses sources (comme `auto_notes`).
- **Manifeste `deck.json`** : par diapo, sa disposition, la boîte et la taille de chaque texte, l'ajustement mesuré,
  images et crédits, sources citées. C'est lui que lisent le contrôle, l'aperçu et les tours suivants.
- **`check_code`** : seule `birddeck` s'ajoute à `ALLOWED` ; le reste du contrôle ne change pas.

### Un tour de deck (35B, runner configuré)

1. **Recherche** avec les outils de Bird (encyclopédie, web, statistiques, images libres ou générées par l'outil
   d'images de Bird) ; le harnais écrit dans le dossier de la session `sources.json` (numéro, titre, URL) et
   `images.json` + `img1.jpg…` (fichiers déjà récupérés par le garde d'egress, licence vérifiée, crédit). Le script
   n'a pas de réseau et ne voit que ces fichiers.
2. **Un appel structuré** : le modèle écrit le script `birddeck` (une diapo = 1 à 6 lignes ; 10 diapos ≈ 60-120
   lignes, environ 3 fois moins que le script brut du sondage pour bien plus de design).
3. **Contrôle, exécution, validation** : `check_code`, runner, `officecode.validate`.
4. **Rendu et auto-contrôle** (programme du harnais sur le runner, jamais du modèle) : `office_to_pdf` puis PNG
   960 px par diapo. Défauts détectés sans modèle : texte hors de sa boîte ou de la diapo (encre du PNG hors des
   boîtes du manifeste), boîtes qui se chevauchent, diapo vide ou à moitié vide, corps sous le plancher, même
   disposition trois fois de suite, deck sans visuel, chiffre de la demande absent. **Une** correction : le modèle
   reçoit la liste (numéro de diapo, défaut, correction attendue) et son script, rend le script corrigé. Puis le
   fichier est livré avec ce qui reste dit dans la réponse. Étape suivante, mesurée à part : le 35B multimodal
   regarde la planche des PNG.
5. **Livraison** : la fiche deck montre les vignettes PNG réelles (servies par Bird, aucune requête tierce), le
   fichier .pptx, le nombre de dispositions, les sources et crédits, 2-3 suites cliquables.

### Continuité

Le script est la **source** du deck (`Made.code`), gardé avec chaque version (`deck.py` v1, v2…). Chaque appel de
méthode est une diapo numérotée dans le manifeste. Tour suivant (« raccourcis la diapo 4 », « ajoute un
graphique ») : le modèle reçoit le script et le plan du manifeste, rend des remplacements ciblés (ou le script
entier s'il est court), le harnais relance, rend, contrôle : **version suivante du même deck**, vignettes à jour,
« Annuler » et l'historique. Un .pptx joint ou un deck sans script garde `edit_office_file` (lot « documents en
plusieurs tours », non modifié ici).

### Qui prend quel chemin

- **Bird 35B, runner configuré** : nouveau deck → outil `write_deck` (une entrée de catalogue, des exemples
  d'entraînement générés et exécutés par le harnais, des cas d'évaluation) ; le modèle choisit l'outil, aucune
  règle écrite ne l'y envoie.
- **Bird S 4B, ou runner indisponible** : `make_slides` et la DSL du canevas, inchangés (repli mesuré).
- Les deux chemins partagent `tokens.py` : un deck 4B et un deck 35B ont la même identité Bird.

### Fichiers prévus (nouveaux, pour ne pas croiser les autres lots)

`birds/canvas/birddeck.py` (la bibliothèque, déposée sur le runner à chaque exécution), `birds/harness/deckcode.py`
(le tour : dossier, script, rendu, contrôle, correction), `birds/harness/deckrender.py` (PNG et défauts visuels),
`tests/test_birddeck.py` (chaque disposition se construit, se rouvre, se rend sans débordement ; textes longs,
bouche-trous, images inconnues refusés avec leur message), `tests/test_deckcode.py` (runner local réel). Modifications
courtes et délimitées : `officecode.ALLOWED` (+ `birddeck`), l'entrée du catalogue, la description de l'outil dans
`agentfirst.py`.

### Mesure de l'« après »

Les mêmes 5 demandes, le même banc (`scripts/decks_native_live.py --label after`), la même grille, les PNG dans
`docs/screenshots/decks-after-2026-12-11/` ; banc des déclenchements à 38 565 / 38 565 ; temps et jetons par deck
notés à côté de ceux d'avant (11-19 s, 0,6-1,1 k jetons écrits).

## Après : `make_deck` construit, branché et mesuré (11/12/2026, soir)

### Ce qui est livré

- **`birds/canvas/birddeck.py`**, la bibliothèque. Elle est déposée sur le runner à chaque exécution et chargée par
  une en-tête du harnais : rien n'est redéployé et `deploy/runner/` n'a pas été modifié.
  - Ses 15 dispositions sont décrites dans `docs/CANVAS.md` § 26.
  - Retouches de design après rendu et lecture des PNG :
    - le style de forme par défaut est retiré, ce qui supprime l'ombre sous chaque carte dans LibreOffice ;
    - l'interligne est exact, donc la hauteur mesurée est celle rendue (sur une couverture de 2 lignes, le
      sous-titre touchait le titre) ;
    - la couverture est un bloc centré ; une bande d'accent remplace l'image quand il n'y en a pas ;
    - les points, les indicateurs, la frise et les étapes sont centrés verticalement et plus grands (texte des
      étapes à 20 pt au lieu de 15 pt en gris) ;
    - le format des étiquettes de graphique dépend des valeurs (« 3 », jamais « 3. ») ;
    - « Photo : Photo : » ne se répète plus.
- **`birds/harness/deckcode.py`**, le tour : le guide, le contrôle du script, l'exécution sur le runner, le rendu, le
  contrôle et une seule correction, la livraison, et la continuité par la version suivante du même fichier.
  - Le contrôle a sa propre liste blanche ; `officecode.py` n'a pas été modifié.
  - Le guide (description de l'outil) demande au modèle :
    - de raconter une histoire, avec des titres-assertions ;
    - de choisir la disposition selon le contenu, et de mettre au plus un tiers de diapos à puces ;
    - de faire 7 à 12 diapos ;
    - d'utiliser les faits de la demande, des outils ou des connaissances sûres, jamais un chiffre inventé sur
      l'entreprise de la personne ;
    - pour une partie sans détails, de faire une diapo « questions à trancher ».
  - Un script entouré de ```` ``` ```` est accepté.
- **`birds/harness/deckrender.py`**, les contrôles sans modèle, plus deux ajouts :
  - un deck de moins de 5 diapos de contenu est signalé, sauf si la personne a donné un nombre de diapos ;
  - l'aperçu prend une clé par contenu : la page met les images en cache par clé, et la version 2 d'un deck aurait
    affiché les diapos de la version 1.
- **Branchement**, dans des fichiers partagés, avec des changements courts et délimités :
  - `agentfirst.split(deck=)` : quand `make_deck` est offert, `make_slides` n'est plus en vue, mais reste
    chargeable ;
  - `_search` : une recherche « présentation » renvoie vers `make_deck` ;
  - l'index de `search_tools` présente `make_slides` comme repli ;
  - la description de `create_in_canvas` renvoie un nouveau deck vers `make_deck` ;
  - dans `agent.py`, `deck_on` est calculé avant `split`.
- **Le 4B et les déploiements sans runner** ne changent pas : `make_slides` et la DSL. Interrupteur :
  `BIRD_DECK_NATIVE=0`.

### Tests

- `tests/test_birddeck.py` : 17 tests, dont 3 nouveaux refus (étiquette vide de sens, item répété, tableau de
  « — »), le contrôle des panneaux sans ombre, le format des étiquettes et le bloc de couverture.
- `tests/test_deckcode.py` : 14 tests, sur un runner local réel avec LibreOffice :
  - script → .pptx rendu → rouvert avec python-pptx (titres, graphique natif, aperçu rendu) ;
  - continuité : `replace` crée la version 2 du même deck, l'ordre des diapos est changé et la version 1 est
    gardée ;
  - défauts renvoyés une seule fois ;
  - erreurs de la bibliothèque renvoyées avec la diapo concernée ;
  - deck trop court ;
  - `split` ;
  - recherche « présentation ».
- `tests/test_officecode.py` : inchangé, vert.
- Banc des déclenchements : 38 565 / 38 565 (voir plus bas).

### Mesures live

Elles portent sur les 5 mêmes demandes, avec `scripts/decks_native_live.py` et le 35B rapide sur le créneau
partagé. Il y a eu **2 passes, soit 10 tours de chat** : le plafond de 2 passes par demande est atteint. Le web est
toujours coupé ici : aucune image et aucune source n'arrivent, donc « visuels » et « faits sourcés » restent
sous-estimés, comme avant.

**Passe « after1 », avec la bibliothèque et le guide d'origine :**

| Deck | Résultat |
|---|---|
| Eiffel | 4 diapos |
| PME | aucun deck |
| Pitch | réponse texte pleine de [X] |
| Cyber | 6 diapos, dont 4 à puces de suite |
| Énergie | 4 diapos |

Trois causes, toutes corrigées avant « after2 » :

- **Rendu jamais fait.** Le dossier du runner de banc était sous le dépôt, et LibreOffice n'y enregistrait pas le
  PDF. Dans ce cas, les contrôles ne tournaient pas non plus. Corrections :
  - le banc utilise maintenant un dossier temporaire en 0755, comme les tests ;
  - les contrôles tournent même sans rendu.
- **Decks esquisses.** Le guide disait « pas de fait, pas de diapo » ; il dit maintenant « connaissances sûres
  permises », 7 à 12 diapos, et le défaut « deck trop court » existe.
- **PME passée par `make_slides`**, alors que les deux outils étaient en vue : d'où `split(deck=)`.

**Passe « after2 » :**

| Deck | Chemin | Diapos / dispositions | Temps | Jetons (entrée / sortie) | Note /32 (avant) |
|---|---|---|---|---|---|
| Tour Eiffel | make_deck, 1 appel | 7 / 7 | 46,6 s | 30,7 k / 0,56 k | **24** (13) |
| PME | make_deck, 3 appels (1 défaut et 1 erreur corrigés) | 7 / 7, 1 graphique et 1 tableau natifs | 75,6 s | 48,8 k / 1,38 k | **23** (14) |
| Cybersécurité | make_deck, 2 appels | 7 / 5 | 142,3 s | 55,3 k / 1,28 k | **21** (13) |
| Pitch covoiturage | `search_tools` « presentation », puis make_slides | 11 / gabarit | 43,3 s | 42,9 k / 1,27 k | 11 (13) |
| Solaire / éolien | `search_tools` « présentation », puis make_slides | 12 / gabarit | 44,5 s | 32,4 k / 0,87 k | 13 (13) |

Détail des notes, dans l'ordre de la grille (variété, densité, hiérarchie, visuels, éditabilité, faits,
débordement, cohérence) :

| Deck | Variété | Densité | Hiérarchie | Visuels | Éditabilité | Faits | Débordement | Cohérence |
|---|---|---|---|---|---|---|---|---|
| Eiffel | 3 | 4 | 3 | 2 | 4 | 1 | 3 | 4 |
| PME | 3 | 2 | 3 | 3 | 4 | 1 | 3 | 4 |
| Cyber | 2 | 3 | 2 | 2 | 4 | 1 | 3 | 4 |
| Pitch | 0 | 2 | 1 | 0 | 2 | 0 | 3 | 3 |
| Énergie | 0 | 2 | 1 | 0 | 2 | 0 | 3 | 3 |

Pitch et Énergie n'ont aucune note dans le .pptx, d'où 2 en éditabilité.

Lecture des 3 decks `make_deck`, diapo par diapo :

- **Moyenne de 22,7 / 32, contre 13,3 avant** pour les mêmes demandes.
  - Variété : 2,7 contre 0,3.
  - Hiérarchie : 2,7 contre 1.
  - Visuels : 2,3 contre 0,3.
  - Éditabilité, notes comprises : 4 contre 3. Les notes sont sur chaque diapo, contre 1 sur 48 avant.
  - Rien n'est rogné et aucune forme ne sort de la diapo.
- **Faits sourcés à 1**, sans changement : sans web ici, aucune source n'est arrivée.
- **Une erreur factuelle** : Eiffel « 18 038 t de fer puddlé », alors que 18 038 est le nombre de pièces. C'est le
  risque des connaissances non sourcées. En production, l'encyclopédie et le web arrivent avant le script.
- **Le PME garde 3 diapos de remplissage** : tableau « — / 18 % », frise « T1 / Objectif » et étapes
  « Étape 1 / Objectif 2027 » deux fois. D'où les nouveaux refus de la bibliothèque (étiquette vide de sens, item
  répété, tableau surtout vide) et la consigne « questions à trancher ».
  - **Rejoué hors ligne** sur le script réel du modèle : il est maintenant refusé, avec 5 lignes qui nomment les
    diapos 4, 5 et 6.
  - Les scripts Eiffel et Cyber passent sans changement.
- **2 decks sur 5 n'ont pas pris `make_deck`.** Le modèle a cherché « présentation » dans `search_tools`, qui
  chargeait `make_slides`. Correction : `_search` et l'index renvoient vers `make_deck`, et `make_slides` ne se
  charge que par son nom exact. Cette correction est **testée, pas encore mesurée en live**, faute de passe
  restante.

**Cible non atteinte.** La cible était 24 / 32 sans critère sous 2 ; seul Eiffel atteint 24, et les faits restent
à 1 partout faute de web.

**À mesurer ensuite**, une passe sur les 5 demandes avec ce code :

- le choix de l'outil pour Pitch et Énergie ;
- les refus de remplissage sur PME ;
- si possible, une machine avec le web, pour les sources et les images.

### Captures

Elles sont dans `docs/screenshots/decks-after-2026-12-11/`, issues de la passe « after2 » : 44 diapos en PNG
1280 px et 5 planches `*-all.png`. Chaque diapo a été regardée.

### Banc des déclenchements

38 565 / 38 565, avant et après les changements de routage (`split` et `_search`).

## Porte avant production (11/12/2026, nuit) : verdict **NON**

Relecture des captures avant / après, contrôle de sécurité, des autres chemins et des tests, puis **une passe live
de 3 tours** (Pitch, PME, Énergie : `scripts/decks_native_live.py --label gate --only pitch,energie,pme`), pour
mesurer la correction du choix d'outil restée sans mesure.

### Les captures, deck par deck (avant → after2)

- **Eiffel** : la mise en page est nettement meilleure (7 dispositions au lieu d'une, grands chiffres, frise, notes).
  Mais le deck porte **3 chiffres faux** : « 324 m, hauteur en 1889 » (312 m en réalité, recopié de l'exemple faux du
  guide de l'outil), « 18 038 t de fer puddlé » (18 038 pièces) et « 324 m sans l'antenne ». L'avant n'avait aucun
  chiffre, donc aucun chiffre faux.
- **PME** : les 3 premières diapos sont nettement meilleures (indicateurs, graphique natif avec son message). Les 3
  suivantes sont du remplissage (tableau de « — », frise « T1 / Objectif », étapes « Étape 1 / Objectif 2027 »),
  aussi creuses que les « à préciser » de l'avant. Dans l'aperçu, les étiquettes du graphique s'affichent en « 2.14
  M€ » (LibreOffice du runner en anglais ; PowerPoint en français affiche « 2,14 »), et 2,14 est un chiffre calculé
  (2,4 / 1,12), non donné par la personne. Verdict : meilleur, pas nettement.
- **Cybersécurité** : plus varié (étapes, deux colonnes), mais 3 diapos de contenu sur 5 sont des puces (le guide
  dit au plus un tiers), et moins de contenu que l'avant (5 diapos de contenu au lieu de 8). Verdict : différent,
  un peu meilleur, plus maigre.
- **Pitch** (passé par `make_slides`) : moins bon que l'avant. Le contenu est **en anglais** dans un deck français,
  avec des « [area to fill in] » / « [next step to fill in] » que le contrôle du gabarit a laissés passer.
- **Énergie** (passé par `make_slides`) : le même gabarit qu'avant.

### Passe live « gate » (3 tours, créneau partagé, sans web)

| Deck | Outils | Résultat | Temps | Jetons entrée / sortie |
|---|---|---|---|---|
| PME | `make_deck` × 4 refusés, puis 1 appel refusé par la limite de 4 essais | **aucun fichier** : « Je n'ai pas pu produire les diapositives » | 42,8 s | 102,9k / 2,5k |
| Pitch | `make_deck` × 4 refusés, puis limite, puis `make_document` | **un .docx** de 5 sections « à préciser », pas de deck | 28,6 s | 59,5k / 1,4k |
| Énergie | `web_search` (coupé), `make_deck` × 4 (le 4e livré) | 5 diapos, dont 3 de contenu, aucun chiffre | 27,8 s | 67,6k / 1,4k |

- **Le choix d'outil est corrigé** : 3 tours sur 3 vont à `make_deck` (2 sur 5 en after2).
- **La livraison régresse** : 1 deck sur 3, contre 5 fichiers de deck sur 5 en after2. Sans faits, le modèle écrit
  des bouche-trous (« À définir », « à préciser », « À compléter ») ; la bibliothèque les refuse, à raison ; le
  défaut « moins de 5 diapos de contenu » le pousse à rallonger avec d'autres bouche-trous ; les 4 essais sont
  épuisés. C'est le même engrenage que la cause 3 de l'avant (« faute de faits, le modèle remplit »), qui finit ici
  sans fichier.
- **Facteur mêlé** : le lot « agent face à Qwen Code » a ajouté entre-temps à la méthode de l'agent, à chaque tour :
  « Un chiffre, une date ou une source qu'aucun résultat d'outil n'a donnés n'entrent ni dans ta réponse ni dans un
  livrable ». Le guide de `make_deck` dit l'inverse (« connaissances sûres permises »). Les deux partiront ensemble :
  c'est l'ensemble qu'il faut mesurer et accorder.
- Capture regardée : `docs/screenshots/decks-gate-2026-12-11/energie-all.png` (deck correct mais maigre : diapos à
  moitié vides, aucun chiffre).

### Mesure biaisée par le guide

Les exemples du guide de l'outil reprennent le contenu de 4 des 5 cas d'évaluation : « 2,4 M€ / 18 % / +12 % »
(PME), « Solaire / Éolien » (Énergie), « 330 m … 1889 » (Eiffel), « Vérifier l'adresse de l'expéditeur » (Cyber).
Les notes « après » sont donc surestimées. Il faut des exemples neutres et un jeu de cas tenu à part.

### Défauts corrigés pendant la porte (testés, `tests/test_deckcode_gate.py`, 7 tests)

1. **Injection par un fichier joint** : la note de contexte et `make_deck(path=…)` reprenaient le « script » de
   n'importe quel .pptx, y compris un fichier joint par la personne et écrit par un tiers. Ce texte entrait dans le
   contexte du modèle sans marque de contenu extérieur, et pouvait être exécuté. Désormais, le script n'est repris
   que d'un deck fait par Bird (`bird_out`, `.bird_made`).
2. **Continuité cassée après `edit_office_file`** : la partie du script survit à une modification par
   `edit_office_file` (vérifié). Le tour suivant refaisait le deck depuis l'ancien script et **effaçait sans le dire**
   la modification. Le manifeste porte maintenant l'empreinte des parties du deck : un deck modifié depuis n'est
   plus repris par `make_deck`. L'empreinte est stable quand python-pptx réenregistre le fichier sans le modifier.
3. **Sources d'une suite** : `sources.json` ne contenait que les pages du tour. Un deck sourcé (`source=1`) était
   refusé au tour suivant (« source 1 is unknown »). Les sources du deck gardent maintenant leurs numéros.
4. **Images d'une suite** : « img1 » était relu dans les images du nouveau tour. Il était donc refusé, ou devenait
   **une autre image avec un autre crédit** (par exemple une pièce jointe). Les images du deck sont maintenant reprises
   du fichier, par empreinte, avec leurs crédits.
5. **Source inventée** : `d.source(n, titre, url)` acceptait n'importe quelle adresse. Une adresse qu'aucun outil n'a
   lue et que la personne n'a pas écrite est maintenant refusée.
6. **Ce que le fichier peut faire chez la personne** : un script pouvait poser une partie liée depuis l'extérieur
   (image distante, chemin réseau ouvert à l'ouverture dans PowerPoint), un lien `file:` ou un objet incorporé.
   C'est refusé par `package_problems`. Le contrôle du script refuse aussi `birddeck.os` (passait), `sys`, `environ`,
   `add_ole_object` et `add_movie`. Le runner reste le vrai mur : utilisateur isolé, sans réseau, environnement vide.
7. **Exemple faux du guide** : « 324 m en 1889 » devient « 312 m en 1889 ». Correction d'un fait, pas mesurée en live.
8. Un script qui commence par `from __future__` ou par un bloc (`def`, `for`…) ne bute plus sur le chargeur.

### Ce qui reste avant la production

- **Décider le comportement sans faits** (pitch sans données, objectifs non chiffrés) et l'accorder avec la règle de
  la méthode de l'agent. Deux pistes : un deck honnête et court livré tel quel (le défaut « trop court » ne pousse plus à
  rallonger), ou une diapo « questions à trancher » reconnue par la bibliothèque. Puis remesurer les 5 cas.
- **Retirer le contenu des cas d'évaluation des exemples du guide**, et mesurer sur un jeu tenu à part.
- Catalogue et exemples d'entraînement pour `make_deck` (règle du projet), toujours à faire.
- Images et sources jamais vues en live, faute de web ici : il faut une passe sur une machine qui a le web.
- Hors de ce lot : le gabarit `make_slides` laisse passer les « [area to fill in] » en anglais (contrôle du lot
  « documents en plusieurs tours ») ; le budget des fichiers statiques de `tests/test_web.py` est dépassé à HEAD
  (5 563 244 octets pour un plafond de 5 537 000, à cause des lots Studio et Academy ; ce lot y ajoute environ 0,4 ko de
  libellés).
