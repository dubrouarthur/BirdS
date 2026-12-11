# Bird Browser : un vrai navigateur pour lire le web (10/12/2026)

> Propriétaire : « il faut que Bird puisse utiliser Chromium pour lire les pages etc… »

Bird lit désormais les pages comme une personne les voit : **dans un Chromium à lui, gardé**, quand la lecture
simple ne suffit pas. Une page dessinée par JavaScript (un portail open data, un catalogue, un registre qui affiche
« Loading… »), une page derrière un bandeau de cookies, un site qui renvoie 403 aux robots ou 429 à un script trop
pressé : Bird ouvre la page dans son navigateur, refuse les cookies, lit ce qui est affiché et répond. La personne
voit « **Page lue dans un navigateur** », la source et une vignette de la page.

Code : `deploy/browser/` (le service : `server.cjs`, `netguard.cjs`, `extract.cjs`, `Dockerfile`, `railway.json`),
`birds/harness/browser.py` (le client), `birds/harness/tools/web.py` (`read_page` : repli et `render`),
`birds/web/static/turns.js` (la carte de l'étape) · tests : `tests/test_browser.py`, `tests/js/browser-netguard.test.mjs`
· mesure : `scripts/browser_eval.py`, `docs/measures/browser-2026-12-10.md`.

## 1. Ce que ça fait

```
navigateur de la personne ──> application Bird ──HTTPS + jeton──> Bird Browser (service à part)
   (aucune requête tierce)     garde d'egress                       Chromium + proxy de garde ──> le web public
```

- `read_page` lit d'abord la page **sans navigateur**, comme avant (rapide, rien n'est exécuté).
- **Repli automatique** vers le navigateur quand cette lecture ne donne rien d'utilisable : page qui demande
  JavaScript ou un consentement (`needs_browser`), page sans texte (`no_text`), HTTP **403, 429 ou 503**, page restée
  dans ses gabarits (`{{ ctx.nhits | number }}`), page courte qui dit « Loading… / Chargement… », page lue seulement
  par sa description. Jamais pour 401 (une connexion), 404, 451 (indisponible pour raisons légales) ni 500.
- **Le modèle décide aussi** : Bird 35B reçoit le paramètre `render: true` de `read_page` (« ouvre la page dans le
  navigateur de Bird et renvoie aussi une capture »). La capture (JPEG ≈ 960 × 600) lui est donnée comme image dans le
  résultat d'outil (`toolresult.ToolResult`, même tuyau que `check_page`). Bird S 4B garde son schéma entraîné à
  l'octet près (`Autonomy.browser_arg`, éteint pour lui) ; son `read_page` profite quand même du repli.
- Le service renvoie : adresse finale, statut, titre, langue, **texte visible** de la partie principale
  (`innerText` : ni texte caché par CSS, ni onglet replié), le document rendu (pour le titre, la date et le site, lus
  par l'extracteur de Bird, trafilatura), les liens du contenu, la date de publication déclarée, une vignette
  (480 × 300, pour la personne) et, sur demande, la capture pour le modèle.
- La personne voit l'étape « Lecture de la page » avec le badge **navigateur** ; ouverte : « Page lue dans un
  navigateur », le titre, « Source : site », la vignette, et « Bandeau de cookies refusé, rien n'est conservé » quand
  c'est le cas. La vignette vient du serveur de Bird (une adresse `blob:` construite dans la page) : **le navigateur de
  la personne ne contacte aucun tiers** (CSP inchangée). Clair et sombre, 360 px et bureau, texte alternatif.

## 2. Modèle de sécurité

Bird Runner exécute du code non fiable et reste **sans réseau** : on ne lui a rien ouvert. Bird Browser est un
**autre service**, qui a le réseau mais n'exécute aucun code de la personne, seulement les pages publiques demandées.

Côté Bird, avant d'appeler le service :

- l'adresse passe par les mêmes règles qu'une lecture simple : sites pour adultes refusés, règle de contamination
  (une fois qu'une page a été lue, seules les adresses tapées par la personne, issues d'une recherche ou déjà lues),
  aucune donnée privée de la conversation dans l'adresse, puis `guard.check_url` (listes d'autorisation et de refus de
  l'opérateur, adresses privées) ; **l'adresse finale** est vérifiée de nouveau après les redirections ;
- l'adresse du service est un réglage de l'opérateur (HTTPS obligatoire hors boucle locale), jamais une valeur du
  modèle ou d'une page ; le jeton part dans un en-tête, jamais dans un journal ni vers le modèle ;
- un échec du navigateur est mémorisé 10 minutes pour cette page (et pour le site après deux pages), comme
  `BLOCKED` ; les journaux ne gardent que le motif, le site (deux derniers labels) et la durée, jamais l'URL.

Dans le service (`netguard.cjs`, `server.cjs`) :

- **Toutes** les connexions de Chromium (la page, chaque sous-requête, chaque redirection, chaque WebSocket) passent
  par un proxy de garde lancé sur 127.0.0.1 pour cette seule lecture (Playwright force `<-loopback>` : même la boucle
  locale y passe). Il n'accepte que **http/https, ports 80 et 443** ; il **résout lui-même** le nom, exige que
  **toutes** les adresses soient publiques (IPv4 et IPv6 : boucle locale, privées, lien local, CGNAT, métadonnées
  169.254.169.254, multicast, réservées, plages de documentation ; IPv4 cachée dans `::ffff:`, NAT64, 6to4 déballée) et
  **se connecte à l'adresse vérifiée** : une seconde réponse DNS (rebinding) n'est jamais demandée. Les noms internes
  (`localhost`, `metadata`, `*.internal`, `*.local`, `*.railway.internal`, un nom sans point) sont refusés avant toute
  résolution. Plafonds par page : 400 connexions, 25 Mo reçus.
- Chromium a un proxy par défaut qui ne répond pas (rien ne sort sans le proxy de garde), QUIC coupé, WebRTC limité au
  proxy (aucun UDP direct), pas de préchargement DNS ni de trafic de fond.
- Chaque requête : un **contexte neuf** (aucun cookie, stockage, cache ni service worker conservé ; fermé après),
  JavaScript activé, **aucun téléchargement**, aucune permission, fenêtres surgissantes et boîtes de dialogue fermées,
  médias, balises et autres schémas (`file:`, `data:`, `chrome:`…) refusés par interception, au plus 5 redirections et
  8 changements d'adresse, adresse finale revérifiée. Budget : 25 s par page, 2 pages à la fois (la suivante reçoit
  « busy »), corps de requête ≤ 8 Ko.
