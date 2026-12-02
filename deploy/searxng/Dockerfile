# SearXNG for Bird: the official image, a tuned settings.yml, and Railway's $PORT (start.sh).
# Pinned to a dated release (update by changing the tag after measuring, see README.md).
FROM searxng/searxng:2026.12.1-21ec6283b

COPY settings.yml /etc/searxng/settings.yml
COPY --chmod=0755 start.sh /usr/local/bin/bird-searxng-start

ENTRYPOINT ["/usr/local/bin/bird-searxng-start"]
