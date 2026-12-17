# Site corporate Bird Models

Site statique (HTML, CSS, JavaScript), sans framework ni étape de build.
Aucune requête externe : polices auto-hébergées (woff2), images locales, pas de traceur.

## Arborescence

```
site/
├── index.html          Accueil (FR)
├── entrainer.html      Entraîner Bird sur vos tâches (FR, pour les entreprises)
├── demarche.html       Notre démarche (FR)
├── empreinte.html      Sobriété (FR ; le nom de fichier reste empreinte.html)
├── energie.html        Énergie : la philosophie (rapprocher les besoins de l’énergie disponible), le constat sourcé (AIE), l’ambition d’investir dans l’énergie renouvelable (FR)
├── recherche.html      Recherche sur les petits modèles : questions, méthode, résultats datés, limites, références (FR)
├── securite.html       Sécurité, par conception (FR)
├── documents.html      Bird Documents : l’API de lecture de documents, accès anticipé sur invitation (FR)
├── confidentialite.html  Politique de confidentialité (FR) ; servie aussi sous /a-propos/confidentialite
├── conditions.html     Conditions d’utilisation (FR) ; /a-propos/conditions
├── en/                 Version anglaise (index, training, approach, research, safety, documents, footprint = « Frugality », energy = « Energy », privacy, terms)
├── config.js           URL du bouton « Essayer Bird » et adresse de contact
├── assets/             site.css, site.js, home.css et cloud.js pour l’accueil, fonts/ (woff2 + licences OFL), illustrations en laine WebP issues de Bird Academy, img/grain.svg, favicon, marque
├── vercel.json         URL propres + en-têtes de sécurité (CSP stricte)
├── .vercelignore       Exclut COPY.md, ce README (et un éventuel screenshots/) du déploiement
└── COPY.md             Texte de référence (non publié)
```

## Accueil, hébergement et tarifs

Les pages FR et EN présentent d’abord les deux modèles adaptables sur des exemples métier, [Bird35B](../docs/RETRAIN_V3_HANDOFF.md) et [Bird 4B](../model_card/TECHNICAL.md). L’illustration garde les accès au film et à la démarche énergétique. La section consacrée à l’électricité distingue les estimations d’une [mesure sur le matériel](../docs/measures/energy-35b-2026-12-10.md). La comparaison des [architectures](../docs/MODELS.md) indique les paramètres totaux et actifs du modèle à mélange d’experts et la taille du modèle dense. Elle n’attribue aucune tâche exclusivement à l’un des deux.

BirdCloud héberge et gère Bird Agent. L’installation autonome utilise le même moteur avec un choix d’outils plus restreint. Le [client Python en ligne de commande](../docs/BIRD_AGENT.md) crée et modifie des fichiers Office locaux avec un modèle déjà servi par vLLM ou Ollama via une API compatible OpenAI. Cette version compacte n’inclut ni l’Atelier ni le navigateur de l’agent.

Les tarifs restent accessibles directement sur `/a-propos/#tarifs` et `/a-propos/en/#pricing`. Sur les quatre offres payantes, « Souscrire » ouvre la fenêtre « À venir » avec le nom du forfait et le montant de l’échéance. Cette action ne fait aucun appel au serveur. Elle conserve le forfait, le solde de crédits et la sélection du comparatif. Échap ou « Retour aux offres » rend le focus au bouton. Découverte ouvre le chat sans changer de forfait. L’option d’instance dédiée indique un tarif horaire HT par instance, hors réentraînement. Les liens directs `#brief`, `#documents` et `#entreprises` ouvrent les rubriques correspondantes.

Seul `GET /api/birdcloud/pricing` sur la même origine fournit les tarifs publics BirdCloud. Le comparatif relit cet instantané au retour sur l’onglet ou la fenêtre et chaque minute tant que les offres sont à l’écran. Un changement de prix actualise aussi la fenêtre de souscription ouverte et conserve le forfait comparé. Le retrait de la grille ferme cette fenêtre et masque les montants. Si le service est absent, masqué ou si les tarifs sont incomplets, la page propose de demander les tarifs. Les prix des forfaits sont mensuels et exprimés en centimes TTC. L’échéance est calculée selon le nombre de mois facturés. Le sélecteur affiche chaque modèle avec la mention « + BirdCloud ». La liste explicite `plan_ids` prime sur le seuil `min_plan`, qui vaut `free` par défaut. Les droits actifs des forfaits payants et la configuration du générateur déterminent les opérations disponibles. Le nom facultatif `image_model` s’affiche uniquement s’il correspond au nom public `birdimage`.

