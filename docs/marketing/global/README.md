# Bird, film global : vidéos LinkedIn

Le film promotionnel « global » de Bird (59 s) : l'idée d'abord, en motion design dessiné (une IA n'a pas à être
gigantesque, petit par conviction, léger et installable où l'on veut, conçu en France), puis un montage rapide de ce
que fait Bird, filmé dans la vraie interface, puis la confiance et la signature. Sous-titres en français : LinkedIn
lance les vidéos sans le son. Storyboard minuté : [`STORYBOARD.md`](STORYBOARD.md).

| Fichier | Format | Usage |
| --- | --- | --- |
| `bird-global-4x5.mp4` | 1080 × 1350 | fil LinkedIn (format conseillé) |
| `bird-global-9x16.mp4` | 1080 × 1920 | stories, mobile plein écran |
| `bird-global-16x9.mp4` | 1920 × 1080 | paysage (page entreprise, présentation, site) |

H.264 High niveau 4.1, yuv420p, BT.709, 30 i/s, débit plafonné (moins de 25 Mo chacun), AAC 192 kb/s 48 kHz,
`+faststart`. Durées et poids : voir le message de commit, ou `ffprobe`. Ce sont des masters : ils restent ici, jamais
dans `birds/web/static` (budget de poids de l'application).

Même chaîne que les films précédents, copiée ici et non modifiée là-bas : la capture image par image et le montage de
`../bird-film/`, le son généré de `../brief/` et `../deck/`.

## Ce que montre la vidéo, honnêtement

- **L'interface réelle** de Bird, filmée sur le serveur de démonstration (`scripts/serve.py --demo`) : vraies
  demandes envoyées par la vraie zone de message, vraies réponses du mode démo (fiches, canevas, carte, tableau du
  Mode Agent). Rien n'est redessiné. La mention « Interface réelle · scénario de démonstration » est à l'écran pendant
  chaque plan d'application, avec la précision du plan (« titres fictifs », « contenu d'exemple scripté », « fiche
  Wikipédia enregistrée », « données OpenStreetMap enregistrées », « pages et acteurs fictifs »).
- Les marques du mode démo **restent visibles** : « Bird S 4B · démo » en haut, « Exemples fictifs » sur les titres du brief, « Exemple de démonstration (contenu
  scripté) » sur la couverture du deck, « scénario de démonstration » sur le Mode Agent.
- **Retouches (toutes)** : les compteurs du mode démo sont masqués par une feuille de style ajoutée à la capture
  (`capture.js`) : le « 1 s, 2 s » qui court pendant que Bird écrit (`.live-time`), les chronos du tableau du Mode
  Agent (`.crew-time`, `.crew-now-time`), le total des étapes et le temps de chaque étape (`.steps-time`, `.step-status .num`) et le reçu tokens / temps sous chaque
  réponse (`.receipt-fold`). Sont masqués aussi le bouton rond « Aller à la fin » (`#btn-jump`), qui flotte sur la
  réponse, et la ligne « Mode démo : réponses écrites à l'avance » de l'accueil (`#demo-note`) : la mention du film
  « Interface réelle · scénario de démonstration » la remplace sur chaque plan d'application. Le résumé replié du Mode Agent, qui donne la durée du travail, n'est jamais à l'image :
  le plan s'arrête avant (repère `folded`). Le pointeur est dessiné aux positions réelles de la souris (Chromium sans
  tête n'en affiche pas) ; il est masqué là où il ne fait que se reposer. Barres de défilement masquées.
- **Le temps** : le montage raccourcit les attentes (de l'envoi à la réponse) et accélère le travail du Mode Agent
  (environ 3 fois) et l'écriture du deck pour tenir 4 s par plan. Aucun sous-titre ne parle de vitesse.
- **Les chiffres** : le seul nombre ajouté par le film est « environ 100 fois plus petit qu'un grand modèle ». Le
  dessin le respecte : le point de Bird a un rayon dix fois plus petit que le grand cercle, donc une surface cent fois
  plus petite. Tous les autres nombres à l'écran sont ceux de l'interface (météo, chiffres du deck d'exemple,
  graphique des chiffres de la demande, fiche Wikipédia, distances, compteurs du tableau de l'équipe). Aucun chiffre
  d'énergie, de matériel, de modèle de base ni de lieu d'exécution ; aucune comparaison nommant une autre IA ; aucune
  date de lancement.
- **« Qui était Marie Curie ? »** : le mode démo n'a pas cette fiche (il répond qu'elle ne fait pas partie de
  l'enregistrement). Le plan « recherche sourcée » utilise donc la fiche encyclopédique que la démo enregistre,
  « C'est quoi l'Unesco ? » : extrait de Wikipédia, faits Wikidata, source et licences (CC BY-SA 4.0, CC0) à l'écran.
- **Le graphique** n'est pas survolé : son infobulle s'écrit avec un tiret cadratin, que le film n'affiche pas.
- **Le cadrage** : captures en 2× (1440 × 900 px CSS → 2880 × 1800) ; la caméra ne grossit jamais un pixel au-delà
  de 1:1 (`render.js` le vérifie à chaque rendu). En 9:16, tout ce qui compte reste au-dessus de y = 1610.
- **Le logo** est celui de Bird : les tracés de `site/assets/mark.svg`, jamais un autre.
- **Le son** est généré note à note par `audio.py` (nappe en ré majeur, grosse caisse feutrée, shaker, arpège pincé,
  cloches, impacts), sur une grille de 120 BPM où tombent toutes les coupes : aucune musique ni échantillon sous
  droits, rien à créditer. Normalisé à −16 LUFS intégrés (deux passes, gain linéaire), crête vraie ≤ −1,5 dBTP.
- Polices Plus Jakarta Sans et DM Sans de `birds/web/static/type/` (SIL OFL 1.1).

## Refaire les vidéos

Prérequis : Playwright préinstallé (`require('playwright')`, jamais `playwright install`), `ffmpeg`, le `.venv` du
dépôt pour le serveur de démonstration (`PYTHON`), un Python avec numpy pour le son (`AUDIO_PY`, par défaut
`python3`).

```bash
# tout d'un coup : serveur de démonstration lancé ici (BIRD_DEMO_DELAY=4, BIRD_RATE_LIMIT=0), capture, montage, son
GLOBAL_WORK=/tmp/bird-global node docs/marketing/global/render.js

# ou pas à pas, avec un serveur déjà lancé
BIRD_RATE_LIMIT=0 BIRD_DEMO_DELAY=4 .venv/bin/python scripts/serve.py --demo --port 9391 &
BIRD_URL=http://127.0.0.1:9391/ GLOBAL_WORK=/tmp/bird-global node docs/marketing/global/render.js capture
GLOBAL_WORK=/tmp/bird-global node docs/marketing/global/render.js stills 0,7.5,24.5 9x16   # quelques images
GLOBAL_WORK=/tmp/bird-global node docs/marketing/global/render.js compose                  # les 3 formats
GLOBAL_WORK=/tmp/bird-global node docs/marketing/global/render.js audio                    # le son seul, re-mux
GLOBAL_WORK=/tmp/bird-global node docs/marketing/global/render.js review                   # 1 image/s à regarder
```

Dans un worktree dont le `.venv` est ailleurs : `PYTHON=/chemin/vers/.venv/bin/python`.

- `capture.js` : filme chaque scène (accueil, brief, deck, graphique, fiche, carte, document, Mode Agent) image par
  image, l'horloge de la page en temps virtuel (chaque image avance la page de 1/30 s), et note les repères dans
  `meta.json`.
- `edit.js` : le montage sur la grille de 120 BPM : pour chaque plan, la table temps du film → temps de capture, la
  caméra, la légende ; et les repères du son.
- `film.html` : la composition (motion design de l'ouverture, plans d'application dans leur fenêtre, carton
  confiance, carton final).
- `render.js` : capture, rendu image par image, vérification du zoom, encodage, son, mux, images de contrôle.
- `audio.py` : le son, généré, −16 LUFS.

Les images intermédiaires restent dans `GLOBAL_WORK`, jamais dans le dépôt.

## Publier

Miniature : la première image (l'accroche, entière dès l'image 0). Avant de publier, regarder une image par seconde
(`render.js review`) et vérifier qu'aucun compteur du mode démo, aucun chiffre d'énergie ni aucun tiret cadratin
n'apparaît.
