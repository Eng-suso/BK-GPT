"""L'analisi in sottofondo degli event log grandi: a che punto e', o perche' si e' fermata.

Revision ID: 0048_event_log_job
Revises: 0047_workspace_rls
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0048_event_log_job"
down_revision = "0047_workspace_rls"
branch_labels = None
depends_on = None


def upgrade() -> None:
    present = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("workspace_event_logs")}
    if "job_json" not in present:
        op.add_column("workspace_event_logs", sa.Column("job_json", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("workspace_event_logs", "job_json")
