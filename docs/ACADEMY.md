# Bird Academy — conception

_« Comprendre l'IA, l'utiliser bien, savoir ce qu'elle consomme. »_ État au 11 décembre 2026 : **conception, aucun code
produit**. Ce document fixe le programme, l'architecture, le format des données, les composants interactifs,
l'accessibilité, les tests et les sources. Résumé anglais en fin de document.

---

## 1. Décisions (résumé)

| Sujet | Décision | Pourquoi |
| --- | --- | --- |
| Où vit l'Académie | Route applicative **`/academie`** (FR) et **`/en/academy`** (EN), servie par le même serveur FastAPI, **même CSP**, mêmes jetons de design, polices locales | Pas de nouvel hôte, pas de tiers ; « Essayer dans Bird » ouvre le chat sur la même origine |
| Liens d'entrée | Menu latéral du chat (entrée « Académie », sous « Empreinte ») ; menu et pied de page du site corporate ; liens croisés depuis `energie.html` / `empreinte.html` | Les deux publics (utilisateurs du chat, visiteurs du site) y arrivent en un clic |
| Contenu | **Données, pas du code** : `academy-data.js` (FR + EN côte à côte), une table de sources unique, des composants interactifs nommés par clé | Un nouveau cours = une entrée de données + des tests ; parité FR/EN vérifiée par test |
| Interactivité | JS natif (modules ES), SVG et CSS faits maison, **aucune bibliothèque, aucun appel réseau** pendant une leçon | CSP stricte (`script-src 'self'`, `connect-src 'self'`), hors ligne possible, Bird local et mode sécurisé compris |
| Chiffres | Chaque chiffre affiché porte un identifiant de source, rendu sous le chiffre (éditeur, année, licence, lien) | Règle « rien n'est inventé » ; un test refuse un chiffre sans source |
| Énergie | Le calculateur **importe `footprint-data.js`** (constantes déjà sourcées du panneau Empreinte), il ne recopie rien | Une seule vérité des chiffres d'énergie dans tout Bird |
| UNESCO | Idées **paraphrasées dans nos mots**, citations très courtes entre guillemets avec renvoi, lien vers le texte officiel | La publication est sous **CC BY-NC-SA 3.0 IGO** (clause non commerciale) : on ne reproduit ni n'adapte le texte |
| « Essayer dans Bird » | Lien `/?academie=<id-leçon>` : le chat remplit la zone de saisie avec la consigne prévue par la leçon, **sans l'envoyer** ; seule une clé du catalogue est lue, jamais du texte venu de l'adresse | Même garde que `/?qa=<clé>` (`quickFromLink`, `app.js`) : aucune injection par URL |
| Progression | `localStorage` (`bird.academy.v1`), sur l'appareil, jamais envoyée ; export / effacement en un clic | Confidentialité par défaut ; fonctionne sans compte |
| Certificat | Badge par parcours + attestation finale générée en SVG local (téléchargeable, imprimable), nom saisi localement | Gratifiant, aucune donnée ne sort |

---

## 2. Grandes idées tirées de l'UNESCO

**Source principale.** UNESCO, _Recommandation sur l'éthique de l'intelligence artificielle_, adoptée par la Conférence
générale le 23 novembre 2021 par les 193 États membres (document unesdoc `pf0000380455_fre`, réf. SHS/BIO/PI/2021/1).

> Note de session : `unesdoc.unesco.org` et `www.unesco.org` n'étaient pas joignables depuis l'environnement de
> conception (réseau restreint). La structure ci-dessous vient de la connaissance du texte et de recherches web
> secondaires (OECD.AI Policy Navigator, résumé UNESCO publié par la Commission néerlandaise pour l'UNESCO). **Avant
> publication, l'équipe contenu relit chaque paraphrase sur le texte officiel** (case « relu sur l'original » par leçon,
> voir § 9). La licence (CC BY-NC-SA 3.0 IGO) a été confirmée par la recherche ; à revérifier sur la page de notice.

### 2.1 Quatre valeurs (paraphrase)

1. **Droits humains et dignité** : respect, protection et promotion des droits et libertés tout au long du cycle de vie d'un système d'IA.
2. **Des sociétés pacifiques, justes et interconnectées.**
3. **Diversité et inclusion** : personne n'est laissé de côté.
4. **Un environnement et des écosystèmes florissants** : l'IA doit contribuer à la protection de l'environnement, pas l'abîmer.

### 2.2 Dix principes (paraphrase)

| # | Principe | En une phrase pour l'Académie |
| --- | --- | --- |
| 1 | Proportionnalité et innocuité | Utiliser l'IA seulement quand c'est utile et à la mesure du but ; éviter le tort. |
| 2 | Sûreté et sécurité | Prévenir les dommages accidentels et les attaques. |
| 3 | Vie privée et protection des données | Les données personnelles sont protégées à chaque étape. |
| 4 | Gouvernance multipartite et adaptative | États, entreprises, chercheurs, société civile décident ensemble, et le cadre évolue. |
| 5 | Responsabilité et redevabilité | Une personne ou une organisation répond toujours des effets d'un système. |
| 6 | Transparence et explicabilité | On sait qu'on parle à une IA et on peut comprendre ses décisions, selon le contexte. |
| 7 | Contrôle et décision humains | La décision finale, surtout grave, reste humaine. |
| 8 | Durabilité | Évaluer l'impact, y compris environnemental, au regard d'objectifs durables. |
| 9 | Sensibilisation et éducation (« littératie ») | Tout le monde doit pouvoir comprendre l'IA : c'est la raison d'être de l'Académie. |
| 10 | Équité et non-discrimination | Réduire les biais, partager les bénéfices. |

### 2.3 Onze domaines d'action (ceux que l'Académie exploite en gras)

Évaluation de l'impact éthique ; gouvernance et intendance éthiques ; politique des données ; développement et
coopération internationale ; **environnement et écosystèmes** ; **égalité des genres** ; **culture** ; **éducation et
recherche** ; communication et information ; **économie et travail** ; santé et bien-être social.

Outils associés cités pour aller plus loin : la méthodologie d'évaluation de l'état de préparation (RAM) et l'évaluation
de l'impact éthique (EIA), présentées comme liens, sans contenu repris.

### 2.4 Ce que l'Académie en fait

