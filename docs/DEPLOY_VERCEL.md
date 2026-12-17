# Déployer Bird sur Vercel

Vercel n'héberge **que l'interface et le harnais d'agent** (pas de GPU, pas de modèle). Le modèle tourne ailleurs, derrière une API compatible OpenAI (`/v1/completions`), et se branche par des variables d'environnement. Sans rien configurer, le site démarre en **mode démo** (réponses écrites à l'avance, étiquetées « démo »).

Ce guide distingue ce qui a été **vérifié** (dans la documentation, ou localement avec `vercel build`) de ce qui ne le sera **qu'au premier vrai déploiement**. Aucun déploiement réel n'a été fait depuis cet environnement.

## 1. Déployer la démo (5 minutes)

1. Sur vercel.com : **Add New… → Project**, puis importez le dépôt GitHub.
2. Réglages du projet :
   - **Root Directory** : `./` (la racine du dépôt).
   - **Application Preset** : `FastAPI` (détecté automatiquement).
   - **Build Command**, **Output Directory**, **Install Command** : laissez vides (valeurs par défaut).
   - Version de Python : rien à régler, Vercel prend 3.12 d'après `pyproject.toml`.
3. **Environment Variables** : aucune pour la démo.
4. **Deploy**.
5. Ouvrez l'adresse fournie : l'écran d'accueil s'affiche, l'en-tête indique « Bird S 4B · démo ». Cliquez un des quatre exemples : la réponse arrive mot à mot, avec ses étapes et son reçu d'empreinte. `…/api/health` doit répondre `"backend": "demo"`.

Ce que le dépôt contient pour cela :

| Fichier            | Rôle                                                                                                        |
| ------------------ | ----------------------------------------------------------------------------------------------------------- |
| `app.py`           | Point d'entrée : variable `app` (FastAPI) dans un emplacement par défaut.                                   |
| `pyproject.toml`   | `[tool.vercel] entrypoint = "app:app"` et dépendances **légères** (`[project].dependencies`).               |
| `vercel.json`      | Durée maximale de la fonction (300 s) et fichiers exclus du paquet.                                         |
| `.vercelignore`    | Liste blanche : seuls `app.py`, `birds/`, `pyproject.toml`, `requirements.txt`, `vercel.json` sont envoyés. |
| `requirements.txt` | Miroir des dépendances légères, pour d'autres hébergeurs (Vercel lit `pyproject.toml`).                     |

## 2. Variables d'environnement

À saisir dans **Settings → Environment Variables**, puis **redéployer** (une variable ne s'applique qu'aux déploiements suivants).

| Nom                                                                     | Obligatoire ?                               | Exemple                                                  | Effet                                                                                                                               |
| ----------------------------------------------------------------------- | ------------------------------------------- | -------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------- |
| `BIRD_BASE_URL`                                                         | pour le vrai modèle                         | `https://xxxx.eu-west-1.aws.endpoints.huggingface.cloud` | Adresse de l'API du modèle, avec ou sans `/v1`. Absente : mode démo.                                                                |
| `BIRD_MODEL`                                                            | avec la précédente                          | `bird`                                                   | Valeur du champ `model` envoyée au serveur.                                                                                         |
| `BIRD_API_KEY`                                                          | si l'API est protégée                       | `hf_…`                                                   | Envoyée en `Authorization: Bearer …`. Jamais renvoyée au navigateur ni journalisée.                                                 |
| `BIRD_SIGNING_SECRET`                                                   | **recommandé dès qu'un modèle est branché** | 32 caractères aléatoires                                 | Signe les demandes d'autorisation et les URL d'images du web (`/api/img`). Sans elle, une clé est dérivée de `BIRD_API_KEY` (ou, en démo, de l'identifiant du déploiement). |
| `BIRD_ACCESS_CODE`                                                      | conseillé sur une adresse publique          | `un-code-a-partager`                                     | Code demandé une fois dans l'interface pour utiliser le modèle (pas la démo).                                                       |
| `BIRD_ADMIN_CODE`                                                       | facultatif                                  | `un-code-long-et-prive`                                  | Ouvre `GET /api/health/full` (en-tête `X-Bird-Admin`) : modèle servi, backend, hôtes, moteurs de recherche. Sans lui, la route répond 404 ; `/api/health` reste public et ne dit rien de l'infrastructure. Avec 16 caractères au moins, ouvre aussi la console `/admin` (`docs/ADMIN.md`). |
| `BIRD_ADMIN_EMAILS` | facultatif | `proprietaire@askbird.io` | Adresses (virgules) dont le compte connecté ouvre la console `/admin` (comptes activés). La première reçoit aussi les messages « Nous écrire » sans `BIRD_CONTACT_TO`. `docs/ADMIN.md`. |
| `BIRD_RESEND_API_KEY` | facultatif | `re_…` (secret) | « Nous écrire » (`birds/web/contact.py`) : chaque message est aussi envoyé par e-mail au propriétaire via l'API HTTPS de Resend (`api.resend.com`, par le garde d'egress), l'adresse de la personne en `reply_to`. Sans elle, les messages sont seulement dans la console (`/admin`, onglet Contact, migration `0017_contact_messages.sql`). Jamais renvoyée au navigateur ni journalisée. |
| `BIRD_CONTACT_TO` | facultatif | `proprietaire@askbird.io` | Destinataire des messages « Nous écrire » (défaut : la première de `BIRD_ADMIN_EMAILS`). Jamais dans une page. |
| `BIRD_CONTACT_FROM` | facultatif | `Bird <contact@askbird.io>` | Expéditeur vérifié chez Resend (défaut `Bird <onboarding@resend.dev>`, l'expéditeur d'essai de Resend, qui n'écrit qu'à l'adresse du compte Resend). |
| `BIRD_SEARXNG_URL`                                                      | non                                         | `https://searx.exemple.org`                              | Moteur SearXNG (format JSON activé). **Prioritaire** sur tous les autres moteurs (voir § 2 bis).                                    |
| `BIRD_SEARXNG_URL_2`, `BIRD_SEARXNG_URL_3` (ou `BIRD_SEARXNG_URLS`) | non | `https://searx-2.exemple.org` | Autres instances SearXNG : Bird fait tourner l'instance de tête et lance la suivante si la première est lente ou faible (docs/SEARCH.md). |
| `BIRD_SEARXNG_KEY` | non | (secret) | Clé de la porte devant SearXNG (`deploy/searxng-gate`), envoyée dans `X-Bird-Search-Key`. Jamais journalisée. |
| `BIRD_SEARCH_BUDGET_S` | non | `9` | Budget de temps d'une recherche web, tous moteurs compris (2 à 30 s). |
| `BIRD_BRAVE_API_KEY`                                                    | non                                         | `BSA…`                                                   | Clé de l'API Brave Search, utilisée si SearXNG n'est pas configuré. Jamais renvoyée au navigateur ni journalisée.                  |
| `BIRD_TAVILY_API_KEY`                                                   | non                                         | `tvly-…`                                                 | Clé Tavily, utilisée si ni SearXNG ni Brave ne sont configurés.                                                                     |
| `BIRD_SEARCH_DEFAULT`                                                   | non                                         | `none`                                                   | Par défaut `wikipedia` : sans clé, la recherche passe par l'API de Wikipédia. `none` masque l'outil de recherche.                   |
| `BIRD_CONTACT`                                                          | conseillé                                   | `https://bird.exemple.org` ou une adresse mail            | Contact mis dans le User-Agent envoyé à Wikipédia (exigé par sa politique). Par défaut : l'adresse de production Vercel.            |
| `BIRD_WIKIMEDIA_ENTERPRISE_USER`, `BIRD_WIKIMEDIA_ENTERPRISE_PASSWORD` | non | compte gratuit Wikimedia Enterprise | Active le dernier recours Wikipédia (API On-demand, 50 000 consultations par mois) quand l'API Action et l'API REST refusent toutes deux. Connexion côté serveur, jeton gardé 24 h en mémoire ; jamais journalisés ni renvoyés. |
| `BIRD_WIKIMEDIA_ENTERPRISE_TOKEN` | non | jeton d'accès | À la place des deux précédentes : un jeton copié du tableau de bord (valable 24 h). |
| `BIRD_KIWIX_URL`, `BIRD_KIWIX_BOOK` | non | `https://bird-kiwix.up.railway.app` | Copie hébergée de Wikipédia (kiwix-serve, voir `deploy/kiwix/`) interrogée **avant** Wikipédia ; les sources restent Wikipédia, CC BY-SA. |
| `BIRD_HISTORY_TOKENS`                                                   | non                                         | `6000`                                                   | Budget (estimé) des tours précédents renvoyés au modèle à chaque message. Voir docs/HARNESS.md § 9.                                 |
| `BIRD_HISTORY_MSG_TOKENS`                                               | non                                         | `3168`                                                   | Plafond d'un message passé (début et fin gardés).                                                                                   |
| `BIRD_CACHE_SALT`                                                       | non                                         | `off`                                                    | Par défaut, un sel de cache par conversation (le préfixe d'une conversation n'est jamais réutilisé par une autre). `off` : cache partagé. |
| `BIRD_MAX_TOKENS`                                                       | non                                         | `1536`                                                   | Tokens par génération (une présentation complète demande de la place).                                                              |
| `BIRD_WH_PER_1K_OUT`, `BIRD_WH_PER_1K_IN`                               | non                                         | `0.10`, `0.006`                                          | Wh pour 1 000 tokens écrits / lus (non cachés), service complet : l'**estimation** d'énergie par défaut. Voir docs/WEB.md.          |
| `BIRD_ENERGY_METHOD`                                                    | non                                         | `tokens`, `power_time` ou `off`                          | `tokens` par défaut. `power_time` (sur demande) : ancienne borne haute puissance × durée du flux : jusqu'à 5 à 15 fois trop haute avec regroupement, ~1,5 fois si la carte sert une requête à la fois. |
| `BIRD_GPU_WATTS`, `BIRD_GPU_LABEL`, `BIRD_PUE`                          | non                                         | `72`, `NVIDIA L4 (72 W TDP)`, `1.0`                      | Seulement avec `BIRD_ENERGY_METHOD=power_time` : puissance nominale du GPU et PUE.                                                  |
| `BIRD_REFERENCE_WH_PER_QUERY`, `BIRD_REFERENCE_LABEL`, `BIRD_REFERENCE_SOURCE` | non                                  | `0.3`, `un grand assistant`, `https://…`                 | Référence d'énergie par requête pour la comparaison du compte rendu. Les trois sont nécessaires ; `off` masque la comparaison.    |
| `BIRD_COMPARE_CLASSES`, `BIRD_ACTIVE_PARAMS_B`                          | non                                         | `grand modèle dense:400,grand modèle à experts:40`, `4`  | Classes de modèles (paramètres actifs, en milliards) pour la comparaison théorique du calcul par token.                             |
| `BIRD_PIN_DNS`                                                          | non                                         | `0`                                                      | Uniquement derrière un proxy de sortie qui filtre lui-même : `read_page` passe alors par le proxy. Laisser vide sur Vercel.         |
| `BIRD_ALLOW_USER_ENDPOINT`                                              | non                                         | `0` ou `1`                                               | Autorise « Mon endpoint » dans les réglages. Par défaut : oui **seulement si** `BIRD_BASE_URL` est absente.                         |
| `BIRD_ENDPOINT_ALLOWED_HOSTS`                                           | non                                         | `*.exemple.org`                                          | Hôtes acceptés pour « Mon endpoint », en plus de `*.endpoints.huggingface.cloud`.                                                   |
| `BIRD_GRID_INTENSITY`                                                   | non                                         | `56`                                                     | g CO₂e/kWh du lieu où tourne le modèle. Sans elle, aucun CO₂ n'est affiché.                                                         |
| `BIRD_WH_PER_1K_TOKENS`, `BIRD_CALIBRATION_SOURCE`                      | non                                         | `0.4`, `mesure interne du 3 mars`                        | Votre étalonnage d'énergie ; affiché comme **estimé**, avec sa source.                                                              |
| `BIRD_EQUIVALENT_LABEL`, `BIRD_EQUIVALENT_WH`, `BIRD_EQUIVALENT_SOURCE` | non                                         | `ampoule LED 10 W pendant 1 h`, `10`, `10 W × 1 h`       | Équivalence du quotidien dans la vue Empreinte. Les trois sont nécessaires.                                                         |
| `BIRD_MAX_SECONDS` | non | `260` | Temps de travail du chat en secondes, dans la limite de la fonction. |
| `BIRD_RATE_LIMIT`                                                       | non                                         | `20`                                                     | Requêtes par minute et par adresse IP (0 : désactivé). Voir § 5.                                                                    |
| `BIRD_ANON_DAILY_CREDITS`                                               | non                                         | absent (0,02 crédit par la variable suivante)            | Enveloppe quotidienne d'un visiteur sans compte sur le modèle hébergé, en crédits (« 0.02 ») et par navigateur ; comptée comme celle d'un compte (jetons au tarif publié). 0 : pas de plafond. Absente : dérivée de `BIRD_ANON_DAILY_MESSAGES`. Simple défaut : le champ « Crédits par jour » du profil « Non connecté » de l'administration l'emporte dès qu'il est enregistré. Au-delà, la carte « Continuez avec un compte gratuit » (comptes activés). Voir `docs/QUOTAS.md` § 16. |
| `BIRD_ANON_DAILY_MESSAGES`                                              | non                                         | `2`                                                      | Ancienne unité, conservée : chaque unité vaut 0,01 crédit par jour (`2` = 0,02 crédit ; 0 : pas de plafond). Par défaut sur Vercel seulement ; ailleurs, aucun plafond sans variable. |
| `BIRD_ANON_DAILY_AGENT`                                                 | non                                         | `2`                                                      | Sans effet depuis le 16/12/2026 : plus de compteur de missions, le Mode Agent consomme les crédits du jour. |
| `BIRD_ANON_IP_FACTOR`                                                   | non                                         | `10`                                                     | Avec le compteur partagé : plafond par adresse = ce facteur × le plafond par navigateur (0 : aucun). |
| `BIRD_QUOTA_TZ`                                                         | non                                         | `Europe/Paris`                                           | Fuseau de la remise à zéro du quota (minuit). |
| `BIRD_RELAY_DAILY`                                                      | non                                         | `300`                                                    | Recherches relayées par jour et par adresse pour les Bird locaux (0 : aucun plafond). |
| `UPSTASH_REDIS_REST_URL`, `UPSTASH_REDIS_REST_TOKEN`                    | non                                         | posées par l'intégration Upstash                         | Compteur partagé optionnel du quota (Upstash Redis, API REST ; `KV_REST_API_URL` / `KV_REST_API_TOKEN` sont lues aussi). Sans elles : le cookie signé seul. |
| `BIRD_SUPABASE_PUBLISHABLE_KEY` | recommandé avec les comptes | absent | Clé **publishable** du projet Supabase (`sb_publishable_…`, Project Settings → API Keys). Utilisée par le **serveur** pour les appels Auth de la personne (envoi et vérification du code, rafraîchissement, `GET /auth/v1/user`) ; jamais envoyée au navigateur. Absente : le serveur utilise la clé secrète à la place (fonctionne, mais la clé publishable est la voie documentée par Supabase). |
| `BIRD_ACCOUNTS` | non | `1` | Comptes gratuits (connexion par code e-mail, `docs/QUOTAS.md` § 15). Actifs dès que `BIRD_SUPABASE_URL` et `BIRD_SUPABASE_SECRET_KEY` sont posées et la clé de signature stable ; `0` les coupe (le quota sans compte reste). |
| `BIRD_CODE_STORE` | non | `auto` | Où vivent les projets de code (`docs/CODE_PROJECTS.md` § Stockage) : `supabase` (table + bucket privé `code-projects`, migration `0015_code_projects.sql`, archives scellées par `BIRD_DATA_KEY`) ou `disk` (`BIRD_CODE_DIR`, sinon dossier temporaire). `auto` : Supabase sur Vercel quand `BIRD_SUPABASE_URL`, `BIRD_SUPABASE_SECRET_KEY` et `BIRD_DATA_KEY` sont posées. Quotas : `BIRD_CODE_MAX_PROJECTS` (`500`), `BIRD_CODE_QUOTA_MB` (`200`), `BIRD_CODE_PROJECT_MB` (`45`) ; durée `BIRD_CODE_TTL_DAYS` (`30`). |
| `BIRD_SSO_PROVIDERS` | non | absent | Connexion « Continuer avec Google / Microsoft » (`docs/SSO.md`) : `google,azure` (`apple` possible). Seuls ces fournisseurs ont un bouton ; les comptes marchent alors **sans SMTP**. |
| `BIRD_AUTH_EMAIL` | non | absent | Code par e-mail : proposé sans fournisseur SSO, masqué dès que `BIRD_SSO_PROVIDERS` est posé ; `1` garde les deux (SMTP branché), `0` le coupe. |
| `BIRD_USER_DAILY_MESSAGES` | non | `100` | Messages par jour d'un compte gratuit (palier `free`) ; `0` : pas de plafond. |
| `BIRD_USER_DAILY_AGENT` | non | `10` | Missions du Mode Agent par jour d'un compte gratuit. |
| `BIRD_PRO_DAILY_MESSAGES`, `BIRD_PRO_DAILY_AGENT` | non | `1000`, `100` | Plafonds du palier `pro` (posé à la main dans `bird.profiles.tier`). |
| `BIRD_LOCAL_BETA` | non | `closed` sur Vercel | Bird local en bêta fermée : installation, scripts et recherche relayée réservés aux personnes connectées et invitées (`docs/LOCAL.md` § Bêta fermée). `open` : comme avant. |
| `BIRD_LOCAL_BETA_EMAILS` | non | absent | Adresses invitées sans passer par la base (amorçage), séparées par des virgules. |
| `BIRD_IMG_RATE_LIMIT`                                                   | non                                         | `60`                                                     | Requêtes `/api/img` par minute et par adresse IP, fenêtre séparée (0 : désactivé).                                                  |
| `BIRD_IMAGE_TTL`                                                        | non                                         | `604800`                                                 | Durée de validité (secondes) d'une URL d'image du web signée (7 jours).                                                             |
| `BIRD_MODEL_LABEL`                                                      | non                                         | `Bird S 4B`                                              | Nom affiché dans l'interface.                                                                                                       |

## 2 bis. La recherche web, sans serveur à exploiter

`web_search` est **toujours** proposé au modèle : le harnais choisit le premier moteur configuré, dans cet ordre.

| Ordre | Moteur | Variable | Pour | Contre |
| ----- | ------ | -------- | ---- | ------ |
| 1 | SearXNG | `BIRD_SEARXNG_URL` | Méta-moteur libre, aucun compte, vos propres réglages | Un serveur à héberger et à maintenir ; le format JSON doit être activé |
| 2 | Brave Search API | `BIRD_BRAVE_API_KEY` | Vrai moteur web, résultats récents, extraits supplémentaires, simple (une clé, un en-tête `X-Subscription-Token`) | Compte et quota ; l'offre gratuite est limitée en requêtes par seconde et par mois |
| 3 | Tavily | `BIRD_TAVILY_API_KEY` | API pensée pour les agents, extraits déjà nettoyés | Compte et crédits ; un service de plus entre vous et le web |
| 4 | Wikipédia (défaut) | aucune | Aucun compte, aucune clé, usage serveur prévu par Wikimedia | Encyclopédique : bon pour les faits, définitions, organisations ; **mauvais pour l'actualité, les prix, les taux** |

- **Architecture, budgets, secours, diagnostic et redéploiement de SearXNG : `docs/SEARCH.md`.** En bref : un budget de
  9 s pour toute la recherche, deux instances SearXNG « hedged » puis Brave puis Wikipédia ; une réponse faible
  (moins de 3 résultats, un seul domaine, hors sujet) est fusionnée avec le moteur suivant (RRF) au lieu d'être
  passée telle quelle ; un moteur qui échoue deux fois est mis de côté 120 s (ou son `Retry-After`) ; chaque étape est
  tracée (« SearXNG (blocage) → Brave Search (quota) → Wikipédia ») ; les résultats sont gardés 20 min en mémoire.
- Le modèle choisit la fraîcheur (`recency` : day, week, month, year) et peut donner une seconde formulation
  (`alt_query`) ; la langue et le pays sont transmis à chaque moteur (`fr-FR`, `country=FR`, `ui_lang`).
- Wikipédia : API Action, puis API REST sur **toute** panne (429/403/5xx, délai, page HTML, `maxlag`), puis Wikimedia
  Enterprise pour un titre (donné par `opensearch`). Règles Wikimedia 2026 respectées : User-Agent avec contact,
  3 requêtes simultanées au plus, `Retry-After` respecté, jamais de répartition sur plusieurs User-Agent. Mesures :
  `docs/measures/wikipedia-resilience-2026-11-29.md`, `docs/measures/search-2026-12-02.md`.
- Brave : pays, langue d'interface et fraîcheur transmis ; 429 mensuel → « quota » et Brave mis de côté jusqu'à la
  remise à zéro ; 429 par seconde → une relance seulement s'il reste du budget ; 401/403 → « clé refusée ». L'offre
  gratuite a été remplacée en février 2026 par un crédit mensuel de 5 $ (environ 1 000 requêtes), avec attribution
  exigée : Brave n'est appelé que quand SearXNG est faible ou en panne.
- **CGU** : scraper Google, Bing, Qwant ou Yahoo, même à travers SearXNG, est contraire à leurs conditions
  d'utilisation : un risque commercial pour un produit. **Le jeu de moteurs de production de notre SearXNG (Bing,
  Yahoo) est dans ce cas** : un risque accepté provisoirement, avec un responsable et une échéance (fin T1 2027,
  `docs/ROADMAP.md`, « Recherche sous licence »). La voie durable est sous licence et deviendra le niveau principal :
  API Brave, Staan (index Qwant/Ecosia, API en libre-service, moteur français), API Mojeek, Marginalia ; pour les
  faits publics français, data.gouv et recherche-entreprises (déjà dans les outils open data). Jamais de solveur de
  CAPTCHA, de proxys « gris » ni de rotation de User-Agent.
