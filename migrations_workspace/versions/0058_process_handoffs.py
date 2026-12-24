"""Un processo passa il lavoro a un altro: il collegamento, e che cosa ne ha detto il consulente (ADR-002, F2).

Revision ID: 0058_process_handoffs
Revises: 0057_process_split
Create Date: 2026-12-24

Come ogni tabella del workspace, le righe le vede solo il loro proprietario (0047).
"""

import sqlalchemy as sa
from alembic import op

revision = "0058_process_handoffs"
down_revision = "0057_process_split"
branch_labels = None
depends_on = None

_TABLE = "workspace_process_handoffs"
_OWNER = (
    "tenant_id = current_setting('app.current_tenant_id', true) "
    "OR current_setting('app.across_tenants', true) = 'on'"
)


def upgrade() -> None:
    # La revision di base crea le tabelle dai modelli: su un database nuovo c'e' gia'.
    if _TABLE not in sa.inspect(op.get_bind()).get_table_names():
        process = "workspace_processes.id"
        op.create_table(
            _TABLE,
            sa.Column("from_process_id", sa.String(), sa.ForeignKey(process, ondelete="CASCADE"), primary_key=True),
            sa.Column(
                "to_process_id", sa.String(), sa.ForeignKey(process, ondelete="CASCADE"), primary_key=True, index=True
            ),
            sa.Column("tenant_id", sa.String(), nullable=False, index=True),
            sa.Column("state", sa.String(), nullable=False),
            sa.Column("origin", sa.String(), nullable=False),
            sa.Column("goes_back", sa.Boolean(), nullable=False),
            sa.Column("events_json", sa.Text(), nullable=False),
            sa.Column("updated_at", sa.String(), nullable=False),
            sa.CheckConstraint("state IN ('suggested', 'confirmed', 'rejected')", name="ck_process_handoff_state"),
            sa.CheckConstraint("origin IN ('split', 'name', 'consultant')", name="ck_process_handoff_origin"),
            sa.CheckConstraint("from_process_id <> to_process_id", name="ck_process_handoff_two_processes"),
        )
    op.execute(f"ALTER TABLE {_TABLE} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {_TABLE} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY {_TABLE}_tenant ON {_TABLE} USING ({_OWNER}) WITH CHECK ({_OWNER})")


def downgrade() -> None:
    op.drop_table(_TABLE)
