# Une recherche qui tient la charge — 02/12/2026

Décision du propriétaire (02/12/2026) : « laisse tomber pour Google, pense scalabilité ». Pas de Google CSE ni de
scraping de Google ; des API sous licence et des moteurs qui ne bloquent ni n'empoisonnent les IP de centre de
données. La branche `searxng-quality-2026-12-02` (qui active CSE) n'est **pas** fusionnée ; seules ses mesures servent.

## Ce qui change

1. **Brave Search API devant** quand `BIRD_BRAVE_API_KEY` est posée : Brave → SearXNG (secours gratuit) → Tavily
   (second index sous licence, s'il a une clé) → Wikipédia. `BIRD_SEARCH_PRIMARY=searxng` remet l'ancien ordre sans
   redéployer de code. Les titres d'actualité gardent les sources gratuites d'abord (SearXNG, puis Brave News).
2. **Plafond mensuel** `BIRD_BRAVE_MONTHLY_CAP` (et `BIRD_TAVILY_MONTHLY_CAP`), compté par toutes les instances dans
   le magasin partagé (`spend:<fournisseur>:<AAAA-MM>`, `birds/harness/tools/search_spend.py`) ; au-delà, code
   `search_budget`, SearXNG puis Wikipédia répondent ; alerte dans `/admin` « Services appelés » dès 80 %.
3. **Une même recherche n'est jamais payée deux fois** : une recherche identique en cours est attendue (single
   flight par processus) ; un `alt_query` aux mêmes mots n'est pas cherché ; le cache existant reste devant.
4. **SearXNG** (`deploy/searxng/settings.yml`) : wikidata **retiré du défaut** (chargé, joignable par son nom) ;
   Bing et Yahoo **gardés** (voir plus bas) ; aucun moteur de scraping ajouté ; `braveapi` reste éteint (il ferait
   payer deux fois la même recherche).

## Pourquoi cet ordre (mesures réelles)

| Mesure | Source | Chiffre |
| --- | --- | --- |
| SearXNG US de production, 40 requêtes | `searxng-quality-2026-12-02.md` (branche) | 12 réponses utiles, **4 hors sujet jugées bonnes** (servies), 16 faibles, 8 vides ; p90 3,0 s (wikidata) |
| SearXNG Amsterdam | idem | ok3 16/40 (US : 32/40), Bing 0 résultat en fr-FR |
| `assess()` | idem | 93 % des « low_quality » sont vraiment du bruit : le contrôle est juste, c'est la source qui est mauvaise |
| Production, compteurs du 02/12 (`bird.quota_counters`, premier jour) | Supabase de Bird, lecture seule | 24 recherches hors cache ; Brave a répondu à 18 (**75 %**) ; SearXNG 28 ok / 17 vides (tentatives, haies comprises) ; 2 secours comptés |

Brave répondait donc déjà aux trois quarts des recherches, **après** l'attente de SearXNG. Le passer devant coûte
~1,33 × les requêtes Brave d'avant (100 % au lieu de 75 % des recherches hors cache), retire les réponses hors sujet
servies et l'attente, et réduit le scraping des moteurs commerciaux à ce que Brave ne couvre pas.

**Bing et Yahoo gardés dans le défaut de SearXNG** : la mesure ne montre pas qu'ils nuisent plus qu'ils n'aident.
Sur l'instance US, ils portent les 12 réponses utiles contre 4 hors sujet jugées bonnes, et les 24 autres sont
écartées par `assess()` ; sans eux, l'instance n'a plus aucun moteur web (il ne reste que Wikipédia). En secours
seulement, ils servent quand Brave est au plafond ou en panne. **Wikidata retiré** : c'est lui qui portait le p90 à
3 s (délais puis 429 sur 26 à 33 requêtes sur 40), pour aucun résultat web.

## Banc hors ligne avant / après (`scripts/search_eval.py`, 80 requêtes)

Avant = le code de `HEAD` (05e7032) ; après = cette branche ; le même monde simulé pour les deux
(`tests/support/search_sim.py`, nouveaux scénarios inclus). Fichiers : `search-scalable-2026-12-02-before.json`,
`-after.json`. Trois scénarios ajoutés : **poisoned** reproduit la mesure US du 02/12 (par requête, une graine
stable : 30 % utile, 10 % hors sujet qui reprend les mots de la requête, 40 % hors sujet, 20 % vide ; 20 % des
réponses à 3 s) ; **poisoned_brave429q** le même avec le quota mensuel de Brave épuisé (429) ; **poisoned_cap20**
le même avec `BIRD_BRAVE_MONTHLY_CAP=20` (un quart du banc). Nouvelle colonne **junk@5** : un site hors sujet dans
les 5 premiers. Appels = requêtes envoyées (Brave = requêtes facturées ; SearXNG = sx1 + sx2).