- Production au 02/12/2026 : ni Tavily ni Kiwix ne sont configurés ; la chaîne réelle est SearXNG (×2) → Brave →
  Wikipédia (+ Enterprise).
- L'interface dit quel moteur a répondu (badge sur l'étape, trace dans son détail, Réglages → Outils disponibles).
- Les garde-fous de `read_page` ne changent pas (adresses publiques seulement, DNS épinglé, 2 Mo, délais) ; il lit
  aussi les PDF (8 Mo, 30 pages, sans OCR). Les moteurs, eux, sont appelés à une adresse fixée par l'exploitant.

## 3. Brancher un Inference Endpoint Hugging Face

### Ce que l'endpoint doit servir

Le **modèle Bird fusionné** (poids complets dans un dépôt Hugging Face), ou un **fichier GGUF** pour le moteur llama.cpp. **Cet export n'est pas encore fait** : aujourd'hui le projet produit un adaptateur LoRA, pas un modèle fusionné ni un GGUF. C'est une étape à part, préalable à tout ce qui suit.

L'endpoint doit exposer **`/v1/completions`** (complétion à partir d'une invite brute, avec `stream: true`) : le harnais met lui-même en forme l'invite avec le gabarit de Qwen3.5 (copie du fichier officiel dans `birds/harness/chat_template.jinja`) et lit lui-même les appels d'outils.

