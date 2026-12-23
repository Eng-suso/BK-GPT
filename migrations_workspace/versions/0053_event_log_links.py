"""Il codice comune fra due event log scelto dal consulente, una riga per coppia.

Revision ID: 0053_event_log_links
Revises: 0052_login_sessions
Create Date: 2026-12-23

Serve solo quando il codice riconosciuto dai valori non e' quello giusto. Come ogni
tabella del workspace, la riga la vede solo il suo proprietario (0047).
"""

import sqlalchemy as sa
from alembic import op

revision = "0053_event_log_links"
down_revision = "0052_login_sessions"
branch_labels = None
depends_on = None

_TABLE = "workspace_event_log_links"
_OWNER = (
    "tenant_id = current_setting('app.current_tenant_id', true) "
    "OR current_setting('app.across_tenants', true) = 'on'"
)


def _log(name: str, **options: bool) -> sa.Column:
    return sa.Column(
        name, sa.String(), sa.ForeignKey("workspace_event_logs.id", ondelete="CASCADE"), primary_key=True, **options
    )


def upgrade() -> None:
    # La revision di base crea le tabelle dai modelli: su un database nuovo c'e' gia'.
    if _TABLE not in sa.inspect(op.get_bind()).get_table_names():
        op.create_table(
            _TABLE,
            _log("first_log_id"),
            _log("second_log_id", index=True),
            sa.Column("tenant_id", sa.String(), nullable=False, index=True),
            sa.Column("first_column", sa.Text()),
            sa.Column("second_column", sa.Text()),
            sa.Column("updated_at", sa.String(), nullable=False),
        )
    op.execute(f"ALTER TABLE {_TABLE} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {_TABLE} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY {_TABLE}_tenant ON {_TABLE} USING ({_OWNER}) WITH CHECK ({_OWNER})")


def downgrade() -> None:
    op.drop_table(_TABLE)
