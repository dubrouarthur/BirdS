# SearXNG pour Bird (Railway)

Une instance SearXNG privée, réglée pour Bird et mesurée le 02/12/2026 (`docs/measures/search-2026-12-02.md`) :

- **moteurs qui répondent depuis une IP de cloud** : Bing, Yahoo, **Mwmbl** (index ouvert, API publique),
  Wikipédia, plus l'actualité (Bing News, Yahoo News, Wikinews) et les images libres (Openverse, Wikimedia Commons).
  Mesuré le 02/12/2026 au soir (`docs/measures/searxng-evolve-2026-12-02.md`) : avec l'**IPv6 en sortie**
  (`ipv6EgressEnabled` sur le service Railway), 40 réponses bonnes sur 40 au banc. DuckDuckGo
  (CAPTCHA jamais mis de côté), Mojeek et Startpage (CAPTCHA à preuve de travail ; les CGU de Startpage interdisent
  tout accès automatisé), Qwant (403, et ses CGU interdisent le scraping) et le scraper Brave (429) sont retirés ;
- le moteur officiel **`braveapi`** (API Brave sous licence) est présent mais **inactif** : Bird interroge déjà l'API
  Brave lui-même quand SearXNG est faible ; l'activer ici consommerait le crédit mensuel (environ 1 000 requêtes) en
  une semaine. Pour l'activer : `SEARXNG_BRAVEAPI=1` et `BRAVE_API_KEY` sur le service (`start.sh`) ;
- **JSON seulement** : pas de page HTML, pas d'autocomplétion, pas de proxy d'images ;
- `general.contact_url` est défini : sans lui, Wikipédia et Wikidata **ne se chargent pas** ;
- délais courts : 2,5 s par requête, 2 s pour Bing, Yahoo, Mwmbl, Bing News et Yahoo News, aucune nouvelle tentative (le moteur
  suivant vaut mieux que le même) ; Bird a son propre budget de 9 s pour toute la chaîne ;
- **pas de limiteur ni de Valkey** : l'instance est fermée par la **porte** (`deploy/searxng-gate`, Caddy), seul
  domaine public, qui exige l'en-tête `X-Bird-Search-Key` et ne laisse passer que `GET /search?format=json`,
  `/healthz` et `/stats/errors`. Elle ne journalise aucune requête.

Google n'est pas installé (`keep_only`) : il bloque les IP de cloud en quelques minutes. Scraper des moteurs
commerciaux est contraire à leurs CGU, **et c'est ce que fait ce jeu de moteurs avec Bing et Yahoo** : un risque
accepté provisoirement, avec une échéance (fin T1 2027, `docs/ROADMAP.md`, « Recherche sous licence » ; voir
`docs/DEPLOY_VERCEL.md` § 2 bis). Les sources sous licence (API Brave, Staan, Marginalia, API Mojeek) deviendront le
niveau principal, SearXNG un complément.

## Architecture

```
Vercel (Bird) ──HTTPS + X-Bird-Search-Key──▶ searxng-gate (Caddy, domaine public)
                                               │ réseau privé Railway (IPv6)
                                               ▼
                                             SearXNG (pas de domaine public)
```

Deux instances, chacune avec sa porte : `SearXNG` + `searxng-gate`, `SearXNG-copy` + `searxng-gate-copy`, dans deux
**régions différentes** (adresses IP de sortie différentes : un blocage sur l'une ne touche pas l'autre).

Côté Bird (variables Vercel) :

| Variable             | Valeur                                                               |
| -------------------- | -------------------------------------------------------------------- |
| `BIRD_SEARXNG_URL`   | URL publique de la porte de l'instance 1                             |
| `BIRD_SEARXNG_URL_2` | URL publique de la porte de l'instance 2 (`_3` pour une troisième)   |
| `BIRD_SEARXNG_KEY`   | la valeur de `BIRD_SEARCH_KEY`, **identique sur toutes les portes** (une seule clé côté Bird) |
| `BIRD_BRAVE_API_KEY` | le secours sous licence quand les instances sont faibles ou en panne |

