# Kit presse Bird : visuels

**Droits d'usage : libre de droits pour la presse, citer Bird.** Tous les fichiers de ce dossier peuvent être
reproduits dans un article, un reportage ou une émission consacrés à Bird, en citant « Bird » (ou « askbird.io »).
Les logos s'utilisent tels quels : pas de déformation, de recoloration ni d'effet (voir la planche « zone de protection »).
Pour tout autre usage (publicité, produit dérivé) : [À compléter : contact presse, adresse et téléphone].

- **Logos** : les fichiers officiels de Bird (`birds/web/static/brand/`), l'oiseau à deux ailes et le mot-symbole.
  « dark-on-light » = oiseau bleu nuit #0B1B3F pour fond clair ; « light-on-dark » = oiseau #F2F4F8 pour fond sombre.
- **Captures** : application réelle (`scripts/serve.py --demo`, Chromium, échelle 2, thèmes clair et sombre), recadrées
  au plus près du module. Comme pour les captures du site (`site/README.md`, « Captures et scènes »), les mentions
  propres au mode démo sont masquées (« démo », « scripté », bandeau démo du Studio, illustration de démonstration) ;
  dans le brief du matin, la rubrique « À la une » de la démo (titres fictifs) est masquée. Rien n'est ajouté ni retouché :
  les cartes affichent les données publiques enregistrées par la démo, avec leur source et leur licence
  (Eurostat, OpenAlex, MET Norway, calendrier.api.gouv.fr, data.education.gouv.fr, BCE). Les chiffres de la carte
  Empreinte sont l'estimation de Bird appliquée aux tokens de l'échange affiché.
