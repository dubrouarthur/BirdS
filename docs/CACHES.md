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
  dans `toolcache.private()` (le brief localisé par « Utiliser ma position »), jamais un lieu de la personne :
  adresse postale (numéro ou code postal dans la requête d'un géocodeur), recherche autour d'un point (`lat`/`lon`,
  `viewbox`…), géocodage inverse, itinéraire (`/navigation/`). Seule la prévision MET (point d'une ville géocodée)
  est partagée par coordonnées.
- **Clés** : `tc:v1:<epoch>:<HMAC(clé serveur, requête normalisée)>` ; la casse et les espaces des paramètres de nom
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

Ordre de déploiement : compteurs + mémo en shadow, puis L2, lire 14 jours, puis le mémo à `on` si les hits
potentiels dépassent 5 % des secondes GPU de premier tour avec un accord ≥ 95 % et aucune régression du banc.
