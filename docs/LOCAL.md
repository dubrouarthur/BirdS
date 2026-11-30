# Bird local — le modèle sur votre machine

**Le plus simple :**

- Linux / macOS : `curl -fsSL https://www.askbird.io/install.sh | sh`
- Windows (PowerShell) : `irm https://www.askbird.io/install.ps1 | iex` — avec WSL (recommandé pour une carte
  NVIDIA, `wsl --install` une fois) tout s'installe dans WSL ; sans WSL, Bird se branche sur un serveur compatible
  OpenAI déjà lancé (LM Studio, Ollama, vLLM : `$env:BIRD_VLLM_URL`).

À la fin, le script ouvre **le chat web (askbird.io) déjà relié à votre machine** : vous restez sur la page de
Bird, vos messages vont à votre ordinateur. Aucun code à taper : votre Bird local n'accepte que l'origine du chat
(envoyée par le navigateur, qu'une page ne peut pas imiter), et le navigateur vous demande lui-même l'accès au
réseau local. Toute autre adresse reste refusée ; `--require-code` redemande le code partout. Ensuite, le chat le
propose de lui-même quand Bird tourne (« Bird tourne sur votre ordinateur · L'utiliser »), l'accueil a sa ligne
« Bird peut aussi tourner sur votre ordinateur » (une tuile sur téléphone) et le menu du modèle son entrée en un clic.
La page servie par Bird local (http://127.0.0.1:8765) marche aussi, sans code.

**Recherche web.** Rien à régler : sans moteur à lui, Bird local utilise la recherche du chat web
(`POST https://www.askbird.io/api/search/relay`, recherche seule, 30 par minute ; les pages sont lues depuis
votre machine). Pour votre propre moteur : `BIRD_SEARXNG_URL` (ou `BIRD_BRAVE_API_KEY`), transmis par les
installateurs, y compris dans WSL. Bird local dit au démarrage quelle recherche il utilise.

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
| Moniteur | `bird monitor` | `~\.bird\bird.cmd monitor`, ou la fenêtre de « Démarrer Bird » |
| Pour un script | `bird status --json` | `~\.bird\bird.cmd status --json` |

- `bird stop` arrête Bird et le modèle **avec ses moteurs** : il relève tout l'arbre des processus avant le premier
  signal (un `VLLM::EngineCore` dont le serveur meurt n'est plus son fils et garderait la mémoire de la carte), laisse
  20 s pour un arrêt propre (`BIRD_STOP_WAIT`), force ce qui résiste, arrête aussi les moteurs orphelins (jamais ceux
  d'un serveur vivant), vérifie que les ports sont libres et dit ce que la carte a retrouvé (« Modèle arrêté · carte
  libérée (5,6 Go) »). Sans rien à arrêter : « Bird est déjà arrêté. », sans erreur. Un pid mémorisé n'est suivi que
  s'il désigne encore Bird ou vLLM (un pid se réutilise). Un serveur du modèle que Bird n'a pas lancé (`BIRD_VLLM_URL`,
  LM Studio, Ollama) n'est jamais touché. `sh ~/.bird/stop.sh` reste valable et passe par le même arrêt.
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
- `bird quit` est un autre nom de `bird stop`. `bird status --json` écrit une ligne pour vos scripts : `state`
  (`ready`, `loading`, `stopped`), `bird`, `model_server`, `url`, `link`, `model`, `engine`, `base_url`, `gpu` (nom,
  mémoire occupée et totale en Mo, ou `null`) ; code de sortie 0 quand Bird est prêt, 3 sinon.

**Le moniteur (`bird monitor`).** Un tableau de bord de terminal qui reste ouvert, aux couleurs de Bird. Il s'ouvre
à la fin de l'installation, avec « Démarrer Bird » et avec `bird start` dans un terminal interactif ; jamais dans un
script (sortie redirigée, CI, `BIRD_NO_PROMPT=1`, `BIRD_NO_MONITOR=1`), où `bird monitor` écrit seulement l'état.

```
  ╭─ Bird · conçu en France                                         ● Bird prêt
  │
  │  Modèle        adubrou/Bird-S-4B-FP8 · vLLM
  │  Ouvrir Bird   https://www.askbird.io/#bird-local=8765
  │  En local      http://127.0.0.1:8765/
  │
  │  Carte         NVIDIA GeForce RTX 5070 Laptop GPU
  │  Utilisation   ███████████████████████████░░░   91 %
  │  60 s                      ▇▇▇█▁▁▁▁▁▁▇█▇▇█▇██▇█▇▇█▇▁▁▁▁▁▁█▇▇█▇██▇█▇▇█▇▇▁▁▁▁
  │  Mémoire       ███████████████████████░░░░░░░  6,0 / 8,0 Go
  │  Température   57 °C · puissance 86 W
  │
  │  Activité      1 requête en cours
  │  Vitesse       48 jetons/s
  │  60 s                       ▁▇█▇▅▅▅▇██▆▅▅▆▆▁▁▁▁▁▂█▇▅▄▅▇█▇▅▄▅▇█▆▁▁▁▁▁▁▇▅▄▆▇█
  │  Total         12 réponses · 6 478 jetons générés
  │  Énergie       0,78 Wh  carte, depuis l'ouverture du moniteur
  │
  ╰─ [O] Ouvrir Bird · [J] Journaux · [R] Redémarrer le modèle
     [Q] Quitter et arrêter Bird · [D] Détacher (Bird continue)
```

- **Ce qu'il lit, et où.** L'état : `/api/health` de Bird et `/v1/models` du serveur du modèle (« en chargement »
  tant que l'un des deux ne répond pas encore). La carte : `nvidia-smi --query-gpu=name,utilization.gpu,memory.used,
  memory.total,temperature.gpu,power.draw`, une fois par seconde. L'activité : les métriques du serveur du modèle
  (vLLM `/metrics` : `vllm:num_requests_running`, `vllm:generation_tokens_total`, `vllm:request_success_total` ;
  llama.cpp `/metrics`, que l'installateur active avec `--metrics`, ou `/slots`). La vitesse est la différence de deux
  lectures du compteur de jetons ; llama.cpp ne compte les jetons d'une réponse qu'à sa fin, c'est donc sa propre
  moyenne qui s'affiche pendant qu'il génère. L'énergie est la puissance de la carte additionnée seconde après
  seconde depuis l'ouverture du moniteur : une mesure, pas une estimation.
- **Rien n'est inventé.** Une valeur que le système ne donne pas n'apparaît pas : la puissance d'une carte de
  portable sous WSL (`[N/A]`) et donc l'énergie, le nombre de réponses avec llama.cpp, les métriques d'un serveur
  qui n'en publie pas (LM Studio, Ollama : le moniteur le dit, et affiche le débit que Bird a mesuré s'il le
  connaît). Sans carte NVIDIA (Mac, processeur) : la charge du processeur et la mémoire de la machine.
- **Touches.** `O` ouvre le chat, `J` montre les journaux (Ctrl+C y revient), `R` redémarre le modèle, `Q` arrête
  Bird et le modèle puis quitte, `D` détache : le moniteur se ferme, Bird continue. Ctrl+C détache aussi. Dans tous
  les cas le terminal est rendu tel qu'il était (écran alternatif, curseur, mode du clavier).
- **Affichage.** Redessiné sur place une fois par seconde, sans défilement ni scintillement ; s'adapte à la largeur
  (60 colonnes et plus ; une version compacte en dessous) ; lien du chat cliquable (OSC 8) ; sans couleur avec
  `NO_COLOR`, en ASCII hors UTF-8, et sans aucun code d'écran avec `TERM=dumb`. Une capture en texte :
  `python scripts/bird_monitor.py --once --width 80`.
- **Windows.** Avec WSL, la fenêtre de « Démarrer Bird » montre ce moniteur (titre « Bird ») : elle reste ouverte,
  `Q` arrête tout puis la ferme. Sans WSL (Bird branché sur votre serveur), un moniteur PowerShell plus simple :
  état, adresses et touches, sans les mesures qu'il ne sait pas lire. « Arrêter Bird » garde son résumé (« Modèle
  arrêté · carte libérée ») jusqu'à une touche, ou 15 s.

**La fenêtre et la vitesse (Windows + WSL).** Jusqu'ici, la fenêtre de « Démarrer Bird » se fermait seule au bout de
6 secondes, et Bird semblait ensuite ralentir. Ce que l'on sait, et ce que l'on suppose :

- *Établi (documentation de Microsoft, [Advanced settings configuration in WSL](https://learn.microsoft.com/windows/wsl/wsl-config)).*
  WSL arrête une distribution qu'il juge inactive (`[general] instanceIdleTimeout`, 15 000 ms par défaut ; `-1`
  désactive cet arrêt), puis la machine virtuelle elle-même (`[wsl2] vmIdleTimeout`, 60 000 ms par défaut, Windows 11).
  La même page décrit la « règle des 8 secondes » : Linux s'arrête quelques secondes après la fermeture de toutes ses
  fenêtres. Or Bird et le modèle étaient lancés en arrière-plan (`nohup`) depuis une fenêtre qui se fermait 6 secondes
  plus tard : il ne restait alors aucune session WSL ouverte.
- *Rapporté, pas garanti.* Microsoft ne précise pas ce qui compte comme « inactif ». D'après les retours d'utilisateurs
  (discussions du dépôt microsoft/WSL), un processus en arrière-plan ne suffit pas toujours à garder la distribution
  en vie, et cela varie selon la version de WSL. Quand WSL s'arrête, le modèle est déchargé de la carte : la réponse
  suivante attend son rechargement, ou échoue. C'est l'explication la plus probable de ce « ralentissement ».
- *Supposé, non vérifié.* Windows peut aussi réduire la priorité d'un programme sans fenêtre (mode efficacité), et un
  portable sur batterie bride sa carte graphique. Nous ne l'avons pas mesuré : si Bird reste lent fenêtre ouverte,
  branchez le portable sur secteur et regardez la ligne « Utilisation » du moniteur pendant une réponse.

Ce que Bird fait maintenant : la fenêtre reste ouverte (le moniteur est une session WSL active) ; et si vous la
détachez ou lancez Bird depuis un script, `bird.cmd` garde une session WSL sans fenêtre tant que Bird tourne
(`bird keepalive` : une seule, qui se termine quand Bird s'arrête et que `bird stop` arrête aussitôt). Vous pouvez
aussi retirer l'arrêt automatique de WSL : l'installateur le propose (réponse par défaut : non) et ne modifie jamais
`%UserProfile%\.wslconfig` sans votre accord ; l'ancien fichier est gardé en `.wslconfig.bak-bird-veille`.

```ini
[general]
instanceIdleTimeout=-1
[wsl2]
vmIdleTimeout=-1
```

Le réglage prend effet au prochain démarrage de WSL (`wsl --shutdown`, ce qui arrête Bird). Contrepartie : WSL garde
alors sa mémoire jusqu'à `wsl --shutdown`. La valeur `-1` est documentée pour `instanceIdleTimeout` ; pour
`vmIdleTimeout`, elle est d'usage courant mais la documentation ne donne qu'une durée en millisecondes.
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

- **Fichier selon la mémoire** (`sysctl hw.memsize` sur Mac, `/proc/meminfo` sous Linux) : Q8_0 (4,5 Go, 97,6 % du
  modèle complet sur birds-bench) ; avec 8 Go ou moins, Q5_K_M (3,1 Go, 93,5 %) : Q8_0, la vision et le cache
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
   Bird sur http://127.0.0.1:8765, ouvre l'application dans votre navigateur et affiche un **code d'appairage**
   (par exemple `K7QM-W4XD`). Si vLLM ne répond pas, elle affiche la commande exacte à lancer et s'arrête.

3. **Dans le chat** : Réglages → Modèle → « Bird local (votre machine) » (ou un clic sur la pastille du modèle, en haut),
   tapez le code, « Se connecter au Bird local ». La pastille affiche « Bird local » (badge vert calme) ; « Revenir au
   modèle hébergé » vous ramène au modèle hébergé, « Oublier le code » l'efface de ce navigateur.

Tout-en-un : `curl -fsSL https://www.askbird.io/install.sh | sh` installe Bird dans `~/.bird`, démarre vLLM puis
cette commande, et ouvre la page déjà appairée (`bird stop` pour arrêter, voir « La commande bird »).

Options : `--vllm-url URL` (défaut `http://127.0.0.1:8000/v1`), `--model NOM` (défaut : le modèle servi, un Bird de
préférence), `--port 8765`, `--allow-origin ORIGINE` (répétable, remplace la liste par défaut), `--no-browser`,
`--new-code` (nouveau code, l'ancien ne marche plus), `--measure-gpu` (énergie mesurée par nvidia-smi),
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
- **Code d'appairage.** Chaque appel d'API (y compris depuis la page servie par Bird local) porte l'en-tête
  `X-Bird-Pair` ; comparaison à temps constant (`hmac.compare_digest`). Code de 8 caractères sans lettres ambiguës
  (~39 bits), conservé entre deux lancements dans `~/.config/bird/local.json` (droits 0600) ; `--new-code` le change.
  Après 8 codes faux en une minute, l'API se verrouille une minute (429), y compris pour le bon code : celui qui
  devine n'apprend rien pendant le verrou. Seuls `/api/health` (sans le code ni l'URL
  vLLM) et les images signées répondent sans code. La commande ouvre `http://127.0.0.1:8765/#pair=CODE` : le fragment
  ne quitte jamais le navigateur et la page l'efface de la barre d'adresse.
- **Côté navigateur**, le code est gardé dans `sessionStorage` (cet onglet) ; dans `localStorage` seulement avec « Se
  souvenir de ce code sur cet appareil ». « Oublier le code » et « Tout effacer » le suppriment. Un nouvel onglet sans
  le code reste en Bird local : la requête part vers la machine, qui demande le code ; jamais de repli silencieux vers
  le modèle hébergé.
- **Journaux** : `install.sh` met `~/.bird/logs` (qui contient le code affiché) en mode 700.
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
- **API locale** (derrière la même garde que le chat : origine du chat hébergé, page servie localement, ou code) :
  `GET /api/local/folders` (liste, suggestion, exemple adapté au système), `POST` et `DELETE` avec `{"path": …}` en
  JSON (un formulaire simple est refusé, 415 ; `DELETE` ajouté à la prévalidation CORS). Le déploiement hébergé n'a
  pas cette route, ne l'annonce pas au modèle et n'affiche aucun panneau (vérifié par `tests/test_local_folders.py` et
  l'e2e).

## Empreinte

Sur Bird local, l'énergie est **estimée pour votre machine** à partir des tokens (les repères publiés d'un serveur vLLM,
comme sur le déploiement), ou **mesurée** sur votre carte graphique avec `--measure-gpu` (échantillonnage nvidia-smi).
La page Empreinte le dit en une ligne ; `--grid-intensity` donne les émissions de votre réseau électrique.

## Réflexion adaptée au modèle local

Bird local lit ce que le serveur du modèle peut tenir, au démarrage puis à chaque reconnexion : le contexte (vLLM
`/v1/models` → `max_model_len` ; llama.cpp `/props` → `n_ctx` ; Ollama `/api/ps` → `context_length`) et le débit (une courte génération au démarrage, puis
chaque vraie génération). Une seule table, calculée à partir des budgets du harnais (`birds/harness/capacity.py`,
`scripts/local_levels.py`), dit quels oiseaux du Mode Réflexion tiennent : contexte 4 096 → Colibri ; 8 192 → Colibri,
Hirondelle ; 12 288 → + Faucon, Chouette ; 16 384 et un débit d'au moins 34 jetons/s → les cinq et le Mode Agent.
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
copier), « Réessayer » et « Revenir au modèle hébergé ». Si Bird local a été relancé avec un nouveau code, le tour
demande de se reconnecter dans les réglages. Si Bird local répond mais pas vLLM, la carte « Le modèle ne répond pas
sur votre machine » donne la commande `vllm serve …`. Si le serveur sert un autre modèle que Bird (sans `--model`), la
commande le signale.

Limites connues : Safari bloque les appels d'une page https vers `http://127.0.0.1` ; utilisez alors directement
http://127.0.0.1:8765 (l'application complète, servie par Bird local) ; sur Safari (et tout navigateur iOS), la carte
« ne répond pas » le dit. Firefox et les navigateurs Chromium acceptent. Sous Windows, la commande s'affiche sans
planter sur une console cp1252.

## Tests

- `tests/test_local.py` : Host, origines, CORS et prévalidation PNA, code (forme, comparaison, verrouillage), limite de
  débit, CSP hébergée, sonde vLLM simulée (modèle choisi, sorties structurées, panne, clé), commande.
- `tests/test_install_llamacpp.py` : `install.sh` sans NVIDIA, joué dans sh avec de faux `uname`/`sysctl`/`curl` : Mac
  à puce Apple (Metal, aussi sous Rosetta), Mac Intel et Linux (processeur), Vulkan, mémoire faible → Q5_K_M, sommes
  SHA-256 (archive fausse jamais ouverte), ni sudo ni PATH, clé 0600, étapes lues dans un vrai journal de llama-server,
  raisons d'arrêt ; sonde de Bird local face à llama.cpp (`json_schema` d'abord).
- `tests/js/local.test.mjs` : code, stockage, routage des requêtes, images, sonde et appairage (fetch simulé),
  bascule de mode dans `core.js`, parité FR/EN.
- `tests/e2e/bird_local.spec.js` : un faux serveur compatible OpenAI (`tests/fixtures/fake_vllm.py`), Bird local et une
  page hébergée ; choix, carte « ne répond pas », appairage (code faux puis juste), tour complet par la machine,
  empreinte, déconnexion, page servie localement, arrêt en cours de conversation ; « Mon ordinateur » (refus de
  `/etc`, ajout d'un dossier de test, suggestion Documents, puce « 2 dossiers », retrait ; rien sur le chat hébergé
  seul) ; captures 360/1280, clair/sombre.
- `tests/test_local_capacity.py` : table, seuils, ramenée au plus proche, « Auto » restreint, historique borné, contexte
  vLLM et llama.cpp simulés, débit, reconnexion, `/api/health`, rien de changé sans Bird local ;
  `tests/js/reflexion-local.test.mjs` : limites, repli sur « Auto », curseur grisé et raison ;
  `tests/e2e/local_reflexion.spec.js` : faux vLLM à 8 192, page hébergée en Bird local, FR/EN, clair/sombre, 360/1280.
- `tests/test_bird_monitor.py` : le moniteur. Lecture de `nvidia-smi`, des métriques de vLLM et de llama.cpp, de
  `/proc` et de `vm_stat` sur des sorties à leur format réel ; débit par différence de compteurs ; historique en
  caractères ; mise en page à 60, 80 et 120 colonnes, compacte, ASCII, sans couleur, en anglais ; valeurs absentes
  jamais inventées. Le moniteur lancé dans un pseudo-terminal contre de faux serveurs et un faux `nvidia-smi` : il
  dessine sur place, réagit à `o`, `q`, `d`, `r`, Ctrl+C et SIGTERM, rend le terminal tel qu'il était ; sans
  terminal, il ne démarre pas. La commande `bird` : `monitor`, `quit`, `status --json`, `keepalive`, la fermeture
  des raccourcis sur une touche, et la fin de l'installation (moniteur dans un terminal seulement).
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
   127.0.0.1:8765; opens it; prints a pairing code; if vLLM is down, prints the exact command and stops)
3. In the chat: Settings → Model → « Bird local (your machine) », type the code, « Connect to Bird local ».

After the one-line install: `bird stop` (the server, its engines and orphan engines; ports checked; « card freed
(X GB) »; idempotent), `bird start` (remembered settings, no reinstall, offline when the model is cached), `bird status`,
`bird logs`, `bird open`. On Windows: `~\.bird\bird.cmd stop | start | …` and the « Arrêter Bird » / « Démarrer Bird »
shortcuts on the Desktop and in the Start menu; the final panel never shows `sh …` there. Linux desktops get the same
two entries in the applications menu. `bird` goes on the PATH only through an existing `~/.local/bin`.

`bird monitor` is a terminal dashboard that stays open (end of the install, « Démarrer Bird », `bird start` in an
interactive terminal; never in a script: redirected output, CI, `BIRD_NO_PROMPT`). It shows the state, the model and
engine, the links (OSC 8), the graphics card read with `nvidia-smi` (utilisation, memory, temperature, power; the
processor and memory without an NVIDIA card), running requests and tokens per second from the model server's metrics
(vLLM `/metrics`, llama.cpp `/metrics` or `/slots`), a 60 s history, and the energy the card drew since the monitor
opened. A value the system does not give is never shown. Keys: `O` open, `J` logs, `R` restart the model, `Q` quit
and stop Bird, `D` or Ctrl+C detach (Bird keeps running); the terminal is always restored. `bird quit` is `bird stop`;
`bird status --json` prints one line for scripts (exit code 0 when ready, 3 otherwise).

The window and the speed (Windows + WSL). The shortcut's window used to close by itself after 6 seconds. Established,
from Microsoft's documentation: WSL shuts an idle distribution down (`[general] instanceIdleTimeout`, 15 s by default,
`-1` disables it), then its virtual machine (`[wsl2] vmIdleTimeout`, 60 s by default), a few seconds after the last WSL
window closes; Bird and the model ran in the background of a window that had just closed. Reported by users, not
guaranteed: a background process does not always keep the distribution alive, so the model can be unloaded and the
next answer waits for it to load again; this is the most likely cause. Assumed, not measured: Windows lowering the
priority of a windowless program, a laptop on battery throttling its card. Now the window stays open on the monitor,
`bird.cmd` keeps one windowless WSL session open while Bird runs, and the installer offers (default: no, never
silently, previous file kept) to set `instanceIdleTimeout=-1` and `vmIdleTimeout=-1` in `%UserProfile%\.wslconfig`.

Security: loopback bind and exact `Host` check (DNS rebinding); one exact allowed origin (default
`https://www.askbird.io`, `--allow-origin` to change), CORS for it alone, no credentials; Chrome's Private Network
Access preflight answered for it alone; every API call carries the pairing code (`X-Bird-Pair`, constant-time compare,
lock after 8 wrong codes a minute, the right code included); the code is kept in `sessionStorage`, or `localStorage` with « Remember », and
« Forget the code » removes it; the hosted CSP gains exactly `http://127.0.0.1:8765 http://localhost:8765` in
`connect-src` and `img-src`, nothing wider (`BIRD_LOCAL_BIRD_PORT=off` removes it); rate limit; the hosted server never
sees a local conversation, not even from a new tab without the code (it asks the machine, which asks for the code).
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
or a Linux/WSL machine (Vulkan when a real graphics chip is seen). Q8_0 (4.5 GB, 97.6 % of the full model), Q5_K_M
with 8 GB of memory or less (`BIRD_GGUF`), vision included; 8,192 tokens of context, 16,384 from 16 GB. The official
llama.cpp release `b12400` is pinned with each archive's SHA-256 in the script, kept in `~/.bird/llama.cpp` (no sudo,
no PATH change; macOS quarantine lifted from that folder only; Homebrew as a fallback only if present).
`llama-server` listens on 127.0.0.1:8080 only (the next free port if another app has it; `LLAMA_PORT` to choose), with a random key (`~/.bird/llama.key`, 0600) passed to Bird local
through its environment; working settings are kept in `~/.bird/llama.conf`; `stop.sh` stops it too; a llama-server of yours is never stopped. On a processor it
works but slowly (measured on 4 Xeon cores, Q8_0: 5 to 7 tokens a second, 30 s to 1 min 30 for a turn with a tool),
and the installer says so first. Final panel: « Model: Bird-S-4B (Q8_0) · Apple M2 · Metal ».

My computer · beta: Settings → « My computer » (only when the chat is linked to Bird local, or on the page it serves)
lists the folders Bird may read, **read only**, with nothing leaving the computer; « Add a folder » takes a full path
(a Windows path under WSL), your Documents folder is suggested but never granted without a click, `--folder PATH` does
the same from the command line, and a chip « 2 folders » sits above the message box. Kept in `~/.bird/folders.json`
(0600). Refused with a clear message: disk roots, your home itself and the folders holding it, system and program
folders, secrets (`~/.ssh`, `~/.gnupg`, `~/.aws`, `~/.config/gh`, keyrings, `AppData`, `~/.bird`), hidden folders of
the home; links are resolved first. `GET/POST/DELETE /api/local/folders` sits behind the same guard (JSON only); the
hosted deployment has no such route.