Un seul libellé public, `Bird35B`, couvre l’instance dédiée et le service de routage. La notice de confidentialité indique les destinataires, les modalités du suivi mensuel expérimental et les limites sans compte. Le choix de la route ne garantit aucune variante réentraînée en particulier.

Les crédits Bird sont communs aux tâches et dépendent du modèle et du travail demandé. Le site affiche les prix, la période de facturation, la capacité en ateliers et trois estimations alternatives pour la même enveloppe mensuelle. Le serveur contrôle les droits depuis la fonction privée `bird_offer_snapshot()`. Un prix différent dans les comptes et dans la grille suspend le comparatif public. Les coûts, conversions, tarifs techniques et soldes restent privés. Les anciennes réponses de l’API peuvent encore contenir ces champs, que le site ignore.

Pour tester en local, lancer `python scripts/serve.py --demo --port 9461` à la racine du dépôt puis `node tests/e2e/cloud_pricing.spec.js` avec Playwright et Chromium installés. Le test simule la réponse tarifaire sur les pages du serveur local.

## Démonstration KPI

`/a-propos/#kpi` montre six mois de données fictives. Le code et le graphique partagent les mêmes valeurs. Le lien vers `/#kpi` prépare une demande dans le chat et préserve un brouillon existant. L’utilisateur peut joindre un CSV, un TSV ou un XLSX ou coller un tableau sous sa demande. À l’envoi, Bird calcule les indicateurs des demandes simples sur le serveur et affiche le tableau de bord avec une présentation modifiable. Pour un loyer, un prix unitaire ou un indice annuel, la courbe montre la variation sur 2 à 24 années distinctes avec une valeur par année. Ces mesures ne sont jamais additionnées. Les demandes plus complexes suivent le parcours de l’agent. Le moteur d’analyse accepte jusqu’à 4 Mio, 50 000 lignes, 256 colonnes et 600 000 cellules. Les limites de transfert du chat s’appliquent aussi. Pour les données cumulables, au-delà de 24 groupes, le graphique détaille les 23 plus importants en valeur absolue et réunit les autres sans modifier le total. Les formules exigent un résultat enregistré. Le graphique exporté contient une copie des valeurs et le fichier source reste séparé.

## Avant la mise en ligne

