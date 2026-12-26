"""Quale versione vale fra due file che si contraddicono, detto dal consulente (ONB-7).

Revision ID: 0064_claim_decisions
Revises: 0063_handoff_contents
Create Date: 2026-12-25

Come ogni tabella del workspace, le righe le vede solo il loro proprietario (0047).
"""

import sqlalchemy as sa
from alembic import op

revision = "0064_claim_decisions"
down_revision = "0063_handoff_contents"
branch_labels = None
depends_on = None

_TABLE = "workspace_claim_decisions"
_OWNER = (
    "tenant_id = current_setting('app.current_tenant_id', true) "
    "OR current_setting('app.across_tenants', true) = 'on'"
)


def upgrade() -> None:
    # La revision di base crea le tabelle dai modelli: su un database nuovo c'e' gia'.
    if _TABLE not in sa.inspect(op.get_bind()).get_table_names():
        source = "workspace_sources.id"
        op.create_table(
            _TABLE,
            sa.Column("tenant_id", sa.String(), nullable=False, index=True),
            sa.Column("first_source_id", sa.String(), sa.ForeignKey(source, ondelete="CASCADE"), primary_key=True),
            sa.Column("first_key", sa.String(), primary_key=True),
            sa.Column(
                "second_source_id", sa.String(), sa.ForeignKey(source, ondelete="CASCADE"), primary_key=True, index=True
            ),
            sa.Column("second_key", sa.String(), primary_key=True),
            sa.Column("holds", sa.String(), nullable=False),
            sa.Column("note", sa.Text(), nullable=False),
            sa.Column("decided_at", sa.String(), nullable=False),
            sa.CheckConstraint("holds IN ('first', 'second', 'both')", name="ck_claim_decision_holds"),
        )
    op.execute(f"ALTER TABLE {_TABLE} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {_TABLE} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY {_TABLE}_tenant ON {_TABLE} USING ({_OWNER}) WITH CHECK ({_OWNER})")


def downgrade() -> None:
    op.drop_table(_TABLE)
