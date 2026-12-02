# Recherche web, passe 2 — mesures avant / après (02/12/2026)

Fraîcheur, classement, lecture des pages, citations et résilience de `web_search` / `read_page`. Tout est mesuré
**hors ligne**, sur le vrai code (chaîne `make_search`, `FallbackSearch`, `SearxngBackend`, `web_search`,
`read_page`, `citations`) et des réponses simulées (`httpx.MockTransport`, monde simulé de `scripts/search_eval.py`) :
le bac à sable n'atteint ni le web public ni le modèle hébergé, **aucun chiffre n'est un résultat en direct**.

« Avant » = l'arbre de `claude/loving-keller-wv69g2` (2c2db1d) ; « après » = cette passe. Mêmes scripts, mêmes
entrées.

## 1. Sondes fixes, une par constat (31)

Une sonde reproduit chaque constat de l'audit (même scénario, mêmes entrées), sur les deux arbres. Les familles de
phrases de F3, F19, F22 et F23 ont été écrites pour cette passe (elles sont aussi dans le banc des déclenchements,
§ 3) : leur score « avant » mesure le code d'avant sur ces mêmes phrases.

| # | Constat | Avant | Après |
| --- | --- | --- | --- |
| F1 | recherche « du jour » servie par Wikipédia signalée « non actualisé » | non | oui |
| F2 | fenêtre vide élargie avant « rien trouvé » | non | oui |
| F3 | indice de fraîcheur juste (17 phrases fixes) | 5/17 | 17/17 |
| F4 | année demandée absente des résultats → réponse faible | non | oui |
| F5 | `alt_query` anglaise envoyée en anglais | non | oui |
| F6 | page d'accueil officielle classée 1ʳᵉ conservée (`caf.fr/`) | non | oui |
| F7 | résultats après le cap par site (sur 5 demandés) | 3 | 5 |
| F8 | variantes mobile / AMP / suivi fusionnées | 0/9 | 9/9 |
| F9 | pages officielles dans le top 2 (« passeport ») | 0 | 2 |
| F10 | sous-domaines d'un même éditeur plafonnés (pap.fr gardé) | non | oui |
| F11 | copie fusionnée : vrai titre et URL propre | non | oui |
| F12 | requête sans correspondance : part du budget rendue | 0 % (titre seul) | 100 % |
| F13 | URL collée : la réponse survit à la coupe de l'agent | non | oui |
| F14 | ligne de tableau retrouvée (avec son en-tête) | non | oui |
| F15 | page de consentement refusée, jamais citée | non | oui |
| F16 | page sans métadonnée : aucune date devinée | non | oui |
| F17 | PDF servis en type générique lus | 0/4 | 4/4 |
| F18 | `<meta refresh>` suivi | non | oui |
| F19 | deux sources qui divergent gardent leurs marques | 0/3 | 3/3 |
| F20 | mémo du tour construit après la vérification des citations | non | oui |
| F21 | extrait d'une recherche antérieure / 7ᵉ résultat crédités | 0/2 | 2/2 |
| F22 | marques groupées / note « [^1] » affichées propres | 0/3 | 3/3 |
| F23 | listes de références FR/EN retirées | 0/6 | 6/6 |
| F24 | année fausse : la marque tombe | non | oui |
| F25 | carte de source datée par la page lue | non | oui |
| F26 | page en échec puis page lue : pas de fiche « Réessayer » | non | oui |
| F27 | refus de page avec une phrase française dans l'étape | 0/4 | 4/4 |
| F28 | recherche vide : statut neutre, pas de consigne affichée | non | oui |
| F29 | tous les moteurs en panne : fiche « Réessayer » avec le délai | non | oui |
| F30 | instance dégradée : retour aux moteurs par défaut | non | oui |
| F31 | `alt_query` vers une instance mise de côté (0 attendu) | 4 requêtes | 0 |

## 2. Banc de recherche (`scripts/search_eval.py`, 80 requêtes, 13 scénarios de panne)

Aucune régression : réponse, useful@5 et fuites identiques dans tous les scénarios. Le scénario `captcha1` (une
instance SearXNG sous CAPTCHA) appelle moins les secours, parce que le cap par site passe maintenant avant la coupe
(plus de réponses jugées bonnes dès SearXNG) :

| Scénario | ans % | useful@5 | domaines top 5 | p95 (s) | appels Brave | appels Wikipédia |
| --- | --- | --- | --- | --- | --- | --- |
| prod | 100 → 100 | 100 → 100 | 3,5 → 3,5 | 6,95 → 6,91 | 7 → 7 | 7 → 7 |
| healthy | 100 → 100 | 100 → 100 | 3,5 → 3,5 | 2,89 → 2,99 | 7 → 7 | 7 → 7 |
| captcha1 | 100 → 100 | 100 → 100 | 4,36 → 4,40 | 6,68 → 5,94 | 6 → 1 | 4 → 0 |
| both_down | 100 → 100 | 100 → 100 | 2,74 → 2,74 | 1,26 → 1,26 | 80 → 80 | 32 → 32 |
| down_brave401 | 100 → 100 | 35 → 35 | 1 → 1 | 0,56 → 0,67 | 3 → 3 | 80 → 80 |
| all_timeout | 0 → 0 | 0 → 0 | — | 9,07 → 9,05 | 6 → 6 | 7 → 7 |
| sx1_hang_sx2_weak | 100 → 100 | 100 → 100 | 2,74 → 2,74 | 5,36 → 5,34 | 80 → 80 | 32 → 32 |

(Les autres scénarios sont identiques à 0,3 s près ; latences simulées, bruit de quelques centièmes.) Le monde
simulé n'a ni forum ni page officielle concurrente : l'a priori sur la source n'y change rien ; il est mesuré par la
sonde F9.

## 3. Banc des déclenchements (`scripts/trigger_bench.py`)

8494/8494 → **8530/8530**. Toutes les familles existantes inchangées ; ajouts : `grounding_footer` 11 → 19 cas
(listes anglaises et autres en-têtes français), `search_recency` 17/17 (nouvelle : l'indice de fraîcheur lit le sujet
de la recherche), `grounding_cites` 11/11 (nouvelle : marques vérifiées proposition par proposition, groupées,
années).

## 4. Banc de lecture (`scripts/read_eval.py`, 25 pages)

Identique avant / après : texte 22/22, phrase attendue 22/22, mojibake 0/25, PDF 5/5, refus explicites 3/3,
**date trouvée 5/5** (la date tirée des métadonnées seules, `extensive=False`, garde toutes les dates réelles),
titre 16/16.

## 5. Tests

`pytest -q -n 8 --ignore=tests/test_core.py` : 5251 passés, 2 échecs connus du bac à sable / de charge
(`test_quota_api::test_never_on_the_endpoint_of_the_user`, connu ; `test_canvas_media::
test_resolve_searches_in_parallel_and_shares_one_picture_per_query`, test de temps, passe seul 3/3). Nouveaux :
`tests/test_search_pass2.py` (52) et `tests/test_answers_pass2.py` (30). `ruff check` propre, `node --test` 337/337.

## Captures

Étapes et fiche sous la réponse (recherche vide au tiret neutre, recherche du jour « encyclopédie, non actualisé »,
page refusée en une ligne calme, fiche « La recherche web est momentanément indisponible : réessayez dans ~2 min »),
360 px et 1440 px, clair et sombre, regardées ; aucune requête vers un tiers.
