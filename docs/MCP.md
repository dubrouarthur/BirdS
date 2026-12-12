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

### La bibliothèque (moisson du 11/12/2026)

`birds/web/studio/connectors.json` compte **284 connecteurs** de 235 éditeurs (contre 9), en 23 catégories FR/EN.
Ils viennent de deux sources faisant autorité, moissonnées par `scripts/connectors_harvest.py` (relançable :
`fetch` → `probe` → `write`) et revues à la main dans `scripts/connectors_curation.json` (nom, éditeur, catégorie,
description courte écrite par nous en français et en anglais ; le texte du registre n'est jamais recopié, et la
revue reste la source des mots : `write` les reprend aussi pour une entrée déjà vérifiée, un test vérifie que le
catalogue dit mot pour mot ce que dit la revue) :

- le **registre officiel MCP** : 89 791 serveurs lus, 61 875 avec une adresse distante https ; on ne garde que les
  espaces de noms qui prouvent l'éditeur (domaine vérifié par le registre et hôte sous ce domaine, ou organisation
  GitHub), puis les éditeurs reconnus à la revue (264 serveurs) ;
- la **documentation officielle de l'éditeur** pour les grands serveurs absents du registre (Asana, Intercom,
  HubSpot, Square, Plaid, Box, Netlify, Dropbox, Attio, data.gouv.fr…, 20 adresses, chacune avec sa page source).

Chaque adresse passe une vraie poignée de main MCP (`initialize`, puis `tools/list`). Seul ce que Bird a atteint, en
Streamable HTTP, sans OAuth, est **disponible** ; tout le reste est **bientôt**, avec la raison dite sur la fiche
(adresse pas encore vérifiée, OAuth, ancien transport SSE, ou liste publique mais appels sur compte). Une adresse que
le proxy de sortie refuse n'est jamais déclarée morte : elle reste « non vérifiée ». Le chat ne présente comme
« vérifié par Bird » que les entrées dont la poignée de main a réussi ; les autres restent trouvables par la recherche
dans le registre. Chiffres, hôtes refusés et exclusions : `docs/measures/connectors-harvest-2026-12-11.md`.

### Logos de la bibliothèque (11/12/2026)

