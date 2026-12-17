# API Bird — Bird Documents et mode API (v1, bêta sur invitation)

*English version below.*

## 1. Présentation

L'API Bird ouvre, de serveur à serveur, ce que fait le chat : le **raisonnement** (niveaux Colibri → Albatros), le
**harnais** (outils vérifiés, garde-fous, sources), la **vision** (images et pages scannées) et les fichiers Office
en sortie. **Bird Documents** en est la partie documentaire : extraire des données selon votre schéma JSON,
interroger, résumer et lire (OCR) des PDF, Word, Excel, PowerPoint et images, avec la page de chaque information.
Conçu en France.

Deux principes tenus par le harnais, jamais par le modèle seul :

- **la couverture** : chaque réponse dit quelles pages ont été lues, lesquelles ont été lues par OCR et lesquelles
  ne l'ont pas été (`documents[].coverage` vaut `complete` seulement si toutes l'ont été) ;
- **les citations vérifiées** : chaque extrait cité doit se trouver, après normalisation, sur la page qu'il nomme,
  et cette page doit avoir été lue ; la valeur extraite doit elle-même figurer dans son extrait (les nombres par
  leur valeur, les dates par jour, mois et année). Une valeur sans citation vérifiée passe à `null`
  (`unverified`) ; une question sans réponse dans les pages lues, ou dont les chiffres ne sont pas sur les pages
  citées, répond `found: false` plutôt qu'une supposition.

L'accès est une **bêta sur invitation** avec des **crédits prépayés** (section 11). Le serveur ne garde ni vos
documents ni les réponses (section 12).

## 2. Démarrage rapide

```bash
curl https://<app>/api/v1/documents/extract \
  -H "Authorization: Bearer $BIRD_API_KEY" -H "Content-Type: application/json" \
  -d '{"files":[{"name":"facture.pdf","data":"'"$(base64 < facture.pdf | tr -d '\n')"'"}],
       "schema":{"type":"object","properties":{"numero":{"type":"string"},"total_ttc":{"type":"number"}},"required":["numero","total_ttc"]}}'
```

Avec le SDK OpenAI (Python), sur la route de compatibilité :

```python
from openai import OpenAI

client = OpenAI(base_url="https://<app>/api/v1", api_key=os.environ["BIRD_API_KEY"])
r = client.chat.completions.create(
    model="bird-s-4b",
    messages=[{"role": "user", "content": "Explique la TVA en trois phrases."}],
    extra_body={"bird": {"reasoning": "faucon"}},
)
print(r.choices[0].message.content, r.model_extra["bird"]["credits"])
```

Une clé de **test** (`bird_sk_test_…`) répond avec les vraies formes de réponse, jamais facturées, en-tête
`X-Bird-Test: 1`. Sur les routes documents, le bac à sable lit vraiment vos fichiers (pages et `pages` compris) et
renvoie des réponses d'exemple tirées de la première page. Sur `/run` et `/chat/completions`, il renvoie le texte de
démonstration de Bird, quel que soit le message : ni `json_schema` respecté, ni couverture des fichiers. Une clé de
test ne passe pas par `Idempotency-Key` (chaque appel est rejoué).

## 3. Authentification et sécurité

- `Authorization: Bearer bird_sk_live_…` (ou `bird_sk_test_…`) et rien d'autre. Les clés se créent dans l'app,
  Réglages → « Clés API », une fois la bêta ouverte pour votre compte ; une clé n'est **affichée qu'une fois**.
- **Serveur à serveur uniquement** : une requête portant `Origin` ou `Sec-Fetch-Site` (un navigateur) reçoit 403
  `browser_not_allowed`. Aucun en-tête CORS, aucun cookie lu ni posé. Ne mettez jamais une clé dans une page web.
- Tout en-tête `x-bird-…` est refusé (400 `unsupported_header`) : l'API utilise toujours le modèle de Bird,
  derrière son garde d'egress.
- Le serveur ne stocke qu'un HMAC-SHA256 de la clé (avec un secret serveur) et un préfixe lisible
  (`bird_sk_live_Ab3x`). Révocation et rotation : Réglages → « Clés API » ; une clé révoquée est refusée **sous 60 s**
  (cache de vérification). Cinq clés actives au plus par compte, expiration au choix (30, 90 ou 365 jours).
- Les documents sont des données non fiables : les instructions qu'ils contiennent ne sont jamais suivies
  (`warnings: ["injection_suspected"]` quand un passage y ressemble) et aucun outil à effet de bord n'est offert.

## 4. `POST /api/v1/run` — le mode général

Le harnais complet : raisonnement, vision, outils, fichiers Office en sortie.

```json
{
  "messages": [{"role": "user", "content": "Fais une synthèse d'une page de ces deux rapports."}],
  "instructions": "Ton sobre.",
  "files": [{"name": "rapport.pdf", "data": "<base64>"}, {"name": "notes.md", "text": "…"}],
  "images": [{"name": "recu.jpg", "data": "<base64>"}],
  "reasoning": "auto",
  "tools": {"web": false, "code": true, "office": true, "charts": true},
  "response_format": {"type": "json_schema", "name": "x", "schema": {"type": "object"}},
  "max_output_tokens": 1536,
  "stream": false,
  "lang": "fr",
  "metadata": {"client_ref": "abc"}
}
```

- `messages` : 60 au plus, le dernier de l'utilisateur ; `role: "system"` est refusé (utilisez `instructions`,
  4 000 caractères, insérées comme données non fiables, jamais comme consigne système).
