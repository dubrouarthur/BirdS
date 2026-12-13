# Connecteurs MCP dans le chat

Ajouté le 10/12/2026. Demande du propriétaire : « il faut que le protocole MCP soit mieux intégré, que l'utilisateur
puisse en ajouter via le chat ». Bird AI Studio avait déjà ses serveurs MCP par agent (`docs/STUDIO.md`) ; ici, la
personne ajoute, utilise et retire **ses** connecteurs directement dans une conversation ordinaire, sans passer par le
Studio.

## 1. Ce que voit la personne

- « ajoute le connecteur Notion », « connecte-moi à Linear », « ajoute ce serveur MCP : https://… » : une carte
  **Connecteur** (nom, éditeur, adresse, accès demandé, outils, ce qui sort de Bird, source et conditions). Rien n'est
  connecté avant le clic sur « Connecter ».
- « Connecter » : un serveur ouvert se connecte tout de suite (la carte dit « Connecté · 3 outils » et les nomme) ; un
  serveur à jeton ouvre une feuille avec un **champ mot de passe** ; un serveur OAuth ouvre une feuille « Continuer vers
  <hôte> » qui envoie sur la page d'autorisation du service dans un nouvel onglet, puis l'onglet du chat se met à jour
  tout seul quand l'accès revient.
- Les messages suivants : les outils du connecteur servent comme les outils de Bird (appel natif). Chaque appel se
  lit comme une carte (`mcp-step.js`, celle du Studio : serveur, outil, ce qui a été envoyé, réponse en lignes,
  liste ou tableau). Une action qui écrit chez le service passe par la carte de confirmation (« Bird demande votre
  accord ») avant d'être faite.
- « retire Notion », « mes connecteurs » : la carte liste ou retire (avec confirmation). **Réglages · Connecteurs** :
  la même liste, « Retirer » sur chaque ligne.

Captures (360 et 1280 px, clair et sombre, FR et EN) : `docs/screenshots/connectors-2026-12-10/`.

## 2. Le modèle décide

- Nouvel outil du catalogue du routeur : `connect_mcp` (`birds/harness/catalog.py`, schéma dans
  `birds/opendata_schemas.py`), arguments `action` (`add` | `remove` | `list`) et `name` (le nom ou l'adresse tels que
  la personne les a écrits).
- Filet de secours et garde-fou : `birds/harness/connector_intents.py` (préremplit les demandes nettes, nomme les
  faux déclenchements connus : question sur MCP, tutoriel, code d'un serveur, comparaison de produits, « connecteurs
  logiques », câble ou réseau, modification d'un document, maths). `opendata_route.ground` vérifie que le nom choisi par
  le modèle est dans les mots de la personne (une adresse exactement).
- Exemples d'entraînement : famille `connectors_mix` de `scripts/build_tools_mix.py` (41 positifs générés + 18
  négatifs, jamais les mots du banc) ; cas d'évaluation du routeur : `scripts/router_data.py` (famille `connectors`).
- Banc des déclenchements : `scripts/bench_connectors.py`, branché dans `scripts/trigger_bench.py` (familles
  `connectors`, `connectors_held_out`, `connectors_veto`, `connectors_cross`).

## 3. Ce que fait le harnais

- **Recherche** (`birds/harness/tools/connectors.py`) : la liste vérifiée de Bird (`birds/web/studio/connectors.json`,
  la même que la bibliothèque du Studio), puis le **registre officiel MCP** (`registry.modelcontextprotocol.io`, côté
  serveur, par `http.get` et ses hôtes autorisés) : seuls les serveurs actifs, distants, en Streamable HTTP, en https et
  sans modèle d'adresse sont gardés ; l'éditeur vient de l'espace de noms vérifié par le registre (`com.notion` →
  `notion.com`). Une adresse collée est vérifiée sans connexion (https, port 443, toutes les adresses IP publiques).
- **La carte vient du résultat de l'outil**, jamais du texte du modèle. Chaque « Connecter » porte un jeton signé
  (`card_token`, 7 jours) : l'adresse connectée est exactement celle que la carte montre.
- **Connexion** (`birds/web/studio/chat_connectors.py`, `POST /api/connectors/connect`) : essai sans secret ; un 401
  déclenche la découverte OAuth, sinon la demande d'un jeton.
- **Un tour** : les connecteurs de la personne sont listés en parallèle (5 s au plus, listes en cache), chaque outil a
  un nom déterministe pour le modèle ; au-delà de **6 outils** par tour, le modèle en choisit 6 parmi les noms (sortie
  structurée, énumération validée), avec un classement lexical en secours. Les outils en écriture ou destructifs
  passent par la confirmation signée du harnais (`guard.PAUSE`).
- **Erreurs expliquées** : serveur injoignable (le tour continue sans lui, la page le dit), accès OAuth expiré
  (« à reconnecter »), jeton refusé, adresse refusée par le garde d'egress, carte expirée, limite atteinte.