| Scénario | Répondu % | utile@5 % | junk@5 % | p50 / p95 (s) | Appels Brave | Appels SearXNG |
| --- | --- | --- | --- | --- | --- | --- |
| prod | 100 → 100 | 100 → 100 | 0 → 0 | 4,22 / 6,89 → **0,76** / 6,9 | 7 → 80 | 160 → 64 |
| healthy | 100 → 100 | 100 → 100 | 0 → 0 | 0,92 / 2,99 → 0,78 / 2,93 | 7 → 80 | 87 → 39 |
| captcha1 | 100 → 100 | 100 → 100 | 0 → 0 | 5,76 / 5,86 → **0,78** / 6,49 | 0 → 80 | 160 → 64 |
| both_down | 100 → 100 | 100 → 100 | 0 → 0 | 0,78 / 1,25 → 0,78 / 1,23 | 80 → 80 | 6 → 4 |
| down_brave401 | 100 → 100 | 35 → 35 | 0 → 0 | 0,46 / 0,55 → 0,46 / 0,5 | 3 → 3 | 6 → 6 |
| down_brave402 | 100 → 100 | 35 → 35 | 0 → 0 | 0,46 / 0,61 → 0,44 / 0,49 | 3 → 3 | 6 → 6 |
| down_brave429q | 100 → 100 | 35 → 35 | 0 → 0 | 0,45 / 0,51 → 0,46 / 0,51 | 3 → 3 | 6 → 6 |
| down_wiki500 | 100 → 100 | 35 → 35 | 0 → 0 | 0,79 / 1,3 → 0,77 / 0,92 | 3 → 3 | 6 → 6 |
| down_wikimaxlag | 100 → 100 | 35 → 35 | 0 → 0 | 0,46 / 0,81 → 0,45 / 0,67 | 3 → 3 | 6 → 6 |
| all_timeout | 0 → 0 | 0 → 0 | 0 → 0 | 0 / 9,05 → 0 / 9,04 | 6 → 3 | 6 → 12 |
| enterprise_hang | 0 → 0 | 0 → 0 | 0 → 0 | 0 / 0,09 → 0 / 0,08 | 3 → 3 | 6 → 6 |
| sx_hang_brave_slow | 100 → 100 | 100 → 100 | 0 → 0 | 2,09 / 2,56 → 2,08 / 2,58 | 80 → 80 | 6 → 8 |
| sx1_hang_sx2_weak | 100 → 100 | 100 → 100 | 0 → 0 | 1,42 / 5,3 → 0,77 / 5,7 | 80 → 80 | 86 → 37 |
| **poisoned** | 100 → 100 | **87,5 → 100** | **58,8 → 21,2** | 2,12 / 5,81 → **0,78 / 3,85** | 51 → 80 | 161 → 66 |
| poisoned_brave429q | 100 → 100 | 42,5 → 42,5 | 58,8 → 58,8 | 1,4 / 5,08 → 1,65 / 5,43 | 2 → 3 | 160 → 162 |
| poisoned_cap20 | 100 → 100 | 87,5 → 58,8 | 58,8 → 42,5 | 2,02 / 5,77 → 1,39 / 5,07 | **51 → 22** | 161 → 131 |

Lecture :

- **Le scénario qui ressemble à la production (poisoned)** : utile@5 de 87,5 à 100 %, sites hors sujet dans le top 5
  de 58,8 à 21,2 %, p50 de 2,1 à 0,8 s, p95 de 5,8 à 3,9 s, requêtes SearXNG divisées par 2,4 ; Brave passe de 51
  à 80 requêtes (× 1,57 sur ce banc, × 1,33 sur le trafic réel du 02/12 où Brave répondait déjà à 75 %).
