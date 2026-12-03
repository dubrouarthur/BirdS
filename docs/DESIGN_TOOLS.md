# Outils de conception : modèles en code, charte, retouches de design

Code : `birds/canvas/tokens.py` (jetons de design), `birds/canvas/intent.py` (EditIntent), `birds/canvas/components.py`
(registre des composants), `birds/canvas/brand.py` (`extract` : couleurs et polices citées), `birds/canvas/templates.py`
(les modèles de documents), `birds/canvas/codekit/` (les modèles et composants des sites),
`birds/web/static/canvas-tokens.js` et `canvas-fonts.css` (chargés à la demande).
Tests : `tests/test_tokens.py`, `tests/test_canvas_intent.py`, `tests/test_canvas_components.py`,
`tests/js/canvas_doc_columns.test.mjs`, `tests/e2e/canvas_design.spec.js`. Banc : `scripts/bench_design_flex.py`.
Mesures : `docs/measures/design-tools-2026-12-03.md`.

## 1. Le principe : le modèle dit quoi, le code fait la retouche

Comme les gabarits « en code » des grandes suites bureautiques, les modèles de Bird sont des **données et du code**,
pas du texte que le modèle réécrit. Bird est un petit modèle : il est fiable pour choisir dans une courte liste et
remplir un petit JSON, pas pour réécrire tout un livrable à chaque retouche. Une demande de design passe donc par trois
étages :

1. **Le routeur** (déjà en place, `catalog.CANVAS_LINE`) dit que le message change le livrable ouvert (`canvas: edit`).
2. **EditIntent** (`intent.schema`, `max_tokens` 120) dit **quoi** : une action (`restyle`, `relayout`, `component`,
   `add`, `delete`, `move`, `rename`, `other`), l'id d'un bloc **réel** (énuméré dans le schéma), un composant et une
   mise en page pris dans de courtes listes (≤ 12), des champs de style. La sortie est validée comme toute sortie
   structurée (`intent.check`).
3. **Le code** fait la retouche (`intent.apply`) : jetons pour une recharte, `layouts.fits` pour une mise en page,
   registre des composants pour une conversion ou un ajout, opérations existantes pour supprimer / déplacer / renommer,
   et le PATCH libre d'avant pour tout le reste (`other` : aucune régression des retouches libres).