- La valeur « environnement » et le principe « durabilité » rejoignent directement notre message : **« Rapprocher les
  besoins de l'énergie disponible »**. Le parcours 3 en est le cœur.
- Le principe « sensibilisation et éducation » est le mandat de l'Académie : chaque leçon explique, fait manipuler,
  puis renvoie vers Bird pour essayer.
- Le principe « contrôle humain » structure le parcours 7 (un workflow sans validation humaine est signalé).
- Le principe « proportionnalité » structure la leçon sobriété (la juste taille, l'outil plutôt que le texte).

---

## 3. Architecture

### 3.1 Où et comment c'est servi

- `birds/web/academy.py` : `register(app, s)` ajoute `GET|HEAD /academie`, `/academie/{parcours}/{leçon}` et les
  équivalents `/en/academy/...`. Toutes rendent la même coquille HTML (`static/academy.html`), la langue décidée par le
  préfixe d'URL (jamais par l'en-tête seul : une URL partagée reste dans sa langue), `Cache-Control: no-cache`.
  Les en-têtes de sécurité viennent du middleware existant (`SECURITY_HEADERS`, CSP de `csp_for`) : **aucune exception
  de CSP** n'est demandée. La route est une seule ligne dans `server.py` (`academy.register(app, s)`), à côté de
  `session_web.register`.
- La navigation interne est côté client (`history.pushState`), chaque leçon a son adresse : partageable, Retour du
  navigateur fiable, rafraîchissement sans perte.
- Les fichiers statiques passent par `/static/...` (déjà servi). Pas de bundle séparé : `academy.html` charge
  `academy.css` et le module `academy.js`, qui importe paresseusement le composant de chaque leçon.
- **Mode sécurisé et Bird local** : l'Académie n'a besoin d'aucun serveur de modèle ; elle marche partout où la page
  `/` marche. « Essayer dans Bird » pointe vers `/` de la même origine.
- **Site corporate** : un lien « Académie » dans le menu et le pied de page de `site/*.html` (et `site/en/*.html`),
  vers `/academie` (resp. `/en/academy`) — sur le domaine du chat, l'URL `/a-propos/` réécrit déjà les liens racine ;
  sur un déploiement du site seul (Vercel), le lien pointe vers l'adresse publique du chat (`site/config.js`).
  `energie.html` et `empreinte.html` gagnent un encart « Comprendre en 10 minutes → parcours 3 ».

### 3.2 « Essayer dans Bird »