### Quel moteur

- **vLLM** : recommandé par la documentation de Hugging Face, qui indique que TGI est en maintenance depuis le 11/12/2025 et conseille vLLM ou SGLang à la place.
- **llama.cpp** : sélectionné automatiquement quand le dépôt contient un GGUF ; expose une API compatible OpenAI ; adapté à une version quantifiée (plus petite, moins chère).
- **Non vérifié** : la prise en charge de l'architecture Qwen3.5 par la version de vLLM ou de llama.cpp installée sur les Endpoints. Consultez la liste des modèles pris en charge par le moteur avant de créer l'endpoint ; si le modèle ne se charge pas, les journaux de l'endpoint le diront.

Taille d'instance : un modèle de 4 milliards de paramètres pèse environ 8 Go en 16 bits ; un GPU de 16 à 24 Go laisse de la marge pour le contexte. Un GGUF en 4 bits (environ 3 Go) tient sur plus petit. Ce sont des ordres de grandeur, à confirmer au premier lancement.

### Mise en veille (scale-to-zero)

La mise en veille arrête l'endpoint après une période sans requête (1 heure par défaut) : vous ne payez plus le calcul pendant ce temps, et c'est cohérent avec la promesse de sobriété. En contrepartie, la première requête réveille l'endpoint : le proxy répond **503** pendant le démarrage, qui peut prendre quelques minutes. Bird le gère : il affiche « Le modèle se réveille… », réessaie tout seul (3, 5, 8, 12 puis 15 secondes) dans la limite du temps de la fonction, puis propose de réessayer. Ce n'est jamais présenté comme une erreur de l'utilisateur. Pour les tarifs, voir la page officielle : <https://huggingface.co/docs/inference-endpoints/pricing> (aucun prix n'est repris ici).

