#!/bin/sh
# Bird en local, en une commande :
#   curl -fsSL https://bird-s.vercel.app/install.sh | sh
#
# Ce que fait ce script, sans rien cacher :
#   1. vérifie git et curl, et python3 (3.10+) : s'il manque, un Python privé dans ~/.bird (uv) ;
#   2. récupère Bird dans ~/.bird/app (ou le met à jour) et l'installe dans son environnement Python (~/.bird/venv) ;
#   3. installe vLLM dans un second environnement (~/.bird/vllm-venv), vous connecte à Hugging Face (hf auth login)
#      si besoin, et sert le modèle sur http://127.0.0.1:8000 (sauf si un serveur tourne déjà ou si BIRD_VLLM_URL
#      désigne le vôtre), puis lui pose une première question ;
#   4. démarre Bird sur http://127.0.0.1:8765, uniquement sur votre machine, et ouvre le navigateur.
# Rien n'est envoyé ailleurs : le modèle, vos messages et les outils tournent chez vous.
#
# Réglages (variables d'environnement, toutes facultatives) :
#   BIRD_MODEL      modèle Hugging Face à servir            (défaut : adubrou/Bird-S-4B)
#   HF_TOKEN        jeton Hugging Face si le modèle est privé
#   BIRD_VLLM_URL   un serveur compatible OpenAI déjà lancé (ex. http://127.0.0.1:8000/v1) : vLLM n'est pas installé
#   BIRD_PORT       port de Bird                             (défaut : 8765)
#   BIRD_HOME       dossier d'installation                   (défaut : ~/.bird)
#   BIRD_REPO       dépôt Git de Bird                        (défaut : https://github.com/dubrouarthur/BirdS.git)
#   BIRD_REF        branche ou version                       (défaut : ccr-f7b26c02-9v78gg)
# Ensuite : ~/.bird/bird start | stop | status | logs | open   (« bird stop » si ~/.local/bin est dans le PATH)
# Windows : irm https://bird-s.vercel.app/install.ps1 | iex   (PowerShell)
set -eu

BIRD_HOME="${BIRD_HOME:-$HOME/.bird}"
BIRD_MODEL_ASKED="${BIRD_MODEL:-}"  # a model chosen by the user is never replaced
BIRD_MODEL="${BIRD_MODEL:-adubrou/Bird-S-4B}"
BIRD_MODEL_FP8="adubrou/Bird-S-4B-FP8"
BIRD_PORT="${BIRD_PORT:-8765}"
BIRD_REPO="${BIRD_REPO:-https://github.com/dubrouarthur/BirdS.git}"
BIRD_REF="${BIRD_REF:-ccr-f7b26c02-9v78gg}"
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
chmod 700 "$LOGS" # bird.log holds the pairing code of Bird local: this user only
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

up() { curl -fsS -m 3 "$1/models" >/dev/null 2>&1; }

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

# stop_previous_vllm : le vLLM d'un essai précédent de ce script (fichier vllm.pid, ou la même commande sur le même port)
stop_previous_vllm() {
  old="$(cat "$BIRD_HOME/vllm.pid" 2>/dev/null || true)"
  # tous les vLLM de ce compte, moteurs orphelins compris (« VLLM::EngineCore » d'un essai interrompu) : la carte et
  # la mémoire vive ne peuvent porter qu'un modèle
  pids="$old $(pgrep -u "$(id -u)" -f "vllm serve|VLLM::|vllm\.entrypoints" 2>/dev/null | grep -vx "$$" || true)"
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

# kill_orphan_engines : un moteur vLLM (« VLLM::… ») dont le serveur n'existe plus garde la mémoire de la carte ;
# ceux d'un serveur vivant ne sont jamais touchés
kill_orphan_engines() {
  ps -u "$(id -u)" -o pid= -o ppid= -o args= 2>/dev/null | while read -r pid ppid args; do
    case "$args" in VLLM::*) ;; *) continue ;; esac
    parent="$(ps -o args= -p "$ppid" 2>/dev/null || true)"
    case "$parent" in *vllm* | *VLLM*) ;; *) kill "$pid" 2>/dev/null && say "Moteur vLLM orphelin arrêté (pid $pid)." ;; esac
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

# ---- 3. le modèle (vLLM)
step 3/4 "Le modèle"
GPU_NAME=""; GPU_MB=0; NVSMI=""; VLLM_ARGS=""; FP8_WANTED=""
if [ -n "${BIRD_VLLM_URL:-}" ]; then
  BASE_URL="${BIRD_VLLM_URL%/}"
  up "$BASE_URL" || die "Aucun serveur compatible OpenAI ne répond sur $BASE_URL."
  ok "Serveur du modèle existant : $BASE_URL"
