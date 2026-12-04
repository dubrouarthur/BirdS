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

## Relecture (04/12/2026, second passage)

Quatre défauts corrigés :

- **Liste « Sources » qui est la réponse** : une entrée numérotée n'est retirée comme référence que si c'est un titre
  court, sans chiffre autre qu'une année, qui nomme une source du tour (titre ou site). « ## Sources » sur le mix
  électrique (« 1. Le nucléaire a produit 65 % [1] ») ou « **Sources :** » sur la vitamine D restent intacts.
- **Jour / semaine** : SearXNG n'est plus redemandé sans `time_range` avant Brave (qui filtre par date) ; seulement
  pour mois et année, ou quand SearXNG est le dernier niveau.
- **Test de sujet trop strict** : les mots génériques qui font partie d'un nom (« Top 14 », « Fox News ») sont cherchés
  comme expression ; deux mots de contenu exigés seulement à partir de cinq (ou un dans le titre) ; la raison
  `off_topic_year_only` n'est donnée que si la requête a une année, un nombre ou un mot générique à partager.
- **find_papers** : « la recherche sur X », « articles de <Nom> », « publié sur », « research says » rouvrent la carte
  OpenAlex ; « relance / refais / fais une recherche » restent un veto ; `\bthèses?\b` (plus « photosynthèse »).
- Suites : « Partager les résultats en PDF », « Saisir les données dans un tableur », « Share the results as PDF »
  ne sont plus retirées (ces verbes seulement avec « vos / tes / your »).

Banc de recherche : les bonnes pages simulées ne répètent plus toutes la requête (à partir de la deuxième, un seul
mot-clé dans le titre, `tests/support/search_sim.py`). Avant = `fix/search-searxng` 0d47cc2, après = cette
relecture, même simulateur, 81 requêtes :

| Scénario | use@5 avant | use@5 après | junk % avant | junk % après | Brave avant | Brave après | fraîches % avant | fraîches % après |
|---|---|---|---|---|---|---|---|---|
| prod | 100,0 | 100,0 | 0,0 | 0,0 | 7 | 7 | 83,9 | 83,9 |
| healthy | 100,0 | 100,0 | 0,0 | 0,0 | 6 | 7 | 83,9 | 83,9 |
| poisoned | 87,7 | 87,7 | 30,9 | 30,9 | 52 | 52 | 79,6 | 81,5 |
| poisoned_cap20 | 61,7 | 61,7 | 44,4 | 44,4 | 20 | 20 | — | — |
| year_junk | 100,0 | 100,0 | 0,0 | 0,0 | 81 | 81 | 100,0 | 100,0 |
| prod (`--recency`) | 100,0 | 100,0 | 0,0 | 0,0 | 7 | 10 | 95,9 | 95,9 |
| year_junk_recency (`--recency`) | 100,0 | 100,0 | 0,0 | 0,0 | 6 | 15 | 75,0 | **87,9** |

`year_junk_recency` : les 9 appels Brave de plus sont les requêtes « jour / semaine » ; la part de résultats datés
passe de 75,0 à 87,9 %. `captcha1` dépend du disjoncteur et de la charge de la machine (43 à 80 appels Brave d'un
passage à l'autre, avant comme après) : non comparable. Latence simulée p50 / p95 `prod` : 4,37 / 7,11 s →
4,51 / 7,36 s (bruit de charge), `year_junk_recency --recency` : 1,96 / 4,33 s → 1,59 / 4,10 s.

Banc des déclenchements : **16414/16414** (+ 7 `papers_veto` oui, + 5 non ; + 3 `grounding_footer` non).
