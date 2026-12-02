# « Brief du matin » — vidéos LinkedIn et boucle du site

Trois masters pour LinkedIn (sous-titres en français : LinkedIn lance les vidéos sans le son), et une courte boucle
muette pour la page d'accueil du site (`site/assets/video/`).

| Fichier | Format | Usage |
| --- | --- | --- |
| `bird-brief-4x5.mp4` | 1080 × 1350 | fil LinkedIn (format conseillé) |
| `bird-brief-9x16.mp4` | 1080 × 1920 | stories, mobile plein écran |
| `bird-brief-16x9.mp4` | 1920 × 1080 | paysage (page entreprise, présentation, site) |
| `site/assets/video/brief.{mp4,webm}` + `brief-poster.webp` | 480 px de large | boucle du site, muette |

Durées et poids : voir le message de commit, ou `ffprobe`.

## Ce que montre la vidéo, honnêtement

- **L'interface réelle** de Bird, filmée sur le serveur de démonstration (`scripts/serve.py --demo`) : l'accueil du chat,
  le grand bouton « Brief du matin », la demande prête dans la zone de message, l'envoi, la fiche qui se construit, puis
  ses sections. Rien n'est retouché ; seul un cercle discret marque l'endroit où le doigt touche.
- Le mode démo répond sur des **données enregistrées** (prévisions MET Norway, calendriers publics, taux BCE du
  23 novembre 2026). Les **titres de presse sont fictifs** : la fiche les marque « Exemples fictifs », le sous-titre le
  redit (« En démo, des exemples fictifs »), et la mention « Interface réelle · scénario de démonstration » reste à l'écran
  pendant tout l'enregistrement. Aucun titre ni logo d'un vrai média.
- Le film n'ajoute **aucun chiffre** : les seuls nombres à l'écran sont ceux de la fiche (météo, calendrier, cours).
  La fin de la réponse (compteur de tokens et de temps du mode démo) n'est jamais montrée.
- Le temps : réel, sauf une garde (voir `capture.js`) qui ne peut que ramener la construction de la fiche à son rythme
  sans capture, jamais la ralentir. `capture/<nom>.json` note ce qu'elle a duré (`real.build`).
- Le son est **généré** par `audio.py` (nappe d'accords, petites cloches sur les changements de sous-titre) : aucune
  musique ni échantillon sous droits.

## Refaire les vidéos

Prérequis : `.venv` du dépôt, Playwright préinstallé (`require('playwright')`, jamais `playwright install`),
`ffmpeg`, un Python avec numpy pour le son (`AUDIO_PY`, par défaut `python3`).

```bash
# 1. le serveur de démonstration
BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9561 &

# 2. filmer le vrai parcours, à l'échelle 2 (téléphone 390 × 844 → 780 × 1688 ; portable 1280 × 720 → 1920 × 1080)
WORK=/tmp/bird-brief-video
BIRD_URL=http://127.0.0.1:9561/ OUT=$WORK/capture node docs/marketing/brief/capture.js phone desktop

# 3. vérifier quelques images, puis composer les masters (images 30 i/s, son généré, H.264 + AAC)
WORK=$WORK node docs/marketing/brief/render.js stills 4x5 1.5,9,14,30
WORK=$WORK node docs/marketing/brief/render.js 4x5 9x16 16x9

# 4. la boucle du site (MP4 + WebM + affiche), puis remesurer le poids des pages (site/README.md)
WORK=$WORK node docs/marketing/brief/render.js site

# 5. regarder : une image par seconde
ffmpeg -i docs/marketing/brief/bird-brief-4x5.mp4 -vf fps=1 $WORK/check/%02d.png
```

- `capture.js` : enregistre le parcours. Pourquoi pas `recordVideo` : à l'échelle 2, il rend des images en 1× ; le
  script prend donc de vraies captures 2× pendant que l'horloge de la page tourne `slow` fois moins vite (animations CSS
  et Web via le domaine Animation, attentes et défilements à la main), puis remet tout à 30 i/s.
- `promo.html` : la composition (carton titre en obsidienne, l'enregistrement dans un téléphone ou une fenêtre,
  sous-titres posés sur les moments du parcours, carton final : logo Bird, « Brief du matin », « Rapprocher la puissance
  du besoin. », askbird.io). Polices Plus Jakarta Sans et DM Sans de `site/assets/fonts/` (SIL OFL 1.1).
- `render.js` : rend `promo.html` image par image, ajoute le son, encode ; mode `site` pour la boucle du site.
- `audio.py` : le son, généré note à note, normalisé à −16 LUFS.

Les images intermédiaires restent dans `$WORK`, jamais dans le dépôt. Les masters restent ici (moins de 25 Mo chacun),
jamais dans `birds/web/static` (budget de poids de l'application).
