# Kit presse Bird : notes de fabrication (interne)

Document interne : il n'est ni dans le ZIP ni sous `site/`. Ce que reçoit la presse, c'est `LISEZ-MOI.txt` et
`FICHIERS.md` (liste publique : dimensions, poids, usage et droits), écrits par `press/src/kit.py`.
Droits d'usage publiés (FR et EN, dans `kit.py` et sur la page Presse) : reproduction autorisée pour un usage éditorial
consacré à Bird, avec la mention « Bird » ; nom et logos = signes distinctifs de Bird Models, usage éditorial sans
modification, sans partenariat ni approbation. Les textes publics sont construits par `docs.public()` : aucune ligne
« [À compléter : …] » n'en sort. Le guide des porte-parole est dans `press/interne/`.

- **Aucune capture d'écran** (décision du propriétaire, décembre 2026 : « pas de captures d'écran nulle part, ni en
  communication ») : ni sur la page Presse, ni dans le ZIP, ni dans les PDF. Le kit montre des logos et des
  illustrations dessinées au design system de Bird. `tests/test_press_kit.py` échoue si une capture revient.
  **Mise à jour du 9 décembre 2026** (propriétaire : « on peut mettre des captures ») : les captures de l'application
  sont désormais permises en communication. Première utilisation : la présentation corporate
  (`press/campagne-2026-12/Bird-AI-presentation-corporate-2026-12.*`, captures de l'application en mode démo). Le kit
  presse (page Presse, ZIP, PDF) reste sans capture tant qu'il n'est pas refait ; ses tests gardent la règle.
- **Logos** : les fichiers officiels de Bird (`birds/web/static/brand/`), l'oiseau à deux ailes et le mot-symbole.
  « dark-on-light » = oiseau bleu nuit #0B1B3F pour fond clair ; « light-on-dark » = oiseau #F2F4F8 pour fond sombre.
- **Visuels** : en-tête 1600 × 900 (et 3200 × 1800) en thème sombre et clair, image de partage 1200 × 630, au design
  system de Bird (Plus Jakarta Sans et DM Sans, licence SIL OFL ; obsidienne #0D0D10 / #141418 / azur #93C5FD ;
  clair #FAFAFC / encre #0D0D10 / cobalt #1D4ED8). L'en-tête porte une illustration au trait, la figure « À l'échelle »
  du site : un grand modèle en grand cercle, Bird S 4B en petit point (aires dans le rapport d'environ 100 à 1).
- **Chiffres** : 4 milliards de paramètres, environ 100 fois plus petit qu'un grand modèle ; rien d'autre (ni Wh ni mL
  par requête, ni comparaison avec un autre assistant, ni « N fois moins »). Jamais le modèle de base, le matériel,
  l'endroit où tourne le service, ni de date de lancement. Seul contexte chiffré, sourcé : selon l'Agence
  internationale de l'énergie (rapport Energy and AI, avril 2025), la consommation d'électricité des centres de
  données devrait doubler d'ici 2030, portée d'abord par l'IA. L'investissement dans l'infrastructure énergétique
  (énergie renouvelable pour les centres de données) est une **ambition** : jamais « Bird investit » ni montant, site,
  puissance ou partenaire.
- **Planche « zone de protection »** (`press/logos/bird-logo-zone-de-protection.*` ; zone = la moitié de la hauteur de
  l'oiseau ; tailles minimales 24 px et 96 px) : proposition, [À compléter : validation par le propriétaire de la marque].
  Elle reste hors du ZIP et de la page tant qu'elle n'est pas validée.

Refaire les fichiers (Playwright préinstallé, jamais `playwright install` ; `NODE_PATH` vers ses modules si besoin) :

```sh
node press/src/render.js                                                         # logos PNG, planche, visuels
.venv/bin/python press/src/optimize.py                                           # exports des visuels, copies web
.venv/bin/python press/src/docs.py /tmp/press-docs && node press/src/pdf.js /tmp/press-docs   # PDF publics (dossier vide)
.venv/bin/python press/src/kit.py && .venv/bin/python press/src/page.py          # ZIP, page Presse
```

Sources : `press/src/` (`render.js`, `optimize.py`, `hero.html`, `og.html`, `clear-space.html`, `docs.py`, `pdf.js`, `kit.py`, `page.py`).

Tableau régénéré par `kit.py` (poids : 1 Ko = 1000 octets, comme la méthode de poids du site).

<!-- table:start -->
| Fichier | Dimensions | Poids | Usage |
|---|---|---|---|
| `communiques/communique-01-petit-modele-francais-fr.pdf` | A4 | 144 Ko | Texte presse (PDF) |
| `communiques/communique-01-petit-modele-francais-fr.md` | texte | 5 Ko | Texte presse (Markdown, à reprendre) |
| `communiques/release-01-small-french-model-en.pdf` | A4 | 120 Ko | Texte presse (PDF) |
| `communiques/release-01-small-french-model-en.md` | texte | 4 Ko | Texte presse (Markdown, à reprendre) |
| `fiches/fiche-produit-fr.pdf` | A4 | 130 Ko | Texte presse (PDF) |
| `fiches/fiche-produit-fr.md` | texte | 4 Ko | Texte presse (Markdown, à reprendre) |
| `fiches/fact-sheet-en.pdf` | A4 | 117 Ko | Texte presse (PDF) |
| `fiches/fact-sheet-en.md` | texte | 4 Ko | Texte presse (Markdown, à reprendre) |
| `fiches/messages-cles-faq-fr.pdf` | A4 | 128 Ko | Texte presse (PDF) |
| `fiches/messages-cles-faq-fr.md` | texte | 5 Ko | Texte presse (Markdown, à reprendre) |
| `fiches/key-messages-faq-en.pdf` | A4 | 113 Ko | Texte presse (PDF) |
| `fiches/key-messages-faq-en.md` | texte | 4 Ko | Texte presse (Markdown, à reprendre) |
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
| `visuels/bird-hero-1600x900-dark.png` | 1600 × 900 px | 293 Ko | Visuel d’en-tête, illustration dessinée / Header visual, drawn illustration |
| `visuels/bird-hero-1600x900-light.png` | 1600 × 900 px | 255 Ko | Visuel d’en-tête, illustration dessinée / Header visual, drawn illustration |
| `visuels/bird-hero-3200x1800-dark.png` | 3200 × 1800 px | 921 Ko | Visuel d’en-tête, illustration dessinée / Header visual, drawn illustration |
| `visuels/bird-hero-3200x1800-light.png` | 3200 × 1800 px | 765 Ko | Visuel d’en-tête, illustration dessinée / Header visual, drawn illustration |
| `visuels/bird-og-1200x630.png` | 1200 × 630 px | 185 Ko | Image de partage / Share image |
| `site/assets/presse/bird-hero-dark.webp` | 1600 × 900 px | 38 Ko | Page Presse du site |
| `site/assets/presse/bird-hero-light.webp` | 1600 × 900 px | 38 Ko | Page Presse du site |
| `site/assets/presse/bird-og-1200x630.png` | 1200 × 630 px | 185 Ko | Page Presse du site |
| `site/assets/presse/bird-press-kit.zip` | archive | 3658 Ko | Page Presse du site |
| `site/assets/presse/communique-01-petit-modele-francais-fr.pdf` | A4 | 144 Ko | Page Presse du site |
| `site/assets/presse/fact-sheet-en.pdf` | A4 | 117 Ko | Page Presse du site |
| `site/assets/presse/fiche-produit-fr.pdf` | A4 | 130 Ko | Page Presse du site |
| `site/assets/presse/key-messages-faq-en.pdf` | A4 | 113 Ko | Page Presse du site |
| `site/assets/presse/messages-cles-faq-fr.pdf` | A4 | 128 Ko | Page Presse du site |
| `site/assets/presse/release-01-small-french-model-en.pdf` | A4 | 120 Ko | Page Presse du site |
