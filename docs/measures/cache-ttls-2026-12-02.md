# Durées des caches, fraîcheur et purge — mesures du 2 décembre 2026

Conception : `docs/CACHES.md` § 2c, code `birds/harness/cachepolicy.py`. Banc : `scripts/cache_bench.py --ttl`
(les durées d'avant sont imposées par `BIRD_CACHE_TTL_<GENRE>`, ce qui vérifie au passage les variables
d'environnement). Règle : allonger une durée seulement si le banc montre un gain, sans toucher à l'exactitude.

## 1. Rejeu des outils sur 14 jours simulés (réponses amont enregistrées)

`.venv/bin/python scripts/cache_bench.py --ttl`

- Les appels d'outils des questions publiques du banc (météo Lyon et Lille, 100 USD en EUR, Unesco, Roubaix, jours
  fériés 2026, articles sodium-ion) aux proportions du banc hors ligne, 42 par jour pendant 14 jours, à des heures
  tirées entre 8 h et 22 h ; 588 appels. Vrais outils, vrai L1 / L2 / store en mémoire, horloge simulée ; amont =
  enregistrements de `birds/web/demo_data`. Vercel simulé : 4 instances, une instance sans requête depuis 15 min
  repart à froid (480 démarrages à froid sur 588).
- Le rejeu passe par les outils et non par `/api/chat` : la sélection d'outils par requête du serveur refuse les
  appels `lookup_entity` et `find_commune` du modèle scripté, si bien que le chemin de chat n'atteignait jamais
  Wikipédia ni l'API Géo (vrai aussi pour le banc hors ligne existant : ses « réponses identiques » sur ces deux
  questions comparent des erreurs « unknown tool »).
- Trois passes : aucun cache (`BIRD_CACHE_TTL_*=0`, référence), durées d'avant, durées nouvelles.

| Mesure | Aucun cache | Avant | Après |
|---|---|---|---|
| Requêtes amont (total) | 851 | 220 | **178** (−19 %) |
| — encyclopédie (Wikipédia, Wikidata) | 252 | 36 | **6** |
| — articles (OpenAlex, Crossref) | 56 | 11 | **2** |
| — communes et adresses | 266 | 6 | **3** |
| — jours fériés | 70 | 1 | 1 |
| — taux BCE | 14 | 14 | 14 |
| — météo (MET) | 193 | 152 | 152 |
| Taux de hit L1 + L2 (hôtes partagés) | 30,7 % | 92,6 % | **97,1 %** |
| Textes d'outil identiques à « aucun cache » | — | 588 / 588 | **588 / 588** |
| Widgets identiques à « aucun cache » | — | 588 / 588 | **588 / 588** |

Âge des entrées servies (heures, p50 / p95) — ce qu'une durée plus longue coûte en fraîcheur :

| Genre | Avant | Après |
|---|---|---|
| encyclopédie | 12,0 / 23,6 | 78,3 / 150,9 |
| articles | 13,3 / 21,6 | 78,7 / 151,6 |
| communes et adresses | 76,1 / 152,5 | 166,4 / 316,2 |
| jours fériés | 168,6 / 311,9 | 168,6 / 311,9 |

Les réponses enregistrées ne changent pas : l'égalité 588 / 588 prouve que le mécanisme (genres, époques, clés,
fraîcheur) ne change aucune réponse ; la fraîcheur réelle se lit dans les âges ci-dessus, à rapporter au rythme de
mise à jour de chaque source (§ 3).

## 2. Modèle de charge pour les genres sans enregistrement

Pas de réponse enregistrée pour la recherche web, les titres du brief, les cours, les itinéraires, les statistiques,
les images, l'eau, les marchés publics et l'annuaire des entreprises : un modèle au niveau du cache (14 jours,
requêtes Zipf 1,1 sur un nombre de clés distinctes, heures de veille). **La charge est une hypothèse**, pas une
mesure de prod (elle viendra des compteurs `caches.repeat_daily` après déploiement).

| Genre | Charge supposée (req/j, clés) | Durée avant → après | Taux de hit avant → après | Amont avant → après | Âge servi p50 |
|---|---|---|---|---|---|
| search | 300, 2 000 | 20 min → 6 h | 16,6 % → **47,1 %** | 3 504 → 2 221 | 0,2 h → 2,7 h |
| companies | 30, 400 | 1 j → 7 j | 39,8 % → **64,5 %** | 253 → 149 | 11 h → 76 h |
| statistics | 40, 150 | 1 j → 7 j | 50,0 % → **74,8 %** | 280 → 141 | 13 h → 77 h |
| images | 50, 500 | 7 j → 30 j | 68,6 % → **74,1 %** | 220 → 181 | 79 h → 147 h |
| news | 60, 12 | aucun → 15 min | 0 % → **16,8 %** | 840 → 699 | 0,1 h |
| quotes | 80, 40 | 5 min → 1 min | 5,0 % → 1,7 % | 1 064 → 1 101 | 0,01 h |
| routes | 30, 300 | 7 j → 1 j | 66,7 % → 42,6 % | 140 → 241 | 74 h → 10 h |
| water, tenders | — | inchangés | 38,2 %, 7,1 % | — | — |

