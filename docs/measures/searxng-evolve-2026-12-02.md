# SearXNG, secours gratuit utile — mesures du 02/12/2026 (soir)

Branche `searxng-evolve-2026-12-02`. Fork Railway `searxng-evolve` de l'environnement de production (services
`SearXNG` et `SearXNG-copy`, tous deux en `iad`), banc `scripts/searxng_bench.py` (40 requêtes actualité, faits,
personnes, entreprises de `bench/search_eval/queries.jsonl`, `format=json`, `safesearch=2`, une requête par seconde,
au plus 40 requêtes web par IP et par passe), 22 h 36-22 h 47 UTC. Pas de Google (ni CSE ni scraper), décision
« pense scalabilité ». Contexte : mesures prises quand Bird interrogeait l'API Brave d'abord ; depuis la décision du
propriétaire du même soir (« Brave doit rester secondaire »), SearXNG est de nouveau le **premier niveau** et Brave le
secours payant (`docs/SEARCH.md`) : la qualité mesurée ici porte donc sur la majorité des recherches.

## Recherche web (40 requêtes)

| Instance | Configuration | ok3 | good@5 | kw@5 | p50 / p90 (s) | Vides | OK pertinent / OK hors sujet / LOW | Moteurs qui ont répondu |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| US (`SearXNG`) | production du matin (image 2026.11.26, IPv4), `searxng-quality` | 32/40 | 15 | 7 | 0,39 / 3,02 | 8 | 12 / 4 / 16 | — |
| US | image **2026.12.1**, IPv4 | 36/40 | 13 | 7 | 0,49 / 0,91 | 4 | 11 / 5 / 20 | Bing 29, Yahoo 25 |
| US | image 2026.12.1, **IPv6 en sortie** | **40/40** | **31** | **40** | 0,69 / 1,04 | 0 | **40 / 0 / 0** | Bing, Yahoo (Wikipédia 4 délais) |
| copie (`SearXNG-copy`) | image 2026.12.1, IPv4 | 40/40 | 35 | 40 | 0,67 / 1,01 | 0 | 39 / 0 / 1 | Yahoo 40, Bing 23 |
| copie | image 2026.12.1, **IPv6 + Mwmbl (0,6) + Bing News** (retenu) | **40/40** | 31 | **40** | 0,71 / 1,15 | 0 | **40 / 0 / 0** | Bing 40, Yahoo 40, Mwmbl 33 |
| US | `engines=mwmbl` seul (index ouvert, sans Bing ni Yahoo) | 28/40 | 10 | 30 | 0,16 / 0,30 | 7 | 26 / 1 / 6 | Mwmbl |

- **IPv6 en sortie** (`ipv6EgressEnabled`) : sur l'instance US, dont l'IPv4 recevait l'index « empoisonné » de Yahoo,
  les réponses jugées bonnes et pertinentes passent de 11 à **40 sur 40**, good@5 de 13 à 31, kw@5 de 7 à 40, plus
  aucune réponse hors sujet. Vérifié dans les journaux réseau Railway (`network-flow`) : Yahoo et Wikipédia partent
  en IPv6 (`2600:1f18:…`, `2620:0:861:…`), Bing reste en IPv4 (QUIC). Sur la copie, dont l'IPv4 était déjà propre,
  l'effet est neutre à positif : Bing répond 40 fois sur 40 au lieu de 23, 40 réponses bonnes au lieu de 39 ; good@5
  35 → 31 (l'ordre Bing/Yahoo change, les mêmes domaines attendus manquent sur l'instance US en IPv6 sans Mwmbl :
  31 aussi, donc ce n'est pas Mwmbl).
- **Mwmbl** : seul, 28 réponses sur 40 en 0,16 s ; dans le défaut (poids 0,6), il répond sur 33 requêtes sans entrer
  dans le top 5 des 6 requêtes dont good@5 a changé : neutre sur la qualité, un index **indépendant** de
  Bing/Yahoo quand ils sont bloqués.
- **Image 2026.12.1** : p90 de 3,0 à 0,9 s (Wikidata était déjà hors du défaut), Bing News répond de nouveau (voir
  plus bas). Erreur sans effet dans les journaux : `filter_urls … 'MainResult' object has no attribute 'doi'`
  (rappel ignoré par SearXNG, résultats servis).
- **Une seule passe par configuration** (plafonds par IP) : les écarts de 1 à 4 sur good@5 sont dans le bruit d'une
  passe ; les écarts US IPv4 → IPv6 (11 → 40 bonnes) ne le sont pas.

## Actualité (15 requêtes, catégorie `news`, sans `time_range`)

| Instance | Moteurs | ok3 | Résultats datés | Datés des dernières 36 h, requêtes en français |
| --- | --- | --- | --- | --- |
| copie, IPv4 | défaut d'avant (Yahoo News, Wikinews) | 7/15 | 60/60 | — |
| copie, IPv4 | + Bing News | **15/15** | 60/169 | — |
| US, IPv6 | retenu (Bing News, Yahoo News, Wikinews) | — | 29/128 (FR) | **0** sur 12 requêtes FR |

- Bing News répond à toutes les requêtes depuis Railway avec l'image 2026.12.1 (au lieu d'une page vide le matin),
  avec des médias français, **mais sans date** (0 daté sur 112). Il est remis dans le défaut : ok3 de 7 à 15 sur 15
  pour une recherche `news`. Bird écarte les titres sans date (`SearxngBackend.news`, `tests/test_brief.py`) : ils
  ne passent jamais pour « du jour » et n'arrêtent pas la chaîne avant Brave News, qui est daté.
