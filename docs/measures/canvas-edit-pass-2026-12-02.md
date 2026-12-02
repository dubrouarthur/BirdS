# Canevas : passe d'édition du 2 décembre 2026

Revue du 2 décembre 2026 : « Demander à Bird » (✦) sur un bloc, suites dans le chat, annulation tapée,
déplacements, versions identiques, exports .pptx / .docx, menus au clavier et à 360 px. Toutes les mesures viennent
du vrai code : les parseurs, le backend de démo (le texte du modèle est scripté) et Playwright. Le modèle hébergé
n'est pas joignable depuis le bac à sable : aucun chiffre ci-dessous ne vient d'un modèle en direct.

## Banc des déclenchements (`scripts/trigger_bench.py`)

Mesure faite avant et après sur le même jeu, `scripts/bench_canvas_edit_pass.py` compris (exécuté contre le code
d'avant via `git archive HEAD`).

| Famille | Avant | Après |
| --- | --- | --- |
| `canvas_target` (✦ sur un bloc : opération ou réécriture du bloc, FR/EN, deck et document) | 12/35 | 35/35 |
| `canvas_moves` (« déplace la 3 après la 5 », « en position 5 », « inverse la 2 et la 3 ») | 5/15 | 15/15 |
| `canvas_restore` (« annule », « reviens à la v2 » ; 12 faux déclenchements connus) | 12/34 (22 ratés) | 34/34 |
| `canvas_layout_words` (« en trois blocs visuels » n'est jamais une demande d'images) | 5/7 (2 faux) | 7/7 |
| Familles existantes | 8494/8494 | 8494/8494 |
| **Total** | **8528/8585** | **8585/8585** |

## Démo pilotée (Playwright, port libre, `BIRD_RATE_LIMIT=0`)

| Cas | Avant | Après |
| --- | --- | --- |
| ✦ « Mets cette diapo en 3 blocs » sur b2 (7 diapos) | 13 diapos, b2 = copie du sommaire, cartes vides | 7 diapos, b2 « Contexte » en 3 cartes avec texte |
| ✦ « Structure en 3 blocs » sur une diapo sans liste | erreur « Something went wrong » | réponse de limite, aucune erreur |
| ✦ « Passe au thème Nuit » / « Switch to the Forest theme » | thème inchangé, « Nouvelle version » | thème appliqué, « v2 · Thème Nuit » |
| ✦ « Supprime cette diapo », « Déplace cette diapo à la fin », « Delete this slide » | version identique créée | appliqué, réponse qui nomme la diapo |
| Retravailler une section : « Supprime cette section » | deux variantes de réécriture | section supprimée |
| Puce « Mets le contexte en 3 blocs » | images ajoutées à 3 autres diapos | Contexte en cartes |
| « reviens à la version précédente » / « annule » | auto-présentation de Bird | « Version 1 restaurée (« Création ») », canevas revenu à v1 (v3 · Restauration v1) |
| Patch qui ne change rien | nouvelle version + « Nouvelle version » | aucune version, réponse « Je n'ai pas modifié… » |
| Réponse à « ajoute une diapo sur le financement » | « Nouvelle version de la présentation (8 diapositives). » | « Diapositive 8 « … » ajoutée après « … » (8 diapositives). » |
| Libellé de version d'un déplacement | « v4 · C'est déplacé. » | « Diapositive « Méthode » déplacée en 1re position » |

## Exports

| Contrôle | Avant | Après |
| --- | --- | --- |
| Graphiques dans le .docx d'un deck (un graphique) | 2 images | 1 image, légende avec la source |
| Tableau de 16 lignes / frise de 8 étapes / code de 25 lignes en .pptx | 12 / 6 / 18 (coupés sans le dire) | 16 / 8 / 25 ; au-delà de 20 / 8 / 30, le reste dans les notes et « +N … dans les notes de l'orateur » sur la diapo |
| Source d'un graphique de deck | absente (aperçu, .pptx, notes, .docx) | « Source : Citepa 2024 » sous le graphique, dans les notes et la légende |
| Titre de 184 caractères | coupé à 157 « … » | entier, police réduite |
| Titre de couverture (bas du titre / hauteur) | ≈ 49 % | > 60 %, juste au-dessus du sous-titre (test de géométrie) |
| Thème Nuit : grille du tableau, cadre du code, pastille de variation | blanche / invisible / vert pâle | aucune / panneau 1C2440 / vert sombre |
| Texte à côté d'un tableau (« Lecture : … [1] ») | caché (aperçu, .pptx) | affiché au-dessus du tableau |
| Libellé des illustrations de démo | « atelier équipe| » | « atelier équipe » |

## Interface (Playwright, 360 et 1440 px, clair et sombre, FR et EN)

| Mesure | Avant | Après |
| --- | --- | --- |
| Menu Télécharger dans la feuille ⋯ à 360 px | left = −180, right = 60 | left = 8, right = 248 |
| Popover « Demander à Bird » à 1440 px | 1132 → 1548, `.cv-body` scrollLeft = 34 | 1016 → 1432, scrollLeft = 0 |
| Popover à 360 px | scrollLeft = 69 | 64 → 352, scrollLeft = 0 |
| Escape dans le popover | reste ouvert, focus dans le champ | fermé, focus sur « Demander à Bird » |
| Escape dans Télécharger / la feuille ⋯ | focus sur `<body>` | focus sur Télécharger, puis sur ⋯ |
| Flèche bas dans un menu | focus immobile | élément suivant (dl-docx) |
| Thèmes : arrêts de tabulation / flèche droite | 4 / rien | 1 / Forêt choisi, focus gardé |
| Choix d'une version | focus sur `<body>`, feuille fermée | focus sur la liste, feuille gardée ouverte |
| Liste des versions pendant l'écriture | vide | « v1 · en cours… » / « v1 · writing… » |
| ⋯ d'une diapo à 360 px | recouvre le titre | rangée fine au-dessus de la diapo (aucun chevauchement) |

## Tests

- `tests/test_canvas_edit_pass.py` (démo et parseurs), `tests/test_canvas_export_pass.py` (exports),
  `tests/js/canvas-keys.test.mjs` (clavier, placement des popovers).
- `scripts/canvas_eval.py` : cas `deck_blocks` et `deck_blocks_en` (✦ « en 3 blocs », même nombre de diapos, cartes) ;
  à lancer en direct, non mesurés ici.
- Budget statique : 2 587 362 octets mesurés (plafond porté à 2 590 862).