## 3. Décision, genre par genre

- **Gardées plus longues (gain mesuré, exactitude préservée)** : encyclopédie 7 j (−83 % de requêtes Wikipédia),
  articles 7 j (−82 %), communes et adresses 30 j (−50 %), statistiques 7 j, entreprises 7 j, images et licences
  30 j, recherche web 6 h, titres du brief 15 min (nouveau). Garde-fous : une demande de données fraîches
  (« Régénérer », `recency=day` du modèle, ou les mots-filets « aujourd'hui », « actuellement », « dernières »,
  « latest »…) redemande la source pour l'encyclopédie, les articles, les entreprises, les statistiques, l'eau, les
  marchés publics et les cours, et limite la recherche web à 3 min ; la réponse fraîche réécrit le cache. Risque
  résiduel assumé : une page Wikipédia modifiée, une publication statistique mensuelle ou une radiation au registre
  peuvent être vues jusqu'à 7 jours plus tard par une question **sans** mot de fraîcheur. Si les compteurs de prod
  montrent un faible taux de répétition au-delà d'un jour, revenir à 1 j par `BIRD_CACHE_TTL_<GENRE>=1d`, sans code.
- **Raccourcies (choix d'exactitude du tableau convenu, pas de gain attendu)** : cours 1 min (au lieu de 5 et 15
  min : un cours crypto vieux de 5 min est faux), itinéraires 1 j (au lieu de 7 j : +72 % de requêtes IGN dans le
  modèle ; l'API autorise 21 j — à remonter par `BIRD_CACHE_TTL_ROUTES=7d` si le quota IGN devient un sujet).
- **Inchangées** : taux BCE (jusqu'à la publication suivante), eau 1 j, marchés publics 1 h, mémo jusqu'à minuit,
  « À propos de Bird » (livré avec le code, aucun cache). Jours fériés : « jusqu'au 1er janvier » au lieu de 30 j,
  même résultat dans le banc (1 requête) — gardé pour la règle, sans gain.
- **Météo : le tableau convenu (30 min, ou l'Expires amont s'il est plus court) n'est pas appliqué tel quel.** Les
  conditions de MET Norway interdisent de redemander une prévision avant son en-tête `Expires` : la durée reste
  l'Expires de MET (borné à 6 h), 30 min seulement sans Expires. La demande de fraîcheur ne change rien (MET ne
  publie rien de plus frais avant Expires).

## 4. Conditions des fournisseurs qui limitent le cache

- **MET Norway** : pas de nouvelle requête avant `Expires` ; requêtes conditionnelles (`If-Modified-Since`) ensuite.
- **Brave Search API** : le droit de stocker les résultats dépend de l'offre souscrite ; Bird ne les garde qu'en
  mémoire de l'instance (6 h au plus), jamais dans le store partagé. À vérifier sur l'offre en place.
- **Twelve Data** : flux sous licence ; jamais dans le store partagé (hors `SHARED_HOSTS`), 1 min en mémoire.
- **Nominatim (OSMF)** : la politique d'usage demande de garder les réponses ; une adresse, un point ou un trajet ne
  sont jamais partagés entre personnes (inchangé).
- **VIES** : jamais gardé. `Cache-Control: no-store` d'une source : jamais gardé.

## 5. Purge

- Console `/admin` → onglet « Caches » : « Vider » par genre ou « Vider tous les caches », boîte de confirmation
  (focus sur « Annuler »), phrase de résultat dans une zone `role=status` (« « Encyclopédie » vidé : 12 entrées en
  mémoire ici, 340 dans le stockage partagé. »), ligne de journal `cache_purge` sans clé ni requête.
- Captures regardées : 360 px et 1 440 px, clair et sombre, FR et EN, boîte de dialogue et résultat ; pas de
  défilement horizontal, focus rendu au bouton « Vider » après la purge. (Sur le serveur de démo, sans base,
  la rangée de statistiques en tête de console est vide : comportement existant.)
- Tests : `tests/test_cachepolicy.py` (23), `tests/js/admin.test.mjs` (+1) ; purge vérifiée entre deux instances
  sur un store commun (l'autre instance vide sa mémoire du genre après 30 s, l'autre genre reste), miroir disque,
  mémo, console (401 sans session, 403 sans en-tête, 400 confirmation fausse, 404 genre inconnu, ligne d'audit).

## 6. Non-régression

- `scripts/cache_bench.py --offline` : inchangé (38 → 7 requêtes amont, 50 / 50 réponses et widgets identiques,
  hit 86,3 %) ; commandes envoyées au store 208 → 227 (+19 : le compteur `tc:n:<genre>` écrit avec chaque entrée,
  dans le même appel).
- `scripts/trigger_bench.py` : 11 224 / 11 224.
- `ruff check birds tests scripts` : propre. `node --test tests/js/*.mjs` et `pytest -n 8` : voir le message de
  commit.

## 7. Pas encore mesuré

- Taux de répétition réel par genre au-delà d'un jour (décide si 7 j rapporte plus que 1 j en prod) : compteurs
  `cs:` et `caches.repeat_daily` après déploiement, avec la migration 0008 appliquée (pas encore en prod).
