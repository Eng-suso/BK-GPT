"""Un foglio rimesso in tabella: lo stato del lavoro e le righe, correggibili (ONB-8).

Revision ID: 0065_source_tidies
Revises: 0064_claim_decisions
Create Date: 2026-12-26

Come ogni tabella del workspace, le righe le vede solo il loro proprietario (0047).
"""

import sqlalchemy as sa
from alembic import op

revision = "0065_source_tidies"
down_revision = "0064_claim_decisions"
branch_labels = None
depends_on = None

_TIDIES, _ROWS = "workspace_source_tidies", "workspace_source_tidy_rows"
_OWNER = (
    "tenant_id = current_setting('app.current_tenant_id', true) "
    "OR current_setting('app.across_tenants', true) = 'on'"
)


def upgrade() -> None:
    # La revision di base crea le tabelle dai modelli: su un database nuovo ci sono gia'.
    existing = sa.inspect(op.get_bind()).get_table_names()
    if _TIDIES not in existing:
        op.create_table(
            _TIDIES,
            sa.Column(
                "source_id", sa.String(), sa.ForeignKey("workspace_sources.id", ondelete="CASCADE"), primary_key=True
            ),
            sa.Column("tenant_id", sa.String(), nullable=False, index=True),
            sa.Column("status", sa.String(), nullable=False),
            sa.Column("attempts", sa.Integer(), nullable=False),
            sa.Column("next_attempt_at", sa.String(), nullable=True),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("titles_json", sa.Text(), nullable=False),
            sa.Column("columns_json", sa.Text(), nullable=False),
            sa.Column("unplaced_json", sa.Text(), nullable=False),
            sa.Column("left_out", sa.Integer(), nullable=False),
            sa.Column("requested_by", sa.String(), nullable=True),
            sa.Column("prompt_version", sa.String(), nullable=True),
            sa.Column("updated_at", sa.String(), nullable=False),
            sa.CheckConstraint("status IN ('pending', 'done', 'failed')", name="ck_source_tidy_status"),
        )
        op.create_index("ix_source_tidies_queue", _TIDIES, ["status", "next_attempt_at"])
    if _ROWS not in existing:
        op.create_table(
            _ROWS,
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tenant_id", sa.String(), nullable=False, index=True),
            sa.Column("source_id", sa.String(), sa.ForeignKey(f"{_TIDIES}.source_id", ondelete="CASCADE"), nullable=False),
            sa.Column("position", sa.Integer(), nullable=False),
            sa.Column("values_json", sa.Text(), nullable=False),
            sa.Column("cells_json", sa.Text(), nullable=False),
            sa.Column("doubts_json", sa.Text(), nullable=False),
            sa.Column("removed", sa.Boolean(), nullable=False),
            sa.Column("edited", sa.Boolean(), nullable=False),
        )
        op.create_index("ix_source_tidy_rows_order", _ROWS, ["source_id", "position"])
    for table in (_TIDIES, _ROWS):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY {table}_tenant ON {table} USING ({_OWNER}) WITH CHECK ({_OWNER})")


def downgrade() -> None:
    op.drop_table(_ROWS)
    op.drop_table(_TIDIES)
