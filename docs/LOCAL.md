# Bird local — le modèle sur votre machine

**Le plus simple :**

- Linux / macOS : `curl -fsSL https://bird-s.vercel.app/install.sh | sh`
- Windows (PowerShell) : `irm https://bird-s.vercel.app/install.ps1 | iex` — avec WSL (recommandé pour une carte
  NVIDIA, `wsl --install` une fois) tout s'installe dans WSL ; sans WSL, Bird se branche sur un serveur compatible
  OpenAI déjà lancé (LM Studio, Ollama, vLLM : `$env:BIRD_VLLM_URL`).

À la fin, le script ouvre **le chat web (bird-s.vercel.app) déjà relié à votre machine** : vous restez sur la page de
Bird, vos messages vont à votre ordinateur. Rien à taper : le lien ouvert (`…/#bird-local=8765:CLÉ`) porte la clé
d'appairage de votre Bird local dans son fragment, que le navigateur n'envoie à aucun serveur ; le chat la garde sur
cet appareil. Sans cette clé, Bird local refuse tout appel, quelle que soit l'origine annoncée (un programme de la
machine peut imiter n'importe quel en-tête), et le navigateur vous demande lui-même l'accès au réseau local. Ensuite, le chat le
propose de lui-même quand Bird tourne (« Bird tourne sur votre ordinateur · L'utiliser »), l'accueil a sa ligne
« Bird peut aussi tourner sur votre ordinateur » (une tuile sur téléphone) et le menu du modèle son entrée en un clic.
La page servie par Bird local (http://127.0.0.1:8765) marche aussi : le terminal affiche son lien avec la clé
(`…/#pair=CLÉ`) ; ouverte sans, elle demande de coller ce lien une fois.

**Recherche web.** Rien à régler : sans moteur à lui, Bird local utilise la recherche du chat web
(`POST https://bird-s.vercel.app/api/search/relay`, recherche seule, 30 par minute ; les pages sont lues depuis
votre machine). Pour votre propre moteur : `BIRD_SEARXNG_URL` (ou `BIRD_BRAVE_API_KEY`), transmis par les
installateurs, y compris dans WSL. Bird local dit au démarrage quelle recherche il utilise.

**Carte graphique.** vLLM sert le modèle sur la carte NVIDIA (CUDA ; sous WSL, via le pilote NVIDIA de Windows, rien
à installer de plus). Le script lit la carte (`nvidia-smi`) et règle vLLM sur sa mémoire : 8 à 11 Go → la version compacte
`adubrou/Bird-S-4B-FP8` (5,5 Go, FP8 natif de vLLM ; cartes Ampere ou plus récentes, accès vérifié après la connexion
Hugging Face), sinon poids en 8 bits au chargement (`--quantization fp8`), contexte de 8 192 jetons, 12 à 16 Go → contexte de 16 384, au-delà → réglages par défaut ;
moins de 6 Go → il le dit et propose un serveur existant. Sans carte NVIDIA, il n'installe pas vLLM (qui ne
démarrerait pas) et se branche sur LM Studio ou Ollama s'ils tournent. Une fois le modèle prêt, il vérifie que la
mémoire de la carte est bien occupée (« Accélération graphique active ») et lance Bird avec `--measure-gpu` :
l'empreinte de chaque réponse est mesurée sur votre carte.

**Suivi du démarrage.** Environ 25 Go libres sont vérifiés avant tout téléchargement. Le modèle (~8 Go) se télécharge
une seule fois, avec sa barre de progression, puis une barre suit les étapes réelles de vLLM lues dans son journal
(chargement sur la carte, réservation de la mémoire, optimisation, ouverture). Un arrêt est expliqué en une phrase
(mémoire de la carte, accès Hugging Face, disque plein, pilote). Journal : `~/.bird/logs/vllm.log`.

Bird est léger : son modèle s'installe où vous voulez, y compris sur votre propre machine. **Bird local** fait tourner
le harnais complet de Bird (routage, outils, modules, empreinte) chez vous, devant votre serveur vLLM, et vous l'utilisez
soit depuis le chat hébergé (https://bird-s.vercel.app), soit directement dans votre navigateur
(http://127.0.0.1:8765). Vos conversations vont de votre navigateur à votre machine : nos serveurs ne les voient pas.

## Démarrer en trois étapes

1. **Le serveur du modèle**, sur votre machine :

   ```bash
   pip install vllm
   vllm serve adubrou/Bird-S-4B --host 127.0.0.1 --port 8000
   ```

2. **Bird local**, dans le dossier de Bird (`pip install -r requirements.txt` une fois) :

   ```bash
   python scripts/bird_local.py
   ```

   La commande vérifie le serveur du modèle (`GET /v1/models`, le modèle servi, les sorties structurées), démarre
   Bird sur http://127.0.0.1:8765 et ouvre le chat **déjà relié** à votre machine (le lien porte la clé d'appairage,
   affiché aussi dans le terminal). Si vLLM ne répond pas, elle affiche la commande exacte à lancer et s'arrête.
   `python scripts/bird_local.py --link` réaffiche le lien (sans rien démarrer).

3. **Dans le chat** : la pastille affiche « Bird local » (badge vert calme) ; « Revenir au modèle hébergé » vous ramène
   au modèle hébergé, « Oublier la clé » l'efface de ce navigateur. Un navigateur sans la clé (autre appareil, clé
   oubliée) : Réglages → Modèle → « Bird local », collez le lien affiché par Bird local, « Se connecter au Bird local ».

Tout-en-un : `curl -fsSL https://bird-s.vercel.app/install.sh | sh` installe Bird dans `~/.bird`, démarre vLLM puis
cette commande, et ouvre la page déjà appairée (`sh ~/.bird/stop.sh` pour arrêter).

Options : `--vllm-url URL` (défaut `http://127.0.0.1:8000/v1`), `--model NOM` (défaut : le modèle servi, un Bird de
préférence), `--port 8765`, `--allow-origin ORIGINE` (répétable, remplace la liste par défaut), `--no-browser`,
`--new-code` (nouvelle clé : les navigateurs reliés doivent rouvrir le nouveau lien), `--link` (affiche le lien relié et
s'arrête), `--open-local` (ouvre la page servie ici plutôt que le chat), `--measure-gpu` (énergie mesurée par nvidia-smi),
`--grid-intensity G` (votre réseau électrique, g CO₂e/kWh), `--workspace DOSSIER`, `--searxng URL`, `--lang en`.
Variables : `BIRD_LOCAL_VLLM_URL`, `BIRD_LOCAL_MODEL`, `BIRD_LOCAL_ORIGINS`, `BIRD_LOCAL_VLLM_KEY` (clé du serveur
vLLM si vous en avez mis une, jamais affichée). Les autres variables `BIRD_*` (recherche, cartes…) s'appliquent aussi.

## Ce que fait chaque côté

| | Chat hébergé | Bird local (votre machine) |
|---|---|---|
| Page | servie par Vercel | la même page, ou rien (vous restez sur la page hébergée) |
| `/api/chat`, outils, exports, canevas | **votre machine** (127.0.0.1:8765) | harnais Bird, outils exécutés chez vous |
| Modèle | — | votre vLLM (127.0.0.1:8000) |
| Conversations | stockées dans votre navigateur | jamais conservées côté serveur |
| `/api/health` | décrit le déploiement hébergé | décrit Bird local (`bird_local`) |

En mode Bird local, toutes les requêtes `/api/*` de la page partent vers la machine (sauf `/api/health`, qui décrit le
déploiement hébergé) ; les en-têtes propres au mode hébergé (code d'accès, endpoint personnel) sont retirés. Les images
signées par Bird local (`/api/img`, `/api/map`, `/api/icon`) sont affichées depuis la machine.

## Sécurité

- **Boucle locale seulement.** Bird local n'écoute que sur 127.0.0.1 (aucune option pour 0.0.0.0) et refuse toute
  requête dont l'en-tête `Host` n'est pas exactement `127.0.0.1:8765` ou `localhost:8765` (protection contre le
  *DNS rebinding* : un nom hostile résolu vers 127.0.0.1 arrive avec son propre `Host`, réponse 421).
- **Une seule origine.** Les appels d'une autre page ne sont acceptés que depuis une liste exacte d'origines (par défaut
  `https://bird-s.vercel.app` ; `--allow-origin` pour une autre instance ; https obligatoire, http seulement pour
  127.0.0.1/localhost ; aucun joker). CORS ne renvoie que cette origine (`Vary: Origin`), jamais `*`, jamais de
  cookies (`credentials: "omit"`). Une autre origine reçoit 403 sans en-tête CORS : elle ne peut rien lire.
- **Private / Local Network Access.** La prévalidation de Chrome (`Access-Control-Request-Private-Network: true`) reçoit
  `Access-Control-Allow-Private-Network: true` pour l'origine autorisée seulement. Les navigateurs récents peuvent
  demander l'autorisation d'accéder aux appareils du réseau local : acceptez-la pour le site du chat. La page passe
  `targetAddressSpace: "loopback"` à ses requêtes (ignoré ailleurs).
- **Clé d'appairage, et rien d'autre.** La confiance ne repose jamais sur un en-tête : un programme de la machine,
  de n'importe quel compte, peut envoyer `Origin: https://bird-s.vercel.app`, `Origin: http://127.0.0.1:8765` ou
  `Sec-Fetch-Site: same-origin`. Chaque appel `/api/*` (chat hébergé, page servie ici, script) porte donc la clé dans
  `X-Bird-Pair`, sinon 401 ; comparaison à temps constant (`hmac.compare_digest`). La clé : 27 symboles sans lettres
  ambiguës (132 bits, `secrets`), conservée dans `~/.config/bird/local.json` (droits 0600, dossier 0700, écrite sans
  suivre de lien ; un fichier lisible par d'autres, un lien ou un ancien code de 8 caractères sont remplacés par une
  nouvelle clé) ; `--new-code` la change. Jamais dans un journal (sortie redirigée : liens sans la clé, l'installeur
  la lit avec `--link`, qui ne fait que lire : sans clé enregistrée, il affiche le lien sans clé plutôt qu'une clé
  que Bird local ne connaîtrait pas), jamais sur une ligne de commande de Bird local. Seuls `/api/health` (sans la clé ni l'URL
  vLLM) et les images signées répondent sans clé.
- **Limites de débit par client.** Les appels sans la bonne clé ont leur propre limite (8 par minute, puis 429
  `pair_locked`), origine du chat hébergé comprise ; le client relié a la sienne (240 par minute). Un flot de clés
  fausses ne bloque donc jamais la personne, et 132 bits ne se devinent pas.
- **Côté navigateur**, la clé reçue par le lien de l'installeur est gardée sur cet appareil (`localStorage`) une fois
  que Bird local l'a acceptée : un lien piégé (`#bird-local=8765:AUTRE`, reçu par courriel) ne remplace jamais une
  clé qui fonctionne ; collée à
  la main, dans `sessionStorage` (cet onglet), ou `localStorage` avec « Se souvenir de ce lien sur cet appareil ».
  « Oublier la clé » et « Tout effacer » la suppriment ; la page efface le fragment de la barre d'adresse. Un nouvel
  onglet sans la clé reste en Bird local : la requête part vers la machine, qui demande la clé ; jamais de repli
  silencieux vers le modèle hébergé.
- **Journaux** : `install.sh` met `~/.bird/logs` en mode 700 ; ils ne contiennent pas la clé.
- **Reste à faire** : à l'ouverture du navigateur, le lien (et donc la clé) passe sur la ligne de commande du
  navigateur, visible un instant des autres comptes (`ps`) ; un jeton à usage unique échangé contre la clé est prévu.
- **CSP du chat hébergé.** L'unique exception à « aucun tiers » : `connect-src` et `img-src` gagnent exactement
  `http://127.0.0.1:8765 http://localhost:8765` (votre propre machine), rien de plus large, aucun autre port.
  `BIRD_LOCAL_BIRD_PORT=off` retire le choix et l'exception ; `BIRD_LOCAL_BIRD_PORT=9876` change de port (≥ 1024).
- **Limite de débit** : 240 requêtes par minute sur la machine, en plus de la limite du harnais.
- **Confidentialité** : le serveur hébergé ne reçoit aucun message, aucune pièce jointe, aucun appel d'outil d'une
  conversation Bird local (vérifié par l'e2e : aucun `/api/*` hors `/api/health` vers l'hôte pendant un tour).

## Mon ordinateur · bêta (dossiers autorisés)

Bird local peut lire les dossiers que vous choisissez, **en lecture seule**, et rien ne quitte votre ordinateur : le
contenu d'un fichier n'est lu que par le modèle de votre machine (jamais par le chat hébergé ni par le relais de
recherche). Ce chantier commence par la liste des dossiers ; les outils de fichiers viendront ensuite (feuille de route).

- **Choisir.** Réglages → « Mon ordinateur · bêta » (visible seulement quand le chat est relié à Bird local, ou sur la
  page qu'il sert) : la liste des dossiers autorisés (« Retirer »), « Ajouter un dossier » (le chemin complet ; sous
  WSL, un chemin Windows `C:\Users\vous\Documents` est lu comme `/mnt/c/Users/vous/Documents`), et la suggestion de
  votre dossier Documents (sous WSL, celui de Windows), jamais accordée sans un clic. Au-dessus de la zone de saisie,
  une puce discrète « 2 dossiers » ramène à ce panneau. En ligne de commande : `--folder CHEMIN` (répétable).
- **Gardé** dans `~/.bird/folders.json` (`$BIRD_HOME`, droits 0600, écrit de façon atomique) ; un fichier modifié à
  la main est revérifié au chargement (un dossier refusé n'y reste pas).
- **Refusés, avec un message clair** (`birds/web/local_folders.py`) : un chemin relatif ou inexistant, un fichier, la
  racine d'un disque, votre dossier personnel lui-même ou un dossier qui le contient (trop large : il contient vos
  clés), `/home`, `C:\Users`, les dossiers du système et des programmes (`/etc`, `/usr`, `/bin`, `/proc`, `/sys`,
  `/var`, `/opt`, `C:\Windows`, `Program Files`, `ProgramData`, `/System`, `/Library`…), les dossiers de secrets
  (`~/.ssh`, `~/.gnupg`, `~/.aws`, `~/.config/gh`, trousseaux, `AppData`, `~/.bird` lui-même) et les dossiers cachés de
  votre dossier personnel. Les liens symboliques sont résolus : un lien vers `~/.ssh` est refusé comme `~/.ssh`.
- **API locale** (derrière la même garde que le chat : la clé d'appairage, quelle que soit l'origine) :
  `GET /api/local/folders` (liste, suggestion, exemple adapté au système), `POST` et `DELETE` avec `{"path": …}` en
  JSON (un formulaire simple est refusé, 415 ; `DELETE` ajouté à la prévalidation CORS). Le déploiement hébergé n'a
  pas cette route, ne l'annonce pas au modèle et n'affiche aucun panneau (vérifié par `tests/test_local_folders.py` et
  l'e2e).

## Empreinte

Sur Bird local, l'énergie est **estimée pour votre machine** à partir des tokens (les repères publiés d'un serveur vLLM,
comme sur le déploiement), ou **mesurée** sur votre carte graphique avec `--measure-gpu` (échantillonnage nvidia-smi).
La page Empreinte le dit en une ligne ; `--grid-intensity` donne les émissions de votre réseau électrique.

## Quand Bird local ne répond pas

Le chat ne montre jamais d'erreur brute : une carte « Bird local ne répond pas » donne les trois étapes (commandes à
copier), « Réessayer » et « Revenir au modèle hébergé ». Si la clé n'est plus la bonne (`--new-code`), le tour
demande de rouvrir le lien affiché par Bird local, ou de le coller dans les réglages. Si Bird local répond mais pas vLLM, la carte « Le modèle ne répond pas
sur votre machine » donne la commande `vllm serve …`. Si le serveur sert un autre modèle que Bird (sans `--model`), la
commande le signale.

Limites connues : Safari bloque les appels d'une page https vers `http://127.0.0.1` ; utilisez alors directement
http://127.0.0.1:8765 (l'application complète, servie par Bird local) ; sur Safari (et tout navigateur iOS), la carte
« ne répond pas » le dit. Firefox et les navigateurs Chromium acceptent. Sous Windows, la commande s'affiche sans
planter sur une console cp1252.

## Tests

- `tests/test_local.py` : Host, origines, CORS et prévalidation PNA, clé (forme, comparaison, en-têtes imités refusés,
  stockage 0600, lien non suivi), limites de débit par client, liens et `--link`, CSP hébergée, sonde vLLM simulée (modèle choisi, sorties structurées, panne, clé), commande.
- `tests/security/` : banc de sécurité (requêtes sortantes enregistrées, invariant `assert_no_private_egress`, faux
  vLLM scripté) ; C3 : aucun en-tête imité, d'un autre processus ou du compte `nobody` (en root), n'atteint les fichiers.
- `tests/js/local.test.mjs` : clé, lien collé, stockage, routage des requêtes, images, sonde et appairage (fetch simulé),
  bascule de mode dans `core.js`, parité FR/EN.
- `tests/e2e/bird_local.spec.js` : un faux serveur compatible OpenAI (`tests/fixtures/fake_vllm.py`), Bird local et une
  page hébergée ; choix, carte « ne répond pas », lien de l'installeur (relié sans rien taper), sans clé : carte
  « collez le lien » (lien faux puis juste), tour complet par la machine,
  empreinte, déconnexion, page servie localement, arrêt en cours de conversation ; « Mon ordinateur » (refus de
  `/etc`, ajout d'un dossier de test, suggestion Documents, puce « 2 dossiers », retrait ; rien sur le chat hébergé
  seul) ; captures 360/1280, clair/sombre.
- `tests/test_local_folders.py` : validation des chemins (système, secrets, WSL, Windows, macOS, liens), persistance
  0600, API derrière la garde, `--folder`, absence totale côté hébergé. `tests/js/folders.test.mjs` : affichage,
  appels, refus, parité FR/EN.

---

# Bird local (English)

Bird is light: its model installs wherever you want, your own machine included. **Bird local** runs Bird's full harness
on your machine, in front of your vLLM server; use it from the hosted chat or directly at http://127.0.0.1:8765.
Your conversations go from your browser to your machine, never through our servers.

1. `vllm serve adubrou/Bird-S-4B --host 127.0.0.1 --port 8000`
2. `python scripts/bird_local.py` (checks `/v1/models`, the served model and structured outputs; starts Bird on
   127.0.0.1:8765; opens the chat already paired, `…/#bird-local=8765:KEY`; if vLLM is down, prints the exact command
   and stops; `--link` prints the link again)
3. A browser without the key: Settings → Model → « Bird local », paste the link Bird local shows, « Connect ».

Security: loopback bind and exact `Host` check (DNS rebinding); one exact allowed origin (default
`https://bird-s.vercel.app`, `--allow-origin` to change), CORS for it alone, no credentials; Chrome's Private Network
Access preflight answered for it alone; trust never rests on a header: every `/api/*` call, whatever its origin, carries
the 132-bit pairing key (`X-Bird-Pair`, constant-time compare; kept 0600 in `~/.config/bird/local.json`, never in a log
or on Bird local's command line; calls without it rate limited on their own, the paired client never locked out); the
key rides in the link's fragment, is kept in this browser once Bird local accepted it (a crafted link never replaces a
key that works; `--link` only reads, never makes a key), and « Forget the key » removes it; the hosted CSP gains exactly `http://127.0.0.1:8765 http://localhost:8765` in
`connect-src` and `img-src`, nothing wider (`BIRD_LOCAL_BIRD_PORT=off` removes it); rate limit; the hosted server never
sees a local conversation, not even from a new tab without the key (it asks the machine, which asks for the key).
A model server down behind Bird local gets its own card with the `vllm serve` command; Safari users are told to open
http://127.0.0.1:8765 directly. Energy is estimated for your machine from tokens, or measured with `--measure-gpu`.

My computer · beta: Settings → « My computer » (only when the chat is linked to Bird local, or on the page it serves)
lists the folders Bird may read, **read only**, with nothing leaving the computer; « Add a folder » takes a full path
(a Windows path under WSL), your Documents folder is suggested but never granted without a click, `--folder PATH` does
the same from the command line, and a chip « 2 folders » sits above the message box. Kept in `~/.bird/folders.json`
(0600). Refused with a clear message: disk roots, your home itself and the folders holding it, system and program
folders, secrets (`~/.ssh`, `~/.gnupg`, `~/.aws`, `~/.config/gh`, keyrings, `AppData`, `~/.bird`), hidden folders of
the home; links are resolved first. `GET/POST/DELETE /api/local/folders` sits behind the same guard (JSON only); the
hosted deployment has no such route.
