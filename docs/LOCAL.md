# Bird local — le modèle sur votre machine

> **Sur invitation uniquement (depuis le 07/12/2026).** Le site hébergé ne propose plus Bird local : ni ligne à
> l'accueil, ni carte dans les Réglages, ni liste d'attente (`BIRD_LOCAL_BETA=invite`, valeur par défaut du
> déploiement). Seule une personne invitée (`bird_beta_grant`, `BIRD_LOCAL_BETA_EMAILS`) voit la commande, avec son
> ticket ; sans ticket valide, `install.sh` et `install.ps1` répondent 403 sans rien révéler. `BIRD_LOCAL_BETA=closed`
> rétablit la liste d'attente, `open` l'accès à tous. **Limite : les scripts installent par `git clone` du dépôt ;
> tant que le dépôt GitHub est public, le code reste téléchargeable sans passer par le site.**
>
> **Bêta fermée (depuis le 02/12/2026).** Sur le site hébergé, Bird local n'est proposé qu'aux personnes connectées
> **et** invitées. Les commandes ci-dessous portent alors un ticket personnel (`install.sh?t=…`) que le site affiche
> à la personne invitée (Réglages → Modèle → Bird local). Voir « Bêta fermée » en fin de page.

**Le plus simple :**

- Linux / macOS : `curl -fsSL https://www.askbird.io/install.sh | sh`
- Windows (PowerShell) : `irm https://www.askbird.io/install.ps1 | iex` — avec WSL (recommandé pour une carte
  NVIDIA, `wsl --install` une fois) tout s'installe dans WSL ; sans WSL, Bird se branche sur un serveur compatible
  OpenAI déjà lancé (LM Studio, Ollama, vLLM : `$env:BIRD_VLLM_URL`).

