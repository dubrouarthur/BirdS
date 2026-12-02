# Kit presse Bird : notes de fabrication (interne)

Document interne : il n'est ni dans le ZIP ni sous `site/`. Ce que reçoit la presse, c'est `LISEZ-MOI.txt` et
`FICHIERS.md` (liste publique : dimensions, poids, usage, crédits et licences), écrits par `press/src/kit.py`.
Droits d'usage publiés (FR et EN, dans `kit.py` et sur la page Presse) : reproduction autorisée pour un usage éditorial
consacré à Bird, avec la mention « Bird » ; données tierces des captures à créditer ; nom et logos = signes distinctifs
de Bird AI, usage éditorial sans modification, sans partenariat ni approbation. Les textes publics sont construits par
`docs.public()` : aucune ligne « [À compléter : …] » n'en sort. Le guide des porte-parole est dans `press/interne/`.

- **Logos** : les fichiers officiels de Bird (`birds/web/static/brand/`), l'oiseau à deux ailes et le mot-symbole.
  « dark-on-light » = oiseau bleu nuit #0B1B3F pour fond clair ; « light-on-dark » = oiseau #F2F4F8 pour fond sombre.
- **Captures** : interface réelle, scénario de démonstration (`scripts/serve.py --demo`, Chromium, échelle 2, thèmes clair et sombre), recadrées
  au plus près du module. Comme pour les captures du site (`site/README.md`, « Captures et scènes »), les mentions
  propres au mode démo sont masquées (« démo », « scripté », bandeau démo du Studio, illustration de démonstration) ;
  dans le brief du matin, la rubrique « À la une » de la démo (titres fictifs) est masquée. Rien n'est ajouté ni retouché :
  les cartes affichent les données publiques enregistrées par la démo, avec leur source et leur licence
  (Eurostat, OpenAlex, MET Norway, calendrier.api.gouv.fr, data.education.gouv.fr, BCE).
  Le kit ne montre aucun chiffre d'énergie ou d'eau par requête : la démo tourne sans `--demo-energy`, la carte
  Empreinte ne fait pas partie des captures, et la ligne tokens / temps sous une réponse scriptée (`.receipt-chip`),
  qui n'est pas une mesure, est masquée. Les légendes publiques le disent : « interface réelle, scénario de démonstration ».