### Les trois valeurs à saisir

| Variable        | Valeur                                                                                                                                                                                                                                          |
| --------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `BIRD_BASE_URL` | L'« Endpoint URL » affichée sur la page de l'endpoint, telle quelle (`https://….endpoints.huggingface.cloud`). `/v1` est ajouté automatiquement.                                                                                                |
| `BIRD_API_KEY`  | Un jeton d'accès Hugging Face autorisé à appeler l'endpoint (endpoint « Private » : le vôtre ou celui d'un membre de l'organisation).                                                                                                           |
| `BIRD_MODEL`    | `adubrou/Bird-S-4B` (valeur par défaut si la variable est vide). Le nom que le moteur attend dans le champ `model`. **Non vérifié par moteur** : avec vLLM c'est en général le nom du dépôt servi ; llama.cpp l'ignore le plus souvent. Le bouton « Tester la connexion » des réglages dit si le nom est refusé. |

### Variante : « Mon endpoint », dans l'interface

Réglages → Modèle → « Mon endpoint » : adresse, jeton, nom du modèle, puis « Tester la connexion » (réponse en clair : joignable, jeton refusé, modèle en réveil, mauvaise route). À savoir, et l'interface le dit : le jeton est gardé dans le `localStorage` de ce navigateur et envoyé à chaque message à **notre** serveur, qui le transmet à l'endpoint sans l'enregistrer ni le journaliser. **Pour un déploiement partagé, préférez les variables d'environnement.** Cette option est désactivée par défaut dès que `BIRD_BASE_URL` est définie.