À la fin, le script ouvre **le chat web (askbird.io) déjà relié à votre machine** : vous restez sur la page de
Bird, vos messages vont à votre ordinateur. Rien à taper : le lien ouvert (`…/#bird-local=8765:CLÉ`) porte la clé
d'appairage de votre Bird local dans son fragment, que le navigateur n'envoie à aucun serveur ; le chat la garde sur
cet appareil. Sans cette clé, Bird local refuse tout appel, quelle que soit l'origine annoncée (un programme de la
machine peut imiter n'importe quel en-tête), et le navigateur vous demande lui-même l'accès au réseau local. Ensuite, le chat le
propose de lui-même quand Bird tourne (« Bird tourne sur votre ordinateur · L'utiliser »), l'accueil a sa ligne
« Bird peut aussi tourner sur votre ordinateur » (une tuile sur téléphone) et le menu du modèle son entrée en un clic.
La page servie par Bird local (http://127.0.0.1:8765) marche aussi : le terminal affiche son lien avec la clé
(`…/#pair=CLÉ`) ; ouverte sans, elle demande de coller ce lien une fois.

**Recherche web.** Rien à régler : sans moteur à lui, Bird local utilise la recherche du chat web
(`POST https://www.askbird.io/api/search/relay`, recherche seule, 30 par minute ; les pages sont lues depuis
votre machine). Pour votre propre moteur : `BIRD_SEARXNG_URL` (ou `BIRD_BRAVE_API_KEY`), transmis par les
installateurs, y compris dans WSL. Bird local dit au démarrage quelle recherche il utilise.

**Cours de bourse.** Les actions et les indices (et la ligne « Marchés » du brief du matin) viennent d'un flux sous
licence (Twelve Data) dont la clé reste sur le serveur de Bird : sans clé à lui, Bird local les demande au relais
`POST https://www.askbird.io/api/quote/relay` (même jeton de l'installation, mêmes limites par minute et par jour que la
recherche relayée ; seule la série des clôtures revient, la carte nomme sa source et sa licence). Crypto-actifs et
devises (CoinGecko, BCE) n'ont besoin d'aucune clé.

**Carte graphique.** vLLM sert le modèle sur la carte NVIDIA (CUDA ; sous WSL, via le pilote NVIDIA de Windows, rien
à installer de plus). Le script lit la carte (`nvidia-smi`) et règle vLLM sur sa mémoire : 8 à 11 Go → la version compacte
`adubrou/Bird-S-4B-FP8` (5,5 Go, FP8 natif de vLLM ; cartes Ampere ou plus récentes, accès vérifié après la connexion
Hugging Face), sinon poids en 8 bits au chargement (`--quantization fp8`), contexte de 8 192 jetons, 12 à 16 Go → contexte de 16 384, au-delà → réglages par défaut ;
moins de 6 Go → il le dit et propose un serveur existant. Une fois le modèle prêt, il vérifie que la
mémoire de la carte est bien occupée (« Accélération graphique active ») et lance Bird avec `--measure-gpu` :
l'empreinte de chaque réponse est mesurée sur votre carte.

**La commande `bird`.** L'installation laisse une commande pour la suite, sans rien réinstaller :

| | Linux / macOS / WSL | Windows (PowerShell) |
|---|---|---|
| Arrêter | `bird stop` | `~\.bird\bird.cmd stop` ou le raccourci « Arrêter Bird » |
| Relancer | `bird start` | `~\.bird\bird.cmd start` ou « Démarrer Bird » |
| État, journaux, ouvrir | `bird status` · `bird logs` · `bird open` | `~\.bird\bird.cmd status` · `logs` · `open` |

- `bird stop` arrête Bird et le modèle **avec ses moteurs** : il relève tout l'arbre des processus avant le premier
  signal (un `VLLM::EngineCore` dont le serveur meurt n'est plus son fils et garderait la mémoire de la carte), laisse
  20 s pour un arrêt propre (`BIRD_STOP_WAIT`), force ce qui résiste, arrête aussi les moteurs orphelins (jamais ceux
  d'un serveur vivant), vérifie que les ports sont libres et dit ce que la carte a retrouvé (« Modèle arrêté · carte
  libérée (5,6 Go) »). Sans rien à arrêter : « Bird est déjà arrêté. », sans erreur. Un pid mémorisé n'est suivi que
  s'il désigne encore Bird ou vLLM (un pid se réutilise). Un serveur du modèle que Bird n'a pas lancé (`BIRD_VLLM_URL`,
  LM Studio, Ollama) n'est jamais touché. `sh ~/.bird/stop.sh` reste valable et passe par le même arrêt.
- `bird open`, `bird start` et les raccourcis ouvrent le chat **déjà relié** : le lien avec la clé d'appairage est
  relu à chaque fois (`bird_local.py --link`, fichier 0600), jamais gardé dans `bird.conf` ni dans `bird.ps1` ; une
  sortie redirigée (journal) affiche les liens sans la clé. Sans clé enregistrée : la page servie sur la machine.
- `bird start` relance avec les réglages mémorisés (`~/.bird/bird.conf` : ports, modèle, serveur ; `vllm.conf` : les
  options vLLM qui ont démarré) : ni mise à jour Git, ni pip, ni connexion ni téléchargement Hugging Face quand le
  modèle est déjà dans le cache (vLLM démarre alors hors ligne).
- **Dans le PATH** seulement sans risque : si `~/.local/bin` existe déjà et qu'aucun autre `bird` n'y est, un lien
  `~/.local/bin/bird` ; sinon le panneau affiche le chemin complet (`~/.bird/bird stop`).
- **Cliquable.** Linux avec un bureau : « Démarrer Bird » et « Arrêter Bird » dans le menu des applications
  (`~/.local/share/applications`). Windows : les mêmes raccourcis sur le Bureau et dans le menu Démarrer (dossier
  Bird, icône de Bird), qui lancent `bird.ps1` avec `-ExecutionPolicy Bypass` : ils marchent même quand PowerShell
  refuse les scripts. Sous Windows, le panneau final donne la commande PowerShell, jamais `sh …` (que PowerShell ne
  connaît pas). Dans un terminal qui les connaît, les adresses du panneau sont des liens cliquables (OSC 8) ; texte
  simple dans un journal, avec `NO_COLOR` ou `TERM=dumb`.
- **À la fin**, dans un terminal : `[O] Ouvrir Bird · [A] Arrêter · [J] Journaux · [Entrée] Quitter (Bird continue)`,
  une touche, 25 s sans réponse et l'on sort. Jamais sans terminal (`curl … | sh` lit le clavier sur `/dev/tty`
  seulement s'il s'ouvre), jamais en CI (`CI`) ni avec `BIRD_NO_PROMPT=1`.

**Mac, ou PC sans carte NVIDIA : llama.cpp.** vLLM demande une carte NVIDIA ; sans elle, le script fait tourner Bird
avec llama.cpp et la version GGUF du modèle (`adubrou/Bird-S-4B-GGUF`), avec la même connexion Hugging Face.

| Machine | llama.cpp | Ce qui calcule |
|---|---|---|
| Mac à puce Apple (M1 à M4) | `macos-arm64` | la puce graphique (Metal), toutes les couches (`-ngl 99`) |
| Mac Intel | `macos-x64` | le processeur — lent |
| Linux / WSL avec une puce graphique vue par Vulkan | `ubuntu-vulkan-x64` / `arm64` | la puce graphique (Vulkan) |
| Linux / WSL sans puce graphique | `ubuntu-x64` / `arm64` | le processeur — lent |

- **Fichier selon la mémoire** (`sysctl hw.memsize` sur Mac, `/proc/meminfo` sous Linux) : Q8_0 (4,5 Go, même mot suivant que le
  modèle complet dans 97,6 % des positions d'un texte français fixe, perplexité +0,08 %) ; avec 8 Go ou moins, Q5_K_M (3,1 Go, 93,5 %) : Q8_0, la vision et le cache
  dépasseraient ce qu'un Mac de 8 Go laisse à Metal. `BIRD_GGUF=Q5_K_M` pour choisir. La vision
  (`mmproj`, 0,7 Go) est toujours là. Contexte : 8 192 jetons, 16 384 à partir de 16 Go.
- **llama.cpp officiel, épinglé** : la release `b12400` de github.com/ggml-org/llama.cpp, dont la somme SHA-256 de
  chaque archive est inscrite dans le script ; une archive à la somme fausse est supprimée sans être ouverte. Tout va
  dans `~/.bird/llama.cpp` : ni sudo, ni PATH, ni fichier du shell. Sur macOS, la quarantaine est retirée de ce dossier
  seulement. Repli : `brew install llama.cpp` si Homebrew est déjà là.
- **Le modèle** dans `~/.bird/models` (place disque vérifiée avant, sans compter ce qui est déjà reçu ; un
  téléchargement interrompu reprend). Homebrew, s'il sert de repli, n'installe que llama.cpp : ni mise à jour de
  Homebrew, ni des autres paquets.
- **Le serveur** : `llama-server` sur `127.0.0.1:8080` seulement (pris par une autre application : le suivant libre,
  retenu ; `LLAMA_PORT` pour imposer le vôtre), `--jinja` (appels d'outils), `--alias Bird-S-4B`,
  sans page web ni réseau (`--no-ui --offline`), avec une clé aléatoire (`~/.bird/llama.key`, 0600) que Bird local
  reçoit par son environnement (`BIRD_LOCAL_VLLM_KEY`), jamais sur une ligne de commande. Une ligne par étape réelle
  du chargement ; un arrêt est expliqué (port pris, mémoire, pilote Vulkan, fichier abîmé). Les réglages qui ont
  démarré sont retenus (`~/.bird/llama.conf`) ; si la puce graphique refuse, quelle qu'en soit la raison,
  contexte réduit puis processeur. Seul le llama-server de Bird (lancé avec sa clé) est arrêté : un llama-server
  à vous continue de tourner.
  `sh ~/.bird/stop.sh` l'arrête avec Bird (`~/.bird/llama.pid`). Bird local reconnaît llama.cpp et règle ses sorties
  structurées (`json_schema`) ; un message trop long pour le contexte est dit comme tel.
- **La vitesse, honnêtement.** Sur une puce Apple, les calculs passent par Metal, bien plus vite que sur le processeur. Sur le processeur, il marche mais
  lentement : mesuré sur 4 cœurs Xeon (Q8_0), 5 à 7 jetons par seconde, une réponse avec un outil en 30 s à 1 min 30 ;
  le script le dit avant de démarrer.

**Bird 35B en local, pour les machines qui ont la mémoire.** Bird 35B — 35 milliards de paramètres, conçu en France,
qui lit les images, réfléchit et appelle ses outils nativement — s'installe par le même chemin llama.cpp :

```sh
curl -fsSL https://www.askbird.io/install.sh | BIRD_SERVED_MODEL=bird-35b sh
```

| Fichier (`BIRD_GGUF`) | À télécharger | Mémoire demandée | Disque libre | Choisi |
|---|---|---|---|---|
| `Q4_K_M` | 36 Go en plusieurs morceaux + vision 0,9 Go | **48 Go ou plus** | 40 Go | de 48 à 95 Go de mémoire |
| `Q8_0` | 60 Go en plusieurs morceaux + vision 0,9 Go | **72 Go ou plus** | 64 Go | à partir de 96 Go |

- **La mémoire, dite avant tout téléchargement.** La mémoire vive (sur un Mac, la mémoire unifiée que la puce partage)
  est lue d'abord ; en dessous du seuil, le script s'arrête avec la phrase exacte (« Bird 35B demande 48 Go de mémoire
  ou plus ; cette machine en a 32 ») et rappelle que Bird-S-4B, lui, y tourne. `BIRD_GGUF=Q4_K_M` ou `Q8_0` pour
  choisir ; un `Q8_0` sur 48 à 71 Go est refusé avec le conseil de prendre `Q4_K_M`.
- **Les morceaux** : depuis `adubrou/bird-35b-v3-gguf`, tous les morceaux du fichier choisi (`hf download --include
  "*Q4_K_M*"`) et la vision `mmproj-bird-35b-v3-f16.gguf` (racine du dépôt), dans `~/.bird/models/bird-35b-v3-gguf` ;
  llama.cpp ouvre le premier morceau (`…-00001-of-0000N.gguf`) et lit les autres, `--mmproj` donne la vision.
  Place disque vérifiée avant, sans compter ce qui est déjà reçu ; un téléchargement interrompu reprend.
- **Le serveur** : le même `llama-server` local, avec la clé, `--alias Bird-35B`, contexte de 32 768 jetons à partir
  de 64 Go (16 384 sinon). Bird local reçoit `BIRD_SERVED_MODEL=bird-35b` : il sert le profil Bird 35B (son gabarit,
  sa réflexion, les images envoyées au modèle) ; `bird start` s'en souvient (`~/.bird/bird.conf`). Avec ou sans carte
  NVIDIA, Bird 35B passe par llama.cpp (Metal, Vulkan ou le processeur). Windows : `$env:BIRD_SERVED_MODEL = 'bird-35b'`
  avant `install.ps1`, transmis à WSL.
- **Dans le chat**, le sélecteur affiche Bird 35B avec ses capacités (« Voit les images · Réflexion approfondie ·
  Outils · Contexte 1 M ») ; sur une installation Bird-S-4B, Bird 35B est grisé avec ce qu'il demande (« À installer :
  48 Go de mémoire ou plus »).

Panneau final : « Modèle : Bird-S-4B (Q8_0) · Apple M2 · Metal ».

**Suivi du démarrage.** Environ 25 Go libres sont vérifiés avant tout téléchargement. Le modèle (~8 Go) se télécharge
une seule fois, avec sa barre de progression, puis une barre suit les étapes réelles de vLLM lues dans son journal
(chargement sur la carte, réservation de la mémoire, optimisation, ouverture). Un arrêt est expliqué en une phrase
(mémoire de la carte, accès Hugging Face, disque plein, pilote). Journal : `~/.bird/logs/vllm.log`.

Bird est léger : son modèle s'installe où vous voulez, y compris sur votre propre machine. **Bird local** fait tourner
le harnais complet de Bird (routage, outils, modules, empreinte) chez vous, devant votre serveur vLLM, et vous l'utilisez
soit depuis le chat hébergé (https://www.askbird.io), soit directement dans votre navigateur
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

Tout-en-un : `curl -fsSL https://www.askbird.io/install.sh | sh` installe Bird dans `~/.bird`, démarre vLLM puis
cette commande, et ouvre la page déjà appairée (`bird stop` pour arrêter, voir « La commande bird »).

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
  `https://www.askbird.io` ; `--allow-origin` pour une autre instance ; https obligatoire, http seulement pour
  127.0.0.1/localhost ; aucun joker). CORS ne renvoie que cette origine (`Vary: Origin`), jamais `*`, jamais de
  cookies (`credentials: "omit"`). Une autre origine reçoit 403 sans en-tête CORS : elle ne peut rien lire.
- **Private / Local Network Access.** La prévalidation de Chrome (`Access-Control-Request-Private-Network: true`) reçoit
  `Access-Control-Allow-Private-Network: true` pour l'origine autorisée seulement. Les navigateurs récents peuvent
  demander l'autorisation d'accéder aux appareils du réseau local : acceptez-la pour le site du chat. La page passe
  `targetAddressSpace: "loopback"` à ses requêtes (ignoré ailleurs).
- **Clé d'appairage, et rien d'autre.** La confiance ne repose jamais sur un en-tête : un programme de la machine,
  de n'importe quel compte, peut envoyer `Origin: https://www.askbird.io`, `Origin: http://127.0.0.1:8765` ou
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

## Mode sécurisé · en préparation (dossiers préparés ; ancien « Mon ordinateur · bêta »)

Le mode sécurisé sera le seul mode qui accède à l'ordinateur (`docs/SECURE_MODE.md`). **Aujourd'hui, Bird ne lit aucun
fichier** : ce panneau ne fait que préparer la liste des dossiers, et l'interface le dit sans rien promettre. Le
panneau s'appelle « Mode sécurisé · en préparation », son état vide dit « aujourd'hui, Bird ne lit aucun fichier de
votre ordinateur », la liste est suivie de « Bientôt : Bird cherchera dans ces dossiers. Aujourd'hui, Bird ne lit
encore aucun fichier. », et la puce au-dessus de la zone de saisie affiche « 2 dossiers · Bientôt : Bird cherchera
dans ces dossiers » (FR/EN). C'est Bird local qui dit si la recherche existe (`"search": false` dans
`GET /api/local/folders`) : la page n'affiche autre chose que le jour où il répond `true`.

- **Choisir.** Réglages → « Mode sécurisé · en préparation » (visible seulement quand le chat est relié à Bird local, ou sur la
  page qu'il sert). Personne ne tape de chemin : « Choisir un dossier… » ouvre **la vraie fenêtre de sélection de
  dossier du système**, sur la machine de la personne (`POST /api/local/folders/pick`, `birds/web/local_dialogs.py`) :
  Windows, l'explorateur moderne (IFileOpenDialog par PowerShell, FolderBrowserDialog en secours) ; WSL, la même
  fenêtre Windows par `powershell.exe`, le chemin converti par `wslpath -u` ; macOS, `osascript` ; Linux, `zenity`,
  sinon `kdialog`, sinon tkinter. Les raccourcis Documents, Bureau, Téléchargements (ceux de Windows sous WSL, ceux de
  OneDrive quand Windows les y range) ouvrent une fenêtre native « Autoriser Bird à lire ce dossier ? » ; « Saisir un
  chemin », lien discret, aussi. Sans bureau, la question est posée dans le terminal de Bird local ; sans bureau ni
  terminal, le panneau donne la commande `--folder`. Une fenêtre à la fois, fermée après deux minutes.
- **Jamais sur un simple appel.** Un dossier n'entre dans la liste que par la personne, sur sa machine : la fenêtre de
  sélection du système (le choix vaut accord), un « Autoriser » dans la fenêtre native, ou `--folder CHEMIN` au
  lancement (`FolderStore.add(…, via=…)` n'a pas de valeur par défaut). Le chat hébergé appairé ne peut rien ajouter
  seul. Les commandes sont des listes constantes, jamais un shell : le seul texte variable (titre, question, nom du
  dossier) passe par des variables d'environnement (`WSLENV` sous WSL), ou un argument collé à `--text=` pour zenity.
- **Liste.** Icône, nom en gras, chemin abrégé (`~/…`, `C:\…\Documents`) et nombre de fichiers lisibles (borné à
  2 000 et 0,15 s par dossier). « Retirer » (au survol et au focus ; toujours visible au tactile, une corbeille à
  360 px) retire la ligne aussitôt, avec « Annuler » pendant 5 s ; Bird local n'est prévenu qu'ensuite (envoi
  `keepalive` si la page se ferme). Au-dessus de la zone de saisie, une puce « 2 dossiers » ramène à ce panneau.
- **Gardé** dans `~/.bird/folders.json` (`$BIRD_HOME`, droits 0600, écrit de façon atomique) ; un fichier modifié à
  la main est revérifié au chargement (un dossier refusé n'y reste pas). Chaque ajout, refus ou retrait laisse une
  ligne dans `~/.bird/folders-audit.log` (0600 : quand, quoi, par quel moyen ; jamais le contenu d'un fichier).
- **Refusés, en mots simples** (`birds/web/local_folders.py`, jamais de chemin réel dans le message) : un chemin
  relatif ou inexistant, un fichier, la racine d'un disque, votre dossier personnel lui-même ou un dossier qui le
  contient, `/home`, `C:\Users`, les dossiers d'autres comptes (tous les homes de `pwd`, `C:\Users\<autre>`), les
  dossiers du système et des programmes, les dossiers de secrets et les dossiers cachés de votre dossier personnel,
  les chemins réseau et de périphérique (`//`, `\\`, `\\?\`, `\\.\`, avant et après résolution des liens), les
  disques montés ou amovibles (`/media`, `/run/media`, `/Volumes`, un point de montage, les systèmes de fichiers de
  `/proc/mounts` drvfs, 9p, nfs, cifs, sshfs… ; sous WSL, seul `C:\Users\<vous>\…` est lu), un dossier qui ne vous
  appartient pas ou placé sous un dossier modifiable par tous sans sticky bit, les dossiers de Bird lui-même
  (`$BIRD_HOME`, ses réglages, son dossier d'installation). Bird local lancé en root (sans `sudo` depuis un compte)
  n'accorde rien. Les liens symboliques sont résolus : un lien vers `~/.ssh` est refusé comme `~/.ssh`.
- **Red team du 30/11/2026** (`tests/test_local_folders.py`, `test_redteam_*`). Trois défauts corrigés : (1) un chemin
  tapé depuis le chat hébergé suivait deux parcours (refus immédiat s'il n'existait pas, fenêtre s'il existait) : il
  suit maintenant le même, la question est posée sur la machine et la page n'apprend rien sans un « Autoriser » ; un
  nom refusé par les règles (dossier caché, système, trop large) l'est avant tout regard sur le disque ; (2) le nom
  d'un dossier (texte venu du disque) pouvait réécrire la question lue par la personne : sauts de ligne, caractères
  de contrôle (séquences de terminal), caractères invisibles ou de sens d'écriture deviennent « ? » dans la fenêtre,
  le terminal et la liste (`local_dialogs.one_line`) ; (3) un dossier remplacé par un lien pendant que la fenêtre
  était ouverte entrait dans la liste sous son nouveau contenu : ce qui est ajouté est exactement ce qui a été lu,
  sinon rien (refus « changed ») ; (4) un lien vers un dossier fermé (`~/lien` → `~/.ssh`) recevait un refus
  immédiat et précis, ce qui disait à la page ce que le disque contient : même parcours que les autres, et une seule
  réponse neutre ; (5) preuves C10 de l'audit closes (`tests/security/test_sec_files.py`) : dans un dossier préparé,
  rien de caché (`.env`, `.git`, `.npmrc`), aucune clé (`id_rsa*`, `*.pem`, `*.key`, `*.p12`), aucun coffre de mots de
  passe (`*.kdbx`, `wallet.dat`, « Login Data ») ne sera lisible (`FolderStore.allows`) ; sous Windows et WSL, un
  profil que Bird ne sait pas attribuer à la personne est refusé comme celui d'un autre compte. Vérifié sans défaut : aucun champ de l'appel ne tient lieu de réponse native ; sans
  la clé (origine imitée, clé fausse, clé dans un cookie ou dans l'URL, autre nom d'hôte) aucune fenêtre ne s'ouvre ;
  deux sélecteurs à la fois n'ouvrent qu'une fenêtre (409 pour l'autre). Limite connue : `bird open` et l'installeur
  passent le lien (avec la clé) au navigateur par sa ligne de commande, lisible un instant par un autre compte de la
  même machine (`/proc`) ; sans effet sur un ordinateur personnel à un seul compte.
- **API locale** (derrière la même garde que le chat : la clé d'appairage sur chaque appel, quelle que soit l'origine) :
  `GET /api/local/folders` (liste par identifiants, raccourcis, ce que la machine sait ouvrir), `POST
  /api/local/folders/pick` (la fenêtre du système), `POST /api/local/folders` avec `{"shortcut": …}` ou `{"path": …}`
  (après la fenêtre « Autoriser »), `DELETE` avec `{"id": …}`, toujours en JSON (un formulaire simple est refusé,
  415). Un chemin tapé depuis une autre origine reçoit un refus générique (pas d'oracle sur ce qui existe). Le
  déploiement hébergé n'a pas ces routes, ne les annonce pas au modèle et n'affiche aucun panneau (vérifié par
  `tests/test_local_folders.py` et l'e2e).

## Empreinte

Sur Bird local, l'énergie est **estimée pour votre machine** à partir des tokens (les repères publiés d'un serveur vLLM,
comme sur le déploiement), ou **mesurée** sur votre carte graphique avec `--measure-gpu` (échantillonnage nvidia-smi).
La page Empreinte le dit en une ligne ; `--grid-intensity` donne les émissions de votre réseau électrique.

## Réflexion adaptée au modèle local

Bird local lit ce que le serveur du modèle peut tenir, au démarrage puis à chaque reconnexion : le contexte (vLLM
`/v1/models` → `max_model_len` ; llama.cpp `/props` → `n_ctx` ; Ollama `/api/ps` → `context_length`) et le débit (une courte génération au démarrage, puis
chaque vraie génération). Une seule table, calculée à partir des budgets du harnais (`birds/harness/capacity.py`,
`scripts/local_levels.py`), dit quels oiseaux du Mode Réflexion tiennent : contexte 4 096 → Colibri ; 8 192 → Colibri,
Hirondelle ; 12 288 → + Faucon, Chouette ; 16 384 et un débit d'au moins 38 jetons/s → les cinq et le Mode Agent.
« Auto » choisit seulement parmi eux. Le serveur applique la politique (niveau ramené au plus proche permis, Mode Agent
non déclenché, historique borné au contexte) ; la page passe sur « Auto » avec une ligne discrète (« Bird local :
réflexion adaptée à votre carte »), grise les oiseaux hors de portée avec la raison au survol et dans l'aide
(« Indisponible sur ce modèle local : contexte 8 k »), et rend le choix de la personne en revenant au modèle hébergé.
Un serveur qui ne dit pas son contexte (LM Studio) n'a pas de règle de contexte jusqu'au premier refus, dont le
contexte est retenu ; un redémarrage du modèle (vu à la reconnexion ou à un autre contexte) remesure le contexte et le
débit. Un oiseau grisé ne se choisit pas : le choix de la personne reste intact. `/api/health` le dit (`local_model` :
`context`, `tokens_per_s`, `levels`, `agent`, `off`). Mesures :
`docs/measures/local-reflexion-2026-11-29.md`.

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
- `tests/test_install_llamacpp.py` : `install.sh` sans NVIDIA, joué dans sh avec de faux `uname`/`sysctl`/`curl` : Mac
  à puce Apple (Metal, aussi sous Rosetta), Mac Intel et Linux (processeur), Vulkan, mémoire faible → Q5_K_M, sommes
  SHA-256 (archive fausse jamais ouverte), ni sudo ni PATH, clé 0600, étapes lues dans un vrai journal de llama-server,
  raisons d'arrêt ; sonde de Bird local face à llama.cpp (`json_schema` d'abord).
- `tests/security/` : banc de sécurité (requêtes sortantes enregistrées, invariant `assert_no_private_egress`, faux
  vLLM scripté) ; C3 : aucun en-tête imité, d'un autre processus ou du compte `nobody` (en root), n'atteint les fichiers.
- `tests/js/local.test.mjs` : clé, lien collé, stockage, routage des requêtes, images, sonde et appairage (fetch simulé),
  bascule de mode dans `core.js`, parité FR/EN.
- `tests/e2e/bird_local.spec.js` : un faux serveur compatible OpenAI (`tests/fixtures/fake_vllm.py`), Bird local et une
  page hébergée ; choix, carte « ne répond pas », lien de l'installeur (relié sans rien taper), sans clé : carte
  « collez le lien » (lien faux puis juste), tour complet par la machine,
  empreinte, déconnexion, page servie localement, arrêt en cours de conversation ; « Mon ordinateur » (fenêtre du
  système simulée par `tests/fixtures/fake_dialogs/zenity` : refus de `/etc`, dossier choisi, raccourci Documents,
  puce « 2 dossiers », retrait ; rien sur le chat hébergé seul) ; captures 360/1280, clair/sombre.
- `tests/e2e/local_folders.spec.js` : le panneau seul, sur la page servie par Bird local lancé avec un compte ordinaire
  (état vide, refus, choix, deux dossiers, « Non » puis « Autoriser », « Retirer » puis « Annuler », chemin saisi,
  « En savoir plus ») ; captures FR/EN, clair/sombre, 360 et 1280 px dans `shots/folders/`.
- `tests/test_local_capacity.py` : table, seuils, ramenée au plus proche, « Auto » restreint, historique borné, contexte
  vLLM et llama.cpp simulés, débit, reconnexion, `/api/health`, rien de changé sans Bird local ;
  `tests/js/reflexion-local.test.mjs` : limites, repli sur « Auto », curseur grisé et raison ;
  `tests/e2e/local_reflexion.spec.js` : faux vLLM à 8 192, page hébergée en Bird local, FR/EN, clair/sombre, 360/1280.
- `tests/test_local_folders.py` : validation des chemins (système, secrets, WSL, Windows, macOS, liens, montages,
  propriétaires, autres comptes, root), persistance et audit 0600, fenêtres natives simulées par système (arguments
  constants, pas d'injection, délai, une seule à la fois), aucun ajout sans réponse native, API derrière la garde,
  `--folder`, absence totale côté hébergé. `tests/js/folders.test.mjs` : affichage,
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

After the one-line install: `bird stop` (the server, its engines and orphan engines; ports checked; « card freed
(X GB) »; idempotent), `bird start` (remembered settings, no reinstall, offline when the model is cached), `bird status`,
`bird logs`, `bird open`. On Windows: `~\.bird\bird.cmd stop | start | …` and the « Arrêter Bird » / « Démarrer Bird »
shortcuts on the Desktop and in the Start menu; the final panel never shows `sh …` there. Linux desktops get the same
two entries in the applications menu. `bird` goes on the PATH only through an existing `~/.local/bin`.

Security: loopback bind and exact `Host` check (DNS rebinding); one exact allowed origin (default
`https://www.askbird.io`, `--allow-origin` to change), CORS for it alone, no credentials; Chrome's Private Network
Access preflight answered for it alone; trust never rests on a header: every `/api/*` call, whatever its origin, carries
the 132-bit pairing key (`X-Bird-Pair`, constant-time compare; kept 0600 in `~/.config/bird/local.json`, never in a log
or on Bird local's command line; calls without it rate limited on their own, the paired client never locked out); the
key rides in the link's fragment, is kept in this browser once Bird local accepted it (a crafted link never replaces a
key that works; `--link` only reads, never makes a key), and « Forget the key » removes it; the hosted CSP gains exactly `http://127.0.0.1:8765 http://localhost:8765` in
`connect-src` and `img-src`, nothing wider (`BIRD_LOCAL_BIRD_PORT=off` removes it); rate limit; the hosted server never
sees a local conversation, not even from a new tab without the key (it asks the machine, which asks for the key).
A model server down behind Bird local gets its own card with the `vllm serve` command; Safari users are told to open
http://127.0.0.1:8765 directly. Energy is estimated for your machine from tokens, or measured with `--measure-gpu`.

Reasoning fitted to the local model: Bird local reads what the model server holds (vLLM `max_model_len`, llama.cpp
`n_ctx`, Ollama `context_length`, the decode speed) at start, at each reconnection and after a restart of the model; one table computed from the harness's budgets
(`birds/harness/capacity.py`) gives the birds it can run: 4 096 → Hummingbird; 8 192 → + Swallow; 12 288 → + Falcon,
Owl; 16 384 at 34 tokens/s or more → all five and Mode Agent. « Auto » picks among them; the server applies it; the page
switches to « Auto » with one quiet line, greys out the others with their reason, and gives the person's own choice
back on the hosted model.

Mac, or a PC without an NVIDIA card: `install.sh` runs Bird with llama.cpp and the GGUF build
(`adubrou/Bird-S-4B-GGUF`, same Hugging Face login): Metal on Apple Silicon (`-ngl 99`), the processor on an Intel Mac
or a Linux/WSL machine (Vulkan when a real graphics chip is seen). Q8_0 (4.5 GB, same next token as the full model at 97.6 % of positions on a fixed French text), Q5_K_M
with 8 GB of memory or less (`BIRD_GGUF`), vision included; 8,192 tokens of context, 16,384 from 16 GB. The official
llama.cpp release `b12400` is pinned with each archive's SHA-256 in the script, kept in `~/.bird/llama.cpp` (no sudo,
no PATH change; macOS quarantine lifted from that folder only; Homebrew as a fallback only if present).
`llama-server` listens on 127.0.0.1:8080 only (the next free port if another app has it; `LLAMA_PORT` to choose), with a random key (`~/.bird/llama.key`, 0600) passed to Bird local
through its environment; working settings are kept in `~/.bird/llama.conf`; `stop.sh` stops it too; a llama-server of yours is never stopped. On a processor it
works but slowly (measured on 4 Xeon cores, Q8_0: 5 to 7 tokens a second, 30 s to 1 min 30 for a turn with a tool),
and the installer says so first. Final panel: « Model: Bird-S-4B (Q8_0) · Apple M2 · Metal ».

Bird 35B locally, for machines with the memory: `curl -fsSL https://www.askbird.io/install.sh | BIRD_SERVED_MODEL=bird-35b sh`
installs Bird 35B (35 billion parameters, designed in France; reads images, reasons, calls its tools natively) on the
same llama.cpp path. `Q4_K_M` (36 GB in parts + 0.9 GB vision) needs **48 GB of memory or more** and 40 GB of free
disk; `Q8_0` (60 GB) needs **72 GB or more** and 64 GB of disk, chosen from 96 GB (`BIRD_GGUF` to choose). Memory
(unified memory on a Mac) is read before any download; below the threshold the installer stops with the exact numbers
and points back to Bird-S-4B. Every part of the chosen file (`hf download --include "*Q4_K_M*"`) and the vision
projector `mmproj-bird-35b-v3-f16.gguf` come from `adubrou/bird-35b-v3-gguf`; llama.cpp opens the first part
(`…-00001-of-0000N.gguf`) with `--mmproj`, `--alias Bird-35B`, 32,768 tokens of context from 64 GB. Bird local gets
`BIRD_SERVED_MODEL=bird-35b` and serves the Bird 35B profile; `bird start` remembers it. With or without an NVIDIA card
the 35B goes through llama.cpp. Windows: set `$env:BIRD_SERVED_MODEL = 'bird-35b'` before `install.ps1` (passed to
WSL). In the chat, the picker shows Bird 35B with its capabilities; on a Bird-S-4B install it is greyed with what it
needs (« To install: 48 GB of memory or more »).

My computer · beta: Settings → « My computer » (only when the chat is linked to Bird local, or on the page it serves)
lists the folders Bird may read, **read only**, with nothing leaving the computer; « Add a folder » takes a full path
(a Windows path under WSL), your Documents folder is suggested but never granted without a click, `--folder PATH` does
the same from the command line, and a chip « 2 folders » sits above the message box. Kept in `~/.bird/folders.json`
(0600). Refused with a clear message: disk roots, your home itself and the folders holding it, system and program
folders, secrets (`~/.ssh`, `~/.gnupg`, `~/.aws`, `~/.config/gh`, keyrings, `AppData`, `~/.bird`), hidden folders of
the home; links are resolved first. `GET/POST/DELETE /api/local/folders` sits behind the same guard (JSON only); the
hosted deployment has no such route.


## Bêta fermée

Demande du propriétaire (02/12/2026) : « pour Bird local, bloque l'accès pour l'instant aux personnes autorisées à
participer à la bêta et qui sont inscrites ». Code : `birds/web/local_beta.py`, `birds/web/static/beta.js` ; base :
`deploy/supabase/migrations/0004_local_beta.sql` ; tests : `tests/test_local_beta.py`, `tests/js/beta.test.mjs`,
`tests/e2e/beta.spec.js`.

**Réglage.** `BIRD_LOCAL_BETA=closed` (défaut sur Vercel) ou `open` (comme avant : tout le monde). Un serveur lancé
ailleurs, et `Settings()` dans le code, restent ouverts. `BIRD_LOCAL_BETA_EMAILS=a@b.fr,c@d.fr` autorise des adresses
sans passer par la base (amorçage). Les comptes (`docs/QUOTAS.md` § 15) doivent être actifs : sans eux, personne.

**Ce que le site fait, beta fermée :**

| Point | Personne non connectée ou non invitée | Personne invitée |
|---|---|---|
| `/api/health` → `local_bird` | `{"offered": false, "beta": "closed", "signed_in": …, "requested": …}` | `{"offered": true, "beta": "allowed"}` |
| Page | « Bird local · bêta fermée » + « Demander l'accès » (accueil, Réglages → Modèle) ; jamais une commande d'installation ; les autres invitations (cartes d'erreur, carte du lancement, carte du quota, menu du modèle) ne proposent plus Bird local | les commandes avec ticket, comme avant |
| `GET /install.sh`, `/install.ps1` | 403, quelques mots vers la bêta | avec `?t=<ticket>` valide : le script, ticket et site glissés dedans (`Cache-Control: no-store`) |
| `POST /api/search/relay` | 403 `beta_closed` sans jeton de relais valide | avec `X-Bird-Relay: <jeton>` de l'installation |
| `POST /api/quote/relay` | 403 `beta_closed` sans jeton de relais valide | avec `X-Bird-Relay: <jeton>` de l'installation |

« Demander l'accès » : sans compte, il ouvre d'abord la connexion ; avec un compte, il inscrit la personne sur la liste
d'attente (`bird.beta_requests` : identifiant, date, message facultatif ; l'adresse reste dans `auth.users`).

**Ticket et jeton.** Le ticket d'installation est signé par le serveur (clé dérivée de `BIRD_SIGNING_SECRET`), lié à
la personne, valable **30 minutes**, à usage « install » seulement ; il n'ouvre rien d'autre et il est revérifié
(personne toujours invitée) à chaque téléchargement. À la fin de l'installation, `bird_local.py --redeem` l'échange
**une seule fois** (`POST /api/local/beta/redeem`) contre un **jeton de relais** propre à cette machine (`brl_…`,
256 bits) : seul son SHA-256 est en base (`bird.local_installs`), le jeton est gardé en 0600 dans
`~/.config/bird/relay.json` (ou `BIRD_RELAY_TOKEN`), envoyé avec chaque recherche relayée. Vérifié côté serveur au
plus toutes les 5 minutes par instance : une révocation agit sous 5 minutes. Un échange refusé n'empêche pas
l'installation : Bird local marche, sa recherche web passe par Wikipédia.

**Ce qui n'est pas touché.** Bird local lui-même (sa page sur `http://127.0.0.1:8765`, son appairage
`/api/local/pair`, qui tourne sur la machine de la personne et n'accorde rien sur le site), le mode sécurisé, et un
navigateur déjà relié à son Bird local (il le garde, même déconnecté). Un Bird local déjà installé sans jeton (avant
la bêta fermée) continue de marcher hors ligne ; seule sa recherche relayée reçoit « bêta fermée » et passe par
Wikipédia (réinstaller avec le lien personnel donne le jeton).

**Administrer** (SQL du tableau de bord Supabase) :

```sql
select public.bird_beta_grant('camille@example.org', 'bêta janvier');   -- inviter (avant ou après l'inscription)
select public.bird_beta_revoke('camille@example.org');                   -- retirer, et révoquer ses installations
select u.email, r.created_at, r.message                                   -- la liste d'attente
  from bird.beta_requests r join auth.users u on u.id = r.user_id order by r.created_at;
select email, granted_at, revoked_at, note from bird.beta_access order by granted_at desc;
update bird.local_installs set revoked_at = now() where id = '<uuid>';    -- révoquer une seule machine
```

**Ce que la bêta fermée ne couvre pas.** Elle ferme ce que **le site** propose. Le dépôt Git
(`github.com/dubrouarthur/BirdS`, **public** au 02/12/2026, vérifié) et les modèles sur Hugging Face
(`adubrou/Bird-S-4B`, `-FP8`, `-GGUF` ; visibilité non vérifiée d'ici) restent accessibles à qui les connaît : une
installation à la main reste possible. Pour une vraie fermeture, le propriétaire rend le dépôt privé et les modèles
« gated » ou privés sur Hugging Face (les scripts savent déjà demander une connexion Hugging Face).