- **Le plafond tient** (poisoned_cap20) : 22 requêtes Brave pour un plafond de 20 (dépassement de 2 = trois
  recherches en parallèle qui passent le contrôle ensemble, borne documentée) ; une ligne `search_spend` à 80 % et
  une à 100 % ; au-delà, SearXNG répond (utile@5 58,8 % au lieu de 87,5 % sans plafond : c'est le prix choisi par
  l'exploitant, et toujours mieux que 42,5 % quand Brave est coupé net).
- **Les pannes ne régressent pas** : mêmes taux de réponse et d'utilité sur les 13 scénarios d'avant ; les p95 de
  `captcha1` (5,9 → 6,5 s) et `sx1_hang_sx2_weak` (5,3 → 5,7 s) montent un peu : ce sont les requêtes où le Brave
  **simulé** ne rend que 2 pages (requêtes du banc à 2 domaines attendus), jugées faibles, donc complétées par le
  pool SearXNG en panne. Le vrai Brave rend jusqu'à 15 résultats (`count`) : à revérifier sur les compteurs réels
  (`brave:low_quality` n'existe pas encore dans `search_daily`, à suivre via `fallback`).
- Le reste de junk@5 (21,2 %) du scénario poisoned vient de ces mêmes réponses Brave simulées trop courtes,
  fusionnées avec SearXNG empoisonné.

Tests : `tests/test_search_spend.py` (23 : ordre, fixtures de chaque niveau, 402 / 429 mensuel / 401 → disjoncteur,
plafond, partage par le magasin, envoi à chaque requête (instances serverless), instance froide qui lit le total
avant de payer, magasin en panne, changement de mois, actualité gratuite d'abord, single flight réponse vide
comprise, console et santé). Les tests propres à SearXNG (pool, haies, fusions) gardent l'ancien ordre par
`BIRD_SEARCH_PRIMARY=searxng`.

## Modèle de coût

Prix publics relevés le 02/12/2026 (le tableau de bord de Brave n'est pas joignable depuis cette machine : à
revérifier sur `api-dashboard.search.brave.com/app/plans` avant de fixer le plafond) :

- **Brave Search API** : 5 $ les 1 000 requêtes, 5 $ de crédit offert chaque mois (~1 000 requêtes), 50 requêtes/s
  (les anciens plans démarraient à 3 $ les 1 000) — page de l'API `brave.com/search/api`, synthèses de prix 2026.
- **Tavily** : 0,008 $ le crédit à l'usage, 1 crédit par recherche `basic` (2 en `advanced`), 1 000 crédits offerts
  par mois, remise à zéro le 1er du mois — `docs.tavily.com/documentation/api-credits`.

Requêtes Brave / mois ≈ recherches par jour × 30 × (1 − taux de cache) (+ Brave News quand SearXNG n'a rien de
frais) ; `alt_query` n'en ajoute aucune.

| Trafic | Recherches / jour | Requêtes Brave / mois | Brave / mois | Tavily (même volume) |
| --- | --- | --- | --- | --- |
| aujourd'hui | ~25 hors cache | ~750 | **0 $** (crédit) | 0 $ (crédit) |
| 1 000 personnes actives × 2 | 2 000, 15 % de cache | ~51 000 | ~250 $ | ~400 $ |
| 10 000 personnes actives × 2 | 20 000, 15 % de cache | ~510 000 | ~2 550 $ | ~4 080 $ |

Soit ~0,5 centime par recherche, sans plafond par IP ni CAPTCHA, à 50 requêtes/s (~4 M par jour) : la charge se
paie, elle ne se bloque pas. Le cache (TTL relevé par une autre passe) fait baisser la ligne directement ; chaque
point de taux de cache vaut 1 % de la facture.

**Plafond conseillé** : `BIRD_BRAVE_MONTHLY_CAP = budget ÷ 0,005 $ + 1 000` (le crédit). Pour démarrer, **2 000**
(~5 $ au plus au-delà du crédit, l'alerte à 1 600 laisse ~2 semaines de marge au trafic actuel) ; à relever avec
l'audience.

## Ce que le propriétaire doit approuver en production (rien n'a été changé ici)

1. **Vercel**, Production et Preview : `BIRD_BRAVE_MONTHLY_CAP=2000` (ou le budget choisi). Rien d'autre n'est
   obligatoire : l'ordre « Brave d'abord » vient avec le code dès que `BIRD_BRAVE_API_KEY` existe (déjà le cas).
   Retour arrière immédiat : `BIRD_SEARCH_PRIMARY=searxng`.
2. Facultatif, plus tard : `BIRD_TAVILY_API_KEY` + `BIRD_TAVILY_MONTHLY_CAP` pour un second index sous licence.
3. **Railway** : redéployer `SearXNG` et `SearXNG-copy` avec le `settings.yml` de cette branche (wikidata hors du
   défaut), et **ramener `SearXNG-copy` aux États-Unis** (`iad`, comme `SearXNG`) ; ne pas activer `braveapi`.
   Supprimer `SEARXNG_REDIS_URL` / `SEARXNG_VALKEY_URL` (déjà listé dans `docs/SEARCH.md`).
4. Dans le tableau de bord de Brave, poser aussi une limite de dépense si le plan le propose (garde-fou côté
   fournisseur, en plus du plafond de Bird).
