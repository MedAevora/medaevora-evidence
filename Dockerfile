FROM mcr.microsoft.com/playwright/python:v1.66.1-noble

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DISPLAY=:99 \
    MEDAEVORA_EVIDENCE_DOCKER=1 \
    MEDAEVORA_EVIDENCE_NO_BROWSER=1

LABEL org.opencontainers.image.title="MedAevora Evidence" \
      org.opencontainers.image.source="https://github.com/MedAevora/medaevora-evidence"

WORKDIR /app

ARG USE_ALIYUN_MIRRORS=0
RUN sed -i 's|http://|https://|g' /etc/apt/sources.list.d/*.sources && \
    if [ "$USE_ALIYUN_MIRRORS" = 1 ]; then \
        sed -i 's|https://ports.ubuntu.com/ubuntu-ports|https://mirrors.aliyun.com/ubuntu-ports|g; s|https://archive.ubuntu.com/ubuntu|https://mirrors.aliyun.com/ubuntu|g' /etc/apt/sources.list.d/*.sources; \
    fi && \
    apt-get -o Acquire::Retries=3 update && \
    apt-get -o Acquire::Retries=3 install -y --no-install-recommends \
    ca-certificates \
    curl \
    xvfb \
    fluxbox \
    x11vnc \
    novnc \
    fonts-noto-cjk \
    fonts-liberation \
    procps \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/requirements.txt
RUN if [ "$USE_ALIYUN_MIRRORS" = 1 ]; then \
    export PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/; \
    fi && \
    python3 -m pip install --no-cache-dir --ignore-installed \
    -r /app/requirements.txt "playwright==1.66.1" "websockets>=12,<16" && \
    python3 -c "from pathlib import Path; from playwright.sync_api import sync_playwright; pw = sync_playwright().start(); p = Path(pw.chromium.executable_path); print('Chromium:', p); assert p.is_file(); pw.stop()"

# Optional analysis image. The default deployment keeps its previous small dependency set.
ARG WITH_R=0
ENV MEDAEVORA_EVIDENCE_R_LIB=/opt/medaevora-evidence-r
COPY medaevora_evidence/v10/statistics/setup.R /tmp/evidence-setup.R
RUN if [ "$WITH_R" = "1" ]; then \
    apt-get update && apt-get install -y --no-install-recommends \
      r-base r-base-dev r-cran-lme4 r-cran-jsonlite r-cran-metafor \
      libcurl4-openssl-dev libssl-dev libxml2-dev cmake pkg-config \
      poppler-utils tesseract-ocr tesseract-ocr-chi-sim tesseract-ocr-eng && \
    Rscript --vanilla /tmp/evidence-setup.R "$MEDAEVORA_EVIDENCE_R_LIB" install && \
    rm -rf /var/lib/apt/lists/*; fi

COPY medaevora_evidence/ /app/medaevora_evidence/
COPY metasearch/ /app/metasearch/
COPY scripts/docker-entrypoint.sh /app/scripts/docker-entrypoint.sh
RUN chmod +x /app/scripts/docker-entrypoint.sh

EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8765/api/health >/dev/null || exit 1

ENTRYPOINT ["/app/scripts/docker-entrypoint.sh"]
