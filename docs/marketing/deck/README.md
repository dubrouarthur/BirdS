# « Une présentation, en une phrase » : vidéos LinkedIn

Trois masters pour LinkedIn (sous-titres en français : LinkedIn lance les vidéos sans le son), sur la création d'une
présentation PowerPoint dans le chat Bird. Même chaîne que le film « Brief du matin » (`docs/marketing/brief/`).

| Fichier | Format | Usage |
| --- | --- | --- |
| `bird-deck-4x5.mp4` | 1080 × 1350 | fil LinkedIn (format conseillé) |
| `bird-deck-9x16.mp4` | 1080 × 1920 | stories, mobile plein écran |
| `bird-deck-16x9.mp4` | 1920 × 1080 | paysage (page entreprise, présentation, site) |

Durées et poids : voir le message de commit, ou `ffprobe`.

## Le scénario

Carton titre (« Une présentation, en une phrase. »), puis l'interface réelle :

1. l'accueil du chat, le bouton **Présentation** : la demande « Fais une présentation sur la tour Eiffel » est prête
   dans la zone de message, on l'envoie ;
2. les diapositives arrivent une à une dans le canevas (sur un téléphone, « Ouvrir » sur la carte de la réponse
   ouvre la feuille pendant que Bird écrit) ;
3. un passage sur les mises en page : chiffres clés, frise, comparaison ;
4. un changement, version 2 :
   - sur l'ordinateur, tapé dans la conversation : « Passe la présentation en thème Nuit » (Bird répond « Thème
     appliqué : Nuit. », le canevas passe en v2) ;
   - sur le téléphone, la pastille de thème « Nuit » des outils du canevas (« v2 · Thème Nuit ») : la feuille couvre
     le chat, et y revenir montrerait le pied de la réponse (voir plus bas) ;
5. le téléchargement : menu « PowerPoint (.pptx) », « Préparation du fichier… ». Le fichier remis est un vrai .pptx
   (texte natif, modifiable) : `capture.js` l'enregistre (`$WORK/capture/<appareil>.pptx`) ;
6. carton final : le logo Bird, « Bird », « Des présentations, en une conversation. », « Rapprocher la puissance du
   besoin. », askbird.io, « Conçu en France ».

## Ce que montre la vidéo, honnêtement

- **L'interface réelle** de Bird, filmée sur le serveur de démonstration (`scripts/serve.py --demo`). Rien n'est
  retouché ; seul un cercle discret marque l'endroit où le doigt touche. Une « caméra » cadre l'enregistrement (le
  téléphone se rapproche, la fenêtre zoome sur le canevas) : du cadrage, jamais un pixel modifié.
- Le mode démo répond avec un **contenu scripté** : la couverture de la présentation le dit elle-même (« Exemple de
  démonstration (contenu scripté) : avec le vrai modèle, Bird lit Wikipédia et cite ses sources »), le sous-titre
  aussi (« Ici un exemple de démonstration : la couverture l'indique »), et la mention « Interface réelle · scénario de
  démonstration » reste à l'écran pendant tout l'enregistrement. Les images sont les illustrations dessinées du mode
  démo, marquées « Illustration (démo) ».
- Le film n'ajoute **aucun chiffre** : les seuls nombres à l'écran sont ceux de l'interface (les chiffres clés de la
  diapositive, « 6 diapositives », « v2 »).
- **Le pied des réponses** (compteur de tokens et de temps du mode démo) n'est jamais à l'image. Sur l'ordinateur, la
  caméra cadre le côté canevas quand il est affiché, et la conversation est remontée (le geste d'un lecteur) avant que
  la fenêtre entière revienne ; sur le téléphone, la feuille du canevas le couvre.
- Le temps : réel. Les réponses du serveur de démonstration ne sont pas ralenties pendant la capture ; une première
  passe sans capture mesure donc ce que dure chaque réponse pour une personne (de « envoyé » à la fin de la réponse),
  et le film la montre exactement à ce rythme (`real` dans `capture/<appareil>.json`).
- Le son est **généré** par `audio.py` (nappe d'accords en ré majeur, arpège pincé, petites cloches sur les changements
  de sous-titre) : aucune musique ni échantillon sous droits. Normalisé à −16 LUFS.

## Refaire les vidéos

Prérequis : `.venv` du dépôt, Playwright préinstallé (`require('playwright')`, jamais `playwright install`),
`ffmpeg`, un Python avec numpy pour le son (`AUDIO_PY`, par défaut `python3`).

```bash
# 1. le serveur de démonstration
BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9571 &

# 2. filmer le vrai parcours (une passe de mesure, puis la capture), à l'échelle 2 (téléphone 390 × 844) et 1,5
#    (portable 1280 × 720)
WORK=/tmp/bird-deck-video
BIRD_URL=http://127.0.0.1:9571/ OUT=$WORK/capture node docs/marketing/deck/capture.js phone desktop

# 3. vérifier quelques images, puis composer les masters (images 30 i/s, son généré, H.264 + AAC)
WORK=$WORK node docs/marketing/deck/render.js stills 4x5 4,11,17,23
WORK=$WORK node docs/marketing/deck/render.js 4x5 9x16 16x9

# 4. regarder : une image par seconde
ffmpeg -i docs/marketing/deck/bird-deck-4x5.mp4 -vf fps=1 $WORK/check/%02d.png
```

- `capture.js` : enregistre le parcours (vraies captures 2× pendant que l'horloge de la page tourne `slow` fois moins
  vite, puis remise à 30 i/s, comme pour le brief) ; mesure d'abord le temps réel des réponses.
- `promo.html` : la composition (carton titre en obsidienne, l'enregistrement dans un téléphone ou une fenêtre avec sa
  caméra, sous-titres posés sur les moments du parcours, carton final). Polices Plus Jakarta Sans et DM Sans de
  `site/assets/fonts/` (SIL OFL 1.1) ; le logo est celui de `site/assets/mark.svg`.
- `render.js` : rend `promo.html` image par image, ajoute le son, encode.
- `audio.py` : le son, généré note à note, normalisé à −16 LUFS.

Les images intermédiaires restent dans `$WORK`, jamais dans le dépôt. Les masters restent ici (moins de 25 Mo
chacun), jamais dans `birds/web/static` (budget de poids de l'application).