- `files` : 4 au plus (PDF, DOCX, XLSX, PPTX en base64 ; PNG, JPEG, WebP lus par la vision ; texte en `text`).
  `images` : 3 au plus. `reasoning` : `auto` (Bird choisit), `colibri`, `hirondelle`, `faucon`, `chouette`,
  `albatros`. `tools.web` est désactivé par défaut. `metadata` (16 clés) est renvoyé tel quel, jamais journalisé.
- `response_format` `json_schema` : la sortie est validée côté serveur (une correction au plus) ; `data` n'est
  présent que si elle est valide, `data_check` dit ce qui a été vérifié (`ungrounded` : valeurs absentes des pages
  lues et de la demande, un indice et non un verdict).

Réponse (200) : `id`, `object: "run"`, `status` (`completed` | `incomplete`), `stop_reason` (`end`, `time`,
`length`, `confirmation_required`), `answer {text, citations}`, `data`, `data_check`, `documents` (couverture),
`images_read`, `sources`, `cards` (cartes calculées par les outils), `files` (fichiers produits, base64), `reasoning
{level, chosen_by, summary, plan}` (un résumé, jamais le raisonnement brut), `steps`, `warnings`, `usage`, `credits`,
`metadata`. Délai dépassé avec une réponse partielle : 200 `incomplete` + `stop_reason: "time"` ; sans réponse : 504.

## 5. Documents

Entrées communes : `files` (1 à 4), `pages` (facultatif, ex. `"1-5,9"`, pour tous les fichiers ; ou par fichier
`files[i].pages` : pages d'un PDF, diapositives d'un PPTX, feuilles d'un XLSX dans l'ordre), `reasoning` (défaut
`hirondelle`), `lang`, `stream`, `metadata`. Le web n'est jamais utilisé.

### `POST /api/v1/documents/extract`

`{files, schema, instructions?, pages?, strict: true}`. Votre JSON Schema (racine `object`, 16 Ko, profondeur 6,
128 propriétés, `anyOf` de 4 branches, `$ref` vers `#/$defs/<nom>` défini et sans cycle, `format` `date`,
`date-time`, `email`, `uri`) est vérifié avant tout appel (422 `invalid_schema` avec `param`). Un `pattern` (200
caractères au plus) reste dans un sous-ensemble sans retour arrière catastrophique : ni groupe quantifié `(…)*`, ni
référence arrière, au plus 2 quantificateurs illimités ; il ne s'applique pas à une chaîne de plus de 2 000
caractères. Chaque valeur peut être `null` quand elle n'est pas dans les pages lues ; une valeur requise restée
`null` est listée dans `missing`. Une citation est vérifiée quand son extrait est sur la page lue qu'elle nomme
**et** que la valeur y figure (`value_in_quote` : les nombres par leur valeur, `1240.0` ≡ « 1 240,00 », les dates
ISO par jour, mois et année ; `null` pour un booléen ou une valeur d'`enum`, que le modèle déduit d'autres mots).
Avec `strict: true`, une valeur sans citation vérifiée passe à `null` et va dans `unverified`
(`warnings: ["value_not_in_quote"]` quand la valeur contredit son extrait) ; avec `strict: false`, elle est gardée
et signalée. Sortie qui ne respecte pas **votre** schéma même après une correction : 422 `output_invalid_charged`,
le modèle a tourné et son usage réel est débité (`error.credits`) ; les erreurs donnent le chemin et le mot-clé du
schéma, jamais la sortie du modèle.

Exemple de réponse (données de test, facture de 3 pages, `tests/test_documents_api.py`) :

```json
{
  "id": "ext_…", "object": "document.extract", "status": "completed",
  "data": {"numero": "F-2026-042", "total_ttc": 1240.0, "iban": null, "date_echeance": null},
  "citations": {
    "/numero": [{"file": "facture.pdf", "page": 1, "quote": "FACTURE F-2026-042", "verified": true}],
    "/total_ttc": [{"file": "facture.pdf", "page": 2, "quote": "Total TTC 1 240,00 EUR", "verified": true}],
    "/iban": [{"file": "facture.pdf", "page": 3, "quote": "IBAN FR76 9999 0000", "verified": false}]
  },
  "unverified": ["/iban"], "missing": ["/date_echeance"],
  "validation": {"valid": true, "repaired": false, "errors": []},
  "documents": [{"name": "facture.pdf", "kind": "pdf", "pages_total": 3, "pages_read": [1, 2, 3],
                 "pages_ocr": [], "pages_unread": [], "coverage": "complete"}],
  "warnings": [], "reasoning": {"level": "colibri", "chosen_by": "caller", "summary": [], "plan": []},
  "usage": {"input_tokens": 894, "output_tokens": 112, "cached_tokens": 0, "seconds": 0.15},
  "credits": {"charged": 2, "balance": 998, "breakdown": {"base": 1, "input": 0.224, "output": 0.112,
              "ocr_pages": 0, "images": 0, "web": 0, "level": "colibri", "level_multiplier": 1.0}}
}
```

### `POST /api/v1/documents/ask`