1. Chaque leçon peut déclarer `tryIt: { fr, en }` (une consigne de 400 caractères au plus) dans les données.
2. Le bouton est un lien `href="/?academie=<parcours>.<leçon>"` (sur `/en/academy`, `&lang=en` n'est pas nécessaire :
   le chat garde la langue de l'utilisateur et choisit la variante correspondante).
3. Dans `app.js`, une fonction `academyFromLink()` (sur le modèle de `quickFromLink`, ~20 lignes) lit **la clé**,
   la valide par regex `^[a-z0-9-]{2,24}\.[a-z0-9-]{2,24}$`, importe paresseusement `academy-data.js`, retrouve la
   consigne, la place dans la zone de saisie, sélectionne la partie à personnaliser, nettoie l'adresse. **Rien n'est
   envoyé** ; aucun texte de l'URL n'arrive au modèle.
4. Côté modèle, rien de spécial : c'est une consigne utilisateur ordinaire. Le modèle décide des outils comme d'habitude.

### 3.3 Plan des fichiers

Fichiers nouveaux (propriété de l'Académie) :

| Fichier | Rôle |
| --- | --- |
| `birds/web/academy.py` | Routes `/academie`, `/en/academy` (+ sous-chemins), validation des identifiants, coquille HTML |
| `birds/web/static/academy.html` | Coquille : `<header>` (logo, langue, thème), `<main id="ac">`, `<noscript>` lisible, `lang` posé côté serveur |
| `birds/web/static/academy.css` | Mise en page, typographie, composants ; jetons de couleur repris de `app.css` (parité vérifiée par test) |
| `birds/web/static/academy.js` | Routeur client, rendu accueil / parcours / leçon, progression, accessibilité, lien « Essayer dans Bird » |
| `birds/web/static/academy-data.js` | **Contenu FR + EN** (parcours, leçons, quiz, textes des composants) et table `SOURCES` |
| `birds/web/static/academy-i18n.js` | Chaînes d'interface de l'Académie (boutons, aria, états) FR/EN |
| `birds/web/static/academy-progress.js` | Module pur : lecture/écriture/validation de `bird.academy.v1`, export, effacement |
| `birds/web/static/academy-art.js` | Illustrations SVG faites maison (une par parcours + motifs), fonctions pures qui rendent des nœuds |
| `birds/web/static/academy-widgets/*.js` | Un module par composant interactif (liste § 5), chacun avec sa partie **pure** exportée (calcul) testable sans DOM |
| `tests/test_academy_routes.py` | Routes, langues, CSP, en-têtes, 404 sur identifiant inconnu, aucune ressource externe dans la coquille |
| `tests/js/academy-data.test.mjs` | Schéma du contenu, parité FR/EN, sources, prompts, mots interdits |
| `tests/js/academy-widgets.test.mjs` | Fonctions pures des composants (découpe, softmax/température, seau de contexte, calculateur, notation) |
| `tests/js/academy-progress.test.mjs` | Progression : migration, valeurs corrompues, export/effacement, badge |
| `scripts/academy_shots.js` | Captures Playwright 360 px / 1280 px × clair / sombre de l'accueil, d'un parcours et de 4 leçons-types |
| `docs/screenshots/academy/` | Captures regardées avant livraison |

Câblage minimal dans des fichiers existants (rien dans `studio*`, `connectors*`, `birds/harness`, `birds/canvas`) :

| Fichier | Changement |
| --- | --- |
| `birds/web/server.py` | 2 lignes : import + `academy.register(app, s)` |
| `birds/web/static/index.html` | 1 `<li>` « Académie » dans `#side-menu` (lien `<a role="menuitem" href="/academie">`, icône SVG maison) |
| `birds/web/static/i18n.js` | Clé `nav.academy` FR/EN |
| `birds/web/static/app.js` | `academyFromLink()` appelée à côté de `quickFromLink()` |
| `site/*.html`, `site/en/*.html` | Lien de menu et de pied de page ; encart dans `energie` / `empreinte` |
| `docs/ROADMAP.md` | Ligne « Bird Academy » |

---

## 4. Programme

Sept parcours, du débutant à l'utilisateur éclairé, 33 leçons de 4 à 7 minutes, plus une évaluation finale. Chaque
leçon suit le même rythme : **une idée en une phrase → une illustration → un composant à manipuler → 2-3 questions →
« Essayer dans Bird »**. Durée totale ≈ 3 h.

Légende : « Composant » désigne l'élément interactif, « Essayer » la consigne pré-remplie ; les sources renvoient aux
identifiants du § 10. Chaque leçon a aussi 2-3 questions de quiz (non détaillées ici, écrites dans les données).

### Parcours 1 — Qu'est-ce que l'IA ? (débutant, 4 leçons)

| Leçon | Objectif | Idées clés | Composant |
| --- | --- | --- | --- |
| 1.1 Une idée, pas une magie | Définir l'IA simplement | Programmes qui accomplissent des tâches qu'on associe à l'intelligence ; règles écrites à la main **ou** apprises sur des exemples | **Règle ou apprentissage ?** Tri de 8 cartes (filtre anti-spam, GPS, traducteur, thermostat, reconnaissance de visage…) dans deux colonnes, correction expliquée carte par carte |
| 1.2 Apprendre à partir d'exemples | Comprendre l'entraînement | Données → modèle → prédiction ; plus d'exemples variés = meilleure généralisation | **Mini-classifieur** : l'utilisateur pose des points de deux couleurs sur un plan SVG ; une frontière (centroïdes les plus proches, calculée en direct) se déplace ; un point « mystère » est classé. Clavier : flèches pour déplacer le curseur, Entrée pour poser |
| 1.3 Prédire, classer, générer | Distinguer les familles d'IA | Prédictive, classificatoire, générative ; l'IA générative produit du texte, des images, du code | **Associer** 6 usages à 3 familles (menus déroulants accessibles plutôt que glisser-déposer obligatoire) |
| 1.4 Ce que l'IA n'est pas | Démystifier | Pas de conscience ni d'intention ; pas une base de faits ; un outil qui se trompe parfois | **Vrai ou faux** en 6 cartes retournables, explication à chaque réponse |

Essayer (1.4) : « Explique-moi en 5 phrases ce qu'est l'intelligence artificielle, avec un exemple de ma vie quotidienne : [mon métier]. »

### Parcours 2 — Comment un modèle de langage écrit (5 leçons)

| Leçon | Objectif | Idées clés | Composant |
| --- | --- | --- | --- |
| 2.1 Les jetons | Comprendre l'unité de calcul | Le texte est découpé en morceaux (jetons) ; un mot rare = plusieurs jetons ; on paie et on consomme au jeton | **Découpeur de phrases** : l'utilisateur tape, les jetons apparaissent en pastilles colorées alternées, avec le compte. Étiquette permanente : « Approximation pédagogique : le découpage réel de Bird est différent. » Algorithme local : mots et ponctuation, puis découpe des mots longs par une petite liste de préfixes/suffixes FR/EN fréquents (≤ 300 entrées, dans le fichier) |
| 2.2 Le mot suivant | Comprendre la génération probabiliste | Le modèle estime la probabilité de chaque jeton suivant, en tire un, recommence | **Les dés du mot suivant** : une phrase amorce (« Le chat dort sur le… »), 6 candidats en barres (probabilités **illustratives, étiquetées comme telles**), un curseur **température** qui reforme les barres en direct (softmax recalculé), bouton « Tirer » qui échantillonne et prolonge la phrase. Montre pourquoi deux réponses diffèrent |
| 2.3 La fenêtre de contexte | Comprendre la mémoire de travail | Le modèle ne voit qu'un nombre limité de jetons ; au-delà, le début sort | **Le seau de contexte** : un seau SVG de capacité fixe ; chaque message ajouté (boutons) remplit le seau ; quand il déborde, les plus anciens tombent (animation coupée si mouvement réduit). Question finale : « Le modèle se souvient-il du prénom donné au message 1 ? » |
| 2.4 Entraîner, ajuster, outiller | Les étapes d'un assistant | Pré-entraînement sur beaucoup de textes ; ajustement aux consignes ; outils (calcul exact, recherche, données publiques) qui font ce que le texte ne sait pas faire sûrement | **Qui fait quoi ?** 8 tâches (multiplier 37 × 48, rédiger un mail, météo de demain, résumer un PDF…) à attribuer à « le modèle » ou « un outil » ; la correction montre que Bird appelle un outil et l'affiche dans un module |
| 2.5 La taille d'un modèle | Relier taille et calcul | Paramètres ; calcul par jeton généré ≈ 2 × paramètres actifs ; un modèle plus petit calcule moins à chaque mot | **Curseur de taille** : on fait varier le nombre de paramètres (1 Md à 1 000 Md, échelle logarithmique) ; deux disques SVG d'aire proportionnelle et le rapport de calcul par mot. Source FLOPS (Kaplan et al.) affichée. Aucun nom de modèle de base |

Essayer (2.3) : « Résume notre conversation en 3 points, puis dis-moi ce dont tu ne te souviens plus. »

### Parcours 3 — Pourquoi l'IA consomme (5 leçons)

Le parcours phare, lié au message de marque.

| Leçon | Objectif | Idées clés | Composant |
| --- | --- | --- | --- |
| 3.1 Où va l'électricité | Situer la consommation | Centres de données : calcul sur des puces spécialisées (souvent des cartes graphiques, GPU), refroidissement, réseau ; ≈ 415 TWh en 2024 (≈ 1,5 % de l'électricité mondiale), ≈ 945 TWh projetés en 2030 dans le scénario de référence, l'IA premier moteur de la hausse | **Barres 2024 → 2030** animées (SVG, valeurs AIE), source sous le graphique. Rien sur le matériel de Bird |
| 3.2 Entraîner une fois, utiliser chaque jour | Distinguer entraînement et usage | L'entraînement est ponctuel ; l'usage se répète des milliards de fois : la sobriété se joue aussi à chaque réponse | **Le multiplicateur** : Wh par réponse (références publiées : 0,24 Wh mesuré avec méthode, 0,34 Wh déclaré) × réponses par jour × personnes × jours ; le total grimpe en kWh puis MWh, à l'écran. Les deux références sont étiquetées « publiée avec méthode » / « déclarée » comme dans le panneau Empreinte |
| 3.3 Le calculateur d'énergie | Mettre ses usages en perspective | Wh → g CO₂e selon le mix électrique ; même réponse, empreinte très différente selon le réseau | **Calculateur** : réponses par jour, Wh par réponse (préréglages sourcés ou saisie), réseau France / UE / monde (`GRIDS` de `footprint-data.js`) ; résultat annuel en Wh, g CO₂e, mL d'eau, et équivalences : charges de smartphone (EPA), heures de streaming, recherches web, km en voiture (ADEME Impact CO2). Chaque équivalence affiche sa source. **Importe `footprint-data.js`**, aucun chiffre recopié |
| 3.4 La juste taille, l'outil plutôt que le texte | La sobriété en pratique | Proportionnalité : un petit modèle pour les tâches courantes ; un outil qui calcule plutôt qu'un long raisonnement ; la veille quand personne n'utilise | **Choisis la bonne réponse** : 6 demandes, 3 options (petit modèle, grand modèle, outil) ; jauge d'énergie relative (qualitative, sans chiffre inventé) ; correction qui cite le principe UNESCO de proportionnalité |
| 3.5 Rapprocher les besoins de l'énergie disponible | Le message de Bird | Un modèle léger se déplace : il s'installe là où l'énergie est disponible et propre (solaire, éolien, hydraulique, sur site, cloud choisi) ; conçu en France | **La carte de l'énergie** : illustration SVG (soleil, vent, eau, réseau) ; l'utilisateur déplace le point Bird vers une source ; la même réponse change d'empreinte selon le réseau (FR / UE / monde, sources RTE et Ember). Liens : page Énergie du site, panneau Empreinte du chat (`/#empreinte`) |

Essayer (3.3) : « Combien d'énergie représentent [20] questions par jour à un assistant pendant un an ? Compare avec des usages du quotidien. »

Règle de ton : promotionnel et confiant ; on montre ce que Bird fait (compteur sous chaque réponse, veille, taille, outils), jamais de nombre de cartes, jamais d'énergie d'entraînement de Bird, jamais où le modèle tourne. L'explication « Bird tourne sur une carte graphique » reste réservée au panneau Empreinte, vers lequel la leçon renvoie.

### Parcours 4 — Bien utiliser l'IA (5 leçons)

| Leçon | Objectif | Idées clés | Composant |
| --- | --- | --- | --- |
| 4.1 Une bonne consigne | Écrire une demande efficace | Contexte, tâche, format, exemple, ton ; une consigne précise = moins d'allers-retours = moins d'énergie | **L'atelier de consigne (avant / après)** : une consigne vague ; 5 interrupteurs (contexte, tâche, format, exemple, contrainte) ajoutent chacun un morceau surligné ; une jauge de précision se remplit ; « Essayer dans Bird » avec la version améliorée |
| 4.2 Vérifier | Réflexes de vérification | Relire, recouper, demander les sources, tester sur un cas connu | **Trois réflexes** : une réponse contient 5 affirmations ; l'utilisateur marque celles à vérifier ; révélation avec la bonne méthode pour chacune |
| 4.3 Les sources | Lire une source | Une affirmation sourcée vaut mieux ; Bird cite et montre ses étapes ; une source se juge (auteur, date, nature) | **Associer** 4 affirmations à 4 fiches-sources fictives clairement marquées « exemple » ; repérer la source datée ou non pertinente |
| 4.4 Mes données | Protéger sa vie privée | Ce qu'on ne colle pas (mots de passe, données de santé d'autrui, IBAN…) ; anonymiser ; les trois façons d'utiliser Bird (en ligne, local, **mode sécurisé** hors ligne garanti) | **Peut-on le coller ?** Tri de 10 cartes en « oui », « anonymiser d'abord », « non » ; explication et renvoi au principe « vie privée » |
| 4.5 Itérer | Travailler en plusieurs tours | Chaque tour améliore une version ; garder l'historique ; demander 2-3 suites concrètes | **Les versions** : un document fictif évolue en 3 tours ; l'utilisateur choisit à chaque tour une suite parmi 3 puces ; frise des versions cliquable (écho de la règle « continuité des échanges ») |

