#!/bin/sh
# Bird en local, en une commande :
#   curl -fsSL https://www.askbird.io/install.sh | sh
#
# Ce que fait ce script, sans rien cacher :
#   1. vérifie git et curl, et python3 (3.10+) : s'il manque, un Python privé dans ~/.bird (uv) ;
#   2. récupère Bird dans ~/.bird/app (ou le met à jour) et l'installe dans son environnement Python (~/.bird/venv) ;
#   3. installe vLLM dans un second environnement (~/.bird/vllm-venv), vous connecte à Hugging Face (hf auth login)
#      si besoin, et sert le modèle sur http://127.0.0.1:8000 (sauf si un serveur tourne déjà ou si BIRD_VLLM_URL
#      désigne le vôtre), puis lui pose une première question ; sans carte NVIDIA (Mac, ou PC sans NVIDIA), llama.cpp
#      (release officielle épinglée, somme SHA-256 vérifiée, dans ~/.bird/llama.cpp) et la version GGUF du modèle
#      (~/.bird/models) sur http://127.0.0.1:8080 : Metal sur un Mac à puce Apple, sinon le processeur (ou Vulkan) ;
#   4. démarre Bird sur http://127.0.0.1:8765, uniquement sur votre machine, et ouvre le navigateur.
# Rien n'est envoyé ailleurs : le modèle, vos messages et les outils tournent chez vous.
#
# Réglages (variables d'environnement, toutes facultatives) :
#   BIRD_MODEL      modèle Hugging Face à servir            (défaut : adubrou/Bird-S-4B)
#   BIRD_SERVED_MODEL  bird-35b : Bird 35B (35 milliards de paramètres, conçu en France, vision comprise) avec
#                   llama.cpp, pour les machines qui ont la mémoire : 48 Go ou plus (Q4_K_M, 36 Go à télécharger),
#                   72 Go ou plus (Q8_0, 60 Go)                (défaut : Bird-S-4B)
#   BIRD_GGUF       fichier GGUF : Q8_0 | Q5_K_M | Q4_K_M (Bird-S-4B), Q4_K_M | Q8_0 (Bird 35B) (défaut : selon la mémoire)
#   HF_TOKEN        jeton Hugging Face si le modèle est privé
#   BIRD_VLLM_URL   un serveur compatible OpenAI déjà lancé (ex. http://127.0.0.1:8000/v1) : vLLM n'est pas installé
#   BIRD_PORT       port de Bird                             (défaut : 8765)
#   BIRD_HOME       dossier d'installation                   (défaut : ~/.bird)
#   BIRD_REPO       dépôt Git de Bird                        (défaut : https://github.com/dubrouarthur/BirdS.git)
#   BIRD_REF        branche ou version                       (défaut : ccr-f7b26c02-9v78gg)
# Ensuite : ~/.bird/bird start | stop | status | logs | open   (« bird stop » si ~/.local/bin est dans le PATH)
# Windows : irm https://www.askbird.io/install.ps1 | iex   (PowerShell)
set -eu

BIRD_HOME="${BIRD_HOME:-$HOME/.bird}"
BIRD_MODEL_ASKED="${BIRD_MODEL:-}"  # a model chosen by the user is never replaced
BIRD_MODEL="${BIRD_MODEL:-adubrou/Bird-S-4B}"
BIRD_MODEL_FP8="adubrou/Bird-S-4B-FP8"
BIRD_PORT="${BIRD_PORT:-8765}"
BIRD_REPO="${BIRD_REPO:-https://github.com/dubrouarthur/BirdS.git}"
BIRD_REF="${BIRD_REF:-ccr-f7b26c02-9v78gg}"
# la bêta fermée de Bird local : le site glisse ici un ticket d'installation (30 minutes, une seule fois), échangé à la
# fin contre l'accès de cette machine à la recherche web de Bird (~/.config/bird/relay.json, 0600)
BIRD_SITE="${BIRD_SITE:-https://www.askbird.io}"
BIRD_BETA_TICKET="${BIRD_BETA_TICKET:-}"
VLLM_PORT="${VLLM_PORT:-8000}"
APP="$BIRD_HOME/app"
VENV="$BIRD_HOME/venv"
LOGS="$BIRD_HOME/logs"
VLLM_CONF="$BIRD_HOME/vllm.conf"  # les réglages vLLM qui ont démarré : carte|modèle|options

# couleurs dans un terminal seulement (jamais de codes dans un journal), et jamais avec NO_COLOR
if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then C_B='\033[1;34m'; C_G='\033[1;32m'; C_R='\033[1;31m'; C_0='\033[0m'
else C_B=''; C_G=''; C_R=''; C_0=''; fi
say() { printf "${C_B}›${C_0} %s\n" "$*"; }
ok() { printf "${C_G}✓${C_0} %s\n" "$*"; }
die() { printf "${C_R}✗${C_0} %s\n" "$*" >&2; exit 1; }

# ---- 0. l'oiseau : le logo de Bird en blocs (UTF-8), ou en ASCII simple ; couleur seulement dans un terminal
banner() {
  if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then b='\033[1;34m'; d='\033[2m'; r='\033[0m'; else b=''; d=''; r=''; fi
  printf '\n%b' "$b"
  case "${LC_ALL:-${LC_CTYPE:-${LANG:-}}}" in
    *UTF-8* | *utf8* | *UTF8* | *utf-8*) cat <<'BIRD'
       ▀█▄▄                    ▄
        ▀████▄▄              ▄██
         ▀██████▄           ████
          ████████▄        █████
           █████████▄     ██████
           ▀█████████▄    █████
            ██████████▄  ██████
             ██████████▄▄███████▄▄▄▄
              ███████████████████▀
               ▀███████████████▀
              ▄▄█████████████▀
          ▄▄████████████▀▀▀
     ▄▄▄█████████▀▀▀▀
   ▀▀▀▀▀▀▀▀▀