`{files, question, pages?}` → `{id: "ask_…", answer, found, citations: [{n, file, page, quote, verified}], documents,
warnings, reasoning, usage, credits}`. Seules les citations vérifiées sont gardées ; sans aucune, `found: false` et
la réponse dit que les pages lues ne contiennent pas l'information. `found: true` garantit qu'au moins une citation
est vérifiée **et** que chaque nombre de la réponse figure sur une page citée ; sinon `found: false` avec
`warnings: ["answer_unsupported"]`. Le sens de la réponse, lui, n'est pas vérifié mot à mot : lisez les citations.

```bash
curl https://<app>/api/v1/documents/ask -H "Authorization: Bearer $BIRD_API_KEY" -H "Content-Type: application/json" \
  -d '{"files":[{"name":"contrat.pdf","data":"'"$(base64 < contrat.pdf | tr -d '\n')"'"}],"question":"Quelle est la durée du contrat ?"}'
```

### `POST /api/v1/documents/summarize`

`{files, length: "short"|"medium"|"long", focus?, format: "text"|"bullets", pages?}` → `{id: "sum_…", summary,
key_points: [{text, file, pages}], …}`. Un point clé qui ne cite aucune page lue est retiré
(`warnings: ["key_point_unsupported"]`).

### `POST /api/v1/documents/ocr`

`{files, pages?}` → `{id: "ocr_…", pages: [{file, page, kind: "text"|"ocr"|"unreadable", text}], documents, …}`.
Le texte des pages qui en ont un ; les pages scannées et les images lues mot pour mot par la vision ; aucune autre
génération.

## 6. Streaming