Bird fait tourner l'instance de tête à chaque recherche, lance la seconde si la première n'a pas répondu en 1,5 s ou
répond mal (moteurs bloqués, peu de résultats, hors sujet), et fusionne les deux (RRF). Puis Brave, puis Wikipédia.
Détails : `docs/SEARCH.md`.

## Déployer une instance (Railway)

1. Service **SearXNG** : source GitHub, branche `main`, **Root Directory** `deploy/searxng`, et **Railway Config
   File** `/deploy/searxng/railway.json` — chemin absolu depuis la racine du dépôt : Railway ne cherche pas ce
   fichier dans le Root Directory. Il donne le builder Dockerfile, le healthcheck `/healthz` et le redémarrage ;
   vérifiez-les dans les réglages du service après le déploiement.
2. Variables du service SearXNG :

   | Variable            | Valeur                                                                     |
   | ------------------- | -------------------------------------------------------------------------- |
   | `SEARXNG_SECRET`    | obligatoire (`start.sh` refuse de démarrer sans) : une longue chaîne aléatoire, différente par instance (`openssl rand -hex 32`) |
   | `SEARXNG_BASE_URL`  | l'URL publique de la porte                                                 |
   | `SEARXNG_BRAVEAPI`  | facultatif : `1` pour activer le moteur `braveapi` (avec `BRAVE_API_KEY`)  |

   Dans les réglages réseau du service, activez **l'IPv6 en sortie** (`ipv6EgressEnabled`) : mesurée, elle sépare
   un Yahoo « empoisonné » (11 réponses bonnes sur 40) d'un Yahoo utile (40 sur 40).
   Supprimez `SEARXNG_REDIS_URL` et `SEARXNG_VALKEY_URL` s'ils existent (`settings.yml` n'utilise pas Valkey), ainsi
   que `UWSGI_WORKERS`, `UWSGI_THREADS` et `INSTANCE_NAME` (restes de l'image uWSGI, ignorés par Granian).
3. Service **searxng-gate** : même dépôt, Root Directory `deploy/searxng-gate`, Railway Config File
   `/deploy/searxng-gate/railway.json`, variables `BIRD_SEARCH_KEY` (`openssl rand -hex 24`, 24 caractères ou plus,
   **la même valeur pour toutes les portes**) et
   `SEARXNG_UPSTREAM=http://<nom-privé-du-service-searxng>.railway.internal:8080`. Générez son domaine public.
4. Vérifiez : `/healthz` de la porte répond `OK` ; une recherche avec la clé renvoie 200 ; sans clé, 403 ; `/` renvoie
   403. Dans les logs de démarrage de SearXNG : plus de « can't register engine », d'« AuthenticationError » ni de
   « limiter.toml ».
5. Retirez le domaine public du service SearXNG lui-même (il ne reste joignable que par la porte).

Pour la seconde instance, même chose dans une autre région (par exemple `europe-west4`), avec un `SEARXNG_SECRET`
distinct. Ordre complet de la bascule en production : `docs/SEARCH.md`, « Redéployer SearXNG ».

## Mettre à jour

L'image est figée sur une version datée (`FROM searxng/searxng:<date>-<hash>`). Pour monter de version : changez
l'étiquette, redéployez **une** instance, vérifiez `/healthz`, une recherche JSON et
`scripts/search_record.py` (taux de succès par moteur), puis la seconde. Les moteurs qui survivent dépendent de la
version (l'image imite Chrome avec curl_cffi) : notez les chiffres dans `docs/measures/`.

## Vérifié avant livraison

`tests/test_deploy.py` vérifie `settings.yml` (JSON seul, aucun moteur retiré, `contact_url`, aucun secret) et les
fichiers de la porte (clé exigée, seules les trois routes passent, aucun journal d'accès). Ni Docker ni Caddy ne
tournent dans le bac à sable de développement : le premier déploiement Railway sert de test d'intégration, avec les
vérifications de l'étape 4.
