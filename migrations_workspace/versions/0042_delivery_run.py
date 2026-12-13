"""Remember the simulation selected for a process handover."""

import sqlalchemy as sa
from alembic import op

revision = "0042_delivery_run"
down_revision = "0041_usage_cache_write"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = sa.inspect(op.get_bind()).get_columns("workspace_processes")
    if not any(column["name"] == "delivery_run_id" for column in columns):
        op.add_column("workspace_processes", sa.Column("delivery_run_id", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("workspace_processes", "delivery_run_id")
