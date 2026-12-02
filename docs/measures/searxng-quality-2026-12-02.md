# Qualité de SearXNG — mesures du 02/12/2026

Branche `searxng-quality-2026-12-02`. Avant = les deux instances de production (`settings.yml` de `main` : Bing 1,2,
Yahoo 0,9, Wikipédia, Wikidata) ; après = la même image (`searxng/searxng:2026.11.26-b5605b8f2`) déployée depuis la
branche sur un fork Railway de l'environnement de production (mêmes services, mêmes régions : US `iad` et Amsterdam
`europe-west4`). Les quatre jeux ont tourné en même temps depuis le sandbox du fork, entre 20 h 45 et 21 h 10 UTC.

## Méthode

- `scripts/searxng_bench.py` (bibliothèque standard seulement, il tourne dans le sandbox d'un fork) : les **40
  requêtes** actualité (15), faits (10), personnes (8) et entreprises (7) de `bench/search_eval/queries.jsonl` (34 en
  français, 6 en anglais), envoyées comme Bird les envoie : `format=json`, `safesearch=2`, `language` fr-FR ou en-US,
  sans `time_range`, une requête par seconde.
- **ok3** : au moins 3 résultats. **good@5** : un domaine attendu dans le top 5. **kw@5** : un mot-clé attendu dans
  un titre ou un extrait du top 5. **Verdict** : la réponse rejouée dans `search_rank.quality()` (la fonction de
  `assess()`), OK ou LOW, croisée avec la pertinence (pertinent = good@5 ou kw@5, sinon « junk »).
- **Limite** : un seul passage par configuration (les plafonds par IP de Google CSE et de Seznam interdisent de
  répéter, voir plus bas). Sur l'instance d'Amsterdam du fork, Google CSE était déjà en 429 au début (l'IP avait servi
  au diagnostic une heure plus tôt) : ses chiffres sont ceux du **mode dégradé**.

## Recherche web : avant / après

| Instance | Configuration | ok3 | good@5 | kw@5 | p50 / p90 (s) | Vides | OK pertinent / OK junk / LOW | En panne |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| US | **avant** (production) | 32/40 | 15 | 7 | 0,39 / 3,02 | 8 | 12 / 4 / 16 | wikidata 26/40 |
| AMS | **avant** (production) | 16/40 | 8 | 7 | 0,48 / 3,11 | 24 | 8 / 2 / 6 | wikidata 33/40 |
| US | après, 1er essai : CSE + Seznam + Bing + Yahoo par défaut | 40/40 | 37 | 40 | 1,60 / 2,21 | 0 | 40 / 0 / 0 | aucun |
| US | **après, retenu** : CSE 1,5 + Bing 0,5 + Yahoo 0,3 par défaut | **40/40** | **38** | **40** | **0,40 / 0,68** | 0 | **39 / 0 / 1** | CSE 1/40 (429 à la 85e requête de l'IP) |
| AMS | après, 1er essai, CSE en 429 (mode dégradé) | 40/40 | 20 | 37 | 0,98 / 1,35 | 0 | 33 / 1 / 6 | CSE 38/40 |
| AMS | après, secours de Bird : `engines=seznam,bing` | 40/40 | 16 | 37 | 0,94 / 1,15 | 0 | 36 / 1 / 3 | aucun |

- **US** : good@5 de 15 à 38 sur 40, kw@5 de 7 à 40, p90 de 3,0 à 0,7 s, et `assess()` juge bonnes 39 réponses sur 40
  au lieu de 16 (dont 4 hors sujet) : le second essai SearXNG et Brave ne sont plus appelés que sur 1 requête.
- **Amsterdam, même sans CSE** : ok3 de 16 à 40, good@5 de 8 à 16-20, réponses jugées bonnes de 10 à 34-37.
- **Seznam hors du défaut** : dans le défaut, il fait monter le p50 de 0,4 à 1,6 s, au-delà du délai de hedge du pool
  (1,5 s) ; presque chaque recherche aurait aussi interrogé la seconde instance et doublé la consommation de CSE. Pour
  un good@5 de 37 contre 38 sans lui. Il reste chargé et Bird le nomme en secours.
- **Wikidata retiré** : c'est lui qui portait le p90 à 3 s (délais puis 429 sur 26-33 requêtes sur 40).

## Plafonds par IP (mesurés pendant le banc)

| Moteur | Plafond observé | Ensuite |
| --- | --- | --- |
| Google CSE | 429 vers la 85e requête en ~20 min (US) ; l'IP d'Amsterdam était encore en 429 plus d'une heure après le diagnostic (~120 requêtes) | SearXNG le suspend 300 s ; Bird passe aux secours (Seznam, Bing) |
| Seznam | 429 après ~84 requêtes en ~15 min (Amsterdam) | idem |

Le trafic réel de Bird vu dans les journaux HTTP de la production est de quelques dizaines de recherches par heure
(hors bancs) : loin de ces plafonds. **Un banc ne doit pas dépasser 40 requêtes par instance et par passe**, ni
tourner deux fois de suite sur la même IP.

## Actualité (15 requêtes, catégorie `news`, sans `time_range`)

| Instance | ok3 | Résultats datés | Datés des dernières 36 h |
| --- | --- | --- | --- |
| production US / AMS (Yahoo News, Wikinews) | 7/15 | 59/60 | — |
| fork US / AMS (+ Bing News) | 15/15 | 60/170 | 2 requêtes sur 15 (les 2 en anglais) ; 0 en français |

- Avec `time_range=day` : 0 résultat partout (Bing News : « erreur d'analyse », Yahoo News sauté). Bird n'envoie
  plus `time_range` pour l'actualité, en français non plus.
- Bing News renvoie des médias français (Le Figaro, 20 Minutes, Nice-Matin, CNews) mais **sans date**, et les dates
  de Yahoo News et de Wikinews sont surtout anciennes (2011-2025). Bird ne présente jamais un titre non daté comme
  du jour : en français, le brief passe encore à Brave News dans la plupart des cas. **Pas de gain mesuré en
  français** sur ce point. Pistes : Qwant News (12/15, 100 % daté, médias français) si ses conditions le permettent
  (décision produit), ou une date lue dans la page de l'article.

## Côté Bird (tests : `tests/test_search_outage.py`, `tests/test_brief.py`, `tests/test_deploy.py`)

- `FALLBACK_ENGINES` : `bing, yahoo, wikipedia` → `google cse, seznam, bing`. Avant, le secours reposait la question
  au même index empoisonné (Bing, puis Yahoo qui le sert) et à Wikipédia, qui ne renvoie jamais de résultat web.
- Nouveau : une réponse **faible avec un moteur en panne** (CSE suspendu, il ne reste que Bing et Yahoo hors sujet)
  fait demander les moteurs de secours encore actifs (`engines=seznam,bing`) avant l'instance suivante ou Brave.
  Effet mesuré sur l'instance dégradée : 34 → 37 réponses jugées bonnes sur 40 (ligne « secours de Bird »).
- Ce second essai n'a lieu que si la première réponse est arrivée dans la fenêtre de hedge du pool (1,5 s) : une
  instance lente a déjà fait interroger la suivante, sa réponse faible sert plus tout de suite.
- Banc simulé `scripts/search_eval.py` (80 requêtes, logique de Bird seule) : inchangé à la variance près
  (answered 100 %, useful@5 100 % sur les scénarios SearXNG ; « captcha1 » p50 5,78-5,82 s avant, 5,75-5,79 s
  après, sur deux passes isolées chacun ; « healthy » p50 0,88 → 0,96 s, dans le bruit de ± 0,3 s).
- `news()` : plus de `time_range` (français compris) ; fraîcheur par la date de chaque résultat (36 h).
- `assess()` / `MIN_COVERAGE` inchangés : le rejeu du diagnostic montrait ses LOW justes à 93 %.

## Contre-mesure de relecture (21 h 15-21 h 20 UTC, nouveau fork du commit 3358a13)

Les 20 premières requêtes du banc (actualité 15, faits 5), `--spare` pour rejouer le second essai de Bird, une
passe par instance. **Google CSE était en 429 sur les deux IP du fork dès la première requête** (l'IP US avait servi
au banc vers 21 h : le blocage dure bien plus que les 300 s de suspension de SearXNG). Ces chiffres sont donc ceux du
**mode dégradé**, à comparer à la production mesurée au même moment sur les mêmes requêtes :

| Instance | Configuration | ok3 | good@5 | kw@5 | p50 / p90 (s) | Bonnes (dont hors sujet) |
| --- | --- | --- | --- | --- | --- | --- |
| US | production (secours `bing,yahoo,wikipedia`) | 19/20 | 6 | 3 | 0,79 / 3,23 | 10 (5) |
| US | branche, CSE en 429, défaut seul | 16/20 | 4 | 3 | 0,52 / 0,94 | 7 (3) |
| US | branche, CSE en 429, + secours de Bird | 18/20 | 6 | 9 | 0,56 / 2,58 | 15 (4) |
| AMS | production | 11/20 | 4 | 2 | 0,85 / 3,13 | 6 (2) |
| AMS | branche, CSE en 429, + secours de Bird | 20/20 | 6 | 15 | 1,55 / 2,77 | 20 (3) |

- Le chiffre-phare (good@5 38/40) **dépend de CSE** : sans lui, good@5 reste au niveau d'avant ; le gain vient de
  Seznam par le secours de Bird (kw@5 et réponses jugées bonnes en hausse, plus de vides à Amsterdam).
- `engines=seznam` atteint bien le moteur désactivé par défaut (vérifié sur le fork : 10 résultats ; un délai
  dépassé sur la première requête).
- `/config` de l'instance : `google cse`, `bing`, `yahoo` gèrent safesearch ; **`seznam`, `bing news`, `yahoo news`
  et `wikipedia` non** : leurs résultats ne passent que par le filtre adulte de Bird (`safety.clean_results`).
- **Conditions d'utilisation (décision du propriétaire, avant fusion)** : Google CSE (page du Programmable Search
  Element interrogée hors de son widget) et Seznam sont du scraping, comme Bing et Yahoo déjà en production.

## Ce qui reste à faire en production (non fait ici)

1. Fusionner la branche dans la branche que déploient les services `SearXNG` et `SearXNG-copy`
   (`ccr-f7b26c02-9v78gg` aujourd'hui) : nouveaux moteurs, Bird et SearXNG ensemble.
2. **`SearXNG-copy` : revenir en US** (`multiRegionConfig` : la région `iad` de `SearXNG`), ou rester en
   Europe pour avoir une seconde IP de sortie pour CSE (CSE et Seznam ne dépendent pas de la région ; Bing, oui :
   0 résultat en fr-FR depuis Amsterdam).
3. Supprimer les variables `SEARXNG_REDIS_URL` et `SEARXNG_VALKEY_URL` des deux services (erreur Valkey à chaque
   démarrage, `valkey.url: false`).
4. `ipv6EgressEnabled` (faux sur les deux services) : non mesuré ; à essayer sur `SearXNG-copy` seulement, puis
   `scripts/searxng_bench.py` depuis un fork.
5. Après le déploiement : une passe de `scripts/searxng_bench.py --spare "google cse,seznam,bing"` sur chaque instance
   (une seule, plafond CSE), chiffres à ajouter ici.
