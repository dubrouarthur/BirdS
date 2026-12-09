# Bird Runner: the remote computer Bird's harness sends code to (deploy/runner/README.md).
FROM python:3.13-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
      util-linux git curl jq ripgrep unzip zip file bc sqlite3 poppler-utils ffmpeg imagemagick ghostscript qpdf \
      pandoc tesseract-ocr tesseract-ocr-eng tesseract-ocr-fra fonts-dejavu-core fonts-liberation \
      libreoffice-writer libreoffice-impress libreoffice-calc \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 sandbox \
    && pip install --no-cache-dir numpy pandas matplotlib scipy sympy openpyxl python-docx python-pptx pypdf pillow \
       requests beautifulsoup4 lxml pymupdf pypdfium2 seaborn scikit-learn statsmodels reportlab pdf2image img2pdf xlsxwriter qrcode

COPY runner.py /opt/bird-runner/runner.py
ENV RUNNER_WORK=/work PYTHONUNBUFFERED=1 RUNNER_STRICT=1
EXPOSE 8080
CMD ["python", "-I", "/opt/bird-runner/runner.py"]
