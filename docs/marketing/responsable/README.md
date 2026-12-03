# Bird responsable : campagne vidéo LinkedIn

Cinq films et un carrousel autour d'une idée : **Bird, c'est l'ambition d'aligner le besoin avec les ressources
disponibles.** Une nouvelle consommation est née ; il faut la maîtriser et, surtout, être responsable : le juste niveau
de réflexion pour chaque demande (Mode Réflexion en Auto), l'empreinte affichée sous chaque réponse, des modèles légers,
conçus en France, construits pour les ressources d'aujourd'hui et installés où l'énergie convient ; et notre ambition,
à terme, d'investir dans une énergie renouvelable.

- Storyboard minuté, film par film : [`STORYBOARD.md`](STORYBOARD.md)
- Textes des publications FR et EN, calendrier, ligne musique : [`posts.md`](posts.md)

## Fichiers

| Fichier | Contenu |
| --- | --- |
| `responsable-1-manifeste-{4x5,9x16,16x9}.mp4` | Film 1, le manifeste (48 s) |
| `responsable-2-oiseau-{4x5,9x16,16x9}.mp4` | Film 2, le juste oiseau : le Mode Réflexion en Auto (30 s) |
| `responsable-3-mesurer-{4x5,9x16,16x9}.mp4` | Film 3, maîtriser c'est mesurer : l'empreinte (26 s) |
| `responsable-4-energie-{4x5,9x16,16x9}.mp4` | Film 4, là où l'énergie vous convient (28 s) |
| `responsable-5-quotidien-{4x5,9x16,16x9}.mp4` | Film 5, le quotidien sans mobiliser un géant (32 s) |
| `responsable-N-*-en-4x5.mp4` | Versions anglaises (capture refaite avec l'interface en anglais), en 4:5 seulement (format du fil) ; 9:16 et 16:9 : `FILM_LANG=en … compose all 9x16` |
| `responsable-N-*-cover.jpg` | Couverture de chaque film (image 0 en 4:5, la phrase d'accroche entière) |
| `srt/responsable-N-*.{fr,en}.srt` | Sous-titres de chaque film, français et anglais |
| `carrousel/carrousel-{1..7}.jpg`, `carrousel/responsable-carrousel.pdf` | Carrousel de 7 cartes 1080 × 1350 et son PDF (post « document ») ; `-en` en anglais |
| `capture.js` | Capture image par image de la vraie interface (serveur de démonstration, temps virtuel de Chromium) |
| `edit.js` | Le montage des cinq films : plans sur la grille de 120 BPM, caméras, textes FR et EN, repères du son, `.srt` |
| `film.html` | La composition (motif des deux lignes, lieux, horizon, plans d'application, carton final) |
| `carousel.html` | Les 7 cartes du carrousel |
| `render.js` | Capture, rendu, vérification du zoom, encodage, son, mux, couvertures, `.srt`, carrousel, images de contrôle |
| `audio.py` | La bande-son, générée note à note (rien à créditer), −14 LUFS |

Formats : **4:5** (1080 × 1350) pour le fil, **9:16** (1080 × 1920) pour les stories (tout ce qui compte au-dessus
de y = 1610), **16:9** (1920 × 1080) pour la page entreprise et le site. H.264 High niveau 4.1, yuv420p, BT.709,
30 i/s, CRF 19 plafonné à 2,8 Mb/s, AAC 192 kb/s 48 kHz, `+faststart`, moins de 25 Mo chacun. Ce sont des masters :
ils restent ici, jamais dans `birds/web/static`.

Même chaîne que les films précédents (`../global/`, `../bird-film/`), copiée ici et adaptée, sans rien modifier
là-bas.

## Refaire la campagne

Prérequis : Playwright préinstallé (`require('playwright')`), `ffmpeg`, le `.venv` du dépôt pour le serveur de
démonstration (`PYTHON`), un Python avec numpy pour le son (`AUDIO_PY`, par défaut `python3`).

```bash
# tout : deux serveurs de démonstration lancés ici (ports 9743 et 9744, BIRD_DEMO_DELAY=4 et 16, BIRD_RATE_LIMIT=0),
# capture de toutes les scènes, puis les cinq films dans les trois formats
RESP_WORK=/tmp/bird-responsable node docs/marketing/responsable/render.js

# pas à pas, avec des serveurs déjà lancés (jamais --demo-energy)
BIRD_RATE_LIMIT=0 BIRD_DEMO_DELAY=4  .venv/bin/python scripts/serve.py --demo --port 9743 &
BIRD_RATE_LIMIT=0 BIRD_DEMO_DELAY=16 .venv/bin/python scripts/serve.py --demo --port 9744 &
export BIRD_URL=http://127.0.0.1:9743/ BIRD_URL_SLOW=http://127.0.0.1:9744/ RESP_WORK=/tmp/bird-responsable
node docs/marketing/responsable/render.js capture                      # les 13 scènes (FILM_LANG=en : en anglais)
node docs/marketing/responsable/render.js capture fp agent             # refilmer certaines scènes
node docs/marketing/responsable/render.js compose manifeste            # un film, les 3 formats, son, mux, revue
node docs/marketing/responsable/render.js compose all 4x5              # tous les films, un format
node docs/marketing/responsable/render.js stills oiseau 0,9.5 9x16     # quelques images pour vérifier
node docs/marketing/responsable/render.js audio all                    # le son seul, re-mux
node docs/marketing/responsable/render.js review all                   # 1 image/s de chaque master, à regarder
node docs/marketing/responsable/render.js covers                       # couvertures (image 0, 4:5)
node docs/marketing/responsable/render.js srt                          # sous-titres FR et EN
node docs/marketing/responsable/render.js carousel                     # carrousel (JPEG + PDF)
FILM_LANG=en node docs/marketing/responsable/render.js compose all 4x5 # la version anglaise
```

Dans un worktree dont le `.venv` est ailleurs : `PYTHON=/chemin/vers/.venv/bin/python` (le serveur reçoit
`PYTHONPATH` = ce dépôt, donc il sert bien le code du worktree). Les images intermédiaires restent dans `RESP_WORK`,
jamais dans le dépôt ; `review` y dépose `review/<film>-<langue>-<format>/` (une image par seconde).

## Ce que montrent les films, honnêtement

- **L'interface réelle** de Bird, filmée sur le serveur de démonstration : vraies demandes tapées dans la vraie zone
  de message, vraies réponses du mode démo. Chaque plan d'application porte « Interface réelle · scénario de
  démonstration » (EN « Real interface · demo scenario ») et la précision du plan : « contenu d'exemple scripté »,
  « pages et acteurs fictifs », « valeurs de démonstration masquées », « titres d'exemple floutés », « données
  OpenStreetMap enregistrées », « bêta ».
- **Les oiseaux** sont ceux que l'interface a affichés : « Bird prend son vol en Colibri… » pour « Merci pour
  l'envoi ! », Hirondelle pour la réponse à Camille, « Bird a pris son vol en Faucon · Précis » pour le calcul
  d'abonnement. La grande recherche passe par le Mode Agent (« Mode Agent activé ») ; le film 2 la classe au niveau
  Endurance, comme le menu (« Tâches longues : Mode Agent »), sans incruster de nom d'oiseau. En démo, le choix Auto
  vient de l'heuristique du serveur de démonstration ; dans l'application réelle, c'est le modèle : les textes disent
  seulement « Bird choisit ».
- **Aucun chiffre** d'énergie, d'eau, d'émissions, de vitesse, de matériel ni de taille à l'écran (décision du
  2 décembre 2026, « Chiffres interdits », `site/README.md`) : le serveur n'est jamais lancé avec `--demo-energy` ;
  sur l'empreinte, toutes les valeurs sont floutées à la capture, seuls les noms des sources et leurs licences restent
  lisibles ; les éléments de la page Empreinte qui parlent de carte graphique sont masqués. Pas d'eau, de goutte ni de
  château d'eau, et aucun des anciens visuels « goutte ». Le grand cercle et le point sont une image (« un très grand
  modèle », « Bird »), sans rapport chiffré.
- **Le renouvelable** est toujours une ambition : « Notre ambition », « À terme ». Aucun investissement, partenaire,
  site, fournisseur ni client n'est cité ; aucune année cible. Les lieux (Chez vous, Votre serveur, Solaire,
  Hydraulique, Éolien) sont des catégories, pas des sites.
- **Retouches de capture (toutes, dans `capture.js`)** : compteurs du démo masqués (`.live-time`, `.crew-time`,
  `.crew-now-time`, `.steps-time`, `.step-status .num`, `.receipt-fold` hors scène empreinte, `.tag-scripted`),
  bouton « Aller à la fin » (`#btn-jump`) et ligne de démo de l'accueil (`#demo-note`) masqués ; valeurs de
  l'empreinte floutées ; titres du brief floutés ; commande d'installation de Bird local floutée ; pointeur dessiné aux positions réelles de la souris ; barres de
  défilement masquées. Le résumé replié du Mode Agent (il donne une durée) n'est jamais à l'image. Les styles passent
  par une feuille construite (`adoptedStyleSheets`) : la CSP stricte de l'app reste active.
- **Ce qui n'est jamais à l'image** : le badge du modèle dans l'en-tête de l'app (il donne une taille) ; toutes les
  caméras restent sous l'en-tête. La réponse du démo au « Merci pour l'envoi ! » (le texte d'accueil du démo) n'est pas
  montrée : le plan Colibri s'arrête sur « Bird prend son vol en Colibri… » et sa légende parle du niveau choisi
  (« Le plus léger des oiseaux »), pas d'une réponse.
- **Typographie** : en français, espace insécable avant « : » et fine insécable avant « ? ! ; » (films, `.srt`,
  carrousel, textes des publications).
- **Le temps** : le montage raccourcit les attentes et accélère le Mode Agent ; aucun texte ne parle de vitesse.
- **Le cadrage** : captures en 2× ; la caméra ne grossit jamais un pixel au-delà de 1:1 (vérifié à chaque rendu).
- **Le logo** : les tracés de `site/assets/mark.svg`. Polices Plus Jakarta Sans et DM Sans de
  `birds/web/static/type/` (SIL OFL 1.1).
- **Le son** : généré par `audio.py` (nappe en ré majeur, grosse caisse feutrée, arpège, cloches), 120 BPM, coupes sur
  les premiers temps ; aucune musique ni échantillon sous droits, rien à créditer (voir `posts.md`).

## Avant de publier

Regarder une image par seconde (`render.js review`) et les coupes (`render.js stills` aux temps de coupe) : aucune
valeur en Wh, g CO2, mL ou tokens lisible, aucun chronomètre, aucune durée du Mode Agent, aucun bloc « Carte
graphique », aucun texte coupé, la bande basse du 9:16 libre. Vérifier les masters avec `ffprobe` (H.264 High 4.1,
yuv420p, 30 i/s, AAC, `+faststart`) et le niveau sonore (−14 LUFS).

## Pièges connus (capture)

- Pas d'émulation de fuseau horaire ni de thème en temps virtuel : elles bloquent le compositeur.
- Le pointeur quitte le bouton d'envoi juste après le clic (posé dessus pendant qu'il devient « Arrêter », il bloque
  le compositeur).
- La ligne « Bird prend son vol en Colibri… » ne dure qu'un instant dans le script du démo : la scène Colibri est
  filmée sur le second serveur, ralenti 16 fois, pour qu'elle reste lisible.
- Si une capture d'écran tarde, `capture.js` laisse passer 150 ms de temps réel et réessaie (« screenshot retry »).