Essayer (4.1) : la consigne améliorée construite par l'utilisateur (le composant génère une **clé de variante** parmi un ensemble fini, jamais du texte libre dans l'URL).

### Parcours 5 — Limites et erreurs (4 leçons)

| Leçon | Objectif | Idées clés | Composant |
| --- | --- | --- | --- |
| 5.1 Les hallucinations | Reconnaître une invention | Un modèle produit du texte plausible, pas forcément vrai ; références inventées, dates fausses | **Repère l'hallucination** : un court texte avec 4 passages cliquables, dont une référence inventée et une date fausse ; retour explicatif ; message : demander la source, utiliser la recherche |
| 5.2 Les biais | Comprendre d'où viennent les biais | Les données d'entraînement reflètent le passé ; un modèle peut reproduire un déséquilibre | **Le jeu du tri** : 20 cartes de candidatures **fictives** ; l'utilisateur constitue un jeu d'entraînement déséquilibré ; un « modèle » de comptage reproduit le déséquilibre sur de nouveaux cas ; puis on rééquilibre et l'écart diminue. Calcul exact, visible |
| 5.3 Quand l'IA ne sait pas | Calibrer sa confiance | Assurance ≠ exactitude ; préférer « je ne sais pas » ; outils et sources | **Ton degré de confiance** : 5 questions, l'utilisateur indique sa confiance (curseur) ; score de calibration (Brier simplifié) expliqué |
| 5.4 Les consignes cachées | Comprendre l'injection | Une page ou un document peut contenir des instructions cachées ; Bird traite le contenu extérieur comme une donnée | **Trouve l'instruction cachée** : un extrait de page web rendu en SVG avec un passage en texte pâle ; l'utilisateur le trouve (clavier : tabulation sur les passages) ; explication de la garde de Bird |

### Parcours 6 — Éthique et droits (5 leçons)