- **Visuels** : en-tête 1600 × 900 (et 3200 × 1800) en thème sombre et clair, image de partage 1200 × 630, au design
  system de Bird (Plus Jakarta Sans et DM Sans, licence SIL OFL ; obsidienne #0D0D10 / #141418 / azur #93C5FD ;
  clair #FAFAFC / encre #0D0D10 / cobalt #1D4ED8). Les écrans qu'ils montrent sont les captures ci-dessous.
- **Règles de la planche « zone de protection »** (zone = la moitié de la hauteur de l'oiseau ; tailles minimales
  24 px et 96 px) : proposition du kit presse, [À compléter : validation par le propriétaire de la marque].

Refaire les fichiers (Playwright préinstallé, jamais `playwright install`) :

```sh
BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --demo-energy --port 8857 &
BIRD_URL=http://127.0.0.1:8857/ OUT=/tmp/press-shots node press/src/capture.js   # captures brutes
.venv/bin/python press/src/optimize.py /tmp/press-shots                          # PNG + WebP, copies web
node press/src/render.js                                                         # logos PNG, planche, visuels
.venv/bin/python press/src/optimize.py /tmp/press-shots                          # exports des visuels rendus
```

Sources : `press/src/` (`capture.js`, `render.js`, `optimize.py`, `hero.html`, `og.html`, `clear-space.html`).

### Logos, SVG

| Fichier | Dimensions | Poids | Usage |
|---|---|---|---|
| `press/logos/svg/bird-logo-horizontal-dark-on-light.svg` | vectoriel (188.5 × 60) | 1 Ko | Logo horizontal, sur fond clair (oiseau #0B1B3F) ; impression, grands formats |
| `press/logos/svg/bird-logo-horizontal-light-on-dark.svg` | vectoriel (188.5 × 60) | 1 Ko | Logo horizontal, sur fond sombre (oiseau #F2F4F8) ; impression, grands formats |
| `press/logos/svg/bird-logo-stacked-dark-on-light.svg` | vectoriel (150 × 194) | 1 Ko | Logo vertical « Bird S 4B », sur fond clair (oiseau #0B1B3F) ; impression, grands formats |
| `press/logos/svg/bird-logo-stacked-light-on-dark.svg` | vectoriel (150 × 194) | 1 Ko | Logo vertical « Bird S 4B », sur fond sombre (oiseau #F2F4F8) ; impression, grands formats |
| `press/logos/svg/bird-mark-dark-on-light.svg` | vectoriel (64 × 56) | < 1 Ko | Oiseau seul, sur fond clair (oiseau #0B1B3F) ; impression, grands formats |
| `press/logos/svg/bird-mark-light-on-dark.svg` | vectoriel (64 × 56) | < 1 Ko | Oiseau seul, sur fond sombre (oiseau #F2F4F8) ; impression, grands formats |

### Logos, PNG (fond transparent, plus grand côté 512 / 1024 / 2048 px)

| Fichier | Dimensions | Poids | Usage |
|---|---|---|---|
| `press/logos/png/bird-logo-horizontal-dark-on-light-512.png` | 512 × 163 px | 11 Ko | Web et bureautique, sur fond clair |
| `press/logos/png/bird-logo-horizontal-dark-on-light-1024.png` | 1024 × 326 px | 24 Ko | Web et bureautique, sur fond clair |
| `press/logos/png/bird-logo-horizontal-dark-on-light-2048.png` | 2048 × 652 px | 53 Ko | Web et bureautique, sur fond clair |
| `press/logos/png/bird-logo-horizontal-light-on-dark-512.png` | 512 × 163 px | 11 Ko | Web et bureautique, sur fond sombre |
| `press/logos/png/bird-logo-horizontal-light-on-dark-1024.png` | 1024 × 326 px | 23 Ko | Web et bureautique, sur fond sombre |
| `press/logos/png/bird-logo-horizontal-light-on-dark-2048.png` | 2048 × 652 px | 51 Ko | Web et bureautique, sur fond sombre |
| `press/logos/png/bird-logo-stacked-dark-on-light-512.png` | 396 × 512 px | 18 Ko | Web et bureautique, sur fond clair |
| `press/logos/png/bird-logo-stacked-dark-on-light-1024.png` | 792 × 1024 px | 39 Ko | Web et bureautique, sur fond clair |
| `press/logos/png/bird-logo-stacked-dark-on-light-2048.png` | 1584 × 2048 px | 87 Ko | Web et bureautique, sur fond clair |
| `press/logos/png/bird-logo-stacked-light-on-dark-512.png` | 396 × 512 px | 17 Ko | Web et bureautique, sur fond sombre |
| `press/logos/png/bird-logo-stacked-light-on-dark-1024.png` | 792 × 1024 px | 37 Ko | Web et bureautique, sur fond sombre |
| `press/logos/png/bird-logo-stacked-light-on-dark-2048.png` | 1584 × 2048 px | 83 Ko | Web et bureautique, sur fond sombre |
| `press/logos/png/bird-mark-dark-on-light-512.png` | 512 × 448 px | 14 Ko | Web et bureautique, sur fond clair |
| `press/logos/png/bird-mark-dark-on-light-1024.png` | 1024 × 896 px | 31 Ko | Web et bureautique, sur fond clair |
| `press/logos/png/bird-mark-dark-on-light-2048.png` | 2048 × 1792 px | 71 Ko | Web et bureautique, sur fond clair |
| `press/logos/png/bird-mark-light-on-dark-512.png` | 512 × 448 px | 13 Ko | Web et bureautique, sur fond sombre |
| `press/logos/png/bird-mark-light-on-dark-1024.png` | 1024 × 896 px | 30 Ko | Web et bureautique, sur fond sombre |
| `press/logos/png/bird-mark-light-on-dark-2048.png` | 2048 × 1792 px | 68 Ko | Web et bureautique, sur fond sombre |

### Zone de protection

| Fichier | Dimensions | Poids | Usage |
|---|---|---|---|
| `press/logos/bird-logo-zone-de-protection.png` | 3200 × 2000 px | 237 Ko | Planche des règles d'usage du logo (zone de protection, taille minimale, couleurs) |
| `press/logos/bird-logo-zone-de-protection.pdf` | 1 page, 1600 × 1000 px | 60 Ko | La même planche en PDF |

### Captures d'écran (application réelle, échelle 2)

| Fichier | Dimensions | Poids | Usage |
|---|---|---|---|
| `press/screenshots/png/bird-chat-empty-light.png` | 2880 × 1800 px | 244 Ko | Accueil du chat, conversation vide (vue bureau 1440 × 900) · thème clair |
| `press/screenshots/webp/bird-chat-empty-light.webp` | 2880 × 1800 px | 105 Ko | Accueil du chat, conversation vide (vue bureau 1440 × 900) · thème clair |
| `press/screenshots/png/bird-chat-empty-dark.png` | 2880 × 1800 px | 244 Ko | Accueil du chat, conversation vide (vue bureau 1440 × 900) · thème sombre |
| `press/screenshots/webp/bird-chat-empty-dark.webp` | 2880 × 1800 px | 104 Ko | Accueil du chat, conversation vide (vue bureau 1440 × 900) · thème sombre |
| `press/screenshots/png/bird-deck-canvas-light.png` | 2880 × 1800 px | 683 Ko | Présentation générée dans le canevas : diapositives modifiables, export .pptx · thème clair |
| `press/screenshots/webp/bird-deck-canvas-light.webp` | 2880 × 1800 px | 148 Ko | Présentation générée dans le canevas : diapositives modifiables, export .pptx · thème clair |
| `press/screenshots/png/bird-deck-canvas-dark.png` | 2880 × 1800 px | 680 Ko | Présentation générée dans le canevas : diapositives modifiables, export .pptx · thème sombre |
| `press/screenshots/webp/bird-deck-canvas-dark.webp` | 2880 × 1800 px | 145 Ko | Présentation générée dans le canevas : diapositives modifiables, export .pptx · thème sombre |
| `press/screenshots/png/bird-sourced-answer-light.png` | 1584 × 2410 px | 398 Ko | Réponse sourcée : publications scientifiques (données OpenAlex, CC0), citations numérotées · thème clair |
| `press/screenshots/webp/bird-sourced-answer-light.webp` | 1584 × 2410 px | 223 Ko | Réponse sourcée : publications scientifiques (données OpenAlex, CC0), citations numérotées · thème clair |
| `press/screenshots/png/bird-sourced-answer-dark.png` | 1584 × 2410 px | 404 Ko | Réponse sourcée : publications scientifiques (données OpenAlex, CC0), citations numérotées · thème sombre |
| `press/screenshots/webp/bird-sourced-answer-dark.webp` | 1584 × 2410 px | 215 Ko | Réponse sourcée : publications scientifiques (données OpenAlex, CC0), citations numérotées · thème sombre |
| `press/screenshots/png/bird-chart-light.png` | 1584 × 1744 px | 188 Ko | Graphique tiré d'une source publique (Eurostat, réutilisation autorisée avec mention de la source) · thème clair |
| `press/screenshots/webp/bird-chart-light.webp` | 1584 × 1744 px | 107 Ko | Graphique tiré d'une source publique (Eurostat, réutilisation autorisée avec mention de la source) · thème clair |
| `press/screenshots/png/bird-chart-dark.png` | 1584 × 1744 px | 194 Ko | Graphique tiré d'une source publique (Eurostat, réutilisation autorisée avec mention de la source) · thème sombre |
| `press/screenshots/webp/bird-chart-dark.webp` | 1584 × 1744 px | 99 Ko | Graphique tiré d'une source publique (Eurostat, réutilisation autorisée avec mention de la source) · thème sombre |
| `press/screenshots/png/bird-morning-brief-light.png` | 1584 × 1374 px | 174 Ko | Brief du matin : météo (MET Norway, CC BY 4.0), calendrier (Licence Ouverte 2.0), taux de référence BCE · thème clair |
| `press/screenshots/webp/bird-morning-brief-light.webp` | 1584 × 1374 px | 83 Ko | Brief du matin : météo (MET Norway, CC BY 4.0), calendrier (Licence Ouverte 2.0), taux de référence BCE · thème clair |
| `press/screenshots/png/bird-morning-brief-dark.png` | 1584 × 1374 px | 176 Ko | Brief du matin : météo (MET Norway, CC BY 4.0), calendrier (Licence Ouverte 2.0), taux de référence BCE · thème sombre |
| `press/screenshots/webp/bird-morning-brief-dark.webp` | 1584 × 1374 px | 81 Ko | Brief du matin : météo (MET Norway, CC BY 4.0), calendrier (Licence Ouverte 2.0), taux de référence BCE · thème sombre |
| `press/screenshots/png/bird-footprint-light.png` | 1596 × 1664 px | 237 Ko | Empreinte d'une réponse : énergie, eau, émissions, équivalents sourcés (ADEME, EPA) · thème clair |
| `press/screenshots/webp/bird-footprint-light.webp` | 1596 × 1664 px | 126 Ko | Empreinte d'une réponse : énergie, eau, émissions, équivalents sourcés (ADEME, EPA) · thème clair |
| `press/screenshots/png/bird-footprint-dark.png` | 1596 × 1664 px | 237 Ko | Empreinte d'une réponse : énergie, eau, émissions, équivalents sourcés (ADEME, EPA) · thème sombre |
| `press/screenshots/webp/bird-footprint-dark.webp` | 1596 × 1664 px | 120 Ko | Empreinte d'une réponse : énergie, eau, émissions, équivalents sourcés (ADEME, EPA) · thème sombre |
| `press/screenshots/png/bird-reasoning-light.png` | 1596 × 1008 px | 115 Ko | Niveaux de réflexion : cinq oiseaux, du Colibri à l'Albatros · thème clair |
| `press/screenshots/webp/bird-reasoning-light.webp` | 1596 × 1008 px | 48 Ko | Niveaux de réflexion : cinq oiseaux, du Colibri à l'Albatros · thème clair |
| `press/screenshots/png/bird-reasoning-dark.png` | 1596 × 1008 px | 112 Ko | Niveaux de réflexion : cinq oiseaux, du Colibri à l'Albatros · thème sombre |
| `press/screenshots/webp/bird-reasoning-dark.webp` | 1596 × 1008 px | 45 Ko | Niveaux de réflexion : cinq oiseaux, du Colibri à l'Albatros · thème sombre |
| `press/screenshots/png/bird-studio-light.png` | 2880 × 1800 px | 242 Ko | Bird AI Studio : création d'un agent (consignes, outils, compétences, serveurs MCP) · thème clair |
| `press/screenshots/webp/bird-studio-light.webp` | 2880 × 1800 px | 117 Ko | Bird AI Studio : création d'un agent (consignes, outils, compétences, serveurs MCP) · thème clair |
| `press/screenshots/png/bird-studio-dark.png` | 2880 × 1800 px | 243 Ko | Bird AI Studio : création d'un agent (consignes, outils, compétences, serveurs MCP) · thème sombre |
| `press/screenshots/webp/bird-studio-dark.webp` | 2880 × 1800 px | 115 Ko | Bird AI Studio : création d'un agent (consignes, outils, compétences, serveurs MCP) · thème sombre |

### Visuels

| Fichier | Dimensions | Poids | Usage |
|---|---|---|---|
| `press/visuals/bird-hero-1600x900-dark.png` | 1600 × 900 px | 273 Ko | Visuel d'en-tête d'article, thème sombre |
| `press/visuals/bird-hero-1600x900-dark.webp` | 1600 × 900 px | 66 Ko | Visuel d'en-tête d'article, thème sombre |
| `press/visuals/bird-hero-1600x900-light.png` | 1600 × 900 px | 262 Ko | Visuel d'en-tête d'article, thème clair |
| `press/visuals/bird-hero-1600x900-light.webp` | 1600 × 900 px | 70 Ko | Visuel d'en-tête d'article, thème clair |
| `press/visuals/bird-hero-3200x1800-dark.png` | 3200 × 1800 px | 762 Ko | Visuel d'en-tête d'article, thème sombre (haute définition) |
| `press/visuals/bird-hero-3200x1800-dark.webp` | 3200 × 1800 px | 160 Ko | Visuel d'en-tête d'article, thème sombre (haute définition) |
| `press/visuals/bird-hero-3200x1800-light.png` | 3200 × 1800 px | 698 Ko | Visuel d'en-tête d'article, thème clair (haute définition) |
| `press/visuals/bird-hero-3200x1800-light.webp` | 3200 × 1800 px | 168 Ko | Visuel d'en-tête d'article, thème clair (haute définition) |
| `press/visuals/bird-og-1200x630.png` | 1200 × 630 px | 180 Ko | Image de partage (Open Graph : réseaux sociaux, messageries) |
| `press/visuals/bird-og-1200x630.webp` | 1200 × 630 px | 26 Ko | Image de partage (Open Graph : réseaux sociaux, messageries) |

### Copies web du site (`site/assets/presse/`, WebP de 1600 px de large au plus)

| Fichier | Dimensions | Poids | Usage |
|---|---|---|---|
| `site/assets/presse/bird-chart-dark.webp` | 1584 × 1744 px | 80 Ko | Page Presse du site : version allégée du fichier maître de `press/` |
| `site/assets/presse/bird-chart-light.webp` | 1584 × 1744 px | 84 Ko | Page Presse du site : version allégée du fichier maître de `press/` |
| `site/assets/presse/bird-chat-empty-dark.webp` | 1600 × 1000 px | 43 Ko | Page Presse du site : version allégée du fichier maître de `press/` |
| `site/assets/presse/bird-chat-empty-light.webp` | 1600 × 1000 px | 44 Ko | Page Presse du site : version allégée du fichier maître de `press/` |
| `site/assets/presse/bird-deck-canvas-dark.webp` | 1600 × 1000 px | 59 Ko | Page Presse du site : version allégée du fichier maître de `press/` |
| `site/assets/presse/bird-deck-canvas-light.webp` | 1600 × 1000 px | 58 Ko | Page Presse du site : version allégée du fichier maître de `press/` |
| `site/assets/presse/bird-footprint-dark.webp` | 1596 × 1664 px | 96 Ko | Page Presse du site : version allégée du fichier maître de `press/` |
| `site/assets/presse/bird-footprint-light.webp` | 1596 × 1664 px | 101 Ko | Page Presse du site : version allégée du fichier maître de `press/` |
| `site/assets/presse/bird-hero-dark.webp` | 1600 × 900 px | 56 Ko | Page Presse du site : version allégée du fichier maître de `press/` |
| `site/assets/presse/bird-hero-light.webp` | 1600 × 900 px | 58 Ko | Page Presse du site : version allégée du fichier maître de `press/` |
| `site/assets/presse/bird-morning-brief-dark.webp` | 1584 × 1374 px | 66 Ko | Page Presse du site : version allégée du fichier maître de `press/` |
| `site/assets/presse/bird-morning-brief-light.webp` | 1584 × 1374 px | 68 Ko | Page Presse du site : version allégée du fichier maître de `press/` |
| `site/assets/presse/bird-og-1200x630.png` | 1200 × 630 px | 180 Ko | Page Presse du site : version allégée du fichier maître de `press/` |
| `site/assets/presse/bird-reasoning-dark.webp` | 1596 × 1008 px | 36 Ko | Page Presse du site : version allégée du fichier maître de `press/` |
| `site/assets/presse/bird-reasoning-light.webp` | 1596 × 1008 px | 39 Ko | Page Presse du site : version allégée du fichier maître de `press/` |
| `site/assets/presse/bird-sourced-answer-dark.webp` | 1584 × 2410 px | 175 Ko | Page Presse du site : version allégée du fichier maître de `press/` |
| `site/assets/presse/bird-sourced-answer-light.webp` | 1584 × 2410 px | 181 Ko | Page Presse du site : version allégée du fichier maître de `press/` |
| `site/assets/presse/bird-studio-dark.webp` | 1600 × 1000 px | 48 Ko | Page Presse du site : version allégée du fichier maître de `press/` |
| `site/assets/presse/bird-studio-light.webp` | 1600 × 1000 px | 47 Ko | Page Presse du site : version allégée du fichier maître de `press/` |
