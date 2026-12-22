"""Il processo delle code dice se e' vivo e cosa e' andato storto (SEC-11).

Revision ID: 0022_worker_status
Revises: 0021_app_queue_views
Create Date: 2026-12-22

I contatori delle degradazioni vivono in memoria. Da quando le code girano in un
processo loro, quelli dell'ingestion e delle proiezioni non arrivavano piu' all'app,
e il pannello Stato diceva "tutto bene" anche a worker fermo.

Una riga per processo, senza dati di nessun consulente: nomi di componenti e numeri.
"""

from __future__ import annotations

from alembic import op

revision = "0022_worker_status"
down_revision = "0021_app_queue_views"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE TABLE worker_status ("
        " name text PRIMARY KEY,"
        " beat_at timestamptz NOT NULL,"
        " stalled boolean NOT NULL,"
        " counters jsonb NOT NULL)"
    )
    op.execute("REVOKE ALL ON worker_status FROM delir_app;")
    op.execute("GRANT SELECT ON worker_status TO delir_app;")
    op.execute("GRANT SELECT, INSERT, UPDATE ON worker_status TO delir_worker;")


def downgrade() -> None:
    op.execute("DROP TABLE worker_status")
