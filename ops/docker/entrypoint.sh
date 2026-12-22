#!/bin/sh
# Cosa fa un container di DeliR: un'immagine sola, tre ruoli (SEC-11).
#
#   migrate   porta i due database a head, sotto lock di Postgres, ed esce
#   worker    drena le code del canonical (ingestion, Neo4j, Mem0)
#   app       serve l'applicazione (il default)
#
# Le password del database seguono il ruolo: quella di chi possiede lo schema sta
# solo in `migrate`, quella delle code solo in `worker`. L'app parte dopo `migrate`
# (depends_on nel compose) e da sola non migra: su uno schema vecchio
# `/health/ready` risponde "behind".
set -eu

case "${1:-app}" in
  migrate)
    exec python -m scripts.migrate
    ;;
  worker)
    exec python -m backend.workers.canonical_worker
    ;;
  app)
    # Un solo worker uvicorn, di proposito: i lock dei turni di chat stanno in
    # memoria di processo (fragilita-status.md, B4). Due worker corromperebbero i
    # checkpoint di una conversazione.
    exec uvicorn backend.app:app \
      --host 0.0.0.0 \
      --port "${PORT:-8000}" \
      --workers 1 \
      --proxy-headers \
      --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-127.0.0.1}"
    ;;
  *)
    echo "ruolo sconosciuto: $1 (migrate, worker, app)" >&2
    exit 64
    ;;
esac
