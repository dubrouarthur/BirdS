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
   ouvre la feuille pendant la rédaction ; sur l'ordinateur, le panneau descend ensuite vers le sommaire) ;
3. un passage sur les mises en page : chiffres clés, frise, comparaison ;
4. un changement, version 2 :
   - sur l'ordinateur, tapé dans la conversation : « Passe la présentation en thème Nuit » (Bird répond « Thème
     appliqué : Nuit. », le canevas passe en v2) ;
   - sur le téléphone, la pastille de thème « Nuit » des outils du canevas ; choisir une pastille referme les outils,
     on les rouvre pour montrer « v2 · Thème Nuit » pendant le sous-titre « Version 2, aussitôt. » (la feuille couvre
     le chat, et y revenir montrerait le pied de la réponse, voir plus bas) ;
   - un thème demandé dans la conversation nomme sa version comme un thème choisi à la main (« v2 · Thème Nuit »,
     `Plan.label` dans `birds/canvas/turn.py`), plus « Thème appliqué » ;
5. le téléchargement : menu « PowerPoint (.pptx) », « Préparation du fichier… ». Le fichier remis est un vrai .pptx
   (texte natif, modifiable) : `capture.js` l'enregistre (`$WORK/capture/<appareil>.pptx`) ;
6. carton final : le logo Bird, « Bird », « Des présentations, en une conversation. », « Rapprocher la puissance du
   besoin. », « Essayez sur askbird.io », « Léger, conçu en France ».

Le carton titre est lisible dès la première image (la vignette du fil) : la promesse d'abord, puis la phrase, la marque
et « Conçu en France · léger, installable où vous voulez ».

## Ce que montre la vidéo, honnêtement

- **L'interface réelle** de Bird, filmée sur le serveur de démonstration (`scripts/serve.py --demo`). Rien n'est
  retouché ; seul un cercle discret marque l'endroit où le doigt touche. Une « caméra » cadre l'enregistrement (le
  téléphone se rapproche, la fenêtre zoome sur le canevas) : du cadrage, jamais un pixel modifié.
- Le mode démo répond avec un **contenu scripté** : la couverture de la présentation le dit elle-même (« Exemple de
  démonstration (contenu scripté) : avec le vrai modèle, Bird lit Wikipédia et cite ses sources »), l'accueil aussi
  (« réponses écrites à l'avance »), et la mention « Interface réelle · réponses de démonstration » reste à l'écran
  pendant tout l'enregistrement. Les sous-titres ne disent donc jamais que Bird « écrit » en direct. Les images sont
  les illustrations dessinées du mode démo, marquées « Illustration (démo) ».
- Le film n'ajoute **aucun chiffre** : les seuls nombres à l'écran sont ceux de l'interface (les chiffres clés de la
  diapositive, « 6 diapositives », « v2 »).
- **Les compteurs du mode démo** (la ligne « Bird prend son vol… 1 s » pendant la rédaction, le pied de la réponse
  ensuite : tokens et temps) ne sont jamais à l'image. Sur l'ordinateur, ils sont à gauche, dans la conversation : la
  caméra part vers le côté canevas au moment de l'envoi et y reste, et la conversation est remontée (le geste d'un
  lecteur) avant que la caméra cadre la zone de message. Sur le téléphone, un fondu enchaîne la demande envoyée et la
  carte de la réponse (le temps continue de courir, seules les images intermédiaires, où la ligne compte les
  secondes, ne sont pas montrées), la carte est cadrée au-dessus de cette ligne, puis la feuille du canevas la couvre.
  Vérifié image par image, au pas de 0,15 s.
- **Le cadrage** : capture à 3× (téléphone) et 2,25× (portable), donc la caméra n'agrandit jamais un pixel au-delà
  de 1:1. Le téléphone vit dans une bande dont les bords s'estompent dès qu'il est coupé (haut et bas, partout
  pareil) ; en 9:16, tout ce qui se passe reste au-dessus de y = 1610 (la bande du bas que LinkedIn recouvre). Sur
  l'ordinateur, là où le cadre coupe la conversation, son bord gauche s'estompe au lieu de trancher les mots.
- Le temps : réel. Les réponses du serveur de démonstration ne sont pas ralenties pendant la capture ; une première
  passe sans capture mesure donc ce que dure chaque réponse pour une personne (de « envoyé » à la fin de la réponse),
  et le film la montre exactement à ce rythme (`real` dans `capture/<appareil>.json`).
- Le son est **généré** par `audio.py` (nappe d'accords en ré majeur, arpège pincé, petites cloches sur les changements
  de sous-titre, un accord de cloches et +2,5 dB sur « Un vrai fichier PowerPoint. », −3 dB sous le carton final) :
  aucune musique ni échantillon sous droits. Normalisé à −16 LUFS.

## Refaire les vidéos

Prérequis : `.venv` du dépôt, Playwright préinstallé (`require('playwright')`, jamais `playwright install`),
`ffmpeg`, un Python avec numpy pour le son (`AUDIO_PY`, par défaut `python3`).

```bash
# 1. le serveur de démonstration
BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9571 &

# 2. filmer le vrai parcours (une passe de mesure, puis la capture), à l'échelle 3 (téléphone 390 × 844) et 2,25
#    (portable 1280 × 720)
WORK=/tmp/bird-deck-video
BIRD_URL=http://127.0.0.1:9571/ OUT=$WORK/capture node docs/marketing/deck/capture.js phone desktop

# 3. vérifier quelques images, puis composer les masters (images 30 i/s, son généré, H.264 + AAC)
WORK=$WORK node docs/marketing/deck/render.js stills 4x5 4,11,17,23
WORK=$WORK node docs/marketing/deck/render.js 4x5 9x16 16x9

# 4. regarder : une image par seconde
ffmpeg -i docs/marketing/deck/bird-deck-4x5.mp4 -vf fps=1 $WORK/check/%02d.png
```

- `capture.js` : enregistre le parcours (vraies captures 3× / 2,25× pendant que l'horloge de la page tourne `slow` fois moins
  vite, puis remise à 30 i/s, comme pour le brief) ; mesure d'abord le temps réel des réponses.
- `promo.html` : la composition (carton titre en obsidienne, l'enregistrement dans un téléphone ou une fenêtre avec sa
  caméra, sous-titres posés sur les moments du parcours, carton final). Polices Plus Jakarta Sans et DM Sans de
  `site/assets/fonts/` (SIL OFL 1.1) ; le logo est celui de `site/assets/mark.svg`.
- `render.js` : rend `promo.html` image par image, ajoute le son, encode.
- `audio.py` : le son, généré note à note, normalisé à −16 LUFS.

Les images intermédiaires restent dans `$WORK`, jamais dans le dépôt. Les masters restent ici (moins de 25 Mo
chacun), jamais dans `birds/web/static` (budget de poids de l'application).
