"""Le sessioni di accesso: quando sono iniziate e quando la persona e' uscita.

Revision ID: 0051_login_sessions
Revises: 0050_process_placement
Create Date: 2026-12-23

Nessun token e nessun indirizzo: solo l'identificativo della sessione (SEC-27,
`backend/auth/sessions.py`). La riga la vede solo il suo proprietario (0047).
"""

import sqlalchemy as sa
from alembic import op

revision = "0051_login_sessions"
down_revision = "0050_process_placement"
branch_labels = None
depends_on = None

_TABLE = "workspace_login_sessions"
_OWNER = (
    "tenant_id = current_setting('app.current_tenant_id', true) "
    "OR current_setting('app.across_tenants', true) = 'on'"
)


def upgrade() -> None:
    # La revision di base crea le tabelle dai modelli: su un database nuovo c'e' gia'.
    if _TABLE not in sa.inspect(op.get_bind()).get_table_names():
        op.create_table(
            _TABLE,
            sa.Column("tenant_id", sa.String(), primary_key=True),
            sa.Column("session_id", sa.String(), primary_key=True),
            sa.Column("started_at", sa.String(), nullable=False),
            sa.Column("closed_at", sa.String(), nullable=True),
        )
    op.execute(f"ALTER TABLE {_TABLE} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {_TABLE} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY {_TABLE}_tenant ON {_TABLE} USING ({_OWNER}) WITH CHECK ({_OWNER})")


def downgrade() -> None:
    op.drop_table(_TABLE)
