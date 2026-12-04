# Pertinence de la chaîne de recherche — 04/12/2026

Production (askbird.io, 04/12/2026, 16:35 UTC) : « Star Academy audiences 2026 », fraîcheur « mois ». SearXNG 1 jugé
faible, SearXNG 2 jugé **bon** avec quatre pages hors sujet qui ne partageaient que « 2026 » avec la requête
(« Généalogie gratuite en ligne : les 4 meilleurs sites en 2026 »…) : la chaîne s'est arrêtée, Brave n'a jamais été
interrogé, Bird a répondu « Je n'ai pas trouvé… ». La même recherche relancée sans fenêtre : SearXNG et SearXNG 2
faibles, Brave bon. Les instances répondaient toutes en HTTP 200, sans CAPTCHA ni 429 : le défaut était le test de
qualité (un mot quelconque de la requête, l'année comprise), pas les instances.

## Changements

- `search_rank.quality` : le sujet se lit sur les **mots de contenu** (sans années, nombres ni mots génériques), sur les
  premiers résultats seulement (`top = n`) ; raison `off_topic_year_only`.
- Fusion : une fois une réponse bonne, les réponses faibles ne gardent que leurs résultats sur le sujet.
- Fenêtre de fraîcheur : SearXNG faible ou vide avec `time_range` → redemandé une fois sans, avant Brave, dans le
  budget (résultats signalés « plus anciens », trace « sans filtre de date »).
- Cache : une réponse dont aucun niveau n'est bon n'est plus gardée.
- Banc : scénarios `year_junk` (SearXNG ne répond que des pages qui partagent l'année ou un mot générique) et
  `year_junk_recency` (idem seulement avec `time_range`), requête `news-16` « Star Academy audiences 2026 » (81 requêtes).

## Mesures (`scripts/search_eval.py`, moteurs simulés, sans réseau, 81 requêtes)

Avant = `claude/loving-keller-wv69g2` (0d7613c) avec le nouveau banc ; après = `fix/search-searxng`.

| Scénario | use@5 avant | use@5 après | junk % avant | junk % après | Brave avant | Brave après |
|---|---|---|---|---|---|---|
| prod | 100,0 | 100,0 | 0,0 | 0,0 | 8 | 9 |
| healthy | 100,0 | 100,0 | 0,0 | 0,0 | 7 | 6 |
| poisoned | 87,7 | 87,7 | 59,3 | **30,9** | 52 | 52 |
| poisoned_cap20 | 61,7 | 61,7 | 58,0 | **44,4** | 20 | 20 |
| poisoned_brave429q | 42,0 | 42,0 | 59,3 | 59,3 | 2 | 1 |
| year_junk | 85,2 | **100,0** | 0,0 | 0,0 | 69 | 81 |
| prod (`--recency`) | 100,0 | 100,0 | 0,0 | 0,0 | 9 | 7 |
| year_junk_recency (`--recency`) | 88,9 | **100,0** | 0,0 | 0,0 | 17 | **8** |

`year_junk` : les 12 appels Brave de plus sont voulus (la pacotille n'arrête plus la chaîne ; Brave reste second).
`year_junk_recency` : SearXNG redemandé sans `time_range` répond lui-même, Brave passe de 17 à 8 appels. Fuite de
pages de moteur : 1,2 % → 0 % sur `year_junk`.

## Banc des déclenchements (`scripts/trigger_bench.py`)

16375/16375 avant → **16399/16399** après (+ `papers_veto` 20 cas : la recherche web « relance la recherche sur … »
n'ouvre plus la carte OpenAlex ; + 4 cas `grounding_footer` : liste de sources numérotée par le modèle).
