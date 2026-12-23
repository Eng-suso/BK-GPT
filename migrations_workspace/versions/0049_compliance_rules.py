"""Le regole di compliance scritte dal consulente, una riga per processo.

Revision ID: 0049_compliance_rules
Revises: 0048_event_log_job
Create Date: 2026-12-22

Appartengono al processo, non al log: valgono anche sull'export del mese dopo.
Come ogni tabella del workspace, la riga la vede solo il suo proprietario (0047).
"""

import sqlalchemy as sa
from alembic import op

revision = "0049_compliance_rules"
down_revision = "0048_event_log_job"
branch_labels = None
depends_on = None

_TABLE = "workspace_compliance_rules"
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
            sa.Column("rules_json", sa.Text(), nullable=False),
            sa.Column("revision", sa.Integer(), nullable=False),
            sa.Column("updated_at", sa.String(), nullable=False),
        )
    op.execute(f"ALTER TABLE {_TABLE} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {_TABLE} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY {_TABLE}_tenant ON {_TABLE} USING ({_OWNER}) WITH CHECK ({_OWNER})")


def downgrade() -> None:
    op.drop_table(_TABLE)