Sans modèle (hors ligne, démo, appel échoué), `intent.rules` lit la même intention dans les mots : un indice et un filet
de secours, jamais le décideur quand le modèle a répondu. `intents.design_hint` n'est qu'un indice, avec ses gardes
contre les faux déclenchements connus (« Quelle police pour un CV ? », « c'est quoi Poppins », pas de livrable ouvert).

Une demande composée (« violet #6D28D9, mets la diapo 3 en deux colonnes et ajoute une jauge ») est coupée en 3 étapes au
plus, exécutées dans l'ordre : **une** version, dont le libellé nomme chaque étape.

## 2. Une seule source pour le style : les jetons

Avant, les cinq thèmes vivaient en quatre copies tenues à la main (`office.THEMES`, `deck_pptx.PALETTES`,
`images._PALETTES`, `canvas.css .cvt-*`). `tokens.PRESETS` les tient une fois ; les trois copies Python en sont
construites, à l'octet près, et canvas.css est vérifié contre elles (`tests/test_tokens.py`).

Un livrable peut porter ses propres jetons (`doc["tokens"]` : accent, accent 2, encre, papier, police des titres et du
texte, densité, arrondis), validés par `TOKENS_SCHEMA`. `tokens.resolve` est pure et déterministe : préréglage +
surcharges, couleurs dérivées en OKLCH (teintes douces, séries de graphiques), **contraste AA forcé** (texte ≥ 4,5:1,
grand texte et interface ≥ 3:1, clair et sombre), chaque correction nommée en FR et EN (« orange #FF5500 assombri à
#D94800 pour la lisibilité du texte »). Les émetteurs donnent à chaque rendu les mêmes valeurs :

| Rendu | Émetteur | Ce qui change |
| --- | --- | --- |
| Aperçu du canevas | `css_vars` → `canvas-tokens.js` | variables posées par CSSOM (`setProperty`, permis par la CSP ; jamais d'attribut `style`) sur l'aperçu, la miniature, l'impression et la présentation |
| .pptx | `pptx_palette` | couleurs du thème et police nommée (avec sa police de repli Office) |
| .docx | `office_c` | couleurs, polices de titre et de texte |
| Illustrations | `image_palette` | les couvertures générées |
| Site | `kit_css` → `tokens.css` | seul fichier écrit par une recharte, lié après `kit.css`, mode sombre compris |

Sans jetons : le préréglage, octet pour octet. Un thème choisi à la main dans le menu retire les jetons d'une recharte.

**Polices** : Carlito (déjà là), Inter, Poppins, Source Serif 4 (woff2 latin, licences OFL dans `static/fonts/`),
servies par notre origine et chargées seulement quand un livrable les nomme (`canvas-fonts.css`).

## 3. Rien d'inventé : la charte vient des mots

- Une couleur n'est appliquée que si les mots la donnent : un code (`#6D28D9`) ou un nom de la table FR/EN de
  `brand.NAMED` (violet, bleu marine/navy, bordeaux, or/gold…). Un hex émis par le modèle et absent des mots est écarté
  (`intent.check`), avec une note.
- Une police n'est appliquée que si elle est citée et embarquée ; une police inconnue (« Montserrat ») prend la plus
  proche de la même famille, et la réponse le dit (« Montserrat n'est pas disponible : Poppins, la plus proche, est
  utilisée »).
- « Mets les couleurs de ma marque » sans couleur : aucune version, une question et la puce « Indique tes couleurs
  (ex. #1E3A8A) ».
- Un composant à données (tarifs, jauge, indicateurs) ajouté sans chiffres affiche « [à compléter] » et une puce qui les
  demande ; les chiffres donnés passent par la vérification `figures` habituelle.

## 4. Modèles (boilerplates) et composants

- **Documents** : les six modèles de `templates.py` (note de cadrage, compte rendu, rapport, proposition, procédure,
  lettre) fixent la page (couverture, sommaire, titres numérotés) et les sections attendues ; une section manquante
  devient une puce, jamais du contenu inventé.
- **Présentations** : 21 mises en page ; le modèle en nomme une, `layouts.fits` la garde si le contenu s'y prête. Un
  refus n'est plus jamais silencieux : la mise en page la plus proche est appliquée, et la puce dit ce qui permettrait
  celle demandée (« Retirer l'image pour passer en deux colonnes »).
- **Sites** : les 11 familles de `codekit/templates/` et les 20 composants de `codekit/patterns.py`. Depuis ce
  changement, un tour de retouche (« ajoute une section tarifs ») montre aussi au modèle le composant du kit
  (`intent.site_hint`), pas seulement à la création.
- **Registre des composants** (`components.py`) : les 14 types de blocs, plus `columns`, `pricing`, et les noms courants
  rattachés au composant le plus proche (jauge → indicateur, équipe → cartes, FAQ → liste, galerie → image). Une
  directive inconnue n'est plus jamais un bloc vide : elle prend le composant le plus proche, avec un « Ajustement
  automatique » visible.
- **Documents en colonnes** : une section `layout: columns` s'affiche sur deux colonnes dans la page A4 (une seule quand
  un téléphone fait couler le document), et le .docx l'écrit dans une section continue `w:cols num=2`.

Ajouter un composant = une entrée du registre (nom, alias FR/EN, rendu, repli, besoin de données) + des exemples
d'entraînement (`scripts/build_tools_mix.py`, tâche `edit_intent`) + des cas d'évaluation
(`tests/fixtures/design_intent_gold.json`, `design_edit_cases.json`).

## 5. Continuité

Chaque retouche de design est une **nouvelle version** visible (libellé : « Couleurs : violet #6D28D9 · police
Poppins », « Mise en page : section 2 « Constats » en deux colonnes »), avec 2-3 puces de suite qui passent avant celles
du document (« Repasser en une colonne », « Revenir aux couleurs d'avant », « Appliquer aussi au site »). Les jetons
font partie de la version : restaurer une version restaure ses couleurs (`run_restore`). Une recharte change bien la
version même si aucun mot ne bouge (`turn.same_doc` compare aussi les jetons).

## 6. Entraînement et évaluation

- Tâche `edit_intent` du mélange d'outils : 265 paires demande → JSON (137 FR, 128 EN ; 205 en entraînement, 60 en
  évaluation sur 6 gabarits tenus à l'écart), le prompt exact de `intent.messages`. Chaque étiquette passe
  `intent.check` à l'identique ; les formulations des jeux d'évaluation n'y entrent jamais (test).
- `scripts/bench_design_flex.py` (hors ligne) : routage, intentions de référence, fidélité des jetons, replis,
  composants de site, latence. `trigger_bench.py` : `canvas_design` (12 oui, 10 non).

## 7. La suite (feuille de route)

- **Chartes et modèles de l'utilisateur** : « Enregistrer comme charte », « Appliquer ma charte » (préférences du
  workspace pour les comptes, stockage local pour Bird local et le mode sécurisé), logo (média de l'utilisateur) sur la
  couverture et le pied du .pptx.
- **Modèles en données** : `boilerplates/{doc,deck,site}/<id>/boilerplate.json` (sections, composant, mise en page,
  jetons, version), `templates.py` en cale de compatibilité ; choix du modèle par le modèle dans le plan (DesignBrief).
- Vrais rendus pour jauge, équipe, frise à intervalles ; encadré latéral (`sidebar`) dans les documents.
- Phrase du routeur sur les retouches de design (`CANVAS_LINE`) : à mesurer en direct avant de la changer.
- Import d'un thème .potx / .dotx dans une charte.