| Leçon | Objectif | Idées clés | Composant |
| --- | --- | --- | --- |
| 6.1 Un cadre mondial | Connaître la Recommandation UNESCO | Adoptée en 2021 par 193 États ; premier cadre mondial ; 4 valeurs | **La rose des valeurs** : 4 pétales SVG ; chacun révèle une paraphrase et un exemple concret |
| 6.2 Dix principes, dix questions | Relier principes et situations | Les 10 principes (§ 2.2) | **Cartes dilemmes** : 8 situations (« un outil de recrutement trie les CV seul », « un assistant ne dit pas qu'il est une IA », « un service tourne en continu même la nuit »…) ; l'utilisateur choisit le(s) principe(s) en jeu ; révélation du principe, paraphrase et renvoi à l'article |
| 6.3 Ce que ça change pour vous | Domaines d'action | Éducation, environnement, égalité des genres, culture, travail, santé | **Grille de domaines** : 6 tuiles ; chacune ouvre « ce que dit le cadre » (paraphrase) et « ce que vous pouvez faire » (concret) |
| 6.4 L'AI Act en une page | Comprendre le règlement européen | Approche par les risques : interdit, haut risque, transparence, risque minimal ; calendrier d'application progressif | **La pyramide des risques** : 4 étages SVG ; 8 exemples à classer ; frise du calendrier (dates du règlement (UE) 2024/1689 ; **revérifiées à la publication**, des reports ayant été proposés) |
| 6.5 Vos droits | Agir | RGPD : information, accès, rectification, opposition ; transparence des IA ; à qui s'adresser (CNIL) | **Liste d'action** : 5 situations → le bon droit et la bonne démarche ; lien vers la CNIL |

Essayer (6.2) : « Mon équipe veut utiliser l'IA pour [tâche]. Quels principes éthiques de l'UNESCO faut-il regarder, et quelles précautions prendre ? »

### Parcours 7 — L'IA au travail (5 leçons)

| Leçon | Objectif | Idées clés | Composant |
| --- | --- | --- | --- |
| 7.1 Documents | Produire des documents | Résumer, rédiger, réviser, diapositives ; le document reste visible et versionné | **Quelle sortie pour quel besoin ?** 6 besoins → document, diapos, tableau, mail ; aperçu miniature SVG de chaque sortie |
| 7.2 Données et tableaux | Analyser avec l'IA | Le calcul est fait par un outil, le modèle explique ; vérifier les totaux | **Le tableau piège** : petit tableau de 8 lignes, deux analyses proposées, l'une avec une erreur de total ; l'utilisateur la trouve (calcul exact en JS) |
| 7.3 Code | Coder avec l'IA | Expliquer, écrire, tester ; relire avant d'exécuter | **Trouve le bogue** : 10 lignes de code lisibles, une erreur ; indice progressif |
| 7.4 Agents et workflows | Enchaîner des étapes | Un agent enchaîne outils et étapes ; une validation humaine aux points sensibles | **Construis ton workflow** : 6 étapes (lire les mails, extraire, tableau, brouillon, **valider**, envoyer) à ordonner (boutons monter/descendre, accessibles) ; si « envoyer » précède « valider », retour : principe « contrôle humain » ; Bird rédige, il n'envoie jamais à votre place |
| 7.5 Cadrer un projet IA | Évaluer un cas d'usage | Valeur, données disponibles, risques, énergie, mesure ; commencer petit (preuve de concept) | **La grille de cadrage** : 5 curseurs → radar SVG et recommandation (« lancer une preuve de concept », « clarifier les données », « revoir le risque ») ; bouton « Ouvrir le Studio » (`/#studio`) sans dépendance de code au Studio |

### Évaluation finale et certificat

- 12 questions tirées des leçons (2 par parcours 2 à 7), retour immédiat, 75 % pour réussir, reprise illimitée.
- **Attestation** : SVG généré localement (nom saisi sur l'appareil, date, 7 parcours, sceau Bird « conçu en France »),
  téléchargeable en SVG ou imprimable (`@media print`). Mention : « attestation de suivi, non diplômante ».
- **Badges** : un par parcours terminé (toutes leçons vues + quiz ≥ 2/3), dessinés en SVG maison.

---

## 5. Composants

### 5.1 Coque et navigation

| Composant | Description |
| --- | --- |
| `AcademyHome` | Titre « Bird Academy », sous-titre de marque, grille des 7 parcours (illustration, durée, progression en anneau), bouton « Reprendre » |
| `CoursePage` | Illustration, objectif, liste des leçons avec état (à faire / en cours / faite), badge |
| `LessonPage` | Fil d'Ariane, titre, durée, sections (texte, figure sourcée, composant, quiz, essayer), « Précédent / Suivant » |
| `Figure` | Un chiffre + sa légende + `SourceNote` (éditeur, année, licence, lien `rel="noopener noreferrer"`) |
| `SourceNote` | Rendu d'une entrée `SOURCES` ; en bas de chaque leçon, liste « Sources de cette leçon » |
| `Quiz` | QCM / vrai-faux ; une question à la fois ; retour dans une région `aria-live="polite"` |
| `TryInBird` | Lien vers `/?academie=<id>` avec aperçu de la consigne |
| `Progress` | Anneau SVG + texte (« 3 leçons sur 5 ») |
| `Badge`, `Certificate` | SVG locaux |
| `ThemeToggle`, `LangSwitch` | Même préférence que le chat (`bird.prefs.theme`, `bird.prefs.lang`) |

### 5.2 Composants interactifs (`academy-widgets/`)

| Clé | Leçon | Cœur pur testable |
| --- | --- | --- |
| `sort-cards` | 1.1, 4.4, 5.2 | `score(answers, key)` |
| `classifier` | 1.2 | `centroids(points)`, `classify(point, centroids)` |
| `match` | 1.3, 4.3, 7.1 | `score` |
| `flip-true-false` | 1.4 | `score` |
| `tokenizer` | 2.1 | `tokenize(text, lang)` → jetons + positions (déterministe) |
| `next-word` | 2.2 | `softmax(logits, T)`, `sample(probs, rng)` (graine fixe en test) |
| `context-bucket` | 2.3 | `fit(messages, capacity)` → gardés / sortis |
| `who-does-what` | 2.4 | `score` |
| `size-slider` | 2.5 | `flopsPerToken(params)` depuis `FLOPS` |
| `dc-bars` | 3.1 | `scale(values, height)` |
| `multiplier` | 3.2 | `total(whPerAnswer, perDay, people, days)` |
| `energy-calc` | 3.3 | `yearly(wh, perDay, grid)` via `footprint-data.js` (`co2`, `WATER`, `EQUIVALENTS`) |
| `right-size` | 3.4 | `score` |
| `energy-map` | 3.5 | `co2For(wh, gridKey)` |
| `prompt-builder` | 4.1 | `build(parts)`, `variantKey(parts)` |
| `flag-claims` | 4.2, 5.1, 5.4, 7.2 | `score` |
| `versions` | 4.5 | `step(state, choice)` |
| `calibration` | 5.3 | `brier(conf, truth)` |
| `values-rose` | 6.1 | — |
| `dilemma` | 6.2 | `score(chosen, principles)` |
| `tiles` | 6.3 | — |
| `risk-pyramid` | 6.4 | `score` |
| `rights` | 6.5 | `score` |
| `bug-hunt` | 7.3 | `score` |
| `workflow` | 7.4 | `check(order)` → humain avant envoi ? |
| `framing` | 7.5 | `advise(scores)` (règles transparentes, affichées) |

Les composants réutilisables (`sort-cards`, `match`, `flag-claims`) sont paramétrés par les données : un nouvel
exercice de ces types = une entrée de données, pas de code.

---

## 6. Format des données

`birds/web/static/academy-data.js` — module ES pur, sans DOM, importable par Node pour les tests.

```js
/** Un texte bilingue : les deux langues sont obligatoires (test de parité). */
// type L = { fr: string, en: string }

export const SOURCES = {
  "iea-2025": {
    title: { fr: "Energy and AI", en: "Energy and AI" },
    publisher: "Agence internationale de l'énergie (AIE)",
    year: 2025,
    url: "https://www.iea.org/reports/energy-and-ai/executive-summary",
    licence: "cite", // cite | cc-by | cc-by-nc-sa-igo | public | ademe
    checked: "2026-12",
  },
  // …
};

export const COURSES = [
  {
    id: "consomme", // [a-z0-9-]{2,24}, stable (adresses, progression)
    level: 1, // 1 débutant → 3 éclairé
    minutes: 30,
    art: "energy", // illustration de academy-art.js
    title: { fr: "Pourquoi l'IA consomme", en: "Why AI uses energy" },
    lead: { fr: "…", en: "…" },
    lessons: [
      {
        id: "calculateur",
        minutes: 6,
        title: { fr: "Le calculateur d'énergie", en: "The energy calculator" },
        goal: { fr: "…", en: "…" },
        body: [ // blocs ordonnés
          { kind: "p", text: { fr: "…", en: "…" } },
          { kind: "figure", value: { fr: "≈ 415 TWh", en: "≈ 415 TWh" },
            caption: { fr: "…", en: "…" }, source: "iea-2025" },
          { kind: "widget", key: "energy-calc", props: { defaults: { perDay: 20, grid: "fr" } } },
          { kind: "unesco", principle: 8, text: { fr: "…paraphrase…", en: "…" } },
        ],
        quiz: [
          { q: { fr: "…", en: "…" },
            choices: [{ fr: "…", en: "…" }, { fr: "…", en: "…" }, { fr: "…", en: "…" }],
            answer: 1,
            why: { fr: "…", en: "…" } },
        ],
        tryIt: { fr: "…≤ 400 caractères, [partie à personnaliser]…", en: "…" },
        sources: ["iea-2025", "ademe-impactco2", "rte-2025"],
      },
    ],
  },
];

export const FINAL_QUIZ = [/* identifiants « parcours.leçon.question » */];
export const lessonKey = (c, l) => `${c}.${l}`;
export const byKey = (key) => /* { course, lesson } | null */;
```

Règles (vérifiées par test) : identifiants uniques et conformes à la regex ; chaque texte a `fr` et `en` non vides ;
chaque `figure.source` et chaque entrée de `sources` existe dans `SOURCES` ; chaque `SOURCES[*].url` est en `https://` ;
`tryIt` ≤ 400 caractères et sans URL ; `widget.key` existe dans le registre ; pas de HTML dans les textes (rendu par
`h()`/`textContent`, jamais `innerHTML`) ; mots interdits absents (noms de modèles de base, « GPU » hors des leçons
énergie générales, nombres de cartes, lieux d'hébergement).

Progression (`bird.academy.v1`) :

```json
{ "v": 1, "seen": { "consomme.calculateur": 1765400000000 },
  "quiz": { "consomme.calculateur": [1, 1, 0] }, "final": { "best": 0.83, "at": 1765400000000 },
  "name": "" }
```

Lecture tolérante (valeur corrompue → état vide, jamais d'erreur), taille bornée, effacement en un bouton.

---

## 7. Direction visuelle

- **Calme et magnifique** : une colonne de lecture de 680 px max, grands titres en Plus Jakarta Sans (`--display`),
  texte en DM Sans 18 px / 1,65 sur bureau, 17 px sur 360 px ; espacements généreux (échelle `--sp-*`, sections de 64 à
  96 px) ; une seule couleur d'interaction (`--accent`) ; le vert `--eco` réservé au parcours énergie, comme dans le chat.
- **Accueil** : titre « Bird Academy », phrase « Comprendre l'IA, l'utiliser bien, savoir ce qu'elle consomme. »,
  rappel du message de marque sous le titre, cartes de parcours en grille (1 colonne à 360 px, 2 en tablette, 3 en
  bureau), chacune avec son illustration.
- **Illustrations** : SVG faits maison, trait 1,5 px, formes géométriques simples, 2 couleurs + ligne ; une par parcours
  (cerveau-réseau stylisé, pastilles de jetons, soleil-vent-eau reliés au point Bird, check-list, loupe, balance, mallette).
  Variables CSS `currentColor` / `--accent` / `--eco` pour suivre clair et sombre sans fichiers doubles.
- **Composants** : cartes 12 px de rayon, filets 1 px, pas d'ombre lourde ; les graphiques suivent le skill dataviz
  (axes discrets, valeurs étiquetées directement, contraste vérifié en clair et sombre).
- **Thème** : `data-theme` et `prefers-color-scheme` comme le chat ; jetons copiés de `app.css` dans `academy.css`
  (un test compare les valeurs pour éviter la dérive).
- **Polices** : `static/type/*.woff2` (SIL OFL 1.1), déjà servies ; aucune police externe.
- **Mouvement** : transitions 150-250 ms ; animations de démonstration (seau, barres, dés) coupées sous
  `prefers-reduced-motion: reduce` (état final affiché directement).

---

## 8. Accessibilité

- Structure : `header`, `nav` (fil d'Ariane `aria-label`), `main`, un `h1` par page, titres hiérarchisés ; lien
  d'évitement « Aller au contenu ».
- Clavier : tout composant est utilisable sans souris ; glisser-déposer jamais obligatoire (boutons « placer dans… »,
  « monter / descendre ») ; focus visible (`:focus-visible`, contraste 3:1) ; ordre de tabulation logique ; `Échap`
  ferme les révélations.
- Lecteurs d'écran : retour de quiz et résultats de calcul dans une région `aria-live="polite"` (une par composant) ;
  boutons de choix en `role="radiogroup"` / `aria-pressed` ; graphiques SVG en `role="img"` avec `aria-label` +
  tableau de données équivalent masqué visuellement (`sr-only`) ; jetons du découpeur annoncés « 12 jetons ».
- Couleur : jamais seule porteuse de sens (icône ✓/✗ dessinée + texte « Correct » / « À revoir ») ; contrastes AA en
  clair et sombre vérifiés par test sur les jetons.
- Mouvement réduit : voir § 7. Zoom 200 % et texte agrandi : mise en page en `rem`, pas de hauteur fixe.
- Langue : `lang` sur `<html>` ; termes anglais balisés `lang="en"` dans les pages FR.
- Cibles tactiles ≥ 44 × 44 px à 360 px.

---

## 9. Plan de tests et de vérification

| Niveau | Contenu |
| --- | --- |
| `tests/test_academy_routes.py` | 200 sur `/academie`, `/en/academy`, une leçon FR et EN ; 404 sur identifiant inconnu ou mal formé ; en-tête CSP identique à celui de `/` ; `lang` correct ; la coquille ne référence que `/static/` (aucun `http(s)://` dans `src`/`href` de ressources) ; HEAD accepté |
| `tests/js/academy-data.test.mjs` | Schéma (§ 6), parité FR/EN, unicité des identifiants, sources existantes et `https`, chaque `figure` sourcée, `tryIt` ≤ 400 caractères sans URL, registre des composants complet, **mots interdits** (noms de modèles de base, nombres de GPU, lieux d'hébergement, énergie d'entraînement de Bird), message de marque présent FR/EN dans la leçon 3.5, « conçu en France » présent |
| `tests/js/academy-widgets.test.mjs` | `tokenize` déterministe (cas FR/EN, ponctuation, emoji, chaîne vide, 10 000 caractères bornés) ; `softmax` somme à 1, T→0 argmax, T grand → uniforme ; `fit` du seau ; `yearly` = calcul à la main avec les constantes de `footprint-data.js` ; `brier` ; `check(order)` du workflow ; `advise` du cadrage |
| `tests/js/academy-progress.test.mjs` | Valeurs corrompues, migration de version, bornes de taille, effacement, calcul des badges et du final |
| `app.js` | Test JS : `academyFromLink` n'accepte qu'une clé du catalogue, ne lit jamais de texte libre, nettoie l'adresse, n'envoie rien |
| Captures | `scripts/academy_shots.js` : accueil, parcours 3, leçons 2.1, 2.2, 3.3, 6.2 ; 360 × 780 et 1280 × 800 ; clair et sombre ; **regardées** avant livraison, rangées dans `docs/screenshots/academy/` |
| Audit | Lighthouse accessibilité ≥ 95 hors ligne ; navigation clavier complète d'une leçon par parcours notée dans la PR |
| Contenu | Relecture de chaque paraphrase UNESCO sur le texte officiel (case `checked` dans les données) ; revérification des dates de l'AI Act à la publication |
| Non-régression | `pytest -q`, `node --test tests/js/*.mjs`, `ruff check birds tests scripts`, banc `scripts/trigger_bench.py` inchangé |

---

## 10. Sources

Toutes les URL ci-dessous sont des liens sortants (navigation de l'utilisateur), jamais des ressources chargées par
la page : la CSP reste intacte. « Vérifiée » = lue ou déjà utilisée dans Bird ; « à vérifier » = non joignable depuis
l'environnement de conception, à relire avant publication.

| Id | Source | Utilisée pour | URL | Licence / réutilisation | État |
| --- | --- | --- | --- | --- | --- |
| `unesco-2021` | UNESCO, _Recommandation sur l'éthique de l'intelligence artificielle_ (2021, SHS/BIO/PI/2021/1) | Valeurs, principes, domaines d'action (parcours 6, encarts) | https://unesdoc.unesco.org/ark:/48223/pf0000380455_fre | **CC BY-NC-SA 3.0 IGO** : paraphrase dans nos mots, citations courtes avec attribution, lien ; pas de reproduction ni d'adaptation du texte (clause NC) | Licence confirmée par recherche ; texte à relire |
| `unesco-page` | UNESCO, page « Éthique de l'intelligence artificielle — Recommandation » | Lien « pour aller plus loin », outils RAM et EIA | https://www.unesco.org/fr/artificial-intelligence/recommendation-ethics | Lien et citation | À vérifier |
| `oecd-ai-unesco` | OECD.AI Policy Navigator, fiche de la Recommandation | Recoupement de la structure (valeurs, principes, 11 domaines) | https://oecd.ai/en/dashboards/policy-initiatives/recommendation-on-the-ethics-of-artificial-intelligence | Citation | Trouvée par recherche |
| `iea-2025` | AIE, _Energy and AI_ (avril 2025), résumé | 415 TWh (2024, ≈ 1,5 %), 945 TWh (2030, scénario de référence), IA premier moteur | https://www.iea.org/reports/energy-and-ai/executive-summary | Citation (déjà sur `site/energie.html`) | Vérifiée (Bird) |
| `google-2025` | Google, _Measuring the environmental impact of AI inference_ (août 2025) | 0,24 Wh et 0,26 mL par requête texte médiane, avec méthode | https://cloud.google.com/blog/products/infrastructure/measuring-the-environmental-impact-of-ai-inference · https://arxiv.org/abs/2508.15734 | Citation | Vérifiée (`footprint-data.js`) |
| `altman-2025` | S. Altman, _The Gentle Singularity_ (juin 2025) | 0,34 Wh par requête, chiffre **déclaré** (étiqueté comme tel) | https://blog.samaltman.com/the-gentle-singularity | Citation | Vérifiée (`footprint-data.js`) |
| `kaplan-2020` | Kaplan et al., _Scaling Laws for Neural Language Models_ (2020) | ≈ 2 opérations par paramètre et par jeton | https://arxiv.org/abs/2001.08361 | Citation | Vérifiée (`footprint-data.js`) |
| `rte-2025` | RTE, _Bilan électrique 2025_ | 29 g CO₂e/kWh (France, cycle de vie) | https://analysesetdonnees.rte-france.com/en/annual-review-2025/keyfindings | Citation | Vérifiée (`footprint-data.js`) |
| `ember-eu-2025` | Ember, _European Electricity Review 2025_ | 213 g CO₂/kWh (UE-27, 2024) | https://ember-energy.org/latest-insights/european-electricity-review-2025/five-years-of-progress/ | CC BY | Vérifiée (`footprint-data.js`) |
| `ember-world-2025` | Ember, _Global Electricity Review 2025_ | 473 g CO₂/kWh (monde, 2024) | https://ember-energy.org/latest-insights/global-electricity-review-2025/global-electricity-trends/ | CC BY | Vérifiée (`footprint-data.js`) |
| `ademe-impactco2` | ADEME, Impact CO2 (Base Empreinte), 2026 | Équivalences : streaming, km voiture, recherche web, e-mail | https://impactco2.fr (pages citées dans `footprint-data.js`) | Réutilisation avec mention de l'ADEME | Vérifiée (`footprint-data.js`) |
| `epa-2026` | US EPA, _Greenhouse Gas Equivalencies Calculator_ | 19 Wh par charge de smartphone | https://www.epa.gov/energy/greenhouse-gas-equivalencies-calculator-calculations-and-references | Domaine public | Vérifiée (`footprint-data.js`) |
| `ai-act` | Règlement (UE) 2024/1689 sur l'intelligence artificielle, EUR-Lex | Niveaux de risque, calendrier (entrée en vigueur 1er août 2024 ; interdictions 2 février 2025 ; IA à usage général 2 août 2025 ; règle générale 2 août 2026 ; certains hauts risques 2 août 2027) | https://eur-lex.europa.eu/eli/reg/2024/1689/oj | Textes de l'UE réutilisables avec mention de la source | **À vérifier** à la publication (reports proposés en 2025) |
| `rgpd` | Règlement (UE) 2016/679 (RGPD), EUR-Lex | Droits des personnes (parcours 6.5) | https://eur-lex.europa.eu/eli/reg/2016/679/oj | Idem | À vérifier |
| `cnil` | CNIL, pages « Intelligence artificielle » et « Vos droits » | Démarches, ressources | https://www.cnil.fr/fr/intelligence-artificielle | Licence Ouverte Etalab 2.0 (à confirmer sur la page) | À vérifier |
| `bird-energie` | Bird, page Énergie et page Sobriété du site | Message de marque, installer là où l'énergie est disponible | `/a-propos/energie`, `/a-propos/empreinte` | Nôtre | Vérifiée |

Aucun autre chiffre n'entre dans l'Académie sans une ligne ici. Les probabilités du « mot suivant », les données du
jeu de biais et les fiches d'exemple sont **illustratives et étiquetées comme telles** à l'écran.

---

## 11. Livraison par étapes

1. Coque, routes, données de deux parcours (2 et 3), composants `tokenizer`, `next-word`, `context-bucket`,
   `energy-calc`, `energy-map`, quiz, progression, captures. Câblage menu + `academyFromLink`.
2. Parcours 1, 4, 5 et composants génériques (`sort-cards`, `match`, `flag-claims`, `prompt-builder`).
3. Parcours 6 et 7 (après relecture UNESCO / AI Act), évaluation finale, certificat, liens du site corporate.
4. Mesure : temps moyen par leçon, taux de complétion (compteurs agrégés côté serveur seulement si l'utilisateur
   l'accepte ; par défaut, rien ne sort).

---

## English summary

**Bird Academy** is an interactive course to understand AI, use it well and know what it consumes. It lives at
`/academie` and `/en/academy`, served by the chat's own FastAPI server under the **same strict CSP** and design
tokens, linked from the chat's side menu and from the corporate site (Energy and Footprint pages included). Content is
**data, not code**: `academy-data.js` holds 7 courses / 33 lessons with FR and EN side by side, a single `SOURCES`
table, quizzes and "Try in Bird" prompts. Each lesson has one purpose-built interactive element made with plain JS,
SVG and CSS (no library, no network): a tokenizer playground (honestly labelled approximation), next-word dice with
a temperature slider, a context-window bucket, a model-size slider (FLOPs ≈ 2 × parameters), an energy calculator that
**imports `footprint-data.js`** (IEA, Google, RTE, Ember, ADEME, EPA figures already sourced in Bird), an energy map
for "Bringing needs closer to available energy", a prompt builder, spot-the-hallucination, a bias sorting game, a
hidden-instruction hunt, UNESCO values and principle dilemmas, an EU AI Act risk pyramid, a workflow builder that
enforces human validation and a project-framing grid. "Try in Bird" links to `/?academie=<course>.<lesson>`, which
fills the chat composer from the catalogue only (never text from the URL) and sends nothing. Progress stays in
`localStorage`; badges and a local SVG certificate reward completion. UNESCO's Recommendation (2021, CC BY-NC-SA 3.0
IGO) is paraphrased in our own words, briefly quoted and linked, never reproduced. Accessibility: full keyboard use,
ARIA live feedback, SVG charts with data tables, reduced motion, AA contrast in light and dark, 44 px targets at 360 px.
Tests cover routes and CSP, data schema and FR/EN parity, sourced figures, forbidden words, pure widget logic and
progress; screenshots at 360 px and desktop in light and dark are reviewed before delivery.