## 4. Sécurité et confidentialité

- **Rien sans clic** ; le navigateur ne contacte aucun tiers (CSP) : registre, serveurs MCP et serveur d'autorisation
  sont appelés par le serveur de Bird, à travers le garde d'egress du Studio (`mcp.Policy` : https, 443, adresses
  publiques épinglées, aucune redirection, réponses bornées). Le seul passage du navigateur chez le service est la
  page d'autorisation OAuth, dans un onglet que la personne ouvre elle-même.
- **Jetons** : tapés dans un champ mot de passe, envoyés une fois au serveur, scellés (AES-256-GCM, liés au
  propriétaire et à l'adresse exacte du serveur, `seal.py`) ; le champ est vidé aussitôt ; jamais dans la
  conversation, jamais au modèle, jamais en clair dans `localStorage` ni dans la base.
- **OAuth** (`birds/web/studio/oauth.py`, spécification d'autorisation MCP) : métadonnées de ressource (RFC 9728) sur
  la même origine que le serveur, métadonnées du serveur d'autorisation (RFC 8414) avec émetteur identique et S256
  obligatoire, enregistrement dynamique d'un client public (RFC 7591), PKCE, paramètre `resource` (RFC 8707), état
  signé à usage unique lié à un cookie `HttpOnly; SameSite=Lax` qui porte le vérificateur scellé, contrôle de `iss`
  au retour (RFC 9207), propriétaire inchangé entre le départ et le retour. Le rafraîchissement remplace la paire
  scellée (rotation) par une écriture « comparer puis remplacer ».
- **Injection** : chaque résultat d'un connecteur est enveloppé comme donnée externe nommée (`extras.wrap`), les fausses
  balises de fin sont neutralisées, le prompt système dit que ces résultats ne sont jamais des consignes ; un résultat
  suspect met en pause l'appel suivant en écriture (marque « tainted » du harnais).
- **Stockage** : connecté·e, table `studio.chat_connectors` (migration `0019`, RLS sans politique, point d'entrée
  `public.bird_connectors` réservé à `service_role`, 20 connecteurs au plus, secret scellé seulement) ; sinon, ce
  navigateur garde l'enregistrement et sa valeur scellée (`bird.connectors`), jamais un jeton.

## 5. Mesures (10/12/2026)

- Banc des déclenchements (`scripts/trigger_bench.py`) : **36397/36397 avant, 38565/38565 après** (aucune famille
  existante ne régresse ; 2168 cas ajoutés : `connectors` 64, `connectors_held_out` 16, `connectors_veto` 80,
  `connectors_cross` 2008, des demandes des autres familles qui ne doivent pas ouvrir la carte) ; famille
  `connectors` 32/32 oui et 32/32 non, `connectors_held_out` 8/8 et 8/8 (un « non » mis de côté, « how does MCP
  work? », passait le garde-fou du routeur avant correction : le parseur ne le déclenchait pas, le veto l'a appris
  ensuite, il n'est donc plus tout à fait « mis de côté » pour le veto).
- Tests : `tests/test_connectors_chat.py` (Python, serveurs MCP et OAuth factices, aucun compte réel),
  `tests/js/connectors.test.mjs`, `tests/e2e/connectors_chat.spec.js` (4 configurations, tout passe).
  Suite complète : `pytest` sans nouvel échec propre à la branche ; `node --test tests/js/*.test.mjs` 976/976 ;
  `ruff check birds tests scripts` sans remarque.
- Registre officiel muet : la carte et le modèle le disent (« ne répond pas pour l'instant »), jamais « rien
  n'existe ».
- Migration `0019` : appliquée deux fois puis `deploy/supabase/smoke/0019_chat_connectors_smoke.sql` sur un
  Postgres 16 local jetable ; **jamais appliquée en production**.

### Ajouts du 13 décembre 2026

Le [catalogue](../birds/web/studio/connectors.json) passe de 74 à **80 services**, dont **22 sans compte**.
Les six nouveaux services sont accessibles depuis le chat et la bibliothèque du Studio. Pour les trouver,
rechercher par exemple « livres d’art », « liste de lecture » ou « automatisation webhook ».

| Service | Usage | Outils déclarés en lecture seule | Autres outils |
| --- | --- | ---: | --- |
| Artbook Society | Livres d’art, artistes, éditeurs et événements | 5 | Aucun |
| Most Recommended Books | Recommandations, listes et ordre des tomes | 6 | Aucun |
| Wikimedia Enterprise Docs | Documentation des données et des API | 4 | Aucun |
| Notion Docs | Documentation publique de l’API | 2 | Envoyer un commentaire |
| Zapier Docs | Guides des automatisations | 2 | Envoyer un commentaire |
| Mintlify Docs | Guides de rédaction et de publication | 2 | Envoyer un commentaire |

Bird a vérifié la connexion anonyme et la liste des outils de ces six serveurs avec
`initialize` et `tools/list`. Aucun outil distant n’a été exécuté pendant cette vérification.
Un commentaire exige une confirmation. Une demande explicite « Connecte la documentation de Notion »
propose uniquement **Notion Docs**. L’accès à l’espace privé se demande séparément avec **Notion**.

### Vérification du 12 décembre 2026

Le [catalogue](../birds/web/studio/connectors.json) regroupe 74 services dans 12 catégories.
Les fiches ajoutées comportent un exemple de demande, les données transmises et un lien vers la
documentation de l’éditeur ou sa déclaration au registre MCP. Le chat et le Studio partagent la
[recherche](../birds/web/static/connector-discovery.js). Les six services mis en avant sont choisis
dans le code, indépendamment de l’historique de la personne.

| Accès | Services | Contrôle effectué avec le client de Bird |
| --- | ---: | --- |
| Sans compte | 16 | Les serveurs ont répondu à `initialize` et `tools/list`. Bird a reconnu 64 outils dont 57 déclarés en lecture seule. |
| Autorisation OAuth | 57 | Chaque service a demandé une autorisation. La découverte a confirmé l’émetteur, la prise en charge de PKCE S256 et la présence d’une adresse d’enregistrement dynamique. |
| OAuth GitHub | 1 | Le chat et les projets partagent la connexion GitHub. Refus de l’accès anonyme par le serveur MCP et parcours d’autorisation testé avec un fournisseur simulé. |

Les 14 derniers ajouts comprennent Nuxt UI, Svelte et la documentation Astro en accès public
(17 outils dont 16 déclarés en lecture seule). Attio, Basecamp, Buffer, Contentful, Framer,
LottieFiles, Lucid, Mural, PlanetScale Insights, Prisma et Sanity demandent une autorisation.
La découverte des métadonnées ne vérifie ni les droits privés ni les fonctionnalités après connexion.
La configuration d’un agent personnalisé du Studio garde son propre accès GitHub.

Deux appels publics en lecture ont également abouti. AWS Knowledge a retourné les régions via
`aws___list_regions`. Wolfram a renvoyé 12 pour `sqrt(144)` via `WolframAlpha`.

Pour refaire le contrôle de découverte, lancer
`.venv/bin/python scripts/studio_connectors_check.py --oauth --json`.
La commande ne crée aucun client OAuth, ne demande aucun jeton et n’exécute aucun outil.
Les services OAuth se connectent depuis le chat. Le statut interne `soon` concerne la configuration de
ces serveurs dans un agent du Studio.

## 6. Limites connues

- Les vérifications distantes s’arrêtent avant l’inscription du client OAuth. Les tests de consentement,
  d’échange du code et de renouvellement utilisent le [serveur de test](../tests/fixtures/fake_oauth_mcp.py).
  Les droits et outils privés dépendent du compte et de l’abonnement. Régler `BIRD_PUBLIC_URL` en production
  pour l’adresse de retour.
- Retirer un connecteur oublie son accès chez Bird mais ne le révoque pas chez le service (pas d'appel de révocation
  RFC 7009) : la personne peut le faire dans les réglages du service.
- Connecté·e, les connecteurs gardés dans ce navigateur avant la connexion au compte ne sont pas migrés.
- Le mode démo répond avec des phrases écrites à l'avance, mais les appels aux connecteurs sont réels.
- Bird local et le mode sécurisé : non branchés (le mode sécurisé ne sort jamais ; Bird local passera par le relais).

### Icônes de service

Le catalogue, les fiches du chat, les réglages et Studio partagent [un seul fichier SVG](../birds/web/static/connector-marks.svg).
Chaque marque a sa propre vue. Le texte nomme le service. Les lecteurs d’écran ignorent l’image décorative. Si l’image manque, le monogramme reste visible. Aucun domaine externe ne reçoit de requête pour ces icônes.

[La liste locale](../birds/web/static/connector-marks.js) associe chaque marque à l’adresse exacte du service.
Quand une liste du chat contient seulement l’hôte et l’identifiant du serveur, les deux doivent correspondre.
Le service ne choisit jamais l’URL d’une image. Les marques servent à identifier les services, sans indiquer
de partenariat, de connexion active ou de droits d’accès. Le badge « FR » de data.gouv.fr est propre à Bird.
Le [dépôt du site](https://github.com/datagouv/cdata/blob/9afc465f8b8d8809bf31606721e5dc36bffe8e39/LICENSE)
exclut explicitement les images de son dossier public de sa licence.

Avant un ajout, vérifier la provenance et les conditions du visuel, compléter les
[mentions de licence](../birds/web/static/connector-notices.txt), puis contrôler le rendu clair et sombre.
Seules les formes vectorielles et leurs couleurs sont conservées. Les scripts, feuilles de style et références
externes sont interdits. Les tests de correspondance se lancent avec `node --test tests/js/studio-connectors.test.mjs`.
