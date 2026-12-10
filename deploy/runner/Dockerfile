# Bird Runner: the remote computer Bird's harness sends code to (deploy/runner/README.md, docs/RUNNER.md).
# v5 (10/12/2026): a working computer as well as a calculator: Node.js, npm and TypeScript, a C toolchain and make,
# pytest, and the usual data, office and graphics libraries, so that most work needs no download at all. Packages
# beyond these come only through the runner's own gate to PyPI and npm, when the operator turns it on
# (RUNNER_PACKAGES, off by default).
# v6 (10/12/2026): the page check (POST /v1/check-page): Debian's Chromium, driven by playwright-core (pinned with its
# integrity in package-lock.json), runs a page of Bird's code canvas inside the session's sandbox, without network
# (docs/RUNNER.md « Vérifier une page »). Debian's chromium follows the release's security updates: pinning one build
# would freeze a browser that runs untrusted pages; the release itself is pinned by the base image's tag.
# v7 (10/12/2026): the look at a site (POST /v1/look-site, look_site.cjs): a public page Bird's server fetched is drawn
# by the same browser, offline and without the site's scripts, for its screenshots and design facts
# (docs/LOOK_AT_SITE.md). Nothing new to install: the same Chromium, driver and fonts.
FROM python:3.13-slim-trixie

RUN apt-get update && apt-get install -y --no-install-recommends \
      util-linux git curl jq ripgrep unzip zip file bc sqlite3 poppler-utils ffmpeg imagemagick ghostscript qpdf \
      pandoc tesseract-ocr tesseract-ocr-eng tesseract-ocr-fra fonts-dejavu-core fonts-liberation \
      libreoffice-writer libreoffice-impress libreoffice-calc \
      nodejs npm build-essential librsvg2-bin graphviz p7zip-full xz-utils tree \
      chromium \
    && rm -rf /var/lib/apt/lists/* \
    && npm install -g --no-fund --no-audit typescript \
    && npm cache clean --force \
    && useradd --create-home --uid 10001 sandbox \
    && pip install --no-cache-dir numpy pandas matplotlib scipy sympy openpyxl python-docx python-pptx pypdf pillow \
       requests beautifulsoup4 lxml pymupdf pypdfium2 seaborn scikit-learn statsmodels reportlab pdf2image img2pdf \
       xlsxwriter qrcode pytest jinja2 markdown pyyaml tabulate plotly networkx cairosvg python-dateutil

# the page check's driver: exactly the version and bytes of package-lock.json, no install script run
COPY package.json package-lock.json /opt/bird-runner/
RUN cd /opt/bird-runner && npm ci --omit=dev --ignore-scripts --no-fund --no-audit && npm cache clean --force \
    && /usr/bin/chromium --version > /opt/bird-runner/chromium-version.txt

# Bird's three.js (scripts/runner_web.py keeps this copy equal to birds/web/static/vendor/three), the checker and its
# probe, the service: owned by root, readable by every session's user, writable by none
COPY web/ /opt/bird-runner/web/
COPY page_probe.cjs check_page.cjs look_site.cjs runner.py /opt/bird-runner/
RUN chmod -R a+rX,go-w /opt/bird-runner
ENV RUNNER_WORK=/work PYTHONUNBUFFERED=1 RUNNER_STRICT=1
EXPOSE 8080
CMD ["python", "-I", "/opt/bird-runner/runner.py"]
