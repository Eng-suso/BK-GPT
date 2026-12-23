"""Un log ricavato da una parte di un altro ricorda da quale.

Revision ID: 0051_event_log_origin
Revises: 0050_process_placement
Create Date: 2026-12-23
"""

import sqlalchemy as sa
from alembic import op

revision = "0051_event_log_origin"
down_revision = "0050_process_placement"
branch_labels = None
depends_on = None


def upgrade() -> None:
    present = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("workspace_event_logs")}
    if "origin_json" not in present:
        op.add_column("workspace_event_logs", sa.Column("origin_json", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("workspace_event_logs", "origin_json")
