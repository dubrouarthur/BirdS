# Bird Browser: a guarded Chromium that reads one web page per request for Bird's read_page (docs/BROWSER.md).
# v1 (10/12/2026). A service of its own, apart from Bird Runner: the runner runs untrusted code and stays without
# network; this one has the network (through its own guard proxy, netguard.cjs) and runs no code of the person's.
# Debian's chromium follows the release's security updates (the release is pinned by the base image's tag);
# playwright-core is pinned with its integrity in package-lock.json, installed without any install script.
FROM node:22-trixie-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
      chromium fonts-dejavu-core fonts-liberation fonts-noto-color-emoji ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 browser

COPY package.json package-lock.json /opt/bird-browser/
RUN cd /opt/bird-browser && npm ci --omit=dev --ignore-scripts --no-fund --no-audit && npm cache clean --force \
    && /usr/bin/chromium --version > /opt/bird-browser/chromium-version.txt

# the service: owned by root, readable by the service's user, writable by none
COPY netguard.cjs extract.cjs server.cjs /opt/bird-browser/
RUN chmod -R a+rX,go-w /opt/bird-browser
USER browser
ENV NODE_ENV=production BROWSER_CHROMIUM=/usr/bin/chromium
EXPOSE 8080
CMD ["node", "/opt/bird-browser/server.cjs"]