- Bandeau de cookies : le service clique seulement un bouton qui **refuse** (« Tout refuser », « Continuer sans
  accepter », « Reject all »…), jamais « accepter ». Agent utilisateur générique de Chrome.
- Le jeton : le service ne garde que son **empreinte SHA-256** et retire les variables de son environnement avant de
  lancer Chromium (dont l'environnement est fixé à part) ; on peut ne lui donner que l'empreinte
  (`BROWSER_TOKEN_SHA256`). Un rendu compromis n'y trouve rien qui authentifie.
- **Ce que ça ne couvre pas** : un exploit de Chromium qui obtiendrait l'exécution de code natif dans le conteneur
  pourrait ouvrir des sockets sans passer par le proxy. D'où : un service **seul dans son projet Railway** (aucun
  voisin sur le réseau privé), qui ne détient aucun secret de Bird, utilisateur sans privilège, Chromium de Debian
  suivi des mises à jour de sécurité. `BROWSER_CHROMIUM_SANDBOX=1` active le bac à sable de Chromium quand l'hôte le
  permet (espaces de noms utilisateur).
- Robots et conditions : comme la lecture simple, une page n'est lue qu'à la demande d'une personne (une page par
  question, jamais d'exploration) ; 451 n'est jamais contourné ; un 429 n'est retenté qu'une fois, dans le navigateur.

## 3. Réglages

Application Bird (Vercel) :

| Variable | Rôle |
|---|---|
| `BIRD_BROWSER_URL` | adresse du service, `https://…` (http seulement en boucle locale) |
| `BIRD_BROWSER_TOKEN` | le jeton (≥ 24 caractères), le même que celui du service |

Sans ces deux variables : rien ne change, `read_page` se comporte exactement comme avant.

Service Bird Browser :

| Variable | Défaut | Rôle |
|---|---|---|
| `BROWSER_TOKEN` ou `BROWSER_TOKEN_SHA256` | — (refus de démarrer) | le jeton, ou seulement son empreinte hexadécimale |
| `BROWSER_CONCURRENCY` | 2 | pages ouvertes en même temps |
| `BROWSER_TIMEOUT_S` | 25 | budget d'une page |
| `BROWSER_MAX_MB` / `BROWSER_MAX_REQUESTS` | 25 / 400 | plafonds d'une page |
| `BROWSER_CHROMIUM_SANDBOX` | 0 | 1 : bac à sable de Chromium (si l'hôte le permet) |
| `BROWSER_USER_AGENT` | Chrome générique | agent utilisateur |
| `BROWSER_UPSTREAM_PROXY` | — | **développement seulement** : un proxy de sortie qui résout lui-même les noms ; le nom lui est alors confié (plus d'épinglage d'adresse). Jamais en production ; le service l'annonce au démarrage. |

## 4. Le déployer sur Railway (opérateur)

1. **Nouveau projet** Railway, rien d'autre dedans (pas de réseau privé partagé avec d'autres services). Nom du
   service : `bird-browser`.
2. Source : le dépôt, **répertoire racine `deploy/browser`** ; fichier de configuration `deploy/browser/railway.json`
   (Dockerfile `deploy/browser/Dockerfile` : Node 22, Chromium de Debian, `playwright-core` 1.63.0 épinglé par son
   empreinte, utilisateur `browser` sans privilège ; contrôle de santé `/healthz`).
3. Variables : `BROWSER_TOKEN_SHA256` = `printf %s "$TOKEN" | sha256sum` (recommandé) ou `BROWSER_TOKEN` = le jeton
   (`openssl rand -hex 32`). Options ci-dessus. Mémoire conseillée : 1 Go pour 2 pages à la fois.
4. Générer un domaine public, ouvrir `/healthz` : `{"ok": true, "browser": "chromium", …}`.
5. Dans l'application Bird : `BIRD_BROWSER_URL=https://<domaine>` et `BIRD_BROWSER_TOKEN=<le jeton>`, redéployer.

Ailleurs (VPS, serveur de l'entreprise) :
`docker build -f deploy/browser/Dockerfile deploy/browser -t bird-browser && docker run -e BROWSER_TOKEN=… -p 8080:8080 bird-browser`,
derrière un proxy HTTPS. Bird local peut pointer vers le même service, ou vers le sien en boucle locale.

## 5. Mesure (Bird 35B Fast, 10/12/2026)

Voir `docs/measures/browser-2026-12-10.md` : six pages réelles que la lecture simple ne lit pas, avant / après, le
texte obtenu par l'outil et la réponse de bout en bout.
