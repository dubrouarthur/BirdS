# Canevas libre du grand modèle : mesure hors ligne (10/12/2026)

Jeu fixe : `evals/canvas_free/cases.json`, dix demandes exigeantes (rapport d'une vingtaine de pages, deck
investisseurs, support de formation avec exercices corrigés, newsletter sur deux colonnes, CV, fiche produit d'une page,
formation en diapos avec corrigés dans les notes, bilan annuel en anglais au thème nuit, guide d'accueil en anglais,
deck aux couleurs d'une marque jaune). Pour chacune, une **réponse de référence écrite à la main** dans le format que
demande l'invite libre (`evals/canvas_free/refs/*.txt`) : ce ne sont **pas** des sorties du modèle, elles exercent la
chaîne du serveur sur les structures que le grand modèle est invité à écrire. Les chiffres qu'elles contiennent sont
des données de test.

Commandes :

    .venv/bin/python scripts/free_canvas_eval.py --json docs/measures/canvas-free-2026-12-10.json
    .venv/bin/python scripts/free_canvas_eval.py --sse /tmp/free-sse
    BIRD_URL=http://127.0.0.1:9361/ SSE=/tmp/free-sse SHOTS=/tmp/shots node tests/e2e/canvas_free.spec.js
    .venv/bin/python scripts/canvas_4b_fingerprint.py --check

## Avant / après sur les mêmes références

« Avant » : les mêmes textes passés dans la chaîne du commit de départ (dc86cc9) ; « après » : la chaîne libre
(profil 35B). Même analyseur, même export.

| Mesure (10 cas) | Avant | Après |
| --- | --- | --- |
| Diapos composées sur la grille gardées telles quelles | 0 / 11 | 11 / 11 |
| Encadrés gardés comme encadrés (documents) | 0 / 9 | 9 / 9 |
| Exercices numérotés avec corrigé séparé | 0 / 7 (corrigés lus comme du texte ordinaire) | 7 / 7 |
| Pages demandées (garde, sommaire, numérotation) respectées | 3 / 6 documents | 6 / 6 |
| Couleurs et polices de la demande appliquées | 0 / 8 cas qui en donnent | 8 / 8 (jaune #FFD500 assombri à #8A7419 pour le texte, réparation nommée ; Fraunces, police non servie par Bird, écartée) |
| Notes de l'orateur sur chaque diapo | 4 / 4 decks | 4 / 4 decks |

## Contrôles hors ligne (après)

| Contrôle | Résultat |
| --- | --- |
| Schéma : `dsl.validate` garde chaque bloc, partie et champ | 10 / 10 |
| Attendus de la demande (grilles, encadrés, exercices, colonnes, pages, notes, thème, réparation de couleur) | 10 / 10 |
| Export `.pptx` / `.docx` écrit et rouvert (python-pptx / python-docx) | 10 / 10 |
| Converti en PDF par LibreOffice | 10 / 10 (decks 9 à 12 diapos, documents 1 à 5 pages) |
| Aperçu = fichier, documents : titres du `.docx` = plan de l'aperçu, dans l'ordre | 6 / 6 |
| Aperçu = fichier, diapos en grille : plan Python (`.pptx`) = plan navigateur (`canvas-grid.js`) | 11 / 11 |
| Contraste AA (accent du deck, texte de chaque case remplie ≥ 4,5) | 10 / 10 |
| Chemin 4B sur les mêmes réponses : valide, ni grille, ni boîte, ni style | 10 / 10 |
| Empreinte des invites / schémas / budgets 4B | inchangée (`305fff1f…0f68`, 127 éléments) |
| Chemin 4B, documents produits sur les 10 références comparés au commit de départ | identiques octet pour octet (seules deux réparations listées diffèrent : l'en-tête accepte 18 lignes au lieu de 10) |

Navigateur (`tests/e2e/canvas_free.spec.js`, 10 cas × 1280 et 360 px × clair et sombre = 40 vues) : chaque case de
grille dans sa diapo, aucun texte qui déborde de sa case, texte des cases remplies au contraste AA, encadrés et exercices
dessinés (« Exercice 1 — … » numérotés sur tout le document, corrigé replié sous « Corrigé »), aucun défilement
horizontal à 360 px, aucune erreur de script, aucune requête vers un tiers : 40 / 40.

Banc des déclenchements : 33150 / 33150 avant comme après (sortie identique ligne à ligne).

## En direct sur Bird 35B (10/12/2026, `scripts/free_canvas_live.py`)

Les dix demandes, une requête chacune, à l'application construite depuis l'environnement (Bird 35B,
`adubrou/bird-35b-v3-full`, route brute `/v1/completions`) ; « avant » `BIRD_CANVAS_FREE=0`, « après » `=1`.
Fichiers : `canvas-free-live-2026-12-10-{before,after}.json`.

| | Avant | Après |
| --- | --- | --- |
| Demandes ouvertes dans le canevas | 2 / 10 | 2 / 10 (les 8 autres : outil `office` → fichier direct, ou réponse dans le chat) |
| Rapport : sections / tableaux / pages LibreOffice | 5 / 1 / 5 | 10 / 3 / 10 |
| Rapport : style et pages choisis par le modèle | aucun | accent #1F6F5C, Source Serif 4 ; garde, sommaire, numérotation |
| Deck investisseurs : diapos / notes / images / indicateurs | 8 / 0 / 1 / 0 | 11 / 10 / 3 / 1 |
| Diapos composées sur la grille | 0 | 0 (le modèle n'a pas choisi la grille ; invite rendue plus incitative ensuite, à remesurer) |
| Contrôles (schéma, export, PDF, aperçu = fichier) | rapport ok ; deck : accent du thème choisi sous 4,5 sur fond blanc | idem |
| Durée moyenne par demande | 6,5 s | 7,2 s |

**Constat principal** : sur Bird 35B, le routeur envoie la plupart des demandes de documents et de présentations vers
l'outil `office` (fichier .docx / .pptx écrit directement, sans canevas ni aperçu) ou répond dans le chat. Le canevas
libre n'agit donc que sur 2 demandes sur 10 ; l'étendre au chemin de l'outil `office` (et aux fichiers réels de la
personne, via le Bird Runner) est la suite.

## Ce qui reste à mesurer

- La part de diapos en grille quand le modèle la choisit (0 en direct ce jour) et la longueur réelle d'un rapport
  « d'une vingtaine de pages » (10 pages LibreOffice en direct).
- Dans une case de grille, les lignes de texte du `.pptx` sont posées à la hauteur estimée (comme les mises en page
  fixes) : une ligne plus courte que l'estimation laisse un peu d'air sous elle, jamais de débordement.