- Par moteur (FR) : Wikinews 36 résultats, tous datés, aucun de moins de 36 h ; Yahoo News 24, tous datés, 10 de
  moins de 36 h (requêtes anglaises seulement) ; Bing News 112, aucun daté. **Pas de gain en français daté** : le
  brief garde Brave News en premier pour la fraîcheur.
- Pistes non retenues : GDELT DOC 2.0 (ouvert, daté, sources françaises) demande 1 requête toutes les 5 s et le
  moteur générique `json_engine` de SearXNG ne lit pas de date ; à faire côté Bird si besoin, pas dans SearXNG.

## Conditions d'utilisation (moteurs candidats)

| Moteur | Conditions | Mesure / état | Décision |
| --- | --- | --- | --- |
| Mwmbl | projet ouvert à but non lucratif (AGPL), API publique documentée `api.mwmbl.org`, pas d'interdiction | 28/40 seul, 0,16 s | **ajouté** (poids 0,6) |
| Marginalia | API officielle (`api2.marginalia-search.com`), clé `public` « pour expérimenter », limite partagée ; clé dédiée gratuite sur demande | `QPM Limit Exceeded` avec la clé publique | non activé ; **à demander** (clé par courriel) puis `api_key` |
| Startpage | CGU : « use any robot, spider, search/retrieval application, or other automated device… to access, retrieve, copy, scrape » interdit ; CAPTCHA à preuve de travail | — | exclu |
| Mojeek | site et CGU injoignables depuis Railway ; API payante officielle ; CAPTCHA à preuve de travail sur le site | — | exclu (API payante à évaluer comme niveau sous licence) |
| Presearch | absent de l'image 2026.12.1 | — | — |
| Qwant / Qwant News | CGU interdisant le scraping (mesure du matin) | — | exclu |
| DuckDuckGo, Yep, Reuters | scraping (CAPTCHA pour DuckDuckGo) | — | exclus |
| Google (CSE, scraper, News), Seznam | décision « pas de Google », Seznam est du scraping | — | exclus |
| Bing, Yahoo, Bing News, Yahoo News | scraping, risque accepté provisoirement (échéance T1 2027, `docs/ROADMAP.md`) | voir tableaux | gardés |
| Wikipédia, Wikinews, Commons, Openverse | API ouvertes | — | gardés |

## Appliqué

- Branche : image `searxng/searxng:2026.12.1-21ec6283b`, Mwmbl (poids 0,6, délai 2 s) et Bing News dans le défaut,
  `tests/test_deploy.py` à jour. Fusion dans la branche déployée par l'agent principal.
- Production Railway : `ipv6EgressEnabled=true` sur `SearXNG` et `SearXNG-copy` (avant : `false` sur les deux),
  appliqué au prochain déploiement (la fusion de la branche).
- Variables Valkey : voir `docs/SEARCH.md` (« Redéployer SearXNG ») et le compte rendu.
