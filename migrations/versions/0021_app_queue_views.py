"""L'app vede lo stato delle sue code senza la password del worker (SEC-11).

Revision ID: 0021_app_queue_views
Revises: 0020_ingest_queue_owners
Create Date: 2026-12-22

`delir_app` sulle code di proiezione puo' solo scrivere (0004). Per sapere se il
grafo di un cliente e' aggiornato, e quali id Mem0 cancellare insieme a una memoria,
l'app usava la DSN di `delir_worker`, che legge i payload di tutti i consulenti.

Bastano poche colonne delle proprie righe. Le viste girano con i diritti di chi le
possiede (`delir_migrator`), quindi il consulente si filtra qui dentro, come gia' fa
`v_projection_backlog`: senza contesto non esce nessuna riga, e il payload non esce mai.
`graph_projection_state` non ha un consulente: lo da' il suo cliente.

Chiude anche un buco della 0017: `graph_outbox_dead_letter` era nata con i permessi di
default, quindi l'app poteva leggere e cambiare i payload messi da parte di tutti i
consulenti. E toglie all'app la scrittura su `alembic_version`, che deve solo leggere.
"""

from __future__ import annotations

from alembic import op

revision = "0021_app_queue_views"
down_revision = "0020_ingest_queue_owners"
branch_labels = None
depends_on = None

_VIEWS = {
    "v_app_graph_outbox": (
        "SELECT client_id, created_at, processed_at, attempts FROM graph_outbox "
        "WHERE consultant_id = app_consultant_id()"
    ),
    "v_app_graph_dead_letter": (
        "SELECT client_id FROM graph_outbox_dead_letter WHERE consultant_id = app_consultant_id()"
    ),
    "v_app_graph_state": (
        "SELECT s.client_id, s.watermark, s.projector_version, s.corrupt_since, "
        "s.corrupt_reason, s.verified_at "
        "FROM graph_projection_state s JOIN client c ON c.id = s.client_id "
        "WHERE c.consultant_id = app_consultant_id()"
    ),
    "v_app_mem0_log": (
        "SELECT memory_id, mem0_memory_id, applied_at, attempts FROM mem0_projection_log "
        "WHERE consultant_id = app_consultant_id()"
    ),
}


def upgrade() -> None:
    op.execute("REVOKE ALL ON graph_outbox_dead_letter FROM delir_app;")
    op.execute("REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM delir_app;")
    for name, query in _VIEWS.items():
        # security_barrier: una condizione di chi legge non gira prima del filtro.
        op.execute(f"CREATE VIEW {name} WITH (security_barrier) AS {query};")
        # Le default privileges della 0001 darebbero anche la scrittura.
        op.execute(f"REVOKE ALL ON {name} FROM delir_app;")
        op.execute(f"GRANT SELECT ON {name} TO delir_app;")


def downgrade() -> None:
    # I permessi tolti non tornano: nessuna versione dell'app li usa.
    for name in reversed(_VIEWS):
        op.execute(f"DROP VIEW {name};")
