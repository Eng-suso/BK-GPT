"""I tipi di oggetto riconosciuti in un event log: quanti sono e che cosa si perde guardando il log da li' (ADR-003).

Revision ID: 0061_event_log_objects
Revises: 0059_split_handoffs
Create Date: 2026-12-24

Il numero 0060 e' della PR #305: chi si unisce per secondo si aggancia all'altra.
Come ogni tabella del workspace, le righe le vede solo il loro proprietario (0047).
"""

import sqlalchemy as sa
from alembic import op

revision = "0061_event_log_objects"
down_revision = "0059_split_handoffs"
branch_labels = None
depends_on = None

_TABLE = "workspace_event_log_object_types"
_OWNER = (
    "tenant_id = current_setting('app.current_tenant_id', true) "
    "OR current_setting('app.across_tenants', true) = 'on'"
)


def upgrade() -> None:
    # La revision di base crea le tabelle dai modelli: su un database nuovo c'e' gia'.
    if _TABLE not in sa.inspect(op.get_bind()).get_table_names():
        op.create_table(
            _TABLE,
            sa.Column(
                "event_log_id", sa.String(), sa.ForeignKey("workspace_event_logs.id", ondelete="CASCADE"), primary_key=True
            ),
            sa.Column("name", sa.String(), primary_key=True),
            sa.Column("tenant_id", sa.String(), nullable=False, index=True),
            sa.Column("position", sa.Integer(), nullable=False),
            sa.Column("columns_json", sa.Text(), nullable=False),
            *[sa.Column(name, sa.Integer(), nullable=False) for name in ("objects", "events", "left_out", "copied", "copies")],
            sa.Column("mixed_json", sa.Text(), nullable=False),
        )
    op.execute(f"ALTER TABLE {_TABLE} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {_TABLE} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY {_TABLE}_tenant ON {_TABLE} USING ({_OWNER}) WITH CHECK ({_OWNER})")


def downgrade() -> None:
    op.drop_table(_TABLE)
