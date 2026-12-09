# Bird Runner: the remote computer Bird's harness sends code to (deploy/runner/README.md).
FROM python:3.13-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
      util-linux git curl jq ripgrep unzip zip file bc sqlite3 poppler-utils ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 sandbox \
    && pip install --no-cache-dir numpy pandas matplotlib scipy sympy openpyxl python-docx python-pptx pypdf pillow \
       requests beautifulsoup4 lxml

COPY runner.py /opt/bird-runner/runner.py
ENV RUNNER_WORK=/work PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["python", "-I", "/opt/bird-runner/runner.py"]