- **Visuels** : en-tête 1600 × 900 (et 3200 × 1800) en thème sombre et clair, image de partage 1200 × 630, au design
  system de Bird (Plus Jakarta Sans et DM Sans, licence SIL OFL ; obsidienne #0D0D10 / #141418 / azur #93C5FD ;
  clair #FAFAFC / encre #0D0D10 / cobalt #1D4ED8). Les écrans qu'ils montrent sont les captures ci-dessous.
- **Planche « zone de protection »** (`press/logos/bird-logo-zone-de-protection.*` ; zone = la moitié de la hauteur de
  l'oiseau ; tailles minimales 24 px et 96 px) : proposition, [À compléter : validation par le propriétaire de la marque].
  Elle reste hors du ZIP et de la page tant qu'elle n'est pas validée.

Refaire les fichiers (Playwright préinstallé, jamais `playwright install`) :

```sh
BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 8857 &
BIRD_URL=http://127.0.0.1:8857/ OUT=/tmp/press-shots node press/src/capture.js   # captures brutes
.venv/bin/python press/src/optimize.py /tmp/press-shots                          # PNG + WebP, copies web
node press/src/render.js                                                         # logos PNG, planche, visuels
.venv/bin/python press/src/optimize.py /tmp/press-shots                          # exports des visuels rendus
.venv/bin/python press/src/docs.py /tmp/press-docs && node press/src/pdf.js /tmp/press-docs   # PDF publics
.venv/bin/python press/src/kit.py && .venv/bin/python press/src/page.py          # vignettes, ZIP, page Presse
```

Sources : `press/src/` (`capture.js`, `render.js`, `optimize.py`, `hero.html`, `og.html`, `clear-space.html`).

Tableau régénéré par `kit.py` (poids : 1 Ko = 1000 octets, comme la méthode de poids du site).

<!-- table:start -->
| Fichier | Dimensions | Poids | Usage |
|---|---|---|---|
| `communiques/communique-01-petit-modele-francais-fr.pdf` | A4 | 137 Ko | Texte presse (PDF) |
| `communiques/communique-01-petit-modele-francais-fr.md` | texte | 4 Ko | Texte presse (Markdown, à reprendre) |
| `communiques/release-01-small-french-model-en.pdf` | A4 | 114 Ko | Texte presse (PDF) |
| `communiques/release-01-small-french-model-en.md` | texte | 3 Ko | Texte presse (Markdown, à reprendre) |
| `fiches/fiche-produit-fr.pdf` | A4 | 120 Ko | Texte presse (PDF) |
| `fiches/fiche-produit-fr.md` | texte | 4 Ko | Texte presse (Markdown, à reprendre) |
| `fiches/fact-sheet-en.pdf` | A4 | 108 Ko | Texte presse (PDF) |
| `fiches/fact-sheet-en.md` | texte | 3 Ko | Texte presse (Markdown, à reprendre) |
| `fiches/messages-cles-faq-fr.pdf` | A4 | 125 Ko | Texte presse (PDF) |
| `fiches/messages-cles-faq-fr.md` | texte | 4 Ko | Texte presse (Markdown, à reprendre) |
| `fiches/key-messages-faq-en.pdf` | A4 | 109 Ko | Texte presse (PDF) |
| `fiches/key-messages-faq-en.md` | texte | 3 Ko | Texte presse (Markdown, à reprendre) |
| `logos/svg/bird-logo-horizontal-dark-on-light.svg` | vectoriel (188.5 × 60) | < 1 Ko | Logo, fond clair / light background |
| `logos/svg/bird-logo-horizontal-light-on-dark.svg` | vectoriel (188.5 × 60) | < 1 Ko | Logo, fond sombre / dark background |
| `logos/svg/bird-logo-stacked-dark-on-light.svg` | vectoriel (150 × 194) | 1 Ko | Logo, fond clair / light background |
| `logos/svg/bird-logo-stacked-light-on-dark.svg` | vectoriel (150 × 194) | 1 Ko | Logo, fond sombre / dark background |
| `logos/svg/bird-mark-dark-on-light.svg` | vectoriel (64 × 56) | < 1 Ko | Logo, fond clair / light background |
| `logos/svg/bird-mark-light-on-dark.svg` | vectoriel (64 × 56) | < 1 Ko | Logo, fond sombre / dark background |
| `logos/png/bird-logo-horizontal-dark-on-light-1024.png` | 1024 × 326 px | 25 Ko | Logo, fond clair / light background |
| `logos/png/bird-logo-horizontal-dark-on-light-2048.png` | 2048 × 652 px | 55 Ko | Logo, fond clair / light background |
| `logos/png/bird-logo-horizontal-dark-on-light-512.png` | 512 × 163 px | 12 Ko | Logo, fond clair / light background |
| `logos/png/bird-logo-horizontal-light-on-dark-1024.png` | 1024 × 326 px | 24 Ko | Logo, fond sombre / dark background |
| `logos/png/bird-logo-horizontal-light-on-dark-2048.png` | 2048 × 652 px | 53 Ko | Logo, fond sombre / dark background |
| `logos/png/bird-logo-horizontal-light-on-dark-512.png` | 512 × 163 px | 11 Ko | Logo, fond sombre / dark background |
| `logos/png/bird-logo-stacked-dark-on-light-1024.png` | 792 × 1024 px | 40 Ko | Logo, fond clair / light background |
| `logos/png/bird-logo-stacked-dark-on-light-2048.png` | 1584 × 2048 px | 89 Ko | Logo, fond clair / light background |
| `logos/png/bird-logo-stacked-dark-on-light-512.png` | 396 × 512 px | 18 Ko | Logo, fond clair / light background |
| `logos/png/bird-logo-stacked-light-on-dark-1024.png` | 792 × 1024 px | 38 Ko | Logo, fond sombre / dark background |
| `logos/png/bird-logo-stacked-light-on-dark-2048.png` | 1584 × 2048 px | 85 Ko | Logo, fond sombre / dark background |
| `logos/png/bird-logo-stacked-light-on-dark-512.png` | 396 × 512 px | 17 Ko | Logo, fond sombre / dark background |
| `logos/png/bird-mark-dark-on-light-1024.png` | 1024 × 896 px | 32 Ko | Logo, fond clair / light background |
| `logos/png/bird-mark-dark-on-light-2048.png` | 2048 × 1792 px | 73 Ko | Logo, fond clair / light background |
| `logos/png/bird-mark-dark-on-light-512.png` | 512 × 448 px | 14 Ko | Logo, fond clair / light background |
| `logos/png/bird-mark-light-on-dark-1024.png` | 1024 × 896 px | 30 Ko | Logo, fond sombre / dark background |
| `logos/png/bird-mark-light-on-dark-2048.png` | 2048 × 1792 px | 70 Ko | Logo, fond sombre / dark background |
| `logos/png/bird-mark-light-on-dark-512.png` | 512 × 448 px | 14 Ko | Logo, fond sombre / dark background |
| `captures/bird-chart-dark.png` | 1584 × 1744 px | 199 Ko | Graphique d’une statistique publique / Chart of a public statistic |
| `captures/bird-chart-light.png` | 1584 × 1744 px | 192 Ko | Graphique d’une statistique publique / Chart of a public statistic |
| `captures/bird-chat-empty-dark.png` | 2880 × 1800 px | 249 Ko | Accueil du chat, vue bureau / Chat home, desktop view |
| `captures/bird-chat-empty-light.png` | 2880 × 1800 px | 250 Ko | Accueil du chat, vue bureau / Chat home, desktop view |
| `captures/bird-deck-canvas-dark.png` | 2880 × 1800 px | 687 Ko | Présentation dans le canevas, export .pptx / A deck in the canvas, .pptx export |
| `captures/bird-deck-canvas-light.png` | 2880 × 1800 px | 690 Ko | Présentation dans le canevas, export .pptx / A deck in the canvas, .pptx export |
| `captures/bird-morning-brief-dark.png` | 1584 × 1374 px | 180 Ko | Brief du matin / Morning brief |
| `captures/bird-morning-brief-light.png` | 1584 × 1374 px | 178 Ko | Brief du matin / Morning brief |
| `captures/bird-reasoning-dark.png` | 1596 × 1008 px | 115 Ko | Niveaux de réflexion / Reasoning levels |
| `captures/bird-reasoning-light.png` | 1596 × 1008 px | 118 Ko | Niveaux de réflexion / Reasoning levels |
| `captures/bird-sourced-answer-dark.png` | 1584 × 2410 px | 414 Ko | Réponse sourcée, publications scientifiques / Sourced answer, scientific papers |
| `captures/bird-sourced-answer-light.png` | 1584 × 2410 px | 407 Ko | Réponse sourcée, publications scientifiques / Sourced answer, scientific papers |
| `captures/bird-studio-dark.png` | 2880 × 1800 px | 248 Ko | Bird AI Studio, création d’un agent / Building an agent |
| `captures/bird-studio-light.png` | 2880 × 1800 px | 248 Ko | Bird AI Studio, création d’un agent / Building an agent |
| `visuels/bird-hero-1600x900-dark.png` | 1600 × 900 px | 279 Ko | Visuel d’en-tête / Header visual |
| `visuels/bird-hero-1600x900-light.png` | 1600 × 900 px | 269 Ko | Visuel d’en-tête / Header visual |
| `visuels/bird-hero-3200x1800-dark.png` | 3200 × 1800 px | 780 Ko | Visuel d’en-tête / Header visual |
| `visuels/bird-hero-3200x1800-light.png` | 3200 × 1800 px | 714 Ko | Visuel d’en-tête / Header visual |
| `visuels/bird-og-1200x630.png` | 1200 × 630 px | 185 Ko | Image de partage / Share image |
| `site/assets/presse/bird-chart-dark.webp` | 1584 × 1744 px | 82 Ko | Page Presse du site |
| `site/assets/presse/bird-chart-light.webp` | 1584 × 1744 px | 86 Ko | Page Presse du site |
| `site/assets/presse/bird-chat-empty-dark.webp` | 1600 × 1000 px | 44 Ko | Page Presse du site |
| `site/assets/presse/bird-chat-empty-light.webp` | 1600 × 1000 px | 45 Ko | Page Presse du site |
| `site/assets/presse/bird-deck-canvas-dark.webp` | 1600 × 1000 px | 59 Ko | Page Presse du site |
| `site/assets/presse/bird-deck-canvas-light.webp` | 1600 × 1000 px | 59 Ko | Page Presse du site |
| `site/assets/presse/bird-hero-dark.webp` | 1600 × 900 px | 57 Ko | Page Presse du site |
| `site/assets/presse/bird-hero-light.webp` | 1600 × 900 px | 60 Ko | Page Presse du site |
| `site/assets/presse/bird-morning-brief-dark.webp` | 1584 × 1374 px | 67 Ko | Page Presse du site |
| `site/assets/presse/bird-morning-brief-light.webp` | 1584 × 1374 px | 69 Ko | Page Presse du site |
| `site/assets/presse/bird-og-1200x630.png` | 1200 × 630 px | 185 Ko | Page Presse du site |
| `site/assets/presse/bird-press-kit.zip` | archive | 7616 Ko | Page Presse du site |
| `site/assets/presse/bird-reasoning-dark.webp` | 1596 × 1008 px | 37 Ko | Page Presse du site |
| `site/assets/presse/bird-reasoning-light.webp` | 1596 × 1008 px | 40 Ko | Page Presse du site |
| `site/assets/presse/bird-sourced-answer-dark.webp` | 1584 × 2410 px | 179 Ko | Page Presse du site |
| `site/assets/presse/bird-sourced-answer-light.webp` | 1584 × 2410 px | 185 Ko | Page Presse du site |
| `site/assets/presse/bird-studio-dark.webp` | 1600 × 1000 px | 49 Ko | Page Presse du site |
| `site/assets/presse/bird-studio-light.webp` | 1600 × 1000 px | 48 Ko | Page Presse du site |
| `site/assets/presse/communique-01-petit-modele-francais-fr.pdf` | A4 | 137 Ko | Page Presse du site |
| `site/assets/presse/fact-sheet-en.pdf` | A4 | 108 Ko | Page Presse du site |
| `site/assets/presse/fiche-produit-fr.pdf` | A4 | 120 Ko | Page Presse du site |
| `site/assets/presse/key-messages-faq-en.pdf` | A4 | 109 Ko | Page Presse du site |
| `site/assets/presse/messages-cles-faq-fr.pdf` | A4 | 125 Ko | Page Presse du site |
| `site/assets/presse/release-01-small-french-model-en.pdf` | A4 | 114 Ko | Page Presse du site |
