#!/bin/sh
# Refuse to open the gate without a real key (an empty or short key would let anyone through) or without upstream.
set -eu
key="${BIRD_SEARCH_KEY:-}"
if [ "${#key}" -lt 24 ]; then
    echo "searxng-gate: BIRD_SEARCH_KEY must be set (24 characters or more, e.g. openssl rand -hex 24)" >&2
    exit 1
fi
case "$key" in
    *[!A-Za-z0-9_-]*) echo "searxng-gate: BIRD_SEARCH_KEY may hold letters, digits, - and _ only" >&2; exit 1 ;;
esac
if [ -z "${SEARXNG_UPSTREAM:-}" ]; then
    echo "searxng-gate: SEARXNG_UPSTREAM must be set (e.g. http://searxng.railway.internal:8080)" >&2
    exit 1
fi
exec caddy run --config /etc/caddy/Caddyfile --adapter caddyfile
