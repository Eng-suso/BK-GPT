# Immagine di DeliR: backend FastAPI + frontend compilato, un solo container.
#
#   docker buildx build --platform linux/arm64 -t delir:dev .      # produzione (EC2 arm64)
#   docker build -t delir:dev .                                    # macchina locale
#
# Avvio: ops/docker/entrypoint.sh, un ruolo per container (migrate, worker, reader, egress, app).
# Configurazione solo da variabili d'ambiente: nell'immagine non c'e' nessun
# segreto e nessun .env.

# --- 1. Frontend: file statici, uguali per ogni processore -------------------
# Gira sull'architettura di chi costruisce (niente emulazione ARM): e' lo
# stadio piu' lento, e il suo risultato non dipende dalla piattaforma.
FROM --platform=$BUILDPLATFORM node:24-bookworm-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202 AS frontend
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --legacy-peer-deps --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# --- 2. Dipendenze Python, le versioni esatte di uv.lock ---------------------
FROM python:3.14-slim-bookworm@sha256:4d84f2ac464feeb211ba2fdc3e8766446938404b01ab71b16171404119d20b85 AS deps
COPY --from=ghcr.io/astral-sh/uv:0.9@sha256:538e0b39736e7feae937a65983e49d2ab75e1559d35041f9878b7b7e51de91e4 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-install-project
# Il vocabolario che conta i token: a runtime la rete non lo farebbe scaricare (SEC-25).
ENV TIKTOKEN_CACHE_DIR=/opt/tiktoken
RUN /opt/venv/bin/python -c "import tiktoken; tiktoken.get_encoding('o200k_base')"

# --- 3. Runtime: solo cio' che serve per girare ------------------------------
FROM python:3.14-slim-bookworm@sha256:4d84f2ac464feeb211ba2fdc3e8766446938404b01ab71b16171404119d20b85 AS runtime
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    RUN_MIGRATIONS_ON_STARTUP=false \
    DELIR_ENVIRONMENT=prod \
    OPENBLAS_NUM_THREADS=1 \
    TIKTOKEN_CACHE_DIR=/opt/tiktoken
# Mem0 crea la sua cartella sotto HOME (/app, di root): senza questa, in
# container la memoria si spegneva con "Permission denied: '/app/.mem0'".
ENV MEM0_DIR=/app/data/.mem0
WORKDIR /app

RUN useradd --system --uid 10001 --home-dir /app delir \
    && mkdir -p /app/data \
    && chown delir /app/data

COPY --from=deps /opt/venv /opt/venv
COPY --from=deps /opt/tiktoken /opt/tiktoken
COPY backend/ backend/
COPY migrations/ migrations/
COPY migrations_workspace/ migrations_workspace/
COPY alembic.ini alembic_workspace.ini ./
COPY scripts/migrate.py scripts/migrate.py
COPY --from=frontend /src/frontend/dist frontend/dist
COPY --chmod=0755 ops/docker/entrypoint.sh /usr/local/bin/delir-entrypoint

USER delir
# I file caricati dal consulente e la cache degli episodi: fuori dal container.
VOLUME ["/app/data"]
EXPOSE 8000

# Pronto = database raggiungibili e a head, non solo processo vivo. Vale per il
# ruolo `app`; gli altri hanno il loro, o nessuno, nel compose.
HEALTHCHECK --interval=30s --timeout=10s --start-period=180s --retries=3 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=8).status == 200 else 1)"]

ENTRYPOINT ["/usr/local/bin/delir-entrypoint"]