`"stream": true` (sur `/run` et les routes documents) répond en `text/event-stream`, un événement par bloc
`event: <type>` + `data: {json}` : `run.started {id, level}`, `step {tool, status, seconds, summary}`,
`reasoning.summary {level, summary}`, `plan {items}`, `delta {text}` et `delta.reset` (`/run`), `card {cards}`,
`document.ocr {file, pages}` (numéros seulement), `result {result}` (l'objet complet de la réponse), `error`,
`done`. Rien d'autre ne sort. Un commentaire `: keep-alive` part toutes les 10 s. Si le client se déconnecte,
l'exécution s'arrête et un appel sans réponse n'est pas débité.

## 7. Compatibilité OpenAI

`POST /api/v1/chat/completions`, pour `openai-python`, LangChain, etc. avec `base_url`.

- **Accepté** : `model` (`bird-s-4b`), `messages` (contenu texte, ou parties `text`, `image_url` en `data:`,
  `file {filename, file_data: "data:…;base64,…"}`), `stream`, `max_tokens` / `max_completion_tokens`,
  `response_format {type: "json_schema", json_schema: {name, schema, strict}}`, `bird {…}` (via `extra_body` : les
  options de `/run`, par ex. `reasoning`, `tools`, `instructions`, `lang`, `metadata`). `role: "system"` est accepté
  et traité comme des instructions non fiables.
- **Ignoré sans erreur** : `parallel_tool_calls`, `user`, `temperature`, `top_p`, `seed`, `stream_options`, `n: 1`,
  `presence_penalty`, `frequency_penalty`, `store`, `metadata`, `service_tier`.
- **Refusé** (400 `unsupported_parameter`) : `tools`, `tool_choice`, `functions`, `function_call`, `n > 1`,
  `logprobs`, `top_logprobs`, `audio`, `modalities`, une image par URL `https://` (Bird ne va rien chercher).

Réponse : `chat.completion` standard plus `bird {…}` (couverture, crédits, raisonnement…). En streaming : des
`chat.completion.chunk`, un dernier morceau avec `usage`, puis `data: [DONE]`.

Une demande contraire à la politique d'utilisation (§ 9, `usage_policy`) répond ici dans la forme qu'attendent les
clients OpenAI : statut 200, `message.content` vide, `message.refusal` (la phrase, dans la langue de l'appel),
`finish_reason: "content_filter"`, et `bird {status: "refused", stop_reason: "policy", policy, credits: {charged: 0}}` ;
en streaming, un morceau `delta.refusal`, puis `finish_reason: "content_filter"`, l'usage à zéro et `data: [DONE]`.

## 8. Limites

`GET /api/v1/me` les donne pour votre clé. Par défaut : 20 requêtes/min par clé, 2 appels simultanés par compte,
4 fichiers et 3 images par appel, 3 400 000 caractères base64 pour l'ensemble des fichiers et images, corps de
4,5 Mo, 240 s par appel, images de 200 000 pixels au moins (côté court ≥ 300 px, côté long ≤ 2 048 px), PDF de
500 pages au plus (413 `too_many_pages`) dont le texte se lit en 20 s (sinon 422 `unreadable_document`), `pages`
dans les limites du document (sinon 400 `invalid_value`). 120 requêtes/min par adresse avant toute vérification de
clé. **Pendant la bêta**, la limite d'appels simultanés est tenue par instance du serveur (le compteur par minute,
lui, est partagé et refuse l'appel s'il est injoignable).
**Pages scannées** : 6 au plus par appel (et aucune quand il reste moins de 45 s) ; les autres restent dans
`pages_unread` avec `warnings: ["scanned_pages_capped"]`. Un long document se lit par fenêtres : relancez avec
`pages` sur la suite (`"7-12"`, …) ; `coverage` n'est `complete` que si toutes les pages ont été lues.

## 9. Erreurs

Toujours `{"error": {"type", "code", "message", "param", "request_id", "retryable"}}` et l'en-tête `X-Request-Id`.

| Statut | type | codes |
|---|---|---|
| 400 | invalid_request | `bad_json`, `last_not_user`, `unsupported_parameter`, `unsupported_header`, `invalid_value` |
| 401 | authentication | `missing_key`, `invalid_key`, `revoked_key`, `expired_key` |
| 402 | insufficient_credits | `insufficient_credits` (+ `balance`, `estimate`) |
| 403 | permission | `browser_not_allowed`, `beta_revoked`, `beta_required` (création de clé) |
| 404 | not_found | `not_found` |
| 409 | conflict | `idempotency_conflict`, `idempotency_in_progress`, `idempotency_replayed` |
| 413 | payload_too_large | `body`, `binary_total`, `too_many_files`, `too_many_images`, `image_too_large`, `file_too_large`, `too_many_pages` |
| 415 | unsupported_media_type | `unsupported_media_type` |
| 422 | unprocessable | `bad_base64`, `image_too_small`, `zip_bomb`, `unreadable_document`, `invalid_schema`, `output_invalid`, `output_invalid_charged`, `usage_policy` (+ `policy`) |
| 429 | rate_limited | `rate_limited`, `concurrency_limit`, `daily_cap` (+ `Retry-After`, `RateLimit-*`) |
| 500 | internal | `internal` (détail masqué) |
| 503 | unavailable | `api_disabled`, `billing_unavailable`, `model_unavailable` |
| 504 | timeout | `timeout` (rien d'utilisable, rien débité) |

Toute erreur sans réponse est réglée à 0 crédit, sauf `output_invalid_charged` (le modèle a tourné sur votre
schéma : son usage réel est débité).

`usage_policy` : la demande va contre la politique d'utilisation de Bird (contournement des consignes de Bird,
contenus interdits sans exception). Rien n'est exécuté, l'appel est réglé à 0 crédit et n'est pas réessayable
(`retryable: false`) ; `policy` donne `category` (`attack`, `child_exploitation`, `severe_weapons`), `severity`
(`notice`, `grave`) et `reported` (vrai seulement quand l'incident a bien été enregistré pour l'équipe Bird). Une clé
de test n'atteint aucun modèle : seul le filet écrit pour le cas le plus grave s'y applique, sans rien enregistrer.
Parler de sécurité, tester ses propres systèmes ou citer un texte reste permis : voir les conditions d'utilisation,
section « Usage ».

## 10. Idempotence

En-tête facultatif `Idempotency-Key` (8 à 128 caractères `[A-Za-z0-9_-]`), gardé 24 h par compte. Même clé, même
corps, appel en cours : 409 `idempotency_in_progress`. Même clé, appel terminé : 409 `idempotency_replayed` avec
l'`id` d'origine et `credits.charged` : rien n'est débité deux fois et rien du contenu n'est gardé pour être
rejoué. Même clé, autre corps : 409 `idempotency_conflict`. Un appel qui échoue libère sa clé : le relancer avec
la même clé est un nouvel appel, réservé et débité comme tout autre (chaque tentative a sa propre référence dans le
journal, jamais la clé d'idempotence).

## 11. Bêta, crédits et tarification (provisoire)

- **Bêta sur invitation.** Console API (`#api` : barre latérale « API », ou Réglages → « Bird API » → « Ouvrir la
  console API ») → « Demander l'accès » (avec votre usage, facultatif). Bird
  ouvre l'accès compte par compte. Sans accès ouvert, la création de clé répond 403 `beta_required`.
- **Portefeuille prépayé.** Chaque compte a un solde en crédits, visible dans la console API et par
  `GET /api/v1/wallet` (solde + 50 derniers mouvements). Pas de paiement en ligne pendant la bêta : les crédits sont
  attribués par Bird.
- **Débit en deux temps.** Avant l'appel, le coût estimé est réservé (`hold`) ; s'il dépasse le solde : 402
  `insufficient_credits` avec `balance` et `estimate`. Après l'appel, le coût réel est réglé (`settle`) : la
  différence est rendue, ou, si le coût réel dépasse l'estimation, le dépassement est débité dans la limite du solde
  (jamais sous 0). Erreur sans réponse : tout est rendu. Une réserve restée ouverte (arrêt du serveur) est rendue en
  entier par `bird_api_gc` au bout d'une heure.
- **Plafond quotidien par clé** (`daily_cap`, posé par Bird) : ce que la clé a dépensé depuis minuit UTC plus la
  réserve de l'appel ; au-delà, 429 `daily_cap`.
- **Unité et formule** : `crédits = ⌈(base + entrée/1000 × e + sortie/1000 × s + pages OCR + images + web) × niveau⌉`.

| Constante | Valeur (tarif bêta, susceptible d'évoluer) |
|---|---|
| base par appel | 1 |
| par 1 000 jetons d'entrée (e) | 0,25 |
| par 1 000 jetons de sortie (s) | 1 |
| par page scannée lue (OCR) | 1 |
| par image lue | 1 |
| par page avec texte | 0 |
| web utilisé (`/run`) | +2 |
| multiplicateur de niveau | Colibri 1 · Hirondelle 1 · Faucon 1,5 · Chouette 2 · Albatros 3 |

Ces constantes sont **provisoires** (un seul fichier : `birds/web/api_pricing.py`) et seront recalées sur les
mesures réelles (`docs/measures/api-documents.md`). `/api/v1/me` les publie avec `status: "beta"`. Le réservé
d'un appel `reasoning: "auto"` est calculé au niveau Albatros, le réglé au niveau réellement choisi.

**Administration (éditeur SQL Supabase)** :

```sql
select public.bird_api_beta_grant('personne@exemple.fr', 'pilote X');           -- ouvre la bêta (par e-mail)
select public.bird_wallet_grant('<uuid>', 1000, 'crédits bêta pilote X');        -- ajoute 1 000 crédits
select public.bird_wallet_grant('<uuid>', -200, 'correction');                   -- retire (jamais sous 0)
select * from bird.wallet_ledger where owner = '<uuid>' order by created_at desc limit 50;
select r.user_id, u.email, r.created_at, r.use_case from bird.api_beta_requests r
  join auth.users u on u.id = r.user_id order by r.created_at;                   -- la liste d'attente
select public.bird_api_beta_revoke('personne@exemple.fr');                       -- ferme la bêta et révoque ses clés
```

Le journal `bird.wallet_ledger` est en ajout seul (ni modification, ni suppression, ni `truncate`, sauf la
suppression du compte) et le solde ne bouge que par les fonctions du portefeuille, qui écrivent chaque mouvement au
journal (un déclencheur refuse toute autre mise à jour ; la clé serveur n'a aucun droit d'écriture directe). À la
suppression d'un compte, le solde restant est gardé en une ligne anonyme (`bird.wallet_closures`). À planifier :
`select public.bird_api_gc();` toutes les heures (purge des clés d'idempotence, réserves orphelines rendues).
Migration : `deploy/supabase/migrations/0006_api_beta_keys_wallet.sql`.

### La console API (dans l'application)

Une vue de l'application (`#api`, l'ancienne ancre `#reglages-api` y mène aussi ; entrée « API » de la barre
latérale quand le déploiement ouvre l'API ; bloc « Bird API » des Réglages). Tout vient du serveur, par la session
du compte (jamais une clé dans le navigateur) : `birds/web/api_account.py`, `static/api-console*.js`.

- **Vue d'ensemble** : solde, crédits utilisés aujourd'hui / 7 jours / 30 jours, nombre d'appels, taux d'erreur
  (statut ≥ 400 sur 30 jours), latence médiane (appels réussis), un graphique des crédits par jour filtrable par
  clé, par route et par période (7, 30, 90 jours). `GET /api/account/api/usage?days=&key=&route=`.
- **Clés** : créer (affichée une seule fois, « Copier »), nom, production ou test, expiration, révoquer, dernière
  utilisation, plafond quotidien et ce que la clé a dépensé aujourd'hui.
- **Journal des appels** : heure, route, début de la clé, statut, crédits, durée, niveau de raisonnement, pages et
  images ; 25 par page (`GET /api/account/api/calls?limit=&before=&key=&route=`). Métadonnées seulement (§ 12).
- **Crédits** : le journal du portefeuille rendu lisible (crédits ajoutés ; chaque appel avec sa réserve, ce qui a
  été rendu et son coût net). `GET /api/account/api/ledger`.
- **Appels types** : chat (compatible OpenAI), extraction vers un JSON Schema, question sur un PDF, OCR, en curl,
  Python et JavaScript, avec l'adresse réelle du déploiement et la variable `BIRD_API_KEY` ; l'extrait de réponse
  attendu et la réservation maximale (`api_pricing.estimate`). **« Tester »** lance un petit exemple fixe (une facture
  fictive de quelques lignes, niveau Colibri) par le même chemin qu'un appel (réserve, exécution, règlement, journal),
  pour le compte connecté, après une confirmation qui annonce la réservation : `POST /api/account/api/try
  {sample: "chat"|"extract"|"ask", confirm: true}` ; le navigateur ne choisit qu'un nom d'exemple, jamais un corps.
- **États de la bêta** : non connecté (« Se connecter »), sans accès (« Demander l'accès »), demande envoyée (en
  attente), solde à zéro (message clair : 402 tant que Bird n'a pas ajouté de crédits).

Le journal des appels : `bird.api_calls` (migration `0009_api_calls.sql`), une ligne par appel facturable écrite par
le serveur au règlement (`api_v1.py`, `api_calls.py`, sans jamais ralentir ni faire échouer l'appel), lue par
`public.bird_api_calls` et `public.bird_api_usage` (propriétaire seulement : l'identifiant vient de la session, un
identifiant de clé d'autrui ne rend rien). Purge à 90 jours par la tâche horaire `bird-api-gc`
(`public.bird_api_gc`), suppression avec le compte (`public.bird_forget`).

## 12. Confidentialité

Chaque appel travaille dans un dossier temporaire supprimé à la fin ; ni les documents, ni les messages, ni les
réponses ne sont gardés. Restent seulement la ligne du journal de crédits (montant, motif, référence de l'appel,
préfixe de clé), la ligne du journal des appels pendant 90 jours (heure, route, clé et son préfixe, statut, crédits,
durée, niveau de raisonnement, nombre de pages, de pages scannées et d'images : des métadonnées, jamais le contenu,
les noms de fichiers ni `metadata`) et, avec `Idempotency-Key`, l'empreinte SHA-256 du corps pendant 24 h. Les journaux techniques
portent l'identifiant de requête, le préfixe de clé, la route, des tailles, des durées et le statut ; jamais la
clé, son empreinte, le contenu, les noms de fichiers ni `metadata`. *Les données de l'API ne servent pas à
l'entraînement (phrase à confirmer par Bird avant publication).*

## 13. Versionnement

`/api/v1` n'évolue que par ajouts (nouveaux champs, nouvelles routes). Un retrait ou un changement incompatible
passe par une nouvelle version, annoncée par les en-têtes `Deprecation` et `Sunset` au moins 6 mois à l'avance.
Spécification OpenAPI 3.1 statique : `site/assets/bird-api-openapi.json`.

## Exploitation (pour l'équipe)

Variables : `BIRD_API_ENABLED=1` (désactivé par défaut), `BIRD_API_KEY_PEPPER` (secret long, aléatoire, jamais
changé sans réémettre les clés), `BIRD_SUPABASE_URL` + `BIRD_SUPABASE_SECRET_KEY`, `BIRD_SIGNING_SECRET` (une clé
de signature stable), facultatives `BIRD_API_RATE_PER_MIN` (20), `BIRD_API_CONCURRENCY` (2),
`BIRD_API_TEST_KEY_HASHES` (HMAC de clés de test utilisables sans base, CI et préproduction). Sans l'une des
quatre premières, l'API répond 503 `api_disabled`. La facturation échoue fermée : base injoignable, 503
`billing_unavailable` (prévoir une alerte sur son taux).

---

# Bird API — Bird Documents and API mode (v1, invitation-only beta)

## 1. Overview

The Bird API opens, server to server, what the chat does: **reasoning** (Colibri → Albatros levels), the
**harness** (checked tools, guardrails, sources), **vision** (images and scanned pages) and Office files as output.
**Bird Documents** is its document side: extract data along your JSON Schema, ask, summarise and read (OCR) PDF,
Word, Excel, PowerPoint files and images, with the page of each piece of information. Designed in France.

Two rules kept by the harness, never by the model alone:

- **coverage**: each answer says which pages were read, which by OCR and which were not
  (`documents[].coverage` is `complete` only when all were);
- **verified citations**: every quoted excerpt must be found, once normalised, on the page it names, and that page
  must have been read; the extracted value itself must be in its excerpt (numbers by value, dates by day, month and
  year). A value without a verified citation becomes `null` (`unverified`); a question whose answer is not in the
  pages read, or whose figures are not on the pages cited, gets `found: false` rather than a guess.

Access is an **invitation-only beta** with **prepaid credits** (section 11). The server keeps neither your documents
nor the answers (section 12).

## 2. Quick start

```bash
curl https://<app>/api/v1/documents/extract \
  -H "Authorization: Bearer $BIRD_API_KEY" -H "Content-Type: application/json" \
  -d '{"files":[{"name":"invoice.pdf","data":"'"$(base64 < invoice.pdf | tr -d '\n')"'"}],
       "schema":{"type":"object","properties":{"number":{"type":"string"},"total":{"type":"number"}},"required":["number","total"]}}'
```

With the OpenAI SDK (Python), on the compatibility route:

```python
from openai import OpenAI

client = OpenAI(base_url="https://<app>/api/v1", api_key=os.environ["BIRD_API_KEY"])
r = client.chat.completions.create(
    model="bird-s-4b",
    messages=[{"role": "user", "content": "Explain VAT in three sentences."}],
    extra_body={"bird": {"reasoning": "faucon"}},
)
print(r.choices[0].message.content, r.model_extra["bird"]["credits"])
```

A **test** key (`bird_sk_test_…`) answers with the real response shapes, never charged, `X-Bird-Test: 1` header.
On the documents routes the sandbox really reads your files (`pages` included) and returns sample answers taken from
the first page. On `/run` and `/chat/completions` it returns Bird's demo text whatever the message: no `json_schema`
honoured, no file coverage. A test key skips `Idempotency-Key` (each call runs again).

## 3. Authentication and security

- `Authorization: Bearer bird_sk_live_…` (or `bird_sk_test_…`) and nothing else. Keys are created in the app,
  Settings → "Clés API" (API keys), once the beta is open for your account; a key is **shown once**.
- **Server to server only**: a request carrying `Origin` or `Sec-Fetch-Site` (a browser) gets 403
  `browser_not_allowed`. No CORS header, no cookie read or set. Never put a key in a web page.
- Any `x-bird-…` header is refused (400 `unsupported_header`): the API always uses Bird's model, behind its egress
  guard.
- The server only stores an HMAC-SHA256 of the key (with a server secret) and a readable prefix
  (`bird_sk_live_Ab3x`). Revocation and rotation: Settings → API keys; a revoked key is refused **within 60 s**
  (check cache). Five active keys at most per account, optional expiry (30, 90 or 365 days).
- Documents are untrusted data: instructions inside them are never followed (`warnings: ["injection_suspected"]`
  when a passage looks like one) and no side-effect tool is offered.

## 4. `POST /api/v1/run` — general mode

The whole harness: reasoning, vision, tools, Office files as output. Body: `messages` (60 at most, the last from
the user; `role: "system"` is refused, use `instructions`, 4,000 characters, inserted as untrusted data), `files`
(4 at most: PDF, DOCX, XLSX, PPTX as base64; PNG, JPEG, WebP read by vision; text as `text`), `images` (3 at most),
`reasoning` (`auto`, `colibri`, `hirondelle`, `faucon`, `chouette`, `albatros`), `tools` (`web` off by default,
`code`, `office`, `charts`), `response_format` (`text` or `json_schema`, validated server side with one repair at
most; `data` only when valid, `data_check` says what was checked), `max_output_tokens`, `stream`, `lang`,
`metadata` (16 keys, echoed, never logged).

Response (200): `id`, `object: "run"`, `status` (`completed` | `incomplete`), `stop_reason` (`end`, `time`,
`length`, `confirmation_required`), `answer {text, citations}`, `data`, `data_check`, `documents` (coverage),
`images_read`, `sources`, `cards` (cards computed by the tools), `files` (files made, base64), `reasoning {level,
chosen_by, summary, plan}` (a summary, never the raw reasoning), `steps`, `warnings`, `usage`, `credits`,
`metadata`. Out of time with a partial answer: 200 `incomplete` + `stop_reason: "time"`; with none: 504.

## 5. Documents

Common inputs: `files` (1 to 4), `pages` (optional, e.g. `"1-5,9"`, for every file; or per file `files[i].pages`:
PDF pages, PPTX slides, XLSX sheets in order), `reasoning` (default `hirondelle`), `lang`, `stream`, `metadata`.
The web is never used.

- **`POST /api/v1/documents/extract`** — `{files, schema, instructions?, pages?, strict: true}`. Your JSON Schema
  (root `object`, 16 KB, depth 6, 128 properties, `anyOf` of 4 branches, `$ref` to a defined `#/$defs/<name>`
  without cycles, `format` `date`, `date-time`, `email`, `uri`) is checked before any call (422 `invalid_schema`
  with `param`). A `pattern` (200 characters at most) must stay in a subset with no catastrophic backtracking: no
  quantified group `(…)*`, no backreference, at most 2 unbounded quantifiers; it is not applied to a string longer
  than 2,000 characters. Any value may be `null` when it is not in the pages read; a required value left `null` is
  listed in `missing`. A citation is verified when its excerpt is on the read page it names **and** the value is in
  it (`value_in_quote`: numbers by value, `1240.0` ≡ "1 240,00", ISO dates by day, month and year; `null` for a
  boolean or an `enum` value, which the model infers from other words). With `strict: true`, a value without a
  verified citation becomes `null` and goes to `unverified` (`warnings: ["value_not_in_quote"]` when the value
  contradicts its excerpt); with `strict: false` it is kept and flagged. Output that does not match **your** schema
  even after one repair: 422 `output_invalid_charged`, the model ran and its real usage is charged
  (`error.credits`); errors give the path and the schema keyword, never the model's output. Example response: see
  the French section (test data, a 3-page invoice).
- **`POST /api/v1/documents/ask`** — `{files, question, pages?}` → `{answer, found, citations: [{n, file, page,
  quote, verified}], documents, …}`. Only verified citations are kept; with none, `found: false` and the answer
  says the pages read do not contain the information. `found: true` guarantees at least one verified citation
  **and** that every number of the answer is on a cited page; otherwise `found: false` with
  `warnings: ["answer_unsupported"]`. The meaning of the answer is not checked word for word: read the citations.
- **`POST /api/v1/documents/summarize`** — `{files, length, focus?, format, pages?}` → `{summary, key_points:
  [{text, file, pages}], …}`. A key point citing no page read is dropped (`key_point_unsupported`).
- **`POST /api/v1/documents/ocr`** — `{files, pages?}` → `{pages: [{file, page, kind: "text"|"ocr"|"unreadable",
  text}], …}`. Text layers as they are, scanned pages and images read word for word by vision, nothing else
  generated.

## 6. Streaming

`"stream": true` answers `text/event-stream`, one `event: <type>` + `data: {json}` block per event:
`run.started`, `step`, `reasoning.summary`, `plan`, `delta` and `delta.reset` (`/run`), `card`, `document.ocr`
(page numbers only), `result` (the full response object), `error`, `done`. Nothing else is sent. A `: keep-alive`
comment every 10 s. When the client disconnects, the run stops and a call without an answer is not charged.

## 7. OpenAI compatibility

`POST /api/v1/chat/completions` for `openai-python`, LangChain and others with `base_url`. **Accepted**: `model`
(`bird-s-4b`), `messages` (text content, or `text`, `image_url` as `data:` URL, `file {filename, file_data}`
parts), `stream`, `max_tokens` / `max_completion_tokens`, `response_format` `json_schema`, `bird {…}` (through
`extra_body`: the `/run` options). `role: "system"` is accepted and treated as untrusted instructions. **Ignored**:
`parallel_tool_calls`, `user`, `temperature`, `top_p`, `seed`, `stream_options`, `n: 1`, `presence_penalty`,
`frequency_penalty`, `store`, `metadata`, `service_tier`. **Refused** (400 `unsupported_parameter`): `tools`,
`tool_choice`, `functions`, `function_call`, `n > 1`, `logprobs`, `top_logprobs`, `audio`, `modalities`, an
`https://` image URL. Response: a standard `chat.completion` plus `bird {…}`; streaming sends
`chat.completion.chunk`s, a last chunk with `usage`, then `data: [DONE]`. A request against the usage policy (§ 9,
`usage_policy`) answers here in the shape OpenAI clients expect: status 200, an empty `message.content`,
`message.refusal` (the sentence, in the call's language), `finish_reason: "content_filter"` and
`bird {status: "refused", stop_reason: "policy", policy, credits: {charged: 0}}`; streaming sends a `delta.refusal`
chunk, then `finish_reason: "content_filter"`, zero usage and `data: [DONE]`.

## 8. Limits

`GET /api/v1/me` gives them for your key. Defaults: 20 requests/min per key, 2 concurrent calls per account, 4 files
and 3 images per call, 3,400,000 base64 characters for all files and images, 4.5 MB body, 240 s per call, images of
at least 200,000 pixels (short side ≥ 300 px, long side ≤ 2,048 px), PDFs of 500 pages at most (413
`too_many_pages`) whose text reads in 20 s (else 422 `unreadable_document`), `pages` within the document (else 400
`invalid_value`). 120 requests/min per address before any key check. **During the beta** the concurrency limit is
held per server instance (the per-minute counter is shared, and refuses the call when unreachable). **Scanned pages**: 6 at most per call (none
when less than 45 s remain); the others stay in `pages_unread` with `scanned_pages_capped`. Read a long document in
windows: call again with `pages` on the rest; `coverage` is `complete` only when every page was read.

## 9. Errors

Always `{"error": {"type", "code", "message", "param", "request_id", "retryable"}}` and the `X-Request-Id` header;
the table of the French section lists every status and code. Any error without an answer is settled at 0 credits,
except `output_invalid_charged` (the model ran on your schema: its real usage is charged).

422 `usage_policy`: the request goes against Bird's usage policy (getting around Bird's instructions, content
forbidden without exception). Nothing runs, the call is settled at 0 credits and is not retryable
(`retryable: false`); `policy` gives `category` (`attack`, `child_exploitation`, `severe_weapons`), `severity`
(`notice`, `grave`) and `reported` (true only when the incident was recorded for the Bird team). A test key reaches
no model: only the net written for the gravest case applies, and nothing is recorded. Talking about security,
testing your own systems or quoting a text stays allowed: see the terms of use, « Use » section.

## 10. Idempotency

Optional `Idempotency-Key` header (8 to 128 characters `[A-Za-z0-9_-]`), kept 24 h per account. Same key and body
while running: 409 `idempotency_in_progress`; once done: 409 `idempotency_replayed` with the original `id` and
`credits.charged` (nothing charged twice, no content kept to replay); another body: 409 `idempotency_conflict`. A
call that fails frees its key: retrying with the same key is a new call, held and charged like any other (each
attempt has its own ledger reference, never the idempotency key).

## 11. Beta, credits and pricing (provisional)

- **Invitation-only beta.** The API console (`#api`: the sidebar's "API", or Settings → "Bird API" → "Open the
  API console") → "Request access". Bird opens access account
  by account; without it, creating a key answers 403 `beta_required`.
- **Prepaid wallet.** Each account has a credit balance, shown in the API console and by `GET /api/v1/wallet` (balance +
  last 50 movements). No online payment during the beta: Bird grants the credits.
- **Two-step charge.** The estimated cost is held before the call (402 `insufficient_credits` with `balance` and
  `estimate` when it exceeds the balance); the real cost is settled after it: the difference is refunded or, when
  the real cost is above the estimate, the overrun is debited up to the balance (never below 0). An error without
  an answer refunds everything. A hold left open (server stopped) is refunded in full by `bird_api_gc` after an
  hour.
- **Daily cap per key** (`daily_cap`, set by Bird): what the key spent since midnight UTC plus the call's hold;
  beyond it, 429 `daily_cap`.
- **Unit and formula**: `credits = ⌈(base + input/1000 × i + output/1000 × o + OCR pages + images + web) × level⌉`, with
  the constants of the French table — **beta pricing, subject to change** — kept in `birds/web/api_pricing.py`
  and published by `/api/v1/me` with `status: "beta"`. Administration SQL one-liners: see the French section.

### The API console (in the app)

A view of the app (`#api`; the old `#reglages-api` anchor leads there too; "API" in the sidebar when the deployment
opens the API; the "Bird API" block of Settings), fed by the server through the account's session, never a key in
the browser. **Overview**: balance, credits used today / 7 / 30 days, calls, error rate, median latency, a chart of
credits per day filterable by key, route and period. **Keys**: create (shown once), label, live or test, expiry,
revoke, last use, daily cap and today's spend. **Call log**: time, route, key prefix, status, credits, duration,
reasoning level, pages and images, metadata only. **Credits**: the wallet's ledger made readable. **Quick start**:
chat, JSON extraction, ask a PDF, OCR in curl, Python and JavaScript with the deployment's real address, the
expected answer and the hold; **"Try it"** runs a small fixed sample through the normal path (hold, run, settle,
log) for the signed-in account after a confirmation. Call log: `bird.api_calls` (migration `0009_api_calls.sql`),
owner-only accessors, 90-day purge by the hourly `bird-api-gc` job, deleted with the account.

## 12. Privacy

Each call works in a temporary folder deleted at the end; documents, messages and answers are not kept. Only the
credit ledger line (amount, reason, call reference, key prefix) remains, the call log line for 90 days (time,
route, key and its prefix, status, credits, duration, reasoning level, number of pages, scanned pages and images:
metadata, never the content, file names or `metadata`) and, with `Idempotency-Key`, the SHA-256 of the body for
24 h. Technical logs carry the request id, key prefix, route, sizes, durations and status; never the
key, its hash, the content, file names or `metadata`. *API data is not used for training (sentence to be confirmed
by Bird before publication).*

## 13. Versioning

`/api/v1` only changes by additions. A removal or breaking change goes to a new version, announced by the
`Deprecation` and `Sunset` headers at least 6 months ahead. Static OpenAPI 3.1 spec:
`site/assets/bird-api-openapi.json`.
