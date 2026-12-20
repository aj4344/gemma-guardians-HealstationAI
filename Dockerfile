# syntax=docker/dockerfile:1.7
#
# HealStation AI — the API, the web app and its OCR / speech tools in one image (PRD OPS-01).
#
#   docker compose up -d                       # see docs/docker.md
#
# Properties this file keeps (tests/test_container_files.py checks them):
#   * runs as an unprivileged user, never root                      * root filesystem can be read-only
#   * Python packages come from the hash-pinned lock                * no secret, key or patient file is baked in
#   * healthcheck on /api/v2/health/live                            * Tesseract (eng, hin, mar) and espeak-ng included

# ── 1. the web app ────────────────────────────────────────────────────────────
FROM node:22-bookworm-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ── 2. Python packages, from the lock, with hashes ───────────────────────────
FROM python:3.12-slim-bookworm AS packages
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1
RUN python -m venv /opt/venv
COPY requirements.lock /tmp/requirements.lock
RUN /opt/venv/bin/pip install --require-hashes --no-deps -r /tmp/requirements.lock

# ── 3. what runs ─────────────────────────────────────────────────────────────
FROM python:3.12-slim-bookworm AS runtime
ARG APP_UID=10001
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH=/opt/venv/bin:$PATH \
    HOME=/tmp \
    DATA_DIR=/data \
    HF_HOME=/models/hf \
    FRONTEND_DIST_DIR=/app/frontend/dist \
    API_HOST=0.0.0.0 \
    API_PORT=8001 \
    LOG_FORMAT=json

# OCR for scanned reports (English, Hindi, Marathi), offline speech output, and an init that reaps children.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      tesseract-ocr tesseract-ocr-eng tesseract-ocr-hin tesseract-ocr-mar espeak-ng libgomp1 tini \
 && rm -rf /var/lib/apt/lists/*

RUN useradd --system --uid ${APP_UID} --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin healstation \
 && mkdir -p /data /models/hf \
 && chown healstation:healstation /data /models/hf \
 && chmod 0700 /data

COPY --from=packages /opt/venv /opt/venv
WORKDIR /app
# Code and the compiled web app are owned by root and not writable by the service.
COPY api.py config.py check_offline_ready.py download_stt_model.py pyproject.toml ./
COPY healstation ./healstation
COPY emergency_triage ./emergency_triage
COPY --from=web /web/dist ./frontend/dist

USER ${APP_UID}
VOLUME ["/data", "/models"]
EXPOSE 8001

# No curl in the image: the standard library is enough, and the probe touches nothing but the process itself.
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD ["python", "-c", "import os,sys,urllib.request as u; sys.exit(0 if u.urlopen('http://127.0.0.1:%s/api/v2/health/live' % os.environ.get('API_PORT', '8001'), timeout=4).status == 200 else 1)"]

ENTRYPOINT ["tini", "--"]
CMD ["python", "api.py"]
