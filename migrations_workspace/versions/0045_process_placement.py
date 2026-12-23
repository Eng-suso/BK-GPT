"""Store a process's business area and reusable macroprocess memberships."""

import sqlalchemy as sa
from alembic import op

revision = "0045_process_placement"
down_revision = "0044_plan_pending_since"
branch_labels = None
depends_on = None

TABLE = "workspace_processes"
COLUMNS = ("process_area", "macro_processes_json")


def upgrade() -> None:
    present = {column["name"] for column in sa.inspect(op.get_bind()).get_columns(TABLE)}
    for name in COLUMNS:
        if name not in present:
            op.add_column(TABLE, sa.Column(name, sa.Text(), nullable=True))


def downgrade() -> None:
    for name in COLUMNS:
        op.drop_column(TABLE, name)
