#!/bin/sh
# Bird's engine in the Atelier image (docs/ENGINE.md « Image »). Run ONCE, as root, by scripts/atelier_golden.py
# --engine, inside the machine about to be captured as the golden checkpoint; never in a session, never at a
# machine's start (a session finds the engine installed and sealed: nothing is downloaded at session time).
#
# What is installed, in /opt/bird-engine (read-only for every session):
#   lib/            the engine: Bird's hardened build (engine/build.sh → bundle.tgz, beside this file) when present;
#                   else the stand-in, the upstream release pinned below, fetched from the npm registry NOW (image
#                   build time) without its optional native packages and without running any package script
#   manifest.json   build, version, entry file, the tree's sha256, the build's names for its environment variables
#   LICENSE NOTICE  the engine's licence (Apache-2.0) and Bird's notice: files only, nothing a person sees
#   .verified       the seal, written at every boot by verify.sh when the tree still matches the manifest
# and /usr/local/bin/bird-engine-turn (the launcher), /etc/bird-engine/settings.json (the fixed settings: the image
# wins over a turn's and a project's), /etc/bird-engine/identity.md (Bird's identity, the fallback system prompt).
# Each step prints « <name> ok » or « <name> FAILED » (read by the golden script).
set -u
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
E=/opt/bird-atelier/engine
OUT=/opt/bird-engine
LIB=$OUT/lib
LOG=/var/log/bird-engine-install.log
STANDIN=@qwen-code/qwen-code@0.29.9
: > "$LOG"
step() { name=$1; shift; if "$@" >>"$LOG" 2>&1; then echo "$name ok"; else echo "$name FAILED"; fi; }

rm -rf "$OUT" && mkdir -p "$OUT" /etc/bird-engine
if [ -f "$E/bundle.tgz" ]; then
  # Bird's own build: its tar holds lib/ (the bundle) and build.json {version, entry, features, env}
  step engine_bundle sh -c "mkdir -p $LIB && tar -xzf $E/bundle.tgz -C $OUT && test -f $OUT/build.json"
  BUILD=bird
  VERSION=$(/usr/bin/python3 -I -c "import json; print(json.load(open('$OUT/build.json'))['version'])" 2>/dev/null || echo unknown)
  ENTRY=$(/usr/bin/python3 -I -c "import json; print(json.load(open('$OUT/build.json'))['entry'])" 2>/dev/null || echo cli.js)
  FEATURES=$(/usr/bin/python3 -I -c "import json; print(' '.join('--feature '+f for f in json.load(open('$OUT/build.json')).get('features', [])))" 2>/dev/null || true)
  ENVMAP=$(/usr/bin/python3 -I -c "import json; print(json.dumps(json.load(open('$OUT/build.json')).get('env', {})))" 2>/dev/null || echo '{}')
  SOURCE="bird build"
else
  # the stand-in (until Bird's build is in the image): the pinned release, no optional native package (a 107 MB
  # binary among them), no install script run as root, a few sockets at a time (the spike's measures)
  T=$(mktemp -d)
  step engine_standin /usr/bin/npm install -g --prefix "$T" "$STANDIN" --omit=optional --ignore-scripts \
    --maxsockets=8 --no-fund --no-audit --loglevel=error
  PKG="$T/lib/node_modules/@qwen-code/qwen-code"
  step engine_place sh -c "test -n '$PKG' && mv '$PKG' $LIB && rm -rf '$T' && /usr/bin/npm cache clean --force"
  BUILD=standin
  VERSION=$(/usr/bin/node -p "require('$LIB/package.json').version" 2>/dev/null || echo unknown)
  ENTRY=$(/usr/bin/node -p "const b=require('$LIB/package.json').bin; typeof b==='string'?b:Object.values(b)[0]" 2>/dev/null || echo cli.js)
  FEATURES=""
  ENVMAP='{}'
  SOURCE="npm $STANDIN"
fi
# the licence and Bird's notice beside the engine (files only)
for f in LICENSE NOTICE; do [ -f "$E/$f" ] && cp "$E/$f" "$OUT/$f"; done
[ -f "$OUT/LICENSE" ] || cp "$LIB/LICENSE" "$OUT/LICENSE" 2>/dev/null || true
step engine_gate /usr/bin/python3 -I "$E/relay_gate.py"
step engine_launcher install -m 755 "$E/bird-engine-turn" /usr/local/bin/bird-engine-turn
step engine_tools install -m 755 "$E/engine_manifest.py" "$OUT/engine_manifest.py"
step engine_verify_script install -m 755 "$E/verify.sh" "$OUT/verify.sh"
# fixed settings: settings.system.json (security: telemetry, updates, providers…) with Bird's voice settings over it
step engine_settings /usr/bin/python3 -I -c "
import json
def deep(a, b):
    out = dict(a)
    for k, v in b.items():
        out[k] = deep(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out
fixed = deep(json.load(open('$E/settings.system.json')), json.load(open('$E/bird/settings.bird.json')))
json.dump(fixed, open('/etc/bird-engine/settings.json', 'w'), indent=1, sort_keys=True)"
step engine_identity install -m 644 "$E/bird/identity.md" /etc/bird-engine/identity.md
chmod -R a+rX,go-w "$OUT" /etc/bird-engine
# shellcheck disable=SC2086
step engine_manifest sh -c "/usr/bin/python3 -I $OUT/engine_manifest.py write --lib $LIB --entry '$ENTRY' --build $BUILD \
  --version '$VERSION' --source '$SOURCE' --env '$ENVMAP' $FEATURES > $OUT/manifest.json.tmp && mv $OUT/manifest.json.tmp $OUT/manifest.json \
  && chmod 644 $OUT/manifest.json"
step engine_seal sh "$OUT/verify.sh"
echo "engine_mb $(du -sm $LIB | cut -f1)"
