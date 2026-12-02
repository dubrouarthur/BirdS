# The gate in front of a SearXNG instance (Caddy, about 50 MB): see Caddyfile and ../searxng/README.md.
FROM caddy:2.8.4-alpine

COPY Caddyfile /etc/caddy/Caddyfile
COPY --chmod=0755 start.sh /usr/local/bin/searxng-gate-start

ENTRYPOINT ["/usr/local/bin/searxng-gate-start"]
