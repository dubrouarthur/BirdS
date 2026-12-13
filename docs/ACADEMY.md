# Bird Academy — conception

_« Comprendre l'IA, bien l'utiliser, savoir ce qu'elle consomme. »_ — sous le titre de marque **« Rapprocher les
besoins de l'énergie disponible »**, une académie **conçue en France**.

**Programme complet au 12 décembre 2026.** Les huit parcours proposent 55 leçons en français et en anglais.
Chaque quiz réussi donne droit à un certificat de parcours. Les huit réussites donnent droit au certificat final,
sans épreuve supplémentaire. La délivrance d’un certificat
vérifiable exige aussi une clé de signature durable. Le § 13 résume l’état des livrables et des contrôles.

---

## 1. Décisions

| Sujet | Décision | Pourquoi |
| --- | --- | --- |
| Où vit l'Académie | Route applicative **`/academie`** (FR) et **`/en/academy`** (EN), servie par le serveur FastAPI du chat, **même CSP** (`csp_for`), mêmes jetons de couleur, polices locales `static/type/` | Aucun nouvel hôte, aucun tiers ; « Ouvrir dans Bird » ouvre le chat sur la même origine |
| Entrées | Menu latéral du chat (`#side-menu`, entrée « Académie ») ; menu et pied de page du site corporate ; encart « Comprendre en 10 minutes » sur `energie.html` / `empreinte.html` | Les deux publics y arrivent en un clic |
| Contenu | **Données, pas du code** : un fichier JSON par parcours (FR + EN côte à côte), une table de sources unique, des composants nommés par clé | Un nouveau cours = un fichier de données + des tests ; parité FR/EN vérifiée par test |
| Interactivité | Modules ES natifs, SVG et CSS maison. La notation et la synchronisation passent uniquement par Bird. | CSP stricte (`script-src 'self'`, `connect-src 'self'`). Les leçons fonctionnent aussi en Bird local. |
| Identité visuelle | **Les personnages et objets en laine feutrée** du propriétaire (90 images Higgsfield existantes + 13 nouvelles au plus), en WebP détouré servi depuis `/static/academy/wool/` | Une signature visuelle unique, chaleureuse, cohérente avec le message de légèreté (l'oiseau léger face aux robots géants) |
| Chiffres | Chaque chiffre affiché porte un identifiant de source rendu sous le chiffre (éditeur, année, licence, lien) | « Rien n'est inventé » ; un test refuse un chiffre sans source |
| Énergie | Les composants énergie **importent `footprint-data.js`** (`GRIDS`, `WATER`, `REFERENCES`, `FLOPS`, `EQUIVALENTS`) | Une seule vérité des chiffres d'énergie dans Bird |
| UNESCO | Idées **paraphrasées dans nos mots**, citations très courtes avec renvoi, lien vers le texte officiel | La Recommandation est sous **CC BY-NC-SA 3.0 IGO** (et non CC BY-SA) : clause non commerciale, on ne reproduit ni n'adapte le texte |
| Quiz de leçon | Notés dans le navigateur (formatifs, réponses dans les données) | Retour immédiat, hors ligne |
| Quiz de parcours | Le serveur note chaque quiz sur 10, renvoie la correction et signe un reçu en cas de réussite. | Il faut au moins 7 réponses justes par parcours. |
| Certificat | **Jeton signé sans état** (HMAC-SHA-256, clé dérivée de `BIRD_SIGNING_SECRET`). La page publique `/academie/certificat/<jeton>` vérifie la signature. | L'élève choisit de partager le lien avec un recruteur ou une école. |
| Progression | En invité, `localStorage` (`bird.academy.v1`). Sur le compte du chat, synchronisation des leçons vues et terminées et des reçus de réussite. | Les réponses, engagements et certificats nominatifs restent sur l'appareil. |
| « Ouvrir dans Bird » | Lien `/?academie=<parcours>.<leçon>` : le chat remplit la zone de saisie avec la consigne du catalogue **sans l'envoyer** ; seule une clé est lue, jamais du texte de l'URL | Même garde que `/?qa=<clé>` (`quickFromLink`, `app.js`) : aucune injection par URL |

### 1.1 Apprendre en dehors du chat

Une personne peut commencer sans compte, choisir une leçon selon son besoin et effectuer les exercices sur place.
Les quatre entrées de l’accueil regroupent seize leçons sur le quotidien, le travail, la vérification et les bases
de l’IA. Le choix reste en mémoire pendant la navigation. Les exercices utilisent des situations fictives, dont
une sortie associative pour décider quelles données peuvent être partagées. Les vérifications de leçon se font
dans le navigateur. Les quiz de parcours et la délivrance des certificats demandent une connexion au serveur.

---

## 2. Grandes idées tirées de l'UNESCO

**Sources.** UNESCO, _Recommandation sur l'éthique de l'intelligence artificielle_, adoptée par la Conférence générale
le 23 novembre 2021 par les 193 États membres, publiée en 2022 (unesdoc `pf0000380455_fre`, réf. SHS/BIO/PI/2021/1) ;
page « Éthique de l'intelligence artificielle » (`unesco.org/fr/artificial-intelligence/recommendation-ethics`).

> En décembre 2026, les parcours « Éthique et droits » et « L’IA et la société, demain » ont été relus à partir
> du [texte officiel de l’UNESCO](https://www.unesco.org/fr/legal-affairs/recommendation-ethics-artificial-intelligence).
> Le nombre de 193 États membres se rapporte à l’adoption, comme l’indique la
> [présentation historique de l’UNESCO](https://www.unesco.org/en/artificial-intelligence/recommendation-ethics).
> L’ordre des principes suit le texte intégral, partie III.2. Les cas pratiques de l’Académie sont originaux.

### 2.1 Quatre valeurs (paraphrase)

1. **Droits humains et dignité** : respectés, protégés et promus à chaque étape de la vie d'un système d'IA.
2. **Vivre en paix dans des sociétés justes et interconnectées.**
3. **Diversité et inclusion** : personne n'est laissé de côté.
4. **Un environnement et des écosystèmes florissants** : l'IA doit aider à protéger l'environnement, pas l'abîmer.

### 2.2 Dix principes (paraphrase)

| # | Principe | Pour l'Académie |
| --- | --- | --- |
| 1 | Proportionnalité et innocuité | Utiliser l'IA quand elle sert le but, à sa mesure ; éviter le tort |
| 2 | Sûreté et sécurité | Prévenir les dommages accidentels et les attaques |
| 3 | Équité et non-discrimination | Réduire les biais, partager les bénéfices |
| 4 | Durabilité | Évaluer l'impact, y compris environnemental |
| 5 | Droit à la vie privée et protection des données | Les données personnelles protégées à chaque étape |
| 6 | Contrôle et décision humains | La décision grave reste humaine |
| 7 | Transparence et explicabilité | On sait qu'on parle à une IA ; on peut comprendre une décision |
| 8 | Responsabilité et redevabilité | Quelqu'un répond toujours des effets d'un système |
| 9 | Sensibilisation et éducation (littératie) | Tout le monde doit pouvoir comprendre l'IA : la raison d'être de l'Académie |
| 10 | Gouvernance et collaboration multipartites et adaptatives | États, entreprises, chercheurs, société civile décident ensemble |

### 2.3 Onze domaines d'action

Évaluation de l'impact éthique ; gouvernance et intendance éthiques ; politique des données ; développement et
coopération internationale ; **environnement et écosystèmes** ; **égalité des genres** ; **culture** ; **éducation et
recherche** ; communication et information ; **économie et travail** ; **santé et bien-être social**. (En gras : ceux
qui structurent le parcours 8.) Outils cités en lien seulement : méthodologie d'évaluation de l'état de préparation
(RAM), évaluation de l'impact éthique (EIA). Pour la littératie, les **référentiels de compétences en IA de l'UNESCO
pour les élèves et pour les enseignants** (2024) figurent dans les sources de la leçon 8.1.

### 2.4 Ce que l'Académie en fait

- Valeur « environnement » + principe « durabilité » → parcours 3, cœur du message **« Rapprocher les besoins de
  l'énergie disponible »**.
- Principe « sensibilisation et éducation » → mandat de l'Académie : expliquer, faire manipuler et donner les moyens de vérifier.
- « Contrôle humain » → parcours 7 (un workflow sans validation humaine est signalé).
- « Proportionnalité » → leçon sobriété (la juste taille, l'outil plutôt que le texte).
- Les cartes dilemmes (6.2) révèlent le principe en jeu, paraphrasé, avec le renvoi au texte.

---

## 3. Architecture

### 3.1 Service

- `birds/web/academy.py` : `register(app, s, *, client_ip, api_error)` ajoute
  - Les pages acceptent `GET` et `HEAD` sous `/academie`, `/academie/{parcours}`, `/academie/{parcours}/{leçon}`,
    `/academie/certificat`, `/academie/certificat/{jeton}` et leurs équivalents anglais sous `/en/academy`.
    Les anciennes adresses `/academie/examen` et `/en/academy/exam` restent reconnues pour les liens partagés.
    La coquille `static/academy/shell.html` reprend la langue du préfixe d'URL (une URL
    partagée reste dans sa langue), `lang` posé côté serveur, `Cache-Control: no-cache`. Identifiants validés par
    `^[a-z0-9-]{2,24}$` et présence au catalogue, sinon 404.
  - API (même origine, `same_origin` exigé, limitation par IP, corps ≤ 16 Kio) : voir § 6.
- En-têtes : middleware existant (`SECURITY_HEADERS`, `csp_for`) ; **aucune exception de CSP**. Images en `img-src
  'self'` : déjà permis.
- Navigation interne côté client (`history.pushState`) ; chaque leçon a son adresse ; Retour du navigateur fiable.
- Câblage : une ligne dans `server.py`, à côté de `session_web.register`.

### 3.2 Consigne facultative

Le bouton principal copie le texte pour une utilisation avec l’outil de son choix. Si le presse-papiers est
indisponible, la page sélectionne la consigne pour permettre la copie manuelle. Le lien secondaire ouvre Bird.

1. Une leçon déclare `tryIt: { fr, en }` (≤ 400 caractères, partie à personnaliser entre crochets).
2. Lien `href="/?academie=<parcours>.<leçon>"`.
3. `app.js` : `academyFromLink()` (sur le modèle de `quickFromLink`) valide la clé
   (`^[a-z0-9-]{2,24}\.[a-z0-9-]{2,24}$`), charge `/static/academy/prompts.json` (index généré des `tryIt`), remplit la
   zone de saisie, sélectionne la partie entre crochets, nettoie l'adresse. **Rien n'est envoyé.**
4. Côté modèle, rien de spécial : une consigne ordinaire, le modèle décide des outils.

### 3.3 Plan des fichiers

Fichiers nouveaux (propriété de l'Académie) :

| Fichier | Rôle |
| --- | --- |
| `birds/web/academy.py` | Routes pages + API (catalogue, notation, reçus, certificat, vérification) |
| `birds/web/academy_cert.py` | Pur : signature / vérification des reçus et certificats (HMAC), encodage du jeton, ID court |
| `birds/web/academy_bank/<parcours>.json` | **Banque serveur** : questions de fin de parcours avec réponses et explications (jamais servie telle quelle) |
| `birds/web/academy_content.py` | Chargement et **validateur** du contenu (parcours, banque, sources, registre des composants, illustrations), catalogue et index `tryIt` |
| `birds/web/static/academy/shell.html` | Coquille : lien d'évitement, `header#ac-head`, `main#ac` avec `noscript` lisible, `footer#ac-foot` ; jetons `__LANG__`, `__BASE__`… remplis côté serveur |
| `birds/web/static/academy/academy.css` | Mise en page, jetons clair/sombre, cartes laine, composants, impression du certificat (`@page A4 landscape`), mouvement réduit |
| `birds/web/static/academy/js/app.js` | Routeur (`pushState`, focus sur le `h1`), accueil / parcours / leçon / certificats / vérification / glossaire, pied de page crédits et licences |
| `birds/web/static/academy/js/{dom,i18n,progress,quiz,cert,guide,art}.js` | `h()`/`fill()` sûrs, chaînes FR/EN, progression `bird.academy.v1` (pure), moteur de quiz, rendu du certificat (QR, PNG), guide oiseau, illustrations |
| `birds/web/static/academy/widgets/*.js` | Composants (§ 5), **regroupés en 8 modules** (`choice`, `order`, `spot`, `reveal`, `dilemma`, `ml`, `energy`, `work`) + `kit.js` ; registre `index.js` (chargement à la demande) ; parties pures exportées |
| `birds/web/static/academy/courses/<id>.json` | **Contenu FR + EN** d'un parcours (leçons, sections, glossaire, points clés, vérification, `tryIt`) |
| `birds/web/static/academy/plan.json` | Plan des 8 parcours (titres, nombre de leçons, illustration) pour l'accueil avant rédaction |
| `birds/web/static/academy/sources.json` | Table `SOURCES` unique |
| `birds/web/static/academy/catalog.json` | Ordre des parcours, durées, illustrations (généré, vérifié par test) |
| `birds/web/static/academy/prompts.json` | Index des `tryIt` (généré par `scripts/academy_build.py`) |
| `birds/web/static/academy/glossary-{fr,en}.json` | Glossaires par langue générés à partir des leçons |
| `birds/web/static/academy/img/*.webp` + `manifest.json` | Illustrations laine, 2 tailles (`-480`, `-1024`), noms sémantiques (§ 8) |
| `scripts/academy_build.py` | Valide les JSON, génère le catalogue, les consignes et les deux glossaires, vérifie la banque serveur |
| `scripts/academy_demo.py` | Serveur de démonstration (signature configurée) ; `--token-file` écrit un certificat signé d'exemple |
| `scripts/academy_shots.js` | Captures Playwright 360 / 1280 px × clair / sombre × FR / EN, parcours quiz → certificat → vérification → altération refusée → PDF |
| `scripts/academy_gallery.js` | Monte les 41 composants sur une vraie page et capture chacun (`THEME`, `WIDTH`) |
| `tests/test_academy_routes.py`, `tests/test_academy_cert.py`, `tests/test_academy_content.py` | Routes, CSP, notation serveur, signature, vérification, falsification ; validateur de contenu |
| `tests/js/academy-*.test.mjs` | Données, parité, composants purs, progression |
| `docs/screenshots/academy/` | Captures regardées avant livraison |

Câblage minimal (relire chaque fichier juste avant de l'éditer ; rien dans `studio*`, `connectors*`, `birds/harness`,
`birds/canvas`, `birds/workshop`, office/workbook) :

| Fichier | Changement |
| --- | --- |
| `birds/web/server.py` | import + `academy.register(app, s, same_origin=same_origin, client_ip=client_ip, api_error=ApiError, limiter=RateLimiter(30))` |
| `birds/web/static/index.html` | 1 entrée « Académie » dans `#side-menu` (`<a role="menuitem" href="/academie">`) |
| `birds/web/static/i18n.js` | Clé `nav.academy` FR/EN |
| `birds/web/static/app.js` | `academyFromLink()` à côté de `quickFromLink()` |
| `site/*.html`, `site/en/*.html`, `site/assets/site.js` | Lien de pied de page `data-academy` (masqué tant que `site.js` ne l'a pas résolu vers le chat) |
| `docs/ROADMAP.md` | Ligne « Bird Academy » |

---

## 4. Programme

**8 parcours, 55 leçons**, du débutant à l'utilisateur éclairé ; 604 minutes indicatives de leçons, hors quiz de parcours.

### 4.1 Gabarit d'une leçon

Chaque leçon (données, § 7) contient, dans cet ordre :

1. **Objectif** en une phrase (« À la fin, vous saurez… »), durée, illustration laine en tête.
2. **4 à 8 sections** de vrai contenu explicatif (**700 à 1 200 mots en FR, autant en EN**) : titres courts,
   paragraphes, exemples concrets, figures sourcées, encarts « Le saviez-vous ? » portés par l'oiseau guide, encart
   UNESCO quand un principe est en jeu.
3. **Le composant interactif** conçu pour la leçon (§ 5), placé là où il éclaire le texte.
4. **Points clés** (3-5 puces).
5. **Glossaire** de la leçon (4-8 termes, définitions courtes ; agrégé en glossaire général `/academie/glossaire`).
6. **Vérification** : 3 à 5 questions (QCM, vrai/faux, association), notées localement, explication à chaque réponse.
7. **S’exercer librement** sur papier ou avec une consigne à copier. Le chat reste une option.
8. **Sources** de la leçon.

Chaque **parcours** se termine par un **quiz de 10 questions** noté côté serveur, avec explication par
question après notation ; réussi à **70 %** ; reprise illimitée (questions tirées d'une banque de 15-20 par parcours,
ordre et choix mélangés).

Les fichiers de cours bilingues donnent les titres, les illustrations et les activités de chaque leçon. Les tableaux
ci-dessous conservent le plan de conception. Pour contrôler la relecture, consulter le champ `checked` de la leçon
et le registre des sources.

### 4.2 Les parcours

Légende : **Comp.** = composant interactif (§ 5) ; **Ill.** = illustration (clé du § 8).

#### Parcours 1 — Découvrir l'IA (débutant, 6 leçons) · héros `hero-decouvrir`

| # | Leçon | Contenu (sections) | Comp. | Ill. |
| --- | --- | --- | --- | --- |
| 1.1 | Une idée, pas une magie | Définitions (UNESCO, AI Act, OCDE) en mots simples ; l'IA dans la vie quotidienne ; ce qu'on appelle « intelligence » | `sort-cards` « IA ou pas ? » (thermostat, GPS, filtre anti-spam, traducteur…) | `obj-ampoule` |
| 1.2 | Une brève histoire | Turing 1950, Dartmouth 1956, systèmes experts, hivers de l'IA, apprentissage profond 2012, Transformers 2017, IA générative grand public 2022 | `timeline` frise à explorer (clavier ←/→) | `obj-horloge` |
| 1.3 | Règles écrites ou apprentissage | Programmes à règles vs apprentissage automatique ; supervisé, non supervisé, par renforcement | `sort-cards` « Règle ou apprentissage ? » | `obj-engrenages` |
| 1.4 | Apprendre à partir d'exemples | Données, entraînement, généralisation, surapprentissage, jeu de test | `classifier` (points sur un plan, frontière en direct) | `obj-histogramme` |
| 1.5 | Les réseaux de neurones | Neurone artificiel, poids, couches, activation, rétropropagation sans équation | `neural-toy` (curseurs de poids, sortie en direct) | `obj-curseurs` |
| 1.6 | IA faible, forte, générale | Ce que l'IA n'est pas : ni conscience ni intention ; IA spécialisée vs « IA générale » ; débats | `flip-true-false` 6 idées reçues | `robot-geant` |

#### Parcours 2 — Comment un modèle de langage écrit (8 leçons) · héros `hero-langage`

| # | Leçon | Contenu | Comp. | Ill. |
| --- | --- | --- | --- | --- |
| 2.1 | Les jetons | Découpage du texte ; mot rare = plusieurs jetons ; langues inégales ; on calcule au jeton | `tokenizer` (approximation locale étiquetée) | `new-jetons-perles` |
| 2.2 | Le mot suivant | Probabilités, échantillonnage, température, pourquoi deux réponses diffèrent | `next-word` (dés du mot suivant) | `new-des` |
| 2.3 | La fenêtre de contexte | Mémoire de travail limitée, ce qui sort, résumer, documents longs | `context-bucket` | `new-panier` |
| 2.4 | Le pré-entraînement | Corpus, prédiction du mot suivant à grande échelle, ce que le modèle « sait » et ne sait pas, date de coupure | `match` données → capacité | `obj-registre` |
| 2.5 | Affinage et alignement | Ajustement aux consignes, préférences humaines, sur-mesure (le tailleur) | `sort-cards` « pré-entraînement ou affinage ? » | `oiseau-tailleur` |
| 2.6 | La taille d'un modèle | Paramètres, calcul par jeton ≈ 2 × paramètres actifs, distillation, experts spécialisés activés à la demande | `size-slider` (`FLOPS`) | `oiseau-pelote` |
| 2.7 | Raisonner | Étapes intermédiaires, vérifier ses calculs, coût en jetons du raisonnement | `reason-steps` (problème en étapes à remettre dans l'ordre) | `oiseau-pensif` |
| 2.8 | Outils et agents | Rôle des outils et des contrôles humains dans une tâche en plusieurs étapes | `who-does-what` (modèle ou outil ?) | `obj-prise` |

#### Parcours 3 — Pourquoi l'IA consomme (8 leçons, parcours phare) · héros `hero-energie`

| # | Leçon | Contenu | Comp. | Ill. |
| --- | --- | --- | --- | --- |
| 3.1 | Où va l'électricité | Centres de données : calcul sur cartes graphiques (GPU) et puces spécialisées, refroidissement, réseau ; ≈ 415 TWh en 2024 (≈ 1,5 %), ≈ 945 TWh projetés en 2030 (AIE) | `dc-bars` 2024 → 2030 | `datacenter-prise` |
| 3.2 | Entraîner une fois, utiliser chaque jour | Entraînement ponctuel vs usage répété des milliards de fois | `multiplier` (Wh × réponses × personnes × jours) | `oiseau-sablier` |
| 3.3 | Combien pour une réponse ? | Wh par réponse : références publiées (0,24 Wh avec méthode ; 0,34 Wh déclaré) ; ce qui fait varier (longueur, taille, raisonnement) | `energy-calc` (importe `footprint-data.js`) | `obj-eclair` |
| 3.4 | L'eau et la chaleur | Refroidissement, eau sur site et eau de la production d'électricité ; 0,26 mL par requête médiane (Google) | `water-explorer` (choix du refroidissement et du réseau, effet qualitatif + chiffres sourcés) | `obj-goutte` |
| 3.5 | Carbone et mix électrique | g CO₂e/kWh : France 29, UE 213, monde 473 ; même réponse, empreinte très différente | `grid-switch` (même réponse, trois réseaux) | `obj-nuage` |
| 3.6 | Sobriété : la juste taille | Proportionnalité ; petit modèle pour les tâches courantes ; l'outil plutôt que le texte ; consignes précises | `right-size` | `oiseau-valises` |
| 3.7 | Que change la taille d’un modèle ? | Comparer le calcul théorique et les conditions réelles de mesure | `giant-vs-bird` (balance animée calcul par mot, `FLOPS`) | `robot-enveloppe` |
| 3.8 | Rapprocher les besoins de l'énergie disponible | Comparer plusieurs réseaux électriques pour une même consommation | `energy-map` (déplacer l'oiseau vers une source) | `ile-energie` + `obj-france` |

Les leçons distinguent mesure publiée, estimation et hypothèse. Les exercices et les évaluations portent
sur des compétences transférables. Aucun nom de produit à mémoriser. Pour toute comparaison, indiquer ce que
l’on mesure, les limites du calcul et la source utilisée.

#### Parcours 4 — Bien utiliser l'IA (7 leçons) · héros `hero-usage`

| # | Leçon | Contenu | Comp. | Ill. |
| --- | --- | --- | --- | --- |
| 4.1 | Une bonne consigne | Contexte, tâche, format, exemple, contrainte, ton | `prompt-builder` (avant / après) | `obj-bulle` |
| 4.2 | Itérer | Travailler en tours, versions, demander des suites concrètes | `versions` | `obj-tricot` |
| 4.3 | Vérifier | Relire, recouper, demander les sources, tester sur un cas connu | `flag-claims` | `obj-loupe` |
| 4.4 | Les sources | Vérifier l’auteur, la date et la fidélité d’une citation | `match` affirmations ↔ fiches-sources (marquées « exemple ») | `obj-documents` |
| 4.5 | Documents et fichiers | Résumer, extraire, comparer ; limites des longs documents | `match` besoin → méthode | `obj-dossier` |
| 4.6 | Mes données personnelles | Ce qu'on ne colle pas, anonymiser, droits | `sort-cards` « Peut-on le coller ? » | `obj-cle` |
| 4.7 | Où vont mes données ? | Choisir entre service distant, calcul local et décision réservée à une personne | `mode-picker` (situation → mode) | `oiseau-nid-serveur` |

#### Parcours 5 — Limites et erreurs (6 leçons) · héros `hero-limites`

| # | Leçon | Contenu | Comp. | Ill. |
| --- | --- | --- | --- | --- |
| 5.1 | Les hallucinations | Plausible ≠ vrai ; références inventées, dates fausses ; remèdes | `spot-hallucination` | `new-bulle-defaite` |
| 5.2 | Les biais | D'où viennent les biais ; reproduire un déséquilibre ; rééquilibrer | `bias-sort` (candidatures fictives, calcul visible) | `obj-pions` |
| 5.3 | Confiance et calibration | Assurance ≠ exactitude ; « je ne sais pas » | `calibration` (Brier simplifié) | `obj-boussole` |
| 5.4 | Désinformation | Production à grande échelle, réflexes de vérification, recherche inversée | `flag-claims` (fil d'actualité fictif) | `obj-telephone-bulles` |
| 5.5 | Hypertrucages (deepfakes) | Images, voix, vidéos ; indices (mains, reflets, texte, ombres, contexte) ; marquage, provenance | `deepfake-clues` (illustration à indices cliquables, dessin SVG maison) | `new-cadres-jumeaux` |
| 5.6 | Consignes cachées | Repérer les demandes dissimulées dans un document et limiter les autorisations | `hidden-instruction` | `obj-bouclier` |

#### Parcours 6 — Éthique et droits (7 leçons) · héros `hero-ethique`

| # | Leçon | Contenu | Comp. | Ill. |
| --- | --- | --- | --- | --- |
| 6.1 | Un cadre mondial | Recommandation UNESCO 2021, 193 États, 4 valeurs | `values-rose` | `obj-globe` |
| 6.2 | Dix principes, dix questions | Les 10 principes (§ 2.2) en situations | `dilemma` (cartes qui révèlent le principe UNESCO) | `obj-checklist` |
| 6.3 | Des domaines d'action | Éducation, environnement, genre, culture, travail, santé | `tiles` | `obj-puzzle` |
| 6.4 | L'AI Act en une page | Règlement (UE) 2024/1689 modifié par le règlement (UE) 2026/1744, risques et calendrier | `risk-sorter` (10 exemples) et `timeline` (5 jalons) | `new-pyramide` |
| 6.5 | Vos données, vos droits (RGPD) | Information, accès, rectification, opposition, décision automatisée ; CNIL | `rights` | `obj-telephone-cadenas` |
| 6.6 | Droit d'auteur et création | Œuvres d'entraînement, exceptions de fouille de textes, sorties, mention de l'IA | `sort-cards` cas pratiques | `oiseau-chevalet` |
| 6.7 | Emploi et travail | Tâches transformées plutôt que métiers effacés, compétences, dialogue social | `task-split` (métier → tâches automatisables / augmentées / humaines) | `obj-mallette` |

#### Parcours 7 — L'IA au travail (7 leçons) · héros `hero-travail`

| # | Leçon | Contenu | Comp. | Ill. |
| --- | --- | --- | --- | --- |
| 7.1 | Une décision, deux documents | Produire une note et des diapositives fidèles aux mêmes faits | `match` | `obj-portable` |
| 7.2 | Un budget qui se recalcule | Repérer un doublon de 100 €, contrôler puis modifier une quantité | `flag-claims` et mini-tableur | `obj-histogramme` |
| 7.3 | Corriger et tester un programme | Vérifier une réservation au seuil de 10 places | `bug-hunt` et simulation | `oiseau-code` |
| 7.4 | Déléguer une tâche en plusieurs étapes | Préparer, contrôler et reprendre un envoi interrompu | `workflow` | `robot-atelier` |
| 7.5 | Créer un assistant spécialisé | Préparer une fiche de mission et tester les limites des accès | `tiles` | `obj-boite-outils` |
| 7.6 | Cadrer un projet IA | Valeur, données, risques, énergie, mesure ; commencer petit | `framing` (grille + radar SVG) | `obj-cible` |
| 7.7 | Mesurer le gain | Temps gagné, qualité, coût, énergie ; indicateurs avant / après | `roi-calc` (saisie utilisateur, aucun chiffre inventé) | `oiseau-horloge-piece` |

#### Parcours 8 — L'IA et la société, demain (6 leçons) · héros `hero-societe`

| # | Leçon | Contenu | Comp. | Ill. |
| --- | --- | --- | --- | --- |
| 8.1 | Éducation | Apprendre avec l'IA sans s'en remettre à elle ; référentiels UNESCO de compétences | `sort-cards` bons usages | `oiseau-sage` |
| 8.2 | Santé | Imagerie, aide au diagnostic, décision humaine, données de santé | `dilemma` (cas santé) | `new-stethoscope` |
| 8.3 | Culture et création | Diversité culturelle et linguistique, artistes, patrimoine | `tiles` | `oiseau-cadres` |
| 8.4 | Environnement | L'IA pour le climat (prévision, réseaux) et son coût ; bilan net | `balance-sheet` (usages ↔ coûts, qualitatif sourcé) | `obj-eolienne` + `obj-soleil` |
| 8.5 | Égalité et inclusion | Genre, langues, accessibilité, fracture numérique | `bias-sort` variante | `trois-oiseaux` |
| 8.6 | Gouvernance et demain | Qui décide, normes, coopération ; ce que chacun peut faire ; conclusion de l'Académie | `pledge` (choisir 3 engagements, affichés sur le certificat en option) | `obj-drapeau` |

### 4.3 Du quiz au certificat

- **Quiz de parcours.** Le serveur tire dix questions du parcours. Sept bonnes réponses suffisent.
  La correction apparaît après la notation. Le quiz peut être repris dans le même onglet tant que son ticket
  reste valide, pendant deux heures. Si la connexion coupe ou si la réponse est incomplète, **Renvoyer mes
  réponses** récupère la note du même envoi. Après la correction, l’apprenant peut effectuer un nouveau tirage.
- **Certificat de parcours.** Une réussite permet de demander un certificat nominatif pour ce parcours.
  Un résultat de 8/10 donne un certificat affichant 8/10. Les sept autres quiz restent indépendants.
- **Certificat final.** Une fois les huit quiz réussis, demandez le certificat final directement.
  Le serveur additionne les huit notes sur 10 pour obtenir un score sur 80. Un bon score dans un parcours ne
  compense pas une note inférieure à 7 dans un autre. Demander les huit certificats individuels reste facultatif.
- **Reçus antérieurs.** Les reçus signés encore valides, y compris ceux obtenus en invité, comptent pour les
  certificats publics. Chaque reçu est utilisable pendant 366 jours après la réussite. Si un reçu a expiré,
  seul le quiz concerné est à repasser. Les règles des attestations partenaires figurent au § 6.5.
- **Anciens certificats.** Les certificats délivrés avant la transition restent vérifiables avec leur note
  d’origine sur 30. Aucune conversion de cette note en total sur 80 n’est effectuée.

---

## 5. Composants interactifs (`academy-widgets/`)

Tous : JS natif, SVG/CSS, aucun réseau ; partie **pure** exportée et testée ; utilisables au clavier ; résultats dans
une région `aria-live="polite"` ; animations coupées sous `prefers-reduced-motion`. Les composants génériques
(`sort-cards`, `match`, `flag-claims`, `tiles`, `dilemma`) sont paramétrés par les données : un nouvel exercice = une
entrée de données.

| Clé | Leçons | Ce qu'on manipule | Cœur pur |
| --- | --- | --- | --- |
| `sort-cards` | 1.1, 1.3, 2.5, 4.6, 6.6, 8.1 | Cartes à ranger en 2-3 colonnes (boutons « placer dans… », glisser facultatif) | `score(answers, key)` |
| `timeline` | 1.2 | Frise de dates, détail par jalon | — |
| `classifier` | 1.4 | Points de deux couleurs, frontière des centroïdes, point mystère | `centroids`, `classify` |
| `neural-toy` | 1.5 | 2 entrées → 3 neurones → 1 sortie, curseurs de poids, épaisseur des liens = poids | `forward(x, W)` (sigmoïde) |
| `flip-true-false` | 1.6 | Cartes retournables | `score` |
| `tokenizer` | 2.1 | Explorer un découpage simplifié du texte en jetons | `tokenize(text, lang)` (mots, ponctuation, préfixes/suffixes FR/EN ≤ 300) |
| `next-word` | 2.2 | Amorce, 6 candidats (probabilités **illustratives, étiquetées**), curseur température, « Tirer » | `softmax(logits, T)`, `sample(probs, rng)` |
| `context-bucket` | 2.3 | Seau/panier de capacité fixe, messages ajoutés, les plus anciens sortent | `fit(messages, capacity)` |
| `match` | 2.4, 4.4, 4.5, 7.1 | Associer (menus accessibles) | `score` |
| `size-slider` | 2.6 | Paramètres 1 Md → 1 000 Md (log), disques d'aire proportionnelle, calcul par mot | `flopsPerToken` (`FLOPS`) |
| `reason-steps` | 2.7 | Remettre des étapes dans l'ordre (monter/descendre) | `check(order)` |
| `who-does-what` | 2.8 | Tâche → modèle ou outil | `score` |
| `dc-bars` | 3.1 | Barres 2024 → 2030 animées, tableau `sr-only` | `scale` |
| `multiplier` | 3.2 | Wh × réponses × personnes × jours → Wh, kWh, MWh | `total` |
| `energy-calc` | 3.3 | Réponses/jour, Wh/réponse (préréglages sourcés), réseau FR/UE/monde → Wh, g CO₂e, mL, équivalences sourcées | `yearly(wh, perDay, grid)` via `footprint-data.js` |
| `water-explorer` | 3.4 | Coupe SVG d'un centre de données (serveurs, refroidissement, réseau) ; chaque zone révèle son rôle ; mL d'eau par volume d'usage | `waterFor(wh)` (`WATER`) |
| `grid-switch` | 3.5 | Une réponse, trois réseaux, barres g CO₂e | `grams(wh, g)` |
| `right-size` | 3.6 | 6 demandes → petit modèle / grand modèle / outil ; jauge relative qualitative | `score` |
| `giant-vs-bird` | 3.7 | Le robot géant et l'oiseau sur une balance ; curseur de taille ; calcul par mot | `ratio(pBig, pSmall)` |
| `energy-map` | 3.8 | Déplacer l'oiseau (clavier) vers soleil, vent, eau, réseau ; empreinte de la même réponse selon le réseau | `co2For(wh, grid)` |
| `prompt-builder` | 4.1 | Cinq options pour observer les effets de la consigne sur un courriel fictif | `build(parts)`, `variantKey` |
| `versions` | 4.2 | Réviser une invitation en trois tours puis contrôler le lieu et l’heure | `step(state, choice)` |
| `flag-claims` | 4.3, 5.4, 7.2 | Marquer les passages à vérifier / faux | `score` |
| `mode-picker` | 4.7 | Situation → service en ligne / sur l’appareil / décision humaine | `score` |
| `spot-hallucination` | 5.1 | Texte avec passages cliquables (référence inventée, date fausse…) | `score` |
| `bias-sort` | 5.2, 8.5 | Constituer un jeu d'entraînement ; un « modèle » de comptage reproduit le déséquilibre ; rééquilibrer | `train(set)`, `predict` |
| `calibration` | 5.3 | Confiance par question (curseur) → score de calibration expliqué | `brier` |
| `deepfake-clues` | 5.5 | Image SVG maison avec 6 indices à trouver | `score` |
| `hidden-instruction` | 5.6 | Extrait de page avec passage pâle à trouver (tabulation sur les passages) | `score` |
| `values-rose` | 6.1 | 4 pétales → paraphrase + exemple | — |
| `dilemma` | 6.2, 8.2 | Carte situation → choisir le(s) principe(s) → révélation UNESCO (paraphrase + renvoi) | `score(chosen, principles)` |
| `tiles` | 6.3, 7.5, 8.3 | Tuiles « ce que dit le cadre / ce que vous pouvez faire » | — |
| `risk-sorter` | 6.4 | Pyramide 4 étages, 10 exemples à classer ; frise du calendrier | `score` |
| `rights` | 6.5 | Situation → droit + démarche | `score` |
| `task-split` | 6.7 | Métier → tâches en 3 colonnes | — (réflexif) |
| `bug-hunt` | 7.3 | 10 lignes de code, une erreur, indices progressifs | `score` |
| `workflow` | 7.4 | Ordonner 6 étapes ; « envoyer » avant « valider » → principe contrôle humain | `check(order)` |
| `framing` | 7.6 | 5 curseurs → radar SVG + recommandation (règles affichées) | `advise(scores)` |
| `roi-calc` | 7.7 | Saisie temps/qualité/coût/énergie → avant/après | `gain(inputs)` |
| `balance-sheet` | 8.4 | Usages bénéfiques ↔ coûts, sourcés | — |
| `pledge` | 8.6 | Choisir 3 engagements parmi 10 | `valid(choice)` |
| `quiz` | toutes | QCM / vrai-faux / association, une question à la fois | `grade(local)` ; distant : § 6 |

Le **guide oiseau** (`guide.js`) accompagne : astuce (oiseau neutre), bonne réponse (oiseau content), erreur
(oiseau surpris), question ouverte (oiseau pensif) ; image décorative (`alt=""`), le texte du guide porte le sens.

---

## 6. Notation serveur, reçus et certificat

### 6.1 API

| Méthode | Chemin | Rôle |
| --- | --- | --- |
| `GET` | `/api/academy/quiz/{parcours}` | Tire 10 questions de la banque, **sans réponses** ; rend `{questions, ticket, expires, pass}`. Le ticket signé associe les questions à leur ordre de réponses pour 2 h |
| `POST` | `/api/academy/quiz/{parcours}` | `{ticket, answers, submission_id?}` → vérifie le ticket, note côté serveur et rend `{score, total, passed, explanations, receipt}`. Le reçu signé `{k:"course", c, s, n, iat}` accompagne les réussites |
| `POST` | `/api/academy/certificate` | Avec `{name, lang, course, receipts: [jeton], pledges?}`, vérifie le reçu du parcours demandé. Avec `{name, lang, receipts, pledges?}`, vérifie les huit reçus de parcours distincts. Retourne `{token, id, url, scope, course}`. |
| `GET` | `/api/academy/certificate/{jeton}` | Vérifie la signature et la révocation. Renvoie notamment `valid`, `scope`, `course`, `legacy_exam`, le nom déclaré, la date, le score, les parcours et l’identifiant, ou `{valid:false, reason}`. |

`scope` vaut `course` pour un certificat individuel et `final` pour l’ensemble du cursus. Dans le premier cas,
`course` contient l’identifiant du parcours. Dans le second, il vaut `null`. La vérification signale les anciens
certificats sur 30 par `legacy_exam: true`. La création d’un certificat demande uniquement des reçus de quiz.
L’absence de `course` dans le corps de la requête sélectionne le certificat final. Une valeur explicite
`null` est refusée. Si une banque est indisponible, les autres parcours conservent leurs certificats individuels.
Le serveur signale l’indisponibilité du certificat final par `409 certificate_closed`.

**Reprise des envois.** L’interface ajoute aux deux requêtes POST un `submission_id` aléatoire de
32 caractères hexadécimaux minuscules. Les anciens clients peuvent l’omettre et conservent le comportement
à usage unique. Le renvoi du quiz exige le même ticket encore valide, la même session de compte ou
le même statut anonyme, le même identifiant et les mêmes réponses. Un changement d’identité
(`409 account_changed`) ou une soumission différente sur ce ticket déjà noté (`409 already_graded`)
ne donne accès ni à la note, ni aux explications, ni au reçu. Le navigateur garde l’envoi en attente
dans le stockage de l’onglet tant que le ticket est utilisable, si ce stockage est disponible.

Le formulaire de certificat réutilise son identifiant jusqu’à sa fermeture. Le serveur vérifie les reçus
à chaque demande et réutilise la date de délivrance pour une demande identique. L’identifiant public
du certificat reste ainsi le même après une coupure. Les caches sont limités à un processus et à
20 000 tickets de quiz et 4 096 dates de délivrance. Ils conservent des empreintes HMAC, les reçus
de réussite et les dates. Aucun nom ou choix de réponse en clair n’y est stocké. Une éviction,
un redémarrage ou un changement de processus peut faire perdre cette protection contre les doublons.

Limites : `same_origin`, 30 requêtes/min/IP, corps ≤ 16 Kio, nom 2-60 caractères (normalisé NFC, caractères de
contrôle et bidi refusés, espaces repliés), aucun journal du nom. Erreurs via `ApiError`.

### 6.2 Signature

- Clé : `K = HMAC-SHA-256(s.signing_secret, "bird-academy-v1")` (dérivée de `BIRD_SIGNING_SECRET` ; jamais la clé
  brute). Version `v1` dans chaque jeton pour la rotation.
- Jeton : `base64url(json_compact(payload)) + "." + base64url(HMAC(K, payload)[:16])` ; comparaison en temps constant.
- **ID court** affiché : `BA-` + 4 groupes de 4 caractères base32 Crockford des 10 premiers octets de
  `HMAC(K, "id" + payload)` (ex. `BA-7K2M-Q9XD-4FTP-H3WN`).
- Si `s.signing == "ephemeral"` (pas de secret configuré) : l'API certificat répond 503
  (« Le certificat n'est pas disponible sur cette instance ») ; les instances publiques configurent `BIRD_SIGNING_SECRET` (déjà requis par les comptes).
- **Certificat nominatif**. Le nom figure uniquement dans le jeton que l'apprenant détient et choisit de partager.
  La liste d'identifiants `BIRD_ACADEMY_REVOKED` permet une révocation exceptionnelle.

Les tickets signés lient les questions présentées à l’ordre des réponses. Le serveur communique la correction
après notation et vérifie chaque reçu avant de signer un certificat. Le nom est déclaré par l’apprenant.
Le certificat de suivi et de réussite est non diplômant.

### 6.3 Les certificats

L’apprenant peut demander le certificat d’un parcours réussi ou, après les huit réussites, celui du cursus.
Le lien public `/academie/certificat/<jeton>` et son équivalent anglais permettent au destinataire de vérifier
le certificat. Partager ce lien ou le QR code révèle le nom déclaré, le résultat, les parcours indiqués et les engagements que l’apprenant a choisi d’inclure.

- Composition (A4 paysage, `@page { size: A4 landscape; margin: 0 }`, marges intérieures 18 mm) :
  - en-tête : logo Bird (`brand/logo-horizontal.svg` / `-dark`) ;
  - intitulé du certificat et parcours concerné ou mention de la réussite du cursus complet,
  - « décerné à » + **nom** en très grand (Plus Jakarta Sans) ;
  - date localisée, note du parcours sur 10 ou somme des notes sur 80 et liste des parcours validés,
  - illustration : l'oiseau qui célèbre avec son diplôme (`oiseau-diplome`) et le parchemin scellé (`obj-parchemin`)
    en sceau ;
  - ligne de signature « Pour Bird — l'équipe Bird Academy » (signature graphique maison en SVG), mention « conçu en
    France » et message de marque en pied ;
  - identifiant court, domaine et QR code de vérification, mention « certificat de suivi et de réussite, non diplômant »
    et crédit des illustrations. Le lien cliquable à l’écran et dans le PDF contient l’adresse signée complète,
    reprise par le QR code dans le document et son export PNG. L’identifiant seul ne permet pas de vérifier le certificat.
- Actions : **Imprimer / Enregistrer en PDF** (`window.print()`, CSS d'impression : fond blanc, pas d'en-tête de
  page, images en `-1024`) ; **Télécharger** (PNG 3508 × 2480 rendu localement par `canvas` à partir du SVG du certificat et des
  images locales) ; **Copier le lien de vérification**.
- Page publique : bandeau « Certificat authentique — signé par Bird » (vert, icône + texte) ou « Ce certificat n'est
  pas valide » (raison : signature, révoqué, format) ; `noindex` ; aucune donnée tierce.
- En anglais, « Course certificate » ou « Final Bird Academy certificate » selon la portée.

### 6.4 Reprise sur le compte du chat

`/api/academy/progress` utilise le cookie de session du chat. Le serveur détermine le propriétaire de la ligne.
L'identifiant opaque `account` détecte un changement de compte dans un autre onglet. La route exige la même origine,
refuse les corps de plus de 16 Kio et accepte 120 requêtes par minute par compte, indépendamment des quiz.

| Méthode | Effet |
| --- | --- |
| `GET` | En invité, renvoie `signed_in: false` et les modes de connexion disponibles. Pour un compte, renvoie `signed_in: true`, `account`, `rev`, `epoch` et `progress`. La lecture ne crée aucune ligne. |
| `PUT` | Enregistre `{account, rev, epoch, progress}` si la version correspond encore. Le serveur limite `progress` aux champs `v: 1`, `seen` (dernière ouverture par leçon, en millisecondes), `done` (leçons terminées) et `receipts` (justificatifs de réussite aux quiz). Il vérifie la signature et la validité des réussites à chaque écriture et lecture. |
| `DELETE` | Reçoit `{account, rev, epoch}`, efface la progression et avance les compteurs `rev` et `epoch`. La suppression du compte supprime aussi les compteurs. |

Par compatibilité, le serveur accepte encore le champ `exam` d’un ancien client. Ce reçu historique,
même signé et valide, ne remplace aucun des huit reçus de parcours.

En cas de conflit, la réponse **409** contient la version courante. Si `epoch` est inchangé, fusionner les
marques locales en attente avec cette version avant de réessayer. Si `epoch` a changé, un effacement est intervenu.
Abandonner la copie antérieure. Une déconnexion (**401**) ou un changement de compte (**403**) suspend les écritures.
Une indisponibilité du stockage (**503**) laisse intacte la copie locale.

### 6.5 Programmes partenaires et attestations

Un organisme peut proposer une sélection ordonnée de parcours parmi ceux dont le quiz est ouvert.
L'apprenant rejoint le programme depuis son compte Bird. Il peut aussi continuer à suivre tous les cours publics.
L'attestation partenaire constate la réussite des seuls quiz de la sélection. Les certificats publics de parcours
et le certificat final restent accessibles selon les conditions du § 4.3, indépendamment de cette attestation.

**Administration.** La console existante utilise `GET` et `POST /api/admin/academy/programs`. Elle liste
20 programmes par page et donne uniquement le nombre d'inscrits pour chacun. Toute écriture exige une session
administrateur valide, la même origine et l'en-tête `X-Bird-Admin: 1`. À la création, renseigner l'organisme,
l'intitulé, le logo et les parcours dans l'ordre souhaité. Ces données restent fixes pour que les anciennes
attestations gardent leur sens. Pour une sélection différente, créer un autre programme.

Bird accepte les logos PNG, JPEG ou WebP fixes jusqu'à 1 Mio, 4 096 pixels par côté et 8 millions de pixels.
Le serveur décode les pixels et produit un PNG sans métadonnées, de 288 pixels de côté et 64 Kio au maximum.
Les URL distantes et les SVG sont refusés.

Le code d'accès aléatoire comporte 16 caractères regroupés par quatre. La console ne l'affiche qu'à la création
ou au renouvellement. Seule son empreinte HMAC est conservée. Les actions de gestion passent par
`POST /api/admin/academy/programs/{id}/{action}`.

| Action | Nouvelles inscriptions | Attestations des personnes déjà inscrites |
| --- | --- | --- |
| `rotate` | Le nouveau code remplace immédiatement l'ancien. | Inchangées |
| `revoke` | Bloquées jusqu'au renouvellement | Inchangées |
| `pause` | Bloquées, quel que soit le code | Émission suspendue |
| `resume` | Possibles si un code est actif | Émission rétablie |

**Espace apprenant.** Sous `/api/academy/program`, chaque écriture exige le champ `account` de la session
du chat (§ 6.4). Un changement de compte dans un autre onglet interrompt l'action.

| Requête | Effet |
| --- | --- |
| `GET` | Retrouve le programme ou renvoie `program: null`. |
| `POST /join` | Contrôle le code envoyé dans le corps de la requête. Une seule inscription à la fois. |
| `DELETE` | Quitte le programme identifié par `id`. La progression reste disponible pour les cours publics. |
| `POST /certificate` | Vérifie l'inscription, le programme actif et les reçus de réussite des quiz sélectionnés. Renvoie le jeton signé, son identifiant et le lien de vérification. |
| `GET /verify/{jeton}` | Vérifie publiquement la signature, une éventuelle révocation et l'empreinte du programme. |

Le quiz doit être commencé et terminé avec le même compte pour que son reçu signé contienne l'identifiant opaque
`u`. L'attestation exige un reçu valide de ce compte par parcours, obtenu dans les 366 derniers jours. Les quiz
réussis en invité ou avant l'ajout de cet identifiant restent valables pour le certificat public. Pour les faire
compter dans un programme partenaire, repasser ces quiz en étant connecté.

Le nom inscrit sur l'attestation est déclaré par l'apprenant. Il figure dans le jeton signé, lisible par toute
personne qui reçoit le lien `/academie/attestation/{jeton}` ou `/en/academy/attestation/{jeton}`. Les pages sont
exclues de l'indexation. La clé de signature dédiée et le type `partner` séparent les deux justificatifs.
Le jeton engage le nom, la date, la langue et une empreinte de l'organisme, du programme, du logo et des parcours
ordonnés. La vérification nécessite l'accès au programme en base. Les attestations émises restent vérifiables
après un départ, une suspension ou une révocation du code. Pour invalider une attestation précise, ajouter son
identifiant à `BIRD_ACADEMY_REVOKED`.

---

## 7. Format des données

`static/academy/courses/<id>.json` (un fichier par parcours, FR + EN). Type `L = { "fr": string, "en": string }`.

```json
{
  "id": "consomme",
  "order": 3,
  "level": 1,
  "minutes": 80,
  "hero": "hero-energie",
  "title": { "fr": "Pourquoi l'IA consomme", "en": "Why AI uses energy" },
  "lead": { "fr": "…", "en": "…" },
  "lessons": [
    {
      "id": "une-reponse",
      "minutes": 10,
      "art": "obj-eclair",
      "checked": "2026-12",
      "title": { "fr": "Combien pour une réponse ?", "en": "How much for one answer?" },
      "goal": { "fr": "…", "en": "…" },
      "sections": [
        { "title": { "fr": "…", "en": "…" },
          "blocks": [
            { "kind": "p", "text": { "fr": "…", "en": "…" } },
            { "kind": "figure", "value": { "fr": "≈ 0,24 Wh", "en": "≈ 0.24 Wh" },
              "caption": { "fr": "…", "en": "…" }, "source": "google-2025" },
            { "kind": "tip", "mood": "thinking", "text": { "fr": "…", "en": "…" } },
            { "kind": "unesco", "principle": 4, "text": { "fr": "…paraphrase…", "en": "…" } },
            { "kind": "widget", "key": "energy-calc", "props": { "perDay": 20, "grid": "fr" } }
          ] }
      ],
      "takeaways": [{ "fr": "…", "en": "…" }],
      "glossary": [{ "term": { "fr": "Wattheure (Wh)", "en": "Watt-hour (Wh)" }, "def": { "fr": "…", "en": "…" } }],
      "check": [
        { "q": { "fr": "…", "en": "…" }, "choices": [{ "fr": "…", "en": "…" }], "answer": 1, "why": { "fr": "…", "en": "…" } }
      ],
      "tryIt": { "fr": "Combien d'énergie représentent [20] questions par jour…", "en": "…" },
      "sources": ["google-2025", "rte-2025", "ademe-impactco2"]
    }
  ]
}
```

Banque serveur `birds/web/academy_bank/<id>.json` : `{ "questions": [ { "id": "consomme-q07", "q": L, "choices":
[L], "answer": 2, "why": L, "lesson": "une-reponse" } ] }` (15 à 20 questions par parcours).

Règles vérifiées par test : identifiants uniques conformes ; chaque `L` a `fr` et `en` non vides ; 5-8 leçons par
parcours, 4-8 sections par leçon, 3-5 questions de vérification, 4-8 termes de glossaire ; **nombre de mots FR par
leçon entre 700 et 1 200** et écart EN/FR ≤ 25 % ; chaque `figure.source` et `sources[*]` existe dans `sources.json`
(URL `https://`) ; `tryIt` ≤ 400 caractères, sans URL ; `widget.key` au registre ; `art` présent dans
`static/academy/wool/` ; aucun HTML dans les textes (rendu par `h()` / `textContent`) ; **mots interdits** absents
(noms de modèles de base, nombres de cartes graphiques, lieux d'hébergement, énergie d'entraînement de Bird). Le test de neutralité couvre les consignes et les quiz. Aucune réponse de la banque serveur ne doit figurer dans `static/`.

Progression `bird.academy.v1` :

```json
{ "v": 1, "seen": { "consomme.une-reponse": 1765400000000 }, "done": ["consomme.une-reponse"],
  "check": { "consomme.une-reponse": [1, 1, 0] },
  "receipts": { "consomme": "<reçu>" }, "certificates": { "consomme": "<certificat>" }, "cert": "<certificat final>",
  "award": "<jeton d'attestation facultatif>", "pledges": [] }
```

Lecture tolérante (valeur corrompue → état vide), taille bornée (≤ 64 Kio), export JSON et effacement en un bouton.
La synchronisation du compte exclut les champs locaux `check`, `cert`, `certificates`, `award` et `pledges`.

---

## 8. Direction visuelle et illustrations en laine

### 8.1 Direction

- **Magnifique, calme, généreux** : colonne de lecture 680 px, titres Plus Jakarta Sans (`--display`) 40-56 px,
  texte DM Sans 18 px / 1,65 (17 px à 360 px), sections espacées de 64-96 px, une seule couleur d'interaction
  (`--accent`), le vert `--eco` réservé au parcours énergie.
- **La laine comme identité** : chaque parcours a une **scène héros** (carte teintée pleine largeur, image détourée
  posée dessus) ; chaque leçon une **vignette** laine en tête (160-240 px) ; l'oiseau guide dans les encarts ; les
  **robots géants gris** racontent « gros modèles » face à **l'oiseau léger** (accueil, parcours 3).
- **Clair / sombre** : images WebP à fond transparent posées sur des cartes teintées (`--wool-card`: crème très pâle
  en clair, bleu nuit `#16213a` en sombre) avec une ombre douce intégrée en CSS ; aucune double version d'image.
- **Fonds non transparents** : les images du propriétaire sur fond gris ou bleu nuit sont **détourées** une fois
  (outil de détourage Higgsfield, ou rejetées si le détourage abîme les fibres) avant d'entrer dans `wool/`.
  Les images « film » 9:16 (forêt, papier, métal, chat) ne sont pas utilisées, sauf `94ab82d1` et `7d914279`
  (laine, scène complète) en bandeau photo de l'histoire de marque (cartes à coins arrondis, plein cadre).
- **Formats** : `-480.webp` (≤ 60 Ko) et `-1024.webp` via `srcset` ; `loading="lazy"` sauf le héros ;
  `width`/`height` posés (pas de saut de mise en page).
- **Crédit** affiché en pied de chaque page et sur le certificat : « Illustrations : Bird, laine feutrée (générées avec
  Higgsfield) » / EN « Illustrations: Bird, needle-felted wool (generated with Higgsfield) ». Ce sont les générations
  du propriétaire : pas de licence tierce.
- **Mouvement** : légère respiration de l'oiseau guide (2 px, 4 s) et apparition des cartes ; tout coupé sous
  `prefers-reduced-motion`.

### 8.2 Table des illustrations

Fichiers sources : export Higgsfield du propriétaire (90 WebP ≤ 1024 px). « Fond » : T = transparent, D = à détourer.
Références Higgsfield : oiseau `0a9fa4d6-7c2d-4d44-b1cf-740a5383a649`, objets (style) `a80d421f-4017-4033-afc2-9521b6d2ef81`,
robot géant `f285710a-e056-4d3a-9f75-49565fcca6f3`, scène oiseau + robot `c927377d-a042-4117-b767-921e6d6dc1ea`.

**Personnages et scènes (existants)**

| Clé | Usage | Fichier (job) | Fond |
| --- | --- | --- | --- |
| `oiseau-academie` | Accueil, guide « neutre », favicon de l'Académie | `0a9fa4d6` (oiseau au mortier) | T |
| `chemin-drapeaux` | Héros de l'accueil (parcours en jalons) | `8d9102fc` | T |
| `oiseau-pensif` | Guide « pensif » ; leçon 2.7 | `cf73ebf6` | T |
| `oiseau-sage` | Certificats et leçon 8.1 | `7f81ec6f` | T |
| `grand-frere` | Illustration pour comparer des modèles (parcours 2.6) | `ca8ce2bd` | T |
| `robot-geant` | Leçon 1.6 ; histoire « gros modèles » | `f285710a` | T |
| `robot-enveloppe` | Leçon 3.7 (le géant peine sur une petite tâche, l'oiseau sourit) | `c927377d` | T |
| `robot-bureau` | Accueil, bandeau marque | `5c41e317` | T |
| `bandeau-main` | Bandeau photo marque (oiseau dans la main du géant de laine) | `94ab82d1` | scène |
| `bandeau-geants` | Héros desktop parcours 3 (géants qui se mesurent, l'oiseau vole vers les éoliennes) | `7d914279` | scène |
| `datacenter-prise` | Leçon 3.1 | `c9f39704` | T |
| `serveurs-eolienne` | Encart 3.7 (trop gros pour l'énergie disponible) | `6dc5e619` | T |
| `tour-serveurs` | Composant `water-explorer` | `223a434a` | T |
| `ile-energie` | Héros parcours 3 ; leçon 3.8 | `21c2b67e` | T |
| `oiseau-sablier` | Leçon 3.2 | `1fb1c147` | T |
| `oiseau-valises` | Leçon 3.6 | `39f0181f` | T |
| `oiseau-pelote` | Leçon 2.6 (distiller : grosse pelote → petite pelote dense) | `dc189e83` | T |
| `oiseau-aiguilleur` | Encart 2.6 (experts activés à la demande) | `95cd91f0` | T |
| `oiseau-tailleur` | Leçon 2.5 (affinage sur mesure) | `20e45392` | T |
| `oiseau-bulle` | Héros parcours 2 | `92402255` | T |
| `oiseau-code` | Leçon 7.3 | `54154f08` | T |
| `oiseau-nid-serveur` | Leçon 4.7 (mode sécurisé, local) | `53ab2bad` | T |
| `oiseau-chevalet` | Leçon 6.6 | `b36d79b4` | T |
| `oiseau-cadres` | Leçon 8.3 | `4a3dec1a` | T |
| `oiseau-horloge-piece` | Leçon 7.7 | `2e0a29e3` | T |
| `robot-atelier` | Leçon 7.4 | `644d2b4f` | T |
| `oiseau-boussole` → `hero-usage` | Héros parcours 4 | `e4401ce2` | D |
| `oiseau-balance` → `hero-ethique` | Héros parcours 6 | `eebcf6e1` | D |
| `trois-oiseaux` → `hero-societe` | Héros parcours 8 ; leçon 8.5 | `c84c0c94` | D |

**Objets (existants)**

| Clé | Leçon | Fichier | Fond |
| --- | --- | --- | --- |
| `obj-ampoule` | 1.1 | `047f63c5` | T |
| `obj-horloge` | 1.2 | `7c941469` | T |
| `obj-engrenages` | 1.3 | `ada08805` | T |
| `obj-histogramme` | 1.4, 7.2 | `745aa4eb` | T |
| `obj-curseurs` | 1.5 | `fd51b4ae` | T |
| `obj-registre` | 2.4 | `753d55b6` | T |
| `obj-prise` | 2.8 | `134e3b6b` | T |
| `obj-eclair` | 3.3 | `245638a2` | T |
| `obj-goutte` | 3.4 | `e5d99145` | T |
| `obj-nuage` | 3.5 | `36332a4d` | T |
| `obj-france` | 3.8, pied « conçu en France » | `a2d7b3a2` | T |
| `obj-bulle` | 4.1 | `67aa1765` | T |
| `obj-tricot` | 4.2 | `95d3a80e` | T |
| `obj-loupe` | 4.3 | `574fa9d5` | T |
| `obj-documents` | 4.4 | `2aba07e0` | T |
| `obj-dossier` | 4.5 | `165de385` | T |
| `obj-cle` | 4.6 | `2fd44108` | T |
| `obj-pions` | 5.2 | `c1e1d769` | T |
| `obj-boussole` | 5.3 | `87739b1f` | D |
| `obj-telephone-bulles` | 5.4 | `483d45f0` | T |
| `obj-bouclier` | 5.6 | `cc625353` | T |
| `obj-globe` | 6.1 | `ddcc796c` | T |
| `obj-checklist` | 6.2 | `3db0399e` | T |
| `obj-puzzle` | 6.3 | `15efbc9a` | T |
| `obj-telephone-cadenas` | 6.5 | `33f5af8d` | T |
| `obj-mallette` | 6.7 | `4c3957cc` | T |
| `obj-portable` | 7.1 (écran vide : aperçu de document en CSS par-dessus) | `89ea466f` | T |
| `obj-boite-outils` | 7.5 | `a80d421f` | D |
| `obj-cible` | 7.6 | `4b71ddd3` | D |
| `obj-eolienne` | 8.4 | `488a3ee1` | T |
| `obj-soleil` | 8.4, `energy-map` | `298cb0c7` | T |
| `obj-drapeau` | 8.6 | `54cf762b` | T |
| `obj-parchemin` | Certificat (sceau) | `38f553ae` | T |
| `obj-badge` | Quiz de parcours réussi | `c78a00b6` | T |
| `obj-mortier` | Page des certificats | `fcdd6d44` | D |

**Nouvelles générations (13 sur un budget de 16)** — modèle `seedream_5_5`, fond transparent, mêmes tournures que les
prompts du propriétaire.

| Clé | Usage | Format | Références | Prompt |
| --- | --- | --- | --- | --- |
| `oiseau-content` | Guide « bonne réponse » | 1:1 | `0a9fa4d6`, `eebcf6e1` | The same small blue and cream needle-felted wool bird as the reference (blue cap, back, wings and tail, cream-white face and belly, dark beak, black bead eye, no hat), joyful, both wings slightly raised in a happy little hop, eyes squeezed in a smile. Handmade, visible wool fibres, same craft style and colours as the reference. One bird only, whole bird visible with margin. No letters, no text, no logo. Isolated on transparent background, soft studio light. |
| `oiseau-surpris` | Guide « à revoir » | 1:1 | `0a9fa4d6`, `eebcf6e1` | The same small blue and cream needle-felted wool bird as the reference (no hat), surprised, leaning back a little, wings lifted, beak slightly open, bead eye wide, a tiny cream felt puff above its head. Gentle and funny, never sad. Handmade, visible wool fibres, same craft style and colours as the reference. One bird only, whole bird visible with margin. No letters, no text, no logo. Isolated on transparent background, soft studio light. |
| `oiseau-diplome` | Certificat, page de réussite | 1:1 | `0a9fa4d6`, `38f553ae` | The same small blue wool bird with the small blue felt square academic hat and tassel as the reference, standing proudly and holding with one wing a rolled cream felt parchment tied with a blue felt ribbon and a round blue seal, as in the second reference. Celebration mood, a few tiny cream felt confetti dots floating around. Handmade needle-felted craft, same wool texture as the reference. No letters, no text, no logo. Isolated on transparent background, soft studio light. |
| `new-jetons-perles` | 2.1 | 4:3 | `a80d421f`, `0a9fa4d6` | Handmade needle-felted wool scene, same wool texture and blue and cream palette as the reference. The same small blue wool bird as the reference threads a long cream yarn through a row of round felt beads of different sizes and alternating blue and cream colours, like a necklace being made bead by bead. Clean, minimal, airy composition. No letters, no text, no numbers, no logo. Isolated on transparent background, soft studio light. |
| `new-des` | 2.2 | 1:1 | `a80d421f` | A single small needle-felted wool object: two soft rounded dice, one blue and one cream, with felt dots of the opposite colour, one tumbling slightly, handmade, visible wool fibres, exactly the same craft style, colours and material as the reference objects. One object only, centred, whole object visible with wide margin around it, transparent background, no scenery, no table, no shadow, no text, no letters. |
| `new-panier` | 2.3 | 1:1 | `a80d421f` | A single small needle-felted wool object: a round woven basket in blue felt filled to the brim with small cream and blue wool balls, one ball tumbling out over the rim, handmade, visible wool fibres, exactly the same craft style, colours and material as the reference objects. One object only, centred, whole object visible with wide margin, transparent background, no scenery, no table, no shadow, no text, no letters. |
| `new-bulle-defaite` | 5.1 | 1:1 | `a80d421f`, `0a9fa4d6` | Handmade needle-felted wool scene, same wool texture as the reference. The same small blue wool bird as the reference, holding a tiny blue felt magnifying glass, inspects a large cream wool speech bubble whose edge is coming apart into a loose tangled thread. Curious, gentle, slightly humorous. Clean, minimal composition. No letters, no text, no logo. Isolated on transparent background, soft studio light. |
| `new-cadres-jumeaux` | 5.5 | 4:3 | `a80d421f`, `0a9fa4d6` | Handmade needle-felted wool scene, same wool texture and blue and cream palette as the reference. Two identical small felt picture frames side by side, each holding a felted portrait of the same small blue bird; in the right frame the bird has a subtle oddity: three legs and a reflection that does not match. The same small blue wool bird as the reference stands in front, looking from one frame to the other. Clean, minimal. No letters, no text, no logo. Isolated on transparent background, soft studio light. |
| `new-pyramide` | 6.4 | 1:1 | `a80d421f` | A single small needle-felted wool object: a stepped pyramid of four stacked felt tiers, the bottom tier wide and cream, then light blue, then mid blue, the small top tier deep blue, handmade, visible wool fibres, exactly the same craft style, colours and material as the reference objects. One object only, centred, whole object visible with wide margin, transparent background, no scenery, no table, no shadow, no text, no letters. |
| `new-stethoscope` | 8.2 | 1:1 | `a80d421f` | A single small needle-felted wool object: a stethoscope with blue felt tubing and a cream felt chest piece, resting around a small soft cream wool heart, handmade, visible wool fibres, exactly the same craft style, colours and material as the reference objects. One object only, centred, whole object visible with wide margin, transparent background, no scenery, no table, no shadow, no text, no letters. |
| `hero-decouvrir` | Héros parcours 1 | 16:9 | `0a9fa4d6`, `cf73ebf6` | Handmade needle-felted wool scene, front view, same wool texture and blue and cream palette as the reference. The same small blue wool bird as the reference stands on the left, looking up at a large airy network of round cream felt nodes linked by blue yarn threads, arranged in three gentle layers like a neural network, a few nodes softly glowing. Clean, minimal, airy composition with empty space. No letters, no text, no numbers, no logo. Isolated on transparent background, soft studio light. |
| `hero-limites` | Héros parcours 5 | 16:9 | `0a9fa4d6`, `c927377d` | Handmade needle-felted wool scene, same wool texture as the reference. A huge grey wool robot proudly holds up a large cream wool speech bubble that is visibly tangled and knotted inside, while the same small blue wool bird as the reference, standing on a felt book at its feet, points at the knot with a tiny felt magnifying glass. Strong contrast of scale, humorous and gentle. Clean, minimal composition. No letters, no text, no logo. Isolated on transparent background, soft studio light. |
| `hero-travail` | Héros parcours 7 | 16:9 | `0a9fa4d6`, `a80d421f` | Handmade needle-felted wool scene, front view, same wool texture and blue and cream palette as the reference. The same small blue wool bird as the reference works at a tiny wooden desk with a felt laptop, a blue felt folder, a small felt bar chart and a cup of felt pencils; a small cute blue wool robot helper hands it a cream felt sheet. Calm, organised, cosy. Clean, minimal, airy composition. No letters, no text, no numbers, no logo. Isolated on transparent background, soft studio light. |

Réserve (3 générations) : reprises si un résultat ne tient pas le style ; détourage des 7 images marquées D
(outil de détourage, pas une génération).

Héros par parcours : 1 `hero-decouvrir` (NEW), 2 `oiseau-bulle`, 3 `ile-energie` (+ `bandeau-geants` en bureau),
4 `oiseau-boussole`, 5 `hero-limites` (NEW), 6 `oiseau-balance`, 7 `hero-travail` (NEW), 8 `trois-oiseaux`.

Écartés : `2bd20f53`, `b1f54524` (papier), `fc0f527b`, `f5a5b0cb` (métal), `d5ef72dc` (chat), `ccf5c39b`,
`6eaff1fc`, `79f1f5c2`, `47ffe587`, `a7bbc2f6`, `79921467` (style film / décor forêt, autre personnage),
`332b4562`, `6473352b`, `7f6b0b79`, `80102bbd` (autre oiseau, bec orange, fond bleu nuit), doublons
(`387f9e8a`, `2341b43c`, `3c27f5ac`, `c736a08c`, `d822b7d9`, `ea3bfac6`, `e16bf882`, `2a9463a4`, `1737f592`,
`30c4ebf3`). `d822b7d9` (oiseau en vol, D) est une option pour l'écran de chargement.

---

## 9. Accessibilité

- Structure : `header`, `nav` (fil d'Ariane `aria-label`), `main`, un `h1` par page, titres hiérarchisés ; lien
  d'évitement ; `lang` sur `<html>`, termes anglais balisés `lang="en"` en FR.
- Clavier : tout composant utilisable sans souris ; glisser-déposer jamais obligatoire (boutons « placer dans… »,
  « monter / descendre ») ; focus visible (`:focus-visible`, contraste 3:1) ; `Échap` ferme les révélations ; le
  curseur de température, les poids et la carte de l'énergie répondent aux flèches.
- Lecteurs d'écran : retours de quiz et résultats de calcul en `aria-live="polite"` (une région par composant) ;
  choix en `role="radiogroup"` / `aria-pressed` ; SVG en `role="img"` + `aria-label` + tableau `sr-only` ;
  illustrations laine décoratives `alt=""` sauf quand elles portent du sens (héros : `alt` court descriptif) ;
  progression annoncée (« Leçon 3 sur 8 »).
- Couleur jamais seule porteuse de sens (icône + texte « Correct » / « À revoir ») ; contraste AA en clair et sombre,
  y compris texte posé sur les cartes laine.
- Mouvement réduit : animations coupées, état final affiché. Zoom 200 % : `rem`, aucune hauteur fixe.
- Cibles tactiles ≥ 44 × 44 px à 360 px. Aucun minuteur bloquant.
- Certificat : version imprimable à contraste élevé ; la page de vérification se lit sans image.

---

## 10. Tests et vérification

Lancer `.venv/bin/python -I scripts/check_chat_ux.py --academy --shots /tmp/bird-academy` avec Node,
Playwright et Chromium. La commande utilise un serveur local sans accès aux comptes de production.
Chaque examen utilise une nouvelle clé éphémère et chaque parcours d’entreprise une base de test isolée.

Chaque leçon propose une expérience réversible au début et conserve son atelier dans le corps du cours.
Pour une nouvelle leçon, ajouter son identifiant dans une seule des collections `workshops` de
`js/explore.js`, `experiments` ou `simulations` de `js/experiments.js`. Vérifier que les deux versions
expliquent le résultat et que les manipulations ne changent ni la note ni les certificats.

| Niveau | Contenu |
| --- | --- |
| `tests/e2e/academy_explore.spec.js` | Ouverture de toutes les leçons FR/EN, essai des deux options ou du curseur, affichage de l’atelier, retour dans la leçon et absence de débordement |
| `tests/e2e/academy_interactions.spec.js` | Indices, frise, classement, portrait, dilemmes, corrections et réinitialisation au clavier et au toucher |
| `tests/e2e/academy_simulations.spec.js` | Consommation électrique, émissions, refroidissement, fenêtre de contexte, calibration et classification |
| `tests/test_academy_routes.py` | 200 sur `/academie`, `/en/academy`, une leçon FR/EN, certificats et anciennes adresses partagées ; 404 sur identifiant inconnu ; CSP identique à `/` ; `lang` ; coquille sans `http(s)://` dans `src`/`href` de ressources ; HEAD |
| `tests/test_academy_cert.py` | Quiz sur 10, seuil de 7, vérification des reçus, émission individuelle et finale, refus des signatures invalides ou expirées, compatibilité des anciens certificats, révocation et configuration de signature |
| `tests/js/academy-data.test.mjs` | Schéma § 7, parité FR/EN, nombres de mots, sources, `tryIt`, registre, illustrations présentes, mots interdits, message de marque, « conçu en France », aucune réponse de banque dans `static/` |
| `tests/js/academy-widgets.test.mjs` | `tokenize` déterministe (FR/EN, ponctuation, emoji, vide, borne 10 000), `softmax` (somme 1, T→0 argmax), `fit`, `forward`, `yearly` = calcul manuel avec `footprint-data.js`, `waterFor`, `brier`, `check(order)`, `advise`, `train/predict` |
| `tests/e2e/academy_exam.spec.js` | Démonstration locale avec clé éphémère de test configurée, huit quiz, reprise, certificats et vérification en FR ou EN |
| `tests/js/academy-progress.test.mjs` | Valeurs corrompues, migration, bornes, export / effacement |
| `app.js` | `academyFromLink` n'accepte qu'une clé du catalogue, ne lit aucun texte libre, n'envoie rien |
| `scripts/academy_build.py` | Échoue sur toute incohérence ; vérifie l'alpha des WebP (`wool/`) |
| Captures | `scripts/academy_shots.js` : accueil, parcours 3, leçons 2.1, 2.2, 3.3, 3.8, 6.2, certificats (écran + aperçu d'impression), page de vérification ; 360 × 780 et 1280 × 800 ; clair et sombre ; **regardées** avant livraison |
| Audit | Lighthouse accessibilité ≥ 95 ; parcours clavier complet d'une leçon par parcours |
| Contenu | Relecture UNESCO sur le texte officiel (`checked`) ; dates de l'AI Act revérifiées à la publication |
| Non-régression | `pytest -q`, `node --test tests/js/*.mjs`, `ruff check birds tests scripts`, `scripts/trigger_bench.py` inchangé |

---

## 11. Sources

Le registre à jour se trouve dans `birds/web/static/academy/sources.json`. Les principales références sont listées
ici. Les liens externes s’ouvrent à la demande du lecteur.

| Id | Source | Utilisée pour | URL | Licence / réutilisation | État |
| --- | --- | --- | --- | --- | --- |
| `unesco-2021` | UNESCO, _Recommandation sur l'éthique de l'IA_ (2021, publ. 2022) | Valeurs, principes, domaines (parcours 6, 8, encarts) | https://www.unesco.org/fr/legal-affairs/recommendation-ethics-artificial-intelligence | **CC BY-NC-SA 3.0 IGO** : paraphrase, citations courtes attribuées, lien ; pas de reproduction | Texte officiel relu en décembre 2026 |
| `unesco-page` | UNESCO, page « Éthique de l'IA — Recommandation » | Pour aller plus loin, RAM, EIA | https://www.unesco.org/fr/artificial-intelligence/recommendation-ethics | Lien | Vérifiée en décembre 2026 |
| `unesco-competences` | UNESCO, référentiels de compétences en IA pour élèves / enseignants (2024) | Leçon 8.1, littératie | https://www.unesco.org/fr/digital-education/ai-future-learning/competency-frameworks | Lien | Vérifiée en décembre 2026 |
| `oecd-ai-unesco` | OECD.AI, fiche de la Recommandation | Recoupement de la structure | https://oecd.ai/en/dashboards/policy-initiatives/recommendation-on-the-ethics-of-artificial-intelligence | Citation | Trouvée par recherche |
| `iea-2025` | AIE, _Energy and AI_ (2025) | 415 TWh (2024, ≈ 1,5 %), 945 TWh (2030) | https://www.iea.org/reports/energy-and-ai/executive-summary | Citation | Vérifiée (Bird) |
| `google-2025` | Google, _Measuring the environmental impact of AI inference_ (2025) | 0,24 Wh, 0,26 mL par requête médiane | https://cloud.google.com/blog/products/infrastructure/measuring-the-environmental-impact-of-ai-inference | Citation | Vérifiée (`footprint-data.js`) |
| `altman-2025` | S. Altman, _The Gentle Singularity_ (2025) | 0,34 Wh **déclaré** | https://blog.samaltman.com/the-gentle-singularity | Citation | Vérifiée (`footprint-data.js`) |
| `kaplan-2020` | Kaplan et al., _Scaling Laws_ (2020) | ≈ 2 opérations / paramètre / jeton | https://arxiv.org/abs/2001.08361 | Citation | Vérifiée (`footprint-data.js`) |
| `rte-2025` | RTE, _Bilan électrique 2025_ | 29 g CO₂e/kWh (France) | https://analysesetdonnees.rte-france.com/en/annual-review-2025/keyfindings | Citation | Vérifiée (`footprint-data.js`) |
| `ember-eu-2025` | Ember, _European Electricity Review 2025_ | 213 g CO₂/kWh (UE) | https://ember-energy.org/latest-insights/european-electricity-review-2025/five-years-of-progress/ | CC BY | Vérifiée |
| `ember-world-2025` | Ember, _Global Electricity Review 2025_ | 473 g CO₂/kWh (monde) | https://ember-energy.org/latest-insights/global-electricity-review-2025/global-electricity-trends/ | CC BY | Vérifiée |
| `ademe-impactco2` | ADEME, Impact CO2 (2026) | Équivalences | https://impactco2.fr | Réutilisation avec mention ADEME | Vérifiée |
| `epa-2026` | US EPA, _GHG Equivalencies Calculator_ | 19 Wh par charge de smartphone | https://www.epa.gov/energy/greenhouse-gas-equivalencies-calculator-calculations-and-references | Domaine public | Vérifiée |
| `lbnl-2024` | LBNL, _United States Data Center Energy Usage Report_ (2024) | Ordre de grandeur des centres de données américains (leçon 3.4) | https://eta.lbl.gov/publications/2024-lbnl-data-center-energy-usage-report | Citation | À vérifier |
| `ai-act` | Règlement (UE) 2024/1689, EUR-Lex | Niveaux de risque, calendrier | https://eur-lex.europa.eu/eli/reg/2024/1689/oj | Réutilisation avec mention | Vérifié en décembre 2026 |
| `ai-omnibus` | Règlement (UE) 2026/1744, EUR-Lex | Calendrier modifié (6.4) | https://eur-lex.europa.eu/eli/reg/2026/1744/oj | Lien et paraphrase | Vérifié en décembre 2026 |
| `rgpd` | Règlement (UE) 2016/679, EUR-Lex | Droits (6.5) | https://eur-lex.europa.eu/eli/reg/2016/679/oj | Lien et paraphrase | Vérifié en décembre 2026 |
| `cnil` | CNIL, « Intelligence artificielle », « Vos droits » | Démarches | https://www.cnil.fr/fr/intelligence-artificielle | Licence Ouverte 2.0 (à confirmer) | À vérifier |
| `bird-wool` | Bird, illustrations en laine feutrée (Higgsfield) | Toutes les illustrations | — | Générations du propriétaire | Vérifiée |

Les probabilités du « mot suivant », les données du jeu de biais, les fiches et fils d'actualité d'exemple sont
**illustratifs et étiquetés comme tels** à l'écran.

---

## 12. Livraison par étapes

1. Coque, routes, accueil, parcours 2 et 3 complets (contenu, composants `tokenizer`, `next-word`, `context-bucket`,
   `size-slider`, `energy-calc`, `water-explorer`, `energy-map`, `giant-vs-bird`), illustrations existantes
   détourées et copiées, guide oiseau, progression, captures ; câblage menu + `academyFromLink`.
2. Parcours 1, 4, 5 et composants génériques ; génération des 13 illustrations nouvelles.
3. Parcours 6, 7, 8 (après relecture UNESCO / AI Act) ; quiz de parcours notés sur le serveur, certificats et page
   de vérification ; liens du site corporate.
4. Synchronisation de la progression sur le compte du chat (§ 6.4). Les mesures agrégées de complétion restent
   soumises à accord.

---

## 13. État de la réalisation (12 décembre 2026)

**Livré.**

- Pages `/academie` et `/en/academy` (accueil, parcours, leçon, certificats, vérification
  `/academie/certificat/<jeton>`, glossaire), `HEAD`, 404 propres, `noindex` sur les pages de jeton, `hreflang`. CSP
  du chat, **aucune exception** : aucun style en ligne, aucun tiers, aucun script hors `'self'`.
- API `GET|POST /api/academy/quiz/{parcours}`, `POST /api/academy/certificate`,
  `GET /api/academy/certificate/{jeton}` : même origine exigée, 30 requêtes/min/IP, corps ≤ 16 Kio, `no-store`.
  Questions servies **sans réponses** avec un ticket signé (2 h, à usage unique) ; notation serveur ; reçus HMAC
  (366 jours) ; certificat = jeton signé sans état, ID court `BA-XXXX-XXXX-XXXX-XXXX`, révocation par
  `BIRD_ACADEMY_REVOKED` ; **503** si la clé de signature est éphémère (pas de certificat invérifiable).
- Coquille, progression locale (export, effacement), moteur de quiz avec explications, certificats individuels et final (QR de vérification, impression A4 paysage, PDF par le navigateur, PNG, copie du lien), page publique de
  vérification (valide / altéré / révoqué).
- **41 composants** interactifs (registre `widgets/index.js`), tous montés et capturés en clair/sombre, 360 px et
  bureau (`scripts/academy_gallery.js`).
- Illustrations en laine placées (accueil, cartes, héros, guide, certificats) ; crédits et licence UNESCO
  (CC BY-NC-SA 3.0 IGO) au pied de chaque page.
- Liens : menu latéral du chat (« Bird Academy », FR/EN), « Ouvrir dans Bird » (`/?academie=<parcours>.<leçon>`,
  remplit la zone de saisie seulement si elle est vide, **n'envoie rien**), pied de page des 22 pages du site.
- **Huit parcours complets.** Les 55 leçons comprennent 200 questions de vérification locale. Les huit banques
  contiennent 136 questions distinctes. Toutes les leçons ont une
  consigne facultative à copier.
- **Navigation.** L’accueil propose seize raccourcis répartis selon quatre besoins. Les parcours indiquent les vérifications effectuées. Dans une leçon, les repères numérotés
  permettent de changer de leçon et le plan interactif suit la lecture sur ordinateur. Le plan se déplie sur
  mobile. Les raccourcis mènent à l’exercice, aux points clés et au quiz. Le glossaire propose de retrouver la
  définition de chaque terme avant de la révéler.

**Format du contenu.** § 7, avec les blocs `p | list | figure | tip | unesco | quote | widget | art`. Chaque parcours
est validé par `birds/web/academy_content.py` (`Content().problems()`), puis `scripts/academy_build.py` régénère
`catalog.json`, `prompts.json`, `glossary-fr.json` et `glossary-en.json` (`--check` échoue si un fichier est périmé). Le validateur refuse aussi toute adresse web
dans les textes (on cite un identifiant de `sources.json`).

**Écarts assumés par rapport à la conception.** Fichiers sous `static/academy/` (et non à la racine de `static/`) ;
composants regroupés en 8 modules au lieu d'un fichier par composant ; QR de vérification ajouté au certificat ;
illustrations dans `static/academy/img/`.

**Contrôles à poursuivre.** Les 13 leçons des parcours 6 et 8 portent la date de relecture `2026-12`. Les
42 leçons des autres parcours gardent `checked: null`. Poursuivre la relecture de leurs références, le relais
de notation pour Bird local, l’audit Lighthouse et le parcours clavier de chaque cours.

**Vérifications locales.** La suite Python de l’Académie couvre les huit banques livrées, dont le cas où une banque
manque sur le disque. Les contrôles Chromium ont parcouru 66 vues en français sur mobile et 66 vues en anglais sur
ordinateur, puis exercé les 14 activités des deux derniers parcours dans les deux langues. Pour revérifier les
données et les tests depuis la racine du dépôt, exécuter les commandes suivantes.

```sh
python scripts/academy_build.py --check
python -m pytest -q tests/test_academy*.py
node --test tests/js/academy*.mjs
```

---

## English summary

**Bird Academy** teaches AI concepts, verification and energy literacy through practical examples.
Learners can practise with any tool or work on paper. It lives at `/academie` and
`/en/academy`, served by the chat's FastAPI server under the **same strict CSP** and design tokens, linked from the
chat's side menu and the corporate site. **8 courses, 55 lessons** (Discover AI; How a language model writes; Why AI
uses energy; Using AI well; Limits and errors; Ethics and rights; AI at work; AI and society, tomorrow). Each lesson:
goal, 4-8 sections of real explanation (700-1,200 words in FR and in EN), a purpose-built interactive (plain JS/SVG,
no library, no network: tokenizer, next-word dice with temperature, context bucket, neural-network toy, energy
calculator and water explorer importing Bird's sourced `footprint-data.js`, giant-vs-bird balance, energy map, prompt
builder, spot-the-hallucination, bias sorting, deepfake clues, UNESCO dilemma cards, AI Act risk sorter, workflow and
project-framing canvases), key takeaways, glossary, a 3-5 question check, a reusable sample prompt and sources. Opening the prompt in Bird is optional. Content is data: one JSON file per course, FR and EN
side by side. Each course ends with a server-graded 10-question quiz. Seven correct answers earn a signed receipt
for a course certificate. Passing all eight quizzes unlocks the final certificate, which shows the combined score
out of 80. Learners can request it directly without first issuing individual certificates. The **certificate**
("Bird Academy Certificate — Understanding and using artificial intelligence": name, date, courses, score, short ID,
wool bird, signature line; A4 landscape print CSS, PNG download) is a **stateless signed token** (key derived from
`BIRD_SIGNING_SECRET`, no personal data stored, no new table) verified by the public page
`/academie/certificat/<token>`. The visual identity is the owner's **needle-felted wool** characters (Higgsfield):
the small blue-and-cream bird guides the learner (neutral, thinking, happy, surprised, graduating), giant grey wool
robots embody "giant models" against the light bird; 64 existing images are mapped (7 need background removal) and 13
new ones are specified (budget 16). UNESCO's Recommendation (2021, **CC BY-NC-SA 3.0 IGO**) is paraphrased, briefly
quoted and linked, never reproduced. Accessibility: full keyboard use, ARIA live feedback, SVG charts with data
tables, reduced motion, AA contrast in light and dark, 44 px targets at 360 px, no blocking timer. Tests cover routes,
CSP, server grading, signature forgery and replay, data schema and FR/EN parity, word counts, sourced figures,
forbidden words, pure widget logic and progress; screenshots at 360 px and desktop in light and dark are reviewed
before delivery.

**Status on 13 December 2026.** All eight bilingual courses and their banks are available. The 55 lessons contain
200 local check questions. The server draws course quizzes from 136 questions. Learners can resume a quiz in the
same tab while the signed ticket remains valid. After a lost response, an exact retry can retrieve the
original receipt or certificate while its process-local cache entry remains available.
Issuing a certificate requires a configured signing key.
Signed quiz receipts, including earlier guest passes, remain eligible for 366 days. Previously issued certificates
keep their original score out of 30 and remain verifiable through the original links.
