# Fiche officielle de Bird (`about_bird`) et impasse web — mesures du 02/12/2026

Constat en production (askbird.io, 02/12/2026) : à « qui est Arthur Dubrou » (cofondateur de Bird AI), Bird a répondu
« Je n’ai pas de fiche pour Arthur Dubrou dans mes bases, et je n’ai pas accès à un moteur de recherche en direct ».
Deux défauts : Bird ignorait les faits publics de sa propre entreprise, et il se disait privé de recherche alors que la
recherche web est configurée en production (SearXNG ×2 puis Brave, d'après les noms de variables lus par le diagnostic).

## Ce qui change

- **Une seule source versionnée des faits publics** : `birds/harness/tools/opendata/about.py` (FR/EN, `UPDATED =
  2026-12-02`), copiée du dossier de presse (`press/fiche-produit-fr.md`, `press/fact-sheet-en.md`, communiqué n°1) et de
  la page presse (`site/presse.html`, `site/en/press.html`). Aucun chiffre nouveau : « 4 milliards de paramètres »,
  « environ 100 fois plus petit qu’un grand modèle » ; jamais le matériel, le modèle de base ni le lieu d'exécution.
  `tests/test_about.py` échoue si une valeur s'écarte de ces textes ou déclenche `scoring.brand_violation`.
- **Le modèle choisit l'outil** : entrée de catalogue `about_bird` (famille `about`, argument `about` =
  bird | company | founder | contact), schéma d'outil dans `birds/opendata_schemas.py`. L'analyseur
  `birds/harness/about_intents.py` n'est qu'un indice, un repli et un garde-fou (veto : rédaction adressée à Arthur Dubrou
  ou sur Bird AI, autre « Bird » — oiseau, film, trottinettes —, mode d'emploi). `lookup_entity` sert aussi cette fiche,
  avant Wikipédia, quand le nom demandé **est** un nom de Bird (nom entier : « Arthur Dubrou », « Bird AI »,
  « Bird Models », « Bird S 4B ») : le routeur qui choisit `lookup_entity {"name": "Arthur Dubrou"}` obtient la bonne fiche.
- **La fiche** : la fiche « entité » existante, marquée `first_party` (titre « Fiche officielle », lien « Lire la page
  presse de Bird AI », faits, 3 suites cliquables, ligne « Source : Bird AI · dossier de presse (texte officiel de Bird
  AI) · à jour du 2 décembre 2026 »). Source citée [1] : `https://askbird.io/a-propos/presse` (EN :
  `/a-propos/en/press`), servie par l'application.
- **L'impasse web** : après un `lookup_entity` sans fiche (`found: 0`) alors qu'une recherche est configurée,
  `web_search` et `read_page` reviennent dans le bloc d'outils de la génération suivante (`agent.web_after_empty_card`).
  Sans moteur configuré, le résultat de l'outil demande une phrase calme et exacte (« la recherche web n'est pas
  disponible pour le moment ») et une suite utile, jamais « pas accès à un moteur de recherche ».
- **Filet** : `refusal.REFUSAL` reconnaît désormais « pas accès à un moteur de recherche (en direct) », « pas de
  recherche en direct », « I don't have live search », « I can't browse the web » : la réponse est renvoyée une fois au
  modèle avec `web_search` réoffert.
- **Démo** : « Qui est Arthur Dubrou ? » (et « who made you? ») affiche la vraie fiche (outil local, aucun
  enregistrement nécessaire) et une réponse écrite depuis ses champs (`birds/web/opendata_demo.py::_about`).

## Banc des déclenchements (`scripts/trigger_bench.py`, jeu fixe)

| Jeu | avant (25f25c0) | après |
| --- | --- | --- |
| familles existantes (65 familles) | 8 621/8 621 | **8 621/8 621** (aucune régression, chaque ligne identique) |
| `about` (42 « oui », 37 « non ») | — | **79/79** |
| `about_cross` (1 119 « non » et « oui » des autres familles : aucune fiche Bird) | — | **1 119/1 119** |
| total | 8 621/8 621 | **9 819/9 819** |

Les « non » de `about` : un autre Arthur (Rimbaud, Mensch, Conan Doyle, « Arthur » seul), un autre fondateur (« qui est
le fondateur de Mistral ? », OpenAI, Anthropic, Python), un autre « Bird » (Bird Box, la société de trottinettes, le film
de Clint Eastwood, birdwatching), « who made you cry », un mail ou une lettre à Arthur Dubrou, une présentation ou un
communiqué sur Bird AI, les questions de capacité (« que sais-tu faire ? », « tu peux chercher sur le web ? »).

## La réponse vue en production, avant / après

| Contrôle | avant | après |
| --- | --- | --- |
| `refusal.refuses(réponse live)` | False (aucune relance) | **True** (relance avec `web_search`) |
| `opendata_intents` sur « qui est Arthur Dubrou » | rien (prénom + nom : jamais cherché) | **`about_bird {"about": "founder"}`** |
| `lookup_entity {"name": "Arthur Dubrou"}` | Wikipédia : aucune fiche, `found: 0` | **fiche officielle, sans réseau** |
| `web_search` offert après `found: 0` (routage `needs_web=false`) | non (retiré pour le tour) | **oui** (`tests/test_about.py`) |