BIRD
      ;;
    *) cat <<'BIRD'
        __                       __
        \ `-.__            __.-' /
         `-.   `-.__  __.-'   .-'
            `-.     (o >    .-'
               `-.__/  \__.-'
                    \__/
BIRD
      ;;
  esac
  printf '%b\n   Bird  %b·  conçu en France%b\n' "$r" "$d" "$r"
  printf '%b   Des petits modèles pour de vrais usages.%b\n\n' "$d" "$r"
}
banner

# step N/4 TITRE : un repère par étape, comme un assistant d'installation
UTF8=""
case "${LC_ALL:-${LC_CTYPE:-${LANG:-}}}" in *UTF-8* | *utf8* | *UTF8* | *utf-8*) UTF8=1 ;; esac
step() {
  if [ -n "$UTF8" ]; then line="────"; else line="----"; fi
  if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then printf '\n\033[2m%s\033[0m \033[1;34m%s\033[0m  \033[1m%s\033[0m\n' "$line" "$1" "$2"
  else printf '\n%s %s  %s\n' "$line" "$1" "$2"; fi
}

# ---- 1. prérequis
step 1/4 "Votre machine"
command -v curl >/dev/null 2>&1 || die "curl est requis."
# macOS : /usr/bin/git existe même sans les outils de développement (il ouvre alors une fenêtre et échoue)
if ! git --version >/dev/null 2>&1; then
  if [ "$(uname -s)" = Darwin ]; then
    xcode-select --install >/dev/null 2>&1 || true
    die "git est requis : acceptez l'installation des « outils de ligne de commande » qui vient de s'ouvrir, puis relancez la même commande."
  fi
  die "git est requis (https://git-scm.com)."
fi
PY=""
for p in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
    PY="$p"; break
  fi
done
mkdir -p "$BIRD_HOME" "$LOGS"
chmod 700 "$LOGS" # this user only (the pairing secret is never written to a log: ~/.config/bird/local.json, 0600)
UV_VERSION=0.13.8  # épinglé : l'installeur officiel d'astral.sh pour cette version précise
UV="$BIRD_HOME/uv/uv"
# get_uv : uv dans ~/.bird/uv (sans sudo, sans toucher au PATH ni aux fichiers du shell)
get_uv() {
  [ -x "$UV" ] && return 0
  curl -fsSL "https://astral.sh/uv/$UV_VERSION/install.sh" 2>>"$LOGS/python-install.log" \
    | env UV_INSTALL_DIR="$BIRD_HOME/uv" INSTALLER_NO_MODIFY_PATH=1 UV_NO_MODIFY_PATH=1 sh -s -- -q \
    >>"$LOGS/python-install.log" 2>&1 && [ -x "$UV" ]
}
# private_venv DOSSIER : un environnement avec un Python 3.12 privé de Bird (dans ~/.bird/python) et pip
private_venv() {
  get_uv && UV_PYTHON_INSTALL_DIR="$BIRD_HOME/python" "$UV" venv -q --seed --managed-python --python 3.12 "$1" \
    >>"$LOGS/python-install.log" 2>&1
}
if [ -n "$PY" ]; then
  ok "Prérequis : $($PY --version), git, curl"
else
  # pas de Python 3.10+ (macOS n'a souvent que 3.9, certains Linux aucun) : Bird installe le sien, pour lui seul
  say "Python 3.10+ introuvable : installation d'un Python privé pour Bird (dans $BIRD_HOME, rien d'autre ne change)…"
fi

# ---- 2. Bird
step 2/4 "Bird"
if [ -n "${BIRD_QUICK:-}" ] && [ -x "$VENV/bin/python" ] && [ -d "$APP/.git" ]; then
  # « bird start » : Bird est déjà installé, on le relance tel quel (ni téléchargement ni mise à jour)
  ok "Bird déjà installé dans $APP (démarrage rapide)"
elif [ -d "$APP/.git" ]; then
  say "Mise à jour de Bird…"
  git -C "$APP" fetch -q --depth 1 origin "$BIRD_REF" && git -C "$APP" checkout -q -B bird FETCH_HEAD
else
  say "Téléchargement de Bird…"
  git clone -q --depth 1 --branch "$BIRD_REF" "$BIRD_REPO" "$APP" \
    || die "Impossible de récupérer Bird depuis $BIRD_REPO (dépôt privé : vérifiez vos accès Git, ou définissez BIRD_REPO)."
fi
if [ ! -x "$VENV/bin/python" ]; then
  rm -rf "$VENV"  # un essai interrompu ne laisse jamais un environnement à moitié fait
  # le Python du système d'abord ; s'il manque, ou si son module venv manque (Debian/Ubuntu sans python3-venv), le Python privé
  if [ -z "$PY" ] || ! "$PY" -m venv "$VENV" >>"$LOGS/python-install.log" 2>&1; then
    rm -rf "$VENV"
    private_venv "$VENV" || die "Impossible d'installer Python pour Bird (connexion à astral.sh / github.com ?). Journal : $LOGS/python-install.log"
  fi
fi
[ -n "$PY" ] || { PY="$VENV/bin/python"; ok "Python privé de Bird : $($PY --version)"; }
[ -n "${BIRD_QUICK:-}" ] || "$VENV/bin/python" -m pip install -q --upgrade pip
if [ -z "${BIRD_QUICK:-}" ] || ! [ -x "$VENV/bin/python" ]; then
  "$VENV/bin/python" -m pip install -q -r "$APP/requirements.txt" "uvicorn[standard]"
  ok "Bird installé dans $APP"
fi

# up URL : le serveur du modèle répond ; avec sa clé (MODEL_HDR : un fichier d'en-tête, jamais la clé en argument)
MODEL_HDR=""; MODEL_KEY_FILE=""; MODEL_LABEL=""
up() { curl -fsS -m 3 ${MODEL_HDR:+-H "@$MODEL_HDR"} "$1/models" >/dev/null 2>&1; }

# WSL : le disque Linux est un fichier sur le disque C: de Windows ; s'il est plein, c'est là qu'il faut faire de la place
in_wsl() { grep -qi microsoft /proc/version 2>/dev/null; }
space_hint() {
  if in_wsl; then echo "Libérez de la place sur le disque C: de Windows (Paramètres → Système → Stockage), puis relancez la même commande."
  else echo "Libérez de la place sur ce disque, puis relancez la même commande."; fi
}
# need_space DOSSIER GO QUOI : arrête tout de suite, avec la place qui manque, plutôt qu'après 10 minutes de téléchargement
need_space() {
  free_kb="$(df -Pk "$1" 2>/dev/null | awk 'NR==2 {print $4}')"
  [ -n "$free_kb" ] || return 0
  free_gb=$((free_kb / 1048576))
  [ "$free_gb" -ge "$2" ] || die "Il faut environ $2 Go libres pour $3 ; il en reste $free_gb. $(space_hint)"
}
# gpu_detect : nom et mémoire (Mo) de la première carte NVIDIA, vides sans carte (sous WSL, nvidia-smi est dans /usr/lib/wsl/lib)
gpu_detect() {
  GPU_NAME=""; GPU_MB=0; NVSMI=""
  for c in nvidia-smi /usr/lib/wsl/lib/nvidia-smi; do
    if command -v "$c" >/dev/null 2>&1; then NVSMI="$c"; break; fi
  done
  [ -n "$NVSMI" ] || return 0
  line="$("$NVSMI" --query-gpu=name,memory.total --format=csv,noheader,nounits 2>/dev/null | head -n 1)"
  GPU_NAME="$(printf '%s' "$line" | cut -d, -f1 | sed 's/^ *//; s/ *$//')"
  GPU_MB="$(printf '%s' "$line" | cut -d, -f2 | tr -dc 0-9)"
  [ -n "$GPU_MB" ] || GPU_MB=0
}

# bird_vllms : les vLLM que Bird a lancés, et eux seuls : le pid mémorisé (vllm.pid) et les serveurs dont la commande
# contient le vLLM de Bird (« $BIRD_HOME/vllm-venv/bin/vllm serve », texte exact). Jamais un « pgrep -f » sur tous les
# processus du compte : un script, un éditeur ou un terminal où figure « vllm serve » serait arrêté avec eux.
bird_vllms() {
  tr -dc '0-9' <"$BIRD_HOME/vllm.pid" 2>/dev/null || true
  echo
  ps -u "$(id -u)" -o pid= -o args= 2>/dev/null \
    | awk -v s="$BIRD_HOME/vllm-venv/bin/vllm serve" -v me="$$" 'index($0, s) && $1 != me && $0 !~ /awk -v s=/ {print $1}'
}

# stop_previous_vllm : le vLLM d'un essai précédent de ce script (fichier vllm.pid, ou le vLLM de Bird) et ses moteurs ;
# un vLLM lancé hors de Bird n'est jamais touché (l'installation le dit s'il occupe le port)
stop_previous_vllm() {
  servers="$(bird_vllms | tr '\n' ' ')"
  # les moteurs (« VLLM::EngineCore ») de ces serveurs, relevés AVANT le premier signal : un moteur dont le serveur
  # meurt n'est plus son fils
  engines="$(ps -u "$(id -u)" -o pid= -o ppid= -o args= 2>/dev/null | while read -r pid ppid args; do
    case "$args" in VLLM::*) ;; *) continue ;; esac
    case " $servers " in *" $ppid "*) echo "$pid" ;; esac
  done)"
  pids="$servers $engines"
  found=""
  for p in $pids; do
    if kill -0 "$p" 2>/dev/null; then kill "$p" 2>/dev/null; found=1; fi
  done
  rm -f "$BIRD_HOME/vllm.pid"
  [ -n "$found" ] || return 0
  say "Arrêt des autres vLLM de cette machine (un seul modèle à la fois sur la carte)…"
  n=0
  for p in $pids; do
    while kill -0 "$p" 2>/dev/null && [ $n -lt 30 ]; do sleep 1; n=$((n + 1)); done
    kill -9 "$p" 2>/dev/null || true
  done
  return 0
}

# orphan_engine PPID : vrai quand le serveur de ce moteur n'existe plus (le moteur est rattaché à init, à
# « systemd --user » ou à l'init de WSL) ; un moteur dont le parent vit, quel qu'il soit, n'est jamais touché
orphan_engine() {
  [ "$1" = 1 ] && return 0
  case "$(ps -o args= -p "$1" 2>/dev/null || true)" in
    "" | *vllm* | *VLLM*) return 1 ;;
    /init | "/init "* | /sbin/init* | init | "init "* | systemd* | /lib/systemd/systemd* | /usr/lib/systemd/systemd*) return 0 ;;
  esac
  return 1
}

# kill_orphan_engines : un moteur vLLM (« VLLM::… ») dont le serveur n'existe plus garde la mémoire de la carte ;
# ceux d'un serveur vivant ne sont jamais touchés
kill_orphan_engines() {
  ps -u "$(id -u)" -o pid= -o ppid= -o args= 2>/dev/null | while read -r pid ppid args; do
    case "$args" in VLLM::*) ;; *) continue ;; esac
    orphan_engine "$ppid" && kill "$pid" 2>/dev/null && say "Moteur vLLM orphelin arrêté (pid $pid)."
  done
  return 0
}

# ---- la barre de suivi du démarrage : les étapes réelles de vLLM, lues dans son journal
# stage LOG -> "pourcentage|libellé" : les étapes réelles de vLLM, lues dans son journal. La longue ligne de configuration
# qu'il écrit au départ (« cudagraph_mode », « compilation_config »…) est ignorée : elle n'annonce aucune étape. Les
# barres de vLLM (« Loading safetensors … 50% », « Capturing CUDA graphs … 40% ») font avancer la nôtre dans l'étape.
stage() {
  log="$(tr '\r' '\n' <"$1" 2>/dev/null | grep -v -e 'with config:' -e 'non-default args' -e 'compilation_config' || true)"
  has() { printf '%s\n' "$log" | grep -qiE "$1"; }
  pct() { printf '%s\n' "$log" | grep -iE "$1" | tail -n 1 | grep -oE '[0-9]+%' | tail -n 1 | tr -dc 0-9; }
  if has "Application startup complete|Starting vLLM API server|Uvicorn running|Available routes"; then
    echo "97|Ouverture du serveur"
  elif has "Graph capturing finished"; then
    echo "96|Mise en route des calculs (1re fois)"
  elif has "Capturing CUDA graph|Capturing cudagraph"; then
    p="$(pct 'Capturing (CUDA )?graph|Capturing cudagraph')"; echo "$((80 + ${p:-0} * 16 / 100))|Mise en route des calculs (1re fois)"
  elif has "Available KV cache memory|GPU KV cache size|# GPU blocks|Memory profiling takes"; then
    echo "78|Réservation de la mémoire"
  elif has "torch\.compile takes|Compiling a graph|Dynamo bytecode transform"; then
    echo "70|Compilation (1re fois seulement)"
  elif has "Loading weights took|Model loading took"; then
    echo "66|Modèle chargé sur la carte"
  elif has "Loading safetensors checkpoint shards"; then
    p="$(pct 'Loading safetensors')"; echo "$((35 + ${p:-0} * 30 / 100))|Chargement sur la carte graphique"
  elif has "Loading model from scratch|Starting to load model|Initializing model"; then
    echo "30|Chargement sur la carte graphique"
  elif has "Resolved architecture|Fetching [0-9]+ files|Multi-modal warmup"; then
    echo "15|Lecture du modèle"
  else
    echo "5|Démarrage de vLLM"
  fi
}
# la largeur du terminal : une ligne plus large que la fenêtre se replie et la barre s'empile au lieu de se redessiner
term_cols() {
  c="$(stty size 2>/dev/null </dev/tty | awk '{print $2}' || true)"
  [ -n "$c" ] && [ "$c" -gt 0 ] 2>/dev/null || c="${COLUMNS:-80}"
  echo "$c"
}
bar() {  # bar POURCENT LIBELLÉ SECONDES — tient toujours sur une ligne
  cols="$(term_cols)"
  if [ "$cols" -ge 80 ]; then w=24; elif [ "$cols" -ge 66 ]; then w=12; else w=0; fi
  f=$(($1 * w / 100)); e=$((w - f))
  if [ -n "$UTF8" ]; then fc="█"; ec="░"; else fc="#"; ec="-"; fi
  full=$(printf '%*s' "$f" '' | sed "s/ /$fc/g"); empty=$(printf '%*s' "$e" '' | sed "s/ /$ec/g")
  t="$(printf '%d:%02d' $(($3 / 60)) $(($3 % 60)))"
  [ "$w" -gt 0 ] || t=""  # fenêtre étroite : pourcentage et étape seulement
  # une ligne par progrès, jamais de réécriture en place : certaines consoles (Windows, WSL) n'honorent pas le
  # retour chariot et empilaient la même ligne
  if [ -t 1 ] && [ -z "${NO_COLOR:-}" ] && [ "$w" -gt 0 ]; then
    printf '  \033[1;34m%s\033[0;2m%s\033[0m %3d %%  %s  \033[2m%s\033[0m\n' "$full" "$empty" "$1" "$2" "$t"
  elif [ "$w" -gt 0 ]; then printf '  [%s%s] %3d %%  %s  (%s)\n' "$full" "$empty" "$1" "$2" "$t"
  else printf '  %3d %%  %s\n' "$1" "$2"; fi
}
wait_model() {
  i=0; best=0; last=""; told=""
  until up "$BASE_URL"; do
    if ! kill -0 "$(cat "$BIRD_HOME/vllm.pid" 2>/dev/null || echo 0)" 2>/dev/null; then
      return 1
    fi
    st="$(stage "$LOGS/vllm.log")"; pc="${st%%|*}"; lb="${st#*|}"
    if [ "$pc" -gt "$best" ]; then best=$pc; fi
    # la première fois sur une carte, vLLM prépare ses calculs (plusieurs minutes) : le dire une fois, en clair
    if [ "$best" -ge 70 ] && [ "$best" -lt 97 ] && [ -z "${told:-}" ]; then
      told=1
      say "Première fois sur cette carte : vLLM prépare et enregistre ses calculs pour elle (quelques minutes). Les prochains démarrages seront bien plus rapides."
    fi
    # une ligne à chaque progrès (étape ou pourcentage), pas une par seconde
    if [ "$best|$lb" != "$last" ]; then bar "$best" "$lb" "$i"; last="$best|$lb"; fi
    [ $i -le 1800 ] || die "vLLM ne répond pas après 30 min. Journal : $LOGS/vllm.log"
    sleep 2; i=$((i + 2))
  done
  bar 100 "Prêt" "$i"
}
# gpu_util : la part de la carte que vLLM peut réserver, d'après sa mémoire libre (moins 400 Mo de marge), entre 0,50 et 0,92
gpu_util() {
  line="$("$NVSMI" --query-gpu=memory.free,memory.total --format=csv,noheader,nounits 2>/dev/null | head -n 1 || true)"
  [ -n "$line" ] || { printf "0.90"; return 0; }  # pilote ancien : la réserve par défaut de vLLM
  printf '%s' "$line" | awk -F', *' '{ if ($2 > 0) { u = ($1 - 400) / $2; if (u > 0.92) u = 0.92; if (u < 0.5) u = 0.5; printf "%.2f", u } else printf "0.90" }'
}
# gpu_free_mb : la mémoire libre de la carte, en Mo (0 si le pilote ne la donne pas)
gpu_free_mb() {
  v="$("$NVSMI" --query-gpu=memory.free --format=csv,noheader,nounits 2>/dev/null | head -n 1 | tr -dc 0-9 || true)"
  echo "${v:-0}"
}
# start_vllm ARGS : le serveur du modèle, en arrière-plan, journal neuf
start_vllm() {
  # shellcheck disable=SC2086  # ARGS: words chosen by this script, never user input
  # --max-num-seqs 8 : une seule personne s'en sert ; moins de mémoire réservée et un démarrage plus court
  nohup "$VLLM_VENV/bin/vllm" serve "$BIRD_MODEL" --host 127.0.0.1 --port "$VLLM_PORT" --max-num-seqs 8 $1 \
    >"$LOGS/vllm.log" 2>&1 &
  echo $! >"$BIRD_HOME/vllm.pid"
}
# la raison d'un arrêt de vLLM, en une phrase : la cause racine, jamais « Engine core initialization failed »
vllm_reason() {
  L="$LOGS/vllm.log"
  if grep -qiE "CUDA out of memory|torch\.OutOfMemoryError|OutOfMemoryError: CUDA" "$L"; then
    echo "mémoire de la carte insuffisante (fermez les jeux et applications 3D, puis relancez)"
  elif grep -qiE "No available memory for the cache blocks|larger than the (maximum number of tokens|available KV cache)|KV cache is needed" "$L"; then
    echo "contexte trop grand pour la mémoire de la carte"
  elif grep -qiE "401 Client Error|403 Client Error|GatedRepoError|Access to model|RepositoryNotFoundError|not authorized" "$L"; then
    echo "accès au modèle refusé par Hugging Face (connectez-vous avec un compte autorisé : hf auth login)"
  elif grep -qiE "No space left" "$L"; then
    echo "disque plein. $(space_hint)"
  elif grep -qiE "No CUDA GPUs|CUDA driver|libcuda|nvidia driver|NVIDIA driver" "$L"; then
    echo "pilote NVIDIA introuvable (mettez à jour le pilote ; sous Windows, celui de Windows suffit pour WSL)"
  elif grep -qiE "Failed core proc\(s\): \{\}|died unexpectedly|exitcode=-9|Killed|SIGKILL" "$L" \
    && ! grep -iE "Error|Exception" "$L" | grep -viE "Engine core initialization failed|Failed core proc|See root cause|warning" | grep -q .; then
    # le moteur arrêté net, sans erreur écrite : le système l'a tué, presque toujours faute de mémoire vive
    ram="$(awk '/MemTotal/ {print int($2 / 1048576 + 0.5)}' /proc/meminfo 2>/dev/null || true)"
    if in_wsl; then
      echo "le système a arrêté vLLM, faute de mémoire vive (WSL dispose de ${ram:-?} Go). Relancez la commande depuis PowerShell : elle propose de donner plus de mémoire à WSL"
    else
      echo "le système a arrêté vLLM, faute de mémoire vive (${ram:-?} Go). Fermez des applications, puis relancez"
    fi
  else
    # la dernière vraie erreur écrite par vLLM, pas sa phrase de conclusion
    grep -iE "Error|Exception" "$L" | grep -viE "Engine core initialization failed|Failed core proc|See root cause|warning" \
      | tail -n 1 | sed 's/^([^)]*) //; s/^[A-Z]* [0-9-]* [0-9:]* \[[^]]*\] //' | cut -c1-200
  fi
}

install_failed() {
  rm -rf "$VLLM_VENV" "${TMPDIR:-}"  # rendre la place prise par l'essai
  if grep -q "No space left" "$LOGS/vllm-install.log" 2>/dev/null; then
    die "Disque plein pendant l'installation de vLLM (environ 25 Go nécessaires). $(space_hint)"
  fi
  die "L'installation de vLLM a échoué. Détail : $LOGS/vllm-install.log"
}

# ---- 3 bis. sans carte NVIDIA : llama.cpp et la version GGUF de Bird (Mac à puce Apple avec Metal, Mac Intel, Linux
# et WSL sur le processeur, ou Vulkan sous Linux). Tout reste dans ~/.bird : ni sudo, ni PATH, ni fichier du shell.
LLAMA_TAG=b12400  # épinglé : une release officielle précise de github.com/ggml-org/llama.cpp (14 novembre 2026)
LLAMA_DIR="$BIRD_HOME/llama.cpp"
LLAMA_PORT_ASKED="${LLAMA_PORT:+1}"  # un port choisi par la personne est gardé ; sinon, le premier libre dès 8080
LLAMA_PORT="${LLAMA_PORT:-8080}"
LLAMA_CONF="$BIRD_HOME/llama.conf"  # les réglages qui ont démarré : machine|fichier|accélération|contexte|port
LLAMA_KEY_FILE="$BIRD_HOME/llama.key"  # la clé de l'API locale (0600), jamais sur une ligne de commande
LLAMA_ALIAS="Bird-S-4B"
GGUF_REPO="${BIRD_GGUF_REPO:-adubrou/Bird-S-4B-GGUF}"
GGUF_DIR="$BIRD_HOME/models/Bird-S-4B-GGUF"
MMPROJ_FILE="mmproj-bird-s-4b-f16.gguf"  # la vision (images en entrée)
# Bird 35B (BIRD_SERVED_MODEL=bird-35b) : le même chemin llama.cpp, son dépôt GGUF et sa vision ; chaque fichier est en
# plusieurs morceaux, llama.cpp lit le premier et trouve les autres. Bird local sert alors Bird 35B (même variable).
case "${BIRD_SERVED_MODEL:-}" in
  bird-35b)
    LLAMA_ALIAS="Bird-35B"
    GGUF_REPO="${BIRD_GGUF_REPO:-adubrou/bird-35b-v3-gguf}"
    GGUF_DIR="$BIRD_HOME/models/bird-35b-v3-gguf"
    MMPROJ_FILE="mmproj-bird-35b-v3-f16.gguf"
    export BIRD_SERVED_MODEL ;;
  "" | bird-s-4b) BIRD_SERVED_MODEL="" ;;
  *) die "BIRD_SERVED_MODEL=$BIRD_SERVED_MODEL : modèle inconnu. Choisissez bird-35b (Bird 35B) ou bird-s-4b (Bird-S-4B)." ;;
esac
is_35b() { [ "${BIRD_SERVED_MODEL:-}" = bird-35b ]; }

# llama_sha ARCHIVE : la somme SHA-256 de chaque archive de la release épinglée, relevée en la téléchargeant ; une
# archive sans somme ici n'est jamais lancée
llama_sha() {
  case "$1" in
    llama-b12400-bin-macos-arm64.tar.gz) echo e159aeb1384686b037dd2992eef6c11989e362ccfa0b7dfbe7cbc21b8fcbb4e8 ;;
    llama-b12400-bin-macos-x64.tar.gz) echo ea04d501b8a2806dde2a25302c7cea7970eb82b8cead4ce6780ea3c250feeb4c ;;
    llama-b12400-bin-ubuntu-x64.tar.gz) echo 2fc619d367f6a6bed8a0d2436c25d33eab1b60167ccef4906147d7d3a6ad3020 ;;
    llama-b12400-bin-ubuntu-arm64.tar.gz) echo 0e48d337c4f36c37b8e3de356599c4016d3e2f1322b5b3d144e5be5246babaa5 ;;
    llama-b12400-bin-ubuntu-vulkan-x64.tar.gz) echo 0ec5e9e324d6667ad57a8880274f824d54b072cff06f857c20857c1be87fec46 ;;
    llama-b12400-bin-ubuntu-vulkan-arm64.tar.gz) echo dc7d5715b71d1e291267eebec37276af3dc7fc2998a6115a436833de5c12a212 ;;
    *) echo "" ;;
  esac
}
sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | awk '{print $1}'
  elif command -v shasum >/dev/null 2>&1; then shasum -a 256 "$1" | awk '{print $1}'  # macOS
  else openssl dgst -sha256 "$1" | awk '{print $NF}'; fi
}
# mem_gb : la mémoire vive en Go (arrondie), 0 si inconnue ; sur Mac, la mémoire unifiée que la puce partage
mem_gb() {
  if [ "$(uname -s)" = Darwin ]; then
    b="$(sysctl -n hw.memsize 2>/dev/null | tr -dc 0-9 || true)"
    echo $(((${b:-0} + 536870912) / 1073741824))
  else
    awk '/MemTotal/ {print int($2 / 1048576 + 0.5); f = 1} END {if (!f) print 0}' /proc/meminfo 2>/dev/null || echo 0
  fi
}
# vulkan_gpu : le nom d'une vraie carte graphique vue par Vulkan (Linux, hors WSL), vide sinon
vulkan_gpu() {
  in_wsl && return 0  # WSL : la couche Vulkan de Windows (Dozen) n'est pas fiable, le processeur l'est
  command -v vulkaninfo >/dev/null 2>&1 || return 0
  # « vulkaninfo --summary » : deviceType vient avant deviceName ; un rendu logiciel (llvmpipe, type CPU) ne compte pas
  vulkaninfo --summary 2>/dev/null | awk '
    /^GPU[0-9]+:/ { gpu = 0 }
    /deviceType/ { gpu = ($0 ~ /(DISCRETE|INTEGRATED)_GPU/) }
    /deviceName/ && gpu { sub(/^[^=]*= */, ""); print; exit }' || true
}
# llama_detect : la machine, ce que llama.cpp y utilisera et l'archive officielle qui va avec
#   LLAMA_ACCEL metal | vulkan | cpu, LLAMA_ASSET l'archive, LLAMA_DEVICE le nom de la puce, RAM_GB
llama_detect() {
  os="$(uname -s)"; arch="$(uname -m)"; LLAMA_ACCEL=cpu; LLAMA_DEVICE=""; LLAMA_VK=""
  RAM_GB="$(mem_gb)"
  case "$os" in
    Darwin)
      # un terminal sous Rosetta dit x86_64 sur une puce Apple : la machine, elle, est arm64
      [ "$(sysctl -n sysctl.proc_translated 2>/dev/null || true)" = 1 ] && arch=arm64
      LLAMA_DEVICE="$(sysctl -n machdep.cpu.brand_string 2>/dev/null || true)"
      case "$arch" in
        arm64) plat=macos-arm64; LLAMA_ACCEL=metal; [ -n "$LLAMA_DEVICE" ] || LLAMA_DEVICE="Puce Apple" ;;
        *) plat=macos-x64 ;;  # Mac Intel : le processeur
      esac ;;
    Linux)
      LLAMA_DEVICE="$(sed -n 's/^model name[[:space:]]*:[[:space:]]*//p' /proc/cpuinfo 2>/dev/null | head -n 1)"
      case "$arch" in
        x86_64 | amd64) a=x64 ;;
        aarch64 | arm64) a=arm64 ;;
        *) die "Processeur $arch non pris en charge par llama.cpp en version officielle. Lancez un serveur compatible OpenAI, puis relancez avec BIRD_VLLM_URL." ;;
      esac
      plat="ubuntu-$a"
      LLAMA_VK="$(vulkan_gpu)"
      if [ -n "$LLAMA_VK" ] && [ -z "${BIRD_LLAMA_CPU:-}" ]; then LLAMA_ACCEL=vulkan; plat="ubuntu-vulkan-$a"; fi ;;
    *) die "Système $os non pris en charge : lancez un serveur compatible OpenAI, puis relancez avec BIRD_VLLM_URL." ;;
  esac
  LLAMA_DEVICE="$(printf '%s' "$LLAMA_DEVICE" | sed 's/([RT]M*)//g; s/(tm)//g; s/ CPU @.*//; s/ @ [0-9.]*GHz//; s/ [0-9]*-Core Processor//; s/  */ /g; s/^ //; s/ $//')"
  [ -n "$LLAMA_DEVICE" ] || LLAMA_DEVICE="processeur"
  LLAMA_ASSET="llama-$LLAMA_TAG-bin-$plat.tar.gz"
  LLAMA_ASSET_CPU="llama-$LLAMA_TAG-bin-$(printf '%s' "$plat" | sed 's/vulkan-//').tar.gz"
}
# llama_quant : le fichier GGUF selon la mémoire (BIRD_GGUF pour choisir) : Q8_0 (4,5 Go, 97,6 % du modèle complet),
# Q5_K_M (3,1 Go, 93,5 %) avec 8 Go ou moins : Q8_0, la vision (0,7 Go) et 8 192 jetons de cache (~1,2 Go) dépassent
# ce qu'un Mac de 8 Go laisse à Metal, et un PC de 8 Go n'aurait plus de place pour le reste
llama_quant() {
  if is_35b; then  # Bird 35B : Q8_0 (60 Go) quand la mémoire le porte largement, sinon Q4_K_M (36 Go)
    case "${BIRD_GGUF:-}" in Q8_0 | Q4_K_M) echo "$BIRD_GGUF"; return 0 ;; esac
    if [ "${RAM_GB:-0}" -ge 96 ]; then echo Q8_0; else echo Q4_K_M; fi
    return 0
  fi
  case "${BIRD_GGUF:-}" in Q8_0 | Q5_K_M | Q4_K_M) echo "$BIRD_GGUF"; return 0 ;; esac
  if [ "${RAM_GB:-0}" -gt 0 ] && [ "$RAM_GB" -le 8 ]; then echo Q5_K_M; else echo Q8_0; fi
}
# llama_ctx : le contexte (jetons) selon la mémoire : 16 384 à partir de 16 Go, sinon 8 192
llama_ctx() {
  if is_35b && [ "${RAM_GB:-0}" -ge 64 ]; then echo 32768; return 0; fi  # Bird 35B : de longs documents d'un coup
  if [ "${RAM_GB:-0}" -ge 16 ]; then echo 16384; else echo 8192; fi
}
# llama_need QUANT -> "mémoire|disque" (Go) : ce que Bird 35B demande à la machine, le modèle, sa vision, le cache des
# conversations et le système compris (à télécharger : 36 Go en Q4_K_M, 60 Go en Q8_0, plus 0,9 Go de vision)
llama_need() {
  case "$1" in Q8_0) echo "72|64" ;; *) echo "48|40" ;; esac
}
# llama_fits QUANT : Bird 35B ne démarre que sur une machine qui a la mémoire ; sinon un message clair, avant tout
# téléchargement. Mémoire inconnue (0) : on essaie, l'échelle de démarrage dira ce qu'il en est
llama_fits() {
  is_35b || return 0
  need="$(llama_need "$1")"; need="${need%%|*}"
  if [ "${RAM_GB:-0}" -eq 0 ] || [ "$RAM_GB" -ge "$need" ]; then return 0; fi
  if [ "$1" = Q8_0 ] && [ "$RAM_GB" -ge 48 ]; then
    die "Bird 35B en Q8_0 demande $need Go de mémoire ; cette machine en a $RAM_GB. Relancez avec BIRD_GGUF=Q4_K_M (48 Go suffisent)."
  fi
  die "Bird 35B demande $need Go de mémoire ou plus ; cette machine en a $RAM_GB. Bird-S-4B, lui, y tourne : relancez sans BIRD_SERVED_MODEL."
}
# gguf_first QUANT : le premier morceau d'une série complète, sinon un véritable fichier unique.
# Un téléchargement interrompu peut laisser n'importe quel sous-ensemble des morceaux dans le cache.
gguf_first() {
  [ -d "$GGUF_DIR" ] || return 0
  "${PY:-python3}" -I - "$GGUF_DIR" "$1" "${2:-}" <<'PY_GGUF'
import os
import re
import stat
import sys
from pathlib import Path

root, quant = Path(sys.argv[1]), sys.argv[2]
files = set()
for directory, dirs, names in os.walk(root):
    dirs[:] = [d for d in dirs if d != ".cache"]
    for name in names:
        if quant not in name or not name.endswith(".gguf") or name.startswith("mmproj"):
            continue
        path = Path(directory) / name
        try:
            info = path.lstat()
        except OSError:
            continue
        if stat.S_ISREG(info.st_mode) and info.st_size:
            files.add(path.relative_to(root))

single = missing = None
for path in sorted(files):
    if "-of-" not in path.name:
        single = single or path
        continue
    match = re.fullmatch(r"(.+)-00001-of-([0-9]{5})\.gguf", path.name)
    if not match or not int(match[2]):
        continue
    prefix, total = match.groups()
    for i in range(1, int(total) + 1):
        if path.with_name(f"{prefix}-{i:05d}-of-{total}.gguf") not in files:
            missing = f"{i}/{int(total)}"
            break
    else:
        print(path)
        break
else:
    if single:
        print(single)
    elif missing and sys.argv[3] == "check":
        print(f"Morceau {missing} manquant ou vide.", file=sys.stderr)
PY_GGUF
}
gguf_check() {
  GGUF_FILE="$(gguf_first "$1" check)"
  [ -n "$GGUF_FILE" ] || die "Bird 35B ($1) incomplet : un fichier du modèle manque ou est vide. Relancez l'installation pour reprendre le téléchargement."
  [ -f "$GGUF_DIR/$MMPROJ_FILE" ] && [ -s "$GGUF_DIR/$MMPROJ_FILE" ] \
    || die "Le fichier de vision de Bird 35B manque ou est vide. Relancez l'installation pour reprendre le téléchargement."
}
# llama_on ACCÉLÉRATION : ce qui fait les calculs, en clair
llama_on() {
  case "$1" in
    metal) echo "$LLAMA_DEVICE · Metal" ;;
    vulkan) echo "$LLAMA_VK · Vulkan" ;;
    *) echo "$LLAMA_DEVICE · processeur (CPU)" ;;
  esac
}
# get_llama ARCHIVE : le llama-server officiel de la release épinglée, vérifié (SHA-256) avant d'être ouvert, dans
# ~/.bird/llama.cpp ; LLAMA_BIN en sortie. 1 si le téléchargement échoue ; une somme fausse arrête tout.
get_llama() {
  dir="$LLAMA_DIR/${1%.tar.gz}"; LLAMA_BIN="$dir/llama-$LLAMA_TAG/llama-server"
  [ -x "$LLAMA_BIN" ] && return 0
  want="$(llama_sha "$1")"
  [ -n "$want" ] || return 1
  mkdir -p "$LLAMA_DIR"
  for old in "$LLAMA_DIR"/llama-b*-bin-*; do  # une release précédente de Bird : la place rendue
    case "$old" in *"/llama-$LLAMA_TAG-bin-"*) ;; *) [ -d "$old" ] && rm -rf "$old" ;; esac
  done
  tmp="$LLAMA_DIR/$1.part"
  rel="${1#llama-$LLAMA_TAG-bin-}"; say "Téléchargement de llama.cpp ($LLAMA_TAG, ${rel%.tar.gz})…"
  if ! curl -fsSL --retry 3 -o "$tmp" "https://github.com/ggml-org/llama.cpp/releases/download/$LLAMA_TAG/$1" \
    2>>"$LOGS/llama-install.log"; then
    rm -f "$tmp"; return 1
  fi
  got="$(sha256_of "$tmp")"
  if [ "$got" != "$want" ]; then
    rm -f "$tmp"
    die "llama.cpp : l'archive téléchargée n'a pas la somme SHA-256 attendue ; elle est supprimée sans avoir été ouverte. Relancez la commande ; si cela se répète, signalez-le."
  fi
  rm -rf "$dir"; mkdir -p "$dir"
  tar -xzf "$tmp" -C "$dir" 2>>"$LOGS/llama-install.log" || { rm -rf "$dir" "$tmp"; return 1; }
  rm -f "$tmp"
  # macOS : la quarantaine, s'il y en a une, retirée des fichiers de Bird seulement (ce dossier), rien d'autre
  if [ "$(uname -s)" = Darwin ] && command -v xattr >/dev/null 2>&1; then
    xattr -dr com.apple.quarantine "$dir" 2>/dev/null || true
  fi
  # un programme qui ne s'ouvre pas ici n'est pas gardé : le prochain lancement le retéléchargerait sinon jamais
  if [ -x "$LLAMA_BIN" ] && "$LLAMA_BIN" --version >>"$LOGS/llama-install.log" 2>&1; then return 0; fi
  rm -rf "$dir"; return 1
}
# llama_from_brew : le repli, seulement si Homebrew est déjà là (jamais installé par Bird)
llama_from_brew() {
  command -v brew >/dev/null 2>&1 || return 1
  say "Repli : llama.cpp par Homebrew (brew install llama.cpp)…"
  # sans mise à jour de Homebrew ni des autres paquets de la personne : llama.cpp seulement
  brew list llama.cpp >/dev/null 2>&1 || HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_INSTALL_UPGRADE=1 \
    HOMEBREW_NO_INSTALLED_DEPENDENTS_CHECK=1 brew install llama.cpp >>"$LOGS/llama-install.log" 2>&1 || return 1
  LLAMA_BIN="$(brew --prefix 2>/dev/null)/bin/llama-server"
  [ -x "$LLAMA_BIN" ]
}
# llama_hf_login : la même connexion à Hugging Face que pour vLLM (HF_TOKEN, sinon « hf auth login »)
llama_hf_login() {
  [ -n "${HF_TOKEN:-}" ] && return 0
  "$HF" auth whoami >/dev/null 2>&1 && return 0
  if [ -r /dev/tty ]; then
    say "Connexion à Hugging Face (le modèle $GGUF_REPO demande un compte autorisé) :"
    "$HF" auth login </dev/tty || die "Connexion à Hugging Face refusée."
  else
    die "Connectez-vous d'abord : $HF auth login (ou définissez HF_TOKEN)."
  fi
}
# get_gguf FICHIER : le modèle et sa vision dans ~/.bird/models, avec la barre de progression de Hugging Face ; un
# téléchargement interrompu reprend où il s'était arrêté
get_gguf() {
  HF="$VENV/bin/hf"
  if [ ! -x "$HF" ]; then
    "$VENV/bin/python" -m pip install -q huggingface_hub >>"$LOGS/llama-install.log" 2>&1 \
      || die "Installation de l'outil Hugging Face impossible. Journal : $LOGS/llama-install.log"
  fi
  if [ -s "$GGUF_DIR/$1" ] && [ -s "$GGUF_DIR/$MMPROJ_FILE" ]; then
    # déjà là : une vérification rapide auprès de Hugging Face, et sans réseau on garde les fichiers
    "$HF" download "$GGUF_REPO" "$1" "$MMPROJ_FILE" --local-dir "$GGUF_DIR" >/dev/null 2>>"$LOGS/llama-install.log" \
      || say "Vérification auprès de Hugging Face impossible (réseau ou connexion) : le modèle déjà téléchargé est utilisé."
    return 0
  fi
  llama_hf_login
  case "$1" in *Q8_0*) gb=6 ;; *Q5_K_M*) gb=5 ;; *) gb=4 ;; esac  # le modèle, sa vision et une marge
  # une reprise ne demande que ce qui manque : les morceaux déjà reçus (.incomplete) et les fichiers finis comptent
  have=0
  for f in "$GGUF_DIR/$1" "$GGUF_DIR/$MMPROJ_FILE" "$GGUF_DIR"/.cache/huggingface/download/*.incomplete; do
    [ -f "$f" ] && have=$((have + $(wc -c <"$f" | tr -dc 0-9)))
  done
  gb=$((gb - have / 1073741824)); [ "$gb" -ge 1 ] || gb=1
  need_space "$BIRD_HOME" "$gb" "le modèle"
  say "Téléchargement du modèle $GGUF_REPO : $1 et la vision (une seule fois ; reprend où il s'était arrêté)…"
  if ! "$HF" download "$GGUF_REPO" "$1" "$MMPROJ_FILE" --local-dir "$GGUF_DIR" >/dev/null; then
    need_space "$BIRD_HOME" 1 "finir le téléchargement du modèle (il reprendra où il s'est arrêté)"  # disque plein ?
    die "Téléchargement du modèle impossible : vérifiez votre connexion et votre accès à $GGUF_REPO (hf auth login)."
  fi
}
# get_gguf_parts QUANT : Bird 35B, tous les morceaux du fichier choisi et sa vision, dans ~/.bird/models ; GGUF_FILE
# en sortie (le premier morceau, que llama.cpp ouvre). Un téléchargement interrompu reprend où il s'était arrêté.
get_gguf_parts() {
  HF="$VENV/bin/hf"
  first="$(gguf_first "$1")"
  if [ -n "$first" ] && [ -f "$GGUF_DIR/$MMPROJ_FILE" ] && [ -s "$GGUF_DIR/$MMPROJ_FILE" ]; then
    # Un cache complet reste utilisable hors ligne. Revérifier les fichiers après une mise à jour, même interrompue.
    if [ ! -x "$HF" ]; then GGUF_FILE="$first"; return 0; fi
    { "$HF" download "$GGUF_REPO" --include "*$1*" --local-dir "$GGUF_DIR" >/dev/null \
      && "$HF" download "$GGUF_REPO" "$MMPROJ_FILE" --local-dir "$GGUF_DIR" >/dev/null; } 2>>"$LOGS/llama-install.log" \
      || say "Hugging Face indisponible. Vérification des fichiers déjà téléchargés."
    gguf_check "$1"
    return 0
  fi
  if [ ! -x "$HF" ]; then
    "$VENV/bin/python" -m pip install -q huggingface_hub >>"$LOGS/llama-install.log" 2>&1 \
      || die "Installation de l'outil Hugging Face impossible. Journal : $LOGS/llama-install.log"
  fi
  llama_hf_login
  need="$(llama_need "$1")"; gb="${need#*|}"  # les morceaux, la vision et une marge
  have=0
  for f in "$GGUF_DIR"/*"$1"*.gguf "$GGUF_DIR"/*/*"$1"*.gguf "$GGUF_DIR/$MMPROJ_FILE" \
    "$GGUF_DIR"/.cache/huggingface/download/*.incomplete "$GGUF_DIR"/.cache/huggingface/download/*/*.incomplete; do
    [ -f "$f" ] && have=$((have + $(wc -c <"$f" | tr -dc 0-9)))
  done
  gb=$((gb - have / 1073741824)); [ "$gb" -ge 1 ] || gb=1
  need_space "$BIRD_HOME" "$gb" "Bird 35B"
  case "$1" in Q8_0) size=60 ;; *) size=36 ;; esac
  say "Téléchargement de Bird 35B ($1, $size Go en plusieurs morceaux) et de sa vision (une seule fois ; reprend où il s'était arrêté)…"
  if ! "$HF" download "$GGUF_REPO" --include "*$1*" --local-dir "$GGUF_DIR" >/dev/null \
    || ! "$HF" download "$GGUF_REPO" "$MMPROJ_FILE" --local-dir "$GGUF_DIR" >/dev/null; then
    need_space "$BIRD_HOME" 1 "finir le téléchargement du modèle (il reprendra où il s'est arrêté)"  # disque plein ?
    die "Téléchargement du modèle impossible : vérifiez votre connexion et votre accès à $GGUF_REPO (hf auth login)."
  fi
  gguf_check "$1"
}
# llama_key : une clé aléatoire pour l'API du modèle (fichier 0600, réutilisée) et l'en-tête que curl lit dans un fichier
llama_key() {
  if [ ! -s "$LLAMA_KEY_FILE" ]; then
    (umask 077 && od -An -N24 -tx1 /dev/urandom | tr -d ' \n' >"$LLAMA_KEY_FILE")
  fi
  chmod 600 "$LLAMA_KEY_FILE"
  MODEL_HDR="$BIRD_HOME/llama.header"
  (umask 077 && printf 'Authorization: Bearer %s\n' "$(cat "$LLAMA_KEY_FILE")" >"$MODEL_HDR")
  MODEL_KEY_FILE="$LLAMA_KEY_FILE"
}
# llama_ours PID : ce processus est le llama-server de Bird (lancé avec la clé de Bird), jamais celui d'un autre
llama_ours() {
  case "${1:-}" in "" | *[!0-9]*) return 1 ;; esac
  ps -p "$1" -o command= 2>/dev/null | grep -qF -- "--api-key-file $LLAMA_KEY_FILE"
}
# stop_previous_llama : le llama-server d'un essai précédent de Bird (fichier llama.pid, ou lancé avec sa clé) ; un
# llama-server à vous, un autre programme qui aurait repris le même numéro de processus : jamais arrêtés
stop_previous_llama() {
  old="$(cat "$BIRD_HOME/llama.pid" 2>/dev/null || true)"
  pids=""
  for p in $old $(pgrep -u "$(id -u)" -f "llama-server" 2>/dev/null || true); do
    llama_ours "$p" && pids="$pids $p"
  done
  rm -f "$BIRD_HOME/llama.pid"
  [ -n "$pids" ] || return 0
  say "Arrêt du llama.cpp précédent…"
  for p in $pids; do kill "$p" 2>/dev/null || true; done
  n=0
  for p in $pids; do
    while llama_ours "$p" && [ $n -lt 15 ]; do sleep 1; n=$((n + 1)); done
    if llama_ours "$p"; then kill -9 "$p" 2>/dev/null || true; fi
  done
  return 0
}
# port_free PORT : rien n'écoute sur 127.0.0.1:PORT (curl : 7, connexion refusée)
port_free() {
  rc=0; curl -s -m 2 -o /dev/null "http://127.0.0.1:$1/" 2>/dev/null || rc=$?
  [ "$rc" -eq 7 ]
}
# pick_llama_port : le port de llama.cpp ; pris par une autre application (un autre llama-server, un serveur web…),
# Bird prend le suivant libre, sauf si la personne a choisi LLAMA_PORT ; BASE_URL en sortie
pick_llama_port() {
  if ! port_free "$LLAMA_PORT"; then
    [ -z "$LLAMA_PORT_ASKED" ] || die "Le port $LLAMA_PORT est déjà pris par une autre application. Arrêtez-la, ou relancez avec un autre LLAMA_PORT."
    first="$LLAMA_PORT"; p=$((LLAMA_PORT + 1))
    while ! port_free "$p"; do
      [ "$p" -lt $((first + 20)) ] || die "Les ports $first à $p sont pris. Relancez avec LLAMA_PORT=<un port libre>."
      p=$((p + 1))
    done
    say "Le port $first est pris par une autre application : Bird prend le port $p."
    LLAMA_PORT="$p"
  fi
  BASE_URL="http://127.0.0.1:$LLAMA_PORT/v1"
}
# llama_retry RAISON ACCÉLÉRATION : l'échelle continue après cet arrêt (0) ou s'arrête (1). Le port et un fichier
# abîmé ne s'arrangent pas par un autre essai ; une puce graphique qui refuse, pour quelque raison que ce soit, laisse
# le processeur ; la mémoire, un contexte plus court
llama_retry() {
  case "$1" in
    le\ port* | fichier\ du\ modèle*) return 1 ;;
    mémoire* | pilote\ Vulkan* | *"faute de mémoire"*) return 0 ;;
  esac
  [ "$2" != cpu ]
}
# start_llama BINAIRE ACCÉLÉRATION CONTEXTE : le serveur du modèle, en arrière-plan, journal neuf ; sur la boucle
# locale seulement, avec la clé, sans page web à lui ni accès au réseau (--offline)
start_llama() {
  ngl=0; [ "$2" = cpu ] || ngl=99  # Metal / Vulkan : toutes les couches sur la puce graphique
  nohup "$1" --host 127.0.0.1 --port "$LLAMA_PORT" -m "$GGUF_DIR/$GGUF_FILE" --mmproj "$GGUF_DIR/$MMPROJ_FILE" \
    --jinja -ngl "$ngl" -c "$3" --alias "$LLAMA_ALIAS" --api-key-file "$LLAMA_KEY_FILE" --no-ui --offline \
    >"$LOGS/llama.log" 2>&1 &
  LLAMA_PID=$!
  echo "$LLAMA_PID" >"$BIRD_HOME/llama.pid"
}
# llama_stage LOG -> "pourcentage|libellé" : les étapes réelles de llama-server, lues dans son journal
llama_stage() {
  log="$(cat "$1" 2>/dev/null || true)"
  has() { printf '%s\n' "$log" | grep -qiE "$1"; }
  if has "listening on|server is listening|model loaded"; then echo "97|Ouverture du serveur"
  elif has "initializing, n_slots|warming up"; then echo "88|Préparation des conversations"
  elif has "loaded multimodal model"; then echo "80|Vision chargée"
  elif has "threadpool init|load_tensors: +offloaded|clip_model_loader"; then echo "60|Modèle chargé, lecture de la vision"
  elif has "loading model"; then echo "15|Chargement du modèle en mémoire"
  else echo "5|Démarrage de llama.cpp"; fi
}
# wait_llama : une ligne à chaque étape, jusqu'à ce que /v1/models réponde ; 1 si le serveur s'arrête
wait_llama() {
  i=0; best=0; last=""
  until up "$BASE_URL"; do
    kill -0 "$LLAMA_PID" 2>/dev/null || return 1
    st="$(llama_stage "$LOGS/llama.log")"; pc="${st%%|*}"; lb="${st#*|}"
    if [ "$pc" -gt "$best" ]; then best=$pc; fi
    if [ "$best|$lb" != "$last" ]; then bar "$best" "$lb" "$i"; last="$best|$lb"; fi
    [ $i -le 1200 ] || die "llama.cpp ne répond pas après 20 min. Journal : $LOGS/llama.log"
    sleep 2; i=$((i + 2))
  done
  bar 100 "Prêt" "$i"
}
# llama_reason : la raison d'un arrêt de llama-server, en une phrase
llama_reason() {
  L="$LOGS/llama.log"; st="${LLAMA_EXIT:-0}"
  if grep -qiE "address already in use|couldn't bind|failed to bind" "$L"; then
    echo "le port $LLAMA_PORT est pris par une autre application (LLAMA_PORT=8081 pour en changer)"
  elif grep -qiE "out of memory|failed to allocate|unable to allocate|cannot allocate|OutOfDeviceMemory|insufficient memory" "$L"; then
    echo "mémoire insuffisante"
  elif grep -qiE "vk::|ggml_vulkan.*(error|fail)|vulkan.*(error|fail)" "$L"; then
    echo "pilote Vulkan indisponible"
  elif grep -qiE "Library not loaded|image not found|cannot execute|Exec format error|Bad CPU type|error while loading shared" "$L"; then
    echo "le programme llama.cpp ne s'ouvre pas sur cette machine ($(grep -iE "Library not loaded|cannot execute|Exec format|Bad CPU|shared" "$L" | head -n 1 | cut -c1-120))"
  elif grep -qiE "failed to load model|error loading model|invalid magic|failed to read|failed to open" "$L"; then
    echo "fichier du modèle illisible (téléchargement abîmé ?) : supprimez $GGUF_DIR puis relancez"
  elif [ "$st" -eq 137 ] || [ "$st" -eq 9 ]; then
    echo "le système a arrêté llama.cpp, faute de mémoire vive ($RAM_GB Go). Fermez des applications, puis relancez"
  else
    grep -iE "error|failed" "$L" | tail -n 1 | cut -c1-200
  fi
}
# run_llamacpp : Bird servi par llama.cpp sur cette machine ; BASE_URL et MODEL_LABEL en sortie
run_llamacpp() {
  llama_detect
  quant="$(llama_quant)"; ctx="$(llama_ctx)"; GGUF_FILE="Bird-S-4B-$quant.gguf"; name="Bird"
  if is_35b; then
    llama_fits "$quant"  # avant tout téléchargement : la machine a-t-elle la mémoire ?
    GGUF_FILE="$(gguf_first "$quant")"; name="Bird 35B"
  fi
  BASE_URL="http://127.0.0.1:$LLAMA_PORT/v1"
  say "Machine : $(llama_on "$LLAMA_ACCEL"), ${RAM_GB:-?} Go de mémoire — $name $quant, contexte de $ctx jetons."
  if [ "$LLAMA_ACCEL" = cpu ]; then
    say "Sans puce graphique utilisable, Bird tourne sur le processeur : il marche, mais lentement (de 2 à 10 mots par seconde selon la machine). Un Mac à puce Apple ou une carte NVIDIA le rend bien plus rapide."
  fi
  llama_key
  # le llama.cpp de Bird (le sien : lancé avec sa clé) tourne déjà avec les mêmes réglages : repris tel quel, sur son port
  s_dev=""; s_file=""; s_accel=""; s_ctx=""; s_port=""
  [ ! -f "$LLAMA_CONF" ] || IFS='|' read -r s_dev s_file s_accel s_ctx s_port <"$LLAMA_CONF" || true
  [ -z "$s_port" ] || [ -n "$LLAMA_PORT_ASKED" ] || LLAMA_PORT="$s_port"
  BASE_URL="http://127.0.0.1:$LLAMA_PORT/v1"
  if [ "$s_dev" = "$LLAMA_DEVICE" ] && [ "$s_file" = "$GGUF_FILE" ] \
    && llama_ours "$(cat "$BIRD_HOME/llama.pid" 2>/dev/null || true)" && up "$BASE_URL"; then
    ok "llama.cpp tourne déjà sur $BASE_URL"
    MODEL_LABEL="$LLAMA_ALIAS ($quant) · $(llama_on "$s_accel")"
    return 0
  fi
  if ! get_llama "$LLAMA_ASSET" && ! llama_from_brew; then
    # sans llama.cpp (pas de réseau vers github.com, pas de Homebrew) : un serveur local déjà lancé convient
    for alt in http://127.0.0.1:1234/v1 http://127.0.0.1:11434/v1; do
      if up "$alt"; then BASE_URL="$alt"; MODEL_HDR=""; MODEL_KEY_FILE=""; ok "Serveur du modèle trouvé : $alt (LM Studio / Ollama)"; return 0; fi
    done
    die "Impossible de récupérer llama.cpp (github.com injoignable ?). Journal : $LOGS/llama-install.log. Ou lancez un serveur compatible OpenAI (LM Studio, Ollama…) puis relancez avec BIRD_VLLM_URL=http://127.0.0.1:1234/v1."
  fi
  ok "llama.cpp $LLAMA_TAG prêt ($LLAMA_BIN)"
  if is_35b; then get_gguf_parts "$quant"; else get_gguf "$GGUF_FILE"; fi
  ok "Modèle $GGUF_FILE dans $GGUF_DIR"
  stop_previous_llama
  [ -n "$LLAMA_PORT_ASKED" ] || LLAMA_PORT=8080  # sans choix de la personne : le premier port libre dès 8080
  pick_llama_port
  # l'échelle : les réglages qui ont marché la dernière fois d'abord, puis ceux de la machine, un contexte plus court,
  # et le processeur si la puce graphique refuse
  set -- "$LLAMA_ACCEL|$ctx|réglages pour votre machine"
  [ "$ctx" -le 8192 ] || set -- "$@" "$LLAMA_ACCEL|8192|contexte de 8 192 jetons"
  [ "$LLAMA_ACCEL" = cpu ] || set -- "$@" "cpu|8192|sur le processeur"
  saved=""
  if [ "$s_dev" = "$LLAMA_DEVICE" ] && [ "$s_file" = "$GGUF_FILE" ] && [ -n "$s_accel" ] && [ -n "$s_ctx" ]; then
    saved="$s_accel|$s_ctx"
    set -- "$saved|réglages de votre dernier démarrage" "$@"
  fi
  say "Démarrage de $name ($quant) avec llama.cpp…"
  n=0; started=""; main_bin="$LLAMA_BIN"
  for attempt in "$@"; do
    accel="${attempt%%|*}"; rest="${attempt#*|}"; c="${rest%%|*}"; label="${rest#*|}"
    [ "$n" -eq 0 ] || [ "$accel|$c" != "$saved" ] || continue  # the saved settings, already tried first
    n=$((n + 1))
    [ $n -eq 1 ] || say "Nouvel essai : $label…"
    bin="$main_bin"
    if [ "$accel" = cpu ] && [ "$LLAMA_ACCEL" = vulkan ]; then
      get_llama "$LLAMA_ASSET_CPU" || die "Impossible de récupérer llama.cpp pour le processeur. Journal : $LOGS/llama-install.log"
      bin="$LLAMA_BIN"
    fi
    start_llama "$bin" "$accel" "$c"
    if wait_llama; then started=1; break; fi
    LLAMA_EXIT=0; wait "$LLAMA_PID" 2>/dev/null || LLAMA_EXIT=$?  # 137 : arrêté net par le système
    why="$(llama_reason)"
    cp "$LOGS/llama.log" "$LOGS/llama.try$n.log" 2>/dev/null || true
    llama_retry "$why" "$accel" || die "llama.cpp s'est arrêté : $why. Journal : $LOGS/llama.log"
    say "« $label » n'a pas démarré ($why)."
  done
  lighter=Q5_K_M; ! is_35b || lighter=Q4_K_M
  [ -n "$started" ] || { rm -f "$LLAMA_CONF"; die "$name ne tient pas dans la mémoire de cette machine (${RAM_GB:-?} Go), même avec un contexte réduit. Fermez des applications, ou choisissez le fichier plus léger : BIRD_GGUF=$lighter. Journaux : $LOGS"; }
  printf '%s|%s|%s|%s|%s\n' "$LLAMA_DEVICE" "$GGUF_FILE" "$accel" "$c" "$LLAMA_PORT" >"$LLAMA_CONF"
  if [ -n "$saved" ] && [ "$accel|$c" = "$saved" ]; then ok "Réglages de votre dernier démarrage repris, sans nouvel essai."
  elif [ "$n" -gt 1 ]; then ok "Bird démarre en « $label » (retenu pour les prochains démarrages)."; fi
  ok "Modèle prêt sur $BASE_URL ($(llama_on "$accel"), contexte de $c jetons)"
  MODEL_LABEL="$LLAMA_ALIAS ($quant) · $(llama_on "$accel")"
}

# ---- 3. le modèle (vLLM)
step 3/4 "Le modèle"
GPU_NAME=""; GPU_MB=0; NVSMI=""; VLLM_ARGS=""; FP8_WANTED=""
if [ -n "${BIRD_VLLM_URL:-}" ]; then
  BASE_URL="${BIRD_VLLM_URL%/}"
  up "$BASE_URL" || die "Aucun serveur compatible OpenAI ne répond sur $BASE_URL."
  ok "Serveur du modèle existant : $BASE_URL"
elif is_35b; then
  # Bird 35B sur cette machine : llama.cpp (Metal sur un Mac à puce Apple, Vulkan ou le processeur), sa version GGUF
  # et sa vision, si la mémoire le porte
  say "Bird 35B : 35 milliards de paramètres, conçu en France, servi par llama.cpp sur cette machine."
  run_llamacpp
else
  BASE_URL="http://127.0.0.1:$VLLM_PORT/v1"
  # un vLLM qui sert un AUTRE modèle sur ce port : l'arrêter, puis démarrer Bird
  served="$(curl -fsS -m 3 "$BASE_URL/models" 2>/dev/null | grep -o '"id": *"[^"]*"' | head -n 1 | sed 's/.*"\([^"]*\)"$/\1/')"
  if [ -n "$served" ] && [ "$served" != "$BIRD_MODEL" ]; then
    say "Un autre modèle ($served) occupe le port $VLLM_PORT."
    stop_previous_vllm
    sleep 1
    # ce n'était pas le vLLM de Bird : Bird n'arrête jamais un serveur lancé par quelqu'un d'autre
    again="$(curl -fsS -m 3 "$BASE_URL/models" 2>/dev/null | grep -o '"id": *"[^"]*"' | head -n 1 | sed 's/.*"\([^"]*\)"$/\1/')"
    if [ -n "$again" ] && [ "$again" != "$BIRD_MODEL" ]; then
      die "Le port $VLLM_PORT sert un autre modèle ($again), lancé hors de Bird : arrêtez-le, ou relancez avec VLLM_PORT=8001."
    fi
  fi
  kill_orphan_engines
  if up "$BASE_URL"; then
    ok "vLLM tourne déjà sur $BASE_URL"
    gpu_detect  # pour mesurer l'empreinte sur la carte
  else
    # vLLM sert le modèle sur la carte graphique NVIDIA (CUDA ; sous WSL, via le pilote NVIDIA de Windows).
    # Sans carte : on ne télécharge pas 10 Go qui ne démarreraient pas ; un serveur local déjà lancé convient.
    gpu_detect
    if [ -z "$GPU_NAME" ]; then
      # Mac (puce Apple : Metal ; Intel : processeur), Linux ou WSL sans NVIDIA : llama.cpp et la version GGUF
      say "Aucune carte graphique NVIDIA détectée : Bird tourne avec llama.cpp (vLLM, lui, demande une carte NVIDIA)."
      run_llamacpp
    fi
  fi
  if [ -n "$GPU_NAME" ] && ! up "$BASE_URL"; then
    say "Carte graphique : $GPU_NAME ($(((GPU_MB + 512) / 1024)) Go) — le modèle tournera dessus."
    # réglages selon la mémoire de la carte : le modèle (~8 Go) et son contexte doivent y tenir
    if [ "$GPU_MB" -lt 6000 ]; then
      die "La carte $GPU_NAME a $(((GPU_MB + 512) / 1024)) Go : il en faut au moins 6 pour le modèle. Utilisez un serveur existant avec BIRD_VLLM_URL."
    elif [ "$GPU_MB" -lt 11000 ]; then
      # la version compacte publiée (FP8 natif, 5,5 Go : téléchargement et chargement deux fois plus légers) si la
      # carte la lit (génération Ampere ou plus récente) ; sinon le modèle complet, quantifié au chargement
      cc="$("$NVSMI" --query-gpu=compute_cap --format=csv,noheader 2>/dev/null | head -n 1 | tr -dc 0-9.)"
      VLLM_ARGS="--quantization fp8 --max-model-len 8192 --max-num-seqs 4"  # poids en 8 bits au chargement : tient sur 8 Go
      # la version compacte publiée (FP8 natif, 5,5 Go) si la carte la lit (Ampere ou plus récente) : vérifiée après
      # la connexion à Hugging Face, avec vos droits (le dépôt peut être privé)
      if [ -z "$BIRD_MODEL_ASKED" ] && [ "${cc%%.*}" -ge 8 ] 2>/dev/null; then FP8_WANTED=1; fi
    elif [ "$GPU_MB" -lt 20000 ]; then
      VLLM_ARGS="--max-model-len 16384"
    else
      VLLM_ARGS=""
    fi
    # vLLM dans son propre environnement : ses dépendances (torch, CUDA) ne touchent jamais celles de Bird
    VLLM_VENV="$BIRD_HOME/vllm-venv"
    if ! "$VLLM_VENV/bin/python" -c 'import vllm' >/dev/null 2>&1; then
      # vLLM (torch + CUDA, ~10 Go) puis le modèle (~8 Go) : vérifier la place AVANT de télécharger
      need_space "$BIRD_HOME" 25 "vLLM et le modèle"
      say "Installation de vLLM (quelques minutes la première fois)…"
      rm -rf "$VLLM_VENV"  # un essai interrompu (disque plein, coupure) ne laisse jamais un environnement à moitié fait
      # uv fournit un Python que vLLM supporte (3.12), quel que soit celui du système (3.14…), et choisit la
      # version CUDA de torch adaptée à la carte ; sans cache : rien n'est téléchargé deux fois sur le disque
      export TMPDIR="$BIRD_HOME/tmp" UV_NO_CACHE=1 PIP_NO_CACHE_DIR=1
      mkdir -p "$TMPDIR"
      if "$VENV/bin/python" -m pip install -q uv >>"$LOGS/vllm-install.log" 2>&1 \
        && "$VENV/bin/uv" venv -q --python 3.12 "$VLLM_VENV" >>"$LOGS/vllm-install.log" 2>&1; then
        "$VENV/bin/uv" pip install -q --python "$VLLM_VENV/bin/python" --torch-backend=auto vllm huggingface_hub \
          >>"$LOGS/vllm-install.log" 2>&1 || install_failed
      else
        "$PY" -m venv "$VLLM_VENV" && "$VLLM_VENV/bin/python" -m pip install -q vllm huggingface_hub \
          >>"$LOGS/vllm-install.log" 2>&1 || install_failed
      fi
      rm -rf "$TMPDIR"
    fi
    # « bird start » : le modèle est déjà dans le cache, rien à télécharger ni à vérifier en ligne
    CACHED=""
    if [ -n "${BIRD_QUICK:-}" ] && "$VLLM_VENV/bin/python" -c "import sys; from huggingface_hub import snapshot_download; snapshot_download(sys.argv[1], local_files_only=True)" "$BIRD_MODEL" >/dev/null 2>&1; then
      CACHED=1; export HF_HUB_OFFLINE=1
      ok "Modèle $BIRD_MODEL déjà sur cette machine"
    fi
    # le modèle est sur Hugging Face : HF_TOKEN s'il est fourni, sinon la connexion « hf auth login »
    if [ -z "$CACHED" ] && [ -z "${HF_TOKEN:-}" ] && ! "$VLLM_VENV/bin/hf" auth whoami >/dev/null 2>&1; then
      if [ -r /dev/tty ]; then
        say "Connexion à Hugging Face (le modèle $BIRD_MODEL demande un compte autorisé) :"
        "$VLLM_VENV/bin/hf" auth login </dev/tty || die "Connexion à Hugging Face refusée."
      else
        die "Connectez-vous d'abord : $VLLM_VENV/bin/hf auth login (ou définissez HF_TOKEN)."
      fi
    fi
    # le téléchargement (~8 Go, une seule fois) avec sa propre barre de progression, avant le démarrage
    if [ -z "$CACHED" ] && [ -n "${FP8_WANTED:-}" ] && "$VLLM_VENV/bin/python" -c "import sys; from huggingface_hub import model_info; model_info(sys.argv[1])" "$BIRD_MODEL_FP8" >/dev/null 2>&1; then
      BIRD_MODEL="$BIRD_MODEL_FP8"
      VLLM_ARGS="--max-model-len 8192 --max-num-seqs 4"
      say "Version compacte de Bird pour votre carte : $BIRD_MODEL (5,5 Go au lieu de 9)."
    fi
    if [ -z "$CACHED" ]; then
      say "Téléchargement du modèle $BIRD_MODEL (une seule fois)…"
      "$VLLM_VENV/bin/hf" download "$BIRD_MODEL" >/dev/null \
        || die "Téléchargement du modèle impossible : vérifiez votre connexion et votre accès au modèle (hf auth login)."
    fi
    # un démarrage précédent encore en cours (commande relancée, fenêtre fermée) : l'arrêter, jamais deux modèles
    # sur la même carte
    stop_previous_vllm
    # la mémoire vive : les poids (~8 Go) passent par elle pour aller sur la carte
    ram_mb="$(awk '/MemAvailable/ {print int($2 / 1024)}' /proc/meminfo 2>/dev/null)"
    if [ -n "$ram_mb" ] && [ "$ram_mb" -lt 3000 ]; then
      if in_wsl; then
        say "Peu de mémoire vive disponible pour WSL ($((ram_mb / 1024)) Go) : le chargement sera lent. Fermez des applications Windows, ou donnez plus de mémoire à WSL (fichier %UserProfile%\\.wslconfig : [wsl2] memory=8GB, puis wsl --shutdown)."
      else
        say "Peu de mémoire vive disponible ($((ram_mb / 1024)) Go) : le chargement sera lent. Fermez des applications pour l'accélérer."
      fi
    fi
    say "Démarrage du modèle $BIRD_MODEL sur la carte graphique…"
    # HF_TOKEN, s'il est défini, est lu par vLLM depuis l'environnement : il n'est jamais écrit sur le disque ni affiché
    # shellcheck disable=SC2086  # VLLM_ARGS: words chosen above, never user input
    if [ "$GPU_MB" -lt 11000 ]; then
      # petite carte : l'échelle des bonnes pratiques, chaque marche plus économe que la précédente ; la réserve suit
      # la mémoire réellement libre (Windows en prend une partie pour l'affichage)
      util="$(gpu_util)"
      base="$VLLM_ARGS --gpu-memory-utilization $util"
      cg='--compilation-config {"max_cudagraph_capture_size":16}'
      step1="$base --max-num-batched-tokens 2048 $cg --limit-mm-per-prompt {\"image\":1,\"video\":0}|réglages ajustés à votre carte"
      step2="$base --max-num-batched-tokens 1024 $cg --language-model-only|texte seul (sans lecture d'images)"
      step3="$(printf '%s' "$base" | sed 's/--max-model-len [0-9]*//; s/--max-num-seqs [0-9]*//') --max-model-len 4096 --max-num-seqs 1 --max-num-batched-tokens 1024 --enforce-eager --language-model-only|mode minimal (texte seul, contexte 4 096)"
      # la marche de départ se choisit sur la place réelle, pas par essais : poids du modèle (vision comprise ~0,8 Go)
      # plus ce qu'il faut pour calculer et garder la conversation
      room="$(gpu_free_mb)"; weights=9000
      [ "$BIRD_MODEL" != "$BIRD_MODEL_FP8" ] || weights=5600
      case "$VLLM_ARGS" in *"--quantization fp8"*) weights=5600 ;; esac
      # 8 Go (un portable : l'affichage en prend une part) : mesuré sur une RTX 5070 Laptop, ni la vision ni quatre
      # conversations n'y tiennent ; on commence en texte seul, une conversation, peu de graphes de calcul
      step2s="$(printf '%s' "$base" | sed 's/--max-num-seqs [0-9]*//') --max-num-seqs 1 --max-num-batched-tokens 1024 --compilation-config {\"max_cudagraph_capture_size\":4} --language-model-only|texte seul, une conversation"
      if [ "$GPU_MB" -lt 9000 ]; then set -- "$step2s" "$step3"
      elif [ "$room" -eq 0 ] || [ "$room" -ge $((weights + 1300)) ]; then set -- "$step1" "$step2" "$step3"  # 0 : inconnu
      elif [ "$room" -ge $((weights + 200)) ]; then set -- "$step2" "$step3"
      else set -- "$step3"; fi
    else
      set -- "$VLLM_ARGS|réglages par défaut"
    fi
    # les réglages qui ont démarré la dernière fois sur cette carte, pour ce modèle : repris tels quels, sans essai
    saved=""
    if [ -f "$VLLM_CONF" ]; then
      IFS='|' read -r s_gpu s_model s_args <"$VLLM_CONF" || true
      if [ "$s_gpu" = "$GPU_NAME" ] && [ "$s_model" = "$BIRD_MODEL" ] && [ -n "$s_args" ]; then
        saved="$s_args"
        set -- "$saved|réglages de votre dernier démarrage" "$@"
      fi
    fi
    n=0; started=""
    for attempt in "$@"; do
      args="${attempt%|*}"; label="${attempt##*|}"
      [ "$n" -eq 0 ] || [ "$args" != "$saved" ] || continue  # the saved settings, already tried first
      n=$((n + 1))
      [ $n -eq 1 ] || say "Nouvel essai : $label…"
      start_vllm "$args"
      if wait_model; then started=1; VLLM_ARGS="$args"; break; fi
      why="$(vllm_reason)"
      cp "$LOGS/vllm.log" "$LOGS/vllm.try$n.log" 2>/dev/null || true
      case "$why" in
        mémoire\ de\ la\ carte* | contexte*) say "La carte manque de place — essai « $label »." ;;
        *) die "vLLM s'est arrêté : $why. Journal : $LOGS/vllm.log" ;;
      esac
    done
    [ -n "$started" ] || { rm -f "$VLLM_CONF"; die "Le modèle ne tient pas sur cette carte, même en mode minimal ($(((GPU_MB + 512) / 1024)) Go, dont une partie prise par l'affichage). La version pour petites cartes (llama.cpp / Ollama / LM Studio) le fera tourner. Journaux : $LOGS"; }
    printf '%s|%s|%s\n' "$GPU_NAME" "$BIRD_MODEL" "$VLLM_ARGS" >"$VLLM_CONF"
    if [ -n "$saved" ] && [ "$VLLM_ARGS" = "$saved" ]; then ok "Réglages de votre dernier démarrage repris, sans nouvel essai."
    elif [ "$n" -gt 1 ] || [ "$GPU_MB" -lt 11000 ]; then ok "Le modèle démarre en $label (retenu pour les prochains démarrages)."; fi
    ok "Modèle prêt sur $BASE_URL"
    # preuve que le modèle est bien sur la carte : sa mémoire est occupée par le serveur
    used="$("$NVSMI" --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null | head -n 1 | tr -dc 0-9)"
    if [ -n "$used" ] && [ "$used" -gt 2000 ]; then
      ok "Accélération graphique active : $GPU_NAME, $((used / 1024)) Go occupés par le modèle"
    else
      say "Le modèle répond, mais la carte graphique ne semble pas utilisée : voir $LOGS/vllm.log"
    fi
  fi
fi
MODEL_ID="$(curl -fsS -m 5 ${MODEL_HDR:+-H "@$MODEL_HDR"} "$BASE_URL/models" | "$VENV/bin/python" -c 'import json,sys; print(json.load(sys.stdin)["data"][0]["id"])')"
# un premier échange avec le modèle (API compatible OpenAI) : il répond avant que Bird ne démarre
# (sans réflexion : la réponse, pas le raisonnement, tient dans les 20 jetons ; sur le processeur, une minute au plus)
REPLY="$(curl -fsS -m 180 -X POST "$BASE_URL/chat/completions" -H "Content-Type: application/json" ${MODEL_HDR:+-H "@$MODEL_HDR"} \
  --data "{\"model\": \"$MODEL_ID\", \"max_tokens\": 20, \"chat_template_kwargs\": {\"enable_thinking\": false}, \"messages\": [{\"role\": \"user\", \"content\": \"Dis bonjour en un mot.\"}]}" \
  | "$VENV/bin/python" -c 'import json,sys; print(json.load(sys.stdin)["choices"][0]["message"]["content"].strip()[:60])' 2>/dev/null)" \
  || die "Le modèle ne répond pas à une première question sur $BASE_URL/chat/completions."
ok "Le modèle $MODEL_ID répond : « $REPLY »"

# ---- 4. Bird, sur votre machine uniquement
step 4/4 "Démarrage"
cd "$APP"
# la bêta fermée : le ticket du lien d'installation contre l'accès de cette machine (jamais écrit dans un journal)
if [ -n "$BIRD_BETA_TICKET" ] && [ -f scripts/bird_local.py ]; then
  "$VENV/bin/python" scripts/bird_local.py --redeem "$BIRD_BETA_TICKET" --site "$BIRD_SITE" || true
fi
if [ -f scripts/bird_local.py ]; then
  set -- "$VENV/bin/python" scripts/bird_local.py --vllm-url "$BASE_URL" --port "$BIRD_PORT" --no-browser
  # l'empreinte de chaque réponse mesurée sur votre carte (nvidia-smi), pas estimée
  [ -n "${GPU_NAME:-}" ] && set -- "$@" --measure-gpu
  # la clé du serveur du modèle (llama.cpp) passe par l'environnement de Bird local, jamais par sa ligne de commande
  if [ -n "${MODEL_KEY_FILE:-}" ]; then BIRD_LOCAL_VLLM_KEY="$(cat "$MODEL_KEY_FILE" || true)"; export BIRD_LOCAL_VLLM_KEY; fi
else
  set -- "$VENV/bin/python" scripts/serve.py --base-url "$BASE_URL" --model "$MODEL_ID" --api-key local \
    --host 127.0.0.1 --port "$BIRD_PORT"
fi
# un Bird local d'un essai précédent garde le port : l'arrêter d'abord
oldbird="$(cat "$BIRD_HOME/bird.pid" 2>/dev/null || true)"
if [ -n "$oldbird" ] && kill -0 "$oldbird" 2>/dev/null; then kill "$oldbird" 2>/dev/null; sleep 2; fi
nohup "$@" >"$LOGS/bird.log" 2>&1 &
echo $! >"$BIRD_HOME/bird.pid"
i=0
until curl -fsS -m 3 "http://127.0.0.1:$BIRD_PORT/api/health" >/dev/null 2>&1; do
  i=$((i + 1))
  [ $i -le 60 ] || die "Bird ne démarre pas. Journal : $LOGS/bird.log"
  kill -0 "$(cat "$BIRD_HOME/bird.pid")" 2>/dev/null || die "Bird s'est arrêté. Journal : $LOGS/bird.log"
  sleep 1
done

# ---- la commande « bird » : start | stop | status | logs | open, sans rien réinstaller
# (réglages dans bird.conf ; le script lui-même est fixe : il se teste et se lit tel quel)
cat >"$BIRD_HOME/bird" <<'BIRD_CLI'
#!/bin/sh
# bird — Bird local en une commande. Généré par install.sh (réglages : bird.conf, à côté).
#   bird start    relance le modèle et Bird avec les réglages mémorisés (sans réinstaller)
#   bird stop     arrête Bird et le modèle, moteurs compris, et libère la carte graphique
#   bird status   ce qui tourne, les adresses, la mémoire de la carte
#   bird logs     les journaux (bird logs vllm | bird logs bird)
#   bird open     ouvre le chat, déjà relié à cette machine
set -u
self="$0"
while [ -L "$self" ]; do  # « bird » dans ~/.local/bin est un lien vers ~/.bird/bird
  l="$(readlink "$self")"
  case "$l" in /*) self="$l" ;; *) self="$(dirname "$self")/$l" ;; esac
done
BIRD_HOME="$(cd "$(dirname "$self")" && pwd)"
LOGS="$BIRD_HOME/logs"
BIRD_PORT=8765; VLLM_PORT=8000; BASE_URL=""; MODEL_ID=""; EXTERNAL=""; WINDOWS=""; SERVED_MODEL=""
# shellcheck disable=SC1091  # written by install.sh, single-quoted values
[ -f "$BIRD_HOME/bird.conf" ] && . "$BIRD_HOME/bird.conf"
BASE_URL="${BASE_URL:-http://127.0.0.1:$VLLM_PORT/v1}"
URL="http://127.0.0.1:$BIRD_PORT/"
WAIT="${BIRD_STOP_WAIT:-20}"  # secondes laissées au modèle pour s'arrêter proprement

case "${LC_ALL:-${LC_CTYPE:-${LANG:-}}}" in *UTF-8* | *utf8* | *UTF8* | *utf-8*) U=1 ;; *) U="" ;; esac
if [ -t 1 ] && [ -z "${NO_COLOR:-}" ] && [ "${TERM:-}" != dumb ]; then
  C_B='\033[1;34m'; C_G='\033[1;32m'; C_R='\033[1;31m'; C_Y='\033[1;33m'; C_D='\033[2m'; C_0='\033[0m'
else C_B=''; C_G=''; C_R=''; C_Y=''; C_D=''; C_0=''; fi
if [ -n "$U" ]; then M_OK="✓"; M_NO="✗"; M_SAY="›"; M_ON="●"; M_OFF="○"; DOT="·"
else M_OK="ok"; M_NO="x"; M_SAY=">"; M_ON="*"; M_OFF="-"; DOT="-"; fi
say() { printf "${C_B}%s${C_0} %s\n" "$M_SAY" "$*"; }
ok() { printf "${C_G}%s${C_0} %s\n" "$M_OK" "$*"; }
warn() { printf "${C_Y}!${C_0} %s\n" "$*"; }
bad() { printf "${C_R}%s${C_0} %s\n" "$M_NO" "$*" >&2; }
# la commande à montrer : « bird » si elle est dans le PATH, sinon le chemin complet
if [ -n "$WINDOWS" ]; then ME='~\.bird\bird.cmd'
elif [ "$(command -v bird 2>/dev/null)" = "$HOME/.local/bin/bird" ]; then ME=bird
else case "$BIRD_HOME" in "$HOME"/*) ME="~${BIRD_HOME#"$HOME"}/bird" ;; *) ME="$BIRD_HOME/bird" ;; esac; fi

# alive PID : le processus existe et n'est pas un zombie (déjà mort, en attente de son parent)
alive() {
  kill -0 "$1" 2>/dev/null || return 1
  case "$(ps -o stat= -p "$1" 2>/dev/null || true)" in Z* | *Z*) return 1 ;; esac
  return 0
}
# mine CHAÎNE : les processus de ce compte dont la commande contient CHAÎNE (texte exact, pas un motif)
mine() {
  ps -u "$(id -u)" -o pid= -o args= 2>/dev/null \
    | awk -v s="$1" -v me="$$" 'index($0, s) && $1 != me && $0 !~ /awk -v s=/ {print $1}'
}
# from_pidfile FICHIER MOT : le pid mémorisé, seulement si c'est toujours le bon programme (un pid se réutilise)
from_pidfile() {
  p="$(tr -dc 0-9 2>/dev/null <"$BIRD_HOME/$1" || true)"
  [ -n "$p" ] && alive "$p" || return 0
  case "$(ps -o args= -p "$p" 2>/dev/null || true)" in *"$2"*) echo "$p" ;; esac
}
# tree PID… : ces processus et tous leurs descendants (les moteurs « VLLM::EngineCore » sont des fils du serveur)
tree() {
  table="$(ps -A -o pid= -o ppid= 2>/dev/null)"; todo="$*"; seen=" "
  while [ -n "$(echo $todo)" ]; do
    # shellcheck disable=SC2086
    set -- $todo; p="$1"; shift; todo="$*"
    case "$seen" in *" $p "*) continue ;; esac
    seen="$seen$p "
    todo="$todo $(printf '%s\n' "$table" | awk -v p="$p" '$2 == p {print $1}')"
  done
  echo $seen
}
# orphans : les moteurs vLLM dont le serveur n'existe plus (rattachés à init ou à « systemd --user » : ils gardent la
# mémoire de la carte) ; ceux dont le parent vit, un autre modèle de cette machine compris, ne sont jamais touchés
orphans() {
  ps -u "$(id -u)" -o pid= -o ppid= -o args= 2>/dev/null | while read -r pid ppid args; do
    case "$args" in VLLM::*) ;; *) continue ;; esac
    case "$(ps -o args= -p "$ppid" 2>/dev/null || true)" in
      "" | *vllm* | *VLLM*) [ "$ppid" = 1 ] && echo "$pid" ;;
      /init | "/init "* | /sbin/init* | init | "init "* | systemd* | /lib/systemd/systemd* | /usr/lib/systemd/systemd*) echo "$pid" ;;
      *) [ "$ppid" = 1 ] && echo "$pid" ;;
    esac
  done
}
# wait_dead SECONDES PID… : attend qu'ils soient tous arrêtés (0) ou le délai écoulé (1)
wait_dead() {
  t=$(($1 * 5)); shift
  while [ "$t" -gt 0 ]; do
    left=""; for p in "$@"; do alive "$p" && left=1; done
    [ -n "$left" ] || return 0
    sleep 0.2 2>/dev/null || sleep 1
    t=$((t - 1))
  done
  return 1
}
NVSMI=""
for c in nvidia-smi /usr/lib/wsl/lib/nvidia-smi; do command -v "$c" >/dev/null 2>&1 && { NVSMI="$c"; break; }; done
gpu_used() { [ -n "$NVSMI" ] && "$NVSMI" --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null | head -n 1 | tr -dc 0-9; }
go() { awk -v m="$1" 'BEGIN { printf "%.1f", m / 1024 }' | tr . ,; }  # Mo -> « 5,6 » (Go, à la française)
port_busy() {  # le port répond encore (curl : 7 = rien n'écoute)
  command -v curl >/dev/null 2>&1 || return 1
  curl -s -m 2 -o /dev/null "http://127.0.0.1:$1/" 2>/dev/null; [ $? -ne 7 ]
}
bird_up() { curl -fsS -m 3 "${URL}api/health" >/dev/null 2>&1; }
model_up() { curl -fsS -m 3 "$BASE_URL/models" >/dev/null 2>&1; }

# le chat déjà relié à cette machine : la clé d'appairage est lue à chaque fois dans son fichier (0600), jamais gardée
# ici ; sans elle (ancien Bird local, fichier absent), la page servie sur cette machine
pair_link() {
  py="$BIRD_HOME/venv/bin/python"; sc="$BIRD_HOME/app/scripts/bird_local.py"; l=""
  [ -x "$py" ] && [ -f "$sc" ] && l="$(cd "$BIRD_HOME/app" && "$py" "$sc" --link --port "$BIRD_PORT" 2>/dev/null | tail -n 1)"
  case "$l" in https://*'#bird-local='*:* | http://127.0.0.1:*'#pair='*) printf '%s' "$l" ;; *) printf '%s' "$URL" ;; esac
}
# dans un terminal, le lien entier ; ailleurs (journal, redirection), sans la clé
shown() {
  if [ -t 1 ]; then printf '%s' "$1"; else printf '%s' "$1" | sed 's/\(#bird-local=[^:]*\):.*/\1/; s/#pair=.*//'; fi
}

open_link() {
  target="$(pair_link)"
  if command -v wslview >/dev/null 2>&1; then wslview "$target" >/dev/null 2>&1
  elif command -v powershell.exe >/dev/null 2>&1; then powershell.exe -NoProfile -Command "Start-Process '$target'" >/dev/null 2>&1
  elif command -v xdg-open >/dev/null 2>&1; then xdg-open "$target" >/dev/null 2>&1
  elif command -v open >/dev/null 2>&1; then open "$target" >/dev/null 2>&1
  else shown "$target"; echo; return 0; fi
  ok "Bird s'ouvre dans votre navigateur : $(shown "$target")"
}

cmd_stop() {
  used0="$(gpu_used)"
  # le serveur du modèle : vLLM (carte NVIDIA) ou llama.cpp (Mac, PC sans NVIDIA), celui que Bird a lancé seulement
  vllm="$(from_pidfile vllm.pid vllm) $(mine "$BIRD_HOME/vllm-venv/bin/vllm serve") $(from_pidfile llama.pid llama-server) $(mine "$BIRD_HOME/llama.cpp/")"
  bird="$(from_pidfile bird.pid bird_local) $(from_pidfile bird.pid serve.py) $(mine "$BIRD_HOME/venv/bin/python scripts/")"
  # tout l'arbre AVANT le premier signal : un moteur dont le serveur meurt n'est plus son fils
  # shellcheck disable=SC2086
  all="$(tree $vllm $bird) $(orphans)"
  # shellcheck disable=SC2086
  set -- $all
  rm -f "$BIRD_HOME/vllm.pid" "$BIRD_HOME/bird.pid" "$BIRD_HOME/llama.pid"
  if [ $# -eq 0 ]; then
    ok "Bird est déjà arrêté."
    for p in "$BIRD_PORT" "$VLLM_PORT"; do
      [ -n "$EXTERNAL" ] && [ "$p" = "$VLLM_PORT" ] && continue
      port_busy "$p" && warn "Le port $p répond encore : un autre programme l'occupe."
    done
    return 0
  fi
  say "Arrêt de Bird et du modèle…"
  # les serveurs d'abord (vLLM arrête lui-même ses moteurs), puis ce qui reste, puis de force
  # shellcheck disable=SC2086
  for p in $vllm $bird; do alive "$p" && kill -TERM "$p" 2>/dev/null; done
  # shellcheck disable=SC2086
  wait_dead 5 $vllm $bird || true
  for p in "$@"; do alive "$p" && kill -TERM "$p" 2>/dev/null; done
  if ! wait_dead "$WAIT" "$@"; then
    for p in "$@"; do alive "$p" && kill -KILL "$p" 2>/dev/null; done
    wait_dead 3 "$@" || true
  fi
  left=""; for p in "$@"; do alive "$p" && left="$left $p"; done
  [ -z "$left" ] || { bad "Ces processus résistent :$left (kill -9$left)"; return 1; }
  # la carte : la mémoire revient en quelques secondes après la fin des moteurs
  freed=""
  if [ -n "$used0" ]; then
    i=0
    while [ $i -lt 20 ]; do
      used1="$(gpu_used)"
      if [ -n "$used1" ] && [ $((used0 - used1)) -gt 256 ]; then freed=$((used0 - used1)); break; fi
      sleep 0.5 2>/dev/null || sleep 1; i=$((i + 1))
    done
  fi
  if [ -n "$(echo $vllm)" ] || [ -n "$freed" ]; then
    if [ -n "$freed" ]; then ok "Modèle arrêté $DOT carte libérée ($(go "$freed") Go)"
    else ok "Modèle arrêté"; fi
  elif [ -n "$EXTERNAL" ]; then
    say "Le serveur du modèle ($BASE_URL) n'est pas lancé par Bird : il continue."
  fi
  busy=""
  for p in "$BIRD_PORT" "$VLLM_PORT"; do
    [ -n "$EXTERNAL" ] && [ "$p" = "$VLLM_PORT" ] && continue
    port_busy "$p" && busy="$busy $p"
  done
  if [ -z "$busy" ]; then
    if [ -n "$EXTERNAL" ]; then ok "Bird arrêté $DOT port $BIRD_PORT libre"
    else ok "Bird arrêté $DOT ports $BIRD_PORT et $VLLM_PORT libres"; fi
  else warn "Bird arrêté, mais le port$busy répond encore : un autre programme l'occupe."; fi
  printf "  ${C_D}%s${C_0}\n" "Relancer : $ME start"
}

cmd_status() {
  w=13
  line() { n=$(printf '%s' "$1" | LC_ALL=C tr -d '\200-\277' | wc -c | tr -dc 0-9); printf "  ${C_D}%s${C_0}%*s%b%s${C_0}  %s\n" "$1" $((w - n)) "" "$2" "$3" "$4"; }
  rc=0
  if bird_up; then line "Bird" "$C_G" "$M_ON en marche" "$URL"; else line "Bird" "$C_D" "$M_OFF arrêté" ""; rc=3; fi
  if model_up; then line "Modèle" "$C_G" "$M_ON en marche" "${MODEL_ID:+$MODEL_ID $DOT }$BASE_URL"
  else line "Modèle" "$C_D" "$M_OFF arrêté" "$MODEL_ID"; rc=3; fi
  if [ -n "$NVSMI" ]; then
    g="$("$NVSMI" --query-gpu=name,memory.used,memory.total --format=csv,noheader,nounits 2>/dev/null | head -n 1)"
    if [ -n "$g" ]; then
      n="$(printf '%s' "$g" | cut -d, -f1 | sed 's/^ *//; s/ *$//')"
      u="$(printf '%s' "$g" | cut -d, -f2 | tr -dc 0-9)"; t="$(printf '%s' "$g" | cut -d, -f3 | tr -dc 0-9)"
      line "Carte" "" "$n" "$(go "${u:-0}") / $(go "${t:-0}") Go occupés"
    fi
  fi
  line "Journaux" "" "$LOGS" ""
  if [ $rc -eq 0 ]; then printf "\n  ${C_D}%s${C_0}\n" "Arrêter : $ME stop"; else printf "\n  ${C_D}%s${C_0}\n" "Démarrer : $ME start"; fi
  return $rc
}

cmd_logs() {
  case "${1:-}" in
    vllm | modele | modèle | model) set -- "$LOGS/vllm.log" ;;
    bird) set -- "$LOGS/bird.log" ;;
    *) set -- "$LOGS/vllm.log" "$LOGS/bird.log" ;;
  esac
  for f in "$@"; do [ -f "$f" ] || { bad "Aucun journal ici : $f"; return 1; }; done
  if [ -t 1 ]; then printf "  ${C_D}%s${C_0}\n" "Ctrl+C pour quitter les journaux (Bird continue)."; exec tail -n 30 -f "$@"
  else tail -n 50 "$@"; fi
}

cmd_start() {
  if bird_up && model_up; then
    ok "Bird tourne déjà : $(shown "$(pair_link)")"
    return 0
  fi
  inst="$BIRD_HOME/app/birds/web/install.sh"
  [ -f "$inst" ] || { bad "Installation introuvable ($inst) : relancez la commande d'installation."; return 1; }
  # les réglages mémorisés : même port, même modèle, même serveur ; vllm.conf garde les options qui ont démarré
  export BIRD_QUICK=1 BIRD_HOME BIRD_PORT VLLM_PORT
  if [ -n "$EXTERNAL" ]; then export BIRD_VLLM_URL="$BASE_URL"
  elif [ -n "$MODEL_ID" ]; then export BIRD_MODEL="$MODEL_ID"; fi
  [ -z "$SERVED_MODEL" ] || export BIRD_SERVED_MODEL="$SERVED_MODEL"  # Bird 35B reste Bird 35B
  sh "$inst"
}

pause() {  # les raccourcis ouvrent une fenêtre : la laisser lisible un instant
  [ -n "${PAUSE:-}" ] || return 0
  printf "\n  ${C_D}%s${C_0}\n" "Fermeture dans 6 s…"; sleep 6
}

PAUSE=""
cmd="${1:-help}"; [ $# -gt 0 ] && shift
for a in "$@"; do [ "$a" = "--pause" ] && PAUSE=1; done
case "$cmd" in
  start | demarrer | démarrer) cmd_start; rc=$?; pause; exit $rc ;;
  stop | arreter | arrêter) cmd_stop; rc=$?; pause; exit $rc ;;
  status | etat | état) cmd_status ;;
  logs | journaux) cmd_logs "$@" ;;
  open | ouvrir) if bird_up; then open_link; else bad "Bird est arrêté : $ME start"; exit 3; fi ;;
  help | -h | --help | aide)
    printf "${C_B}Bird${C_0} local ${C_D}%s conçu en France${C_0}\n\n  %s <commande>\n\n" "$DOT" "$ME"
    printf "  ${C_B}%-8s${C_0}%s\n" start "démarre le modèle et Bird (réglages mémorisés, sans réinstaller)" \
      stop "arrête tout, moteurs compris, et libère la carte graphique" \
      status "ce qui tourne, adresses, mémoire de la carte" \
      logs "les journaux (bird logs vllm | bird logs bird)" \
      open "ouvre le chat, déjà relié à cette machine" ;;
  *) bad "Commande inconnue : $cmd (start, stop, status, logs, open)"; exit 2 ;;
esac
BIRD_CLI
chmod +x "$BIRD_HOME/bird"
# l'ancienne commande reste valable : « sh ~/.bird/stop.sh » passe par le même arrêt complet
printf '#!/bin/sh\nexec sh "%s/bird" stop "$@"\n' "$BIRD_HOME" >"$BIRD_HOME/stop.sh"
chmod +x "$BIRD_HOME/stop.sh"

URL="http://127.0.0.1:$BIRD_PORT/"
# the chat, already paired with this machine: its link carries Bird local's pairing secret in the fragment (never
# sent to a server), read from ~/.config/bird/local.json (0600) by bird_local.py --link, never from a log. On another
# port than 8765 (the hosted chat's CSP), the page served here, with the secret too (#pair=)
LINK=""; HERE=""
if [ -f scripts/bird_local.py ] && [ -x "$VENV/bin/python" ]; then
  LINK="$("$VENV/bin/python" scripts/bird_local.py --link --port "$BIRD_PORT" 2>/dev/null | tail -n 1)"
  HERE="$("$VENV/bin/python" scripts/bird_local.py --link --open-local --port "$BIRD_PORT" 2>/dev/null | tail -n 1)"
fi
case "$HERE" in http://127.0.0.1:*'#pair='*) URL="$HERE" ;; esac
case "$LINK" in https://*'#bird-local='*:* | http://127.0.0.1:*'#pair='*) ;; *) LINK="$URL" ;; esac
# shown LIEN : le lien tel qu'on l'affiche. Dans un terminal, entier ; ailleurs (journal, redirection), sans la clé
shown() {
  if [ -t 1 ]; then printf '%s' "$1"; else printf '%s' "$1" | sed 's/\(#bird-local=[^:]*\):.*/\1/; s/#pair=.*//'; fi
}

# Windows : ce script tourne dans WSL, lancé par install.ps1 ; la personne reste dans PowerShell
WINDOWS=""
if [ -n "${BIRD_NO_BROWSER:-}" ] && { [ -n "${WSLENV:-}" ] || in_wsl; }; then WINDOWS=1; fi
# un serveur du modèle que Bird n'a pas lancé (BIRD_VLLM_URL, LM Studio, Ollama) : « bird stop » ne le touche jamais
EXTERNAL=""
[ "$BASE_URL" = "http://127.0.0.1:$VLLM_PORT/v1" ] && [ -z "${BIRD_VLLM_URL:-}" ] || EXTERNAL=1
q() { printf "'%s'" "$(printf '%s' "$1" | sed "s/'/'\\\\''/g")"; }  # une valeur shell entre apostrophes
{
  echo "# réglages de « bird start » (écrits par install.sh)"
  echo "BIRD_PORT=$(q "$BIRD_PORT")"; echo "VLLM_PORT=$(q "$VLLM_PORT")"; echo "BASE_URL=$(q "$BASE_URL")"
  echo "MODEL_ID=$(q "$MODEL_ID")"; echo "EXTERNAL=$(q "$EXTERNAL")"; echo "WINDOWS=$(q "$WINDOWS")"
  echo "SERVED_MODEL=$(q "${BIRD_SERVED_MODEL:-}")"
} >"$BIRD_HOME/bird.conf"

# « bird » dans le PATH, seulement sans risque : ~/.local/bin existe déjà, et rien d'autre n'y porte ce nom
BIRD_CMD="$BIRD_HOME/bird"
case "$BIRD_CMD" in "$HOME"/*) BIRD_CMD="~${BIRD_CMD#"$HOME"}" ;; esac
if [ -z "$WINDOWS" ] && [ -d "$HOME/.local/bin" ]; then
  t="$HOME/.local/bin/bird"
  if { [ ! -e "$t" ] && [ ! -L "$t" ]; } || [ "$(readlink "$t" 2>/dev/null)" = "$BIRD_HOME/bird" ]; then
    ln -sf "$BIRD_HOME/bird" "$t" 2>/dev/null || true
  fi
  if [ "$(command -v bird 2>/dev/null)" = "$t" ] && [ "$(readlink "$t" 2>/dev/null)" = "$BIRD_HOME/bird" ]; then BIRD_CMD=bird; fi
fi

# Linux avec un bureau : « Démarrer Bird » et « Arrêter Bird » dans le menu des applications
DESKTOP=""
desktop_entries() {
  [ -z "$WINDOWS" ] && [ "$(uname -s 2>/dev/null)" = Linux ] || return 0
  [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}${XDG_CURRENT_DESKTOP:-}" ] || return 0
  case "$BIRD_HOME" in *[!A-Za-z0-9/._-]*) return 0 ;; esac  # Exec= : un chemin sans caractère à échapper
  d="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
  mkdir -p "$d" 2>/dev/null || return 0
  for a in start stop; do
    if [ "$a" = start ]; then n="Démarrer Bird"; e="Start Bird"; c="Démarre le modèle et Bird, sans réinstaller"
      ce="Starts the model and Bird, no reinstall"; i=media-playback-start
    else n="Arrêter Bird"; e="Stop Bird"; c="Arrête le modèle et libère la carte graphique"
      ce="Stops the model and frees the graphics card"; i=media-playback-stop; fi
    printf '[Desktop Entry]\nType=Application\nVersion=1.0\nName=%s\nName[en]=%s\nComment=%s\nComment[en]=%s\nExec=%s %s --pause\nIcon=%s\nTerminal=true\nCategories=Utility;\n' \
      "$n" "$e" "$c" "$ce" "$BIRD_HOME/bird" "$a" "$i" >"$d/bird-$a.desktop" 2>/dev/null || return 0
  done
  DESKTOP=1
}
desktop_entries

# ---- le panneau final : ce qu'il faut retenir, et la bonne commande pour ce système
if [ -n "$UTF8" ]; then TOP="╭─"; BAR="│"; BOT="╰─"; DOT="·"; else TOP="+-"; BAR="|"; BOT="+-"; DOT="-"; fi
if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then P_B='\033[1;34m'; P_D='\033[2m'; P_H='\033[1m'; P_0='\033[0m'; else P_B=''; P_D=''; P_H=''; P_0=''; fi
# hyperliens cliquables (OSC 8) dans un terminal qui les connaît ; texte simple ailleurs (journal, NO_COLOR, dumb)
P_LINK=""
[ -t 1 ] && [ -z "${NO_COLOR:-}" ] && [ "${TERM:-}" != dumb ] && P_LINK=1
href() { if [ -n "$P_LINK" ]; then printf '\033]8;;%s\033\\%s\033]8;;\033\\' "$1" "$1"; else printf '%s' "$1"; fi; }
# row LIBELLÉ VALEUR [NOTE] : libellés alignés en caractères (printf compte les octets : « Modèle » en a un de plus)
# (les octets de suite UTF-8 ne comptent pas : juste même si LANG dit C, fréquent sous WSL)
chars() { printf '%s' "$1" | LC_ALL=C tr -d '\200-\277' | wc -c | tr -dc 0-9; }
row() {
  n=$(chars "$1"); pad=$((19 - ${n:-0})); [ "$pad" -ge 1 ] || pad=1
  printf "  ${P_B}%s${P_0}  ${P_D}%s${P_0}%*s%s" "$BAR" "$1" "$pad" "" "$2"
  if [ -n "${3:-}" ]; then
    n=$(chars "$2"); pad=$((24 - ${n:-0})); [ "$pad" -ge 2 ] || pad=2
    printf "%*s${P_D}%s${P_0}\n" "$pad" "" "$3"
  else printf '\n'; fi
}
panel() {
  echo
  printf "  ${P_B}%s${P_0} ${P_H}%s${P_0}\n" "$TOP" "Bird est prêt sur votre machine"
  printf "  ${P_B}%s${P_0}\n" "$BAR"
  row "Ouvrir Bird" "$(href "$(shown "$LINK")")"
  row "Sur cette machine" "$(href "$(shown "$URL")")"
  row "Modèle" "${MODEL_LABEL:-$MODEL_ID${GPU_NAME:+ $DOT $GPU_NAME}}"
  printf "  ${P_B}%s${P_0}\n" "$BAR"
  if [ -n "$WINDOWS" ]; then
    # dans PowerShell : la commande Windows (jamais « sh … », que PowerShell ne connaît pas), et les raccourcis
    row "Arrêter" '~\.bird\bird.cmd stop' "dans PowerShell, ou le raccourci « Arrêter Bird »"
    row "Relancer" '~\.bird\bird.cmd start' "ou « Démarrer Bird » : sans réinstaller"
    row "Suivre" "~\\.bird\\bird.cmd status $DOT logs $DOT open"
    row "Raccourcis" "Bureau et menu Démarrer : « Démarrer Bird », « Arrêter Bird »"
  else
    row "Arrêter" "$BIRD_CMD stop" "le modèle s'arrête, la carte est libérée"
    row "Relancer" "$BIRD_CMD start" "sans réinstaller"
    row "Suivre" "$BIRD_CMD status $DOT logs $DOT open"
    [ -z "$DESKTOP" ] || row "Raccourcis" "menu des applications : « Démarrer Bird », « Arrêter Bird »"
  fi
  printf "  ${P_B}%s${P_0}\n" "$BAR"
  printf "  ${P_B}%s${P_0}  ${P_D}%s${P_0}\n" "$BAR" "API compatible OpenAI pour vos outils :"
  printf "  ${P_B}%s${P_0}    curl %s/chat/completions -H 'Content-Type: application/json'%s %s\n" "$BAR" "$BASE_URL" "${MODEL_HDR:+ -H @$MODEL_HDR}" '\'
  printf "  ${P_B}%s${P_0}      -d '{\"model\": \"%s\", \"messages\": [{\"role\": \"user\", \"content\": \"Bonjour\"}]}'\n" "$BAR" "$MODEL_ID"
  printf "  ${P_B}%s${P_0}\n\n" "$BOT"
}
# l'invite de fin : une touche, jamais bloquante (pas de terminal, CI, BIRD_NO_PROMPT : rien ; 25 s sans réponse : on sort)
prompt_keys() {
  [ -t 1 ] && [ -z "${CI:-}" ] && [ -z "${BIRD_NO_PROMPT:-}" ] && [ -z "$WINDOWS" ] || return 0
  command -v stty >/dev/null 2>&1 && command -v dd >/dev/null 2>&1 || return 0
  ( : </dev/tty ) 2>/dev/null || return 0  # curl | sh : le clavier, seulement si un terminal est vraiment là
  old="$(stty -g </dev/tty 2>/dev/null)" || return 0
  trap 'stty "$old" </dev/tty 2>/dev/null; exit 130' INT TERM
  k=0
  while [ $k -lt 6 ]; do
    printf "  ${P_H}[O]${P_0} Ouvrir Bird  ${P_D}%s${P_0}  ${P_H}[A]${P_0} Arrêter  ${P_D}%s${P_0}  ${P_H}[J]${P_0} Journaux  ${P_D}%s${P_0}  ${P_H}[Entrée]${P_0} Quitter ${P_D}(Bird continue)${P_0} " "$DOT" "$DOT" "$DOT"
    stty -icanon -echo min 0 time 250 </dev/tty 2>/dev/null || break
    key="$(dd bs=1 count=1 </dev/tty 2>/dev/null || true)"
    stty "$old" </dev/tty 2>/dev/null || true
    echo
    case "$key" in
      o | O) sh "$BIRD_HOME/bird" open || true ;;
      a | A) sh "$BIRD_HOME/bird" stop || true; trap - INT TERM; return 0 ;;
      j | J) tail -n 15 "$LOGS/vllm.log" "$LOGS/bird.log" 2>/dev/null | cut -c1-200 || true; echo ;;
      *) break ;;
    esac
    k=$((k + 1))
  done
  trap - INT TERM
  printf "  ${P_D}%s${P_0}\n\n" "Bird continue de tourner. Pour l'arrêter : $BIRD_CMD stop"
}
panel
if [ -n "${BIRD_NO_BROWSER:-}" ]; then :  # Windows (WSL) opens the page itself
elif command -v open >/dev/null 2>&1; then open "$LINK" >/dev/null 2>&1 || true  # the web chat, connected here
elif command -v xdg-open >/dev/null 2>&1; then xdg-open "$LINK" >/dev/null 2>&1 || true
fi
prompt_keys