1. **Bouton « Essayer Bird »** : dans `config.js`, remplacer `TRY_URL: "#essayer"` par l'URL de l'application.
2. **Contact**. L’accueil FR et EN vérifie la disponibilité de `GET /api/contact`. Quand le service répond `{"open":true}`, les liens mènent au formulaire qui envoie le message à `POST /api/contact`. Le nom et l’adresse de réponse sont facultatifs. Sans API, les sites qui définissent une adresse publique `CONTACT_EMAIL` dans `config.js` conservent leurs liens de messagerie. Sinon, le formulaire et ses liens restent masqués.
3. **Poids affiché en pied de page** : chaque page affiche son propre poids. Si une page change, remesurer et mettre à jour son pied de page.
   Méthode : charger la page dans Chromium (1440 px, cache désactivé), faire défiler jusqu'en bas pour charger toutes les images, additionner la taille des fichiers reçus, puis ajouter la favicon (`assets/favicon.svg`) si le navigateur ne l’a pas déjà chargée. 1 Ko = 1 000 octets. Le chiffre « compressé » est la même somme avec les fichiers texte (HTML, CSS, JS, SVG) compressés en gzip niveau 9 ; les images WebP sont comptées telles quelles.
   Valeurs actuelles (thème clair, 1440 px, accueils remesurés le 15 décembre 2026, pages de confidentialité et conditions d’utilisation le 17 décembre 2026 avec la politique d’utilisation, autres pages le 12 décembre 2026). Les totaux incluent les polices et la favicon, et pour Énergie et Energy les deux affiches du film. Pages mesurées sous `/a-propos/` après défilement complet : accueil FR **1000 Ko** (21 requêtes) ; accueil EN 998 KB (21) ; Entraîner Bird 189 Ko (8) ; Train Bird 189 KB (8) ; Notre démarche 187 Ko (8) ; Our approach 186 KB (8) ; Sobriété 196 Ko (8) ; Frugality 195 KB (8) ; Énergie 219 Ko (10) ; Energy 215 KB (10) ; Recherche 224 Ko (8) ; Research 220 KB (8) ; Sécurité 185 Ko (7) ; Safety 184 KB (7) ; Bird Documents 192 Ko (8) ; Bird Documents EN 191 KB (8) ; Presse 198 Ko (9 : aucune image matricielle, logos en SVG) ; Press 196 KB (9) ; Politique de confidentialité 219 Ko (7) ; Privacy policy 214 KB (7) ; Conditions d'utilisation 193 Ko (7) ; Terms of use 191 KB (7). Seuls les fichiers du site sont comptés. Les appels à `/api/contact` et `/api/birdcloud/pricing` sont exclus. Les accueils sont mesurés avec le formulaire de contact ouvert et la galerie de couvertures. Les pages de contenu et les graphiques ne se chargent que sur demande. Les fichiers à télécharger de la salle de presse (kit ZIP, PDF, visuels) ne sont pas comptés : ils ne se chargent qu'au clic.
   Les illustrations en laine de l’accueil sont reprises de `birds/web/static/academy/img` pour une publication autonome. Mesures avec le formulaire disponible. Sous 600 px, la petite île remplace la grande. Les images des exemples, de l’Académie et du formulaire se chargent à l’approche du défilement.
   Les polices woff2 sont déjà compressées : elles comptent telles quelles, comme les images.

## Système visuel

Sur l’accueil, l’en-tête garde les trois rubriques Modèles, BirdAgent et BirdCloud au premier plan sur téléphone et ordinateur. Les deux thèmes reprennent la scène de l’île en laine de Bird Academy sur fond écru ou bleu nuit. Les nuages et le soleil s’animent brièvement à l’arrivée si l’utilisateur accepte les animations. Les titres sont en DM Sans.

Les pages intérieures suivent les conventions ci-dessous.