## Routeur et entraînement

- Catalogue du routeur : 4 903 → 5 074 caractères (FR), 4 807 → 4 972 (EN), soit environ +50 jetons **estimés**
  (tokenizer Qwen3.5 absent du cache ici ; le test de budget réel est sauté, à re-mesurer).
- `scripts/router_data.py` : familles `about` (42 oui, 37 non) et `about_router` (3 demandes que l'analyseur ne lit
  pas). `tests/test_router.py::test_whole_bench_through_the_scripted_router_holds` : passe.
- `scripts/build_tools_mix.py`, famille `about` : 27 exemples positifs (FR/EN, formulés à part du banc) et 15 négatifs,
  tous validés par `check` (arguments, ancrage, veto) ; `about_bird` ajouté aux appels natifs (`NATIVE`) ; part 1 %.
- Mesure du routeur en réel : **non faite** (pas d'endpoint dans cet environnement).

## Tests et captures

- `pytest` (sans `tests/test_core.py`, qui exige `transformers` absent ici) : 5 433 réussis, 1 échec **préexistant**
  (`tests/test_quota_api.py::test_never_on_the_endpoint_of_the_user`, échoue aussi sur 25f25c0). `tests/test_about.py` :
  103 cas. Budget statique : 2 607 501 → 2 611 376 octets (+3,9 ko bruts), borne portée à 2 612 501.
- `node --test tests/js/*.test.mjs` : 343/343 (nouveau cas : suites de la fiche officielle FR/EN).
- `ruff check birds tests scripts` : OK.
- `scripts/opendata_ui_smoke.js about about-en no-about entity` sur le serveur de démo du worktree (`WIDE=1440`) :
  148 contrôles, tous passés (fiche visible, source et licence liées, 360 px et 1440 px, clair et sombre, aucun
  défilement horizontal, aucune requête tierce, aucune erreur CSP ni de page ; « qui est le fondateur de Mistral ? » :
  aucune fiche). Captures regardées : 360 px (clair, sombre) et 1440 px (clair, sombre), FR et EN. Correction faite
  après la première capture : l'adresse e-mail se coupait en « gmail.co / m » à 360 px ; elle a désormais sa ligne et se
  coupe après « @ ».

## Non vérifié

- Le comportement du vrai modèle sur ces questions (aucun endpoint ici) : à mesurer en direct après déploiement
  (« qui est Arthur Dubrou », « qui t'a créé ? », « c'est quoi Bird AI ? », « qui est le fondateur de Mistral ? »).
- Le nom de l'entreprise : le dossier de presse dit « Bird AI » (fiche, communiqué, page presse) mais aussi « Bird
  Models » (chapeau du communiqué, pied de page du site), et le prompt système et la persona disent « Bird Models ».
  La fiche suit le dossier de presse (« Bird AI ») et accepte « Bird Models » comme nom ; le choix d'un seul nom revient
  au propriétaire (puis alignement de `birds/sources/identity.py`, `docs/PERSONA.md`, des données d'identité).

## Relecture adverse (2 décembre 2026)

Faux déclenchements trouvés et corrigés (`birds/harness/about_intents.py`), ajoutés aux « non » du banc
(`scripts/bench_about.py`) :

- « qui a réalisé Bird ? » (le film de Clint Eastwood) ouvrait la fiche : « réalisé » sort des verbes de création, et
  « réalisé / dirigé / tourné … Bird » rejoint les autres « Bird » ;
- « écris un poème sur ton créateur », « raconte une histoire sur ton créateur », « invente une blague sur Bird AI »,
  « write a short story about your creator » : écriture créative, le texte de l'utilisateur, jamais la fiche ;
- « who made you a sandwich? », « who made you aware of this? » ;
- l'indice du routeur acceptait « tu es d'accord ? », « vous êtes disponible demain ? » et « where does this word come
  from? » (« tu es d… », « come from » n'importe où) : resserré à « tu viens / es d'où, de quelle … » et « you come
  from ».

Recherche en panne : la consigne de l'outil demande de dire qu'on n'a pas pu vérifier en ligne ; le filet de refus
élargi aurait renvoyé le modèle vers les mêmes moteurs. Après un `web_search` en échec dans le tour, une réponse qui
parle de recherche ou du web n'est plus renvoyée (`refusal.about_web`, test agent dans `tests/test_about.py`).

| Mesure | Avant relecture | Après |
|---|---|---|
| Banc des déclenchements, total | 9819/9819 | 9826/9826 |
| Famille `about` | 79/79 | 86/86 (42 oui, 44 non) |
| `about_cross` | 1119/1119 | 1119/1119 |
| pytest (sans `test_core.py`) | 1 échec préexistant | 5441 réussis, même échec préexistant (`test_quota_api`) |
