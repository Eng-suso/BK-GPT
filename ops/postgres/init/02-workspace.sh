#!/bin/bash
# Database dello stato operativo: workspace (clienti/progetti/processi/BPMN/
# simulazioni), cronologia chat, indice della memoria episodica, checkpoint
# LangGraph (stato conversazioni). Niente SQLite: e' un prodotto.
#
# Isolato dal canonical (schema public) e da mem0: churn operativo alto, ruolo
# proprio, RLS per spazio di lavoro (0045, 0047). Gira come superuser al primo init.
#
# Due ruoli (SEC-30). `delir_workspace` possiede il database e fa le migrazioni;
# `delir_workspace_app` legge e scrive righe e basta: non puo' togliere la RLS, cambiare
# una tabella o cancellarla. In produzione l'app ha solo il secondo.
#
# Senza DELIR_WORKSPACE_APP_PASSWORD (sviluppo) il secondo ruolo non si crea.
set -euo pipefail

psql -v ON_ERROR_STOP=1 \
  -v ws_pw="${DELIR_WORKSPACE_PASSWORD}" \
  --username "${POSTGRES_USER}" --dbname "${POSTGRES_DB}" <<'SQL'
CREATE ROLE delir_workspace LOGIN PASSWORD :'ws_pw'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
SQL

psql -v ON_ERROR_STOP=1 --username "${POSTGRES_USER}" --dbname "${POSTGRES_DB}" \
  -c "CREATE DATABASE workspace OWNER delir_workspace;"

if [ -n "${DELIR_WORKSPACE_APP_PASSWORD:-}" ]; then
  psql -v ON_ERROR_STOP=1 \
    -v app_pw="${DELIR_WORKSPACE_APP_PASSWORD}" \
    --username "${POSTGRES_USER}" --dbname workspace <<'SQL'
CREATE ROLE delir_workspace_app LOGIN PASSWORD :'app_pw'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
GRANT USAGE ON SCHEMA public TO delir_workspace_app;
-- Vale per ogni tabella che `delir_workspace` creera': nessuna migrazione deve ricordarsene.
ALTER DEFAULT PRIVILEGES FOR ROLE delir_workspace IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO delir_workspace_app;
ALTER DEFAULT PRIVILEGES FOR ROLE delir_workspace IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO delir_workspace_app;
SQL
fi

echo "database workspace pronto"
