# Bird Runner: the remote computer Bird's harness sends code to (deploy/runner/README.md, docs/RUNNER.md).
# v5 (10/12/2026): a working computer as well as a calculator: Node.js, npm and TypeScript, a C toolchain and make,
# pytest, and the usual data, office and graphics libraries, so that most work needs no download at all. Packages
# beyond these come only through the runner's own gate to PyPI and npm, when the operator turns it on
# (RUNNER_PACKAGES, off by default).
FROM python:3.13-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
      util-linux git curl jq ripgrep unzip zip file bc sqlite3 poppler-utils ffmpeg imagemagick ghostscript qpdf \
      pandoc tesseract-ocr tesseract-ocr-eng tesseract-ocr-fra fonts-dejavu-core fonts-liberation \
      libreoffice-writer libreoffice-impress libreoffice-calc \
      nodejs npm build-essential librsvg2-bin graphviz p7zip-full xz-utils tree \
    && rm -rf /var/lib/apt/lists/* \
    && npm install -g --no-fund --no-audit typescript \
    && npm cache clean --force \
    && useradd --create-home --uid 10001 sandbox \
    && pip install --no-cache-dir numpy pandas matplotlib scipy sympy openpyxl python-docx python-pptx pypdf pillow \
       requests beautifulsoup4 lxml pymupdf pypdfium2 seaborn scikit-learn statsmodels reportlab pdf2image img2pdf \
       xlsxwriter qrcode pytest jinja2 markdown pyyaml tabulate plotly networkx cairosvg python-dateutil

COPY runner.py /opt/bird-runner/runner.py
ENV RUNNER_WORK=/work PYTHONUNBUFFERED=1 RUNNER_STRICT=1
EXPOSE 8080
CMD ["python", "-I", "/opt/bird-runner/runner.py"]
