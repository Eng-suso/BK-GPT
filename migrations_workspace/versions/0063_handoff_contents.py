"""Che cosa passa fra due processi: contenuto, mezzo, attesa, quanto torna incompleto (ONB-1).

Revision ID: 0063_handoff_contents
Revises: 0062_event_log_compact
Create Date: 2026-12-25

Come ogni tabella del workspace, le righe le vede solo il loro proprietario (0047).
"""

import sqlalchemy as sa
from alembic import op

revision = "0063_handoff_contents"
down_revision = "0062_event_log_compact"
branch_labels = None
depends_on = None

_TABLE = "workspace_handoff_contents"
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
            sa.Column("what", sa.Text(), nullable=False),
            sa.Column("channel", sa.String(), nullable=False),
            sa.Column("wait_minutes", sa.Integer(), nullable=True),
            sa.Column("incomplete_percent", sa.Integer(), nullable=True),
            sa.Column("note", sa.Text(), nullable=False),
            sa.Column("updated_at", sa.String(), nullable=False),
            sa.CheckConstraint("from_process_id <> to_process_id", name="ck_handoff_content_two_processes"),
            sa.CheckConstraint("wait_minutes >= 0", name="ck_handoff_content_wait"),
            sa.CheckConstraint("incomplete_percent BETWEEN 0 AND 100", name="ck_handoff_content_incomplete"),
        )
    op.execute(f"ALTER TABLE {_TABLE} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {_TABLE} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY {_TABLE}_tenant ON {_TABLE} USING ({_OWNER}) WITH CHECK ({_OWNER})")


def downgrade() -> None:
    op.drop_table(_TABLE)