Chaque connecteur montre le vrai logo de son éditeur, servi par Bird depuis `birds/web/static/connectors/icons/`
(CSP stricte : le navigateur ne contacte aucun tiers, aucun logo n'est chargé depuis un autre site). **157 connecteurs
sur 284** (114 éditeurs sur 235) ont leur logo ; les 121 autres éditeurs gardent un monogramme soigné (initiales sur
une teinte calculée à partir du nom), jamais un logo approchant.

| Source | Licence | Logos |
|---|---|---|
| [Simple Icons](https://simpleicons.org) 16.40 | CC0 1.0 (une icône peut porter sa propre licence, gardée) | 74 |
| [SVG Logos](https://github.com/gilbarbara/logos) (Gil Barbara, via Iconify) | CC0 1.0 | 15 |
| [Lobe Icons](https://github.com/lobehub/lobe-icons) | MIT | 11 |
| [theSVG](https://thesvg.org) | MIT pour le paquet ; licence propre à l'icône notée, sinon « marque déposée » | 14 |
| Site de l'éditeur (`apple-touch-icon` ou favicon, même site uniquement, ≥ 48 px, réencodé en PNG 96 px) | marque de l'éditeur, adresse source notée | 0 pour l'instant |

Les logos et noms de marque appartiennent à leurs propriétaires ; ils désignent le service, sans partenariat. Le crédit
est affiché en pied de bibliothèque : il nomme, chacune avec sa licence, les seules sources dont le catalogue tire
vraiment ses logos (`logoSources`, « sites des éditeurs » n'y figure qu'une fois un logo pris sur l'un d'eux) et
renvoie à la fiche, qui dit d'où vient chaque logo et sous quelle licence (identifiant SPDX, ou « marque de
l'éditeur » pour une marque déposée comme pour la licence « custom » de Simple Icons, jamais un code brut).

- **Schéma** : `icon = {file, kind, color?, source, license?, url?}`. `file` suit `^(si|logos|lobe|tsvg|site)-…\.(svg|png|webp)$`
  et doit exister ; le préfixe dit la source. `kind` vaut `glyph` (forme monochrome, peinte dans la couleur de la
  marque, `color` en `RRGGBB`) ou `image` (logo en couleurs, posé sur une plaque blanche). Un logo de paquet porte sa
  licence ; seule une icône de site porte son adresse `url` (https). Le validateur refuse tout le reste.
- **Assainissement** (`birds/web/studio/connector_icons.py`) : chaque SVG est reconstruit depuis une liste blanche
  (formes, dégradés, masques ; ni script, ni style, ni texte, ni image, ni lien extérieur, ni DOCTYPE/entité ; seules
  les références internes `#id`), les règles de classe et le style en ligne deviennent des attributs ; une valeur n'appelle que des fonctions
  de couleur, de transformation ou `url(#id)`, sans égard à la casse (`URL(…)`, `image-set(…)`, `attr(…)` sont
  écartés, revue du 12/12/2026) ; taille, nombre de nœuds et profondeur bornés. Un fichier servi est exactement ce que l'assainisseur rend (`is_clean`).
- **Lisibilité** : une forme `glyph` prend la couleur de la marque, ajustée pour un contraste d'au moins 3:1 en clair
  comme en sombre (`connector-tile.js`, vérifié par les tests) ; une marque presque noire ou presque blanche reste
  neutre. Un logo qui ne se charge pas retombe sur le monogramme.
- **Outil** : `scripts/connector_icons.py` (relançable) — `build` lit les paquets npm téléchargés (lus comme données,
  jamais exécutés) selon `scripts/connector_icons.json` (hôte → source, nom revu à la main ; les refus y sont
  expliqués), écrit les fichiers assainis, met le champ `icon`, retire les fichiers orphelins et valide le catalogue ;
  `site` va chercher côté serveur l'icône des éditeurs encore sans logo (même site uniquement) et note l'adresse dans
  `fetched` ; `report` donne la couverture. Ici le proxy de sortie refuse les sites des éditeurs : `site` est à lancer
  depuis une machine qui y a accès, puis `build`. La moisson (`connectors_harvest.py write`) garde les logos et la
  rangée « À la une ».

L'interface tient des centaines d'entrées : recherche, puces de catégories avec leurs nombres, filtre d'état
(tous / disponibles / bientôt), tri (recommandé, nom, éditeur), rangée « À la une » (`featured`, 12 au plus, revue à la
main) visible quand rien n'est filtré, grille paginée par 24 avec « Voir plus » (le focus va à la première nouvelle
carte), puces au clavier (flèches, Début, Fin). Sur une largeur étroite (la bibliothèque ouverte depuis un agent, sur
un téléphone), le filtre d'état devient trois segments, chaque nombre sous son libellé (requête de conteneur) ; un nom
long de « À la une » passe sur deux lignes au lieu d'être coupé. Le catalogue arrive en JSON et les logos se chargent
à l'affichage. La carte de connecteur du chat montre le même logo, et sa date de vérification en toutes lettres
(« vérifié le 9 décembre 2026 »). Captures regardées (1280 et 360 px, clair et sombre, FR et EN) :
`docs/screenshots/connectors-library-2026-12-11/` ; la revue du 12/12/2026 y ajoute le pied de crédits refait
(`*-13-credits`), les noms de produits relus (`*-15-renamed-cloudinary`) et la licence « marque de l'éditeur »
d'un logo Simple Icons « custom » (`*-16-sheet-qase-licence`).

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

## 6. Limites connues

- OAuth n'a été essayé que contre le serveur factice (`tests/fixtures/fake_oauth_mcp.py`), jamais contre un vrai
  service : à vérifier avec Notion, Linear, Sentry avant de l'annoncer. `BIRD_PUBLIC_URL` doit être réglé en production
  pour l'adresse de retour.
- Retirer un connecteur oublie son accès chez Bird mais ne le révoque pas chez le service (pas d'appel de révocation
  RFC 7009) : la personne peut le faire dans les réglages du service.
- Connecté·e, les connecteurs gardés dans ce navigateur avant la connexion au compte ne sont pas migrés.
- Le mode démo répond avec des phrases écrites à l'avance, mais les appels aux connecteurs sont réels.
- Bird local et le mode sécurisé : non branchés (le mode sécurisé ne sort jamais ; Bird local passera par le relais).
