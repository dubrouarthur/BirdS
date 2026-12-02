# Bird, le film

Film promotionnel de Bird pour LinkedIn (54 s), filmé dans la vraie interface du chat en mode démo.
Storyboard, recadrages et règles d'honnêteté : [`STORYBOARD.md`](STORYBOARD.md).

| Fichier | Format | Usage |
|---------|--------|-------|
| `bird-film-16x9.mp4` | 1920 × 1080 | LinkedIn (fil, page entreprise), YouTube |
| `bird-film-4x5.mp4` | 1080 × 1350 | LinkedIn mobile (le format qui prend le plus de place dans le fil) |
| `bird-film-9x16.mp4` | 1080 × 1920 | Stories, Reels, Shorts (légende en zone sûre, bas d'écran laissé libre) |

H.264 High niveau 4.1 (lu par LinkedIn, Safari et les décodeurs des téléphones), yuv420p, BT.709 (matrice et
étiquettes : cobalt et azur restent justes), 30 i/s, AAC 192 kb/s, `+faststart`. Ce sont des masters : ils restent ici, jamais dans
`birds/web/static` (budget de poids de l'app). Pour une boucle de site, réencoder un extrait court et muet.

## Reconstruire

```sh
# depuis la racine du dépôt, avec le .venv (numpy pour la bande-son), Playwright et ffmpeg
node docs/marketing/bird-film/render.js   # tout : capture, montage, son, MP4 (NODE_PATH vers Playwright si besoin)
node docs/marketing/bird-film/render.js capture deck chart                   # refilmer certaines scènes
node docs/marketing/bird-film/render.js compose 9x16                         # remonter un format
node docs/marketing/bird-film/render.js stills 12.5,30 16x9                  # quelques images pour vérifier
node docs/marketing/bird-film/render.js audio                                # bande-son seule, re-mux
```

`FILM_WORK` choisit le dossier de travail (par défaut `$TMPDIR/bird-film` : captures, images, bande-son) ;
`render.js review` y dépose une image par seconde de chaque format, à regarder avant de publier.

## Comment c'est fait

1. **Capture** (`capture.js`) : `render.js` lance `scripts/serve.py --demo` avec `BIRD_DEMO_DELAY=4`, puis
   Chromium (1440 × 900, échelle 2) joue chaque scène : vraie frappe dans le vrai champ de saisie, vrais clics,
   vrai fichier joint (`assets/ventes-2025.csv`). L'horloge de la page est le temps virtuel de Chromium : chaque
   image avance la page de 1/30 s exactement, donc animations et frappe gardent leur vitesse réelle même si la
   capture est lente. Repères (`marks`), position de la souris et clics sont écrits dans `meta.json`.
2. **Montage** (`edit.js` + `film.html`) : les plans suivent la grille de la musique (une mesure = 1,967 s) ;
   pour chaque plan, une table temps du film → temps de capture (frappe accélérée, attente raccourcie) et une
   caméra (zone à montrer) que `film.html` ajuste à chaque format. Cartons, légendes et pointeur sont dessinés
   dans le design system (Plus Jakarta Sans, DM Sans, obsidienne / cobalt / azur, logo de Bird).
3. **Son** : `../video2/audio.py`, l'outil du dépôt — le morceau sous licence coupé sur ses temps forts, deux
   souffles discrets, normalisé à −14 LUFS (crête vraie ≤ −1 dBTP).

## Retouches de l'interface (toutes)

- Badges propres au mode démo masqués (`.badge-demo`, `.tag-scripted`, ligne « Mode démo » de l'accueil), comme
  sur les captures du site ; à la place, chaque plan d'app porte « Interface réelle · scénario de démonstration ».
- Temps d'étape et reçu de tokens du démo masqués : le serveur est ralenti pour la capture, ces nombres ne
  diraient rien de Bird. Le film n'affiche aucun chiffre de vitesse ni d'énergie : le carton sobriété est
  qualitatif (« Chiffres interdits », `site/README.md`, décision du 2 décembre 2026).
- Titres de presse du brief du matin (fictifs, liens example.org) floutés, avec la mention « titres d'exemple floutés »
  (la carte elle-même les marque « Exemples fictifs »).
- Pointeur dessiné aux positions réelles de la souris (Chromium sans tête n'en affiche pas) ; barres de défilement masquées.

## Publier

Dans la description du post, obligatoirement (licence de la musique, voir `../video2/music/LICENSE.txt`) :

    Music: "Bright Tomorrow" by John Bartmann (https://johnbartmann.com), CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/), excerpted/edited

Sous-titres : toutes les informations sont à l'écran (légendes en français), le film se comprend sans le son.

Miniature (couverture du post) : la première image (logo et « On change le monde, une étape à la fois. »,
entière dès l'image 0). Pour une couverture produit, choisir l'image à 10,5 s (diapositive plein écran) ; à
exporter avec `node render.js stills 10.5 4x5`.

Avant de publier : regarder une image par seconde (`render.js review`), les coupes (`render.js stills` aux temps
de coupe, ± 1 image) et vérifier qu'aucun chiffre d'énergie ni titre de presse lisible n'apparaît.

## Pièges connus (capture)

- Pas d'émulation de fuseau horaire ni de thème dans le contexte Playwright : avec le temps virtuel, elles
  bloquent le compositeur (la capture d'écran ne revient jamais).
- Le pointeur quitte le bouton d'envoi juste après le clic : posé dessus pendant qu'il devient « Arrêter », il
  bloque aussi le compositeur.
- Si une capture d'écran tarde malgré tout, `capture.js` laisse passer 150 ms de temps réel et réessaie (message
  « screenshot retry »), ce qui saute au plus quelques millisecondes de film.
- Les styles de retouche passent par une feuille construite (`adoptedStyleSheets`) : la CSP stricte de l'app
  reste active pendant la capture.
