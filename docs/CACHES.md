# Caches des questions répétées

Beaucoup de personnes posent la même question le même jour (« météo Paris », « 100 dollars en euros », « qui est
Marie Curie »). Sur Vercel, chaque instance a sa propre mémoire et repart à vide à chaque démarrage à froid : le
cache du processus (`geo.POLICY`) sert rarement une deuxième personne. Trois briques, de la plus sûre à la moins
sûre, toutes derrière un drapeau, toutes inactives pour Bird local et le mode sécurisé.

Mesures : `docs/measures/caches-2026-12-02.md` (banc `scripts/cache_bench.py`).

## 1. Mesurer sans garder les questions (`birds/web/repeat_stats.py`)

- Question normalisée (NFKC, minuscules, accents et ponctuation ôtés, espaces fusionnés, 500 caractères), puis
  seulement son HMAC sous un sel du jour `HMAC(clé de signature, "rep|" + jour)`. Le sel d'un jour passé n'est jamais
  gardé : deux jours ne peuvent pas être reliés, rien n'est relisible sans la clé du serveur.
- Par question du jour : `rq:<j>:<h>` (combien de fois), `rp:<j>:<HMAC(personne|h)>` (combien de fois par la même
  personne : empreinte de quota du jour, ou compte haché), `rk:<j>:<h>` (personnes distinctes). Expirent à J+2.
- Agrégats lisibles, 8 jours : `rs:<j>:{first,repeat,self_repeat,eligible,eligible_repeat}` et la répartition
  `rs:<j>:n{2,3_5,6_20,21p}` ; arguments d'outils publics `ts:<j>:<outil>:{first,repeat}` ; compteurs des couches de
  cache `cs:<j>:<couche>:<hôte>:<événement>`.
- Compteurs seulement (INCRBY, EXPIREAT, GET) : le store du quota suffit (Supabase `bird_quota` ou Upstash), sans
  migration. Envoi au plus une fois par minute dans un thread ; un store en panne n'arrête rien.
- Lecture : `GET /api/health/full` → `caches.repeat_daily` (taux de répétition, part due à la même personne, accord
  du mémo en shadow).

## 2a. Niveau partagé des réponses d'API publiques (`birds/harness/toolcache.py`)

- **Où** : sous `geo.POLICY` (niveau HTTP), jamais sur le texte d'un outil. L'outil se réexécute sur un hit : widgets,
  URL d'images signées, « il y a x min » et langue sont refaits ; `guard.redact`, `scan_injection` et
  `wrap_untrusted` restent appliqués. Tous les appelants en profitent sans changement (open data, géocodeurs,
  météo MET, recherche Wikipédia, taux BCE, brief).