Protection contre le détournement (l'adresse saisie est appelée par notre serveur) : `https` uniquement, port par défaut, hôte dans la liste autorisée, adresses publiques uniquement, connexion épinglée sur l'adresse vérifiée, redirections refusées.

## 4. Vérifier après le branchement

1. `…/api/health` : `"backend": "completions"`, `"default_mode": "server"`, et `tools_info` liste les outils actifs (avec `web_search` et le moteur qui répond).
2. Réglages → Modèle → « Tester la connexion ».
3. Une question simple, puis une demande de mail : la réponse doit s'écrire au fil de l'eau.

## 4 bis. Ce que l'exploitant doit et peut régler

- **À régler** : `BIRD_BASE_URL`, `BIRD_API_KEY` (et `BIRD_MODEL` si le nom servi diffère), `BIRD_SIGNING_SECRET`, `BIRD_ACCESS_CODE` sur une adresse publique, `BIRD_CONTACT` (contact du User-Agent envoyé à Wikipédia ; sinon l'adresse de production Vercel).
- **Recherche** : `BIRD_BRAVE_API_KEY` (déjà en place chez vous), puis `BIRD_SEARXNG_URL` quand SearXNG sera prêt : il passera devant Brave sans autre changement.
- **Énergie** : rien à régler (estimation d'après les tokens). `BIRD_WH_PER_1K_OUT` / `BIRD_WH_PER_1K_IN` si l'endpoint change de GPU ou de modèle, `BIRD_GRID_INTENSITY` pour le CO₂.
- **Côté endpoint** (pas dans Vercel) : `--enable-prompt-tokens-details` dans vLLM rendrait mesurable, par réponse, la part du prompt servie par le cache.

## 5. Limites à connaître

- **Durée du chat.** La fonction dispose de 300 secondes dans `vercel.json`. Le chat dispose par défaut de 260 secondes de travail puis de 15 secondes pour gérer un dépassement. Sur Vercel, Bird réduit le temps de travail si la préparation de la requête prend plus de 10 secondes. Le flux doit se terminer dans les 285 secondes suivant l’entrée dans le gestionnaire du chat. Les 15 dernières secondes servent à transmettre la réponse et à fermer la connexion.
- **Pas de disque durable** : les fichiers générés (pptx, docx, xlsx) sont envoyés au navigateur dans la réponse (3 Mo au plus par fichier) ; rien n'est conservé côté serveur. Le journal d'audit part dans les journaux Vercel (une ligne JSON par appel d'outil, secrets masqués).
- **Sans état** : une demande d'autorisation est un jeton signé valable 15 minutes, que le navigateur renvoie. Elle fonctionne quelle que soit l'instance qui répond, à condition que la clé de signature soit stable (`BIRD_SIGNING_SECRET`). Un jeton peut être rejoué pendant sa durée de vie pour la même conversation : il ne produit qu'un brouillon ou un fichier rendu au même utilisateur.
- **Limite de débit** : elle est tenue en mémoire, **par instance** ; sur du serverless c'est un garde-fou au mieux. Une vraie limite demande un stockage partagé (Vercel KV, Upstash) ou le pare-feu de Vercel.
- **Quota quotidien sans compte** (`docs/QUOTAS.md`) : le compteur du jour est un cookie signé, donc il fonctionne quelle que soit l'instance, à condition que la clé de signature soit stable. Avec `BIRD_SIGNING_SECRET`, les compteurs survivent aux déploiements ; avec une clé dérivée de l'identifiant de déploiement, chaque déploiement les remet à zéro (sans erreur) ; avec une clé éphémère, le quota est inactif. Vider ses cookies remet le compteur à zéro tant que le compteur partagé (Upstash) n'est pas branché.
- **Comptes gratuits** (`docs/QUOTAS.md` § 15) : la session est un cookie signé par Bird (`bird_s`, HttpOnly, SameSite=Lax, `Path=/api`) : une clé de signature stable (`BIRD_SIGNING_SECRET`) garde les personnes connectées d'un déploiement à l'autre ; avec une clé dérivée de l'identifiant de déploiement, chaque déploiement les déconnecte. **L'envoi d'e-mails intégré de Supabase est très limité (quelques e-mails par heure) : la production a besoin d'un SMTP personnalisé** (réglages du tableau de bord : `deploy/supabase/README.md`).
- **Corps de requête** : 4,5 Mo au plus côté Vercel ; l'application refuse bien avant (24 000 caractères par message, 4 documents de 60 000 caractères).
- **Pas de comptes** : `BIRD_ACCESS_CODE` est un code partagé, pas une authentification.

## 6. Dépannage

| Symptôme                                                                        | Cause et remède                                                                                                                                                                                                                                                                                              |
| ------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `FASTAPI_ENTRYPOINT_NOT_FOUND … found potential entrypoints: tests/test_web.py` | **Erreur rencontrée au premier essai**, avant l'ajout du point d'entrée. Corrigé par `app.py` à la racine, `[tool.vercel] entrypoint = "app:app"` dans `pyproject.toml`, et `.vercelignore` qui n'envoie plus `tests/`. Si elle revient : vérifiez que ces trois fichiers sont bien sur la branche déployée. |
| Build très long, ou paquet de plusieurs centaines de Mo                         | `[project].dependencies` contient de nouveau une dépendance lourde (transformers, torch, datasets). Elles vont dans les groupes `data` / `train`.                                                                                                                                                            |
| « Le harnais ne s'active pas » : aucune étape, réponses sans outil | **Cause trouvée** : sans `BIRD_SEARXNG_URL`, `web_search` n'était pas proposé ; le modèle l'appelait quand même et recevait « not configured », puis répondait « je n'ai pas accès à internet ». Et `make_slides` échouait sur un argument mal formé (liste écrite comme texte JSON). Corrigé : recherche toujours disponible (Wikipédia par défaut), arguments réparés avant validation. Réglages → Outils disponibles dit ce qui est actif et pourquoi. |
| Le site reste en démo                                                           | `BIRD_BASE_URL` absente pour cet environnement (Production / Preview), ou pas de redéploiement depuis son ajout.                                                                                                                                                                                             |
| « Le modèle se réveille » qui dure                                              | Endpoint en veille : comptez environ 10 minutes (la fenêtre d'attente propose un rappel) ; vérifiez qu'il n'est pas en pause ou en échec dans la console Hugging Face.                                                                                                                                                              |
| « L'endpoint refuse le jeton d'accès »                                          | Jeton expiré, ou sans droit sur cet endpoint.                                                                                                                                                                                                                                                                |
| « L'adresse répond, mais pas sur /v1/completions »                              | Mauvaise adresse, ou moteur sans API compatible OpenAI.                                                                                                                                                                                                                                                      |
| « Cette demande a expiré » après Autoriser                                      | Plus de 15 minutes, ou clé de signature différente entre deux instances : définissez `BIRD_SIGNING_SECRET`.                                                                                                                                                                                                  |
| Réponse coupée | Utiliser **Reprendre** quand le tour reste disponible. Sans confirmation, vérifier les fichiers et les actions déjà réalisées avant de réessayer. Contrôler les délais des outils et les événements `chat_overrun` avant de modifier `BIRD_MAX_SECONDS`. |
| Erreur 429                                                                      | Limite de débit : `BIRD_RATE_LIMIT`.                                                                                                                                                                                                                                                                         |
| Erreur 429 `quota_reached`                                                     | Crédits du jour sans compte utilisés : `BIRD_ANON_DAILY_CREDITS` (ou l'ancienne `BIRD_ANON_DAILY_MESSAGES`, 0,01 crédit l'unité), `BIRD_ANON_DAILY_AGENT` (0 pour désactiver). Voir `docs/QUOTAS.md`. |
| Erreur 401 dans l'interface                                                     | Code d'accès manquant : Réglages → Modèle.                                                                                                                                                                                                                                                                   |

## 7. Ce qui a été vérifié, et où

Dans la documentation de Vercel (lue le 21/11/2026) :

- Points d'entrée (`app.py`, `index.py`, `server.py`, `main.py`… à la racine, dans `src/` ou `app/`), variable `app`, clé `[tool.vercel] entrypoint` ; Python 3.12 par défaut (3.13 et 3.14 disponibles) ; dépendances dans `pyproject.toml`, `requirements.txt` ou `Pipfile` ; streaming pris en charge ; taille maximale 500 Mo non compressés ; `excludeFiles` : <https://vercel.com/docs/functions/runtimes/python>
- Préréglage FastAPI, `public/` servi par le CDN, `StaticFiles` gardé dans la fonction quand l'application a un middleware global (c'est notre cas : l'en-tête CSP s'applique donc aux fichiers statiques), `functions` indexé par le fichier d'entrée : <https://vercel.com/docs/frameworks/backend/fastapi>
- Durée : « Hobby: 300s default and maximum » ; requête 4,5 Mo ; réponse 4,5 Mo sauf en streaming : <https://vercel.com/docs/functions/limitations>
- `.vercelignore`, forme liste blanche (`/*` puis `!…`) : <https://vercel.com/docs/deployments/vercel-ignore>
- Root Directory et réglages de build : <https://vercel.com/docs/builds/configure-a-build>

Constaté localement avec `npx vercel build` (CLI récente, sans connexion à un compte) :

- **Quand `pyproject.toml` et `requirements.txt` coexistent, c'est `pyproject.toml` qui est installé** (« Installing required dependencies from pyproject.toml »). La documentation ne le précise pas : c'est pourquoi les dépendances de base du projet ont été allégées.
- Le build réussit sur la racine du dépôt : une fonction `fastapi`, Python 3.12, `maxDuration` 300, streaming activé, **environ 66 Mo**, sans transformers, torch ni datasets ; `tests/`, `docs/`, `scripts/` absents du paquet.
- Les fichiers hors du Root Directory ne sont **pas** embarqués dans la fonction : d'où le choix de la racine du dépôt plutôt qu'un sous-dossier.

Dans la documentation des Inference Endpoints :

- 503 pendant le réveil, mise en veille après 1 h par défaut, en-tête `X-Scale-Up-Timeout` (non utilisé : Bird préfère réessayer et montrer l'attente) : <https://huggingface.co/docs/inference-endpoints/guides/autoscaling>
- Accès « Private » par jeton Hugging Face, « Public », « Authenticated » : <https://huggingface.co/docs/inference-endpoints/guides/configuration>
- TGI en maintenance, vLLM ou SGLang conseillés ; TGI annonce des API `/v1/chat` et `/v1/completions` : <https://huggingface.co/docs/inference-endpoints/engines/tgi>
- vLLM : <https://huggingface.co/docs/inference-endpoints/engines/vllm> · llama.cpp (GGUF, API compatible OpenAI) : <https://huggingface.co/docs/inference-endpoints/engines/llama_cpp>

## 8. Ce qui reste à vérifier sur un vrai déploiement

- Le déploiement lui-même (aucun compte Vercel ici) : le streaming de bout en bout à travers le réseau de Vercel, et l'absence de coupure pendant les silences (un commentaire SSE est envoyé toutes les 10 s pour cela).
- Que `.vercelignore` s'applique bien aux déploiements faits depuis Git, comme à ceux de la CLI.
- Le temps de démarrage à froid réel (mesuré localement : 1,4 s d'import dans un environnement neuf, 63 Mo de dépendances).
- Pour chaque moteur : la route `/v1/completions` avec invite brute et `stream: true` sur les Endpoints, la forme exacte des morceaux du flux et du champ `usage`, la valeur attendue pour `model`, la forme de l'adresse. Le client est écrit pour tolérer les variantes connues (avec ou sans `usage`, morceaux de type complétion, chat ou llama.cpp natif, refus de `stream_options` ou de plus de quatre séquences d'arrêt) et testé sur des réponses **reconstituées**, pas capturées.
- Le modèle lui-même : aucun essai n'a été fait avec le vrai Bird ; l'export fusionné ou GGUF reste à produire.