else
  BASE_URL="http://127.0.0.1:$VLLM_PORT/v1"
  # un vLLM qui sert un AUTRE modèle sur ce port : l'arrêter, puis démarrer Bird
  served="$(curl -fsS -m 3 "$BASE_URL/models" 2>/dev/null | grep -o '"id": *"[^"]*"' | head -n 1 | sed 's/.*"\([^"]*\)"$/\1/')"
  if [ -n "$served" ] && [ "$served" != "$BIRD_MODEL" ]; then
    say "Un autre modèle ($served) occupe le port $VLLM_PORT."
    stop_previous_vllm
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
      for alt in http://127.0.0.1:1234/v1 http://127.0.0.1:11434/v1; do
        if up "$alt"; then BASE_URL="$alt"; ok "Serveur du modèle trouvé : $alt (LM Studio / Ollama)"; break; fi
      done
      [ "$BASE_URL" != "http://127.0.0.1:$VLLM_PORT/v1" ] || die "Aucune carte graphique NVIDIA détectée : vLLM a besoin d'une carte NVIDIA (pilote à jour ; sous Windows, WSL 2). Sans carte, lancez un serveur compatible OpenAI (LM Studio, Ollama…) puis relancez avec BIRD_VLLM_URL=http://127.0.0.1:1234/v1."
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
MODEL_ID="$(curl -fsS -m 5 "$BASE_URL/models" | "$VENV/bin/python" -c 'import json,sys; print(json.load(sys.stdin)["data"][0]["id"])')"
# un premier échange avec le modèle (API compatible OpenAI) : il répond avant que Bird ne démarre
REPLY="$(curl -fsS -m 120 -X POST "$BASE_URL/chat/completions" -H "Content-Type: application/json" \
  --data "{\"model\": \"$MODEL_ID\", \"max_tokens\": 20, \"messages\": [{\"role\": \"user\", \"content\": \"Dis bonjour en un mot.\"}]}" \
  | "$VENV/bin/python" -c 'import json,sys; print(json.load(sys.stdin)["choices"][0]["message"]["content"].strip()[:60])' 2>/dev/null)" \
  || die "Le modèle ne répond pas à une première question sur $BASE_URL/chat/completions."
ok "Le modèle $MODEL_ID répond : « $REPLY »"

# ---- 4. Bird, sur votre machine uniquement
step 4/4 "Démarrage"
cd "$APP"
if [ -f scripts/bird_local.py ]; then
  set -- "$VENV/bin/python" scripts/bird_local.py --vllm-url "$BASE_URL" --port "$BIRD_PORT" --no-browser
  # l'empreinte de chaque réponse mesurée sur votre carte (nvidia-smi), pas estimée
  [ -n "${GPU_NAME:-}" ] && set -- "$@" --measure-gpu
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
BIRD_PORT=8765; VLLM_PORT=8000; BASE_URL=""; MODEL_ID=""; LINK=""; EXTERNAL=""; WINDOWS=""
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
# orphans : les moteurs vLLM dont le serveur n'existe plus (ils gardent la mémoire de la carte) ; ceux d'un
# serveur vivant, un autre modèle de cette machine compris, ne sont jamais touchés
orphans() {
  ps -u "$(id -u)" -o pid= -o ppid= -o args= 2>/dev/null | while read -r pid ppid args; do
    case "$args" in VLLM::*) ;; *) continue ;; esac
    case "$(ps -o args= -p "$ppid" 2>/dev/null || true)" in *vllm* | *VLLM*) ;; *) echo "$pid" ;; esac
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

open_link() {
  target="${LINK:-$URL}"
  if command -v wslview >/dev/null 2>&1; then wslview "$target" >/dev/null 2>&1
  elif command -v powershell.exe >/dev/null 2>&1; then powershell.exe -NoProfile -Command "Start-Process '$target'" >/dev/null 2>&1
  elif command -v xdg-open >/dev/null 2>&1; then xdg-open "$target" >/dev/null 2>&1
  elif command -v open >/dev/null 2>&1; then open "$target" >/dev/null 2>&1
  else echo "$target"; return 0; fi
  ok "Bird s'ouvre dans votre navigateur : $target"
}

cmd_stop() {
  used0="$(gpu_used)"
  vllm="$(from_pidfile vllm.pid vllm) $(mine "$BIRD_HOME/vllm-venv/bin/vllm serve")"
  bird="$(from_pidfile bird.pid bird_local) $(from_pidfile bird.pid serve.py) $(mine "$BIRD_HOME/venv/bin/python scripts/")"
  # tout l'arbre AVANT le premier signal : un moteur dont le serveur meurt n'est plus son fils
  # shellcheck disable=SC2086
  all="$(tree $vllm $bird) $(orphans)"
  # shellcheck disable=SC2086
  set -- $all
  rm -f "$BIRD_HOME/vllm.pid" "$BIRD_HOME/bird.pid"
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
    ok "Bird tourne déjà : ${LINK:-$URL}"
    return 0
  fi
  inst="$BIRD_HOME/app/birds/web/install.sh"
  [ -f "$inst" ] || { bad "Installation introuvable ($inst) : relancez la commande d'installation."; return 1; }
  # les réglages mémorisés : même port, même modèle, même serveur ; vllm.conf garde les options qui ont démarré
  export BIRD_QUICK=1 BIRD_HOME BIRD_PORT VLLM_PORT
  if [ -n "$EXTERNAL" ]; then export BIRD_VLLM_URL="$BASE_URL"
  elif [ -n "$MODEL_ID" ]; then export BIRD_MODEL="$MODEL_ID"; fi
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
# the page served by Bird local needs no code; the hosted chat gets a ready-made link (the code in its fragment)
LINK="$(sed -n 's/.*\(https:[^ ]*#bird-local=[0-9][0-9:A-Z-]*\).*/\1/p' "$LOGS/bird.log" 2>/dev/null | head -n 1)"
[ -n "$LINK" ] || LINK="https://bird-s.vercel.app/#bird-local=$BIRD_PORT"
# the hosted chat may only reach the default port (its CSP): on another port, the page served here
[ "$BIRD_PORT" = 8765 ] || LINK="$URL"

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
  echo "MODEL_ID=$(q "$MODEL_ID")"; echo "LINK=$(q "$LINK")"; echo "EXTERNAL=$(q "$EXTERNAL")"; echo "WINDOWS=$(q "$WINDOWS")"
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
  row "Ouvrir Bird" "$(href "$LINK")"
  row "Sur cette machine" "$(href "$URL")"
  row "Modèle" "$MODEL_ID${GPU_NAME:+ $DOT $GPU_NAME}"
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
  printf "  ${P_B}%s${P_0}    curl %s/chat/completions -H 'Content-Type: application/json' %s\n" "$BAR" "$BASE_URL" '\'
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
