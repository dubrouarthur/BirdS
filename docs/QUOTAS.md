# Quotas d'usage sans compte

État : **implémenté le 30/11/2026** (serveur, interface, tests, captures). Demande du propriétaire (30/11) :
« travaille sur les limites d'usage en mode non connecté tant qu'il n'y a pas de compte ». Suite prévue dans
`docs/ROADMAP.md` (« Comptes, quotas et abonnements ») : la même mécanique servira aux paliers « compte gratuit » et
« abonné ». Mesures : `docs/measures/quota-2026-11-30.md`. Captures : `docs/screenshots/quota-*.png`.

À décider par le propriétaire : les chiffres, le branchement du compteur partagé, et la lecture RGPD du § 11.
**Mise à jour du 02/12/2026** : environ 10 messages sans compte puis une invitation douce à créer un compte gratuit
(§ 15) ; défauts sur Vercel ramenés à 10 messages et 2 missions par jour.

**Mise à jour du 16/12/2026 — tout en crédits.** Demande du propriétaire : « en free sans connexion, limiter pas à
2 messages mais à un nombre de crédits faible, comme pour la version free ; uniformise ». La limite sans compte est
désormais une **enveloppe quotidienne de crédits** (§ 16), comptée comme celle d'un compte : les jetons du tour au
tarif publié du modèle hébergé. Les §§ 3 à 10 décrivent la mécanique d'origine (cookie signé, magasin, tickets,
remboursements), toujours en place ; là où ils disent « messages » pour un visiteur, lire « crédits » selon le § 16.
Le même jour, le propriétaire a tranché : « tout en crédits, sans distinction » — **plus aucun compteur de missions**
du Mode Agent pour un visiteur ni pour un compte en suivi mensuel ; ce que les §§ 3 à 15 disent des missions ne vaut
plus que pour les comptes des installations sans suivi mensuel (§ 16, « Ce qui reste d'ancien »).

## 1. Ce qui existait avant ce chantier (lu dans le code)

- `birds/web/server.py` : `RateLimiter` (fenêtre glissante d'une minute, par adresse, en mémoire de l'instance),
  `guard_request` (même origine puis limite → `ApiError(429, "rate_limited")`, délai restant dans `Retry-After`
  et `detail.retry_after` en secondes). Les envois au chat ont leur propre fenêtre glissante de 60 s,
  indépendante des titres, du panneau Session et des appels auxiliaires. `client_ip` →
  `peer_ip` (`X-Forwarded-For` lu seulement avec `BIRD_TRUSTED_PROXIES`, 1 sur Vercel). `/api/search/relay` a son
  propre `RateLimiter(30)` par minute. Le gestionnaire d'`HTTPException` relaie les en-têtes de délai.
- `/api/chat` : toutes les validations (taille, pièces jointes, jetons signés de confirmation et d'agent) lèvent une
  `ApiError` avant le `StreamingResponse`. Une fois le flux SSE ouvert, les en-têtes sont partis : une panne du modèle
  arrive comme un événement `{"type":"error","code":"waking"|"endpoint_down"|"unreachable"|"internal"…}`. Le Mode Agent
  est décidé pendant le tour quand `agent = "auto"` (événement `agent_start`) ; les tranches suivantes
  (`agent_slice`) et les confirmations (`approved` / `denied`) sont des requêtes `/api/chat` portant un état signé.
- `birds/web/settings.py` : `rate_limit` (`BIRD_RATE_LIMIT`, 20), `signing_secret` et `signing` =
  `configured` (`BIRD_SIGNING_SECRET`) | `derived` (clé d'API, code d'accès ou `VERCEL_DEPLOYMENT_ID`) | `ephemeral`.
- `birds/web/tokens.py` : `sign` / `verify` (JSON compressé + HMAC-SHA256, expiration) déjà testés.
- Interface : `app.js` distingue le quota quotidien, la limite par minute et le nombre de flux en cours.
  Après le délai, la personne choisit de réessayer. `turns.js` affiche la carte d'erreur dans le tour, avec `localWay`
  (« Passer sur Bird local · bêta ») pour `rate_limited`. Sous la zone de saisie : une ligne `.dock-note`
  (`composer.caution`). `/api/health` (public, `no-store`) alimente `state.health`.
- Site : `site/securite.html` et `site/en/safety.html`, chapitre « Le navigateur ne parle qu'à Bird ».

## 2. Mécanique retenue

Deux étages, le second optionnel.

**Étage 1 — jeton de quota signé, dans un cookie (toujours).** Le serveur tient le compteur du jour dans un jeton
signé que le navigateur lui renvoie à chaque tour. Aucune base : chaque instance serverless vérifie la signature et
recalcule. Pourquoi un cookie plutôt qu'un en-tête géré par la page : rien à écrire côté client pour le transporter,
il ne dépend pas de `localStorage` (que « effacer mes données » vide), il n'est pas lisible par la page (`HttpOnly`)
et la CNIL exempte de consentement ce cas précis (voir § 11).

**Étage 2 — compteur partagé (seulement si configuré).** Un magasin clé-valeur HTTP compte par empreinte quotidienne
de l'adresse et par identifiant de jeton. Il rend le compte exact entre instances et onglets, détecte un ancien
cookie rejoué, et borne ce qu'on gagne à vider ses cookies. Sans variable d'environnement : l'étage 1 seul. Magasin
en panne ou lent : on laisse passer.

Pourquoi pas plus : une base de sessions, une empreinte de navigateur ou un CAPTCHA seraient du profilage ou de la
friction pour un produit sans compte. Les comptes apporteront le vrai suivi serveur.

### Où le quota s'applique

| Situation                                                           | Quota              |
| ------------------------------------------------------------------- | ------------------ |
| Modèle hébergé (`mode == "server"`), déploiement en ligne           | oui                |
| Mode démo (`mode == "demo"`)                                        | jamais             |
| Point d'accès de l'utilisateur (`mode == "user"`) : son propre coût | jamais             |
| Bird local (`app.state.bird_local` présent) et mode sécurisé        | jamais             |
| Signature `ephemeral`                                               | inactif (voir § 5) |
| Les deux plafonds à 0                                               | désactivé          |

Seul `/api/chat` consomme. Le relais de recherche pour Bird local a son plafond quotidien propre (§ 7).
`/api/tool`, `/api/img`, les cartes et l'éditeur gardent la limite par minute existante.

## 3. Unités et plafonds par défaut

| Requête `/api/chat`                                                                              | Messages  | Missions d'agent |
| ------------------------------------------------------------------------------------------------ | --------- | ---------------- |
| Message ordinaire, quel que soit le niveau de Réflexion                                          | 1         | 0                |
| Régénération, message modifié (c'est un nouveau tour)                                            | 1         | 0                |
| Mode Agent lancé (`agent = "on"`, « Lancer » d'un plan, ou équipe décidée en `auto`)             | 1         | 1                |
| Suite d'un tour déjà compté : `agent_slice`, `approved` / `denied`                               | 0         | 0                |
| Refus avant le flux (4xx, 5xx, `quota_reached`, `rate_limited`)                                  | 0         | 0                |
| Erreur serveur pendant le flux (`waking`, `endpoint_down`, `unreachable`, `timeout`, `internal`) | remboursé | remboursé        |
| Tour arrêté par la personne (« Arrêter ») ou onglet fermé                                        | compté    | compté           |

Les suites sont des états signés liés à la conversation et au modèle (`conv`, `bind`) : on ne peut pas s'en servir
pour obtenir un tour gratuit quelconque. Les coûts sont une table (`COSTS`) dans `birds/web/quota.py` : pondérer
Chouette ou les générations longues se fera là, après mesure du coût réel par niveau (pas en v1 : un tour est déjà
borné par `BIRD_MAX_TOKENS` et `BIRD_MAX_SECONDS`).

Sous-plafond d'agent atteint : en `agent = "auto"`, le tour part en mode simple (comme `fitted.agent` faux pour
Bird local : `agent_mode = "off"`), avec une ligne discrète ; en `agent = "on"` ou « Lancer », 429 `quota_reached`
de portée `agent`, et la carte propose « Envoyer en mode simple ».

Réglages proposés (le propriétaire décide des chiffres) :

| Variable                                                                                         | Défaut         | Rôle                                                                                            |
| ------------------------------------------------------------------------------------------------ | -------------- | ----------------------------------------------------------------------------------------------- |
| `BIRD_ANON_DAILY_CREDITS`                                                                        | absent         | crédits par jour et par navigateur (« 0.02 », « 0,05 ») ; `0` = pas de plafond ; absent : dérivé de la variable suivante (§ 16) |
| `BIRD_ANON_DAILY_MESSAGES`                                                                       | `2`            | ancienne unité, conservée : chaque unité vaut 0,01 crédit par jour (`2` = 0,02 crédit) ; `0` = pas de plafond |
| `BIRD_ANON_DAILY_AGENT`                                                                          | `2`            | missions du Mode Agent par jour ; `0` = pas de sous-plafond                                     |
| `BIRD_ANON_IP_FACTOR`                                                                            | `10`           | étage 2 : plafond par adresse = facteur × plafond navigateur ; `0` = pas de plafond par adresse |
| `BIRD_QUOTA_TZ`                                                                                  | `Europe/Paris` | fuseau de la remise à zéro (minuit)                                                             |
| `BIRD_RELAY_DAILY`                                                                               | `300`          | recherches relayées par jour et par adresse (Bird local) ; `0` = désactivé                      |
| `KV_REST_API_URL`, `KV_REST_API_TOKEN` (ou `UPSTASH_REDIS_REST_URL`, `UPSTASH_REDIS_REST_TOKEN`) | absents        | active l'étage 2                                                                                |

Les deux plafonds à `0` : quota éteint, `/api/health` renvoie `quota: null`, aucun cookie posé.

Les plafonds `10` et `2` (50 et 5 jusqu'au 02/12/2026) s'appliquent par défaut au seul déploiement hébergé (`Settings.from_env()` avec la
variable `VERCEL` posée par la plateforme). Un serveur lancé ailleurs (son propre serveur, même avec une clé d'API)
et un `Settings()` construit dans le code (tests, intégrations) n'ont aucun plafond tant qu'ils n'en demandent pas
par `BIRD_ANON_DAILY_MESSAGES` / `BIRD_ANON_DAILY_AGENT`.

Une mission n'est comptée que si une équipe démarre (`agent_start`) : `agent = "on"` sans rien à livrer, ou une
carte de plan à approuver d'abord, coûtent un message et la mission est rendue par ticket en fin de flux ;
« Lancer » la compte alors une fois.

## 4. Format du jeton

Cookie `bird_q`, attributs `HttpOnly; SameSite=Strict; Path=/api; Max-Age=<secondes jusqu'à la remise à zéro>`,
plus `Secure` quand la requête est en HTTPS (`X-Forwarded-Proto`). `Path=/api` : jamais envoyé avec les fichiers
statiques ni les pages du site (`/a-propos/`), dont la mention « aucun cookie » reste exacte.

Valeur : `tokens.sign(payload, cle_quota, ttl)` — le format maison déjà testé, environ 150 caractères.

```json
{
  "k": "quota",
  "v": 1,
  "d": "2026-11-30",
  "id": "q7Jx0mZc3kYt1A",
  "m": 12,
  "a": 1,
  "adj": ["x3f9", "b81c"]
}
```

- `d` : jour dans `BIRD_QUOTA_TZ`. `id` : 80 bits aléatoires, tirés à la création du jeton du jour, sans lien avec
  la personne ni avec l'adresse ; il change chaque jour.
- `m`, `a` : unités consommées (messages, missions d'agent).
- `adj` : les 12 derniers ajustements appliqués (anti-rejeu des tickets, ci-dessous).
- `exp` (ajouté par `tokens.sign`) : la remise à zéro.
- Clé : `cle_quota = HMAC-SHA256(signing_secret, "bird-quota-v1")`, jamais la clé de signature elle-même.

Lecture : cookie absent, mal formé, signature invalide, expiré ou d'un autre jour → **jeton neuf** (`m = 0`),
jamais une erreur. C'est ce qui rend un changement de clé (nouveau déploiement en `derived`) inoffensif.

### Déroulé d'un tour

1. Après `guard_request`, `resolve_mode` et **toutes** les validations existantes (juste avant de réserver l'état
   d'agent et de lancer le fil du modèle) : lire le jeton, calculer le coût, refuser (429) ou débiter.
2. Débit à l'admission : le `Set-Cookie` part dans les en-têtes du `StreamingResponse`, avec `RateLimit-*`. Le
   premier événement du flux est `{"type":"quota","quota":{…}}` (l'objet du § 8) : la page met sa ligne à jour sans
   rappeler `/api/health`.
3. Ajustement pendant le flux — les en-têtes sont partis, donc par **ticket signé** : un événement SSE
   `{"type":"quota","ticket":"…","quota":{…}}` émis par le serveur (jamais par le modèle) quand le tour échoue côté
   serveur sans avoir donné de réponse (remboursement : `m:-1`, et `a:-1` si une mission avait été débitée) ou quand
   une équipe démarre en `auto` (`agent_start` sur une requête qui n'est pas une suite : `a:+1`). Ticket :
   `{"k":"quota_adj","id":…,"d":…,"t":"<nonce>","m":-1,"a":0}`, valable 15 min, une unité au plus dans chaque sens.
4. La page poste le ticket à `POST /api/quota` (`{"ticket": "…"}`) : le serveur vérifie signature, `id`, `d`, que
   `t` n'est pas dans `adj`, applique (borné à 0), renvoie `{"quota": {…}, "applied": true}` et le nouveau cookie.
   Avec l'étage 2, le serveur applique en plus l'ajustement directement dans le magasin au moment où il se produit :
   la coopération de la page n'est nécessaire que pour le cookie.

Un seul mécanisme sert au remboursement et au supplément d'agent. Une page modifiée qui ne posterait pas un
supplément gagne une mission comptée comme un message : même ordre de grandeur que vider ses cookies, accepté.

## 5. Comportement serverless et clé de signature

- Aucune mémoire partagée requise : l'étage 1 est entièrement dans le cookie. Les `RateLimiter` par minute restent
  tels quels (au mieux, par instance).
- `signing == "configured"` : jetons stables entre instances et déploiements. **Recommandé en production**
  (`BIRD_SIGNING_SECRET`).
- `signing == "derived"` : stable entre instances. Si la clé dérive de `VERCEL_DEPLOYMENT_ID`, chaque déploiement
  remet les compteurs anonymes à zéro (jeton neuf, sans erreur). Accepté ; noté dans `docs/DEPLOY_VERCEL.md`.
- `signing == "ephemeral"` : chaque instance aurait sa clé, les jetons seraient rejetés au hasard. **Le quota est
  inactif** (les deux étages : les empreintes d'adresse dépendent de la même clé), `/api/health` renvoie
  `quota: null`, une ligne de journal au démarrage (`{"event":"quota","state":"off","why":"ephemeral_signing"}`).
  Jamais de blocage à tort.

## 6. Magasin partagé optionnel

**Choix : Upstash Redis, API REST** (intégration « Upstash for Redis » du Marketplace Vercel, qui fournit
`KV_REST_API_URL` et `KV_REST_API_TOKEN`). Pourquoi lui plutôt qu'une table Supabase : incrément atomique et
expiration native en un seul appel HTTP, pas de schéma, pas de fonction RPC, pas de tâche de purge. Supabase
viendra avec les comptes, où il faut des lignes durables.

Appel exact, un seul par tour admis, côté serveur (client `httpx`, HTTPS seulement, sans variables de mandataire,
délai 0,8 s). Format vérifié le 30/11/2026 dans la documentation d'Upstash (« REST API », section pipeline : tableau
JSON à deux dimensions en entrée, tableau de `{"result": …}` ou `{"error": …}` en sortie, entiers en nombres JSON,
`Authorization: Bearer`). Les noms `UPSTASH_REDIS_REST_URL` / `UPSTASH_REDIS_REST_TOKEN` y figurent ;
`KV_REST_API_URL` / `KV_REST_API_TOKEN` (noms posés par l'intégration du Marketplace Vercel) sont lus aussi, **sans
avoir été vérifiés** : à confirmer au branchement. Aucun appel réel à Upstash n'a été fait (pas de compte).

```
POST {UPSTASH_REDIS_REST_URL}/pipeline
Authorization: Bearer {UPSTASH_REDIS_REST_TOKEN}
Content-Type: application/json

[["INCRBY", "bq:2026-11-30:t:q7Jx0mZc3kYt1A", 1],  ["EXPIREAT", "bq:2026-11-30:t:q7Jx0mZc3kYt1A", 1796166000],
 ["INCRBY", "bq:2026-11-30:ta:q7Jx0mZc3kYt1A", 0], ["EXPIREAT", "bq:2026-11-30:ta:q7Jx0mZc3kYt1A", 1796166000],
 ["INCRBY", "bq:2026-11-30:i:9f2c41d07ab35e88", 1], ["EXPIREAT", "bq:2026-11-30:i:9f2c41d07ab35e88", 1796166000],
 ["INCRBY", "bq:2026-11-30:ia:9f2c41d07ab35e88", 0], ["EXPIREAT", "bq:2026-11-30:ia:9f2c41d07ab35e88", 1796166000]]
→ 200 [{"result": 13}, {"result": 1}, {"result": 1}, {"result": 1}, {"result": 501}, {"result": 1}, {"result": 4}, {"result": 1}]
```

Clés (préfixe `bq:`), toutes avec `EXPIREAT` = remise à zéro + 24 h (donc effacées au plus 48 h après leur création) :

| Clé                        | Contenu                          | Plafond                    |
| -------------------------- | -------------------------------- | -------------------------- |
| `bq:<jour>:t:<id>`         | messages du jeton                | `BIRD_ANON_DAILY_MESSAGES` |
| `bq:<jour>:ta:<id>`        | missions d'agent du jeton        | `BIRD_ANON_DAILY_AGENT`    |
| `bq:<jour>:i:<empreinte>`  | messages de l'adresse            | facteur × messages         |
| `bq:<jour>:ia:<empreinte>` | missions d'agent de l'adresse    | facteur × agent            |
| `bq:<jour>:r:<empreinte>`  | recherches relayées (Bird local) | `BIRD_RELAY_DAILY`         |

Le magasin est derrière une interface (`quota.Store` : une liste de commandes, leurs résultats) avec deux
implémentations : `UpstashStore` (HTTP réel) et `MemoryStore` (simulée, mêmes commandes et même expiration, celle des
tests). `quota.Shared` porte les clés, la durée de vie et le coupe-circuit.

Empreinte : `HMAC-SHA256(HMAC-SHA256(cle_quota, "jour|" + jour), adresse)[:16 hex]`. Le sel change donc chaque
jour ; l'adresse n'est jamais écrite, ni dans le magasin ni dans les journaux ; sans la clé du serveur l'empreinte
ne se remonte pas ; deux jours ne se relient pas. IPv6 : on prend le préfixe /64 (une box change de suffixe).

Règles :

- Le cookie est vérifié d'abord, sans réseau : s'il refuse, 429 sans toucher au magasin.
- Sinon `INCRBY`, puis lecture des résultats : le compte du jeton fait foi s'il dépasse celui du cookie
  (onglets en parallèle, ancien cookie rejoué) et le cookie est réaligné ; un résultat au-delà d'un plafond → 429.
  Une requête refusée est retirée du magasin (un refus ne coûte rien : un ancien cookie rejoué en boucle n'épuise
  pas le plafond des autres personnes de la même adresse) ; un plafond dont la requête ne tire rien ne la refuse
  jamais (un message simple passe même si le compteur d'agent a débordé). Le magasin est interrogé dans un fil à
  part : un magasin lent ne retient pas les autres flux de l'instance. Une adresse inconnue (`?`) n'est pas un
  réseau : son plafond ne refuse personne. Un `409 agent_state_used` est décidé avant le débit.
- Un remboursement ou un supplément d'agent est appliqué au magasin par le serveur au moment où il se produit
  (pas de clé d'anti-rejeu dans le magasin : le ticket ne sert qu'au cookie).
- **Panne, délai dépassé, réponse inattendue : le tour passe** avec l'étage 1 seul ; une ligne de journal sans
  adresse (`{"event":"quota_store","ok":false}`) ; le magasin est ignoré 30 s (coupe-circuit) pour ne pas ajouter
  0,8 s à chaque tour.
- `/api/health` ne consulte jamais le magasin (pas de coût par chargement de page) : il lit le cookie.

## 7. Relais de recherche pour Bird local

`/api/search/relay` garde sa limite par minute et gagne un plafond quotidien par adresse (`BIRD_RELAY_DAILY`, 300) : compteur en mémoire de l'instance par empreinte du jour, plus la clé `bq:<jour>:r:…` si l'étage 2 existe.
Dépassement : 429 `quota_reached` avec `Retry-After` ; côté Bird local, `RelayBackend` bascule déjà sur Wikipédia
en cas d'erreur. Pas de cookie ici (appel de serveur à serveur).

## 8. Réponses HTTP et `/api/health`

Refus :

```
HTTP/1.1 429 Too Many Requests
Retry-After: 21540
RateLimit-Limit: 50
RateLimit-Remaining: 0
RateLimit-Reset: 21540

{"detail": {"code": "quota_reached", "message": "daily limit reached for visitors without an account",
            "quota": {"scope": "messages", "limit": 50, "remaining": 0, "reset_at": 1796079600, "reset_in": 21540}}}
```

- `code` stable `quota_reached`, distinct de `rate_limited` ; `scope` = `messages` | `agent` | `address` (plafond
  par adresse de l'étage 2, même carte que `messages`).
- `RateLimit-Reset` en secondes restantes (comme `Retry-After`). Les trois en-têtes `RateLimit-*` accompagnent
  aussi chaque `/api/chat` admis ; pour la portée `agent`, ils décrivent le plafond d'agent ; pour la portée
  `address`, `RateLimit-Remaining` vaut 0 et le cookie réaligné sur le magasin accompagne le 429.
- `ApiError` accepte des en-têtes et le gestionnaire d'`HTTPException` les transmet (`headers=exc.headers`).

`/api/health`, nouveau champ (public, rien sur l'infrastructure) :

```json
"quota": {"messages": {"limit": 50, "remaining": 38}, "agent": {"limit": 5, "remaining": 5},
          "warn_at": 5, "reset_at": 1796079600, "reset_in": 21540}
```

`null` quand le quota ne s'applique pas (démo par défaut, Bird local, désactivé, clé éphémère). `agent` vaut
`null` sans sous-plafond, `messages` vaut `null` sans plafond de messages. `warn_at = min(5, max(min(3, limite // 3), ceil(limite × 0,2)))` : 3 pour 10 messages (« Encore 3 messages sans compte »), 5 pour 50 ou 100. Le champ `tier` vaut `anon` sans compte, sinon le palier du compte (`free`, `pro`).
`POST /api/quota` renvoie `{"quota": <le même objet ou null>, "applied": <ticket appliqué ?>}`.

## 9. Interface

Principe : rien tant qu'on est loin de la limite. `quota-data.js` (pur : état, seuils, heure de retour, en-têtes),
`quota-i18n.js` (textes), `quota.js` (la ligne, la carte, le ticket, le retour du lendemain), branchés dans `app.js`
par quelques lignes ; dans `turns.js`, une seule entrée (`quota_reached` propose « Passer sur Bird local » comme
`rate_limited`).

**Ligne d'approche.** Quand `remaining ≤ warn_at` : la ligne `.dock-note` sous la zone de saisie affiche le
restant à la place de `composer.caution` (une seule ligne à l'écran, comme aujourd'hui ; la mention habituelle
revient le lendemain). `role="status"`, annoncée une fois par palier (`aria-live="polite"`, région `#live`
existante), jamais à chaque frappe.

**À la limite.** Carte calme (`notice notice-calm`, `role="status"`, icône lune, `data-error="quota_reached"`)
au-dessus de la zone de saisie, pas dans un tour, visible tant que la limite est atteinte (on le sait avant d'écrire
un long message) :

- avant l'envoi, si `remaining == 0` : `send()` n'envoie rien, le texte et les pièces jointes ne bougent pas ;
- si le 429 arrive quand même (autre onglet, plafond par adresse) : le tour en attente est retiré, le texte et
  les pièces jointes reviennent dans la zone de saisie, la carte s'affiche ;
- jamais de compte à rebours ni de renvoi automatique pour `quota_reached` (`app.js` ne force plus
  `rate_limited` quand `detail.code == "quota_reached"`) ;
- à `reset_at` (minuterie sur `reset_in`, puis `/api/health`) et chaque fois que l'onglet revient au premier plan
  à la limite : la carte disparaît dès que le serveur rend des messages, annonce « Vos messages sont de retour. » ;
- une régénération ou « Lancer » refusés gardent leur tour, avec la carte d'erreur habituelle (« Limite du jour
  atteinte. », Bird local proposé) ; un message modifié refusé aussi ;
- sur téléphone, la phrase sur Bird local est retirée de la carte (le bouton la dit déjà).

Actions : « Passer sur Bird local · bêta » (bouton principal, `useLocalNow`, seulement si
`state.health.local_bird`) ; pour la portée `agent`, « Envoyer en mode simple » (renvoi avec `agent: "off"`,
existant). **« Me prévenir quand les comptes arrivent » n'est pas affiché** : aucun moyen réel n'existe (pas
d'adresse collectée, pas d'envoi). Il viendra avec une liste d'attente consentie.

Heure de retour : `reset_at` formaté dans le fuseau du navigateur
(`Intl.DateTimeFormat(lang, {hour: "2-digit", minute: "2-digit"})`). Si c'est 00:00 : « minuit » / « midnight ».
Formater un instant absolu ne dépend pas de l'horloge de l'appareil.

### Textes exacts (clés `i18n.js`)

| Clé                         | Français                                                                                            | English                                                                                                 |
| --------------------------- | --------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------- |
| `quota.left.many`           | Encore {n} messages aujourd'hui.                                                                    | {n} messages left today.                                                                                |
| `quota.left.one`            | Encore 1 message aujourd'hui.                                                                       | 1 message left today.                                                                                   |
| `quota.title`               | C'est tout pour aujourd'hui en ligne                                                                | That's all for today online                                                                             |
| `quota.body`                | Sans compte, Bird en ligne offre {n} messages par jour. Ils reviennent {when}.                      | Without an account, Bird online gives you {n} messages a day. They come back {when}.                    |
| `quota.body.one`            | Sans compte, Bird en ligne offre 1 message par jour. Il revient {when}.                             | Without an account, Bird online gives you 1 message a day. It comes back {when}.                        |
| `quota.agent.body.one`      | Sans compte, 1 mission par jour. Elle revient {when} ; d'ici là, Bird répond en mode simple.        | Without an account, 1 mission a day. It comes back {when}; until then, Bird answers in simple mode.     |
| `quota.body.address`        | Beaucoup de messages sont partis de votre réseau aujourd'hui. Bird en ligne revient {when}.         | Many messages came from your network today. Bird online comes back {when}.                              |
| `quota.kept`                | Votre message reste dans la zone de saisie.                                                         | Your message stays in the box.                                                                          |
| `quota.local`               | Bird local n'a aucune limite : le modèle s'installe sur votre ordinateur.                           | Bird local has no limit: the model installs on your computer.                                           |
| `quota.when.midnight`       | à minuit                                                                                            | at midnight                                                                                             |
| `quota.when.time`           | à {time}                                                                                            | at {time}                                                                                               |
| `quota.agent.title`         | Le Mode Agent a rempli ses missions du jour                                                         | Agent Mode has done its missions for today                                                              |
| `quota.agent.body`          | Sans compte, {n} missions par jour. Elles reviennent {when} ; d'ici là, Bird répond en mode simple. | Without an account, {n} missions a day. They come back {when}; until then, Bird answers in simple mode. |
| `quota.agent.line`          | Mode Agent de retour {when} : Bird répond en mode simple.                                           | Agent Mode is back {when}: Bird answers in simple mode.                                                 |
| `quota.agent.simple`        | Envoyer en mode simple                                                                              | Send in simple mode                                                                                     |
| `quota.back`                | Vos messages sont de retour.                                                                        | Your messages are back.                                                                                 |
| `error.quota_reached`       | Limite du jour atteinte.                                                                            | Daily limit reached.                                                                                    |
| `error.uselocal` (existant) | Passer sur Bird local · bêta                                                                        | Switch to Bird local · beta                                                                             |

`error.quota_reached` entre dans `FRIENDLY_ERRORS` (`errors.js`) pour les endroits qui n'ont qu'une phrase
(par exemple `httpMessage`). Clair et sombre, 360 px et bureau, captures regardées avant livraison
(`docs/screenshots/quota-*.png`).

## 10. Cas limites

| Cas                                           | Comportement                                                                                                                                                                                                                                                        |
| --------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Horloge de l'appareil fausse                  | sans effet : seul le serveur décide du jour ; la page reçoit `reset_at` et `reset_in`                                                                                                                                                                               |
| Fuseau                                        | une seule remise à zéro pour tous, minuit `BIRD_QUOTA_TZ` ; changer le fuseau de son appareil ne donne pas un second jour ; l'heure affichée est locale (« à 18:00 » à New York)                                                                                    |
| Changement d'heure                            | le jour est une date civile du fuseau ; `reset_in` se calcule avec `zoneinfo` (journée de 23 ou 25 h correcte)                                                                                                                                                      |
| Onglets multiples                             | même cookie ; deux envois simultanés peuvent ne compter qu'une fois sans l'étage 2 (en faveur de la personne) ; exact avec lui                                                                                                                                      |
| Navigation privée                             | un cookie neuf par session privée : un nouveau quota (accepté ; borné par adresse avec l'étage 2)                                                                                                                                                                   |
| Cookies bloqués                               | chaque tour repart d'un jeton neuf : pas de limite sans l'étage 2, plafond par adresse avec lui. On ne refuse jamais l'usage faute de cookie                                                                                                                        |
| École, entreprise, wifi partagé (une adresse) | étage 1 : chacun son navigateur, chacun son quota, personne n'est puni. Étage 2 : plafond par adresse dix fois plus large (500 messages), réglable ou éteint (`BIRD_ANON_IP_FACTOR=0`) ; s'il est atteint, texte dédié (`quota.body.address`) et Bird local proposé |
| Adresse qui change (mobile)                   | le cookie suit la personne, l'empreinte d'adresse non : sans conséquence                                                                                                                                                                                            |
| Nouveau déploiement, clé dérivée              | compteurs anonymes remis à zéro, sans erreur                                                                                                                                                                                                                        |
| Clé éphémère                                  | quota inactif                                                                                                                                                                                                                                                       |
| Magasin en panne                              | le tour passe, étage 1 seul                                                                                                                                                                                                                                         |
| Tour en erreur serveur                        | remboursé par ticket ; si l'onglet se ferme avant, l'unité reste comptée (rare, accepté)                                                                                                                                                                            |
| Code d'accès (`BIRD_ACCESS_CODE`)             | le quota s'applique pareil ; un déploiement privé met les plafonds à 0                                                                                                                                                                                              |
| Passage à minuit pendant un tour              | le tour est compté sur le jour de son admission                                                                                                                                                                                                                     |
| Minuit côté page, onglet resté ouvert         | minuterie sur `reset_in`, puis `/api/health` ; au pire le prochain envoi met l'état à jour                                                                                                                                                                          |

## 11. Vie privée et RGPD

- Cookie `bird_q` : nécessaire au service demandé (un accès gratuit, borné, au modèle hébergé), sans bandeau. Il
  contient un jour, deux compteurs et un identifiant aléatoire du jour ; il expire à la remise à zéro ; il n'est
  jamais lu par la page ni envoyé à un tiers. **Point à valider par le propriétaire** : parmi les traceurs que la
  CNIL exempte de consentement figurent « ceux permettant aux sites payants de limiter l'accès gratuit à un
  échantillon de contenu demandé par les utilisateurs » (page « Cookies et autres traceurs » de la CNIL, lue le
  30/11/2026). L'exemple vise les sites payants : Bird sans offre payante s'en rapproche (même finalité, aucun
  suivi) sans y entrer à la lettre ; le raisonnement tient par le critère général (traceur strictement nécessaire
  à la fourniture d'un service expressément demandé), et deviendra littéral avec les abonnements.
- Aucun profilage : pas d'empreinte de navigateur, pas de contenu de conversation, pas de lien d'un jour à l'autre.
- Étage 2 : une empreinte d'adresse reste une donnée personnelle pseudonymisée. Base : intérêt légitime
  (protéger un service gratuit). Conservation : 48 h au plus, effacement automatique. Hébergeur du magasin à
  choisir dans l'UE (région Upstash `eu-west-1` ou `eu-central-1`) et à citer dans le registre.
- Journaux : jamais d'adresse ni d'identifiant de jeton ; seulement `{"event":"quota","scope":…,"refused":true}`.
- Une phrase dans `site/securite.html` et `site/en/safety.html`, après « Vos conversations sont conservées dans
  votre navigateur… » :
  - FR : « Sans compte, un petit cookie technique compte vos messages du jour pour garder Bird ouvert à tous ; il
    ne vous identifie pas et s'efface chaque nuit. »
  - EN : "Without an account, a small technical cookie counts your messages for the day to keep Bird open to
    everyone; it does not identify you and is erased every night."

## 12. Menaces, et ce qu'on accepte

| Menace                                                            | Réponse                                                                                                        |
| ----------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| Falsifier le jeton (remettre `m` à 0)                             | HMAC-SHA256, comparaison à temps constant, clé dédiée dérivée ; jeton invalide = jeton neuf, donc aucun oracle |
| Rejouer un jeton d'un autre jour                                  | `d` et `exp` vérifiés                                                                                          |
| Rejouer un ancien jeton du jour (cookie sauvegardé puis restauré) | étage 1 : possible, équivalent à vider ses cookies. Étage 2 : le compte par `id` fait foi                      |
| Vider ses cookies, navigation privée, client sans cookies         | étage 1 : accepté et documenté. Étage 2 : borné par le plafond par adresse                                     |
| Changer d'adresse (VPN) et vider ses cookies                      | accepté : la limite par minute et le pare-feu de la plateforme restent ; les comptes régleront le reste        |
| Rejouer un ticket de remboursement                                | lié à `id` et au jour, nonce mémorisé dans `adj`, valable 15 min, une unité au plus, borné à 0                 |
| Ne pas poster un ticket de supplément d'agent                     | une mission comptée comme un message ; exact avec l'étage 2                                                    |
| Forger `X-Forwarded-For`                                          | `peer_ip` existant : lu seulement derrière les mandataires déclarés                                            |
| Envois simultanés avant le premier `Set-Cookie`                   | quelques unités gagnées, bornées par la limite par minute (20)                                                 |
| Remplir le magasin de clés                                        | une clé par jeton réellement admis, expirant en 48 h ; les requêtes sont déjà limitées par minute              |
| Rejouer une confirmation signée (une suite à 0 unité)             | liée à la conversation et au modèle, 15 min ; bornée par la limite par minute                                  |
| CSRF                                                              | `SameSite=Strict` et `same_origin` existant ; `POST /api/quota` passe par `guard_request`                      |
| Fuite par le jeton                                                | rien de personnel dedans ; `HttpOnly`, `Secure` en HTTPS, `Path=/api`                                          |
| Bloquer quelqu'un à tort                                          | chaque doute penche pour laisser passer : clé éphémère, magasin en panne, cookie illisible                     |

Ce que le quota sans compte garantit : un usage ordinaire est compté juste, et le coût du modèle hébergé est borné
par navigateur (étage 1) puis par adresse (étage 2). Il n'arrête pas un acteur déterminé : ce n'est pas son rôle.

## 13. Fichiers

- `birds/web/quota.py` : politique (`Policy`), jour et remise à zéro, jeton, coût d'une requête (`COSTS`), tickets,
  empreinte, magasin (`Store`, `MemoryStore`, `UpstashStore`, `Shared` et son coupe-circuit), compteur du relais.
  Pur et testable sans serveur.
- `birds/web/settings.py` : les variables du § 3.
- `birds/web/server.py` : admission dans `/api/chat`, événements `quota` du flux, `POST /api/quota`, champ `quota`
  de `/api/health`, plafond quotidien du relais, en-têtes dans `ApiError` et dans le gestionnaire d'erreurs.
- `birds/web/static/quota.js`, `quota-data.js`, `quota-i18n.js` ; `i18n.js` et `errors.js` (`error.quota_reached`) ;
  `app.js` (lecture du 429, garde dans `send`, message rendu à la zone de saisie, événement du flux) ; `turns.js`
  (une entrée) ; `app.css` (quatre règles).
- `site/securite.html`, `site/en/safety.html` (une phrase) ; `docs/WEB.md`, `docs/DEPLOY_VERCEL.md`, `docs/ROADMAP.md`.

Préparation des comptes : `Policy` est choisie par palier (`tier` : `anon` aujourd'hui ; `free`, `subscriber` demain
avec un identifiant de compte à la place de `id` et un magasin durable). Réponses HTTP, champ `/api/health` et
interface ne changent pas.

## 14. Tests

Tests d'abord. `pytest -q`, `ruff check birds tests scripts`, `node --test tests/js/*.mjs`, e2e concernés,
`scripts/trigger_bench.py` sans régression (le routage n'est pas touché).

`tests/test_quota.py` (unitaires, horloge injectée) :

- jeton : aller-retour ; falsifié, tronqué, d'un autre jour, expiré, signé par une autre clé → jeton neuf ;
- jour et remise à zéro dans `Europe/Paris`, y compris les deux changements d'heure ;
- coûts : message, régénération, `agent = "on"`, « Lancer », `agent_slice` et `approved` à 0 ;
- tickets : remboursement appliqué une fois, rejeu refusé, autre `id` ou autre jour refusé, jamais sous 0 ;
- empreinte : stable dans la journée, différente le lendemain, IPv6 au /64, l'adresse n'apparaît nulle part ;
- magasin (transport `httpx` simulé) : corps exact du `pipeline`, plafond par jeton, par adresse, réalignement
  du cookie, panne et délai → admis, coupe-circuit.

`tests/test_quota_api.py` (`TestClient`, modèle simulé) :

- 50 tours admis puis 429 `quota_reached` avec `Retry-After`, `RateLimit-*` et le corps du § 8 ; `rate_limited`
  inchangé ;
- un tour refusé par une validation (413, 422) ou par `rate_limited` ne compte pas ;
- erreur du modèle dans le flux → événement `quota`, `POST /api/quota` rembourse, le restant remonte ;
- sous-plafond d'agent : `on` → 429 de portée `agent` ; `auto` → tour en mode simple ; équipe en `auto` →
  ticket de supplément ;
- jamais de quota ni de cookie en démo, en mode `user`, en Bird local, avec la clé éphémère, avec les plafonds à 0 ;
- `/api/health` : `quota` conforme, `null` quand inactif, aucune fuite d'infrastructure (`tests/test_health_public.py`) ;
- attributs du cookie (`HttpOnly`, `SameSite=Strict`, `Path=/api`, `Secure` en HTTPS) ;
- relais : plafond quotidien, 429, pas de cookie ;
- aucune adresse dans les journaux (capture de la sortie).

`tests/js/quota.test.mjs` : seuil d'approche, singulier et pluriel, heure de retour (minuit, autre fuseau),
lecture des en-têtes `RateLimit-*`, état à partir du 429, FR et EN.

`tests/e2e/quota.spec.js` : contre le **vrai chemin serveur**. `tests/fixtures/quota_server.py` lance la vraie
application avec une clé stable, un modèle scripté, 6 messages et 1 mission par jour, et une route de test qui avance
l'horloge du quota. Vérifié à 360 px et 1280 px, clair et sombre, en français et en anglais : rien d'affiché loin de la
limite ; la ligne à l'approche (pluriel, singulier, `aria-live`) ; à la limite, la carte, le message resté dans la
zone de saisie, le bouton Bird local, aucune relance automatique ; le lendemain simulé ; un refus inattendu (dernier
message utilisé ailleurs) ; cookies bloqués ; remboursement d'un tour en panne ; carte du Mode Agent et « Envoyer en
mode simple ». Captures enregistrées et regardées.

Mesures notées dans `docs/measures/quota-2026-11-30.md` : latence d'admission de `/api/chat` avant et après
(sans magasin, puis avec), taille du cookie, résultats des suites.


## Base de Bird (Supabase, Paris) — ajout du 30/11/2026

Le compteur partagé (étage 2) peut aussi vivre dans la base de Bird : `BIRD_SUPABASE_URL` +
`BIRD_SUPABASE_SECRET_KEY` (prioritaires sur `KV_REST_API_*`). Mêmes commandes, appliquées en une transaction par la
fonction SQL `public.bird_quota` ; mêmes empreintes quotidiennes, aucune adresse en clair. Détails et migration :
`deploy/supabase/README.md`.


## 15. Comptes gratuits et mur d'inscription doux — ajout du 02/12/2026

Demande du propriétaire : « environ 10 messages sans compte, puis une invitation sympathique à créer un compte »
(comme TikTok ou Instagram laissent parcourir avant de proposer de s'inscrire). Code : `birds/web/accounts.py`,
`birds/web/static/account.js`, `account-data.js`, `account-i18n.js`, `account.css` ; base :
`deploy/supabase/migrations/0003_accounts.sql` ; tests : `tests/test_accounts.py` (Supabase simulé, aucun réseau),
`tests/js/account.test.mjs`, `tests/e2e/account.spec.js` (vrai serveur, `tests/fixtures/account_server.py`).

### Pourquoi 10 messages **par jour** plutôt qu'à vie

Un compte « à vie » demanderait un identifiant durable dans le navigateur : il contredirait la promesse publiée
(« un petit cookie technique […] s'efface chaque nuit », `site/securite.html`) et sortirait de l'exemption CNIL du
§ 11. Le même cookie quotidien suffit à l'effet voulu : un nouveau venu découvre Bird sur 10 messages, puis le compte
gratuit lui en donne dix fois plus. `BIRD_ANON_DAILY_MESSAGES` reste réglable.

### Parcours

| Moment                                  | Ce que voit la personne                                                                                                                                                         |
| --------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Loin de la limite                       | rien (la mention habituelle sous la zone de saisie)                                                                                                                              |
| 3 messages restants ou moins            | « Encore 3 messages sans compte · Créer un compte gratuit » (le lien ouvre le panneau du compte)                                                                                |
| Limite atteinte                         | une carte calme **dans la conversation** (pas de fenêtre modale) : « Continuez avec un compte gratuit », les avantages réels, l'adresse e-mail, « Recevoir mon code »          |
| « Envoyer » à la limite                 | aucun envoi ; la carte revient à l'écran, le champ e-mail prend le focus ; le message reste dans la zone de saisie                                                             |
| Code                                    | un champ à 6 chiffres (`autocomplete="one-time-code"`, clavier numérique, collage de « 123 456 » accepté, validation dès le 6ᵉ chiffre), « Changer d'adresse », renvoi après 30 s |
| Connecté                                | toast « Bienvenue ! Votre message est parti. » : le message gardé part aussitôt ; la carte disparaît                                                                           |
| Barre latérale                          | « Créer un compte », ou l'adresse connectée ; le panneau montre l'adresse, le palier, l'usage du jour (barres), la remise à zéro, « Se déconnecter », « Supprimer mon compte » |

La carte affiche les plafonds du palier `free` annoncés par le serveur (`/api/auth/me` → `offer`).
Sur le service hébergé avec synchronisation disponible, elle indique aussi avant la connexion
que l’historique de compte est activé par défaut. Les choix enregistrés sont conservés.
Les conversations commencées en visiteur ne sont pas importées. Quand la synchronisation
est indisponible, la carte indique que les conversations sont limitées à l’onglet. Voir [SYNC.md](SYNC.md).
La carte garde « Ou revenez à minuit » et « Passer sur Bird local · bêta ». Bird local, le mode sécurisé, la démo et le
point d'accès personnel n'ont toujours aucun plafond, et aucun mur.

### Serveur

- Le navigateur ne parle qu'à Bird (CSP stricte) : `POST /api/auth/start` (`{email}` → `POST /auth/v1/otp`,
  `create_user: true`), `POST /api/auth/verify` (`{email, code}` → `POST /auth/v1/verify`, `type: "email"`),
  `GET /api/auth/me`, `POST /api/auth/logout` (`POST /auth/v1/logout?scope=local`), `POST /api/auth/delete`
  (`{confirm: true}` → `bird_forget` puis `DELETE /auth/v1/admin/users/{id}` ; ordre inversé le 02/12/2026 pour que l'adresse et le portefeuille soient lus avant la cascade). Même origine exigée, réponses
  génériques : `start` répond `{"ok": true}` que l'adresse ait un compte ou non ; codes stables `invalid_email`,
  `invalid_code`, `busy` (429), `unavailable` (503).
- Limites : 5 demandes de code par minute et par adresse IP, 4 par heure et par e-mail ; 10 vérifications par minute
  et par adresse IP, 8 par 10 minutes et par e-mail (en mémoire de l'instance, au mieux sur serverless ; Supabase garde
  les siennes derrière).
- Session : cookie `bird_s` signé par Bird (HMAC dérivé de `BIRD_SIGNING_SECRET`), `HttpOnly; SameSite=Lax;
  Path=/api; Max-Age=30 jours; Secure` en HTTPS, qui contient l'identifiant, l'adresse, le palier et les jetons
  Supabase. Le jeton d'accès est rafraîchi par le serveur une minute avant son expiration (le cookie est réécrit sur
  la réponse, y compris celle d'un flux `/api/chat`). La personne est revérifiée auprès de Supabase
  (`GET /auth/v1/user`) au plus toutes les 2 minutes par instance : un compte supprimé ou déconnecté ailleurs perd sa
  session ensuite. Supabase injoignable : le cookie signé par Bird nomme encore la personne (chaque doute laisse
  travailler).
- Quota d'un compte : même mécanique et mêmes réponses qu'au § 8, comptées **par personne** dans
  `bird.usage_daily` par `public.bird_usage(uid, jour, dm, da, cap_m, cap_a)`, atomiquement (verrou de ligne, refus
  sans débit au-delà du plafond). Pas de cookie `bird_q`, pas de ticket : remboursement et mission décidée en « auto »
  sont appliqués en base par le serveur. Base en panne ou lente (1,5 s) : le tour passe (coupe-circuit de 30 s).
  `quota.tier` vaut `free` ou `pro`.
- Paliers (`bird.profiles.tier`) : `free` (`BIRD_USER_DAILY_MESSAGES` 100, `BIRD_USER_DAILY_AGENT` 10), `pro`
  (`BIRD_PRO_DAILY_MESSAGES` 1000, `BIRD_PRO_DAILY_AGENT` 100). Un palier inconnu compte comme `free`. Passer quelqu'un
  en `pro` : console `/admin` (`docs/ADMIN.md`), menu « Offre » (effet sous 2 minutes).
- Connexion sans e-mail : « Continuer avec Google / Microsoft » (`BIRD_SSO_PROVIDERS=google,azure`, `docs/SSO.md`),
  même session `bird_s`, même compte par adresse vérifiée ; le code par e-mail est alors masqué sauf `BIRD_AUTH_EMAIL=1`.
- `BIRD_ACCOUNTS=0` coupe les comptes ; ils sont aussi inactifs sans `BIRD_SUPABASE_URL` + `BIRD_SUPABASE_SECRET_KEY`
  ou avec une clé de signature éphémère. `/api/health` → `accounts: true|false`.
- Pour les autres modules (Bird AI Studio, livrables partagés) : `birds.web.accounts.current_user(request) -> User |
  None` et `require_user(request) -> User` (401 `signed_out`) ; `User` a `id` (= `auth.users.id`), `email`, `tier`.
  Modèle des tables par personne : `deploy/supabase/README.md`.

### RGPD

- Données : l'adresse e-mail (dans Supabase Auth, `auth.users`), une ligne de profil (palier, date de création, nom
  d'affichage facultatif, vide aujourd'hui), une ligne par jour d'usage (nombre de messages et de missions), effacée
  après 35 jours. **Aucune adresse IP stockée en clair** (les limites par adresse sont en mémoire, le compteur
  anonyme ne garde que des empreintes quotidiennes), aucune conversation, aucun contenu de message. Supabase Auth
  journalise de son côté les connexions (adresse IP comprise) dans ses journaux d'audit : à citer dans le registre.
- Base légale : exécution du service demandé (le compte), hébergement Supabase `eu-west-3` (Paris).
- Petite mention sur la carte et le panneau : « Bird garde votre adresse e-mail et le compte de vos messages du jour,
  rien d'autre : ni adresse IP, ni conversation. Supprimez votre compte quand vous voulez. »
- Suppression : « Supprimer mon compte » → `DELETE /auth/v1/admin/users/{id}` (clé secrète, côté serveur), qui
  efface `bird.profiles` et `bird.usage_daily` en cascade, puis `bird_forget` par sûreté. Le cookie est effacé.
- Journaux : jamais d'adresse, de code, de jeton ni d'identifiant (`{"event":"auth","step":…,"error":…}`).
- Bêta fermée de Bird local (`docs/LOCAL.md`) : la liste des adresses invitées (`bird.beta_access`, gérée par le
  propriétaire), la demande d'accès (identifiant, date, message facultatif) et, par machine installée, le hash d'un
  jeton, une étiquette (système), la date et le dernier jour d'usage. Effacés avec le compte (sauf l'invitation par
  adresse, que le propriétaire retire par `bird_beta_revoke`).
- Politique de confidentialité publiée le 02/12/2026 (`site/confidentialite.html`, `site/en/privacy.html`, servies
  sous `/a-propos/`) avec les conditions d'utilisation ; `tests/test_site_legal.py` y vérifie les durées de ce §.

### Réglages Supabase à faire par le propriétaire (tableau de bord)

Voir `deploy/supabase/README.md` § « Comptes » : modèle d'e-mail « Magic Link » avec `{{ .Token }}`, **SMTP
personnalisé** (l'envoi intégré de Supabase est limité à quelques e-mails par heure, réservé aux essais), URL du site,
limites de débit d'Auth (toutes les demandes viennent des adresses de Vercel).

## 16. Une enveloppe de crédits sans compte — ajout du 16/12/2026

### Avant

- Compte connecté (BirdCloud, `birds/web/cloud_usage.py`, `cloud_pricing.py`) : une enveloppe **mensuelle** de crédits
  (1 crédit = 1 € HT), débitée après chaque tour au coût mesuré — jetons d'entrée, en cache et de sortie au tarif
  publié du modèle (`bird_cloud_usage`), images comprises. Admission tant que le solde n'est pas nul ; la page ne
  voit qu'un pourcentage du mois.
- Visiteur sans compte : un **nombre de messages** par jour (2 sur Vercel) et de missions du Mode Agent, dans le
  cookie `bird_q` et le magasin partagé. L'interface, les conditions et la politique de confidentialité parlaient de
  « messages par jour ».

### Maintenant

| Sujet | Règle |
| ----- | ----- |
| Unité | micro-crédits (`Policy.credits`, `State.c`, champ `c` du cookie) ; 1 crédit = 1 000 000 |
| Enveloppe par défaut | **0,02 crédit par jour** sur le déploiement hébergé ; aucun plafond ailleurs sans variable |
| Coût d'un tour | comme un compte Découverte : jetons comptés × tarif publié du modèle hébergé (`bird35` / `bird-factory` du barème publié, lu une fois par minute ; à défaut 0,36 crédit par million de jetons en entrée et 2,16 en sortie, `quota.DEFAULT_RATES`) — `quota.turn_micros` |
| Admission | tant qu'il reste des crédits (`c < plafond`), comme pour un compte : un reste partiel ne refuse jamais le dernier tour |
| Réserve | 0,01 crédit (`HOLD_MICROS`) débité à l'admission dans le cookie et le magasin, puis **réglé au coût mesuré** avant « final » : le serveur ajuste le magasin et remet à la page un ticket signé (`c` = coût − réserve) pour le cookie |
| Rien de mesuré | jetons estimés, modèle scripté, brouillon du Studio, **0 jeton compté** (question de clarification, réponse fixe) : la réserve reste le coût du tour — un tour admis n'est jamais gratuit (`quota.settlement`) |
| Plancher | un tour mesuré coûte au moins 0,001 crédit (`MIN_TURN_MICROS`) |
| Tour en panne côté serveur | réserve rendue (même ticket que le remboursement d'origine) |
| Suite d'un tour (segments d'une mission) | `agent_slice`, `approved` / `denied`, reprise d'une boucle de travail : **même réserve et même règlement** que le premier segment. Sans crédits, le segment suivant est refusé (`429 quota_reached`, portée `credits`) avant tout appel au modèle : la mission s'arrête à la frontière d'un segment, le travail fait reste dans la conversation, l'état signé du segment n'est pas consommé et reprend quand les crédits reviennent |
| Remise à zéro | minuit, `BIRD_QUOTA_TZ` (inchangé : le cookie et les empreintes restent quotidiens, § 11) |
| Mode Agent | **aucun compteur de missions** (décision du propriétaire, 16/12/2026 : « tout en crédits, sans distinction ») : une mission consomme des crédits comme tout échange. `BIRD_ANON_DAILY_AGENT` et le champ `agent` du profil sont lus sans effet ; `quota.agent` vaut `null` pour un visiteur. Pour un compte en suivi mensuel, le plafond de missions était déjà neutralisé (`State.effective`) et le relevé mensuel couvre chaque segment (`ChatMeter` créé avec l'état du segment précédent) |
| Ce que lit la page pendant un tour | le solde **sans** la réserve du tour en cours (en-têtes `RateLimit-*` et premier événement `quota`) : un premier message n'affiche pas « Encore 50 % ». Le cookie, lui, porte déjà la réserve ; le solde réel arrive avec le règlement (événement `quota`, avec ticket s'il y a un écart, sans ticket si la réserve est le coût) |
| Refus | `429 quota_reached`, portée `credits` (ou `address`) ; `RateLimit-Limit` / `-Remaining` en micro-crédits |
| `/api/health` → `quota` | `credits: {limit, remaining, warn_at}` (micro-crédits), `messages: null` pour un visiteur |

**Pourquoi 0,02 crédit.** Au tarif du barème, un échange simple (≈ 8 000 jetons en entrée avec le contexte et les
outils, ≈ 1 000 en sortie) coûte ≈ 0,005 crédit ; un tour avec document ou outil (la « synthèse » de référence du
site : 20 000 en entrée, 2 000 en sortie) ≈ 0,0115 crédit. Deux échanges et un tour avec document font ≈ 0,0215 :
l'enveloppe les laisse passer tous les trois (le troisième est admis avec 0,01 restant), puis s'arrête. C'est
nettement moins que l'enveloppe mensuelle d'un compte Découverte (0,07 crédit dans la première révision du barème,
réglable dans la console), et c'est exactement ce que donnait l'ancien réglage de 2 messages à 0,01 crédit l'unité.

**Correspondance des variables.**

| Environnement | Enveloppe |
| ------------- | --------- |
| rien (Vercel) | 0,02 crédit par jour (2 unités × 0,01) |
| `BIRD_ANON_DAILY_MESSAGES=N` seul (production actuelle) | N × 0,01 crédit par jour ; `0` = pas de plafond |
| `BIRD_ANON_DAILY_CREDITS=x` | x crédits par jour ; l'emporte sur la ligne précédente ; `0` = pas de plafond |
| profil « Non connecté » de la console, une fois enregistré | **l'emporte sur les deux variables** : champ « Crédits par jour » (deux décimales, virgule ou point) |

Aucune variable n'est à poser en production : sans rien changer, l'enveloppe vaut 0,02 crédit.

**Réglage dans l'administration.** Comme les autres réglages d'offre, l'enveloppe se règle dans Abonnements → « Non
connecté » → Modifier : un champ « Crédits par jour » (`0,02`), validé (0 à 10 000, deux décimales au plus, 0 = sans
limite), affiché sur la carte (« 0,02 crédit par jour »). La valeur est rangée avec le profil, en centièmes de
crédit, dans la colonne qui portait son ancien nombre de messages (`bird.subscription_plans.messages` pour la ligne
`anon`) : aucune migration SQL, et un profil enregistré à l'époque des messages (N) vaut N × 0,01 crédit, soit
exactement ce qu'il donnait déjà — la limite effective ne change pas au déploiement. Tant que le profil n'a jamais été
enregistré, la base renvoie le défaut du déploiement (les variables ci-dessus, arrondies au centième supérieur ; la
valeur exacte de la variable reste appliquée). Le champ « missions » du profil n'existe plus dans le formulaire
(enregistré à 0).

**Protections, au moins aussi fortes qu'avant.** La réserve vaut l'ancienne unité : une page qui ne renvoie jamais
ses tickets paie 0,01 par tour, soit exactement l'ancien nombre de messages. Le magasin partagé reçoit le règlement
côté serveur (jamais par la page) : compteurs `bq:<jour>:c:<id>` (jeton) et `bq:<jour>:ic:<empreinte>` (adresse,
plafond = `BIRD_ANON_IP_FACTOR` × enveloppe), et un cookie en retard est réaligné sur lui. À côté des crédits d'une
adresse, un **plafond de tours par adresse** (`Policy.ip_turns` = `BIRD_ANON_IP_FACTOR` × l'enveloppe en centièmes,
soit 20 par jour par défaut, comme l'ancien plafond de messages par adresse) arrête les rafales de tours légers ;
c'est un garde-fou serveur, refusé en portée `address`, jamais affiché comme un nombre. Une réserve que le magasin
n'a pas enregistrée (magasin en panne à l'admission) n'en est jamais retirée au règlement : ses compteurs ne passent
pas sous zéro. La limite par minute et le plafond de flux simultanés sont inchangés. Un cookie écrit avant ce déploiement (sans
champ `c`) est lu à sa valeur en crédits (`m` × 0,01), pas comme un jour neuf.

**Interface.** Jamais un nombre de messages : loin de la limite, rien ; à l'approche (un cinquième de l'enveloppe, une
réserve au moins), « Encore 16 % de vos crédits du jour. » ou, avec les comptes, « Encore 16 % de vos crédits sans
compte · Créer un compte gratuit » ; à la limite, « Vous avez utilisé vos crédits du jour sans compte. Ils reviennent
à minuit. » ou la carte d'inscription (« Vous avez utilisé vos crédits offerts sans compte aujourd'hui. »). Avec le
suivi mensuel, l'offre du compte gratuit se dit « Des crédits offerts chaque mois ». Comme pour un compte, la page
montre une part, pas un solde chiffré.

**Laissé tel quel.** Les installations sans barème publié gardent, pour les comptes, leurs plafonds quotidiens en
messages (`BIRD_USER_DAILY_MESSAGES`, `bird_usage`) : l'unité y est réellement le message, et les droits des comptes
existants ne changent pas. Leurs libellés d'offre et de limite ne citent plus de nombre (« Une limite quotidienne plus
large », « Vous approchez de la limite du jour ») ; seuls le panneau Consommation quotidien de ces installations
(jauge et historique « Messages ») et les plafonds quotidiens de l'administration nomment encore le message. En
production (suivi mensuel), ils ne s'affichent pas. Sans compte, le panneau Compte indique « Crédits du jour : N %
restants ».

**Limites connues (revue du 16/12/2026), sans changement.** L'appel de suggestions de suites et l'appel de titre ne
sont pas comptés dans les crédits d'un visiteur (un par tour admis, bornés par la limite par minute). Un ticket que
la page ne renvoie jamais laisse la réserve entière dans le cookie : la page n'y gagne rien (elle paie 0,01 au lieu
du coût mesuré s'il était plus faible ; s'il était plus fort, le magasin partagé le sait et réaligne le cookie). Sans
magasin partagé, un tour lourd dont le ticket n'est pas renvoyé ne coûte que sa réserve. Un client qui coupe avant le
règlement garde la réserve débitée.

**Ce qui reste d'ancien.** Les installations sans suivi mensuel gardent pour les comptes leurs plafonds quotidiens
(messages et missions, `BIRD_USER_DAILY_*`, formulaire d'offre de l'administration, panneau Consommation quotidien,
bénéfice « N missions du Mode Agent par jour » de la carte d'inscription) : les retirer changerait les droits de
comptes existants. En production (suivi mensuel), rien de cela ne s'affiche ni ne refuse.

**Tests.** `tests/test_subscription_routes.py` (défaut, priorité de l'administration, profil enregistré en messages,
validation), `tests/test_quota.py` (variables, coût d'un tour, admission, cookie ancien, ticket, magasin),
`tests/test_quota_api.py` (réserve, règlement au coût mesuré, tour lourd, ticket non renvoyé rattrapé par le magasin,
estimation, remboursement), `tests/js/quota.test.mjs`, `tests/js/account.test.mjs`, `tests/e2e/quota.spec.js`,
`tests/e2e/account.spec.js`. Captures regardées (360 px et bureau, clair et sombre) le 16/12/2026.