- **Deux fonds.** Galerie claire et obsidienne, en jetons CSS sur `:root` (`--bird-bg-canvas` #FAFAFC, `--bird-bg-surface` #FFFFFF,
  `--bird-text-primary` #0D0D10, `--bird-text-secondary` #52525B, `--bird-border-subtle` #E4E4E7, `--bird-accent-primary` #1D4ED8 ;
  `--bird-dark-canvas` #0D0D10, `--bird-dark-surface` #141418, `--bird-dark-text` #FFFFFF, `--bird-dark-muted` #A1A1AA,
  `--bird-dark-border` #27272A, `--bird-dark-accent` #93C5FD). En thème clair, les sections `.on-dark` passent en obsidienne
  (lumière diffuse et grain fin, `img/grain.svg`) ; en thème sombre, toute la page est en obsidienne. Règle 60/30/10 :
  fond, texte, accent bleu réservé aux liens et aux barres de Bird.
- **Typographie.** Titres en Plus Jakarta Sans 600/700 (interlettrage −0,025 à −0,03 em, `text-wrap: balance`), texte en
  DM Sans 15-16 px, interligne 1,55, 70 caractères au plus. Chiffres en `tabular-nums`. Surtitres en 12 px, texte simple,
  séparés par `·` ou `/` : jamais de pastille ni de badge coloré.
- **Polices auto-hébergées** (`assets/fonts/`, CSP `font-src 'self'`) : versions variables Fontsource, sous-ensembles latin
  et latin étendu seulement, `font-display: swap`, les deux fichiers latins préchargés. Licences : `OFL-PlusJakartaSans.txt`,
  `OFL-DMSans.txt` (SIL OFL 1.1). Les URL de `site.css` sont relatives (`fonts/…`) : elles marchent aussi sous `/a-propos/`.
- **Marque.** Symbole officiel en `currentColor` (blanc sur obsidienne, #0D0D10 sur clair), espace libre d'au moins la moitié
  de sa hauteur, mot-symbole « Bird ». Slogan « Rapprocher la puissance du besoin. » ; piliers « Sobre et efficace · Made in
  France · Souverain et durable ».
- **Composants.** Bouton principal #0D0D10 / texte blanc (inversé sur obsidienne), 8 px de rayon ; bouton secondaire blanc,
  filet #E4E4E7 ; cartes à filet de 1 px, 12 px de rayon, sans ombre lourde, jamais de carte dans une carte. En-tête en trois
  zones : mot-symbole, quatre liens et « API » (vers Bird Documents), « Essayer Bird » ; les autres pages et la langue sont dans le menu mobile et le pied de
  page, avec le bouton de thème.
- **Interdits.** Dégradés néon, halos de texte, points qui pulsent, bordures gauches épaisses et colorées, préfixes de
  pseudo-code, scores inventés.

## Déployer sur Vercel

1. Sur vercel.com : **Add New… → Project**, importer le dépôt `BirdS`.
2. **Root Directory** : cliquer **Edit** et choisir `site`.
3. **Framework Preset** : `Other`. Laisser **Build Command** et **Install Command** vides (ou cocher « Override » avec une commande vide). **Output Directory** : laisser vide (`.` = le dossier `site`).
4. Cliquer **Deploy**.
5. Vérifier : `/`, `/entrainer`, `/en/training`, `/documents`, `/en/documents`, `/demarche`, `/empreinte`, `/en`, `/en/approach`, `/en/footprint`, et les en-têtes (`curl -I https://<domaine>/` doit montrer `content-security-policy`).
6. Domaine personnalisé : **Settings → Domains**.

En ligne de commande (équivalent) :

```bash
cd site
npx vercel@latest          # première fois : lier le projet, répondre "./" comme dossier
npx vercel@latest --prod
```

`vercel.json` active `cleanUrls` (`/demarche` sert `demarche.html`) et ajoute une CSP stricte :
`default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'` … Aucun script ni style en ligne n'est autorisé :
le code commun va dans `assets/site.js` ou `assets/site.css`, celui de l’accueil dans `assets/cloud.js` ou `assets/home.css`, jamais dans un attribut `style=` ou `onclick=`.

## Tester en local

```bash
cd site
python3 -m http.server 8890
```

Avec `http.server`, les URL propres ne marchent pas : ouvrir `http://localhost:8890/demarche.html`
ou passer par `npx vercel dev`, qui applique `vercel.json`.

Les captures de contrôle ne sont pas rangées dans `site/` : elles alourdiraient le dépôt sans être publiées.

## Visuels et scènes

- **Aucune capture d'écran**, ni sur le site ni en communication (décision du 2 décembre 2026) : les fonctions se disent en mots (grille « Quelques exemples ») et se montrent par les scènes HTML ci-dessous. `tests/test_site_brand.py` le vérifie.
- Brief du matin : une fiche dessinée en HTML et SVG (`.bf-card`), compacte, jamais une vidéo de l'interface. Les vidéos LinkedIn restent dans `docs/marketing/`.
- Le film d’accueil **« Une journée avec Bird »** partage le fichier du chat `/films/une-journee-avec-bird-v1.mp4`. Le lecteur s’ouvre à la demande dans une boîte de dialogue. Le test `tests/e2e/about_site.spec.js` vérifie le clavier, les deux orientations du téléphone et le lien de secours.
- **Le film « Bird responsable »** (manifeste de 48 s, demande du propriétaire du 3 décembre 2026), sur la page Énergie (FR `assets/film/bird-responsable.mp4`, EN `bird-responsible.mp4`, et leur coupe 4:5 `-4x5` montrée sous 640 px ; affiches WebP). Réencodés pour le site en 720p / 720×900 à ~560 kb/s (moins de 4,4 Mo chacun : le site est servi par la fonction de l'application, dont une réponse ne dépasse pas 4,5 Mo) ; les masters restent dans `docs/marketing/responsable/`. Lecture au clic seulement (`preload="none"`, pas de lecture automatique), texte du film dans un `<details>`. `tests/test_site_brand.py` limite les vidéos du dossier `assets/film/` à ce film et compare chaque illustration en laine à son original de Bird Academy.
- Scènes (`[data-scene]` dans le HTML, lecteur dans `site.js`) : un échange rejoué en HTML et CSS, sans vidéo.
  `data-at` (apparition, en ms), `data-out` (disparition), `data-type` / `data-stream` (texte écrit lettre à lettre / mot à mot pendant `data-dur`).
  Sans JavaScript ou avec « réduire les animations », l'état final s'affiche ; la lecture ne tourne que quand la scène est visible.
  Les scènes sont des simulations : elles n'affichent aucun chiffre mesuré.

## Règles éditoriales

Ton promotionnel, mais chaque affirmation doit être vraie et vérifiable (publicité comparative : comparaisons objectives, sources en notes).
Sur l’accueil, annoncer la taille des modèles (35 et 4 milliards de paramètres), les tarifs indicatifs et identifier clairement les exemples de suivi mensuel et de budget fictif. Sur les autres pages, les chiffres autorisés comprennent 4 Md de paramètres, ≈ 400 Md pour un grand modèle dense (« environ 100 fois plus petit » ; « 100× moins de calcul par mot » seulement avec « en théorie »),
les poids de page en pied de page, le banc d'essai interne de Notre démarche, les objectifs énergie lus comme des objectifs (« Objectif 2030 », « 100 % renouvelable » dans « Nos objectifs » seulement),
les compteurs visibles dans les vraies captures de l'application (tokens, durée de la réponse filmée : ils décrivent la capture, ce ne sont ni des promesses ni des chiffres de latence) ; pour la page Recherche seulement, ses propres résultats mesurés (routage, compression, harnais, évaluations) et les chiffres listés avec leur source dans `COPY.md`, section « Recherche ».
**Chiffres interdits (décision du propriétaire, 2 décembre 2026)** : les estimations d'énergie et d'eau par requête ne sont pas assez fiables pour le site. Donc aucune valeur en Wh ou en mL par requête ou par réponse pour Bird,
aucun chiffre d'énergie ou d'eau publié par OpenAI (ChatGPT) ou Google (Gemini), aucun ratio « N fois moins d'électricité / d'eau », ni les illustrations, barres, gouttes ou notes de méthode qui en découlent,
y compris dans les captures de l'application (recadrer la capture plutôt que montrer une valeur). Le test `tests/test_site_brand.py::test_no_per_request_energy_figures` tient la liste exacte et échoue si l'un d'eux revient.
Sur l’accueil, indiquer que Bird étudie la consommation électrique et que l’estimation par réponse varie selon le matériel et la charge du serveur. Aucun gain chiffré sans mesure du service réel et publication de la méthode. La mise en veille dépend de l’hébergement.
Écrire « conçu en France » uniquement : jamais hébergé / entraîné en France, ni renouvelable aujourd'hui,
ni neutre en carbone, ni « le plus sobre du marché » ; ne pas nommer le modèle de base ni la région du serveur. Les objectifs énergie se lisent comme des objectifs.
Jamais de nombre de GPU ni de matériel, jamais d'énergie d'entraînement, jamais où ni sur quoi Bird tourne. Vitesse et coût d'entraînement : en qualitatif
(« répond vite », « pour un coût bien inférieur ») ; aucun chiffre de latence dans le texte tant qu'il n'est pas mesuré sur le modèle réel (une capture réelle de l'application garde les siens, voir les chiffres autorisés).

### Salle de presse (`presse.html`, `en/press.html`)

Sous le communiqué n°1 (texte publié, jamais réécrit sans le propriétaire), le kit presse est écrit par `press/src/page.py`
entre les marqueurs `<!-- kit… -->`, avec les poids réels des fichiers. Les textes de `press/*.md` sont des brouillons :
ils gardent les champs que le propriétaire doit encore remplir ; tout ce qui est public (PDF, Markdown du ZIP) passe par `docs.public()`, qui
retire chaque ligne inachevée. `press/interne/` (guide des porte-parole) et `press/ASSETS.md` (fabrication) ne sont
jamais publiés. Seuls chiffres du kit : 4 milliards de paramètres, environ 100 fois plus petit qu’un grand modèle.
Aucune capture d'écran, ni sur la page, ni dans le ZIP, ni dans les PDF (décision du propriétaire) : des logos et des
illustrations dessinées (visuel d'en-tête : la figure « À l'échelle »). Pas de tiret cadratin, pas d'autre citation que
celle d'Arthur Dubrou ; ni modèle de base, ni matériel, ni lieu d'exécution, ni date de lancement. Le communiqué n°1
reste tel que publié (la typographie de `page.py` ne touche que le bloc du kit). Droits : usage éditorial
consacré à Bird, mention « Bird » ; nom et logos sans modification. `tests/test_press_kit.py` vérifie tout cela,
y compris le texte extrait des PDF et le contenu du ZIP.

### Pages légales (`confidentialite.html`, `conditions.html`, `en/privacy.html`, `en/terms.html`)

Politique de confidentialité et conditions d’utilisation, exigées notamment par l’écran de consentement OAuth de Google
(liens publics : `https://www.askbird.io/a-propos/confidentialite`, `/a-propos/conditions`, `/a-propos/en/privacy`,
`/a-propos/en/terms`). Liées depuis la colonne « Bird » du pied de page de **chaque** page, depuis la vue « À propos »
du chat et sous le formulaire de connexion (« En continuant, vous acceptez les conditions d’utilisation et la politique
de confidentialité de Bird »). Chaque fait de la politique est tenu par le code : `tests/test_site_legal.py` relit les
constantes (compteurs gardés 35 jours, session de 30 jours, cookies `bird_q` / `bird_s` / `bird_sso`, empreintes
d’adresse de 48 h au plus, cache de recherche de 20 minutes, clés d’idempotence de 24 h, fichiers joints gardés 30 jours
dans le navigateur, tables effacées par `bird_forget`). Changer une durée ou une donnée stockée = mettre ces pages à
jour (FR et EN, mêmes sections) et changer la date « En vigueur au ». Les prestataires sont nommés (Vercel, Supabase,
moteurs de recherche) ; le prestataire qui sert le modèle est désigné par sa catégorie seulement (règle de marque :
jamais où ni sur quoi tourne le modèle). À faire relire par un juriste avant de s’y engager davantage.

### Bird Documents (`documents.html`, `en/documents.html`)

API de lecture de documents, en **accès anticipé sur invitation** : ni prix public, ni limite chiffrée, ni performance ;
« tarif bêta, communiqué à l’ouverture de votre accès, susceptible d’évoluer ». Lien « API » dans la barre de navigation et le menu mobile, dans la colonne « Bird » du pied de page et dans la rubrique « Comment connecter Bird à mes outils ? » de l’accueil. « Demander l’accès » (`data-app="#reglages-api"`) reste sur la section « Accès et tarif » de la page
tant que `API_OPEN` vaut `false` dans `config.js` (par défaut) ; passé à `true` une fois l’API activée dans le déploiement
(`BIRD_API_ENABLED`, migration Supabase appliquée), il mène au panneau « Clés API » des réglages de l’application : même
URL que « Essayer Bird » (`TRY_URL`), plus l’ancre. Sans application configurée, le lien reste sur la page. L’exemple de code est statique (`<pre>`, pas de widget) : la requête suit le contrat de `docs/API.md` et la réponse
est la fixture `tests/fixtures/documents_extract_facture.json`, mot pour mot (`tests/test_site_documents.py` le vérifie).
Cette fixture est la sortie enregistrée de l’API sur la facture de test de `tests/api_helpers.py` (`INVOICE`, celle de
`tests/test_documents_api.py` et de `docs/API.md`), moins `id`, `reasoning`, `usage` et `credits` ; quand l’API est
présente, un test rejoue la requête de la page dans le vrai harnais et compare.
