#!/bin/sh
# Bird's engine: build the hardened bundle from this directory (engine/, Bird's fork, UPSTREAM.md).
#
#   sh engine/build.sh [OUT_DIR]          default OUT_DIR: engine/out
#
# Runs in an Atelier sandbox (scripts/engine_build.py) or in the Atelier image build — never on Bird's server
# and never in a development container. Network: the npm registry only (dependencies exactly as locked by
# package-lock.json; no lifecycle script runs). Output, in OUT_DIR:
#   bundle.tgz     lib/ (the bundle: cli.js, chunks/, workers) + build.json + LICENSE + NOTICE — what
#                  deploy/atelier/engine/install.sh installs in /opt/bird-engine
#   manifest.json  upstream commit, source tree digest, lockfile digest, every bundled file's sha256, the bundled
#                  npm packages and versions, the forbidden-literal scan, bundle.tgz's sha256 and size
#   scan.json      the forbidden-literal scan of the bundle (bird/forbidden-literals.txt): must be empty
# Fails (exit 1) when a step fails or when the bundle names a removed host.
set -eu
umask 022
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=${1:-$HERE/out}
NODE=${BIRD_ENGINE_NODE:-$(command -v node)}
NPM=${BIRD_ENGINE_NPM:-$(command -v npm)}
export npm_config_registry=https://registry.npmjs.org/
export npm_config_fund=false npm_config_audit=false npm_config_update_notifier=false
cd "$HERE"
t0=$(date +%s)
say() { echo "[bird-engine-build] $*"; }

major=$("$NODE" -p 'process.versions.node.split(".")[0]')
[ "$major" -ge 22 ] || { say "node >= 22 needed (found $("$NODE" -v))"; exit 1; }
say "node $("$NODE" -v), npm $("$NPM" -v)"

# 1. dependencies: exactly the lockfile, no install/postinstall script (esbuild's binary comes from its platform
#    package; the two upstream dependency patches are applied below by Bird, not by patch-package)
if [ -f package-lock.json ]; then
  "$NPM" ci --ignore-scripts --no-fund --no-audit --maxsockets=8 --loglevel=error
else
  say "no package-lock.json: resolving once (commit the lockfile this writes)"
  "$NPM" install --ignore-scripts --no-fund --no-audit --maxsockets=8 --loglevel=error
fi
t1=$(date +%s)

# 2. the upstream patches to two dependencies (ink, chokidar), reviewed, applied once
for p in patches/*.patch; do
  [ -f "$p" ] || continue
  if patch -p1 --dry-run --forward --silent < "$p" > /dev/null 2>&1; then
    patch -p1 --forward --silent < "$p"
    say "patched $(basename "$p")"
  else
    patch -p1 --dry-run --reverse --silent < "$p" > /dev/null 2>&1 || { say "patch does not apply: $p"; exit 1; }
    say "already patched $(basename "$p")"
  fi
done

# 3. the bundle (esbuild, from the TypeScript sources)
rm -rf dist esbuild-meta.json
"$NODE" esbuild.config.js
[ -f dist/cli.js ] || { say "no dist/cli.js"; exit 1; }
t2=$(date +%s)

# 4. package, scan, manifest
rm -rf "$OUT" && mkdir -p "$OUT/stage/lib"
cp -R dist/. "$OUT/stage/lib/"
cp LICENSE NOTICE "$OUT/stage/"
"$NODE" bird/manifest.mjs build-json "$OUT/stage/build.json"
"$NODE" bird/manifest.mjs scan "$OUT/stage/lib" > "$OUT/scan.json"
(cd "$OUT/stage" && tar --sort=name --owner=0 --group=0 --numeric-owner --mtime=@0 -czf "$OUT/bundle.tgz" lib build.json LICENSE NOTICE)
"$NODE" bird/manifest.mjs manifest "$OUT" > "$OUT/manifest.json"
t3=$(date +%s)
"$NODE" -e '
const m = require(process.argv[1]);
console.log("[bird-engine-build] bundle " + m.bundle.sha256 + " " + m.bundle.bytes + " bytes, " + m.lib.files + " files");
' "$OUT/manifest.json"
say "times: install $((t1 - t0)) s, bundle $((t2 - t1)) s, package $((t3 - t2)) s"
if [ "$("$NODE" -p 'require(process.argv[1]).hits.length' "$OUT/scan.json")" != "0" ]; then
  say "FORBIDDEN LITERALS IN THE BUNDLE (see $OUT/scan.json)"
  exit 1
fi
say "ok"
