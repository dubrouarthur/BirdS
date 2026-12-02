#!/bin/sh
# Start SearXNG for Bird on Railway: the port Railway gives (the image already listens on "::", so Railway's IPv6
# private network reaches it: the gate, deploy/searxng-gate), and the official Brave API engine only when asked
# (SEARXNG_BRAVEAPI=1 with BRAVE_API_KEY). The key is written to a private copy of the settings, never
# printed.
set -eu

export GRANIAN_PORT="${PORT:-8080}"

# no instance with the placeholder (publicly known) secret key of settings.yml: a new service, or a copy whose
# variables were not carried over, stops here instead of starting with it
case "${SEARXNG_SECRET:-}" in
    "" | set-SEARXNG_SECRET | ultrasecretkey)
        echo "start.sh: set SEARXNG_SECRET (openssl rand -hex 32) on the service" >&2
        exit 1
        ;;
esac

if [ "${SEARXNG_BRAVEAPI:-0}" = "1" ] && [ -n "${BRAVE_API_KEY:-}" ]; then
    dir="$(mktemp -d)"
    umask 077
    # the key may hold only the characters of Brave's keys; anything else would break the YAML
    case "$BRAVE_API_KEY" in
        *[!A-Za-z0-9_-]*) echo "start.sh: BRAVE_API_KEY has unexpected characters, braveapi stays off" >&2 ;;
        *)
            sed -e "s/__BRAVE_API_KEY__/${BRAVE_API_KEY}/" \
                -e '/name: braveapi/,/timeout:/ s/inactive: true/inactive: false/' \
                /etc/searxng/settings.yml > "$dir/settings.yml"
            export SEARXNG_SETTINGS_PATH="$dir/settings.yml"
            echo "start.sh: braveapi engine on"
            ;;
    esac
fi

exec /usr/local/searxng/entrypoint.sh
