"""Le inefficienze di un processo e i valori per stimarne il costo, una riga per processo (CORE-M10).

Revision ID: 0060_financial_impact
Revises: 0058_process_handoffs
Create Date: 2026-12-24

Come ogni tabella del workspace, la riga la vede solo il suo proprietario (0047).
"""

import sqlalchemy as sa
from alembic import op

revision = "0060_financial_impact"
down_revision = "0058_process_handoffs"
branch_labels = None
depends_on = None

_TABLE = "workspace_financial_impacts"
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
                "process_id",
                sa.String(),
                sa.ForeignKey("workspace_processes.id", ondelete="CASCADE"),
                primary_key=True,
            ),
            sa.Column("tenant_id", sa.String(), nullable=False, index=True),
            sa.Column("impact_json", sa.Text(), nullable=False),
            sa.Column("revision", sa.Integer(), nullable=False),
            sa.Column("updated_at", sa.String(), nullable=False),
        )
    op.execute(f"ALTER TABLE {_TABLE} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {_TABLE} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY {_TABLE}_tenant ON {_TABLE} USING ({_OWNER}) WITH CHECK ({_OWNER})")


def downgrade() -> None:
    op.drop_table(_TABLE)