- **Quoi** : liste fermée `SHARED_HOSTS` ; jamais une réponse vide ou en échec (pas d'oracle « quelqu'un a cherché
  X »), jamais `no-store`, jamais VIES (`/taxation_customs/`), jamais recherche-entreprises, jamais un appel fait
  dans `toolcache.private()` (le brief localisé par « Utiliser ma position », les lieux d'un type cherchés autour
  de la position partagée, `places.home_centre`), jamais un lieu de la personne :
  adresse postale (numéro ou code postal dans la requête d'un géocodeur), recherche autour d'un point (`lat`/`lon`,
  `viewbox`…), géocodage inverse, itinéraire (`/navigation/`). Seule la prévision MET (point d'une ville géocodée)
  est partagée par coordonnées.
- **Clés** : `tc:v1:<epoch>:<genre>.<époque du genre>:<HMAC(clé serveur, requête normalisée)>` (voir « Durées et
  purge » ci-dessous) ; la casse et les espaces des paramètres de nom
  (`q`, `srsearch`, `search`, `name`, `nom`) sont repliés pour Wikipédia, Nominatim, Photon et geo.api seulement.
- **Valeurs** : zlib + base64 + HMAC d'intégrité (une valeur altérée dans le store est refusée) ; au-delà de 256 Ko
  compressés, L1 seulement.
- **Temps** : 150 ms au plus par lecture, pause de 60 s après une panne ; écritures en arrière-plan. TTL = celui de
  la source (L1 et L2 expirent au même instant) ; taux BCE gardés jusqu'à la prochaine publication (16:05
  Europe/Berlin un jour ouvré TARGET, entre 5 min et 24 h), sauf dans les deux heures qui suivent 16:05 (la BCE
  publie parfois en retard) : 15 min au plus, pour ne jamais garder une journée les taux de la veille.
- **Store** : Upstash d'abord (`KV_REST_API_URL` / `KV_REST_API_TOKEN`), sinon Supabase avec la migration
  `0008_bird_cache.sql` (`public.bird_cache`, table `bird.kv_cache`, RLS sans policy, exécution réservée à
  `service_role`). Jamais avec une clé de signature éphémère (les clés différeraient d'une instance à l'autre).

## 2b. Mémo exact des appels au modèle (`birds/harness/answer_cache.py`)

Pas un cache de réponses à des questions (rejeté : données périmées, widgets rejoués, décision du modèle figée) :
une enveloppe autour de l'unique client du modèle hébergé, qui garde pour la journée ce que le modèle a généré
pour une entrée **exacte** (prompt avec la date du jour, niveau de réflexion, langue, max_tokens, stop,
température, et les résultats d'outils déjà dans le prompt ; `cache_salt` exclu). Le premier appel (choix des
outils) peut être rejoué, les outils tournent réellement, l'appel final ne correspond que si les données sont
identiques.

- **Tours éligibles** (décidés avant le run) : modèle hébergé, premier tour, sans pièce jointe, image, canvas,
  instructions personnelles, lieu, équipe Agent, plan, reprise, confirmation, Studio, API, chat temporaire ni
  « Régénérer ». Un chat temporaire ne laisse pas non plus de compteur de répétition (ni question, ni outils).
- **« Même question »** pour k : HMAC de la question normalisée, de la langue **et du jour** (les compteurs `ak:`/`ar:`
  d'un jour ne se relient pas au lendemain).
- **Écriture** (après la réponse, en arrière-plan) : outils tous publics (`PUBLIC_TOOLS`), aucune étape en erreur,
  bloquée ou marquée `possible_injection`, appels terminés normalement, page qui a dit `temporary: false`, et
  **k personnes distinctes** dans la journée (`BIRD_CACHE_K=2` : écrit au 2e, servi au 3e).
- **Valeur** : `{texte, jetons}` scellée en AES-256-GCM sous une clé **convergente** dérivée de l'entrée exacte ; en
  shadow, seulement un HMAC de 8 octets de la sortie. Expire au prochain minuit (Paris) et avec `BIRD_CACHE_EPOCH`.
  Deux personnes qui régénèrent après un rejeu effacent l'entrée.
- **Rejeu** : `on_token` en morceaux de 3 à 6 caractères, 0,4 à 2 s au total, annulable ; 0 Wh de GPU pour l'appel ;
  pas de badge dans la réponse, une ligne dans le détail de Consommation (« Réponse déjà calculée aujourd'hui… »).
- **Limites connues** : les appels faits dans un autre thread (choix du niveau en Réflexion « Auto ») et les puces
  de suite écrites après la réponse ne sont pas mémorisés ; avec k = 2, quelqu'un qui devine exactement une
  question peut apprendre qu'une autre personne l'a posée aujourd'hui (d'où les tours publics seulement).

## 2c. Durées, fraîcheur et purge par genre (`birds/harness/cachepolicy.py`)

Un seul tableau pour tous les caches (L1 `geo.POLICY` et son miroir disque, L2, résultats de recherche web, titres
du brief, images des decks, mémo) : chaque entrée a un **genre** (déduit de l'hôte de la requête).

| Genre | Durée | Fraîcheur demandée | Remarques |
|---|---|---|---|
| weather | Expires de MET (30 min sans) | inchangé | MET : jamais redemandé avant son Expires (conditions d'usage) |
| encyclopedia | 7 j | source redemandée | Wikipédia, Wikidata |
| papers | 7 j | source redemandée | OpenAlex, Crossref |
| companies | 7 j | source redemandée | Annuaire des entreprises ; VIES jamais gardé ; L1 seulement |
| places | 30 j | inchangé | API Géo, Géoplateforme, BAN, Nominatim, Photon ; adresses et points jamais partagés |
| pois | 7 j (inchangé) | source redemandée | Overpass (commerces, pharmacies, horaires) : ils ouvrent, ferment, changent d'horaires ; pas les 30 j d'une commune |
| statistics | 7 j | source redemandée | Eurostat, Banque mondiale, INSEE |
| images | 30 j | inchangé | licences Commons ; images des decks : 10 min en mémoire (inchangé) |
| holidays | jusqu'au 1er janvier (1 j au moins) | inchangé | jours fériés, vacances scolaires |
| water | 1 j | source redemandée | Hub'Eau |
| fx | jusqu'aux taux BCE suivants | inchangé | inchangé |
| routes | 1 j | inchangé | IGN (l'API dit max-age 21 j) |
| tenders | 1 h | source redemandée | BOAMP, inchangé |
| search | 6 h (3 min si `recency=day`) | 3 min au plus | en mémoire de l'instance seulement (Brave : droit de stockage selon l'offre) |
| news | 15 min | inchangé | titres du brief, nouveau cache |
| quotes | 1 min | source redemandée | Twelve Data jamais partagé (flux sous licence) |
| about_bird | jusqu'au déploiement | — | livré avec le code, pas de cache |
| answers | jusqu'à minuit (Paris) | — | mémo exact ; « Régénérer » ne le lit pas |

- **Sans changer le code** : `BIRD_CACHE_TTL_<GENRE>` (`90`, `30m`, `6h`, `7d`, `7j` ; `0` ne garde rien), lu à
  chaque écriture. Pour la météo, il ne change que la durée sans Expires. `Cache-Control: no-store` de l'amont gagne
  toujours (jamais gardé).
- **Fraîcheur** : un tour demande des données fraîches quand on clique « Régénérer », quand le modèle choisit
  `recency=day` (web_search), ou, en filet seulement, quand le message contient « aujourd'hui », « en ce moment »,
  « actuellement », « dernières », « today », « latest », « right now »… Alors une entrée plus vieille que la colonne
  « Fraîcheur » n'est pas servie (0 : la source est redemandée) ; la réponse fraîche réécrit le cache. Les genres où
  la donnée ne peut pas être plus fraîche (code de commune, licence, taux BCE du jour, prévision MET avant son
  Expires) ne changent pas. Le mémo n'est pas concerné : il ne rejoue qu'à données identiques.
- **Purge** (console `/admin`, onglet « Caches », propriétaire seulement) : « Vider » un genre ou tous, avec une
  confirmation. Le serveur monte `tc:ep:<genre>` dans le store (`INCRBY`) : les clés L2 et le mémo portent cette
  époque, les anciennes entrées ne sont plus jamais lues et expirent seules ; chaque instance relit les époques au
  plus toutes les 30 s (à sa prochaine lecture de cache) et vide alors sa mémoire de ce genre ; le miroir disque
  porte l'époque aussi. Le nombre affiché : entrées en mémoire de l'instance qui a reçu l'ordre, et entrées écrites
  dans le store depuis la dernière purge (`tc:n:<genre>`, certaines déjà expirées). Une ligne de journal :
  `{"event": "admin", "action": "cache_purge", "via", "ok", "kind", "local", "shared"}`. Sans store partagé, seule
  la mémoire de l'instance est vidée (la console le dit).
  Toutes les époques montent en **un seul appel** au store : s'il ne répond pas (délai, disjoncteur ouvert), rien
  n'est vidé, ni ici ni ailleurs, la console le dit (503 `cache_store`, ligne d'audit `ok: false`) et l'on réessaie ;
  jamais un « vidé » qui ne l'est qu'à moitié. Les fichiers du miroir disque de ce genre sont **supprimés** (pas
  seulement ignorés) : un redémarrage sans store repart des époques 0 et ne doit pas relire un fichier purgé.
- **Fils de travail** : la demande de fraîcheur et le mode privé suivent les recherches lancées en parallèle (relais
  de SearXNG, requête alternative, voies du mode Recherche) via `cachepolicy.carry`.
- **Mesures** : `scripts/cache_bench.py --ttl`, `docs/measures/cache-ttls-2026-12-02.md`.

## Drapeaux

| Drapeau | Défaut | Rôle |
|---|---|---|
| `BIRD_TOOL_CACHE` | 1 | niveau partagé actif si un store de cache existe |
| `BIRD_TOOL_CACHE_STORE` | auto | auto, upstash, supabase, off |
| `BIRD_TOOL_CACHE_SEARCH` | 0 | web_search partagé (phase 2, pas encore branché) |
| `BIRD_ANSWER_CACHE` | 0 | off, shadow, on (0 = off, 1 = on) |
| `BIRD_CACHE_K` | 2 | personnes distinctes avant d'écrire le mémo |
| `BIRD_REPEAT_STATS` | 1 | compteurs de répétition |
| `BIRD_CACHE_EPOCH` | 0 | à monter pour tout purger |
| `BIRD_CACHE_TTL_<GENRE>` | tableau 2c | durée d'un genre sans changer le code |

Ordre de déploiement : compteurs + mémo en shadow, puis L2, lire 14 jours, puis le mémo à `on` si les hits
potentiels dépassent 5 % des secondes GPU de premier tour avec un accord ≥ 95 % et aucune régression du banc.
