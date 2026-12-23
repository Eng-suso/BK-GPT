#!/bin/sh
# Cosa fa un container di DeliR: un'immagine sola, cinque ruoli (SEC-11, SEC-21, SEC-25).
#
#   migrate   porta i due database a head, sotto lock di Postgres, ed esce
#   worker    drena le code del canonical (ingestion, Neo4j, Mem0)
#   reader    apre i file caricati, senza password e senza rete verso i database
#   egress    l'unica via verso Internet: solo gli host dei fornitori autorizzati
#   app       serve l'applicazione (il default)
#
# Le password del database seguono il ruolo: quella di chi possiede lo schema sta
# solo in `migrate`, quella delle code solo in `worker`. L'app parte dopo `migrate`
# (depends_on nel compose) e da sola non migra: su uno schema vecchio
# `/health/ready` risponde "behind".
set -eu

# Il lettore appoggia le risposte sul disco del container (`VOLUME` nel Dockerfile, vuoto a
# ogni avvio): un log grande riempirebbe /tmp, che sta in memoria.
if [ "${1:-app}" = reader ]; then
  export TMPDIR=/app/data/tmp
fi
mkdir -p "${TMPDIR:-/tmp}"

case "${1:-app}" in
  migrate)
    exec python -m scripts.migrate
    ;;
  worker)
    exec python -m backend.workers.canonical_worker
    ;;
  reader)
    exec uvicorn backend.reader_service:app --host 0.0.0.0 --port 8001 --workers 1 --no-access-log
    ;;
  egress)
    exec python -m backend.egress_gate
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
    echo "ruolo sconosciuto: $1 (migrate, worker, reader, egress, app)" >&2
    exit 64
    ;;
esac
