# Accès Wikipédia résilient — mesure du 29/11/2026

Retour utilisateur : « wikipedia renvoie toujours du 403 ». Mesuré depuis une adresse IP de cloud partagée (celle de
l'environnement de développement, comparable à une sortie Vercel).

## Ce que répond Wikimedia (sondes curl, 29/11/2026)

| User-Agent                                                                                                | `w/api.php` | `api/rest_v1/page/summary` |
| --------------------------------------------------------------------------------------------------------- | ----------- | -------------------------- |
| `python-httpx/0.28.1` (générique)                                                                         | **403**     | **403**                    |
| `BirdAssistant/0.3 (bot; small work assistant) httpx` (sans contact, l'UA par défaut avant ce changement) | 429         | 429                        |
| le même avec l'URL de contact                                                                             | 429         | 200                        |

Les 429 portent un `Retry-After` qui décroît (38, puis 9, 8, 5, 2 s) : une fenêtre glissante par IP et par User-Agent
(`vary: User-Agent`). Pendant la mesure, l'API Action et les API REST étaient souvent limitées en même temps.

## Banc : 20 recherches espacées de 3 s

`WikipediaBackend.search(q, 5)`, 20 requêtes fixes (Airbus, Tour Eiffel, Marie Curie, photosynthèse, Lyon,
Révolution française, TGV, Victor Hugo, Mont Blanc, Bordeaux, Napoléon, Loire, Camembert, Jules Verne, Ariane 6,
Sorbonne, Mistral, Toulouse, Molière, Pyrénées), sans `BIRD_SEARCH_CONTACT` (la configuration de prod). « Avant » :
le module de `HEAD` (a00934f) ; « après » : ce changement. Les séries alternent avant/après, 45 à 60 s de pause entre
deux séries.

| Série     | Avant (succès / 20) | Après (succès / 20) |
| --------- | ------------------- | ------------------- |
| 1         | 2                   | 10                  |
| 2         | 2                   | 5                   |
| 3         | 5                   | 5                   |
| **Total** | **9 / 60 (15 %)**   | **20 / 60 (33 %)**  |

- Les échecs « après » renvoient tous le code stable `wikipedia_rate_limited` (traduit : « Wikipédia limite les
  requêtes, réessayez dans une minute »).
- Après, une API qui a demandé une pause (`Retry-After` > 3 s) n'est plus sollicitée avant la fin de cette pause :
  les échecs sont immédiats (0,0 s) et n'envoient **aucune** requête, alors qu'avant chaque recherche refrappait.
- Dans ces trois séries, aucune réussite n'est venue de l'API REST de secours : les deux API étaient limitées
  ensemble. Le repli croisé reste utile quand elles sont limitées séparément (mesuré le même jour : Action 429 et REST 200
  avec le même UA).
- Le gain vient surtout de l'User-Agent avec contact, désormais envoyé même sans `BIRD_SEARCH_CONTACT`.
- Fiches d'entité (`lookup_entity`, résumé REST, puis Action, puis Enterprise) en direct après le banc : 3 sur 3
  (Airbus, Tour Eiffel, Marie Curie), source « Wikipédia », licence CC BY-SA 4.0.

## Ce qui lèverait la limite

Depuis une IP partagée, la limite anonyme reste le goulet. Deux options, désactivées tant que leurs variables ne sont
pas définies :

- `BIRD_WIKIMEDIA_ENTERPRISE_USER` / `_PASSWORD` (ou `_TOKEN`) : l'API On-demand de Wikimedia Enterprise (compte
  gratuit, 50 000 consultations par mois) est essayée après l'API Action et l'API REST. Elle répond ici (401 sans
  jeton) ; n'ayant pas de compte, je ne l'ai testée qu'avec un transport simulé.
- `BIRD_KIWIX_URL` : une copie hébergée (`deploy/kiwix/`), sans limite de débit, interrogée avant Wikipédia.

Le banc des déclenchements (`scripts/trigger_bench.py`) reste à 2794/2794.
