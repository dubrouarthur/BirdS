#!/bin/sh
# Bird Atelier toolbox: what a project's machine offers its sessions beyond the runner itself
# (docs/ATELIER.md « Boîte à outils »). Run ONCE, as root, network open, by ``scripts/atelier_golden.py --toolbox``,
# inside the machine about to be captured as the golden checkpoint; never in a session, never at a machine's start.
# Everything lands on /usr, /usr/local and /opt (read-only for a session's uid); sessions install more of their own
# through the package gate (PyPI, npm), in their folder. Each group says « ok » or « FAILED » on its own line: the
# golden script reads them, then proves every tool from a real session (toolbox/check.py) before capturing.
set -u
# the system's own Python and Node.js, the ones a session runs (root's shell of the base image puts other
# installs first: a package added there would be invisible from a session)
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
export DEBIAN_FRONTEND=noninteractive PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_ROOT_USER_ACTION=ignore
T=/opt/bird-atelier/toolbox
LOG=/var/log/bird-toolbox.log
: > "$LOG"
step() { name=$1; shift; if "$@" >>"$LOG" 2>&1; then echo "$name ok"; else echo "$name FAILED"; fi; }
apt_get() { apt-get install -y -qq --no-install-recommends "$@"; }
pip_get() { /usr/bin/python3 -m pip install --break-system-packages --no-cache-dir --quiet "$@"; }

# PostgreSQL: binaries only; no cluster, no service (a session makes its own with bird-postgres)
mkdir -p /etc/postgresql-common && echo "create_main_cluster = false" > /etc/postgresql-common/createcluster.conf
step apt_update apt-get update -qq
step apt_dev apt_get git sqlite3 jq ripgrep build-essential pkg-config python3-dev python3-venv unzip zip xz-utils \
  file ca-certificates
step apt_postgres apt_get postgresql postgresql-client
step apt_office apt_get libreoffice-writer-nogui libreoffice-calc-nogui libreoffice-impress-nogui fonts-dejavu \
  fonts-liberation fonts-noto-core
step apt_media apt_get ffmpeg imagemagick
step apt_pandoc apt_get pandoc
apt-get clean; rm -rf /var/lib/apt/lists/*

# Python, system-wide (a session imports them as they are, installs others in its own folder)
step pip_science pip_get pandas numpy scipy scikit-learn matplotlib plotly polars duckdb openpyxl python-docx \
  python-pptx reportlab pillow
step pip_notebook pip_get ipykernel jupyter_client nbformat nbclient nbconvert
step pip_data pip_get "psycopg[binary]" sqlalchemy pyarrow
# a session's memory ceiling (RLIMIT_DATA, 1 536 MiB a process) counts reserved address space: pyarrow's default
# allocator reserves 1 GiB as soon as pandas holds a text column (measured 12/12/2026 under the ceiling: VmData
# 1 470 MiB before DuckDB, which then failed beside the science stack; 330 MiB with the system allocator)
step python_memory sh -c "install -m 644 $T/bird-atelier.pth \"\$(/usr/bin/python3 -I -c 'import os, pandas; \
  print(os.path.dirname(os.path.dirname(pandas.__file__)))')/bird-atelier.pth\""
# the same Playwright as the runner's page check (its browser build is the one in /opt/bird-runner/browsers)
step pip_playwright sh -c "/usr/bin/python3 -m pip install --break-system-packages --no-cache-dir --quiet playwright==1.63.0 \
  || /usr/bin/python3 -m pip install --break-system-packages --no-cache-dir --quiet playwright"

# Node.js: pnpm beside npm
step npm_pnpm /usr/bin/npm install -g --no-fund --no-audit --loglevel error pnpm

# Bird's commands and starters
step bird_commands sh -c "install -m 755 $T/bird-shot.cjs /usr/local/bin/bird-shot && \
  install -m 755 $T/bird-convert /usr/local/bin/bird-convert && install -m 755 $T/bird-postgres /usr/local/bin/bird-postgres && \
  install -m 755 $T/bird-new /usr/local/bin/bird-new"
mkdir -p /opt/bird-atelier/templates && rm -rf /opt/bird-atelier/templates/vite-react && \
  cp -a "$T/templates/vite-react" /opt/bird-atelier/templates/vite-react
step template_vite_react sh -c "cd /opt/bird-atelier/templates/vite-react && /usr/bin/npm install --no-fund --no-audit \
  --loglevel error && /usr/bin/npm run build >/dev/null && rm -rf dist node_modules/.vite && /usr/bin/npm cache clean --force"
chmod -R a+rX,go-w /opt/bird-atelier /usr/local/lib/python3* /usr/local/lib/node_modules 2>/dev/null

# what the machine holds, read by Bird's environment context (versions, never a secret)
step manifest sh -c "/usr/bin/python3 -I $T/manifest.py > /opt/bird-atelier/toolbox.json"
echo "disk_used_mb $(df -Pm / | awk 'NR==2{print $3}')"
