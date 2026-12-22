"""Una memoria cancellata sparisce anche dalla coda e da Mem0.

Revision ID: 0023_memory_erasure
Revises: 0022_worker_status
Create Date: 2026-12-22

La copia Mem0 si toglieva solo se in quel momento Mem0 rispondeva e il suo id era gia'
noto. Una memoria ancora in coda ci arrivava dopo la cancellazione, e il suo testo
restava nella coda fino a 14 giorni.

Da qui ogni riga cancellata, da qualunque strada, lascia un ordine nella stessa coda:
il worker toglie le copie e le righe che portavano il testo. L'ordine non contiene testo.

`memory_tombstone.statement` teneva il testo cancellato: per non farlo tornare basta
l'impronta (`statement_hash`).
"""

from __future__ import annotations

from alembic import op

revision = "0023_memory_erasure"
down_revision = "0022_worker_status"
branch_labels = None
depends_on = None

_TABLES = {"semantic_memory": "semantic", "episodic_memory": "episodic"}


def upgrade() -> None:
    op.execute(
        "CREATE FUNCTION queue_mem0_erasure() RETURNS trigger LANGUAGE plpgsql AS $$ "
        "BEGIN "
        "  INSERT INTO mem0_projection_log (memory_kind, memory_id, consultant_id, op, mem0_payload) "
        "  VALUES (TG_ARGV[0], OLD.id, OLD.consultant_id, 'delete', '{}'::jsonb); "
        "  RETURN OLD; "
        "END $$"
    )
    for table, kind in _TABLES.items():
        op.execute(
            f"CREATE TRIGGER {table}_mem0_erasure AFTER DELETE ON {table} "
            f"FOR EACH ROW EXECUTE FUNCTION queue_mem0_erasure('{kind}')"
        )
    op.execute("ALTER TABLE memory_tombstone DROP COLUMN statement")


def downgrade() -> None:
    op.execute("ALTER TABLE memory_tombstone ADD COLUMN statement text NOT NULL DEFAULT ''")
    for table in _TABLES:
        op.execute(f"DROP TRIGGER {table}_mem0_erasure ON {table}")
    op.execute("DROP FUNCTION queue_mem0_erasure()")
